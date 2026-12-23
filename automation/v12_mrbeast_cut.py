#!/usr/bin/env python3
"""v12 MrBeast-Style Retention Cut — Standalone Spanish Trading Short Engine.

Built as a standalone prototype alongside v10 / v11 (leaving both completely
untouched) to test MrBeast-grade second-by-second retention mechanics on
Mercado 930 using Coach Zuri's real live class (Or3PKqruydQ):

  1. 0.0-1.8s Instant Tension Hook + Animated Digital 09:30:00 NY Open Clock:
     Opens straight on the opening bell with high-stakes curiosity gap
     ("Nueve y treinta en punto. Dos índices marcan compra, uno es trampa...")
     and rapid split-card contrast (SPX SOLO = TRAMPA vs 2 ÍNDICES = ¿CUÁL ENTRA?).
  2. Live 3-Step Progress Tracker (1 CONFIRMA | 2 ESPERA | 3 RIESGO 1%) that
     illuminates step-by-step with crisp vector checkmarks as the Short escalates.
  3. Fast Visual Beats every ~1.8-2.5s with dynamic Ken Burns zooms, punch-in
     overlays on real Coach Zuri chart clips, and muted-friendly visual meters
     (PERSEGUIR VELA [X] vs CIERRE + RETROCESO [check], animated 1% Risk Meter).
  4. Zero-fabrication win rate via win_rate_extractor.py (attributes Coach Zuri's
     real 92,7% record from Or3PKqruydQ @ 0:57:23 when present; omits any number
     if the class transcript does not state one).
  5. Broadcast-clean rhythmic sound design (opening clock tick, whooshes, muted
     thud on TRAMPA/X beats, ascending chime on step checkmarks) mastered via
     2-pass loudnorm to -14.0 LUFS / <= -1.0 dBTP, 25-29s target duration.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import math
import re
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageOps

import shorts_engine as se
import speaking_hooks as sh
import v9_highlights as v9
import v9_renderer as vr
import news_extractor as nxe
import win_rate_extractor as wre

VW, VH, FPS = se.VW, se.VH, se.FPS
SAFE_X_LEFT = vr.SAFE_X_LEFT      # 60
SAFE_X_RIGHT = vr.SAFE_X_RIGHT    # 910
SAFE_W = vr.SAFE_W                # 850
SAFE_CX = vr.SAFE_CX              # 485

RECAP_BADGE_V12 = "RECAP 9:30 NY"
REQUIRED_VOICE_ES = "es-MX-JorgeNeural"

# Tight, punchy MrBeast-paced timing (target total: 25-29s)
XFADE_V12_S = 0.18
BREATH_GAP_V12_S = 0.18
OUTRO_TAIL_PAD_V12_S = 0.45

VOICE_RATES_V12_ES: dict[str, str] = {
    "hook": "+14%",
    "part_a": "+14%",
    "part_b": "+12%",
    "risk": "+12%",
    "outro": "+10%",
}

# Palette (high-contrast broadcast dark + gold + emerald + crimson)
BG_DARK = (7, 11, 18)
CARD_DARK = (13, 19, 30)
GOLD = (245, 190, 58)
GOLD_BRIGHT = (255, 214, 92)
EMERALD = (34, 197, 94)
EMERALD_DARK = (14, 78, 44)
CRIMSON = (239, 68, 68)
CRIMSON_DARK = (82, 18, 24)
WHITE = (255, 255, 255)
SLATE = (203, 213, 225)
MUTED = (136, 150, 170)

# Strictly forbidden words/leaks for v12 Spanish compliance
_FORBIDDEN_PATTERNS_V12: list[tuple[str, re.Pattern[str]]] = [
    ("en bio", re.compile(r"\ben\s+bio\b", re.IGNORECASE)),
    ("rpg_term", re.compile(r"\b(guild|quest|raid|gremio)\b", re.IGNORECASE)),
    ("bot_challenge", re.compile(r"\b(bot\s+de\s+\$?100|bot\s+con\s+\$?100|challenge\s+del\s+bot|reto\s+del\s+bot)\b", re.IGNORECASE)),
    (
        "english_leak",
        re.compile(
            r"\b(trade|trades|trading|setup|pullback|breakout|winrate|win\s+rate|"
            r"stop\s+loss|take\s+profit|risk|reward|check|link\s+in\s+bio|watch|follow|"
            r"subscribe|free\s+calculator|live\s+class|market\s+open|confirmed)\b",
            re.IGNORECASE,
        ),
    ),
]

V12_BASE_SCRIPT_ES: dict[str, Any] = {
    "series_label": RECAP_BADGE_V12,
    "recap_badge": RECAP_BADGE_V12,
    "win_rate": None,
    "win_rate_pill": None,
    "hook_clock": "09:30:00",
    "hook_headline": "¿EN CUÁL ENTRAS?",
    "hook_voice": (
        "Nueve y treinta en punto. Dos índices marcan compra, "
        "uno es trampa: ¿en cuál entras?"
    ),
    "part_a": (
        "Primero: nunca operes S P X solo. "
        "Empareja dos índices, Nas cien o U S treinta, con señal A T M o V G."
    ),
    "part_b": (
        "Segundo: en Nas cien A T M espera cierre y retroceso; no persigas la vela."
    ),
    "risk_beat": (
        "Tercero: máximo uno por ciento. "
        "En mil dólares son diez con lote exacto."
    ),
    "outro_voice": (
        "Así filtras las nueve y treinta. "
        "Sesión en vivo gratis en inglés y calculadora en el perfil. Solo educativo."
    ),
    "outro_title": "FILTRA LA TRAMPA 9:30",
    "outro_bullets": [
        "1. SPX + NAS100 · ATM o VG",
        "2. Cierre + Retroceso",
        "3. Riesgo máximo 1%",
    ],
    "outro_cta": "SESIÓN GRATIS EN INGLÉS (EN VIVO)",
    "outro_cta_sub": "CALCULADORA Y ENLACE EN EL PERFIL",
    "is_todays_session": False,
    "session_line": "En la última sesión en vivo aplicamos tres filtros para operar la apertura.",
    "announcement": None,
    "announcement_pill": None,
    "disclaimer": vr.DISCLAIMER_ES,
}


def validate_v12_spanish_copy(full_script: str) -> tuple[bool, list[str]]:
    """Strict Spanish compliance validator for v12 voiceover copy."""
    problems: list[str] = []
    ok_honest, hon_issues = v9.validate_honest_finance_copy(full_script, "es")
    if not ok_honest:
        problems.extend(hon_issues)
    for label, pat in _FORBIDDEN_PATTERNS_V12:
        m = pat.search(full_script)
        if m:
            problems.append(f"{label}:{m.group(0)}")
    if "en el perfil" not in full_script.lower():
        problems.append("missing_en_el_perfil")
    if "solo educativo" not in full_script.lower():
        problems.append("missing_solo_educativo")
    return (len(problems) == 0, problems)


def session_freshness_line(
    win_rate: dict[str, Any] | None = None,
    is_todays_session: bool = False,
) -> str:
    """Honest session-freshness line: says "de hoy" ONLY when the selected Coach Zuri
    class is from today (America/Puerto_Rico calendar date); otherwise "la última".
    With a real extracted win rate, keeps the extractor's own metric noun (récord /
    precisión / efectividad) so nothing about the reported figure is altered."""
    session = "la sesión en vivo de hoy" if is_todays_session else "la última sesión en vivo"
    if not win_rate:
        return f"En {session} aplicamos tres filtros para operar la apertura."
    spoken = str(win_rate.get("spoken_attribution") or "").strip().rstrip(".")
    prefix = "En la clase, "
    if not spoken.startswith(prefix):
        raise ValueError("win_rate attribution has an unexpected format")
    return f"En {session}, {spoken[len(prefix):]} con tres filtros."


def build_v12_mrbeast_script(
    win_rate: dict[str, Any] | None = None,
    is_todays_session: bool = False,
    announcement: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the v12 MrBeast-paced Spanish script grounded in Coach Zuri's class.

    is_todays_session=True only when the selected class is from today (AST); the
    default False keeps the safe "En la última sesión en vivo" wording.

    If win_rate is provided (must come from win_rate_extractor.extract_win_rate),
    injects the attributed Coach Zuri record verbatim without hardcoding or fabricating
    any number. If win_rate is None, omits all win-rate claims cleanly.
    """
    script = dict(V12_BASE_SCRIPT_ES)
    is_todays_session = bool(is_todays_session)
    script["is_todays_session"] = is_todays_session
    session_line = session_freshness_line(win_rate if win_rate else None, is_todays_session)
    script["session_line"] = session_line
    announce_spoken = ""
    if announcement:
        spoken_news = str(announcement.get("spoken_es") or "").strip()
        pill_news = str(announcement.get("display_pill") or "").strip()
        if not spoken_news or not pill_news or not announcement.get("raw_quote"):
            raise ValueError("announcement must come from news_extractor (missing fields)")
        ok_news, news_problems = nxe.validate_announcement_copy(announcement)
        if not ok_news:
            raise ValueError(f"announcement failed zero-fabrication check: {news_problems}")
        script["announcement"] = dict(announcement)
        script["announcement_pill"] = pill_news
        announce_spoken = spoken_news.rstrip(",. ") + ". "
    script["announcement_spoken"] = announce_spoken.strip()
    if not win_rate:
        script["part_a"] = f"{session_line} {announce_spoken}{script['part_a']}"
    if win_rate:
        spoken = str(win_rate.get("spoken_attribution") or "").strip()
        pill = str(win_rate.get("scoreboard_pill") or "").strip()
        val = str(win_rate.get("value_pct") or "").strip()
        if not spoken or not pill or not val:
            raise ValueError("win_rate must come from win_rate_extractor (missing attribution)")
        ok_attr, attr_problems = wre.validate_attribution_copy(spoken)
        if not ok_attr:
            raise ValueError(f"win-rate attribution failed compliance: {attr_problems}")
        if val not in str(win_rate.get("raw_quote", "")):
            raise ValueError("win-rate value is not present verbatim in the source quote")
        script["win_rate"] = dict(win_rate)
        script["win_rate_pill"] = pill
        script["part_a"] = (
            f"{session_line.rstrip('.')}. {announce_spoken}"
            "Primero: empareja S P X con Nas cien o U S treinta, A T M o V G."
        )
    return script


