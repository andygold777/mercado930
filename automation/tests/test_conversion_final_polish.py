"""Regression tests for sentence endings, Spanish source selection and grounded rules."""
from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE.parent))

import conversion_upgrade as cu
import viral_clipping as vc
import zuri_live_clipper as zlc


def W(tokens):
    return [{"start": s, "end": e, "word": w} for s, e, w in tokens]


class FinalPolishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((REPO / "automation" / "zuri_clip_pool.json").read_text(encoding="utf-8"))
        cls.clips = {c["id"]: c for c in cls.manifest["live_stream_clips"]}

    def test_word_boundary_ends_on_complete_sentence(self):
        words = W([
            (30, 31, "Wait"), (31, 32, "here."),
            (33, 34, "Use"), (34, 35.5, "entries."),
            (37, 38.2, "because"), (40, 40.3, "And"),
            (40.3, 41.5, "then"), (41.5, 43, "that"),
        ])
        cut = zlc.snap_clip_end_to_clean_boundary(
            Path("/nonexistent"), 0, 42, min_dur_s=28, max_dur_s=43.5, word_timings=words
        )
        self.assertAlmostEqual(cut, 36.05, places=2)
        end = zlc.assert_clean_sentence_end(cut, words, min_dur_s=28, max_dur_s=43.5)
        self.assertEqual(end["word_end"], 35.5)
        for bad in (35.0, 37.4, 38.7, 42.0):
            with self.assertRaises(zlc.ConversionSafetyError):
                zlc.assert_clean_sentence_end(bad, words, min_dur_s=28, max_dur_s=43.5)

    def test_no_complete_sentence_fails_closed(self):
        with self.assertRaises(zlc.ConversionSafetyError):
            zlc.snap_clip_end_to_clean_boundary(
                Path("/none"), 0, 40, min_dur_s=28, max_dur_s=43.5,
                word_timings=W([(32, 33, "And"), (33, 34, "then"), (35.5, 36, "the")]),
            )

    def test_caption_alignment_recovers_missing_punctuation(self):
        words = W([(35, 35.5, "We're"), (35.5, 36, "waiting"), (36, 36.2, "for"),
                   (36.2, 36.5, "the"), (36.5, 37, "timer"), (37.6, 38, "Now"), (38, 39, "go")])
        cut = zlc.snap_clip_end_to_clean_boundary(
            Path("/none"), 0, 38, min_dur_s=32, max_dur_s=38.5,
            word_timings=words, source_cues_en=[[35, 37.2, "We're waiting for the timer.", 0]],
        )
        self.assertGreater(cut, 37)
        self.assertLess(cut, 37.6)

    def test_spanish_selection_excludes_burned_english_after_history_exhaustion(self):
        hist = []
        for offset in range(12):
            chosen = zlc.select_unclipped_live_moment(
                self.manifest, "es", dt.date(2026, 12, 30) + dt.timedelta(days=offset), history=hist
            )
            self.assertFalse(zlc.has_burned_english_text(chosen))
            self.assertEqual(chosen["layout"], "six_panel_split")
            hist.append({"video_id": chosen["video_id"], "start_s": chosen["start_s"],
                         "end_s": chosen["end_s"], "clip_id": chosen["id"], "lang": "es"})
        english = zlc.select_unclipped_live_moment(
            self.manifest, "en", dt.date(2026, 12, 30), history=[], clip_id="warroom_ruthless_risk_44s"
        )
        self.assertTrue(zlc.has_burned_english_text(english))

    def test_instructional_content_outranks_shoutouts_and_motivation(self):
        def clip(name, start, text):
            return {"id": name, "layout": "six_panel_split", "video_id": name,
                    "start_s": start, "end_s": start + 40, "transcript": text}
        teaching = clip("lesson", 0, "Wait for the pullback and confirm the entry. Keep your risk small.")
        shout = clip("shout", 100, "Nicole, congratulations on your $9. Shout out to everyone. Follow me.")
        motivation = clip("motivation", 200, "The market is ruthless. Never give up. Believe in yourself.")
        self.assertGreater(zlc.score_clip_content(teaching), zlc.score_clip_content(shout))
        self.assertGreater(zlc.score_clip_content(teaching), zlc.score_clip_content(motivation))
        self.assertLess(
            zlc.score_clip_content(clip("mixed", 0, teaching["transcript"] + " Congratulations.")),
            zlc.score_clip_content(teaching),
        )
        manifest = {"live_stream_clips": [shout, teaching, motivation]}
        for i in range(3):
            chosen = zlc.select_unclipped_live_moment(
                manifest, "es", dt.date(2026, 12, 30) + dt.timedelta(days=i), history=[]
            )
            self.assertEqual(chosen["id"], "lesson")

    def test_every_pool_rule_has_supporting_quote_and_rejects_tampering(self):
        for clip in self.clips.values():
            for lang in ("es", "en"):
                lesson = cu.extract_clip_lesson(clip, lang)
                self.assertTrue(lesson["source_quote"])
                cu.assert_lesson_grounded(lesson, clip, lang)
                changed = dict(lesson, rule_card="REGLA: Si no cortas la pérdida pequeña, el mercado te vacía la cuenta.")
                with self.assertRaises(RuntimeError):
                    cu.assert_lesson_grounded(changed, clip, lang)
        ruthless = self.clips["warroom_ruthless_risk_44s"]
        lesson = cu.extract_clip_lesson(ruthless, "es")
        self.assertNotIn("cortas", lesson["rule_card"].lower())
        with self.assertRaises(RuntimeError):
            cu.assert_lesson_grounded(lesson, self.clips["live_spx_paired_accuracy"], "es")
        with self.assertRaises(RuntimeError):
            cu.assert_lesson_grounded(lesson, ruthless, "es", dur_s=1.0)
        with self.assertRaises(RuntimeError):
            cu.extract_clip_lesson({"headline_es": "PROTEGE TU CAPITAL"}, "es")

    def test_actual_audio_overrides_unsupported_caption_rule(self):
        clip = dict(self.clips["live_spx_paired_accuracy"])
        clip["spoken_words"] = W([(0, .5, "The"), (.5, 1, "game"), (1, 1.5, "is"),
                                  (1.5, 2, "survival"), (2, 2.5, "of"), (2.5, 3, "your"), (3, 3.5, "account.")])
        lesson = cu.extract_clip_lesson(clip, "es")
        self.assertEqual(lesson["rule_id"], "account_survival")
        self.assertEqual(lesson["source_origin"], "audio")

    def test_render_path_uses_whisper_words_for_end_boundary(self):
        spoken = W([(0, 1, "I"), (1, 1.4, "like"), (1.4, 2, "SPX"), (2, 2.5, "paired"),
                    (2.5, 3, "with"), (3, 3.4, "another"), (3.4, 4, "index."),
                    (34, 35, "Wait"), (35, 36, "there."), (37, 38, "And"), (38, 42, "then")])
        # Clips without a curated ending still derive it from runtime word timestamps.
        generic = [
            {k: v for k, v in c.items() if k not in ("lesson_end_s", "lesson_speech_end_s")}
            for c in self.clips.values()
        ]
        manifest = {"source_audio_video": "/nonexistent", "source_audio_video_id": "uoEznOQXQfI",
                    "chart_sources": [], "live_stream_clips": generic}
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            media = root / "clip.mp4"
            media.write_bytes(b"0" * 20000)
            captured = {}

            def stop_at_render(**kwargs):
                captured.update(kwargs)
                raise LookupError("stop after boundary verification")

            with (
                mock.patch.object(vc, "prepare_viral_manifest", return_value=manifest),
                mock.patch.object(vc, "_render_closing_clip", return_value=root / "closing.mp4"),
                mock.patch.object(vc, "_render_host_ab_segment", return_value=(media, 5.0, "real_ai_lipsync_clip")),
                mock.patch.object(zlc, "download_youtube_segment", return_value=media),
                mock.patch.object(zlc, "transcribe_clip_window", return_value={"words": spoken, "reason": "", "available": 45.0}),
                mock.patch.object(zlc, "verify_captions_match_clip_window", return_value={"verified": True}),
                mock.patch.object(zlc, "prepare_reaction_pip_video", return_value=(media, "muse_animated_reaction_pip")),
                mock.patch.object(zlc, "render_zuri_six_panel_split", side_effect=stop_at_render),
                mock.patch.object(zlc, "snap_clip_end_to_clean_boundary", wraps=zlc.snap_clip_end_to_clean_boundary) as snap,
            ):
                with self.assertRaises(LookupError):
                    vc.render_viral_short("es", root / "work", root / "out.mp4",
                                          clip_id="live_spx_paired_accuracy", record_history=False)
            self.assertEqual(snap.call_args.kwargs["word_timings"], spoken)
            self.assertAlmostEqual(captured["dur_s"], 36.55, places=2)
            self.assertEqual(captured["fade_out_s"], 0.35)

    def test_safety_gate_retries_verified_chart_clip_and_blocks_when_all_fail(self):
        def fake(lang, work, out_mp4, *, clip_id=None, manifest_path=None):
            if clip_id == "warroom_ruthless_risk_44s":
                err = zlc.ConversionSafetyError("burned English")
                err.clip_id = clip_id
                raise err
            return {"zuri_clip_id": clip_id}

        with mock.patch.object(zlc, "load_clip_history", return_value=[]):
            result = vc._conversion_safety_fallback(fake)(
                "es", Path("/tmp/x"), Path("/tmp/x.mp4"), clip_id="warroom_ruthless_risk_44s"
            )
        self.assertEqual(result["zuri_clip_id"], "live_spx_paired_accuracy")
        self.assertTrue(result["safety_fallback"]["used"])

        def always_fail(lang, work, out_mp4, *, clip_id=None, manifest_path=None):
            err = zlc.ConversionSafetyError("failed")
            err.clip_id = clip_id or ""
            raise err

        with self.assertRaises(zlc.ConversionSafetyError):
            vc._conversion_safety_fallback(always_fail)("es", Path("/tmp/x"), Path("/tmp/x.mp4"))



    def test_semantic_gate_blocks_confirmation_intro_for_waiting_atm_clip(self):
        pool = json.loads((REPO / "automation" / "zuri_clip_pool.json").read_text(encoding="utf-8"))
        nas = next(c for c in pool["live_stream_clips"] if c["id"] == "live_nas_atm_risk_pullback")
        pkg = cu.build_conversion_package(
            lang="es",
            zuri_clip=nas,
            when=dt.date(2026, 12, 30),
            slot="morning_open",
            freshness_history_path=Path("/tmp/nonexistent_freshness_test.json"),
        )
        iv = pkg["intro_variant"]
        self.assertNotEqual(iv["category"], "confirmation")
        self.assertNotIn("confirmation", iv["file"])
        self.assertEqual(iv["file"], "intro_hook_discipline_b02_es.mp4")
        self.assertGreater(iv["semantic_score"], 0)
        self.assertTrue(iv["matched_evidence"])
        self.assertEqual(pkg["context_state"], "waiting_confirmation")
        self.assertIn("ESPERANDO CONFIRMACIÓN", pkg["context_tag"])
        self.assertIn("espera confirmación", pkg["lesson"]["rule_card"].lower())

    def test_semantic_gate_respects_cooldown_without_falling_back_to_mismatch(self):
        pool = json.loads((REPO / "automation" / "zuri_clip_pool.json").read_text(encoding="utf-8"))
        nas = next(c for c in pool["live_stream_clips"] if c["id"] == "live_nas_atm_risk_pullback")
        hist = [{
            "date": "2026-12-29",
            "lang": "es",
            "intro_clip": "intro_hook_discipline_b02_es.mp4",
            "blazer_id": "blazer_02_navy_black_knit",
        }]
        iv = cu.select_semantically_matched_intro(
            nas, "es", dt.date(2026, 12, 30), history=hist, slot="morning_open"
        )
        self.assertEqual(iv["file"], "intro_hook_risk_control_b04_es.mp4")
        self.assertNotEqual(iv["category"], "confirmation")
        self.assertGreater(iv["semantic_score"], 0)

    def test_semantic_gate_allows_confirmation_intro_for_spx_pairing_clip(self):
        pool = json.loads((REPO / "automation" / "zuri_clip_pool.json").read_text(encoding="utf-8"))
        spx = next(c for c in pool["live_stream_clips"] if c["id"] == "live_spx_paired_accuracy")
        iv = cu.select_semantically_matched_intro(
            spx, "es", dt.date(2026, 12, 30), history=[], slot="morning_open"
        )
        self.assertEqual(iv["category"], "confirmation")
        self.assertEqual(iv["file"], "intro_hook_confirmation_b02_es.mp4")
        ctx = cu.derive_live_context_tag(spx, "es")
        self.assertEqual(ctx["state"], "comparing_indices")

    def test_semantic_gate_raises_when_no_intro_promise_is_supported(self):
        chitchat = {
            "id": "chitchat_only",
            "transcript": "Good morning everyone, happy Friday, grab your coffee and enjoy the weekend.",
        }
        with self.assertRaises(cu.IntroSemanticMismatchError):
            cu.select_semantically_matched_intro(
                chitchat, "es", dt.date(2026, 12, 30), history=[], slot="morning_open"
            )
        with self.assertRaises(cu.IntroSemanticMismatchError):
            cu.select_semantically_matched_intro(
                chitchat, "en", dt.date(2026, 12, 30), history=[], slot="morning_open"
            )

    def test_outro_cta_overlay_leaves_vg_lapel_logo_band_clear(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as td:
            out_png = Path(td) / "cta.png"
            zlc.render_host_cta_overlay_png(
                lang="es",
                out_png=out_png,
                cta_headline="CALCULADORA 1% GRATIS",
                cta_pill="ESCRIBE RIESGO A @mercado930_bot · EN EL PERFIL",
                disclaimer="Solo educativo.",
                apply_tomorrow="Cómo aplicarlo mañana: en ATM espera confirmación antes de entrar y reduce tu riesgo.",
            )
            im = Image.open(out_png).convert("RGBA")
            # VG lapel logo sits around x=850..1020, y=1410..1545
            logo_crop = im.crop((850, 1410, 1020, 1545))
            alpha_extrema = logo_crop.getchannel("A").getextrema()
            self.assertEqual(alpha_extrema, (0, 0), f"VG logo band should be fully transparent, got alpha={alpha_extrema}")


if __name__ == "__main__":
    unittest.main()
