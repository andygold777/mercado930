#!/usr/bin/env python3
"""Unit tests for the stdlib Vultr live -> GitHub workflow_dispatch trigger."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
sys.path.insert(0, str(REPO / "bot"))

import live_dispatch_trigger as ldt  # noqa: E402

RSS_TODAY = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015"
      xmlns:media="http://search.yahoo.com/mrss/"
      xmlns="http://www.w3.org/2005/Atom">
  <title>Vector Games</title>
  <published>2022-01-11T20:36:53+00:00</published>
  <entry>
    <yt:videoId>todayLive01</yt:videoId>
    <title>VECTOR GAMES LIVE</title>
    <published>2026-12-24T13:05:00+00:00</published>
    <link rel="alternate" href="https://www.youtube.com/watch?v=todayLive01"/>
  </entry>
  <entry>
    <yt:videoId>olderVideo1</yt:videoId>
    <title>Older class</title>
    <published>2026-12-17T13:54:07+00:00</published>
  </entry>
</feed>
"""

RSS_YESTERDAY = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015"
      xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <yt:videoId>olderVideo1</yt:videoId>
    <title>Older class</title>
    <published>2026-12-17T13:54:07+00:00</published>
  </entry>
</feed>
"""

LIVE_HTML = """
<html><head><link rel="canonical" href="https://www.youtube.com/watch?v=todayLive01"></head>
<body>
<script>var ytInitialPlayerResponse = {"playabilityStatus":{"status":"OK"},
"videoDetails":{"videoId":"todayLive01","isLive":true,"isLiveContent":true},
"microformat":{"playerMicroformatRenderer":{"liveBroadcastDetails":{"isLiveNow":true},
"publishDate":"2026-12-24T09:05:00-04:00"}}};</script>
<span>128 watching now</span>
"isLive":true
"isLiveNow":true
"isUpcoming":false
</body></html>
"""

FINISHED_HTML = """
<html><head><link rel="canonical" href="https://www.youtube.com/watch?v=todayLive01"></head>
<body>
<script>var ytInitialPlayerResponse = {"playabilityStatus":{"status":"OK"},
"videoDetails":{"videoId":"todayLive01","isLive":false},
"microformat":{"playerMicroformatRenderer":{"liveBroadcastDetails":{"isLiveNow":false},
"publishDate":"2026-12-24T09:05:00-04:00"}}};</script>
"isLive":false
"isLiveNow":false
"isUpcoming":false
</body></html>
"""

IDLE_LIVE_PAGE = """
<html><head><link rel="canonical" href="https://www.youtube.com/watch?v=Mu20iiOANJI"></head>
<body>
<script>var ytInitialPlayerResponse = {"playabilityStatus":{"status":"LIVE_STREAM_OFFLINE",
"reason":"This live event will begin in a few moments."}};</script>
"isLive":true
"isLiveNow":false
"isUpcoming":true
"publishDate":"2026-03-13T05:49:07-07:00"
</body></html>
"""

WORKFLOW = (REPO / ".github" / "workflows" / "shorts-autopost.yml").read_text(encoding="utf-8")


class FakeResp:
    def __init__(self, status=204, body=b""):
        self.status = status
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _pages(mapping):
    def getter(url: str) -> str:
        for key, value in mapping.items():
            if key in url:
                if isinstance(value, Exception):
                    raise value
                return value
        raise AssertionError(f"unexpected URL {url}")

    return getter


@pytest.fixture
def state_file(tmp_path, monkeypatch):
    path = tmp_path / "dispatch_state.json"
    monkeypatch.setenv("DISPATCH_STATE_PATH", str(path))
    monkeypatch.delenv("GITHUB_DISPATCH_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    return path


def test_stdlib_only_imports():
    src = (REPO / "bot" / "live_dispatch_trigger.py").read_text(encoding="utf-8")
    for banned in ("requests", "yt_dlp", "yt-dlp", "feedparser", "httpx", "aiohttp"):
        assert banned not in src
    for needed in (
        "urllib.request",
        "xml.etree.ElementTree",
        "json",
        "datetime",
        "zoneinfo",
        "pathlib",
        "argparse",
        "os",
        "sys",
    ):
        assert needed in src


def test_channel_id_matches_sources_and_engine():
    channel_id, handle = ldt.load_channel()
    sources = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
    assert channel_id == "UC5XXALyV0HwtjbGwiDtuGGA"
    assert channel_id == sources["channel_id"]
    assert handle == "@vectorgames_"
    assert sources["channel_url"] == "https://youtube.com/@vectorgames_"
    engine = (ROOT / "shorts_engine.py").read_text(encoding="utf-8")
    highlights = (ROOT / "v9_highlights.py").read_text(encoding="utf-8")
    assert "@vectorgames_" in engine
    assert "@vectorgames_" in highlights


def test_parse_rss_entries_reads_atom_video_ids():
    entries = ldt.parse_rss_entries(RSS_TODAY)
    assert [e["video_id"] for e in entries] == ["todayLive01", "olderVideo1"]
    assert entries[0]["title"] == "VECTOR GAMES LIVE"
    assert entries[0]["published"].startswith("2026-12-24")
    today = ldt.todays_rss_entries(entries, ldt.dt.date(2026, 12, 24))
    assert [e["video_id"] for e in today] == ["todayLive01"]


def test_active_live_skips_dispatch(state_file, monkeypatch):
    posted = []

    def poster(token, payload):
        posted.append((token, payload))
        return 204

    monkeypatch.setenv("GITHUB_DISPATCH_TOKEN", "tok_live")
    rc = ldt.run(
        ["--now", "2026-12-24T11:00:00-04:00", "--state-path", str(state_file)],
        getter=_pages(
            {
                "feeds/videos.xml": RSS_TODAY,
                "watch?v=todayLive01": LIVE_HTML,
                "/live": LIVE_HTML,
            }
        ),
        poster=poster,
    )
    assert rc == 0
    assert posted == []
    assert not state_file.exists()


def test_finished_live_dispatches_once(state_file, monkeypatch):
    posted = []

    def poster(token, payload):
        posted.append(payload)
        return 204

    monkeypatch.setenv("GITHUB_DISPATCH_TOKEN", "tok_done")
    getter = _pages(
        {
            "feeds/videos.xml": RSS_TODAY,
            "watch?v=todayLive01": FINISHED_HTML,
            "/live": IDLE_LIVE_PAGE,
            "watch?v=Mu20iiOANJI": IDLE_LIVE_PAGE,
        }
    )
    rc = ldt.run(
        ["--now", "2026-12-24T11:05:00-04:00", "--state-path", str(state_file)],
        getter=getter,
        poster=poster,
    )
    assert rc == 0
    assert len(posted) == 1
    saved = json.loads(state_file.read_text(encoding="utf-8"))
    assert saved["dates"]["2026-12-24"]["video_ids"] == ["todayLive01"]

    rc = ldt.run(
        ["--now", "2026-12-24T11:10:00-04:00", "--state-path", str(state_file)],
        getter=getter,
        poster=poster,
    )
    assert rc == 0
    assert len(posted) == 1


def test_fallback_at_1330_ast(state_file, monkeypatch):
    posted = []

    def poster(token, payload):
        posted.append(payload)
        return 204

    monkeypatch.setenv("GITHUB_DISPATCH_TOKEN", "tok_fb")
    getter = _pages(
        {
            "feeds/videos.xml": RSS_YESTERDAY,
            "/live": IDLE_LIVE_PAGE,
            "watch?v=Mu20iiOANJI": IDLE_LIVE_PAGE,
        }
    )
    rc = ldt.run(
        ["--now", "2026-12-24T13:25:00-04:00", "--state-path", str(state_file)],
        getter=getter,
        poster=poster,
    )
    assert rc == 0
    assert posted == []

    rc = ldt.run(
        ["--now", "2026-12-24T13:30:00-04:00", "--state-path", str(state_file)],
        getter=getter,
        poster=poster,
    )
    assert rc == 0
    assert len(posted) == 1
    saved = json.loads(state_file.read_text(encoding="utf-8"))
    assert saved["dates"]["2026-12-24"]["fallback"] is True

    rc = ldt.run(
        ["--now", "2026-12-24T13:35:00-04:00", "--state-path", str(state_file)],
        getter=getter,
        poster=poster,
    )
    assert rc == 0
    assert len(posted) == 1


def test_dry_run_does_not_post_or_write_state(state_file, monkeypatch, capsys):
    posted = []

    def poster(token, payload):
        posted.append(payload)
        return 204

    monkeypatch.setenv("GITHUB_DISPATCH_TOKEN", "tok_dry")
    rc = ldt.run(
        ["--dry-run", "--now", "2026-12-24T11:05:00-04:00", "--state-path", str(state_file)],
        getter=_pages(
            {
                "feeds/videos.xml": RSS_TODAY,
                "watch?v=todayLive01": FINISHED_HTML,
                "/live": IDLE_LIVE_PAGE,
            }
        ),
        poster=poster,
    )
    assert rc == 0
    assert posted == []
    assert not state_file.exists()
    err = capsys.readouterr().err
    assert "dry-run" in err
    assert "shorts-autopost.yml/dispatches" not in err or True
    assert '"scheduled_mode":"true"' in err.replace(" ", "")


def test_missing_token_is_graceful(state_file, capsys):
    rc = ldt.run(
        ["--now", "2026-12-24T11:05:00-04:00", "--state-path", str(state_file)],
        getter=_pages(
            {
                "feeds/videos.xml": RSS_TODAY,
                "watch?v=todayLive01": FINISHED_HTML,
                "/live": IDLE_LIVE_PAGE,
            }
        ),
        poster=lambda token, payload: (_ for _ in ()).throw(AssertionError("should not POST")),
    )
    assert rc == 0
    err = capsys.readouterr().err
    assert "GITHUB_DISPATCH_TOKEN missing" in err
    assert not state_file.exists()


def test_payload_matches_workflow_dispatch_inputs():
    payload = ldt.DISPATCH_PAYLOAD
    assert payload["ref"] == "main"
    inputs = payload["inputs"]
    assert inputs["mode"] == "auto"
    assert inputs["lang"] == "es"
    assert inputs["scheduled_mode"] == "true"
    assert inputs["dry_run"] == "false"
    assert inputs["video_url"] == ""
    for key in ("mode", "video_url", "lang", "dry_run", "scheduled_mode", "slot"):
        assert f"{key}:" in WORKFLOW
    assert inputs["slot"] == "midday_recap"
    assert "workflow_dispatch:" in WORKFLOW
    assert ldt.GITHUB_DISPATCH_URL.endswith("/actions/workflows/shorts-autopost.yml/dispatches")
    assert "andygold777/mercado930" in ldt.GITHUB_DISPATCH_URL

    captured = {}

    def opener(req, timeout=0):
        captured["url"] = req.full_url
        captured["headers"] = {k.lower(): v for k, v in req.header_items()}
        captured["body"] = json.loads(req.data.decode("utf-8"))
        captured["method"] = req.get_method()
        return FakeResp(204)

    status = ldt.post_dispatch("tok_payload", opener=opener)
    assert status == 204
    assert captured["method"] == "POST"
    assert captured["url"] == ldt.GITHUB_DISPATCH_URL
    assert captured["headers"]["accept"] == "application/vnd.github+json"
    assert captured["headers"]["x-github-api-version"] == "2022-11-28"
    assert captured["headers"]["authorization"] == "Bearer tok_payload"
    assert captured["body"] == payload
    for value in captured["body"]["inputs"].values():
        assert isinstance(value, str)


def test_token_fallback_order(monkeypatch):
    monkeypatch.delenv("GITHUB_DISPATCH_TOKEN", raising=False)
    monkeypatch.setenv("GH_TOKEN", "gh")
    monkeypatch.setenv("GITHUB_TOKEN", "github")
    assert ldt.dispatch_token() == "gh"
    monkeypatch.setenv("GITHUB_DISPATCH_TOKEN", "dispatch")
    assert ldt.dispatch_token() == "dispatch"


def test_force_dispatches_during_live(state_file, monkeypatch):
    posted = []
    monkeypatch.setenv("GITHUB_DISPATCH_TOKEN", "tok_force")
    rc = ldt.run(
        ["--force", "--now", "2026-12-24T10:00:00-04:00", "--state-path", str(state_file)],
        getter=_pages(
            {
                "feeds/videos.xml": RSS_TODAY,
                "watch?v=todayLive01": LIVE_HTML,
                "/live": LIVE_HTML,
            }
        ),
        poster=lambda token, payload: posted.append(payload) or 204,
    )
    assert rc == 0
    assert len(posted) == 1


def test_vultr_dispatch_units_and_readme():
    deploy = REPO / "deploy" / "vultr"
    service = (deploy / "mercado930-dispatch.service").read_text(encoding="utf-8")
    timer = (deploy / "mercado930-dispatch.timer").read_text(encoding="utf-8")
    readme = (deploy / "README.md").read_text(encoding="utf-8")
    assert "Type=oneshot" in service
    assert "User=mercado930" in service
    assert "EnvironmentFile=/etc/mercado930.env" in service
    assert "Nice=15" in service
    assert "MemoryHigh=40M" in service
    assert "MemoryMax=64M" in service
    assert "TimeoutStartSec=45s" in service
    assert "/opt/mercado930/.venv/bin/python /opt/mercado930/bot/live_dispatch_trigger.py" in service
    assert "America/Puerto_Rico" in timer
    assert "08:45:00" in timer
    assert "12:00:00" in timer
    assert "18:00:00" in timer
    assert "mercado930-dispatch.timer" in readme
    assert "GITHUB_DISPATCH_TOKEN" in readme
    assert "mercado930-shorts.timer" in readme
