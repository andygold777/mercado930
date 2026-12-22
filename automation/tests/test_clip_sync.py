#!/usr/bin/env python3
"""Offline-safe tests for Coach Zuri clip-sync and Vector Games topic scoring."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import clip_sync as cs  # noqa: E402
import shorts_engine as se  # noqa: E402

VTT_FIXTURE = """WEBVTT
Kind: captions
Language: en

00:00:02.000 --> 00:00:06.000
Welcome back everybody smash like and subscribe.

00:00:18.400 --> 00:00:22.800
Wait for the candle close. If the normie arrow disappears, no trade.

00:00:22.800 --> 00:00:27.200
Goldies are stronger than norms. Purps and god plays go for all TPs.

00:00:27.200 --> 00:00:31.000
Never fight the arrow. The white arrow means the direction is real.

00:00:48.000 --> 00:00:52.400
ATM is at the market open. Super ATM is the purple one. Set and forget.

00:00:52.400 --> 00:00:56.800
Red stop loss, purple take profits, white break even line.

00:01:12.000 --> 00:01:16.500
Yellow X is the exit. Wait for the candle to close with the X.

00:01:16.500 --> 00:01:20.800
Red star is a mandatory exit. Ten candles with no TP, go break even.

00:01:36.000 --> 00:01:40.200
Risk one percent per slice. Never go past three percent in a day.

00:01:40.200 --> 00:01:44.000
Bottom heavy on the pullback lines. US30 NAS100 SPX500 at 9:30.

