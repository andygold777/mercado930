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
import shutil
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
DEFAULT_MAX_DUR_S = 78.0
STRICT_MAX_SHORT_S = 59.0
MIN_GAP_BETWEEN_CLIPS_S = 15.0

# Visual chart-activity thresholds (TradingView dark-theme panels)
MIN_CHART_BRIGHT_RATIO = 0.010
MAX_CHART_BRIGHT_RATIO = 0.35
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
            r"\b(?:timer|paint\w*|candle\s+close|wait\s+for\s+the\s+close|two\s+minutes|30\s+seconds|on\s+my\s+mark)\b",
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
        "rule_id": "lot_size_fear_control",
        "intro_category": "risk_control",
        "patterns": (
            r"\b(?:lot\s+size\s+is\s+too\s+big|exit\s+early|fear\s+comes\s+from|risking\s+too\s+much)\b",
            r"\b(?:lot\s*size|risk\w*|fear|account|exit|trade)\b",
        ),
        "min_matches": 2,
        "hook_es": "¿LOTE MUY GRANDE? EL MIEDO TE SACA",
        "rule_card": "REGLA: Si tu lote es demasiado grande, el miedo te hace cerrar antes; calcula tu riesgo primero.",
        "apply_tomorrow": "Cómo aplicarlo mañana: ajusta el lote a tu cuenta antes de entrar para operar sin miedo.",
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
        "rule_id": "live_entry_execution",
        "intro_category": "confirmation",
        "patterns": (
            r"\b(?:entering\s+again|sell\s+again|buy\s+again|stay\s+in\s+the\s+trade|selling\s+nasdaq|buying\s+nasdaq|take\s+the\s+trade)\b",
            r"\b(?:pullback|nasdaq|nas\s*100|spx|us\s*30|sell|buy|entry|trade|candle|zone)\b",
        ),
        "min_matches": 2,
        "hook_es": "¿CUÁNDO REENTRAR EN VIVO SIN PERSEGUIR?",
        "rule_card": "REGLA: Espera el retroceso confirmado antes de ejecutar una nueva entrada en tendencia.",
        "apply_tomorrow": "Cómo aplicarlo mañana: prepara la zona y entra solo cuando el retroceso confirme.",
    },
    {
        "rule_id": "losing_day_discipline",
        "intro_category": "discipline",
        "patterns": (
            r"\b(?:losing\s+day|big\s+losing|when\s+to\s+stop|walk\s+away|drawdown)\b",
            r"\b(?:account|stop|day|money|trade|discipline|risk|lose)\b",
        ),
        "min_matches": 2,
        "hook_es": "¿NO SABES CUÁNDO PARAR EN UN DÍA ROJO?",
        "rule_card": "REGLA: Define tu límite de pérdida diaria antes de abrir; parar a tiempo salva tu cuenta.",
        "apply_tomorrow": "Cómo aplicarlo mañana: fija tu pérdida máxima diaria y cierra al alcanzarla.",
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
    r"three\s+steps\s+please|do\s+the\s+freaking\s+three\s+steps|"
    r"did\s+you\s+just\s+get\s+back|road\s+dog|put\s+a\s+(?:one|1)\s+in\s+the\s+chat|"
    r"type\s+a\s+(?:one|1)|my\s+mods|dropped\s+the\s+link|vgsurvival|bgsurvival|"
    r"hook\s+your\s+account|who's\s+in\s+the\s+chat|let\s+me\s+know\s+in\s+the\s+chat|"
    r"biggest\s+problem\s+is|what's\s+up,\s+[a-z]+|what's\s+up\s+(?:katie|bill|simon|jordan|road)|the\s+pam\s+is\s+where"
    r")\b",
    re.IGNORECASE,
)


# Strictly reject profit/return guarantees or income promises (owner compliance rule)
_PROFIT_PROMISE_RE = re.compile(
    r"\b(?:"
    r"(?:going\s+to\s+|gonna\s+|will\s+)?grow\s+(?:by\s+)?\d+\s*%\s*(?:a|per)\s+(?:day|week|month|year)|"
    r"\d+\s*%\s+a\s+day|"
    r"double\s+(?:your|the)\s+account|"
    r"triple\s+(?:your|the)\s+account|"
    r"make\s+\$?\d[\d,]*(?:\s*(?:a|per)\s+(?:day|week|month|hour))?|"
    r"make\s+\d+\s*%\s*(?:a|per)\s+(?:day|week|month)|"
    r"make\s+money\s+every\s+(?:single\s+)?day|"
    r"guarante\w*|"
    r"easy\s+money|free\s+money|get\s+rich|passive\s+income|"
    r"100\s*%\s+win|never\s+lose|can't\s+lose|cannot\s+lose|"
    r"every\s+(?:single\s+)?day\s+we\s+win|"
    r"we\s+always\s+win|always\s+win(?:ning)?|"
    r"win\s+every\s+(?:single\s+)?(?:day|time|trade|session)|"
    r"ganamos\s+todos\s+los\s+d[ií]as|siempre\s+ganamos|nunca\s+perdemos|"
    r"ganancia\s+garantizada|dinero\s+f[aá]cil"
    r")\b",
    re.IGNORECASE,
)

# Chat usernames / viewer shoutouts to strip from captions if they ever appear near boundaries
_CHAT_USERNAME_RE = re.compile(
    r"\b(?:what's\s+up,?\s+)?(?:road\s+dog|bill|simon|katie|jordan)\b[,.!?]?",
    re.IGNORECASE,
)

# Strict residual English words that must NEVER remain in Spanish captions
_RESIDUAL_EN_WORDS: frozenset[str] = frozenset({
    "let", "the", "and", "with", "this", "that", "what", "when", "where", "just",
    "guys", "look", "watch", "wait", "going", "here", "there", "right", "now",
    "into", "from", "your", "you", "are", "have", "been", "will", "would", "could",
    "should", "actually", "really", "very", "about", "because", "before", "after",
    "small", "big", "good", "bad", "sell", "buy", "trade", "trading", "chart",
    "candle", "candles", "volume", "squeeze", "confused", "mean", "get", "got",
    "see", "show", "thing", "stuff", "yeah", "yep", "okay", "back", "did", "was",
    "were", "not", "but", "for", "out", "off", "all", "any", "can", "our", "they",
    "them", "their", "his", "her", "she", "him", "who", "why", "how", "too",
    "much", "many", "some", "more", "most", "only", "still", "even", "down",
    "over", "under", "again", "stay", "keep", "make", "take", "give", "come",
    "know", "think", "want", "need", "feel", "call", "put", "set", "hit", "run",
    "try", "use", "work", "play", "move", "drop", "push", "pull", "hold", "close",
    "open", "high", "low", "long", "short", "next", "last", "first", "same",
    "other", "new", "old", "little", "way", "day", "time", "week", "year", "money",
    "price", "market", "account", "profit", "entry", "exit", "target", "level",
    "zone", "range", "trend", "setup", "signal", "rule", "risk", "order", "box",
    "boxes", "average", "drawdown", "pullback", "breakout", "retest",
    "cuz", "gonna", "wanna", "dont", "cant", "wont", "thats", "lets", "pretty",
    "wild", "horrible", "terrible", "practice", "difference", "timer", "paint", "coach",
})

_WHITELISTED_ES_UPPER: frozenset[str] = frozenset({
    "SPX", "SPX500", "NAS100", "US30", "ATM", "VG", "NY", "RECAP", "TP", "TP1", "TP2", "TP3", "CPI", "NFP", "FOMC", "PCE", "GDP",
})

# Extra check specifically on the opening 5 seconds (reject sales/promo/chat-question openings)
_BAD_OPENING_RE = re.compile(
    r"\b(?:get\s+yours|can\s+we\s+have\s+more\s+time|you\s+said|can\s+i\s+have\s+link|what\s+indicator\s+works|here's\s+the\s+trailer|head\s+over\s+to|go\s+to\s+the\s+website)\b",
    re.IGNORECASE,
)

