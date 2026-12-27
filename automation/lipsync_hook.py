#!/usr/bin/env python3
"""Real AI lip-sync hook helper and closed-mouth Ken Burns fallback for Mercado 930 Shorts.

Design rules:
1. NEVER play an out-of-sync pre-rendered moving-mouth clip under a different voiceover.
2. Dynamically align the opening creator hook duration to the end of the first complete
   sentence using Edge-TTS WordBoundary timings (+ ~0.15s breath pause, clamped to 3.8s-6.0s,
   targeting 4.0s-5.5s) so the hook never cuts abruptly mid-sentence (never 2.2s).
3. When a real lip-synced clip is provided (--creator-hook-clip) or generated via API
   (when HIGGSFIELD_API_KEY / SYNC_SO_API_KEY is present in env), use it cleanly.
4. When running unattended without a lip-sync clip or API credentials, fall back cleanly
   to a closed-mouth subtle Ken Burns push-in on the matching clean VG blazer portrait JPG.
"""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
BLAZERS_DIR = REPO_ROOT / "assets" / "thumbnails" / "blazers"
CANONICAL_WARDROBE_DIR = Path("/workspace/andres-reference/blazer_wardrobe")

MIN_HOOK_S = 3.8
MAX_HOOK_S = 6.0
DEFAULT_BREATH_PAUSE_S = 0.15
MIN_MEDIA_BYTES = 10_000

# Default Higgsfield models (Andres preference: Muse for video, Nano Banana unlimited for photos)
HIGGSFIELD_VIDEO_MODEL = "muse_video_2_0"
HIGGSFIELD_VIDEO_UNLIMITED = True
HIGGSFIELD_PHOTO_MODEL = "nano_banana"
HIGGSFIELD_PHOTO_UNLIMITED = True


def _norm_token(token: str) -> str:
    return re.sub(r"[^a-z0-9áéíóúüñ]+", "", (token or "").lower())


def split_first_sentence(spoken: str) -> tuple[str, str]:
    """Split narration text into (first_complete_sentence, remaining_sentences)."""
    text = re.sub(r"\s+", " ", (spoken or "").strip())
    if not text:
        return "", ""
    m = re.search(r"^(.+?[.!?…])(?:\s+(.+))?$", text)
    if not m:
        return text, ""
    return m.group(1).strip(), (m.group(2) or "").strip()


