#!/usr/bin/env python3
"""HTTPS tracker defaults, Sunday digest aggregation, and Vultr timer units."""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
DEPLOY = REPO / "deploy" / "vultr"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REPO / "bot"))

import click_tracker as tracker  # noqa: E402
import premarket_brief as brief  # noqa: E402
import short_amplifier as amp  # noqa: E402
import weekly_digest as digest  # noqa: E402
import welcome_funnel as funnel  # noqa: E402

HTTPS_TRACKER = "https://207-246-95-46.sslip.io"
OLD_HTTP_TRACKER = "http://207.246.95.46:8787"


def _seed_db(path: Path, rows: list[tuple[str, str, str, datetime]]) -> None:
    conn = sqlite3.connect(str(path))
    conn.execute(
        """
        CREATE TABLE clicks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            slug TEXT NOT NULL,
            src TEXT NOT NULL DEFAULT '',
            hook_id TEXT NOT NULL DEFAULT '',
            video_id TEXT NOT NULL DEFAULT ''
        )
        """
    )
    for slug, src, hook_id, stamp in rows:
        conn.execute(
            "INSERT INTO clicks (ts, slug, src, hook_id, video_id) VALUES (?, ?, ?, ?, ?)",
            (stamp.isoformat(), slug, src, hook_id, ""),
        )
    conn.commit()
    conn.close()


class TestHttpsTrackerDefault:
    def test_default_public_url_is_https_sslip(self, monkeypatch):
        monkeypatch.delenv("MERCADO930_TRACKER_URL", raising=False)
        monkeypatch.delenv("CLICK_TRACKER_PUBLIC_URL", raising=False)
        assert tracker.public_tracker_url() == HTTPS_TRACKER
        assert tracker.DEFAULT_PUBLIC_TRACKER_URL == HTTPS_TRACKER
        url = tracker.tracked_url("calc_es", src="lotaje")
        assert url.startswith(f"{HTTPS_TRACKER}/go/calc_es")
        assert OLD_HTTP_TRACKER not in url
        assert url.startswith("https://")

    def test_mercado930_tracker_url_override(self, monkeypatch):
        monkeypatch.setenv("MERCADO930_TRACKER_URL", "https://override.example/")
        monkeypatch.setenv("CLICK_TRACKER_PUBLIC_URL", "https://legacy.example")
        assert tracker.public_tracker_url() == "https://override.example"
        assert tracker.tracked_url("vg", src="premarket").startswith("https://override.example/go/vg")

    def test_legacy_public_url_alias(self, monkeypatch):
        monkeypatch.delenv("MERCADO930_TRACKER_URL", raising=False)
        monkeypatch.setenv("CLICK_TRACKER_PUBLIC_URL", "https://legacy.example")
        assert tracker.public_tracker_url() == "https://legacy.example"

    def test_link_builders_use_https_default(self, monkeypatch):
        monkeypatch.delenv("MERCADO930_TRACKER_URL", raising=False)
        monkeypatch.delenv("CLICK_TRACKER_PUBLIC_URL", raising=False)
        lotaje = funnel.lotaje_links(src="lotaje")
        premarket = brief.brief_buttons()
        amplifier = amp.amplifier_links(hook_id="spx_pairing", video_id="abc")
        urls = list(lotaje.values()) + [
            btn["url"]
            for row in premarket["inline_keyboard"]
            for btn in row
            if btn.get("url")
        ] + list(amplifier.values())
        assert urls
        for url in urls:
            assert url.startswith(f"{HTTPS_TRACKER}/go/"), url
            assert OLD_HTTP_TRACKER not in url
            assert "http://207.246.95.46" not in url

    def test_repo_defaults_drop_plain_http_tracker(self):
        scanned = []
        for folder in (REPO / "automation", REPO / "bot", REPO / "deploy" / "vultr", REPO / "docs"):
            for path in folder.rglob("*"):
                if "tests" in path.parts:
                    continue
                if path.suffix.lower() not in {".py", ".md", ".example", ".service", ".timer", ".sh", ".env"}:
                    continue
                text = path.read_text(encoding="utf-8")
                scanned.append(path)
                assert OLD_HTTP_TRACKER not in text, path
        assert scanned
        tracker_unit = (DEPLOY / "mercado930-tracker.service").read_text(encoding="utf-8")
        assert "CLICK_TRACKER_PORT=8787" in tracker_unit
        assert "127.0.0.1" in tracker_unit


