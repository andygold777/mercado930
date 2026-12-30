#!/usr/bin/env python3
"""Phase 3 conversion: click tracker, /lotaje, premarket brief, recap SEO, amplifier."""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
SITE = REPO / "site"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REPO / "bot"))

import click_stats as cs  # noqa: E402
import click_tracker as tracker  # noqa: E402
import daily_recap_seo as recap  # noqa: E402
import hook_optimizer as ho  # noqa: E402
import premarket_brief as brief  # noqa: E402
import short_amplifier as amp  # noqa: E402
import welcome_funnel as funnel  # noqa: E402

AST = ZoneInfo("America/Puerto_Rico")
RPG = re.compile(r"\b(gremio|guild|quest|raid)\b", re.I)
WHOP = "https://whop.com/biz_96CtR6dCCIlqad?a=andreshiguera"
CRUCIAL = "https://dashboard.crucialmarkets.com/r/401491"
CALC_ES = "https://andygold777.github.io/mercado930/es/calculadora/"
CALC_EN = "https://andygold777.github.io/mercado930/calculator/"
TG = "https://t.me/mercado930"


def _visible(markup: str) -> str:
    stripped = re.sub(r"<script\b[^>]*>.*?</script>", " ", markup, flags=re.I | re.S)
    stripped = re.sub(r"<style\b[^>]*>.*?</style>", " ", stripped, flags=re.I | re.S)
    stripped = re.sub(r"<[^>]+>", " ", stripped)
    return re.sub(r"\s+", " ", stripped)


@pytest.fixture
def click_db(tmp_path, monkeypatch):
    path = tmp_path / "clicks.sqlite"
    monkeypatch.setenv("CLICK_DB_PATH", str(path))
    monkeypatch.delenv("CLICK_TRACKER_PUBLIC_URL", raising=False)
    monkeypatch.delenv("MERCADO930_TRACKER_URL", raising=False)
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


def _get(host, port, path, headers=None, allow_redirects=False):
    conn = HTTPConnection(host, port, timeout=5)
    conn.request("GET", path, headers=headers or {})
    resp = conn.getresponse()
    body = resp.read()
    location = resp.getheader("Location")
    status = resp.status
    conn.close()
    return status, body, location


