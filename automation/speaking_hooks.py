#!/usr/bin/env python3
"""Per-channel speaking-hook picker for Andres talking clips.

Three isolated buckets:
  vg_coach_es     Vector Games / Coach Zuri Spanish
  mercado930_es   standalone Mercado 930 Spanish (no VG / Coach copy)
  andrew_en       @andrewtradesdaily English (zero Spanish)

Bright-morning clips are preferred. Daily rotation is deterministic from the
seed date and skips the last ledger pick so consecutive days do not repeat.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CHAR_VIDEO_DIR = HERE / "assets" / "character_video"

CHANNEL_VG_COACH_ES = "vg_coach_es"
CHANNEL_MERCADO930_ES = "mercado930_es"
CHANNEL_ANDREW_EN = "andrew_en"
SPEAKING_CHANNELS = (CHANNEL_VG_COACH_ES, CHANNEL_MERCADO930_ES, CHANNEL_ANDREW_EN)

LEDGER_KEY = "used_speaking_hooks"

NEW_SPEAKING_HOOKS = (
    "talk_hook_vg_coach_live_es.mp4",
    "talk_hook_vg_atm_confirm_es.mp4",
    "talk_hook_m930_trap_es.mp4",
    "talk_hook_m930_risk1_es.mp4",
    "talk_hook_andrew_930_en.mp4",
    "talk_hook_andrew_risk1_en.mp4",
)

# Catalog of every talking hook the picker may return. Channel membership is
# exclusive: a clip never appears in more than one bucket.
SPEAKING_HOOKS: dict[str, dict[str, Any]] = {
    "talk_hook_vg_coach_live_es.mp4": {
        "channel": CHANNEL_VG_COACH_ES,
        "lang": "es",
        "bright_morning": True,
        "spoken": (
            "Acaba de terminar la sesión en vivo del coach, "
            "y este filtro de VG salvó la mañana."
        ),
        "intro_lines": [
            [{"t": "SESIÓN DEL COACH"}],
            [{"t": "FILTRO VG", "hl": True}],
        ],
        "font_size": 78,
    },
    "talk_hook_vg_atm_confirm_es.mp4": {
        "channel": CHANNEL_VG_COACH_ES,
        "lang": "es",
        "bright_morning": True,
        "spoken": (
            "Antes de entrar a las nueve y treinta, "
            "confirma SPX con ATM o VG del coach."
        ),
        "intro_lines": [
            [{"t": "ANTES DE LAS 9:30"}],
            [{"t": "CONFIRMA CON ATM O VG", "hl": True}],
        ],
        "font_size": 72,
    },
    "talk_hook_arrows_es.mp4": {
        "channel": CHANNEL_VG_COACH_ES,
        "lang": "es",
        "bright_morning": False,
        "spoken": (
            "Si no esperas el cierre de la vela, esa flecha te saca. "
            "Así se leen los colores en Vector Games."
        ),
        "intro_lines": [
            [{"t": "ESPERA EL CIERRE"}],
            [{"t": "DE LA VELA", "hl": True}],
        ],
        "font_size": 78,
    },
    "talk_hook_m930_trap_es.mp4": {
        "channel": CHANNEL_MERCADO930_ES,
        "lang": "es",
        "bright_morning": True,
        "spoken": (
            "Nueve y treinta en punto. Dos índices marcan compra, "
            "uno es trampa: ¿en cuál entras?"
        ),
        "intro_lines": [
            [{"t": "NUEVE Y TREINTA"}],
            [{"t": "¿EN CUÁL ENTRAS?", "hl": True}],
        ],
        "font_size": 78,
    },
    "talk_hook_m930_risk1_es.mp4": {
        "channel": CHANNEL_MERCADO930_ES,
        "lang": "es",
        "bright_morning": True,
        "spoken": (
            "El error número uno a las nueve y treinta no es la entrada, "
            "es arriesgar más del uno por ciento."
        ),
        "intro_lines": [
            [{"t": "ERROR NÚMERO UNO"}],
            [{"t": "MÁS DEL 1% DE RIESGO", "hl": True}],
        ],
        "font_size": 72,
    },
    "talk_hook_es.mp4": {
        "channel": CHANNEL_MERCADO930_ES,
        "lang": "es",
        "bright_morning": False,
        "spoken": "No operes la apertura de las nueve y media sin marcar esto primero.",
        "intro_lines": [
            [{"t": "NO OPERES"}],
            [{"t": "LAS 9:30"}],
            [{"t": "SIN MARCAR ESTO", "hl": True}],
        ],
        "font_size": 96,
    },
    "talk_hook_office_es.mp4": {
        "channel": CHANNEL_MERCADO930_ES,
        "lang": "es",
        "bright_morning": False,
        "spoken": "El noventa por ciento quema su cuenta en los primeros quince minutos.",
        "intro_lines": [
            [{"t": "EL 90% QUEMA SU CUENTA"}],
            [{"t": "EN 15 MINUTOS", "hl": True}],
        ],
        "font_size": 72,
    },
    "talk_hook_levels_es.mp4": {
        "channel": CHANNEL_MERCADO930_ES,
        "lang": "es",
        "bright_morning": False,
        "spoken": (
            "Antes de que abra Nueva York a las nueve y treinta, "
            "marca estos niveles o el mercado te va a sacar."
        ),
        "intro_lines": [
            [{"t": "MARCA ESTOS NIVELES"}],
            [{"t": "ANTES DE LAS 9:30", "hl": True}],
        ],
        "font_size": 78,
    },
    "talk_hook_andrew_930_en.mp4": {
        "channel": CHANNEL_ANDREW_EN,
        "lang": "en",
        "bright_morning": True,
        "spoken": "Nine thirty sharp. Two indices flash green, one is a trap. Which one do you take?",
        "intro_lines": [
            [{"t": "NINE THIRTY SHARP"}],
            [{"t": "WHICH ONE DO YOU TAKE?", "hl": True}],
        ],
        "font_size": 72,
    },
    "talk_hook_andrew_risk1_en.mp4": {
        "channel": CHANNEL_ANDREW_EN,
        "lang": "en",
        "bright_morning": True,
        "spoken": (
            "Most traders blow their morning in fifteen minutes "
            "because they skip one rule: one percent max risk."
        ),
        "intro_lines": [
            [{"t": "ONE RULE"}],
            [{"t": "ONE PERCENT MAX RISK", "hl": True}],
        ],
        "font_size": 72,
    },
}

_DATE_RE = re.compile(r"(20\d{2}-\d{2}-\d{2})")
_VG_MARKERS = ("vg", "coach", "vector games", "sesión en vivo del coach")
_EN_STOP = re.compile(
    r"\b(the|you|your|this|that|with|from|have|which|because|they|their)\b",
    re.IGNORECASE,
)


def speaking_hook_spec(name: str | None) -> dict[str, Any] | None:
    spec = SPEAKING_HOOKS.get(Path(name or "").name)
    return dict(spec) if spec else None


def clip_channel(name: str | None) -> str | None:
    spec = speaking_hook_spec(name)
    return str(spec["channel"]) if spec else None


def resolve_speaking_channel(
    *,
    lang: str = "es",
    pipeline: str | None = None,
    scene: str | None = None,
) -> str:
    """Map a generator / language / scene onto one exclusive speaking-hook bucket."""
    lang_key = "en" if str(lang or "").strip().lower() == "en" else "es"
    pipe = str(pipeline or "").strip().lower()
    scene_key = str(scene or "").strip().lower()
    if lang_key == "en" or pipe in {"andrew", "andrew_en", "andrewtradesdaily", "en"}:
        return CHANNEL_ANDREW_EN
    if pipe in {"v12", "v11", "vg", "vg_coach", "vg_coach_es", "coach"} or scene_key == "arrows":
        return CHANNEL_VG_COACH_ES
    return CHANNEL_MERCADO930_ES


def _clip_ready(path: Path, min_size: int = 1000) -> bool:
    return path.exists() and path.stat().st_size >= min_size


def list_speaking_hooks(
    channel: str,
    directory: Path | None = None,
    *,
    bright_only: bool = False,
) -> list[Path]:
    """Return ready clips for one channel. Never mixes buckets."""
    key = str(channel or "").strip()
    if key not in SPEAKING_CHANNELS:
        raise ValueError(f"unknown speaking-hook channel: {channel!r}")
    folder = Path(directory or CHAR_VIDEO_DIR)
    ready: list[Path] = []
    for name, spec in SPEAKING_HOOKS.items():
        if spec["channel"] != key:
            continue
        if bright_only and not spec.get("bright_morning"):
            continue
        path = folder / name
        if _clip_ready(path):
            ready.append(path)
    return ready


def _stable_idx(seed: str, n: int, salt: str = "") -> int:
    if n <= 1:
        return 0
    digest = hashlib.sha256(f"{seed}|{salt}".encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % n


def _seed_date(seed: str | None) -> dt.date | None:
    match = _DATE_RE.search(str(seed or ""))
    if not match:
        return None
    try:
        return dt.date.fromisoformat(match.group(1))
    except ValueError:
        return None


def _ledger_history(ledger: dict[str, Any] | None, channel: str) -> list[str]:
    raw = (ledger or {}).get(LEDGER_KEY) or {}
    if isinstance(raw, dict):
        hist = raw.get(channel) or []
        return [str(x) for x in hist] if isinstance(hist, list) else []
    if isinstance(raw, list):
        return [str(x) for x in raw]
    return []


def pick_speaking_hook(
    channel: str,
    seed: str | None = None,
    ledger: dict[str, Any] | None = None,
    directory: Path | None = None,
) -> Path | None:
    """Pick one speaking hook for ``channel``.

    Bright-morning clips win when any are ready. Consecutive calendar days
    rotate, and the last ledger pick for this channel is skipped when the
    pool has more than one clip.
    """
    bright = list_speaking_hooks(channel, directory, bright_only=True)
    pool = bright or list_speaking_hooks(channel, directory, bright_only=False)
    if not pool:
        return None

    history = _ledger_history(ledger, channel)
    last = history[-1] if history else None
    candidates = [p for p in pool if p.name != last] if last and len(pool) > 1 else list(pool)
    if not candidates:
        candidates = list(pool)

    seed_str = str(seed or dt.date.today().isoformat())
    day = _seed_date(seed_str)
    if day is not None and len(candidates) >= 1:
        idx = day.toordinal() % len(candidates)
        # If skipping the last pick changed pool order vs yesterday, keep the
        # date index; isolation + skip-last already prevent a same-day clone
        # of yesterday when the ledger is present.
        chosen = candidates[idx]
        if last and chosen.name == last and len(candidates) > 1:
            chosen = candidates[(idx + 1) % len(candidates)]
        return chosen
    return candidates[_stable_idx(seed_str, len(candidates), salt=f"speaking-{channel}")]


def record_speaking_hook(
    ledger: dict[str, Any] | None,
    channel: str,
    clip_name: str,
) -> dict[str, Any]:
    """Append today's pick to the per-channel speaking-hook ledger."""
    out = dict(ledger or {})
    history = dict(out.get(LEDGER_KEY) or {}) if isinstance(out.get(LEDGER_KEY), dict) else {}
    bucket = list(history.get(channel) or [])
    bucket.append(Path(clip_name).name)
    history[channel] = bucket[-24:]
    out[LEDGER_KEY] = history
    return out


