"""Smoke tests for the bilingual 1% risk calculator pages."""
from __future__ import annotations

import html.parser
import re
import subprocess
from pathlib import Path

SITE = Path(__file__).resolve().parents[1]
EN_PAGE = SITE / "calculator" / "index.html"
ES_PAGE = SITE / "es" / "calculadora" / "index.html"
SITEMAP = SITE / "sitemap.xml"

EN_CANON = "https://andygold777.github.io/mercado930/calculator/"
ES_CANON = "https://andygold777.github.io/mercado930/es/calculadora/"

ENGLISH_UI = re.compile(
    r"\b("
    r"Calculator|Calculate|Account Balance|Risk %|Stop Loss|Lot Size|"
    r"Buying Power|Pre-Market|Weekend|Custom|Recommended|Educational only|"
    r"Not financial advice|Trading involves|Join|Learn the|Open Vector|"
    r"Continue to|Home|Language|Explore"
    r")\b",
    re.I,
)
RPG_WORDS = re.compile(r"\b(gremio|guild|quest|raid)\b", re.I)


class _TagBalance(html.parser.HTMLParser):
    VOID = {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[str] = []
        self.errors: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:  # noqa: ANN001
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in self.VOID:
            return
        if not self.stack:
            self.errors.append(f"unexpected </{tag}>")
            return
        if self.stack[-1] != tag:
            self.errors.append(f"expected </{self.stack[-1]}>, found </{tag}>")
            if tag in self.stack:
                while self.stack and self.stack[-1] != tag:
                    self.stack.pop()
                if self.stack:
                    self.stack.pop()
            return
        self.stack.pop()


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _visible_text(markup: str) -> str:
    stripped = re.sub(r"<script\b[^>]*>.*?</script>", " ", markup, flags=re.I | re.S)
    stripped = re.sub(r"<style\b[^>]*>.*?</style>", " ", stripped, flags=re.I | re.S)
    stripped = re.sub(r"<[^>]+>", " ", stripped)
    return re.sub(r"\s+", " ", stripped)


def test_node_calculator_math() -> None:
    result = subprocess.run(
        ["node", str(SITE / "tests" / "calculator.test.js")],
        cwd=SITE,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_ny_open_uses_new_york_timezone() -> None:
    source = _read(SITE / "assets" / "ny-open.js")
    assert 'timeZone: NY' in source or 'timeZone: "America/New_York"' in source
    assert 'America/New_York' in source
    assert "Intl.DateTimeFormat" in source


def test_node_ny_open_clock() -> None:
    result = subprocess.run(
        ["node", str(SITE / "tests" / "ny-open.test.js")],
        cwd=SITE,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_calculator_pages_exist_and_are_balanced_html() -> None:
    for path in (EN_PAGE, ES_PAGE):
        markup = _read(path)
        assert markup.lstrip().lower().startswith("<!doctype html>")
        parser = _TagBalance()
        parser.feed(markup)
        parser.close()
        assert parser.errors == [], f"{path}: {parser.errors}"
        assert parser.stack == [], f"{path}: unclosed {parser.stack}"


def test_canonical_hreflang_and_seo() -> None:
    en = _read(EN_PAGE)
    es = _read(ES_PAGE)
    assert f'rel="canonical" href="{EN_CANON}"' in en
    assert f'rel="canonical" href="{ES_CANON}"' in es
    for markup, lang in ((en, "en"), (es, "es")):
        assert f'hreflang="en" href="{EN_CANON}"' in markup
        assert f'hreflang="es" href="{ES_CANON}"' in markup
        assert f'hreflang="x-default" href="{EN_CANON}"' in markup
        assert 'property="og:title"' in markup
        assert 'property="og:url"' in markup
        assert f'lang="{lang}"' in markup
        assert 'name="description"' in markup


def test_sitemap_lists_calculator_urls() -> None:
    xml = _read(SITEMAP)
    assert EN_CANON in xml
    assert ES_CANON in xml
    assert 'hreflang="x-default"' in xml
    assert "calculator.html" not in xml
    assert "calculadora.html" not in xml


def test_required_calculator_controls_and_affiliate_links() -> None:
    for path in (EN_PAGE, ES_PAGE):
        markup = _read(path)
        for needle in (
            'id="risk-form"',
            'id="ny-countdown"',
            'id="ny-session-badge"',
            'id="balance"',
            'id="risk"',
            'id="stop"',
            'id="out-risk"',
            'id="out-lots"',
            'id="buying-power-toggle"',
            'data-instrument="US100"',
            'data-instrument="XAUUSD"',
            'data-instrument="EURUSD"',
            'data-instrument="GBPUSD"',
            'data-instrument="USDJPY"',
            'data-instrument="CUSTOM"',
            'data-balance="500"',
            'data-risk="1"',
            "https://whop.com/biz_96CtR6dCCIlqad?a=andreshiguera",
            "https://dashboard.crucialmarkets.com/r/401491",
            "../assets/ny-open.js" if path == EN_PAGE else "../../assets/ny-open.js",
        ):
            assert needle in markup, f"{path.name} missing {needle}"


def test_homepages_link_to_standalone_calculators() -> None:
    en_home = _read(SITE / "index.html")
    es_home = _read(SITE / "es" / "index.html")
    assert 'href="calculator/"' in en_home
    assert 'href="calculadora/"' in es_home
    assert "calculator.html" not in en_home
    assert "calculadora.html" not in es_home


def test_spanish_page_language_purity() -> None:
    text = _visible_text(_read(ES_PAGE))
    match = ENGLISH_UI.search(text)
    assert match is None, f"English UI string on Spanish calculator: {match.group(0)}"
    assert RPG_WORDS.search(text) is None
    assert "Educativo. No es asesoría financiera. Puedes perder capital." in text
    assert "Apertura NY Activa" in _read(SITE / "assets" / "ny-open.js")
    assert "Fin de semana" in text or "Pre-mercado" in text


def test_english_page_disclaimer() -> None:
    text = _visible_text(_read(EN_PAGE))
    assert "Educational only. Not financial advice. Trading involves risk of loss." in text
    assert RPG_WORDS.search(text) is None


def test_checklist_funnel_cta_inside_calculator_readout() -> None:
    es = _read(ES_PAGE)
    en = _read(EN_PAGE)
    js = _read(SITE / "assets" / "risk-desk.js")
    calc = _read(SITE / "assets" / "calculator.js")
    css = _read(SITE / "assets" / "styles.css")
    assert 'class="calc-funnel-cta"' in es
    assert "Recibe gratis el Checklist 9:30 NY en Telegram" in es
    assert 'href="https://t.me/mercado930_bot?start=calc_es_1pct"' in es
    assert 'id="calc-funnel-link"' in es
    assert es.index('id="out-risk"') < es.index('class="calc-funnel-cta"') < es.index('class="tg-bridge"')
    assert "Solo educativo." in es
    assert "Get the free 9:30 NY Checklist" not in es
    assert 'class="calc-funnel-cta"' in en
    assert "Get the free 9:30 NY Checklist on Telegram" in en
    assert 'href="https://t.me/mercado930_bot?start=calc_en_1pct"' in en
    assert en.index('id="out-risk"') < en.index('class="calc-funnel-cta"') < en.index('class="tg-bridge"')
    assert "Educational only." in en
    assert "Recibe gratis el Checklist" not in en
    assert "checklistDeepLink" in js
    assert "riskBucket" in calc
    block = css.split(".calc-funnel-cta", 1)[1][:700]
    assert "border-radius: var(--radius-lg)" in block
    assert "border-radius: 0" not in block


def test_telegram_bridge_card_on_calculator_pages() -> None:
    es = _read(ES_PAGE)
    en = _read(EN_PAGE)
    assert 'class="tg-bridge"' in es
    assert "Recibe gratis el resumen diario de las 9:30 NY y el link del live en Telegram" in es
    assert "https://t.me/mercado930" in es
    assert es.index('id="out-lots"') < es.index('class="tg-bridge"') < es.index('class="cta-grid"')
    assert 'class="tg-bridge"' in en
    assert "Get the free daily 9:30 NY recap and live updates on Telegram" in en
    assert en.index('id="out-lots"') < en.index('class="tg-bridge"') < en.index('class="cta-grid"')
    assert "Recibe gratis" not in en
    assert "Get the free daily" not in es


def test_legacy_calculator_urls_redirect() -> None:
    en = _read(SITE / "calculator.html")
    es = _read(SITE / "es" / "calculadora.html")
    assert "calculator/" in en
    assert ES_CANON in en or "es/calculadora/" in en
    assert "calculadora/" in es
    assert EN_CANON in es
