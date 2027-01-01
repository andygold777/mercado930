from __future__ import annotations

import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from automation import challenge_series as cs  # noqa: E402
from automation import multiclip_engine as me  # noqa: E402
from automation import multiclip_publish as mp  # noqa: E402


SAMPLE_FOOTAGE_OUTPUT = """=== VG SNIPER DEMO RECAP (CLEAN / ANONYMIZED FOR VIDEO) ===
Sample Size: 2 trades | Win Rate: 0% | Total: -52.00 pts (-$5.20) | Max DD: -$5.20

Trade Highlights:
#1 [2026-12-29] US30 SELL (ATM) -> -0.70 pts | -$0.07 [BE protected]
#2 [2026-12-30] US30 BUY (ATM) -> -51.30 pts | -$5.13
"""


def _challenge_plan(scoreboard: dict) -> dict:
    return {
        "schema_version": me.EDIT_PLAN_SCHEMA_VERSION,
        "batch_id": "test-challenge-day3",
        "clips": [
            {
                "rank": 1,
                "video_id": "oyxLPuhnB7M",
                "start_s": 3535.0,
                "end_s": 3658.0,
                "render_mode": "challenge_episode",
                "blazer_id": "blazer_02_navy",
                "top_panel": "us30_1m",
                "bottom_panel": "nas_1m",
                "hook_type": "mistake",
                "cold_open_at_zero": True,
                "loop_ending": True,
                "challenge_scoreboard": scoreboard,
                "hook_es": "Día 3: -$5.13 en US30. Así protegió la regla el capital.",
                "lesson_es": "Sin volumen en US30 se respeta el límite y no se fuerza.",
                "apply_tomorrow_es": "Revisa el volumen en la apertura 9:30 antes de operar.",
                "next_teaser_es": "¿Qué pasa en el Día 4? Mañana a las 9:30 lo vemos.",
                "captions_es": [
                    {"start_s": 0.2, "end_s": 3.5, "text": "Protege tu capital cuando no hay volumen."},
                    {"start_s": 3.6, "end_s": 8.0, "text": "Mira cuánto se movió US30 en la apertura hoy."},
                ],
                "render_en": True,
                "hook_en": "Day 3: -$5.13 on US30. How the 1% rule protected capital.",
                "lesson_en": "When US30 lacks volume, respect the limit and walk away.",
                "apply_tomorrow_en": "Check opening volume at 9:30 NY before entering.",
                "next_teaser_en": "What happens on Day 4? Follow tomorrow at 9:30 NY.",
                "captions_en": [
                    {"start_s": 0.2, "end_s": 3.5, "text": "Protect your capital when volume is low."},
                    {"start_s": 3.6, "end_s": 8.0, "text": "Look at how little US30 moved at market open today."},
                ],
            }
        ],
    }


