#!/usr/bin/env python3
"""
Coach Zuri branded Shorts engine for Mercado 930 / Vector Games.

Every Short is a 3-scene 1080×1920 package:
  1. Character hook intro (Spanish talking clip when Muse assets exist)
  2. Main body (clip-synced Coach Zuri chart windows when subtitles exist,
     otherwise moving-chart B-roll; full source clip when --mode clip works)
  3. Character CTA outro (Spanish talking clip when Muse assets exist)

Usage:
  python3 automation/shorts_engine.py --mode auto --dry-run --lang es
  python3 -m automation.shorts_engine --lang es --dry-run
  python3 automation/shorts_engine.py --mode auto --scheduled
  python3 automation/shorts_engine.py --lang es --dry-run --no-talking-character
  python3 automation/shorts_engine.py --lang es --dry-run --character-scene office
  python3 automation/shorts_engine.py --lang es --dry-run --character-scene arrows --hook-variant arrows
"""
from __future__ import annotations

import argparse
import array
import asyncio
import datetime as dt
import hashlib
import html
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import wave
import xml.etree.ElementTree as ET
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageStat

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from brand import (  # noqa: E402
    CALC_EN,
    CALC_ES,
    CRUCIAL,
    DISCLAIMER_EN,
    DISCLAIMER_ES,
    SITE_EN,
    SITE_ES,
    TELEGRAM,
    TELEGRAM_URL,
    WHOP,
    YOUTUBE,
)
import clip_sync  # noqa: E402
import speaking_hooks as sh  # noqa: E402

ET_TZ = ZoneInfo("America/New_York")
AST_TZ = ZoneInfo("America/Puerto_Rico")
VW, VH = 1080, 1920
FPS = 30
OUT_DIR = REPO / "output" / "shorts"
WORK_DIR = HERE / "work"
SOURCES_PATH = HERE / "sources.json"
ASSETS_DIR = HERE / "assets"
CHAR_DIR = ASSETS_DIR / "character"
CHAR_VIDEO_DIR = ASSETS_DIR / "character_video"
BROLL_DIR = ASSETS_DIR / "broll"
FONT_PATH = ASSETS_DIR / "fonts" / "ArchivoBlack-Regular.ttf"
MAKE_AUDIO = ASSETS_DIR / "make_audio.py"
AUDIO_DIR = ASSETS_DIR / "audio"
BROLL_NAMES = tuple(f"chart_{i:02d}.mp4" for i in range(1, 7))
BEAT_NAMES = tuple(f"beat_{i:02d}.mp3" for i in range(1, 5))
TALK_HOOK_ES = "talk_hook_es.mp4"
TALK_RISK_ES = "talk_risk_es.mp4"
TALK_OUTRO_ES = "talk_outro_es.mp4"
TALK_HOOK_OFFICE_ES = "talk_hook_office_es.mp4"
TALK_RISK_OFFICE_ES = "talk_risk_office_es.mp4"
TALK_OUTRO_OFFICE_ES = "talk_outro_office_es.mp4"
TALK_HOOK_LEVELS_ES = "talk_hook_levels_es.mp4"
TALK_HOOK_ARROWS_ES = "talk_hook_arrows_es.mp4"
TALK_OUTRO_TOOLS_ES = "talk_outro_tools_es.mp4"
LOOP_HOOK = "loop_hook.mp4"
LOOP_ANALYTICAL = "loop_analytical.mp4"
LOOP_OFFICE_FOCUS = "loop_office_focus.mp4"
BROLL_DESK = "broll_desk.mp4"
BROLL_WATCH = "broll_watch.mp4"
BROLL_MANHATTAN = "broll_manhattan.mp4"
TALK_ES_NAMES = (TALK_HOOK_ES, TALK_RISK_ES, TALK_OUTRO_ES)
TALK_OFFICE_ES_NAMES = (TALK_HOOK_OFFICE_ES, TALK_RISK_OFFICE_ES, TALK_OUTRO_OFFICE_ES)
TALK_LEVELS_ES_NAMES = (TALK_HOOK_LEVELS_ES, TALK_RISK_OFFICE_ES, TALK_OUTRO_OFFICE_ES)
TALK_ARROWS_ES_NAMES = (TALK_HOOK_ARROWS_ES, TALK_RISK_OFFICE_ES, TALK_OUTRO_TOOLS_ES)
LOOP_NAMES = (LOOP_HOOK, LOOP_ANALYTICAL)
BROLL_CUTAWAY_NAMES = (BROLL_DESK, BROLL_WATCH, BROLL_MANHATTAN)
BURNED_IN_CAPTION_CLIPS = frozenset({TALK_HOOK_ARROWS_ES, TALK_OUTRO_TOOLS_ES})
BODY_RISK_SENTENCE_ES = "Y la regla de oro: arriesga como máximo el uno por ciento por operación."
BODY_RISK_SENTENCE_EN = "And the golden rule: risk at most one percent per trade."
TALK_CTA_INDEX_ES = 1
POST_CUT_LEAD_S = 0.08
CHARACTER_SCENES = ("studio", "office", "levels", "arrows")
TALKING_SCENES = {
    "studio": {
        "hook": TALK_HOOK_ES,
        "risk": TALK_RISK_ES,
        "outro": TALK_OUTRO_ES,
        "hook_voice": "No operes la apertura de las nueve y media sin marcar esto primero.",
        "risk_voice": "Máximo uno por ciento de riesgo. Sin excepciones.",
        "outro_voice": "Disciplina primero. El dinero llega después. Entra al link en el perfil.",
        "intro": {
            "lines": [
                [{"t": "NO OPERES"}],
                [{"t": "LAS 9:30"}],
                [{"t": "SIN MARCAR ESTO", "hl": True}],
            ],
            "voice_text": "No operes las nueve y treinta sin marcar esto.",
            "font_size": 96,
        },
        "mid": ["MÁXIMO 1%", "DE RIESGO"],
        "outro_copy": {
            "catchphrase": [],
            "cta": "LINK EN EL PERFIL",
            "subline": ["En el link en el perfil"],
            "voice_text": "Disciplina primero. El dinero llega después. Entra al link en el perfil.",
            "cta_index": 1,
        },
    },
    "office": {
        "hook": TALK_HOOK_OFFICE_ES,
        "risk": TALK_RISK_OFFICE_ES,
        "outro": TALK_OUTRO_OFFICE_ES,
        "hook_voice": "El noventa por ciento quema su cuenta en los primeros quince minutos.",
        "risk_voice": "Un buen trader protege su capital primero y busca ganancias después.",
        "outro_voice": "Guarda este video y usa la calculadora gratis en el link en el perfil.",
        "intro": {
            "lines": [
                [{"t": "EL 90% QUEMA SU CUENTA"}],
                [{"t": "EN 15 MINUTOS", "hl": True}],
            ],
            "voice_text": "El noventa por ciento quema su cuenta en los primeros quince minutos.",
            "font_size": 72,
        },
        "mid": ["PROTEGE TU CAPITAL", "PRIMERO"],
        "outro_copy": {
            "catchphrase": [],
            "cta": "USA LA CALCULADORA GRATIS",
            "subline": ["En el link en el perfil"],
            "voice_text": "Guarda este video y usa la calculadora gratis en el link en el perfil.",
            "cta_index": 2,
        },
    },
    "levels": {
        "hook": TALK_HOOK_LEVELS_ES,
        "risk": TALK_RISK_OFFICE_ES,
        "outro": TALK_OUTRO_OFFICE_ES,
        "hook_voice": (
            "Antes de que abra Nueva York a las nueve y treinta, "
            "marca estos niveles o el mercado te va a sacar."
        ),
        "risk_voice": "Un buen trader protege su capital primero y busca ganancias después.",
        "outro_voice": "Guarda este video y usa la calculadora gratis en el link en el perfil.",
        "intro": {
            "lines": [
                [{"t": "MARCA ESTOS NIVELES"}],
                [{"t": "ANTES DE LAS 9:30", "hl": True}],
            ],
            "voice_text": (
                "Antes de que abra Nueva York a las nueve y treinta, "
                "marca estos niveles o el mercado te va a sacar."
            ),
            "font_size": 78,
        },
        "mid": ["PROTEGE TU CAPITAL", "PRIMERO"],
        "outro_copy": {
            "catchphrase": [],
            "cta": "USA LA CALCULADORA GRATIS",
            "subline": ["En el link en el perfil"],
            "voice_text": "Guarda este video y usa la calculadora gratis en el link en el perfil.",
            "cta_index": 2,
        },
    },
    "arrows": {
        "hook": TALK_HOOK_ARROWS_ES,
        "risk": TALK_RISK_OFFICE_ES,
        "outro": TALK_OUTRO_TOOLS_ES,
        "hook_voice": (
            "Si no esperas el cierre de la vela, esa flecha te saca. "
            "Así se leen los colores en Vector Games."
        ),
        "risk_voice": "Un buen trader protege su capital primero y busca ganancias después.",
        "outro_voice": (
            "Guarda este video y entra al link en el perfil para probar la calculadora gratis "
            "y ver las herramientas que usamos cada mañana."
        ),
        "intro": {
            "lines": [
                [{"t": "ESPERA EL CIERRE"}],
                [{"t": "DE LA VELA", "hl": True}],
            ],
            "voice_text": (
                "Si no esperas el cierre de la vela, esa flecha te saca. "
                "Así se leen los colores en Vector Games."
            ),
            "font_size": 78,
        },
        "mid": ["PROTEGE TU CAPITAL", "PRIMERO"],
        "outro_copy": {
            "catchphrase": [],
            "cta": "USA LA CALCULADORA GRATIS",
            "subline": ["En el link en el perfil"],
            "voice_text": (
                "Guarda este video y entra al link en el perfil para probar la calculadora gratis "
                "y ver las herramientas que usamos cada mañana."
            ),
            "cta_index": 2,
        },
        "burned_in_hook": True,
        "burned_in_outro": True,
    },
}
THEME_NAMES = ("gold", "emerald", "amber")
CHART_FG_Y = 500
ANIM_S = 0.20
CHAR_CUT_MIN = 2.6
CHAR_CUT_MAX = 3.0
CHART_CUT_MIN = 3.0
CHART_CUT_MAX = 3.8
CHAR_ZOOM_SUPER = 4
CHART_ZOOM_SUPER = 3
CHART_ZOOM_END = 1.05
INTRO_LEAD_S = 0.12
BODY_LEAD_S = 0.25
OUTRO_LEAD_S = 0.12
INTRO_PAD_S = 0.25
BODY_PAD_S = 0.30
OUTRO_PAD_S = 0.40
HOOK_PAUSE_S = 0.18
STAT_CARD_HOLD_S = 2.40
STAT_CARD_POP_S = 0.20
STAT_CARD_Y = 668
CHART_RIM_PX = 2
CHART_CROP_LEFT = 54
CHART_CROP_TOP = 36
SPLIT_CHART_CROP_TOP = 52
SPLIT_CHART_CROP_RIGHT = 56
SPLIT_TOP_H = 920
SPLIT_DIVIDER_H = 4
SPLIT_BOTTOM_Y = 924
SPLIT_BOTTOM_H = 996
SPLIT_CHAR_CROP_Y = 48
SPLIT_KARAOKE_Y = 1656
BROLL_CUT_S = 2.70
BROLL_PRE_START_S = 4.50
BROLL_POST_START_S = 20.50
TALK_CTA_Y = 1368
VO_FADE_IN_S = 0.025
VO_FADE_OUT_S = 0.035
FOOTER_SIZE = 42
FOOTER_Y = 1768
FOOTER_TOP_Y = 86
OUTRO_VOICE_MAX_S = 7.5
OUTRO_MAX_TEMPO = 1.0
MUSIC_BELOW_VOICE_DB = 20.5
YT_TOKEN_URL = "https://oauth2.googleapis.com/token"
YT_UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
YT_THUMBNAIL_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
YT_COMMENT_URL = "https://www.googleapis.com/youtube/v3/commentThreads?part=snippet"
CALC_ES_FIRST_COMMENT = (
    "https://andygold777.github.io/mercado930/es/calculadora/"
    "?utm_source=youtube&utm_medium=first_comment&utm_campaign=daily_short"
)
CALC_EN_FIRST_COMMENT = (
    "https://andygold777.github.io/mercado930/calculator/"
    "?utm_source=youtube&utm_medium=first_comment&utm_campaign=daily_short"
)
RSS_FEED = "https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
OEMBED_URL = "https://www.youtube.com/oembed?url={url}&format=json"
UA = "Mozilla/5.0 (compatible; mercado930-shorts/2.0)"
CHANNEL_ID_RE = re.compile(r"(?:channelId|externalId)\"?\s*[:=]\s*\"(UC[\w-]{22})\"")
CHANNEL_ID_RE_ALT = re.compile(r"youtube\.com/channel/(UC[\w-]{22})")
VIDEO_ID_RE = re.compile(r"(?:v=|/shorts/|youtu\.be/)([\w-]{11})")
VOICE_ES_DEFAULT = "es-MX-JorgeNeural"
VOICE_ES_FALLBACKS = ("es-US-AlonsoNeural", "es-ES-AlvaroNeural")
VOICE_EN_DEFAULT = "en-US-AndrewNeural"
VOICE_EN_FALLBACKS = ("en-US-GuyNeural",)
RATE_ES = "+12%"
RATE_EN = "+8%"
YTDLP_PLAYER_CLIENTS = "youtube:player_client=android,ios,tv,tv_embedded"
YELLOW_RGB = (255, 214, 0)
GOLD_BAR = "0xFFC83D"
THEMES = {
    "gold": {
        "name": "gold",
        "accent": (255, 214, 0),
        "accent_hex": "0xFFC83D",
        "pill_outline": (255, 200, 61, 255),
        "intro_pose": "alert.png",
    },
    "emerald": {
        "name": "emerald",
        "accent": (46, 204, 143),
        "accent_hex": "0x2ECC8F",
        "pill_outline": (46, 204, 143, 255),
        "intro_pose": "analytical.png",
    },
    "amber": {
        "name": "amber",
        "accent": (255, 176, 32),
        "accent_hex": "0xFFB020",
        "pill_outline": (255, 176, 32, 255),
        "intro_pose": "confident.png",
    },
}
CTA_VARIANTS = {
    "es": (
        {
            "cta": 'COMENTA "SETUP"',
            "subline": ["te paso la guía de las 9:30", "y las herramientas"],
            "voice_text": (
                "Disciplina primero. El dinero llega después. "
                "Comenta SETUP y te paso la guía de las nueve y treinta y las herramientas."
            ),
        },
        {
            "cta": "LINK EN EL PERFIL",
            "subline": ["guía gratis de apertura NY", "y herramientas"],
            "voice_text": (
                "Disciplina primero. El dinero llega después. "
                "Entra al link en el perfil: guía gratis de apertura NY y herramientas."
            ),
        },
        {
            "cta": "GUARDA ESTE VIDEO",
            "subline": ["y entra al link en el perfil", "para empezar hoy"],
            "voice_text": (
                "Disciplina primero. El dinero llega después. "
                "Guarda este video y entra al link en el perfil para empezar hoy."
            ),
        },
    ),
    "en": (
        {
            "cta": 'COMMENT "SETUP"',
            "subline": ["I'll send the 9:30 guide", "and the tools"],
            "voice_text": (
                "Discipline first. The money follows. "
                "Comment SETUP and I will send the nine thirty guide and the tools."
            ),
        },
        {
            "cta": "LINK IN BIO",
            "subline": ["free NY open guide", "and the tools"],
            "voice_text": (
                "Discipline first. The money follows. "
                "Open the link in bio for the free NY open guide and the tools."
            ),
        },
        {
            "cta": "SAVE THIS VIDEO",
            "subline": ["and open the link in bio", "to start today"],
            "voice_text": (
                "Discipline first. The money follows. "
                "Save this video and open the link in bio to start today."
            ),
        },
    ),
}
STAT_CARDS = {
    "es": (
        {"kicker": "9:30 AM NY", "headline": "VOLATILIDAD REAL"},
        {"kicker": "SIN FOMO", "headline": "ESPERA CONFIRMACIÓN"},
        {"kicker": "PLAN > EMOCIÓN", "headline": "DISCIPLINA DIARIA"},
    ),
    "en": (
        {"kicker": "9:30 AM NY", "headline": "REAL VOLATILITY"},
        {"kicker": "NO FOMO", "headline": "WAIT FOR CONFIRMATION"},
        {"kicker": "PLAN > EMOTION", "headline": "DAILY DISCIPLINE"},
    ),
}
BANNED_COPY_RE = re.compile(
    r"gremio|guild(?:\s*hall)?|quest(?:\s*log)?|\braid\b",
    re.IGNORECASE,
)
ENGLISH_LEAK_RE = re.compile(
    r"\b("
    r"brutal truth|blowing trading accounts|why you keep|"
    r"the brutal|trading accounts|keep blowing|"
    r"hands-free|power-up|boss fight|quest log|"
    r"not financial advice|link in bio"
    r")\b",
    re.IGNORECASE,
)
ENGLISH_STOP_RE = re.compile(
    r"\b(the|why|you|your|about|this|that|with|from|have|keep|what|when|"
    r"which|their|there|would|could|should|because|into|over|after)\b",
    re.IGNORECASE,
)
NS = {
    "a": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}

FOOTER_ES = "Link en el perfil · No es asesoría financiera"
FOOTER_EN = "Link in bio · Not financial advice"
DISCLAIMER_SHORT_ES = "No es asesoría financiera"
DISCLAIMER_SHORT_EN = "Not financial advice"


def log(msg: str) -> None:
    print(f"[shorts_engine] {msg}", file=sys.stderr)


def load_sources(path: Path | None = None) -> dict:
    path = Path(path or SOURCES_PATH)
    data = json.loads(path.read_text(encoding="utf-8"))
    data.setdefault("channel_url", YOUTUBE)
    data.setdefault("clip_duration_min", 25)
    data.setdefault("clip_duration_max", 35)
    data.setdefault("clip_duration_default", 30)
    data.setdefault("faceless_duration_min", 22)
    data.setdefault("faceless_duration_max", 30)
    data.setdefault("manual_video_urls", [])
    data.setdefault("voice_es", VOICE_ES_DEFAULT)
    data.setdefault("voice_en", VOICE_EN_DEFAULT)
    data.setdefault("voice_es_fallbacks", list(VOICE_ES_FALLBACKS))
    data.setdefault("voice_en_fallbacks", list(VOICE_EN_FALLBACKS))
    return data


def which(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    local = Path.home() / ".local" / "bin" / name
    if local.exists():
        return str(local)
    return None


def run(cmd: list[str], timeout: int = 180, check: bool = True) -> subprocess.CompletedProcess:
    log(" ".join(str(c) for c in cmd[:8]) + (" …" if len(cmd) > 8 else ""))
    return subprocess.run(cmd, check=check, timeout=timeout, capture_output=True)


def ffmpeg_bin() -> str:
    return which("ffmpeg") or "ffmpeg"


def ffprobe_bin() -> str:
    return which("ffprobe") or "ffprobe"


def ffprobe_info(path: Path) -> dict:
    proc = run([
        ffprobe_bin(), "-v", "error",
        "-show_entries", "stream=index,codec_type,codec_name,width,height,avg_frame_rate,r_frame_rate,duration",
        "-show_entries", "format=duration",
        "-of", "json", str(path),
    ], timeout=30)
    payload = json.loads(proc.stdout.decode("utf-8") or "{}")
    streams = payload.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), streams[0] if streams else {})
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    fmt = payload.get("format") or {}
    duration = video.get("duration") or audio.get("duration") or fmt.get("duration") or 0
    rate = video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1"
    fps = 0.0
    if isinstance(rate, str) and "/" in rate:
        num, den = rate.split("/", 1)
        den_f = float(den or 0)
        fps = float(num) / den_f if den_f else 0.0
    elif rate:
        fps = float(rate)
    has_video = video.get("codec_type") == "video"
    return {
        "width": int(video.get("width") or 0) if has_video else 0,
        "height": int(video.get("height") or 0) if has_video else 0,
        "duration": float(duration or 0),
        "codec": (video.get("codec_name") or "") if has_video else "",
        "audio_codec": audio.get("codec_name") or "",
        "fps": fps,
    }


def scheduled_window_ok(now: dt.datetime) -> bool:
    # Daily Shorts window: 11:50 AM–11:59 PM America/Puerto_Rico, Monday–Sunday.
    # The wide afternoon/evening range absorbs GitHub Actions cron delays of several hours.
    if now.tzinfo is None:
        now = now.replace(tzinfo=AST_TZ)
    else:
        now = now.astimezone(AST_TZ)
    minutes = now.hour * 60 + now.minute
    start = 11 * 60 + 50  # 11:50 AM AST
    end = 23 * 60 + 59  # 11:59 PM AST
    return start <= minutes <= end


def http_get(url: str, timeout: int = 25) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def video_id_from_url(url: str) -> str:
    m = VIDEO_ID_RE.search(url or "")
    return m.group(1) if m else ""


def watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def brand_font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_PATH), size)


def footer_text(lang: str) -> str:
    return FOOTER_ES if lang == "es" else FOOTER_EN


def voice_rate(lang: str) -> str:
    return RATE_ES if lang == "es" else RATE_EN


def ny_badge_text(lang: str) -> str:
    return "APERTURA NY · 9:30 AM" if lang == "es" else "NY OPEN · 9:30 AM"


def character_video_path(name: str, directory: Path | None = None) -> Path:
    return Path(directory or CHAR_VIDEO_DIR) / name


def _clip_ready(path: Path, min_size: int = 1000) -> bool:
    return path.exists() and path.stat().st_size >= min_size


def talking_scene_ready(scene: str, directory: Path | None = None) -> bool:
    spec = TALKING_SCENES.get(scene) or {}
    folder = Path(directory or CHAR_VIDEO_DIR)
    names = (spec.get("hook"), spec.get("risk"), spec.get("outro"))
    return bool(spec) and all(_clip_ready(folder / name) for name in names if name)


def available_talking_scenes(directory: Path | None = None) -> list[str]:
    return [scene for scene in CHARACTER_SCENES if talking_scene_ready(scene, directory)]


def talking_clips_ready(directory: Path | None = None) -> bool:
    return bool(available_talking_scenes(directory))


def resolve_character_scene(
    seed: str | None = None,
    override: str | None = None,
    directory: Path | None = None,
    hook_variant: str | None = None,
) -> str:
    ready = available_talking_scenes(directory)
    key = (override or "").strip().lower()
    if key in ready:
        return key
    hook = (hook_variant or "").strip().lower()
    if hook in ready:
        return hook
    if not ready:
        return "studio"
    return ready[_seed_index(seed, len(ready), salt="character-scene")]


def split_screen_ready(directory: Path | None = None) -> bool:
    return _clip_ready(character_video_path(LOOP_OFFICE_FOCUS, directory))


def broll_cutaways_ready(directory: Path | None = None) -> bool:
    folder = Path(directory or CHAR_VIDEO_DIR)
    return all(_clip_ready(folder / name) for name in BROLL_CUTAWAY_NAMES)


def pick_broll_cutaways(seed: str | None = None, directory: Path | None = None) -> list[Path]:
    folder = Path(directory or CHAR_VIDEO_DIR)
    pool: list[Path] = []
    hf_dir = ASSETS_DIR / "broll_higgsfield"
    if directory is None and hf_dir.exists():
        pool.extend([p for p in sorted(hf_dir.glob("hf_*.mp4")) if _clip_ready(p)])
    pool.extend([folder / name for name in BROLL_CUTAWAY_NAMES if _clip_ready(folder / name)])
    if len(pool) < 2:
        return pool
    start = _seed_index(seed, len(pool), salt="broll-cutaway")
    return [pool[start], pool[(start + 1) % len(pool)]]


def _clamp_cutaway(start: float, duration: float, lo: float, hi: float) -> tuple[float, float] | None:
    lo = max(0.0, float(lo))
    hi = max(lo, float(hi))
    start = max(lo, float(start))
    end = min(hi, start + float(duration))
    if end - start < 2.50:
        start = max(lo, end - 2.50)
        end = min(hi, start + float(duration))
    if end - start < 2.45:
        return None
    if end - start > 3.00:
        end = start + 3.00
    return fr30(start), fr30(min(end, hi))


def broll_cutaway_windows(pre_d: float, char_end: float, body_d: float) -> list[tuple[float, float]]:
    windows: list[tuple[float, float]] = []
    pre = _clamp_cutaway(BROLL_PRE_START_S, BROLL_CUT_S, 0.35, float(pre_d) - 0.22)
    post = _clamp_cutaway(BROLL_POST_START_S, BROLL_CUT_S, float(char_end) + 0.22, float(body_d) - 0.18)
    if pre:
        windows.append(pre)
    if post:
        windows.append(post)
    return windows


def talking_scene_spec(scene: str | None = None) -> dict:
    key = (scene or "studio").strip().lower()
    return TALKING_SCENES.get(key) or TALKING_SCENES["studio"]


def clip_has_burned_in_captions(name: str | None) -> bool:
    return Path(name or "").name in BURNED_IN_CAPTION_CLIPS


def scene_has_burned_in_hook(scene: str | None) -> bool:
    spec = talking_scene_spec(scene)
    return bool(spec.get("burned_in_hook")) or clip_has_burned_in_captions(spec.get("hook"))


def scene_has_burned_in_outro(scene: str | None) -> bool:
    spec = talking_scene_spec(scene)
    return bool(spec.get("burned_in_outro")) or clip_has_burned_in_captions(spec.get("outro"))


def loop_clips_ready(directory: Path | None = None) -> bool:
    folder = Path(directory or CHAR_VIDEO_DIR)
    return all(_clip_ready(folder / name) for name in LOOP_NAMES)


def resolve_character_mode(lang: str, talking_character: bool = True, directory: Path | None = None) -> str:
    """Return talking (ES Muse speech), animated (muted loops), or png fallback."""
    if not talking_character:
        return "png"
    if lang == "es" and talking_clips_ready(directory):
        return "talking"
    if loop_clips_ready(directory):
        return "animated"
    return "png"


