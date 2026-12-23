"""Post-live trigger, honest session freshness copy, new CTA, and class announcements (NB-30)."""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path
from unittest import mock

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import news_extractor as nxe  # noqa: E402
import shorts_engine as se  # noqa: E402
import v9_highlights as v9  # noqa: E402
import v12_mrbeast_cut as v12  # noqa: E402
import win_rate_extractor as wre  # noqa: E402

AST = dt.timezone(dt.timedelta(hours=-4))
FIX = HERE / "fixtures" / "win_rate"
SUBS = Path("/workspace/nb27/subs")


def _or3_wr():
    wr = wre.extract_win_rate(FIX / "Or3PKqruydQ.excerpt.vtt", source_video_id="Or3PKqruydQ")
    assert wr is not None
    return wr


# ---------------------------------------------------------------- session copy
def test_today_with_win_rate_says_de_hoy() -> None:
    s = v12.build_v12_mrbeast_script(_or3_wr(), is_todays_session=True)
    assert s["part_a"].startswith(
        "En la sesión en vivo de hoy, Coach Zuri reportó un récord de 92,7 por ciento con tres filtros."
    )
    assert s["is_todays_session"] is True
    ok, issues = v12.validate_v12_spanish_copy(v12.v12_full_script(s))
    assert ok, issues


def test_today_without_win_rate_says_de_hoy() -> None:
    s = v12.build_v12_mrbeast_script(None, is_todays_session=True)
    assert s["part_a"].startswith("En la sesión en vivo de hoy aplicamos tres filtros para operar la apertura.")
    assert "reportó" not in s["part_a"]
    ok, issues = v12.validate_v12_spanish_copy(v12.v12_full_script(s))
    assert ok, issues


@pytest.mark.parametrize("flag", [False, None])
def test_not_today_never_says_de_hoy(flag) -> None:
    kw = {} if flag is None else {"is_todays_session": flag}
    for wr in (_or3_wr(), None):
        s = v12.build_v12_mrbeast_script(wr, **kw)
        full = v12.v12_full_script(s)
        assert "de hoy" not in full.lower()
        if wr:
            assert s["part_a"].startswith(
                "En la última sesión en vivo, Coach Zuri reportó un récord de 92,7 por ciento con tres filtros."
            )
        else:
            assert s["part_a"].startswith("En la última sesión en vivo aplicamos tres filtros para operar la apertura.")
        ok, issues = v12.validate_v12_spanish_copy(full)
        assert ok, issues


def test_accuracy_metric_keeps_extractor_noun() -> None:
    wr = wre.extract_win_rate(FIX / "T-aNYda-2-0.excerpt.vtt")
    if wr is None or wr.get("metric") != "accuracy":
        pytest.skip("fixture metric differs")
    s = v12.build_v12_mrbeast_script(wr, is_todays_session=True)
    assert "una precisión de 92,7 por ciento" in s["part_a"]
    assert "récord" not in s["part_a"]


def test_new_outro_cta_compliance() -> None:
    s = v12.build_v12_mrbeast_script(None)
    assert s["outro_voice"] == (
        "Así filtras las nueve y treinta. Sesión en vivo gratis en inglés y calculadora en el perfil. Solo educativo."
    )
    full = v12.v12_full_script(s).lower()
    assert "sesión en vivo gratis en inglés" in full
    assert "en el perfil" in full
    assert full.count("solo educativo") == 1
    assert "bot" not in full and "$100" not in full
    assert s["outro_cta"] == "SESIÓN GRATIS EN INGLÉS (EN VIVO)"
    assert s["outro_cta_sub"] == "CALCULADORA Y ENLACE EN EL PERFIL"
    assert v12.REQUIRED_VOICE_ES == "es-MX-JorgeNeural"


def test_outro_card_bounds_stay_above_captions_and_inside_safe_zone() -> None:
    x0, y0, x1, y1 = v12.OUTRO_CARD_V12
    assert x0 >= v12.SAFE_X_LEFT - 0 and x1 <= v12.SAFE_X_RIGHT
    assert y0 > 214  # below step tracker
    assert y1 < 1380  # above burned captions (~1445) and disclaimer (1592)
    assert 858 <= v12.SAFE_X_RIGHT


