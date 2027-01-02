import datetime as dt
import json
import sys
from pathlib import Path
import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "automation"))

import multiclip_publish as mp


def _sample_clip_spec(**overrides):
    base = {
        "rank": 1,
        "video_id": "u3NiIE_QvNY",
        "start_s": 2646.5,
        "end_s": 2695.5,
        "render_mode": "zuri_pip_series",
        "template_id": "midnight_gold",
        "blazer_id": "blazer_04_black_slate",
        "reaction_pip_file": "reaction_loop_blazer_04_black.mp4",
        "top_panel": "nas_1m",
        "bottom_panel": "nas_3m",
        "hook_es": "CUENTA REGRESIVA EN VIVO: VENTA EN NAS100",
        "lesson_es": "En día trampa entra con orden y sin sobrelotear",
        "apply_tomorrow_es": "Reduce tu lote si el mercado abre como día trampa",
        "next_teaser_es": "Siguiente: Por qué buscar 10% al día quema cuentas",
        "captions_es": [
            {"start_s": 0.0, "end_s": 2.5, "text": "Prepárense, veinte segundos."},
            {"start_s": 2.5, "end_s": 5.0, "text": "Vendiendo NAS100 en vivo."},
        ],
    }
    base.update(overrides)
    return base


def _sample_manifest_entry(mp4_path: Path, **overrides):
    base = {
        "rank": 1,
        "video_id": "u3NiIE_QvNY",
        "start_s": 2646.5,
        "end_s": 2695.5,
        "series_badge": "PARTE 1 DE 3",
        "template_id": "midnight_gold",
        "mp4": str(mp4_path),
        "verification": {
            "file": str(mp4_path),
            "duration_s": 48.5,
            "black_flashes": 0,
            "dead_air_silences": [],
            "raw_pip_motion": {"passed": True, "mean_diff": 12.1},
            "issues": [],
            "passed": True,
        },
    }
    base.update(overrides)
    return base


def test_daily_cap_max_3_es_multiclips_and_idempotent_clip_key(tmp_path):
    state = tmp_path / "multiclip_published.json"
    hist = tmp_path / "zuri_clip_history.json"
    now = dt.datetime(2027, 1, 1, 14, 0, tzinfo=mp.AST_TZ)

    assert mp.remaining_daily_slots(now, state_path=state) == 5
    for idx, (st, en) in enumerate([(100, 145), (300, 348), (600, 646), (900, 945), (1200, 1245)], start=1):
        mp.record_multiclip_upload(
            video_id="u3NiIE_QvNY",
            start_s=st,
            end_s=en,
            youtube_video_id=f"yt_{idx}",
            title=f"Lección única {idx} #Shorts",
            publish_at_utc="2027-01-01T19:00:00Z",
            publish_at_ast="2027-01-01T15:00:00-04:00",
            now=now,
            state_path=state,
            clip_history_path=hist,
        )
    assert mp.remaining_daily_slots(now, state_path=state) == 0
    # Next AST day resets daily cap to 3, but already-used moments stay blocked forever
    tomorrow = now + dt.timedelta(days=1)
    assert mp.remaining_daily_slots(tomorrow, state_path=state) == 5
    used_exact, reason_exact = mp.is_clip_already_published("u3NiIE_QvNY", 100, 145, state_path=state)
    assert used_exact is True and "exact_clip_key_exists" in reason_exact
    used_overlap, reason_ov = mp.is_clip_already_published("u3NiIE_QvNY", 110, 155, state_path=state)
    assert used_overlap is True and "overlapping_moment_exists" in reason_ov
    used_fresh, _ = mp.is_clip_already_published("u3NiIE_QvNY", 1500, 1545, state_path=state)
    assert used_fresh is False


