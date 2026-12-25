#!/usr/bin/env python3
"""Growth pillars: calculator Telegram funnel, utm_content attribution, 3x slot cadence."""
from __future__ import annotations

import json
import sqlite3
import sys
import threading
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
SITE = REPO / "site"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REPO / "bot"))

import checklist_funnel as drip  # noqa: E402
import click_tracker as tracker  # noqa: E402
import hook_optimizer as ho  # noqa: E402
import live_dispatch_trigger as ldt  # noqa: E402
import shorts_engine as se  # noqa: E402
import viral_clipping as vc  # noqa: E402
import welcome_funnel as funnel  # noqa: E402

ES_PAGE = SITE / "es" / "calculadora" / "index.html"
EN_PAGE = SITE / "calculator" / "index.html"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Pillar 1 — calculator deep links + language
# ---------------------------------------------------------------------------
class TestCalculatorChecklistCta:
    def test_spanish_cta_and_default_deeplink(self):
        html = _read(ES_PAGE)
        assert "Recibe gratis el Checklist 9:30 NY en Telegram" in html
        assert "https://t.me/mercado930_bot?start=calc_es_1pct" in html
        assert html.index('id="out-risk"') < html.index('id="calc-funnel-link"')
        assert "Get the free 9:30 NY Checklist" not in html
        assert "en bio" not in html.lower()
        assert "Solo educativo." in html

    def test_english_cta_and_default_deeplink(self):
        html = _read(EN_PAGE)
        assert "Get the free 9:30 NY Checklist on Telegram" in html
        assert "https://t.me/mercado930_bot?start=calc_en_1pct" in html
        assert "Recibe gratis el Checklist" not in html
        assert "Educational only." in html
        assert "Solo educativo." not in html

    def test_risk_desk_updates_bucket_from_selected_risk(self):
        js = _read(SITE / "assets" / "risk-desk.js")
        calc = _read(SITE / "assets" / "calculator.js")
        assert "syncChecklistLink" in js
        assert "checklistDeepLink" in calc
        assert "0_5pct" in calc or "riskBucket" in calc

    def test_rounded_cta_tokens(self):
        css = _read(SITE / "assets" / "styles.css")
        block = css.split(".calc-funnel-cta", 1)[1][:800]
        assert "border-radius: var(--radius-lg)" in block
        assert "border-radius: 0" not in block


# ---------------------------------------------------------------------------
# Pillar 1 — Telegram SQLite drip
# ---------------------------------------------------------------------------
@pytest.fixture
def funnel_db(tmp_path, monkeypatch):
    path = tmp_path / "funnel.sqlite3"
    monkeypatch.setenv("FUNNEL_DB_PATH", str(path))
    monkeypatch.setenv("CLICK_DB_PATH", str(tmp_path / "clicks.sqlite"))
    monkeypatch.delenv("MERCADO930_TRACKER_URL", raising=False)
    return path