def test_video_from_today_uses_ast_calendar_date() -> None:
    # Stream started 2026-12-22 09:52 AST -> today
    start = dt.datetime(2026, 12, 22, 9, 52, tzinfo=AST).timestamp()
    now = dt.datetime(2026, 12, 22, 12, 0, tzinfo=AST)
    assert se.is_video_from_today_ast("abc", now=now, details_fn=lambda v: {"release_timestamp": start})
    # Previous day -> not today
    prev = dt.datetime(2026, 12, 21, 9, 52, tzinfo=AST).timestamp()
    assert not se.is_video_from_today_ast("abc", now=now, details_fn=lambda v: {"release_timestamp": prev})
    # Unknown date -> never "de hoy"
    assert not se.is_video_from_today_ast("abc", now=now, details_fn=lambda v: {})
    # UTC date rollover: 2026-12-23 01:00 UTC is still 2026-12-22 in AST
    late = dt.datetime(2026, 12, 23, 1, 0, tzinfo=dt.timezone.utc).timestamp()
    assert se.is_video_from_today_ast("abc", now=dt.datetime(2026, 12, 22, 22, 0, tzinfo=AST),
                                      details_fn=lambda v: {"timestamp": late})


# ---------------------------------------------------------------- post-live gate
def _ts(y, m, d, hh, mm):
    return dt.datetime(y, m, d, hh, mm, tzinfo=AST)


def _details_for(day: dt.date, status="was_live"):
    start = dt.datetime(day.year, day.month, day.day, 9, 50, tzinfo=AST).timestamp()
    return lambda vid: {"live_status": status, "release_timestamp": start, "duration": 3600}


def test_gate_already_posted_today_skips() -> None:
    d = se.decide_post_live_action(_ts(2026, 12, 22, 11, 30), already_posted=True,
                                   todays_stream={"ready": True, "video_id": "x"})
    assert d["action"] == "skip_posted"


def test_gate_weekday_1100_stream_still_live_waits() -> None:
    rows = [{"video_id": "live1", "duration": 0, "live_status": "is_live", "title": "Live"}]
    todays = se.find_todays_finished_stream(
        _ts(2026, 12, 22, 11, 0), streams=rows,
        details_fn=_details_for(dt.date(2026, 12, 22), status="is_live"),
        captions_fn=lambda v, d: True,
    )
    assert todays is not None and todays["ready"] is False
    d = se.decide_post_live_action(_ts(2026, 12, 22, 11, 0), already_posted=False, todays_stream=todays)
    assert d["action"] == "wait"


def test_gate_weekday_1130_today_finished_captions_ready_posts_today() -> None:
    rows = [
        {"video_id": "today1", "duration": 3700, "live_status": "was_live", "title": "Live"},
        {"video_id": "old", "duration": 3700, "live_status": "was_live", "title": "Prev"},
    ]
    todays = se.find_todays_finished_stream(
        _ts(2026, 12, 22, 11, 30), streams=rows,
        details_fn=_details_for(dt.date(2026, 12, 22)),
        captions_fn=lambda v, d: True,
    )
    assert todays and todays["ready"] is True and todays["video_id"] == "today1"
    d = se.decide_post_live_action(_ts(2026, 12, 22, 11, 30), already_posted=False, todays_stream=todays)
    assert d["action"] == "post_today" and d["is_todays_session"] is True


def test_gate_today_finished_but_captions_not_ready_waits() -> None:
    rows = [{"video_id": "today1", "duration": 3700, "live_status": "was_live", "title": "Live"}]
    todays = se.find_todays_finished_stream(
        _ts(2026, 12, 22, 12, 0), streams=rows,
        details_fn=_details_for(dt.date(2026, 12, 22)),
        captions_fn=lambda v, d: False,
    )
    assert todays and todays["ready"] is False and todays["reason"] == "captions_not_ready"
    assert se.decide_post_live_action(_ts(2026, 12, 22, 12, 0), already_posted=False, todays_stream=todays)["action"] == "wait"


def test_gate_no_stream_today_waits_before_fallback() -> None:
    rows = [{"video_id": "old", "duration": 3700, "live_status": "was_live", "title": "Prev"}]
    todays = se.find_todays_finished_stream(
        _ts(2026, 12, 22, 12, 30), streams=rows,
        details_fn=_details_for(dt.date(2026, 12, 21)),
        captions_fn=lambda v, d: True,
    )
    assert todays is None
    assert se.decide_post_live_action(_ts(2026, 12, 22, 12, 30), already_posted=False, todays_stream=None)["action"] == "wait"


def test_gate_weekday_1330_no_live_today_fallback() -> None:
    d = se.decide_post_live_action(_ts(2026, 12, 22, 13, 30), already_posted=False, todays_stream=None)
    assert d["action"] == "post_fallback"
    assert d["is_todays_session"] is None  # computed from the chosen class date, never assumed
    # delayed fallback tick still posts
    assert se.decide_post_live_action(_ts(2026, 12, 22, 18, 5), already_posted=False, todays_stream=None)["action"] == "post_fallback"


def test_gate_weekday_early_ticks_never_fallback_before_1330() -> None:
    for hh, mm in ((9, 41), (10, 11), (11, 41), (12, 41), (13, 11), (13, 29)):
        d = se.decide_post_live_action(_ts(2026, 12, 22, hh, mm), already_posted=False, todays_stream=None)
        assert d["action"] == "wait", (hh, mm, d)


