#!/usr/bin/env python3
"""Daily recap SEO publish path: evergreen/manual ES Shorts, VideoObject, CTA, sitemap."""
from __future__ import annotations

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
SITE = REPO / "site"
sys.path.insert(0, str(ROOT))

import daily_recap_seo as recap  # noqa: E402
import shorts_engine as se  # noqa: E402

# Run #8 uploaded this Short after v10 Studio fell back to the legacy engine.
RUN8_META = {
    "lang": "es",
    "requested_mode": "auto",
    "dry_run": False,
    "date": "2026-12-24",
    "youtube_id": "4s85TRxwajs",
    "youtube_title": "Filtro de 2 Pasos Antes de Entrar en SPX",
    "mode": "recap",
    "body_mode": "branded",
    "video": {
        "video_id": "uoEznOQXQfI",
        "title": "Por qué se queman las cuentas",
        "url": "https://www.youtube.com/watch?v=uoEznOQXQfI",
        "points": [
            "Lee el mapa de Nueva York antes de las 9:30.",
            "Arriesga como máximo el 1% de la cuenta.",
            "El tamaño del lote se calcula antes del clic.",
        ],
        "published": "2026-12-17T13:54:07+00:00",
    },
    "script": (
        "Nueve y treinta en punto. Dos índices marcan compra, uno es trampa: ¿en cuál entras?\n"
        "Espera el cierre de la vela y nunca operes contra la flecha.\n"
        "Un buen trader protege su capital primero y busca ganancias después.\n"
        "Guarda este video y usa la calculadora gratis en el link en el perfil."
    ),
}


class _JsonLdParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.blocks: list[str] = []
        self._capture = False
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:  # noqa: ANN001
        attr = dict(attrs)
        if tag == "script" and attr.get("type") == "application/ld+json":
            self._capture = True
            self._buf = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._capture:
            self.blocks.append("".join(self._buf))
            self._capture = False
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self._capture:
            self._buf.append(data)


def _json_ld_objects(markup: str) -> list[dict]:
    parser = _JsonLdParser()
    parser.feed(markup)
    parser.close()
    objects = []
    for block in parser.blocks:
        payload = json.loads(block)
        if isinstance(payload, list):
            objects.extend(payload)
        else:
            objects.append(payload)
    return objects


def _video_object(markup: str) -> dict:
    for item in _json_ld_objects(markup):
        if item.get("@type") == "VideoObject":
            return item
    raise AssertionError("VideoObject JSON-LD missing")


def test_run8_legacy_manual_es_short_builds_recap_payload():
    reason = recap.skip_reason_from_short(RUN8_META, lang="es")
    assert reason == ""
    payload = recap.meta_from_short(RUN8_META, lang="es")
    assert payload is not None
    assert payload["video_id"] == "4s85TRxwajs"
    assert payload["video_id"] != "uoEznOQXQfI"
    assert payload["date"] == "2026-12-24"
    assert payload["title"] == "Filtro de 2 Pasos Antes de Entrar en SPX"
    assert payload["summary_bullets"]
    assert recap.meta_from_short(RUN8_META, lang="en") is None


def test_evergreen_manual_es_short_writes_recap_archive_and_sitemap(tmp_path):
    site = tmp_path / "site"
    recap_root = site / "es" / "recap"
    sitemap = site / "sitemap.xml"
    sitemap.parent.mkdir(parents=True)
    sitemap.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"\n'
        '        xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
        "</urlset>\n",
        encoding="utf-8",
    )
    report = recap.maybe_publish_from_short(
        RUN8_META,
        lang="es",
        recap_root=recap_root,
        sitemap_path=sitemap,
    )
    assert report["status"] == "ok"
    page = recap_root / "2026-12-24" / "index.html"
    archive = recap_root / "index.html"
    assert page.exists()
    markup = page.read_text(encoding="utf-8")
    assert "4s85TRxwajs" in markup
    assert "https://www.youtube.com/embed/4s85TRxwajs" in markup
    assert "Solo educativo." in markup
    assert "en bio" not in markup.lower()
    assert "2026-12-24" in archive.read_text(encoding="utf-8")
    xml = sitemap.read_text(encoding="utf-8")
    assert "https://andygold777.github.io/mercado930/es/recap/2026-12-24/" in xml


