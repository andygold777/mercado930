#!/usr/bin/env python3
"""Unit tests for v9 Shorts engine: 12 hook archetypes, anti-repeat ledger,
highlight scoring/dedup, B-roll bank rotation, and smart panel cropping.
"""
from __future__ import annotations

import re
import urllib.parse
import tempfile
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import v9_highlights as v9
import shorts_engine as se

BANNED_RPG_RE = re.compile(r"\b(guild|quest|raid|gremio)\b", re.IGNORECASE)


class V9HooksAndLedgerTests(unittest.TestCase):
    def test_twelve_distinct_hook_archetypes_clean_en_and_es(self):
        self.assertEqual(len(v9.HOOK_ARCHETYPES), 12)
        ids = [h["id"] for h in v9.HOOK_ARCHETYPES]
        self.assertEqual(len(set(ids)), 12)
        for arch in v9.HOOK_ARCHETYPES:
            for lang in ("en", "es"):
                copy = v9.render_hook_copy(arch, lang=lang, asset="SPX")
                flat = " ".join(r["t"] for row in copy["lines"] for r in row) + " " + copy["voice_text"]
                self.assertFalse(BANNED_RPG_RE.search(flat), f"RPG word leaked in {arch['id']} ({lang})")
                self.assertNotIn("If you don't wait for the candle close, that arrow takes you out", copy["voice_text"])
                if lang == "es":
                    se.assert_no_english_leak(copy["voice_text"])

    def test_hook_rotation_avoids_repeats_across_ten_runs(self):
        ledger = v9.load_ledger(Path("/nonexistent/ledger.json"))
        seen = []
        for day in range(10):
            arch = v9.select_hook_archetype(f"2026-12-{day+1:02d}|seed", ledger=ledger)
            self.assertNotIn(arch["id"], seen, f"Repeated hook {arch['id']} within 10-day window")
            seen.append(arch["id"])
            ledger = v9.record_run_in_ledger(
                ledger,
                video_id="Or3PKqruydQ",
                segments=[(100.0 + day * 100, 145.0 + day * 100, "spx_pairing")],
                hook_id=arch["id"],
                hook_visual="hf_ny_open_wallstreet.mp4",
                broll_names=["hf_trader_charts_focus.mp4"],
            )
        self.assertEqual(len(set(seen)), 10)

    def test_broll_and_hook_visual_never_repeat_back_to_back(self):
        pool = [Path(f"/tmp/{name}") for name in v9.HF_BROLL_NAMES]
        ledger = v9.load_ledger(Path("/nonexistent/ledger.json"))
        prev_visual = None
        for i in range(6):
            picked = v9.pick_non_repeating_brolls(
                pool, 1, f"seed-{i}", ledger=ledger, ledger_key="used_hook_visuals"
            )[0]
            if prev_visual is not None:
                self.assertNotEqual(picked.name, prev_visual)
            prev_visual = picked.name
            ledger["used_hook_visuals"].append(picked.name)

    def test_ledger_persistence_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "v9_history.json"
            ledger = v9.load_ledger(lp)
            updated = v9.record_run_in_ledger(
                ledger,
                video_id="Or3PKqruydQ",
                segments=[(2460.0, 2505.0, "spx_pairing")],
                hook_id="mistake_callout",
                hook_visual="hf_ny_open_wallstreet.mp4",
                broll_names=["hf_trader_charts_focus.mp4", "hf_watch_930_discipline.mp4"],
            )
            v9.save_ledger(updated, lp)
            reloaded = v9.load_ledger(lp)
            self.assertEqual(reloaded["used_hooks"], ["mistake_callout"])
            self.assertTrue(v9.segment_already_used("Or3PKqruydQ", 2465.0, 2500.0, reloaded))
            self.assertFalse(v9.segment_already_used("Or3PKqruydQ", 2300.0, 2345.0, reloaded))

    def test_highlight_scoring_and_segment_exclusion(self):
        cues = [
            {"start": 80.0, "end": 95.0, "text": "Welcome everyone to the stream let us say hello"},
            {"start": 200.0, "end": 220.0, "text": "Why did you take SPX? Because I like playing SPX paired with US30 and NAS100 for higher accuracy on ATM buy and VG buy"},
            {"start": 320.0, "end": 345.0, "text": "We have a possible sell on NAS100. Watch for the pullback because ATM is a bigger range so do not risk an arm and a leg"},
        ]
        hits = v9.score_highlight_windows(cues, video_id="vid1", window_s=40.0, step_s=10.0)
        self.assertGreaterEqual(len(hits), 2)
        self.assertEqual(hits[0]["topic"], "spx_pairing")
        # Exclude the first segment via ledger and verify second becomes top
        ledger = {"used_segments": [{"video_id": "vid1", "start_s": hits[0]["start_s"], "end_s": hits[0]["end_s"]}]}
        hits2 = v9.score_highlight_windows(cues, video_id="vid1", ledger=ledger, window_s=40.0, step_s=10.0)
        self.assertTrue(all(h["topic"] != "spx_pairing" for h in hits2))
        self.assertEqual(hits2[0]["topic"], "atm_range_pullback")

    def test_panel_crop_boxes_even_and_in_bounds(self):
        for name in v9.CHART_PANEL_BOXES:
            left, top, cw, ch = v9.panel_crop_box(1920, 1080, name)
            self.assertEqual(left % 2, 0)
            self.assertEqual(top % 2, 0)
            self.assertEqual(cw % 2, 0)
            self.assertEqual(ch % 2, 0)
            self.assertGreaterEqual(left, 0)
            self.assertGreaterEqual(top, 0)
            self.assertLessEqual(left + cw, 1920)
            self.assertLessEqual(top + ch, 1080)


    def test_acronym_protection_and_power_words(self):
        words = [
            (0.0, 0.2, "Look"), (0.2, 0.4, "at"),
            (0.4, 0.6, "S"), (0.6, 0.8, "P"), (0.8, 1.0, "X"),
            (1.0, 1.2, "with"),
            (1.2, 1.4, "U"), (1.4, 1.6, "S"), (1.6, 1.9, "thirty"),
            (1.9, 2.1, "and"),
            (2.1, 2.3, "Nas"), (2.3, 2.5, "one"), (2.5, 2.8, "hundred."),
            (2.9, 3.1, "Wait"), (3.1, 3.3, "on"),
            (3.3, 3.5, "A"), (3.5, 3.7, "T"), (3.7, 3.9, "M"),
            (3.9, 4.1, "or"), (4.1, 4.3, "V"), (4.3, 4.5, "G"),
            (4.5, 4.7, "at"), (4.7, 4.9, "one"), (4.9, 5.2, "percent"),
            (5.2, 5.4, "risk."),
        ]
        norm = v9.normalize_caption_words(words)
        tokens = [w for _, _, w in norm]
        self.assertIn("SPX", tokens)
        self.assertIn("US30", tokens)
        self.assertIn("NAS100.", tokens)
        self.assertIn("ATM", tokens)
        self.assertIn("VG", tokens)
        self.assertIn("1%", tokens)
        # Ensure none of the split letters remain
        for bad in ("S", "P", "X", "A", "T", "M", "V", "G"):
            self.assertNotIn(bad, tokens)
        # Power-word color classification
        self.assertEqual(v9.classify_power_word("STOP"), "gold")
        self.assertEqual(v9.classify_power_word("1%"), "gold")
        self.assertEqual(v9.classify_power_word("risk."), "gold")
        self.assertEqual(v9.classify_power_word("SPX"), "emerald")
        self.assertEqual(v9.classify_power_word("pullback,"), "emerald")
        self.assertIsNone(v9.classify_power_word("today"))

    def test_v9_ass_uses_protected_acronyms_and_ui_safe_coords(self):
        import v9_renderer as vr
        with tempfile.TemporaryDirectory() as td:
            ass_p = Path(td) / "cap.ass"
            words = [
                (0.1, 0.3, "Pair"), (0.3, 0.5, "A"), (0.5, 0.7, "T"), (0.7, 0.9, "M"),
                (0.9, 1.1, "with"), (1.1, 1.3, "S"), (1.3, 1.5, "P"), (1.5, 1.7, "X"),
                (1.7, 2.0, "pullback."),
            ]
            vr.build_v9_ass(ass_p, words, 4.0)
            txt = ass_p.read_text(encoding="utf-8")
            self.assertIn("ATM", txt)
            self.assertIn("SPX", txt)
            self.assertNotIn(" A T M ", txt)
            self.assertIn(f"\\pos({vr.SAFE_CX},1445)", txt)
            self.assertIn("&H005EC522&", txt)  # emerald power word

    def test_one_and_one_format_alternation_and_episodes(self):
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "v9_history.json"
            ledger = v9.load_ledger(lp)
            self.assertEqual(v9.select_v9_format("auto", ledger), "v9_faceless")
            self.assertEqual(v9.select_v9_format("avatar", ledger), "v9_avatar")
            self.assertEqual(v9.next_episode_number(ledger), 1)
            self.assertEqual(v9.series_tag("en", 1), "NY OPEN PLAYBOOK · #01")
            self.assertEqual(v9.series_tag("es", 2), "APERTURA NY · #02")

            # Record day 1 (faceless) -> day 2 auto must pick avatar
            l1 = v9.record_run_in_ledger(
                ledger, video_id="v1", segments=[(10.0, 40.0, "spx_pairing")],
                hook_id="mistake_callout", hook_visual="hf_ny_open_wallstreet.mp4",
                broll_names=["hf_trader_charts_focus.mp4"],
                format_used="v9_faceless", episode_number=1,
            )
            v9.save_ledger(l1, lp)
            reloaded = v9.load_ledger(lp)
            self.assertEqual(reloaded["last_format"], "v9_faceless")
            self.assertEqual(reloaded["episode_number"], 1)
            self.assertEqual(v9.select_v9_format("auto", reloaded), "v9_avatar")
            self.assertEqual(v9.next_episode_number(reloaded), 2)

            # Record day 2 (avatar) -> day 3 auto must pick faceless
            l2 = v9.record_run_in_ledger(
                reloaded, video_id="v2", segments=[(50.0, 80.0, "atm_range_pullback")],
                hook_id="myth_vs_reality", hook_visual="loop_hook.mp4",
                broll_names=["loop_analytical.mp4"],
                format_used="v9_avatar", episode_number=2,
            )
            v9.save_ledger(l2, lp)
            reloaded2 = v9.load_ledger(lp)
            self.assertEqual(v9.select_v9_format("auto", reloaded2), "v9_faceless")

    def test_tight_script_duration_bounds(self):
        import v9_renderer as vr
        for topic, langs in vr.TOPIC_TEACHING_SCRIPTS.items():
            for lang, spec in langs.items():
                words = " ".join([spec["part_a"], spec["part_b"], spec["risk_beat"], spec["outro_voice"]]).split()
                # Tight ~35-38s pacing: body + outro should stay compact (~65-115 words)
                self.assertGreaterEqual(len(words), 55, f"{topic}/{lang} too short")
                self.assertLessEqual(len(words), 120, f"{topic}/{lang} too long for 35-38s pacing")

    def test_youtube_snippet_organized_links_and_single_disclaimer(self):
        import shorts_engine as se
        from brand import CALC_EN, CALC_ES, CRUCIAL, DISCLAIMER_EN, DISCLAIMER_ES, WHOP
        for lang, calc, disc in (("en", CALC_EN, DISCLAIMER_EN), ("es", CALC_ES, DISCLAIMER_ES)):
            yt = se.youtube_snippet(lang, "recap", {"title": "SPX + NAS100", "url": "https://www.youtube.com/watch?v=Or3PKqruydQ"})
            desc = yt["description"]
            # Above-the-fold CTA: tracked calculator + Telegram on the first two lines
            lines = [line for line in desc.splitlines() if line.strip()]
            calc_slug = "calc_en" if lang == "en" else "calc_es"
            self.assertIn(f"https://207-246-95-46.sslip.io/go/{calc_slug}?", lines[0])
            self.assertIn("utm_source=youtube_shorts", lines[0])
            self.assertIn("https://207-246-95-46.sslip.io/go/tg?", lines[1])
            self.assertIn("@mercado930", lines[1])
            self.assertIn("https://207-246-95-46.sslip.io/go/vg?", lines[2])
            self.assertIn("https://207-246-95-46.sslip.io/go/cm?", lines[3])
            self.assertIn("https://www.youtube.com/watch?v=Or3PKqruydQ", desc)
            # Single non-duplicated disclaimer
            self.assertEqual(desc.count(disc), 1)
            self.assertNotIn("No es consejo financiero. No es consejo financiero", desc)
            # Comment-trigger question & pinned comment present
            self.assertIn("?", desc)
            self.assertIn(calc, yt["pinned_comment"])
            self.assertIn(WHOP, yt["pinned_comment"])
            self.assertIn(CRUCIAL, yt["pinned_comment"])




