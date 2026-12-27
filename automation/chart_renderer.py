#!/usr/bin/env python3
"""Broadcast-grade native 1080x1920@30fps cinema animated candlestick chart renderer (v2).

Designed for dark-fintech 9:16 Shorts:
  - Dynamic cubic-eased vector camera zoom (1.00x -> 1.16x) + pan toward the hero candle
  - Translucent gold liquidity heat-band below the dashed key level (#D4AF37)
  - Expanding crimson/gold shockwave pulse rings on liquidity sweep wicks
  - Luminous emerald glow halo on confirmed bullish reclaim candle closes
  - Translucent crimson risk zone + emerald reward projection zone on risk/invalidation scenes
  - Soft radial candle glow, specular candle sheen, dark obsidian film texture & 9:16 vignette
  - Faint institutional live-session header pill ("SPX • NAS100 • 9:30 NY") — zero English leaks
  - Strictly clear of top badge (y >= 356) and lower safe-zone captions (y <= 1268)
"""
from __future__ import annotations

import math
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30

# Visual stage strictly clear of top badge (y < 240) and lower safe-zone captions (y = 1375..1530)
STAGE_LEFT = 52
STAGE_RIGHT = 948
STAGE_TOP = 356
STAGE_BOTTOM = 1268
STAGE_W = STAGE_RIGHT - STAGE_LEFT
STAGE_H = STAGE_BOTTOM - STAGE_TOP

# Institutional dark obsidian palette (luma >= 14 everywhere -> zero blackdetect false positives)
BG_OBSIDIAN = (11, 14, 21)         # #0B0E15
PANEL_BG = (15, 20, 30)            # #0F141E
PANEL_BORDER = (38, 50, 72)        # #263248
GRID_LINE = (24, 33, 49)           # #182131
BULL_BODY = (22, 199, 132)         # #16C784
BULL_WICK = (72, 232, 170)         # #48E8AA
BULL_EDGE = (130, 248, 202)
BEAR_BODY = (234, 57, 67)          # #EA3943
BEAR_WICK = (250, 118, 118)        # #FA7676
BEAR_EDGE = (255, 158, 158)
GOLD_LEVEL = (212, 175, 55)        # #D4AF37
GOLD_BRIGHT = (248, 216, 108)
TEXT_MUTED = (136, 154, 182)       # #889AB6
TEXT_LIGHT = (234, 241, 250)

CHART_SCENES: tuple[str, ...] = (
    "premarket_consolidation",
    "ny_open_sweep",
    "bullish_reclaim",
    "risk_invalidation",
)


@dataclass(frozen=True)
class Candle:
    o: float
    h: float
    l: float
    c: float


