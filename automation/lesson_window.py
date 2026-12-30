"""Start Coach Zuri segments at the lesson, on a sentence boundary derived from word timestamps."""
from __future__ import annotations

import copy
import difflib
import re
import subprocess
from pathlib import Path
from typing import Any


def _norm(word: Any) -> str:
    return re.sub(r"[^a-z0-9áéíóúñü%']+", "", str(word or "").lower().replace("’", "'"))


def _tokens(text: str) -> list[str]:
    return [n for n in (_norm(w) for w in str(text).split()) if n]


def _is_boundary(words: list[dict[str, Any]], i: int) -> bool:
    if i <= 0:
        return True
    prev = words[i - 1]
    raw = str(prev.get("word") or "").strip().rstrip('"”’)]')
    gap = float(words[i]["start"]) - float(prev["end"])
    return raw.endswith((".", "?", "!", ",", ";", ":")) or gap >= 0.30


def _match_anchor(words: list[dict[str, Any]], anchor: str, expected: float | None) -> int | None:
    target = _tokens(anchor)
    if not target or not words:
        return None
    spoken = [_norm(w.get("word")) for w in words]
    best: tuple[float, int] | None = None
    for i in range(len(spoken)):
        window = spoken[i:i + len(target)]
        if not window:
            continue
        ratio = difflib.SequenceMatcher(None, target, window, autojunk=False).ratio()
        first = spoken[i] == target[0]
        if not first:
            # Whisper may split or drop a word; require a close first token.
            if difflib.SequenceMatcher(None, spoken[i], target[0]).ratio() < 0.7:
                continue
        if ratio < 0.55:
            continue
        t = float(words[i]["start"])
        distance = abs(t - expected) if expected is not None else max(0.0, t)
        if expected is not None and distance > 3.5:
            continue
        score = ratio - distance * 0.12 + (0.08 if _is_boundary(words, i) else 0.0)
        if best is None or score > best[0]:
            best = (score, i)
    return best[1] if best else None


def detect_lesson_index(words: list[dict[str, Any]]) -> int:
    """Skip leading hesitation and greetings when a clip has no curated lesson marker."""
    if not words:
        return 0
    toks = [_norm(w.get("word")) for w in words]
    phrases = [
        ("uh",), ("um",), ("umm",), ("er",), ("yeah",),
        ("all", "right", "guys"), ("alright", "guys"),
        ("all", "right"), ("alright",), ("okay", "guys"), ("ok", "guys"),
    ]
    i = 0
    while i < len(toks) - 1:
        for p in phrases:
            if tuple(toks[i:i + len(p)]) == p and i + len(p) < len(toks):
                i += len(p)
                break
        else:
            break
    return i


def resolve_lesson_cut(
    clip: dict[str, Any],
    words: list[dict[str, Any]],
    *,
    auto_detect: bool = True,
) -> dict[str, Any]:
    """Return the cut offset relative to the original window and the lesson word time."""
    curated = clip.get("lesson_start_s")
    expected = float(curated) if curated is not None else None
    anchor = str(clip.get("lesson_anchor") or "")
    idx: int | None = None
    if words:
        if expected is not None:
            if anchor:
                idx = _match_anchor(words, anchor, expected)
            if idx is None:
                idx = min(range(len(words)), key=lambda i: abs(float(words[i]["start"]) - expected))
                if abs(float(words[idx]["start"]) - expected) > 1.5:
                    idx = None
        elif auto_detect:
            detected = detect_lesson_index(words)
            if detected > 0:
                idx = detected

    if idx is not None:
        word_start = float(words[idx]["start"])
        prev_end = float(words[idx - 1]["end"]) if idx > 0 else 0.0
        # Prefer a sentence boundary. Curated anchors are sentence starts; if Whisper
        # merged punctuation, retain the curated anchor rather than reintroducing filler.
        if expected is None and not _is_boundary(words, idx):
            j = idx
            while j > 0 and not _is_boundary(words, j) and word_start - float(words[j - 1]["start"]) <= 0.6:
                j -= 1
            idx = j
            word_start = float(words[idx]["start"])
            prev_end = float(words[idx - 1]["end"]) if idx > 0 else 0.0
    elif expected is not None:
        word_start = expected
        prev_end = 0.0
    else:
        return {"cut": 0.0, "lesson": 0.0}

    cut = max(0.0, word_start - 0.12)
    if idx is not None and idx > 0:
        if prev_end <= word_start:
            cut = max(cut, min(word_start, prev_end + 0.01))
    if expected is not None:
        # Preserve the verified beginning when runtime transcription drifts.
        if expected <= 0:
            return {"cut": 0.0, "lesson": 0.0}
        cut = min(cut, max(0.0, expected - 0.10))
        cut = max(cut, max(0.0, expected - 0.35))
    # Tiny leads are not worth re-cutting and can clip the first phoneme.
    if cut < 0.20:
        cut = 0.0
    cut = round(cut, 3)
    return {"cut": cut, "lesson": round(word_start, 3)}


