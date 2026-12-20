#!/usr/bin/env python3
"""
Coach Zuri clipper + daily-video Shorts engine for Mercado 930 / Vector Games.

Mode A (clip): yt-dlp latest public video, high-energy 25–35s cut, 1080×1920 HUD.
Mode B (recap / faceless): Coach Zuri daily video thumbnail + title + key points.
Auto: try clip, fall back to the daily video recap (works without YouTube cookies).

Usage:
  python3 automation/shorts_engine.py --mode auto --dry-run --lang es
  python3 automation/shorts_engine.py --mode auto --scheduled
  python3 automation/shorts_engine.py --mode clip --video-url URL --dry-run
"""
from __future__ import annotations

import argparse
import array
import datetime as dt
import html
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import wave
import xml.etree.ElementTree as ET
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from brand import (  # noqa: E402
    CRUCIAL,
    DISCLAIMER_EN,
    DISCLAIMER_ES,
    EMERALD,
    GOLD,
    GOLD_BRIGHT,
    GOLD_DARK,
    IVORY,
    LOGO_PATH,
    NAVY,
    PAMM_RISK_EN,
    PAMM_RISK_ES,
    PARCHMENT,
    SITE_EN,
    SITE_ES,
    TAUPE,
    TELEGRAM,
    TERRACOTTA,
    WHOP,
    YOUTUBE,
    font,
)

ET_TZ = ZoneInfo("America/New_York")
VW, VH = 1080, 1920
OUT_DIR = REPO / "output" / "shorts"
WORK_DIR = HERE / "work"
SOURCES_PATH = HERE / "sources.json"
YT_TOKEN_URL = "https://oauth2.googleapis.com/token"
YT_UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
RSS_FEED = "https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
OEMBED_URL = "https://www.youtube.com/oembed?url={url}&format=json"
UA = "Mozilla/5.0 (compatible; mercado930-shorts/1.0)"
CHANNEL_ID_RE = re.compile(r"(?:channelId|externalId)\"?\s*[:=]\s*\"(UC[\w-]{22})\"")
CHANNEL_ID_RE_ALT = re.compile(r"youtube\.com/channel/(UC[\w-]{22})")
VIDEO_ID_RE = re.compile(r"(?:v=|/shorts/|youtu\.be/)([\w-]{11})")
VOICE_ES_DEFAULT = "es-MX-JorgeNeural"
VOICE_ES_FALLBACKS = ("es-US-AlonsoNeural", "es-ES-AlvaroNeural")
VOICE_EN_DEFAULT = "en-US-AndrewNeural"
VOICE_EN_FALLBACKS = ("en-US-GuyNeural",)
YTDLP_PLAYER_CLIENTS = "youtube:player_client=tv_embedded,android"
BANNED_COPY_RE = re.compile(
    r"gremio|guild(?:\s*hall)?|quest(?:\s*log)?|\braid\b",
    re.IGNORECASE,
)
NS = {
    "a": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}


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
    log(" ".join(cmd[:8]) + (" …" if len(cmd) > 8 else ""))
    return subprocess.run(cmd, check=check, timeout=timeout, capture_output=True)


def ffprobe_info(path: Path) -> dict:
    ffprobe = which("ffprobe") or "ffprobe"
    proc = run([
        ffprobe, "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,duration,codec_name",
        "-show_entries", "format=duration",
        "-of", "json", str(path),
    ], timeout=30)
    payload = json.loads(proc.stdout.decode("utf-8") or "{}")
    stream = (payload.get("streams") or [{}])[0]
    fmt = payload.get("format") or {}
    duration = stream.get("duration") or fmt.get("duration") or 0
    return {
        "width": int(stream.get("width") or 0),
        "height": int(stream.get("height") or 0),
        "duration": float(duration or 0),
        "codec": stream.get("codec_name") or "",
    }


def scheduled_window_ok(now: dt.datetime, window_before: int = 10, window_after: int = 50) -> bool:
    if now.weekday() not in (0, 2, 4):  # Mon Wed Fri
        return False
    target = now.replace(hour=11, minute=0, second=0, microsecond=0)
    delta = (now - target).total_seconds() / 60.0
    return -window_before <= delta <= window_after


def http_get(url: str, timeout: int = 25) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def video_id_from_url(url: str) -> str:
    m = VIDEO_ID_RE.search(url or "")
    return m.group(1) if m else ""


def watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


# ------------------------------------------------------------------ HUD overlays
def _paste_logo(img: Image.Image, xy: tuple[int, int], size: int) -> None:
    try:
        logo = Image.open(LOGO_PATH).convert("RGB").resize((size, size), Image.LANCZOS)
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=size // 5, fill=255)
        img.paste(logo, xy, mask)
    except Exception:
        ImageDraw.Draw(img).rounded_rectangle(
            [xy[0], xy[1], xy[0] + size, xy[1] + size], radius=size // 5, fill=EMERALD
        )


