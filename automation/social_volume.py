#!/usr/bin/env python3
"""Daily social volume planner for TikTok EN (up to 4/day) and X ES (2-3/day).

Respects Buffer Free Plan limits (verified live via Buffer MCP):
  - Max 3 connected channels
  - Max 10 scheduled posts per channel in queue at any time

Design:
  - TikTok EN (@andrewtradesdaily, channel 6b30706d01be4a856c141adb):
    up to 4 posts/day spaced ~3.5 hours apart between 10:00 and 20:30 AST.
  - X (@andreshiguera, channel 6b307969ff36e1dda2f2ec16):
    2-3 posts/day tied to the day's main lessons (session / training), each
    carrying a tracked utm_source=x link (https://207-246-95-46.sslip.io/go/empieza?...)
    with zero hype, zero English leaks, no RPG words, and a single "Solo educativo.".
"""
from __future__ import annotations

import datetime as dt
import re
import sys
import urllib.parse
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import multiclip_publish as mp

BUFFER_FREE_MAX_QUEUED_PER_CHANNEL = 10
BUFFER_TIKTOK_EN_CHANNEL_ID = "6b30706d01be4a856c141adb"
BUFFER_X_CHANNEL_ID = "6b307969ff36e1dda2f2ec16"

MAX_TIKTOK_EN_PER_DAY = 4
MIN_X_POSTS_PER_DAY = 2
MAX_X_POSTS_PER_DAY = 3

TIKTOK_EN_SCHEDULE_AST: tuple[str, ...] = ("10:00", "13:30", "17:00", "20:30")
X_LESSON_SCHEDULE_AST: tuple[str, ...] = ("09:45", "14:45", "19:45")

TRACKER_EMPIEZA_BASE = "https://207-246-95-46.sslip.io/go/empieza"

_BANNED_X_RE = re.compile(
    r"\b(garantiz\w*|dinero\s+f[aá]cil|hazte\s+rico|millonario|100%\s*(?:ganad|win)|"
    r"gremio|guild|quest|raid|en\s+bio)\b",
    re.IGNORECASE,
)


def available_buffer_slots(
    current_queued: int,
    *,
    max_queued: int = BUFFER_FREE_MAX_QUEUED_PER_CHANNEL,
) -> int:
    """Return how many new posts can be queued on a Buffer Free channel."""
    return max(0, int(max_queued) - max(0, int(current_queued)))


def can_queue_on_buffer(
    current_queued: int,
    to_add: int,
    *,
    max_queued: int = BUFFER_FREE_MAX_QUEUED_PER_CHANNEL,
) -> bool:
    return int(to_add) <= available_buffer_slots(current_queued, max_queued=max_queued)


def build_x_tracker_url(*, utm_content: str, utm_campaign: str = "daily_lesson") -> str:
    params = urllib.parse.urlencode({
        "src": "x",
        "utm_source": "x",
        "utm_medium": "social",
        "utm_campaign": utm_campaign,
        "utm_content": utm_content,
    })
    return f"{TRACKER_EMPIEZA_BASE}?{params}"


def compute_tiktok_en_schedule(
    count: int,
    *,
    now: dt.datetime | None = None,
    current_queued: int = 0,
    schedule_times_ast: tuple[str, ...] | list[str] | None = None,
) -> list[dict[str, str]]:
    """Compute up to 4 spaced TikTok EN publish slots respecting Buffer's 10-post queue cap."""
    capped = min(max(0, int(count)), MAX_TIKTOK_EN_PER_DAY, available_buffer_slots(current_queued))
    if capped <= 0:
        return []
    return mp.compute_publish_schedule(
        capped,
        now=now,
        schedule_times_ast=list(schedule_times_ast or TIKTOK_EN_SCHEDULE_AST),
        spacing_hours=3.0,
    )


