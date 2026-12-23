#!/usr/bin/env python3
"""Tests for Fase 1: strict Coach Zuri win-rate extraction + RECAP 9:30 NY framing."""
import sys
import unittest
from pathlib import Path

AUTOMATION = Path(__file__).resolve().parents[1]
if str(AUTOMATION) not in sys.path:
    sys.path.insert(0, str(AUTOMATION))

import v9_highlights as v9  # noqa: E402
import v11_directors_cut as v11  # noqa: E402
import win_rate_extractor as wre  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "win_rate"


def fx(vid: str) -> Path:
    return FIX / f"{vid}.excerpt.vtt"


class RealVerbatimQuoteTests(unittest.TestCase):
    def test_or3_latest_class_record_92_7(self):
        r = wre.extract_win_rate(fx("Or3PKqruydQ"))
        self.assertIsNotNone(r)
        self.assertEqual(r["source_video_id"], "Or3PKqruydQ")
        self.assertEqual(r["value_pct"], "92.7")
        self.assertEqual(r["timestamp_hms"], "0:57:23")
        self.assertIn("my record right now", r["raw_quote"])
        self.assertIn("92.7%", r["raw_quote"])
        self.assertIn("over the last four years", r["raw_quote"])
        self.assertEqual(r["horizon_es"], "4 años")
        self.assertEqual(r["scoreboard_pill"], "CLASE COACH ZURI: 92,7%")
        self.assertEqual(r["display_badge"], "RECAP 9:30 NY")

    def test_or3_prefers_precise_figure_over_rounded_restatement(self):
        r = wre.extract_win_rate(fx("Or3PKqruydQ"))
        vals = [c["value_pct"] for c in r["candidates"]]
        self.assertIn("92", vals)  # "my record is 92%." at 0:57:29 is a real candidate
        self.assertEqual(r["value_pct"], "92.7")

    def test_t_aNY_accuracy_statement(self):
        r = wre.extract_win_rate(fx("T-aNYda-2-0"))
        self.assertIsNotNone(r)
        self.assertEqual(r["value_pct"], "92.7")
        self.assertIn("92.7% accurate over", r["raw_quote"])
        self.assertEqual(r["metric"], "accuracy")
        stamps = [c["timestamp_hms"] for c in r["candidates"]]
        self.assertIn("1:59:41", stamps)  # "I'm not 92.7% accurate for the past 4 years ... exact win rate"

    def test_hN9_accuracy_three_and_a_half_years(self):
        r = wre.extract_win_rate(fx("hN9eGpXQOIk"))
        self.assertIsNotNone(r)
        self.assertEqual(r["value_pct"], "92.7")
        self.assertEqual(r["timestamp_hms"], "0:31:43")
        self.assertEqual(r["horizon_es"], "3 años y medio")

    def test_highlight_clip_rounded_record(self):
        r = wre.extract_win_rate(fx("uoEznOQXQfI"))
        self.assertIsNotNone(r)
        self.assertEqual(r["value_pct"], "92")
        self.assertIn("record is 92%", r["raw_quote"])


class NegativeCaseTests(unittest.TestCase):
    def test_classes_without_explicit_win_rate_return_none(self):
        for vid in ("Xth6S98tqG4", "oAnKZunEQhw", "qVcM2U_6d8U"):
            with self.subTest(vid=vid):
                self.assertIsNone(wre.extract_win_rate(fx(vid)))

    def test_tool_and_arrow_accuracy_ratings_are_not_win_rates(self):
        self.assertIsNone(wre.extract_win_rate(fx("JpOwxtJNhKQ")))
        self.assertIsNone(wre.extract_win_rate(fx("Sg9voz-zGTA")))

    def test_synthetic_traps_return_none(self):
        traps = [
            "If you lose 1% you keep trading. Max 3% max in your day.",
            "I'm 100% out. I'm done.",
            "I'm 87% of the game done, guys.",
            "The market's going to pull back eight times out of 10.",
            "odds drop to 25%.",
            "I was showing them the percentages of TP1 being hit. It's in the 90%.",
            "She made 36% today.",
            "I have a 92% chance.",
            "Uh, 61 days is is the record. Yeah,",
            "Win rate is everything, guys.",
            "Hoy arriesgamos uno por ciento y el mercado subió 2%.",
        ]
        for t in traps:
            with self.subTest(t=t):
                self.assertIsNone(wre.extract_win_rate(t))

    def test_spanish_explicit_statement_is_supported(self):
        r = wre.extract_win_rate("Mi récord de efectividad es 88,5% en los últimos dos años.")
        self.assertIsNotNone(r)
        self.assertEqual(r["value_pct"], "88.5")


