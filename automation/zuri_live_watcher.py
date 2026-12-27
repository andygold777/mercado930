#!/usr/bin/env python3
"""Early-finish & live-moment watcher for Coach Zuri's daily YouTube streams.

Runs lightweight (stdlib-only, <40 MB RAM) every 5 minutes on Vultr during the
Mon-Fri NY trading window (09:40-13:30 America/New_York) and triggers GitHub
Actions `shorts-autopost.yml` as soon as:
  1. Coach Zuri's live stream is running long enough for a live DVR moment scan
     (`live_moment`, scanned on GHA with yt-dlp + Whisper + YT_COOKIES_TXT), OR
  2. Coach Zuri's live stream finishes early (`was_live` / `not_live`, >=5 min
     duration so reconnect glitches are ignored), OR
  3. Another distinct non-overlapping special moment is detected up to
     `MAX_DAILY_CLIPS` (default 3/day).

Guardrails:
  - Daily cap (`MAX_DAILY_CLIPS`, default 3)
  - Minimum cooldown between dispatches (`DISPATCH_COOLDOWN_MIN`, default 15m)
  - Non-overlapping `[start_sec, end_sec]` window deduplication (`MIN_WINDOW_GAP_S=90s`)
  - Secondary GitHub Actions active-run check (never collides with queued/running GHA jobs)
  - Atomic daily state file `/var/lib/mercado930/viral_dispatch_YYYY-MM-DD.json` + flock
  - Shared lock with `bot/live_dispatch_trigger.py` so the 12:00/13:30 AST fallback
    skips cleanly when early-finish/live-moment already dispatched, while preserving
    the fallback when no live stream occurs.

Usage:
  python3 automation/zuri_live_watcher.py --dry-run
  python3 automation/zuri_live_watcher.py
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

NY_TZ = ZoneInfo("America/New_York")
AST_TZ = ZoneInfo("America/Puerto_Rico")

REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCES_PATH = REPO_ROOT / "automation" / "sources.json"

DEFAULT_CHANNEL_ID = "UC5XXALyV0HwtjbGwiDtuGGA"
DEFAULT_CHANNEL_HANDLE = "@vectorgames_"
RSS_FEED_URL = "https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
STREAMS_TAB_URL = "https://www.youtube.com/{handle}/streams"
CHANNEL_LIVE_URL = "https://www.youtube.com/channel/{channel_id}/live"
WATCH_URL = "https://www.youtube.com/watch?v={video_id}"

GITHUB_DISPATCH_URL = (
    "https://api.github.com/repos/andygold777/mercado930/actions/workflows/"
    "shorts-autopost.yml/dispatches"
)
GITHUB_RUNS_URL = (
    "https://api.github.com/repos/andygold777/mercado930/actions/workflows/"
    "shorts-autopost.yml/runs?per_page=5"
)

DEFAULT_STATE_DIR = "/var/lib/mercado930"
DEFAULT_LEGACY_STATE_PATH = "/var/lib/mercado930/dispatch_state.json"

DEFAULT_MAX_DAILY_CLIPS = 3
DEFAULT_COOLDOWN_MIN = 15
DEFAULT_LIVE_MIN_ELAPSED_MIN = 10
DEFAULT_MIN_STREAM_DURATION_S = 300  # 5 minutes: ignore <5m reconnect glitches
DEFAULT_POST_LIVE_CLIP2_MIN_DURATION_S = 900   # 15 minutes: minimum stream length for 2nd post-live clip
DEFAULT_POST_LIVE_CLIP3_MIN_DURATION_S = 1800  # 30 minutes: minimum stream length for 3rd+ post-live clip
DEFAULT_MIN_WINDOW_GAP_S = 90.0
DEFAULT_SPECIAL_MOMENT_MIN_SCORE = 10.0
VALID_CLIP_TRIGGERS = ("standard", "early_finish", "live_moment", "post_live_moment")

HTTP_TIMEOUT = 15
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

ATOM_NS = {
    "a": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
}


def log(msg: str) -> None:
    print(f"[zuri_watcher] {msg}", file=sys.stderr)


def env_int(name: str, default: int, *, minimum: int = 0) -> int:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def env_float(name: str, default: float, *, minimum: float = 0.0) -> float:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return max(minimum, float(raw))
    except ValueError:
        return default


def env_bool(name: str, default: bool) -> bool:
    raw = (os.environ.get(name) or "").strip().lower()
    if not raw:
        return default
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    return default


def dispatch_token() -> str:
    for key in ("GITHUB_DISPATCH_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        value = (os.environ.get(key) or "").strip()
        if value:
            return value
    return ""


def ny_now(now: dt.datetime | None = None) -> dt.datetime:
    if now is None:
        return dt.datetime.now(NY_TZ)
    if now.tzinfo is None:
        return now.replace(tzinfo=NY_TZ)
    return now.astimezone(NY_TZ)


def ast_now(now: dt.datetime | None = None) -> dt.datetime:
    return ny_now(now).astimezone(AST_TZ)


def parse_iso_ny(raw: str | None) -> dt.datetime | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        parsed = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(NY_TZ)


def load_channel() -> tuple[str, str]:
    channel_id = DEFAULT_CHANNEL_ID
    handle = DEFAULT_CHANNEL_HANDLE
    try:
        data = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    except Exception:
        return channel_id, handle
    stored = str(data.get("channel_id") or "").strip()
    if stored.startswith("UC") and len(stored) >= 24:
        channel_id = stored
    url = str(data.get("channel_url") or "")
    if "@" in url:
        handle = "@" + url.rstrip("/").split("@", 1)[1].split("/", 1)[0]
    return channel_id, handle


def http_get(url: str, *, headers: dict[str, str] | None = None, timeout: int = HTTP_TIMEOUT) -> str:
    req_headers = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


# ---------------------------------------------------------------------------
# YouTube channel & watch-page parsing (stdlib-only, resilient to RSS 503s)
# ---------------------------------------------------------------------------


def parse_rss_entries(xml_text: str) -> list[dict[str, Any]]:
    root = ET.fromstring(xml_text)
    entries: list[dict[str, Any]] = []
    for entry in root.findall("a:entry", ATOM_NS):
        video_id = (entry.findtext("yt:videoId", default="", namespaces=ATOM_NS) or "").strip()
        title = (entry.findtext("a:title", default="", namespaces=ATOM_NS) or "").strip()
        published = (entry.findtext("a:published", default="", namespaces=ATOM_NS) or "").strip()
        if not video_id:
            link = entry.find("a:link", ATOM_NS)
            href = link.attrib.get("href", "") if link is not None else ""
            if "v=" in href:
                video_id = href.split("v=", 1)[1][:11]
        if not video_id:
            continue
        entries.append(
            {
                "video_id": video_id,
                "title": title,
                "published": published,
                "url": WATCH_URL.format(video_id=video_id),
                "source": "rss",
            }
        )
    return entries


def _parse_duration_hms(raw: str) -> int | None:
    """Parse H:MM:SS or MM:SS duration badge text into seconds."""
    text = (raw or "").strip()
    if not re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", text):
        return None
    parts = [int(p) for p in text.split(":")]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    return parts[0] * 60 + parts[1]


def extract_streams_video_ids(html_text: str, *, limit: int = 5) -> list[str]:
    """Extract newest unique video IDs from /@handle/streams HTML."""
    found = re.findall(r'"videoId"\s*:\s*"([A-Za-z0-9_-]{11})"', html_text or "")
    unique: list[str] = []
    for vid in found:
        if vid not in unique:
            unique.append(vid)
        if len(unique) >= limit:
            break
    return unique


def extract_streams_durations(html_text: str, video_ids: list[str]) -> dict[str, int]:
    """Extract H:MM:SS / MM:SS durations from /@handle/streams lockupViewModel badges."""
    text = html_text or ""
    durations: dict[str, int] = {}
    for vid in video_ids:
        idx = text.find(f"/vi/{vid}/")
        if idx < 0:
            idx = text.find(f'"{vid}"')
        if idx < 0:
            continue
        window = text[idx : idx + 2500]
        m = re.search(
            r'"thumbnailBadgeViewModel"\s*:\s*\{\s*"text"\s*:\s*"(\d{1,2}:\d{2}(?::\d{2})?)"',
            window,
        )
        if not m:
            m = re.search(r'"lengthText"\s*:\s*\{[^}]*"simpleText"\s*:\s*"(\d{1,2}:\d{2}(?::\d{2})?)"', window)
        if m:
            secs = _parse_duration_hms(m.group(1))
            if secs is not None:
                durations[vid] = secs
    return durations


def extract_canonical_video_id(html_text: str) -> str:
    html_text = html_text or ""
    marker = 'rel="canonical" href="https://www.youtube.com/watch?v='
    idx = html_text.find(marker)
    if idx >= 0:
        start = idx + len(marker)
        return html_text[start : start + 11]
    m = re.search(r"watch\?v=([A-Za-z0-9_-]{11})", html_text)
    return m.group(1) if m else ""


def _regex_json_str(html_text: str, key: str) -> str:
    m = re.search(rf'"{re.escape(key)}"\s*:\s*"([^"]+)"', html_text)
    return m.group(1).strip() if m else ""


def _parse_relative_stream_delta(html_text: str) -> tuple[dt.timedelta | None, bool]:
    """Parse relative YouTube live/stream timestamps like 'Streamed live 15 minutes ago'
    or 'Started streaming 25 minutes ago'. Returns (delta, is_started_streaming)."""
    text = html_text or ""
    m_just = re.search(r"(Started streaming|Streamed(?:\s+live)?)\s+just\s+now", text, flags=re.IGNORECASE)
    if m_just:
        return dt.timedelta(seconds=0), m_just.group(1).lower().startswith("started")
    m = re.search(
        r"(Started streaming|Streamed(?:\s+live)?)\s+(\d+)\s+(second|minute|hour|day)s?\s+ago",
        text,
        flags=re.IGNORECASE,
    )
    if not m:
        return None, False
    qty = int(m.group(2))
    unit = m.group(3).lower()
    is_started = m.group(1).lower().startswith("started")
    if unit == "second":
        return dt.timedelta(seconds=qty), is_started
    if unit == "minute":
        return dt.timedelta(minutes=qty), is_started
    if unit == "hour":
        return dt.timedelta(hours=qty), is_started
    if unit == "day":
        return dt.timedelta(days=qty), is_started
    return None, False


def _parse_streamed_live_date(html_text: str, reference: int | dt.datetime) -> dt.date | None:
    """Parse fallback display text like 'Streamed live on Dec 28, 2026', 'Streamed live 15 minutes ago',
    or 'Started streaming 25 minutes ago' (critical on VPS IPs where watch pages return LOGIN_REQUIRED)."""
    now_ref = ny_now(reference) if isinstance(reference, dt.datetime) else None
    ref_year = now_ref.year if now_ref is not None else int(reference)

    # 1. Explicit date: 'Streamed live on Dec 28, 2026' or 'Started streaming on Dec 28, 2026'
    m = re.search(
        r"(?:Streamed live|Started streaming) on ([A-Z][a-z]{2}\s+\d{1,2}(?:,\s*\d{4})?)",
        html_text or "",
    )
    if m:
        raw = m.group(1).strip()
        for fmt in ("%b %d, %Y", "%b %d"):
            try:
                parsed = dt.datetime.strptime(raw, fmt)
                year = parsed.year if "%Y" in fmt else ref_year
                return dt.date(year, parsed.month, parsed.day)
            except ValueError:
                continue

    # 2. Relative display text for streams happening or finished today ('X minutes/hours ago')
    delta, _ = _parse_relative_stream_delta(html_text)
    if delta is not None:
        anchor = now_ref if now_ref is not None else ny_now(None)
        return (anchor - delta).date()

    return None


def parse_watch_metadata(
    html_text: str,
    video_id: str,
    *,
    fallback_title: str = "",
    fallback_published: str = "",
    fallback_duration_sec: int | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Parse live_status, duration, title, and timestamps from a YouTube watch page."""
    text = html_text or ""
    lower = text.lower()
    now_ref = ny_now(now)

    rel_delta, rel_is_started = _parse_relative_stream_delta(text)

    # Determine live_status
    is_upcoming = (
        '"isUpcoming":true' in text
        or '"isUpcoming": true' in text
        or ("LIVE_STREAM_OFFLINE" in text and "will begin" in lower)
    )
    is_live_now = (
        '"isLiveNow":true' in text
        or '"isLiveNow": true' in text
        or ("watching now" in lower and ('"isLive":true' in text or '"isLive": true' in text or "started streaming" in lower))
        or (rel_is_started and "streamed live" not in lower)
    )
    is_was_live = (
        '"isLiveNow":false' in text
        or '"isLiveNow": false' in text
        or "streamed live" in lower
        or ('"isLiveContent":true' in text and not is_live_now and not is_upcoming)
    )

    if is_upcoming:
        live_status = "is_upcoming"
    elif is_live_now:
        live_status = "is_live"
    elif is_was_live:
        live_status = "was_live"
    elif "ytInitialPlayerResponse" in text or "playabilityStatus" in text:
        live_status = "not_live"
    else:
        live_status = "unknown"

    # Duration in seconds (watch page lengthSeconds, else /streams badge fallback)
    duration_sec: int | None = None
    m_len = re.search(r'"lengthSeconds"\s*:\s*"?(\d+)"?', text)
    if m_len:
        try:
            duration_sec = int(m_len.group(1))
        except ValueError:
            duration_sec = None
    if duration_sec is None and fallback_duration_sec is not None:
        duration_sec = int(fallback_duration_sec)

    # Title
    title = fallback_title
    if not title:
        m_title = re.search(r"<title>(.*?)</title>", text, flags=re.IGNORECASE | re.DOTALL)
        if m_title:
            title = re.sub(r"\s*-\s*YouTube\s*$", "", m_title.group(1)).strip()

    # Timestamps
    start_ts = _regex_json_str(text, "startTimestamp")
    if not start_ts and rel_is_started and rel_delta is not None:
        start_ts = (now_ref - rel_delta).isoformat()
    end_ts = _regex_json_str(text, "endTimestamp")
    publish_date_raw = (
        start_ts
        or _regex_json_str(text, "publishDate")
        or _regex_json_str(text, "uploadDate")
        or fallback_published
    )
    published_ny = parse_iso_ny(publish_date_raw)

    ny_date: dt.date | None = published_ny.date() if published_ny else None
    if ny_date is None:
        ny_date = _parse_streamed_live_date(text, now_ref)

    is_dvr_enabled = '"isLiveDvrEnabled":true' in text or '"isLiveDvrEnabled": true' in text

    return {
        "video_id": video_id,
        "title": title,
        "url": WATCH_URL.format(video_id=video_id),
        "live_status": live_status,
        "duration_sec": duration_sec,
        "published": publish_date_raw,
        "published_ny": published_ny.isoformat() if published_ny else "",
        "ny_date": ny_date.isoformat() if ny_date else "",
        "start_timestamp": start_ts,
        "end_timestamp": end_ts,
        "is_dvr_enabled": is_dvr_enabled,
    }


