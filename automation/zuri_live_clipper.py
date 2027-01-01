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
import math
import os
import re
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

# Combined A+B Reaction PiP layout geometry (1080 x 1920)
# Guarantees 100% unobstructed charts (top & bottom), 100% unobstructed captions,
# and keeps both PiP + captions inside the TikTok/Shorts/Reels safe zone (above y=1660).
REACT_HEADER_H = 200
REACT_TOP_PANEL_Y = 200
REACT_PANEL_H = 500
REACT_DIVIDER_Y = 700
REACT_DIVIDER_H = 36
REACT_BOTTOM_PANEL_Y = 736
REACT_STAGE_Y = 1236  # y=1236..1920 (684px dark obsidian reaction + caption stage)
REACT_PIP_X = 32
REACT_PIP_Y = 1248
REACT_PIP_W = 316
REACT_PIP_H = 408  # enlarged 3:4 portrait card (y=1248..1656, strictly inside safe zone < 1660)
REACT_CAPTION_MARGIN_L = 374  # strictly right of PiP (32 + 316 = 348)
REACT_CAPTION_MARGIN_R = 128  # strictly left of mobile UI right-edge buttons
REACT_CAPTION_MARGIN_V = 360  # vertically centered inside y=1280..1620
REACT_CAPTION_FONT_SIZE = 54
DEFAULT_AUDIO_FADE_OUT_S = 0.35

AVATARS_DIR = REPO_ROOT / "assets" / "avatars"
CANONICAL_WARDROBE_DIR = Path("/workspace/andres-reference/blazer_wardrobe")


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


class ConversionSafetyError(RuntimeError):
    """A conversion render failed a content guard and must not be published."""


def clip_text(clip: dict[str, Any]) -> str:
    if clip.get("transcript"):
        return str(clip["transcript"])
    for key in ("cues_en", "cues_es"):
        parts = []
        for c in clip.get(key) or []:
            if isinstance(c, (list, tuple)) and len(c) >= 3:
                parts.append(str(c[2]))
            elif isinstance(c, dict) and c.get("text"):
                parts.append(str(c["text"]))
        if parts:
            return " ".join(parts)
    return ""


def has_burned_english_text(clip: dict[str, Any]) -> bool:
    # The known War Room source has large English kinetic typography in the footage.
    return bool(clip.get("has_burned_english_text")) or str(clip.get("video_id") or "") == "uoEznOQXQfI"


_INSTRUCTIONAL_CONCEPTS: tuple[str, ...] = (
    r"\bset[ -]?ups?\b", r"\bconfirm\w*\b|\bconfirma\w*\b",
    r"\b(?:entries|entry|enter|get in|entrada\w*|entrar)\b",
    r"\b(?:risk\w*|riesgo|arriesg\w*)\b",
    r"\b(?:stop[ -]loss|stops?)\b",
    r"\b(?:pullbacks?|retroceso\w*)\b",
    r"\b(?:pair\w*|emparej\w*)\b",
    r"\b(?:candles?|velas?)\b",
    r"\b(?:support|resistance|soporte|resistencia)\b",
    r"\b(?:take profits?|profits?|wallet|billetera|ganancias)\b",
    r"\b(?:position siz\w*|lot size|lotaje|bigger range|rango más amplio)\b",
    r"\b(?:timer|temporizador|paints?|pinta)\b",
    r"\b(?:survive|survival|sobreviv\w*|supervivencia)\b",
    r"\b(?:demo|practice|practic\w*)\b",
    r"\b(?:wait for|waiting for|watch for|only if|esper\w*)\b",
    r"\b(?:buy|sell|compra\w*|venta\w*)\b",
    r"\batm\b",
)
_SHOUTOUT_RE = re.compile(
    r"\b(?:congratulations|congrats|shout[ -]?outs?|welcome back|welcome to the stream|"
    r"follow me|subscribe|like and share|giveaway|felicidades|felicitaciones|"
    r"saludos a|síganme|sígueme|suscr[ií]bete)\b", re.I
)
_MOTIVATION_RE = re.compile(
    r"\b(?:ruthless|believe in yourself|dream\w*|never give up|steps ahead|"
    r"prepare\w* for war|be prepared|you can do it|motivation|motivación|nunca te rindas)\b", re.I
)


def score_clip_content(clip: dict[str, Any]) -> int:
    """Deterministic educational score: reward teaching, penalize shout-outs and pure motivation."""
    text = clip_text(clip).lower()
    hits = sum(1 for pat in _INSTRUCTIONAL_CONCEPTS if re.search(pat, text, re.I))
    shoutouts = len(_SHOUTOUT_RE.findall(text))
    motivation = len(_MOTIVATION_RE.findall(text))
    score = min(hits, 10) * 2 - shoutouts * 8 - motivation * 2
    if hits <= 1:
        score -= 4
    return int(score)


# ---------------------------------------------------------------------------
# Word-timestamp sentence boundaries
# ---------------------------------------------------------------------------

_DANGLING_END_WORDS = frozenset({
    "and", "or", "but", "because", "the", "a", "an", "to", "of", "if", "when",
    "that", "is", "are", "was", "were", "with", "for", "in", "on", "at", "my",
    "your", "our", "their", "uh", "um", "so", "as", "than", "then", "i", "we",
    "you", "it's", "gonna", "going", "will", "like", "what", "why", "how",
    "y", "o", "pero", "porque", "el", "la", "los", "las", "de", "que", "si",
})


def _norm_word(word: str) -> str:
    return re.sub(r"[^a-z0-9áéíóúñü%']+", "", str(word).lower().replace("’", "'"))


def _terminal_punctuation(text: str) -> bool:
    t = str(text or "").strip().rstrip('"”’)]')
    if not t or t.endswith("...") or t.endswith("…"):
        return False
    return t[-1] in ".!?"


def transcribe_clip_window(
    audio_src: Path,
    audio_start_s: float,
    dur_s: float,
    *,
    whisper_model_name: str = "tiny.en",
) -> dict[str, Any]:
    """Transcribe one audio window once, retaining actual faster-whisper word timestamps."""
    try:
        from faster_whisper import WhisperModel  # type: ignore
        import tempfile, wave
        import numpy as np  # type: ignore
    except Exception:
        return {"words": [], "reason": "faster_whisper_unavailable", "available": 0.0}
    info = probe_streams(audio_src) if audio_src and Path(audio_src).is_file() else {"has_audio": False, "duration": 0.0}
    if not info.get("has_audio") or float(info.get("duration") or 0.0) < 2.0:
        return {"words": [], "reason": "audio_unavailable", "available": 0.0}
    a_seek = float(audio_start_s) if float(info["duration"]) > float(audio_start_s) + 3.0 else 0.0
    available = max(0.0, float(info["duration"]) - a_seek)
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=True) as tf:
        subprocess.run([
            "ffmpeg", "-v", "error", "-y", "-ss", f"{a_seek:.3f}", "-i", str(audio_src),
            "-t", f"{min(float(dur_s), available):.3f}",
            "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", tf.name,
        ], check=True, capture_output=True, timeout=60)
        with wave.open(tf.name, "rb") as wf:
            pcm = wf.readframes(wf.getnframes())
    audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    if audio.size == 0 or float(np.sqrt(np.mean(audio * audio))) < 0.005:
        return {"words": [], "reason": "silent_audio", "available": available}
    model = WhisperModel(whisper_model_name, device="cpu", compute_type="int8")
    segs, _ = model.transcribe(audio, beam_size=1, vad_filter=False, word_timestamps=True, language="en")
    words: list[dict[str, Any]] = []
    for seg in segs:
        for w in seg.words or []:
            txt = str(w.word).strip()
            if txt:
                words.append({"start": round(float(w.start), 3), "end": round(float(w.end), 3), "word": txt})
    return {"words": words, "reason": "" if words else "no_spoken_words", "available": available}


