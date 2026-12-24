#!/usr/bin/env python3
"""Resilient Coach Zuri class transcripts: captions first, then audio + Whisper.

When YouTube blocks or rate-limits subtitle download, this module downloads a
bounded audio segment with yt-dlp and transcribes it with faster-whisper (CPU
int8, tiny/base). Cached VTT files are reused for the same video id. An older
cached class is used only after both live caption fetch and Whisper fail.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import clip_sync  # noqa: E402

DEFAULT_CACHE_DIR = HERE / "state" / "transcripts"
AUDIO_MAX_SECONDS = 25 * 60
MIN_CUES = 5
PLAYER_CLIENTS = ("android", "ios", "tv", "tv_embedded")
DEFAULT_WHISPER_MODEL = "tiny"


def log(msg: str) -> None:
    print(f"[whisper_transcript] {msg}", file=sys.stderr)


def whisper_model_name() -> str:
    raw = (os.environ.get("WHISPER_MODEL") or DEFAULT_WHISPER_MODEL).strip().lower()
    return raw if raw in {"tiny", "base", "tiny.en", "base.en"} else DEFAULT_WHISPER_MODEL


def whisper_cache_dir() -> Path:
    raw = (os.environ.get("WHISPER_CACHE_DIR") or "").strip()
    path = Path(raw) if raw else (Path.home() / ".cache" / "whisper")
    path.mkdir(parents=True, exist_ok=True)
    return path


def faster_whisper_available() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:
        return False


def cache_dir() -> Path:
    raw = (os.environ.get("WHISPER_TRANSCRIPT_CACHE") or "").strip()
    return Path(raw) if raw else DEFAULT_CACHE_DIR


def cache_path_for(video_id: str) -> Path:
    return cache_dir() / f"{video_id}.vtt"


def cues_to_vtt(cues: list[dict[str, Any]]) -> str:
    lines = ["WEBVTT", ""]
    for cue in cues:
        start = _vtt_ts(float(cue.get("start") or 0.0))
        end = _vtt_ts(float(cue.get("end") or 0.0))
        text = str(cue.get("text") or "").strip()
        if not text:
            continue
        lines.append(f"{start} --> {end}")
        lines.append(text)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _vtt_ts(seconds: float) -> str:
    total_ms = max(0, int(round(float(seconds) * 1000)))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{ms:03d}"


def save_cached_cues(video_id: str, cues: list[dict[str, Any]]) -> Path | None:
    if not video_id or len(cues) < MIN_CUES:
        return None
    folder = cache_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = cache_path_for(video_id)
    path.write_text(cues_to_vtt(cues), encoding="utf-8")
    meta = folder / f"{video_id}.json"
    meta.write_text(json.dumps({"video_id": video_id, "cues": len(cues)}, indent=2), encoding="utf-8")
    return path


def load_cached_cues(video_id: str) -> list[dict[str, Any]]:
    path = cache_path_for(video_id)
    if not video_id or not path.exists():
        return []
    try:
        cues = clip_sync.load_transcript(path)
    except Exception:
        return []
    return cues if len(cues) >= MIN_CUES else []


def latest_cached_class() -> tuple[str, list[dict[str, Any]]]:
    """Return the newest cached class transcript (video_id, cues), if any."""
    folder = cache_dir()
    if not folder.exists():
        return "", []
    files = sorted(folder.glob("*.vtt"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in files:
        vid = path.stem
        cues = load_cached_cues(vid)
        if cues:
            return vid, cues
    return "", []


def _cookie_and_client_args(work: Path | None, player_client: str) -> list[str]:
    args = ["--extractor-args", f"youtube:player_client={player_client}", "--no-warnings"]
    try:
        import shorts_engine as se
        cookies = se.write_cookies_file(work)
        if cookies:
            args.extend(["--cookies", str(cookies)])
    except Exception:
        raw = (os.environ.get("YT_COOKIES_TXT") or "").strip()
        if raw and work is not None:
            folder = Path(work)
            folder.mkdir(parents=True, exist_ok=True)
            cookie_path = folder / "yt_cookies.txt"
            cookie_path.write_text(raw if raw.endswith("\n") else raw + "\n", encoding="utf-8")
            args.extend(["--cookies", str(cookie_path)])
    return args


def fetch_caption_cues(video_url: str, work: Path) -> list[dict[str, Any]]:
    """Best-effort YouTube captions via transcript API, then yt-dlp auto-subs."""
    cues: list[dict[str, Any]] = []
    try:
        cues = clip_sync.fetch_transcript_api_cues(video_url) or []
    except Exception as e:
        log(f"youtube-transcript-api failed: {e}")
        cues = []
    if len(cues) >= MIN_CUES:
        return cues
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    extra = None
    try:
        import shorts_engine as se
        extra = se.ytdlp_common_args(work)
    except Exception:
        extra = None
    try:
        sub = clip_sync.fetch_subtitles(video_url, work / "subs", extra_args=extra)
    except Exception as e:
        log(f"yt-dlp subtitle download failed: {e}")
        sub = None
    if not sub:
        return cues
    raw = Path(sub).read_text(encoding="utf-8", errors="replace")
    try:
        import v9_highlights as v9
        if Path(sub).suffix.lower() == ".vtt":
            parsed = v9.deduplicate_vtt_cues(raw)
        else:
            parsed = clip_sync.load_transcript(sub)
    except Exception:
        parsed = clip_sync.load_transcript(sub)
    return parsed or cues


def download_class_audio(
    video_url: str,
    dest: Path,
    work: Path | None = None,
    *,
    max_seconds: int = AUDIO_MAX_SECONDS,
    runner: Callable[..., subprocess.CompletedProcess] | None = None,
) -> Path:
    """Download a bounded best-audio segment, retrying android/ios/tv clients."""
    cmd_prefix = clip_sync.ytdlp_cmd()
    if not cmd_prefix:
        raise RuntimeError("yt-dlp is not installed")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    work = Path(work or dest.parent)
    work.mkdir(parents=True, exist_ok=True)
    run = runner or subprocess.run
    last_err = "audio download failed"
    section = f"*0-{max(30, int(max_seconds))}"
    for client in PLAYER_CLIENTS:
        outtmpl = str(work / f"class_audio_{client}.%(ext)s")
        cmd = [
            *cmd_prefix,
            "-f", "ba/bestaudio/bestaudio*/best",
            "--download-sections", section,
            "--no-playlist",
            *_cookie_and_client_args(work, client),
            "-o", outtmpl,
            video_url,
        ]
        try:
            proc = run(cmd, timeout=180, capture_output=True, text=True)
        except Exception as e:
            last_err = str(e)
            log(f"yt-dlp audio ({client}) failed: {e}")
            continue
        found = _first_audio_file(work, f"class_audio_{client}")
        if found:
            dest = dest.with_suffix(found.suffix.lower() or dest.suffix)
            if found.resolve() != dest.resolve():
                dest.write_bytes(found.read_bytes())
            log(f"audio download ok via player_client={client} ({dest.stat().st_size} bytes)")
            return dest
        last_err = ((proc.stderr or proc.stdout or "") if proc else "")[-400:] or last_err
        log(f"yt-dlp audio ({client}) produced no file: {last_err}")
    # Last resort: full bestaudio without section trimming, then ffmpeg cut.
    for client in PLAYER_CLIENTS:
        outtmpl = str(work / f"class_audio_full_{client}.%(ext)s")
        cmd = [
            *cmd_prefix,
            "-f", "ba/bestaudio/bestaudio*/best",
            "--no-playlist",
            *_cookie_and_client_args(work, client),
            "-o", outtmpl,
            video_url,
        ]
        try:
            proc = run(cmd, timeout=240, capture_output=True, text=True)
        except Exception as e:
            last_err = str(e)
            continue
        found = _first_audio_file(work, f"class_audio_full_{client}")
        if not found:
            last_err = ((proc.stderr or proc.stdout or "") if proc else "")[-400:] or last_err
            continue
        trimmed = _trim_audio(found, dest.with_suffix(".wav"), max_seconds)
        if trimmed:
            log(f"audio download ok via player_client={client} (trimmed to {max_seconds}s)")
            return Path(trimmed)
    raise RuntimeError(f"class audio download failed: {last_err}")


def _first_audio_file(folder: Path, stem: str) -> Path | None:
    matches = sorted(Path(folder).glob(stem + ".*"))
    audio_ext = {".m4a", ".webm", ".mp3", ".wav", ".ogg", ".opus", ".mp4", ".mkv", ".aac"}
    for path in matches:
        if path.suffix.lower() in audio_ext and path.stat().st_size > 1000:
            return path
    return None


def _trim_audio(src: Path, dest: Path, max_seconds: int) -> Path | None:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = clip_sync.ffmpeg_bin()
    try:
        proc = subprocess.run(
            [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(src), "-t", str(int(max_seconds)),
                "-vn", "-ac", "1", "-ar", "16000", str(dest.with_suffix(".wav")),
            ],
            timeout=120, capture_output=True, text=True,
        )
    except Exception:
        dest.write_bytes(src.read_bytes())
        return dest if dest.stat().st_size > 1000 else None
    wav = dest if dest.suffix.lower() == ".wav" else dest.with_suffix(".wav")
    if proc.returncode == 0 and wav.exists() and wav.stat().st_size > 1000:
        return wav
    dest.write_bytes(src.read_bytes())
    return dest if dest.stat().st_size > 1000 else None


def transcribe_audio_file(
    audio_path: Path,
    *,
    language: str | None = "en",
    model_name: str | None = None,
    whisper_cls: Any = None,
) -> list[dict[str, Any]]:
    """Transcribe audio into timestamped cues. Optional whisper_cls is for tests."""
    audio_path = Path(audio_path)
    if not audio_path.exists() or audio_path.stat().st_size < 1000:
        return []
    cls = whisper_cls
    if cls is None:
        try:
            from faster_whisper import WhisperModel as cls  # type: ignore
        except Exception as e:
            log(f"faster-whisper unavailable: {e}")
            return []
    model_name = model_name or whisper_model_name()
    model = cls(
        model_name,
        device="cpu",
        compute_type="int8",
        download_root=str(whisper_cache_dir()),
    )
    kwargs: dict[str, Any] = {"vad_filter": True, "beam_size": 1}
    if language:
        kwargs["language"] = language
    segments, _info = model.transcribe(str(audio_path), **kwargs)
    cues: list[dict[str, Any]] = []
    for seg in segments:
        text = clip_sync.clean_cue_text(str(getattr(seg, "text", "") or ""))
        if not text:
            continue
        start = float(getattr(seg, "start", 0.0) or 0.0)
        end = float(getattr(seg, "end", start + 0.4) or (start + 0.4))
        cues.append({"start": start, "end": max(end, start + 0.12), "text": text})
    return cues


def transcribe_class_audio(
    video_url: str,
    work: Path,
    *,
    download_fn: Callable[..., Path] | None = None,
    transcribe_fn: Callable[..., list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    audio_dest = work / "class_audio.m4a"
    downloader = download_fn or download_class_audio
    transcriber = transcribe_fn or transcribe_audio_file
    audio = downloader(video_url, audio_dest, work)
    cues = transcriber(Path(audio))
    return cues if len(cues) >= MIN_CUES else []


def load_class_cues(
    video_url: str,
    work: Path,
    *,
    allow_whisper: bool = True,
    allow_cache: bool = True,
    caption_fn: Callable[..., list[dict[str, Any]]] | None = None,
    whisper_fn: Callable[..., list[dict[str, Any]]] | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Return (cues, path) where path is captions | whisper | cache | ''."""
    video_id = clip_sync.video_id_from_url(video_url) or ""
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    captions = caption_fn or fetch_caption_cues
    try:
        cues = captions(video_url, work) or []
    except Exception as e:
        log(f"caption fetch failed for {video_id or video_url}: {e}")
        cues = []
    if len(cues) >= MIN_CUES:
        if video_id:
            save_cached_cues(video_id, cues)
        log(f"transcript path: captions ({video_id or video_url}, {len(cues)} cues)")
        return cues, "captions"

    if allow_whisper:
        whisper = whisper_fn or transcribe_class_audio
        try:
            cues = whisper(video_url, work / "whisper") or []
        except Exception as e:
            log(f"whisper audio fallback failed for {video_id or video_url}: {e}")
            cues = []
        if len(cues) >= MIN_CUES:
            if video_id:
                save_cached_cues(video_id, cues)
                vtt = work / "subs" / f"{video_id}.whisper.vtt"
                vtt.parent.mkdir(parents=True, exist_ok=True)
                vtt.write_text(cues_to_vtt(cues), encoding="utf-8")
            log(f"transcript path: whisper ({video_id or video_url}, {len(cues)} cues)")
            return cues, "whisper"
        if not faster_whisper_available() and whisper_fn is None:
            log("whisper audio fallback skipped: faster-whisper is not installed")

    if allow_cache and video_id:
        cached = load_cached_cues(video_id)
        if cached:
            log(f"transcript path: cache for same class {video_id} ({len(cached)} cues)")
            return cached, "cache"

    log(f"transcript path: captions and whisper failed for {video_id or video_url}")
    return [], ""


def load_class_cues_or_cached_class(
    video_url: str,
    work: Path,
    **kwargs: Any,
) -> tuple[list[dict[str, Any]], str, str]:
    """Load this class, else the latest cached class. Returns (cues, path, video_id)."""
    video_id = clip_sync.video_id_from_url(video_url) or ""
    cues, path = load_class_cues(video_url, work, **kwargs)
    if cues:
        return cues, path, video_id
    cached_id, cached = latest_cached_class()
    if cached and cached_id and cached_id != video_id:
        log(f"transcript path: older cached class {cached_id} after captions+whisper failed for {video_id}")
        return cached, "cached_class", cached_id
    return [], "", video_id