_BAD_START_WORDS = frozenset({
    "a", "an", "and", "but", "so", "or", "because", "um", "uh", "yeah", "yep",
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
    (re.compile(r"\bcajero\s+autom[áa]tico\b", re.IGNORECASE), "ATM"),
    (re.compile(r"\bcajeros\s+autom[áa]ticos\b", re.IGNORECASE), "ATM"),
    (re.compile(r"\bstop\s+loss\b", re.IGNORECASE), "STOP_LOSS_KEEP"),
    (re.compile(r"\blot\s+size\b", re.IGNORECASE), "tamaño de lote"),
    (re.compile(r"\bdrawdown\b", re.IGNORECASE), "retroceso de cuenta"),
    (re.compile(r"\bconfused\b", re.IGNORECASE), "confundido"),
    (re.compile(r"\bvolume\b", re.IGNORECASE), "volumen"),
    (re.compile(r"\bsqueeze\b", re.IGNORECASE), "compresión"),
    (re.compile(r"\blet's\b", re.IGNORECASE), "vamos a"),
    (re.compile(r"\blet\b", re.IGNORECASE), "deja"),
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
    (re.compile(r"\bstop\b", re.IGNORECASE), "stop"),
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
    (re.compile(r"\bSTOP_LOSS_KEEP\b"), "stop loss"),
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
    return _deduplicate_rolling_vtt_words(words)


def _deduplicate_rolling_vtt_words(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove duplicated rolling n-grams emitted by YouTube auto-captions."""
    if len(words) < 3:
        return words
    out: list[dict[str, Any]] = []
    i = 0
    n = len(words)
    while i < n:
        skipped = False
        max_k = min(6, len(out), n - i)
        for k in range(max_k, 1, -1):
            prev_seq = [re.sub(r"[^a-z0-9]+", "", str(w["word"]).lower()) for w in out[-k:]]
            curr_seq = [re.sub(r"[^a-z0-9]+", "", str(words[i + m]["word"]).lower()) for m in range(k)]
            if prev_seq == curr_seq and any(prev_seq):
                dt_gap = float(words[i]["start"]) - float(out[-k]["start"])
                if dt_gap <= 4.5:
                    i += k
                    skipped = True
                    break
        if skipped:
            continue
        if out:
            prev_tok = re.sub(r"[^a-z0-9]+", "", str(out[-1]["word"]).lower())
            curr_tok = re.sub(r"[^a-z0-9]+", "", str(words[i]["word"]).lower())
            if prev_tok and prev_tok == curr_tok and (float(words[i]["start"]) - float(out[-1]["end"])) < 0.25:
                i += 1
                continue
        out.append(words[i])
        i += 1
    return out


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


def compute_trimmed_speech_metrics(
    all_words: list[dict[str, Any]],
    *,
    max_gap_s: float = 0.6,
    pad_s: float = 0.15,
) -> tuple[float, float, float, int]:
    """Compute active speech duration, active ratio, trimmed WPS, and >0.6s gap count."""
    if not all_words:
        return 0.0, 0.0, 0.0, 0
    t0 = float(all_words[0]["start"])
    t1 = float(all_words[-1]["end"])
    raw_dur = max(0.1, t1 - t0)
    trimmed_s = 0.0
    long_gaps = 0
    cur_start = float(all_words[0]["start"])
    cur_end = float(all_words[0]["end"])
    for w in all_words[1:]:
        ws = float(w["start"])
        we = float(w["end"])
        gap = ws - cur_end
        if gap > max_gap_s:
            trimmed_s += max(0.05, cur_end - cur_start) + min(gap, 2.0 * pad_s)
            long_gaps += 1
            cur_start = ws
            cur_end = max(ws, we)
        else:
            cur_end = max(cur_end, we)
    trimmed_s += max(0.05, cur_end - cur_start)
    active_ratio = min(1.0, trimmed_s / raw_dur)
    trimmed_wps = len(all_words) / max(1.0, trimmed_s)
    return round(trimmed_s, 3), round(active_ratio, 3), round(trimmed_wps, 3), long_gaps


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

    trimmed_speech_s, active_ratio, trimmed_wps, _long_gaps = compute_trimmed_speech_metrics(all_words)
    wps = trimmed_wps
    # Strictly reject profit/return promises (owner compliance: zero profit guarantees)
    if _PROFIT_PROMISE_RE.search(full_text):
        return {
            "total": 0.0,
            "rejected_reason": "profit_or_return_promise_detected",
            "breakdown": {"hook": 0, "teachable": 0, "boundary": 0, "energy": 0, "chart": 0},
        }

    # Strictly reject sales/promo pitches, viewer chat banter, or dead-air windows
    if (
        _SALES_PROMO_QA_RE.search(full_text)
        or len(all_words) < 50
        or trimmed_speech_s < 27.0
        or trimmed_wps < 1.45
        or active_ratio < 0.40
    ):
        return {
            "total": 0.0,
            "rejected_reason": "sales_promo_qa_or_low_speech_density",
            "breakdown": {"hook": 0, "teachable": 0, "boundary": 0, "energy": 0, "chart": 0},
        }

    # Verify the lesson's key trading concepts are actually explained (not mostly viewer small-talk)
    teaching_sents = sum(
        1
        for s in window_sents
        if _TEACHABLE_CONCEPT_RE.search(s["text"]) or _CHART_ACTION_RE.search(s["text"])
    )
    teaching_ratio = teaching_sents / max(1, len(window_sents))
    if teaching_ratio < 0.24:
        return {
            "total": 0.0,
            "rejected_reason": "low_teaching_ratio_chat_banter",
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

    if teachable_score < 8.0 or (chart_score < 4.5 and teachable_score < 14.0):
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


# Strict mapping from clip rule_id to semantically compatible non-excluded ES intros
_RULE_ALLOWED_INTROS: dict[str, tuple[str, ...]] = {
    "three_assets_open_sync": ("intro_hook_confirmation_b02_es.mp4", "intro_hook_confirmation_b03_es.mp4"),
    "spx_nas_confirmation_pair": ("intro_hook_confirmation_b02_es.mp4", "intro_hook_confirmation_b03_es.mp4"),
    "pullback_retest_patience": ("intro_hook_discipline_b02_es.mp4", "intro_hook_confirmation_b03_es.mp4"),
    "live_entry_execution": ("intro_hook_confirmation_b03_es.mp4", "intro_hook_discipline_b02_es.mp4"),
    "wait_candle_timer_close": ("intro_hook_discipline_b02_es.mp4", "intro_hook_confirmation_b03_es.mp4"),
    "tiny_range_refuse_trade": ("intro_hook_discipline_b02_es.mp4",),
    "pass_setup_even_if_hits_tp": ("intro_hook_discipline_b02_es.mp4",),
    "breakout_structure_levels": ("intro_hook_confirmation_b03_es.mp4",),
    "lot_size_fear_control": ("intro_hook_risk_control_b04_es.mp4",),
    "risk_one_percent_sizing": ("intro_hook_risk_control_b04_es.mp4",),
    "stop_loss_zone_placement": ("intro_hook_risk_control_b04_es.mp4",),
    "avoid_overtrading_greed": ("intro_hook_discipline_b04_es.mp4",),
    "losing_day_discipline": ("intro_hook_discipline_b04_es.mp4",),
    "tight_range_protect_capital": ("intro_hook_discipline_b04_es.mp4",),
    "discipline_follow_plan": ("intro_hook_discipline_b04_es.mp4", "intro_hook_discipline_b02_es.mp4"),
    # Dead-volume demo clips must NEVER use "Esperar también es operar bien" or "regla de disciplina" mismatch
    "low_volume_stay_demo": (),
}


def select_semantically_matched_intro_for_clip(clip: dict[str, Any]) -> dict[str, Any] | None:
    """Return a non-excluded ES intro avatar whose spoken promise strictly matches the clip's rule and transcript."""
    rule_id = str((clip.get("lesson_info") or {}).get("rule_id") or "")
    allowed_files = _RULE_ALLOWED_INTROS.get(rule_id, ())
    if not allowed_files:
        return None
    text_en = str(clip.get("text_en") or "")
    pool_by_file: dict[str, dict[str, Any]] = {}
    for cat, variants in cu.INTRO_CLIP_POOL.items():
        for item in variants:
            pool_by_file[item["file"]] = {**item, "category": cat}

    for fname in allowed_files:
        if fname in cu.EXCLUDED_AVATAR_CLIPS:
            continue
        spec = pool_by_file.get(fname)
        if not spec:
            continue
        fpath = cu.AVATARS_DIR / fname
        if not fpath.is_file():
            continue
        if select_matching_outro_for_blazer(spec["blazer"]) is None:
            continue
        promise = spec.get("promise") or {}
        req_groups = promise.get("required_groups") or ()
        forb = promise.get("forbidden_patterns") or ()
        if any(re.search(fp, text_en, re.IGNORECASE) for fp in forb):
            continue
        if req_groups and not all(re.search(rg, text_en, re.IGNORECASE) for rg in req_groups):
            continue
        return {
            "file": fname,
            "path": str(fpath),
            "blazer": spec["blazer"],
            "category": spec["category"],
            "spoken_es": spec.get("spoken_es", ""),
        }
    return None


def select_matching_outro_for_blazer(
    blazer_id: str,
    preferred_cta_id: str | None = None,
) -> dict[str, Any] | None:
    """Return a non-excluded ES outro avatar with the EXACT same blazer as the Rank #1 intro."""
    ordered_cats: list[str] = []
    if preferred_cta_id and preferred_cta_id in cu.OUTRO_CLIP_POOL:
        ordered_cats.append(preferred_cta_id)
    for cat in cu.OUTRO_CLIP_POOL.keys():
        if cat not in ordered_cats:
            ordered_cats.append(cat)

    for cat in ordered_cats:
        for item in cu.OUTRO_CLIP_POOL.get(cat, ()):
            if item["file"] in cu.EXCLUDED_AVATAR_CLIPS:
                continue
            if item.get("blazer") != blazer_id:
                continue
            fpath = cu.AVATARS_DIR / item["file"]
            if fpath.is_file():
                return {
                    "file": item["file"],
                    "path": str(fpath),
                    "blazer": item["blazer"],
                    "cta_id": cat,
                    "spoken_es": item.get("spoken_es", ""),
                }
    return None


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
    max_per_rule: int = 1,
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
            if j > i and (float(sentences[j]["start"]) - float(sentences[j - 1]["end"])) > 10.0:
                break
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

    # Select non-overlapping moments (strictly unique rule_id by default; backup candidates allowed before visual gate)
    selected: list[dict[str, Any]] = []
    rule_counts: dict[str, int] = {}
    for cand in candidates:
        if len(selected) >= max_clips:
            break
        rid = str(cand["lesson_info"]["rule_id"])
        if rule_counts.get(rid, 0) >= max_per_rule:
            continue
        overlaps = any(
            not (cand["end_s"] + min_gap_s <= prev["start_s"] or cand["start_s"] >= prev["end_s"] + min_gap_s)
            for prev in selected
        )
        if overlaps:
            continue
        rule_counts[rid] = rule_counts.get(rid, 0) + 1
        selected.append(cand)

    # Enrich each candidate with panels & STRICT clip-grounded semantic intro check
    for idx, clip in enumerate(selected):
        top_p, bot_p = infer_panels_for_text(clip["text_en"], idx)
        clip["top_panel"] = top_p
        clip["bottom_panel"] = bot_p
        clip["intro_match"] = select_semantically_matched_intro_for_clip(clip)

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
    max_bright_ratio: float = MAX_CHART_BRIGHT_RATIO,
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

    top_max_b = max(s[0] for s in top_scores)
    bot_max_b = max(s[0] for s in bot_scores)
    top_ok = top_b >= min_bright_ratio and top_max_b <= max_bright_ratio and top_e >= min_edge_energy
    bot_ok = bot_b >= min_bright_ratio and bot_max_b <= max_bright_ratio and bot_e >= min_edge_energy
    passed = top_ok and bot_ok
    reason = "ok"
    if not passed:
        if top_max_b > max_bright_ratio or bot_max_b > max_bright_ratio:
            reason = f"bright_webpage_or_non_chart_screen(top_max={top_max_b:.2f},bot_max={bot_max_b:.2f})"
        else:
            reason = f"dark_or_empty_chart_panel(top_ok={top_ok},bot_ok={bot_ok})"
    return {
        "passed": passed,
        "reason": reason,
        "top": {"panel": top_panel, "bright_ratio": round(top_b, 4), "edge_energy": round(top_e, 3), "ok": top_ok},
        "bottom": {"panel": bottom_panel, "bright_ratio": round(bot_b, 4), "edge_energy": round(bot_e, 3), "ok": bot_ok},
    }


# ---------------------------------------------------------------------------
# 4. Spanish Translation, Strict Compliance Scrubbing & Teasers
# ---------------------------------------------------------------------------
def scrub_spanish_copy(text: str) -> str:
    """Scrub English leaks and enforce Mercado 930 Spanish copy compliance."""
    out = (text or "").strip()
    out = re.sub(r"\[\s*_+\s*\]|\[\s*$|\b_+\]", "", out)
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


_GLOSSARY_PLACEHOLDERS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (re.compile(r"\bspx\s*500\b", re.IGNORECASE), "ZXSPX500ZX", "SPX500"),
    (re.compile(r"\bspx\b", re.IGNORECASE), "ZXSPXZX", "SPX"),
    (re.compile(r"\b(?:nas\s*100|nasdaq|naz)\b", re.IGNORECASE), "ZXNAS100ZX", "NAS100"),
    (re.compile(r"\bus\s*30\b", re.IGNORECASE), "ZXUS30ZX", "US30"),
    (re.compile(r"\batm\b", re.IGNORECASE), "ZXATMZX", "ATM"),
    (re.compile(r"\bstop\s+loss\b", re.IGNORECASE), "ZXSTOPLOSSZX", "stop loss"),
    (re.compile(r"\b(?:vg|bg)\b", re.IGNORECASE), "ZXVGZX", "VG"),
)


def _protect_trading_glossary(text: str) -> str:
    out = _CHAT_USERNAME_RE.sub("", text or "")
    out = re.sub(r"\s+", " ", out).strip()
    for pat, token, _ in _GLOSSARY_PLACEHOLDERS:
        out = pat.sub(token, out)
    return out


def _restore_trading_glossary(text: str) -> str:
    out = text or ""
    for _, token, canonical in _GLOSSARY_PLACEHOLDERS:
        out = re.sub(re.escape(token), canonical, out, flags=re.IGNORECASE)
    return out


def find_residual_english_words(text_es: str) -> list[str]:
    """Return any forbidden leftover English words in Spanish caption text."""
    leaks: list[str] = []
    masked = re.sub(r"\bstop\s+loss\b", "", text_es or "", flags=re.IGNORECASE)
    for raw_tok in re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9']+", masked):
        if raw_tok.upper() in _WHITELISTED_ES_UPPER:
            continue
        low = raw_tok.lower().strip("'")
        if low in _RESIDUAL_EN_WORDS:
            leaks.append(raw_tok)
    return leaks


def _google_translate_en_es(text: str, *, timeout: int = 8) -> str:
    try:
        import requests

        resp = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": "en", "tl": "es", "dt": "t", "q": text},
            timeout=timeout,
        )
        if resp.status_code == 200:
            data = resp.json()
            return "".join(seg[0] for seg in data[0] if seg and seg[0])
    except Exception:
        pass
    return ""


def translate_en_to_es(text: str, *, use_network: bool = True) -> str:
    """Translate Coach Zuri's English speech to punchy, compliant Spanish with glossary protection."""
    raw = re.sub(r"\s+", " ", (text or "").strip())
    if not raw:
        return ""

    protected = _protect_trading_glossary(raw)
    if not protected:
        return ""

    translated = _google_translate_en_es(protected, timeout=8) if use_network else ""
    if not translated:
        translated = protected

    restored = _restore_trading_glossary(translated)
    cleaned = scrub_spanish_copy(restored)

    leaks = find_residual_english_words(cleaned)
    if leaks:
        for bad in leaks:
            cleaned = re.sub(r"\b" + re.escape(bad) + r"\b", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,;:-")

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
    prot_lines = [_protect_trading_glossary(ln) for ln in en_lines]
    es_lines: list[str] = []
    if use_network and prot_lines:
        joined = "\n".join(prot_lines)
        full_es = _google_translate_en_es(joined, timeout=12)
        if full_es:
            split_es = [ln.strip() for ln in full_es.splitlines() if ln.strip()]
            if len(split_es) == len(en_lines):
                es_lines = [scrub_spanish_copy(_restore_trading_glossary(ln)) for ln in split_es]

    if len(es_lines) != len(en_lines):
        es_lines = [translate_en_to_es(ln, use_network=use_network) for ln in en_lines]

    cues: list[dict[str, Any]] = []
    for ch, en_txt, es_txt in zip(chunks, en_lines, es_lines):
        t0 = float(ch[0]["start"])
        t1 = max(t0 + 0.35, float(ch[-1]["end"]))
        clean_es = scrub_spanish_copy(_restore_trading_glossary(es_txt))
        leaks = find_residual_english_words(clean_es)
        if leaks and use_network:
            clean_es = translate_en_to_es(en_txt, use_network=True)
            leaks = find_residual_english_words(clean_es)
        if leaks:
            for bad in leaks:
                clean_es = re.sub(r"\b" + re.escape(bad) + r"\b", "", clean_es, flags=re.IGNORECASE)
            clean_es = re.sub(r"\s+", " ", clean_es).strip(" ,;:-")
        clean_es = _strip_residual_en_tokens(clean_es) or "Observa la confirmación en vivo."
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


def render_reaction_card_png(
    reaction_card: dict[str, Any],
    template: dict[str, Any],
    out_png: Path,
) -> Path:
    """Render a credited viral-trend quote card overlaid for the first ~3.2s (transformative commentary)."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    f_badge = zlc._load_font(24, bold=True)
    f_claim = zlc._load_font(36, bold=True)
    f_credit = zlc._load_font(22, bold=True)

    accent = template["accent_rgb"]
    label = str(reaction_card.get("response_label_es") or "REACCIÓN • REGLA DE ZURI").strip().upper()
    claim = str(reaction_card.get("claim_es") or "").strip()
    if claim and not claim.startswith(('"', "«", "“")):
        claim = f"“{claim}”"
    credit = str(
        reaction_card.get("credit_line")
        or f"Tendencia · {reaction_card.get('author_handle', '')}"
    ).strip()

    import textwrap
    lines = textwrap.wrap(claim, width=32)[:3]
    card_h = 148 + len(lines) * 46
    y0 = 600
    draw.rounded_rectangle(
        [52, y0, W - 52, y0 + card_h],
        radius=26,
        fill=(14, 16, 24, 242),
        outline=accent + (255,),
        width=4,
    )
    draw.text((W // 2, y0 + 22), label, font=f_badge, fill=accent + (255,), anchor="mt")
    cy = y0 + 68
    for ln in lines:
        draw.text((W // 2, cy), ln, font=f_claim, fill=(255, 255, 255, 255), anchor="mt")
        cy += 46
    draw.text((W // 2, y0 + card_h - 46), credit, font=f_credit, fill=(195, 210, 225, 245), anchor="mt")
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
# 6. Dead-Air Jump Cuts, Animated Ping-Pong PiP, Energetic Rendering & Verification
# ---------------------------------------------------------------------------
def detect_speech_intervals(
    media_path: Path,
    *,
    noise_db: float = -32.0,
    min_silence_s: float = 0.60,
    pad_s: float = 0.15,
) -> list[tuple[float, float]]:
    """Detect non-silent speech intervals via ffmpeg silencedetect, removing gaps > min_silence_s."""
    info = zlc.probe_streams(media_path)
    total_dur = max(0.1, float(info.get("duration") or 0.0))
    proc = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-i", str(media_path),
            "-af", f"silencedetect=noise={noise_db}dB:d={min_silence_s:.2f}",
            "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
        timeout=90,
    )
    silences: list[tuple[float, float]] = []
    cur_start: float | None = None
    for line in proc.stderr.splitlines():
        m_st = re.search(r"silence_start:\s*([\d.]+)", line)
        if m_st:
            cur_start = float(m_st.group(1))
        m_en = re.search(r"silence_end:\s*([\d.]+)", line)
        if m_en and cur_start is not None:
            silences.append((cur_start, float(m_en.group(1))))
            cur_start = None
    if cur_start is not None:
        silences.append((cur_start, total_dur))

    speech: list[tuple[float, float]] = []
    cursor = 0.0
    for s_st, s_en in silences:
        if s_st > cursor + 0.05:
            speech.append((cursor, s_st))
        cursor = max(cursor, s_en)
    if total_dur > cursor + 0.05:
        speech.append((cursor, total_dur))

    if not speech:
        return [(0.0, total_dur)]

    padded: list[tuple[float, float]] = []
    for a, b in speech:
        pa = max(0.0, a - pad_s)
        pb = min(total_dur, b + pad_s)
        if padded and pa <= padded[-1][1] + 0.08:
            padded[-1] = (padded[-1][0], max(padded[-1][1], pb))
        else:
            padded.append((round(pa, 3), round(pb, 3)))
    return [(round(a, 3), round(b, 3)) for a, b in padded if (b - a) >= 0.18]


def trim_dead_air_jump_cuts(
    src_mp4: Path,
    out_mp4: Path,
    *,
    noise_db: float = -32.0,
    min_silence_s: float = 0.60,
    pad_s: float = 0.15,
    max_out_dur_s: float = 51.0,
    editorial_cuts: list[dict[str, float]] | None = None,
    preserve_end_tail_s: float = 0.0,
) -> tuple[Path, list[tuple[float, float, float, float]], float]:
    """Physically jump-cut dead-air silences > min_silence_s and return (out_mp4, timeline_map, dur_s)."""
    intervals = detect_speech_intervals(
        src_mp4, noise_db=noise_db, min_silence_s=min_silence_s, pad_s=pad_s
    )
    for cut in editorial_cuts or []:
        ca, cb = float(cut["start_s"]), float(cut["end_s"])
        kept: list[tuple[float, float]] = []
        for a, b in intervals:
            if cb <= a or ca >= b:
                kept.append((a, b))
                continue
            if ca > a:
                kept.append((a, round(ca, 3)))
            if cb < b:
                kept.append((round(cb, 3), b))
        intervals = [(a, b) for a, b in kept if b - a >= 0.05]
        if not intervals:
            raise ValueError("Editorial cuts removed the entire clip")
    if preserve_end_tail_s > 0 and intervals:
        a, b = intervals[-1]
        total = float(zlc.probe_streams(src_mp4).get("duration") or b)
        tail = min(0.75, float(preserve_end_tail_s))
        intervals[-1] = (a, round(min(total, b + max(0.0, tail - pad_s)), 3))

    chosen: list[tuple[float, float]] = []
    acc = 0.0
    for a, b in intervals:
        seg_d = b - a
        if acc + seg_d <= max_out_dur_s:
            chosen.append((a, b))
            acc += seg_d
        else:
            rem = max_out_dur_s - acc
            if rem >= 0.50:
                chosen.append((a, round(a + rem, 3)))
                acc += rem
            break
    if not chosen:
        chosen = [(0.0, min(max_out_dur_s, float(zlc.probe_streams(src_mp4).get("duration") or 10.0)))]

    timeline_map: list[tuple[float, float, float, float]] = []
    fc_parts: list[str] = []
    concat_refs: list[str] = []
    new_cursor = 0.0
    for idx, (a, b) in enumerate(chosen):
        seg_d = max(0.05, b - a)
        fade_out_st = max(0.0, seg_d - 0.015)
        fc_parts.append(
            f"[0:v]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS,fps={FPS}[v{idx}];"
        )
        fc_parts.append(
            f"[0:a]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d=0.015,afade=t=out:st={fade_out_st:.3f}:d=0.015[a{idx}];"
        )
        concat_refs.append(f"[v{idx}][a{idx}]")
        timeline_map.append((a, b, round(new_cursor, 3), round(new_cursor + seg_d, 3)))
        new_cursor += seg_d

    fc = "".join(fc_parts) + f"{''.join(concat_refs)}concat=n={len(chosen)}:v=1:a=1[vout][aout]"
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y",
        "-i", str(src_mp4),
        "-filter_complex", fc,
        "-map", "[vout]",
        "-map", "[aout]",
        "-r", str(FPS),
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "48000",
        "-ac", "2",
        str(out_mp4),
    ]
    zlc._run(cmd, timeout=240)
    return out_mp4, timeline_map, round(new_cursor, 3)


def remap_words_for_jump_cuts(
    words: list[dict[str, Any]],
    clip_start: float,
    timeline_map: list[tuple[float, float, float, float]],
) -> list[dict[str, Any]]:
    """Remap word timestamps from the original clip into the jump-cut timeline."""
    remapped: list[dict[str, Any]] = []
    for w in words:
        rel_s = float(w["start"]) - clip_start
        rel_e = float(w["end"]) - clip_start
        mid = 0.5 * (rel_s + rel_e)
        for orig_s, orig_e, new_s, new_e in timeline_map:
            if orig_s - 0.12 <= mid <= orig_e + 0.12:
                ns = max(new_s, new_s + (rel_s - orig_s))
                ne = min(new_e, max(ns + 0.06, new_s + (rel_e - orig_s)))
                remapped.append({
                    "start": round(ns, 3),
                    "end": round(ne, 3),
                    "word": str(w["word"]).strip(),
                })
                break
    return remapped


def build_pingpong_reaction_pip(src_mp4: Path, out_mp4: Path) -> Path:
    """Create a seamless ping-pong animated Andres reaction PiP (zero static frames, zero loop jump)."""
    if out_mp4.is_file() and out_mp4.stat().st_size > 100_000:
        return out_mp4
    info = zlc.probe_streams(src_mp4)
    dur = max(2.0, min(9.6, float(info.get("duration") or 9.6) - 0.15))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    fc = (
        f"[0:v]trim=0:{dur:.3f},setpts=PTS-STARTPTS,fps={FPS},"
        f"scale={zlc.REACT_PIP_W}:{zlc.REACT_PIP_H}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={zlc.REACT_PIP_W}:{zlc.REACT_PIP_H},split=2[fwd][rev_src];"
        f"[rev_src]reverse,trim=0.15:{max(0.5, dur - 0.15):.3f},setpts=PTS-STARTPTS[rev];"
        f"[fwd][rev]concat=n=2:v=1:a=0,format=yuv420p[vout]"
    )
    cmd = [
        "ffmpeg", "-y",
        "-an", "-i", str(src_mp4),
        "-filter_complex", fc,
        "-map", "[vout]",
        "-r", str(FPS),
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        str(out_mp4),
    ]
    zlc._run(cmd, timeout=120)
    return out_mp4


def prepare_active_start_reaction_pip(pingpong: Path, out_mp4: Path) -> Path:
    """Rotate a seamless reaction loop so the cut from the intro lands on visible motion."""
    import numpy as np

    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(pingpong), "-an",
        "-vf", "scale=64:80,format=gray", "-f", "rawvideo", "-",
    ])
    frames = np.frombuffer(raw, dtype=np.uint8)
    if frames.size == 0 or frames.size % (64 * 80):
        return pingpong
    frames = frames.reshape(-1, 80, 64).astype(np.float32)
    n = len(frames)
    # Only search the forward half, where the source loop has its natural forward motion.
    half = max(1, n // 2)
    window = FPS

    def score(i: int) -> float:
        if i + window >= n:
            return 0.0
        early = float(np.abs(frames[i + FPS // 5] - frames[i]).mean())
        mid = float(np.abs(frames[i + FPS // 2] - frames[i]).mean())
        late = float(np.abs(frames[i + window] - frames[i + FPS // 2]).mean())
        return 2.0 * early + mid + 0.5 * late

    candidates = list(range(0, max(1, half - window), 5))
    best = max(candidates, key=score, default=0)
    if best == 0 or score(best) <= score(0) * 1.25:
        return pingpong

    fc = (
        f"[0:v]setpts=PTS-STARTPTS,fps={FPS},split=2[a][b];"
        f"[a]trim=start_frame={best},setpts=PTS-STARTPTS[tail];"
        f"[b]trim=end_frame={best},setpts=PTS-STARTPTS[head];"
        f"[tail][head]concat=n=2:v=1:a=0,format=yuv420p[v]"
    )
    zlc._run([
        "ffmpeg", "-y", "-i", str(pingpong), "-filter_complex", fc,
        "-map", "[v]", "-an", "-r", str(FPS),
        "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        str(out_mp4),
    ], timeout=180)
    return out_mp4


def _panel_base_and_zoom_chains(panel_key: str) -> tuple[str, str]:
    """Return static-dimension base and 1.06x punch-in zoom chains (zero dynamic crop glitches/black flashes)."""
    base_crop = zlc._panel_crop_expr(panel_key)
    panel_h = zlc.REACT_PANEL_H
    base_chain = (
        f"{base_crop},"
        f"scale={W}:{panel_h}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={W}:{panel_h}"
    )
    zoom_w = int(round(W * 1.06))
    zoom_h = int(round(panel_h * 1.06))
    zoom_chain = (
        f"{base_crop},"
        f"scale={zoom_w}:{zoom_h}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={W}:{panel_h}:x='(iw-{W})/2':y='(ih-{panel_h})/2'"
    )
    return base_chain, zoom_chain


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
    end_hold_s: float = 0.0,
    audio_end_fade_s: float = 0.28,
) -> Path:
    speech_dur = max(1.0, float(dur_s))
    hold_s = max(0.0, float(end_hold_s))
    total_dur = speech_dur + hold_s

    # Soft whoosh ONLY at punch-in zooms during active speech (ZERO beeps / chimes / thumps)
    sfx_events: list[tuple[float, str, float | None]] = []
    for t_mark in (6.0, 20.0, 34.0):
        if t_mark < speech_dur - 3.5:
            sfx_events.append((t_mark, "whoosh", -26.0))

    sfx_wav = afx.build_sfx_track(total_dur, sfx_events, work / "sfx_track.wav")

    top_base, top_zoom = _panel_base_and_zoom_chains(top_panel)
    bot_base, bot_zoom = _panel_base_and_zoom_chains(bottom_panel)
    top_y = zlc.REACT_TOP_PANEL_Y
    bot_y = zlc.REACT_BOTTOM_PANEL_Y
    div_y = zlc.REACT_DIVIDER_Y
    prog_hex = template["progress_hex"]
    fade_d = max(0.01, float(audio_end_fade_s))
    fade_st = max(0.0, speech_dur - fade_d)

    cmd = [
        "ffmpeg", "-y",
        "-i", str(video_src),
        "-an", "-stream_loop", "-1", "-i", str(reaction_pip_video),
        "-loop", "1", "-t", f"{total_dur:.3f}", "-i", str(frame_png),
        "-loop", "1", "-t", f"{total_dur:.3f}", "-i", str(hook_png),
        "-loop", "1", "-t", f"{total_dur:.3f}", "-i", str(teaser_png),
        "-i", str(sfx_wav),
    ]

    hook_ov = (
        f"[v_prog][3:v]overlay=0:0:enable='between(t,0.0,3.0)'[v_h];"
        if show_hook_flash
        else "[v_prog]copy[v_h];"
    )
    teaser_start = max(0.0, speech_dur - 2.2)
    teaser_ov = (
        f"[v_h][4:v]overlay=0:0:enable='gte(t,{teaser_start:.3f})'[v_t];"
        if show_teaser
        else "[v_h]copy[v_t];"
    )

    ass_esc = zlc._escape_ass_path(ass_path)
    prog_bar = (
        f"color=c={prog_hex}:s={W}x6:r={FPS}:d={total_dur:.3f}[pbar];"
        rf"[v_frame][pbar]overlay=x='-W + W*min(1\,t/{max(0.1, total_dur):.3f})':y={div_y}[v_prog];"
    )

    tpad_expr = f",tpad=stop_mode=clone:stop_duration={hold_s:.3f}" if hold_s > 0.01 else ""
    apad_expr = f",apad=pad_dur={hold_s:.3f}" if hold_s > 0.01 else ""

    vf = (
        f"color=c=#07090E:s={W}x{H}:r={FPS}:d={total_dur:.3f}[base];"
        f"[0:v]trim=0:{speech_dur:.3f},setpts=PTS-STARTPTS,fps={FPS}{tpad_expr},"
        f"split=4[vt1][vt2][vb1][vb2];"
        f"[vt1]{top_base}[vtop_b];"
        f"[vt2]{top_zoom}[vtop_z];"
        f"[vtop_b][vtop_z]overlay=0:0:enable='between(mod(t,14),6.0,8.2)'[vtop];"
        f"[vb1]{bot_base}[vbot_b];"
        f"[vb2]{bot_zoom}[vbot_z];"
        f"[vbot_b][vbot_z]overlay=0:0:enable='between(mod(t,14),11.0,13.2)'[vbot];"
        f"[base][vtop]overlay=0:{top_y}[c1];"
        f"[c1][vbot]overlay=0:{bot_y}[c2];"
        f"[1:v]trim=0:{total_dur:.3f},setpts=PTS-STARTPTS,fps={FPS},"
        f"scale={zlc.REACT_PIP_W}:{zlc.REACT_PIP_H}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={zlc.REACT_PIP_W}:{zlc.REACT_PIP_H}[vpip];"
        f"[c2][vpip]overlay={zlc.REACT_PIP_X}:{zlc.REACT_PIP_Y}[c3];"
        f"[c3][2:v]overlay=0:0[v_frame];"
        f"{prog_bar}"
        f"{hook_ov}"
        f"{teaser_ov}"
        f"[v_t]ass='{ass_esc}',format=yuv420p[vout]"
    )

    room_tone_mix = ""
    if hold_s > 0.01:
        rt_fade_in = max(0.0, speech_dur - 0.25)
        rt_fade_out = max(0.0, total_dur - 0.25)
        room_tone_mix = (
            f"anoisesrc=d={total_dur:.3f}:c=pink:r=48000:a=0.0028,"
            f"highpass=f=70,lowpass=f=420,"
            f"afade=t=in:st={rt_fade_in:.3f}:d=0.25,"
            f"afade=t=out:st={rt_fade_out:.3f}:d=0.25,"
            f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[roomtone];"
        )
        amix_line = "[voice][sfx][roomtone]amix=inputs=3:duration=first:dropout_transition=0[aout]"
    else:
        amix_line = "[voice][sfx]amix=inputs=2:duration=first:dropout_transition=0[aout]"

    af = (
        f"[0:a]atrim=0:{speech_dur:.3f},asetpts=PTS-STARTPTS,"
        f"highpass=f=85,acompressor=threshold=-18dB:ratio=3:attack=5:release=80,"
        f"loudnorm=I=-14:TP=-1.5:LRA=9,"
        f"afade=t=out:st={fade_st:.3f}:d={fade_d:.3f}{apad_expr},"
        f"atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS,"
        f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[voice];"
        f"[5:a]atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS,volume=0.70,"
        f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[sfx];"
        f"{room_tone_mix}"
        f"{amix_line}"
    )

    cmd.extend([
        "-filter_complex", f"{vf};{af}",
        "-map", "[vout]",
        "-map", "[aout]",
        "-t", f"{total_dur:.3f}",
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
            f"[0:v]setpts=PTS-STARTPTS,fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={W}:{H},trim=0:{dur:.6f},setpts=PTS-STARTPTS[v0];"
            f"[v0][1:v]overlay=0:0,format=yuv420p[vout];"
            f"[0:a]asetpts=PTS-STARTPTS,aresample=async=1:first_pts=0,"
            f"loudnorm=I=-14:TP=-1.5:LRA=9,"
            f"atrim=0:{dur:.6f},asetpts=PTS-STARTPTS,"
            f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[aout]"
        ),
        "-map", "[vout]",
        "-map", "[aout]",
        "-t", f"{dur:.6f}",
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


def _locked_video_duration(path: Path) -> float:
    """Use the video stream's frame count, not a possibly longer container/audio duration."""
    proc = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=duration,nb_frames,avg_frame_rate",
            "-of", "json", str(path),
        ],
        capture_output=True, text=True, timeout=30,
    )
    try:
        stream = (json.loads(proc.stdout or "{}").get("streams") or [{}])[0]
        dur = float(stream.get("duration") or 0.0)
        if dur <= 0:
            num, den = str(stream.get("avg_frame_rate") or "0/1").split("/")
            dur = float(stream.get("nb_frames") or 0) / (float(num) / float(den))
    except (ValueError, TypeError, ZeroDivisionError, json.JSONDecodeError):
        dur = 0.0
    if dur <= 0:
        dur = float(zlc.probe_streams(path).get("duration") or 0.0)
    return max(1, int(round(dur * FPS))) / FPS


