#!/usr/bin/env python3
"""Native 1080x1920@30fps animated dark-mode candlestick chart renderer.

Replaces pixelated upscaled desktop chart crops with razor-sharp institutional
dark-obsidian candlestick animations designed specifically for 9:16 mobile Shorts.
Zero heavy dependencies beyond Pillow + FFmpeg.
"""
from __future__ import annotations

import math
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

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
BG_OBSIDIAN = (11, 14, 20)         # #0B0E14
PANEL_BG = (15, 20, 29)            # #0F141D
PANEL_BORDER = (34, 44, 62)        # #222C3E
GRID_LINE = (24, 32, 46)           # #18202E
BULL_BODY = (22, 199, 132)         # #16C784
BULL_WICK = (68, 224, 165)         # #44E0A5
BULL_EDGE = (110, 240, 190)
BEAR_BODY = (234, 57, 67)          # #EA3943
BEAR_WICK = (248, 113, 113)        # #F87171
BEAR_EDGE = (255, 148, 148)
GOLD_LEVEL = (212, 175, 55)        # #D4AF37
GOLD_BRIGHT = (245, 210, 96)
TEXT_MUTED = (132, 148, 174)       # #8494AE
TEXT_LIGHT = (230, 238, 248)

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
        # 9:30 NY Open sharp liquidity sweep candle piercing below 5920.0
        Candle(5922.4, 5923.2, 5915.2, 5917.4),
        Candle(5917.4, 5919.6, 5910.4, 5916.2),  # Deep sweep wick to 5910.4!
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
        # Decisive bullish reclaim candle closing cleanly ABOVE 5920.0
        Candle(5919.2, 5927.4, 5918.4, 5926.2),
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
        Candle(5917.6, 5919.2, 5911.4, 5916.4),  # Sweep low = 5911.4 (Invalidation)
        Candle(5916.4, 5924.8, 5915.8, 5923.8),  # Reclaim close above 5920
        Candle(5923.8, 5926.2, 5921.0, 5922.4),  # Retest of key level
        Candle(5922.4, 5928.8, 5921.8, 5927.6),
        Candle(5927.6, 5931.4, 5925.8, 5930.2),
        Candle(5930.2, 5932.0, 5927.4, 5928.8),
        Candle(5928.8, 5934.8, 5928.2, 5933.6),
        Candle(5933.6, 5937.6, 5931.8, 5936.4),
        Candle(5936.4, 5938.2, 5933.6, 5935.0),
        Candle(5935.0, 5940.5, 5934.4, 5939.4),
        Candle(5939.4, 5943.2, 5937.8, 5942.0),
        Candle(5942.0, 5944.0, 5939.4, 5940.8),
        Candle(5940.8, 5946.2, 5940.0, 5945.2),
        Candle(5945.2, 5948.4, 5943.6, 5947.2),
    ),
}

_SCENE_LABELS: dict[str, dict[str, dict[str, str]]] = {
    "es": {
        "premarket_consolidation": {
            "ticker": "SPX • 1M • APERTURA 9:30 NY",
            "level": "LIQUIDEZ PREMERCADO",
            "callout": "STOPS ACUMULADOS",
        },
        "ny_open_sweep": {
            "ticker": "SPX • 1M • APERTURA 9:30 NY",
            "level": "NIVEL CLAVE 9:30",
            "callout": "BARRIDO DE STOPS",
        },
        "bullish_reclaim": {
            "ticker": "SPX • 1M • CONFIRMACIÓN",
            "level": "NIVEL CLAVE",
            "callout": "CIERRE CONFIRMADO",
        },
        "risk_invalidation": {
            "ticker": "SPX • 1M • GESTIÓN DE RIESGO",
            "level": "NIVEL CLAVE",
            "invalidation": "INVALIDACIÓN • RIESGO MÁX. 1%",
            "callout": "ESTRUCTURA PROTEGIDA",
        },
    },
    "en": {
        "premarket_consolidation": {
            "ticker": "SPX • 1M • 9:30 NY OPEN",
            "level": "PREMARKET LOW",
            "callout": "RESTING LIQUIDITY",
        },
        "ny_open_sweep": {
            "ticker": "SPX • 1M • 9:30 NY OPEN",
            "level": "9:30 KEY LEVEL",
            "callout": "STOP SWEEP",
        },
        "bullish_reclaim": {
            "ticker": "SPX • 1M • CONFIRMATION",
            "level": "KEY LEVEL",
            "callout": "CONFIRMED CLOSE",
        },
        "risk_invalidation": {
            "ticker": "SPX • 1M • RISK MANAGEMENT",
            "level": "KEY LEVEL",
            "invalidation": "INVALIDATION • MAX 1% RISK",
            "callout": "PROTECTED STRUCTURE",
        },
    },
}