def test_14_day_title_anti_repeat_checks_both_multiclip_and_legacy(tmp_path):
    state = tmp_path / "multiclip_published.json"
    pdir = tmp_path / "published_days"
    pdir.mkdir()
    (pdir / "es.json").write_text(
        json.dumps({"2026-12-30": {"title": "SPX Solo vs Señales Emparejadas a las 9:30"}}),
        encoding="utf-8",
    )
    now = dt.datetime(2027, 1, 1, 14, 0, tzinfo=mp.AST_TZ)
    mp.record_multiclip_upload(
        video_id="vidA",
        start_s=50,
        end_s=95,
        youtube_video_id="ytA",
        title="Cuenta regresiva en vivo NAS100 #Shorts",
        publish_at_utc="2027-01-01T19:00:00Z",
        publish_at_ast="2027-01-01T15:00:00-04:00",
        now=now,
        state_path=state,
        clip_history_path=tmp_path / "hist.json",
    )
    recent = mp.recent_titles_set(now, state_path=state, published_days_dir=pdir)
    assert "spx solo vs señales emparejadas a las 9:30" in recent
    assert "cuenta regresiva en vivo nas100 #shorts" in recent

    # After 15 days both expire
    later = now + dt.timedelta(days=16)
    recent_later = mp.recent_titles_set(later, state_path=state, published_days_dir=pdir)
    assert "spx solo vs señales emparejadas a las 9:30" not in recent_later


def test_compute_publish_schedule_defaults_and_offset():
    morning = dt.datetime(2027, 1, 2, 8, 0, tzinfo=mp.AST_TZ)  # Saturday
    slots = mp.compute_publish_schedule(5, now=morning)
    assert [s["publish_at_ast"] for s in slots] == [
        "2027-01-02T09:30:00-04:00",
        "2027-01-02T12:00:00-04:00",
        "2027-01-02T14:30:00-04:00",
        "2027-01-02T17:00:00-04:00",
        "2027-01-02T19:30:00-04:00",
    ]
    assert slots[0]["publish_at_utc"] == "2027-01-02T13:30:00Z"

    afternoon = dt.datetime(2027, 1, 1, 14, 15, tzinfo=mp.AST_TZ)
    shifted = mp.compute_publish_schedule(3, now=afternoon, start_offset_min=30, spacing_hours=2.0)
    assert [s["publish_at_ast"] for s in shifted] == [
        "2027-01-01T14:45:00-04:00",
        "2027-01-01T16:45:00-04:00",
        "2027-01-01T18:45:00-04:00",
    ]


def test_metadata_weekday_cta_rotation_and_compliance():
    clip = _sample_clip_spec()
    # Mon -> calculator
    m_mon = mp.build_multiclip_youtube_metadata(clip, part_idx=1, total_parts=3, publish_date=dt.date(2027, 1, 4))
    assert m_mon["cta_id"] == "calculator"
    assert "https://207-246-95-46.sslip.io/go/calc_es?" in m_mon["description"]
    # Tue -> telegram
    m_tue = mp.build_multiclip_youtube_metadata(clip, part_idx=1, total_parts=3, publish_date=dt.date(2027, 1, 5))
    assert m_tue["cta_id"] == "telegram"
    assert "https://207-246-95-46.sslip.io/go/tg?" in m_tue["description"]
    # Fri -> vg + cm
    m_fri = mp.build_multiclip_youtube_metadata(clip, part_idx=1, total_parts=3, publish_date=dt.date(2027, 1, 1))
    assert "https://207-246-95-46.sslip.io/go/vg?" in m_fri["description"]
    assert "https://207-246-95-46.sslip.io/go/cm?" in m_fri["description"]

    for m in (m_mon, m_tue, m_fri):
        assert "en el perfil" in m["description"].lower()
        assert "en bio" not in m["description"].lower()
        assert mp.AFFILIATE_DISCLOSURE_ES in m["description"]
        assert m["description"].count("Solo educativo.") == 1


