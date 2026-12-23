#!/usr/bin/env python3
"""Daily 12:00 PM AST Spanish autopost: RECAP 9:30 NY + zero-fabrication win-rate wiring."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import clip_sync  # noqa: E402
import shorts_engine as se  # noqa: E402
import v9_highlights as v9  # noqa: E402
import v9_renderer as vr  # noqa: E402
import v11_directors_cut as v11  # noqa: E402

FIX = HERE / "fixtures" / "win_rate"


class DailyWiringBase(unittest.TestCase):
    def setUp(self):
        self.td = Path(tempfile.mkdtemp(prefix="daily_recap_"))
        self.ledger = self.td / "ledger.json"
        self.calls = {"v11": [], "v9": []}

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def run_daily(self, lang, vid, with_subs=True):
        work = self.td / f"work_{lang}_{vid}"
        if with_subs:
            (work / "subs").mkdir(parents=True)
            shutil.copy2(FIX / f"{vid}.excerpt.vtt", work / "subs" / "subs.en.vtt")
        cues = [{"start": 0.0, "end": 1.0, "text": "hello class"}]
        windows = [
            {"start_s": 10.0, "end_s": 30.0, "topic": "spx_pairing", "asset": "SPX", "score": 5},
            {"start_s": 40.0, "end_s": 60.0, "topic": "spx_pairing", "asset": "SPX", "score": 4},
        ]

        def fake_v11(sources, w, out, **kw):
            self.calls["v11"].append(kw)
            Path(out).write_bytes(b"x")
            script = v11.build_v11_recap_script(kw.get("win_rate"), recap=kw.get("recap", False))
            return {"out_mp4": str(out), "full_script": v11.v11_full_script(script),
                    "series_label": script.get("series_label"), "win_rate": script.get("win_rate")}

        def fake_v9(*a, **kw):
            self.calls["v9"].append(kw)
            return {"full_script": "v10", "engine_version": "v10_studio"}

        with mock.patch.object(vr, "_load_class_cues", return_value=cues), \
             mock.patch.object(v9, "score_highlight_windows", return_value=windows), \
             mock.patch.object(clip_sync, "download_section", side_effect=lambda *a, **k: Path(a[3]).write_bytes(b"c")), \
             mock.patch.object(v11, "render_v11_directors_cut", side_effect=fake_v11), \
             mock.patch.object(vr, "render_v9_short", side_effect=fake_v9):
            return vr.render_v10_daily(
                lang, se.load_sources(), work, work / "short.mp4",
                video_url=f"https://www.youtube.com/watch?v={vid}",
                ledger_path=self.ledger, update_ledger=False,
            )


class DailySpanishRecapTests(DailyWiringBase):
    def test_es_daily_uses_recap_and_real_win_rate(self):
        res = self.run_daily("es", "Or3PKqruydQ")
        self.assertEqual(len(self.calls["v11"]), 1)
        self.assertEqual(self.calls["v9"], [])
        kw = self.calls["v11"][0]
        self.assertTrue(kw["recap"])
        self.assertEqual(kw["win_rate"]["value_pct"], "92.7")
        self.assertEqual(kw["win_rate"]["source_video_id"], "Or3PKqruydQ")
        self.assertEqual(res["recap_badge"], "RECAP 9:30 NY")
        self.assertEqual(res["series_label"], "RECAP 9:30 NY")
        self.assertEqual(res["directors_cut"], "v11_recap")
        self.assertEqual(res["engine_version"], "v10_studio")
        self.assertEqual(res["win_rate_reported"]["timestamp_hms"], "0:57:23")
        self.assertIn("En la clase, Coach Zuri reportó un récord de 92,7 por ciento", res["full_script"])
        self.assertIn("youtube_snippet", res)
        self.assertIn("tiktok_caption", res)
        se.assert_no_english_leak(res["tiktok_caption"])
        se.assert_no_english_leak(res["youtube_snippet"]["title"])

    def test_es_daily_without_stated_win_rate_shows_no_stat(self):
        res = self.run_daily("es", "Xth6S98tqG4")
        kw = self.calls["v11"][0]
        self.assertTrue(kw["recap"])
        self.assertIsNone(kw["win_rate"])
        self.assertIsNone(res["win_rate_reported"])
        self.assertEqual(res["series_label"], "RECAP 9:30 NY")
        self.assertNotIn("reportó", res["full_script"])
        self.assertNotIn("%", res["full_script"].replace("1%", ""))

    def test_es_daily_falls_back_to_caption_cues_when_no_subs_file(self):
        res = self.run_daily("es", "Or3PKqruydQ", with_subs=False)
        self.assertEqual(res["win_rate_source"], "caption_cues")
        self.assertIsNone(self.calls["v11"][0]["win_rate"])  # cues had no statement -> no stat

    def test_es_daily_falls_back_to_v10_if_v11_fails(self):
        with mock.patch.object(vr, "render_v11_daily_es_recap", side_effect=RuntimeError("boom")):
            res = self.run_daily("es", "Or3PKqruydQ")
        self.assertEqual(len(self.calls["v9"]), 1)
        self.assertEqual(res["full_script"], "v10")


class DailyEnglishUnchangedTests(DailyWiringBase):
    def test_en_daily_still_uses_v10_studio(self):
        res = self.run_daily("en", "Or3PKqruydQ")
        self.assertEqual(self.calls["v11"], [])
        self.assertEqual(len(self.calls["v9"]), 1)
        self.assertEqual(res["engine_version"], "v10_studio")

    def test_workflow_schedule_unchanged(self):
        text = (HERE.parents[1] / ".github" / "workflows" / "shorts-autopost.yml").read_text(encoding="utf-8")
        self.assertIn("python3 automation/shorts_engine.py --mode auto --lang es --scheduled", text)
        self.assertIn('cron: "0 16 * * *"', text)


if __name__ == "__main__":
    unittest.main()
