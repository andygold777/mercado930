#!/usr/bin/env python3
"""Mercado 930 weekday 9:15 AM AST Spanish pre-market brief.

Fetches the public ForexFactory / FairEconomy weekly calendar. Never invents
events or price levels. If the feed is down or today has no high-impact USD
events, the brief says so and leans on the 9:30 NY confirmation checklist.

Usage:
  python3 bot/premarket_brief.py --dry-run
  MERCADO930_BOT_TOKEN=... python3 bot/premarket_brief.py
  python3 bot/premarket_brief.py --chat-id @mercado930
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import click_tracker as clicks  # noqa: E402

TOKEN_ENV = "MERCADO930_BOT_TOKEN"
API_ROOT = "https://api.telegram.org"
CALENDAR_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
CALENDAR_TIMEOUT = 6
AST = ZoneInfo("America/Puerto_Rico")
CHANNEL_DEFAULT = "@mercado930"
DISCLAIMER = "Solo educativo."
UA = "Mozilla/5.0"

BANNED = ("guild", "quest", "raid", "gremio", "en bio")


def bot_token() -> str:
    return (os.environ.get(TOKEN_ENV) or os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()


def _assert_clean(text: str) -> None:
    low = (text or "").lower()
    for bad in BANNED:
        if bad in low:
            raise ValueError(f"banned copy in premarket brief: {bad}")
    if "garantiz" in low and "no garantiza" not in low and "sin garantía" not in low:
        raise ValueError("profit-guarantee wording is not allowed")


def http_get(url: str, timeout: int = CALENDAR_TIMEOUT) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8")


def fetch_calendar(
    opener=None,
    url: str = CALENDAR_URL,
    timeout: int = CALENDAR_TIMEOUT,
) -> tuple[list[dict[str, Any]] | None, str]:
    """Return (events, status) where status is live or unavailable."""
    getter = opener or http_get
    try:
        raw = getter(url, timeout=timeout) if opener is None else getter(url)
        data = json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(data, list):
            raise RuntimeError("unexpected calendar format")
        events = [item for item in data if isinstance(item, dict)]
        return events, "live"
    except Exception:
        return None, "unavailable"


def parse_event_time(event: dict[str, Any]) -> dt.datetime | None:
    raw = str(event.get("date") or "").strip()
    if not raw:
        return None
    try:
        when = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=AST)
    return when.astimezone(AST)


def usd_high_impact_today(
    events: list[dict[str, Any]] | None,
    now: dt.datetime | None = None,
) -> list[dict[str, Any]]:
    stamp = now or dt.datetime.now(AST)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=AST)
    today = stamp.astimezone(AST).date()
    out: list[dict[str, Any]] = []
    for event in events or []:
        country = str(event.get("country") or event.get("currency") or "").upper()
        impact = str(event.get("impact") or "").strip().lower()
        if country != "USD" or impact != "high":
            continue
        when = parse_event_time(event)
        if when is None or when.date() != today:
            continue
        title = str(event.get("title") or "").strip()
        if not title:
            continue
        out.append({
            "title": title,
            "when_ast": when,
            "impact": "High",
            "country": "USD",
        })
    return sorted(out, key=lambda item: item["when_ast"])


def _fmt_event(event: dict[str, Any]) -> str:
    when = event["when_ast"].strftime("%H:%M")
    return f"• {when} AST · {event['title']}"


def checklist_lines() -> list[str]:
    return [
        "1. Riesgo máximo 1% del capital real. El stop se marca primero.",
        "2. Espera confirmación en SPX, NAS100 y US30. Un solo índice no basta.",
        "3. No persigas velas de la apertura. Si no hay cierre claro, no hay entrada.",
    ]


def brief_buttons() -> dict[str, Any]:
    calc = clicks.tracked_url("calc_es", src="premarket", utm_medium="premarket")
    vg = clicks.tracked_url("vg", src="premarket", utm_medium="premarket")
    cm = clicks.tracked_url("cm", src="premarket", utm_medium="premarket")
    return {
        "inline_keyboard": [
            [{"text": "Calcular 1%", "url": calc}],
            [{"text": "Usar /lotaje", "callback_data": "lotaje"}],
            [{"text": "Vector Games", "url": vg}],
            [{"text": "Crucial Markets", "url": cm}],
        ]
    }


def build_brief(
    events: list[dict[str, Any]] | None,
    status: str,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    stamp = now or dt.datetime.now(AST)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=AST)
    local = stamp.astimezone(AST)
    header = (
        f"Brief pre-mercado Mercado 930\n"
        f"{local.strftime('%Y-%m-%d')} · 9:15 AST\n"
    )
    if status != "live" or events is None:
        calendar_block = (
            "Calendario USD: el feed público no respondió. "
            "No publicamos eventos ni niveles inventados."
        )
        today_events: list[dict[str, Any]] = []
    else:
        today_events = usd_high_impact_today(events, now=local)
        if today_events:
            lines = "\n".join(_fmt_event(item) for item in today_events)
            calendar_block = "Eventos USD de alto impacto hoy:\n" + lines
        else:
            calendar_block = (
                "Hoy no hay eventos USD de alto impacto en el calendario público. "
                "El foco queda en la lista de las 9:30 NY."
            )
    checks = "\n".join(checklist_lines())
    text = (
        f"{header}\n"
        f"{calendar_block}\n\n"
        "Lista 9:30 NY:\n"
        f"{checks}\n\n"
        "Mapa diario en @mercado930, en el perfil.\n\n"
        f"{DISCLAIMER}"
    )
    _assert_clean(text)
    return {
        "text": text,
        "reply_markup": brief_buttons(),
        "events": today_events,
        "calendar_status": status,
        "date": local.date().isoformat(),
    }


def telegram_api(method: str, payload: dict[str, Any], token: str | None = None) -> dict[str, Any]:
    tok = (token or bot_token()).strip()
    if not tok:
        raise RuntimeError(f"{TOKEN_ENV} is not set")
    url = f"{API_ROOT}/bot{tok}/{method}"
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"Telegram {method} failed: {detail}") from exc
    if not data.get("ok"):
        raise RuntimeError(f"Telegram {method} error: {data}")
    return data


def send_brief(chat_id: str, brief: dict[str, Any], token: str | None = None) -> dict[str, Any]:
    return telegram_api(
        "sendMessage",
        {
            "chat_id": chat_id,
            "text": brief["text"],
            "reply_markup": brief["reply_markup"],
            "disable_web_page_preview": True,
        },
        token=token,
    )


def is_weekday(now: dt.datetime | None = None) -> bool:
    stamp = now or dt.datetime.now(AST)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=AST)
    return stamp.astimezone(AST).weekday() < 5


def run_brief(
    *,
    dry_run: bool = False,
    chat_id: str | None = None,
    now: dt.datetime | None = None,
    opener=None,
    force: bool = False,
) -> dict[str, Any]:
    stamp = now or dt.datetime.now(AST)
    if not force and not dry_run and not is_weekday(stamp):
        return {"status": "skipped_weekend", "dry_run": dry_run}
    events, status = fetch_calendar(opener=opener)
    brief = build_brief(events, status, now=stamp)
    report = {
        "status": "dry_run" if dry_run else "ok",
        "calendar_status": status,
        "events": [
            {"title": item["title"], "when_ast": item["when_ast"].isoformat()}
            for item in brief["events"]
        ],
        "text": brief["text"],
        "reply_markup": brief["reply_markup"],
        "chat_id": chat_id or CHANNEL_DEFAULT,
        "dry_run": bool(dry_run),
    }
    if dry_run:
        return report
    send_brief(report["chat_id"], brief)
    report["telegram"] = "sent"
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Mercado 930 9:15 AM AST pre-market brief")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--chat-id", default=None)
    parser.add_argument("--force", action="store_true", help="Send even on weekends")
    parser.add_argument("--now", default=None, help="ISO timestamp override")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    now = None
    if args.now:
        now = dt.datetime.fromisoformat(args.now)
    report = run_brief(
        dry_run=args.dry_run,
        chat_id=args.chat_id,
        now=now,
        force=args.force or args.dry_run,
    )
    print(report.get("text") or json.dumps(report, ensure_ascii=False, indent=2))
    if args.dry_run:
        print(json.dumps(report.get("reply_markup"), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
