#!/usr/bin/env python3
"""Unit tests for the Mercado 930 X auto-poster."""
from __future__ import annotations

import datetime as dt
import os
import sys
import tempfile
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import x_autopost as xp  # noqa: E402
from oauth1 import oauth1_header, percent_encode  # noqa: E402

ET = ZoneInfo("America/New_York")


class CopyRotationTests(unittest.TestCase):
    def test_weekend_is_recap(self):
        now = dt.datetime(2026, 12, 19, 11, 0, tzinfo=ET)  # Saturday
        self.assertEqual(xp.pick_pillar(now, "weekend"), "recap")

    def test_morning_is_boss(self):
        now = dt.datetime(2026, 12, 21, 8, 45, tzinfo=ET)  # Monday
        self.assertEqual(xp.pick_pillar(now, "morning"), "boss")

    def test_rotation_is_deterministic(self):
        now = dt.datetime(2026, 12, 22, 13, 30, tzinfo=ET)
        a = xp.pick_copy(now, "midday")
        b = xp.pick_copy(now, "midday")
        self.assertEqual(a["tweet"], b["tweet"])
        self.assertEqual(a["pillar"], b["pillar"])
        self.assertEqual(a["variant"], b["variant"])

    def test_weekdays_cover_multiple_pillars(self):
        seen = set()
        start = dt.datetime(2026, 12, 21, 8, 45, tzinfo=ET)
        for day in range(5):
            now = start + dt.timedelta(days=day)
            for slot in ("morning", "midday", "evening"):
                seen.add(xp.pick_pillar(now, slot))
        seen.add("recap")
        self.assertEqual(seen, set(xp.PILLARS))

    def test_all_tweets_fit_x_limit(self):
        now = dt.datetime(2026, 12, 21, 8, 45, tzinfo=ET)
        for pillar, variants in xp.COPY.items():
            for i, item in enumerate(variants):
                n = xp.tweet_length(item["tweet"])
                self.assertLessEqual(n, 280, f"{pillar} v{i} is {n} chars")
                self.assertTrue(item["headline"])
                self.assertIn("headline", item)

    def test_copy_contains_brand_and_disclaimer_when_needed(self):
        now = dt.datetime(2026, 12, 23, 18, 30, tzinfo=ET)
        afk = xp.pick_copy(now, "evening", pillar="afk")
        self.assertIn("15%", afk["tweet"])
        self.assertTrue("capital" in afk["tweet"].lower() or "garant" in afk["tweet"].lower())
        power = xp.pick_copy(now, "midday", pillar="powerup")
        self.assertIn("400%", power["tweet"] + power["headline"] + power["sub"])
        self.assertIn("207-246-95-46.sslip.io/go/cm", power["tweet"])

    def test_copy_and_card_data_have_no_rpg_guild_terms(self):
        banned = ("gremio", "guild", "quest log", "weekend raid")
        for blob in xp.public_copy_blobs():
            lower = blob.lower()
            for term in banned:
                self.assertNotIn(term, lower, f"{term!r} found in: {blob}")
            self.assertEqual(xp.banned_copy_hits(blob), [])
        now = dt.datetime(2026, 12, 21, 8, 45, tzinfo=ET)
        for slot in xp.SLOTS:
            copy = xp.pick_copy(now, slot if slot != "weekend" else "weekend")
            packed = " ".join([
                copy["tweet"], copy["headline"], copy["sub"], copy["badge"],
                copy.get("kicker") or "", " ".join(copy.get("highlights") or []),
            ])
            self.assertEqual(xp.banned_copy_hits(packed), [], packed)
            self.assertTrue(copy["badge"])
            self.assertGreaterEqual(len(copy["highlights"]), 2)

    def test_real_links_rotate_by_pillar(self):
        now = dt.datetime(2026, 12, 23, 18, 30, tzinfo=ET)
        links = {
            "boss": "https://207-246-95-46.sslip.io/go/empieza?src=x&utm_source=x&utm_medium=social&utm_campaign=x_autopost",
            "powerup": "https://207-246-95-46.sslip.io/go/cm?src=x&utm_source=x&utm_medium=social&utm_campaign=x_autopost",
            "afk": "https://207-246-95-46.sslip.io/go/cm?src=x&utm_source=x&utm_medium=social&utm_campaign=x_autopost",
            "shield": "https://207-246-95-46.sslip.io/go/vg?src=x&utm_source=x&utm_medium=social&utm_campaign=x_autopost",
            "recap": "https://youtube.com/@vectorgames_",
        }
        # Every pillar's variant pool must include its natural CTA at least once.
        for pillar, url in links.items():
            blob = "\n".join(item["tweet"] for item in xp.COPY[pillar])
            self.assertIn(url, blob, pillar)
        shield_blob = "\n".join(item["tweet"] for item in xp.COPY["shield"])
        self.assertTrue(
            "calculadora" in shield_blob or "whop.com" in shield_blob
        )
        recap = xp.pick_copy(now, "weekend", pillar="recap")
        self.assertTrue(recap["tweet"])


