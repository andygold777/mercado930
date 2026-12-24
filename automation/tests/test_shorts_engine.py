#!/usr/bin/env python3
"""Unit tests for the Coach Zuri v5 Pro branded Shorts engine."""
from __future__ import annotations

import array
import datetime as dt
import json
import os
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
AST = ZoneInfo("America/Puerto_Rico")

RSS_FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015"
      xmlns:media="http://search.yahoo.com/mrss/"
      xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <yt:videoId>uoEznOQXQfI</yt:videoId>
    <title>The Brutal Truth About Why You Keep Blowing Trading Accounts</title>
    <published>2026-12-17T13:54:07+00:00</published>
    <media:group>
      <media:description>Zuri breaks down how accounts really grow.
• Why 0.5%–1% risk and small lots take the emotion out
• There are levels to this: 1% of $1K, $10K, $100K, $1M
• Know the risk before you click — new? Stay on demo.
</media:description>
      <media:thumbnail url="https://i.ytimg.com/vi/uoEznOQXQfI/hqdefault.jpg" width="480" height="360"/>
    </media:group>
  </entry>
</feed>
"""


class SourcesTests(unittest.TestCase):
    def test_default_channel_and_clip_window(self):
        src = se.load_sources()
        self.assertEqual(src["channel_url"], "https://youtube.com/@vectorgames_")
        self.assertEqual(src["clip_duration_min"], 25)
        self.assertEqual(src["clip_duration_max"], 35)
        self.assertGreaterEqual(src["clip_duration_default"], 25)
        self.assertLessEqual(src["clip_duration_default"], 35)
        self.assertEqual(src["channel_id"], "UC5XXALyV0HwtjbGwiDtuGGA")

    def test_male_tts_voice_defaults(self):
        src = se.load_sources()
        self.assertEqual(src["voice_es"], "es-MX-JorgeNeural")
        self.assertEqual(src["voice_en"], "en-US-AndrewNeural")
        self.assertEqual(se.VOICE_ES_DEFAULT, "es-MX-JorgeNeural")
        self.assertEqual(se.VOICE_EN_DEFAULT, "en-US-AndrewNeural")
        self.assertEqual(se.RATE_ES, "+12%")
        self.assertEqual(se.RATE_EN, "+8%")
        self.assertIn("es-US-AlonsoNeural", src["voice_es_fallbacks"])
        self.assertIn("es-ES-AlvaroNeural", src["voice_es_fallbacks"])
        self.assertIn("en-US-GuyNeural", src["voice_en_fallbacks"])
        self.assertEqual(se.voice_candidates("es", src)[0], "es-MX-JorgeNeural")
        self.assertEqual(se.voice_candidates("en", src)[0], "en-US-AndrewNeural")

    def test_numpy_is_declared(self):
        req = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
        self.assertIn("numpy", req)
        self.assertTrue((ROOT / "assets" / "make_audio.py").exists())
        self.assertTrue((ROOT / "assets" / "fonts" / "ArchivoBlack-Regular.ttf").exists())
        for name in ("alert.png", "analytical.png", "confident.png", "cta.png"):
            self.assertTrue((ROOT / "assets" / "character" / name).exists())
        clips = se.list_broll_clips()
        self.assertEqual(len(clips), 6)
        for clip in clips:
            self.assertTrue(clip.exists())
            self.assertGreater(clip.stat().st_size, 1000)
        video_dir = ROOT / "assets" / "character_video"
        for name in (
            se.TALK_ES_NAMES + se.TALK_OFFICE_ES_NAMES + se.TALK_LEVELS_ES_NAMES
            + se.TALK_ARROWS_ES_NAMES
            + se.LOOP_NAMES + (se.LOOP_OFFICE_FOCUS,) + se.BROLL_CUTAWAY_NAMES
        ):
            path = video_dir / name
            self.assertTrue(path.exists(), path)
            self.assertGreater(path.stat().st_size, 1000)
        self.assertFalse((video_dir / "loop_confident.mp4").exists())


class ScheduleTests(unittest.TestCase):
    def test_noon_ast_passes_in_winter_and_summer(self):
        winter = dt.datetime(2026, 12, 21, 12, 0, tzinfo=AST)
        summer = dt.datetime(2026, 7, 15, 12, 0, tzinfo=AST)
        self.assertTrue(se.scheduled_window_ok(winter))
        self.assertTrue(se.scheduled_window_ok(summer))
        # 16:00 UTC is always 12:00 PM AST, including across US DST.
        self.assertTrue(se.scheduled_window_ok(dt.datetime(2026, 12, 21, 16, 0, tzinfo=dt.timezone.utc)))
        self.assertTrue(se.scheduled_window_ok(dt.datetime(2026, 7, 15, 16, 0, tzinfo=dt.timezone.utc)))

    def test_every_day_of_week_runs_at_noon_ast(self):
        # 2026-12-21 is Monday; cover Monday–Sunday.
        for day in range(21, 28):
            now = dt.datetime(2026, 12, day, 12, 0, tzinfo=AST)
            self.assertTrue(se.scheduled_window_ok(now), now.strftime("%A"))

    def test_weekend_noon_ast_runs(self):
        saturday = dt.datetime(2026, 12, 26, 12, 0, tzinfo=AST)
        sunday = dt.datetime(2026, 12, 27, 12, 0, tzinfo=AST)
        self.assertEqual(saturday.weekday(), 5)
        self.assertEqual(sunday.weekday(), 6)
        self.assertTrue(se.scheduled_window_ok(saturday))
        self.assertTrue(se.scheduled_window_ok(sunday))

    def test_delayed_github_actions_run_publishes(self):
        # 2026-12-21 cron delays fired at 17:51 EST / 18:51 AST and must not skip.
        delayed_est = dt.datetime(2026, 12, 21, 17, 51, tzinfo=ET)
        delayed_ast = dt.datetime(2026, 12, 21, 18, 51, tzinfo=AST)
        self.assertEqual(delayed_est.astimezone(AST), delayed_ast)
        self.assertTrue(se.scheduled_window_ok(delayed_est))
        self.assertTrue(se.scheduled_window_ok(delayed_ast))
        self.assertTrue(se.scheduled_window_ok(dt.datetime(2026, 12, 21, 22, 50, tzinfo=dt.timezone.utc)))

    def test_before_1150_ast_skips(self):
        self.assertFalse(se.scheduled_window_ok(dt.datetime(2026, 12, 21, 11, 49, tzinfo=AST)))
        self.assertFalse(se.scheduled_window_ok(dt.datetime(2026, 12, 21, 9, 0, tzinfo=AST)))
        self.assertFalse(se.scheduled_window_ok(dt.datetime(2026, 7, 15, 11, 0, tzinfo=AST)))

    def test_ast_window_edges(self):
        self.assertTrue(se.scheduled_window_ok(dt.datetime(2026, 12, 22, 11, 50, tzinfo=AST)))
        self.assertFalse(se.scheduled_window_ok(dt.datetime(2026, 12, 22, 11, 49, tzinfo=AST)))
        self.assertTrue(se.scheduled_window_ok(dt.datetime(2026, 12, 22, 23, 59, tzinfo=AST)))
        self.assertFalse(se.scheduled_window_ok(dt.datetime(2026, 12, 23, 0, 0, tzinfo=AST)))

    def test_workflow_is_daily_single_cron(self):
        workflow = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "shorts-autopost.yml"
        text = workflow.read_text(encoding="utf-8")
        self.assertIn("name: Mercado 930 Shorts engine v10 Studio (Daily)", text)
        # Post-live polling: weekdays 9:41 AM-2:41 PM AST on off-peak minutes + weekend fallback.
        self.assertIn('cron: "41 13 * * 1-5"', text)
        self.assertIn('cron: "11,41 14,15,16,17,18 * * 1-5"', text)
        self.assertIn('cron: "11,41 16,17,18 * * 0,6"', text)
        self.assertNotIn('cron: "0 16 * * *"', text)
        self.assertNotIn('cron: "30 14,15,16,17 * * 1-5"', text)
        self.assertNotIn('cron: "0 15,16,17 * * 1-5"', text)
        self.assertEqual(text.count("cron:"), 3)
        self.assertNotIn("1,3,5", text)
        self.assertIn("cache: pip", text)
        self.assertIn("cache-dependency-path: automation/requirements.txt", text)
        self.assertIn("command -v ffmpeg", text)
        self.assertIn("inputs.dry_run == true", text)
        self.assertIn("concurrency:", text)


class OverlayAndSlideTests(unittest.TestCase):
    def test_hud_overlay_is_vertical(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = se.render_hud_overlay("es", Path(tmp) / "hud.png")
            with Image.open(path) as im:
                self.assertEqual(im.size, (1080, 1920))
                self.assertEqual(im.mode, "RGBA")

    def test_character_plate_is_vertical(self):
        plate = se._character_plate(se.CHAR_DIR / "alert.png")
        self.assertEqual(plate.size, (1080, 1920))
        preview = se.render_character_preview("es", Path(tempfile.mkdtemp()) / "preview.png")
        with Image.open(preview) as im:
            self.assertEqual(im.size, (1080, 1920))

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
        packed = (es + " " + en + " " + se.voiceover_text("es") + " " + se.voiceover_text("en")).lower()
        for term in ("gremio", "guild", "quest log"):
            self.assertNotIn(term, packed)
        self.assertIn("asesoría financiera", se.voiceover_text("es").lower() + es.lower())
        self.assertEqual(se.footer_text("es"), "Link en el perfil · No es asesoría financiera")
        self.assertEqual(se.footer_text("en"), "Link in bio · Not financial advice")


class AudioWindowTests(unittest.TestCase):
    def test_picks_loudest_window(self):
        sr = 16000
        duration = 40.0
        n = int(sr * duration)
        samples = array.array("h", [200] * n)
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
        self.assertIn("financier", cap.lower())
        yt = se.youtube_snippet("es", "clip")
        self.assertNotIn("Coach Zuri #Shorts", yt["title"])
        self.assertIn("title_format_id", yt)
        self.assertIn("#Shorts", yt["description"])
        self.assertLessEqual(len(yt["title"]), 100)

    def test_ambient_wav_duration(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = se.write_ambient_wav(Path(tmp) / "bed.wav", 2.0)
            self.assertAlmostEqual(se.wav_duration(path), 2.0, places=1)

    def test_karaoke_ass_uses_archivo_and_margin(self):
        words = [(0.0, 0.3, "Lee"), (0.3, 0.6, "el"), (0.6, 1.0, "mapa")]
        phrases = se.group_phrases(words)
        with tempfile.TemporaryDirectory() as tmp:
            path = se.build_ass(Path(tmp) / "c.ass", phrases, se.FOOTER_ES, 3.0)
            text = path.read_text(encoding="utf-8")
            self.assertIn("Archivo Black", text)
            self.assertIn("MarginV", text)
            self.assertIn(",480,", text)
            self.assertIn("LEE", text)
            self.assertIn(se.FOOTER_ES, text)
            self.assertIn("\\pos(540,", text)


class WritePackageTests(unittest.TestCase):
    def test_preview_already_in_out_dir_is_noop(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            mp4 = out_dir / "short.mp4"
            preview = out_dir / "preview.png"
            mp4.write_bytes(b"fake-mp4")
            preview.write_bytes(b"fake-preview")
            se.write_package(out_dir, mp4, "caption", {"mode": "recap", "script": "hola"})
            self.assertEqual(preview.read_bytes(), b"fake-preview")
            self.assertEqual((out_dir / "short.mp4").read_bytes(), b"fake-mp4")
            self.assertTrue((out_dir / "caption_tiktok.txt").exists())
            self.assertTrue((out_dir / "meta.json").exists())
            self.assertTrue((out_dir / "video.mp4").exists())
            self.assertTrue((out_dir / "caption.txt").exists())
            self.assertTrue((out_dir / "metadata.json").exists())
            self.assertTrue((out_dir / "script.txt").exists())


class CliTests(unittest.TestCase):
    def test_scheduled_skip(self):
        rc = se.main(["--scheduled", "--now", "2026-12-22T08:00:00-04:00", "--dry-run"])
        self.assertEqual(rc, 0)

    def test_sources_json_is_valid(self):
        data = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
        self.assertIn("youtube.com/@vectorgames_", data["channel_url"])
        self.assertEqual(data["voice_es"], "es-MX-JorgeNeural")
        self.assertEqual(data["voice_en"], "en-US-AndrewNeural")
        self.assertEqual(data["channel_id"], "UC5XXALyV0HwtjbGwiDtuGGA")

    def test_public_aliases_exist(self):
        self.assertTrue(callable(se.write_package))
        self.assertTrue(callable(se.upload_to_youtube))
        self.assertTrue(callable(se.render_short))
        self.assertTrue(callable(se.upload_youtube_short))


class DailyVideoTests(unittest.TestCase):
    def test_rss_latest_video_parsing(self):
        meta = se.parse_rss_latest(RSS_FIXTURE)
        self.assertEqual(meta["video_id"], "uoEznOQXQfI")
        self.assertIn("Blowing Trading Accounts", meta["title"])
        self.assertIn("0.5%", meta["description"])
        self.assertEqual(meta["url"], "https://www.youtube.com/watch?v=uoEznOQXQfI")
        points = se.extract_key_points(meta["title"], meta["description"])
        self.assertGreaterEqual(len(points), 2)
        self.assertTrue(any("0.5%" in p or "1%" in p for p in points))

    def test_channel_id_discovery_from_html(self):
        html = '<link rel="canonical" href="https://www.youtube.com/channel/UC5XXALyV0HwtjbGwiDtuGGA">'
        self.assertEqual(se.parse_channel_id(html), "UC5XXALyV0HwtjbGwiDtuGGA")
        html2 = '{"externalId":"UC5XXALyV0HwtjbGwiDtuGGA"}'
        self.assertEqual(se.parse_channel_id(html2), "UC5XXALyV0HwtjbGwiDtuGGA")

    def test_spanish_copy_never_pastes_english_youtube_title(self):
        meta = se.parse_rss_latest(RSS_FIXTURE)
        meta["points"] = se.extract_key_points(meta["title"], meta["description"])
        blob = se.onscreen_copy_for_lang(meta, "es")
        vo = se.daily_voiceover_text(meta, "es")
        script = se.body_script(meta, "es")["voice"]
        slides = se.daily_video_script(meta, "es")
        slide_blob = " ".join(
            s["title"] + " " + s["body"] + " " + s["caption"] + " " + s["kicker"] + " " + " ".join(s.get("points") or [])
            for s in slides
        )
        cap = se.tiktok_caption("es", "recap", meta)
        yt = se.youtube_snippet("es", "recap", meta)
        packed = " ".join([blob, vo, script, slide_blob, cap, yt["title"], yt["description"].split("http")[0]])
        for leak in (
            "Brutal Truth",
            "Blowing Trading Accounts",
            "Why You Keep",
            "The Brutal",
            meta["title"],
        ):
            self.assertNotIn(leak, packed)
        self.assertNotIn("hands-free", packed.lower())
        self.assertIn("Coach Zuri", packed)
        self.assertIn("CLASE DE HOY", slide_blob)
        self.assertNotIn("gremio", packed.lower())
        self.assertLessEqual(len(yt["title"]), 100)
        se.assert_no_english_leak(packed.replace("#Shorts", "").replace("https", ""))

    def test_english_script_can_keep_english_title(self):
        meta = se.parse_rss_latest(RSS_FIXTURE)
        meta["points"] = se.extract_key_points(meta["title"], meta["description"])
        vo = se.daily_voiceover_text(meta, "en")
        self.assertIn("Coach Zuri", vo)
        slides = se.daily_video_script(meta, "en")
        self.assertIn("CLASS OF THE DAY", slides[0]["kicker"])

    def test_daily_thumbnail_slide_renders_vertical(self):
        meta = se.parse_rss_latest(RSS_FIXTURE)
        meta["points"] = se.extract_key_points(meta["title"], meta["description"])
        slide = se.daily_video_script(meta, "es")[0]
        with tempfile.TemporaryDirectory() as tmp:
            thumb = Path(tmp) / "thumb.jpg"
            Image.new("RGB", (1280, 720), (17, 42, 35)).save(thumb, "JPEG")
            path = se.render_daily_slide(slide, 0, 4, "es", Path(tmp) / "daily.png", thumbnail=thumb)
            with Image.open(path) as im:
                self.assertEqual(im.size, (1080, 1920))
                self.assertEqual(im.format, "PNG")

    def test_yt_cookies_txt_written_when_present(self):
        saved = os.environ.get("YT_COOKIES_TXT")
        try:
            os.environ["YT_COOKIES_TXT"] = "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t0\tTEST\t1\n"
            with tempfile.TemporaryDirectory() as tmp:
                path = se.write_cookies_file(Path(tmp))
                self.assertIsNotNone(path)
                self.assertTrue(path.exists())
                text = path.read_text(encoding="utf-8")
                self.assertIn("Netscape HTTP Cookie File", text)
                args = se.ytdlp_common_args(Path(tmp))
                self.assertIn("--cookies", args)
                self.assertIn(str(path), args)
                self.assertIn("--extractor-args", args)
                self.assertIn("youtube:player_client=android,ios,tv,tv_embedded", args)
            os.environ["YT_COOKIES_TXT"] = "   "
            self.assertIsNone(se.write_cookies_file(Path(tempfile.mkdtemp())))
            empty_args = se.ytdlp_common_args()
            self.assertNotIn("--cookies", empty_args)
            self.assertIn("youtube:player_client=android,ios,tv,tv_embedded", empty_args)
        finally:
            if saved is None:
                os.environ.pop("YT_COOKIES_TXT", None)
            else:
                os.environ["YT_COOKIES_TXT"] = saved


class V4ProTemplateTests(unittest.TestCase):
    def test_broll_bank_loads_six_moving_charts(self):
        clips = se.list_broll_clips()
        self.assertEqual([p.name for p in clips], [f"chart_{i:02d}.mp4" for i in range(1, 7)])
        for clip in clips:
            info = se.ffprobe_info(clip)
            self.assertEqual(info["width"], 1080)
            self.assertGreaterEqual(info["height"], 480)
            self.assertGreaterEqual(info["duration"], 3.0)
            self.assertGreaterEqual(info["fps"], 29.0)

    def test_broll_order_rotates_by_seed(self):
        a = [p.name for p in se.broll_order("2026-12-20")]
        b = [p.name for p in se.broll_order("2026-12-21")]
        self.assertEqual(sorted(a), sorted(se.BROLL_NAMES))
        self.assertEqual(a, [p.name for p in se.broll_order("2026-12-20")])
        self.assertNotEqual(a, b)

    def test_pop_wav_is_generated(self):
        with tempfile.TemporaryDirectory() as tmp:
            music, whoosh, pop, riser, bass_hit = se.ensure_audio_assets(Path(tmp), seed="2026-12-21")
            self.assertTrue(music.exists())
            self.assertTrue(whoosh.exists())
            self.assertTrue(pop.exists())
            self.assertTrue(riser.exists())
            self.assertTrue(bass_hit.exists())
            dur = se.wav_duration(pop)
            self.assertGreaterEqual(dur, 0.10)
            self.assertLessEqual(dur, 0.16)
            self.assertGreaterEqual(se.wav_duration(riser), 0.40)
            self.assertLessEqual(se.wav_duration(riser), 0.50)
            self.assertGreaterEqual(se.wav_duration(bass_hit), 0.30)
            self.assertLessEqual(se.wav_duration(bass_hit), 0.40)

    def test_v4_spanish_copy_is_pure_and_tension_driven(self):
        intro = se.intro_copy("es")
        outro = se.outro_copy("es")
        blob = " ".join(run["t"] for line in intro["lines"] for run in line)
        self.assertIn("NO OPERES", blob)
        self.assertIn("9:30", blob)
        self.assertIn("SIN MARCAR ESTO", blob)
        self.assertEqual(se.ny_badge_text("es"), "APERTURA NY · 9:30 AM")
        self.assertEqual(se.mid_callout_copy("es"), ["MÁXIMO 1%", "DE RIESGO"])
        self.assertEqual(outro["cta"], 'COMENTA "SETUP"')
        self.assertEqual(outro["subline"], ["te paso la guía de las 9:30", "y las herramientas"])
        packed = " ".join([
            blob, intro["voice_text"], se.body_script(None, "es")["voice"],
            outro["voice_text"], " ".join(outro["subline"]), outro["footer"],
        ])
        se.assert_no_english_leak(packed)
        self.assertNotIn("Brutal Truth", packed)
        self.assertEqual(se.RATE_ES, "+12%")

    def test_chart_cut_durations_stay_in_band(self):
        cuts = se.split_cut_durations(10.2, 3) + se.split_cut_durations(6.8, 2)
        self.assertEqual(len(cuts), 5)
        for dur in cuts:
            self.assertGreaterEqual(dur, 3.0)
            self.assertLessEqual(dur, 3.8)
        ch_s, ch_e = se.find_risk_window([(8.4, 8.8, "arriesga")], 20.0, "es")
        self.assertGreaterEqual(ch_e - ch_s, 2.6)
        self.assertLessEqual(ch_e - ch_s, 3.05)
        src = Path(se.__file__).read_text(encoding="utf-8")
        self.assertNotIn("stop_periods=1:stop_threshold=-38dB", src)

    def test_karaoke_hidden_during_character_cut(self):
        words = [(0.3, 0.6, "Arriesga"), (0.6, 1.0, "poco."), (4.0, 4.4, "Después")]
        phrases = se.group_phrases(words)
        with tempfile.TemporaryDirectory() as tmp:
            path = se.build_ass(Path(tmp) / "c.ass", phrases, se.FOOTER_ES, 6.0)
            se.hide_ass_windows(path, [(0.2, 1.2)])
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("ARRIESGA", text)
            self.assertIn("DESPUÉS", text)
            self.assertIn(se.FOOTER_ES, text)


class V4QaRegressionTests(unittest.TestCase):
    def test_body_window_covers_voiceover_plus_pad(self):
        body_audio = 20.84
        body_video = se.scene_window(body_audio, se.BODY_LEAD_S, se.BODY_PAD_S, min_d=19.2)
        self.assertGreaterEqual(body_video, body_audio + 0.2)
        self.assertGreaterEqual(body_video, body_audio + se.BODY_LEAD_S + se.BODY_PAD_S - 1 / se.FPS)
        intro_video = se.scene_window(2.4, se.INTRO_LEAD_S, se.INTRO_PAD_S, min_d=3.0)
        outro_video = se.scene_window(4.1, se.OUTRO_LEAD_S, se.OUTRO_PAD_S, min_d=4.2)
        self.assertGreaterEqual(intro_video, 2.4 + se.INTRO_PAD_S)
        self.assertGreaterEqual(outro_video, 4.1 + se.OUTRO_PAD_S)

    def test_pause_trim_remaps_word_boundaries(self):
        words = [(0.40, 0.70, "regla"), (1.40, 1.80, "arriesga"), (2.10, 2.50, "operación")]
        keeps = [(0.10, 0.90), (1.20, 2.60)]
        remapped = se.remap_words_through_keeps(words, keeps)
        self.assertAlmostEqual(remapped[0][0], 0.30, places=3)
        self.assertAlmostEqual(remapped[1][0], 1.00, places=3)
        self.assertAlmostEqual(remapped[2][1], 2.10, places=3)
        shifted = se.shift_words(remapped, -0.12)
        self.assertAlmostEqual(shifted[1][0], 0.88, places=3)

    def test_post_interrupt_subtitles_keep_wordboundary_times(self):
        lead = se.BODY_LEAD_S
        raw_words = [
            (7.90, 8.25, "arriesga"),
            (8.25, 8.55, "como"),
            (8.55, 8.90, "máximo"),
            (9.40, 9.85, "operación."),
            (10.40, 10.80, "Vector"),
            (10.80, 11.20, "Games"),
            (12.10, 12.55, "Crucial"),
            (12.55, 13.00, "Markets."),
        ]
        words = [(s + lead, e + lead, w) for s, e, w in raw_words]
        ch_s, ch_e = se.find_risk_window(raw_words, 20.5, "es", lead=lead)
        self.assertAlmostEqual(ch_s, lead + raw_words[0][0], delta=0.05)
        phrases = se.group_phrases(words, max_words=4, max_chars=26)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "body.ass"
            se.build_ass(path, phrases, se.FOOTER_ES, 21.4)
            before = se.parse_ass_captions(path)
            se.hide_ass_windows(path, [(ch_s, ch_e)])
            events = se.parse_ass_captions(path)
            packed = " ".join(text for _, _, text in events).upper()
            self.assertNotIn("ARRIESGA", packed)
            self.assertIn("VECTOR", packed)
            before_map = {(round(s, 2), round(e, 2), text) for s, e, text in before}
            for start, end, text in events:
                self.assertIn((round(start, 2), round(end, 2), text), before_map)
                self.assertGreaterEqual(start, ch_e - 0.05)
            crucial = [ev for ev in events if "CRUCIAL" in ev[2].upper()]
            self.assertTrue(crucial)
            expected = lead + 12.10
            self.assertTrue(any(abs(ev[0] - expected) <= 0.05 or abs(ev[0] - (expected - 0.05)) <= 0.05 for ev in crucial))
            vector = [ev for ev in events if "VECTOR" in ev[2].upper() or "GAMES" in ev[2].upper()]
            self.assertTrue(vector)
            games_start = lead + 10.80
            self.assertTrue(
                any(abs(ev[0] - games_start) <= 0.05 or abs(ev[0] - (lead + 10.40)) <= 0.05 for ev in vector)
            )

    def test_footer_overlay_is_crisp_white_and_persistent(self):
        overlay = se._footer_overlay("es")
        self.assertEqual(overlay.size, (1080, 1920))
        extrema = overlay.getextrema()
        self.assertGreater(extrema[3][1], 0)
        footer_band = overlay.crop((80, se.FOOTER_Y - 50, 1000, se.FOOTER_Y + 50))
        pixels = list(footer_band.get_flattened_data())
        dark_pill = sum(1 for r, g, b, a in pixels if a > 160 and r < 40 and g < 40 and b < 40)
        white_text = sum(1 for r, g, b, a in pixels if a > 200 and r > 230 and g > 230 and b > 230)
        self.assertGreater(dark_pill, 800)
        self.assertGreater(white_text, 200)
        self.assertLess(se.FOOTER_Y + 50, 1860)
        src = Path(se.__file__).read_text(encoding="utf-8")
        self.assertIn("FOOTER_SIZE = 42", src)
        self.assertIn("sidechaincompress=threshold=0.05:ratio=2.2:attack=50:release=400:makeup=1", src)
        self.assertNotIn("trunc(iw*(1+0.07", src)
        mid = se._mid_overlay("es")
        self.assertEqual(mid.size, (1080, 1920))
        outro = se._outro_overlay(se.outro_copy("es"), "es")
        outro_band = outro.crop((80, se.FOOTER_Y - 50, 1000, se.FOOTER_Y + 50))
        self.assertGreater(outro_band.getextrema()[3][1], 0)

    def test_outro_voice_is_not_sped_up(self):
        src = Path(se.__file__).read_text(encoding="utf-8")
        self.assertIn("OUTRO_VOICE_MAX_S = 7.5", src)
        self.assertIn("OUTRO_MAX_TEMPO = 1.0", src)
        self.assertNotIn('fit_voice_to_window(outro_wav, outro_words, 3.6, 4.80', src)
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "outro.wav"
            se.write_ambient_wav(wav, 5.99)
            words = [(0.1, 0.4, "Disciplina")]
            out, out_words, window = se.fit_voice_to_window(
                wav, words, 3.6, se.OUTRO_VOICE_MAX_S, Path(tmp), "outro",
                pad=se.OUTRO_PAD_S, max_tempo=se.OUTRO_MAX_TEMPO,
            )
            self.assertEqual(out, wav)
            self.assertAlmostEqual(se.media_duration(out), 5.99, places=1)
            self.assertEqual(out_words, words)
            outro_d = se.scene_window(se.media_duration(out), se.OUTRO_LEAD_S, se.OUTRO_PAD_S, min_d=4.2)
            self.assertGreaterEqual(outro_d, 5.99 + se.OUTRO_PAD_S)
            self.assertGreaterEqual(window, 5.99)

    def test_subpixel_zoom_does_not_snap_to_integer_steps(self):
        plate = Image.new("RGB", (1080, 1920), (12, 16, 22))
        for x in range(0, 1080, 40):
            for y in range(200, 900):
                plate.putpixel((x, y), (240, 240, 240))
        a = se._subpixel_zoom(plate, 1.020)
        b = se._subpixel_zoom(plate, 1.021)
        self.assertEqual(a.size, (1080, 1920))
        diff = 0
        for x in range(80, 1000, 17):
            if a.getpixel((x, 400)) != b.getpixel((x, 400)):
                diff += 1
        self.assertGreater(diff, 0)
        self.assertNotEqual(a.tobytes(), plate.tobytes())
        self.assertNotEqual(a.tobytes(), b.tobytes())


class V5ProTemplateTests(unittest.TestCase):
    def test_cc0_beats_are_committed_and_documented(self):
        audio = ROOT / "assets" / "audio"
        credits = (audio / "CREDITS.md").read_text(encoding="utf-8")
        self.assertIn("CC0", credits)
        self.assertIn("Public Domain", credits)
        for i, title in enumerate(("Chill Dark", "Hip Hop B Thick Beat", "Beat One", "Goodnightmare"), start=1):
            path = audio / f"beat_{i:02d}.mp3"
            self.assertTrue(path.exists(), path)
            self.assertGreater(path.stat().st_size, 10000)
            info = se.ffprobe_info(path)
            self.assertAlmostEqual(info["duration"], 50.0, delta=0.08)
            self.assertEqual(info["audio_codec"], "mp3")
            self.assertIn(title, credits)
            self.assertIn("archive.org/download/freepd", credits)
        self.assertIn("Frank Nora", credits)
        self.assertIn("Kevin MacLeod", credits)

    def test_beat_and_theme_rotation_are_deterministic(self):
        a = se.pick_background_beat("2026-12-21")
        b = se.pick_background_beat("2026-12-21")
        c = se.pick_background_beat("2026-12-22")
        self.assertEqual(a, b)
        self.assertTrue(a.name.startswith("beat_"))
        names = {se.pick_background_beat(f"2026-12-{day:02d}").name for day in range(20, 28)}
        self.assertGreaterEqual(len(names), 2)
        self.assertEqual(se.pick_background_beat("x", override="2").name, "beat_02.mp3")
        self.assertEqual(se.pick_background_beat("x", override="beat_04").name, "beat_04.mp3")
        gold = se.resolve_theme(seed="2026-12-21")
        self.assertEqual(gold["name"], se.resolve_theme(seed="2026-12-21")["name"])
        self.assertEqual(se.resolve_theme("emerald")["intro_pose"], "analytical.png")
        self.assertEqual(se.resolve_theme("amber")["intro_pose"], "confident.png")
        self.assertEqual(se.resolve_theme("gold")["intro_pose"], "alert.png")
        themes = {se.resolve_theme(seed=f"day-{i}")["name"] for i in range(12)}
        self.assertEqual(themes, set(se.THEME_NAMES))
        self.assertNotEqual(a.name, "")  # keep rotation live
        self.assertTrue(c.exists())

    def test_missing_beats_fall_back_to_synth(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "empty"
            empty.mkdir()
            self.assertEqual(se.list_background_beats(empty), [])
            self.assertIsNone(se.pick_background_beat("2026-12-21", directory=empty))

    def test_stat_cards_and_cta_rotation_stay_pure_spanish(self):
        cards = se.stat_card_copy("es")
        self.assertEqual(cards[0]["headline"], "VOLATILIDAD REAL")
        self.assertEqual(cards[1]["kicker"], "SIN FOMO")
        self.assertEqual(cards[2]["headline"], "DISCIPLINA DIARIA")
        packed = " ".join(c["kicker"] + " " + c["headline"] for c in cards)
        se.assert_no_english_leak(packed)
        seen = {se.outro_copy("es", index=i)["cta"] for i in range(3)}
        self.assertEqual(seen, {'COMENTA "SETUP"', "LINK EN EL PERFIL", "GUARDA ESTE VIDEO"})
        for i in range(3):
            outro = se.outro_copy("es", index=i)
            se.assert_no_english_leak(outro["cta"] + " " + " ".join(outro["subline"]) + " " + outro["voice_text"])
            self.assertEqual(se.OUTRO_MAX_TEMPO, 1.0)
        self.assertIn(se.outro_copy("en", index=1)["cta"], {"LINK IN BIO", "TRY THE FREE CALCULATOR"})
        self.assertEqual(se.stat_card_copy("en")[1]["headline"], "WAIT FOR CONFIRMATION")
        a = se.pick_cta_index("2026-12-21", "es")
        self.assertEqual(a, se.pick_cta_index("2026-12-21", "es"))

    def test_stat_card_overlay_sits_in_safe_zone(self):
        overlay = se._stat_card_overlay(se.stat_card_copy("es")[0], theme=se.THEMES["emerald"])
        self.assertEqual(overlay.size, (1080, 1920))
        bbox = overlay.getbbox()
        self.assertIsNotNone(bbox)
        self.assertGreaterEqual(bbox[1], 560)
        self.assertLessEqual(bbox[3], 900)
        self.assertLess(bbox[3], 1400)
        badge = se._ny_badge_overlay("es", theme=se.THEMES["amber"])
        badge_box = badge.getbbox()
        self.assertLess(badge_box[3], bbox[1])

    def test_chart_layout_uses_bright_eq_and_two_pixel_rim(self):
        src = Path(se.__file__).read_text(encoding="utf-8")
        self.assertIn("eq=gamma=1.5:contrast=1.12:saturation=1.35,unsharp=5:5:1.0", src)
        self.assertIn("CHART_RIM_PX = 2", src)
        self.assertIn("CHART_CROP_LEFT = 54", src)
        self.assertIn("CHART_CROP_TOP = 36", src)
        self.assertNotIn("[fgsrc]scale={VW}:{fg_h}:flags=lanczos,unsharp=5:5:0.8[fg]", src)
        self.assertIn("HOOK_PAUSE_S = 0.18", src)
        self.assertIn("sidechaincompress=threshold=0.05:ratio=2.2:attack=50:release=400:makeup=1", src)

    def test_stat_card_windows_follow_chart_cuts(self):
        pre = [3.4, 3.4, 3.4]
        post = [3.5, 3.5]
        windows = se.stat_card_windows(pre, 10.2, 13.1, post, 20.2)
        self.assertEqual(len(windows), 3)
        self.assertLess(windows[0][1], 10.2)
        self.assertGreaterEqual(windows[0][1] - windows[0][0], 2.15)
        self.assertLessEqual(windows[0][1] - windows[0][0], 2.65)
        self.assertGreaterEqual(windows[2][0], 13.1)
        self.assertEqual(windows[0][2], 0)
        self.assertEqual(windows[1][2], 1)
        self.assertEqual(windows[2][2], 2)

    def test_cli_accepts_beat_and_theme_overrides(self):
        args = se.parse_args(["--dry-run", "--lang", "es", "--beat", "3", "--theme", "emerald"])
        self.assertEqual(args.beat, "3")
        self.assertEqual(args.theme, "emerald")
        self.assertEqual(se.HOOK_PAUSE_S, 0.18)
        flagged = se.parse_args(["--dry-run", "--lang", "es", "--no-talking-character"])
        self.assertTrue(flagged.no_talking_character)
        defaulted = se.parse_args(["--dry-run", "--lang", "es"])
        self.assertFalse(defaulted.no_talking_character)


class TalkingCharacterTests(unittest.TestCase):
    def test_muse_clips_are_vertical_30fps(self):
        expected = {
            "talk_hook_es.mp4": (6.03, True),
            "talk_risk_es.mp4": (4.90, True),
            "talk_outro_es.mp4": (7.30, True),
            "talk_hook_office_es.mp4": (6.44, True),
            "talk_risk_office_es.mp4": (5.96, True),
            "talk_outro_office_es.mp4": (6.44, True),
            "talk_hook_levels_es.mp4": (5.10, True),
            "talk_hook_arrows_es.mp4": (5.00, True),
            "talk_outro_tools_es.mp4": (5.00, True),
            "loop_hook.mp4": (5.00, False),
            "loop_analytical.mp4": (5.00, False),
            "loop_office_focus.mp4": (5.00, False),
            "broll_desk.mp4": (5.00, False),
            "broll_watch.mp4": (5.00, False),
            "broll_manhattan.mp4": (5.00, False),
        }
        for name, (duration, has_audio) in expected.items():
            path = se.character_video_path(name)
            info = se.ffprobe_info(path)
            self.assertEqual(info["width"], 1080)
            self.assertEqual(info["height"], 1920)
            self.assertGreaterEqual(info["fps"], 29.0)
            self.assertAlmostEqual(info["duration"], duration, delta=0.12)
            self.assertEqual(info["codec"], "h264")
            if has_audio:
                self.assertEqual(info["audio_codec"], "aac")
            else:
                self.assertFalse(info["audio_codec"])

    def test_character_mode_defaults_and_png_fallback(self):
        self.assertEqual(se.resolve_character_mode("es"), "talking")
        self.assertEqual(se.resolve_character_mode("en"), "animated")
        self.assertEqual(se.resolve_character_mode("es", talking_character=False), "png")
        self.assertEqual(se.resolve_character_mode("en", talking_character=False), "png")
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp)
            self.assertEqual(se.resolve_character_mode("es", directory=empty), "png")
            self.assertEqual(se.resolve_character_mode("en", directory=empty), "png")

    def test_body_split_pauses_before_risk_sentence(self):
        voice = se.body_script(None, "es")["voice"]
        pre, post = se.split_body_voice(voice, "es")
        self.assertIn("confirmación limpia", pre)
        self.assertNotIn("arriesga como máximo", pre)
        self.assertNotIn("regla de oro", pre)
        self.assertIn("Ese mismo plan", post)
        self.assertNotIn("arriesga como máximo", post)
        packed = pre + " " + post
        se.assert_no_english_leak(packed)
        self.assertNotIn("gremio", packed.lower())

    def test_talking_overlays_keep_footer_and_cta(self):
        intro = se._talking_intro_overlay(se.intro_copy("es"), "es", theme=se.THEMES["gold"])
        mid = se._talking_mid_overlay("es", theme=se.THEMES["emerald"])
        outro = se.outro_copy("es", index=se.TALK_CTA_INDEX_ES)
        static = se._talking_outro_static(outro, "es")
        self.assertEqual(intro.size, (1080, 1920))
        self.assertEqual(mid.size, (1080, 1920))
        talking_outro = se.talking_outro_copy("studio")
        static = se._talking_outro_static(talking_outro, "es")
        self.assertEqual(talking_outro["cta"], "LINK EN EL PERFIL")
        self.assertEqual(talking_outro["subline"], ["En el link en el perfil"])
        self.assertEqual(talking_outro["catchphrase"], [])
        footer_band = static.crop((80, se.FOOTER_Y - 50, 1000, se.FOOTER_Y + 50))
        self.assertGreater(footer_band.getextrema()[3][1], 0)
        badge = se._top_ny_badge_overlay("es", theme=se.THEMES["amber"])
        self.assertLess(badge.getbbox()[3], 220)
        self.assertEqual(se.ny_badge_text("es"), "APERTURA NY · 9:30 AM")
        self.assertEqual(se.mid_callout_copy("es"), ["MÁXIMO 1%", "DE RIESGO"])

    def test_post_cut_karaoke_is_shifted_by_talk_duration(self):
        pre_words = [(0.25, 0.55, "Antes"), (8.70, 9.00, "limpia.")]
        post_words = [(0.10, 0.40, "Ese"), (6.50, 6.90, "disciplina.")]
        risk_d = 4.90
        pre_d = 9.55
        ch_e = pre_d + risk_d
        shifted_pre = [(s + se.BODY_LEAD_S, e + se.BODY_LEAD_S, w) for s, e, w in pre_words]
        shifted_post = [(s + ch_e + se.POST_CUT_LEAD_S, e + ch_e + se.POST_CUT_LEAD_S, w) for s, e, w in post_words]
        self.assertAlmostEqual(shifted_pre[0][0], 0.50, places=3)
        self.assertAlmostEqual(shifted_post[0][0], ch_e + se.POST_CUT_LEAD_S + 0.10, places=3)
        self.assertGreater(shifted_post[0][0], ch_e)
        phrases = se.group_phrases(shifted_pre + shifted_post, max_words=4, max_chars=26)
        with tempfile.TemporaryDirectory() as tmp:
            path = se.build_ass(Path(tmp) / "c.ass", phrases, se.FOOTER_ES, ch_e + 8.0)
            se.hide_ass_windows(path, [(pre_d, ch_e)])
            events = se.parse_ass_captions(path)
            packed = " ".join(text for _, _, text in events).upper()
            self.assertIn("ANTES", packed)
            self.assertIn("DISCIPLINA", packed)
            for start, end, text in events:
                if "DISCIPLINA" in text.upper() or text.upper().startswith("ESE"):
                    self.assertGreaterEqual(start, ch_e - 0.02)

    def test_chart_cut_count_stays_near_band(self):
        self.assertEqual(se.pick_chart_cut_count(9.6, 3), 3)
        self.assertEqual(se.pick_chart_cut_count(7.2, 2), 2)
        self.assertGreaterEqual(se.pick_chart_cut_count(12.4, 3), 3)
        src = Path(se.__file__).read_text(encoding="utf-8")
        self.assertIn("--no-talking-character", src)
        self.assertIn("--character-scene", src)
        self.assertIn("OUTRO_MAX_TEMPO = 1.0", src)
        self.assertIn("sidechaincompress=threshold=0.05:ratio=2.2:attack=50:release=400:makeup=1", src)

    def test_studio_and_office_scenes_rotate_and_override(self):
        a = se.resolve_character_scene(seed="2026-12-21:uoEznOQXQfI")
        b = se.resolve_character_scene(seed="2026-12-21:uoEznOQXQfI")
        self.assertEqual(a, b)
        self.assertIn(a, se.CHARACTER_SCENES)
        seen = {se.resolve_character_scene(seed=f"day-{i}") for i in range(48)}
        self.assertEqual(seen, set(se.CHARACTER_SCENES))
        self.assertEqual(se.resolve_character_scene(override="office"), "office")
        self.assertEqual(se.resolve_character_scene(override="studio"), "studio")
        self.assertEqual(se.resolve_character_scene(override="levels"), "levels")
        self.assertEqual(se.resolve_character_scene(override="arrows"), "arrows")
        self.assertEqual(se.resolve_character_scene(hook_variant="levels"), "levels")
        self.assertEqual(se.resolve_character_scene(hook_variant="arrows"), "arrows")
        args = se.parse_args(["--dry-run", "--lang", "es", "--character-scene", "office"])
        self.assertEqual(args.character_scene, "office")
        levels_args = se.parse_args(["--dry-run", "--lang", "es", "--hook-variant", "levels"])
        self.assertEqual(levels_args.hook_variant, "levels")
        arrows_args = se.parse_args([
            "--dry-run", "--lang", "es", "--character-scene", "arrows", "--hook-variant", "arrows",
        ])
        self.assertEqual(arrows_args.character_scene, "arrows")
        self.assertEqual(arrows_args.hook_variant, "arrows")
        studio = se.talking_scene_spec("studio")
        office = se.talking_scene_spec("office")
        levels = se.talking_scene_spec("levels")
        arrows = se.talking_scene_spec("arrows")
        self.assertEqual(studio["hook"], "talk_hook_es.mp4")
        self.assertEqual(office["risk"], "talk_risk_office_es.mp4")
        self.assertEqual(levels["hook"], "talk_hook_levels_es.mp4")
        self.assertEqual(levels["risk"], "talk_risk_office_es.mp4")
        self.assertEqual(levels["outro"], "talk_outro_office_es.mp4")
        self.assertEqual(arrows["hook"], "talk_hook_arrows_es.mp4")
        self.assertEqual(arrows["risk"], "talk_risk_office_es.mp4")
        self.assertEqual(arrows["outro"], "talk_outro_tools_es.mp4")
        self.assertIn("marca estos niveles", levels["hook_voice"])
        self.assertIn("cierre de la vela", arrows["hook_voice"])
        self.assertTrue(se.talking_scene_ready("studio"))
        self.assertTrue(se.talking_scene_ready("office"))
        self.assertTrue(se.talking_scene_ready("levels"))
        self.assertTrue(se.talking_scene_ready("arrows"))

    def test_office_overlays_match_spoken_scenario(self):
        intro = se.talking_intro_copy("office")
        blob = " ".join(run["t"] for line in intro["lines"] for run in line)
        self.assertIn("EL 90% QUEMA SU CUENTA", blob)
        self.assertIn("EN 15 MINUTOS", blob)
        self.assertEqual(se.mid_callout_copy("es", scene="office"), ["PROTEGE TU CAPITAL", "PRIMERO"])
        outro = se.talking_outro_copy("office")
        self.assertEqual(outro["cta"], "USA LA CALCULADORA GRATIS")
        self.assertEqual(outro["subline"], ["En el link en el perfil"])
        self.assertEqual(outro["catchphrase"], [])
        packed = " ".join([
            blob, intro["voice_text"], " ".join(se.mid_callout_copy("es", scene="office")),
            outro["cta"], " ".join(outro["subline"]), outro["voice_text"],
            se.talking_scene_spec("office")["hook_voice"],
            se.talking_scene_spec("office")["risk_voice"],
        ])
        se.assert_no_english_leak(packed)
        overlay = se._talking_intro_overlay(intro, "es", theme=se.THEMES["gold"])
        mid = se._talking_mid_overlay("es", theme=se.THEMES["amber"], scene="office")
        static = se._talking_outro_static(outro, "es")
        self.assertEqual(overlay.size, (1080, 1920))
        self.assertEqual(mid.size, (1080, 1920))
        footer_band = static.crop((80, se.FOOTER_Y - 50, 1000, se.FOOTER_Y + 50))
        self.assertGreater(footer_band.getextrema()[3][1], 0)
        studio_intro = " ".join(run["t"] for line in se.talking_intro_copy("studio")["lines"] for run in line)
        self.assertIn("NO OPERES", studio_intro)
        self.assertIn("SIN MARCAR ESTO", studio_intro)
        self.assertEqual(se.talking_outro_copy("studio")["cta"], "LINK EN EL PERFIL")

    def test_levels_hook_copy_and_clean_talking_outro(self):
        intro = se.talking_intro_copy("levels")
        blob = " ".join(run["t"] for line in intro["lines"] for run in line)
        self.assertIn("MARCA ESTOS NIVELES", blob)
        self.assertIn("ANTES DE LAS 9:30", blob)
        self.assertIn("nueve y treinta", intro["voice_text"])
        se.assert_no_english_leak(blob + " " + intro["voice_text"])
        outro = se.talking_outro_copy("levels")
        self.assertEqual(outro["cta"], "USA LA CALCULADORA GRATIS")
        self.assertEqual(outro["subline"], ["En el link en el perfil"])
        self.assertEqual(outro["catchphrase"], [])
        cta = se._talking_outro_cta_overlay(outro)
        static = se._talking_outro_static(outro, "es")
        cta_box = cta.getbbox()
        self.assertIsNotNone(cta_box)
        self.assertGreaterEqual(cta_box[1], 1320)
        self.assertLessEqual(cta_box[3], 1500)
        # Catchphrase band above the button should stay empty on the cleaned talking outro.
        upper = static.crop((80, 1080, 1000, 1270))
        self.assertEqual(upper.getextrema()[3][1], 0)
        footer_band = static.crop((80, se.FOOTER_Y - 50, 1000, se.FOOTER_Y + 50))
        self.assertGreater(footer_band.getextrema()[3][1], 0)

    def test_split_screen_and_broll_cutaway_helpers(self):
        self.assertTrue(se.split_screen_ready())
        self.assertTrue(se.broll_cutaways_ready())
        self.assertEqual(se.SPLIT_TOP_H, 920)
        self.assertEqual(se.SPLIT_BOTTOM_Y, 924)
        self.assertEqual(se.SPLIT_KARAOKE_Y, 1656)
        windows = se.broll_cutaway_windows(12.47, 17.40, 24.67)
        self.assertEqual(len(windows), 2)
        self.assertAlmostEqual(windows[0][0], 4.50, delta=0.05)
        self.assertGreaterEqual(windows[0][1] - windows[0][0], 2.50)
        self.assertLessEqual(windows[0][1] - windows[0][0], 3.00)
        self.assertGreaterEqual(windows[1][0], 17.40)
        self.assertLessEqual(windows[1][1], 24.67)
        picked = se.pick_broll_cutaways("2026-12-21")
        self.assertEqual(len(picked), 2)
        self.assertEqual(picked, se.pick_broll_cutaways("2026-12-21"))
        self.assertNotEqual(picked[0].name, picked[1].name)
        card = se._split_stat_card_overlay(se.stat_card_copy("es")[1], theme=se.THEMES["emerald"])
        box = card.getbbox()
        self.assertLessEqual(box[3], se.SPLIT_TOP_H)
        badge = se._split_ny_badge_overlay("es", theme=se.THEMES["gold"])
        self.assertLess(badge.getbbox()[3], 180)
        src = Path(se.__file__).read_text(encoding="utf-8")
        self.assertIn("SPLIT_TOP_H = 920", src)
        self.assertIn("--hook-variant", src)
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp)
            self.assertFalse(se.split_screen_ready(empty))
            self.assertFalse(se.broll_cutaways_ready(empty))


if __name__ == "__main__":
    unittest.main()
