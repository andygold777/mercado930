from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from automation import multiclip_engine as mce  # noqa: E402
from automation import multiclip_publish as mp  # noqa: E402


def _base_plan() -> dict:
    return {
        "schema_version": mce.EDIT_PLAN_SCHEMA_VERSION,
        "batch_id": "test-growth-hooks",
        "clips": [
            {
                "video_id": "Or3PKqruydQ",
                "start_s": 100.0,
                "end_s": 145.0,
                "render_mode": "host_zuri_clip",
                "blazer_id": "blazer_02_navy",
                "intro_file": "intro_b02_navy.mp4",
                "outro_file": "outro_b02_navy.mp4",
                "top_panel": "spx",
                "bottom_panel": "nas100",
                "hook_type": "contradiction",
                "cold_open_at_zero": True,
                "cold_open_s": 3.0,
                "loop_ending": True,
                "hook_es": "¿Operas SPX solo? Por eso fallan tus entradas",
                "lesson_es": "Empareja SPX con NAS100 antes de entrar",
                "apply_tomorrow_es": "Espera confirmación en ambos índices a las 9:30",
                "captions_es": [
                    {"start_s": 0.2, "end_s": 3.0, "text": "Operar SPX solo te mete en entradas falsas."},
                    {"start_s": 3.1, "end_s": 8.0, "text": "Mira cómo Zuri confirma con NAS100 primero."},
                ],
                "render_en": True,
                "hook_en": "Trading SPX alone? That is why your entries fail",
                "lesson_en": "Pair SPX with NAS100 before entering",
                "apply_tomorrow_en": "Wait for both indices to align at 9:30 AM NY",
                "captions_en": [
                    {"start_s": 0.2, "end_s": 3.0, "text": "Trading SPX alone traps you in false breakouts."},
                    {"start_s": 3.1, "end_s": 8.0, "text": "Watch how Coach Zuri confirms with NAS100 first."},
                ],
            }
        ],
    }


class TestMulticlipGrowthHooksAndEN(unittest.TestCase):
    def test_valid_growth_plan_passes(self) -> None:
        errs = mce.validate_edit_plan(_base_plan())
        self.assertEqual(errs, [])

    def test_rejects_weak_opening_and_dead_first_2s(self) -> None:
        plan = _base_plan()
        plan["clips"][0]["hook_es"] = "Hola, en este video vamos a ver SPX"
        plan["clips"][0]["captions_es"][0]["start_s"] = 3.2
        errs = mce.validate_edit_plan(plan)
        self.assertTrue(any("weak_opening_hook_es" in e for e in errs))
        self.assertTrue(any("dead_opening_first_caption_at" in e for e in errs))

    def test_rejects_invalid_hook_type_and_bad_cold_open(self) -> None:
        plan = _base_plan()
        plan["clips"][0]["hook_type"] = "clickbait"
        plan["clips"][0]["cold_open_s"] = 9.0
        errs = mce.validate_edit_plan(plan)
        self.assertTrue(any("invalid_hook_type" in e for e in errs))
        self.assertTrue(any("invalid_cold_open_s" in e for e in errs))

    def test_hook_type_daily_rotation(self) -> None:
        ledger = {
            "days": {
                "2027-01-01": [
                    {"hook_type": "question"},
                    {"hook_type": "mistake"},
                ]
            }
        }
        nxt = mce.suggest_next_hook_types(ledger, count=3)
        self.assertEqual(nxt, ["countdown", "contradiction", "question"])
        self.assertEqual(len(set(nxt)), 3)

    def test_en_render_rejects_spanish_leaks_and_builds_compliant_metadata(self) -> None:
        plan = _base_plan()
        meta = mce.build_en_tiktok_metadata(plan["clips"][0])
        self.assertIn("Educational only.", meta["caption"])
        self.assertIn("affiliate links", meta["caption"])
        self.assertEqual(meta["hook_type"], "contradiction")

        bad_plan = _base_plan()
        bad_plan["clips"][0]["hook_en"] = "¿Por qué pierdes en SPX?"
        errs = mce.validate_edit_plan(bad_plan)
        self.assertTrue(any("spanish_leak_in_hook_en" in e for e in errs))
        with self.assertRaises(ValueError):
            mce.build_en_tiktok_metadata(bad_plan["clips"][0])

    def test_channel_language_guardrail_blocks_spanish_on_en_channel(self) -> None:
        with self.assertRaises(ValueError):
            mp.assert_channel_language_match(
                mp.YOUTUBE_CHANNEL_EN_ID,
                "Por Qué Operar SPX Solo Afecta Tus Entradas",
            )
        mp.assert_channel_language_match(
            mp.YOUTUBE_CHANNEL_EN_ID,
            "Why Trading SPX Alone Hurts Your Entries",
            "Pair SPX with NAS100. Educational only.",
        )


if __name__ == "__main__":
    unittest.main()
