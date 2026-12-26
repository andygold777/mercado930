#!/usr/bin/env python3
"""Unit tests for first-person storytelling angles, 3-question pre-publish gate, and outlier feedback loop."""
from __future__ import annotations

import io
import json
import sys
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REPO / "bot"))

import outlier_feedback as of  # noqa: E402
import shorts_engine as se  # noqa: E402
import thumbnail_composer as tc  # noqa: E402
import v9_highlights as v9  # noqa: E402
import weekly_digest as digest  # noqa: E402


class TestStorytellingAnglesAndCompliance:
    @pytest.mark.parametrize("angle", of.STORY_ANGLES)
    @pytest.mark.parametrize("lang", ("es", "en"))
    def test_story_angles_titles_hooks_and_headlines_are_compliant_and_pure(self, angle, lang):
        title = of.render_story_title(angle, lang, asset="SPX", seed="2026-12-26")
        hook = of.render_story_hook(angle, lang, asset="SPX")
        headline = of.story_thumbnail_headline(angle, lang)
        scene = of.story_preferred_scene(angle, lang)

        assert title
        assert hook
        assert headline
        assert 1 <= len(headline.split()) <= 4
        assert scene in tc.SCENES

        blob = f"{title} {hook} {headline}"
        ok, violations = v9.validate_honest_finance_copy(blob, lang)
        assert ok, f"Honesty violation for {angle}/{lang}: {violations}"

        low = blob.lower()
        for bad in ("guild", "quest", "raid", "gremio", "$100"):
            assert bad not in low

        if lang == "es":
            se.assert_no_english_leak(blob)
            assert "en bio" not in low
        else:
            assert "en el perfil" not in low
            assert "solo educativo" not in low

        # Thumbnail composer aligns directly with active story_angle
        assert tc.derive_headline(lang=lang, story_angle=angle) == headline
        assert tc.select_scene(story_angle=angle) == scene

    def test_youtube_snippet_uses_story_angle_for_es_and_en(self):
        yt_es = se.youtube_snippet(
            "es",
            "recap",
            {"title": "SPX + NAS100 Live Class", "url": "https://www.youtube.com/watch?v=Or3PKqruydQ"},
            story_angle="first_person_trap",
            seed="2026-12-26",
        )
        assert yt_es["title_format_id"] == "story:first_person_trap"
        assert "9:30" in yt_es["title"]
        assert se.DISCLAIMER_ES in yt_es["description"]
        assert "en bio" not in yt_es["description"].lower()
        se.assert_no_english_leak(yt_es["title"])

        yt_en = se.youtube_snippet(
            "en",
            "recap",
            {"title": "SPX + NAS100 Live Class", "url": "https://www.youtube.com/watch?v=Or3PKqruydQ"},
            story_angle="spx_vs_nas_clash",
            seed="2026-12-26",
        )
        assert yt_en["title_format_id"] == "story:spx_vs_nas_clash"
        assert "SPX" in yt_en["title"]
        assert se.DISCLAIMER_EN in yt_en["description"]


class TestPrepublishHypothesisGate:
    def test_build_prepublish_brief_for_all_angles(self):
        for angle in of.STORY_ANGLES:
            for lang in ("es", "en"):
                brief = of.build_prepublish_brief(
                    story_angle=angle,
                    lang=lang,
                    title=of.render_story_title(angle, lang),
                    thumbnail_headline=of.story_thumbnail_headline(angle, lang),
                    hook=of.render_story_hook(angle, lang),
                )
                assert set(brief.keys()) == {"audience", "click_reason", "retention_hook"}
                for val in brief.values():
                    assert len(val) >= of.MIN_BRIEF_FIELD_LEN

    @pytest.mark.parametrize(
        "bad_brief",
        [
            None,
            {},
            {"audience": "Traders NY 9:30", "click_reason": "Tensión real en 9:30"},
            {"audience": "   ", "click_reason": "Tensión real en 9:30", "retention_hook": "Bucle abierto claro"},
            {"audience": "corto", "click_reason": "Tensión real en 9:30", "retention_hook": "Bucle abierto claro"},
            {
                "audience": "Operadores de apertura NY 9:30",
                "click_reason": "Ganancias garantizadas en 10 minutos",
                "retention_hook": "Bucle abierto hasta el cierre educativo",
            },
            {
                "audience": "Operadores del gremio 9:30 NY",
                "click_reason": "Tensión real en apertura 9:30 NY",
                "retention_hook": "Bucle abierto hasta el cierre educativo",
            },
            {
                "audience": "Operadores de apertura NY 9:30",
                "click_reason": "Mira el enlace en bio ahora mismo",
                "retention_hook": "Bucle abierto hasta el cierre educativo",
            },
        ],
    )
    def test_validate_prepublish_brief_rejects_invalid_or_noncompliant(self, bad_brief):
        with pytest.raises(ValueError):
            of.validate_prepublish_brief(bad_brief, lang="es")

    def test_record_short_performance_persists_validated_entry(self, tmp_path):
        hist_path = tmp_path / "performance_history.json"
        brief = of.build_prepublish_brief(story_angle="what_if_1pct", lang="es")
        rec = of.record_short_performance(
            {
                "video_id": "vid_001",
                "lang": "es",
                "format": "reaction",
                "story_angle": "what_if_1pct",
                "thumbnail_scene": "split_1pct",
                "headline": "¿Y SI EL 1%?",
                "title": "¿Y si hoy arriesgas solo el 1% en SPX a las 9:30?",
                "prepublish_brief": brief,
                "published_at": "2026-12-26T16:00:00+00:00",
            },
            history_path=hist_path,
        )
        assert rec["video_id"] == "vid_001"
        loaded = of.load_performance_history(hist_path)
        assert len(loaded["videos"]) == 1
        assert loaded["videos"][0]["prepublish_brief"] == brief
        assert of.used_scenes_for_date(loaded, "2026-12-26") == ["split_1pct"]