class V10AntiDemonetizationTests(unittest.TestCase):
    def test_ten_distinct_rotating_youtube_title_formats_en_and_es(self):
        self.assertEqual(len(v9.TITLE_FORMATS_EN), 10)
        self.assertEqual(len(v9.TITLE_FORMATS_ES), 10)
        self.assertEqual(len({f["id"] for f in v9.TITLE_FORMATS_EN}), 10)
        self.assertEqual(len({f["id"] for f in v9.TITLE_FORMATS_ES}), 10)

        for lang in ("en", "es"):
            ledger = v9.load_ledger(Path("/nonexistent/ledger.json"))
            seen_ids = []
            seen_titles = []
            for day in range(8):
                title, fmt_id = v9.render_youtube_title(
                    lang,
                    asset="SPX",
                    topic="spx_pairing",
                    episode_number=day + 1,
                    seed=f"2026-12-{day+1:02d}|{lang}",
                    ledger=ledger,
                )
                self.assertNotIn(fmt_id, seen_ids, f"Repeated title format {fmt_id} in 8-day window ({lang})")
                self.assertNotIn("Coach Zuri #Shorts", title)
                self.assertLessEqual(len(title), 100)
                ok, violations = v9.validate_honest_finance_copy(title, lang)
                self.assertTrue(ok, f"Title failed honesty check: {violations}")
                if lang == "es":
                    se.assert_no_english_leak(title)
                seen_ids.append(fmt_id)
                seen_titles.append(title)
                ledger = v9.record_run_in_ledger(
                    ledger,
                    video_id="Or3PKqruydQ",
                    segments=[(100.0 + day * 100, 145.0 + day * 100, "spx_pairing")],
                    hook_id="mistake_callout",
                    hook_visual="hf_ny_open_wallstreet.mp4",
                    broll_names=["hf_trader_charts_focus.mp4"],
                    title_format_id=fmt_id,
                    topic="spx_pairing",
                )
            self.assertEqual(len(set(seen_ids)), 8)
            self.assertEqual(len(set(seen_titles)), 8)

    def test_topic_cooldown_and_ledger_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "v9_history.json"
            ledger = v9.load_ledger(lp)
            ledger = v9.record_run_in_ledger(
                ledger,
                video_id="Or3PKqruydQ",
                segments=[(200.0, 245.0, "spx_pairing")],
                hook_id="mistake_callout",
                hook_visual="hf_ny_open_wallstreet.mp4",
                broll_names=["hf_trader_charts_focus.mp4"],
                title_format_id="direct_mistake",
                topic="spx_pairing",
            )
            v9.save_ledger(ledger, lp)
            reloaded = v9.load_ledger(lp)
            self.assertEqual(reloaded["used_title_formats"], ["direct_mistake"])
            self.assertEqual(reloaded["used_topics"], ["spx_pairing"])
            self.assertTrue(v9.topic_in_cooldown("spx_pairing", reloaded, cooldown_runs=3))
            self.assertFalse(v9.topic_in_cooldown("atm_range_pullback", reloaded, cooldown_runs=3))

            cands = [
                {"topic": "spx_pairing", "score": 30.0},
                {"topic": "atm_range_pullback", "score": 22.0},
            ]
            chosen = v9.select_fresh_topic_candidate(cands, reloaded, cooldown_runs=3)
            self.assertEqual(chosen["topic"], "atm_range_pullback")

            # After 3 other topics run, spx_pairing leaves cooldown
            for other in ("atm_range_pullback", "arrows_colors", "risk_slice"):
                reloaded["used_topics"].append(other)
            self.assertFalse(v9.topic_in_cooldown("spx_pairing", reloaded, cooldown_runs=3))

    def test_validate_honest_finance_copy(self):
        clean_en = "Pair SPX with NAS100 for higher accuracy and cap risk at 1%. Educational only."
        ok_en, viol_en = v9.validate_honest_finance_copy(clean_en, "en")
        self.assertTrue(ok_en)
        self.assertEqual(viol_en, [])

        clean_es = "Empareja SPX con NAS100, espera el retroceso y limita el riesgo al 1%. Contenido educativo."
        ok_es, viol_es = v9.validate_honest_finance_copy(clean_es, "es")
        self.assertTrue(ok_es)
        self.assertEqual(viol_es, [])

        for bad_text in (
            "Guaranteed 100% win rate on SPX every morning!",
            "Secret hack to double your account with zero risk",
            "Ganancias seguras y dinero fácil sin riesgo en trading",
        ):
            ok, viol = v9.validate_honest_finance_copy(bad_text)
            self.assertFalse(ok, f"Expected violation for: {bad_text}")
            self.assertGreaterEqual(len(viol), 1)


