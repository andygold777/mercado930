#!/usr/bin/env python3
"""v11 Director's Cut — Pro-Grade Spanish Trading Short Engine.

Built on top of v9_renderer / v9_highlights / shorts_engine without breaking any
existing v9/v10 APIs or tests. Upgrades:
  1. Complete, authoritative Spanish ending (+0.45s tail pad, zero cutoffs).
  2. Exact Coach Zuri live-class combo (Or3PKqruydQ @ 38:35-41:48):
       SPX solo flips between US30 & NAS100 -> pair 2 matching signals
       (ATM+ATM or VG+VG) -> wait for candle close & ATM pullback -> 1% max risk.
  3. Scroll-Stopper Frame 1 (t=0.00s): high-contrast crimson ERROR #1 badge,
     kinetic headline, SPX SOLO slash -> COMBO DE 3 PASOS lock-in.
  4. Wow-Factor Live Chart Motion: animated dual-index alignment badge
     (SPX + NAS100 ALINEADOS | ATM+ATM · VG+VG), golden pointers,
     animated pullback contrast + pulsing entry zone, and a 2.8s+ animated
     1% Risk Calculator UI card showing Cuenta $1,000 -> Riesgo 1% $10 -> Lote ✓.
  5. Tasteful Pro-Grade Sound Design: synthesized ascending confirmation chime
     + whoosh + pop + warm sub-bass hit, 2-pass -14.0 LUFS / -1.5 dBFS.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import shorts_engine as se
import speaking_hooks as sh
import v9_highlights as v9
import v9_renderer as vr
import win_rate_extractor as wre

VW, VH, FPS = se.VW, se.VH, se.FPS
SAFE_X_LEFT = vr.SAFE_X_LEFT
SAFE_X_RIGHT = vr.SAFE_X_RIGHT
SAFE_W = vr.SAFE_W
SAFE_CX = vr.SAFE_CX
GRID_X_LEFT = vr.GRID_X_LEFT
GRID_X_RIGHT = vr.GRID_X_RIGHT

XFADE_V11_S = 0.22
BREATH_GAP_V11_S = 0.28
RULE_FLASH_CARD_V11_S = 1.80  # minus 0.22s xfade => 1.58s full hold
OUTRO_TAIL_PAD_V11_S = 0.45   # clean tail after final word so nothing ever cuts off

VOICE_RATES_V11_ES: dict[str, str] = {
    "hook": "+0%",
    "part_a": "-2%",
    "part_b": "-2%",
    "risk": "-3%",
    "outro": "-3%",
}

# Grounded verbatim in Coach Zuri's Or3PKqruydQ live class (38:35-41:48)
V11_COMBO_SCRIPT_ES: dict[str, Any] = {
    "hook_badge": "ERROR #1 · 9:30 NY",
    "hook_lines": [[{"t": "¿POR QUÉ FALLAS"}], [{"t": "EN SPX?", "hl": True}]],
    "contrast": ("SPX SOLO", "COMBO DE 3 PASOS"),
    "hook_voice": "Por esto fallas en S P X a las nueve y treinta: operarlo solo.",
    "step_a": "PASO 1 Y 2 · LA COMBO",
    "part_a": (
        "Coach Zuri lo explicó en vivo: S P X alterna entre U S treinta y Nas cien. "
        "La combo es emparejar dos señales iguales: A T M o V G."
    ),
    "flash_a": ("LA COMBO REAL", "DOS ÍNDICES · MISMA SEÑAL"),
    "step_b": "PASO 3 · RETROCESO ATM",
    "part_b": (
        "En Nas cien A T M, el rango es amplio. "
        "Espera el cierre y el retroceso; nunca persigas la vela."
    ),
    "flash_b": ("RANGO ATM AMPLIO", "ESPERA EL RETROCESO"),
    "step_risk": "REGLA 1%",
    "risk_beat": "Y cuida tu cuenta: máximo uno por ciento con lote exacto.",
    "outro_step": "EN EL PERFIL",
    "outro_cta": "GUARDA ESTA COMBO",
    "outro_sub": [
        "1. SPX + NAS100 · 2. Retroceso · 3. 1%",
        "Calculadora gratis 1% en el perfil",
    ],
    "outro_voice": (
        "Opera con confirmación, no a ciegas. "
        "Calculadora gratis en el perfil. Solo educativo."
    ),
    "disclaimer": vr.DISCLAIMER_ES,
}


# ---- Fase 1: congruent "RECAP 9:30 NY" framing + real attributed Coach Zuri win rate ----
RECAP_BADGE_V11 = "RECAP 9:30 NY"
OUTRO_TAIL_PAD_RECAP_V11_S = 0.40  # >= 0.40s clean pad after the final word

# Tighter recap copy of the approved v11 combo (same teaching, fewer words) so the
# attributed win-rate sentence fits inside ~26-32s. Every trading fact is unchanged.
V11_RECAP_SCRIPT_ES: dict[str, Any] = {
    **V11_COMBO_SCRIPT_ES,
    "series_label": RECAP_BADGE_V11,
    "recap_badge": RECAP_BADGE_V11,
    "win_rate": None,
}


def build_v11_recap_script(
    win_rate: dict[str, Any] | None = None,
    *,
    recap: bool = True,
) -> dict[str, Any]:
    """Return the v11 script.

    * ``recap=False`` and no win rate -> the original approved v11 script (unchanged).
    * recap -> same combo with the ``RECAP 9:30 NY`` top badge.
    * win_rate (output of ``win_rate_extractor.extract_win_rate``) -> additionally shows the
      attributed scoreboard pill and speaks the attributed sentence in the risk beat.
      A win rate is only ever taken from the extractor output; nothing is invented here.
    """
    if not recap and not win_rate:
        return dict(V11_COMBO_SCRIPT_ES)
    script = dict(V11_RECAP_SCRIPT_ES)
    if win_rate:
        spoken = str(win_rate.get("spoken_attribution") or "").strip()
        pill = str(win_rate.get("scoreboard_pill") or "").strip()
        if not spoken or not pill or not win_rate.get("value_pct"):
            raise ValueError("win_rate must come from win_rate_extractor (missing attribution)")
        ok, problems = wre.validate_attribution_copy(spoken)
        if not ok:
            raise ValueError(f"win-rate attribution failed compliance: {problems}")
        if str(win_rate["value_pct"]) not in str(win_rate.get("raw_quote", "")):
            raise ValueError("win-rate value is not present verbatim in the source quote")
        script["win_rate"] = dict(win_rate)
        script["win_rate_pill"] = pill
        # Replace "Coach Zuri lo explicó en vivo:" with the attributed result so the
        # Short stays within ~26-32s while keeping every combo teaching point.
        script["part_a"] = (
            f"{spoken} S P X alterna entre U S treinta y Nas cien; "
            "empareja señales iguales, A T M o V G."
        )
        script["part_b"] = "En Nas cien A T M, espera el cierre y el retroceso; nunca persigas la vela."
    return script


def v11_full_script(script: dict[str, Any]) -> str:
    return " ".join([
        script["hook_voice"],
        script["part_a"],
        script["part_b"],
        script["risk_beat"],
        script["outro_voice"],
    ])


def plan_v11_timeline(
    beat_durs: dict[str, float],
    *,
    xfade_d: float = XFADE_V11_S,
    breath_gap: float = BREATH_GAP_V11_S,
    tail_pad: float = OUTRO_TAIL_PAD_V11_S,
    lead_in: float = 0.08,
) -> dict[str, Any]:
    """Plan 5-scene timeline (Hook -> Chart A -> Chart B -> Risk+Calc -> Outro)
    with clean breathing silence between beats and a 0.45s outro tail pad."""
    return vr.plan_v10_timeline(
        beat_durs,
        xfade_d=xfade_d,
        breath_gap=breath_gap,
        tail_pad=tail_pad,
        lead_in=lead_in,
    )


def make_confirm_chime_wav(dest: Path, sr: int = 48000) -> Path:
    """Synthesize a clean, subtle, studio-grade two-note ascending confirmation chime
    (A5 -> E6, soft attack, silky exponential decay, gentle stereo width)."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dur = 0.48
    n = int(round(dur * sr))
    t = np.arange(n, dtype=np.float64) / sr

    # Note 1: A5 (880 Hz) at t=0.00s
    n1_env = np.minimum(t / 0.008, 1.0) * np.exp(-t / 0.14)
    n1 = (0.72 * np.sin(2 * np.pi * 880.0 * t) + 0.18 * np.sin(2 * np.pi * 1760.0 * t)) * n1_env

    # Note 2: E6 (1318.5 Hz) at t=0.085s
    t2 = np.maximum(0.0, t - 0.085)
    mask2 = (t >= 0.085).astype(np.float64)
    n2_env = mask2 * np.minimum(t2 / 0.008, 1.0) * np.exp(-t2 / 0.19)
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


