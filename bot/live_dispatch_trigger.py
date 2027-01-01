#!/usr/bin/env python3
"""Tiny post-live watcher that fires GitHub workflow_dispatch with zero cron lag.

Polls Coach Zuri / Vector Games public YouTube RSS, checks whether today's
stream is still live, and POSTs shorts-autopost.yml on GitHub's runner.
Stdlib only. Safe on a 1 GB VPS that already runs the trade copier.

Usage:
  python3 bot/live_dispatch_trigger.py --dry-run
  python3 bot/live_dispatch_trigger.py
  python3 bot/live_dispatch_trigger.py --force --dry-run
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from zoneinfo import ZoneInfo

AST = ZoneInfo("America/Puerto_Rico")
REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCES_PATH = REPO_ROOT / "automation" / "sources.json"

DEFAULT_CHANNEL_ID = "UC5XXALyV0HwtjbGwiDtuGGA"
DEFAULT_CHANNEL_HANDLE = "@vectorgames_"
RSS_FEED = "https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
WATCH_URL = "https://www.youtube.com/watch?v={video_id}"
CHANNEL_LIVE_URL = "https://www.youtube.com/channel/{channel_id}/live"
GITHUB_DISPATCH_URL = (
    "https://api.github.com/repos/andygold777/mercado930/actions/workflows/"
    "shorts-autopost.yml/dispatches"
)
DEFAULT_STATE_PATH = "/var/lib/mercado930/dispatch_state.json"
FALLBACK_VIDEO_ID = "fallback"
FALLBACK_MINUTES = 13 * 60 + 30  # 13:30 America/Puerto_Rico
HTTP_TIMEOUT = 12
UA = "Mozilla/5.0 (compatible; mercado930-dispatch/1.0)"

ATOM_NS = {
    "a": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}

# Exact workflow_dispatch inputs for the Spanish daily Short.
# GitHub's REST API requires every input value to be a string.
SLOTS = ("morning_open", "midday_recap", "evening_zuri")
SLOT_MINUTES = {
    "morning_open": 8 * 60 + 45,
    "midday_recap": 12 * 60,
    "evening_zuri": 18 * 60,
}

DISPATCH_PAYLOAD = {
    "ref": "main",
    "inputs": {
        "mode": "auto",
        "video_url": "",
        "lang": "es",
        "dry_run": "false",
        "scheduled_mode": "true",
        "slot": "midday_recap",
    },
}


def log(msg: str) -> None:
    print(f"[live_dispatch] {msg}", file=sys.stderr)


def dispatch_token() -> str:
    for key in ("GITHUB_DISPATCH_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        value = (os.environ.get(key) or "").strip()
        if value:
            return value
    return ""


def state_path() -> Path:
    return Path(os.environ.get("DISPATCH_STATE_PATH") or DEFAULT_STATE_PATH)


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
        handle = "@" + url.rstrip("/").split("@", 1)[1]
    return channel_id, handle


def http_get(url: str, timeout: int = HTTP_TIMEOUT) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def parse_rss_entries(xml_text: str) -> list[dict]:
    root = ET.fromstring(xml_text)
    entries: list[dict] = []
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
            }
        )
    return entries


def parse_published_ast(published: str) -> dt.datetime | None:
    text = (published or "").strip()
    if not text:
        return None
    try:
        parsed = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(AST)


def ast_now(now: dt.datetime | None = None) -> dt.datetime:
    if now is None:
        return dt.datetime.now(AST)
    if now.tzinfo is None:
        now = now.replace(tzinfo=AST)
    return now.astimezone(AST)


def video_page_status(html_text: str) -> str:
    """Return live, upcoming, finished, or unknown from a public watch page."""
    html_text = html_text or ""
    if '"isUpcoming":true' in html_text or '"isUpcoming": true' in html_text:
        return "upcoming"
    if "LIVE_STREAM_OFFLINE" in html_text and (
        "will begin" in html_text.lower() or '"isUpcoming":true' in html_text
    ):
        return "upcoming"
    if '"isLiveNow":true' in html_text or '"isLiveNow": true' in html_text:
        return "live"
    if "watching now" in html_text.lower() and (
        '"isLive":true' in html_text or '"isLive": true' in html_text
    ):
        return "live"
    if '"isLiveNow":false' in html_text or '"isLiveNow": false' in html_text:
        return "finished"
    if "LIVE_STREAM_OFFLINE" in html_text:
        return "finished"
    if '"isLive":false' in html_text or '"isLive": false' in html_text:
        return "finished"
    # Regular VODs often omit live markers (or return LOGIN_REQUIRED).
    if "ytInitialPlayerResponse" in html_text or "playabilityStatus" in html_text:
        return "finished"
    return "unknown"


def extract_canonical_video_id(html_text: str) -> str:
    marker = 'rel="canonical" href="https://www.youtube.com/watch?v='
    idx = (html_text or "").find(marker)
    if idx < 0:
        marker = "watch?v="
        idx = (html_text or "").find(marker)
        if idx < 0:
            return ""
        return html_text[idx + len(marker) : idx + len(marker) + 11]
    start = idx + len(marker)
    return html_text[start : start + 11]


def load_state(path: Path) -> dict:
    if not path.exists():
        return {"dates": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"dates": {}}
    if not isinstance(data, dict):
        return {"dates": {}}
    dates = data.get("dates")
    if not isinstance(dates, dict):
        data["dates"] = {}
    return data


def save_state(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def slot_for_time(now: dt.datetime, override: str = "") -> str:
    key = (override or "").strip()
    if key in SLOTS:
        return key
    local = ast_now(now)
    minutes = local.hour * 60 + local.minute
    if minutes < 10 * 60 + 30:
        return "morning_open"
    if minutes < 16 * 60:
        return "midday_recap"
    return "evening_zuri"


MERCADO930_CHANNEL_ID = "UCMMRqgos55yR-7Eu-t7Fd7A"


def mercado930_posted_today(today: dt.date, getter=None) -> bool:
    """Return True if the Mercado 930 YouTube RSS feed already shows an upload today (AST)."""
    getter = getter or http_get
    try:
        xml_text = getter(RSS_FEED.format(channel_id=MERCADO930_CHANNEL_ID))
        root = ET.fromstring(xml_text)
        feed_cid = (root.findtext("yt:channelId", default="", namespaces=ATOM_NS) or "").strip()
        feed_title = (root.findtext("a:title", default="", namespaces=ATOM_NS) or "").strip().lower()
        if feed_cid and feed_cid != MERCADO930_CHANNEL_ID:
            return False
        if "vector games" in feed_title:
            return False
        entries = parse_rss_entries(xml_text)
    except Exception:
        return False
    return bool(todays_rss_entries(entries, today))


def already_dispatched(state: dict, date_str: str, video_id: str, slot: str = "") -> bool:
    day = (state.get("dates") or {}).get(date_str) or {}
    if not isinstance(day, dict):
        return False
    # Strictly 1 Spanish Short per day on YouTube: once any slot was dispatched today, block further dispatches.
    if day.get("dispatched"):
        return True
    slots = day.get("slots") or {}
    if slot and slots.get(slot):
        return True
    video_ids = day.get("video_ids") or []
    if video_id and video_id in video_ids:
        return True
    if video_id == FALLBACK_VIDEO_ID and day.get("fallback"):
        return True
    return False


def record_dispatch(
    state: dict,
    date_str: str,
    video_id: str,
    kind: str,
    when: dt.datetime,
    slot: str = "",
) -> dict:
    dates = dict(state.get("dates") or {})
    day = dict(dates.get(date_str) or {})
    video_ids = list(day.get("video_ids") or [])
    if video_id and video_id not in video_ids:
        video_ids.append(video_id)
    day["video_ids"] = video_ids
    day["dispatched"] = True
    day["kind"] = kind
    day["at"] = when.isoformat()
    if slot:
        slots = dict(day.get("slots") or {})
        slots[slot] = {"at": when.isoformat(), "video_id": video_id, "kind": kind}
        day["slots"] = slots
    if kind == "fallback" or video_id == FALLBACK_VIDEO_ID:
        day["fallback"] = True
    dates[date_str] = day
    # Keep a short history so the file stays tiny.
    keep = sorted(dates)[-14:]
    state["dates"] = {key: dates[key] for key in keep}
    return state


def todays_rss_entries(entries: list[dict], today: dt.date) -> list[dict]:
    matched = []
    for entry in entries:
        when = parse_published_ast(str(entry.get("published") or ""))
        if when is not None and when.date() == today:
            matched.append(entry)
    return matched


def fetch_video_status(video_id: str, getter=None) -> str:
    getter = getter or http_get
    try:
        html_text = getter(WATCH_URL.format(video_id=video_id))
    except Exception as exc:
        log(f"watch page check failed for {video_id}: {exc}")
        return "unknown"
    return video_page_status(html_text)


def channel_active_live_today(channel_id: str, today: dt.date, getter=None) -> str:
    """Return today's actively live/upcoming video id from the channel /live page."""
    getter = getter or http_get
    try:
        html_text = getter(CHANNEL_LIVE_URL.format(channel_id=channel_id))
    except Exception as exc:
        log(f"channel live page check failed: {exc}")
        return ""
    status = video_page_status(html_text)
    if status not in ("live", "upcoming"):
        return ""
    video_id = extract_canonical_video_id(html_text)
    if not video_id:
        return ""
    page_status = fetch_video_status(video_id, getter=getter)
    if page_status not in ("live", "upcoming"):
        return ""
    # Ignore stale placeholders whose publish date is not today.
    try:
        watch_html = getter(WATCH_URL.format(video_id=video_id))
    except Exception:
        return video_id
    published = ""
    for key in ('"publishDate":"', '"uploadDate":"', '"startTimestamp":"'):
        idx = watch_html.find(key)
        if idx >= 0:
            published = watch_html[idx + len(key) :].split('"', 1)[0]
            break
    when = parse_published_ast(published)
    if when is not None and when.date() != today:
        log(f"ignoring stale channel live placeholder {video_id} from {when.date().isoformat()}")
        return ""
    return video_id


