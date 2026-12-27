#!/usr/bin/env python3
"""Unit tests for Coach Zuri early-finish & multi-moment live watcher."""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REPO / "bot"))

import live_dispatch_trigger as ldt  # noqa: E402
import zuri_live_watcher as zw  # noqa: E402

NY = zw.NY_TZ

WATCH_IS_LIVE = """
<html><head><title>VECTOR GAMES LIVE 9:30 NY - YouTube</title>
<link rel="canonical" href="https://www.youtube.com/watch?v=liveToday01"></head>
<body>
<script>var ytInitialPlayerResponse = {"playabilityStatus":{"status":"OK"},
"videoDetails":{"videoId":"liveToday01","isLive":true,"isLiveContent":true,"isLiveDvrEnabled":true},
"microformat":{"playerMicroformatRenderer":{"liveBroadcastDetails":{"isLiveNow":true,
"startTimestamp":"2026-12-28T09:30:00-05:00"},
"publishDate":"2026-12-28T09:30:00-05:00"}}};</script>
"isLive":true "isLiveNow":true "isUpcoming":false
</body></html>
"""

WATCH_UPCOMING = """
<html><head><title>VECTOR GAMES LIVE - YouTube</title>
<link rel="canonical" href="https://www.youtube.com/watch?v=upcmToday01"></head>
<body>
<script>var ytInitialPlayerResponse = {"playabilityStatus":{"status":"LIVE_STREAM_OFFLINE",
"reason":"This live event will begin in a few moments."}};</script>
"isUpcoming":true "publishDate":"2026-12-28T09:30:00-05:00"
</body></html>
"""

WATCH_SHORT_GLITCH = """
<html><head><title>VECTOR GAMES LIVE - YouTube</title>
<link rel="canonical" href="https://www.youtube.com/watch?v=glitchVid01"></head>
<body>
<script>var ytInitialPlayerResponse = {"playabilityStatus":{"status":"OK"},
"videoDetails":{"videoId":"glitchVid01","lengthSeconds":"42","isLive":false,"isLiveContent":true},
"microformat":{"playerMicroformatRenderer":{"liveBroadcastDetails":{"isLiveNow":false,
"startTimestamp":"2026-12-28T09:30:00-05:00"},
"publishDate":"2026-12-28T09:30:00-05:00"}}};</script>
"isLive":false "isLiveNow":false "isUpcoming":false
</body></html>
"""

WATCH_FINISHED_TODAY = """
<html><head><title>VECTOR GAMES LIVE NY OPEN - YouTube</title>
<link rel="canonical" href="https://www.youtube.com/watch?v=finToday001"></head>
<body>
<script>var ytInitialPlayerResponse = {"playabilityStatus":{"status":"OK"},
"videoDetails":{"videoId":"finToday001","lengthSeconds":"2700","isLive":false,"isLiveContent":true},
"microformat":{"playerMicroformatRenderer":{"liveBroadcastDetails":{"isLiveNow":false,
"startTimestamp":"2026-12-28T09:30:00-05:00","endTimestamp":"2026-12-28T10:15:00-05:00"},
"publishDate":"2026-12-28T09:30:00-05:00"}}};</script>
"isLive":false "isLiveNow":false "isUpcoming":false
</body></html>
"""

WATCH_YESTERDAY = """
<html><head><title>VECTOR GAMES LIVE YESTERDAY - YouTube</title>
<link rel="canonical" href="https://www.youtube.com/watch?v=yestVod0001"></head>
<body>
<script>var ytInitialPlayerResponse = {"playabilityStatus":{"status":"OK"},
"videoDetails":{"videoId":"yestVod0001","lengthSeconds":"3600","isLive":false,"isLiveContent":true},
"microformat":{"playerMicroformatRenderer":{"liveBroadcastDetails":{"isLiveNow":false},
"publishDate":"2026-12-27T09:30:00-05:00"}}};</script>
"isLive":false "isLiveNow":false "isUpcoming":false
</body></html>
"""