def fetch_channel_streams_metadata(
    channel_id: str,
    handle: str,
    *,
    now: dt.datetime | None = None,
    getter: Callable[[str], str] | None = None,
    max_candidates: int = 3,
) -> list[dict[str, Any]]:
    """Fetch metadata for the newest stream/video candidates using RSS + /live + /streams."""
    get = getter or http_get
    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    streams_durations: dict[str, int] = {}

    def _add(vid: str, title: str = "", published: str = "") -> None:
        if not vid or vid in seen:
            return
        seen.add(vid)
        candidates.append({"video_id": vid, "title": title, "published": published})

    # 1. Check /channel/{id}/live first so an active live stream is never missed
    try:
        live_html = get(CHANNEL_LIVE_URL.format(channel_id=channel_id))
        live_vid = extract_canonical_video_id(live_html)
        if live_vid:
            _add(live_vid)
    except Exception as exc:
        log(f"channel /live check failed: {exc}")

    # 2. Try YouTube RSS feed (fast when up)
    try:
        rss_xml = get(RSS_FEED_URL.format(channel_id=channel_id))
        for entry in parse_rss_entries(rss_xml)[:max_candidates]:
            _add(entry["video_id"], entry.get("title") or "", entry.get("published") or "")
    except Exception as exc:
        log(f"RSS fetch failed (falling back to /streams): {exc}")

    # 3. Fallback / supplement via /@handle/streams tab (reliable HTTP 200 on VPS)
    if len(candidates) < max_candidates:
        try:
            streams_html = get(STREAMS_TAB_URL.format(handle=handle))
            stream_vids = extract_streams_video_ids(streams_html, limit=max_candidates)
            streams_durations = extract_streams_durations(streams_html, stream_vids)
            for vid in stream_vids:
                _add(vid)
        except Exception as exc:
            log(f"/streams fallback fetch failed: {exc}")

    results: list[dict[str, Any]] = []
    for cand in candidates[:max_candidates]:
        vid = cand["video_id"]
        try:
            watch_html = get(WATCH_URL.format(video_id=vid))
        except Exception as exc:
            log(f"watch page fetch failed for {vid}: {exc}")
            continue
        meta = parse_watch_metadata(
            watch_html,
            vid,
            fallback_title=cand.get("title") or "",
            fallback_published=cand.get("published") or "",
            fallback_duration_sec=streams_durations.get(vid),
            now=now,
        )
        results.append(meta)
    return results


