#!/usr/bin/env python3
"""Automated Spanish SEO blog generator for Mercado 930 (/aprende/).

Turns faithful lesson specs extracted from Coach Zuri live transcripts
(dumped via automation/multiclip_publish.py list-sessions --dump-dir)
into static HTML pages under site/aprende/<slug>/index.html, rebuilds
site/aprende/index.html, and updates site/sitemap.xml.

Compliance enforced on every generated page:
  - Spanish-only copy (no banned RPG words, no "en bio", no profit guarantees).
  - Exact affiliate disclosure and single "Solo educativo." disclaimer.
  - JSON-LD Article + FAQPage schema, canonical, OG/Twitter cards.
  - Internal link + tracked CTA to /empieza/ with utm_content=<slug>.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SITE_DIR = REPO_ROOT / "site"
APRENDE_DIR = SITE_DIR / "aprende"
SITEMAP_PATH = SITE_DIR / "sitemap.xml"
BASE_URL = "https://andygold777.github.io/mercado930"
TRACKER_EMPIEZA = "https://207-246-95-46.sslip.io/go/empieza"

AFFILIATE_DISCLOSURE_ES = (
    "Algunos enlaces son de afiliado y puedo recibir comisión sin costo extra para ti."
)
EDUCATIONAL_DISCLAIMER_ES = "Solo educativo."

_BANNED_RE = re.compile(
    r"\b(?:en\s+bio|guild|quest|raid|gremio|ganancias\s+garantizadas|"
    r"dinero\s+f[aá]cil|100%\s+seguro|sin\s+riesgo|stop\s+loss|pre-market)\b",
    re.IGNORECASE,
)


def validate_article_spec(spec: dict[str, Any]) -> None:
    required = (
        "slug",
        "title",
        "meta_description",
        "published_date",
        "video_id",
        "timestamp_s",
        "lesson_summary",
        "what_zuri_said",
        "chart_context",
        "takeaways",
        "faq",
    )
    for key in required:
        if not spec.get(key):
            raise ValueError(f"missing required field: {key}")
    if not re.fullmatch(r"[a-z0-9-]+", str(spec["slug"])):
        raise ValueError(f"invalid slug: {spec['slug']}")
    blob = " ".join(
        [
            str(spec["title"]),
            str(spec["meta_description"]),
            str(spec["lesson_summary"]),
            " ".join(str(x) for x in spec["what_zuri_said"]),
            str(spec["chart_context"]),
            " ".join(str(x) for x in spec["takeaways"]),
            " ".join(f"{q['q']} {q['a']}" for q in spec["faq"]),
        ]
    )
    bad = _BANNED_RE.search(blob)
    if bad:
        raise ValueError(f"banned wording in {spec['slug']}: {bad.group(0)}")


def render_article_html(spec: dict[str, Any]) -> str:
    validate_article_spec(spec)
    slug = str(spec["slug"])
    title = str(spec["title"])
    desc = str(spec["meta_description"])
    pub_date = str(spec["published_date"])
    vid = str(spec["video_id"])
    ts_s = int(spec["timestamp_s"])
    canonical = f"{BASE_URL}/aprende/{slug}/"
    yt_url = f"https://www.youtube.com/watch?v={vid}&t={ts_s}s"
    empieza_cta = (
        f"{TRACKER_EMPIEZA}?src=aprende&utm_source=site&utm_medium=blog"
        f"&utm_campaign=aprende_seo&utm_content={slug}"
    )

    article_ld = {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": title,
        "description": desc,
        "inLanguage": "es",
        "datePublished": pub_date,
        "dateModified": pub_date,
        "author": {"@type": "Person", "name": "Andrés Higuera"},
        "publisher": {"@type": "Organization", "name": "Mercado 930"},
        "mainEntityOfPage": canonical,
        "image": f"{BASE_URL}/assets/andres-vg.jpg",
    }
    faq_ld = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": item["q"],
                "acceptedAnswer": {"@type": "Answer", "text": item["a"]},
            }
            for item in spec["faq"]
        ],
    }

    zuri_paras = "\n".join(f"          <p>{html.escape(str(p))}</p>" for p in spec["what_zuri_said"])
    takeaways_li = "\n".join(f"          <li>{html.escape(str(t))}</li>" for t in spec["takeaways"])
    faq_blocks = "\n".join(
        f"""          <details class="faq-item">
            <summary>{html.escape(str(item['q']))}</summary>
            <p>{html.escape(str(item['a']))}</p>
          </details>"""
        for item in spec["faq"]
    )

    page = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)} · Aprende · Mercado 930</title>
  <meta name="description" content="{html.escape(desc)}">
  <meta name="robots" content="index,follow">
  <link rel="canonical" href="{canonical}">
  <meta property="og:type" content="article">
  <meta property="og:locale" content="es_ES">
  <meta property="og:site_name" content="Mercado 930">
  <meta property="og:title" content="{html.escape(title)}">
  <meta property="og:description" content="{html.escape(desc)}">
  <meta property="og:url" content="{canonical}">
  <meta property="og:image" content="{BASE_URL}/assets/andres-vg.jpg">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{html.escape(title)}">
  <meta name="twitter:description" content="{html.escape(desc)}">
  <meta name="twitter:image" content="{BASE_URL}/assets/andres-vg.jpg">
  <script type="application/ld+json">{json.dumps(article_ld, ensure_ascii=False)}</script>
  <script type="application/ld+json">{json.dumps(faq_ld, ensure_ascii=False)}</script>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Playfair+Display:wght@600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="../../assets/styles.css">
  <style>
    .article-wrap {{ max-width: 780px; margin: 0 auto; padding: 2rem 1.25rem 3rem; }}
    .article-kicker {{ font-size: 0.82rem; font-weight: 700; letter-spacing: 0.1em; text-transform: uppercase; color: var(--gold-dark); }}
    .article-wrap h1 {{ font-family: var(--font-display); font-size: clamp(1.75rem, 3.8vw, 2.45rem); line-height: 1.2; color: var(--navy); margin: 0.4rem 0 0.8rem; }}
    .article-meta {{ font-size: 0.9rem; color: var(--taupe); margin-bottom: 1.5rem; }}
    .article-box {{ background: var(--ivory); border: 1px solid var(--gold-hair); border-radius: 14px; padding: 1.35rem; margin: 1.35rem 0; }}
    .article-box h2 {{ font-family: var(--font-display); font-size: 1.3rem; color: var(--navy); margin: 0 0 0.65rem; }}
    .article-cta {{ background: linear-gradient(155deg, var(--navy) 0%, #152638 100%); color: var(--cream); border: 2px solid var(--gold); border-radius: 16px; padding: 1.5rem; margin: 2rem 0; }}
    .article-cta h2 {{ color: var(--ivory); margin: 0 0 0.5rem; font-family: var(--font-display); }}
    .article-cta p {{ color: #E2DACB; margin: 0 0 1rem; }}
    .article-cta a.cta-btn {{ display: inline-block; background: linear-gradient(135deg, var(--gold-bright), var(--gold)); color: var(--navy); font-weight: 800; padding: 0.8rem 1.35rem; border-radius: 10px; text-decoration: none; }}
    .faq-item {{ background: var(--ivory); border: 1px solid var(--gold-hair); border-radius: 10px; padding: 0.85rem 1rem; margin-bottom: 0.65rem; }}
    .faq-item summary {{ font-weight: 700; color: var(--navy); cursor: pointer; }}
    .faq-item p {{ margin: 0.6rem 0 0; color: var(--ink); }}
  </style>
</head>
<body>
  <header class="site">
    <div class="mast-rule" aria-hidden="true"></div>
    <div class="wrap nav">
      <a class="brand" href="../../es/index.html">
        <img src="../../assets/logo.jpg" alt="Escudo de Mercado 930" width="46" height="46">
        <span class="brand-lockup">
          <span class="brand-name">Mercado 930</span>
          <span class="brand-sub">Aprende · Apertura 9:30 NY</span>
        </span>
      </a>
      <div class="nav-end">
        <a class="btn primary compact" href="{empieza_cta}">Empieza en 3 pasos</a>
      </div>
    </div>
  </header>

  <main class="article-wrap">
    <nav aria-label="Ruta" style="font-size:0.88rem;margin-bottom:0.8rem;">
      <a href="../../es/index.html">Inicio</a> · <a href="../">Aprende</a>
    </nav>
    <span class="article-kicker">Lección de sesión en vivo · 9:30 NY</span>
    <h1>{html.escape(title)}</h1>
    <div class="article-meta">
      Publicado el {html.escape(pub_date)} · Fuente: sesión en vivo de Coach Zuri (<a href="{yt_url}" target="_blank" rel="noopener">ver momento exacto en YouTube</a>)
    </div>

    <div class="article-box">
      <h2>La lección concreta</h2>
      <p>{html.escape(str(spec["lesson_summary"]))}</p>
    </div>

    <section>
      <h2 style="font-family:var(--font-display);color:var(--navy);">Lo que dijo Coach Zuri en vivo</h2>
{zuri_paras}
    </section>

    <div class="article-box">
      <h2>Contexto de gráfico (SPX, NAS100 y US30)</h2>
      <p>{html.escape(str(spec["chart_context"]))}</p>
      <p style="margin-bottom:0;">Antes de calcular cualquier entrada, revisa tu riesgo en la <a href="../../es/calculadora/">calculadora gratuita del 1%</a>.</p>
    </div>

    <section>
      <h2 style="font-family:var(--font-display);color:var(--navy);">Cómo aplicarlo en tu próxima sesión</h2>
      <ul>
{takeaways_li}
      </ul>
    </section>

    <section style="margin-top:1.8rem;">
      <h2 style="font-family:var(--font-display);color:var(--navy);">Preguntas frecuentes</h2>
{faq_blocks}
    </section>

    <aside class="article-cta">
      <h2>¿Quieres seguir la ruta completa de 3 pasos?</h2>
      <p>Mira el en vivo diario de Coach Zuri a las 9:30 NY, abre tu cuenta en Crucial Markets (puedes practicar primero en demo), revisa VG Live / SiFi y calcula tu 1% antes de entrar.</p>
      <a class="cta-btn" href="{empieza_cta}">Ir a la guía de 3 pasos (/empieza)</a>
    </aside>

    <p style="font-size:0.9rem;color:var(--taupe);">
      Más notas de sesión en <a href="../">el archivo Aprende</a> y la <a href="../../empieza/">guía de inicio en 3 pasos</a>.
    </p>
  </main>

  <footer class="site">
    <div class="wrap">
      <div class="disclaimer">
        <p><strong>Aviso de afiliado:</strong> {AFFILIATE_DISCLOSURE_ES} Sitio independiente; no es el sitio oficial de Vector Games ni de Crucial Markets.</p>
        <p><strong>Advertencia de riesgo:</strong> Operar índices y CFDs conlleva alto riesgo de pérdida de capital. Los resultados pasados no garantizan resultados futuros. {EDUCATIONAL_DISCLAIMER_ES}</p>
      </div>
    </div>
  </footer>
</body>
</html>
"""
    if page.count(EDUCATIONAL_DISCLAIMER_ES) != 1:
        raise ValueError(f"Article {slug} must contain exactly one Solo educativo. disclaimer")
    return page