STREAMS_TAB_HTML = """
<html><body>
{"videoId":"finToday001"} {"videoId":"yestVod0001"} {"videoId":"finToday001"}
</body></html>
"""


class FakeResp:
    def __init__(self, status=204):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _now(hour: int, minute: int, day: int = 28) -> dt.datetime:
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=NY)


def test_parse_watch_metadata_statuses():
    live = zw.parse_watch_metadata(WATCH_IS_LIVE, "liveToday01", now=_now(9, 45))
    assert live["live_status"] == "is_live"
    assert live["ny_date"] == "2026-12-28"
    assert live["is_dvr_enabled"] is True

    up = zw.parse_watch_metadata(WATCH_UPCOMING, "upcmToday01", now=_now(9, 20))
    assert up["live_status"] == "is_upcoming"

    glitch = zw.parse_watch_metadata(WATCH_SHORT_GLITCH, "glitchVid01", now=_now(9, 40))
    assert glitch["live_status"] == "was_live"
    assert glitch["duration_sec"] == 42

    fin = zw.parse_watch_metadata(WATCH_FINISHED_TODAY, "finToday001", now=_now(10, 20))
    assert fin["live_status"] == "was_live"
    assert fin["duration_sec"] == 2700
    assert fin["ny_date"] == "2026-12-28"


def test_live_still_running_waits_when_disabled_or_warming_up():
    stream = zw.parse_watch_metadata(WATCH_IS_LIVE, "liveToday01", now=_now(9, 35))
    state = zw.empty_daily_state("2026-12-28")

    # Warmup (<10 min elapsed since 9:30)
    d_warm = zw.decide_watch_action(_now(9, 35), streams=[stream], state=state)
    assert d_warm["action"] == "wait"
    assert "warmup" in d_warm["reason"]

    # Live-moment disabled -> always wait for was_live
    d_wait = zw.decide_watch_action(
        _now(10, 5), streams=[stream], state=state, enable_live_moment=False
    )
    assert d_wait["action"] == "wait"
    assert "waiting for finish" in d_wait["reason"]


def test_upcoming_and_yesterdays_vod_wait():
    state = zw.empty_daily_state("2026-12-28")

    up = zw.parse_watch_metadata(WATCH_UPCOMING, "upcmToday01", now=_now(9, 40))
    d_up = zw.decide_watch_action(_now(9, 40), streams=[up], state=state)
    assert d_up["action"] == "wait"
    assert "is_upcoming" in d_up["reason"]

    yest = zw.parse_watch_metadata(WATCH_YESTERDAY, "yestVod0001", now=_now(10, 0))
    d_yest = zw.decide_watch_action(_now(10, 0), streams=[yest], state=state)
    assert d_yest["action"] == "wait"
    assert "no Coach Zuri stream found" in d_yest["reason"]


def test_short_reconnect_glitch_under_5_min_waits():
    state = zw.empty_daily_state("2026-12-28")
    glitch = zw.parse_watch_metadata(WATCH_SHORT_GLITCH, "glitchVid01", now=_now(9, 40))
    d = zw.decide_watch_action(_now(9, 40), streams=[glitch], state=state)
    assert d["action"] == "wait"
    assert "glitch guard" in d["reason"]


def test_finished_vod_triggers_early_finish_once_then_skips():
    state = zw.empty_daily_state("2026-12-28")
    fin = zw.parse_watch_metadata(WATCH_FINISHED_TODAY, "finToday001", now=_now(10, 20))

    d1 = zw.decide_watch_action(_now(10, 20), streams=[fin], state=state, max_daily_clips=1)
    assert d1["action"] == "dispatch"
    assert d1["trigger_kind"] == "early_finish"
    assert d1["video_id"] == "finToday001"

    # Record dispatch -> second tick skips
    state["dispatches"].append(
        {"at_ny": _now(10, 20).isoformat(), "video_id": "finToday001", "trigger_kind": "early_finish"}
    )
    d2 = zw.decide_watch_action(_now(10, 40), streams=[fin], state=state, max_daily_clips=1)
    assert d2["action"] == "skip"
    assert "daily cap reached" in d2["reason"]


