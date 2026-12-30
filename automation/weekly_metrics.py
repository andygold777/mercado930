#!/usr/bin/env python3
"""Weekly conversion metrics & deterministic winner-bias updater for Mercado 930.

Stdlib-only, zero LLM calls, cheap single-command run:
  python3 automation/weekly_metrics.py

Pulls (gracefully skipping unavailable sources, never inventing numbers):
  1. YouTube Shorts stats from automation/state/performance_history.json,
     falling back to live YouTube Atom RSS feeds (ES & EN channels).
  2. Click-tracker counts (human vs. bot) from local SQLite (automation/click_stats.py)
     or https://207-246-95-46.sslip.io/stats
  3. Telegram @mercado930_bot /start, /lotaje & keyword counts from SQLite
     (telegram_events.sqlite) or JSONL (bot/cache/telegram_funnel_events.jsonl).

Outputs:
  - Short Markdown report ranking best-performing series, pain-point hook, and CTA
  - Deterministic weights JSON (automation/state/conversion_weights.json) read by
    automation/conversion_upgrade.py to bias daily selection toward winners.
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
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
BOT_DIR = REPO_ROOT / "bot"
for _p in (str(HERE), str(BOT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import click_stats  # noqa: E402
import conversion_upgrade as cu  # noqa: E402
import welcome_funnel as wf  # noqa: E402

DEFAULT_PERF_PATH = HERE / "state" / "performance_history.json"
DEFAULT_TG_EVENTS_PATH = REPO_ROOT / "bot" / "cache" / "telegram_funnel_events.jsonl"
DEFAULT_REPORT_PATH = HERE / "state" / "weekly_metrics_report.md"
DEFAULT_WEIGHTS_PATH = cu.DEFAULT_WEIGHTS_PATH
DEFAULT_TRACKER_URL = "https://207-246-95-46.sslip.io"

YOUTUBE_RSS_CHANNELS: tuple[tuple[str, str], ...] = (
    ("es", "UCMMRqgos55yR-7Eu-t7Fd7A"),
    ("en", "UCDcMtdU4XiumK5PbBopNotA"),
)


def _parse_iso(ts: str | None) -> dt.datetime | None:
    raw = (ts or "").strip()
    if not raw:
        return None
    try:
        parsed = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def fetch_youtube_rss(
    *,
    days: int = 7,
    now: dt.datetime | None = None,
    channels: tuple[tuple[str, str], ...] = YOUTUBE_RSS_CHANNELS,
) -> dict[str, Any]:
    """Fetch public YouTube Atom RSS feeds for ES & EN channels (stdlib only, no API key)."""
    cutoff = (now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(days=max(1, int(days)))
    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015",
        "media": "http://search.yahoo.com/mrss/",
    }
    videos: list[dict[str, Any]] = []
    by_lang: dict[str, dict[str, int]] = {}
    total_views = 0
    fetched_any = False
    for lang, ch_id in channels:
        url = f"https://www.youtube.com/feeds/videos.xml?channel_id={ch_id}"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "mercado930-weekly-metrics/1.0"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                xml_bytes = resp.read()
            root = ET.fromstring(xml_bytes)
            fetched_any = True
        except Exception:
            continue
        lang_count = 0
        lang_views = 0
        for entry in root.findall("atom:entry", ns):
            vid_el = entry.find("yt:videoId", ns)
            pub_el = entry.find("atom:published", ns)
            title_el = entry.find("atom:title", ns)
            stats_el = entry.find(".//media:statistics", ns)
            rating_el = entry.find(".//media:starRating", ns)
            pub_str = (pub_el.text or "").strip() if pub_el is not None else ""
            stamp = _parse_iso(pub_str)
            if stamp is not None and stamp < cutoff:
                continue
            views = int(stats_el.attrib.get("views", "0")) if stats_el is not None else 0
            likes = int(rating_el.attrib.get("count", "0")) if rating_el is not None else 0
            videos.append({
                "video_id": (vid_el.text or "").strip() if vid_el is not None else "",
                "lang": lang,
                "title": (title_el.text or "").strip() if title_el is not None else "",
                "published_at": pub_str,
                "views": views,
                "likes": likes,
            })
            total_views += views
            lang_count += 1
            lang_views += views
        by_lang[lang] = {"videos": lang_count, "views": lang_views}
    return {
        "available": fetched_any,
        "source": "youtube_rss" if fetched_any else "none",
        "videos": videos,
        "total_views": total_views,
        "by_lang": by_lang,
    }


def load_youtube_history(
    perf_path: str | Path | None = None,
    *,
    days: int = 7,
    now: dt.datetime | None = None,
    fetch_rss: bool = True,
) -> dict[str, Any]:
    path = Path(perf_path) if perf_path else DEFAULT_PERF_PATH
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            cutoff = (now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(days=max(1, int(days)))
            vids_in = raw.get("videos") if isinstance(raw, dict) else []
            recent: list[dict[str, Any]] = []
            total_views = 0
            for item in vids_in or []:
                if not isinstance(item, dict):
                    continue
                stamp = _parse_iso(str(item.get("published_at") or item.get("date") or ""))
                if stamp is not None and stamp < cutoff:
                    continue
                views = int(item.get("views") or 0)
                total_views += views
                recent.append(item)
            return {
                "available": True,
                "source": "performance_history",
                "videos": recent,
                "total_views": total_views,
                "path": str(path),
            }
        except Exception:
            pass
    if fetch_rss and perf_path is None:
        rss = fetch_youtube_rss(days=days, now=now)
        if rss.get("available"):
            return rss
    return {"available": False, "source": "none", "videos": [], "total_views": 0, "path": str(path)}


def fetch_click_metrics(
    *,
    db_path: str | Path | None = None,
    tracker_url: str = DEFAULT_TRACKER_URL,
    stats_token: str | None = None,
    days: int = 7,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    local = click_stats.summarize_clicks(db_path=db_path, days=days, now=now)
    if local.get("available"):
        local["source"] = "sqlite"
        return local

    base = (tracker_url or os.environ.get("MERCADO930_TRACKER_URL") or DEFAULT_TRACKER_URL).rstrip("/")
    tok = (stats_token if stats_token is not None else os.environ.get("CLICK_STATS_TOKEN") or "").strip()
    url = f"{base}/stats?days={max(1, int(days))}"
    headers = {"User-Agent": "mercado930-weekly-metrics/1.0"}
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if isinstance(data, dict) and data.get("ok"):
            total = int(data.get("total") or 0)
            human_total = int(data.get("human_total") if data.get("human_total") is not None else total)
            bot_total = int(data.get("bot_total") or 0)
            return {
                "ok": True,
                "available": True,
                "source": "http",
                "days": int(days),
                "total": total,
                "human_total": human_total,
                "bot_total": bot_total,
                "by_slug": data.get("by_slug") or {},
                "human_by_slug": data.get("human_by_slug") or data.get("by_slug") or {},
                "bot_by_slug": data.get("bot_by_slug") or {},
                "by_src": data.get("by_src") or {},
                "by_hook_id": data.get("by_hook_id") or {},
                "by_utm_content": data.get("by_utm_content") or {},
                "tracker_url": base,
            }
    except Exception as exc:
        return {
            "ok": False,
            "available": False,
            "source": "http_error",
            "error": str(exc),
            "days": int(days),
            "total": 0,
            "human_total": 0,
            "bot_total": 0,
            "by_slug": {},
            "human_by_slug": {},
            "bot_by_slug": {},
            "by_hook_id": {},
            "by_utm_content": {},
            "tracker_url": base,
        }
    return {
        "ok": True,
        "available": False,
        "source": "none",
        "days": int(days),
        "total": 0,
        "human_total": 0,
        "bot_total": 0,
        "by_slug": {},
        "human_by_slug": {},
        "bot_by_slug": {},
        "by_hook_id": {},
        "by_utm_content": {},
    }


def load_telegram_funnel_events(
    events_path: str | Path | None = None,
    *,
    db_path: str | Path | None = None,
    days: int = 7,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    if events_path is None:
        sq = wf.summarize_bot_events(db_path=db_path, days=days, now=now)
        if sq.get("available"):
            sq["source"] = "sqlite"
            return sq
    raw_path = events_path or os.environ.get("TG_FUNNEL_EVENTS_PATH") or DEFAULT_TG_EVENTS_PATH
    path = Path(raw_path)
    if not path.exists():
        return {"available": False, "source": "none", "total": 0, "unique_users": 0, "by_keyword": {}, "path": str(path)}
    cutoff = (now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(days=max(1, int(days)))
    counts: dict[str, int] = {}
    users: set[str] = set()
    total = 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except Exception:
            continue
        stamp = _parse_iso(str(ev.get("ts") or ""))
        if stamp is not None and stamp < cutoff:
            continue
        kw = str(ev.get("keyword") or ev.get("kind") or "start").upper()
        counts[kw] = counts.get(kw, 0) + 1
        uh = str(ev.get("chat_id_hash") or ev.get("user_id_hash") or "").strip()
        if uh:
            users.add(uh)
        total += 1
    ranked = dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))
    return {
        "available": True,
        "source": "jsonl",
        "total": total,
        "unique_users": len(users),
        "by_keyword": ranked,
        "path": str(path),
    }


def _score_to_weights(scores: dict[str, float], valid_ids: list[str]) -> dict[str, float]:
    """Convert raw performance scores into bounded deterministic selection weights [0.6, 2.5]."""
    base = {k: 1.0 for k in valid_ids}
    positive = {k: float(scores.get(k, 0.0)) for k in valid_ids if float(scores.get(k, 0.0)) > 0}
    if not positive:
        return base
    avg = sum(positive.values()) / max(1, len(positive))
    if avg <= 0:
        return base
    out: dict[str, float] = {}
    for k in valid_ids:
        val = float(scores.get(k, 0.0))
        if val <= 0:
            out[k] = 0.75
        else:
            ratio = val / avg
            out[k] = round(max(0.6, min(2.5, ratio)), 3)
    return out


def compute_rankings_and_weights(
    yt: dict[str, Any],
    clicks: dict[str, Any],
    tg: dict[str, Any],
) -> dict[str, Any]:
    series_ids = [s["id"] for s in cu.NAMED_SERIES]
    hook_ids = [h["id"] for h in cu.PAIN_POINT_HOOKS["es"]]
    cta_ids = list(cu.CTA_CATALOG.keys())

    series_scores: dict[str, float] = {k: 0.0 for k in series_ids}
    hook_scores: dict[str, float] = {k: 0.0 for k in hook_ids}
    cta_scores: dict[str, float] = {k: 0.0 for k in cta_ids}

    for vid in yt.get("videos") or []:
        views = float(vid.get("views") or 0)
        likes = float(vid.get("likes") or 0)
        score = views + likes * 5.0
        s_id = str(vid.get("series_id") or "").strip()
        h_id = str(vid.get("pain_hook_id") or vid.get("story_angle") or "").strip()
        c_id = str(vid.get("cta_id") or "").strip()
        if s_id in series_scores:
            series_scores[s_id] += score
        if h_id in hook_scores:
            hook_scores[h_id] += score
        if c_id in cta_scores:
            cta_scores[c_id] += score

    slug_to_cta = {
        "calc_es": "calculator",
        "calc_en": "calculator",
        "tg": "telegram",
        "vg": "vg_crucial",
        "vglive": "vg_crucial",
        "cm": "vg_crucial",
        "tv": "vg_crucial",
    }
    slug_counts = clicks.get("human_by_slug") if "human_by_slug" in clicks else clicks.get("by_slug")
    for slug, n in (slug_counts or {}).items():
        c_id = slug_to_cta.get(str(slug))
        if c_id in cta_scores:
            cta_scores[c_id] += float(n) * 25.0
    for h_id, n in (clicks.get("by_hook_id") or {}).items():
        if str(h_id) in hook_scores:
            hook_scores[str(h_id)] += float(n) * 25.0

    kw_to_cta = {
        "RIESGO": "calculator",
        "RISK": "calculator",
        "LOTAJE": "calculator",
        "CALCULADORA": "telegram",
        "CALC": "telegram",
        "VG": "vg_crucial",
        "CRUCIAL": "vg_crucial",
    }
    for kw, n in (tg.get("by_keyword") or {}).items():
        c_id = kw_to_cta.get(str(kw).upper())
        if c_id in cta_scores:
            cta_scores[c_id] += float(n) * 30.0

    rank = lambda d: sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))
    weights = {
        "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "series": _score_to_weights(series_scores, series_ids),
        "hooks": _score_to_weights(hook_scores, hook_ids),
        "ctas": _score_to_weights(cta_scores, cta_ids),
    }
    return {
        "series_ranked": rank(series_scores),
        "hooks_ranked": rank(hook_scores),
        "ctas_ranked": rank(cta_scores),
        "weights": weights,
    }


def render_report(
    *,
    days: int,
    yt: dict[str, Any],
    clicks: dict[str, Any],
    tg: dict[str, Any],
    ranked: dict[str, Any],
    now: dt.datetime | None = None,
) -> str:
    stamp = (now or dt.datetime.now(dt.timezone(dt.timedelta(hours=-4)))).strftime("%Y-%m-%d %H:%M AST")
    top_series = ranked["series_ranked"][0]
    top_hook = ranked["hooks_ranked"][0]
    top_cta = ranked["ctas_ranked"][0]
    human_clicks = int(clicks.get("human_total") if clicks.get("human_total") is not None else clicks.get("total", 0))
    bot_clicks = int(clicks.get("bot_total") or 0)
    raw_clicks = int(clicks.get("total") or 0)

    lines = [
        f"# Mercado 930 — Reporte Semanal de Conversión ({days} días)",
        f"Generado: {stamp}",
        "",
        "## Resumen de fuentes",
        f"- YouTube Shorts: {len(yt.get('videos') or [])} videos, {yt.get('total_views', 0)} vistas (fuente: {yt.get('source', 'none')}, disponible: {yt.get('available')})",
        f"- Click tracker: {human_clicks} clics humanos, {bot_clicks} bots/rastreadores ({raw_clicks} total; fuente: {clicks.get('source', 'none')}, disponible: {clicks.get('available')})",
        f"- Telegram @mercado930_bot (/start, /lotaje y palabras clave): {tg.get('total', 0)} eventos (fuente: {tg.get('source', 'none')}, disponible: {tg.get('available')})",
        "",
        "## Ranking de Series",
    ]
    for k, sc in ranked["series_ranked"]:
        w = ranked["weights"]["series"].get(k, 1.0)
        lines.append(f"- **{k}**: score={sc:.1f} · peso={w}")
    lines.append("")
    lines.append("## Ranking de Ganchos")
    for k, sc in ranked["hooks_ranked"]:
        w = ranked["weights"]["hooks"].get(k, 1.0)
        lines.append(f"- **{k}**: score={sc:.1f} · peso={w}")
    lines.append("")
    lines.append("## Ranking de CTAs")
    for k, sc in ranked["ctas_ranked"]:
        w = ranked["weights"]["ctas"].get(k, 1.0)
        lines.append(f"- **{k}**: score={sc:.1f} · peso={w}")
    lines.extend([
        "",
        f"Ganadores actuales: serie={top_series[0]} · gancho={top_hook[0]} · CTA={top_cta[0]}.",
        "Solo educativo.",
    ])
    return "\n".join(lines) + "\n"


def run_weekly_metrics(
    *,
    days: int = 7,
    perf_path: str | Path | None = None,
    db_path: str | Path | None = None,
    tracker_url: str = DEFAULT_TRACKER_URL,
    tg_events_path: str | Path | None = None,
    tg_db_path: str | Path | None = None,
    report_out: str | Path | None = DEFAULT_REPORT_PATH,
    weights_out: str | Path | None = DEFAULT_WEIGHTS_PATH,
    dry_run: bool = False,
    now: dt.datetime | None = None,
    fetch_rss: bool = True,
) -> dict[str, Any]:
    yt = load_youtube_history(perf_path, days=days, now=now, fetch_rss=fetch_rss)
    clicks = fetch_click_metrics(db_path=db_path, tracker_url=tracker_url, days=days, now=now)
    tg = load_telegram_funnel_events(tg_events_path, db_path=tg_db_path, days=days, now=now)
    ranked = compute_rankings_and_weights(yt, clicks, tg)
    report_md = render_report(days=days, yt=yt, clicks=clicks, tg=tg, ranked=ranked, now=now)

    if not dry_run:
        if report_out:
            rp = Path(report_out)
            rp.parent.mkdir(parents=True, exist_ok=True)
            rp.write_text(report_md, encoding="utf-8")
        if weights_out:
            wp = Path(weights_out)
            wp.parent.mkdir(parents=True, exist_ok=True)
            wp.write_text(json.dumps(ranked["weights"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return {
        "youtube": yt,
        "clicks": clicks,
        "telegram": tg,
        "ranked": ranked,
        "report_md": report_md,
        "report_path": str(report_out) if report_out else "",
        "weights_path": str(weights_out) if weights_out else "",
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Mercado 930 weekly conversion metrics & deterministic weights")
    p.add_argument("--days", type=int, default=7, help="Trailing days window (default: 7)")
    p.add_argument("--perf", default="", help="Optional path to performance_history.json")
    p.add_argument("--db", default="", help="Optional path to clicks SQLite DB")
    p.add_argument("--tracker-url", default=DEFAULT_TRACKER_URL, help="Click tracker HTTPS base URL")
    p.add_argument("--tg-events", default="", help="Optional path to telegram_funnel_events.jsonl")
    p.add_argument("--tg-db", default="", help="Optional path to telegram_events.sqlite")
    p.add_argument("--out", default=str(DEFAULT_REPORT_PATH), help="Report output Markdown path")
    p.add_argument("--weights-out", default=str(DEFAULT_WEIGHTS_PATH), help="Deterministic weights JSON output path")
    p.add_argument("--dry-run", action="store_true", help="Print report without writing files")
    p.add_argument("--no-rss", action="store_true", help="Disable live YouTube RSS fallback")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    res = run_weekly_metrics(
        days=args.days,
        perf_path=args.perf or None,
        db_path=args.db or None,
        tracker_url=args.tracker_url,
        tg_events_path=args.tg_events or None,
        tg_db_path=args.tg_db or None,
        report_out=args.out,
        weights_out=args.weights_out,
        dry_run=args.dry_run,
        fetch_rss=not args.no_rss,
    )
    print(res["report_md"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