if __name__ == "__main__":
    unittest.main()


class UTMTaggingTests(unittest.TestCase):
    """UTM tagging applies ONLY to our own Calculator/Site links; affiliate links never change."""

    def _params(self, url):
        return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))

    def _own_links(self, text):
        return re.findall(r"https://andygold777\.github\.io/[^\s]+", text)

    def test_with_utm_preserves_query_and_fragment_and_guards_affiliates(self):
        from brand import WHOP, CRUCIAL
        tagged = se.with_utm(
            "https://andygold777.github.io/mercado930/es/calculadora/?ref=bio#top",
            source="youtube_shorts", medium="organic_short", campaign="ep03_spx_pairing", content="es_recap",
        )
        parts = urllib.parse.urlsplit(tagged)
        q = dict(urllib.parse.parse_qsl(parts.query))
        self.assertEqual(q["ref"], "bio")
        self.assertEqual(parts.fragment, "top")
        self.assertEqual(parts.path, "/mercado930/es/calculadora/")
        self.assertEqual(q["utm_source"], "youtube_shorts")
        self.assertEqual(q["utm_medium"], "organic_short")
        self.assertEqual(q["utm_campaign"], "ep03_spx_pairing")
        self.assertEqual(q["utm_content"], "es_recap")
        # Idempotent: re-tagging never duplicates params
        again = se.with_utm(tagged, source="tiktok", medium="organic_short", campaign="ep03_spx_pairing")
        self.assertEqual(again.count("utm_source="), 1)
        self.assertNotIn("utm_content", again)
        # Affiliate / external links are returned 100% untouched
        for ext in (WHOP, CRUCIAL, "https://www.youtube.com/watch?v=Or3PKqruydQ", "https://t.me/mercado930"):
            self.assertEqual(se.with_utm(ext, source="youtube_shorts", campaign="ep01_x"), ext)
        self.assertEqual(se.utm_campaign_for(1, "spx_pairing"), "ep01_spx_pairing")
        self.assertEqual(se.utm_campaign_for(12, "Retroceso ATM / Señal"), "ep12_retroceso_atm_senal")

    def test_youtube_description_and_pinned_comment_utm_only_on_own_links(self):
        from brand import CALC_EN, CALC_ES, SITE_EN, SITE_ES, WHOP, CRUCIAL
        for lang in ("en", "es"):
            calc = CALC_EN if lang == "en" else CALC_ES
            site = SITE_EN if lang == "en" else SITE_ES
            yt = se.youtube_snippet(
                lang, "recap", {"title": "SPX + NAS100", "url": "https://www.youtube.com/watch?v=Or3PKqruydQ"},
                topic="spx_pairing", episode_number=1,
            )
            self.assertIn(site + "?utm_source=", yt["description"])
            for text in (yt["description"], yt["pinned_comment"]):
                found = self._own_links(text)
                self.assertTrue(found)
                for url in found:
                    q = self._params(url)
                    self.assertEqual(q.get("utm_source"), "youtube_shorts", url)
                    self.assertEqual(q.get("utm_medium"), "organic_short", url)
                    self.assertEqual(q.get("utm_campaign"), "ep01_spx_pairing", url)
                    self.assertEqual(q.get("utm_content"), f"{lang}_recap", url)
                    self.assertTrue(url.startswith(calc + "?") or url.startswith(site + "?"), url)
                self.assertNotRegex(text, r"whop\.com[^\s]*utm_")
                self.assertNotRegex(text, r"crucialmarkets\.com[^\s]*utm_")
                self.assertNotRegex(text, r"youtube\.com[^\s]*utm_")
            self.assertIn("https://207-246-95-46.sslip.io/go/vg?", yt["description"])
            self.assertIn("https://207-246-95-46.sslip.io/go/cm?", yt["description"])

    def test_tiktok_caption_utm_on_calculator_only(self):
        from brand import CALC_EN, CALC_ES, WHOP, CRUCIAL
        for lang in ("en", "es"):
            calc = CALC_EN if lang == "en" else CALC_ES
            cap = se.tiktok_caption(lang, "recap", None, topic="atm_range_pullback", episode_number=4)
            found = self._own_links(cap)
            self.assertTrue(found)
            for url in found:
                q = self._params(url)
                self.assertTrue(url.startswith(calc + "?"), url)
                self.assertEqual(q.get("utm_source"), "tiktok", url)
                self.assertEqual(q.get("utm_medium"), "organic_short", url)
                self.assertEqual(q.get("utm_campaign"), "ep04_atm_range_pullback", url)
                self.assertEqual(q.get("utm_content"), f"{lang}_recap", url)
            self.assertNotIn(WHOP, cap.replace(WHOP, "", 0)) if WHOP in cap else None
            self.assertNotRegex(cap, r"whop\.com[^\s]*utm_")
            self.assertNotRegex(cap, r"crucialmarkets\.com[^\s]*utm_")
            self.assertNotRegex(cap, r"youtube\.com[^\s]*utm_")

    def test_spanish_series_badge_and_ui_labels_are_spanish(self):
        import v9_renderer as vr
        self.assertEqual(v9.series_tag("es", 1), "APERTURA NY · #01")
        for spec in vr.TOPIC_TEACHING_SCRIPTS.values():
            blob = " ".join([spec["es"]["outro_cta"], spec["es"]["outro_voice"]])
            self.assertNotIn("PLAYBOOK", blob.upper())
        for label in vr.UI_LABELS["es"].values():
            self.assertNotRegex(label, r"\b(LIVE|CLASS|CHART|FREE|TOOLS)\b")
        self.assertEqual(vr.UI_LABELS["es"]["cover_pill"], "CLASE EN VIVO · SPX")



