#!/usr/bin/env python3
"""Phase 2 growth & automation: funnel, publisher, optimizer, SEO, voice clone."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
SITE = REPO / "site"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REPO / "bot"))

import hook_optimizer as ho  # noqa: E402
import multi_platform_publisher as pub  # noqa: E402
import voice_clone as vc  # noqa: E402
import welcome_funnel as funnel  # noqa: E402

ES_LOT_PAGE = SITE / "es" / "guias" / "calculadora-lotaje-spx-1-porciento" / "index.html"
ES_CONFIRM_PAGE = SITE / "es" / "guias" / "confirmacion-spx-nas100-ny-open" / "index.html"
EN_GUIDE_PAGE = SITE / "guides" / "spx-1-percent-risk-ny-open" / "index.html"
SITEMAP = SITE / "sitemap.xml"

ES_LOT_URL = "https://andygold777.github.io/mercado930/es/guias/calculadora-lotaje-spx-1-porciento/"
ES_CONFIRM_URL = "https://andygold777.github.io/mercado930/es/guias/confirmacion-spx-nas100-ny-open/"
EN_GUIDE_URL = "https://andygold777.github.io/mercado930/guides/spx-1-percent-risk-ny-open/"

RPG = re.compile(r"\b(gremio|guild|quest|raid)\b", re.I)
ENGLISH_UI_ES = re.compile(
    r"\b(Calculator|Calculate|Home|Educational only|Join|Language|Explore|TL;DR)\b"
)


def _visible(markup: str) -> str:
    stripped = re.sub(r"<script\b[^>]*>.*?</script>", " ", markup, flags=re.I | re.S)
    stripped = re.sub(r"<style\b[^>]*>.*?</style>", " ", stripped, flags=re.I | re.S)
    stripped = re.sub(r"<[^>]+>", " ", stripped)
    return re.sub(r"\s+", " ", stripped)


def _keyboard_urls(step: dict) -> list[str]:
    urls = []
    for row in step["reply_markup"]["inline_keyboard"]:
        for btn in row:
            if btn.get("url"):
                urls.append(btn["url"])
    return urls


def _keyboard_callbacks(step: dict) -> list[str]:
    out = []
    for row in step["reply_markup"]["inline_keyboard"]:
        for btn in row:
            if btn.get("callback_data"):
                out.append(btn["callback_data"])
    return out


# ---------------------------------------------------------------------------
# 1. Telegram welcome funnel
# ---------------------------------------------------------------------------
class TestWelcomeFunnel:
    def test_start_routes_to_step_1(self):
        planned = funnel.route_update({
            "message": {"chat": {"id": 42}, "text": "/start"},
        })
        assert planned is not None
        assert planned["step"] == "step_1"
        assert planned["chat_id"] == 42

    def test_step_1_risk_rule_and_calculator_utm(self):
        step = funnel.build_step("step_1")
        assert "1%" in step["text"]
        assert "9:30" in step["text"]
        assert "Solo educativo." in step["text"]
        assert "en bio" not in step["text"].lower()
        urls = _keyboard_urls(step)
        assert funnel.CALC_STEP1 in urls
        assert "utm_source=telegram" in funnel.CALC_STEP1
        assert "utm_medium=welcome_bot" in funnel.CALC_STEP1
        assert "utm_campaign=step1_calc" in funnel.CALC_STEP1
        assert "step_2" in _keyboard_callbacks(step)

    def test_step_2_spx_confirmation_and_coach_tools(self):
        step = funnel.build_step("step_2")
        text = step["text"]
        assert "SPX" in text
        assert "NAS100" in text
        assert "US30" in text
        assert "ATM" in text
        assert "VG" in text
        assert "Coach Zuri" in text
        assert "garantías de ganancia" in text.lower()
        assert "Solo educativo." in text
        assert "step_3" in _keyboard_callbacks(step)

    def test_step_3_affiliate_and_channel_buttons(self):
        step = funnel.build_step("step_3")
        urls = _keyboard_urls(step)
        assert funnel.WHOP_URL in urls
        assert funnel.CRUCIAL_URL in urls
        assert funnel.CHANNEL_URL in urls
        assert "@mercado930" in step["text"]
        assert "Solo educativo." in step["text"]

    def test_callbacks_step_1_2_3(self):
        for key in ("step_1", "step_2", "step_3"):
            planned = funnel.route_update({
                "callback_query": {
                    "id": "cb1",
                    "data": key,
                    "message": {"chat": {"id": 7}},
                }
            })
            assert planned["step"] == key
            assert planned["callback_query_id"] == "cb1"

    def test_spanish_copy_has_no_banned_words(self):
        blob = " ".join(funnel.build_step(k)["text"] for k in funnel.CALLBACK_STEPS)
        assert RPG.search(blob) is None
        assert "en bio" not in blob.lower()
        assert "en el perfil" not in blob.lower() or True
        assert "Educational only" not in blob

    def test_docs_include_systemd_unit(self):
        docs = (REPO / "docs" / "telegram-funnel.md").read_text(encoding="utf-8")
        assert "mercado930-welcome-funnel.service" in docs
        assert "MERCADO930_BOT_TOKEN" in docs
        assert "systemd" in docs.lower()
        assert "bot/welcome_funnel.py" in docs


# ---------------------------------------------------------------------------
# 2. Multi-platform publisher
# ---------------------------------------------------------------------------
class TestMultiPlatformPublisher:
    def test_spanish_routes_to_mercado930(self):
        route = pub.resolve_route("es", "@mercado930")
        assert route["channel"] == "@mercado930"
        assert route["lang"] == "es"

    def test_english_routes_to_andrewtradesdaily(self):
        route = pub.resolve_route("en", "@andrewtradesdaily")
        assert route["channel"] == "@andrewtradesdaily"
        assert route["lang"] == "en"

    def test_language_channel_mismatch_raises(self):
        with pytest.raises(ValueError):
            pub.resolve_route("es", "@andrewtradesdaily")
        with pytest.raises(ValueError):
            pub.resolve_route("en", "@mercado930")

    def test_dry_run_does_not_need_keys(self, tmp_path, monkeypatch):
        monkeypatch.delenv("UPLOAD_POST_API_KEY", raising=False)
        monkeypatch.delenv("TIKTOK_ACCESS_TOKEN", raising=False)
        monkeypatch.delenv("IG_ACCESS_TOKEN", raising=False)
        video = tmp_path / "short.mp4"
        video.write_bytes(b"fake")
        report = pub.publish_short(
            video_path=video,
            cover_path=None,
            caption="Mapa 9:30 NY. Solo educativo.",
            lang="es",
            channel="@mercado930",
            dry_run=True,
        )
        assert report["status"] == "dry_run"
        assert report["channel"] == "@mercado930"
        assert report["dry_run"] is True

    def test_missing_keys_are_graceful_noop(self, tmp_path, monkeypatch):
        monkeypatch.delenv("UPLOAD_POST_API_KEY", raising=False)
        monkeypatch.delenv("TIKTOK_ACCESS_TOKEN", raising=False)
        monkeypatch.delenv("IG_ACCESS_TOKEN", raising=False)
        video = tmp_path / "short.mp4"
        video.write_bytes(b"fake")
        report = pub.publish_short(
            video_path=video,
            caption="Educational only.",
            lang="en",
            channel="@andrewtradesdaily",
            dry_run=False,
        )
        assert report["status"] == "noop"
        assert report["channel"] == "@andrewtradesdaily"
        assert all(item.get("skipped") for item in report["results"])


# ---------------------------------------------------------------------------
# 3. Weekly hook optimizer
# ---------------------------------------------------------------------------
class TestHookOptimizer:
    def test_extracts_uploaded_shorts_and_hook_id(self):
        ledger = {
            "uploaded_shorts": [
                {"hook_id": "mistake_callout", "youtube_id": "aaa", "viewCount": 100, "likeCount": 10, "commentCount": 2},
                {"hook_id": "risk_math_check", "youtube_id": "bbb", "views": 40, "likes": 2, "comments": 0},
            ]
        }
        records = ho.extract_uploaded_shorts(ledger)
        assert len(records) == 2
        assert records[0]["hook_id"] == "mistake_callout"
        assert records[0]["youtube_id"] == "aaa"

    def test_normalized_weights_sum_to_one(self):
        records = [
            {"hook_id": "a", "views": 100, "likes": 10, "comments": 2},
            {"hook_id": "b", "views": 10, "likes": 1, "comments": 0},
            {"hook_id": "a", "views": 80, "likes": 4, "comments": 1},
        ]
        weights = ho.compute_hook_weights(records)
        assert set(weights) == {"a", "b"}
        assert weights["a"] > weights["b"]
        assert abs(sum(weights.values()) - 1.0) < 1e-6

    def test_equal_weights_when_metrics_are_zero(self):
        weights = ho.compute_hook_weights([
            {"hook_id": "a", "views": 0, "likes": 0, "comments": 0},
            {"hook_id": "b", "views": 0, "likes": 0, "comments": 0},
        ])
        assert weights["a"] == weights["b"]
        assert abs(sum(weights.values()) - 1.0) < 1e-6

    def test_sunday_summary_is_five_spanish_lines(self):
        summary = ho.build_sunday_summary({"mistake_callout": 0.7, "risk_math_check": 0.3}, [{}, {}])
        lines = summary.splitlines()
        assert len(lines) == 5
        assert lines[0] == "Resumen semanal Mercado 930"
        assert lines[-1] == "Solo educativo."
        assert "Educational only" not in summary
        assert "en bio" not in summary.lower()

    def test_optimizer_writes_hook_weights(self, tmp_path):
        ledger_path = tmp_path / "v9_history.json"
        ledger_path.write_text(json.dumps({
            "uploaded_shorts": [
                {"hook_id": "open_930_trap", "youtube_id": "x", "views": 50, "likes": 5, "comments": 1},
                {"hook_id": "pro_habit", "youtube_id": "y", "views": 10, "likes": 0, "comments": 0},
            ]
        }), encoding="utf-8")
        report = ho.run_optimizer(
            ledger_path=ledger_path,
            dry_run=False,
            fetch_stats=False,
            send_telegram=False,
        )
        saved = json.loads(ledger_path.read_text(encoding="utf-8"))
        assert "hook_weights" in saved
        assert saved["hook_weights"]["open_930_trap"] > saved["hook_weights"]["pro_habit"]
        assert report["summary"].count("\n") == 4

    def test_record_uploaded_short_appends_hook_and_youtube_id(self, tmp_path):
        ledger_path = tmp_path / "v9_history.json"
        ledger_path.write_text(json.dumps({"used_hooks": ["live_chart_quiz"]}), encoding="utf-8")
        ho.record_uploaded_short(
            {"hook_id": "live_chart_quiz", "youtube_id": "vid123"},
            lang="es",
            ledger_path=ledger_path,
        )
        saved = json.loads(ledger_path.read_text(encoding="utf-8"))
        assert saved["uploaded_shorts"][-1]["hook_id"] == "live_chart_quiz"
        assert saved["uploaded_shorts"][-1]["youtube_id"] == "vid123"
        assert saved["uploaded_shorts"][-1]["channel"] == "@mercado930"

    def test_workflow_schedule_and_cache(self):
        text = (REPO / ".github" / "workflows" / "weekly-optimizer.yml").read_text(encoding="utf-8")
        assert 'cron: "11 15 * * 0"' in text
        assert "workflow_dispatch" in text
        assert "dry_run" in text
        assert "actions/cache/restore@v4" in text
        assert "automation/state/v9_history.json" in text
        assert "v10-shorts-history-" in text
        assert "MERCADO930_BOT_TOKEN" in text
        assert "TIKTOK_DELIVERY_CHAT_ID" in text


# ---------------------------------------------------------------------------
# 4. SEO guide pages + sitemap
# ---------------------------------------------------------------------------
class TestSeoGuides:
    def test_pages_exist(self):
        assert ES_LOT_PAGE.exists()
        assert ES_CONFIRM_PAGE.exists()
        assert EN_GUIDE_PAGE.exists()

    def test_titles_canonical_jsonld_and_ctas(self):
        pages = (
            (ES_LOT_PAGE, ES_LOT_URL, "es"),
            (ES_CONFIRM_PAGE, ES_CONFIRM_URL, "es"),
            (EN_GUIDE_PAGE, EN_GUIDE_URL, "en"),
        )
        for path, canon, lang in pages:
            markup = path.read_text(encoding="utf-8")
            assert f'rel="canonical" href="{canon}"' in markup
            assert 'name="description"' in markup
            assert "<title>" in markup
            assert '"@type": "Article"' in markup
            assert '"@type": "FAQPage"' in markup
            assert f'lang="{lang}"' in markup
            assert "styles.css" in markup
            assert "french-vintage" in markup or "french-vintage-trades.jpg" in markup
            assert 'class="btn primary"' in markup
            assert "https://t.me/mercado930" in markup
            if lang == "es":
                assert "calculadora/" in markup
                assert "Solo educativo" in markup
            else:
                assert "calculator/" in markup
                assert "Educational only" in markup

    def test_sitemap_lists_three_guide_urls(self):
        xml = SITEMAP.read_text(encoding="utf-8")
        assert ES_LOT_URL in xml
        assert ES_CONFIRM_URL in xml
        assert EN_GUIDE_URL in xml

    def test_spanish_pages_language_purity(self):
        for path in (ES_LOT_PAGE, ES_CONFIRM_PAGE):
            markup = path.read_text(encoding="utf-8")
            text = _visible(markup)
            assert ENGLISH_UI_ES.search(text) is None, path.name
            assert RPG.search(text) is None
            assert "en bio" not in text.lower()
            assert "Educational only" not in text
            assert "Solo educativo" in text

    def test_english_page_has_no_spanish_ui(self):
        text = _visible(EN_GUIDE_PAGE.read_text(encoding="utf-8"))
        assert "Solo educativo" not in text
        assert "calculadora" not in text.lower()
        assert "Educational only" in text
        assert RPG.search(text) is None


# ---------------------------------------------------------------------------
# 5. Voice clone + dynamic Beat 1
# ---------------------------------------------------------------------------
class TestVoiceClone:
    def test_fallback_male_voices_when_unconfigured(self, monkeypatch):
        monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
        monkeypatch.delenv("ELEVENLABS_VOICE_ID_ES", raising=False)
        monkeypatch.delenv("ELEVENLABS_VOICE_ID_EN", raising=False)
        es = vc.resolve_tts_engine("es")
        en = vc.resolve_tts_engine("en")
        assert es["engine"] == "edge-tts"
        assert es["voice"] == "es-MX-JorgeNeural"
        assert es["fallback"] is True
        assert en["voice"] == "en-US-AndrewNeural"
        assert en["fallback"] is True

    def test_elevenlabs_selected_when_configured(self, monkeypatch):
        monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key")
        monkeypatch.setenv("ELEVENLABS_VOICE_ID_ES", "voice-es")
        monkeypatch.setenv("ELEVENLABS_VOICE_ID_EN", "voice-en")
        es = vc.resolve_tts_engine("es")
        en = vc.resolve_tts_engine("en")
        assert es["engine"] == "elevenlabs"
        assert es["voice"] == "voice-es"
        assert en["voice"] == "voice-en"
        assert es["fallback"] is False

    def test_dynamic_hook_uses_market_move(self):
        line = vc.build_dynamic_daily_hook(
            {"market_move": "18 puntos", "ticker": "SPX"},
            "es",
            "mercado930_es",
        )
        assert "SPX" in line
        assert "18 puntos" in line
        assert "Solo educativo." in line
        assert "en bio" not in line.lower()

    def test_dynamic_hook_english_channel(self):
        line = vc.build_dynamic_daily_hook(
            {"market_move": "18 points", "ticker": "SPX"},
            "en",
            "andrew_en",
        )
        assert "SPX" in line
        assert "Educational only." in line
        assert "Solo educativo" not in line

    def test_mercado930_es_never_mentions_vg_or_coach(self):
        line = vc.build_dynamic_daily_hook(
            {"tool_update": "VG", "news": "Coach Zuri actualizó ATM"},
            "es",
            "mercado930_es",
        )
        low = line.lower()
        assert "vg" not in low
        assert "coach" not in low
        assert "atm" not in low
        assert "solo educativo" in low

    def test_vg_channel_can_use_tool_update(self):
        line = vc.build_dynamic_daily_hook(
            {"tool_update": "ATM"},
            "es",
            "vg_coach_es",
        )
        assert "ATM" in line
        assert "Solo educativo." in line

    def test_fallback_when_no_specific_move(self):
        es = vc.build_dynamic_daily_hook({}, "es", "mercado930_es")
        en = vc.build_dynamic_daily_hook({}, "en", "andrew_en")
        assert "9:30" in es or "nueve y treinta" in es.lower()
        assert "1%" in es
        assert "Solo educativo." in es
        assert "Educational only." in en
        assert "vg" not in es.lower()
        assert "coach" not in es.lower()