class ScheduleTests(unittest.TestCase):
    def test_morning_window(self):
        now = dt.datetime(2026, 12, 21, 8, 50, tzinfo=ET)
        self.assertEqual(xp.match_scheduled_slot(now), "morning")

    def test_wrong_dst_hour_skips(self):
        now = dt.datetime(2026, 12, 21, 7, 45, tzinfo=ET)
        self.assertIsNone(xp.match_scheduled_slot(now))

    def test_saturday_weekend(self):
        now = dt.datetime(2026, 12, 19, 11, 5, tzinfo=ET)
        self.assertEqual(xp.match_scheduled_slot(now), "weekend")

    def test_sunday_skips(self):
        now = dt.datetime(2026, 12, 20, 11, 0, tzinfo=ET)
        self.assertIsNone(xp.match_scheduled_slot(now))


class CardRenderTests(unittest.TestCase):
    def test_card_is_1200x675_png(self):
        now = dt.datetime(2026, 12, 21, 8, 45, tzinfo=ET)
        copy = xp.pick_copy(now, "morning")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "card.png"
            xp.render_card(copy, now, path)
            self.assertTrue(path.exists())
            with Image.open(path) as im:
                self.assertEqual(im.size, (1200, 675))
                self.assertEqual(im.format, "PNG")

    def test_dry_run_writes_png_and_text(self):
        env_keys = ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET")
        saved = {k: os.environ.pop(k, None) for k in env_keys}
        try:
            with tempfile.TemporaryDirectory() as tmp:
                rc = xp.main([
                    "--dry-run", "--slot", "morning",
                    "--out-dir", tmp,
                    "--now", "2026-12-21T08:45:00",
                ])
                self.assertEqual(rc, 0)
                latest_png = Path(tmp) / "latest.png"
                latest_txt = Path(tmp) / "latest.txt"
                self.assertTrue(latest_png.exists())
                self.assertTrue(latest_txt.exists())
                text = latest_txt.read_text(encoding="utf-8").strip()
                self.assertTrue(text)
                self.assertLessEqual(xp.tweet_length(text), 280)
                with Image.open(latest_png) as im:
                    self.assertEqual(im.size, (1200, 675))
        finally:
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v

    def test_missing_secrets_force_dry_run(self):
        env_keys = ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET")
        saved = {k: os.environ.pop(k, None) for k in env_keys}
        try:
            with tempfile.TemporaryDirectory() as tmp:
                rc = xp.main([
                    "--slot", "evening",
                    "--out-dir", tmp,
                    "--now", "2026-12-21T18:30:00",
                ])
                self.assertEqual(rc, 0)
                self.assertTrue((Path(tmp) / "latest.png").exists())
        finally:
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v

    def test_scheduled_skip_exits_zero(self):
        rc = xp.main(["--scheduled", "--now", "2026-12-21T03:00:00", "--out-dir", tempfile.mkdtemp()])
        self.assertEqual(rc, 0)


class OauthTests(unittest.TestCase):
    def test_percent_encode_tilde(self):
        self.assertEqual(percent_encode("abc-._~"), "abc-._~")
        self.assertEqual(percent_encode("a b"), "a%20b")

    def test_header_contains_oauth_fields(self):
        header = oauth1_header(
            "POST",
            "https://api.twitter.com/2/tweets",
            "ck", "cs", "tk", "ts",
            nonce="abc123",
            timestamp="1700000000",
        )
        self.assertTrue(header.startswith("OAuth "))
        for key in ("oauth_consumer_key", "oauth_nonce", "oauth_signature",
                    "oauth_signature_method", "oauth_timestamp", "oauth_token"):
            self.assertIn(key, header)
        self.assertIn("HMAC-SHA1", header)


if __name__ == "__main__":
    unittest.main()