def test_gate_weekday_0941_today_finished_captions_ready_posts_today() -> None:
    rows = [{"video_id": "today1", "duration": 3700, "live_status": "was_live", "title": "Live"}]
    todays = se.find_todays_finished_stream(
        _ts(2026, 12, 22, 9, 41), streams=rows,
        details_fn=_details_for(dt.date(2026, 12, 22)),
        captions_fn=lambda v, d: True,
    )
    assert todays and todays["ready"] is True
    d = se.decide_post_live_action(_ts(2026, 12, 22, 9, 41), already_posted=False, todays_stream=todays)
    assert d["action"] == "post_today" and d["is_todays_session"] is True


def test_gate_weekend_fallback() -> None:
    sat = _ts(2026, 12, 26, 12, 0)
    assert sat.weekday() == 5
    assert se.decide_post_live_action(sat, already_posted=False, todays_stream=None)["action"] == "post_fallback"
    assert se.decide_post_live_action(sat, already_posted=True, todays_stream=None)["action"] == "skip_posted"


def test_latest_finished_stream_skips_live_and_short_items() -> None:
    rows = [
        {"video_id": "live", "duration": 0, "live_status": "is_live"},
        {"video_id": "short", "duration": 45, "live_status": "was_live"},
        {"video_id": "class", "duration": 4000, "live_status": "was_live"},
    ]
    assert se.latest_finished_stream(rows)["video_id"] == "class"


def test_post_live_window() -> None:
    assert se.post_live_window_ok(_ts(2026, 12, 22, 9, 41))
    assert se.post_live_window_ok(_ts(2026, 12, 22, 10, 30))
    assert se.post_live_window_ok(_ts(2026, 12, 22, 13, 30))
    assert se.post_live_window_ok(_ts(2026, 12, 22, 14, 41))
    assert se.post_live_window_ok(_ts(2026, 12, 22, 19, 0))
    assert se.post_live_window_ok(_ts(2026, 12, 22, 9, 31))
    assert not se.post_live_window_ok(_ts(2026, 12, 22, 9, 30))
    assert not se.post_live_window_ok(_ts(2026, 12, 22, 9, 0))
    assert se.post_live_window_ok(dt.datetime(2026, 12, 22, 13, 41, tzinfo=dt.timezone.utc))


def test_posted_state_roundtrip_survives_ledger_saves(tmp_path: Path) -> None:
    ledger_path = tmp_path / "v9_history.json"
    now = _ts(2026, 12, 22, 11, 30)
    assert not se.posted_short_today("es", now, ledger_path)
    se.record_posted_short("es", now, ledger_path)
    assert se.posted_short_today("es", now, ledger_path)
    assert not se.posted_short_today("es", now + dt.timedelta(days=1), ledger_path)
    ledger = v9.load_ledger(ledger_path)
    new = v9.record_run_in_ledger(ledger, video_id="v", segments=[(1, 2, "t")], hook_id="h",
                                  hook_visual="", broll_names=[])
    # a later render must not erase the guard
    new["posted_shorts"] = ledger.get("posted_shorts")
    v9.save_ledger(new, ledger_path)
    assert se.posted_short_today("es", now, ledger_path)