# ---------------------------------------------------------------------------
# 1. Click tracker
# ---------------------------------------------------------------------------
class TestClickTracker:
    def test_whitelist_destinations(self):
        assert tracker.resolve_destination("vg") == WHOP
        assert tracker.resolve_destination("cm") == CRUCIAL
        assert tracker.resolve_destination("calc_es") == CALC_ES
        assert tracker.resolve_destination("calc_en") == CALC_EN
        assert tracker.resolve_destination("tg") == TG
        assert tracker.resolve_destination("https://evil.example") is None
        assert tracker.resolve_destination("vg/../cm") is None

    def test_health_and_whitelisted_redirect(self, tracker_server):
        host, port, db = tracker_server
        status, body, _ = _get(host, port, "/health")
        assert status == 200
        assert json.loads(body)["ok"] is True
        status, _, location = _get(host, port, "/go/vg?src=telegram&hook=spx_pairing&vid=tD_6vPI1fDo")
        assert status == 302
        assert location == WHOP
        rows = tracker.load_clicks(db)
        assert len(rows) == 1
        assert rows[0]["slug"] == "vg"
        assert rows[0]["src"] == "telegram"
        assert rows[0]["hook_id"] == "spx_pairing"
        assert rows[0]["video_id"] == "tD_6vPI1fDo"

    def test_open_redirect_rejected(self, tracker_server):
        host, port, db = tracker_server
        for path in (
            "/go/https://evil.example",
            "/go/vg/../../etc/passwd",
            "/go/?url=https://evil.example",
            "/redirect?url=https://evil.example",
            "/go/not-a-slug",
        ):
            status, body, location = _get(host, port, path)
            assert status == 404, path
            assert location is None
            payload = json.loads(body)
            assert payload["ok"] is False
        # Query url= must never override the whitelist.
        status, _, location = _get(host, port, "/go/cm?url=https://evil.example&src=x")
        assert status == 302
        assert location == CRUCIAL
        assert all(row["slug"] in tracker.ALLOWED_SLUGS for row in tracker.load_clicks(db))

    def test_stats_and_optional_token(self, tracker_server, monkeypatch):
        host, port, db = tracker_server
        tracker.record_click("calc_es", "web", hook_id="risk_math_check", db_path=db)
        tracker.record_click("tg", "web", db_path=db)
        status, body, _ = _get(host, port, "/stats")
        assert status == 200
        payload = json.loads(body)
        assert payload["total"] == 2
        assert payload["by_slug"]["calc_es"] == 1
        monkeypatch.setenv("CLICK_STATS_TOKEN", "secret-token")
        status, body, _ = _get(host, port, "/stats")
        assert status == 401
        status, body, _ = _get(host, port, "/stats?token=secret-token")
        assert status == 200
        status, body, _ = _get(host, port, "/stats", headers={"Authorization": "Bearer secret-token"})
        assert status == 200

    def test_record_click_helper_without_http(self, click_db):
        row = tracker.record_click("vg", "inline", hook_id="open_930_trap", video_id="abc", db_path=click_db)
        assert row["destination"] == WHOP
        with pytest.raises(ValueError):
            tracker.record_click("evil", "x", db_path=click_db)

    def test_click_stats_groups_last_n_days(self, click_db):
        tracker.record_click("vg", "short_amp", hook_id="spx_pairing", db_path=click_db)
        tracker.record_click("vg", "short_amp", hook_id="spx_pairing", db_path=click_db)
        tracker.record_click("calc_es", "lotaje", hook_id="risk_math_check", db_path=click_db)
        summary = cs.summarize_clicks(db_path=click_db, days=7)
        assert summary["available"] is True
        assert summary["total"] == 3
        assert summary["by_slug"]["vg"] == 2
        assert summary["by_src"]["short_amp"] == 2
        assert summary["by_hook_id"]["spx_pairing"] == 2
        assert summary["top_hook_id"] == "spx_pairing"

    def test_old_clicks_outside_window_are_ignored(self, click_db):
        tracker.record_click("tg", "old", hook_id="old_hook", db_path=click_db)
        conn = tracker._connect(click_db)
        old = (datetime.now(timezone.utc) - timedelta(days=20)).isoformat()
        conn.execute("UPDATE clicks SET ts = ?", (old,))
        conn.commit()
        conn.close()
        tracker.record_click("vg", "new", hook_id="fresh", db_path=click_db)
        summary = cs.summarize_clicks(db_path=click_db, days=7)
        assert summary["total"] == 1
        assert summary["top_hook_id"] == "fresh"


class TestHookOptimizerClickBlend:
    def test_views_only_when_no_click_db(self, tmp_path, monkeypatch):
        monkeypatch.delenv("CLICK_DB_PATH", raising=False)
        ledger_path = tmp_path / "v9_history.json"
        ledger_path.write_text(json.dumps({
            "uploaded_shorts": [
                {"hook_id": "open_930_trap", "youtube_id": "x", "views": 50, "likes": 5, "comments": 1},
                {"hook_id": "pro_habit", "youtube_id": "y", "views": 10, "likes": 0, "comments": 0},
            ]
        }), encoding="utf-8")
        report = ho.run_optimizer(
            ledger_path=ledger_path,
            dry_run=True,
            fetch_stats=False,
            send_telegram=False,
            click_db=tmp_path / "missing.sqlite",
        )
        assert report["hook_weights"]["open_930_trap"] > report["hook_weights"]["pro_habit"]
        assert report["summary"].count("\n") == 4
        assert "Clics rastreados" not in report["summary"]

    def test_click_blend_can_outrank_views(self, click_db):
        records = [
            {"hook_id": "views_hook", "views": 400, "likes": 2, "comments": 0},
            {"hook_id": "click_hook", "views": 20, "likes": 0, "comments": 0},
        ]
        views_only = ho.compute_hook_weights(records)
        assert views_only["views_hook"] > views_only["click_hook"]
        blended = ho.compute_hook_weights(records, click_counts={"click_hook": 12, "views_hook": 1})
        assert blended["click_hook"] > blended["views_hook"]
        assert abs(sum(blended.values()) - 1.0) < 1e-6

    def test_sunday_digest_includes_clicks(self, tmp_path, click_db):
        tracker.record_click("calc_es", "short_amp", hook_id="click_hook", db_path=click_db)
        tracker.record_click("vg", "short_amp", hook_id="click_hook", db_path=click_db)
        ledger_path = tmp_path / "ledger.json"
        ledger_path.write_text(json.dumps({
            "uploaded_shorts": [
                {"hook_id": "views_hook", "views": 90, "likes": 1, "comments": 0},
                {"hook_id": "click_hook", "views": 10, "likes": 0, "comments": 0},
            ]
        }), encoding="utf-8")
        report = ho.run_optimizer(
            ledger_path=ledger_path,
            dry_run=True,
            fetch_stats=False,
            send_telegram=False,
            click_db=click_db,
        )
        assert "Hook con más clics: click_hook" in report["summary"]
        assert "Clics rastreados: 2" in report["summary"]
        assert report["summary"].endswith("Solo educativo.")
        assert "en bio" not in report["summary"].lower()
        assert RPG.search(report["summary"]) is None


