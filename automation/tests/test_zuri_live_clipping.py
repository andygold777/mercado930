#!/usr/bin/env python3
"""Unit tests for 100% real Coach Zuri live clipping (zuri_live_clipper + viral_clipping)."""
import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import shorts_engine as se  # noqa: E402
import viral_clipping as vc  # noqa: E402
import zuri_live_clipper as zlc  # noqa: E402


class ZuriLiveClippingTests(unittest.TestCase):
    def test_daily_default_format_is_pure_zuri(self):
        self.assertEqual(vc.DAILY_DEFAULT_FORMAT, "pure_zuri")

    def test_live_stream_clips_manifest_valid_and_compliant(self):
        manifest = vc.load_zuri_manifest()
        live_clips = manifest.get("live_stream_clips") or []
        self.assertGreaterEqual(len(live_clips), 6)
        for clip in live_clips:
            dur = float(clip["end_s"]) - float(clip["start_s"])
            self.assertGreaterEqual(dur, 35.0, f"{clip['id']} too short ({dur}s)")
            self.assertLessEqual(dur, 55.0, f"{clip['id']} too long ({dur}s)")
            self.assertIn(clip["layout"], ("six_panel_split", "single_frame"))
            if clip["layout"] == "six_panel_split":
                self.assertIn(clip["top_panel"], zlc.LIVE_STREAM_PANELS)
                self.assertIn(clip["bottom_panel"], zlc.LIVE_STREAM_PANELS)
            vc.validate_copy(clip["headline_en"], "en")
            vc.validate_copy(clip["headline_es"], "es")
            se.assert_no_english_leak(clip["headline_es"])
            self.assertTrue(clip["cues_en"])
            self.assertTrue(clip["cues_es"])
            for _, _, text_es, _ in clip["cues_es"]:
                vc.validate_copy(text_es, "es")
                se.assert_no_english_leak(text_es)

    def test_persistent_anti_repeat_moment_tracking(self):
        manifest = vc.load_zuri_manifest()
        live_clips = manifest["live_stream_clips"]
        day = dt.date(2026, 12, 27)
        with tempfile.TemporaryDirectory() as td:
            hist_path = Path(td) / "zuri_clip_history.json"
            seen_ids = []
            for _ in range(len(live_clips)):
                hist = zlc.load_clip_history(hist_path)
                chosen = zlc.select_unclipped_live_moment(manifest, "es", day, history=hist)
                self.assertNotIn(chosen["id"], seen_ids, f"Repeated clip {chosen['id']} before pool exhausted")
                seen_ids.append(chosen["id"])
                zlc.record_used_moment(
                    video_id=chosen["video_id"],
                    start_s=chosen["start_s"],
                    end_s=chosen["end_s"],
                    clip_id=chosen["id"],
                    lang="es",
                    path=hist_path,
                )
            self.assertEqual(len(set(seen_ids)), len(live_clips))

            # Overlapping timestamp within 20s is flagged as used for ES, but still available for EN
            hist = zlc.load_clip_history(hist_path)
            first = live_clips[0]
            self.assertTrue(
                zlc.is_moment_used(first["video_id"], first["start_s"] + 5, first["end_s"] - 5, hist, lang="es")
            )
            self.assertFalse(
                zlc.is_moment_used(first["video_id"], first["start_s"] + 5, first["end_s"] - 5, hist, lang="en")
            )

    def test_es_and_en_get_different_live_clips_same_day(self):
        manifest = vc.load_zuri_manifest()
        day = dt.date(2026, 12, 27)
        es_clip = zlc.select_unclipped_live_moment(manifest, "es", day, history=[])
        en_clip = zlc.select_unclipped_live_moment(manifest, "en", day, history=[])
        self.assertNotEqual(es_clip["id"], en_clip["id"])

    def test_live_clip_frame_overlay_renders_exact_1080x1920(self):
        with tempfile.TemporaryDirectory() as td:
            for layout in ("six_panel_split", "single_frame"):
                for lang in ("es", "en"):
                    out = Path(td) / f"frame_{layout}_{lang}.png"
                    zlc.render_live_clip_frame_overlay(
                        headline="RANGO ATM: NO ARRIESGUES DE MÁS" if lang == "es" else "ATM RANGE: DON'T OVER-RISK",
                        lang=lang,
                        out_png=out,
                        layout=layout,
                        top_label=zlc.PANEL_LABELS["nas_1m"][lang],
                        bottom_label=zlc.PANEL_LABELS["spx_3m"][lang],
                    )
                    with Image.open(out) as im:
                        self.assertEqual(im.size, (1080, 1920))
                        self.assertEqual(im.mode, "RGBA")

    def test_pure_zuri_refuses_generic_broll_fallback_when_source_missing(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "work"
            out_mp4 = Path(td) / "short.mp4"
            with (
                mock.patch.object(vc, "prepare_viral_manifest", return_value={
                    "source_audio_video": "/nonexistent/zuri.mp4",
                    "source_audio_video_id": "uoEznOQXQfI",
                    "chart_sources": [],
                    "live_stream_clips": vc.load_zuri_manifest()["live_stream_clips"],
                    "clips": vc.load_zuri_manifest()["clips"],
                }),
                mock.patch.object(vc, "_render_closing_clip", return_value=Path(td) / "closing.mp4"),
                mock.patch.object(zlc, "download_youtube_segment", return_value=None),
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    vc.render_viral_short(
                        "es", work, out_mp4, format_override="auto", slot="morning_open", record_history=False
                    )
                self.assertIn("refusing to substitute generic B-roll", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