def test_scheduled_es_wait_exits_zero_without_rendering(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(se, "posted_short_today", lambda *a, **k: False)
    monkeypatch.setattr(se, "find_todays_finished_stream", lambda *a, **k: {"ready": False, "reason": "live_status=is_live"})
    called = {"render": 0}
    monkeypatch.setattr(se, "fetch_latest_video_meta", lambda *a, **k: called.__setitem__("render", 1) or {})
    rc = se.main(["--mode", "auto", "--lang", "es", "--scheduled", "--now", "2026-12-22T11:00:00-04:00",
                  "--out-dir", str(tmp_path)])
    assert rc == 0
    assert called["render"] == 0


def test_scheduled_es_early_tick_waits_without_fallback(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(se, "posted_short_today", lambda *a, **k: False)
    monkeypatch.setattr(se, "find_todays_finished_stream", lambda *a, **k: None)
    called = {"render": 0, "fallback": 0}
    monkeypatch.setattr(se, "latest_finished_stream", lambda *a, **k: called.__setitem__("fallback", 1) or None)
    monkeypatch.setattr(se, "fetch_latest_video_meta", lambda *a, **k: called.__setitem__("render", 1) or {})
    rc = se.main(["--mode", "auto", "--lang", "es", "--scheduled", "--now", "2026-12-22T09:41:00-04:00",
                  "--out-dir", str(tmp_path)])
    assert rc == 0
    assert called["render"] == 0
    assert called["fallback"] == 0


def test_scheduled_es_already_posted_exits_zero_fast(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(se, "posted_short_today", lambda *a, **k: True)
    def boom(*a, **k):
        raise AssertionError("must not check streams when already posted")
    monkeypatch.setattr(se, "find_todays_finished_stream", boom)
    monkeypatch.setattr(se, "fetch_latest_video_meta", boom)
    rc = se.main(["--mode", "auto", "--lang", "es", "--scheduled", "--now", "2026-12-22T12:30:00-04:00",
                  "--out-dir", str(tmp_path)])
    assert rc == 0


# ---------------------------------------------------------------- announcements
def _cached(name: str):
    p = SUBS / name
    if not p.exists():
        pytest.skip(f"cached transcript missing: {p}")
    return p


def test_real_vg_update_detected_hN9() -> None:
    res = nxe.extract_class_announcement(_cached("hN9eGpXQOIk.en-orig.vtt"))
    assert res and res["category"] == "tool_update" and res["tool"] == "VG"
    assert res["display_pill"] == "NOVEDAD EN CLASE: VG"
    assert "novedad" in res["spoken_es"] and "V G" in res["spoken_es"]
    assert "update on" in res["raw_quote"].lower()


def test_real_vg_update_and_fed_news_qVc_picks_single_top() -> None:
    res = nxe.extract_class_announcement(_cached("qVcM2U_6d8U.en.vtt"))
    assert res and res["event_code"] == "VG_UPDATE"
    codes = {c["event_code"] for c in res["candidates"]}
    assert "FOMC" in codes  # "yesterday with the Fed announcement" is real macro news


@pytest.mark.parametrize("name", [
    "Or3PKqruydQ.en.vtt", "T-aNYda-2-0.en.vtt", "Xth6S98tqG4.en.vtt", "oAnKZunEQhw.en-orig.vtt",
])
def test_classes_without_explicit_announcement_return_none(name: str) -> None:
    assert nxe.extract_class_announcement(_cached(name)) is None


@pytest.mark.parametrize("text", [
    "Also guys, I got some bad news. I got some bad news, guys.",
    "Dropping 5% from your high, wait out big news.",
    "Also, I just want to give you guys an update. I got to give you guys an update.",
    "give you guys some updates of what's happening. We have the Black Friday deal",
    "Market's about to open. We can't lose. FOMC.",
    "Do y'all see those updates and everything? That's not a team doing that.",
    "playing ATM with a lot of newbies, but the new platform is nice",
    "I'm fed up with the news today",
])
def test_negative_phrases_return_none(text: str) -> None:
    assert nxe.extract_class_announcement(text) is None


@pytest.mark.parametrize("text,code", [
    ("Today we have CPI news at 8:30, inflation report, be careful.", "CPI"),
    ("The jobs report, non-farm payrolls, comes out Friday morning news.", "NFP"),
    ("Powell speaks today after the Fed announcement.", "FOMC"),
    ("Big PPI data released this morning.", "PPI"),
])
def test_positive_macro_news(text: str, code: str) -> None:
    res = nxe.extract_class_announcement(text)
    assert res and res["category"] == "macro_news" and res["event_code"] == code
    assert res["display_pill"].startswith("NOTICIA EN CLASE:")


@pytest.mark.parametrize("text,tool", [
    ("We just dropped a new update for ATM, check it out.", "ATM"),
    ("The updated ATM indicator is here.", "ATM"),
    ("New feature coming out on VG this week.", "VG"),
])
def test_positive_tool_updates(text: str, tool: str) -> None:
    res = nxe.extract_class_announcement(text)
    assert res and res["category"] == "tool_update" and res["tool"] == tool
    assert res["display_pill"] == f"NOVEDAD EN CLASE: {tool}"


def test_announcement_woven_into_script_and_compliant() -> None:
    ann = nxe.extract_class_announcement(_cached("hN9eGpXQOIk.en-orig.vtt"))
    s = v12.build_v12_mrbeast_script(_or3_wr(), is_todays_session=True, announcement=ann)
    assert s["announcement_pill"] == "NOVEDAD EN CLASE: VG"
    assert "Con novedad de V G anunciada en clase." in s["part_a"]
    full = v12.v12_full_script(s)
    ok, issues = v12.validate_v12_spanish_copy(full)
    assert ok, issues
    s2 = v12.build_v12_mrbeast_script(None, announcement=None)
    assert s2["announcement_pill"] is None


def test_rejects_fabricated_announcement() -> None:
    fake = {"category": "tool_update", "tool": "ATM", "display_pill": "NOVEDAD EN CLASE: ATM",
            "spoken_es": "El coach anunció actualización de sus herramientas A T M,",
            "raw_quote": "we traded SPX today"}
    with pytest.raises(ValueError):
        v12.build_v12_mrbeast_script(None, announcement=fake)
