"""Audit tests for the /empieza/ (ES) and /start/ (EN) conversion landing pages."""
from __future__ import annotations

import re
from pathlib import Path

SITE = Path(__file__).resolve().parents[1]
EMPIEZA = SITE / "empieza" / "index.html"
START = SITE / "start" / "index.html"


def test_conversion_landing_pages_exist_with_seo_and_portrait() -> None:
    assert EMPIEZA.exists()
    assert START.exists()
    assert (SITE / "assets" / "andres-vg.jpg").exists()

    es = EMPIEZA.read_text(encoding="utf-8")
    en = START.read_text(encoding="utf-8")

    assert 'rel="canonical" href="https://andygold777.github.io/mercado930/empieza/"' in es
    assert 'rel="canonical" href="https://andygold777.github.io/mercado930/start/"' in en
    assert 'hreflang="es" href="https://andygold777.github.io/mercado930/empieza/"' in es
    assert 'hreflang="en" href="https://andygold777.github.io/mercado930/start/"' in es
    assert 'hreflang="es" href="https://andygold777.github.io/mercado930/empieza/"' in en
    assert 'hreflang="en" href="https://andygold777.github.io/mercado930/start/"' in en
    assert "../assets/andres-vg.jpg" in es
    assert "../assets/andres-vg.jpg" in en


def test_conversion_landing_pages_compliance_and_utms() -> None:
    es = EMPIEZA.read_text(encoding="utf-8")
    en = START.read_text(encoding="utf-8")

    assert "Algunos enlaces son de afiliado y puedo recibir comisión sin costo extra para ti." in es
    assert es.count("Solo educativo.") == 1
    assert "Some links are affiliate links, and I may earn a commission at no extra cost to you." in en
    assert en.count("Educational only.") == 1

    for bad in ("en bio", "guild", "quest", "raid", "gremio", "Stop Loss", "Pre-Market", "ganancias garantizadas"):
        assert bad.lower() not in es.lower(), f"banned {bad!r} in empieza"
    for bad in ("en bio", "guild", "quest", "raid", "gremio", "guaranteed profit"):
        assert bad.lower() not in en.lower(), f"banned {bad!r} in start"

    for slug in ("cm", "vglive", "vg", "calc_es", "tg", "tv"):
        assert re.search(rf'207-246-95-46\.sslip\.io/go/{slug}\?[^"]*utm_content=', es), slug
    for slug in ("cm", "vglive", "vg", "calc_en", "tg", "tv"):
        assert re.search(rf'207-246-95-46\.sslip\.io/go/{slug}\?[^"]*utm_content=', en), slug
    assert "youtube.com/@vectorgames_" in es
    assert "youtube.com/@vectorgames_" in en

    sitemap = (SITE / "sitemap.xml").read_text(encoding="utf-8")
    assert "https://andygold777.github.io/mercado930/empieza/" in sitemap
    assert "https://andygold777.github.io/mercado930/start/" in sitemap
