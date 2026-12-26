#!/usr/bin/env python3
"""First-person storytelling angles, 3-question pre-publish gate, and YouTube outlier feedback loop.

Stdlib-only module used by shorts_engine.py, viral_clipping.py, thumbnail_composer.py,
and bot/weekly_digest.py.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import statistics
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Iterable, Sequence

HERE = Path(__file__).resolve().parent
DEFAULT_HISTORY_PATH = HERE / "state" / "performance_history.json"
YT_VIDEOS_API_URL = "https://www.googleapis.com/youtube/v3/videos"
MAX_HISTORY_ENTRIES = 200
YT_BATCH_SIZE = 50
MIN_BRIEF_FIELD_LEN = 8

STORY_ANGLES: tuple[str, ...] = (
    "first_person_trap",
    "what_if_1pct",
    "ny_open_countdown",
    "spx_vs_nas_clash",
)

# Compliance guardrails shared across story titles, hooks, headlines, and briefs.
_BANNED_COPY_RE = re.compile(
    r"(\bgremio\b|\bguild(?:\s*hall)?\b|\bquest(?:\s*log)?\b|\braid\b|"
    r"\$100\s*bot|bot\s*de\s*\$100|guaranteed?\s+profit|garantizad[oa]s?\s+ganancias?|"
    r"ganancias?\s+garantizad[oa]s?|100\s*%\s*(?:win|wins|efectiv[oa]|segur[oa])|"
    r"double\s+your\s+account|duplica\s+tu\s+cuenta|get\s+rich|hazte\s+rico|"
    r"risk[-\s]?free|sin\s+riesgo)",
    re.IGNORECASE,
)
_ES_FORBIDDEN_RE = re.compile(
    r"(\ben\s+bio\b|\blink\s+in\s+bio\b|\bnot\s+financial\s+advice\b|"
    r"\bwhy\s+you\b|\byour\s+account\b|\bget\s+wicked\b)",
    re.IGNORECASE,
)
_EN_FORBIDDEN_RE = re.compile(
    r"(\ben\s+el\s+perfil\b|\bsolo\s+educativo\b|\bapertura\s+de\s+nueva\s+york\b|"
    r"\barriesgas\b|\btrampa\s+de\s+las\b)",
    re.IGNORECASE,
)

STORY_ANGLE_SPECS: dict[str, dict[str, dict[str, Any]]] = {
    "first_person_trap": {
        "es": {
            "title_templates": (
                "Entras en {asset} a las 9:30… y caes en esta trampa",
                "Son las 9:30 AM y tu stop en {asset} dura 12 segundos…",
            ),
            "opening_hook": (
                "Son las 9:30 AM, entras en {asset} sin esperar el cierre y en 12 segundos te barren el stop… "
                "¿qué hiciste mal?"
            ),
            "thumbnail_headline": "ESPERA EL CIERRE",
            "continuation_headlines": (
                "ESPERA EL CIERRE",
                "VE LA MECHA",
                "PAUSA ANTES",
            ),
            "preferred_scene": "caught_trap",
            "audience": "Operadores de la apertura 9:30 NY que entran en la primera vela sin esperar cierre",
            "click_reason": "Tensión en primera persona: el título abre el barrido de 12 segundos y la miniatura remata con esperar el cierre",
            "retention_hook": "Bucle abierto: qué disparó el barrido y el filtro de cierre para evitarlo",
        },
        "en": {
            "title_templates": (
                "You Enter {asset} at 9:30 AM… and Get Wicked Out in 12 Seconds",
                "It's 9:30 AM and Your {asset} Stop Lasts 12 Seconds…",
            ),
            "opening_hook": (
                "It's 9:30 AM, you enter {asset} before the candle closes and get wicked out in 12 seconds… "
                "what went wrong?"
            ),
            "thumbnail_headline": "WAIT FOR CLOSE",
            "continuation_headlines": (
                "WAIT FOR CLOSE",
                "SPOT THE SWEEP",
                "HOLD YOUR CLICK",
            ),
            "preferred_scene": "caught_trap",
            "audience": "9:30 AM NY Open traders jumping into the first candle before confirmation",
            "click_reason": "First-person continuation: title triggers the 12-second sweep and thumbnail completes it with WAIT FOR CLOSE",
            "retention_hook": "Open loop: what triggered the sweep and the close-confirmation filter to avoid it",
        },
    },
    "what_if_1pct": {
        "es": {
            "title_templates": (
                "¿Y si hoy arriesgas solo el 1% en {asset} a las 9:30?",
                "Tu cuenta en {asset} a las 9:30: la decisión del 1%",
            ),
            "opening_hook": (
                "Imagina que son las 9:30 AM y una mala entrada en {asset} decide tu semana… "
                "salvo si calculas lotaje al 1%."
            ),
            "thumbnail_headline": "CALCULA LOTAJE",
            "continuation_headlines": (
                "CALCULA LOTAJE",
                "CUIDA TU SEMANA",
                "MIDE ANTES",
            ),
            "preferred_scene": "split_1pct",
            "audience": "Operadores de apertura NY que sobre-apalancan la primera jugada y buscan control de riesgo",
            "click_reason": "Curiosidad complementaria: el título plantea el 1% y la miniatura continúa con calcular lotaje",
            "retention_hook": "Contraste concreto entre sobrelotear en apertura y calcular tu lotaje antes de entrar",
        },
        "en": {
            "title_templates": (
                "What If You Only Risk 1% on {asset} at 9:30 AM?",
                "Your {asset} Account at 9:30 AM: The 1% Decision",
            ),
            "opening_hook": (
                "Picture it: 9:30 AM hits and one oversized {asset} entry decides your week… "
                "unless you size it first at 1%."
            ),
            "thumbnail_headline": "SIZE IT FIRST",
            "continuation_headlines": (
                "SIZE IT FIRST",
                "SAVE YOUR WEEK",
                "CHECK LOT SIZE",
            ),
            "preferred_scene": "split_1pct",
            "audience": "NY Open traders struggling with over-leveraging and inconsistent lot sizing",
            "click_reason": "Curiosity gap pair: title asks what if you cap risk at 1% and thumbnail pushes SIZE IT FIRST",
            "retention_hook": "Payoff: how sizing before the bell keeps one bad open from wrecking the week",
        },
    },
    "ny_open_countdown": {
        "es": {
            "title_templates": (
                "Faltan 3 minutos para las 9:30 en {asset}: ¿qué haces primero?",
                "Son las 9:27 AM frente a {asset}… y cometes este error",
            ),
            "opening_hook": (
                "Son las 9:27 AM, el reloj corre hacia la apertura de Nueva York: manos quietas antes de "
                "apretar el gatillo en {asset}…"
            ),
            "thumbnail_headline": "MANOS QUIETAS",
            "continuation_headlines": (
                "MANOS QUIETAS",
                "FILTRO PREVIO",
                "PAUSA Y CONFIRMA",
            ),
            "preferred_scene": "nyse_930",
            "audience": "Operadores de la apertura 9:30 NY que dudan en los últimos 3 minutos antes de la campana",
            "click_reason": "Cuenta regresiva a las 9:27 AM continuada por la miniatura MANOS QUIETAS",
            "retention_hook": "Tensión de reloj: el paso exacto que separa una entrada impulsiva de esperar el retroceso",
        },
        "en": {
            "title_templates": (
                "3 Minutes Before the 9:30 {asset} Bell: What Do You Do First?",
                "It's 9:27 AM on {asset}… and You Make This Mistake",
            ),
            "opening_hook": (
                "It's 9:27 AM, the clock is ticking to the NY bell — pause and confirm before you pull "
                "the trigger on {asset}…"
            ),
            "thumbnail_headline": "PAUSE & CONFIRM",
            "continuation_headlines": (
                "PAUSE & CONFIRM",
                "HANDS OFF FIRST",
                "PRE-OPEN CHECK",
            ),
            "preferred_scene": "nyse_930",
            "audience": "Active NY Open traders making split-second decisions right before the 9:30 AM bell",
            "click_reason": "Live 9:27 AM countdown tension continued by PAUSE & CONFIRM on the thumbnail",
            "retention_hook": "Payoff: the pre-open routine that stops impulsive clicks on the opening spike",
        },
    },
    "spx_vs_nas_clash": {
        "es": {
            "title_templates": (
                "Entras en SPX solo… pero NAS100 te avisó antes",
                "SPX dice compra, NAS100 dice no: ¿a cuál le haces caso?",
            ),
            "opening_hook": (
                "Ves la vela verde en SPX a las 9:30 y entras solo… uno miente, y NAS100 te estaba "
                "avisando que esperaras."
            ),
            "thumbnail_headline": "UNO MIENTE",
            "continuation_headlines": (
                "UNO MIENTE",
                "MIRA EL PAR",
                "DIVERGENCIA REAL",
            ),
            "preferred_scene": "two_charts",
            "audience": "Operadores de índices que miran solo SPX sin confirmar divergencia con NAS100 o US30",
            "click_reason": "Conflicto SPX contra NAS100 continuado por UNO MIENTE en la miniatura",
            "retention_hook": "Resolución de divergencia: cómo confirmar con el par antes de arriesgar tu entrada",
        },
        "en": {
            "title_templates": (
                "You Enter SPX Alone… While NAS100 Warned You First",
                "SPX Says Buy, NAS100 Says No: Which One Do You Trust?",
            ),
            "opening_hook": (
                "You see the green candle on SPX at 9:30 and jump in alone… one is lying, and NAS100 was "
                "warning you to wait."
            ),
            "thumbnail_headline": "ONE IS LYING",
            "continuation_headlines": (
                "ONE IS LYING",
                "CHECK THE PAIR",
                "REAL DIVERGENCE",
            ),
            "preferred_scene": "two_charts",
            "audience": "US index traders watching SPX in isolation without NAS100 or US30 confirmation",
            "click_reason": "Two-chart SPX vs NAS100 clash continued by ONE IS LYING on the thumbnail",
            "retention_hook": "Payoff: why waiting for pair alignment filters out single-index fakeouts",
        },
    },
}

def _norm_lang(lang: str | None) -> str:
    return "en" if str(lang or "es").strip().lower().startswith("en") else "es"


def _stable_hash_int(text: str) -> int:
    digest = hashlib.sha256(str(text).encode("utf-8", errors="ignore")).hexdigest()
    return int(digest[:12], 16)


def _assert_compliant_copy(text: str, lang: str) -> None:
    blob = str(text or "")
    m = _BANNED_COPY_RE.search(blob)
    if m:
        raise ValueError(f"Non-compliant copy detected: {m.group(0)!r}")
    lang_key = _norm_lang(lang)
    if lang_key == "es":
        m_es = _ES_FORBIDDEN_RE.search(blob)
        if m_es:
            raise ValueError(f"English/disallowed leak in ES copy: {m_es.group(0)!r}")
    else:
        m_en = _EN_FORBIDDEN_RE.search(blob)
        if m_en:
            raise ValueError(f"Spanish leak in EN copy: {m_en.group(0)!r}")


def get_story_angle_spec(story_angle: str, lang: str = "es") -> dict[str, Any]:
    angle = str(story_angle or "").strip()
    if angle not in STORY_ANGLE_SPECS:
        raise ValueError(f"Unknown story_angle {story_angle!r}; expected one of {STORY_ANGLES}")
    return dict(STORY_ANGLE_SPECS[angle][_norm_lang(lang)])


def render_story_title(
    story_angle: str,
    lang: str = "es",
    *,
    asset: str = "SPX",
    seed: str = "",
) -> str:
    lang_key = _norm_lang(lang)
    spec = get_story_angle_spec(story_angle, lang_key)
    templates: tuple[str, ...] = spec["title_templates"]
    idx = _stable_hash_int(f"story-title|{story_angle}|{lang_key}|{seed}") % len(templates)
    title = templates[idx].format(asset=(asset or "SPX").upper()).strip()[:100]
    _assert_compliant_copy(title, lang_key)
    return title


def render_story_hook(
    story_angle: str,
    lang: str = "es",
    *,
    asset: str = "SPX",
) -> str:
    lang_key = _norm_lang(lang)
    spec = get_story_angle_spec(story_angle, lang_key)
    hook = str(spec["opening_hook"]).format(asset=(asset or "SPX").upper()).strip()
    _assert_compliant_copy(hook, lang_key)
    return hook


def story_continuation_headlines(story_angle: str, lang: str = "es") -> tuple[str, ...]:
    lang_key = _norm_lang(lang)
    spec = get_story_angle_spec(story_angle, lang_key)
    options = tuple(str(h).strip() for h in (spec.get("continuation_headlines") or (spec["thumbnail_headline"],)) if str(h).strip())
    for opt in options:
        _assert_compliant_copy(opt, lang_key)
    return options


def story_thumbnail_headline(story_angle: str, lang: str = "es", *, title: str = "") -> str:
    lang_key = _norm_lang(lang)
    options = story_continuation_headlines(story_angle, lang_key)
    if title:
        try:
            import thumbnail_composer as _tc
            for opt in options:
                if not _tc.is_duplicate_thumbnail_text(opt, title, lang_key):
                    return opt
        except Exception:
            pass
    return options[0]


def story_preferred_scene(story_angle: str, lang: str = "es") -> str:
    spec = get_story_angle_spec(story_angle, lang)
    return str(spec["preferred_scene"]).strip()


# ------------------------------------------------------------------ Upgrade 2: Pre-publish 3-question gate
def validate_prepublish_brief(
    brief: dict[str, Any] | None,
    *,
    lang: str = "es",
) -> dict[str, str]:
    """Validate that a Short defines audience, click_reason, and retention_hook before rendering."""
    if not isinstance(brief, dict):
        raise ValueError("prepublish_brief must be a dict with audience, click_reason, and retention_hook")
    cleaned: dict[str, str] = {}
    for key in ("audience", "click_reason", "retention_hook"):
        raw = brief.get(key)
        val = str(raw).strip() if isinstance(raw, str) else ""
        if not val:
            raise ValueError(f"prepublish_brief missing required non-empty field: {key}")
        if len(val) < MIN_BRIEF_FIELD_LEN:
            raise ValueError(
                f"prepublish_brief field {key!r} too short ({len(val)} chars; min {MIN_BRIEF_FIELD_LEN})"
            )
        _assert_compliant_copy(val, lang)
        cleaned[key] = val
    return cleaned


def build_prepublish_brief(
    *,
    story_angle: str = "",
    lang: str = "es",
    title: str = "",
    thumbnail_headline: str = "",
    hook: str = "",
    topic: str = "",
    audience: str = "",
    click_reason: str = "",
    retention_hook: str = "",
) -> dict[str, str]:
    """Build and validate the 3-question pre-publish hypothesis brief for a Short."""
    lang_key = _norm_lang(lang)
    spec: dict[str, Any] = {}
    if story_angle and story_angle in STORY_ANGLE_SPECS:
        spec = STORY_ANGLE_SPECS[story_angle][lang_key]

    resolved_audience = (audience or "").strip() or str(spec.get("audience") or "").strip()
    if not resolved_audience:
        if lang_key == "es":
            resolved_audience = "Operadores activos de la apertura 9:30 NY en SPX, NAS100 y US30"
        else:
            resolved_audience = "Active 9:30 AM NY Open traders watching SPX, NAS100, and US30"

    resolved_click = (click_reason or "").strip() or str(spec.get("click_reason") or "").strip()
    if not resolved_click:
        clue = (thumbnail_headline or title or topic or "").strip()
        if lang_key == "es":
            resolved_click = f"Curiosidad directa en portada y título: {clue or 'apertura 9:30 NY'}"
        else:
            resolved_click = f"Immediate curiosity gap from thumbnail and title: {clue or '9:30 AM NY Open'}"
    elif thumbnail_headline and thumbnail_headline not in resolved_click:
        resolved_click = f"{resolved_click} ({thumbnail_headline})"

    resolved_retention = (retention_hook or "").strip() or str(spec.get("retention_hook") or "").strip()
    if not resolved_retention:
        clue = (hook or topic or "").strip()
        if lang_key == "es":
            resolved_retention = f"Bucle abierto hasta el cierre educativo: {clue or 'confirmación y riesgo del 1%'}"
        else:
            resolved_retention = f"Open loop through the educational payoff: {clue or 'confirmation and 1% risk'}"

    return validate_prepublish_brief(
        {
            "audience": resolved_audience,
            "click_reason": resolved_click,
            "retention_hook": resolved_retention,
        },
        lang=lang_key,
    )


# ------------------------------------------------------------------ Upgrade 3: Outlier feedback loop
def _empty_history() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "updated_at": "",
        "median_views": 0.0,
        "videos": [],
    }


def load_performance_history(history_path: Path | str | None = None) -> dict[str, Any]:
    target = Path(history_path) if history_path else DEFAULT_HISTORY_PATH
    if not target.exists():
        return _empty_history()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return _empty_history()
    if not isinstance(raw, dict):
        return _empty_history()
    videos = raw.get("videos")
    if not isinstance(videos, list):
        videos = []
    out = _empty_history()
    out.update(raw)
    out["videos"] = [v for v in videos if isinstance(v, dict)]
    return out


def save_performance_history(
    history: dict[str, Any],
    history_path: Path | str | None = None,
) -> Path:
    target = Path(history_path) if history_path else DEFAULT_HISTORY_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(history or _empty_history())
    payload.setdefault("schema_version", 1)
    payload["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    videos = list(payload.get("videos") or [])
    if len(videos) > MAX_HISTORY_ENTRIES:
        videos = videos[-MAX_HISTORY_ENTRIES:]
    payload["videos"] = videos
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def compute_outlier_scores(
    records: Sequence[dict[str, Any]],
) -> tuple[float, list[dict[str, Any]]]:
    """Compute views / median_views outlier score for every record with numeric views."""
    scored_views: list[int] = []
    for rec in records:
        if not isinstance(rec, dict):
            continue
        raw_v = rec.get("views")
        if raw_v is None or isinstance(raw_v, bool):
            continue
        try:
            v = int(raw_v)
        except (TypeError, ValueError):
            continue
        if v >= 0:
            scored_views.append(v)

    median_views = float(statistics.median(scored_views)) if scored_views else 0.0
    updated: list[dict[str, Any]] = []
    for rec in records:
        if not isinstance(rec, dict):
            continue
        item = dict(rec)
        raw_v = item.get("views")
        if raw_v is not None and not isinstance(raw_v, bool):
            try:
                v = int(raw_v)
            except (TypeError, ValueError):
                v = -1
            if v >= 0:
                if median_views > 0:
                    item["outlier_score"] = round(v / median_views, 3)
                else:
                    item["outlier_score"] = 1.0 if v == 0 else float(v)
        updated.append(item)
    return median_views, updated


def record_short_performance(
    entry: dict[str, Any],
    *,
    history_path: Path | str | None = None,
) -> dict[str, Any]:
    """Log an uploaded Short with its validated prepublish_brief into performance_history.json."""
    lang_key = _norm_lang(entry.get("lang"))
    brief = validate_prepublish_brief(entry.get("prepublish_brief"), lang=lang_key)
    history = load_performance_history(history_path)
    videos = list(history.get("videos") or [])

    record: dict[str, Any] = {
        "video_id": str(entry.get("video_id") or "").strip(),
        "lang": lang_key,
        "format": str(entry.get("format") or entry.get("format_used") or "").strip(),
        "story_angle": str(entry.get("story_angle") or "").strip(),
        "thumbnail_scene": str(entry.get("thumbnail_scene") or "").strip(),
        "headline": str(entry.get("headline") or entry.get("thumbnail_headline") or "").strip(),
        "title": str(entry.get("title") or "").strip(),
        "prepublish_brief": brief,
        "published_at": str(
            entry.get("published_at") or dt.datetime.now(dt.timezone.utc).isoformat()
        ).strip(),
    }
    for stat_key in ("views", "likes", "comments"):
        if entry.get(stat_key) is not None:
            try:
                record[stat_key] = int(entry[stat_key])
            except (TypeError, ValueError):
                pass

    vid = record["video_id"]
    replaced = False
    if vid:
        for idx, existing in enumerate(videos):
            if str(existing.get("video_id") or "").strip() == vid:
                merged = dict(existing)
                merged.update({k: v for k, v in record.items() if v not in ("", None)})
                merged["prepublish_brief"] = brief
                videos[idx] = merged
                replaced = True
                break
    if not replaced:
        videos.append(record)

    median_views, scored = compute_outlier_scores(videos)
    history["median_views"] = median_views
    history["videos"] = scored
    save_performance_history(history, history_path)
    return record


def refresh_youtube_stats(
    history_path: Path | str | None = None,
    access_token: str | None = None,
    *,
    opener: Any = None,
    timeout_s: int = 15,
) -> dict[str, Any]:
    """Fetch real YouTube statistics for tracked video IDs (batches of 50). Strictly non-fatal."""
    token = str(access_token or "").strip()
    if not token:
        return {"ok": False, "updated": 0, "reason": "missing_access_token"}

    history = load_performance_history(history_path)
    videos = list(history.get("videos") or [])
    id_to_indices: dict[str, list[int]] = {}
    for idx, rec in enumerate(videos):
        vid = str(rec.get("video_id") or "").strip()
        if vid:
            id_to_indices.setdefault(vid, []).append(idx)

    if not id_to_indices:
        return {"ok": True, "updated": 0, "reason": "no_tracked_videos"}

    fetch_fn = opener or urllib.request.urlopen
    all_ids = list(id_to_indices.keys())
    updated_count = 0
    now_iso = dt.datetime.now(dt.timezone.utc).isoformat()

    try:
        for start in range(0, len(all_ids), YT_BATCH_SIZE):
            batch = all_ids[start : start + YT_BATCH_SIZE]
            qs = urllib.parse.urlencode({
                "part": "statistics,snippet",
                "id": ",".join(batch),
            })
            req = urllib.request.Request(
                f"{YT_VIDEOS_API_URL}?{qs}",
                headers={"Authorization": f"Bearer {token}"},
                method="GET",
            )
            with fetch_fn(req, timeout=timeout_s) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            items = payload.get("items") or []
            for item in items:
                vid = str(item.get("id") or "").strip()
                if not vid or vid not in id_to_indices:
                    continue
                stats = item.get("statistics") or {}
                snippet = item.get("snippet") or {}
                try:
                    views = int(stats.get("viewCount", 0))
                except (TypeError, ValueError):
                    views = 0
                try:
                    likes = int(stats.get("likeCount", 0))
                except (TypeError, ValueError):
                    likes = 0
                try:
                    comments = int(stats.get("commentCount", 0))
                except (TypeError, ValueError):
                    comments = 0
                for idx in id_to_indices[vid]:
                    videos[idx]["views"] = views
                    videos[idx]["likes"] = likes
                    videos[idx]["comments"] = comments
                    videos[idx]["stats_updated_at"] = now_iso
                    if snippet.get("title") and not videos[idx].get("title"):
                        videos[idx]["title"] = str(snippet["title"])
                    updated_count += 1
    except Exception as exc:
        return {"ok": False, "updated": updated_count, "reason": f"youtube_api_error: {exc}"}

    median_views, scored = compute_outlier_scores(videos)
    history["median_views"] = median_views
    history["videos"] = scored
    save_performance_history(history, history_path)
    return {
        "ok": True,
        "updated": updated_count,
        "median_views": median_views,
    }


def _extract_records(history: dict[str, Any] | Sequence[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if history is None:
        return []
    if isinstance(history, dict):
        vids = history.get("videos")
        return [v for v in vids if isinstance(v, dict)] if isinstance(vids, list) else []
    if isinstance(history, (list, tuple)):
        return [v for v in history if isinstance(v, dict)]
    return []


def _dimension_value(rec: dict[str, Any], dimension: str) -> str:
    if dimension == "format":
        return str(rec.get("format") or rec.get("format_used") or "").strip()
    return str(rec.get(dimension) or "").strip()


def used_scenes_for_date(
    history: dict[str, Any] | Sequence[dict[str, Any]] | None,
    date_str: str,
) -> list[str]:
    """Return thumbnail scenes already logged for date_str (YYYY-MM-DD)."""
    if not date_str:
        return []
    seen: list[str] = []
    for rec in _extract_records(history):
        pub = str(rec.get("published_at") or "")
        scene = str(rec.get("thumbnail_scene") or "").strip()
        if scene and pub.startswith(date_str) and scene not in seen:
            seen.append(scene)
    return seen


def choose_adaptive_variant(
    candidates: Sequence[str],
    history: dict[str, Any] | Sequence[dict[str, Any]] | None,
    dimension: str,
    seed: str | int,
    explore_rate: float = 0.30,
    *,
    exclude: Iterable[str] | None = None,
    lang: str | None = None,
    min_scored: int = 3,
) -> str:
    """70% exploit / 30% explore deterministic variant selector based on YouTube outlier scores.

    - Respects 'exclude' (e.g. same-day scenes already used) unless all candidates are excluded.
    - Falls back to balanced deterministic rotation when fewer than 'min_scored' videos have views.
    """
    items = [str(c) for c in candidates if str(c).strip()]
    if not items:
        raise ValueError("candidates must be non-empty")

    excluded = {str(x) for x in (exclude or ())}
    pool = [c for c in items if c not in excluded] or list(items)
    if len(pool) == 1:
        return pool[0]

    h_val = _stable_hash_int(f"adaptive|{dimension}|{seed}")
    u = (h_val % 10000) / 10000.0
    rot_pick = pool[(h_val // 10000) % len(pool)]

    records = _extract_records(history)
    if lang:
        lang_key = _norm_lang(lang)
        lang_recs = [r for r in records if _norm_lang(r.get("lang")) == lang_key]
        if sum(1 for r in lang_recs if r.get("views") is not None) >= min_scored:
            records = lang_recs

    _, scored = compute_outlier_scores(records)
    with_scores = [r for r in scored if isinstance(r.get("outlier_score"), (int, float))]
    if len(with_scores) < min_scored:
        return rot_pick

    # Explore branch (default 30% of runs)
    rate = max(0.0, min(1.0, float(explore_rate)))
    if u < rate:
        return rot_pick

    # Exploit branch (default 70% of runs): average outlier score per candidate
    buckets: dict[str, list[float]] = {c: [] for c in pool}
    for rec in with_scores:
        val = _dimension_value(rec, dimension)
        if val in buckets:
            buckets[val].append(float(rec["outlier_score"]))

    scored_candidates = [c for c in pool if buckets[c]]
    if not scored_candidates:
        return rot_pick

    def _rank_key(cand: str) -> tuple[float, int, int]:
        vals = buckets[cand]
        mean_score = sum(vals) / len(vals) if vals else 0.0
        tie = _stable_hash_int(f"tie|{dimension}|{seed}|{cand}")
        return (-mean_score, -len(vals), tie)

    ranked = sorted(scored_candidates, key=_rank_key)
    return ranked[0]


def summarize_outliers(
    history_path: Path | str | None = None,
    *,
    history: dict[str, Any] | None = None,
    min_scored: int = 3,
) -> dict[str, Any]:
    """Summarize YouTube Shorts outlier performance for the weekly digest."""
    data = history if history is not None else load_performance_history(history_path)
    records = _extract_records(data)
    median_views, scored = compute_outlier_scores(records)
    with_scores = [r for r in scored if isinstance(r.get("outlier_score"), (int, float))]
    if len(with_scores) < min_scored:
        return {
            "available": False,
            "count": len(with_scores),
            "median_views": median_views,
        }

    top_video = max(
        with_scores,
        key=lambda r: (float(r.get("outlier_score") or 0.0), int(r.get("views") or 0)),
    )

    def _best_dim(dim: str) -> tuple[str, float]:
        buckets: dict[str, list[float]] = {}
        for r in with_scores:
            val = _dimension_value(r, dim)
            if val:
                buckets.setdefault(val, []).append(float(r["outlier_score"]))
        if not buckets:
            return ("", 0.0)
        best = max(
            buckets.items(),
            key=lambda kv: (sum(kv[1]) / len(kv[1]), len(kv[1]), kv[0]),
        )
        return (best[0], round(sum(best[1]) / len(best[1]), 2))

    top_fmt, top_fmt_score = _best_dim("format")
    top_angle, top_angle_score = _best_dim("story_angle")
    top_scene, top_scene_score = _best_dim("thumbnail_scene")

    return {
        "available": True,
        "count": len(with_scores),
        "median_views": int(round(median_views)),
        "top_video": {
            "video_id": str(top_video.get("video_id") or ""),
            "title": str(top_video.get("title") or ""),
            "views": int(top_video.get("views") or 0),
            "outlier_score": float(top_video.get("outlier_score") or 0.0),
        },
        "top_format": top_fmt,
        "top_format_score": top_fmt_score,
        "top_story_angle": top_angle,
        "top_story_angle_score": top_angle_score,
        "top_thumbnail_scene": top_scene,
        "top_thumbnail_scene_score": top_scene_score,
        "top_outlier_score": float(top_video.get("outlier_score") or 0.0),
    }


def format_outlier_digest_line(summary: dict[str, Any] | None) -> str:
    """Render a single concise Spanish line for the weekly Telegram digest."""
    if not summary or not summary.get("available"):
        return ""
    parts = [
        p for p in (
            str(summary.get("top_format") or "").strip(),
            str(summary.get("top_story_angle") or "").strip(),
            str(summary.get("top_thumbnail_scene") or "").strip(),
        )
        if p
    ]
    combo = " / ".join(parts) if parts else "sin combo"
    score = float(summary.get("top_outlier_score") or 0.0)
    median_v = int(summary.get("median_views") or 0)
    return (
        f"Outliers de Shorts (YouTube): top {combo} "
        f"({score:.1f}x, mediana {median_v} vistas)."
    )
