#!/usr/bin/env python3
"""Unit tests for v11 Director's Cut Spanish Short upgrades."""
import sys
import tempfile
import unittest
import wave
from pathlib import Path

AUTOMATION = Path(__file__).resolve().parents[1]
if str(AUTOMATION) not in sys.path:
    sys.path.insert(0, str(AUTOMATION))

import v9_highlights as v9  # noqa: E402
import v11_directors_cut as v11  # noqa: E402


class V11DirectorsCutTests(unittest.TestCase):
    def test_ending_is_complete_and_never_cut_off_loop(self):
        outro = v11.V11_COMBO_SCRIPT_ES["outro_voice"]
        self.assertNotIn("tienes que", outro.lower())
        self.assertNotIn("en bio", outro.lower())
        self.assertIn("en el perfil", outro.lower())
        self.assertTrue(outro.strip().endswith("."), outro)
        self.assertAlmostEqual(v11.OUTRO_TAIL_PAD_V11_S, 0.45, delta=0.01)

    def test_script_is_tight_honest_and_explains_exact_combo(self):
        s = v11.V11_COMBO_SCRIPT_ES
        full = " ".join([s["hook_voice"], s["part_a"], s["part_b"], s["risk_beat"], s["outro_voice"]])
        ok, violations = v9.validate_honest_finance_copy(full, "es")
        self.assertTrue(ok, f"Honesty check failed: {violations}")
        words = full.split()
        self.assertGreaterEqual(len(words), 65)
        self.assertLessEqual(len(words), 95)
        low = full.lower()
        for expected in ("s p x", "u s treinta", "nas cien", "a t m", "v g", "retroceso", "uno por ciento"):
            self.assertIn(expected, low)

    def test_v11_timeline_breathing_gaps_and_045s_tail(self):
        beats = {"hook": 3.2, "part_a": 7.6, "part_b": 6.4, "risk": 4.2, "outro": 4.4}
        tl = v11.plan_v11_timeline(beats)
        order = ["hook", "part_a", "part_b", "risk", "outro"]
        for a, b in zip(order, order[1:]):
            gap = tl["slots"][b] - tl["ends"][a]
            self.assertGreaterEqual(gap, 0.25 - 1e-6)
            self.assertLessEqual(gap, 0.35 + 1e-6)
        tail = tl["total"] - tl["ends"]["outro"]
        self.assertGreaterEqual(tail, 0.40 - 1e-6)
        self.assertLessEqual(tail, 0.50 + 1e-6)
        self.assertEqual(len(tl["seg_durs"]), 5)

    def test_confirm_chime_wav_is_valid_stereo_48k(self):
        with tempfile.TemporaryDirectory() as td:
            p = v11.make_confirm_chime_wav(Path(td) / "chime.wav")
            self.assertTrue(p.exists())
            with wave.open(str(p), "rb") as wf:
                self.assertEqual(wf.getnchannels(), 2)
                self.assertEqual(wf.getframerate(), 48000)
                self.assertGreater(wf.getnframes(), 15000)


if __name__ == "__main__":
    unittest.main()