def test_live_moment_and_multi_moment_with_non_overlapping_dedup_and_daily_cap():
    state = zw.empty_daily_state("2026-12-28")
    live = zw.parse_watch_metadata(WATCH_IS_LIVE, "liveToday01", now=_now(9, 45))

    moments = {
        "liveToday01": [
            {"start_sec": 300.0, "end_sec": 345.0, "score": 7.5},   # below 10.0 threshold
            {"start_sec": 420.0, "end_sec": 465.0, "score": 13.2},  # Moment #1
            {"start_sec": 450.0, "end_sec": 495.0, "score": 12.8},  # Overlaps Moment #1 -> must be rejected!
            {"start_sec": 900.0, "end_sec": 945.0, "score": 11.4},  # Moment #2 (distinct!)
            {"start_sec": 1500.0, "end_sec": 1545.0, "score": 14.0}, # Moment #3 (distinct!)
        ]
    }

    # 1) First live special moment at 9:45 NY -> picks highest score 1500-1545 (14.0)
    d1 = zw.decide_watch_action(
        _now(9, 45), streams=[live], state=state, special_moments=moments, max_daily_clips=3
    )
    assert d1["action"] == "dispatch"
    assert d1["trigger_kind"] == "live_moment"
    assert d1["window"] == {"start_sec": 1500.0, "end_sec": 1545.0}
    state["dispatches"].append({"at_ny": _now(9, 45).isoformat(), "video_id": "liveToday01", "trigger_kind": "live_moment"})
    state["dispatched_windows"].append({"video_id": "liveToday01", **d1["window"]})

    # 2) 5 minutes later (9:50) -> blocked by 15m cooldown
    d_cool = zw.decide_watch_action(
        _now(9, 50), streams=[live], state=state, special_moments=moments, max_daily_clips=3, cooldown_minutes=15
    )
    assert d_cool["action"] == "wait"
    assert "cooldown active" in d_cool["reason"]

    # 3) 20 minutes later (10:05) -> picks Moment #1 (420-465, score 13.2)
    d2 = zw.decide_watch_action(
        _now(10, 5), streams=[live], state=state, special_moments=moments, max_daily_clips=3, cooldown_minutes=15
    )
    assert d2["action"] == "dispatch"
    assert d2["window"] == {"start_sec": 420.0, "end_sec": 465.0}
    state["dispatches"].append({"at_ny": _now(10, 5).isoformat(), "video_id": "liveToday01", "trigger_kind": "live_moment"})
    state["dispatched_windows"].append({"video_id": "liveToday01", **d2["window"]})

    # 4) 20 minutes later (10:25) -> overlapping 450-495 (12.8) MUST be skipped; picks 900-945 (11.4)!
    d3 = zw.decide_watch_action(
        _now(10, 25), streams=[live], state=state, special_moments=moments, max_daily_clips=3, cooldown_minutes=15
    )
    assert d3["action"] == "dispatch"
    assert d3["window"] == {"start_sec": 900.0, "end_sec": 945.0}
    state["dispatches"].append({"at_ny": _now(10, 25).isoformat(), "video_id": "liveToday01", "trigger_kind": "live_moment"})
    state["dispatched_windows"].append({"video_id": "liveToday01", **d3["window"]})

    # 5) 20 minutes later (10:45) -> daily cap (3/3) reached!
    d4 = zw.decide_watch_action(
        _now(10, 45), streams=[live], state=state, special_moments=moments, max_daily_clips=3, cooldown_minutes=15
    )
    assert d4["action"] == "skip"
    assert "daily cap reached" in d4["reason"]


