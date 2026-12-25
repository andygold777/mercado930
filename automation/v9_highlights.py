#!/usr/bin/env python3
"""v9 Shorts upgrade: real class highlight extraction, 12 rotating hooks,
smart TradingView panel zoom, and anti-repeat history ledger (EN + ES).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

import clip_sync

HERE = Path(__file__).resolve().parent
STATE_DIR = HERE / "state"
DEFAULT_LEDGER_PATH = STATE_DIR / "v9_history.json"
HF_BROLL_DIR = HERE / "assets" / "broll_higgsfield"

HF_BROLL_NAMES = (
    "hf_ny_open_wallstreet.mp4",
    "hf_trader_charts_focus.mp4",
    "hf_watch_930_discipline.mp4",
    "hf_candlestick_momentum.mp4",
    "hf_nyse_manhattan_dawn.mp4",
    "hf_market_pulse_breakout.mp4",
    "hf_risk_discipline_desk.mp4",
    "hf_dual_screen_orderflow.mp4",
    "hf_nyse_atrium_gold.mp4",
    "hf_rain_penthouse_skyline.mp4",
    "hf_precision_chronometer_gears.mp4",
    "hf_liquidity_wave_obsidian.mp4",
    "hf_morning_desk_sunlight.mp4",
    "hf_morning_coffee_journal.mp4",
    "hf_bright_glass_trading_loft.mp4",
    "hf_ny_morning_blue_sky.mp4",
)


V9_FORMATS: tuple[str, str] = ("v9_faceless", "v9_avatar")

# Multi-word TTS tokens that must merge into single atomic caption tokens (never split!)
PROTECTED_ACRONYM_SEQUENCES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("S", "AND", "P", "FIVE", "HUNDRED"), "SPX"),
    (("S", "AND", "P", "500"), "SPX"),
    (("S", "P", "X"), "SPX"),
    (("U", "S", "THIRTY"), "US30"),
    (("U", "S", "30"), "US30"),
    (("US", "THIRTY"), "US30"),
    (("U", "S", "TREINTA"), "US30"),
    (("NAS", "ONE", "HUNDRED"), "NAS100"),
    (("NAS", "100"), "NAS100"),
    (("NAS", "CIEN"), "NAS100"),
    (("A", "T", "M"), "ATM"),
    (("V", "G"), "VG"),
    (("N", "Y"), "NY"),
    (("ONE", "PERCENT"), "1%"),
    (("1", "PERCENT"), "1%"),
    (("UNO", "POR", "CIENTO"), "1%"),
    (("1", "POR", "CIENTO"), "1%"),
    (("NINE", "THIRTY"), "9:30"),
    (("NUEVE", "Y", "TREINTA"), "9:30"),
    (("NUEVE", "TREINTA"), "9:30"),
    # Spanish phonetic spellings fed to es-MX-JorgeNeural (see
    # shorts_engine.phoneticize_spanish_tickers). Longest sequences first.
    (("AS", "P", "I", "IQU", "E", "S"), "SPX"),
    (("AS", "P", "I", "IQUE", "S"), "SPX"),
    (("ESE", "PE", "EQUIS"), "SPX"),
    (("ESE", "PE", "X"), "SPX"),
    (("ES", "PI", "EX"), "SPX"),
    (("ES", "PI", "EQUIS"), "SPX"),
    (("S", "P", "EQUIS"), "SPX"),
    (("ESEPEEQUIS",), "SPX"),
    (("U", "ESE", "TREINTA"), "US30"),
    (("U", "ESE", "30"), "US30"),
    (("UESE", "TREINTA"), "US30"),
    (("UESE", "30"), "US30"),
    (("U", "S", "TREINTA"), "US30"),
    (("NASDAQ", "CIEN"), "NAS100"),
    (("NASDAQ", "100"), "NAS100"),
    (("NASCIEN",), "NAS100"),
    (("A", "TE", "EME"), "ATM"),
    (("A", "T", "EME"), "ATM"),
    (("ATEEME",), "ATM"),
    (("VE", "GE"), "VG"),
    (("VEGE",), "VG"),
    (("1", "%"), "1%"),
)

POWER_WORDS_GOLD: frozenset[str] = frozenset({
    "STOP", "NEVER", "RISK", "1%", "MAX", "TRAP", "ALONE", "SPIKE", "OVERSIZE",
    "PROTECT", "CAPITAL", "9:30", "SOLO", "NUNCA", "RIESGO", "MÁXIMO", "MAXIMO",
    "TRAMPA", "PROTEGE", "DEJA", "BARREN",
})

POWER_WORDS_EMERALD: frozenset[str] = frozenset({
    "SPX", "NAS100", "US30", "ATM", "VG", "NY", "PAIRED", "PAIR", "ALIGNED",
    "ACCURACY", "PULLBACK", "CONFIRMATION", "CLEAN", "PLAYBOOK", "WINS",
    "EMPAREJA", "EMPAREJAS", "PRECISIÓN", "PRECISION", "RETROCESO",
    "CONFIRMACIÓN", "CONFIRMACION",
})

# Concrete "how to play better" teaching keyword weights for transcript scoring
V9_HIGHLIGHT_TOPICS: dict[str, tuple[tuple[str, float], ...]] = {
    "spx_pairing": (
        ("paired", 5.0), ("pair it", 5.0), ("spx", 3.5), ("s&p", 3.0),
        ("us30", 3.0), ("nas 100", 3.0), ("nas100", 3.0),
        ("higher accuracy", 4.5), ("by itself", 3.5), ("follow us30", 4.0),
        ("atm buy", 3.5), ("atm sell", 3.5), ("vg buy", 3.5), ("vg sell", 3.5),
    ),
    "atm_range_pullback": (
        ("atm", 3.6), ("bigger range", 4.8), ("wider range", 4.8),
        ("pullback", 4.5), ("watch for the pullback", 5.0),
        ("do not risk", 4.0), ("arm and a leg", 3.8), ("armor leg", 3.8),
        ("nas 100", 2.6), ("nas100", 2.6), ("sell", 2.0), ("buy", 2.0),
    ),
    "arrows_colors": (
        ("candle close", 5.0), ("wait for the candle", 4.6),
        ("never fight the arrow", 4.8), ("goldie", 4.2), ("normie", 3.8),
        ("purp", 4.2), ("god play", 4.6), ("white arrow", 3.6),
        ("arrow", 3.0), ("confirmation", 3.5),
    ),
    "risk_slice": (
        ("1%", 4.0), ("one percent", 4.0), ("3% max", 4.6),
        ("slices", 3.8), ("cut your lots", 4.4), ("risk", 2.8),
        ("stop loss", 3.6), ("blow", 3.0), ("account", 2.2),
    ),
    "exits": (
        ("yellow x", 5.0), ("red star", 5.0), ("mandatory exit", 4.6),
        ("exit on the close", 4.2), ("ten candles", 4.0), ("10 candles", 4.0),
        ("take profit", 3.5), ("target", 2.6),
    ),
    "open_930_plan": (
        ("9:30", 4.2), ("nine thirty", 4.2), ("market open", 4.0),
        ("new york open", 4.0), ("liquidity", 3.8), ("opening range", 4.0),
        ("trap", 3.6), ("wait", 2.0),
    ),
}

# 6-panel TradingView layout crop boxes (normalized fractions of 1920x1080)
# Avoids top/bottom OBS chrome, right-side QR code, and YouTube live chat overlay.
CHART_PANEL_BOXES: dict[str, tuple[float, float, float, float]] = {
    "spx_3m": (0.455, 0.375, 0.385, 0.225),       # Middle-right SPX 3m live ATM/VG setup
    "nas100_3m": (0.455, 0.600, 0.295, 0.205),    # Bottom-right NAS100 3m (left of live chat)
    "nas100_1m": (0.018, 0.600, 0.415, 0.205),    # Bottom-left NAS100 1m big candles
    "us30_3m": (0.455, 0.165, 0.385, 0.205),      # Top-right US30 3m arrows & TP levels
    "spx_1m": (0.018, 0.375, 0.415, 0.225),       # Middle-left SPX 1m arrows
    "paired_spx_nas": (0.455, 0.375, 0.305, 0.430),  # Stacked SPX 3m + NAS100 3m (no chat/QR)
    "full_clean": (0.048, 0.165, 0.785, 0.640),   # Clean TradingView chart area without QR/bar
}

TOPIC_DEFAULT_PANELS: dict[str, tuple[str, str]] = {
    "spx_pairing": ("paired_spx_nas", "spx_3m"),
    "atm_range_pullback": ("nas100_3m", "nas100_1m"),
    "arrows_colors": ("us30_3m", "spx_1m"),
    "risk_slice": ("paired_spx_nas", "us30_3m"),
    "exits": ("spx_3m", "nas100_3m"),
    "open_930_plan": ("nas100_1m", "spx_3m"),
}

# 12 genuinely distinct rotating hook archetypes (EN + ES)
HOOK_ARCHETYPES: tuple[dict[str, Any], ...] = (
    {
        "id": "mistake_callout",
        "label": "Mistake Callout",
        "preferred_broll": "hf_ny_open_wallstreet.mp4",
        "en": {
            "lines": [[{"t": "STOP TRADING"}], [{"t": "{asset} ALONE", "hl": True}]],
            "voice": "Stop trading {asset_spoken} alone. Coach Zuri's live chart shows why pairing it wins.",
        },
        "es": {
            "lines": [[{"t": "DEJA DE OPERAR"}], [{"t": "{asset} SOLO", "hl": True}]],
            "voice": "Deja de operar {asset_spoken} solo. La gráfica en vivo de Coach Zuri muestra por qué emparejarlo gana.",
        },
    },
    {
        "id": "myth_vs_reality",
        "label": "Myth vs. Reality",
        "preferred_broll": "hf_trader_charts_focus.mp4",
        "en": {
            "lines": [[{"t": "MOST TRADERS"}], [{"t": "MISS THIS SIGNAL", "hl": True}]],
            "voice": "Most beginners think one arrow on {asset_spoken} is enough. Watch what Coach Zuri actually checks before entering.",
        },
        "es": {
            "lines": [[{"t": "LA MAYORÍA"}], [{"t": "IGNORA ESTA SEÑAL", "hl": True}]],
            "voice": "La mayoría cree que basta una sola flecha en {asset_spoken}. Mira lo que Coach Zuri revisa antes de entrar.",
        },
    },
    {
        "id": "watch_this_candle",
        "label": "Watch This Candle",
        "preferred_broll": "hf_candlestick_momentum.mp4",
        "en": {
            "lines": [[{"t": "WATCH THIS"}], [{"t": "{asset} SETUP", "hl": True}]],
            "voice": "Watch how this {asset_spoken} setup formed in today's live class before you take your next nine thirty trade.",
        },
        "es": {
            "lines": [[{"t": "MIRA ESTA"}], [{"t": "JUGADA EN {asset}", "hl": True}]],
            "voice": "Mira cómo se formó esta jugada en {asset_spoken} en la clase de hoy antes de operar la apertura.",
        },
    },
    {
        "id": "open_930_trap",
        "label": "9:30 Trap Warning",
        "preferred_broll": "hf_watch_930_discipline.mp4",
        "en": {
            "lines": [[{"t": "THE 9:30 TRAP"}], [{"t": "ON {asset}", "hl": True}]],
            "voice": "The nine thirty trap on {asset_spoken} catches rushed traders every morning. Here is how Coach Zuri plays it clean.",
        },
        "es": {
            "lines": [[{"t": "LA TRAMPA 9:30"}], [{"t": "EN {asset}", "hl": True}]],
            "voice": "La trampa de las nueve y treinta en {asset_spoken} atrapa a los apurados cada mañana. Así la juega Coach Zuri.",
        },
    },
    {
        "id": "live_chart_quiz",
        "label": "Live Chart Quiz",
        "preferred_broll": "hf_trader_charts_focus.mp4",
        "en": {
            "lines": [[{"t": "SOLO ENTRY OR"}], [{"t": "PAIRED SETUP?", "hl": True}]],
            "voice": "Would you take this {asset_spoken} entry alone, or wait for confirmation on the second index? Coach Zuri breaks it down.",
        },
        "es": {
            "lines": [[{"t": "¿ENTRADA SOLA"}], [{"t": "O CONFIRMADA?", "hl": True}]],
            "voice": "¿Tomarías esta entrada en {asset_spoken} sola o esperarías confirmación en el segundo índice? Coach Zuri lo explica.",
        },
    },
    {
        "id": "contrarian_rule",
        "label": "Contrarian Rule",
        "preferred_broll": "hf_ny_open_wallstreet.mp4",
        "en": {
            "lines": [[{"t": "FAST ENTRIES"}], [{"t": "LOSE ACCURACY", "hl": True}]],
            "voice": "The cleanest {asset_spoken} play is rarely the fastest click. Look at the confirmation rule from today's live session.",
        },
        "es": {
            "lines": [[{"t": "ENTRAR RÁPIDO"}], [{"t": "RESTA PRECISIÓN", "hl": True}]],
            "voice": "La mejor jugada en {asset_spoken} casi nunca es la más rápida. Mira la regla de confirmación de la clase de hoy.",
        },
    },
    {
        "id": "risk_math_check",
        "label": "Risk Math Check",
        "preferred_broll": "hf_watch_930_discipline.mp4",
        "en": {
            "lines": [[{"t": "WIDER RANGE ="}], [{"t": "SMALLER RISK", "hl": True}]],
            "voice": "A wider A T M range can wipe out a whole week if you oversize. Here is the risk rule Coach Zuri taught live.",
        },
        "es": {
            "lines": [[{"t": "RANGO AMPLIO ="}], [{"t": "MENOR RIESGO", "hl": True}]],
            "voice": "Un rango amplio de A T M te borra la semana si sobreloteas. Esta es la regla de riesgo que explicó Coach Zuri.",
        },
    },
    {
        "id": "patience_trigger",
        "label": "Patience Trigger",
        "preferred_broll": "hf_watch_930_discipline.mp4",
        "en": {
            "lines": [[{"t": "WAIT FOR THE"}], [{"t": "PULLBACK FIRST", "hl": True}]],
            "voice": "Pause before chasing the first spike on {asset_spoken}. Watch the exact pullback trigger Coach Zuri called live.",
        },
        "es": {
            "lines": [[{"t": "ESPERA EL"}], [{"t": "RETROCESO PRIMERO", "hl": True}]],
            "voice": "Frena antes de perseguir el primer impulso en {asset_spoken}. Mira el retroceso exacto que marcó Coach Zuri en vivo.",
        },
    },
    {
        "id": "stop_loss_anatomy",
        "label": "Stop-Loss Anatomy",
        "preferred_broll": "hf_candlestick_momentum.mp4",
        "en": {
            "lines": [[{"t": "WHY STOPS GET"}], [{"t": "SWEPT AT 9:30", "hl": True}]],
            "voice": "Here is why impatient stops get swept on {asset_spoken} at the open, and how to read the live structure instead.",
        },
        "es": {
            "lines": [[{"t": "POR QUÉ BARREN"}], [{"t": "TU STOP A LAS 9:30", "hl": True}]],
            "voice": "Por esto barren los stops impacientes en {asset_spoken} en la apertura, y así lees la estructura real.",
        },
    },
    {
        "id": "before_after_play",
        "label": "Before vs. After Play",
        "preferred_broll": "hf_trader_charts_focus.mp4",
        "en": {
            "lines": [[{"t": "SOLO GUESSING VS"}], [{"t": "PAIRED PRECISION", "hl": True}]],
            "voice": "Trading {asset_spoken} solo is guessing which index leads. Pairing it with U S thirty or Nas one hundred changes the odds.",
        },
        "es": {
            "lines": [[{"t": "ADIVINAR SOLO VS"}], [{"t": "PRECISIÓN EN PAREJA", "hl": True}]],
            "voice": "Operar {asset_spoken} solo es adivinar qué índice manda. Emparejarlo con U S treinta o Nas cien cambia la precisión.",
        },
    },
    {
        "id": "pro_habit",
        "label": "Pro Habit",
        "preferred_broll": "hf_ny_open_wallstreet.mp4",
        "en": {
            "lines": [[{"t": "ONE PRO HABIT"}], [{"t": "FROM LIVE CLASS", "hl": True}]],
            "voice": "Watch one simple habit Coach Zuri uses on live {asset_spoken} charts that keeps his accuracy sharp at the open.",
        },
        "es": {
            "lines": [[{"t": "UN HÁBITO PRO"}], [{"t": "DE LA CLASE EN VIVO", "hl": True}]],
            "voice": "Mira un hábito sencillo que usa Coach Zuri en la gráfica en vivo de {asset_spoken} para operar con claridad.",
        },
    },
    {
        "id": "rapid_breakdown",
        "label": "Rapid Breakdown",
        "preferred_broll": "hf_candlestick_momentum.mp4",
        "en": {
            "lines": [[{"t": "LIVE CLASS"}], [{"t": "IN 40 SECONDS", "hl": True}]],
            "voice": "Two concrete lessons from Coach Zuri's live {asset_spoken} session, broken down on the real chart in forty seconds.",
        },
        "es": {
            "lines": [[{"t": "CLASE EN VIVO"}], [{"t": "EN 40 SEGUNDOS", "hl": True}]],
            "voice": "Dos lecciones concretas de la clase en vivo de Coach Zuri en {asset_spoken}, directo en la gráfica en cuarenta segundos.",
        },
    },
)



# ---------------------------------------------------------------------------
# v10 Anti-Demonetization Engine: 10 Rotating YouTube Title Formats (EN + ES),
# Topic-Level Cooldown, and Honesty & Finance Compliance Validator
# ---------------------------------------------------------------------------

TOPIC_LABELS: dict[str, dict[str, str]] = {
    "spx_pairing": {
        "en": "Pairing SPX With NAS100 Confirmation",
        "es": "Emparejar SPX con Confirmación de NAS100",
    },
    "atm_range_pullback": {
        "en": "Waiting for the ATM Pullback",
        "es": "Esperar el Retroceso en Señal ATM",
    },
    "arrows_colors": {
        "en": "Waiting for the Candle Close on Arrows",
        "es": "Esperar el Cierre de Vela en Flechas",
    },
    "risk_slice": {
        "en": "The 1% Risk Slice Discipline",
        "es": "Disciplina de Riesgo al 1% por Jugada",
    },
    "exits": {
        "en": "Clean Exit Rules on Live Charts",
        "es": "Reglas Claras de Salida en Vivo",
    },
    "open_930_plan": {
        "en": "Navigating the 9:30 NY Open Liquidity",
        "es": "Leer la Liquidez de la Apertura 9:30",
    },
}

TITLE_FORMATS_EN: tuple[dict[str, str], ...] = (
    {"id": "direct_mistake", "template": "Why Trading {asset} Alone Hurts Your Entries"},
    {"id": "question_hook", "template": "Still Taking {asset} Without NAS100 Confirmation?"},
    {"id": "playbook_ep", "template": "NY Open Playbook #{ep}: {lesson}"},
    {"id": "rule_breakdown", "template": "The 1% Risk + Pullback Rule on {asset}"},
    {"id": "live_chart_note", "template": "Live Chart Breakdown: {lesson}"},
    {"id": "contrast_vs", "template": "{asset} Solo vs Paired Signals at 9:30 AM"},
    {"id": "timing_lesson", "template": "9:30 AM {asset} Trap: Wait for the Pullback"},
    {"id": "compact_tip", "template": "{lesson} ({asset} Live Session)"},
    {"id": "execution_habit", "template": "How Disciplined Traders Filter {asset} Setups"},
    {"id": "checklist_frame", "template": "2-Step {asset} Pre-Entry Checklist"},
)

TITLE_FORMATS_ES: tuple[dict[str, str], ...] = (
    {"id": "direct_mistake", "template": "Por Qué Operar {asset} Solo Afecta Tus Entradas"},
    {"id": "question_hook", "template": "¿Sigues Entrando en {asset} Sin Confirmación?"},
    {"id": "playbook_ep", "template": "Guía Apertura 9:30 #{ep}: {lesson}"},
    {"id": "rule_breakdown", "template": "Regla del 1% y Retroceso en {asset}"},
    {"id": "live_chart_note", "template": "Análisis en Vivo: {lesson}"},
    {"id": "contrast_vs", "template": "{asset} Solo vs Señales Emparejadas a las 9:30"},
    {"id": "timing_lesson", "template": "Trampa de las 9:30 en {asset}: Espera el Retroceso"},
    {"id": "compact_tip", "template": "{lesson} (Clase en Vivo {asset})"},
    {"id": "execution_habit", "template": "Cómo Filtrar Mejor Tus Entradas en {asset}"},
    {"id": "checklist_frame", "template": "Filtro de 2 Pasos Antes de Entrar en {asset}"},
)

FINANCE_HYPE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("guaranteed_profit", re.compile(r"\b(guaranteed?|garantizad[oa]s?|ganancias?\s+seguras?)\b", re.IGNORECASE)),
    ("hundred_percent_win", re.compile(r"\b(100\s*%\s*(win|wins|accurate|accuracy|efectiv[oa]|segur[oa])|never\s+lose|nunca\s+pierd[ae]s)\b", re.IGNORECASE)),
    ("get_rich_hype", re.compile(r"\b(get\s+rich|hazte\s+rico|easy\s+money|dinero\s+f[aá]cil|free\s+money|millionaire\s+overnight|millonario\s+r[aá]pido)\b", re.IGNORECASE)),
    ("account_doubling", re.compile(r"\b(double\s+your\s+account|duplica\s+tu\s+cuenta|10x\s+your\s+money|secret\s+hack|truco\s+secreto)\b", re.IGNORECASE)),
    ("risk_free_claim", re.compile(r"\b(risk[-\s]?free|zero\s+risk|sin\s+riesgo|cero\s+riesgo)\b", re.IGNORECASE)),
)


def validate_honest_finance_copy(text: str, lang: str = "en") -> tuple[bool, list[str]]:
    """Automated honesty & finance compliance check: reject profit guarantees & hype clickbait."""
    blob = str(text or "")
    violations: list[str] = []
    for label, pat in FINANCE_HYPE_PATTERNS:
        m = pat.search(blob)
        if m:
            violations.append(f"{label}:{m.group(0)}")
    return (len(violations) == 0, violations)


def select_title_format(
    lang: str,
    seed: str,
    ledger: dict[str, Any] | None = None,
    window: int = 8,
) -> dict[str, str]:
    """Select one of 10 distinct title formats avoiding recent / back-to-back repeats."""
    formats = TITLE_FORMATS_EN if lang == "en" else TITLE_FORMATS_ES
    used = list((ledger or {}).get("used_title_formats") or [])
    recent = set(used[-min(window, len(formats) - 1):]) if used else set()
    last_id = used[-1] if used else None
    pool = [f for f in formats if f["id"] not in recent]
    if not pool:
        pool = [f for f in formats if f["id"] != last_id] or list(formats)
    return pool[_stable_idx(seed, len(pool), salt=f"v10-title-{lang}")]


def render_youtube_title(
    lang: str,
    *,
    asset: str = "SPX",
    topic: str = "spx_pairing",
    episode_number: int = 1,
    seed: str = "",
    ledger: dict[str, Any] | None = None,
    format_override: str | None = None,
) -> tuple[str, str]:
    """Render a varied, honest, non-repetitive YouTube Short title (no repetitive suffix)."""
    lang_key = "en" if lang == "en" else "es"
    formats = TITLE_FORMATS_EN if lang_key == "en" else TITLE_FORMATS_ES
    chosen = None
    if format_override:
        chosen = next((f for f in formats if f["id"] == format_override), None)
    if chosen is None:
        chosen = select_title_format(lang_key, seed or f"{topic}|{asset}|{episode_number}", ledger=ledger)
    lesson = (TOPIC_LABELS.get(topic) or TOPIC_LABELS["spx_pairing"])[lang_key]
    ep_str = f"{max(1, int(episode_number)):02d}"
    title = chosen["template"].format(
        asset=(asset or "SPX").upper(),
        lesson=lesson,
        ep=ep_str,
    ).strip()
    ok, violations = validate_honest_finance_copy(title, lang_key)
    if not ok:
        raise ValueError(f"Unsafe finance title copy ({violations}): {title}")
    return title[:100], chosen["id"]


def topic_in_cooldown(
    topic: str,
    ledger: dict[str, Any] | None = None,
    cooldown_runs: int = 3,
) -> bool:
    """Return True if topic appeared in the most recent cooldown_runs entries."""
    if cooldown_runs <= 0 or not topic:
        return False
    used = list((ledger or {}).get("used_topics") or [])
    if not used:
        return False
    recent = used[-cooldown_runs:]
    return topic in recent


def select_fresh_topic_candidate(
    candidates: list[dict[str, Any]],
    ledger: dict[str, Any] | None = None,
    cooldown_runs: int = 3,
) -> dict[str, Any] | None:
    """Prefer the highest-scoring highlight whose topic is outside the cooldown window."""
    if not candidates:
        return None
    fresh = [c for c in candidates if not topic_in_cooldown(str(c.get("topic") or ""), ledger, cooldown_runs)]
    if fresh:
        return fresh[0]
    return candidates[0]


def load_ledger(path: Path | None = None) -> dict[str, Any]:
    target = Path(path or DEFAULT_LEDGER_PATH)
    if not target.exists():
        return {
            "version": 9,
            "used_segments": [],
            "used_hooks": [],
            "used_hook_visuals": [],
            "used_brolls": [],
            "used_title_formats": [],
            "used_topics": [],
            "used_speaking_hooks": {},
            "last_format": "",
            "episode_number": 0,
        }
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("invalid ledger")
    except Exception:
        return {
            "version": 9,
            "used_segments": [],
            "used_hooks": [],
            "used_hook_visuals": [],
            "used_brolls": [],
            "used_title_formats": [],
            "used_topics": [],
            "used_speaking_hooks": {},
            "last_format": "",
            "episode_number": 0,
        }
    for k in ("used_segments", "used_hooks", "used_hook_visuals", "used_brolls", "used_title_formats", "used_topics"):
        if not isinstance(data.get(k), list):
            data[k] = []
    data.setdefault("version", 9)
    data.setdefault("last_format", "")
    if not isinstance(data.get("used_speaking_hooks"), dict):
        data["used_speaking_hooks"] = {}
    try:
        data["episode_number"] = int(data.get("episode_number") or 0)
    except Exception:
        data["episode_number"] = 0
    return data


def save_ledger(ledger: dict[str, Any], path: Path | None = None) -> Path:
    target = Path(path or DEFAULT_LEDGER_PATH)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Keep rolling history bounded
    trimmed = {
        "version": 9,
        "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "used_segments": list(ledger.get("used_segments") or [])[-120:],
        "used_hooks": list(ledger.get("used_hooks") or [])[-36:],
        "used_hook_visuals": list(ledger.get("used_hook_visuals") or [])[-24:],
        "used_brolls": list(ledger.get("used_brolls") or [])[-48:],
        "used_title_formats": list(ledger.get("used_title_formats") or [])[-30:],
        "used_topics": list(ledger.get("used_topics") or [])[-24:],
        "last_format": str(ledger.get("last_format") or ""),
        "episode_number": int(ledger.get("episode_number") or 0),
    }
    speaking = ledger.get("used_speaking_hooks")
    if isinstance(speaking, dict) and speaking:
        trimmed["used_speaking_hooks"] = {
            str(channel): [str(name) for name in list(names or [])][-24:]
            for channel, names in speaking.items()
            if isinstance(names, list)
        }
    # Preserve the post-live 1/day guard (posted_shorts: {"es": "YYYY-MM-DD", ...}).
    if isinstance(ledger.get("posted_shorts"), dict) and ledger.get("posted_shorts"):
        trimmed["posted_shorts"] = dict(ledger["posted_shorts"])
    # Preserve Phase 2 growth keys so the Sunday optimizer is not wiped on the next Short.
    if isinstance(ledger.get("uploaded_shorts"), list) and ledger.get("uploaded_shorts"):
        trimmed["uploaded_shorts"] = list(ledger["uploaded_shorts"])[-80:]
    if isinstance(ledger.get("hook_weights"), dict) and ledger.get("hook_weights"):
        trimmed["hook_weights"] = dict(ledger["hook_weights"])
    for weight_key in ("format_weights", "clip_weights", "shirt_weights"):
        if isinstance(ledger.get(weight_key), dict) and ledger.get(weight_key):
            trimmed[weight_key] = dict(ledger[weight_key])
    if ledger.get("hook_optimizer_updated_at"):
        trimmed["hook_optimizer_updated_at"] = ledger.get("hook_optimizer_updated_at")
    target.write_text(json.dumps(trimmed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target




def select_v9_format(
    format_mode: str = "auto",
    ledger: dict[str, Any] | None = None,
) -> str:
    """1-and-1 alternation between faceless editorial v9 and Andres avatar hybrid v9."""
    mode = (format_mode or "auto").strip().lower()
    if mode in ("faceless", "v9_faceless"):
        return "v9_faceless"
    if mode in ("avatar", "v9_avatar"):
        return "v9_avatar"
    last = str((ledger or {}).get("last_format") or "").strip().lower()
    return "v9_avatar" if last == "v9_faceless" else "v9_faceless"


def next_episode_number(ledger: dict[str, Any] | None = None) -> int:
    try:
        return max(1, int((ledger or {}).get("episode_number") or 0) + 1)
    except Exception:
        return 1


def series_tag(lang: str, episode_number: int = 1) -> str:
    ep = max(1, int(episode_number))
    if lang == "en":
        return f"NY OPEN PLAYBOOK · #{ep:02d}"
    return f"APERTURA NY · #{ep:02d}"


def _clean_token(tok: str) -> tuple[str, str]:
    """Return (UPPER_CORE, trailing_punct) for acronym matching."""
    m = re.match(r"^([^.!?,;:]*?)([.!?,;:]*)$", (tok or "").strip())
    if not m:
        return (tok or "").strip().upper(), ""
    return m.group(1).upper(), m.group(2)


def normalize_caption_words(
    words: list[tuple[float, float, str]],
) -> list[tuple[float, float, str]]:
    """Merge multi-word spoken acronyms (SPX, NAS100, US30, ATM, VG, NY, 1%, 9:30)
    into single atomic caption tokens so they NEVER split across words or screens."""
    if not words:
        return []
    cleaned = [_clean_token(w) for _, _, w in words]
    out: list[tuple[float, float, str]] = []
    i = 0
    n = len(words)
    while i < n:
        matched = False
        for seq, replacement in PROTECTED_ACRONYM_SEQUENCES:
            k = len(seq)
            if i + k <= n:
                cores = tuple(cleaned[i + j][0] for j in range(k))
                if cores == seq:
                    # Only prevent match if an interior token had hard sentence punctuation
                    interior_hard = any(cleaned[i + j][1] in (".", "!", "?") for j in range(k - 1))
                    if not interior_hard:
                        s0 = float(words[i][0])
                        e1 = float(words[i + k - 1][1])
                        punct = cleaned[i + k - 1][1]
                        out.append((s0, e1, replacement + punct))
                        i += k
                        matched = True
                        break
        if not matched:
            s, e, raw = words[i]
            core, punct = cleaned[i]
            # Normalize standalone "S&P" or "SPX" etc.
            if core in ("S&P", "S&P500"):
                out.append((float(s), float(e), "SPX" + punct))
            else:
                out.append((float(s), float(e), raw))
            i += 1
    return out


def classify_power_word(word: str) -> str | None:
    """Return 'gold', 'emerald', or None for colored karaoke trigger-word styling."""
    core, _ = _clean_token(word)
    core = core.strip("'\"()[]-")
    if core in POWER_WORDS_GOLD:
        return "gold"
    if core in POWER_WORDS_EMERALD:
        return "emerald"
    return None


def _stable_idx(seed: str, n: int, salt: str = "") -> int:
    if n <= 1:
        return 0
    digest = hashlib.sha256(f"{seed}|{salt}".encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % n


def select_hook_archetype(
    seed: str,
    ledger: dict[str, Any] | None = None,
    override_id: str | None = None,
    window: int = 10,
) -> dict[str, Any]:
    """Pick a hook archetype avoiding recent repeats (never back-to-back)."""
    if override_id:
        for h in HOOK_ARCHETYPES:
            if h["id"] == override_id:
                return h
    used = list((ledger or {}).get("used_hooks") or [])
    recent = set(used[-min(window, len(HOOK_ARCHETYPES) - 1):]) if used else set()
    last_id = used[-1] if used else None
    pool = [h for h in HOOK_ARCHETYPES if h["id"] not in recent]
    if not pool:
        pool = [h for h in HOOK_ARCHETYPES if h["id"] != last_id] or list(HOOK_ARCHETYPES)
    return pool[_stable_idx(seed, len(pool), salt="v9-hook")]


def render_hook_copy(
    archetype: dict[str, Any],
    lang: str,
    asset: str = "SPX",
) -> dict[str, Any]:
    lang_key = "en" if lang == "en" else "es"
    spec = archetype[lang_key]
    asset_up = asset.upper()
    spoken_map_en = {"SPX": "S P X", "US30": "U S thirty", "NAS100": "Nas one hundred"}
    spoken_map_es = {"SPX": "S P X", "US30": "U S treinta", "NAS100": "Nas cien"}
    asset_spoken = (spoken_map_en if lang_key == "en" else spoken_map_es).get(asset_up, asset_up)
    lines = []
    for row in spec["lines"]:
        new_row = []
        for run in row:
            item = dict(run)
            item["t"] = item["t"].format(asset=asset_up)
            new_row.append(item)
        lines.append(new_row)
    return {
        "hook_id": archetype["id"],
        "hook_label": archetype["label"],
        "preferred_broll": archetype.get("preferred_broll") or HF_BROLL_NAMES[0],
        "lines": lines,
        "voice_text": spec["voice"].format(asset=asset_up, asset_spoken=asset_spoken),
        "font_size": 84 if lang_key == "en" else 88,
    }


def list_higgsfield_brolls(extra_dirs: list[Path] | None = None) -> list[Path]:
    dirs = [HF_BROLL_DIR, Path("/workspace/v9-assets/broll_higgsfield")]
    if extra_dirs:
        dirs = list(extra_dirs) + dirs
    seen: dict[str, Path] = {}
    for folder in dirs:
        if not folder.exists():
            continue
        for name in HF_BROLL_NAMES:
            p = folder / name
            if name not in seen and p.exists() and p.stat().st_size > 10_000:
                seen[name] = p
        for p in sorted(folder.glob("hf_*.mp4")):
            if p.name not in seen and p.stat().st_size > 10_000:
                seen[p.name] = p
    return list(seen.values())


def pick_non_repeating_brolls(
    pool: list[Path],
    count: int,
    seed: str,
    ledger: dict[str, Any] | None = None,
    ledger_key: str = "used_brolls",
    exclude_names: set[str] | None = None,
    preferred_first: str | None = None,
) -> list[Path]:
    """Select distinct B-roll clips avoiding back-to-back repeats from the ledger."""
    exclude = set(exclude_names or set())
    avail = [p for p in pool if p.name not in exclude]
    if not avail:
        avail = list(pool)
    if not avail or count <= 0:
        return []
    used = list((ledger or {}).get(ledger_key) or [])
    last_used = set(used[-min(2, max(1, len(avail) - 1)):]) if used else set()
    fresh = [p for p in avail if p.name not in last_used]
    ordered: list[Path] = []
    if preferred_first:
        pref = next((p for p in fresh if p.name == preferred_first), None)
        if pref is None and not last_used:
            pref = next((p for p in avail if p.name == preferred_first), None)
        if pref is not None:
            ordered.append(pref)
    rem_fresh = [p for p in fresh if p not in ordered]
    if rem_fresh:
        start = _stable_idx(seed, len(rem_fresh), salt=f"v9-{ledger_key}")
        ordered.extend(rem_fresh[start:] + rem_fresh[:start])
    rem_rest = [p for p in avail if p not in ordered]
    if rem_rest:
        start = _stable_idx(seed, len(rem_rest), salt=f"v9-{ledger_key}-rest")
        ordered.extend(rem_rest[start:] + rem_rest[:start])
    return ordered[:count]


def _vtt_ts_seconds(ts: str) -> float:
    parts = [float(x) for x in str(ts).strip().split(":")]
    while len(parts) < 3:
        parts.insert(0, 0.0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def deduplicate_vtt_cues(vtt_text: str) -> list[dict[str, Any]]:
    """Parse VTT text while stripping rolling YouTube auto-caption duplicates."""
    blocks = re.split(r"\n\s*\n", vtt_text or "")
    entries: list[dict[str, Any]] = []
    prev_line = ""
    for block in blocks:
        m = re.search(
            r"(\d{2}:\d{2}:\d{2}\.\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}\.\d{3})",
            block,
        )
        if not m:
            continue
        start = _vtt_ts_seconds(m.group(1))
        end = _vtt_ts_seconds(m.group(2))
        raw_lines = [
            re.sub(r"<[^>]+>", "", ln).strip()
            for ln in block.splitlines()[1:]
            if "-->" not in ln and ln.strip()
        ]
        for ln in raw_lines:
            clean = re.sub(r"\s+", " ", ln).strip()
            if clean and clean != prev_line and not prev_line.endswith(clean):
                entries.append({"start": start, "end": end, "text": clean})
                prev_line = clean
    return entries


def segment_already_used(
    video_id: str,
    start_s: float,
    end_s: float,
    ledger: dict[str, Any] | None = None,
    overlap_margin_s: float = 20.0,
) -> bool:
    for seg in (ledger or {}).get("used_segments") or []:
        if seg.get("video_id") != video_id:
            continue
        s0 = float(seg.get("start_s", 0.0)) - overlap_margin_s
        e0 = float(seg.get("end_s", 0.0)) + overlap_margin_s
        if start_s <= e0 and end_s >= s0:
            return True
    return False


def score_highlight_windows(
    cues: list[dict[str, Any]],
    video_id: str = "",
    ledger: dict[str, Any] | None = None,
    window_s: float = 45.0,
    step_s: float = 15.0,
    min_gap_s: float = 75.0,
    max_results: int = 5,
    topic_cooldown: int = 3,
) -> list[dict[str, Any]]:
    """Score sliding windows for concrete 'how to play better' teaching highlights."""
    if not cues:
        return []
    dur = max(float(c["end"]) for c in cues)
    if dur < 30.0:
        return []
    start_lo = min(60.0, max(0.0, dur * 0.05))
    candidates: list[dict[str, Any]] = []
    t = start_lo
    while t + window_s <= dur + 5.0:
        w_end = min(dur, t + window_s)
        text = " ".join(c["text"] for c in cues if float(c["start"]) >= t and float(c["start"]) <= w_end)
        low = text.lower()
        if len(low) >= 40:
            best_topic = "open_930_plan"
            best_topic_score = 0.0
            total_score = 0.0
            hits: list[str] = []
            for topic, kws in V9_HIGHLIGHT_TOPICS.items():
                t_score = 0.0
                for kw, weight in kws:
                    cnt = low.count(kw)
                    if cnt:
                        t_score += min(cnt, 3) * weight
                        hits.append(kw)
                if t_score > best_topic_score:
                    best_topic_score = t_score
                    best_topic = topic
                total_score += t_score * 0.35
            final_score = round(best_topic_score + total_score, 2)
            if final_score >= 6.0 and not segment_already_used(video_id, t, w_end, ledger):
                asset = "SPX" if ("spx" in low or "s&p" in low) else ("NAS100" if ("nas" in low) else "US30")
                candidates.append({
                    "video_id": video_id,
                    "start_s": round(t, 1),
                    "end_s": round(w_end, 1),
                    "topic": best_topic,
                    "asset": asset,
                    "score": final_score,
                    "hits": sorted(set(hits))[:8],
                    "text": text,
                })
        t += step_s
    candidates.sort(
        key=lambda x: (
            0 if topic_in_cooldown(str(x.get("topic") or ""), ledger, topic_cooldown) else 1,
            x["score"],
        ),
        reverse=True,
    )
    picked: list[dict[str, Any]] = []
    for cand in candidates:
        if all(abs(cand["start_s"] - p["start_s"]) >= min_gap_s for p in picked):
            picked.append(cand)
        if len(picked) >= max_results:
            break
    return picked


def record_run_in_ledger(
    ledger: dict[str, Any],
    *,
    video_id: str,
    segments: list[tuple[float, float, str]],
    hook_id: str,
    hook_visual: str,
    broll_names: list[str],
    date_str: str | None = None,
    format_used: str | None = None,
    episode_number: int | None = None,
    title_format_id: str | None = None,
    topic: str | None = None,
) -> dict[str, Any]:
    day = date_str or dt.date.today().isoformat()
    out = {
        "version": 10,
        "used_segments": list(ledger.get("used_segments") or []),
        "used_hooks": list(ledger.get("used_hooks") or []),
        "used_hook_visuals": list(ledger.get("used_hook_visuals") or []),
        "used_brolls": list(ledger.get("used_brolls") or []),
        "used_title_formats": list(ledger.get("used_title_formats") or []),
        "used_topics": list(ledger.get("used_topics") or []),
        "last_format": format_used if format_used in V9_FORMATS else str(ledger.get("last_format") or ""),
        "episode_number": int(episode_number) if episode_number is not None else int(ledger.get("episode_number") or 0) + 1,
    }
    speaking = ledger.get("used_speaking_hooks")
    if isinstance(speaking, dict) and speaking:
        out["used_speaking_hooks"] = {
            str(channel): list(names or [])
            for channel, names in speaking.items()
            if isinstance(names, list)
        }
    if isinstance(ledger.get("posted_shorts"), dict) and ledger.get("posted_shorts"):
        out["posted_shorts"] = dict(ledger["posted_shorts"])
    if isinstance(ledger.get("uploaded_shorts"), list) and ledger.get("uploaded_shorts"):
        out["uploaded_shorts"] = list(ledger["uploaded_shorts"])
    if isinstance(ledger.get("hook_weights"), dict) and ledger.get("hook_weights"):
        out["hook_weights"] = dict(ledger["hook_weights"])
    for weight_key in ("format_weights", "clip_weights", "shirt_weights"):
        if isinstance(ledger.get(weight_key), dict) and ledger.get(weight_key):
            out[weight_key] = dict(ledger[weight_key])
    for s, e, topic in segments:
        out["used_segments"].append({
            "video_id": video_id,
            "start_s": round(float(s), 1),
            "end_s": round(float(e), 1),
            "topic": topic,
            "date": day,
        })
    if hook_id:
        out["used_hooks"].append(hook_id)
    if hook_visual:
        out["used_hook_visuals"].append(hook_visual)
    for b in broll_names:
        if b:
            out["used_brolls"].append(b)
    if title_format_id:
        out["used_title_formats"].append(title_format_id)
    resolved_topic = topic or (segments[0][2] if segments else "")
    if resolved_topic:
        out["used_topics"].append(resolved_topic)
    return out


def panel_crop_box(width: int, height: int, panel: str = "paired_spx_nas") -> tuple[int, int, int, int]:
    """Compute even-pixel (left, top, crop_w, crop_h) for a specific chart panel."""
    fx, fy, fw, fh = CHART_PANEL_BOXES.get(panel) or CHART_PANEL_BOXES["paired_spx_nas"]
    left = max(0, int(round(width * fx)) // 2 * 2)
    top = max(0, int(round(height * fy)) // 2 * 2)
    cw = max(64, int(round(width * fw)) // 2 * 2)
    ch = max(64, int(round(height * fh)) // 2 * 2)
    cw = min(cw, width - left)
    ch = min(ch, height - top)
    return left, top, (cw // 2) * 2, (ch // 2) * 2


def render_zoomed_panel_clip(
    src: Path,
    dest: Path,
    panel: str = "paired_spx_nas",
    out_w: int = 1080,
    out_h: int = 1280,
    duration: float | None = None,
    ss: float = 0.0,
    fps: int = 30,
    ken_burns_zoom: float = 1.10,
) -> Path:
    """Crop cleanly to an active TradingView chart panel and scale sharp for vertical video."""
    info = clip_sync.probe_video(src)
    w, h = info["width"] or 1920, info["height"] or 1080
    left, top, cw, ch = panel_crop_box(w, h, panel)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Fit chart cleanly to fill the target vertical frame with crisp lanczos upscale,
    # subtle smooth Ken Burns punch-in (1.00x -> ken_burns_zoom), and unsharp clarity
    dur_kb = max(float(duration or 10.0), 1.0)
    z_delta = max(0.0, float(ken_burns_zoom) - 1.0)
    if z_delta > 0.005:
        kb_filter = (
            f"scale=w='trunc({out_w}*(1+{z_delta:.4f}*min(t/{dur_kb:.3f},1))/2)*2':"
            f"h='trunc({out_h}*(1+{z_delta:.4f}*min(t/{dur_kb:.3f},1))/2)*2':"
            f"eval=frame:flags=lanczos,"
            f"crop={out_w}:{out_h}:'(iw-{out_w})/2':'(ih-{out_h})/2',"
        )
    else:
        kb_filter = ""
    vf = (
        f"crop={cw}:{ch}:{left}:{top},"
        f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={out_w}:{out_h},"
        f"fps={fps},"
        f"{kb_filter}"
        f"eq=gamma=1.20:contrast=1.14:saturation=1.26,"
        f"unsharp=5:5:1.10:5:5:0.0,"
        f"setsar=1,format=yuv420p"
    )
    cmd = [
        clip_sync.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
    ]
    if ss > 0:
        cmd.extend(["-ss", f"{ss:.3f}"])
    cmd.extend(["-i", str(src), "-an", "-vf", vf,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
                "-r", str(fps), "-pix_fmt", "yuv420p"])
    if duration:
        cmd.extend(["-t", f"{float(duration):.3f}"])
    cmd.append(str(dest))
    proc = subprocess.run(cmd, timeout=120, capture_output=True, text=True)
    if proc.returncode != 0 or not dest.exists() or dest.stat().st_size < 1000:
        raise RuntimeError(f"render_zoomed_panel_clip failed: {(proc.stderr or '')[-400:]}")
    return dest


def discover_latest_class_video(
    channel_handle: str = "@vectorgames_",
    min_duration_s: float = 120.0,
) -> dict[str, Any] | None:
    """Find the latest substantive class/live stream from @vectorgames_ via yt-dlp."""
    cmd_prefix = clip_sync.ytdlp_cmd()
    if not cmd_prefix:
        return None
    for tab in ("streams", "videos"):
        url = f"https://www.youtube.com/{channel_handle}/{tab}"
        proc = subprocess.run(
            [*cmd_prefix, "--flat-playlist", "--playlist-end", "10",
             "--print", "%(id)s\t%(duration)s\t%(title)s", url],
            timeout=45, capture_output=True, text=True,
        )
        if proc.returncode != 0:
            continue
        for line in (proc.stdout or "").splitlines():
            parts = line.split("\t", 2)
            if len(parts) < 3:
                continue
            vid, dur_raw, title = parts[0].strip(), parts[1].strip(), parts[2].strip()
            try:
                dur = float(dur_raw)
            except Exception:
                dur = 0.0
            if vid and dur >= min_duration_s:
                return {
                    "video_id": vid,
                    "title": title,
                    "duration": dur,
                    "url": f"https://www.youtube.com/watch?v={vid}",
                    "tab": tab,
                }
    return None