def _concat_segments_clean(parts: list[Path], out_mp4: Path) -> Path:
    """Concatenate segments with per-part video/audio duration locking to prevent AAC priming A/V drift."""
    inputs: list[str] = []
    prep_chains: list[str] = []
    v_refs: list[str] = []
    for idx, p in enumerate(parts):
        part_dur = _locked_video_duration(p)
        part_frames = max(1, int(round(part_dur * FPS)))
        inputs.extend(["-i", str(p)])
        prep_chains.append(
            f"[{idx}:v]setpts=PTS-STARTPTS,fps={FPS},trim=end_frame={part_frames},"
            f"setpts=PTS-STARTPTS,format=yuv420p[v{idx}];"
            f"[{idx}:a]atrim=0:{part_dur:.6f},asetpts=PTS-STARTPTS,"
            f"aresample=48000:async=1:first_pts=0,apad=whole_dur={part_dur:.6f},"
            f"atrim=0:{part_dur:.6f},asetpts=PTS-STARTPTS,"
            f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[a{idx}];"
        )
        v_refs.append(f"[v{idx}][a{idx}]")
    fc = f"{''.join(prep_chains)}{''.join(v_refs)}concat=n={len(parts)}:v=1:a=1[vout][aout]"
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


def measure_pip_face_motion(
    mp4_path: Path,
    *,
    start_offset_s: float = 4.0,
    end_limit_s: float | None = None,
    work_dir: Path | None = None,
) -> dict[str, Any]:
    """Measure pixel motion strictly inside Andres's face bbox (x=80..290, y=1300..1530) across 4 windows."""
    info = zlc.probe_streams(mp4_path)
    dur = float(info.get("duration") or 0.0)
    hi = min(dur - 1.2, end_limit_s if end_limit_s is not None else dur - 2.0)
    lo = min(max(1.0, start_offset_s), max(1.0, hi - 3.0))
    span = max(1.0, hi - lo)
    sample_times = [round(lo + span * frac, 2) for frac in (0.05, 0.35, 0.65, 0.90)]
    tmp_root = work_dir or (mp4_path.parent / "_face_chk")
    tmp_root.mkdir(parents=True, exist_ok=True)
    diffs: list[float] = []
    for idx, ts in enumerate(sample_times):
        p1 = tmp_root / f"{mp4_path.stem}_m{idx}_a.png"
        p2 = tmp_root / f"{mp4_path.stem}_m{idx}_b.png"
        subprocess.run(
            ["ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(mp4_path), "-frames:v", "1", str(p1)],
            capture_output=True, text=True, timeout=30,
        )
        subprocess.run(
            ["ffmpeg", "-y", "-ss", f"{ts + 0.60:.2f}", "-i", str(mp4_path), "-frames:v", "1", str(p2)],
            capture_output=True, text=True, timeout=30,
        )
        if p1.is_file() and p2.is_file():
            a = np.asarray(Image.open(p1).convert("RGB"), dtype=np.float32)[1300:1530, 80:290]
            b = np.asarray(Image.open(p2).convert("RGB"), dtype=np.float32)[1300:1530, 80:290]
            diffs.append(round(float(np.abs(b - a).mean()), 3))
            p1.unlink(missing_ok=True)
            p2.unlink(missing_ok=True)
    min_diff = min(diffs) if diffs else 0.0
    mean_diff = round(sum(diffs) / len(diffs), 3) if diffs else 0.0
    return {"samples": diffs, "min_diff": min_diff, "mean_diff": mean_diff, "passed": min_diff >= 2.5 and mean_diff >= 4.0}


def measure_raw_pip_motion(
    raw_pip_path: Path,
    *,
    min_mean_diff: float = 3.0,
    min_pair_diff: float = 1.2,
    work_dir: Path | None = None,
) -> dict[str, Any]:
    """Measure frame-differencing pixel motion directly on the RAW PiP source before overlays/zoom."""
    raw_pip_path = Path(raw_pip_path)
    if not raw_pip_path.is_file():
        return {"samples": [], "min_diff": 0.0, "mean_diff": 0.0, "passed": False, "reason": "missing_file"}
    info = zlc.probe_streams(raw_pip_path)
    dur = float(info.get("duration") or 0.0)
    if not info.get("has_video") or dur < 1.5:
        return {"samples": [], "min_diff": 0.0, "mean_diff": 0.0, "passed": False, "reason": "too_short"}

    tmp_root = work_dir or (raw_pip_path.parent / "_raw_pip_chk")
    tmp_root.mkdir(parents=True, exist_ok=True)
    lo = 0.3
    hi = max(lo + 0.8, dur - 0.3)
    stamps = [round(lo + (hi - lo) * i / 5.0, 3) for i in range(6)]
    frames: list[np.ndarray] = []
    for idx, ts in enumerate(stamps):
        fp = tmp_root / f"{raw_pip_path.stem}_raw_{idx}.png"
        subprocess.run(
            ["ffmpeg", "-y", "-ss", f"{ts:.3f}", "-i", str(raw_pip_path), "-frames:v", "1", str(fp)],
            capture_output=True, text=True, timeout=30,
        )
        if fp.is_file():
            im = np.asarray(Image.open(fp).convert("RGB"), dtype=np.float32)
            h, w, _ = im.shape
            crop = im[int(h * 0.05):int(h * 0.70), int(w * 0.15):int(w * 0.85)]
            frames.append(crop)
            fp.unlink(missing_ok=True)

    diffs = [round(float(np.abs(frames[i + 1] - frames[i]).mean()), 3) for i in range(len(frames) - 1)]
    min_d = min(diffs) if diffs else 0.0
    mean_d = round(sum(diffs) / len(diffs), 3) if diffs else 0.0
    passed = len(diffs) >= 3 and mean_d >= min_mean_diff and min_d >= min_pair_diff
    return {
        "source": str(raw_pip_path),
        "samples": diffs,
        "min_diff": min_d,
        "mean_diff": mean_d,
        "passed": passed,
    }


def verify_rendered_clip(
    mp4_path: Path,
    *,
    frames_dir: Path | None = None,
    pip_check_offset_s: float = 4.0,
    pip_end_limit_s: float | None = None,
    ignore_tail_silence_s: float = 2.0,
    max_body_silence_s: float = 0.80,
    raw_pip_path: Path | None = None,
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

    # Strict blackdetect: catch even single-frame (33ms) black flashes
    bd = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-i", str(mp4_path),
            "-vf", "blackdetect=d=0.03:pix_th=0.10",
            "-an", "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
        timeout=90,
    )
    black_segments = re.findall(r"black_start:([\d.]+)\s+black_end:([\d.]+)\s+black_duration:([\d.]+)", bd.stderr)
    if black_segments:
        issues.append(f"black_flashes_detected:{len(black_segments)}")

    # Strict dead-air silence check on FINAL rendered audio: fail if any speech-body gap > max_body_silence_s (0.8s)
    sd = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-i", str(mp4_path),
            "-af", f"silencedetect=noise=-32dB:d={max_body_silence_s:.2f}",
            "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
        timeout=90,
    )
    body_silences: list[tuple[float, float]] = []
    cur_st: float | None = None
    for ln in sd.stderr.splitlines():
        m1 = re.search(r"silence_start:\s*([\d.]+)", ln)
        if m1:
            cur_st = float(m1.group(1))
        m2 = re.search(r"silence_end:\s*([\d.]+)", ln)
        if m2 and cur_st is not None:
            s_en = float(m2.group(1))
            if cur_st < max(0.0, dur - ignore_tail_silence_s - 0.3):
                body_silences.append((round(cur_st, 2), round(s_en, 2)))
            cur_st = None
    if body_silences:
        issues.append(f"dead_air_detected:{body_silences}")

    # Raw PiP motion check BEFORE overlays (prevents zoom/overlay from fooling motion metric)
    raw_pip_motion: dict[str, Any] | None = None
    if raw_pip_path is not None:
        raw_pip_motion = measure_raw_pip_motion(Path(raw_pip_path))
        if not raw_pip_motion["passed"]:
            issues.append(f"static_raw_pip:{raw_pip_motion['samples']}")

    # Also check face-bbox PiP motion in the rendered clip
    face_motion = measure_pip_face_motion(
        mp4_path,
        start_offset_s=pip_check_offset_s,
        end_limit_s=pip_end_limit_s,
    )
    pip_motion = float(raw_pip_motion["mean_diff"] if raw_pip_motion is not None else face_motion["mean_diff"])
    if raw_pip_motion is None and not face_motion["passed"]:
        issues.append(f"static_pip_face:{face_motion['samples']}")

    extracted_frames: list[str] = []
    if frames_dir is not None:
        frames_dir.mkdir(parents=True, exist_ok=True)
        stamps = [0.6, 3.8, min(14.0, dur * 0.35), min(28.0, dur * 0.65), max(1.0, dur - 1.0)]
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
        "dead_air_silences": body_silences,
        "pip_motion_score": round(float(pip_motion), 4),
        "pip_face_samples": face_motion["samples"],
        "raw_pip_motion": raw_pip_motion,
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
        max_clips=min(14, max_clips + 8),
        max_per_rule=2,
    )
    if not raw_candidates:
        raise RuntimeError(f"No passing viral moments found in transcript for video_id={video_id}")

    # Download each candidate & run Visual Chart-Activity Gate; drop dark/empty chart crops!
    passing_moments: list[dict[str, Any]] = []
    used_final_rules: set[str] = set()
    dropped_candidates: list[dict[str, Any]] = []
    for cand_idx, cand in enumerate(raw_candidates):
        if len(passing_moments) >= max_clips:
            break
        rid_cand = str(cand["lesson_info"]["rule_id"])
        if rid_cand in used_final_rules:
            continue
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
        used_final_rules.add(rid_cand)
        passing_moments.append(cand)

    if not passing_moments:
        raise RuntimeError("All candidate moments failed visual chart-activity verification")

    # Renumber series badges (PARTE 1/K .. PARTE K/K), templates, and full non-truncated teasers AFTER filtering!
    moments = _assign_series_metadata(passing_moments)

    raw_pip_src = zlc.resolve_reaction_pip_clip("blazer_01")
    if raw_pip_src is None or not raw_pip_src.is_file():
        raise RuntimeError("Missing animated Andres reaction PiP asset in assets/avatars/")
    pip_src = build_pingpong_reaction_pip(raw_pip_src, work_root / "andres_reaction_pip_pingpong.mp4")

    cta_info = cu.select_cta_for_date(lang="es", when=dt.date.today())

    rendered_clips: list[dict[str, Any]] = []
    for idx, m in enumerate(moments):
        clip_work = work_root / f"clip_{idx + 1:02d}"
        clip_work.mkdir(parents=True, exist_ok=True)
        seg_raw = Path(m["segment_path"])
        is_host = m["render_mode"] == "host_zuri_clip" and bool(m.get("intro_match"))
        max_body_target = 41.5 if is_host else 50.0

        min_body_target = 32.0 if is_host else 38.5
        seg_trimmed, timeline_map, trimmed_dur = trim_dead_air_jump_cuts(
            seg_raw,
            clip_work / "zuri_jumpcut.mp4",
            noise_db=-32.0,
            min_silence_s=0.60,
            pad_s=0.15,
            max_out_dur_s=max_body_target,
        )
        # If dead-air jump cuts shortened the body below target, extend raw segment by +18s once
        if trimmed_dur < min_body_target:
            ext_end = float(m["end_s"]) + 18.0
            seg_ext = cache_dir / f"{video_id}_seg_{int(m['start_s'])}_{int(ext_end)}_ext.mp4"
            dl_ext = (
                seg_ext
                if (seg_ext.is_file() and seg_ext.stat().st_size > 100_000)
                else zlc.download_youtube_segment(video_id, float(m["start_s"]), ext_end + 1.0, seg_ext)
            )
            if dl_ext is not None:
                m["end_s"] = round(ext_end, 3)
                m["words"] = [w for w in words if float(w["end"]) > float(m["start_s"]) and float(w["start"]) < ext_end]
                m["text_en"] = " ".join(str(w["word"]) for w in m["words"]).strip()
                seg_trimmed, timeline_map, trimmed_dur = trim_dead_air_jump_cuts(
                    seg_ext,
                    clip_work / "zuri_jumpcut.mp4",
                    noise_db=-32.0,
                    min_silence_s=0.60,
                    pad_s=0.15,
                    max_out_dur_s=max_body_target,
                )
        remapped_words = remap_words_for_jump_cuts(m["words"], m["start_s"], timeline_map)
        m["cues_es"] = build_spanish_cues(
            remapped_words, 0.0, trimmed_dur, use_network=use_network_translation
        )
        body_dur = trimmed_dur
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

        end_hold_s = 0.0 if is_host else 1.5
        if is_host:
            body_pip_src = prepare_active_start_reaction_pip(
                pip_src, clip_work / "pip_active_start.mp4"
            )
        else:
            body_pip_src = pip_src
        body_mp4 = render_zuri_energetic_body(
            video_src=seg_trimmed,
            dur_s=body_dur,
            top_panel=m["top_panel"],
            bottom_panel=m["bottom_panel"],
            frame_png=frame_png,
            hook_png=hook_png,
            teaser_png=teaser_png,
            ass_path=ass_path,
            reaction_pip_video=body_pip_src,
            template=tpl,
            work=clip_work,
            out_mp4=clip_work / "zuri_body.mp4",
            show_hook_flash=(not is_host),
            show_teaser=(not is_host),
            end_hold_s=end_hold_s,
        )

        final_mp4 = out_dir / f"mercado930_{video_id}_parte{idx + 1}_de_{len(moments)}_{tpl['id']}.mp4"
        intro_used = None
        outro_used = None
        intro_blazer = None
        outro_blazer = None
        pip_check_offset = 3.5
        pip_end_limit = body_dur + end_hold_s - 1.5

        if is_host:
            intro_spec = m["intro_match"]
            intro_path = Path(intro_spec["path"])
            intro_blazer = str(intro_spec["blazer"])
            matched_outro = select_matching_outro_for_blazer(intro_blazer, preferred_cta_id=cta_info["id"])
            if matched_outro is None:
                raise RuntimeError(f"No non-excluded ES outro matches intro blazer={intro_blazer}")
            outro_path = Path(matched_outro["path"])
            outro_blazer = str(matched_outro["blazer"])
            assert intro_blazer == outro_blazer, f"Blazer mismatch: {intro_blazer} != {outro_blazer}"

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
            pip_check_offset = intro_dur + 2.0
            pip_end_limit = intro_dur + body_dur - 1.5
        else:
            if final_mp4.exists():
                final_mp4.unlink()
            subprocess.run(["cp", str(body_mp4), str(final_mp4)], check=True)

        verification = verify_rendered_clip(
            final_mp4,
            frames_dir=frames_dir,
            pip_check_offset_s=pip_check_offset,
            pip_end_limit_s=pip_end_limit,
            ignore_tail_silence_s=(0.8 if is_host else 2.2),
        )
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
            "intro_blazer": intro_blazer,
            "outro_blazer": outro_blazer,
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



