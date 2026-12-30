import datetime as dt
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import conversion_upgrade as cu
import zuri_live_clipper as zlc

REPO = Path(__file__).resolve().parents[2]
AVATARS = REPO / "assets" / "avatars"

NEW_TEN_IDS = (
    "live_candle_close_discipline",
    "live_atm_vs_vg_pending",
    "live_micro_demo_lot_sizing",
    "live_pullback_gray_line",
    "live_spx_vg_pair_odds",
    "live_nas_wide_pullback_lots",
    "live_trap_day_skip_wait",
    "live_spx_timer_pullback_buy",
    "live_us30_big_pullback_small_first",
    "live_vg_boxes_average_risk",
)


class EnLipsyncAndExpandedPoolTests(unittest.TestCase):
    def test_en_muse_intro_and_outro_exist_and_have_video_and_audio(self):
        intro = cu.resolve_cached_intro_hook_clip("discipline", "en", avatars_dir=AVATARS)
        outro = cu.resolve_cached_cta_outro_clip("calculator", "en", avatars_dir=AVATARS)
        self.assertIsNotNone(intro)
        self.assertIsNotNone(outro)
        self.assertEqual(intro.name, "intro_hook_discipline_b02_en.mp4")
        self.assertEqual(outro.name, "outro_cta_calculator_b04_en.mp4")
        for media in (intro, outro):
            info = zlc.probe_streams(media)
            self.assertTrue(info["has_video"] and info["has_audio"], f"Missing stream in {media}")
            self.assertGreaterEqual(info["duration"], 4.5)

    def test_en_conversion_package_uses_cached_lipsync_intro_and_aligned_cta_every_weekday(self):
        manifest = json.loads((REPO / "automation" / "zuri_clip_pool.json").read_text(encoding="utf-8"))
        clips = {c["id"]: c for c in manifest["live_stream_clips"]}
        clip = clips["live_candle_close_discipline"]
        # Check Mon..Fri: EN should always align CTA with the cached EN lip-synced outro when no override is given
        for day_offset in range(5):
            when = dt.date(2026, 12, 28) + dt.timedelta(days=day_offset)
            pkg = cu.build_conversion_package(
                lang="en", zuri_clip=clip, when=when, avatars_dir=AVATARS,
            )
            self.assertEqual(pkg["intro_variant"]["file"], "intro_hook_discipline_b02_en.mp4")
            self.assertIsNotNone(pkg["intro_variant"]["path"])
            self.assertEqual(pkg["outro_variant"]["file"], "outro_cta_calculator_b04_en.mp4")
            self.assertIsNotNone(pkg["outro_variant"]["path"])
            self.assertEqual(pkg["cta"]["id"], "calculator")
            self.assertIn("1% calculator", pkg["cta"]["spoken_cta"].lower())

    def test_ten_new_six_panel_clips_are_valid_grounded_and_semantically_matched(self):
        manifest = json.loads((REPO / "automation" / "zuri_clip_pool.json").read_text(encoding="utf-8"))
        clips = {c["id"]: c for c in manifest["live_stream_clips"]}
        for cid in NEW_TEN_IDS:
            with self.subTest(clip=cid):
                self.assertIn(cid, clips)
                c = clips[cid]
                self.assertEqual(c["layout"], "six_panel_split")
                self.assertTrue(c["transcript_verified"])
                self.assertFalse(zlc.has_burned_english_text(c))
                dur = float(c["end_s"]) - float(c["start_s"])
                self.assertGreaterEqual(dur, 32.0)
                self.assertLessEqual(dur, 45.5)
                self.assertTrue(c["cues_en"] and c["cues_es"])
                cu.check_language_separation(c["headline_es"], "es")
                cu.check_language_separation(c["headline_en"], "en")
                for cue in c["cues_es"]:
                    cu.check_language_separation(cue[2], "es")
                for cue in c["cues_en"]:
                    cu.check_language_separation(cue[2], "en")
                for lang in ("es", "en"):
                    lesson = cu.extract_clip_lesson(c, lang)
                    self.assertTrue(lesson.get("rule_text") or lesson.get("rule_id"), f"Empty lesson rule for {cid} ({lang})")
                    intro = cu.select_semantically_matched_intro(
                        c, lang, dt.date(2026, 12, 30), avatars_dir=AVATARS,
                        preferred_category=lesson["intro_category"],
                    )
                    self.assertTrue(intro["file"])

    def test_workflow_downloads_all_ten_new_release_assets_preserving_bundled(self):
        wf = (REPO / ".github" / "workflows" / "shorts-autopost.yml").read_text(encoding="utf-8")
        manifest = json.loads((REPO / "automation" / "zuri_clip_pool.json").read_text(encoding="utf-8"))
        clips = {c["id"]: c for c in manifest["live_stream_clips"]}
        for cid in NEW_TEN_IDS:
            fname = Path(clips[cid]["fallback_video"]).name
            if clips[cid].get("prefer_fallback_video"):
                self.assertIn(f'"{fname}"', wf)
            else:
                self.assertIn(f'download_asset "{fname}" "assets/class_clips" 1000000 true', wf)


if __name__ == "__main__":
    unittest.main()