def shift_cues(cues: list[Any], cut: float) -> list[list[Any]]:
    out: list[list[Any]] = []
    for cue in cues or []:
        s, e = float(cue[0]), float(cue[1])
        if e <= cut + 0.05:
            continue
        item = list(cue)
        item[0] = round(max(0.0, s - cut), 3)
        item[1] = round(e - cut, 3)
        out.append(item)
    return out


def shift_speech(speech: dict[str, Any], cut: float) -> dict[str, Any]:
    out = dict(speech)
    words: list[dict[str, Any]] = []
    for w in speech.get("words") or []:
        s, e = float(w["start"]), float(w["end"])
        if s < cut - 0.04:
            continue
        item = dict(w)
        item["start"] = round(max(0.0, s - cut), 3)
        item["end"] = round(max(0.0, e - cut), 3)
        words.append(item)
    out["words"] = words
    if float(speech.get("available") or 0) > 0:
        out["available"] = max(0.0, float(speech["available"]) - cut)
    return out


def shift_clip(clip: dict[str, Any], cut: float) -> dict[str, Any]:
    out = copy.deepcopy(clip)
    out["start_s"] = round(float(clip["start_s"]) + cut, 3)
    out["cues_en"] = shift_cues(list(clip.get("cues_en") or []), cut)
    out["cues_es"] = shift_cues(list(clip.get("cues_es") or []), cut)
    if clip.get("lesson_start_s") is not None:
        out["lesson_start_s"] = round(max(0.0, float(clip["lesson_start_s"]) - cut), 3)
    for key in ("lesson_end_s", "lesson_speech_end_s"):
        if clip.get(key) is not None:
            out[key] = round(float(clip[key]) - cut, 3)
    return out


def verified_end_boundary(
    clip: dict[str, Any],
    words: list[dict[str, Any]],
    *,
    min_dur_s: float,
    max_dur_s: float,
) -> dict[str, Any] | None:
    """Use a manually verified complete-sentence ending when it fits the render budget."""
    if clip.get("lesson_end_s") is None:
        return None
    cut = round(float(clip["lesson_end_s"]), 3)
    word_end = round(float(clip.get("lesson_speech_end_s", cut)), 3)
    if cut > max_dur_s:
        # Container durations can differ by a few milliseconds.
        if cut - max_dur_s <= 0.08 and max_dur_s >= word_end:
            cut = round(max_dur_s, 3)
        else:
            return None
    if cut < min_dur_s or word_end > cut + 0.001:
        return None
    before = [str(w["word"]) for w in words if float(w["end"]) <= cut + 0.001]
    after = [float(w["start"]) for w in words if float(w["start"]) >= cut]
    return {
        "cut": cut,
        "word_end": word_end,
        "next_word_start": after[0] if after else None,
        "tail": round(cut - word_end, 3),
        "sentence_end": " ".join(before[-12:]),
        "evidence": "verified_lesson_end",
    }


def trim_media(
    video: Path,
    audio: Path,
    video_start: float,
    audio_start: float,
    cut: float,
    work: Path,
    probe,
) -> tuple[Path, Path]:
    """Create frame-accurate trimmed media so video, original audio and captions share one start."""
    def effective(path: Path, start: float) -> float:
        info = probe(path)
        return start if float(info.get("duration") or 0) > start + 3.0 and start > 0 else 0.0

    def make(path: Path, start: float, dest: Path, with_video: bool) -> Path:
        cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{start + cut:.3f}", "-i", str(path), "-t", "46.0"]
        if with_video:
            cmd += ["-map", "0:v:0", "-map", "0:a:0?", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
        else:
            cmd += ["-map", "0:a:0", "-vn"]
        cmd += ["-c:a", "aac", "-b:a", "160k", str(dest)]
        subprocess.run(cmd, check=True, capture_output=True, timeout=180)
        return dest

    vs = effective(video, video_start)
    aus = effective(audio, audio_start)
    new_v = make(video, vs, work / "lesson_trimmed.mp4", True)
    if Path(video) == Path(audio) and abs(vs - aus) < 0.001:
        return new_v, new_v
    new_a = make(audio, aus, work / "lesson_trimmed_audio.mp4", False)
    return new_v, new_a


def split_caption_cues(cues: list[tuple[float, float, str, int]], max_words: int = 8) -> list[tuple[float, float, str, int]]:
    """Display shorter readable caption chunks without changing any words."""
    out: list[tuple[float, float, str, int]] = []
    for s, e, text, hl in cues:
        words = str(text).split()
        if len(words) <= max_words or e <= s:
            out.append((s, e, text, hl))
            continue
        count = (len(words) + max_words - 1) // max_words
        size = (len(words) + count - 1) // count
        pos = 0
        for j in range(0, len(words), size):
            part = words[j:j + size]
            a = s + (e - s) * pos / len(words)
            pos += len(part)
            b = e if pos >= len(words) else s + (e - s) * pos / len(words)
            out.append((round(a, 3), round(b, 3), " ".join(part), 0))
    return out