00:01:58.000 --> 00:02:02.000
Thanks for watching, see you tomorrow, link in the description.
"""

JSON3_FIXTURE = {
    "events": [
        {"tStartMs": 18400, "dDurationMs": 4200, "segs": [{"utf8": "Wait for the candle close on the goldie."}]},
        {"tStartMs": 50000, "dDurationMs": 3800, "segs": [{"utf8": "Super ATM at the 9:30 open, set and forget."}]},
        {"tStartMs": 74000, "dDurationMs": 3600, "segs": [{"utf8": "Yellow X exit and red star mandatory exit."}]},
    ]
}


class TranscriptParseTests(unittest.TestCase):
    def test_vtt_parser_reads_timestamps_and_strips_tags(self):
        tagged = (
            "WEBVTT\n\n"
            "00:00:18.000 --> 00:00:21.500 align:start\n"
            "Wait for the <c>candle close</c> on the normie.\n"
        )
        cues = cs.parse_vtt(tagged)
        self.assertEqual(len(cues), 1)
        self.assertAlmostEqual(cues[0]["start"], 18.0, places=3)
        self.assertAlmostEqual(cues[0]["end"], 21.5, places=3)
        self.assertIn("candle close", cues[0]["text"])
        self.assertNotIn("<c>", cues[0]["text"])

    def test_json3_parser_reads_events(self):
        cues = cs.parse_json3(JSON3_FIXTURE)
        self.assertEqual(len(cues), 3)
        self.assertAlmostEqual(cues[0]["start"], 18.4, places=3)
        self.assertIn("goldie", cues[0]["text"].lower())
        self.assertIn("super atm", cues[1]["text"].lower())

    def test_load_transcript_from_vtt_and_json3_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            vtt = Path(tmp) / "talk.en.vtt"
            js = Path(tmp) / "talk.en.json3"
            vtt.write_text(VTT_FIXTURE, encoding="utf-8")
            js.write_text(json.dumps(JSON3_FIXTURE), encoding="utf-8")
            self.assertGreaterEqual(len(cs.load_transcript(vtt)), 8)
            self.assertEqual(len(cs.load_transcript(js)), 3)


class TopicScoringTests(unittest.TestCase):
    def test_playbook_vocabulary_scores_teaching_windows(self):
        arrows = cs.score_text(
            "Wait for the candle close. Normie, goldie, purp, royal, god play, blue arrow."
        )
        self.assertEqual(arrows["topic"], "arrows_colors")
        self.assertGreaterEqual(arrows["score"], 10)
        atm = cs.score_text("Super ATM at the market open, set and forget, 9:30.")
        self.assertEqual(atm["topic"], "atm_open")
        exits = cs.score_text("Yellow X exit, red star mandatory exit, 10 candles.")
        self.assertEqual(exits["topic"], "exits")
        risk = cs.score_text("Risk 1% per slice, never past 3%, bottom heavy pullbacks.")
        self.assertEqual(risk["topic"], "risk_slice")
        fluff = cs.score_text("Welcome back everybody smash like and subscribe.")
        self.assertEqual(fluff["topic"], "default")
        self.assertLess(fluff["score"], cs.MIN_WINDOW_SCORE)

    def test_window_selection_skips_edges_and_keeps_gap(self):
        cues = cs.parse_vtt(VTT_FIXTURE)
        duration = 122.0
        windows = cs.select_windows(cues, duration)
        self.assertEqual(len(windows), 2)
        first, second = windows
        self.assertGreaterEqual(first["start"], cs.EDGE_SKIP_S)
        self.assertLessEqual(second["end"], duration - cs.EDGE_SKIP_S)
        self.assertGreaterEqual(first["end"] - first["start"], cs.WINDOW_MIN_S)
        self.assertLessEqual(first["end"] - first["start"], cs.WINDOW_MAX_S)
        self.assertGreaterEqual(second["start"] - first["start"], cs.WINDOW_GAP_S)
        self.assertGreaterEqual(second["start"], first["end"])
        self.assertNotEqual(first["topic"], "default")
        self.assertNotEqual(second["topic"], "default")
        self.assertGreaterEqual(first["score"], cs.MIN_WINDOW_SCORE)
        self.assertGreaterEqual(second["score"], cs.MIN_WINDOW_SCORE)
        topics = {first["topic"], second["topic"]}
        self.assertTrue(topics & {"arrows_colors", "atm_open", "exits", "risk_slice"})

    def test_short_video_cannot_yield_two_windows(self):
        cues = cs.parse_vtt(VTT_FIXTURE)
        self.assertEqual(cs.select_windows(cues, 28.0), [])


class SpanishTtsSanitizerTests(unittest.TestCase):
    def test_la_x_amarilla_normalizes_to_equis_for_spanish_tts(self):
        self.assertEqual(se.sanitize_spanish_tts("La X amarilla"), "La equis amarilla")
        self.assertEqual(cs.sanitize_spanish_tts("La X amarilla"), "La equis amarilla")
        self.assertEqual(
            se.sanitize_spanish_tts("La X amarilla marca salida al cierre de la vela"),
            "La equis amarilla marca salida al cierre de la vela",
        )
        self.assertEqual(se.sanitize_spanish_tts("SPX500 y NAS100"), "SPX500 y NAS100")
        restored = se.restore_spanish_x_captions([(0.1, 0.4, "equis"), (0.4, 0.8, "amarilla")])
        self.assertEqual(restored[0][2], "X")
        self.assertEqual(se.stat_card_copy("es")[0]["kicker"], "9:30 AM NY")
        exits = cs.stat_cards_for_topics(["exits", "atm_open"], "es")
        self.assertEqual(exits[0]["kicker"], "X AMARILLA")


class SyncedNarrationTests(unittest.TestCase):
    def test_spanish_narration_matches_detected_topics(self):
        script = cs.synced_body_script(["arrows_colors", "exits"], "es")
        self.assertIn("cierre de la vela", script["pre"].lower())
        self.assertIn("flecha", script["pre"].lower())
        self.assertIn("equis amarilla", script["post"].lower())
        self.assertIn("estrella roja", script["post"].lower())
        self.assertIn(se.BODY_RISK_SENTENCE_ES, script["voice"])
        packed = script["voice"] + " " + script["pre"] + " " + script["post"]
        se.assert_no_english_leak(packed)
        for banned in ("gremio", "guild", "quest", "raid"):
            self.assertNotIn(banned, packed.lower())
        self.assertNotIn("Indicators", packed)
        self.assertNotIn("candle close", packed.lower())
        cards = cs.stat_cards_for_topics(["atm_open", "risk_slice"], "es")
        self.assertEqual(len(cards), 3)
        self.assertIn("ATM", cards[0]["headline"] + cards[0]["kicker"])
        blob = " ".join(c["kicker"] + " " + c["headline"] for c in cards)
        se.assert_no_english_leak(blob)
        body = se.body_script(None, "es", sync={"enabled": True, "script": script})
        pre, post = se.split_body_voice(body["voice"], "es")
        self.assertIn("cierre de la vela", pre.lower())
        self.assertNotIn("arriesga como máximo", pre)
        self.assertIn("equis amarilla", post.lower())

    def test_engine_falls_back_to_default_script_without_sync(self):
        voice = se.body_script(None, "es")["voice"]
        self.assertIn("confirmación limpia", voice)
        self.assertIn(se.BODY_RISK_SENTENCE_ES, voice)

    def test_arrows_fallback_uses_vector_games_arrow_and_color_narration(self):
        script = se.body_script(
            None, "es",
            sync={"enabled": False, "fallback_reason": "no subtitles"},
            scene="arrows",
            fallback_vg=True,
        )
        packed = script["voice"].lower()
        self.assertIn("cierre de la vela", packed)
        self.assertIn("nunca operes contra la flecha", packed)
        self.assertIn("normies", packed)
        self.assertIn("goldie", packed)
        self.assertIn("purp", packed)
        self.assertIn("god play", packed)
        self.assertIn("flecha blanca", packed)
        self.assertIn("atm", packed)
        self.assertIn("nueve y treinta", packed)
        self.assertIn("equis amarilla", packed)
        self.assertIn("estrella roja", packed)
        self.assertIn("uno por ciento por jugada", packed)
        self.assertIn("vector games", packed)
        self.assertIn("crucial markets", packed)
        self.assertNotIn("marca la liquidez", packed)
        self.assertNotIn("confirmación limpia", packed)
        se.assert_no_english_leak(script["voice"])
        pre, post = se.split_body_voice(script["voice"], "es")
        self.assertIn("cierre de la vela", pre.lower())
        self.assertIn("atm", post.lower())
        cards = cs.fallback_stat_cards("arrows", "2026-12-21", "es")
        self.assertEqual(cards[0]["kicker"], "CIERRE DE VELA")
        self.assertEqual(script["topics"], ["arrows_colors", "atm_exits_risk"])
        rotated = {
            tuple(cs.fallback_teaching_script("studio", f"day-{i}", "es")["topics"])
            for i in range(16)
        }
        self.assertGreaterEqual(len(rotated), 2)
        for topics in rotated:
            voice = cs.fallback_teaching_script("studio", "day-x", "es")["voice"]
            se.assert_no_english_leak(voice)
            self.assertTrue(topics)


class YtdlpDiscoveryTests(unittest.TestCase):
    def test_ytdlp_cmd_prefers_binary_next_to_interpreter(self):
        with tempfile.TemporaryDirectory() as tmp:
            bindir = Path(tmp)
            python = bindir / "python"
            yt = bindir / "yt-dlp"
            yt.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            yt.chmod(0o755)
            with mock.patch.object(cs.sys, "executable", str(python)):
                self.assertEqual(cs.ytdlp_cmd(), [str(yt.resolve())])

    def test_ytdlp_cmd_falls_back_to_path_then_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            python = Path(tmp) / "python"
            with mock.patch.object(cs.sys, "executable", str(python)):
                with mock.patch.object(cs.shutil, "which", return_value="/opt/bin/yt-dlp"):
                    self.assertEqual(cs.ytdlp_cmd(), ["/opt/bin/yt-dlp"])
                with mock.patch.object(cs.shutil, "which", return_value=None):
                    cmd = cs.ytdlp_cmd()
                    self.assertEqual(cmd, [str(python), "-m", "yt_dlp"])

    def test_transcript_api_is_tried_before_ytdlp(self):
        fake_cues = [
            {"start": 18.4, "end": 22.8, "text": "Wait for the candle close on the normie."},
            {"start": 48.0, "end": 52.4, "text": "Super ATM at the 9:30 open."},
            {"start": 72.0, "end": 76.0, "text": "Yellow X exit and red star."},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(cs, "fetch_transcript_api_cues", return_value=fake_cues) as api:
                with mock.patch.object(cs, "fetch_subtitles") as ytdlp_subs:
                    with mock.patch.object(cs, "download_section", side_effect=RuntimeError("blocked")):
                        result = cs.prepare_clip_sync(
                            video_url="https://www.youtube.com/watch?v=uoEznOQXQfI",
                            work=Path(tmp),
                            allow_network=True,
                            duration=122.0,
                        )
                    api.assert_called_once()
                    ytdlp_subs.assert_not_called()
                    self.assertFalse(result["enabled"])
                    self.assertIn("clip download failed", result["fallback_reason"])


class FallbackAndClipTests(unittest.TestCase):
    def test_offline_prepare_falls_back_without_crashing(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = cs.prepare_clip_sync(
                video_url="https://www.youtube.com/watch?v=uoEznOQXQfI",
                work=Path(tmp),
                allow_network=False,
            )
            self.assertFalse(result["enabled"])
            self.assertEqual(result["synced_clips_used"], [])
            self.assertTrue(result["fallback_reason"])
            self.assertIn("fallback_reason", result)
            self.assertEqual(result["source_windows"], [])

    def test_missing_subtitles_fall_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "empty.vtt"
            empty.write_text("WEBVTT\n\n", encoding="utf-8")
            result = cs.prepare_clip_sync(
                work=Path(tmp) / "work",
                transcript_path=empty,
                allow_network=False,
            )
            self.assertFalse(result["enabled"])
            self.assertIn("subtitle", result["fallback_reason"])

    def test_local_source_video_builds_clean_chart_clips(self):
        cues_ok = cs.parse_vtt(VTT_FIXTURE)
        windows = cs.select_windows(cues_ok, 122.0)
        self.assertEqual(len(windows), 2)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "source.mp4"
            se.run([
                se.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "color=c=black:s=1920x1080:d=122:r=30",
                "-f", "lavfi", "-i", "sine=f=440:d=122",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                "-shortest", str(src),
            ], timeout=60)
            vtt = tmp_path / "talk.en.vtt"
            vtt.write_text(VTT_FIXTURE, encoding="utf-8")
            result = cs.prepare_clip_sync(
                work=tmp_path / "sync",
                transcript_path=vtt,
                source_video=src,
                allow_network=False,
                duration=122.0,
            )
            self.assertTrue(result["enabled"], result.get("fallback_reason"))
            self.assertEqual(len(result["clips"]), 2)
            self.assertEqual(len(result["source_windows"]), 2)
            self.assertEqual(len(result["detected_topics"]), 2)
            self.assertEqual(result["fallback_reason"], "")
            for clip in result["clips"]:
                info = se.ffprobe_info(clip)
                self.assertEqual(info["width"], 1080)
                self.assertEqual(info["height"], 920)
                self.assertGreaterEqual(info["duration"], 5.8)
            left, top, crop_w, crop_h = cs.tradingview_crop_box(1920, 1080)
            self.assertGreaterEqual(left, 80)
            self.assertGreaterEqual(top, 110)
            self.assertLess(crop_w, 1920)
            self.assertLess(crop_h, 1080)
            engine_src = Path(se.__file__).read_text(encoding="utf-8")
            self.assertIn("clip_sync", engine_src)
            self.assertIn("prepare_clip_sync", engine_src)


class BurnedInCaptionTests(unittest.TestCase):
    def test_arrows_hook_keeps_badge_and_skips_duplicate_captions(self):
        intro = se.talking_intro_copy("arrows")
        overlay = se.talking_intro_overlay_for_scene("arrows", intro, "es", theme=se.THEMES["gold"])
        self.assertEqual(overlay.size, (1080, 1920))
        caption_band = overlay.crop((40, 1180, 1040, 1680))
        self.assertEqual(caption_band.getextrema()[3][1], 0)
        badge_band = overlay.crop((180, 70, 900, 230))
        self.assertGreater(badge_band.getextrema()[3][1], 0)
        studio = se.talking_intro_overlay_for_scene(
            "studio", se.talking_intro_copy("studio"), "es", theme=se.THEMES["gold"],
        )
        studio_caption = studio.crop((40, 1180, 1040, 1680))
        self.assertGreater(studio_caption.getextrema()[3][1], 0)
        self.assertTrue(se.scene_has_burned_in_hook("arrows"))
        self.assertFalse(se.scene_has_burned_in_hook("studio"))
        self.assertTrue(se.clip_has_burned_in_captions("talk_hook_arrows_es.mp4"))

    def test_arrows_outro_keeps_footer_and_skips_cta_button(self):
        outro = se.talking_outro_copy("arrows")
        cta = se.talking_outro_cta_for_scene("arrows", outro)
        self.assertIsNone(cta.getbbox())
        static = se.talking_outro_static_for_scene("arrows", outro, "es")
        subtitle_band = static.crop((40, 1600, 1040, 1860))
        self.assertEqual(subtitle_band.getextrema()[3][1], 0)
        top_footer = static.crop((80, se.FOOTER_TOP_Y - 40, 1000, se.FOOTER_TOP_Y + 40))
        self.assertGreater(top_footer.getextrema()[3][1], 0)
        bottom_footer = static.crop((80, se.FOOTER_Y - 50, 1000, se.FOOTER_Y + 50))
        self.assertEqual(bottom_footer.getextrema()[3][1], 0)
        self.assertEqual(se.FOOTER_TOP_Y, 86)
        office_cta = se.talking_outro_cta_for_scene("office", se.talking_outro_copy("office"))
        self.assertIsNotNone(office_cta.getbbox())
        self.assertTrue(se.scene_has_burned_in_outro("arrows"))
        self.assertTrue(se.clip_has_burned_in_captions("talk_outro_tools_es.mp4"))
        self.assertEqual(se.footer_text("es"), "Link en el perfil · No es asesoría financiera")
        self.assertEqual(se.ny_badge_text("es"), "APERTURA NY · 9:30 AM")
        packed = se.talking_scene_spec("arrows")["hook_voice"] + " " + se.talking_scene_spec("arrows")["outro_voice"]
        se.assert_no_english_leak(packed)
        self.assertIn("calculadora gratis", packed)


if __name__ == "__main__":
    unittest.main()
