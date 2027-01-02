import datetime as dt
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "automation"))

import multiclip_publish as mp
import social_volume as sv
import training_backlog as tb


def test_quota_safe_daily_cap_and_schedule_spacing():
    assert mp.MAX_ES_MULTICLIP_PER_DAY == 5
    assert len(mp.DEFAULT_SCHEDULE_TIMES_AST) == 5
    now = dt.datetime(2027, 1, 2, 8, 0, tzinfo=mp.AST_TZ)
    sched = mp.compute_publish_schedule(5, now=now)
    assert len(sched) == 5
    times = [dt.datetime.fromisoformat(s["publish_at_ast"]) for s in sched]
    # All within 8 AM - 10 PM AST and spaced >= 2 hours apart
    for t in times:
        assert 8 <= t.hour <= 22
    for prev, cur in zip(times, times[1:]):
        assert (cur - prev).total_seconds() >= 2 * 3600


def test_ledger_content_type_and_category_counts(tmp_path):
    state = tmp_path / "multiclip_published.json"
    hist = tmp_path / "zuri_clip_history.json"
    now = dt.datetime(2027, 1, 2, 11, 0, tzinfo=mp.AST_TZ)

    mp.record_multiclip_upload(
        video_id="challenge_day04",
        start_s=0,
        end_s=45,
        youtube_video_id="yt_ch",
        title="Reto demo $500 Día 4 #Shorts",
        publish_at_utc="2027-01-02T13:30:00Z",
        publish_at_ast="2027-01-02T09:30:00-04:00",
        content_type="challenge",
        now=now,
        state_path=state,
        clip_history_path=hist,
    )
    mp.record_multiclip_upload(
        video_id="sessVid",
        start_s=100,
        end_s=144,
        youtube_video_id="yt_s1",
        title="Lección sesión en vivo 1 #Shorts",
        publish_at_utc="2027-01-02T16:00:00Z",
        publish_at_ast="2027-01-02T12:00:00-04:00",
        content_type="session",
        now=now,
        state_path=state,
        clip_history_path=hist,
    )
    mp.record_multiclip_upload(
        video_id="oldVid",
        start_s=3211,
        end_s=3254,
        youtube_video_id="yt_t1",
        title="Entrenamiento M1 sin FOMO #Shorts",
        publish_at_utc="2027-01-02T21:00:00Z",
        publish_at_ast="2027-01-02T17:00:00-04:00",
        content_type="training",
        training_module="modulo-1-mentalidad-riesgo",
        backlog_id="tb-m1-01",
        now=now,
        state_path=state,
        clip_history_path=hist,
    )

    counts = mp.daily_category_counts("2027-01-02", state_path=state)
    assert counts == {"session": 1, "training": 1, "challenge": 1}
    assert mp.remaining_daily_slots(now, state_path=state) == 2

    loaded = mp.load_multiclip_state(state)
    entries = loaded["days"]["2027-01-02"]
    assert [e["content_type"] for e in entries] == ["challenge", "session", "training"]
    assert entries[2]["backlog_id"] == "tb-m1-01"


def test_training_backlog_valid_and_has_30_plus_items():
    issues = tb.validate_backlog(tb.DEFAULT_BACKLOG_PATH, min_items=30)
    assert issues == []
    data = tb.load_backlog(tb.DEFAULT_BACKLOG_PATH)
    assert len(data["items"]) >= 30
    mods = {it["module"] for it in data["items"]}
    assert mods == {"M1", "M2", "M3", "M4", "M5"}


