#!/usr/bin/env python3
"""Unit tests for automation/documentary_craft.py and its integration in studio_renderer & viral_clipping."""
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import documentary_craft as dc  # noqa: E402
import studio_renderer as sr  # noqa: E402
import viral_clipping as vc  # noqa: E402


class CubicBezierMotionTests(unittest.TestCase):
    def test_endpoints_and_monotonic_asymmetric_curve(self):
        self.assertEqual(dc.cubic_bezier_ease(0.0), 0.0)
        self.assertEqual(dc.cubic_bezier_ease(1.0), 1.0)
        self.assertEqual(dc.cubic_bezier_ease(-0.5), 0.0)
        self.assertEqual(dc.cubic_bezier_ease(1.5), 1.0)

        samples = [dc.cubic_bezier_ease(i / 40.0) for i in range(41)]
        for a, b in zip(samples, samples[1:]):
            self.assertLessEqual(a, b + 1e-6)
        # Signature documentary curve (0.82, 0, 0.3, 1) holds slightly at start then accelerates smoothly
        self.assertLess(dc.cubic_bezier_ease(0.15), 0.15)
        self.assertGreater(dc.cubic_bezier_ease(0.65), 0.70)
        # studio_renderer._ease_out delegates to the exact same curve
        self.assertAlmostEqual(sr._ease_out(0.5), dc.cubic_bezier_ease(0.5), places=6)


class SafeZoneGeometryTests(unittest.TestCase):
    def test_clamp_box_keeps_captions_inside_vertical_ui_safe_bounds(self):
        # Simulated caption dipping below y=1420 into TikTok/Shorts bottom UI
        x0, y0, x1, y1 = dc.clamp_box_to_safe_zone(40, 1360, 920, 140)
        self.assertTrue(dc.is_box_in_safe_zone(x0, y0, x1, y1))
        self.assertGreaterEqual(x0, dc.SAFE_X_MIN)
        self.assertLessEqual(x1, dc.SAFE_X_MAX)
        self.assertGreaterEqual(y0, dc.SAFE_Y_MIN)
        self.assertLessEqual(y1, dc.SAFE_Y_MAX)

    def test_safe_ass_margin_v_prevents_bottom_ui_collision(self):
        self.assertEqual(dc.safe_ass_margin_v(260), dc.SAFE_ASS_MIN_MARGIN_V)
        self.assertEqual(dc.safe_ass_margin_v(510), 510)


class EditorialHighlighterTests(unittest.TestCase):
    def test_trading_emphasis_words_detected_and_sweep_is_word_synced(self):
        for w in ("SPX", "NAS100", "US30", "ATM", "1%", "liquidez", "retroceso", "stop", "riesgo"):
            self.assertTrue(dc.is_highlight_word(w + ".", "es"), f"Expected ES highlight for {w}")
        for w in ("SPX", "NAS100", "US30", "ATM", "1%", "liquidity", "pullback", "stop", "risk"):
            self.assertTrue(dc.is_highlight_word(w + ",", "en"), f"Expected EN highlight for {w}")
        self.assertFalse(dc.is_highlight_word("cuando", "es"))
        self.assertFalse(dc.is_highlight_word("the", "en"))

        self.assertEqual(dc.highlighter_sweep_progress(0.5, 1.0, 1.4), 0.0)
        mid = dc.highlighter_sweep_progress(1.18, 1.0, 1.4)
        self.assertGreater(mid, 0.0)
        self.assertLess(mid, 1.0)
        self.assertAlmostEqual(dc.highlighter_sweep_progress(1.5, 1.0, 1.4), 1.0, places=5)


