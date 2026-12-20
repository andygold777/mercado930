#!/usr/bin/env python3
"""
Coach Zuri clipper + faceless vertical Shorts engine for Mercado 930 / Vector Games.

Mode A (clip): yt-dlp latest public video, high-energy 25–35s cut, 1080×1920 HUD.
Mode B (faceless): Pillow slides + FFmpeg + edge-tts (synth fallback).
Auto: try clip, fall back to faceless.

Usage:
  python3 automation/shorts_engine.py --mode faceless --dry-run --lang es
  python3 automation/shorts_engine.py --mode auto --scheduled
  python3 automation/shorts_engine.py --mode clip --video-url URL --dry-run
"""
from __future__ import annotations

import argparse
import array
import datetime as dt
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import wave
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from brand import (  # noqa: E402
    CALC_ES,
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
    PARCHMENT_DEEP,
    SITE_EN,
    SITE_ES,
    TAUPE,
    TELEGRAM,
    TERRACOTTA,
    WHOP,
    YOUTUBE,
    font,
)

ET = ZoneInfo("America/New_York")
VW, VH = 1080, 1920
OUT_DIR = REPO / "output" / "shorts"
WORK_DIR = HERE / "work"
SOURCES_PATH = HERE / "sources.json"
YT_TOKEN_URL = "https://oauth2.googleapis.com/token"
YT_UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"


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
    # top bar
    d.rounded_rectangle([36, 48, VW - 36, 210], radius=28, fill=(14, 26, 38, 230))
    d.rounded_rectangle([36, 48, VW - 36, 210], radius=28, outline=(196, 154, 69, 255), width=3)
    img_rgb = img.convert("RGBA")
    _paste_logo(img_rgb, (56, 78), 100)
    d = ImageDraw.Draw(img_rgb)
    d.text((176, 86), "VECTOR GAMES", font=font("display", 42, 800), fill=IVORY)
    hud = "COACH ZURI  ·  LVL 9:30" if lang == "es" else "COACH ZURI  ·  LVL 9:30"
    d.text((176, 142), hud, font=font("sansb", 24), fill=GOLD_BRIGHT)
    d.rounded_rectangle([780, 92, 1020, 164], radius=18, fill=(181, 70, 52, 240))
    d.text((900, 128), "HUD LIVE", font=font("sansb", 22), fill=IVORY, anchor="mm")

    # bottom CTA
    d.rounded_rectangle([36, VH - 280, VW - 36, VH - 72], radius=28, fill=(17, 42, 35, 235))
    d.rounded_rectangle([36, VH - 280, VW - 36, VH - 72], radius=28, outline=(196, 154, 69, 255), width=3)
    cta = "5× POWER-UP + PAMM  ·  @mercado930"
    d.text((VW / 2, VH - 200), cta, font=font("sansb", 30), fill=GOLD_BRIGHT, anchor="mm")
    sub = "Mapa NY · 1% Shield · Vector Games" if lang == "es" else "NY map · 1% Shield · Vector Games"
    d.text((VW / 2, VH - 145), sub, font=font("sansb", 24), fill=IVORY, anchor="mm")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img_rgb.save(out_path, "PNG")
    return out_path


def _wrap(draw, text, face, max_w):
    words = text.split()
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
    return lines or [text]


