#!/usr/bin/env python3
"""Unit tests for the OpusClip-style Multi-Clip Engine (automation/multiclip_engine.py)."""
from __future__ import annotations

import datetime as dt
import subprocess
import sys
from pathlib import Path

import pytest

AUTOMATION_DIR = Path(__file__).resolve().parents[1]
if str(AUTOMATION_DIR) not in sys.path:
    sys.path.insert(0, str(AUTOMATION_DIR))

import conversion_upgrade as cu  # noqa: E402
import multiclip_engine as mc  # noqa: E402


def _make_synthetic_words(num_blocks: int = 8, block_dur_s: float = 48.0) -> list[dict]:
    """Generate a realistic multi-topic Coach Zuri live transcript with clear sentence boundaries."""
    scripts = [
        (
            "Stop entering SPX just because one candle looks green. "
            "Why do most traders blow their account at market open? "
            "Because they never wait for confirmation on NAS100 or US30! "
            "Look at the 1 minute chart right here: when SPX breaks high, you pair it with NAS100 so both confirm direction. "
            "If you don't wait for the pullback and timer close, the market traps you every single time. "
            "Protect your capital, keep risk at 1%, and wait for the clean arrow confirmation."
        ),
        (
            "Never risk an arm and a leg on a tiny range! "
            "Look at US30 on the 3 minute chart right now. "
            "When the range is tight, you stay patient and protect your account instead of forcing a trade. "
            "That's why discipline beats chasing every candle on the screen. "
            "Size your stop loss before you click so one loss never hurts your account. "
            "Wait for the real breakout and retest before you touch the buy button."
        ),
        (
            "Do you know why impatient traders lose money on the first candle? "
            "Because they chase the wick before the timer paints! "
            "Watch NAS100 on the 1 minute chart: wait for the candle close and pullback into the zone. "
            "When both SPX and NAS100 align in the same direction, your entry is clean and your stop is tight. "
            "That is how you trade with discipline and survive in this ruthless market. "
            "Stick to your plan and never chase price."
        ),
        (
            "Listen closely: the market does not care about your feelings. "
            "Look at the SPX and US30 arrows right here on the live chart! "
            "If you overtrade after one win, greed will take your profit right back. "
            "Get your clean setup, respect your 1% risk rule, and protect your account. "
            "Waiting for confirmation on two indices is the easiest way to avoid fake breakouts. "
            "Stay disciplined and follow the exact rule every day."
        ),
    ]
    words: list[dict] = []
    t = 40.0
    for b in range(num_blocks):
        txt = scripts[b % len(scripts)]
        toks = txt.split()
        step = block_dur_s / max(1, len(toks))
        for tok in toks:
            words.append({"start": round(t, 3), "end": round(t + step * 0.85, 3), "word": tok})
            t += step
        # Add 20s gap between distinct teaching blocks
        t += 20.0
    return words


def test_parse_youtube_vtt_words_handles_rolling_tags_and_noise(tmp_path: Path):
    vtt = tmp_path / "sample.en.vtt"
    vtt.write_text(
        "WEBVTT\nKind: captions\nLanguage: en\n\n"
        "00:00:01.000 --> 00:00:03.500\n"
        "&gt;&gt; Stop<00:00:01.400><c> chasing</c><00:00:01.900><c> [music]</c><00:00:02.200><c> SPX</c><00:00:02.800><c> candles.</c>\n\n"
        "00:00:03.500 --> 00:00:03.510\n"
        "Stop chasing [music] SPX candles.\n\n"
        "00:00:04.000 --> 00:00:06.200\n"
        "Wait for [gasps] NAS100 confirmation.\n",
        encoding="utf-8",
    )
    words = mc.parse_youtube_vtt_words(vtt)
    joined = " ".join(w["word"] for w in words)
    assert "Stop" in joined
    assert "SPX" in joined
    assert "NAS100" in joined
    assert "[music]" not in joined
    assert "[gasps]" not in joined
    assert ">>" not in joined
    assert "&gt;" not in joined