def intro_copy_for_clip(name: str | None) -> dict[str, Any] | None:
    spec = speaking_hook_spec(name)
    if not spec:
        return None
    return {
        "lines": [list(line) for line in spec["intro_lines"]],
        "voice_text": spec["spoken"],
        "font_size": int(spec.get("font_size") or 78),
    }


def caption_words(text: str, duration: float, lead_s: float = 0.08) -> list[tuple[float, float, str]]:
    """Evenly space caption tokens across a talking-clip duration."""
    tokens = [tok for tok in str(text or "").split() if tok]
    if not tokens:
        return []
    usable = max(0.4, float(duration) - lead_s - 0.06)
    slot = usable / len(tokens)
    words: list[tuple[float, float, str]] = []
    t = lead_s
    for tok in tokens:
        end = min(float(duration) - 0.02, t + max(0.08, slot * 0.92))
        words.append((round(t, 3), round(end, 3), tok))
        t += slot
    return words


def spoken_copy_is_isolated(name: str, channel: str) -> bool:
    """True when the clip's spoken line matches the channel language/brand rules."""
    spec = speaking_hook_spec(name)
    if not spec or spec["channel"] != channel:
        return False
    spoken = str(spec["spoken"]).lower()
    if channel == CHANNEL_ANDREW_EN:
        return spec["lang"] == "en" and not re.search(r"[áéíóúñ¿¡]", spoken)
    if spec["lang"] != "es":
        return False
    if _EN_STOP.search(spoken):
        return False
    mentions_vg = any(marker in spoken for marker in _VG_MARKERS)
    if channel == CHANNEL_MERCADO930_ES:
        return not mentions_vg
    if channel == CHANNEL_VG_COACH_ES:
        return mentions_vg
    return False