def faceless_script(lang: str) -> list[dict]:
    if lang == "en":
        return [
            {"kicker": "LVL 9:30", "title": "Daily Boss Fight", "body": "NY open is the level start. Read the map before you click.", "caption": "LVL 9:30 · Daily Boss Fight"},
            {"kicker": "PRE-MARKET MAP", "title": "US30 · NAS100 · Gold", "body": "SPX500, XAU/USD and EUR/USD on the board before the bell.", "caption": "Pre-market map before 9:30 NY"},
            {"kicker": "5× POWER-UP", "title": "400% bonus account", "body": "Deposit up to $10,000. Instant 400% credit. Trade with 5× capital from day one.", "caption": "5× Power-Up · 400% bonus"},
            {"kicker": "AFK MODE", "title": "PAMM auto-play", "body": PAMM_RISK_EN, "caption": "AFK Mode · ~15%/mo approx. Risk of loss."},
            {"kicker": "1% SHIELD", "title": "Protect your HP", "body": "Lot size calculator + Vector Games playbook with Coach Zuri.", "caption": "1% Shield · lot calculator"},
            {"kicker": "THE GUILD", "title": "@mercado930", "body": DISCLAIMER_EN, "caption": "Join @mercado930 · Vector Games"},
        ]
    return [
        {"kicker": "LVL 9:30", "title": "Boss Fight diario", "body": "La apertura de NY es el start del nivel. Lee el mapa antes del click.", "caption": "LVL 9:30 · Boss Fight diario"},
        {"kicker": "MAPA PRE-MARKET", "title": "US30 · NAS100 · Oro", "body": "SPX500, XAU/USD y EUR/USD en el tablero antes de la campana.", "caption": "Mapa pre-market antes de 9:30 NY"},
        {"kicker": "5× POWER-UP", "title": "Cuenta bono 400%", "body": "Deposita hasta $10,000. Crédito 400% al instante. Opera con 5× capital desde el día uno.", "caption": "5× Power-Up · cuenta 400%"},
        {"kicker": "AFK MODE", "title": "PAMM auto-play", "body": PAMM_RISK_ES, "caption": "AFK Mode · ~15%/mes aprox. Hay riesgo."},
        {"kicker": "1% SHIELD", "title": "Protege tu HP", "body": "Calculadora de lotaje + playbook Vector Games con el Coach Zuri.", "caption": "1% Shield · calculadora de lotaje"},
        {"kicker": "EL GREMIO", "title": "@mercado930", "body": DISCLAIMER_ES, "caption": "Entra a @mercado930 · Vector Games"},
    ]


def voiceover_text(lang: str) -> str:
    if lang == "en":
        return (
            "Level nine thirty. Daily boss fight. Read the New York map before you click. "
            "US30, Nasdaq, gold, euro. "
            "Five times power-up: deposit up to ten thousand, instant four hundred percent credit, trade with five times capital. "
            "AFK mode PAMM, about fifteen percent a month, approximate, hands-free. You can lose capital. "
            "One percent shield: protect your HP with the lot calculator. "
            "Join the guild at mercado930."
        )
    return (
        "Nivel nueve treinta. Boss fight diario. Lee el mapa de Nueva York antes del click. "
        "US30, Nasdaq, oro y euro. "
        "Power-up cinco equis: deposita hasta diez mil, crédito cuatrocientos por ciento al instante, opera con cinco veces tu capital. "
        "Modo AFK, PAMM, cerca de quince por ciento mensual aproximado, hands-free. Puedes perder capital. "
        "Escudo del uno por ciento: protege tu HP con la calculadora de lotaje. "
        "Entra al gremio, arroba mercado930."
    )