def _caption_sentence_matches(words: list[dict[str, Any]], cues_en: list[Any] | None) -> set[int]:
    """Find spoken words matching translated-caption sentence endings when Whisper omits punctuation."""
    import difflib

    cap: list[tuple[str, bool, float]] = []
    for cue in cues_en or []:
        if not isinstance(cue, (list, tuple)) or len(cue) < 3:
            continue
        toks = str(cue[2]).split()
        for j, tok in enumerate(toks):
            n = _norm_word(tok)
            if n:
                frac = (j + 1) / max(1, len(toks))
                t = float(cue[0]) + (float(cue[1]) - float(cue[0])) * frac
                # A cue may split a sentence: only punctuation marks a real sentence end.
                cap.append((n, _terminal_punctuation(tok), t))
    spoken = [_norm_word(str(w["word"])) for w in words]
    matches: set[int] = set()
    sm = difflib.SequenceMatcher(None, [c[0] for c in cap], spoken, autojunk=False)
    mapping: dict[int, int] = {}
    for block in sm.get_matching_blocks():
        for k in range(block.size):
            mapping[block.a + k] = block.b + k
    for ci, (_, is_end, t) in enumerate(cap):
        if not is_end or ci not in mapping:
            continue
        wi = mapping[ci]
        # Require two consecutive matching words immediately before this ending.
        previous_matches = ci > 0 and mapping.get(ci - 1) == wi - 1
        if previous_matches and abs(float(words[wi]["end"]) - t) <= 4.0:
            raw = str(words[wi]["word"]).strip()
            if not raw.endswith((",", ";", ":", "...", "…")):
                matches.add(wi)
    return matches


def _verified_caption_fallback_boundaries(
    words: list[dict[str, Any]],
    cues_en: list[Any] | None,
    min_dur_s: float,
    max_dur_s: float,
) -> list[dict[str, Any]]:
    """Recover complete endings from verified captions when Whisper omits punctuation."""
    import difflib

    cues = [c for c in (cues_en or []) if isinstance(c, (list, tuple)) and len(c) >= 3]
    out: dict[int, dict[str, Any]] = {}
    blocked = {"and", "or", "but", "because", "the", "to", "of", "if", "when", "uh", "um", "a", "is", "on"}
    for ci, cue in enumerate(cues):
        text = str(cue[2]).strip()
        if not _terminal_punctuation(text):
            continue
        toks = [_norm_word(t) for t in text.split() if _norm_word(t)]
        if not toks:
            continue
        target_end = float(cue[1])
        best = None
        for i, w in enumerate(words):
            end = float(w["end"])
            if end < min_dur_s or end > max_dur_s or abs(end - target_end) > 1.6:
                continue
            raw = str(w["word"]).strip()
            norm = _norm_word(raw)
            if not norm or norm in blocked or norm in _DANGLING_END_WORDS:
                continue
            if raw.endswith((",", ";", ":", "...", "…")):
                continue
            nxt = float(words[i + 1]["start"]) if i + 1 < len(words) else None
            gap = (nxt - end) if nxt is not None else max_dur_s - end
            same = norm == toks[-1] or difflib.SequenceMatcher(None, norm, toks[-1]).ratio() >= 0.8
            prev_same = False
            if i > 0 and len(toks) > 1:
                prev_same = _norm_word(words[i - 1]["word"]) == toks[-2]
            final_caption = ci == len(cues) - 1 and i == len(words) - 1
            if not (same or (prev_same and gap >= 0.12) or gap >= 0.45 or final_caption):
                continue
            if gap < -0.02:
                continue
            # Avoid ending where the following word overlaps the selected cut.
            score = (2.0 if same else 0.0) + (0.5 if prev_same else 0.0) + min(max(gap, 0.0), 1.0) - abs(end - target_end) * 0.5
            if best is None or score > best[0]:
                best = (score, i, nxt)
        if best is None:
            continue
        _, i, nxt = best
        end = float(words[i]["end"])
        gap = (nxt - end) if nxt is not None else (max_dur_s - end)
        tail = min(0.55, max(0.0, gap - (0.04 if nxt is not None else 0.0)))
        cut = round(min(max_dur_s, end + tail), 3)
        if cut < end - 0.001 or cut < min_dur_s:
            continue
        if any(float(w["start"]) < cut < float(w["end"]) - 0.001 for w in words):
            continue
        out[i] = {
            "cut": cut,
            "word_end": round(end, 3),
            "next_word_start": round(nxt, 3) if nxt is not None else None,
            "tail": round(cut - end, 3),
            "sentence_end": " ".join(str(x["word"]) for x in words[max(0, i - 11):i + 1]),
            "evidence": "verified_caption_fallback",
        }
    return [out[i] for i in sorted(out)]


def word_sentence_boundaries(
    words: list[dict[str, Any]],
    *,
    cues_en: list[Any] | None = None,
    min_dur_s: float = 28.0,
    max_dur_s: float = 44.5,
) -> list[dict[str, Any]]:
    """Return safe cuts after complete spoken sentences, with a tail for the 0.35 s fade."""
    caption_ends = _caption_sentence_matches(words, cues_en)
    out: list[dict[str, Any]] = []
    for i, w in enumerate(words):
        end = float(w["end"])
        raw = str(w["word"]).strip()
        norm = _norm_word(raw)
        nxt = float(words[i + 1]["start"]) if i + 1 < len(words) else None
        gap = (nxt - end) if nxt is not None else None
        punctuated = _terminal_punctuation(raw)
        matched = i in caption_ends
        long_pause = (
            gap is not None and gap >= 1.2
            and not raw.endswith((",", ";", ":", "...", "…"))
            and norm not in _DANGLING_END_WORDS
        )
        if not (punctuated or matched or long_pause):
            continue
        # Never accept punctuation on a clearly unfinished connector.
        if norm in {"and", "or", "but", "because", "the", "to", "of", "if", "when", "uh", "um"}:
            continue
        if end < min_dur_s - 1.0 or end > max_dur_s:
            continue

        if nxt is None:
            # No evidence of what follows; only trust explicit punctuation, within the file.
            if not punctuated:
                continue
            tail = min(0.55, max_dur_s - end)
        else:
            available_gap = nxt - end
            if available_gap < -0.02:
                continue
            tail = min(0.55, max(0.0, available_gap - 0.04))
        cut = end + tail
        cut = min(cut, max_dur_s)
        if cut < end or cut < min_dur_s or cut > max_dur_s:
            continue
        # Prefer room for the existing fade; a very short gap would attenuate the last word.
        context = " ".join(str(x["word"]) for x in words[max(0, i - 11):i + 1])
        out.append({
            "cut": round(cut, 3),
            "word_end": round(end, 3),
            "next_word_start": round(nxt, 3) if nxt is not None else None,
            "tail": round(cut - end, 3),
            "sentence_end": context,
            "evidence": "punctuation" if punctuated else ("caption_alignment" if matched else "speech_pause"),
        })
    if not out and cues_en:
        out = _verified_caption_fallback_boundaries(words, cues_en, min_dur_s, max_dur_s)
    return out


