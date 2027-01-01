#!/usr/bin/env python3
"""Unit tests for 100% real Coach Zuri live clipping + combined A+B host_zuri_clip format."""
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
    def test_daily_default_format_is_host_zuri_clip_and_pure_zuri_remains_opt_in(self):
        self.assertEqual(vc.DAILY_DEFAULT_FORMAT, "host_zuri_clip")
        self.assertIn("host_zuri_clip", vc.ALL_FORMATS)
        self.assertIn("pure_zuri", vc.ALL_FORMATS)
        self.assertEqual(vc.select_format_for_date("es", dt.date(2026, 12, 27), format_override="host_zuri_clip"), "host_zuri_clip")
        self.assertEqual(vc.select_format_for_date("es", dt.date(2026, 12, 27), format_override="pure_zuri"), "pure_zuri")

    def test_cli_accepts_host_zuri_clip_and_creator_ab_flags(self):
        args = se.parse_args([
            "--lang", "es", "--dry-run",
            "--format", "host_zuri_clip",
            "--creator-hook-clip", "/tmp/intro.mp4",
            "--creator-outro-clip", "/tmp/outro.mp4",
            "--creator-reaction-clip", "/tmp/react.mp4",
        ])
        self.assertEqual(args.format, "host_zuri_clip")
        self.assertEqual(args.creator_hook_clip, "/tmp/intro.mp4")
        self.assertEqual(args.creator_outro_clip, "/tmp/outro.mp4")
        self.assertEqual(args.creator_reaction_clip, "/tmp/react.mp4")

    def test_host_ab_copy_strict_spanish_and_english_compliance(self):
        for copy_map in (vc.HOST_ZURI_INTRO_COPY, vc.HOST_ZURI_OUTRO_COPY):
            vc.validate_copy(copy_map["es"], "es")
            vc.validate_copy(copy_map["en"], "en")
            se.assert_no_english_leak(copy_map["es"])
        self.assertIn("en el perfil", vc.HOST_ZURI_OUTRO_COPY["es"].lower())
        self.assertNotIn("en bio", vc.HOST_ZURI_OUTRO_COPY["es"].lower())

    def test_reaction_pip_layout_geometry_unobstructed_charts_and_captions(self):
        # Top chart strictly below header and above divider
        self.assertGreaterEqual(zlc.REACT_TOP_PANEL_Y, zlc.REACT_HEADER_H)
        self.assertEqual(zlc.REACT_TOP_PANEL_Y + zlc.REACT_PANEL_H, zlc.REACT_DIVIDER_Y)
        # Bottom chart strictly below divider and above stage
        self.assertEqual(zlc.REACT_DIVIDER_Y + zlc.REACT_DIVIDER_H, zlc.REACT_BOTTOM_PANEL_Y)
        self.assertEqual(zlc.REACT_BOTTOM_PANEL_Y + zlc.REACT_PANEL_H, zlc.REACT_STAGE_Y)
        # Reaction PiP strictly below bottom chart (ZERO chart overlap) and above mobile bottom UI (<1660)
        self.assertGreater(zlc.REACT_PIP_Y, zlc.REACT_BOTTOM_PANEL_Y + zlc.REACT_PANEL_H)
        self.assertLess(zlc.REACT_PIP_Y + zlc.REACT_PIP_H, 1660)
        # Captions strictly to the right of Reaction PiP (ZERO PiP overlap) and left of right-edge icons
        self.assertGreater(zlc.REACT_CAPTION_MARGIN_L, zlc.REACT_PIP_X + zlc.REACT_PIP_W)
        self.assertGreaterEqual(zlc.REACT_CAPTION_MARGIN_R, 120)

    def test_sentence_boundary_snapping_avoids_mid_word_cutoff(self):
        cues = [
            (0.0, 32.0, "Primera parte del setup.", 0),
            (32.0, 37.5, "Solo si la señal cierra al terminar la vela.", 0),
            (37.5, 43.0, "Esperamos el reloj y entramos pequeño.", 0),
            (43.0, 45.5, "Primero revisa el rango", 0),
        ]
        # Mock FFmpeg silencedetect returning clean speech pause at 43.07..44.81 (before "First..." at 44.81)
        with (
            mock.patch.object(zlc, "probe_streams", return_value={"has_video": True, "has_audio": True, "duration": 45.5}),
            mock.patch.object(zlc, "_detect_silence_intervals", return_value=[(2.07, 3.81)]),
        ):
            # probe_rel_start = max(0, (45.0 - 4.0) - 0.5) = 40.5 -> silence starts at 40.5 + 2.07 = 42.57
            snapped = zlc.snap_clip_end_to_clean_boundary(
                Path("/tmp/fake.mp4"), 0.0, 45.0, cues=cues, min_dur_s=30.0, max_dur_s=46.0
            )
            self.assertGreaterEqual(snapped, 42.5)
            self.assertLessEqual(snapped, 43.5)

        # Fallback to sentence-ending cue when audio has no detected silence
        with (
            mock.patch.object(zlc, "probe_streams", return_value={"has_video": True, "has_audio": True, "duration": 45.5}),
            mock.patch.object(zlc, "_detect_silence_intervals", return_value=[]),
        ):
            snapped_cue = zlc.snap_clip_end_to_clean_boundary(
                Path("/tmp/fake.mp4"), 0.0, 44.5, cues=cues, min_dur_s=30.0, max_dur_s=46.0
            )
            self.assertEqual(snapped_cue, 43.0)

    def test_repo_reaction_pip_asset_resolves(self):
        pip = zlc.resolve_reaction_pip_clip("blazer_01_charcoal_white")
        self.assertIsNotNone(pip)
        self.assertTrue(pip.is_file())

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
            eligible = [c for c in live_clips if not zlc.has_burned_english_text(c) and zlc.score_clip_content(c) >= 4]
            for _ in range(len(eligible)):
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
            self.assertEqual(len(set(seen_ids)), len(eligible))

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

    def test_live_clip_frame_overlay_and_host_overlays_render_exact_1080x1920(self):
        with tempfile.TemporaryDirectory() as td:
            for layout in ("six_panel_split", "single_frame"):
                for lang in ("es", "en"):
                    for react in (False, True):
                        out = Path(td) / f"frame_{layout}_{lang}_{react}.png"
                        zlc.render_live_clip_frame_overlay(
                            headline="RANGO ATM: NO ARRIESGUES DE MÁS" if lang == "es" else "ATM RANGE: DON'T OVER-RISK",
                            lang=lang,
                            out_png=out,
                            layout=layout,
                            top_label=zlc.PANEL_LABELS["nas_1m"][lang],
                            bottom_label=zlc.PANEL_LABELS["spx_3m"][lang],
                            reaction_pip=react,
                        )
                        with Image.open(out) as im:
                            self.assertEqual(im.size, (1080, 1920))
                            self.assertEqual(im.mode, "RGBA")
                            if react:
                                # Center of Reaction PiP cutout must be transparent so animated host shows through
                                cx = zlc.REACT_PIP_X + zlc.REACT_PIP_W // 2
                                cy = zlc.REACT_PIP_Y + zlc.REACT_PIP_H // 2
                                self.assertEqual(im.getpixel((cx, cy))[3], 0)

            for lang in ("es", "en"):
                cta_png = zlc.render_host_cta_overlay_png(lang=lang, out_png=Path(td) / f"cta_{lang}.png")
                badge_png = zlc.render_host_intro_badge_png(lang=lang, out_png=Path(td) / f"badge_{lang}.png")
                for p in (cta_png, badge_png):
                    with Image.open(p) as im:
                        self.assertEqual(im.size, (1080, 1920))
                        self.assertEqual(im.mode, "RGBA")

    def test_host_zuri_clip_and_pure_zuri_refuse_generic_broll_fallback_when_source_missing(self):
        for fmt_override in ("auto", "host_zuri_clip", "pure_zuri"):
            with tempfile.TemporaryDirectory() as td:
                work = Path(td) / "work"
                out_mp4 = Path(td) / "short.mp4"
                fake_seg = Path(td) / "fake_host.mp4"
                fake_seg.write_bytes(b"0" * 20000)
                with (
                    mock.patch.object(vc, "prepare_viral_manifest", return_value={
                        "source_audio_video": "/nonexistent/zuri.mp4",
                        "source_audio_video_id": "uoEznOQXQfI",
                        "chart_sources": [],
                        "live_stream_clips": vc.load_zuri_manifest()["live_stream_clips"],
                        "clips": vc.load_zuri_manifest()["clips"],
                    }),
                    mock.patch.object(vc, "_render_closing_clip", return_value=Path(td) / "closing.mp4"),
                    mock.patch.object(vc, "_render_host_ab_segment", return_value=(fake_seg, 5.0, "real_ai_lipsync_clip")),
                    mock.patch.object(zlc, "download_youtube_segment", return_value=None),
                    mock.patch.object(vc, "resolve_chart_source_path", return_value=None),
                ):
                    with self.assertRaises(RuntimeError) as ctx:
                        vc.render_viral_short(
                            "es", work, out_mp4, format_override=fmt_override, slot="morning_open", record_history=False
                        )
                    self.assertIn("refusing to substitute generic B-roll", str(ctx.exception))


    def test_repo_reaction_pip_is_muted_and_genuinely_animated(self):
        pip = zlc.resolve_reaction_pip_clip("blazer_01_charcoal_white")
        self.assertIsNotNone(pip)
        info = zlc.probe_streams(pip)
        self.assertTrue(info["has_video"])
        self.assertFalse(info["has_audio"], "Reaction PiP asset MUST be muted (-an) to prevent audio bleed")
        dur = max(2.0, float(info.get("duration") or 5.0))
        stamps = [round(dur * frac, 2) for frac in (0.10, 0.30, 0.50, 0.70, 0.90)]
        diffs = zlc.measure_video_motion(pip, stamps)
        self.assertGreaterEqual(len(diffs), 3)
        self.assertGreater(min(diffs), 2.0, f"Reaction PiP looks frozen/static: diffs={diffs}")

    def test_render_zuri_six_panel_split_strips_pip_audio_and_applies_smooth_fade(self):
        captured = {}
        def fake_run(cmd, **_kw):
            captured["cmd"] = list(cmd)
            return mock.Mock(returncode=0, stdout="", stderr="")
        with tempfile.TemporaryDirectory() as td:
            v = Path(td) / "zuri.mp4"
            f = Path(td) / "frame.png"
            a = Path(td) / "caps.ass"
            p = Path(td) / "pip.mp4"
            out = Path(td) / "out.mp4"
            for x in (v, f, a, p):
                x.write_bytes(b"0" * 16)
            with (
                mock.patch.object(zlc, "probe_streams", return_value={"has_video": True, "has_audio": True, "duration": 45.0}),
                mock.patch.object(zlc, "_run", side_effect=fake_run),
                mock.patch.object(zlc, "assert_pip_region_animated", return_value=[12.0, 14.0]),
            ):
                zlc.render_zuri_six_panel_split(
                    video_src=v,
                    audio_src=v,
                    start_s=0.0,
                    dur_s=38.0,
                    top_panel="nas_1m",
                    bottom_panel="spx_3m",
                    frame_png=f,
                    ass_path=a,
                    out_mp4=out,
                    reaction_pip_video=p,
                )
        cmd = captured["cmd"]
        pip_pos = cmd.index(str(p))
        self.assertEqual(cmd[pip_pos - 4:pip_pos], ["-an", "-stream_loop", "-1", "-i"])
        fc = cmd[cmd.index("-filter_complex") + 1]
        self.assertIn("[1:a]atrim=", fc)
        self.assertNotIn("[3:a]", fc)
        self.assertIn("afade=t=out:st=37.650:d=0.350", fc)

    def test_fallback_class_clips_carry_real_zuri_audio_when_present(self):
        for fname in ("Or3PKqruydQ_nas_atm.mp4", "Or3PKqruydQ_spx_pair.mp4"):
            p = zlc.REPO_ROOT / "assets" / "class_clips" / fname
            if not p.is_file():
                continue  # gitignored local cache in CI
            info = zlc.probe_streams(p)
            self.assertTrue(info["has_video"], f"{fname} missing video")
            self.assertTrue(info["has_audio"], f"{fname} missing Coach Zuri audio stream")
            self.assertGreaterEqual(info["duration"], 40.0)

    @mock.patch("zuri_live_clipper.resolve_reaction_pip_clip", return_value=Path(__file__).resolve().parents[2] / "assets/avatars/blazer_01_reaction_pip.mp4")
    def test_six_panel_fallback_prefers_native_clip_audio_over_unrelated_paired_audio(self, _reaction_mock):
        captured = {}
        def fake_six_panel(**kw):
            captured["video_src"] = kw["video_src"]
            captured["audio_src"] = kw["audio_src"]
            Path(kw["out_mp4"]).write_bytes(b"0" * 20000)
            return kw["out_mp4"]
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            fb_vid = td_p / "Or3PKqruydQ_nas_atm.mp4"
            bad_paired = td_p / "wrong_prestream_rap.mp4"
            fake_seg = td_p / "fake_host.mp4"
            fake_pip = td_p / "fake_pip.mp4"
            for f in (fb_vid, bad_paired, fake_seg, fake_pip):
                f.write_bytes(b"0" * 20000)
            work = td_p / "work"
            out_mp4 = td_p / "short.mp4"
            with (
                mock.patch.object(vc, "prepare_viral_manifest", return_value={
                    "source_audio_video": "/nonexistent/zuri.mp4",
                    "source_audio_video_id": "uoEznOQXQfI",
                    "chart_sources": [],
                    "live_stream_clips": vc.load_zuri_manifest()["live_stream_clips"],
                    "clips": vc.load_zuri_manifest()["clips"],
                }),
                mock.patch.object(vc, "_render_closing_clip", return_value=td_p / "closing.mp4"),
                mock.patch.object(vc, "_render_host_ab_segment", return_value=(fake_seg, 5.0, "real_ai_lipsync_clip")),
                mock.patch.object(zlc, "download_youtube_segment", return_value=None),
                mock.patch.object(vc, "resolve_chart_source_path", return_value=fb_vid),
                mock.patch.object(zlc, "probe_streams", return_value={"has_video": True, "has_audio": True, "duration": 47.0}),
                mock.patch.object(zlc, "snap_clip_end_to_clean_boundary", return_value=38.0),
                    mock.patch.object(zlc, "transcribe_clip_window", return_value={"words": [], "reason": "audio_unavailable", "available": 0.0}),
                mock.patch.object(zlc, "prepare_reaction_pip_video", return_value=(fake_pip, "muse_animated_reaction_pip")),
                mock.patch.object(zlc, "render_zuri_six_panel_split", side_effect=fake_six_panel),
                mock.patch.object(zlc, "assert_pip_region_animated", return_value=[12.0, 14.0]),
                mock.patch.object(vc, "_concat_clips_seamless", side_effect=lambda parts, out, **_kw: Path(out).write_bytes(b"0" * 20000)),
                mock.patch.object(vc, "_finalize_video_audio", side_effect=lambda src, dst: Path(dst).write_bytes(b"0" * 20000)),
                mock.patch.object(vc, "ffprobe_duration", return_value=48.0),
            ):
                vc.render_viral_short(
                    "es", work, out_mp4,
                    format_override="host_zuri_clip",
                    clip_id="live_nas_atm_risk_pullback",
                    paired_audio_path=bad_paired,
                    record_history=False,
                )
            self.assertEqual(captured["video_src"], fb_vid)
            self.assertEqual(captured["audio_src"], fb_vid)

    def test_render_host_ab_segment_ken_burns_fallback_en_and_es_captions(self):
        """Regression test: Priority 3 fallback in _render_host_ab_segment must build ASS chunks via dc.build_word_by_word_chunks without NameError for EN & ES."""
        import lipsync_hook as lh

        for lang in ("en", "es"):
            for word_timings_case in (
                [
                    {"word": "Wait", "start": 0.0, "end": 0.4},
                    {"word": "before", "start": 0.4, "end": 0.9},
                    {"word": "you", "start": 0.9, "end": 1.2},
                    {"word": "trade", "start": 1.2, "end": 1.8},
                ],
                [],
            ):
                with tempfile.TemporaryDirectory() as td:
                    td_p = Path(td)
                    overlay = td_p / "overlay.png"
                    Image.new("RGBA", (1080, 1920), (0, 0, 0, 0)).save(overlay)
                    portrait = td_p / "blazer.png"
                    Image.new("RGB", (1080, 1920), (20, 24, 34)).save(portrait)

                    def fake_tts(text, l, out_mp3, rate="+4%"):
                        Path(out_mp3).write_bytes(b"ID3" + b"\x00" * 1024)
                        return Path(out_mp3), list(word_timings_case)

                    def fake_kb(img, dur, out_mp4, width=1080, height=1920, fps=30):
                        Path(out_mp4).write_bytes(b"0" * 4096)
                        return Path(out_mp4)

                    ffmpeg_cmds: list[list[str]] = []

                    def fake_run(cmd):
                        ffmpeg_cmds.append(list(cmd))
                        Path(cmd[-1]).write_bytes(b"0" * 8192)

                    with (
                        mock.patch.dict("os.environ", {"MERCADO930_CREATOR_INTRO_CLIP": "", "MERCADO930_CREATOR_OUTRO_CLIP": ""}, clear=False),
                        mock.patch.object(lh, "validate_creator_hook_clip", return_value=None),
                        mock.patch.object(lh, "resolve_blazer_portrait_path", return_value=portrait),
                        mock.patch.object(lh, "has_lipsync_api_credentials", return_value=False),
                        mock.patch.object(lh, "render_closed_mouth_ken_burns_hook", side_effect=fake_kb),
                        mock.patch.object(vc, "_synthesize_tts_with_timings", side_effect=fake_tts),
                        mock.patch.object(vc, "ffprobe_duration", return_value=4.2),
                        mock.patch.object(vc, "_run", side_effect=fake_run),
                    ):
                        intro_mp4, intro_dur, intro_mode = vc._render_host_ab_segment(
                            role="intro",
                            lang=lang,
                            spoken_text=vc.HOST_ZURI_INTRO_COPY[lang],
                            blazer_id="blazer_test",
                            overlay_png=overlay,
                            work=td_p,
                            out_mp4=td_p / "intro.mp4",
                            explicit_clip=None,
                            show_captions=True,
                        )
                        outro_mp4, outro_dur, outro_mode = vc._render_host_ab_segment(
                            role="outro",
                            lang=lang,
                            spoken_text=vc.HOST_ZURI_OUTRO_COPY[lang],
                            blazer_id="blazer_test",
                            overlay_png=overlay,
                            work=td_p,
                            out_mp4=td_p / "outro.mp4",
                            explicit_clip=None,
                            show_captions=False,
                        )

                    self.assertEqual(intro_mode, "closed_mouth_ken_burns_tts")
                    self.assertEqual(outro_mode, "closed_mouth_ken_burns_tts")
                    self.assertTrue(intro_mp4.exists())
                    self.assertTrue(outro_mp4.exists())
                    self.assertGreaterEqual(intro_dur, 3.8)
                    self.assertGreaterEqual(outro_dur, 3.8)

                    ass_file = td_p / "host_intro.ass"
                    self.assertTrue(ass_file.exists(), f"Expected ASS captions for lang={lang}")
                    ass_text = ass_file.read_text(encoding="utf-8")
                    self.assertIn("Dialogue:", ass_text)
                    self.assertFalse((td_p / "host_outro.ass").exists())

                    self.assertEqual(len(ffmpeg_cmds), 2)
                    intro_fc = ffmpeg_cmds[0][ffmpeg_cmds[0].index("-filter_complex") + 1]
                    outro_fc = ffmpeg_cmds[1][ffmpeg_cmds[1].index("-filter_complex") + 1]
                    self.assertIn(",ass='", intro_fc)
                    self.assertNotIn(",ass='", outro_fc)

    @mock.patch("zuri_live_clipper.resolve_reaction_pip_clip", return_value=Path(__file__).resolve().parents[2] / "assets/avatars/blazer_01_reaction_pip.mp4")
    def test_host_zuri_clip_en_and_es_without_prerendered_creator_clips_runs_fallback(self, _reaction_mock):
        """End-to-end regression: render_viral_short(format='host_zuri_clip') works for EN and ES without pre-rendered creator clips."""
        import lipsync_hook as lh

        for lang in ("en", "es"):
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                work = td_p / "work"
                out_mp4 = td_p / f"short_{lang}.mp4"
                fb_vid = td_p / "zuri_fallback.mp4"
                fb_vid.write_bytes(b"0" * 16000)
                fake_pip = td_p / "pip.mp4"
                fake_pip.write_bytes(b"0" * 8000)
                portrait = td_p / "blazer.png"
                Image.new("RGB", (1080, 1920), (20, 24, 34)).save(portrait)

                def fake_tts(text, l, out_mp3, rate="+4%"):
                    Path(out_mp3).write_bytes(b"ID3" + b"\x00" * 1024)
                    return Path(out_mp3), [{"word": "Coach", "start": 0.0, "end": 0.5}, {"word": "Zuri", "start": 0.5, "end": 1.0}]

                def fake_kb(img, dur, out_path, width=1080, height=1920, fps=30):
                    Path(out_path).write_bytes(b"0" * 4096)
                    return Path(out_path)

                def fake_run(cmd):
                    Path(cmd[-1]).write_bytes(b"0" * 8192)

                with (
                    mock.patch.dict("os.environ", {"MERCADO930_CREATOR_INTRO_CLIP": "", "MERCADO930_CREATOR_OUTRO_CLIP": ""}, clear=False),
                    mock.patch.object(lh, "validate_creator_hook_clip", return_value=None),
                    mock.patch.object(lh, "resolve_blazer_portrait_path", return_value=portrait),
                    mock.patch.object(lh, "has_lipsync_api_credentials", return_value=False),
                    mock.patch.object(lh, "render_closed_mouth_ken_burns_hook", side_effect=fake_kb),
                    mock.patch.object(vc, "_synthesize_tts_with_timings", side_effect=fake_tts),
                    mock.patch.object(vc, "_run", side_effect=fake_run),
                    mock.patch.object(zlc, "download_youtube_segment", return_value=None),
                    mock.patch.object(vc, "resolve_chart_source_path", return_value=fb_vid),
                    mock.patch.object(zlc, "probe_streams", return_value={"has_video": True, "has_audio": True, "duration": 47.0}),
                    mock.patch.object(zlc, "snap_clip_end_to_clean_boundary", return_value=38.0),
                    mock.patch.object(zlc, "transcribe_clip_window", return_value={"words": [], "reason": "audio_unavailable", "available": 0.0}),
                    mock.patch.object(zlc, "prepare_reaction_pip_video", return_value=(fake_pip, "muse_animated_reaction_pip")),
                    mock.patch.object(zlc, "render_zuri_six_panel_split", side_effect=lambda **kw: Path(kw["out_mp4"]).write_bytes(b"0" * 16000)),
                    mock.patch.object(zlc, "assert_pip_region_animated", return_value=[12.0, 14.0]),
                    mock.patch.object(vc, "_concat_clips_seamless", side_effect=lambda parts, out, **_kw: Path(out).write_bytes(b"0" * 20000)),
                    mock.patch.object(vc, "_finalize_video_audio", side_effect=lambda src, dst: Path(dst).write_bytes(b"0" * 20000)),
                    mock.patch.object(vc, "ffprobe_duration", return_value=4.3),
                ):
                    meta = vc.render_viral_short(
                        lang, work, out_mp4,
                        format_override="host_zuri_clip",
                        clip_id="live_nas_atm_risk_pullback",
                        record_history=False,
                    )

                self.assertEqual(meta["format_used"], "host_zuri_clip")
                self.assertEqual(meta["lipsync_intro_mode"], "closed_mouth_ken_burns_tts")
                self.assertEqual(meta["lipsync_outro_mode"], "closed_mouth_ken_burns_tts")
                self.assertTrue((work / "host_intro.ass").exists())
                self.assertTrue(out_mp4.exists())

if __name__ == "__main__":
    unittest.main()