# ---------------------------------------------------------------------------
# Daily state file + flock + legacy dispatch_state.json sync
# ---------------------------------------------------------------------------


def daily_state_path(date_ny: str, state_dir: str | Path | None = None) -> Path:
    base = Path(state_dir or os.environ.get("VIRAL_DISPATCH_STATE_DIR") or DEFAULT_STATE_DIR)
    return base / f"viral_dispatch_{date_ny}.json"


def empty_daily_state(date_ny: str) -> dict[str, Any]:
    return {
        "date": date_ny,
        "dispatches": [],
        "dispatched_windows": [],
        "live_seen_first_at": {},
    }


def load_daily_state(path: Path, date_ny: str) -> dict[str, Any]:
    if not path.exists():
        return empty_daily_state(date_ny)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return empty_daily_state(date_ny)
    if not isinstance(data, dict):
        return empty_daily_state(date_ny)
    data.setdefault("date", date_ny)
    if not isinstance(data.get("dispatches"), list):
        data["dispatches"] = []
    if not isinstance(data.get("dispatched_windows"), list):
        data["dispatched_windows"] = []
    if not isinstance(data.get("live_seen_first_at"), dict):
        data["live_seen_first_at"] = {}
    return data


def save_daily_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


@contextlib.contextmanager
def state_file_lock(path: Path):
    """Advisory file lock so overlapping 5-minute ticks never race."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    with lock_path.open("a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def sync_legacy_dispatch_state(
    legacy_path: Path,
    *,
    date_ast: str,
    video_id: str,
    kind: str,
    when_ast: dt.datetime,
    slot: str = "midday_recap",
) -> None:
    """Record today's early/live dispatch into dispatch_state.json so the fallback skips."""
    try:
        if legacy_path.exists():
            data = json.loads(legacy_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {"dates": {}}
        else:
            data = {"dates": {}}
    except Exception:
        data = {"dates": {}}

    dates = dict(data.get("dates") or {})
    day = dict(dates.get(date_ast) or {})
    vids = list(day.get("video_ids") or [])
    if video_id and video_id not in vids:
        vids.append(video_id)
    day["video_ids"] = vids
    day["dispatched"] = True
    day["kind"] = kind
    day["at"] = when_ast.isoformat()
    slots = dict(day.get("slots") or {})
    slots[slot] = {"at": when_ast.isoformat(), "video_id": video_id, "kind": kind}
    day["slots"] = slots
    dates[date_ast] = day
    keep = sorted(dates)[-14:]
    data["dates"] = {k: dates[k] for k in keep}

    legacy_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = legacy_path.with_suffix(legacy_path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(legacy_path)


def has_viral_dispatch_today(date_str: str, state_dir: str | Path | None = None) -> bool:
    """Shared guard helper for bot/live_dispatch_trigger.py fallback checks."""
    path = daily_state_path(date_str, state_dir=state_dir)
    if not path.exists():
        return False
    state = load_daily_state(path, date_str)
    return len(state.get("dispatches") or []) > 0


# ---------------------------------------------------------------------------
# Non-overlapping special moment selection & multi-moment guardrails
# ---------------------------------------------------------------------------


def window_overlaps_existing(
    video_id: str,
    start_sec: float,
    end_sec: float,
    dispatched_windows: list[dict[str, Any]],
    *,
    min_gap_s: float = DEFAULT_MIN_WINDOW_GAP_S,
) -> bool:
    """Return True if [start_sec, end_sec] overlaps or is too close to any prior clip."""
    lo = float(start_sec)
    hi = float(end_sec)
    for win in dispatched_windows or []:
        if str(win.get("video_id") or "") != str(video_id):
            continue
        s0 = float(win.get("start_sec", win.get("start_s", 0.0))) - min_gap_s
        e0 = float(win.get("end_sec", win.get("end_s", 0.0))) + min_gap_s
        if lo <= e0 and hi >= s0:
            return True
    return False


def pick_next_special_moment(
    candidates: list[dict[str, Any]],
    video_id: str,
    dispatched_windows: list[dict[str, Any]],
    *,
    min_score: float = DEFAULT_SPECIAL_MOMENT_MIN_SCORE,
    min_gap_s: float = DEFAULT_MIN_WINDOW_GAP_S,
) -> dict[str, Any] | None:
    """Pick the highest-scoring non-overlapping special moment clearing min_score."""
    eligible: list[dict[str, Any]] = []
    for cand in candidates or []:
        score = float(cand.get("score") or 0.0)
        if score < min_score:
            continue
        start_sec = float(cand.get("start_sec", cand.get("start_s", 0.0)))
        end_sec = float(cand.get("end_sec", cand.get("end_s", start_sec + 45.0)))
        if end_sec <= start_sec:
            continue
        if window_overlaps_existing(
            video_id,
            start_sec,
            end_sec,
            dispatched_windows,
            min_gap_s=min_gap_s,
        ):
            continue
        eligible.append(
            {
                **cand,
                "video_id": video_id,
                "start_sec": round(start_sec, 1),
                "end_sec": round(end_sec, 1),
                "score": round(score, 2),
            }
        )
    if not eligible:
        return None
    eligible.sort(key=lambda c: float(c.get("score") or 0.0), reverse=True)
    return eligible[0]


def _last_dispatch_age_minutes(state: dict[str, Any], now: dt.datetime) -> float | None:
    dispatches = state.get("dispatches") or []
    if not dispatches:
        return None
    latest_dt: dt.datetime | None = None
    for item in dispatches:
        ts = parse_iso_ny(str(item.get("at_ny") or item.get("at") or ""))
        if ts is not None and (latest_dt is None or ts > latest_dt):
            latest_dt = ts
    if latest_dt is None:
        return None
    return max(0.0, (ny_now(now) - latest_dt).total_seconds() / 60.0)


def _live_elapsed_minutes(
    stream: dict[str, Any],
    state: dict[str, Any],
    now: dt.datetime,
) -> float:
    now_ny = ny_now(now)
    start_dt = parse_iso_ny(str(stream.get("start_timestamp") or ""))
    if start_dt is not None:
        return max(0.0, (now_ny - start_dt).total_seconds() / 60.0)
    vid = str(stream.get("video_id") or "")
    first_seen = parse_iso_ny((state.get("live_seen_first_at") or {}).get(vid))
    if first_seen is not None:
        return max(0.0, (now_ny - first_seen).total_seconds() / 60.0)
    return 0.0


def decide_watch_action(
    now: dt.datetime,
    *,
    streams: list[dict[str, Any]],
    state: dict[str, Any],
    max_daily_clips: int = DEFAULT_MAX_DAILY_CLIPS,
    cooldown_minutes: int = DEFAULT_COOLDOWN_MIN,
    live_min_elapsed_min: int = DEFAULT_LIVE_MIN_ELAPSED_MIN,
    min_stream_duration_s: int = DEFAULT_MIN_STREAM_DURATION_S,
    post_live_clip2_min_duration_s: int = DEFAULT_POST_LIVE_CLIP2_MIN_DURATION_S,
    post_live_clip3_min_duration_s: int = DEFAULT_POST_LIVE_CLIP3_MIN_DURATION_S,
    active_gha_run: bool = False,
    enable_live_moment: bool = True,
    special_moments: dict[str, list[dict[str, Any]]] | None = None,
    min_moment_score: float = DEFAULT_SPECIAL_MOMENT_MIN_SCORE,
    min_window_gap_s: float = DEFAULT_MIN_WINDOW_GAP_S,
    force: bool = False,
) -> dict[str, Any]:
    """Pure decision engine for early-finish + live-moment + multi-moment clipping."""
    now_ny = ny_now(now)
    today_ny = now_ny.date().isoformat()
    dispatches = list(state.get("dispatches") or [])
    dispatched_windows = list(state.get("dispatched_windows") or [])

    if not force:
        if active_gha_run:
            return {
                "action": "wait",
                "trigger_kind": "none",
                "video_id": "",
                "reason": "GitHub Actions shorts-autopost.yml run already queued or in_progress",
            }
        if len(dispatches) >= max_daily_clips:
            return {
                "action": "skip",
                "trigger_kind": "none",
                "video_id": "",
                "reason": f"daily cap reached ({len(dispatches)}/{max_daily_clips} clips today)",
            }
        age_min = _last_dispatch_age_minutes(state, now_ny)
        if age_min is not None and age_min < cooldown_minutes:
            remaining = round(cooldown_minutes - age_min, 1)
            return {
                "action": "wait",
                "trigger_kind": "none",
                "video_id": "",
                "reason": f"cooldown active ({remaining}m remaining of {cooldown_minutes}m)",
            }

    # Filter streams to today (America/New_York date)
    todays_streams = [
        s for s in (streams or [])
        if str(s.get("ny_date") or "") == today_ny
    ]

    if not todays_streams:
        return {
            "action": "wait",
            "trigger_kind": "none",
            "video_id": "",
            "reason": f"no Coach Zuri stream found for NY date {today_ny} yet",
        }

    # Prefer active live stream first, then finished streams from today
    for stream in todays_streams:
        vid = str(stream.get("video_id") or "")
        status = str(stream.get("live_status") or "unknown").lower()
        title = str(stream.get("title") or "")
        dur = stream.get("duration_sec")

        if status == "is_upcoming":
            return {
                "action": "wait",
                "trigger_kind": "none",
                "video_id": vid,
                "title": title,
                "reason": f"today's stream {vid} is_upcoming (not started yet)",
            }

        if status == "is_live":
            if not enable_live_moment:
                return {
                    "action": "wait",
                    "trigger_kind": "none",
                    "video_id": vid,
                    "title": title,
                    "reason": f"today's stream {vid} is_live (waiting for finish)",
                }
            elapsed = _live_elapsed_minutes(stream, state, now_ny)
            if not force and elapsed < live_min_elapsed_min:
                return {
                    "action": "wait",
                    "trigger_kind": "none",
                    "video_id": vid,
                    "title": title,
                    "reason": (
                        f"today's stream {vid} is_live ({elapsed:.1f}m elapsed < "
                        f"{live_min_elapsed_min}m warmup)"
                    ),
                }
            # If caller provided candidate moments (e.g. from DVR/caption scan or tests),
            # require a high-score non-overlapping moment before dispatching.
            if special_moments is not None:
                best = pick_next_special_moment(
                    special_moments.get(vid) or [],
                    vid,
                    dispatched_windows,
                    min_score=min_moment_score,
                    min_gap_s=min_window_gap_s,
                )
                if best is None:
                    return {
                        "action": "wait",
                        "trigger_kind": "none",
                        "video_id": vid,
                        "title": title,
                        "reason": f"stream {vid} is_live; no new special moment >= {min_moment_score}",
                    }
                return {
                    "action": "dispatch",
                    "trigger_kind": "live_moment",
                    "video_id": vid,
                    "title": title,
                    "window": {"start_sec": best["start_sec"], "end_sec": best["end_sec"]},
                    "moment_score": best["score"],
                    "reason": (
                        f"live special moment in {vid} "
                        f"[{best['start_sec']}-{best['end_sec']}s] score={best['score']}"
                    ),
                }
            # Reserve at least 1 daily slot for early_finish once the stream ends
            # so empty live_moment GHA probes cannot exhaust the daily cap.
            live_probes_today = sum(
                1 for d in dispatches if str(d.get("trigger_kind") or "") == "live_moment"
            )
            max_live_probes = max(1, max_daily_clips - 1) if max_daily_clips >= 2 else max_daily_clips
            if not force and live_probes_today >= max_live_probes:
                return {
                    "action": "wait",
                    "trigger_kind": "none",
                    "video_id": vid,
                    "title": title,
                    "reason": (
                        f"stream {vid} is_live; reserved final slot for early_finish "
                        f"({live_probes_today}/{max_live_probes} live probes used)"
                    ),
                }
            # Lightweight VPS mode: delegate DVR/caption moment scan to GHA runner
            return {
                "action": "dispatch",
                "trigger_kind": "live_moment",
                "video_id": vid,
                "title": title,
                "window": None,
                "moment_score": None,
                "reason": (
                    f"stream {vid} is_live ({elapsed:.1f}m elapsed); dispatching GHA live_moment DVR scan"
                ),
            }

        if status in ("was_live", "not_live"):
            # Guard against <5 min false-start stream reconnect glitches
            if dur is not None and int(dur) < min_stream_duration_s and not force:
                return {
                    "action": "wait",
                    "trigger_kind": "none",
                    "video_id": vid,
                    "title": title,
                    "reason": (
                        f"ignoring short stream {vid} ({dur}s < {min_stream_duration_s}s glitch guard)"
                    ),
                }

            already_finished_dispatched = any(
                str(d.get("video_id") or "") == vid
                and str(d.get("trigger_kind") or "") == "early_finish"
                for d in dispatches
            )

            if not already_finished_dispatched:
                chosen_window = None
                chosen_score = None
                if special_moments is not None:
                    best = pick_next_special_moment(
                        special_moments.get(vid) or [],
                        vid,
                        dispatched_windows,
                        min_score=min_moment_score,
                        min_gap_s=min_window_gap_s,
                    )
                    if best is not None:
                        chosen_window = {"start_sec": best["start_sec"], "end_sec": best["end_sec"]}
                        chosen_score = best["score"]
                return {
                    "action": "dispatch",
                    "trigger_kind": "early_finish",
                    "video_id": vid,
                    "title": title,
                    "window": chosen_window,
                    "moment_score": chosen_score,
                    "reason": f"today's stream {vid} finished ({status}, dur={dur}s)",
                }

            # Already dispatched early_finish for this video_id: check for another distinct moment!
            if special_moments is not None:
                best = pick_next_special_moment(
                    special_moments.get(vid) or [],
                    vid,
                    dispatched_windows,
                    min_score=min_moment_score,
                    min_gap_s=min_window_gap_s,
                )
                if best is not None:
                    return {
                        "action": "dispatch",
                        "trigger_kind": "post_live_moment",
                        "video_id": vid,
                        "title": title,
                        "window": {"start_sec": best["start_sec"], "end_sec": best["end_sec"]},
                        "moment_score": best["score"],
                        "reason": (
                            f"additional special moment in {vid} "
                            f"[{best['start_sec']}-{best['end_sec']}s] score={best['score']}"
                        ),
                    }
                return {
                    "action": "skip",
                    "trigger_kind": "none",
                    "video_id": vid,
                    "title": title,
                    "reason": f"no additional special moments left for {vid} ({len(dispatches)}/{max_daily_clips})",
                }

            # Lightweight VPS mode: allow additional post-live clips on subsequent ticks
            # (cooldown, active GHA run, and max_daily_clips are already enforced above)
            # when the finished stream is long enough to contain multiple distinct moments.
            post_live_count = sum(
                1
                for d in dispatches
                if str(d.get("video_id") or "") == vid
                and str(d.get("trigger_kind") or "")
                in ("early_finish", "post_live_moment", "multi_moment")
            )
            next_clip_num = post_live_count + 1
            required_dur_s = (
                post_live_clip2_min_duration_s
                if next_clip_num == 2
                else post_live_clip3_min_duration_s
            )
            if not force and (dur is None or int(dur) < required_dur_s):
                dur_label = f"{dur}s" if dur is not None else "unknown"
                return {
                    "action": "skip",
                    "trigger_kind": "none",
                    "video_id": vid,
                    "title": title,
                    "reason": (
                        f"stream {vid} too short for post_live_moment clip #{next_clip_num} "
                        f"(dur={dur_label} < {required_dur_s}s)"
                    ),
                }

            return {
                "action": "dispatch",
                "trigger_kind": "post_live_moment",
                "video_id": vid,
                "title": title,
                "window": None,
                "moment_score": None,
                "reason": (
                    f"post-live multi-moment clip #{next_clip_num} for {vid} "
                    f"(dur={dur}s >= {required_dur_s}s, {len(dispatches) + 1}/{max_daily_clips})"
                ),
            }

    return {
        "action": "wait",
        "trigger_kind": "none",
        "video_id": "",
        "reason": "today's candidate streams have unknown status; waiting",
    }


# ---------------------------------------------------------------------------
# GitHub Actions guard & workflow_dispatch
# ---------------------------------------------------------------------------


def has_active_gha_run(token: str, *, getter: Callable[..., str] | None = None) -> bool:
    """Return True if shorts-autopost.yml currently has a queued/in_progress run."""
    if not token:
        return False
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": UA,
    }
    try:
        if getter is not None:
            raw = getter(GITHUB_RUNS_URL)
        else:
            raw = http_get(GITHUB_RUNS_URL, headers=headers)
        data = json.loads(raw)
    except Exception as exc:
        log(f"GHA active-run check skipped (fail-open): {exc}")
        return False
    for run_item in data.get("workflow_runs") or []:
        status = str(run_item.get("status") or "").lower()
        if status in ("queued", "in_progress", "waiting", "pending", "requested"):
            return True
    return False


def build_dispatch_payload(decision: dict[str, Any]) -> dict[str, Any]:
    vid = str(decision.get("video_id") or "")
    trigger_kind = str(decision.get("trigger_kind") or "early_finish")
    if trigger_kind == "live_moment":
        clip_trigger = "live_moment"
    elif trigger_kind in ("post_live_moment", "multi_moment"):
        clip_trigger = "post_live_moment"
    else:
        clip_trigger = "early_finish"
    window = decision.get("window") or None
    clip_window = ""
    if isinstance(window, dict) and "start_sec" in window and "end_sec" in window:
        clip_window = f"{window['start_sec']}-{window['end_sec']}"
    return {
        "ref": "main",
        "inputs": {
            "mode": "auto",
            "video_url": WATCH_URL.format(video_id=vid) if vid else "",
            "lang": "es",
            "dry_run": "false",
            "scheduled_mode": "false",
            "slot": "midday_recap",
            "clip_trigger": clip_trigger,
            "clip_window": clip_window,
        },
    }


def post_workflow_dispatch(token: str, payload: dict[str, Any], *, opener=None) -> int:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        GITHUB_DISPATCH_URL,
        data=body,
        method="POST",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": UA,
        },
    )
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(req, timeout=HTTP_TIMEOUT) as resp:
            return int(getattr(resp, "status", 204) or 204)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"GitHub dispatch HTTP {exc.code}: {detail}") from exc


