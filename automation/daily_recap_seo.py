#!/usr/bin/env python3
"""Programmatic Spanish daily RECAP 9:30 NY SEO pages for Mercado 930.

Writes French Vintage Art Deco pages under site/es/recap/ from a published
Short's real metadata. Never invents win rates, prices, or market levels.

Usage:
  python3 automation/daily_recap_seo.py --from-meta output/shorts/meta.json
  python3 automation/daily_recap_seo.py --date 2026-12-22 --video-id tD_6vPI1fDo ...
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SITE = REPO / "site"
RECAP_ROOT = SITE / "es" / "recap"
SITEMAP = SITE / "sitemap.xml"
SITE_ORIGIN = "https://andygold777.github.io/mercado930"
CALC_ES = f"{SITE_ORIGIN}/es/calculadora/"
WHOP = "https://207-246-95-46.sslip.io/go/vg?src=site&utm_source=site&utm_medium=recap_es&utm_campaign=mercado930"
CRUCIAL = "https://207-246-95-46.sslip.io/go/cm?src=site&utm_source=site&utm_medium=recap_es&utm_campaign=mercado930"
TELEGRAM = "https://t.me/mercado930"
DISCLAIMER = "Solo educativo."

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
VIDEO_RE = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
LOC_RE = re.compile(r"<loc>(.*?)</loc>", re.I | re.S)

BANNED = re.compile(r"\b(gremio|guild|quest|raid)\b", re.I)


def _clean_text(value: str) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if BANNED.search(text):
        raise ValueError("banned copy in recap metadata")
    if "en bio" in text.lower():
        text = re.sub(r"en bio", "en el perfil", text, flags=re.I)
    return text


def recap_url(date: str) -> str:
    return f"{SITE_ORIGIN}/es/recap/{date}/"


def archive_url() -> str:
    return f"{SITE_ORIGIN}/es/recap/"


def validate_meta(meta: dict[str, Any]) -> dict[str, Any]:
    date = str(meta.get("date") or "").strip()
    video_id = str(meta.get("video_id") or meta.get("youtube_id") or "").strip()
    title = _clean_text(meta.get("title") or "")
    instrument = _clean_text(meta.get("instrument") or "SPX") or "SPX"
    hook_id = _clean_text(meta.get("hook_id") or "")
    bullets_raw = meta.get("summary_bullets") or meta.get("takeaways") or []
    if isinstance(bullets_raw, str):
        bullets_raw = [line.strip(" •-\t") for line in bullets_raw.splitlines() if line.strip()]
    bullets = [_clean_text(item) for item in bullets_raw if _clean_text(item)]
    if not DATE_RE.match(date):
        raise ValueError("date must be YYYY-MM-DD")
    if not VIDEO_RE.match(video_id):
        raise ValueError("video_id is required")
    if not title:
        raise ValueError("title is required")
    if not bullets:
        raise ValueError("summary_bullets are required")
    return {
        "date": date,
        "video_id": video_id,
        "title": title,
        "summary_bullets": bullets,
        "instrument": instrument,
        "hook_id": hook_id,
    }


def _rel_prefix(depth: int) -> str:
    return "../" * depth


def _page_chrome(depth: int, title: str, description: str, canonical: str, body: str, json_ld: str) -> str:
    rel = _rel_prefix(depth)
    home = f"{rel}index.html" if depth >= 2 else "index.html"
    # depth 2 = es/recap/index.html -> ../index.html is es/index.html
    if depth == 2:
        home = "../index.html"
        calc = "../calculadora/"
        vg = "../resena-vector-games.html"
        cm = "../resena-crucial-markets.html"
        recap_home = "./"
        confirm = "../guias/confirmacion-spx-nas100-ny-open/"
    else:
        home = "../../index.html"
        calc = "../../calculadora/"
        vg = "../../resena-vector-games.html"
        cm = "../../resena-crucial-markets.html"
        recap_home = "../"
        confirm = "../../guias/confirmacion-spx-nas100-ny-open/"
    esc_title = html.escape(title)
    esc_desc = html.escape(description)
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc_title}</title>
  <meta name="description" content="{esc_desc}">
  <meta name="theme-color" content="#0E1A26">
  <link rel="canonical" href="{html.escape(canonical)}">
  <link rel="alternate" hreflang="es" href="{html.escape(canonical)}">
  <meta property="og:type" content="article">
  <meta property="og:title" content="{esc_title}">
  <meta property="og:description" content="{esc_desc}">
  <meta property="og:url" content="{html.escape(canonical)}">
  <meta property="og:locale" content="es_419">
  <meta property="og:image" content="{SITE_ORIGIN}/assets/french-vintage-hero.jpg">
  <link rel="icon" href="{rel}assets/logo.jpg">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:ital,wght@0,500;0,600;0,700;1,500;1,600&family=Cormorant+SC:wght@500;600;700&family=JetBrains+Mono:wght@400;500;600;700&family=Playfair+Display:ital,wght@0,500;0,600;0,700;0,800;1,500;1,600;1,700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="{rel}assets/styles.css">
  <script>document.documentElement.classList.add("js");</script>
  {json_ld}
</head>
<body>
  <div class="bourse-ticker" role="region" aria-label="Cinta de la bolsa">
    <div class="ticker-status" data-ny-session data-state="pre">Pre-mercado</div>
    <div class="ticker-viewport">
      <div class="ticker-track">
        <div class="ticker-seq">
          <span>SPX</span><span class="dot">·</span>
          <span>NAS100</span><span class="dot">·</span>
          <span>US30</span><span class="dot">·</span>
          <span class="ticker-motto">Disciplina primero. El dinero llega después.</span><span class="dot">·</span>
        </div>
        <div class="ticker-seq" aria-hidden="true">
          <span>SPX</span><span class="dot">·</span>
          <span>NAS100</span><span class="dot">·</span>
          <span>US30</span><span class="dot">·</span>
          <span class="ticker-motto">Disciplina primero. El dinero llega después.</span><span class="dot">·</span>
        </div>
      </div>
    </div>
  </div>

  <header class="site">
    <div class="mast-rule" aria-hidden="true"></div>
    <div class="wrap nav">
      <a class="brand" href="{home}">
        <img src="{rel}assets/logo.jpg" alt="Escudo de Mercado 930" width="52" height="52">
        <span class="brand-lockup">
          <span class="brand-name">Mercado 930</span>
          <span class="brand-sub">Niveles · Disciplina · NY</span>
        </span>
      </a>
      <div class="nav-end"><a class="btn primary compact" href="{TELEGRAM}" data-link="telegram">Entrar a @mercado930</a></div>
      <nav class="navlinks" aria-label="Principal"><a class="nav-link" href="{calc}">Calculadora</a>
        <a class="nav-link" href="{recap_home}">RECAP 9:30 NY</a>
        <a class="nav-link" href="{vg}">Vector Games</a>
        <a class="nav-link" href="{cm}">Crucial Markets</a></nav>
    </div>
  </header>

  {body}

  <footer class="site">
    <div class="wrap">
      <div class="colophon-grid">
        <div>
          <div class="colophon-brand">
            <img src="{rel}assets/logo.jpg" alt="" width="64" height="64" loading="lazy">
            <div>
              <strong>Mercado 930</strong>
              <div class="footer-motto">Disciplina primero. El dinero llega después.</div>
            </div>
          </div>
          <p class="footer-kicker">Colofón editorial · Niveles · Disciplina · NY</p>
        </div>
        <div>
          <div class="footer-kicker">Explora</div>
          <nav aria-label="Explora">
            <a href="{home}">Inicio</a>
            <a href="{calc}">Calculadora</a>
            <a href="{recap_home}">Archivo RECAP</a>
            <a href="{confirm}">Confirmación SPX</a>
            <a href="{TELEGRAM}" data-link="telegram">Telegram @mercado930</a>
          </nav>
        </div>
        <div>
          <div class="footer-kicker">Canal</div>
          <p>Mapa diario en el perfil de <a href="{TELEGRAM}">@mercado930</a>.</p>
        </div>
      </div>
      <div class="disclaimer">
        <p><strong>Aviso de afiliado:</strong> Algunos enlaces de este sitio son enlaces de afiliado. Si te registras o compras a través de ellos, Mercado 930 puede ganar una comisión sin costo extra para ti.</p>
        <p><strong>Advertencia de riesgo:</strong> Operar índices y contratos por diferencia conlleva un riesgo considerable de pérdida. Nada en este sitio es asesoría financiera. {DISCLAIMER}</p>
      </div>
    </div>
  </footer>
  <script src="{rel}assets/config.js"></script>
  <script src="{rel}assets/site.js"></script>
  <script src="{rel}assets/ny-open.js"></script>
</body>
</html>
"""