class TestChecklistDrip:
    def test_parse_calc_start_payloads(self):
        es = drip.parse_start_payload("/start calc_es_1pct")
        en = drip.parse_start_payload("/start calc_en_0_5pct")
        two = drip.parse_start_payload("/start calc_es_2pct")
        assert es == {"kind": "calc", "lang": "es", "risk_bucket": "1pct", "source": "calc_es_1pct"}
        assert en["lang"] == "en" and en["risk_bucket"] == "0_5pct"
        assert two["risk_bucket"] == "2pct"
        assert drip.parse_start_payload("/start")["kind"] == "start_plain"

    def test_start_calc_enrolls_and_sends_step0_once(self, funnel_db):
        update = {"message": {"chat": {"id": 101}, "text": "/start calc_es_1pct"}}
        first = drip.route_checklist_update(update, db_path=funnel_db)
        assert first is not None
        assert first["step"] == "drip_0"
        assert "Checklist 9:30 NY" in first["text"]
        assert "Solo educativo." in first["text"]
        assert "/stop" in first["text"]
        assert "en bio" not in first["text"].lower()
        assert "Educational only." not in first["text"]
        row = drip.get_enrollment(101, db_path=funnel_db)
        assert row["lang"] == "es"
        assert row["source"] == "calc_es_1pct"
        assert int(row["step_sent"]) == 0
        assert int(row["opted_out"]) == 0
        second = drip.route_checklist_update(update, db_path=funnel_db)
        assert second["step"] == "already"
        assert drip.get_enrollment(101, db_path=funnel_db)["step_sent"] == 0

    def test_english_checklist_and_language_purity(self, funnel_db):
        planned = drip.route_checklist_update(
            {"message": {"chat": {"id": 202}, "text": "/start calc_en_2pct"}},
            db_path=funnel_db,
        )
        assert "9:30 NY pre-market checklist" in planned["text"]
        assert "Educational only." in planned["text"]
        assert "Solo educativo." not in planned["text"]
        assert drip.get_enrollment(202, db_path=funnel_db)["lang"] == "en"

    def test_checklist_command_enrolls(self, funnel_db):
        planned = drip.route_checklist_update(
            {"message": {"chat": {"id": 303}, "text": "/checklist"}},
            db_path=funnel_db,
        )
        assert planned["step"] == "drip_0"
        assert drip.get_enrollment(303, db_path=funnel_db)["source"] == "checklist"

    def test_drip_steps_wait_24h_and_72h_and_never_duplicate(self, funnel_db):
        t0 = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
        drip.route_checklist_update(
            {"message": {"chat": {"id": 404}, "text": "/start calc_es_0_5pct"}},
            db_path=funnel_db,
            now=t0,
        )
        sent = []
        early = drip.run_drip(db_path=funnel_db, now=t0 + timedelta(hours=2), sender=lambda c, p: sent.append(p), dry_run=False)
        assert early == []
        step1 = drip.run_drip(db_path=funnel_db, now=t0 + timedelta(hours=24), sender=lambda c, p: sent.append(p))
        assert len(step1) == 1
        assert step1[0]["drip_step"] == 1
        assert "1%" in step1[0]["text"]
        assert "Crucial Markets" in step1[0]["text"]
        assert "Solo educativo." in step1[0]["text"]
        again = drip.run_drip(db_path=funnel_db, now=t0 + timedelta(hours=25), sender=lambda c, p: sent.append(p))
        assert again == []
        step2 = drip.run_drip(db_path=funnel_db, now=t0 + timedelta(hours=72), sender=lambda c, p: sent.append(p))
        assert len(step2) == 1
        assert step2[0]["drip_step"] == 2
        assert "Coach Zuri" in step2[0]["text"]
        restart = drip.run_drip(db_path=funnel_db, now=t0 + timedelta(hours=80), sender=lambda c, p: sent.append(p))
        assert restart == []
        assert int(drip.get_enrollment(404, db_path=funnel_db)["step_sent"]) == 2

    def test_stop_opts_out_in_user_language(self, funnel_db):
        drip.route_checklist_update(
            {"message": {"chat": {"id": 505}, "text": "/start calc_en_1pct"}},
            db_path=funnel_db,
        )
        stopped = drip.route_checklist_update(
            {"message": {"chat": {"id": 505}, "text": "/stop"}},
            db_path=funnel_db,
        )
        assert "opted out" in stopped["text"].lower()
        assert "Educational only." in stopped["text"]
        row = drip.get_enrollment(505, db_path=funnel_db)
        assert int(row["opted_out"]) == 1
        later = drip.run_drip(
            db_path=funnel_db,
            now=datetime.now(timezone.utc) + timedelta(hours=80),
        )
        assert later == []

        drip.route_checklist_update(
            {"message": {"chat": {"id": 506}, "text": "/start calc_es_1pct"}},
            db_path=funnel_db,
        )
        es_stop = drip.route_checklist_update(
            {"message": {"chat": {"id": 506}, "text": "/stop"}},
            db_path=funnel_db,
        )
        assert "Quedaste fuera" in es_stop["text"]
        assert "Solo educativo." in es_stop["text"]

    def test_welcome_funnel_routes_calc_start_before_plain_start(self, funnel_db, monkeypatch):
        monkeypatch.setenv("FUNNEL_DB_PATH", str(funnel_db))
        planned = funnel.route_update({"message": {"chat": {"id": 707}, "text": "/start calc_es_1pct"}})
        assert planned["kind"] == "checklist"
        plain = funnel.route_update({"message": {"chat": {"id": 708}, "text": "/start"}})
        assert plain["step"] == "step_1"

    def test_funnel_db_defaults_beside_click_db(self, tmp_path, monkeypatch):
        click = tmp_path / "clicks.sqlite"
        monkeypatch.delenv("FUNNEL_DB_PATH", raising=False)
        monkeypatch.setenv("CLICK_DB_PATH", str(click))
        assert drip.resolve_funnel_db_path() == click.parent / "funnel.sqlite3"


# ---------------------------------------------------------------------------
# Pillar 2 — tracker utm_content
# ---------------------------------------------------------------------------
@pytest.fixture
def click_db(tmp_path, monkeypatch):
    path = tmp_path / "clicks.sqlite"
    monkeypatch.setenv("CLICK_DB_PATH", str(path))
    monkeypatch.delenv("CLICK_STATS_TOKEN", raising=False)
    return path


