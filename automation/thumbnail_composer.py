"""Automatic cinema-grade per-video thumbnail composer for Mercado 9:30 / Andrew Trades Daily.

Pure Python + Pillow (zero API cost, <0.5s per Short) using the 4 approved
text-free cinema base scenes in assets/thumbnails/scenes/.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import tempfile
import unicodedata
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
SCENES_DIR = REPO_ROOT / "assets" / "thumbnails" / "scenes"
BLAZERS_DIR = REPO_ROOT / "assets" / "thumbnails" / "blazers"
BUNDLED_FONT = REPO_ROOT / "assets" / "thumbnails" / "fonts" / "OpenSauceSans-Black.ttf"

BLAZER_LOOKS: tuple[str, ...] = (
    "blazer_01_charcoal_white",
    "blazer_02_navy_black_knit",
    "blazer_03_espresso_lightblue",
    "blazer_04_black_slate",
    "blazer_05_olive_offwhite",
)

SHIRT_TO_BLAZER: dict[str, str] = {
    "charcoal": "blazer_01_charcoal_white",
    "navy": "blazer_02_navy_black_knit",
    "burgundy": "blazer_03_espresso_lightblue",
    "cream": "blazer_03_espresso_lightblue",
    "slate": "blazer_04_black_slate",
    "heather": "blazer_04_black_slate",
    "olive": "blazer_05_olive_offwhite",
}

TARGET_SIZE = (1080, 1920)
MAX_YOUTUBE_THUMB_BYTES = 2 * 1024 * 1024  # YouTube thumbnails.set 2 MB limit

SCENES: tuple[str, ...] = (
    "nyse_930",
    "split_1pct",
    "caught_trap",
    "two_charts",
)

SCENE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "two_charts": (
        "nas100", "nasdaq", "us30", "spx solo", "spx alone", "sin par",
        "sin confirmar", "pair", "pareja", "correl", "compar", " vs ",
        "dos graf", "two chart", "divergen",
    ),
    "caught_trap": (
        "tramp", "trap", "liquid", "stop", "mecha", "wick", "barrid",
        "sweep", "falso", "falsa", "fakeout", "revers", "ruptura",
        "breakout", "enga", "entrada", "entry", "candle_breakdown", "quiebre",
    ),
    "split_1pct": (
        "1%", "uno por ciento", "riesg", "risk", "lotaj", "lot size",
        "calculador", "calculator", "disciplin", "cuenta", "account",
        "regla", "rule", "perdid", "loss", "drawdown", "sizing",
    ),
    "nyse_930": (
        "9:30", "apertur", "open", "recap", "nueva york", "new york",
        "ny ", " ny", "manana", "morning", "sesion", "session",
        "en vivo", "live", "clase", "class",
    ),
}

# Highlight tokens rendered in warm cinema gold (#F5B82E) when part of a multi-token headline
GOLD_TOKENS = {
    "1%", "9:30", "SPX", "NAS", "NAS100", "US30", "NY",
}

ES_STOPWORDS = {
    "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del",
    "al", "a", "en", "por", "para", "con", "sin", "que", "como", "cuando",
    "donde", "tu", "tus", "su", "sus", "mi", "mis", "este", "esta", "estos",
    "estas", "ese", "esa", "lo", "le", "les", "se", "te", "me", "nos",
    "mas", "muy", "ya", "si", "pero", "o", "u", "y", "e", "es", "son",
    "hoy", "asi", "esto", "eso", "porque", "por", "que", "shorts", "short",
    "video", "mercado", "trading", "operar", "opera", "antes", "despues",
}

EN_STOPWORDS = {
    "the", "a", "an", "of", "to", "in", "on", "at", "for", "with", "without",
    "by", "from", "and", "or", "but", "is", "are", "was", "were", "be",
    "this", "that", "these", "those", "your", "my", "our", "their", "it",
    "its", "you", "we", "they", "how", "why", "what", "when", "where",
    "before", "after", "today", "just", "most", "really", "shorts", "short",
    "video", "trading", "market", "trade",
}

# Forbidden profit/dollar/RPG terms that must never appear in a headline
FORBIDDEN_HEADLINE_RE = re.compile(
    r"(\$|usd|gana\w*|profit\w*|million\w*|millon\w*|ric[oa]\w*|rich|xp\b|level\s*up|boss\b)",
    re.IGNORECASE,
)


def _strip_accents(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFD", text)
        if unicodedata.category(ch) != "Mn"
    )


def _normalize_search(text: str) -> str:
    clean = _strip_accents(text or "").lower()
    clean = re.sub(r"https?://\S+", " ", clean)
    clean = re.sub(r"#\w+", " ", clean)
    return re.sub(r"\s+", " ", clean).strip()


def select_scene(
    title: str = "",
    topic: str = "",
    hook: str = "",
    script_text: str = "",
    format_used: str = "",
    *,
    video_id: str = "",
    slot: str = "",
    date_str: str = "",
    used_scenes_today: Iterable[str] | None = None,
    story_angle: str = "",
    scene_override: str = "",
) -> str:
    """Pick the best cinema scene for this Short, avoiding same-day repeats."""
    used = {s for s in (used_scenes_today or ()) if s in SCENES}
    if scene_override and scene_override in SCENES and scene_override not in used:
        return scene_override
    if story_angle:
        try:
            import outlier_feedback as _of
            pref = _of.story_preferred_scene(story_angle)
            if pref in SCENES and pref not in used:
                return pref
        except Exception:
            pass
    blob = " " + _normalize_search(" ".join([title, topic, hook, script_text, format_used])) + " "

    scores: dict[str, int] = {}
    for scene in SCENES:
        score = 0
        for kw in SCENE_KEYWORDS[scene]:
            if kw in blob:
                score += 3 if kw == "1%" else (2 if len(kw) >= 5 else 1)
        scores[scene] = score

    pool = [s for s in SCENES if s not in used] or list(SCENES)
    best_score = max(scores[s] for s in pool)
    tied = [s for s in pool if scores[s] == best_score]
    if len(tied) == 1:
        return tied[0]

    seed = f"{date_str}|{slot}|{video_id}|{title}".encode("utf-8", errors="ignore")
    idx = int(hashlib.sha256(seed).hexdigest()[:8], 16) % len(tied)
    return tied[idx]


def select_blazer_look(
    *,
    blazer_override: str = "",
    shirt_key: str = "",
    format_used: str = "",
    video_id: str = "",
    slot: str = "",
    date_str: str = "",
    title: str = "",
    used_blazers_today: Iterable[str] | None = None,
) -> str:
    """Select one of the 5 approved VG blazer looks deterministically across all formats."""
    used = {b for b in (used_blazers_today or ()) if b in BLAZER_LOOKS}
    if blazer_override in BLAZER_LOOKS and blazer_override not in used:
        return blazer_override
    if blazer_override in BLAZER_LOOKS:
        return blazer_override
    mapped = SHIRT_TO_BLAZER.get((shirt_key or "").strip().lower(), "")
    if mapped in BLAZER_LOOKS and mapped not in used:
        return mapped
    pool = [b for b in BLAZER_LOOKS if b not in used] or list(BLAZER_LOOKS)
    seed = f"{date_str}|{slot}|{format_used}|{video_id}|{title}".encode("utf-8", errors="ignore")
    idx = int(hashlib.sha256(seed).hexdigest()[:8], 16) % len(pool)
    return pool[idx]



# Complementary continuation headline pools (2-4 punchy words, strict ES/EN purity,
# zero profit guarantees / RPG words) used when a candidate headline duplicates the title.
CONTINUATION_POOLS: dict[str, dict[str, tuple[str, ...]]] = {
    "pair": {
        "es": ("UNO MIENTE", "MIRA EL PAR", "DIVERGENCIA REAL", "DOS PANTALLAS"),
        "en": ("ONE IS LYING", "CHECK THE PAIR", "REAL DIVERGENCE", "TWO CHARTS FIRST"),
    },
    "trap": {
        "es": ("ESPERA EL CIERRE", "VE LA MECHA", "PAUSA ANTES", "FILTRO DE VELA"),
        "en": ("WAIT FOR CLOSE", "SPOT THE SWEEP", "HOLD YOUR CLICK", "CANDLE FILTER"),
    },
    "risk": {
        "es": ("CALCULA LOTAJE", "CUIDA TU SEMANA", "MIDE ANTES", "FRENO DE RIESGO"),
        "en": ("SIZE IT FIRST", "SAVE YOUR WEEK", "CHECK LOT SIZE", "PROTECT CAPITAL"),
    },
    "open": {
        "es": ("MANOS QUIETAS", "FILTRO PREVIO", "PAUSA Y CONFIRMA", "PRIMER RETROCESO"),
        "en": ("PAUSE & CONFIRM", "HANDS OFF FIRST", "PRE-OPEN CHECK", "WAIT THE PULLBACK"),
    },
    "general": {
        "es": ("EL DETALLE CLAVE", "MIRA ESTO ANTES", "OTRO ERROR", "LO QUE FALTA"),
        "en": ("THE KEY DETAIL", "CHECK THIS FIRST", "WHAT YOU MISSED", "BEFORE YOU CLICK"),
    },
}


def _content_tokens(text: str, lang_key: str) -> set[str]:
    """Extract normalized non-stopword content tokens for overlap checks."""
    norm = _normalize_search(text)
    raw_tokens = re.findall(r"[a-z0-9:%]+", norm)
    stopwords = ES_STOPWORDS if lang_key == "es" else EN_STOPWORDS
    out: set[str] = set()
    for tok in raw_tokens:
        if tok in ("1%", "9:30", "9:27"):
            out.add(tok)
            continue
        if tok in stopwords or len(tok) <= 1:
            continue
        # Normalize simple plural / verb endings lightly (e.g. trampas -> trampa, traps -> trap)
        if len(tok) >= 5 and tok.endswith("s") and not tok.endswith("us"):
            out.add(tok[:-1])
        out.add(tok)
    return out


def title_headline_overlap_ratio(title: str, headline: str, lang: str = "es") -> float:
    """Return fraction of headline content tokens that also appear in title (0.0 to 1.0)."""
    lang_key = "en" if str(lang or "es").lower().startswith("en") else "es"
    h_tokens = _content_tokens(headline, lang_key)
    t_tokens = _content_tokens(title, lang_key)
    if not h_tokens or not t_tokens:
        return 0.0
    shared = h_tokens & t_tokens
    return len(shared) / float(len(h_tokens))


def is_duplicate_thumbnail_text(
    headline: str,
    title: str,
    lang: str = "es",
    *,
    max_overlap_ratio: float = 0.4,
) -> bool:
    """Return True when thumbnail headline repeats the video title instead of continuing it."""
    if not (headline or "").strip() or not (title or "").strip():
        return False
    lang_key = "en" if str(lang or "es").lower().startswith("en") else "es"
    norm_h = re.sub(r"[^a-z0-9:% ]+", " ", _normalize_search(headline))
    norm_h = re.sub(r"s+", " ", norm_h).strip()
    norm_t = re.sub(r"[^a-z0-9:% ]+", " ", _normalize_search(title))
    norm_t = re.sub(r"s+", " ", norm_t).strip()
    if len(norm_h) >= 4 and norm_h in norm_t:
        return True
    ratio = title_headline_overlap_ratio(title, headline, lang_key)
    return ratio >= max_overlap_ratio


def _detect_continuation_theme(blob: str) -> str:
    if any(k in blob for k in ("nas100", "nasdaq", "us30", "solo", "alone", "sin par", " vs ", "correl", "pair", "pareja", "divergen")):
        return "pair"
    if any(k in blob for k in ("tramp", "trap", "liquid", "stop", "mecha", "wick", "barrid", "sweep", "falso", "fake", "quiebre")):
        return "trap"
    if any(k in blob for k in ("1%", "uno por ciento", "riesg", "risk", "lotaj", "lot size", "calculador", "sizing", "cuenta", "account")):
        return "risk"
    if any(k in blob for k in ("9:30", "9:27", "apertur", "open", "campan", "bell", "recap", "sesion", "session")):
        return "open"
    return "general"


def select_continuation_headline(
    title: str = "",
    *,
    topic: str = "",
    hook: str = "",
    script_text: str = "",
    lang: str = "es",
    story_angle: str = "",
    candidate: str = "",
) -> str:
    """Pick a punchy 2-4 word continuation headline that escalates title without duplicating it."""
    lang_key = "en" if str(lang or "es").lower().startswith("en") else "es"
    candidates: list[str] = []

    if story_angle:
        try:
            import outlier_feedback as _of
            candidates.extend(_of.story_continuation_headlines(story_angle, lang_key))
        except Exception:
            pass

    if candidate and candidate.strip() and not FORBIDDEN_HEADLINE_RE.search(candidate):
        if not is_duplicate_thumbnail_text(candidate, title, lang_key):
            return candidate.strip()

    blob = _normalize_search(" ".join([title, topic, hook, script_text]))
    theme = _detect_continuation_theme(blob)
    candidates.extend(CONTINUATION_POOLS[theme][lang_key])
    candidates.extend(CONTINUATION_POOLS["general"][lang_key])
    for other_theme, pools in CONTINUATION_POOLS.items():
        if other_theme not in (theme, "general"):
            candidates.extend(pools[lang_key])

    seen: set[str] = set()
    deduped: list[str] = []
    for c in candidates:
        c_clean = c.strip()
        if not c_clean or c_clean in seen or FORBIDDEN_HEADLINE_RE.search(c_clean):
            continue
        seen.add(c_clean)
        deduped.append(c_clean)

    for c in deduped:
        if not is_duplicate_thumbnail_text(c, title, lang_key):
            return c

    # Worst-case fallback (e.g. adversarial title): choose lowest overlap ratio
    best = min(deduped, key=lambda c: title_headline_overlap_ratio(title, c, lang_key))
    return best


def ensure_non_duplicate_thumbnail_text(
    headline: str,
    title: str,
    *,
    topic: str = "",
    hook: str = "",
    script_text: str = "",
    lang: str = "es",
    story_angle: str = "",
) -> str:
    """Keep headline if it complements title without repeating it; otherwise pick a continuation."""
    lang_key = "en" if str(lang or "es").lower().startswith("en") else "es"
    cleaned = (headline or "").strip()
    if cleaned and not FORBIDDEN_HEADLINE_RE.search(cleaned):
        if not title or not is_duplicate_thumbnail_text(cleaned, title, lang_key):
            return cleaned
    return select_continuation_headline(
        title=title,
        topic=topic,
        hook=hook,
        script_text=script_text,
        lang=lang_key,
        story_angle=story_angle,
    )

def derive_headline(
    title: str = "",
    topic: str = "",
    hook: str = "",
    script_text: str = "",
    lang: str = "es",
    *,
    story_angle: str = "",
    enforce_continuation: bool = False,
) -> str:
    """Derive a punchy 2-4 word uppercase headline strictly in lang.

    When story_angle is active or enforce_continuation=True, guarantees the
    thumbnail headline continues the video title instead of duplicating it.
    """
    lang_key = "en" if str(lang or "es").lower().startswith("en") else "es"
    if story_angle:
        try:
            import outlier_feedback as _of
            raw = _of.story_thumbnail_headline(story_angle, lang_key, title=title)
            if title:
                return ensure_non_duplicate_thumbnail_text(
                    raw,
                    title,
                    topic=topic,
                    hook=hook,
                    script_text=script_text,
                    lang=lang_key,
                    story_angle=story_angle,
                )
            return raw
        except Exception:
            pass
    raw = _derive_raw_headline(title=title, topic=topic, hook=hook, script_text=script_text, lang_key=lang_key)
    if enforce_continuation and title:
        return ensure_non_duplicate_thumbnail_text(
            raw,
            title,
            topic=topic,
            hook=hook,
            script_text=script_text,
            lang=lang_key,
            story_angle=story_angle,
        )
    return raw


def _derive_raw_headline(
    *,
    title: str = "",
    topic: str = "",
    hook: str = "",
    script_text: str = "",
    lang_key: str = "es",
) -> str:
    blob = _normalize_search(" ".join([title, topic, hook, script_text]))

    if lang_key == "es":
        if "spx" in blob and any(k in blob for k in ("solo", "sin par", "sin confirmar", "unico")):
            return "¿SPX SOLO?"
        if "spx" in blob and any(k in blob for k in ("nas100", "nasdaq", "nas ", " vs ", "correl", "par ", "pareja")):
            return "SPX vs NAS"
        if "spx" in blob and "us30" in blob:
            return "SPX vs US30"
        if any(k in blob for k in ("1%", "uno por ciento")) and any(k in blob for k in ("regla", "riesg", "lotaj", "cuenta")):
            return "REGLA DEL 1%"
        if "1%" in blob or "uno por ciento" in blob:
            return "EL 1%"
        if any(k in blob for k in ("lotaj", "calculador")):
            return "TU LOTAJE"
        if any(k in blob for k in ("tramp", "barrid", "liquid", "mecha", "stop")) and "9:30" in blob:
            return "TRAMPA 9:30"
        if any(k in blob for k in ("tramp", "barrid", "liquid", "mecha", "stop")):
            return "LA TRAMPA"
        if any(k in blob for k in ("falso", "falsa", "enga", "quiebre")):
            return "FALSO QUIEBRE"
        if ("9:30" in blob or "apertur" in blob) and any(k in blob for k in ("ny", "nueva york", "recap", "mercado")):
            return "9:30 AM NY"
        if "9:30" in blob or "apertur" in blob:
            return "APERTURA 9:30"
        if any(k in blob for k in ("riesg", "disciplin", "cuenta", "perdid")):
            return "CONTROLA RIESGO"
        if any(k in blob for k in ("entrada", "confirm", "vela", "error")):
            return "NO OPERES ASÍ"
        return _extract_fallback_headline(title or hook or topic, "es")

    if "spx" in blob and any(k in blob for k in ("alone", "solo", "single", "without")):
        return "SPX ALONE?"
    if "spx" in blob and any(k in blob for k in ("nas100", "nasdaq", "nas ", " vs ", "correl", "pair")):
        return "SPX vs NAS"
    if "spx" in blob and "us30" in blob:
        return "SPX vs US30"
    if "1%" in blob and any(k in blob for k in ("rule", "risk", "lot", "account")):
        return "THE 1% RULE"
    if "1%" in blob:
        return "THE 1%"
    if any(k in blob for k in ("lot size", "calculator", "sizing")):
        return "LOT SIZE FIX"
    if any(k in blob for k in ("trap", "sweep", "liquid", "wick", "stop")) and "9:30" in blob:
        return "9:30 TRAP"
    if any(k in blob for k in ("trap", "sweep", "liquid", "wick", "stop")):
        return "THE TRAP"
    if any(k in blob for k in ("fake", "false")):
        return "FAKEOUT"
    if ("9:30" in blob or "open" in blob) and any(k in blob for k in ("ny", "new york", "recap", "market")):
        return "9:30 AM NY"
    if "9:30" in blob or "open" in blob:
        return "9:30 OPEN"
    if any(k in blob for k in ("risk", "disciplin", "account", "loss")):
        return "1% RISK RULE"
    if any(k in blob for k in ("entry", "confirm", "candle", "mistake")):
        return "DON'T TRADE IT"
    return _extract_fallback_headline(title or hook or topic, "en")


def _extract_fallback_headline(raw_title: str, lang_key: str) -> str:
    clean = re.sub(r"https?://\S+", " ", raw_title or "")
    clean = re.sub(r"#\w+", " ", clean)
    clean = FORBIDDEN_HEADLINE_RE.sub(" ", clean)
    tokens = re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9:%]+", clean)
    stopwords = ES_STOPWORDS if lang_key == "es" else EN_STOPWORDS

    picked: list[str] = []
    for tok in tokens:
        low = _strip_accents(tok).lower()
        if low in stopwords or len(low) <= 1:
            continue
        if FORBIDDEN_HEADLINE_RE.search(tok):
            continue
        picked.append(tok.upper())
        if len(picked) >= 3 or len(" ".join(picked)) >= 14:
            break

    headline = " ".join(picked).strip()
    if len(headline) > 18 and len(picked) > 2:
        headline = " ".join(picked[:2])
    if not headline:
        return "RECAP 9:30 NY" if lang_key == "es" else "9:30 AM NY"
    return headline


def _find_font_path() -> str | None:
    candidates = [
        str(BUNDLED_FONT),
        "/usr/share/fonts/truetype/sand-box/custom/Open Sauce Sans/OpenSauceSans-Black.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/ubuntu/Ubuntu-B.ttf",
    ]
    for path in candidates:
        if path and os.path.exists(path):
            return path
    return None


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    font_path = _find_font_path()
    if font_path:
        return ImageFont.truetype(font_path, size)
    return ImageFont.load_default()


def _split_lines(headline: str) -> list[str]:
    text = re.sub(r"\s+", " ", (headline or "").strip())
    if len(text) <= 12 or " " not in text:
        return [text]
    words = text.split(" ")
    if len(words) == 2:
        return [text] if len(text) <= 14 else [words[0], words[1]]
    best_i = 1
    best_diff = 999
    for i in range(1, len(words)):
        l1 = " ".join(words[:i])
        l2 = " ".join(words[i:])
        diff = abs(len(l1) - len(l2))
        if diff < best_diff:
            best_diff = diff
            best_i = i
    return [" ".join(words[:best_i]), " ".join(words[best_i:])]


def _token_color(token: str, total_tokens: int) -> tuple[int, int, int, int]:
    stripped = token.strip("¿?¡!.,")
    if total_tokens > 1 and stripped.upper() in GOLD_TOKENS:
        return (245, 184, 46, 255)  # Warm cinema gold (#F5B82E)
    return (255, 255, 255, 255)


def render_thumbnail(
    scene_name: str,
    headline: str,
    out_path: Path,
    *,
    scenes_dir: Path | None = None,
    blazer_look: str = "",
    blazers_dir: Path | None = None,
    use_blazer: bool = True,
) -> Path:
    """Render a 1080x1920 cinema-grade JPEG thumbnail onto an approved VG blazer look."""
    scene_path: Path | None = None
    if use_blazer and scenes_dir is None:
        b_dir = Path(blazers_dir) if blazers_dir else BLAZERS_DIR
        if b_dir.is_dir():
            chosen = blazer_look if blazer_look in BLAZER_LOOKS else select_blazer_look(title=f"{scene_name}|{headline}")
            cand = b_dir / f"{chosen}.jpg"
            if cand.exists():
                scene_path = cand
            else:
                scene_path = next((b_dir / f"{b}.jpg" for b in BLAZER_LOOKS if (b_dir / f"{b}.jpg").exists()), None)

    if scene_path is None:
        base_dir = Path(scenes_dir) if scenes_dir else SCENES_DIR
        scene_path = base_dir / f"{scene_name}.jpg"
        if not scene_path.exists():
            fallback = next((base_dir / f"{s}.jpg" for s in SCENES if (base_dir / f"{s}.jpg").exists()), None)
            if fallback is None:
                raise FileNotFoundError(f"No thumbnail base scene found in {base_dir}")
            scene_path = fallback

    img = Image.open(scene_path).convert("RGBA")
    if img.size != TARGET_SIZE:
        img = img.resize(TARGET_SIZE, Image.Resampling.LANCZOS)

    w, h = img.size

    # Subtle natural dark top vignette (y=0..460) so editorial typography pops cleanly
    vignette = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(vignette)
    grad_h = 460
    for y in range(grad_h):
        t = 1.0 - (y / grad_h)
        alpha = int(155 * (t ** 1.6))
        vdraw.line([(0, y), (w, y)], fill=(0, 0, 0, alpha))
    img = Image.alpha_composite(img, vignette)

    lines = _split_lines(headline)
    max_width = int(w * 0.88)
    font_size = 152 if len(lines) == 1 else 128

    measure_draw = ImageDraw.Draw(img)
    while font_size > 54:
        font = _load_font(font_size)
        widest = max(measure_draw.textlength(line, font=font) for line in lines)
        if widest <= max_width:
            break
        font_size -= 6
    font = _load_font(font_size)

    line_heights: list[int] = []
    for line in lines:
        bbox = measure_draw.textbbox((0, 0), line, font=font)
        line_heights.append(bbox[3] - bbox[1])
    line_gap = int(font_size * 0.16)
    total_tokens = sum(len(line.split(" ")) for line in lines)

    shadow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow_layer)
    text_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    tdraw = ImageDraw.Draw(text_layer)

    cur_y = 110 if len(lines) == 1 else 86
    for idx, line in enumerate(lines):
        tokens = line.split(" ")
        line_w = measure_draw.textlength(line, font=font)
        cur_x = (w - line_w) / 2.0
        space_w = measure_draw.textlength(" ", font=font)

        sdraw.text((cur_x, cur_y + 10), line, font=font, fill=(0, 0, 0, 225))
        tdraw.text((cur_x, cur_y + 5), line, font=font, fill=(0, 0, 0, 210))

        for t_i, tok in enumerate(tokens):
            color = _token_color(tok, total_tokens)
            tdraw.text((cur_x, cur_y), tok, font=font, fill=color)
            cur_x += measure_draw.textlength(tok, font=font)
            if t_i < len(tokens) - 1:
                cur_x += space_w
        cur_y += line_heights[idx] + line_gap

    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=14))
    img = Image.alpha_composite(img, shadow_layer)
    img = Image.alpha_composite(img, text_layer)

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rgb = img.convert("RGB")
    for quality in (92, 86, 80):
        rgb.save(out_path, "JPEG", quality=quality, optimize=True)
        if out_path.stat().st_size <= MAX_YOUTUBE_THUMB_BYTES:
            break
    return out_path


def compose_short_thumbnail(
    out_path: Path,
    *,
    title: str = "",
    topic: str = "",
    hook: str = "",
    script_text: str = "",
    format_used: str = "",
    lang: str = "es",
    video_id: str = "",
    slot: str = "",
    date_str: str = "",
    used_scenes_today: Iterable[str] | None = None,
    scenes_dir: Path | None = None,
    story_angle: str = "",
    scene_override: str = "",
    enforce_continuation: bool = False,
    blazer_override: str = "",
    shirt_key: str = "",
    used_blazers_today: Iterable[str] | None = None,
    blazers_dir: Path | None = None,
    use_blazer: bool = True,
) -> dict[str, str]:
    """Select scene + rotating VG blazer look, derive per-video headline, and render JPEG thumbnail."""
    scene = select_scene(
        title=title,
        topic=topic,
        hook=hook,
        script_text=script_text,
        format_used=format_used,
        video_id=video_id,
        slot=slot,
        date_str=date_str,
        used_scenes_today=used_scenes_today,
        story_angle=story_angle,
        scene_override=scene_override,
    )
    blazer_look = select_blazer_look(
        blazer_override=blazer_override,
        shirt_key=shirt_key,
        format_used=format_used,
        video_id=video_id,
        slot=slot,
        date_str=date_str,
        title=title,
        used_blazers_today=used_blazers_today,
    )
    headline = derive_headline(
        title=title,
        topic=topic,
        hook=hook,
        script_text=script_text,
        lang=lang,
        story_angle=story_angle,
        enforce_continuation=enforce_continuation,
    )
    saved = render_thumbnail(
        scene,
        headline,
        out_path,
        scenes_dir=scenes_dir,
        blazer_look=blazer_look,
        blazers_dir=blazers_dir,
        use_blazer=use_blazer,
    )
    return {
        "thumbnail_path": str(saved),
        "thumbnail_scene": scene,
        "thumbnail_blazer": blazer_look,
        "thumbnail_headline": headline,
    }


def prepend_cover_frame(
    video_path: Path,
    thumb_path: Path,
    *,
    duration_sec: float = 0.10,
) -> bool:
    """Prepend a brief cover frame (frame 0) of thumb_path onto video_path.

    Matches the video resolution, fps, and audio sample rate/channels cleanly
    using ffmpeg concat. If anything fails, leaves video_path untouched and
    returns False.
    """
    video_path = Path(video_path)
    thumb_path = Path(thumb_path)
    if not video_path.exists() or not thumb_path.exists():
        return False

    try:
        probe = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "stream=codec_type,width,height,r_frame_rate,sample_rate,channels",
                "-of", "default=noprint_wrappers=1",
                str(video_path),
            ],
            capture_output=True, text=True, timeout=20, check=True,
        )
    except Exception:
        return False

    width, height = 1080, 1920
    fps = "30"
    has_audio = False
    sample_rate = "44100"
    channels = "2"
    cur_type = ""
    for line in probe.stdout.splitlines():
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k == "codec_type":
            cur_type = v.strip()
            if cur_type == "audio":
                has_audio = True
        elif cur_type == "video":
            if k == "width" and v.isdigit():
                width = int(v)
            elif k == "height" and v.isdigit():
                height = int(v)
            elif k == "r_frame_rate" and v and v != "0/0":
                fps = v.strip()
        elif cur_type == "audio":
            if k == "sample_rate" and v.isdigit():
                sample_rate = v
            elif k == "channels" and v.isdigit():
                channels = v

    ch_layout = "mono" if channels == "1" else "stereo"
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".cover_", suffix=".mp4", dir=str(video_path.parent))
    os.close(tmp_fd)
    tmp_out = Path(tmp_name)

    try:
        if has_audio:
            filter_complex = (
                f"[0:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},format=yuv420p[cv];"
                f"[1:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},format=yuv420p[mv];"
                f"[2:a]atrim=duration={duration_sec:.3f},asetpts=PTS-STARTPTS[ca];"
                f"[1:a]asetpts=PTS-STARTPTS[ma];"
                f"[cv][ca][mv][ma]concat=n=2:v=1:a=1[outv][outa]"
            )
            cmd = [
                "ffmpeg", "-y", "-v", "error",
                "-loop", "1", "-t", f"{duration_sec:.3f}", "-i", str(thumb_path),
                "-i", str(video_path),
                "-f", "lavfi", "-t", f"{duration_sec:.3f}",
                "-i", f"anullsrc=channel_layout={ch_layout}:sample_rate={sample_rate}",
                "-filter_complex", filter_complex,
                "-map", "[outv]", "-map", "[outa]",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k",
                "-movflags", "+faststart",
                str(tmp_out),
            ]
        else:
            filter_complex = (
                f"[0:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},format=yuv420p[cv];"
                f"[1:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},format=yuv420p[mv];"
                f"[cv][mv]concat=n=2:v=1:a=0[outv]"
            )
            cmd = [
                "ffmpeg", "-y", "-v", "error",
                "-loop", "1", "-t", f"{duration_sec:.3f}", "-i", str(thumb_path),
                "-i", str(video_path),
                "-filter_complex", filter_complex,
                "-map", "[outv]",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
                "-movflags", "+faststart",
                str(tmp_out),
            ]

        subprocess.run(cmd, capture_output=True, text=True, timeout=90, check=True)
        verify = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(tmp_out)],
            capture_output=True, text=True, timeout=15, check=True,
        )
        if float((verify.stdout or "0").strip() or 0) <= 0.1:
            tmp_out.unlink(missing_ok=True)
            return False
        os.replace(tmp_out, video_path)
        return True
    except Exception:
        tmp_out.unlink(missing_ok=True)
        return False
