#!/usr/bin/env python3
"""Reproducible weekly performance report for Mercado 930 & Andrew Trades Daily.

Gathers:
  1. YouTube Data API v3 + Analytics API v2 via the read-only GitHub Actions workflow
     (youtube-analytics-readonly.yml).
  2. Click tracker stats (human vs bot) from clicks.db (local or via SSH to Vultr VPS)
     plus Telegram bot /start & /lotaje events from telegram_events.sqlite.
  3. Telegram @mercado930 channel member count via Bot API ($MERCADO930_BOT_TOKEN).
  4. Multiclip published ledger (automation/state/multiclip_published.json) joined with
     YouTube video metrics to compare views & retention by hook_type.

Notes explicitly which metrics require agent connectors (Buffer for TikTok EN, X API
for @andreshiguera, and affiliate portal CSV exports for Whop/Crucial Markets/TradingView).
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bot import click_tracker as ct  # noqa: E402

AST = timezone(timedelta(hours=-4))
DEFAULT_REPO = "andygold777/mercado930"
DEFAULT_LEDGER = HERE / "state" / "multiclip_published.json"
DEFAULT_OUT_DIR = Path("/workspace/reports")


def fetch_latest_yt_analytics(repo: str = DEFAULT_REPO, trigger: bool = False, days: int = 7) -> dict[str, Any]:
    """Read the latest completed youtube-analytics-readonly.yml run (optionally triggering a fresh one)."""
    if trigger:
        now_ast = datetime.now(AST).date()
        start = (now_ast - timedelta(days=max(1, days))).isoformat()
        end = now_ast.isoformat()
        subprocess.run(
            [
                "gh", "workflow", "run", "youtube-analytics-readonly.yml",
                "-R", repo,
                "-f", f"start_date={start}",
                "-f", f"end_date={end}",
            ],
            check=True,
        )
    runs_raw = subprocess.check_output(
        [
            "gh", "run", "list", "-R", repo,
            "--workflow", "youtube-analytics-readonly.yml",
            "--status", "completed",
            "--limit", "1",
            "--json", "databaseId,createdAt,conclusion",
        ],
        text=True,
    )
    runs = json.loads(runs_raw)
    if not runs:
        return {"available": False, "error": "No completed youtube-analytics-readonly.yml runs found"}
    run_id = str(runs[0]["databaseId"])
    log_text = subprocess.check_output(
        ["gh", "run", "view", run_id, "-R", repo, "--log"],
        text=True,
    )
    capture = False
    lines: list[str] = []
    for line in log_text.splitlines():
        if "===ANALYTICS_JSON_START===" in line:
            capture = True
            continue
        if "===ANALYTICS_JSON_END===" in line:
            break
        if capture:
            # Strip GitHub Actions timestamp prefix if present
            idx = line.find('{"tokeninfo_status"')
            lines.append(line[idx:] if idx >= 0 else line)
    if not lines:
        return {"available": False, "run_id": run_id, "error": "ANALYTICS_JSON markers not found in log"}
    data = json.loads("\n".join(lines))
    data["run_id"] = run_id
    data["available"] = True
    return data


def summarize_local_clicks(db_path: str | Path) -> dict[str, Any]:
    rows = ct.load_clicks(db_path)
    annotated = ct.annotate_bot_clicks(rows)
    human = [r for r in annotated if not r["is_bot"]]
    bots = [r for r in annotated if r["is_bot"]]

    by_slug: dict[str, dict[str, int]] = {}
    for slug in sorted({r["slug"] for r in annotated}):
        h_rows = [r for r in human if r["slug"] == slug]
        b_rows = [r for r in bots if r["slug"] == slug]
        by_slug[slug] = {
            "human_clicks": len(h_rows),
            "human_unique_ip": len({r["ip_hash"] for r in h_rows if r.get("ip_hash")}),
            "bot_clicks": len(b_rows),
            "total": len(h_rows) + len(b_rows),
        }

    by_source = Counter(f"{r.get('utm_source') or '(none)'}/{r.get('src') or '(none)'}" for r in human)
    bot_reasons = Counter(r.get("bot_reason") or "unknown" for r in bots)
    return {
        "total_rows": len(annotated),
        "human_clicks": len(human),
        "human_unique_ip": len({r["ip_hash"] for r in human if r.get("ip_hash")}),
        "bot_clicks": len(bots),
        "by_slug": by_slug,
        "human_by_source": dict(by_source),
        "bot_reasons": dict(bot_reasons),
    }


def fetch_telegram_member_count(channel: str = "@mercado930") -> dict[str, Any]:
    token = (os.environ.get("MERCADO930_BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    if not token:
        return {"available": False, "error": "MERCADO930_BOT_TOKEN not set"}
    url = f"https://api.telegram.org/bot{token}/getChatMemberCount?chat_id={channel}"
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return {"available": bool(data.get("ok")), "channel": channel, "member_count": data.get("result")}
    except Exception as exc:
        return {"available": False, "channel": channel, "error": str(exc)}


def aggregate_by_hook_type(
    ledger: dict[str, Any],
    es_videos: list[dict[str, Any]],
    video_analytics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Join published multiclip ledger with YouTube video stats & analytics by hook_type."""
    vid_stats = {str(v.get("id") or ""): v for v in es_videos if isinstance(v, dict)}
    ana_by_vid: dict[str, dict[str, Any]] = {}
    if isinstance(video_analytics, dict) and video_analytics.get("status") == 200:
        data = video_analytics.get("data") or {}
        headers = [h.get("name") for h in data.get("columnHeaders", [])]
        for row in data.get("rows", []):
            rec = dict(zip(headers, row))
            vid = str(rec.get("video") or "")
            if vid:
                ana_by_vid[vid] = rec

    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entries in (ledger.get("days") or {}).values():
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            vid = str(entry.get("youtube_video_id") or "")
            htype = str(entry.get("hook_type") or "unclassified").strip().lower()
            st = vid_stats.get(vid, {})
            ana = ana_by_vid.get(vid, {})
            buckets[htype].append(
                {
                    "youtube_video_id": vid,
                    "title": st.get("title") or entry.get("title"),
                    "views": st.get("viewCount") if st else ana.get("views"),
                    "avg_view_duration_s": ana.get("averageViewDuration"),
                    "avg_view_pct": ana.get("averageViewPercentage"),
                }
            )

    summary: dict[str, Any] = {}
    for htype, items in sorted(buckets.items()):
        views_list = [int(i["views"]) for i in items if i.get("views") is not None]
        dur_list = [float(i["avg_view_duration_s"]) for i in items if i.get("avg_view_duration_s") is not None]
        pct_list = [float(i["avg_view_pct"]) for i in items if i.get("avg_view_pct") is not None]
        summary[htype] = {
            "clips": len(items),
            "total_views": sum(views_list),
            "avg_views": round(sum(views_list) / len(views_list), 2) if views_list else 0.0,
            "avg_view_duration_s": round(sum(dur_list) / len(dur_list), 2) if dur_list else None,
            "avg_view_pct": round(sum(pct_list) / len(pct_list), 2) if pct_list else None,
        }
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build reproducible weekly Shorts performance JSON report")
    parser.add_argument("--repo", default=DEFAULT_REPO)
    parser.add_argument("--trigger-yt", action="store_true", help="Dispatch youtube-analytics-readonly.yml before reading")
    parser.add_argument("--clicks-db", default="", help="Local path to clicks.db (optional)")
    parser.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    parser.add_argument("--out", default="")
    args = parser.parse_args(argv)

    yt = fetch_latest_yt_analytics(repo=args.repo, trigger=args.trigger_yt)
    ledger_path = Path(args.ledger)
    ledger = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.is_file() else {}
    hook_breakdown = aggregate_by_hook_type(
        ledger,
        yt.get("es_videos", []) if isinstance(yt, dict) else [],
        yt.get("video_analytics") if isinstance(yt, dict) else None,
    )
    clicks_summary = (
        summarize_local_clicks(args.clicks_db)
        if args.clicks_db and Path(args.clicks_db).is_file()
        else {"available": False, "note": "Pass --clicks-db after copying /var/lib/mercado930/clicks.db from Vultr VPS"}
    )
    tg = fetch_telegram_member_count()

    today_ast = datetime.now(AST).date().isoformat()
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "report_date_ast": today_ast,
        "youtube": yt,
        "hook_type_performance": hook_breakdown,
        "clicks": clicks_summary,
        "telegram": tg,
        "agent_connectors_needed": {
            "tiktok_en": "Buffer MCP connector (listPosts with includeMetrics=true on org 6b2ef5e2a5ce6d526cb71252, channel 6b30706d01be4a856c141adb)",
            "x_andreshiguera": "X MCP connector (getUsersPosts for user 59868964 with public_metrics)",
            "affiliate_conversions": "Manual CSV export or signed-in browser check of Whop (VG), Crucial Markets IB, and TradingView partner portals",
        },
    }

    out_path = Path(args.out) if args.out else (DEFAULT_OUT_DIR / f"weekly_report_{today_ast}.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote weekly report to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
