#!/usr/bin/env python3
"""OpusClip-Style Multi-Clip Engine for Mercado 930 (Spanish) Shorts.

Automatically scans a full Coach Zuri YouTube live session (@vectorgames_,
UC5XXALyV0HwtjbGwiDtuGGA), discovers 3 to 9 non-overlapping viral-potential
live-trading moments (40-55s each, strictly <60s), scores & ranks them by
transcript (hook, teachable idea, sentence boundaries, energy, live chart
action), rejects sales/promo/Q&A chatter and dark/empty chart crops, ensures
strictly unique clip-specific lessons & hooks across the batch, and renders
an energetic, varied, binge-worthy Spanish Short series:

  - Rank #1 ("Parte 1/N"): Full host_zuri_clip format — Andres lip-synced
    intro (semantically matched to Zuri's actual words in that clip, excluding
    hair/rim-glow flagged avatars) + real Coach Zuri stacked live TradingView
    charts with punch-in zooms + animated Andres reaction PiP + word-by-word
    Spanish captions with keyword color emphasis + progress bar + subtle
    synthetic SFX + Andres lip-synced CTA outro.
  - Ranks #2..N ("Parte 2/N" .. "Parte N/N"): zuri_pip_series format — NO
    spoken intro (zero intro repetition, zero new Higgsfield credits), opens
    immediately on Coach Zuri's first-second hook with animated hook banner,
    rotating visual template, punch-in zooms, animated Andres reaction PiP,
    word-by-word Spanish captions, progress bar, subtle SFX, and full
    readable next-part teaser + "Solo educativo." + "en el perfil" CTA.

Zero generic B-roll. Zero new Higgsfield generations. Never publishes anything.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import audio_fx as afx  # noqa: E402
import conversion_upgrade as cu  # noqa: E402
import zuri_live_clipper as zlc  # noqa: E402

W = 1080
H = 1920
FPS = 30

DEFAULT_MIN_CLIPS = 3
DEFAULT_MAX_CLIPS = 9
DEFAULT_MIN_DUR_S = 40.0
DEFAULT_MAX_DUR_S = 53.0
STRICT_MAX_SHORT_S = 59.0
MIN_GAP_BETWEEN_CLIPS_S = 15.0

# Visual chart-activity thresholds (TradingView dark-theme panels)
MIN_CHART_BRIGHT_RATIO = 0.010
MIN_CHART_EDGE_ENERGY = 1.40

# ---------------------------------------------------------------------------
# 5 Rotating Visual Templates (anti-repetition across clips in the same batch)
# ---------------------------------------------------------------------------
VISUAL_TEMPLATES: tuple[dict[str, Any], ...] = (
    {
        "id": "obsidian_emerald",
        "label": "Obsidian Emerald",
        "header_bg": (7, 9, 14, 246),
        "accent_rgb": (52, 211, 153),
        "secondary_rgb": (255, 224, 71),
        "pill_fill": (12, 28, 24, 242),
        "pill_border": (52, 211, 153, 235),
        "pill_text": (236, 253, 245, 255),
        "headline_top": (255, 224, 71, 255),
        "headline_bot": (248, 250, 252, 255),
        "divider_bg": (9, 14, 18, 250),
        "divider_line": (52, 211, 153, 230),
        "progress_hex": "0x34D399",
        "ass_primary": "&H00FFFFFF",
        "ass_active": "&H0047E0FF",
        "ass_power": "&H0099D334",
        "ass_outline": "&H00120B08",
        "hook_bg": (7, 24, 19, 238),
        "hook_border": (52, 211, 153, 245),
        "teaser_bg": (9, 18, 24, 242),
        "teaser_border": (255, 224, 71, 240),
    },
    {
        "id": "midnight_gold",
        "label": "Midnight Gold",
        "header_bg": (10, 14, 26, 246),
        "accent_rgb": (245, 197, 66),
        "secondary_rgb": (56, 189, 248),
        "pill_fill": (28, 22, 10, 242),
        "pill_border": (245, 197, 66, 235),
        "pill_text": (254, 249, 195, 255),
        "headline_top": (245, 197, 66, 255),
        "headline_bot": (241, 245, 249, 255),
        "divider_bg": (14, 16, 24, 250),
        "divider_line": (245, 197, 66, 230),
        "progress_hex": "0xF5C542",
        "ass_primary": "&H00F5F9FE",
        "ass_active": "&H0042C5F5",
        "ass_power": "&H00F8BD38",
        "ass_outline": "&H00140E08",
        "hook_bg": (26, 20, 8, 240),
        "hook_border": (245, 197, 66, 245),
        "teaser_bg": (12, 18, 30, 242),
        "teaser_border": (245, 197, 66, 240),
    },
    {
        "id": "crimson_pulse",
        "label": "Crimson Pulse",
        "header_bg": (16, 10, 14, 246),
        "accent_rgb": (251, 146, 60),
        "secondary_rgb": (52, 211, 153),
        "pill_fill": (34, 16, 12, 242),
        "pill_border": (251, 146, 60, 235),
        "pill_text": (255, 237, 213, 255),
        "headline_top": (251, 146, 60, 255),
        "headline_bot": (250, 250, 250, 255),
        "divider_bg": (18, 12, 16, 250),
        "divider_line": (251, 146, 60, 230),
        "progress_hex": "0xFB923C",
        "ass_primary": "&H00FFFFFF",
        "ass_active": "&H003C92FB",
        "ass_power": "&H0081B910",
        "ass_outline": "&H00120A10",
        "hook_bg": (32, 14, 10, 240),
        "hook_border": (251, 146, 60, 245),
        "teaser_bg": (20, 12, 18, 242),
        "teaser_border": (251, 146, 60, 240),
    },
    {
        "id": "cyber_cyan",
        "label": "Cyber Cyan",
        "header_bg": (7, 16, 26, 246),
        "accent_rgb": (56, 189, 248),
        "secondary_rgb": (250, 204, 21),
        "pill_fill": (8, 26, 40, 242),
        "pill_border": (56, 189, 248, 235),
        "pill_text": (224, 242, 254, 255),
        "headline_top": (56, 189, 248, 255),
        "headline_bot": (248, 250, 252, 255),
        "divider_bg": (8, 18, 28, 250),
        "divider_line": (56, 189, 248, 230),
        "progress_hex": "0x38BDF8",
        "ass_primary": "&H00FEF8F0",
        "ass_active": "&H00F8BD38",
        "ass_power": "&H0015CCFA",
        "ass_outline": "&H00180F07",
        "hook_bg": (8, 24, 38, 240),
        "hook_border": (56, 189, 248, 245),
        "teaser_bg": (8, 20, 32, 242),
        "teaser_border": (56, 189, 248, 240),
    },
    {
        "id": "royal_amber",
        "label": "Royal Amber",
        "header_bg": (14, 10, 20, 246),
        "accent_rgb": (251, 191, 36),
        "secondary_rgb": (110, 231, 183),
        "pill_fill": (30, 20, 10, 242),
        "pill_border": (251, 191, 36, 235),
        "pill_text": (254, 243, 199, 255),
        "headline_top": (251, 191, 36, 255),
        "headline_bot": (245, 243, 255, 255),
        "divider_bg": (16, 12, 22, 250),
        "divider_line": (251, 191, 36, 230),
        "progress_hex": "0xFBBF24",
        "ass_primary": "&H00FFFFFF",
        "ass_active": "&H0024BFFB",
        "ass_power": "&H00B7E76E",
        "ass_outline": "&H00160A12",
        "hook_bg": (28, 18, 8, 240),
        "hook_border": (251, 191, 36, 245),
        "teaser_bg": (16, 12, 26, 242),
        "teaser_border": (110, 231, 183, 240),
    },
)

# ---------------------------------------------------------------------------
# 12 Clip-Specific Live-Trading Concepts (strictly unique per batch;
# every hook is a complete question/contradiction idea that matches its lesson)
# ---------------------------------------------------------------------------
CLIP_CONCEPT_LIBRARY: tuple[dict[str, Any], ...] = (
    {
        "rule_id": "low_volume_stay_demo",
        "intro_category": "discipline",
        "patterns": (
            r"\b(?:be\s+on\s+demo|stay\s+on\s+demo|volume\s+is\s+(?:horrible|terrible|dead|low)|squeeze\s+is\s+wild)\b",
            r"\b(?:demo|not\s+worth\s+it|volume|squeeze)\b",
        ),
        "min_matches": 2,
        "hook_es": "¿OPERAR SIN VOLUMEN? QUÉDATE EN DEMO",
        "rule_card": "REGLA: Cuando el volumen está muerto, practica en demo y no arriesgues capital real.",
        "apply_tomorrow": "Cómo aplicarlo mañana: revisa el volumen antes de abrir; sin liquidez, solo demo.",
    },
    {
        "rule_id": "three_assets_open_sync",
        "intro_category": "confirmation",
        "patterns": (
            r"\b(?:three\s+assets|15\s+seconds\s+to\s+market\s+open|wait\s+for\s+market\s+open)\b",
            r"\b(?:us\s*30|nas\s*100|spx)\b",
        ),
        "min_matches": 2,
        "hook_es": "¿UN SOLO GRÁFICO A LAS 9:30? ERROR",
        "rule_card": "REGLA: Vigila US30, NAS100 y SPX juntos en la apertura para confirmar dirección.",
        "apply_tomorrow": "Cómo aplicarlo mañana: abre los tres índices antes de las 9:30 y busca alineación.",
    },
    {
        "rule_id": "tiny_range_refuse_trade",
        "intro_category": "discipline",
        "patterns": (
            r"\b(?:range\s+is\s+(?:way\s+)?too\s+small|too\s+small|don't\s+feel\s+comfortable\s+calling|can't\s+confidently\s+call)\b",
            r"\b(?:zone|drop|range|comfortable|low\s+right\s+now)\b",
        ),
        "min_matches": 2,
        "hook_es": "¿RANGO MUY PEQUEÑO? NO FUERCES ENTRADA",
        "rule_card": "REGLA: Si el rango está comprimido, espera una zona real y nunca fuerces el clic.",
        "apply_tomorrow": "Cómo aplicarlo mañana: mide el rango antes de entrar; sin espacio, no se opera.",
    },
    {
        "rule_id": "tight_range_protect_capital",
        "intro_category": "risk_control",
        "patterns": (
            r"\b(?:protecting\s+my\s+capital|do\s+not\s+treat\s+it\s+like\s+normal|scalp\s+quick\s+in\s+and\s+out|quick\s+in\s+and\s+out)\b",
            r"\b(?:capital|range|pips|account|scalp|risk)\b",
        ),
        "min_matches": 2,
        "hook_es": "¿DÍA LENTO? NO LO OPERES COMO NORMAL",
        "rule_card": "REGLA: En días sin rango normal, toma entradas cortas y protege tu capital primero.",
        "apply_tomorrow": "Cómo aplicarlo mañana: ajusta tu objetivo al rango real del día y cierra a tiempo.",
    },
    {
        "rule_id": "pass_setup_even_if_hits_tp",
        "intro_category": "discipline",
        "patterns": (
            r"\b(?:hit\s+tp|hits\s+tp|hit\s+take\s+profit)\b",
            r"\b(?:don't\s+feel\s+comfortable|not\s+worth\s+it|cool|patient|discipline)\b",
        ),
        "min_matches": 2,
        "hook_es": "¿SE DIO LA SEÑAL Y NO ENTRASTE? BIEN",
        "rule_card": "REGLA: Respetar tu criterio vale más que perseguir una señal dudosa por impulso.",
        "apply_tomorrow": "Cómo aplicarlo mañana: evalúa tu disciplina al decidir, no solo si el precio se movió.",
    },
    {
        "rule_id": "spx_nas_confirmation_pair",
        "intro_category": "confirmation",
        "patterns": (
            r"\b(?:pair\w*|another\s+index|both|together|confirm\w*)\b",
            r"\b(?:spx|nas\s*100|us\s*30)\b",
        ),
        "min_matches": 2,
        "hook_es": "¿POR QUÉ UN SOLO ÍNDICE TE ENGAÑA?",
        "rule_card": "REGLA: Empareja SPX con NAS100 o US30 en la misma dirección antes de entrar.",
        "apply_tomorrow": "Cómo aplicarlo mañana: confirma alineación entre dos índices antes del clic.",
    },
    {
        "rule_id": "wait_candle_timer_close",
        "intro_category": "discipline",
        "patterns": (
            r"\b(?:timer|paint\w*|candle\s+close|wait\s+for\s+the\s+close|two\s+minutes)\b",
            r"\b(?:wait\w*|candle|confirm\w*|entry|close)\b",
        ),
        "min_matches": 2,
        "hook_es": "¿ENTRAS ANTES DEL CIERRE DE VELA?",
        "rule_card": "REGLA: Espera a que termine el reloj y cierre la vela antes de decidir.",
        "apply_tomorrow": "Cómo aplicarlo mañana: deja cerrar la vela completa para evitar señales falsas.",
    },
    {
        "rule_id": "pullback_retest_patience",
        "intro_category": "confirmation",
        "patterns": (
            r"\b(?:pullback|retest|chase|chasing|first\s+candle)\b",
            r"\b(?:wait\w*|zone|level|entry|candle|break\w*)\b",
        ),
        "min_matches": 2,
        "hook_es": "NO PERSIGAS LA VELA: ESPERA RETROCESO",
        "rule_card": "REGLA: Deja pasar el impulso inicial y entra solo tras un retroceso limpio.",
        "apply_tomorrow": "Cómo aplicarlo mañana: marca tu zona y espera el retroceso antes de operar.",
    },
    {
        "rule_id": "risk_one_percent_sizing",
        "intro_category": "risk_control",
        "patterns": (
            r"\b(?:1\s*%|one\s+percent)\b",
            r"\b(?:risk\w*|account|stop|protect\w*|capital|lot\s*size)\b",
        ),
        "min_matches": 2,
        "hook_es": "¿ARRIESGAS MÁS DEL 1% POR ENTRADA?",
        "rule_card": "REGLA: Limita tu riesgo al 1% y define tu stop antes de abrir cualquier posición.",
        "apply_tomorrow": "Cómo aplicarlo mañana: calcula tu lote al 1% antes de tocar el botón.",
    },
    {
        "rule_id": "stop_loss_zone_placement",
        "intro_category": "risk_control",
        "patterns": (
            r"\b(?:stop\s*loss|arm\s+(?:or|and)\s+a?\s*leg|lot\s*size|sizing|pullback\s+box)\b",
            r"\b(?:stop|risk\w*|pullback|account|protect\w*|average|box)\b",
        ),
        "min_matches": 2,
        "hook_es": "¿DÓNDE PONES TU STOP ANTES DE ENTRAR?",
        "rule_card": "REGLA: Ubica tu stop técnico en la zona de retroceso antes de abrir la operación.",
        "apply_tomorrow": "Cómo aplicarlo mañana: define tu stop en el retroceso promedio antes del clic.",
    },
    {
        "rule_id": "avoid_overtrading_greed",
        "intro_category": "discipline",
        "patterns": (
            r"\b(?:overtrad\w*|revenge|greed|blow\w*\s+(?:your\s+)?account|ruthless)\b",
            r"\b(?:account|market|discipline|money|plan)\b",
        ),
        "min_matches": 2,
        "hook_es": "EL ERROR QUE DEVUELVE TUS GANANCIAS",
        "rule_card": "REGLA: Cierra la pantalla tras cumplir tu plan; operar de más vacía tu cuenta.",
        "apply_tomorrow": "Cómo aplicarlo mañana: fija un límite diario de operaciones y respétalo siempre.",
    },
    {
        "rule_id": "breakout_structure_levels",
        "intro_category": "confirmation",
        "patterns": (
            r"\b(?:breakout|liquidity|support|resistance|structure|previous\s+(?:high|low))\b",
            r"\b(?:level|zone|candle|chart|high|low|break\w*)\b",
        ),
        "min_matches": 2,
        "hook_es": "¿RUPTURA REAL O TRAMPA EN EL NIVEL?",
        "rule_card": "REGLA: Identifica liquidez y niveles clave antes de reaccionar a una ruptura.",
        "apply_tomorrow": "Cómo aplicarlo mañana: traza máximos y mínimos clave antes de la apertura.",
    },
    {
        "rule_id": "discipline_follow_plan",
        "intro_category": "discipline",
        "patterns": (
            r"\b(?:discipline|patience|follow\s+what|stick\s+to\s+your\s+plan|rules)\b",
            r"\b(?:trade|trading|market|account|setup|signal)\b",
        ),
        "min_matches": 2,
        "hook_es": "SIN DISCIPLINA NINGÚN SISTEMA SALVA",
        "rule_card": "REGLA: Sigue el proceso paso a paso y opera únicamente configuraciones claras.",
        "apply_tomorrow": "Cómo aplicarlo mañana: revisa tu lista de confirmación antes de cada entrada.",
    },
)

# ---------------------------------------------------------------------------
# Scoring & Rejection Patterns
# ---------------------------------------------------------------------------
_HOOK_CONTRADICTION_RE = re.compile(
    r"\b(?:don't|dont|do\s+not|stop|never|wrong|most\s+(?:people|traders)|everybody|nobody|instead|quit|forget|problem\s+is|mistake|trap|not\s+worth\s+it|can't\s+confidently|too\s+small|too\s+bad)\b",
    re.IGNORECASE,
)
_HOOK_QUESTION_RE = re.compile(
    r"(?:\?|\b(?:why|what\s+(?:happens|if|is)|how\s+(?:do|to|many)|do\s+you\s+(?:see|know|think)|you\s+know\s+why|can\s+you)\b)",
    re.IGNORECASE,
)
_HOOK_SURPRISE_RE = re.compile(
    r"\b(?:listen|watch\s+this|look\s+at|right\s+here|right\s+now|pay\s+attention|truth|ruthless|blow\w*|blown|secret|crazy|real\s+reason|this\s+is\s+why|here's\s+the|horrible|wild|let\s+me\s+show\s+you|15\s+seconds)\b",
    re.IGNORECASE,
)
_TEACHABLE_CONCEPT_RE = re.compile(
    r"\b(?:confirm\w*|pair\w*|patience|wait\w*|timer|pullback|retest|breakout|structure|trend|risk|stop\s*loss|lot\s*size|1%|one\s+percent|disciplin\w*|protect\w*|capital|surviv\w*|account|demo|rule|plan|setup|zone|level|momentum|volume|squeeze|candle|close|entry|exit|target|tp|scalp|pips|profit|loss|greed|revenge|overtrad\w*|fomo|psycholog\w*|range|atm|spread|liquidity)\b",
    re.IGNORECASE,
)
_CAUSE_EFFECT_RE = re.compile(
    r"\b(?:because|that's\s+why|so\s+that|if\s+you|when\s+you|the\s+reason|means\s+that|before\s+you|until\s+you|otherwise|that\s+way|so\s+if)\b",
    re.IGNORECASE,
)
_ENERGY_WORDS_RE = re.compile(
    r"\b(?:boom|clean|exact\w*|huge|massive|beautiful|gorgeous|snipe|ruthless|crazy|wild|horrible|insane|locked|focus|never|always|every\s+single|ten\s+times|10x|zero|discipline|respect|destroy|crush|fast|sharp|straight|watch|look)\b",
    re.IGNORECASE,
)
_CHART_ACTION_RE = re.compile(
    r"\b(?:spx|nas\s*100|nasdaq|us\s*30|dow|es|nq|chart|candle|candles|arrow|arrows|green|red|blue|buy|sell|long|short|high|low|level|zone|break\w*|pullback|retest|timer|paint\w*|1\s*minute|3\s*minute|one\s+minute|three\s+minute|atm|vg|vector|entry|stop|target|tp|pips|wick|body|support|resistance|liquidity|volume|squeeze|range|market\s+open)\b",
    re.IGNORECASE,
)

# Strictly reject sales/promo pitches, Q&A housekeeping, holiday chat, and off-topic banter
_SALES_PROMO_QA_RE = re.compile(
    r"\b(?:"
    r"purchase|link\s+to\s+purchase|buy\s+the\s+system|discount|promo\s*code|coupon|membership|"
    r"privates|trailer\s+for\s+the|head\s+over\s+to\s+the\s+.*website|get\s+yours\s+and|"
    r"more\s+time\s+for\s+the\s+(?:sell|sale)|gave\s+y'all\s+over\s+a\s+month|"
    r"what\s+broker\s+do\s+you|go\s+into\s+the\s+discord|drop\s+it\s+into\s+the\s+chat|"
    r"what's\s+your\s+thought\s+on\s+apple|new\s+year|merry\s+christmas|happy\s+holidays|"
    r"meet\s+back\s+after|see\s+you\s+guys\s+back\s+after|"
    r"good\s+morning|how\s+is\s+everyone|drop\s+a\s+\d|hit\s+the\s+like|smash\s+the\s+like|"
    r"subscribe|sound\s+check|can\s+you\s+hear\s+me|let\s+me\s+check|testing\s+one|"
    r"welcome\s+in|shout\s*out|what's\s+up\s+guys|"
    r"thailand|phuket|flight|passport|bags|gucci\s+belt|baby\s+daddies|"
    r"xbox|pok[eé]mon|playstation|ps5|nintendo|call\s+of\s+duty|fortnite|minecraft|anime|netflix|airport|"
    r"three\s+steps\s+please|do\s+the\s+freaking\s+three\s+steps"
    r")\b",
    re.IGNORECASE,
)

# Extra check specifically on the opening 5 seconds (reject sales/promo/chat-question openings)
_BAD_OPENING_RE = re.compile(
    r"\b(?:get\s+yours|can\s+we\s+have\s+more\s+time|you\s+said|can\s+i\s+have\s+link|what\s+indicator\s+works|here's\s+the\s+trailer|head\s+over\s+to|go\s+to\s+the\s+website)\b",
    re.IGNORECASE,
)

_BAD_START_WORDS = frozenset({
    "and", "but", "so", "or", "because", "um", "uh", "yeah", "yep",
    "like", "right", "well", "then", "also", "too", "either", "neither",
})
_BAD_END_WORDS = frozenset({
    "and", "but", "so", "or", "to", "of", "in", "on", "at", "for", "with",
    "the", "a", "an", "if", "that", "which", "who", "when", "where", "because",
    "into", "from", "about", "like", "just", "really", "very", "gonna", "wanna",
})

_ES_POWER_WORDS = frozenset({
    "CONFIRMACIÓN", "CONFIRMA", "PACIENCIA", "ESPERA", "ESPERAR", "RIESGO",
    "STOP", "NUNCA", "SIEMPRE", "SPX", "SPX500", "NAS100", "US30", "1%", "VG",
    "ATM", "ENTRADA", "SALIDA", "ERROR", "DISCIPLINA", "CUENTA", "MERCADO",
    "RETROCESO", "RUPTURA", "VELA", "VELAS", "GRÁFICO", "REGLA", "RELOJ",
    "PROTEGE", "PRECIO", "TRAMPA", "CONTROL", "FOCO", "CAPITAL", "ZONA",
    "NIVEL", "SEÑAL", "SEÑALES", "CLAVE", "EXACTO", "LIMPIO", "VOLUMEN", "DEMO", "RANGO",
})

_ES_LEAK_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bstop\s+loss\b", re.IGNORECASE), "stop"),
    (re.compile(r"\bday\s+trading\b", re.IGNORECASE), "operativa intradía"),
    (re.compile(r"\btrading\b", re.IGNORECASE), "operativa"),
    (re.compile(r"\btraders\b", re.IGNORECASE), "operadores"),
    (re.compile(r"\btrader\b", re.IGNORECASE), "operador"),
    (re.compile(r"\btrades\b", re.IGNORECASE), "operaciones"),
    (re.compile(r"\btrade\b", re.IGNORECASE), "operación"),
    (re.compile(r"\bpullbacks?\b", re.IGNORECASE), "retroceso"),
    (re.compile(r"\bbreakouts?\b", re.IGNORECASE), "ruptura"),
    (re.compile(r"\bretests?\b", re.IGNORECASE), "retesteo"),
    (re.compile(r"\bcharts?\b", re.IGNORECASE), "gráfico"),
    (re.compile(r"\bcandles?\b", re.IGNORECASE), "vela"),
    (re.compile(r"\bentries\b", re.IGNORECASE), "entradas"),
    (re.compile(r"\bentry\b", re.IGNORECASE), "entrada"),
    (re.compile(r"\btargets?\b", re.IGNORECASE), "objetivo"),
    (re.compile(r"\btimers?\b", re.IGNORECASE), "reloj"),
    (re.compile(r"\bmarket\b", re.IGNORECASE), "mercado"),
    (re.compile(r"\bsetups?\b", re.IGNORECASE), "configuración"),
    (re.compile(r"\bpatterns?\b", re.IGNORECASE), "patrón"),
    (re.compile(r"\bscalping\b", re.IGNORECASE), "operativa rápida"),
    (re.compile(r"\bscalp\b", re.IGNORECASE), "operación rápida"),
    (re.compile(r"\blive\b", re.IGNORECASE), "en vivo"),
    (re.compile(r"\bstream\b", re.IGNORECASE), "transmisión"),
    (re.compile(r"\bcoach\b", re.IGNORECASE), "Zuri"),
    (re.compile(r"\bwatch\b", re.IGNORECASE), "mira"),
    (re.compile(r"\bwait\b", re.IGNORECASE), "espera"),
    (re.compile(r"\bbuy\b", re.IGNORECASE), "compra"),
    (re.compile(r"\bsell\b", re.IGNORECASE), "venta"),
    (re.compile(r"\bshort\b", re.IGNORECASE), "venta"),
    (re.compile(r"\blong\b", re.IGNORECASE), "compra"),
    (re.compile(r"\bwin\s*rate\b", re.IGNORECASE), "precisión"),
    (re.compile(r"\bprofit\b", re.IGNORECASE), "ganancia"),
    (re.compile(r"\bloss\b", re.IGNORECASE), "pérdida"),
    (re.compile(r"\baccount\b", re.IGNORECASE), "cuenta"),
    (re.compile(r"\bconfirmation\b", re.IGNORECASE), "confirmación"),
    (re.compile(r"\bconfirm\b", re.IGNORECASE), "confirma"),
    (re.compile(r"\ben\s+bio\b", re.IGNORECASE), "en el perfil"),
    (re.compile(r"\bin\s+bio\b", re.IGNORECASE), "en el perfil"),
    (re.compile(r"\bbio\b", re.IGNORECASE), "perfil"),
    (re.compile(r"\blink\b", re.IGNORECASE), "enlace"),
    (re.compile(r"\bclick\b", re.IGNORECASE), "clic"),
    (re.compile(r"\bcheck\b", re.IGNORECASE), "revisa"),
    (re.compile(r"\bguys\b", re.IGNORECASE), "equipo"),
    (re.compile(r"\bbro\b", re.IGNORECASE), "amigo"),
    (re.compile(r"\bboom\b", re.IGNORECASE), "exacto"),
    (re.compile(r"\bsnipe\b", re.IGNORECASE), "precisión"),
    (re.compile(r"\bchat\b", re.IGNORECASE), "sala"),
    (re.compile(r"\brule\b", re.IGNORECASE), "regla"),
    (re.compile(r"\brisk\b", re.IGNORECASE), "riesgo"),
    (re.compile(r"\bdemo\b", re.IGNORECASE), "cuenta demo"),
    (re.compile(r"\bhigh\b", re.IGNORECASE), "máximo"),
    (re.compile(r"\blow\b", re.IGNORECASE), "mínimo"),
    (re.compile(r"\bgreen\b", re.IGNORECASE), "verde"),
    (re.compile(r"\bred\b", re.IGNORECASE), "roja"),
    (re.compile(r"\bblue\b", re.IGNORECASE), "azul"),
    (re.compile(r"\bthe\b", re.IGNORECASE), "el"),
    (re.compile(r"\band\b", re.IGNORECASE), "y"),
    (re.compile(r"\byou\b", re.IGNORECASE), "tú"),
    (re.compile(r"\bthis\b", re.IGNORECASE), "esto"),
    (re.compile(r"\bthat\b", re.IGNORECASE), "eso"),
    (re.compile(r"\bwith\b", re.IGNORECASE), "con"),
    (re.compile(r"\bfor\b", re.IGNORECASE), "para"),
    (re.compile(r"\bfrom\b", re.IGNORECASE), "desde"),
    (re.compile(r"\bjust\b", re.IGNORECASE), "solo"),
    (re.compile(r"\bdon't\b", re.IGNORECASE), "no"),
    (re.compile(r"\bnever\b", re.IGNORECASE), "nunca"),
    (re.compile(r"\bstop\b", re.IGNORECASE), "para"),
    (re.compile(r"\bnext\b", re.IGNORECASE), "siguiente"),
    (re.compile(r"\bfree\b", re.IGNORECASE), "gratis"),
    (re.compile(r"\bnow\b", re.IGNORECASE), "ahora"),
    (re.compile(r"\bhere\b", re.IGNORECASE), "aquí"),
    (re.compile(r"\bwhich\b", re.IGNORECASE), "cuál"),
    (re.compile(r"\bwhat\b", re.IGNORECASE), "qué"),
    (re.compile(r"\bwhere\b", re.IGNORECASE), "dónde"),
    (re.compile(r"\bwhen\b", re.IGNORECASE), "cuando"),
    (re.compile(r"\bwho\b", re.IGNORECASE), "quién"),
    (re.compile(r"\bhow\b", re.IGNORECASE), "cómo"),
    (re.compile(r"\bwhy\b", re.IGNORECASE), "por qué"),
    (re.compile(r"\bwebsite\b", re.IGNORECASE), "sitio web"),
    (re.compile(r"\bprivates\b", re.IGNORECASE), "sesiones privadas"),
    (re.compile(r"\bguild\b", re.IGNORECASE), "equipo"),
    (re.compile(r"\bquest\b", re.IGNORECASE), "meta"),
    (re.compile(r"\braid\b", re.IGNORECASE), "sesión"),
    (re.compile(r"\bgremio\b", re.IGNORECASE), "equipo"),
)

# ---------------------------------------------------------------------------
# 1. VTT Fetching & Word-Level Parsing
# ---------------------------------------------------------------------------
_VTT_TS_RE = re.compile(r"(\d{2}):(\d{2}):(\d{2})\.(\d{3})")
_INLINE_TAG_RE = re.compile(r"<(\d{2}:\d{2}:\d{2}\.\d{3})><c>(.*?)</c>")
_ANY_TAG_RE = re.compile(r"<[^>]+>")
_NOISE_TAG_RE = re.compile(r"\[[^\]]+\]", re.IGNORECASE)


def _ts_to_sec(ts: str) -> float:
    m = _VTT_TS_RE.match(ts.strip())
    if not m:
        return 0.0
    hh, mm, ss, ms = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
    return hh * 3600.0 + mm * 60.0 + ss + ms / 1000.0


def fetch_session_vtt(video_id: str, cache_dir: Path) -> Path | None:
    """Download English auto-captions VTT for a Coach Zuri YouTube live session."""
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    expected = cache_dir / f"{video_id}.en.vtt"
    if expected.is_file() and expected.stat().st_size > 256:
        return expected

    ytdlp = zlc._ytdlp_cmd()
    if not ytdlp:
        return None
    url = f"https://www.youtube.com/watch?v={video_id}"
    out_tpl = str(cache_dir / "%(id)s.%(ext)s")
    cmd = [
        *ytdlp,
        "--no-warnings",
        "--skip-download",
        "--write-auto-sub",
        "--write-sub",
        "--sub-lang",
        "en",
        "--sub-format",
        "vtt",
        "-o",
        out_tpl,
        url,
    ]
    try:
        subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=90)
    except Exception:
        return None
    if expected.is_file() and expected.stat().st_size > 256:
        return expected
    for cand in sorted(cache_dir.glob(f"{video_id}*.vtt")):
        if cand.stat().st_size > 256:
            return cand
    return None


def parse_youtube_vtt_words(vtt_path: Path) -> list[dict[str, Any]]:
    """Parse YouTube rolling VTT into deduplicated word-level timestamps."""
    raw = html.unescape(Path(vtt_path).read_text(encoding="utf-8", errors="ignore")).replace(">>", " ")
    blocks = re.split(r"\r?\n\r?\n+", raw)
    words: list[dict[str, Any]] = []
    seen_time_word: set[tuple[int, str]] = set()

    for blk in blocks:
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        if not lines:
            continue
        ts_idx = -1
        for i, ln in enumerate(lines):
            if "-->" in ln:
                ts_idx = i
                break
        if ts_idx < 0:
            continue
        parts = lines[ts_idx].split("-->")
        cue_start = _ts_to_sec(parts[0].strip().split()[0])
        cue_end = _ts_to_sec(parts[1].strip().split()[0])
        if cue_end - cue_start <= 0.02:
            continue

        body_lines = lines[ts_idx + 1 :]
        if not body_lines:
            continue

        tagged_lines = [ln for ln in body_lines if "<c>" in ln]
        if tagged_lines:
            for ln in tagged_lines:
                first_tag = re.search(r"<\d{2}:\d{2}:\d{2}\.\d{3}>", ln)
                tokens: list[tuple[float, str]] = []
                if first_tag:
                    lead = _ANY_TAG_RE.sub("", ln[: first_tag.start()]).strip()
                    if lead:
                        for tok in lead.split():
                            tokens.append((cue_start, tok))
                for m in _INLINE_TAG_RE.finditer(ln):
                    t_s = _ts_to_sec(m.group(1))
                    txt = _ANY_TAG_RE.sub("", m.group(2)).strip()
                    for tok in txt.split():
                        tokens.append((t_s, tok))
                for idx_t, (t_s, tok) in enumerate(tokens):
                    if _NOISE_TAG_RE.search(tok):
                        continue
                    clean_tok = tok.strip()
                    if not clean_tok:
                        continue
                    next_t = tokens[idx_t + 1][0] if idx_t + 1 < len(tokens) else min(cue_end, t_s + 0.35)
                    end_t = max(t_s + 0.06, min(next_t, t_s + 0.85))
                    key = (int(round(t_s * 10)), clean_tok.lower())
                    if key in seen_time_word:
                        continue
                    seen_time_word.add(key)
                    words.append({"start": round(t_s, 3), "end": round(end_t, 3), "word": clean_tok})
        else:
            plain = " ".join(_ANY_TAG_RE.sub("", ln) for ln in body_lines).strip()
            plain = _NOISE_TAG_RE.sub("", plain).strip()
            toks = [t for t in plain.split() if t]
            if not toks:
                continue
            step = max(0.08, (cue_end - cue_start) / len(toks))
            for idx_t, tok in enumerate(toks):
                t_s = cue_start + idx_t * step
                end_t = min(cue_end, t_s + step)
                key = (int(round(t_s * 10)), tok.lower())
                if key in seen_time_word:
                    continue
                seen_time_word.add(key)
                words.append({"start": round(t_s, 3), "end": round(end_t, 3), "word": tok})

    words.sort(key=lambda w: (w["start"], w["end"]))
    return words


def segment_into_sentences(
    words: list[dict[str, Any]],
    *,
    pause_split_s: float = 0.65,
) -> list[dict[str, Any]]:
    """Group word timings into clean sentences/utterances for boundary-safe clipping."""
    if not words:
        return []
    sentences: list[dict[str, Any]] = []
    buf: list[dict[str, Any]] = []

    def _flush() -> None:
        nonlocal buf
        if not buf:
            return
        text = " ".join(w["word"] for w in buf).strip()
        if text:
            sentences.append({
                "start": float(buf[0]["start"]),
                "end": float(buf[-1]["end"]),
                "text": text,
                "words": list(buf),
            })
        buf = []

    for i, w in enumerate(words):
        if buf:
            gap = float(w["start"]) - float(buf[-1]["end"])
            if gap >= pause_split_s:
                _flush()
        buf.append(w)
        tok = str(w["word"]).strip()
        if tok.endswith((".", "?", "!")) and len(buf) >= 3:
            _flush()
        elif len(buf) >= 24:
            if i + 1 < len(words) and (float(words[i + 1]["start"]) - float(w["end"])) >= 0.28:
                _flush()

    _flush()
    return sentences


# ---------------------------------------------------------------------------
# 2. Specific Concept/Lesson Classification, Scoring & Unique Selection
# ---------------------------------------------------------------------------
def _clean_word_alpha(word: str) -> str:
    return re.sub(r"[^a-zA-Z0-9%']+", "", word).lower()


def classify_clip_concept(text_en: str) -> dict[str, str] | None:
    """Match a clip transcript to its most specific grounded trading concept, hook, and lesson."""
    raw = (text_en or "").strip()
    if not raw:
        return None
    best: tuple[int, int, dict[str, Any]] | None = None
    for priority_idx, spec in enumerate(CLIP_CONCEPT_LIBRARY):
        matched_groups = 0
        total_hits = 0
        for pat in spec["patterns"]:
            hits = re.findall(pat, raw, flags=re.IGNORECASE)
            if hits:
                matched_groups += 1
                total_hits += len(hits)
        if matched_groups >= int(spec.get("min_matches", 2)):
            # Prefer more specific concepts (earlier in library) with higher hit count
            rank_key = (matched_groups * 10 + min(10, total_hits), -priority_idx)
            if best is None or rank_key > (best[0], best[1]):
                best = (rank_key[0], rank_key[1], spec)
    if best is None:
        return None
    spec = best[2]
    return {
        "rule_id": spec["rule_id"],
        "intro_category": spec["intro_category"],
        "hook_es": spec["hook_es"],
        "rule_card": spec["rule_card"],
        "apply_tomorrow": spec["apply_tomorrow"],
    }


def score_candidate_window(
    sentences: list[dict[str, Any]],
    start_idx: int,
    end_idx: int,
) -> dict[str, Any]:
    """Score a contiguous sentence window on 5 transparent viral-potential axes (0-100)."""
    window_sents = sentences[start_idx : end_idx + 1]
    all_words = [w for s in window_sents for w in s["words"]]
    start_s = float(window_sents[0]["start"])
    end_s = float(window_sents[-1]["end"])
    dur_s = max(0.1, end_s - start_s)
    full_text = " ".join(s["text"] for s in window_sents).strip()

    wps = len(all_words) / dur_s
    # Strictly reject sales/promo pitches, Q&A housekeeping, holiday chatter, or dead air
    if _SALES_PROMO_QA_RE.search(full_text) or wps < 1.15:
        return {
            "total": 0.0,
            "rejected_reason": "sales_promo_qa_or_low_speech_density",
            "breakdown": {"hook": 0, "teachable": 0, "boundary": 0, "energy": 0, "chart": 0},
        }

    opening_5s = " ".join(w["word"] for w in all_words if float(w["start"]) <= start_s + 5.0)
    if _BAD_OPENING_RE.search(opening_5s):
        return {
            "total": 0.0,
            "rejected_reason": "sales_or_qa_opening",
            "breakdown": {"hook": 0, "teachable": 0, "boundary": 0, "energy": 0, "chart": 0},
        }

    concept = classify_clip_concept(full_text)
    if concept is None:
        return {
            "total": 0.0,
            "rejected_reason": "no_specific_teachable_concept",
            "breakdown": {"hook": 0, "teachable": 0, "boundary": 0, "energy": 0, "chart": 0},
        }

    hook_words = [w["word"] for w in all_words if float(w["start"]) <= start_s + 2.8]
    if len(hook_words) < 6:
        hook_words = [w["word"] for w in all_words[:10]]
    hook_text = " ".join(hook_words)

    # 1. Hook score (0-30)
    hook_score = 5.0
    if _HOOK_CONTRADICTION_RE.search(hook_text):
        hook_score += 11.0
    if _HOOK_QUESTION_RE.search(hook_text):
        hook_score += 8.0
    if _HOOK_SURPRISE_RE.search(hook_text):
        hook_score += 8.0
    if _CHART_ACTION_RE.search(hook_text):
        hook_score += 4.0
    hook_score = min(30.0, hook_score)

    # 2. Teachable idea score (0-25)
    concept_hits = len(set(m.lower() for m in _TEACHABLE_CONCEPT_RE.findall(full_text)))
    cause_hits = len(_CAUSE_EFFECT_RE.findall(full_text))
    teachable_score = min(25.0, concept_hits * 3.0 + min(3, cause_hits) * 3.0)

    # 3. Clean sentence boundary score (0-15)
    first_alpha = _clean_word_alpha(all_words[0]["word"]) if all_words else ""
    last_raw = all_words[-1]["word"].strip() if all_words else ""
    last_alpha = _clean_word_alpha(last_raw)
    boundary_score = 5.0
    if first_alpha and first_alpha not in _BAD_START_WORDS:
        boundary_score += 4.0
    else:
        boundary_score -= 3.0
    if start_idx == 0 or (start_s - float(sentences[start_idx - 1]["end"])) >= 0.30:
        boundary_score += 2.0
    if last_raw.endswith((".", "?", "!")):
        boundary_score += 4.0
    elif end_idx + 1 < len(sentences) and (float(sentences[end_idx + 1]["start"]) - end_s) >= 0.35:
        boundary_score += 3.0
    if last_alpha in _BAD_END_WORDS:
        boundary_score -= 5.0
    boundary_score = max(0.0, min(15.0, boundary_score))

    # 4. Energy score (0-15)
    energy_hits = len(_ENERGY_WORDS_RE.findall(full_text))
    punct_energy = full_text.count("!") + full_text.count("?")
    pace_bonus = 6.0 if 2.0 <= wps <= 4.3 else (3.5 if 1.4 <= wps <= 4.8 else 1.5)
    energy_score = min(15.0, pace_bonus + min(6.0, energy_hits * 1.5) + min(3.0, punct_energy * 1.0))

    # 5. Chart action score (0-15)
    chart_hits = len(_CHART_ACTION_RE.findall(full_text))
    unique_chart = len(set(m.lower() for m in _CHART_ACTION_RE.findall(full_text)))
    chart_score = min(15.0, unique_chart * 2.2 + min(5.0, chart_hits * 0.6))

    if teachable_score < 8.0 or chart_score < 5.0:
        return {
            "total": 0.0,
            "rejected_reason": "insufficient_trading_or_chart_value",
            "breakdown": {
                "hook": round(hook_score, 1),
                "teachable": round(teachable_score, 1),
                "boundary": round(boundary_score, 1),
                "energy": round(energy_score, 1),
                "chart": round(chart_score, 1),
            },
        }

    total = max(0.0, round(hook_score + teachable_score + boundary_score + energy_score + chart_score, 2))
    return {
        "total": total,
        "breakdown": {
            "hook": round(hook_score, 1),
            "teachable": round(teachable_score, 1),
            "boundary": round(boundary_score, 1),
            "energy": round(energy_score, 1),
            "chart": round(chart_score, 1),
        },
        "wps": round(wps, 2),
        "hook_en": hook_text,
        "concept": concept,
    }


def infer_panels_for_text(text: str, clip_index: int = 0) -> tuple[str, str]:
    """Choose the best (top_panel, bottom_panel) from Coach Zuri's 6-panel TradingView stream."""
    low = (text or "").lower()
    mentions_spx = bool(re.search(r"\b(?:spx|s&p|es)\b", low))
    mentions_nas = bool(re.search(r"\b(?:nas\s*100|nasdaq|nq)\b", low))
    mentions_us30 = bool(re.search(r"\b(?:us\s*30|dow)\b", low))

    if mentions_spx and mentions_nas:
        return ("spx_1m", "nas_1m")
    if mentions_spx and mentions_us30:
        return ("spx_1m", "us30_1m")
    if mentions_nas and mentions_us30:
        return ("nas_1m", "us30_1m")
    if mentions_us30:
        return ("us30_1m", "us30_3m")
    if mentions_nas:
        return ("nas_1m", "nas_3m")
    if mentions_spx:
        return ("spx_1m", "spx_3m")

    rotations = (
        ("spx_1m", "nas_1m"),
        ("us30_1m", "us30_3m"),
        ("nas_1m", "nas_3m"),
        ("spx_1m", "us30_1m"),
        ("spx_1m", "spx_3m"),
    )
    return rotations[clip_index % len(rotations)]