# 4 distinct narrative OHLC sequences (normalized price scale ~5905..5952, key level ~5920.0)
_SCENE_CANDLES: dict[str, tuple[Candle, ...]] = {
    "premarket_consolidation": (
        Candle(5926.0, 5930.5, 5923.5, 5928.5),
        Candle(5928.5, 5931.0, 5924.0, 5925.0),
        Candle(5925.0, 5927.5, 5921.2, 5923.0),
        Candle(5923.0, 5928.0, 5921.5, 5926.8),
        Candle(5926.8, 5932.0, 5925.0, 5930.2),
        Candle(5930.2, 5931.8, 5924.8, 5926.0),
        Candle(5926.0, 5928.2, 5921.0, 5922.4),
        Candle(5922.4, 5926.5, 5920.8, 5925.4),
        Candle(5925.4, 5929.5, 5924.0, 5928.0),
        Candle(5928.0, 5929.2, 5922.5, 5923.6),
        Candle(5923.6, 5925.8, 5920.6, 5922.2),
        Candle(5922.2, 5926.8, 5921.2, 5925.6),
        Candle(5925.6, 5927.4, 5921.8, 5923.0),
        Candle(5923.0, 5924.8, 5920.5, 5921.8),
        Candle(5921.8, 5925.2, 5920.9, 5924.2),
        Candle(5924.2, 5925.5, 5920.7, 5922.0),
    ),
    "ny_open_sweep": (
        Candle(5927.5, 5931.0, 5925.0, 5929.0),
        Candle(5929.0, 5930.2, 5923.8, 5925.2),
        Candle(5925.2, 5927.4, 5921.5, 5923.2),
        Candle(5923.2, 5926.8, 5921.4, 5925.8),
        Candle(5925.8, 5927.0, 5921.8, 5922.8),
        Candle(5922.8, 5925.4, 5920.9, 5924.2),
        Candle(5924.2, 5925.0, 5920.6, 5921.6),
        Candle(5921.6, 5923.8, 5920.5, 5922.4),
        Candle(5922.4, 5923.2, 5915.2, 5917.4),
        Candle(5917.4, 5919.6, 5910.4, 5916.2),  # Hero deep sweep wick to 5910.4
        Candle(5916.2, 5921.5, 5911.8, 5919.4),  # Snap-back rejection wick
        Candle(5919.4, 5923.4, 5917.8, 5921.8),
        Candle(5921.8, 5925.6, 5920.4, 5924.5),
        Candle(5924.5, 5926.8, 5921.6, 5923.4),
        Candle(5923.4, 5928.2, 5922.5, 5927.2),
        Candle(5927.2, 5930.8, 5925.8, 5929.6),
    ),
    "bullish_reclaim": (
        Candle(5926.2, 5928.8, 5922.5, 5923.8),
        Candle(5923.8, 5925.4, 5920.8, 5922.0),
        Candle(5922.0, 5923.2, 5916.8, 5918.2),
        Candle(5918.2, 5919.5, 5911.2, 5916.5),  # Sweep wick
        Candle(5916.5, 5920.8, 5913.6, 5919.2),  # Absorption
        Candle(5919.2, 5927.4, 5918.4, 5926.2),  # Hero bullish reclaim close above 5920
        Candle(5926.2, 5931.5, 5924.8, 5930.4),
        Candle(5930.4, 5932.2, 5927.6, 5928.8),
        Candle(5928.8, 5935.6, 5928.0, 5934.4),
        Candle(5934.4, 5938.8, 5932.5, 5937.6),
        Candle(5937.6, 5939.2, 5934.8, 5936.0),
        Candle(5936.0, 5941.8, 5935.2, 5940.6),
        Candle(5940.6, 5944.4, 5938.8, 5943.2),
        Candle(5943.2, 5945.0, 5940.2, 5941.8),
        Candle(5941.8, 5947.2, 5941.0, 5946.0),
        Candle(5946.0, 5949.5, 5944.2, 5948.4),
    ),
    "risk_invalidation": (
        Candle(5924.8, 5927.0, 5921.2, 5922.4),
        Candle(5922.4, 5923.5, 5916.0, 5917.6),
        Candle(5917.6, 5919.2, 5911.4, 5916.4),  # Hero sweep low = 5911.4 (Invalidation)
        Candle(5916.4, 5924.8, 5915.8, 5923.8),  # Reclaim close above 5920
        Candle(5923.8, 5926.2, 5921.0, 5922.4),  # Retest of key level
        Candle(5922.4, 5928.8, 5921.8, 5927.6),
        Candle(5927.6, 5931.4, 5925.8, 5930.2),
        Candle(5930.2, 5932.0, 5927.4, 5928.8),
        Candle(5928.8, 5935.2, 5928.2, 5934.0),
        Candle(5934.0, 5938.4, 5932.6, 5937.2),
        Candle(5937.2, 5941.0, 5935.0, 5939.8),
        Candle(5939.8, 5943.5, 5938.2, 5942.4),
        Candle(5942.4, 5945.8, 5940.5, 5944.6),
        Candle(5944.6, 5948.0, 5943.0, 5946.8),
        Candle(5946.8, 5949.8, 5945.2, 5948.5),
        Candle(5948.5, 5951.6, 5947.0, 5950.4),
    ),
}