def render_index_html(specs: list[dict[str, Any]]) -> str:
    canonical = f"{BASE_URL}/aprende/"
    empieza_cta = (
        f"{TRACKER_EMPIEZA}?src=aprende&utm_source=site&utm_medium=blog"
        "&utm_campaign=aprende_seo&utm_content=aprende_index"
    )
    cards = []
    for s in specs:
        slug = str(s["slug"])
        cards.append(
            f"""        <article class="step-card" style="background:var(--ivory);border:1px solid var(--gold-hair);border-radius:14px;padding:1.35rem;">
          <div style="font-size:0.82rem;color:var(--taupe);margin-bottom:0.35rem;">{html.escape(str(s['published_date']))} · Sesión de Coach Zuri</div>
          <h2 style="font-family:var(--font-display);font-size:1.32rem;margin:0 0 0.5rem;"><a href="./{slug}/" style="color:var(--navy);text-decoration:none;">{html.escape(str(s['title']))}</a></h2>
          <p style="margin:0 0 0.9rem;color:var(--ink);">{html.escape(str(s['meta_description']))}</p>
          <a href="./{slug}/" style="font-weight:700;color:var(--emerald);text-decoration:none;">Leer lección completa →</a>
        </article>"""
        )
    cards_html = "\n".join(cards)
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Aprende · Notas de sesiones en vivo de Coach Zuri · Mercado 930</title>
  <meta name="description" content="Lecciones reales en español extraídas de las sesiones en vivo de las 9:30 NY con Coach Zuri: paciencia, confirmación en SPX, NAS100, US30 y gestión del 1%.">
  <meta name="robots" content="index,follow">
  <link rel="canonical" href="{canonical}">
  <meta property="og:type" content="website">
  <meta property="og:locale" content="es_ES">
  <meta property="og:site_name" content="Mercado 930">
  <meta property="og:title" content="Aprende · Notas de sesiones en vivo 9:30 NY · Mercado 930">
  <meta property="og:description" content="Artículos prácticos en español basados en sesiones reales de Coach Zuri sobre paciencia, confirmación y control del riesgo al 1%.">
  <meta property="og:url" content="{canonical}">
  <meta property="og:image" content="{BASE_URL}/assets/andres-vg.jpg">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="Aprende · Notas de sesiones en vivo 9:30 NY · Mercado 930">
  <meta name="twitter:description" content="Lecciones reales de la apertura 9:30 NY en SPX, NAS100 y US30.">
  <meta name="twitter:image" content="{BASE_URL}/assets/andres-vg.jpg">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Playfair+Display:wght@600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="../assets/styles.css">
