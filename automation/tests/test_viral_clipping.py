#!/usr/bin/env python3
"""Unit tests for automation/viral_clipping.py (3-format rotating viral engine)."""
import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
            ids = [vc.select_breakdown_script_for_date(lang, start + dt.timedelta(days=i))["id"] for i in range(14)]
            self.assertEqual(len(set(ids)), len(vc.BREAKDOWN_SCRIPTS[lang]))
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



    def test_7shirt_outfit_rotation_full_week_zero_repeats_and_es_en_differ(self):
        self.assertEqual(len(vc.SHIRT_ORDER), 7)
        start = dt.date(2026, 12, 1)
        for lang in ("es", "en"):
            shirts = [vc.select_andres_hook(lang, start + dt.timedelta(days=i))["shirt"] for i in range(14)]
            self.assertEqual(set(shirts[:7]), set(vc.SHIRT_ORDER), f"Full 7-day week must hit all 7 shirts for {lang}")
            for a, b in zip(shirts, shirts[1:]):
                self.assertNotEqual(a, b, f"Consecutive days repeated shirt {a} for {lang}")
        # ES and EN must never wear the same shirt on the same day
        for i in range(14):
            day = start + dt.timedelta(days=i)
            self.assertNotEqual(
                vc.select_andres_hook("es", day)["shirt"],
                vc.select_andres_hook("en", day)["shirt"],
                f"ES and EN wore the same shirt on {day}",
            )
        # Explicit shirt override works for all 7 shirts and invalid shirt raises ValueError
        for shirt in vc.SHIRT_ORDER:
            self.assertEqual(vc.select_andres_hook("es", start, shirt_override=shirt)["shirt"], shirt)
            self.assertEqual(vc.select_andres_hook("en", start, shirt_override=shirt)["shirt"], shirt)
        with self.assertRaises(ValueError):
            vc.select_andres_hook("es", start, shirt_override="neon_pink")

    def test_semantic_broll_cues_valid_for_all_12_zuri_clips(self):
        manifest = vc.load_zuri_manifest()
        clips = manifest["clips"]
        self.assertEqual(len(clips), 12)
        used_brolls = set()
        for c in clips:
            dur = float(c["end_s"]) - float(c["start_s"])
            cues = c.get("broll_cues") or []
            self.assertGreaterEqual(len(cues), 2, f"Clip {c['id']} needs at least 2 semantic B-roll cues")
            for s, e, bid, sfx in cues:
                self.assertIn(bid, vc.OPUS_BROLL_IDS)
                used_brolls.add(bid)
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
        self.assertEqual(used_brolls, set(vc.OPUS_BROLL_IDS))

    def test_opus_broll_keyword_mapping_and_timeline_resolution(self):
        self.assertEqual(len(vc.OPUS_BROLL_IDS), 4)
        self.assertEqual(vc.match_opus_broll_for_text("9:30 NY open bell surge"), "broll_930_bell_surge")
        self.assertEqual(vc.match_opus_broll_for_text("ruthless trading desk account loss"), "broll_ruthless_trading_desk")
        self.assertEqual(vc.match_opus_broll_for_text("1% risk plan and stop discipline"), "broll_focused_risk_plan")
        self.assertEqual(vc.match_opus_broll_for_text("calm trading journal and stopwatch"), "broll_trading_journal")
        tl = vc.build_opus_timeline(10.0, broll_cues=[(2.0, 5.0, "9:30 NY open bell surge", "whoosh")])
        broll_segs = [s for s in tl if s["kind"] == "broll"]
        self.assertEqual(len(broll_segs), 1)
        self.assertEqual(broll_segs[0]["broll_id"], "broll_930_bell_surge")

    def test_new_shirt_hook_captions_match_spoken_text_verbatim(self):
        new_shirts = {"burgundy", "heather", "slate"}
        for lang in ("es", "en"):
            matched = [h for h in vc.ANDRES_HOOKS[lang] if h["shirt"] in new_shirts]
            self.assertEqual(len(matched), 3)
            for h in matched:
                joined = " ".join(c[2].strip() for c in h["cues"])
                self.assertEqual(
                    joined,
                    h["text"].strip().upper(),
                    f"Hook {h['id']} cues do not match spoken text verbatim",
                )
                for _s, _e, cue_text, hl_idx in h["cues"]:
                    words = cue_text.strip().split()
                    self.assertGreaterEqual(hl_idx, 0)
                    self.assertLess(hl_idx, len(words))

    def test_pop_sfx_synthesis_creates_valid_wav(self):
        with tempfile.TemporaryDirectory() as td:
            w = vc.generate_sfx_wav("pop", Path(td) / "pop.wav", duration=0.2)
            self.assertTrue(w.is_file())
            self.assertGreater(w.stat().st_size, 5_000)



    def test_closing_cta_copy_and_overlay_es_en(self):
        self.assertEqual(vc.CLOSING_CTA_HEADLINE["es"], "VECTOR GAMES + CALCULADORA 1% GRATIS")
        self.assertEqual(vc.CLOSING_CTA_PILL["es"], "LINK EN EL PERFIL • @mercado930")
        self.assertEqual(vc.CLOSING_DISCLAIMER["es"], "Solo educativo.")
        self.assertNotIn("en bio", vc.CLOSING_CTA_PILL["es"].lower())

        self.assertEqual(vc.CLOSING_CTA_HEADLINE["en"], "VECTOR GAMES + FREE 1% CALCULATOR")
        self.assertEqual(vc.CLOSING_CTA_PILL["en"], "LINK IN BIO • @andrewtradesdaily")
        self.assertEqual(vc.CLOSING_DISCLAIMER["en"], "Educational only.")

        for lang in ("es", "en"):
            vc.validate_copy(vc.CLOSING_CTA_HEADLINE[lang], lang)
            vc.validate_copy(vc.CLOSING_CTA_PILL[lang], lang)
            with tempfile.TemporaryDirectory() as td:
                out = vc.render_minimal_closing_png(lang, Path(td) / f"cta_{lang}.png")
                self.assertTrue(out.is_file())
                from PIL import Image

                with Image.open(out) as im:
                    self.assertEqual(im.size, (1080, 1920))
                    # Verify non-transparent frosted card center (not flat solid green)
                    r, g, b, a = im.getpixel((140, 760))
                    self.assertGreater(a, 180)
                    self.assertLess(g, 80)

    def test_repo_opus_brolls_resolve_without_workspace_paths(self):
        brolls = vc._available_brolls()
        self.assertGreaterEqual(len(brolls), 8)
        names = {p.name for p in brolls}
        for bid in vc.OPUS_BROLL_IDS:
            resolved = vc.resolve_opus_broll_path(bid)
            self.assertIsNotNone(resolved, f"Semantic B-roll {bid} failed to resolve")
            self.assertIn(resolved.name, names)
            resolved = vc.resolve_opus_broll_path(bid)
            self.assertIsNotNone(resolved)
            self.assertTrue(resolved.is_file())
            self.assertGreater(resolved.stat().st_size, 10_000)
            self.assertTrue(
                "assets/opus_broll" in resolved.as_posix()
                or "assets/broll_higgsfield" in resolved.as_posix()
                or resolved.as_posix().startswith("/workspace/v9-assets/opus_broll")
            )

    def test_andres_shirt_hooks_resolve_from_repo_assets(self):
        found = 0
        for lang in ("es", "en"):
            for hook in vc.ANDRES_HOOKS[lang]:
                path = vc.resolve_andres_hook_path(hook["filename"])
                self.assertTrue(path.is_file(), hook["filename"])
                self.assertGreater(path.stat().st_size, 10_000)
                found += 1
        self.assertGreaterEqual(found, 14)

    def test_inventory_finds_repo_broll_and_hooks_on_clean_checkout(self):
        report = vc.viral_asset_inventory()
        self.assertGreaterEqual(report["opus_broll_count"], 4)
        self.assertGreaterEqual(report["andres_hook_count"], 14)
        self.assertIsInstance(report["missing"], list)
        if not report["zuri_source_found"]:
            self.assertTrue(any("uoEznOQXQfI.mp4" in item for item in report["missing"]))
        if report["chart_source_count"] < 1:
            self.assertTrue(any("Or3PKqruydQ" in item for item in report["missing"]))

    def test_chart_montage_uses_repo_broll_when_workspace_charts_are_absent(self):
        manifest = {
            "chart_sources": [
                "/workspace/v9-assets/class_clips/Or3PKqruydQ_nas_atm.mp4",
                "assets/class_clips/missing_chart.mp4",
            ]
        }
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            out = work / "montage.mp4"
            vc._render_chart_montage(
                2.2,
                work,
                out,
                manifest=manifest,
                mix_broll=False,
                broll_cues=[(0.4, 1.6, "broll_focused_risk_plan", "whoosh")],
            )
            self.assertTrue(out.is_file())
            self.assertGreater(out.stat().st_size, 10_000)
            self.assertEqual(vc.ffprobe_video_size(out), (1080, 1920))

    def test_prepare_manifest_downloads_missing_zuri_masters_into_work_dir(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            fake_src = work / "uoEznOQXQfI.mp4"
            fake_chart = work / "Or3PKqruydQ.mp4"
            fake_src.write_bytes(b"0" * 20_000)
            fake_chart.write_bytes(b"1" * 20_000)

            def _fake_download(video_id: str, dest: Path):
                dest.write_bytes(b"2" * 20_000)
                return dest

            with mock.patch.object(vc, "resolve_zuri_source_path", return_value=None), mock.patch.object(
                vc, "resolve_chart_source_path", return_value=None
            ), mock.patch.object(vc, "download_youtube_video", side_effect=_fake_download):
                prepared = vc.prepare_viral_manifest(vc.load_zuri_manifest(), work)
            self.assertTrue(Path(prepared["source_audio_video"]).is_file())
            self.assertEqual(Path(prepared["source_audio_video"]).name, "uoEznOQXQfI.mp4")
            self.assertTrue(prepared["chart_sources"])
            self.assertTrue(Path(prepared["chart_sources"][0]).is_file())

    def test_shorts_workflow_commits_before_rebase_autostash_and_checks_assets(self):
        workflow = (HERE.parents[1] / ".github" / "workflows" / "shorts-autopost.yml").read_text(encoding="utf-8")
        self.assertIn("lfs: true", workflow)
        self.assertIn("viral_asset_inventory", workflow)
        self.assertIn('git commit -m "Publish daily RECAP 9:30 NY SEO page"', workflow)
        self.assertIn("git pull --rebase --autostash origin main", workflow)
        self.assertLess(
            workflow.index('git commit -m "Publish daily RECAP 9:30 NY SEO page"'),
            workflow.index("git pull --rebase --autostash origin main"),
        )
        self.assertNotIn("git pull --rebase origin main", workflow)


    def test_shorts_workflow_downloads_zuri_release_assets_and_gitignores_them(self):
        workflow = (HERE.parents[1] / ".github" / "workflows" / "shorts-autopost.yml").read_text(encoding="utf-8")
        self.assertIn("viral-assets-v1", workflow)
        self.assertIn("uoEznOQXQfI.mp4", workflow)
        self.assertIn("Or3PKqruydQ_nas_atm.mp4", workflow)
        self.assertIn("Or3PKqruydQ_spx_pair.mp4", workflow)
        self.assertIn("assets/zuri", workflow)
        self.assertIn("assets/class_clips", workflow)
        gitignore_text = (HERE.parents[1] / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("assets/zuri/*.mp4", gitignore_text)
        self.assertIn("assets/class_clips/*.mp4", gitignore_text)


if __name__ == "__main__":
    unittest.main()
