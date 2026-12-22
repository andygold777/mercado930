#!/usr/bin/env python3
"""Regression tests for the v10 Spanish glitch fixes:
- calmer ES per-beat vocal pacing (EN unchanged)
- no "en bio" / "en la bio" in Spanish copy (reads as "envio" / "vio" in es-MX TTS)
- >=0.25s breathing silence between major voice beats, xfades inside that silence
- no stray B-roll bridge between Chart A and Chart B; rule flash cards >= 1.5s
- outro tail padding so the final word is never chopped
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import shorts_engine as se  # noqa: E402
import v9_renderer as vr  # noqa: E402

AUTOMATION = Path(__file__).resolve().parents[1]


class V10SpanishPacingTests(unittest.TestCase):
    def test_english_rates_unchanged(self):
        self.assertEqual(
            vr.voice_rates_for_lang("en"),
            {"hook": "+9%", "part_a": "+3%", "part_b": "+3%", "risk": "-2%", "outro": "+6%"},
        )

    def test_spanish_rates_are_calmer_than_english(self):
        es = vr.voice_rates_for_lang("es")
        en = vr.voice_rates_for_lang("en")
        pct = lambda r: int(r.replace("%", ""))
        self.assertEqual(set(es), set(en))
        for beat in es:
            self.assertLess(pct(es[beat]), pct(en[beat]), beat)
            self.assertLessEqual(pct(es[beat]), 1, beat)
            self.assertGreaterEqual(pct(es[beat]), -6, beat)


class V10SpanishBioWordingTests(unittest.TestCase):
    def test_no_en_bio_in_spanish_teaching_scripts(self):
        for topic, langs in vr.TOPIC_TEACHING_SCRIPTS.items():
            blob = repr(langs["es"]).lower()
            self.assertNotRegex(blob, r"\ben (la )?bio\b", topic)
            self.assertIn("en el perfil", langs["es"]["outro_voice"], topic)

    def test_no_en_bio_in_spanish_engine_copy(self):
        for name in ("shorts_engine.py", "v9_renderer.py", "v9_highlights.py"):
            text = (AUTOMATION / name).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"\ben (la )?bio\b", text, re.IGNORECASE), name)
        self.assertNotIn("en bio", se.FOOTER_ES.lower())


class V10TimelineTests(unittest.TestCase):
    BEATS = {"hook": 5.36, "part_a": 11.26, "part_b": 8.07, "risk": 6.79, "outro": 5.94}

    def test_breathing_gap_between_major_beats(self):
        tl = vr.plan_v10_timeline(self.BEATS)
        order = ["hook", "part_a", "part_b", "risk", "outro"]
        for a, b in zip(order, order[1:]):
            gap = tl["slots"][b] - tl["ends"][a]
            self.assertGreaterEqual(gap, 0.25 - 1e-6, f"{a}->{b}")
            self.assertLessEqual(gap, 0.40 + 1e-6, f"{a}->{b}")

    def test_xfades_land_inside_breathing_silence(self):
        tl = vr.plan_v10_timeline(self.BEATS)
        order = ["hook", "part_a", "part_b", "risk", "outro"]
        xf = tl["xfade_d"]
        self.assertAlmostEqual(xf, 0.22, delta=0.005)
        for off, a, b in zip(tl["offsets"], order, order[1:]):
            self.assertGreaterEqual(off, tl["ends"][a] - 1e-6)
            self.assertLessEqual(off + xf, tl["slots"][b] + 1.0 / 30 + 1e-6)

    def test_five_scenes_no_bridge_and_outro_tail(self):
        tl = vr.plan_v10_timeline(self.BEATS)
        self.assertEqual(len(tl["seg_durs"]), 5)
        # reconstructed xfade total equals planned total
        total = sum(tl["seg_durs"]) - tl["xfade_d"] * 4
        self.assertAlmostEqual(total, tl["total"], delta=0.07)
        tail = tl["total"] - tl["ends"]["outro"]
        self.assertGreaterEqual(tail, 0.30 - 1e-6)
        self.assertLessEqual(tail, 0.45 + 1e-6)

    def test_rule_flash_card_holds_at_least_1_5s(self):
        self.assertGreaterEqual(vr.RULE_FLASH_CARD_V10_S - vr.XFADE_V10_S, 1.5)
        self.assertLessEqual(vr.RULE_FLASH_CARD_V10_S - vr.XFADE_V10_S, 1.8)

    def test_no_bridge_broll_segment_in_renderer(self):
        src = (AUTOMATION / "v9_renderer.py").read_text(encoding="utf-8")
        self.assertNotIn("seg3_v10_cut1.mp4", src)
        self.assertEqual(vr.RISK_BROLL_V10, "hf_candlestick_momentum.mp4")
        self.assertEqual(vr.OUTRO_BROLL_V10, "hf_trader_charts_focus.mp4")


if __name__ == "__main__":
    unittest.main()