def render_hud_overlay(lang: str, out_path: Path) -> Path:
    """Transparent 1080×1920 overlay: top Vector Games HUD + bottom CTA."""
    img = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([36, 48, VW - 36, 210], radius=28, fill=(14, 26, 38, 230))
    d.rounded_rectangle([36, 48, VW - 36, 210], radius=28, outline=(196, 154, 69, 255), width=3)
    img_rgb = img.convert("RGBA")
    _paste_logo(img_rgb, (56, 78), 100)
    d = ImageDraw.Draw(img_rgb)
    d.text((176, 86), "VECTOR GAMES", font=font("display", 42, 800), fill=IVORY)
    hud = "COACH ZURI  ·  NIVEL 9:30"
    d.text((176, 142), hud, font=font("sansb", 24), fill=GOLD_BRIGHT)
    d.rounded_rectangle([760, 92, 1020, 164], radius=18, fill=(181, 70, 52, 240))
    tag = "EN VIVO" if lang == "es" else "LIVE"
    d.text((890, 128), tag, font=font("sansb", 22), fill=IVORY, anchor="mm")

    d.rounded_rectangle([36, VH - 280, VW - 36, VH - 72], radius=28, fill=(17, 42, 35, 235))
    d.rounded_rectangle([36, VH - 280, VW - 36, VH - 72], radius=28, outline=(196, 154, 69, 255), width=3)
    cta = "MODO 5× + PAMM  ·  @mercado930"
    d.text((VW / 2, VH - 200), cta, font=font("sansb", 30), fill=GOLD_BRIGHT, anchor="mm")
    sub = "Mapa NY · Escudo 1% · Vector Games" if lang == "es" else "NY map · 1% shield · Vector Games"
    d.text((VW / 2, VH - 145), sub, font=font("sansb", 24), fill=IVORY, anchor="mm")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img_rgb.save(out_path, "PNG")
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


def faceless_script(lang: str) -> list[dict]:
    if lang == "en":
        return [
            {"kicker": "LEVEL 9:30", "title": "NY open is live", "body": "Read the map before you click.", "caption": "Level 9:30 · NY open"},
            {"kicker": "PRE-MARKET MAP", "title": "US30 · NAS100 · Gold", "body": "SPX500, XAU/USD and EUR/USD on the board before the bell.", "caption": "Pre-market map before 9:30 NY"},
            {"kicker": "5× MODE", "title": "400% bonus account", "body": "Deposit up to $10,000. Instant 400% credit. Trade with 5× capital from day one.", "caption": "5× Mode · 400% bonus"},
            {"kicker": "AUTOPILOT", "title": "PAMM desk", "body": PAMM_RISK_EN, "caption": "Autopilot · ~15%/mo approx. Risk of loss."},
            {"kicker": "1% SHIELD", "title": "Protect the account", "body": "Lot size calculator + Vector Games playbook with Coach Zuri.", "caption": "1% Shield · lot calculator"},
            {"kicker": "COACH ZURI", "title": "@mercado930", "body": DISCLAIMER_EN, "caption": "Follow @mercado930 · Vector Games"},
        ]
    return [
        {"kicker": "NIVEL 9:30", "title": "Apertura de NY", "body": "Lee el mapa antes del click.", "caption": "Nivel 9:30 · apertura NY"},
        {"kicker": "MAPA PRE-MARKET", "title": "US30 · NAS100 · Oro", "body": "SPX500, XAU/USD y EUR/USD en el tablero antes de la campana.", "caption": "Mapa pre-market antes de 9:30 NY"},
        {"kicker": "MODO 5×", "title": "Cuenta bono 400%", "body": "Deposita hasta $10,000. Crédito 400% al instante. Opera con 5× capital desde el día uno.", "caption": "Modo 5× · cuenta 400%"},
        {"kicker": "PILOTO AUTOMÁTICO", "title": "PAMM", "body": PAMM_RISK_ES, "caption": "Piloto automático · ~15%/mes aprox. Hay riesgo."},
        {"kicker": "ESCUDO 1%", "title": "Protege la cuenta", "body": "Calculadora de lotaje + playbook Vector Games con el Coach Zuri.", "caption": "Escudo 1% · calculadora de lotaje"},
        {"kicker": "COACH ZURI", "title": "@mercado930", "body": DISCLAIMER_ES, "caption": "Sigue a @mercado930 · Vector Games"},
    ]


def voiceover_text(lang: str) -> str:
    if lang == "en":
        return (
            "Level nine thirty. New York open. Read the map before you click. "
            "US30, Nasdaq, gold, euro. "
            "Five times mode: deposit up to ten thousand, instant four hundred percent credit, trade with five times capital. "
            "Autopilot PAMM, about fifteen percent a month, approximate. You can lose capital. "
            "One percent shield: size the lot before you click. "
            "Coach Zuri and Vector Games, at mercado930."
        )
    return (
        "Nivel nueve treinta. Apertura de Nueva York. Lee el mapa antes del click. "
        "US30, Nasdaq, oro y euro. "
        "Modo cinco equis: deposita hasta diez mil, crédito cuatrocientos por ciento al instante, opera con cinco veces tu capital. "
        "Piloto automático, PAMM, cerca de quince por ciento mensual aproximado. Puedes perder capital. "
        "Escudo del uno por ciento: calcula el lote antes del click. "
        "Coach Zuri y Vector Games, arroba mercado930."
    )