def v12_full_script(script: dict[str, Any]) -> str:
    return " ".join([
        script["hook_voice"],
        script["part_a"],
        script["part_b"],
        script["risk_beat"],
        script["outro_voice"],
    ])


def plan_v12_timeline(
    beat_durs: dict[str, float],
    *,
    xfade_d: float = XFADE_V12_S,
    breath_gap: float = BREATH_GAP_V12_S,
    tail_pad: float = OUTRO_TAIL_PAD_V12_S,
    lead_in: float = 0.06,
) -> dict[str, Any]:
    """Plan the 5-beat MrBeast timeline with crisp breathing silence and 0.45s tail pad."""
    return vr.plan_v10_timeline(
        beat_durs,
        xfade_d=xfade_d,
        breath_gap=breath_gap,
        tail_pad=tail_pad,
        lead_in=lead_in,
    )


# ---------------------------------------------------------------------------
# Broadcast-clean rhythmic SFX synthesizers (subtle, never jarring)
# ---------------------------------------------------------------------------
def make_clock_tick_wav(dest: Path, sr: int = 48000) -> Path:
    """Crisp mechanical opening-clock tick (short woodblock/watch transient)."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dur = 0.09
    n = int(round(dur * sr))
    t = np.arange(n, dtype=np.float64) / sr
    env = np.minimum(t / 0.0015, 1.0) * np.exp(-t / 0.014)
    sig = (
        0.65 * np.sin(2 * np.pi * 2450.0 * t)
        + 0.35 * np.sin(2 * np.pi * 3920.0 * t)
    ) * env
    peak = float(np.max(np.abs(sig))) or 1.0
    sig = (sig / peak) * (10 ** (-12.0 / 20.0))
    stereo = np.stack([sig, sig], axis=1)
    pcm = (np.clip(stereo, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return dest


def make_muted_thud_wav(dest: Path, sr: int = 48000) -> Path:
    """Subtle low-end muted thud for TRAMPA / X warning beats (non-jarring)."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dur = 0.22
    n = int(round(dur * sr))
    t = np.arange(n, dtype=np.float64) / sr
    freq = 48.0 + 62.0 * np.exp(-t / 0.045)
    phase = 2.0 * np.pi * np.cumsum(freq) / sr
    env = np.minimum(t / 0.006, 1.0) * np.exp(-t / 0.055)
    sig = np.sin(phase) * env
    fade = int(0.02 * sr)
    sig[-fade:] *= np.linspace(1.0, 0.0, fade)
    peak = float(np.max(np.abs(sig))) or 1.0
    sig = (sig / peak) * (10 ** (-9.0 / 20.0))
    stereo = np.stack([sig, sig], axis=1)
    pcm = (np.clip(stereo, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return dest


def make_confirm_chime_wav(dest: Path, sr: int = 48000) -> Path:
    """Clean ascending two-note confirmation chime (A5 -> E6) for step checkmarks."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dur = 0.44
    n = int(round(dur * sr))
    t = np.arange(n, dtype=np.float64) / sr
    n1_env = np.minimum(t / 0.007, 1.0) * np.exp(-t / 0.13)
    n1 = (0.72 * np.sin(2 * np.pi * 880.0 * t) + 0.18 * np.sin(2 * np.pi * 1760.0 * t)) * n1_env
    t2 = np.maximum(0.0, t - 0.08)
    mask2 = (t >= 0.08).astype(np.float64)
    n2_env = mask2 * np.minimum(t2 / 0.007, 1.0) * np.exp(-t2 / 0.18)
    n2 = (0.78 * np.sin(2 * np.pi * 1318.51 * t2) + 0.16 * np.sin(2 * np.pi * 2637.02 * t2)) * n2_env
    mono = n1 + n2
    fade = int(0.025 * sr)
    mono[-fade:] *= np.linspace(1.0, 0.0, fade)
    peak = float(np.max(np.abs(mono))) or 1.0
    mono = (mono / peak) * (10 ** (-10.0 / 20.0))
    delay = int(0.003 * sr)
    right = np.roll(mono, delay)
    right[:delay] = 0.0
    stereo = np.stack([mono, 0.92 * right + 0.08 * mono], axis=1)
    pcm = (np.clip(stereo, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return dest


# ---------------------------------------------------------------------------
# Easing & Vector Icon Primitives (zero reliance on missing font glyphs)
# ---------------------------------------------------------------------------
def _ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def _ease_out_back(x: float) -> float:
    x = max(0.0, min(1.0, x))
    c1 = 1.70158
    c3 = c1 + 1.0
    return 1.0 + c3 * ((x - 1.0) ** 3) + c1 * ((x - 1.0) ** 2)


def _draw_check_icon(
    draw: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    r: int = 16,
    bg: tuple[int, int, int, int] = (34, 197, 94, 255),
    fg: tuple[int, int, int, int] = (255, 255, 255, 255),
) -> None:
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=bg)
    w = max(3, r // 4)
    p1 = (cx - int(r * 0.44), cy + int(r * 0.04))
    p2 = (cx - int(r * 0.12), cy + int(r * 0.36))
    p3 = (cx + int(r * 0.48), cy - int(r * 0.34))
    draw.line([p1, p2, p3], fill=fg, width=w, joint="curve")


def _draw_x_icon(
    draw: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    r: int = 16,
    bg: tuple[int, int, int, int] = (239, 68, 68, 255),
    fg: tuple[int, int, int, int] = (255, 255, 255, 255),
) -> None:
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=bg)
    w = max(3, r // 4)
    d = int(r * 0.36)
    draw.line([(cx - d, cy - d), (cx + d, cy + d)], fill=fg, width=w)
    draw.line([(cx - d, cy + d), (cx + d, cy - d)], fill=fg, width=w)


def _draw_question_icon(
    draw: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    r: int = 18,
    bg: tuple[int, int, int, int] = (245, 190, 58, 255),
    fg: tuple[int, int, int, int] = (12, 16, 24, 255),
) -> None:
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=bg)
    fq = vr._font(max(16, int(r * 1.35)))
    bb = draw.textbbox((0, 0), "?", font=fq)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    draw.text((cx - tw // 2 - bb[0], cy - th // 2 - bb[1]), "?", font=fq, fill=fg)


def _draw_arrow_pointer(
    draw: ImageDraw.ImageDraw,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    color: tuple[int, int, int, int],
    width: int = 7,
    head_len: int = 24,
) -> None:
    draw.line([(x0, y0), (x1, y1)], fill=(6, 10, 16, min(220, color[3])), width=width + 5)
    draw.line([(x0, y0), (x1, y1)], fill=color, width=width)
    ang = math.atan2(y1 - y0, x1 - x0)
    a1 = ang + math.radians(150)
    a2 = ang - math.radians(150)
    p1 = (int(x1 + head_len * math.cos(a1)), int(y1 + head_len * math.sin(a1)))
    p2 = (int(x1 + head_len * math.cos(a2)), int(y1 + head_len * math.sin(a2)))
    draw.polygon([(x1, y1), p1, p2], fill=color, outline=(6, 10, 16, min(220, color[3])))


def _draw_centered_text(
    draw: ImageDraw.ImageDraw,
    cx: int,
    y: int,
    text: str,
    font,
    fill: tuple[int, int, int, int],
    *,
    stroke_w: int = 0,
    stroke_fill: tuple[int, int, int, int] = (0, 0, 0, 220),
) -> tuple[int, int, int, int]:
    bb = draw.textbbox((0, 0), text, font=font)
    tw = bb[2] - bb[0]
    x = cx - tw // 2 - bb[0]
    if stroke_w > 0:
        draw.text((x, y), text, font=font, fill=fill, stroke_width=stroke_w, stroke_fill=stroke_fill)
    else:
        draw.text((x, y), text, font=font, fill=fill)
    return (x, y, x + tw, y + (bb[3] - bb[1]))


# ---------------------------------------------------------------------------
# Persistent HUD: Top Pills (y=84..136) + 3-Step Live Tracker (y=152..214)
# ---------------------------------------------------------------------------
def _draw_top_hud(
    draw: ImageDraw.ImageDraw,
    recap_badge: str,
    win_rate_pill: str | None,
) -> None:
    """Draw top RECAP 9:30 NY pill and optional attributed Coach Zuri record pill
    strictly inside SAFE_X_LEFT..SAFE_X_RIGHT (60..910) at y=84..136."""
    y0, y1 = 84, 136
    if win_rate_pill:
        draw.rounded_rectangle(
            [SAFE_X_LEFT, y0, 382, y1],
            radius=26,
            fill=(15, 23, 38, 235),
            outline=(*GOLD, 240),
            width=3,
        )
        f_left = vr._fit_font(draw, recap_badge, 290, 24, 16)
        _draw_centered_text(draw, (SAFE_X_LEFT + 382) // 2, y0 + 13, recap_badge, f_left, (*GOLD_BRIGHT, 255))

        draw.rounded_rectangle(
            [396, y0, SAFE_X_RIGHT, y1],
            radius=26,
            fill=(12, 54, 34, 240),
            outline=(*EMERALD, 245),
            width=3,
        )
        f_right = vr._fit_font(draw, win_rate_pill, 480, 23, 15)
        _draw_centered_text(draw, (396 + SAFE_X_RIGHT) // 2, y0 + 13, win_rate_pill, f_right, (232, 255, 240, 255))
    else:
        pw = 360
        x0 = SAFE_CX - pw // 2
        draw.rounded_rectangle(
            [x0, y0, x0 + pw, y1],
            radius=26,
            fill=(15, 23, 38, 235),
            outline=(*GOLD, 240),
            width=3,
        )
        f_c = vr._fit_font(draw, recap_badge, pw - 40, 26, 18)
        _draw_centered_text(draw, SAFE_CX, y0 + 12, recap_badge, f_c, (*GOLD_BRIGHT, 255))


def _draw_step_tracker(
    draw: ImageDraw.ImageDraw,
    *,
    completed_steps: int,
    active_step: int | None,
    pulse_t: float = 0.0,
) -> None:
    """Draw the escalating 3-step live progress tracker at y=152..214 across x=60..910."""
    steps = [(1, "CONFIRMA"), (2, "ESPERA"), (3, "RIESGO 1%")]
    y0, y1 = 152, 214
    gap = 14
    slot_w = (SAFE_W - gap * 2) // 3  # 274

    for idx, (num, label) in enumerate(steps):
        sx0 = SAFE_X_LEFT + idx * (slot_w + gap)
        sx1 = sx0 + slot_w
        cy = (y0 + y1) // 2

        is_done = num <= completed_steps
        is_active = (active_step == num) and not is_done

        if is_done:
            fill = (16, 84, 48, 245)
            outline = (*EMERALD, 255)
            text_col = (236, 255, 242, 255)
            bw = 4
        elif is_active:
            pulse = 0.5 + 0.5 * math.sin(pulse_t * 6.5)
            fill = (38, 30, 12, 245)
            outline = (
                int(245 + 10 * pulse),
                int(190 + 25 * pulse),
                int(58 + 30 * pulse),
                255,
            )
            text_col = (*GOLD_BRIGHT, 255)
            bw = 4
        else:
            fill = (14, 20, 32, 210)
            outline = (70, 84, 108, 195)
            text_col = (156, 170, 192, 225)
            bw = 2

        draw.rounded_rectangle([sx0, y0, sx1, y1], radius=18, fill=fill, outline=outline, width=bw)

        icx = sx0 + 30
        if is_done:
            _draw_check_icon(draw, icx, cy, r=16, bg=(*EMERALD, 255), fg=(255, 255, 255, 255))
        else:
            badge_bg = (*GOLD, 255) if is_active else (46, 58, 78, 255)
            badge_fg = (12, 16, 24, 255) if is_active else (200, 210, 225, 255)
            draw.ellipse([icx - 16, cy - 16, icx + 16, cy + 16], fill=badge_bg)
            fn = vr._font(20)
            bbn = draw.textbbox((0, 0), str(num), font=fn)
            draw.text(
                (icx - (bbn[2] - bbn[0]) // 2 - bbn[0], cy - (bbn[3] - bbn[1]) // 2 - bbn[1]),
                str(num),
                font=fn,
                fill=badge_fg,
            )

        fl = vr._fit_font(draw, label, slot_w - 64, 22, 15)
        bbl = draw.textbbox((0, 0), label, font=fl)
        tx = sx0 + 56 + ((slot_w - 64) - (bbl[2] - bbl[0])) // 2
        ty = cy - (bbl[3] - bbl[1]) // 2 - bbl[1]
        draw.text((tx, ty), label, font=fl, fill=text_col)


def _draw_vignette_bands(draw: ImageDraw.ImageDraw, *, heavy_top: bool = False) -> None:
    top_h = 260 if heavy_top else 230
    for y in range(0, top_h, 4):
        a = int(210 * (1.0 - y / top_h) ** 1.3)
        draw.rectangle([0, y, VW, y + 4], fill=(6, 10, 16, a))
    for y in range(1340, VH, 4):
        frac = (y - 1340) / (VH - 1340)
        a = int(230 * (frac ** 0.85))
        draw.rectangle([0, y, VW, y + 4], fill=(6, 10, 16, a))


# ---------------------------------------------------------------------------
# Video Background Filters (Dynamic Ken Burns Zoom + Broadcast Grade)
# ---------------------------------------------------------------------------
# Crisp morning / opening-bell clips preferred for the 9:30 AM hook beat.
V12_HOOK_MORNING_BROLLS: tuple[str, ...] = (
    "hf_morning_desk_sunlight.mp4",
    "hf_ny_morning_blue_sky.mp4",
    "hf_morning_coffee_journal.mp4",
    "hf_bright_glass_trading_loft.mp4",
    "hf_nyse_manhattan_dawn.mp4",
    "hf_ny_open_wallstreet.mp4",
    "hf_nyse_atrium_gold.mp4",
)
# Daylight clips stay bright; v12 HUD scrims and caption boxes keep white text readable.
BRIGHT_BROLL_GRADE = (
    "eq=contrast=1.03:saturation=1.05:brightness=0.02,"
    "colorbalance=rs=0.01:gs=0.01:bs=0.00:rm=0.01:gm=0.01:bm=0.00,"
    "vignette=angle=PI/8,"
    "noise=alls=2:allf=t+u"
)
_BRIGHT_BROLL_PREFIXES = ("hf_morning_", "hf_ny_morning_", "hf_bright_")


def is_bright_morning_broll(src: Path | str | None) -> bool:
    if src is None:
        return False
    return Path(src).name.startswith(_BRIGHT_BROLL_PREFIXES)


def pick_v12_brolls(
    hf_pool: list[Path],
    seed_str: str,
    ledger: dict[str, Any] | None = None,
) -> tuple[Path, Path, Path]:
    """Pick hook / risk / outro B-rolls for the v12 daily cut.

    Hook prefers crisp morning and opening-bell clips, rotating by ``seed_str``
    and skipping recent ledger repeats when a ledger is provided. Risk and outro
    rotate across the full pool. The three beats use distinct clips whenever
    ``len(hf_pool) >= 3``.
    """
    if not hf_pool:
        raise RuntimeError("v12 requires at least one Higgsfield B-roll clip")

    by_name = {p.name: p for p in hf_pool}
    morning_pool = [by_name[name] for name in V12_HOOK_MORNING_BROLLS if name in by_name]
    hook_pool = morning_pool or list(hf_pool)
    hook_broll = v9.pick_non_repeating_brolls(
        hook_pool,
        1,
        f"{seed_str}|v12-hook",
        ledger=ledger,
        ledger_key="used_hook_visuals",
    )[0]

    def _pick_beat(exclude: set[str], salt: str) -> Path:
        candidates = [p for p in hf_pool if p.name not in exclude]
        if not candidates:
            # Smaller pools reuse a clip, preferring one that is not the previous beat.
            prev = risk_broll.name if salt == "outro" else hook_broll.name
            candidates = [p for p in hf_pool if p.name != prev] or list(hf_pool)
        return v9.pick_non_repeating_brolls(
            candidates,
            1,
            f"{seed_str}|v12-{salt}",
            ledger=ledger,
            ledger_key="used_brolls",
        )[0]

    risk_broll = _pick_beat({hook_broll.name}, "risk")
    outro_broll = _pick_beat({hook_broll.name, risk_broll.name}, "outro")
    return hook_broll, risk_broll, outro_broll


def _broll_zoom_bg_filter(
    duration: float,
    zoom_end: float = 1.10,
    src: Path | str | None = None,
) -> str:
    n_frames = max(int(round(duration * FPS)), 1)
    dz = (zoom_end - 1.0) / n_frames
    grade = BRIGHT_BROLL_GRADE if is_bright_morning_broll(src) else vr.LUXURY_BROLL_GRADE
    return (
        f"scale={VW}:{VH}:force_original_aspect_ratio=increase,"
        f"crop={VW}:{VH},setsar=1,fps={FPS},{grade},"
        f"zoompan=z='min({zoom_end:.3f},1+{dz:.6f}*on)':"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d=1:s={VW}x{VH}:fps={FPS},"
        f"trim=0:{duration:.3f},setpts=PTS-STARTPTS"
    )


def _chart_bg_filter(duration: float) -> str:
    return (
        f"scale={VW}:1030:force_original_aspect_ratio=decrease,"
        f"pad={VW}:{VH}:(ow-iw)/2:246:color=0x070B12,setsar=1,fps={FPS},"
        f"trim=0:{duration:.3f},setpts=PTS-STARTPTS"
    )


def _pipe_rgba_frames_over_video(
    bg_mp4: Path,
    out_mp4: Path,
    duration: float,
    frame_fn,
    *,
    bg_filter: str,
) -> Path:
    n_frames = max(int(round(duration * FPS)), 1)
    cmd = [
        se.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-stream_loop", "-1", "-i", str(bg_mp4),
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgba",
        "-s", f"{VW}x{VH}", "-r", str(FPS), "-i", "pipe:0",
        "-filter_complex",
        f"[0:v]{bg_filter}[bg];"
        f"[bg][1:v]overlay=0:0:shortest=1,fps={FPS},format=yuv420p[v]",
        "-map", "[v]", "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-profile:v", "high",
        "-r", str(FPS), "-t", f"{duration:.3f}", str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for fi in range(n_frames):
            t = fi / FPS
            frame = frame_fn(fi, t)
            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        rc = proc.wait(timeout=180)
        if rc != 0:
            raise RuntimeError(f"ffmpeg v12 overlay pipe failed (rc={rc}) for {out_mp4.name}")
    return out_mp4


# ---------------------------------------------------------------------------
# Beat 1: 0.0-3.5s Instant Tension Hook + Animated 09:30:00 Clock + Split Cards
# ---------------------------------------------------------------------------
def _talking_hook_bg_filter(duration: float) -> str:
    """Keep the bright-morning talking clip sharp; HUD scrims handle caption contrast."""
    return (
        f"scale={VW}:{VH}:force_original_aspect_ratio=increase,"
        f"crop={VW}:{VH},setsar=1,fps={FPS},"
        f"eq=contrast=1.02:saturation=1.04:brightness=0.01,"
        f"trim=0:{duration:.3f},setpts=PTS-STARTPTS"
    )


def _render_v12_beat1_hook(
    bg_mp4: Path,
    script: dict[str, Any],
    duration: float,
    out_mp4: Path,
    talking: bool = False,
) -> Path:
    recap_badge = script["recap_badge"]
    win_rate_pill = script.get("win_rate_pill")
    disclaimer = script["disclaimer"]
    split_start = min(1.35, duration * 0.38)

    def make_frame(_fi: int, t: float) -> Image.Image:
        img = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        if talking:
            # Light scrims keep Andres visible while HUD / captions stay readable.
            for y in range(0, 220):
                alpha = int(150 * (1 - y / 220) ** 1.05)
                d.line([(0, y), (VW, y)], fill=(6, 10, 18, alpha))
            for y in range(1280, VH):
                frac = (y - 1280) / (VH - 1280)
                d.line([(0, y), (VW, y)], fill=(6, 10, 18, int(210 * (frac ** 0.85))))
            _draw_top_hud(d, recap_badge, win_rate_pill)
            _draw_step_tracker(d, completed_steps=0, active_step=1, pulse_t=t)
            headline = str(script.get("hook_headline") or "FILTRO VG DEL COACH")
            f_h = vr._fit_font(d, headline, 820, 54, 32)
            _draw_centered_text(d, SAFE_CX, 1328, headline, f_h, (*WHITE, 255), stroke_w=4)
            vr._draw_disclaimer(d, disclaimer)
            return img
        d.rectangle([0, 0, VW, VH], fill=(6, 10, 18, 125))
        _draw_vignette_bands(d, heavy_top=True)
        _draw_top_hud(d, recap_badge, win_rate_pill)
        _draw_step_tracker(d, completed_steps=0, active_step=1, pulse_t=t)

        # Animated Digital NY Open Clock: ticks 09:29:59 -> 09:30:00 at t=0.68s
        hit_930 = t >= 0.68
        clock_str = "09:30:00" if hit_930 else "09:29:59"
        clock_accent = GOLD_BRIGHT if hit_930 else CRIMSON
        clock_glow = 0.55 + 0.45 * math.sin(t * 10.0) if hit_930 else 0.7

        cx0, cx1 = 108, 862
        cy0, cy1 = 268, 478
        d.rounded_rectangle(
            [cx0, cy0, cx1, cy1],
            radius=30,
            fill=(10, 16, 28, 242),
            outline=(*clock_accent, int(190 + 65 * clock_glow)),
            width=6 if hit_930 else 4,
        )
        f_lbl = vr._font(24)
        lbl_txt = "APERTURA NUEVA YORK · EN VIVO" if hit_930 else "APERTURA NUEVA YORK"
        _draw_centered_text(d, SAFE_CX, cy0 + 22, lbl_txt, f_lbl, (*clock_accent, 255))

        f_clk = vr._fit_font(d, clock_str, 680, 118, 72)
        _draw_centered_text(
            d, SAFE_CX, cy0 + 68, clock_str, f_clk, (*WHITE, 255),
            stroke_w=4, stroke_fill=(6, 10, 18, 255),
        )

        # Bold kinetic tension headline (y=514..668)
        h1 = "2 MARCAN COMPRA"
        h2 = "1 ES TRAMPA"
        f_h1 = vr._fit_font(d, h1, 800, 62, 38)
        f_h2 = vr._fit_font(d, h2, 800, 74, 46)
        _draw_centered_text(d, SAFE_CX, 514, h1, f_h1, (*WHITE, 255), stroke_w=5)
        _draw_centered_text(d, SAFE_CX, 588, h2, f_h2, (*CRIMSON, 255), stroke_w=5)

        # Rapid Beat 1B punch-in: Split Comparison Cards (y=712..1084)
        p_split = _ease_out_back(min(1.0, max(0.0, (t - split_start) / 0.32))) if t >= split_start else 0.0
        card_a = 245 if t >= split_start else int(185 + 60 * min(1.0, t / 0.35))
        y_shift = int((1.0 - p_split) * 24) if t >= split_start else 12

        # Left card: SPX SOLO = TRAMPA (X)
        lx0, lx1 = 76, 468
        ly0, ly1 = 716 + y_shift, 1068 + y_shift
        d.rounded_rectangle(
            [lx0, ly0, lx1, ly1],
            radius=28,
            fill=(*CRIMSON_DARK, card_a),
            outline=(*CRIMSON, 255),
            width=5,
        )
        _draw_x_icon(d, (lx0 + lx1) // 2, ly0 + 78, r=42, bg=(*CRIMSON, 255))
        fl1 = vr._fit_font(d, "SPX SOLO", 340, 44, 26)
        fl2 = vr._fit_font(d, "TRAMPA", 340, 50, 30)
        _draw_centered_text(d, (lx0 + lx1) // 2, ly0 + 150, "SPX SOLO", fl1, (254, 226, 226, 255))
        _draw_centered_text(d, (lx0 + lx1) // 2, ly0 + 216, "TRAMPA", fl2, (*CRIMSON, 255), stroke_w=3)
        fl3 = vr._font(22)
        _draw_centered_text(d, (lx0 + lx1) // 2, ly0 + 286, "SIN CONFIRMACIÓN", fl3, (252, 165, 165, 235))

        # Right card: ¿CUÁL CONFIRMA? (?)
        rx0, rx1 = 502, 894
        ry0, ry1 = 716 + y_shift, 1068 + y_shift
        d.rounded_rectangle(
            [rx0, ry0, rx1, ry1],
            radius=28,
            fill=(16, 44, 34, card_a),
            outline=(*GOLD_BRIGHT, 255),
            width=5,
        )
        _draw_question_icon(d, (rx0 + rx1) // 2, ry0 + 78, r=42, bg=(*GOLD_BRIGHT, 255))
        fr1 = vr._fit_font(d, "2 ÍNDICES", 340, 44, 26)
        fr2 = vr._fit_font(d, "¿CUÁL ENTRA?", 340, 44, 24)
        _draw_centered_text(d, (rx0 + rx1) // 2, ry0 + 150, "2 ÍNDICES", fr1, (*WHITE, 255))
        _draw_centered_text(d, (rx0 + rx1) // 2, ry0 + 218, "¿CUÁL ENTRA?", fr2, (*GOLD_BRIGHT, 255), stroke_w=3)
        fr3 = vr._font(22)
        _draw_centered_text(d, (rx0 + rx1) // 2, ry0 + 286, "3 FILTROS REALES", fr3, (187, 247, 208, 245))

        # Curiosity badge above caption band (y=1148..1236)
        d.rounded_rectangle(
            [156, 1148, 814, 1236],
            radius=22,
            fill=(12, 18, 30, 238),
            outline=(*GOLD, 230),
            width=3,
        )
        fq = vr._fit_font(d, "MIRA LOS 3 FILTROS AHORA", 620, 30, 20)
        _draw_centered_text(d, SAFE_CX, 1176, "MIRA LOS 3 FILTROS AHORA", fq, (*GOLD_BRIGHT, 255))

        vr._draw_disclaimer(d, disclaimer)
        return img

    bg_filter = (
        _talking_hook_bg_filter(duration)
        if talking
        else _broll_zoom_bg_filter(duration, zoom_end=1.10, src=bg_mp4)
    )
    return _pipe_rgba_frames_over_video(
        bg_mp4, out_mp4, duration, make_frame,
        bg_filter=bg_filter,
    )


# ---------------------------------------------------------------------------
# Beat 2: Paso 1 — Doble Confirmación (Real Coach Zuri SPX Chart + 92,7% Attr)
# ---------------------------------------------------------------------------
def _render_v12_beat2_confirm(
    chart_mp4: Path,
    script: dict[str, Any],
    duration: float,
    out_mp4: Path,
) -> Path:
    recap_badge = script["recap_badge"]
    win_rate = script.get("win_rate")
    win_rate_pill = script.get("win_rate_pill")
    disclaimer = script["disclaimer"]
    t_sub2 = duration * 0.36
    t_lock = max(duration - 1.55, duration * 0.74)

    def make_frame(_fi: int, t: float) -> Image.Image:
        img = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        _draw_vignette_bands(d)
        _draw_top_hud(d, recap_badge, win_rate_pill)

        step1_done = t >= t_lock
        _draw_step_tracker(
            d,
            completed_steps=1 if step1_done else 0,
            active_step=None if step1_done else 1,
            pulse_t=t,
        )

        border_col = EMERALD if step1_done else GOLD
        d.rounded_rectangle([24, 244, VW - 24, 1278], radius=18, outline=(*border_col, 210), width=4)

        # Sub-beat 2A: Attribution / Step 1 Banner
        if t < t_sub2:
            p = _ease_out_cubic(min(1.0, t / 0.25))
            d.rounded_rectangle(
                [SAFE_X_LEFT, 264, SAFE_X_RIGHT, 384],
                radius=22,
                fill=(10, 18, 30, int(242 * p)),
                outline=(*GOLD_BRIGHT, int(255 * p)),
                width=4,
            )
            if win_rate:
                val_es = str(win_rate["value_pct"]).replace(".", ",")
                top_line = f"RÉCORD REPORTADO EN CLASE: {val_es}%"
                sub_line = "COACH ZURI · 3 FILTROS DE CONFIRMACIÓN"
            else:
                top_line = "PASO 1 · DOBLE CONFIRMACIÓN"
                sub_line = "NUNCA OPERES SPX SOLO A LAS 9:30"
            ft = vr._fit_font(d, top_line, 790, 34, 22)
            fs = vr._fit_font(d, sub_line, 790, 23, 16)
            _draw_centered_text(d, SAFE_CX, 282, top_line, ft, (*GOLD_BRIGHT, int(255 * p)))
            _draw_centered_text(d, SAFE_CX, 334, sub_line, fs, (*WHITE, int(240 * p)))

        # Sub-beat 2B: Animated Signal Pairing Overlay
        if t >= t_sub2 and not step1_done:
            p = _ease_out_back(min(1.0, (t - t_sub2) / 0.30))
            d.rounded_rectangle(
                [SAFE_X_LEFT, 264, SAFE_X_RIGHT, 428],
                radius=24,
                fill=(10, 18, 30, 245),
                outline=(*EMERALD, 255),
                width=4,
            )
            d.rounded_rectangle([88, 284, 308, 352], radius=16, fill=(24, 40, 66, 255), outline=(*GOLD, 255), width=3)
            _draw_centered_text(d, 198, 300, "SPX", vr._font(34), (*GOLD_BRIGHT, 255))

            _draw_centered_text(d, 346, 296, "+", vr._font(42), (*EMERALD, 255))

            d.rounded_rectangle([384, 284, 882, 352], radius=16, fill=(16, 72, 44, 255), outline=(*EMERALD, 255), width=3)
            _draw_centered_text(d, 633, 302, "NAS100 / US30", vr._fit_font(d, "NAS100 / US30", 450, 32, 22), (*WHITE, 255))

            f_sig = vr._fit_font(d, "MISMA SEÑAL: ATM + ATM  ·  VG + VG", 780, 28, 18)
            _draw_centered_text(d, SAFE_CX, 374, "MISMA SEÑAL: ATM + ATM  ·  VG + VG", f_sig, (*GOLD_BRIGHT, 255))

            bounce = int(10 * math.sin(t * 7.0))
            _draw_arrow_pointer(d, 260, 442, 340, 560 + bounce, (*GOLD_BRIGHT, int(245 * min(1.0, p))), width=8, head_len=26)
            _draw_arrow_pointer(d, 710, 442, 620, 560 - bounce, (*EMERALD, int(245 * min(1.0, p))), width=8, head_len=26)

        # Sub-beat 2C: Step 1 Lock-In Card
        if step1_done:
            p = _ease_out_cubic(min(1.0, (t - t_lock) / 0.22))
            d.rounded_rectangle(
                [100, 1086, 870, 1246],
                radius=26,
                fill=(12, 64, 38, int(245 * p)),
                outline=(*EMERALD, int(255 * p)),
                width=5,
            )
            _draw_check_icon(d, 168, 1166, r=34, bg=(*EMERALD, int(255 * p)))
            f1 = vr._fit_font(d, "PASO 1 LISTO", 560, 40, 26)
            f2 = vr._fit_font(d, "2 ÍNDICES ALINEADOS · ATM O VG", 600, 26, 18)
            d.text((224, 1118), "PASO 1 LISTO", font=f1, fill=(*WHITE, int(255 * p)))
            d.text((224, 1176), "2 ÍNDICES ALINEADOS · ATM O VG", font=f2, fill=(187, 247, 208, int(255 * p)))

        vr._draw_disclaimer(d, disclaimer)
        return img

    return _pipe_rgba_frames_over_video(
        chart_mp4, out_mp4, duration, make_frame,
        bg_filter=_chart_bg_filter(duration),
    )


# ---------------------------------------------------------------------------
# Beat 3: Paso 2 — La Trampa vs El Retroceso (Real NAS100 ATM Chart)
# ---------------------------------------------------------------------------
def _render_v12_beat3_pullback(
    chart_mp4: Path,
    script: dict[str, Any],
    duration: float,
    out_mp4: Path,
) -> Path:
    recap_badge = script["recap_badge"]
    win_rate_pill = script.get("win_rate_pill")
    disclaimer = script["disclaimer"]
    t_shift = duration * 0.42
    t_lock = max(duration - 1.35, duration * 0.75)

    def make_frame(_fi: int, t: float) -> Image.Image:
        img = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        _draw_vignette_bands(d)
        _draw_top_hud(d, recap_badge, win_rate_pill)

        step2_done = t >= t_lock
        _draw_step_tracker(
            d,
            completed_steps=2 if step2_done else 1,
            active_step=None if step2_done else 2,
            pulse_t=t,
        )

        b_col = CRIMSON if t < t_shift else EMERALD
        d.rounded_rectangle([24, 244, VW - 24, 1278], radius=18, outline=(*b_col, 220), width=4)

        left_active = t < t_shift
        right_active = t >= t_shift

        # Left half: PERSEGUIR VELA (X)
        d.rounded_rectangle(
            [SAFE_X_LEFT, 264, 474, 418],
            radius=22,
            fill=(*CRIMSON_DARK, 248 if left_active else 150),
            outline=(*CRIMSON, 255 if left_active else 120),
            width=5 if left_active else 2,
        )
        _draw_x_icon(d, 114, 341, r=28, bg=(*CRIMSON, 255 if left_active else 150))
        fl1 = vr._fit_font(d, "PERSEGUIR VELA", 290, 28, 18)
        fl2 = vr._fit_font(d, "TRAMPA", 290, 32, 20)
        d.text((158, 298), "PERSEGUIR VELA", font=fl1, fill=(254, 226, 226, 255 if left_active else 150))
        d.text((158, 344), "TRAMPA", font=fl2, fill=(*CRIMSON, 255 if left_active else 150))

        # Right half: CIERRE + RETROCESO (check)
        d.rounded_rectangle(
            [494, 264, SAFE_X_RIGHT, 418],
            radius=22,
            fill=(*EMERALD_DARK, 248 if right_active else 135),
            outline=(*EMERALD, 255 if right_active else 110),
            width=5 if right_active else 2,
        )
        _draw_check_icon(d, 548, 341, r=28, bg=(*EMERALD, 255 if right_active else 135))
        fr1 = vr._fit_font(d, "CIERRE +", 290, 28, 18)
        fr2 = vr._fit_font(d, "RETROCESO", 290, 32, 20)
        d.text((592, 298), "CIERRE +", font=fr1, fill=(236, 255, 242, 255 if right_active else 145))
        d.text((592, 344), "RETROCESO", font=fr2, fill=(*EMERALD, 255 if right_active else 145))

        if right_active:
            pulse = 0.5 + 0.5 * math.sin(t * 7.5)
            zx0, zy0, zx1, zy1 = 300, 640, 740, 820
            d.rounded_rectangle(
                [zx0, zy0, zx1, zy1],
                radius=20,
                fill=(34, 197, 94, int(36 + 26 * pulse)),
                outline=(*EMERALD, int(200 + 55 * pulse)),
                width=5,
            )
            fz = vr._fit_font(d, "ZONA DE RETROCESO · NAS100 ATM", 410, 22, 15)
            _draw_centered_text(d, (zx0 + zx1) // 2, zy0 - 36, "ZONA DE RETROCESO · NAS100 ATM", fz, (*GOLD_BRIGHT, 255), stroke_w=3)
            _draw_arrow_pointer(d, 520, 444, 520, zy0 - 44, (*EMERALD, 245), width=8, head_len=24)

        if step2_done:
            p = _ease_out_cubic(min(1.0, (t - t_lock) / 0.22))
            d.rounded_rectangle(
                [100, 1086, 870, 1246],
                radius=26,
                fill=(12, 64, 38, int(245 * p)),
                outline=(*EMERALD, int(255 * p)),
                width=5,
            )
            _draw_check_icon(d, 168, 1166, r=34, bg=(*EMERALD, int(255 * p)))
            f1 = vr._fit_font(d, "PASO 2 LISTO", 560, 40, 26)
            f2 = vr._fit_font(d, "ESPERA CIERRE Y RETROCESO", 600, 26, 18)
            d.text((224, 1118), "PASO 2 LISTO", font=f1, fill=(*WHITE, int(255 * p)))
            d.text((224, 1176), "ESPERA CIERRE Y RETROCESO", font=f2, fill=(187, 247, 208, int(255 * p)))

        vr._draw_disclaimer(d, disclaimer)
        return img

    return _pipe_rgba_frames_over_video(
        chart_mp4, out_mp4, duration, make_frame,
        bg_filter=_chart_bg_filter(duration),
    )


# ---------------------------------------------------------------------------
# Beat 4: Paso 3 — El Payoff: Animated 1% Risk Meter + 3/3 COMPLETO
# ---------------------------------------------------------------------------
def _render_v12_beat4_risk_meter(
    bg_mp4: Path,
    script: dict[str, Any],
    duration: float,
    out_mp4: Path,
) -> Path:
    recap_badge = script["recap_badge"]
    win_rate_pill = script.get("win_rate_pill")
    disclaimer = script["disclaimer"]
    t_lot = duration * 0.48
    t_done = duration * 0.72

    def make_frame(_fi: int, t: float) -> Image.Image:
        img = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, VW, VH], fill=(6, 10, 18, 148))
        _draw_vignette_bands(d, heavy_top=True)
        _draw_top_hud(d, recap_badge, win_rate_pill)

        all_done = t >= t_done
        _draw_step_tracker(
            d,
            completed_steps=3 if all_done else 2,
            active_step=None if all_done else 3,
            pulse_t=t,
        )

        f_top = vr._fit_font(d, "PASO 3 · MEDIDOR DE RIESGO 1%", 820, 42, 26)
        _draw_centered_text(d, SAFE_CX, 262, "PASO 3 · MEDIDOR DE RIESGO 1%", f_top, (*GOLD_BRIGHT, 255), stroke_w=4)

        cx0, cx1 = 76, 894
        cy0, cy1 = 338, 1046
        d.rounded_rectangle(
            [cx0, cy0, cx1, cy1],
            radius=32,
            fill=(11, 17, 29, 246),
            outline=(*(EMERALD if all_done else GOLD), 255),
            width=5,
        )

        # Animated Risk Meter Gauge Bar (y=398..466)
        gx0, gx1 = 122, 848
        gy0, gy1 = 398, 466
        gw = gx1 - gx0
        d.rounded_rectangle([gx0, gy0, gx1, gy1], radius=22, fill=(24, 32, 48, 255), outline=(72, 86, 110, 220), width=3)

        safe_end = gx0 + int(gw * 0.34)
        fill_p = _ease_out_cubic(min(1.0, t / 0.85))
        cur_x = gx0 + int((safe_end - gx0) * fill_p)
        if cur_x > gx0 + 10:
            d.rounded_rectangle([gx0 + 3, gy0 + 3, cur_x, gy1 - 3], radius=18, fill=(*EMERALD, 255))
        d.rounded_rectangle([safe_end + 8, gy0 + 6, gx1 - 6, gy1 - 6], radius=14, fill=(92, 22, 28, 185))
        _draw_check_icon(d, gx0 + 34, (gy0 + gy1) // 2, r=16, bg=(14, 96, 52, 255))
        d.text((gx0 + 60, gy0 + 19), "1% SEGURO", font=vr._font(23), fill=(*WHITE, 255))
        _draw_x_icon(d, safe_end + 36, (gy0 + gy1) // 2, r=16, bg=(*CRIMSON, 255))
        _draw_centered_text(d, (safe_end + 52 + gx1) // 2, gy0 + 19, "3% - 5% PELIGRO", vr._font(24), (252, 165, 165, 235))

        rows = [
            ("CUENTA", "$1,000", WHITE, True, 520),
            ("RIESGO MÁX (1%)", "$10", GOLD_BRIGHT, t >= 0.35, 678),
            ("LOTE EXACTO", "0.10 LOTES", EMERALD, t >= t_lot, 836),
        ]
        for label, value, val_col, visible, ry in rows:
            if not visible:
                continue
            d.rounded_rectangle(
                [122, ry, 848, ry + 132],
                radius=22,
                fill=(18, 27, 44, 245) if label != "LOTE EXACTO" else (14, 62, 38, 248),
                outline=(*val_col, 235),
                width=4 if label == "LOTE EXACTO" else 3,
            )
            fl = vr._fit_font(d, label, 350, 30, 20)
            fv = vr._fit_font(d, value, 340, 56, 34)
            d.text((156, ry + 48), label, font=fl, fill=(*SLATE, 255))
            bbv = d.textbbox((0, 0), value, font=fv)
            vx = 814 - (bbv[2] - bbv[0])
            d.text((vx, ry + 34), value, font=fv, fill=(*val_col, 255))

        if all_done:
            p = _ease_out_back(min(1.0, (t - t_done) / 0.28))
            d.rounded_rectangle(
                [126, 1088, 844, 1226],
                radius=26,
                fill=(16, 86, 48, int(250 * min(1.0, p))),
                outline=(*EMERALD, 255),
                width=5,
            )
            _draw_check_icon(d, 194, 1157, r=34, bg=(*EMERALD, 255))
            fc = vr._fit_font(d, "3 / 3 COMPLETO · FILTRO LISTO", 590, 34, 22)
            d.text((250, 1138), "3 / 3 COMPLETO · FILTRO LISTO", font=fc, fill=(*WHITE, 255))

        vr._draw_disclaimer(d, disclaimer)
        return img

    return _pipe_rgba_frames_over_video(
        bg_mp4, out_mp4, duration, make_frame,
        bg_filter=_broll_zoom_bg_filter(duration, zoom_end=1.10, src=bg_mp4),
    )


# ---------------------------------------------------------------------------
# Beat 5: Cierre Seco + Loop (3/3 Lit + CTA "CALCULADORA GRATIS EN EL PERFIL")
# ---------------------------------------------------------------------------
OUTRO_CTA_PRIMARY_V12 = "SESIÓN GRATIS EN INGLÉS (EN VIVO)"
OUTRO_CTA_SECONDARY_V12 = "CALCULADORA Y ENLACE EN EL PERFIL"
# Layout bounds of the outro card (all inside x=60..910 safe zone, below the step
# tracker y<=214 and above the burned captions around y=1445).
OUTRO_CARD_V12 = (76, 292, 894, 1236)


def _render_v12_beat5_outro(
    bg_mp4: Path,
    script: dict[str, Any],
    duration: float,
    out_mp4: Path,
) -> Path:
    recap_badge = script["recap_badge"]
    win_rate_pill = script.get("win_rate_pill")
    disclaimer = script["disclaimer"]
    title = script["outro_title"]
    bullets = script["outro_bullets"]
    cta = script.get("outro_cta") or OUTRO_CTA_PRIMARY_V12
    cta_sub = script.get("outro_cta_sub") or OUTRO_CTA_SECONDARY_V12
    cx0, cy0, cx1, cy1 = OUTRO_CARD_V12

    def make_frame(_fi: int, t: float) -> Image.Image:
        img = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, VW, VH], fill=(6, 10, 18, 150))
        _draw_vignette_bands(d, heavy_top=True)
        _draw_top_hud(d, recap_badge, win_rate_pill)
        _draw_step_tracker(d, completed_steps=3, active_step=None, pulse_t=t)

        d.rounded_rectangle(
            [cx0, cy0, cx1, cy1],
            radius=34,
            fill=(11, 17, 29, 245),
            outline=(*GOLD_BRIGHT, 245),
            width=5,
        )

        news_pill = script.get("announcement_pill")
        if news_pill:
            f_kicker = vr._fit_font(d, news_pill, 520, 28, 18)
            kb = d.textbbox((0, 0), news_pill, font=f_kicker)
            kw = kb[2] - kb[0]
            is_tool = str((script.get("announcement") or {}).get("category")) == "tool_update"
            accent = EMERALD if is_tool else GOLD_BRIGHT
            d.rounded_rectangle(
                [SAFE_CX - kw // 2 - 26, 314, SAFE_CX + kw // 2 + 26, 362],
                radius=22,
                fill=(12, 54, 34, 245) if is_tool else (48, 36, 8, 245),
                outline=(*accent, 250),
                width=3,
            )
            _draw_centered_text(d, SAFE_CX, 323, news_pill, f_kicker, (*accent, 255))
        else:
            f_kicker = vr._font(28)
            _draw_centered_text(d, SAFE_CX, 326, "MERCADO 930 · RESUMEN 3/3", f_kicker, (*GOLD_BRIGHT, 255))

        f_t = vr._fit_font(d, title, 750, 60, 36)
        _draw_centered_text(d, SAFE_CX, 376, title, f_t, (*WHITE, 255), stroke_w=3)

        by = 486
        row_h, row_gap = 104, 18
        for item in bullets:
            d.rounded_rectangle(
                [122, by, 848, by + row_h],
                radius=20,
                fill=(16, 28, 44, 240),
                outline=(*EMERALD, 220),
                width=3,
            )
            _draw_check_icon(d, 172, by + row_h // 2, r=24, bg=(*EMERALD, 255))
            fb = vr._fit_font(d, item, 610, 32, 20)
            fb_box = d.textbbox((0, 0), item, font=fb)
            d.text((216, by + (row_h - (fb_box[3] - fb_box[1])) // 2 - fb_box[1]), item, font=fb, fill=(*WHITE, 255))
            by += row_h + row_gap

        pulse = 0.5 + 0.5 * math.sin(t * 6.5)
        cta_top, cta_bot = 872, 1204
        d.rounded_rectangle(
            [112, cta_top, 858, cta_bot],
            radius=28,
            fill=(20, 124, 66, 255),
            outline=(*EMERALD, int(210 + 45 * pulse)),
            width=5,
        )
        fc = vr._fit_font(d, cta, 690, 46, 26)
        _draw_centered_text(d, SAFE_CX, cta_top + 34, cta, fc, (*WHITE, 255), stroke_w=2)
        d.line([170, cta_top + 118, 800, cta_top + 118], fill=(214, 255, 228, 170), width=3)
        fs = vr._fit_font(d, cta_sub, 660, 36, 22)
        _draw_centered_text(d, SAFE_CX, cta_top + 146, cta_sub, fs, (236, 255, 242, 255))
        # Small down-chevron pointing to "el perfil" link area (purely graphic)
        ch_y = cta_top + 222
        d.polygon(
            [(SAFE_CX - 26, ch_y), (SAFE_CX + 26, ch_y), (SAFE_CX, ch_y + 26)],
            fill=(*GOLD_BRIGHT, 255),
        )

        vr._draw_disclaimer(d, disclaimer)
        return img

    return _pipe_rgba_frames_over_video(
        bg_mp4, out_mp4, duration, make_frame,
        bg_filter=_broll_zoom_bg_filter(duration, zoom_end=1.08, src=bg_mp4),
    )


# ---------------------------------------------------------------------------
# Cover Poster (1080x1920)
# ---------------------------------------------------------------------------
def generate_v12_cover_image(
    hook_broll: Path,
    chart_clip: Path,
    script: dict[str, Any],
    dest_png: Path,
    work: Path,
) -> Path:
    bg_png = vr._extract_frame_png(hook_broll, work / "v12_cover_bg.png", ss=0.8)
    ch_png = vr._extract_frame_png(chart_clip, work / "v12_cover_chart.png", ss=1.5)

    bg = Image.open(bg_png).convert("RGB")
    bg = ImageOps.fit(bg, (VW, VH), method=Image.LANCZOS).convert("RGBA")
    d = ImageDraw.Draw(bg)
    d.rectangle([0, 0, VW, VH], fill=(6, 10, 18, 168))
    _draw_top_hud(d, script["recap_badge"], script.get("win_rate_pill"))

    d.rounded_rectangle([140, 178, 830, 336], radius=28, fill=(10, 16, 28, 245), outline=(*GOLD_BRIGHT, 255), width=5)
    f_clk = vr._fit_font(d, "09:30:00", 620, 106, 64)
    _draw_centered_text(d, SAFE_CX, 198, "09:30:00", f_clk, (*GOLD_BRIGHT, 255), stroke_w=4)

    f1 = vr._fit_font(d, "2 MARCAN COMPRA", 820, 68, 42)
    f2 = vr._fit_font(d, "1 ES TRAMPA", 820, 82, 50)
    _draw_centered_text(d, SAFE_CX, 376, "2 MARCAN COMPRA", f1, (*WHITE, 255), stroke_w=5)
    _draw_centered_text(d, SAFE_CX, 464, "1 ES TRAMPA", f2, (*CRIMSON, 255), stroke_w=5)

    ch = Image.open(ch_png).convert("RGB").resize((790, 540), Image.LANCZOS).convert("RGBA")
    mask = Image.new("L", (790, 540), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, 790, 540], radius=26, fill=255)
    ix = SAFE_CX - 395
    iy = 602
    d.rounded_rectangle([ix - 6, iy - 6, ix + 796, iy + 546], radius=30, fill=(*GOLD_BRIGHT, 250))
    bg.paste(ch, (ix, iy), mask)

    d.rounded_rectangle([90, 1200, 466, 1316], radius=22, fill=(*CRIMSON_DARK, 248), outline=(*CRIMSON, 255), width=4)
    _draw_x_icon(d, 148, 1258, r=24, bg=(*CRIMSON, 255))
    d.text((188, 1236), "SPX SOLO", font=vr._fit_font(d, "SPX SOLO", 250, 38, 24), fill=(254, 226, 226, 255))

    d.rounded_rectangle([504, 1200, 880, 1316], radius=22, fill=(*EMERALD_DARK, 250), outline=(*EMERALD, 255), width=4)
    _draw_check_icon(d, 562, 1258, r=24, bg=(*EMERALD, 255))
    d.text((602, 1236), "3 FILTROS", font=vr._fit_font(d, "3 FILTROS", 250, 38, 24), fill=(236, 255, 242, 255))

    vr._draw_disclaimer(d, script["disclaimer"])
    dest_png = Path(dest_png)
    dest_png.parent.mkdir(parents=True, exist_ok=True)
    bg.convert("RGB").save(dest_png, format="PNG")
    return dest_png


# ---------------------------------------------------------------------------
# 2-Pass Broadcast Audio Mastering (-14.0 LUFS, <= -1.0 dBTP)
# ---------------------------------------------------------------------------
def _mix_v12_mrbeast_audio_2pass(
    master_vo: Path,
    music: Path,
    whoosh: Path,
    pop: Path,
    tick: Path,
    thud: Path,
    chime: Path,
    *,
    whoosh_times: list[float],
    pop_times: list[float],
    tick_times: list[float],
    thud_times: list[float],
    chime_times: list[float],
    total_d: float,
    work: Path,
    out_wav: Path,
) -> Path:
    pre_mix = work / "v12_pre_loudnorm.wav"
    inputs = [
        "-i", str(master_vo),
        "-stream_loop", "-1", "-i", str(music),
        "-i", str(whoosh),
        "-i", str(pop),
        "-i", str(tick),
        "-i", str(thud),
        "-i", str(chime),
    ]
    fc_parts = [
        f"[0:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:{total_d:.3f},"
        "highpass=f=85,equalizer=f=180:width_type=o:width=1.2:g=2.0,"
        "equalizer=f=3200:width_type=o:width=1.5:g=1.8,"
        "acompressor=threshold=-18dB:ratio=3:attack=8:release=120:makeup=2,"
        "alimiter=limit=-1.5dB,asplit=2[vo_mix][vo_sc]",
        f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.11,"
        f"afade=t=in:st=0:d=0.30,afade=t=out:st={max(0.0, total_d - 0.45):.3f}:d=0.45,"
        f"atrim=0:{total_d:.3f}[bg_raw]",
        "[bg_raw][vo_sc]sidechaincompress=threshold=0.025:ratio=6:attack=25:release=300:makeup=1[bg_ducked]",
    ]
    mix_labels = ["[vo_mix]", "[bg_ducked]"]

    def _add_sfx(src_idx: int, prefix: str, times: list[float], vol: float) -> None:
        for idx, st in enumerate(times):
            if st < 0 or st > total_d - 0.05:
                continue
            ms = max(0, int(round(st * 1000)))
            lbl = f"[{prefix}{idx}]"
            fc_parts.append(f"[{src_idx}:a]aresample=48000,aformat=channel_layouts=stereo,volume={vol:.3f},adelay={ms}|{ms}{lbl}")
            mix_labels.append(lbl)

    _add_sfx(2, "sfx_w", whoosh_times, 0.14)
    _add_sfx(3, "sfx_p", pop_times, 0.14)
    _add_sfx(4, "sfx_t", tick_times, 0.16)
    _add_sfx(5, "sfx_d", thud_times, 0.16)
    _add_sfx(6, "sfx_c", chime_times, 0.17)

    fc_parts.append(
        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0,"
        f"atrim=0:{total_d:.3f}[pre]"
    )

    se.run([
        se.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        *inputs, "-filter_complex", ";".join(fc_parts),
        "-map", "[pre]", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(pre_mix),
    ], timeout=120)

    p1 = subprocess.run([
        se.ffmpeg_bin(), "-hide_banner", "-i", str(pre_mix),
        "-af", "loudnorm=I=-14:TP=-1.5:LRA=9:print_format=json",
        "-f", "null", "-",
    ], timeout=60, capture_output=True, text=True)
    m = re.search(r"\{[\s\S]*?\}", p1.stderr or "")
    if m:
        st = json.loads(m.group(0))
        ln_filter = (
            f"loudnorm=I=-14:TP=-1.5:LRA=9:linear=true:"
            f"measured_I={st['input_i']}:measured_TP={st['input_tp']}:"
            f"measured_LRA={st['input_lra']}:measured_thresh={st['input_thresh']}:"
            f"offset={st['target_offset']}"
        )
    else:
        ln_filter = "loudnorm=I=-14:TP=-1.5:LRA=9"

    se.run([
        se.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(pre_mix), "-af", ln_filter,
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out_wav),
    ], timeout=120)
    return out_wav


# ---------------------------------------------------------------------------
# Public Entry Point
# ---------------------------------------------------------------------------
def render_v12_mrbeast_cut(
    sources: dict[str, Any],
    work: Path,
    out_mp4: Path,
    *,
    class_clips: list[tuple[Path, str, float, float]],
    transcript_path: Path | str | None = None,
    win_rate: dict[str, Any] | None = None,
    source_video_id: str | None = "Or3PKqruydQ",
    seed: str | None = None,
    is_todays_session: bool = False,
    announcement: dict[str, Any] | None = None,
    ledger: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Render the standalone v12 MrBeast-style retention Spanish Short.

    is_todays_session: True only when the source class is from today (AST calendar
    date); controls "En la sesión en vivo de hoy" vs "En la última sesión en vivo"."""
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    sources_v12 = dict(sources)
    sources_v12["voice_es"] = REQUIRED_VOICE_ES

    if transcript_path and win_rate is None:
        win_rate = wre.extract_win_rate(transcript_path, source_video_id=source_video_id)

    script = build_v12_mrbeast_script(win_rate, is_todays_session=is_todays_session, announcement=announcement)
    full_script = v12_full_script(script)
    ok_copy, violations = validate_v12_spanish_copy(full_script)
    if not ok_copy:
        raise ValueError(f"v12 script failed Spanish compliance check: {violations}")

    seed_str = seed or f"{dt.date.today().isoformat()}|{source_video_id or 'Or3PKqruydQ'}|es|v12"

    hf_pool = v9.list_higgsfield_brolls()
    hook_broll, risk_broll, outro_broll = pick_v12_brolls(hf_pool, seed_str, ledger=ledger)
    speaking_hook = sh.pick_speaking_hook(
        sh.CHANNEL_VG_COACH_ES, seed=seed_str, ledger=ledger,
    )
    speaking_spec = sh.speaking_hook_spec(speaking_hook.name) if speaking_hook else None
    if speaking_hook and speaking_spec:
        # Native talking-hook audio replaces Beat 1 TTS only. Beat 2 stays on the
        # existing JorgeNeural path so "En la sesión en vivo de hoy..." is untouched.
        script = dict(script)
        script["hook_voice"] = str(speaking_spec["spoken"])
        intro = sh.intro_copy_for_clip(speaking_hook.name) or {}
        lines = intro.get("lines") or []
        if lines:
            last = lines[-1][0]["t"] if lines[-1] else script.get("hook_headline")
            script["hook_headline"] = str(last or script.get("hook_headline"))
        full_script = v12_full_script(script)
        ok_hook, hook_violations = validate_v12_spanish_copy(full_script)
        if not ok_hook:
            raise ValueError(f"v12 speaking-hook copy failed Spanish compliance: {hook_violations}")

    rates = dict(VOICE_RATES_V12_ES)
    if script.get("announcement"):
        # Keep the Short tight (~26-31s) when the class announcement line is added.
        rates.update({"hook": "+18%", "part_a": "+22%", "part_b": "+18%", "risk": "+18%", "outro": "+14%"})
    lang_key = "es"
    if speaking_hook and speaking_spec:
        hook_wav = se.extract_audio_wav(speaking_hook, work / "v12_hook_talk.wav")
        d_hook_a = se.media_duration(hook_wav)
        hook_words = sh.caption_words(str(speaking_spec["spoken"]), d_hook_a)
    else:
        hook_wav_r, hook_words, _ = se.synthesize_voice_words(script["hook_voice"], lang_key, sources_v12, work, "v12_hook_vo", rate_override=rates["hook"])
        hook_wav, d_hook_a = vr._tighten_beat_wav(hook_wav_r, hook_words, work / "v12_hook_tight.wav", pad_tail=0.06)
    part_a_wav_r, part_a_words, _ = se.synthesize_voice_words(script["part_a"], lang_key, sources_v12, work, "v12_part_a_vo", rate_override=rates["part_a"])
    part_b_wav_r, part_b_words, _ = se.synthesize_voice_words(script["part_b"], lang_key, sources_v12, work, "v12_part_b_vo", rate_override=rates["part_b"])
    risk_wav_r, risk_words, _ = se.synthesize_voice_words(script["risk_beat"], lang_key, sources_v12, work, "v12_risk_vo", rate_override=rates["risk"])
    outro_wav_r, outro_words, _ = se.synthesize_voice_words(script["outro_voice"], lang_key, sources_v12, work, "v12_outro_vo", rate_override=rates["outro"])

    part_a_wav, d_part_a = vr._tighten_beat_wav(part_a_wav_r, part_a_words, work / "v12_part_a_tight.wav", pad_tail=0.06)
    part_b_wav, d_part_b = vr._tighten_beat_wav(part_b_wav_r, part_b_words, work / "v12_part_b_tight.wav", pad_tail=0.06)
    risk_wav, d_risk_a = vr._tighten_beat_wav(risk_wav_r, risk_words, work / "v12_risk_tight.wav", pad_tail=0.06)

    outro_tight, _ = vr._tighten_beat_wav(outro_wav_r, outro_words, work / "v12_outro_tight.wav", pad_tail=0.12)
    outro_wav, d_outro_a = vr._restore_outro_tail_and_pad(
        outro_tight, work / "v12_outro_vo.mp3", work / "v12_outro_padded.wav", pad_s=OUTRO_TAIL_PAD_V12_S,
    )
    d_outro_speech = max(0.25, d_outro_a - OUTRO_TAIL_PAD_V12_S)

    xfade_d = se.fr30(XFADE_V12_S)
    d_risk_slot = max(d_risk_a, 3.60)
    timeline = plan_v12_timeline(
        {
            "hook": d_hook_a,
            "part_a": d_part_a,
            "part_b": d_part_b,
            "risk": d_risk_slot,
            "outro": d_outro_speech,
        },
        xfade_d=xfade_d,
        breath_gap=BREATH_GAP_V12_S,
        tail_pad=OUTRO_TAIL_PAD_V12_S,
    )
    seg_hook_d, seg_a_d, seg_b_d, seg_risk_d, seg_outro_d = timeline["seg_durs"]

    if not class_clips:
        raise ValueError("v12 requires at least one downloaded class clip")
    for clip in class_clips[:2]:
        if not Path(clip[0]).exists():
            raise FileNotFoundError(f"v12 class clip not found: {clip[0]}")

    src_a, panel_a, _sa, _ea = class_clips[0]
    src_b, panel_b, _sb, _eb = class_clips[1] if len(class_clips) > 1 else class_clips[0]
    zoom_a_mp4 = work / "v12_zoom_chart_a.mp4"
    zoom_b_mp4 = work / "v12_zoom_chart_b.mp4"
    v9.render_zoomed_panel_clip(src_a, zoom_a_mp4, panel=panel_a, out_w=VW, out_h=1030, duration=seg_a_d + 0.5, ss=8.0, ken_burns_zoom=1.12)
    v9.render_zoomed_panel_clip(src_b, zoom_b_mp4, panel=panel_b, out_w=VW, out_h=1030, duration=seg_b_d + 0.5, ss=10.0, ken_burns_zoom=1.12)

    cover_png = out_mp4.with_name(f"{out_mp4.stem}_cover.png")
    generate_v12_cover_image(speaking_hook or hook_broll, zoom_a_mp4, script, cover_png, work)

    s1 = _render_v12_beat1_hook(
        speaking_hook or hook_broll, script, seg_hook_d, work / "seg1_v12_hook.mp4",
        talking=bool(speaking_hook),
    )
    s2 = _render_v12_beat2_confirm(zoom_a_mp4, script, seg_a_d, work / "seg2_v12_confirm.mp4")
    s3 = _render_v12_beat3_pullback(zoom_b_mp4, script, seg_b_d, work / "seg3_v12_pullback.mp4")
    s4 = _render_v12_beat4_risk_meter(risk_broll, script, seg_risk_d, work / "seg4_v12_risk.mp4")
    s5 = _render_v12_beat5_outro(outro_broll, script, seg_outro_d, work / "seg5_v12_outro.mp4")

    concat_silent = work / "v12_xfade_silent.mp4"
    seg_specs = [(s1, seg_hook_d), (s2, seg_a_d), (s3, seg_b_d), (s4, seg_risk_d), (s5, seg_outro_d)]
    total_d, trans_times = vr._concat_with_xfade(seg_specs, ["fade", "fade", "fade", "fade"], xfade_d, concat_silent)
    t_a, t_b, t_risk, t_outro = trans_times

    slot_hook = timeline["slots"]["hook"]
    slot_a = timeline["slots"]["part_a"]
    slot_b = timeline["slots"]["part_b"]
    slot_risk = timeline["slots"]["risk"]
    slot_outro = timeline["slots"]["outro"]

    master_vo = work / "v12_master_vo.wav"
    se.assemble_delayed_voices([
        (hook_wav, slot_hook),
        (part_a_wav, slot_a),
        (part_b_wav, slot_b),
        (risk_wav, slot_risk),
        (outro_wav, slot_outro),
    ], total_d, master_vo)

    body_words = sorted(
        [(s + slot_hook, e + slot_hook, w) for s, e, w in hook_words]
        + [(s + slot_a, e + slot_a, w) for s, e, w in part_a_words]
        + [(s + slot_b, e + slot_b, w) for s, e, w in part_b_words]
        + [(s + slot_risk, e + slot_risk, w) for s, e, w in risk_words]
        + [(s + slot_outro, e + slot_outro, w) for s, e, w in outro_words if s + slot_outro < total_d - 0.05],
        key=lambda x: x[0],
    )
    burn_ass = vr.build_v9_ass(work / "v12_captions_burn.ass", body_words, total_d, caption_x=SAFE_CX, caption_y=1445)

    music, whoosh, pop, _riser, _bass_hit = se.ensure_audio_assets(work, seed=seed_str)
    tick = make_clock_tick_wav(work / "v12_clock_tick.wav")
    thud = make_muted_thud_wav(work / "v12_muted_thud.wav")
    chime = make_confirm_chime_wav(work / "v12_confirm_chime.wav")

    t_step1_lock = t_a + max(seg_a_d - 1.55, seg_a_d * 0.74)
    t_step2_lock = t_b + max(seg_b_d - 1.35, seg_b_d * 0.75)
    t_step3_lock = t_risk + seg_risk_d * 0.72

    final_audio = _mix_v12_mrbeast_audio_2pass(
        master_vo, music, whoosh, pop, tick, thud, chime,
        whoosh_times=[max(0.0, t_a - 0.03), max(0.0, t_b - 0.03), max(0.0, t_risk - 0.03), max(0.0, t_outro - 0.03)],
        pop_times=[t_a + seg_a_d * 0.36, t_b + seg_b_d * 0.42, t_risk + seg_risk_d * 0.48],
        tick_times=[0.04, 0.68],
        thud_times=[min(1.35, seg_hook_d * 0.38), t_b + 0.14],
        chime_times=[t_step1_lock, t_step2_lock, t_step3_lock],
        total_d=total_d,
        work=work,
        out_wav=work / "v12_final_mix.wav",
    )

    prog_bar_png = vr._make_progress_bar_png(work / "v12_progress_bar.png")
    ass_esc = se.ffmpeg_escape(burn_ass)
    fonts_esc = se.ffmpeg_escape(se.FONT_PATH.parent)
    se.run([
        se.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(concat_silent),
        "-loop", "1", "-framerate", str(FPS), "-i", str(prog_bar_png),
        "-i", str(final_audio),
        "-filter_complex",
        f"[0:v]ass='{ass_esc}':fontsdir='{fonts_esc}'[vc];"
        f"[1:v]format=rgba[pb];"
        f"[vc][pb]overlay=x='-W*(1-min(t/{total_d:.3f},1))':y=0:shortest=1:eof_action=repeat,fps={FPS},format=yuv420p[v]",
        "-map", "[v]", "-map", "2:a",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-profile:v", "high",
        "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-t", f"{total_d:.3f}", "-movflags", "+faststart", str(out_mp4),
    ], timeout=180)

    return {
        "out_mp4": str(out_mp4),
        "cover_png": str(cover_png),
        "duration_s": round(total_d, 3),
        "seg_durs": [round(x, 3) for x in timeline["seg_durs"]],
        "slots": {k: round(v, 3) for k, v in timeline["slots"].items()},
        "ends": {k: round(v, 3) for k, v in timeline["ends"].items()},
        "trans_times": [round(x, 3) for x in trans_times],
        "full_script": full_script,
        "word_count": len(full_script.split()),
        "voice_es": REQUIRED_VOICE_ES,
        "win_rate": script.get("win_rate"),
        "is_todays_session": bool(script.get("is_todays_session")),
        "session_line": script.get("session_line"),
        "announcement": script.get("announcement"),
        "outro_tail_pad_s": OUTRO_TAIL_PAD_V12_S,
        "hook_broll": hook_broll.name,
        "risk_broll": risk_broll.name,
        "outro_broll": outro_broll.name,
        "speaking_hook": speaking_hook.name if speaking_hook else None,
        "speaking_channel": sh.CHANNEL_VG_COACH_ES,
    }


def _prototype_default(env_name: str, rel: str) -> str | None:
    """Resolve a local prototype input without hard-coding a machine path.

    Order: env var (``env_name``) -> ``$V9_ASSETS_DIR/<rel>`` -> ``<repo>/v9-assets/<rel>``
    -> ``/workspace/v9-assets/<rel>`` (the development box). Returns None if none exist,
    so importing this module in CI never depends on box-only paths.
    """
    candidates: list[Path] = []
    if os.environ.get(env_name):
        candidates.append(Path(os.environ[env_name]))
    if os.environ.get("V9_ASSETS_DIR"):
        candidates.append(Path(os.environ["V9_ASSETS_DIR"]) / rel)
    candidates.append(Path(__file__).resolve().parent.parent / "v9-assets" / rel)
    candidates.append(Path("/workspace/v9-assets") / rel)
    for c in candidates:
        if c.exists():
            return str(c)
    return None


def _cli(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Render the v12 MrBeast-style retention Spanish Short.")
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", default=None)
    # Prototype CLI only: the daily pipeline never uses these defaults; it passes the
    # freshly downloaded class clips and this class's transcript directly.
    ap.add_argument("--chart-a", default=_prototype_default("V12_CHART_A", "class_clips/Or3PKqruydQ_spx_pair.mp4"))
    ap.add_argument("--chart-b", default=_prototype_default("V12_CHART_B", "class_clips/Or3PKqruydQ_nas_atm.mp4"))
    ap.add_argument("--transcript", default=_prototype_default("V12_TRANSCRIPT", "transcripts/Or3PKqruydQ.en.vtt"))
    ap.add_argument("--video-id", default="Or3PKqruydQ")
    ap.add_argument("--seed", default=None)
    a = ap.parse_args(argv)
    out = Path(a.out)
    work = Path(a.work) if a.work else out.parent / f"work_{out.stem}"
    sources = se.load_sources() if hasattr(se, "load_sources") else json.loads((Path(__file__).parent / "sources.json").read_text())
    missing = [n for n, v in (("--chart-a", a.chart_a), ("--chart-b", a.chart_b)) if not v or not Path(v).exists()]
    if missing:
        ap.error(f"missing prototype input(s) {missing}; pass them explicitly or set V9_ASSETS_DIR")
    res = render_v12_mrbeast_cut(
        sources, work, out,
        class_clips=[(Path(a.chart_a), "spx_3m", 0.0, 0.0), (Path(a.chart_b), "nas100_3m", 0.0, 0.0)],
        transcript_path=a.transcript if a.transcript else None,
        source_video_id=a.video_id,
        seed=a.seed,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