# ---------------------------------------------------------------------------
# 2. /lotaje + premarket
# ---------------------------------------------------------------------------
class TestLotaje:
    def test_math_matches_web_calculator_defaults(self):
        # SPX500 default $1/pt: $5,000 1% ($50), 20 pts -> 2.50 lots
        result = funnel.calculate_lotaje(5000, 20, "SPX", 1)
        assert result["ok"] is True
        assert result["risk_amount"] == 50
        assert result["max_risk_per_point"] == 2.5
        assert result["lots"] == 2.5
        assert result["loss_at_stop"] == 50
        nas = funnel.calculate_lotaje(10000, 25, "NAS100", 1)
        assert nas["risk_amount"] == 100
        assert nas["lots"] == 4
        us30 = funnel.calculate_lotaje(10000, 50, "US30", 1)
        assert us30["lots"] == 2

    def test_parse_direct_args(self):
        parsed = funnel.parse_lotaje_args("/lotaje 5000 20 SPX")
        assert parsed["mode"] == "direct"
        assert parsed["lots"] == 2.5
        parsed = funnel.parse_lotaje_args("/lotaje 10000 25 NAS100 1")
        assert parsed["instrument"] == "NAS100"
        assert parsed["risk_pct"] == 1
        assert parsed["lots"] == 4
        bare = funnel.parse_lotaje_args("/lotaje")
        assert bare["mode"] == "interactive"
        bad = funnel.parse_lotaje_args("/lotaje 5000")
        assert bad["mode"] == "error"

    def test_direct_command_routes_with_disclaimer_and_buttons(self):
        planned = funnel.route_update({
            "message": {"chat": {"id": 9}, "text": "/lotaje 5000 20 SPX"},
        })
        assert planned["kind"] == "lotaje"
        assert "2.50" in planned["text"]
        assert "Solo educativo." in planned["text"]
        assert "en bio" not in planned["text"].lower()
        urls = [btn.get("url") for row in planned["reply_markup"]["inline_keyboard"] for btn in row if btn.get("url")]
        assert any("/go/calc_es" in url for url in urls)
        assert any("/go/vg" in url for url in urls)
        assert any("/go/cm" in url for url in urls)
        assert all(url.startswith("https://207-246-95-46.sslip.io/") for url in urls)

    def test_interactive_flow_callbacks(self):
        start = funnel.route_update({"message": {"chat": {"id": 3}, "text": "/lotaje"}})
        assert "capital" in start["text"].lower()
        step_b = funnel.route_update({
            "callback_query": {"id": "c1", "data": "lot:b:5000", "message": {"chat": {"id": 3}}},
        })
        labels = [btn["text"] for row in step_b["reply_markup"]["inline_keyboard"] for btn in row]
        assert labels == ["SPX", "NAS100", "US30"]
        step_i = funnel.route_update({
            "callback_query": {"id": "c2", "data": "lot:i:5000:SPX", "message": {"chat": {"id": 3}}},
        })
        assert "stop" in step_i["text"].lower()
        done = funnel.route_update({
            "callback_query": {"id": "c3", "data": "lot:s:5000:SPX:20", "message": {"chat": {"id": 3}}},
        })
        assert "2.50" in done["text"]
        assert "Solo educativo." in done["text"]

    def test_start_still_routes_after_lotaje_extension(self):
        planned = funnel.route_update({"message": {"chat": {"id": 42}, "text": "/start"}})
        assert planned["step"] == "step_1"

    def test_callback_click_records_sqlite(self, click_db):
        planned = funnel.route_update({
            "callback_query": {
                "id": "clk1",
                "data": "clk:vg",
                "message": {"chat": {"id": 5, "type": "private"}},
                "from": {"id": 5},
            }
        })
        assert planned is not None
        rows = tracker.load_clicks(click_db)
        assert rows[-1]["slug"] == "vg"
        assert rows[-1]["src"] == "telegram_callback"