def test_find_viral_moments_selects_3_to_9_non_overlapping_and_rotates_templates():
    words = _make_synthetic_words(num_blocks=6, block_dur_s=46.0)
    moments = mc.find_viral_moments(words, video_id="test123", min_clips=3, max_clips=6)
    assert 3 <= len(moments) <= 6

    # Verify non-overlapping, duration 40-55s (Rank #1 body <= 43s so total < 60s), and clean boundaries
    for i, m in enumerate(moments):
        assert m["rank"] == i + 1
        assert m["series_badge"] == f"PARTE {i + 1}/{len(moments)}"
        assert m["score"] > 0
        assert set(m["score_breakdown"].keys()) == {"hook", "teachable", "boundary", "energy", "chart"}
        if m["render_mode"] == "host_zuri_clip":
            assert 32.0 <= m["duration_s"] <= 44.0
            assert m["intro_match"] is not None
            assert Path(m["intro_match"]["path"]).name not in cu.EXCLUDED_AVATAR_CLIPS
        else:
            assert 40.0 <= m["duration_s"] <= 55.0
            assert m["render_mode"] == "zuri_pip_series"

    # Non-overlapping check
    by_time = sorted(moments, key=lambda x: x["start_s"])
    for a, b in zip(by_time, by_time[1:]):
        assert a["end_s"] < b["start_s"]

    # First clip is host_zuri_clip; all subsequent clips are zuri_pip_series (no repeated spoken intros)
    assert moments[0]["render_mode"] == "host_zuri_clip"
    for m in moments[1:]:
        assert m["render_mode"] == "zuri_pip_series"

    # Visual templates rotate across consecutive clips
    tpl_ids = [m["template"]["id"] for m in moments[:5]]
    assert len(set(tpl_ids)) == len(tpl_ids)


def test_spanish_compliance_scrubbing_and_teasers():
    raw = "Don't chase the breakout candle on SPX, check link in bio for your trade!"
    cleaned = mc.translate_en_to_es(raw, use_network=False)
    assert "SPX" in cleaned
    assert "en bio" not in cleaned.lower()
    assert "in bio" not in cleaned.lower()
    cu.check_language_separation(cleaned, "es")

    clips = [
        {"hook_es": "NO ENTRES SIN CONFIRMACIÓN EN SPX"},
        {"hook_es": "PROTEGE TU CUENTA CON 1% DE RIESGO"},
        {"hook_es": "ESPERA EL RETROCESO EN NAS100"},
    ]
    t0 = mc.derive_next_teaser(clips, 0)
    t2 = mc.derive_next_teaser(clips, 2)
    assert "PARTE 2/3" in t0
    assert "EN EL PERFIL" in t2
    cu.check_language_separation(t0, "es")
    cu.check_language_separation(t2, "es")


def test_build_multiclip_ass_and_overlays(tmp_path: Path):
    cues = [
        {
            "start": 0.0,
            "end": 2.4,
            "text_en": "Wait for SPX confirmation",
            "text_es": "Espera confirmación en SPX",
            "words_es": [
                {"start": 0.0, "end": 0.6, "word": "Espera"},
                {"start": 0.6, "end": 1.4, "word": "confirmación"},
                {"start": 1.4, "end": 1.8, "word": "en"},
                {"start": 1.8, "end": 2.4, "word": "SPX"},
            ],
        }
    ]
    tpl = mc.VISUAL_TEMPLATES[0]
    ass_path = mc.build_multiclip_ass(cues, tmp_path / "test.ass", template=tpl, max_end_s=45.0)
    ass_text = ass_path.read_text(encoding="utf-8")
    assert "Dialogue:" in ass_text
    assert "SPX" in ass_text
    assert r"\fscx110" in ass_text

    frame_png = mc.render_multiclip_frame_overlay(
        headline="NO PERSIGAS LA PRIMERA VELA",
        series_badge="PARTE 2/5",
        top_label="SPX500 · 1M EN VIVO",
        bottom_label="NAS100 · 1M EN VIVO",
        rule_card="REGLA: Espera confirmación antes de entrar.",
        template=tpl,
        out_png=tmp_path / "frame.png",
    )
    hook_png = mc.render_hook_flash_png("NO PERSIGAS LA PRIMERA VELA", "PARTE 2/5", tpl, tmp_path / "hook.png")
    teaser_png = mc.render_end_teaser_png("SIGUIENTE · PARTE 3/5: CONTROLA EL RIESGO", "Solo educativo. · Enlace en el perfil", tpl, tmp_path / "teaser.png")
    assert frame_png.is_file() and frame_png.stat().st_size > 1000
    assert hook_png.is_file() and hook_png.stat().st_size > 1000
    assert teaser_png.is_file() and teaser_png.stat().st_size > 1000


def test_infer_panels_matches_mentioned_tickers():
    assert mc.infer_panels_for_text("Watch SPX and NAS100 together") == ("spx_1m", "nas_1m")
    assert mc.infer_panels_for_text("Look at US30 breaking the high") == ("us30_1m", "us30_3m")
    assert mc.infer_panels_for_text("SPX and US30 are aligned") == ("spx_1m", "us30_1m")
