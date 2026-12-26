#!/usr/bin/env python3
"""Unit tests for Title <-> Thumbnail Continuation Rule and Unique Per-Video Descriptions."""
from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import outlier_feedback as of  # noqa: E402
import shorts_engine as se  # noqa: E402
import thumbnail_composer as tc  # noqa: E402
import v9_highlights as v9  # noqa: E402

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_BANNED_TERMS = ("guild", "quest", "raid", "gremio", "$100", "guaranteed profit", "ganancias garantizadas")
_SPANISH_LEAKS_IN_EN = ("en el perfil", "solo educativo", "apertura de nueva york", "en este video", "cuéntame abajo")


def _sentence_count(text: str) -> int:
    parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split((text or "").strip()) if p.strip()]
    return len(parts)


class TestTitleThumbnailContinuationRule:
    @pytest.mark.parametrize("angle", of.STORY_ANGLES)
    @pytest.mark.parametrize("lang", ("es", "en"))
    def test_every_story_angle_pair_is_non_duplicating_and_compliant(self, angle, lang):
        spec = of.get_story_angle_spec(angle, lang)
        hook = of.render_story_hook(angle, lang, asset="SPX")
        for tpl in spec["title_templates"]:
            title = tpl.format(asset="SPX")
            headline = tc.derive_headline(title=title, lang=lang, story_angle=angle)
            assert 2 <= len(headline.split()) <= 4, f"Expected 2-4 words, got {headline!r}"
            assert not tc.is_duplicate_thumbnail_text(headline, title, lang), (
                f"Headline {headline!r} duplicated title {title!r} for {angle}/{lang}"
            )
            assert tc.title_headline_overlap_ratio(title, headline, lang) < 0.4

            blob = f"{title} {headline} {hook}"
            ok, violations = v9.validate_honest_finance_copy(blob, lang)
            assert ok, f"Honesty violation for {angle}/{lang}: {violations}"
            low = blob.lower()
            for bad in _BANNED_TERMS:
                assert bad not in low
            if lang == "es":
                se.assert_no_english_leak(blob)
                assert "en bio" not in low
            else:
                for leak in _SPANISH_LEAKS_IN_EN:
                    assert leak not in low

    def test_is_duplicate_detects_substring_and_token_overlap(self):
        # ES verbatim / high overlap
        assert tc.is_duplicate_thumbnail_text("TRAMPA 9:30", "Entras en SPX a las 9:30 y caes en esta trampa", "es")
        assert tc.is_duplicate_thumbnail_text("REGLA DEL 1%", "La regla del 1% en tu cuenta SPX", "es")
        assert not tc.is_duplicate_thumbnail_text("ESPERA EL CIERRE", "Entras en SPX a las 9:30 y caes en esta trampa", "es")

        # EN verbatim / high overlap
        assert tc.is_duplicate_thumbnail_text("9:30 TRAP", "The 9:30 AM Liquidity Trap on SPX", "en")
        assert tc.is_duplicate_thumbnail_text("ONLY 1%?", "What If You Only Risk 1% on SPX?", "en")
        assert not tc.is_duplicate_thumbnail_text("WAIT FOR CLOSE", "You Enter SPX at 9:30 AM and Get Wicked Out", "en")

    def test_ensure_non_duplicate_swaps_duplicate_and_preserves_continuation(self):
        # Duplicate ES headline -> replaced with clean ES continuation
        title_es = "La trampa de liquidez de las 9:30 AM NY en SPX"
        fixed_es = tc.ensure_non_duplicate_thumbnail_text("TRAMPA 9:30", title_es, lang="es")
        assert fixed_es != "TRAMPA 9:30"
        assert not tc.is_duplicate_thumbnail_text(fixed_es, title_es, "es")
        se.assert_no_english_leak(fixed_es)

        # Already complementary ES headline -> preserved
        kept_es = tc.ensure_non_duplicate_thumbnail_text("ESPERA EL CIERRE", title_es, lang="es")
        assert kept_es == "ESPERA EL CIERRE"

        # Duplicate EN headline -> replaced with clean EN continuation
        title_en = "Why Trading SPX Alone Against NAS100 Hurts Your Entries"
        fixed_en = tc.ensure_non_duplicate_thumbnail_text("SPX ALONE?", title_en, lang="en")
        assert fixed_en != "SPX ALONE?"
        assert not tc.is_duplicate_thumbnail_text(fixed_en, title_en, "en")
        for leak in _SPANISH_LEAKS_IN_EN:
            assert leak not in fixed_en.lower()

        # Already complementary EN headline -> preserved
        kept_en = tc.ensure_non_duplicate_thumbnail_text("ONE IS LYING", title_en, lang="en")
        assert kept_en == "ONE IS LYING"

    def test_compose_short_thumbnail_enforces_continuation_when_enabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_es = Path(tmp) / "thumb_es.jpg"
            res_es = tc.compose_short_thumbnail(
                out_es,
                title="La trampa de liquidez de las 9:30 AM NY",
                lang="es",
                date_str="2026-12-26",
                slot="morning",
                enforce_continuation=True,
            )
            assert out_es.exists()
            assert not tc.is_duplicate_thumbnail_text(
                res_es["thumbnail_headline"],
                "La trampa de liquidez de las 9:30 AM NY",
                "es",
            )
            se.assert_no_english_leak(res_es["thumbnail_headline"])

            out_en = Path(tmp) / "thumb_en.jpg"
            res_en = tc.compose_short_thumbnail(
                out_en,
                title="The 1% Risk Rule Before the 9:30 AM Open",
                lang="en",
                date_str="2026-12-26",
                slot="morning",
                enforce_continuation=True,
            )
            assert out_en.exists()
            assert not tc.is_duplicate_thumbnail_text(
                res_en["thumbnail_headline"],
                "The 1% Risk Rule Before the 9:30 AM Open",
                "en",
            )