_FONT_CACHE: dict[tuple[int, bool], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}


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


def _build_base_canvas(
    scene_key: str,
    lang: str,
    price_min: float,
    price_max: float,
) -> Image.Image:
    """Pre-render static obsidian background with subtle radial glow, dark gridlines, and price ticks."""
    img = Image.new("RGB", (W, H), BG_OBSIDIAN)
    draw = ImageDraw.Draw(img, "RGBA")

    # Subtle ambient radial glow behind chart stage (keeps entire canvas rich obsidian, never #000000)
    glow_rgb = (22, 199, 132) if scene_key in ("bullish_reclaim", "risk_invalidation") else (
        (234, 57, 67) if scene_key == "ny_open_sweep" else (212, 175, 55)
    )
    cx, cy = W // 2, (STAGE_TOP + STAGE_BOTTOM) // 2
    for step in range(18, 0, -1):
        frac = step / 18.0
        rx = int(560 * frac)
        ry = int(620 * frac)
        alpha = int(14 * (1.0 - frac) ** 1.4) + 2
        draw.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=(*glow_rgb, alpha))

    # Sleek institutional dark chart panel
    draw.rounded_rectangle(
        (STAGE_LEFT - 16, STAGE_TOP - 16, STAGE_RIGHT + 84, STAGE_BOTTOM + 20),
        radius=24,
        fill=(*PANEL_BG, 232),
        outline=(*PANEL_BORDER, 210),
        width=2,
    )

    # Faint horizontal gridlines + crisp muted price scale ticks on right edge
    tick_font = _load_font(22, bold=False)
    price_steps = 6
    for i in range(price_steps + 1):
        frac = i / price_steps
        y = int(STAGE_TOP + 64 + frac * (STAGE_H - 110))
        draw.line((STAGE_LEFT, y, STAGE_RIGHT, y), fill=(*GRID_LINE, 220), width=1)
        val = price_max - frac * (price_max - price_min)
        label = f"{val:,.0f}"
        draw.text((STAGE_RIGHT + 12, y - 12), label, font=tick_font, fill=(*TEXT_MUTED, 210))

    # Faint vertical session gridlines
    for j in range(1, 6):
        x = int(STAGE_LEFT + (j / 6.0) * STAGE_W)
        draw.line((x, STAGE_TOP + 54, x, STAGE_BOTTOM - 28), fill=(*GRID_LINE, 165), width=1)

    # Minimal clean top-left ticker header inside the chart stage (strictly in target language)
    labels = _SCENE_LABELS.get(lang, _SCENE_LABELS["es"]).get(scene_key, _SCENE_LABELS["es"]["ny_open_sweep"])
    ticker_font = _load_font(24, bold=True)
    # Live emerald status dot
    draw.ellipse((STAGE_LEFT + 6, STAGE_TOP + 12, STAGE_LEFT + 20, STAGE_TOP + 26), fill=(*BULL_BODY, 255))
    draw.text((STAGE_LEFT + 32, STAGE_TOP + 6), labels["ticker"], font=ticker_font, fill=(*TEXT_LIGHT, 225))

    return img


