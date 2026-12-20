#!/usr/bin/env python3
"""Unit tests for the Coach Zuri clipper + faceless Shorts engine."""
from __future__ import annotations

import array
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import shorts_engine as se  # noqa: E402

ET = ZoneInfo("America/New_York")


class SourcesTests(unittest.TestCase):
    def test_default_channel_and_clip_window(self):
        src = se.load_sources()
        self.assertEqual(src["channel_url"], "https://youtube.com/@vectorgames_")
        self.assertEqual(src["clip_duration_min"], 25)
        self.assertEqual(src["clip_duration_max"], 35)
        self.assertGreaterEqual(src["clip_duration_default"], 25)
        self.assertLessEqual(src["clip_duration_default"], 35)


class ScheduleTests(unittest.TestCase):
    def test_monday_eleven(self):
        now = dt.datetime(2026, 12, 21, 11, 5, tzinfo=ET)
        self.assertTrue(se.scheduled_window_ok(now))

    def test_tuesday_skips(self):
        now = dt.datetime(2026, 12, 22, 11, 0, tzinfo=ET)
        self.assertFalse(se.scheduled_window_ok(now))

    def test_wrong_hour_skips(self):
        now = dt.datetime(2026, 12, 21, 9, 0, tzinfo=ET)
        self.assertFalse(se.scheduled_window_ok(now))


class OverlayAndSlideTests(unittest.TestCase):
    def test_hud_overlay_is_vertical(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = se.render_hud_overlay("es", Path(tmp) / "hud.png")
            with Image.open(path) as im:
                self.assertEqual(im.size, (1080, 1920))
                self.assertEqual(im.mode, "RGBA")

    def test_faceless_slide_is_vertical(self):
        slide = se.faceless_script("es")[0]
        with tempfile.TemporaryDirectory() as tmp:
            path = se.render_faceless_slide(slide, 0, 6, "es", Path(tmp) / "s.png")
            with Image.open(path) as im:
                self.assertEqual(im.size, (1080, 1920))

    def test_scripts_include_disclaimer(self):
        es = " ".join(s["body"] + s["caption"] for s in se.faceless_script("es"))
        en = " ".join(s["body"] + s["caption"] for s in se.faceless_script("en"))
        self.assertIn("capital", es.lower())
        self.assertIn("capital", en.lower())
        self.assertIn("15%", es)
        self.assertIn("15%", en)


class AudioWindowTests(unittest.TestCase):
    def test_picks_loudest_window(self):
        sr = 16000
        duration = 40.0
        n = int(sr * duration)
        samples = array.array("h", [200] * n)
        # loud burst from t=18s to t=28s
        for i in range(int(18 * sr), int(28 * sr)):
            samples[i] = 20000
        start = se.pick_energy_window(samples, sr, duration, 10.0)
        self.assertGreaterEqual(start, 12.0)
        self.assertLessEqual(start, 22.0)

    def test_short_source_starts_at_zero(self):
        sr = 16000
        samples = array.array("h", [1000] * (sr * 8))
        self.assertEqual(se.pick_energy_window(samples, sr, 8.0, 30.0), 0.0)


class SrtTests(unittest.TestCase):
    def test_slice_shifts_timestamps(self):
        raw = (
            "1\n00:00:10,000 --> 00:00:12,000\nHola raid\n\n"
            "2\n00:00:40,000 --> 00:00:42,000\nFuera\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "in.srt"
            dest = Path(tmp) / "out.srt"
            src.write_text(raw, encoding="utf-8")
            out = se.slice_srt(src, 9.0, 10.0, dest)
            self.assertIsNotNone(out)
            text = dest.read_text(encoding="utf-8")
            self.assertIn("Hola raid", text)
            self.assertNotIn("Fuera", text)
            self.assertIn("00:00:01,000", text)


class CaptionTests(unittest.TestCase):
    def test_tiktok_caption_has_cta_and_disclaimer(self):
        cap = se.tiktok_caption("es", "faceless")
        self.assertIn("@mercado930", cap)
        self.assertIn("#Shorts", cap)
        self.assertIn("financiero", cap.lower())
        yt = se.youtube_snippet("es", "clip")
        self.assertIn("#Shorts", yt["title"])
        self.assertLessEqual(len(yt["title"]), 100)

    def test_ambient_wav_duration(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = se.write_ambient_wav(Path(tmp) / "bed.wav", 2.0)
            self.assertAlmostEqual(se.wav_duration(path), 2.0, places=1)


class CliTests(unittest.TestCase):
    def test_scheduled_skip(self):
        rc = se.main(["--scheduled", "--now", "2026-12-22T11:00:00", "--dry-run"])
        self.assertEqual(rc, 0)

    def test_sources_json_is_valid(self):
        data = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
        self.assertIn("youtube.com/@vectorgames_", data["channel_url"])


if __name__ == "__main__":
    unittest.main()