class VoiceFirstAlignmentTests(unittest.TestCase):
    def test_aligns_cues_to_real_word_boundaries_monotonically(self):
        cues = [
            (0.0, 2.0, "LA VELA GRANDE", 2),
            (2.0, 4.0, "LIMPIA STOPS.", 1),
            (4.0, 6.0, "ESPERA ZONA ATM.", 2),
        ]
        word_timings = [
            {"text": "La", "start": 0.10, "end": 0.25},
            {"text": "vela", "start": 0.26, "end": 0.52},
            {"text": "grande", "start": 0.53, "end": 0.90},
            {"text": "siempre", "start": 0.95, "end": 1.30},
            {"text": "limpia", "start": 1.35, "end": 1.75},
            {"text": "stops", "start": 1.76, "end": 2.20},
            {"text": "espera", "start": 2.50, "end": 2.95},
            {"text": "zona", "start": 2.96, "end": 3.30},
            {"text": "ATM", "start": 3.31, "end": 3.85},
        ]
        aligned = dc.align_cues_to_word_timings(cues, word_timings, audio_dur=4.2)
        self.assertEqual(len(aligned), 3)
        # First cue anchors around 0.10s, second around 1.35s, third around 2.50s
        self.assertAlmostEqual(aligned[0][0], 0.10, places=2)
        self.assertAlmostEqual(aligned[1][0], 1.35, places=2)
        self.assertAlmostEqual(aligned[2][0], 2.50, places=2)
        for prev, nxt in zip(aligned, aligned[1:]):
            self.assertLessEqual(prev[1], nxt[0] + 1e-6)

    def test_falls_back_proportionally_without_word_timings(self):
        cues = [(0.0, 5.0, "ONE", 0), (5.0, 10.0, "TWO", 0)]
        aligned = dc.align_cues_to_word_timings(cues, [], audio_dur=8.0)
        self.assertEqual(aligned[0][:2], (0.0, 4.0))
        self.assertEqual(aligned[1][:2], (4.0, 8.0))


class VoiceEnvelopeDuckingTests(unittest.TestCase):
    def test_ducks_during_active_speech_and_recovers_during_silence(self):
        sr_hz = 48000
        # 0.5s silence -> 1.0s active tone -> 1.0s silence
        t_tone = np.arange(sr_hz, dtype=np.float32) / sr_hz
        tone = 0.25 * np.sin(2.0 * np.pi * 220.0 * t_tone)
        mono = np.concatenate([np.zeros(sr_hz // 2, dtype=np.float32), tone, np.zeros(sr_hz, dtype=np.float32)])
        stereo = np.stack([mono, mono], axis=1)

        env = dc.compute_voice_ducking_gain(stereo, sr=sr_hz, duck_db=-6.0)
        self.assertEqual(env.shape, (stereo.shape[0], 1))
        # Quiet at start -> gain ~1.0
        self.assertGreater(float(np.mean(env[: int(0.3 * sr_hz)])), 0.95)
        # Active speech -> ducked near 10^(-6/20) ~= 0.501
        self.assertLess(float(np.mean(env[int(0.8 * sr_hz) : int(1.3 * sr_hz)])), 0.60)
        # Recovers cleanly during trailing silence
        self.assertGreater(float(np.mean(env[int(2.1 * sr_hz) :])), 0.85)


class DocumentaryArcScriptsTests(unittest.TestCase):
    def test_studio_paradox_episodes_pass_90_word_arc_and_language_rules(self):
        for lang, ep_id in (("es", "es_ep04_paradoja_apertura"), ("en", "en_ep04_open_paradox")):
            cfg = sr.get_studio_config(lang)
            ep = next(e for e in cfg["episodes"] if e["id"] == ep_id)
            spoken = " ".join(sc["text"] for sc in ep["scenes"])
            issues = dc.validate_documentary_arc(spoken, lang)
            self.assertEqual(issues, [], f"{ep_id} failed documentary arc check: {issues}")

    def test_viral_paradox_breakdown_scripts_pass_90_word_arc_and_copy_validation(self):
        for lang, sc_id in (("es", "es_paradoja_primera_vela"), ("en", "en_first_candle_paradox")):
            sc = next(s for s in vc.BREAKDOWN_SCRIPTS[lang] if s["id"] == sc_id)
            vc.validate_copy(sc["headline"], lang)
            vc.validate_copy(sc["spoken"], lang)
            issues = dc.validate_documentary_arc(sc["spoken"], lang)
            self.assertEqual(issues, [], f"{sc_id} failed documentary arc check: {issues}")


if __name__ == "__main__":
    unittest.main()
