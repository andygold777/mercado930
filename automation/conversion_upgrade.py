#!/usr/bin/env python3
"""7-point deterministic Value + Conversion upgrade for Mercado 930 & Andrew Trades Daily Shorts.

Zero runtime LLM calls, zero per-day Higgsfield generations.
Provides:
  1. Concrete 1-lesson-per-video rule extraction from Coach Zuri clip transcript/cues + curated library.
  2. Named series rotating by day ("La regla del día", "Error de apertura", "Zuri lo vio antes" + EN).
  3. Single CTA per video rotating by weekday (Mon/Wed 1% calculator, Tue/Thu Telegram, Fri VG + Crucial).
  4. Keyword funnel metadata (t.me/mercado930_bot?start=<keyword>).
  5. Optional real proof asset resolver (never fabricates results, win rates, or P&L).
  6. Pain-point hooks (no unsourced stats, no hype, no RPG words, strict ES/EN separation).
  7. Deterministic winner-bias weighting loaded from automation/state/conversion_weights.json.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
DEFAULT_WEIGHTS_PATH = HERE / "state" / "conversion_weights.json"
DEFAULT_PROOF_DIR = HERE / "assets" / "proof"
AVATARS_DIR = REPO_ROOT / "assets" / "avatars"
DEFAULT_FRESHNESS_HISTORY_PATH = HERE / "state" / "conversion_freshness_history.json"


class IntroSemanticMismatchError(RuntimeError):
    """Raised when no cached intro clip's spoken promise is supported by the clip transcript."""


# Anti-repeat cooldown windows (in calendar days)
CLIP_REPEAT_WINDOW_DAYS = 7
HOOK_REPEAT_WINDOW_DAYS = 14
BLAZER_REPEAT_WINDOW_DAYS = 1
STYLE_REPEAT_WINDOW_DAYS = 1

# Clean brand-consistent Art Deco rule-card & accent presets (rotated daily)
OVERLAY_STYLE_PRESETS: tuple[dict[str, Any], ...] = (
    {
        "id": "emerald_mid",
        "position": "mid",
        "fill_rgba": (7, 16, 14, 224),
        "outline_rgba": (52, 211, 153, 230),
        "text_rgba": (236, 253, 245, 255),
    },
    {
        "id": "gold_mid",
        "position": "mid",
        "fill_rgba": (22, 18, 9, 232),
        "outline_rgba": (212, 175, 55, 235),
        "text_rgba": (254, 249, 195, 255),
    },
    {
        "id": "cyan_top",
        "position": "top",
        "fill_rgba": (8, 20, 30, 230),
        "outline_rgba": (56, 189, 248, 225),
        "text_rgba": (224, 242, 254, 255),
    },
)

# Cached clips excluded from rotation after visual hair/rim-light audit (Dec 30, 2026):
# blazer_01 (*_es.mp4) and blazer_05 (*_b05_es.mp4) showed puffy side hair / rim glow.
# Kept 9 cleanest b02/b03/b04 clips (1-2 per intro category and per CTA variant).
EXCLUDED_AVATAR_CLIPS: frozenset[str] = frozenset({
    "intro_hook_confirmation_es.mp4",
    "intro_hook_discipline_es.mp4",
    "intro_hook_risk_control_es.mp4",
    "intro_hook_risk_control_b05_es.mp4",
    "outro_cta_calculator_es.mp4",
    "outro_cta_calculator_b05_es.mp4",
    "outro_cta_telegram_es.mp4",
    "outro_cta_vg_crucial_es.mp4",
    "outro_cta_vg_crucial_b05_es.mp4",
})

# Multi-variant cached Muse 2.0 lip-synced intro clip pool (9 ES clips across blazer_01..05)
INTRO_CLIP_POOL: dict[str, tuple[dict[str, Any], ...]] = {
    "confirmation": (
        {
            "file": "intro_hook_confirmation_es.mp4",
            "blazer": "blazer_01_charcoal_white",
            "spoken_es": "No entres solo porque el precio rompe. Mira cómo Zuri confirma antes de operar.",
            "promise": {
                "id": "confirm_before_entry",
                "description": "Coach Zuri confirms direction or pairs indices before taking an entry",
                "required_groups": (
                    r"\b(?:confirm\w*|pair\w*|emparej\w*|accuracy|both|another\s+index|otro\s+[íi]ndice|compar\w*)\b",
                ),
                "forbidden_patterns": (
                    r"\b(?:possible\s+(?:sell|buy)|waiting\s+for\s+the\s+timer|wait\s+for\s+(?:this|it)(?:\s+thing)?\s+to\s+paint)\b",
                ),
                "bonus_patterns": (
                    r"\b(?:spx|nas\s*100|us\s*30|pair\w*|confirm\w*|accuracy)\b",
                ),
            },
        },
        {
            "file": "intro_hook_confirmation_b02_es.mp4",
            "blazer": "blazer_02_navy_black_knit",
            "spoken_es": "Un solo gráfico puede engañarte. Mira cómo Zuri confirma dirección antes de entrar.",
            "promise": {
                "id": "compare_charts_confirm",
                "description": "Coach Zuri compares/pairs multiple charts (e.g. SPX with NAS100/US30) to confirm direction",
                "required_groups": (
                    r"\b(?:pair\w*|emparej\w*|compar\w*|both|together|another\s+index|otro\s+[íi]ndice|follow\w*)\b",
                    r"\b(?:spx|nas\s*100|us\s*30|confirm\w*|accuracy|direcci[óo]n|index|[íi]ndice)\b",
                ),
                "forbidden_patterns": (),
                "bonus_patterns": (
                    r"\b(?:spx|nas\s*100|us\s*30|pair\w*|emparej\w*|accuracy|another\s+index)\b",
                ),
            },
        },
        {
            "file": "intro_hook_confirmation_b03_es.mp4",
            "blazer": "blazer_03_espresso_lightblue",
            "spoken_es": "Antes de entrar a las nueve y media, revisa esta confirmación en vivo con Zuri.",
            "promise": {
                "id": "live_confirmation_930",
                "description": "Coach Zuri shows a live confirmation signal/alignment before entering",
                "required_groups": (
                    r"\b(?:confirm\w*|pair\w*|emparej\w*|accuracy|both|another\s+index|retes\w*|break\w*\s+and)\b",
                ),
                "forbidden_patterns": (
                    r"\b(?:possible\s+(?:sell|buy)|watch\s+for\s+the\s+pullback|waiting\s+for\s+the\s+timer|wait\s+for\s+(?:this|it)(?:\s+thing)?\s+to\s+paint)\b",
                ),
                "bonus_patterns": (
                    r"\b(?:confirm\w*|pair\w*|spx|nas\s*100|us\s*30|accuracy)\b",
                ),
            },
        },
    ),
    "risk_control": (
        {
            "file": "intro_hook_risk_control_es.mp4",
            "blazer": "blazer_01_charcoal_white",
            "spoken_es": "Arriesgar de más en una sola entrada vacía tu cuenta. Mira esta regla del uno por ciento.",
            "promise": {
                "id": "one_percent_risk",
                "description": "Coach Zuri explicitly discusses 1% risk per trade",
                "required_groups": (
                    r"\b(?:1\s*%|one\s+percent|uno\s+por\s+ciento)\b",
                    r"\b(?:risk\w*|arriesg\w*|stop|lot\w*|account\w*|cuenta\w*)\b",
                ),
                "forbidden_patterns": (),
                "bonus_patterns": (r"\b(?:1\s*%|risk\w*|lot\w*|stop)\b",),
            },
        },
        {
            "file": "intro_hook_risk_control_b04_es.mp4",
            "blazer": "blazer_04_black_slate",
            "spoken_es": "Si no calculas el lote antes del clic, el riesgo manda. Mira esta regla.",
            "promise": {
                "id": "risk_sizing_control",
                "description": "Coach Zuri warns about risk sizing, not risking an arm and a leg, lot/account sizing, or stop discipline",
                "required_groups": (
                    r"\b(?:risk\w*|arriesg\w*|arm\s+(?:or|and)\s+a?\s*leg|lot\w*|stop\s*loss|sizing|size)\b",
                ),
                "forbidden_patterns": (),
                "bonus_patterns": (
                    r"\b(?:arm\s+(?:or|and)\s+a?\s*leg|bigger\s+range|wider\s+range|lot\w*|stop|\$500|\$1,?000|account\w*|cuenta\w*)\b",
                ),
            },
        },
        {
            "file": "intro_hook_risk_control_b05_es.mp4",
            "blazer": "blazer_05_olive_offwhite",
            "spoken_es": "Proteger tu cuenta vale más que una entrada. Mira cómo limitar el riesgo.",
            "promise": {
                "id": "protect_account_limit_risk",
                "description": "Coach Zuri teaches limiting risk to protect account capital",
                "required_groups": (
                    r"\b(?:risk\w*|arriesg\w*|arm\s+(?:or|and)\s+a?\s*leg|stop\s+risking|protect\w*|surviv\w*)\b",
                ),
                "forbidden_patterns": (),
                "bonus_patterns": (r"\b(?:account\w*|cuenta\w*|risk\w*|protect\w*|surviv\w*)\b",),
            },
        },
    ),
    "discipline": (
        {
            "file": "intro_hook_discipline_es.mp4",
            "blazer": "blazer_01_charcoal_white",
            "spoken_es": "El mercado no perdona la impaciencia en la apertura. Mira esta regla que protege tu cuenta.",
            "promise": {
                "id": "market_patience_open",
                "description": "Coach Zuri emphasizes patience/waiting or market discipline",
                "required_groups": (
                    r"\b(?:wait\w*|esper\w*|patience|paciencia|ruthless|timer|temporizador|paint\w*|pullback|demo)\b",
                ),
                "forbidden_patterns": (),
                "bonus_patterns": (r"\b(?:wait\w*|timer|paint\w*|pullback|ruthless|market)\b",),
            },
        },
        {
            "file": "intro_hook_discipline_b02_es.mp4",
            "blazer": "blazer_02_navy_black_knit",
            "spoken_es": "Esperar también es operar bien. Mira la regla de disciplina que aplica Zuri en vivo.",
            "promise": {
                "id": "waiting_patience_discipline",
                "description": "Coach Zuri waits patiently for confirmation/timer/paint/pullback or tells traders to wait/practice",
                "required_groups": (
                    r"\b(?:wait\w*|esper\w*|timer|temporizador|paint\w*|pinta\w*|pullback|retroceso|two\s+minutes|dos\s+minutos|not\s+yet|patience|paciencia|stay\s+on\s+demo|practice|stop\s+risking)\b",
                ),
                "forbidden_patterns": (),
                "bonus_patterns": (
                    r"\b(?:wait\w*|esper\w*|timer|temporizador|paint\w*|pinta\w*|pullback|retroceso|two\s+minutes|dos\s+minutos|possible\s+(?:sell|buy)|watch\s+for|not\s+yet|patience)\b",
                ),
            },
        },
        {
            "file": "intro_hook_discipline_b04_es.mp4",
            "blazer": "blazer_04_black_slate",
            "spoken_es": "No quemas cuentas por señales, sino por falta de disciplina. Mira esta regla.",
            "promise": {
                "id": "discipline_account_survival",
                "description": "Coach Zuri discusses not blowing accounts, account survival, barrier/wallet discipline, or ruthless market risk",
                "required_groups": (
                    r"\b(?:blow\w*|quem\w*|surviv\w*|supervivencia|barrier\w*|barrera\w*|wallet|billetera|stop\s+risking|disciplin\w*|demo|ruthless|take\s+your\s+money|takes\s+your\s+money)\b",
                ),
                "forbidden_patterns": (),
                "bonus_patterns": (
                    r"\b(?:blow\w*|surviv\w*|account\w*|cuenta\w*|barrier\w*|wallet|demo|ruthless|take\s+your\s+money)\b",
                ),
            },
        },
    ),
}

# Category-level semantic promises used for EN (or when no cached variant exists for a language)
INTRO_CATEGORY_PROMISES: dict[str, dict[str, Any]] = {
    "confirmation": {
        "id": "en_confirmation_pair",
        "required_groups": (
            r"\b(?:pair\w*|emparej\w*|compar\w*|confirm\w*|accuracy|both|another\s+index)\b",
        ),
        "forbidden_patterns": (
            r"\b(?:possible\s+(?:sell|buy)|waiting\s+for\s+the\s+timer|wait\s+for\s+(?:this|it)(?:\s+thing)?\s+to\s+paint)\b",
        ),
        "bonus_patterns": (r"\b(?:spx|nas\s*100|us\s*30|pair\w*|confirm\w*|accuracy)\b",),
    },
    "risk_control": {
        "id": "en_risk_control",
        "required_groups": (
            r"\b(?:risk\w*|arriesg\w*|arm\s+(?:or|and)\s+a?\s*leg|lot\w*|stop\s*loss|size|sizing)\b",
        ),
        "forbidden_patterns": (),
        "bonus_patterns": (r"\b(?:arm\s+(?:or|and)\s+a?\s*leg|bigger\s+range|lot\w*|stop|\$500|\$1,?000)\b",),
    },
    "discipline": {
        "id": "en_discipline_wait",
        "required_groups": (
            r"\b(?:wait\w*|esper\w*|timer|paint\w*|pullback|two\s+minutes|not\s+yet|patience|demo|practice|blow\w*|surviv\w*|barrier\w*|wallet|stop\s+risking|ruthless|take\s+your\s+money|takes\s+your\s+money)\b",
        ),
        "forbidden_patterns": (),
        "bonus_patterns": (
            r"\b(?:wait\w*|timer|paint\w*|pullback|two\s+minutes|possible\s+(?:sell|buy)|watch\s+for|patience|surviv\w*|barrier\w*|wallet)\b",
        ),
    },
}