def render_faceless_slide(slide: dict, index: int, total: int, lang: str, out_path: Path) -> Path:
    img = Image.new("RGB", (VW, VH), NAVY)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([28, 28, VW - 29, VH - 29], radius=36, fill=PARCHMENT)
    d.rounded_rectangle([28, 28, VW - 29, VH - 29], radius=36, outline=GOLD, width=4)

    d.rounded_rectangle([56, 64, VW - 56, 250], radius=28, fill=NAVY)
    _paste_logo(img, (80, 96), 120)
    d.text((224, 108), "VECTOR GAMES", font=font("display", 44, 800), fill=IVORY)
    d.text((224, 168), "MERCADO 930  ·  STRATEGY HUD", font=font("sansb", 22), fill=GOLD_BRIGHT)

    # XP
    xp = 40 + index * 9
    d.rounded_rectangle([80, 290, VW - 80, 322], radius=16, fill=PARCHMENT_DEEP)
    fill = 80 + int((VW - 160) * xp / 100)
    d.rounded_rectangle([80, 290, fill, 322], radius=16, fill=GOLD)
    d.text((80, 340), f"SLIDE {index + 1}/{total}   ·   XP {xp}%", font=font("mono", 22), fill=NAVY)

    d.rounded_rectangle([80, 400, 520, 470], radius=20, fill=TERRACOTTA)
    d.text((300, 435), slide["kicker"], font=font("sansb", 26), fill=IVORY, anchor="mm")

    title_font = font("display", 64, 800)
    lines = _wrap(d, slide["title"], title_font, 900)
    y = 530
    for line in lines[:3]:
        d.text((VW / 2, y), line, font=title_font, fill=NAVY, anchor="ma")
        y += 78

    body_font = font("text", 36, 560)
    body_lines = _wrap(d, slide["body"], body_font, 880)
    y += 30
    for line in body_lines[:6]:
        d.text((VW / 2, y), line, font=body_font, fill=TAUPE, anchor="ma")
        y += 50

    # mid-screen quest board so the 9:16 frame stays dense and game-like
    d.rounded_rectangle([80, 980, VW - 80, 1288], radius=28, fill=IVORY, outline=GOLD, width=3)
    board = "QUEST LOG" if lang == "en" else "BITÁCORA"
    d.text((110, 1004), board, font=font("sansb", 22), fill=GOLD_DARK)
    rows = (
        [("I", "Read the NY map"), ("II", "Equip 1% Shield"), ("III", "Wait for 9:30")]
        if lang == "en"
        else [("I", "Lee el mapa NY"), ("II", "Equipa el 1% Shield"), ("III", "Espera las 9:30")]
    )
    for i, (num, label) in enumerate(rows):
        ry = 1056 + i * 70
        d.rounded_rectangle([110, ry, 186, ry + 52], radius=14, fill=NAVY)
        d.text((148, ry + 26), num, font=font("sansb", 22), fill=GOLD_BRIGHT, anchor="mm")
        d.text((210, ry + 26), label, font=font("sansb", 28), fill=NAVY, anchor="lm")

    # stat pills
    pills = ["LVL 9:30", "5× POWER-UP", "1% SHIELD"]
    px = 90
    py = 1480
    for pill in pills:
        pf = font("sansb", 22)
        pw = int(d.textlength(pill, font=pf) + 36)
        d.rounded_rectangle([px, py, px + pw, py + 56], radius=28, fill=IVORY, outline=GOLD, width=2)
        d.text((px + pw / 2, py + 28), pill, font=pf, fill=NAVY, anchor="mm")
        px += pw + 16

    d.rounded_rectangle([56, VH - 280, VW - 56, VH - 80], radius=28, fill=EMERALD)
    cta = "5× POWER-UP + PAMM  ·  @mercado930"
    d.text((VW / 2, VH - 200), cta, font=font("sansb", 28), fill=GOLD_BRIGHT, anchor="mm")
    foot = "No es consejo financiero" if lang == "es" else "Not financial advice"
    d.text((VW / 2, VH - 145), foot, font=font("sansb", 22), fill=IVORY, anchor="mm")

    # burned-in caption plate
    d.rounded_rectangle([70, 1320, VW - 70, 1440], radius=22, fill=NAVY)
    cap_font = font("sansb", 30)
    cap_lines = _wrap(d, slide["caption"], cap_font, 880)
    cy = 1350 if len(cap_lines) == 1 else 1336
    for line in cap_lines[:2]:
        d.text((VW / 2, cy), line, font=cap_font, fill=GOLD_BRIGHT, anchor="ma")
        cy += 40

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


