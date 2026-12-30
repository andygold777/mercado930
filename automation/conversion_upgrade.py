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

# Canonical affiliate & funnel links
LINKS: dict[str, str] = {
    "calculator_es": "https://andygold777.github.io/mercado930/es/calculadora/",
    "calculator_en": "https://andygold777.github.io/mercado930/calculator/",
    "telegram_channel": "https://t.me/mercado930",
    "telegram_bot": "https://t.me/mercado930_bot",
    "vg": "https://whop.com/vglive/?a=andreshiguera",
    "crucial": "https://dashboard.crucialmarkets.com/r/401491",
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
        "keywords": ("spx", "nas100", "us30", "pair", "par", "índices", "indices", "alinea", "confirma", "confirm"),
        "rule_es": "REGLA: Si SPX rompe y NAS100 no confirma, no entro.",
        "rule_en": "RULE: If SPX breaks and NAS100 doesn't confirm, I don't enter.",
        "apply_tomorrow_es": "Cómo aplicarlo mañana: revisa SPX junto a NAS100 y US30 antes del clic.",
        "apply_tomorrow_en": "How to apply it tomorrow: check SPX beside NAS100 and US30 before clicking.",
    },
    "atm_pullback": {
        "keywords": ("atm", "retroceso", "pullback", "primera vela", "chase", "perseguir", "zona"),
        "rule_es": "REGLA: Nunca persigas el impulso; espera el retroceso a zona ATM.",
        "rule_en": "RULE: Never chase the spike; wait for the pullback into ATM.",
        "apply_tomorrow_es": "Cómo aplicarlo mañana: deja pasar la primera vela y espera retorno con cierre.",
        "apply_tomorrow_en": "How to apply it tomorrow: let the first candle go and wait for a closing pullback.",
    },
    "risk_1pct": {
        "keywords": ("1%", "uno por ciento", "riesgo", "risk", "lote", "lot", "tamaño", "size", "cuenta", "account", "protege"),
        "rule_es": "REGLA: Máximo 1% de riesgo por operación, calculado antes de entrar.",
        "rule_en": "RULE: Cap every trade at 1% risk, sized before you click.",
        "apply_tomorrow_es": "Cómo aplicarlo mañana: calcula tu lotaje al 1% antes de las 9:30 NY.",
        "apply_tomorrow_en": "How to apply it tomorrow: size your lot at 1% before 9:30 NY.",
    },
    "liquidity_trap": {
        "keywords": ("barrido", "sweep", "liquidez", "liquidity", "mecha", "wick", "trampa", "trap", "stop"),
        "rule_es": "REGLA: Sin cierre de vela tras el barrido de liquidez, no hay entrada.",
        "rule_en": "RULE: No candle close after the liquidity sweep means no entry.",
        "apply_tomorrow_es": "Cómo aplicarlo mañana: espera el cierre completo tras la mecha de apertura.",
        "apply_tomorrow_en": "How to apply it tomorrow: wait for the full candle close after the opening wick.",
    },
    "candle_confirmation": {
        "keywords": ("cierre", "close", "vela", "candle", "señal", "signal", "reloj", "clock", "timer"),
        "rule_es": "REGLA: La señal solo cuenta cuando cierra la vela, nunca a mitad.",
        "rule_en": "RULE: The signal only counts on the candle close, never mid-bar.",
        "apply_tomorrow_es": "Cómo aplicarlo mañana: manos quietas hasta que el reloj cierre la vela.",
        "apply_tomorrow_en": "How to apply it tomorrow: hands off until the candle clock finishes.",
    },
    "ruthless_market": {
        "keywords": ("ruthless", "perdona", "fund", "fondear", "backup", "respaldo", "disciplina", "discipline"),
        "rule_es": "REGLA: Si no cortas la pérdida pequeña, el mercado te vacía la cuenta.",
        "rule_en": "RULE: If you don't cut small losses, the market drains your account.",
        "apply_tomorrow_es": "Cómo aplicarlo mañana: define tu límite diario antes de abrir el gráfico.",
        "apply_tomorrow_en": "How to apply it tomorrow: set your daily loss cap before opening the chart.",
    },
    "patience_wait": {
        "keywords": ("paciencia", "patience", "espera", "wait", "manos quietas", "demo", "pequeño", "small"),
        "rule_es": "REGLA: No operar un mal escenario también protege tu capital.",
        "rule_en": "RULE: Skipping a messy setup protects your capital too.",
        "apply_tomorrow_es": "Cómo aplicarlo mañana: si no ves confirmación limpia, cierra la plataforma.",
        "apply_tomorrow_en": "How to apply it tomorrow: if confirmation isn't clean, close the chart.",
    },
}