# Hero candle index and focus price per scene for dynamic camera zoom & pan
_SCENE_HERO: dict[str, tuple[int, float]] = {
    "premarket_consolidation": (11, 5921.0),
    "ny_open_sweep": (9, 5913.5),
    "bullish_reclaim": (5, 5924.5),
    "risk_invalidation": (3, 5920.5),
}

# Institutional live-session header pill (strictly tickers & NY time -> zero English leaks)
LIVE_SESSION_PILL = "SPX • NAS100 • 9:30 NY"

_SCENE_LABELS: dict[str, dict[str, dict[str, str]]] = {
    "es": {
        "premarket_consolidation": {
            "level": "LIQUIDEZ PREMERCADO",
            "callout": "STOPS ACUMULADOS",
        },
        "ny_open_sweep": {
            "level": "NIVEL CLAVE 9:30",
            "callout": "BARRIDO DE STOPS",
        },
        "bullish_reclaim": {
            "level": "NIVEL CLAVE",
            "callout": "CIERRE CONFIRMADO",
        },
        "risk_invalidation": {
            "level": "NIVEL CLAVE",
            "invalidation": "INVALIDACIÓN",
            "callout": "RIESGO MÁX. 1%",
        },
    },
    "en": {
        "premarket_consolidation": {
            "level": "PREMARKET LOW",
            "callout": "RESTING LIQUIDITY",
        },
        "ny_open_sweep": {
            "level": "9:30 KEY LEVEL",
            "callout": "STOP SWEEP",
        },
        "bullish_reclaim": {
            "level": "KEY LEVEL",
            "callout": "CONFIRMED CLOSE",
        },
        "risk_invalidation": {
            "level": "KEY LEVEL",
            "invalidation": "INVALIDATION",
            "callout": "MAX 1% RISK",
        },
    },
}

_FONT_CACHE: dict[tuple[int, bool], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}
_VIGNETTE_CACHE: np.ndarray | None = None
_GRAIN_CACHE: np.ndarray | None = None


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    key = (size, bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        ]
    )
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont = ImageFont.load_default()
    for p in candidates:
        if Path(p).is_file():
            font = ImageFont.truetype(p, size)
            break
    _FONT_CACHE[key] = font
    return font


def _ease_out_cubic(t: float) -> float:
    u = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - u) ** 3


def _ease_in_out_cubic(t: float) -> float:
    u = max(0.0, min(1.0, t))
    return 4.0 * u * u * u if u < 0.5 else 1.0 - ((-2.0 * u + 2.0) ** 3) / 2.0


def _get_vignette_and_grain() -> tuple[np.ndarray, np.ndarray]:
    """Precompute subtle 9:16 cinema vignette multiplier and fine obsidian texture once."""
    global _VIGNETTE_CACHE, _GRAIN_CACHE
    if _VIGNETTE_CACHE is None or _GRAIN_CACHE is None:
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        nx = (xx - (W * 0.5)) / (W * 0.55)
        ny = (yy - (H * 0.45)) / (H * 0.58)
        dist2 = nx * nx + ny * ny
        # Keep edges rich obsidian (min factor 0.72 -> luma stays well above 14 everywhere)
        vig = np.clip(1.0 - 0.24 * np.power(dist2, 1.35), 0.74, 1.0)
        _VIGNETTE_CACHE = vig[:, :, None]
        rng = np.random.default_rng(930)
        _GRAIN_CACHE = rng.normal(0.0, 2.2, size=(H, W, 1)).astype(np.float32)
    return _VIGNETTE_CACHE, _GRAIN_CACHE


def _draw_dashed_line(
    draw: ImageDraw.ImageDraw,
    x0: int,
    y: int,
    x1: int,
    color: tuple[int, int, int, int],
    *,
    width: int = 3,
    dash: int = 16,
    gap: int = 10,
) -> None:
    x = x0
    while x < x1:
        x_end = min(x1, x + dash)
        draw.line([(x, y), (x_end, y)], fill=color, width=width)
        x += dash + gap