def render_recap_html(meta: dict[str, Any]) -> str:
    data = validate_meta(meta)
    date = data["date"]
    video_id = data["video_id"]
    title = data["title"]
    canonical = recap_url(date)
    description = (
        f"RECAP 9:30 NY del {date}: {title}. Lectura educativa de {data['instrument']} "
        "con la regla del 1% y confirmación entre índices."
    )
    bullets = "\n".join(f"          <li>{html.escape(item)}</li>" for item in data["summary_bullets"])
    hook_line = (
        f"<p class=\"muted\">Gancho del Short: {html.escape(data['hook_id'])}.</p>"
        if data["hook_id"] else ""
    )
    article_ld = {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": title,
        "description": description,
        "inLanguage": "es",
        "datePublished": date,
        "url": canonical,
        "mainEntityOfPage": canonical,
        "author": {"@type": "Organization", "name": "Mercado 930"},
        "publisher": {"@type": "Organization", "name": "Mercado 930"},
    }
    video_ld = {
        "@context": "https://schema.org",
        "@type": "VideoObject",
        "name": title,
        "description": description,
        "thumbnailUrl": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
        "uploadDate": date,
        "embedUrl": f"https://www.youtube.com/embed/{video_id}",
        "contentUrl": f"https://www.youtube.com/watch?v={video_id}",
        "inLanguage": "es",
        "publisher": {"@type": "Organization", "name": "Mercado 930"},
    }
    json_ld = (
        '<script type="application/ld+json">\n'
        + json.dumps(article_ld, ensure_ascii=False, indent=2)
        + "\n  </script>\n  <script type=\"application/ld+json\">\n"
        + json.dumps(video_ld, ensure_ascii=False, indent=2)
        + "\n  </script>"
    )
    body = f"""
  <main>
    <section class="page-hero">
      <div class="wrap page-hero-grid">
        <div>
          <nav class="crumb" aria-label="Ruta"><a href="../../index.html">Inicio</a> › <a href="../">RECAP 9:30 NY</a> › {html.escape(date)}</nav>
          <div class="chapter"><span class="roman">I</span><span class="kicker">RECAP 9:30 NY · {html.escape(data['instrument'])}</span></div>
          <h1>{html.escape(title)}</h1>
          <p class="lead">Resumen educativo del Short publicado el {html.escape(date)}. Primero el mapa, después el clic.</p>
        </div>
        <figure class="chart-frame">
          <img src="../../../assets/french-vintage-trades.jpg" alt="Plano Art Deco de operaciones de Mercado 930" width="1152" height="864">
        </figure>
      </div>
    </section>

    <div class="wrap article-body">
      <div class="tldr"><strong>En resumen:</strong> {html.escape(data['summary_bullets'][0])} {DISCLAIMER}</div>
      <div class="recap-embed">
        <iframe src="https://www.youtube.com/embed/{html.escape(video_id)}" title="{html.escape(title)}" allow="accelerometer; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen loading="lazy"></iframe>
      </div>
      <div class="btns">
        <a class="btn primary" href="../../calculadora/">Abrir la calculadora de riesgo al 1%</a>
        <a class="btn gold" href="{TELEGRAM}" data-link="telegram">Entrar a @mercado930</a>
      </div>

      <div class="chapter"><span class="roman">II</span><span class="kicker">Lectura del Short</span></div>
      <h2>Puntos reales de este RECAP</h2>
      <ul class="recap-takeaways">
{bullets}
      </ul>
      {hook_line}
      <p>El mapa diario de @mercado930 está en el perfil de Telegram, antes de la campana de las 9:30 NY. Esta página no publica niveles inventados ni tasas de acierto.</p>

      <div class="chapter"><span class="roman">III</span><span class="kicker">Herramientas</span></div>
      <h2>Calculadora, clase y canal</h2>
      <p>El lotaje sale de la regla del 1%. La confirmación de SPX con NAS100 y US30 filtra la primera vela. Vector Games y Crucial Markets son enlaces de afiliado.</p>
      <div class="btns">
        <a class="btn primary" href="../../calculadora/">Calcular mi lotaje al 1%</a>
        <a class="btn gold" href="{WHOP}">Vector Games</a>
        <a class="btn gold" href="{CRUCIAL}">Crucial Markets</a>
      </div>
      <div class="verdict">
        <span class="kicker">Cierre</span>
        <p>{DISCLAIMER} No es asesoría financiera. Puedes perder capital.</p>
      </div>
    </div>
  </main>
"""
    return _page_chrome(3, f"{title} · RECAP 9:30 NY", description, canonical, body, json_ld)