class SpanishPhoneticTickerCaptionTests(unittest.TestCase):
    """Spanish TTS speaks tickers phonetically ('ese pe equis'); karaoke captions
    must still show crisp tickers with the merged timing span."""

    PHONETIC_LEAKS = ("ESE", "PE", "EQUIS", "X", "UESE", "U", "TREINTA", "NAS", "CIEN",
                      "NASDAQ", "TE", "EME", "A", "VE", "GE", "AS", "PI", "IQU", "EX")

    def _timed(self, tokens):
        return [(round(i * 0.2, 3), round(i * 0.2 + 0.18, 3), t) for i, t in enumerate(tokens)]

    def test_spanish_tts_speaks_clean_phonetic_tickers(self):
        self.assertEqual(
            se.sanitize_spanish_tts("Mira esta jugada en vivo del S P X en clase."),
            "Mira esta jugada en vivo del ese pe equis en clase.",
        )
        self.assertEqual(se.sanitize_spanish_tts("Deja de operar S P X solo."), "Deja de operar ese pe equis solo.")
        self.assertEqual(
            se.sanitize_spanish_tts("Solo, S P X alterna entre U S treinta y Nas cien."),
            "Solo, ese pe equis alterna entre u ese treinta y Nas cien.",
        )
        self.assertEqual(
            se.sanitize_spanish_tts("Empareja la señal A T M o V G en la misma dirección."),
            "Empareja la señal a te eme o ve ge en la misma dirección.",
        )
        self.assertEqual(se.sanitize_spanish_tts("venta ATM en NAS100 y US30"), "venta a te eme en NAS100 y u ese treinta")
        # Existing behaviour preserved
        self.assertEqual(se.sanitize_spanish_tts("La X amarilla"), "La equis amarilla")
        self.assertEqual(se.sanitize_spanish_tts("SPX500 y NAS100"), "SPX500 y NAS100")

    def test_phonetic_sequences_collapse_with_merged_timestamps(self):
        # (tokens, expected ticker, number of phonetic words merged)
        cases = [
            (["del", "ese", "pe", "equis", "en"], "SPX", 3),
            (["del", "ese", "pe", "X", "en"], "SPX", 3),
            (["del", "es", "pi", "ex", "en"], "SPX", 3),
            (["del", "as", "p", "i", "iqu", "e", "s", "en"], "SPX", 6),
            (["entre", "uese", "30", "y"], "US30", 2),
            (["entre", "u", "ese", "30", "y"], "US30", 3),
            (["entre", "u", "ese", "treinta", "y"], "US30", 3),
            (["entre", "uese", "treinta", "y"], "US30", 2),
            (["y", "nas", "cien."], "NAS100.", 2),
            (["y", "nasdaq", "cien."], "NAS100.", 2),
            (["y", "nas", "100."], "NAS100.", 2),
            (["señal", "a", "te", "eme", "o"], "ATM", 3),
            (["señal", "a", "t", "m", "o"], "ATM", 3),
            (["o", "ve", "ge", "en"], "VG", 2),
            (["o", "v", "g", "en"], "VG", 2),
            (["al", "uno", "por", "ciento", "de"], "1%", 3),
        ]
        for tokens, expected, span in cases:
            words = self._timed(tokens)
            norm = v9.normalize_caption_words(words)
            out = [w for _, _, w in norm]
            self.assertIn(expected, out, tokens)
            hit = next(item for item in norm if item[2] == expected)
            self.assertAlmostEqual(hit[0], words[1][0], msg=tokens)
            self.assertAlmostEqual(hit[1], words[span][1], msg=tokens)
            self.assertEqual(len(norm), len(tokens) - span + 1, tokens)
            for bad in self.PHONETIC_LEAKS:
                self.assertNotIn(bad, [w.upper().strip(".,") for w in out], (tokens, bad))

    def test_full_spanish_phonetic_sentence_has_zero_leaks(self):
        tokens = ["Solo,", "ese", "pe", "X", "alterna", "entre", "u", "ese", "treinta", "y", "Nas", "cien.",
                  "Empareja", "la", "señal", "a", "te", "eme", "o", "ve", "ge", "en", "la", "dirección.",
                  "Limita", "al", "uno", "por", "ciento", "de", "riesgo."]
        out = [w for _, _, w in v9.normalize_caption_words(self._timed(tokens))]
        self.assertEqual(out, ["Solo,", "SPX", "alterna", "entre", "US30", "y", "NAS100.",
                               "Empareja", "la", "señal", "ATM", "o", "VG", "en", "la", "dirección.",
                               "Limita", "al", "1%", "de", "riesgo."])

    def test_plain_spanish_ese_is_not_touched(self):
        tokens = ["mira", "ese", "nivel", "y", "a", "veces", "ve", "la", "vela"]
        out = [w for _, _, w in v9.normalize_caption_words(self._timed(tokens))]
        self.assertEqual(out, tokens)