</head>
<body>
  <header class="site">
    <div class="mast-rule" aria-hidden="true"></div>
    <div class="wrap nav">
      <a class="brand" href="../es/index.html">
        <img src="../assets/logo.jpg" alt="Escudo de Mercado 930" width="46" height="46">
        <span class="brand-lockup">
          <span class="brand-name">Mercado 930</span>
          <span class="brand-sub">Aprende · Notas 9:30 NY</span>
        </span>
      </a>
      <div class="nav-end">
        <a class="btn primary compact" href="{empieza_cta}">Empieza en 3 pasos</a>
      </div>
    </div>
  </header>

  <main class="wrap" style="padding:2rem 1.25rem 3rem;max-width:960px;">
    <h1 style="font-family:var(--font-display);font-size:clamp(1.85rem,4vw,2.6rem);color:var(--navy);margin:0 0 0.5rem;">Aprende de las sesiones en vivo de las 9:30 NY</h1>
    <p style="color:var(--ink);max-width:65ch;margin:0 0 1.6rem;">
      Cada nota resume una lección real de las transmisiones de Coach Zuri (@vectorgames_) sobre SPX, NAS100, US30 y gestión de riesgo del 1%, sin promesas ni relleno.
    </p>
    <div style="display:grid;gap:1.1rem;">
{cards_html}
    </div>
  </main>

  <footer class="site">
    <div class="wrap">
      <div class="disclaimer">
        <p><strong>Aviso de afiliado:</strong> {AFFILIATE_DISCLOSURE_ES}</p>
        <p><strong>Advertencia de riesgo:</strong> Operar índices y CFDs implica riesgo alto de pérdida de capital. {EDUCATIONAL_DISCLAIMER_ES}</p>
      </div>
    </div>
  </footer>
