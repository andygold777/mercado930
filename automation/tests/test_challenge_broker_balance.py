import copy
import datetime as dt
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from automation import challenge_series as cs
from automation.tests.test_challenge_series import SAMPLE_FOOTAGE_OUTPUT, _challenge_plan


def broker_data():
    return {
        "health": {
            "balance": 494.62,
            "equity": 494.62,
            "openPositions": 0,
            "weeklyPnl": -5.2,
        },
        "history": [
            {"date": "2026-12-29", "balanceAfter": 499.84},
            {"date": "2026-12-30", "balanceAfter": 494.62},
        ],
    }


def stats(data=None):
    parsed = cs.parse_footage_stats(SAMPLE_FOOTAGE_OUTPUT)
    parsed["broker"] = broker_data() if data is None else data
    return parsed


class TestChallengeBrokerBalance(unittest.TestCase):
    def test_day_and_total_use_broker_balances(self):
        sb = cs.build_challenge_scoreboard(stats(), episode_date=dt.date(2026, 12, 30))
        self.assertEqual(sb["balance_source"], "broker")
        self.assertEqual(sb["balance_usd"], 494.62)
        self.assertEqual(sb["previous_balance_usd"], 499.84)
        self.assertEqual(sb["day_pnl_usd"], -5.22)
        self.assertEqual(sb["day_pnl_pct"], -1.04)
        self.assertEqual(sb["running_pnl_usd"], -5.38)
        self.assertEqual(sb["running_pnl_pct"], -1.08)
        self.assertEqual(sb["day_pnl_pts"], -51.3)
        self.assertIn("-$5.22", sb["cold_open_es"])
        self.assertNotIn("1% RESPETADO", sb["rule_status_es"])

    def test_historical_and_no_trade_days(self):
        first = cs.build_challenge_scoreboard(stats(), episode_date=dt.date(2026, 12, 28))
        self.assertEqual(first["balance_usd"], 500.0)
        self.assertEqual(first["day_pnl_usd"], 0.0)

        second = cs.build_challenge_scoreboard(stats(), episode_date=dt.date(2026, 12, 29))
        self.assertEqual(second["balance_usd"], 499.84)
        self.assertEqual(second["previous_balance_usd"], 500.0)
        self.assertEqual(second["day_pnl_usd"], -0.16)
        self.assertNotIn("broker_equity_usd", second)

        later = cs.build_challenge_scoreboard(stats(), episode_date=dt.date(2026, 12, 31))
        self.assertEqual(later["balance_usd"], 494.62)
        self.assertEqual(later["day_pnl_usd"], 0.0)
        self.assertEqual(later["running_pnl_usd"], -5.38)

    def test_current_health_balance_is_authoritative(self):
        data = broker_data()
        data["health"]["balance"] = 499.99
        sb = cs.build_challenge_scoreboard(stats(data), episode_date=dt.date(2026, 12, 30))
        self.assertEqual(sb["balance_usd"], 499.99)
        self.assertEqual(sb["day_pnl_usd"], 0.15)

    def test_only_whitelisted_fields_are_retained(self):
        data = broker_data()
        data["accountId"] = "PRIVATE-ACCOUNT"
        data["health"]["accountId"] = "PRIVATE-ACCOUNT"
        data["health"]["account"] = "PRIVATE-ACCOUNT"
        data["history"][0]["positionId"] = "PRIVATE-POSITION"
        parsed = cs.parse_broker_data(json.dumps(data))
        self.assertEqual(set(parsed["health"]), set(cs.BROKER_HEALTH_FIELDS))
        sb = cs.build_challenge_scoreboard(stats(data))
        text = json.dumps([parsed, sb])
        self.assertNotIn("PRIVATE", text)

    def test_remote_command_sanitizes_before_output(self):
        # Run the actual remote script locally against mocked HTTP and filesystem.
        js = cs._BROKER_REMOTE_JS
        harness = (
            "const Module=require('module');"
            "const load=Module._load;"
            "Module._load=function(name,...args){"
            "if(name==='fs')return {readFileSync:()=>JSON.stringify({"
            "dateEt:'2026-12-30',balanceAfter:494.62,positionId:'PRIVATE-POSITION'})+'\\n'};"
            "return load.call(this,name,...args);};"
            "global.fetch=async()=>({ok:true,json:async()=>({"
            "balance:494.62,equity:494.62,openPositions:0,weeklyPnl:-5.2,"
            "accountId:'PRIVATE-ACCOUNT'})});\n"
        )
        proc = subprocess.run(["node", "-"], input=harness + js, capture_output=True, text=True, timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("PRIVATE", proc.stdout + proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["health"], broker_data()["health"])

    def test_fetch_attaches_broker_data(self):
        calls = []

        def run(cmd, **kwargs):
            calls.append(cmd)
            if cmd[-1] == cs.DEFAULT_STATS_CMD:
                return subprocess.CompletedProcess(cmd, 0, SAMPLE_FOOTAGE_OUTPUT, "")
            return subprocess.CompletedProcess(cmd, 0, json.dumps(broker_data()), "")

        with patch.object(cs.subprocess, "run", side_effect=run):
            result = cs.fetch_vg_sniper_stats()
        self.assertEqual(len(calls), 2)
        self.assertEqual(result["broker"]["health"]["balance"], 494.62)

    def test_fetch_failure_does_not_fall_back_or_leak(self):
        def run(cmd, **kwargs):
            if cmd[-1] == cs.DEFAULT_STATS_CMD:
                return subprocess.CompletedProcess(cmd, 0, SAMPLE_FOOTAGE_OUTPUT, "")
            return subprocess.CompletedProcess(cmd, 1, "PRIVATE-ACCOUNT", "PRIVATE-ACCOUNT")

        with patch.object(cs.subprocess, "run", side_effect=run):
            with self.assertRaises(RuntimeError) as caught:
                cs.fetch_vg_sniper_stats()
        self.assertNotIn("PRIVATE", str(caught.exception))

        with self.assertRaises(ValueError) as bad:
            cs.parse_broker_data("PRIVATE-ACCOUNT")
        self.assertNotIn("PRIVATE", str(bad.exception))

    def test_invalid_or_missing_balance_is_rejected(self):
        for value in (None, "494.62", True, float("nan"), float("inf")):
            data = broker_data()
            data["health"]["balance"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                cs.build_challenge_scoreboard(stats(data))
        data = broker_data()
        data["history"][0]["balanceAfter"] = None
        with self.assertRaises(ValueError):
            cs.build_challenge_scoreboard(stats(data))

    def test_stale_plan_scoreboard_is_rejected(self):
        actual = cs.build_challenge_scoreboard(stats())
        old = cs.build_challenge_scoreboard(cs.parse_footage_stats(SAMPLE_FOOTAGE_OUTPUT))
        cs.assert_challenge_hooks_match(_challenge_plan(actual)["clips"][0], actual, copy.deepcopy(actual))
        with self.assertRaises(ValueError):
            cs.assert_challenge_hooks_match(_challenge_plan(old)["clips"][0], old, actual)
        with patch.object(cs, "fetch_vg_sniper_stats", return_value=stats()):
            self.assertEqual(cs.refresh_challenge_scoreboard_from_broker(old), actual)


if __name__ == "__main__":
    unittest.main()