def _draw_radial_glow(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    rgb: tuple[int, int, int],
    max_alpha: int,
    steps: int = 8,
) -> None:
    for s in range(steps, 0, -1):
        frac = s / float(steps)
        a = max(1, int(max_alpha * ((1.0 - frac) ** 1.65)))
        dx = rx * frac
        dy = ry * frac
        draw.ellipse((cx - dx, cy - dy, cx + dx, cy + dy), fill=(rgb[0], rgb[1], rgb[2], a))


def _build_base_canvas(
    scene_key: str,
    lang: str,
    price_min: float,
    price_max: float,
) -> Image.Image:
    """Pre-render static obsidian cinema canvas with ambient glow, vignette, grain, and header pill."""
    img = Image.new("RGB", (W, H), BG_OBSIDIAN)
    draw = ImageDraw.Draw(img, "RGBA")

    # Ambient scene-coded directional glow behind chart stage
    glow_rgb = (
        (22, 199, 132)
        if scene_key in ("bullish_reclaim", "risk_invalidation")
        else ((234, 57, 67) if scene_key == "ny_open_sweep" else (212, 175, 55))
    )
    cx, cy = W // 2, (STAGE_TOP + STAGE_BOTTOM) // 2
    _draw_radial_glow(draw, cx, cy, 560, 620, glow_rgb, max_alpha=24, steps=16)

    # Subtle obsidian dark-fintech panel frame (strictly clear of top badge & lower captions)
    draw.rounded_rectangle(
        (STAGE_LEFT - 16, STAGE_TOP - 16, STAGE_RIGHT + 84, STAGE_BOTTOM + 20),
        radius=26,
        fill=(*PANEL_BG, 234),
        outline=(*PANEL_BORDER, 220),
        width=2,
    )
    # Subtle top glass rim sheen
    draw.line(
        [(STAGE_LEFT + 18, STAGE_TOP - 15), (STAGE_RIGHT + 50, STAGE_TOP - 15)],
        fill=(255, 255, 255, 36),
        width=2,
    )

    # Faint institutional live-session header pill ("SPX • NAS100 • 9:30 NY")
    f_pill = _load_font(23, bold=True)
    pb = draw.textbbox((0, 0), LIVE_SESSION_PILL, font=f_pill)
    pw, ph = pb[2] - pb[0], pb[3] - pb[1]
    px0, py0 = STAGE_LEFT + 8, STAGE_TOP + 6
    px1, py1 = px0 + pw + 48, py0 + ph + 18
    draw.rounded_rectangle(
        (px0, py0, px1, py1),
        radius=16,
        fill=(18, 25, 38, 210),
        outline=(212, 175, 55, 95),
        width=1,
    )
    # Live pulse dot inside pill
    dot_x = px0 + 18
    dot_y = (py0 + py1) // 2
    dot_rgb = (234, 57, 67) if scene_key == "ny_open_sweep" else (22, 199, 132)
    draw.ellipse((dot_x - 5, dot_y - 5, dot_x + 5, dot_y + 5), fill=(*dot_rgb, 240))
    draw.text((px0 + 34, py0 + 8 - pb[1]), LIVE_SESSION_PILL, font=f_pill, fill=(214, 226, 244, 218))

    # Apply subtle cinema vignette + fine obsidian texture to base canvas (fast, computed once per segment)
    vig, grain = _get_vignette_and_grain()
    arr = np.asarray(img, dtype=np.float32)
    arr = np.clip(arr * vig + grain, 14.0, 255.0).astype(np.uint8)
    return Image.fromarray(arr, mode="RGB")


