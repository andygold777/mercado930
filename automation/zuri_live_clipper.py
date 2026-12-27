#!/usr/bin/env python3
"""100% Real Coach Zuri Live Stream Clipping Engine (9:16 Vertical).

Clips Coach Zuri's actual YouTube live trading streams & War Room videos
(@vectorgames_, UC5XXALyV0HwtjbGwiDtuGGA) with:
  - His REAL video footage (live 6-panel TradingView split-screen or clean
    single-frame center viewport — ZERO generic unrelated B-roll),
  - His REAL English voice (broadcast-leveled & cleaned),
  - Word-by-word kinetic captions (Spanish for Mercado 930, English for
    Andrew Trades Daily) synced to what he is actually saying,
  - Persistent anti-repeat (video_id, start_s, end_s) moment tracking.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

W = 1080
H = 1920
FPS = 30

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_HISTORY_PATH = REPO_ROOT / "automation" / "state" / "zuri_clip_history.json"
DEFAULT_CHANNEL_ID = "UC5XXALyV0HwtjbGwiDtuGGA"
DEFAULT_STREAMS_URL = f"https://www.youtube.com/channel/{DEFAULT_CHANNEL_ID}/streams"

# Normalized crop boxes (x, y, w, h) for Coach Zuri's 6-panel TradingView live stream.
# Each box focuses on the active right-hand live candles, VG arrows, and price scale
# while strictly excluding the Windows taskbar, top-right QR code, sidebars, and live chat.
LIVE_STREAM_PANELS: dict[str, tuple[float, float, float, float]] = {
    "us30_1m": (0.145, 0.168, 0.275, 0.214),
    "us30_3m": (0.480, 0.168, 0.280, 0.214),
    "spx_1m": (0.125, 0.405, 0.280, 0.200),
    "spx_3m": (0.455, 0.405, 0.255, 0.200),
    "nas_1m": (0.115, 0.618, 0.290, 0.204),
    "nas_3m": (0.460, 0.618, 0.260, 0.204),  # avoids bottom-right YouTube chat & Windows taskbar
}

PANEL_LABELS: dict[str, dict[str, str]] = {
    "us30_1m": {"es": "US30 · 1M EN VIVO", "en": "US30 · 1M LIVE"},
    "us30_3m": {"es": "US30 · 3M EN VIVO", "en": "US30 · 3M LIVE"},
    "spx_1m": {"es": "SPX500 · 1M EN VIVO", "en": "SPX500 · 1M LIVE"},
    "spx_3m": {"es": "SPX500 · 3M EN VIVO", "en": "SPX500 · 3M LIVE"},
    "nas_1m": {"es": "NAS100 · 1M EN VIVO", "en": "NAS100 · 1M LIVE"},
    "nas_3m": {"es": "NAS100 · 3M EN VIVO", "en": "NAS100 · 3M LIVE"},
}

# Vertical layout geometry (1080 x 1920)
HEADER_H = 220
TOP_PANEL_Y = 220
PANEL_H = 560
DIVIDER_Y = 780
DIVIDER_H = 40
BOTTOM_PANEL_Y = 820
CAPTION_STAGE_Y = 1380  # 540px dedicated dark obsidian studio caption stage


def _run(cmd: list[str], *, check: bool = True, timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=check, capture_output=True, text=True, timeout=timeout)


def _find_font(bold: bool = True) -> str:
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    )
    for c in candidates:
        if os.path.exists(c):
            return c
    return ""


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = _find_font(bold=bold)
    if path:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default()


def _ytdlp_cmd() -> list[str] | None:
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


def probe_streams(path: Path) -> dict[str, Any]:
    """Return video/audio stream presence, dimensions, and duration via ffprobe."""
    if not path.is_file() or path.stat().st_size < 16_000:
        return {"has_video": False, "has_audio": False, "width": 0, "height": 0, "duration": 0.0}
    try:
        proc = _run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "stream=codec_type,width,height",
                "-show_entries", "format=duration",
                "-of", "json",
                str(path),
            ],
            check=False,
            timeout=30,
        )
        if proc.returncode != 0:
            return {"has_video": False, "has_audio": False, "width": 0, "height": 0, "duration": 0.0}
        data = json.loads(proc.stdout or "{}")
    except Exception:
        return {"has_video": False, "has_audio": False, "width": 0, "height": 0, "duration": 0.0}
    streams = data.get("streams") or []
    has_v = False
    has_a = False
    w = 0
    h = 0
    for s in streams:
        if s.get("codec_type") == "video":
            has_v = True
            w = max(w, int(s.get("width") or 0))
            h = max(h, int(s.get("height") or 0))
        elif s.get("codec_type") == "audio":
            has_a = True
    dur = float((data.get("format") or {}).get("duration") or 0.0)
    return {"has_video": has_v, "has_audio": has_a, "width": w, "height": h, "duration": dur}


# ---------------------------------------------------------------------------
# Persistent Anti-Repeat Moment History
# ---------------------------------------------------------------------------

def load_clip_history(path: Path | None = None) -> list[dict[str, Any]]:
    p = path or DEFAULT_HISTORY_PATH
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("entries"), list):
            return list(data["entries"])
        if isinstance(data, list):
            return list(data)
    except Exception:
        pass
    return []


def save_clip_history(entries: list[dict[str, Any]], path: Path | None = None) -> Path:
    p = path or DEFAULT_HISTORY_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "entries": entries[-200:],
    }
    p.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return p


def is_moment_used(
    video_id: str,
    start_s: float,
    end_s: float,
    history: list[dict[str, Any]],
    *,
    lang: str | None = None,
    min_gap_s: float = 20.0,
) -> bool:
    """Return True if (video_id, start_s..end_s) overlaps or is within min_gap_s of a prior clip."""
    vid = str(video_id or "").strip()
    if not vid:
        return False
    for entry in history:
        if str(entry.get("video_id") or "").strip() != vid:
            continue
        if lang and entry.get("lang") and str(entry.get("lang")) != str(lang):
            continue
        e_start = float(entry.get("start_s", -9999.0))
        e_end = float(entry.get("end_s", -9999.0))
        if start_s <= e_end + min_gap_s and end_s >= e_start - min_gap_s:
            return True
    return False


def record_used_moment(
    *,
    video_id: str,
    start_s: float,
    end_s: float,
    clip_id: str,
    lang: str,
    path: Path | None = None,
) -> list[dict[str, Any]]:
    entries = load_clip_history(path)
    entries.append(
        {
            "video_id": str(video_id),
            "start_s": round(float(start_s), 2),
            "end_s": round(float(end_s), 2),
            "clip_id": str(clip_id),
            "lang": str(lang),
            "rendered_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
    )
    save_clip_history(entries, path)
    return entries


def select_unclipped_live_moment(
    manifest: dict[str, Any],
    lang: str,
    when: dt.date | dt.datetime,
    *,
    history: list[dict[str, Any]] | None = None,
    clip_id: str | None = None,
    slot: str | None = None,
) -> dict[str, Any]:
    """Select an unclipped Coach Zuri live stream moment with strict anti-repeat."""
    pool = list(manifest.get("live_stream_clips") or [])
    if not pool:
        pool = list(manifest.get("clips") or [])
    if not pool:
        raise ValueError("No Coach Zuri clips available in manifest")

    if clip_id:
        for c in pool:
            if c.get("id") == clip_id:
                return dict(c)
        for c in manifest.get("clips") or []:
            if c.get("id") == clip_id:
                return dict(c)
        raise ValueError(f"Unknown Coach Zuri clip_id: {clip_id!r}")

    hist = history if history is not None else load_clip_history()
    d = when.date() if isinstance(when, dt.datetime) else when
    slot_offset = {"morning_open": 0, "midday_recap": 1, "evening_zuri": 2}.get(str(slot or ""), 0)
    lang_offset = 0 if lang == "es" else 3
    start_idx = (d.toordinal() + slot_offset + lang_offset) % len(pool)

    # Rotate starting at deterministic daily/slot/lang offset and pick first unused moment
    ordered = [pool[(start_idx + i) % len(pool)] for i in range(len(pool))]
    for cand in ordered:
        vid = str(cand.get("video_id") or manifest.get("source_audio_video_id") or "")
        s = float(cand.get("start_s", 0.0))
        e = float(cand.get("end_s", 0.0))
        if not is_moment_used(vid, s, e, hist, lang=lang):
            return dict(cand)

    # If all moments for this lang have been used, cycle least-recently-used cleanly
    return dict(ordered[0])


# ---------------------------------------------------------------------------
# YouTube Segment & Fresh Stream Fetching
# ---------------------------------------------------------------------------

def _fmt_section_ts(sec: float) -> str:
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60.0
    if h > 0:
        return f"{h}:{m:02d}:{s:05.2f}"
    return f"{m}:{s:05.2f}"


def download_youtube_segment(
    video_id: str,
    start_s: float,
    end_s: float,
    dest: Path,
) -> Path | None:
    """Download only [start_s, end_s] of a Coach Zuri YouTube video with BOTH video + audio."""
    existing = probe_streams(dest)
    if existing["has_video"] and existing["has_audio"] and existing["duration"] >= 8.0:
        return dest
    cmd0 = _ytdlp_cmd()
    if not cmd0 or not video_id:
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    outtmpl = str(dest.with_suffix(".%(ext)s"))
    section = f"*{_fmt_section_ts(start_s)}-{_fmt_section_ts(end_s)}"
    cmd = [
        *cmd0,
        "-f", "bv*[height<=1080][vcodec^=avc1]+ba[ext=m4a]/b[height<=1080][ext=mp4]/b[height<=720]/bv*[height<=1080]+ba/b",
        "--merge-output-format", "mp4",
        "--download-sections", section,
        "--force-keyframes-at-cuts",
        "--no-playlist",
        "--no-warnings",
        "-o", outtmpl,
        f"https://www.youtube.com/watch?v={video_id}",
    ]
    if shutil.which("node"):
        cmd.extend(["--js-runtimes", "node"])
    cookies_raw = (os.environ.get("YT_COOKIES_TXT") or "").strip()
    if cookies_raw:
        cookie_path = dest.parent / "yt_cookies.txt"
        cookie_path.write_text(
            cookies_raw if cookies_raw.endswith("\n") else cookies_raw + "\n",
            encoding="utf-8",
        )
        cmd.extend(["--cookies", str(cookie_path)])
    try:
        subprocess.run(cmd, timeout=180, capture_output=True, text=True)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"[zuri_live_clipper] segment download failed for {video_id} ({section}): {exc}")
        return None

    for cand in [dest, *sorted(dest.parent.glob(f"{dest.stem}.*"))]:
        if cand.suffix.lower() not in {".mp4", ".mkv", ".webm"}:
            continue
        info = probe_streams(cand)
        if info["has_video"] and info["has_audio"] and info["duration"] >= 8.0:
            return cand
    return None


def discover_fresh_zuri_streams(limit: int = 12) -> list[dict[str, Any]]:
    """List recent @vectorgames_ YouTube live streams via yt-dlp --flat-playlist."""
    cmd0 = _ytdlp_cmd()
    if not cmd0:
        return []
    cmd = [
        *cmd0,
        "--flat-playlist",
        "--playlist-end", str(max(1, limit)),
        "--print", "%(id)s\t%(duration)s\t%(title)s",
        DEFAULT_STREAMS_URL,
    ]
    try:
        proc = subprocess.run(cmd, timeout=45, capture_output=True, text=True)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if proc.returncode != 0:
        return []
    out: list[dict[str, Any]] = []
    for line in (proc.stdout or "").splitlines():
        parts = line.split("\t", 2)
        if len(parts) < 3 or not parts[0].strip():
            continue
        try:
            dur = float(parts[1]) if parts[1] not in ("NA", "None", "") else 0.0
        except ValueError:
            dur = 0.0
        out.append({"video_id": parts[0].strip(), "duration": dur, "title": parts[2].strip()})
    return out


# ---------------------------------------------------------------------------
# 9:16 Studio Frame Overlay (PNG 1080x1920)
# ---------------------------------------------------------------------------

def _wrap_headline(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_w: int) -> list[str]:
    words = text.upper().split()
    lines: list[str] = []
    cur: list[str] = []
    for w in words:
        test = " ".join(cur + [w])
        bb = draw.textbbox((0, 0), test, font=font)
        if bb[2] - bb[0] <= max_w or not cur:
            cur.append(w)
        else:
            lines.append(" ".join(cur))
            cur = [w]
    if cur:
        lines.append(" ".join(cur))
    return lines[:2]


def render_live_clip_frame_overlay(
    *,
    headline: str,
    lang: str,
    out_png: Path,
    layout: str = "six_panel_split",
    top_label: str = "",
    bottom_label: str = "",
    divider_label: str = "",
) -> Path:
    """Render a crisp 1080x1920 RGBA studio frame for real Coach Zuri live clips."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)

    # Top obsidian header band (y=0..HEADER_H)
    draw.rectangle([0, 0, W, HEADER_H], fill=(7, 9, 14, 245))
    draw.rectangle([0, HEADER_H - 3, W, HEADER_H], fill=(212, 175, 55, 220))

    # Live Coach Zuri badge pill
    pill_text = (
        "EN VIVO  ·  COACH ZURI  ·  @VECTORGAMES_"
        if lang == "es"
        else "LIVE  ·  COACH ZURI  ·  @VECTORGAMES_"
    )
    pill_font = _load_font(22, bold=True)
    pbb = draw.textbbox((0, 0), pill_text, font=pill_font)
    pw = (pbb[2] - pbb[0]) + 56
    ph = 38
    px0 = (W - pw) // 2
    py0 = 26
    draw.rounded_rectangle(
        [px0, py0, px0 + pw, py0 + ph],
        radius=19,
        fill=(18, 22, 32, 240),
        outline=(212, 175, 55, 190),
        width=2,
    )
    # Red live indicator dot
    draw.ellipse([px0 + 16, py0 + 12, px0 + 30, py0 + 26], fill=(239, 68, 68, 255))
    draw.text((px0 + 38, py0 + 7), pill_text, font=pill_font, fill=(241, 245, 249, 255))

    # Bold topic hook headline inside header
    head_font = _load_font(46, bold=True)
    lines = _wrap_headline(draw, headline, head_font, W - 96)
    if len(lines) == 1:
        y_head = 104
    else:
        head_font = _load_font(40, bold=True)
        lines = _wrap_headline(draw, headline, head_font, W - 96)
        y_head = 84
    for idx, line in enumerate(lines):
        bb = draw.textbbox((0, 0), line, font=head_font)
        lw = bb[2] - bb[0]
        lx = (W - lw) // 2
        ly = y_head + idx * 50
        color = (255, 224, 71, 255) if idx == 0 else (248, 250, 252, 255)
        draw.text((lx + 2, ly + 2), line, font=head_font, fill=(0, 0, 0, 220))
        draw.text((lx, ly), line, font=head_font, fill=color)

    if layout == "six_panel_split":
        # Top-left badge inside top chart panel
        badge_font = _load_font(22, bold=True)
        if top_label:
            tbb = draw.textbbox((0, 0), top_label, font=badge_font)
            tw = (tbb[2] - tbb[0]) + 28
            draw.rounded_rectangle(
                [20, TOP_PANEL_Y + 14, 20 + tw, TOP_PANEL_Y + 50],
                radius=10,
                fill=(7, 9, 14, 215),
                outline=(52, 211, 153, 210),
                width=2,
            )
            draw.text((34, TOP_PANEL_Y + 21), top_label, font=badge_font, fill=(236, 253, 245, 255))

        # Metallic gold divider between top and bottom live charts
        draw.rectangle([0, DIVIDER_Y, W, DIVIDER_Y + DIVIDER_H], fill=(9, 12, 18, 250))
        draw.rectangle([0, DIVIDER_Y, W, DIVIDER_Y + 2], fill=(212, 175, 55, 190))
        draw.rectangle([0, DIVIDER_Y + DIVIDER_H - 2, W, DIVIDER_Y + DIVIDER_H], fill=(212, 175, 55, 190))
        div_txt = divider_label or (
            "GRÁFICOS REALES EN VIVO · VECTOR GAMES"
            if lang == "es"
            else "REAL LIVE CHARTS · VECTOR GAMES"
        )
        div_font = _load_font(20, bold=True)
        dbb = draw.textbbox((0, 0), div_txt, font=div_font)
        draw.text(
            ((W - (dbb[2] - dbb[0])) // 2, DIVIDER_Y + 9),
            div_txt,
            font=div_font,
            fill=(212, 175, 55, 235),
        )

        # Top-left badge inside bottom chart panel
        if bottom_label:
            bbb = draw.textbbox((0, 0), bottom_label, font=badge_font)
            bw = (bbb[2] - bbb[0]) + 28
            draw.rounded_rectangle(
                [20, BOTTOM_PANEL_Y + 14, 20 + bw, BOTTOM_PANEL_Y + 50],
                radius=10,
                fill=(7, 9, 14, 215),
                outline=(255, 224, 71, 210),
                width=2,
            )
            draw.text((34, BOTTOM_PANEL_Y + 21), bottom_label, font=badge_font, fill=(254, 249, 195, 255))

        # Dedicated dark studio caption stage (y=CAPTION_STAGE_Y..H)
        draw.rectangle([0, CAPTION_STAGE_Y, W, H], fill=(7, 9, 14, 248))
        draw.rectangle([0, CAPTION_STAGE_Y, W, CAPTION_STAGE_Y + 3], fill=(212, 175, 55, 210))
    else:
        # Single-frame layout: sleek borders around centered 1080x760 real video viewport (y=300..1060)
        draw.rectangle([0, 297, W, 300], fill=(212, 175, 55, 200))
        draw.rectangle([0, 1060, W, 1063], fill=(212, 175, 55, 200))
        # Dark gradient studio caption stage below video
        draw.rectangle([0, 1180, W, H], fill=(7, 9, 14, 235))

    # Subtle bottom-center brand watermark safely above mobile UI bar
    foot_font = _load_font(20, bold=False)
    foot_txt = (
        "@mercado930  ·  Solo educativo."
        if lang == "es"
        else "@andrewtradesdaily  ·  Educational only."
    )
    fbb = draw.textbbox((0, 0), foot_txt, font=foot_font)
    draw.text(
        ((W - (fbb[2] - fbb[0])) // 2, H - 76),
        foot_txt,
        font=foot_font,
        fill=(148, 163, 184, 180),
    )

    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png)
    return out_png


def _escape_ass_path(p: Path) -> str:
    return str(p).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def _panel_crop_expr(panel_key: str) -> str:
    rx, ry, rw, rh = LIVE_STREAM_PANELS.get(panel_key, LIVE_STREAM_PANELS["spx_1m"])
    return f"crop=iw*{rw:.4f}:ih*{rh:.4f}:iw*{rx:.4f}:ih*{ry:.4f}"


# ---------------------------------------------------------------------------
# FFmpeg Real Clip Renderers (ZERO generic B-roll)
# ---------------------------------------------------------------------------

def render_zuri_six_panel_split(
    *,
    video_src: Path,
    audio_src: Path,
    start_s: float,
    dur_s: float,
    top_panel: str,
    bottom_panel: str,
    frame_png: Path,
    ass_path: Path,
    out_mp4: Path,
    audio_start_s: float | None = None,
    bass_wav: Path | None = None,
) -> Path:
    """Render 1080x1920 9:16 split-screen of Coach Zuri's REAL live 6-panel stream."""
    a_start = start_s if audio_start_s is None else audio_start_s
    fade_st = max(0.0, dur_s - 0.15)
    top_crop = _panel_crop_expr(top_panel)
    bot_crop = _panel_crop_expr(bottom_panel)

    # Video input may be shorter than dur_s if using a local class clip; loop seamlessly only if needed
    v_info = probe_streams(video_src)
    v_seek = start_s if v_info["duration"] > start_s + 5.0 else 0.0
    v_inputs: list[str] = []
    if v_info["duration"] < dur_s + 0.5:
        v_inputs.extend(["-stream_loop", "-1"])
    if v_seek > 0.01:
        v_inputs.extend(["-ss", f"{v_seek:.3f}"])
    v_inputs.extend(["-i", str(video_src)])

    a_info = probe_streams(audio_src)
    a_seek = a_start if a_info["duration"] > a_start + 5.0 else 0.0
    a_inputs: list[str] = []
    if a_seek > 0.01:
        a_inputs.extend(["-ss", f"{a_seek:.3f}"])
    a_inputs.extend(["-i", str(audio_src)])

    cmd = ["ffmpeg", "-y", *v_inputs, *a_inputs, "-i", str(frame_png)]
    audio_filter = (
        f"[1:a]atrim=0:{dur_s:.3f},asetpts=PTS-STARTPTS,"
        f"highpass=f=85,acompressor=threshold=-18dB:ratio=3:attack=5:release=80,"
        f"loudnorm=I=-14:TP=-1.5:LRA=9,"
        f"afade=t=out:st={fade_st:.3f}:d=0.15,"
        f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[voice]"
    )
    if bass_wav and bass_wav.is_file():
        cmd.extend(["-i", str(bass_wav)])
        audio_mix = (
            f"{audio_filter};"
            f"[3:a]volume=0.30,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[sfx];"
            f"[voice][sfx]amix=inputs=2:duration=first:dropout_transition=0[a]"
        )
    else:
        audio_mix = f"{audio_filter};[voice]acopy[a]"

    vf = (
        f"color=c=#07090E:s={W}x{H}:r={FPS}:d={dur_s:.3f}[base];"
        f"[0:v]trim=0:{dur_s:.3f},setpts=PTS-STARTPTS,fps={FPS},split=2[vtop_raw][vbot_raw];"
        f"[vtop_raw]{top_crop},scale={W}:{PANEL_H}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={W}:{PANEL_H},eq=contrast=1.06:saturation=1.10[vtop];"
        f"[vbot_raw]{bot_crop},scale={W}:{PANEL_H}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={W}:{PANEL_H},eq=contrast=1.06:saturation=1.10[vbot];"
        f"[base][vtop]overlay=0:{TOP_PANEL_Y}[c1];"
        f"[c1][vbot]overlay=0:{BOTTOM_PANEL_Y}[c2];"
        f"[c2][2:v]overlay=0:0,ass='{_escape_ass_path(ass_path)}',format=yuv420p[v];"
        f"{audio_mix}"
    )

    cmd.extend([
        "-t", f"{dur_s:.3f}",
        "-filter_complex", vf,
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-shortest", str(out_mp4),
    ])
    _run(cmd)
    return out_mp4


def render_zuri_single_frame(
    *,
    video_src: Path,
    start_s: float,
    dur_s: float,
    frame_png: Path,
    ass_path: Path,
    out_mp4: Path,
    bass_wav: Path | None = None,
) -> Path:
    """Render 1080x1920 9:16 real Coach Zuri video (single-frame/webcam/War Room) with ZERO B-roll."""
    fade_st = max(0.0, dur_s - 0.15)
    v_info = probe_streams(video_src)
    v_seek = start_s if v_info["duration"] > start_s + 5.0 else 0.0

    cmd = ["ffmpeg", "-y"]
    if v_seek > 0.01:
        cmd.extend(["-ss", f"{v_seek:.3f}"])
    cmd.extend(["-i", str(video_src), "-i", str(frame_png)])

    audio_filter = (
        f"[0:a]atrim=0:{dur_s:.3f},asetpts=PTS-STARTPTS,"
        f"highpass=f=85,acompressor=threshold=-18dB:ratio=3:attack=5:release=80,"
        f"loudnorm=I=-14:TP=-1.5:LRA=9,"
        f"afade=t=out:st={fade_st:.3f}:d=0.15,"
        f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[voice]"
    )
    if bass_wav and bass_wav.is_file():
        cmd.extend(["-i", str(bass_wav)])
        audio_mix = (
            f"{audio_filter};"
            f"[2:a]volume=0.30,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[sfx];"
            f"[voice][sfx]amix=inputs=2:duration=first:dropout_transition=0[a]"
        )
    else:
        audio_mix = f"{audio_filter};[voice]acopy[a]"

    vf = (
        f"[0:v]trim=0:{dur_s:.3f},setpts=PTS-STARTPTS,fps={FPS},split=2[bg_raw][fg_raw];"
        f"[bg_raw]scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={W}:{H},gblur=sigma=24,eq=brightness=-0.28:saturation=0.7[bg];"
        f"[fg_raw]scale={W}:760:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={W}:760[fg];"
        f"[bg][fg]overlay=0:300[c1];"
        f"[c1][1:v]overlay=0:0,ass='{_escape_ass_path(ass_path)}',format=yuv420p[v];"
        f"{audio_mix}"
    )

    cmd.extend([
        "-t", f"{dur_s:.3f}",
        "-filter_complex", vf,
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-shortest", str(out_mp4),
    ])
    _run(cmd)
    return out_mp4