def list_recap_dates(root: Path | None = None) -> list[str]:
    base = Path(root or RECAP_ROOT)
    if not base.exists():
        return []
    dates = []
    for child in base.iterdir():
        if child.is_dir() and DATE_RE.match(child.name) and (child / "index.html").exists():
            dates.append(child.name)
    return sorted(dates, reverse=True)


def _read_recap_title(date: str, root: Path | None = None) -> str:
    path = Path(root or RECAP_ROOT) / date / "index.html"
    if not path.exists():
        return f"RECAP 9:30 NY · {date}"
    markup = path.read_text(encoding="utf-8")
    match = re.search(r"<h1>(.*?)</h1>", markup, flags=re.S)
    if not match:
        return f"RECAP 9:30 NY · {date}"
    return re.sub(r"<[^>]+>", "", match.group(1)).strip()


def render_archive_html(root: Path | None = None) -> str:
    dates = list_recap_dates(root)
    if dates:
        cards = []
        for date in dates:
            title = _read_recap_title(date, root)
            cards.append(
                f'        <a class="recap-card" href="./{html.escape(date)}/">'
                f"<span class=\"kicker\">{html.escape(date)}</span>"
                f"<strong>{html.escape(title)}</strong>"
                f"<span>RECAP 9:30 NY · {DISCLAIMER}</span></a>"
            )
        listing = "\n".join(cards)
    else:
        listing = '        <p>Aún no hay recaps publicados. El archivo se actualiza cuando sale el Short diario.</p>'
    canonical = archive_url()
    title = "Archivo RECAP 9:30 NY · Mercado 930"
    description = "Archivo educativo de los recaps diarios RECAP 9:30 NY de Mercado 930. Solo educativo."
    json_ld = (
        '<script type="application/ld+json">\n'
        + json.dumps({
            "@context": "https://schema.org",
            "@type": "CollectionPage",
            "name": title,
            "url": canonical,
            "inLanguage": "es",
            "description": description,
        }, ensure_ascii=False, indent=2)
        + "\n  </script>"
    )
    body = f"""
  <main>
    <section class="page-hero">
      <div class="wrap page-hero-grid">
        <div>
          <nav class="crumb" aria-label="Ruta"><a href="../index.html">Inicio</a> › RECAP 9:30 NY</nav>
          <div class="chapter"><span class="roman">I</span><span class="kicker">Archivo diario</span></div>
          <h1>Archivo <em class="accent">RECAP 9:30 NY</em></h1>
          <p class="lead">Cada página recoge el Short publicado, con los puntos reales de esa sesión. {DISCLAIMER}</p>
        </div>
        <figure class="chart-frame">
          <img src="../../assets/french-vintage-trades.jpg" alt="Plano Art Deco de operaciones de Mercado 930" width="1152" height="864">
        </figure>
      </div>
    </section>
    <div class="wrap article-body">
      <div class="recap-archive">
{listing}
      </div>
      <div class="btns">
        <a class="btn primary" href="../calculadora/">Abrir la calculadora de riesgo al 1%</a>
        <a class="btn gold" href="{TELEGRAM}" data-link="telegram">Entrar a @mercado930</a>
      </div>
    </div>
  </main>
"""
    return _page_chrome(2, title, description, canonical, body, json_ld)


