"""Internal links from homepages and calculators to SEO guides and recap archive."""
from __future__ import annotations

import html.parser
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse

REPO = Path(__file__).resolve().parents[2]
SITE = REPO / "site"

EN_HOME = SITE / "index.html"
ES_HOME = SITE / "es" / "index.html"
EN_CALC = SITE / "calculator" / "index.html"
ES_CALC = SITE / "es" / "calculadora" / "index.html"

EN_GUIDE = "guides/spx-1-percent-risk-ny-open/"
ES_RECAP = "es/recap/"
ES_LOT = "es/guias/calculadora-lotaje-spx-1-porciento/"
ES_CONFIRM = "es/guias/confirmacion-spx-nas100-ny-open/"

WHOP = "https://207-246-95-46.sslip.io/go/vg?"
CRUCIAL = "https://207-246-95-46.sslip.io/go/cm?"
TG = "https://t.me/mercado930"

RPG = re.compile(r"\b(gremio|guild|quest|raid)\b", re.I)
HREF = re.compile(r"""href\s*=\s*["']([^"']+)["']""", re.I)

PAGE_BASE = {
    EN_HOME: "https://andygold777.github.io/mercado930/",
    ES_HOME: "https://andygold777.github.io/mercado930/es/",
    EN_CALC: "https://andygold777.github.io/mercado930/calculator/",
    ES_CALC: "https://andygold777.github.io/mercado930/es/calculadora/",
}


class _HrefParser(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []
        self.lang_hrefs: list[str] = []
        self._in_lang = False

    def handle_starttag(self, tag: str, attrs) -> None:  # noqa: ANN001
        attr = dict(attrs)
        classes = attr.get("class", "").split()
        if tag == "span" and "lang" in classes:
            self._in_lang = True
        href = attr.get("href")
        if tag == "a" and href:
            self.hrefs.append(href)
            if self._in_lang:
                self.lang_hrefs.append(href)

    def handle_endtag(self, tag: str) -> None:
        if tag == "span" and self._in_lang:
            self._in_lang = False


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _parse(path: Path) -> _HrefParser:
    parser = _HrefParser()
    parser.feed(_read(path))
    parser.close()
    return parser


def _site_path(page: Path, href: str) -> str | None:
    if href.startswith(("#", "mailto:", "tel:", "https://t.me/", "https://whop.com/", "https://dashboard.crucialmarkets.com/", "https://207-246-95-46.sslip.io/")):
        return None
    absolute = urljoin(PAGE_BASE[page], href)
    parsed = urlparse(absolute)
    if parsed.netloc and parsed.netloc != "andygold777.github.io":
        return None
    path = parsed.path
    prefix = "/mercado930/"
    if path.startswith(prefix):
        return path[len(prefix):]
    if path == "/mercado930":
        return ""
    return path.lstrip("/")


def _internal_paths(page: Path) -> set[str]:
    paths = set()
    for href in _parse(page).hrefs:
        site_path = _site_path(page, href)
        if site_path is not None:
            paths.add(site_path)
            if not site_path.endswith("/") and site_path:
                paths.add(site_path + "/")
    return paths


def _visible(markup: str) -> str:
    stripped = re.sub(r"<script\b[^>]*>.*?</script>", " ", markup, flags=re.I | re.S)
    stripped = re.sub(r"<style\b[^>]*>.*?</style>", " ", stripped, flags=re.I | re.S)
    stripped = re.sub(r"<[^>]+>", " ", stripped)
    return re.sub(r"\s+", " ", stripped)


def test_english_pages_link_only_to_english_guide() -> None:
    for page in (EN_HOME, EN_CALC):
        markup = _read(page)
        paths = _internal_paths(page)
        assert EN_GUIDE in paths, f"{page} missing {EN_GUIDE}"
        assert "SPX 1% Risk &amp; 9:30 NY Guide" in markup or "SPX 1% Risk & 9:30 NY Guide" in markup
        assert ES_RECAP not in paths
        assert ES_LOT not in paths
        assert ES_CONFIRM not in paths
        assert "es/recap" not in markup
        assert "es/guias/" not in markup
        assert "Archivo RECAP" not in markup
        assert "Guía de lotaje" not in markup
        assert "Guía de confirmación" not in markup


def test_spanish_pages_link_only_to_spanish_guides_and_recap() -> None:
    for page in (ES_HOME, ES_CALC):
        markup = _read(page)
        paths = _internal_paths(page)
        assert ES_RECAP in paths, f"{page} missing {ES_RECAP}"
        assert ES_LOT in paths, f"{page} missing {ES_LOT}"
        assert ES_CONFIRM in paths, f"{page} missing {ES_CONFIRM}"
        assert "Archivo RECAP 9:30 NY" in markup
        assert "Guía de lotaje SPX 1%" in markup
        assert "Guía de confirmación 9:30 NY" in markup
        assert EN_GUIDE not in paths
        assert "guides/spx-1-percent-risk-ny-open" not in markup
        assert "SPX 1% Risk" not in markup


def test_language_switchers_remain_on_all_four_pages() -> None:
    en_home = _parse(EN_HOME)
    es_home = _parse(ES_HOME)
    en_calc = _parse(EN_CALC)
    es_calc = _parse(ES_CALC)
    assert any("es/" in href or href.endswith("es/index.html") for href in en_home.lang_hrefs)
    assert any(href in {"../index.html", "/mercado930/", "/mercado930/index.html"} or href.endswith("index.html") for href in es_home.lang_hrefs)
    assert any("es/calculadora" in href for href in en_calc.lang_hrefs)
    assert any("calculator" in href for href in es_calc.lang_hrefs)


def test_affiliate_telegram_and_disclaimer_strings_preserved() -> None:
    for page in (EN_HOME, ES_HOME, EN_CALC, ES_CALC):
        markup = _read(page)
        assert WHOP in markup, page
        assert CRUCIAL in markup, page
        assert TG in markup, page
        text = _visible(markup)
        assert RPG.search(text) is None, page
    assert "Educational only. Not financial advice. Trading involves risk of loss." in _read(EN_CALC)
    assert "Educativo. No es asesoría financiera. Puedes perder capital." in _read(ES_CALC)


def test_guide_pill_styles_are_rounded_and_minimal() -> None:
    css = _read(SITE / "assets" / "styles.css")
    assert ".guide-pills" in css
    block = css.split(".guide-pills", 1)[1][:700]
    assert "border-radius: var(--radius-pill)" in block
    assert "var(--gold)" in block
    for page in (EN_HOME, ES_HOME, EN_CALC, ES_CALC):
        markup = _read(page)
        assert 'class="guide-pills"' in markup
        assert markup.count('class="guide-pills"') == 1
        assert HREF.search(markup)


def test_target_seo_pages_exist() -> None:
    assert (SITE / "guides" / "spx-1-percent-risk-ny-open" / "index.html").exists()
    assert (SITE / "es" / "guias" / "calculadora-lotaje-spx-1-porciento" / "index.html").exists()
    assert (SITE / "es" / "guias" / "confirmacion-spx-nas100-ny-open" / "index.html").exists()
    assert (SITE / "es" / "recap" / "index.html").exists()
