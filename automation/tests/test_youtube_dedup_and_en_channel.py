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


def test_evening_zuri_and_morning_open_cannot_bypass_one_per_day_guard(tmp_path):
    ledger = tmp_path / "v9_history.json"
    marker_dir = tmp_path / "published_days"
    now_morning = dt.datetime(2026, 12, 31, 8, 45, tzinfo=se.AST_TZ)
    now_evening = dt.datetime(2026, 12, 31, 18, 0, tzinfo=se.AST_TZ)

    # Morning slot posts -> evening_zuri and midday_recap MUST be blocked via ledger
    se.record_posted_short("es", now_morning, ledger_path=ledger, slot="morning_open")
    assert se.posted_short_today("es", now_evening, ledger_path=ledger, slot="evening_zuri", check_rss=False, check_api=False, check_marker=False) is True
    assert se.posted_short_today("es", now_evening, ledger_path=ledger, slot="midday_recap", check_rss=False, check_api=False, check_marker=False) is True

    # Cold ledger (cache evicted) -> committed per-day marker MUST still block evening_zuri
    cold_ledger = tmp_path / "cold_history.json"
    se.record_published_day(
        "es",
        now_morning,
        video_id="vZB7H9k9LDo",
        title="SPX Solo vs Señales Emparejadas a las 9:30",
        episode_number=5,
        topic="spx_pairing",
        slot="morning_open",
        marker_dir=marker_dir,
    )
    assert se.posted_short_today(
        "es",
        now_evening,
        ledger_path=cold_ledger,
        slot="evening_zuri",
        check_rss=False,
        check_api=False,
        check_marker=True,
        marker_dir=marker_dir,
    ) is True

    # Cold ledger & empty marker -> RSS check MUST still run for evening_zuri (no slot bypass!)
    rss = """<?xml version="1.0" encoding="UTF-8"?>
    <feed>
      <entry>
        <yt:videoId>vZB7H9k9LDo</yt:videoId>
        <published>2026-12-31T12:48:14+00:00</published>
      </entry>
    </feed>"""
    assert se.posted_short_today(
        "es",
        now_evening,
        ledger_path=cold_ledger,
        slot="evening_zuri",
        check_rss=True,
        check_api=False,
        check_marker=False,
        rss_fetch_fn=lambda _u: rss,
    ) is True


def test_youtube_api_posted_today_detects_same_day_ast_upload(monkeypatch):
    import io
    import json

    monkeypatch.setenv("YT_CLIENT_ID", "cid")
    monkeypatch.setenv("YT_CLIENT_SECRET", "csec")
    monkeypatch.setenv("YT_REFRESH_TOKEN", "es_tok")
    monkeypatch.setattr(se, "refresh_youtube_token", lambda lang="es": "access_tok")

    class _Resp(io.BytesIO):
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    def fake_opener(req, timeout=20):
        url = req.full_url
        if "/channels?" in url:
            return _Resp(json.dumps({"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UCMMR_UPLOADS"}}}]}).encode())
        if "/playlistItems?" in url:
            return _Resp(json.dumps({"items": [{"contentDetails": {"videoPublishedAt": "2027-01-01T12:47:48Z"}}]}).encode())
        raise AssertionError(f"Unexpected URL: {url}")

    now_same = dt.datetime(2027, 1, 1, 18, 0, tzinfo=se.AST_TZ)
    now_next = dt.datetime(2027, 1, 2, 8, 45, tzinfo=se.AST_TZ)
    assert se.youtube_api_posted_today("es", now_same, opener=fake_opener) is True
    assert se.youtube_api_posted_today("es", now_next, opener=fake_opener) is False


def test_title_and_episode_rotation_avoids_14_day_repeats(tmp_path):
    marker_dir = tmp_path / "published_days"
    day0 = dt.datetime(2027, 1, 1, 8, 45, tzinfo=se.AST_TZ)
    seen_titles: set[str] = set()
    seen_campaigns: set[str] = set()

    for offset in range(14):
        now = day0 + dt.timedelta(days=offset)
        ep = se.next_episode_number_for_lang("es", marker_dir=marker_dir)
        topic = se.select_rotating_topic("es", now, marker_dir=marker_dir)
        recent = se.recent_published_titles("es", now, days=14, marker_dir=marker_dir)
        # Force a colliding candidate to prove ensure_non_repeating_title breaks the collision
        cand = next(iter(recent)) if recent else "SPX Solo vs Señales Emparejadas a las 9:30"
        title, fmt_id = se.ensure_non_repeating_title(
            cand,
            "es",
            topic=topic,
            episode_number=ep,
            seed=f"{now.date().isoformat()}|es|ep{ep}|{topic}",
            recent_titles=recent,
        )
        assert title.lower() not in seen_titles, f"Repeated title within 14 days on day {offset}: {title}"
        seen_titles.add(title.lower())
        camp = se.utm_campaign_for(ep, topic)
        seen_campaigns.add(camp)
        se.record_published_day(
            "es",
            now,
            video_id=f"vid{offset:02d}",
            title=title,
            title_format_id=fmt_id,
            episode_number=ep,
            topic=topic,
            slot="morning_open",
            marker_dir=marker_dir,
        )

    assert len(seen_titles) == 14
    assert len(seen_campaigns) == 14
    assert "ep01_spx_pairing" not in seen_campaigns or len(seen_campaigns) > 1


def test_live_dispatch_trigger_blocks_evening_after_morning_or_m930_rss(tmp_path, monkeypatch):
    repo_root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repo_root / "bot"))
    import live_dispatch_trigger as ldt

    state = tmp_path / "dispatch_state.json"
    posted = []
    monkeypatch.setenv("GITHUB_DISPATCH_TOKEN", "tok_1day")
    rc1 = ldt.run(
        ["--now", "2027-01-02T08:45:00-04:00", "--state-path", str(state), "--slot", "morning_open"],
        getter=lambda url: (_ for _ in ()).throw(RuntimeError("no rss")),
        poster=lambda token, payload: posted.append(payload) or 204,
    )
    assert rc1 == 0 and len(posted) == 1
    # Evening slot on the same AST day MUST be skipped by 1/day guard
    rc2 = ldt.run(
        ["--now", "2027-01-02T18:00:00-04:00", "--state-path", str(state), "--slot", "evening_zuri"],
        getter=lambda url: (_ for _ in ()).throw(RuntimeError("no rss")),
        poster=lambda token, payload: posted.append(payload) or 204,
    )
    assert rc2 == 0 and len(posted) == 1

    # Fresh state file, but Mercado 930 RSS already shows an upload today -> MUST skip
    fresh_state = tmp_path / "fresh_state.json"
    m930_rss = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <yt:videoId>URP5Du7WvPE</yt:videoId>
        <title>Today Upload</title>
        <published>2027-01-02T12:47:48+00:00</published>
      </entry>
    </feed>"""
    rc3 = ldt.run(
        ["--now", "2027-01-02T18:00:00-04:00", "--state-path", str(fresh_state), "--slot", "evening_zuri"],
        getter=lambda url: m930_rss if ldt.MERCADO930_CHANNEL_ID in url else "",
        poster=lambda token, payload: posted.append(payload) or 204,
    )
    assert rc3 == 0 and len(posted) == 1