def render_faceless_slide(slide: dict, index: int, total: int, lang: str, out_path: Path) -> Path:
    img = Image.new("RGB", (VW, VH), NAVY)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([28, 28, VW - 29, VH - 29], radius=36, fill=PARCHMENT)
    d.rounded_rectangle([28, 28, VW - 29, VH - 29], radius=36, outline=GOLD, width=4)

    d.rounded_rectangle([56, 64, VW - 56, 250], radius=28, fill=NAVY)
    _paste_logo(img, (80, 96), 120)
    d.text((224, 108), "VECTOR GAMES", font=font("display", 44, 800), fill=IVORY)
    d.text((224, 168), "MERCADO 930  ·  COACH ZURI", font=font("sansb", 22), fill=GOLD_BRIGHT)

    d.rounded_rectangle([80, 300, 560, 372], radius=22, fill=TERRACOTTA)
    d.text((320, 336), slide["kicker"], font=font("sansb", 26), fill=IVORY, anchor="mm")

    title_font = font("display", 64, 800)
    lines = _wrap(d, slide["title"], title_font, 900)
    y = 430
    for line in lines[:3]:
        d.text((VW / 2, y), line, font=title_font, fill=NAVY, anchor="ma")
        y += 78

    body_font = font("text", 36, 560)
    body_lines = _wrap(d, slide["body"], body_font, 880)
    y += 24
    for line in body_lines[:6]:
        d.text((VW / 2, y), line, font=body_font, fill=TAUPE, anchor="ma")
        y += 50

    d.rounded_rectangle([80, 1040, VW - 80, 1360], radius=28, fill=IVORY, outline=GOLD, width=3)
    board = "PLAYBOOK" if lang == "en" else "PLAYBOOK"
    d.text((110, 1068), board, font=font("sansb", 22), fill=GOLD_DARK)
    rows = (
        [("1", "Read the NY map"), ("2", "Keep risk at 1%"), ("3", "Wait for 9:30")]
        if lang == "en"
        else [("1", "Lee el mapa NY"), ("2", "Riesgo máximo 1%"), ("3", "Espera las 9:30")]
    )
    for i, (num, label) in enumerate(rows):
        ry = 1128 + i * 70
        d.rounded_rectangle([110, ry, 186, ry + 52], radius=14, fill=NAVY)
        d.text((148, ry + 26), num, font=font("sansb", 22), fill=GOLD_BRIGHT, anchor="mm")
        d.text((210, ry + 26), label, font=font("sansb", 28), fill=NAVY, anchor="lm")

    d.rounded_rectangle([56, VH - 280, VW - 56, VH - 80], radius=28, fill=EMERALD)
    cta = "MODO 5× + PAMM  ·  @mercado930"
    d.text((VW / 2, VH - 200), cta, font=font("sansb", 28), fill=GOLD_BRIGHT, anchor="mm")
    foot = "No es consejo financiero" if lang == "es" else "Not financial advice"
    d.text((VW / 2, VH - 145), foot, font=font("sansb", 22), fill=IVORY, anchor="mm")

    d.rounded_rectangle([70, 1400, VW - 70, 1520], radius=22, fill=NAVY)
    cap_font = font("sansb", 30)
    cap_lines = _wrap(d, slide["caption"], cap_font, 880)
    cy = 1430 if len(cap_lines) == 1 else 1416
    for line in cap_lines[:2]:
        d.text((VW / 2, cy), line, font=cap_font, fill=GOLD_BRIGHT, anchor="ma")
        cy += 40

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")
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


def daily_video_script(meta: dict, lang: str) -> list[dict]:
    title = meta.get("title") or "Coach Zuri"
    points = list(meta.get("points") or extract_key_points(title, meta.get("description") or ""))
    while len(points) < 3:
        points.append(title if lang == "es" else title)
    if lang == "en":
        return [
            {
                "kind": "thumb",
                "kicker": "VIDEO OF THE DAY · COACH ZURI",
                "title": title,
                "body": "Today's Vector Games session, straight from the channel.",
                "caption": title,
            },
            {
                "kind": "points",
                "kicker": "KEY POINTS",
                "title": "What Coach Zuri covers",
                "body": points[0],
                "points": points[:3],
                "caption": points[0],
            },
            {
                "kind": "playbook",
                "kicker": "VECTOR GAMES PLAYBOOK",
                "title": "Level 9:30 · 1% shield",
                "body": "Same desk as the live session: map first, size the lot, keep risk at 1%.",
                "caption": "Playbook · Coach Zuri · Vector Games",
            },
            {
                "kind": "cta",
                "kicker": "WATCH THE FULL VIDEO",
                "title": "@vectorgames_",
                "body": DISCLAIMER_EN,
                "caption": meta.get("url") or YOUTUBE,
            },
        ]
    return [
        {
            "kind": "thumb",
            "kicker": "VIDEO DEL DÍA · COACH ZURI",
            "title": title,
            "body": "La sesión de hoy en Vector Games, directo del canal.",
            "caption": title,
        },
        {
            "kind": "points",
            "kicker": "PUNTOS CLAVE",
            "title": "Lo que cubre el Coach Zuri",
            "body": points[0],
            "points": points[:3],
            "caption": points[0],
        },
        {
            "kind": "playbook",
            "kicker": "PLAYBOOK VECTOR GAMES",
            "title": "Nivel 9:30 · Escudo 1%",
            "body": "El mismo escritorio de la sesión: primero el mapa, luego el lote, riesgo al 1%.",
            "caption": "Playbook · Coach Zuri · Vector Games",
        },
        {
            "kind": "cta",
            "kicker": "MIRA EL VIDEO COMPLETO",
            "title": "@vectorgames_",
            "body": DISCLAIMER_ES,
            "caption": meta.get("url") or YOUTUBE,
        },
    ]


