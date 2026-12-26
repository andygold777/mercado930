"""Unit tests for automation/thumbnail_composer.py and Shorts thumbnail wiring."""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "automation"))

import shorts_engine as se
import thumbnail_composer as tc


class TestThumbnailComposer(unittest.TestCase):
    def test_all_four_cinema_scenes_exist_and_are_1080x1920(self):
        for scene in tc.SCENES:
            p = tc.SCENES_DIR / f"{scene}.jpg"
            self.assertTrue(p.exists(), f"missing base scene {p}")
            with Image.open(p) as im:
                self.assertEqual(im.size, (1080, 1920))
            self.assertLess(p.stat().st_size, tc.MAX_YOUTUBE_THUMB_BYTES)

    def test_scene_selection_matches_topic_and_avoids_same_day_repeat(self):
        s_pair = tc.select_scene(title="SPX vs NAS100 correlation before 9:30", lang_hint="") if False else tc.select_scene(
            title="Por qué operar SPX solo vs NAS100 afecta tus entradas",
            topic="spx_nas100_pair",
            date_str="2026-12-26",
            slot="noon",
        )
        self.assertEqual(s_pair, "two_charts")

        s_trap = tc.select_scene(
            title="La trampa de liquidez y barrida de stops",
            topic="liquidity_trap",
            date_str="2026-12-26",
            slot="evening",
        )
        self.assertEqual(s_trap, "caught_trap")

        s_risk = tc.select_scene(
            title="Regla del 1% en tu lotaje y riesgo",
            topic="risk_1pct",
            date_str="2026-12-26",
            slot="morning",
        )
        self.assertEqual(s_risk, "split_1pct")

        # Same topic on same day must avoid repeating already-used scene
        s_next = tc.select_scene(
            title="Regla del 1% en tu lotaje y riesgo",
            topic="risk_1pct",
            date_str="2026-12-26",
            slot="evening",
            used_scenes_today=["split_1pct"],
        )
        self.assertNotEqual(s_next, "split_1pct")
        self.assertIn(s_next, tc.SCENES)

    def test_es_and_en_headlines_are_clean_and_language_pure(self):
        h_es_1 = tc.derive_headline(title="Por Qué Operar SPX Solo Afecta Tus Entradas", lang="es")
        self.assertEqual(h_es_1, "¿SPX SOLO?")
        se.assert_no_english_leak(h_es_1)

        h_es_2 = tc.derive_headline(title="Regla del 1% en tu lotaje antes de las 9:30", lang="es")
        self.assertEqual(h_es_2, "REGLA DEL 1%")
        se.assert_no_english_leak(h_es_2)

        h_es_3 = tc.derive_headline(title="La trampa de liquidez de las 9:30 AM NY", lang="es")
        self.assertEqual(h_es_3, "TRAMPA 9:30")
        se.assert_no_english_leak(h_es_3)

        h_en_1 = tc.derive_headline(title="Why Trading SPX Alone Hurts Your Entries", lang="en")
        self.assertEqual(h_en_1, "SPX ALONE?")

        h_en_2 = tc.derive_headline(title="The 1% Risk Rule Before the Open", lang="en")
        self.assertEqual(h_en_2, "THE 1% RULE")

        # Forbidden profit/dollar terms stripped from fallback headlines
        h_clean = tc.derive_headline(title="Gana $5000 profit million en bolsa", lang="es")
        self.assertNotIn("$", h_clean)
        self.assertNotIn("PROFIT", h_clean)
        self.assertNotIn("MILLION", h_clean)

    def test_compose_short_thumbnail_outputs_valid_1080x1920_jpeg_under_2mb(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "short_thumb.jpg"
            res = tc.compose_short_thumbnail(
                out,
                title="La trampa de liquidez de las 9:30 AM NY",
                lang="es",
                date_str="2026-12-26",
                slot="noon",
            )
            self.assertTrue(out.exists())
            self.assertEqual(res["thumbnail_scene"], "caught_trap")
            self.assertEqual(res["thumbnail_headline"], "TRAMPA 9:30")
            self.assertLess(out.stat().st_size, tc.MAX_YOUTUBE_THUMB_BYTES)
            with Image.open(out) as im:
                self.assertEqual(im.size, (1080, 1920))
                self.assertEqual(im.format, "JPEG")

    def test_upload_youtube_thumbnail_posts_jpeg_and_is_nonfatal_on_403(self):
        with tempfile.TemporaryDirectory() as tmp:
            thumb = Path(tmp) / "t.jpg"
            Image.new("RGB", (108, 192), (10, 20, 30)).save(thumb, "JPEG")

            fake_resp = mock.MagicMock()
            fake_resp.status = 200
            fake_resp.read.return_value = b"{}"
            fake_resp.__enter__.return_value = fake_resp

            with mock.patch.object(se, "refresh_youtube_token", return_value="tok123"), \
                 mock.patch.object(se.urllib.request, "urlopen", return_value=fake_resp) as m_open:
                ok = se.upload_youtube_thumbnail("vidXYZ", thumb)
                self.assertTrue(ok)
                req = m_open.call_args[0][0]
                self.assertIn("thumbnails/set", req.full_url)
                self.assertIn("videoId=vidXYZ", req.full_url)
                self.assertEqual(req.get_header("Content-type"), "image/jpeg")

            err_403 = se.urllib.error.HTTPError(
                "https://www.googleapis.com/upload/youtube/v3/thumbnails/set",
                403, "Forbidden", {}, io.BytesIO(b"channel not verified"),
            )
            with mock.patch.object(se, "refresh_youtube_token", return_value="tok123"), \
                 mock.patch.object(se.urllib.request, "urlopen", side_effect=err_403):
                ok_fail = se.upload_youtube_thumbnail("vidXYZ", thumb)
                self.assertFalse(ok_fail)


if __name__ == "__main__":
    unittest.main()