def decide_action(
    now: dt.datetime,
    *,
    today_entries: list[dict],
    statuses: dict[str, str],
    channel_live_id: str,
    allow_fallback: bool,
    force: bool,
) -> dict:
    local = ast_now(now)
    if force:
        video_id = (today_entries[0]["video_id"] if today_entries else FALLBACK_VIDEO_ID)
        return {"action": "dispatch", "kind": "force", "video_id": video_id, "reason": "forced"}

    if channel_live_id:
        return {
            "action": "wait",
            "kind": "live",
            "video_id": channel_live_id,
            "reason": f"today's stream {channel_live_id} is still live or upcoming",
        }

    for entry in today_entries:
        video_id = entry["video_id"]
        status = statuses.get(video_id) or "unknown"
        if status in ("live", "upcoming"):
            return {
                "action": "wait",
                "kind": "live",
                "video_id": video_id,
                "reason": f"{video_id} is still {status}",
            }
        if status in ("finished", "unknown"):
            return {
                "action": "dispatch",
                "kind": "live",
                "video_id": video_id,
                "reason": f"today's video {video_id} is finished ({status})",
            }

    minutes = local.hour * 60 + local.minute
    weekday = local.weekday() < 5
    if allow_fallback and weekday and minutes >= FALLBACK_MINUTES:
        return {
            "action": "dispatch",
            "kind": "fallback",
            "video_id": FALLBACK_VIDEO_ID,
            "reason": "13:30 AST fallback; no finished live/upload dispatched today",
        }
    return {
        "action": "wait",
        "kind": "wait",
        "video_id": "",
        "reason": "waiting for today's finished Coach Zuri live or 13:30 AST fallback",
    }