def _assign_series_metadata(selected: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Assign final ranks, series badges, templates, render modes, and full readable teasers."""
    # Promote highest-scoring clip that passes the semantic intro gate to Rank #1
    best_host_idx: int | None = None
    for idx, clip in enumerate(selected):
        if clip.get("intro_match") is not None:
            best_host_idx = idx
            break
    if best_host_idx is not None and best_host_idx > 0:
        host_clip = selected.pop(best_host_idx)
        selected.insert(0, host_clip)

    total = len(selected)
    for rank_idx, clip in enumerate(selected):
        clip["rank"] = rank_idx + 1
        clip["part_num"] = rank_idx + 1
        clip["total_parts"] = total
        clip["series_badge"] = f"PARTE {rank_idx + 1}/{total}"
        clip["template"] = VISUAL_TEMPLATES[rank_idx % len(VISUAL_TEMPLATES)]
        clip["hook_es"] = clip["lesson_info"]["hook_es"]
        if rank_idx == 0 and clip.get("intro_match") is not None:
            clip["render_mode"] = "host_zuri_clip"
            _trim_moment_to_max_body(clip, max_body_s=43.0, min_body_s=33.0)
        else:
            clip["render_mode"] = "zuri_pip_series"

    for rank_idx, clip in enumerate(selected):
        clip["teaser_es"] = derive_next_teaser(selected, rank_idx)
        cu.check_language_separation(clip["hook_es"], "es")
        cu.check_language_separation(clip["lesson_info"]["rule_card"], "es")
        cu.check_language_separation(clip["teaser_es"], "es")

    return selected


def find_viral_moments(
    words: list[dict[str, Any]],
    *,
    video_id: str = "",
    min_clips: int = DEFAULT_MIN_CLIPS,
    max_clips: int = DEFAULT_MAX_CLIPS,
    min_dur_s: float = DEFAULT_MIN_DUR_S,
    max_dur_s: float = DEFAULT_MAX_DUR_S,
    min_gap_s: float = MIN_GAP_BETWEEN_CLIPS_S,
    skip_intro_s: float = 30.0,
) -> list[dict[str, Any]]:
    """Find 3 to 9 non-overlapping, unique-lesson viral moments from a session transcript."""
    sentences = segment_into_sentences(words)
    if not sentences:
        return []

    candidates: list[dict[str, Any]] = []
    n = len(sentences)
    for i in range(n):
        s_start = float(sentences[i]["start"])
        if s_start < skip_intro_s and float(sentences[-1]["end"]) > 180.0:
            continue
        first_w = _clean_word_alpha(sentences[i]["words"][0]["word"]) if sentences[i]["words"] else ""
        if first_w in _BAD_START_WORDS:
            continue

        best_for_start: dict[str, Any] | None = None
        for j in range(i, n):
            s_end = float(sentences[j]["end"])
            dur = s_end - s_start
            if dur < min_dur_s:
                continue
            if dur > max_dur_s:
                break
            sc = score_candidate_window(sentences, i, j)
            if sc["total"] <= 0.0:
                continue
            if best_for_start is None or sc["total"] > best_for_start["score"]:
                win_sents = sentences[i : j + 1]
                win_words = [w for s in win_sents for w in s["words"]]
                full_text = " ".join(s["text"] for s in win_sents).strip()
                best_for_start = {
                    "video_id": video_id,
                    "start_s": round(s_start, 3),
                    "end_s": round(s_end, 3),
                    "duration_s": round(dur, 2),
                    "score": sc["total"],
                    "score_breakdown": sc["breakdown"],
                    "wps": sc["wps"],
                    "hook_en": sc["hook_en"],
                    "text_en": full_text,
                    "words": win_words,
                    "sentences": win_sents,
                    "lesson_info": sc["concept"],
                }
        if best_for_start is not None:
            candidates.append(best_for_start)

    candidates.sort(key=lambda c: (-c["score"], c["start_s"]))

    # Select non-overlapping moments with STRICTLY UNIQUE rule_id (no two clips share the same lesson!)
    selected: list[dict[str, Any]] = []
    used_rule_ids: set[str] = set()
    for cand in candidates:
        if len(selected) >= max_clips:
            break
        rid = str(cand["lesson_info"]["rule_id"])
        if rid in used_rule_ids:
            continue
        overlaps = any(
            not (cand["end_s"] + min_gap_s <= prev["start_s"] or cand["start_s"] >= prev["end_s"] + min_gap_s)
            for prev in selected
        )
        if overlaps:
            continue
        used_rule_ids.add(rid)
        selected.append(cand)

    # Enrich each candidate with panels & semantic intro check
    for idx, clip in enumerate(selected):
        top_p, bot_p = infer_panels_for_text(clip["text_en"], idx)
        clip["top_panel"] = top_p
        clip["bottom_panel"] = bot_p
        clip["intro_match"] = None
        pseudo_clip = {"transcript_en": clip["text_en"], "cues_en": [[0.0, clip["duration_s"], clip["text_en"], 0]]}
        try:
            intro_var = cu.select_semantically_matched_intro(
                preferred_category=clip["lesson_info"]["intro_category"],
                lang="es",
                zuri_clip=pseudo_clip,
                when=dt.date.today(),
                history=[],
            )
            if intro_var and intro_var.get("path") and Path(intro_var["path"]).name not in cu.EXCLUDED_AVATAR_CLIPS:
                clip["intro_match"] = intro_var
        except cu.IntroSemanticMismatchError:
            clip["intro_match"] = None

    return _assign_series_metadata(selected)


def _trim_moment_to_max_body(clip: dict[str, Any], *, max_body_s: float = 43.0, min_body_s: float = 33.0) -> None:
    """Trim a moment at a clean sentence boundary so total host_zuri_clip stays 42-55s."""
    if clip["duration_s"] <= max_body_s:
        return
    sents = clip.get("sentences") or []
    if not sents:
        return
    start_s = float(clip["start_s"])
    chosen: list[dict[str, Any]] = []
    for s in sents:
        if float(s["end"]) - start_s <= max_body_s:
            chosen.append(s)
        else:
            break
    if chosen and (float(chosen[-1]["end"]) - start_s) >= min_body_s:
        clip["sentences"] = chosen
        clip["words"] = [w for s in chosen for w in s["words"]]
        clip["end_s"] = round(float(chosen[-1]["end"]), 3)
        clip["duration_s"] = round(clip["end_s"] - start_s, 2)
        clip["text_en"] = " ".join(s["text"] for s in chosen).strip()


# ---------------------------------------------------------------------------
# 3. Visual Chart-Activity Gate (Reject dark/empty chart crops)
# ---------------------------------------------------------------------------
def _measure_crop_activity(frame_img: Image.Image, panel_key: str) -> tuple[float, float]:
    """Compute (bright_ratio, edge_energy) for a normalized LIVE_STREAM_PANELS crop."""
    box = zlc.LIVE_STREAM_PANELS.get(panel_key)
    if box is None:
        return (0.0, 0.0)
    fw, fh = frame_img.size
    x0 = max(0, int(round(box[0] * fw)))
    y0 = max(0, int(round(box[1] * fh)))
    x1 = min(fw, x0 + int(round(box[2] * fw)))
    y1 = min(fh, y0 + int(round(box[3] * fh)))
    if x1 <= x0 + 8 or y1 <= y0 + 8:
        return (0.0, 0.0)
    crop = frame_img.crop((x0, y0, x1, y1)).convert("L")
    arr = np.asarray(crop, dtype=np.float32)
    bright_ratio = float(np.mean(arr > 38.0))
    dx = np.abs(np.diff(arr, axis=1))
    dy = np.abs(np.diff(arr, axis=0))
    edge_energy = float(np.mean(dx) + np.mean(dy))
    return (bright_ratio, edge_energy)


def check_chart_panels_visual_activity(
    video_src: Path,
    top_panel: str,
    bottom_panel: str,
    work_dir: Path,
    *,
    min_bright_ratio: float = MIN_CHART_BRIGHT_RATIO,
    min_edge_energy: float = MIN_CHART_EDGE_ENERGY,
) -> dict[str, Any]:
    """Extract 3 sample frames from video_src and verify BOTH chart crops show active TradingView candles."""
    info = zlc.probe_streams(video_src)
    dur = float(info.get("duration") or 0.0)
    if dur < 5.0:
        return {"passed": False, "reason": "clip_too_short", "top": {}, "bottom": {}}

    work_dir.mkdir(parents=True, exist_ok=True)
    stamps = [dur * 0.20, dur * 0.50, dur * 0.80]
    top_scores: list[tuple[float, float]] = []
    bot_scores: list[tuple[float, float]] = []

    for idx, ts in enumerate(stamps):
        fp = work_dir / f"chart_probe_{idx}.png"
        subprocess.run(
            ["ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(video_src), "-frames:v", "1", str(fp)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if not fp.is_file():
            continue
        with Image.open(fp) as im:
            top_scores.append(_measure_crop_activity(im, top_panel))
            bot_scores.append(_measure_crop_activity(im, bottom_panel))

    if not top_scores or not bot_scores:
        return {"passed": False, "reason": "frame_extraction_failed", "top": {}, "bottom": {}}

    top_b = float(np.mean([s[0] for s in top_scores]))
    top_e = float(np.mean([s[1] for s in top_scores]))
    bot_b = float(np.mean([s[0] for s in bot_scores]))
    bot_e = float(np.mean([s[1] for s in bot_scores]))

    top_ok = top_b >= min_bright_ratio and top_e >= min_edge_energy
    bot_ok = bot_b >= min_bright_ratio and bot_e >= min_edge_energy
    passed = top_ok and bot_ok
    return {
        "passed": passed,
        "reason": "ok" if passed else f"dark_or_empty_chart_panel(top_ok={top_ok},bot_ok={bot_ok})",
        "top": {"panel": top_panel, "bright_ratio": round(top_b, 4), "edge_energy": round(top_e, 3), "ok": top_ok},
        "bottom": {"panel": bottom_panel, "bright_ratio": round(bot_b, 4), "edge_energy": round(bot_e, 3), "ok": bot_ok},
    }


# ---------------------------------------------------------------------------
# 4. Spanish Translation, Strict Compliance Scrubbing & Teasers
# ---------------------------------------------------------------------------
def scrub_spanish_copy(text: str) -> str:
    """Scrub English leaks and enforce Mercado 930 Spanish copy compliance."""
    out = (text or "").strip()
    out = re.sub(r"\s+", " ", out)
    for pat, repl in _ES_LEAK_REPLACEMENTS:
        out = pat.sub(repl, out)
    out = re.sub(r"\s+([,.;:!?])", r"\1", out)
    out = re.sub(r"\s+", " ", out).strip()
    return out


def _strip_residual_en_tokens(text: str) -> str:
    out = text
    for _ in range(8):
        try:
            cu.check_language_separation(out, "es")
            return out
        except ValueError as exc:
            m = re.search(r"'([^']+)'", str(exc))
            if not m:
                break
            bad = m.group(1)
            out = re.sub(r"\b" + re.escape(bad) + r"\b", "", out, flags=re.IGNORECASE)
            out = re.sub(r"\s+", " ", out).strip()
    return out


def translate_en_to_es(text: str, *, use_network: bool = True) -> str:
    """Translate Coach Zuri's English speech to punchy, compliant Spanish."""
    raw = re.sub(r"\s+", " ", (text or "").strip())
    if not raw:
        return ""

    protected = raw
    protected = re.sub(r"\bspx\s*500\b", "SPX500", protected, flags=re.IGNORECASE)
    protected = re.sub(r"\bspx\b", "SPX", protected, flags=re.IGNORECASE)
    protected = re.sub(r"\bnas\s*100\b", "NAS100", protected, flags=re.IGNORECASE)
    protected = re.sub(r"\bus\s*30\b", "US30", protected, flags=re.IGNORECASE)
    protected = re.sub(r"\batm\b", "ATM", protected, flags=re.IGNORECASE)

    translated = ""
    if use_network:
        try:
            import requests

            resp = requests.get(
                "https://translate.googleapis.com/translate_a/single",
                params={"client": "gtx", "sl": "en", "tl": "es", "dt": "t", "q": protected},
                timeout=8,
            )
            if resp.status_code == 200:
                data = resp.json()
                translated = "".join(seg[0] for seg in data[0] if seg and seg[0])
        except Exception:
            translated = ""

    if not translated:
        translated = protected

    cleaned = scrub_spanish_copy(translated)
    try:
        cu.check_language_separation(cleaned, "es")
    except ValueError:
        cleaned = _strip_residual_en_tokens(cleaned)
    return cleaned


def build_spanish_cues(
    words: list[dict[str, Any]],
    clip_start: float,
    clip_end: float,
    *,
    max_words_per_cue: int = 7,
    use_network: bool = True,
) -> list[dict[str, Any]]:
    """Chunk clip words into punchy 2-3.5s phrases and translate to timed Spanish cues."""
    rel_words = [
        {
            "start": max(0.0, float(w["start"]) - clip_start),
            "end": min(clip_end - clip_start, float(w["end"]) - clip_start),
            "word": str(w["word"]).strip(),
        }
        for w in words
        if float(w["end"]) > clip_start and float(w["start"]) < clip_end and str(w["word"]).strip()
    ]
    if not rel_words:
        return []

    chunks: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    for w in rel_words:
        if cur:
            span = float(w["end"]) - float(cur[0]["start"])
            gap = float(w["start"]) - float(cur[-1]["end"])
            if len(cur) >= max_words_per_cue or span >= 3.2 or gap >= 0.55:
                chunks.append(cur)
                cur = []
        cur.append(w)
        if w["word"].endswith((".", "?", "!")) and len(cur) >= 3:
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)

    en_lines = [" ".join(w["word"] for w in ch) for ch in chunks]
    es_lines: list[str] = []
    if use_network and en_lines:
        joined = "\n".join(en_lines)
        try:
            import requests

            resp = requests.get(
                "https://translate.googleapis.com/translate_a/single",
                params={"client": "gtx", "sl": "en", "tl": "es", "dt": "t", "q": joined},
                timeout=12,
            )
            if resp.status_code == 200:
                full_es = "".join(seg[0] for seg in resp.json()[0] if seg and seg[0])
                split_es = [ln.strip() for ln in full_es.splitlines() if ln.strip()]
                if len(split_es) == len(en_lines):
                    es_lines = [scrub_spanish_copy(ln) for ln in split_es]
        except Exception:
            es_lines = []

    if len(es_lines) != len(en_lines):
        es_lines = [translate_en_to_es(ln, use_network=use_network) for ln in en_lines]

    cues: list[dict[str, Any]] = []
    for ch, en_txt, es_txt in zip(chunks, en_lines, es_lines):
        t0 = float(ch[0]["start"])
        t1 = max(t0 + 0.35, float(ch[-1]["end"]))
        clean_es = _strip_residual_en_tokens(scrub_spanish_copy(es_txt)) or "Observa la confirmación en vivo."
        es_words = clean_es.split()
        total_chars = sum(max(1, len(w)) for w in es_words)
        cursor = t0
        timed_words: list[dict[str, Any]] = []
        for idx_w, w_str in enumerate(es_words):
            frac = max(1, len(w_str)) / total_chars
            w_end = t1 if idx_w == len(es_words) - 1 else min(t1, cursor + (t1 - t0) * frac)
            timed_words.append({"start": round(cursor, 3), "end": round(w_end, 3), "word": w_str})
            cursor = w_end
        cues.append({
            "start": round(t0, 3),
            "end": round(t1, 3),
            "text_en": en_txt,
            "text_es": clean_es,
            "words_es": timed_words,
        })
    return cues


