#!/usr/bin/env python3
"""Documentary motion, voice-first sync, highlighter sweep, safe-zone, and arc craft helpers.

Adapted for Mercado 930 (ES) and Andrew Trades Daily (EN) vertical Shorts (1080x1920):
- Exact cubic-bezier(0.82, 0.0, 0.30, 1.0) easing curve for documentary-grade motion.
- Vertical safe-zone geometry & clamping (x: 80..960, y: 260..1420) for Reels/TikTok/Shorts UI.
- Real-time word-synced editorial highlighter sweep ("marca-texto") for key trading terms.
- Voice-first WordBoundary cue alignment (with graceful proportional fallback).
- Smooth RMS voice-envelope ducking for ambient music pads.
- 90-word documentary contradiction-question script arc validator (strict ES/EN compliance).
"""
from __future__ import annotations

import math
import re
from typing import Any

import numpy as np

# Vertical 1080x1920 UI-safe bounds (Reels / TikTok / YouTube Shorts)
FRAME_W = 1080
FRAME_H = 1920
SAFE_X_MIN = 80
SAFE_X_MAX = 960
SAFE_Y_MIN = 260
SAFE_Y_MAX = 1420
SAFE_ASS_MIN_MARGIN_V = FRAME_H - SAFE_Y_MAX  # 500 px from bottom

# Signature documentary speed curve: cubic-bezier(0.82, 0, 0.3, 1)
DOC_BEZIER = (0.82, 0.0, 0.30, 1.0)

HIGHLIGHT_TERMS_ES: frozenset[str] = frozenset({
    "spx", "nas100", "us30", "atm", "1%", "uno",
    "stop", "riesgo", "liquidez", "retroceso", "lotaje",
    "trampa", "estructura", "paciente", "paciencia", "disciplina",
    "invalidación", "capital", "plan", "barrido", "apertura", "campana",
    "vela", "impulso", "confirmación", "confirman",
})

HIGHLIGHT_TERMS_EN: frozenset[str] = frozenset({
    "spx", "nas100", "us30", "atm", "1%", "one",
    "stop", "risk", "liquidity", "pullback", "sizing", "size",
    "trap", "traps", "structure", "patient", "patience", "discipline",
    "invalidation", "capital", "plan", "sweep", "sweeps", "open", "bell",
    "candle", "spike", "confirm", "confirms", "aligned",
})

BANNED_RPG_RE = re.compile(r"\b(guild|quest|raid|gremio)\b", re.IGNORECASE)
BANNED_HYPE_RE = re.compile(
    r"\b(guaranteed|garantizado|100%\s*win|sin\s*riesgo|dinero\s*fácil|get\s*rich|fácil\s*dinero)\b",
    re.IGNORECASE,
)
WORD_TOKEN_RE = re.compile(r"[0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ%]+")


# ---------------------------------------------------------------------------
# 1. Exact Cubic-Bezier Easing Solver
# ---------------------------------------------------------------------------

def _bezier_sample(u: float, p1: float, p2: float) -> float:
    """Evaluate 1D cubic Bezier with endpoints P0=0, P3=1 at parameter u."""
    inv = 1.0 - u
    return 3.0 * inv * inv * u * p1 + 3.0 * inv * u * u * p2 + u * u * u


def _bezier_derivative(u: float, p1: float, p2: float) -> float:
    inv = 1.0 - u
    return 3.0 * inv * inv * p1 + 6.0 * inv * u * (p2 - p1) + 3.0 * u * u * (1.0 - p2)


def cubic_bezier_ease(
    t: float,
    x1: float = DOC_BEZIER[0],
    y1: float = DOC_BEZIER[1],
    x2: float = DOC_BEZIER[2],
    y2: float = DOC_BEZIER[3],
) -> float:
    """Solve cubic-bezier(x1, y1, x2, y2) at normalized progress t in [0, 1]."""
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0

    # Newton-Raphson for B_x(u) = t
    u = t
    for _ in range(8):
        err = _bezier_sample(u, x1, x2) - t
        if abs(err) < 1e-6:
            return _bezier_sample(u, y1, y2)
        deriv = _bezier_derivative(u, x1, x2)
        if abs(deriv) < 1e-6:
            break
        u = max(0.0, min(1.0, u - err / deriv))

    # Monotonic bisection fallback
    lo, hi = 0.0, 1.0
    for _ in range(24):
        mid = 0.5 * (lo + hi)
        val = _bezier_sample(mid, x1, x2)
        if abs(val - t) < 1e-6:
            u = mid
            break
        if val < t:
            lo = mid
        else:
            hi = mid
        u = mid

    return _bezier_sample(u, y1, y2)


# ---------------------------------------------------------------------------
# 2. Vertical Safe-Zone Geometry & Clamping (1080x1920)
# ---------------------------------------------------------------------------

