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
        es = cu.extract_clip_lesson(clip, "es")
        en = cu.extract_clip_lesson(clip, "en")
        self.assertEqual(es["rule_id"], "spx_pairing")
        self.assertIn("SPX", es["rule_card"])
        self.assertIn("Cómo aplicarlo mañana", es["apply_tomorrow"])
        self.assertEqual(en["rule_id"], "spx_pairing")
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
                self.assertEqual(cta["id"], want_id, f"day={day} lang={lang}")
                self.assertIn("t.me/mercado930_bot?start=", cta["deeplink"])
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


if __name__ == "__main__":
    unittest.main()