def synthesize_voice(text: str, lang: str, out_mp3: Path, sources: dict) -> Path | None:
    edge = which("edge-tts")
    voice = sources.get("voice_es" if lang == "es" else "voice_en")
    out_mp3 = Path(out_mp3)
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    if edge:
        try:
            proc = subprocess.run(
                [edge, "--voice", voice, "--text", text, "--write-media", str(out_mp3)],
                timeout=60, capture_output=True,
            )
            if proc.returncode == 0 and out_mp3.exists() and out_mp3.stat().st_size > 1000:
                return out_mp3
            log(f"edge-tts failed: {proc.stderr.decode('utf-8', 'replace')[:300]}")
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
            return out_mp3
    except Exception as e:
        log(f"edge_tts module unavailable: {e}")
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


def latest_channel_video(sources: dict) -> str | None:
    binary = ytdlp_bin()
    if not binary:
        log("yt-dlp not installed")
        return None
    url = sources.get("channel_videos_url") or (sources["channel_url"].rstrip("/") + "/videos")
    try:
        proc = subprocess.run(
            [binary, "--flat-playlist", "--playlist-end", "1", "--print", "%(id)s",
             "--no-warnings", url],
            timeout=90, capture_output=True, text=True,
        )
    except Exception as e:
        log(f"yt-dlp list failed: {e}")
        return None
    if proc.returncode != 0:
        log(f"yt-dlp list error: {proc.stderr[-400:]}")
        return None
    vid = (proc.stdout or "").strip().splitlines()
    if not vid:
        return None
    return f"https://www.youtube.com/watch?v={vid[0].strip()}"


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
    # skip a little intro/outro when the source is long enough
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


def render_faceless(lang: str, sources: dict, work: Path, out_mp4: Path) -> Path:
    ffmpeg = which("ffmpeg") or "ffmpeg"
    slides_meta = faceless_script(lang)
    slide_dir = work / "slides"
    slide_dir.mkdir(parents=True, exist_ok=True)
    slide_paths = []
    for i, slide in enumerate(slides_meta):
        p = slide_dir / f"slide_{i:02d}.png"
        render_faceless_slide(slide, i, len(slides_meta), lang, p)
        slide_paths.append(p)

    voice = synthesize_voice(voiceover_text(lang), lang, work / "voice.mp3", sources)
    audio_path = work / "bed.wav"
    target = float(sources.get("faceless_duration_default") or 26)
    min_d = float(sources.get("faceless_duration_min") or 22)
    max_d = float(sources.get("faceless_duration_max") or 30)
    ffmpeg_bin = which("ffmpeg") or "ffmpeg"
    if voice:
        audio_path = voice
        raw_dur = media_duration(voice) or target
        if raw_dur > max_d + 0.15:
            # Keep the full line: speed the VO into the 22–30s Shorts window.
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
    n = len(slide_paths)
    per = dur / n

    # Ken Burns-ish: zoom each still, then concat with short fades.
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
            # fallback: static slide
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


def try_clip(args, sources: dict, work: Path, lang: str, out_mp4: Path) -> dict:
    url = (args.video_url or "").strip()
    if not url:
        manuals = [u for u in sources.get("manual_video_urls") or [] if u]
        url = manuals[0] if manuals else ""
    if not url:
        url = latest_channel_video(sources) or ""
    if not url:
        raise RuntimeError("no YouTube video URL available")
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
    return {"mode": "clip", "video_url": url, "start": start, "duration": clip_len, "captions": bool(sliced)}


