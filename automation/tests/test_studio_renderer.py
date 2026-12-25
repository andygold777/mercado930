#!/usr/bin/env python3
"""Unit tests for automation/studio_renderer.py (ES & EN studio default engine)."""
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import daily_recap_seo as recap_seo  # noqa: E402
import shorts_engine as se  # noqa: E402
import studio_renderer as sr  # noqa: E402

BANNED_RPG_RE = re.compile(r"\b(guild|quest|raid|gremio)\b", re.I)
HYPE_RE = re.compile(r"\b(guaranteed|garantizado|100%\s*win|sin\s*riesgo|dinero\s*fácil)\b", re.I)


class StudioClipDiscoveryTests(unittest.TestCase):
    def test_bundled_repo_clips_exist_and_compact(self):
        clips_dir = sr.DEFAULT_REPO_CLIPS_DIR
        self.assertTrue(clips_dir.is_dir(), f"Missing bundled clips dir: {clips_dir}")
        found = sr.discover_andres_clips(clips_dir)
        self.assertEqual([p.name for p in found], list(sr.ANDRES_CLIP_NAMES))
        total_bytes = 0
        for p in found:
            size = p.stat().st_size
            self.assertGreater(size, 100_000)
            self.assertLessEqual(size, 3 * 1024 * 1024, f"{p.name} exceeds 3 MB")
            total_bytes += size
        self.assertLessEqual(total_bytes, 12 * 1024 * 1024)

    def test_deterministic_rotation_across_consecutive_days(self):
        picks = [
            sr.select_andres_clip(f"2026-12-{day:02d}", episode=1, clips_dir=sr.DEFAULT_REPO_CLIPS_DIR).name
            for day in (21, 22, 23, 24)
        ]
        self.assertEqual(len(set(picks)), 4, f"Expected 4 distinct clips over 4 days, got {picks}")
        # Deterministic repeat
        self.assertEqual(
            sr.select_andres_clip("2026-12-24", episode=1, clips_dir=sr.DEFAULT_REPO_CLIPS_DIR).name,
            picks[3],
        )

    def test_env_and_explicit_override_and_missing_fallback(self):
        td = Path(tempfile.mkdtemp(prefix="studio_clips_"))
        try:
            custom = td / "custom"
            custom.mkdir()
            (custom / "loop_hook.mp4").write_bytes(b"fake-mp4-data")
            with mock.patch.dict(os.environ, {"MERCADO930_CLIPS_DIR": str(custom)}):
                clips = sr.discover_andres_clips()
                self.assertEqual([p.name for p in clips], ["loop_hook.mp4"])

            empty = td / "empty"
            empty.mkdir()
            with mock.patch.object(sr, "DEFAULT_REPO_CLIPS_DIR", empty), \
                 mock.patch.object(sr, "FALLBACK_WORKSPACE_CLIPS_DIR", empty), \
                 mock.patch.dict(os.environ, {"MERCADO930_CLIPS_DIR": ""}):
                self.assertIsNone(sr.select_andres_clip("2026-12-24", clips_dir=empty))
        finally:
            shutil.rmtree(td, ignore_errors=True)