# Cached Muse 2.0 lip-synced EN intro clip pool (real lip-synced video, clean b02 portrait)
INTRO_CLIP_POOL_EN: dict[str, tuple[dict[str, Any], ...]] = {
    "discipline": (
        {
            "file": "intro_hook_discipline_b02_en.mp4",
            "blazer": "blazer_02_navy_black_knit",
            "spoken_en": "Waiting is part of trading well. Watch the discipline rule Zuri uses live.",
            "promise": {
                "id": "waiting_patience_discipline_en",
                "description": "Coach Zuri waits patiently for candle close, timer, paint, pullback, trap day, demo, or small-lot discipline",
                "required_groups": (
                    r"\b(?:wait\w*|timer|paint\w*|pullback|pending\w*|candle\s+to\s+close|trap\s+day|two\s+minutes|50\s+seconds|30\s+seconds|not\s+yet|patience|demo|practice|micro|smallest\s+lot|lower\s+on\s+your\s+lot|small\s+on\s+first|average\w*\s+risk\w*|stop\s+risking)\b",
                ),
                "forbidden_patterns": (),
                "bonus_patterns": (
                    r"\b(?:wait\w*|timer|paint\w*|pullback|candle\s+to\s+close|trap\s+day|patience|pending\w*|possible\s+(?:sell|buy)|watch\s+for|demo|micro)\b",
                ),
            },
        },
    ),
}

# Cached Muse 2.0 lip-synced EN CTA outro clip pool (clean b04 portrait, matching calculator CTA)
OUTRO_CLIP_POOL_EN: dict[str, tuple[dict[str, str], ...]] = {
    "calculator": (
        {
            "file": "outro_cta_calculator_b04_en.mp4",
            "blazer": "blazer_04_black_slate",
            "spoken_en": "Size your lot before you enter. Grab the free 1% calculator, link in profile.",
        },
    ),
}

# Multi-variant cached Muse 2.0 lip-synced CTA outro pool (9 ES clips: 3 per CTA across blazer_01..05)
OUTRO_CLIP_POOL: dict[str, tuple[dict[str, str], ...]] = {
    "calculator": (
        {
            "file": "outro_cta_calculator_es.mp4",
            "blazer": "blazer_01_charcoal_white",
            "spoken_es": "Escribe RIESGO al bot en Telegram para tu calculadora del uno por ciento gratis. Enlace en el perfil.",
        },
        {
            "file": "outro_cta_calculator_b02_es.mp4",
            "blazer": "blazer_02_navy_black_knit",
            "spoken_es": "Calcula tu lote antes de entrar. Escribe RIESGO al bot gratis. Enlace en el perfil.",
        },
        {
            "file": "outro_cta_calculator_b05_es.mp4",
            "blazer": "blazer_05_olive_offwhite",
            "spoken_es": "Llévate la calculadora del uno por ciento gratis. Escribe RIESGO al bot. Enlace en el perfil.",
        },
    ),
    "telegram": (
        {
            "file": "outro_cta_telegram_es.mp4",
            "blazer": "blazer_01_charcoal_white",
            "spoken_es": "Únete al Telegram diario de Mercado novecientos treinta o escribe CALCULADORA al bot. Enlace en el perfil.",
        },
        {
            "file": "outro_cta_telegram_b03_es.mp4",
            "blazer": "blazer_03_espresso_lightblue",
            "spoken_es": "Sigue el resumen diario en Telegram o escribe CALCULADORA al bot. Enlace en el perfil.",
        },
        {
            "file": "outro_cta_telegram_b04_es.mp4",
            "blazer": "blazer_04_black_slate",
            "spoken_es": "Todo el análisis diario llega primero al Telegram de Mercado novecientos treinta. Enlace en el perfil.",
        },
    ),
    "vg_crucial": (
        {
            "file": "outro_cta_vg_crucial_es.mp4",
            "blazer": "blazer_01_charcoal_white",
            "spoken_es": "Escribe VG o CRUCIAL al bot para Vector Games y Crucial Markets. Enlace en el perfil.",
        },
        {
            "file": "outro_cta_vg_crucial_b03_es.mp4",
            "blazer": "blazer_03_espresso_lightblue",
            "spoken_es": "Conoce Vector Games y Crucial Markets escribiendo VG al bot de Telegram. Enlace en el perfil.",
        },
        {
            "file": "outro_cta_vg_crucial_b05_es.mp4",
            "blazer": "blazer_05_olive_offwhite",
            "spoken_es": "¿Quieres conocer Vector Games y Crucial Markets? Escribe CRUCIAL al bot. Enlace en el perfil.",
        },
    ),
}

# Coherent on-screen hook banks per category/rule so hook text rotates cleanly without repeating within 14 days
CATEGORY_HOOK_VARIANTS: dict[str, dict[str, tuple[str, ...]]] = {
    "confirmation": {
        "es": (
            "NO ENTRES SIN CONFIRMACIÓN EN SPX",
            "ESPERA CONFIRMACIÓN ANTES DEL CLIC",
            "UN SOLO GRÁFICO PUEDE ENGAÑARTE A LAS 9:30",
            "EMPAREJA LOS ÍNDICES ANTES DE OPERAR",
        ),
        "en": (
            "DON'T ENTER SPX WITHOUT CONFIRMATION",
            "WAIT FOR CONFIRMATION BEFORE CLICKING",
            "ONE CHART ALONE CAN TRAP YOU AT 9:30",
            "PAIR THE INDICES BEFORE YOU ENTER",
        ),
    },
    "risk_control": {
        "es": (
            "ARRIESGAR DE MÁS VACÍA TU CUENTA",
            "CALCULA TU LOTE AL 1% ANTES DEL CLIC",
            "PROTEGE TU CAPITAL EN CADA APERTURA",
            "UNA SOLA ENTRADA MAL MEDIDA CUESTA CARO",
        ),
        "en": (
            "OVER-RISKING ONE TRADE DRAINS YOUR ACCOUNT",
            "SIZE YOUR LOT AT 1% BEFORE CLICKING",
            "PROTECT YOUR CAPITAL AT EVERY OPEN",
            "ONE OVERSIZED TRADE COSTS YOUR WEEK",
        ),
    },
    "discipline": {
        "es": (
            "LA IMPACIENCIA EN LA APERTURA CUESTA CARO",
            "ESPERAR TAMBIÉN PROTEGE TU CUENTA",
            "CORTA LA PÉRDIDA ANTES DE QUE CREZCA",
            "SIN DISCIPLINA NO HAY CONSISTENCIA A LAS 9:30",
        ),
        "en": (
            "IMPATIENCE AT THE OPEN COSTS YOUR ACCOUNT",
            "WAITING PROTECTS YOUR ACCOUNT TOO",
            "CUT SMALL LOSSES BEFORE THEY GROW",
            "WITHOUT DISCIPLINE 9:30 DRAINS ACCOUNTS",
        ),
    },
}

# Canonical affiliate & funnel links
LINKS: dict[str, str] = {
    "calculator_es": "https://207-246-95-46.sslip.io/go/calc_es?src=social&utm_source=social&utm_medium=short_cta&utm_campaign=daily_short",
    "calculator_en": "https://207-246-95-46.sslip.io/go/calc_en?src=social&utm_source=social&utm_medium=short_cta&utm_campaign=daily_short",
    "telegram_channel": "https://t.me/mercado930",
    "telegram_bot": "https://t.me/mercado930_bot",
    "vg": "https://207-246-95-46.sslip.io/go/vglive?src=social&utm_source=social&utm_medium=short_cta&utm_campaign=daily_short",
    "crucial": "https://207-246-95-46.sslip.io/go/cm?src=social&utm_source=social&utm_medium=short_cta&utm_campaign=daily_short",
}

AFFILIATE_DISCLOSURE: dict[str, str] = {
    "es": "Algunos enlaces son de afiliado y puedo recibir comisión sin costo extra para ti.",
    "en": "Some links are affiliate links, and I may earn a commission at no extra cost to you.",
}

EDUCATIONAL_DISCLAIMER: dict[str, str] = {
    "es": "Solo educativo.",
    "en": "Educational only.",
}

# Strict language separation & compliance checks
_FORBIDDEN_COMMON_RE = re.compile(
    r"\b(guild|quest|raid|gremio|guerrero|espada|escudo|mazmorra|hechizo|drag[oó]n|"
    r"guaranteed\s+profits?|ganancias?\s+garantizadas?|dinero\s+f[aá]cil|easy\s+money)\b",
    re.IGNORECASE,
)

# English words that must NEVER leak into Spanish copy (excluding tickers/standard trading terms)
_ES_ENGLISH_LEAK_RE = re.compile(
    r"\b("
    r"en\s+bio|link\s+in\s+bio|in\s+bio|watch\s+this|free\s+calculator|rule\s+of\s+the\s+day|"
    r"opening\s+mistake|called\s+it|how\s+to\s+apply|educational\s+only|affiliate\s+links|"
    r"blew\s+accounts|without\s+risking|before\s+entering|don't\s+enter|tomorrow|message|"
    r"the\s+market|click\s+here|trade\s+with|join\s+now|check\s+out"
    r")\b",
    re.IGNORECASE,
)

# Spanish words that must NEVER leak into English copy
_EN_SPANISH_LEAK_RE = re.compile(
    r"\b("
    r"en\s+el\s+perfil|solo\s+educativo|calculadora|riesgo|apertura|regla\s+del\s+d[ií]a|"
    r"error\s+de\s+apertura|lo\s+vio\s+antes|c[oó]mo\s+aplicarlo|ma[nñ]ana|escribe|"
    r"cuenta|cuentas|velas?|gr[aá]fico|enlaces?|afiliado|comisi[oó]n|sin\s+costo|"
    r"mira\s+c[oó]mo|protege|operaci[oó]n|operar|entradas?|paciencia|perd[ií]"
    r")\b",
    re.IGNORECASE,
)

# Unsourced numeric percentage/count claims banned from pain hooks (allows 9:30, 1%, SPX, NAS100, US30)
_UNSOURCED_STAT_RE = re.compile(
    r"\b(?:[2-9]\d%|100%|\d+\s+(?:cuentas|accounts|traders|de\s+cada\s+\d+)\b)",
    re.IGNORECASE,
)


def check_language_separation(text: str, lang: str) -> None:
    """Validate strict ES/EN separation and compliance rules. Raises ValueError on violation."""
    lang = "es" if lang == "es" else "en"
    raw = (text or "").strip()
    if not raw:
        return
    prose = re.sub(r"https?://\S+", " ", raw)
    prose = re.sub(r"t\.me/\S+", " ", prose)
    m_common = _FORBIDDEN_COMMON_RE.search(prose)
    if m_common:
        raise ValueError(f"Forbidden compliance/RPG copy ({lang}): {m_common.group(0)!r}")
    if lang == "es":
        m_es = _ES_ENGLISH_LEAK_RE.search(prose)
        if m_es:
            raise ValueError(f"English leak in Spanish copy: {m_es.group(0)!r}")
    else:
        m_en = _EN_SPANISH_LEAK_RE.search(prose)
        if m_en:
            raise ValueError(f"Spanish leak in English copy: {m_en.group(0)!r}")


def validate_pain_hook(text: str, lang: str) -> None:
    """Ensure a pain-point hook has strict language separation and zero unsourced statistics."""
    check_language_separation(text, lang)
    m_stat = _UNSOURCED_STAT_RE.search(text or "")
    if m_stat:
        raise ValueError(f"Unsourced numeric stat in pain hook: {m_stat.group(0)!r}")