# ------------------------------------------------------------------ captions + distribution
def tiktok_caption(lang: str, mode: str) -> str:
    if lang == "en":
        hook = "LVL 9:30 just loaded. Daily boss fight on the NY open."
        if mode == "clip":
            hook = "Coach Zuri just dropped a raid cue. Clip from Vector Games."
        return (
            f"{hook}\n\n"
            "5× Power-Up · AFK Mode PAMM · 1% Shield\n"
            f"{SITE_EN}\n"
            f"{TELEGRAM} · {YOUTUBE}\n\n"
            "#Shorts #VectorGames #Mercado930 #NYOpen #TradingStrategy #LotSize\n"
            f"{DISCLAIMER_EN}"
        )
    hook = "LVL 9:30 cargado. Boss fight diario en la apertura de NY."
    if mode == "clip":
        hook = "El Coach Zuri soltó una pista del raid. Clip de Vector Games."
    return (
        f"{hook}\n\n"
        "5× Power-Up · AFK Mode PAMM · 1% Shield\n"
        f"{SITE_ES}\n"
        f"{TELEGRAM} · {YOUTUBE}\n\n"
        "#Shorts #VectorGames #Mercado930 #AperturaNY #Trading #Lotaje\n"
        f"{DISCLAIMER_ES}"
    )


def youtube_snippet(lang: str, mode: str) -> dict:
    if lang == "en":
        title = "LVL 9:30 Boss Fight · Vector Games #Shorts"
        if mode == "clip":
            title = "Coach Zuri raid clip · Vector Games #Shorts"
        desc = (
            "Daily NY open map, 5× Power-Up, AFK Mode PAMM (~15%/mo approx., risk of loss), "
            f"and the 1% Shield lot calculator.\n\n{SITE_EN}\n{TELEGRAM}\n{YOUTUBE}\n"
            f"{CRUCIAL}\n{WHOP}\n\n{DISCLAIMER_EN}\n#Shorts"
        )
    else:
        title = "LVL 9:30 Boss Fight · Vector Games #Shorts"
        if mode == "clip":
            title = "Clip Coach Zuri · Vector Games #Shorts"
        desc = (
            "Mapa de la apertura NY, 5× Power-Up, AFK Mode PAMM (~15%/mes aprox., riesgo de pérdida) "
            f"y 1% Shield.\n\n{SITE_ES}\n{TELEGRAM}\n{YOUTUBE}\n"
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


def upload_youtube_short(mp4: Path, lang: str, mode: str) -> dict:
    token = refresh_youtube_token()
    snippet = youtube_snippet(lang, mode)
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
    parts = []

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


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Coach Zuri clipper + faceless Shorts")
    p.add_argument("--mode", default="auto", choices=["auto", "clip", "faceless"])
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
        now = now.replace(tzinfo=ET) if now.tzinfo is None else now.astimezone(ET)
    else:
        now = dt.datetime.now(ET)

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
    try:
        if args.mode == "faceless":
            render_faceless(lang, sources, work, out_mp4)
            meta["mode"] = "faceless"
        elif args.mode == "clip":
            meta.update(try_clip(args, sources, work, lang, out_mp4))
        else:
            try:
                meta.update(try_clip(args, sources, work, lang, out_mp4))
            except Exception as e:
                log(f"auto clip failed ({e}); falling back to faceless")
                render_faceless(lang, sources, work, out_mp4)
                meta["mode"] = "faceless"
                meta["fallback_reason"] = str(e)
                mode_used = "faceless"
    except Exception as e:
        if args.mode == "clip":
            log(f"clip mode failed: {e}")
            return 1
        log(f"engine error: {e}")
        return 1

    info = ffprobe_info(out_mp4)
    meta["probe"] = info
    caption = tiktok_caption(lang, meta.get("mode") or mode_used)
    write_package(out_dir, out_mp4, caption, meta)
    log(f"wrote {out_dir / 'short.mp4'} {info['width']}x{info['height']} {info['duration']:.2f}s")

    if args.dry_run:
        print(caption)
        print(f"MP4 {out_dir / 'short.mp4'}  {info['width']}x{info['height']}  {info['duration']:.2f}s")
        return 0

    if yt_secrets_present():
        try:
            yt = upload_youtube_short(out_dir / "short.mp4", lang, meta.get("mode") or "faceless")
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
