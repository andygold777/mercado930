"""Unit tests for v12_mrbeast_cut.py (standalone MrBeast-style retention Short)."""
from __future__ import annotations

import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from PIL import Image, ImageDraw

import v12_mrbeast_cut as v12
import win_rate_extractor as wre

FIXTURE_OR3 = Path(__file__).parent / "fixtures" / "win_rate" / "Or3PKqruydQ.excerpt.vtt"


def test_base_script_spanish_compliance_and_no_bot_mention() -> None:
    script = v12.build_v12_mrbeast_script(win_rate=None)
    full = v12.v12_full_script(script)
    ok, issues = v12.validate_v12_spanish_copy(full)
    assert ok, f"Base v12 script failed compliance: {issues}"
    assert script["recap_badge"] == "RECAP 9:30 NY"
    assert script["win_rate"] is None
    assert script["win_rate_pill"] is None
    assert "en el perfil" in full.lower()
    assert "en bio" not in full.lower()
    assert "solo educativo" in full.lower()
    assert "bot" not in full.lower()
    assert "$100" not in full


def test_attributed_win_rate_from_or3_transcript() -> None:
    wr = wre.extract_win_rate(FIXTURE_OR3, source_video_id="Or3PKqruydQ")
    assert wr is not None
    assert wr["value_pct"] == "92.7"
    script = v12.build_v12_mrbeast_script(win_rate=wr)
    full = v12.v12_full_script(script)
    ok, issues = v12.validate_v12_spanish_copy(full)
    assert ok, f"Attributed v12 script failed compliance: {issues}"
    assert script["win_rate_pill"] == "CLASE COACH ZURI: 92,7%"
    assert "92,7" in script["part_a"]
    assert "coach zuri reportó" in script["part_a"].lower()


def test_rejects_fabricated_win_rate() -> None:
    fake = {
        "value_pct": "99.9",
        "scoreboard_pill": "CLASE COACH ZURI: 99,9%",
        "spoken_attribution": "En la clase, Coach Zuri reportó un récord de 99,9 por ciento.",
        "raw_quote": "we traded SPX today with 1% risk",
    }
    with pytest.raises(ValueError, match="verbatim"):
        v12.build_v12_mrbeast_script(win_rate=fake)


def test_validator_rejects_english_leaks_rpg_and_bot_challenge() -> None:
    bad_samples = [
        "Este setup tiene buen pullback. Calculadora gratis en el perfil. Solo educativo.",
        "Únete a la Guild del trading. Calculadora gratis en el perfil. Solo educativo.",
        "Link en bio para más. Solo educativo.",
        "Reto del bot con $100 en vivo. Calculadora gratis en el perfil. Solo educativo.",
    ]
    for sample in bad_samples:
        ok, _ = v12.validate_v12_spanish_copy(sample)
        assert not ok, f"Expected validator to reject: {sample}"


def test_timeline_stays_in_25_to_29s_target_with_clean_tail() -> None:
    tl = v12.plan_v12_timeline(
        {"hook": 3.4, "part_a": 6.8, "part_b": 4.9, "risk": 4.2, "outro": 4.4},
        xfade_d=v12.XFADE_V12_S,
        breath_gap=v12.BREATH_GAP_V12_S,
        tail_pad=v12.OUTRO_TAIL_PAD_V12_S,
    )
    total = sum(tl["seg_durs"]) - 4 * v12.XFADE_V12_S
    assert 24.5 <= total <= 29.0, f"Unexpected v12 timeline duration: {total:.2f}s"
    assert tl["slots"]["hook"] >= 0.05
    assert tl["ends"]["outro"] <= total - v12.OUTRO_TAIL_PAD_V12_S + 0.05


def test_synthesized_sfx_wavs_are_valid_48k_stereo(tmp_path: Path) -> None:
    for fn, name in [
        (v12.make_clock_tick_wav, "tick.wav"),
        (v12.make_muted_thud_wav, "thud.wav"),
        (v12.make_confirm_chime_wav, "chime.wav"),
    ]:
        p = fn(tmp_path / name)
        assert p.exists() and p.stat().st_size > 1000
        with wave.open(str(p), "rb") as wf:
            assert wf.getnchannels() == 2
            assert wf.getframerate() == 48000
            assert wf.getnframes() > 0


def test_hud_and_step_tracker_render_cleanly_within_safe_zone() -> None:
    img = Image.new("RGBA", (v12.VW, v12.VH), (7, 11, 18, 255))
    d = ImageDraw.Draw(img)
    v12._draw_top_hud(d, "RECAP 9:30 NY", "CLASE COACH ZURI: 92,7%")
    v12._draw_step_tracker(d, completed_steps=2, active_step=3, pulse_t=1.2)
    px = img.getpixel((980, 180))
    assert px == (7, 11, 18, 255), f"HUD bled into right UI safe zone: {px}"