def derive_next_teaser(
    clips: list[dict[str, Any]],
    current_idx: int,
) -> str:
    """Create a full, readable next-part teaser referencing the next clip's real hook (NEVER truncated with '...')."""
    total = len(clips)
    if current_idx + 1 < total:
        nxt = clips[current_idx + 1]
        nxt_hook = str(nxt.get("hook_es") or "").strip()
        return f"SIGUIENTE · PARTE {current_idx + 2}/{total}: {nxt_hook}"
    return "¿VISTE LA PARTE 1? MÍRALA EN EL PERFIL"


# ---------------------------------------------------------------------------
# 5. Kinetic Word-by-Word ASS Captions & Template Overlays
# ---------------------------------------------------------------------------
def _fmt_ass_ts(sec: float) -> str:
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int(round((sec - math.floor(sec)) * 100))
    if cs >= 100:
        s += 1
        cs = 0
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _is_power_word(word: str) -> bool:
    clean = re.sub(r"[^A-ZÁÉÍÓÚÑ0-9%]+", "", word.upper())
    return clean in _ES_POWER_WORDS


def build_multiclip_ass(
    cues: list[dict[str, Any]],
    out_ass: Path,
    *,
    template: dict[str, Any],
    max_end_s: float | None = None,
) -> Path:
    """Generate word-by-word kinetic Spanish ASS captions with keyword color emphasis."""
    primary = template["ass_primary"]
    active = template["ass_active"]
    power = template["ass_power"]
    outline = template["ass_outline"]

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {W}\n"
        f"PlayResY: {H}\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Kinetic,DejaVu Sans,{zlc.REACT_CAPTION_FONT_SIZE},{primary},{active},{outline},&H90000000,"
        f"-1,0,0,0,100,100,0,0,1,4,2,2,{zlc.REACT_CAPTION_MARGIN_L},{zlc.REACT_CAPTION_MARGIN_R},{zlc.REACT_CAPTION_MARGIN_V},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    lines: list[str] = []
    for cue in cues:
        words_es = cue.get("words_es") or []
        if not words_es:
            continue
        for active_idx, aw in enumerate(words_es):
            t0 = float(aw["start"])
            t1 = float(aw["end"])
            if max_end_s is not None:
                if t0 >= max_end_s - 0.05:
                    continue
                t1 = min(t1, max_end_s)
            if t1 <= t0 + 0.02:
                t1 = t0 + 0.06
            styled_tokens: list[str] = []
            for j, wobj in enumerate(words_es):
                tok = str(wobj["word"]).replace("{", "").replace("}", "").replace("\\", "")
                if j == active_idx:
                    col = power if _is_power_word(tok) else active
                    styled_tokens.append(f"{{\\c{col}\\fscx110\\fscy110}}{tok}{{\\r}}")
                elif _is_power_word(tok):
                    styled_tokens.append(f"{{\\c{power}}}{tok}{{\\r}}")
                else:
                    styled_tokens.append(tok)
            if len(styled_tokens) >= 5:
                mid = (len(styled_tokens) + 1) // 2
                body = " ".join(styled_tokens[:mid]) + r"\N" + " ".join(styled_tokens[mid:])
            else:
                body = " ".join(styled_tokens)
            lines.append(f"Dialogue: 0,{_fmt_ass_ts(t0)},{_fmt_ass_ts(t1)},Kinetic,,0,0,0,,{body}")

    out_ass.parent.mkdir(parents=True, exist_ok=True)
    out_ass.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return out_ass