# ---------------------------------------------------------------------------
# 8. Editorial Edit-Plan JSON Layer & Candidate Proposer (v1.0)
# ---------------------------------------------------------------------------
EDIT_PLAN_SCHEMA_VERSION = "1.0"

_EDITORIAL_WHITELIST_EN: frozenset[str] = frozenset({
    "spx", "spx500", "nas100", "us30", "atm", "vg", "ny", "recap",
    "tp", "tp1", "tp2", "tp3", "sl", "stop", "loss", "take", "profit",
    "break", "even", "pullback", "tradingview", "telegram", "nasdaq",
    "scalp", "scalping", "demo", "pip", "pips",
})


_DANGLING_ES_ENDINGS: frozenset[str] = frozenset({
    "el", "la", "los", "las", "un", "una", "unos", "unas",
    "de", "del", "a", "al", "en", "con", "por", "para", "sin", "sobre", "entre", "hacia", "desde", "hasta",
    "y", "e", "o", "u", "ni", "pero", "sino", "que", "si", "como", "cuando", "donde",
    "es", "son", "era", "fue", "sea", "ser", "está", "están",
    "este", "esta", "estos", "estas", "ese", "esa", "esos", "esas", "aquel", "aquella",
    "su", "sus", "mi", "mis", "tu", "tus", "no", "lo", "le", "les", "se", "me", "te", "nos", "muy", "más",
})