def post_dispatch(token: str, payload: dict | None = None, opener=None) -> int:
    body = json.dumps(payload or DISPATCH_PAYLOAD).encode("utf-8")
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


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Dispatch shorts-autopost.yml after Coach Zuri's live ends")
    parser.add_argument("--dry-run", action="store_true", help="Log the decision and payload; do not POST or write state")
    parser.add_argument("--force", action="store_true", help="Dispatch even if already sent today or the live is unfinished")
    parser.add_argument(
        "--allow-fallback",
        dest="allow_fallback",
        action="store_true",
        default=True,
        help="At/after 13:30 AST on weekdays, dispatch if nothing was sent today (default)",
    )
    parser.add_argument(
        "--no-allow-fallback",
        dest="allow_fallback",
        action="store_false",
        help="Disable the 13:30 AST fallback",
    )
    parser.add_argument("--now", default="", help="Override current time (ISO-8601) for tests")
    parser.add_argument("--state-path", default="", help="Override DISPATCH_STATE_PATH")
    parser.add_argument(
        "--slot",
        default="",
        choices=["", "morning_open", "midday_recap", "evening_zuri"],
        help="Peak window slot passed to shorts-autopost.yml",
    )
    return parser.parse_args(argv)


def run(argv=None, *, getter=None, poster=None) -> int:
    args = parse_args(argv)
    getter = getter or http_get
    now = ast_now(dt.datetime.fromisoformat(args.now) if args.now else None)
    date_str = now.date().isoformat()
    path = Path(args.state_path) if args.state_path else state_path()
    channel_id, handle = load_channel()
    log(f"tick {now:%Y-%m-%d %H:%M} AST channel {handle} {channel_id}")

    slot = slot_for_time(now, getattr(args, "slot", "") or "")
    state = load_state(path)
    if not args.force and already_dispatched(state, date_str, "", slot=slot):
        log(f"skip: already dispatched for {date_str} (1/day guard, slot={slot})")
        return 0
    if not args.force and mercado930_posted_today(now.date(), getter=getter):
        log(f"skip: Mercado 930 YouTube RSS already has an upload for {date_str} (1/day guard)")
        return 0
    if not args.force and slot == "midday_recap":
        viral_state = path.parent / f"viral_dispatch_{date_str}.json"
        if viral_state.exists():
            try:
                vdata = json.loads(viral_state.read_text(encoding="utf-8"))
                if isinstance(vdata, dict) and (vdata.get("dispatches") or []):
                    log(f"skip: zuri_live_watcher already dispatched midday_recap for {date_str}")
                    return 0
            except Exception:
                pass

    try:
        xml_text = getter(RSS_FEED.format(channel_id=channel_id))
        entries = parse_rss_entries(xml_text)
    except Exception as exc:
        log(f"RSS fetch/parse failed: {exc}")
        entries = []

    today_entries = todays_rss_entries(entries, now.date())
    statuses: dict[str, str] = {}
    for entry in today_entries[:3]:
        statuses[entry["video_id"]] = fetch_video_status(entry["video_id"], getter=getter)

    live_id = ""
    if not today_entries or any(statuses.get(e["video_id"]) in ("live", "upcoming", "unknown") for e in today_entries):
        live_id = channel_active_live_today(channel_id, now.date(), getter=getter)

    # Peak-window cadence: morning and evening always dispatch. Midday still waits
    # for today's live unless --force or the 13:30 fallback window has passed.
    if slot == "midday_recap" and not args.force:
        decision = decide_action(
            now,
            today_entries=today_entries,
            statuses=statuses,
            channel_live_id=live_id,
            allow_fallback=args.allow_fallback,
            force=args.force,
        )
    else:
        video_guess = today_entries[0]["video_id"] if today_entries else FALLBACK_VIDEO_ID
        decision = {
            "action": "dispatch",
            "kind": slot,
            "video_id": video_guess,
            "reason": f"{slot} peak window",
        }
    log(f"decision {decision['action']}: {decision['reason']} slot={slot}")

    if decision["action"] != "dispatch":
        return 0

    video_id = str(decision.get("video_id") or FALLBACK_VIDEO_ID)
    if not args.force and already_dispatched(state, date_str, video_id, slot=slot):
        log(f"skip: already dispatched {date_str} {slot} {video_id}")
        return 0

    payload = dict(DISPATCH_PAYLOAD)
    payload["inputs"] = dict(DISPATCH_PAYLOAD["inputs"])
    payload["inputs"]["slot"] = slot
    log(f"payload {json.dumps(payload, separators=(',', ':'))}")

    if args.dry_run:
        log("dry-run: skip GitHub POST and state write")
        return 0

    token = dispatch_token()
    if not token:
        log("GITHUB_DISPATCH_TOKEN missing (also checked GH_TOKEN, GITHUB_TOKEN); skip dispatch")
        return 0

    try:
        status = (poster or post_dispatch)(token, payload)
    except Exception as exc:
        log(f"dispatch failed: {exc}")
        return 1
    if status not in (200, 204):
        log(f"dispatch unexpected HTTP {status}")
        return 1

    record_dispatch(state, date_str, video_id, str(decision.get("kind") or "live"), now, slot=slot)
    try:
        save_state(path, state)
    except Exception as exc:
        log(f"state write failed after successful dispatch: {exc}")
        return 1
    log(f"dispatched shorts-autopost.yml for {date_str} video_id={video_id} http={status}")
    return 0


def main(argv=None) -> int:
    try:
        return run(argv)
    except Exception as exc:
        log(f"unexpected error: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