def test_verify_batch_ready_blocks_short_duration_and_dead_air(tmp_path):
    fake_mp4 = tmp_path / "clip1.mp4"
    fake_mp4.write_bytes(b"fake")
    plan = {"schema_version": "1.0", "batch_id": "t1", "language": "es", "clips": [_sample_clip_spec()]}
    bad_entry = _sample_manifest_entry(fake_mp4)
    bad_entry["verification"]["duration_s"] = 38.8
    bad_entry["verification"]["dead_air_silences"] = [(16.0, 18.0)]
    manifest = {"clips": [bad_entry]}
    errs = mp.verify_batch_ready(plan, manifest, state_path=tmp_path / "st.json", published_days_dir=tmp_path)
    assert any("duration_out_of_range" in e for e in errs)
    assert any("dead_air_silences" in e for e in errs)


def test_upload_batch_idempotent_rerun(tmp_path):
    clips_dir = tmp_path / "clips"
    clips_dir.mkdir()
    mp4 = clips_dir / "c1.mp4"
    mp4.write_bytes(b"mp4data")
    payload_path = tmp_path / "batch_payload.json"
    payload_path.write_text(
        json.dumps({
            "items": [{
                "video_id": "u3NiIE_QvNY",
                "start_s": 2646.5,
                "end_s": 2695.5,
                "mp4_filename": "c1.mp4",
                "title": "Venta en vivo en NAS100 #Shorts",
                "description": "Solo educativo.",
                "tags": ["SPX"],
                "category_id": "27",
                "publish_at_utc": "2027-01-01T19:00:00Z",
                "publish_at_ast": "2027-01-01T15:00:00-04:00",
            }]
        }),
        encoding="utf-8",
    )
    state = tmp_path / "state.json"
    hist = tmp_path / "hist.json"
    calls = []
    def fake_upload(*args, **kwargs):
        calls.append(kwargs["title"])
        return {"youtube_video_id": "YT_ABC123"}

    res1 = mp.upload_batch_from_payload(payload_path, clips_dir, state_path=state, published_days_dir=tmp_path, clip_history_path=hist, uploader=fake_upload)
    assert res1[0]["status"] == "uploaded" and res1[0]["youtube_video_id"] == "YT_ABC123"
    # Second run skips exact same clip key idempotently
    res2 = mp.upload_batch_from_payload(payload_path, clips_dir, state_path=state, published_days_dir=tmp_path, clip_history_path=hist, uploader=fake_upload)
    assert res2[0]["status"] == "skipped"
    assert len(calls) == 1


def test_list_unclipped_sessions_orders_fresh_first(tmp_path):
    state = tmp_path / "state.json"
    mp.record_multiclip_upload(
        video_id="oldVid",
        start_s=100,
        end_s=150,
        youtube_video_id="yt1",
        title="Old #Shorts",
        publish_at_utc="2027-01-01T19:00:00Z",
        publish_at_ast="2027-01-01T15:00:00-04:00",
        state_path=state,
        clip_history_path=tmp_path / "hist.json",
    )
    fake_streams = [
        {"video_id": "oldVid", "title": "Old live", "published": "2026-12-29"},
        {"video_id": "freshVid", "title": "Fresh live", "published": "2026-12-31"},
    ]
    res = mp.list_unclipped_sessions(state_path=state, clip_history_path=tmp_path / "hist.json", streams_fn=lambda limit=10: fake_streams)
    assert res[0]["video_id"] == "freshVid" and res[0]["unclipped_fresh"] is True
    assert res[1]["video_id"] == "oldVid" and res[1]["multiclip_used_count"] == 1


def test_workflows_multiclip_present_and_legacy_cron_retired():
    legacy = (REPO / ".github" / "workflows" / "shorts-autopost.yml").read_text(encoding="utf-8")
    assert legacy.count("cron:") == 0
    assert "workflow_dispatch:" in legacy

    mc_wf = (REPO / ".github" / "workflows" / "multiclip-publish.yml").read_text(encoding="utf-8")
    assert "workflow_dispatch:" in mc_wf
    assert "YT_REFRESH_TOKEN" in mc_wf
    assert "automation/multiclip_publish.py upload-batch" in mc_wf
    assert "automation/state/multiclip_published.json" in mc_wf