def _clean_es_word(token: str) -> str:
    return re.sub(r"^[^A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9]+|[^A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9]+$", "", token or "").lower()


def find_incomplete_caption_issues(lines: list[str], *, allow_single_word: bool = False) -> list[str]:
    """Validate that every Spanish caption line/chunk is a complete phrase with no dangling endings."""
    issues: list[str] = []
    for idx, raw in enumerate(lines):
        txt = str(raw or "").strip()
        if not txt:
            issues.append(f"line[{idx}]:empty")
            continue
        toks = [t for t in txt.split() if t]
        if not allow_single_word and len(toks) == 1 and not re.search(r"[!?¡¿]$", toks[0]):
            issues.append(f"line[{idx}]:orphan_single_word:{txt}")
            continue
        last_clean = _clean_es_word(toks[-1])
        if last_clean in _DANGLING_ES_ENDINGS:
            issues.append(f"line[{idx}]:dangling_ending({last_clean}):{txt}")
    return issues


def _outro_overlay_copy_for_file(outro_file: str, spec: dict[str, Any] | None = None) -> dict[str, str | None]:
    """Match on-screen CTA overlay text to what Andres actually speaks in the chosen lip-synced outro clip."""
    spec = spec or {}
    name = str(outro_file or "").lower()
    if "calculator" in name:
        default_headline = "CALCULA TU LOTE ANTES DE ENTRAR"
        default_pill = "ESCRIBE RIESGO AL BOT GRATIS • EN EL PERFIL"
    elif "telegram" in name:
        default_headline = "RESUMEN DIARIO EN TELEGRAM"
        default_pill = "ESCRIBE CALCULADORA AL BOT • EN EL PERFIL"
    elif "vg_crucial" in name:
        default_headline = "VECTOR GAMES + CRUCIAL MARKETS"
        default_pill = "ENLACE EN EL PERFIL"
    else:
        default_headline = "GUÍA + CALCULADORA"
        default_pill = "GRATIS EN EL PERFIL"
    return {
        "cta_headline": str(spec.get("outro_cta_headline_es") or default_headline).strip(),
        "cta_pill": str(spec.get("outro_cta_pill_es") or default_pill).strip(),
        "apply_tomorrow": str(spec.get("outro_apply_es") or "").strip() or None,
    }


def _find_editorial_residual_english(text_es: str) -> list[str]:
    """Check Spanish editorial copy for leaked English words, allowing standard trading terms."""
    leaks: list[str] = []
    for raw in re.findall(r"[A-Za-zÁÉÍÓÚáéíóúÑñ0-9']+", text_es or ""):
        low = raw.lower().strip("'")
        if not low or low in _EDITORIAL_WHITELIST_EN:
            continue
        if raw.upper() in _WHITELISTED_ES_UPPER:
            continue
        if low in _RESIDUAL_EN_WORDS:
            leaks.append(raw)
    return leaks