class TestOutlierScoresAndAdaptiveSelection:
    def test_compute_outlier_scores_math_and_zero_guard(self):
        median, scored = of.compute_outlier_scores([
            {"video_id": "a", "views": 500},
            {"video_id": "b", "views": 1000},
            {"video_id": "c", "views": 3000},
            {"video_id": "d"},  # no views yet
        ])
        assert median == 1000.0
        by_id = {r["video_id"]: r for r in scored}
        assert by_id["a"]["outlier_score"] == pytest.approx(0.5)
        assert by_id["b"]["outlier_score"] == pytest.approx(1.0)
        assert by_id["c"]["outlier_score"] == pytest.approx(3.0)
        assert "outlier_score" not in by_id["d"]

        # Zero views guard
        med0, sc0 = of.compute_outlier_scores([{"video_id": "z1", "views": 0}, {"video_id": "z2", "views": 0}])
        assert med0 == 0.0
        assert sc0[0]["outlier_score"] == 1.0

    def test_choose_adaptive_variant_70_30_exploit_explore_and_non_repeat(self):
        history = {
            "videos": [
                {"video_id": "v1", "lang": "es", "format": "reaction", "story_angle": "first_person_trap", "thumbnail_scene": "caught_trap", "views": 5000},
                {"video_id": "v2", "lang": "es", "format": "reaction", "story_angle": "first_person_trap", "thumbnail_scene": "caught_trap", "views": 4200},
                {"video_id": "v3", "lang": "es", "format": "pure_zuri", "story_angle": "what_if_1pct", "thumbnail_scene": "split_1pct", "views": 900},
                {"video_id": "v4", "lang": "es", "format": "candle_breakdown", "story_angle": "ny_open_countdown", "thumbnail_scene": "nyse_930", "views": 700},
            ]
        }
        candidates = ("reaction", "pure_zuri", "candle_breakdown")
        picks = [
            of.choose_adaptive_variant(candidates, history, "format", seed=f"day-{i}", explore_rate=0.30, lang="es")
            for i in range(200)
        ]
        winner_ratio = picks.count("reaction") / len(picks)
        # 70% exploit + ~10% explore landing on winner => ~80% winner, ~20% non-winner exploration
        assert 0.65 <= winner_ratio <= 0.92
        assert len(set(picks)) == 3  # still explores all variants

        # Exclude enforces same-day non-repeat even for top-scoring scene
        scene_pick = of.choose_adaptive_variant(
            tc.SCENES,
            history,
            "thumbnail_scene",
            seed="exploit-seed",
            explore_rate=0.0,
            exclude=["caught_trap"],
            lang="es",
        )
        assert scene_pick != "caught_trap"
        assert scene_pick == "split_1pct"  # next highest outlier score

    def test_choose_adaptive_variant_falls_back_gracefully_without_stats(self):
        picks = {
            of.choose_adaptive_variant(of.STORY_ANGLES, {"videos": []}, "story_angle", seed=f"d-{i}")
            for i in range(40)
        }
        assert picks == set(of.STORY_ANGLES)