def assert_clean_sentence_end(
    cut: float,
    words: list[dict[str, Any]],
    *,
    cues_en: list[Any] | None = None,
    min_dur_s: float = 28.0,
    max_dur_s: float = 44.5,
) -> dict[str, Any]:
    """Raise unless the final cut preserves a complete sentence and excludes the next word."""
    for b in word_sentence_boundaries(words, cues_en=cues_en, min_dur_s=min_dur_s, max_dur_s=max_dur_s):
        if abs(float(cut) - float(b["cut"])) <= 0.002:
            crossed = any(float(w["start"]) < float(cut) < float(w["end"]) - 0.001 for w in words)
            if not crossed:
                return b
    raise ConversionSafetyError(f"Clip end guard failed: {float(cut):.3f}s is not a complete sentence boundary")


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
    if lang == "es":
        pool = [c for c in pool if not has_burned_english_text(c)]
        if not pool:
            raise ConversionSafetyError("No Spanish-safe Coach Zuri clip without burned-in English text")
    if lang == "en":
        import conversion_upgrade as cu

        # Automatic English Shorts should use the existing lip-synced intro and match its promise.
        available = [
            v
            for variants in cu.INTRO_CLIP_POOL_EN.values()
            for v in variants
            if v["file"] not in cu.EXCLUDED_AVATAR_CLIPS
            and (cu.AVATARS_DIR / v["file"]).is_file()
            and (cu.AVATARS_DIR / v["file"]).stat().st_size >= 10_000
        ]
        if available:
            compatible = []
            for c in pool:
                cues = [
                    str(q[2]) for q in (c.get("cues_en") or [])
                    if float(q[1]) > float(c.get("lesson_start_s") or 0)
                    and (
                        c.get("lesson_end_s") is None
                        or float(q[0]) < float(c.get("lesson_speech_end_s", c["lesson_end_s"])) - 0.1
                    )
                ]
                text = " ".join(cues)
                if any(cu.evaluate_intro_promise(v.get("promise") or {}, text)["supported"] for v in available):
                    compatible.append(c)
            if compatible:
                pool = compatible

    slot_offset = {"morning_open": 0, "midday_recap": 1, "evening_zuri": 2}.get(str(slot or ""), 0)
    lang_offset = 0 if lang == "es" else 3
    start_idx = (d.toordinal() + slot_offset + lang_offset) % len(pool)

    # Rotate starting at deterministic daily/slot/lang offset and pick first unused moment
    ordered = [pool[(start_idx + i) % len(pool)] for i in range(len(pool))]

    def tiers(candidates: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
        groups: list[list[dict[str, Any]]] = []
        if lang == "es":
            layouts = [
                [c for c in candidates if c.get("layout") == "six_panel_split"],
                [c for c in candidates if c.get("layout") != "six_panel_split"],
            ]
        else:
            layouts = [candidates]
        for group in layouts:
            # Keep rotation among instructional clips; use low-value clips only as a last resort.
            good = [c for c in group if score_clip_content(c) >= 4]
            other = sorted(
                [c for c in group if score_clip_content(c) < 4],
                key=lambda c: -score_clip_content(c),
            )
            groups.extend([good, other])
        return [g for g in groups if g]

    unused: list[dict[str, Any]] = []
    for cand in ordered:
        vid = str(cand.get("video_id") or manifest.get("source_audio_video_id") or "")
        st = float(cand.get("start_s", 0.0))
        en = float(cand.get("end_s", 0.0))
        if not is_moment_used(vid, st, en, hist, lang=lang):
            unused.append(cand)

    # Prefer any unused instructional clip over repeating one, then prefer clean chart layouts.
    instructional_unused = [c for c in unused if score_clip_content(c) >= 4]
    if instructional_unused:
        return dict(tiers(instructional_unused)[0][0])

    def last_used(c: dict[str, Any]) -> int:
        latest = -1
        vid = str(c.get("video_id") or manifest.get("source_audio_video_id") or "")
        for i, entry in enumerate(hist):
            if lang and entry.get("lang") and str(entry.get("lang")) != lang:
                continue
            if entry.get("clip_id") == c.get("id") or (
                str(entry.get("video_id") or "") == vid
                and is_moment_used(vid, float(c.get("start_s", 0)), float(c.get("end_s", 0)), [entry], lang=lang)
            ):
                latest = i
        return latest

    instructional = [c for c in ordered if score_clip_content(c) >= 4]
    preferred = instructional or unused or ordered
    group = tiers(preferred)[0]
    if preferred is unused:
        return dict(group[0])
    return dict(min(group, key=last_used))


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
# Clean Sentence-Boundary & Speech-Pause Clip End Snapping
# ---------------------------------------------------------------------------

def _detect_silence_intervals(
    audio_src: Path,
    probe_start_s: float,
    probe_dur_s: float,
    *,
    noise_db: int = -30,
    min_silence_s: float = 0.15,
) -> list[tuple[float, float]]:
    """Run FFmpeg silencedetect on [probe_start_s, probe_start_s + probe_dur_s] and return intervals."""
    if not audio_src.is_file() or probe_dur_s <= 0.2:
        return []
    cmd = [
        "ffmpeg",
        "-ss", f"{max(0.0, probe_start_s):.3f}",
        "-t", f"{probe_dur_s:.3f}",
        "-i", str(audio_src),
        "-af", f"silencedetect=noise={noise_db}dB:d={min_silence_s:.2f}",
        "-f", "null", "-",
    ]
    try:
        proc = _run(cmd, check=False, timeout=45)
    except (OSError, subprocess.TimeoutExpired):
        return []
    stderr = proc.stderr or ""
    starts: list[float] = []
    intervals: list[tuple[float, float]] = []
    for line in stderr.splitlines():
        m_start = re.search(r"silence_start:\s*([0-9.]+)", line)
        if m_start:
            starts.append(float(m_start.group(1)))
            continue
        m_end = re.search(r"silence_end:\s*([0-9.]+)", line)
        if m_end and starts:
            s0 = starts.pop(0)
            s1 = float(m_end.group(1))
            if s1 > s0:
                intervals.append((s0, s1))
    if starts:
        # Trailing silence extending to end of probe window
        intervals.append((starts[-1], probe_dur_s))
    return intervals


def snap_clip_end_to_clean_boundary(
    audio_src: Path,
    start_s: float,
    target_dur_s: float,
    *,
    cues: list[tuple[Any, ...]] | None = None,
    min_dur_s: float = 28.0,
    max_dur_s: float = 46.0,
    search_window_s: float = 4.5,
    word_timings: list[dict[str, Any]] | None = None,
    source_cues_en: list[Any] | None = None,
) -> float:
    """Snap Coach Zuri's clip duration strictly to a clean sentence boundary or speech pause.

    Prevents mid-word cutoffs (e.g. cutting off right as Coach Zuri starts saying "First...")
    by combining transcript/caption sentence-ending timestamps with FFmpeg silencedetect
    around target_dur_s. Always returns a duration within [min_dur_s, max_dur_s] (when
    target_dur_s >= min_dur_s).
    """
    if word_timings is not None:
        boundaries = word_sentence_boundaries(
            word_timings,
            cues_en=source_cues_en,
            min_dur_s=float(min_dur_s),
            max_dur_s=float(max_dur_s),
        )
        if not boundaries:
            raise ConversionSafetyError(
                f"No complete sentence boundary between {float(min_dur_s):.1f}s and {float(max_dur_s):.1f}s"
            )
        # Prefer a boundary with enough silence for the fade, then the latest one.
        comfortable = [b for b in boundaries if b["tail"] >= 0.22]
        chosen = max(comfortable or boundaries, key=lambda b: b["cut"])
        return float(chosen["cut"])

    target = max(10.0, float(target_dur_s))
    lo = min(target, max(10.0, float(min_dur_s)))
    hi = max(lo, min(float(max_dur_s), target + 0.8))

    # 1) Gather sentence-ending cue timestamps near [target - search_window_s, hi]
    cue_ends: list[float] = []
    sentence_ends: list[float] = []
    win_lo = max(lo, target - float(search_window_s))
    for cue in cues or []:
        try:
            c_end = float(cue[1])
            c_txt = str(cue[2]).strip()
        except Exception:
            continue
        if win_lo <= c_end <= hi:
            cue_ends.append(c_end)
            if c_txt and c_txt[-1] in ".!?…":
                sentence_ends.append(c_end)

    # 2) Probe audio for real speech pauses around [win_lo, hi]
    a_info = probe_streams(audio_src) if audio_src and audio_src.is_file() else {"duration": 0.0}
    a_seek = float(start_s) if a_info["duration"] > float(start_s) + 5.0 else 0.0
    probe_rel_start = max(0.0, win_lo - 0.5)
    probe_dur = max(0.5, (hi + 0.5) - probe_rel_start)

    intervals: list[tuple[float, float]] = []
    if a_info["duration"] > 1.0:
        for noise_db, min_sil in ((-30, 0.16), (-27, 0.14)):
            raw_iv = _detect_silence_intervals(
                audio_src,
                a_seek + probe_rel_start,
                probe_dur,
                noise_db=noise_db,
                min_silence_s=min_sil,
            )
            if raw_iv:
                intervals = [
                    (probe_rel_start + s0, probe_rel_start + s1)
                    for s0, s1 in raw_iv
                ]
                break

    # Filter silence intervals whose start sits cleanly within [win_lo, target + 0.25]
    valid_pauses = [
        (s0, s1)
        for s0, s1 in intervals
        if win_lo <= s0 <= min(hi, target + 0.25) and (s1 - s0) >= 0.14
    ]

    if valid_pauses:
        # Prefer a pause aligned within +-1.5s of a sentence-ending cue, else the latest clean pause <= target
        if sentence_ends:
            scored: list[tuple[float, float]] = []
            for s0, s1 in valid_pauses:
                dist_sent = min(abs(s0 - se) for se in sentence_ends)
                # Cut right after the finished word (into silence), never reaching the next word
                cut = s0 + min(0.14, (s1 - s0) * 0.45)
                if lo <= cut <= hi:
                    # Strongly reward sentence alignment and longer pauses
                    score = dist_sent - min(0.6, (s1 - s0) * 0.25)
                    scored.append((score, cut))
            if scored:
                scored.sort(key=lambda item: item[0])
                return round(scored[0][1], 3)

        # Otherwise pick the latest clean pause <= target (avoids catching the start of the next sentence)
        before_target = [(s0, s1) for s0, s1 in valid_pauses if s0 <= target]
        chosen_s0, chosen_s1 = (before_target[-1] if before_target else valid_pauses[-1])
        cut = chosen_s0 + min(0.14, (chosen_s1 - chosen_s0) * 0.45)
        return round(max(lo, min(hi, cut)), 3)

    # 3) Fallback to latest sentence-ending cue <= target when silencedetect finds no pause
    sent_le = [e for e in sentence_ends if e <= target]
    if sent_le:
        return round(max(lo, min(hi, sent_le[-1])), 3)
    if sentence_ends:
        return round(max(lo, min(hi, sentence_ends[0])), 3)
    cue_le = [e for e in cue_ends if e <= target]
    if cue_le:
        return round(max(lo, min(hi, cue_le[-1])), 3)
    return round(max(lo, min(hi, target)), 3)


# ---------------------------------------------------------------------------
# Animated Reaction PiP & Host Segment Helpers (ZERO Static Photo / ZERO B-roll)
# ---------------------------------------------------------------------------

def resolve_reaction_pip_clip(
    blazer_id: str,
    explicit_clip: Path | str | None = None,
) -> Path | None:
    """Resolve an AI-animated reaction PiP video for the active VG blazer look."""
    candidates: list[Path] = []
    if explicit_clip:
        candidates.append(Path(str(explicit_clip)).expanduser())
    env_clip = (os.environ.get("MERCADO930_CREATOR_REACTION_CLIP") or "").strip()
    if env_clip:
        candidates.append(Path(env_clip).expanduser())

    stem = (blazer_id or "blazer_01_charcoal_white").strip()
    if stem.endswith(".jpg"):
        stem = stem[:-4]
    short_key = "_".join(stem.split("_")[:2]) if "_" in stem else stem  # e.g. blazer_01

    # Prefer verified animated Higgsfield Muse reaction loops (assets/avatars/reaction_loop_<blazer>_*.mp4)
    if AVATARS_DIR.is_dir():
        candidates.extend(sorted(AVATARS_DIR.glob(f"reaction_loop_{short_key}_*.mp4")))
        candidates.extend(sorted(AVATARS_DIR.glob(f"reaction_loop_{stem}_*.mp4")))
        for lp in sorted(AVATARS_DIR.glob("reaction_loop_*.mp4")):
            if lp not in candidates:
                candidates.append(lp)
    candidates.extend([
        AVATARS_DIR / f"{stem}_reaction_pip.mp4",
        AVATARS_DIR / f"{short_key}_reaction_pip.mp4",
        AVATARS_DIR / "blazer_01_reaction_pip.mp4",
        CANONICAL_WARDROBE_DIR / f"{stem}_reaction_muse.mp4",
        CANONICAL_WARDROBE_DIR / f"{short_key}_reaction_muse.mp4",
    ])
    for cand in candidates:
        info = probe_streams(cand)
        if info["has_video"] and info["duration"] >= 2.0:
            diffs = measure_video_motion(cand)
            if diffs and max(diffs) >= 0.8:
                return cand
    return None


def measure_video_motion(
    path: Path,
    sample_times: list[float] | None = None,
    *,
    crop: str | None = None,
) -> list[float]:
    """Return consecutive frame-to-frame mean absolute RGB pixel differences (0-255)."""
    info = probe_streams(path)
    dur = float(info.get("duration") or 0.0)
    if not info.get("has_video") or dur < 0.8:
        return []
    if sample_times is None:
        step = max(0.5, (dur - 0.6) / 4.0)
        sample_times = [round(min(dur - 0.2, 0.3 + i * step), 3) for i in range(5)]
    vf = f"crop={crop},scale=120:-2" if crop else "scale=120:-2"
    frames: list[bytes] = []
    for t in sample_times:
        if t < 0 or t >= dur:
            continue
        cmd = [
            "ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(path),
            "-vframes", "1", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ]
        proc = subprocess.run(cmd, capture_output=True, timeout=30)
        if proc.returncode == 0 and proc.stdout:
            frames.append(proc.stdout)
    diffs: list[float] = []
    for i in range(len(frames) - 1):
        a, b = frames[i], frames[i + 1]
        n = min(len(a), len(b))
        if n == 0:
            continue
        total = sum(abs(a[k] - b[k]) for k in range(n))
        diffs.append(round(total / n, 3))
    return diffs


def _pip_face_region_crop() -> str:
    """Return FFmpeg crop spec targeting the inner face/head region of the Reaction PiP (excluding border & pill)."""
    fw = max(64, int(round(REACT_PIP_W * 0.58)))
    fh = max(64, int(round(REACT_PIP_H * 0.52)))
    fx = REACT_PIP_X + int(round(REACT_PIP_W * 0.21))
    fy = REACT_PIP_Y + int(round(REACT_PIP_H * 0.14))
    return f"{fw}:{fh}:{fx}:{fy}"


def assert_pip_region_animated(
    video_path: Path,
    *,
    min_motion_diff: float = 1.5,
    start_s: float = 0.0,
    dur_s: float | None = None,
    crop: str | None = None,
) -> list[float]:
    """Frame-diff the Reaction PiP face region and raise RuntimeError if it looks static."""
    info = probe_streams(video_path)
    total_dur = float(info.get("duration") or 0.0)
    if not info.get("has_video") or total_dur < 1.0:
        raise RuntimeError(f"Cannot verify PiP motion on invalid video: {video_path}")
    seg_start = max(0.0, float(start_s))
    seg_dur = float(dur_s) if dur_s is not None else max(0.8, total_dur - seg_start)
    seg_end = min(total_dur - 0.15, seg_start + seg_dur)
    span = max(0.6, seg_end - seg_start)
    # Non-periodic ratios avoid hitting identical phases on a looped clip
    ratios = (0.09, 0.27, 0.48, 0.71, 0.91)
    sample_times = [round(seg_start + span * r, 3) for r in ratios]
    pip_crop = crop if crop is not None else _pip_face_region_crop()
    diffs = measure_video_motion(video_path, sample_times, crop=pip_crop)
    if not diffs:
        raise RuntimeError(f"Reaction PiP face-region motion check produced no frame diffs for {video_path}")
    max_diff = max(diffs)
    mean_diff = sum(diffs) / len(diffs)
    if max_diff < min_motion_diff or mean_diff < (min_motion_diff * 0.55):
        raise RuntimeError(
            f"Reaction PiP face region is static (diffs={diffs}, max={max_diff:.3f}, mean={mean_diff:.3f} < {min_motion_diff})"
        )
    return diffs


_CAPTION_STOPWORDS: frozenset[str] = frozenset({
    "the", "and", "for", "that", "this", "with", "you", "your", "are", "was", "were",
    "have", "has", "had", "not", "but", "all", "can", "just", "its", "it's", "into",
    "from", "they", "them", "then", "than", "when", "what", "who", "how", "why",
    "our", "out", "one", "get", "got", "gonna", "guys", "like", "know", "really",
    "there", "here", "about", "going", "will", "would", "could", "should", "been",
})


def _content_tokens(text: str) -> set[str]:
    toks = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {t for t in toks if len(t) >= 3 and t not in _CAPTION_STOPWORDS}


def verify_captions_match_clip_window(
    *,
    audio_src: Path,
    audio_start_s: float,
    dur_s: float,
    cues_en: list[Any],
    cues_es: list[Any] | None = None,
    min_overlap: float = 0.22,
    whisper_model_name: str = "tiny.en",
    precomputed_words: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Verify that caption cues genuinely match the actual English audio in [audio_start_s, audio_start_s+dur_s].

    Raises RuntimeError if cues are empty or if faster-whisper transcription of the audio
    window shows < min_overlap content-word overlap with cues_en (preventing unrelated captions).
    """
    en_texts = [str(c[2]).strip() for c in (cues_en or []) if isinstance(c, (list, tuple)) and len(c) >= 3 and str(c[2]).strip()]
    if not en_texts:
        raise RuntimeError("Caption guard failed: cues_en is empty for clip window")
    if cues_es is not None:
        es_texts = [str(c[2]).strip() for c in cues_es if isinstance(c, (list, tuple)) and len(c) >= 3 and str(c[2]).strip()]
        if not es_texts:
            raise RuntimeError("Caption guard failed: cues_es is empty for clip window")

    cue_tokens = _content_tokens(" ".join(en_texts))
    if not cue_tokens:
        raise RuntimeError("Caption guard failed: cues_en has no content tokens")

    # Skip whisper audio verification only if faster_whisper is unavailable or audio_src is missing
    try:
        from faster_whisper import WhisperModel  # type: ignore
        import tempfile, wave
        import numpy as np  # type: ignore
    except Exception:
        return {"verified": False, "reason": "faster_whisper_unavailable", "overlap": None}

    info = probe_streams(audio_src) if audio_src and Path(audio_src).is_file() else {"has_audio": False, "duration": 0.0}
    if not info.get("has_audio") or float(info.get("duration") or 0.0) < 2.0:
        return {"verified": False, "reason": "audio_unavailable", "overlap": None}

    a_seek = float(audio_start_s) if float(info["duration"]) > float(audio_start_s) + 3.0 else 0.0
    a_dur = max(2.0, min(float(dur_s), float(info["duration"]) - a_seek))
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=True) as tf:
        cmd = [
            "ffmpeg", "-v", "error", "-y",
            "-ss", f"{a_seek:.3f}", "-i", str(audio_src), "-t", f"{a_dur:.3f}",
            "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", tf.name,
        ]
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=60)
        except subprocess.CalledProcessError:
            return {"verified": False, "reason": "audio_decode_failed", "overlap": None}
        with wave.open(tf.name, "rb") as wf:
            pcm = wf.readframes(wf.getnframes())
        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0

    # If the audio is near-silent (e.g. synthetic test tone), skip word-overlap assertion
    if audio.size == 0 or float(np.sqrt(np.mean(audio * audio))) < 0.005:
        return {"verified": False, "reason": "silent_audio", "overlap": None}

    if precomputed_words is not None:
        transcript = " ".join(str(w["word"]).strip() for w in precomputed_words).strip()
    else:
        model = WhisperModel(whisper_model_name, device="cpu", compute_type="int8")
        segs, _ = model.transcribe(audio, beam_size=1, vad_filter=False)
        transcript = " ".join(s.text.strip() for s in segs if s.text.strip()).strip()
    tr_tokens = _content_tokens(transcript)
    if len(tr_tokens) < 4:
        return {"verified": False, "reason": "too_few_spoken_words", "overlap": None, "transcript_sample": transcript[:200]}

    shared = cue_tokens & tr_tokens
    overlap = round(len(shared) / max(1, min(len(cue_tokens), len(tr_tokens))), 3)
    if overlap < min_overlap:
        raise RuntimeError(
            f"Caption guard failed: captions do not match clip audio window "
            f"(overlap={overlap:.3f} < {min_overlap}, shared={sorted(shared)[:8]}, "
            f"transcript_sample={transcript[:160]!r}, cues_sample={' '.join(en_texts)[:160]!r})"
        )
    return {
        "verified": True,
        "overlap": overlap,
        "shared_tokens": sorted(shared)[:12],
        "transcript_sample": transcript[:260],
        "cues_en_sample": " ".join(en_texts)[:260],
    }


def prepare_reaction_pip_video(
    *,
    reaction_clip: Path | None,
    portrait_jpg: Path | None,
    dur_s: float,
    out_mp4: Path,
    pip_w: int = REACT_PIP_W,
    pip_h: int = REACT_PIP_H,
) -> tuple[Path, str]:
    """Build a smoothly animated reaction PiP video of Andres (NEVER a frozen static photo).

    Returns (out_mp4, mode) where mode is 'muse_animated_reaction_pip' when backed by an
    AI-animated Muse clip, or 'animated_portrait_micro_motion' when synthesized from a
    clean VG blazer portrait JPG.
    """
    dur = max(2.0, float(dur_s))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    if reaction_clip is not None and probe_streams(reaction_clip)["has_video"]:
        # Make existing animated reaction clip unmistakably alive at Short size:
        # 1) 1.28x livelier natural reaction cadence (setpts=0.78*PTS)
        # 2) Seamless forward+reverse ping-pong loop so head turns/expressions flow continuously
        # 3) Subtle continuous breathing pan/sway crop inside a slightly overscaled frame
        over_w = pip_w + 36
        over_h = pip_h + 46
        _run([
            "ffmpeg", "-y", "-i", str(reaction_clip),
            "-filter_complex",
            (
                f"[0:v]setpts=0.78*PTS,fps={FPS},"
                f"scale={over_w}:{over_h}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={over_w}:{over_h}:(iw-{over_w})/2:0,split[fwd][rev0];"
                f"[rev0]reverse[rev];"
                f"[fwd][rev]concat=n=2:v=1:a=0,"
                f"loop=loop=-1:size=32767:start=0,"
                f"trim=0:{dur:.3f},setpts=PTS-STARTPTS,"
                f"crop={pip_w}:{pip_h}:"
                f"'(iw-{pip_w})/2+14*sin(2*PI*t/4.2)':"
                f"'(ih-{pip_h})/2+12*sin(2*PI*t/3.3)',"
                f"eq=contrast=1.05:saturation=1.06,format=yuv420p[v]"
            ),
            "-map", "[v]", "-t", f"{dur:.3f}", "-an",
            "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-r", str(FPS),
            str(out_mp4),
        ])
        return out_mp4, "muse_animated_reaction_pip"

    if portrait_jpg is None or not portrait_jpg.is_file():
        raise RuntimeError("No animated reaction clip or clean VG blazer portrait available for Reaction PiP")

    # Continuous gentle breathing + subtle nod sway (NEVER frozen static)
    frames = max(30, int(round(dur * FPS)))
    _run([
        "ffmpeg", "-y", "-loop", "1", "-t", f"{dur:.3f}", "-i", str(portrait_jpg),
        "-vf",
        (
            f"scale={pip_w + 40}:{pip_h + 54}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={pip_w + 40}:{pip_h + 54},"
            f"zoompan=z='1.04+0.025*sin(on*2*PI/150)'"
            f":x='iw/2-(iw/zoom/2)+4*sin(on*2*PI/210)'"
            f":y='ih/2-(ih/zoom/2)+5*sin(on*2*PI/135)'"
            f":d={frames}:s={pip_w}x{pip_h}:fps={FPS},"
            f"eq=contrast=1.04:saturation=1.05,format=yuv420p"
        ),
        "-t", f"{dur:.3f}", "-an",
        "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-r", str(FPS),
        str(out_mp4),
    ])
    return out_mp4, "animated_portrait_micro_motion"


def render_host_cta_overlay_png(
    *,
    lang: str,
    out_png: Path,
    cta_headline: str | None = None,
    cta_pill: str | None = None,
    disclaimer: str | None = None,
    apply_tomorrow: str | None = None,
    cta_reason: str | None = None,
) -> Path:
    """Render a clean lower-third CTA overlay PNG (1080x1920 RGBA) that never covers the host's face."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)

    head_txt = cta_headline or (
        "VECTOR GAMES + CALCULADORA 1% GRATIS"
        if lang == "es"
        else "VECTOR GAMES + FREE 1% CALCULATOR"
    )
    pill_txt = cta_pill or (
        "LINK EN EL PERFIL • @mercado930"
        if lang == "es"
        else "LINK IN PROFILE • @andrewtradesdaily"
    )
    disc_txt = disclaimer or ("Solo educativo." if lang == "es" else "Educational only.")

    # Optional 'Cómo aplicarlo mañana' takeaway pill just above CTA card (face/mouth stay 100% clear)
    if apply_tomorrow:
        ap_font = _load_font(24, bold=True)
        ap_lines = _wrap_headline(draw, apply_tomorrow, ap_font, W - 140)
        ap_h = 34 + len(ap_lines) * 32
        ap_y0 = 1300 - ap_h - 14
        draw.rounded_rectangle(
            [44, ap_y0, W - 44, ap_y0 + ap_h],
            radius=20,
            fill=(7, 16, 14, 228),
            outline=(52, 211, 153, 220),
            width=2,
        )
        ay = ap_y0 + 16
        for line in ap_lines:
            bb = draw.textbbox((0, 0), line, font=ap_font)
            draw.text(((W - (bb[2] - bb[0])) // 2, ay), line, font=ap_font, fill=(236, 253, 245, 255))
            ay += 32

    # Compact lower CTA card strictly BELOW the VG lapel logo band (logo sits ~y=1410..1545)
    card_x0, card_y0, card_x1, card_y1 = 44, 1560, W - 44, 1856
    draw.rounded_rectangle(
        [card_x0, card_y0, card_x1, card_y1],
        radius=26,
        fill=(7, 10, 16, 232),
        outline=(212, 175, 55, 230),
        width=3,
    )

    # Top accent bar inside CTA card
    draw.rounded_rectangle([W // 2 - 64, card_y0 + 14, W // 2 + 64, card_y0 + 19], radius=3, fill=(212, 175, 55, 240))

    # Main CTA headline (1-2 centered lines)
    h_font = _load_font(38, bold=True)
    h_lines = _wrap_headline(draw, head_txt, h_font, (card_x1 - card_x0) - 64)
    y_cur = card_y0 + (32 if len(h_lines) == 2 else 46)
    for line in h_lines:
        bb = draw.textbbox((0, 0), line, font=h_font)
        lw = bb[2] - bb[0]
        lx = (W - lw) // 2
        draw.text((lx + 2, y_cur + 2), line, font=h_font, fill=(0, 0, 0, 220))
        draw.text((lx, y_cur), line, font=h_font, fill=(255, 224, 71, 255))
        y_cur += 44

    # Optional concrete reason line (e.g. Friday VG + Crucial reason)
    if cta_reason:
        r_font = _load_font(20, bold=False)
        r_lines = _wrap_headline(draw, cta_reason, r_font, (card_x1 - card_x0) - 64)[:1]
        if r_lines:
            rbb = draw.textbbox((0, 0), r_lines[0], font=r_font)
            draw.text(
                ((W - (rbb[2] - rbb[0])) // 2, y_cur + 2),
                r_lines[0],
                font=r_font,
                fill=(226, 232, 240, 235),
            )

    # Gold action pill (auto-sized font so longer keyword pills never overflow)
    p_size = 26
    p_font = _load_font(p_size, bold=True)
    pbb = draw.textbbox((0, 0), pill_txt, font=p_font)
    while (pbb[2] - pbb[0]) + 52 > (card_x1 - card_x0 - 24) and p_size > 18:
        p_size -= 2
        p_font = _load_font(p_size, bold=True)
        pbb = draw.textbbox((0, 0), pill_txt, font=p_font)
    pw = (pbb[2] - pbb[0]) + 52
    ph = 58
    px0 = (W - pw) // 2
    py0 = card_y1 - 108
    draw.rounded_rectangle(
        [px0, py0, px0 + pw, py0 + ph],
        radius=29,
        fill=(212, 175, 55, 255),
    )
    draw.text((px0 + 26, py0 + 13), pill_txt, font=p_font, fill=(10, 12, 18, 255))

    # Single clean educational disclaimer inside bottom of card
    d_font = _load_font(21, bold=False)
    dbb = draw.textbbox((0, 0), disc_txt, font=d_font)
    draw.text(
        ((W - (dbb[2] - dbb[0])) // 2, card_y1 - 38),
        disc_txt,
        font=d_font,
        fill=(148, 163, 184, 220),
    )

    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png)
    return out_png


def format_series_pill_text(*, lang: str, series_badge: str = "") -> str:
    """Build the top series/live badge pill text with strict ES/EN separation (no English 'COACH' in ES)."""
    is_es = (lang == "es")
    if series_badge:
        return (
            f"{series_badge.upper()}  ·  ENTRENADOR ZURI"
            if is_es
            else f"{series_badge.upper()}  ·  COACH ZURI"
        )
    return (
        "EN VIVO  ·  ENTRENADOR ZURI  ·  @VECTORGAMES_"
        if is_es
        else "LIVE  ·  COACH ZURI  ·  @VECTORGAMES_"
    )


def render_host_intro_badge_png(
    *,
    lang: str,
    out_png: Path,
    series_badge: str = "",
    pain_hook: str = "",
) -> Path:
    """Render a top series/live pill + optional lower-third pain hook for the full-screen Host Intro."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)

    pill_text = format_series_pill_text(lang=lang, series_badge=series_badge)
    pill_font = _load_font(22, bold=True)
    pbb = draw.textbbox((0, 0), pill_text, font=pill_font)
    pw = (pbb[2] - pbb[0]) + 56
    ph = 40
    px0 = (W - pw) // 2
    py0 = 96
    draw.rounded_rectangle(
        [px0, py0, px0 + pw, py0 + ph],
        radius=20,
        fill=(7, 10, 16, 215),
        outline=(212, 175, 55, 210),
        width=2,
    )
    draw.ellipse([px0 + 16, py0 + 13, px0 + 30, py0 + 27], fill=(239, 68, 68, 255))
    draw.text((px0 + 38, py0 + 8), pill_text, font=pill_font, fill=(248, 250, 252, 255))

    if pain_hook:
        hk_size = 32 if len(pain_hook) > 58 else (36 if len(pain_hook) > 40 else 40)
        hk_font = _load_font(hk_size, bold=True)
        hk_lines = _wrap_headline(draw, pain_hook, hk_font, W - 136)[:4]
        line_step = hk_size + 10
        hk_h = 40 + len(hk_lines) * line_step
        hk_y0 = min(1440, H - 120 - hk_h)
        draw.rounded_rectangle(
            [44, hk_y0, W - 44, hk_y0 + hk_h],
            radius=24,
            fill=(7, 10, 16, 226),
            outline=(212, 175, 55, 230),
            width=3,
        )
        hy = hk_y0 + 22
        for idx, line in enumerate(hk_lines):
            bb = draw.textbbox((0, 0), line, font=hk_font)
            lx = (W - (bb[2] - bb[0])) // 2
            col = (255, 224, 71, 255) if idx == 0 else (248, 250, 252, 255)
            draw.text((lx + 2, hy + 2), line, font=hk_font, fill=(0, 0, 0, 220))
            draw.text((lx, hy), line, font=hk_font, fill=col)
            hy += line_step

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
        fill=(148, 163, 184, 185),
    )
    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png)
    return out_png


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
    reaction_pip: bool = False,
    host_label: str = "",
    series_badge: str = "",
    rule_card: str = "",
    context_tag: str = "",
    style_preset: str = "emerald_mid",
) -> Path:
    """Render a crisp 1080x1920 RGBA studio frame for real Coach Zuri live clips."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)

    header_h = REACT_HEADER_H if reaction_pip else HEADER_H
    top_y = REACT_TOP_PANEL_Y if reaction_pip else TOP_PANEL_Y
    panel_h = REACT_PANEL_H if reaction_pip else PANEL_H
    div_y = REACT_DIVIDER_Y if reaction_pip else DIVIDER_Y
    div_h = REACT_DIVIDER_H if reaction_pip else DIVIDER_H
    bot_y = REACT_BOTTOM_PANEL_Y if reaction_pip else BOTTOM_PANEL_Y
    stage_y = REACT_STAGE_Y if reaction_pip else CAPTION_STAGE_Y

    # Top obsidian header band (y=0..header_h)
    draw.rectangle([0, 0, W, header_h], fill=(7, 9, 14, 245))
    draw.rectangle([0, header_h - 3, W, header_h], fill=(212, 175, 55, 220))

    # Named series + Live Coach Zuri badge pill
    pill_text = format_series_pill_text(lang=lang, series_badge=series_badge)
    pill_font = _load_font(22, bold=True)
    pbb = draw.textbbox((0, 0), pill_text, font=pill_font)
    pw = (pbb[2] - pbb[0]) + 56
    ph = 36 if reaction_pip else 38
    px0 = (W - pw) // 2
    py0 = 20 if reaction_pip else 26
    draw.rounded_rectangle(
        [px0, py0, px0 + pw, py0 + ph],
        radius=18,
        fill=(18, 22, 32, 240),
        outline=(212, 175, 55, 190),
        width=2,
    )
    draw.ellipse([px0 + 16, py0 + 11, px0 + 30, py0 + 25], fill=(239, 68, 68, 255))
    draw.text((px0 + 38, py0 + 6), pill_text, font=pill_font, fill=(241, 245, 249, 255))

    # Bold topic hook headline inside header
    head_font = _load_font(44 if reaction_pip else 46, bold=True)
    lines = _wrap_headline(draw, headline, head_font, W - 96)
    if len(lines) == 1:
        y_head = 92 if reaction_pip else 104
    else:
        head_font = _load_font(38 if reaction_pip else 40, bold=True)
        lines = _wrap_headline(draw, headline, head_font, W - 96)
        y_head = 72 if reaction_pip else 84
    for idx, line in enumerate(lines):
        bb = draw.textbbox((0, 0), line, font=head_font)
        lw = bb[2] - bb[0]
        lx = (W - lw) // 2
        ly = y_head + idx * (46 if reaction_pip else 50)
        color = (255, 224, 71, 255) if idx == 0 else (248, 250, 252, 255)
        draw.text((lx + 2, ly + 2), line, font=head_font, fill=(0, 0, 0, 220))
        draw.text((lx, ly), line, font=head_font, fill=color)

    if layout == "six_panel_split":
        badge_font = _load_font(22, bold=True)
        if top_label:
            tbb = draw.textbbox((0, 0), top_label, font=badge_font)
            tw = (tbb[2] - tbb[0]) + 28
            draw.rounded_rectangle(
                [20, top_y + 12, 20 + tw, top_y + 48],
                radius=10,
                fill=(7, 9, 14, 215),
                outline=(52, 211, 153, 210),
                width=2,
            )
            draw.text((34, top_y + 19), top_label, font=badge_font, fill=(236, 253, 245, 255))

        # Metallic gold divider between top and bottom live charts
        draw.rectangle([0, div_y, W, div_y + div_h], fill=(9, 12, 18, 250))
        draw.rectangle([0, div_y, W, div_y + 2], fill=(212, 175, 55, 190))
        draw.rectangle([0, div_y + div_h - 2, W, div_y + div_h], fill=(212, 175, 55, 190))
        div_txt = (context_tag or divider_label or (
            "GRÁFICOS REALES EN VIVO · VECTOR GAMES"
            if lang == "es"
            else "REAL LIVE CHARTS · VECTOR GAMES"
        )).strip().upper()
        d_size = 19 if reaction_pip else 20
        div_font = _load_font(d_size, bold=True)
        dbb = draw.textbbox((0, 0), div_txt, font=div_font)
        while (dbb[2] - dbb[0]) > W - 80 and d_size > 14:
            d_size -= 1
            div_font = _load_font(d_size, bold=True)
            dbb = draw.textbbox((0, 0), div_txt, font=div_font)
        d_w = dbb[2] - dbb[0]
        d_x = (W - d_w) // 2
        if context_tag:
            dot_x = max(16, d_x - 20)
            dot_y = div_y + (div_h // 2) - 5
            draw.ellipse([dot_x, dot_y, dot_x + 10, dot_y + 10], fill=(52, 211, 153, 255))
        draw.text(
            (d_x, div_y + (7 if reaction_pip else 9)),
            div_txt,
            font=div_font,
            fill=(254, 240, 138, 255) if context_tag else (212, 175, 55, 235),
        )

        if bottom_label:
            bbb = draw.textbbox((0, 0), bottom_label, font=badge_font)
            bw = (bbb[2] - bbb[0]) + 28
            draw.rounded_rectangle(
                [20, bot_y + 12, 20 + bw, bot_y + 48],
                radius=10,
                fill=(7, 9, 14, 215),
                outline=(255, 224, 71, 210),
                width=2,
            )
            draw.text((34, bot_y + 19), bottom_label, font=badge_font, fill=(254, 249, 195, 255))

        # Dedicated dark studio stage (y=stage_y..H)
        draw.rectangle([0, stage_y, W, H], fill=(7, 9, 14, 248))
        draw.rectangle([0, stage_y, W, stage_y + 3], fill=(212, 175, 55, 210))
    else:
        vp_top = 240 if reaction_pip else 300
        vp_bot = 980 if reaction_pip else 1060
        draw.rectangle([0, vp_top - 3, W, vp_top], fill=(212, 175, 55, 200))
        draw.rectangle([0, vp_bot, W, vp_bot + 3], fill=(212, 175, 55, 200))
        draw.rectangle([0, stage_y if reaction_pip else 1180, W, H], fill=(7, 9, 14, 238))
        if context_tag:
            ct_txt = context_tag.strip().upper()
            ct_size = 19
            ct_font = _load_font(ct_size, bold=True)
            cbb = draw.textbbox((0, 0), ct_txt, font=ct_font)
            while (cbb[2] - cbb[0]) > W - 110 and ct_size > 14:
                ct_size -= 1
                ct_font = _load_font(ct_size, bold=True)
                cbb = draw.textbbox((0, 0), ct_txt, font=ct_font)
            cw = (cbb[2] - cbb[0]) + 44
            cx0 = (W - cw) // 2
            cy0 = vp_bot + 10
            draw.rounded_rectangle(
                [cx0, cy0, cx0 + cw, cy0 + 36],
                radius=16,
                fill=(12, 18, 28, 236),
                outline=(52, 211, 153, 220),
                width=2,
            )
            draw.ellipse([cx0 + 14, cy0 + 13, cx0 + 24, cy0 + 23], fill=(52, 211, 153, 255))
            draw.text((cx0 + 32, cy0 + 7), ct_txt, font=ct_font, fill=(254, 240, 138, 255))

    # Optional rounded transparent cutout + gold frame for Andres Reaction PiP
    if reaction_pip:
        x0, y0 = REACT_PIP_X, REACT_PIP_Y
        x1, y1 = x0 + REACT_PIP_W, y0 + REACT_PIP_H
        # Clear alpha inside the rounded PiP window so the animated reaction video shows through cleanly
        mask = Image.new("L", (W, H), 255)
        mdraw = ImageDraw.Draw(mask)
        mdraw.rounded_rectangle([x0 + 2, y0 + 2, x1 - 2, y1 - 2], radius=20, fill=0)
        r, g, b, a = im.split()
        from PIL import ImageChops
        a = ImageChops.multiply(a, mask)
        im = Image.merge("RGBA", (r, g, b, a))
        draw = ImageDraw.Draw(im)

        # Gold rounded frame around PiP card
        draw.rounded_rectangle(
            [x0, y0, x1, y1],
            radius=22,
            outline=(212, 175, 55, 240),
            width=4,
        )
        # Subtle micro-badge pinned to bottom of PiP card
        h_label = host_label or ("ANDRÉS · @mercado930" if lang == "es" else "ANDREW · @andrewtradesdaily")
        hl_font = _load_font(16, bold=True)
        hbb = draw.textbbox((0, 0), h_label, font=hl_font)
        hw = min(REACT_PIP_W - 20, (hbb[2] - hbb[0]) + 22)
        hx0 = x0 + (REACT_PIP_W - hw) // 2
        hy0 = y1 - 34
        draw.rounded_rectangle(
            [hx0, hy0, hx0 + hw, y1 - 8],
            radius=11,
            fill=(7, 9, 14, 228),
            outline=(212, 175, 55, 200),
            width=1,
        )
        draw.text((hx0 + 11, hy0 + 4), h_label, font=hl_font, fill=(255, 224, 71, 255))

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

    # On-screen concrete Rule Card over the real chart (rotates clean Art Deco accent & position presets)
    if rule_card:
        preset_map = {
            "emerald_mid": ("mid", (7, 16, 14, 224), (52, 211, 153, 230), (236, 253, 245, 255)),
            "gold_mid": ("mid", (22, 18, 9, 232), (212, 175, 55, 235), (254, 249, 195, 255)),
            "cyan_top": ("top", (8, 20, 30, 230), (56, 189, 248, 225), (224, 242, 254, 255)),
        }
        rc_pos, rc_fill, rc_outline, rc_text_col = preset_map.get(style_preset or "emerald_mid", preset_map["emerald_mid"])
        rc_font = _load_font(23, bold=True)
        rc_lines = _wrap_headline(draw, rule_card, rc_font, W - 92)
        rc_h = 22 + len(rc_lines) * 28
        if rc_pos == "top" and layout == "six_panel_split":
            rc_y0 = top_y + 58
            rc_y1 = min(div_y - 8, rc_y0 + rc_h)
        else:
            rc_y1 = (div_y - 8) if layout == "six_panel_split" else (stage_y - 12)
            rc_y0 = max(header_h + 10, rc_y1 - rc_h)
        draw.rounded_rectangle(
            [24, rc_y0, W - 24, rc_y1],
            radius=14,
            fill=rc_fill,
            outline=rc_outline,
            width=2,
        )
        ry = rc_y0 + 10
        for line in rc_lines:
            bb = draw.textbbox((0, 0), line, font=rc_font)
            draw.text(((W - (bb[2] - bb[0])) // 2, ry), line, font=rc_font, fill=rc_text_col)
            ry += 28

    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png)
    return out_png


def render_proof_slot_clip(
    *,
    proof_asset: dict[str, Any],
    lang: str,
    dur_s: float,
    work: Path,
    out_mp4: Path,
) -> Path:
    """Render an optional 2.8-3.5s real proof cut from an Andres-supplied image or video.

    Never fabricates results, win rates, or P&L. Adds a clean compliance badge.
    """
    src_path = Path(proof_asset["path"])
    kind = str(proof_asset.get("kind") or "image")
    dur = max(2.2, min(4.0, float(dur_s)))

    # Build clean RGBA badge overlay
    badge_png = work / "proof_badge.png"
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    top_txt = "PRUEBA REAL · SIN PROMESAS" if lang == "es" else "REAL PROOF · NO GUARANTEES"
    bot_txt = "Solo educativo." if lang == "es" else "Educational only."
    t_font = _load_font(28, bold=True)
    tbb = draw.textbbox((0, 0), top_txt, font=t_font)
    tw = (tbb[2] - tbb[0]) + 48
    draw.rounded_rectangle([(W - tw) // 2, 110, (W + tw) // 2, 162], radius=24, fill=(7, 10, 16, 225), outline=(212, 175, 55, 230), width=2)
    draw.text(((W - (tbb[2] - tbb[0])) // 2, 121), top_txt, font=t_font, fill=(255, 224, 71, 255))
    b_font = _load_font(22, bold=False)
    bbb = draw.textbbox((0, 0), bot_txt, font=b_font)
    draw.text(((W - (bbb[2] - bbb[0])) // 2, H - 90), bot_txt, font=b_font, fill=(148, 163, 184, 220))
    im.save(badge_png)

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    if kind == "video":
        _run([
            "ffmpeg", "-y", "-i", str(src_path), "-i", str(badge_png),
            "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-t", f"{dur:.3f}",
            "-filter_complex",
            (
                f"[0:v]trim=0:{dur:.3f},setpts=PTS-STARTPTS,fps={FPS},"
                f"scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos,"
                f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=#07090e[bg];"
                f"[bg][1:v]overlay=0:0,format=yuv420p[v];"
                f"[2:a]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[a]"
            ),
            "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest", str(out_mp4),
        ])
    else:
        _run([
            "ffmpeg", "-y", "-loop", "1", "-i", str(src_path), "-i", str(badge_png),
            "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-t", f"{dur:.3f}",
            "-filter_complex",
            (
                f"[0:v]fps={FPS},scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos,"
                f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=#07090e[bg];"
                f"[bg][1:v]overlay=0:0,format=yuv420p[v];"
                f"[2:a]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[a]"
            ),
            "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest", str(out_mp4),
        ])
    return out_mp4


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
    reaction_pip_video: Path | None = None,
    fade_out_s: float = DEFAULT_AUDIO_FADE_OUT_S,
) -> Path:
    """Render 1080x1920 9:16 split-screen of Coach Zuri's REAL live 6-panel stream (optional Andres Reaction PiP)."""
    a_start = start_s if audio_start_s is None else audio_start_s
    fade_d = max(0.20, min(0.45, float(fade_out_s)))
    fade_st = max(0.0, dur_s - fade_d)
    top_crop = _panel_crop_expr(top_panel)
    bot_crop = _panel_crop_expr(bottom_panel)

    use_pip = reaction_pip_video is not None and reaction_pip_video.is_file()
    panel_h = REACT_PANEL_H if use_pip else PANEL_H
    top_y = REACT_TOP_PANEL_Y if use_pip else TOP_PANEL_Y
    bot_y = REACT_BOTTOM_PANEL_Y if use_pip else BOTTOM_PANEL_Y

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
    next_idx = 3
    pip_idx: int | None = None
    if use_pip:
        cmd.extend(["-an", "-stream_loop", "-1", "-i", str(reaction_pip_video)])
        pip_idx = next_idx
        next_idx += 1

    audio_filter = (
        f"[1:a]atrim=0:{dur_s:.3f},asetpts=PTS-STARTPTS,"
        f"highpass=f=85,acompressor=threshold=-18dB:ratio=3:attack=5:release=80,"
        f"loudnorm=I=-14:TP=-1.5:LRA=9,"
        f"afade=t=out:st={fade_st:.3f}:d={fade_d:.3f},"
        f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[voice]"
    )
    if bass_wav and bass_wav.is_file():
        cmd.extend(["-i", str(bass_wav)])
        sfx_idx = next_idx
        next_idx += 1
        audio_mix = (
            f"{audio_filter};"
            f"[{sfx_idx}:a]volume=0.30,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[sfx];"
            f"[voice][sfx]amix=inputs=2:duration=first:dropout_transition=0[a]"
        )
    else:
        audio_mix = f"{audio_filter};[voice]acopy[a]"

    pip_chain = ""
    pre_frame_label = "c2"
    if pip_idx is not None:
        pip_chain = (
            f"[{pip_idx}:v]trim=0:{dur_s:.3f},setpts=PTS-STARTPTS,fps={FPS},"
            f"scale={REACT_PIP_W}:{REACT_PIP_H}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={REACT_PIP_W}:{REACT_PIP_H}[vpip];"
            f"[c2][vpip]overlay={REACT_PIP_X}:{REACT_PIP_Y}[c3];"
        )
        pre_frame_label = "c3"

    vf = (
        f"color=c=#07090E:s={W}x{H}:r={FPS}:d={dur_s:.3f}[base];"
        f"[0:v]trim=0:{dur_s:.3f},setpts=PTS-STARTPTS,fps={FPS},split=2[vtop_raw][vbot_raw];"
        f"[vtop_raw]{top_crop},scale={W}:{panel_h}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={W}:{panel_h},eq=contrast=1.06:saturation=1.10[vtop];"
        f"[vbot_raw]{bot_crop},scale={W}:{panel_h}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={W}:{panel_h},eq=contrast=1.06:saturation=1.10[vbot];"
        f"[base][vtop]overlay=0:{top_y}[c1];"
        f"[c1][vbot]overlay=0:{bot_y}[c2];"
        f"{pip_chain}"
        f"[{pre_frame_label}][2:v]overlay=0:0,ass='{_escape_ass_path(ass_path)}',format=yuv420p[v];"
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
    if use_pip:
        assert_pip_region_animated(out_mp4, dur_s=dur_s)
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
    reaction_pip_video: Path | None = None,
    fade_out_s: float = DEFAULT_AUDIO_FADE_OUT_S,
) -> Path:
    """Render 1080x1920 9:16 real Coach Zuri video (single-frame/webcam/War Room) with ZERO B-roll."""
    fade_d = max(0.20, min(0.45, float(fade_out_s)))
    fade_st = max(0.0, dur_s - fade_d)
    v_info = probe_streams(video_src)
    v_seek = start_s if v_info["duration"] > start_s + 5.0 else 0.0
    use_pip = reaction_pip_video is not None and reaction_pip_video.is_file()
    vp_y = 240 if use_pip else 300
    vp_h = 740 if use_pip else 760

    cmd = ["ffmpeg", "-y"]
    if v_seek > 0.01:
        cmd.extend(["-ss", f"{v_seek:.3f}"])
    cmd.extend(["-i", str(video_src), "-i", str(frame_png)])
    next_idx = 2
    pip_idx: int | None = None
    if use_pip:
        cmd.extend(["-an", "-stream_loop", "-1", "-i", str(reaction_pip_video)])
        pip_idx = next_idx
        next_idx += 1

    audio_filter = (
        f"[0:a]atrim=0:{dur_s:.3f},asetpts=PTS-STARTPTS,"
        f"highpass=f=85,acompressor=threshold=-18dB:ratio=3:attack=5:release=80,"
        f"loudnorm=I=-14:TP=-1.5:LRA=9,"
        f"afade=t=out:st={fade_st:.3f}:d={fade_d:.3f},"
        f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[voice]"
    )
    if bass_wav and bass_wav.is_file():
        cmd.extend(["-i", str(bass_wav)])
        sfx_idx = next_idx
        next_idx += 1
        audio_mix = (
            f"{audio_filter};"
            f"[{sfx_idx}:a]volume=0.30,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[sfx];"
            f"[voice][sfx]amix=inputs=2:duration=first:dropout_transition=0[a]"
        )
    else:
        audio_mix = f"{audio_filter};[voice]acopy[a]"

    pip_chain = ""
    pre_frame_label = "c1"
    if pip_idx is not None:
        pip_chain = (
            f"[{pip_idx}:v]trim=0:{dur_s:.3f},setpts=PTS-STARTPTS,fps={FPS},"
            f"scale={REACT_PIP_W}:{REACT_PIP_H}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={REACT_PIP_W}:{REACT_PIP_H}[vpip];"
            f"[c1][vpip]overlay={REACT_PIP_X}:{REACT_PIP_Y}[c2];"
        )
        pre_frame_label = "c2"

    vf = (
        f"[0:v]trim=0:{dur_s:.3f},setpts=PTS-STARTPTS,fps={FPS},split=2[bg_raw][fg_raw];"
        f"[bg_raw]scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={W}:{H},gblur=sigma=24,eq=brightness=-0.28:saturation=0.7[bg];"
        f"[fg_raw]scale={W}:{vp_h}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={W}:{vp_h}[fg];"
        f"[bg][fg]overlay=0:{vp_y}[c1];"
        f"{pip_chain}"
        f"[{pre_frame_label}][1:v]overlay=0:0,ass='{_escape_ass_path(ass_path)}',format=yuv420p[v];"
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
    if use_pip:
        assert_pip_region_animated(out_mp4, dur_s=dur_s)
    return out_mp4