# ---------------------------------------------------------------------------
# GHA-side live DVR / caption special-moment scanner (runs on ubuntu-latest)
# ---------------------------------------------------------------------------


def scan_live_dvr_moment(
    video_url: str,
    work_dir: Path | None = None,
    *,
    ledger: dict[str, Any] | None = None,
    min_score: float = DEFAULT_SPECIAL_MOMENT_MIN_SCORE,
    min_gap_s: float = DEFAULT_MIN_WINDOW_GAP_S,
) -> dict[str, Any]:
    """Scan a live or recently finished stream for a high-score special moment.

    Designed to run on GitHub Actions (7 GB RAM, yt-dlp + faster-whisper + cookies).
    Fails closed cleanly if YouTube blocks live DVR/captions while `is_live`.
    """
    m = re.search(r"(?:v=|youtu\.be/)([A-Za-z0-9_-]{11})", video_url or "")
    video_id = m.group(1) if m else ""
    if not video_id:
        return {"found": False, "reason": "invalid_video_url"}

    automation_dir = Path(__file__).resolve().parent
    if str(automation_dir) not in sys.path:
        sys.path.insert(0, str(automation_dir))

    try:
        import v9_highlights as v9
        import whisper_transcript as wt
    except Exception as exc:
        return {"found": False, "reason": f"scanner_imports_unavailable: {exc}"}

    used_windows = [
        {
            "video_id": str(seg.get("video_id") or ""),
            "start_sec": float(seg.get("start_s", 0.0)),
            "end_sec": float(seg.get("end_s", 0.0)),
        }
        for seg in ((ledger or {}).get("used_segments") or [])
    ]

    tmp_ctx = (
        contextlib.nullcontext(work_dir)
        if work_dir is not None
        else tempfile.TemporaryDirectory(prefix="zuri_live_scan_")
    )
    with tmp_ctx as tmp_path:
        work = Path(tmp_path)
        work.mkdir(parents=True, exist_ok=True)
        cues: list[dict[str, Any]] = []
        try:
            cues, _ = wt.load_class_cues(video_url, work)
        except Exception as exc:
            log(f"live DVR cue load failed for {video_id}: {exc}")
            cues = []

        if len(cues) < 5:
            return {
                "found": False,
                "reason": "live_dvr_captions_or_audio_unavailable_yet",
                "video_id": video_id,
            }

        scored = v9.score_highlight_windows(
            cues,
            video_id=video_id,
            ledger=ledger,
            min_gap_s=min_gap_s,
            max_results=5,
        )
        best = pick_next_special_moment(
            scored,
            video_id,
            used_windows,
            min_score=min_score,
            min_gap_s=min_gap_s,
        )
        if best is None:
            return {
                "found": False,
                "reason": f"no_moment_above_threshold_{min_score}",
                "video_id": video_id,
                "candidates_checked": len(scored),
            }
        return {"found": True, "video_id": video_id, "moment": best}


