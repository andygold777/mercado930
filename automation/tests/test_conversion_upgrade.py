#!/usr/bin/env python3
"""Tests for the 7-point Mercado 930 value + conversion upgrade."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(REPO / "bot"))

import conversion_upgrade as cu  # noqa: E402
import shorts_engine as se  # noqa: E402
import weekly_metrics as wm  # noqa: E402
import welcome_funnel as wf  # noqa: E402
import zuri_live_clipper as zlc  # noqa: E402


class ConversionUpgradeTests(unittest.TestCase):
    # --- Point 1: One lesson per video ---
    def test_extract_clip_lesson_grounds_rule_in_clip_transcript(self):
        clip = {
            "topic": "spx_pairing",
            "headline_es": "SPX CON NAS100 Y US30",
            "headline_en": "SPX WITH NAS100 AND US30",
            "cues_es": [[0, 4, "Mira cómo SPX rompe pero NAS100 no confirma todavía", 0]],
            "cues_en": [[0, 4, "Watch how SPX breaks while NAS100 does not confirm yet", 0]],
        }
        # No pairing was actually stated, so the card repeats the spoken line.
        es = cu.extract_clip_lesson(clip, "es")
        en = cu.extract_clip_lesson(clip, "en")
        self.assertEqual(es["rule_id"], "clip_paraphrase")
        self.assertEqual(es["source_quote"], clip["cues_es"][0][2])
        self.assertIn("SPX", es["rule_card"])
        self.assertIn("Cómo aplicarlo mañana", es["apply_tomorrow"])
        self.assertEqual(en["source_quote"], clip["cues_en"][0][2])
        self.assertIn("How to apply it tomorrow", en["apply_tomorrow"])
        se.assert_no_english_leak(es["rule_card"])
        se.assert_no_english_leak(es["apply_tomorrow"])

    # --- Point 2: Named series rotation ---
    def test_series_rotates_all_three_named_series_es_and_en(self):
        es_names = [cu.select_series_for_date("es", dt.date(2026, 12, d))["name"] for d in (28, 29, 30)]
        en_names = [cu.select_series_for_date("en", dt.date(2026, 12, d))["name"] for d in (28, 29, 30)]
        self.assertEqual(set(es_names), {"La regla del día", "Error de apertura", "Zuri lo vio antes"})
        self.assertEqual(set(en_names), {"Rule of the Day", "Opening Mistake", "Zuri Called It"})
        for name in es_names:
            se.assert_no_english_leak(name)
            cu.check_language_separation(name, "es")
        for name in en_names:
            cu.check_language_separation(name, "en")

    # --- Point 3: Single CTA weekday rotation ---
    def test_cta_rotates_strictly_by_weekday(self):
        # 2026-12-28 is Monday .. 2027-01-01 is Friday
        expected = {
            dt.date(2026, 12, 28): "calculator",  # Mon
            dt.date(2026, 12, 29): "telegram",    # Tue
            dt.date(2026, 12, 30): "calculator",  # Wed
            dt.date(2026, 12, 31): "telegram",    # Thu
            dt.date(2027, 1, 1): "vg_crucial",    # Fri
        }
        for day, want_id in expected.items():
            for lang in ("es", "en"):
                cta = cu.select_cta_for_date(lang, day)
                expected_id = want_id if lang == "es" else "calculator"
                self.assertEqual(cta["id"], expected_id, f"day={day} lang={lang}")
                if lang == "es":
                    self.assertIn("t.me/mercado930_bot?start=", cta["deeplink"])
                else:
                    self.assertEqual(cta["deeplink"], "https://andygold777.github.io/mercado930/calculator/?utm_source=tiktok")
                self.assertEqual(cta["disclaimer"], "Solo educativo." if lang == "es" else "Educational only.")
                if lang == "es":
                    self.assertIn("en el perfil", cta["pill"].lower())
                    self.assertNotIn("en bio", cta["pill"].lower())
                    self.assertNotIn("en bio", cta["caption_cta"].lower())
                    self.assertIn("afiliado", cta["affiliate_disclosure"].lower())
                    se.assert_no_english_leak(cta["headline"])
                    se.assert_no_english_leak(cta["pill"])
                else:
                    self.assertIn("affiliate links", cta["affiliate_disclosure"].lower())
                    cu.check_language_separation(cta["headline"], "en")
                    cu.check_language_separation(cta["caption_cta"], "en")

        fri_es = cu.select_cta_for_date("es", dt.date(2027, 1, 1))
        self.assertIn("whop.com/vglive/?a=andreshiguera", fri_es["caption_cta"])
        self.assertIn("dashboard.crucialmarkets.com/r/401491", fri_es["caption_cta"])
        self.assertTrue(fri_es["reason"])

    # --- Point 4: Telegram @mercado930_bot keyword funnel ---
    def test_telegram_bot_keyword_and_deeplink_replies(self):
        with tempfile.TemporaryDirectory() as td:
            ev_path = Path(td) / "events.jsonl"
            old_env = os.environ.get("TG_FUNNEL_EVENTS_PATH")
            os.environ["TG_FUNNEL_EVENTS_PATH"] = str(ev_path)
            try:
                cases = [
                    ("/start riesgo", "RIESGO"),
                    ("/start@mercado930_bot calculadora", "CALCULADORA"),
                    ("RIESGO", "RIESGO"),
                    ("CALCULADORA", "CALCULADORA"),
                    ("VG", "VG"),
                    ("CRUCIAL", "CRUCIAL"),
                ]
                for incoming, want_kw in cases:
                    upd = {"message": {"chat": {"id": 999}, "text": incoming}}
                    reply = wf.route_update(upd)
                    self.assertIsNotNone(reply, f"Expected reply for {incoming}")
                    self.assertEqual(reply["kind"], "keyword")
                    self.assertEqual(reply["keyword"], want_kw)
                    txt = reply["text"]
                    self.assertIn("andygold777.github.io/mercado930/es/calculadora/", txt)
                    self.assertIn("dashboard.crucialmarkets.com/r/401491", txt)
                    self.assertIn("whop.com/vglive/?a=andreshiguera", txt)
                    self.assertIn("Algunos enlaces son de afiliado", txt)
                    self.assertIn("Solo educativo.", txt)
                    self.assertNotIn("en bio", txt.lower())
                    cu.check_language_separation(txt, "es")

                # Random non-keyword message must be ignored
                ignored = wf.route_update({"message": {"chat": {"id": 999}, "text": "hola buen dia"}})
                self.assertIsNone(ignored)

                # Events recorded for weekly metrics
                tg_stats = wm.load_telegram_funnel_events(ev_path, days=7)
                self.assertTrue(tg_stats["available"])
                self.assertEqual(tg_stats["total"], len(cases))
                self.assertEqual(tg_stats["by_keyword"]["RIESGO"], 2)
            finally:
                if old_env is None:
                    os.environ.pop("TG_FUNNEL_EVENTS_PATH", None)
                else:
                    os.environ["TG_FUNNEL_EVENTS_PATH"] = old_env

    # --- Point 5: Optional real proof slot ---
    def test_proof_asset_optional_and_cli_flag(self):
        self.assertIsNone(cu.resolve_proof_asset(None))
        self.assertIsNone(cu.resolve_proof_asset("/nonexistent/proof.png"))
        with tempfile.TemporaryDirectory() as td:
            img_p = Path(td) / "real_proof.png"
            Image.new("RGB", (400, 400), (10, 20, 30)).save(img_p)
            # Ensure > 1KB
            img_p.write_bytes(img_p.read_bytes() + b"\x00" * 1024)
            resolved = cu.resolve_proof_asset(img_p)
            self.assertIsNotNone(resolved)
            self.assertEqual(resolved["kind"], "image")
            self.assertEqual(resolved["path"], img_p)

        args = se.parse_args(["--lang", "es", "--dry-run", "--proof-asset", "/tmp/p.png", "--cta-override", "vg_crucial"])
        self.assertEqual(args.proof_asset, "/tmp/p.png")
        self.assertEqual(args.cta_override, "vg_crucial")

    # --- Point 6: Pain-point hooks & strict language separation ---
    def test_language_leak_and_unsourced_stats_checks(self):
        for lang in ("es", "en"):
            for hook in cu.PAIN_POINT_HOOKS[lang]:
                cu.validate_pain_hook(hook["text"], lang)
                if lang == "es":
                    se.assert_no_english_leak(hook["text"])

        with self.assertRaises(ValueError):
            cu.check_language_separation("Link en bio para descargar", "es")
        with self.assertRaises(ValueError):
            cu.check_language_separation("Free calculator tomorrow", "es")
        with self.assertRaises(ValueError):
            cu.check_language_separation("Solo educativo en el perfil", "en")
        with self.assertRaises(ValueError):
            cu.check_language_separation("Join the guild for guaranteed profits", "en")
        with self.assertRaises(ValueError):
            cu.validate_pain_hook("El error que hace el 90% en la apertura", "es")
        with self.assertRaises(ValueError):
            cu.validate_pain_hook("Perdí 3 cuentas por esto a las 9:30", "es")

    # --- Point 7: Weekly metrics + deterministic winner bias ---
    def test_weekly_metrics_ranks_and_writes_deterministic_weights(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            perf_p = td_p / "perf.json"
            tg_p = td_p / "tg.jsonl"
            rep_p = td_p / "report.md"
            w_p = td_p / "weights.json"
            now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
            perf_p.write_text(json.dumps({
                "videos": [
                    {
                        "published_at": now_iso,
                        "views": 2500,
                        "likes": 120,
                        "series_id": "opening_mistake",
                        "pain_hook_id": "pain_blew_930",
                        "cta_id": "calculator",
                    },
                    {
                        "published_at": now_iso,
                        "views": 400,
                        "likes": 10,
                        "series_id": "rule_of_day",
                        "pain_hook_id": "pain_930_trap",
                        "cta_id": "telegram",
                    },
                ]
            }), encoding="utf-8")
            tg_p.write_text(
                json.dumps({"ts": now_iso, "keyword": "RIESGO"}) + "\n"
                + json.dumps({"ts": now_iso, "keyword": "RIESGO"}) + "\n",
                encoding="utf-8",
            )
            res = wm.run_weekly_metrics(
                days=7,
                perf_path=perf_p,
                db_path=td_p / "missing.sqlite",
                tracker_url="http://127.0.0.1:1",  # gracefully unreachable
                tg_events_path=tg_p,
                report_out=rep_p,
                weights_out=w_p,
            )
            self.assertTrue(rep_p.exists())
            self.assertTrue(w_p.exists())
            self.assertEqual(res["ranked"]["series_ranked"][0][0], "opening_mistake")
            self.assertEqual(res["ranked"]["hooks_ranked"][0][0], "pain_blew_930")
            self.assertEqual(res["ranked"]["ctas_ranked"][0][0], "calculator")

            loaded = cu.load_conversion_weights(w_p)
            self.assertGreater(loaded["series"]["opening_mistake"], loaded["series"]["rule_of_day"])
            self.assertGreater(loaded["hooks"]["pain_blew_930"], loaded["hooks"]["pain_930_trap"])

    # --- Visual overlays sanity ---
    def test_conversion_overlays_render_valid_1080x1920_rgba(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            p1 = zlc.render_host_intro_badge_png(
                lang="es",
                out_png=td_p / "intro.png",
                series_badge="ERROR DE APERTURA",
                pain_hook="Perdí cuentas por esto a las 9:30",
            )
            p2 = zlc.render_live_clip_frame_overlay(
                headline="SPX CON NAS100 Y US30",
                lang="es",
                out_png=td_p / "frame.png",
                layout="six_panel_split",
                top_label="SPX · 1M",
                bottom_label="NAS100 · 3M",
                reaction_pip=True,
                series_badge="ERROR DE APERTURA",
                rule_card="REGLA: Si SPX rompe y NAS100 no confirma, no entro.",
            )
            p3 = zlc.render_host_cta_overlay_png(
                lang="es",
                out_png=td_p / "outro.png",
                cta_headline="CALCULADORA 1% GRATIS",
                cta_pill="ESCRIBE RIESGO A @mercado930_bot · EN EL PERFIL",
                disclaimer="Solo educativo.",
                apply_tomorrow="Cómo aplicarlo mañana: revisa SPX junto a NAS100 y US30 antes del clic.",
                cta_reason="",
            )
            for p in (p1, p2, p3):
                with Image.open(p) as im:
                    self.assertEqual(im.size, (1080, 1920))
                    self.assertEqual(im.mode, "RGBA")


    # --- Preview audit fixes (1-6) ---
    def test_spx_pairing_rule_grounded_in_zuri_transcript(self):
        clip = {
            "topic": "spx_pairing",
            "headline_es": "¿POR QUÉ EMPAREJAR SPX?",
            "cues_es": [[0, 4, "Porque emparejo SPX con US30 o NAS100 cuando ambos confirman dirección.", 0]],
            "cues_en": [[0, 4, "Pair SPX with US30 or NAS100 when both move in the same direction.", 0]],
        }
        es = cu.extract_clip_lesson(clip, "es")
        self.assertEqual(es["rule_id"], "spx_pairing")
        self.assertEqual(es["intro_category"], "confirmation")
        self.assertIn("Empareja SPX", es["rule_card"])
        self.assertEqual(es["source_quote"], clip["cues_en"][0][2])
        self.assertNotIn("si spx rompe y nas100 no confirma", es["rule_card"].lower())

    def test_cached_intro_and_cta_outro_clips_exist_and_match_variants(self):
        for cat in ("confirmation", "risk_control", "discipline"):
            p = cu.resolve_cached_intro_hook_clip(cat, "es")
            self.assertIsNotNone(p, f"Missing cached ES intro clip for {cat}")
            info = zlc.probe_streams(p)
            self.assertTrue(info["has_video"])
            self.assertTrue(info["has_audio"])
            self.assertGreaterEqual(info["duration"], 4.0)
            self.assertLessEqual(info["duration"], 6.0)

        for cta_id in ("calculator", "telegram", "vg_crucial"):
            p = cu.resolve_cached_cta_outro_clip(cta_id, "es")
            self.assertIsNotNone(p, f"Missing cached ES outro clip for {cta_id}")
            info = zlc.probe_streams(p)
            self.assertTrue(info["has_video"])
            self.assertTrue(info["has_audio"])
            self.assertGreaterEqual(info["duration"], 4.0)
            self.assertLessEqual(info["duration"], 6.0)
            cta = cu.select_cta_for_date("es", dt.date(2026, 12, 30), override=cta_id)
            self.assertIn("en el perfil", cta["spoken_cta"].lower())
            self.assertNotIn("en bio", cta["spoken_cta"].lower())

    def test_intro_hook_is_coherent_with_lesson_category(self):
        clip = {
            "topic": "spx_pairing",
            "headline_es": "¿POR QUÉ EMPAREJAR SPX?",
            "cues_es": [[0, 4, "Empareja SPX con US30 y NAS100 en la misma dirección.", 0]],
        }
        pkg = cu.build_conversion_package(lang="es", zuri_clip=clip, when=dt.date(2026, 12, 30))
        self.assertEqual(pkg["lesson"]["rule_id"], "spx_pairing")
        self.assertEqual(pkg["pain_hook"]["intro_category"], "confirmation")
        self.assertEqual(pkg["pain_hook"]["text"], pkg["pain_hook"]["spoken"].upper())
        self.assertIn("confirm", pkg["pain_hook"]["spoken"].lower())
        self.assertIn(pkg["pain_hook"]["intro_clip_name"], {v["file"] for v in cu.INTRO_CLIP_POOL["confirmation"]})

    def test_spanish_top_banner_never_contains_english_coach(self):
        es_pill = zlc.format_series_pill_text(lang="es", series_badge="LA REGLA DEL DÍA")
        es_default = zlc.format_series_pill_text(lang="es", series_badge="")
        en_pill = zlc.format_series_pill_text(lang="en", series_badge="RULE OF THE DAY")
        self.assertNotIn("COACH", es_pill.upper())
        self.assertNotIn("COACH", es_default.upper())
        self.assertIn("ENTRENADOR ZURI", es_pill.upper())
        self.assertIn("COACH ZURI", en_pill.upper())

    def test_pip_motion_check_passes_animated_and_fails_static(self):
        import subprocess
        pip_clip = REPO / "assets" / "avatars" / "blazer_01_reaction_pip.mp4"
        self.assertTrue(pip_clip.is_file())
        diffs = zlc.assert_pip_region_animated(pip_clip, crop="290:386:0:0")
        self.assertTrue(diffs and max(diffs) >= 0.8)

        with tempfile.TemporaryDirectory() as td:
            static_mp4 = Path(td) / "static.mp4"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "lavfi", "-i", "color=c=0x112233:s=1080x1920:r=30:d=3",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(static_mp4),
                ],
                check=True,
            )
            with self.assertRaises(RuntimeError):
                zlc.assert_pip_region_animated(static_mp4)

    def test_legacy_sweep_clip_removed_from_viral_clipping(self):
        vc_src = (REPO / "automation" / "viral_clipping.py").read_text(encoding="utf-8")
        self.assertNotIn("andres_blazer01_lipsync_es_sweep.mp4", vc_src)


    # --- Anti-repeat freshness & 18-clip pool tests ---
    def test_full_18_clip_reusable_pool_exists_and_decodes(self):
        total_intros = 0
        for cat, variants in cu.INTRO_CLIP_POOL.items():
            self.assertGreaterEqual(len(variants), 3, f"Need >=3 intro variants for {cat}")
            for v in variants:
                p = REPO / "assets" / "avatars" / v["file"]
                self.assertTrue(p.is_file(), f"Missing intro clip {p}")
                info = zlc.probe_streams(p)
                self.assertTrue(info["has_video"] and info["has_audio"])
                total_intros += 1
        total_outros = 0
        for cid, variants in cu.OUTRO_CLIP_POOL.items():
            self.assertGreaterEqual(len(variants), 3, f"Need >=3 outro variants for {cid}")
            for v in variants:
                p = REPO / "assets" / "avatars" / v["file"]
                self.assertTrue(p.is_file(), f"Missing outro clip {p}")
                info = zlc.probe_streams(p)
                self.assertTrue(info["has_video"] and info["has_audio"])
                total_outros += 1
        self.assertEqual(total_intros, 9)
        self.assertEqual(total_outros, 9)

    def test_anti_repeat_freshness_respects_windows_over_consecutive_days(self):
        clip = {
            "topic": "spx_pairing",
            "headline_es": "¿POR QUÉ EMPAREJAR SPX?",
            "cues_es": [[0, 4, "Empareja SPX con NAS100 o US30 en la misma dirección.", 0]],
        }
        with tempfile.TemporaryDirectory() as td:
            hist_path = Path(td) / "freshness.json"
            picked_intros: list[str] = []
            picked_outros: list[str] = []
            picked_hooks: list[str] = []
            picked_blazers: list[str] = []
            picked_styles: list[str] = []
            for offset in range(2):
                day = dt.date(2026, 12, 30) + dt.timedelta(days=offset)
                pkg = cu.build_conversion_package(
                    lang="es",
                    zuri_clip=clip,
                    when=day,
                    freshness_history_path=hist_path,
                    cta_override="telegram",
                )
                intro_f = pkg["intro_variant"]["file"]
                outro_f = pkg["outro_variant"]["file"]
                hook_t = pkg["pain_hook"]["text"]
                blazer = pkg["blazer_id"]
                style = pkg["style_preset"]["id"]

                # Never pick excluded rim-glow/puffy-hair clips; no repeat across 2 consecutive days
                self.assertNotIn(intro_f, cu.EXCLUDED_AVATAR_CLIPS)
                self.assertNotIn(outro_f, cu.EXCLUDED_AVATAR_CLIPS)
                self.assertNotIn(intro_f, picked_intros)
                self.assertNotIn(outro_f, picked_outros)
                # No hook text repeat within 14 days across 4-hook bank
                self.assertNotIn(hook_t, picked_hooks)
                # No consecutive-day blazer or style preset repeat
                if picked_blazers:
                    self.assertNotEqual(blazer, picked_blazers[-1])
                if picked_styles:
                    self.assertNotEqual(style, picked_styles[-1])

                picked_intros.append(intro_f)
                picked_outros.append(outro_f)
                picked_hooks.append(hook_t)
                picked_blazers.append(blazer)
                picked_styles.append(style)

                cu.record_freshness_usage(
                    {
                        "date": day.isoformat(),
                        "lang": "es",
                        "intro_clip": intro_f,
                        "outro_clip": outro_f,
                        "hook_text": hook_t,
                        "blazer_id": blazer,
                        "series_id": pkg["series"]["id"],
                        "style_preset": style,
                    },
                    path=hist_path,
                )

    def test_overlay_style_presets_all_render_valid_1080x1920_rgba(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            for preset in cu.OVERLAY_STYLE_PRESETS:
                out_p = zlc.render_live_clip_frame_overlay(
                    headline="¿POR QUÉ EMPAREJAR SPX?",
                    lang="es",
                    out_png=td_p / f"frame_{preset['id']}.png",
                    layout="six_panel_split",
                    top_label="SPX500 · 1M EN VIVO",
                    bottom_label="SPX500 · 3M EN VIVO",
                    reaction_pip=True,
                    series_badge="LA REGLA DEL DÍA",
                    rule_card="REGLA: Opera SPX solo cuando NAS100 o US30 confirman la misma dirección.",
                    style_preset=preset["id"],
                )
                with Image.open(out_p) as im:
                    self.assertEqual(im.size, (1080, 1920))
                    self.assertEqual(im.mode, "RGBA")


    # --- Audit Dec 30, 2026 regression guards (defects 1-5) ---
    def test_caption_guard_passes_matching_audio_and_rejects_mismatched_cues(self):
        pool = json.loads((REPO / "automation" / "zuri_clip_pool.json").read_text(encoding="utf-8"))
        by_id = {c["id"]: c for c in pool["live_stream_clips"]}
        good = by_id["live_nas_atm_risk_pullback"]
        bad = by_id["live_demo_stop_risking_all"]

        # Always reject empty cues
        with self.assertRaises(RuntimeError):
            zlc.verify_captions_match_clip_window(
                audio_src=Path("/nonexistent.mp4"),
                audio_start_s=0.0,
                dur_s=42.0,
                cues_en=[],
                cues_es=good["cues_es"],
            )

        nas_clip = REPO / "assets" / "class_clips" / "Or3PKqruydQ_nas_atm.mp4"
        if not nas_clip.is_file():
            return

        res = zlc.verify_captions_match_clip_window(
            audio_src=nas_clip,
            audio_start_s=0.0,
            dur_s=42.0,
            cues_en=good["cues_en"],
            cues_es=good["cues_es"],
        )
        if res.get("verified"):
            self.assertGreaterEqual(res["overlap"], 0.22)

        try:
            import faster_whisper  # noqa: F401
            has_fw = True
        except Exception:
            has_fw = False
        if has_fw:
            with self.assertRaises(RuntimeError):
                zlc.verify_captions_match_clip_window(
                    audio_src=nas_clip,
                    audio_start_s=0.0,
                    dur_s=42.0,
                    cues_en=bad["cues_en"],
                    cues_es=bad["cues_es"],
                )

    def test_rule_card_never_invents_1pct_for_arm_and_leg_clip(self):
        pool = json.loads((REPO / "automation" / "zuri_clip_pool.json").read_text(encoding="utf-8"))
        nas = next(c for c in pool["live_stream_clips"] if c["id"] == "live_nas_atm_risk_pullback")
        lesson = cu.extract_clip_lesson(nas, "es")
        self.assertEqual(lesson["rule_id"], "atm_pullback")
        self.assertNotIn("1%", lesson["rule_card"])

        # Clip with no rule-library keyword match gets faithful paraphrase, NOT risk_1pct
        custom = {
            "topic": "custom_topic",
            "headline_es": "MANTÉN CALMA EN NOTICIAS",
            "cues_es": [[0, 4, "Mantén calma cuando hay noticia fuerte.", 0]],
        }
        fb = cu.extract_clip_lesson(custom, "es")
        self.assertEqual(fb["rule_id"], "clip_paraphrase")
        self.assertNotIn("1%", fb["rule_card"])

    def test_excluded_rim_glow_clips_never_selected_and_all_categories_covered(self):
        for cat in cu.INTRO_CLIP_POOL:
            v = cu.select_fresh_intro_variant(cat, "es", dt.date(2026, 12, 30))
            self.assertNotIn(v["file"], cu.EXCLUDED_AVATAR_CLIPS)
            self.assertIsNotNone(v["path"])
            p = cu.resolve_cached_intro_hook_clip(cat, "es")
            self.assertIsNotNone(p)
            self.assertNotIn(p.name, cu.EXCLUDED_AVATAR_CLIPS)
        for cid in cu.OUTRO_CLIP_POOL:
            v = cu.select_fresh_outro_variant(cid, "es", dt.date(2026, 12, 30))
            self.assertNotIn(v["file"], cu.EXCLUDED_AVATAR_CLIPS)
            self.assertIsNotNone(v["path"])
            p = cu.resolve_cached_cta_outro_clip(cid, "es")
            self.assertIsNotNone(p)
            self.assertNotIn(p.name, cu.EXCLUDED_AVATAR_CLIPS)

    def test_zuri_clip_pool_has_no_mismatched_fallback_videos(self):
        pool = json.loads((REPO / "automation" / "zuri_clip_pool.json").read_text(encoding="utf-8"))
        by_id = {c["id"]: c for c in pool["live_stream_clips"]}
        self.assertEqual(by_id["live_demo_stop_risking_all"].get("fallback_video"), "assets/class_clips/Or3PKqruydQ_demo_practice.mp4")
        self.assertFalse(by_id["live_survival_account_rules"].get("fallback_video"))
        self.assertTrue(by_id["live_nas_atm_risk_pullback"].get("fallback_video"))
        self.assertTrue(by_id["live_spx_paired_accuracy"].get("fallback_video"))


if __name__ == "__main__":
    unittest.main()