ROTATION_HOOK_TYPES: tuple[str, ...] = ("question", "mistake", "countdown", "contradiction")
VALID_HOOK_TYPES: tuple[str, ...] = ("question", "mistake", "countdown", "contradiction", "macro_news", "reaction")

_WEAK_OPENING_RE = re.compile(
    r"^\s*(?:hola|buenos\s+d[ií]as|buenas\s+tardes|bienvenidos|en\s+este\s+video|"
    r"hoy\s+vamos\s+a\s+ver|saludos|hey\s+guys|hello|welcome\s+back|"
    r"in\s+this\s+video|today\s+we\s+are\s+going\s+to)\b",
    re.IGNORECASE,
)

_SPANISH_LEAK_RE = re.compile(
    r"\b(?:por\s+qu[eé]|c[oó]mo|cu[aá]ndo|d[oó]nde|siempre|nunca|dinero|cuenta|"
    r"cuentas|mercado|entrada|entradas|vela|velas|riesgo|operar|opera|ganancias|"
    r"p[eé]rdida|perfil|gratis|educativo|ma[nñ]ana|esperar|confirmaci[oó]n|"
    r"empareja|emparejar|trampa|queman|regla|lecci[oó]n|t[uú]|tu\s+cuenta)\b|[¿¡ñáéíóúü]",
    re.IGNORECASE,
)

EN_AFFILIATE_DISCLOSURE = (
    "Some links are affiliate links, and I may earn a commission at no extra cost to you."
)


def _find_editorial_residual_spanish(text: str) -> list[str]:
    """Return Spanish leak tokens found in English-only copy/captions."""
    if not text:
        return []
    return [m.group(0) for m in _SPANISH_LEAK_RE.finditer(text)]


def suggest_next_hook_types(ledger: dict[str, Any] | None, count: int = 3) -> list[str]:
    """Rotate hook_type daily (question / mistake / countdown / contradiction) with no same-day repeats."""
    recent: list[str] = []
    if isinstance(ledger, dict):
        days = ledger.get("days") or {}
        for day_key in sorted(days.keys()):
            entries = days.get(day_key) or []
            if isinstance(entries, list):
                for e in entries:
                    if isinstance(e, dict):
                        ht = str(e.get("hook_type") or "").strip().lower()
                        if ht in ROTATION_HOOK_TYPES:
                            recent.append(ht)
    start_idx = 0
    if recent:
        last_ht = recent[-1]
        start_idx = (ROTATION_HOOK_TYPES.index(last_ht) + 1) % len(ROTATION_HOOK_TYPES)
    out: list[str] = []
    for i in range(max(1, min(count, len(ROTATION_HOOK_TYPES)))):
        out.append(ROTATION_HOOK_TYPES[(start_idx + i) % len(ROTATION_HOOK_TYPES)])
    return out


def build_en_tiktok_metadata(
    clip_spec: dict[str, Any],
    *,
    cta_line: str = "Free 1% risk calculator & live session links in profile.",
) -> dict[str, str]:
    """Build compliant English-only title & caption for TikTok EN via Buffer (zero Spanish, zero hype)."""
    hook = str(clip_spec.get("hook_en") or "").strip()
    lesson = str(clip_spec.get("lesson_en") or "").strip()
    apply_en = str(clip_spec.get("apply_tomorrow_en") or "").strip()
    if not hook:
        raise ValueError("EN render requires non-empty hook_en")
    for label, val in (("hook_en", hook), ("lesson_en", lesson), ("apply_tomorrow_en", apply_en)):
        if val and _PROFIT_PROMISE_RE.search(val):
            raise ValueError(f"Profit promise detected in {label}")
        leaks = _find_editorial_residual_spanish(val)
        if leaks:
            raise ValueError(f"Spanish leak in {label}: {leaks[:4]}")
    title = hook[:95]
    parts = [hook]
    if lesson:
        parts.append(f"Key rule: {lesson}")
    if apply_en:
        parts.append(f"Next 9:30 AM NY Open: {apply_en}")
    parts.append(cta_line)
    parts.append(EN_AFFILIATE_DISCLOSURE)
    parts.append("Educational only.")
    caption = "\n\n".join(parts)
    leaks = _find_editorial_residual_spanish(caption)
    if leaks:
        raise ValueError(f"Spanish leak in EN caption: {leaks[:4]}")
    return {
        "title": title,
        "caption": caption,
        "hook_type": str(clip_spec.get("hook_type") or "mistake").strip().lower(),
        "lang": "en",
    }


def validate_edit_plan(plan: dict[str, Any]) -> list[str]:
    """Validate an Edit Plan JSON dict. Returns a list of error strings (empty = valid)."""
    errors: list[str] = []
    if not isinstance(plan, dict):
        return ["plan_must_be_object"]
    if str(plan.get("schema_version") or "") != EDIT_PLAN_SCHEMA_VERSION:
        errors.append(f"unsupported_schema_version:{plan.get('schema_version')}")
    clips = plan.get("clips")
    if not isinstance(clips, list) or not clips:
        return errors + ["clips_must_be_non_empty_list"]

    for idx, c in enumerate(clips):
        prefix = f"clip[{idx}]"
        if not isinstance(c, dict):
            errors.append(f"{prefix}:not_object")
            continue
        for req in ("video_id", "start_s", "end_s", "render_mode", "blazer_id", "top_panel", "bottom_panel", "hook_es", "lesson_es", "apply_tomorrow_es", "captions_es"):
            if c.get(req) in (None, "", []):
                errors.append(f"{prefix}:missing_{req}")
        try:
            st = float(c.get("start_s", 0.0))
            en = float(c.get("end_s", 0.0))
            if en <= st + 10.0:
                errors.append(f"{prefix}:invalid_range({st}..{en})")
        except (TypeError, ValueError):
            errors.append(f"{prefix}:non_numeric_timestamps")

        mode = str(c.get("render_mode") or "")
        if mode not in {"host_zuri_clip", "zuri_pip_series", "reaction", "challenge_episode"}:
            errors.append(f"{prefix}:invalid_render_mode:{mode}")

        if mode == "challenge_episode":
            import challenge_series as cs
            sb = c.get("challenge_scoreboard")
            if not isinstance(sb, dict):
                errors.append(f"{prefix}:missing_challenge_scoreboard")
            else:
                for sb_req in ("day_number", "balance_usd", "day_pnl_usd", "day_pnl_pct", "running_pnl_pct", "trades_taken"):
                    if sb.get(sb_req) is None:
                        errors.append(f"{prefix}:challenge_scoreboard_missing_{sb_req}")
                priv_leaks = cs.find_private_data_leaks(json.dumps(c, ensure_ascii=False))
                if priv_leaks:
                    errors.append(f"{prefix}:private_data_leak:{priv_leaks}")

        blazer = str(c.get("blazer_id") or "")
        short_blazer = "_".join(blazer.split("_")[:2]) if "_" in blazer else blazer
        if short_blazer in {"blazer_01", "blazer_05"}:
            errors.append(f"{prefix}:excluded_blazer:{blazer}")

        if mode == "host_zuri_clip":
            intro_f = str(c.get("intro_file") or "")
            outro_f = str(c.get("outro_file") or "")
            if not intro_f or not outro_f:
                errors.append(f"{prefix}:host_zuri_clip_requires_intro_and_outro")
            else:
                b_tag = short_blazer.replace("blazer_", "b")
                if b_tag and (b_tag not in intro_f or b_tag not in outro_f):
                    errors.append(f"{prefix}:blazer_mismatch({blazer},{intro_f},{outro_f})")

        for field in ("summary_en", "transcript_en", "hook_es", "lesson_es", "apply_tomorrow_es", "next_teaser_es"):
            val = str(c.get(field) or "")
            if val and _PROFIT_PROMISE_RE.search(val):
                errors.append(f"{prefix}:profit_promise_in_{field}")

        for field in ("hook_es", "lesson_es", "apply_tomorrow_es", "next_teaser_es"):
            val = str(c.get(field) or "")
            leaks = _find_editorial_residual_english(val)
            if leaks:
                errors.append(f"{prefix}:english_leak_in_{field}:{leaks[:4]}")

        cuts = c.get("editorial_cuts", [])
        if not isinstance(cuts, list):
            errors.append(f"{prefix}:invalid_editorial_cuts")
        else:
            for j, cut in enumerate(cuts):
                try:
                    ca, cb = float(cut["start_s"]), float(cut["end_s"])
                    length = float(c["end_s"]) - float(c["start_s"])
                    if not (0.0 <= ca < cb <= length):
                        raise ValueError("out of range")
                except (TypeError, ValueError, KeyError):
                    errors.append(f"{prefix}:editorial_cut[{j}]:invalid")

        caps = c.get("captions_es")
        if isinstance(caps, list):
            for j, cap in enumerate(caps):
                if not isinstance(cap, dict):
                    errors.append(f"{prefix}:caption[{j}]:not_object")
                    continue
                try:
                    cs = float(cap["start_s"])
                    ce = float(cap["end_s"])
                except (KeyError, TypeError, ValueError):
                    errors.append(f"{prefix}:caption[{j}]:bad_timings")
                    continue
                if ce <= cs:
                    errors.append(f"{prefix}:caption[{j}]:end_le_start")
                txt = str(cap.get("text") or "").strip()
                if not txt:
                    errors.append(f"{prefix}:caption[{j}]:empty_text")
                if _PROFIT_PROMISE_RE.search(txt):
                    errors.append(f"{prefix}:caption[{j}]:profit_promise")
                leaks = _find_editorial_residual_english(txt)
                if leaks:
                    errors.append(f"{prefix}:caption[{j}]:english_leak:{leaks[:4]}")
                comp_issues = find_incomplete_caption_issues([txt], allow_single_word=False)
                for ci in comp_issues:
                    errors.append(f"{prefix}:caption[{j}]:incomplete_caption:{ci}")

        # Growth hook & opening validation
        ht = str(c.get("hook_type") or "").strip().lower()
        if ht and ht not in VALID_HOOK_TYPES:
            errors.append(f"{prefix}:invalid_hook_type:{ht}")

        if mode == "reaction" or c.get("reaction_card") is not None:
            rc = c.get("reaction_card")
            if not isinstance(rc, dict):
                errors.append(f"{prefix}:missing_or_invalid_reaction_card")
            else:
                if not str(rc.get("author_handle") or "").strip():
                    errors.append(f"{prefix}:reaction_card_missing_author_handle")
                rc_claim = str(rc.get("claim_es") or "").strip()
                if not rc_claim:
                    errors.append(f"{prefix}:reaction_card_missing_claim_es")
                elif len(rc_claim) > 120:
                    errors.append(f"{prefix}:reaction_card_claim_too_long({len(rc_claim)})")
                else:
                    if _PROFIT_PROMISE_RE.search(rc_claim):
                        errors.append(f"{prefix}:profit_promise_in_reaction_card")
                    rc_leaks = _find_editorial_residual_english(rc_claim)
                    if rc_leaks:
                        errors.append(f"{prefix}:english_leak_in_reaction_card:{rc_leaks[:4]}")

        hook_es_val = str(c.get("hook_es") or "").strip()
        if hook_es_val:
            if _WEAK_OPENING_RE.search(hook_es_val):
                errors.append(f"{prefix}:weak_opening_hook_es")
            if len(hook_es_val) > 85:
                errors.append(f"{prefix}:hook_es_too_long({len(hook_es_val)})")

        if "cold_open_s" in c and c.get("cold_open_s") is not None:
            try:
                co = float(c["cold_open_s"])
                if not (0.0 <= co <= 4.5):
                    errors.append(f"{prefix}:invalid_cold_open_s({co})")
            except (TypeError, ValueError):
                errors.append(f"{prefix}:non_numeric_cold_open_s")

        # Require first caption to land within the first 2.0s (no dead opening / slow fade)
        if isinstance(caps, list) and caps and isinstance(caps[0], dict):
            try:
                first_cs = float(caps[0].get("start_s", 0.0))
                if first_cs > 2.0:
                    errors.append(f"{prefix}:dead_opening_first_caption_at({first_cs:.2f}s)")
            except (TypeError, ValueError):
                pass

        # Optional English render path validation (zero Spanish leaks, zero hype)
        if c.get("render_en") or str(c.get("lang") or "").strip().lower() == "en":
            for en_req in ("hook_en", "lesson_en", "captions_en"):
                if c.get(en_req) in (None, "", []):
                    errors.append(f"{prefix}:missing_{en_req}_for_en_render")
            for en_field in ("hook_en", "lesson_en", "apply_tomorrow_en", "loop_bridge_en"):
                ev = str(c.get(en_field) or "").strip()
                if ev:
                    if _PROFIT_PROMISE_RE.search(ev):
                        errors.append(f"{prefix}:profit_promise_in_{en_field}")
                    if en_field == "hook_en" and _WEAK_OPENING_RE.search(ev):
                        errors.append(f"{prefix}:weak_opening_hook_en")
                    sp_leaks = _find_editorial_residual_spanish(ev)
                    if sp_leaks:
                        errors.append(f"{prefix}:spanish_leak_in_{en_field}:{sp_leaks[:4]}")
            en_caps = c.get("captions_en")
            if isinstance(en_caps, list):
                if en_caps and isinstance(en_caps[0], dict):
                    try:
                        if float(en_caps[0].get("start_s", 0.0)) > 2.0:
                            errors.append(f"{prefix}:dead_opening_first_en_caption")
                    except (TypeError, ValueError):
                        pass
                for j, cap in enumerate(en_caps):
                    if not isinstance(cap, dict):
                        continue
                    etxt = str(cap.get("text") or "").strip()
                    if not etxt:
                        errors.append(f"{prefix}:caption_en[{j}]:empty_text")
                    if _PROFIT_PROMISE_RE.search(etxt):
                        errors.append(f"{prefix}:caption_en[{j}]:profit_promise")
                    sp_leaks = _find_editorial_residual_spanish(etxt)
                    if sp_leaks:
                        errors.append(f"{prefix}:caption_en[{j}]:spanish_leak:{sp_leaks[:4]}")

    return errors