def test_active_gha_run_blocks_dispatch():
    state = zw.empty_daily_state("2026-12-28")
    fin = zw.parse_watch_metadata(WATCH_FINISHED_TODAY, "finToday001", now=_now(10, 20))
    d = zw.decide_watch_action(_now(10, 20), streams=[fin], state=state, active_gha_run=True)
    assert d["action"] == "wait"
    assert "in_progress" in d["reason"]


def test_rss_503_falls_back_to_streams_tab_and_end_to_end_dry_run_and_real_run(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_DISPATCH_TOKEN", "test-token-123")

    def fake_getter(url: str) -> str:
        if "feeds/videos.xml" in url:
            raise RuntimeError("HTTP Error 503: Service Unavailable")
        if "/streams" in url:
            return STREAMS_TAB_HTML
        if "/live" in url:
            return "<html><body>no live</body></html>"
        if "finToday001" in url:
            return WATCH_FINISHED_TODAY
        if "yestVod0001" in url:
            return WATCH_YESTERDAY
        raise AssertionError(f"unexpected url: {url}")

    def fake_gha_getter(_url: str) -> str:
        return json.dumps({"workflow_runs": [{"status": "completed"}]})

    posted: list[dict] = []

    def fake_poster(_token: str, payload: dict) -> int:
        posted.append(payload)
        return 204

    state_dir = tmp_path / "state"
    legacy_path = state_dir / "dispatch_state.json"

    # Dry-run: must NOT post or write state
    rc_dry = zw.run(
        [
            "--dry-run",
            "--now", "2026-12-28T10:20:00-05:00",
            "--state-dir", str(state_dir),
            "--legacy-state-path", str(legacy_path),
        ],
        getter=fake_getter,
        gha_getter=fake_gha_getter,
        poster=fake_poster,
    )
    assert rc_dry == 0
    assert posted == []
    assert not (state_dir / "viral_dispatch_2026-12-28.json").exists()

    # Real run: dispatches once, writes viral_dispatch_2026-12-28.json, and syncs dispatch_state.json
    rc_real = zw.run(
        [
            "--now", "2026-12-28T10:20:00-05:00",
            "--state-dir", str(state_dir),
            "--legacy-state-path", str(legacy_path),
        ],
        getter=fake_getter,
        gha_getter=fake_gha_getter,
        poster=fake_poster,
    )
    assert rc_real == 0
    assert len(posted) == 1
    assert posted[0]["inputs"]["clip_trigger"] == "early_finish"
    assert posted[0]["inputs"]["video_url"] == "https://www.youtube.com/watch?v=finToday001"

    saved = json.loads((state_dir / "viral_dispatch_2026-12-28.json").read_text(encoding="utf-8"))
    assert len(saved["dispatches"]) == 1
    assert saved["dispatches"][0]["video_id"] == "finToday001"

    # Shared lock check: live_dispatch_trigger.py fallback at 12:00 AST must skip cleanly!
    fallback_posts: list[dict] = []
    rc_fb = ldt.run(
        [
            "--now", "2026-12-28T12:00:00-04:00",
            "--state-path", str(legacy_path),
            "--slot", "midday_recap",
        ],
        getter=fake_getter,
        poster=lambda _t, p: fallback_posts.append(p) or 204,
    )
    assert rc_fb == 0
    assert fallback_posts == []


def test_systemd_units_and_workflow_inputs_present():
    timer = (REPO / "deploy" / "vultr" / "mercado930-zuri-watcher.timer").read_text(encoding="utf-8")
    service = (REPO / "deploy" / "vultr" / "mercado930-zuri-watcher.service").read_text(encoding="utf-8")
    wf = (REPO / ".github" / "workflows" / "shorts-autopost.yml").read_text(encoding="utf-8")

    assert "America/New_York" in timer
    assert "zuri_live_watcher.py" in service
    assert "clip_trigger:" in wf
    assert "clip_window:" in wf


def test_parse_watch_metadata_login_required_relative_time_and_streams_duration():
    """On VPS datacenter IPs, YouTube returns LOGIN_REQUIRED without startTimestamp/lengthSeconds,
    using relative text like 'Streamed live 15 minutes ago' or 'Started streaming 25 minutes ago'."""
    now = dt.datetime(2026, 12, 28, 10, 20, tzinfo=zw.NY_TZ)

    html_finished = (
        'var ytInitialPlayerResponse = {"playabilityStatus":{"status":"LOGIN_REQUIRED"}};'
        '{"publishDate":{"simpleText":"Streamed live 15 minutes ago"}}'
    )
    meta_fin = zw.parse_watch_metadata(
        html_finished,
        "finRel00001",
        fallback_duration_sec=5377,
        now=now,
    )
    assert meta_fin["live_status"] == "was_live"
    assert meta_fin["ny_date"] == "2026-12-28"
    assert meta_fin["duration_sec"] == 5377

    html_live = (
        'var ytInitialPlayerResponse = {"playabilityStatus":{"status":"LOGIN_REQUIRED"}};'
        '{"dateText":{"simpleText":"Started streaming 25 minutes ago"}}'
    )
    meta_live = zw.parse_watch_metadata(html_live, "livRel00001", now=now)
    assert meta_live["live_status"] == "is_live"
    assert meta_live["ny_date"] == "2026-12-28"
    assert meta_live["start_timestamp"] != ""

    streams_html = (
        '{"url":"https://i.ytimg.com/vi/Or3PKqruydQ/hq720.jpg"}'
        '{"thumbnailBadgeViewModel":{"text":"1:29:37","badgeStyle":"DEFAULT"}}'
    )
    durs = zw.extract_streams_durations(streams_html, ["Or3PKqruydQ"])
    assert durs["Or3PKqruydQ"] == 5377


def test_live_moment_probes_reserve_final_slot_for_early_finish():
    """Empty live_moment probes while is_live must never starve early_finish when the stream ends."""
    now = dt.datetime(2026, 12, 28, 10, 50, tzinfo=zw.NY_TZ)
    state = zw.empty_daily_state("2026-12-28")
    state["dispatches"] = [
        {"at_ny": "2026-12-28T09:50:00-05:00", "video_id": "liveVid0001", "trigger_kind": "live_moment"},
        {"at_ny": "2026-12-28T10:15:00-05:00", "video_id": "liveVid0001", "trigger_kind": "live_moment"},
    ]
    live_stream = [{
        "video_id": "liveVid0001",
        "title": "Coach Zuri Live",
        "live_status": "is_live",
        "duration_sec": None,
        "ny_date": "2026-12-28",
        "start_timestamp": "2026-12-28T09:30:00-05:00",
    }]
    # With max_daily_clips=3 and 2 live_moment probes already used, 3rd slot is reserved for early_finish
    d_live = zw.decide_watch_action(now, streams=live_stream, state=state, max_daily_clips=3, cooldown_minutes=15)
    assert d_live["action"] == "wait"
    assert "reserved" in d_live["reason"]

    # Once the stream finishes (was_live), early_finish uses the reserved 3rd slot!
    finished_stream = [{**live_stream[0], "live_status": "was_live", "duration_sec": 3600}]
    d_fin = zw.decide_watch_action(now, streams=finished_stream, state=state, max_daily_clips=3, cooldown_minutes=15)
    assert d_fin["action"] == "dispatch"
    assert d_fin["trigger_kind"] == "early_finish"


def test_parse_preferred_window_and_service_memory_headroom():
    import v9_renderer

    assert v9_renderer.parse_preferred_window("420.0-465.0") == (420.0, 465.0)
    assert v9_renderer.parse_preferred_window("") is None
    assert v9_renderer.parse_preferred_window("bad") is None
    assert v9_renderer.parse_preferred_window("500-400") is None

    service = (REPO / "deploy" / "vultr" / "mercado930-zuri-watcher.service").read_text(encoding="utf-8")
    assert "MemoryHigh=96M" in service
    assert "MemoryMax=128M" in service
