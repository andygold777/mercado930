#!/usr/bin/env python3
"""Tests for Cinema Viral v7 upgrades:
  1. Procedural dark cinematic audio bed + event-synced SFX + CTA swell (audio_fx.py)
  2. Broadcast-grade cinema animated charts v2 (chart_renderer.py)
  3. True word-by-word kinetic ASS captions + permanent 'na 100' / NAS100 fix
  4. Global zero B-roll repetition across full 48s timeline + viral hook pacing
  5. Animated gold-shimmer closing CTA with zero black frames & zero dead silence
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

AUTO_DIR = Path(__file__).resolve().parents[1]
if str(AUTO_DIR) not in sys.path:
    sys.path.insert(0, str(AUTO_DIR))

import audio_fx as afx
import chart_renderer as cr
import documentary_craft as dc
import viral_clipping as vc


def _read_wav_stereo_float(path: Path) -> tuple[int, np.ndarray]:
    with wave.open(str(path), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        raw = wf.readframes(wf.getnframes())
    arr = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    if ch == 2:
        arr = arr.reshape(-1, 2)
    else:
        arr = np.column_stack([arr, arr])
    return sr, arr


class TestCinemaViralV7(unittest.TestCase):
    def test_procedural_dark_bed_and_sfx_and_master_mix(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            bed_wav = afx.generate_cinematic_bed(3.0, tdp / "bed.wav", bpm=92.0, key="Dm")
            sr, bed = _read_wav_stereo_float(bed_wav)
            self.assertEqual(sr, 48000)
            self.assertEqual(bed.shape[1], 2)
            self.assertGreater(float(np.sqrt(np.mean(bed ** 2))), 0.05)

            # Verify low-pass warmth: sub/low energy (<300Hz) dominates vocal band (>800Hz)
            spec = np.abs(np.fft.rfft(bed[:, 0])) ** 2
            freqs = np.fft.rfftfreq(bed.shape[0], d=1.0 / sr)
            low_e = float(np.sum(spec[(freqs >= 25.0) & (freqs <= 300.0)]))
            mid_e = float(np.sum(spec[(freqs >= 800.0) & (freqs <= 4000.0)]))
            self.assertGreater(low_e, mid_e * 20.0, "Cinematic bed must not compete with male vocal band")

            # Verify all 3 core SFX synthesize cleanly
            for kind in ("whoosh", "sub_drop", "confirm_chime"):
                sfx_p = afx.generate_cinema_sfx(kind, tdp / f"{kind}.wav")
                s_sr, s_arr = _read_wav_stereo_float(sfx_p)
                self.assertEqual(s_sr, 48000)
                self.assertEqual(s_arr.shape[1], 2)
                self.assertGreater(float(np.max(np.abs(s_arr))), 0.3)

            # Verify event-synced SFX track and master mix with synthetic voice tone
            t = np.arange(int(3.0 * 48000), dtype=np.float64) / 48000.0
            voice = np.column_stack([0.35 * np.sin(2.0 * np.pi * 160.0 * t)] * 2)
            voice_wav = afx._write_stereo_wav(voice, tdp / "voice.wav")
            master_wav = afx.mix_cinema_master(
                voice_wav,
                3.0,
                tdp / "master.wav",
                sfx_events=[(0.2, "whoosh", -16.0), (1.0, "sub_drop", -12.0), (2.0, "confirm_chime", -15.0)],
            )
            m_sr, m_arr = _read_wav_stereo_float(master_wav)
            self.assertEqual(m_sr, 48000)
            self.assertGreater(float(np.sqrt(np.mean(m_arr ** 2))), 0.05)

            # Verify CTA audio tail is NOT dead silence
            cta_wav = afx.generate_cta_audio_tail(2.6, tdp / "cta_audio.wav", bed_offset_s=45.0)
            c_sr, c_arr = _read_wav_stereo_float(cta_wav)
            self.assertEqual(c_sr, 48000)
            mid_rms = float(np.sqrt(np.mean(c_arr[24000:96000] ** 2)))
            self.assertGreater(mid_rms, 0.015, "Closing CTA audio tail must carry audible music bed swell")

    def test_zero_na_100_split_ticker_caption_regression(self):
        # TTS pronunciation maps NAS100 cleanly so JorgeNeural never says 'na cien'
        self.assertIn("Nasdaq cien", vc.prepare_tts_text("Mira SPX y NAS100 hoy.", "es"))
        self.assertIn("Nasdaq one hundred", vc.prepare_tts_text("Watch SPX and NAS100 today.", "en"))

        # Caption display normalization repairs any accidental split variants
        for broken in ("en SPX y na 100:", "en SPX y NAS 100", "en Nasdaq cien ahora"):
            fixed = dc.normalize_caption_display(broken)
            self.assertIn("NAS100", fixed)
            self.assertNotIn("na 100", fixed.lower())

        # WordBoundary stream returning ["Nasdaq", "cien"] aligns cleanly to single "NAS100:" display token
        spoken = "Mira SPX y NAS100: liquidez debajo del nivel."
        timings = [
            {"text": "Mira", "start": 0.10, "end": 0.35},
            {"text": "SPX", "start": 0.40, "end": 0.85},
            {"text": "y", "start": 0.90, "end": 1.00},
            {"text": "Nasdaq", "start": 1.05, "end": 1.45},
            {"text": "cien", "start": 1.46, "end": 1.80},
            {"text": "liquidez", "start": 1.90, "end": 2.35},
            {"text": "debajo", "start": 2.40, "end": 2.75},
            {"text": "del", "start": 2.78, "end": 2.95},
            {"text": "nivel", "start": 2.98, "end": 3.40},
        ]
        chunks = dc.build_word_by_word_chunks(spoken, timings, 3.6, lang="es")
        all_words = [w["text"] for ch in chunks for w in ch["words"]]
        self.assertTrue(any("NAS100" in w for w in all_words), f"NAS100 missing from chunks: {all_words}")
        self.assertFalse(any("NA 100" in w for w in all_words))

        with tempfile.TemporaryDirectory() as td:
            ass_path = vc.build_viral_ass([], Path(td) / "kinetic.ass", word_chunks=chunks)
            ass_txt = ass_path.read_text(encoding="utf-8")
            self.assertIn("NAS100", ass_txt)
            self.assertNotIn("NA 100", ass_txt.upper())

    def test_word_by_word_kinetic_ass_highlights_and_pop_tags(self):
        spoken = "El barrido de liquidez saca stops en NAS100 antes del cierre."
        chunks = dc.build_word_by_word_chunks(spoken, None, 4.5, lang="es")
        self.assertGreaterEqual(len(chunks), 3)
        with tempfile.TemporaryDirectory() as td:
            ass_path = vc.build_viral_ass([], Path(td) / "wbw.ass", word_chunks=chunks, margin_v=390)
            txt = ass_path.read_text(encoding="utf-8")
            dialogues = [ln for ln in txt.splitlines() if ln.startswith("Dialogue:")]
            # Must emit one Dialogue per spoken word for true word-by-word active highlighting
            self.assertEqual(len(dialogues), len(spoken.split()))
            # Cinema gold (#F5B82E -> &H002EB8F5&) and Emerald power words (#16C784 -> &H0084C716&)
            self.assertIn(vc.CINEMA_GOLD_BGR, txt)
            self.assertIn(vc.CINEMA_EMERALD_BGR, txt)
            # Chunk pop-in 	 scale animation present
            self.assertIn("\\t(0,95,\\fscx100\\fscy100)", txt)
            # Lower safe zone preserved
            self.assertIn(",80,80,390,1", txt)

    def test_global_zero_broll_repetition_and_viral_hook_pacing(self):
        tl = vc.build_opus_timeline(
            48.0,
            broll_cues=None,
            beat_boundaries=[4.2, 8.8, 13.5, 19.0, 25.0, 31.2, 37.5, 43.0],
            mix_broll=True,
            hook_pacing=True,
        )
        # Opening 0:00-0:10 hook must have punchy 2.0-2.8s beats
        hook_segs = [s for s in tl if s["start"] < 9.0]
        self.assertGreaterEqual(len(hook_segs), 4)
        for s in hook_segs[:4]:
            d = s["end"] - s["start"]
            self.assertGreaterEqual(d, 1.9, f"Hook segment too short: {s}")
            self.assertLessEqual(d, 2.9, f"Hook segment too slow for viral retention: {s}")

        # Core breakdown chart beats after 0:10 should be fuller (3.0-4.8s)
        core_charts = [s for s in tl if s["kind"] == "chart" and s["start"] >= 9.0 and s["end"] < 47.0]
        self.assertTrue(any(3.0 <= (s["end"] - s["start"]) <= 5.0 for s in core_charts))

        # Global anti-repeat: CTA backdrop + all B-roll segments must never duplicate a single stem
        pool = vc._available_brolls()
        used: set[str] = set()
        cta_clip = vc._select_cta_backdrop_clip()
        if cta_clip is not None:
            used.add(cta_clip.stem)
        broll_segs = [s for s in tl if s["kind"] == "broll"]
        picked_stems: list[str] = []
        for _ in broll_segs:
            chosen = vc._pick_unused_dark_broll(None, pool, used)
            if chosen is not None:
                picked_stems.append(chosen.stem)
        self.assertEqual(len(picked_stems), len(set(picked_stems)), f"Repeated B-roll stems: {picked_stems}")
        if cta_clip is not None:
            self.assertNotIn(cta_clip.stem, picked_stems, "CTA backdrop stem duplicated in body B-roll!")

    def test_chart_v2_and_animated_cta_zero_black_frames(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            chart_mp4 = cr.render_native_chart_segment(
                scene_key="ny_open_sweep",
                duration=1.2,
                out_mp4=tdp / "sweep_v2.mp4",
                lang="es",
                seed=1,
            )
            self.assertEqual(vc.ffprobe_video_size(chart_mp4), (1080, 1920))

            body_mp4 = tdp / "body.mp4"
            vc._run([
                "ffmpeg", "-y", "-i", str(chart_mp4),
                "-f", "lavfi", "-t", "1.2", "-i", "anullsrc=r=48000:cl=stereo",
                "-c:v", "copy", "-c:a", "aac", "-shortest", str(body_mp4),
            ])
            cta_mp4 = vc._render_closing_clip("es", 1.4, tdp, tdp / "cta_v7.mp4", bed_offset_s=45.0)
            joined = vc._concat_clips_seamless([body_mp4, cta_mp4], tdp / "joined_v7.mp4", xfade_dur=0.24)

            probe = subprocess.run(
                ["ffmpeg", "-i", str(joined), "-vf", "blackdetect=d=0.02:pix_th=0.10", "-an", "-f", "null", "-"],
                capture_output=True, text=True, check=True,
            )
            self.assertNotIn("black_start:", probe.stderr, f"Black flash detected in v7: {probe.stderr}")


if __name__ == "__main__":
    unittest.main()