def remap_captions_for_jump_cuts(
    captions_es: list[dict[str, Any]],
    timeline_map: list[tuple[float, float, float, float]],
) -> list[dict[str, Any]]:
    """Remap editorial Spanish caption lines onto the jump-cut speech timeline."""
    remapped: list[dict[str, Any]] = []
    for cap in captions_es:
        cs = float(cap["start_s"])
        ce = float(cap["end_s"])
        txt = str(cap["text"]).strip()
        if not txt or ce <= cs:
            continue
        overlaps: list[tuple[float, float]] = []
        for orig_a, orig_b, new_a, new_b in timeline_map:
            ov_a = max(cs, orig_a)
            ov_b = min(ce, orig_b)
            if ov_b > ov_a + 0.04:
                na = new_a + (ov_a - orig_a)
                nb = new_a + (ov_b - orig_a)
                overlaps.append((na, nb))
        if not overlaps and timeline_map:
            mid = 0.5 * (cs + ce)
            best = min(timeline_map, key=lambda iv: min(abs(mid - iv[0]), abs(mid - iv[1])))
            na = best[2]
            nb = min(best[3], na + max(0.35, min(2.0, ce - cs)))
            if nb > na + 0.05:
                overlaps.append((na, nb))
        if not overlaps:
            continue
        mapped_start = overlaps[0][0]
        mapped_end = overlaps[-1][1]
        if mapped_end <= mapped_start + 0.05:
            mapped_end = mapped_start + 0.35
        remapped.append({
            "start_s": round(mapped_start, 3),
            "end_s": round(mapped_end, 3),
            "text": txt,
        })
    remapped.sort(key=lambda x: x["start_s"])
    for i in range(len(remapped) - 1):
        if remapped[i]["end_s"] > remapped[i + 1]["start_s"] - 0.02:
            remapped[i]["end_s"] = round(max(remapped[i]["start_s"] + 0.12, remapped[i + 1]["start_s"] - 0.02), 3)
    return remapped


