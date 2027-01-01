from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from automation import weekly_report as wr  # noqa: E402
from automation import youtube_oauth_reauth as reauth  # noqa: E402
from bot import click_tracker as ct  # noqa: E402
from bot import welcome_funnel as wf  # noqa: E402


class TestTrackerHardeningAndWeeklyReport(unittest.TestCase):
    def test_distributed_publish_burst_flagged_across_different_ips(self) -> None:
        rows = [
            {
                "id": 1,
                "ts": "2027-01-01T19:45:13+00:00",
                "slug": "vg",
                "src": "organic_short",
                "utm_source": "youtube_shorts",
                "utm_content": "mc_Or3PKqruydQ_2461_p1",
                "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/158.0.0.0",
                "ip_hash": "ip_aaa",
                "is_bot": 0,
                "bot_reason": "",
            },
            {
                "id": 2,
                "ts": "2027-01-01T19:45:14+00:00",
                "slug": "cm",
                "src": "organic_short",
                "utm_source": "youtube_shorts",
                "utm_content": "mc_Or3PKqruydQ_2461_p1",
                "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/157.0.0.0",
                "ip_hash": "ip_bbb",
                "is_bot": 0,
                "bot_reason": "",
            },
            # Real human 2.5 hours later
            {
                "id": 3,
                "ts": "2027-01-01T22:15:10+00:00",
                "slug": "cm",
                "src": "organic_short",
                "utm_source": "youtube_shorts",
                "utm_content": "mc_Or3PKqruydQ_2461_p1",
                "user_agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/604.1",
                "ip_hash": "ip_human",
                "is_bot": 0,
                "bot_reason": "",
            },
        ]
        annotated = ct.annotate_bot_clicks(rows)
        self.assertTrue(annotated[0]["is_bot"])
        self.assertEqual(annotated[0]["bot_reason"], "burst_5s")
        self.assertTrue(annotated[1]["is_bot"])
        self.assertEqual(annotated[1]["bot_reason"], "burst_5s")
        self.assertFalse(annotated[2]["is_bot"])

    def test_x_safari_unfurler_and_deploy_check_flagged(self) -> None:
        is_bot, reason = ct.classify_click_single(src="deploy_check")
        self.assertTrue(is_bot)
        self.assertEqual(reason, "test_audit")

        rows = [
            {
                "id": 10,
                "ts": "2027-01-01T16:32:29+00:00",
                "slug": "calc_en",
                "src": "x",
                "utm_source": "",
                "utm_content": "",
                "user_agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
                "ip_hash": "ip_x",
                "is_bot": 0,
                "bot_reason": "",
            }
        ]
        ann = ct.annotate_bot_clicks(rows)
        self.assertTrue(ann[0]["is_bot"])
        self.assertEqual(ann[0]["bot_reason"], "link_unfurler")

    def test_backfill_preserves_raw_rows_and_updates_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "clicks.db"
            ct.record_click("cm", src="deploy_check", db_path=db)
            ct.record_click(
                "vg",
                src="organic_short",
                utm_source="youtube_shorts",
                utm_content="clip_1",
                user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 18_0) Safari/604.1",
                ip_hash="human_1",
                db_path=db,
            )
            # Manually reset is_bot=0 to simulate legacy rows
            conn = sqlite3.connect(str(db))
            conn.execute("UPDATE clicks SET is_bot = 0, bot_reason = ''")
            conn.commit()
            conn.close()

            res = ct.backfill_bot_flags(db)
            self.assertEqual(res["total"], 2)
            self.assertEqual(res["after_bots"], 1)
            self.assertEqual(res["after_human"], 1)

    def test_welcome_funnel_logs_start_and_lotaje_to_bot_events(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "telegram_events.sqlite"
            wf._record_funnel_event("START", 12345, source="start", event_type="command", db_path=db)
            wf._record_funnel_event("LOTAJE", 12345, source="command", event_type="command", db_path=db)
            summary = wf.summarize_bot_events(db_path=db, days=7)
            self.assertTrue(summary["available"])
            self.assertEqual(summary["total"], 2)
            self.assertEqual(summary["unique_users"], 1)
            self.assertEqual(summary["by_keyword"].get("START"), 1)
            self.assertEqual(summary["by_keyword"].get("LOTAJE"), 1)

    def test_oauth_consent_url_contains_analytics_scope(self) -> None:
        url_es = reauth.build_consent_url("demo-client-id", channel="es")
        self.assertIn("yt-analytics.readonly", url_es)
        self.assertIn("youtube.force-ssl", url_es)
        self.assertIn("youtube.upload", url_es)
        self.assertIn("access_type=offline", url_es)
        self.assertIn("prompt=consent", url_es)

        url_en = reauth.build_consent_url("demo-client-id", channel="en")
        self.assertIn("yt-analytics.readonly", url_en)
        self.assertIn("youtube.readonly", url_en)

    def test_weekly_report_aggregates_by_hook_type(self) -> None:
        ledger = {
            "days": {
                "2027-01-01": [
                    {"youtube_video_id": "v1", "hook_type": "mistake", "title": "T1"},
                    {"youtube_video_id": "v2", "hook_type": "question", "title": "T2"},
                    {"youtube_video_id": "v3", "hook_type": "mistake", "title": "T3"},
                ]
            }
        }
        es_videos = [
            {"id": "v1", "viewCount": 120, "title": "T1"},
            {"id": "v2", "viewCount": 40, "title": "T2"},
            {"id": "v3", "viewCount": 80, "title": "T3"},
        ]
        agg = wr.aggregate_by_hook_type(ledger, es_videos)
        self.assertEqual(agg["mistake"]["clips"], 2)
        self.assertEqual(agg["mistake"]["total_views"], 200)
        self.assertEqual(agg["mistake"]["avg_views"], 100.0)
        self.assertEqual(agg["question"]["total_views"], 40)


if __name__ == "__main__":
    unittest.main()
