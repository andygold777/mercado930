import sys
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[2]
for p in (REPO_ROOT, REPO_ROOT / "automation"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import challenge_series as cs
from test_challenge_series import SAMPLE_FOOTAGE_OUTPUT


class TestChallengeV4(unittest.TestCase):
    def test_spanish_money_is_spoken_as_dollars(self):
        cases = {
            "$500": "Quinientos dólares",
            "$499.84": "Cuatrocientos noventa y nueve dólares con ochenta y cuatro centavos",
            "-$5.22": "menos cinco dólares con veintidós centavos",
            "+$1.01": "más un dólar con un centavo",
            "$0.07": "Cero dólares con siete centavos",
            "$1,250.50": "Mil doscientos cincuenta dólares con cincuenta centavos",
            "$5.00": "Cinco dólares",
        }
        for written, spoken in cases.items():
            with self.subTest(written=written):
                self.assertEqual(cs.build_challenge_tts_text(written, lang="es"), spoken)

    def test_english_money_is_spoken_as_dollars(self):
        self.assertEqual(
            cs.build_challenge_tts_text("From $499.84 to $494.62: -$5.22, +$1.01, -1.04%.", lang="en"),
            "From four hundred ninety-nine dollars and eighty-four cents to four hundred ninety-four dollars and sixty-two cents: minus five dollars and twenty-two cents, plus one dollar and one cent, minus one point zero four percent.",
        )

    def test_synthesis_separates_speech_and_keeps_caption_timing(self):
        script = "Saldo de $499.84 a $494.62: -$5.22."
        spoken = [
            ("Saldo", 0.0, 0.3), ("de", 0.3, 0.4),
            ("cuatrocientos noventa y nueve dólares", 0.4, 1.4), ("con", 1.4, 1.5), ("ochenta y cuatro centavos", 1.5, 2.4),
            ("a", 2.4, 2.5),
            ("cuatrocientos noventa y cuatro dólares", 2.5, 3.5), ("con", 3.5, 3.6), ("sesenta y dos centavos", 3.6, 4.4),
            ("menos cinco dólares", 4.6, 5.5), ("con veintidós centavos", 5.5, 6.5),
        ]
        boundaries = [{"text": t, "start": a, "end": b} for t, a, b in spoken]
        seen = {}

        async def fake_stream(text, **kwargs):
            seen["text"] = text
            return boundaries

        with mock.patch.object(cs, "_edge_tts_stream", side_effect=fake_stream),              mock.patch.object(cs.subprocess, "check_output", return_value="7.0"):
            result = cs.synthesize_challenge_tts(script, lang="es", out_mp3=Path("/tmp/unused.mp3"))

        self.assertIn("cuatrocientos noventa y nueve dólares con ochenta y cuatro centavos", seen["text"])
        self.assertNotIn("$", seen["text"])
        self.assertEqual(result["captions_joined"], "Saldo de $499.84 a $494.62 -$5.22")
        money = [(w["text"], w["start"], w["end"]) for w in result["words"] if "$" in w["text"]]
        self.assertEqual(money, [
            ("$499.84", 0.4, 2.4),
            ("$494.62", 2.5, 4.4),
            ("-$5.22", 4.6, 6.5),
        ])

    def test_mapping_handles_merged_english_boundaries(self):
        script = "Day 3 of the $500 demo: $10 to $12."
        spoken = [
            {"text": "Day three of the five hundred dollars demo", "start": 0.0, "end": 3.0},
            {"text": "ten dollars to twelve dollars", "start": 3.2, "end": 5.0},
        ]
        mapped = cs.map_tts_boundaries_to_captions(script, spoken, lang="en")
        self.assertEqual(
            " ".join(w["text"] for w in mapped),
            "Day 3 of the $500 demo $10 to $12",
        )
        for prev, cur in zip(mapped, mapped[1:]):
            self.assertLessEqual(prev["start"], cur["start"])
            self.assertLessEqual(cur["start"], cur["end"])

    def test_reaction_loop_is_animated_and_loops_continuously(self):
        import numpy as np

        src = REPO_ROOT / "assets/avatars/reaction_loop_blazer_02_navy.mp4"
        if not src.is_file():
            self.skipTest("reaction asset unavailable")
        frames = cs._load_reaction_pip_frames(src)
        self.assertGreater(len(frames), 90)
        self.assertEqual(frames[0].size, (cs.PIP_SIZE, cs.PIP_SIZE))
        self.assertEqual(frames[0].getpixel((0, 0))[3], 0)
        self.assertEqual(frames[0].getpixel((cs.PIP_SIZE // 2, cs.PIP_SIZE // 2))[3], 255)
        a = np.asarray(frames[0].convert("RGB"), dtype=float)
        b = np.asarray(frames[90].convert("RGB"), dtype=float)
        self.assertGreater(float(np.abs(a - b).mean()), 3.0)
        self.assertIs(cs._reaction_pip_frame(frames, len(frames)), frames[-2])

    def test_layout_labels_and_caption_safe_area(self):
        sb = cs.build_challenge_scoreboard(cs.parse_footage_stats(SAMPLE_FOOTAGE_OUTPUT))
        bg = cs._make_background_base(is_loss=True)
        cues = [{
            "start": 0.0, "end": 50.0, "text": "de $499.84 a $494.62",
            "words": [{"text": w, "start": 0.0, "end": 50.0} for w in "de $499.84 a $494.62".split()],
        }]
        for lang, label in (("es", "CUENTA DEMO"), ("en", "DEMO ACCOUNT")):
            for t in (1.0, 48.0):
                texts = []
                chart_boxes = []
                original_text = ImageDraw.ImageDraw.text
                original_fallback = cs._draw_pl_timeline_fallback

                def capture_text(draw, xy, text, *args, **kwargs):
                    texts.append((str(text), xy))
                    return original_text(draw, xy, text, *args, **kwargs)

                def capture_chart(draw, **kwargs):
                    chart_boxes.append(kwargs["box"])
                    return original_fallback(draw, **kwargs)

                with mock.patch.object(ImageDraw.ImageDraw, "text", capture_text),                      mock.patch.object(cs, "_draw_pl_timeline_fallback", capture_chart):
                    cs._render_challenge_frame(
                        base_bg=bg, t_s=t, total_dur_s=50, scoreboard=sb,
                        candle_data={"candles": []}, cues=cues, lang=lang,
                        entry_time_et="09:40", exit_time_et="09:48",
                        post_stop_continued=False, has_pip_corner=True,
                    )
                values = [text for text, _ in texts]
                self.assertIn(label, values)
                self.assertNotIn("DEMO REAL", values)
                self.assertNotIn("REAL DEMO", values)
                self.assertGreater(chart_boxes[0][3] - chart_boxes[0][1], 630)
                caption = next(xy for text, xy in reversed(texts) if text == "$499.84")
                self.assertGreater(caption[1], chart_boxes[0][3])
                self.assertLess(caption[1], 1332)
                self.assertGreaterEqual(caption[0], 120)
                self.assertLessEqual(caption[0], 960)
                if t == 48.0:
                    self.assertIn("EMPIEZA EN 3 PASOS" if lang == "es" else "START IN 3 STEPS", values)
                    self.assertIn("Enlace en el perfil" if lang == "es" else "Link in profile", values)
                    self.assertFalse(any("github.io" in v or "http" in v or "bio" in v.lower().split() for v in values))


if __name__ == "__main__":
    unittest.main()