# ---------------------------------------------------------------------------
# CLI entrypoint
# ---------------------------------------------------------------------------


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        description="Watch Coach Zuri's @VectorGames_ stream for early finishes and special moments"
    )
    p.add_argument("--dry-run", action="store_true", help="Log decision without dispatching or writing state")
    p.add_argument("--force", action="store_true", help="Ignore cooldown/cap/active-run guards")
    p.add_argument("--no-live-moment", action="store_true", help="Only trigger on was_live finish (disable is_live probes)")
    p.add_argument("--now", default="", help="Override current time (ISO-8601) for tests")
    p.add_argument("--state-dir", default="", help="Override VIRAL_DISPATCH_STATE_DIR")
    p.add_argument("--legacy-state-path", default="", help="Override DISPATCH_STATE_PATH")
    p.add_argument("--max-daily-clips", type=int, default=0, help="Override MAX_DAILY_CLIPS")
    p.add_argument("--cooldown-min", type=int, default=-1, help="Override DISPATCH_COOLDOWN_MIN")
    return p.parse_args(argv)


def run(
    argv=None,
    *,
    getter: Callable[[str], str] | None = None,
    gha_getter: Callable[[str], str] | None = None,
    poster=None,
) -> int:
    args = parse_args(argv)
    now_dt = dt.datetime.fromisoformat(args.now) if args.now else None
    now_ny = ny_now(now_dt)
    now_ast = ast_now(now_ny)
    date_ny = now_ny.date().isoformat()
    date_ast = now_ast.date().isoformat()

    channel_id, handle = load_channel()
    max_daily = args.max_daily_clips or env_int("MAX_DAILY_CLIPS", DEFAULT_MAX_DAILY_CLIPS, minimum=1)
    cooldown_min = (
        args.cooldown_min
        if args.cooldown_min >= 0
        else env_int("DISPATCH_COOLDOWN_MIN", DEFAULT_COOLDOWN_MIN, minimum=0)
    )
    live_min_elapsed = env_int("LIVE_MIN_ELAPSED_MIN", DEFAULT_LIVE_MIN_ELAPSED_MIN, minimum=0)
    min_dur_s = env_int("MIN_STREAM_DURATION_S", DEFAULT_MIN_STREAM_DURATION_S, minimum=0)
    post_live_clip2_min_dur_s = env_int(
        "POST_LIVE_CLIP2_MIN_DURATION_S", DEFAULT_POST_LIVE_CLIP2_MIN_DURATION_S, minimum=0
    )
    post_live_clip3_min_dur_s = env_int(
        "POST_LIVE_CLIP3_MIN_DURATION_S", DEFAULT_POST_LIVE_CLIP3_MIN_DURATION_S, minimum=0
    )
    enable_live_moment = (not args.no_live_moment) and env_bool("ENABLE_LIVE_MOMENT_SCAN", True)

    state_file = daily_state_path(date_ny, state_dir=args.state_dir or None)
    legacy_file = Path(
        args.legacy_state_path
        or os.environ.get("DISPATCH_STATE_PATH")
        or DEFAULT_LEGACY_STATE_PATH
    )

    log(
        f"tick {now_ny:%Y-%m-%d %H:%M %Z} ({now_ast:%H:%M AST}) "
        f"channel={handle} ({channel_id}) max_clips={max_daily} cooldown={cooldown_min}m"
    )

    lock_ctx = contextlib.nullcontext() if args.dry_run else state_file_lock(state_file)
    with lock_ctx:
        state = load_daily_state(state_file, date_ny)
        streams = fetch_channel_streams_metadata(
            channel_id,
            handle,
            now=now_ny,
            getter=getter,
            max_candidates=3,
        )

        # Record first-seen timestamp for any active live stream today
        state_dirty = False
        for s in streams:
            if s.get("ny_date") == date_ny and s.get("live_status") == "is_live":
                vid = str(s.get("video_id") or "")
                if vid and vid not in state["live_seen_first_at"]:
                    state["live_seen_first_at"][vid] = now_ny.isoformat()
                    state_dirty = True

        token = dispatch_token()
        active_gha = False if args.force else has_active_gha_run(token, getter=gha_getter)

        decision = decide_watch_action(
            now_ny,
            streams=streams,
            state=state,
            max_daily_clips=max_daily,
            cooldown_minutes=cooldown_min,
            live_min_elapsed_min=live_min_elapsed,
            min_stream_duration_s=min_dur_s,
            post_live_clip2_min_duration_s=post_live_clip2_min_dur_s,
            post_live_clip3_min_duration_s=post_live_clip3_min_dur_s,
            active_gha_run=active_gha,
            enable_live_moment=enable_live_moment,
            force=args.force,
        )

        log(
            f"decision action={decision['action']} kind={decision['trigger_kind']} "
            f"video_id={decision.get('video_id') or '-'} reason={decision['reason']}"
        )

        if state_dirty and not args.dry_run:
            save_daily_state(state_file, state)

        if decision["action"] != "dispatch":
            return 0

        payload = build_dispatch_payload(decision)
        log(f"payload {json.dumps(payload, separators=(',', ':'))}")

        if args.dry_run:
            log("dry-run: skipping GitHub POST and state write")
            return 0

        if not token:
            log("GITHUB_DISPATCH_TOKEN missing (also checked GH_TOKEN, GITHUB_TOKEN); skip dispatch")
            return 0

        try:
            http_status = (poster or post_workflow_dispatch)(token, payload)
        except Exception as exc:
            log(f"GitHub workflow_dispatch failed: {exc}")
            return 1
        if http_status not in (200, 204):
            log(f"GitHub workflow_dispatch unexpected HTTP {http_status}")
            return 1

        vid = str(decision.get("video_id") or "")
        record = {
            "at_ny": now_ny.isoformat(),
            "at_ast": now_ast.isoformat(),
            "video_id": vid,
            "title": str(decision.get("title") or ""),
            "trigger_kind": str(decision.get("trigger_kind") or "early_finish"),
            "window": decision.get("window"),
            "moment_score": decision.get("moment_score"),
            "http_status": http_status,
        }
        state["dispatches"].append(record)
        win = decision.get("window")
        if isinstance(win, dict) and "start_sec" in win and "end_sec" in win:
            state["dispatched_windows"].append(
                {
                    "video_id": vid,
                    "start_sec": float(win["start_sec"]),
                    "end_sec": float(win["end_sec"]),
                }
            )
        save_daily_state(state_file, state)

        try:
            sync_legacy_dispatch_state(
                legacy_file,
                date_ast=date_ast,
                video_id=vid,
                kind=record["trigger_kind"],
                when_ast=now_ast,
            )
        except Exception as exc:
            log(f"legacy dispatch_state sync warning: {exc}")

        log(
            f"dispatched shorts-autopost.yml video_id={vid} kind={record['trigger_kind']} "
            f"clip={len(state['dispatches'])}/{max_daily} http={http_status}"
        )
        return 0


def main() -> int:
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