def test_video_object_json_ld_parses_on_generated_and_live_pages():
    generated = recap.render_recap_html(recap.DEC24_META)
    live_pages = [
        generated,
        (SITE / "es" / "recap" / "2026-12-22" / "index.html").read_text(encoding="utf-8"),
        (SITE / "es" / "recap" / "2026-12-24" / "index.html").read_text(encoding="utf-8"),
    ]
    expected_ids = ["4s85TRxwajs", "tD_6vPI1fDo", "4s85TRxwajs"]
    for markup, video_id in zip(live_pages, expected_ids):
        video = _video_object(markup)
        assert video["@context"] == "https://schema.org"
        assert video["@type"] == "VideoObject"
        for key in ("name", "description", "thumbnailUrl", "uploadDate", "embedUrl", "contentUrl", "publisher"):
            assert video.get(key), key
        assert video_id in video["embedUrl"]
        assert video_id in video["contentUrl"]
        assert video_id in video["thumbnailUrl"]
        assert video["publisher"]["@type"] == "Organization"
        assert video["publisher"]["name"] == "Mercado 930"


def test_youtube_description_puts_tracked_cta_above_the_fold():
    yt = se.youtube_snippet(
        "es",
        "recap",
        {"title": "SPX + NAS100", "url": "https://www.youtube.com/watch?v=uoEznOQXQfI"},
        topic="spx_pairing",
        episode_number=1,
    )
    lines = [line for line in yt["description"].splitlines() if line.strip()]
    assert lines[0].startswith("Calculadora de riesgo al 1%:")
    assert "https://andygold777.github.io/mercado930/es/calculadora/?utm_source=youtube_shorts" in lines[0]
    assert "utm_campaign=ep01_spx_pairing" in lines[0]
    assert lines[1].startswith("Telegram @mercado930:")
    assert "https://t.me/mercado930" in lines[1]
    assert "Vector Games:" in lines[2]
    assert "https://whop.com/biz_96CtR6dCCIlqad?a=andreshiguera" in lines[2]
    assert "Crucial Markets:" in lines[3]
    assert "https://dashboard.crucialmarkets.com/r/401491" in lines[3]
    prose = yt["description"].split("http")[0]
    se.assert_no_english_leak(prose)
    assert "en bio" not in yt["description"].lower()
    assert re.search(r"\b(gremio|guild|quest|raid)\b", yt["description"], re.I) is None


def test_sitemap_includes_dec24_recap():
    xml = (SITE / "sitemap.xml").read_text(encoding="utf-8")
    assert "<loc>https://andygold777.github.io/mercado930/es/recap/2026-12-24/</loc>" in xml
    archive = (SITE / "es" / "recap" / "index.html").read_text(encoding="utf-8")
    assert "./2026-12-24/" in archive
    assert "./2026-12-22/" in archive


def test_shorts_workflow_commits_recap_pages_with_write_permission():
    workflow = (REPO / ".github" / "workflows" / "shorts-autopost.yml").read_text(encoding="utf-8")
    assert "contents: write" in workflow
    assert "contents: read" not in workflow
    assert "git commit -m \"Publish daily RECAP 9:30 NY SEO page\"" in workflow
    assert "git pull --rebase --autostash origin main" in workflow
    assert workflow.index("git commit -m \"Publish daily RECAP 9:30 NY SEO page\"") < workflow.index(
        "git pull --rebase --autostash origin main"
    )
    assert "git push origin HEAD:main" in workflow
    assert "maybe_publish_from_short" in workflow
    engine = (ROOT / "shorts_engine.py").read_text(encoding="utf-8")
    assert 'meta["tiktok_caption"] = caption' in engine
    assert "maybe_publish_from_short(meta, lang=lang)" in engine
