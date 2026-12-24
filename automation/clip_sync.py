#!/usr/bin/env python3
"""Coach Zuri clip-sync: score Vector Games teaching windows and cut clean chart clips.

Offline-safe: parsers, scoring, window picking, and Spanish narration never need
the network. Download helpers fail closed and the Shorts engine falls back to
the committed chart_01..06 B-roll.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

WINDOW_MIN_S = 6.0
WINDOW_MAX_S = 8.0
WINDOW_TARGET_S = 7.0
WINDOW_GAP_S = 15.0
EDGE_SKIP_S = 15.0
MIN_WINDOW_SCORE = 3.0
VW = 1080
CHART_OUT_H = 920
FPS = 30

# TradingView English chrome: top toolbar (Indicators / Alert / Replay) and left tools.
CROP_LEFT_FRAC = 0.048
CROP_TOP_FRAC = 0.112
CROP_RIGHT_FRAC = 0.062
CROP_BOTTOM_FRAC = 0.078

ENGLISH_UI_WORDS = (
    "indicators", "alert", "replay", "watchlist", "pine editor",
    "tradingview", "strategy tester",
)

TOPIC_KEYWORDS: dict[str, tuple[tuple[str, float], ...]] = {
    "arrows_colors": (
        ("normie", 3.4), ("normies", 3.4), ("norms", 2.2),
        ("goldie", 3.6), ("goldies", 3.6), ("gold arrow", 3.2),
        ("purp", 3.8), ("purps", 3.8), ("purple", 2.6), ("royal", 3.2),
        ("god play", 4.4), ("god plays", 4.4), ("blue arrow", 4.0),
        ("white arrow", 3.2), ("assisted play", 3.0),
        ("candle close", 4.6), ("close of the candle", 4.2),
        ("wait for the candle", 4.0), ("never fight the arrow", 4.4),
        ("fight the arrow", 3.2),
    ),
    "atm_open": (
        ("super atm", 5.0), ("atm buy", 3.6), ("atm sell", 3.6),
        ("at the market", 3.4), ("set and forget", 3.8),
        ("atm", 3.2), ("9:30", 3.0), ("nine thirty", 3.0),
        ("new york open", 2.8), ("ny open", 2.6),
        ("stop loss", 2.2), ("break even", 2.0), ("break-even", 2.0),
    ),
    "exits": (
        ("yellow x", 5.0), ("red star", 5.0), ("10 candles", 4.2),
        ("ten candles", 4.2), ("mandatory exit", 3.6),
        ("exit on the close", 3.4),
    ),
    "risk_slice": (
        ("1%", 3.4), ("one percent", 3.6), ("1 percent", 3.6),
        ("slice", 3.2), ("slices", 3.0), ("3%", 2.8),
        ("three percent", 3.0), ("bottom heavy", 4.0),
        ("risk no more", 2.6),
    ),
    "markets": (
        ("us30", 2.4), ("nas100", 2.4), ("spx500", 2.4),
        ("nasdaq", 1.8), ("dow", 1.4),
    ),
}

TOPIC_PRIORITY = ("exits", "atm_open", "arrows_colors", "risk_slice", "markets")

NARRATION_ES = {
    "arrows_colors": (
        "Espera el cierre de la vela y nunca operes contra la flecha. "
        "En Vector Games las flechas verde o roja, las Normies, son de tamaño pequeño y buscan el primer objetivo. "
        "La flecha dorada, la Goldie, busca el segundo objetivo. "
        "La morada o azul, Purp y God Play, puede buscar todos los objetivos. "
        "La flecha blanca, la AP, confirma la dirección."
    ),
    "atm_open": (
        "En la apertura de las nueve y treinta, el ATM es una sola jugada: se arma y se deja. "
        "Lleva stop rojo, objetivos morados y una línea blanca de equilibrio. "
        "El Super ATM es la versión morada de mayor calidad."
    ),
    "exits": (
        "La equis amarilla marca salida: espera a que cierre la vela. "
        "La estrella roja es salida obligatoria. "
        "Si pasan unas diez velas sin objetivo ni salida, se cierra en equilibrio."
    ),
    "risk_slice": (
        "Cada jugada cabe en el uno por ciento de la cuenta y el día no pasa del tres por ciento. "
        "En las líneas de retroceso el plan es cargar más abajo, no perseguir el precio."
    ),
    "markets": (
        "La sesión en vivo trabaja US30, NAS100 y SPX500 alrededor de las nueve y treinta. "
        "Primero se lee el mapa, después se espera confirmación."
    ),
    "default": (
        "El Coach Zuri lee la gráfica en vivo: espera confirmación, no persigue velas "
        "y deja que el cierre marque si la jugada sigue viva."
    ),
}

STAT_CARDS_ES = {
    "arrows_colors": (
        {"kicker": "CIERRE DE VELA", "headline": "ESPERA LA CONFIRMACIÓN"},
        {"kicker": "COLORES VG", "headline": "NO PELEES LA FLECHA"},
        {"kicker": "NIVEL MÁXIMO", "headline": "MORADA O AZUL"},
    ),
    "atm_open": (
        {"kicker": "APERTURA 9:30", "headline": "ATM: ARMA Y ESPERA"},
        {"kicker": "SUPER ATM", "headline": "STOP ROJO Y OBJETIVOS"},
        {"kicker": "EQUILIBRIO", "headline": "LÍNEA BLANCA"},
    ),
    "exits": (
        {"kicker": "X AMARILLA", "headline": "SAL AL CIERRE"},
        {"kicker": "ESTRELLA ROJA", "headline": "SALIDA OBLIGATORIA"},
        {"kicker": "DIEZ VELAS", "headline": "SAL EN EQUILIBRIO"},
    ),
    "risk_slice": (
        {"kicker": "UNO POR CIENTO", "headline": "RIESGO POR JUGADA"},
        {"kicker": "TOPE DIARIO", "headline": "MÁXIMO TRES POR CIENTO"},
        {"kicker": "RETROCESO", "headline": "CARGA MÁS ABAJO"},
    ),
    "markets": (
        {"kicker": "SESIÓN NY", "headline": "US30 · NAS100 · SPX500"},
        {"kicker": "9:30 AM", "headline": "LEE EL MAPA PRIMERO"},
        {"kicker": "SIN IMPULSO", "headline": "ESPERA CONFIRMACIÓN"},
    ),
    "default": (
        {"kicker": "9:30 AM NY", "headline": "VOLATILIDAD REAL"},
        {"kicker": "SIN FOMO", "headline": "ESPERA CONFIRMACIÓN"},
        {"kicker": "PLAN > EMOCIÓN", "headline": "DISCIPLINA DIARIA"},
    ),
}

RISK_SENTENCE_ES = "Y la regla de oro: arriesga como máximo el uno por ciento por operación."
FALLBACK_PRE_ES = NARRATION_ES["arrows_colors"]
FALLBACK_POST_ES = (
    "A las nueve y treinta de Nueva York el ATM se arma y se deja. "
    "La equis amarilla marca salida al cierre de la vela y la estrella roja es salida obligatoria. "
    "Arriesga el uno por ciento por jugada. "
    "Ese plan se apoya en las herramientas de Vector Games y Crucial Markets."
)
FALLBACK_TOPICS = ("arrows_colors", "atm_exits_risk")
ROTATING_FALLBACK_PAIRS = (
    ("arrows_colors", "atm_open"),
    ("arrows_colors", "exits"),
    ("arrows_colors", "risk_slice"),
    ("atm_open", "exits"),
)
VIDEO_ID_RE = re.compile(r"(?:v=|/shorts/|youtu\.be/)([\w-]{11})")

VTT_TS_RE = re.compile(
    r"(?:(\d{2}):)?(\d{2}):(\d{2})[.,](\d{3})\s*-->\s*(?:(\d{2}):)?(\d{2}):(\d{2})[.,](\d{3})"
)
TAG_RE = re.compile(r"<[^>]+>")
CUE_WS_RE = re.compile(r"\s+")


def _which(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    local = Path.home() / ".local" / "bin" / name
    if local.exists():
        return str(local)
    return None


def ffmpeg_bin() -> str:
    return _which("ffmpeg") or "ffmpeg"


def ffprobe_bin() -> str:
    return _which("ffprobe") or "ffprobe"


def ytdlp_cmd() -> list[str] | None:
    """Resolve yt-dlp from the active interpreter first, then PATH, then python -m."""
    venv_bin = Path(sys.executable).resolve().parent / "yt-dlp"
    if venv_bin.exists() and os.access(venv_bin, os.X_OK):
        return [str(venv_bin)]
    found = shutil.which("yt-dlp")
    if found:
        return [found]
    try:
        import yt_dlp  # noqa: F401
    except Exception:
        return None
    return [sys.executable, "-m", "yt_dlp"]


def ytdlp_bin() -> str | None:
    cmd = ytdlp_cmd()
    if not cmd:
        return None
    return cmd[0] if len(cmd) == 1 else " ".join(cmd)


def _run(cmd: list[str], timeout: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, timeout=timeout, capture_output=True)


def _ts_to_seconds(h: str | None, m: str, s: str, ms: str) -> float:
    hours = int(h or 0)
    return hours * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def clean_cue_text(text: str) -> str:
    blob = TAG_RE.sub(" ", text or "")
    blob = blob.replace("&nbsp;", " ").replace("&amp;", "&")
    blob = CUE_WS_RE.sub(" ", blob).strip()
    return blob


def parse_vtt(text: str) -> list[dict]:
    cues: list[dict] = []
    raw = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\s*\n", raw)
    for block in blocks:
        lines = [ln.strip("\ufeff") for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue
        stamp_idx = next((i for i, ln in enumerate(lines) if "-->" in ln), -1)
        if stamp_idx < 0:
            continue
        match = VTT_TS_RE.search(lines[stamp_idx])
        if not match:
            continue
        start = _ts_to_seconds(match.group(1), match.group(2), match.group(3), match.group(4))
        end = _ts_to_seconds(match.group(5), match.group(6), match.group(7), match.group(8))
        body = clean_cue_text(" ".join(lines[stamp_idx + 1 :]))
        if not body or end <= start:
            continue
        if cues and cues[-1]["text"] == body and abs(cues[-1]["end"] - start) < 0.08:
            cues[-1]["end"] = max(cues[-1]["end"], end)
            continue
        cues.append({"start": start, "end": end, "text": body})
    return cues


def parse_srt(text: str) -> list[dict]:
    return parse_vtt(text)


def parse_json3(payload: str | dict | list) -> list[dict]:
    if isinstance(payload, (str, bytes)):
        data = json.loads(payload)
    else:
        data = payload
    events = []
    if isinstance(data, dict):
        events = data.get("events") or data.get("body") or []
    elif isinstance(data, list):
        events = data
    cues: list[dict] = []
    for event in events:
        if not isinstance(event, dict):
            continue
        start_ms = event.get("tStartMs")
        dur_ms = event.get("dDurationMs") or 0
        if start_ms is None:
            continue
        segs = event.get("segs") or []
        text = clean_cue_text("".join(str(seg.get("utf8") or "") for seg in segs if isinstance(seg, dict)))
        if not text or text == "\n":
            continue
        start = float(start_ms) / 1000.0
        end = start + max(float(dur_ms) / 1000.0, 0.12)
        cues.append({"start": start, "end": end, "text": text})
    cues.sort(key=lambda c: (c["start"], c["end"]))
    return cues


def load_transcript(path: Path | str) -> list[dict]:
    src = Path(path)
    raw = src.read_text(encoding="utf-8", errors="replace")
    suffix = src.suffix.lower()
    name = src.name.lower()
    if suffix == ".json3" or name.endswith(".json3") or raw.lstrip().startswith("{"):
        try:
            return parse_json3(raw)
        except json.JSONDecodeError:
            pass
    if suffix == ".srt" or "-->" in raw:
        return parse_vtt(raw)
    return parse_vtt(raw)


def transcript_duration(cues: list[dict], fallback: float = 0.0) -> float:
    if not cues:
        return float(fallback or 0.0)
    return max(float(fallback or 0.0), max(float(c["end"]) for c in cues))


def window_text(cues: list[dict], start: float, end: float) -> str:
    parts = []
    for cue in cues:
        if cue["end"] < start or cue["start"] > end:
            continue
        parts.append(cue["text"])
    return clean_cue_text(" ".join(parts))


def _keyword_hits(text: str, pairs: tuple[tuple[str, float], ...]) -> tuple[float, list[str]]:
    blob = f" {(text or '').lower()} "
    score = 0.0
    hits: list[str] = []
    for keyword, weight in pairs:
        needle = keyword.lower()
        if needle in blob:
            score += float(weight)
            hits.append(keyword)
    return score, hits


def score_text(text: str) -> dict:
    topic_scores: dict[str, float] = {}
    hits: dict[str, list[str]] = {}
    total = 0.0
    for topic, pairs in TOPIC_KEYWORDS.items():
        score, found = _keyword_hits(text, pairs)
        topic_scores[topic] = score
        hits[topic] = found
        total += score
    topic = detect_topic(text, topic_scores)
    return {
        "score": round(total, 3),
        "topic": topic,
        "topic_scores": topic_scores,
        "hits": hits,
        "text": text,
    }


def detect_topic(text: str, topic_scores: dict[str, float] | None = None) -> str:
    scores = topic_scores or score_text_only(text)
    ranked = sorted(
        ((scores.get(topic, 0.0), -TOPIC_PRIORITY.index(topic) if topic in TOPIC_PRIORITY else -99, topic)
         for topic in TOPIC_KEYWORDS),
        reverse=True,
    )
    best_score, _prio, best_topic = ranked[0]
    if best_score <= 0:
        return "default"
    return best_topic


def score_text_only(text: str) -> dict[str, float]:
    return {topic: _keyword_hits(text, pairs)[0] for topic, pairs in TOPIC_KEYWORDS.items()}


def score_window(cues: list[dict], start: float, end: float) -> dict:
    text = window_text(cues, start, end)
    scored = score_text(text)
    scored.update({"start": round(float(start), 3), "end": round(float(end), 3)})
    return scored


def candidate_windows(
    cues: list[dict],
    duration: float,
    window_s: float = WINDOW_TARGET_S,
) -> list[dict]:
    duration = float(duration or 0.0)
    window_s = min(WINDOW_MAX_S, max(WINDOW_MIN_S, float(window_s)))
    if duration < (EDGE_SKIP_S * 2 + window_s):
        return []
    lo = EDGE_SKIP_S
    hi = duration - EDGE_SKIP_S
    starts: set[float] = set()
    t = lo
    while t + window_s <= hi + 1e-6:
        starts.add(round(t, 3))
        t += 0.5
    for cue in cues:
        start = max(lo, float(cue["start"]) - 0.35)
        if start + window_s <= hi + 1e-6:
            starts.add(round(start, 3))
    windows = []
    for start in sorted(starts):
        end = start + window_s
        scored = score_window(cues, start, end)
        if scored["score"] >= MIN_WINDOW_SCORE:
            windows.append(scored)
    windows.sort(key=lambda w: (-w["score"], w["start"]))
    return windows


def _windows_apart(a: dict, b: dict, gap: float = WINDOW_GAP_S) -> bool:
    if a["end"] <= b["start"]:
        return (b["start"] - a["start"]) >= gap and b["start"] >= a["end"]
    if b["end"] <= a["start"]:
        return (a["start"] - b["start"]) >= gap and a["start"] >= b["end"]
    return False


def select_windows(
    cues: list[dict],
    duration: float,
    count: int = 2,
    window_s: float = WINDOW_TARGET_S,
) -> list[dict]:
    ranked = candidate_windows(cues, duration, window_s=window_s)
    picked: list[dict] = []
    for cand in ranked:
        if all(_windows_apart(cand, prev) for prev in picked):
            picked.append(cand)
        if len(picked) >= count:
            break
    picked.sort(key=lambda w: w["start"])
    return picked


def narration_for_topic(topic: str, lang: str = "es") -> str:
    if lang != "es":
        return NARRATION_ES.get(topic) or NARRATION_ES["default"]
    return NARRATION_ES.get(topic) or NARRATION_ES["default"]


SPANISH_TTS_X_RE = re.compile(
    r"(?<![A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9])X(?![A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9])"
)


def sanitize_spanish_tts(text: str) -> str:
    """Speak standalone X as 'equis' so Edge TTS does not read it as a Roman numeral."""
    return SPANISH_TTS_X_RE.sub("equis", text or "")


def video_id_from_url(url: str) -> str:
    match = VIDEO_ID_RE.search(url or "")
    return match.group(1) if match else ""


def fallback_teaching_script(scene: str | None = None, seed: str | None = None, lang: str = "es") -> dict:
    """Playbook narration used when live clip-sync cannot cut Coach Zuri windows."""
    scene_key = (scene or "").strip().lower()
    if lang != "es":
        return synced_body_script(["arrows_colors", "exits"], lang)
    if scene_key == "arrows" or not seed:
        pre = FALLBACK_PRE_ES
        post = FALLBACK_POST_ES
        topics = list(FALLBACK_TOPICS)
    else:
        digest = hashlib.sha256(f"vg-fallback:{seed}".encode("utf-8")).hexdigest()
        pair = ROTATING_FALLBACK_PAIRS[int(digest[:8], 16) % len(ROTATING_FALLBACK_PAIRS)]
        pre = narration_for_topic(pair[0], lang)
        post = narration_for_topic(pair[1], lang)
        if pair[0] == "arrows_colors":
            pre = FALLBACK_PRE_ES
        if pair[1] in {"atm_open", "exits", "risk_slice"}:
            post = f"{post} Ese plan se apoya en las herramientas de Vector Games y Crucial Markets."
        topics = list(pair)
    voice = f"{pre} {RISK_SENTENCE_ES} {post} Sin promesas mágicas: primero va la disciplina."
    return {
        "voice": voice,
        "pre": pre,
        "post": post,
        "badge": "CLASE DE HOY · COACH ZURI",
        "topics": topics,
        "topic": topics[0],
    }


def fallback_stat_cards(scene: str | None = None, seed: str | None = None, lang: str = "es") -> tuple[dict, ...]:
    script = fallback_teaching_script(scene, seed, lang)
    topics = list(script.get("topics") or ["arrows_colors", "atm_open"])
    if topics[0] == "arrows_colors":
        cards_a = STAT_CARDS_ES["arrows_colors"]
        second = topics[1] if len(topics) > 1 else "atm_open"
        cards_b = STAT_CARDS_ES.get(second) or STAT_CARDS_ES["atm_open"]
        if second == "atm_exits_risk":
            cards_b = (
                {"kicker": "APERTURA 9:30", "headline": "ATM: ARMA Y ESPERA"},
                {"kicker": "X AMARILLA", "headline": "SAL AL CIERRE"},
                {"kicker": "UNO POR CIENTO", "headline": "RIESGO POR JUGADA"},
            )
        return (dict(cards_a[0]), dict(cards_a[1]), dict(cards_b[0]))
    return stat_cards_for_topics(topics, lang)


def synced_body_script(topics: list[str], lang: str = "es") -> dict:
    first = topics[0] if topics else "default"
    second = topics[1] if len(topics) > 1 else first
    pre = narration_for_topic(first, lang)
    post = narration_for_topic(second, lang)
    if lang == "es":
        voice = f"{pre} {RISK_SENTENCE_ES} {post} Sin promesas mágicas: primero va la disciplina."
        badge = "CLASE DE HOY · COACH ZURI"
    else:
        voice = f"{pre} And the golden rule: risk at most one percent per trade. {post}"
        badge = "CLASS OF THE DAY · COACH ZURI"
    return {
        "voice": voice,
        "pre": pre,
        "post": post,
        "badge": badge,
        "topics": [first, second],
        "topic": first,
    }


def stat_cards_for_topics(topics: list[str], lang: str = "es") -> tuple[dict, ...]:
    first = topics[0] if topics else "default"
    second = topics[1] if len(topics) > 1 else first
    cards_a = STAT_CARDS_ES.get(first) or STAT_CARDS_ES["default"]
    cards_b = STAT_CARDS_ES.get(second) or STAT_CARDS_ES["default"]
    return (dict(cards_a[0]), dict(cards_a[1]), dict(cards_b[0]))


def empty_sync_meta(reason: str) -> dict:
    return {
        "enabled": False,
        "source_windows": [],
        "detected_topics": [],
        "synced_clips_used": [],
        "fallback_reason": reason,
    }


def tradingview_crop_box(width: int, height: int) -> tuple[int, int, int, int]:
    width = max(int(width), 2)
    height = max(int(height), 2)
    left = int(round(width * CROP_LEFT_FRAC))
    top = int(round(height * CROP_TOP_FRAC))
    right = int(round(width * CROP_RIGHT_FRAC))
    bottom = int(round(height * CROP_BOTTOM_FRAC))
    crop_w = max(2, width - left - right)
    crop_h = max(2, height - top - bottom)
    if crop_w % 2:
        crop_w -= 1
    if crop_h % 2:
        crop_h -= 1
    return left, top, crop_w, crop_h


def probe_video(path: Path) -> dict:
    proc = subprocess.run(
        [
            ffprobe_bin(), "-v", "error",
            "-show_entries", "stream=codec_type,width,height,duration",
            "-show_entries", "format=duration",
            "-of", "json", str(path),
        ],
        timeout=30, capture_output=True, text=True,
    )
    payload = json.loads(proc.stdout or "{}")
    streams = payload.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    fmt = payload.get("format") or {}
    return {
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "duration": float(video.get("duration") or fmt.get("duration") or 0),
    }


def clean_chart_clip(src: Path, dest: Path, duration: float | None = None) -> Path:
    info = probe_video(src)
    width, height = info["width"] or 1920, info["height"] or 1080
    left, top, crop_w, crop_h = tradingview_crop_box(width, height)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    vf = (
        f"crop={crop_w}:{crop_h}:{left}:{top},"
        f"scale={VW}:{CHART_OUT_H}:force_original_aspect_ratio=increase,"
        f"crop={VW}:{CHART_OUT_H},"
        f"eq=gamma=1.5:contrast=1.12:saturation=1.35,unsharp=5:5:1.0,"
        f"fps={FPS},setsar=1,format=yuv420p"
    )
    cmd = [
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src), "-an", "-vf", vf,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
        "-r", str(FPS), "-pix_fmt", "yuv420p",
    ]
    if duration:
        cmd.extend(["-t", f"{float(duration):.3f}"])
    cmd.append(str(dest))
    _run(cmd, timeout=120)
    if not dest.exists() or dest.stat().st_size < 1000:
        raise RuntimeError("cleaned chart clip was not written")
    return dest


def find_subtitle_file(folder: Path) -> Path | None:
    folder = Path(folder)
    preferred = []
    for path in sorted(folder.glob("*")):
        name = path.name.lower()
        if path.suffix.lower() in {".vtt", ".srt", ".json3"} or name.endswith(".json3"):
            preferred.append(path)
    english = [p for p in preferred if re.search(r"(^|[._-])en([._-]|$)", p.name.lower())]
    pool = english or preferred
    for ext in (".vtt", ".json3", ".srt"):
        for path in pool:
            if path.name.lower().endswith(ext) or path.suffix.lower() == ext:
                return path
    return pool[0] if pool else None


def fetch_transcript_api_cues(url: str) -> list[dict]:
    """Best-effort English captions via youtube_transcript_api when installed."""
    video_id = video_id_from_url(url)
    if not video_id:
        return []
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except Exception:
        return []
    rows = None
    try:
        api = YouTubeTranscriptApi()
        fetched = api.fetch(video_id, languages=["en", "en-US", "en-GB"])
        rows = []
        for item in fetched:
            if isinstance(item, dict):
                rows.append(item)
            else:
                rows.append({
                    "start": getattr(item, "start", 0.0),
                    "duration": getattr(item, "duration", 0.0),
                    "text": getattr(item, "text", ""),
                })
    except Exception:
        try:
            rows = YouTubeTranscriptApi.get_transcript(video_id, languages=["en", "en-US", "en-GB"])
        except Exception:
            return []
    cues: list[dict] = []
    for row in rows or []:
        text = clean_cue_text(str(row.get("text") or ""))
        if not text:
            continue
        start = float(row.get("start") or 0.0)
        end = start + max(float(row.get("duration") or 0.0), 0.12)
        cues.append({"start": start, "end": end, "text": text})
    return cues


def fetch_subtitles(
    url: str,
    work: Path,
    extra_args: list[str] | None = None,
    timeout: int = 90,
) -> Path | None:
    cmd_prefix = ytdlp_cmd()
    if not cmd_prefix or not url:
        return None
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    outtmpl = str(work / "subs.%(ext)s")
    cmd = [
        *cmd_prefix, "--skip-download",
        "--write-auto-subs", "--write-subs",
        "--sub-langs", "en.*,en",
        "--sub-format", "vtt/json3/srv3/best",
        "--no-playlist",
        *(extra_args or []),
        "-o", outtmpl,
        url,
    ]
    proc = subprocess.run(cmd, timeout=timeout, capture_output=True, text=True)
    found = find_subtitle_file(work)
    if found:
        return found
    if proc.returncode != 0:
        return None
    return None


def download_section(
    url: str,
    start: float,
    end: float,
    dest: Path,
    extra_args: list[str] | None = None,
    timeout: int = 180,
) -> Path:
    cmd_prefix = ytdlp_cmd()
    if not cmd_prefix:
        raise RuntimeError("yt-dlp is not installed")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    section = f"*{max(0.0, start):.3f}-{max(start + 0.4, end):.3f}"
    cmd = [
        *cmd_prefix, "-f", "270/232/bestvideo[protocol=m3u8_native][height<=1080]/bv*[height<=1080]+ba/b[height<=1080]/b",
        "--merge-output-format", "mp4",
        "--download-sections", section,
        "--force-keyframes-at-cuts",
        "--no-playlist",
        *(extra_args or []),
        "-o", str(dest),
        url,
    ]
    proc = subprocess.run(cmd, timeout=timeout, capture_output=True, text=True)
    if dest.exists() and dest.stat().st_size > 1000:
        return dest
    matches = sorted(dest.parent.glob(dest.stem + ".*"))
    video = next((p for p in matches if p.suffix.lower() in {".mp4", ".mkv", ".webm"}), None)
    if video and video.stat().st_size > 1000:
        if video != dest:
            video.replace(dest)
        return dest
    err = (proc.stderr or proc.stdout or "")[-400:]
    raise RuntimeError(f"section download failed: {err}")


def cut_local_section(src: Path, start: float, end: float, dest: Path) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    duration = max(0.4, float(end) - float(start))
    _run([
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{float(start):.3f}", "-t", f"{duration:.3f}",
        "-i", str(src), "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
        "-pix_fmt", "yuv420p", str(dest),
    ], timeout=90)
    return dest


def prepare_clip_sync(
    video_url: str = "",
    work: Path | None = None,
    extra_ytdlp_args: list[str] | None = None,
    transcript_path: Path | str | None = None,
    source_video: Path | str | None = None,
    allow_network: bool = True,
    duration: float | None = None,
) -> dict:
    """Return synced chart clips + Spanish copy, or a fallback payload."""
    work = Path(work or Path.cwd() / "clip_sync_work")
    work.mkdir(parents=True, exist_ok=True)
    meta = empty_sync_meta("not attempted")
    env_transcript = (os.environ.get("CLIP_SYNC_TRANSCRIPT") or "").strip()
    env_source = (os.environ.get("CLIP_SYNC_SOURCE") or "").strip()
    transcript_path = Path(transcript_path) if transcript_path else (Path(env_transcript) if env_transcript else None)
    source_video = Path(source_video) if source_video else (Path(env_source) if env_source else None)

    cues: list[dict] = []
    try:
        if transcript_path and Path(transcript_path).exists():
            cues = load_transcript(transcript_path)
        elif allow_network and video_url:
            try:
                cues = fetch_transcript_api_cues(video_url)
            except Exception:
                cues = []
            if not cues:
                sub_path = fetch_subtitles(video_url, work / "subs", extra_args=extra_ytdlp_args)
                if sub_path:
                    cues = load_transcript(sub_path)
            if not cues:
                try:
                    import whisper_transcript as wt
                    cues, path = wt.load_class_cues(
                        video_url,
                        work / "whisper",
                        allow_cache=True,
                        caption_fn=lambda *_a, **_k: [],
                    )
                    if cues:
                        meta["transcript_path"] = path
                except Exception:
                    cues = []
        if not cues:
            meta["fallback_reason"] = "no subtitles"
            return {**meta, "clips": [], "script": None, "stat_cards": None}
    except Exception as e:
        meta["fallback_reason"] = f"subtitle parse failed: {e}"
        return {**meta, "clips": [], "script": None, "stat_cards": None}

    probed = 0.0
    if source_video and Path(source_video).exists():
        try:
            probed = probe_video(Path(source_video))["duration"]
        except Exception:
            probed = 0.0
    total = float(duration or 0.0) or probed or transcript_duration(cues)
    windows = select_windows(cues, total)
    if len(windows) < 2:
        meta["fallback_reason"] = "no high-scoring Vector Games windows"
        meta["source_windows"] = windows
        meta["detected_topics"] = [w.get("topic") for w in windows]
        return {**meta, "clips": [], "script": None, "stat_cards": None}

    topics = [w["topic"] for w in windows]
    script = synced_body_script(topics, "es")
    cards = stat_cards_for_topics(topics, "es")
    clips: list[Path] = []
    try:
        for i, window in enumerate(windows):
            raw = work / f"sync_raw_{i}.mp4"
            clean = work / f"sync_chart_{i}.mp4"
            if source_video and Path(source_video).exists():
                cut_local_section(Path(source_video), window["start"], window["end"], raw)
            elif allow_network and video_url:
                try:
                    download_section(
                        video_url, window["start"], window["end"], raw,
                        extra_args=extra_ytdlp_args,
                    )
                except Exception:
                    if source_video and Path(source_video).exists():
                        cut_local_section(Path(source_video), window["start"], window["end"], raw)
                    else:
                        raise
            else:
                raise RuntimeError("offline and no local source video")
            clean_chart_clip(raw, clean, duration=window["end"] - window["start"])
            clips.append(clean)
    except Exception as e:
        meta.update({
            "enabled": False,
            "source_windows": [
                {"start": w["start"], "end": w["end"], "score": w["score"], "topic": w["topic"]}
                for w in windows
            ],
            "detected_topics": topics,
            "synced_clips_used": [],
            "fallback_reason": f"clip download failed: {e}",
        })
        return {**meta, "clips": [], "script": None, "stat_cards": None}

    payload = {
        "enabled": True,
        "source_windows": [
            {
                "start": w["start"],
                "end": w["end"],
                "score": w["score"],
                "topic": w["topic"],
                "hits": w.get("hits") or {},
            }
            for w in windows
        ],
        "detected_topics": topics,
        "synced_clips_used": [p.name for p in clips],
        "fallback_reason": "",
        "clips": clips,
        "script": script,
        "stat_cards": cards,
    }
    return payload
