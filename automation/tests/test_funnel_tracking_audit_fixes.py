"""Tests for funnel tracking, bot/crawler classification, Telegram SQLite events, and weekly metrics."""
from __future__ import annotations

import errno
import json
import sqlite3
import sys
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
for _p in (str(REPO / "bot"), str(REPO / "automation")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import click_tracker as ct  # noqa: E402
import weekly_digest as wd  # noqa: E402
import weekly_metrics as wm  # noqa: E402
import welcome_funnel as wf  # noqa: E402


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def test_all_required_slugs_redirect_302_to_expected_destinations(tmp_path):
    db = tmp_path / "clicks.db"
    server = ct.make_server(host="127.0.0.1", port=0, db_file=db)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    opener = urllib.request.build_opener(_NoRedirect)
    expected = {
        "cm": "https://dashboard.crucialmarkets.com/r/401491",
        "vg": "https://whop.com/biz_96CtR6dCCIlqad?a=andreshiguera",
        "vglive": "https://whop.com/vglive/?a=andreshiguera",
        "tv": "https://www.tradingview.com/?share_your_love=andreshiguera7777",
        "tg": "https://t.me/mercado930",
        "calc_es": "https://andygold777.github.io/mercado930/es/calculadora/",
        "calc_en": "https://andygold777.github.io/mercado930/calculator/",
    }
    try:
        for slug, dest in expected.items():
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/go/{slug}?utm_source=audit&utm_medium=test",
                headers={"User-Agent": "curl/8.5.0"},
            )
            with pytest.raises(urllib.error.HTTPError) as exc:
                opener.open(req, timeout=5)
            assert exc.value.code == 302
            assert exc.value.headers.get("Location") == dest
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/stats", timeout=5) as resp:
            stats = json.loads(resp.read().decode("utf-8"))
        assert stats["total"] == len(expected)
        assert stats["bot_total"] == len(expected)
        assert stats["human_total"] == 0
    finally:
        server.shutdown()
        server.server_close()


def test_legacy_db_migration_and_human_vs_bot_burst_detection(tmp_path):
    db = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db))
    conn.execute(
        """
        CREATE TABLE clicks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            slug TEXT NOT NULL,
            src TEXT NOT NULL DEFAULT '',
            hook_id TEXT NOT NULL DEFAULT '',
            video_id TEXT NOT NULL DEFAULT '',
            utm_source TEXT NOT NULL DEFAULT '',
            utm_medium TEXT NOT NULL DEFAULT '',
            utm_campaign TEXT NOT NULL DEFAULT '',
            utm_content TEXT NOT NULL DEFAULT ''
        )
        """
    )
    # 2 historical burst rows within 2 seconds across 2 slugs (crawler pattern)
    conn.execute(
        "INSERT INTO clicks (ts, slug, src, utm_source, utm_medium, utm_content) VALUES (?, ?, ?, ?, ?, ?)",
        ("2026-12-30T15:13:35+00:00", "vg", "first_comment", "youtube_shorts", "first_comment", "clipA"),
    )
    conn.execute(
        "INSERT INTO clicks (ts, slug, src, utm_source, utm_medium, utm_content) VALUES (?, ?, ?, ?, ?, ?)",
        ("2026-12-30T15:13:36+00:00", "cm", "first_comment", "youtube_shorts", "first_comment", "clipA"),
    )
    # 1 isolated human click
    conn.execute(
        "INSERT INTO clicks (ts, slug, src, utm_source, utm_medium, utm_content) VALUES (?, ?, ?, ?, ?, ?)",
        ("2026-12-30T15:26:59+00:00", "cm", "site", "site", "home_es", "hero"),
    )
    conn.commit()
    conn.close()

    # Trigger migration via record_click
    human_rec = ct.record_click(
        "vglive",
        src="site",
        utm_source="site",
        utm_medium="home_en",
        user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)",
        ip_hash=ct.hash_ip("203.0.113.10"),
        db_path=db,
    )
    assert human_rec["is_bot"] is False
    assert len(human_rec["ip_hash"]) == 16

    bot_rec = ct.record_click(
        "tv",
        src="social",
        user_agent="Googlebot/2.1 (+http://www.google.com/bot.html)",
        ip_hash=ct.hash_ip("66.249.66.1"),
        db_path=db,
    )
    assert bot_rec["is_bot"] is True
    assert bot_rec["bot_reason"] == "ua_bot"

    summary = ct.stats_summary(db)
    assert summary["total"] == 5
    assert summary["human_total"] == 2
    assert summary["bot_total"] == 3
    assert summary["human_by_slug"] == {"cm": 1, "vglive": 1}
    assert summary["bot_reasons"]["burst_5s"] == 2
    assert summary["bot_reasons"]["ua_bot"] == 1