def _pipe_rgba_frames_over_video(
    bg_mp4: Path,
    out_mp4: Path,
    duration: float,
    frame_fn,
    *,
    bg_filter: str,
) -> Path:
    """Pipe 30fps RGBA PIL frames generated by frame_fn(fi, t) onto bg_mp4 via ffmpeg."""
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
            raise RuntimeError(f"ffmpeg v11 overlay pipe failed (rc={rc}) for {out_mp4.name}")
    return out_mp4


def _broll_bg_filter(duration: float, grade_broll: bool = True) -> str:
    grade = f",{vr.LUXURY_BROLL_GRADE}" if grade_broll else ""
    return (
        f"scale={VW}:{VH}:force_original_aspect_ratio=increase,"
        f"crop={VW}:{VH},setsar=1,fps={FPS}{grade},"
        f"trim=0:{duration:.3f},setpts=PTS-STARTPTS"
    )


def _chart_bg_filter(duration: float) -> str:
    return (
        f"scale={VW}:1030:force_original_aspect_ratio=decrease,"
        f"pad={VW}:{VH}:(ow-iw)/2:260:color=0x070B12,setsar=1,fps={FPS},"
        f"trim=0:{duration:.3f},setpts=PTS-STARTPTS"
    )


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
    """Draw a clean vector pointer arrow with dark outline for maximum legibility."""
    draw.line([(x0, y0), (x1, y1)], fill=(6, 10, 16, min(220, color[3])), width=width + 5)
    draw.line([(x0, y0), (x1, y1)], fill=color, width=width)
    ang = math.atan2(y1 - y0, x1 - x0)
    a1 = ang + math.radians(150)
    a2 = ang - math.radians(150)
    p1 = (int(x1 + head_len * math.cos(a1)), int(y1 + head_len * math.sin(a1)))
    p2 = (int(x1 + head_len * math.cos(a2)), int(y1 + head_len * math.sin(a2)))
    draw.polygon([(x1, y1), p1, p2], fill=color, outline=(6, 10, 16, min(220, color[3])))



