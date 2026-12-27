"""Regression tests for VG blazer wardrobe across all formats/thumbnails and Shorts polish fixes."""
from __future__ import annotations

import datetime as dt
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageChops

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "automation"))

import documentary_craft as dc
import thumbnail_composer as tc
import viral_clipping as vc


class TestBlazerWardrobeAndShortsPolish(unittest.TestCase):
    def test_all_five_vg_blazer_thumbnails_exist_and_rotate_across_all_formats(self):
        self.assertEqual(len(tc.BLAZER_LOOKS), 5)
        for blazer in tc.BLAZER_LOOKS:
            p = tc.BLAZERS_DIR / f"{blazer}.jpg"
            self.assertTrue(p.exists(), f"Missing VG blazer thumbnail base: {p}")
            with Image.open(p) as im:
                self.assertEqual(im.size, (1080, 1920))
            self.assertLess(p.stat().st_size, tc.MAX_YOUTUBE_THUMB_BYTES)

        # Verify all 3 formats select an approved VG blazer look (never falling back to old henley)
        legacy_henley = Image.open(tc.SCENES_DIR / "caught_trap.jpg").convert("RGB")
        try:
            seen_blazers: set[str] = set()
            with tempfile.TemporaryDirectory() as td:
                for idx, fmt in enumerate(("reaction", "pure_zuri", "candle_breakdown")):
                    out = Path(td) / f"thumb_{fmt}.jpg"
                    res = tc.compose_short_thumbnail(
                        out,
                        title="La trampa de liquidez de las 9:30 AM NY",
                        topic="liquidity_sweep",
                        format_used=fmt,
                        lang="es",
                        date_str=f"2026-12-{20 + idx:02d}",
                        slot="midday_recap",
                    )
                    self.assertIn(res["thumbnail_blazer"], tc.BLAZER_LOOKS)
                    seen_blazers.add(res["thumbnail_blazer"])
                    # Ensure rendered output is NOT the legacy charcoal henley scene
                    with Image.open(out) as rendered:
                        diff = ImageChops.difference(rendered.convert("RGB"), legacy_henley)
                        bbox = diff.getbbox()
                        self.assertIsNotNone(bbox)
                        # Check lower chest region (y=1200..1800) differs significantly from legacy henley
                        crop_diff = diff.crop((200, 1200, 880, 1800))
                        mean_diff = sum(crop_diff.tobytes()[0::3]) / (680 * 600)
                        self.assertGreater(mean_diff, 15.0, f"{fmt} thumbnail fell back to legacy henley!")
            self.assertGreaterEqual(len(seen_blazers), 2)
        finally:
            legacy_henley.close()

        # Verify all 5 blazers are reachable via shirt/hook rotation
        mapped_blazers = {vc.blazer_for_shirt(s) for s in vc.SHIRT_ORDER}
        self.assertEqual(mapped_blazers, set(vc.BLAZER_WARDROBE))

    def test_caption_sync_preserves_every_spoken_word_including_debiles(self):
        sweep_script = next(s for s in vc.BREAKDOWN_SCRIPTS["es"] if s["id"] == "es_liquidity_sweep")
        spoken = sweep_script["spoken"]
        self.assertIn("débiles", spoken.lower())

        # Simulate Edge-TTS WordBoundary timings for every spoken word
        words = spoken.split()
        fake_timings = [
            {"text": w, "start": i * 0.35, "end": (i + 1) * 0.35 - 0.03}
            for i, w in enumerate(words)
        ]
        audio_dur = len(words) * 0.35 + 0.2
        cues = dc.build_verbatim_cues_from_word_timings(spoken, fake_timings, audio_dur, lang="es")
        self.assertTrue(cues)

        emitted = " ".join(c[2] for c in cues)
        self.assertIn("DÉBILES", emitted)

        # Verify 100% verbatim word preservation across ALL ES and EN breakdown scripts
        norm = lambda s: [m.group(0).lower() for m in re.finditer(r"[0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+", s)]
        for lang in ("es", "en"):
            for sc in vc.BREAKDOWN_SCRIPTS[lang]:
                c_out = dc.build_verbatim_cues_from_word_timings(sc["spoken"], None, 16.0, lang=lang)
                self.assertEqual(
                    norm(" ".join(c[2] for c in c_out)),
                    norm(sc["spoken"]),
                    f"Dropped or altered words in {sc['id']}",
                )
                # Monotonic non-overlapping timestamps
                for prev, nxt in zip(c_out, c_out[1:]):
                    self.assertLessEqual(prev[0], prev[1])
                    self.assertLessEqual(prev[1], nxt[0] + 0.001)

    def test_off_topic_stock_brolls_and_keywords_are_excluded(self):
        banned = {
            "broll_bamboo_sunlight",
            "broll_chess_patience",
            "broll_free_throw_swish",
            "broll_athlete_training",
            "broll_storm_lighthouse",
            "broll_highway_sunrise",
        }
        self.assertTrue(banned.issubset(vc.BANNED_OFFTOPIC_BROLL_IDS))
        self.assertTrue(set(vc.OPUS_BROLL_IDS).isdisjoint(banned))

        for bid in banned:
            self.assertIsNone(vc.resolve_opus_broll_path(bid), f"Banned B-roll {bid} must resolve to None")

        avail_stems = {p.stem for p in vc._available_brolls()}
        self.assertTrue(avail_stems.isdisjoint(banned), f"Banned B-rolls leaked into _available_brolls: {avail_stems & banned}")

        # CTA backdrop must strictly be on-theme (never basketball/bamboo/chess)
        cta_clip = vc._select_cta_backdrop_clip()
        self.assertIsNotNone(cta_clip)
        self.assertNotIn(cta_clip.stem, banned)

        # zuri_clip_pool.json must contain zero banned B-roll references
        manifest = vc.load_zuri_manifest()
        for clip in manifest["clips"]:
            for cue in clip.get("broll_cues") or []:
                self.assertNotIn(cue[2], banned, f"Clip {clip['id']} still references banned B-roll {cue[2]}")

        # Off-topic phrases must never resolve to banned IDs
        for phrase in ("bamboo roots", "chess game", "free throw basketball", "athlete gym"):
            resolved = vc.match_opus_broll_for_text(phrase)
            self.assertIn(resolved, vc.OPUS_BROLL_IDS)
            self.assertNotIn(resolved, banned)

    def test_seamless_concat_has_zero_black_frame_gap_before_cta(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            clip_a = work / "body.mp4"
            clip_b = work / "cta.mp4"
            joined = work / "joined.mp4"

            # Create two bright non-black clips with slightly mismatched audio/video lengths
            # (exact condition that triggered black-frame padding under raw -f concat)
            subprocess.run([
                "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=#1e3a5f:s=1080x1920:r=30:d=1.6",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1.9",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-ar", "48000", "-ac", "2", str(clip_a),
            ], check=True, capture_output=True)
            subprocess.run([
                "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=#2d4a3e:s=1080x1920:r=30:d=1.2",
                "-f", "lavfi", "-i", "sine=frequency=520:sample_rate=48000:duration=1.2",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-ar", "48000", "-ac", "2", str(clip_b),
            ], check=True, capture_output=True)

            vc._concat_clips_seamless([clip_a, clip_b], joined, xfade_dur=0.18)
            self.assertTrue(joined.is_file())

            # Run ffmpeg blackdetect over the joined video — must find ZERO black frames!
            bd = subprocess.run([
                "ffmpeg", "-i", str(joined),
                "-vf", "blackdetect=d=0.03:pix_th=0.10",
                "-an", "-f", "null", "-",
            ], check=True, capture_output=True, text=True)
            self.assertNotIn("black_start:", bd.stderr, f"Unexpected black flash detected: {bd.stderr}")


if __name__ == "__main__":
    unittest.main()