def split_body_voice(voice: str, lang: str) -> tuple[str, str]:
    """Split body narration on the risk-rule sentence so the talking cut can own it."""
    text = (voice or "").strip()
    needle = BODY_RISK_SENTENCE_ES if lang == "es" else BODY_RISK_SENTENCE_EN
    if needle in text:
        pre, post = text.split(needle, 1)
        return pre.strip(), post.strip()
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text) if p.strip()]
    if len(parts) < 2:
        return text, ""
    mid = max(1, len(parts) // 2)
    return " ".join(parts[:mid]).strip(), " ".join(parts[mid:]).strip()


def pick_chart_cut_count(total: float, preferred: int) -> int:
    total = max(float(total), 0.4)
    preferred = max(1, int(preferred))
    best_n = preferred
    best_score = 1e9
    for n in range(1, 7):
        each = total / n
        in_band = (CHART_CUT_MIN - 0.05) <= each <= (CHART_CUT_MAX + 0.05)
        score = abs(each - 3.4) + (0.0 if in_band else 4.0) + 0.15 * abs(n - preferred)
        if score < best_score:
            best_score = score
            best_n = n
    return best_n


def list_broll_clips(directory: Path | None = None) -> list[Path]:
    folder = Path(directory or BROLL_DIR)
    clips = [folder / name for name in BROLL_NAMES]
    missing = [p.name for p in clips if not p.exists() or p.stat().st_size < 1000]
    if missing:
        raise RuntimeError(f"missing moving-chart B-roll: {', '.join(missing)}")
    return clips


def daily_seed(meta: dict | None = None, now: dt.datetime | None = None) -> str:
    stamp = (now or dt.datetime.now(ET_TZ)).strftime("%Y-%m-%d")
    video_id = str((meta or {}).get("video_id") or "").strip()
    return f"{stamp}:{video_id}" if video_id else stamp


def _seed_index(seed: str | None, modulo: int, salt: str = "") -> int:
    if seed is None:
        seed = dt.datetime.now(ET_TZ).strftime("%Y-%m-%d")
    digest = hashlib.sha256(f"{salt}:{seed}".encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % max(int(modulo), 1)


def resolve_theme(name: str | None = None, seed: str | None = None) -> dict:
    key = (name or "").strip().lower()
    if key in THEMES:
        return THEMES[key]
    return THEMES[THEME_NAMES[_seed_index(seed, len(THEME_NAMES), "theme")]]


def list_background_beats(directory: Path | None = None) -> list[Path]:
    folder = Path(directory or AUDIO_DIR)
    found = []
    for name in BEAT_NAMES:
        path = folder / name
        if path.exists() and path.stat().st_size > 1000:
            found.append(path)
    return found


def resolve_beat_override(override: str | None, directory: Path | None = None) -> Path | None:
    raw = (override or "").strip()
    if not raw:
        return None
    folder = Path(directory or AUDIO_DIR)
    candidate = Path(raw)
    if candidate.exists() and candidate.is_file():
        return candidate
    token = Path(raw).name.lower()
    if token.endswith(".mp3"):
        token = token[:-4]
    if token.isdigit():
        token = f"beat_{int(token):02d}"
    elif not token.startswith("beat_"):
        token = f"beat_{token}"
    path = folder / f"{token}.mp3"
    if path.exists() and path.stat().st_size > 1000:
        return path
    raise FileNotFoundError(f"background beat not found: {override}")


def pick_background_beat(
    seed: str | None = None,
    override: str | None = None,
    directory: Path | None = None,
) -> Path | None:
    if override:
        return resolve_beat_override(override, directory)
    beats = list_background_beats(directory)
    if not beats:
        return None
    return beats[_seed_index(seed, len(beats), "beat")]


def pick_cta_index(seed: str | None = None, lang: str = "es") -> int:
    variants = CTA_VARIANTS["en" if lang == "en" else "es"]
    return _seed_index(seed, len(variants), "cta")


def broll_order(seed: str | None = None, directory: Path | None = None) -> list[Path]:
    clips = list_broll_clips(directory)
    if seed is None:
        seed = dt.datetime.now(ET_TZ).strftime("%Y-%m-%d")
    digest = hashlib.sha256(str(seed).encode("utf-8")).hexdigest()
    rot = int(digest[:8], 16) % len(clips)
    ordered = clips[rot:] + clips[:rot]
    if int(digest[8:10], 16) % 2:
        ordered = list(reversed(ordered))
    return ordered


def fr30(seconds: float) -> float:
    return round(float(seconds) * FPS) / FPS


def split_cut_durations(total: float, n: int) -> list[float]:
    frames = max(n, int(round(total * FPS)))
    base = frames // n
    rem = frames - base * n
    return [(base + (1 if i < rem else 0)) / FPS for i in range(n)]


# ------------------------------------------------------------------ language purity
def is_probably_english(text: str) -> bool:
    blob = (text or "").strip()
    if not blob:
        return False
    if ENGLISH_LEAK_RE.search(blob):
        return True
    stops = ENGLISH_STOP_RE.findall(blob)
    words = re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ']+", blob)
    if len(words) >= 4 and len(stops) >= 2:
        return True
    if re.search(r"\b(the|why|you keep|about why)\b", blob, re.I):
        return True
    return False


def spanish_topic_from_meta(meta: dict | None) -> str:
    meta = meta or {}
    blob = " ".join(
        str(meta.get(k) or "")
        for k in ("title", "description", "transcript")
    ).lower()
    rules = [
        (r"blow|quem|account|cuenta|risk|riesgo|lot", "por qué se queman las cuentas"),
        (r"9:30|new york|nueva york|ny open|apertura", "la apertura de Nueva York a las 9:30"),
        (r"pamm|passive|pasiv", "el PAMM y el capital en piloto"),
        (r"gold|oro|xau", "el mapa del oro antes de la campana"),
        (r"nasdaq|nas100|us30", "el mapa de índices antes de las 9:30"),
    ]
    for pattern, topic in rules:
        if re.search(pattern, blob, re.I):
            return topic
    return "la clase de hoy del Coach Zuri"


def localize_title(title: str, lang: str, meta: dict | None = None) -> str:
    title = (title or "").strip()
    if lang != "es":
        return title or "Coach Zuri class of the day"
    if title and not is_probably_english(title):
        return title
    topic = spanish_topic_from_meta({**(meta or {}), "title": title})
    return topic[0].upper() + topic[1:]


def localize_points(points: list[str], lang: str) -> list[str]:
    if lang != "es":
        return [p for p in points if p][:3]
    clean = []
    for point in points:
        if point and not is_probably_english(point) and not ENGLISH_LEAK_RE.search(point):
            clean.append(point)
    defaults = [
        "Lee el mapa de Nueva York antes de las 9:30.",
        "Arriesga como máximo el 1% de la cuenta.",
        "El tamaño del lote se calcula antes del clic.",
    ]
    while len(clean) < 3:
        clean.append(defaults[len(clean)])
    return clean[:3]


def spanish_copy_blob(*parts: str) -> str:
    return " ".join(p for p in parts if p)


def assert_no_english_leak(text: str) -> None:
    if ENGLISH_LEAK_RE.search(text or ""):
        raise AssertionError(f"English leak in Spanish copy: {ENGLISH_LEAK_RE.search(text).group(0)}")
    if BANNED_COPY_RE.search(text or ""):
        raise AssertionError("Banned RPG copy found")


# ------------------------------------------------------------------ branded plates (v2 template)
def _character_plate(path, top=0):
    """Fit a 3:4 character portrait to 1080 width at the top and extend the dark studio
    background downward (feathered) so the lower third stays clean for text."""
    im = Image.open(path).convert("RGB")
    s = VW / im.width
    im = im.resize((VW, round(im.height * s)), Image.LANCZOS)
    lower = im.crop((0, int(im.height * 0.55), VW, im.height))
    med = ImageStat.Stat(lower).median
    base = tuple(int(v * 0.55) for v in med)
    c = Image.new("RGB", (VW, VH), base)
    glow = Image.new("L", (VW, VH), 0)
    gd = ImageDraw.Draw(glow)
    gd.ellipse([VW / 2 - VW * 0.55, VH * 0.35 - VH * 0.38, VW / 2 + VW * 0.55, VH * 0.35 + VH * 0.38], fill=90)
    glow = glow.filter(ImageFilter.GaussianBlur(160))
    c = Image.composite(Image.new("RGB", (VW, VH), tuple(min(255, int(v * 1.6) + 8) for v in base)), c, glow)
    mask = Image.new("L", im.size, 255)
    md = ImageDraw.Draw(mask)
    fh = 260
    for i in range(fh):
        y = im.height - fh + i
        md.line([(0, y), (im.width, y)], fill=int(255 * (1 - i / fh) ** 1.3))
    c.paste(im, (0, top), mask)
    scrim = Image.new("L", (VW, VH), 0)
    sd = ImageDraw.Draw(scrim)
    for y in range(VH):
        top_a = int(120 * max(0, 1 - y / 260))
        bot_a = int(215 * max(0, (y - 1000) / (VH - 1000)) ** 1.2)
        sd.line([(0, y), (VW, y)], fill=max(top_a, bot_a))
    c = Image.composite(Image.new("RGB", (VW, VH), (0, 0, 0)), c, scrim)
    return c


def _text_w(draw, text, font, stroke=0):
    bb = draw.textbbox((0, 0), text, font=font, stroke_width=stroke)
    return bb[2] - bb[0]


def _fit_font(draw, text, size, max_w, stroke=0):
    while size > 20:
        f = brand_font(size)
        if _text_w(draw, text, f, stroke) <= max_w:
            return f
        size -= 2
    return brand_font(size)


def _draw_centered_runs(draw, runs, y, size, max_w=VW - 120, stroke=8):
    text = " ".join(r["t"] for r in runs)
    font = _fit_font(draw, text, size, max_w, stroke)
    total = _text_w(draw, text, font, stroke)
    x = (VW - total) / 2
    space = _text_w(draw, "x x", font) - _text_w(draw, "xx", font)
    for r in runs:
        col = YELLOW_RGB if r.get("hl") else (255, 255, 255)
        draw.text((x, y), r["t"], font=font, fill=col, stroke_width=stroke, stroke_fill=(0, 0, 0), anchor="la")
        x += _text_w(draw, r["t"], font) + space
    bb = font.getbbox("ÁQ")
    return bb[3] - bb[1]


def _draw_footer(draw, lang: str, y: int = FOOTER_Y, size: int = FOOTER_SIZE, fill=(255, 255, 255), stroke: int = 5) -> None:
    ff = brand_font(size)
    text = footer_text(lang)
    bb = draw.textbbox((VW / 2, y), text, font=ff, anchor="mm", stroke_width=stroke)
    pad_x, pad_y = 34, 16
    draw.rounded_rectangle(
        [bb[0] - pad_x, bb[1] - pad_y, bb[2] + pad_x, bb[3] + pad_y],
        radius=24,
        fill=(0, 0, 0, 220),
        outline=(255, 255, 255, 70),
        width=2,
    )
    draw.text((VW / 2, y), text, font=ff, fill=fill, anchor="mm",
              stroke_width=stroke, stroke_fill=(0, 0, 0))


def intro_copy(lang: str, topic: str = "") -> dict:
    if lang == "en":
        return {
            "lines": [
                [{"t": "WAIT FOR THE"}],
                [{"t": "CANDLE CLOSE", "hl": True}],
            ],
            "voice_text": (
                "If you don't wait for the candle close, that arrow takes you out. "
                "This is how you read the colors in Vector Games."
            ),
            "font_size": 84,
        }
    return {
        "lines": [
            [{"t": "NO OPERES"}],
            [{"t": "LAS 9:30"}],
            [{"t": "SIN MARCAR ESTO", "hl": True}],
        ],
        "voice_text": "No operes las nueve y treinta sin marcar esto.",
        "font_size": 96,
    }


EN_V8_STAT_CARDS = (
    {"kicker": "CANDLE CLOSE", "headline": "WAIT FOR CONFIRMATION"},
    {"kicker": "VG COLORS", "headline": "DON'T FIGHT THE ARROW"},
    {"kicker": "9:30 OPEN", "headline": "ATM: SET AND WAIT"},
)

EN_V8_OUTRO = {
    "cta": "TRY THE FREE CALCULATOR",
    "subline": ["Open the link in bio", "and see the tools we use"],
    "voice_text": (
        "Save this video and open the link in bio to try the free calculator "
        "and see the tools we use every morning."
    ),
}


def outro_copy(lang: str, seed: str | None = None, index: int | None = None) -> dict:
    if lang == "en":
        return {
            "catchphrase": [],
            "cta": EN_V8_OUTRO["cta"],
            "subline": list(EN_V8_OUTRO["subline"]),
            "footer": FOOTER_EN,
            "voice_text": EN_V8_OUTRO["voice_text"],
            "cta_index": 2,
        }
    variants = CTA_VARIANTS["en" if lang == "en" else "es"]
    if index is None:
        index = 0 if seed is None else pick_cta_index(seed, lang)
    chosen = variants[int(index) % len(variants)]
    if lang == "en":
        return {
            "catchphrase": ["Discipline first.", "The money follows."],
            "cta": chosen["cta"],
            "subline": list(chosen["subline"]),
            "footer": FOOTER_EN,
            "voice_text": chosen["voice_text"],
            "cta_index": int(index) % len(variants),
        }
    return {
        "catchphrase": ["Disciplina primero.", "El dinero llega después."],
        "cta": chosen["cta"],
        "subline": list(chosen["subline"]),
        "footer": FOOTER_ES,
        "voice_text": chosen["voice_text"],
        "cta_index": int(index) % len(variants),
    }


def mid_callout_copy(lang: str, scene: str | None = None) -> list[str]:
    if lang == "en":
        return ["PROTECT YOUR CAPITAL", "FIRST"]
    if scene:
        return list(talking_scene_spec(scene)["mid"])
    return ["MÁXIMO 1%", "DE RIESGO"]


def talking_intro_copy(scene: str, lang: str = "es") -> dict:
    if lang != "es":
        return intro_copy(lang)
    spec = talking_scene_spec(scene)
    intro = dict(spec["intro"])
    intro["lines"] = [list(line) for line in spec["intro"]["lines"]]
    return intro


def talking_outro_copy(scene: str, lang: str = "es") -> dict:
    if lang != "es":
        return outro_copy(lang)
    spec = talking_scene_spec(scene)["outro_copy"]
    return {
        "catchphrase": list(spec["catchphrase"]),
        "cta": spec["cta"],
        "subline": list(spec["subline"]),
        "footer": FOOTER_ES,
        "voice_text": spec["voice_text"],
        "cta_index": spec.get("cta_index", 0),
    }


def stat_card_copy(lang: str) -> tuple[dict, ...]:
    return STAT_CARDS["en" if lang == "en" else "es"]


def _theme_or_default(theme: dict | None) -> dict:
    return theme or THEMES["gold"]


def _intro_hook_overlay(intro: dict, theme: dict | None = None) -> Image.Image:
    ov = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    accent = _theme_or_default(theme)["accent"]
    lines = intro["lines"]
    size = int(intro.get("font_size", 92))
    lh = int(size * 1.28)
    block_h = lh * len(lines)
    y0 = 1330 - block_h / 2 + 60
    d.rounded_rectangle([VW / 2 - 70, y0 - 50, VW / 2 + 70, y0 - 36], radius=7, fill=accent + (255,))
    for i, runs in enumerate(lines):
        _draw_centered_runs(d, runs, y0 + i * lh, size)
    return ov


def _footer_overlay(lang: str, y: int = FOOTER_Y, size: int = FOOTER_SIZE, fill=(255, 255, 255), stroke: int = 5) -> Image.Image:
    ov = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    _draw_footer(d, lang, y=y, size=size, fill=fill, stroke=stroke)
    return ov


def _intro_overlay(intro: dict, lang: str, theme: dict | None = None):
    ov = _intro_hook_overlay(intro, theme=theme)
    ov.alpha_composite(_footer_overlay(lang))
    return ov


def _outro_static_overlay(outro: dict, lang: str) -> Image.Image:
    ov = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    cp = outro["catchphrase"] if isinstance(outro["catchphrase"], list) else [outro["catchphrase"]]
    size = 70
    lh = int(size * 1.3)
    y = 1088
    for i, line in enumerate(cp):
        _draw_centered_runs(d, [{"t": line}], y + i * lh, size, stroke=7)
    yb = y + len(cp) * lh + 36
    cta = outro["cta"]
    f = _fit_font(d, cta, 104, VW - 260, 0)
    bb = d.textbbox((0, 0), cta, font=f)
    th = bb[3] - bb[1]
    pad_y = 40
    y1 = yb + th + 2 * pad_y
    ys = y1 + 24
    sub = outro["subline"]
    lines = sub if isinstance(sub, (list, tuple)) else [sub]
    sl, slh = 54, int(54 * 1.22)
    for i, line in enumerate(lines[:2]):
        _draw_centered_runs(d, [{"t": line}], ys + i * slh, sl, stroke=6)
    return ov


def _outro_cta_overlay(outro: dict) -> Image.Image:
    ov = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    cp = outro["catchphrase"] if isinstance(outro["catchphrase"], list) else [outro["catchphrase"]]
    size = 70
    lh = int(size * 1.3)
    y = 1088
    yb = y + len(cp) * lh + 36
    cta = outro["cta"]
    f = _fit_font(d, cta, 104, VW - 260, 0)
    tw = _text_w(d, cta, f)
    bb = d.textbbox((0, 0), cta, font=f)
    th = bb[3] - bb[1]
    pad_x, pad_y = 60, 40
    x0 = (VW - tw) / 2 - pad_x
    x1 = (VW + tw) / 2 + pad_x
    y1 = yb + th + 2 * pad_y
    d.rounded_rectangle([x0 + 8, yb + 10, x1 + 8, y1 + 10], radius=40, fill=(0, 0, 0, 150))
    d.rounded_rectangle([x0, yb, x1, y1], radius=40, fill=YELLOW_RGB + (255,))
    d.text((VW / 2, yb + pad_y - bb[1]), cta, font=f, fill=(10, 10, 10), anchor="ma")
    return ov


def _outro_overlay(outro: dict, lang: str):
    ov = _outro_static_overlay(outro, lang)
    ov.alpha_composite(_outro_cta_overlay(outro))
    ov.alpha_composite(_footer_overlay(lang))
    return ov


def _ny_badge_overlay(lang: str, fg_y: int = CHART_FG_Y, theme: dict | None = None) -> Image.Image:
    ov = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    theme = _theme_or_default(theme)
    txt = ny_badge_text(lang)
    f = _fit_font(d, txt, 46, VW - 180, 0)
    bb = d.textbbox((0, 0), txt, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    px, py = 44, 22
    bw, bh = tw + 2 * px, th + 2 * py
    y1 = fg_y - 4 - 26
    y0 = y1 - bh
    x0 = (VW - bw) / 2
    x1 = (VW + bw) / 2
    d.rounded_rectangle(
        [x0, y0, x1, y1], radius=bh / 2, fill=(14, 14, 18, 235),
        outline=theme["pill_outline"], width=4,
    )
    d.text((VW / 2, (y0 + y1) / 2), txt, font=f, fill=theme["accent"] + (255,), anchor="mm")
    return ov


def _stat_card_overlay(card: dict, theme: dict | None = None) -> Image.Image:
    """Upper-middle callout: below the NY pill, above karaoke and the footer."""
    ov = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    theme = _theme_or_default(theme)
    accent = theme["accent"]
    kicker = str(card.get("kicker") or "")
    headline = str(card.get("headline") or "")
    kf = _fit_font(d, kicker, 32, VW - 280, 0)
    hf = _fit_font(d, headline, 54, VW - 240, 4)
    kw = _text_w(d, kicker, kf)
    hw = _text_w(d, headline, hf, 4)
    card_w = min(VW - 120, max(kw, hw) + 96)
    card_h = 148
    x0 = (VW - card_w) / 2
    y0 = STAT_CARD_Y
    x1 = x0 + card_w
    y1 = y0 + card_h
    d.rounded_rectangle([x0 + 6, y0 + 8, x1 + 6, y1 + 8], radius=28, fill=(0, 0, 0, 140))
    d.rounded_rectangle([x0, y0, x1, y1], radius=28, fill=(8, 10, 14, 230), outline=accent + (255,), width=3)
    d.rounded_rectangle([VW / 2 - 46, y0 + 16, VW / 2 + 46, y0 + 24], radius=4, fill=accent + (255,))
    d.text((VW / 2, y0 + 48), kicker, font=kf, fill=accent + (255,), anchor="mm")
    d.text((VW / 2, y0 + 102), headline, font=hf, fill=(255, 255, 255, 255), anchor="mm",
           stroke_width=4, stroke_fill=(0, 0, 0, 255))
    return ov


def stat_card_windows(
    pre_durs: list[float],
    char_start: float,
    char_end: float,
    post_durs: list[float],
    body_d: float,
) -> list[tuple[float, float, int]]:
    """Return (start, end, card_index) timed to the first, second, and post-cut chart segments."""
    hold = STAT_CARD_HOLD_S
    windows: list[tuple[float, float, int]] = []
    starts = []
    if pre_durs:
        starts.append((0.28, 0))
    if len(pre_durs) >= 2:
        starts.append((pre_durs[0] + 0.22, 1))
    if post_durs:
        starts.append((char_end + 0.22, 2))
    for start, idx in starts:
        start = max(0.12, float(start))
        end = min(start + hold, body_d - 0.12)
        if idx < 2:
            end = min(end, char_start - 0.08)
        else:
            start = max(start, char_end + 0.12)
            end = min(end, body_d - 0.10)
        if end - start >= 2.15:
            windows.append((fr30(start), fr30(end), idx))
        elif end - start >= 1.6:
            windows.append((fr30(start), fr30(end), idx))
    return windows


def _scrim_overlay(start_y: int = 980, strength: int = 214) -> Image.Image:
    ov = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ov)
    span = max(VH - start_y, 1)
    for y in range(start_y, VH):
        alpha = int(strength * ((y - start_y) / span) ** 1.12)
        draw.line([(0, y), (VW, y)], fill=(0, 0, 0, alpha))
    return ov


def _top_ny_badge_overlay(lang: str, theme: dict | None = None) -> Image.Image:
    ov = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    theme = _theme_or_default(theme)
    txt = ny_badge_text(lang)
    f = _fit_font(d, txt, 46, VW - 180, 0)
    bb = d.textbbox((0, 0), txt, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    px, py = 44, 22
    bw, bh = tw + 2 * px, th + 2 * py
    y0 = 92
    y1 = y0 + bh
    x0 = (VW - bw) / 2
    x1 = (VW + bw) / 2
    d.rounded_rectangle(
        [x0, y0, x1, y1], radius=bh / 2, fill=(14, 14, 18, 235),
        outline=theme["pill_outline"], width=4,
    )
    d.text((VW / 2, (y0 + y1) / 2), txt, font=f, fill=theme["accent"] + (255,), anchor="mm")
    return ov


def _talking_intro_overlay(intro: dict, lang: str, theme: dict | None = None) -> Image.Image:
    ov = _scrim_overlay()
    ov.alpha_composite(_top_ny_badge_overlay(lang, theme=theme))
    ov.alpha_composite(_intro_hook_overlay(intro, theme=theme))
    return ov


def _burned_in_hook_overlay(lang: str, theme: dict | None = None) -> Image.Image:
    """Keep only the NY pill. Burned-in Muse subtitles already carry the hook line."""
    ov = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for y in range(0, 168):
        alpha = int(150 * (1 - y / 168) ** 1.05)
        d.line([(0, y), (VW, y)], fill=(0, 0, 0, alpha))
    ov.alpha_composite(_top_ny_badge_overlay(lang, theme=theme))
    return ov


def talking_intro_overlay_for_scene(
    scene: str | None,
    intro: dict,
    lang: str,
    theme: dict | None = None,
) -> Image.Image:
    if scene_has_burned_in_hook(scene):
        return _burned_in_hook_overlay(lang, theme=theme)
    return _talking_intro_overlay(intro, lang, theme=theme)


def _talking_mid_overlay(lang: str, theme: dict | None = None, scene: str | None = None) -> Image.Image:
    ov = _scrim_overlay(start_y=1040, strength=200)
    ov.alpha_composite(_mid_overlay(lang, theme=theme, scene=scene))
    return ov


def _talking_outro_cta_overlay(outro: dict) -> Image.Image:
    ov = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    cta = outro["cta"]
    f = _fit_font(d, cta, 72, VW - 220, 0)
    tw = _text_w(d, cta, f)
    bb = d.textbbox((0, 0), cta, font=f)
    th = bb[3] - bb[1]
    pad_x, pad_y = 48, 28
    yb = TALK_CTA_Y
    x0 = (VW - tw) / 2 - pad_x
    x1 = (VW + tw) / 2 + pad_x
    y1 = yb + th + 2 * pad_y
    d.rounded_rectangle([x0 + 8, yb + 10, x1 + 8, y1 + 10], radius=36, fill=(0, 0, 0, 150))
    d.rounded_rectangle([x0, yb, x1, y1], radius=36, fill=YELLOW_RGB + (255,))
    d.text((VW / 2, yb + pad_y - bb[1]), cta, font=f, fill=(10, 10, 10), anchor="ma")
    return ov


def _talking_outro_static(outro: dict, lang: str) -> Image.Image:
    ov = _scrim_overlay(start_y=1280, strength=210)
    d = ImageDraw.Draw(ov)
    sub = outro.get("subline") or ["En el link en el perfil"]
    line = sub[0] if isinstance(sub, (list, tuple)) else str(sub)
    _draw_centered_runs(d, [{"t": line}], TALK_CTA_Y + 148, 46, stroke=6)
    ov.alpha_composite(_footer_overlay(lang))
    return ov


def talking_outro_cta_for_scene(scene: str | None, outro: dict) -> Image.Image:
    if scene_has_burned_in_outro(scene):
        return Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    return _talking_outro_cta_overlay(outro)


def talking_outro_static_for_scene(scene: str | None, outro: dict, lang: str) -> Image.Image:
    if scene_has_burned_in_outro(scene):
        # Burned-in tools-outro subtitles sit in the bottom band; keep the disclaimer up top.
        return _footer_overlay(lang, y=FOOTER_TOP_Y)
    return _talking_outro_static(outro, lang)


def _split_ny_badge_overlay(lang: str, theme: dict | None = None) -> Image.Image:
    ov = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    theme = _theme_or_default(theme)
    for y in range(0, 168):
        alpha = int(150 * (1 - y / 168) ** 1.05)
        d.line([(0, y), (VW, y)], fill=(0, 0, 0, alpha))
    txt = ny_badge_text(lang)
    f = _fit_font(d, txt, 42, VW - 180, 0)
    bb = d.textbbox((0, 0), txt, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    px, py = 40, 18
    bw, bh = tw + 2 * px, th + 2 * py
    y0 = 36
    y1 = y0 + bh
    x0 = (VW - bw) / 2
    x1 = (VW + bw) / 2
    d.rounded_rectangle(
        [x0, y0, x1, y1], radius=bh / 2, fill=(14, 14, 18, 235),
        outline=theme["pill_outline"], width=4,
    )
    d.text((VW / 2, (y0 + y1) / 2), txt, font=f, fill=theme["accent"] + (255,), anchor="mm")
    return ov


def _split_stat_card_overlay(card: dict, theme: dict | None = None) -> Image.Image:
    """Keep retention cards inside the top chart panel, above the character."""
    ov = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    theme = _theme_or_default(theme)
    accent = theme["accent"]
    kicker = str(card.get("kicker") or "")
    headline = str(card.get("headline") or "")
    kf = _fit_font(d, kicker, 30, VW - 280, 0)
    hf = _fit_font(d, headline, 48, VW - 240, 4)
    kw = _text_w(d, kicker, kf)
    hw = _text_w(d, headline, hf, 4)
    card_w = min(VW - 120, max(kw, hw) + 96)
    card_h = 132
    x0 = (VW - card_w) / 2
    y0 = 700
    x1 = x0 + card_w
    y1 = y0 + card_h
    d.rounded_rectangle([x0 + 6, y0 + 8, x1 + 6, y1 + 8], radius=26, fill=(0, 0, 0, 140))
    d.rounded_rectangle([x0, y0, x1, y1], radius=26, fill=(8, 10, 14, 230), outline=accent + (255,), width=3)
    d.rounded_rectangle([VW / 2 - 46, y0 + 14, VW / 2 + 46, y0 + 22], radius=4, fill=accent + (255,))
    d.text((VW / 2, y0 + 44), kicker, font=kf, fill=accent + (255,), anchor="mm")
    d.text((VW / 2, y0 + 92), headline, font=hf, fill=(255, 255, 255, 255), anchor="mm",
           stroke_width=4, stroke_fill=(0, 0, 0, 255))
    return ov


def _mid_overlay(lang: str, theme: dict | None = None, scene: str | None = None) -> Image.Image:
    ov = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    accent = _theme_or_default(theme)["accent"]
    lines = mid_callout_copy(lang, scene=scene)
    size = 104
    lh = int(size * 1.28)
    y0 = 1330 - lh + 60
    d.rounded_rectangle([VW / 2 - 70, y0 - 50, VW / 2 + 70, y0 - 36], radius=7, fill=accent + (255,))
    first = lines[0].split()
    if len(first) >= 2:
        runs = [{"t": first[0]}, {"t": " ".join(first[1:]), "hl": True}]
    else:
        runs = [{"t": lines[0], "hl": True}]
    _draw_centered_runs(d, runs, y0, size)
    _draw_centered_runs(d, [{"t": lines[1]}], y0 + lh, size)
    return ov


def _callout_overlay(lines: list[str], lang: str, badge: str = "", draw_footer: bool = False) -> Image.Image:
    ov = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    if badge:
        bf = _fit_font(d, badge, 36, VW - 180, 0)
        tw = _text_w(d, badge, bf)
        x0 = (VW - tw) / 2 - 28
        d.rounded_rectangle([x0, 86, x0 + tw + 56, 150], radius=22, fill=(255, 214, 0, 235))
        d.text((VW / 2, 118), badge, font=bf, fill=(10, 10, 10), anchor="mm")
    y = 1188
    d.rounded_rectangle([VW / 2 - 70, y - 46, VW / 2 + 70, y - 32], radius=7, fill=YELLOW_RGB + (255,))
    for i, line in enumerate(lines[:2]):
        _draw_centered_runs(d, [{"t": line, "hl": i == 1}], y + i * 84, 68)
    if draw_footer:
        _draw_footer(d, lang)
    return ov


def _thumbnail_plate(thumb_path: Path, lang: str = "es", topic: str = "") -> Image.Image:
    src = Image.open(thumb_path).convert("RGB")
    bg = src.copy()
    scale = max(VW / bg.width, VH / bg.height)
    bg = bg.resize((max(1, int(bg.width * scale)), max(1, int(bg.height * scale))), Image.LANCZOS)
    left = (bg.width - VW) // 2
    top = (bg.height - VH) // 2
    bg = bg.crop((left, top, left + VW, top + VH)).filter(ImageFilter.GaussianBlur(28))
    dark = Image.new("RGB", (VW, VH), (0, 0, 0))
    bg = Image.blend(bg, dark, 0.42)
    fg_w = VW
    fg_h = int(round(VW * src.height / max(src.width, 1) / 2) * 2)
    fg_h = max(420, min(fg_h, 560))
    fg = src.resize((fg_w, fg_h), Image.LANCZOS)
    if lang == "es":
        fg = fg.filter(ImageFilter.GaussianBlur(12))
        fg = Image.blend(fg, Image.new("RGB", fg.size, (8, 10, 14)), 0.38)
    fg_y = 430
    canvas = bg.copy()
    canvas.paste(fg, (0, fg_y))
    d = ImageDraw.Draw(canvas)
    d.rectangle([0, fg_y - 4, VW, fg_y], fill=(255, 200, 61))
    d.rectangle([0, fg_y + fg_h, VW, fg_y + fg_h + 4], fill=(255, 200, 61))
    scrim = Image.new("L", (VW, VH), 0)
    sd = ImageDraw.Draw(scrim)
    for y in range(VH):
        bot_a = int(210 * max(0, (y - 1100) / (VH - 1100)) ** 1.15)
        sd.line([(0, y), (VW, y)], fill=bot_a)
    canvas = Image.composite(Image.new("RGB", (VW, VH), (0, 0, 0)), canvas, scrim)
    if lang == "es":
        # Cover baked-in English thumbnail headlines with a Spanish plate.
        cover = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
        cd = ImageDraw.Draw(cover)
        band_top = fg_y + int(fg_h * 0.28)
        band_bot = fg_y + int(fg_h * 0.78)
        cd.rounded_rectangle([70, band_top, VW - 70, band_bot], radius=28, fill=(8, 10, 14, 210))
        headline = (topic or "CLASE DE HOY · COACH ZURI").upper()
        _draw_centered_runs(cd, [{"t": headline, "hl": True}], band_top + 28, 52, max_w=VW - 180, stroke=6)
        canvas = canvas.convert("RGBA")
        canvas.alpha_composite(cover)
        canvas = canvas.convert("RGB")
    return canvas


def render_character_preview(lang: str, out_path: Path) -> Path:
    plate = _character_plate(CHAR_DIR / "alert.png")
    overlay = _intro_overlay(intro_copy(lang), lang)
    plate = plate.convert("RGBA")
    plate.alpha_composite(overlay)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    plate.convert("RGB").save(out_path, "PNG")
    return out_path


# Compatibility wrappers used by older tests / callers
def render_hud_overlay(lang: str, out_path: Path) -> Path:
    img = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    overlay = _intro_overlay(intro_copy(lang), lang)
    img.alpha_composite(overlay)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")
    return out_path


def _wrap(draw, text, face, max_w):
    words = (text or "").split()
    lines, cur = [], ""
    for word in words:
        trial = word if not cur else cur + " " + word
        if draw.textlength(trial, font=face) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines or [text or ""]


# ------------------------------------------------------------------ scripts
def playbook_beats(lang: str) -> list[dict]:
    if lang == "en":
        return [
            {"callouts": ["READ THE MAP", "BEFORE 9:30"], "voice": "Read the New York map before the nine thirty open."},
            {"callouts": ["RISK NO MORE", "THAN ONE PERCENT"], "voice": "Keep risk at one percent of the account. Size the lot before you click."},
            {"callouts": ["FIVE TIMES", "BUYING POWER"], "voice": "Crucial Markets can give five times buying power with the four hundred percent credit. You can lose capital."},
            {"callouts": ["PAMM AROUND", "FIFTEEN PERCENT"], "voice": "The PAMM desk aims near 15% a month, approximate, hands-off. Not financial advice."},
        ]
    return [
        {"callouts": ["LEE EL MAPA", "ANTES DE LAS 9:30"], "voice": "Lee el mapa de Nueva York antes de la apertura de las nueve treinta."},
        {"callouts": ["RIESGO MÁXIMO", "DEL UNO POR CIENTO"], "voice": "Arriesga como máximo el uno por ciento de la cuenta. Calcula el lote antes del clic."},
        {"callouts": ["CINCO VECES", "TU CAPITAL"], "voice": "En Crucial Markets el crédito del cuatrocientos por ciento te da cinco veces tu capital. Puedes perder capital."},
        {"callouts": ["PAMM CERCA DE", "QUINCE POR CIENTO"], "voice": "El PAMM ronda un 15% mensual aproximado, sin operar a mano. No es asesoría financiera."},
    ]


def faceless_script(lang: str) -> list[dict]:
    beats = playbook_beats(lang)
    slides = []
    for beat in beats:
        slides.append({
            "kicker": beat["callouts"][0],
            "title": beat["callouts"][-1],
            "body": beat["voice"],
            "caption": " ".join(beat["callouts"]),
        })
    if lang == "en":
        slides.append({"kicker": "DISCLAIMER", "title": "Protect the account", "body": DISCLAIMER_EN, "caption": DISCLAIMER_SHORT_EN})
    else:
        slides.append({"kicker": "AVISO", "title": "Protege la cuenta", "body": DISCLAIMER_ES + " " + DISCLAIMER_SHORT_ES, "caption": DISCLAIMER_SHORT_ES})
    return slides


def voiceover_text(lang: str) -> str:
    return " ".join(b["voice"] for b in playbook_beats(lang))


def render_faceless_slide(slide: dict, index: int, total: int, lang: str, out_path: Path) -> Path:
    expr = CHAR_DIR / ("analytical.png" if index % 2 == 0 else "confident.png")
    plate = _character_plate(expr).convert("RGBA")
    overlay = _callout_overlay([slide.get("kicker") or "", slide.get("title") or ""], lang)
    plate.alpha_composite(overlay)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    plate.convert("RGB").save(out_path, "PNG")
    return out_path


def daily_video_script(meta: dict, lang: str) -> list[dict]:
    title = localize_title(meta.get("title") or "", lang, meta)
    points = localize_points(list(meta.get("points") or []), lang)
    if lang == "en":
        return [
            {"kind": "thumb", "kicker": "CLASS OF THE DAY · COACH ZURI", "title": title, "body": "Today's Vector Games session.", "caption": title},
            {"kind": "points", "kicker": "KEY POINTS", "title": "What Coach Zuri covers", "body": points[0], "points": points, "caption": points[0]},
            {"kind": "playbook", "kicker": "VECTOR GAMES", "title": "Level 9:30 · 1% risk", "body": "Map first, size the lot, keep risk at 1%.", "caption": "Coach Zuri · Vector Games"},
            {"kind": "cta", "kicker": "WATCH THE FULL VIDEO", "title": "@vectorgames_", "body": DISCLAIMER_EN, "caption": meta.get("url") or YOUTUBE},
        ]
    return [
        {"kind": "thumb", "kicker": "CLASE DE HOY · COACH ZURI", "title": title, "body": "La sesión de hoy en Vector Games.", "caption": title},
        {"kind": "points", "kicker": "PUNTOS CLAVE", "title": "Lo que cubre el Coach Zuri", "body": points[0], "points": points, "caption": points[0]},
        {"kind": "playbook", "kicker": "VECTOR GAMES", "title": "Nivel 9:30 · riesgo 1%", "body": "Primero el mapa, luego el lote, riesgo al 1%.", "caption": "Coach Zuri · Vector Games"},
        {"kind": "cta", "kicker": "MIRA EL VIDEO COMPLETO", "title": "@vectorgames_", "body": DISCLAIMER_ES + " " + DISCLAIMER_SHORT_ES, "caption": meta.get("url") or YOUTUBE},
    ]


def daily_voiceover_text(meta: dict, lang: str) -> str:
    title = localize_title(meta.get("title") or "", lang, meta)
    points = localize_points(list(meta.get("points") or []), lang)
    point_line = ". ".join(points)
    if lang == "en":
        return (
            f"Coach Zuri class of the day. {title}. {point_line}. "
            "Same desk: nine thirty open, one percent risk, five times buying power, "
            "and PAMM near 15% a month, approximate. You can lose capital."
        )
    return (
        f"Clase de hoy del Coach Zuri. {title}. {point_line}. "
        "Mismo plan: apertura de las nueve treinta, riesgo del uno por ciento, cinco veces tu capital, "
        "y PAMM cerca de 15% mensual aproximado. Puedes perder capital. "
        f"{DISCLAIMER_SHORT_ES}."
    )


def body_script(
    meta: dict | None,
    lang: str,
    sync: dict | None = None,
    scene: str | None = None,
    seed: str | None = None,
    fallback_vg: bool = False,
) -> dict:
    meta = meta or {}
    beats = playbook_beats(lang)
    topic = localize_title(meta.get("title") or "", lang, meta) if meta else ""
    synced = (sync or {}).get("script") if (sync or {}).get("enabled") else None
    if synced and lang == "es" and synced.get("voice"):
        voice = str(synced["voice"])
        badge = str(synced.get("badge") or "CLASE DE HOY · COACH ZURI")
        topic = str(synced.get("topic") or topic)
        assert_no_english_leak(voice)
        assert_no_english_leak(badge)
        return {
            "voice": voice,
            "beats": beats,
            "badge": badge,
            "topic": topic,
            "pre": synced.get("pre") or "",
            "post": synced.get("post") or "",
            "topics": list(synced.get("topics") or []),
        }
    if lang == "es" and (fallback_vg or (scene or "").strip().lower() == "arrows"):
        taught = clip_sync.fallback_teaching_script(scene, seed, lang)
        voice = str(taught["voice"])
        badge = str(taught.get("badge") or "CLASE DE HOY · COACH ZURI")
        topic = str(taught.get("topic") or topic)
        assert_no_english_leak(voice)
        assert_no_english_leak(badge)
        return {
            "voice": voice,
            "beats": beats,
            "badge": badge,
            "topic": topic,
            "pre": taught.get("pre") or "",
            "post": taught.get("post") or "",
            "topics": list(taught.get("topics") or []),
        }
    if lang == "en":
        pre = (
            "Wait for the candle to close and never trade against the arrow. "
            "In Vector Games, the green or red arrows, the Normies, are small and aim for the first target. "
            "The gold arrow, the Goldie, aims for the second target. "
            "The purple or blue arrow, Purp and God Play, can aim for every target. "
            "The white arrow, the AP, confirms the direction."
        )
        risk = "A good trader protects capital first and looks for profits after."
        post = (
            "At the nine thirty New York open, the ATM is set and left alone. "
            "The yellow X marks an exit at the candle close, and the red star is a mandatory exit. "
            "Risk one percent per trade. "
            "That plan is backed by the Vector Games and Crucial Markets tools. "
            "No magic promises: discipline comes first."
        )
        return {
            "voice": f"{pre} {risk} {post}",
            "beats": beats,
            "badge": "CLASS OF THE DAY · COACH ZURI",
            "topic": "arrows_colors",
            "pre": pre,
            "post": post,
            "topics": ["arrows_colors", "atm_exits_risk"],
        }
    if lang == "es":
        voice = (
            "Antes de que abra Nueva York, el Coach Zuri marca la liquidez y los niveles clave directo en la gráfica. "
            "No persigue velas ni entra por impulso: espera una confirmación limpia. "
            "Y la regla de oro: arriesga como máximo el uno por ciento por operación. "
            "Ese mismo plan lo puedes aplicar hoy con las herramientas de Vector Games y Crucial Markets. "
            "Sin promesas mágicas: primero va la disciplina."
        )
        if topic:
            voice = f"Clase de hoy del Coach Zuri. {topic}. " + voice
        badge = "CLASE DE HOY · COACH ZURI"
    else:
        voice = (
            "Before New York opens, Coach Zuri marks liquidity and the key levels right on the chart. "
            "He does not chase candles or enter on impulse: he waits for a clean confirmation. "
            "And the golden rule: risk at most one percent per trade. "
            "You can apply that same plan today with the Vector Games and Crucial Markets tools. "
            "No magic promises: discipline comes first."
        )
        if topic:
            voice = f"Coach Zuri class of the day. {topic}. " + voice
        badge = "CLASS OF THE DAY · COACH ZURI"
    if lang == "es":
        assert_no_english_leak(voice)
        assert_no_english_leak(badge)
        if topic:
            assert_no_english_leak(topic)
    return {"voice": voice, "beats": beats, "badge": badge, "topic": topic}


def onscreen_copy_for_lang(meta: dict | None, lang: str) -> str:
    script = body_script(meta, lang)
    slides = daily_video_script(meta or {}, lang)
    intro = intro_copy(lang)
    outro = outro_copy(lang)
    parts = [
        script["voice"],
        script["badge"],
        script.get("topic") or "",
        " ".join(run["t"] for line in intro["lines"] for run in line),
        intro["voice_text"],
        " ".join(outro["catchphrase"]),
        outro["cta"],
        " ".join(outro["subline"]) if isinstance(outro["subline"], (list, tuple)) else outro["subline"],
        outro["footer"],
        ny_badge_text(lang),
        " ".join(mid_callout_copy(lang)),
        " ".join(mid_callout_copy(lang, scene="office")),
        " ".join(run["t"] for line in talking_intro_copy("office")["lines"] for run in line),
        talking_outro_copy("office")["cta"],
        " ".join(talking_outro_copy("office")["subline"]),
        " ".join(run["t"] for line in talking_intro_copy("levels")["lines"] for run in line),
        talking_scene_spec("levels")["hook_voice"],
        talking_outro_copy("levels")["cta"],
        " ".join(run["t"] for line in talking_intro_copy("arrows")["lines"] for run in line),
        talking_scene_spec("arrows")["hook_voice"],
        talking_scene_spec("arrows")["outro_voice"],
        talking_outro_copy("arrows")["cta"],
        outro["voice_text"],
        footer_text(lang),
    ]
    if lang == "es":
        for topic in ("arrows_colors", "atm_open", "exits", "risk_slice", "markets"):
            synced = clip_sync.synced_body_script([topic, topic], lang)
            parts.extend([synced["voice"], synced["pre"], synced["post"]])
            for card in clip_sync.stat_cards_for_topics([topic, topic], lang):
                parts.extend([card["kicker"], card["headline"]])
    for variant in CTA_VARIANTS["en" if lang == "en" else "es"]:
        parts.extend([variant["cta"], " ".join(variant["subline"]), variant["voice_text"]])
    for card in stat_card_copy(lang):
        parts.extend([card["kicker"], card["headline"]])
    for slide in slides:
        parts.extend([slide.get("kicker", ""), slide.get("title", ""), slide.get("body", ""), slide.get("caption", "")])
        parts.extend(slide.get("points") or [])
    for beat in script["beats"]:
        parts.extend(beat["callouts"])
        parts.append(beat["voice"])
    return spanish_copy_blob(*parts)


def render_daily_slide(slide: dict, index: int, total: int, lang: str, out_path: Path, thumbnail: Path | None = None) -> Path:
    if slide.get("kind") == "thumb" and thumbnail and Path(thumbnail).exists():
        plate = _thumbnail_plate(Path(thumbnail), lang=lang, topic=slide.get("title") or "").convert("RGBA")
        overlay = _callout_overlay([slide.get("kicker") or "", slide.get("title") or ""], lang, badge=slide.get("kicker") or "")
    else:
        expr = CHAR_DIR / ("analytical.png" if index % 2 == 0 else "confident.png")
        plate = _character_plate(expr).convert("RGBA")
        overlay = _callout_overlay([slide.get("kicker") or "", slide.get("title") or ""], lang)
    plate.alpha_composite(overlay)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    plate.convert("RGB").save(out_path, "PNG")
    return out_path


# ------------------------------------------------------------------ daily video metadata
def parse_channel_id(html_text: str) -> str:
    for cre in (CHANNEL_ID_RE, CHANNEL_ID_RE_ALT):
        m = cre.search(html_text or "")
        if m:
            return m.group(1)
    return ""


def discover_channel_id(sources: dict) -> str:
    stored = (sources.get("channel_id") or "").strip()
    if stored.startswith("UC") and len(stored) >= 24:
        return stored
    handle_url = (sources.get("channel_url") or YOUTUBE).rstrip("/")
    try:
        html_text = http_get(handle_url).decode("utf-8", "replace")
        found = parse_channel_id(html_text)
        if found:
            log(f"discovered channel_id {found}")
            sources["channel_id"] = found
            return found
    except Exception as e:
        log(f"channel id discovery failed: {e}")
    return stored


def parse_rss_latest(xml_text: str) -> dict:
    root = ET.fromstring(xml_text)
    entry = root.find("a:entry", NS)
    if entry is None:
        raise RuntimeError("RSS feed has no video entries")
    video_id = (entry.findtext("yt:videoId", default="", namespaces=NS) or "").strip()
    title = (entry.findtext("a:title", default="", namespaces=NS) or "").strip()
    published = (entry.findtext("a:published", default="", namespaces=NS) or "").strip()
    desc_el = entry.find("media:group/media:description", NS)
    description = (desc_el.text or "").strip() if desc_el is not None else ""
    thumb_el = entry.find("media:group/media:thumbnail", NS)
    thumbnail = ""
    if thumb_el is not None:
        thumbnail = thumb_el.attrib.get("url") or ""
    if not video_id:
        link = entry.find("a:link", NS)
        href = link.attrib.get("href", "") if link is not None else ""
        video_id = video_id_from_url(href)
    if not video_id or not title:
        raise RuntimeError("RSS entry missing video id or title")
    return {
        "video_id": video_id,
        "title": title,
        "description": description,
        "published": published,
        "url": watch_url(video_id),
        "thumbnail_url": thumbnail or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
        "source": "rss",
    }


def fetch_oembed(video_url: str) -> dict:
    raw = http_get(OEMBED_URL.format(url=urllib.parse.quote(video_url, safe=":/?=&")))
    payload = json.loads(raw.decode("utf-8"))
    return {
        "title": payload.get("title") or "",
        "author_name": payload.get("author_name") or "",
        "thumbnail_url": payload.get("thumbnail_url") or "",
    }


def fetch_rss_latest(channel_id: str) -> dict:
    xml_text = http_get(RSS_FEED.format(channel_id=channel_id)).decode("utf-8", "replace")
    return parse_rss_latest(xml_text)


def _clean_point(text: str) -> str:
    text = html.unescape(re.sub(r"\s+", " ", text or "")).strip(" -•*\t")
    text = re.sub(r"https?://\S+", "", text).strip(" -•")
    return text


def extract_key_points(title: str, description: str, transcript: str = "", limit: int = 3) -> list[str]:
    points: list[str] = []
    blob = description or ""
    for raw in blob.splitlines():
        line = raw.strip()
        if not line:
            continue
        if re.match(r"^(STEP\s*\d+|CHAPTERS?|▶|📘|📈|🎓|🔔|#)", line, re.I):
            break
        if line.startswith(("•", "-", "*")) or re.match(r"^\d+[\).]", line):
            cleaned = _clean_point(re.sub(r"^(\d+[\).]|[•\-*])\s*", "", line))
            if 12 <= len(cleaned) <= 140:
                points.append(cleaned)
        if len(points) >= limit:
            return points[:limit]
    if transcript:
        sentences = re.split(r"(?<=[.!?])\s+", transcript.strip())
        for sent in sentences:
            cleaned = _clean_point(sent)
            if 24 <= len(cleaned) <= 140 and cleaned.lower() not in {p.lower() for p in points}:
                points.append(cleaned)
            if len(points) >= limit:
                return points[:limit]
    if len(points) < limit and description:
        sentences = re.split(r"(?<=[.!?])\s+", description.strip())
        for sent in sentences:
            cleaned = _clean_point(sent)
            if cleaned.lower().startswith(("how to get started", "educational only")):
                continue
            if 24 <= len(cleaned) <= 160 and cleaned.lower() not in {p.lower() for p in points}:
                points.append(cleaned)
            if len(points) >= limit:
                break
    if not points and title:
        points.append(title)
    return points[:limit]


def fetch_public_transcript(video_id: str) -> str:
    urls = [
        f"https://www.youtube.com/api/timedtext?v={video_id}&lang=es&fmt=srv3",
        f"https://www.youtube.com/api/timedtext?v={video_id}&lang=en&fmt=srv3",
        f"https://www.youtube.com/api/timedtext?v={video_id}&lang=es",
        f"https://www.youtube.com/api/timedtext?v={video_id}&lang=en",
    ]
    for url in urls:
        try:
            raw = http_get(url, timeout=15).decode("utf-8", "replace").strip()
        except Exception:
            continue
        if not raw or raw.startswith("<!DOCTYPE") or "Sorry" in raw[:80]:
            continue
        texts = re.findall(r"<text[^>]*>(.*?)</text>", raw, flags=re.I | re.S)
        if not texts:
            texts = re.findall(r"<p[^>]*>(.*?)</p>", raw, flags=re.I | re.S)
        cleaned = [_clean_point(re.sub(r"<[^>]+>", " ", t)) for t in texts]
        blob = " ".join(t for t in cleaned if t)
        if len(blob) > 40:
            return blob
    return ""


def download_thumbnail(video_id: str, dest: Path, preferred: str = "") -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    candidates = []
    if preferred:
        candidates.append(preferred)
    candidates.extend([
        f"https://i.ytimg.com/vi/{video_id}/maxresdefault.jpg",
        f"https://i.ytimg.com/vi/{video_id}/sddefault.jpg",
        f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
    ])
    last_err = None
    for url in candidates:
        try:
            data = http_get(url, timeout=20)
            if len(data) < 2000:
                continue
            dest.write_bytes(data)
            with Image.open(dest) as im:
                im.verify()
            return dest
        except Exception as e:
            last_err = e
    raise RuntimeError(f"thumbnail download failed for {video_id}: {last_err}")


def latest_channel_video(sources: dict, work: Path | None = None) -> str | None:
    binary = ytdlp_bin()
    if not binary:
        log("yt-dlp not installed")
        return None
    url = sources.get("channel_videos_url") or (sources["channel_url"].rstrip("/") + "/videos")
    cmd = [binary, "--flat-playlist", "--playlist-end", "1", "--print", "%(id)s", *ytdlp_common_args(work), url]
    try:
        proc = subprocess.run(cmd, timeout=90, capture_output=True, text=True)
    except Exception as e:
        log(f"yt-dlp list failed: {e}")
        return None
    if proc.returncode != 0:
        log(f"yt-dlp list error: {proc.stderr[-400:]}")
        return None
    vid = (proc.stdout or "").strip().splitlines()
    if not vid:
        return None
    token = vid[0].strip()
    if token in {"", "NA"}:
        return None
    return f"https://www.youtube.com/watch?v={token}"


def fetch_latest_video_meta(sources: dict, video_url: str = "") -> dict:
    meta: dict = {}
    explicit_id = video_id_from_url(video_url)
    if explicit_id:
        meta = {
            "video_id": explicit_id,
            "title": "",
            "description": "",
            "published": "",
            "url": watch_url(explicit_id),
            "thumbnail_url": f"https://i.ytimg.com/vi/{explicit_id}/hqdefault.jpg",
            "source": "url",
        }
        try:
            oembed = fetch_oembed(meta["url"])
            meta["title"] = oembed.get("title") or meta["title"]
            meta["thumbnail_url"] = oembed.get("thumbnail_url") or meta["thumbnail_url"]
        except Exception as e:
            log(f"oEmbed failed: {e}")
    if not meta.get("video_id"):
        channel_id = discover_channel_id(sources)
        if channel_id:
            try:
                meta = fetch_rss_latest(channel_id)
            except Exception as e:
                log(f"RSS fetch failed: {e}")
        if not meta.get("video_id"):
            latest = latest_channel_video(sources)
            if latest:
                vid = video_id_from_url(latest)
                meta = {
                    "video_id": vid,
                    "title": "",
                    "description": "",
                    "url": latest,
                    "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                    "source": "yt-dlp",
                }
    if not meta.get("video_id"):
        raise RuntimeError("could not resolve Coach Zuri latest video")
    if not meta.get("title"):
        try:
            oembed = fetch_oembed(meta["url"])
            meta["title"] = oembed.get("title") or meta.get("title") or ""
            meta["thumbnail_url"] = oembed.get("thumbnail_url") or meta.get("thumbnail_url")
        except Exception as e:
            log(f"oEmbed enrich failed: {e}")
    transcript = ""
    try:
        transcript = fetch_public_transcript(meta["video_id"])
    except Exception as e:
        log(f"transcript fetch skipped: {e}")
    meta["transcript"] = transcript
    meta["points"] = extract_key_points(
        meta.get("title") or "",
        meta.get("description") or "",
        transcript,
    )
    if not meta.get("title"):
        raise RuntimeError("latest video metadata has no title")
    return meta


# ------------------------------------------------------------------ audio helpers
def write_ambient_wav(path: Path, duration: float, sr: int = 24000) -> Path:
    n = int(duration * sr)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(n):
            t = i / sr
            env = min(1.0, t * 3) * min(1.0, (duration - t) * 3)
            sample = 0.12 * env * (
                math.sin(2 * math.pi * 196 * t) + 0.6 * math.sin(2 * math.pi * 247 * t)
            )
            val = int(max(-1, min(1, sample)) * 32767)
            frames += int(val).to_bytes(2, "little", signed=True)
        wf.writeframes(frames)
    return path


def wav_duration(path: Path) -> float:
    with wave.open(str(path), "r") as wf:
        return wf.getnframes() / float(wf.getframerate() or 1)


def media_duration(path: Path) -> float:
    try:
        proc = run([
            ffprobe_bin(), "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=nw=1:nk=1", str(path),
        ], timeout=30)
        value = float((proc.stdout.decode("utf-8") or "0").strip() or 0)
        if value > 0:
            return value
    except Exception:
        pass
    try:
        probed = ffprobe_info(path)["duration"]
        if probed:
            return probed
    except Exception:
        pass
    if Path(path).suffix.lower() == ".wav":
        return wav_duration(path)
    return 0.0


def voice_candidates(lang: str, sources: dict) -> list[str]:
    if lang == "es":
        primary = sources.get("voice_es") or VOICE_ES_DEFAULT
        fallbacks = list(sources.get("voice_es_fallbacks") or VOICE_ES_FALLBACKS)
    else:
        primary = sources.get("voice_en") or VOICE_EN_DEFAULT
        fallbacks = list(sources.get("voice_en_fallbacks") or VOICE_EN_FALLBACKS)
    ordered = [primary, *fallbacks]
    seen = set()
    out = []
    for voice in ordered:
        if voice and voice not in seen:
            seen.add(voice)
            out.append(voice)
    return out


def _norm_word(w: str) -> str:
    w = unicodedata.normalize("NFKD", (w or "").lower())
    return "".join(c for c in w if c.isalnum())


SPANISH_TTS_X_RE = re.compile(
    r"(?<![A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9])X(?![A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9])"
)


# Spanish phonetic spellings so es-MX-JorgeNeural says tickers with Spanish letter
# names. Spelled letters ("S P X", "A T M") get mangled in context: "del S P equis"
# came out as "de las piquis" and "señal A T M" as "señala TM".
SPANISH_TTS_TICKER_PHONETICS: tuple[tuple[re.Pattern, str], ...] = (
    (re.compile(r"(?<![\w])(?:S\s+P\s+(?:X|equis)|SPX)(?![\w])", re.IGNORECASE), "ese pe equis"),
    (re.compile(r"(?<![\w])(?:U\s+S\s+(?:treinta|30)|US\s*(?:treinta|30)|US30)(?![\w])", re.IGNORECASE), "u ese treinta"),
    (re.compile(r"(?<![\w])(?:A\s+T\s+M|ATM)(?![\w])", re.IGNORECASE), "a te eme"),
    (re.compile(r"(?<![\w])(?:V\s+G|VG)(?![\w])", re.IGNORECASE), "ve ge"),
    (re.compile(r"(?<![\w])(?:NAS\s+100|NASDAQ\s+(?:cien|100))(?![\w])", re.IGNORECASE), "Nas cien"),
)


def phoneticize_spanish_tickers(text: str) -> str:
    """Rewrite ticker spellings into Spanish phonetic words for TTS only."""
    out = text or ""
    for pattern, repl in SPANISH_TTS_TICKER_PHONETICS:
        out = pattern.sub(repl, out)
    return out


def sanitize_spanish_tts(text: str) -> str:
    """Speak tickers with Spanish letter names (SPX -> 'ese pe equis', ATM -> 'a te eme')
    and standalone X as 'equis' so Edge TTS does not read it as a Roman numeral."""
    return SPANISH_TTS_X_RE.sub("equis", phoneticize_spanish_tickers(text or ""))


def restore_spanish_x_captions(words: list[tuple[float, float, str]]) -> list[tuple[float, float, str]]:
    """Keep karaoke readable as X even after TTS spoke 'equis'."""
    out = []
    for start, end, word in words:
        token = word or ""
        core = re.sub(r"^[^\w]+|[^\w]+$", "", token)
        if core.lower() == "equis":
            lead = token[: len(token) - len(token.lstrip("¿¡\"'("))]
            tail = token[len(token.rstrip(".,;:!?\"')")) :]
            out.append((start, end, f"{lead}X{tail}"))
        else:
            out.append((start, end, word))
    return out


def restore_punct(text: str, words: list[tuple[float, float, str]]) -> list[tuple[float, float, str]]:
    toks = text.split()
    out, j = [], 0
    for s, e, w in words:
        punct_lead, punct_tail, matched = "", "", None
        while j < len(toks):
            tk = toks[j]
            j += 1
            if _norm_word(tk) == _norm_word(w) or (_norm_word(w) and _norm_word(w) in _norm_word(tk)):
                matched = tk
                break
        if matched:
            lead = re.match(r"^[^\w]*", matched).group(0)
            tail = re.search(r"[^\w]*$", matched).group(0)
            punct_lead, punct_tail = lead, tail
        out.append((s, e, punct_lead + w + punct_tail))
    return out


async def tts_words(text: str, voice: str, rate: str, mp3: Path) -> list[tuple[float, float, str]]:
    import edge_tts

    from tts_retry import with_tts_retry

    target = Path(mp3)
    target.parent.mkdir(parents=True, exist_ok=True)

    async def _attempt() -> list[tuple[float, float, str]]:
        comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
        words = []
        with open(target, "wb") as fh:
            async for ch in comm.stream():
                if ch["type"] == "audio":
                    fh.write(ch["data"])
                elif ch["type"] == "WordBoundary":
                    s = ch["offset"] / 1e7
                    d = ch["duration"] / 1e7
                    words.append((s, s + d, ch["text"]))
        return words

    return await with_tts_retry(_attempt)


def _silences(path: Path, noise: str = "-38dB", d: float = 0.08) -> list[tuple[float, float]]:
    proc = subprocess.run(
        [ffmpeg_bin(), "-hide_banner", "-i", str(path), "-af", f"silencedetect=noise={noise}:d={d}", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    st = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", proc.stderr)]
    en = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", proc.stderr)]
    return list(zip(st, en))


def leading_silence_s(path: Path, noise: str = "-42dB", d: float = 0.04) -> float:
    sil = _silences(path, noise=noise, d=d)
    if sil and sil[0][0] <= 0.03:
        return max(0.0, sil[0][1])
    return 0.0


def map_time_through_keeps(t: float, keeps: list[tuple[float, float]]) -> float:
    acc = 0.0
    for start, end in keeps:
        if t < start:
            return acc
        if t <= end:
            return acc + (t - start)
        acc += max(0.0, end - start)
    return acc


def remap_words_through_keeps(
    words: list[tuple[float, float, str]],
    keeps: list[tuple[float, float]],
) -> list[tuple[float, float, str]]:
    out = []
    for start, end, word in words:
        ns = map_time_through_keeps(start, keeps)
        ne = map_time_through_keeps(end, keeps)
        if ne <= ns:
            ne = ns + 0.04
        out.append((ns, ne, word))
    return out


def shift_words(words: list[tuple[float, float, str]], delta: float) -> list[tuple[float, float, str]]:
    if abs(delta) < 1e-4:
        return list(words)
    out = []
    for start, end, word in words:
        ns = max(0.0, start + delta)
        ne = max(ns + 0.03, end + delta)
        out.append((ns, ne, word))
    return out


def scene_window(audio_dur: float, lead: float, pad: float, min_d: float = 0.0) -> float:
    return fr30(max(min_d, float(lead) + float(audio_dur) + float(pad)))


def tts_trimmed(text: str, voice: str, rate: str, mp3: Path, wav: Path, max_pause: float = 0.22, tempo: float = 1.0) -> tuple[float, list]:
    words = asyncio.run(tts_words(text, voice, rate, mp3))
    raw = Path(str(wav) + ".raw.wav")
    run([ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(mp3),
         "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(raw)])
    dur = media_duration(raw)
    sil = _silences(raw)
    keep, cur = [], 0.0
    for s0, e0 in sil:
        if s0 <= 0.02:
            cur = max(e0 - 0.03, 0)
            continue
        if e0 >= dur - 0.02:
            keep.append((cur, min(s0 + 0.08, dur)))
            cur = dur
            break
        if e0 - s0 > max_pause:
            keep.append((cur, s0 + max_pause / 2))
            cur = e0 - max_pause / 2
    if cur < dur:
        keep.append((cur, dur))
    if not keep:
        keep = [(0.0, dur)]
    parts = "".join(f"[0:a]atrim={s0:.3f}:{e0:.3f},asetpts=PTS-STARTPTS[p{i}];" for i, (s0, e0) in enumerate(keep))
    parts += "".join(f"[p{i}]" for i in range(len(keep))) + f"concat=n={len(keep)}:v=0:a=1"
    if abs(tempo - 1) > 1e-3:
        parts += f",atempo={tempo:.4f}"
    parts += "[o]"
    run([ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(raw),
         "-filter_complex", parts, "-map", "[o]", "-c:a", "pcm_s16le", str(wav)])
    raw.unlink(missing_ok=True)
    words = remap_words_through_keeps(words, keep)
    if abs(tempo - 1) > 1e-3:
        words = [(s / tempo, e / tempo, w) for s, e, w in words]
    # Measure leftover head silence, then trim only the tail so karaoke stays locked
    # to WordBoundary times. If a later silenceremove still eats the head, subtract
    # the exact measured lead_trim_s from every timestamp.
    lead_before = leading_silence_s(wav)
    cleaned = Path(str(wav) + ".trim.wav")
    proc = subprocess.run(
        [ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(wav),
         "-af",
         "areverse,silenceremove=start_periods=1:start_threshold=-42dB:start_silence=0.05,areverse",
         "-c:a", "pcm_s16le", str(cleaned)],
        capture_output=True,
    )
    if proc.returncode == 0 and cleaned.exists() and cleaned.stat().st_size > 1000:
        cleaned.replace(wav)
    lead_after = leading_silence_s(wav)
    lead_trim_s = max(0.0, lead_before - lead_after)
    if lead_trim_s > 0.008:
        words = shift_words(words, -lead_trim_s)
        log(f"karaoke lead_trim_s={lead_trim_s:.3f}")
    words = restore_punct(text, words)
    return media_duration(wav), words


def synthesize_voice_words(
    text: str,
    lang: str,
    sources: dict,
    work: Path,
    tag: str,
    rate_override: str | None = None,
) -> tuple[Path, list, str]:
    rate = rate_override or voice_rate(lang)
    last_err = None
    spoken = sanitize_spanish_tts(text) if lang == "es" else text
    candidates = voice_candidates(lang, sources)
    if lang == "en":
        candidates = [VOICE_EN_DEFAULT] * 6
    for voice in candidates:
        mp3 = work / f"{tag}.mp3"
        wav = work / f"{tag}.wav"
        try:
            _, words = tts_trimmed(spoken, voice, rate, mp3, wav)
            if lang == "es":
                words = restore_spanish_x_captions(words)
                # Collapse Spanish phonetic ticker spellings ("ese pe equis",
                # "u ese treinta", "a te eme", "ve ge", "Nas cien"...) back into
                # crisp tickers with the merged (start, end) span.
                import v9_highlights as _v9h  # lazy: v9_highlights imports clip_sync
                words = _v9h.normalize_caption_words(words)
            if wav.exists() and wav.stat().st_size > 1000:
                log(f"voice {voice} {rate}")
                return wav, words, voice
        except Exception as e:
            last_err = e
            log(f"TTS {voice} failed: {e}")
    raise RuntimeError(f"TTS failed: {last_err}")


def synthesize_voice(text: str, lang: str, out_mp3: Path, sources: dict) -> Path | None:
    work = Path(out_mp3).parent
    try:
        wav, _, _ = synthesize_voice_words(text, lang, sources, work, Path(out_mp3).stem)
        run([ffmpeg_bin(), "-y", "-i", str(wav), "-c:a", "libmp3lame", "-q:a", "4", str(out_mp3)])
        return Path(out_mp3)
    except Exception as e:
        log(f"synthesize_voice failed: {e}")
        return None


def _sfx_ready(path: Path, min_size: int = 100) -> bool:
    return path.exists() and path.stat().st_size > min_size


def ensure_audio_assets(
    work: Path,
    seed: str | None = None,
    beat: str | None = None,
) -> tuple[Path, Path, Path, Path, Path]:
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    synth = work / "bg_beat.wav"
    whoosh = work / "whoosh.wav"
    pop = work / "pop.wav"
    riser = work / "riser.wav"
    bass_hit = work / "bass_hit.wav"
    sfx_ready = all(_sfx_ready(p) for p in (whoosh, pop, riser, bass_hit))
    if not sfx_ready or not _sfx_ready(synth, 1000):
        proc = subprocess.run(
            [sys.executable, str(MAKE_AUDIO), "--out-dir", str(work)],
            capture_output=True, text=True, timeout=120,
        )
        if proc.returncode != 0 or not all(_sfx_ready(p) for p in (whoosh, pop, riser, bass_hit)):
            raise RuntimeError(f"make_audio failed: {(proc.stderr or proc.stdout)[-400:]}")
    music = pick_background_beat(seed=seed, override=beat)
    if music is None:
        if not _sfx_ready(synth, 1000):
            raise RuntimeError("no CC0 background beat and synthesized fallback is missing")
        log("CC0 beats missing; falling back to synthesized bg_beat.wav")
        music = synth
    else:
        log(f"background beat {music.name}")
    return music, whoosh, pop, riser, bass_hit


def lufs(path: Path) -> float:
    proc = subprocess.run(
        [ffmpeg_bin(), "-hide_banner", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", proc.stderr)
    return float(found[-1]) if found else -16.0


def measure_loudness(path: Path) -> dict:
    proc = subprocess.run(
        [ffmpeg_bin(), "-hide_banner", "-i", str(path),
         "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    blob = proc.stderr[proc.stderr.rfind("{"): proc.stderr.rfind("}") + 1]
    return json.loads(blob)


def loudnorm_filter(path: Path, label_in: str, label_out: str) -> str:
    m = measure_loudness(path)
    return (
        f"{label_in}loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
        f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,"
        f"aresample=48000{label_out}"
    )


# ------------------------------------------------------------------ captions
def group_phrases(words, max_words=4, max_chars=24, max_gap=0.9):
    phrases, cur = [], []
    for i, (s, e, w) in enumerate(words):
        cur.append((s, e, w))
        chars = sum(len(x[2]) + 1 for x in cur)
        nxt_gap = (words[i + 1][0] - e) if i + 1 < len(words) else 99
        if re.search(r"[.!?,;:]$", w) or len(cur) >= max_words or chars >= max_chars or nxt_gap > max_gap:
            phrases.append(cur)
            cur = []
    if cur:
        phrases.append(cur)
    merged = []
    for ph in phrases:
        if (
            len(ph) == 1 and merged and not re.search(r"[.!?,;:]$", merged[-1][-1][2])
            and len(merged[-1]) < max_words + 1
            and sum(len(x[2]) + 1 for x in merged[-1] + ph) <= max_chars + 6
        ):
            merged[-1] = merged[-1] + ph
        else:
            merged.append(ph)
    # keep phrases in the 2–5 word band when possible
    return [ph[:5] for ph in merged if ph]


def ass_time(t: float) -> str:
    t = max(t, 0)
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def ass_escape(s: str) -> str:
    return s.replace("{", "(").replace("}", ")").replace("\\", "/")


def _ass_seconds(stamp: str) -> float:
    h, m, s = stamp.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def hide_ass_windows(path: Path, windows: list[tuple[float, float]]) -> Path:
    path = Path(path)
    if not windows:
        return path
    kept = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("Dialogue:") and ",Cap," in line:
            parts = line.split(",")
            start, end = _ass_seconds(parts[1]), _ass_seconds(parts[2])
            if any(end > a - 0.02 and start < b + 0.02 for a, b in windows):
                continue
        kept.append(line)
    path.write_text("\n".join(kept) + "\n", encoding="utf-8")
    return path


def build_ass(path: Path, phrases, footer: str, duration: float, caption_y: int = 1480) -> Path:
    font_name = "Archivo Black"
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {VW}
PlayResY: {VH}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font_name},84,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,8,4,2,70,70,480,1
Style: Foot,{font_name},{FOOTER_SIZE},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,5,2,2,60,60,150,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = [f"Dialogue: 0,{ass_time(0)},{ass_time(duration)},Foot,,0,0,0,,{ass_escape(footer)}"]
    yellow = "&H0000D6FF&"
    for pi, ph in enumerate(phrases):
        p_start = ph[0][0] if pi == 0 else max(ph[0][0] - 0.05, phrases[pi - 1][-1][1])
        p_end = phrases[pi + 1][0][0] - 0.05 if pi + 1 < len(phrases) else min(ph[-1][1] + 0.45, duration)
        p_end = max(p_end, ph[-1][1])
        if p_end - p_start < 0.08:
            p_end = min(duration, p_start + 0.08)
        for wi, (s, e, w) in enumerate(ph):
            a = p_start if wi == 0 else s
            b = ph[wi + 1][0] if wi + 1 < len(ph) else p_end
            if b <= a:
                b = a + 0.05
            parts = []
            for j, (_, _, ww) in enumerate(ph):
                t = ass_escape(ww.upper())
                parts.append(f"{{\\c{yellow}}}{t}{{\\c&H00FFFFFF&}}" if j == wi else t)
            ev.append(
                f"Dialogue: 1,{ass_time(a)},{ass_time(b)},Cap,,0,0,0,,"
                f"{{\\pos({VW // 2},{caption_y})}}"
                + " ".join(parts)
            )
    path = Path(path)
    path.write_text(header + "\n".join(ev) + "\n", encoding="utf-8")
    return path


def ass_without_footer(src: Path, dest: Path | None = None) -> Path:
    src = Path(src)
    dest = Path(dest or src.with_name(src.stem + "_burn.ass"))
    kept = [line for line in src.read_text(encoding="utf-8").splitlines() if ",Foot," not in line]
    dest.write_text("\n".join(kept) + "\n", encoding="utf-8")
    return dest


def parse_ass_captions(path: Path) -> list[tuple[float, float, str]]:
    events = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.startswith("Dialogue:") or ",Cap," not in line:
            continue
        parts = line.split(",", 9)
        if len(parts) < 10:
            continue
        text = re.sub(r"\{[^}]*\}", "", parts[9])
        events.append((_ass_seconds(parts[1]), _ass_seconds(parts[2]), text))
    return events


def ffmpeg_escape(path: Path | str) -> str:
    return str(path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


# ------------------------------------------------------------------ yt-dlp clip path
def ytdlp_bin() -> str | None:
    return which("yt-dlp")


def write_cookies_file(work: Path | None = None) -> Path | None:
    raw = (os.environ.get("YT_COOKIES_TXT") or "").strip()
    if not raw:
        return None
    folder = Path(work) if work else Path(tempfile.mkdtemp(prefix="m930-cookies-"))
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "yt_cookies.txt"
    path.write_text(raw if raw.endswith("\n") else raw + "\n", encoding="utf-8")
    return path


def ytdlp_common_args(work: Path | None = None) -> list[str]:
    args = ["--extractor-args", YTDLP_PLAYER_CLIENTS, "--no-warnings"]
    cookies = write_cookies_file(work)
    if cookies:
        args.extend(["--cookies", str(cookies)])
    return args


def download_video(url: str, work: Path) -> tuple[Path, Path | None]:
    binary = ytdlp_bin()
    if not binary:
        raise RuntimeError("yt-dlp is not installed")
    work.mkdir(parents=True, exist_ok=True)
    outtmpl = str(work / "source.%(ext)s")
    cmd = [
        binary, "-f", "bv*[height<=1080]+ba/b[height<=1080]/b",
        "--merge-output-format", "mp4",
        "--write-auto-subs", "--write-subs",
        "--sub-langs", "es.*,en.*,es,en",
        "--convert-subs", "srt",
        "--no-playlist",
        *ytdlp_common_args(work),
        "-o", outtmpl,
        url,
    ]
    proc = subprocess.run(cmd, timeout=240, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"yt-dlp download failed: {proc.stderr[-500:]}")
    videos = sorted(work.glob("source.*"))
    video = next((p for p in videos if p.suffix.lower() in {".mp4", ".mkv", ".webm"}), None)
    if not video:
        raise RuntimeError("download produced no video file")
    subs = next((p for p in work.glob("source*.srt")), None)
    return video, subs


def extract_pcm(video: Path, sr: int = 16000) -> array.array:
    proc = subprocess.run(
        [ffmpeg_bin(), "-i", str(video), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
        timeout=120, capture_output=True,
    )
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError("ffmpeg audio extract failed")
    samples = array.array("h")
    samples.frombytes(proc.stdout)
    return samples


def pick_energy_window(samples: array.array, sr: int, duration: float, clip_len: float) -> float:
    if duration <= clip_len + 0.5:
        return 0.0
    hop = int(sr * 0.5)
    win = int(sr * clip_len)
    if win <= 0 or len(samples) < win:
        return 0.0
    start_i = int(sr * 4) if duration > clip_len + 12 else 0
    end_i = len(samples) - win - (int(sr * 3) if duration > clip_len + 12 else 0)
    end_i = max(start_i, end_i)
    best_i, best_e = start_i, -1.0
    i = start_i
    while i <= end_i:
        chunk = samples[i:i + win]
        if not chunk:
            break
        acc = 0.0
        step = max(1, len(chunk) // 4000)
        n = 0
        for s in chunk[::step]:
            acc += float(s) * float(s)
            n += 1
        energy = acc / max(1, n)
        if energy > best_e:
            best_e, best_i = energy, i
        i += hop
    return best_i / sr


def slice_srt(src: Path, start: float, duration: float, dest: Path) -> Path | None:
    if not src or not Path(src).exists():
        return None
    text = Path(src).read_text(encoding="utf-8", errors="replace")
    blocks = text.replace("\r\n", "\n").split("\n\n")
    out = []
    idx = 1

    def parse_ts(ts: str) -> float:
        ts = ts.replace(",", ".")
        parts = ts.split(":")
        if len(parts) != 3:
            return 0.0
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])

    def fmt(t: float) -> str:
        t = max(0.0, t)
        h = int(t // 3600)
        m = int((t % 3600) // 60)
        s = t % 60
        return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", ",")

    end = start + duration
    for block in blocks:
        lines = [ln for ln in block.split("\n") if ln.strip()]
        if len(lines) < 2:
            continue
        stamp = lines[1] if "-->" in lines[1] else (lines[0] if "-->" in lines[0] else "")
        if "-->" not in stamp:
            continue
        a, b = [x.strip() for x in stamp.split("-->")]
        t0, t1 = parse_ts(a.split()[0]), parse_ts(b.split()[0])
        if t1 < start or t0 > end:
            continue
        body = lines[2:] if "-->" in lines[1] else lines[1:]
        ns, ne = max(0.0, t0 - start), min(duration, t1 - start)
        if ne - ns < 0.05:
            continue
        out.append(f"{idx}\n{fmt(ns)} --> {fmt(ne)}\n" + "\n".join(body))
        idx += 1
    if not out:
        return None
    dest.write_text("\n\n".join(out) + "\n", encoding="utf-8")
    return dest


def probe_video_size(path: Path) -> tuple[int, int]:
    info = ffprobe_info(path)
    return info["width"] or 1920, info["height"] or 1080


def layout_filter(src_w: int, src_h: int, crop_bottom: int = 0) -> tuple[str, int, int]:
    ch = max(2, src_h - crop_bottom)
    fg_h = int(round(VW * ch / max(src_w, 1) / 2) * 2)
    fg_y = 470
    filt = (
        f"[0:v]crop={src_w}:{ch}:0:0,split=2[fgsrc][bgsrc];"
        f"[bgsrc]crop=iw:ih-70:0:0,scale={VW}:{VH}:force_original_aspect_ratio=increase,crop={VW}:{VH},boxblur=28:3,"
        f"eq=brightness=-0.10:saturation=1.15[bg];"
        f"[fgsrc]scale={VW}:{fg_h}:flags=lanczos,unsharp=5:5:0.6[fg];"
        f"[bg][fg]overlay=0:{fg_y},"
        f"drawbox=x=0:y={fg_y - 4}:w={VW}:h=4:color={GOLD_BAR}@0.9:t=fill,"
        f"drawbox=x=0:y={fg_y + fg_h}:w={VW}:h=4:color={GOLD_BAR}@0.9:t=fill[lay]"
    )
    return filt, fg_y, fg_h


def _subpixel_zoom(im: Image.Image, zoom: float) -> Image.Image:
    zoom = max(float(zoom), 1.0)
    if abs(zoom - 1.0) < 1e-6:
        return im
    width, height = im.size
    cx, cy = width / 2.0, height / 2.0
    inv = 1.0 / zoom
    return im.transform(
        (width, height),
        Image.AFFINE,
        (inv, 0.0, cx - cx * inv, 0.0, inv, cy - cy * inv),
        resample=Image.BICUBIC,
    )


def _fade_overlay(overlay: Image.Image, alpha: float) -> Image.Image:
    if alpha >= 0.999:
        return overlay
    faded = overlay.copy()
    channel = faded.split()[-1].point(lambda px: int(px * max(0.0, min(1.0, alpha))))
    faded.putalpha(channel)
    return faded


def _character_segment(
    plate_png: Path,
    overlay_png: Path,
    dur: float,
    out: Path,
    zoom: float = 0.06,
    static_png: Path | None = None,
    animate: bool = True,
) -> Path:
    n = max(int(round(dur * FPS)), 1)
    plate = Image.open(plate_png).convert("RGB")
    if plate.size != (VW, VH):
        plate = plate.resize((VW, VH), Image.LANCZOS)
    overlay = Image.open(overlay_png).convert("RGBA")
    static = Image.open(static_png).convert("RGBA") if static_png else None
    cmd = [
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{VW}x{VH}", "-r", str(FPS), "-i", "pipe:0",
        "-frames:v", str(n),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-profile:v", "high",
        "-r", str(FPS), "-pix_fmt", "yuv420p", str(out),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        assert proc.stdin is not None
        for i in range(n):
            t = i / FPS
            z = 1.0 + float(zoom) * (i / max(n - 1, 1))
            frame = _subpixel_zoom(plate, z).convert("RGBA")
            ov = overlay
            dy = 0.0
            if animate:
                progress = min(1.0, t / ANIM_S) if ANIM_S > 0 else 1.0
                ov = _fade_overlay(overlay, progress)
                dy = 22.0 * (1.0 - progress)
            frame.alpha_composite(ov, (0, int(round(dy))))
            if static:
                frame.alpha_composite(static)
            proc.stdin.write(frame.convert("RGB").tobytes())
        proc.stdin.close()
        rc = proc.wait(timeout=180)
        if rc != 0:
            err = (proc.stderr.read() if proc.stderr else b"").decode("utf-8", "replace")[-700:]
            raise RuntimeError(f"character segment failed: {err}")
    except Exception:
        if proc.poll() is None:
            proc.kill()
        raise
    return out


def extract_audio_wav(src: Path, dest: Path) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    run([
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src), "-vn", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(dest),
    ])
    return dest


def clip_scene_duration(path: Path) -> float:
    info = ffprobe_info(path)
    video_d = float(info.get("duration") or 0.0)
    audio_d = 0.0
    try:
        proc = run([
            ffprobe_bin(), "-v", "error", "-select_streams", "a:0",
            "-show_entries", "stream=duration", "-of", "default=nw=1:nk=1", str(path),
        ], timeout=30)
        audio_d = float((proc.stdout.decode("utf-8") or "0").strip() or 0)
    except Exception:
        audio_d = 0.0
    raw = max(video_d, audio_d, 0.1)
    frames = max(1, int(math.ceil(raw * FPS - 1e-6)))
    return frames / FPS


def _video_character_segment(
    src: Path,
    overlay_png: Path,
    dur: float,
    out: Path,
    loop: bool = False,
    static_png: Path | None = None,
    animate: bool = True,
) -> Path:
    n = max(int(round(dur * FPS)), 1)
    src_d = float(ffprobe_info(src).get("duration") or 0.0)
    fade = f"format=rgba,fade=t=in:st=0:d={ANIM_S:.2f}:alpha=1" if animate else "format=rgba"
    inputs: list[str] = []
    if loop:
        inputs.extend(["-stream_loop", "-1"])
    inputs.extend(["-i", str(src), "-loop", "1", "-framerate", str(FPS), "-i", str(overlay_png)])
    pad = ""
    if not loop and src_d > 0 and src_d + (1 / FPS) < dur:
        pad = f",tpad=stop_mode=clone:stop_duration={max(dur - src_d, 0):.3f}"
    fc = (
        f"[0:v]scale={VW}:{VH}:force_original_aspect_ratio=increase,crop={VW}:{VH},"
        f"fps={FPS},setsar=1{pad},format=yuv420p[base];"
        f"[1:v]{fade}[ov];"
        f"[base][ov]overlay=0:0:format=auto[v1]"
    )
    current = "v1"
    next_idx = 2
    if static_png:
        inputs.extend(["-loop", "1", "-framerate", str(FPS), "-i", str(static_png)])
        fc += f";[{next_idx}:v]format=rgba[ft];[{current}][ft]overlay=0:0:format=auto[v2]"
        current = "v2"
    fc += f";[{current}]fps={FPS},format=yuv420p,setsar=1[v]"
    run([
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        *inputs,
        "-filter_complex", fc, "-map", "[v]", "-an",
        "-frames:v", str(n), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-profile:v", "high", "-r", str(FPS), "-pix_fmt", "yuv420p", str(out),
    ], timeout=180)
    return out


def assemble_delayed_voices(
    parts: list[tuple[Path, float]],
    total: float,
    out: Path,
) -> Path:
    if not parts:
        raise RuntimeError("assemble_delayed_voices needs at least one voice part")
    inputs: list[str] = []
    filters: list[str] = []
    labels: list[str] = []
    for i, (wav, delay) in enumerate(parts):
        inputs.extend(["-i", str(wav)])
        ms = int(round(max(0.0, delay) * 1000))
        voice_d = media_duration(wav)
        filters.append(
            f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,"
            f"afade=t=in:st=0:d={VO_FADE_IN_S:.3f},"
            f"afade=t=out:st={max(voice_d - VO_FADE_OUT_S, 0):.3f}:d={VO_FADE_OUT_S:.3f},"
            f"adelay={ms}|{ms}[v{i}]"
        )
        labels.append(f"[v{i}]")
    filters.append(
        "".join(labels)
        + f"amix=inputs={len(labels)}:normalize=0:duration=longest,apad,atrim=0:{total:.3f}[a]"
    )
    run([
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        *inputs, "-filter_complex", ";".join(filters), "-map", "[a]",
        "-c:a", "pcm_s16le", str(out),
    ], timeout=60)
    return out


def render_clip_body(
    video: Path,
    start: float,
    duration: float,
    ass_path: Path,
    voice_wav: Path,
    lang: str,
    out_mp4: Path,
) -> Path:
    src_w, src_h = probe_video_size(video)
    crop_bottom = 120 if src_h >= 720 else 0
    lay, _, _ = layout_filter(src_w, src_h, crop_bottom)
    ass_esc = ffmpeg_escape(ass_path)
    fonts_esc = ffmpeg_escape(FONT_PATH.parent)
    fc = (
        f"{lay};[lay]ass='{ass_esc}':fontsdir='{fonts_esc}',format=yuv420p,fps={FPS}[v];"
    )
    if lang == "es":
        fc += (
            f"[1:a]aresample=48000,aformat=channel_layouts=stereo,loudnorm=I=-14:TP=-1.5,"
            f"afade=t=in:st=0:d={VO_FADE_IN_S:.3f},afade=t=out:st={max(duration - VO_FADE_OUT_S, 0):.3f}:d={VO_FADE_OUT_S:.3f}[vo];"
            "[0:a]volume=0.04,highpass=f=120,lowpass=f=5000,aresample=48000,aformat=channel_layouts=stereo[bed];"
            "[vo][bed]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.89[a]"
        )
        maps_audio = ["-map", "[a]"]
        inputs = ["-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", str(video), "-i", str(voice_wav)]
    else:
        fc += "[0:a]aresample=48000,aformat=channel_layouts=stereo,loudnorm=I=-14:TP=-1.5[a]"
        maps_audio = ["-map", "[a]"]
        inputs = ["-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", str(video)]
    cmd = [
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        *inputs,
        "-filter_complex", fc, "-map", "[v]", *maps_audio,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-profile:v", "high", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-t", f"{duration:.3f}", "-movflags", "+faststart", str(out_mp4),
    ]
    proc = subprocess.run(cmd, timeout=240, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"clip body failed: {proc.stderr.decode('utf-8', 'replace')[-700:]}")
    return out_mp4


def find_risk_window(words: list, body_d: float, lang: str, lead: float = BODY_LEAD_S) -> tuple[float, float]:
    start_keys = ("arriesga",) if lang == "es" else ("risk",)
    end_keys = ("operacion",) if lang == "es" else ("trade",)
    start_hit = None
    end_hit = None
    for start, end, word in words:
        token = _norm_word(word)
        if start_hit is None and any(token.startswith(_norm_word(k)) for k in start_keys):
            start_hit = (start, end, word)
            continue
        if start_hit is not None and any(token.startswith(_norm_word(k)) or _norm_word(k) in token for k in end_keys):
            end_hit = (start, end, word)
            break
    next_after = None
    if start_hit:
        ch_s = lead + start_hit[0]
        ch_e = lead + (end_hit[1] if end_hit else start_hit[1])
        anchor_end = end_hit[1] if end_hit else start_hit[1]
        for start, _end, _word in words:
            if start >= anchor_end - 1e-3:
                next_after = start
                break
    else:
        ch_s = max(0.8, body_d * 0.46)
        ch_e = ch_s + 2.8
    if ch_e - ch_s < CHAR_CUT_MIN:
        ch_e = ch_s + CHAR_CUT_MIN
    if next_after is not None:
        ch_e = min(ch_e, lead + next_after - 0.02)
    # Keep the interrupt on the spoken risk phrase. Extend rather than sliding later words.
    if ch_e > body_d - 0.45:
        ch_e = body_d - 0.45
        ch_s = max(0.4, ch_e - max(CHAR_CUT_MIN, ch_e - ch_s))
    min_cut = CHAR_CUT_MIN
    if next_after is not None:
        room = (lead + next_after - 0.02) - ch_s
        min_cut = min(CHAR_CUT_MIN, max(1.8, room))
    ch_s = fr30(max(0.3, ch_s))
    ch_e = fr30(min(body_d - 0.3, max(ch_s + min_cut, ch_e)))
    if next_after is not None:
        ch_e = min(ch_e, fr30(lead + next_after - 0.02))
        if ch_e <= ch_s + 0.4:
            ch_e = fr30(min(body_d - 0.3, ch_s + CHAR_CUT_MIN))
    return ch_s, ch_e


def _chart_zoom_filter(duration: float, src_w: int, src_h: int) -> str:
    n = max(int(round(float(duration) * FPS)), 1)
    up_w, up_h = src_w * CHART_ZOOM_SUPER, src_h * CHART_ZOOM_SUPER
    zoom_span = CHART_ZOOM_END - 1.0
    return (
        f"fps={FPS},scale={up_w}:{up_h}:flags=lanczos,"
        f"zoompan=z='1+{zoom_span:.4f}*on/{max(n - 1, 1)}':"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={up_w}x{up_h}:fps={FPS},"
        f"scale={src_w}:{src_h}:flags=lanczos,setsar=1"
    )


def _chart_static_filter(src_w: int, src_h: int) -> str:
    return f"fps={FPS},scale={src_w}:{src_h}:flags=lanczos,setsar=1"


def _render_chart_cut(src: Path, duration: float, out: Path, smooth_zoom: bool = True) -> Path:
    info = ffprobe_info(src)
    src_w, src_h = info["width"] or 1080, info["height"] or 492
    n = int(round(duration * FPS))
    vf = _chart_zoom_filter(duration, src_w, src_h) if smooth_zoom else _chart_static_filter(src_w, src_h)
    try:
        run([
            ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
            "-stream_loop", "-1", "-i", str(src), "-an", "-vf", vf,
            "-frames:v", str(n), "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
            "-pix_fmt", "yuv420p", "-r", str(FPS), str(out),
        ], timeout=90)
    except Exception as e:
        if not smooth_zoom:
            raise
        log(f"chart 3x zoom fallback to static frame: {e}")
        return _render_chart_cut(src, duration, out, smooth_zoom=False)
    return out


def _layout_chart_clip(
    chart_mp4: Path,
    badge_png: Path,
    duration: float,
    out: Path,
    animate_badge: bool,
    footer_png: Path | None = None,
    theme: dict | None = None,
    cards: list[tuple[Path, float, float]] | None = None,
) -> Path:
    info = ffprobe_info(chart_mp4)
    src_w, src_h = info["width"] or 1080, info["height"] or 492
    crop_l = min(CHART_CROP_LEFT, max(src_w - 2, 0))
    crop_t = min(CHART_CROP_TOP, max(src_h - 2, 0))
    crop_w = max(2, src_w - crop_l)
    crop_h = max(2, src_h - crop_t)
    fg_h = int(round(VW * crop_h / max(crop_w, 1) / 2) * 2)
    fg_y = CHART_FG_Y
    theme = _theme_or_default(theme)
    rim = theme["accent_hex"]
    fade = f"format=rgba,fade=t=in:st=0:d={ANIM_S:.2f}:alpha=1" if animate_badge else "format=rgba"
    slide = (
        f"overlay=0:'if(lt(t,{ANIM_S:.2f}),-18*(1-t/{ANIM_S:.2f}),0)':format=auto"
        if animate_badge else "overlay=0:0:format=auto"
    )
    crop = f"crop={crop_w}:{crop_h}:{crop_l}:{crop_t}"
    lay = (
        f"[0:v]split=2[fgsrc][bgsrc];"
        f"[bgsrc]{crop},scale={VW}:{VH}:force_original_aspect_ratio=increase,crop={VW}:{VH},boxblur=28:3,"
        f"eq=brightness=-0.10:saturation=1.15[bg];"
        f"[fgsrc]{crop},scale={VW}:{fg_h}:flags=lanczos,eq=gamma=1.5:contrast=1.12:saturation=1.35,unsharp=5:5:1.0[fg];"
        f"[bg][fg]overlay=0:{fg_y},"
        f"drawbox=x=0:y={fg_y}:w={VW}:h={fg_h}:color={rim}@0.95:t={CHART_RIM_PX}[lay0];"
        f"[1:v]{fade}[bd];"
        f"[lay0][bd]{slide}[lay1]"
    )
    inputs = [
        "-i", str(chart_mp4),
        "-loop", "1", "-framerate", str(FPS), "-i", str(badge_png),
    ]
    next_idx = 2
    current = "lay1"
    if footer_png:
        lay += f";[{next_idx}:v]format=rgba[ft];[{current}][ft]overlay=0:0:format=auto[layf]"
        inputs.extend(["-loop", "1", "-framerate", str(FPS), "-i", str(footer_png)])
        current = "layf"
        next_idx += 1
    for i, (card_png, start, end) in enumerate(cards or []):
        pop = STAT_CARD_POP_S
        fade_out_at = max(start, end - 0.12)
        lay += (
            f";[{next_idx}:v]format=rgba,"
            f"fade=t=in:st={start:.3f}:d={pop:.2f}:alpha=1,"
            f"fade=t=out:st={fade_out_at:.3f}:d=0.12:alpha=1[cd{i}];"
            f"[{current}][cd{i}]overlay=0:"
            f"'if(lt(t,{start + pop:.3f}),{18 * (1 - 0)}*(1-max(t-{start:.3f},0)/{pop:.2f}),0)':"
            f"enable='between(t,{start:.3f},{end:.3f})':format=auto[lc{i}]"
        )
        inputs.extend(["-loop", "1", "-framerate", str(FPS), "-i", str(card_png)])
        current = f"lc{i}"
        next_idx += 1
    lay += f";[{current}]fps={FPS},setsar=1,format=yuv420p[v]"
    run([
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        *inputs,
        "-filter_complex", lay, "-map", "[v]", "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-r", str(FPS),
        "-pix_fmt", "yuv420p", "-t", f"{duration:.3f}", str(out),
    ], timeout=180)
    return out


def _layout_split_chart_clip(
    chart_mp4: Path,
    badge_png: Path,
    duration: float,
    out: Path,
    animate_badge: bool,
    footer_png: Path | None = None,
    theme: dict | None = None,
    cards: list[tuple[Path, float, float]] | None = None,
    focus_loop: Path | None = None,
) -> Path:
    info = ffprobe_info(chart_mp4)
    src_w, src_h = info["width"] or 1080, info["height"] or 492
    crop_l = min(CHART_CROP_LEFT, max(src_w - 2, 0))
    crop_t = min(SPLIT_CHART_CROP_TOP, max(src_h - 2, 0))
    crop_r = min(SPLIT_CHART_CROP_RIGHT, max(src_w - crop_l - 2, 0))
    crop_w = max(2, src_w - crop_l - crop_r)
    crop_h = max(2, src_h - crop_t)
    theme = _theme_or_default(theme)
    rim = theme["accent_hex"]
    fade = f"format=rgba,fade=t=in:st=0:d={ANIM_S:.2f}:alpha=1" if animate_badge else "format=rgba"
    slide = (
        f"overlay=0:'if(lt(t,{ANIM_S:.2f}),-18*(1-t/{ANIM_S:.2f}),0)':format=auto"
        if animate_badge else "overlay=0:0:format=auto"
    )
    crop = f"crop={crop_w}:{crop_h}:{crop_l}:{crop_t}"
    focus = Path(focus_loop or character_video_path(LOOP_OFFICE_FOCUS))
    lay = (
        f"[0:v]{crop},scale={VW}:{SPLIT_TOP_H}:force_original_aspect_ratio=increase,"
        f"crop={VW}:{SPLIT_TOP_H},eq=gamma=1.5:contrast=1.12:saturation=1.35,unsharp=5:5:1.0[top];"
        f"[1:v]crop={VW}:{SPLIT_BOTTOM_H}:0:{SPLIT_CHAR_CROP_Y},scale={VW}:{SPLIT_BOTTOM_H}:flags=lanczos,setsar=1[bot];"
        f"color=c=black:s={VW}x{VH}:d={duration:.3f}:r={FPS}[base];"
        f"[base][top]overlay=0:0[layt];"
        f"[layt][bot]overlay=0:{SPLIT_BOTTOM_Y}[layb];"
        f"[layb]drawbox=x=0:y={SPLIT_TOP_H}:w={VW}:h={SPLIT_DIVIDER_H}:color={rim}@0.98:t=fill[lay0];"
        f"[2:v]{fade}[bd];"
        f"[lay0][bd]{slide}[lay1]"
    )
    inputs = [
        "-i", str(chart_mp4),
        "-stream_loop", "-1", "-i", str(focus),
        "-loop", "1", "-framerate", str(FPS), "-i", str(badge_png),
    ]
    next_idx = 3
    current = "lay1"
    scrim_png = out.with_name(out.stem + "_scrim.png")
    _scrim_overlay(start_y=1280, strength=210).save(scrim_png)
    lay += f";[{next_idx}:v]format=rgba[sc];[{current}][sc]overlay=0:0:format=auto[lays]"
    inputs.extend(["-loop", "1", "-framerate", str(FPS), "-i", str(scrim_png)])
    current = "lays"
    next_idx += 1
    if footer_png:
        lay += f";[{next_idx}:v]format=rgba[ft];[{current}][ft]overlay=0:0:format=auto[layf]"
        inputs.extend(["-loop", "1", "-framerate", str(FPS), "-i", str(footer_png)])
        current = "layf"
        next_idx += 1
    for i, (card_png, start, end) in enumerate(cards or []):
        pop = STAT_CARD_POP_S
        fade_out_at = max(start, end - 0.12)
        lay += (
            f";[{next_idx}:v]format=rgba,"
            f"fade=t=in:st={start:.3f}:d={pop:.2f}:alpha=1,"
            f"fade=t=out:st={fade_out_at:.3f}:d=0.12:alpha=1[cd{i}];"
            f"[{current}][cd{i}]overlay=0:"
            f"'if(lt(t,{start + pop:.3f}),18*(1-max(t-{start:.3f},0)/{pop:.2f}),0)':"
            f"enable='between(t,{start:.3f},{end:.3f})':format=auto[lc{i}]"
        )
        inputs.extend(["-loop", "1", "-framerate", str(FPS), "-i", str(card_png)])
        current = f"lc{i}"
        next_idx += 1
    lay += f";[{current}]fps={FPS},setsar=1,format=yuv420p[v]"
    run([
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        *inputs,
        "-filter_complex", lay, "-map", "[v]", "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-r", str(FPS),
        "-pix_fmt", "yuv420p", "-t", f"{duration:.3f}", str(out),
    ], timeout=180)
    return out


def _render_broll_cutaway(
    src: Path,
    duration: float,
    out: Path,
    footer_png: Path,
) -> Path:
    n = max(int(round(duration * FPS)), 1)
    scrim_png = out.with_name(out.stem + "_scrim.png")
    _scrim_overlay(start_y=1280, strength=214).save(scrim_png)
    run([
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-stream_loop", "-1", "-i", str(src),
        "-loop", "1", "-framerate", str(FPS), "-i", str(scrim_png),
        "-loop", "1", "-framerate", str(FPS), "-i", str(footer_png),
        "-filter_complex",
        f"[0:v]scale={VW}:{VH}:force_original_aspect_ratio=increase,crop={VW}:{VH},"
        f"fps={FPS},setsar=1,format=yuv420p[base];"
        f"[1:v]format=rgba[sc];[base][sc]overlay=0:0:format=auto[lays];"
        f"[2:v]format=rgba[ft];[lays][ft]overlay=0:0:format=auto,fps={FPS},format=yuv420p[v]",
        "-map", "[v]", "-an", "-frames:v", str(n),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-r", str(FPS),
        "-pix_fmt", "yuv420p", str(out),
    ], timeout=90)
    return out


def apply_broll_cutaways(
    body_mp4: Path,
    work: Path,
    seed: str | None,
    windows: list[tuple[float, float]],
    footer_png: Path,
    out: Path,
) -> tuple[Path, list[dict]]:
    if not windows or not broll_cutaways_ready():
        return body_mp4, []
    clips = pick_broll_cutaways(seed)
    if len(clips) < len(windows):
        return body_mp4, []
    rendered = []
    meta = []
    for i, ((start, end), clip) in enumerate(zip(windows, clips)):
        cut = work / f"broll_cut_{i}.mp4"
        _render_broll_cutaway(clip, max(0.4, end - start), cut, footer_png)
        rendered.append(cut)
        meta.append({"clip": clip.name, "start": start, "end": end})
    inputs = ["-i", str(body_mp4)]
    fc = "[0:v]fps=30,setsar=1,format=yuv420p[base]"
    current = "base"
    for i, ((start, end), _clip) in enumerate(zip(windows, clips)):
        inputs.extend(["-i", str(rendered[i])])
        fc += (
            f";[{i + 1}:v]fps={FPS},setsar=1,format=yuv420p,setpts=PTS-STARTPTS+{start:.3f}/TB[br{i}];"
            f"[{current}][br{i}]overlay=0:0:enable='between(t,{start:.3f},{end:.3f})':eof_action=pass[ov{i}]"
        )
        current = f"ov{i}"
    fc += f";[{current}]fps={FPS},format=yuv420p[v]"
    run([
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        *inputs, "-filter_complex", fc, "-map", "[v]", "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-r", str(FPS),
        "-pix_fmt", "yuv420p", str(out),
    ], timeout=180)
    return out, meta


def layout_chart_segment(
    chart_mp4: Path,
    badge_png: Path,
    duration: float,
    out: Path,
    animate_badge: bool,
    footer_png: Path | None = None,
    theme: dict | None = None,
    cards: list[tuple[Path, float, float]] | None = None,
    lang: str = "es",
) -> Path:
    if split_screen_ready():
        split_badge = out.with_name(out.stem + "_badge.png")
        _split_ny_badge_overlay(lang, theme=theme).save(split_badge)
        return _layout_split_chart_clip(
            chart_mp4, split_badge, duration, out, animate_badge,
            footer_png=footer_png, theme=theme, cards=cards,
        )
    return _layout_chart_clip(
        chart_mp4, badge_png, duration, out, animate_badge,
        footer_png=footer_png, theme=theme, cards=cards,
    )


def _concat_videos(paths: list[Path], out: Path) -> Path:
    listing = out.with_suffix(".txt")
    listing.write_text("".join(f"file '{p.resolve()}'\n" for p in paths), encoding="utf-8")
    run([
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(listing),
        "-c", "copy", str(out),
    ], timeout=60)
    return out


def _body_chart_sources(
    seed: str | None = None,
    chart_clips: list[Path] | None = None,
) -> tuple[list[Path], bool]:
    synced = [Path(p) for p in (chart_clips or []) if Path(p).exists()]
    if len(synced) >= 2:
        return synced[:2], True
    return broll_order(seed), False


def _chart_source_for_cut(clips: list[Path], index: int, pre_n: int, synced: bool) -> Path:
    if synced and len(clips) >= 2:
        return clips[0] if index < pre_n else clips[1]
    return clips[index % len(clips)]


def render_chart_body(
    lang: str,
    work: Path,
    duration: float,
    ass_path: Path,
    voice_wav: Path,
    out_mp4: Path,
    words: list | None = None,
    seed: str | None = None,
    theme: dict | None = None,
    mid_video: Path | None = None,
    chart_clips: list[Path] | None = None,
    cards_copy: tuple[dict, ...] | list[dict] | None = None,
) -> dict:
    words = words or []
    theme = _theme_or_default(theme)
    clips, synced = _body_chart_sources(seed, chart_clips)
    ch_s, ch_e = find_risk_window(words, duration, lang)
    pre_total = ch_s
    post_total = max(0.4, duration - ch_e)
    pre_durs = split_cut_durations(pre_total, 3)
    post_durs = split_cut_durations(post_total, 2)
    # Keep each chart cut inside the 3.0–3.8 s band when the body window allows it.
    zoomed = []
    pre_n = len(pre_durs)
    for i, dur in enumerate(pre_durs + post_durs):
        src = _chart_source_for_cut(clips, i, pre_n, synced)
        cut = work / f"chart_cut_{i:02d}.mp4"
        _render_chart_cut(src, dur, cut)
        zoomed.append(cut)
    badge_png = work / "ny_badge.png"
    footer_png = work / "body_footer.png"
    _ny_badge_overlay(lang, theme=theme).save(badge_png)
    _footer_overlay(lang).save(footer_png)
    card_copy = tuple(cards_copy) if cards_copy else stat_card_copy(lang)
    card_pngs = []
    card_fn = _split_stat_card_overlay if split_screen_ready() else _stat_card_overlay
    for i, card in enumerate(card_copy):
        path = work / f"stat_card_{i}.png"
        card_fn(card, theme=theme).save(path)
        card_pngs.append(path)
    windows = stat_card_windows(pre_durs, ch_s, ch_e, post_durs, duration)
    pre_cards = []
    post_cards = []
    for start, end, idx in windows:
        if idx < 2:
            pre_cards.append((card_pngs[idx], start, end))
        else:
            post_cards.append((card_pngs[idx], max(0.0, start - ch_e), max(0.2, end - ch_e)))
    pre_silent = work / "charts_pre.mp4"
    post_silent = work / "charts_post.mp4"
    _concat_videos(zoomed[:3], pre_silent)
    _concat_videos(zoomed[3:], post_silent)
    lay_pre = work / "lay_pre.mp4"
    lay_post = work / "lay_post.mp4"
    layout_chart_segment(
        pre_silent, badge_png, pre_total, lay_pre, animate_badge=True,
        footer_png=footer_png, theme=theme, cards=pre_cards, lang=lang,
    )
    layout_chart_segment(
        post_silent, badge_png, post_total, lay_post, animate_badge=False,
        footer_png=footer_png, theme=theme, cards=post_cards, lang=lang,
    )

    overlay_png = work / "mid_overlay.png"
    mid_mp4 = work / "mid.mp4"
    if mid_video and Path(mid_video).exists():
        _talking_mid_overlay(lang, theme=theme).save(overlay_png)
        _video_character_segment(
            Path(mid_video), overlay_png, ch_e - ch_s, mid_mp4,
            loop=True, static_png=footer_png, animate=True,
        )
    else:
        plate_png = work / "mid_plate.png"
        _character_plate(CHAR_DIR / "analytical.png").save(plate_png)
        _mid_overlay(lang, theme=theme).save(overlay_png)
        _character_segment(
            plate_png, overlay_png, ch_e - ch_s, mid_mp4, zoom=0.06, static_png=footer_png, animate=True,
        )

    raw = work / "body_raw.mp4"
    run([
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(lay_pre), "-i", str(mid_mp4), "-i", str(lay_post),
        "-filter_complex",
        f"[0:v]fps={FPS},setsar=1,format=yuv420p[a];"
        f"[1:v]fps={FPS},setsar=1,format=yuv420p[b];"
        f"[2:v]fps={FPS},setsar=1,format=yuv420p[c];"
        f"[a][b][c]concat=n=3:v=1:a=0[v]",
        "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-r", str(FPS), "-pix_fmt", "yuv420p", str(raw),
    ], timeout=180)

    cut_windows = broll_cutaway_windows(pre_total, ch_e, duration)
    raw, cutaway_meta = apply_broll_cutaways(
        raw, work, seed, cut_windows, footer_png, work / "body_broll.mp4",
    )
    hide_ass_windows(ass_path, [(ch_s, ch_e)])
    burn_ass = ass_without_footer(ass_path, work / "body_burn.ass")
    ass_esc = ffmpeg_escape(burn_ass)
    fonts_esc = ffmpeg_escape(FONT_PATH.parent)
    voice_d = media_duration(voice_wav)
    proc = subprocess.run(
        [
            ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(raw), "-i", str(voice_wav),
            "-filter_complex",
            f"[0:v]ass='{ass_esc}':fontsdir='{fonts_esc}',format=yuv420p,fps={FPS}[v];"
            f"[1:a]aresample=48000,aformat=channel_layouts=stereo,"
            f"afade=t=in:st=0:d={VO_FADE_IN_S:.3f},afade=t=out:st={max(voice_d - VO_FADE_OUT_S, 0):.3f}:d={VO_FADE_OUT_S:.3f},"
            f"adelay={int(round(BODY_LEAD_S * 1000))}|{int(round(BODY_LEAD_S * 1000))},"
            f"apad,atrim=0:{duration:.3f}[a]",
            "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-profile:v", "high",
            "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-t", f"{duration:.3f}", "-movflags", "+faststart", str(out_mp4),
        ],
        timeout=180, capture_output=True,
    )
    if proc.returncode != 0:
        raise RuntimeError("chart body failed: " + proc.stderr.decode("utf-8", "replace")[-700:])
    return {
        "char_start": ch_s,
        "char_end": ch_e,
        "cuts": pre_durs + post_durs,
        "broll": [p.name for p in clips[:5]],
        "stat_cards": [(s, e, i) for s, e, i in windows],
        "theme": theme["name"],
        "broll_cutaways": cutaway_meta,
        "split_screen": split_screen_ready(),
        "clip_sync_charts": synced,
    }


def render_en_v8_chart_body(
    lang: str,
    work: Path,
    script: dict,
    sources: dict,
    out_mp4: Path,
    seed: str | None = None,
    theme: dict | None = None,
    cards_copy=None,
) -> dict:
    """English v8 Pro body: split chart/character pre, full-screen muted risk cut, split post. Andrew TTS only."""
    theme = _theme_or_default(theme)
    clips, synced = _body_chart_sources(seed, None)
    pre_text, post_text = script["pre"], script["post"]
    risk_text = "A good trader protects capital first and looks for profits after."
    pre_wav, pre_words, _ = synthesize_voice_words(pre_text, lang, sources, work, "body_pre_vo")
    risk_wav, risk_words, _ = synthesize_voice_words(risk_text, lang, sources, work, "body_risk_vo")
    post_wav, post_words, _ = synthesize_voice_words(post_text, lang, sources, work, "body_post_vo")
    pre_audio = media_duration(pre_wav)
    risk_audio = media_duration(risk_wav)
    post_audio = media_duration(post_wav)
    pre_d = fr30(max(BODY_LEAD_S + pre_audio + 0.28, 3 * CHART_CUT_MIN))
    risk_d = fr30(max(risk_audio + 0.9, 4.2))
    post_d = fr30(max(POST_CUT_LEAD_S + post_audio + BODY_PAD_S, 2 * CHART_CUT_MIN))
    ch_s = pre_d
    ch_e = fr30(pre_d + risk_d)
    body_d = fr30(ch_e + post_d)
    pre_n = pick_chart_cut_count(pre_d, 3)
    post_n = pick_chart_cut_count(post_d, 2)
    pre_durs = split_cut_durations(pre_d, pre_n)
    post_durs = split_cut_durations(post_d, post_n)
    zoomed = []
    for i, dur in enumerate(pre_durs + post_durs):
        src = _chart_source_for_cut(clips, i, pre_n, synced)
        cut = work / f"chart_cut_{i:02d}.mp4"
        _render_chart_cut(src, dur, cut)
        zoomed.append(cut)
    badge_png = work / "ny_badge.png"
    footer_png = work / "body_footer.png"
    _ny_badge_overlay(lang, theme=theme).save(badge_png)
    _footer_overlay(lang).save(footer_png)
    card_copy = tuple(cards_copy) if cards_copy else stat_card_copy(lang)
    card_fn = _split_stat_card_overlay if split_screen_ready() else _stat_card_overlay
    card_pngs = []
    for i, card in enumerate(card_copy):
        path = work / f"stat_card_{i}.png"
        card_fn(card, theme=theme).save(path)
        card_pngs.append(path)
    windows = stat_card_windows(pre_durs, ch_s, ch_e, post_durs, body_d)
    pre_cards, post_cards = [], []
    for start, end, idx in windows:
        if idx < 2:
            pre_cards.append((card_pngs[idx], start, end))
        else:
            post_cards.append((card_pngs[idx], max(0.0, start - ch_e), max(0.2, end - ch_e)))
    pre_silent = work / "charts_pre.mp4"
    post_silent = work / "charts_post.mp4"
    _concat_videos(zoomed[:pre_n], pre_silent)
    _concat_videos(zoomed[pre_n:], post_silent)
    lay_pre = work / "lay_pre.mp4"
    lay_post = work / "lay_post.mp4"
    layout_chart_segment(pre_silent, badge_png, pre_d, lay_pre, animate_badge=True,
                         footer_png=footer_png, theme=theme, cards=pre_cards, lang=lang)
    layout_chart_segment(post_silent, badge_png, post_d, lay_post, animate_badge=False,
                         footer_png=footer_png, theme=theme, cards=post_cards, lang=lang)
    overlay_png = work / "mid_overlay.png"
    _talking_mid_overlay(lang, theme=theme).save(overlay_png)
    mid_mp4 = work / "mid.mp4"
    _video_character_segment(character_video_path(LOOP_ANALYTICAL), overlay_png, risk_d, mid_mp4,
                             loop=True, static_png=footer_png, animate=True)
    raw = work / "body_raw.mp4"
    run([
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(lay_pre), "-i", str(mid_mp4), "-i", str(lay_post),
        "-filter_complex",
        f"[0:v]fps={FPS},setsar=1,format=yuv420p[a];"
        f"[1:v]fps={FPS},setsar=1,format=yuv420p[b];"
        f"[2:v]fps={FPS},setsar=1,format=yuv420p[c];"
        f"[a][b][c]concat=n=3:v=1:a=0[v]",
        "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-r", str(FPS), "-pix_fmt", "yuv420p", str(raw),
    ], timeout=180)
    cut_windows = broll_cutaway_windows(pre_d, ch_e, body_d)
    raw, cutaway_meta = apply_broll_cutaways(raw, work, seed, cut_windows, footer_png, work / "body_broll.mp4")
    risk_lead = max(0.3, (risk_d - risk_audio) / 2)
    pre_shift = [(s + BODY_LEAD_S, e + BODY_LEAD_S, w) for s, e, w in pre_words]
    post_shift = [(s + ch_e + POST_CUT_LEAD_S, e + ch_e + POST_CUT_LEAD_S, w) for s, e, w in post_words]
    phrases = group_phrases(pre_shift + post_shift, max_words=4, max_chars=26)
    caption_y = SPLIT_KARAOKE_Y if split_screen_ready() else 1480
    ass_path = build_ass(work / "body.ass", phrases, footer_text(lang), body_d, caption_y=caption_y)
    hide_ass_windows(ass_path, [(ch_s, ch_e)])
    burn_ass = ass_without_footer(ass_path, work / "body_burn.ass")
    body_wav = work / "body_talk_mix.wav"
    assemble_delayed_voices(
        [(pre_wav, BODY_LEAD_S), (risk_wav, ch_s + risk_lead), (post_wav, ch_e + POST_CUT_LEAD_S)],
        body_d, body_wav,
    )
    ass_esc = ffmpeg_escape(burn_ass)
    fonts_esc = ffmpeg_escape(FONT_PATH.parent)
    proc = subprocess.run(
        [
            ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(raw), "-i", str(body_wav),
            "-filter_complex",
            f"[0:v]ass='{ass_esc}':fontsdir='{fonts_esc}',format=yuv420p,fps={FPS}[v];"
            f"[1:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:{body_d:.3f}[a]",
            "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-profile:v", "high",
            "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-t", f"{body_d:.3f}", "-movflags", "+faststart", str(out_mp4),
        ],
        timeout=180, capture_output=True,
    )
    if proc.returncode != 0:
        raise RuntimeError("english v8 chart body failed: " + proc.stderr.decode("utf-8", "replace")[-700:])
    return {
        "char_start": ch_s,
        "char_end": ch_e,
        "cuts": pre_durs + post_durs,
        "broll": [p.name for p in clips[: pre_n + post_n]],
        "stat_cards": [(s, e, i) for s, e, i in windows],
        "theme": theme["name"],
        "body_d": body_d,
        "body_wav": str(body_wav),
        "broll_cutaways": cutaway_meta,
        "split_screen": split_screen_ready(),
        "voice_windows": [
            [BODY_LEAD_S, BODY_LEAD_S + pre_audio, "pre_tts"],
            [ch_s + risk_lead, ch_s + risk_lead + risk_audio, "risk_tts"],
            [ch_e + POST_CUT_LEAD_S, ch_e + POST_CUT_LEAD_S + post_audio, "post_tts"],
        ],
    }


def render_talking_chart_body(
    lang: str,
    work: Path,
    script_voice: str,
    sources: dict,
    out_mp4: Path,
    seed: str | None = None,
    theme: dict | None = None,
    scene: str | None = None,
    chart_clips: list[Path] | None = None,
    cards_copy: tuple[dict, ...] | list[dict] | None = None,
) -> dict:
    """Chart body with a native-audio talking risk cut and paused Edge-TTS."""
    theme = _theme_or_default(theme)
    scene_spec = talking_scene_spec(scene)
    clips, synced = _body_chart_sources(seed, chart_clips)
    pre_text, post_text = split_body_voice(script_voice, lang)
    if not pre_text or not post_text:
        raise RuntimeError("talking body split produced an empty pre/post narration")
    pre_wav, pre_words, _ = synthesize_voice_words(pre_text, lang, sources, work, "body_pre_vo")
    post_wav, post_words, _ = synthesize_voice_words(post_text, lang, sources, work, "body_post_vo")
    risk_clip = character_video_path(scene_spec["risk"])
    risk_wav = extract_audio_wav(risk_clip, work / "talk_risk.wav")
    pre_audio = media_duration(pre_wav)
    post_audio = media_duration(post_wav)
    risk_d = clip_scene_duration(risk_clip)
    pre_d = fr30(max(BODY_LEAD_S + pre_audio + 0.28, 3 * CHART_CUT_MIN))
    post_d = fr30(max(POST_CUT_LEAD_S + post_audio + BODY_PAD_S, 2 * CHART_CUT_MIN))
    ch_s = pre_d
    ch_e = fr30(pre_d + risk_d)
    body_d = fr30(ch_e + post_d)
    pre_n = pick_chart_cut_count(pre_d, 3)
    post_n = pick_chart_cut_count(post_d, 2)
    pre_durs = split_cut_durations(pre_d, pre_n)
    post_durs = split_cut_durations(post_d, post_n)
    zoomed = []
    for i, dur in enumerate(pre_durs + post_durs):
        src = _chart_source_for_cut(clips, i, pre_n, synced)
        cut = work / f"chart_cut_{i:02d}.mp4"
        _render_chart_cut(src, dur, cut)
        zoomed.append(cut)
    badge_png = work / "ny_badge.png"
    footer_png = work / "body_footer.png"
    _ny_badge_overlay(lang, theme=theme).save(badge_png)
    _footer_overlay(lang).save(footer_png)
    card_copy = tuple(cards_copy) if cards_copy else stat_card_copy(lang)
    card_pngs = []
    card_fn = _split_stat_card_overlay if split_screen_ready() else _stat_card_overlay
    for i, card in enumerate(card_copy):
        path = work / f"stat_card_{i}.png"
        card_fn(card, theme=theme).save(path)
        card_pngs.append(path)
    windows = stat_card_windows(pre_durs, ch_s, ch_e, post_durs, body_d)
    pre_cards = []
    post_cards = []
    for start, end, idx in windows:
        if idx < 2:
            pre_cards.append((card_pngs[idx], start, end))
        else:
            post_cards.append((card_pngs[idx], max(0.0, start - ch_e), max(0.2, end - ch_e)))
    pre_silent = work / "charts_pre.mp4"
    post_silent = work / "charts_post.mp4"
    _concat_videos(zoomed[:pre_n], pre_silent)
    _concat_videos(zoomed[pre_n:], post_silent)
    lay_pre = work / "lay_pre.mp4"
    lay_post = work / "lay_post.mp4"
    layout_chart_segment(
        pre_silent, badge_png, pre_d, lay_pre, animate_badge=True,
        footer_png=footer_png, theme=theme, cards=pre_cards, lang=lang,
    )
    layout_chart_segment(
        post_silent, badge_png, post_d, lay_post, animate_badge=False,
        footer_png=footer_png, theme=theme, cards=post_cards, lang=lang,
    )
    overlay_png = work / "mid_overlay.png"
    _talking_mid_overlay(lang, theme=theme, scene=scene).save(overlay_png)
    mid_mp4 = work / "mid.mp4"
    _video_character_segment(
        risk_clip, overlay_png, risk_d, mid_mp4, loop=False, static_png=footer_png, animate=True,
    )
    raw = work / "body_raw.mp4"
    run([
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(lay_pre), "-i", str(mid_mp4), "-i", str(lay_post),
        "-filter_complex",
        f"[0:v]fps={FPS},setsar=1,format=yuv420p[a];"
        f"[1:v]fps={FPS},setsar=1,format=yuv420p[b];"
        f"[2:v]fps={FPS},setsar=1,format=yuv420p[c];"
        f"[a][b][c]concat=n=3:v=1:a=0[v]",
        "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-r", str(FPS), "-pix_fmt", "yuv420p", str(raw),
    ], timeout=180)

    cut_windows = broll_cutaway_windows(pre_d, ch_e, body_d)
    raw, cutaway_meta = apply_broll_cutaways(
        raw, work, seed, cut_windows, footer_png, work / "body_broll.mp4",
    )
    pre_shift = [(s + BODY_LEAD_S, e + BODY_LEAD_S, w) for s, e, w in pre_words]
    post_shift = [(s + ch_e + POST_CUT_LEAD_S, e + ch_e + POST_CUT_LEAD_S, w) for s, e, w in post_words]
    phrases = group_phrases(pre_shift + post_shift, max_words=4, max_chars=26)
    caption_y = SPLIT_KARAOKE_Y if split_screen_ready() else 1480
    ass_path = build_ass(work / "body.ass", phrases, footer_text(lang), body_d, caption_y=caption_y)
    hide_ass_windows(ass_path, [(ch_s, ch_e)])
    burn_ass = ass_without_footer(ass_path, work / "body_burn.ass")
    body_wav = work / "body_talk_mix.wav"
    assemble_delayed_voices(
        [
            (pre_wav, BODY_LEAD_S),
            (risk_wav, ch_s),
            (post_wav, ch_e + POST_CUT_LEAD_S),
        ],
        body_d,
        body_wav,
    )
    ass_esc = ffmpeg_escape(burn_ass)
    fonts_esc = ffmpeg_escape(FONT_PATH.parent)
    proc = subprocess.run(
        [
            ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(raw), "-i", str(body_wav),
            "-filter_complex",
            f"[0:v]ass='{ass_esc}':fontsdir='{fonts_esc}',format=yuv420p,fps={FPS}[v];"
            f"[1:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:{body_d:.3f}[a]",
            "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-profile:v", "high",
            "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-t", f"{body_d:.3f}", "-movflags", "+faststart", str(out_mp4),
        ],
        timeout=180, capture_output=True,
    )
    if proc.returncode != 0:
        raise RuntimeError("talking chart body failed: " + proc.stderr.decode("utf-8", "replace")[-700:])
    return {
        "char_start": ch_s,
        "char_end": ch_e,
        "cuts": pre_durs + post_durs,
        "broll": [p.name for p in clips[: pre_n + post_n]],
        "stat_cards": [(s, e, i) for s, e, i in windows],
        "theme": theme["name"],
        "clip_sync_charts": synced,
        "body_d": body_d,
        "body_wav": str(body_wav),
        "pre_voice": pre_text,
        "post_voice": post_text,
        "risk_voice": scene_spec["risk_voice"],
        "character_scene": scene or "studio",
        "broll_cutaways": cutaway_meta,
        "split_screen": split_screen_ready(),
        "pre_words": pre_shift,
        "post_words": post_shift,
        "voice_windows": [
            (BODY_LEAD_S, BODY_LEAD_S + pre_audio, "pre_tts"),
            (ch_s, ch_s + media_duration(risk_wav), "talk_risk"),
            (ch_e + POST_CUT_LEAD_S, ch_e + POST_CUT_LEAD_S + post_audio, "post_tts"),
        ],
    }


def render_branded_body(
    lang: str,
    work: Path,
    beats: list[dict],
    badge: str,
    duration: float,
    ass_path: Path,
    voice_wav: Path,
    thumbnail: Path | None,
    out_mp4: Path,
    words: list | None = None,
    seed: str | None = None,
    theme: dict | None = None,
    mid_video: Path | None = None,
) -> Path:
    render_chart_body(
        lang, work, duration, ass_path, voice_wav, out_mp4,
        words=words, seed=seed, theme=theme, mid_video=mid_video,
    )
    return out_mp4


def concat_scenes(intro: Path, body: Path, outro: Path, out_mp4: Path) -> Path:
    run([
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(intro), "-i", str(body), "-i", str(outro),
        "-filter_complex",
        f"[0:v]fps={FPS},setsar=1,format=yuv420p[v0];"
        f"[1:v]fps={FPS},setsar=1,format=yuv420p[v1];"
        f"[2:v]fps={FPS},setsar=1,format=yuv420p[v2];"
        f"[v0][v1][v2]concat=n=3:v=1:a=0[v]",
        "-map", "[v]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
        "-r", str(FPS), "-pix_fmt", "yuv420p", str(out_mp4),
    ], timeout=180)
    return out_mp4


def mix_final_audio(
    video: Path,
    intro_wav: Path,
    body_media: Path,
    outro_wav: Path,
    music: Path,
    whoosh: Path,
    intro_d: float,
    body_d: float,
    outro_d: float,
    out_mp4: Path,
    pop: Path | None = None,
    char_start: float | None = None,
    char_end: float | None = None,
    riser: Path | None = None,
    bass_hit: Path | None = None,
    stat_card_times: list[float] | None = None,
    intro_lead: float | None = None,
    outro_lead: float | None = None,
) -> Path:
    total = intro_d + body_d + outro_d
    lead = INTRO_LEAD_S if intro_lead is None else float(intro_lead)
    outro_delay = OUTRO_LEAD_S if outro_lead is None else float(outro_lead)
    v_lufs = lufs(intro_wav)
    m_lufs = lufs(music)
    music_gain = (v_lufs - MUSIC_BELOW_VOICE_DB) - m_lufs
    w_lufs = lufs(whoosh)
    whoosh_gain = ((v_lufs - 9.0) - w_lufs) if w_lufs > -60 else -6
    whoosh_soft = whoosh_gain - 4
    pop_gain = -8.0
    if pop and Path(pop).exists():
        p_lufs = lufs(pop)
        pop_gain = ((v_lufs - 11.0) - p_lufs) if p_lufs > -60 else -8.0
    riser_gain = -12.0
    if riser and Path(riser).exists():
        r_lufs = lufs(riser)
        riser_gain = ((v_lufs - 16.0) - r_lufs) if r_lufs > -60 else -12.0
    bass_gain = -10.0
    if bass_hit and Path(bass_hit).exists():
        b_lufs = lufs(bass_hit)
        bass_gain = ((v_lufs - 13.0) - b_lufs) if b_lufs > -60 else -10.0
    fo = 1.5
    t_outro = intro_d + body_d
    tc1 = intro_d + (char_start if char_start is not None else body_d * 0.46)
    tc2 = intro_d + (char_end if char_end is not None else min(body_d - 0.4, (char_start or body_d * 0.46) + 2.8))
    ms = lambda s: int(round(max(0.0, s) * 1000))
    pop_times = [0.04, intro_d + 0.02, tc1, t_outro + 0.12]
    for when in stat_card_times or []:
        pop_times.append(intro_d + float(when))
    whoosh_times = [
        (max(intro_d - 0.15, 0.0), whoosh_gain),
        (max(tc1 - 0.15, 0.0), whoosh_soft),
        (max(tc2 - 0.15, 0.0), whoosh_soft),
        (max(t_outro - 0.10, 0.0), whoosh_gain),
    ]
    riser_times = [max(tc1 - 0.45, 0.0), max(t_outro - 0.45, 0.0)]
    bass_times = [max(intro_d - 0.02, 0.0)]
    for when in stat_card_times or []:
        bass_times.append(intro_d + float(when))
    intro_vo_d = media_duration(intro_wav)
    outro_vo_d = media_duration(outro_wav)
    af = (
        f"[1:a]aresample=48000,aformat=channel_layouts=stereo,loudnorm=I=-14:TP=-1.5,aresample=48000,"
        f"afade=t=in:st=0:d={VO_FADE_IN_S:.3f},afade=t=out:st={max(intro_vo_d - VO_FADE_OUT_S, 0):.3f}:d={VO_FADE_OUT_S:.3f},"
        f"adelay={ms(lead)}|{ms(lead)},apad,atrim=0:{intro_d:.3f}[iv];"
        f"[2:a]aresample=48000,aformat=channel_layouts=stereo,"
        f"afade=t=in:st=0:d={VO_FADE_IN_S:.3f},apad,atrim=0:{body_d:.3f}[mv];"
        f"[3:a]aresample=48000,aformat=channel_layouts=stereo,loudnorm=I=-14:TP=-1.5,aresample=48000,"
        f"afade=t=in:st=0:d={VO_FADE_IN_S:.3f},afade=t=out:st={max(outro_vo_d - VO_FADE_OUT_S, 0):.3f}:d={VO_FADE_OUT_S:.3f},"
        f"adelay={ms(outro_delay)}|{ms(outro_delay)},apad,atrim=0:{outro_d:.3f}[ov];"
        f"[iv][mv][ov]concat=n=3:v=0:a=1,asplit=2[voice][sc];"
        f"[4:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{total:.3f},"
        f"volume={music_gain:.2f}dB,afade=t=in:st=0:d=0.5,afade=t=out:st={max(total - fo, 0):.3f}:d={fo}[musraw];"
        f"[musraw][sc]sidechaincompress=threshold=0.05:ratio=2.2:attack=50:release=400:makeup=1[mus];"
        f"[5:a]aresample=48000,aformat=channel_layouts=stereo,asplit=4[wa][wb][wc][wd];"
    )
    labels = ["[voice]", "[mus]"]
    for i, ((when, gain), src) in enumerate(zip(whoosh_times, ("wa", "wb", "wc", "wd"))):
        af += f"[{src}]volume={gain:.2f}dB,adelay={ms(when)}|{ms(when)}[w{i}];"
        labels.append(f"[w{i}]")
    inputs = [
        "-i", str(video), "-i", str(intro_wav), "-i", str(body_media), "-i", str(outro_wav),
        "-stream_loop", "-1", "-i", str(music), "-i", str(whoosh),
    ]
    next_input = 6
    if pop and Path(pop).exists():
        af += f"[{next_input}:a]aresample=48000,aformat=channel_layouts=stereo,asplit={len(pop_times)}"
        af += "".join(f"[p{i}]" for i in range(len(pop_times))) + ";"
        for i, when in enumerate(pop_times):
            af += f"[p{i}]volume={pop_gain:.2f}dB,adelay={ms(when)}|{ms(when)}[pd{i}];"
            labels.append(f"[pd{i}]")
        inputs.extend(["-i", str(pop)])
        next_input += 1
    if riser and Path(riser).exists():
        af += f"[{next_input}:a]aresample=48000,aformat=channel_layouts=stereo,asplit={len(riser_times)}"
        af += "".join(f"[r{i}]" for i in range(len(riser_times))) + ";"
        for i, when in enumerate(riser_times):
            af += f"[r{i}]volume={riser_gain:.2f}dB,adelay={ms(when)}|{ms(when)}[rd{i}];"
            labels.append(f"[rd{i}]")
        inputs.extend(["-i", str(riser)])
        next_input += 1
    if bass_hit and Path(bass_hit).exists():
        af += f"[{next_input}:a]aresample=48000,aformat=channel_layouts=stereo,asplit={len(bass_times)}"
        af += "".join(f"[b{i}]" for i in range(len(bass_times))) + ";"
        for i, when in enumerate(bass_times):
            af += f"[b{i}]volume={bass_gain:.2f}dB,adelay={ms(when)}|{ms(when)}[bd{i}];"
            labels.append(f"[bd{i}]")
        inputs.extend(["-i", str(bass_hit)])
        next_input += 1
    af += "".join(labels) + f"amix=inputs={len(labels)}:normalize=0:duration=longest,atrim=0:{total:.3f}[mix]"
    premix = video.parent / "premix.wav"
    run([
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        *inputs,
        "-filter_complex", af, "-map", "[mix]", "-c:a", "pcm_s16le", str(premix),
    ], timeout=120)
    ln = loudnorm_filter(premix, "[1:a]", "[an]") + f";[an]apad,atrim=0:{total:.3f}[a]"
    run([
        ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(video), "-i", str(premix),
        "-filter_complex", ln,
        "-map", "0:v", "-map", "[a]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-t", f"{total:.3f}", "-movflags", "+faststart", str(out_mp4),
    ], timeout=120)
    return out_mp4


def fit_voice_to_window(
    wav: Path,
    words: list,
    min_d: float,
    max_d: float,
    work: Path,
    tag: str,
    pad: float = 0.25,
    max_tempo: float = 1.25,
) -> tuple[Path, list, float]:
    dur = media_duration(wav)
    tempo = 1.0
    if max_d > 0 and dur + pad > max_d and dur > 0 and max_tempo > 1.001:
        tempo = min(dur / max(max_d - pad, 0.4), max_tempo)
        if tempo > 1.001:
            sped = work / f"{tag}_fit.wav"
            run([ffmpeg_bin(), "-y", "-i", str(wav), "-filter:a", f"atempo={tempo:.4f}", "-c:a", "pcm_s16le", str(sped)])
            wav = sped
            words = [(s / tempo, e / tempo, w) for s, e, w in words]
            dur = media_duration(wav)
    # Never clamp the window below the spoken audio. Truncating the VO is what
    # chopped "disciplina" and flashed the last karaoke frame.
    window = max(min_d, dur + pad)
    return wav, words, window


def render_short(
    lang: str,
    sources: dict,
    work: Path,
    out_mp4: Path,
    meta: dict | None = None,
    mode: str = "auto",
    video_url: str = "",
    beat: str | None = None,
    theme_name: str | None = None,
    now: dt.datetime | None = None,
    talking_character: bool = True,
    character_scene: str | None = None,
    hook_variant: str | None = None,
) -> dict:
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    seed = daily_seed(meta, now=now)
    theme = resolve_theme(theme_name, seed=seed)
    music, whoosh, pop, riser, bass_hit = ensure_audio_assets(work, seed=seed, beat=beat)
    sync_info = clip_sync.empty_sync_meta("clip-sync not attempted")
    synced_clips: list[Path] = []
    synced_cards = None
    if lang == "es" and mode != "clip":
        try:
            sync_url = video_url or (meta or {}).get("url") or ""
            sync_info = clip_sync.prepare_clip_sync(
                video_url=sync_url,
                work=work / "clip_sync",
                extra_ytdlp_args=ytdlp_common_args(work),
                allow_network=bool(sync_url),
            )
            if sync_info.get("enabled"):
                synced_clips = [Path(p) for p in (sync_info.get("clips") or [])]
                synced_cards = sync_info.get("stat_cards")
                log(
                    "clip-sync windows: "
                    + ", ".join(
                        f"{w.get('start')}-{w.get('end')} {w.get('topic')}"
                        for w in (sync_info.get("source_windows") or [])
                    )
                )
            else:
                log(f"clip-sync fallback: {sync_info.get('fallback_reason')}")
        except Exception as e:
            sync_info = clip_sync.empty_sync_meta(f"clip-sync error: {e}")
            log(f"clip-sync fallback: {e}")
    char_mode = resolve_character_mode(lang, talking_character=talking_character)
    scene = (
        resolve_character_scene(seed=seed, override=character_scene, hook_variant=hook_variant)
        if char_mode == "talking" else ""
    )
    use_vg_fallback = lang == "es" and mode != "clip" and not sync_info.get("enabled")
    script = body_script(
        meta, lang,
        sync=sync_info if sync_info.get("enabled") else None,
        scene=scene or None,
        seed=seed,
        fallback_vg=use_vg_fallback,
    )
    if use_vg_fallback:
        synced_cards = clip_sync.fallback_stat_cards(scene or None, seed, lang)
    if lang == "en":
        synced_cards = EN_V8_STAT_CARDS
    scene_spec = talking_scene_spec(scene) if scene else None
    intro = talking_intro_copy(scene, lang) if char_mode == "talking" else intro_copy(lang, script.get("topic") or "")
    outro = talking_outro_copy(scene, lang) if char_mode == "talking" else outro_copy(lang, seed=seed)
    speaking_channel = sh.resolve_speaking_channel(lang=lang, pipeline="shorts", scene=scene or None)
    speaking_hook = None
    if talking_character:
        speaking_hook = sh.pick_speaking_hook(speaking_channel, seed=seed)
    if speaking_hook:
        hook_intro = sh.intro_copy_for_clip(speaking_hook.name)
        hook_spec = sh.speaking_hook_spec(speaking_hook.name)
        if hook_intro:
            intro = hook_intro
        if scene_spec is not None and hook_spec:
            scene_spec = dict(scene_spec)
            scene_spec["hook"] = speaking_hook.name
            scene_spec["hook_voice"] = hook_spec["spoken"]
        log(f"speaking hook {speaking_channel}: {speaking_hook.name}")
    if lang == "es":
        assert_no_english_leak(script["voice"])
        assert_no_english_leak(intro["voice_text"])
        assert_no_english_leak(outro["voice_text"])
        for card in (synced_cards or stat_card_copy(lang)):
            assert_no_english_leak(card["kicker"] + " " + card["headline"])
        if char_mode == "talking":
            pre_voice, post_voice = split_body_voice(script["voice"], lang)
            assert_no_english_leak(pre_voice)
            assert_no_english_leak(post_voice)
            assert_no_english_leak(scene_spec["hook_voice"])
            assert_no_english_leak(scene_spec["risk_voice"])
            assert_no_english_leak(scene_spec["outro_voice"])
            assert_no_english_leak(" ".join(scene_spec["mid"]))

    intro_lead = INTRO_LEAD_S
    outro_lead = OUTRO_LEAD_S
    intro_mp4, outro_mp4 = work / "intro.mp4", work / "outro.mp4"
    preview = work / "preview.png"
    footer_ov = _footer_overlay(lang)
    ifr = work / "intro_footer.png"
    footer_ov.save(ifr)

    if char_mode == "talking":
        hook_clip = speaking_hook or character_video_path(scene_spec["hook"])
        outro_clip = character_video_path(scene_spec["outro"])
        log(f"character scene {scene}")
        intro_wav = extract_audio_wav(hook_clip, work / "intro_vo.wav")
        outro_wav = extract_audio_wav(outro_clip, work / "outro_vo.wav")
        intro_vo_d = media_duration(intro_wav)
        outro_vo_d = media_duration(outro_wav)
        intro_d = clip_scene_duration(hook_clip)
        outro_d = clip_scene_duration(outro_clip)
        intro_lead = 0.0
        outro_lead = 0.0
        io = work / "intro_overlay.png"
        oo, ost = work / "outro_overlay.png", work / "outro_static.png"
        talking_intro_overlay_for_scene(scene, intro, lang, theme=theme).save(io)
        talking_outro_cta_for_scene(scene, outro).save(oo)
        talking_outro_static_for_scene(scene, outro, lang).save(ost)
        _video_character_segment(hook_clip, io, intro_d, intro_mp4, loop=False, static_png=ifr, animate=True)
        _video_character_segment(outro_clip, oo, outro_d, outro_mp4, loop=False, static_png=ost, animate=True)
        subprocess.run(
            [ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-ss", "1.0",
             "-i", str(intro_mp4), "-frames:v", "1", str(preview)],
            capture_output=True,
        )
        log("character mode talking: native Spanish Muse clips")
    else:
        andrew_intro = lang == "en" and speaking_hook is not None
        if andrew_intro:
            intro_wav = extract_audio_wav(speaking_hook, work / "intro_vo.wav")
            intro_vo_d = media_duration(intro_wav)
            intro_d = clip_scene_duration(speaking_hook)
            intro_lead = 0.0
        else:
            intro_wav, intro_words, _ = synthesize_voice_words(intro["voice_text"], lang, sources, work, "intro_vo")
            intro_wav, _, intro_vo_d = fit_voice_to_window(intro_wav, intro_words, 1.6, 3.55, work, "intro", pad=INTRO_PAD_S)
            intro_vo_d = media_duration(intro_wav)
            intro_d = fr30(scene_window(intro_vo_d, INTRO_LEAD_S, INTRO_PAD_S, min_d=3.0) + HOOK_PAUSE_S)
        outro_wav, outro_words, _ = synthesize_voice_words(outro["voice_text"], lang, sources, work, "outro_vo")
        outro_wav, _, outro_vo_d = fit_voice_to_window(
            outro_wav, outro_words, 3.6, OUTRO_VOICE_MAX_S, work, "outro",
            pad=OUTRO_PAD_S, max_tempo=OUTRO_MAX_TEMPO,
        )
        outro_vo_d = media_duration(outro_wav)
        outro_d = scene_window(outro_vo_d, OUTRO_LEAD_S, OUTRO_PAD_S, min_d=4.2)
        ip, io = work / "intro_plate.png", work / "intro_overlay.png"
        op, oo, ost = work / "outro_plate.png", work / "outro_overlay.png", work / "outro_static.png"
        _intro_hook_overlay(intro, theme=theme).save(io)
        _outro_cta_overlay(outro).save(oo)
        outro_static = _outro_static_overlay(outro, lang)
        outro_static.alpha_composite(footer_ov)
        outro_static.save(ost)
        if andrew_intro:
            talking_intro_overlay_for_scene(None, intro, lang, theme=theme).save(io)
            _video_character_segment(speaking_hook, io, intro_d, intro_mp4, loop=False, static_png=ifr, animate=True)
            if char_mode == "animated":
                analytical_loop = character_video_path(LOOP_ANALYTICAL)
                _video_character_segment(analytical_loop, oo, outro_d, outro_mp4, loop=True, static_png=ost, animate=True)
            else:
                _character_plate(CHAR_DIR / "cta.png").save(op)
                _character_segment(op, oo, outro_d, outro_mp4, zoom=0.05, static_png=ost, animate=True)
            subprocess.run(
                [ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-ss", "1.0",
                 "-i", str(intro_mp4), "-frames:v", "1", str(preview)],
                capture_output=True,
            )
            log("character mode andrew_en: native English speaking hook")
        elif char_mode == "animated":
            hook_loop = character_video_path(LOOP_HOOK)
            analytical_loop = character_video_path(LOOP_ANALYTICAL)
            _video_character_segment(hook_loop, io, intro_d, intro_mp4, loop=True, static_png=ifr, animate=True)
            _video_character_segment(analytical_loop, oo, outro_d, outro_mp4, loop=True, static_png=ost, animate=True)
            subprocess.run(
                [ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-ss", "1.0",
                 "-i", str(intro_mp4), "-frames:v", "1", str(preview)],
                capture_output=True,
            )
            log("character mode animated: muted Muse loops")
        else:
            _character_plate(CHAR_DIR / theme["intro_pose"]).save(ip)
            _character_plate(CHAR_DIR / "cta.png").save(op)
            _character_segment(ip, io, intro_d, intro_mp4, zoom=0.06, static_png=ifr, animate=True)
            _character_segment(op, oo, outro_d, outro_mp4, zoom=0.05, static_png=ost, animate=True)
            composed = Image.open(ip).convert("RGBA")
            composed.alpha_composite(Image.open(io).convert("RGBA"))
            composed.alpha_composite(Image.open(ifr).convert("RGBA"))
            composed.convert("RGB").save(preview, "PNG")
            log("character mode png: v5 Pro still portraits")

    thumb_path = None
    if meta and meta.get("video_id"):
        try:
            thumb_path = download_thumbnail(meta["video_id"], work / "thumb.jpg", meta.get("thumbnail_url") or "")
        except Exception as e:
            log(f"thumbnail skipped: {e}")

    body_mp4 = work / "body.mp4"
    body_mode = "branded"
    clip_info: dict = {}
    chart_info: dict = {}
    want_clip = mode in {"auto", "clip"} and not sync_info.get("enabled")
    if want_clip:
        try:
            url = video_url or (meta or {}).get("url") or ""
            if not url:
                url = resolve_video_url_simple(sources, work, meta)
            log(f"clip source: {url}")
            video, _subs = download_video(url, work / "dl")
            info = ffprobe_info(video)
            duration_src = info["duration"] or 0
            clip_len = float(sources.get("clip_duration_default") or 30)
            clip_len = max(15.0, min(35.0, clip_len))
            if duration_src and duration_src < clip_len:
                clip_len = max(8.0, duration_src)
            start = 0.0
            try:
                samples = extract_pcm(video)
                start = pick_energy_window(samples, 16000, duration_src or (len(samples) / 16000), clip_len)
            except Exception as e:
                log(f"energy scan fallback to 0: {e}")
            body_wav, body_words, _ = synthesize_voice_words(script["voice"], lang, sources, work, "body_vo")
            body_audio_d = media_duration(body_wav)
            if lang == "es":
                body_wav, body_words, body_d = fit_voice_to_window(
                    body_wav, body_words, 20.0, min(35.0, max(clip_len, 20.0)), work, "body", pad=BODY_PAD_S,
                )
                body_audio_d = media_duration(body_wav)
                body_d = max(body_d, body_audio_d + BODY_PAD_S)
            else:
                body_d = max(clip_len, body_audio_d + BODY_PAD_S)
            phrases = group_phrases(body_words, max_words=4, max_chars=26)
            ass_path = build_ass(work / "body.ass", phrases, footer_text(lang), body_d)
            render_clip_body(video, start, body_d, ass_path, body_wav, lang, body_mp4)
            body_mode = "clip"
            clip_info = {"video_url": url, "start": start, "duration": body_d}
        except Exception as e:
            if mode == "clip":
                raise
            log(f"clip path failed ({e}); using moving-chart B-roll body")
            body_mode = "branded"

    if body_mode != "clip":
        if lang == "en" and char_mode == "animated" and script.get("pre") and script.get("post"):
            chart_info = render_en_v8_chart_body(
                lang, work, script, sources, body_mp4, seed=seed, theme=theme, cards_copy=synced_cards,
            )
            body_d = float(chart_info.get("body_d") or media_duration(body_mp4))
            body_wav = Path(chart_info["body_wav"])
        elif char_mode == "talking":
            chart_info = render_talking_chart_body(
                lang, work, script["voice"], sources, body_mp4, seed=seed, theme=theme, scene=scene,
                chart_clips=synced_clips or None, cards_copy=synced_cards,
            )
            body_d = float(chart_info.get("body_d") or media_duration(body_mp4))
            body_wav = Path(chart_info["body_wav"])
        else:
            body_wav, body_words, _ = synthesize_voice_words(script["voice"], lang, sources, work, "body_vo")
            body_wav, body_words, _fitted = fit_voice_to_window(
                body_wav, body_words, 19.2, 24.0, work, "body", pad=BODY_PAD_S,
            )
            body_audio_d = media_duration(body_wav)
            body_d = scene_window(body_audio_d, BODY_LEAD_S, BODY_PAD_S, min_d=19.2)
            if body_d < body_audio_d + 0.2:
                body_d = fr30(body_audio_d + BODY_PAD_S + BODY_LEAD_S)
            phrases = group_phrases(
                [(s + BODY_LEAD_S, e + BODY_LEAD_S, w) for s, e, w in body_words],
                max_words=4, max_chars=26,
            )
            caption_y = SPLIT_KARAOKE_Y if split_screen_ready() else 1480
            ass_path = build_ass(work / "body.ass", phrases, footer_text(lang), body_d, caption_y=caption_y)
            mid_video = character_video_path(LOOP_ANALYTICAL) if char_mode == "animated" else None
            chart_info = render_chart_body(
                lang, work, body_d, ass_path, body_wav, body_mp4,
                words=body_words, seed=seed, theme=theme, mid_video=mid_video,
                chart_clips=synced_clips or None, cards_copy=synced_cards,
            )

    silent = work / "scenes_silent.mp4"
    concat_scenes(intro_mp4, body_mp4, outro_mp4, silent)
    mix_final_audio(
        silent, intro_wav, body_mp4, outro_wav, music, whoosh,
        intro_d, media_duration(body_mp4) or body_d, outro_d, out_mp4,
        pop=pop,
        char_start=chart_info.get("char_start"),
        char_end=chart_info.get("char_end"),
        riser=riser,
        bass_hit=bass_hit,
        stat_card_times=[start for start, _end, _idx in (chart_info.get("stat_cards") or [])],
        intro_lead=intro_lead,
        outro_lead=outro_lead,
    )
    if char_mode == "talking":
        pre_voice, post_voice = split_body_voice(script["voice"], lang)
        script_txt = "\n".join([
            scene_spec["hook_voice"],
            pre_voice,
            scene_spec["risk_voice"],
            post_voice,
            scene_spec["outro_voice"],
            footer_text(lang),
        ])
    else:
        script_txt = "\n".join([
            intro["voice_text"],
            script["voice"],
            outro["voice_text"],
            footer_text(lang),
        ])
    (work / "script.txt").write_text(script_txt + "\n", encoding="utf-8")
    return {
        "mode": body_mode if body_mode == "clip" else ("recap" if meta else "faceless"),
        "body_mode": body_mode,
        "intro_s": intro_d,
        "body_s": media_duration(body_mp4),
        "outro_s": outro_d,
        "script": script_txt,
        "onscreen": onscreen_copy_for_lang(meta, lang),
        "broll": chart_info.get("broll") or [],
        "char_cut": [chart_info.get("char_start"), chart_info.get("char_end")] if chart_info else [],
        "body_audio_s": media_duration(body_wav) if "body_wav" in locals() else 0.0,
        "outro_audio_s": outro_vo_d,
        "outro_tempo": 1.0,
        "theme": theme["name"],
        "beat": Path(music).name,
        "cta": outro["cta"],
        "cta_index": outro.get("cta_index", 0),
        "hook_pause_s": HOOK_PAUSE_S if char_mode != "talking" else 0.0,
        "stat_cards": chart_info.get("stat_cards") or [],
        "character_mode": char_mode,
        "character_scene": scene or None,
        "talking_character": char_mode == "talking",
        "voice_windows": chart_info.get("voice_windows") or [],
        "broll_cutaways": chart_info.get("broll_cutaways") or [],
        "split_screen": bool(chart_info.get("split_screen")),
        "hook_clip": (speaking_hook.name if speaking_hook else ((scene_spec or {}).get("hook") if scene_spec else None)),
        "speaking_channel": speaking_channel if speaking_hook else None,
        "outro_clip": (scene_spec or {}).get("outro") if scene_spec else None,
        "clip_sync": {
            "enabled": bool(sync_info.get("enabled")),
            "source_windows": sync_info.get("source_windows") or [],
            "detected_topics": sync_info.get("detected_topics") or [],
            "synced_clips_used": sync_info.get("synced_clips_used") or [],
            "fallback_reason": sync_info.get("fallback_reason") or "",
        },
        "vector_games_topics_used": list(
            script.get("topics")
            or sync_info.get("detected_topics")
            or []
        ),
        **clip_info,
    }


def resolve_video_url_simple(sources: dict, work: Path, meta: dict | None = None) -> str:
    manuals = [u for u in sources.get("manual_video_urls") or [] if u]
    if manuals:
        return manuals[0]
    if meta and meta.get("url"):
        return meta["url"]
    latest = latest_channel_video(sources, work)
    if latest:
        return latest
    raise RuntimeError("no YouTube video URL available")


def render_faceless(lang: str, sources: dict, work: Path, out_mp4: Path) -> Path:
    render_short(lang, sources, work, out_mp4, meta=None, mode="faceless")
    return out_mp4


def render_daily_recap(lang: str, sources: dict, work: Path, out_mp4: Path, meta: dict) -> Path:
    render_short(lang, sources, work, out_mp4, meta=meta, mode="recap")
    return out_mp4


def render_clip(video: Path, start: float, duration: float, hud: Path, srt: Path | None, out_mp4: Path) -> Path:
    """Legacy helper kept for callers; branded clip bodies use render_clip_body."""
    src_w, src_h = probe_video_size(video)
    lay, _, _ = layout_filter(src_w, src_h, 0)
    run([
        ffmpeg_bin(), "-y", "-ss", f"{start:.2f}", "-t", f"{duration:.2f}", "-i", str(video),
        "-filter_complex", f"{lay};[lay]format=yuv420p[v]",
        "-map", "[v]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-c:a", "aac", "-b:a", "128k", "-shortest", str(out_mp4),
    ], timeout=180)
    return out_mp4


def try_clip(args, sources: dict, work: Path, lang: str, out_mp4: Path, meta: dict | None = None) -> dict:
    result = render_short(lang, sources, work, out_mp4, meta=meta, mode="clip", video_url=getattr(args, "video_url", "") or "")
    if meta:
        result["video"] = {k: meta.get(k) for k in ("video_id", "title", "url", "points")}
        result["video"]["display_title"] = localize_title(meta.get("title") or "", lang, meta)
    return result


def try_daily_recap(args, sources: dict, work: Path, lang: str, out_mp4: Path, meta: dict | None = None) -> dict:
    if not meta:
        meta = fetch_latest_video_meta(sources, getattr(args, "video_url", "") or "")
    log(f"daily recap: {localize_title(meta.get('title') or '', lang, meta)} ({meta.get('url')})")
    result = render_short(lang, sources, work, out_mp4, meta=meta, mode="recap", video_url=getattr(args, "video_url", "") or "")
    result.update({
        "mode": "recap" if result.get("body_mode") != "clip" else result.get("mode"),
        "video_url": meta.get("url"),
        "video": {k: meta.get(k) for k in ("video_id", "title", "url", "points", "published")},
    })
    result["video"]["display_title"] = localize_title(meta.get("title") or "", lang, meta)
    return result



SPANISH_TOPIC_LABELS = {
    "spx_pairing": "Emparejar SPX con confirmación de NAS100",
    "atm_range_pullback": "Esperar el retroceso en la señal ATM",
    "arrows_colors": "Esperar el cierre de vela en las flechas",
}


def spanish_class_title(title: str, video: dict | None = None, topic: str = "") -> str:
    """Spanish-safe class title for ES descriptions/captions.

    English source titles (e.g. 'Live Day Trading: Watch a Real Trade From Entry to Exit') often slip past
    is_probably_english(); for Spanish copy we never quote an English title. Prefer the Spanish topic label,
    then the generic Spanish topic phrase.
    """
    t = (title or "").strip()
    if t and not is_probably_english(t):
        words = re.findall(r"[A-Za-z']+", t.lower())
        english_markers = {"live", "day", "trading", "watch", "trade", "real", "from", "entry", "exit", "how",
                           "open", "market", "setup", "strategy", "the", "and", "to", "of", "in", "on", "my"}
        if not any(w in english_markers for w in words):
            return t
    label = SPANISH_TOPIC_LABELS.get((topic or "").strip())
    if label:
        return label
    loc = spanish_topic_from_meta({**(video or {}), "title": t})
    return loc[0].upper() + loc[1:]


# ------------------------------------------------------------------ UTM tracking (own links only)
# Affiliate (Whop / Crucial), YouTube class and Telegram links are NEVER tagged.
OWN_TRACKED_HOSTS = ("andygold777.github.io",)
UTM_KEYS = ("utm_source", "utm_medium", "utm_campaign", "utm_content")


def _utm_slug(value: str) -> str:
    """Lowercase ASCII slug: accents stripped, non-alphanumerics collapsed to '_'."""
    txt = unicodedata.normalize("NFKD", str(value or ""))
    txt = "".join(c for c in txt if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "_", txt).strip("_")


def utm_campaign_for(episode_number: int = 1, topic: str = "spx_pairing") -> str:
    try:
        ep = max(1, int(episode_number))
    except Exception:
        ep = 1
    return f"ep{ep:02d}_{_utm_slug(topic) or 'general'}"


def with_utm(url: str, *, source: str, medium: str = "short", campaign: str = "", content: str = "") -> str:
    """Append UTM params to *our own* site/calculator URLs, preserving existing query + fragment.

    Any URL not on OWN_TRACKED_HOSTS (affiliate Whop/Crucial links, YouTube, Telegram, ...) is returned
    unchanged, so an accidental call can never alter an affiliate link.
    """
    raw = (url or "").strip()
    if not raw:
        return url
    parts = urllib.parse.urlsplit(raw)
    host = (parts.hostname or "").lower()
    if host not in OWN_TRACKED_HOSTS:
        return raw
    pairs = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if k not in UTM_KEYS]
    values = {"utm_source": source, "utm_medium": medium, "utm_campaign": campaign, "utm_content": content}
    for key in UTM_KEYS:
        val = str(values.get(key) or "").strip()
        if val:
            pairs.append((key, val))
    query = urllib.parse.urlencode(pairs, quote_via=urllib.parse.quote)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))


def _tag_own_links(text: str, *, source: str, medium: str, campaign: str, content: str) -> str:
    """Replace bare occurrences of our Calculator/Site links inside a text with UTM-tagged versions."""
    # Longest first + boundary lookahead so SITE (".../mercado930/") never matches inside
    # CALC (".../mercado930/calculator/") or inside an already-tagged URL.
    for link in sorted({CALC_EN, CALC_ES, SITE_EN, SITE_ES}, key=len, reverse=True):
        tagged = with_utm(link, source=source, medium=medium, campaign=campaign, content=content)
        if tagged != link:
            text = re.sub(re.escape(link) + r"(?![A-Za-z0-9_/?#=&%-])", lambda _m: tagged, text)
    return text


def _utm_slug_safe(value: str) -> str:
    txt = unicodedata.normalize("NFKD", str(value or ""))
    txt = "".join(c for c in txt if not unicodedata.combining(c))
    return re.sub(r"[^A-Za-z0-9_]+", "_", txt).strip("_")


def viral_utm_content(format_name: str, clip_id: str, shirt_key: str) -> str:
    """Deterministic URL-safe utm_content: format__clip__shirt."""
    fmt = _utm_slug_safe(format_name) or "reaction"
    clip = _utm_slug_safe(clip_id) or "clip"
    shirt = _utm_slug_safe(shirt_key) or "shirt"
    return f"{fmt}__{clip}__{shirt}"


def _utm_content(lang: str, mode: str, content: str = "") -> str:
    if content:
        return _utm_slug_safe(content) or content
    return f"{'en' if lang == 'en' else 'es'}_{_utm_slug(mode) or 'recap'}"


def tracked_short_url(slug: str, *, src: str, utm_content: str, video_id: str = "", utm_campaign: str = "daily_short") -> str:
    bot_dir = REPO / "bot"
    if str(bot_dir) not in sys.path:
        sys.path.insert(0, str(bot_dir))
    import click_tracker as clicks  # local import keeps shorts_engine importable without the bot package on PYTHONPATH

    return clicks.tracked_url(
        slug,
        src=src,
        video_id=video_id,
        utm_source="youtube_shorts",
        utm_medium=src,
        utm_campaign=utm_campaign or "daily_short",
        utm_content=utm_content,
    )


# ------------------------------------------------------------------ captions + distribution
def public_video_view(lang: str, video: dict | None) -> dict:
    video = dict(video or {})
    raw_title = (video.get("title") or "").strip()
    video["display_title"] = localize_title(raw_title, lang, video) if raw_title else ""
    if lang == "es":
        video["title"] = video["display_title"]
        video["points"] = localize_points(list(video.get("points") or []), lang)
    return video


def pinned_comment(
    lang: str,
    video: dict | None = None,
    *,
    mode: str = "recap",
    topic: str = "spx_pairing",
    episode_number: int = 1,
    utm_content: str = "",
) -> str:
    video = public_video_view(lang, video)
    url = (video.get("url") or YOUTUBE).strip()
    start_en = tracked_short_url("start", src="pinned_comment", utm_content=_utm_content(lang, mode, utm_content))
    empieza_es = tracked_short_url("empieza", src="pinned_comment", utm_content=_utm_content(lang, mode, utm_content))
    if lang == "en":
        text = (
            "Do you trade SPX solo or wait for confirmation with US30 / NAS100? Drop your rule below 👇\n\n"
            f"Start in 3 steps with Coach Zuri (in the profile):\n{start_en}\n\n"
            f"Free 1% Risk Calculator:\n{CALC_EN}\n\n"
            f"Vector Games Tools (Whop):\n{WHOP}\n\n"
            f"Crucial Markets Broker:\n{CRUCIAL}\n\n"
            f"Full Class (@vectorgames_):\n{url}"
        )
    else:
        text = (
            "¿Entras en SPX solo o esperas confirmación con US30 / NAS100? Cuéntame abajo 👇\n\n"
            f"Empieza en 3 pasos con Coach Zuri (en el perfil):\n{empieza_es}\n\n"
        f"Calculadora gratuita de riesgo 1%:\n{CALC_ES}\n\n"
        f"Herramientas Vector Games (Whop):\n{WHOP}\n\n"
        f"Broker Crucial Markets:\n{CRUCIAL}\n\n"
        f"Clase completa (@vectorgames_):\n{url}"
    )
    return _tag_own_links(
        text,
        source="youtube_shorts",
        medium="organic_short",
        campaign=utm_campaign_for(episode_number, topic),
        content=_utm_content(lang, mode, utm_content),
    )


def tiktok_caption(
    lang: str,
    mode: str,
    video: dict | None = None,
    *,
    topic: str = "spx_pairing",
    episode_number: int = 1,
    utm_content: str = "",
) -> str:
    video = public_video_view(lang, video)
    title = (video.get("display_title") or video.get("title") or "").strip()
    if lang != "en" and title:
        title = spanish_class_title(title, video, topic)
    url = (video.get("url") or YOUTUBE).strip()
    if lang == "en":
        hook = f"Live class breakdown: {title}" if title else "NY 9:30 Open Playbook with Coach Zuri."
        caption = (
            f"{hook}\n"
            "Do you trade SPX solo or wait for confirmation? Drop it below.\n\n"
            f"Free 1% Risk Calculator: {CALC_EN}\n"
            f"Full class: {url}\n"
            f"{TELEGRAM} · {YOUTUBE}\n\n"
            "#Shorts #VectorGames #Mercado930 #NYOpen #TradingStrategy #RiskManagement\n"
            f"{DISCLAIMER_EN}"
        )
        return _tag_own_links(
            caption,
            source="tiktok",
            medium="organic_short",
            campaign=utm_campaign_for(episode_number, topic),
            content=_utm_content(lang, mode, utm_content),
        )
    hook = f"Resumen de la clase en vivo: {title}" if title else "Guía de la apertura 9:30 con Coach Zuri."
    caption = (
        f"{hook}\n"
        "¿Entras en SPX solo o esperas confirmación? Cuéntame abajo.\n\n"
        f"Calculadora gratuita de riesgo 1%: {CALC_ES}\n"
        f"Clase completa: {url}\n"
        f"{TELEGRAM} · {YOUTUBE}\n\n"
        "#Shorts #VectorGames #Mercado930 #AperturaNY #GestionDeRiesgo\n"
        f"{DISCLAIMER_ES}"
    )
    assert_no_english_leak(hook + " " + title)
    return _tag_own_links(
        caption,
        source="tiktok",
        medium="organic_short",
        campaign=utm_campaign_for(episode_number, topic),
        content=_utm_content(lang, mode, utm_content),
    )



_SESSION_CONTEXT_ES: dict[str, str] = {
    "morning": "la apertura de Nueva York a las 9:30 AM",
    "open": "la apertura de Nueva York a las 9:30 AM",
    "ny_open": "la apertura de Nueva York a las 9:30 AM",
    "noon": "el repaso de media sesión de Nueva York",
    "midday": "el repaso de media sesión de Nueva York",
    "evening": "la revisión de cierre de la sesión de Nueva York",
    "close": "la revisión de cierre de la sesión de Nueva York",
    "recap": "la sesión en vivo de las 9:30 AM en Nueva York",
    "clip": "la clase en vivo de las 9:30 AM en Nueva York",
}

_SESSION_CONTEXT_EN: dict[str, str] = {
    "morning": "the 9:30 AM New York open",
    "open": "the 9:30 AM New York open",
    "ny_open": "the 9:30 AM New York open",
    "noon": "the New York midday session recap",
    "midday": "the New York midday session recap",
    "evening": "the New York session close review",
    "close": "the New York session close review",
    "recap": "the 9:30 AM New York live session",
    "clip": "the 9:30 AM New York live class",
}

_FORMAT_CONTEXT_ES: dict[str, str] = {
    "host_zuri_clip": "intro y reacción en vivo con clase real del Coach Zuri",
    "reaction": "análisis en reacción en vivo",
    "pure_zuri": "fragmento directo de clase en vivo",
    "candle_breakdown": "desglose vela por vela en gráfico real",
}

_FORMAT_CONTEXT_EN: dict[str, str] = {
    "host_zuri_clip": "host intro and live reaction with Coach Zuri's real stream",
    "reaction": "live reaction breakdown",
    "pure_zuri": "direct live-class clip",
    "candle_breakdown": "candle-by-candle breakdown on the live chart",
}

_TOPIC_RULE_ES: dict[str, tuple[str, str]] = {
    "spx_pairing": (
        "la lectura conjunta entre {asset}, NAS100 y US30 para filtrar señales falsas",
        "La regla práctica es confirmar alineación del par y esperar el retroceso en ATM antes de arriesgar máximo 1% por operación.",
    ),
    "atm_pullback": (
        "cómo evitar perseguir la primera vela verde en {asset} esperando el retroceso en zona ATM",
        "La regla práctica es dejar que el precio vuelva a zona de confirmación y calcular el lotaje al 1% antes de ejecutar.",
    ),
    "risk_1pct": (
        "por qué el tamaño de lote en {asset} define tu supervivencia más que cualquier entrada aislada",
        "La regla práctica es limitar cada operación a un máximo del 1% de la cuenta usando la calculadora de riesgo en el perfil.",
    ),
    "liquidity_trap": (
        "cómo se forma el barrido de liquidez en {asset} durante los primeros minutos de volumen",
        "La regla práctica es esperar el cierre de la vela tras la mecha de barrido antes de validar tu entrada con riesgo controlado al 1%.",
    ),
    "candle_confirmation": (
        "la diferencia entre entrar por impulso en {asset} y esperar confirmación de cierre",
        "La regla práctica es exigir cierre claro con respaldo del par de índices y respetar un límite fijo de 1% de riesgo.",
    ),
}

_TOPIC_RULE_EN: dict[str, tuple[str, str]] = {
    "spx_pairing": (
        "reading {asset} alongside NAS100 and US30 to filter out single-index fakeouts",
        "The practical rule is to verify pair alignment and wait for the ATM pullback before risking a strict 1% cap.",
    ),
    "atm_pullback": (
        "avoiding the impulse chase on the first {asset} spike by waiting for the ATM pullback",
        "The practical rule is to let price pull back into confirmation and size your lot to 1% risk before clicking.",
    ),
    "risk_1pct": (
        "why position sizing on {asset} protects your week more than any single entry setup",
        "The practical rule is to cap every trade at 1% account risk using the free calculator before entering the open.",
    ),
    "liquidity_trap": (
        "how opening-bell stop sweeps form on {asset} during the first surge of New York volume",
        "The practical rule is to wait for the candle close after the sweep wick and keep position risk capped at 1%.",
    ),
    "candle_confirmation": (
        "the difference between clicking mid-candle on {asset} and waiting for a confirmed close",
        "The practical rule is to require close confirmation backed by index alignment while respecting a hard 1% risk limit.",
    ),
}

_ANGLE_SENTENCES_ES: dict[str, tuple[str, str]] = {
    "first_person_trap": (
        "En este video analizamos el barrido de stops en {asset} durante {session_label}{fmt_suffix}{class_suffix}.",
        "Verás por qué entrar sin esperar el cierre de vela activa la trampa de liquidez y cómo el filtro de cierre junto al límite de riesgo del 1% evita ese error.",
    ),
    "what_if_1pct": (
        "En este video comparamos qué pasa con tu cuenta en {asset} durante {session_label}{fmt_suffix}{class_suffix} cuando mantienes un límite estricto del 1%.",
        "Repasamos cómo calcular tu lotaje antes del clic protege toda tu semana frente a una mala apertura sin depender de improvisación.",
    ),
    "ny_open_countdown": (
        "En este video recorremos la rutina previa de las 9:27 AM en {asset} rumbo a {session_label}{fmt_suffix}{class_suffix}.",
        "Explicamos el filtro previo de confirmación y control de riesgo al 1% para mantener manos quietas hasta que aparezca un retroceso limpio.",
    ),
    "spx_vs_nas_clash": (
        "En este video revisamos una divergencia directa entre SPX y NAS100 durante {session_label}{fmt_suffix}{class_suffix}.",
        "Mostramos cómo detectar cuál índice contradice el movimiento antes de entrar solo y cómo combinar confirmación de pares con riesgo fijo al 1%.",
    ),
}

_ANGLE_SENTENCES_EN: dict[str, tuple[str, str]] = {
    "first_person_trap": (
        "In this video we break down the opening stop sweep on {asset} during {session_label}{fmt_suffix}{class_suffix}.",
        "You will see why entering before the candle closes triggers the liquidity trap and how close confirmation with a hard 1% risk cap prevents it.",
    ),
    "what_if_1pct": (
        "In this video we examine how a strict 1% risk cap protects your {asset} account during {session_label}{fmt_suffix}{class_suffix}.",
        "We walk through sizing your lot before the bell so one rough open never wrecks your trading week.",
    ),
    "ny_open_countdown": (
        "In this video we walk through the 9:27 AM pre-open checklist on {asset} heading into {session_label}{fmt_suffix}{class_suffix}.",
        "We cover the pause-and-confirm filter and 1% risk sizing that stop impulsive clicks on the opening spike.",
    ),
    "spx_vs_nas_clash": (
        "In this video we break down a live SPX versus NAS100 divergence during {session_label}{fmt_suffix}{class_suffix}.",
        "We show how to spot when one index contradicts the move so you avoid entering SPX alone and keep risk capped at 1%.",
    ),
}


def _video_comment_prompt(lang: str, story_angle: str, topic: str, asset: str) -> str:
    clean_asset = (asset or "SPX").upper()
    if lang == "en":
        by_angle = {
            "first_person_trap": f"Have you been swept out of {clean_asset} in the first minute? Drop it below.",
            "what_if_1pct": f"Do you calculate your 1% lot size on {clean_asset} before 9:30 AM? Tell me below.",
            "ny_open_countdown": f"What is your first check at 9:27 AM before trading {clean_asset}? Drop it below.",
            "spx_vs_nas_clash": "Do you trade SPX solo or wait for NAS100 confirmation? Drop it below.",
        }
        if story_angle in by_angle:
            return by_angle[story_angle]
        return f"Do you trade {clean_asset} solo or wait for confirmation? Drop it below."
    by_angle_es = {
        "first_person_trap": f"¿Alguna vez te barrió el stop en {clean_asset} en el primer minuto? Cuéntame abajo.",
        "what_if_1pct": f"¿Calculas tu lotaje al 1% en {clean_asset} antes de las 9:30 AM? Cuéntame abajo.",
        "ny_open_countdown": f"¿Qué revisas primero a las 9:27 AM antes de operar {clean_asset}? Cuéntame abajo.",
        "spx_vs_nas_clash": "¿Entras en SPX solo o esperas confirmación con NAS100? Cuéntame abajo.",
    }
    if story_angle in by_angle_es:
        return by_angle_es[story_angle]
    return f"¿Entras en {clean_asset} solo o esperas confirmación? Cuéntame abajo."


def build_unique_video_description_lead(
    lang: str,
    *,
    mode: str = "recap",
    asset: str = "SPX",
    topic: str = "spx_pairing",
    story_angle: str = "",
    format_used: str = "",
    session: str = "",
    title_src: str = "",
    highlight: str = "",
) -> str:
    """Build 2 specific, natural, algorithm-readable sentences tailored to this exact video.

    Gives YouTube's classifier concrete session, instrument, angle, and risk-rule signals
    while maintaining strict ES/EN language separation and finance honesty compliance.
    """
    lang_key = "en" if str(lang or "es").lower().startswith("en") else "es"
    clean_asset = (asset or "SPX").upper()
    sess_key = (session or mode or "recap").strip().lower()
    fmt_key = (format_used or "").strip().lower()
    topic_key = (topic or "spx_pairing").strip().lower()
    angle_key = (story_angle or "").strip()

    if lang_key == "en":
        session_label = _SESSION_CONTEXT_EN.get(sess_key, _SESSION_CONTEXT_EN["recap"])
        fmt_desc = _FORMAT_CONTEXT_EN.get(fmt_key, "")
        fmt_suffix = f" ({fmt_desc})" if fmt_desc else ""
        class_suffix = f" based on Coach Zuri's session on {title_src}" if title_src else ""

        if angle_key in _ANGLE_SENTENCES_EN:
            s1_tpl, s2_tpl = _ANGLE_SENTENCES_EN[angle_key]
            s1 = s1_tpl.format(
                asset=clean_asset,
                session_label=session_label,
                fmt_suffix=fmt_suffix,
                class_suffix=class_suffix,
            )
            s2 = s2_tpl.format(asset=clean_asset)
        else:
            focus_tpl, rule_tpl = _TOPIC_RULE_EN.get(topic_key, _TOPIC_RULE_EN["spx_pairing"])
            focus = focus_tpl.format(asset=clean_asset)
            s1 = f"In this video we cover {focus} during {session_label}{fmt_suffix}{class_suffix}."
            s2 = rule_tpl.format(asset=clean_asset)

        if highlight:
            h_clean = highlight.strip().rstrip(".") + "."
            return f"{h_clean} {s2}"
        return f"{s1} {s2}"

    session_label = _SESSION_CONTEXT_ES.get(sess_key, _SESSION_CONTEXT_ES["recap"])
    fmt_desc = _FORMAT_CONTEXT_ES.get(fmt_key, "")
    fmt_suffix = f" ({fmt_desc})" if fmt_desc else ""
    class_suffix = f" a partir de la clase de Coach Zuri sobre {title_src}" if title_src else ""

    if angle_key in _ANGLE_SENTENCES_ES:
        s1_tpl, s2_tpl = _ANGLE_SENTENCES_ES[angle_key]
        s1 = s1_tpl.format(
            asset=clean_asset,
            session_label=session_label,
            fmt_suffix=fmt_suffix,
            class_suffix=class_suffix,
        )
        s2 = s2_tpl.format(asset=clean_asset)
    else:
        focus_tpl, rule_tpl = _TOPIC_RULE_ES.get(topic_key, _TOPIC_RULE_ES["spx_pairing"])
        focus = focus_tpl.format(asset=clean_asset)
        s1 = f"En este video analizamos {focus} durante {session_label}{fmt_suffix}{class_suffix}."
        s2 = rule_tpl.format(asset=clean_asset)

    if highlight:
        h_clean = highlight.strip().rstrip(".") + "."
        return f"{h_clean} {s2}"
    return f"{s1} {s2}"


def youtube_snippet(
    lang: str,
    mode: str,
    video: dict | None = None,
    *,
    asset: str = "SPX",
    topic: str = "spx_pairing",
    episode_number: int = 1,
    seed: str | None = None,
    ledger: dict | None = None,
    title_format_override: str | None = None,
    utm_content: str = "",
    story_angle: str = "",
    format_used: str = "",
    session: str = "",
) -> dict:
    import v9_highlights as _v9

    video = public_video_view(lang, video)
    title_src = (video.get("display_title") or video.get("title") or "").strip()
    if lang != "en" and title_src:
        title_src = spanish_class_title(title_src, video, topic)
    highlight = (video.get("highlight_summary") or "").strip()
    url = (video.get("url") or YOUTUBE).strip()
    seed_str = seed or f"{dt.date.today().isoformat()}|{lang}|{mode}|{topic}|{title_src[:40]}"
    story_hook = ""
    if story_angle and not title_format_override:
        import outlier_feedback as _of
        title = _of.render_story_title(story_angle, lang, asset=asset, seed=seed_str)
        story_hook = _of.render_story_hook(story_angle, lang, asset=asset)
        title_format_id = f"story:{story_angle}"
    else:
        title, title_format_id = _v9.render_youtube_title(
            lang,
            asset=asset,
            topic=topic,
            episode_number=episode_number,
            seed=seed_str,
            ledger=ledger,
            format_override=title_format_override,
        )
    unique_lead = build_unique_video_description_lead(
        lang,
        mode=mode,
        asset=asset,
        topic=topic,
        story_angle=story_angle,
        format_used=format_used,
        session=session,
        title_src=title_src,
        highlight=highlight,
    )
    comment_prompt = _video_comment_prompt(lang, story_angle, topic, asset)
    content_id = _utm_content(lang, mode, utm_content)
    top_camp = utm_campaign_for(episode_number, topic)
    top_calc_en = tracked_short_url("calc_en", src="organic_short", utm_content=content_id, utm_campaign=top_camp)
    top_calc_es = tracked_short_url("calc_es", src="organic_short", utm_content=content_id, utm_campaign=top_camp)
    top_tg = tracked_short_url("tg", src="organic_short", utm_content=content_id, utm_campaign=top_camp)
    top_vg = tracked_short_url("vg", src="organic_short", utm_content=content_id, utm_campaign=top_camp)
    top_cm = tracked_short_url("cm", src="organic_short", utm_content=content_id, utm_campaign=top_camp)
    if lang == "en":
        lead = unique_lead
        desc = (
            f"Free 1% risk calculator: {top_calc_en}\n"
            f"Telegram @mercado930: {top_tg}\n"
            f"Vector Games: {top_vg}\n"
            f"Crucial Markets: {top_cm}\n\n"
            f"{lead}\n\n"
            f"{comment_prompt}\n\n"
            "Full Live Class (@vectorgames_):\n"
            f"{url}\n\n"
            "Daily NY Open Hub:\n"
            f"{SITE_EN}\n\n"
            f"{DISCLAIMER_EN}\n"
            "#Shorts #VectorGames #Mercado930 #NYOpen #SPX #NAS100 #TradingStrategy"
        )
    else:
        lead = unique_lead
        desc = (
            f"Calculadora de riesgo al 1%: {top_calc_es}\n"
            f"Telegram @mercado930: {top_tg}\n"
            f"Vector Games: {top_vg}\n"
            f"Crucial Markets: {top_cm}\n\n"
            f"{lead}\n\n"
            f"{comment_prompt}\n\n"
            "Clase completa en vivo (@vectorgames_):\n"
            f"{url}\n\n"
            "Sitio oficial:\n"
            f"{SITE_ES}\n\n"
            f"{DISCLAIMER_ES}\n"
            "#Shorts #VectorGames #Mercado930 #AperturaNY #SPX #NAS100 #TradingEnVivo"
        )
        assert_no_english_leak(title + " " + title_src + " " + lead + " " + comment_prompt)
        assert_no_english_leak(desc.split("http")[0] + " Solo educativo.")
    ok, violations = _v9.validate_honest_finance_copy(title + " " + lead, lang)
    if not ok:
        raise ValueError(f"YouTube snippet failed finance honesty check: {violations}")
    desc = _tag_own_links(
        desc,
        source="youtube_shorts",
        medium="organic_short",
        campaign=utm_campaign_for(episode_number, topic),
        content=_utm_content(lang, mode, utm_content),
    )
    content_id = _utm_content(lang, mode, utm_content)
    try:
        tracked_vg = tracked_short_url("vg", src="organic_short", utm_content=content_id)
        tracked_cm = tracked_short_url("cm", src="organic_short", utm_content=content_id)
        if tracked_vg and tracked_vg not in desc:
            desc = desc.rstrip() + f"\n\nTracked Vector Games:\n{tracked_vg}\nTracked Crucial Markets:\n{tracked_cm}"
    except Exception:
        pass
    pinned = pinned_comment(
        lang, video, mode=mode, topic=topic, episode_number=episode_number, utm_content=utm_content
    )
    try:
        tracked_vg = tracked_short_url("vg", src="organic_short", utm_content=content_id)
        tracked_cm = tracked_short_url("cm", src="organic_short", utm_content=content_id)
        if tracked_vg not in pinned:
            pinned = pinned.rstrip() + f"\n\nTracked Vector Games:\n{tracked_vg}\nTracked Crucial Markets:\n{tracked_cm}"
    except Exception:
        pass
    return {
        "title": title[:100],
        "title_format_id": title_format_id,
        "description": desc,
        "unique_description_lead": unique_lead,
        "pinned_comment": pinned,
        "tags": ["Shorts", "Vector Games", "Mercado 930", "Coach Zuri", "NY Open"],
        "categoryId": "22",
    }


YOUTUBE_CHANNEL_ES = "UCMMRqgos55yR-7Eu-t7Fd7A"
YOUTUBE_CHANNEL_EN = "UCDcMtdU4XiumK5PbBopNotA"


def youtube_channel_id_for_lang(lang: str) -> str:
    return YOUTUBE_CHANNEL_EN if (lang or "").strip().lower() == "en" else YOUTUBE_CHANNEL_ES


def _yt_refresh_token_for_lang(lang: str = "es") -> str:
    if (lang or "").strip().lower() == "en":
        en_tok = os.environ.get("YT_EN_REFRESH_TOKEN", "").strip()
        if en_tok:
            return en_tok
        if os.environ.get("YT_EN_USES_PRIMARY_TOKEN", "").strip() in ("1", "true", "yes"):
            return os.environ.get("YT_REFRESH_TOKEN", "").strip()
        return ""
    return os.environ.get("YT_REFRESH_TOKEN", "").strip()


def yt_secrets_present(lang: str = "es") -> bool:
    return bool(
        os.environ.get("YT_CLIENT_ID", "").strip()
        and os.environ.get("YT_CLIENT_SECRET", "").strip()
        and _yt_refresh_token_for_lang(lang)
    )


def refresh_youtube_token(lang: str = "es") -> str:
    rtok = _yt_refresh_token_for_lang(lang)
    if not rtok:
        token_name = "YT_EN_REFRESH_TOKEN" if (lang or "").strip().lower() == "en" else "YT_REFRESH_TOKEN"
        raise RuntimeError(f"Missing YouTube refresh token for lang={lang!r} ({token_name})")
    data = urllib.parse.urlencode({
        "client_id": os.environ["YT_CLIENT_ID"].strip(),
        "client_secret": os.environ["YT_CLIENT_SECRET"].strip(),
        "refresh_token": rtok,
        "grant_type": "refresh_token",
    }).encode("utf-8")
    req = urllib.request.Request(YT_TOKEN_URL, data=data, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    token = payload.get("access_token")
    if not token:
        raise RuntimeError(f"YouTube token refresh failed: {payload}")
    return token


def upload_youtube_thumbnail(video_id: str, thumb_path: Path, lang: str = "es") -> bool:
    """Upload a custom JPEG thumbnail via YouTube Data API thumbnails.set (non-fatal)."""
    vid = (video_id or "").strip()
    path = Path(thumb_path)
    if not vid or not path.exists():
        return False
    try:
        token = refresh_youtube_token(lang=lang)
        url = f"{YT_THUMBNAIL_URL}?videoId={urllib.parse.quote(vid)}&uploadType=media"
        req = urllib.request.Request(
            url,
            data=path.read_bytes(),
            method="POST",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "image/jpeg",
            },
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            resp.read()
        log(f"YouTube thumbnail set for {vid}: {path.name}")
        return True
    except Exception as e:
        log(f"YouTube thumbnail upload skipped for {vid}: {e}")
        return False


def upload_youtube_short(
    mp4: Path,
    lang: str,
    mode: str,
    video: dict | None = None,
    thumbnail_path: Path | None = None,
) -> dict:
    token = refresh_youtube_token(lang=lang)
    snippet = youtube_snippet(lang, mode, video)
    meta = {
        "snippet": snippet,
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
    }
    init_url = YT_UPLOAD_URL + "?uploadType=resumable&part=snippet,status"
    body = json.dumps(meta).encode("utf-8")
    req = urllib.request.Request(
        init_url, data=body, method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": "video/mp4",
            "X-Upload-Content-Length": str(mp4.stat().st_size),
        },
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        upload_url = resp.headers.get("Location")
    if not upload_url:
        raise RuntimeError("YouTube resumable init returned no Location")
    raw = mp4.read_bytes()
    put = urllib.request.Request(
        upload_url, data=raw, method="PUT",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"},
    )
    with urllib.request.urlopen(put, timeout=180) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if thumbnail_path and data.get("id"):
        upload_youtube_thumbnail(str(data["id"]), Path(thumbnail_path), lang=lang)
    return data


def upload_youtube_snippet(
    mp4: Path,
    snippet: dict,
    thumbnail_path: Path | None = None,
    lang: str = "es",
) -> dict:
    """Upload with a prebuilt snippet (v10 Studio title/description/tags), same flow as upload_youtube_short."""
    token = refresh_youtube_token(lang=lang)
    body_snippet = {k: snippet[k] for k in ("title", "description", "tags", "categoryId") if k in snippet}
    meta = {
        "snippet": body_snippet,
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
    }
    init_url = YT_UPLOAD_URL + "?uploadType=resumable&part=snippet,status"
    req = urllib.request.Request(
        init_url, data=json.dumps(meta).encode("utf-8"), method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": "video/mp4",
            "X-Upload-Content-Length": str(Path(mp4).stat().st_size),
        },
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        upload_url = resp.headers.get("Location")
    if not upload_url:
        raise RuntimeError("YouTube resumable init returned no Location")
    put = urllib.request.Request(
        upload_url, data=Path(mp4).read_bytes(), method="PUT",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"},
    )
    with urllib.request.urlopen(put, timeout=180) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if thumbnail_path and data.get("id"):
        upload_youtube_thumbnail(str(data["id"]), Path(thumbnail_path), lang=lang)
    return data


def upload_to_youtube(
    mp4: Path,
    lang: str,
    mode: str,
    video: dict | None = None,
    thumbnail_path: Path | None = None,
) -> dict:
    return upload_youtube_short(mp4, lang, mode, video, thumbnail_path=thumbnail_path)


def first_comment_text(lang: str, utm_content: str = "") -> str:
    """Top-level first comment posted immediately after a Short upload."""
    calc_en = CALC_EN_FIRST_COMMENT
    calc_es = CALC_ES_FIRST_COMMENT
    if utm_content:
        safe = _utm_slug_safe(utm_content) or utm_content
        calc_en = f"{CALC_EN_FIRST_COMMENT}&utm_content={safe}"
        calc_es = f"{CALC_ES_FIRST_COMMENT}&utm_content={safe}"
        try:
            tracked_vg = tracked_short_url("vg", src="first_comment", utm_content=safe)
            tracked_cm = tracked_short_url("cm", src="first_comment", utm_content=safe)
        except Exception:
            tracked_vg = WHOP
            tracked_cm = CRUCIAL
    else:
        tracked_vg = WHOP
        tracked_cm = CRUCIAL
    try:
        tracked_start = tracked_short_url("start", src="first_comment", utm_content=(_utm_slug_safe(utm_content) or utm_content))
        tracked_empieza = tracked_short_url("empieza", src="first_comment", utm_content=(_utm_slug_safe(utm_content) or utm_content))
    except Exception:
        tracked_start = "https://andygold777.github.io/mercado930/start/"
        tracked_empieza = "https://andygold777.github.io/mercado930/empieza/"
    if lang == "en":
        text = (
            "Do you wait for the 9:30 NY candle close before you size the next trade?\n\n"
            f"Start in 3 steps with Coach Zuri (link in the profile):\n{tracked_start}\n\n"
            f"Free 1% Risk Calculator:\n{calc_en}\n\n"
            f"Vector Games:\n{tracked_vg}\n"
            f"Crucial Markets:\n{tracked_cm}\n\n"
            f"Daily recap and live updates: {TELEGRAM_URL}\n\n"
            "Educational only."
        )
        if re.search(r"\ben\s+bio\b", text, re.I):
            raise ValueError("English first comment must say 'in the profile'")
        return text
    text = (
        "¿Esperas el cierre de la vela de las 9:30 NY antes de calcular el tamaño?\n\n"
        f"Empieza en 3 pasos con Coach Zuri (enlace en el perfil):\n{tracked_empieza}\n\n"
        f"Calculadora gratis de riesgo al 1%:\n{calc_es}\n\n"
        f"Vector Games:\n{tracked_vg}\n"
        f"Crucial Markets:\n{tracked_cm}\n\n"
        f"Resumen diario y link del live en Telegram @mercado930:\n{TELEGRAM_URL}\n\n"
        "Solo educativo."
    )
    prose = text.split("http")[0] + " Solo educativo."
    if re.search(r"\ben\s+bio\b", text, re.I):
        raise ValueError("Spanish first comment must use 'en el perfil'")
    assert_no_english_leak(prose)
    return text


def post_youtube_first_comment(
    video_id: str,
    lang: str,
    *,
    dry_run: bool = False,
    token: str | None = None,
    opener=None,
    utm_content: str = "",
) -> dict | None:
    """Post a top-level comment. Never raises: 401/403/disabled comments are warnings."""
    if dry_run:
        log("dry-run: skip YouTube first comment")
        return None
    video_id = (video_id or "").strip()
    if not video_id:
        log("YouTube first comment skipped: missing video id")
        return None
    try:
        body_text = first_comment_text(lang, utm_content=utm_content)
    except Exception as e:
        log(f"YouTube first comment skipped: {e}")
        return None
    try:
        access = token or refresh_youtube_token(lang=lang)
    except Exception as e:
        log(f"YouTube first comment skipped: token refresh failed ({e})")
        return None
    payload = {
        "snippet": {
            "videoId": video_id,
            "topLevelComment": {"snippet": {"textOriginal": body_text}},
        }
    }
    req = urllib.request.Request(
        YT_COMMENT_URL,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {access}",
            "Content-Type": "application/json; charset=UTF-8",
        },
    )
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            data = json.loads(raw) if raw else {}
        comment_id = (
            ((data.get("snippet") or {}).get("topLevelComment") or {}).get("id")
            or data.get("id")
        )
        log(f"YouTube first comment posted on {video_id}: {comment_id or 'ok'}")
        return data
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            detail = str(e)
        if e.code in (401, 403):
            log(
                "YouTube first comment skipped: OAuth token may lack youtube.force-ssl "
                f"or comments are disabled ({e.code}). {detail}"
            )
            return None
        log(f"YouTube first comment skipped: HTTP {e.code} {detail}")
        return None
    except Exception as e:
        log(f"YouTube first comment skipped: {e}")
        return None


def telegram_ready() -> bool:
    return bool(os.environ.get("MERCADO930_BOT_TOKEN", "").strip() and os.environ.get("TIKTOK_DELIVERY_CHAT_ID", "").strip())


def send_telegram_package(mp4: Path, caption: str) -> None:
    token = os.environ["MERCADO930_BOT_TOKEN"].strip()
    chat = os.environ["TIKTOK_DELIVERY_CHAT_ID"].strip()
    boundary = "----m930" + os.urandom(6).hex()
    video = mp4.read_bytes()

    def field(name, value):
        return (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n"
        ).encode("utf-8")

    body = field("chat_id", chat) + field("caption", caption[:1024]) + field("supports_streaming", "true")
    body += (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"video\"; filename=\"{mp4.name}\"\r\n"
        f"Content-Type: video/mp4\r\n\r\n"
    ).encode("utf-8") + video + f"\r\n--{boundary}--\r\n".encode("utf-8")
    url = f"https://api.telegram.org/bot{token}/sendVideo"
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Telegram sendVideo failed: {e.read().decode('utf-8', 'replace')}") from e
    if not payload.get("ok"):
        raise RuntimeError(f"Telegram sendVideo error: {payload}")


def write_package(out_dir: Path, mp4: Path, caption: str, meta: dict) -> None:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    dest_mp4 = out_dir / "short.mp4"
    if Path(mp4).resolve() != dest_mp4.resolve():
        shutil.copy2(mp4, dest_mp4)
    video_alias = out_dir / "video.mp4"
    if dest_mp4.resolve() != video_alias.resolve():
        shutil.copy2(dest_mp4, video_alias)
    (out_dir / "caption_tiktok.txt").write_text(caption + "\n", encoding="utf-8")
    (out_dir / "caption.txt").write_text(caption + "\n", encoding="utf-8")
    payload = json.dumps(meta, indent=2, ensure_ascii=False) + "\n"
    (out_dir / "meta.json").write_text(payload, encoding="utf-8")
    (out_dir / "metadata.json").write_text(payload, encoding="utf-8")
    script = (meta.get("script") or "").strip()
    if not script:
        script_src = Path(mp4).parent / "script.txt"
        if script_src.exists():
            script = script_src.read_text(encoding="utf-8")
    (out_dir / "script.txt").write_text((script or caption) + "\n", encoding="utf-8")
    # v10 Studio editorial cover: ship it next to the Short (TikTok cover / artifact)
    cover_src = Path(mp4).parent / f"{Path(mp4).stem}_cover.png"
    if cover_src.exists():
        shutil.copy2(cover_src, out_dir / "cover.png")
    preview_src = Path(mp4).parent / "preview.png"
    preview_dst = out_dir / "preview.png"
    if preview_src.exists() and preview_src.resolve() != preview_dst.resolve():
        shutil.copy2(preview_src, preview_dst)
    elif not preview_dst.exists() and dest_mp4.exists():
        subprocess.run(
            [ffmpeg_bin(), "-y", "-ss", "1.0", "-i", str(dest_mp4), "-frames:v", "1", str(preview_dst)],
            capture_output=True,
        )


# ---------------------------------------------------------------------------
# Post-live trigger for the daily Spanish Short (NB-30).
#
# Weekday cron ticks poll every 30 min from 9:41 AM to 2:41 PM AST. Each tick:
#   1. If an es Short was already posted today (AST date) -> exit 0 (fast no-op).
#   2. Before 1:30 PM AST on weekdays -> post only if today's @vectorgames_ live
#      stream has finished AND its captions are ready; otherwise wait.
#   3. At/after 1:30 PM AST (1:41 PM fallback tick, incl. delayed runs) or on
#      weekends -> post with the latest finished class so a day is never missed.
# Manual runs (no --scheduled) never go through this gate.
# ---------------------------------------------------------------------------

POST_LIVE_STATE_KEY = "posted_shorts"
POST_LIVE_WINDOW_START_MIN = 9 * 60 + 31    # 9:31 AM AST (cron 9:41, small early tolerance)
POST_LIVE_FALLBACK_MIN = 13 * 60 + 30       # 1:30 PM AST: earlier ticks never post a fallback
POST_LIVE_MIN_CLASS_S = 120.0
FINISHED_LIVE_STATUSES = ("was_live", "not_live", "")
UNFINISHED_LIVE_STATUSES = ("is_live", "is_upcoming", "post_live")
WAITING_FOR_LIVE_MSG = "Waiting for today's Coach Zuri live stream to finish (fallback at 1:30 PM AST)"


def _to_ast(now: dt.datetime | None) -> dt.datetime:
    if now is None:
        return dt.datetime.now(AST_TZ)
    if now.tzinfo is None:
        now = now.replace(tzinfo=AST_TZ)
    return now.astimezone(AST_TZ)


def post_live_window_ok(now: dt.datetime) -> bool:
    """Scheduled es ticks may run from 9:31 AM AST through 11:59 PM AST (absorbs
    GitHub Actions cron delays, same late edge as the previous noon window)."""
    local = _to_ast(now)
    minutes = local.hour * 60 + local.minute
    return POST_LIVE_WINDOW_START_MIN <= minutes <= 23 * 60 + 59


def ast_date_str(now: dt.datetime | None) -> str:
    return _to_ast(now).date().isoformat()


def _read_ledger_raw(path: Path | None = None) -> dict:
    import v9_highlights as v9
    target = Path(path or v9.DEFAULT_LEDGER_PATH)
    if not target.exists():
        return {}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _posted_key(lang: str, slot: str = "") -> str:
    base = "en" if lang == "en" else "es"
    slot_key = (slot or "").strip()
    return f"{base}:{slot_key}" if slot_key else base


PUBLISHED_DAYS_DIR = Path(__file__).resolve().parent / "state" / "published_days"
YT_API_BASE = "https://www.googleapis.com/youtube/v3"


def published_days_path(lang: str, marker_dir: Path | None = None) -> Path:
    base = "en" if (lang or "").strip().lower() == "en" else "es"
    root = Path(marker_dir) if marker_dir is not None else PUBLISHED_DAYS_DIR
    return root / f"{base}.json"


def load_published_days(lang: str, marker_dir: Path | None = None) -> dict[str, dict]:
    path = published_days_path(lang, marker_dir=marker_dir)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def record_published_day(
    lang: str,
    now: dt.datetime,
    *,
    video_id: str = "",
    title: str = "",
    title_format_id: str = "",
    episode_number: int = 0,
    topic: str = "",
    slot: str = "",
    marker_dir: Path | None = None,
) -> Path:
    """Persist a committed per-day AST upload marker and title/episode history."""
    path = published_days_path(lang, marker_dir=marker_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    days = load_published_days(lang, marker_dir=marker_dir)
    today = ast_date_str(now)
    days[today] = {
        "video_id": str(video_id or ""),
        "title": str(title or "").strip(),
        "title_format_id": str(title_format_id or "").strip(),
        "episode_number": int(episode_number or 0),
        "topic": str(topic or "").strip(),
        "slot": str(slot or "").strip(),
        "published_at": _to_ast(now).astimezone(dt.timezone.utc).isoformat(),
    }
    # Retain last 60 days so the file stays compact while supporting 14+ day anti-repeat.
    keep = sorted(days.keys())[-60:]
    trimmed = {k: days[k] for k in keep}
    path.write_text(json.dumps(trimmed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def recent_published_titles(
    lang: str,
    now: dt.datetime | None = None,
    *,
    days: int = 14,
    marker_dir: Path | None = None,
    ledger_path: Path | None = None,
) -> set[str]:
    """Return normalized lowercase titles published in the last N AST days."""
    local_today = _to_ast(now).date()
    cutoff = local_today - dt.timedelta(days=max(1, int(days)))
    seen: set[str] = set()
    for day_str, info in load_published_days(lang, marker_dir=marker_dir).items():
        if not isinstance(info, dict):
            continue
        try:
            d = dt.date.fromisoformat(str(day_str)[:10])
        except Exception:
            continue
        if d >= cutoff:
            t = str(info.get("title") or "").strip().lower()
            if t:
                seen.add(t)
    raw = _read_ledger_raw(ledger_path)
    for item in (raw.get("recent_titles") or [])[-days:]:
        if isinstance(item, dict):
            t = str(item.get("title") or "").strip().lower()
        else:
            t = str(item or "").strip().lower()
        if t:
            seen.add(t)
    return seen


def next_episode_number_for_lang(
    lang: str,
    *,
    marker_dir: Path | None = None,
    ledger_path: Path | None = None,
) -> int:
    """Return the next monotonically increasing episode number for lang (never stuck at 1)."""
    days = load_published_days(lang, marker_dir=marker_dir)
    max_ep = 0
    for info in days.values():
        if isinstance(info, dict):
            try:
                max_ep = max(max_ep, int(info.get("episode_number") or 0))
            except Exception:
                pass
    max_ep = max(max_ep, len(days))
    raw = _read_ledger_raw(ledger_path)
    try:
        max_ep = max(max_ep, int(raw.get("episode_number") or 0))
    except Exception:
        pass
    return max_ep + 1


def select_rotating_topic(
    lang: str,
    now: dt.datetime,
    preferred_topic: str = "",
    *,
    marker_dir: Path | None = None,
) -> str:
    """Pick a topic from TOPIC_LABELS that avoids repeating yesterday's campaign topic."""
    import v9_highlights as _v9

    keys = list(_v9.TOPIC_LABELS.keys())
    if not keys:
        return "spx_pairing"
    days = load_published_days(lang, marker_dir=marker_dir)
    recent_topics: list[str] = []
    for day_str in sorted(days.keys())[-3:]:
        info = days.get(day_str)
        if isinstance(info, dict):
            t = str(info.get("topic") or "").strip()
            if t:
                recent_topics.append(t)
    pref = (preferred_topic or "").strip()
    if pref in keys and (not recent_topics or pref != recent_topics[-1]):
        return pref
    fresh = [k for k in keys if k not in recent_topics[-2:]] or [k for k in keys if k != (recent_topics[-1] if recent_topics else "")] or keys
    idx = _to_ast(now).date().toordinal() % len(fresh)
    return fresh[idx]


def ensure_non_repeating_title(
    candidate_title: str,
    lang: str,
    *,
    asset: str = "SPX",
    topic: str = "spx_pairing",
    episode_number: int = 1,
    seed: str = "",
    recent_titles: set[str] | None = None,
    ledger: dict | None = None,
) -> tuple[str, str]:
    """Ensure the chosen YouTube title has not been used in recent_titles (14-day window)."""
    import v9_highlights as _v9

    used = {str(t or "").strip().lower() for t in (recent_titles or set()) if str(t or "").strip()}
    clean = (candidate_title or "").strip()[:100]
    if clean and clean.lower() not in used:
        return clean, ""

    lang_key = "en" if (lang or "").strip().lower() == "en" else "es"
    formats = _v9.TITLE_FORMATS_EN if lang_key == "en" else _v9.TITLE_FORMATS_ES
    topics_to_try = [topic] + [k for k in _v9.TOPIC_LABELS.keys() if k != topic]
    assets_to_try = [(asset or "SPX").upper()] + [a for a in ("SPX", "NAS100", "US30") if a != (asset or "SPX").upper()]
    start_idx = _v9._stable_idx(seed or f"{lang_key}|{topic}|{episode_number}", len(formats), salt=f"dedup-{lang_key}")

    for t_key in topics_to_try:
        for a_key in assets_to_try:
            for offset in range(len(formats)):
                fmt = formats[(start_idx + offset) % len(formats)]
                try:
                    cand, fmt_id = _v9.render_youtube_title(
                        lang_key,
                        asset=a_key,
                        topic=t_key,
                        episode_number=episode_number,
                        seed=seed,
                        ledger=ledger,
                        format_override=fmt["id"],
                    )
                except Exception:
                    continue
                if lang_key == "es":
                    try:
                        assert_no_english_leak(cand)
                    except Exception:
                        continue
                if cand.strip().lower() not in used:
                    return cand[:100], fmt_id
    # Guaranteed fallback with episode number if all templates collided.
    suffix = f" (#{max(1, int(episode_number)):02d})"
    base = clean[: 100 - len(suffix)].rstrip()
    return f"{base}{suffix}", "episode_dedup"


def youtube_api_posted_today(
    lang: str,
    now: dt.datetime,
    *,
    opener=None,
) -> bool:
    """Return True if the authenticated YouTube channel already has an upload published today (AST).
    Uses YouTube Data API channels.list(mine=true) + playlistItems.list (real-time, no RSS lag)."""
    if not yt_secrets_present(lang):
        return False
    today = ast_date_str(now)
    open_fn = opener or urllib.request.urlopen
    try:
        token = refresh_youtube_token(lang=lang)
        ch_req = urllib.request.Request(
            f"{YT_API_BASE}/channels?part=contentDetails&mine=true&maxResults=1",
            method="GET",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        )
        with open_fn(ch_req, timeout=20) as resp:
            ch_data = json.loads(resp.read().decode("utf-8"))
        items = ch_data.get("items") or []
        if not items:
            return False
        uploads_id = str(
            ((items[0].get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads") or ""
        ).strip()
        if not uploads_id:
            return False
        pl_url = (
            f"{YT_API_BASE}/playlistItems?"
            + urllib.parse.urlencode({"part": "contentDetails,snippet", "playlistId": uploads_id, "maxResults": "10"})
        )
        pl_req = urllib.request.Request(
            pl_url,
            method="GET",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        )
        with open_fn(pl_req, timeout=20) as resp:
            pl_data = json.loads(resp.read().decode("utf-8"))
        for item in pl_data.get("items") or []:
            cd = item.get("contentDetails") or {}
            snip = item.get("snippet") or {}
            raw_pub = str(cd.get("videoPublishedAt") or snip.get("publishedAt") or "").strip()
            if not raw_pub:
                continue
            try:
                parsed = dt.datetime.fromisoformat(raw_pub.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=dt.timezone.utc)
                if parsed.astimezone(AST_TZ).date().isoformat() == today:
                    return True
            except Exception:
                continue
    except Exception as exc:
        log(f"YouTube Data API dedup check skipped for {lang}: {exc}")
        return False
    return False


def youtube_channel_posted_today(
    channel_id: str,
    now: dt.datetime,
    *,
    fetch_fn=None,
) -> bool:
    """Return True if the YouTube channel's public RSS feed already has a video published today (AST).
    Free (0 Data API quota) and immune to GitHub Actions cache evictions."""
    cid = (channel_id or "").strip()
    if not cid:
        return False
    today = ast_date_str(now)
    fetcher = fetch_fn or (lambda url: http_get(url).decode("utf-8", "replace"))
    try:
        xml_text = fetcher(RSS_FEED.format(channel_id=cid))
    except Exception as exc:
        log(f"YouTube RSS dedup check skipped for {cid}: {exc}")
        return False
    for match in re.finditer(r"<entry>(.*?)</entry>", xml_text, re.DOTALL):
        pub_m = re.search(r"<published>(.*?)</published>", match.group(1))
        if not pub_m:
            continue
        raw_pub = pub_m.group(1).strip()
        try:
            parsed = dt.datetime.fromisoformat(raw_pub.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=dt.timezone.utc)
            if parsed.astimezone(AST_TZ).date().isoformat() == today:
                return True
        except Exception:
            continue
    return False


def posted_short_today(
    lang: str,
    now: dt.datetime,
    ledger_path: Path | None = None,
    slot: str = "",
    *,
    check_rss: bool | None = None,
    check_api: bool | None = None,
    check_marker: bool | None = None,
    rss_fetch_fn=None,
    api_check_fn=None,
    marker_dir: Path | None = None,
) -> bool:
    """Enforce strictly 1 Short per AST day per language across ALL slots.
    Checks: (1) cached ledger across all slots, (2) committed per-day marker,
    (3) real-time YouTube Data API uploads list, (4) public YouTube RSS feed."""
    data = _read_ledger_raw(ledger_path)
    posted = data.get(POST_LIVE_STATE_KEY) or {}
    today = ast_date_str(now)
    base_key = "en" if lang == "en" else "es"
    if isinstance(posted, dict):
        # Strictly 1/day per language: any slot posted today blocks all other slots today.
        if str(posted.get(base_key) or "") == today:
            return True
        for k, v in posted.items():
            if str(v or "") == today and (k == base_key or str(k).startswith(f"{base_key}:")):
                return True
    # Committed per-day marker prevents duplicates even when Actions cache is cold/evicted.
    do_marker = (ledger_path is None) if check_marker is None else bool(check_marker)
    if do_marker:
        days = load_published_days(base_key, marker_dir=marker_dir)
        if today in days:
            return True
    # Real-time YouTube Data API check (no RSS lag) across ALL slots.
    do_api = (ledger_path is None) if check_api is None else bool(check_api)
    if do_api:
        api_fn = api_check_fn or youtube_api_posted_today
        if api_fn(base_key, now):
            return True
    # Live YouTube RSS check across ALL slots (never bypassed for morning_open/evening_zuri).
    do_rss = (ledger_path is None) if check_rss is None else bool(check_rss)
    if do_rss:
        if youtube_channel_posted_today(youtube_channel_id_for_lang(base_key), now, fetch_fn=rss_fetch_fn):
            return True
    return False


def record_posted_short(lang: str, now: dt.datetime, ledger_path: Path | None = None, slot: str = "") -> None:
    """Persist today's AST post date for lang inside the cached anti-repeat ledger."""
    import v9_highlights as v9
    target = Path(ledger_path or v9.DEFAULT_LEDGER_PATH)
    ledger = v9.load_ledger(target)
    raw = _read_ledger_raw(target)
    posted = dict(raw.get(POST_LIVE_STATE_KEY) or {})
    today = ast_date_str(now)
    base_key = "en" if lang == "en" else "es"
    # Always record base_key so every slot sees that today's Short is already posted.
    posted[base_key] = today
    if slot:
        posted[_posted_key(lang, slot)] = today
    ledger[POST_LIVE_STATE_KEY] = posted
    v9.save_ledger(ledger, target)


def slot_window_ok(slot: str, now: dt.datetime) -> bool:
    local = _to_ast(now)
    minutes = local.hour * 60 + local.minute
    windows = {
        "morning_open": (8 * 60 + 15, 10 * 60 + 30),
        "midday_recap": (9 * 60 + 30, 15 * 60 + 30),
        "evening_zuri": (17 * 60 + 15, 21 * 60),
    }
    start, end = windows.get(slot, (0, 23 * 60 + 59))
    return start <= minutes <= end


def load_priority_weights(ledger_path: Path | None = None) -> dict[str, dict]:
    data = _read_ledger_raw(ledger_path)
    return {
        "format_weights": dict(data.get("format_weights") or {}),
        "clip_weights": dict(data.get("clip_weights") or {}),
        "shirt_weights": dict(data.get("shirt_weights") or {}),
        "hook_weights": dict(data.get("hook_weights") or {}),
    }


def _entry_session_datetime_ast(entry: dict) -> dt.datetime | None:
    """Best-effort AST datetime of when a stream/video happened.
    Prefer the live start (release_timestamp), then timestamp, then ISO published."""
    for key in ("release_timestamp", "timestamp"):
        val = entry.get(key)
        try:
            if val not in (None, "", "NA"):
                return dt.datetime.fromtimestamp(float(val), AST_TZ)
        except Exception:
            pass
    published = str(entry.get("published") or "").strip()
    if published:
        try:
            parsed = dt.datetime.fromisoformat(published.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=dt.timezone.utc)
            return parsed.astimezone(AST_TZ)
        except Exception:
            pass
    return None


def stream_is_finished(entry: dict) -> bool:
    status = str(entry.get("live_status") or "").strip().lower()
    if status in UNFINISHED_LIVE_STATUSES:
        return False
    if entry.get("is_live") is True:
        return False
    return True


def list_channel_streams(channel_handle: str = "@vectorgames_", limit: int = 6) -> list[dict]:
    """Recent @vectorgames_ streams (flat listing: id, duration, live_status, title)."""
    cmd_prefix = None
    try:
        import clip_sync
        cmd_prefix = clip_sync.ytdlp_cmd()
    except Exception:
        cmd_prefix = None
    if not cmd_prefix:
        binary = ytdlp_bin()
        cmd_prefix = [binary] if binary else None
    if not cmd_prefix:
        return []
    url = f"https://www.youtube.com/{channel_handle}/streams"
    try:
        proc = subprocess.run(
            [*cmd_prefix, "--flat-playlist", "--playlist-end", str(int(limit)),
             "--print", "%(id)s\t%(duration)s\t%(live_status)s\t%(title)s", url],
            timeout=60, capture_output=True, text=True,
        )
    except Exception as e:
        log(f"streams listing failed: {e}")
        return []
    rows: list[dict] = []
    for line in (proc.stdout or "").splitlines():
        parts = line.split("\t", 3)
        if len(parts) < 3:
            continue
        vid = parts[0].strip()
        try:
            dur = float(parts[1].strip())
        except Exception:
            dur = 0.0
        rows.append({
            "video_id": vid,
            "duration": dur,
            "live_status": parts[2].strip(),
            "title": parts[3].strip() if len(parts) > 3 else "",
            "url": watch_url(vid),
        })
    return rows


def fetch_video_details(video_id: str) -> dict:
    """Full metadata for one video (live_status, release_timestamp, timestamp, captions)."""
    binary = ytdlp_bin()
    if not binary or not video_id:
        return {}
    try:
        proc = subprocess.run(
            [binary, "--skip-download", "--dump-json", "--no-warnings", *ytdlp_common_args(None),
             watch_url(video_id)],
            timeout=90, capture_output=True, text=True,
        )
        if proc.returncode != 0 or not (proc.stdout or "").strip():
            return {}
        data = json.loads(proc.stdout)
    except Exception as e:
        log(f"video details failed for {video_id}: {e}")
        return {}
    subs = data.get("subtitles") or {}
    auto = data.get("automatic_captions") or {}
    has_caption_tracks = any(k != "live_chat" for k in subs) or any(
        str(k).lower().startswith("en") for k in auto
    )
    return {
        "video_id": video_id,
        "title": data.get("title") or "",
        "duration": data.get("duration") or 0,
        "live_status": data.get("live_status") or "",
        "is_live": data.get("is_live"),
        "release_timestamp": data.get("release_timestamp"),
        "timestamp": data.get("timestamp"),
        "upload_date": data.get("upload_date"),
        "has_caption_tracks": bool(has_caption_tracks),
    }


def video_captions_ready(video_id: str, details: dict | None = None) -> bool:
    """Ready when captions, Whisper, or a cached transcript for this class return cues."""
    try:
        import whisper_transcript as wt
        with tempfile.TemporaryDirectory(prefix="postlive_subs_") as tmp:
            cues, path = wt.load_class_cues(watch_url(video_id), Path(tmp))
            if len(cues) >= 5:
                log(f"post-live transcript ready via {path} for {video_id}")
                return True
    except Exception as e:
        log(f"post-live transcript check failed for {video_id}: {e}")
    if details is not None and details.get("has_caption_tracks") is False:
        # Captions blocked/missing: Whisper already ran above. Stay not-ready only
        # when this class still has no usable transcript.
        return False
    return False


def find_todays_finished_stream(
    now: dt.datetime,
    *,
    streams: list[dict] | None = None,
    details_fn=None,
    captions_fn=None,
) -> dict | None:
    """Return today's (AST) finished @vectorgames_ stream with captions ready, else None.
    If today's stream exists but is still live / processing / without captions, returns
    a dict with ready=False so callers can log why they wait."""
    details_fn = details_fn or fetch_video_details
    captions_fn = captions_fn or video_captions_ready
    rows = streams if streams is not None else list_channel_streams()
    today = _to_ast(now).date()
    pending: dict | None = None
    for row in rows[:6]:
        vid = str(row.get("video_id") or "")
        if not vid:
            continue
        status = str(row.get("live_status") or "").lower()
        dur = float(row.get("duration") or 0)
        if status not in UNFINISHED_LIVE_STATUSES and 0 < dur < POST_LIVE_MIN_CLASS_S:
            continue
        details = dict(details_fn(vid) or {})
        merged = {**row, **{k: v for k, v in details.items() if v not in (None, "")}}
        when = _entry_session_datetime_ast(merged)
        if when is None:
            # Unknown date: never assume it is today's session.
            if status in UNFINISHED_LIVE_STATUSES:
                pending = pending or {**merged, "ready": False, "reason": "live_unfinished_unknown_date"}
            continue
        if when.date() > today:
            continue
        if when.date() < today:
            # Streams are listed newest first: older than today => no stream today yet.
            break
        if not stream_is_finished(merged):
            pending = pending or {**merged, "ready": False, "reason": f"live_status={merged.get('live_status')}"}
            continue
        if float(merged.get("duration") or 0) < POST_LIVE_MIN_CLASS_S:
            continue
        if not captions_fn(vid, details):
            pending = pending or {**merged, "ready": False, "reason": "captions_not_ready"}
            continue
        return {**merged, "ready": True, "session_date": when.date().isoformat()}
    return pending


def latest_finished_stream(streams: list[dict] | None = None) -> dict | None:
    rows = streams if streams is not None else list_channel_streams()
    for row in rows:
        status = str(row.get("live_status") or "").lower()
        if status in UNFINISHED_LIVE_STATUSES:
            continue
        if float(row.get("duration") or 0) >= POST_LIVE_MIN_CLASS_S:
            return dict(row)
    return None


def decide_post_live_action(
    now: dt.datetime,
    *,
    already_posted: bool,
    todays_stream: dict | None,
) -> dict:
    """Pure decision: action in {skip_posted, wait, post_today, post_fallback}."""
    local = _to_ast(now)
    if already_posted:
        return {"action": "skip_posted", "reason": f"es Short already posted today ({local.date().isoformat()} AST)"}
    weekend = local.weekday() >= 5
    minutes = local.hour * 60 + local.minute
    fallback_time = weekend or minutes >= POST_LIVE_FALLBACK_MIN
    if todays_stream and todays_stream.get("ready"):
        return {"action": "post_today", "video_id": todays_stream.get("video_id"), "is_todays_session": True}
    if fallback_time:
        return {"action": "post_fallback", "is_todays_session": None,
                "reason": "weekend fallback" if weekend else "1:30 PM AST fallback"}
    return {"action": "wait", "reason": (todays_stream or {}).get("reason") or "no finished stream today yet"}


def is_video_from_today_ast(
    video_id: str,
    *,
    now: dt.datetime | None = None,
    video_meta: dict | None = None,
    details_fn=None,
) -> bool:
    """True only when the video's session date (AST) equals today's AST date.
    Unknown dates return False so the script never falsely says "de hoy"."""
    if not video_id:
        return False
    details_fn = details_fn or fetch_video_details
    entry: dict = {}
    meta = dict(video_meta or {})
    if str(meta.get("video_id") or video_id) == video_id:
        entry.update({k: meta.get(k) for k in ("release_timestamp", "timestamp", "published") if meta.get(k)})
    if not any(entry.get(k) for k in ("release_timestamp", "timestamp")):
        try:
            entry.update({k: v for k, v in (details_fn(video_id) or {}).items() if v not in (None, "")})
        except Exception:
            pass
    when = _entry_session_datetime_ast(entry)
    if when is None:
        return False
    return when.date() == _to_ast(now).date()


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Coach Zuri v8 Pro branded Shorts engine")
    p.add_argument("--mode", default="auto", choices=["auto", "clip", "faceless", "recap"])
    p.add_argument("--video-url", default="")
    p.add_argument("--lang", default="es", choices=["es", "en"])
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--scheduled", action="store_true")
    p.add_argument("--out-dir", default=str(OUT_DIR))
    p.add_argument("--sources", default=str(SOURCES_PATH))
    p.add_argument("--now", default="")
    p.add_argument("--beat", default="", help="Optional beat override: 1-4, beat_01, or a file path")
    p.add_argument("--theme", default="", choices=["", "gold", "emerald", "amber"])
    p.add_argument(
        "--no-talking-character",
        action="store_true",
        help="Fall back to v5 Pro PNG portraits and Edge-TTS intro/outro",
    )
    p.add_argument(
        "--character-scene",
        default="",
        choices=["", "studio", "office", "levels", "arrows"],
        help="Optional talking-scene override: studio, office, levels, or arrows",
    )
    p.add_argument(
        "--engine",
        default="viral",
        choices=["viral", "v12", "v10", "studio", "legacy"],
        help="viral (default) rotates 3 viral formats (reaction, pure_zuri, candle_breakdown); v12/v10/studio/legacy remain opt-in",
    )
    p.add_argument(
        "--format",
        default="auto",
        choices=["auto", "host_zuri_clip", "reaction", "pure_zuri", "candle_breakdown"],
        help="Viral engine format override: auto (rotates by date), reaction, pure_zuri, or candle_breakdown",
    )
    p.add_argument(
        "--clips-dir",
        default="",
        help="Optional directory containing Andres's 5s likeness clips (overrides MERCADO930_CLIPS_DIR)",
    )
    p.add_argument(
        "--episode",
        default="",
        help="Optional studio episode override (1-4 or episode id)",
    )
    p.add_argument(
        "--v9-format",
        default="auto",
        choices=["auto", "faceless", "avatar"],
        help="v9 1-and-1 alternation format: auto, faceless, or avatar",
    )
    p.add_argument(
        "--hook-variant",
        default="",
        choices=["", "studio", "office", "levels", "arrows"],
        help="Optional Spanish hook override; arrows pairs the Vector Games colors hook with the Night Office risk cut and tools outro",
    )
    p.add_argument(
        "--slot",
        default="",
        choices=["", "morning_open", "midday_recap", "evening_zuri"],
        help="Peak-window slot: morning_open, midday_recap, or evening_zuri",
    )
    p.add_argument(
        "--clip-trigger",
        default="standard",
        choices=["standard", "early_finish", "live_moment", "post_live_moment"],
        help="Trigger source: standard, early_finish (was_live), live_moment (is_live DVR scan), or post_live_moment (extra clip from finished VOD)",
    )
    p.add_argument(
        "--clip-window",
        default="",
        help="Optional pre-selected clip window start_sec-end_sec (e.g. 420.0-465.0)",
    )
    p.add_argument(
        "--creator-hook-clip",
        default="",
        help="Optional path to a pre-generated real AI lip-synced creator opening hook MP4",
    )
    p.add_argument(
        "--creator-outro-clip",
        default="",
        help="Optional path to a pre-generated real AI lip-synced creator CTA outro MP4",
    )
    p.add_argument(
        "--creator-reaction-clip",
        default="",
        help="Optional path to a pre-generated AI-animated creator reaction PiP MP4",
    )
    p.add_argument(
        "--proof-asset",
        default="",
        help="Optional path to a real Crucial Markets / VG proof screenshot or video supplied by Andres",
    )
    p.add_argument(
        "--cta-override",
        default="",
        choices=["", "calculator", "telegram", "vg_crucial"],
        help="Optional single-CTA override (default rotates by weekday: Mon/Wed calculator, Tue/Thu telegram, Fri vg_crucial)",
    )
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.now:
        now = dt.datetime.fromisoformat(args.now)
        now = now.replace(tzinfo=ET_TZ) if now.tzinfo is None else now.astimezone(ET_TZ)
    else:
        now = dt.datetime.now(ET_TZ)

    post_live_decision: dict | None = None
    slot = (getattr(args, "slot", "") or "").strip()
    clip_trigger = (getattr(args, "clip_trigger", "standard") or "standard").strip()
    clip_window = (getattr(args, "clip_window", "") or "").strip()
    if clip_trigger == "live_moment" and args.video_url and not clip_window and not args.dry_run:
        try:
            import v9_highlights as _v9
            import zuri_live_watcher as _zlw

            scan_res = _zlw.scan_live_dvr_moment(
                args.video_url,
                ledger=_v9.load_ledger(),
            )
            if not scan_res.get("found"):
                log(f"live_moment scan: no special moment ready yet ({scan_res.get('reason')}); exiting cleanly")
                return 0
            moment = scan_res.get("moment") or {}
            clip_window = f"{moment.get('start_sec', 0)}-{moment.get('end_sec', 0)}"
            log(f"live_moment scan: FOUND special moment {clip_window}s score={moment.get('score')}")
        except Exception as _lm_err:
            log(f"live_moment scan failed cleanly ({_lm_err}); waiting for next poll or was_live finish")
            return 0
    if args.scheduled and slot and slot != "midday_recap":
        if not slot_window_ok(slot, now):
            log(f"scheduled skip: outside {slot} window {now.astimezone(AST_TZ):%Y-%m-%d %H:%M} AST")
            return 0
        if posted_short_today(args.lang or "es", now, slot=slot):
            log(f"scheduled skip: {slot} already posted for {ast_date_str(now)}")
            return 0
        post_live_decision = {"action": "post_slot", "reason": f"{slot} peak window"}
    elif args.scheduled and args.lang == "es":
        # Post-live trigger (Spanish daily Short): poll ticks 9:41 AM-2:41 PM AST.
        if slot == "midday_recap":
            if not slot_window_ok(slot, now):
                log(f"scheduled skip: outside {slot} window {now.astimezone(AST_TZ):%Y-%m-%d %H:%M} AST")
                return 0
        elif not post_live_window_ok(now):
            log(f"scheduled skip: outside post-live window {now.astimezone(AST_TZ):%Y-%m-%d %H:%M} AST")
            return 0
        already = posted_short_today("es", now, slot=slot)
        todays_stream = None
        if not already:
            local = now.astimezone(AST_TZ)
            before_fallback = local.weekday() < 5 and (local.hour * 60 + local.minute) < POST_LIVE_FALLBACK_MIN
            if before_fallback:
                try:
                    todays_stream = find_todays_finished_stream(now)
                except Exception as e:
                    log(f"post-live stream check failed: {e}")
                    todays_stream = None
        post_live_decision = decide_post_live_action(now, already_posted=already, todays_stream=todays_stream)
        action = post_live_decision["action"]
        if action == "skip_posted":
            log(f"scheduled skip: {post_live_decision['reason']}")
            return 0
        if action == "wait":
            log(f"{WAITING_FOR_LIVE_MSG} [{post_live_decision.get('reason')}]")
            return 0
        if action == "post_today" and post_live_decision.get("video_id") and not args.video_url:
            args.video_url = watch_url(str(post_live_decision["video_id"]))
        if action == "post_fallback" and not args.video_url:
            try:
                latest = latest_finished_stream()
            except Exception as e:
                log(f"latest finished stream lookup failed: {e}")
                latest = None
            if latest and latest.get("video_id"):
                args.video_url = watch_url(str(latest["video_id"]))
        log(f"post-live gate: {action} ({post_live_decision.get('reason') or 'today finished + captions ready'})"
            f" video={video_id_from_url(args.video_url) or 'auto'}")
    elif args.scheduled and args.lang == "en":
        if posted_short_today("en", now, slot=slot):
            log(f"scheduled skip: en already posted for {ast_date_str(now)}")
            return 0
    elif args.scheduled and not scheduled_window_ok(now):
        log(f"scheduled skip: {now:%Y-%m-%d %H:%M %Z}")
        return 0

    sources = load_sources(Path(args.sources))
    lang = args.lang or sources.get("default_lang") or "es"
    out_dir = Path(args.out_dir)
    work = WORK_DIR / now.strftime("%Y%m%d-%H%M%S")
    work.mkdir(parents=True, exist_ok=True)
    out_mp4 = work / "short.mp4"

    mode_used = args.mode
    meta: dict = {"lang": lang, "requested_mode": args.mode, "dry_run": bool(args.dry_run)}
    video_meta = None
    try:
        video_meta = fetch_latest_video_meta(sources, args.video_url)
        public = public_video_view(lang, video_meta)
        meta["video"] = {
            "video_id": video_meta.get("video_id"),
            "title": public.get("display_title") or public.get("title"),
            "source_title": video_meta.get("title"),
            "url": video_meta.get("url"),
            "points": public.get("points") or video_meta.get("points"),
            "published": video_meta.get("published"),
        }
    except Exception as e:
        log(f"daily video metadata unavailable: {e}")

    perf_history: dict = {}
    story_angle = ""
    today_iso = now.date().isoformat() if hasattr(now, "date") else dt.date.today().isoformat()
    try:
        import outlier_feedback as _of

        if not args.dry_run and yt_secrets_present(lang):
            try:
                _stats_res = _of.refresh_youtube_stats(access_token=refresh_youtube_token(lang=lang))
                if _stats_res.get("updated"):
                    log(f"outlier stats refreshed: updated={_stats_res['updated']} median={_stats_res.get('median_views')}")
            except Exception as _st_err:
                log(f"outlier stats refresh skipped: {_st_err}")
        perf_history = _of.load_performance_history()
        story_angle = _of.choose_adaptive_variant(
            _of.STORY_ANGLES,
            perf_history,
            "story_angle",
            seed=f"{today_iso}|{lang}|{slot or 'default'}",
            lang=lang,
        )
        meta["story_angle"] = story_angle
        meta["story_hook"] = _of.render_story_hook(story_angle, lang)
    except Exception as _of_err:
        log(f"outlier feedback init skipped: {_of_err}")

    v10_result = None
    engine_choice = getattr(args, "engine", "viral")
    # When triggered by Coach Zuri watcher (early_finish / live_moment / post_live_moment)
    # with a target video_url, clip that live/finished stream directly via v9_renderer
    # (honoring clip_window) instead of viral_clipping's pre-bundled clip library.
    if clip_trigger in ("early_finish", "live_moment", "post_live_moment") and args.video_url and args.mode != "clip":
        import v9_renderer  # lazy: v9_renderer imports shorts_engine

        try:
            v10_result = v9_renderer.render_v10_daily(
                lang, sources, work, out_mp4,
                video_meta=video_meta,
                video_url=args.video_url,
                format_mode=getattr(args, "v9_format", "auto") or "auto",
                update_ledger=not args.dry_run,
                is_todays_session=True,
                preferred_window=clip_window,
                allow_repeat=(clip_trigger != "post_live_moment"),
                now=now,
            )
            meta.update(v10_result)
            mode_used = "recap"
            log(f"Watcher {clip_trigger} v10 Studio render ok (window={clip_window or 'auto'}, topic={v10_result.get('topic')})")
        except v9_renderer.NoUnusedHighlightsError as e:
            log(f"Watcher {clip_trigger}: no unused distinct moment left ({e}); skipping cleanly without publishing")
            return 0
        except Exception as e:
            if clip_trigger == "post_live_moment":
                log(f"Watcher post_live_moment unavailable ({e}); skipping cleanly without fallback")
                return 0
            v10_result = None
            log(f"Watcher {clip_trigger} v10 Studio unavailable, falling back to default engine: {e}")
    if v10_result is None and engine_choice == "viral" and args.mode != "clip":
        try:
            import viral_clipping

            weights = load_priority_weights()
            v10_result = viral_clipping.render_viral_short(
                lang,
                work,
                out_mp4,
                format_override=getattr(args, "format", "auto") or "auto",
                now=now,
                slot=slot or None,
                format_weights=weights.get("format_weights") or None,
                clip_weights=weights.get("clip_weights") or None,
                shirt_weights=weights.get("shirt_weights") or None,
                story_angle=story_angle or None,
                performance_history=perf_history or None,
                creator_hook_clip=(getattr(args, "creator_hook_clip", "") or None),
                creator_outro_clip=(getattr(args, "creator_outro_clip", "") or None),
                creator_reaction_clip=(getattr(args, "creator_reaction_clip", "") or None),
                proof_asset=(getattr(args, "proof_asset", "") or None),
                cta_override=(getattr(args, "cta_override", "") or None),
                record_history=not args.dry_run,
            )
            meta.update(v10_result)
            mode_used = "recap"
            log(f"Viral clipping render ok (format={v10_result.get('format_used')}, clip={v10_result.get('zuri_clip_id') or v10_result.get('breakdown_script_id')})")
        except Exception as e:
            import zuri_live_clipper as _content_guard

            if isinstance(e, _content_guard.ConversionSafetyError):
                log(f"Content safety gate blocked auto-post: {e}")
                return 1
            v10_result = None
            log(f"Viral clipping unavailable, falling back to v12/studio engine: {e}")
    if v10_result is None and engine_choice in ("studio", "viral") and args.mode != "clip":
        try:
            import studio_renderer

            v10_result = studio_renderer.render_studio_short(
                lang,
                work,
                out_mp4,
                sources=sources,
                video_meta=video_meta,
                clips_dir=getattr(args, "clips_dir", "") or None,
                episode_override=getattr(args, "episode", "") or None,
                now=now,
            )
            meta.update(v10_result)
            mode_used = "recap"
            log(f"Studio render ok ({v10_result.get('format_used')}, clip {v10_result.get('andres_clip')}, topic {v10_result.get('topic')})")
        except Exception as e:
            v10_result = None
            log(f"Studio renderer unavailable, falling back to v10 engine: {e}")
    if v10_result is None and engine_choice in ("viral", "studio", "v12", "v10") and args.mode != "clip":
        try:
            import v9_renderer  # lazy: v9_renderer imports shorts_engine

            v10_result = v9_renderer.render_v10_daily(
                lang, sources, work, out_mp4,
                video_meta=video_meta,
                video_url=args.video_url,
                format_mode=getattr(args, "v9_format", "auto") or "auto",
                update_ledger=not args.dry_run,
                is_todays_session=(True if (post_live_decision or {}).get("action") == "post_today" else None),
                preferred_window=clip_window,
                now=now,
            )
            meta.update(v10_result)
            mode_used = "recap"
            log(f"v10 Studio render ok ({v10_result.get('format_used')}, topic {v10_result.get('topic')})")
        except Exception as e:
            v10_result = None
            log(f"v10 Studio unavailable, falling back to previous engine: {e}")
    if v10_result is None:
      try:
          result = render_short(
              lang, sources, work, out_mp4,
              meta=video_meta,
              mode=args.mode,
              video_url=args.video_url,
              beat=args.beat or None,
              theme_name=args.theme or None,
              now=now,
              talking_character=not args.no_talking_character,
              character_scene=args.character_scene or None,
              hook_variant=args.hook_variant or None,
          )
          meta.update(result)
          mode_used = meta.get("mode") or mode_used
      except Exception as e:
          if args.mode == "clip":
              log(f"clip mode failed: {e}")
              return 1
          log(f"engine error: {e}")
          return 1

    info = ffprobe_info(out_mp4)
    meta["probe"] = info
    video_for_copy = meta.get("video") or video_meta
    if meta.get("engine_version") == "v10_studio" and meta.get("youtube_snippet"):
        snippet = dict(meta["youtube_snippet"])
        caption = str(meta.get("tiktok_caption") or tiktok_caption(lang, "recap", video_for_copy))
    else:
        utm_content = ""
        if meta.get("format_used"):
            utm_content = viral_utm_content(
                str(meta.get("format_used") or ""),
                str(meta.get("utm_clip_id") or meta.get("zuri_clip_id") or meta.get("breakdown_script_id") or "clip"),
                str(meta.get("utm_shirt_key") or meta.get("andres_shirt") or "shirt"),
            )
            meta["utm_content"] = utm_content
        ep_num = next_episode_number_for_lang(lang)
        rot_topic = select_rotating_topic(lang, now, preferred_topic=str(meta.get("topic") or ""))
        meta["episode_number"] = ep_num
        meta["topic"] = rot_topic
        recent_titles_14d = recent_published_titles(lang, now, days=14)
        import v9_highlights as _v9_rot
        _v9_ledger = _v9_rot.load_ledger()
        caption = tiktok_caption(
            lang,
            meta.get("mode") or mode_used,
            video_for_copy,
            topic=rot_topic,
            episode_number=ep_num,
            utm_content=utm_content,
        )
        snippet = youtube_snippet(
            lang,
            meta.get("mode") or mode_used,
            video_for_copy,
            topic=rot_topic,
            episode_number=ep_num,
            seed=f"{today_iso}|{lang}|ep{ep_num}|{rot_topic}|{slot or 'default'}",
            ledger=_v9_ledger,
            utm_content=utm_content,
            story_angle=str(meta.get("story_angle") or story_angle or ""),
            format_used=str(meta.get("format_used") or ""),
            session=str(slot or ""),
        )
        dedup_title, dedup_fmt = ensure_non_repeating_title(
            str(snippet.get("title") or ""),
            lang,
            topic=rot_topic,
            episode_number=ep_num,
            seed=f"{today_iso}|{lang}|ep{ep_num}|{rot_topic}",
            recent_titles=recent_titles_14d,
            ledger=_v9_ledger,
        )
        snippet["title"] = dedup_title
        if dedup_fmt:
            snippet["title_format_id"] = dedup_fmt
    if meta.get("series_name") and meta.get("cta_caption"):
        s_name = str(meta["series_name"]).strip()
        base_title = str(snippet.get("title") or "").strip()
        if s_name and s_name.lower() not in base_title.lower():
            prefixed = f"{s_name}: {base_title}"
            snippet["title"] = prefixed[:98] if len(prefixed) > 98 else prefixed
        conv_block_lines = [
            str(meta.get("rule_card") or "").strip(),
            str(meta.get("apply_tomorrow") or "").strip(),
            str(meta.get("cta_caption") or "").strip(),
            str(meta.get("affiliate_disclosure") or "").strip(),
        ]
        conv_block = "\n".join(line for line in conv_block_lines if line)
        snippet["description"] = f"{conv_block}\n\n{snippet.get('description') or ''}".strip()
        caption = (
            f"{s_name} — {meta.get('pain_hook') or ''}\n"
            f"{meta.get('rule_card') or ''}\n"
            f"{meta.get('cta_caption') or ''}\n"
            f"{meta.get('affiliate_disclosure') or ''} {meta.get('closing_disclaimer') or ''}"
        ).strip()

    meta["youtube_title"] = snippet["title"]
    meta["youtube_description"] = snippet["description"]
    meta["youtube_snippet"] = snippet
    meta["tiktok_caption"] = caption
    meta["caption"] = caption
    if lang == "es":
        assert_no_english_leak(caption)
        assert_no_english_leak(snippet["title"])
        # descriptions include URLs; check the spoken/title fields and the Spanish prose prefix
        assert_no_english_leak(snippet["description"].split("http")[0])
    thumb_path_for_upload: Path | None = None
    try:
        import thumbnail_composer as _thumb_comp

        used_today: list[str] = []
        adaptive_scene = ""
        try:
            import outlier_feedback as _of
            used_today = _of.used_scenes_for_date(perf_history, today_iso)
            scored_cnt = sum(
                1 for v in (perf_history.get("videos") or [])
                if isinstance(v, dict) and v.get("views") is not None
            )
            if scored_cnt >= 3:
                adaptive_scene = _of.choose_adaptive_variant(
                    _thumb_comp.SCENES,
                    perf_history,
                    "thumbnail_scene",
                    seed=f"{today_iso}|{lang}|{slot or 'default'}",
                    exclude=used_today,
                    lang=lang,
                )
        except Exception:
            pass

        thumb_out = out_dir / f"{out_mp4.stem}_thumb.jpg"
        thumb_info = _thumb_comp.compose_short_thumbnail(
            thumb_out,
            title=str(snippet.get("title") or ""),
            topic=str(meta.get("topic") or ""),
            hook=str(meta.get("story_hook") or meta.get("hook") or meta.get("hook_text") or ""),
            script_text=str(meta.get("script") or caption or ""),
            format_used=str(meta.get("format_used") or ""),
            lang=lang,
            video_id=str((video_for_copy or {}).get("video_id") or ""),
            slot=str(slot or ""),
            date_str=today_iso,
            used_scenes_today=used_today,
            story_angle=str(meta.get("story_angle") or story_angle or ""),
            scene_override=adaptive_scene,
            enforce_continuation=True,
            blazer_override=str(meta.get("andres_blazer") or ""),
            shirt_key=str(meta.get("andres_shirt") or ""),
        )
        meta.update(thumb_info)
        thumb_path_for_upload = Path(thumb_info["thumbnail_path"])
        if _thumb_comp.prepend_cover_frame(out_mp4, thumb_path_for_upload, duration_sec=0.10):
            info = ffprobe_info(out_mp4)
            meta["probe"] = info
            meta["cover_frame_prepended"] = True
        log(f"thumbnail composed: scene={thumb_info['thumbnail_scene']} headline={thumb_info['thumbnail_headline']!r}")
    except Exception as thumb_err:
        log(f"thumbnail composition skipped: {thumb_err}")

    try:
        import outlier_feedback as _of
        meta["prepublish_brief"] = _of.build_prepublish_brief(
            story_angle=str(meta.get("story_angle") or story_angle or ""),
            lang=lang,
            title=str(snippet.get("title") or ""),
            thumbnail_headline=str(meta.get("thumbnail_headline") or ""),
            hook=str(meta.get("story_hook") or meta.get("hook") or ""),
            topic=str(meta.get("topic") or ""),
        )
    except Exception as brief_err:
        log(f"prepublish brief gate failed: {brief_err}")
        return 1

    write_package(out_dir, out_mp4, caption, meta)
    log(f"wrote {out_dir / 'short.mp4'} {info['width']}x{info['height']} {info['duration']:.2f}s")

    if args.dry_run:
        print(caption)
        print(f"MP4 {out_dir / 'short.mp4'}  {info['width']}x{info['height']}  {info['duration']:.2f}s")
        return 0

    upload_mp4 = out_dir / "video.mp4" if (out_dir / "video.mp4").exists() else out_dir / "short.mp4"
    if yt_secrets_present(lang):
        if args.scheduled and posted_short_today(lang, now, slot=slot):
            log(f"pre-upload dedup skip: {lang} Short already posted for {ast_date_str(now)} AST")
            return 0
        try:
            # Always upload the constructed snippet so rotated titles, episode numbers,
            # and utm_campaign values are preserved for viral clipping and studio renders alike.
            yt = upload_youtube_snippet(upload_mp4, snippet, thumbnail_path=thumb_path_for_upload, lang=lang)
            meta["youtube_id"] = yt.get("id")
            log(f"YouTube Short uploaded: {yt.get('id')}")
            try:
                record_published_day(
                    lang,
                    now,
                    video_id=str(yt.get("id") or ""),
                    title=str(snippet.get("title") or ""),
                    title_format_id=str(snippet.get("title_format_id") or ""),
                    episode_number=int(meta.get("episode_number") or 0),
                    topic=str(meta.get("topic") or ""),
                    slot=str(slot or ""),
                )
            except Exception as marker_err:
                log(f"could not record published day marker: {marker_err}")
            comment = post_youtube_first_comment(
                str(yt.get("id") or ""),
                lang,
                dry_run=False,
                utm_content=str(meta.get("utm_content") or ""),
            )
            if comment:
                meta["youtube_first_comment"] = True
            try:
                import hook_optimizer as _hook_opt
                _hook_opt.record_uploaded_short(meta, lang=lang)
            except Exception as rec_err:
                log(f"could not record uploaded short: {rec_err}")
            try:
                import outlier_feedback as _of
                _of.record_short_performance({
                    "video_id": str(yt.get("id") or ""),
                    "lang": lang,
                    "format": str(meta.get("format_used") or meta.get("mode") or mode_used),
                    "story_angle": str(meta.get("story_angle") or story_angle or ""),
                    "thumbnail_scene": str(meta.get("thumbnail_scene") or ""),
                    "headline": str(meta.get("thumbnail_headline") or ""),
                    "title": str(meta.get("youtube_title") or snippet.get("title") or ""),
                    "prepublish_brief": meta.get("prepublish_brief"),
                    "published_at": now.astimezone(dt.timezone.utc).isoformat() if hasattr(now, "astimezone") else dt.datetime.now(dt.timezone.utc).isoformat(),
                })
            except Exception as perf_err:
                log(f"could not record performance history: {perf_err}")
            try:
                meta.setdefault("date", now.date().isoformat() if hasattr(now, "date") else "")
                import daily_recap_seo as _recap_seo
                recap_report = _recap_seo.maybe_publish_from_short(meta, lang=lang)
                status = recap_report.get("status")
                reason = recap_report.get("reason")
                if status == "ok":
                    log(f"daily recap SEO: ok {recap_report.get('url')}")
                else:
                    log(f"daily recap SEO: {status}" + (f" ({reason})" if reason else ""))
            except Exception as recap_err:
                log(f"daily recap SEO skipped: {recap_err}")
            try:
                import short_amplifier as _amp
                snippet_title = ""
                if isinstance(meta.get("youtube_snippet"), dict):
                    snippet_title = str(meta["youtube_snippet"].get("title") or "")
                amp_report = _amp.amplify_short(
                    video_id=str(yt.get("id") or ""),
                    title=str(meta.get("youtube_title") or snippet_title or "RECAP 9:30 NY"),
                    hook_id=str(meta.get("hook_id") or ""),
                    out_dir=out_dir,
                    lang=lang,
                    dry_run=False,
                )
                log(f"short amplifier: {amp_report.get('status')} telegram={amp_report.get('telegram')}")
            except Exception as amp_err:
                log(f"short amplifier skipped: {amp_err}")
        except Exception as e:
            log(f"YouTube upload failed: {e}")
            return 1
    else:
        log("YouTube secrets missing — skip Shorts upload")

    if telegram_ready():
        try:
            send_telegram_package(upload_mp4, caption)
            log("TikTok package sent to Telegram")
        except Exception as e:
            log(f"Telegram delivery failed: {e}")
            return 1
    else:
        log("Telegram TikTok delivery secrets missing — artifact only")

    write_package(out_dir, out_dir / "short.mp4", caption, meta)
    if (lang == "es" and (yt_secrets_present("es") or telegram_ready())) or (lang == "en" and yt_secrets_present("en")):
        # Record the AST post date so later cron ticks today are no-ops.
        try:
            record_posted_short(lang, now, slot=slot)
        except Exception as e:
            log(f"could not record posted state: {e}")
    print(caption)
    return 0


if __name__ == "__main__":
    sys.exit(main())
