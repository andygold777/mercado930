"""Tests for /aprende/ Spanish SEO blog generator and longform recap stub."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "automation"))

import blog_generator as bg  # noqa: E402
import longform_recap as lr  # noqa: E402


def test_aprende_articles_generated_and_compliant() -> None:
    specs = json.loads((ROOT / "automation" / "data" / "aprende_articles.json").read_text(encoding="utf-8"))
    assert len(specs) >= 3
    aprende_dir = ROOT / "site" / "aprende"
    assert (aprende_dir / "index.html").exists()

    sitemap = (ROOT / "site" / "sitemap.xml").read_text(encoding="utf-8")
    assert "https://andygold777.github.io/mercado930/aprende/" in sitemap

    for spec in specs:
        slug = spec["slug"]
        page = (aprende_dir / slug / "index.html").read_text(encoding="utf-8")
        assert f'rel="canonical" href="https://andygold777.github.io/mercado930/aprende/{slug}/"' in page
        assert '"@type": "Article"' in page
        assert '"@type": "FAQPage"' in page
        assert f"207-246-95-46.sslip.io/go/empieza?src=aprende" in page
        assert f"utm_content={slug}" in page
        assert bg.AFFILIATE_DISCLOSURE_ES in page
        assert page.count("Solo educativo.") == 1
        assert f"https://andygold777.github.io/mercado930/aprende/{slug}/" in sitemap


def test_longform_planner_selects_segments_with_zero_upload() -> None:
    sample_sentences = []
    t = 1000.0
    for block in range(5):
        for k in range(12):
            sample_sentences.append({
                "start": t,
                "end": t + 6.0,
                "text": "Watch SPX and NAS 100 candle close at 9:30 with 1% risk on demo before ATM confirm.",
            })
            t += 6.0
        t += 40.0
    plan = lr.plan_longform_segments(sample_sentences, video_id="vYl8RFfoIxo")
    assert plan["upload_enabled"] is False
    assert plan["higgsfield_credits"] == 0
    assert 3 <= plan["segment_count"] <= 6
    assert plan["total_duration_s"] >= 200.0
