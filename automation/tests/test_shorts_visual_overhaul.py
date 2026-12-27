#!/usr/bin/env python3
"""Regression tests for the daily Shorts visual overhaul (v5).

Verifies:
1. No frozen static portrait host in unattended candle_breakdown / pure_zuri video body.
2. True ~9:16 single-panel chart crop boxes (zero 16:9 letterboxing, zero 3-chart stacking).
3. Cohesive dark moody B-roll allowlist/denylist + strict anti-repeat B-roll selection.
4. Lower safe zone captions (y~1375-1530px) unobstructed from central candles.
5. Natural varied beat-synced pacing (no robotic 4s/2s loop).
6. Standing rules: 40-55s (<=59s), single voice, compliance, Higgsfield Muse + Nano Banana defaults.
"""
from __future__ import annotations

import inspect
import sys
import tempfile
import unittest
from pathlib import Path

AUTOMATION_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = AUTOMATION_DIR.parent
if str(AUTOMATION_DIR) not in sys.path:
    sys.path.insert(0, str(AUTOMATION_DIR))

import lipsync_hook as lh
import viral_clipping as vc


class TestShortsVisualOverhaul(unittest.TestCase):
    def test_no_static_portrait_host_in_unattended_candle_breakdown_or_pure_zuri(self):
        src = inspect.getsource(vc.render_viral_short)
        self.assertNotIn("intro_blazer_portrait=(None if valid_custom_hook is not None else blazer_portrait)", src)
        self.assertNotIn("intro_blazer_portrait=(None if lipsync_clip is not None else blazer_portrait)", src)
        self.assertIn('hook_mode = "live_chart_cold_open"', src)
        self.assertIn("intro_blazer_portrait=None", src)

    def test_chart_crops_are_true_single_panel_9x16_boxes(self):
        target_ratio = 9.0 / 16.0
        # 1920x1080 Coach Zuri multi-chart recordings: each crop must isolate ONE panel (height <= 230px)
        for key, (cw, ch, cx, cy) in vc.CHART_CROPS.items():
            ratio = cw / ch
            self.assertAlmostEqual(ratio, target_ratio, delta=0.02, msg=f"{key} not 9:16: {cw}x{ch}")
            self.assertLessEqual(ch, 230, f"{key} too tall (would stack multiple charts): ch={ch}")
            self.assertGreaterEqual(cy, 170, f"{key} overlaps top banner: cy={cy}")
            self.assertLessEqual(cy + ch, 855, f"{key} overlaps Windows taskbar: cy+ch={cy+ch}")
            self.assertLessEqual(cx + cw, 1650, f"{key} overlaps right QR/sidebar: cx+cw={cx+cw}")

        # 1080x492 single-panel TradingView charts: exact 9:16 vertical window
        self.assertGreaterEqual(len(vc.SINGLE_PANEL_CHART_CROPS), 4)
        for cw, ch, cx, cy in vc.SINGLE_PANEL_CHART_CROPS:
            ratio = cw / ch
            self.assertAlmostEqual(ratio, target_ratio, delta=0.01)
            self.assertEqual(ch, 492)
            self.assertLessEqual(cx + cw, 1080)
            self.assertEqual(cy, 0)

        # Repo single-panel chart assets must be included in _available_chart_sources
        sources = vc._available_chart_sources({"chart_sources": []})
        self.assertGreaterEqual(len(sources), 6)
        self.assertTrue(all(p.is_file() for p in sources))

    def test_dark_moody_broll_pool_excludes_all_bright_and_offtopic_clips(self):
        banned_clips = {
            "hf_bright_glass_trading_loft",
            "hf_morning_coffee_journal",
            "hf_morning_desk_sunlight",
            "hf_ny_morning_blue_sky",
            "hf_nyse_atrium_gold",
            "broll_focused_risk_plan",
            "broll_trading_journal",
            "broll_bamboo_sunlight",
            "broll_chess_patience",
            "broll_free_throw_swish",
            "broll_athlete_training",
            "broll_storm_lighthouse",
            "broll_highway_sunrise",
        }
        brolls = vc._available_brolls()
        self.assertGreaterEqual(len(brolls), 10)
        stems = {p.stem for p in brolls}
        self.assertTrue(stems.isdisjoint(banned_clips), f"Banned/bright clips leaked: {stems & banned_clips}")

        # CTA backdrop must also never pick empty lobby or off-topic clips
        cta = vc._select_cta_backdrop_clip()
        self.assertIsNotNone(cta)
        self.assertNotIn(cta.stem, banned_clips)

    def test_strict_anti_repeat_broll_selection(self):
        pool = vc._available_brolls()
        used: set[str] = set()
        picked: list[str] = []
        # Even if the same preferred clip is requested repeatedly, anti-repeat guarantees unique picks
        for _ in range(len(pool)):
            chosen = vc._pick_unused_dark_broll(pool[0], pool, used)
            self.assertIsNotNone(chosen)
            picked.append(chosen.stem)
        self.assertEqual(len(picked), len(set(picked)), "Duplicate B-roll selected!")
        # Once exhausted, returns None so caller falls back to a zoomed chart cut instead of repeating
        self.assertIsNone(vc._pick_unused_dark_broll(pool[0], pool, used))

    def test_captions_in_lower_safe_zone_and_varied_timeline_rhythm(self):
        with tempfile.TemporaryDirectory() as td:
            ass_path = vc.build_viral_ass([(0.0, 2.0, "ESPERA EL CIERRE", 2)], Path(td) / "test.ass")
            text = ass_path.read_text(encoding="utf-8")
            # MarginV=390 -> bottom at y=1530px (above Shorts UI 1580+, below central candles)
            self.assertIn(",80,80,390,1", text)

        tl = vc.build_opus_timeline(
            46.0,
            broll_cues=None,
            beat_boundaries=[4.3, 9.2, 14.8, 21.1, 27.5, 34.0, 40.5],
            mix_broll=True,
        )
        self.assertEqual(tl[0]["kind"], "chart")
        self.assertGreaterEqual(tl[0]["end"] - tl[0]["start"], 3.0)
        self.assertAlmostEqual(tl[-1]["end"], 46.0, places=2)
        chart_durs = {round(s["end"] - s["start"], 1) for s in tl if s["kind"] == "chart"}
        self.assertGreaterEqual(len(chart_durs), 3, "Timeline pacing is too rigid/robotic")
        self.assertTrue(any(s["kind"] == "broll" for s in tl))

    def test_standing_rules_duration_voice_compliance_and_higgsfield_defaults(self):
        self.assertGreaterEqual(vc.SHORT_TARGET_MIN_S, 38.0)
        self.assertLessEqual(vc.SHORT_TARGET_MAX_S, 59.0)
        self.assertEqual(vc.TTS_VOICE["es"], "es-MX-JorgeNeural")
        self.assertEqual(vc.TTS_VOICE["en"], "en-US-AndrewNeural")
        self.assertEqual(vc.CLOSING_DISCLAIMER["es"], "Solo educativo.")
        self.assertEqual(vc.CLOSING_DISCLAIMER["en"], "Educational only.")
        self.assertEqual(lh.HIGGSFIELD_VIDEO_MODEL, "muse_video_2_0")
        self.assertEqual(lh.HIGGSFIELD_PHOTO_MODEL, "nano_banana")


    def test_daytime_nyc_street_brolls_permanently_excluded(self):
        daytime_banned = {"hf_ny_open_wallstreet", "hf_nyse_manhattan_dawn"}
        brolls = vc._available_brolls()
        stems = {p.stem for p in brolls}
        self.assertTrue(stems.isdisjoint(daytime_banned), f"Daytime B-roll leaked: {stems & daytime_banned}")
        for override_file in vc.DARK_OPUS_BROLL_OVERRIDES.values():
            self.assertNotIn(Path(override_file).stem, daytime_banned)
        for cta_file in vc.CTA_BACKDROP_PRIORITY:
            self.assertNotIn(Path(cta_file).stem, daytime_banned)

    def test_strict_chart_broll_alternation_prevents_chart_jump_cuts(self):
        tl = vc.build_opus_timeline(
            46.0,
            broll_cues=None,
            beat_boundaries=[4.3, 9.2, 14.8, 21.1, 27.5, 34.0, 40.5],
            mix_broll=True,
        )
        for prev, nxt in zip(tl, tl[1:]):
            self.assertNotEqual(
                (prev["kind"], nxt["kind"]),
                ("chart", "chart"),
                f"Abrupt consecutive chart jump-cut found: {prev} -> {nxt}",
            )

    def test_native_1080x1920_chart_renderer_and_zero_black_flash_cta_transition(self):
        import subprocess
        import chart_renderer as cr

        self.assertEqual(len(cr.CHART_SCENES), 4)
        self.assertTrue(vc._should_use_native_chart((276, 492, 0, 0)))
        self.assertTrue(vc._should_use_native_chart((112, 198, 560, 648)))
        self.assertTrue(vc._should_use_native_chart((600, 1066, 0, 0), force_native=True))
        self.assertFalse(vc._should_use_native_chart((600, 1066, 0, 0), force_native=False))

        # Closing clip must NEVER fade in from black
        closing_src = inspect.getsource(vc._render_closing_clip)
        self.assertNotIn("fade=t=in", closing_src)

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            chart_mp4 = cr.render_native_chart_segment(
                scene_key="ny_open_sweep",
                duration=1.2,
                out_mp4=tdp / "chart.mp4",
                lang="es",
                seed=1,
            )
            w, h = vc.ffprobe_video_size(chart_mp4)
            self.assertEqual((w, h), (1080, 1920))

            # Add silent audio to chart clip, render CTA clip, join with xfade, verify zero blackdetect hits
            body_mp4 = tdp / "body.mp4"
            vc._run([
                "ffmpeg", "-y", "-i", str(chart_mp4),
                "-f", "lavfi", "-t", "1.2", "-i", "anullsrc=r=48000:cl=stereo",
                "-c:v", "copy", "-c:a", "aac", "-shortest", str(body_mp4),
            ])
            cta_mp4 = vc._render_closing_clip("es", 1.2, tdp, tdp / "cta.mp4")
            joined = vc._concat_clips_seamless([body_mp4, cta_mp4], tdp / "joined.mp4", xfade_dur=0.24)

            probe = subprocess.run(
                ["ffmpeg", "-i", str(joined), "-vf", "blackdetect=d=0.02:pix_th=0.10", "-an", "-f", "null", "-"],
                capture_output=True, text=True, check=True,
            )
            self.assertNotIn("black_start:", probe.stderr, f"Black flash detected: {probe.stderr}")

if __name__ == "__main__":
    unittest.main()
