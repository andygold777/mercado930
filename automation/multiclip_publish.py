#!/usr/bin/env python3
"""Mercado 930 Multi-Clip Publishing Pipeline (YouTube Shorts, ES).

Single-command CLI for the daily agent + GitHub Actions uploader:
  1. list-sessions : list recent Coach Zuri lives not yet clipped & dump transcripts
  2. run           : edit_plan.json -> render -> technical verify -> schedule -> upload
                     (uploads directly if YT_* secrets are in env, otherwise stages via
                     a temporary GitHub prerelease and triggers multiclip-publish.yml)
  3. upload-batch  : upload a staged batch_payload.json + mp4s directly to YouTube
                     (used inside .github/workflows/multiclip-publish.yml)

Guardrails:
  - Max 3 ES multiclip uploads per AST day (America/Puerto_Rico, UTC-4).
  - Idempotent per clip key (video_id:start-end) + +/-5s overlap check: never re-upload
    the same Coach Zuri moment ever.
  - 14-day no-repeat titles (checked against multiclip_published.json and published_days/es.json).
  - Strict technical verification: 40-55s duration, 0 black flashes, 0 dead-air silences >0.8s,
    animated raw PiP motion, zero English leaks, zero profit promises.
  - Copy compliance: Spanish-only, single weekday-rotating CTA (Mon/Wed calculator, Tue/Thu
    Telegram, Fri Vector Games + Crucial Markets), tracked links via sslip.io/go/<slug>,
    "en el perfil" (never "en bio"), affiliate disclosure, single "Solo educativo.".
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import conversion_upgrade as cu
import multiclip_engine as me
import shorts_engine as se
import zuri_live_clipper as zlc

AST_TZ = dt.timezone(dt.timedelta(hours=-4))
# YouTube Data API v3 default project quota is 10,000 units/day:
# 5 uploads/day (1 challenge ~1,652u + 4 Zuri Shorts w/ 2 playlists ~6,812u = 8,464u)
# plus community-comments (<=150u) + youtube-comment-replies (~516-766u) = ~9,130-9,380u/day,
# leaving safe headroom. 6 uploads/day would exceed 10,000u/day once playlists & comments run.
MAX_ES_MULTICLIP_PER_DAY = 5
VALID_CONTENT_TYPES: tuple[str, ...] = ("session", "training", "challenge")
DAILY_CATEGORY_TARGETS: dict[str, int] = {
    "challenge": 1,
    "session": 2,
    "training": 2,
}
TITLE_NO_REPEAT_DAYS = 14
RECYCLE_MIN_AGE_DAYS = 14
RECYCLE_COOLDOWN_DAYS = 3
MIN_CLIP_DURATION_S = 40.0
MAX_CLIP_DURATION_S = 55.0
MOMENT_OVERLAP_TOLERANCE_S = 5.0
DEFAULT_SCHEDULE_TIMES_AST: tuple[str, ...] = ("09:30", "12:00", "14:30", "17:00", "19:30")
DEFAULT_STATE_PATH = HERE / "state" / "multiclip_published.json"
DEFAULT_CLIP_HISTORY_PATH = HERE / "state" / "zuri_clip_history.json"
DEFAULT_PUBLISHED_DAYS_DIR = HERE / "state" / "published_days"
DEFAULT_GITHUB_REPO = "andygold777/mercado930"
MULTICLIP_WORKFLOW_FILE = "multiclip-publish.yml"

TRACKER_BASE = "https://207-246-95-46.sslip.io/go"
AFFILIATE_DISCLOSURE_ES = "Algunos enlaces son de afiliado y puedo recibir comisión sin costo extra para ti."
EDUCATIONAL_DISCLAIMER_ES = "Solo educativo."

_PROFIT_PROMISE_RE = re.compile(
    r"\b(?:guaranteed\s+profits?|ganancias\s+garantizadas|dinero\s+f[aá]cil|"
    r"hazte\s+rico|te\s+har[aá]s\s+rico|100%\s+seguro|sin\s+riesgo|"
    r"duplica\s+tu\s+cuenta|triplica\s+tu\s+cuenta|ingresos\s+garantizados|"
    r"en\s+bio)\b",
    re.IGNORECASE,
)

_RPG_BANNED_RE = re.compile(r"\b(?:guild|quest|raid|gremio)\b", re.IGNORECASE)


def log(msg: str) -> None:
    print(f"[multiclip_publish] {msg}", flush=True)


def ast_now(now: dt.datetime | None = None) -> dt.datetime:
    base = now or dt.datetime.now(dt.timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=dt.timezone.utc)
    return base.astimezone(AST_TZ)


def ast_date_str(now: dt.datetime | None = None) -> str:
    return ast_now(now).date().isoformat()


def make_clip_key(video_id: str, start_s: float, end_s: float) -> str:
    vid = str(video_id or "").strip()
    if not vid:
        raise ValueError("video_id is required for clip_key")
    st = int(round(float(start_s)))
    en = int(round(float(end_s)))
    return f"{vid}:{st}-{en}"


def normalize_title(title: str) -> str:
    return re.sub(r"\s+", " ", str(title or "").strip()).lower()


# ---------------------------------------------------------------------------
# State persistence & guardrails
# ---------------------------------------------------------------------------
def load_multiclip_state(state_path: Path | None = None) -> dict[str, Any]:
    path = Path(state_path) if state_path is not None else DEFAULT_STATE_PATH
    if not path.exists():
        return {"version": 1, "updated_at": "", "days": {}, "used_clip_keys": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("state must be dict")
        data.setdefault("version", 1)
        data.setdefault("updated_at", "")
        if not isinstance(data.get("days"), dict):
            data["days"] = {}
        if not isinstance(data.get("used_clip_keys"), dict):
            data["used_clip_keys"] = {}
        return data
    except Exception:
        return {"version": 1, "updated_at": "", "days": {}, "used_clip_keys": {}}


def save_multiclip_state(state: dict[str, Any], state_path: Path | None = None) -> Path:
    path = Path(state_path) if state_path is not None else DEFAULT_STATE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    state["version"] = 1
    state["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    days = state.get("days") or {}
    if isinstance(days, dict) and len(days) > 90:
        keep_keys = sorted(days.keys())[-90:]
        state["days"] = {k: days[k] for k in keep_keys}
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def normalize_content_type(raw: str | None, *, render_mode: str = "", title: str = "") -> str:
    """Normalize ledger content_type into session | training | challenge."""
    val = str(raw or "").strip().lower()
    if val in VALID_CONTENT_TYPES:
        return val
    if (
        str(render_mode or "").strip().lower() == "challenge_episode"
        or str(title or "").strip().lower().startswith("reto demo $500")
    ):
        return "challenge"
    return "session"


def uploads_count_for_day(day_str: str, *, state_path: Path | None = None) -> int:
    state = load_multiclip_state(state_path)
    entries = state.get("days", {}).get(day_str, [])
    return len(entries) if isinstance(entries, list) else 0


def daily_category_counts(day_str: str, *, state_path: Path | None = None) -> dict[str, int]:
    """Return per-category upload counts (session, training, challenge) for an AST day."""
    state = load_multiclip_state(state_path)
    counts = {k: 0 for k in VALID_CONTENT_TYPES}
    for entry in state.get("days", {}).get(day_str, []) or []:
        if not isinstance(entry, dict):
            continue
        ct = normalize_content_type(
            entry.get("content_type"),
            render_mode=str(entry.get("render_mode") or ""),
            title=str(entry.get("title") or ""),
        )
        counts[ct] += 1
    return counts


def remaining_daily_slots(
    now: dt.datetime | None = None,
    *,
    max_per_day: int = MAX_ES_MULTICLIP_PER_DAY,
    state_path: Path | None = None,
) -> int:
    day = ast_date_str(now)
    used = uploads_count_for_day(day, state_path=state_path)
    return max(0, int(max_per_day) - used)


def is_clip_already_published(
    video_id: str,
    start_s: float,
    end_s: float,
    *,
    state_path: Path | None = None,
    tolerance_s: float = MOMENT_OVERLAP_TOLERANCE_S,
) -> tuple[bool, str]:
    """Return (already_published, reason). Blocks exact key OR overlapping moment on same video_id."""
    state = load_multiclip_state(state_path)
    used = state.get("used_clip_keys") or {}
    key = make_clip_key(video_id, start_s, end_s)
    if key in used:
        return True, f"exact_clip_key_exists:{key}"

    vid = str(video_id or "").strip()
    st = float(start_s)
    en = float(end_s)
    for existing_key, meta in used.items():
        if not isinstance(meta, dict):
            continue
        if str(meta.get("video_id") or "").strip() != vid:
            continue
        try:
            est = float(meta.get("start_s", -1e9))
            een = float(meta.get("end_s", -1e9))
        except (TypeError, ValueError):
            continue
        overlap = min(en, een) - max(st, est)
        if overlap > max(0.0, tolerance_s):
            return True, f"overlapping_moment_exists:{existing_key}(overlap={overlap:.1f}s)"
        if abs(st - est) <= tolerance_s and abs(en - een) <= tolerance_s:
            return True, f"near_identical_moment:{existing_key}"
    return False, ""


def recent_titles_set(
    now: dt.datetime | None = None,
    *,
    days: int = TITLE_NO_REPEAT_DAYS,
    state_path: Path | None = None,
    published_days_dir: Path | None = None,
) -> set[str]:
    """Collect normalized lowercase titles published in the last N AST days across multiclip + legacy."""
    today = ast_now(now).date()
    cutoff = today - dt.timedelta(days=max(1, int(days)))
    seen: set[str] = set()

    state = load_multiclip_state(state_path)
    for day_str, entries in (state.get("days") or {}).items():
        try:
            d = dt.date.fromisoformat(str(day_str)[:10])
        except ValueError:
            continue
        if d >= cutoff and isinstance(entries, list):
            for item in entries:
                if isinstance(item, dict):
                    t = normalize_title(item.get("title") or "")
                    if t:
                        seen.add(t)

    pdir = Path(published_days_dir) if published_days_dir is not None else DEFAULT_PUBLISHED_DAYS_DIR
    legacy_path = pdir / "es.json"
    if legacy_path.exists():
        try:
            legacy = json.loads(legacy_path.read_text(encoding="utf-8"))
            if isinstance(legacy, dict):
                for day_str, info in legacy.items():
                    try:
                        d = dt.date.fromisoformat(str(day_str)[:10])
                    except ValueError:
                        continue
                    if d >= cutoff and isinstance(info, dict):
                        t = normalize_title(info.get("title") or "")
                        if t:
                            seen.add(t)
        except Exception:
            pass
    return seen




# ---------------------------------------------------------------------------
# Play #7 — Winner Recycling (>=14d age, new hook/title, max 1 every 3 days)
# ---------------------------------------------------------------------------
def score_clip_performance(
    entry: dict[str, Any],
    metrics_by_video_id: dict[str, dict[str, Any]] | None = None,
) -> tuple[str, float]:
    """Score a published clip using TikTok avg watch time (Buffer) if available, else YouTube views."""
    yt_vid = str(entry.get("youtube_video_id") or "").strip()
    clip_key = str(entry.get("clip_key") or "").strip()
    ext = {}
    if isinstance(metrics_by_video_id, dict):
        ext = metrics_by_video_id.get(yt_vid) or metrics_by_video_id.get(clip_key) or {}

    tt_watch = ext.get("tiktok_avg_watch_s", entry.get("tiktok_avg_watch_s"))
    try:
        if tt_watch is not None and float(tt_watch) > 0.0:
            return "tiktok_avg_watch_s", float(tt_watch)
    except (TypeError, ValueError):
        pass

    yt_views = ext.get("youtube_views", ext.get("views", entry.get("youtube_views", entry.get("views", 0))))
    try:
        return "youtube_views", float(yt_views or 0.0)
    except (TypeError, ValueError):
        return "youtube_views", 0.0


def _last_recycled_date(state: dict[str, Any]) -> dt.date | None:
    latest: dt.date | None = None
    for rec in state.get("recycled_history") or []:
        if not isinstance(rec, dict):
            continue
        raw = str(rec.get("recycled_day") or rec.get("day") or "")[:10]
        try:
            d = dt.date.fromisoformat(raw)
            if latest is None or d > latest:
                latest = d
        except ValueError:
            continue
    for day_str, entries in (state.get("days") or {}).items():
        if not isinstance(entries, list):
            continue
        if any(isinstance(e, dict) and e.get("is_recycle") for e in entries):
            try:
                d = dt.date.fromisoformat(str(day_str)[:10])
                if latest is None or d > latest:
                    latest = d
            except ValueError:
                continue
    return latest


def find_recyclable_winners(
    *,
    state_path: Path | None = None,
    now: dt.datetime | None = None,
    metrics_by_video_id: dict[str, dict[str, Any]] | None = None,
    min_age_days: int = RECYCLE_MIN_AGE_DAYS,
    cooldown_days: int = RECYCLE_COOLDOWN_DAYS,
) -> dict[str, Any]:
    """Return eligible winner clips (>=14 days old, best in their batch) ready to recycle."""
    state = load_multiclip_state(state_path)
    today = ast_now(now).date()

    last_rec = _last_recycled_date(state)
    if last_rec is not None:
        days_since = (today - last_rec).days
        if days_since < cooldown_days:
            return {
                "eligible": False,
                "reason": f"recycle_cooldown_active:last={last_rec.isoformat()},days_since={days_since},cooldown={cooldown_days}",
                "candidates": [],
            }

    recent_recycled_keys: set[str] = set()
    for rec in state.get("recycled_history") or []:
        if not isinstance(rec, dict):
            continue
        raw = str(rec.get("recycled_day") or "")[:10]
        try:
            d = dt.date.fromisoformat(raw)
            if (today - d).days < min_age_days:
                recent_recycled_keys.add(str(rec.get("original_clip_key") or ""))
        except ValueError:
            continue

    used_meta = state.get("used_clip_keys") or {}
    candidates: list[dict[str, Any]] = []
    for day_str, entries in sorted((state.get("days") or {}).items()):
        if not isinstance(entries, list) or not entries:
            continue
        try:
            d_obj = dt.date.fromisoformat(str(day_str)[:10])
        except ValueError:
            continue
        age_days = (today - d_obj).days
        if age_days < min_age_days:
            continue

        # Pick the best-performing non-recycled clip from this batch/day
        scored: list[tuple[int, float, str, dict[str, Any]]] = []
        for e in entries:
            if not isinstance(e, dict) or e.get("is_recycle"):
                continue
            ckey = str(e.get("clip_key") or "").strip()
            if not ckey or ckey in recent_recycled_keys:
                continue
            src, val = score_clip_performance(e, metrics_by_video_id)
            # Prefer TikTok avg watch time tier (1) over YouTube views tier (0) when both present
            tier = 1 if src == "tiktok_avg_watch_s" else 0
            scored.append((tier, val, src, e))

        if not scored:
            continue
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        _, best_val, best_src, best_entry = scored[0]
        ckey = str(best_entry.get("clip_key") or "")
        meta = used_meta.get(ckey) if isinstance(used_meta.get(ckey), dict) else {}
        orig_ht = str(best_entry.get("hook_type") or meta.get("hook_type") or "").strip().lower()
        suggested_hooks = [h for h in me.ROTATION_HOOK_TYPES if h != orig_ht]

        candidates.append(
            {
                "clip_key": ckey,
                "video_id": str(best_entry.get("video_id") or meta.get("video_id") or ""),
                "start_s": float(best_entry.get("start_s", meta.get("start_s", 0.0)) or 0.0),
                "end_s": float(best_entry.get("end_s", meta.get("end_s", 0.0)) or 0.0),
                "original_day": day_str,
                "age_days": age_days,
                "original_title": str(best_entry.get("title") or meta.get("title") or ""),
                "original_hook_type": orig_ht,
                "original_hook_es": str(best_entry.get("hook_es") or meta.get("hook_es") or ""),
                "metric_source": best_src,
                "metric_value": best_val,
                "suggested_new_hook_types": suggested_hooks,
            }
        )

    candidates.sort(
        key=lambda c: (1 if c["metric_source"] == "tiktok_avg_watch_s" else 0, c["metric_value"], c["age_days"]),
        reverse=True,
    )
    return {
        "eligible": len(candidates) > 0,
        "reason": "ok" if candidates else "no_batches_older_than_14d",
        "candidates": candidates,
    }


def validate_recycle_clip(
    clip_spec: dict[str, Any],
    *,
    new_title: str,
    state_path: Path | None = None,
    now: dt.datetime | None = None,
    published_days_dir: Path | None = None,
    min_age_days: int = RECYCLE_MIN_AGE_DAYS,
    cooldown_days: int = RECYCLE_COOLDOWN_DAYS,
) -> list[str]:
    """Validate a recycled clip against age (>=14d), cooldown (3d), new hook_type, new cold-open, and new title."""
    errors: list[str] = []
    state = load_multiclip_state(state_path)
    today = ast_now(now).date()

    last_rec = _last_recycled_date(state)
    if last_rec is not None and (today - last_rec).days < cooldown_days:
        errors.append(
            f"recycle_cooldown_active:last={last_rec.isoformat()},cooldown_days={cooldown_days}"
        )

    orig_key = str(clip_spec.get("recycle_of") or "").strip()
    if not orig_key:
        vid = str(clip_spec.get("video_id") or "").strip()
        orig_key = make_clip_key(vid, float(clip_spec.get("start_s", 0.0)), float(clip_spec.get("end_s", 0.0)))

    orig_meta = (state.get("used_clip_keys") or {}).get(orig_key)
    if not isinstance(orig_meta, dict):
        errors.append(f"recycle_source_not_found:{orig_key}")
        return errors

    # Determine original publish date
    orig_day_raw = str(orig_meta.get("day") or orig_meta.get("uploaded_at") or "")[:10]
    if not orig_day_raw:
        for d_str, entries in (state.get("days") or {}).items():
            if isinstance(entries, list) and any(isinstance(e, dict) and e.get("clip_key") == orig_key for e in entries):
                orig_day_raw = str(d_str)[:10]
                break
    try:
        orig_date = dt.date.fromisoformat(orig_day_raw)
        age_days = (today - orig_date).days
        if age_days < min_age_days:
            errors.append(f"recycle_too_recent:age={age_days}d,min={min_age_days}d")
    except ValueError:
        errors.append(f"recycle_missing_original_date:{orig_key}")

    orig_ht = str(orig_meta.get("hook_type") or "").strip().lower()
    new_ht = str(clip_spec.get("hook_type") or "").strip().lower()
    if not new_ht:
        errors.append("recycle_requires_new_hook_type")
    elif orig_ht and new_ht == orig_ht:
        errors.append(f"recycle_hook_type_must_change:{new_ht}")

    orig_hook = normalize_title(str(orig_meta.get("hook_es") or ""))
    new_hook = normalize_title(str(clip_spec.get("hook_es") or ""))
    if not new_hook:
        errors.append("recycle_requires_new_hook_es")
    elif orig_hook and new_hook == orig_hook:
        errors.append("recycle_hook_es_unchanged")

    orig_title = normalize_title(str(orig_meta.get("title") or ""))
    norm_new_title = normalize_title(new_title)
    if orig_title and norm_new_title == orig_title:
        errors.append("recycle_title_must_change")
    if norm_new_title in recent_titles_set(now, state_path=state_path, published_days_dir=published_days_dir):
        errors.append(f"recycle_title_in_{TITLE_NO_REPEAT_DAYS}d_window:{new_title}")

    return errors


def record_multiclip_upload(
    *,
    video_id: str,
    start_s: float,
    end_s: float,
    youtube_video_id: str,
    title: str,
    publish_at_utc: str,
    publish_at_ast: str,
    series_badge: str = "",
    template_id: str = "",
    now: dt.datetime | None = None,
    state_path: Path | None = None,
    clip_history_path: Path | None = None,
    hook_type: str | None = None,
    cold_open_at_zero: bool = False,
    loop_ending: bool = False,
    content_type: str | None = None,
    training_module: str | None = None,
    backlog_id: str | None = None,
) -> dict[str, Any]:
    state = load_multiclip_state(state_path)
    day_str = ast_date_str(now)
    key = make_clip_key(video_id, start_s, end_s)
    norm_ct = normalize_content_type(content_type, title=title)
    entry: dict[str, Any] = {
        "clip_key": key,
        "video_id": str(video_id),
        "start_s": round(float(start_s), 2),
        "end_s": round(float(end_s), 2),
        "youtube_video_id": str(youtube_video_id),
        "title": str(title).strip(),
        "content_type": norm_ct,
        "publish_at_utc": str(publish_at_utc),
        "publish_at_ast": str(publish_at_ast),
        "series_badge": str(series_badge),
        "template_id": str(template_id),
        "hook_type": (str(hook_type).strip().lower() or None) if hook_type else None,
        "cold_open_at_zero": bool(cold_open_at_zero),
        "loop_ending": bool(loop_ending),
        "uploaded_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    if training_module:
        entry["training_module"] = str(training_module)
    if backlog_id:
        entry["backlog_id"] = str(backlog_id)
    state.setdefault("days", {}).setdefault(day_str, []).append(entry)
    state.setdefault("used_clip_keys", {})[key] = entry
    save_multiclip_state(state, state_path)

    try:
        zlc.record_used_moment(
            video_id=str(video_id),
            start_s=float(start_s),
            end_s=float(end_s),
            clip_id=f"multiclip_{key}",
            lang="es",
            path=clip_history_path or DEFAULT_CLIP_HISTORY_PATH,
        )
    except Exception as exc:
        log(f"Warning: could not update zuri_clip_history.json: {exc}")
    return entry


# ---------------------------------------------------------------------------
# Schedule computation (AST -> YouTube UTC publishAt)
# ---------------------------------------------------------------------------
def compute_publish_schedule(
    count: int,
    *,
    now: dt.datetime | None = None,
    schedule_times_ast: list[str] | tuple[str, ...] | None = None,
    start_offset_min: int | None = None,
    spacing_hours: float = 2.0,
    min_lead_minutes: int = 15,
) -> list[dict[str, str]]:
    """Compute future YouTube publishAt slots (ISO-8601 UTC + AST display)."""
    if count <= 0:
        return []
    cur_ast = ast_now(now).replace(second=0, microsecond=0)
    min_first = cur_ast + dt.timedelta(minutes=max(5, int(min_lead_minutes)))
    slots_ast: list[dt.datetime] = []

    if start_offset_min is not None:
        first = cur_ast + dt.timedelta(minutes=max(min_lead_minutes, int(start_offset_min)))
        for idx in range(count):
            slots_ast.append(first + dt.timedelta(seconds=int(round(idx * float(spacing_hours) * 3600))))
    else:
        raw_times = list(schedule_times_ast or DEFAULT_SCHEDULE_TIMES_AST)
        today_d = cur_ast.date()
        parsed: list[dt.datetime] = []
        for tstr in raw_times:
            hh, mm = [int(x) for x in str(tstr).strip().split(":", 1)]
            parsed.append(dt.datetime(today_d.year, today_d.month, today_d.day, hh, mm, tzinfo=AST_TZ))
        for idx in range(count):
            if idx < len(parsed):
                cand = parsed[idx]
            else:
                cand = (slots_ast[-1] if slots_ast else min_first) + dt.timedelta(
                    seconds=int(round(float(spacing_hours) * 3600))
                )
            if idx == 0 and cand < min_first:
                cand = min_first
            elif slots_ast:
                min_next = slots_ast[-1] + dt.timedelta(seconds=int(round(float(spacing_hours) * 3600)))
                if cand < min_next:
                    cand = min_next
            slots_ast.append(cand)

    out: list[dict[str, str]] = []
    for s in slots_ast:
        s_utc = s.astimezone(dt.timezone.utc)
        out.append({
            "publish_at_utc": s_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "publish_at_ast": s.isoformat(),
        })
    return out


# ---------------------------------------------------------------------------
# Metadata & copy compliance (ES YouTube Shorts)
# ---------------------------------------------------------------------------
def _tracked_url(slug: str, *, utm_content: str, utm_campaign: str = "multiclip_daily") -> str:
    params = urllib.parse.urlencode({
        "src": "organic_short",
        "utm_source": "youtube_shorts",
        "utm_medium": "organic_short",
        "utm_campaign": utm_campaign,
        "utm_content": utm_content,
    })
    return f"{TRACKER_BASE}/{slug}?{params}"


def _weekday_cta_block_es(day: dt.date, *, utm_content: str) -> tuple[str, str]:
    """Single weekday-rotating CTA (Mon/Wed calculator, Tue/Thu Telegram, Fri VG + Crucial)."""
    cta = cu.select_cta_for_date("es", day)
    cid = cta["id"]
    if cid == "calculator":
        link = _tracked_url("calc_es", utm_content=utm_content)
        text = (
            "Calcula tu riesgo exacto al 1% antes de entrar (gratis en el perfil):\n"
            f"{link}"
        )
    elif cid == "telegram":
        link = _tracked_url("tg", utm_content=utm_content)
        text = (
            "Únete al canal de Telegram @mercado930 para el resumen diario (enlace en el perfil):\n"
            f"{link}"
        )
    else:
        vg_link = _tracked_url("vg", utm_content=utm_content)
        cm_link = _tracked_url("cm", utm_content=utm_content)
        text = (
            "Accede a las herramientas de Vector Games y abre tu cuenta en Crucial Markets (enlaces en el perfil):\n"
            f"Vector Games: {vg_link}\n"
            f"Crucial Markets: {cm_link}"
        )
    return cid, text


def _build_default_title_es(clip_spec: dict[str, Any], *, part_idx: int, total_parts: int) -> str:
    explicit = str(clip_spec.get("title_es") or "").strip()
    if explicit:
        title = explicit
    else:
        hook = str(clip_spec.get("hook_es") or "").strip()
        lesson = str(clip_spec.get("lesson_es") or "").strip()
        if hook.isupper():
            words = hook.split()
            rebuilt = []
            keep_upper = {"SPX", "NAS100", "US30", "ATM", "VG", "NY", "1%", "10%", "9:30"}
            for i, w in enumerate(words):
                clean = re.sub(r"[^A-Z0-9%:]", "", w)
                if clean in keep_upper:
                    rebuilt.append(w)
                elif i == 0:
                    rebuilt.append(w.capitalize())
                else:
                    rebuilt.append(w.lower())
            hook = " ".join(rebuilt)
        base = hook or lesson or "Lección en vivo de Coach Zuri"
        suffix = f" (Parte {part_idx}/{total_parts})" if total_parts > 1 else ""
        title = f"{base}{suffix}"
    if "#Shorts" not in title and len(title) <= 91:
        title = f"{title} #Shorts"
    return title[:100].strip()


def validate_spanish_copy(text: str, *, context: str = "copy") -> list[str]:
    errors: list[str] = []
    if _PROFIT_PROMISE_RE.search(text):
        errors.append(f"{context}:forbidden_phrase_or_en_bio")
    if _RPG_BANNED_RE.search(text):
        errors.append(f"{context}:rpg_word_forbidden")
    stripped = re.sub(r"https?://\S+", " ", text)
    stripped = re.sub(r"#\w+", " ", stripped)
    stripped = re.sub(r"@\w+", " ", stripped)
    for brand in ("Coach Zuri", "Vector Games", "Crucial Markets", "Mercado 930", "YouTube", "Telegram"):
        stripped = re.sub(re.escape(brand), " ", stripped, flags=re.IGNORECASE)
    leaks = me._find_editorial_residual_english(stripped)
    if leaks:
        errors.append(f"{context}:english_leak:{leaks[:6]}")
    return errors


def build_multiclip_youtube_metadata(
    clip_spec: dict[str, Any],
    *,
    part_idx: int,
    total_parts: int,
    publish_date: dt.date | None = None,
) -> dict[str, Any]:
    """Build compliant ES YouTube title, description, tags, and categoryId for a multiclip Short."""
    if str(clip_spec.get("render_mode") or "") == "challenge_episode" and isinstance(
        clip_spec.get("challenge_scoreboard"), dict
    ):
        import challenge_series as cs
        return cs.build_challenge_youtube_metadata_es(
            clip_spec, clip_spec["challenge_scoreboard"], publish_date=publish_date
        )
    day = publish_date or ast_now().date()
    vid = str(clip_spec.get("video_id") or "").strip()
    start_s = float(clip_spec.get("start_s", 0.0))
    end_s = float(clip_spec.get("end_s", 0.0))
    clip_key = make_clip_key(vid, start_s, end_s)
    utm_content = f"mc_{vid}_{int(round(start_s))}_p{part_idx}"

    title = _build_default_title_es(clip_spec, part_idx=part_idx, total_parts=total_parts)
    lesson = str(clip_spec.get("lesson_es") or "").strip()
    apply_tmrw = str(clip_spec.get("apply_tomorrow_es") or "").strip()
    next_teaser = str(clip_spec.get("next_teaser_es") or "").strip()
    cta_id, cta_block = _weekday_cta_block_es(day, utm_content=utm_content)

    lines: list[str] = []
    if lesson:
        lines.append(f"Lección clave: {lesson}.")
    if apply_tmrw:
        lines.append(f"Cómo aplicarlo en tu próxima sesión: {apply_tmrw}.")
    if next_teaser:
        lines.append(next_teaser)
    empieza_link = _tracked_url("empieza", utm_content=f"{utm_content}_empieza")
    lines.append("")
    lines.append(
        "Empieza en 3 pasos con Coach Zuri (en vivo 9:30 NY, Crucial Markets, VG Live y calculadora 1% — enlace en el perfil):\n"
        f"{empieza_link}"
    )
    lines.append("")
    lines.append(cta_block)
    lines.append("")
    lines.append(f"Sesión completa en vivo de Coach Zuri (@vectorgames_):\nhttps://www.youtube.com/watch?v={vid}")
    lines.append("")
    lines.append("Guía de 3 pasos en el perfil:\nhttps://andygold777.github.io/mercado930/empieza/")
    lines.append("")
    lines.append("Guía gratis: las 5 reglas de Zuri, en el Telegram del perfil")
    lines.append("")
    lines.append(AFFILIATE_DISCLOSURE_ES)
    lines.append(EDUCATIONAL_DISCLAIMER_ES)
    lines.append("#Shorts #Mercado930 #VectorGames #AperturaNY #SPX #NAS100 #US30 #TradingEnVivo")
    description = "\n".join(lines).strip()

    if description.count(EDUCATIONAL_DISCLAIMER_ES) != 1:
        raise ValueError("Description must contain exactly one Solo educativo. disclaimer")
    copy_errors = validate_spanish_copy(title, context="title") + validate_spanish_copy(
        description, context="description"
    )
    if copy_errors:
        raise ValueError(f"Copy compliance failed for {clip_key}: {copy_errors}")

    custom_tags = clip_spec.get("tags_es") or []
    base_tags = [
        "Mercado 930",
        "Vector Games",
        "Coach Zuri",
        "SPX",
        "NAS100",
        "US30",
        "trading en vivo",
        "apertura NY",
        "gestión de riesgo",
        "Shorts",
    ]
    tags: list[str] = []
    for t in list(custom_tags) + base_tags:
        ts = str(t).strip()
        if ts and ts not in tags:
            tags.append(ts)

    return {
        "clip_key": clip_key,
        "title": title,
        "description": description,
        "tags": tags[:15],
        "category_id": "27",
        "cta_id": cta_id,
    }


# ---------------------------------------------------------------------------
# Technical verification gate
# ---------------------------------------------------------------------------
def verify_batch_ready(
    plan: dict[str, Any],
    manifest: dict[str, Any],
    *,
    now: dt.datetime | None = None,
    state_path: Path | None = None,
    published_days_dir: Path | None = None,
    max_per_day: int = MAX_ES_MULTICLIP_PER_DAY,
    check_files_exist: bool = True,
) -> list[str]:
    """Verify every clip in a rendered batch meets all technical & guardrail requirements."""
    errors: list[str] = []
    plan_errors = me.validate_edit_plan(plan)
    if plan_errors:
        errors.extend([f"plan:{e}" for e in plan_errors])

    clips_plan = plan.get("clips") or []
    rendered_clips = manifest.get("clips") or []
    if not rendered_clips:
        return errors + ["manifest:no_rendered_clips"]

    rem = remaining_daily_slots(now, max_per_day=max_per_day, state_path=state_path)
    if len(rendered_clips) > rem:
        errors.append(f"daily_cap_exceeded:batch={len(rendered_clips)},remaining={rem},max={max_per_day}")

    recent_titles = recent_titles_set(now, state_path=state_path, published_days_dir=published_days_dir)
    batch_titles: set[str] = set()
    batch_keys: set[str] = set()
    recycled_in_batch = 0
    total_parts = len(rendered_clips)

    for idx, rc in enumerate(rendered_clips):
        prefix = f"clip[{idx}]"
        c_spec = clips_plan[idx] if idx < len(clips_plan) else {}
        vid = str(rc.get("video_id") or c_spec.get("video_id") or "").strip()
        start_s = float(rc.get("start_s", c_spec.get("start_s", 0.0)))
        end_s = float(rc.get("end_s", c_spec.get("end_s", 0.0)))
        key = make_clip_key(vid, start_s, end_s)

        if key in batch_keys:
            errors.append(f"{prefix}:duplicate_clip_key_in_batch:{key}")
        batch_keys.add(key)

        is_recycle = bool(c_spec.get("is_recycle") or c_spec.get("recycle_of"))
        if is_recycle:
            recycled_in_batch += 1
            if recycled_in_batch > 1:
                errors.append(f"{prefix}:max_1_recycled_clip_per_batch")
        else:
            already, reason = is_clip_already_published(vid, start_s, end_s, state_path=state_path)
            if already:
                errors.append(f"{prefix}:{reason}")

        try:
            meta = build_multiclip_youtube_metadata(
                {**c_spec, "video_id": vid, "start_s": start_s, "end_s": end_s},
                part_idx=idx + 1,
                total_parts=total_parts,
                publish_date=ast_now(now).date(),
            )
            tnorm = normalize_title(meta["title"])
            if tnorm in recent_titles:
                errors.append(f"{prefix}:title_repeated_within_{TITLE_NO_REPEAT_DAYS}d:{meta['title']}")
            if tnorm in batch_titles:
                errors.append(f"{prefix}:duplicate_title_in_batch:{meta['title']}")
            batch_titles.add(tnorm)
            if is_recycle:
                for re_err in validate_recycle_clip(
                    {**c_spec, "video_id": vid, "start_s": start_s, "end_s": end_s},
                    new_title=meta["title"],
                    state_path=state_path,
                    now=now,
                    published_days_dir=published_days_dir,
                ):
                    errors.append(f"{prefix}:{re_err}")
        except Exception as exc:
            errors.append(f"{prefix}:metadata_error:{exc}")

        ver = rc.get("verification") or {}
        mp4_str = str(rc.get("mp4") or ver.get("file") or "")
        if check_files_exist and (not mp4_str or not Path(mp4_str).is_file()):
            errors.append(f"{prefix}:mp4_missing:{mp4_str}")

        dur = float(ver.get("duration_s") or 0.0)
        if dur < MIN_CLIP_DURATION_S or dur > MAX_CLIP_DURATION_S:
            errors.append(
                f"{prefix}:duration_out_of_range({dur:.2f}s,expected={MIN_CLIP_DURATION_S}-{MAX_CLIP_DURATION_S}s)"
            )
        if int(ver.get("black_flashes") or 0) > 0:
            errors.append(f"{prefix}:black_flashes:{ver.get('black_flashes')}")
        if ver.get("dead_air_silences"):
            errors.append(f"{prefix}:dead_air_silences:{ver.get('dead_air_silences')}")
        raw_pip = ver.get("raw_pip_motion")
        if isinstance(raw_pip, dict) and not raw_pip.get("passed"):
            errors.append(f"{prefix}:static_raw_pip")
        if not ver.get("passed"):
            errors.append(f"{prefix}:verification_failed:{ver.get('issues')}")

    return errors


# ---------------------------------------------------------------------------
# YouTube Data API v3 scheduled upload
# ---------------------------------------------------------------------------
def upload_scheduled_youtube_short(
    mp4_path: Path,
    *,
    title: str,
    description: str,
    tags: list[str],
    publish_at_utc: str,
    category_id: str = "27",
    lang: str = "es",
    private_unscheduled: bool = False,
) -> dict[str, Any]:
    """Upload an MP4 to YouTube as private with publishAt (ISO-8601 UTC)."""
    token = se.refresh_youtube_token(lang=lang)
    meta = {
        "snippet": {
            "title": title[:100],
            "description": description,
            "tags": tags[:15],
            "categoryId": str(category_id or "27"),
            "defaultLanguage": "es" if lang == "es" else "en",
            "defaultAudioLanguage": "es" if lang == "es" else "en",
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": publish_at_utc,
            "selfDeclaredMadeForKids": False,
        },
    }
    if private_unscheduled:
        meta["status"].pop("publishAt", None)
    elif not publish_at_utc:
        raise ValueError("publishAt is required unless private_unscheduled=True")
    init_url = se.YT_UPLOAD_URL + "?uploadType=resumable&part=snippet,status"
    body = json.dumps(meta).encode("utf-8")
    req = urllib.request.Request(
        init_url,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": "video/mp4",
            "X-Upload-Content-Length": str(mp4_path.stat().st_size),
        },
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        upload_url = resp.headers.get("Location")
    if not upload_url:
        raise RuntimeError("YouTube resumable init returned no Location header")

    raw = mp4_path.read_bytes()
    put = urllib.request.Request(
        upload_url,
        data=raw,
        method="PUT",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "video/mp4",
        },
    )
    with urllib.request.urlopen(put, timeout=300) as resp:
        result = json.loads(resp.read().decode("utf-8"))
    yt_id = str(result.get("id") or "").strip()
    if not yt_id:
        raise RuntimeError(f"YouTube upload returned no video id: {result}")
    return {
        "youtube_video_id": yt_id,
        "url": f"https://youtube.com/shorts/{yt_id}",
        "title": title,
        "publish_at_utc": publish_at_utc,
    }


def _legacy_title_entries(published_days_dir: Path | None = None) -> list[dict[str, Any]]:
    pdir = Path(published_days_dir) if published_days_dir is not None else DEFAULT_PUBLISHED_DAYS_DIR
    path = pdir / "es.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return []
    cutoff = ast_now().date() - dt.timedelta(days=TITLE_NO_REPEAT_DAYS)
    out: list[dict[str, Any]] = []
    for day, info in data.items():
        try:
            if dt.date.fromisoformat(str(day)[:10]) >= cutoff and isinstance(info, dict):
                out.append(info)
        except ValueError:
            continue
    return out


def _check_replaced_video_inactive(youtube_video_id: str) -> None:
    """Allow replacement only if the old video was deleted or is private and unscheduled."""
    import youtube_admin as ya

    token = se.refresh_youtube_token(lang="es")
    found = ya.inspect_videos(token, [youtube_video_id])
    if not found:
        return
    info = found[0]
    if info.get("privacyStatus") != "private" or info.get("publishAt"):
        raise RuntimeError(
            f"Cannot replace {youtube_video_id}: old video is "
            f"{info.get('privacyStatus')} publishAt={info.get('publishAt')}"
        )


def _replace_multiclip_upload(
    *,
    old_youtube_id: str,
    video_id: str,
    start_s: float,
    end_s: float,
    youtube_video_id: str,
    title: str,
    publish_at_utc: str | None,
    publish_at_ast: str | None,
    series_badge: str,
    template_id: str,
    state_path: Path | None,
    clip_history_path: Path | None,
) -> None:
    state = load_multiclip_state(state_path)
    old_key = ""
    old_entry: dict[str, Any] = {}
    for k, v in (state.get("used_clip_keys") or {}).items():
        if isinstance(v, dict) and str(v.get("youtube_video_id") or "") == old_youtube_id:
            old_key, old_entry = k, dict(v)
            break
    if not old_key:
        raise RuntimeError(f"Replacement ledger entry disappeared: {old_youtube_id}")

    key = make_clip_key(video_id, start_s, end_s)
    entry = {
        "clip_key": key,
        "video_id": video_id,
        "start_s": round(float(start_s), 2),
        "end_s": round(float(end_s), 2),
        "youtube_video_id": youtube_video_id,
        "title": title,
        "publish_at_utc": publish_at_utc,
        "publish_at_ast": publish_at_ast,
        "series_badge": series_badge,
        "template_id": template_id,
        "uploaded_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "replaces_youtube_video_id": old_youtube_id,
    }
    state["used_clip_keys"].pop(old_key)
    state["used_clip_keys"][key] = entry
    for day, entries in (state.get("days") or {}).items():
        if isinstance(entries, list):
            state["days"][day] = [
                entry if isinstance(e, dict) and str(e.get("youtube_video_id") or "") == old_youtube_id else e
                for e in entries
            ]
    old_entry["replaced_at"] = entry["uploaded_at"]
    old_entry["replaced_by_youtube_video_id"] = youtube_video_id
    state.setdefault("replaced", []).append(old_entry)
    save_multiclip_state(state, state_path)

    try:
        hp = Path(clip_history_path or DEFAULT_CLIP_HISTORY_PATH)
        history = zlc.load_clip_history(hp)
        old_clip_id = f"multiclip_{old_key}"
        history = [e for e in history if e.get("clip_id") != old_clip_id]
        zlc.save_clip_history(history, hp)
        zlc.record_used_moment(
            video_id=video_id, start_s=float(start_s), end_s=float(end_s),
            clip_id=f"multiclip_{key}", lang="es", path=hp,
        )
    except Exception as exc:
        log(f"Warning: could not update zuri_clip_history.json: {exc}")



def _record_to_training_library_and_playlists(
    *,
    item: dict[str, Any],
    youtube_video_id: str,
    private_only: bool,
    now: dt.datetime | None = None,
    library_path: Path | None = None,
) -> dict[str, Any] | None:
    """Idempotently register a published/scheduled Short in training_library.json and YouTube playlists.

    Never raises: any failure is logged so publishing is never blocked.
    """
    if private_only:
        return None
    is_challenge = (
        str(item.get("render_mode") or "") == "challenge_episode"
        or str(item.get("title") or "").strip().lower().startswith("reto demo $500")
    )
    if is_challenge:
        # Challenge episodes are completely separate from Coach Zuri lessons:
        # NEVER add them to training_library.json or Método Zuri playlists.
        try:
            if (
                os.environ.get("YT_CLIENT_ID")
                and os.environ.get("YT_CLIENT_SECRET")
                and os.environ.get("YT_REFRESH_TOKEN")
            ):
                from automation.youtube_admin import refresh_access_token
                import challenge_series as cs
                token = refresh_access_token(token_env="YT_REFRESH_TOKEN")
                ch_res = cs.add_video_to_challenge_playlist(token, video_id=youtube_video_id)
                return {"lesson": None, "challenge_playlist": ch_res}
            return {"lesson": None, "challenge_playlist": None}
        except Exception as exc:
            log(f"WARNING: challenge playlist hook failed for {youtube_video_id} (non-blocking): {exc}")
            return None
    try:
        from automation.training_library import (
            DEFAULT_LIBRARY_PATH,
            add_video_to_training_playlists,
            upsert_lesson,
        )
        lib_path = library_path or DEFAULT_LIBRARY_PATH
        if not lib_path.exists():
            return None
        title = str(item.get("title") or "").strip()
        rule = str(item.get("lesson_rule") or "").strip()
        if not rule:
            desc = str(item.get("description") or "")
            for line in desc.splitlines():
                if line.lower().startswith("lección clave:"):
                    rule = line.split(":", 1)[1].strip()
                    break
        rule = rule or title
        key_quote = str(item.get("key_quote") or rule).strip()
        raw_mod = item.get("training_module") or item.get("module_id") or item.get("module")
        try:
            import training_backlog as tb
            resolved_mod = tb.normalize_module_id(raw_mod) or raw_mod
        except Exception:
            resolved_mod = raw_mod
        entry = upsert_lesson(
            {
                "lesson_id": f"short:{youtube_video_id}",
                "content_type": "short",
                "video_id": youtube_video_id,
                "source_live_video_id": str(item.get("video_id") or "") or None,
                "source_timestamp_s": float(item.get("start_s", 0.0)),
                "date": ast_date_str(now),
                "module": resolved_mod,
                "level": item.get("training_level"),
                "title": title,
                "rule": rule,
                "key_quote": key_quote,
                "tags": list(item.get("tags") or []),
                "status": "scheduled" if item.get("publish_at_utc") else "public",
            },
            library_path=lib_path,
            now=now,
        )
        playlist_res = None
        if (
            os.environ.get("YT_CLIENT_ID")
            and os.environ.get("YT_CLIENT_SECRET")
            and os.environ.get("YT_REFRESH_TOKEN")
        ):
            from automation.youtube_admin import refresh_access_token
            token = refresh_access_token(token_env="YT_REFRESH_TOKEN")
            playlist_res = add_video_to_training_playlists(
                token,
                video_id=youtube_video_id,
                module_id=str(entry["module"]),
                library_path=lib_path,
            )
        return {"lesson": entry, "playlists": playlist_res}
    except Exception as exc:
        log(f"WARNING: training library hook failed for {youtube_video_id} (non-blocking): {exc}")
        return None


def upload_batch_from_payload(
    payload_path: Path,
    clips_dir: Path,
    *,
    dry_run: bool = False,
    state_path: Path | None = None,
    published_days_dir: Path | None = None,
    clip_history_path: Path | None = None,
    uploader=None,
) -> list[dict[str, Any]]:
    """Upload all clips described in batch_payload.json with full idempotency & guards."""
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    items = payload.get("items") or []
    if not items:
        raise RuntimeError("batch_payload.json contains no items")

    now = ast_now()
    rem = remaining_daily_slots(now, state_path=state_path)
    for candidate in items:
        scoreboard = candidate.get("challenge_scoreboard") or {}
        episode_date = str(candidate.get("episode_date") or scoreboard.get("episode_date") or "")
        challenge_state = load_multiclip_state(state_path).get("challenge_episodes") or {}
        if episode_date and episode_date in challenge_state:
            raise RuntimeError(f"Challenge episode already published: {episode_date}")
    recent_titles = recent_titles_set(now, state_path=state_path, published_days_dir=published_days_dir)
    upload_fn = uploader or upload_scheduled_youtube_short
    results: list[dict[str, Any]] = []

    for item in items:
        vid = str(item["video_id"])
        start_s = float(item["start_s"])
        end_s = float(item["end_s"])
        key = make_clip_key(vid, start_s, end_s)
        title = str(item["title"]).strip()
        mp4_name = str(item["mp4_filename"])
        mp4_path = clips_dir / mp4_name
        if not mp4_path.is_file():
            raise FileNotFoundError(f"Missing clip file for {key}: {mp4_path}")

        replace_id = str(item.get("replaces_youtube_video_id") or "").strip()
        private_only = bool(item.get("private_unscheduled", False))
        if private_only and (item.get("publish_at_utc") or item.get("publish_at_ast")):
            raise RuntimeError(f"{key}: private_unscheduled upload must not contain publish times")
        if not private_only and not item.get("publish_at_utc"):
            raise RuntimeError(f"{key}: missing publishAt for scheduled upload")

        already, reason = is_clip_already_published(vid, start_s, end_s, state_path=state_path)
        if replace_id:
            current = load_multiclip_state(state_path)
            matches = [
                (k, v) for k, v in (current.get("used_clip_keys") or {}).items()
                if isinstance(v, dict) and str(v.get("youtube_video_id") or "") == replace_id
            ]
            if not matches:
                prior = [
                    v for v in (current.get("replaced") or [])
                    if str(v.get("youtube_video_id") or "") == replace_id
                ]
                if prior:
                    reason = f"replacement_already_uploaded:{replace_id}"
                    log(f"SKIP {key}: {reason}")
                    results.append({"clip_key": key, "status": "skipped", "reason": reason})
                    continue
                raise RuntimeError(f"Cannot replace unknown ledger video: {replace_id}")
            old_key, old = matches[0]
            if str(old.get("video_id")) != vid or abs(float(old["start_s"]) - start_s) > MOMENT_OVERLAP_TOLERANCE_S:
                raise RuntimeError(f"Replacement {key} does not match the original moment {old_key}")
            remaining_entries = [
                v for k, v in (current.get("used_clip_keys") or {}).items()
                if k != old_key and isinstance(v, dict)
            ]
            already, reason = False, ""
            for v in remaining_entries:
                vk = str(v.get("clip_key") or "")
                if vk == key:
                    already, reason = True, f"exact_clip_key_exists:{key}"
                elif str(v.get("video_id")) == vid:
                    est, een = float(v["start_s"]), float(v["end_s"])
                    if min(end_s, een) - max(start_s, est) > MOMENT_OVERLAP_TOLERANCE_S:
                        already, reason = True, f"overlapping_moment_exists:{vk}"
            if not dry_run and uploader is None:
                _check_replaced_video_inactive(replace_id)

        if already:
            log(f"SKIP {key}: {reason}")
            results.append({"clip_key": key, "status": "skipped", "reason": reason})
            continue

        if rem <= 0 and not replace_id:
            log(f"SKIP {key}: daily cap reached ({MAX_ES_MULTICLIP_PER_DAY}/day)")
            results.append({"clip_key": key, "status": "skipped", "reason": "daily_cap_reached"})
            continue

        tnorm = normalize_title(title)
        allowed_replacement_title = (
            bool(replace_id)
            and tnorm == normalize_title(old.get("title") or "")
            and sum(
                1
                for entries in (load_multiclip_state(state_path).get("days") or {}).values()
                for e in entries
                if isinstance(e, dict) and normalize_title(e.get("title") or "") == tnorm
            ) == 1
            and not any(
                normalize_title(info.get("title") or "") == tnorm
                for info in _legacy_title_entries(published_days_dir)
            )
        )
        if tnorm in recent_titles and not allowed_replacement_title:
            raise RuntimeError(f"Title repeated within {TITLE_NO_REPEAT_DAYS} days: {title!r}")

        if dry_run:
            log(f"DRY-RUN would upload {key} ({mp4_name}) title={title!r} publishAt={item['publish_at_utc']}")
            results.append({
                "clip_key": key,
                "status": "dry_run",
                "title": title,
                "publish_at_utc": item["publish_at_utc"],
                "publish_at_ast": item["publish_at_ast"],
            })
            if not replace_id:
                rem -= 1
            recent_titles.add(tnorm)
            continue

        log(f"Uploading {key} ({mp4_name}) scheduled for {item.get('publish_at_ast') or 'private unscheduled'}...")
        extra = {"private_unscheduled": True} if private_only else {}
        up = upload_fn(
            mp4_path,
            title=title,
            description=str(item["description"]),
            tags=list(item.get("tags") or []),
            publish_at_utc="" if private_only else str(item["publish_at_utc"]),
            category_id=str(item.get("category_id") or "27"),
            lang="es",
            **extra,
        )
        yt_id = up["youtube_video_id"]
        if replace_id:
            _replace_multiclip_upload(
                old_youtube_id=replace_id,
                video_id=vid,
                start_s=start_s,
                end_s=end_s,
                youtube_video_id=yt_id,
                title=title,
                publish_at_utc=None if private_only else str(item["publish_at_utc"]),
                publish_at_ast=None if private_only else str(item["publish_at_ast"]),
                series_badge=str(item.get("series_badge") or ""),
                template_id=str(item.get("template_id") or ""),
                state_path=state_path,
                clip_history_path=clip_history_path,
            )
        else:
            item_ct = normalize_content_type(
                item.get("content_type"),
                render_mode=str(item.get("render_mode") or ""),
                title=title,
            )
            record_multiclip_upload(
                video_id=vid,
                start_s=start_s,
                end_s=end_s,
                youtube_video_id=yt_id,
                title=title,
                publish_at_utc=str(item["publish_at_utc"]),
                publish_at_ast=str(item["publish_at_ast"]),
                series_badge=str(item.get("series_badge") or ""),
                template_id=str(item.get("template_id") or ""),
                now=now,
                state_path=state_path,
                clip_history_path=clip_history_path,
                hook_type=item.get("hook_type"),
                content_type=item_ct,
                training_module=item.get("training_module"),
                backlog_id=item.get("backlog_id"),
            )
        _record_to_training_library_and_playlists(
            item=item,
            youtube_video_id=yt_id,
            private_only=private_only,
            now=now,
            library_path=(state_path.parent / "training_library.json") if state_path is not None else None,
        )
        if not private_only and normalize_content_type(item.get("content_type"), render_mode=str(item.get("render_mode") or ""), title=title) == "training":
            try:
                import training_backlog as tb
                bl_path = (state_path.parent / "training_backlog.json") if state_path is not None else tb.DEFAULT_BACKLOG_PATH
                tb.mark_backlog_item_published(
                    backlog_id=item.get("backlog_id"),
                    video_id=vid,
                    start_s=start_s,
                    end_s=end_s,
                    youtube_video_id=yt_id,
                    backlog_path=bl_path,
                    now=now,
                )
            except Exception as exc:
                log(f"WARNING: training backlog mark failed for {yt_id} (non-blocking): {exc}")
        if not replace_id:
            rem -= 1
        recent_titles.add(tnorm)
        log(f"Uploaded {key} -> https://youtube.com/shorts/{yt_id} (publishAt {item['publish_at_ast']})")
        results.append({
            "clip_key": key,
            "status": "uploaded",
            "youtube_video_id": yt_id,
            "url": f"https://youtube.com/shorts/{yt_id}",
            "title": title,
            "publish_at_utc": item["publish_at_utc"],
            "publish_at_ast": item["publish_at_ast"],
        })

    return results


# ---------------------------------------------------------------------------
# GitHub Release + Workflow Dispatch Bridge (for box agent without YT secrets)
# ---------------------------------------------------------------------------
def stage_and_dispatch_via_github(
    payload_path: Path,
    mp4_paths: list[Path],
    *,
    repo: str = DEFAULT_GITHUB_REPO,
    dry_run: bool = False,
    wait: bool = True,
) -> dict[str, Any]:
    """Upload clips + payload to a temporary GitHub prerelease and trigger multiclip-publish.yml."""
    tag = f"multiclip-batch-{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d-%H%M%S')}"
    cmd = [
        "gh", "release", "create", tag,
        "--repo", repo,
        "--prerelease",
        "--title", f"Multiclip batch {tag}",
        "--notes", "Automated Mercado 930 multiclip batch staged for YouTube scheduled upload.",
        str(payload_path),
        *[str(p) for p in mp4_paths],
    ]
    log(f"Creating GitHub prerelease {tag} with {len(mp4_paths)} clip(s)...")
    subprocess.run(cmd, check=True)

    wf_cmd = [
        "gh", "workflow", "run", MULTICLIP_WORKFLOW_FILE,
        "--repo", repo,
        "-f", f"release_tag={tag}",
        "-f", f"dry_run={'true' if dry_run else 'false'}",
    ]
    log(f"Dispatching {MULTICLIP_WORKFLOW_FILE} for {tag}...")
    subprocess.run(wf_cmd, check=True)

    out: dict[str, Any] = {"release_tag": tag, "workflow": MULTICLIP_WORKFLOW_FILE, "dispatched": True}
    if not wait:
        return out

    time.sleep(5)
    run_id = None
    for _ in range(12):
        proc = subprocess.run(
            [
                "gh", "run", "list",
                "--repo", repo,
                "--workflow", MULTICLIP_WORKFLOW_FILE,
                "--limit", "5",
                "--json", "databaseId,status,createdAt,event,displayTitle",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        runs = json.loads(proc.stdout or "[]")
        if runs:
            run_id = str(runs[0]["databaseId"])
            break
        time.sleep(3)

    if run_id:
        out["run_id"] = run_id
        log(f"Watching workflow run {run_id}...")
        subprocess.run(["gh", "run", "watch", run_id, "--repo", repo, "--exit-status"], check=True)
        out["completed"] = True
        subprocess.run(["git", "-C", str(REPO_ROOT), "pull", "--ff-only", "origin", "main"], check=False)
    return out


# ---------------------------------------------------------------------------
# Session discovery & transcript dump helper for the daily agent
# ---------------------------------------------------------------------------
def list_unclipped_sessions(
    *,
    limit: int = 10,
    dump_dir: Path | None = None,
    state_path: Path | None = None,
    clip_history_path: Path | None = None,
    streams_fn=None,
) -> list[dict[str, Any]]:
    """List recent Coach Zuri lives with their clipped-moment counts and optionally dump transcripts."""
    streams = (streams_fn or zlc.discover_fresh_zuri_streams)(limit=limit)
    state = load_multiclip_state(state_path)
    used_mc = state.get("used_clip_keys") or {}
    legacy_hist = zlc.load_clip_history(clip_history_path or DEFAULT_CLIP_HISTORY_PATH)

    out: list[dict[str, Any]] = []
    if dump_dir is not None:
        dump_dir.mkdir(parents=True, exist_ok=True)

    for s in streams:
        vid = str(s.get("video_id") or s.get("id") or "").strip()
        if not vid:
            continue
        mc_windows = [
            f"{m.get('start_s')}-{m.get('end_s')}"
            for m in used_mc.values()
            if isinstance(m, dict) and str(m.get("video_id") or "") == vid
        ]
        legacy_windows = [
            f"{e.get('start_s')}-{e.get('end_s')}"
            for e in legacy_hist
            if isinstance(e, dict) and str(e.get("video_id") or "") == vid and str(e.get("lang") or "es") == "es"
        ]
        entry: dict[str, Any] = {
            "video_id": vid,
            "title": str(s.get("title") or ""),
            "published": str(s.get("published") or ""),
            "url": f"https://www.youtube.com/watch?v={vid}",
            "multiclip_used_count": len(mc_windows),
            "multiclip_used_windows": mc_windows,
            "legacy_es_used_count": len(legacy_windows),
            "unclipped_fresh": len(mc_windows) == 0,
        }
        if dump_dir is not None:
            vtt = me.fetch_session_vtt(vid, dump_dir)
            if vtt and vtt.is_file():
                words = me.parse_youtube_vtt_words(vtt)
                sents = me.segment_into_sentences(words)
                txt_path = dump_dir / f"{vid}_sentences.txt"
                lines = [f"[{x['start']:.2f}-{x['end']:.2f}] {x['text']}" for x in sents]
                txt_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
                entry["vtt_path"] = str(vtt)
                entry["sentences_path"] = str(txt_path)
                entry["sentence_count"] = len(sents)
        out.append(entry)

    out.sort(key=lambda x: (0 if x["unclipped_fresh"] else 1))
    return out


# ---------------------------------------------------------------------------
# End-to-end single command (`run`)
# ---------------------------------------------------------------------------
def build_batch_payload(
    plan: dict[str, Any],
    manifest: dict[str, Any],
    *,
    now: dt.datetime | None = None,
    schedule_times_ast: list[str] | tuple[str, ...] | None = None,
    start_offset_min: int | None = None,
    spacing_hours: float = 2.0,
) -> dict[str, Any]:
    clips_plan = plan.get("clips") or []
    rendered_clips = manifest.get("clips") or []
    total_parts = len(rendered_clips)
    schedule = compute_publish_schedule(
        total_parts,
        now=now,
        schedule_times_ast=schedule_times_ast,
        start_offset_min=start_offset_min,
        spacing_hours=spacing_hours,
    )
    pub_date = ast_now(now).date()
    items: list[dict[str, Any]] = []
    for idx, rc in enumerate(rendered_clips):
        c_spec = clips_plan[idx] if idx < len(clips_plan) else {}
        vid = str(rc.get("video_id") or c_spec.get("video_id") or "").strip()
        start_s = float(rc.get("start_s", c_spec.get("start_s", 0.0)))
        end_s = float(rc.get("end_s", c_spec.get("end_s", 0.0)))
        mp4_path = Path(str(rc["mp4"]))
        meta = build_multiclip_youtube_metadata(
            {**c_spec, "video_id": vid, "start_s": start_s, "end_s": end_s},
            part_idx=idx + 1,
            total_parts=total_parts,
            publish_date=pub_date,
        )
        items.append({
            "rank": idx + 1,
            "clip_key": meta["clip_key"],
            "render_mode": str(rc.get("render_mode") or c_spec.get("render_mode") or ""),
            "video_id": vid,
            "start_s": start_s,
            "end_s": end_s,
            "series_badge": str(rc.get("series_badge") or f"PARTE {idx + 1} DE {total_parts}"),
            "template_id": str(rc.get("template_id") or c_spec.get("template_id") or ""),
            "mp4_filename": mp4_path.name,
            "mp4_local_path": str(mp4_path),
            "title": meta["title"],
            "description": meta["description"],
            "tags": meta["tags"],
            "category_id": meta["category_id"],
            "cta_id": meta["cta_id"],
            "publish_at_utc": schedule[idx]["publish_at_utc"],
            "publish_at_ast": schedule[idx]["publish_at_ast"],
            "content_type": normalize_content_type(
                c_spec.get("content_type") or plan.get("content_type"),
                render_mode=str(rc.get("render_mode") or c_spec.get("render_mode") or ""),
                title=meta["title"],
            ),
            "hook_type": str(c_spec.get("hook_type") or "").strip().lower() or None,
            "backlog_id": str(c_spec.get("backlog_id") or "") or None,
            "training_module": str(c_spec.get("training_module") or c_spec.get("module_id") or c_spec.get("module") or "") or None,
            "training_level": str(c_spec.get("training_level") or "") or None,
            "lesson_rule": str(c_spec.get("lesson") or c_spec.get("lesson_rule") or "").strip(),
            "key_quote": str(c_spec.get("key_quote") or "").strip(),
        })
    return {
        "schema_version": "1.0",
        "batch_id": str(plan.get("batch_id") or manifest.get("batch_id") or ast_date_str(now)),
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "items": items,
    }


def run_pipeline(
    edit_plan_path: Path,
    out_dir: Path,
    *,
    skip_render: bool = False,
    schedule_times_ast: list[str] | None = None,
    start_offset_min: int | None = None,
    spacing_hours: float = 2.0,
    dry_run: bool = False,
    force_github_bridge: bool = False,
    state_path: Path | None = None,
    published_days_dir: Path | None = None,
) -> dict[str, Any]:
    plan = json.loads(edit_plan_path.read_text(encoding="utf-8"))
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "batch_manifest.json"

    if skip_render and manifest_path.is_file():
        log(f"Using existing rendered batch manifest: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        log(f"Rendering batch from edit plan: {edit_plan_path}")
        manifest = me.render_from_edit_plan(edit_plan_path, out_dir=out_dir)

    errors = verify_batch_ready(
        plan,
        manifest,
        state_path=state_path,
        published_days_dir=published_days_dir,
    )
    if errors:
        raise RuntimeError(f"Batch failed verification/guardrails: {errors}")

    payload = build_batch_payload(
        plan,
        manifest,
        schedule_times_ast=schedule_times_ast,
        start_offset_min=start_offset_min,
        spacing_hours=spacing_hours,
    )
    payload_path = out_dir / "batch_payload.json"
    payload_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    log(f"Wrote verified batch payload: {payload_path}")

    if se.yt_secrets_present("es") and not force_github_bridge:
        log("YT_* secrets detected in environment -> uploading directly.")
        upload_results = upload_batch_from_payload(
            payload_path,
            out_dir,
            dry_run=dry_run,
            state_path=state_path,
            published_days_dir=published_days_dir,
        )
        return {"mode": "direct", "payload_path": str(payload_path), "results": upload_results}

    mp4_paths = [Path(item["mp4_local_path"]) for item in payload["items"]]
    if dry_run:
        log("DRY-RUN (no YT_* secrets locally): skipping GitHub release & workflow dispatch.")
        return {
            "mode": "dry_run_local",
            "payload_path": str(payload_path),
            "items": [
                {
                    "clip_key": it["clip_key"],
                    "title": it["title"],
                    "publish_at_ast": it["publish_at_ast"],
                    "publish_at_utc": it["publish_at_utc"],
                    "mp4": it["mp4_filename"],
                }
                for it in payload["items"]
            ],
        }

    bridge_res = stage_and_dispatch_via_github(payload_path, mp4_paths, dry_run=dry_run, wait=True)
    return {"mode": "github_actions", "payload_path": str(payload_path), "bridge": bridge_res}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Mercado 930 Multi-Clip Publishing CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list-sessions", help="List recent Coach Zuri lives not yet clipped & dump transcripts")
    p_list.add_argument("--limit", type=int, default=10)
    p_list.add_argument("--dump-dir", type=str, default="", help="Optional dir to dump VTT + sentence transcripts")

    p_run = sub.add_parser("run", help="Render, verify, schedule, and publish an edit plan batch")
    p_run.add_argument("--edit-plan", required=True, help="Path to edit_plan.json")
    p_run.add_argument("--out-dir", required=True, help="Output directory for renders & payload")
    p_run.add_argument("--skip-render", action="store_true", help="Reuse already-rendered & verified clips in --out-dir")
    p_run.add_argument("--schedule-times", default="", help="Comma-separated AST HH:MM times (default 12:30,15:30,18:30)")
    p_run.add_argument("--start-offset-min", type=int, default=None, help="Start first slot N minutes from now")
    p_run.add_argument("--spacing-hours", type=float, default=2.0, help="Hours between scheduled clips (default 2.0)")
    p_run.add_argument("--dry-run", action="store_true", help="Verify & build payload without uploading")
    p_run.add_argument("--force-github-bridge", action="store_true", help="Always upload via GitHub Actions workflow")

    p_up = sub.add_parser("upload-batch", help="Upload a staged batch_payload.json directly to YouTube (used in Actions)")
    p_up.add_argument("--payload", required=True, help="Path to batch_payload.json")
    p_up.add_argument("--clips-dir", required=True, help="Directory containing the .mp4 files")
    p_up.add_argument("--dry-run", action="store_true")

    p_rec = sub.add_parser("recycle-candidates", help="List winning clips (>=14d old) eligible to recycle with a new hook")
    p_rec.add_argument("--metrics-json", default="", help="Optional JSON mapping youtube_video_id/clip_key -> {tiktok_avg_watch_s, youtube_views}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "list-sessions":
        dump_dir = Path(args.dump_dir) if args.dump_dir else None
        sessions = list_unclipped_sessions(limit=args.limit, dump_dir=dump_dir)
        print(json.dumps(sessions, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "run":
        sched_times = [t.strip() for t in args.schedule_times.split(",") if t.strip()] if args.schedule_times else None
        res = run_pipeline(
            Path(args.edit_plan),
            Path(args.out_dir),
            skip_render=bool(args.skip_render),
            schedule_times_ast=sched_times,
            start_offset_min=args.start_offset_min,
            spacing_hours=float(args.spacing_hours),
            dry_run=bool(args.dry_run),
            force_github_bridge=bool(args.force_github_bridge),
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "recycle-candidates":
        metrics = None
        if args.metrics_json:
            metrics = json.loads(Path(args.metrics_json).read_text(encoding="utf-8"))
        res = find_recyclable_winners(metrics_by_video_id=metrics)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "upload-batch":
        res = upload_batch_from_payload(
            Path(args.payload),
            Path(args.clips_dir),
            dry_run=bool(args.dry_run),
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        summary_file = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary_file:
            lines = ["## Mercado 930 Multi-Clip Upload Summary", ""]
            for r in res:
                lines.append(
                    f"- **{r.get('clip_key')}** — `{r.get('status')}` — "
                    f"{r.get('url', '')} — scheduled `{r.get('publish_at_ast', '')}` — {r.get('title', '')}"
                )
            with open(summary_file, "a", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())


YOUTUBE_CHANNEL_ES_ID = "UCMMRqgos55yR-7Eu-t7Fd7A"
YOUTUBE_CHANNEL_EN_ID = "UCDcMtdU4XiumK5PbBopNotA"


def assert_channel_language_match(channel_id: str, title: str, description: str = "") -> None:
    """Block cross-language uploads: zero Spanish on EN channel, zero English leaks on ES channel."""
    cid = (channel_id or "").strip()
    combined = f"{title or ''}\n{description or ''}"
    import multiclip_engine as mce
    if cid == YOUTUBE_CHANNEL_EN_ID:
        leaks = mce._find_editorial_residual_spanish(combined)
        if leaks:
            raise ValueError(f"Refusing Spanish content on EN channel {cid}: {leaks[:6]}")
    elif cid == YOUTUBE_CHANNEL_ES_ID:
        leaks = mce._find_editorial_residual_english(title or "")
        if leaks:
            raise ValueError(f"Refusing English leak in ES title on {cid}: {leaks[:6]}")