def test_training_backlog_selection_and_mark_published(tmp_path):
    bl_copy = tmp_path / "training_backlog.json"
    bl_copy.write_text(tb.DEFAULT_BACKLOG_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    state = tmp_path / "multiclip_published.json"
    hist = tmp_path / "zuri_clip_history.json"

    picks = tb.select_next_training_clips(
        count=2, backlog_path=bl_copy, state_path=state, clip_history_path=hist
    )
    assert len(picks) == 2
    assert picks[0]["module"] != picks[1]["module"]

    updated = tb.mark_backlog_item_published(
        backlog_id=picks[0]["id"],
        youtube_video_id="yt_train_99",
        backlog_path=bl_copy,
    )
    assert updated is not None
    assert updated["status"] == "published"
    assert updated["published_youtube_id"] == "yt_train_99"

    # Next selection skips the published item
    picks2 = tb.select_next_training_clips(
        count=2, backlog_path=bl_copy, state_path=state, clip_history_path=hist
    )
    assert all(p["id"] != picks[0]["id"] for p in picks2)


def test_upload_batch_routes_training_clip_to_module_library_and_marks_backlog(tmp_path):
    state = tmp_path / "multiclip_published.json"
    hist = tmp_path / "zuri_clip_history.json"
    lib_path = tmp_path / "training_library.json"
    bl_path = tmp_path / "training_backlog.json"
    lib_path.write_text(
        (REPO / "automation" / "state" / "training_library.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    bl_path.write_text(
        tb.DEFAULT_BACKLOG_PATH.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    mp4 = tmp_path / "train_clip.mp4"
    mp4.write_bytes(b"fake-mp4")
    payload = {
        "schema_version": "1.0",
        "batch_id": "test-train-batch",
        "items": [
            {
                "rank": 1,
                "clip_key": "2BX4E84ccLc:3211-3255",
                "content_type": "training",
                "backlog_id": "tb-m1-01",
                "training_module": "M1",
                "video_id": "2BX4E84ccLc",
                "start_s": 3211.2,
                "end_s": 3254.7,
                "mp4_filename": "train_clip.mp4",
                "title": "Sin FOMO en la apertura: espera la siguiente señal #Shorts",
                "description": "Lección clave: No persigas entradas tarde.\nSolo educativo.",
                "tags": ["Mercado930", "SPX"],
                "publish_at_utc": "2027-01-02T21:00:00Z",
                "publish_at_ast": "2027-01-02T17:00:00-04:00",
                "lesson_rule": "No persigas entradas tarde.",
            }
        ],
    }
    payload_path = tmp_path / "batch_payload.json"
    payload_path.write_text(json.dumps(payload), encoding="utf-8")

    def fake_uploader(*args, **kwargs):
        return {"youtube_video_id": "yt_train_demo_1"}

    res = mp.upload_batch_from_payload(
        payload_path,
        tmp_path,
        state_path=state,
        clip_history_path=hist,
        published_days_dir=tmp_path / "pdir",
        uploader=fake_uploader,
    )
    assert res[0]["status"] == "uploaded"

    # Training library received the lesson in modulo-1-mentalidad-riesgo
    lib_after = json.loads(lib_path.read_text(encoding="utf-8"))
    found = [l for l in lib_after["lessons"] if l.get("video_id") == "yt_train_demo_1"]
    assert len(found) == 1
    assert found[0]["module"] == "modulo-1-mentalidad-riesgo"

    # Backlog item marked published
    bl_after = json.loads(bl_path.read_text(encoding="utf-8"))
    item_after = next(i for i in bl_after["items"] if i["id"] == "tb-m1-01")
    assert item_after["status"] == "published"
    assert item_after["published_youtube_id"] == "yt_train_demo_1"


def test_social_volume_tiktok_4_per_day_x_3_per_day_and_buffer_free_cap():
    assert sv.BUFFER_FREE_MAX_QUEUED_PER_CHANNEL == 10
    assert sv.can_queue_on_buffer(6, 4) is True
    assert sv.can_queue_on_buffer(7, 4) is False

    now = dt.datetime(2027, 1, 2, 8, 30, tzinfo=mp.AST_TZ)
    plan = sv.build_daily_social_plan(
        tiktok_clips=[{"id": f"tt_{i}"} for i in range(6)],
        main_lessons=[
            {
                "id": "tb-m1-01",
                "proposed_hook": "¿Sientes FOMO cuando se escapa una entrada?",
                "lesson_summary_es": "Espera la siguiente señal confirmada en vez de perseguir el precio.",
            },
            {
                "id": "tb-m3-01",
                "proposed_hook": "Si la vela no cierra confirmada en SPX, no entres",
                "lesson_summary_es": "La disciplina está en esperar el cierre de la vela antes de ejecutar.",
            },
            {
                "id": "tb-m4-01",
                "proposed_hook": "En día trampa, cerrar la sesión a tiempo protege tu cuenta",
                "lesson_summary_es": "No fuerces operaciones cuando el rango está sucio.",
            },
        ],
        now=now,
        tiktok_queued=0,
        x_queued=0,
    )
    assert len(plan["tiktok_en"]) == 4
    assert len(plan["x_es"]) == 3
    for xp in plan["x_es"]:
        assert "utm_source=x" in xp["tracker_url"]
        assert "https://207-246-95-46.sslip.io/go/empieza?" in xp["tracker_url"]
        assert xp["text"].count("Solo educativo.") == 1
        assert "en bio" not in xp["text"].lower()
        # t.co URL length = 23 chars -> verify effective X length <= 280
        eff_len = len(xp["text"]) - len(xp["tracker_url"]) + 23
        assert eff_len <= 280