class TestUniquePerVideoDescriptions:
    @pytest.mark.parametrize("lang", ("es", "en"))
    def test_two_specific_sentences_and_distinct_across_angles(self, lang):
        leads: list[str] = []
        disc = se.DISCLAIMER_ES if lang == "es" else se.DISCLAIMER_EN
        for angle in of.STORY_ANGLES:
            yt = se.youtube_snippet(
                lang,
                "recap",
                {"title": "SPX + NAS100 Live Class", "url": "https://www.youtube.com/watch?v=Or3PKqruydQ"},
                asset="SPX",
                topic="spx_pairing",
                story_angle=angle,
                format_used="candle_breakdown",
                session="morning",
                seed=f"2026-12-26|{angle}|{lang}",
            )
            lead = yt["unique_description_lead"]
            desc = yt["description"]
            assert lead in desc
            assert _sentence_count(lead) == 2, f"Expected 2 sentences for {angle}/{lang}, got: {lead!r}"
            assert desc.count(disc) == 1

            ok, violations = v9.validate_honest_finance_copy(lead, lang)
            assert ok, f"Honesty violation in description lead: {violations}"
            low = lead.lower()
            for bad in _BANNED_TERMS:
                assert bad not in low
            if lang == "es":
                se.assert_no_english_leak(lead)
                assert "en bio" not in desc.lower()
            else:
                for leak in _SPANISH_LEAKS_IN_EN:
                    assert leak not in desc.lower()
            leads.append(lead)

        # All 4 angles must produce genuinely distinct 2-sentence leads
        assert len(set(leads)) == len(of.STORY_ANGLES)

    @pytest.mark.parametrize("lang", ("es", "en"))
    def test_descriptions_vary_across_topics_and_sessions(self, lang):
        topic_leads = {
            se.build_unique_video_description_lead(
                lang,
                mode="recap",
                asset="SPX",
                topic=topic,
                session="morning",
            )
            for topic in ("spx_pairing", "atm_pullback", "risk_1pct", "liquidity_trap", "candle_confirmation")
        }
        assert len(topic_leads) == 5
        for lead in topic_leads:
            assert _sentence_count(lead) == 2
            if lang == "es":
                se.assert_no_english_leak(lead)
            else:
                for leak in _SPANISH_LEAKS_IN_EN:
                    assert leak not in lead.lower()

        session_leads = {
            se.build_unique_video_description_lead(
                lang,
                mode="recap",
                asset="NAS100",
                topic="risk_1pct",
                story_angle="what_if_1pct",
                session=sess,
            )
            for sess in ("morning", "noon", "evening")
        }
        assert len(session_leads) == 3
