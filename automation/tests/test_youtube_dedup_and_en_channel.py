import datetime as dt
import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import shorts_engine as se


def test_rss_dedup_detects_same_day_ast_post():
    rss = """<?xml version="1.0" encoding="UTF-8"?>
    <feed>
      <entry>
        <yt:videoId>Hc2tLWA_-Gg</yt:videoId>
        <published>2026-12-30T15:13:48+00:00</published>
      </entry>
    </feed>"""
    now_same_day = dt.datetime(2026, 12, 30, 14, 0, tzinfo=se.AST_TZ)
    now_next_day = dt.datetime(2026, 12, 31, 10, 0, tzinfo=se.AST_TZ)
    assert se.youtube_channel_posted_today(se.YOUTUBE_CHANNEL_ES, now_same_day, fetch_fn=lambda _u: rss) is True
    assert se.youtube_channel_posted_today(se.YOUTUBE_CHANNEL_ES, now_next_day, fetch_fn=lambda _u: rss) is False


def test_posted_short_today_unifies_midday_recap_and_base_key(tmp_path):
    ledger = tmp_path / "v9_history.json"
    now = dt.datetime(2026, 12, 30, 13, 0, tzinfo=se.AST_TZ)
    assert se.posted_short_today("es", now, ledger_path=ledger, check_rss=False) is False
    se.record_posted_short("es", now, ledger_path=ledger, slot="midday_recap")
    assert se.posted_short_today("es", now, ledger_path=ledger, slot="", check_rss=False) is True
    assert se.posted_short_today("es", now, ledger_path=ledger, slot="midday_recap", check_rss=False) is True
    # EN is independent of ES
    assert se.posted_short_today("en", now, ledger_path=ledger, check_rss=False) is False
    se.record_posted_short("en", now, ledger_path=ledger)
    assert se.posted_short_today("en", now, ledger_path=ledger, check_rss=False) is True


def test_en_token_isolation_never_uses_es_token_by_default(monkeypatch):
    monkeypatch.setenv("YT_CLIENT_ID", "cid")
    monkeypatch.setenv("YT_CLIENT_SECRET", "csec")
    monkeypatch.setenv("YT_REFRESH_TOKEN", "es_tok")
    monkeypatch.delenv("YT_EN_REFRESH_TOKEN", raising=False)
    monkeypatch.delenv("YT_EN_USES_PRIMARY_TOKEN", raising=False)

    assert se.yt_secrets_present("es") is True
    assert se.yt_secrets_present("en") is False

    monkeypatch.setenv("YT_EN_REFRESH_TOKEN", "en_tok")
    assert se.yt_secrets_present("en") is True