def safe_ass_margin_v(margin_v: int) -> int:
    """Ensure ASS bottom MarginV keeps captions inside y <= SAFE_Y_MAX (1420)."""
    return max(SAFE_ASS_MIN_MARGIN_V, int(margin_v))


def clamp_box_to_safe_zone(
    x0: int,
    y0: int,
    box_w: int,
    box_h: int,
    *,
    x_min: int = SAFE_X_MIN,
    x_max: int = SAFE_X_MAX,
    y_min: int = SAFE_Y_MIN,
    y_max: int = SAFE_Y_MAX,
) -> tuple[int, int, int, int]:
    """Clamp a rectangle (x0, y0, box_w, box_h) into the vertical UI safe zone."""
    max_w = max(1, x_max - x_min)
    max_h = max(1, y_max - y_min)
    w = min(int(box_w), max_w)
    h = min(int(box_h), max_h)
    cx0 = max(x_min, min(int(x0), x_max - w))
    cy0 = max(y_min, min(int(y0), y_max - h))
    return cx0, cy0, cx0 + w, cy0 + h


def is_box_in_safe_zone(
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    *,
    x_min: int = SAFE_X_MIN,
    x_max: int = SAFE_X_MAX,
    y_min: int = SAFE_Y_MIN,
    y_max: int = SAFE_Y_MAX,
) -> bool:
    """Return True if rectangle [x0, y0, x1, y1] sits completely inside safe bounds."""
    return x0 >= x_min and x1 <= x_max and y0 >= y_min and y1 <= y_max


# ---------------------------------------------------------------------------
# 3. Real-Time Editorial Highlighter Sweep ("Marca-Texto")
# ---------------------------------------------------------------------------

def _normalize_word_token(word: str) -> str:
    return re.sub(r"^[^0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ%]+|[^0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ%]+$", "", str(word)).lower()


def is_highlight_word(word: str, lang: str = "es") -> bool:
    """Return True if word should receive an animated documentary highlighter sweep."""
    token = _normalize_word_token(word)
    if not token:
        return False
    vocab = HIGHLIGHT_TERMS_ES if lang == "es" else HIGHLIGHT_TERMS_EN
    return token in vocab


def highlighter_sweep_progress(t: float, start: float, end: float) -> float:
    """Return left-to-right sweep progress [0.0, 1.0] driven by DOC_BEZIER."""
    if t < start - 0.03:
        return 0.0
    span = max(0.14, (end - start) * 0.85)
    raw = (t - (start - 0.03)) / span
    return cubic_bezier_ease(raw)


# ---------------------------------------------------------------------------
# 4. Voice-First WordBoundary Cue Alignment
# ---------------------------------------------------------------------------

def _tokenize_norm(text: str) -> list[str]:
    return [m.group(0).lower() for m in WORD_TOKEN_RE.finditer(str(text))]


