import datetime as dt
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE.parent))

import conversion_upgrade as cu
import lesson_window as lw
import zuri_live_clipper as zlc


class EnglishShortFixesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.clips = {
            c["id"]: c
            for c in json.loads((REPO / "automation/zuri_clip_pool.json").read_text(encoding="utf-8"))["live_stream_clips"]
        }

    def test_spoken_and_on_screen_cta_match_per_language(self):
        clip = self.clips["live_nas_atm_risk_pullback"]
        pool = {"es": cu.OUTRO_CLIP_POOL, "en": cu.OUTRO_CLIP_POOL_EN}
        for lang in ("es", "en"):
            for offset in range(7):
                day = dt.date(2026, 12, 28) + dt.timedelta(days=offset)
                with tempfile.TemporaryDirectory() as td, self.subTest(lang=lang, day=day):
                    pkg = cu.build_conversion_package(
                        lang=lang, zuri_clip=clip, when=day,
                        freshness_history_path=Path(td) / "history.json",
                    )
                    cta = pkg["cta"]
                    outro = pkg["outro_variant"]
                    spoken = cta["spoken_cta"]
                    self.assertEqual(spoken, outro["spoken"])
                    cached = next(v for v in pool[lang][cta["id"]] if v["file"] == outro["file"])
                    actual_variant = cached.get("spoken_es") if lang == "es" else cached.get("spoken_en")
                    self.assertEqual(spoken, actual_variant)
                    cu.assert_cta_matches(cta, spoken, lang)
                    if lang == "en":
                        self.assertEqual(cta["id"], "calculator")
                        self.assertEqual(spoken, "Size your lot before you enter. Grab the free 1% calculator, link in profile.")
                        self.assertEqual(cta["headline"], "FREE 1% CALCULATOR")
                        self.assertEqual(cta["pill"], "SIZE YOUR LOT BEFORE YOU ENTER · LINK IN PROFILE")
                        link = "https://207-246-95-46.sslip.io/go/calc_en?src=tiktok&utm_source=tiktok&utm_medium=caption&utm_campaign=daily_short"
                        self.assertIn(link, cta["caption_cta"])
                        self.assertEqual(cta["deeplink"], link)
                        self.assertNotIn("mercado930_bot", json.dumps(cta))
                        self.assertNotIn("en el perfil", json.dumps(cta, ensure_ascii=False).lower())
                    else:
                        self.assertEqual(cta["id"], cu.WEEKDAY_CTA_SCHEDULE[day.weekday()])
                        self.assertIn("en el perfil", cta["pill"].lower())
                        self.assertIn("@mercado930_bot", cta["pill"])

    def test_cta_guard_rejects_mismatch_and_en_ignores_unrecorded_override(self):
        day = dt.date(2026, 12, 31)
        for override in ("telegram", "vg_crucial", "calculator"):
            cta = cu.select_cta_for_date("en", day, override=override)
            self.assertEqual(cta["id"], "calculator")
        cta = cu.select_cta_for_date("en", day)
        with self.assertRaises(RuntimeError):
            cu.assert_cta_matches(cta, "Join the daily market updates on Telegram. Link in profile.", "en")
        bad = dict(cta, pill="MESSAGE RISK TO @mercado930_bot · IN PROFILE")
        with self.assertRaises(RuntimeError):
            cu.assert_cta_matches(bad, cta["spoken_cta"], "en")
        es = cu.select_cta_for_date("es", day)
        self.assertEqual(es["id"], "telegram")
        with self.assertRaises(RuntimeError):
            cu.assert_cta_matches(es, "Llévate la calculadora del uno por ciento gratis.", "es")

    def test_all_live_windows_have_lesson_start_and_full_end(self):
        for cid, c in self.clips.items():
            with self.subTest(clip=cid):
                self.assertIn("lesson_start_s", c)
                self.assertTrue(c.get("lesson_anchor"))
                start = float(c["lesson_start_s"])
                duration = float(c["end_s"]) - float(c["start_s"])
                self.assertGreaterEqual(start, 0)
                self.assertGreaterEqual(duration - start, 32.0)
                remaining = lw.shift_cues(c["cues_en"], start)
                self.assertTrue(remaining)
                self.assertTrue(str(remaining[-1][2]).rstrip().endswith((".", "?", "!")))
                # A cut must not leave a caption beginning before the lesson.
                for key in ("cues_en", "cues_es"):
                    for cue in c[key]:
                        self.assertFalse(
                            float(cue[0]) < start - 0.25 < start < float(cue[1]) - 0.35
                            and float(cue[0]) + 0.25 < start,
                            f"{cid} {key} caption crosses lesson start: {cue}",
                        )
                for text in [c["headline_en"]] + [q[2] for q in c["cues_en"]]:
                    cu.check_language_separation(text, "en")

    def test_lesson_cut_uses_word_timestamps_and_shifts_both_languages(self):
        words = [
            {"start": 0.0, "end": 0.8, "word": "Uh,"},
            {"start": 0.8, "end": 2.0, "word": "hello."},
            {"start": 17.42, "end": 17.8, "word": "Remember,"},
            {"start": 17.8, "end": 18.0, "word": "we're"},
            {"start": 18.0, "end": 18.4, "word": "waiting"},
            {"start": 18.4, "end": 18.5, "word": "for"},
            {"start": 18.5, "end": 19.2, "word": "close."},
        ]
        clip = {
            "start_s": 2851.0, "end_s": 2905.0,
            "lesson_start_s": 17.3, "lesson_anchor": "Remember, we're waiting for",
            "cues_en": [[0, 2, "Hello.", 0], [17.3, 19.2, "Remember, we're waiting for close.", 0]],
            "cues_es": [[0, 2, "Hola.", 0], [17.3, 19.2, "Recuerden.", 0]],
        }
        cut = lw.resolve_lesson_cut(clip, words)
        self.assertAlmostEqual(cut["lesson"], 17.42)
        self.assertLessEqual(cut["cut"], 17.42)
        self.assertGreaterEqual(cut["cut"], 17.20)
        shifted = lw.shift_clip(clip, cut["cut"])
        for key in ("cues_en", "cues_es"):
            self.assertEqual(len(shifted[key]), 1)
            self.assertTrue(0.0 <= shifted[key][0][0] <= 0.2)
        self.assertAlmostEqual(shifted["start_s"], 2851.0 + cut["cut"])
        self.assertEqual(clip["cues_en"][0][2], "Hello.")

    def test_trim_media_keeps_audio_and_video(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            src = work / "src.mp4"
            subprocess.run([
                "ffmpeg", "-y", "-v", "error",
                "-f", "lavfi", "-i", "testsrc=size=160x90:rate=10:duration=4",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src),
            ], check=True)
            v, a = lw.trim_media(src, src, 0, 0, 1.5, work, zlc.probe_streams)
            info = zlc.probe_streams(v)
            self.assertEqual(v, a)
            self.assertTrue(info["has_video"] and info["has_audio"])
            self.assertAlmostEqual(info["duration"], 2.5, delta=0.25)

    def test_shared_reaction_loop_is_animated_and_static_pip_is_rejected(self):
        clip = zlc.resolve_reaction_pip_clip("blazer_02_navy_black_knit")
        self.assertIsNotNone(clip)
        self.assertGreaterEqual(max(zlc.measure_video_motion(clip)), 0.8)
        with tempfile.TemporaryDirectory() as td:
            static = Path(td) / "static.mp4"
            subprocess.run([
                "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                "-i", "color=c=gray:s=1080x1920:r=5:d=3",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(static),
            ], check=True)
            with self.assertRaises(RuntimeError):
                zlc.assert_pip_region_animated(static)

    def test_caption_chunks_preserve_wording(self):
        text = "For those of you guys that have the tool and you guys have hit that trade, great job."
        chunks = lw.split_caption_cues([(1.0, 5.0, text, 0)])
        self.assertEqual(" ".join(c[2] for c in chunks), text)
        self.assertTrue(all(len(c[2].split()) <= 8 for c in chunks))
        self.assertEqual(chunks[0][0], 1.0)
        self.assertEqual(chunks[-1][1], 5.0)


    def test_verified_endings_and_lessons_for_every_live_clip(self):
        for cid, c in self.clips.items():
            with self.subTest(clip=cid):
                cut = max(0.0, float(c["lesson_start_s"]) - 0.12)
                shifted = lw.shift_clip(c, cut) if cut else dict(c)
                b = lw.verified_end_boundary(shifted, [], min_dur_s=32.0, max_dur_s=43.5)
                self.assertIsNotNone(b)
                self.assertAlmostEqual(float(b["cut"]), float(c["lesson_end_s"]) - cut, places=2)
                src = dict(shifted)
                src["use_verified_lesson_cues"] = True
                src["spoken_words"] = [{"start": 0.0, "end": 1.0, "word": "Unclear."}]
                for key in ("cues_en", "cues_es"):
                    src[key] = [
                        [q[0], min(float(q[1]), float(b["cut"])), *q[2:]]
                        for q in shifted[key]
                        if float(q[0]) < float(b["word_end"]) - 0.1
                    ]
                    self.assertTrue(str(src[key][-1][2]).rstrip().endswith((".", "?", "!")), cid)
                for lang in ("en", "es"):
                    lesson = cu.extract_clip_lesson(src, lang)
                    cu.assert_lesson_grounded(lesson, src, lang, dur_s=float(b["cut"]))
                    self.assertIn(lesson["source_origin"], ("cues_en", "cues_es"))
                    self.assertNotIn("Unclear", lesson["rule_card"])
                self.assertIsNone(lw.verified_end_boundary(shifted, [], min_dur_s=32.0, max_dur_s=32.0))

    def test_automatic_english_selection_uses_lipsynced_intro(self):
        import viral_clipping as vc
        manifest = vc.load_zuri_manifest()
        intro = cu.INTRO_CLIP_POOL_EN["discipline"][0]
        for offset in range(7):
            day = dt.date(2026, 12, 30) + dt.timedelta(days=offset)
            c = zlc.select_unclipped_live_moment(manifest, "en", day, history=[])
            selected = cu.select_semantically_matched_intro(c, "en", day, history=[])
            self.assertEqual(selected["file"], intro["file"])


if __name__ == "__main__":
    unittest.main()