class AttributionComplianceTests(unittest.TestCase):
    def _all_real(self):
        return [wre.extract_win_rate(fx(v)) for v in ("Or3PKqruydQ", "T-aNYda-2-0", "hN9eGpXQOIk", "uoEznOQXQfI")]

    def test_attribution_is_transparent_and_compliant(self):
        for r in self._all_real():
            spoken = r["spoken_attribution"]
            low = spoken.lower()
            self.assertTrue(low.startswith("en la clase, coach zuri reportó"), spoken)
            ok, problems = wre.validate_attribution_copy(spoken)
            self.assertTrue(ok, problems)
            ok2, viol = v9.validate_honest_finance_copy(spoken, "es")
            self.assertTrue(ok2, viol)
            for bad in ("garantiz", "vas a ganar", "en bio", "guild", "quest", "raid", "gremio", "win rate"):
                self.assertNotIn(bad, low)

    def test_full_recap_script_is_spanish_honest_and_complete(self):
        r = wre.extract_win_rate(fx("Or3PKqruydQ"))
        s = v11.build_v11_recap_script(r, recap=True)
        full = v11.v11_full_script(s)
        low = full.lower()
        ok, viol = v9.validate_honest_finance_copy(full, "es")
        self.assertTrue(ok, viol)
        self.assertIn("en la clase, coach zuri reportó un récord de 92,7 por ciento", low)
        self.assertIn("en el perfil", low)
        self.assertNotIn("en bio", low)
        self.assertTrue(full.strip().endswith("Solo educativo."))
        self.assertEqual(low.count("solo educativo"), 1)
        for bad in ("guild", "quest", "raid", "gremio", "garantiz", "tienes que"):
            self.assertNotIn(bad, low)
        for expected in ("s p x", "u s treinta", "nas cien", "a t m", "v g", "retroceso", "uno por ciento"):
            self.assertIn(expected, low)
        self.assertLessEqual(len(full.split()), 95)

    def test_rejects_hand_made_win_rate_not_in_quote(self):
        fake = {
            "value_pct": "95",
            "raw_quote": "my record is 92%.",
            "spoken_attribution": "En la clase, Coach Zuri reportó un récord de 95 por ciento.",
            "scoreboard_pill": "CLASE COACH ZURI: 95%",
        }
        with self.assertRaises(ValueError):
            v11.build_v11_recap_script(fake, recap=True)


class RecapRenderingConfigTests(unittest.TestCase):
    def test_default_is_unchanged_approved_v11(self):
        s = v11.build_v11_recap_script(None, recap=False)
        self.assertEqual(s, dict(v11.V11_COMBO_SCRIPT_ES))
        self.assertNotIn("series_label", s)
        self.assertEqual(v11.OUTRO_TAIL_PAD_V11_S, 0.45)

    def test_recap_without_win_rate_keeps_copy_and_sets_badge(self):
        s = v11.build_v11_recap_script(None, recap=True)
        self.assertEqual(s["series_label"], "RECAP 9:30 NY")
        self.assertNotIn("win_rate_pill", s)
        for k in ("hook_voice", "part_a", "part_b", "risk_beat", "outro_voice"):
            self.assertEqual(s[k], v11.V11_COMBO_SCRIPT_ES[k])
        self.assertGreaterEqual(v11.OUTRO_TAIL_PAD_RECAP_V11_S, 0.40)

    def test_render_signature_is_backwards_compatible(self):
        import inspect
        sig = inspect.signature(v11.render_v11_directors_cut)
        for name in ("recap", "win_rate", "transcript_path", "source_video_id"):
            self.assertIn(name, sig.parameters)
            self.assertIsNot(sig.parameters[name].default, inspect.Parameter.empty)
        self.assertFalse(sig.parameters["recap"].default)
        self.assertIsNone(sig.parameters["transcript_path"].default)

    def test_pill_and_frame_render_without_error(self):
        from PIL import Image, ImageDraw
        r = wre.extract_win_rate(fx("Or3PKqruydQ"))
        s = v11.build_v11_recap_script(r, recap=True)
        img = Image.new("RGBA", (v11.VW, v11.VH), (0, 0, 0, 255))
        d = ImageDraw.Draw(img)
        v11._draw_win_rate_pill(d, s["win_rate_pill"], 500)
        # pill area must contain bright pixels (high contrast) after drawing
        crop = img.crop((200, 495, 880, 560)).convert("L")
        self.assertGreater(max(crop.tobytes()), 200)


if __name__ == "__main__":
    unittest.main()
