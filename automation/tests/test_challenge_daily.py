import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT, ROOT / "automation", ROOT / "automation" / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import challenge_daily as cd
import challenge_series as cs
import multiclip_publish as mp
import youtube_admin as ya
from automation import training_library as tl
from test_challenge_series import SAMPLE_FOOTAGE_OUTPUT


class TestChallengeDaily(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.ledger = self.dir / "multiclip_published.json"
        cd.write_json(self.ledger, {"version": 1, "updated_at": "", "days": {}, "used_clip_keys": {}})
        self.sb = cs.build_challenge_scoreboard(
            cs.parse_footage_stats(SAMPLE_FOOTAGE_OUTPUT),
            episode_date=dt.date(2026, 12, 30),
        )
        self.video = self.dir / "video.mp4"
        self.video.write_bytes(b"verified-video")
        meta = cd.build_metadata(self.sb)
        self.payload = {
            "episode_date": "2026-12-30",
            "day_number": 3,
            "mp4_filename": self.video.name,
            "sha256": cd.sha256(self.video),
            "duration_s": 49.83,
            **meta,
        }
        self.payload_path = self.dir / "challenge_payload.json"
        cd.write_json(self.payload_path, self.payload)

    def tearDown(self):
        self.tmp.cleanup()

    def test_next_day_skips_published_weekends_and_holiday(self):
        stats = {"broker": {"health": {"openPositions": 0}}}
        state = cd.load_ledger(self.ledger)
        now = dt.datetime(2027, 1, 1, 20, 0, tzinfo=dt.timezone.utc)
        self.assertEqual(cd.find_next_date(stats, state, now=now), dt.date(2026, 12, 30))
        cd.record_youtube(state, self.payload, "yt3", now, self.ledger)
        self.assertEqual(cd.find_next_date(stats, state, now=now), dt.date(2026, 12, 31))
        state["challenge_episodes"]["2026-12-31"] = {"youtube_video_id": "yt4", "day_number": 4}
        early = dt.datetime(2027, 1, 4, 16, 0, tzinfo=dt.timezone.utc)
        self.assertIsNone(cd.find_next_date(stats, state, now=early))
        later = dt.datetime(2027, 1, 4, 18, 0, tzinfo=dt.timezone.utc)
        self.assertEqual(cd.find_next_date(stats, state, now=later), dt.date(2027, 1, 4))
        stats["broker"]["health"]["openPositions"] = 1
        self.assertIsNone(cd.find_next_date(stats, state, now=later))

    def api(self, endpoint, params, token):
        if endpoint == "videos":
            return {"items": [{"id": "yt3", "snippet": {"channelId": cd.CHANNEL}, "status": {"privacyStatus": "public"}}]}
        if endpoint == "playlists":
            return {"items": [{"id": "PL3", "status": {"privacyStatus": "public"}}]}
        raise AssertionError(endpoint)

    def patched(self):
        return [
            mock.patch.object(ya, "refresh_access_token", return_value="token"),
            mock.patch.object(cd, "recent_channel_videos", return_value=[]),
            mock.patch.object(ya, "yt_api_get", side_effect=self.api),
        ]

    def test_publish_records_shared_daily_slot_and_retry_only_repairs_playlist(self):
        patches = self.patched()
        for p in patches:
            p.start()
        try:
            with mock.patch.object(cd, "upload_public", return_value={"id": "yt3"}) as upload, \
                 mock.patch.object(cs, "add_video_to_challenge_playlist", side_effect=[
                     RuntimeError("playlist temporarily unavailable"),
                     {"playlist_id": "PL3"},
                 ]):
                with self.assertRaisesRegex(RuntimeError, "playlist temporarily"):
                    cd.upload_staged(self.payload_path, state_path=self.ledger)
                state = cd.load_ledger(self.ledger)
                self.assertEqual(sum(len(v) for v in state["days"].values()), 1)
                self.assertEqual(state["challenge_episodes"]["2026-12-30"]["youtube_video_id"], "yt3")
                result = cd.upload_staged(self.payload_path, state_path=self.ledger)
                self.assertEqual(result["status"], "already_published")
                self.assertEqual(result["playlist_id"], "PL3")
                self.assertEqual(upload.call_count, 1)
                state = cd.load_ledger(self.ledger)
                self.assertEqual(sum(len(v) for v in state["days"].values()), 1)
        finally:
            for p in reversed(patches):
                p.stop()

    def test_daily_cap_blocks_upload(self):
        state = cd.load_ledger(self.ledger)
        today = mp.ast_date_str()
        state["days"][today] = [{"youtube_video_id": str(i)} for i in range(mp.MAX_ES_MULTICLIP_PER_DAY)]
        cd.write_json(self.ledger, state)
        patches = self.patched()
        for p in patches:
            p.start()
        try:
            with mock.patch.object(cd, "upload_public") as upload:
                with self.assertRaisesRegex(RuntimeError, "Daily cap"):
                    cd.upload_staged(self.payload_path, state_path=self.ledger)
                upload.assert_not_called()
        finally:
            for p in reversed(patches):
                p.stop()

    def test_playlist_helper_uses_existing_training_library_signature(self):
        state_path = self.dir / "playlist.json"
        with mock.patch.object(tl, "list_my_playlists", return_value=[
                {"id": "PL3", "snippet": {"title": cs.CHALLENGE_PLAYLIST_TITLE,
                 "description": cs.CHALLENGE_PLAYLIST_DESCRIPTION}, "status": {"privacyStatus": "public"}}
             ]), \
             mock.patch.object(tl, "list_playlist_video_ids", return_value=[]), \
             mock.patch.object(tl, "insert_playlist_item") as insert:
            result = cs.add_video_to_challenge_playlist("token", video_id="yt3", state_path=state_path)
        self.assertEqual(result["playlist_id"], "PL3")
        insert.assert_called_once()

    def test_corrupt_ledger_fails_closed(self):
        self.ledger.write_text("{broken")
        with self.assertRaises(json.JSONDecodeError):
            cd.load_ledger(self.ledger)

    def test_titles_and_captions_for_all_outcomes(self):
        for outcome in ("stop_respected", "no_trade", "target_hit", "green_day", "be_protected", "loss_limit_hit"):
            sb = dict(self.sb)
            sb.update(episode_date="2026-12-31", day_number=4, outcome_kind=outcome)
            for day in (4, 5):
                sb["day_number"] = day
                meta = cd.build_metadata(sb)
                cd.validate_es(meta["title"], meta["description"])
                cd.validate_en(meta["tiktok_caption"])