def compute_first_sentence_hook_duration(
    spoken: str,
    word_timings: list[dict[str, Any]] | None,
    audio_dur: float,
    *,
    breath_pause_s: float = DEFAULT_BREATH_PAUSE_S,
    min_s: float = MIN_HOOK_S,
    max_s: float = MAX_HOOK_S,
) -> float:
    """Compute opening hook duration aligned to the exact end of the first complete sentence.

    Uses Edge-TTS WordBoundary timings when available, adding a natural breath pause
    (~0.15s) without intruding into sentence 2. Falls back proportionally by word count
    when WordBoundary timings are unavailable. Clamped to [min_s, max_s] (and never
    exceeding audio_dur - 1.0s on very short clips).
    """
    safe_audio = max(1.5, float(audio_dur or 0.0))
    upper = min(float(max_s), max(float(min_s), safe_audio - 1.0)) if safe_audio > min_s + 1.0 else min(float(max_s), safe_audio)
    lower = min(float(min_s), upper)

    first_sent, _ = split_first_sentence(spoken)
    first_tokens = [_norm_token(t) for t in first_sent.split() if _norm_token(t)]
    all_tokens = [_norm_token(t) for t in (spoken or "").split() if _norm_token(t)]

    if word_timings and first_tokens:
        clean_timings = [
            {
                "norm": _norm_token(str(w.get("text", ""))),
                "start": float(w.get("start", 0.0)),
                "end": float(w.get("end", w.get("start", 0.0))),
            }
            for w in word_timings
            if _norm_token(str(w.get("text", "")))
        ]
        if clean_timings:
            # Monotonic match across the first sentence's tokens
            t_idx = 0
            last_matched_idx = -1
            for tok in first_tokens:
                for probe in range(t_idx, min(len(clean_timings), t_idx + 4)):
                    if clean_timings[probe]["norm"] == tok:
                        last_matched_idx = probe
                        t_idx = probe + 1
                        break
            if last_matched_idx >= max(0, len(first_tokens) // 2 - 1):
                sent_end = clean_timings[last_matched_idx]["end"]
                target = sent_end + max(0.0, float(breath_pause_s))
                # If we know when sentence 2 begins, never bleed into it
                if last_matched_idx + 1 < len(clean_timings):
                    next_start = clean_timings[last_matched_idx + 1]["start"]
                    if next_start > sent_end + 0.08:
                        target = min(target, next_start - 0.06)
                return round(max(lower, min(upper, target)), 3)

    # Proportional fallback when WordBoundary timings are absent
    if first_tokens and all_tokens:
        ratio = len(first_tokens) / max(1, len(all_tokens))
        est = safe_audio * ratio + max(0.0, float(breath_pause_s))
        return round(max(lower, min(upper, est)), 3)

    return round(max(lower, min(upper, 4.5)), 3)


def compute_zuri_hook_duration(
    cues: list[tuple[Any, ...]] | None,
    total_dur: float,
    *,
    min_s: float = MIN_HOOK_S,
    max_s: float = 5.2,
) -> float:
    """Pick a clean cue-aligned opening hook duration (>= 3.8s, never 2.2s) for pure_zuri."""
    upper = min(float(max_s), max(float(min_s), float(total_dur) - 1.5))
    lower = min(float(min_s), upper)
    for cue in cues or []:
        try:
            end_t = float(cue[1])
        except Exception:
            continue
        if lower <= end_t <= upper:
            return round(end_t, 3)
    return round(min(upper, max(lower, 4.2)), 3)


def resolve_blazer_portrait_path(
    blazer_id: str,
    *,
    blazers_dir: Path | None = None,
) -> Path | None:
    """Resolve the clean 1080x1920 VG blazer portrait JPG for a given blazer ID."""
    stem = (blazer_id or "").strip()
    if stem.endswith(".jpg"):
        stem = stem[:-4]
    if not stem:
        stem = "blazer_01_charcoal_white"
    fname = f"{stem}.jpg"
    candidates: list[Path] = []
    if blazers_dir is not None:
        candidates.append(Path(blazers_dir) / fname)
    candidates.extend([
        BLAZERS_DIR / fname,
        CANONICAL_WARDROBE_DIR / fname,
    ])
    for cand in candidates:
        if cand.is_file() and cand.stat().st_size >= MIN_MEDIA_BYTES:
            return cand
    return None


def validate_creator_hook_clip(clip_path: Path | str | None) -> Path | None:
    """Return resolved Path if clip_path is a usable video file on disk, else None."""
    if not clip_path:
        return None
    p = Path(str(clip_path)).expanduser()
    if not p.is_file() or p.stat().st_size < MIN_MEDIA_BYTES:
        return None
    try:
        out = subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(p),
            ],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        return p if out else None
    except Exception:
        return None


def clip_has_audio(clip_path: Path) -> bool:
    """Return True if the video clip carries a usable audio stream."""
    try:
        out = subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-select_streams", "a:0",
                "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(clip_path),
            ],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        return bool(out)
    except Exception:
        return False