def _split_tokens_phrase_aware(tokens: list[str], max_words_per_cue: int = 9) -> list[list[str]]:
    """Split a Spanish caption into balanced, complete phrase chunks with no 1-word orphans or dangling endings."""
    n = len(tokens)
    if n <= max_words_per_cue:
        return [tokens]

    min_chunks = max(2, math.ceil(n / max_words_per_cue))
    max_chunks = min(n // 2, min_chunks + 2)
    best_overall: list[list[str]] | None = None
    best_overall_issues = 10**9

    for n_chunks in range(min_chunks, max_chunks + 1):
        chunks: list[list[str]] = []
        start = 0
        for ch_idx in range(n_chunks - 1):
            rem_words = n - start
            rem_chunks = n_chunks - ch_idx
            target = start + round(rem_words / rem_chunks)
            lo = max(start + 2, n - (rem_chunks - 1) * max_words_per_cue)
            hi = min(start + max_words_per_cue, n - (rem_chunks - 1) * 2)
            if lo > hi:
                lo = min(start + 2, n - 2)
                hi = max(lo, n - 2)

            best_cut = min(max(target, lo), hi)
            best_score = -1e9
            for cut in range(lo, hi + 1):
                left_last = tokens[cut - 1]
                left_clean = _clean_es_word(left_last)
                score = -abs(cut - target) * 1.5
                if re.search(r"[,;:.!?—]$", left_last):
                    score += 6.0
                if left_clean in _DANGLING_ES_ENDINGS:
                    score -= 25.0
                if rem_chunks == 2 and (n - cut) < 3:
                    score -= 8.0
                if score > best_score:
                    best_score = score
                    best_cut = cut

            chunks.append(tokens[start:best_cut])
            start = best_cut
        if start < n:
            chunks.append(tokens[start:])

        issues = len(find_incomplete_caption_issues([" ".join(ch) for ch in chunks]))
        if issues == 0:
            return chunks
        if issues < best_overall_issues:
            best_overall_issues = issues
            best_overall = chunks

    return best_overall or [tokens]


def build_cues_from_editorial_captions(
    captions_es: list[dict[str, Any]],
    *,
    max_words_per_cue: int = 9,
) -> list[dict[str, Any]]:
    """Convert editorial Spanish caption lines into phrase-complete word-timed kinetic ASS cues."""
    cues: list[dict[str, Any]] = []
    for cap in captions_es:
        t0 = float(cap["start_s"])
        t1 = float(cap["end_s"])
        tokens = [tok for tok in str(cap["text"]).strip().split() if tok]
        if not tokens or t1 <= t0:
            continue
        total_span = max(0.15, t1 - t0)
        chunks: list[list[str]] = _split_tokens_phrase_aware(tokens, max_words_per_cue=max_words_per_cue)
        total_words = len(tokens)
        cursor_t = t0
        for ch in chunks:
            ch_dur = total_span * (len(ch) / total_words)
            w_step = ch_dur / max(1, len(ch))
            words_es: list[dict[str, Any]] = []
            for j, tok in enumerate(ch):
                ws = cursor_t + j * w_step
                we = cursor_t + (j + 1) * w_step
                words_es.append({
                    "word": tok,
                    "start": round(ws, 3),
                    "end": round(max(ws + 0.04, we), 3),
                })
            cues.append({
                "start": round(cursor_t, 3),
                "end": round(cursor_t + ch_dur, 3),
                "text_es": " ".join(ch),
                "words_es": words_es,
            })
            cursor_t += ch_dur
    return cues


def propose_candidates_for_editor(
    *,
    video_id: str,
    max_candidates: int = 10,
    vtt_path: Path | None = None,
    cache_dir: Path | None = None,
    out_json: Path | None = None,
) -> dict[str, Any]:
    """Proposal step: output transcripts and timestamps of the top ~10 candidates for the LLM editor."""
    cdir = Path(cache_dir) if cache_dir else Path("/tmp/zuri_proposals_cache")
    cdir.mkdir(parents=True, exist_ok=True)
    resolved_vtt = Path(vtt_path) if vtt_path else fetch_session_vtt(video_id, cdir)
    if resolved_vtt is None or not resolved_vtt.is_file():
        raise RuntimeError(f"Could not fetch transcript VTT for video_id={video_id}")
    words = parse_youtube_vtt_words(resolved_vtt)
    cands = find_viral_moments(
        words,
        video_id=video_id,
        min_clips=1,
        max_clips=max(1, max_candidates),
        max_per_rule=4,
    )
    proposals = []
    for idx, c in enumerate(cands, start=1):
        proposals.append({
            "proposal_rank": idx,
            "video_id": video_id,
            "start_s": round(float(c["start_s"]), 2),
            "end_s": round(float(c["end_s"]), 2),
            "duration_s": round(float(c["end_s"]) - float(c["start_s"]), 2),
            "score": round(float(c["score"]), 1),
            "suggested_rule_id": c["lesson_info"]["rule_id"],
            "suggested_top_panel": c["top_panel"],
            "suggested_bottom_panel": c["bottom_panel"],
            "transcript_en": c["text_en"],
        })
    result = {
        "schema_version": EDIT_PLAN_SCHEMA_VERSION,
        "video_id": video_id,
        "total_proposals": len(proposals),
        "proposals": proposals,
    }
    if out_json is not None:
        out_p = Path(out_json)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


def _resolve_plan_reaction_pip(clip_spec: dict[str, Any]) -> Path:
    """Resolve the animated reaction PiP file for an Edit Plan clip, preferring reaction_loop_<blazer>_*.mp4."""
    explicit = str(clip_spec.get("reaction_pip_file") or "").strip()
    if explicit:
        p = Path(explicit)
        if not p.is_absolute():
            p = cu.AVATARS_DIR / explicit
        if p.is_file():
            return p
    blazer = str(clip_spec.get("blazer_id") or "blazer_02_navy_black_knit")
    resolved = zlc.resolve_reaction_pip_clip(blazer)
    if resolved is None or not resolved.is_file():
        raise RuntimeError(f"No animated reaction PiP clip found for blazer={blazer}")
    return resolved


def render_from_edit_plan(
    plan_path: Path,
    out_dir: Path,
    only_rank: int | None = None,
) -> dict[str, Any]:
    """Render a multi-clip batch strictly from a validated editorial Edit Plan JSON."""
    plan_path = Path(plan_path)
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    errors = validate_edit_plan(plan)
    if errors:
        raise ValueError(f"Invalid edit plan ({len(errors)} errors): {errors}")

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = out_dir / "cache"
    work_root = out_dir / "work"
    frames_dir = out_dir / "frames"
    cache_dir.mkdir(parents=True, exist_ok=True)
    work_root.mkdir(parents=True, exist_ok=True)
    frames_dir.mkdir(parents=True, exist_ok=True)

    for old_mp4 in out_dir.glob("*.mp4"):
        old_mp4.unlink()
    for old_png in frames_dir.glob("*.png"):
        old_png.unlink()

    clips_spec = plan["clips"]
    total = len(clips_spec)
    if only_rank is not None and only_rank not in [
        int(c.get("rank") or (i + 1)) for i, c in enumerate(clips_spec)
    ]:
        raise ValueError(f"No clip with rank {only_rank} in edit plan")
    templates_by_id = {t["id"]: t for t in VISUAL_TEMPLATES}
    rendered_clips: list[dict[str, Any]] = []

    for idx, spec in enumerate(clips_spec):
        rank = int(spec.get("rank") or (idx + 1))
        if only_rank is not None and rank != only_rank:
            continue
        video_id = str(spec["video_id"])
        start_s = float(spec["start_s"])
        end_s = float(spec["end_s"])
        mode = str(spec["render_mode"])
        tpl_id = str(spec.get("template_id") or VISUAL_TEMPLATES[idx % len(VISUAL_TEMPLATES)]["id"])
        template = templates_by_id.get(tpl_id, VISUAL_TEMPLATES[idx % len(VISUAL_TEMPLATES)])
        macro_meta = spec.get("macro_news") if isinstance(spec.get("macro_news"), dict) else None
        series_badge = str(spec.get("series_badge") or spec.get("series_badge_es") or (macro_meta.get("series_badge_es") if macro_meta else "") or f"PARTE {rank} DE {total}").strip()
        top_panel = str(spec["top_panel"])
        bottom_panel = str(spec["bottom_panel"])
        work = work_root / f"clip_{rank:02d}"
        work.mkdir(parents=True, exist_ok=True)

        seg_exact = work / f"{video_id}_{int(start_s)}_{int(end_s)}_exact.mp4"
        src_cached = str(spec.get("source_segment_path") or "").strip()
        if src_cached and Path(src_cached).is_file():
            offset_s = float(spec.get("source_segment_offset_s") or 0.0)
            rel_start = max(0.0, start_s - offset_s)
            rel_dur = max(1.0, end_s - start_s)
            zlc._run([
                "ffmpeg", "-y",
                "-ss", f"{rel_start:.3f}",
                "-i", src_cached,
                "-t", f"{rel_dur:.3f}",
                "-r", str(FPS),
                "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                str(seg_exact),
            ], timeout=180)
        else:
            dl = zlc.download_youtube_segment(video_id, start_s, end_s, seg_exact)
            if dl is None:
                raise RuntimeError(f"Failed to download segment {video_id} [{start_s}..{end_s}]")
            seg_exact = dl

        vis = check_chart_panels_visual_activity(seg_exact, top_panel, bottom_panel, work / "vis_probe")
        if not vis["passed"]:
            raise RuntimeError(f"Clip {rank} failed visual chart gate: {vis['reason']}")

        raw_pip_src = _resolve_plan_reaction_pip(spec)
        raw_motion = measure_raw_pip_motion(raw_pip_src, work_dir=work / "raw_pip_chk")
        if not raw_motion["passed"]:
            raise RuntimeError(f"Clip {rank} raw PiP failed motion check: {raw_motion}")
        pingpong_pip = build_pingpong_reaction_pip(raw_pip_src, work / f"pip_pingpong_{raw_pip_src.stem}.mp4")

        max_body = 40.0 if mode == "host_zuri_clip" else 53.5
        if mode == "host_zuri_clip":
            pingpong_pip = prepare_active_start_reaction_pip(
                pingpong_pip, work / f"pip_active_{raw_pip_src.stem}.mp4"
            )

        jumpcut_mp4, timeline_map, body_dur_s = trim_dead_air_jump_cuts(
            seg_exact,
            work / "zuri_jumpcut.mp4",
            noise_db=-32.0,
            min_silence_s=0.55,
            pad_s=0.14,
            max_out_dur_s=max_body,
            editorial_cuts=spec.get("editorial_cuts"),
            **({"preserve_end_tail_s": float(spec["preserve_end_tail_s"])} if spec.get("preserve_end_tail_s") else {}),
        )

        if mode == "challenge_episode":
            import challenge_series as cs
            sb = cs.refresh_challenge_scoreboard_from_broker(spec["challenge_scoreboard"])
            cs.assert_challenge_hooks_match(spec, spec["challenge_scoreboard"], sb)
            es_res = cs.render_challenge_episode(
                spec=spec,
                scoreboard=sb,
                jumpcut_mp4=jumpcut_mp4,
                timeline_map=timeline_map,
                body_dur_s=body_dur_s,
                pingpong_pip=pingpong_pip,
                raw_pip_src=raw_pip_src,
                template=template,
                work=work,
                out_dir=out_dir,
                frames_dir=frames_dir,
                lang="es",
            )
            en_mp4_path = None
            en_meta = None
            en_verify = None
            if spec.get("render_en"):
                en_res = cs.render_challenge_episode(
                    spec=spec,
                    scoreboard=sb,
                    jumpcut_mp4=jumpcut_mp4,
                    timeline_map=timeline_map,
                    body_dur_s=body_dur_s,
                    pingpong_pip=pingpong_pip,
                    raw_pip_src=raw_pip_src,
                    template=template,
                    work=work,
                    out_dir=out_dir,
                    frames_dir=frames_dir,
                    lang="en",
                )
                en_mp4_path = en_res["mp4"]
                en_verify = en_res["verification"]
                en_meta = cs.build_challenge_tiktok_metadata_en(spec, sb)
            rendered_clips.append({
                "rank": rank,
                "series_badge": f"DÍA {int(sb['day_number'])} · DEMO $500",
                "video_id": video_id,
                "render_mode": mode,
                "template_id": template["id"],
                "blazer_id": spec["blazer_id"],
                "reaction_pip_source": str(raw_pip_src),
                "start_s": start_s,
                "end_s": end_s,
                "top_panel": top_panel,
                "bottom_panel": bottom_panel,
                "hook_type": str(spec.get("hook_type") or "").strip().lower() or None,
                "cold_open_at_zero": True,
                "loop_ending": True,
                "challenge_scoreboard": sb,
                "en_mp4": en_mp4_path,
                "en_verification": en_verify,
                "en_metadata": en_meta,
                "hook_es": str(spec["hook_es"]).strip(),
                "lesson_es": str(spec["lesson_es"]).strip(),
                "apply_tomorrow_es": str(spec["apply_tomorrow_es"]).strip(),
                "summary_en": spec.get("summary_en", ""),
                "mp4": es_res["mp4"],
                "verification": es_res["verification"],
            })
            continue

        mapped_caps = remap_captions_for_jump_cuts(spec["captions_es"], timeline_map)
        cues = build_cues_from_editorial_captions(mapped_caps)
        cue_comp_issues = find_incomplete_caption_issues([str(c.get("text_es") or "") for c in cues])
        if cue_comp_issues:
            raise RuntimeError(f"Clip {rank} failed caption-completeness gate: {cue_comp_issues}")

        ass_path = build_multiclip_ass(
            cues,
            work / "captions_es.ass",
            template=template,
            max_end_s=body_dur_s,
        )

        _tp_raw = zlc.PANEL_LABELS.get(top_panel, top_panel.upper())
        _bp_raw = zlc.PANEL_LABELS.get(bottom_panel, bottom_panel.upper())
        top_lbl = str(_tp_raw.get("es") or next(iter(_tp_raw.values()))) if isinstance(_tp_raw, dict) else str(_tp_raw)
        bot_lbl = str(_bp_raw.get("es") or next(iter(_bp_raw.values()))) if isinstance(_bp_raw, dict) else str(_bp_raw)
        hook_es = str(spec["hook_es"]).strip()
        lesson_es = str(spec["lesson_es"]).strip()
        apply_es = str(spec["apply_tomorrow_es"]).strip()
        teaser_es = str(spec.get("next_teaser_es") or "").strip()
        cta_es = str(spec.get("cta_es") or "GUIA Y CALCULADORA GRATIS EN EL PERFIL").strip()

        frame_png = render_multiclip_frame_overlay(
            headline=hook_es,
            series_badge=series_badge,
            top_label=top_lbl,
            bottom_label=bot_lbl,
            rule_card=lesson_es,
            template=template,
            out_png=work / "frame_overlay.png",
        )
        if isinstance(spec.get("reaction_card"), dict):
            hook_png = render_reaction_card_png(spec["reaction_card"], template, work / "hook_flash.png")
        else:
            hook_png = render_hook_flash_png(hook_es, series_badge, template, work / "hook_flash.png")
        teaser_png = render_end_teaser_png(
            teaser_es or f"APLICA MANANA: {apply_es}",
            cta_es,
            template,
            work / "end_teaser.png",
        )

        zuri_body_mp4 = render_zuri_energetic_body(
            video_src=jumpcut_mp4,
            dur_s=body_dur_s,
            top_panel=top_panel,
            bottom_panel=bottom_panel,
            frame_png=frame_png,
            hook_png=hook_png,
            teaser_png=teaser_png,
            ass_path=ass_path,
            reaction_pip_video=pingpong_pip,
            template=template,
            work=work,
            out_mp4=work / "zuri_body.mp4",
            show_hook_flash=(mode != "host_zuri_clip" or bool(spec.get("cold_open_at_zero", False))),
            show_teaser=(mode != "host_zuri_clip" or bool(spec.get("loop_ending", False))),
            end_hold_s=(0.0 if (mode == "host_zuri_clip" or bool(spec.get("loop_ending", False))) else 1.5),
            audio_end_fade_s=float(spec.get("audio_end_fade_s", 0.28)),
        )

        out_name = f"mercado930_{video_id}_parte{rank}_de_{total}_{template['id']}.mp4"
        final_mp4 = out_dir / out_name
        intro_dur = 0.0
        outro_dur = 0.0

        if mode == "host_zuri_clip":
            intro_path = cu.AVATARS_DIR / str(spec["intro_file"])
            outro_path = cu.AVATARS_DIR / str(spec["outro_file"])
            intro_ov = work / "intro_ov.png"
            outro_ov = work / "outro_ov.png"
            zlc.render_host_intro_badge_png(
                lang="es",
                out_png=intro_ov,
                series_badge=series_badge,
                pain_hook=hook_es,
            )
            outro_copy = _outro_overlay_copy_for_file(str(spec["outro_file"]), spec)
            zlc.render_host_cta_overlay_png(
                lang="es",
                out_png=outro_ov,
                cta_headline=outro_copy["cta_headline"],
                cta_pill=outro_copy["cta_pill"],
                disclaimer="Solo educativo.",
                apply_tomorrow=outro_copy["apply_tomorrow"],
            )
            intro_seg, intro_dur = _render_avatar_segment_with_overlay(intro_path, intro_ov, work / "part_intro.mp4")
            cold_open_s = float(spec.get("cold_open_s", 3.0 if spec.get("cold_open_at_zero", False) else 0.0))
            loop_ending = bool(spec.get("loop_ending", False))
            parts_to_concat: list[Path] = []
            if cold_open_s > 0.0 and body_dur_s > cold_open_s + 4.0:
                cold_seg = work / "part_cold_open.mp4"
                body_rest = work / "part_body_rest.mp4"
                zlc._run([
                    "ffmpeg", "-y", "-i", str(zuri_body_mp4),
                    "-t", f"{cold_open_s:.3f}",
                    "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                    str(cold_seg),
                ], timeout=120)
                zlc._run([
                    "ffmpeg", "-y", "-ss", f"{cold_open_s:.3f}", "-i", str(zuri_body_mp4),
                    "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                    str(body_rest),
                ], timeout=120)
                parts_to_concat.extend([cold_seg, intro_seg, body_rest])
            else:
                parts_to_concat.extend([intro_seg, zuri_body_mp4])
            if not loop_ending:
                outro_seg, outro_dur = _render_avatar_segment_with_overlay(outro_path, outro_ov, work / "part_outro.mp4")
                parts_to_concat.append(outro_seg)
            _concat_segments_clean(parts_to_concat, final_mp4)
        else:
            shutil.copy2(zuri_body_mp4, final_mp4)

        verify = verify_rendered_clip(
            final_mp4,
            frames_dir=frames_dir,
            pip_check_offset_s=max(3.5, intro_dur + 2.0),
            pip_end_limit_s=(intro_dur + body_dur_s - 0.5) if mode == "host_zuri_clip" else (body_dur_s - 0.5),
            ignore_tail_silence_s=(outro_dur + 2.2) if mode == "host_zuri_clip" else 2.2,
            max_body_silence_s=0.80,
            raw_pip_path=raw_pip_src,
        )
        if not verify["passed"]:
            raise RuntimeError(f"Clip {rank} failed final verification: {verify['issues']}")

        rendered_clips.append({
            "rank": rank,
            "series_badge": series_badge,
            "video_id": video_id,
            "render_mode": mode,
            "template_id": template["id"],
            "blazer_id": spec["blazer_id"],
            "reaction_pip_source": str(raw_pip_src),
            "start_s": start_s,
            "end_s": end_s,
            "top_panel": top_panel,
            "bottom_panel": bottom_panel,
            "hook_type": str(spec.get("hook_type") or "").strip().lower() or None,
            "cold_open_at_zero": bool(spec.get("cold_open_at_zero", False)),
            "loop_ending": bool(spec.get("loop_ending", False)),
            "en_metadata": build_en_tiktok_metadata(spec) if spec.get("render_en") else None,
            "hook_es": hook_es,
            "lesson_es": lesson_es,
            "apply_tomorrow_es": apply_es,
            "summary_en": spec.get("summary_en", ""),
            "mp4": str(final_mp4),
            "verification": verify,
        })

    manifest_out = {
        "schema_version": EDIT_PLAN_SCHEMA_VERSION,
        "batch_id": plan.get("batch_id", out_dir.name),
        "edit_plan": str(plan_path),
        "generated_at": dt.datetime.now().isoformat(),
        "total_clips": len(rendered_clips),
        "clips": rendered_clips,
    }
    (out_dir / "batch_manifest.json").write_text(json.dumps(manifest_out, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest_out

def main() -> int:
    parser = argparse.ArgumentParser(description="OpusClip-style Multi-Clip Engine for Mercado 930 Shorts")
    parser.add_argument("--video-id", default="", help="YouTube video ID (default: latest Coach Zuri live stream)")
    parser.add_argument("--out-dir", default="", help="Output directory for rendered sample batch")
    parser.add_argument("--edit-plan", default="", help="Path to editorial Edit Plan JSON (renders strictly from plan)")
    parser.add_argument("--propose-candidates", default="", help="Output JSON path for top ~10 candidate proposals")
    parser.add_argument("--max-clips", type=int, default=5, help="Maximum clips to render or propose")
    parser.add_argument("--min-clips", type=int, default=3, help="Minimum clips to target")
    parser.add_argument("--only-rank", type=int, default=None, help="Render only this rank, preserving series numbering")
    parser.add_argument("--vtt", default="", help="Optional local VTT transcript path")
    parser.add_argument("--offline", action="store_true", help="Disable network translation (offline fallback)")
    args = parser.parse_args()

    if args.propose_candidates:
        vid = args.video_id
        if not vid:
            streams = zlc.discover_fresh_zuri_streams(limit=5)
            if not streams:
                raise RuntimeError("No Coach Zuri live streams discovered on @vectorgames_")
            vid = str(streams[0]["video_id"])
        res = propose_candidates_for_editor(
            video_id=vid,
            max_candidates=max(1, min(15, args.max_clips)),
            vtt_path=Path(args.vtt) if args.vtt else None,
            out_json=Path(args.propose_candidates),
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.edit_plan:
        if not args.out_dir:
            raise SystemExit("--out-dir is required with --edit-plan")
        res = render_from_edit_plan(Path(args.edit_plan), Path(args.out_dir), only_rank=args.only_rank)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if not args.out_dir:
        raise SystemExit("--out-dir is required")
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
