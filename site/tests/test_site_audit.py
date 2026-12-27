"""SEO, language purity, social card, and compliance checks for Mercado 930 core pages."""
from __future__ import annotations

import re
from pathlib import Path

SITE = Path(__file__).resolve().parents[1]

CORE_EN = [
    SITE / "index.html",
    SITE / "calculator" / "index.html",
    SITE / "vector-games-review.html",
    SITE / "crucial-markets-review.html",
]
CORE_ES = [
    SITE / "es" / "index.html",
    SITE / "es" / "calculadora" / "index.html",
    SITE / "es" / "resena-vector-games.html",
    SITE / "es" / "resena-crucial-markets.html",
]


def test_homepages_use_clean_directory_canonicals_and_hreflangs() -> None:
    en = (SITE / "index.html").read_text(encoding="utf-8")
    es = (SITE / "es" / "index.html").read_text(encoding="utf-8")

    assert 'rel="canonical" href="https://andygold777.github.io/mercado930/"' in en
    assert 'property="og:url" content="https://andygold777.github.io/mercado930/"' in en
    assert 'rel="canonical" href="https://andygold777.github.io/mercado930/es/"' in es
    assert 'property="og:url" content="https://andygold777.github.io/mercado930/es/"' in es

    for markup in (en, es):
        assert 'hreflang="en" href="https://andygold777.github.io/mercado930/"' in markup
        assert 'hreflang="es" href="https://andygold777.github.io/mercado930/es/"' in markup
        assert 'hreflang="x-default" href="https://andygold777.github.io/mercado930/"' in markup
        assert "https://andygold777.github.io/mercado930/index.html" not in markup
        assert "https://andygold777.github.io/mercado930/es/index.html" not in markup


def test_core_pages_include_twitter_cards_and_disclosures() -> None:
    for page in CORE_EN:
        markup = page.read_text(encoding="utf-8")
        assert 'name="twitter:card" content="summary_large_image"' in markup, page
        assert 'name="twitter:title"' in markup, page
        assert 'name="twitter:description"' in markup, page
        assert 'name="twitter:image"' in markup, page
        assert re.search(r"affiliate", markup, re.I), page
        assert "Educational only." in markup, page

    for page in CORE_ES:
        markup = page.read_text(encoding="utf-8")
        assert 'name="twitter:card" content="summary_large_image"' in markup, page
        assert 'name="twitter:title"' in markup, page
        assert 'name="twitter:description"' in markup, page
        assert 'name="twitter:image"' in markup, page
        assert re.search(r"afiliado", markup, re.I), page
        assert "Solo educativo." in markup or "Educativo." in markup, page


def test_spanish_core_pages_and_site_js_have_no_premarket_or_stoploss_leaks() -> None:
    for page in CORE_ES:
        markup = page.read_text(encoding="utf-8")
        assert "PRE-MARKET NY" not in markup, page
        assert "Stop Loss" not in markup, page
    site_js = (SITE / "assets" / "site.js").read_text(encoding="utf-8")
    assert 'pre: "PRE-MERCADO NY"' in site_js
    assert "preserveUtms" in site_js