</body>
</html>
"""


def update_sitemap(slugs: list[str], *, sitemap_path: Path = SITEMAP_PATH, today: str | None = None) -> None:
    stamp = today or dt.date.today().isoformat()
    xml = sitemap_path.read_text(encoding="utf-8")
    urls = [f"{BASE_URL}/aprende/"] + [f"{BASE_URL}/aprende/{s}/" for s in slugs]
    additions = []
    for u in urls:
        if f"<loc>{u}</loc>" not in xml:
            prio = "0.85" if u.endswith("/aprende/") else "0.80"
            additions.append(
                f"  <url>\n    <loc>{u}</loc>\n    <lastmod>{stamp}</lastmod>\n"
                f"    <changefreq>weekly</changefreq>\n    <priority>{prio}</priority>\n  </url>\n"
            )
    if additions:
        xml = xml.replace("</urlset>", "".join(additions) + "</urlset>")
        sitemap_path.write_text(xml, encoding="utf-8")


def generate_blog(
    specs: list[dict[str, Any]],
    *,
    aprende_dir: Path = APRENDE_DIR,
    sitemap_path: Path = SITEMAP_PATH,
) -> list[Path]:
    aprende_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    slugs: list[str] = []
    for spec in specs:
        slug = str(spec["slug"])
        out_dir = aprende_dir / slug
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "index.html"
        out_file.write_text(render_article_html(spec), encoding="utf-8")
        written.append(out_file)
        slugs.append(slug)
    index_file = aprende_dir / "index.html"
    index_file.write_text(render_index_html(specs), encoding="utf-8")
    written.append(index_file)
    update_sitemap(slugs, sitemap_path=sitemap_path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate /aprende/ Spanish SEO blog pages")
    parser.add_argument(
        "--input",
        default=str(REPO_ROOT / "automation" / "data" / "aprende_articles.json"),
        help="Path to JSON list of faithful Coach Zuri lesson specs",
    )
    args = parser.parse_args(argv)
    specs = json.loads(Path(args.input).read_text(encoding="utf-8"))
    written = generate_blog(specs)
    for p in written:
        print(f"wrote {p.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
