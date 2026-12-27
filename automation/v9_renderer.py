#!/usr/bin/env python3
"""v10 Studio Shorts renderer (agency/editorial grade, 0 extra Higgsfield credits):
- 1-and-1 format alternation (v9_faceless editorial vs v9_avatar hybrid)
- True 30fps Kinetic Typography Hook: word-by-word ease-out scale-bounce +
  animated crimson strikethrough on solo/bad habit + emerald highlight flash on paired setup,
  with t=0.05s immediately sharp & legible inside the profile-grid safe zone
- Animated Spotlight Dimmer + directional pointer on live @vectorgames_ TradingView charts
  with true 2.5-3.5s visual pattern interrupts (Ken Burns -> Spotlight Dimmer -> 1.30x Punch-In -> Kinetic Rule Flash Card)
- Cinematic FFmpeg xfade transitions (smoothleft, zoomin, wipeleft, fadeblack) + unified dark-gold-emerald B-roll color grade
  (live TradingView charts kept crystal-sharp and ungraded)
- Dynamic per-beat Edge TTS vocal pacing (+9% Hook, +3% Teaching, -2% Risk, +6% Outro) + tight J-cut audio flow
- Protected acronyms + colored power-word karaoke captions strictly inside UI-safe margins (x <= 910, y <= 1560)
- 10px gold-to-emerald top progress bar at y=0, studio podcast vocal chain, real sidechaincompress ducking, 2-pass -14.0 LUFS
- Anti-demonetization 10 rotating YouTube title formats (EN/ES), topic cooldown, finance honesty validator
- High-budget Editorial Poster Cover PNG (1080x1920): moody Wall Street backdrop, angled/layered live TradingView chart card
  with drop shadow & emerald rim glow, giant 3-word hook typography, red/green contrast badge, and sleek EP. 01 tag
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

import clip_sync
import shorts_engine as se
import speaking_hooks as sh
import v9_highlights as v9
from brand import DISCLAIMER_EN, DISCLAIMER_ES

VW, VH, FPS = se.VW, se.VH, se.FPS

# Strict TikTok + YouTube Shorts UI-safe zone:
# - Right 170px action-button column clear (x <= 910)
# - Bottom 340px description zone clear (y <= 1580, except ultra-thin disclaimer)
SAFE_X_LEFT = 60
SAFE_X_RIGHT = 910
SAFE_W = SAFE_X_RIGHT - SAFE_X_LEFT          # 850px
SAFE_CX = (SAFE_X_LEFT + SAFE_X_RIGHT) // 2  # 485px

# Profile-grid thumbnail safe zone (x: 90..910, y: 420..1460)
GRID_X_LEFT = 90
GRID_X_RIGHT = 910
GRID_Y_TOP = 420
GRID_Y_BOT = 1460

# Unified luxury dark-gold-emerald cinema grade for Higgsfield B-rolls ONLY (live charts stay crystal-sharp!)
LUXURY_BROLL_GRADE = (
    "eq=contrast=1.08:saturation=1.06:brightness=-0.02,"
    "colorbalance=rs=-0.02:gs=0.01:bs=0.03:rm=0.02:gm=0.01:bm=-0.02:rh=0.04:gh=0.02:bh=-0.03,"
    "vignette=angle=PI/5,"
    "noise=alls=4:allf=t+u"
)

# Per-beat Edge TTS rate variation for dynamic studio vocal pacing
VOICE_RATES_V10: dict[str, str] = {
    "hook": "+9%",
    "part_a": "+3%",
    "part_b": "+3%",
    "risk": "-2%",
    "outro": "+6%",
}

# Spanish (es-MX-JorgeNeural) needs calmer, authoritative pacing so tickers
# (US30, NAS100, ATM, VG) and clauses stay crisp and easy to follow.
VOICE_RATES_V10_ES: dict[str, str] = {
    "hook": "+1%",
    "part_a": "-3%",
    "part_b": "-3%",
    "risk": "-5%",
    "outro": "-1%",
}


def voice_rates_for_lang(lang: str) -> dict[str, str]:
    """Per-beat Edge TTS rates: EN keeps the punchy studio pacing, ES is calmer."""
    return dict(VOICE_RATES_V10_ES if lang != "en" else VOICE_RATES_V10)


# v10 ES/EN glitch fix: clean scene structure
XFADE_V10_S = 0.22                 # smooth dissolve between every major scene
BREATH_GAP_V10_S = 0.30            # silence between major voice beats (never overlapping J-cuts)
RULE_FLASH_CARD_V10_S = 1.80       # rule flash card length; minus the outgoing xfade => ~1.58s fully held
OUTRO_TAIL_PAD_V10_S = 0.40        # audio+video tail after the final word so it never sounds chopped
RISK_BROLL_V10 = "hf_candlestick_momentum.mp4"   # 1% risk rule = 3D candles
OUTRO_BROLL_V10 = "hf_trader_charts_focus.mp4"   # outro = desk / monitors

# Tight ~33-36s zero-fat teaching breakdowns grounded in real class topics (EN + ES)
TOPIC_TEACHING_SCRIPTS: dict[str, dict[str, dict[str, Any]]] = {
    "spx_pairing": {
        "en": {
            "contrast": ("SPX SOLO", "SPX + NAS100"),
            "step_a": "STEP 1/2",
            "step_b": "STEP 2/2",
            "step_risk": "RISK RULE",
            "callout_a": ("SPX + NAS100 ALIGNED", "PAIR DIRECTION FOR HIGHER ACCURACY"),
            "callout_b": ("WAIT FOR PULLBACK", "ATM CARRIES A WIDER RANGE"),
            "callout_risk": ("1% MAX RISK", "PROTECT CAPITAL FIRST"),
            "flash_a": ("PAIR DIRECTION", "HIGHER ACCURACY"),
            "flash_b": ("WIDER RANGE", "WAIT FOR PULLBACK"),
            "part_a": (
                "Look at this live S P X setup from class. "
                "Solo, S P X flips between U S thirty and Nas one hundred. "
                "Pair it with an A T M or V G signal moving the same way, and your accuracy jumps."
            ),
            "part_b": (
                "Now check this Nas one hundred A T M sell. "
                "A T M has a wider range, so wait for the pullback, never chase the spike, "
                "and never oversize."
            ),
            "risk_beat": (
                "Cap every play at one percent max risk. "
                "Protect capital first, and let the paired setup do the work."
            ),
            "outro_cta": "SAVE THIS PLAYBOOK",
            "outro_sub": ["Free 1% risk calculator & tools in bio"],
            "outro_voice": (
                "Trade with confirmation, not guesswork. "
                "Free calculator in bio. Educational only."
            ),
        },
        "es": {
            "contrast": ("SPX SOLO", "SPX + NAS100"),
            "step_a": "PASO 1/2",
            "step_b": "PASO 2/2",
            "step_risk": "REGLA 1%",
            "callout_a": ("SPX + NAS100 ALINEADOS", "EMPAREJA DIRECCIÓN PARA MÁS PRECISIÓN"),
            "callout_b": ("ESPERA EL RETROCESO", "ATM TIENE UN RANGO MÁS AMPLIO"),
            "callout_risk": ("MÁXIMO 1% DE RIESGO", "PROTEGE TU CAPITAL PRIMERO"),
            "flash_a": ("DIRECCIÓN ALINEADA", "MÁS PRECISIÓN"),
            "flash_b": ("RANGO AMPLIO", "ESPERA EL RETROCESO"),
            "part_a": (
                "Mira esta jugada en vivo del S P X en clase. "
                "Solo, S P X alterna entre U S treinta y Nas cien. "
                "Empareja la señal A T M o V G en la misma dirección y tu precisión sube."
            ),
            "part_b": (
                "Ahora mira esta venta A T M en Nas cien. "
                "El rango es más amplio: espera el retroceso, no persigas la vela "
                "y nunca arriesgues de más."
            ),
            "risk_beat": (
                "Limita cada jugada al uno por ciento de riesgo máximo. "
                "Protege primero tu capital y deja que la confirmación trabaje."
            ),
            "outro_cta": "GUARDA ESTA GUÍA",
            "outro_sub": ["Calculadora gratuita 1% y herramientas en el perfil"],
            "outro_voice": (
                "Opera con confirmación, no a ciegas. "
                "Calculadora gratis en el perfil. Solo educativo."
            ),
        },
    },
    "atm_range_pullback": {
        "en": {
            "contrast": ("CHASING SPIKE", "WAIT PULLBACK"),
            "step_a": "STEP 1/2",
            "step_b": "STEP 2/2",
            "step_risk": "RISK RULE",
            "callout_a": ("WAIT FOR PULLBACK", "ATM = WIDER RANGE"),
            "callout_b": ("PAIR THE INDEXES", "CONFIRM ON SPX + NAS100"),
            "callout_risk": ("1% MAX RISK", "NEVER OVERSIZE AN ATM"),
            "flash_a": ("WIDER RANGE", "WAIT FOR PULLBACK"),
            "flash_b": ("INDEX ALIGNMENT", "REAL STRUCTURE"),
            "part_a": (
                "Look at this live Nas one hundred A T M setup from class. "
                "Because A T M carries a wider range, chasing the first spike gets you trapped. "
                "Wait for the pullback cleanly."
            ),
            "part_b": (
                "Before clicking in, check S P X and U S thirty. "
                "When the paired indexes align in the same direction, "
                "you trade with real structure instead of guessing."
            ),
            "risk_beat": (
                "Keep every setup at one percent max risk. "
                "Small controlled size lets you survive wider ranges."
            ),
            "outro_cta": "SAVE THIS PLAYBOOK",
            "outro_sub": ["Free 1% risk calculator & tools in bio"],
            "outro_voice": (
                "Trade with confirmation, not guesswork. "
                "Free calculator in bio. Educational only."
            ),
        },
        "es": {
            "contrast": ("PERSEGUIR VELA", "ESPERAR RETROCESO"),
            "step_a": "PASO 1/2",
            "step_b": "PASO 2/2",
            "step_risk": "REGLA 1%",
            "callout_a": ("ESPERA EL RETROCESO", "ATM = RANGO MÁS AMPLIO"),
            "callout_b": ("CONFIRMA EN PAREJA", "SPX + NAS100 ALINEADOS"),
            "callout_risk": ("MÁXIMO 1% DE RIESGO", "NUNCA SOBREAPALANQUES"),
            "flash_a": ("RANGO AMPLIO", "ESPERA EL RETROCESO"),
            "flash_b": ("ÍNDICES ALINEADOS", "ESTRUCTURA REAL"),
            "part_a": (
                "Mira esta jugada A T M en vivo en Nas cien. "
                "Como A T M trae rango más amplio, perseguir la primera vela te atrapa. "
                "Espera el retroceso limpio."
            ),
            "part_b": (
                "Antes de entrar, confirma con S P X y U S treinta. "
                "Cuando los índices alinean dirección, operas estructura real y no intuición."
            ),
            "risk_beat": (
                "Mantén cada entrada en uno por ciento de riesgo máximo. "
                "Un lotaje controlado aguanta rangos amplios sin presión."
            ),
            "outro_cta": "GUARDA ESTA GUÍA",
            "outro_sub": ["Calculadora gratuita 1% y herramientas en el perfil"],
            "outro_voice": (
                "Opera con confirmación, no a ciegas. "
                "Calculadora gratis en el perfil. Solo educativo."
            ),
        },
    },
    "arrows_colors": {
        "en": {
            "contrast": ("UNCLOSED CANDLE", "CONFIRMED CLOSE"),
            "step_a": "STEP 1/2",
            "step_b": "STEP 2/2",
            "step_risk": "RISK RULE",
            "callout_a": ("WAIT FOR CLOSE", "NEVER FIGHT THE ARROW"),
            "callout_b": ("ALIGN THE INDEXES", "HIGHER ACCURACY SETUP"),
            "callout_risk": ("1% MAX RISK", "DISCIPLINE BEATS IMPULSE"),
            "flash_a": ("CANDLE CLOSE", "ZERO GUESSING"),
            "flash_b": ("PAIR CONFIRMATION", "CALM EXECUTION"),
            "part_a": (
                "Watch the live Vector Games arrows in today's class. "
                "Wait for the candle close before acting — an unclosed arrow can flip in seconds."
            ),
            "part_b": (
                "Once the candle closes cleanly and your paired index agrees, "
                "wait for a calm entry instead of chasing the extended wick."
            ),
            "risk_beat": (
                "Cap risk at one percent per play. "
                "One disciplined setup beats ten rushed clicks."
            ),
            "outro_cta": "SAVE THIS PLAYBOOK",
            "outro_sub": ["Free 1% risk calculator & tools in bio"],
            "outro_voice": (
                "Trade with confirmation, not guesswork. "
                "Free calculator in bio. Educational only."
            ),
        },
        "es": {
            "contrast": ("VELA SIN CERRAR", "CIERRE CONFIRMADO"),
            "step_a": "PASO 1/2",
            "step_b": "PASO 2/2",
            "step_risk": "REGLA 1%",
            "callout_a": ("ESPERA EL CIERRE", "NO PELEES LA FLECHA"),
            "callout_b": ("ALINEA LOS ÍNDICES", "MAYOR PRECISIÓN REAL"),
            "callout_risk": ("MÁXIMO 1% DE RIESGO", "DISCIPLINA SOBRE IMPULSO"),
            "flash_a": ("CIERRE DE VELA", "SIN IMPROVISAR"),
            "flash_b": ("CONFIRMA EN PAREJA", "ENTRADA LIMPIA"),
            "part_a": (
                "Mira las flechas en vivo de la clase de hoy. "
                "Espera siempre el cierre de vela antes de actuar: una vela abierta cambia en segundos."
            ),
            "part_b": (
                "Cuando cierra limpia y el índice pareja coincide, "
                "espera un retroceso ordenado en vez de perseguir la mecha."
            ),
            "risk_beat": (
                "Limita tu riesgo al uno por ciento por operación. "
                "Una entrada disciplinada vale más que diez clics apurados."
            ),
            "outro_cta": "GUARDA ESTA GUÍA",
            "outro_sub": ["Calculadora gratuita 1% y herramientas en el perfil"],
            "outro_voice": (
                "Opera con confirmación, no a ciegas. "
                "Calculadora gratis en el perfil. Solo educativo."
            ),
        },
    },
}


# Localized HUD labels. Spanish renders never show English UI words (LIVE / CLASS / CHART / ZOOM / TOOLS).
UI_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "live_chart": "LIVE CLASS · CHART",
        "live_zoom": "LIVE ZOOM · 1.3X",
        "live_spotlight": "LIVE CLASS · SPOTLIGHT",
        "cover_pill": "LIVE CLASS · SPX",
        "outro_step": "FREE TOOLS",
    },
    "es": {
        "live_chart": "CLASE EN VIVO · GRÁFICO",
        "live_zoom": "ZOOM EN VIVO · 1.3X",
        "live_spotlight": "CLASE EN VIVO · DESTACADO",
        "cover_pill": "CLASE EN VIVO · SPX",
        "outro_step": "HERRAMIENTAS GRATIS",
    },
}


def _ui(lang: str, key: str) -> str:
    return UI_LABELS["en" if lang == "en" else "es"][key]


def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(se.FONT_PATH), max(12, int(size)))


def _fit_font(draw: ImageDraw.ImageDraw, text: str, max_w: int, base_size: int, min_size: int = 20) -> ImageFont.FreeTypeFont:
    for sz in range(base_size, min_size - 1, -2):
        f = _font(sz)
        bb = draw.textbbox((0, 0), text, font=f)
        if bb[2] - bb[0] <= max_w:
            return f
    return _font(min_size)


def _clamp01(x: float) -> float:
    return 0.0 if x <= 0.0 else (1.0 if x >= 1.0 else x)


def _ease_out_cubic(t: float) -> float:
    t = _clamp01(t)
    return 1.0 - (1.0 - t) ** 3


def _ease_out_back(t: float, overshoot: float = 1.65) -> float:
    t = _clamp01(t)
    c3 = overshoot + 1.0
    return 1.0 + c3 * ((t - 1.0) ** 3) + overshoot * ((t - 1.0) ** 2)


def _draw_top_hud(
    draw: ImageDraw.ImageDraw,
    series_label: str,
    step_label: str | None = None,
    *,
    y_top: int = 72,
    accent: tuple[int, int, int] = (245, 198, 72),
    live_badge: str | None = None,
) -> None:
    """Draw UI-safe top HUD (series tag left + step pill right, strictly x <= 910)."""
    f_ser = _fit_font(draw, series_label, 480, 26, 18)
    sb = draw.textbbox((0, 0), series_label, font=f_ser)
    sw, sh = sb[2] - sb[0], sb[3] - sb[1]
    pw, ph = sw + 44, sh + 22
    draw.rounded_rectangle(
        [SAFE_X_LEFT, y_top, SAFE_X_LEFT + pw, y_top + ph],
        radius=22,
        fill=(10, 14, 22, 236),
        outline=(*accent, 230),
        width=2,
    )
    draw.text((SAFE_X_LEFT + 22, y_top + 10), series_label, font=f_ser, fill=(*accent, 255))

    if step_label:
        f_st = _fit_font(draw, step_label, 250, 26, 18)
        tb = draw.textbbox((0, 0), step_label, font=f_st)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        spw, sph = tw + 40, th + 22
        sx = SAFE_X_RIGHT - spw
        draw.rounded_rectangle(
            [sx, y_top, sx + spw, y_top + sph],
            radius=22,
            fill=(16, 185, 129, 235),
            outline=(255, 255, 255, 210),
            width=2,
        )
        draw.text((sx + 20, y_top + 10), step_label, font=f_st, fill=(8, 12, 18, 255))

    if live_badge:
        f_lb = _fit_font(draw, live_badge, 260, 22, 16)
        lb = draw.textbbox((0, 0), live_badge, font=f_lb)
        lw, lh = lb[2] - lb[0], lb[3] - lb[1]
        lpw, lph = lw + 36, lh + 16
        ly = y_top + ph + 14
        draw.rounded_rectangle(
            [SAFE_X_LEFT, ly, SAFE_X_LEFT + lpw, ly + lph],
            radius=16,
            fill=(8, 12, 20, 228),
            outline=(34, 197, 94, 225),
            width=2,
        )
        draw.ellipse([SAFE_X_LEFT + 13, ly + lph // 2 - 5, SAFE_X_LEFT + 23, ly + lph // 2 + 5], fill=(34, 197, 94, 255))
        draw.text((SAFE_X_LEFT + 30, ly + 7), live_badge, font=f_lb, fill=(240, 253, 244, 255))


def _draw_disclaimer(draw: ImageDraw.ImageDraw, disclaimer: str) -> None:
    df = _font(17)
    db = draw.textbbox((0, 0), disclaimer, font=df)
    dw = db[2] - db[0]
    draw.text(
        (SAFE_CX - dw // 2, 1592),
        disclaimer,
        font=df,
        fill=(210, 216, 226, 175),
        stroke_width=2,
        stroke_fill=(0, 0, 0, 190),
    )


def _draw_broll_hud_overlay(
    series_label: str,
    step_label: str,
    disclaimer: str,
    accent: tuple[int, int, int] = (245, 198, 72),
) -> Image.Image:
    img = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for y in range(210):
        a = int(175 * (1 - y / 210))
        draw.line([(0, y), (VW, y)], fill=(6, 10, 16, a))
    for y in range(1360, VH):
        a = int(190 * ((y - 1360) / (VH - 1360)))
        draw.line([(0, y), (VW, y)], fill=(6, 10, 16, a))
    _draw_top_hud(draw, series_label, step_label, y_top=72, accent=accent)
    _draw_disclaimer(draw, disclaimer)
    return img


def _draw_chart_hud_overlay(
    series_label: str,
    step_label: str,
    disclaimer: str,
    *,
    accent: tuple[int, int, int] = (245, 198, 72),
    live_badge: str | None = None,
) -> Image.Image:
    img = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    _draw_top_hud(draw, series_label, step_label, y_top=68, accent=accent, live_badge=live_badge)
    _draw_disclaimer(draw, disclaimer)
    return img


def _draw_chart_callout_overlay(
    title: str,
    subtitle: str,
    *,
    y_card: int = 1045,
    accent: tuple[int, int, int] = (34, 197, 94),
    draw_focus_box: bool = False,
) -> Image.Image:
    img = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    if draw_focus_box:
        bx0, by0, bx1, by1 = 150, 310, 820, 870
        draw.rounded_rectangle([bx0, by0, bx1, by1], radius=18, outline=(*accent, 210), width=4)
        cl = 32
        for (cx, cy, dx, dy) in (
            (bx0, by0, 1, 1), (bx1, by0, -1, 1),
            (bx0, by1, 1, -1), (bx1, by1, -1, -1),
        ):
            draw.line([(cx, cy), (cx + dx * cl, cy)], fill=(245, 198, 72, 255), width=6)
            draw.line([(cx, cy), (cx, cy + dy * cl)], fill=(245, 198, 72, 255), width=6)

    cx0, cx1 = SAFE_X_LEFT + 14, SAFE_X_RIGHT - 14
    ch = 138
    draw.rounded_rectangle(
        [cx0, y_card, cx1, y_card + ch],
        radius=26,
        fill=(10, 14, 22, 242),
        outline=(*accent, 245),
        width=3,
    )
    draw.rounded_rectangle([cx0 + 16, y_card + 22, cx0 + 26, y_card + ch - 22], radius=5, fill=(*accent, 255))

    ft = _fit_font(draw, title, cx1 - cx0 - 70, 44, 24)
    fs = _fit_font(draw, subtitle, cx1 - cx0 - 70, 26, 17)
    draw.text((cx0 + 44, y_card + 20), title, font=ft, fill=(255, 255, 255, 255))
    draw.text((cx0 + 44, y_card + 82), subtitle, font=fs, fill=(*accent, 255))
    return img


def _draw_outro_overlay(
    cta_title: str,
    cta_sub_lines: list[str],
    series_label: str,
    disclaimer: str,
    accent: tuple[int, int, int] = (245, 198, 72),
    step_label: str = "FREE TOOLS",
) -> Image.Image:
    img = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for y in range(VH):
        a = 155 if 440 <= y <= 1480 else 130
        draw.line([(0, y), (VW, y)], fill=(6, 10, 16, a))
    _draw_top_hud(draw, series_label, step_label, y_top=72, accent=accent)

    cx0, cx1 = SAFE_X_LEFT + 12, SAFE_X_RIGHT - 12
    cy0, cy1 = 635, 975
    draw.rounded_rectangle(
        [cx0, cy0, cx1, cy1],
        radius=32,
        fill=(10, 14, 22, 244),
        outline=(*accent, 245),
        width=4,
    )
    ft = _fit_font(draw, cta_title, cx1 - cx0 - 60, 58, 30)
    tb = draw.textbbox((0, 0), cta_title, font=ft)
    draw.text(((cx0 + cx1 - (tb[2] - tb[0])) // 2, cy0 + 62), cta_title, font=ft, fill=(*accent, 255))

    # Sleek divider line
    draw.line([(cx0 + 90, cy0 + 158), (cx1 - 90, cy0 + 158)], fill=(34, 197, 94, 190), width=3)

    y_sub = cy0 + 190
    for line in cta_sub_lines:
        fs = _fit_font(draw, line, cx1 - cx0 - 64, 34, 20)
        sb = draw.textbbox((0, 0), line, font=fs)
        draw.text(((cx0 + cx1 - (sb[2] - sb[0])) // 2, y_sub), line, font=fs, fill=(242, 246, 252, 255))
        y_sub += 48
    _draw_disclaimer(draw, disclaimer)
    return img


def _make_progress_bar_png(dest: Path) -> Path:
    """Create a crisp 1080x10 gold-to-emerald gradient bar for top-edge progress tracking."""
    img = Image.new("RGBA", (VW, 10), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for x in range(VW):
        t = x / max(1, VW - 1)
        r = int(245 * (1 - t) + 34 * t)
        g = int(198 * (1 - t) + 197 * t)
        b = int(72 * (1 - t) + 94 * t)
        draw.line([(x, 0), (x, 9)], fill=(r, g, b, 255))
    img.save(dest)
    return dest


def _extract_frame_png(src_mp4: Path, out_png: Path, ss: float = 0.5) -> Path:
    se.run([
        se.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{ss:.3f}", "-i", str(src_mp4), "-frames:v", "1", str(out_png),
    ], timeout=60)
    return out_png


# ---------------------------------------------------------------------------
# v10 Upgrade #1: True 30fps Kinetic Typography Hook (Frame-by-Frame RGBA Pipe)
# ---------------------------------------------------------------------------

def _split_kinetic_hook_tokens(hook_copy: dict[str, Any]) -> list[tuple[str, bool, int]]:
    """Split hook lines into sequential kinetic tokens: (text, is_highlight, line_idx)."""
    tokens: list[tuple[str, bool, int]] = []
    for li, row in enumerate(hook_copy["lines"]):
        line_text = " ".join(r["t"] for r in row).strip()
        is_hl = any(r.get("hl") for r in row)
        words = line_text.split()
        if li == 0 and len(words) >= 2:
            # First line pops word-by-word (e.g. "STOP" -> "TRADING")
            for w in words:
                tokens.append((w, is_hl, li))
        else:
            # Second line lands as an atomic high-impact punch phrase (e.g. "SPX ALONE")
            tokens.append((line_text, is_hl, li))
    return tokens


def _render_scaled_text_layer(
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int, int],
    scale: float,
    alpha: float,
    glow_color: tuple[int, int, int] | None = None,
) -> Image.Image:
    """Render a word/phrase onto a tight RGBA canvas, scaled smoothly with optional glow."""
    tmp = Image.new("RGBA", (1000, 260), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    bb = td.textbbox((40, 40), text, font=font, stroke_width=8)
    pad = 28
    w = max(8, (bb[2] - bb[0]) + pad * 2)
    h = max(8, (bb[3] - bb[1]) + pad * 2)
    box = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ox = pad - (bb[0] - 40)
    oy = pad - (bb[1] - 40)

    if glow_color is not None:
        glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        gd.text((ox, oy), text, font=font, fill=(*glow_color, 150), stroke_width=10, stroke_fill=(*glow_color, 110))
        glow = glow.filter(ImageFilter.GaussianBlur(radius=9))
        box = Image.alpha_composite(box, glow)

    bd = ImageDraw.Draw(box)
    # Crisp drop shadow
    bd.text((ox + 5, oy + 7), text, font=font, fill=(0, 0, 0, 210), stroke_width=8, stroke_fill=(0, 0, 0, 210))
    # Main crisp text
    bd.text((ox, oy), text, font=font, fill=fill, stroke_width=8, stroke_fill=(4, 7, 12, 255))

    if abs(scale - 1.0) > 0.005:
        nw = max(4, int(round(w * scale)))
        nh = max(4, int(round(h * scale)))
        box = box.resize((nw, nh), Image.Resampling.LANCZOS)

    if alpha < 0.995:
        r, g, b, a = box.split()
        a = a.point(lambda px: int(px * alpha))
        box = Image.merge("RGBA", (r, g, b, a))
    return box


def _render_kinetic_hook_segment(
    broll_mp4: Path,
    hook_copy: dict[str, Any],
    contrast_pair: tuple[str, str],
    series_label: str,
    disclaimer: str,
    duration: float,
    out_mp4: Path,
    accent: tuple[int, int, int] = (245, 198, 72),
    grade_broll: bool = True,
) -> Path:
    """True 30fps kinetic typography hook:
    - t=0.05s is immediately sharp & legible inside profile-grid safe zone (x: 90..910, y: 420..1460)
    - Words pop in sequentially with smooth ease-out scale-bounce
    - Contrast card pops in at t=0.68s
    - Animated crimson strikethrough draws across bad_label (0.95s..1.45s)
    - Emerald highlight flash illuminates good_label (1.38s..1.95s)
    """
    n_frames = max(int(round(duration * FPS)), 1)
    bad_label, good_label = contrast_pair

    # Pre-build static base layer (rich cinema dark gradient scrim + series pill + disclaimer)
    base = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    bd = ImageDraw.Draw(base)
    for y in range(VH):
        if y < 360:
            a = int(175 - 40 * (y / 360))
        elif y < 1480:
            a = 152
        else:
            a = int(152 + 55 * ((y - 1480) / (VH - 1480)))
        bd.line([(0, y), (VW, y)], fill=(6, 10, 16, a))

    # Series pill centered inside profile-grid safe zone (y=438)
    sf = _fit_font(bd, series_label, 740, 28, 20)
    sb = bd.textbbox((0, 0), series_label, font=sf)
    sw, sh = sb[2] - sb[0], sb[3] - sb[1]
    pw, ph = sw + 52, sh + 26
    px = SAFE_CX - pw // 2
    py = 438
    bd.rounded_rectangle([px, py, px + pw, py + ph], radius=24, fill=(10, 14, 22, 238), outline=(*accent, 235), width=3)
    bd.text((SAFE_CX - sw // 2, py + 11), series_label, font=sf, fill=(*accent, 255))
    _draw_disclaimer(bd, disclaimer)

    # Pre-compute layout of hook lines inside x: 90..910, y: 540..930
    max_text_w = GRID_X_RIGHT - GRID_X_LEFT - 24  # 796px
    fsize = int(hook_copy.get("font_size") or 88)
    tokens = _split_kinetic_hook_tokens(hook_copy)

    # Group tokens by line_idx to compute exact horizontal positions
    by_line: dict[int, list[tuple[str, bool]]] = {}
    for txt, is_hl, li in tokens:
        by_line.setdefault(li, []).append((txt, is_hl))

    line_layouts: list[list[dict[str, Any]]] = []
    y_cur = 552
    beat_idx = 0
    # Timing: beat 0 starts at -0.06s so at t=0.05s word 1 is already crisp & large!
    beat_starts = [-0.06, 0.14, 0.30, 0.44]
    for li in sorted(by_line.keys()):
        row_items = by_line[li]
        full_line = " ".join(t for t, _ in row_items)
        use_font = _fit_font(bd, full_line, max_text_w, fsize, 46)
        full_bb = bd.textbbox((0, 0), full_line, font=use_font)
        full_w = full_bb[2] - full_bb[0]
        full_h = full_bb[3] - full_bb[1]
        space_w = bd.textbbox((0, 0), "A B", font=use_font)[2] - bd.textbbox((0, 0), "AB", font=use_font)[2]
        x_cursor = SAFE_CX - full_w // 2
        row_placed: list[dict[str, Any]] = []
        for txt, is_hl in row_items:
            tb = bd.textbbox((0, 0), txt, font=use_font)
            tw = tb[2] - tb[0]
            cx = x_cursor + tw // 2
            cy = y_cur + full_h // 2
            t_start = beat_starts[min(beat_idx, len(beat_starts) - 1)]
            fill = (*accent, 255) if is_hl else (255, 255, 255, 255)
            glow_c = accent if is_hl else None
            # Pre-render the settled (scale=1.0, alpha=1.0) sprite for fast compositing after bounce finishes
            settled = _render_scaled_text_layer(txt, use_font, fill, 1.0, 1.0, glow_c)
            row_placed.append({
                "text": txt,
                "font": use_font,
                "fill": fill,
                "glow": glow_c,
                "cx": cx,
                "cy": cy,
                "t_start": t_start,
                "settled": settled,
            })
            x_cursor += tw + space_w
            beat_idx += 1
        line_layouts.append(row_placed)
        y_cur += full_h + 44

    # Pre-compute contrast card geometry (y: 1020..1138, strictly inside grid safe zone & well above captions at y=1445)
    card_x0, card_x1 = GRID_X_LEFT + 6, GRID_X_RIGHT - 6
    card_y0, card_y1 = 1024, 1142
    card_h = card_y1 - card_y0
    f_bad = _fit_font(bd, bad_label, 290, 32, 18)
    f_good = _fit_font(bd, good_label, 330, 32, 18)
    f_vs = _font(22)

    bad_bb = bd.textbbox((0, 0), bad_label, font=f_bad)
    good_bb = bd.textbbox((0, 0), good_label, font=f_good)
    vs_bb = bd.textbbox((0, 0), "VS", font=f_vs)
    bad_w, bad_h = bad_bb[2] - bad_bb[0], bad_bb[3] - bad_bb[1]
    good_w, good_h = good_bb[2] - good_bb[0], good_bb[3] - good_bb[1]

    # Launch FFmpeg receiving raw 30fps RGBA frames on stdin
    grade_part = f",{LUXURY_BROLL_GRADE}" if grade_broll else ""
    cmd = [
        se.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-stream_loop", "-1", "-i", str(broll_mp4),
        "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{VW}x{VH}", "-r", str(FPS), "-i", "pipe:0",
        "-filter_complex",
        f"[0:v]scale={VW}:{VH}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={VW}:{VH},fps={FPS}{grade_part},setsar=1,format=yuv420p[bg];"
        f"[bg][1:v]overlay=0:0:format=auto:shortest=1,fps={FPS},format=yuv420p[v]",
        "-map", "[v]", "-an", "-frames:v", str(n_frames),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-r", str(FPS), "-pix_fmt", "yuv420p", str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None

    # Cache settled base once all words have landed (t > 0.65s) for blazing speed
    settled_words_base: Image.Image | None = None

    try:
        for fi in range(n_frames):
            t = fi / float(FPS)

            # 1. Word-by-word kinetic ease-out scale-bounce
            all_settled = all(
                (t - item["t_start"]) >= 0.24
                for row in line_layouts
                for item in row
            )
            if all_settled and settled_words_base is not None:
                frame = settled_words_base.copy()
            else:
                frame = base.copy()
                for row in line_layouts:
                    for item in row:
                        dt_w = t - item["t_start"]
                        if dt_w < 0.0:
                            continue
                        p = _clamp01(dt_w / 0.22)
                        if p >= 0.999:
                            spr = item["settled"]
                        else:
                            sc = 0.72 + 0.28 * _ease_out_back(p, overshoot=1.55)
                            al = _ease_out_cubic(min(1.0, p * 1.8))
                            spr = _render_scaled_text_layer(
                                item["text"], item["font"], item["fill"], sc, al, item["glow"]
                            )
                        px_i = int(round(item["cx"] - spr.width / 2))
                        py_i = int(round(item["cy"] - spr.height / 2 + (1.0 - _ease_out_cubic(p)) * 18))
                        frame.alpha_composite(spr, (px_i, py_i))
                if all_settled:
                    settled_words_base = frame.copy()

            # 2. Contrast pill pop-in (t >= 0.66s) + crimson strikethrough (0.95..1.45s) + emerald flash (1.38..1.95s)
            if t >= 0.66:
                cp = _ease_out_cubic((t - 0.66) / 0.20)
                cy_off = int(round((1.0 - cp) * 26))
                y0 = card_y0 + cy_off
                y1 = card_y1 + cy_off
                al_card = int(round(244 * cp))

                draw = ImageDraw.Draw(frame)

                # Emerald highlight flash pulse (1.38s..1.98s)
                flash_t = _clamp01((t - 1.38) / 0.55)
                flash_wave = math.sin(flash_t * math.pi) if (1.38 <= t <= 1.98) else 0.0
                post_em = _ease_out_cubic((t - 1.38) / 0.35) if t >= 1.38 else 0.0

                # Card border shifts smoothly from warm gold to luminous emerald glow
                br = int(245 * (1 - post_em) + 34 * post_em)
                bg_c = int(198 * (1 - post_em) + 197 * post_em)
                bb_c = int(72 * (1 - post_em) + 94 * post_em)
                draw.rounded_rectangle(
                    [card_x0, y0, card_x1, y1],
                    radius=28,
                    fill=(10, 14, 24, al_card),
                    outline=(br, bg_c, bb_c, int(round(245 * cp))),
                    width=3 + (2 if flash_wave > 0.25 else 0),
                )

                # Emerald highlight panel behind good_label when flash fires
                good_panel_x0 = card_x0 + 408
                good_panel_x1 = card_x1 - 14
                if post_em > 0.01:
                    glow_a = int(round((55 + 95 * flash_wave) * post_em))
                    draw.rounded_rectangle(
                        [good_panel_x0, y0 + 12, good_panel_x1, y1 - 12],
                        radius=20,
                        fill=(34, 197, 94, glow_a),
                        outline=(34, 197, 94, int(round((140 + 115 * flash_wave) * post_em))),
                        width=2,
                    )

                # Left: crimson X + bad_label (dims as crimson strikethrough sweeps across)
                strike_p = _ease_out_cubic((t - 0.95) / 0.48) if t >= 0.95 else 0.0
                bad_al = int(round((255 - 85 * strike_p) * cp))
                draw.ellipse([card_x0 + 22, y0 + 36, card_x0 + 62, y0 + 76], fill=(239, 68, 68, int(round(255 * cp))))
                draw.line([(card_x0 + 34, y0 + 48), (card_x0 + 50, y0 + 64)], fill=(255, 255, 255, int(round(255 * cp))), width=4)
                draw.line([(card_x0 + 50, y0 + 48), (card_x0 + 34, y0 + 64)], fill=(255, 255, 255, int(round(255 * cp))), width=4)

                bad_tx = card_x0 + 74
                bad_ty = y0 + (card_h - bad_h) // 2 - 4
                draw.text((bad_tx, bad_ty), bad_label, font=f_bad, fill=(254, 202, 202, bad_al))

                # Animated crimson strikethrough drawing left-to-right across bad_label
                if strike_p > 0.01:
                    sx0 = bad_tx - 6
                    sx1 = sx0 + int(round((bad_w + 14) * strike_p))
                    sy = y0 + card_h // 2
                    draw.line([(sx0, sy), (sx1, sy)], fill=(239, 68, 68, 120), width=13)
                    draw.line([(sx0, sy), (sx1, sy)], fill=(239, 68, 68, 255), width=6)

                # Center VS badge
                vs_cx = card_x0 + 372
                draw.rounded_rectangle([vs_cx - 26, y0 + 36, vs_cx + 26, y0 + 76], radius=12, fill=(32, 38, 52, int(round(240 * cp))))
                draw.text((vs_cx - (vs_bb[2] - vs_bb[0]) // 2, y0 + 44), "VS", font=f_vs, fill=(245, 198, 72, int(round(255 * cp))))

                # Right: emerald check + good_label
                gx = good_panel_x0 + 14
                draw.ellipse([gx, y0 + 36, gx + 40, y0 + 76], fill=(34, 197, 94, int(round(255 * cp))))
                draw.line([(gx + 10, y0 + 56), (gx + 17, y0 + 64), (gx + 31, y0 + 47)], fill=(8, 14, 18, int(round(255 * cp))), width=5)
                good_fill = (255, 255, 255, int(round(255 * cp))) if flash_wave < 0.35 else (236, 253, 245, 255)
                draw.text((gx + 52, y0 + (card_h - good_h) // 2 - 4), good_label, font=f_good, fill=good_fill)

            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        stderr_out = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        rc = proc.wait(timeout=120)
        if rc != 0:
            raise RuntimeError(f"_render_kinetic_hook_segment failed (rc={rc}): {stderr_out[-400:]}")
    return out_mp4


# ---------------------------------------------------------------------------
# v10 Upgrade #2: Animated Spotlight Dimmer + Pointer + 2.5-3.5s Pattern Interrupts
# ---------------------------------------------------------------------------

def _draw_golden_pointer_arrow(
    frame: Image.Image,
    *,
    tip_x: int,
    tip_y_target: int,
    tail_y: int,
    progress: float,
    t: float,
    alpha: float = 1.0,
    gold: tuple[int, int, int] = (245, 197, 66),  # #F5C542
) -> None:
    """Bold, unmistakable golden UP arrow pointing at the spotlighted chart zone.

    Thick gold shaft, large crisp arrowhead, dark outline + soft drop shadow,
    growing from the callout card upward, then gently bobbing toward the target.
    Drawn supersampled (3x) for crisp anti-aliased edges.
    """
    prog = _clamp01(progress)
    if prog <= 0.02 or alpha <= 0.01:
        return
    # Subtle bobbing once the arrow has fully grown (tip nudges toward the zone)
    bob = 7.0 * math.sin((t - 0.42) * 6.0) if t > 0.42 else 0.0
    tip_y = float(tip_y_target) + bob
    full_len = max(float(tail_y) - tip_y, 40.0)
    cur_tail_y = tip_y + full_len  # tail stays anchored on the card
    cur_tip_y = cur_tail_y - full_len * prog

    shaft_w = 22.0
    head_w = 84.0
    head_h = 62.0
    length = cur_tail_y - cur_tip_y
    head_h = min(head_h, length * 0.55)

    x0 = tip_x - head_w
    y0 = cur_tip_y - 8
    w = int(math.ceil(head_w * 2 + 8))
    h = int(math.ceil(cur_tail_y - y0 + 16))
    if w <= 0 or h <= 0:
        return
    SS = 3
    layer = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)

    def P(x: float, y: float) -> tuple[float, float]:
        return ((x - x0) * SS, (y - y0) * SS)

    base_y = cur_tip_y + head_h
    poly = [
        P(tip_x, cur_tip_y),
        P(tip_x + head_w / 2, base_y),
        P(tip_x + shaft_w / 2, base_y),
        P(tip_x + shaft_w / 2, cur_tail_y),
        P(tip_x - shaft_w / 2, cur_tail_y),
        P(tip_x - shaft_w / 2, base_y),
        P(tip_x - head_w / 2, base_y),
    ]
    a_mul = _clamp01(alpha)

    # Soft dark drop shadow (offset down-right) for separation from bright chart candles
    shadow = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    shd = ImageDraw.Draw(shadow)
    off = 6 * SS
    shd.polygon([(x + off * 0.6, y + off) for x, y in poly], fill=(0, 0, 0, int(200 * a_mul)))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=4 * SS))

    # Dark crisp outline
    ld.polygon(poly, fill=(*gold, int(255 * a_mul)), outline=(8, 10, 16, int(255 * a_mul)), width=int(4 * SS))
    # Inner highlight line along the shaft for a glossy premium look
    if length > head_h + 18:
        ld.line(
            [P(tip_x - shaft_w / 6, base_y + 8), P(tip_x - shaft_w / 6, cur_tail_y - 8)],
            fill=(255, 236, 170, int(170 * a_mul)), width=int(3 * SS),
        )

    out = Image.alpha_composite(shadow, layer).resize((w, h), Image.Resampling.LANCZOS)
    frame.alpha_composite(out, (int(round(x0)), int(round(y0))))


def _render_spotlight_dimmer_beat(
    chart_clip_mp4: Path,
    series_label: str,
    step_label: str,
    callout_title: str,
    callout_sub: str,
    disclaimer: str,
    duration: float,
    out_mp4: Path,
    *,
    accent: tuple[int, int, int] = (34, 197, 94),
    chart_y: int = 186,
    chart_h: int = 1030,
    spot_box: tuple[int, int, int, int] = (175, 290, 810, 845),
    live_badge: str = "LIVE CLASS · SPOTLIGHT",
) -> Path:
    """30fps Animated Spotlight Dimmer + glowing cutout + directional pointer + callout card."""
    n_frames = max(int(round(duration * FPS)), 1)
    bx0, by0, bx1, by1 = spot_box

    # Pre-build static dimmer mask (38% dark obsidian everywhere on chart EXCEPT rounded spotlight cutout)
    dimmer_full = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dimmer_full)
    dd.rectangle([0, chart_y, VW, chart_y + chart_h], fill=(4, 7, 14, 118))
    # Punch out rounded spotlight window cleanly
    cut_mask = Image.new("L", (VW, VH), 255)
    cd = ImageDraw.Draw(cut_mask)
    cd.rounded_rectangle([bx0, by0, bx1, by1], radius=24, fill=0)
    cut_mask = cut_mask.filter(ImageFilter.GaussianBlur(radius=6))
    r, g, b, a = dimmer_full.split()
    # Combine dimmer alpha with cutout mask
    a_comb = Image.composite(a, Image.new("L", (VW, VH), 0), cut_mask)
    dimmer_full = Image.merge("RGBA", (r, g, b, a_comb))

    # Pre-build static top HUD + disclaimer
    hud_base = _draw_chart_hud_overlay(series_label, step_label, disclaimer, live_badge=live_badge)
    # Pre-build callout card on a tight canvas so we can slide it up smoothly
    cx0, cx1 = SAFE_X_LEFT + 14, SAFE_X_RIGHT - 14
    card_w, card_h = cx1 - cx0, 134
    card_img = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    kd = ImageDraw.Draw(card_img)
    kd.rounded_rectangle(
        [0, 0, card_w - 1, card_h - 1],
        radius=26,
        fill=(10, 14, 22, 244),
        outline=(*accent, 245),
        width=3,
    )
    kd.rounded_rectangle([16, 20, 26, card_h - 20], radius=5, fill=(*accent, 255))
    ft = _fit_font(kd, callout_title, card_w - 68, 42, 24)
    fs = _fit_font(kd, callout_sub, card_w - 68, 25, 16)
    kd.text((42, 18), callout_title, font=ft, fill=(255, 255, 255, 255))
    kd.text((42, 78), callout_sub, font=fs, fill=(*accent, 255))

    cmd = [
        se.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-stream_loop", "-1", "-i", str(chart_clip_mp4),
        "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{VW}x{VH}", "-r", str(FPS), "-i", "pipe:0",
        "-filter_complex",
        f"color=c=#080B10:s={VW}x{VH}:d={duration:.3f}:r={FPS}[base];"
        f"[0:v]scale={VW}:{chart_h}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={VW}:{chart_h},fps={FPS},setsar=1[ch];"
        f"[base][ch]overlay=0:{chart_y}[c1];"
        f"[c1]drawbox=x=0:y={chart_y}:w={VW}:h=3:color=#F5C648@0.90:t=fill,"
        f"drawbox=x=0:y={chart_y + chart_h}:w={VW}:h=3:color=#22C55E@0.90:t=fill[c2];"
        f"[c2][1:v]overlay=0:0:format=auto:shortest=1,fps={FPS},format=yuv420p[v]",
        "-map", "[v]", "-an", "-frames:v", str(n_frames),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-r", str(FPS), "-pix_fmt", "yuv420p", str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None

    try:
        for fi in range(n_frames):
            t = fi / float(FPS)
            p_in = _ease_out_cubic(t / 0.28)
            pulse = 0.5 + 0.5 * math.sin(t * 5.2)

            frame = hud_base.copy()
            # Fade in spotlight dimmer smoothly
            if p_in >= 0.99:
                frame.alpha_composite(dimmer_full)
            elif p_in > 0.01:
                rr, gg, bb, aa = dimmer_full.split()
                aa = aa.point(lambda px: int(px * p_in))
                frame.alpha_composite(Image.merge("RGBA", (rr, gg, bb, aa)))

            draw = ImageDraw.Draw(frame)
            # Glowing spotlight border + pulsing corner brackets
            rim_a = int(round((175 + 75 * pulse) * p_in))
            draw.rounded_rectangle([bx0 - 3, by0 - 3, bx1 + 3, by1 + 3], radius=26, outline=(*accent, int(rim_a * 0.45)), width=8)
            draw.rounded_rectangle([bx0, by0, bx1, by1], radius=24, outline=(*accent, rim_a), width=4)

            cl = int(round(36 + 6 * pulse))
            gold_a = int(round(255 * p_in))
            for (cx, cy, dx, dy) in (
                (bx0, by0, 1, 1), (bx1, by0, -1, 1),
                (bx0, by1, 1, -1), (bx1, by1, -1, -1),
            ):
                draw.line([(cx, cy), (cx + dx * cl, cy)], fill=(245, 198, 72, gold_a), width=6)
                draw.line([(cx, cy), (cx, cy + dy * cl)], fill=(245, 198, 72, gold_a), width=6)

            ptr_p = _ease_out_cubic((t - 0.14) / 0.28)
            # Composite the sliding callout card FIRST, then draw the bold pointer on top
            # so the card can never hide the arrow shaft or tail.
            y_card_cur = int(round(1038 + (1.0 - _ease_out_cubic(t / 0.26)) * 28))
            if ptr_p > 0.02:
                frame.alpha_composite(card_img, (cx0, y_card_cur))
                # Bold animated golden directional pointer arrow: callout card -> spotlight zone
                _draw_golden_pointer_arrow(
                    frame,
                    tip_x=(bx0 + bx1) // 2,
                    tip_y_target=by1 - 10,   # tip lands just inside the spotlighted TradingView zone
                    tail_y=y_card_cur + 12,  # tail overlaps the top edge of the callout card
                    progress=ptr_p,
                    t=t,
                    alpha=p_in,
                )

            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        stderr_out = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        rc = proc.wait(timeout=120)
        if rc != 0:
            raise RuntimeError(f"_render_spotlight_dimmer_beat failed (rc={rc}): {stderr_out[-400:]}")
    return out_mp4


def _render_kinetic_flash_card_beat(
    top_line: str,
    bottom_line: str,
    series_label: str,
    step_label: str,
    disclaimer: str,
    duration: float,
    out_mp4: Path,
    *,
    accent: tuple[int, int, int] = (34, 197, 94),
) -> Path:
    """High-contrast 1.15s kinetic rule flash card (30fps RGBA) as a sharp pattern interrupt."""
    n_frames = max(int(round(duration * FPS)), 1)
    base = Image.new("RGBA", (VW, VH), (7, 10, 16, 255))
    bd = ImageDraw.Draw(base)
    # Subtle radial-style luxury top/bottom dark-gold-emerald sheen
    for y in range(VH):
        dist = abs(y - 780) / 780.0
        glow = max(0.0, 1.0 - dist * 1.35)
        r = int(7 + accent[0] * 0.10 * glow)
        g = int(10 + accent[1] * 0.10 * glow)
        b = int(16 + accent[2] * 0.10 * glow)
        bd.line([(0, y), (VW, y)], fill=(r, g, b, 255))
    _draw_top_hud(bd, series_label, step_label, y_top=68)
    _draw_disclaimer(bd, disclaimer)

    f_top = _fit_font(bd, top_line, SAFE_W - 60, 74, 36)
    f_bot = _fit_font(bd, bottom_line, SAFE_W - 60, 82, 38)
    spr_top = _render_scaled_text_layer(top_line, f_top, (245, 198, 72, 255), 1.0, 1.0, (245, 198, 72))
    spr_bot = _render_scaled_text_layer(bottom_line, f_bot, (255, 255, 255, 255), 1.0, 1.0, accent)

    cmd = [
        se.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{VW}x{VH}", "-r", str(FPS), "-i", "pipe:0",
        "-an", "-frames:v", str(n_frames),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-r", str(FPS), "-pix_fmt", "yuv420p", str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for fi in range(n_frames):
            t = fi / float(FPS)
            p1 = _ease_out_back(_clamp01(t / 0.22), overshoot=1.45)
            p2 = _ease_out_back(_clamp01((t - 0.14) / 0.24), overshoot=1.45)
            bar_p = _ease_out_cubic(t / 0.26)

            frame = base.copy()
            draw = ImageDraw.Draw(frame)

            # Animated gold & emerald framing bars inside safe zone
            half_w = int(round((SAFE_W // 2 - 40) * bar_p))
            draw.line([(SAFE_CX - half_w, 608), (SAFE_CX + half_w, 608)], fill=(245, 198, 72, 240), width=5)
            draw.line([(SAFE_CX - half_w, 938), (SAFE_CX + half_w, 938)], fill=(*accent, 240), width=5)

            if t >= 0.0:
                sc1 = 0.78 + 0.22 * p1
                s1_img = spr_top if abs(sc1 - 1.0) < 0.01 else spr_top.resize(
                    (max(4, int(spr_top.width * sc1)), max(4, int(spr_top.height * sc1))), Image.Resampling.LANCZOS
                )
                frame.alpha_composite(s1_img, (SAFE_CX - s1_img.width // 2, 700 - s1_img.height // 2))

            if t >= 0.14:
                sc2 = 0.78 + 0.22 * p2
                s2_img = spr_bot if abs(sc2 - 1.0) < 0.01 else spr_bot.resize(
                    (max(4, int(spr_bot.width * sc2)), max(4, int(spr_bot.height * sc2))), Image.Resampling.LANCZOS
                )
                frame.alpha_composite(s2_img, (SAFE_CX - s2_img.width // 2, 835 - s2_img.height // 2))

            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        stderr_out = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        rc = proc.wait(timeout=120)
        if rc != 0:
            raise RuntimeError(f"_render_kinetic_flash_card_beat failed (rc={rc}): {stderr_out[-400:]}")
    return out_mp4


def _render_chart_clean_beat(
    chart_clip_mp4: Path,
    hud_png: Path,
    duration: float,
    out_mp4: Path,
    *,
    chart_y: int = 186,
    chart_h: int = 1030,
    punch_zoom: float = 1.0,
) -> Path:
    """Render a crisp ungraded live chart beat (either normal Ken Burns or 1.30x tight punch-in)."""
    n = max(int(round(duration * FPS)), 1)
    if punch_zoom > 1.05:
        zw = int(round(VW * punch_zoom)) // 2 * 2
        zh = int(round(chart_h * punch_zoom)) // 2 * 2
        ch_vf = (
            f"[0:v]scale={zw}:{zh}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={VW}:{chart_h}:'(iw-{VW})/2':'(ih-{chart_h})/2',"
            f"unsharp=3:3:0.45:3:3:0.0,fps={FPS},setsar=1[ch];"
        )
    else:
        ch_vf = (
            f"[0:v]scale={VW}:{chart_h}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={VW}:{chart_h},fps={FPS},setsar=1[ch];"
        )
    se.run([
        se.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-stream_loop", "-1", "-i", str(chart_clip_mp4),
        "-loop", "1", "-framerate", str(FPS), "-i", str(hud_png),
        "-filter_complex",
        f"color=c=#080B10:s={VW}x{VH}:d={duration:.3f}:r={FPS}[base];"
        f"{ch_vf}"
        f"[base][ch]overlay=0:{chart_y}[c1];"
        f"[c1]drawbox=x=0:y={chart_y}:w={VW}:h=3:color=#F5C648@0.90:t=fill,"
        f"drawbox=x=0:y={chart_y + chart_h}:w={VW}:h=3:color=#22C55E@0.90:t=fill[c2];"
        f"[1:v]format=rgba[hud];"
        f"[c2][hud]overlay=0:0:format=auto,fps={FPS},format=yuv420p[v]",
        "-map", "[v]", "-an", "-frames:v", str(n),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-r", str(FPS), "-pix_fmt", "yuv420p", str(out_mp4),
    ], timeout=120)
    return out_mp4



def _pick_named_broll(pool: list[Path], name: str, exclude: set[str] | None = None) -> Path | None:
    exclude = exclude or set()
    for cand in pool:
        if cand.name == name and cand.name not in exclude:
            return cand
    return None


def plan_v10_timeline(
    beat_durs: dict[str, float],
    *,
    xfade_d: float = XFADE_V10_S,
    breath_gap: float = BREATH_GAP_V10_S,
    tail_pad: float = OUTRO_TAIL_PAD_V10_S,
    lead_in: float = 0.08,
) -> dict[str, Any]:
    """Plan voice slots + 5 scene durations so that:
    - scenes are Hook -> Chart A -> Chart B -> 1% Risk -> Outro (no B-roll bridge between charts)
    - every major voice beat is followed by >= breath_gap of silence before the next beat starts
    - each scene xfade starts inside that breathing silence (never during speech)
    - the outro keeps tail_pad of audio+video after the last word.
    Returns segment durations, voice slot starts, output transition offsets and total duration.
    """
    order = ["hook", "part_a", "part_b", "risk", "outro"]
    slots: dict[str, float] = {}
    ends: dict[str, float] = {}
    t = lead_in
    for i, k in enumerate(order):
        slots[k] = t
        ends[k] = t + float(beat_durs[k])
        t = ends[k] + breath_gap
    total = se.fr30(ends["outro"] + tail_pad)

    # xfade starts centered in each breathing gap
    offsets: list[float] = []
    for a, b in zip(order, order[1:]):
        gap_mid = (ends[a] + slots[b]) / 2.0
        offsets.append(se.fr30(gap_mid - xfade_d / 2.0))

    seg_durs = [se.fr30(offsets[0] + xfade_d)]
    for i in range(1, len(offsets)):
        seg_durs.append(se.fr30(offsets[i] - offsets[i - 1] + xfade_d))
    seg_durs.append(se.fr30(total - offsets[-1]))
    return {
        "slots": slots,
        "ends": ends,
        "offsets": offsets,
        "seg_durs": seg_durs,
        "total": total,
        "xfade_d": xfade_d,
        "breath_gap": breath_gap,
    }


def _decode_mono_f32(path: Path, sr: int = 16000):
    import numpy as np
    raw = subprocess.run(
        [se.ffmpeg_bin(), "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"],
        capture_output=True, check=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.float32)


def _restore_outro_tail_and_pad(
    outro_wav: Path,
    outro_mp3: Path,
    dest_wav: Path,
    pad_s: float = OUTRO_TAIL_PAD_V10_S,
) -> tuple[Path, float]:
    """Keep the FULL natural decay of the final word (the aggressive tail silenceremove can
    clip the quiet release of the last vowel/consonant), then append pad_s of clean silence."""
    import numpy as np
    sr = 16000
    src_for_tail = outro_wav
    try:
        if outro_mp3.exists():
            w = _decode_mono_f32(outro_wav, sr)
            m = _decode_mono_f32(outro_mp3, sr)
            ref_len = int(1.0 * sr)
            tail_skip = int(0.30 * sr)
            if len(w) > ref_len + tail_skip and len(m) > len(w):
                ref = w[len(w) - tail_skip - ref_len: len(w) - tail_skip]
                ref = ref - ref.mean()
                # normalized cross-correlation via FFT
                n = len(m) + len(ref)
                nfft = 1 << (n - 1).bit_length()
                corr = np.fft.irfft(np.fft.rfft(m, nfft) * np.conj(np.fft.rfft(ref, nfft)), nfft)[: len(m) - len(ref) + 1]
                best = int(np.argmax(corr))
                wav_end_in_mp3 = best + tail_skip + ref_len
                # find natural end of speech in mp3: last 10ms window above -60 dBFS after that point
                win = int(0.01 * sr)
                end_idx = wav_end_in_mp3
                limit = min(len(m), wav_end_in_mp3 + int(0.6 * sr))
                for i in range(max(0, wav_end_in_mp3 - int(0.2 * sr)), limit - win, win):
                    seg = m[i:i + win]
                    db = 20 * np.log10(float(np.sqrt(np.mean(seg ** 2))) + 1e-9)
                    if db > -60.0:
                        end_idx = i + win
                extra = (end_idx - wav_end_in_mp3) / sr + 0.06
                if 0.02 < extra < 0.6 and wav_end_in_mp3 > 0:
                    ext = dest_wav.with_name(dest_wav.stem + "_ext.wav")
                    se.run([
                        se.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
                        "-i", str(outro_mp3),
                        "-af", f"atrim={(wav_end_in_mp3 - int(0.02 * sr)) / sr:.4f}:{(end_idx) / sr + 0.06:.4f},asetpts=PTS-STARTPTS",
                        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(ext),
                    ], timeout=60)
                    joined = dest_wav.with_name(dest_wav.stem + "_join.wav")
                    # 20ms crossfade so the restored release joins seamlessly
                    se.run([
                        se.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
                        "-i", str(outro_wav), "-i", str(ext),
                        # ext starts 20ms before the tight wav end -> trim that overlap, then concat seamlessly
                    "-filter_complex", "[0:a]aresample=48000,aformat=channel_layouts=stereo[a0];"
                        "[1:a]aresample=48000,aformat=channel_layouts=stereo,atrim=start=0.02,asetpts=PTS-STARTPTS[a1];"
                        "[a0][a1]concat=n=2:v=0:a=1[o]",
                        "-map", "[o]", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(joined),
                    ], timeout=60)
                    src_for_tail = joined
    except Exception:
        src_for_tail = outro_wav
    # gentle 60ms fade at the very end of the restored release (well after the word), then silence pad
    d_src = se.media_duration(src_for_tail)
    se.run([
        se.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src_for_tail),
        "-af", f"afade=t=out:st={max(0.0, d_src - 0.06):.3f}:d=0.06,apad=pad_dur={pad_s:.3f}",
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(dest_wav),
    ], timeout=60)
    return dest_wav, se.media_duration(dest_wav)

def _render_v10_chart_multi_beat_segment(
    zoom_chart_mp4: Path,
    series_label: str,
    step_label: str,
    callout_title: str,
    callout_sub: str,
    flash_pair: tuple[str, str],
    disclaimer: str,
    duration: float,
    out_mp4: Path,
    work: Path,
    tag: str,
    *,
    accent: tuple[int, int, int] = (34, 197, 94),
    spot_box: tuple[int, int, int, int] = (175, 290, 810, 845),
    lang: str = "en",
) -> Path:
    """Break a live chart segment into 4 crisp pattern interrupts (each <= 3.3s, zero static stretches):
    Beat 1: Full zoomed live chart w/ Ken Burns push-in (~2.6-3.1s)
    Beat 2: Animated Spotlight Dimmer + directional pointer + callout badge (~2.7-3.2s)
    Beat 3: Tight 1.30x Punch-In on live candles (~1.7-2.2s)
    Beat 4: High-contrast 1.15s Kinetic Rule Flash Card
    """
    d_flash = se.fr30(RULE_FLASH_CARD_V10_S)
    rem = max(duration - d_flash, 3.0)
    d_b1 = se.fr30(min(3.1, rem * 0.36))
    d_b2 = se.fr30(min(3.2, rem * 0.40))
    d_b3 = se.fr30(max(1.2, duration - d_b1 - d_b2 - d_flash))

    hud_normal = work / f"{tag}_hud_norm.png"
    hud_zoom = work / f"{tag}_hud_zoom.png"
    _draw_chart_hud_overlay(series_label, step_label, disclaimer, live_badge=_ui(lang, "live_chart")).save(hud_normal)
    _draw_chart_hud_overlay(series_label, step_label, disclaimer, live_badge=_ui(lang, "live_zoom")).save(hud_zoom)

    b1 = _render_chart_clean_beat(zoom_chart_mp4, hud_normal, d_b1, work / f"{tag}_b1.mp4", punch_zoom=1.0)
    b2 = _render_spotlight_dimmer_beat(
        zoom_chart_mp4, series_label, step_label, callout_title, callout_sub, disclaimer,
        d_b2, work / f"{tag}_b2_spot.mp4", accent=accent, spot_box=spot_box,
        live_badge=_ui(lang, "live_spotlight"),
    )
    b3 = _render_chart_clean_beat(zoom_chart_mp4, hud_zoom, d_b3, work / f"{tag}_b3_punch.mp4", punch_zoom=1.30)
    b4 = _render_kinetic_flash_card_beat(
        flash_pair[0], flash_pair[1], series_label, step_label, disclaimer,
        d_flash, work / f"{tag}_b4_flash.mp4", accent=accent,
    )
    se._concat_videos([b1, b2, b3, b4], out_mp4)
    return out_mp4


# ---------------------------------------------------------------------------
# v10 Upgrade #3: Cinematic xfade Transitions + Unified B-roll Cinema Grade
# ---------------------------------------------------------------------------

def _render_fullscreen_broll_segment(
    broll_mp4: Path,
    overlay_png: Path,
    duration: float,
    out_mp4: Path,
    callout_png: Path | None = None,
    callout_start: float = 0.45,
    grade_broll: bool = True,
) -> Path:
    n = max(int(round(duration * FPS)), 1)
    grade_part = f",{LUXURY_BROLL_GRADE}" if grade_broll else ""
    if callout_png is not None:
        se.run([
            se.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
            "-stream_loop", "-1", "-i", str(broll_mp4),
            "-loop", "1", "-framerate", str(FPS), "-i", str(overlay_png),
            "-loop", "1", "-framerate", str(FPS), "-i", str(callout_png),
            "-filter_complex",
            f"[0:v]scale={VW}:{VH}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={VW}:{VH},fps={FPS}{grade_part},setsar=1,format=yuv420p[bg];"
            f"[1:v]format=rgba[ov1];"
            f"[2:v]format=rgba,fade=t=in:st={callout_start:.2f}:d=0.22:alpha=1[ov2];"
            f"[bg][ov1]overlay=0:0:format=auto[c1];"
            f"[c1][ov2]overlay=0:0:format=auto,fps={FPS},format=yuv420p[v]",
            "-map", "[v]", "-an", "-frames:v", str(n),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
            "-r", str(FPS), "-pix_fmt", "yuv420p", str(out_mp4),
        ], timeout=120)
    else:
        se.run([
            se.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
            "-stream_loop", "-1", "-i", str(broll_mp4),
            "-loop", "1", "-framerate", str(FPS), "-i", str(overlay_png),
            "-filter_complex",
            f"[0:v]scale={VW}:{VH}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={VW}:{VH},fps={FPS}{grade_part},setsar=1,format=yuv420p[bg];"
            f"[1:v]format=rgba,fade=t=in:st=0:d=0.18:alpha=1[ov];"
            f"[bg][ov]overlay=0:0:format=auto,fps={FPS},format=yuv420p[v]",
            "-map", "[v]", "-an", "-frames:v", str(n),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
            "-r", str(FPS), "-pix_fmt", "yuv420p", str(out_mp4),
        ], timeout=120)
    return out_mp4


def _concat_with_xfade(
    segments: list[tuple[Path, float]],
    transitions: list[str],
    xfade_d: float,
    out_mp4: Path,
) -> tuple[float, list[float]]:
    """Join segments with smooth FFmpeg xfade transitions; return (total_duration, transition_times)."""
    if len(segments) == 1:
        se._concat_videos([segments[0][0]], out_mp4)
        return segments[0][1], []

    inputs: list[str] = []
    for seg_path, _ in segments:
        inputs.extend(["-i", str(seg_path)])

    fc: list[str] = []
    for idx in range(len(segments)):
        fc.append(f"[{idx}:v]fps={FPS},format=yuv420p,settb=AVTB[s{idx}]")

    cum_d = segments[0][1]
    prev_lbl = "[s0]"
    trans_times: list[float] = []

    for i in range(1, len(segments)):
        tr = transitions[min(i - 1, len(transitions) - 1)]
        offset = se.fr30(max(0.0, cum_d - xfade_d))
        trans_times.append(offset)
        out_lbl = "[v]" if i == len(segments) - 1 else f"[x{i}]"
        fc.append(f"{prev_lbl}[s{i}]xfade=transition={tr}:duration={xfade_d:.3f}:offset={offset:.3f}{out_lbl}")
        cum_d = se.fr30(offset + segments[i][1])
        prev_lbl = out_lbl

    se.run([
        se.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        *inputs,
        "-filter_complex", ";".join(fc),
        "-map", "[v]", "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-r", str(FPS), "-pix_fmt", "yuv420p", str(out_mp4),
    ], timeout=180)
    return cum_d, trans_times


# ---------------------------------------------------------------------------
# v10 Upgrade #6: Editorial Poster Cover (1080x1920)
# ---------------------------------------------------------------------------

def generate_cover_image(
    hook_broll: Path,
    chart_clip: Path,
    hook_copy: dict[str, Any],
    contrast_pair: tuple[str, str],
    series_label: str,
    out_png: Path,
    work: Path,
    accent: tuple[int, int, int] = (245, 198, 72),
    episode_number: int = 1,
    lang: str = "en",
) -> Path:
    """High-budget Editorial Poster Cover (1080x1920):
    - Moody dark-gold-emerald Wall Street backdrop
    - Sleek EP. 01 + series tag at top of profile-grid safe zone
    - Giant high-contrast 3-word hook typography with crisp glow & shadow
    - Angled/layered live TradingView chart card with soft drop shadow & emerald rim glow
    - Red/green contrast badge with crimson strikethrough + emerald pill
    - All hero elements strictly inside profile-grid safe zone (x: 90..910, y: 420..1460)
    """
    # Cover backdrop is ALWAYS the exact same B-roll as the opening hook (0:00-0:03),
    # so the poster and the first frames of the Short share one visual identity.
    bg_src = Path(hook_broll)

    bg_raw = _extract_frame_png(bg_src, work / "_cover_bg_raw.png", ss=1.0)
    ch_raw = _extract_frame_png(chart_clip, work / "_cover_chart_raw.png", ss=1.4)

    bg = Image.open(bg_raw).convert("RGBA")
    scale = max(VW / bg.width, VH / bg.height)
    bg = bg.resize((int(round(bg.width * scale)), int(round(bg.height * scale))), Image.Resampling.LANCZOS)
    left = (bg.width - VW) // 2
    top = (bg.height - VH) // 2
    canvas = bg.crop((left, top, left + VW, top + VH))
    canvas = ImageEnhance.Contrast(canvas).enhance(1.16)
    canvas = ImageEnhance.Color(canvas).enhance(0.88)

    # Rich dark-gold-emerald editorial scrim + subtle warm gold & emerald ambient halos
    scrim = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scrim)
    for y in range(VH):
        if y < 380:
            a = 175
        elif y < 1490:
            a = 188
        else:
            a = 205
        sd.line([(0, y), (VW, y)], fill=(6, 10, 16, a))
    canvas = Image.alpha_composite(canvas, scrim)

    # Atmospheric radial glows (warm gold behind headline, emerald behind chart card)
    halo = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    hd = ImageDraw.Draw(halo)
    hd.ellipse([SAFE_CX - 360, 440, SAFE_CX + 360, 860], fill=(245, 198, 72, 34))
    hd.ellipse([SAFE_CX - 380, 820, SAFE_CX + 380, 1340], fill=(34, 197, 94, 36))
    halo = halo.filter(ImageFilter.GaussianBlur(radius=95))
    canvas = Image.alpha_composite(canvas, halo)

    draw = ImageDraw.Draw(canvas)

    # Unified series header, identical format + styling to the in-video top badge:
    # e.g. "NY OPEN PLAYBOOK · #01" (EN) / "APERTURA NY · #01" (ES)
    ep_num = max(1, int(episode_number))
    header_label = (series_label or "").strip()
    if not re.search(r"#\d+", header_label):
        header_label = f"{header_label} · #{ep_num:02d}".strip(" ·")
    f_ser = _fit_font(draw, header_label, 560, 30, 18)
    sb = draw.textbbox((0, 0), header_label, font=f_ser)
    sw, sh = sb[2] - sb[0], sb[3] - sb[1]
    pw, ph = sw + 52, sh + 26
    hx0 = SAFE_CX - pw // 2
    hy0 = 428
    draw.rounded_rectangle(
        [hx0, hy0, hx0 + pw, hy0 + ph],
        radius=ph // 2,
        fill=(10, 14, 22, 236),
        outline=(*accent, 230),
        width=2,
    )
    draw.text(
        (SAFE_CX - sw // 2 - sb[0], hy0 + (ph - sh) // 2 - sb[1]),
        header_label, font=f_ser, fill=(*accent, 255),
    )

    # Giant high-contrast hook typography (centered inside x: 90..910, y: 505..745)
    max_text_w = GRID_X_RIGHT - GRID_X_LEFT - 20
    fsize = 96
    y_cur = 505
    for row in hook_copy["lines"]:
        text = " ".join(r["t"] for r in row)
        is_hl = any(r.get("hl") for r in row)
        use_font = _fit_font(draw, text, max_text_w, fsize, 48)
        fill = (*accent, 255) if is_hl else (255, 255, 255, 255)
        spr = _render_scaled_text_layer(text, use_font, fill, 1.0, 1.0, accent if is_hl else None)
        canvas.alpha_composite(spr, (SAFE_CX - spr.width // 2, y_cur - 22))
        tb = draw.textbbox((0, 0), text, font=use_font)
        y_cur += (tb[3] - tb[1]) + 34

    # Crisp angled/layered live TradingView chart card (y: 775..1265, strictly inside x: 90..910)
    card_w, card_h = 740, 420
    # Crop active candlestick zone (lower-middle 70% where price action & arrows are vivid)
    ch = Image.open(ch_raw).convert("RGBA")
    cw_src, ch_src = ch.size
    crop_top = int(ch_src * 0.22)
    crop_bot = int(ch_src * 0.94)
    ch_cropped = ch.crop((0, crop_top, cw_src, crop_bot))
    ch_scale = max(card_w / ch_cropped.width, card_h / ch_cropped.height)
    ch_resized = ch_cropped.resize(
        (int(round(ch_cropped.width * ch_scale)), int(round(ch_cropped.height * ch_scale))),
        Image.Resampling.LANCZOS,
    )
    cl = (ch_resized.width - card_w) // 2
    ct = (ch_resized.height - card_h) // 2
    ch_fit = ch_resized.crop((cl, ct, cl + card_w, ct + card_h))
    ch_fit = ImageEnhance.Contrast(ch_fit).enhance(1.18)
    ch_fit = ImageEnhance.Sharpness(ch_fit).enhance(1.35)

    # Rounded mask + emerald rim border + LIVE CLASS badge on foreground card
    mask = Image.new("L", (card_w, card_h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, card_w - 1, card_h - 1], radius=28, fill=255)
    fg_card = Image.new("RGBA", (card_w + 40, card_h + 40), (0, 0, 0, 0))
    # Soft emerald outer rim glow
    rim_glow = Image.new("RGBA", (card_w + 40, card_h + 40), (0, 0, 0, 0))
    ImageDraw.Draw(rim_glow).rounded_rectangle([18, 18, card_w + 22, card_h + 22], radius=30, outline=(34, 197, 94, 200), width=10)
    rim_glow = rim_glow.filter(ImageFilter.GaussianBlur(radius=9))
    fg_card = Image.alpha_composite(fg_card, rim_glow)
    fg_card.paste(ch_fit, (20, 20), mask)
    fcd = ImageDraw.Draw(fg_card)
    fcd.rounded_rectangle([20, 20, card_w + 19, card_h + 19], radius=28, outline=(34, 197, 94, 255), width=4)

    # LIVE CLASS pill on card top-left (dynamically sized so text never clips)
    f_live = _font(22)
    live_txt = _ui(lang, "cover_pill")
    lbb = fcd.textbbox((0, 0), live_txt, font=f_live)
    lw = lbb[2] - lbb[0]
    fcd.rounded_rectangle([40, 38, 76 + lw + 22, 80], radius=16, fill=(8, 12, 20, 236), outline=(34, 197, 94, 245), width=2)
    fcd.ellipse([54, 53, 66, 65], fill=(34, 197, 94, 255))
    fcd.text((76, 46), live_txt, font=f_live, fill=(240, 253, 244, 255))

    # Back depth card rotated +2.2 deg
    back_card = Image.new("RGBA", (card_w + 40, card_h + 40), (0, 0, 0, 0))
    ImageDraw.Draw(back_card).rounded_rectangle(
        [20, 20, card_w + 19, card_h + 19], radius=28, fill=(14, 19, 30, 235), outline=(245, 198, 72, 165), width=3
    )
    back_rot = back_card.rotate(-2.4, resample=Image.Resampling.BICUBIC, expand=True)

    # Soft dark drop shadow under foreground rotated card
    fg_rot = fg_card.rotate(2.0, resample=Image.Resampling.BICUBIC, expand=True)
    sh_alpha = fg_rot.split()[3].point(lambda px: int(px * 0.65))
    shadow = Image.merge("RGBA", (
        Image.new("L", fg_rot.size, 0),
        Image.new("L", fg_rot.size, 0),
        Image.new("L", fg_rot.size, 0),
        sh_alpha,
    )).filter(ImageFilter.GaussianBlur(radius=16))

    card_cy = 1020
    canvas.alpha_composite(back_rot, (SAFE_CX - back_rot.width // 2 + 10, card_cy - back_rot.height // 2 + 8))
    canvas.alpha_composite(shadow, (SAFE_CX - shadow.width // 2 + 6, card_cy - shadow.height // 2 + 18))
    canvas.alpha_composite(fg_rot, (SAFE_CX - fg_rot.width // 2, card_cy - fg_rot.height // 2))

    # Red/Green contrast badge at y=1305..1425 (strictly inside x: 90..910, y: 420..1460)
    draw = ImageDraw.Draw(canvas)
    bad_label, good_label = contrast_pair
    cx0, cx1 = GRID_X_LEFT + 6, GRID_X_RIGHT - 6
    cy0, cy1 = 1310, 1426
    ch_pill = cy1 - cy0
    draw.rounded_rectangle([cx0, cy0, cx1, cy1], radius=28, fill=(10, 14, 24, 245), outline=(34, 197, 94, 235), width=3)
    draw.rounded_rectangle([cx0 + 408, cy0 + 12, cx1 - 14, cy1 - 12], radius=20, fill=(34, 197, 94, 65), outline=(34, 197, 94, 210), width=2)

    f_bad = _fit_font(draw, bad_label, 285, 32, 18)
    f_good = _fit_font(draw, good_label, 325, 32, 18)
    f_vs = _font(22)

    # Left red X + crimson strikethrough
    draw.ellipse([cx0 + 22, cy0 + 36, cx0 + 62, cy0 + 76], fill=(239, 68, 68, 255))
    draw.line([(cx0 + 34, cy0 + 48), (cx0 + 50, cy0 + 64)], fill=(255, 255, 255, 255), width=4)
    draw.line([(cx0 + 50, cy0 + 48), (cx0 + 34, cy0 + 64)], fill=(255, 255, 255, 255), width=4)
    bad_bb = draw.textbbox((0, 0), bad_label, font=f_bad)
    bad_w, bad_h = bad_bb[2] - bad_bb[0], bad_bb[3] - bad_bb[1]
    bad_tx = cx0 + 74
    bad_ty = cy0 + (ch_pill - bad_h) // 2 - 4
    draw.text((bad_tx, bad_ty), bad_label, font=f_bad, fill=(254, 202, 202, 195))
    draw.line([(bad_tx - 6, cy0 + ch_pill // 2), (bad_tx + bad_w + 8, cy0 + ch_pill // 2)], fill=(239, 68, 68, 255), width=6)

    # Center VS
    vs_cx = cx0 + 372
    vs_bb = draw.textbbox((0, 0), "VS", font=f_vs)
    draw.rounded_rectangle([vs_cx - 26, cy0 + 36, vs_cx + 26, cy0 + 76], radius=12, fill=(32, 38, 52, 240))
    draw.text((vs_cx - (vs_bb[2] - vs_bb[0]) // 2, cy0 + 44), "VS", font=f_vs, fill=(245, 198, 72, 255))

    # Right emerald check + good label
    gx = cx0 + 422
    draw.ellipse([gx, cy0 + 36, gx + 40, cy0 + 76], fill=(34, 197, 94, 255))
    draw.line([(gx + 10, cy0 + 56), (gx + 17, cy0 + 64), (gx + 31, cy0 + 47)], fill=(8, 14, 18, 255), width=5)
    good_bb = draw.textbbox((0, 0), good_label, font=f_good)
    draw.text((gx + 52, cy0 + (ch_pill - (good_bb[3] - good_bb[1])) // 2 - 4), good_label, font=f_good, fill=(255, 255, 255, 255))

    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_png, format="PNG", optimize=True)
    return out_png


def build_v9_ass(
    path: Path,
    words: list[tuple[float, float, str]],
    duration: float,
    *,
    caption_x: int = SAFE_CX,
    caption_y: int = 1445,
) -> Path:
    """Build UI-safe karaoke ASS captions with protected acronyms & colored power words."""
    norm_words = v9.normalize_caption_words(words)
    phrases = se.group_phrases(norm_words, max_words=4, max_chars=22)

    font_name = "Archivo Black"
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {VW}
PlayResY: {VH}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font_name},74,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,8,4,2,60,170,360,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    col_white = "&H00FFFFFF&"
    col_active_gold = "&H0048C6F5&"     # Bright warm gold (#F5C648)
    col_power_gold = "&H000B9EF5&"      # Vivid amber-gold (#F59E0B)
    col_power_emerald = "&H005EC522&"   # Vivid emerald (#22C55E)
    col_soft_emerald = "&H008CE06E&"    # Soft emerald for non-active power word
    col_soft_gold = "&H006CD0FA&"       # Soft gold for non-active power word

    ev: list[str] = []
    for pi, ph in enumerate(phrases):
        p_start = ph[0][0] if pi == 0 else max(ph[0][0] - 0.04, phrases[pi - 1][-1][1])
        p_end = phrases[pi + 1][0][0] - 0.04 if pi + 1 < len(phrases) else min(ph[-1][1] + 0.30, duration)
        p_end = max(p_end, ph[-1][1])
        if p_end - p_start < 0.08:
            p_end = min(duration, p_start + 0.08)
        for wi, (s, e, w) in enumerate(ph):
            a = p_start if wi == 0 else s
            b = ph[wi + 1][0] if wi + 1 < len(ph) else p_end
            if b <= a:
                b = a + 0.05
            parts = []
            for j, (_, _, ww) in enumerate(ph):
                t = se.ass_escape(ww.upper())
                pw = v9.classify_power_word(ww)
                if j == wi:
                    if pw == "emerald":
                        c = col_power_emerald
                    elif pw == "gold":
                        c = col_power_gold
                    else:
                        c = col_active_gold
                    parts.append(f"{{\\c{c}}}{t}{{\\c{col_white}}}")
                else:
                    if pw == "emerald":
                        parts.append(f"{{\\c{col_soft_emerald}}}{t}{{\\c{col_white}}}")
                    elif pw == "gold":
                        parts.append(f"{{\\c{col_soft_gold}}}{t}{{\\c{col_white}}}")
                    else:
                        parts.append(t)
            ev.append(
                f"Dialogue: 1,{se.ass_time(a)},{se.ass_time(b)},Cap,,0,0,0,,"
                f"{{\\pos({caption_x},{caption_y})}}"
                + " ".join(parts)
            )
    path = Path(path)
    path.write_text(header + "\n".join(ev) + "\n", encoding="utf-8")
    return path


def _trim_wav_tail(src_wav: Path, dest_wav: Path, max_dur: float) -> Path:
    """Trim dead trailing silence for tight pacing and seamless loop ending."""
    se.run([
        se.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src_wav),
        "-af", f"atrim=0:{max_dur:.3f},afade=t=out:st={max(0.0, max_dur - 0.05):.3f}:d=0.05",
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(dest_wav),
    ], timeout=60)
    return dest_wav


def _tighten_beat_wav(src_wav: Path, words: list[tuple[float, float, str]], dest_wav: Path, pad_tail: float = 0.08) -> tuple[Path, float]:
    raw_d = se.media_duration(src_wav)
    speech_end = (words[-1][1] + pad_tail) if words else raw_d
    target = min(raw_d, max(0.25, speech_end))
    _trim_wav_tail(src_wav, dest_wav, target)
    return dest_wav, target


def _mix_studio_audio_2pass(
    master_vo: Path,
    music: Path,
    whoosh: Path,
    pop: Path,
    bass_hit: Path,
    *,
    whoosh_times: list[float],
    pop_times: list[float],
    total_d: float,
    work: Path,
    out_wav: Path,
) -> Path:
    """Studio podcast vocal chain + real sidechaincompress ducking + procedural SFX + 2-pass -14 LUFS."""
    pre_mix = work / "v10_pre_loudnorm.wav"

    inputs = [
        "-i", str(master_vo),
        "-stream_loop", "-1", "-i", str(music),
        "-i", str(whoosh),
        "-i", str(pop),
        "-i", str(bass_hit),
    ]
    fc_parts = [
        f"[0:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:{total_d:.3f},"
        "highpass=f=85,equalizer=f=180:width_type=o:width=1.2:g=2.2,"
        "equalizer=f=3200:width_type=o:width=1.5:g=1.8,"
        "acompressor=threshold=-18dB:ratio=3:attack=8:release=120:makeup=2,"
        "alimiter=limit=-1.5dB,asplit=2[vo_mix][vo_sc]",
        f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.14,"
        f"afade=t=in:st=0:d=0.4,afade=t=out:st={max(0.0, total_d - 0.5):.3f}:d=0.5,"
        f"atrim=0:{total_d:.3f}[bg_raw]",
        "[bg_raw][vo_sc]sidechaincompress=threshold=0.025:ratio=6:attack=25:release=320:makeup=1[bg_ducked]",
    ]

    mix_labels = ["[vo_mix]", "[bg_ducked]"]

    fc_parts.append(
        "[4:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.18,adelay=40|40[sfx_bass]"
    )
    mix_labels.append("[sfx_bass]")

    for idx, wt in enumerate(whoosh_times):
        ms = max(0, int(round(wt * 1000)))
        lbl = f"[sfx_w{idx}]"
        fc_parts.append(
            f"[2:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.18,adelay={ms}|{ms}{lbl}"
        )
        mix_labels.append(lbl)

    for idx, pt in enumerate(pop_times):
        ms = max(0, int(round(pt * 1000)))
        lbl = f"[sfx_p{idx}]"
        fc_parts.append(
            f"[3:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.22,adelay={ms}|{ms}{lbl}"
        )
        mix_labels.append(lbl)

    fc_parts.append(
        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0,"
        f"atrim=0:{total_d:.3f}[pre]"
    )

    se.run([
        se.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        *inputs,
        "-filter_complex", ";".join(fc_parts),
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
        "-i", str(pre_mix),
        "-af", ln_filter,
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out_wav),
    ], timeout=120)
    return out_wav


def _avatar_visuals() -> dict[str, Path]:
    cdir = Path(__file__).resolve().parent / "assets" / "character_video"
    return {
        "hook": cdir / "loop_hook.mp4",
        "cut1": cdir / "loop_analytical.mp4",
        "risk": cdir / "loop_office_focus.mp4",
        "outro": cdir / "loop_hook.mp4",
    }


def render_v9_short(
    lang: str,
    sources: dict[str, Any],
    work: Path,
    out_mp4: Path,
    *,
    video_id: str,
    video_title: str,
    video_url: str,
    class_clips: list[tuple[Path, str, float, float]],
    topic: str = "spx_pairing",
    asset: str = "SPX",
    seed: str | None = None,
    hook_override: str | None = None,
    format_mode: str = "auto",
    ledger_path: Path | None = None,
    update_ledger: bool = True,
    episode_number: int | None = None,
    hook_id: str | None = None,
) -> dict[str, Any]:
    """Render a full v10 Studio Short with all 6 agency-grade upgrades & 1-and-1 alternation."""
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    lang_key = "en" if lang == "en" else "es"
    disclaimer = DISCLAIMER_EN if lang_key == "en" else DISCLAIMER_ES
    seed_str = seed or f"{dt.date.today().isoformat()}|{video_id}|{lang_key}|v10"
    ledger = v9.load_ledger(ledger_path)

    # 1. Resolve 1-and-1 alternation format & episode series tag
    resolved_format = v9.select_v9_format(format_mode, ledger=ledger)
    episode_num = max(1, int(episode_number)) if episode_number is not None else v9.next_episode_number(ledger)
    series_label = v9.series_tag(lang_key, episode_num)

    # 2. Select fresh non-repeating hook archetype + visual sources
    archetype = v9.select_hook_archetype(seed_str, ledger=ledger, override_id=hook_id or hook_override)
    hook_copy = v9.render_hook_copy(archetype, lang=lang_key, asset=asset)

    hf_pool = v9.list_higgsfield_brolls()
    if len(hf_pool) < 3:
        raise RuntimeError(f"Expected >=3 Higgsfield B-rolls, found {len(hf_pool)}")

    hook_broll = v9.pick_non_repeating_brolls(
        hf_pool, 1, seed_str, ledger=ledger, ledger_key="used_hook_visuals",
        preferred_first=hook_copy["preferred_broll"],
    )[0]
    other_brolls = v9.pick_non_repeating_brolls(
        hf_pool, 3, seed_str + "|cutaways", ledger=ledger, ledger_key="used_brolls",
        exclude_names={hook_broll.name},
    )
    # Clean, intentional B-roll mapping (no stray bridge B-roll between the two charts):
    #   Hook = archetype hero B-roll (mistake_callout -> Wall Street)
    #   1% Risk = 3D candles, Outro = desk / monitors
    risk_pick = _pick_named_broll(hf_pool, RISK_BROLL_V10, exclude={hook_broll.name})
    if risk_pick is None:
        risk_pick = other_brolls[0]
    outro_pick = _pick_named_broll(hf_pool, OUTRO_BROLL_V10, exclude={hook_broll.name, risk_pick.name})
    if outro_pick is None:
        outro_pick = next((b for b in other_brolls if b.name != risk_pick.name), risk_pick)
    cutaway_1 = risk_pick
    cutaway_2 = risk_pick
    outro_broll = outro_pick

    if resolved_format == "v9_avatar":
        av = _avatar_visuals()
        seg_hook_src = av["hook"] if av["hook"].exists() else hook_broll
        seg_cut1_src = av["cut1"] if av["cut1"].exists() else cutaway_1
        seg_risk_src = av["risk"] if av["risk"].exists() else cutaway_2
        seg_outro_src = av["outro"] if av["outro"].exists() else outro_broll
        grade_broll = False
    else:
        seg_hook_src = hook_broll
        seg_cut1_src = cutaway_1
        seg_risk_src = cutaway_2
        seg_outro_src = outro_broll
        grade_broll = True

    speaking_channel = sh.CHANNEL_ANDREW_EN if lang_key == "en" else sh.CHANNEL_VG_COACH_ES
    speaking_hook = sh.pick_speaking_hook(speaking_channel, seed=seed_str, ledger=ledger)
    speaking_spec = sh.speaking_hook_spec(speaking_hook.name) if speaking_hook else None
    if speaking_hook and speaking_spec:
        hook_copy = dict(hook_copy)
        hook_copy["voice_text"] = str(speaking_spec["spoken"])
        seg_hook_src = speaking_hook
        grade_broll = False

    # 3. Load tight topic teaching script + finance honesty check
    teach = (TOPIC_TEACHING_SCRIPTS.get(topic) or TOPIC_TEACHING_SCRIPTS["spx_pairing"])[lang_key]
    full_script = " ".join([
        hook_copy["voice_text"],
        teach["part_a"],
        teach["part_b"],
        teach["risk_beat"],
        teach["outro_voice"],
    ])
    ok_copy, copy_violations = v9.validate_honest_finance_copy(full_script, lang_key)
    if not ok_copy:
        raise ValueError(f"Script failed honesty & finance compliance check: {copy_violations}")

    voice_rates = voice_rates_for_lang(lang_key)

    # 4. Synthesize Edge TTS with dynamic per-beat rate variation + strip dead trailing pauses
    if speaking_hook and speaking_spec:
        hook_wav_r = se.extract_audio_wav(speaking_hook, work / "v10_hook_talk.wav")
        hook_words = sh.caption_words(str(speaking_spec["spoken"]), se.media_duration(hook_wav_r))
    else:
        hook_wav_r, hook_words, _ = se.synthesize_voice_words(
            hook_copy["voice_text"], lang_key, sources, work, "v10_hook_vo", rate_override=voice_rates["hook"]
        )
    part_a_wav_r, part_a_words, _ = se.synthesize_voice_words(
        teach["part_a"], lang_key, sources, work, "v10_part_a_vo", rate_override=voice_rates["part_a"]
    )
    part_b_wav_r, part_b_words, _ = se.synthesize_voice_words(
        teach["part_b"], lang_key, sources, work, "v10_part_b_vo", rate_override=voice_rates["part_b"]
    )
    risk_wav_r, risk_words, _ = se.synthesize_voice_words(
        teach["risk_beat"], lang_key, sources, work, "v10_risk_vo", rate_override=voice_rates["risk"]
    )
    outro_wav_r, outro_words, _ = se.synthesize_voice_words(
        teach["outro_voice"], lang_key, sources, work, "v10_outro_vo", rate_override=voice_rates["outro"]
    )

    if speaking_hook:
        hook_wav, d_hook_a = hook_wav_r, se.media_duration(hook_wav_r)
    else:
        hook_wav, d_hook_a = _tighten_beat_wav(hook_wav_r, hook_words, work / "v10_hook_tight.wav", pad_tail=0.08)
    part_a_wav, d_part_a = _tighten_beat_wav(part_a_wav_r, part_a_words, work / "v10_part_a_tight.wav", pad_tail=0.08)
    part_b_wav, d_part_b = _tighten_beat_wav(part_b_wav_r, part_b_words, work / "v10_part_b_tight.wav", pad_tail=0.08)
    risk_wav, d_risk_a = _tighten_beat_wav(risk_wav_r, risk_words, work / "v10_risk_tight.wav", pad_tail=0.08)
    # Outro: never chop the final word; restore its natural release and add a clean tail pad.
    outro_tight, _ = _tighten_beat_wav(outro_wav_r, outro_words, work / "v10_outro_tight.wav", pad_tail=0.20)
    outro_wav, d_outro_a = _restore_outro_tail_and_pad(
        outro_tight, work / "v10_outro_vo.mp3", work / "v10_outro_padded.wav", pad_s=OUTRO_TAIL_PAD_V10_S,
    )
    d_outro_speech = max(0.25, d_outro_a - OUTRO_TAIL_PAD_V10_S)

    # Tight segment durations accounting for 0.20s xfade overlaps (target 32-37s total)
    # Scene plan: Hook -> Chart A -> Chart B -> 1% Risk -> Outro, joined by 0.22s xfades that
    # land inside a >=0.30s breathing silence between voice beats (no overlap, no J-cut lead).
    xfade_d = se.fr30(XFADE_V10_S)
    timeline = plan_v10_timeline({
        "hook": d_hook_a,
        "part_a": d_part_a,
        "part_b": d_part_b,
        "risk": d_risk_a,
        "outro": d_outro_speech,
    }, xfade_d=xfade_d)
    seg_hook_d, seg_chart_a_d, seg_chart_b_d, seg_risk_d, seg_outro_d = timeline["seg_durs"]

    # 5. Prepare Ken-Burns zoomed real class chart clips (Panel A + Panel B, ungraded & sharp)
    src_a, panel_a, s_a, e_a = class_clips[0]
    src_b, panel_b, s_b, e_b = class_clips[1] if len(class_clips) > 1 else class_clips[0]

    zoom_a_mp4 = work / "v10_zoom_chart_a.mp4"
    zoom_b_mp4 = work / "v10_zoom_chart_b.mp4"
    v9.render_zoomed_panel_clip(
        src_a, zoom_a_mp4, panel=panel_a, out_w=VW, out_h=1030,
        duration=seg_chart_a_d + 0.5, ss=8.0, ken_burns_zoom=1.10,
    )
    v9.render_zoomed_panel_clip(
        src_b, zoom_b_mp4, panel=panel_b, out_w=VW, out_h=1030,
        duration=seg_chart_b_d + 0.5, ss=10.0, ken_burns_zoom=1.10,
    )

    # 6. Generate Editorial Poster Cover PNG (<stem>_cover.png)
    cover_png = out_mp4.with_name(f"{out_mp4.stem}_cover.png")
    generate_cover_image(
        seg_hook_src, zoom_a_mp4, hook_copy, teach["contrast"],
        series_label, cover_png, work, episode_number=episode_num, lang=lang_key,
    )

    # 7. Render each v10 Studio visual segment
    s1 = _render_kinetic_hook_segment(
        seg_hook_src, hook_copy, teach["contrast"], series_label, disclaimer,
        seg_hook_d, work / "seg1_v10_hook.mp4", grade_broll=grade_broll,
    )
    s2 = _render_v10_chart_multi_beat_segment(
        zoom_a_mp4, series_label, teach["step_a"],
        teach["callout_a"][0], teach["callout_a"][1],
        teach.get("flash_a", teach["callout_a"]),
        disclaimer, seg_chart_a_d, work / "seg2_v10_chart_a.mp4", work, "chart_a",
        accent=(34, 197, 94), spot_box=(175, 290, 810, 845), lang=lang_key,
    )

    cut1_hud = work / "v10_cut1_hud.png"
    risk_hud = work / "v10_risk_hud.png"
    risk_cal = work / "v10_risk_callout.png"
    outro_ov = work / "v10_outro_ov.png"
    prog_bar_png = _make_progress_bar_png(work / "v10_progress_bar.png")

    _draw_broll_hud_overlay(series_label, teach["step_b"], disclaimer).save(cut1_hud)
    _draw_broll_hud_overlay(series_label, teach["step_risk"], disclaimer).save(risk_hud)
    _draw_chart_callout_overlay(
        teach["callout_risk"][0], teach["callout_risk"][1],
        y_card=830, accent=(245, 158, 11), draw_focus_box=False,
    ).save(risk_cal)
    _draw_outro_overlay(
        teach["outro_cta"], teach["outro_sub"], series_label, disclaimer, step_label=_ui(lang_key, "outro_step"),
    ).save(outro_ov)

    # (Removed the 1.5s B-roll bridge between Chart A and Chart B: it flashed ~1s and forced a
    #  hard-feeling cut into Chart B, and shifted the risk/outro B-roll assignment.)
    s4 = _render_v10_chart_multi_beat_segment(
        zoom_b_mp4, series_label, teach["step_b"],
        teach["callout_b"][0], teach["callout_b"][1],
        teach.get("flash_b", teach["callout_b"]),
        disclaimer, seg_chart_b_d, work / "seg4_v10_chart_b.mp4", work, "chart_b",
        accent=(245, 198, 72), spot_box=(195, 315, 795, 855), lang=lang_key,
    )
    s5 = _render_fullscreen_broll_segment(
        seg_risk_src, risk_hud, seg_risk_d, work / "seg5_v10_risk.mp4",
        callout_png=risk_cal, callout_start=0.35, grade_broll=grade_broll,
    )
    s6 = _render_fullscreen_broll_segment(
        seg_outro_src, outro_ov, seg_outro_d, work / "seg6_v10_outro.mp4", grade_broll=grade_broll,
    )

    # 8. Join segments with smooth cinematic xfade transitions
    concat_silent = work / "v10_xfade_silent.mp4"
    seg_specs = [
        (s1, seg_hook_d),
        (s2, seg_chart_a_d),
        (s4, seg_chart_b_d),
        (s5, seg_risk_d),
        (s6, seg_outro_d),
    ]
    transitions = ["fade", "fade", "fade", "fade"]
    total_d, trans_times = _concat_with_xfade(seg_specs, transitions, xfade_d, concat_silent)
    t2, t_b, t5, t6 = trans_times  # Hook->A, A->B, B->Risk, Risk->Outro

    # 9. Clean voice timeline: >=0.30s breathing silence between major beats, zero overlaps/J-cuts
    slot_hook = timeline["slots"]["hook"]
    slot_part_a = timeline["slots"]["part_a"]
    slot_part_b = timeline["slots"]["part_b"]
    slot_risk = timeline["slots"]["risk"]
    slot_outro = timeline["slots"]["outro"]

    voice_slots = [
        (hook_wav, slot_hook),
        (part_a_wav, slot_part_a),
        (part_b_wav, slot_part_b),
        (risk_wav, slot_risk),
        (outro_wav, slot_outro),
    ]
    master_vo = work / "v10_master_vo.wav"
    se.assemble_delayed_voices(voice_slots, total_d, master_vo)

    # 100% continuous, frame-accurate karaoke captions locked to exact padded voice slot starts
    body_words = sorted(
        [(s + slot_hook, e + slot_hook, w) for s, e, w in hook_words]
        + [(s + slot_part_a, e + slot_part_a, w) for s, e, w in part_a_words]
        + [(s + slot_part_b, e + slot_part_b, w) for s, e, w in part_b_words]
        + [(s + slot_risk, e + slot_risk, w) for s, e, w in risk_words]
        + [(s + slot_outro, e + slot_outro, w) for s, e, w in outro_words
           if s + slot_outro < total_d - 0.02],
        key=lambda x: x[0],
    )
    burn_ass = build_v9_ass(work / "v10_captions_burn.ass", body_words, total_d, caption_x=SAFE_CX, caption_y=1445)

    # 10. Studio vocal chain + real sidechaincompress ducking + synchronized SFX + 2-pass -14.0 LUFS
    music, whoosh, pop, riser, bass_hit = se.ensure_audio_assets(work, seed=seed_str)
    # Pop times: contrast card (0.68s), spotlight A (~t2 + 3.0s), spotlight B (~t4 + 2.6s), risk badge (t5 + 0.35s)
    pop_times = [0.68, t2 + 2.95, t_b + 2.55, t5 + 0.35]
    final_audio = _mix_studio_audio_2pass(
        master_vo, music, whoosh, pop, bass_hit,
        whoosh_times=[max(0.0, tt - 0.04) for tt in trans_times],
        pop_times=pop_times,
        total_d=total_d,
        work=work,
        out_wav=work / "v10_final_mix.wav",
    )

    # 11. Burn karaoke captions + 10px gold-to-emerald top progress bar at y=0 + mux final 1080x1920 30fps MP4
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

    video_meta = {"title": video_title, "url": video_url}
    yt_meta = se.youtube_snippet(
        lang_key, "recap", video_meta,
        asset=asset, topic=topic, episode_number=episode_num,
        seed=seed_str, ledger=ledger,
    )
    tt_cap = se.tiktok_caption(lang_key, "recap", video_meta, topic=topic, episode_number=episode_num)

    # 12. Record run in anti-repeat history ledger (including title_format_id & topic)
    if update_ledger:
        new_ledger = v9.record_run_in_ledger(
            ledger,
            video_id=video_id,
            segments=[(s_a, e_a, topic), (s_b, e_b, topic)],
            hook_id=hook_copy["hook_id"],
            hook_visual=seg_hook_src.name,
            broll_names=[seg_risk_src.name, seg_outro_src.name],
            format_used=resolved_format,
            episode_number=episode_num,
            title_format_id=yt_meta.get("title_format_id"),
            topic=topic,
        )
        if speaking_hook:
            new_ledger = sh.record_speaking_hook(new_ledger, speaking_channel, speaking_hook.name)
        v9.save_ledger(new_ledger, ledger_path)

    return {
        "out_mp4": str(out_mp4),
        "cover_png": str(cover_png),
        "duration_s": total_d,
        "lang": lang_key,
        "engine_version": "v10_studio",
        "format_used": resolved_format,
        "episode_number": episode_num,
        "series_tag": series_label,
        "video_id": video_id,
        "video_title": video_title,
        "video_url": video_url,
        "topic": topic,
        "hook_id": hook_copy["hook_id"],
        "hook_label": hook_copy["hook_label"],
        "hook_visual": seg_hook_src.name,
        "speaking_hook": speaking_hook.name if speaking_hook else None,
        "speaking_channel": speaking_channel if speaking_hook else None,
        "broll_cutaways": [seg_risk_src.name, seg_outro_src.name],
        "broll_map": {"hook": seg_hook_src.name, "risk": seg_risk_src.name, "outro": seg_outro_src.name},
        "voice_slots": {k: round(v, 3) for k, v in timeline["slots"].items()},
        "voice_ends": {k: round(v, 3) for k, v in timeline["ends"].items()},
        "transition_times": [round(t, 3) for t in trans_times],
        "segment_durations": [round(d, 3) for d in timeline["seg_durs"]],
        "panels": [panel_a, panel_b],
        "transitions": transitions,
        "voice_rates": voice_rates,
        "full_script": full_script,
        "youtube_snippet": yt_meta,
        "tiktok_caption": tt_cap,
    }


# ---------------------------------------------------------------------------
# Daily production entry point: discover the latest @vectorgames_ class, pick two
# fresh teaching highlights (anti-repeat ledger), download only those sections,
# and render the v10 Studio Short. Raises on any failure so the caller can fall
# back to the previous engine instead of skipping the daily post.
# ---------------------------------------------------------------------------

def _load_class_cues(video_url: str, work: Path) -> list[dict[str, Any]]:
    """Captions first, then audio+Whisper, then a cached transcript for this class."""
    import whisper_transcript as wt

    cues, path = wt.load_class_cues(video_url, work)
    if cues:
        se.log(f"class transcript ready via {path} ({len(cues)} cues)")
        return cues
    return []


def _load_class_transcript_for_win_rate(
    video_url: str,
    work: Path,
    cues: list[dict[str, Any]],
    video_id: str,
) -> tuple[Any, str]:
    """Prefer the raw subtitle file saved by the daily pipeline (keeps word timings);
    if the captions came from youtube_transcript_api (no file saved), fetch the raw
    subtitles once; otherwise fall back to the already-parsed caption cues.
    Returns (transcript, kind)."""
    subs_dir = Path(work) / "subs"
    if subs_dir.exists():
        files = sorted(
            [p for p in subs_dir.iterdir() if p.suffix.lower() in (".vtt", ".srt", ".json3")],
            key=lambda p: (0 if "orig" in p.name else 1, p.name),
        )
        if files:
            return files[0], f"subtitle_file:{files[0].name}"
    try:
        sub = clip_sync.fetch_subtitles(video_url, subs_dir, extra_args=se.ytdlp_common_args(work))
        if sub and Path(sub).exists():
            return Path(sub), f"subtitle_file:{Path(sub).name}"
    except Exception:
        pass
    dest = Path(work) / "win_rate_cues.json"
    try:
        dest.write_text(json.dumps(list(cues or []), ensure_ascii=False), encoding="utf-8")
        return dest, "caption_cues"
    except Exception:
        return list(cues or []), "caption_cues"


def render_v11_daily_es_recap(
    sources: dict[str, Any],
    work: Path,
    out_mp4: Path,
    *,
    video_id: str,
    video_title: str,
    video_url: str,
    class_clips: list[tuple[Path, str, float, float]],
    transcript: Any,
    transcript_kind: str = "",
    topic: str = "spx_pairing",
    asset: str = "SPX",
    ledger_path: Path | None = None,
    update_ledger: bool = True,
) -> dict[str, Any]:
    """Daily 12:00 PM AST Spanish Short: v11 Director's Cut with RECAP 9:30 NY framing and
    the strictly zero-fabrication Coach Zuri win-rate extraction from THIS class transcript."""
    import v11_directors_cut as v11
    import win_rate_extractor as wre

    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    ledger_path = Path(ledger_path) if ledger_path else v9.DEFAULT_LEDGER_PATH
    ledger = v9.load_ledger(ledger_path)
    episode_num = v9.next_episode_number(ledger)
    seed_str = f"{dt.date.today().isoformat()}|{video_id}|es|v11recap"

    win_rate = None
    extraction_error = ""
    try:
        win_rate = wre.extract_win_rate(transcript, source_video_id=video_id)
    except Exception as e:  # never invent; a failed parse simply means no stat
        extraction_error = str(e)
        win_rate = None

    res = v11.render_v11_directors_cut(
        sources, work / "v11", Path(out_mp4),
        class_clips=class_clips,
        episode_number=episode_num,
        seed=seed_str,
        recap=True,
        win_rate=win_rate,
        source_video_id=video_id,
    )

    video_meta = {"title": video_title, "url": video_url}
    yt_meta = se.youtube_snippet(
        "es", "recap", video_meta,
        asset=asset, topic=topic, episode_number=episode_num,
        seed=seed_str, ledger=ledger,
    )
    tt_cap = se.tiktok_caption("es", "recap", video_meta, topic=topic, episode_number=episode_num)

    if update_ledger:
        starts = [(float(c[2]), float(c[3])) for c in class_clips] or [(0.0, 0.0)]
        new_ledger = v9.record_run_in_ledger(
            ledger,
            video_id=video_id,
            segments=[(a, b, topic) for a, b in starts],
            hook_id="v11_recap_scroll_stopper",
            hook_visual="hf_ny_open_wallstreet.mp4",
            broll_names=["hf_candlestick_momentum.mp4", "hf_trader_charts_focus.mp4"],
            format_used="v11_recap",
            episode_number=episode_num,
            title_format_id=yt_meta.get("title_format_id"),
            topic=topic,
        )
        v9.save_ledger(new_ledger, ledger_path)

    wr_public = None
    if win_rate:
        wr_public = {k: v for k, v in win_rate.items() if k != "candidates"}
    res.update({
        "lang": "es",
        "engine_version": "v10_studio",
        "directors_cut": "v11_recap",
        "format_used": "v11_recap",
        "episode_number": episode_num,
        "series_tag": v11.RECAP_BADGE_V11,
        "recap_badge": v11.RECAP_BADGE_V11,
        "video_id": video_id,
        "video_title": video_title,
        "video_url": video_url,
        "topic": topic,
        "win_rate_reported": wr_public,
        "win_rate_source": transcript_kind,
        "win_rate_extraction_error": extraction_error,
        "script": res.get("full_script") or "",
        "youtube_snippet": yt_meta,
        "tiktok_caption": tt_cap,
    })
    return res


def render_v12_daily_es_recap(
    sources: dict[str, Any],
    work: Path,
    out_mp4: Path,
    *,
    video_id: str,
    video_title: str,
    video_url: str,
    class_clips: list[tuple[Path, str, float, float]],
    transcript: Any,
    transcript_kind: str = "",
    topic: str = "spx_pairing",
    asset: str = "SPX",
    ledger_path: Path | None = None,
    update_ledger: bool = True,
    is_todays_session: bool = False,
) -> dict[str, Any]:
    """Daily Spanish Short: v12 MrBeast-style retention cut with RECAP 9:30 NY
    framing and the strictly zero-fabrication Coach Zuri win-rate extraction from THIS class
    transcript (same inputs as render_v11_daily_es_recap)."""
    import news_extractor as nxe
    import v12_mrbeast_cut as v12
    import win_rate_extractor as wre

    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    ledger_path = Path(ledger_path) if ledger_path else v9.DEFAULT_LEDGER_PATH
    ledger = v9.load_ledger(ledger_path)
    episode_num = v9.next_episode_number(ledger)
    seed_str = f"{dt.date.today().isoformat()}|{video_id}|es|v12mrbeast"

    win_rate = None
    extraction_error = ""
    try:
        win_rate = wre.extract_win_rate(transcript, source_video_id=video_id)
    except Exception as e:  # never invent; a failed parse simply means no stat
        extraction_error = str(e)
        win_rate = None

    # Zero-fabrication class announcement (ATM/VG tool update or macro news) from THIS transcript.
    announcement = None
    try:
        announcement = nxe.extract_class_announcement(transcript, source_video_id=video_id)
    except Exception as e:
        se.log(f"announcement extraction failed, showing none: {e}")
        announcement = None

    # The win rate was already extracted above (None = this class stated none). Pass it
    # explicitly and no transcript, so v12 never re-reads or substitutes another figure.
    res = v12.render_v12_mrbeast_cut(
        sources, work / "v12", Path(out_mp4),
        class_clips=class_clips,
        transcript_path=None,
        win_rate=win_rate,
        source_video_id=video_id,
        seed=seed_str,
        is_todays_session=bool(is_todays_session),
        announcement=announcement,
        ledger=ledger,
    )
    out_path = Path(out_mp4)
    if not out_path.exists() or out_path.stat().st_size < 1000:
        raise RuntimeError("v12 render produced no usable output")

    video_meta = {"title": video_title, "url": video_url}
    yt_meta = se.youtube_snippet(
        "es", "recap", video_meta,
        asset=asset, topic=topic, episode_number=episode_num,
        seed=seed_str, ledger=ledger,
    )
    tt_cap = se.tiktok_caption("es", "recap", video_meta, topic=topic, episode_number=episode_num)

    if update_ledger:
        starts = [(float(c[2]), float(c[3])) for c in class_clips] or [(0.0, 0.0)]
        new_ledger = v9.record_run_in_ledger(
            ledger,
            video_id=video_id,
            segments=[(a, b, topic) for a, b in starts],
            hook_id="v12_mrbeast_tension_hook",
            hook_visual=str(res.get("hook_broll") or "hf_ny_open_wallstreet.mp4"),
            broll_names=[
                str(res.get("risk_broll") or "hf_candlestick_momentum.mp4"),
                str(res.get("outro_broll") or "hf_watch_930_discipline.mp4"),
            ],
            format_used="v12_mrbeast_recap",
            episode_number=episode_num,
            title_format_id=yt_meta.get("title_format_id"),
            topic=topic,
        )
        speaking_name = str(res.get("speaking_hook") or "")
        if speaking_name:
            import speaking_hooks as sh
            new_ledger = sh.record_speaking_hook(
                new_ledger, sh.CHANNEL_VG_COACH_ES, speaking_name,
            )
        v9.save_ledger(new_ledger, ledger_path)

    wr_public = None
    if win_rate:
        wr_public = {k: v for k, v in win_rate.items() if k != "candidates"}
    res.update({
        "lang": "es",
        "engine_version": "v10_studio",
        "directors_cut": "v12_mrbeast_recap",
        "format_used": "v12_mrbeast_recap",
        "is_todays_session": bool(is_todays_session),
        "session_line": res.get("session_line"),
        "class_announcement": ({k: v for k, v in announcement.items() if k != "candidates"} if announcement else None),
        "episode_number": episode_num,
        "series_tag": v12.RECAP_BADGE_V12,
        "series_label": v12.RECAP_BADGE_V12,
        "recap_badge": v12.RECAP_BADGE_V12,
        "video_id": video_id,
        "video_title": video_title,
        "video_url": video_url,
        "topic": topic,
        "win_rate_reported": wr_public,
        "win_rate_source": transcript_kind,
        "win_rate_extraction_error": extraction_error,
        "script": res.get("full_script") or "",
        "youtube_snippet": yt_meta,
        "tiktok_caption": tt_cap,
    })
    return res


def parse_preferred_window(raw: str) -> tuple[float, float] | None:
    """Parse 'start_sec-end_sec' (e.g. '420.0-465.0') into (start_s, end_s)."""
    text = (raw or "").strip()
    if not text or "-" not in text:
        return None
    parts = text.split("-", 1)
    try:
        start_s = float(parts[0].strip())
        end_s = float(parts[1].strip())
    except ValueError:
        return None
    if start_s < 0.0 or end_s <= start_s:
        return None
    return (round(start_s, 1), round(end_s, 1))


class NoUnusedHighlightsError(RuntimeError):
    """Raised when allow_repeat=False and no unused highlight windows remain."""


def render_v10_daily(
    lang: str,
    sources: dict[str, Any],
    work: Path,
    out_mp4: Path,
    *,
    video_meta: dict[str, Any] | None = None,
    video_url: str = "",
    format_mode: str = "auto",
    ledger_path: Path | None = None,
    update_ledger: bool = True,
    is_todays_session: bool | None = None,
    preferred_window: str = "",
    allow_repeat: bool = True,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    lang_key = "en" if lang == "en" else "es"
    ledger_path = Path(ledger_path) if ledger_path else v9.DEFAULT_LEDGER_PATH
    ledger = v9.load_ledger(ledger_path)

    meta = dict(video_meta or {})
    vid = clip_sync.video_id_from_url(video_url)
    if not vid:
        # Prefer the latest full class/live stream (>= 2 min) over the channel's latest upload,
        # which may be a Short.
        found = v9.discover_latest_class_video()
        if found:
            vid = found["video_id"]
            meta = {"video_id": vid, "title": found.get("title") or "", "url": found.get("url") or ""}
    if not vid:
        vid = str(meta.get("video_id") or "")
    if not vid:
        raise RuntimeError("v10: no class video found")
    url = f"https://www.youtube.com/watch?v={vid}"

    cues = _load_class_cues(url, work)
    if not cues:
        if not allow_repeat:
            raise NoUnusedHighlightsError(f"v10: no transcript for {vid}")
        import whisper_transcript as wt

        cached_id, cached_cues = wt.latest_cached_class()
        if cached_cues and cached_id and cached_id != vid:
            se.log(
                f"captions+whisper failed for {vid}; falling back to older cached class {cached_id}"
            )
            vid = cached_id
            url = f"https://www.youtube.com/watch?v={vid}"
            cues = cached_cues
            meta = {"video_id": vid, "title": meta.get("title") or "", "url": url}
        else:
            raise RuntimeError(f"v10: no transcript for {vid}")
    windows = v9.score_highlight_windows(cues, video_id=vid, ledger=ledger)
    if not windows:
        if not allow_repeat:
            raise NoUnusedHighlightsError(
                f"v10: no unused high-score teaching highlights left in {vid}"
            )
        # Every strong window was used recently: relax the anti-repeat filter.
        windows = v9.score_highlight_windows(cues, video_id=vid, ledger=None)
    if not windows:
        raise RuntimeError(f"v10: no teaching highlights found in {vid}")
    parsed_pref = parse_preferred_window(preferred_window)
    if parsed_pref is not None:
        pref_start, pref_end = parsed_pref
        matched = next(
            (w for w in windows if abs(float(w.get("start_s", -9999)) - pref_start) <= 15.0),
            None,
        )
        base_win = matched or windows[0]
        win_a = {
            **base_win,
            "start_s": pref_start,
            "end_s": pref_end,
        }
        topic = str(win_a.get("topic") or "spx_pairing")
        win_b = next(
            (w for w in windows if abs(float(w.get("start_s", 0.0)) - pref_start) >= 60.0),
            windows[0],
        )
    else:
        win_a = windows[0]
        topic = str(win_a.get("topic") or "spx_pairing")
        win_b = next((w for w in windows[1:] if w.get("topic") == topic), None) or (
            windows[1] if len(windows) > 1 else win_a
        )
    asset = str(win_a.get("asset") or "SPX")
    panels = v9.TOPIC_DEFAULT_PANELS.get(topic) or ("paired_spx_nas", "nas100_3m")

    clips: list[tuple[Path, str, float, float]] = []
    for i, (w, panel) in enumerate(((win_a, panels[0]), (win_b, panels[1]))):
        dest = work / f"v10_class_{i}.mp4"
        clip_sync.download_section(
            url, float(w["start_s"]), float(w["end_s"]), dest,
            extra_args=se.ytdlp_common_args(work),
        )
        clips.append((dest, panel, float(w["start_s"]), float(w["end_s"])))

    if lang_key == "es":
        # Honest session freshness: "de hoy" only if the selected class is from today (AST).
        if is_todays_session is None:
            try:
                todays = bool(se.is_video_from_today_ast(vid, now=now, video_meta=meta))
            except Exception as e:
                se.log(f"session date check failed, using 'última sesión' wording: {e}")
                todays = False
        else:
            todays = bool(is_todays_session)
        # Daily Spanish Short (post-live trigger): v12 MrBeast-style retention cut (primary),
        # RECAP 9:30 NY + real attributed Coach Zuri win rate from this class transcript
        # (None -> no stat shown). Automatic fallbacks: v11 Director's Cut, then v10 Studio.
        try:
            transcript, transcript_kind = _load_class_transcript_for_win_rate(url, work, cues, vid)
        except Exception as e:
            se.log(f"win-rate transcript load failed, using caption cues (no stat unless stated): {e}")
            transcript, transcript_kind = list(cues or []), "caption_cues"

        for label, renderer in (
            ("v12 MrBeast-style retention", render_v12_daily_es_recap),
            ("v11 RECAP 9:30 NY", render_v11_daily_es_recap),
        ):
            try:
                res = renderer(
                    sources, work, Path(out_mp4),
                    video_id=vid,
                    video_title=str(meta.get("title") or ""),
                    video_url=url,
                    class_clips=clips,
                    transcript=transcript,
                    transcript_kind=transcript_kind,
                    topic=topic,
                    asset=asset,
                    ledger_path=ledger_path,
                    update_ledger=update_ledger,
                    **({"is_todays_session": todays} if renderer is render_v12_daily_es_recap else {}),
                )
                res.update({
                    "mode": "recap",
                    "highlight_windows": [
                        {k: w.get(k) for k in ("start_s", "end_s", "topic", "score")}
                        for w in (win_a, win_b)
                    ],
                })
                return res
            except Exception as e:
                se.log(f"{label} render unavailable, falling back to the next Spanish format: {e}")

    res = render_v9_short(
        lang_key, sources, work / "v10", Path(out_mp4),
        video_id=vid,
        video_title=str(meta.get("title") or ""),
        video_url=url,
        class_clips=clips,
        topic=topic,
        asset=asset,
        format_mode=format_mode or "auto",
        ledger_path=ledger_path,
        update_ledger=update_ledger,
    )
    res.update({
        "mode": "recap",
        "script": res.get("full_script") or "",
        "highlight_windows": [
            {k: w.get(k) for k in ("start_s", "end_s", "topic", "score")}
            for w in (win_a, win_b)
        ],
    })
    return res
