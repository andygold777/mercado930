import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import multiclip_engine as mc
import multiclip_publish as mp


def _setup(tmp_path):
    state = tmp_path / "state.json"
    history = tmp_path / "history.json"
    entries = []
    for i in range(3):
        start = 100.0 + i * 100
        entries.append({
            "clip_key": mp.make_clip_key("vid", start, start + 40),
            "video_id": "vid",
            "start_s": start,
            "end_s": start + 40,
            "youtube_video_id": f"old{i}",
            "title": f"Título {i}",
            "publish_at_utc": "2027-01-01T19:04:00Z",
            "publish_at_ast": "2027-01-01T15:04:00-04:00",
        })
    day = mp.ast_date_str()
    mp.save_multiclip_state({
        "version": 1,
        "days": {day: entries},
        "used_clip_keys": {e["clip_key"]: e for e in entries},
    }, state)
    mp.zlc.save_clip_history([
        {"video_id": "vid", "start_s": e["start_s"], "end_s": e["end_s"], "clip_id": f"multiclip_{e['clip_key']}"}
        for e in entries
    ], history)
    (tmp_path / "clip.mp4").write_bytes(b"video")
    return state, history, day


def _payload(tmp_path, **overrides):
    item = {
        "video_id": "vid", "start_s": 300.0, "end_s": 338.0,
        "title": "Título 2", "description": "Descripción", "tags": [],
        "mp4_filename": "clip.mp4",
        "publish_at_utc": None, "publish_at_ast": None,
        "private_unscheduled": True,
        "replaces_youtube_video_id": "old2",
    }
    item.update(overrides)
    path = tmp_path / "batch_payload.json"
    path.write_text(json.dumps({"items": [item]}))
    return path


def test_private_replacement_preserves_count_and_is_idempotent(tmp_path):
    state, history, day = _setup(tmp_path)
    before = mp.load_multiclip_state(state)
    calls = []

    def upload(path, **kw):
        calls.append(kw)
        return {"youtube_video_id": "new2"}

    kwargs = dict(state_path=state, clip_history_path=history,
                  published_days_dir=tmp_path / "none", uploader=upload)
    payload = _payload(tmp_path)
    dry = mp.upload_batch_from_payload(payload, tmp_path, dry_run=True, **kwargs)
    assert dry[0]["status"] == "dry_run" and not calls

    res = mp.upload_batch_from_payload(payload, tmp_path, **kwargs)
    assert res[0]["status"] == "uploaded"
    assert calls[0]["private_unscheduled"] is True
    after = mp.load_multiclip_state(state)
    assert len(after["days"][day]) == 3
    assert after["days"][day][:2] == before["days"][day][:2]
    new = after["days"][day][2]
    assert new["youtube_video_id"] == "new2"
    assert new["publish_at_utc"] is None
    assert "vid:300-340" not in after["used_clip_keys"]
    assert after["used_clip_keys"]["vid:300-338"]["youtube_video_id"] == "new2"
    assert after["replaced"][0]["youtube_video_id"] == "old2"
    assert [e["clip_id"] for e in mp.zlc.load_clip_history(history)] == [
        "multiclip_vid:100-140", "multiclip_vid:200-240", "multiclip_vid:300-338"
    ]

    retry = mp.upload_batch_from_payload(payload, tmp_path, **kwargs)
    assert retry[0]["status"] == "skipped"
    assert len(calls) == 1


def test_replacement_rejects_overlap_and_scheduled_private(tmp_path):
    state, history, _ = _setup(tmp_path)
    kwargs = dict(state_path=state, clip_history_path=history,
                  published_days_dir=tmp_path / "none",
                  uploader=lambda *a, **k: pytest.fail("must not upload"))
    overlap = _payload(tmp_path, start_s=299.0, end_s=210.0)
    # Make an interval overlapping the middle clip while matching the first clip's start.
    overlap = _payload(tmp_path, replaces_youtube_video_id="old0", start_s=100.0, end_s=220.0,
                       title="Título 0")
    res = mp.upload_batch_from_payload(overlap, tmp_path, **kwargs)
    assert res[0]["status"] == "skipped"

    with pytest.raises(RuntimeError, match="private_unscheduled"):
        mp.upload_batch_from_payload(
            _payload(tmp_path, publish_at_utc="2027-01-01T23:04:00Z"), tmp_path, **kwargs
        )


def test_private_youtube_metadata_omits_publish_at(tmp_path, monkeypatch):
    mp4 = tmp_path / "a.mp4"
    mp4.write_bytes(b"video")
    requests = []

    class Response:
        headers = {"Location": "https://upload.example/session"}
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self): return b'{"id":"private123"}'

    def fake_open(req, timeout=0):
        requests.append(req)
        return Response()

    monkeypatch.setattr(mp.se, "refresh_youtube_token", lambda lang="es": "token")
    monkeypatch.setattr(mp.urllib.request, "urlopen", fake_open)
    mp.upload_scheduled_youtube_short(
        mp4, title="Título", description="Descripción", tags=[],
        publish_at_utc="", private_unscheduled=True,
    )
    status = json.loads(requests[0].data.decode())["status"]
    assert status["privacyStatus"] == "private"
    assert "publishAt" not in status


def _make_video(path, duration=2, color="blue", audio_extra=0):
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-f", "lavfi", "-i", f"color=c={color}:s=160x160:r=30:d={duration}",
        "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={duration + audio_extra}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path),
    ], check=True)


def test_editorial_cut_removes_audio_and_remaps_captions(tmp_path):
    src = tmp_path / "src.mp4"
    _make_video(src, duration=3)
    out, timeline, duration = mc.trim_dead_air_jump_cuts(
        src, tmp_path / "out.mp4",
        editorial_cuts=[{"start_s": 1.0, "end_s": 1.8}],
    )
    assert duration == pytest.approx(2.2, abs=0.04)
    assert [(a, b) for a, b, _, _ in timeline] == [(0.0, 1.0), (1.8, 3.0)]
    caps = mc.remap_captions_for_jump_cuts(
        [{"start_s": 2.0, "end_s": 2.8, "text": "Una cuenta aparte."}], timeline
    )
    assert caps[0]["start_s"] == pytest.approx(1.2, abs=0.01)


def test_concat_locks_to_video_stream_duration(tmp_path):
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    _make_video(a, duration=1, color="red", audio_extra=0.3)
    _make_video(b, duration=1, color="blue")
    assert mc._locked_video_duration(a) == pytest.approx(1.0, abs=0.001)
    out = mc._concat_segments_clean([a, b], tmp_path / "concat.mp4")
    info = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration,nb_frames",
        "-of", "json", str(out),
    ]))
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    audio = next(s for s in info["streams"] if s["codec_type"] == "audio")
    assert int(video["nb_frames"]) == 60
    assert float(audio["duration"]) == pytest.approx(2.0, abs=0.08)