def daily_voiceover_text(meta: dict, lang: str) -> str:
    title = meta.get("title") or "Coach Zuri"
    points = list(meta.get("points") or [])[:3]
    point_line = ". ".join(points) if points else title
    if lang == "en":
        return (
            f"Coach Zuri video of the day. {title}. "
            f"{point_line}. "
            "Watch the full session on Vector Games. "
            "Same playbook: level nine thirty, one percent shield, five times mode, "
            "and autopilot PAMM around fifteen percent a month, approximate. You can lose capital."
        )
    return (
        f"Video del día del Coach Zuri. {title}. "
        f"{point_line}. "
        "Míralo completo en Vector Games. "
        "Mismo playbook: nivel nueve treinta, escudo del uno por ciento, modo cinco equis, "
        "y piloto automático PAMM, cerca de quince por ciento mensual aproximado. Puedes perder capital."
    )


def _rounded_paste(base: Image.Image, src: Image.Image, box: tuple[int, int, int, int], radius: int) -> None:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    fitted = src.convert("RGB")
    scale = max(w / fitted.width, h / fitted.height)
    nw, nh = max(1, int(fitted.width * scale)), max(1, int(fitted.height * scale))
    fitted = fitted.resize((nw, nh), Image.LANCZOS)
    left = max(0, (nw - w) // 2)
    top = max(0, (nh - h) // 2)
    fitted = fitted.crop((left, top, left + w, top + h))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    base.paste(fitted, (x0, y0), mask)


def render_daily_slide(
    slide: dict,
    index: int,
    total: int,
    lang: str,
    out_path: Path,
    thumbnail: Path | None = None,
) -> Path:
    img = Image.new("RGB", (VW, VH), NAVY)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([28, 28, VW - 29, VH - 29], radius=36, fill=PARCHMENT)
    d.rounded_rectangle([28, 28, VW - 29, VH - 29], radius=36, outline=GOLD, width=4)

    d.rounded_rectangle([56, 56, VW - 56, 230], radius=28, fill=NAVY)
    _paste_logo(img, (80, 86), 112)
    d.text((214, 96), "VECTOR GAMES", font=font("display", 42, 800), fill=IVORY)
    d.text((214, 154), "COACH ZURI  ·  MERCADO 930", font=font("sansb", 22), fill=GOLD_BRIGHT)

    kicker = slide["kicker"]
    kf = font("sansb", 24)
    kw = int(d.textlength(kicker, font=kf) + 40)
    d.rounded_rectangle([80, 262, 80 + min(kw, 920), 326], radius=22, fill=TERRACOTTA)
    d.text((100, 294), kicker, font=kf, fill=IVORY, anchor="lm")

    kind = slide.get("kind") or "thumb"
    if kind == "thumb" and thumbnail and Path(thumbnail).exists():
        frame = [80, 360, VW - 80, 980]
        d.rounded_rectangle(frame, radius=28, fill=NAVY, outline=GOLD, width=4)
        try:
            thumb = Image.open(thumbnail)
            _rounded_paste(img, thumb, (96, 376, VW - 96, 964), 22)
        except Exception:
            d.rounded_rectangle([96, 376, VW - 96, 964], radius=22, fill=EMERALD)
        title_font = font("display", 48, 800)
        lines = _wrap(d, slide["title"], title_font, 900)
        y = 1020
        for line in lines[:4]:
            d.text((VW / 2, y), line, font=title_font, fill=NAVY, anchor="ma")
            y += 60
        d.text((VW / 2, y + 16), slide["body"], font=font("text", 30, 560), fill=TAUPE, anchor="ma")
    elif kind == "points":
        d.text((VW / 2, 380), slide["title"], font=font("display", 48, 800), fill=NAVY, anchor="ma")
        points = list(slide.get("points") or [slide["body"]])[:3]
        top = 480
        for i, point in enumerate(points):
            y0 = top + i * 250
            d.rounded_rectangle([80, y0, VW - 80, y0 + 220], radius=26, fill=IVORY, outline=GOLD, width=3)
            d.ellipse([112, y0 + 78, 184, y0 + 150], fill=NAVY)
            d.text((148, y0 + 114), str(i + 1), font=font("sansb", 28), fill=GOLD_BRIGHT, anchor="mm")
            pf = font("sansb", 32)
            plines = _wrap(d, point, pf, 760)
            py = y0 + 70 if len(plines) > 1 else y0 + 96
            for line in plines[:3]:
                d.text((214, py), line, font=pf, fill=NAVY)
                py += 42
    else:
        title_font = font("display", 56, 800)
        lines = _wrap(d, slide["title"], title_font, 900)
        y = 420
        for line in lines[:3]:
            d.text((VW / 2, y), line, font=title_font, fill=NAVY, anchor="ma")
            y += 70
        body_font = font("text", 34, 560)
        y += 20
        for line in _wrap(d, slide["body"], body_font, 860)[:6]:
            d.text((VW / 2, y), line, font=body_font, fill=TAUPE, anchor="ma")
            y += 48
        d.rounded_rectangle([80, 760, VW - 80, 1140], radius=28, fill=IVORY, outline=GOLD, width=3)
        rows = (
            [("1", "Nivel 9:30 · mapa NY"), ("2", "Escudo 1% · lotaje"), ("3", "Modo 5× · PAMM")]
            if lang == "es"
            else [("1", "Level 9:30 · NY map"), ("2", "1% shield · lot size"), ("3", "5× mode · PAMM")]
        )
        for i, (num, label) in enumerate(rows):
            ry = 810 + i * 100
            d.rounded_rectangle([120, ry, 196, ry + 64], radius=16, fill=NAVY)
            d.text((158, ry + 32), num, font=font("sansb", 26), fill=GOLD_BRIGHT, anchor="mm")
            d.text((224, ry + 32), label, font=font("sansb", 32), fill=NAVY, anchor="lm")

    d.rounded_rectangle([56, VH - 280, VW - 56, VH - 80], radius=28, fill=EMERALD)
    cta = "VIDEO DEL DÍA  ·  @vectorgames_" if lang == "es" else "VIDEO OF THE DAY  ·  @vectorgames_"
    d.text((VW / 2, VH - 200), cta, font=font("sansb", 28), fill=GOLD_BRIGHT, anchor="mm")
    foot = "No es consejo financiero" if lang == "es" else "Not financial advice"
    d.text((VW / 2, VH - 145), foot, font=font("sansb", 22), fill=IVORY, anchor="mm")

    d.rounded_rectangle([70, 1488, VW - 70, 1608], radius=22, fill=NAVY)
    cap_font = font("sansb", 28)
    cap_lines = _wrap(d, slide["caption"], cap_font, 880)
    cy = 1518 if len(cap_lines) == 1 else 1504
    for line in cap_lines[:2]:
        d.text((VW / 2, cy), line, font=cap_font, fill=GOLD_BRIGHT, anchor="ma")
        cy += 38

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")
    return out_path


# ------------------------------------------------------------------ audio helpers
def write_ambient_wav(path: Path, duration: float, sr: int = 24000) -> Path:
    """Quiet dual-tone bed so a Short still has an audio track if TTS is offline."""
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


def _tts_once(text: str, voice: str, out_mp3: Path) -> bool:
    edge = which("edge-tts")
    if edge:
        try:
            proc = subprocess.run(
                [edge, "--voice", voice, "--text", text, "--write-media", str(out_mp3)],
                timeout=60, capture_output=True,
            )
            if proc.returncode == 0 and out_mp3.exists() and out_mp3.stat().st_size > 1000:
                return True
            log(f"edge-tts {voice} failed: {proc.stderr.decode('utf-8', 'replace')[:240]}")
        except Exception as e:
            log(f"edge-tts error: {e}")
    try:
        import asyncio
        import edge_tts  # type: ignore

        async def _go():
            comm = edge_tts.Communicate(text, voice)
            await comm.save(str(out_mp3))

        asyncio.run(_go())
        if out_mp3.exists() and out_mp3.stat().st_size > 1000:
            return True
    except Exception as e:
        log(f"edge_tts module unavailable: {e}")
    return False


def synthesize_voice(text: str, lang: str, out_mp3: Path, sources: dict) -> Path | None:
    out_mp3 = Path(out_mp3)
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    for voice in voice_candidates(lang, sources):
        if _tts_once(text, voice, out_mp3):
            log(f"voice {voice}")
            return out_mp3
    return None


def media_duration(path: Path) -> float:
    try:
        return ffprobe_info(path)["duration"]
    except Exception:
        if path.suffix.lower() == ".wav":
            return wav_duration(path)
        return 0.0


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
    ffmpeg = which("ffmpeg") or "ffmpeg"
    proc = subprocess.run(
        [ffmpeg, "-i", str(video), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
        timeout=120, capture_output=True,
    )
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError("ffmpeg audio extract failed")
    samples = array.array("h")
    samples.frombytes(proc.stdout)
    return samples


def pick_energy_window(samples: array.array, sr: int, duration: float, clip_len: float) -> float:
    """Return start time (seconds) of the highest-RMS window of length clip_len."""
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


def render_clip(video: Path, start: float, duration: float, hud: Path, srt: Path | None, out_mp4: Path) -> Path:
    ffmpeg = which("ffmpeg") or "ffmpeg"
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    vf = (
        f"scale={VW}:{VH}:force_original_aspect_ratio=increase,"
        f"crop={VW}:{VH},setsar=1,fps=30,format=yuv420p"
    )
    filter_complex = f"[0:v]{vf}[base];[base][1:v]overlay=0:0[hud]"
    maps = ["-map", "[vout]", "-map", "0:a?"]
    if srt and srt.exists():
        srt_esc = str(srt).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        filter_complex += (
            f";[hud]subtitles='{srt_esc}':force_style="
            "'FontName=Liberation Sans,FontSize=18,PrimaryColour=&H00E8C97A,"
            "OutlineColour=&H001A0E0E,BorderStyle=3,Outline=2,Shadow=0,"
            "Alignment=2,MarginV=320'[vout]"
        )
    else:
        filter_complex += ";[hud]copy[vout]"
    cmd = [
        ffmpeg, "-y", "-ss", f"{start:.2f}", "-t", f"{duration:.2f}",
        "-i", str(video), "-i", str(hud),
        "-filter_complex", filter_complex,
        *maps,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-c:a", "aac", "-b:a", "128k", "-shortest",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.run(cmd, timeout=180, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"clip render failed: {proc.stderr.decode('utf-8', 'replace')[-600:]}")
    return out_mp4


def _ken_burns_concat(slide_paths: list[Path], work: Path, audio_path: Path, dur: float, out_mp4: Path) -> Path:
    ffmpeg = which("ffmpeg") or "ffmpeg"
    n = len(slide_paths)
    per = dur / n
    clip_files = []
    for i, slide in enumerate(slide_paths):
        clip = work / f"clip_{i:02d}.mp4"
        frames = max(1, int(round(per * 30)))
        z_expr = "min(1.08,1+0.0009*on)"
        vf = (
            f"scale={VW}:{VH},zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':"
            f"y='ih/2-(ih/zoom/2)':d={frames}:s={VW}x{VH}:fps=30,format=yuv420p"
        )
        proc = subprocess.run(
            [ffmpeg, "-y", "-loop", "1", "-i", str(slide), "-vf", vf,
             "-t", f"{per:.3f}", "-c:v", "libx264", "-preset", "veryfast",
             "-pix_fmt", "yuv420p", str(clip)],
            timeout=90, capture_output=True,
        )
        if proc.returncode != 0:
            proc = subprocess.run(
                [ffmpeg, "-y", "-loop", "1", "-i", str(slide), "-t", f"{per:.3f}",
                 "-vf", f"scale={VW}:{VH},fps=30,format=yuv420p",
                 "-c:v", "libx264", "-preset", "veryfast", str(clip)],
                timeout=60, capture_output=True,
            )
            if proc.returncode != 0:
                raise RuntimeError(proc.stderr.decode("utf-8", "replace")[-400:])
        clip_files.append(clip)

    concat_list = work / "concat.txt"
    concat_list.write_text("".join(f"file '{p.resolve()}'\n" for p in clip_files), encoding="utf-8")
    silent = work / "silent.mp4"
    proc = subprocess.run(
        [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list),
         "-c", "copy", str(silent)],
        timeout=60, capture_output=True,
    )
    if proc.returncode != 0:
        raise RuntimeError("concat failed: " + proc.stderr.decode("utf-8", "replace")[-400:])

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [ffmpeg, "-y", "-i", str(silent), "-i", str(audio_path),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-c:a", "aac", "-b:a", "128k",
         "-t", f"{dur:.2f}", "-shortest",
         "-movflags", "+faststart", str(out_mp4)],
        timeout=90, capture_output=True,
    )
    if proc.returncode != 0:
        raise RuntimeError("mux failed: " + proc.stderr.decode("utf-8", "replace")[-400:])
    return out_mp4


def _fit_voice(voice: Path | None, sources: dict, work: Path, target_default: float) -> tuple[Path, float]:
    audio_path = work / "bed.wav"
    target = float(sources.get("faceless_duration_default") or target_default)
    min_d = float(sources.get("faceless_duration_min") or 22)
    max_d = float(sources.get("faceless_duration_max") or 30)
    ffmpeg_bin = which("ffmpeg") or "ffmpeg"
    if voice:
        audio_path = voice
        raw_dur = media_duration(voice) or target
        if raw_dur > max_d + 0.15:
            tempo = min(2.0, raw_dur / max_d)
            sped = work / "voice_fit.mp3"
            proc = subprocess.run(
                [ffmpeg_bin, "-y", "-i", str(voice), "-filter:a", f"atempo={tempo:.4f}",
                 "-c:a", "libmp3lame", "-q:a", "4", str(sped)],
                timeout=40, capture_output=True,
            )
            if proc.returncode == 0 and sped.exists():
                audio_path = sped
                raw_dur = media_duration(sped) or max_d
            else:
                log("atempo failed; clamping duration")
        dur = raw_dur
    else:
        log("TTS offline — using ambient synth tone")
        dur = target
        write_ambient_wav(audio_path, dur)
    if dur < min_d:
        dur = min_d
    dur = max(min_d, min(max_d, dur if dur >= min_d else target))
    return audio_path, dur


def render_faceless(lang: str, sources: dict, work: Path, out_mp4: Path) -> Path:
    slides_meta = faceless_script(lang)
    slide_dir = work / "slides"
    slide_dir.mkdir(parents=True, exist_ok=True)
    slide_paths = []
    for i, slide in enumerate(slides_meta):
        p = slide_dir / f"slide_{i:02d}.png"
        render_faceless_slide(slide, i, len(slides_meta), lang, p)
        slide_paths.append(p)
    voice = synthesize_voice(voiceover_text(lang), lang, work / "voice.mp3", sources)
    audio_path, dur = _fit_voice(voice, sources, work, 26)
    return _ken_burns_concat(slide_paths, work, audio_path, dur, out_mp4)


def render_daily_recap(lang: str, sources: dict, work: Path, out_mp4: Path, meta: dict) -> Path:
    thumb_path = work / "thumb.jpg"
    download_thumbnail(meta["video_id"], thumb_path, meta.get("thumbnail_url") or "")
    slides_meta = daily_video_script(meta, lang)
    slide_dir = work / "slides"
    slide_dir.mkdir(parents=True, exist_ok=True)
    slide_paths = []
    for i, slide in enumerate(slides_meta):
        p = slide_dir / f"slide_{i:02d}.png"
        render_daily_slide(slide, i, len(slides_meta), lang, p, thumbnail=thumb_path)
        slide_paths.append(p)
    voice = synthesize_voice(daily_voiceover_text(meta, lang), lang, work / "voice.mp3", sources)
    audio_path, dur = _fit_voice(voice, sources, work, 26)
    _ken_burns_concat(slide_paths, work, audio_path, dur, out_mp4)
    preview = work / "preview.png"
    if slide_paths:
        shutil.copy2(slide_paths[0], preview)
    return out_mp4


def resolve_video_url(args, sources: dict, work: Path, meta: dict | None = None) -> str:
    url = (getattr(args, "video_url", "") or "").strip()
    if url:
        return url
    manuals = [u for u in sources.get("manual_video_urls") or [] if u]
    if manuals:
        return manuals[0]
    if meta and meta.get("url"):
        return meta["url"]
    latest = latest_channel_video(sources, work)
    if latest:
        return latest
    raise RuntimeError("no YouTube video URL available")


def try_clip(args, sources: dict, work: Path, lang: str, out_mp4: Path, meta: dict | None = None) -> dict:
    url = resolve_video_url(args, sources, work, meta)
    log(f"clip source: {url}")
    video, subs = download_video(url, work / "dl")
    info = ffprobe_info(video)
    duration_src = info["duration"] or 0
    clip_len = float(sources.get("clip_duration_default") or 30)
    clip_len = max(float(sources["clip_duration_min"]), min(float(sources["clip_duration_max"]), clip_len))
    if duration_src and duration_src < clip_len:
        clip_len = max(8.0, duration_src)
    start = 0.0
    try:
        samples = extract_pcm(video)
        start = pick_energy_window(samples, 16000, duration_src or (len(samples) / 16000), clip_len)
    except Exception as e:
        log(f"energy scan fallback to 0: {e}")
        start = 0.0
    hud = render_hud_overlay(lang, work / "hud.png")
    sliced = None
    if subs:
        sliced = slice_srt(subs, start, clip_len, work / "clip.srt")
    render_clip(video, start, clip_len, hud, sliced, out_mp4)
    result = {"mode": "clip", "video_url": url, "start": start, "duration": clip_len, "captions": bool(sliced)}
    if meta:
        result["video"] = {k: meta.get(k) for k in ("video_id", "title", "url", "points")}
    return result


def try_daily_recap(args, sources: dict, work: Path, lang: str, out_mp4: Path, meta: dict | None = None) -> dict:
    if not meta:
        meta = fetch_latest_video_meta(sources, getattr(args, "video_url", "") or "")
    log(f"daily recap: {meta.get('title')} ({meta.get('url')})")
    render_daily_recap(lang, sources, work, out_mp4, meta)
    return {
        "mode": "recap",
        "video_url": meta.get("url"),
        "video": {k: meta.get(k) for k in ("video_id", "title", "url", "points", "published")},
    }


# ------------------------------------------------------------------ captions + distribution
def tiktok_caption(lang: str, mode: str, video: dict | None = None) -> str:
    video = video or {}
    title = (video.get("title") or "").strip()
    url = (video.get("url") or YOUTUBE).strip()
    if lang == "en":
        if title:
            hook = f"Coach Zuri video of the day: {title}"
        elif mode == "clip":
            hook = "Coach Zuri live clip from Vector Games."
        else:
            hook = "Level 9:30. NY open map with Coach Zuri."
        return (
            f"{hook}\n\n"
            f"{url}\n"
            "5× Mode · Autopilot PAMM · 1% Shield\n"
            f"{SITE_EN}\n"
            f"{TELEGRAM} · {YOUTUBE}\n\n"
            "#Shorts #VectorGames #Mercado930 #NYOpen #TradingStrategy #LotSize\n"
            f"{DISCLAIMER_EN}"
        )
    if title:
        hook = f"Video del día del Coach Zuri: {title}"
    elif mode == "clip":
        hook = "Clip del Coach Zuri en Vector Games."
    else:
        hook = "Nivel 9:30. Mapa de la apertura NY con el Coach Zuri."
    return (
        f"{hook}\n\n"
        f"{url}\n"
        "Modo 5× · Piloto automático PAMM · Escudo 1%\n"
        f"{SITE_ES}\n"
        f"{TELEGRAM} · {YOUTUBE}\n\n"
        "#Shorts #VectorGames #Mercado930 #AperturaNY #Trading #Lotaje\n"
        f"{DISCLAIMER_ES}"
    )


def youtube_snippet(lang: str, mode: str, video: dict | None = None) -> dict:
    video = video or {}
    title_src = (video.get("title") or "").strip()
    url = (video.get("url") or YOUTUBE).strip()
    if lang == "en":
        title = "Coach Zuri video of the day · Vector Games #Shorts"
        if title_src:
            title = f"{title_src[:70]} · Coach Zuri #Shorts"
        elif mode == "clip":
            title = "Coach Zuri clip · Vector Games #Shorts"
        desc = (
            f"{title_src}\n{url}\n\n"
            "Daily NY open map, 5× Mode, Autopilot PAMM (~15%/mo approx., risk of loss), "
            f"and the 1% Shield lot calculator.\n\n{SITE_EN}\n{TELEGRAM}\n{YOUTUBE}\n"
            f"{CRUCIAL}\n{WHOP}\n\n{DISCLAIMER_EN}\n#Shorts"
        )
    else:
        title = "Video del día · Coach Zuri #Shorts"
        if title_src:
            title = f"{title_src[:70]} · Coach Zuri #Shorts"
        elif mode == "clip":
            title = "Clip Coach Zuri · Vector Games #Shorts"
        desc = (
            f"{title_src}\n{url}\n\n"
            "Mapa de la apertura NY, Modo 5×, Piloto automático PAMM (~15%/mes aprox., riesgo de pérdida) "
            f"y Escudo 1%.\n\n{SITE_ES}\n{TELEGRAM}\n{YOUTUBE}\n"
            f"{CRUCIAL}\n{WHOP}\n\n{DISCLAIMER_ES}\n#Shorts"
        )
    return {
        "title": title[:100],
        "description": desc,
        "tags": ["Shorts", "Vector Games", "Mercado 930", "Coach Zuri", "NY Open"],
        "categoryId": "22",
    }


def yt_secrets_present() -> bool:
    return all(os.environ.get(k, "").strip() for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))


def refresh_youtube_token() -> str:
    data = urllib.parse.urlencode({
        "client_id": os.environ["YT_CLIENT_ID"].strip(),
        "client_secret": os.environ["YT_CLIENT_SECRET"].strip(),
        "refresh_token": os.environ["YT_REFRESH_TOKEN"].strip(),
        "grant_type": "refresh_token",
    }).encode("utf-8")
    req = urllib.request.Request(YT_TOKEN_URL, data=data, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    token = payload.get("access_token")
    if not token:
        raise RuntimeError(f"YouTube token refresh failed: {payload}")
    return token


def upload_youtube_short(mp4: Path, lang: str, mode: str, video: dict | None = None) -> dict:
    token = refresh_youtube_token()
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
        return json.loads(resp.read().decode("utf-8"))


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
    out_dir.mkdir(parents=True, exist_ok=True)
    dest_mp4 = out_dir / "short.mp4"
    if Path(mp4).resolve() != dest_mp4.resolve():
        shutil.copy2(mp4, dest_mp4)
    (out_dir / "caption_tiktok.txt").write_text(caption + "\n", encoding="utf-8")
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    preview_src = Path(mp4).parent / "preview.png"
    preview_dst = out_dir / "preview.png"
    if preview_src.exists() and preview_src.resolve() != preview_dst.resolve():
        shutil.copy2(preview_src, preview_dst)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Coach Zuri clipper + daily video Shorts")
    p.add_argument("--mode", default="auto", choices=["auto", "clip", "faceless", "recap"])
    p.add_argument("--video-url", default="")
    p.add_argument("--lang", default="es", choices=["es", "en"])
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--scheduled", action="store_true")
    p.add_argument("--out-dir", default=str(OUT_DIR))
    p.add_argument("--sources", default=str(SOURCES_PATH))
    p.add_argument("--now", default="")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.now:
        now = dt.datetime.fromisoformat(args.now)
        now = now.replace(tzinfo=ET_TZ) if now.tzinfo is None else now.astimezone(ET_TZ)
    else:
        now = dt.datetime.now(ET_TZ)

    if args.scheduled and not scheduled_window_ok(now):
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
        meta["video"] = {k: video_meta.get(k) for k in ("video_id", "title", "url", "points", "published")}
    except Exception as e:
        log(f"daily video metadata unavailable: {e}")

    try:
        if args.mode == "faceless":
            if video_meta:
                meta.update(try_daily_recap(args, sources, work, lang, out_mp4, video_meta))
            else:
                render_faceless(lang, sources, work, out_mp4)
                meta["mode"] = "faceless"
        elif args.mode == "recap":
            meta.update(try_daily_recap(args, sources, work, lang, out_mp4, video_meta))
        elif args.mode == "clip":
            meta.update(try_clip(args, sources, work, lang, out_mp4, video_meta))
        else:
            try:
                meta.update(try_clip(args, sources, work, lang, out_mp4, video_meta))
            except Exception as e:
                log(f"auto clip failed ({e}); falling back to Coach Zuri daily recap")
                if video_meta:
                    meta.update(try_daily_recap(args, sources, work, lang, out_mp4, video_meta))
                else:
                    render_faceless(lang, sources, work, out_mp4)
                    meta["mode"] = "faceless"
                meta["fallback_reason"] = str(e)
                mode_used = meta.get("mode") or "recap"
    except Exception as e:
        if args.mode == "clip":
            log(f"clip mode failed: {e}")
            return 1
        log(f"engine error: {e}")
        return 1

    info = ffprobe_info(out_mp4)
    meta["probe"] = info
    video_for_copy = meta.get("video") or video_meta
    caption = tiktok_caption(lang, meta.get("mode") or mode_used, video_for_copy)
    snippet = youtube_snippet(lang, meta.get("mode") or mode_used, video_for_copy)
    meta["youtube_title"] = snippet["title"]
    meta["youtube_description"] = snippet["description"]
    write_package(out_dir, out_mp4, caption, meta)
    log(f"wrote {out_dir / 'short.mp4'} {info['width']}x{info['height']} {info['duration']:.2f}s")

    if args.dry_run:
        print(caption)
        print(f"MP4 {out_dir / 'short.mp4'}  {info['width']}x{info['height']}  {info['duration']:.2f}s")
        return 0

    if yt_secrets_present():
        try:
            yt = upload_youtube_short(out_dir / "short.mp4", lang, meta.get("mode") or "recap", video_for_copy)
            meta["youtube_id"] = yt.get("id")
            log(f"YouTube Short uploaded: {yt.get('id')}")
        except Exception as e:
            log(f"YouTube upload failed: {e}")
            return 1
    else:
        log("YouTube secrets missing — skip Shorts upload")

    if telegram_ready():
        try:
            send_telegram_package(out_dir / "short.mp4", caption)
            log("TikTok package sent to Telegram")
        except Exception as e:
            log(f"Telegram delivery failed: {e}")
            return 1
    else:
        log("Telegram TikTok delivery secrets missing — artifact only")

    write_package(out_dir, out_dir / "short.mp4", caption, meta)
    print(caption)
    return 0


if __name__ == "__main__":
    sys.exit(main())
