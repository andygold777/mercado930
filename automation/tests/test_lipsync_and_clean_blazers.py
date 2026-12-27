#!/usr/bin/env python3
"""Tests for clean VG blazer portraits, dynamic first-sentence hook duration, and lip-sync / Ken Burns fallback."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

AUTOMATION_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = AUTOMATION_DIR.parent
if str(AUTOMATION_DIR) not in sys.path:
    sys.path.insert(0, str(AUTOMATION_DIR))

import lipsync_hook as lh
import shorts_engine as se
import viral_clipping as vc


class TestLipsyncAndCleanBlazers(unittest.TestCase):
    def test_all_five_clean_blazer_portraits_exist_at_1080x1920(self):
        blazers_dir = REPO_ROOT / "assets" / "thumbnails" / "blazers"
        for blazer_id in vc.BLAZER_WARDROBE:
            p = blazers_dir / f"{blazer_id}.jpg"
            self.assertTrue(p.is_file(), f"Missing clean blazer portrait: {p}")
            self.assertGreater(p.stat().st_size, 50_000, f"Blazer portrait unexpectedly tiny: {p}")
            dims = subprocess.check_output(
                [
                    "ffprobe", "-v", "error", "-select_streams", "v:0",
                    "-show_entries", "stream=width,height", "-of", "csv=p=0", str(p),
                ],
                text=True,
            ).strip()
            self.assertEqual(dims, "1080,1920", f"Expected 1080x1920 for {p}, got {dims}")

    def test_split_first_sentence(self):
        spoken = (
            "A las nueve y media el precio barre el mínimo previo para sacar stops débiles. "
            "El novato vende en pánico justo en el piso."
        )
        first, rest = lh.split_first_sentence(spoken)
        self.assertEqual(
            first,
            "A las nueve y media el precio barre el mínimo previo para sacar stops débiles.",
        )
        self.assertEqual(rest, "El novato vende en pánico justo en el piso.")

    def test_dynamic_hook_duration_aligns_to_word_boundary_first_sentence(self):
        spoken = (
            "A las nueve y media el precio barre el mínimo previo para sacar stops débiles. "
            "El novato vende en pánico justo en el piso."
        )
        word_timings = [
            {"text": "A", "start": 0.10, "end": 0.21},
            {"text": "las", "start": 0.22, "end": 0.43},
            {"text": "nueve", "start": 0.44, "end": 0.67},
            {"text": "y", "start": 0.69, "end": 0.76},
            {"text": "media", "start": 0.77, "end": 1.05},
            {"text": "el", "start": 1.06, "end": 1.15},
            {"text": "precio", "start": 1.16, "end": 1.47},
            {"text": "barre", "start": 1.49, "end": 1.72},
            {"text": "el", "start": 1.73, "end": 1.81},
            {"text": "mínimo", "start": 1.82, "end": 2.17},
            {"text": "previo", "start": 2.18, "end": 2.55},
            {"text": "para", "start": 2.56, "end": 2.76},
            {"text": "sacar", "start": 2.77, "end": 3.11},
            {"text": "stops", "start": 3.12, "end": 3.55},
            {"text": "débiles", "start": 3.56, "end": 4.11},
            {"text": "El", "start": 4.91, "end": 5.08},
            {"text": "novato", "start": 5.09, "end": 5.43},
        ]
        dur = lh.compute_first_sentence_hook_duration(spoken, word_timings, audio_dur=13.34)
        # End of "débiles" (4.11s) + 0.15s breath pause = 4.26s, well above 3.8s and never 2.2s
        self.assertGreaterEqual(dur, 3.8)
        self.assertLessEqual(dur, 6.0)
        self.assertAlmostEqual(dur, 4.26, places=2)

    def test_dynamic_hook_duration_proportional_fallback_never_cuts_at_2_2s(self):
        spoken = (
            "La primera vela de Nueva York casi siempre amaga hacia un lado para atrapar impacientes. "
            "Si persigues el primer impulso sin cierre confirmado, entras tarde y con stop caro."
        )
        dur = lh.compute_first_sentence_hook_duration(spoken, [], audio_dur=13.5)
        self.assertGreaterEqual(dur, 3.8)
        self.assertLessEqual(dur, 6.0)

    def test_zuri_hook_duration_never_cuts_at_2_2s(self):
        cues = [
            (0.0, 1.4, "ONE", 0),
            (1.4, 2.8, "TWO", 0),
            (2.8, 4.3, "THREE", 0),
            (4.3, 6.0, "FOUR", 0),
        ]
        dur = lh.compute_zuri_hook_duration(cues, total_dur=16.0)
        self.assertGreaterEqual(dur, 3.8)
        self.assertAlmostEqual(dur, 4.3, places=2)

    def test_closed_mouth_ken_burns_fallback_renders_clean_1080x1920_mp4(self):
        portrait = lh.resolve_blazer_portrait_path("blazer_01_charcoal_white")
        self.assertIsNotNone(portrait)
        with tempfile.TemporaryDirectory() as td:
            out_mp4 = Path(td) / "kb_hook.mp4"
            lh.render_closed_mouth_ken_burns_hook(portrait, 1.2, out_mp4)
            self.assertTrue(out_mp4.is_file())
            dims = subprocess.check_output(
                [
                    "ffprobe", "-v", "error", "-select_streams", "v:0",
                    "-show_entries", "stream=width,height", "-of", "csv=p=0", str(out_mp4),
                ],
                text=True,
            ).strip()
            self.assertEqual(dims, "1080,1920")
            self.assertFalse(lh.clip_has_audio(out_mp4))

    def test_no_out_of_sync_talking_mouth_fallback_in_pure_zuri_or_candle_breakdown(self):
        src = (AUTOMATION_DIR / "viral_clipping.py").read_text(encoding="utf-8")
        # Ensure we never pass resolve_andres_hook_path(...) as intro_blazer_clip
        self.assertNotIn("blazer_clip = resolve_andres_hook_path", src)
        self.assertNotIn("intro_blazer_dur=2.2", src)
        self.assertNotIn("intro_blazer_dur=2.4", src)
        # Ensure closed-mouth Ken Burns portrait parameter is wired
        self.assertIn("intro_blazer_portrait=", src)

    def test_shorts_engine_cli_accepts_creator_hook_clip(self):
        args = se.parse_args(["--lang", "es", "--dry-run", "--creator-hook-clip", "/tmp/fake_hook.mp4"])
        self.assertEqual(args.creator_hook_clip, "/tmp/fake_hook.mp4")


if __name__ == "__main__":
    unittest.main()