class TestWeeklyDigestAggregation:
    def test_populated_db_counts_trailing_seven_days(self, tmp_path):
        now = datetime(2026, 12, 27, 15, 15, tzinfo=timezone.utc)
        db = tmp_path / "clicks.db"
        _seed_db(
            db,
            [
                ("calc_es", "telegram", "risk_math_check", now - timedelta(days=1)),
                ("calc_es", "telegram", "risk_math_check", now - timedelta(days=2)),
                ("vg", "short_amp", "spx_pairing", now - timedelta(days=3)),
                ("cm", "premarket", "open_930_trap", now - timedelta(hours=5)),
                ("tg", "welcome", "", now - timedelta(days=6)),
                ("vg", "old", "stale", now - timedelta(days=9)),
            ],
        )
        report = digest.summarize_clicks(db_path=db, days=7, now=now)
        assert report["available"] is True
        assert report["status"] == "ok"
        assert report["total"] == 5
        assert report["by_slug"]["calc_es"] == 2
        assert report["by_slug"]["vg"] == 1
        assert report["by_slug"]["cm"] == 1
        assert report["by_slug"]["tg"] == 1
        assert "old" not in report["by_src"]
        assert report["top_src"] == "telegram"
        assert report["top_src_count"] == 2

    def test_empty_db_reports_zero_without_inventing(self, tmp_path):
        db = tmp_path / "clicks.db"
        _seed_db(db, [])
        report = digest.summarize_clicks(db_path=db, days=7)
        assert report["status"] == "empty"
        assert report["total"] == 0
        assert report["by_slug"] == {}
        text = digest.format_digest(report, {"available": False})
        assert "Clics totales: 0." in text
        assert "invent" not in text.lower()
        lines = [line for line in text.splitlines() if line.strip()]
        assert 5 <= len(lines) <= 8
        assert text.endswith("Solo educativo.")

    def test_missing_db_does_not_crash_or_invent(self, tmp_path):
        missing = tmp_path / "no-such-clicks.db"
        report = digest.summarize_clicks(db_path=missing, days=7)
        assert report["status"] == "missing"
        assert report["available"] is False
        assert report["total"] == 0
        text = digest.format_digest(report, digest.load_hook_weights(tmp_path / "missing.json"))
        assert "No encontré la base de clics" in text
        assert "Clics totales:" not in text
        assert "42" not in text
        lines = [line for line in text.splitlines() if line.strip()]
        assert 5 <= len(lines) <= 8

    def test_hook_weights_are_read_only_when_present(self, tmp_path):
        missing = digest.load_hook_weights(tmp_path / "absent.json")
        assert missing["available"] is False
        assert missing["top_hook"] == ""
        path = tmp_path / "v9_history.json"
        path.write_text(json.dumps({
            "hook_weights": {"open_930_trap": 0.41, "pro_habit": 0.19},
            "hook_optimizer_updated_at": "2026-12-20T15:11:00+00:00",
        }), encoding="utf-8")
        loaded = digest.load_hook_weights(path)
        assert loaded["available"] is True
        assert loaded["top_hook"] == "open_930_trap"
        assert loaded["top_weight"] == pytest.approx(0.41)

    def test_dry_run_prints_spanish_digest(self, tmp_path, capsys, monkeypatch):
        now = datetime.now(timezone.utc)
        db = tmp_path / "clicks.db"
        _seed_db(db, [("vg", "telegram", "spx_pairing", now - timedelta(hours=2))])
        weights = tmp_path / "weights.json"
        weights.write_text(json.dumps({"hook_weights": {"spx_pairing": 0.55}}), encoding="utf-8")
        monkeypatch.delenv("TG_DIGEST_CHAT_ID", raising=False)
        monkeypatch.setenv("MERCADO930_BOT_TOKEN", "123:abc")
        code = digest.main(["--dry-run", "--db", str(db), "--weights", str(weights)])
        captured = capsys.readouterr()
        assert code == 0
        text = captured.out
        assert "Hola. Te dejo el resumen de Mercado 930." in text
        assert "Clics totales: 1." in text
        assert "vg 1" in text
        assert "telegram" in text
        assert "spx_pairing" in text
        assert "Solo educativo." in text
        assert "gremio" not in text.lower()
        assert "garantiz" not in text.lower()

    def test_live_send_skips_without_chat_id(self, tmp_path, monkeypatch, capsys):
        db = tmp_path / "clicks.db"
        _seed_db(db, [])
        monkeypatch.delenv("TG_DIGEST_CHAT_ID", raising=False)
        monkeypatch.setenv("MERCADO930_BOT_TOKEN", "123:abc")
        report = digest.run_digest(db_path=db, weights_path=tmp_path / "none.json", dry_run=False)
        assert report["telegram"] == "skipped"
        assert "TG_DIGEST_CHAT_ID" in report["skip_reason"]
        assert "canal público" in report["skip_reason"]
        code = digest.main(["--db", str(db), "--weights", str(tmp_path / "none.json")])
        captured = capsys.readouterr()
        assert code == 0
        assert "TG_DIGEST_CHAT_ID no está configurado" in captured.out


class TestWeeklyDigestSystemd:
    def test_service_and_timer_match_vps_limits(self):
        service = (DEPLOY / "mercado930-weekly-digest.service").read_text(encoding="utf-8")
        timer = (DEPLOY / "mercado930-weekly-digest.timer").read_text(encoding="utf-8")
        install = (DEPLOY / "install.sh").read_text(encoding="utf-8")
        readme = (DEPLOY / "README.md").read_text(encoding="utf-8")
        env_example = (DEPLOY / "mercado930.env.example").read_text(encoding="utf-8")
        tracker_unit = (DEPLOY / "mercado930-tracker.service").read_text(encoding="utf-8")
        assert "User=mercado930" in service
        assert "Nice=15" in service
        assert "MemoryHigh=60M" in service
        assert "MemoryMax=96M" in service
        assert "EnvironmentFile=-/etc/mercado930.env" in service
        assert "weekly_digest.py" in service
        assert "OnCalendar=Sun *-*-* 11:15:00" in timer
        assert "Persistent=true" in timer
        assert "mercado930-weekly-digest.timer" in install
        assert "TG_DIGEST_CHAT_ID" in readme
        assert "TG_DIGEST_CHAT_ID" in env_example
        assert HTTPS_TRACKER in env_example
        assert "CLICK_TRACKER_PORT=8787" in tracker_unit
        assert "127.0.0.1:8787" in readme