class TestPremarketBrief:
    SAMPLE = [
        {
            "title": "FOMC Statement",
            "country": "USD",
            "impact": "High",
            "date": "2026-12-24T14:00:00-04:00",
        },
        {
            "title": "Unemployment Claims",
            "country": "USD",
            "impact": "Medium",
            "date": "2026-12-24T08:30:00-05:00",
        },
        {
            "title": "CPI m/m",
            "country": "EUR",
            "impact": "High",
            "date": "2026-12-24T05:00:00-04:00",
        },
        {
            "title": "GDP q/q",
            "country": "USD",
            "impact": "High",
            "date": "2026-12-23T08:30:00-05:00",
        },
    ]

    def test_filters_today_high_impact_usd_only(self):
        now = datetime(2026, 12, 24, 9, 15, tzinfo=AST)
        events = brief.usd_high_impact_today(self.SAMPLE, now=now)
        assert [item["title"] for item in events] == ["FOMC Statement"]

    def test_live_brief_lists_real_titles_and_checklist(self):
        now = datetime(2026, 12, 24, 9, 15, tzinfo=AST)
        payload = brief.build_brief(self.SAMPLE, "live", now=now)
        text = payload["text"]
        assert "FOMC Statement" in text
        assert "Unemployment Claims" not in text
        assert "CPI m/m" not in text
        assert "regla" in text.lower() or "1%" in text
        assert "SPX" in text and "NAS100" in text and "US30" in text
        assert "No persigas velas" in text
        assert "Solo educativo." in text
        assert "en bio" not in text.lower()
        assert RPG.search(text) is None
        buttons = [btn["text"] for row in payload["reply_markup"]["inline_keyboard"] for btn in row]
        assert buttons == ["Calcular 1%", "Usar /lotaje", "Vector Games", "Crucial Markets"]

    def test_offline_fallback_never_fabricates_events(self):
        now = datetime(2026, 12, 24, 9, 15, tzinfo=AST)

        def boom(url, timeout=6):
            raise TimeoutError("offline")

        events, status = brief.fetch_calendar(opener=boom)
        assert events is None
        assert status == "unavailable"
        payload = brief.build_brief(events, status, now=now)
        text = payload["text"]
        assert "no respondió" in text.lower() or "no está" in text.lower() or "feed público" in text.lower()
        assert "FOMC" not in text
        assert "invent" in text.lower()
        assert "9:30" in text
        report = brief.run_brief(dry_run=True, now=now, opener=boom, force=True)
        assert report["calendar_status"] == "unavailable"
        assert report["events"] == []

    def test_no_high_impact_today_says_so(self):
        now = datetime(2026, 12, 24, 9, 15, tzinfo=AST)
        payload = brief.build_brief([], "live", now=now)
        assert "no hay eventos usd de alto impacto" in payload["text"].lower()
        assert "Solo educativo." in payload["text"]