# ------------------------------------------------------------------ Point 1: Curated Lesson / Rule Library
RULE_LIBRARY: dict[str, dict[str, Any]] = {
    "spx_pairing": {
        "intro_category": "confirmation",
        "keywords": ("spx", "nas100", "us30", "pair", "emparej", "par", "índices", "indices", "alinea", "confirma", "confirm", "misma dirección", "same direction"),
        "rule_es": "REGLA: Opera SPX solo cuando NAS100 o US30 confirman la misma dirección.",
        "rule_en": "RULE: Trade SPX only when NAS100 or US30 confirm the same direction.",
        "apply_tomorrow_es": "Cómo aplicarlo mañana: empareja SPX con NAS100 o US30 antes del clic.",
        "apply_tomorrow_en": "How to apply it tomorrow: pair SPX with NAS100 or US30 before clicking.",
    },
    "atm_pullback": {
        "intro_category": "confirmation",
        "keywords": (
            "atm", "retroceso", "pullback", "bigger range", "rango más amplio",
            "arm and a leg", "nas100", "timer", "temporizador", "paints", "pinta",
            "entry is small", "entramos pequeño", "primera vela", "chase", "perseguir", "zona",
        ),
        "rule_es": "REGLA: En rango ATM, espera el retroceso y entra pequeño sin arriesgar de más.",
        "rule_en": "RULE: In a wider ATM range, wait for the pullback and keep your entry small.",
        "apply_tomorrow_es": "Cómo aplicarlo mañana: espera el temporizador y el retroceso antes de entrar.",
        "apply_tomorrow_en": "How to apply it tomorrow: wait for the timer and pullback before entering.",
    },
    "risk_1pct": {
        "intro_category": "risk_control",
        "keywords": ("1%", "one percent", "uno por ciento"),
        "rule_es": "REGLA: Máximo 1% de riesgo por operación, calculado antes de entrar.",
        "rule_en": "RULE: Cap every trade at 1% risk, sized before you click.",
        "apply_tomorrow_es": "Cómo aplicarlo mañana: calcula tu lotaje al 1% antes de las 9:30 NY.",
        "apply_tomorrow_en": "How to apply it tomorrow: calculate your 1% lot size before 9:30 NY.",
    },
    "wallet_barrier": {
        "intro_category": "discipline",
        "keywords": ("barrier", "barrera", "wallet", "billetera", "3,700", "3700", "base balance", "balance base"),
        "rule_es": "REGLA: Al acercarte a tu barrera de cuenta, retira ganancias a tu billetera.",
        "rule_en": "RULE: Near your account barrier, move profits to your wallet out of sight.",
        "apply_tomorrow_es": "Cómo aplicarlo mañana: aparta las ganancias por encima de tu balance base.",
        "apply_tomorrow_en": "How to apply it tomorrow: set aside profits above your base balance.",
    },
    "liquidity_trap": {
        "intro_category": "discipline",
        "keywords": ("barrido", "sweep", "liquidez", "liquidity", "mecha", "wick", "trampa", "trap", "stop"),
        "rule_es": "REGLA: Sin cierre de vela tras el barrido de liquidez, no hay entrada.",
        "rule_en": "RULE: No candle close after the liquidity sweep means no entry.",
        "apply_tomorrow_es": "Cómo aplicarlo mañana: espera el cierre completo tras la mecha de apertura.",
        "apply_tomorrow_en": "How to apply it tomorrow: wait for the full candle close after the opening wick.",
    },
    "candle_confirmation": {
        "intro_category": "confirmation",
        "keywords": ("cierre", "close", "vela", "candle", "señal", "signal", "reloj", "clock", "timer"),
        "rule_es": "REGLA: La señal solo cuenta cuando cierra la vela, nunca a mitad.",
        "rule_en": "RULE: The signal only counts on the candle close, never mid-bar.",
        "apply_tomorrow_es": "Cómo aplicarlo mañana: manos quietas hasta que el reloj cierre la vela.",
        "apply_tomorrow_en": "How to apply it tomorrow: hands off until the candle clock finishes.",
    },
    "ruthless_market": {
        "intro_category": "discipline",
        "keywords": ("ruthless", "perdona", "fund", "fondear", "backup", "respaldo", "disciplina", "discipline"),
        "rule_es": "REGLA: Si no cortas la pérdida pequeña, el mercado te vacía la cuenta.",
        "rule_en": "RULE: If you don't cut small losses, the market drains your account.",
        "apply_tomorrow_es": "Cómo aplicarlo mañana: define tu límite diario antes de abrir el gráfico.",
        "apply_tomorrow_en": "How to apply it tomorrow: set your daily loss cap before opening the chart.",
    },
    "patience_wait": {
        "intro_category": "discipline",
        "keywords": ("paciencia", "patience", "espera", "wait", "manos quietas", "demo", "pequeño", "small"),
        "rule_es": "REGLA: No operar un mal escenario también protege tu capital.",
        "rule_en": "RULE: Skipping a messy setup protects your capital too.",
        "apply_tomorrow_es": "Cómo aplicarlo mañana: si no ves confirmación limpia, cierra la plataforma.",
        "apply_tomorrow_en": "How to apply it tomorrow: if confirmation isn't clean, close the chart.",
    },
}

# Reusable cached lip-synced intro hook categories (generated once via Muse 2.0, 0 daily generations)
INTRO_HOOK_LIBRARY: dict[str, dict[str, Any]] = {
    "confirmation": {
        "id": "intro_confirmation",
        "clip_es": "intro_hook_confirmation_es.mp4",
        "clip_en": "intro_hook_confirmation_en.mp4",
        "spoken_es": "No entres solo porque el precio rompe. Mira cómo Zuri confirma antes de operar.",
        "spoken_en": "Don't enter just because price breaks. Watch how Zuri confirms before trading.",
        "onscreen_es": "ESPERA CONFIRMACIÓN ANTES DEL CLIC",
        "onscreen_en": "WAIT FOR CONFIRMATION BEFORE CLICKING",
        "rule_onscreen_es": {
            "spx_pairing": "NO ENTRES SIN CONFIRMACIÓN EN SPX",
            "atm_pullback": "ESPERA EL RETROCESO A ZONA ATM",
            "candle_confirmation": "ESPERA EL CIERRE DE VELA",
        },
        "rule_onscreen_en": {
            "spx_pairing": "DON'T ENTER SPX WITHOUT CONFIRMATION",
            "atm_pullback": "WAIT FOR THE ATM PULLBACK",
            "candle_confirmation": "WAIT FOR THE CANDLE CLOSE",
        },
    },
    "risk_control": {
        "id": "intro_risk_control",
        "clip_es": "intro_hook_risk_control_es.mp4",
        "clip_en": "intro_hook_risk_control_en.mp4",
        "spoken_es": "Arriesgar de más en una sola entrada vacía tu cuenta. Mira esta regla del uno por ciento.",
        "spoken_en": "Risking too much on one trade drains your account. Watch this 1% risk rule.",
        "onscreen_es": "ARRIESGAR DE MÁS VACÍA TU CUENTA",
        "onscreen_en": "OVER-RISKING ONE TRADE DRAINS YOUR ACCOUNT",
        "rule_onscreen_es": {},
        "rule_onscreen_en": {},
    },
    "discipline": {
        "id": "intro_discipline",
        "clip_es": "intro_hook_discipline_es.mp4",
        "clip_en": "intro_hook_discipline_en.mp4",
        "spoken_es": "El mercado no perdona la impaciencia en la apertura. Mira esta regla que protege tu cuenta.",
        "spoken_en": "The market punishes impatience at the open. Watch this discipline rule.",
        "onscreen_es": "LA IMPACIENCIA EN LA APERTURA CUESTA CARO",
        "onscreen_en": "IMPATIENCE AT THE OPEN COSTS YOUR ACCOUNT",
        "rule_onscreen_es": {
            "liquidity_trap": "ESPERA EL CIERRE TRAS EL BARRIDO",
            "ruthless_market": "CORTA LA PÉRDIDA ANTES QUE CREZCA",
            "patience_wait": "NO OPERAR UN MAL ESCENARIO PROTEGE",
        },
        "rule_onscreen_en": {
            "liquidity_trap": "WAIT FOR THE CLOSE AFTER THE SWEEP",
            "ruthless_market": "CUT SMALL LOSSES BEFORE THEY GROW",
            "patience_wait": "SKIPPING MESSY SETUPS PROTECTS CAPITAL",
        },
    },
}