def test_welcome_funnel_sqlite_events_and_errno104_backoff(tmp_path, monkeypatch):
    events_db = tmp_path / "telegram_events.sqlite"
    monkeypatch.setenv("TG_EVENTS_DB_PATH", str(events_db))
    monkeypatch.delenv("TG_FUNNEL_EVENTS_PATH", raising=False)

    secret_msg = "/lotaje 5000 20 SPX"
    wf.route_update({"message": {"chat": {"id": 999111}, "from": {"id": 777222}, "text": "/start"}})
    wf.route_update({"message": {"chat": {"id": 999111}, "from": {"id": 777222}, "text": "RIESGO"}})
    wf.route_update({"message": {"chat": {"id": 999111}, "from": {"id": 777222}, "text": secret_msg}})

    summary = wf.summarize_bot_events(db_path=events_db, days=7)
    assert summary["available"] is True
    assert summary["total"] == 3
    assert summary["unique_users"] == 1
    assert summary["by_keyword"] == {"LOTAJE": 1, "RIESGO": 1, "START": 1}

    # Verify no raw user id or raw message text is stored anywhere in SQLite
    raw_bytes = events_db.read_bytes()
    assert b"777222" not in raw_bytes
    assert b"999111" not in raw_bytes
    assert b"5000 20 SPX" not in raw_bytes

    # Errno 104 detection & exponential backoff
    err104 = urllib.error.URLError(ConnectionResetError(errno.ECONNRESET, "Connection reset by peer"))
    assert wf._is_connection_reset(err104) is True
    assert wf.poll_backoff_seconds(1, reset_error=True) == 2.0
    assert wf.poll_backoff_seconds(2, reset_error=True) == 4.0
    assert wf.poll_backoff_seconds(5, reset_error=True) == 32.0
    assert wf.poll_backoff_seconds(10, reset_error=True) == 32.0


def test_weekly_digest_and_metrics_integrate_human_clicks_and_bot_events(tmp_path, monkeypatch):
    clicks_db = tmp_path / "clicks.db"
    events_db = tmp_path / "telegram_events.sqlite"
    monkeypatch.setenv("TG_EVENTS_DB_PATH", str(events_db))
    monkeypatch.delenv("TG_FUNNEL_EVENTS_PATH", raising=False)

    ct.record_click("cm", src="site", user_agent="Mozilla/5.0", ip_hash="aaaa1111bbbb2222", db_path=clicks_db)
    ct.record_click("vg", src="first_comment", user_agent="curl/8.5.0", ip_hash="cccc3333dddd4444", db_path=clicks_db)
    wf._record_funnel_event("RIESGO", 12345, source="keyword", event_type="keyword", db_path=events_db)

    now = datetime.now(timezone.utc)
    metrics = wm.run_weekly_metrics(
        days=7,
        db_path=clicks_db,
        tg_db_path=events_db,
        dry_run=True,
        now=now,
        fetch_rss=False,
    )
    assert metrics["clicks"]["human_total"] == 1
    assert metrics["clicks"]["bot_total"] == 1
    assert metrics["telegram"]["available"] is True
    assert metrics["telegram"]["total"] == 1
    assert "1 clics humanos, 1 bots/rastreadores" in metrics["report_md"]

    digest = wd.run_digest(db_path=clicks_db, days=7, dry_run=True, now=now)
    assert "humanos: 1, bots: 1" in digest["text"]
    assert "Bot Telegram: 1 eventos" in digest["text"]
