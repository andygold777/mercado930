#!/usr/bin/env python3
"""Viral-Trend Discovery & Credited Reaction Card Builder for Mercado 930.

Finds trending trading claims/topics from public YouTube trading Shorts and/or
X public search exports (fetched via the X connector), and builds copyright-safe,
credited reaction_card payloads for multiclip_engine.py (hook_type='reaction',
render_mode='reaction').

We NEVER repost third-party videos wholesale. Instead, the first ~3.2s displays
a clean, credited on-screen quote card with the trending claim and @handle
attribution, followed immediately by Coach Zuri's real live footage & rule.

CLI:
  python automation/viral_trends.py youtube --query "day trading mistakes shorts" --limit 8
  python automation/viral_trends.py rank-x --input /tmp/x_posts.json --limit 5
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

VALID_PLATFORMS: frozenset[str] = frozenset({"X", "YouTube", "TikTok"})
MAX_CLAIM_CHARS = 120


@dataclass(frozen=True)
class TrendingItem:
    platform: str
    author_handle: str
    text: str
    url: str
    score: float
    views: int = 0
    likes: int = 0
    reposts: int = 0
    created_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def normalize_handle(raw: str, *, platform: str = "X") -> str:
    clean = re.sub(r"\s+", "", str(raw or "").strip())
    if not clean:
        return ""
    if platform in {"X", "TikTok"} and not clean.startswith("@"):
        return f"@{clean}"
    return clean


def rank_x_posts(payload: dict[str, Any] | list[dict[str, Any]], *, limit: int = 5) -> list[TrendingItem]:
    """Rank X search_posts_all output (or a list of simplified post dicts) by engagement."""
    users_by_id: dict[str, str] = {}
    if isinstance(payload, dict):
        for u in (payload.get("includes") or {}).get("users") or []:
            if isinstance(u, dict) and u.get("id") and u.get("username"):
                users_by_id[str(u["id"])] = str(u["username"])
        rows = payload.get("data") or []
    elif isinstance(payload, list):
        rows = payload
    else:
        rows = []

    items: list[TrendingItem] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        text = re.sub(r"\s+", " ", str(row.get("text") or "").strip())
        if len(text) < 20:
            continue
        metrics = row.get("public_metrics") or {}
        likes = int(metrics.get("like_count", row.get("likes", 0)) or 0)
        reposts = int(metrics.get("retweet_count", row.get("reposts", 0)) or 0)
        impressions = int(metrics.get("impression_count", row.get("impressions", 0)) or 0)
        score = float(likes + 2 * reposts + impressions / 500.0)
        username = (
            str(row.get("username") or "").strip()
            or users_by_id.get(str(row.get("author_id") or ""), "")
        )
        handle = normalize_handle(username or "trader", platform="X")
        post_id = str(row.get("id") or "").strip()
        url = f"https://x.com/i/status/{post_id}" if post_id else str(row.get("url") or "")
        items.append(
            TrendingItem(
                platform="X",
                author_handle=handle,
                text=text,
                url=url,
                score=round(score, 2),
                views=impressions,
                likes=likes,
                reposts=reposts,
                created_at=str(row.get("created_at") or ""),
            )
        )
    items.sort(key=lambda x: x.score, reverse=True)
    return items[: max(1, limit)]


def fetch_trending_youtube_trading_shorts(
    query: str = "day trading mistake shorts",
    *,
    limit: int = 8,
    timeout_s: int = 25,
) -> list[TrendingItem]:
    """Fetch public YouTube search results for trading Shorts via yt-dlp flat-playlist (metadata only)."""
    yt_dlp = shutil.which("yt-dlp") or "/workspace/mercado930-v4-venv/bin/yt-dlp"
    if not Path(yt_dlp).exists() and not shutil.which("yt-dlp"):
        return []
    cmd = [
        yt_dlp,
        "--flat-playlist",
        "--dump-json",
        "--no-warnings",
        f"ytsearch{max(1, limit)}:{query}",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
    except Exception:
        return []
    if proc.returncode != 0:
        return []
    items: list[TrendingItem] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        title = str(row.get("title") or "").strip()
        channel = str(row.get("channel") or row.get("uploader") or "").strip()
        vid = str(row.get("id") or "").strip()
        views = int(row.get("view_count") or 0)
        if not title or not vid:
            continue
        items.append(
            TrendingItem(
                platform="YouTube",
                author_handle=channel or "YouTube",
                text=title,
                url=f"https://www.youtube.com/watch?v={vid}",
                score=float(views),
                views=views,
            )
        )
    items.sort(key=lambda x: x.score, reverse=True)
    return items[: max(1, limit)]


def build_reaction_card(
    *,
    source_platform: str,
    author_handle: str,
    claim_es: str,
    response_label_es: str = "REACCIÓN • REGLA DE ZURI",
    credit_line: str | None = None,
) -> dict[str, str]:
    """Build a validated, copyright-safe on-screen reaction_card dict for edit_plan.json."""
    plat = str(source_platform or "").strip()
    if plat not in VALID_PLATFORMS:
        raise ValueError(f"Unsupported source_platform: {plat}")
    handle = normalize_handle(author_handle, platform=plat)
    if not handle:
        raise ValueError("author_handle is required for on-screen credit")
    claim = re.sub(r"\s+", " ", str(claim_es or "").strip())
    if not claim:
        raise ValueError("claim_es is required")
    if len(claim) > MAX_CLAIM_CHARS:
        raise ValueError(f"claim_es exceeds {MAX_CLAIM_CHARS} chars ({len(claim)})")
    default_credit = f"Post viral en {plat} · {handle}" if plat == "X" else f"Tendencia en {plat} · {handle}"
    return {
        "source_platform": plat,
        "author_handle": handle,
        "claim_es": claim,
        "credit_line": str(credit_line or default_credit).strip(),
        "response_label_es": str(response_label_es or "REACCIÓN • REGLA DE ZURI").strip(),
    }


def validate_reaction_card(card: Any) -> list[str]:
    """Validate a reaction_card dict from an edit plan. Returns list of error strings."""
    if not isinstance(card, dict):
        return ["reaction_card_must_be_object"]
    errors: list[str] = []
    plat = str(card.get("source_platform") or "").strip()
    if plat not in VALID_PLATFORMS:
        errors.append(f"invalid_reaction_platform:{plat}")
    handle = str(card.get("author_handle") or "").strip()
    if not handle:
        errors.append("missing_reaction_author_handle")
    claim = str(card.get("claim_es") or "").strip()
    if not claim:
        errors.append("missing_reaction_claim_es")
    elif len(claim) > MAX_CLAIM_CHARS:
        errors.append(f"reaction_claim_es_too_long({len(claim)})")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mercado 930 Viral-Trend Reaction Helper")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_yt = sub.add_parser("youtube", help="Find trending public YouTube trading Shorts")
    p_yt.add_argument("--query", default="day trading mistake shorts")
    p_yt.add_argument("--limit", type=int, default=8)

    p_x = sub.add_parser("rank-x", help="Rank X search_posts_all JSON export by engagement")
    p_x.add_argument("--input", required=True, help="Path to JSON file from X search")
    p_x.add_argument("--limit", type=int, default=5)

    args = parser.parse_args(argv)
    if args.cmd == "youtube":
        items = fetch_trending_youtube_trading_shorts(args.query, limit=args.limit)
        print(json.dumps([i.to_dict() for i in items], indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "rank-x":
        raw = json.loads(Path(args.input).read_text(encoding="utf-8"))
        items = rank_x_posts(raw, limit=args.limit)
        print(json.dumps([i.to_dict() for i in items], indent=2, ensure_ascii=False))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