def extract_clip_lesson(zuri_clip: dict[str, Any] | None, lang: str) -> dict[str, str]:
    """Derive one concrete rule + 'how to apply it tomorrow' from the chosen Coach Zuri clip.

    Strictly grounded in the clip's topic, headline, and transcript cues. Never invents facts.
    """
    lang = "es" if lang == "es" else "en"
    clip = zuri_clip or {}
    topic = str(clip.get("topic") or "").strip().lower()
    headline = str(clip.get(f"headline_{lang}") or clip.get("headline_en") or "")
    cues = clip.get(f"cues_{lang}") or clip.get("cues_en") or []
    transcript_parts: list[str] = [topic, headline]
    for cue in cues:
        if isinstance(cue, (list, tuple)) and len(cue) >= 3:
            transcript_parts.append(str(cue[2]))
        elif isinstance(cue, dict) and cue.get("text"):
            transcript_parts.append(str(cue["text"]))
    blob = " ".join(transcript_parts).lower()

    best_key = ""
    best_score = -1
    for key, spec in RULE_LIBRARY.items():
        score = 0
        if topic == key:
            score += 6
        elif key in topic or (topic and topic in key):
            score += 3
        for kw in spec["keywords"]:
            if kw in blob:
                score += 2
        if score > best_score:
            best_score = score
            best_key = key

    if not best_key or best_score <= 0:
        best_key = "risk_1pct"

    spec = RULE_LIBRARY[best_key]
    rule_text = spec["rule_es"] if lang == "es" else spec["rule_en"]
    apply_text = spec["apply_tomorrow_es"] if lang == "es" else spec["apply_tomorrow_en"]
    check_language_separation(rule_text, lang)
    check_language_separation(apply_text, lang)
    return {
        "rule_id": best_key,
        "rule_card": rule_text,
        "apply_tomorrow": apply_text,
    }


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
        "deeplink_en": "https://t.me/mercado930_bot?start=risk",
        "url_es": LINKS["calculator_es"],
        "url_en": LINKS["calculator_en"],
        "headline_es": "CALCULADORA 1% GRATIS",
        "headline_en": "FREE 1% RISK CALCULATOR",
        "pill_es": "ESCRIBE RIESGO A @mercado930_bot · EN EL PERFIL",
        "pill_en": "MESSAGE RISK TO @mercado930_bot · IN PROFILE",
        "caption_cta_es": (
            "Escribe RIESGO a @mercado930_bot en Telegram para recibir la calculadora del 1% gratis: "
            "https://t.me/mercado930_bot?start=riesgo (también en el perfil)."
        ),
        "caption_cta_en": (
            "Message RISK to @mercado930_bot on Telegram for the free 1% calculator: "
            "https://t.me/mercado930_bot?start=risk (also in profile)."
        ),
    },
    "telegram": {
        "id": "telegram",
        "keyword_es": "CALCULADORA",
        "keyword_en": "CALC",
        "deeplink_es": "https://t.me/mercado930_bot?start=calculadora",
        "deeplink_en": "https://t.me/mercado930_bot?start=calc",
        "url_es": LINKS["telegram_channel"],
        "url_en": LINKS["telegram_channel"],
        "headline_es": "ÚNETE AL TELEGRAM DE MERCADO 930",
        "headline_en": "JOIN THE MERCADO 930 TELEGRAM",
        "pill_es": "ESCRIBE CALCULADORA A @mercado930_bot · EN EL PERFIL",
        "pill_en": "MESSAGE CALC TO @mercado930_bot · IN PROFILE",
        "caption_cta_es": (
            "Únete al Telegram diario (https://t.me/mercado930) o escribe CALCULADORA a @mercado930_bot: "
            "https://t.me/mercado930_bot?start=calculadora (enlace en el perfil)."
        ),
        "caption_cta_en": (
            "Join the daily Telegram (https://t.me/mercado930) or message CALC to @mercado930_bot: "
            "https://t.me/mercado930_bot?start=calc (link in profile)."
        ),
    },
    "vg_crucial": {
        "id": "vg_crucial",
        "keyword_es": "VG",
        "keyword_en": "VG",
        "deeplink_es": "https://t.me/mercado930_bot?start=vg",
        "deeplink_en": "https://t.me/mercado930_bot?start=vg",
        "url_es": LINKS["vg"],
        "url_en": LINKS["vg"],
        "crucial_url": LINKS["crucial"],
        "headline_es": "VECTOR GAMES + CRUCIAL MARKETS",
        "headline_en": "VECTOR GAMES + CRUCIAL MARKETS",
        "pill_es": "ESCRIBE VG O CRUCIAL A @mercado930_bot · EN EL PERFIL",
        "pill_en": "MESSAGE VG OR CRUCIAL TO @mercado930_bot · IN PROFILE",
        "reason_es": "Esto lo analicé en la sesión en vivo de VG · Así abres cuenta en Crucial con riesgo controlado.",
        "reason_en": "I broke this down in the VG live session · Open a Crucial account with strict risk control.",
        "caption_cta_es": (
            "Esto lo analicé en la sesión en vivo de VG y así abres cuenta en Crucial con riesgo controlado. "
            "Escribe VG o CRUCIAL a @mercado930_bot en Telegram: https://t.me/mercado930_bot?start=vg "
            "(enlaces en el perfil: VG https://whop.com/vglive/?a=andreshiguera · "
            "Crucial https://dashboard.crucialmarkets.com/r/401491)."
        ),
        "caption_cta_en": (
            "I broke this down in the VG live session and how to open a Crucial account with controlled risk. "
            "Message VG or CRUCIAL to @mercado930_bot on Telegram: https://t.me/mercado930_bot?start=vg "
            "(links in profile: VG https://whop.com/vglive/?a=andreshiguera · "
            "Crucial https://dashboard.crucialmarkets.com/r/401491)."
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
    if override and override in CTA_CATALOG:
        cta_key = override
    elif wd in (0, 1, 2, 3, 4):
        cta_key = WEEKDAY_CTA_SCHEDULE[wd]
    elif weights:
        cta_key = _deterministic_weighted_pick(
            list(CTA_CATALOG.keys()),
            weights,
            f"cta|{day.isoformat()}|{lang}",
        )
    else:
        cta_key = WEEKDAY_CTA_SCHEDULE[wd]

    spec = CTA_CATALOG[cta_key]
    headline = spec["headline_es"] if lang == "es" else spec["headline_en"]
    pill = spec["pill_es"] if lang == "es" else spec["pill_en"]
    caption_cta = spec["caption_cta_es"] if lang == "es" else spec["caption_cta_en"]
    reason = (spec.get("reason_es") if lang == "es" else spec.get("reason_en")) or ""
    url = spec["url_es"] if lang == "es" else spec["url_en"]
    disclosure = AFFILIATE_DISCLOSURE[lang]
    disclaimer = EDUCATIONAL_DISCLAIMER[lang]

    for piece in (headline, pill, caption_cta, reason, disclosure, disclaimer):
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
        "affiliate_disclosure": disclosure,
        "disclaimer": disclaimer,
    }


def select_pain_hook(
    lang: str,
    when: dt.datetime | dt.date | None = None,
    *,
    weights: dict[str, float] | None = None,
    slot: str = "",
) -> dict[str, str]:
    """Select one compliant pain-point hook for the given date/lang."""
    lang = "es" if lang == "es" else "en"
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


def build_conversion_package(
    *,
    lang: str,
    zuri_clip: dict[str, Any] | None,
    when: dt.datetime | dt.date | None = None,
    slot: str = "",
    weights_path: str | Path | None = None,
    cta_override: str | None = None,
    proof_asset: str | Path | None = None,
) -> dict[str, Any]:
    """Assemble the complete deterministic 7-point conversion package for one Short."""
    lang = "es" if lang == "es" else "en"
    weights = load_conversion_weights(weights_path)
    lesson = extract_clip_lesson(zuri_clip, lang)
    series = select_series_for_date(lang, when, weights=weights.get("series"), slot=slot)
    cta = select_cta_for_date(lang, when, weights=weights.get("ctas"), override=cta_override)
    pain_hook = select_pain_hook(lang, when, weights=weights.get("hooks"), slot=slot)
    proof = resolve_proof_asset(proof_asset)
    return {
        "lang": lang,
        "lesson": lesson,
        "series": series,
        "cta": cta,
        "pain_hook": pain_hook,
        "proof": proof,
        "weights_loaded": bool(weights),
    }