# ---------------------------------------------------------------------------
# 3. Daily recap SEO
# ---------------------------------------------------------------------------
class TestDailyRecapSeo:
    def test_render_html_has_embed_schema_and_disclaimer(self):
        markup = recap.render_recap_html(recap.DEC22_META)
        assert 'lang="es"' in markup
        assert "https://www.youtube.com/embed/tD_6vPI1fDo" in markup
        assert '"@type": "VideoObject"' in markup
        assert '"@type": "Article"' in markup
        assert "Solo educativo." in markup
        assert "/es/calculadora/" in markup or "calculadora/" in markup
        assert "https://207-246-95-46.sslip.io/go/vg?" in markup
        assert "https://207-246-95-46.sslip.io/go/cm?" in markup
        assert TG in markup
        assert "en bio" not in markup.lower()
        assert "Educational only" not in markup
        text = _visible(markup)
        assert RPG.search(text) is None
        assert "Cómo Filtrar Mejor Tus Entradas en SPX" in markup

    def test_write_recap_and_sitemap_idempotent(self, tmp_path):
        site = tmp_path / "site"
        recap_root = site / "es" / "recap"
        sitemap = site / "sitemap.xml"
        sitemap.parent.mkdir(parents=True)
        sitemap.write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"\n'
            '        xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
            "  <url><loc>https://andygold777.github.io/mercado930/</loc></url>\n"
            "</urlset>\n",
            encoding="utf-8",
        )
        recap.write_recap(recap.DEC22_META, recap_root=recap_root, sitemap_path=sitemap)
        recap.write_recap(recap.DEC22_META, recap_root=recap_root, sitemap_path=sitemap)
        xml = sitemap.read_text(encoding="utf-8")
        assert xml.count("<loc>https://andygold777.github.io/mercado930/es/recap/</loc>") == 1
        assert xml.count("<loc>https://andygold777.github.io/mercado930/es/recap/2026-12-22/</loc>") == 1
        page = (recap_root / "2026-12-22" / "index.html").read_text(encoding="utf-8")
        archive = (recap_root / "index.html").read_text(encoding="utf-8")
        assert "tD_6vPI1fDo" in page
        assert "2026-12-22" in archive
        assert "styles.css" in archive

    def test_committed_live_pages_exist(self):
        archive = SITE / "es" / "recap" / "index.html"
        page = SITE / "es" / "recap" / "2026-12-22" / "index.html"
        assert archive.exists()
        assert page.exists()
        markup = page.read_text(encoding="utf-8")
        assert "tD_6vPI1fDo" in markup
        assert "Solo educativo." in markup
        xml = (SITE / "sitemap.xml").read_text(encoding="utf-8")
        assert "https://andygold777.github.io/mercado930/es/recap/" in xml
        assert "https://andygold777.github.io/mercado930/es/recap/2026-12-22/" in xml
        assert "https://andygold777.github.io/mercado930/es/recap/2026-12-24/" in xml
        page24 = SITE / "es" / "recap" / "2026-12-24" / "index.html"
        assert page24.exists()
        markup24 = page24.read_text(encoding="utf-8")
        assert "4s85TRxwajs" in markup24
        assert '"@type": "VideoObject"' in markup24
        css = (SITE / "assets" / "styles.css").read_text(encoding="utf-8")
        assert ".recap-embed" in css
        assert "border-radius: var(--radius-lg)" in css.split(".recap-embed", 1)[1][:400]


# ---------------------------------------------------------------------------
# 4. Short amplifier
# ---------------------------------------------------------------------------
class TestShortAmplifier:
    def test_telegram_payload_spanish_buttons(self, monkeypatch):
        monkeypatch.delenv("CLICK_TRACKER_PUBLIC_URL", raising=False)
        monkeypatch.delenv("MERCADO930_TRACKER_URL", raising=False)
        payload = amp.telegram_payload("Cómo Filtrar Mejor Tus Entradas en SPX", "tD_6vPI1fDo", hook_id="spx_pairing")
        assert payload["chat_id"] == "@mercado930"
        assert "Solo educativo." in payload["text"]
        assert "Educational only" not in payload["text"]
        assert "en bio" not in payload["text"].lower()
        assert "tD_6vPI1fDo" in payload["text"]
        assert RPG.search(payload["text"]) is None
        labels = [btn["text"] for row in payload["reply_markup"]["inline_keyboard"] for btn in row]
        assert labels == ["Calculadora 1%", "Vector Games", "Crucial Markets"]
        urls = [btn["url"] for row in payload["reply_markup"]["inline_keyboard"] for btn in row]
        assert all(url.startswith("https://207-246-95-46.sslip.io/go/") for url in urls)

    def test_tracked_links_when_public_url_set(self, monkeypatch):
        monkeypatch.setenv("CLICK_TRACKER_PUBLIC_URL", "https://clicks.example")
        payload = amp.telegram_payload("RECAP", "tD_6vPI1fDo", hook_id="spx_pairing")
        urls = [btn["url"] for row in payload["reply_markup"]["inline_keyboard"] for btn in row]
        assert any(url.startswith("https://clicks.example/go/calc_es") for url in urls)
        assert any("/go/vg?" in url for url in urls)

    def test_tracked_links_honor_mercado930_tracker_url(self, monkeypatch):
        monkeypatch.setenv("MERCADO930_TRACKER_URL", "https://tracker.example")
        monkeypatch.setenv("CLICK_TRACKER_PUBLIC_URL", "https://legacy.example")
        payload = amp.telegram_payload("RECAP", "tD_6vPI1fDo", hook_id="spx_pairing")
        urls = [btn["url"] for row in payload["reply_markup"]["inline_keyboard"] for btn in row]
        assert any(url.startswith("https://tracker.example/go/calc_es") for url in urls)
        assert all("legacy.example" not in url for url in urls)

    def test_x_draft_length_and_compliance(self, tmp_path):
        text = amp.build_x_post("Cómo Filtrar Mejor Tus Entradas en SPX", "tD_6vPI1fDo")
        assert len(text) <= 275
        assert "Solo educativo." in text
        assert "https://www.youtube.com/watch?v=tD_6vPI1fDo" in text
        assert "calculadora" in text
        assert "en bio" not in text.lower()
        assert "$100" not in text
        report = amp.amplify_short(
            video_id="tD_6vPI1fDo",
            title="Cómo Filtrar Mejor Tus Entradas en SPX",
            hook_id="spx_pairing",
            out_dir=tmp_path,
            dry_run=True,
        )
        assert report["auto_post_x"] is False
        assert report["status"] == "dry_run"
        saved = (tmp_path / "x_post_es.txt").read_text(encoding="utf-8").strip()
        assert saved == text
        assert report["x_chars"] <= 275

    def test_never_posts_to_x_api(self):
        src = (ROOT / "short_amplifier.py").read_text(encoding="utf-8")
        assert "api.twitter.com" not in src
        assert "api.x.com" not in src
        assert "auto_post_x" in src


