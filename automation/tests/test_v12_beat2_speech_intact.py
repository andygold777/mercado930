"""Regression: Beat 2 "En la sesión en vivo de hoy, ..." must never lose internal speech.

Checks the TTS pause-compression / tail-trim pipeline (shorts_engine.tts_trimmed) and the
v12 beat tail-tightener against the edge-tts WordBoundary times: every spoken word of the
Beat 2 sentence must survive in the processed WAV, in order, with its full duration."""
from __future__ import annotations

import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import shorts_engine as se  # noqa: E402
import v9_renderer as vr  # noqa: E402
import v12_mrbeast_cut as v12  # noqa: E402
import win_rate_extractor as wre  # noqa: E402

FIX = HERE / "fixtures" / "win_rate"
PART_A_TODAY = (
    "En la sesión en vivo de hoy, Coach Zuri reportó un récord de 92,7 por ciento con tres filtros. "
    "Primero: empareja S P X con Nas cien o U S treinta, A T M o V G."
)
TARGET = ["en", "la", "sesión", "en", "vivo", "de", "hoy"]


def _norm(w: str) -> str:
    return "".join(ch for ch in w.lower() if ch.isalnum() or ch in "áéíóúñ")


def _mono(path: Path, sr: int = 16000) -> np.ndarray:
    raw = subprocess.run(
        [se.ffmpeg_bin(), "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
        capture_output=True, check=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.float32)


def _rms_db(x: np.ndarray) -> float:
    return float(20 * np.log10(np.sqrt(np.mean(x.astype(np.float64) ** 2)) + 1e-9)) if len(x) else -180.0


def _speech_threshold_db(x: np.ndarray) -> float:
    """Midpoint between the noise floor and the speech level of this clip."""
    win = 320
    frames = np.array([_rms_db(x[i:i + win]) for i in range(0, max(1, len(x) - win), win)])
    return (float(np.percentile(frames, 10)) + float(np.percentile(frames, 95))) / 2.0


def _synthetic_tts(words: list[tuple[float, float, str]], total: float, sr: int = 24000):
    """Fake edge-tts output: 180 Hz voiced tone per word, silence elsewhere, with the
    real WordBoundary layout of the Beat 2 sentence (incl. the comma pause after 'hoy,')."""
    async def fake(text, voice, rate, mp3):
        t = np.arange(int(total * sr)) / sr
        sig = np.zeros_like(t)
        for s, e, _w in words:
            idx = (t >= s) & (t < e)
            sig[idx] = 0.35 * np.sin(2 * np.pi * 180 * t[idx]) * (0.7 + 0.3 * np.sin(2 * np.pi * 5 * t[idx]))
        pcm = (np.clip(sig, -1, 1) * 32767).astype(np.int16)
        wav = Path(str(mp3) + ".src.wav")
        with wave.open(str(wav), "wb") as fh:
            fh.setnchannels(1); fh.setsampwidth(2); fh.setframerate(sr); fh.writeframes(pcm.tobytes())
        subprocess.run([se.ffmpeg_bin(), "-y", "-v", "error", "-i", str(wav), str(mp3)], check=True)
        return list(words)
    return fake


# Real edge-tts WordBoundary times (es-MX-JorgeNeural +14%) for PART_A_TODAY, lead silence included.
RAW_WORDS = [
    (0.094, 0.258, "En"), (0.269, 0.335, "la"), (0.346, 0.675, "sesión"), (0.686, 0.796, "en"),
    (0.807, 1.037, "vivo"), (1.048, 1.146, "de"), (1.157, 1.399, "hoy"), (1.662, 1.859, "Coach"),
    (1.870, 2.155, "Zuri"), (2.166, 2.561, "reportó"), (2.572, 2.703, "un"), (2.714, 3.043, "récord"),
    (3.054, 3.120, "de"), (3.131, 4.359, "92,7"), (4.370, 4.535, "por"), (4.546, 4.864, "ciento"),
    (4.875, 5.039, "con"), (5.050, 5.258, "tres"), (5.269, 5.807, "filtros"), (6.557, 6.952, "Primero"),
    (7.182, 7.654, "empareja"), (10.636, 10.910, "ge"),
]


def _assert_words_audible(wav: Path, words, label: str) -> None:
    x = _mono(wav)
    thr = _speech_threshold_db(x)
    dur = len(x) / 16000
    prev_end = -1.0
    for s, e, w in words:
        assert e <= dur + 0.03, f"{label}: word {w!r} ends at {e:.3f}s beyond audio {dur:.3f}s"
        assert s >= prev_end - 0.02, f"{label}: word {w!r} out of order"
        prev_end = e
        seg = x[int((s + 0.01) * 16000):int(max(s + 0.02, e - 0.01) * 16000)]
        lvl = _rms_db(seg)
        assert lvl > thr, f"{label}: word {w!r} at {s:.2f}-{e:.2f}s is silent ({lvl:.1f} dB <= {thr:.1f} dB)"


def test_today_beat2_script_contains_full_session_phrase() -> None:
    wr = wre.extract_win_rate(FIX / "Or3PKqruydQ.excerpt.vtt", source_video_id="Or3PKqruydQ")
    script = v12.build_v12_mrbeast_script(wr, is_todays_session=True)
    assert script["part_a"].startswith("En la sesión en vivo de hoy, Coach Zuri reportó")


def test_tts_pause_compression_keeps_every_beat2_word(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(se, "tts_words", _synthetic_tts(RAW_WORDS, 11.688))
    mp3, wav = tmp_path / "part_a.mp3", tmp_path / "part_a.wav"
    _dur, words = se.tts_trimmed(se.sanitize_spanish_tts(PART_A_TODAY), "es-MX-JorgeNeural", "+14%", mp3, wav)
    got = [_norm(w) for _s, _e, w in words]
    assert got[: len(TARGET)] == TARGET, got
    tight, _ = vr._tighten_beat_wav(wav, words, tmp_path / "part_a_tight.wav", pad_tail=0.06)
    _assert_words_audible(tight, words, "synthetic beat 2")
    # Internal word durations are preserved (no syllable eaten by pause compression).
    for (rs, re_, rw), (ps, pe, pw) in zip(RAW_WORDS, words):
        assert abs((pe - ps) - (re_ - rs)) < 0.03, f"{rw!r} duration changed"


def test_tts_does_not_cut_quiet_internal_syllable(tmp_path: Path, monkeypatch) -> None:
    """A soft word between louder words (e.g. unstressed 'de') must not be treated as a pause."""
    words = list(RAW_WORDS)
    base = _synthetic_tts(words, 11.688)

    async def quiet_de(text, voice, rate, mp3):
        out = await base(text, voice, rate, mp3)
        src = Path(str(mp3) + ".src.wav")
        with wave.open(str(src), "rb") as fh:
            p = fh.getparams(); pcm = np.frombuffer(fh.readframes(fh.getnframes()), np.int16).astype(np.float64)
        sr = p.framerate
        a, b = int(1.048 * sr), int(1.146 * sr)
        pcm[a:b] *= 0.06  # ~-24 dB, still speech, below nothing that is silence
        with wave.open(str(src), "wb") as fh:
            fh.setparams(p); fh.writeframes(pcm.astype(np.int16).tobytes())
        subprocess.run([se.ffmpeg_bin(), "-y", "-v", "error", "-i", str(src), str(mp3)], check=True)
        return out

    monkeypatch.setattr(se, "tts_words", quiet_de)
    mp3, wav = tmp_path / "q.mp3", tmp_path / "q.wav"
    _d, out_words = se.tts_trimmed(PART_A_TODAY, "es-MX-JorgeNeural", "+14%", mp3, wav)
    x = _mono(wav)
    s, e, _ = [(s, e, w) for s, e, w in out_words if _norm(w) == "de"][0]
    # Compare 'de' to its neighbours: it is quieter by design, but must still be present
    # (well above digital silence) and keep its slot between 'vivo' and 'hoy'.
    lvl = _rms_db(x[int(s * 16000):int(e * 16000)])
    assert lvl > -60.0, f"quiet 'de' was removed ({lvl:.1f} dB)"
    vivo = [(s, e) for s, e, w in out_words if _norm(w) == "vivo"][0]
    hoy = [(s, e) for s, e, w in out_words if _norm(w) == "hoy"][0]
    assert vivo[1] <= s + 0.02 and e <= hoy[0] + 0.02


