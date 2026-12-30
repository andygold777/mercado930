#!/usr/bin/env python3
"""Summarize Mercado 930 click-tracker SQLite rows (with human vs. bot split).

Usage:
  python3 automation/click_stats.py
  python3 automation/click_stats.py --days 7 --db /var/lib/mercado930/clicks.db
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
BOT_DIR = REPO / "bot"
if str(BOT_DIR) not in sys.path:
    sys.path.insert(0, str(BOT_DIR))

import click_tracker as ct  # noqa: E402

DEFAULT_DB = REPO / "bot" / "cache" / "clicks.sqlite"
VPS_DEFAULT_DB = Path("/var/lib/mercado930/clicks.db")


def resolve_db_path(override: str | Path | None = None) -> Path | None:
    if override:
        return Path(override)
    env = (os.environ.get("CLICK_DB_PATH") or "").strip()
    if env:
        return Path(env)
    if VPS_DEFAULT_DB.exists():
        return VPS_DEFAULT_DB
    if DEFAULT_DB.exists():
        return DEFAULT_DB
    return None


def _parse_ts(value: str) -> datetime | None:
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc)


def load_recent_clicks(
    db_path: str | Path,
    days: int = 7,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    path = Path(db_path)
    if not path.exists():
        return []
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=max(1, int(days)))
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(clicks)").fetchall()}
        if not cols:
            return []
        wanted = [
            c for c in (
                "id", "ts", "slug", "src", "hook_id", "video_id",
                "utm_source", "utm_medium", "utm_campaign", "utm_content",
                "user_agent", "ip_hash", "is_bot", "bot_reason",
            )
            if c in cols
        ]
        rows = conn.execute(f"SELECT {', '.join(wanted)} FROM clicks ORDER BY id ASC").fetchall()
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    out: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        stamp = _parse_ts(str(item.get("ts") or ""))
        if stamp is None or stamp < cutoff:
            continue
        out.append(item)
    return out


def _count(rows: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        label = str(row.get(key) or "").strip() or "(none)"
        counts[label] = counts.get(label, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


def summarize_clicks(
    db_path: str | Path | None = None,
    days: int = 7,
    now: datetime | None = None,
) -> dict[str, Any]:
    path = resolve_db_path(db_path)
    empty = {
        "ok": True,
        "available": False,
        "days": int(days),
        "total": 0,
        "human_total": 0,
        "bot_total": 0,
        "by_slug": {},
        "human_by_slug": {},
        "bot_by_slug": {},
        "by_src": {},
        "by_hook_id": {},
        "by_utm_content": {},
        "human_by_utm_content": {},
        "top_hook_id": "",
        "top_utm_content": "",
        "db_path": str(path) if path else "",
    }
    if path is None or not path.exists():
        return empty
    rows = ct.annotate_bot_clicks(load_recent_clicks(path, days=days, now=now))
    human_rows = [r for r in rows if not r.get("is_bot")]
    bot_rows = [r for r in rows if r.get("is_bot")]
    by_hook = _count(human_rows or rows, "hook_id")
    by_utm = _count(rows, "utm_content")
    human_by_utm = _count(human_rows, "utm_content")
    ranked_hooks = [(hook, n) for hook, n in by_hook.items() if hook != "(none)"]
    ranked_utm = [(key, n) for key, n in (human_by_utm or by_utm).items() if key != "(none)"]
    top_hook = ranked_hooks[0][0] if ranked_hooks else ""
    top_utm = ranked_utm[0][0] if ranked_utm else ""
    return {
        "ok": True,
        "available": True,
        "days": int(days),
        "total": len(rows),
        "human_total": len(human_rows),
        "bot_total": len(bot_rows),
        "by_slug": _count(rows, "slug"),
        "human_by_slug": _count(human_rows, "slug"),
        "bot_by_slug": _count(bot_rows, "slug"),
        "by_src": _count(rows, "src"),
        "by_hook_id": by_hook,
        "by_utm_content": by_utm,
        "human_by_utm_content": human_by_utm,
        "top_hook_id": top_hook,
        "top_utm_content": top_utm,
        "db_path": str(path),
    }


def hook_click_counts(
    db_path: str | Path | None = None,
    days: int = 7,
    now: datetime | None = None,
) -> dict[str, int]:
    summary = summarize_clicks(db_path=db_path, days=days, now=now)
    counts: dict[str, int] = {}
    for hook, n in (summary.get("by_hook_id") or {}).items():
        if hook and hook != "(none)":
            counts[str(hook)] = int(n)
    return counts


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Summarize Mercado 930 tracked clicks")
    parser.add_argument("--db", default=None)
    parser.add_argument("--days", type=int, default=7)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    report = summarize_clicks(db_path=args.db, days=args.days)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
