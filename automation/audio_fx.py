#!/usr/bin/env python3
"""Procedural dark-cinematic sound design & audio mastering for Mercado 9:30 / Andrew Trades Daily.

Synthesizes 48kHz stereo WAV audio using pure Python stdlib + numpy + wave + FFmpeg:
  - Dark Cinematic Tension Bed: deep warm D-minor / C-minor harmonic sub-bass drone
    + subtle muted 92 BPM pulse, low-pass filtered so it never competes with male vocals (150Hz-4kHz).
  - Event-Synced SFX:
      * whoosh (~180ms, -16 dB): filtered stereo air sweep on B-roll / scene transitions
      * sub_drop (~320ms, -12 dB): deep cinematic impact on liquidity sweep candle pierce
      * confirm_chime (~240ms, -15 dB): crisp glass/metallic harmonic chime on reclaim close & CTA reveal
      * riser (~550ms, -16 dB): subtle dark tension swell on cold open
  - Master mix with voice-forward clarity, gentle CTA music swell (zero dead silence),
    and broadcast loudness normalization (-14 LUFS, -1.5 dBTP).
"""
from __future__ import annotations

import math
import subprocess
import wave
from pathlib import Path
from typing import Iterable

import numpy as np

SR = 48000

# Default target levels (dBFS relative to full-scale narration)
BED_GAIN_DB_DEFAULT = -22.0
SFX_DEFAULT_GAIN_DB: dict[str, float] = {
    "whoosh": -16.0,
    "sub_drop": -12.0,
    "thump": -12.0,
    "confirm_chime": -15.0,
    "riser": -16.0,
}

# Harmonic roots for dark minor cinematic beds (Hz)
_KEY_ROOTS: dict[str, float] = {
    "Dm": 36.708,  # D1
    "Cm": 32.703,  # C1
}


def _db_to_linear(db: float) -> float:
    return float(10.0 ** (db / 20.0))


def _write_stereo_wav(stereo: np.ndarray, out_wav: Path, sr: int = SR) -> Path:
    """Write float32/float64 stereo array of shape (N, 2) in [-1, 1] to 16-bit PCM WAV."""
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(stereo, -0.999, 0.999)
    pcm = (clipped * 32767.0).astype("<i2")
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return out_wav


def _fft_lowpass_stereo(stereo: np.ndarray, cutoff_hz: float, sr: int = SR, order: int = 4) -> np.ndarray:
    """Smooth zero-phase Butterworth-magnitude low-pass filter via rFFT (fast, clean, numpy-only)."""
    n = stereo.shape[0]
    if n <= 4:
        return stereo
    freqs = np.fft.rfftfreq(n, d=1.0 / sr)
    ratio = freqs / max(10.0, float(cutoff_hz))
    gain = 1.0 / np.sqrt(1.0 + np.power(ratio, 2 * order))
    out = np.empty_like(stereo, dtype=np.float64)
    for ch in range(2):
        spec = np.fft.rfft(stereo[:, ch])
        out[:, ch] = np.fft.irfft(spec * gain, n=n)
    return out


def _fft_bandpass_stereo(
    stereo: np.ndarray,
    low_hz: float,
    high_hz: float,
    sr: int = SR,
    order: int = 3,
) -> np.ndarray:
    """Zero-phase band-pass filter via rFFT."""
    n = stereo.shape[0]
    if n <= 4:
        return stereo
    freqs = np.fft.rfftfreq(n, d=1.0 / sr)
    lp = 1.0 / np.sqrt(1.0 + np.power(freqs / max(20.0, float(high_hz)), 2 * order))
    hp = 1.0 / np.sqrt(1.0 + np.power(max(10.0, float(low_hz)) / np.maximum(freqs, 1e-3), 2 * order))
    hp[0] = 0.0
    gain = lp * hp
    out = np.empty_like(stereo, dtype=np.float64)
    for ch in range(2):
        spec = np.fft.rfft(stereo[:, ch])
        out[:, ch] = np.fft.irfft(spec * gain, n=n)
    return out