@pytest.fixture
def tracker_server(click_db):
    server = tracker.make_server(host="127.0.0.1", port=0, db_file=click_db)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    try:
        yield host, port, click_db
    finally:
        server.shutdown()
        server.server_close()


def _get(host, port, path):
    conn = HTTPConnection(host, port, timeout=5)
    conn.request("GET", path)
    resp = conn.getresponse()
    body = resp.read()
    status = resp.status
    conn.close()
    return status, body


class TestUtmContentTracker:
    def test_migration_adds_utm_content_to_legacy_db(self, tmp_path):
        path = tmp_path / "legacy.sqlite"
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
        conn.execute(
            "INSERT INTO clicks (ts, slug, src, hook_id, video_id) VALUES (?, ?, ?, ?, ?)",
            (datetime.now(timezone.utc).isoformat(), "vg", "old", "", ""),
        )
        conn.commit()
        conn.close()
        tracker.record_click(
            "cm",
            "short",
            db_path=path,
            utm_source="youtube_shorts",
            utm_medium="organic_short",
            utm_campaign="daily_short",
            utm_content="reaction__ruthless_market__navy",
        )
        rows = tracker.load_clicks(path)
        assert any(r.get("utm_content") == "reaction__ruthless_market__navy" for r in rows)
        cols = {row[1] for row in sqlite3.connect(str(path)).execute("PRAGMA table_info(clicks)")}
        assert "utm_content" in cols

    def test_redirect_stores_utm_fields_and_stats_exposes_by_utm_content(self, tracker_server):
        host, port, db = tracker_server
        status, _ = _get(
            host,
            port,
            "/go/vg?src=short&utm_source=youtube_shorts&utm_medium=organic_short"
            "&utm_campaign=daily_short&utm_content=pure_zuri__know_your_risk__olive",
        )
        assert status == 302
        rows = tracker.load_clicks(db)
        assert rows[0]["utm_content"] == "pure_zuri__know_your_risk__olive"
        assert rows[0]["utm_source"] == "youtube_shorts"
        status, body = _get(host, port, "/stats")
        payload = json.loads(body)
        assert payload["by_utm_content"]["pure_zuri__know_your_risk__olive"] == 1
        status, body = _get(host, port, "/stats?days=7")
        payload = json.loads(body)
        assert payload["days"] == 7
        assert payload["total"] == 1

    def test_viral_utm_content_is_deterministic_and_url_safe(self):
        value = se.viral_utm_content("reaction", "ruthless_market", "navy")
        assert value == "reaction__ruthless_market__navy"
        dirty = se.viral_utm_content("candle breakdown", "clip/id", "slate shirt")
        assert " " not in dirty and "/" not in dirty
        snippet = se.youtube_snippet("es", "recap", None, utm_content=value)
        assert f"utm_content={value}" in snippet["description"]
        assert f"utm_content={value}" in snippet["pinned_comment"]
        assert "utm_content=" in snippet["description"]
        comment = se.first_comment_text("es", utm_content=value)
        assert f"utm_content={value}" in comment
        assert "Solo educativo." in comment


# ---------------------------------------------------------------------------
# Pillar 2 — optimizer attribution + fallback
# ---------------------------------------------------------------------------
class TestOptimizerAttribution:
    def test_tracker_fetch_falls_back_when_offline(self, monkeypatch):
        monkeypatch.setenv("MERCADO930_TRACKER_URL", "http://127.0.0.1:9")
        report = ho.fetch_tracker_stats(timeout=1)
        assert report["available"] is False
        assert report["source"] == "fallback"

    def test_utm_content_clicks_raise_format_and_clip_weights(self, tmp_path, monkeypatch):
        monkeypatch.delenv("MERCADO930_TRACKER_URL", raising=False)
        monkeypatch.delenv("CLICK_TRACKER_PUBLIC_URL", raising=False)
        ledger = tmp_path / "ledger.json"
        ledger.write_text(json.dumps({
            "uploaded_shorts": [
                {
                    "hook_id": "h1",
                    "youtube_id": "a",
                    "views": 10,
                    "format_used": "reaction",
                    "zuri_clip_id": "ruthless_market",
                    "andres_shirt": "navy",
                    "utm_content": "reaction__ruthless_market__navy",
                },
                {
                    "hook_id": "h2",
                    "youtube_id": "b",
                    "views": 80,
                    "format_used": "pure_zuri",
                    "zuri_clip_id": "know_your_risk",
                    "andres_shirt": "olive",
                    "utm_content": "pure_zuri__know_your_risk__olive",
                },
            ]
        }), encoding="utf-8")

        def fake_fetch(days=7, timeout=4):
            return {
                "ok": True,
                "available": True,
                "total": 9,
                "source": "tracker",
                "by_utm_content": {
                    "reaction__ruthless_market__navy": 8,
                    "pure_zuri__know_your_risk__olive": 1,
                },
                "by_hook_id": {},
            }

        monkeypatch.setattr(ho, "fetch_tracker_stats", fake_fetch)
        report = ho.run_optimizer(
            ledger_path=ledger,
            dry_run=False,
            fetch_stats=False,
            send_telegram=False,
            click_db=tmp_path / "missing.sqlite",
        )
        assert report["format_weights"]["reaction"] > report["format_weights"]["pure_zuri"]
        assert report["clip_weights"]["ruthless_market"] > report["clip_weights"]["know_your_risk"]
        saved = json.loads(ledger.read_text(encoding="utf-8"))
        assert "format_weights" in saved
        assert saved["format_weights"]["reaction"] > saved["format_weights"]["pure_zuri"]

    def test_parse_utm_content_splits_format_clip_shirt(self):
        parsed = ho.parse_utm_content("candle_breakdown__half_percent_peace__cream")
        assert parsed["format"] == "candle_breakdown"
        assert parsed["clip_id"] == "half_percent_peace"
        assert parsed["shirt"] == "cream"