def _sitemap_url_block(loc: str) -> str:
    safe = xml_escape(loc)
    return (
        "  <url>\n"
        f"    <loc>{safe}</loc>\n"
        f'    <xhtml:link rel="alternate" hreflang="es" href="{safe}"/>\n'
        "  </url>\n"
    )


def update_sitemap(sitemap_path: Path | None = None, recap_root: Path | None = None) -> Path:
    target = Path(sitemap_path or SITEMAP)
    xml = target.read_text(encoding="utf-8") if target.exists() else (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"\n'
        '        xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
        "</urlset>\n"
    )
    existing = {item.strip() for item in LOC_RE.findall(xml)}
    wanted = [archive_url()] + [recap_url(date) for date in sorted(list_recap_dates(recap_root))]
    additions = [url for url in wanted if url not in existing]
    if additions:
        block = "".join(_sitemap_url_block(url) for url in additions)
        if "</urlset>" not in xml:
            raise RuntimeError("sitemap.xml is missing </urlset>")
        xml = xml.replace("</urlset>", block + "</urlset>")
        target.write_text(xml, encoding="utf-8")
    return target


def write_recap(
    meta: dict[str, Any],
    *,
    recap_root: Path | None = None,
    sitemap_path: Path | None = None,
) -> dict[str, Any]:
    data = validate_meta(meta)
    root = Path(recap_root or RECAP_ROOT)
    page_dir = root / data["date"]
    page_dir.mkdir(parents=True, exist_ok=True)
    page_path = page_dir / "index.html"
    page_path.write_text(render_recap_html(data), encoding="utf-8")
    archive_path = root / "index.html"
    archive_path.write_text(render_archive_html(root), encoding="utf-8")
    sitemap = None
    if sitemap_path is not None or recap_root is None:
        sitemap = update_sitemap(sitemap_path or SITEMAP, root)
    return {
        "page": str(page_path),
        "archive": str(archive_path),
        "sitemap": str(sitemap) if sitemap else "",
        "url": recap_url(data["date"]),
        "video_id": data["video_id"],
    }