# Faithful rules: every requirement must occur together in one quoted passage.
# Patterns cover both the coach's English audio (including common ASR spellings)
# and Spanish captions used only when the audio transcript is unavailable.
GROUNDED_RULES: tuple[dict[str, Any], ...] = (
    {
        "id": "candle_close_discipline", "topics": ("candle_close_discipline",), "intro": "discipline",
        "evidence": (r"\b(?:waiting|esperando)\b", r"\b(?:candle to close|cierre (?:de )?la vela)\b"),
        "es": "Espera a que cierre la vela antes de entrar; todo puede cambiar al final.",
        "en": "Wait for the candle to close before entering; last-minute moves can change everything.",
        "apply_es": "Cómo aplicarlo mañana: espera el cierre completo de la vela antes de hacer clic.",
        "apply_en": "How to apply it tomorrow: wait for the full candle close before clicking.",
    },
    {
        "id": "atm_vs_vg_pending", "topics": ("atm_vs_vg_pending",), "intro": "risk_control",
        "evidence": (r"\b(?:pending\w*|pendiente\w*)\b", r"\b(?:stop loss|l[íi]mite de p[ée]rdida)\b"),
        "es": "En ATM espera las zonas pendientes más cerca del límite de pérdida para mejorar tu relación.",
        "en": "In ATM, wait for pending pullback zones closer to your stop loss for better risk-reward.",
        "apply_es": "Cómo aplicarlo mañana: no persigas la primera línea; prioriza la zona de retroceso.",
        "apply_en": "How to apply it tomorrow: do not chase the first entry; wait for the pending pullback zone.",
    },
    {
        "id": "micro_demo_lot_sizing", "topics": ("micro_demo_lot_sizing",), "intro": "risk_control",
        "evidence": (r"\b(?:micro|demo)\b", r"\b(?:lot size\w*|tama[ñn]o de lote|lote m[áa]s peque[ñn]o)\b"),
        "es": "Practica en demo o con el lote más pequeño hasta dominar el lotaje de tu cuenta.",
        "en": "Practice on demo or the smallest lot size until you know the right lot size for your account.",
        "apply_es": "Cómo aplicarlo mañana: valida tu tamaño de lote en demo o micro antes de subir riesgo.",
        "apply_en": "How to apply it tomorrow: dial in your lot size on demo or micro before sizing up.",
    },
    {
        "id": "pullback_gray_line", "topics": ("pullback_gray_line",), "intro": "discipline",
        "evidence": (r"\b(?:gray line|l[íi]nea gris)\b", r"\b(?:pullback|retroceso|deeper|profunda)\b"),
        "es": "La primera entrada es la más débil; ten paciencia y busca el retroceso profundo.",
        "en": "The first gray-line entry is the weakest; stay patient and aim for the deeper pullback.",
        "apply_es": "Cómo aplicarlo mañana: no te asustes por el primer retroceso; planifica tu mejor zona.",
        "apply_en": "How to apply it tomorrow: expect pullback on first entry and plan for the deeper zone.",
    },
    {
        "id": "spx_vg_pair_odds", "topics": ("spx_vg_pair_odds",), "intro": "confirmation",
        "evidence": (r"\bspx\b", r"\b(?:vg sell|venta vg)\b", r"\b(?:us30|us 30|nas100|nas 100)\b"),
        "es": "Empareja la señal VG en SPX con US30 y NAS100 para aumentar la probabilidad.",
        "en": "Pair a VG signal on SPX with US30 and NAS100 to increase confirmation odds.",
        "apply_es": "Cómo aplicarlo mañana: confirma alineación en US30 o NAS100 antes de operar SPX.",
        "apply_en": "How to apply it tomorrow: confirm alignment on US30 or NAS100 before trading SPX.",
    },
    {
        "id": "nas_wide_pullback_lots", "topics": ("nas_wide_pullback_lots",), "intro": "risk_control",
        "evidence": (r"\bnas(?:100)?\b", r"\b(?:pullback region|zona de retroceso)\b", r"\b(?:lower on your lot|0\.01|bajen.*lote)\b"),
        "es": "Cuando NAS100 tiene un retroceso amplio, reduce tu tamaño de lote incluso a 0.01.",
        "en": "When NAS100 has a wide pullback region, lower your lot size down to 0.01 if needed.",
        "apply_es": "Cómo aplicarlo mañana: mide el rango del retroceso antes de entrar y baja el lote.",
        "apply_en": "How to apply it tomorrow: check the pullback range first and cut your lot size when it is wide.",
    },
    {
        "id": "trap_day_skip_wait", "topics": ("trap_day_skip_wait",), "intro": "discipline",
        "evidence": (r"\b(?:trap day|d[íi]a trampa)\b", r"\b(?:wait|esperar|previous high|m[áa]ximo anterior)\b"),
        "es": "En un día trampa cerca de un máximo anterior, omite la entrada dudosa y espera.",
        "en": "On a trap day near a previous high, skip the iffy setup and wait.",
        "apply_es": "Cómo aplicarlo mañana: si el contexto se ve sucio o riesgoso, no operes y protege tu capital.",
        "apply_en": "How to apply it tomorrow: if structure looks messy near a key high, sit out and protect capital.",
    },
    {
        "id": "spx_timer_pullback_buy", "topics": ("spx_timer_pullback_buy",), "intro": "discipline",
        "evidence": (r"\bspx\b", r"\b(?:timer|temporizador)\b", r"\b(?:pullback|retroceso)\b"),
        "es": "Espera el temporizador en SPX, vigila el retroceso y mantén la disciplina en la entrada.",
        "en": "Wait for the timer on SPX, watch for the pullback, and hold with discipline once confirmed.",
        "apply_es": "Cómo aplicarlo mañana: sincroniza tu entrada con el temporizador y el retroceso en SPX.",
        "apply_en": "How to apply it tomorrow: time your SPX entry with the candle timer and pullback.",
    },
    {
        "id": "us30_big_pullback_small_first", "topics": ("us30_big_pullback_small_first",), "intro": "risk_control",
        "evidence": (r"\bus\s*30\b", r"\b(?:small on first entry|peque[ñn]o en la primera entrada)\b"),
        "es": "En retrocesos amplios de US30, entra pequeño en la primera posición y espera el retroceso.",
        "en": "On a wide US30 pullback, start small on the first entry and wait for the pullback.",
        "apply_es": "Cómo aplicarlo mañana: divide tu riesgo en US30 y entra pequeño en la primera línea.",
        "apply_en": "How to apply it tomorrow: keep your first US30 entry small when the pullback zone is wide.",
    },
    {
        "id": "vg_boxes_average_risk", "topics": ("vg_boxes_average_risk",), "intro": "risk_control",
        "evidence": (r"\b(?:boxes|cajas)\b", r"\b(?:average\w*|promedio)\b", r"\b(?:pull\s*back|retroceso|risk\w*|arriesg\w*)\b"),
        "es": "Las cajas VG muestran tu riesgo promedio de retroceso antes de definir tu lote.",
        "en": "VG pullback boxes show your average trade risk before you size your lot.",
        "apply_es": "Cómo aplicarlo mañana: revisa el rango promedio de la caja VG antes de calcular tu lote.",
        "apply_en": "How to apply it tomorrow: measure the VG average pullback box before sizing your trade.",
    },
    {
        "id": "spx_pairing", "topics": ("spx_pairing",), "intro": "confirmation",
        "evidence": (r"\bspx\b", r"\b(?:pair\w*|emparej\w*)\b"),
        "reject": r"\b(?:don't|do not|never|no es|no emparej\w*)\s+(?:just\s+)?(?:pair|emparej)",
        "es": "Empareja SPX con otro índice.",
        "en": "Pair SPX with another index.",
        "apply_es": "Cómo aplicarlo mañana: compara SPX con otro índice antes de operar.",
        "apply_en": "How to apply it tomorrow: compare SPX with another index before trading.",
        "context": r"\b(?:one of these|another|us30|us 30|nas100|nas 100|now it's 100|índice\w*)\b",
    },
    {
        "id": "atm_pullback", "topics": ("nas_atm_risk", "atm_pullback"), "intro": "discipline",
        "evidence": (r"\batm\b", r"\b(?:bigger range|wider range|rango más amplio|rango mas amplio)\b",
                     r"\b(?:do not|don't|dont|no)\s+(?:risk|arriesg\w*)\b"),
        "es": "En ATM el rango es más amplio — espera confirmación y no arriesgues de más.",
        "en": "ATM is a wider range — wait for confirmation and do not risk too much.",
        "apply_es": "Cómo aplicarlo mañana: en ATM espera confirmación antes de entrar y reduce tu riesgo.",
        "apply_en": "How to apply it tomorrow: in ATM, wait for confirmation before entering and risk less.",
    },
    {
        "id": "wallet_barrier", "topics": ("barrier_discipline", "wallet_barrier"), "intro": "discipline",
        "evidence": (r"\b(?:barrier|barrera)\w*", r"\b(?:wallet|billetera)\b", r"\b(?:profits?|ganancias)\b"),
        "es": "Al acercarte a tu barrera, pasa las ganancias a tu billetera.",
        "en": "Near your barrier, move your profits into your wallet.",
        "apply_es": "Cómo aplicarlo mañana: si te acercas a tu barrera, aparta las ganancias en tu billetera.",
        "apply_en": "How to apply it tomorrow: near your barrier, set profits aside in your wallet.",
    },
    {
        "id": "demo_practice", "topics": ("demo_discipline",), "intro": "discipline",
        "evidence": (r"\bdemo\b", r"\b(?:stay on demo|quédate en demo|sigan en demo|sigue en demo)\b"),
        "es": "Si estás en demo, quédate en demo y practica.",
        "en": "If you are on demo, stay on demo and practice.",
        "apply_es": "Cómo aplicarlo mañana: si estás en demo, sigue practicando ahí.",
        "apply_en": "How to apply it tomorrow: if you are on demo, keep practicing there.",
    },
    {
        "id": "account_survival", "topics": ("account_survival",), "intro": "discipline",
        "evidence": (r"\b(?:survival|supervivencia)\b", r"\b(?:account|cuenta)\b"),
        "es": "En trading, lo principal es que tu cuenta sobreviva.",
        "en": "The whole point of trading is the survival of your account.",
        "apply_es": "Cómo aplicarlo mañana: antes de operar, prioriza la supervivencia de tu cuenta.",
        "apply_en": "How to apply it tomorrow: prioritize your account's survival before trading.",
    },
    {
        "id": "wait_for_timer", "topics": ("nas_atm_risk",), "intro": "discipline",
        "evidence": (r"\b(?:wait\w*|esper\w*)\b", r"\b(?:timer|temporizador)\b"),
        "es": "Espera al temporizador.",
        "en": "Wait for the timer.",
        "apply_es": "Cómo aplicarlo mañana: espera al temporizador antes de entrar.",
        "apply_en": "How to apply it tomorrow: wait for the timer before entering.",
    },
    {
        "id": "stop_overrisk", "topics": ("demo_discipline",), "intro": "discipline",
        "evidence": (r"\b(?:stop risking it all|deja de arriesgarlo todo|dejen de arriesgarlo todo)\b",),
        "es": "Deja de arriesgarlo todo.",
        "en": "Stop risking it all.",
        "apply_es": "Cómo aplicarlo mañana: no arriesgues toda tu cuenta.",
        "apply_en": "How to apply it tomorrow: do not risk your entire account.",
    },
    {
        "id": "ruthless_market", "topics": ("ruthless_market",), "intro": "discipline",
        "evidence": (r"\b(?:market|mercado)\b", r"\b(?:take your money|takes your money|quita\w* (?:el|tu) dinero)\b"),
        "es": "El mercado puede quitarte tu dinero.",
        "en": "The market can take your money.",
        "apply_es": "Cómo aplicarlo mañana: recuerda que el mercado puede quitarte tu dinero.",
        "apply_en": "How to apply it tomorrow: remember that the market can take your money.",
    },
    {
        "id": "market_returns", "topics": ("ruthless_market",), "intro": "discipline",
        "evidence": (r"\b(?:back in the markets? tomorrow|mañana volvemos al mercado)\b",),
        "es": "Recuerda: mañana el mercado vuelve a abrir.",
        "en": "Remember: we are back in the markets tomorrow.",
        "apply_es": "Cómo aplicarlo mañana: recuerda que habrá otra sesión de mercado.",
        "apply_en": "How to apply it tomorrow: remember there will be another market session.",
    },
    {
        'id': 'wide_pullback_smaller_lots',
        'topics': ('nas_wide_pullback_lots',),
        'intro': 'risk_control',
        'evidence': ('big pullback region', '0\\.01'),
        'es': 'Si el retroceso es muy amplio, reduce el tamaño de tu lote.',
        'en': 'If the pullback region is very big, use a smaller lot size.',
        'apply_es': 'Cómo aplicarlo mañana: ajusta el tamaño del lote al tamaño del retroceso antes de entrar.',
        'apply_en': 'How to apply it tomorrow: adjust your lot size to the pullback region before entering.',
    },
    {
        'id': 'small_first_entry_pullback',
        'topics': ('us30_big_pullback_small_first',),
        'intro': 'discipline',
        'evidence': ('small on first entry', 'pulls back'),
        'es': 'Empieza con una entrada pequeña y amplía solo cuando haya retroceso.',
        'en': 'Start small on the first entry and add more when it pulls back.',
        'apply_es': 'Cómo aplicarlo mañana: divide tu entrada y espera el retroceso antes de agregar.',
        'apply_en': 'How to apply it tomorrow: split your entry and wait for the pullback before adding.',
    },
)


def _quote_norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w%áéíóúüñ']+", " ", str(text or "").lower().replace("’", "'"))).strip()


def _cue_entries(clip: dict[str, Any], key: str) -> list[str]:
    out: list[str] = []
    for cue in clip.get(key) or []:
        if isinstance(cue, (list, tuple)) and len(cue) >= 3:
            txt = str(cue[2]).strip()
        elif isinstance(cue, dict):
            txt = str(cue.get("text") or "").strip()
        else:
            txt = ""
        if txt:
            out.append(txt)
    return out


def _split_sentences(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"(?<=[.!?])\s+", str(text or "").strip()) if p.strip()]


def _lesson_passages(clip: dict[str, Any], lang: str) -> list[dict[str, Any]]:
    """Build contiguous quoted passages from the actual audio transcript or the clip's cues."""
    units: list[dict[str, Any]] = []
    origin = "cues"
    words = clip.get("spoken_words")
    if words:
        origin = "audio"
        cur: list[dict[str, Any]] = []
        for i, w in enumerate(words):
            cur.append(w)
            raw = str(w.get("word") or "").strip()
            nxt = words[i + 1] if i + 1 < len(words) else None
            pause = float(nxt["start"]) - float(w["end"]) if nxt is not None else 0.0
            if nxt is None or raw.endswith((".", "?", "!")) or pause >= 0.65 or (raw.endswith(",") and len(cur) >= 12):
                units.append({
                    "text": " ".join(str(x["word"]).strip() for x in cur),
                    "start": float(cur[0]["start"]),
                    "end": float(cur[-1]["end"]),
                })
                cur = []
    elif str(clip.get("transcript") or "").strip():
        origin = "transcript"
        units = [{"text": t} for t in _split_sentences(str(clip["transcript"]))]
    else:
        for key in ("cues_en", f"cues_{lang}", "cues_es"):
            entries = _cue_entries(clip, key)
            if entries:
                for cue in clip.get(key) or []:
                    if isinstance(cue, (list, tuple)) and len(cue) >= 3:
                        for t in _split_sentences(str(cue[2])):
                            units.append({"text": t, "start": float(cue[0]), "end": float(cue[1])})
                    elif isinstance(cue, dict) and cue.get("text"):
                        units.extend({"text": t} for t in _split_sentences(str(cue["text"])))
                origin = key
                break

    passages: list[dict[str, Any]] = []
    for width in (1, 2, 3):
        for i in range(0, len(units) - width + 1):
            group = units[i:i + width]
            text = " ".join(u["text"] for u in group).strip()
            if width > 1 and len(text.split()) > 48:
                continue
            p: dict[str, Any] = {"text": text, "origin": origin}
            if "start" in group[0]:
                p["start"] = group[0]["start"]
                p["end"] = group[-1]["end"]
            passages.append(p)
    return passages


def _rule_matches(spec: dict[str, Any], text: str) -> bool:
    low = str(text or "").lower().replace("’", "'")
    if not all(re.search(pat, low) for pat in spec["evidence"]):
        return False
    if spec.get("context") and not re.search(spec["context"], low):
        return False
    if spec.get("reject") and re.search(spec["reject"], low):
        return False
    return True


def _grounded_lesson(spec: dict[str, Any], passage: dict[str, Any], lang: str) -> dict[str, str]:
    prefix = "REGLA: " if lang == "es" else "RULE: "
    lesson = {
        "rule_id": str(spec["id"]),
        "intro_category": str(spec["intro"]),
        "rule_card": prefix + str(spec[lang]),
        "apply_tomorrow": str(spec[f"apply_{lang}"]),
        "source_quote": str(passage["text"]),
        "source_origin": str(passage["origin"]),
        "rule_template": str(spec["id"]),
    }
    if "start" in passage:
        lesson["source_start_s"] = f"{float(passage['start']):.3f}"
        lesson["source_end_s"] = f"{float(passage['end']):.3f}"
    check_language_separation(lesson["rule_card"], lang)
    check_language_separation(lesson["apply_tomorrow"], lang)
    return lesson


