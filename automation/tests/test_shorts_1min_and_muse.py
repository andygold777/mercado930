"""Tests for 40-55s (<60s) vertical Shorts expansion and Higgsfield Muse / Nano Banana defaults."""
from __future__ import annotations

import inspect
import sys
import unittest
from pathlib import Path

AUTOMATION_DIR = Path(__file__).resolve().parents[1]
if str(AUTOMATION_DIR) not in sys.path:
    sys.path.insert(0, str(AUTOMATION_DIR))

import documentary_craft as dc
import lipsync_hook as lh
import viral_clipping as vc


class HiggsfieldUnlimitedDefaultsTests(unittest.TestCase):
    def test_higgsfield_default_models_are_muse_video_and_nano_banana_photo(self):
        self.assertEqual(lh.HIGGSFIELD_VIDEO_MODEL, "muse_video_2_0")
        self.assertTrue(lh.HIGGSFIELD_VIDEO_UNLIMITED)
        self.assertEqual(lh.HIGGSFIELD_PHOTO_MODEL, "nano_banana")
        self.assertTrue(lh.HIGGSFIELD_PHOTO_UNLIMITED)

        src = inspect.getsource(lh.generate_lipsync_hook_via_api)
        self.assertIn("HIGGSFIELD_VIDEO_MODEL", src)
        self.assertIn("use_free_gens", src)
        self.assertNotIn('"intone"', src)


class ShortsOneMinuteExpansionTests(unittest.TestCase):
    def test_target_duration_constants_strictly_under_60s(self):
        self.assertGreaterEqual(vc.SHORT_TARGET_MIN_S, 35.0)
        self.assertLessEqual(vc.SHORT_TARGET_MAX_S, 59.0)
        self.assertLess(vc.SHORT_TARGET_MAX_S, 60.0)

    def test_all_breakdown_scripts_expanded_for_40_to_55s_and_pass_documentary_arc(self):
        for lang in ("es", "en"):
            scripts = vc.BREAKDOWN_SCRIPTS[lang]
            self.assertGreaterEqual(len(scripts), 6)
            for sc in scripts:
                vc.validate_copy(sc["headline"], lang)
                vc.validate_copy(sc["spoken"], lang)
                issues = dc.validate_documentary_arc(sc["spoken"], lang)
                self.assertEqual(issues, [], f"{sc['id']} failed documentary arc: {issues}")

                words = dc.WORD_TOKEN_RE.findall(sc["spoken"])
                self.assertGreaterEqual(
                    len(words), 95, f"{sc['id']} too short for 40-55s Short ({len(words)} words)"
                )
                self.assertLessEqual(
                    len(words), 160, f"{sc['id']} too long for <60s Short ({len(words)} words)"
                )

                # First sentence must fit cleanly in the 3.8-6.0s opening VG blazer hook
                first_sent, rest = lh.split_first_sentence(sc["spoken"])
                first_words = dc.WORD_TOKEN_RE.findall(first_sent)
                self.assertGreaterEqual(len(first_words), 8, f"{sc['id']} first sentence too short")
                self.assertLessEqual(len(first_words), 24, f"{sc['id']} first sentence too long")
                self.assertTrue(rest.strip(), f"{sc['id']} missing body after first sentence")

                if lang == "es":
                    self.assertNotIn("en bio", sc["spoken"].lower())

    def test_viral_render_uses_one_minute_cap_not_17_or_20s_cap(self):
        src = inspect.getsource(vc.render_viral_short)
        self.assertIn("SHORT_TARGET_MAX_S", src)
        self.assertNotIn("min(20.0, float(zuri_clip", src)
        self.assertNotIn("min(17.0, rest_tts_dur", src)
        self.assertNotIn("min(21.5, tts_dur", src)


if __name__ == "__main__":
    unittest.main()
