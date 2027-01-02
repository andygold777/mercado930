#!/usr/bin/env python3
"""Unit tests for the standalone VG Sniper Demo Challenge Daily Shorts Series."""
from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
AUTOMATION_DIR = REPO_ROOT / "automation"
for p in (REPO_ROOT, AUTOMATION_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import challenge_series as cs
import multiclip_engine as me
import multiclip_publish as mp


SAMPLE_FOOTAGE_OUTPUT = """
=== VG SNIPER DEMO RECAP (CLEAN / ANONYMIZED FOR VIDEO) ===
Sample Size: 2 trades | Win Rate: 0% | Total: -52.00 pts (-$5.20) | Max DD: -$5.20

Trade Highlights:
#1 [2026-12-29] US30 SELL (ATM) -> -0.70 pts | -$0.07 [BE protected]
#2 [2026-12-30] US30 BUY (ATM) -> -51.30 pts | -$5.13
"""


def _challenge_plan(sb: dict) -> dict:
    return {
        "schema_version": me.EDIT_PLAN_SCHEMA_VERSION,
        "batch_id": "2027-01-01-challenge-day3",
        "clips": [
            {
                "rank": 1,
                "video_id": "challenge_day03_2026-12-30",
                "render_mode": "challenge_episode",
                "entry_time_et": "09:40",
                "exit_time_et": "09:48",
                "challenge_scoreboard": sb,
            }
        ],
    }


class TestChallengeSeries(unittest.TestCase):
    def test_parse_footage_stats_exact(self) -> None:
        parsed = cs.parse_footage_stats(SAMPLE_FOOTAGE_OUTPUT)
        self.assertEqual(parsed["sample_size"], 2)
        self.assertEqual(parsed["win_rate_pct"], 0.0)
        self.assertAlmostEqual(parsed["total_pts"], -52.0)
        self.assertAlmostEqual(parsed["total_usd"], -5.20)
        self.assertEqual(len(parsed["trades"]), 2)
        self.assertEqual(parsed["trades"][0]["date"], "2026-12-29")
        self.assertEqual(parsed["trades"][0]["note"], "BE protected")
        self.assertEqual(parsed["trades"][1]["date"], "2026-12-30")
        self.assertEqual(parsed["trades"][1]["symbol"], "US30")

    def test_trading_day_number_skips_weekends_and_holidays(self) -> None:
        self.assertEqual(cs.compute_trading_day_number(dt.date(2026, 12, 28)), 1)
        self.assertEqual(cs.compute_trading_day_number(dt.date(2026, 12, 29)), 2)
        self.assertEqual(cs.compute_trading_day_number(dt.date(2026, 12, 30)), 3)
        self.assertEqual(cs.compute_trading_day_number(dt.date(2026, 12, 31)), 4)
        # Jan 1 is a market holiday, Jan 2-3 weekend -> Jan 4 is Day 5
        self.assertEqual(cs.compute_trading_day_number(dt.date(2027, 1, 4)), 5)

    def test_build_scoreboard_matches_real_stats(self) -> None:
        parsed = cs.parse_footage_stats(SAMPLE_FOOTAGE_OUTPUT)
        sb = cs.build_challenge_scoreboard(parsed)
        self.assertEqual(sb["day_number"], 3)
        self.assertEqual(sb["episode_date"], "2026-12-30")
        self.assertAlmostEqual(sb["balance_usd"], 494.80)
        self.assertAlmostEqual(sb["day_pnl_usd"], -5.13)
        self.assertAlmostEqual(sb["day_pnl_pct"], -1.03)
        self.assertAlmostEqual(sb["running_pnl_pct"], -1.04)
        self.assertEqual(sb["trades_taken"], 1)
        self.assertEqual(sb["outcome_kind"], "stop_respected")
        self.assertGreaterEqual(len(sb["equity_curve"]), 4)

    def test_privacy_guard_blocks_private_leaks(self) -> None:
        for bad in (
            "Contact test@example.com for access",
            "Account #12345678 balance $500",
            "https://hooks.example.com/webhook/abc123",
            "Join https://t.me/+secretInviteHash",
            "Signal from THE ATM SIGNALS channel",
        ):
            self.assertTrue(cs.find_private_data_leaks(bad), f"Should have blocked: {bad}")
            with self.assertRaises(ValueError):
                cs.assert_no_private_data(bad)

    def test_standalone_edit_plan_and_zuri_separation_guard(self) -> None:
        parsed = cs.parse_footage_stats(SAMPLE_FOOTAGE_OUTPUT)
        sb = cs.build_challenge_scoreboard(parsed)
        plan = _challenge_plan(sb)
        self.assertEqual(me.validate_edit_plan(plan), [])

        # Pure Zuri lesson clip MUST NEVER carry a challenge_scoreboard
        mixed_plan = {
            "schema_version": me.EDIT_PLAN_SCHEMA_VERSION,
            "batch_id": "bad-mixed",
            "clips": [
                {
                    "rank": 1,
                    "video_id": "oyxLPuhnB7M",
                    "start_s": 100.0,
                    "end_s": 150.0,
                    "render_mode": "zuri_pip_series",
                    "blazer_id": "blazer_02",
                    "top_panel": "US30",
                    "bottom_panel": "NAS100",
                    "hook_es": "Espera confirmación antes de entrar.",
                    "lesson_es": "La paciencia protege el capital.",
                    "apply_tomorrow_es": "Espera el cierre de vela.",
                    "captions_es": [{"start_s": 0.0, "end_s": 3.0, "text_es": "Espera confirmación."}],
                    "challenge_scoreboard": sb,
                }
            ],
        }
        errs = me.validate_edit_plan(mixed_plan)
        self.assertTrue(
            any("non_challenge_clip_has_challenge_scoreboard" in e for e in errs),
            f"Expected separation error, got: {errs}",
        )

    def test_metadata_distinct_pattern_and_compliance(self) -> None:
        parsed = cs.parse_footage_stats(SAMPLE_FOOTAGE_OUTPUT)
        sb = cs.build_challenge_scoreboard(parsed)
        plan = _challenge_plan(sb)

        es_meta = mp.build_multiclip_youtube_metadata(
            plan["clips"][0], part_idx=1, total_parts=1, publish_date=dt.date(2027, 1, 1)
        )
        self.assertTrue(es_meta["title"].startswith("Reto demo $500 · Día 3:"))
        self.assertEqual(es_meta["playlist_title"], "Reto demo $500 con las reglas de Zuri")
        self.assertEqual(es_meta["description"].count("Solo educativo."), 1)
        self.assertIn("Cuenta DEMO. Solo educativo.", es_meta["description"])
        self.assertIn("https://andygold777.github.io/mercado930/empieza/", es_meta["description"])
        self.assertNotIn("en bio", es_meta["description"].lower())
        self.assertNotIn("youtube.com/watch?v=", es_meta["description"].lower())

        en_meta = cs.build_challenge_tiktok_metadata_en(plan["clips"][0], sb)
        self.assertTrue(en_meta["title"].startswith("$500 Demo Challenge · Day 3:"))
        self.assertIn("DEMO account. Educational only.", en_meta["caption"])
        self.assertIn("https://andygold777.github.io/mercado930/start/", en_meta["caption"])

    def test_challenge_not_added_to_metodo_zuri_training_playlists(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            lib_path = Path(td) / "training_library.json"
            lib_path.write_text(json.dumps({"modules": [], "lessons": []}), encoding="utf-8")
            item = {
                "render_mode": "challenge_episode",
                "title": "Reto demo $500 · Día 3: la regla me sacó con -$5.22",
                "description": "Cuenta DEMO. Solo educativo.",
                "video_id": "challenge_day03_2026-12-30",
            }
            res = mp._record_to_training_library_and_playlists(
                item=item,
                youtube_video_id="yt_chal_test_1",
                private_only=False,
                library_path=lib_path,
            )
            self.assertIsNotNone(res)
            self.assertIsNone(res["lesson"])
            saved = json.loads(lib_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["lessons"], [])

    def test_narration_and_candle_fallback(self) -> None:
        parsed = cs.parse_footage_stats(SAMPLE_FOOTAGE_OUTPUT)
        sb = cs.build_challenge_scoreboard(parsed)
        nar_es = cs.build_challenge_narration(sb, lang="es")
        nar_en = cs.build_challenge_narration(sb, lang="en")
        self.assertIn("Día 3", nar_es["script"])
        self.assertIn("en el perfil", nar_es["script"])
        self.assertNotIn("en bio", nar_es["script"].lower())
        self.assertIn("Day 3", nar_en["script"])
        self.assertIn("Demo account, educational only", nar_en["script"])

        # Fallback when HTTP fails must never invent prices
        def _fail_get(*_args, **_kwargs):
            raise RuntimeError("offline")

        fb = cs.fetch_real_trade_candles("US30", "2026-12-30", http_get=_fail_get)
        self.assertEqual(fb["source"], "pl_timeline_fallback")
        self.assertEqual(fb["candles"], [])

    def test_publisher_ledger_counts_toward_daily_max_and_no_repeat_titles(self) -> None:
        parsed = cs.parse_footage_stats(SAMPLE_FOOTAGE_OUTPUT)
        sb = cs.build_challenge_scoreboard(parsed)
        plan = _challenge_plan(sb)
        es_meta = mp.build_multiclip_youtube_metadata(
            plan["clips"][0], part_idx=1, total_parts=1, publish_date=dt.date(2027, 1, 1)
        )
        with tempfile.TemporaryDirectory() as td:
            state_path = Path(td) / "multiclip_state.json"
            now = dt.datetime(2027, 1, 1, 12, 0, tzinfo=mp.AST_TZ)
            self.assertEqual(mp.remaining_daily_slots(now=now, state_path=state_path), mp.MAX_ES_MULTICLIP_PER_DAY)
            mp.record_multiclip_upload(
                video_id="challenge_day03_2026-12-30",
                start_s=0.0,
                end_s=50.0,
                youtube_video_id="yt_test_chal_01",
                title=es_meta["title"],
                publish_at_utc="2027-01-01T20:00:00Z",
                publish_at_ast="2027-01-01 16:00 AST",
                series_badge="DÍA 3 · DEMO $500",
                now=now,
                state_path=state_path,
                clip_history_path=Path(td) / "zuri_clip_history.json",
            )
            self.assertEqual(mp.remaining_daily_slots(now=now, state_path=state_path), mp.MAX_ES_MULTICLIP_PER_DAY - 1)
            recent = mp.recent_titles_set(now=now, state_path=state_path, published_days_dir=Path(td))
            self.assertIn(mp.normalize_title(es_meta["title"]), recent)

    def test_scoreboard_card_renders_png(self) -> None:
        parsed = cs.parse_footage_stats(SAMPLE_FOOTAGE_OUTPUT)
        sb = cs.build_challenge_scoreboard(parsed)
        with tempfile.TemporaryDirectory() as td:
            p1 = cs.render_scoreboard_card_png(sb, lang="es", out_png=Path(td) / "sb_es.png")
            p2 = cs.render_scoreboard_card_png(sb, lang="en", out_png=Path(td) / "sb_en.png")
            self.assertTrue(p1.is_file() and p1.stat().st_size > 1000)
            self.assertTrue(p2.is_file() and p2.stat().st_size > 1000)


if __name__ == "__main__":
    unittest.main()