class TestChallengeSeries(unittest.TestCase):
    def test_parse_footage_stats_exact(self) -> None:
        parsed = cs.parse_footage_stats(SAMPLE_FOOTAGE_OUTPUT)
        self.assertEqual(parsed["sample_size"], 2)
        self.assertAlmostEqual(parsed["win_rate_pct"], 0.0)
        self.assertAlmostEqual(parsed["total_pts"], -52.0)
        self.assertAlmostEqual(parsed["total_usd"], -5.20)
        self.assertAlmostEqual(parsed["max_dd_usd"], -5.20)
        self.assertEqual(len(parsed["trades"]), 2)
        self.assertEqual(parsed["trades"][0]["date"], "2026-12-29")
        self.assertEqual(parsed["trades"][0]["note"], "BE protected")
        self.assertEqual(parsed["trades"][1]["date"], "2026-12-30")
        self.assertAlmostEqual(parsed["trades"][1]["usd"], -5.13)

    def test_trading_day_number_skips_weekends_and_holidays(self) -> None:
        self.assertEqual(cs.compute_trading_day_number(dt.date(2026, 12, 28)), 1)
        self.assertEqual(cs.compute_trading_day_number(dt.date(2026, 12, 29)), 2)
        self.assertEqual(cs.compute_trading_day_number(dt.date(2026, 12, 30)), 3)
        self.assertEqual(cs.compute_trading_day_number(dt.date(2026, 12, 31)), 4)
        # Jan 1 is holiday, Jan 2-3 weekend -> Jan 4 is Day 5
        self.assertEqual(cs.compute_trading_day_number(dt.date(2027, 1, 4)), 5)

    def test_build_scoreboard_matches_real_stats(self) -> None:
        parsed = cs.parse_footage_stats(SAMPLE_FOOTAGE_OUTPUT)
        sb = cs.build_challenge_scoreboard(parsed)
        self.assertEqual(sb["day_number"], 3)
        self.assertEqual(sb["episode_date"], "2026-12-30")
        self.assertAlmostEqual(sb["balance_usd"], 494.80)
        self.assertAlmostEqual(sb["day_pnl_usd"], -5.13)
        self.assertAlmostEqual(sb["day_pnl_pct"], -1.03)
        self.assertAlmostEqual(sb["running_pnl_usd"], -5.20)
        self.assertAlmostEqual(sb["running_pnl_pct"], -1.04)
        self.assertEqual(sb["trades_taken"], 1)
        self.assertEqual(sb["outcome_kind"], "stop_respected")

    def test_privacy_guard_blocks_private_leaks(self) -> None:
        self.assertTrue(cs.find_private_data_leaks("account #9918273"))
        self.assertTrue(cs.find_private_data_leaks("user@example.com"))
        self.assertTrue(cs.find_private_data_leaks("https://hooks.example.com/webhook/abc"))
        self.assertTrue(cs.find_private_data_leaks("https://t.me/+secretInvite"))
        self.assertTrue(cs.find_private_data_leaks("THE ATM SIGNALS"))
        self.assertEqual(cs.find_private_data_leaks(SAMPLE_FOOTAGE_OUTPUT), [])

    def test_edit_plan_and_metadata_compliance(self) -> None:
        parsed = cs.parse_footage_stats(SAMPLE_FOOTAGE_OUTPUT)
        sb = cs.build_challenge_scoreboard(parsed)
        plan = _challenge_plan(sb)
        self.assertEqual(me.validate_edit_plan(plan), [])

        es_meta = mp.build_multiclip_youtube_metadata(
            plan["clips"][0], part_idx=1, total_parts=1, publish_date=dt.date(2027, 1, 1)
        )
        self.assertIn("Reto demo $500 con las reglas de Zuri", es_meta["title"])
        self.assertIn("Día 3", es_meta["title"])
        self.assertIn("Cuenta DEMO. Solo educativo.", es_meta["description"])
        self.assertEqual(es_meta["description"].count("Solo educativo."), 1)
        self.assertIn("en el perfil", es_meta["description"].lower())
        self.assertNotIn("en bio", es_meta["description"].lower())
        self.assertIn("https://andygold777.github.io/mercado930/empieza/", es_meta["description"])
        self.assertIn("afiliado", es_meta["description"].lower())

        en_meta = cs.build_challenge_tiktok_metadata_en(plan["clips"][0], sb)
        self.assertIn("$500 Demo Challenge", en_meta["title"])
        self.assertIn("DEMO account. Educational only.", en_meta["caption"])
        self.assertIn("https://andygold777.github.io/mercado930/start/", en_meta["caption"])

    def test_publisher_ledger_counts_toward_daily_max_and_no_repeat_titles(self) -> None:
        parsed = cs.parse_footage_stats(SAMPLE_FOOTAGE_OUTPUT)
        sb = cs.build_challenge_scoreboard(parsed)
        plan = _challenge_plan(sb)
        es_meta = mp.build_multiclip_youtube_metadata(
            plan["clips"][0], part_idx=1, total_parts=1, publish_date=dt.date(2027, 1, 1)
        )
        with tempfile.TemporaryDirectory() as td:
            state_path = Path(td) / "multiclip_published.json"
            now = dt.datetime(2027, 1, 1, 16, 0, tzinfo=dt.timezone.utc)
            self.assertEqual(mp.remaining_daily_slots(now=now, state_path=state_path), 3)
            mp.record_multiclip_upload(
                video_id="oyxLPuhnB7M",
                start_s=3535.0,
                end_s=3658.0,
                youtube_video_id="yt_test_chal_01",
                title=es_meta["title"],
                publish_at_utc="2027-01-01T20:00:00Z",
                publish_at_ast="2027-01-01 16:00 AST",
                series_badge="DÍA 3 · DEMO $500",
                now=now,
                state_path=state_path,
                clip_history_path=Path(td) / "zuri_clip_history.json",
            )
            self.assertEqual(mp.remaining_daily_slots(now=now, state_path=state_path), 2)
            recent = mp.recent_titles_set(now=now, state_path=state_path, published_days_dir=Path(td))
            self.assertIn(mp.normalize_title(es_meta["title"]), recent)

    def test_scoreboard_and_frame_overlay_render_pngs(self) -> None:
        parsed = cs.parse_footage_stats(SAMPLE_FOOTAGE_OUTPUT)
        sb = cs.build_challenge_scoreboard(parsed)
        tpl = me.VISUAL_TEMPLATES[0]
        with tempfile.TemporaryDirectory() as td:
            p1 = cs.render_scoreboard_card_png(sb, lang="es", template=tpl, out_png=Path(td) / "sb_es.png")
            p2 = cs.render_scoreboard_card_png(sb, lang="en", template=tpl, out_png=Path(td) / "sb_en.png")
            p3 = cs.render_challenge_frame_overlay(
                headline="Día 3: -$5.13 en US30",
                scoreboard=sb,
                top_label="US30 · 1M EN VIVO",
                bottom_label="NAS100 · 1M EN VIVO",
                lang="es",
                template=tpl,
                out_png=Path(td) / "frame_es.png",
            )
            self.assertTrue(p1.is_file() and p1.stat().st_size > 1000)
            self.assertTrue(p2.is_file() and p2.stat().st_size > 1000)
            self.assertTrue(p3.is_file() and p3.stat().st_size > 1000)


if __name__ == "__main__":
    unittest.main()
