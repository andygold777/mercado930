import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import v9_highlights as v9  # noqa: E402
import shorts_engine as se  # noqa: E402

VTT = """WEBVTT

00:10:00.000 --> 00:10:02.000 align:start
SPX and NAS100

00:10:02.000 --> 00:10:04.000 align:start
SPX and NAS100
pair the ATM signal
"""


class V10DailyTests(unittest.TestCase):
    def test_deduplicate_vtt_cues_parses_timestamps(self):
        cues = v9.deduplicate_vtt_cues(VTT)
        self.assertTrue(cues)
        self.assertAlmostEqual(cues[0]["start"], 600.0, places=2)
        texts = [c["text"] for c in cues]
        self.assertEqual(len(texts), len(set(texts)))

    def test_engine_flag_defaults_to_viral(self):
        self.assertEqual(se.parse_args([]).engine, "viral")
        self.assertEqual(se.parse_args(["--engine", "v12"]).engine, "v12")
        self.assertEqual(se.parse_args(["--engine", "v10"]).engine, "v10")
        self.assertEqual(se.parse_args(["--engine", "studio"]).engine, "studio")
        self.assertEqual(se.parse_args(["--engine", "legacy"]).engine, "legacy")

    def test_workflow_persists_history_and_cover(self):
        text = (HERE.parents[1] / ".github" / "workflows" / "shorts-autopost.yml").read_text(encoding="utf-8")
        self.assertIn("actions/cache/restore@v4", text)
        self.assertIn("actions/cache/save@v4", text)
        self.assertIn("automation/state/v9_history.json", text)
        self.assertIn("output/shorts/cover.png", text)
        self.assertIn('cron: "11,41 16,17,18 * * 0,6"', text)
        self.assertEqual(text.count("cron:"), 3)

    def test_empty_ledger_loads(self):
        ledger = v9.load_ledger(HERE.parent / "state" / "v9_history.json")
        self.assertEqual(ledger["used_segments"], [])


if __name__ == "__main__":
    unittest.main()