def align_cues_to_word_timings(
    cues: list[tuple[float, float, str, int]],
    word_timings: list[dict[str, Any]] | None,
    audio_dur: float,
) -> list[tuple[float, float, str, int]]:
    """Align caption cues to actual Edge-TTS WordBoundary timings (voice-first).

    Falls back cleanly to proportional audio_dur scaling when WordBoundary timings
    are missing or too sparse to match reliably.
    """
    if not cues:
        return []

    dur = max(0.5, float(audio_dur))
    orig_end = max(float(e) for _, e, _, _ in cues)
    scale = dur / max(1.0, orig_end)
    proportional = [
        (round(float(s) * scale, 3), round(min(dur, float(e) * scale), 3), str(txt), int(hl))
        for s, e, txt, hl in cues
    ]

    if not word_timings:
        return proportional

    wt_clean = [
        {
            "tok": _normalize_word_token(w.get("text", "")),
            "start": float(w.get("start", 0.0)),
            "end": float(w.get("end", 0.0)),
        }
        for w in word_timings
        if _normalize_word_token(w.get("text", ""))
    ]
    if len(wt_clean) < max(3, len(cues)):
        return proportional

    # Greedy monotonic token-sequence alignment across spoken WordBoundary stream
    aligned: list[tuple[float, float, str, int]] = []
    cursor = 0
    matched_cues = 0
    n_wt = len(wt_clean)

    for idx, (_s, _e, txt, hl) in enumerate(cues):
        tokens = _tokenize_norm(txt)
        first_hit = None
        last_hit = None
        scan_pos = cursor

        for tok in tokens:
            # Look ahead within a bounded window to stay monotonic and resilient to punctuation
            window_end = min(n_wt, scan_pos + 10)
            for j in range(scan_pos, window_end):
                wt_tok = wt_clean[j]["tok"]
                if wt_tok == tok or (len(tok) >= 4 and (wt_tok.startswith(tok[:4]) or tok.startswith(wt_tok[:4]))):
                    if first_hit is None:
                        first_hit = j
                    last_hit = j
                    scan_pos = j + 1
                    break

        if first_hit is not None and last_hit is not None:
            matched_cues += 1
            c_start = max(0.0, wt_clean[first_hit]["start"])
            c_end = min(dur, max(c_start + 0.35, wt_clean[last_hit]["end"] + 0.10))
            cursor = last_hit + 1
            aligned.append((round(c_start, 3), round(c_end, 3), str(txt), int(hl)))
        else:
            aligned.append(proportional[idx])

    # Require at least half of cues to anchor on real WordBoundary tokens
    if matched_cues < max(1, len(cues) // 2):
        return proportional

    # Enforce strict monotonic non-overlapping boundaries
    cleaned: list[tuple[float, float, str, int]] = []
    prev_end = 0.0
    for idx, (s, e, txt, hl) in enumerate(aligned):
        s_adj = max(prev_end, s)
        if idx + 1 < len(aligned):
            nxt_s = aligned[idx + 1][0]
            e_adj = max(s_adj + 0.25, min(e, nxt_s)) if nxt_s > s_adj + 0.25 else max(s_adj + 0.25, e)
        else:
            e_adj = min(dur, max(s_adj + 0.30, e))
        e_adj = min(dur, e_adj)
        if e_adj <= s_adj:
            e_adj = min(dur, s_adj + 0.20)
        cleaned.append((round(s_adj, 3), round(e_adj, 3), txt, hl))
        prev_end = e_adj

    return cleaned


# ---------------------------------------------------------------------------
# 5. Smooth Voice-Envelope Ducking for Ambient Pad
# ---------------------------------------------------------------------------

def compute_voice_ducking_gain(
    voice_stereo: np.ndarray,
    sr: int = 48000,
    *,
    duck_db: float = -6.0,
    threshold: float = 0.015,
    attack_ms: float = 35.0,
    release_ms: float = 280.0,
) -> np.ndarray:
    """Compute a smooth per-sample ducking gain curve in [10^(duck_db/20), 1.0].

    Ducks ambient music cleanly during active speech and blooms smoothly during pauses.
    """
    n = voice_stereo.shape[0]
    if n == 0:
        return np.ones((0, 1), dtype=np.float32)

    mono = np.mean(np.abs(voice_stereo.astype(np.float32)), axis=1) if voice_stereo.ndim == 2 else np.abs(voice_stereo.astype(np.float32))
    # Downsample to 20ms control blocks for fast, smooth envelope tracking
    block = max(1, int(sr * 0.02))
    n_blocks = int(math.ceil(n / block))
    pad_len = n_blocks * block - n
    if pad_len:
        mono = np.pad(mono, (0, pad_len))
    rms = np.sqrt(np.mean(mono.reshape(n_blocks, block) ** 2, axis=1))

    duck_lin = float(10.0 ** (duck_db / 20.0))
    att_coeff = math.exp(-20.0 / max(1.0, attack_ms))
    rel_coeff = math.exp(-20.0 / max(1.0, release_ms))

    gain_blocks = np.ones(n_blocks, dtype=np.float32)
    cur = 1.0
    for i in range(n_blocks):
        target = duck_lin if rms[i] >= threshold else 1.0
        coeff = att_coeff if target < cur else rel_coeff
        cur = coeff * cur + (1.0 - coeff) * target
        gain_blocks[i] = cur

    # Linearly interpolate control blocks back to audio sample rate
    x_blk = np.linspace(0, n - 1, n_blocks, dtype=np.float32)
    x_smp = np.arange(n, dtype=np.float32)
    gain = np.interp(x_smp, x_blk, gain_blocks).astype(np.float32)
    return gain[:, None]


# ---------------------------------------------------------------------------
# 6. 90-Word Documentary Contradiction-Question Script Arc Validator
# ---------------------------------------------------------------------------

def validate_documentary_arc(text: str, lang: str = "es", *, max_words: int = 90) -> list[str]:
    """Validate a Short script against the 90-word documentary contradiction-question formula.

    Returns a list of violation messages (empty list == compliant).
    """
    issues: list[str] = []
    cleaned = " ".join(str(text or "").split())
    words = WORD_TOKEN_RE.findall(cleaned)
    if not words:
        return ["empty script"]
    if len(words) > max_words:
        issues.append(f"word count {len(words)} exceeds max {max_words}")
    if cleaned.count("?") < 2:
        issues.append("expected both a mid-script question and a closing question (>=2 '?')")
    if BANNED_RPG_RE.search(cleaned):
        issues.append("contains banned RPG/medieval term")
    if BANNED_HYPE_RE.search(cleaned):
        issues.append("contains banned hype/guarantee claim")
    if lang == "es" and re.search(r"\ben\s+bio\b", cleaned, re.IGNORECASE):
        issues.append("Spanish copy must use 'en el perfil', never 'en bio'")
    return issues
