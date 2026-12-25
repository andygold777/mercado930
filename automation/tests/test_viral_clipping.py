#!/usr/bin/env python3
"""Unit tests for automation/viral_clipping.py (3-format rotating viral engine)."""
import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import shorts_engine as se  # noqa: E402
import viral_clipping as vc  # noqa: E402


class ViralClippingTests(unittest.TestCase):
    def test_cli_defaults_to_viral_and_auto_format(self):
        args = se.parse_args([])
        self.assertEqual(args.engine, "viral")
        self.assertEqual(args.format, "auto")
        for fmt in vc.FORMATS:
            self.assertEqual(se.parse_args(["--format", fmt]).format, fmt)

    def test_format_rotation_no_consecutive_repeats_and_hits_all_three(self):
        start = dt.date(2026, 12, 1)
        for lang in ("es", "en"):
            seen = [vc.select_format_for_date(lang, start + dt.timedelta(days=i)) for i in range(15)]
            self.assertEqual(set(seen), set(vc.FORMATS))
            for a, b in zip(seen, seen[1:]):
                self.assertNotEqual(a, b, f"Consecutive days repeated format {a} for {lang}")

    def test_es_and_en_get_different_format_and_clip_same_day(self):
        day = dt.date(2026, 12, 25)
        self.assertNotEqual(
            vc.select_format_for_date("es", day),
            vc.select_format_for_date("en", day),
        )
        self.assertNotEqual(
            vc.select_zuri_clip_for_date("es", day)["id"],
            vc.select_zuri_clip_for_date("en", day)["id"],
        )

    def test_zuri_clip_pool_manifest_valid_and_rotates(self):
        manifest = vc.load_zuri_manifest()
        clips = manifest["clips"]
        self.assertGreaterEqual(len(clips), 6)
        start = dt.date(2026, 12, 1)
        ids = [vc.select_zuri_clip_for_date("es", start + dt.timedelta(days=i), manifest)["id"] for i in range(12)]
        for a, b in zip(ids, ids[1:]):
            self.assertNotEqual(a, b)
        for c in clips:
            dur = float(c["end_s"]) - float(c["start_s"])
            self.assertGreaterEqual(dur, 10.0)
            self.assertLessEqual(dur, 20.0)
            self.assertTrue(c["cues_en"])
            self.assertTrue(c["cues_es"])
            vc.validate_copy(c["headline_en"], "en")
            vc.validate_copy(c["headline_es"], "es")

    def test_breakdown_scripts_rotate_and_pass_compliance(self):
        start = dt.date(2026, 12, 1)
        for lang in ("es", "en"):
            ids = [vc.select_breakdown_script_for_date(lang, start + dt.timedelta(days=i))["id"] for i in range(12)]
            self.assertEqual(len(set(ids)), 6)
            for a, b in zip(ids, ids[1:]):
                self.assertNotEqual(a, b)
            for sc in vc.BREAKDOWN_SCRIPTS[lang]:
                vc.validate_copy(sc["headline"], lang)
                vc.validate_copy(sc["spoken"], lang)
                # Must not repeat the old lot-calculator / ATM infomercial
                self.assertNotIn("calculadora", sc["spoken"].lower())
                self.assertNotIn("calculator", sc["spoken"].lower())

    def test_compliance_rejects_forbidden_terms_and_en_bio(self):
        with self.assertRaises(ValueError):
            vc.validate_copy("Entra al enlace en bio ahora", "es")
        with self.assertRaises(ValueError):
            vc.validate_copy("Eres un guerrero con espada", "es")
        with self.assertRaises(ValueError):
            vc.validate_copy("Guaranteed profit every morning", "en")

    def test_ass_caption_builder_strips_duplicate_disclaimers_and_highlights_word(self):
        with tempfile.TemporaryDirectory() as td:
            ass_path = Path(td) / "test.ass"
            vc.build_viral_ass(
                [
                    (0.0, 1.5, "THE MARKET IS", 1),
                    (1.5, 3.0, "Solo educativo.", 0),
                    (3.0, 4.5, "Educational only.", 0),
                ],
                ass_path,
            )
            content = ass_path.read_text(encoding="utf-8")
            self.assertIn("MARKET", content)
            self.assertIn("\\c&H0047E0FF&", content)
            self.assertNotIn("SOLO EDUCATIVO", content)
            self.assertNotIn("EDUCATIONAL ONLY", content)

    def test_minimal_closing_and_overlays_render_exact_1080x1920(self):
        with tempfile.TemporaryDirectory() as td:
            p_close = vc.render_minimal_closing_png("es", Path(td) / "close_es.png")
            p_head = vc.render_top_headline_png("THE MARKET IS RUTHLESS", Path(td) / "head.png")
            p_pill = vc.render_live_pill_png("Coach Zuri · En vivo", Path(td) / "pill.png")
            from PIL import Image

            for p in (p_close, p_head, p_pill):
                with Image.open(p) as im:
                    self.assertEqual(im.size, (1080, 1920))

    def test_sfx_synthesis_creates_valid_wav(self):
        with tempfile.TemporaryDirectory() as td:
            for kind in ("whoosh", "riser", "bass_hit"):
                w = vc.generate_sfx_wav(kind, Path(td) / f"{kind}.wav", duration=0.3)
                self.assertTrue(w.is_file())
                self.assertGreater(w.stat().st_size, 10_000)



    def test_4shirt_outfit_rotation_no_consecutive_and_es_en_differ(self):
        start = dt.date(2026, 12, 1)
        for lang in ("es", "en"):
            shirts = [vc.select_andres_hook(lang, start + dt.timedelta(days=i))["shirt"] for i in range(12)]
            self.assertEqual(set(shirts), set(vc.SHIRT_ORDER))
            for a, b in zip(shirts, shirts[1:]):
                self.assertNotEqual(a, b, f"Consecutive days repeated shirt {a} for {lang}")
        # ES and EN must never wear the same shirt on the same day
        for i in range(12):
            day = start + dt.timedelta(days=i)
            self.assertNotEqual(
                vc.select_andres_hook("es", day)["shirt"],
                vc.select_andres_hook("en", day)["shirt"],
                f"ES and EN wore the same shirt on {day}",
            )
        # Explicit shirt override works and invalid shirt raises ValueError
        self.assertEqual(vc.select_andres_hook("es", start, shirt_override="olive")["shirt"], "olive")
        self.assertEqual(vc.select_andres_hook("en", start, shirt_override="cream")["shirt"], "cream")
        with self.assertRaises(ValueError):
            vc.select_andres_hook("es", start, shirt_override="neon_pink")

    def test_semantic_broll_cues_valid_for_all_6_zuri_clips(self):
        manifest = vc.load_zuri_manifest()
        clips = manifest["clips"]
        self.assertEqual(len(clips), 6)
        for c in clips:
            dur = float(c["end_s"]) - float(c["start_s"])
            cues = c.get("broll_cues") or []
            self.assertGreaterEqual(len(cues), 2, f"Clip {c['id']} needs at least 2 semantic B-roll cues")
            for s, e, bid, sfx in cues:
                self.assertIn(bid, vc.OPUS_BROLL_IDS)
                self.assertIn(sfx, ("whoosh", "pop", "riser", "bass_hit"))
                self.assertGreaterEqual(float(s), 0.0)
                self.assertLessEqual(float(e), dur + 0.05)
                self.assertGreater(float(e) - float(s), 1.0)
            tl = vc.build_opus_timeline(dur, broll_cues=cues, cut_len=2.2)
            self.assertTrue(any(seg["kind"] == "broll" for seg in tl))
            self.assertTrue(any(seg["kind"] == "chart" for seg in tl))
            # Verify full non-overlapping timeline coverage
            self.assertAlmostEqual(tl[0]["start"], 0.0, places=2)
            self.assertAlmostEqual(tl[-1]["end"], dur, places=2)
            for prev, nxt in zip(tl, tl[1:]):
                self.assertAlmostEqual(prev["end"], nxt["start"], places=2)

    def test_pop_sfx_synthesis_creates_valid_wav(self):
        with tempfile.TemporaryDirectory() as td:
            w = vc.generate_sfx_wav("pop", Path(td) / "pop.wav", duration=0.2)
            self.assertTrue(w.is_file())
            self.assertGreater(w.stat().st_size, 5_000)


if __name__ == "__main__":
    unittest.main()