def detect_speech_end_seconds(
    clip_path: Path,
    fallback_dur: float,
    *,
    breath_pause_s: float = DEFAULT_BREATH_PAUSE_S,
    min_s: float = MIN_HOOK_S,
    max_s: float = MAX_HOOK_S,
) -> float:
    """Detect trailing silence on a native lip-synced hook clip so it cuts cleanly after speech."""
    cap = min(float(max_s), float(fallback_dur))
    floor = min(float(min_s), cap)
    try:
        res = subprocess.run(
            [
                "ffmpeg", "-i", str(clip_path),
                "-af", "silencedetect=noise=-35dB:d=0.25",
                "-f", "null", "-",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        starts = [float(m.group(1)) for m in re.finditer(r"silence_start:\s*([0-9.]+)", res.stderr or "")]
        # Trailing silence starting after at least 3.0s of speech
        trailing = [s for s in starts if s >= 3.0]
        if trailing:
            cut = trailing[-1] + max(0.0, float(breath_pause_s))
            return round(max(floor, min(cap, cut)), 3)
    except Exception:
        pass
    return round(max(floor, cap), 3)


def render_closed_mouth_ken_burns_hook(
    portrait_jpg: Path,
    duration: float,
    out_mp4: Path,
    *,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
) -> Path:
    """Render a closed-mouth subtle Ken Burns push-in from a clean VG blazer portrait JPG.

    Used whenever no lip-synced clip or lip-sync API credentials are available, guaranteeing
    ZERO lip-to-audio desync on unattended runs.
    """
    dur = max(0.8, float(duration))
    frames = max(2, int(round(dur * fps)))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-loop", "1", "-t", f"{dur:.3f}", "-i", str(portrait_jpg),
            "-vf", (
                f"scale=1160:2062:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop=1160:2062,"
                f"zoompan=z='1.0+0.055*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                f":d={frames}:s={width}x{height}:fps={fps},"
                f"eq=contrast=1.03:saturation=1.04,format=yuv420p"
            ),
            "-t", f"{dur:.3f}", "-r", str(fps), "-an",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
            str(out_mp4),
        ],
        check=True,
    )
    return out_mp4


def has_lipsync_api_credentials() -> bool:
    """Return True when a configured lip-sync API key is present in the environment."""
    return bool(
        (os.environ.get("HIGGSFIELD_API_KEY") or "").strip()
        or (os.environ.get("SYNC_SO_API_KEY") or "").strip()
    )


def generate_lipsync_hook_via_api(
    portrait_jpg: Path,
    audio_path: Path,
    out_mp4: Path,
    *,
    prompt: str = "",
    timeout_s: int = 180,
) -> Path | None:
    """Optionally generate a real AI lip-synced hook clip via Higgsfield Muse Video 2.0 API.

    Requires HIGGSFIELD_API_KEY (and optional HIGGSFIELD_API_BASE) in the environment.
    Returns None cleanly whenever credentials are absent or the API is unavailable so
    callers fall back to closed-mouth Ken Burns without failing the Short render.
    """
    api_key = (os.environ.get("HIGGSFIELD_API_KEY") or "").strip()
    if not api_key:
        return None
    if not portrait_jpg.is_file() or not audio_path.is_file():
        return None

    api_base = (os.environ.get("HIGGSFIELD_API_BASE") or "https://platform.higgsfield.ai/v1").rstrip("/")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": os.environ.get("HIGGSFIELD_LIPSYNC_MODEL", HIGGSFIELD_VIDEO_MODEL),
        "mode": "generate",
        "use_free_gens": HIGGSFIELD_VIDEO_UNLIMITED,
        "aspect_ratio": "9:16",
        "duration": 5,
        "prompt": prompt or (
            "Confident, calm trading creator speaking directly to camera with precise lip sync, "
            "subtle natural head nods, soft directional studio lighting, dark night-city bokeh."
        ),
        "character_image_base64": base64.b64encode(portrait_jpg.read_bytes()).decode("ascii"),
        "audio_base64": base64.b64encode(audio_path.read_bytes()).decode("ascii"),
    }
    try:
        req = urllib.request.Request(
            f"{api_base}/generations/video",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        video_url = data.get("video_url") or data.get("url")
        job_id = data.get("job_id") or data.get("id")
        deadline = time.monotonic() + max(15, int(timeout_s))
        while not video_url and job_id and time.monotonic() < deadline:
            time.sleep(4)
            poll_req = urllib.request.Request(f"{api_base}/generations/{job_id}", headers=headers)
            with urllib.request.urlopen(poll_req, timeout=20) as p_resp:
                p_data = json.loads(p_resp.read().decode("utf-8"))
            status = str(p_data.get("status") or "").lower()
            if status in ("completed", "succeeded", "done"):
                video_url = p_data.get("video_url") or p_data.get("url")
                break
            if status in ("failed", "error", "cancelled"):
                return None
        if not video_url:
            return None
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(video_url, timeout=60) as v_resp:
            out_mp4.write_bytes(v_resp.read())
        return validate_creator_hook_clip(out_mp4)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None