def _clip_transcript_text(clip: dict[str, Any], lesson: dict[str, str], lang: str) -> str:
    origin = lesson.get("source_origin", "")
    if origin == "audio":
        return " ".join(str(w.get("word") or "").strip() for w in clip.get("spoken_words") or [])
    if origin == "transcript":
        return str(clip.get("transcript") or "")
    if origin in ("cues_en", "cues_es"):
        return " ".join(" ".join(_split_sentences(t)) for t in _cue_entries(clip, origin))
    return ""


def assert_lesson_grounded(
    lesson: dict[str, str],
    clip: dict[str, Any],
    lang: str,
    *,
    dur_s: float | None = None,
) -> None:
    """Reject a rule unless its quoted source is inside this window and supports the displayed rule."""
    if clip.get("use_verified_lesson_cues") and clip.get("cues_en") and lesson.get("source_origin") in ("cues_en", "cues_es"):
        clip = dict(clip)
        clip.pop("spoken_words", None)
    quote = str(lesson.get("source_quote") or "").strip()
    full = _clip_transcript_text(clip, lesson, lang)
    if not quote or not full or f" {_quote_norm(quote)} " not in f" {_quote_norm(full)} ":
        raise RuntimeError("Rule card guard failed: source quote is missing from the clip transcript")
    if dur_s is not None and lesson.get("source_end_s") not in (None, ""):
        if float(lesson["source_end_s"]) > float(dur_s) + 0.05 or float(lesson.get("source_start_s") or 0) < 0:
            raise RuntimeError("Rule card guard failed: source quote falls outside the rendered window")
    template = lesson.get("rule_template") or ""
    prefix = "REGLA: " if lang == "es" else "RULE: "
    if template == "clip_paraphrase":
        body = str(lesson.get("rule_card") or "")
        if not body.startswith(prefix):
            raise RuntimeError("Rule card guard failed: unexpected rule card")
        shown = body[len(prefix):].strip()
        # Generic cards are verbatim source captions (with terminal punctuation normalized).
        if _quote_norm(shown) != _quote_norm(quote.rstrip(" .!?")):
            # Spanish generic fallback stores the displayed Spanish caption separately only
            # when it was paired with an English audio quote.
            if not (
                lang == "es"
                and lesson.get("source_translation")
                and _quote_norm(shown) == _quote_norm(str(lesson["source_translation"]).rstrip(" .!?"))
                and any(_quote_norm(str(lesson["source_translation"])) == _quote_norm(t)
                        for t in _cue_entries(clip, "cues_es"))
            ):
                raise RuntimeError("Rule card guard failed: displayed rule differs from its source")
        return
    spec = next((s for s in GROUNDED_RULES if s["id"] == template), None)
    if spec is None or not _rule_matches(spec, quote):
        raise RuntimeError("Rule card guard failed: quoted line does not support the rule")
    if lesson.get("rule_card") != prefix + str(spec[lang]):
        raise RuntimeError("Rule card guard failed: displayed rule was changed after grounding")
    if lesson.get("apply_tomorrow") != str(spec[f"apply_{lang}"]):
        raise RuntimeError("Rule card guard failed: application text was changed after grounding")


def extract_clip_lesson(zuri_clip: dict[str, Any] | None, lang: str) -> dict[str, str]:
    """Choose a rule tied to a quoted line actually present in the Coach Zuri clip window."""
    lang = "es" if lang == "es" else "en"
    clip = zuri_clip or {}
    if clip.get("use_verified_lesson_cues") and clip.get("cues_en"):
        # Curated captions were checked against the recording. Runtime tiny-Whisper
        # output is noisier; the audio is still verified separately against these captions.
        clip = dict(clip)
        clip.pop("spoken_words", None)
        clip.pop("transcript", None)
    topic = str(clip.get("topic") or "").strip().lower()
    passages = _lesson_passages(clip, lang)
    ordered = sorted(GROUNDED_RULES, key=lambda s: 0 if topic in s["topics"] else 1)
    for spec in ordered:
        for passage in passages:
            if _rule_matches(spec, passage["text"]):
                lesson = _grounded_lesson(spec, passage, lang)
                assert_lesson_grounded(lesson, clip, lang)
                return lesson

    # No curated rule fits: repeat one complete statement from the clip itself.
    # Never substitute a headline or an invented generic trading instruction.
    candidates: list[tuple[dict[str, Any], str]] = []
    if clip.get("spoken_words") and lang == "es":
        import difflib

        actual = list(clip["spoken_words"])
        en = list(clip.get("cues_en") or [])
        es = list(clip.get("cues_es") or [])
        for j, cue in enumerate(en):
            if j >= len(es):
                break
            st, en_t = float(cue[0]), float(cue[1])
            selected = [w for w in actual if float(w["start"]) >= st - 0.35 and float(w["start"]) < en_t - 0.15]
            if not selected:
                continue
            quote = " ".join(str(w["word"]) for w in selected)
            a, b = set(_quote_norm(cue[2]).split()), set(_quote_norm(quote).split())
            if not a or len(a & b) / len(a) < 0.55:
                continue
            candidates.append((
                {"text": quote, "origin": "audio", "start": float(selected[0]["start"]), "end": float(selected[-1]["end"])},
                str(es[j][2]),
            ))
    else:
        key = f"cues_{lang}"
        if not clip.get("spoken_words") and not clip.get("transcript"):
            for t in _cue_entries(clip, key):
                candidates.append(({"text": t, "origin": key}, t))
        else:
            for p in passages:
                candidates.append((p, str(p["text"])))

    for passage, shown in candidates:
        text = str(shown).strip()
        if len(text) > 95 or len(text.split()) < 3 or text.endswith(("...", "…", ",", ":")):
            continue
        if lang == "es" and passage["origin"] == "transcript":
            # A raw transcript without language information is not safe to display as Spanish.
            continue
        prefix = "REGLA: " if lang == "es" else "RULE: "
        clean = text.rstrip(" .")
        rule = prefix + clean + ("" if clean.endswith(("?", "!")) else ".")
        apply_text = (
            f"Cómo aplicarlo mañana: repasa esta frase antes de operar: «{clean}»"
            if lang == "es"
            else f"How to apply it tomorrow: review this line before trading: \"{clean}\""
        )
        if len(apply_text) > 150:
            apply_text = (
                "Cómo aplicarlo mañana: repasa esta frase antes de operar."
                if lang == "es"
                else "How to apply it tomorrow: review this line before trading."
            )
        lesson = {
            "rule_id": "clip_paraphrase",
            "intro_category": "discipline",
            "rule_card": rule,
            "apply_tomorrow": apply_text,
            "source_quote": str(passage["text"]),
            "source_origin": str(passage["origin"]),
            "rule_template": "clip_paraphrase",
        }
        if lang == "es" and passage["origin"] == "audio":
            lesson["source_translation"] = text
        if "start" in passage:
            lesson["source_start_s"] = f"{float(passage['start']):.3f}"
            lesson["source_end_s"] = f"{float(passage['end']):.3f}"
        try:
            check_language_separation(rule, lang)
            check_language_separation(apply_text, lang)
            assert_lesson_grounded(lesson, clip, lang)
        except ValueError:
            continue
        return lesson
    raise RuntimeError("Rule card guard failed: no faithful rule can be tied to this clip's transcript")


# ------------------------------------------------------------------ Point 2: Named Series Rotation
NAMED_SERIES: tuple[dict[str, str], ...] = (
    {
        "id": "rule_of_day",
        "name_es": "La regla del día",
        "badge_es": "LA REGLA DEL DÍA",
        "name_en": "Rule of the Day",
        "badge_en": "RULE OF THE DAY",
    },
    {
        "id": "opening_mistake",
        "name_es": "Error de apertura",
        "badge_es": "ERROR DE APERTURA",
        "name_en": "Opening Mistake",
        "badge_en": "OPENING MISTAKE",
    },
    {
        "id": "zuri_called_it",
        "name_es": "Zuri lo vio antes",
        "badge_es": "ZURI LO VIO ANTES",
        "name_en": "Zuri Called It",
        "badge_en": "ZURI CALLED IT",
    },
)


# ------------------------------------------------------------------ Point 3 & 4: Weekday Single-CTA Rotation + Keyword Funnel
CTA_CATALOG: dict[str, dict[str, Any]] = {
    "calculator": {
        "id": "calculator",
        "keyword_es": "RIESGO",
        "keyword_en": "RISK",
        "deeplink_es": "https://t.me/mercado930_bot?start=riesgo",
        "deeplink_en": "https://207-246-95-46.sslip.io/go/calc_en?src=tiktok&utm_source=tiktok&utm_medium=caption&utm_campaign=daily_short",
        "url_es": LINKS["calculator_es"],
        "url_en": "https://207-246-95-46.sslip.io/go/calc_en?src=tiktok&utm_source=tiktok&utm_medium=caption&utm_campaign=daily_short",
        "headline_es": "CALCULADORA 1% GRATIS",
        "headline_en": "FREE 1% CALCULATOR",
        "pill_es": "ESCRIBE RIESGO A @mercado930_bot · EN EL PERFIL",
        "pill_en": "SIZE YOUR LOT BEFORE YOU ENTER · LINK IN PROFILE",
        "spoken_cta_es": "Escribe RIESGO al bot en Telegram para tu calculadora del uno por ciento gratis. Enlace en el perfil.",
        "spoken_cta_en": "Size your lot before you enter. Grab the free 1% calculator, link in profile.",
        "caption_cta_es": (
            "Escribe RIESGO a @mercado930_bot en Telegram para recibir la calculadora del 1% gratis: "
            "https://t.me/mercado930_bot?start=riesgo (también en el perfil)."
        ),
        "caption_cta_en": (
            "Size your lot before you enter. Grab the free 1% calculator: "
            "https://207-246-95-46.sslip.io/go/calc_en?src=tiktok&utm_source=tiktok&utm_medium=caption&utm_campaign=daily_short (link in profile)."
        ),
    },
    "telegram": {
        "id": "telegram",
        "keyword_es": "CALCULADORA",
        "keyword_en": "CALC",
        "deeplink_es": "https://t.me/mercado930_bot?start=calculadora",
        "deeplink_en": "https://t.me/mercado930",
        "url_es": LINKS["telegram_channel"],
        "url_en": LINKS["telegram_channel"],
        "headline_es": "ÚNETE AL TELEGRAM DE MERCADO 930",
        "headline_en": "JOIN DAILY MARKET UPDATES",
        "pill_es": "ESCRIBE CALCULADORA A @mercado930_bot · EN EL PERFIL",
        "pill_en": "JOIN DAILY MARKET UPDATES · LINK IN PROFILE",
        "spoken_cta_es": "Únete al Telegram diario de Mercado novecientos treinta o escribe CALCULADORA al bot. Enlace en el perfil.",
        "spoken_cta_en": "Join the daily market updates on Telegram. Link in profile.",
        "caption_cta_es": (
            "Únete al Telegram diario (https://t.me/mercado930) o escribe CALCULADORA a @mercado930_bot: "
            "https://t.me/mercado930_bot?start=calculadora (enlace en el perfil)."
        ),
        "caption_cta_en": (
            "Join the daily market updates on Telegram: https://t.me/mercado930 (link in profile)."
        ),
    },
    "vg_crucial": {
        "id": "vg_crucial",
        "keyword_es": "VG",
        "keyword_en": "VG",
        "deeplink_es": "https://t.me/mercado930_bot?start=vg",
        "deeplink_en": "https://207-246-95-46.sslip.io/go/vglive?src=social&utm_source=social&utm_medium=caption&utm_campaign=daily_short",
        "url_es": LINKS["vg"],
        "url_en": LINKS["vg"],
        "crucial_url": LINKS["crucial"],
        "headline_es": "VECTOR GAMES + CRUCIAL MARKETS",
        "headline_en": "VECTOR GAMES + CRUCIAL MARKETS",
        "pill_es": "ESCRIBE VG O CRUCIAL A @mercado930_bot · EN EL PERFIL",
        "pill_en": "VECTOR GAMES + CRUCIAL MARKETS · LINKS IN PROFILE",
        "spoken_cta_es": "Escribe VG o CRUCIAL al bot para Vector Games y Crucial Markets. Enlace en el perfil.",
        "spoken_cta_en": "Find Vector Games and Crucial Markets through the links in profile.",
        "reason_es": "Esto lo analicé en la sesión en vivo de VG · Así abres cuenta en Crucial con riesgo controlado.",
        "reason_en": "I broke this down in the VG live session · Open a Crucial account with strict risk control.",
        "caption_cta_es": (
            "Esto lo analicé en la sesión en vivo de VG y así abres cuenta en Crucial con riesgo controlado. "
            "Escribe VG o CRUCIAL a @mercado930_bot en Telegram: https://t.me/mercado930_bot?start=vg "
            "(enlaces en el perfil: VG https://207-246-95-46.sslip.io/go/vglive?src=social&utm_source=social&utm_medium=caption&utm_campaign=daily_short · "
            "Crucial https://207-246-95-46.sslip.io/go/cm?src=social&utm_source=social&utm_medium=caption&utm_campaign=daily_short)."
        ),
        "caption_cta_en": (
            "I broke this down in the VG live session and how to open a Crucial account with controlled risk. "
            "(Links in profile: VG https://207-246-95-46.sslip.io/go/vglive?src=social&utm_source=social&utm_medium=caption&utm_campaign=daily_short · "
            "Crucial https://207-246-95-46.sslip.io/go/cm?src=social&utm_source=social&utm_medium=caption&utm_campaign=daily_short)."
        ),
    },
}