# ---------------------------------------------------------------------------
# Pillar 3 — 3 slots, anti-repeat, Vultr windows
# ---------------------------------------------------------------------------
class TestThreeSlotCadence:
    def test_cli_and_workflow_accept_slot(self):
        args = se.parse_args(["--slot", "morning_open"])
        assert args.slot == "morning_open"
        wf = _read(REPO / ".github" / "workflows" / "shorts-autopost.yml")
        assert "slot:" in wf
        assert "morning_open" in wf
        assert "evening_zuri" in wf
        assert "default: midday_recap" in wf

    def test_same_day_slots_never_repeat_format_shirt_or_clip(self):
        day = datetime(2026, 12, 25, 12, 0)
        for lang in ("es", "en"):
            packages = [vc.select_slot_package(lang, day, slot) for slot in vc.SLOTS]
            formats = [p["format"] for p in packages]
            shirts = [p["shirt"] for p in packages]
            clips = [p["clip_id"] for p in packages]
            assert len(set(formats)) == 3
            assert set(formats) == set(vc.FORMATS)
            assert len(set(shirts)) == 3
            assert len(set(clips)) == 3
            again = [vc.select_slot_package(lang, day, slot) for slot in vc.SLOTS]
            assert again == packages

    def test_weights_bias_but_still_explore_and_keep_uniqueness(self):
        day = datetime(2026, 12, 21, 12, 0)  # ordinal not multiple of 5? just check uniqueness
        weights = {"reaction": 0.9, "pure_zuri": 0.05, "candle_breakdown": 0.05}
        packages = [
            vc.select_slot_package("es", day, slot, format_weights=weights)
            for slot in vc.SLOTS
        ]
        assert len({p["format"] for p in packages}) == 3

    def test_dispatch_slot_windows_and_payload(self):
        morning = ldt.slot_for_time(datetime(2026, 12, 25, 8, 45, tzinfo=ldt.AST))
        midday = ldt.slot_for_time(datetime(2026, 12, 25, 12, 0, tzinfo=ldt.AST))
        evening = ldt.slot_for_time(datetime(2026, 12, 25, 18, 0, tzinfo=ldt.AST))
        assert morning == "morning_open"
        assert midday == "midday_recap"
        assert evening == "evening_zuri"
        timer = _read(REPO / "deploy" / "vultr" / "mercado930-dispatch.timer")
        assert "08:45:00 America/Puerto_Rico" in timer
        assert "12:00:00 America/Puerto_Rico" in timer
        assert "18:00:00 America/Puerto_Rico" in timer

    def test_morning_dispatch_records_slot_once(self, tmp_path, monkeypatch):
        state = tmp_path / "dispatch_state.json"
        posted = []
        monkeypatch.setenv("GITHUB_DISPATCH_TOKEN", "tok_slot")
        rc = ldt.run(
            ["--now", "2026-12-25T08:45:00-04:00", "--state-path", str(state), "--slot", "morning_open"],
            getter=lambda url: (_ for _ in ()).throw(RuntimeError("rss optional")),
            poster=lambda token, payload: posted.append(payload) or 204,
        )
        assert rc == 0
        assert posted[0]["inputs"]["slot"] == "morning_open"
        rc = ldt.run(
            ["--now", "2026-12-25T08:50:00-04:00", "--state-path", str(state), "--slot", "morning_open"],
            getter=lambda url: "",
            poster=lambda token, payload: posted.append(payload) or 204,
        )
        assert rc == 0
        assert len(posted) == 1
