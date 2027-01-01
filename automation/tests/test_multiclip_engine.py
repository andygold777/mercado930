#!/usr/bin/env python3
"""Unit tests for the OpusClip-style Multi-Clip Engine (automation/multiclip_engine.py)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

AUTOMATION_DIR = Path(__file__).resolve().parents[1]
if str(AUTOMATION_DIR) not in sys.path:
    sys.path.insert(0, str(AUTOMATION_DIR))

import conversion_upgrade as cu  # noqa: E402
import multiclip_engine as mc  # noqa: E402


def _make_synthetic_words() -> list[dict]:
    """Generate a realistic multi-topic Coach Zuri live transcript with distinct lessons + 1 promo block."""
    scripts = [
        # Block 1: spx_nas_confirmation_pair
        (
            "Stop entering SPX just because one candle looks green. "
            "Why do most traders blow their account at market open? "
            "Because they never pair SPX with NAS100 or US30 to confirm direction! "
            "Look at the 1 minute chart right here: when SPX breaks high, you pair it with NAS100 so both confirm. "
            "Wait for the clean arrow confirmation on both indices before you click. "
            "Protect your capital and confirm direction with two indices."
        ),
        # Block 2: PROMO / SALES Q&A (MUST BE REJECTED!)
        (
            "Can we have more time for the sale? I gave y'all over a month to purchase! "
            "Go into the Discord and ask for the link to purchase the system on the website. "
            "Here's the trailer for the privates. Have a great New Year everyone! "
            "What's your thought on Apple? Drop a 1 in the chat and subscribe right now."
        ),
        # Block 3: tight_range_protect_capital
        (
            "If you guys still want to trade today, do not treat it like normal! "
            "You just got to scalp quick in and out because the range is crazy tight. "
            "Look at US30 on the 1 minute chart: I'm protecting my capital first. "
            "Your accounts mean way more than forcing random trades in a tight range. "
            "Take your quick pips, protect your capital, and be done for the day. "
            "Discipline always beats forcing a bad setup."
        ),
        # Block 4: low_volume_stay_demo
        (
            "Oh god, the volume is horrible right now and that squeeze is wild! "
            "Definitely be on demo today because it is not worth it with real money. "
            "Look at NAS100 and SPX on the live chart: when volume is dead, we use it for practice. "
            "Stay on demo, watch how price behaves in the squeeze, and protect your account. "
            "Never risk real capital when the market has zero liquidity. "
            "Practice in demo until clean volume returns."
        ),
        # Block 5: stop_loss_zone_placement (NO 1% mentioned — must NOT invent 1%!)
        (
            "Look at the average pullback box right here on the SPX chart. "
            "This pullback box is amazing because you can use it for your stop loss placement! "
            "Instead of guessing where to put your stop loss, measure the average pullback first. "
            "That way you never risk an arm and a leg on a single candle wick. "
            "Size your stop loss cleanly before you touch the buy button. "
            "Always protect your account with a technical stop."
        ),
    ]
    words: list[dict] = []
    t = 40.0
    for txt in scripts:
        toks = txt.split()
        step = 46.0 / max(1, len(toks))
        for tok in toks:
            words.append({"start": round(t, 3), "end": round(t + step * 0.85, 3), "word": tok})
            t += step
        t += 22.0
    return words


def test_parse_youtube_vtt_words_handles_rolling_tags_and_noise(tmp_path: Path):
    vtt = tmp_path / "sample.en.vtt"
    vtt.write_text(
        "WEBVTT\nKind: captions\nLanguage: en\n\n"
        "00:00:01.000 --> 00:00:03.500\n"
        "&gt;&gt; Stop<00:00:01.400><c> chasing</c><00:00:01.900><c> [music]</c><00:00:02.200><c> SPX</c><00:00:02.800><c> candles.</c>\n\n"
        "00:00:03.500 --> 00:00:03.510\n"
        "Stop chasing [music] SPX candles.\n\n"
        "00:00:04.000 --> 00:00:06.200\n"
        "Wait for [gasps] NAS100 confirmation.\n",
        encoding="utf-8",
    )
    words = mc.parse_youtube_vtt_words(vtt)
    joined = " ".join(w["word"] for w in words)
    assert "Stop" in joined
    assert "SPX" in joined
    assert "NAS100" in joined
    assert "[music]" not in joined
    assert "[gasps]" not in joined
    assert ">>" not in joined


def test_find_viral_moments_rejects_sales_qa_enforces_unique_lessons_and_full_teasers():
    words = _make_synthetic_words()
    moments = mc.find_viral_moments(words, video_id="test123", min_clips=3, max_clips=6)
    assert len(moments) == 4  # 4 real trading blocks; promo/Q&A block rejected!

    # Every clip has a strictly UNIQUE rule_id and rule_card
    rule_ids = [m["lesson_info"]["rule_id"] for m in moments]
    rule_cards = [m["lesson_info"]["rule_card"] for m in moments]
    assert len(set(rule_ids)) == len(rule_ids)
    assert len(set(rule_cards)) == len(rule_cards)

    # Promo/Q&A block never appears
    for m in moments:
        low = m["text_en"].lower()
        assert "purchase" not in low
        assert "trailer for the privates" not in low
        assert "new year" not in low

    # Never invents "1%" for the stop_loss_zone_placement clip
    stop_clips = [m for m in moments if m["lesson_info"]["rule_id"] == "stop_loss_zone_placement"]
    assert len(stop_clips) == 1
    assert "1%" not in stop_clips[0]["lesson_info"]["rule_card"]

    # Teasers reference next part's real hook with ZERO "..." truncation
    for idx, m in enumerate(moments):
        assert "..." not in m["teaser_es"]
        cu.check_language_separation(m["hook_es"], "es")
        cu.check_language_separation(m["lesson_info"]["rule_card"], "es")
        cu.check_language_separation(m["teaser_es"], "es")
        if idx + 1 < len(moments):
            assert moments[idx + 1]["hook_es"] in m["teaser_es"]
            assert f"PARTE {idx + 2}/{len(moments)}" in m["teaser_es"]

    # Rank #1 is host_zuri_clip with non-excluded avatar; Ranks #2..N are zuri_pip_series
    assert moments[0]["render_mode"] == "host_zuri_clip"
    assert Path(moments[0]["intro_match"]["path"]).name not in cu.EXCLUDED_AVATAR_CLIPS
    for m in moments[1:]:
        assert m["render_mode"] == "zuri_pip_series"


def test_visual_chart_activity_gate_rejects_dark_panels_and_accepts_active_charts(tmp_path: Path):
    # Create a dark empty 1280x720 video (should FAIL visual chart check)
    dark_mp4 = tmp_path / "dark.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=#050608:s=1280x720:r=10:d=6", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(dark_mp4)],
        check=True, capture_output=True,
    )
    res_dark = mc.check_chart_panels_visual_activity(dark_mp4, "spx_1m", "nas_1m", tmp_path / "probe_dark")
    assert res_dark["passed"] is False

    # Create a synthetic active TradingView 6-panel chart image -> video (should PASS)
    chart_png = tmp_path / "chart.png"
    im = Image.new("RGB", (1280, 720), (8, 10, 14))
    draw = ImageDraw.Draw(im)
    for x in range(140, 1000, 12):
        y_top = 120 + ((x * 7) % 450)
        draw.line([(x, y_top - 18), (x, y_top + 28)], fill=(180, 220, 255), width=2)
        draw.rectangle([x - 3, y_top, x + 3, y_top + 16], fill=(52, 211, 153) if x % 24 == 0 else (239, 68, 68))
    im.save(chart_png)

    active_mp4 = tmp_path / "active.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loop", "1", "-t", "6", "-i", str(chart_png), "-r", "10", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(active_mp4)],
        check=True, capture_output=True,
    )
    res_active = mc.check_chart_panels_visual_activity(active_mp4, "spx_1m", "nas_1m", tmp_path / "probe_active")
    assert res_active["passed"] is True
    assert res_active["top"]["ok"] is True
    assert res_active["bottom"]["ok"] is True


def test_spanish_compliance_scrubbing():
    raw = "Don't chase the breakout candle on SPX, check link in bio for which trade!"
    cleaned = mc.translate_en_to_es(raw, use_network=False)
    assert "SPX" in cleaned
    assert "en bio" not in cleaned.lower()
    assert "which" not in cleaned.lower()
    cu.check_language_separation(cleaned, "es")


def test_build_multiclip_ass_and_overlays(tmp_path: Path):
    cues = [
        {
            "start": 0.0,
            "end": 2.4,
            "text_en": "Wait for SPX confirmation",
            "text_es": "Espera confirmación en SPX",
            "words_es": [
                {"start": 0.0, "end": 0.6, "word": "Espera"},
                {"start": 0.6, "end": 1.4, "word": "confirmación"},
                {"start": 1.4, "end": 1.8, "word": "en"},
                {"start": 1.8, "end": 2.4, "word": "SPX"},
            ],
        }
    ]
    tpl = mc.VISUAL_TEMPLATES[0]
    ass_path = mc.build_multiclip_ass(cues, tmp_path / "test.ass", template=tpl, max_end_s=45.0)
    ass_text = ass_path.read_text(encoding="utf-8")
    assert "Dialogue:" in ass_text
    assert "SPX" in ass_text
    assert r"\fscx110" in ass_text

    frame_png = mc.render_multiclip_frame_overlay(
        headline="¿OPERAR SIN VOLUMEN? QUÉDATE EN DEMO",
        series_badge="PARTE 1/4",
        top_label="SPX500 · 1M EN VIVO",
        bottom_label="NAS100 · 1M EN VIVO",
        rule_card="REGLA: Cuando el volumen está muerto, practica en demo y no arriesgues capital real.",
        template=tpl,
        out_png=tmp_path / "frame.png",
    )
    teaser_png = mc.render_end_teaser_png(
        "SIGUIENTE · PARTE 2/4: ¿UN SOLO GRÁFICO A LAS 9:30? ERROR",
        "Solo educativo. · Enlace en el perfil",
        tpl,
        tmp_path / "teaser.png",
    )
    assert frame_png.is_file() and frame_png.stat().st_size > 1000
    assert teaser_png.is_file() and teaser_png.stat().st_size > 1000


def test_vtt_rolling_dedup_and_trimmed_speech_metrics():
    words = [
        {"start": 0.0, "end": 0.3, "word": "Let"},
        {"start": 0.3, "end": 0.6, "word": "me"},
        {"start": 0.6, "end": 0.9, "word": "show"},
        {"start": 1.0, "end": 1.3, "word": "Let"},
        {"start": 1.3, "end": 1.6, "word": "me"},
        {"start": 1.6, "end": 1.9, "word": "show"},
        {"start": 2.0, "end": 2.4, "word": "SPX"},
        # 3.0s dead-air gap
        {"start": 5.4, "end": 5.8, "word": "confirm"},
        {"start": 5.8, "end": 6.2, "word": "direction"},
    ]
    deduped = mc._deduplicate_rolling_vtt_words(words)
    assert [w["word"] for w in deduped] == ["Let", "me", "show", "SPX", "confirm", "direction"]
    trimmed_s, active_ratio, trimmed_wps, long_gaps = mc.compute_trimmed_speech_metrics(deduped)
    assert long_gaps >= 1
    assert trimmed_s < 4.0
    assert trimmed_wps > 1.5


def test_dead_air_jump_cut_and_word_remapping(tmp_path: Path):
    # Create a 6s clip: 2s tone (440Hz), 2s silence, 2s tone (440Hz)
    src_mp4 = tmp_path / "with_silence.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=0x102030:s=320x240:r=30:d=6",
            "-f", "lavfi", "-i",
            "sine=frequency=440:duration=2[a1];anullsrc=r=48000:cl=stereo:d=2[a2];sine=frequency=440:duration=2[a3];[a1][a2][a3]concat=n=3:v=0:a=1",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
            str(src_mp4),
        ],
        check=True,
        capture_output=True,
    )
    out_mp4, tmap, new_dur = mc.trim_dead_air_jump_cuts(
        src_mp4, tmp_path / "jumpcut.mp4", noise_db=-32.0, min_silence_s=0.60, pad_s=0.15, max_out_dur_s=10.0
    )
    assert out_mp4.is_file()
    assert len(tmap) == 2
    assert 3.8 <= new_dur <= 4.7

    remapped = mc.remap_words_for_jump_cuts(
        [
            {"start": 10.5, "end": 11.0, "word": "SPX"},
            {"start": 14.5, "end": 15.0, "word": "confirm"},
        ],
        clip_start=10.0,
        timeline_map=tmap,
    )
    assert len(remapped) == 2
    assert remapped[0]["start"] < 1.0
    assert remapped[1]["start"] < 3.5  # shifted earlier after 2s silence removed


def test_trading_glossary_chat_usernames_and_english_leak_guard():
    # ATM must never become cajero automatico; chat usernames stripped; stop loss preserved
    scrubbed = mc.scrub_spanish_copy("Usa el cajero automático en SPX con stop loss limpio.")
    assert "ATM" in scrubbed
    assert "cajero" not in scrubbed.lower()
    assert "stop loss" in scrubbed.lower()

    prot = mc._protect_trading_glossary("What's up Road Dog, watch ATM and NASDAQ stop loss on VG")
    assert "Road Dog" not in prot
    restored = mc._restore_trading_glossary(prot)
    assert "ATM" in restored
    assert "NAS100" in restored
    assert "VG" in restored
    assert "stop loss" in restored

    leaks = mc.find_residual_english_words("Let mira el volumen en ATM y SPX")
    assert "Let" in leaks
    assert "ATM" not in leaks
    assert "SPX" not in leaks


def test_strict_semantic_intro_and_same_blazer_outro_lock():
    # Dead-volume demo clip must NOT get "Esperar tambien es operar bien" discipline intro
    demo_clip = {
        "lesson_info": {"rule_id": "low_volume_stay_demo", "intro_category": "discipline"},
        "text_en": "The volume is horrible right now. Stay on demo and practice.",
    }
    assert mc.select_semantically_matched_intro_for_clip(demo_clip) is None

    # Lot size clip gets risk_control_b04 intro and matches b04 outro (EXACT same blazer)
    lot_clip = {
        "lesson_info": {"rule_id": "lot_size_fear_control", "intro_category": "risk_control"},
        "text_en": "That is because your lot size is too big and you are risking too much on your account.",
    }
    intro = mc.select_semantically_matched_intro_for_clip(lot_clip)
    assert intro is not None
    assert intro["file"] == "intro_hook_risk_control_b04_es.mp4"
    outro = mc.select_matching_outro_for_blazer(intro["blazer"])
    assert outro is not None
    assert outro["blazer"] == intro["blazer"]
    assert intro["file"] not in cu.EXCLUDED_AVATAR_CLIPS
    assert outro["file"] not in cu.EXCLUDED_AVATAR_CLIPS


def test_rejects_profit_and_return_promises():
    for bad_phrase in [
        "That account's going to grow 1% a day if you follow this setup.",
        "You can double your account in one week on SPX.",
        "This setup is guaranteed to work every morning on NAS100.",
        "You will make $500 a day trading US30 at 9:30.",
    ]:
        toks = (
            "Stop chasing candles on SPX and wait for confirmation. "
            + bad_phrase
            + " Watch NAS100 and US30 for a clean pullback entry and protect your account with discipline. "
            + "Wait for the candle close and follow your trading plan every single session."
        ).split()
        words = []
        t = 40.0
        for tok in toks:
            words.append({"start": round(t, 3), "end": round(t + 0.45, 3), "word": tok})
            t += 0.55
        sents = mc.segment_into_sentences(words)
        sc = mc.score_candidate_window(sents, 0, len(sents) - 1)
        assert sc["total"] == 0.0
        assert sc["rejected_reason"] == "profit_or_return_promise_detected"


def test_visual_chart_activity_gate_rejects_bright_white_webpage(tmp_path: Path):
    white_png = tmp_path / "white_webpage.png"
    Image.new("RGB", (1920, 1080), (248, 248, 248)).save(white_png)
    white_mp4 = tmp_path / "white_webpage.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loop", "1", "-framerate", "30", "-i", str(white_png), "-t", "6", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(white_mp4)],
        check=True,
        capture_output=True,
    )
    res = mc.check_chart_panels_visual_activity(white_mp4, "spx_1m", "nas_1m", tmp_path / "probe_white")
    assert res["passed"] is False
    assert "bright_webpage" in res["reason"]


def test_profit_promise_filter_expanded():
    """Expanded promise filter must catch 'every day we win', 'we always win', 'never lose', and Spanish equivalents."""
    blocked = [
        "Y'all be chill, every day we win in here.",
        "Guys we always win on the 9:30 open.",
        "With this setup you never lose a trade.",
        "We win every single day on NAS100.",
        "En este grupo ganamos todos los días.",
        "Con esta estrategia siempre ganamos y nunca perdemos.",
    ]
    for phrase in blocked:
        assert mc._PROFIT_PROMISE_RE.search(phrase), f"Should have been blocked: {phrase}"

    allowed = [
        "Pair SPX with US30 or NAS100 for higher accuracy confirmation.",
        "Aim for 1% and stop before greed takes over.",
        "Do not go super heavy today because it is a trap day.",
    ]
    for phrase in allowed:
        assert not mc._PROFIT_PROMISE_RE.search(phrase), f"Should NOT have been blocked: {phrase}"


def test_validate_edit_plan_valid_and_invalid():
    """validate_edit_plan accepts a clean plan and catches compliance, blazer, and caption errors."""
    valid_plan = {
        "schema_version": "1.0",
        "batch_id": "test-batch",
        "language": "es",
        "clips": [
            {
                "rank": 1,
                "video_id": "Or3PKqruydQ",
                "start_s": 2463.6,
                "end_s": 2501.2,
                "render_mode": "host_zuri_clip",
                "blazer_id": "blazer_02_navy_black_knit",
                "intro_file": "intro_hook_confirmation_b02_es.mp4",
                "outro_file": "outro_cta_calculator_b02_es.mp4",
                "top_panel": "spx_1m",
                "bottom_panel": "nas_1m",
                "hook_es": "¿OPERAS SPX SOLO? POR ESO TE ENGAÑA",
                "lesson_es": "Empareja SPX con US30 o NAS100 para confirmar dirección",
                "apply_tomorrow_es": "Revisa US30 y NAS100 antes de entrar en SPX a las 9:30",
                "summary_en": "Coach Zuri explains why pairing SPX with US30 or NAS100 improves confirmation.",
                "captions_es": [
                    {"start_s": 0.0, "end_s": 3.0, "text": "Me gusta operar SPX emparejado con otro índice."},
                    {"start_s": 3.5, "end_s": 7.0, "text": "Usa stop loss y take profit claros en cada operación."},
                ],
            }
        ],
    }
    assert mc.validate_edit_plan(valid_plan) == []

    # Profit promise inside summary_en -> rejected
    bad_promise = {**valid_plan, "clips": [{**valid_plan["clips"][0], "summary_en": "Every day we win easily."}]}
    errs = mc.validate_edit_plan(bad_promise)
    assert any("profit_promise_in_summary_en" in e for e in errs), errs

    # Blazer mismatch between intro and outro -> rejected
    bad_blazer = {**valid_plan, "clips": [{**valid_plan["clips"][0], "outro_file": "outro_cta_telegram_b04_es.mp4"}]}
    errs = mc.validate_edit_plan(bad_blazer)
    assert any("blazer_mismatch" in e for e in errs), errs

    # Excluded blazer_01 -> rejected
    bad_excl = {**valid_plan, "clips": [{**valid_plan["clips"][0], "blazer_id": "blazer_01_charcoal_white"}]}
    errs = mc.validate_edit_plan(bad_excl)
    assert any("excluded_blazer" in e for e in errs), errs

    # Residual English leak in caption -> rejected
    bad_en = {
        **valid_plan,
        "clips": [{
            **valid_plan["clips"][0],
            "captions_es": [{"start_s": 0.0, "end_s": 2.0, "text": "Watch because the market is going up"}],
        }],
    }
    errs = mc.validate_edit_plan(bad_en)
    assert any("english_leak" in e for e in errs), errs


def test_remap_captions_for_jump_cuts_and_cues():
    """Editorial captions remap cleanly onto jump-cut intervals and build word-timed ASS cues."""
    timeline = [(0.0, 4.0, 0.0, 4.0), (7.0, 12.0, 4.0, 9.0)]
    caps = [
        {"start_s": 0.5, "end_s": 3.5, "text": "Me gusta operar SPX emparejado."},
        {"start_s": 7.5, "end_s": 11.5, "text": "Así confirmas la dirección real del mercado."},
    ]
    mapped = mc.remap_captions_for_jump_cuts(caps, timeline)
    assert len(mapped) == 2
    assert abs(mapped[0]["start_s"] - 0.5) < 0.05
    assert abs(mapped[1]["start_s"] - 4.5) < 0.05
    assert abs(mapped[1]["end_s"] - 8.5) < 0.05

    cues = mc.build_cues_from_editorial_captions(mapped)
    assert len(cues) == 2
    assert all(c["words_es"] for c in cues)


def test_measure_raw_pip_motion_animated_vs_static(tmp_path: Path):
    """Raw PiP motion metric passes on animated Higgsfield loops and FAILS on a static still video."""
    # Real animated loops committed to assets/avatars/
    for fname in ("reaction_loop_blazer_02_navy.mp4", "reaction_loop_blazer_04_black.mp4"):
        p = cu.AVATARS_DIR / fname
        if p.is_file():
            res = mc.measure_raw_pip_motion(p, work_dir=tmp_path)
            assert res["passed"], f"Animated loop {fname} failed raw PiP motion: {res}"
            assert res["mean_diff"] >= 3.0

    # Synthetic 4-second completely static still video MUST FAIL
    still_png = tmp_path / "still.png"
    Image.new("RGB", (360, 640), (30, 45, 70)).save(still_png)
    static_mp4 = tmp_path / "static_pip.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loop", "1", "-i", str(still_png),
            "-t", "4", "-r", "30", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(static_mp4),
        ],
        check=True, capture_output=True,
    )
    res_static = mc.measure_raw_pip_motion(static_mp4, work_dir=tmp_path)
    assert not res_static["passed"], f"Static video should fail raw PiP motion: {res_static}"
    assert res_static["mean_diff"] < 0.5


def test_verify_rendered_clip_fails_on_dead_air_over_0_8s(tmp_path: Path):
    """Final audio silencedetect must fail when a body gap exceeds 0.8s."""
    # Create a 40s 1080x1920 video with tone + 1.4s silence gap at t=15..16.4s + tone
    mp4 = tmp_path / "gap_test.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=30:d=40",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=40",
            "-af", "volume=enable='between(t,15.0,16.4)':volume=0",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k",
            str(mp4),
        ],
        check=True, capture_output=True,
    )
    res = mc.verify_rendered_clip(mp4, max_body_silence_s=0.80)
    assert not res["passed"]
    assert any("dead_air_detected" in iss for iss in res["issues"]), res["issues"]


def test_caption_completeness_and_phrase_aware_chunking():
    """Chunking never drops/orphans trailing words or ends a line in a dangling Spanish word."""
    caps = [
        {"start_s": 2.0, "end_s": 5.2, "text": "Se siente increíble, lo entiendo, pero no es sostenible."},
        {"start_s": 18.0, "end_s": 23.0, "text": "En la cuenta de VG, esa es la que les voy a ayudar a construir este año."},
    ]
    cues = mc.build_cues_from_editorial_captions(caps)
    texts = [c["text_es"] for c in cues]
    # 9-word sentence stays intact as one complete cue (no orphan "sostenible.")
    assert texts[0] == "Se siente increíble, lo entiendo, pero no es sostenible."
    # Longer sentence splits cleanly without ending in "es", "la", "este", etc.
    issues = mc.find_incomplete_caption_issues(texts)
    assert issues == [], f"Unexpected incomplete caption issues: {issues} in {texts}"

    # Direct validator catches dangling endings and orphan words
    bad_issues = mc.find_incomplete_caption_issues([
        "Se siente increíble, lo entiendo, pero no es",
        "construir este",
        "sostenible.",
    ])
    assert len(bad_issues) == 3, bad_issues


def test_validate_edit_plan_rejects_coach_and_dangling_captions():
    """validate_edit_plan rejects 'Coach' in captions/end teaser and dangling caption lines."""
    plan = {
        "schema_version": "1.0",
        "batch_id": "test-coach-dangling",
        "language": "es",
        "clips": [
            {
                "rank": 1,
                "video_id": "Or3PKqruydQ",
                "start_s": 2461.2,
                "end_s": 2501.2,
                "render_mode": "zuri_pip_series",
                "blazer_id": "blazer_02_navy_black_knit",
                "top_panel": "spx_1m",
                "bottom_panel": "nas_1m",
                "hook_es": "¿OPERAS SPX SOLO? POR ESO TE ENGAÑA",
                "lesson_es": "Empareja SPX con US30 o NAS100 para confirmar dirección",
                "apply_tomorrow_es": "Revisa US30 y NAS100 antes de entrar en SPX a las 9:30",
                "next_teaser_es": "Mañana: nueva sesión en vivo de Coach Zuri a las 9:30",
                "captions_es": [
                    {"start_s": 0.0, "end_s": 2.0, "text": "«Coach, ¿por qué tomaste SPX?»"},
                    {"start_s": 2.5, "end_s": 5.0, "text": "Se siente bien pero no es"},
                ],
            }
        ],
    }
    errs = mc.validate_edit_plan(plan)
    assert any("english_leak_in_next_teaser_es" in e for e in errs), errs
    assert any("caption[0]:english_leak" in e for e in errs), errs
    assert any("caption[1]:incomplete_caption" in e for e in errs), errs


def test_outro_overlay_copy_matches_spoken_audio():
    """Outro on-screen CTA matches the spoken calculator/telegram/vg_crucial script."""
    calc = mc._outro_overlay_copy_for_file("outro_cta_calculator_b02_es.mp4")
    assert "LOTE" in (calc["cta_headline"] or "")
    assert "RIESGO" in (calc["cta_pill"] or "")
    assert calc["apply_tomorrow"] is None

    tg = mc._outro_overlay_copy_for_file("outro_cta_telegram_b03_es.mp4")
    assert "TELEGRAM" in (tg["cta_headline"] or "")
    assert "CALCULADORA" in (tg["cta_pill"] or "")