def _draw_dashed_line(
    draw: ImageDraw.ImageDraw,
    x0: int,
    x1: int,
    y: int,
    color: tuple[int, int, int, int],
    *,
    dash: int = 16,
    gap: int = 10,
    width: int = 3,
) -> None:
    x = x0
    while x < x1:
        xe = min(x1, x + dash)
        draw.line((x, y, xe, y), fill=color, width=width)
        x += dash + gap


def _draw_pill_label(
    draw: ImageDraw.ImageDraw,
    text: str,
    x: int,
    y: int,
    *,
    bg_rgba: tuple[int, int, int, int],
    border_rgba: tuple[int, int, int, int],
    text_rgb: tuple[int, int, int],
    font_size: int = 23,
    align_right: bool = False,
) -> None:
    font = _load_font(font_size, bold=True)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad_x, pad_y = 16, 9
    pw = tw + pad_x * 2
    ph = th + pad_y * 2
    rx0 = x - pw if align_right else x
    ry0 = y - ph // 2
    draw.rounded_rectangle(
        (rx0, ry0, rx0 + pw, ry0 + ph),
        radius=12,
        fill=bg_rgba,
        outline=border_rgba,
        width=2,
    )
    draw.text((rx0 + pad_x, ry0 + pad_y - 2), text, font=font, fill=(*text_rgb, 255))