def synthesize_cinematic_bed_array(
    duration: float,
    *,
    sr: int = SR,
    bpm: float = 92.0,
    key: str = "Dm",
    cta_start_s: float | None = None,
    fade_in_s: float = 0.35,
    fade_out_s: float = 0.85,
    seed: int = 42,
) -> np.ndarray:
    """Synthesize a dark cinematic tension bed (48kHz stereo float64 normalized to ~0.78 peak).

    Composed of:
      1. Warm sub-bass root + fifth + minor-third harmonic drone (detuned stereo width)
      2. Ultra-subtle muted dark 92 BPM rhythmic pulse (sub-180Hz)
      3. Gentle low-pass filtering (<245Hz) so male vocals (150Hz-4kHz) stay 100% clear
      4. Optional closing CTA swell (+4.2 dB) so the ending resolves musically with zero dead silence
    """
    dur = max(0.2, float(duration))
    n = max(16, int(round(dur * sr)))
    t = np.arange(n, dtype=np.float64) / float(sr)

    f0 = _KEY_ROOTS.get(key, _KEY_ROOTS["Dm"])
    lfo_slow = 0.5 + 0.5 * np.sin(2.0 * math.pi * 0.11 * t + 0.4)
    lfo_breath = 0.82 + 0.18 * np.sin(2.0 * math.pi * 0.23 * t + 1.1)

    # Sub foundation (mono-centered for phone/studio speaker translation)
    sub = 0.52 * np.sin(2.0 * math.pi * f0 * t) + 0.32 * np.sin(2.0 * math.pi * (f0 * 2.0) * t)

    # Stereo dark pad harmonics
    pad_l = (
        0.24 * np.sin(2.0 * math.pi * (f0 * 1.498) * t + 0.15)
        + 0.16 * np.sin(2.0 * math.pi * (f0 * 2.378) * t + 0.5) * (0.7 + 0.3 * lfo_slow)
        + 0.12 * np.sin(2.0 * math.pi * (f0 * 2.996) * t) * lfo_breath
        + 0.08 * np.sin(2.0 * math.pi * (f0 * 4.004) * t + 0.8) * lfo_slow
    )
    pad_r = (
        0.24 * np.sin(2.0 * math.pi * (f0 * 1.502) * t + 0.35)
        + 0.16 * np.sin(2.0 * math.pi * (f0 * 2.382) * t + 0.9) * (0.7 + 0.3 * (1.0 - lfo_slow))
        + 0.12 * np.sin(2.0 * math.pi * (f0 * 3.004) * t + 0.2) * lfo_breath
        + 0.08 * np.sin(2.0 * math.pi * (f0 * 3.996) * t + 1.4) * (1.0 - lfo_slow)
    )

    # Subtle muted dark pulse at 92 BPM (soft sub throb on quarter beats, gentler accent on downbeats)
    beat_sec = 60.0 / max(40.0, float(bpm))
    beat_phase = np.mod(t, beat_sec)
    beat_idx = np.floor(t / beat_sec).astype(np.int64)
    accent = np.where((beat_idx % 4) == 0, 1.0, 0.55)
    pulse_env = np.exp(-beat_phase * 11.5) * (1.0 - np.exp(-beat_phase * 180.0)) * accent
    pulse_freq = f0 * 2.0 + 38.0 * np.exp(-beat_phase * 28.0)
    pulse = 0.28 * pulse_env * np.sin(2.0 * math.pi * pulse_freq * beat_phase)

    # Ultra-subtle warm analog room texture (heavily low-passed noise)
    rng = np.random.default_rng(seed)
    air = rng.normal(0.0, 0.015, size=(n, 2))

    stereo = np.column_stack([sub + pad_l + pulse, sub + pad_r + pulse]) + air

    # Keep bed strictly warm and below vocal presence band (150Hz-4kHz)
    stereo = _fft_lowpass_stereo(stereo, cutoff_hz=245.0, sr=sr, order=4)

    # Gentle closing swell during CTA tail so the ending feels rich and never silent
    if cta_start_s is not None and 0.0 <= cta_start_s < dur:
        swell_ramp = np.clip((t - cta_start_s) / 0.55, 0.0, 1.0)
        smooth = swell_ramp * swell_ramp * (3.0 - 2.0 * swell_ramp)
        stereo *= (1.0 + 0.62 * smooth)[:, None]

    # Clean fade-in and fade-out
    fi_n = min(n // 3, int(round(max(0.01, fade_in_s) * sr)))
    fo_n = min(n // 2, int(round(max(0.01, fade_out_s) * sr)))
    if fi_n > 1:
        fi = 0.5 * (1.0 - np.cos(np.linspace(0.0, math.pi, fi_n)))
        stereo[:fi_n] *= fi[:, None]
    if fo_n > 1:
        fo = 0.5 * (1.0 + np.cos(np.linspace(0.0, math.pi, fo_n)))
        stereo[-fo_n:] *= fo[:, None]

    peak = float(np.max(np.abs(stereo))) if stereo.size else 1.0
    if peak > 1e-6:
        stereo = stereo * (0.78 / peak)
    return stereo


def generate_cinematic_bed(
    duration: float,
    out_wav: Path,
    *,
    sr: int = SR,
    bpm: float = 92.0,
    key: str = "Dm",
    cta_start_s: float | None = None,
    fade_in_s: float = 0.35,
    fade_out_s: float = 0.85,
    seed: int = 42,
) -> Path:
    """Render dark cinematic tension bed to a 48kHz stereo WAV file."""
    stereo = synthesize_cinematic_bed_array(
        duration,
        sr=sr,
        bpm=bpm,
        key=key,
        cta_start_s=cta_start_s,
        fade_in_s=fade_in_s,
        fade_out_s=fade_out_s,
        seed=seed,
    )
    return _write_stereo_wav(stereo, out_wav, sr=sr)


def synthesize_sfx_array(kind: str, *, duration: float | None = None, sr: int = SR) -> np.ndarray:
    """Synthesize a crisp 48kHz stereo cinema SFX sample array in [-1, 1]."""
    k = kind.strip().lower()
    rng = np.random.default_rng(101 if k == "whoosh" else (202 if k in ("sub_drop", "thump") else 303))

    if k == "whoosh":
        dur = float(duration) if duration is not None else 0.19
        n = max(16, int(round(dur * sr)))
        p = np.linspace(0.0, 1.0, n, dtype=np.float64)
        env = np.power(np.sin(math.pi * p), 1.55)
        noise = rng.normal(0.0, 1.0, size=(n, 2))
        filtered = _fft_bandpass_stereo(noise, low_hz=320.0, high_hz=3400.0, sr=sr, order=3)
        pan_l = np.cos(0.5 * math.pi * (0.25 + 0.5 * p))
        pan_r = np.sin(0.5 * math.pi * (0.25 + 0.5 * p))
        stereo = np.column_stack([filtered[:, 0] * pan_l, filtered[:, 1] * pan_r]) * env[:, None]

    elif k in ("sub_drop", "thump"):
        dur = float(duration) if duration is not None else 0.34
        n = max(16, int(round(dur * sr)))
        t = np.arange(n, dtype=np.float64) / float(sr)
        phase = 2.0 * math.pi * (34.0 * t + 71.0 * 0.085 * (1.0 - np.exp(-t / 0.085)))
        env = (1.0 - np.exp(-t / 0.004)) * np.exp(-t / 0.125)
        body = np.sin(phase) * env
        punch = 0.25 * np.sin(2.0 * phase) * np.exp(-t / 0.045)
        click = rng.normal(0.0, 0.18, size=(n, 2)) * np.exp(-t / 0.012)[:, None]
        click = _fft_lowpass_stereo(click, cutoff_hz=900.0, sr=sr, order=2)
        mono = body + punch
        stereo = np.column_stack([mono, mono]) + click

    elif k == "confirm_chime":
        dur = float(duration) if duration is not None else 0.26
        n = max(16, int(round(dur * sr)))
        t = np.arange(n, dtype=np.float64) / float(sr)
        attack = 1.0 - np.exp(-t / 0.003)
        h1 = 0.48 * np.sin(2.0 * math.pi * 587.33 * t) * np.exp(-t / 0.11)
        h2 = 0.34 * np.sin(2.0 * math.pi * 880.00 * t + 0.2) * np.exp(-t / 0.095)
        h3 = 0.22 * np.sin(2.0 * math.pi * 1174.66 * t + 0.4) * np.exp(-t / 0.075)
        h4_l = 0.12 * np.sin(2.0 * math.pi * 1760.00 * t) * np.exp(-t / 0.055)
        h4_r = 0.12 * np.sin(2.0 * math.pi * 1764.50 * t + 0.5) * np.exp(-t / 0.055)
        stereo = np.column_stack([h1 + h2 + h3 + h4_l, h1 + h2 + h3 + h4_r]) * attack[:, None]

    else:  # riser
        dur = float(duration) if duration is not None else 0.55
        n = max(16, int(round(dur * sr)))
        t = np.arange(n, dtype=np.float64) / float(sr)
        p = t / max(1e-6, dur)
        env = np.power(p, 1.7) * np.clip((1.0 - p) * 14.0, 0.0, 1.0)
        phase = 2.0 * math.pi * (95.0 * t + 210.0 * (p ** 3) * dur / 3.0)
        tone = 0.55 * np.sin(phase)
        air = _fft_bandpass_stereo(rng.normal(0.0, 0.35, size=(n, 2)), 250.0, 2200.0, sr=sr, order=2)
        stereo = (np.column_stack([tone, tone]) + air) * env[:, None]

    peak = float(np.max(np.abs(stereo))) if stereo.size else 1.0
    if peak > 1e-6:
        stereo = stereo * (0.90 / peak)
    return stereo


def generate_cinema_sfx(
    kind: str,
    out_wav: Path,
    *,
    duration: float | None = None,
    sr: int = SR,
) -> Path:
    """Synthesize a single cinema SFX clip to a 48kHz stereo WAV file."""
    stereo = synthesize_sfx_array(kind, duration=duration, sr=sr)
    return _write_stereo_wav(stereo, out_wav, sr=sr)


def build_sfx_track(
    duration: float,
    events: Iterable[tuple[float, str, float | None]],
    out_wav: Path,
    *,
    sr: int = SR,
) -> Path:
    """Render all event-synced SFX into one sample-accurate 48kHz stereo WAV track.

    Each event is (time_s, kind, gain_db) where gain_db=None uses the cinema default
    for that SFX kind (whoosh: -16 dB, sub_drop: -12 dB, confirm_chime: -15 dB).
    """
    dur = max(0.2, float(duration))
    n_total = max(16, int(round(dur * sr)))
    canvas = np.zeros((n_total, 2), dtype=np.float64)
    cache: dict[str, np.ndarray] = {}

    for ev in events:
        t_s = float(ev[0])
        kind = str(ev[1]).strip().lower()
        gain_db = float(ev[2]) if (len(ev) > 2 and ev[2] is not None) else SFX_DEFAULT_GAIN_DB.get(kind, -15.0)
        if t_s < 0.0 or t_s >= dur - 0.02:
            continue
        if kind not in cache:
            cache[kind] = synthesize_sfx_array(kind, sr=sr)
        sample = cache[kind]
        start_idx = int(round(t_s * sr))
        end_idx = min(n_total, start_idx + sample.shape[0])
        copy_n = end_idx - start_idx
        if copy_n > 0:
            canvas[start_idx:end_idx] += sample[:copy_n] * _db_to_linear(gain_db)

    if float(np.max(np.abs(canvas))) > 0.95:
        canvas = np.tanh(canvas)
    return _write_stereo_wav(canvas, out_wav, sr=sr)


def generate_cta_audio_tail(
    duration: float,
    out_wav: Path,
    *,
    bed_offset_s: float = 0.0,
    bed_gain_db: float = -18.5,
    chime_gain_db: float = -15.0,
    sr: int = SR,
    bpm: float = 92.0,
    key: str = "Dm",
    seed: int = 42,
) -> Path:
    """Render seamless closing CTA audio (music bed swell + crisp confirm chime, zero dead silence)."""
    dur = max(0.3, float(duration))
    total_dur = max(dur, float(bed_offset_s) + dur)
    full_bed = synthesize_cinematic_bed_array(
        total_dur,
        sr=sr,
        bpm=bpm,
        key=key,
        cta_start_s=max(0.0, float(bed_offset_s) - 0.25),
        fade_in_s=0.15,
        fade_out_s=min(0.85, dur * 0.38),
        seed=seed,
    )
    start_idx = max(0, int(round(float(bed_offset_s) * sr)))
    n_out = max(16, int(round(dur * sr)))
    tail = np.zeros((n_out, 2), dtype=np.float64)
    avail = min(n_out, full_bed.shape[0] - start_idx)
    if avail > 0:
        tail[:avail] = full_bed[start_idx:start_idx + avail] * _db_to_linear(bed_gain_db)

    chime = synthesize_sfx_array("confirm_chime", sr=sr) * _db_to_linear(chime_gain_db)
    c_start = min(max(0, int(round(0.06 * sr))), max(0, n_out - 1))
    c_end = min(n_out, c_start + chime.shape[0])
    if c_end > c_start:
        tail[c_start:c_end] += chime[: c_end - c_start]

    return _write_stereo_wav(tail, out_wav, sr=sr)


def mix_cinema_master(
    voice_audio: Path,
    duration: float,
    out_wav: Path,
    *,
    sfx_events: Iterable[tuple[float, str, float | None]] | None = None,
    bed_gain_db: float = BED_GAIN_DB_DEFAULT,
    cta_start_s: float | None = None,
    bpm: float = 92.0,
    key: str = "Dm",
    seed: int = 42,
    sr: int = SR,
) -> Path:
    """Mix narration + dark cinematic bed + event-synced SFX into a broadcast-ready 48kHz stereo WAV."""
    dur = max(0.3, float(duration))
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    work_dir = out_wav.parent

    bed_wav = generate_cinematic_bed(
        dur,
        work_dir / f"{out_wav.stem}_bed.wav",
        sr=sr,
        bpm=bpm,
        key=key,
        cta_start_s=cta_start_s,
        fade_in_s=0.30,
        fade_out_s=0.25 if cta_start_s is None else 0.75,
        seed=seed,
    )
    sfx_list = list(sfx_events or [])
    sfx_wav = build_sfx_track(dur, sfx_list, work_dir / f"{out_wav.stem}_sfx.wav", sr=sr)

    bed_vol = _db_to_linear(bed_gain_db)
    fc = (
        f"[0:a]aformat=sample_fmts=fltp:sample_rates={sr}:channel_layouts=stereo,"
        f"apad=whole_dur={dur:.3f},atrim=0:{dur:.3f},"
        f"highpass=f=80,equalizer=f=2800:t=q:w=1.2:g=1.8,"
        f"loudnorm=I=-14:TP=-1.5:LRA=9[vo];"
        f"[1:a]aformat=sample_fmts=fltp:sample_rates={sr}:channel_layouts=stereo,"
        f"atrim=0:{dur:.3f},volume={bed_vol:.4f}[bed];"
        f"[2:a]aformat=sample_fmts=fltp:sample_rates={sr}:channel_layouts=stereo,"
        f"atrim=0:{dur:.3f}[sfx];"
        f"[vo][bed][sfx]amix=inputs=3:duration=first:normalize=0:dropout_transition=0,"
        f"alimiter=limit=0.92:attack=3:release=40[a]"
    )
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", str(voice_audio),
            "-i", str(bed_wav),
            "-i", str(sfx_wav),
            "-t", f"{dur:.3f}",
            "-filter_complex", fc,
            "-map", "[a]",
            "-ar", str(sr), "-ac", "2",
            str(out_wav),
        ],
        check=True,
        capture_output=True,
    )
    return out_wav