def render_chart_frame(
    base_canvas: Image.Image,
    scene_key: str,
    lang: str,
    progress: float,
    *,
    seed: int = 0,
) -> Image.Image:
    """Render one broadcast-grade 1080x1920 chart frame at normalized progress in [0.0, 1.0]."""
    candles = _SCENE_CANDLES.get(scene_key, _SCENE_CANDLES["ny_open_sweep"])
    lang_key = "en" if str(lang).lower().startswith("en") else "es"
    labels = _SCENE_LABELS[lang_key][scene_key]

    p_min = min(c.l for c in candles) - 3.0
    p_max = max(c.h for c in candles) + 3.5
    n_candles = len(candles)
    key_level = 5920.0
    invalidation_level = 5911.4

    # Smooth cubic-eased camera motion: zoom 1.00x -> 1.16x + pan toward hero candle
    cam_t = _ease_in_out_cubic(progress)
    zoom = 1.0 + 0.16 * cam_t
    hero_idx, hero_price = _SCENE_HERO.get(scene_key, (8, 5920.0))

    inner_left = STAGE_LEFT + 14
    inner_right = STAGE_RIGHT - 8
    inner_top = STAGE_TOP + 62
    inner_bottom = STAGE_BOTTOM - 22
    inner_w = inner_right - inner_left
    inner_h = inner_bottom - inner_top

    base_step = inner_w / max(1, n_candles)
    hero_base_x = inner_left + (hero_idx + 0.5) * base_step
    hero_base_y = inner_bottom - ((hero_price - p_min) / max(1e-6, p_max - p_min)) * inner_h
    stage_cx = (inner_left + inner_right) * 0.5
    stage_cy = (inner_top + inner_bottom) * 0.5

    # Camera focus blends gently from stage center toward hero candle
    focus_x = stage_cx + (hero_base_x - stage_cx) * (0.48 * cam_t)
    focus_y = stage_cy + (hero_base_y - stage_cy) * (0.42 * cam_t)

    def x_of(idx: float) -> float:
        bx = inner_left + (idx + 0.5) * base_step
        return stage_cx + (bx - focus_x) * zoom

    def y_of(price: float) -> float:
        by = inner_bottom - ((price - p_min) / max(1e-6, p_max - p_min)) * inner_h
        return stage_cy + (by - focus_y) * zoom

    # Render dynamic chart elements onto a stage-clipped RGBA layer so zoom never spills out of safe bounds
    frame = base_canvas.copy()
    stage_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stage_layer, "RGBA")

    # 1. Moving subtle price gridlines synced to camera zoom
    for gi in range(6):
        gp = p_min + (p_max - p_min) * (gi / 5.0)
        gy = int(round(y_of(gp)))
        if inner_top <= gy <= inner_bottom:
            sd.line([(STAGE_LEFT, gy), (STAGE_RIGHT, gy)], fill=(*GRID_LINE, 185), width=1)

    # 2. Glowing gold liquidity heat-band right below the key liquidity level (#D4AF37)
    ky = int(round(y_of(key_level)))
    band_h = int(round(68 * zoom))
    for bi in range(14):
        frac = bi / 14.0
        y_row0 = ky + int(frac * band_h)
        y_row1 = ky + int((bi + 1) / 14.0 * band_h)
        alpha = int(42 * ((1.0 - frac) ** 1.65))
        if alpha > 0:
            sd.rectangle([STAGE_LEFT, y_row0, STAGE_RIGHT, y_row1], fill=(212, 175, 55, alpha))

    # 3. Risk & Reward translucent zones for risk_invalidation scene
    if scene_key == "risk_invalidation":
        zone_alpha = _ease_out_cubic(max(0.0, (progress - 0.16) / 0.35))
        if zone_alpha > 0.02:
            y_entry = int(round(y_of(5923.8)))
            y_inv = int(round(y_of(invalidation_level)))
            y_tgt = int(round(y_of(5948.5)))
            x_zone0 = max(STAGE_LEFT, int(round(x_of(2.6))))
            x_zone1 = STAGE_RIGHT
            # Crimson risk zone (entry -> invalidation)
            sd.rectangle(
                [x_zone0, min(y_entry, y_inv), x_zone1, max(y_entry, y_inv)],
                fill=(234, 57, 67, int(44 * zone_alpha)),
            )
            # Emerald reward projection zone (entry -> target)
            sd.rectangle(
                [x_zone0, min(y_tgt, y_entry), x_zone1, max(y_tgt, y_entry)],
                fill=(22, 199, 132, int(38 * zone_alpha)),
            )
            _draw_dashed_line(
                sd, STAGE_LEFT, y_inv, STAGE_RIGHT,
                (248, 113, 113, int(230 * zone_alpha)), width=3, dash=14, gap=9,
            )

    # 4. Dashed gold key liquidity level line
    _draw_dashed_line(sd, STAGE_LEFT, ky, STAGE_RIGHT, (*GOLD_LEVEL, 235), width=3, dash=18, gap=10)

    # 5. Progressive candle reveal with smooth easing + properly alpha-composited hero glow behind candles
    visible_f = 3.0 + (n_candles - 3.0) * min(1.0, progress * 1.08)
    body_w = max(14, int(round(base_step * 0.56 * zoom)))
    half_w = body_w // 2

    # Pass A: soft radial glows on a separate layer composited BEFORE candles (never clips adjacent candles)
    glow_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_layer, "RGBA")
    candle_geom: list[tuple[int, int, int, int, int, int, tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]] = []

    for idx, c in enumerate(candles):
        if idx > visible_f:
            break
        frac = min(1.0, max(0.0, visible_f - idx))
        ease = _ease_out_cubic(frac)

        c_o = c.o
        c_c = c.o + (c.c - c.o) * ease
        c_h = c.o + (c.h - c.o) * ease
        c_l = c.o + (c.l - c.o) * ease

        bull = c_c >= c_o
        body_col = BULL_BODY if bull else BEAR_BODY
        wick_col = BULL_WICK if bull else BEAR_WICK
        edge_col = BULL_EDGE if bull else BEAR_EDGE

        cx = int(round(x_of(idx)))
        yo = int(round(y_of(c_o)))
        yc = int(round(y_of(c_c)))
        yh = int(round(y_of(c_h)))
        yl = int(round(y_of(c_l)))
        candle_geom.append((idx, cx, yo, yc, yh, yl, body_col, wick_col, edge_col))

        is_hero = (
            (scene_key == "ny_open_sweep" and idx == 9)
            or (scene_key == "bullish_reclaim" and idx == 5)
            or (scene_key == "risk_invalidation" and idx in (2, 3))
        )
        if is_hero and ease > 0.35:
            glow_c = (234, 57, 67) if scene_key == "ny_open_sweep" else (22, 199, 132)
            _draw_radial_glow(gd, cx, (yo + yc) * 0.5, body_w * 2.2, max(65, abs(yl - yh) * 0.85), glow_c, 58, steps=7)
        elif idx == int(visible_f):
            _draw_radial_glow(gd, cx, (yo + yc) * 0.5, body_w * 1.5, 52, body_col, 32, steps=5)

    if scene_key == "bullish_reclaim" and visible_f >= 5.4:
        halo_t = _ease_out_cubic(min(1.0, (visible_f - 5.4) / 3.8))
        rx = int(round(x_of(5)))
        ry = int(round(y_of(candles[5].c)))
        _draw_radial_glow(gd, rx, ry, 92 * halo_t, 92 * halo_t, (22, 199, 132), int(78 * halo_t), steps=8)

    stage_layer = Image.alpha_composite(stage_layer, glow_layer)
    sd = ImageDraw.Draw(stage_layer, "RGBA")

    # Pass B: crisp candles on top of ambient glows
    wick_w = 4 if zoom >= 1.08 else 3
    for _idx, cx, yo, yc, yh, yl, body_col, wick_col, edge_col in candle_geom:
        sd.line([(cx, yh), (cx, yl)], fill=(*wick_col, 248), width=wick_w)
        top_b = min(yo, yc)
        bot_b = max(yo, yc)
        if bot_b - top_b < 5:
            bot_b = top_b + 5
        sd.rounded_rectangle(
            [cx - half_w, top_b, cx + half_w, bot_b],
            radius=4,
            fill=(*body_col, 250),
            outline=(*edge_col, 240),
            width=2,
        )
        if bot_b - top_b >= 14 and half_w >= 8:
            sd.line(
                [(cx - half_w + 4, top_b + 3), (cx - half_w + 4, bot_b - 4)],
                fill=(255, 255, 255, 68),
                width=2,
            )

    # 6. Expanding sweep shockwave rings (ny_open_sweep) / emerald confirm halo ring (bullish_reclaim)
    if scene_key == "ny_open_sweep" and visible_f >= 9.3:
        pulse_t = min(1.0, (visible_f - 9.3) / 4.5)
        sx = int(round(x_of(9)))
        sy = int(round(y_of(candles[9].l)))
        for ring_i, phase_off in enumerate((0.0, 0.22, 0.44)):
            rp = max(0.0, min(1.0, (pulse_t - phase_off) * 1.35))
            if rp > 0.0:
                rr = int(14 + 98 * _ease_out_cubic(rp))
                ra = int(225 * ((1.0 - rp) ** 1.3))
                ring_rgb = GOLD_BRIGHT if ring_i == 1 else (248, 86, 96)
                sd.ellipse((sx - rr, sy - rr, sx + rr, sy + rr), outline=(*ring_rgb, ra), width=4 if ring_i == 0 else 3)
        sd.ellipse((sx - 8, sy - 8, sx + 8, sy + 8), fill=(*GOLD_BRIGHT, 255))

    elif scene_key == "bullish_reclaim" and visible_f >= 5.4:
        halo_t = _ease_out_cubic(min(1.0, (visible_f - 5.4) / 3.8))
        rx = int(round(x_of(5)))
        ry = int(round(y_of(candles[5].c)))
        rr = int(18 + 56 * halo_t)
        ra = int(210 * (1.0 - 0.55 * halo_t))
        sd.ellipse((rx - rr, ry - rr, rx + rr, ry + rr), outline=(110, 248, 194, ra), width=4)

    # Mask stage_layer strictly inside the rounded chart panel so zoomed elements never bleed outside
    mask = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle(
        (STAGE_LEFT - 12, STAGE_TOP + 54, STAGE_RIGHT + 4, STAGE_BOTTOM + 14),
        radius=18,
        fill=255,
    )
    frame_rgba = frame.convert("RGBA")
    clipped_stage = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    clipped_stage.paste(stage_layer, (0, 0), mask)
    frame_rgba = Image.alpha_composite(frame_rgba, clipped_stage)
    draw = ImageDraw.Draw(frame_rgba, "RGBA")

    # 7. Crisp right-side price axis ticks synced to zoomed price coordinates
    f_axis = _load_font(22, bold=False)
    for gi in range(6):
        gp = p_min + (p_max - p_min) * (gi / 5.0)
        gy = int(round(y_of(gp)))
        if inner_top + 6 <= gy <= inner_bottom - 6:
            draw.text((STAGE_RIGHT + 10, gy - 12), f"{gp:.0f}", font=f_axis, fill=(*TEXT_MUTED, 215))

    # 8. Gold liquidity level tag pill on left edge
    if inner_top + 12 <= ky <= inner_bottom - 18:
        f_lvl = _load_font(22, bold=True)
        lvl_txt = labels["level"]
        lb = draw.textbbox((0, 0), lvl_txt, font=f_lvl)
        lw, lh = lb[2] - lb[0], lb[3] - lb[1]
        lx0 = STAGE_LEFT + 6
        ly0 = max(inner_top + 4, ky - lh - 18)
        draw.rounded_rectangle(
            (lx0, ly0, lx0 + lw + 22, ly0 + lh + 12),
            radius=10,
            fill=(24, 21, 12, 232),
            outline=(*GOLD_LEVEL, 235),
            width=2,
        )
        draw.text((lx0 + 11, ly0 + 5 - lb[1]), lvl_txt, font=f_lvl, fill=(*GOLD_BRIGHT, 255))

    # 9. Animated pop-in narrative callout pill (strictly inside stage, clear of captions & top badge)
    pop_start = 0.34 if scene_key != "premarket_consolidation" else 0.28
    if progress >= pop_start:
        pop_u = min(1.0, (progress - pop_start) / 0.20)
        pop_ease = _ease_out_cubic(pop_u)
        # Subtle overshoot feel via vertical slide-in (18px -> 0px) and alpha fade
        slide_y = int(round((1.0 - pop_ease) * 20))
        callout_txt = labels["callout"]
        f_call = _load_font(30, bold=True)
        cb = draw.textbbox((0, 0), callout_txt, font=f_call)
        cw, ch = cb[2] - cb[0], cb[3] - cb[1]

        if scene_key == "ny_open_sweep":
            accent = (248, 86, 96)
            bg_fill = (36, 14, 18, int(238 * pop_ease))
            txt_fill = (255, 224, 224, int(255 * pop_ease))
        elif scene_key in ("bullish_reclaim", "risk_invalidation"):
            accent = (22, 199, 132)
            bg_fill = (12, 32, 24, int(238 * pop_ease))
            txt_fill = (218, 255, 238, int(255 * pop_ease))
        else:
            accent = GOLD_BRIGHT
            bg_fill = (32, 26, 12, int(238 * pop_ease))
            txt_fill = (255, 240, 190, int(255 * pop_ease))

        pad_x, pad_y = 28, 16
        cx0 = max(STAGE_LEFT + 12, (STAGE_LEFT + STAGE_RIGHT - cw) // 2 - pad_x)
        cx1 = min(STAGE_RIGHT - 12, cx0 + cw + pad_x * 2)
        cy0 = STAGE_BOTTOM - ch - pad_y * 2 - 22 + slide_y
        cy1 = cy0 + ch + pad_y * 2

        draw.rounded_rectangle(
            (cx0, cy0, cx1, cy1),
            radius=18,
            fill=bg_fill,
            outline=(*accent, int(245 * pop_ease)),
            width=3,
        )
        draw.text(
            (cx0 + (cx1 - cx0 - cw) // 2, cy0 + pad_y - cb[1]),
            callout_txt,
            font=f_call,
            fill=txt_fill,
        )

    return frame_rgba.convert("RGB")


def scene_for_index(idx: int) -> str:
    return CHART_SCENES[idx % len(CHART_SCENES)]


def render_native_chart_segment(
    *,
    scene_key: str,
    duration: float,
    out_mp4: Path,
    lang: str = "es",
    seed: int = 0,
    fps: int = FPS,
) -> Path:
    """Render a broadcast-grade 1080x1920@30fps animated dark candlestick chart clip via Pillow -> FFmpeg pipe."""
    if scene_key not in _SCENE_CANDLES:
        scene_key = scene_for_index(seed)
    lang_key = "en" if str(lang).lower().startswith("en") else "es"
    total_frames = max(2, int(round(max(0.2, float(duration)) * fps)))

    candles = _SCENE_CANDLES[scene_key]
    p_min = min(c.l for c in candles) - 3.0
    p_max = max(c.h for c in candles) + 3.5
    base_canvas = _build_base_canvas(scene_key, lang_key, p_min, p_max)

    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}",
        "-r", str(fps),
        "-i", "pipe:0",
        "-an",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "17",
        "-pix_fmt", "yuv420p",
        "-r", str(fps),
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for f_idx in range(total_frames):
            progress = f_idx / max(1, total_frames - 1)
            frame = render_chart_frame(base_canvas, scene_key, lang_key, progress, seed=seed)
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        stderr = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg failed rendering native chart segment ({ret}): {stderr[-600:]}")
    except Exception:
        proc.kill()
        proc.wait()
        raise
    return out_mp4
