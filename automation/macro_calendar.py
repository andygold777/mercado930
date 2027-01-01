#!/usr/bin/env python3
"""US High-Impact Macro Economic Calendar Watcher for Mercado 930.

Fetches free public US macro calendar data (TradingView public JSON primary,
ForexFactory public XML fallback) and identifies high-impact market-moving
events (CPI, NFP, FOMC, PCE, GDP, high-impact Jobless Claims) that trigger
a priority Macro News Reaction Short slot in the daily multiclip edit plan.

CLI:
  python automation/macro_calendar.py check --date 2026-12-23
  python automation/macro_calendar.py upcoming --days 14
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from typing import Any

AST_TZ = dt.timezone(dt.timedelta(hours=-4))
ET_TZ = dt.timezone(dt.timedelta(hours=-5))

TRADINGVIEW_CALENDAR_URL = "https://economic-calendar.tradingview.com/events"
FOREXFACTORY_XML_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.xml"

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Origin": "https://www.tradingview.com",
    "Referer": "https://www.tradingview.com/",
    "Accept": "application/json, text/xml, */*",
}

# Ordered by priority when multiple high-impact events happen on the same day.
EVENT_PRIORITY: dict[str, int] = {
    "FOMC": 1,
    "CPI": 2,
    "NFP": 3,
    "PCE": 4,
    "GDP": 5,
    "JOBLESS": 6,
}

# Regex classifiers for US high-impact events.
# Each entry: (event_code, pattern, require_high_impact)
_EVENT_PATTERNS: list[tuple[str, re.Pattern[str], bool]] = [
    (
        "FOMC",
        re.compile(
            r"\b(FOMC|Fed\s+Interest\s+Rate\s+Decision|Federal\s+Funds\s+Rate)\b",
            re.IGNORECASE,
        ),
        True,
    ),
    (
        "CPI",
        re.compile(
            r"\b(Core\s+Inflation\s+Rate|Inflation\s+Rate\s+(?:MoM|YoY)|"
            r"Core\s+CPI|CPI\s+(?:m/m|y/y|MoM|YoY))\b",
            re.IGNORECASE,
        ),
        True,
    ),
    (
        "NFP",
        re.compile(
            r"\b(Non[\s-]?Farm\s+Payrolls?|Non[\s-]?Farm\s+Employment\s+Change)\b",
            re.IGNORECASE,
        ),
        True,
    ),
    (
        "PCE",
        re.compile(
            r"\b(Core\s+PCE\s+Price\s+Index|PCE\s+Price\s+Index)\b",
            re.IGNORECASE,
        ),
        True,
    ),
    (
        "GDP",
        re.compile(
            r"\b(GDP\s+Growth\s+Rate|Advance\s+GDP|Prelim\s+GDP|Final\s+GDP)\b",
            re.IGNORECASE,
        ),
        True,
    ),
    (
        "JOBLESS",
        re.compile(
            r"\b(Initial\s+Jobless\s+Claims|Unemployment\s+Claims)\b",
            re.IGNORECASE,
        ),
        True,
    ),
]

# Searchable Spanish titles (strictly compliant: no profit promises, only allowed macro codes).
_SPANISH_TITLE_TEMPLATES: dict[str, list[str]] = {
    "CPI": [
        "CPI hoy: así lo leyó Coach Zuri a las 9:30",
        "Dato de CPI hoy: la regla de Coach Zuri en la apertura 9:30",
    ],
    "NFP": [
        "NFP hoy: así lo leyó Coach Zuri a las 9:30",
        "Dato de NFP hoy: cómo controla el riesgo Coach Zuri a las 9:30",
    ],
    "FOMC": [
        "FOMC hoy: así manejó Coach Zuri la apertura 9:30",
        "Día de FOMC: la regla de Coach Zuri antes de entrar en SPX",
    ],
    "PCE": [
        "PCE hoy: así lo leyó Coach Zuri a las 9:30",
        "Dato de PCE hoy: cómo esperar confirmación a las 9:30",
    ],
    "GDP": [
        "GDP hoy: así lo leyó Coach Zuri a las 9:30",
        "Dato de GDP hoy: la regla de riesgo de Coach Zuri a las 9:30",
    ],
    "JOBLESS": [
        "Datos de empleo hoy: así lo leyó Coach Zuri a las 9:30",
        "Reclamos de empleo hoy: cómo esperar confirmación a las 9:30",
    ],
}

_COLD_OPEN_HOOK_TEMPLATES: dict[str, str] = {
    "CPI": "CPI hoy: no entres antes de ver esta regla de las 9:30",
    "NFP": "NFP hoy: así protege el riesgo Zuri a las 9:30",
    "FOMC": "FOMC hoy: por qué esperar el cierre de vela a las 9:30",
    "PCE": "PCE hoy: así lee el rango Zuri a las 9:30",
    "GDP": "GDP hoy: no arriesgues de más cuando el rango se abre",
    "JOBLESS": "Datos de empleo hoy: espera confirmación antes de entrar",
}


@dataclass(frozen=True)
class MacroEvent:
    event_code: str
    title: str
    date_utc: str
    date_ast: str
    time_ast: str
    impact: str
    source: str
    actual: str | None = None
    forecast: str | None = None
    previous: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def classify_us_macro_event(title: str, *, is_high_impact: bool) -> str | None:
    """Return canonical macro event code (CPI/NFP/FOMC/PCE/GDP/JOBLESS) or None."""
    clean = str(title or "").strip()
    if not clean:
        return None
    for code, pattern, req_high in _EVENT_PATTERNS:
        if pattern.search(clean):
            if req_high and not is_high_impact:
                return None
            return code
    return None


def _parse_iso_utc(raw: str) -> dt.datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def parse_tradingview_events(payload: dict[str, Any]) -> list[MacroEvent]:
    """Parse TradingView calendar JSON into deduplicated high-impact US MacroEvents."""
    rows = payload.get("result") or []
    if not isinstance(rows, list):
        return []
    raw_events: list[MacroEvent] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("country") or "").upper() != "US":
            continue
        title = str(row.get("title") or "").strip()
        try:
            imp_val = int(row.get("importance", 0))
        except (TypeError, ValueError):
            imp_val = 0
        is_high = imp_val >= 1
        code = classify_us_macro_event(title, is_high_impact=is_high)
        if not code:
            continue
        ts = _parse_iso_utc(str(row.get("date") or ""))
        if ts is None:
            continue
        ts_ast = ts.astimezone(AST_TZ)
        raw_events.append(
            MacroEvent(
                event_code=code,
                title=title,
                date_utc=ts.isoformat().replace("+00:00", "Z"),
                date_ast=ts_ast.date().isoformat(),
                time_ast=ts_ast.strftime("%I:%M %p AST").lstrip("0"),
                impact="high",
                source="tradingview",
                actual=None if row.get("actual") is None else str(row.get("actual")),
                forecast=None if row.get("forecast") is None else str(row.get("forecast")),
                previous=None if row.get("previous") is None else str(row.get("previous")),
            )
        )
    return _dedupe_macro_events(raw_events)


def parse_forexfactory_xml(xml_text: str) -> list[MacroEvent]:
    """Parse ForexFactory weekly XML feed into deduplicated high-impact USD MacroEvents."""
    if not xml_text or "<weeklyevents" not in xml_text:
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    raw_events: list[MacroEvent] = []
    for ev in root.findall("event"):
        country = (ev.findtext("country") or "").strip().upper()
        if country != "USD":
            continue
        title = (ev.findtext("title") or "").strip()
        impact = (ev.findtext("impact") or "").strip()
        is_high = impact.lower() == "high"
        code = classify_us_macro_event(title, is_high_impact=is_high)
        if not code:
            continue
        date_raw = (ev.findtext("date") or "").strip()
        time_raw = (ev.findtext("time") or "").strip().lower()
        try:
            d_obj = dt.datetime.strptime(date_raw, "%m-%d-%Y").date()
        except ValueError:
            continue
        t_obj = dt.time(8, 30)
        if time_raw and time_raw not in {"all day", "tentative"}:
            for fmt in ("%I:%M%p", "%I:%M %p"):
                try:
                    t_obj = dt.datetime.strptime(time_raw, fmt).time()
                    break
                except ValueError:
                    continue
        # ForexFactory XML times are US Eastern; convert to UTC then AST.
        ts_et = dt.datetime.combine(d_obj, t_obj, tzinfo=ET_TZ)
        ts_utc = ts_et.astimezone(dt.timezone.utc)
        ts_ast = ts_utc.astimezone(AST_TZ)
        raw_events.append(
            MacroEvent(
                event_code=code,
                title=title,
                date_utc=ts_utc.isoformat().replace("+00:00", "Z"),
                date_ast=ts_ast.date().isoformat(),
                time_ast=ts_ast.strftime("%I:%M %p AST").lstrip("0"),
                impact="high",
                source="forexfactory",
                actual=(ev.findtext("actual") or "").strip() or None,
                forecast=(ev.findtext("forecast") or "").strip() or None,
                previous=(ev.findtext("previous") or "").strip() or None,
            )
        )
    return _dedupe_macro_events(raw_events)


def _dedupe_macro_events(events: list[MacroEvent]) -> list[MacroEvent]:
    """Collapse multiple sub-prints (e.g. CPI MoM/YoY/Core) into 1 canonical event per (date_ast, code)."""
    best: dict[tuple[str, str], MacroEvent] = {}
    for ev in events:
        key = (ev.date_ast, ev.event_code)
        if key not in best:
            best[key] = ev
            continue
        # Prefer headline YoY or Core print if available.
        cur = best[key]
        if "core" in ev.title.lower() and "core" not in cur.title.lower():
            best[key] = ev
    return sorted(
        best.values(),
        key=lambda e: (e.date_ast, EVENT_PRIORITY.get(e.event_code, 99), e.date_utc),
    )


def fetch_us_macro_events(
    start_date: dt.date,
    end_date: dt.date,
    *,
    timeout_s: float = 12.0,
) -> tuple[list[MacroEvent], str]:
    """Fetch high-impact US macro events for [start_date, end_date] AST.

    Returns (events, source_used). Uses TradingView JSON primary, ForexFactory XML fallback.
    """
    from_utc = dt.datetime.combine(start_date, dt.time(0, 0), tzinfo=dt.timezone.utc)
    to_utc = dt.datetime.combine(end_date + dt.timedelta(days=1), dt.time(5, 0), tzinfo=dt.timezone.utc)
    params = urllib.parse.urlencode(
        {
            "from": from_utc.isoformat().replace("+00:00", "Z"),
            "to": to_utc.isoformat().replace("+00:00", "Z"),
            "countries": "US",
        }
    )
    url = f"{TRADINGVIEW_CALENDAR_URL}?{params}"
    try:
        req = urllib.request.Request(url, headers=DEFAULT_HEADERS)
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        events = [
            e
            for e in parse_tradingview_events(payload)
            if start_date.isoformat() <= e.date_ast <= end_date.isoformat()
        ]
        return events, "tradingview"
    except Exception:
        pass

    # Fallback: ForexFactory weekly XML
    try:
        req = urllib.request.Request(FOREXFACTORY_XML_URL, headers=DEFAULT_HEADERS)
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            xml_text = resp.read().decode("latin-1", errors="replace")
        events = [
            e
            for e in parse_forexfactory_xml(xml_text)
            if start_date.isoformat() <= e.date_ast <= end_date.isoformat()
        ]
        return events, "forexfactory"
    except Exception:
        return [], "unavailable"


def build_macro_news_title_es(event: MacroEvent, *, variant: int = 0) -> str:
    """Build a searchable Spanish Short title for a high-impact US macro event."""
    templates = _SPANISH_TITLE_TEMPLATES.get(event.event_code) or [
        f"{event.event_code} hoy: así lo leyó Coach Zuri a las 9:30"
    ]
    return templates[variant % len(templates)]


def build_macro_news_badge_es(event: MacroEvent) -> str:
    """Build a compact cold-open badge string (e.g. 'CPI HOY • 9:30 NY')."""
    label = "EMPLEO" if event.event_code == "JOBLESS" else event.event_code
    return f"{label} HOY • 9:30 NY"


def build_macro_news_hook_es(event: MacroEvent) -> str:
    """Build a punchy Spanish cold-open hook for a macro news day."""
    return _COLD_OPEN_HOOK_TEMPLATES.get(
        event.event_code,
        f"{event.event_code} hoy: la regla de Coach Zuri a las 9:30",
    )


def build_macro_news_metadata(event: MacroEvent, *, variant: int = 0) -> dict[str, Any]:
    """Return the macro_news object to attach to a priority ClipPlan in edit_plan.json."""
    return {
        "event_code": event.event_code,
        "event_title": event.title,
        "event_date_ast": event.date_ast,
        "event_time_ast": event.time_ast,
        "source": event.source,
        "actual": event.actual,
        "forecast": event.forecast,
        "previous": event.previous,
        "title_es": build_macro_news_title_es(event, variant=variant),
        "series_badge_es": build_macro_news_badge_es(event),
        "suggested_hook_es": build_macro_news_hook_es(event),
    }


def inject_macro_news_priority_slot(
    plan: dict[str, Any],
    macro_clip: dict[str, Any],
    *,
    max_clips: int = 3,
) -> dict[str, Any]:
    """Insert a macro-news clip as Rank 1 priority slot, keeping total clips <= max_clips.

    Replaces the lowest-priority clip if the plan already has max_clips clips,
    sets hook_type="macro_news" and cold_open_at_zero=True, and re-numbers ranks 1..N.
    """
    if max_clips < 1:
        raise ValueError("max_clips must be >= 1")
    updated = dict(plan)
    existing = list(plan.get("clips") or [])
    priority_clip = dict(macro_clip)
    priority_clip["hook_type"] = "macro_news"
    priority_clip["cold_open_at_zero"] = True
    priority_clip["rank"] = 1

    merged = [priority_clip] + [dict(c) for c in existing[: max_clips - 1]]
    for idx, clip in enumerate(merged, start=1):
        clip["rank"] = idx
    updated["clips"] = merged
    return updated


def check_date(target_date: dt.date) -> dict[str, Any]:
    """Check whether target_date (AST) has high-impact US macro events."""
    events, source = fetch_us_macro_events(target_date, target_date)
    primary = events[0] if events else None
    return {
        "date_ast": target_date.isoformat(),
        "source": source,
        "is_macro_news_day": primary is not None,
        "event_count": len(events),
        "primary_event": primary.to_dict() if primary else None,
        "macro_news_slot": build_macro_news_metadata(primary) if primary else None,
        "events": [e.to_dict() for e in events],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mercado 930 US Macro Economic Calendar Watcher")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_check = sub.add_parser("check", help="Check a specific AST date for high-impact US events")
    p_check.add_argument("--date", default="", help="YYYY-MM-DD in AST (default: today AST)")

    p_up = sub.add_parser("upcoming", help="List upcoming high-impact US events")
    p_up.add_argument("--days", type=int, default=14, help="Number of days ahead (default: 14)")
    p_up.add_argument("--start-date", default="", help="Start YYYY-MM-DD in AST (default: today AST)")

    args = parser.parse_args(argv)
    today_ast = dt.datetime.now(dt.timezone.utc).astimezone(AST_TZ).date()

    if args.cmd == "check":
        target = dt.date.fromisoformat(args.date) if args.date else today_ast
        print(json.dumps(check_date(target), indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "upcoming":
        start = dt.date.fromisoformat(args.start_date) if args.start_date else today_ast
        end = start + dt.timedelta(days=max(1, args.days))
        events, source = fetch_us_macro_events(start, end)
        out = {
            "start_date_ast": start.isoformat(),
            "end_date_ast": end.isoformat(),
            "source": source,
            "count": len(events),
            "events": [
                {
                    **e.to_dict(),
                    "title_es": build_macro_news_title_es(e),
                    "series_badge_es": build_macro_news_badge_es(e),
                }
                for e in events
            ],
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
