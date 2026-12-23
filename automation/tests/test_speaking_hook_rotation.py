"""Bright-morning speaking hooks: asset specs, 3-channel isolation, daily rotation."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import shorts_engine as se
import speaking_hooks as sh
import v9_highlights as v9
import v12_mrbeast_cut as v12

CHAR_DIR = Path(__file__).resolve().parent.parent / "assets" / "character_video"

NEW_HOOKS = sh.NEW_SPEAKING_HOOKS
VG_NAMES = {
    "talk_hook_vg_coach_live_es.mp4",
    "talk_hook_vg_atm_confirm_es.mp4",
    "talk_hook_arrows_es.mp4",
}
M930_NAMES = {
    "talk_hook_m930_trap_es.mp4",
    "talk_hook_m930_risk1_es.mp4",
    "talk_hook_es.mp4",
    "talk_hook_office_es.mp4",
    "talk_hook_levels_es.mp4",
}
ANDREW_NAMES = {
    "talk_hook_andrew_930_en.mp4",
    "talk_hook_andrew_risk1_en.mp4",
}


def _decode_ok(path: Path) -> None:
    proc = subprocess.run(
        [se.ffmpeg_bin(), "-v", "error", "-i", str(path), "-f", "null", "-"],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr


def test_six_new_speaking_hooks_exist_decode_and_are_1080x1920() -> None:
    for name in NEW_HOOKS:
        path = CHAR_DIR / name
        assert path.exists(), f"missing {name}"
        assert path.stat().st_size > 10_000
        _decode_ok(path)
        info = se.ffprobe_info(path)
        assert info["width"] == 1080, name
        assert info["height"] == 1920, name
        assert info["codec"] == "h264", name
        assert info["audio_codec"] == "aac", name
        assert info["fps"] >= 29.0, name
        assert 4.8 <= info["duration"] <= 5.3, name


def test_channel_buckets_are_exclusive_and_language_locked() -> None:
    vg = {p.name for p in sh.list_speaking_hooks(sh.CHANNEL_VG_COACH_ES)}
    m930 = {p.name for p in sh.list_speaking_hooks(sh.CHANNEL_MERCADO930_ES)}
    andrew = {p.name for p in sh.list_speaking_hooks(sh.CHANNEL_ANDREW_EN)}
    assert vg.isdisjoint(m930)
    assert vg.isdisjoint(andrew)
    assert m930.isdisjoint(andrew)
    assert set(NEW_HOOKS) <= (vg | m930 | andrew)
    for name in vg:
        assert sh.spoken_copy_is_isolated(name, sh.CHANNEL_VG_COACH_ES)
        assert sh.speaking_hook_spec(name)["lang"] == "es"
    for name in m930:
        assert sh.spoken_copy_is_isolated(name, sh.CHANNEL_MERCADO930_ES)
        spoken = sh.speaking_hook_spec(name)["spoken"].lower()
        assert "coach" not in spoken
        assert " vg" not in f" {spoken}"
        assert "vector games" not in spoken
    for name in andrew:
        assert sh.spoken_copy_is_isolated(name, sh.CHANNEL_ANDREW_EN)
        assert sh.speaking_hook_spec(name)["lang"] == "en"


def test_mercado930_es_never_returns_vg_or_english_clips() -> None:
    for day in range(1, 21):
        picked = sh.pick_speaking_hook(sh.CHANNEL_MERCADO930_ES, seed=f"2026-12-{day:02d}|m930")
        assert picked is not None
        assert picked.name in M930_NAMES
        assert picked.name not in VG_NAMES
        assert picked.name not in ANDREW_NAMES
        assert not picked.name.endswith("_en.mp4")


def test_andrew_en_never_returns_spanish_clips() -> None:
    for day in range(1, 21):
        picked = sh.pick_speaking_hook(sh.CHANNEL_ANDREW_EN, seed=f"2026-12-{day:02d}|andrew")
        assert picked is not None
        assert picked.name in ANDREW_NAMES
        assert picked.name.endswith("_en.mp4")
        assert picked.name not in VG_NAMES
        assert picked.name not in M930_NAMES


def test_vg_coach_es_returns_vg_coach_spanish_never_english() -> None:
    bright = {p.name for p in sh.list_speaking_hooks(sh.CHANNEL_VG_COACH_ES, bright_only=True)}
    assert bright == {
        "talk_hook_vg_coach_live_es.mp4",
        "talk_hook_vg_atm_confirm_es.mp4",
    }
    for day in range(1, 21):
        picked = sh.pick_speaking_hook(sh.CHANNEL_VG_COACH_ES, seed=f"2026-12-{day:02d}|vg")
        assert picked is not None
        assert picked.name in VG_NAMES
        assert picked.name not in ANDREW_NAMES
        assert picked.name not in {
            "talk_hook_m930_trap_es.mp4",
            "talk_hook_m930_risk1_es.mp4",
        }
        # Bright-morning priority keeps the daily VG pick on the new daylight clips.
        assert picked.name in bright


def test_anti_repeat_rotation_across_consecutive_days() -> None:
    for channel in sh.SPEAKING_CHANNELS:
        ledger = v9.load_ledger(Path("/nonexistent/speaking-hook-ledger.json"))
        prev = None
        seen: set[str] = set()
        for day in range(1, 12):
            picked = sh.pick_speaking_hook(
                channel, seed=f"2026-12-{day:02d}|rotate|{channel}", ledger=ledger,
            )
            assert picked is not None
            if prev is not None:
                assert picked.name != prev, f"{channel} repeated {picked.name} on day {day}"
            seen.add(picked.name)
            prev = picked.name
            ledger = sh.record_speaking_hook(ledger, channel, picked.name)
        assert len(seen) >= 2, f"{channel} rotation too narrow: {sorted(seen)}"


def test_ledger_roundtrip_preserves_speaking_hook_history(tmp_path: Path) -> None:
    path = tmp_path / "ledger.json"
    ledger = v9.load_ledger(path)
    ledger = sh.record_speaking_hook(ledger, sh.CHANNEL_VG_COACH_ES, "talk_hook_vg_coach_live_es.mp4")
    v9.save_ledger(ledger, path)
    reloaded = v9.load_ledger(path)
    assert reloaded["used_speaking_hooks"][sh.CHANNEL_VG_COACH_ES] == [
        "talk_hook_vg_coach_live_es.mp4"
    ]
    nxt = sh.pick_speaking_hook(
        sh.CHANNEL_VG_COACH_ES, seed="2026-12-24|ledger", ledger=reloaded,
    )
    assert nxt is not None
    assert nxt.name != "talk_hook_vg_coach_live_es.mp4"


def test_resolve_speaking_channel_maps_pipelines() -> None:
    assert sh.resolve_speaking_channel(lang="en") == sh.CHANNEL_ANDREW_EN
    assert sh.resolve_speaking_channel(lang="es", pipeline="v12") == sh.CHANNEL_VG_COACH_ES
    assert sh.resolve_speaking_channel(lang="es", pipeline="v11") == sh.CHANNEL_VG_COACH_ES
    assert sh.resolve_speaking_channel(lang="es", scene="arrows") == sh.CHANNEL_VG_COACH_ES
    assert sh.resolve_speaking_channel(lang="es", scene="studio") == sh.CHANNEL_MERCADO930_ES
    assert sh.resolve_speaking_channel(lang="es", pipeline="shorts") == sh.CHANNEL_MERCADO930_ES


def test_v12_speaking_hook_copy_stays_spanish_compliant() -> None:
    for name in (
        "talk_hook_vg_coach_live_es.mp4",
        "talk_hook_vg_atm_confirm_es.mp4",
    ):
        script = v12.build_v12_mrbeast_script(win_rate=None)
        script["hook_voice"] = sh.speaking_hook_spec(name)["spoken"]
        ok, issues = v12.validate_v12_spanish_copy(v12.v12_full_script(script))
        assert ok, f"{name} failed v12 Spanish compliance: {issues}"