_SKIP_LINE = re.compile(
    r"^(https?://|#|---|calculadora|telegram|vector games|crucial markets|"
    r"clase completa|sitio oficial|full class|full live|daily ny|educational only|"
    r"educativo\.|solo educativo)",
    re.I,
)
_CTA_TAIL = re.compile(
    r"(guarda este video|link en el perfil|no es asesor[ií]a financiera|"
    r"solo educativo|educational only)",
    re.I,
)


def _usable_bullet(text: str) -> str:
    line = _clean_text(text).strip(" •-\t")
    if not line or len(line) < 12:
        return ""
    if _SKIP_LINE.search(line) or "http://" in line.lower() or "https://" in line.lower():
        return ""
    if _CTA_TAIL.search(line) and len(line) < 90:
        return ""
    return line


def _bullets_from_lines(text: str, *, limit: int = 4) -> list[str]:
    bullets: list[str] = []
    for raw in str(text or "").splitlines():
        item = _usable_bullet(raw)
        if item and item not in bullets:
            bullets.append(item)
        if len(bullets) >= limit:
            return bullets
    return bullets


def _bullets_from_prose(text: str, *, limit: int = 4) -> list[str]:
    bullets = _bullets_from_lines(text, limit=limit)
    if len(bullets) >= 2:
        return bullets[:limit]
    sentences = re.split(r"(?<=[.!?])\s+", str(text or ""))
    for sentence in sentences:
        item = _usable_bullet(sentence)
        if item and item not in bullets:
            bullets.append(item)
        if len(bullets) >= limit:
            break
    return bullets[:limit]


def _collect_bullets(meta: dict[str, Any]) -> list[str]:
    raw_lists = [
        meta.get("summary_bullets"),
        meta.get("takeaways"),
        (meta.get("video") or {}).get("points") if isinstance(meta.get("video"), dict) else None,
        meta.get("points"),
    ]
    for raw in raw_lists:
        if isinstance(raw, str):
            found = _bullets_from_prose(raw)
        elif isinstance(raw, list):
            found = [_usable_bullet(item) for item in raw]
            found = [item for item in found if item]
        else:
            found = []
        if found:
            return found[:4]
    for key in ("tiktok_caption", "caption", "full_script", "script", "youtube_description"):
        found = _bullets_from_prose(str(meta.get(key) or ""))
        if found:
            return found
    return []


def skip_reason_from_short(meta: dict[str, Any], *, lang: str = "es") -> str:
    if lang != "es":
        return "lang_not_es"
    video_id = str(meta.get("youtube_id") or "").strip()
    if not video_id:
        return "missing_youtube_id"
    snippet = meta.get("youtube_snippet") if isinstance(meta.get("youtube_snippet"), dict) else {}
    title = str(meta.get("youtube_title") or snippet.get("title") or meta.get("title") or "").strip()
    if not title:
        nested = meta.get("video") if isinstance(meta.get("video"), dict) else {}
        title = str(nested.get("title") or meta.get("video_title") or "").strip()
    if not title:
        return "missing_title"
    if not _collect_bullets(meta):
        return "missing_summary_bullets"
    return ""


