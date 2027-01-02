#!/usr/bin/env python3
"""Unit tests for Challenge v5: conversational scripts, Higgsfield voice + fallback, beat sync, and SFX."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
for p in (REPO_ROOT, REPO_ROOT / "automation", REPO_ROOT / "automation" / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import challenge_series as cs
from test_challenge_series import SAMPLE_FOOTAGE_OUTPUT


class TestChallengeV5(unittest.TestCase):
    def _day3_scoreboard(self) -> dict:
        parsed = cs.parse_footage_stats(SAMPLE_FOOTAGE_OUTPUT)
        sb = cs.build_challenge_scoreboard(parsed)
        sb["balance_usd"] = 494.62
        sb["previous_balance_usd"] = 499.84
        sb["day_pnl_usd"] = -5.22
        return sb

    def test_conversational_scripts_es_and_en(self) -> None:
        sb = self._day3_scoreboard()
        candles = {
            "candles": [
                {"time_et": "09:40", "o": 48400, "h": 48420, "l": 48390, "c": 48410},
                {"time_et": "09:48", "o": 48390, "h": 48395, "l": 48350, "c": 48355},
                {"time_et": "09:55", "o": 48350, "h": 48355, "l": 48300, "c": 48310},
            ]
        }
        nar_es = cs.build_challenge_narration(sb, lang="es", candle_data=candles)
        nar_en = cs.build_challenge_narration(sb, lang="en", candle_data=candles)

        # Conversational rounded numbers, exact balance, no decimal dumps
        self.assertIn("unos 5 dólares", nar_es["script"])
        self.assertIn("el precio se giró y me sacó: unos 51 puntos abajo.", nar_es["script"])
        self.assertIn("494 dólares con 62", nar_es["script"])
        self.assertIn("Cuenta demo. Solo educativo.", nar_es["script"])
        self.assertIn("enlace en el perfil", nar_es["script"])
        self.assertNotIn("-1.04%", nar_es["script"])
        self.assertNotIn("-1.08%", nar_es["script"])
        self.assertEqual(nar_es["script"].lower().count("solo educativo"), 1)

        self.assertIn("about 5 dollars", nar_en["script"])
        self.assertIn("About 51 points", nar_en["script"])
        self.assertIn("494 dollars and 62 cents", nar_en["script"])
        self.assertIn("link in profile", nar_en["script"])
        self.assertIn("Demo account, educational only.", nar_en["script"])
        self.assertNotIn("-1.04%", nar_en["script"])

    def test_detect_challenge_beat_times_monotonic(self) -> None:
        words = [
            {"text": "Día", "start": 0.0, "end": 0.3},
            {"text": "9:40", "start": 8.5, "end": 8.9},
            {"text": "stop.", "start": 17.3, "end": 17.6},
            {"text": "gráfico:", "start": 21.1, "end": 21.6},
            {"text": "saldo", "start": 28.0, "end": 28.3},
            {"text": "riesgo,", "start": 31.2, "end": 31.6},
            {"text": "perfil.", "start": 41.2, "end": 41.7},
        ]
        bt = cs.detect_challenge_beat_times(words, 48.0, lang="es")
        self.assertAlmostEqual(bt["entry"], 8.5)
        self.assertAlmostEqual(bt["exit"], 17.3)
        self.assertAlmostEqual(bt["post"], 21.1)
        self.assertAlmostEqual(bt["balance"], 28.0)
        self.assertAlmostEqual(bt["rules"], 31.2)
        self.assertAlmostEqual(bt["cta"], 41.2)

    def test_higgsfield_fallback_to_edge_tts(self) -> None:
        fake_edge = {
            "mp3": "/tmp/fake.mp3",
            "tts_text": "hello",
            "voice": "es-MX-JorgeNeural",
            "rate": "+10%",
            "duration_s": 45.0,
            "words": [{"text": "Día", "start": 0.0, "end": 0.3}],
            "cues": [{"start": 0.0, "end": 0.3, "text": "Día", "words": [{"text": "Día", "start": 0.0, "end": 0.3}]}],
            "captions_joined": "Día",
        }
        with mock.patch.dict(
            os.environ,
            {"HIGGSFIELD_API_KEY": "test_key", "HIGGSFIELD_AUDIO_ENDPOINT": "https://invalid.local/audio"},
        ), mock.patch.object(
            cs, "_synthesize_higgsfield_api_audio", side_effect=RuntimeError("boom")
        ), mock.patch.object(
            cs, "synthesize_challenge_tts", return_value=dict(fake_edge)
        ) as m_edge:
            res = cs.synthesize_challenge_voice("Día 3", lang="es", out_mp3=Path("/tmp/out.mp3"))
        m_edge.assert_called_once()
        self.assertEqual(res["voice_provider"], "edge_tts")
        self.assertIn("beat_times", res)

    def test_music_bed_and_beat_sfx_wavs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bed = cs._generate_broadcast_bed_wav(Path(td) / "bed.wav", 6.0)
            sfx = cs._generate_beat_sfx_wav(
                Path(td) / "sfx.wav",
                6.0,
                {"entry": 1.0, "exit": 2.5, "balance": 4.0},
            )
            for p in (bed, sfx):
                self.assertTrue(p.is_file())
                with wave.open(str(p), "rb") as wf:
                    self.assertEqual(wf.getnchannels(), 2)
                    self.assertEqual(wf.getframerate(), 48000)
                    self.assertGreater(wf.getnframes(), 48000 * 5)


if __name__ == "__main__":
    unittest.main()