def build_lesson_x_post(
    lesson: dict[str, Any],
    *,
    slot_index: int = 0,
) -> dict[str, Any]:
    """Build a compliant <=280-char Spanish X post tied to one main daily lesson."""
    hook = str(lesson.get("proposed_hook") or lesson.get("title") or "").strip()
    hook = re.sub(r"\s*#Shorts\b", "", hook, flags=re.IGNORECASE).strip()
    summary = str(lesson.get("lesson_summary_es") or lesson.get("lesson_rule") or "").strip()
    slug_raw = str(lesson.get("id") or lesson.get("backlog_id") or lesson.get("youtube_video_id") or f"lesson_{slot_index + 1}")
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", slug_raw).strip("_").lower()[:40] or f"lesson_{slot_index + 1}"
    url = build_x_tracker_url(utm_content=slug)

    # X counts every URL as 23 chars via t.co, so budget body text cleanly <= 235 chars
    footer = f"\n\nEmpieza en 3 pasos: {url}\nSolo educativo."
    max_body = 280 - (len("\n\nEmpieza en 3 pasos: ") + 23 + len("\nSolo educativo."))

    if hook and summary:
        body = f"{hook}\n\n{summary}"
    else:
        body = hook or summary or "Disciplina y gestión de riesgo del 1% en la apertura de las 9:30 NY."

    if len(body) > max_body:
        # Prefer full hook + trimmed summary
        if hook and len(hook) + 15 < max_body:
            rem = max_body - len(hook) - 3
            body = f"{hook}\n\n{summary[:rem].rstrip(' ,.;:')}…"
        else:
            body = body[: max_body - 1].rstrip(" ,.;:") + "…"

    text = f"{body}{footer}"
    if _BANNED_X_RE.search(text):
        raise ValueError(f"X post failed compliance filter: {text!r}")
    if text.count("Solo educativo.") != 1:
        raise ValueError(f"X post must contain exactly one 'Solo educativo.': {text!r}")

    return {
        "channel_id": BUFFER_X_CHANNEL_ID,
        "text": text,
        "tracker_url": url,
        "utm_content": slug,
        "lesson_id": slug_raw,
    }


def build_daily_social_plan(
    *,
    tiktok_clips: list[dict[str, Any]],
    main_lessons: list[dict[str, Any]],
    now: dt.datetime | None = None,
    tiktok_queued: int = 0,
    x_queued: int = 0,
) -> dict[str, Any]:
    """Build today's Buffer-ready plan for TikTok EN (<=4/day) and X ES (2-3/day)."""
    tt_slots = compute_tiktok_en_schedule(
        len(tiktok_clips), now=now, current_queued=tiktok_queued
    )
    tiktok_plan = []
    for idx, slot in enumerate(tt_slots):
        clip = tiktok_clips[idx]
        tiktok_plan.append({
            "channel_id": BUFFER_TIKTOK_EN_CHANNEL_ID,
            "clip": clip,
            "publish_at_utc": slot["publish_at_utc"],
            "publish_at_ast": slot["publish_at_ast"],
        })

    x_cap = min(len(main_lessons), MAX_X_POSTS_PER_DAY, available_buffer_slots(x_queued))
    x_slots = mp.compute_publish_schedule(
        x_cap,
        now=now,
        schedule_times_ast=list(X_LESSON_SCHEDULE_AST),
        spacing_hours=4.0,
    )
    x_plan = []
    for idx, slot in enumerate(x_slots):
        post = build_lesson_x_post(main_lessons[idx], slot_index=idx)
        post["publish_at_utc"] = slot["publish_at_utc"]
        post["publish_at_ast"] = slot["publish_at_ast"]
        x_plan.append(post)

    return {
        "date_ast": mp.ast_date_str(now),
        "buffer_free_max_queued_per_channel": BUFFER_FREE_MAX_QUEUED_PER_CHANNEL,
        "tiktok_en": tiktok_plan,
        "x_es": x_plan,
    }
