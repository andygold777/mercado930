from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import multiclip_publish as mp


def _write_state(path: Path, state: dict) -> Path:
    path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    return path


def test_find_recyclable_winners_prefers_tiktok_watch_time_then_yt_views(tmp_path: Path) -> None:
    state_p = _write_state(
        tmp_path / "state.json",
        {
            "version": 1,
            "days": {
                "2026-12-10": [
                    {"clip_key": "V1:10-55", "video_id": "V1", "start_s": 10, "end_s": 55, "youtube_video_id": "YT1", "title": "Viejo 1", "hook_type": "question", "hook_es": "Gancho viejo 1"},
                    {"clip_key": "V1:100-145", "video_id": "V1", "start_s": 100, "end_s": 145, "youtube_video_id": "YT2", "title": "Viejo 2", "hook_type": "mistake", "hook_es": "Gancho viejo 2"},
                ],
                "2026-12-25": [
                    # Only 7 days old on Jan 1 -> must NOT be eligible
                    {"clip_key": "V2:10-55", "video_id": "V2", "start_s": 10, "end_s": 55, "youtube_video_id": "YT3", "title": "Reciente", "hook_type": "countdown"},
                ],
            },
            "used_clip_keys": {
                "V1:10-55": {"video_id": "V1", "start_s": 10, "end_s": 55, "day": "2026-12-10", "title": "Viejo 1", "hook_type": "question", "hook_es": "Gancho viejo 1"},
                "V1:100-145": {"video_id": "V1", "start_s": 100, "end_s": 145, "day": "2026-12-10", "title": "Viejo 2", "hook_type": "mistake", "hook_es": "Gancho viejo 2"},
                "V2:10-55": {"video_id": "V2", "start_s": 10, "end_s": 55, "day": "2026-12-25", "title": "Reciente", "hook_type": "countdown"},
            },
        },
    )
    now = dt.datetime(2027, 1, 1, 16, 0, tzinfo=dt.timezone.utc)
    metrics = {
        "YT1": {"tiktok_avg_watch_s": 4.8, "youtube_views": 10},
        "YT2": {"tiktok_avg_watch_s": 2.1, "youtube_views": 500},
    }
    res = mp.find_recyclable_winners(state_path=state_p, now=now, metrics_by_video_id=metrics)
    assert res["eligible"] is True
    assert len(res["candidates"]) == 1
    winner = res["candidates"][0]
    assert winner["clip_key"] == "V1:10-55"
    assert winner["metric_source"] == "tiktok_avg_watch_s"
    assert "question" not in winner["suggested_new_hook_types"]

    # Without TikTok metrics, falls back to YouTube views -> picks YT2
    res_yt = mp.find_recyclable_winners(
        state_path=state_p,
        now=now,
        metrics_by_video_id={"YT1": {"youtube_views": 10}, "YT2": {"youtube_views": 500}},
    )
    assert res_yt["candidates"][0]["clip_key"] == "V1:100-145"
    assert res_yt["candidates"][0]["metric_source"] == "youtube_views"


def test_recycle_enforces_3_day_cooldown_and_new_hook_and_title(tmp_path: Path) -> None:
    state_p = _write_state(
        tmp_path / "state.json",
        {
            "version": 1,
            "days": {
                "2026-12-10": [
                    {"clip_key": "V1:10-55", "video_id": "V1", "start_s": 10, "end_s": 55, "title": "Título Original", "hook_type": "question", "hook_es": "Gancho original"},
                ],
            },
            "used_clip_keys": {
                "V1:10-55": {"video_id": "V1", "start_s": 10, "end_s": 55, "day": "2026-12-10", "title": "Título Original", "hook_type": "question", "hook_es": "Gancho original"},
            },
            "recycled_history": [
                {"original_clip_key": "OTHER:1-45", "recycled_day": "2026-12-30"},
            ],
        },
    )
    now = dt.datetime(2027, 1, 1, 16, 0, tzinfo=dt.timezone.utc)
    # Cooldown active (only 2 days since 2026-12-30)
    res = mp.find_recyclable_winners(state_path=state_p, now=now)
    assert res["eligible"] is False
    assert "recycle_cooldown_active" in res["reason"]

    # On Jan 3 (4 days later), cooldown clears; validate_recycle_clip enforces new hook_type, hook_es, and title
    now_ok = dt.datetime(2027, 1, 3, 16, 0, tzinfo=dt.timezone.utc)
    bad_errs = mp.validate_recycle_clip(
        {"recycle_of": "V1:10-55", "hook_type": "question", "hook_es": "Gancho original"},
        new_title="Título Original",
        state_path=state_p,
        now=now_ok,
        published_days_dir=tmp_path,
    )
    assert any("recycle_hook_type_must_change" in e for e in bad_errs)
    assert any("recycle_hook_es_unchanged" in e for e in bad_errs)
    assert any("recycle_title_must_change" in e for e in bad_errs)

    ok_errs = mp.validate_recycle_clip(
        {"recycle_of": "V1:10-55", "hook_type": "contradiction", "hook_es": "Todos entran aquí y pierden"},
        new_title="La regla de Zuri que evita este error a las 9:30",
        state_path=state_p,
        now=now_ok,
        published_days_dir=tmp_path,
    )
    assert ok_errs == []
