#!/usr/bin/env python3
"""Challenge v6: spelled-out speech, digit captions, word-synced visuals and consistent scoreboards."""
import sys
import unittest
from pathlib import Path
from unittest import mock

from PIL import ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[2]
for p in (REPO_ROOT, REPO_ROOT / "automation", REPO_ROOT / "automation" / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import challenge_series as cs
from test_challenge_series import SAMPLE_FOOTAGE_OUTPUT


def candles():
    out = []
    for minute in range(30):
        price = 48400 - minute * 3
        out.append({"time_et": f"{9 + (30 + minute) // 60:02d}:{(30 + minute) % 60:02d}",
                    "o": price, "h": price + 4, "l": price - 4, "c": price - 2})
    return {"candles": out, "ticker": "^DJI"}


def scoreboard():
    sb = cs.build_challenge_scoreboard(cs.parse_footage_stats(SAMPLE_FOOTAGE_OUTPUT))
    sb.update({
        "start_balance_usd": 500.0, "previous_balance_usd": 499.84,
        "balance_usd": 494.62, "day_pnl_usd": -5.22, "day_pnl_pts": -51.3,
        "day_pnl_pct": -1.04, "running_pnl_pct": -1.08,
        "trades_taken": 1, "outcome_kind": "stop_respected", "symbols_traded": ["US30"],
    })
    return sb


class TestChallengeV6(unittest.TestCase):
    def test_general_number_to_words(self):
        self.assertEqual(
            cs.build_challenge_tts_text(
                "US30 y NAS100: $500, 494 dólares con 62, 51 puntos, 1%, 2%. "
                "Usé 1 de 2 operaciones a las 9:40, las 9:48 y las 9:30.",
                lang="es"),
            "US30 y NAS100: quinientos dólares, cuatrocientos noventa y cuatro dólares con sesenta y dos, "
            "cincuenta y un puntos, uno por ciento, dos por ciento. "
            "Usé una de dos operaciones a las nueve y cuarenta, las nueve y cuarenta y ocho y las nueve y media.")
        self.assertEqual(
            cs.build_challenge_tts_text("US30 at 10:05, 21 points, -1.5%.", lang="en"),
            "US30 at ten oh five, twenty-one points, minus one point five percent.")
        self.assertEqual(cs.challenge_int_to_words(21521, "es"), "veintiún mil quinientos veintiuno")
        self.assertEqual(cs.challenge_int_to_words(100, "es"), "cien")
        self.assertEqual(cs.challenge_int_to_words(2000, "en"), "two thousand")

    def test_alias_free_spanish_narration(self):
        sb = scoreboard()
        for outcome in ("stop_respected", "target_hit", "no_trade", "loss_limit_hit"):
            sb["outcome_kind"] = outcome
            script = cs.build_challenge_narration(sb, lang="es", candle_data=candles())["script"]
            voice = cs.build_challenge_tts_text(script, lang="es")
            self.assertNotRegex(voice.lower(), r"\b(stop|trade|trading|pts)\b")
            self.assertNotRegex(voice.replace("US30", ""), r"\d")

    def test_alignment_across_whisper_formats_for_other_times(self):
        cases = [
            ("es", "A las 10:05, entró US30. A las 10:12 salió. Ahora mira el gráfico: 1% de riesgo.",
             ["A", "las", "10", ".05,", "entró", "US", "30.", "A", "las", "10", ".12", "salió.",
              "Ahora", "mira", "el", "gráfico:", "1", "%", "de", "riesgo."]),
            ("en", "At 10:05, US30 triggered. At 10:12 it closed. Now look at the chart: 1% risk.",
             ["At", "1005,", "US", "30", "triggered.", "At", "1012", "it", "closed.",
              "Now", "look", "at", "the", "chart:", "1", "%", "risk."]),
        ]
        for lang, script, transcript in cases:
            with self.subTest(lang=lang):
                spoken = [{"text": t, "start": i * 0.5, "end": i * 0.5 + 0.4} for i, t in enumerate(transcript)]
                words = cs.align_normalized_words(script, spoken, dur_s=40, lang=lang)
                self.assertEqual([w["text"] for w in words], script.split())
                beats = cs.detect_challenge_beat_times(
                    words, 40, lang=lang, entry_time_et="10:05", exit_time_et="10:12")
                expected = (2 * .5, 9 * .5, 13 * .5) if lang == "es" else (.5, 6 * .5, 10 * .5)
                self.assertEqual((beats["entry"], beats["exit"], beats["post"]), expected)

    def test_frames_change_exactly_on_beats(self):
        sb = scoreboard()
        bg = cs._make_background_base(is_loss=True)
        beats = {"entry": 8.28, "exit": 14.68, "post": 21.08, "balance": 28.58, "rules": 32.86, "cta": 40.14}
        original = ImageDraw.ImageDraw.text

        def capture(t, lang):
            values = []

            def text(draw, xy, value, *args, **kwargs):
                values.append(str(value))
                return original(draw, xy, value, *args, **kwargs)

            with mock.patch.object(ImageDraw.ImageDraw, "text", text):
                cs._render_challenge_frame(
                    base_bg=bg, t_s=t, total_dur_s=50, scoreboard=sb, candle_data=candles(),
                    cues=[], lang=lang, entry_time_et="09:40", exit_time_et="09:48",
                    post_stop_continued=True, beat_times=beats)
            return values

        for lang in ("es", "en"):
            prefixes = {
                "entry": "ENTRADA COMPRA" if lang == "es" else "ENTRY ",
                "exit": "SALIDA -" if lang == "es" else "STOP -",
                "post": "DESPUÉS DE SALIR" if lang == "es" else "WITHOUT STOP",
            }
            for key, prefix in prefixes.items():
                with self.subTest(lang=lang, beat=key):
                    before = capture(beats[key] - 1 / 30, lang)
                    at = capture(beats[key], lang)
                    self.assertFalse(any(v.startswith(prefix) for v in before), before)
                    self.assertTrue(any(v.startswith(prefix) for v in at), at)
            before = capture(beats["balance"] - .1, lang)
            after = capture(beats["balance"] + 1.3, lang)
            for value in ("$499.84", "$0.00", "0.00%", "-0.03%"):
                self.assertIn(value, before)
            for value in ("$494.62", "-$5.22", "-1.04%", "-1.08%"):
                self.assertIn(value, after)
            if lang == "es":
                import re
                for t in (1, 9, 15, 22, 30, 35, 45):
                    for value in capture(t, lang):
                        self.assertIsNone(re.search(r"\b(STOP|ET|PTS)\b", value), value)


if __name__ == "__main__":
    unittest.main()