def _draw_check_icon(
    draw: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    r: int = 16,
    bg: tuple[int, int, int, int] = (34, 197, 94, 255),
    fg: tuple[int, int, int, int] = (255, 255, 255, 255),
) -> None:
    """Draw a crisp vector circular emerald checkmark (never relies on font glyphs)."""
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=bg)
    w = max(3, r // 4)
    p1 = (cx - int(r * 0.45), cy + int(r * 0.02))
    p2 = (cx - int(r * 0.12), cy + int(r * 0.38))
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
    """Draw a crisp vector circular crimson X icon (never relies on font glyphs)."""
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=bg)
    w = max(3, r // 4)
    d = int(r * 0.38)
    draw.line([(cx - d, cy - d), (cx + d, cy + d)], fill=fg, width=w)
    draw.line([(cx - d, cy + d), (cx + d, cy - d)], fill=fg, width=w)


def _draw_rule_flash_overlay(
    frame: Image.Image,
    title: str,
    subtitle: str,
    alpha_scale: float,
    accent: tuple[int, int, int],
) -> None:
    """Draw a crisp luxury dark rule flash card with smooth fade-in."""
    if alpha_scale <= 0.01:
        return
    ov = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    bg_a = int(232 * alpha_scale)
    d.rectangle([0, 230, VW, 1340], fill=(7, 11, 18, bg_a))

    cx = SAFE_CX
    card_x0, card_x1 = 96, 874
    card_y0, card_y1 = 560, 945
    d.rounded_rectangle(
        [card_x0, card_y0, card_x1, card_y1],
        radius=30,
        fill=(13, 19, 30, int(248 * alpha_scale)),
        outline=(*accent, int(245 * alpha_scale)),
        width=5,
    )
    bar_w = 130
    d.rounded_rectangle(
        [cx - bar_w // 2, card_y0 + 38, cx + bar_w // 2, card_y0 + 48],
        radius=5,
        fill=(*accent, int(255 * alpha_scale)),
    )
    tf = vr._fit_font(d, title, 720, 62, 34)
    tb = d.textbbox((0, 0), title, font=tf)
    tw = tb[2] - tb[0]
    d.text((cx - tw // 2, card_y0 + 92), title, font=tf, fill=(255, 255, 255, int(255 * alpha_scale)))

    sf = vr._fit_font(d, subtitle, 720, 42, 24)
    sb = d.textbbox((0, 0), subtitle, font=sf)
    sw = sb[2] - sb[0]
    d.text((cx - sw // 2, card_y0 + 195), subtitle, font=sf, fill=(*accent, int(255 * alpha_scale)))

    frame.alpha_composite(ov)


def _draw_win_rate_pill(d: ImageDraw.ImageDraw, text: str, y_top: int) -> None:
    """High-contrast attributed scoreboard pill, e.g. 'CLASE COACH ZURI: 92,7%'."""
    f = vr._fit_font(d, text, 620, 30, 20)
    bb = d.textbbox((0, 0), text, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    pw, ph = tw + 48, th + 18
    x0 = SAFE_CX - pw // 2
    d.rounded_rectangle([x0, y_top, x0 + pw, y_top + ph], radius=ph // 2,
                        fill=(236, 253, 245, 245), outline=(16, 185, 129, 255), width=3)
    d.text((SAFE_CX - tw // 2, y_top + 9 - bb[1]), text, font=f, fill=(6, 78, 59, 255))


def _render_v11_scroll_stopper_hook(
    broll_mp4: Path,
    script: dict[str, Any],
    series_label: str,
    duration: float,
    out_mp4: Path,
    grade_broll: bool = True,
) -> Path:
    """Scene 1 (0:00-3.2s): True Scroll-Stopper Intro & Instant Hook Placement."""
    gold = (245, 198, 72)
    crimson = (239, 68, 68)
    emerald = (34, 197, 94)
    bad_label, good_label = script["contrast"]
    disclaimer = script["disclaimer"]

    base = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    bd = ImageDraw.Draw(base)
    for y in range(VH):
        if y < 350:
            a = int(195 - 40 * (y / 350))
        elif y < 1460:
            a = 160
        else:
            a = int(160 + 60 * ((y - 1460) / (VH - 1460)))
        bd.line([(0, y), (VW, y)], fill=(6, 10, 16, a))

    sf = vr._fit_font(bd, series_label, 420, 26, 20)
    sb = bd.textbbox((0, 0), series_label, font=sf)
    sw, sh = sb[2] - sb[0], sb[3] - sb[1]
    pw, ph = sw + 44, sh + 22
    bd.rounded_rectangle(
        [SAFE_CX - pw // 2, 112, SAFE_CX + pw // 2, 112 + ph],
        radius=20, fill=(10, 14, 22, 232), outline=(*gold, 220), width=3,
    )
    bd.text((SAFE_CX - sw // 2, 112 + 9), series_label, font=sf, fill=(*gold, 255))
    vr._draw_disclaimer(bd, disclaimer)
    wr_pill = script.get("win_rate_pill")

    l1_txt = "¿POR QUÉ FALLAS"
    l2_txt = "EN SPX?"
    f1 = vr._fit_font(bd, l1_txt, 790, 82, 48)
    f2 = vr._fit_font(bd, l2_txt, 790, 112, 62)
    l1_settled = vr._render_scaled_text_layer(l1_txt, f1, (255, 255, 255, 255), 1.0, 1.0, glow_color=None)
    l2_settled = vr._render_scaled_text_layer(l2_txt, f2, (*gold, 255), 1.0, 1.0, glow_color=gold)

    badge_txt = script["hook_badge"]
    bf = vr._fit_font(bd, badge_txt, 580, 32, 22)
    bb = bd.textbbox((0, 0), badge_txt, font=bf)
    bw, bh = bb[2] - bb[0], bb[3] - bb[1]

    bad_f = vr._fit_font(bd, bad_label, 600, 48, 28)
    good_f = vr._fit_font(bd, good_label, 600, 50, 28)

    def make_frame(fi: int, t: float) -> Image.Image:
        fr = base.copy()
        d = ImageDraw.Draw(fr)

        pulse = 0.5 + 0.5 * math.sin(t * 9.0)
        b_pad_x, b_pad_y = 32, 14
        bx0 = SAFE_CX - (bw // 2 + b_pad_x)
        bx1 = SAFE_CX + (bw // 2 + b_pad_x)
        by0 = 420
        by1 = by0 + bh + 2 * b_pad_y
        d.rounded_rectangle(
            [bx0, by0, bx1, by1],
            radius=24,
            fill=(153, 27, 27, 240),
            outline=(248, 113, 113, int(195 + 60 * pulse)),
            width=4,
        )
        d.text((SAFE_CX - bw // 2, by0 + b_pad_y - 2), badge_txt, font=bf, fill=(255, 255, 255, 255))
        if wr_pill:
            _draw_win_rate_pill(d, wr_pill, by1 + 12)

        p1 = vr._clamp01((t + 0.14) / 0.22)
        if p1 >= 1.0:
            sp1 = l1_settled
        else:
            sc1 = 0.88 + 0.12 * vr._ease_out_back(p1, 1.35)
            sp1 = vr._render_scaled_text_layer(l1_txt, f1, (255, 255, 255, 255), sc1, 1.0, glow_color=None)
        fr.alpha_composite(sp1, (SAFE_CX - sp1.width // 2, 565 - sp1.height // 2))

        p2 = vr._clamp01((t + 0.08) / 0.22)
        if p2 >= 1.0:
            sp2 = l2_settled
        else:
            sc2 = 0.88 + 0.12 * vr._ease_out_back(p2, 1.40)
            sp2 = vr._render_scaled_text_layer(l2_txt, f2, (*gold, 255), sc2, 1.0, glow_color=gold)
        fr.alpha_composite(sp2, (SAFE_CX - sp2.width // 2, 695 - sp2.height // 2))

        if t >= 0.46:
            cp = vr._clamp01((t - 0.46) / 0.26)
            cy_off = int((1.0 - vr._ease_out_cubic(cp)) * 45)
            ca = int(245 * cp)
            cx0, cx1 = 95, 875
            cy0 = 835 + cy_off
            cy1 = 1140 + cy_off
            d.rounded_rectangle(
                [cx0, cy0, cx1, cy1],
                radius=28,
                fill=(12, 17, 26, ca),
                outline=(245, 198, 72, int(190 * cp)),
                width=4,
            )

            r1_y0, r1_y1 = cy0 + 26, cy0 + 132
            slash_p = vr._clamp01((t - 0.82) / 0.40)
            r1_fill = (80, 18, 22, int(235 * cp)) if slash_p > 0.05 else (26, 32, 46, int(230 * cp))
            d.rounded_rectangle(
                [cx0 + 28, r1_y0, cx1 - 28, r1_y1],
                radius=18, fill=r1_fill, outline=(*crimson, int(230 * cp)), width=3,
            )
            bad_str = bad_label
            bbb = d.textbbox((0, 0), bad_str, font=bad_f)
            btw, bth = bbb[2] - bbb[0], bbb[3] - bbb[1]
            tx = SAFE_CX - btw // 2 - 22
            ty = (r1_y0 + r1_y1) // 2 - bth // 2 - 4
            txt_a = int((255 - 85 * slash_p) * cp)
            d.text((tx, ty), bad_str, font=bad_f, fill=(254, 202, 202, txt_a))
            _draw_x_icon(d, tx + btw + 36, (r1_y0 + r1_y1) // 2, r=20, bg=(220, 38, 38, int(255 * cp)), fg=(255, 255, 255, int(255 * cp)))

            if slash_p > 0.0:
                sx0 = tx - 24
                sx1 = int(sx0 + (btw + 48) * vr._ease_out_cubic(slash_p))
                sy = (r1_y0 + r1_y1) // 2
                d.line([(sx0, sy + 6), (sx1, sy - 6)], fill=(*crimson, 255), width=11)

            r2_y0, r2_y1 = cy0 + 158, cy0 + 272
            em_p = vr._clamp01((t - 1.28) / 0.45)
            em_pulse = 0.5 + 0.5 * math.sin((t - 1.28) * 7.0) if t > 1.28 else 0.0
            r2_fill = (
                int(16 + 10 * em_p),
                int(32 + 54 * em_p),
                int(36 + 24 * em_p),
                int(242 * cp),
            )
            r2_outline = (
                int(70 + 34 * em_p),
                int(140 + 85 * em_p),
                int(100 + 25 * em_p),
                int((180 + 75 * max(em_p, em_pulse)) * cp),
            )
            d.rounded_rectangle(
                [cx0 + 28, r2_y0, cx1 - 28, r2_y1],
                radius=18, fill=r2_fill, outline=r2_outline, width=4 if em_p > 0.2 else 3,
            )
            good_str = good_label
            gbb = d.textbbox((0, 0), good_str, font=good_f)
            gtw, gth = gbb[2] - gbb[0], gbb[3] - gbb[1]
            gx = SAFE_CX - gtw // 2 - 22
            d.text(
                (gx, (r2_y0 + r2_y1) // 2 - gth // 2 - 4),
                good_str, font=good_f,
                fill=(220, 255, 232, int(255 * cp)) if em_p > 0.2 else (235, 240, 248, int(225 * cp)),
            )
            _draw_check_icon(d, gx + gtw + 36, (r2_y0 + r2_y1) // 2, r=20, bg=(34, 197, 94, int(255 * cp)), fg=(255, 255, 255, int(255 * cp)))

        return fr

    return _pipe_rgba_frames_over_video(
        broll_mp4, out_mp4, duration, make_frame,
        bg_filter=_broll_bg_filter(duration, grade_broll=grade_broll),
    )


def _render_v11_combo_chart_scene(
    zoom_chart_mp4: Path,
    series_label: str,
    script: dict[str, Any],
    duration: float,
    out_mp4: Path,
) -> Path:
    """Scene 2 (Paso 1 & 2 — La Combo Exacta de Coach Zuri)."""
    emerald = (34, 197, 94)
    gold = (245, 198, 72)
    step_label = script["step_a"]
    flash_title, flash_sub = script["flash_a"]
    disclaimer = script["disclaimer"]

    base = vr._draw_chart_hud_overlay(series_label, step_label, disclaimer, accent=emerald)
    f_pill = vr._font(32)
    f_tag = vr._font(24)
    flash_start = max(1.8, duration - RULE_FLASH_CARD_V11_S)

    def make_frame(fi: int, t: float) -> Image.Image:
        fr = base.copy()
        d = ImageDraw.Draw(fr)

        p_spx = vr._clamp01((t - 0.75) / 0.35)
        p_nas = vr._clamp01((t - 1.55) / 0.35)
        p_lock = vr._clamp01((t - 2.30) / 0.40)
        pulse = 0.5 + 0.5 * math.sin(t * 6.5)

        bx0, bx1, by0, by1 = 68, 902, 224, 344
        border_col = (*emerald, int(195 + 60 * pulse)) if p_lock > 0.2 else (*gold, 210)
        d.rounded_rectangle([bx0, by0, bx1, by1], radius=22, fill=(10, 15, 24, 242), outline=border_col, width=4)

        spx_on = p_spx > 0.15
        spx_bg = (16, 78, 46, 240) if spx_on else (24, 30, 44, 230)
        spx_ol = (*emerald, 255) if spx_on else (120, 130, 150, 180)
        d.rounded_rectangle([bx0 + 16, by0 + 14, bx0 + 236, by0 + 70], radius=14, fill=spx_bg, outline=spx_ol, width=3)
        spx_txt = "SPX"
        tb = d.textbbox((0, 0), spx_txt, font=f_pill)
        stx = bx0 + 112 - (tb[2] - tb[0]) // 2
        d.text((stx, by0 + 23), spx_txt, font=f_pill, fill=(235, 255, 240, 255) if spx_on else (190, 200, 215, 220))
        if spx_on:
            _draw_check_icon(d, stx + (tb[2] - tb[0]) + 26, by0 + 42, r=15)

        d.text((bx0 + 250, by0 + 20), "+", font=f_pill, fill=(*gold, 255))

        nas_on = p_nas > 0.15
        nas_bg = (16, 78, 46, 240) if nas_on else (24, 30, 44, 230)
        nas_ol = (*emerald, 255) if nas_on else (120, 130, 150, 180)
        d.rounded_rectangle([bx0 + 284, by0 + 14, bx0 + 576, by0 + 70], radius=14, fill=nas_bg, outline=nas_ol, width=3)
        nas_txt = "NAS100 / US30"
        f_nas = vr._fit_font(d, nas_txt, 232, 26, 19)
        nb = d.textbbox((0, 0), nas_txt, font=f_nas)
        ntx = bx0 + 416 - (nb[2] - nb[0]) // 2
        d.text((ntx, by0 + 26), nas_txt, font=f_nas, fill=(235, 255, 240, 255) if nas_on else (190, 200, 215, 220))
        if nas_on:
            _draw_check_icon(d, ntx + (nb[2] - nb[0]) + 24, by0 + 42, r=14)

        lock_on = p_lock > 0.2
        l_bg = (22, 128, 68, 248) if lock_on else (28, 34, 48, 220)
        d.rounded_rectangle([bx0 + 592, by0 + 14, bx1 - 16, by0 + 70], radius=14, fill=l_bg, outline=(*emerald, 255) if lock_on else (100, 110, 130, 160), width=3)
        l_txt = "ALINEADOS" if lock_on else "CONFIRMA"
        f_l = vr._fit_font(d, l_txt, 210, 26, 20)
        lb = d.textbbox((0, 0), l_txt, font=f_l)
        d.text(((bx0 + 592 + bx1 - 16) // 2 - (lb[2] - lb[0]) // 2, by0 + 26), l_txt, font=f_l, fill=(255, 255, 255, 255))

        combo_txt = "COMBO EXACTA:   ATM + ATM   |   VG + VG   (MISMA DIRECCIÓN)"
        f_c = vr._fit_font(d, combo_txt, 790, 24, 18)
        cb = d.textbbox((0, 0), combo_txt, font=f_c)
        c_col = (*gold, 255) if lock_on else (210, 218, 230, 230)
        d.text((SAFE_CX - (cb[2] - cb[0]) // 2, by0 + 82), combo_txt, font=f_c, fill=c_col)

        if t < flash_start + 0.15:
            bob = int(6 * math.sin(t * 5.0))
            d.rounded_rectangle([84, 392, 272, 438], radius=12, fill=(10, 16, 26, 228), outline=(*emerald, 235), width=2)
            d.text((104, 401), "1. SPX 3m", font=f_tag, fill=(*emerald, 255))
            _draw_arrow_pointer(d, 278, 415, 365 + bob, 455, (*gold, 240), width=6, head_len=20)

            d.rounded_rectangle([84, 910, 312, 956], radius=12, fill=(10, 16, 26, 228), outline=(*emerald, 235), width=2)
            d.text((104, 919), "2. NAS100 3m", font=f_tag, fill=(*emerald, 255))
            _draw_arrow_pointer(d, 318, 933, 410 + bob, 975, (*gold, 240), width=6, head_len=20)

            if p_lock > 0.1:
                d.line([(165, 444), (165, 904)], fill=(*emerald, int(190 * p_lock)), width=5)

        if t >= flash_start:
            fp = vr._clamp01((t - flash_start) / 0.22)
            _draw_rule_flash_overlay(fr, flash_title, flash_sub, fp, emerald)

        return fr

    return _pipe_rgba_frames_over_video(
        zoom_chart_mp4, out_mp4, duration, make_frame,
        bg_filter=_chart_bg_filter(duration),
    )


def _render_v11_pullback_chart_scene(
    zoom_chart_mp4: Path,
    series_label: str,
    script: dict[str, Any],
    duration: float,
    out_mp4: Path,
) -> Path:
    """Scene 3 (Paso 3 — El Payoff / Retroceso ATM en NAS100)."""
    gold = (245, 198, 72)
    crimson = (239, 68, 68)
    emerald = (34, 197, 94)
    step_label = script["step_b"]
    flash_title, flash_sub = script["flash_b"]
    disclaimer = script["disclaimer"]

    base = vr._draw_chart_hud_overlay(series_label, step_label, disclaimer, accent=gold)
    f_zone = vr._font(24)
    flash_start = max(1.8, duration - RULE_FLASH_CARD_V11_S)

    def make_frame(fi: int, t: float) -> Image.Image:
        fr = base.copy()
        d = ImageDraw.Draw(fr)

        slash_p = vr._clamp01((t - 0.75) / 0.42)
        em_p = vr._clamp01((t - 1.25) / 0.45)
        pulse = 0.5 + 0.5 * math.sin(t * 6.5)

        bx0, bx1, by0, by1 = 68, 902, 226, 336
        d.rounded_rectangle([bx0, by0, bx1, by1], radius=22, fill=(10, 15, 24, 242), outline=(*gold, 215), width=4)

        lx0, lx1 = bx0 + 18, SAFE_CX - 10
        d.rounded_rectangle(
            [lx0, by0 + 16, lx1, by1 - 16], radius=16,
            fill=(85, 20, 24, 238) if slash_p > 0.1 else (28, 34, 48, 225),
            outline=(*crimson, 240), width=3,
        )
        l_txt = "PERSEGUIR VELA"
        fl = vr._fit_font(d, l_txt, (lx1 - lx0) - 62, 26, 18)
        lb = d.textbbox((0, 0), l_txt, font=fl)
        ltx = (lx0 + lx1) // 2 - (lb[2] - lb[0]) // 2 - 16
        lty = (by0 + by1) // 2 - (lb[3] - lb[1]) // 2 - 2
        d.text((ltx, lty), l_txt, font=fl, fill=(254, 202, 202, int(255 - 80 * slash_p)))
        _draw_x_icon(d, ltx + (lb[2] - lb[0]) + 24, (by0 + by1) // 2, r=14)
        if slash_p > 0.0:
            sx1 = int(ltx - 10 + (lb[2] - lb[0] + 20) * vr._ease_out_cubic(slash_p))
            d.line([(ltx - 10, (by0 + by1) // 2 + 4), (sx1, (by0 + by1) // 2 - 4)], fill=(*crimson, 255), width=8)

        rx0, rx1 = SAFE_CX + 10, bx1 - 18
        d.rounded_rectangle(
            [rx0, by0 + 16, rx1, by1 - 16], radius=16,
            fill=(18, 92, 52, 245) if em_p > 0.15 else (28, 34, 48, 225),
            outline=(*emerald, int(195 + 60 * pulse)) if em_p > 0.15 else (110, 120, 140, 180),
            width=4 if em_p > 0.15 else 3,
        )
        r_txt = "ESPERAR RETROCESO"
        fr_font = vr._fit_font(d, r_txt, (rx1 - rx0) - 62, 25, 18)
        rb = d.textbbox((0, 0), r_txt, font=fr_font)
        rtx = (rx0 + rx1) // 2 - (rb[2] - rb[0]) // 2 - 16
        d.text(
            (rtx, (by0 + by1) // 2 - (rb[3] - rb[1]) // 2 - 2),
            r_txt, font=fr_font,
            fill=(235, 255, 240, 255) if em_p > 0.15 else (200, 210, 225, 220),
        )
        _draw_check_icon(d, rtx + (rb[2] - rb[0]) + 24, (by0 + by1) // 2, r=14)

        if t < flash_start + 0.15 and t >= 0.40:
            zp = vr._clamp01((t - 0.40) / 0.35)
            zone_ov = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
            zd = ImageDraw.Draw(zone_ov)
            band_y0, band_y1 = 685, 795
            band_a = int((34 + 26 * pulse) * zp)
            zd.rectangle([90, band_y0, 880, band_y1], fill=(34, 197, 94, band_a))
            zd.line([(90, band_y0), (880, band_y0)], fill=(34, 197, 94, int(215 * zp)), width=4)
            zd.line([(90, band_y1), (880, band_y1)], fill=(34, 197, 94, int(215 * zp)), width=4)
            fr.alpha_composite(zone_ov)

            bob = int(5 * math.sin(t * 5.5))
            d.rounded_rectangle([104, 596, 470, 648], radius=14, fill=(10, 16, 26, int(238 * zp)), outline=(*emerald, int(245 * zp)), width=3)
            d.text((124, 608), "ZONA DE RETROCESO", font=f_zone, fill=(*emerald, int(255 * zp)))
            _draw_check_icon(d, 442, 622, r=14, bg=(34, 197, 94, int(255 * zp)), fg=(255, 255, 255, int(255 * zp)))
            _draw_arrow_pointer(d, 380, 648, 445, 695 + bob, (*gold, int(245 * zp)), width=6, head_len=20)

        if t >= flash_start:
            fp = vr._clamp01((t - flash_start) / 0.22)
            _draw_rule_flash_overlay(fr, flash_title, flash_sub, fp, gold)

        return fr

    return _pipe_rgba_frames_over_video(
        zoom_chart_mp4, out_mp4, duration, make_frame,
        bg_filter=_chart_bg_filter(duration),
    )


def _render_v11_risk_calculator_scene(
    broll_mp4: Path,
    series_label: str,
    script: dict[str, Any],
    duration: float,
    out_mp4: Path,
    grade_broll: bool = True,
) -> Path:
    """Scene 4 (Regla 1% + Wow-Factor Animated 1% Risk Calculator UI Card)."""
    gold = (245, 198, 72)
    emerald = (34, 197, 94)
    amber = (245, 158, 11)
    base = vr._draw_broll_hud_overlay(series_label, script["step_risk"], script["disclaimer"], accent=amber)

    f_hero = vr._font(58)
    f_hdr = vr._font(26)
    f_lbl = vr._font(30)
    f_val = vr._font(44)
    f_foot = vr._font(24)

    def make_frame(fi: int, t: float) -> Image.Image:
        fr = base.copy()
        d = ImageDraw.Draw(fr)

        p0 = vr._clamp01(t / 0.28)
        hy = int(315 + (1.0 - vr._ease_out_cubic(p0)) * 28)
        d.rounded_rectangle(
            [92, hy, 878, hy + 128], radius=24,
            fill=(14, 19, 30, int(242 * p0)), outline=(*amber, int(245 * p0)), width=4,
        )
        htxt = "1% RIESGO MÁXIMO"
        hb = d.textbbox((0, 0), htxt, font=f_hero)
        d.text((SAFE_CX - (hb[2] - hb[0]) // 2, hy + 28), htxt, font=f_hero, fill=(*gold, int(255 * p0)))

        if t >= 0.40:
            cp = vr._clamp01((t - 0.40) / 0.34)
            cy_off = int((1.0 - vr._ease_out_cubic(cp)) * 60)
            cx0, cx1 = 88, 882
            cy0 = 492 + cy_off
            cy1 = 1150 + cy_off
            ca = int(246 * cp)

            d.rounded_rectangle(
                [cx0, cy0, cx1, cy1], radius=30,
                fill=(10, 15, 25, ca), outline=(*gold, int(215 * cp)), width=4,
            )

            d.rounded_rectangle(
                [cx0 + 24, cy0 + 24, cx1 - 24, cy0 + 92], radius=16,
                fill=(18, 26, 40, ca), outline=(245, 198, 72, int(140 * cp)), width=2,
            )
            for di, dc in enumerate([(239, 68, 68), (245, 198, 72), (34, 197, 94)]):
                d.ellipse([cx0 + 48 + di * 26, cy0 + 49, cx0 + 64 + di * 26, cy0 + 65], fill=(*dc, ca))
            hdr_txt = "CALCULADORA 1%  ·  MERCADO930"
            hdb = d.textbbox((0, 0), hdr_txt, font=f_hdr)
            d.text((SAFE_CX - (hdb[2] - hdb[0]) // 2 + 24, cy0 + 42), hdr_txt, font=f_hdr, fill=(235, 240, 250, ca))

            r1_p = vr._clamp01((t - 0.70) / 0.55)
            r1_y0, r1_y1 = cy0 + 124, cy0 + 258
            d.rounded_rectangle(
                [cx0 + 28, r1_y0, cx1 - 28, r1_y1], radius=20,
                fill=(18, 25, 38, int(238 * cp)), outline=(90, 110, 145, int(180 * cp)), width=3,
            )
            d.text((cx0 + 58, r1_y0 + 46), "CUENTA", font=f_lbl, fill=(180, 192, 212, ca))
            bal_val = int(round(1000 * vr._ease_out_cubic(r1_p)))
            bal_str = "$" + format(bal_val, ",")
            bb = d.textbbox((0, 0), bal_str, font=f_val)
            d.text((cx1 - 58 - (bb[2] - bb[0]), r1_y0 + 38), bal_str, font=f_val, fill=(255, 255, 255, ca))

            r2_p = vr._clamp01((t - 1.30) / 0.50)
            r2_y0, r2_y1 = cy0 + 282, cy0 + 416
            r2_on = r2_p > 0.05
            d.rounded_rectangle(
                [cx0 + 28, r2_y0, cx1 - 28, r2_y1], radius=20,
                fill=(42, 32, 16, int(242 * cp)) if r2_on else (18, 25, 38, int(215 * cp)),
                outline=(*amber, int(235 * cp)) if r2_on else (80, 95, 125, int(140 * cp)),
                width=3,
            )
            d.text((cx0 + 58, r2_y0 + 46), "RIESGO MÁX (1%)", font=f_lbl, fill=(253, 230, 138, ca) if r2_on else (150, 160, 180, ca))
            risk_val = 10.0 * vr._ease_out_cubic(r2_p)
            risk_str = ("$" + format(risk_val, ".2f")) if r2_on else "$0.00"
            rb = d.textbbox((0, 0), risk_str, font=f_val)
            d.text((cx1 - 58 - (rb[2] - rb[0]), r2_y0 + 38), risk_str, font=f_val, fill=(*gold, ca) if r2_on else (130, 140, 160, ca))

            r3_p = vr._clamp01((t - 1.90) / 0.45)
            r3_y0, r3_y1 = cy0 + 440, cy0 + 580
            r3_on = r3_p > 0.08
            pulse = 0.5 + 0.5 * math.sin((t - 1.90) * 7.0) if t > 1.90 else 0.0
            d.rounded_rectangle(
                [cx0 + 28, r3_y0, cx1 - 28, r3_y1], radius=20,
                fill=(14, 78, 46, int(248 * cp)) if r3_on else (18, 25, 38, int(215 * cp)),
                outline=(*emerald, int((195 + 60 * pulse) * cp)) if r3_on else (80, 95, 125, int(140 * cp)),
                width=4 if r3_on else 3,
            )
            d.text((cx0 + 58, r3_y0 + 48), "LOTE EXACTO", font=f_lbl, fill=(220, 255, 232, ca) if r3_on else (150, 160, 180, ca))
            lot_done = r3_p >= 0.75
            lot_str = "0.10 LOTES" if lot_done else ((f"0.{int(10 * r3_p):02d} LOTES") if r3_on else "—")
            lb = d.textbbox((0, 0), lot_str, font=f_val)
            right_pad = 96 if lot_done else 58
            d.text((cx1 - right_pad - (lb[2] - lb[0]), r3_y0 + 40), lot_str, font=f_val, fill=(255, 255, 255, ca) if r3_on else (130, 140, 160, ca))
            if lot_done:
                _draw_check_icon(d, cx1 - 62, (r3_y0 + r3_y1) // 2, r=20, bg=(34, 197, 94, ca), fg=(255, 255, 255, ca))

            ftxt = "STOP DEFINIDO  ·  CERO IMPROVISACIÓN"
            fb = d.textbbox((0, 0), ftxt, font=f_foot)
            d.text((SAFE_CX - (fb[2] - fb[0]) // 2, cy1 - 52), ftxt, font=f_foot, fill=(185, 200, 220, int(225 * cp)))

        return fr

    return _pipe_rgba_frames_over_video(
        broll_mp4, out_mp4, duration, make_frame,
        bg_filter=_broll_bg_filter(duration, grade_broll=grade_broll),
    )


def _render_v11_outro_scene(
    broll_mp4: Path,
    series_label: str,
    script: dict[str, Any],
    duration: float,
    out_mp4: Path,
    grade_broll: bool = True,
) -> Path:
    """Scene 5: Authoritative Complete Outro over desk/monitors B-roll."""
    gold = (245, 198, 72)
    base = vr._draw_broll_hud_overlay(series_label, script["outro_step"], script["disclaimer"], accent=gold)

    cta = script["outro_cta"]
    sub1, sub2 = script["outro_sub"][0], script["outro_sub"][1]

    def make_frame(fi: int, t: float) -> Image.Image:
        fr = base.copy()
        d = ImageDraw.Draw(fr)
        p = vr._clamp01(t / 0.30)
        pulse = 0.5 + 0.5 * math.sin(t * 5.5)
        y_off = int((1.0 - vr._ease_out_cubic(p)) * 32)
        a = int(248 * p)

        cx0, cx1 = 82, 888
        cy0 = 510 + y_off
        cy1 = 1040 + y_off
        d.rounded_rectangle(
            [cx0, cy0, cx1, cy1], radius=32,
            fill=(10, 15, 24, a), outline=(*gold, int(235 * p)), width=4,
        )

        f1 = vr._fit_font(d, cta, 740, 62, 36)
        b1 = d.textbbox((0, 0), cta, font=f1)
        d.text((SAFE_CX - (b1[2] - b1[0]) // 2, cy0 + 58), cta, font=f1, fill=(255, 255, 255, a))

        d.rounded_rectangle(
            [cx0 + 36, cy0 + 178, cx1 - 36, cy0 + 266], radius=18,
            fill=(18, 26, 40, a), outline=(245, 198, 72, int(175 * p)), width=2,
        )
        fs1 = vr._fit_font(d, sub1, 700, 32, 22)
        bs1 = d.textbbox((0, 0), sub1, font=fs1)
        d.text((SAFE_CX - (bs1[2] - bs1[0]) // 2, cy0 + 202), sub1, font=fs1, fill=(*gold, a))

        d.rounded_rectangle(
            [cx0 + 36, cy0 + 318, cx1 - 36, cy0 + 448], radius=24,
            fill=(18, 118, 62, a),
            outline=(110, 231, 183, int((190 + 65 * pulse) * p)),
            width=4,
        )
        fb = vr._fit_font(d, sub2.upper(), 700, 34, 22)
        bb = d.textbbox((0, 0), sub2.upper(), font=fb)
        d.text((SAFE_CX - (bb[2] - bb[0]) // 2, cy0 + 362), sub2.upper(), font=fb, fill=(255, 255, 255, a))

        return fr

    return _pipe_rgba_frames_over_video(
        broll_mp4, out_mp4, duration, make_frame,
        bg_filter=_broll_bg_filter(duration, grade_broll=grade_broll),
    )


def _mix_v11_studio_audio_2pass(
    master_vo: Path,
    music: Path,
    whoosh: Path,
    pop: Path,
    bass_hit: Path,
    chime: Path,
    *,
    whoosh_times: list[float],
    pop_times: list[float],
    bass_times: list[float],
    chime_times: list[float],
    total_d: float,
    work: Path,
    out_wav: Path,
) -> Path:
    """Pro-grade vocal chain + sidechain ducking + subtle synchronized SFX
    (whoosh, pop, bass_hit, confirmation chime) + 2-pass -14.0 LUFS / -1.5 dBFS."""
    pre_mix = work / "v11_pre_loudnorm.wav"
    inputs = [
        "-i", str(master_vo),
        "-stream_loop", "-1", "-i", str(music),
        "-i", str(whoosh),
        "-i", str(pop),
        "-i", str(bass_hit),
        "-i", str(chime),
    ]
    fc_parts = [
        f"[0:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:{total_d:.3f},"
        "highpass=f=85,equalizer=f=180:width_type=o:width=1.2:g=2.2,"
        "equalizer=f=3200:width_type=o:width=1.5:g=1.8,"
        "acompressor=threshold=-18dB:ratio=3:attack=8:release=120:makeup=2,"
        "alimiter=limit=-1.5dB,asplit=2[vo_mix][vo_sc]",
        f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.11,"
        f"afade=t=in:st=0:d=0.35,afade=t=out:st={max(0.0, total_d - 0.50):.3f}:d=0.50,"
        f"atrim=0:{total_d:.3f}[bg_raw]",
        "[bg_raw][vo_sc]sidechaincompress=threshold=0.025:ratio=6:attack=25:release=320:makeup=1[bg_ducked]",
    ]
    mix_labels = ["[vo_mix]", "[bg_ducked]"]

    for idx, bt in enumerate(bass_times):
        ms = max(0, int(round(bt * 1000)))
        lbl = f"[sfx_b{idx}]"
        fc_parts.append(f"[4:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.17,adelay={ms}|{ms}{lbl}")
        mix_labels.append(lbl)

    for idx, wt in enumerate(whoosh_times):
        ms = max(0, int(round(wt * 1000)))
        lbl = f"[sfx_w{idx}]"
        fc_parts.append(f"[2:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.15,adelay={ms}|{ms}{lbl}")
        mix_labels.append(lbl)

    for idx, pt in enumerate(pop_times):
        ms = max(0, int(round(pt * 1000)))
        lbl = f"[sfx_p{idx}]"
        fc_parts.append(f"[3:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.16,adelay={ms}|{ms}{lbl}")
        mix_labels.append(lbl)

    for idx, ct in enumerate(chime_times):
        ms = max(0, int(round(ct * 1000)))
        lbl = f"[sfx_c{idx}]"
        fc_parts.append(f"[5:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.18,adelay={ms}|{ms}{lbl}")
        mix_labels.append(lbl)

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


def generate_v11_cover_image(
    hook_broll: Path,
    chart_clip: Path,
    script: dict[str, Any],
    series_label: str,
    dest_png: Path,
    work: Path,
) -> Path:
    """High-impact v11 Director's Cut vertical cover poster (1080x1920)."""
    bg_png = vr._extract_frame_png(hook_broll, work / "v11_cover_bg.png", ss=1.0)
    ch_png = vr._extract_frame_png(chart_clip, work / "v11_cover_ch.png", ss=2.0)

    bg = Image.open(bg_png).convert("RGB")
    scale = max(VW / bg.width, VH / bg.height)
    bg = bg.resize((int(bg.width * scale), int(bg.height * scale)), Image.LANCZOS)
    x0 = (bg.width - VW) // 2
    y0 = (bg.height - VH) // 2
    bg = bg.crop((x0, y0, x0 + VW, y0 + VH)).filter(ImageFilter.GaussianBlur(radius=3)).convert("RGBA")

    scrim = Image.new("RGBA", (VW, VH), (6, 10, 18, 178))
    bg.alpha_composite(scrim)
    d = ImageDraw.Draw(bg)

    gold = (245, 198, 72)
    crimson = (239, 68, 68)
    emerald = (34, 197, 94)

    sf = vr._font(28)
    sb = d.textbbox((0, 0), series_label, font=sf)
    sw = sb[2] - sb[0]
    d.rounded_rectangle([SAFE_CX - sw // 2 - 26, 140, SAFE_CX + sw // 2 + 26, 198], radius=22, fill=(10, 15, 24, 240), outline=(*gold, 235), width=3)
    d.text((SAFE_CX - sw // 2, 152), series_label, font=sf, fill=(*gold, 255))

    bf = vr._font(34)
    bt = script["hook_badge"]
    bb = d.textbbox((0, 0), bt, font=bf)
    bw = bb[2] - bb[0]
    d.rounded_rectangle([SAFE_CX - bw // 2 - 32, 260, SAFE_CX + bw // 2 + 32, 326], radius=24, fill=(153, 27, 27, 245), outline=(248, 113, 113, 255), width=4)
    d.text((SAFE_CX - bw // 2, 274), bt, font=bf, fill=(255, 255, 255, 255))
    if script.get("win_rate_pill"):
        _draw_win_rate_pill(d, script["win_rate_pill"], 334)

    t1 = "LA COMBO DE"
    t2 = "SPX + NAS100"
    f1 = vr._fit_font(d, t1, 820, 88, 48)
    f2 = vr._fit_font(d, t2, 820, 102, 54)
    b1 = d.textbbox((0, 0), t1, font=f1)
    b2 = d.textbbox((0, 0), t2, font=f2)
    d.text((SAFE_CX - (b1[2] - b1[0]) // 2, 392), t1, font=f1, fill=(255, 255, 255, 255))
    d.text((SAFE_CX - (b2[2] - b2[0]) // 2, 496), t2, font=f2, fill=(*gold, 255))

    ch = Image.open(ch_png).convert("RGB").resize((790, 560), Image.LANCZOS).convert("RGBA")
    mask = Image.new("L", (790, 560), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, 790, 560], radius=24, fill=255)
    ix = SAFE_CX - 395
    iy = 660
    d.rounded_rectangle([ix - 6, iy - 6, ix + 796, iy + 566], radius=28, fill=(*gold, 245))
    bg.paste(ch, (ix, iy), mask)

    d.rounded_rectangle([96, 1280, 466, 1388], radius=20, fill=(85, 20, 24, 245), outline=(*crimson, 255), width=4)
    fb1 = vr._fit_font(d, "SPX SOLO", 270, 40, 24)
    bb1 = d.textbbox((0, 0), "SPX SOLO", font=fb1)
    bx1_t = 262 - (bb1[2] - bb1[0]) // 2
    d.text((bx1_t, 1312), "SPX SOLO", font=fb1, fill=(254, 202, 202, 255))
    _draw_x_icon(d, bx1_t + (bb1[2] - bb1[0]) + 32, 1334, r=18)

    d.rounded_rectangle([504, 1280, 874, 1388], radius=20, fill=(18, 102, 56, 248), outline=(*emerald, 255), width=4)
    fb2 = vr._fit_font(d, "COMBO 3 PASOS", 280, 34, 20)
    bb2 = d.textbbox((0, 0), "COMBO 3 PASOS", font=fb2)
    bx2_t = 668 - (bb2[2] - bb2[0]) // 2
    d.text((bx2_t, 1316), "COMBO 3 PASOS", font=fb2, fill=(235, 255, 240, 255))
    _draw_check_icon(d, bx2_t + (bb2[2] - bb2[0]) + 30, 1334, r=18)

    vr._draw_disclaimer(d, script["disclaimer"])
    dest_png = Path(dest_png)
    dest_png.parent.mkdir(parents=True, exist_ok=True)
    bg.convert("RGB").save(dest_png, format="PNG")
    return dest_png


def render_v11_directors_cut(
    sources: dict[str, Any],
    work: Path,
    out_mp4: Path,
    *,
    class_clips: list[tuple[Path, str, float, float]],
    episode_number: int = 1,
    seed: str | None = None,
    recap: bool = False,
    win_rate: dict[str, Any] | None = None,
    transcript_path: Path | str | None = None,
    source_video_id: str | None = None,
) -> dict[str, Any]:
    """Render the v11 Director's Cut Spanish Short (1080x1920, 30fps, -14 LUFS).

    Fase 1 (opt-in, default keeps the approved v11 output byte-for-byte in logic):
      recap=True            -> top badge ``RECAP 9:30 NY`` on frame 1, every scene HUD and cover.
      transcript_path=...   -> run the strict extractor on the source class transcript.
      win_rate={...}        -> pass an extractor result directly.
      If the class transcript has no explicit win rate, no number is shown.
    """
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    if transcript_path and win_rate is None:
        win_rate = wre.extract_win_rate(transcript_path, source_video_id=source_video_id)
    recap_mode = bool(recap or win_rate or transcript_path)
    script = build_v11_recap_script(win_rate, recap=recap_mode)
    lang_key = "es"
    seed_str = seed or f"{dt.date.today().isoformat()}|Or3PKqruydQ|es|v11"
    series_label = script.get("series_label") or v9.series_tag(lang_key, episode_number)
    tail_pad = OUTRO_TAIL_PAD_RECAP_V11_S if recap_mode else OUTRO_TAIL_PAD_V11_S

    full_script = v11_full_script(script)
    ok_copy, violations = v9.validate_honest_finance_copy(full_script, lang_key)
    if not ok_copy:
        raise ValueError(f"v11 script failed finance honesty check: {violations}")
    if "en bio" in full_script.lower():
        raise ValueError("v11 Spanish script must use 'en el perfil', never 'en bio'")

    hf_pool = v9.list_higgsfield_brolls()
    hook_broll = vr._pick_named_broll(hf_pool, "hf_ny_open_wallstreet.mp4") or hf_pool[0]
    risk_broll = vr._pick_named_broll(hf_pool, "hf_candlestick_momentum.mp4", exclude={hook_broll.name}) or hf_pool[1]
    outro_broll = vr._pick_named_broll(hf_pool, "hf_trader_charts_focus.mp4", exclude={hook_broll.name, risk_broll.name}) or hf_pool[-1]
    speaking_hook = sh.pick_speaking_hook(sh.CHANNEL_VG_COACH_ES, seed=seed_str)
    speaking_spec = sh.speaking_hook_spec(speaking_hook.name) if speaking_hook else None
    if speaking_hook and speaking_spec:
        script = dict(script)
        script["hook_voice"] = str(speaking_spec["spoken"])
        hook_broll = speaking_hook
        full_script = v11_full_script(script)
        ok_copy, violations = v9.validate_honest_finance_copy(full_script, lang_key)
        if not ok_copy:
            raise ValueError(f"v11 speaking-hook copy failed finance honesty check: {violations}")

    rates = VOICE_RATES_V11_ES
    if speaking_hook and speaking_spec:
        hook_wav_r = se.extract_audio_wav(speaking_hook, work / "v11_hook_talk.wav")
        hook_words = sh.caption_words(str(speaking_spec["spoken"]), se.media_duration(hook_wav_r))
    else:
        hook_wav_r, hook_words, _ = se.synthesize_voice_words(script["hook_voice"], lang_key, sources, work, "v11_hook_vo", rate_override=rates["hook"])
    part_a_wav_r, part_a_words, _ = se.synthesize_voice_words(script["part_a"], lang_key, sources, work, "v11_part_a_vo", rate_override=rates["part_a"])
    part_b_wav_r, part_b_words, _ = se.synthesize_voice_words(script["part_b"], lang_key, sources, work, "v11_part_b_vo", rate_override=rates["part_b"])
    risk_wav_r, risk_words, _ = se.synthesize_voice_words(script["risk_beat"], lang_key, sources, work, "v11_risk_vo", rate_override=rates["risk"])
    outro_wav_r, outro_words, _ = se.synthesize_voice_words(script["outro_voice"], lang_key, sources, work, "v11_outro_vo", rate_override=rates["outro"])

    if speaking_hook:
        hook_wav, d_hook_a = hook_wav_r, se.media_duration(hook_wav_r)
    else:
        hook_wav, d_hook_a = vr._tighten_beat_wav(hook_wav_r, hook_words, work / "v11_hook_tight.wav", pad_tail=0.08)
    part_a_wav, d_part_a = vr._tighten_beat_wav(part_a_wav_r, part_a_words, work / "v11_part_a_tight.wav", pad_tail=0.08)
    part_b_wav, d_part_b = vr._tighten_beat_wav(part_b_wav_r, part_b_words, work / "v11_part_b_tight.wav", pad_tail=0.08)
    risk_wav, d_risk_a = vr._tighten_beat_wav(risk_wav_r, risk_words, work / "v11_risk_tight.wav", pad_tail=0.08)

    outro_tight, _ = vr._tighten_beat_wav(outro_wav_r, outro_words, work / "v11_outro_tight.wav", pad_tail=0.14)
    outro_wav, d_outro_a = vr._restore_outro_tail_and_pad(
        outro_tight, work / "v11_outro_vo.mp3", work / "v11_outro_padded.wav", pad_s=tail_pad,
    )
    d_outro_speech = max(0.25, d_outro_a - tail_pad)

    xfade_d = se.fr30(XFADE_V11_S)
    d_risk_slot = max(d_risk_a, 3.85)
    timeline = plan_v11_timeline({
        "hook": d_hook_a,
        "part_a": d_part_a,
        "part_b": d_part_b,
        "risk": d_risk_slot,
        "outro": d_outro_speech,
    }, xfade_d=xfade_d, tail_pad=tail_pad)
    seg_hook_d, seg_chart_a_d, seg_chart_b_d, seg_risk_d, seg_outro_d = timeline["seg_durs"]

    src_a, panel_a, s_a, e_a = class_clips[0]
    src_b, panel_b, s_b, e_b = class_clips[1] if len(class_clips) > 1 else class_clips[0]
    zoom_a_mp4 = work / "v11_zoom_chart_a.mp4"
    zoom_b_mp4 = work / "v11_zoom_chart_b.mp4"
    v9.render_zoomed_panel_clip(src_a, zoom_a_mp4, panel=panel_a, out_w=VW, out_h=1030, duration=seg_chart_a_d + 0.5, ss=8.0, ken_burns_zoom=1.09)
    v9.render_zoomed_panel_clip(src_b, zoom_b_mp4, panel=panel_b, out_w=VW, out_h=1030, duration=seg_chart_b_d + 0.5, ss=10.0, ken_burns_zoom=1.09)

    cover_png = out_mp4.with_name(f"{out_mp4.stem}_cover.png")
    generate_v11_cover_image(hook_broll, zoom_a_mp4, script, series_label, cover_png, work)

    s1 = _render_v11_scroll_stopper_hook(
        hook_broll, script, series_label, seg_hook_d, work / "seg1_v11_hook.mp4",
        grade_broll=not bool(speaking_hook),
    )
    s2 = _render_v11_combo_chart_scene(zoom_a_mp4, series_label, script, seg_chart_a_d, work / "seg2_v11_combo.mp4")
    s3 = _render_v11_pullback_chart_scene(zoom_b_mp4, series_label, script, seg_chart_b_d, work / "seg3_v11_pullback.mp4")
    s4 = _render_v11_risk_calculator_scene(risk_broll, series_label, script, seg_risk_d, work / "seg4_v11_risk_calc.mp4")
    s5 = _render_v11_outro_scene(outro_broll, series_label, script, seg_outro_d, work / "seg5_v11_outro.mp4")

    concat_silent = work / "v11_xfade_silent.mp4"
    seg_specs = [(s1, seg_hook_d), (s2, seg_chart_a_d), (s3, seg_chart_b_d), (s4, seg_risk_d), (s5, seg_outro_d)]
    total_d, trans_times = vr._concat_with_xfade(seg_specs, ["fade", "fade", "fade", "fade"], xfade_d, concat_silent)
    t_a, t_b, t_risk, t_outro = trans_times

    slot_hook = timeline["slots"]["hook"]
    slot_a = timeline["slots"]["part_a"]
    slot_b = timeline["slots"]["part_b"]
    slot_risk = timeline["slots"]["risk"]
    slot_outro = timeline["slots"]["outro"]

    master_vo = work / "v11_master_vo.wav"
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
    burn_ass = vr.build_v9_ass(work / "v11_captions_burn.ass", body_words, total_d, caption_x=SAFE_CX, caption_y=1445)

    music, whoosh, pop, _riser, bass_hit = se.ensure_audio_assets(work, seed=seed_str)
    chime = make_confirm_chime_wav(work / "v11_confirm_chime.wav")

    final_audio = _mix_v11_studio_audio_2pass(
        master_vo, music, whoosh, pop, bass_hit, chime,
        whoosh_times=[0.82, max(0.0, t_a - 0.04), max(0.0, t_b - 0.04), max(0.0, t_risk - 0.04), max(0.0, t_outro - 0.04)],
        pop_times=[0.50, t_risk + 0.45],
        bass_times=[0.04, t_risk + 0.06],
        chime_times=[1.30, t_a + 2.30, t_b + 1.28, t_risk + 1.92],
        total_d=total_d,
        work=work,
        out_wav=work / "v11_final_mix.wav",
    )

    prog_bar_png = vr._make_progress_bar_png(work / "v11_progress_bar.png")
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
        "recap": recap_mode,
        "series_label": series_label,
        "win_rate": script.get("win_rate"),
        "outro_tail_pad_s": tail_pad,
        "speaking_hook": speaking_hook.name if speaking_hook else None,
        "speaking_channel": sh.CHANNEL_VG_COACH_ES,
    }


def _cli(argv: list[str] | None = None) -> int:
    """Standalone renderer: python v11_directors_cut.py --recap --transcript subs/<id>.vtt --out X.mp4"""
    import argparse
    ap = argparse.ArgumentParser(description="Render the v11 Director's Cut Spanish Short (optionally RECAP 9:30 NY).")
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", default=None)
    ap.add_argument("--chart-a", default="/workspace/v9-assets/class_clips/Or3PKqruydQ_spx_pair.mp4")
    ap.add_argument("--chart-b", default="/workspace/v9-assets/class_clips/Or3PKqruydQ_nas_atm.mp4")
    ap.add_argument("--episode", type=int, default=1)
    ap.add_argument("--seed", default=None)
    ap.add_argument("--recap", action="store_true", help="Use the RECAP 9:30 NY framing")
    ap.add_argument("--transcript", default=None, help="Source class transcript (.vtt/.srt/.txt) for win-rate extraction")
    ap.add_argument("--video-id", default=None)
    a = ap.parse_args(argv)
    out = Path(a.out)
    work = Path(a.work) if a.work else out.parent / f"work_{out.stem}"
    sources = se.load_sources() if hasattr(se, "load_sources") else json.loads((Path(__file__).parent / "sources.json").read_text())
    res = render_v11_directors_cut(
        sources, work, out,
        class_clips=[(Path(a.chart_a), "spx_3m", 0.0, 0.0), (Path(a.chart_b), "nas100_3m", 0.0, 0.0)],
        episode_number=a.episode, seed=a.seed,
        recap=a.recap, transcript_path=a.transcript, source_video_id=a.video_id,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