WEEKDAY_CTA_SCHEDULE: dict[int, str] = {
    0: "calculator",  # Monday
    1: "telegram",    # Tuesday
    2: "calculator",  # Wednesday
    3: "telegram",    # Thursday
    4: "vg_crucial",  # Friday
    5: "calculator",  # Saturday
    6: "telegram",    # Sunday
}


# ------------------------------------------------------------------ Point 6: Pain-Point Hooks (zero unsourced stats)
PAIN_POINT_HOOKS: dict[str, tuple[dict[str, str], ...]] = {
    "es": (
        {"id": "pain_blew_930", "text": "Perdí cuentas por esto a las 9:30"},
        {"id": "pain_open_mistake", "text": "El error de la apertura que vacía cuentas"},
        {"id": "pain_stop_before_move", "text": "Por esto te saca el stop antes del movimiento"},
        {"id": "pain_930_trap", "text": "La trampa de las 9:30 que casi nadie espera"},
        {"id": "pain_no_rule_week", "text": "Operar sin esta regla te cuesta la semana"},
    ),
    "en": (
        {"id": "pain_blew_930", "text": "I blew accounts over this at 9:30"},
        {"id": "pain_open_mistake", "text": "The opening mistake that drains accounts"},
        {"id": "pain_stop_before_move", "text": "Why your stop gets hit before the move"},
        {"id": "pain_930_trap", "text": "The 9:30 trap almost nobody waits out"},
        {"id": "pain_no_rule_week", "text": "Trading without this rule costs your week"},
    ),
}


# ------------------------------------------------------------------ Point 7: Deterministic Winner-Bias Weights
def load_conversion_weights(path: str | Path | None = None) -> dict[str, dict[str, float]]:
    """Load deterministic weights written by automation/weekly_metrics.py (if present)."""
    target = Path(path) if path else Path(os.environ.get("CONVERSION_WEIGHTS_PATH") or DEFAULT_WEIGHTS_PATH)
    if not target.exists():
        return {}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    out: dict[str, dict[str, float]] = {}
    for bucket in ("series", "hooks", "ctas"):
        raw = data.get(bucket)
        if isinstance(raw, dict):
            cleaned: dict[str, float] = {}
            for k, v in raw.items():
                try:
                    fv = float(v)
                    if fv > 0:
                        cleaned[str(k)] = fv
                except (TypeError, ValueError):
                    pass
            if cleaned:
                out[bucket] = cleaned
    return out


def _as_date(when: dt.datetime | dt.date | None) -> dt.date:
    if isinstance(when, dt.datetime):
        return when.date()
    if isinstance(when, dt.date):
        return when
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=-4))).date()


def _deterministic_weighted_pick(
    items: list[str],
    weights: dict[str, float] | None,
    seed: str,
) -> str:
    """Pick deterministically from items using optional positive weights (no RNG/LLM)."""
    if not items:
        raise ValueError("items must be non-empty")
    if not weights:
        digest = int(hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8], 16)
        return items[digest % len(items)]
    w_list = [max(0.1, float(weights.get(it, 1.0))) for it in items]
    total = sum(w_list)
    digest = int(hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8], 16)
    point = (digest / 0xFFFFFFFF) * total
    acc = 0.0
    for it, w in zip(items, w_list):
        acc += w
        if point <= acc:
            return it
    return items[-1]


def select_series_for_date(
    lang: str,
    when: dt.datetime | dt.date | None = None,
    *,
    weights: dict[str, float] | None = None,
    slot: str = "",
) -> dict[str, str]:
    """Select the named series for the given date (rotating cleanly by day, or biased by winners)."""
    lang = "es" if lang == "es" else "en"
    day = _as_date(when)
    if weights:
        ids = [s["id"] for s in NAMED_SERIES]
        chosen_id = _deterministic_weighted_pick(ids, weights, f"series|{day.isoformat()}|{lang}|{slot}")
        chosen = next(s for s in NAMED_SERIES if s["id"] == chosen_id)
    else:
        chosen = NAMED_SERIES[day.toordinal() % len(NAMED_SERIES)]
    name = chosen["name_es"] if lang == "es" else chosen["name_en"]
    badge = chosen["badge_es"] if lang == "es" else chosen["badge_en"]
    check_language_separation(name, lang)
    check_language_separation(badge, lang)
    return {"id": chosen["id"], "name": name, "badge": badge}


def available_en_cta_ids(avatars_dir: str | Path | None = None) -> list[str]:
    """English CTAs are limited to those with a lip-synced English outro."""
    base = Path(avatars_dir) if avatars_dir else AVATARS_DIR
    configured = [cid for cid, variants in OUTRO_CLIP_POOL_EN.items() if cid in CTA_CATALOG and variants]
    existing = [
        cid for cid in configured
        if any(
            v["file"] not in EXCLUDED_AVATAR_CLIPS
            and (base / v["file"]).is_file()
            and (base / v["file"]).stat().st_size >= 10_000
            for v in OUTRO_CLIP_POOL_EN[cid]
        )
    ]
    return existing or configured[:1] or ["calculator"]


_CTA_MATCH_TOKENS: dict[str, str] = {
    "calculator": r"calculat|calculadora",
    "telegram": r"telegram",
    "vg_crucial": r"vector games|vg|crucial",
}


def assert_cta_matches(cta: dict[str, Any], spoken: str, lang: str) -> None:
    """Require the spoken outro, on-screen CTA and selected CTA to promote the same action."""
    lang = "es" if lang == "es" else "en"
    cid = str(cta.get("id") or "")
    pattern = _CTA_MATCH_TOKENS.get(cid)
    if not pattern:
        raise RuntimeError(f"Unknown CTA: {cid}")
    spoken = str(spoken or "")
    visual = f"{cta.get('headline') or ''} {cta.get('pill') or ''}"
    spoken_pattern = pattern if cid != "calculator" else pattern + r"|calcula tu lote|size your lot"
    if not re.search(spoken_pattern, spoken, re.IGNORECASE):
        raise RuntimeError(f"CTA mismatch ({lang}): spoken text does not match {cid}: {spoken!r}")
    if not re.search(pattern, str(cta.get("headline") or ""), re.IGNORECASE):
        raise RuntimeError(f"CTA mismatch ({lang}): on-screen text does not match {cid}: {visual!r}")
    for text in (spoken, visual, str(cta.get("caption_cta") or ""), str(cta.get("reason") or "")):
        check_language_separation(text, lang)
    if lang == "en":
        combined = " ".join(str(cta.get(k) or "") for k in ("headline", "pill", "caption_cta", "url", "deeplink", "reason"))
        if "@mercado930" in combined.lower() or "mercado930_bot" in combined.lower():
            raise RuntimeError("English CTA points to the Spanish Mercado 930 channel or bot")
        outro_file = str(cta.get("outro_clip_name") or "")
        for cached in OUTRO_CLIP_POOL_EN.get(cid, ()):
            if outro_file == cached["file"]:
                if spoken.strip() != cached["spoken_en"].strip():
                    raise RuntimeError("English CTA text differs from the cached lip-synced outro")
                if cid == "calculator":
                    expected = CTA_CATALOG["calculator"]
                    if cta.get("headline") != expected["headline_en"] or cta.get("pill") != expected["pill_en"]:
                        raise RuntimeError("English on-screen CTA does not match the calculator outro")
        outro_match = re.match(r"outro_cta_(calculator|telegram|vg_crucial)_", outro_file)
        if outro_match and outro_match.group(1) != cid:
            raise RuntimeError(f"English outro {outro_file} does not match CTA {cid}")


def select_cta_for_date(
    lang: str,
    when: dt.datetime | dt.date | None = None,
    *,
    weights: dict[str, float] | None = None,
    override: str | None = None,
) -> dict[str, str]:
    """Select the single CTA for the given weekday.

    Mon/Wed -> calculator (1% free calculator)
    Tue/Thu -> telegram
    Fri     -> vg_crucial (Vector Games + Crucial Markets with concrete reason)
    Sat/Sun -> deterministic winner bias if weights exist, else calculator (Sat) / telegram (Sun).
    """
    lang = "es" if lang == "es" else "en"
    day = _as_date(when)
    wd = day.weekday()
    en_available = available_en_cta_ids() if lang == "en" else []
    if override and override in CTA_CATALOG:
        cta_key = override
    elif wd in (0, 1, 2, 3, 4):
        cta_key = WEEKDAY_CTA_SCHEDULE[wd]
    elif weights:
        cta_key = _deterministic_weighted_pick(
            en_available if lang == "en" else list(CTA_CATALOG.keys()),
            weights,
            f"cta|{day.isoformat()}|{lang}",
        )
    else:
        cta_key = WEEKDAY_CTA_SCHEDULE[wd]

    if lang == "en" and cta_key not in en_available:
        if override:
            cta_key = en_available[0]
        else:
            cta_key = en_available[day.toordinal() % len(en_available)]

    spec = CTA_CATALOG[cta_key]
    headline = spec["headline_es"] if lang == "es" else spec["headline_en"]
    pill = spec["pill_es"] if lang == "es" else spec["pill_en"]
    caption_cta = spec["caption_cta_es"] if lang == "es" else spec["caption_cta_en"]
    spoken_cta = spec["spoken_cta_es"] if lang == "es" else spec["spoken_cta_en"]
    reason = (spec.get("reason_es") if lang == "es" else spec.get("reason_en")) or ""
    url = spec["url_es"] if lang == "es" else spec["url_en"]
    disclosure = AFFILIATE_DISCLOSURE[lang]
    disclaimer = EDUCATIONAL_DISCLAIMER[lang]

    for piece in (headline, pill, caption_cta, spoken_cta, reason, disclosure, disclaimer):
        if piece:
            check_language_separation(piece, lang)

    return {
        "id": spec["id"],
        "keyword": spec["keyword_es"] if lang == "es" else spec["keyword_en"],
        "deeplink": spec["deeplink_es"] if lang == "es" else spec["deeplink_en"],
        "url": url,
        "headline": headline,
        "pill": pill,
        "reason": reason,
        "caption_cta": caption_cta,
        "spoken_cta": spoken_cta,
        "outro_clip_name": f"outro_cta_{spec['id']}_{lang}.mp4",
        "affiliate_disclosure": disclosure,
        "disclaimer": disclaimer,
    }


def resolve_cached_intro_hook_clip(
    intro_category: str,
    lang: str,
    *,
    avatars_dir: str | Path | None = None,
) -> Path | None:
    """Resolve the cached lip-synced Muse intro clip matching the rule category."""
    lang = "es" if lang == "es" else "en"
    cat = (intro_category or "confirmation").strip().lower()
    if cat not in INTRO_HOOK_LIBRARY:
        cat = "confirmation"
    base = Path(avatars_dir) if avatars_dir else AVATARS_DIR
    intro_pool = INTRO_CLIP_POOL if lang == "es" else INTRO_CLIP_POOL_EN
    for variant in intro_pool.get(cat, ()):
        fname = variant["file"]
        if fname in EXCLUDED_AVATAR_CLIPS:
            continue
        cand = base / fname
        if cand.is_file() and cand.stat().st_size >= 10_000:
            return cand
    cand = base / f"intro_hook_{cat}_{lang}.mp4"
    if cand.name not in EXCLUDED_AVATAR_CLIPS and cand.is_file() and cand.stat().st_size >= 10_000:
        return cand
    return None


def resolve_cached_cta_outro_clip(
    cta_id: str,
    lang: str,
    *,
    avatars_dir: str | Path | None = None,
) -> Path | None:
    """Resolve the cached lip-synced Muse CTA outro clip matching the selected CTA variant."""
    lang = "es" if lang == "es" else "en"
    cid = (cta_id or "calculator").strip().lower()
    if cid not in CTA_CATALOG:
        cid = "calculator"
    base = Path(avatars_dir) if avatars_dir else AVATARS_DIR
    outro_pool = OUTRO_CLIP_POOL if lang == "es" else OUTRO_CLIP_POOL_EN
    for variant in outro_pool.get(cid, ()):
        fname = variant["file"]
        if fname in EXCLUDED_AVATAR_CLIPS:
            continue
        cand = base / fname
        if cand.is_file() and cand.stat().st_size >= 10_000:
            return cand
    cand = base / f"outro_cta_{cid}_{lang}.mp4"
    if cand.name not in EXCLUDED_AVATAR_CLIPS and cand.is_file() and cand.stat().st_size >= 10_000:
        return cand
    return None