class TestYouTubeStatsRefresh:
    def test_refresh_youtube_stats_batches_50_and_updates_scores(self, tmp_path):
        hist_path = tmp_path / "performance_history.json"
        brief = of.build_prepublish_brief(story_angle="first_person_trap", lang="es")
        videos = [
            {
                "video_id": f"vid{i:03d}",
                "lang": "es",
                "format": "reaction",
                "story_angle": "first_person_trap",
                "thumbnail_scene": "caught_trap",
                "headline": "TRAMPA 9:30",
                "title": f"Short {i}",
                "prepublish_brief": brief,
                "published_at": "2026-12-26T16:00:00+00:00",
            }
            for i in range(55)
        ]
        of.save_performance_history({"videos": videos}, hist_path)

        seen_batches: list[list[str]] = []

        def fake_urlopen(req, timeout=15):
            assert req.get_header("Authorization") == "Bearer tok-xyz"
            assert "part=statistics%2Csnippet" in req.full_url
            qs = dict(part.split("=", 1) for part in req.full_url.split("?", 1)[1].split("&"))
            ids = qs["id"].split("%2C")
            seen_batches.append(ids)
            items = [
                {
                    "id": vid,
                    "statistics": {
                        "viewCount": str(1000 if vid != "vid000" else 5000),
                        "likeCount": "40",
                        "commentCount": "5",
                    },
                    "snippet": {"title": f"Title {vid}"},
                }
                for vid in ids
            ]
            resp = mock.MagicMock()
            resp.read.return_value = json.dumps({"items": items}).encode("utf-8")
            resp.__enter__.return_value = resp
            return resp

        res = of.refresh_youtube_stats(hist_path, "tok-xyz", opener=fake_urlopen)
        assert res["ok"] is True
        assert res["updated"] == 55
        assert res["median_views"] == 1000.0
        assert [len(b) for b in seen_batches] == [50, 5]

        loaded = of.load_performance_history(hist_path)
        v0 = next(v for v in loaded["videos"] if v["video_id"] == "vid000")
        assert v0["views"] == 5000
        assert v0["outlier_score"] == pytest.approx(5.0)

    def test_refresh_youtube_stats_nonfatal_without_token_or_on_http_error(self, tmp_path):
        hist_path = tmp_path / "performance_history.json"
        of.save_performance_history({"videos": [{"video_id": "v1"}]}, hist_path)

        no_tok = of.refresh_youtube_stats(hist_path, "")
        assert no_tok["ok"] is False
        assert no_tok["reason"] == "missing_access_token"

        err_503 = urllib.error.HTTPError(of.YT_VIDEOS_API_URL, 503, "Unavailable", {}, io.BytesIO(b"down"))
        bad_net = of.refresh_youtube_stats(hist_path, "tok-xyz", opener=mock.MagicMock(side_effect=err_503))
        assert bad_net["ok"] is False
        assert "youtube_api_error" in bad_net["reason"]


class TestWeeklyDigestOutlierSection:
    def test_weekly_digest_renders_outliers_when_stats_exist_and_omits_when_absent(self, tmp_path):
        click_report = {
            "ok": True,
            "available": True,
            "status": "ok",
            "days": 7,
            "total": 12,
            "by_slug": {"calc_es": 7, "vg": 5},
            "by_src": {"telegram": 12},
            "top_src": "telegram",
            "top_src_count": 12,
        }
        hook_report = {"available": True, "top_hook": "spx_pairing", "top_weight": 0.45}

        # Omitted gracefully when no stats
        text_no_outliers = digest.format_digest(click_report, hook_report, {"available": False})
        assert "Outliers de Shorts (YouTube)" not in text_no_outliers
        assert text_no_outliers.endswith("Solo educativo.")

        # Populated with >=3 scored Shorts
        perf_path = tmp_path / "performance_history.json"
        of.save_performance_history(
            {
                "videos": [
                    {"video_id": "v1", "lang": "es", "format": "reaction", "story_angle": "first_person_trap", "thumbnail_scene": "caught_trap", "views": 3600},
                    {"video_id": "v2", "lang": "es", "format": "pure_zuri", "story_angle": "what_if_1pct", "thumbnail_scene": "split_1pct", "views": 1200},
                    {"video_id": "v3", "lang": "es", "format": "candle_breakdown", "story_angle": "ny_open_countdown", "thumbnail_scene": "nyse_930", "views": 900},
                ]
            },
            perf_path,
        )
        outlier_summary = digest.load_outlier_summary(perf_path)
        assert outlier_summary["available"] is True
        assert outlier_summary["median_views"] == 1200
        assert outlier_summary["top_format"] == "reaction"
        assert outlier_summary["top_story_angle"] == "first_person_trap"
        assert outlier_summary["top_thumbnail_scene"] == "caught_trap"

        text_with_outliers = digest.format_digest(click_report, hook_report, outlier_summary)
        assert "Outliers de Shorts (YouTube):" in text_with_outliers
        assert "reaction / first_person_trap / caught_trap" in text_with_outliers
        assert "3.0x" in text_with_outliers
        assert "mediana 1200 vistas" in text_with_outliers
        assert text_with_outliers.endswith("Solo educativo.")
        lines = [ln for ln in text_with_outliers.splitlines() if ln.strip()]
        assert 5 <= len(lines) <= 8