class StudioComplianceTests(unittest.TestCase):
    def test_male_voices_and_headers_and_formulas(self):
        es = sr.get_studio_config("es")
        en = sr.get_studio_config("en")
        self.assertEqual(es["voice"], "es-MX-JorgeNeural")
        self.assertEqual(en["voice"], "en-US-AndrewNeural")
        self.assertEqual(es["series_label"], "RECAP 9:30 NY")
        self.assertEqual(en["series_label"], "NY OPEN PLAYBOOK")
        self.assertEqual(es["risk_formula"], "LOTAJE = RIESGO ($) / DISTANCIA STOP")
        self.assertEqual(en["risk_formula"], "LOT SIZE = RISK ($) / STOP DISTANCE")
        self.assertEqual(es["disclaimer"], "Solo educativo.")
        self.assertEqual(en["disclaimer"], "Educational only.")
        self.assertIn("en el perfil", es["cta_button"].lower())
        self.assertNotIn("en bio", es["cta_button"].lower())

    def test_spanish_episodes_zero_english_leaks_and_zero_en_bio(self):
        es = sr.get_studio_config("es")
        for key in (
            "chart_pill_left", "chart_pill_right_early", "chart_pill_right_late",
            "trap_pill", "atm_pill", "stop_pill", "entry_pill",
            "risk_eyebrow", "risk_big", "risk_formula",
            "cta_title_1", "cta_title_2", "cta_sub", "cta_button", "disclaimer", "cover_sub",
        ):
            val = es[key]
            se.assert_no_english_leak(val)
            self.assertNotIn("en bio", val.lower())
            self.assertIsNone(BANNED_RPG_RE.search(val))
            self.assertIsNone(HYPE_RE.search(val))

        for ep in es["episodes"]:
            blob = " ".join(
                [ep["cover_h1"], ep["cover_h2"]]
                + list(ep["summary_bullets"])
                + [s["text"] for s in ep["scenes"]]
            )
            se.assert_no_english_leak(blob)
            self.assertNotIn("en bio", blob.lower())
            self.assertIsNone(BANNED_RPG_RE.search(blob))
            self.assertIsNone(HYPE_RE.search(blob))

    def test_english_episodes_strict_compliance(self):
        en = sr.get_studio_config("en")
        for ep in en["episodes"]:
            blob = " ".join(
                [ep["cover_h1"], ep["cover_h2"]]
                + list(ep["summary_bullets"])
                + [s["text"] for s in ep["scenes"]]
            )
            self.assertIsNone(BANNED_RPG_RE.search(blob))
            self.assertIsNone(HYPE_RE.search(blob))

    def test_normalize_ticker_words(self):
        raw = [
            {"text": "nas", "start": 0.0, "end": 0.2},
            {"text": "100,", "start": 0.2, "end": 0.4},
            {"text": "u.s.", "start": 0.5, "end": 0.7},
            {"text": "30", "start": 0.7, "end": 0.9},
            {"text": "spx", "start": 1.0, "end": 1.2},
            {"text": "atm.", "start": 1.2, "end": 1.4},
        ]
        norm = sr.normalize_ticker_words(raw)
        self.assertEqual([w["text"] for w in norm], ["NAS100,", "US30", "SPX", "ATM."])


class StudioCoverAndWiringTests(unittest.TestCase):
    def test_generate_cover_es_and_en(self):
        td = Path(tempfile.mkdtemp(prefix="studio_cover_"))
        try:
            for lang in ("es", "en"):
                cfg = sr.get_studio_config(lang)
                ep, ep_num = sr.select_studio_episode(lang, "2026-12-24")
                out_png = td / f"cover_{lang}.png"
                sr.generate_studio_cover(out_png, cfg, ep, ep_num)
                self.assertTrue(out_png.is_file())
                with Image.open(out_png) as im:
                    self.assertEqual(im.size, (1080, 1920))
        finally:
            shutil.rmtree(td, ignore_errors=True)

    def test_shorts_engine_cli_flags(self):
        args = se.parse_args(["--lang", "en", "--engine", "studio", "--clips-dir", "/tmp/clips", "--episode", "2"])
        self.assertEqual(args.engine, "studio")
        self.assertEqual(args.lang, "en")
        self.assertEqual(args.clips_dir, "/tmp/clips")
        self.assertEqual(args.episode, "2")

    def test_daily_recap_seo_accepts_studio_meta(self):
        ep, _ = sr.select_studio_episode("es", "2026-12-24")
        meta = {
            "lang": "es",
            "date": "2026-12-24",
            "youtube_id": "4s85TRxwajs",
            "youtube_title": "RECAP 9:30 NY · SPX",
            "instrument": "SPX",
            "hook_id": ep["hook_id"],
            "summary_bullets": ep["summary_bullets"],
            "engine_version": "v10_studio",
        }
        recap = recap_seo.meta_from_short(meta)
        self.assertIsNotNone(recap)
        self.assertEqual(recap["video_id"], "4s85TRxwajs")
        self.assertEqual(recap["date"], "2026-12-24")
        self.assertTrue(recap["summary_bullets"])


if __name__ == "__main__":
    unittest.main()