def select_pain_hook(
    lang: str,
    when: dt.datetime | dt.date | None = None,
    *,
    weights: dict[str, float] | None = None,
    slot: str = "",
    rule_id: str | None = None,
    intro_category: str | None = None,
) -> dict[str, str]:
    """Select one compliant intro hook for the given date/lang (coherent with rule_id when provided)."""
    lang = "es" if lang == "es" else "en"
    cat = (intro_category or "").strip().lower()
    if not cat and rule_id and rule_id in RULE_LIBRARY:
        cat = str(RULE_LIBRARY[rule_id].get("intro_category") or "")
    if cat and cat in INTRO_HOOK_LIBRARY:
        spec = INTRO_HOOK_LIBRARY[cat]
        rule_overrides = spec["rule_onscreen_es"] if lang == "es" else spec["rule_onscreen_en"]
        text = (
            rule_overrides.get(rule_id or "")
            or (spec["onscreen_es"] if lang == "es" else spec["onscreen_en"])
        )
        spoken = spec["spoken_es"] if lang == "es" else spec["spoken_en"]
        validate_pain_hook(text, lang)
        check_language_separation(spoken, lang)
        return {
            "id": f"{spec['id']}_{rule_id}" if rule_id else spec["id"],
            "text": text,
            "spoken": spoken,
            "intro_category": cat,
            "intro_clip_name": f"intro_hook_{cat}_{lang}.mp4",
        }

    day = _as_date(when)
    catalog = PAIN_POINT_HOOKS[lang]
    if weights:
        ids = [h["id"] for h in catalog]
        chosen_id = _deterministic_weighted_pick(ids, weights, f"hook|{day.isoformat()}|{lang}|{slot}")
        chosen = next(h for h in catalog if h["id"] == chosen_id)
    else:
        chosen = catalog[day.toordinal() % len(catalog)]
    validate_pain_hook(chosen["text"], lang)
    return dict(chosen)


# ------------------------------------------------------------------ Point 5: Real Proof Asset Resolver
PROOF_IMAGE_EXTS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp"})
PROOF_VIDEO_EXTS: frozenset[str] = frozenset({".mp4", ".mov", ".m4v"})


def resolve_proof_asset(
    explicit_path: str | Path | None = None,
    *,
    proof_dir: str | Path | None = None,
) -> dict[str, Any] | None:
    """Resolve an optional real proof screenshot or video supplied by Andres.

    Never fabricates proof. Returns None if no real asset is provided.
    Only activates when explicit_path (or MERCADO930_PROOF_ASSET env) points to an existing file.
    """
    raw = str(explicit_path or os.environ.get("MERCADO930_PROOF_ASSET") or "").strip()
    if not raw:
        return None
    cand = Path(raw)
    if not cand.is_absolute() and not cand.exists():
        base = Path(proof_dir) if proof_dir else DEFAULT_PROOF_DIR
        alt = base / raw
        if alt.exists():
            cand = alt
    if not cand.exists() or not cand.is_file() or cand.stat().st_size < 1024:
        return None
    ext = cand.suffix.lower()
    if ext in PROOF_IMAGE_EXTS:
        return {"path": cand, "kind": "image"}
    if ext in PROOF_VIDEO_EXTS:
        return {"path": cand, "kind": "video"}
    return None



# ------------------------------------------------------------------ Anti-Repeat Freshness Engine
def load_freshness_history(path: str | Path | None = None) -> list[dict[str, Any]]:
    """Load anti-repeat rotation history from automation/state/conversion_freshness_history.json."""
    target = Path(path) if path else Path(os.environ.get("CONVERSION_FRESHNESS_HISTORY_PATH") or DEFAULT_FRESHNESS_HISTORY_PATH)
    if not target.exists():
        return []
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(raw, dict) and isinstance(raw.get("entries"), list):
        return [e for e in raw["entries"] if isinstance(e, dict)]
    if isinstance(raw, list):
        return [e for e in raw if isinstance(e, dict)]
    return []


def record_freshness_usage(
    entry: dict[str, Any],
    path: str | Path | None = None,
    *,
    max_entries: int = 180,
) -> Path:
    """Append one rendered Short's freshness metadata to the anti-repeat history file."""
    target = Path(path) if path else Path(os.environ.get("CONVERSION_FRESHNESS_HISTORY_PATH") or DEFAULT_FRESHNESS_HISTORY_PATH)
    entries = load_freshness_history(target)
    entries.append(dict(entry))
    if len(entries) > max_entries:
        entries = entries[-max_entries:]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"entries": entries}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def _recent_usage_map(
    history: list[dict[str, Any]],
    field: str,
    lang: str,
    ref_date: dt.date,
    window_days: int,
) -> tuple[set[str], dict[str, int]]:
    """Return (blocked_values_within_window, days_since_last_use_map)."""
    blocked: set[str] = set()
    last_days: dict[str, int] = {}
    for e in history:
        if e.get("lang") and str(e.get("lang")) != lang:
            continue
        val = str(e.get(field) or "").strip()
        if not val:
            continue
        raw_d = str(e.get("date") or "").strip()[:10]
        try:
            ed = dt.date.fromisoformat(raw_d)
        except ValueError:
            continue
        delta = (ref_date - ed).days
        if delta < 0:
            continue
        if val not in last_days or delta < last_days[val]:
            last_days[val] = delta
        if delta <= window_days:
            blocked.add(val)
    return blocked, last_days


def _pick_fresh_candidate(
    candidates: list[Any],
    key_fn,
    blocked: set[str],
    last_days: dict[str, int],
    seed: str,
) -> Any:
    """Deterministically pick from candidates not in blocked; fallback to oldest-used."""
    if not candidates:
        raise ValueError("candidates must be non-empty")
    eligible = [c for c in candidates if key_fn(c) not in blocked]
    if not eligible:
        # Fallback: pick among candidates with largest days-since-use (never used = 9999)
        max_age = max(last_days.get(key_fn(c), 9999) for c in candidates)
        eligible = [c for c in candidates if last_days.get(key_fn(c), 9999) == max_age]
    digest = int(hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8], 16)
    return eligible[digest % len(eligible)]


def select_fresh_intro_variant(
    intro_category: str,
    lang: str,
    when: dt.datetime | dt.date | None = None,
    *,
    history: list[dict[str, Any]] | None = None,
    avatars_dir: str | Path | None = None,
    slot: str = "",
) -> dict[str, Any]:
    """Pick a fresh cached intro clip variant avoiding 7-day clip repeat and consecutive-day blazer repeat."""
    lang = "es" if lang == "es" else "en"
    cat = (intro_category or "confirmation").strip().lower()
    if cat not in INTRO_CLIP_POOL:
        cat = "confirmation"
    day = _as_date(when)
    hist = history if history is not None else []
    base = Path(avatars_dir) if avatars_dir else AVATARS_DIR

    pool_map = INTRO_CLIP_POOL if lang == "es" else INTRO_CLIP_POOL_EN
    pool = list(pool_map.get(cat, ()))
    existing = [
        v for v in pool
        if v["file"] not in EXCLUDED_AVATAR_CLIPS
        and (base / v["file"]).is_file()
        and (base / v["file"]).stat().st_size >= 10_000
    ]
    if not existing:
        spec = INTRO_HOOK_LIBRARY[cat]
        return {
            "file": f"intro_hook_{cat}_{lang}.mp4",
            "path": None,
            "blazer": "blazer_01_charcoal_white",
            "spoken": spec["spoken_es"] if lang == "es" else spec["spoken_en"],
        }

    clip_blocked, clip_days = _recent_usage_map(hist, "intro_clip", lang, day, CLIP_REPEAT_WINDOW_DAYS)
    blazer_blocked, _ = _recent_usage_map(hist, "blazer_id", lang, day, BLAZER_REPEAT_WINDOW_DAYS)

    # Prefer variants fresh on BOTH clip (7d) and blazer (1d)
    both_fresh = [v for v in existing if v["file"] not in clip_blocked and v["blazer"] not in blazer_blocked]
    if both_fresh:
        chosen = _pick_fresh_candidate(both_fresh, lambda v: v["file"], set(), clip_days, f"intro|{day.isoformat()}|{cat}|{slot}")
    else:
        chosen = _pick_fresh_candidate(existing, lambda v: v["file"], clip_blocked, clip_days, f"intro|{day.isoformat()}|{cat}|{slot}")
    return {
        "file": chosen["file"],
        "path": base / chosen["file"],
        "blazer": chosen["blazer"],
        "spoken": chosen["spoken_es"] if lang == "es" else chosen["spoken_en"],
    }


def select_fresh_outro_variant(
    cta_id: str,
    lang: str,
    when: dt.datetime | dt.date | None = None,
    *,
    history: list[dict[str, Any]] | None = None,
    avatars_dir: str | Path | None = None,
    slot: str = "",
) -> dict[str, Any]:
    """Pick a fresh cached CTA outro clip variant avoiding 7-day clip repeat."""
    lang = "es" if lang == "es" else "en"
    cid = (cta_id or "calculator").strip().lower()
    if cid not in OUTRO_CLIP_POOL:
        cid = "calculator"
    day = _as_date(when)
    hist = history if history is not None else []
    base = Path(avatars_dir) if avatars_dir else AVATARS_DIR

    pool_map = OUTRO_CLIP_POOL if lang == "es" else OUTRO_CLIP_POOL_EN
    pool = list(pool_map.get(cid, ()))
    existing = [
        v for v in pool
        if v["file"] not in EXCLUDED_AVATAR_CLIPS
        and (base / v["file"]).is_file()
        and (base / v["file"]).stat().st_size >= 10_000
    ]
    if not existing:
        spec = CTA_CATALOG[cid]
        return {
            "file": f"outro_cta_{cid}_{lang}.mp4",
            "path": None,
            "blazer": "blazer_01_charcoal_white",
            "spoken": spec["spoken_cta_es"] if lang == "es" else spec["spoken_cta_en"],
        }

    clip_blocked, clip_days = _recent_usage_map(hist, "outro_clip", lang, day, CLIP_REPEAT_WINDOW_DAYS)
    chosen = _pick_fresh_candidate(existing, lambda v: v["file"], clip_blocked, clip_days, f"outro|{day.isoformat()}|{cid}|{slot}")
    return {
        "file": chosen["file"],
        "path": base / chosen["file"],
        "blazer": chosen["blazer"],
        "spoken": chosen["spoken_es"] if lang == "es" else chosen["spoken_en"],
    }


def select_fresh_style_preset(
    lang: str,
    when: dt.datetime | dt.date | None = None,
    *,
    history: list[dict[str, Any]] | None = None,
    slot: str = "",
) -> dict[str, Any]:
    """Select an Art Deco overlay style preset avoiding consecutive-day repeats."""
    lang = "es" if lang == "es" else "en"
    day = _as_date(when)
    hist = history if history is not None else []
    blocked, days_map = _recent_usage_map(hist, "style_preset", lang, day, STYLE_REPEAT_WINDOW_DAYS)
    chosen = _pick_fresh_candidate(
        list(OVERLAY_STYLE_PRESETS),
        lambda s: s["id"],
        blocked,
        days_map,
        f"style|{day.isoformat()}|{lang}|{slot}",
    )
    return dict(chosen)


def select_fresh_hook_text(
    intro_category: str,
    rule_id: str,
    lang: str,
    when: dt.datetime | dt.date | None = None,
    *,
    history: list[dict[str, Any]] | None = None,
    slot: str = "",
) -> str:
    """Select a coherent on-screen hook text avoiding repeats within 14 days."""
    lang = "es" if lang == "es" else "en"
    cat = (intro_category or "confirmation").strip().lower()
    if cat not in CATEGORY_HOOK_VARIANTS:
        cat = "confirmation"
    day = _as_date(when)
    hist = history if history is not None else []
    candidates = list(CATEGORY_HOOK_VARIANTS[cat][lang])
    # Put rule-specific primary hook first if not already in candidates
    spec = INTRO_HOOK_LIBRARY[cat]
    rule_ovr = (spec["rule_onscreen_es"] if lang == "es" else spec["rule_onscreen_en"]).get(rule_id)
    if rule_ovr and rule_ovr not in candidates:
        candidates.insert(0, rule_ovr)
    blocked, days_map = _recent_usage_map(hist, "hook_text", lang, day, HOOK_REPEAT_WINDOW_DAYS)
    chosen = _pick_fresh_candidate(
        candidates,
        lambda t: t,
        blocked,
        days_map,
        f"hook_text|{day.isoformat()}|{cat}|{rule_id}|{slot}",
    )
    validate_pain_hook(chosen, lang)
    return chosen