def meta_from_short(meta: dict[str, Any], *, lang: str = "es") -> dict[str, Any] | None:
    if skip_reason_from_short(meta, lang=lang):
        return None
    # Recap pages embed the published Short, never the source class id.
    video_id = str(meta.get("youtube_id") or "").strip()
    date = str(meta.get("date") or meta.get("posted_at") or "")[:10]
    if not DATE_RE.match(date):
        from datetime import datetime, timezone
        date = datetime.now(timezone.utc).date().isoformat()
    snippet = meta.get("youtube_snippet") if isinstance(meta.get("youtube_snippet"), dict) else {}
    nested = meta.get("video") if isinstance(meta.get("video"), dict) else {}
    title = str(
        meta.get("youtube_title")
        or snippet.get("title")
        or meta.get("title")
        or nested.get("title")
        or meta.get("video_title")
        or ""
    ).strip()
    bullets = _collect_bullets(meta)
    instrument = "SPX"
    blob = f"{title} {' '.join(str(b) for b in bullets)}".upper()
    for name in ("NAS100", "US30", "SPX"):
        if name in blob:
            instrument = name
            break
    hook_id = str(meta.get("hook_id") or meta.get("topic") or "").strip()
    return {
        "date": date,
        "video_id": video_id,
        "title": title,
        "summary_bullets": bullets,
        "instrument": instrument,
        "hook_id": hook_id,
    }


def maybe_publish_from_short(
    meta: dict[str, Any],
    *,
    lang: str = "es",
    recap_root: Path | None = None,
    sitemap_path: Path | None = None,
) -> dict[str, Any]:
    reason = skip_reason_from_short(meta, lang=lang)
    payload = None if reason else meta_from_short(meta, lang=lang)
    if not payload:
        return {"status": "skipped", "reason": reason or "incomplete_meta"}
    written = write_recap(payload, recap_root=recap_root, sitemap_path=sitemap_path)
    written["status"] = "ok"
    return written


DEC22_META = {
    "date": "2026-12-22",
    "video_id": "tD_6vPI1fDo",
    "title": "Cómo Filtrar Mejor Tus Entradas en SPX",
    "instrument": "SPX",
    "hook_id": "spx_pairing",
    "summary_bullets": [
        "Empareja SPX con US30 o NAS100 antes de filtrar la entrada.",
        "Espera el retroceso en ATM y el cierre de la vela.",
        "Nunca operes contra la flecha.",
        "Limita el riesgo al 1% por jugada. Primero va la disciplina.",
    ],
}

DEC24_META = {
    "date": "2026-12-24",
    "video_id": "4s85TRxwajs",
    "title": "Filtro de 2 Pasos Antes de Entrar en SPX",
    "instrument": "SPX",
    "hook_id": "spx_pairing",
    "summary_bullets": [
        "Nueve y treinta en punto: dos índices marcan compra y uno puede ser trampa.",
        "Espera el cierre de la vela y nunca operes contra la flecha.",
        "En la apertura de las 9:30, el ATM es una sola jugada: se arma y se deja.",
        "Un buen trader protege su capital primero. Primero va la disciplina.",
    ],
}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate Mercado 930 daily recap SEO pages")
    parser.add_argument("--from-meta", default=None)
    parser.add_argument("--date", default=None)
    parser.add_argument("--video-id", default=None)
    parser.add_argument("--title", default=None)
    parser.add_argument("--instrument", default="SPX")
    parser.add_argument("--hook-id", default="")
    parser.add_argument("--bullet", action="append", default=[])
    parser.add_argument("--seed-dec22", action="store_true")
    parser.add_argument("--seed-dec24", action="store_true")
    parser.add_argument("--site-root", default=None)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    recap_root = None
    sitemap_path = None
    if args.site_root:
        site = Path(args.site_root)
        recap_root = site / "es" / "recap"
        sitemap_path = site / "sitemap.xml"
    if args.seed_dec22:
        report = write_recap(DEC22_META, recap_root=recap_root, sitemap_path=sitemap_path)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    if args.seed_dec24:
        report = write_recap(DEC24_META, recap_root=recap_root, sitemap_path=sitemap_path)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    if args.from_meta:
        raw = json.loads(Path(args.from_meta).read_text(encoding="utf-8"))
        lang = str(raw.get("lang") or "es")
        payload = meta_from_short(raw, lang=lang)
        if not payload:
            print(json.dumps({"status": "skipped", "reason": skip_reason_from_short(raw, lang=lang)}, ensure_ascii=False))
            return 1
        report = write_recap(payload, recap_root=recap_root, sitemap_path=sitemap_path)
        report["status"] = "ok"
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    if not (args.date and args.video_id and args.title and args.bullet):
        print("need --from-meta, --seed-dec22, or --date --video-id --title --bullet", file=sys.stderr)
        return 2
    report = write_recap(
        {
            "date": args.date,
            "video_id": args.video_id,
            "title": args.title,
            "instrument": args.instrument,
            "hook_id": args.hook_id,
            "summary_bullets": args.bullet,
        },
        recap_root=recap_root,
        sitemap_path=sitemap_path,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