# ---------------------------------------------------------------------------
# 5. Pipeline wiring + Vultr bundle
# ---------------------------------------------------------------------------
class TestPhase3Wiring:
    def test_shorts_engine_calls_recap_and_amplifier_after_upload(self):
        src = (ROOT / "shorts_engine.py").read_text(encoding="utf-8")
        upload_at = src.index('log(f"YouTube Short uploaded:')
        recap_at = src.index("maybe_publish_from_short")
        amp_at = src.index("amplify_short")
        assert recap_at > upload_at
        assert amp_at > upload_at
        assert "daily recap SEO skipped" in src
        assert "short amplifier skipped" in src
        workflow = (REPO / ".github" / "workflows" / "shorts-autopost.yml").read_text(encoding="utf-8")
        assert "contents: write" in workflow
        assert "git commit -m \"Publish daily RECAP 9:30 NY SEO page\"" in workflow
        assert "git pull --rebase --autostash origin main" in workflow
        assert workflow.index("git commit -m \"Publish daily RECAP 9:30 NY SEO page\"") < workflow.index(
            "git pull --rebase --autostash origin main"
        )
        assert "git push origin HEAD:main" in workflow
        assert "maybe_publish_from_short" in workflow

    def test_vultr_units_and_install_script(self):
        deploy = REPO / "deploy" / "vultr"
        bot = (deploy / "mercado930-bot.service").read_text(encoding="utf-8")
        tracker_unit = (deploy / "mercado930-tracker.service").read_text(encoding="utf-8")
        pre_timer = (deploy / "mercado930-premarket.timer").read_text(encoding="utf-8")
        shorts_timer = (deploy / "mercado930-shorts.timer").read_text(encoding="utf-8")
        install = (deploy / "install.sh").read_text(encoding="utf-8")
        readme = (deploy / "README.md").read_text(encoding="utf-8")
        assert "welcome_funnel.py" in bot
        assert "Restart=always" in bot
        assert "click_tracker.py" in tracker_unit
        assert "09:15:00 America/Puerto_Rico" in pre_timer
        assert "Mon..Fri" in pre_timer
        assert "09:35" in shorts_timer
        assert "14:35" in shorts_timer or "14:05,15,25,35" in shorts_timer
        assert "America/Puerto_Rico" in shorts_timer
        assert "/etc/mercado930.env" in install
        assert "daemon-reload" in install
        assert "Preserved existing" in install
        digest_timer = (deploy / "mercado930-weekly-digest.timer").read_text(encoding="utf-8")
        digest_unit = (deploy / "mercado930-weekly-digest.service").read_text(encoding="utf-8")
        assert "CLICK_TRACKER_PUBLIC_URL" in readme
        assert "MERCADO930_TRACKER_URL" in readme
        assert "https://207-246-95-46.sslip.io" in readme
        assert "weekly_digest.py" in digest_unit
        assert "OnCalendar=Sun *-*-* 11:15:00" in digest_timer
        assert "Persistent=true" in digest_timer
        assert "mercado930-weekly-digest.timer" in install