def render_multiclip_frame_overlay(
    *,
    headline: str,
    series_badge: str,
    top_label: str,
    bottom_label: str,
    rule_card: str,
    template: dict[str, Any],
    out_png: Path,
) -> Path:
    """Render a template-styled 1080x1920 RGBA studio frame with PiP card bezel & safe zones."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)

    header_h = zlc.REACT_HEADER_H
    top_y = zlc.REACT_TOP_PANEL_Y
    div_y = zlc.REACT_DIVIDER_Y
    div_h = zlc.REACT_DIVIDER_H
    bot_y = zlc.REACT_BOTTOM_PANEL_Y
    stage_y = zlc.REACT_STAGE_Y

    draw.rectangle([0, 0, W, header_h], fill=template["header_bg"])
    draw.rectangle([0, header_h - 4, W, header_h], fill=(*template["accent_rgb"], 240))

    pill_text = f"{series_badge} · EN VIVO · ZURI"
    pill_font = zlc._load_font(22, bold=True)
    pbb = draw.textbbox((0, 0), pill_text, font=pill_font)
    pw = (pbb[2] - pbb[0]) + 56
    ph = 36
    px0 = (W - pw) // 2
    py0 = 18
    draw.rounded_rectangle(
        [px0, py0, px0 + pw, py0 + ph],
        radius=18,
        fill=template["pill_fill"],
        outline=template["pill_border"],
        width=2,
    )
    draw.ellipse([px0 + 16, py0 + 11, px0 + 30, py0 + 25], fill=(239, 68, 68, 255))
    draw.text((px0 + 38, py0 + 6), pill_text, font=pill_font, fill=template["pill_text"])

    head_font = zlc._load_font(40, bold=True)
    h_lines = zlc._wrap_headline(draw, headline, head_font, W - 96)
    if len(h_lines) > 1:
        head_font = zlc._load_font(35, bold=True)
        h_lines = zlc._wrap_headline(draw, headline, head_font, W - 96)[:2]
    y_head = 88 if len(h_lines) == 1 else 68
    for idx, line in enumerate(h_lines):
        bb = draw.textbbox((0, 0), line, font=head_font)
        lx = (W - (bb[2] - bb[0])) // 2
        ly = y_head + idx * 44
        col = template["headline_top"] if idx == 0 else template["headline_bot"]
        draw.text((lx + 2, ly + 2), line, font=head_font, fill=(0, 0, 0, 225))
        draw.text((lx, ly), line, font=head_font, fill=col)

    badge_font = zlc._load_font(21, bold=True)
    if top_label:
        tbb = draw.textbbox((0, 0), top_label, font=badge_font)
        tw = (tbb[2] - tbb[0]) + 28
        draw.rounded_rectangle(
            [20, top_y + 12, 20 + tw, top_y + 46],
            radius=10,
            fill=(7, 9, 14, 220),
            outline=(*template["accent_rgb"], 225),
            width=2,
        )
        draw.text((34, top_y + 18), top_label, font=badge_font, fill=(241, 245, 249, 255))

    if bottom_label:
        bbb = draw.textbbox((0, 0), bottom_label, font=badge_font)
        bw = (bbb[2] - bbb[0]) + 28
        draw.rounded_rectangle(
            [20, bot_y + 12, 20 + bw, bot_y + 46],
            radius=10,
            fill=(7, 9, 14, 220),
            outline=(*template["secondary_rgb"], 225),
            width=2,
        )
        draw.text((34, bot_y + 18), bottom_label, font=badge_font, fill=(241, 245, 249, 255))

    draw.rectangle([0, div_y, W, div_y + div_h], fill=template["divider_bg"])
    draw.rectangle([0, div_y + div_h - 2, W, div_y + div_h], fill=template["divider_line"])
    div_font = zlc._load_font(19, bold=True)
    div_txt = "GRÁFICOS EN VIVO · VECTOR GAMES · MERCADO 930"
    dbb = draw.textbbox((0, 0), div_txt, font=div_font)
    draw.text(((W - (dbb[2] - dbb[0])) // 2, div_y + 9), div_txt, font=div_font, fill=(226, 232, 240, 230))

    draw.rectangle([0, stage_y, W, H], fill=(7, 9, 14, 244))
    draw.rectangle([0, stage_y, W, stage_y + 3], fill=(*template["accent_rgb"], 220))
    px, py, pw_pip, ph_pip = zlc.REACT_PIP_X, zlc.REACT_PIP_Y, zlc.REACT_PIP_W, zlc.REACT_PIP_H
    draw.rectangle([px, py, px + pw_pip, py + ph_pip], fill=(0, 0, 0, 0))
    draw.rounded_rectangle(
        [px - 3, py - 3, px + pw_pip + 3, py + ph_pip + 3],
        radius=16,
        outline=(*template["accent_rgb"], 240),
        width=4,
    )
    hf = zlc._load_font(18, bold=True)
    htxt = "ANDRÉS · MERCADO 930"
    hbb = draw.textbbox((0, 0), htxt, font=hf)
    htw = (hbb[2] - hbb[0]) + 22
    hx0 = px + (pw_pip - htw) // 2
    hy0 = py + ph_pip - 34
    draw.rounded_rectangle([hx0, hy0, hx0 + htw, hy0 + 28], radius=10, fill=(7, 9, 14, 225), outline=(*template["accent_rgb"], 220), width=2)
    draw.text((hx0 + 11, hy0 + 4), htxt, font=hf, fill=(248, 250, 252, 255))

    if rule_card:
        rf = zlc._load_font(21, bold=True)
        rlines = zlc._wrap_headline(draw, rule_card, rf, W - 160)[:2]
        ry0 = 1672
        rh = 32 + len(rlines) * 28
        draw.rounded_rectangle(
            [36, ry0, W - 124, ry0 + rh],
            radius=14,
            fill=template["hook_bg"],
            outline=template["hook_border"],
            width=2,
        )
        for i_r, rln in enumerate(rlines):
            rbb = draw.textbbox((0, 0), rln, font=rf)
            rx = 36 + ((W - 160) - (rbb[2] - rbb[0])) // 2
            draw.text((rx, ry0 + 12 + i_r * 28), rln, font=rf, fill=(248, 250, 252, 255))

    df = zlc._load_font(18, bold=False)
    disc = "Solo educativo. · Más herramientas en el perfil"
    disc_bb = draw.textbbox((0, 0), disc, font=df)
    draw.text(((W - (disc_bb[2] - disc_bb[0])) // 2, 1808), disc, font=df, fill=(148, 163, 184, 220))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png)
    return out_png


def render_hook_flash_png(hook_text: str, series_badge: str, template: dict[str, Any], out_png: Path) -> Path:
    """First-second high-energy hook flash banner overlaid across the center for 3.2s."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    f_badge = zlc._load_font(24, bold=True)
    f_hook = zlc._load_font(38, bold=True)
    lines = zlc._wrap_headline(draw, hook_text, f_hook, W - 140)[:2]
    box_h = 84 + len(lines) * 46
    y0 = zlc.REACT_DIVIDER_Y - box_h // 2 + 16
    draw.rounded_rectangle(
        [44, y0, W - 44, y0 + box_h],
        radius=22,
        fill=template["hook_bg"],
        outline=template["hook_border"],
        width=4,
    )
    btxt = f"⚡ {series_badge}"
    bbb = draw.textbbox((0, 0), btxt, font=f_badge)
    draw.text(((W - (bbb[2] - bbb[0])) // 2, y0 + 16), btxt, font=f_badge, fill=(*template["accent_rgb"], 255))
    for i, ln in enumerate(lines):
        bb = draw.textbbox((0, 0), ln, font=f_hook)
        lx = (W - (bb[2] - bb[0])) // 2
        ly = y0 + 54 + i * 46
        draw.text((lx + 2, ly + 2), ln, font=f_hook, fill=(0, 0, 0, 220))
        draw.text((lx, ly), ln, font=f_hook, fill=(255, 255, 255, 255))
    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png)
    return out_png


def render_end_teaser_png(teaser_text: str, cta_text: str, template: dict[str, Any], out_png: Path) -> Path:
    """Full readable binge-watch end teaser card overlaid during the last 3.6s (zero truncation)."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    f_title = zlc._load_font(27, bold=True)
    f_cta = zlc._load_font(23, bold=True)
    lines = zlc._wrap_headline(draw, teaser_text, f_title, W - 130)[:3]
    box_h = 78 + len(lines) * 34
    y0 = zlc.REACT_BOTTOM_PANEL_Y + zlc.REACT_PANEL_H - box_h - 18
    draw.rounded_rectangle(
        [40, y0, W - 40, y0 + box_h],
        radius=20,
        fill=template["teaser_bg"],
        outline=template["teaser_border"],
        width=4,
    )
    for i, ln in enumerate(lines):
        bb = draw.textbbox((0, 0), ln, font=f_title)
        lx = (W - (bb[2] - bb[0])) // 2
        draw.text((lx, y0 + 16 + i * 34), ln, font=f_title, fill=(*template["secondary_rgb"], 255))
    cbb = draw.textbbox((0, 0), cta_text, font=f_cta)
    draw.text(((W - (cbb[2] - cbb[0])) // 2, y0 + 24 + len(lines) * 34), cta_text, font=f_cta, fill=(248, 250, 252, 255))
    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png)
    return out_png


# ---------------------------------------------------------------------------
# 6. Energetic Rendering & Verification
# ---------------------------------------------------------------------------
def _zoom_crop_expr(panel_key: str, *, phase_offset: int) -> str:
    base_crop = zlc._panel_crop_expr(panel_key)
    ph = float(phase_offset)
    z_expr = f"if(gte(t\\,{ph})*lt(mod(t-{ph}\\,10)\\,2.5)\\,1.05\\,1.0)"
    panel_h = zlc.REACT_PANEL_H
    return (
        f"{base_crop},"
        f"scale={int(round(W * 1.06))}:{int(round(panel_h * 1.06))}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop=w='trunc({W}/{z_expr}/2)*2':h='trunc({panel_h}/{z_expr}/2)*2':"
        f"x='(iw-ow)/2':y='(ih-oh)/2',"
        f"scale={W}:{panel_h}:flags=lanczos"
    )


def render_zuri_energetic_body(
    *,
    video_src: Path,
    dur_s: float,
    top_panel: str,
    bottom_panel: str,
    frame_png: Path,
    hook_png: Path,
    teaser_png: Path,
    ass_path: Path,
    reaction_pip_video: Path,
    template: dict[str, Any],
    work: Path,
    out_mp4: Path,
    show_hook_flash: bool = True,
    show_teaser: bool = True,
) -> Path:
    sfx_events: list[tuple[float, str, float | None]] = []
    if show_hook_flash:
        sfx_events.append((0.05, "thump", -18.0))
    t_mark = 5.0
    while t_mark < dur_s - 4.0:
        sfx_events.append((t_mark, "whoosh", -22.0))
        t_mark += 10.0
    if show_teaser and dur_s > 6.0:
        sfx_events.append((max(0.5, dur_s - 3.6), "confirm_chime", -20.0))

    sfx_wav = afx.build_sfx_track(dur_s, sfx_events, work / "sfx_track.wav")

    top_chain = _zoom_crop_expr(top_panel, phase_offset=5)
    bot_chain = _zoom_crop_expr(bottom_panel, phase_offset=10)
    top_y = zlc.REACT_TOP_PANEL_Y
    bot_y = zlc.REACT_BOTTOM_PANEL_Y
    div_y = zlc.REACT_DIVIDER_Y
    prog_hex = template["progress_hex"]
    fade_d = 0.30
    fade_st = max(0.0, dur_s - fade_d)

    cmd = [
        "ffmpeg", "-y",
        "-i", str(video_src),
        "-an", "-stream_loop", "-1", "-i", str(reaction_pip_video),
        "-loop", "1", "-t", f"{dur_s:.3f}", "-i", str(frame_png),
        "-loop", "1", "-t", f"{dur_s:.3f}", "-i", str(hook_png),
        "-loop", "1", "-t", f"{dur_s:.3f}", "-i", str(teaser_png),
        "-i", str(sfx_wav),
    ]

    hook_ov = (
        f"[v_prog][3:v]overlay=0:0:enable='between(t,0.0,3.2)'[v_h];"
        if show_hook_flash
        else "[v_prog]copy[v_h];"
    )
    teaser_start = max(0.0, dur_s - 3.6)
    teaser_ov = (
        f"[v_h][4:v]overlay=0:0:enable='gte(t,{teaser_start:.3f})'[v_t];"
        if show_teaser
        else "[v_h]copy[v_t];"
    )

    ass_esc = zlc._escape_ass_path(ass_path)
    prog_bar = (
        f"color=c={prog_hex}:s={W}x6:r={FPS}:d={dur_s:.3f}[pbar];"
        f"[v_frame][pbar]overlay=x='-W + W*min(1\\,t/{max(0.1, dur_s):.3f})':y={div_y}[v_prog];"
    )

    vf = (
        f"color=c=#07090E:s={W}x{H}:r={FPS}:d={dur_s:.3f}[base];"
        f"[0:v]trim=0:{dur_s:.3f},setpts=PTS-STARTPTS,fps={FPS},split=2[vtop_raw][vbot_raw];"
        f"[vtop_raw]{top_chain}[vtop];"
        f"[vbot_raw]{bot_chain}[vbot];"
        f"[base][vtop]overlay=0:{top_y}[c1];"
        f"[c1][vbot]overlay=0:{bot_y}[c2];"
        f"[1:v]trim=0:{dur_s:.3f},setpts=PTS-STARTPTS,fps={FPS},"
        f"scale={zlc.REACT_PIP_W}:{zlc.REACT_PIP_H}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={zlc.REACT_PIP_W}:{zlc.REACT_PIP_H}[vpip];"
        f"[c2][vpip]overlay={zlc.REACT_PIP_X}:{zlc.REACT_PIP_Y}[c3];"
        f"[c3][2:v]overlay=0:0[v_frame];"
        f"{prog_bar}"
        f"{hook_ov}"
        f"{teaser_ov}"
        f"[v_t]ass='{ass_esc}',format=yuv420p[vout]"
    )

    af = (
        f"[0:a]atrim=0:{dur_s:.3f},asetpts=PTS-STARTPTS,"
        f"highpass=f=85,acompressor=threshold=-18dB:ratio=3:attack=5:release=80,"
        f"loudnorm=I=-14:TP=-1.5:LRA=9,"
        f"afade=t=out:st={fade_st:.3f}:d={fade_d:.3f},"
        f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[voice];"
        f"[5:a]atrim=0:{dur_s:.3f},asetpts=PTS-STARTPTS,volume=0.85,"
        f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[sfx];"
        f"[voice][sfx]amix=inputs=2:duration=first:dropout_transition=0[aout]"
    )

    cmd.extend([
        "-filter_complex", f"{vf};{af}",
        "-map", "[vout]",
        "-map", "[aout]",
        "-t", f"{dur_s:.3f}",
        "-r", str(FPS),
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "48000",
        "-ac", "2",
        "-movflags", "+faststart",
        str(out_mp4),
    ])
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    zlc._run(cmd, timeout=300)
    return out_mp4


def _render_avatar_segment_with_overlay(
    avatar_mp4: Path,
    overlay_png: Path,
    out_mp4: Path,
) -> tuple[Path, float]:
    info = zlc.probe_streams(avatar_mp4)
    dur = max(1.0, float(info["duration"]))
    cmd = [
        "ffmpeg", "-y",
        "-i", str(avatar_mp4),
        "-loop", "1", "-t", f"{dur:.3f}", "-i", str(overlay_png),
        "-filter_complex",
        (
            f"[0:v]fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={W}:{H}[v0];"
            f"[v0][1:v]overlay=0:0,format=yuv420p[vout];"
            f"[0:a]loudnorm=I=-14:TP=-1.5:LRA=9,"
            f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[aout]"
        ),
        "-map", "[vout]",
        "-map", "[aout]",
        "-t", f"{dur:.3f}",
        "-r", str(FPS),
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "48000",
        "-ac", "2",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    zlc._run(cmd, timeout=180)
    return out_mp4, dur


def _concat_segments_clean(parts: list[Path], out_mp4: Path) -> Path:
    inputs: list[str] = []
    v_refs: list[str] = []
    for idx, p in enumerate(parts):
        inputs.extend(["-i", str(p)])
        v_refs.append(f"[{idx}:v][{idx}:a]")
    fc = f"{''.join(v_refs)}concat=n={len(parts)}:v=1:a=1[vout][aout]"
    cmd = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", fc,
        "-map", "[vout]",
        "-map", "[aout]",
        "-r", str(FPS),
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "48000",
        "-ac", "2",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    zlc._run(cmd, timeout=240)
    return out_mp4


def verify_rendered_clip(
    mp4_path: Path,
    *,
    frames_dir: Path | None = None,
    pip_check_offset_s: float = 6.0,
) -> dict[str, Any]:
    mp4_path = Path(mp4_path)
    info = zlc.probe_streams(mp4_path)
    issues: list[str] = []

    if not info.get("has_video") or not info.get("has_audio"):
        issues.append("missing_video_or_audio_stream")
    if int(info.get("width") or 0) != W or int(info.get("height") or 0) != H:
        issues.append(f"wrong_resolution:{info.get('width')}x{info.get('height')}")
    dur = float(info.get("duration") or 0.0)
    if dur >= 60.0:
        issues.append(f"exceeds_60s:{dur:.2f}s")
    if dur < 35.0:
        issues.append(f"too_short:{dur:.2f}s")

    bd = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-i", str(mp4_path),
            "-vf", "blackdetect=d=0.10:pix_th=0.08",
            "-an", "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
        timeout=90,
    )
    black_segments = re.findall(r"black_start:([\d.]+)\s+black_end:([\d.]+)\s+black_duration:([\d.]+)", bd.stderr)
    if black_segments:
        issues.append(f"black_flashes_detected:{len(black_segments)}")

    pip_motion = 0.0
    try:
        start_chk = min(max(1.0, pip_check_offset_s), max(1.0, dur - 6.0))
        raw_motion = zlc.assert_pip_region_animated(mp4_path, start_s=start_chk, dur_s=3.0)
        pip_motion = (
            (sum(float(x) for x in raw_motion) / len(raw_motion))
            if isinstance(raw_motion, (list, tuple)) and raw_motion
            else float(raw_motion or 0.0)
        )
    except Exception as exc:
        issues.append(f"pip_motion_check_failed:{exc}")

    extracted_frames: list[str] = []
    if frames_dir is not None:
        frames_dir.mkdir(parents=True, exist_ok=True)
        stamps = [0.6, 3.8, min(14.0, dur * 0.35), min(28.0, dur * 0.65), max(1.0, dur - 1.8)]
        for idx_f, ts in enumerate(stamps):
            fp = frames_dir / f"{mp4_path.stem}_f{idx_f + 1}_{ts:.1f}s.png"
            subprocess.run(
                ["ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(mp4_path), "-frames:v", "1", str(fp)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if fp.is_file():
                extracted_frames.append(str(fp))

    return {
        "file": str(mp4_path),
        "width": info.get("width"),
        "height": info.get("height"),
        "duration_s": round(dur, 2),
        "has_video": info.get("has_video"),
        "has_audio": info.get("has_audio"),
        "black_flashes": len(black_segments),
        "pip_motion_score": round(float(pip_motion), 4),
        "frames": extracted_frames,
        "issues": issues,
        "passed": len(issues) == 0,
    }


# ---------------------------------------------------------------------------
# 7. End-to-End Batch Pipeline (with Visual Chart-Activity Gate & Renumbering)
# ---------------------------------------------------------------------------
def render_session_batch(
    *,
    video_id: str | None = None,
    out_dir: Path,
    max_clips: int = 5,
    min_clips: int = DEFAULT_MIN_CLIPS,
    use_network_translation: bool = True,
    vtt_path: Path | None = None,
) -> dict[str, Any]:
    """Discover, visually filter, renumber, render, and verify a multi-clip Spanish Short batch."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = out_dir / "cache"
    work_root = out_dir / "work"
    frames_dir = out_dir / "frames"
    cache_dir.mkdir(parents=True, exist_ok=True)
    work_root.mkdir(parents=True, exist_ok=True)

    # Clear old rendered mp4s/frames in out_dir so stale rejected clips never remain
    for old_mp4 in out_dir.glob("*.mp4"):
        old_mp4.unlink()
    if frames_dir.is_dir():
        for old_png in frames_dir.glob("*.png"):
            old_png.unlink()

    if not video_id:
        streams = zlc.discover_fresh_zuri_streams(limit=5)
        if not streams:
            raise RuntimeError("No Coach Zuri live streams discovered on @vectorgames_")
        video_id = str(streams[0]["video_id"])

    resolved_vtt = Path(vtt_path) if vtt_path else fetch_session_vtt(video_id, cache_dir)
    if resolved_vtt is None or not resolved_vtt.is_file():
        raise RuntimeError(f"Could not fetch transcript VTT for video_id={video_id}")

    words = parse_youtube_vtt_words(resolved_vtt)
    # Ask for extra unique-lesson candidates so we can drop any that fail visual chart-activity checks
    raw_candidates = find_viral_moments(
        words,
        video_id=video_id,
        min_clips=min_clips,
        max_clips=min(9, max_clips + 4),
    )
    if not raw_candidates:
        raise RuntimeError(f"No passing viral moments found in transcript for video_id={video_id}")

    # Download each candidate & run Visual Chart-Activity Gate; drop dark/empty chart crops!
    passing_moments: list[dict[str, Any]] = []
    dropped_candidates: list[dict[str, Any]] = []
    for cand_idx, cand in enumerate(raw_candidates):
        if len(passing_moments) >= max_clips:
            break
        seg_raw = cache_dir / f"{video_id}_seg_{int(cand['start_s'])}_{int(cand['end_s'])}.mp4"
        if not (seg_raw.is_file() and seg_raw.stat().st_size > 100_000):
            dl = zlc.download_youtube_segment(video_id, cand["start_s"], cand["end_s"] + 1.0, seg_raw)
            if dl is None:
                dropped_candidates.append({"start_s": cand["start_s"], "rule_id": cand["lesson_info"]["rule_id"], "reason": "download_failed"})
                continue
        probe_dir = work_root / f"probe_{cand_idx + 1:02d}"
        vis = check_chart_panels_visual_activity(seg_raw, cand["top_panel"], cand["bottom_panel"], probe_dir)
        cand["chart_visual_check"] = vis
        if not vis["passed"]:
            dropped_candidates.append({
                "start_s": cand["start_s"],
                "rule_id": cand["lesson_info"]["rule_id"],
                "reason": vis["reason"],
                "details": vis,
            })
            continue
        cand["segment_path"] = seg_raw
        passing_moments.append(cand)

    if not passing_moments:
        raise RuntimeError("All candidate moments failed visual chart-activity verification")

    # Renumber series badges (PARTE 1/K .. PARTE K/K), templates, and full non-truncated teasers AFTER filtering!
    moments = _assign_series_metadata(passing_moments)

    for m in moments:
        m["cues_es"] = build_spanish_cues(
            m["words"], m["start_s"], m["end_s"], use_network=use_network_translation
        )

    pip_src = zlc.resolve_reaction_pip_clip("blazer_01")
    if pip_src is None or not pip_src.is_file():
        raise RuntimeError("Missing animated Andres reaction PiP asset in assets/avatars/")

    cta_info = cu.select_cta_for_date(lang="es", when=dt.date.today())
    outro_var = cu.select_fresh_outro_variant(cta_info["id"], "es", when=dt.date.today(), history=[])
    if outro_var is None or not outro_var.get("path") or Path(outro_var["path"]).name in cu.EXCLUDED_AVATAR_CLIPS:
        outro_path = None
        for cat_items in cu.OUTRO_CTA_POOL.values():
            for item in cat_items:
                if item["file"] not in cu.EXCLUDED_AVATAR_CLIPS:
                    cand_p = cu.AVATARS_DIR / item["file"]
                    if cand_p.is_file():
                        outro_path = cand_p
                        break
            if outro_path:
                break
    else:
        outro_path = Path(outro_var["path"])

    rendered_clips: list[dict[str, Any]] = []
    for idx, m in enumerate(moments):
        clip_work = work_root / f"clip_{idx + 1:02d}"
        clip_work.mkdir(parents=True, exist_ok=True)
        seg_raw = Path(m["segment_path"])
        seg_info = zlc.probe_streams(seg_raw)
        body_dur = min(float(m["duration_s"]), max(30.0, float(seg_info["duration"]) - 0.15))
        tpl = m["template"]

        ass_path = build_multiclip_ass(
            m["cues_es"],
            clip_work / "captions_es.ass",
            template=tpl,
            max_end_s=body_dur,
        )
        top_lbl = zlc.PANEL_LABELS.get(m["top_panel"], {}).get("es", "SPX500 · 1M EN VIVO")
        bot_lbl = zlc.PANEL_LABELS.get(m["bottom_panel"], {}).get("es", "NAS100 · 1M EN VIVO")

        frame_png = render_multiclip_frame_overlay(
            headline=m["hook_es"],
            series_badge=m["series_badge"],
            top_label=top_lbl,
            bottom_label=bot_lbl,
            rule_card=m["lesson_info"]["rule_card"],
            template=tpl,
            out_png=clip_work / "frame_overlay.png",
        )
        hook_png = render_hook_flash_png(m["hook_es"], m["series_badge"], tpl, clip_work / "hook_flash.png")
        teaser_png = render_end_teaser_png(
            m["teaser_es"],
            "Solo educativo. · Enlace en el perfil",
            tpl,
            clip_work / "end_teaser.png",
        )

        body_mp4 = render_zuri_energetic_body(
            video_src=seg_raw,
            dur_s=body_dur,
            top_panel=m["top_panel"],
            bottom_panel=m["bottom_panel"],
            frame_png=frame_png,
            hook_png=hook_png,
            teaser_png=teaser_png,
            ass_path=ass_path,
            reaction_pip_video=pip_src,
            template=tpl,
            work=clip_work,
            out_mp4=clip_work / "zuri_body.mp4",
            show_hook_flash=(m["render_mode"] != "host_zuri_clip"),
            show_teaser=(m["render_mode"] != "host_zuri_clip"),
        )

        final_mp4 = out_dir / f"mercado930_{video_id}_parte{idx + 1}_de_{len(moments)}_{tpl['id']}.mp4"
        intro_used = None
        outro_used = None
        pip_check_offset = 4.0

        if m["render_mode"] == "host_zuri_clip" and m.get("intro_match") and outro_path:
            intro_path = Path(m["intro_match"]["path"])
            intro_badge = zlc.render_host_intro_badge_png(
                lang="es",
                out_png=clip_work / "host_intro_badge.png",
                series_badge=m["series_badge"],
                pain_hook=m["hook_es"],
            )
            outro_overlay = zlc.render_host_cta_overlay_png(
                lang="es",
                out_png=clip_work / "host_cta_overlay.png",
                cta_headline=cta_info["headline"],
                cta_pill=cta_info["pill"],
                disclaimer="Solo educativo.",
                apply_tomorrow=m["teaser_es"],
                cta_reason=cta_info["reason"],
            )
            intro_seg, intro_dur = _render_avatar_segment_with_overlay(intro_path, intro_badge, clip_work / "part_intro.mp4")
            outro_seg, outro_dur = _render_avatar_segment_with_overlay(outro_path, outro_overlay, clip_work / "part_outro.mp4")
            _concat_segments_clean([intro_seg, body_mp4, outro_seg], final_mp4)
            intro_used = intro_path.name
            outro_used = outro_path.name
            pip_check_offset = intro_dur + 3.0
        else:
            if final_mp4.exists():
                final_mp4.unlink()
            subprocess.run(["cp", str(body_mp4), str(final_mp4)], check=True)

        verification = verify_rendered_clip(final_mp4, frames_dir=frames_dir, pip_check_offset_s=pip_check_offset)
        rendered_clips.append({
            "rank": m["rank"],
            "series_badge": m["series_badge"],
            "render_mode": m["render_mode"],
            "template_id": tpl["id"],
            "rule_id": m["lesson_info"]["rule_id"],
            "start_s": m["start_s"],
            "end_s": m["end_s"],
            "score": m["score"],
            "score_breakdown": m["score_breakdown"],
            "top_panel": m["top_panel"],
            "bottom_panel": m["bottom_panel"],
            "chart_visual_check": m["chart_visual_check"],
            "hook_es": m["hook_es"],
            "lesson_rule": m["lesson_info"]["rule_card"],
            "apply_tomorrow": m["lesson_info"]["apply_tomorrow"],
            "teaser_es": m["teaser_es"],
            "transcript_en": m["text_en"],
            "intro_clip": intro_used,
            "outro_clip": outro_used,
            "file": str(final_mp4),
            "duration_s": verification["duration_s"],
            "verification": verification,
        })

    manifest_out = {
        "video_id": video_id,
        "generated_at": dt.datetime.now().isoformat(),
        "total_clips": len(rendered_clips),
        "dropped_candidates": dropped_candidates,
        "clips": rendered_clips,
    }
    (out_dir / "batch_manifest.json").write_text(json.dumps(manifest_out, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest_out


def main() -> int:
    parser = argparse.ArgumentParser(description="OpusClip-style Multi-Clip Engine for Mercado 930 Shorts")
    parser.add_argument("--video-id", default="", help="YouTube video ID (default: latest Coach Zuri live stream)")
    parser.add_argument("--out-dir", required=True, help="Output directory for rendered sample batch")
    parser.add_argument("--max-clips", type=int, default=5, help="Maximum clips to render (3-9)")
    parser.add_argument("--min-clips", type=int, default=3, help="Minimum clips to target")
    parser.add_argument("--vtt", default="", help="Optional local VTT transcript path")
    parser.add_argument("--offline", action="store_true", help="Disable network translation (offline fallback)")
    args = parser.parse_args()

    res = render_session_batch(
        video_id=args.video_id or None,
        out_dir=Path(args.out_dir),
        max_clips=max(3, min(9, args.max_clips)),
        min_clips=max(1, min(9, args.min_clips)),
        use_network_translation=not args.offline,
        vtt_path=Path(args.vtt) if args.vtt else None,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