def render_chart_frame(
    base_canvas: Image.Image,
    scene_key: str,
    lang: str,
    progress: float,
    *,
    seed: int = 0,
) -> Image.Image:
    """Render one razor-sharp 1080x1920 animated chart frame at normalized progress in [0.0, 1.0]."""
    candles = _SCENE_CANDLES[scene_key]
    labels = _SCENE_LABELS.get(lang, _SCENE_LABELS["es"]).get(scene_key, _SCENE_LABELS["es"]["ny_open_sweep"])

    # Price bounds for this scene
    lows = [c.l for c in candles]
    highs = [c.h for c in candles]
    p_min = min(lows) - 3.0
    p_max = max(highs) + 3.5
    key_level = 5920.0
    invalidation_level = 5911.4

    # Subtle smooth camera drift + gentle vertical micro-zoom (zero blur, pure vector coordinates)
    drift_dir = -1.0 if (seed % 2 == 0) else 1.0
    cam_dx = drift_dir * (progress - 0.5) * 18.0
    cam_zoom = 1.0 + 0.032 * progress

    plot_top = STAGE_TOP + 64
    plot_bottom = STAGE_BOTTOM - 46
    plot_h = plot_bottom - plot_top
    plot_cy = (plot_top + plot_bottom) * 0.5
    plot_cx = (STAGE_LEFT + STAGE_RIGHT) * 0.5

    def price_to_y(p: float) -> int:
        norm = (p_max - p) / max(1e-6, p_max - p_min)
        raw_y = plot_top + norm * plot_h
        zoomed_y = plot_cy + (raw_y - plot_cy) * cam_zoom
        return int(round(max(plot_top - 8, min(plot_bottom + 8, zoomed_y))))

    frame = base_canvas.copy()
    draw = ImageDraw.Draw(frame, "RGBA")

    level_y = price_to_y(key_level)
    inval_y = price_to_y(invalidation_level)

    # Scene-specific translucent background zones (drawn behind candles)
    if scene_key == "premarket_consolidation":
        # Subtle gold liquidity pool band below premarket low
        draw.rectangle(
            (STAGE_LEFT + 2, level_y, STAGE_RIGHT - 2, min(plot_bottom, level_y + 115)),
            fill=(212, 175, 55, 26),
        )
    elif scene_key == "ny_open_sweep":
        # Crimson liquidity sweep trap zone below key level
        draw.rectangle(
            (STAGE_LEFT + 2, level_y, STAGE_RIGHT - 2, min(plot_bottom, inval_y + 24)),
            fill=(234, 57, 67, 28),
        )
    elif scene_key == "bullish_reclaim":
        # Subtle emerald expansion band above key level
        draw.rectangle(
            (STAGE_LEFT + 2, max(plot_top, level_y - 260), STAGE_RIGHT - 2, level_y),
            fill=(22, 199, 132, 22),
        )
    elif scene_key == "risk_invalidation":
        # Translucent emerald reward structure above key level + crimson invalidation risk zone below sweep low
        draw.rectangle(
            (STAGE_LEFT + 2, max(plot_top, level_y - 310), STAGE_RIGHT - 2, level_y),
            fill=(22, 199, 132, 22),
        )
        draw.rectangle(
            (STAGE_LEFT + 2, level_y, STAGE_RIGHT - 2, min(plot_bottom, inval_y + 12)),
            fill=(234, 57, 67, 42),
        )
        _draw_dashed_line(
            draw, STAGE_LEFT + 4, STAGE_RIGHT - 4, inval_y,
            (*BEAR_WICK, 235), dash=12, gap=8, width=3,
        )

    # Crisp gold dashed key/liquidity level line
    _draw_dashed_line(
        draw, STAGE_LEFT + 4, STAGE_RIGHT - 4, level_y,
        (*GOLD_LEVEL, 245), dash=16, gap=9, width=3,
    )

    # Progressive left-to-right candle animation
    n_candles = len(candles)
    context_count = 6
    anim_candles = n_candles - context_count
    # Reveal remaining candles smoothly across progress in [0..0.92], hold/pulse final 8%
    reveal_pos = context_count + min(1.0, progress / 0.92) * anim_candles

    slot_w = (STAGE_W - 44) / n_candles
    body_w = max(20, int(slot_w * 0.56))
    pulse = 0.5 + 0.5 * math.sin(progress * math.pi * 6.0)

    sweep_candle_xy: tuple[int, int] | None = None
    reclaim_candle_xy: tuple[int, int] | None = None

    for idx, c in enumerate(candles):
        if idx > reveal_pos:
            break
        raw_x = STAGE_LEFT + 22 + (idx + 0.5) * slot_w
        cx = int(round(plot_cx + (raw_x - plot_cx) * cam_zoom + cam_dx))
        if cx < STAGE_LEFT + 12 or cx > STAGE_RIGHT - 12:
            continue

        # Smooth candle formation for the currently forming candle
        if idx + 1 <= reveal_pos:
            growth = 1.0
        else:
            growth = _ease_out_cubic(reveal_pos - idx)

        cur_c = c.o + (c.c - c.o) * growth
        cur_h = c.o + (c.h - c.o) * min(1.0, growth * 1.15)
        cur_l = c.o + (c.l - c.o) * min(1.0, growth * 1.15)

        is_bull = cur_c >= c.o
        body_col = BULL_BODY if is_bull else BEAR_BODY
        wick_col = BULL_WICK if is_bull else BEAR_WICK
        edge_col = BULL_EDGE if is_bull else BEAR_EDGE

        y_o = price_to_y(c.o)
        y_c = price_to_y(cur_c)
        y_h = price_to_y(cur_h)
        y_l = price_to_y(cur_l)

        # Track hero candles for scene highlights
        if scene_key == "ny_open_sweep" and idx == 9 and growth > 0.55:
            sweep_candle_xy = (cx, y_l)
        if scene_key == "bullish_reclaim" and idx == 5 and growth > 0.55:
            reclaim_candle_xy = (cx, y_c)

        # Draw crisp 4px wick
        draw.line((cx, y_h, cx, y_l), fill=(*wick_col, 255), width=4)

        # Draw bold candlestick body (min 5px height so dojis stay crisp)
        top_b = min(y_o, y_c)
        bot_b = max(y_o, y_c)
        if bot_b - top_b < 5:
            bot_b = top_b + 5
        x0 = cx - body_w // 2
        x1 = cx + body_w // 2
        draw.rounded_rectangle(
            (x0, top_b, x1, bot_b),
            radius=4,
            fill=(*body_col, 255),
            outline=(*edge_col, 165),
            width=1,
        )

        # Live active price hairline on the newest forming candle
        if idx == min(n_candles - 1, int(reveal_pos)):
            draw.line((cx + body_w // 2 + 4, y_c, STAGE_RIGHT - 4, y_c), fill=(*wick_col, 140), width=2)
            # Small live price pill on right axis
            draw.rounded_rectangle(
                (STAGE_RIGHT + 4, y_c - 15, STAGE_RIGHT + 78, y_c + 15),
                radius=6,
                fill=(*body_col, 240),
            )
            p_font = _load_font(19, bold=True)
            draw.text((STAGE_RIGHT + 11, y_c - 11), f"{cur_c:,.0f}", font=p_font, fill=(10, 14, 20, 255))

    # Pulsing highlight ring on hero sweep wick or reclaim close
    if sweep_candle_xy is not None:
        sx, sy = sweep_candle_xy
        rad = int(34 + 12 * pulse)
        draw.ellipse(
            (sx - rad, sy - rad, sx + rad, sy + rad),
            fill=(234, 57, 67, int(44 + 28 * pulse)),
            outline=(248, 113, 113, int(190 + 60 * pulse)),
            width=3,
        )
        _draw_pill_label(
            draw, labels["callout"], min(STAGE_RIGHT - 16, sx + 38), min(plot_bottom - 18, sy - 6),
            bg_rgba=(44, 14, 18, 235), border_rgba=(*BEAR_WICK, 235), text_rgb=(255, 210, 212),
            font_size=22, align_right=(sx > STAGE_RIGHT - 280),
        )

    if reclaim_candle_xy is not None:
        rx, ry = reclaim_candle_xy
        rad = int(34 + 10 * pulse)
        draw.ellipse(
            (rx - rad, ry - rad, rx + rad, ry + rad),
            fill=(22, 199, 132, int(42 + 28 * pulse)),
            outline=(68, 224, 165, int(190 + 60 * pulse)),
            width=3,
        )
        _draw_pill_label(
            draw, labels["callout"], min(STAGE_RIGHT - 16, rx + 36), max(plot_top + 28, ry - 40),
            bg_rgba=(12, 42, 30, 235), border_rgba=(*BULL_WICK, 235), text_rgb=(205, 255, 232),
            font_size=22, align_right=(rx > STAGE_RIGHT - 290),
        )

    # Gold liquidity / key level pill label (always legible, clear of hero highlights)
    _draw_pill_label(
        draw,
        labels["level"],
        STAGE_LEFT + 16,
        level_y - 26 if scene_key != "premarket_consolidation" else level_y + 30,
        bg_rgba=(34, 28, 12, 235),
        border_rgba=(*GOLD_LEVEL, 245),
        text_rgb=GOLD_BRIGHT,
        font_size=23,
    )

    # Risk / invalidation zone pill for Scene 4
    if scene_key == "risk_invalidation":
        _draw_pill_label(
            draw,
            labels["invalidation"],
            STAGE_RIGHT - 16,
            min(plot_bottom - 24, inval_y + 26),
            bg_rgba=(52, 14, 18, 240),
            border_rgba=(*BEAR_WICK, 245),
            text_rgb=(255, 214, 216),
            font_size=23,
            align_right=True,
        )

    return frame


def scene_for_index(idx: int) -> str:
    """Return deterministic narrative chart scene key for chart beat index."""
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
    """Render a native 1080x1920@30fps animated dark-mode candlestick chart clip via Pillow -> FFmpeg pipe."""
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