def _clip_full_transcript_for_semantics(zuri_clip: dict[str, Any] | None) -> str:
    """Return the richest transcript text for the rendered clip window (faster-whisper words first)."""
    if not zuri_clip:
        return ""
    parts: list[str] = []
    if zuri_clip.get("spoken_words"):
        parts.append(" ".join(str(w.get("word") or "").strip() for w in zuri_clip["spoken_words"] if str(w.get("word") or "").strip()))
    if str(zuri_clip.get("transcript") or "").strip():
        parts.append(str(zuri_clip["transcript"]).strip())
    for key in ("cues_en", "cues_es"):
        entries = _cue_entries(zuri_clip, key)
        if entries:
            parts.append(" ".join(entries))
    return " ".join(p for p in parts if p).strip()


def evaluate_intro_promise(promise: dict[str, Any], transcript_text: str) -> dict[str, Any]:
    """Deterministically evaluate whether a clip transcript supports an intro clip's spoken promise."""
    text = str(transcript_text or "").replace("’", "'")
    forbidden_hits: list[str] = []
    for pat in (promise.get("forbidden_patterns") or ()):
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            forbidden_hits.append(m.group(0).strip().lower())
    if forbidden_hits:
        return {
            "supported": False,
            "score": 0,
            "matched_evidence": [],
            "missing_groups": len(promise.get("required_groups") or ()),
            "forbidden_hits": forbidden_hits,
        }

    req_groups = tuple(promise.get("required_groups") or ())
    matched_req: list[str] = []
    missing = 0
    for pat in req_groups:
        found = [m.group(0).strip().lower() for m in re.finditer(pat, text, re.IGNORECASE)]
        if found:
            for tok in found:
                if tok not in matched_req:
                    matched_req.append(tok)
        else:
            missing += 1

    if missing > 0:
        return {
            "supported": False,
            "score": 0,
            "matched_evidence": matched_req,
            "missing_groups": missing,
            "forbidden_hits": [],
        }

    matched_bonus: list[str] = []
    for pat in (promise.get("bonus_patterns") or ()):
        for m in re.finditer(pat, text, re.IGNORECASE):
            tok = m.group(0).strip().lower()
            if tok not in matched_bonus:
                matched_bonus.append(tok)

    evidence: list[str] = []
    for tok in matched_req + matched_bonus:
        if tok not in evidence:
            evidence.append(tok)

    score = len(matched_req) * 3 + len(matched_bonus) * 2
    return {
        "supported": True,
        "score": score,
        "matched_evidence": evidence[:12],
        "missing_groups": 0,
        "forbidden_hits": [],
    }


def select_semantically_matched_intro(
    zuri_clip: dict[str, Any] | None,
    lang: str,
    when: dt.datetime | dt.date | None = None,
    *,
    history: list[dict[str, Any]] | None = None,
    avatars_dir: str | Path | None = None,
    slot: str = "",
    preferred_category: str | None = None,
) -> dict[str, Any]:
    """Select the intro clip whose spoken promise is best supported by the clip window's transcript.

    Respects anti-repeat cooldowns among supported candidates.
    Never falls back to a mismatched intro: raises IntroSemanticMismatchError when transcript
    text exists and no intro promise is supported.
    """
    lang = "es" if lang == "es" else "en"
    day = _as_date(when)
    hist = history if history is not None else []
    base = Path(avatars_dir) if avatars_dir else AVATARS_DIR
    transcript_text = _clip_full_transcript_for_semantics(zuri_clip)

    if not transcript_text:
        # Synthetic/empty clip with no transcript at all (legacy unit tests passing None/{})
        fallback_cat = (preferred_category or "discipline").strip().lower()
        v = select_fresh_intro_variant(fallback_cat, lang, when, history=hist, avatars_dir=base, slot=slot)
        v["category"] = fallback_cat
        v["semantic_score"] = 0
        v["matched_evidence"] = []
        v["promise_id"] = "no_transcript"
        return v

    candidates: list[dict[str, Any]] = []
    if lang == "es":
        for cat, variants in INTRO_CLIP_POOL.items():
            for v in variants:
                if v["file"] in EXCLUDED_AVATAR_CLIPS:
                    continue
                p = base / v["file"]
                if not (p.is_file() and p.stat().st_size >= 10_000):
                    continue
                ev = evaluate_intro_promise(v.get("promise") or {}, transcript_text)
                if ev["supported"]:
                    candidates.append({
                        "file": v["file"],
                        "path": p,
                        "blazer": v["blazer"],
                        "spoken": v["spoken_es"],
                        "category": cat,
                        "semantic_score": ev["score"],
                        "matched_evidence": ev["matched_evidence"],
                        "promise_id": str((v.get("promise") or {}).get("id") or cat),
                    })
    else:
        for cat, variants in INTRO_CLIP_POOL_EN.items():
            for v in variants:
                if v["file"] in EXCLUDED_AVATAR_CLIPS:
                    continue
                p = base / v["file"]
                if not (p.is_file() and p.stat().st_size >= 10_000):
                    continue
                ev = evaluate_intro_promise(v.get("promise") or {}, transcript_text)
                if ev["supported"]:
                    candidates.append({
                        "file": v["file"],
                        "path": p,
                        "blazer": v["blazer"],
                        "spoken": v["spoken_en"],
                        "category": cat,
                        "semantic_score": ev["score"],
                        "matched_evidence": ev["matched_evidence"],
                        "promise_id": str((v.get("promise") or {}).get("id") or cat),
                    })
        if not candidates:
            for cat, spec in INTRO_HOOK_LIBRARY.items():
                promise = INTRO_CATEGORY_PROMISES.get(cat) or {}
                ev = evaluate_intro_promise(promise, transcript_text)
                if ev["supported"]:
                    cand_file = f"intro_hook_{cat}_en.mp4"
                    p = base / cand_file
                    candidates.append({
                        "file": cand_file,
                        "path": p if (p.is_file() and p.stat().st_size >= 10_000) else None,
                        "blazer": "blazer_02_navy_black_knit",
                        "spoken": spec["spoken_en"],
                        "category": cat,
                        "semantic_score": ev["score"],
                        "matched_evidence": ev["matched_evidence"],
                        "promise_id": str(promise.get("id") or cat),
                    })

    if not candidates:
        raise IntroSemanticMismatchError(
            f"No cached {lang} intro clip promise is supported by the clip transcript"
        )

    clip_blocked, clip_days = _recent_usage_map(hist, "intro_clip", lang, day, CLIP_REPEAT_WINDOW_DAYS)
    blazer_blocked, _ = _recent_usage_map(hist, "blazer_id", lang, day, BLAZER_REPEAT_WINDOW_DAYS)

    both_fresh = [c for c in candidates if c["file"] not in clip_blocked and c["blazer"] not in blazer_blocked]
    clip_fresh = [c for c in candidates if c["file"] not in clip_blocked]
    tier = both_fresh or clip_fresh or candidates

    max_score = max(c["semantic_score"] for c in tier)
    top_scored = [c for c in tier if c["semantic_score"] == max_score]
    if len(top_scored) > 1 and preferred_category:
        pref = [c for c in top_scored if c["category"] == preferred_category]
        if pref:
            top_scored = pref

    chosen = _pick_fresh_candidate(
        top_scored,
        lambda c: c["file"],
        set() if (both_fresh or clip_fresh) else clip_blocked,
        clip_days,
        f"sem_intro|{day.isoformat()}|{lang}|{slot}",
    )
    return dict(chosen)


def derive_live_context_tag(zuri_clip: dict[str, Any] | None, lang: str) -> dict[str, str]:
    """Derive an accurate on-screen live context tag from what Coach Zuri is actually doing in the clip."""
    lang = "es" if lang == "es" else "en"
    text = _clip_full_transcript_for_semantics(zuri_clip).replace("’", "'")
    wait_cues = re.findall(
        r"\b(?:waiting\s+for\s+the\s+timer|wait\s+for\s+(?:this|it)(?:\s+thing)?\s+to\s+paint|"
        r"possible\s+(?:sell|buy)|watch\s+for\s+the\s+pullback|two\s+minutes\s+until|"
        r"esperando\s+el\s+temporizador|posible\s+(?:venta|compra)|atentos\s+al\s+retroceso)\b",
        text,
        re.IGNORECASE,
    )
    if wait_cues:
        tag = (
            "EN VIVO: ESPERANDO CONFIRMACIÓN · TODAVÍA NO ENTRA"
            if lang == "es"
            else "LIVE: WAITING FOR CONFIRMATION · NO ENTRY YET"
        )
        state = "waiting_confirmation"
    elif re.search(r"\b(?:pair\w*|emparej\w*|another\s+index|otro\s+[íi]ndice)\b", text, re.IGNORECASE):
        tag = (
            "EN VIVO: COMPARANDO ÍNDICES ANTES DE ENTRAR"
            if lang == "es"
            else "LIVE: COMPARING INDICES BEFORE ENTRY"
        )
        state = "comparing_indices"
    elif re.search(r"\b(?:barrier\w*|barrera\w*|wallet|billetera)\b", text, re.IGNORECASE):
        tag = (
            "EN VIVO: PROTEGIENDO GANANCIAS EN BARRERA"
            if lang == "es"
            else "LIVE: PROTECTING PROFITS AT BARRIER"
        )
        state = "barrier_protection"
    elif re.search(r"\b(?:stay\s+on\s+demo|stop\s+risking\s+it\s+all|survival\s+of\s+your\s+account|supervivencia)\b", text, re.IGNORECASE):
        tag = (
            "EN VIVO: GESTIÓN Y SUPERVIVENCIA DE CUENTA"
            if lang == "es"
            else "LIVE: ACCOUNT SURVIVAL & RISK CONTROL"
        )
        state = "account_survival"
    else:
        tag = (
            "EN VIVO: ANÁLISIS EN TIEMPO REAL"
            if lang == "es"
            else "LIVE: REAL-TIME CHART ANALYSIS"
        )
        state = "live_analysis"

    check_language_separation(tag, lang)
    return {"state": state, "tag": tag}


def build_conversion_package(
    *,
    lang: str,
    zuri_clip: dict[str, Any] | None,
    when: dt.datetime | dt.date | None = None,
    slot: str = "",
    weights_path: str | Path | None = None,
    freshness_history_path: str | Path | None = None,
    avatars_dir: str | Path | None = None,
    cta_override: str | None = None,
    proof_asset: str | Path | None = None,
) -> dict[str, Any]:
    """Assemble the complete deterministic 7-point conversion + anti-repeat freshness package for one Short."""
    lang = "es" if lang == "es" else "en"
    weights = load_conversion_weights(weights_path)
    history = load_freshness_history(freshness_history_path)
    lesson = extract_clip_lesson(zuri_clip, lang)
    series = select_series_for_date(lang, when, weights=weights.get("series"), slot=slot)
    cta = select_cta_for_date(lang, when, weights=weights.get("ctas"), override=cta_override)
    if lang == "en":
        available = available_en_cta_ids(avatars_dir=avatars_dir)
        if cta["id"] not in available:
            cta = select_cta_for_date("en", when, weights=weights.get("ctas"), override=available[0])
    intro_variant = select_semantically_matched_intro(
        zuri_clip, lang, when, history=history, avatars_dir=avatars_dir, slot=slot,
        preferred_category=lesson["intro_category"],
    )
    lesson = dict(lesson)
    lesson["intro_category"] = str(intro_variant.get("category") or lesson["intro_category"])
    context_info = derive_live_context_tag(zuri_clip, lang)
    outro_variant = select_fresh_outro_variant(
        cta["id"], lang, when, history=history, avatars_dir=avatars_dir, slot=slot
    )
    style_preset = select_fresh_style_preset(lang, when, history=history, slot=slot)
    # Bind on-screen intro hook text strictly to the spoken intro audio (zero mismatch)
    spoken_intro = str(intro_variant["spoken"]).strip()
    hook_text = spoken_intro.upper()
    validate_pain_hook(hook_text, lang)
    pain_hook = {
        "id": f"intro_{lesson['intro_category']}_{lesson['rule_id']}",
        "text": hook_text,
        "spoken": spoken_intro,
        "intro_category": lesson["intro_category"],
        "intro_clip_name": intro_variant["file"],
    }
    cta["spoken_cta"] = outro_variant["spoken"]
    cta["outro_clip_name"] = outro_variant["file"]
    assert_cta_matches(cta, cta["spoken_cta"], lang)
    proof = resolve_proof_asset(proof_asset)
    return {
        "lang": lang,
        "lesson": lesson,
        "series": series,
        "cta": cta,
        "pain_hook": pain_hook,
        "context_tag": context_info["tag"],
        "context_state": context_info["state"],
        "intro_variant": intro_variant,
        "outro_variant": outro_variant,
        "style_preset": style_preset,
        "blazer_id": intro_variant["blazer"],
        "proof": proof,
        "weights_loaded": bool(weights),
    }
