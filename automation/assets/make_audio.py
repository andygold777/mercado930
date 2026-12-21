#!/usr/bin/env python3
"""Synthesize 100% original, copyright-free audio assets (no samples):
  bg_beat.wav   - 60 s seamless-loop dark-cinematic minimal beat, 96 BPM, A minor, 48 kHz stereo
  whoosh.wav    - 0.35 s soft filtered-noise swoosh, 48 kHz stereo
  pop.wav       - 0.12 s crisp pitched wood/pop UI transient, 48 kHz stereo
  riser.wav     - 0.45 s subtle filtered-noise + sub swell, 48 kHz stereo
  bass_hit.wav  - 0.35 s warm cinematic sub-impact, 48 kHz stereo
Usage: python3 automation/assets/make_audio.py [--out-dir DIR]
"""
import argparse
import os
import wave
import numpy as np

SR = 48000
HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = HERE
rng = np.random.default_rng(2027)


def write_wav(path, x):
    x = np.clip(x, -1, 1)
    pcm = (x * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def fft_filter(x, lo=None, hi=None, slope_oct=2.0):
    """Zero-phase FFT filter with gentle slopes (applied to a circular/looped signal)."""
    n = len(x)
    X = np.fft.rfft(x, axis=0)
    f = np.fft.rfftfreq(n, 1 / SR)
    g = np.ones_like(f)
    if hi:  # low-pass
        g *= 1 / np.sqrt(1 + (f / hi) ** (2 * slope_oct * 2))
    if lo:  # high-pass
        ff = np.maximum(f, 1e-6)
        g *= 1 / np.sqrt(1 + (lo / ff) ** (2 * slope_oct * 2))
    return np.fft.irfft(X * (g[:, None] if X.ndim == 2 else g), n=n, axis=0)


def midi(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def beat():
    bpm = 96.0
    beat_s = 60 / bpm
    bar_s = 4 * beat_s
    bars = 24                      # 24 bars * 2.5 s = 60.0 s exactly
    T = bars * bar_s
    N = int(round(T * SR))
    t = np.arange(N) / SR
    L = np.zeros(N); R = np.zeros(N)

    # Progression: Am - F - C - G, 2 bars each (loop of 8 bars, repeated 3x)
    prog = [
        dict(bass=33, pad=[57, 60, 64, 69]),   # A1 / A3 C4 E4 A4
        dict(bass=29, pad=[57, 60, 65, 69]),   # F1 / A3 C4 F4 A4
        dict(bass=36, pad=[55, 60, 64, 67]),   # C2 / G3 C4 E4 G4
        dict(bass=31, pad=[55, 59, 62, 67]),   # G1 / G3 B3 D4 G4
    ]
    chord_len = 2 * bar_s

    def add_wrapped(buf_l, buf_r, start, sig_l, sig_r):
        idx = (np.arange(len(sig_l)) + int(round(start * SR))) % N
        np.add.at(buf_l, idx, sig_l); np.add.at(buf_r, idx, sig_r)

    n_chords = int(round(T / chord_len))
    for ci in range(n_chords):
        ch = prog[ci % 4]
        st = ci * chord_len
        # ---- warm sub bass: sine + a touch of 2nd harmonic, gentle swell per chord
        n = int(round((chord_len + 0.6) * SR)); tt = np.arange(n) / SR
        env = np.minimum(tt / 0.25, 1) * np.exp(-np.maximum(tt - chord_len, 0) / 0.25)
        env *= 0.85 + 0.15 * np.sin(2 * np.pi * tt / chord_len - np.pi / 2) ** 2
        f0 = midi(ch["bass"])
        sub = np.sin(2 * np.pi * f0 * tt) + 0.18 * np.sin(2 * np.pi * 2 * f0 * tt) + 0.05 * np.sin(2 * np.pi * 3 * f0 * tt)
        sub *= env * 0.55
        add_wrapped(L, R, st, sub, sub)
        # sidechain-like pump on the bass: handled later globally

        # ---- soft pad: detuned sines/soft saw partials, slow attack, long release
        n = int(round((chord_len + 1.8) * SR)); tt = np.arange(n) / SR
        env = np.minimum(tt / 1.2, 1) ** 1.5
        rel = np.maximum(tt - chord_len, 0)
        env *= np.exp(-rel / 0.7)
        pl = np.zeros(n); pr = np.zeros(n)
        for k, m in enumerate(ch["pad"]):
            f = midi(m)
            for det, pan in ((-0.12, -0.6), (0.0, 0.0), (0.13, 0.6)):
                fd = f * 2 ** (det / 12 * 0.5)
                ph = rng.uniform(0, 2 * np.pi)
                tone = (np.sin(2 * np.pi * fd * tt + ph) + 0.22 * np.sin(2 * np.pi * 2 * fd * tt + ph)
                        + 0.07 * np.sin(2 * np.pi * 3 * fd * tt + ph))
                # slow amplitude movement
                tone *= 1 + 0.12 * np.sin(2 * np.pi * 0.15 * tt + k)
                gl = np.sqrt((1 - pan) / 2); gr = np.sqrt((1 + pan) / 2)
                pl += tone * gl; pr += tone * gr
        pl *= env * 0.06; pr *= env * 0.06
        add_wrapped(L, R, st, pl, pr)

    pad = fft_filter(np.stack([L, R], 1), hi=1400, slope_oct=1.5)
    L, R = pad[:, 0].copy(), pad[:, 1].copy()

    # ---- subtle minimal pulse: soft rounded kick on each beat + very soft off-beat tick
    def kick():
        n = int(0.32 * SR); tt = np.arange(n) / SR
        f = 48 + 60 * np.exp(-tt / 0.035)
        ph = 2 * np.pi * np.cumsum(f) / SR
        return np.sin(ph) * np.exp(-tt / 0.11) * np.minimum(tt / 0.004, 1)

    def tick():
        n = int(0.05 * SR); tt = np.arange(n) / SR
        nz = rng.standard_normal(n) * np.exp(-tt / 0.012)
        return nz

    k = kick()
    nbeats = int(round(T / beat_s))
    pump = np.ones(N)
    for b in range(nbeats):
        st = b * beat_s
        bar_pos = b % 4
        amp = 0.30 if bar_pos in (0, 2) else 0.20
        add_wrapped(L, R, st, k * amp, k * amp)
        # pump envelope for the bass/pad (sidechain feel)
        idx = (np.arange(int(beat_s * SR)) + int(round(st * SR))) % N
        tt = np.arange(int(beat_s * SR)) / SR
        pump[idx] = 1 - 0.28 * np.exp(-tt / 0.12)
    tk = fft_filter(tick(), lo=5000, hi=11000)
    tk /= np.max(np.abs(tk))
    for b in range(nbeats):
        st = b * beat_s + beat_s / 2
        pan = 0.25 if b % 2 else -0.25
        add_wrapped(L, R, st, tk * 0.035 * (1 - pan), tk * 0.035 * (1 + pan))

    X = np.stack([L, R], 1)
    X *= pump[:, None]
    # gentle stereo widening on highs via short Haas delay (circular -> loop safe)
    d = int(0.011 * SR)
    X[:, 1] = 0.85 * X[:, 1] + 0.15 * np.roll(X[:, 0], d)
    X = fft_filter(X, lo=28, hi=12000)
    # tiny circular crossfade not needed: all events are wrapped, signal is exactly periodic
    X /= np.max(np.abs(X))
    X *= 10 ** (-6 / 20)  # peak -6 dBFS
    rms = np.sqrt(np.mean(X ** 2))
    write_wav(os.path.join(OUT_DIR, "bg_beat.wav"), X)
    print("bg_beat.wav", round(N / SR, 3), "s  rms dBFS", round(20 * np.log10(rms), 1))


def whoosh():
    T = 0.35; N = int(T * SR); t = np.arange(N) / SR
    nz = rng.standard_normal(N)
    # time-varying band: sweep centre 400 Hz -> 3 kHz -> 700 Hz via STFT-free approach:
    # build from a few band-passed copies with moving gains
    X = np.fft.rfft(nz); f = np.fft.rfftfreq(N, 1 / SR)
    def bp(fc, q=1.2):
        g = 1 / np.sqrt(1 + q ** 2 * (f / fc - fc / np.maximum(f, 1e-6)) ** 2)
        return np.fft.irfft(X * g, n=N)
    p = t / T
    centre = 450 * (1 - p) + 2800 * np.sin(np.pi * p) + 600 * p
    bands = [300, 600, 1200, 2400, 4500]
    out = np.zeros(N)
    for fc in bands:
        w = np.exp(-0.5 * (np.log2(centre / fc) / 0.7) ** 2)
        out += bp(fc) * w
    env = np.sin(np.pi * p ** 0.8) ** 1.6
    env *= np.minimum(t / 0.03, 1)
    out *= env
    out = fft_filter(out, lo=200, hi=8000)
    out /= np.max(np.abs(out))
    d = int(0.006 * SR)
    st = np.stack([out, 0.9 * np.roll(out, d) + 0.1 * out], 1)
    st *= 10 ** (-8 / 20)
    # ensure ends are silent
    fade = int(0.01 * SR)
    st[:fade] *= np.linspace(0, 1, fade)[:, None]; st[-fade:] *= np.linspace(1, 0, fade)[:, None]
    write_wav(os.path.join(OUT_DIR, "whoosh.wav"), st)
    print("whoosh.wav", round(N / SR, 3), "s")


def pop():
    """Crisp ~0.12 s pitched wood/pop transient for UI hits (hook, badge, CTA)."""
    T = 0.12
    N = int(round(T * SR))
    t = np.arange(N) / SR
    # Fast downward pitch sweep: woodblock-like body around 980 Hz -> 420 Hz.
    freq = 420.0 + 560.0 * np.exp(-t / 0.018)
    phase = 2 * np.pi * np.cumsum(freq) / SR
    body = np.sin(phase) * np.exp(-t / 0.028)
    body += 0.28 * np.sin(2 * phase) * np.exp(-t / 0.016)
    # Tiny high click at the attack so the hit reads as a UI pop, not a dull thud.
    click_n = int(0.012 * SR)
    click = np.zeros(N)
    click[:click_n] = rng.standard_normal(click_n) * np.exp(-np.arange(click_n) / SR / 0.0024)
    click = fft_filter(click, lo=1800, hi=9000)
    click /= max(np.max(np.abs(click)), 1e-9)
    out = 0.86 * body + 0.22 * click
    out *= np.minimum(t / 0.0016, 1.0)
    out *= np.exp(-np.maximum(t - 0.085, 0) / 0.012)
    out = fft_filter(out, lo=180, hi=9500)
    peak = np.max(np.abs(out))
    if peak > 0:
        out /= peak
    fade = int(0.006 * SR)
    out[-fade:] *= np.linspace(1, 0, fade)
    d = int(0.003 * SR)
    st = np.stack([out, 0.92 * np.roll(out, d) + 0.08 * out], 1)
    st *= 10 ** (-7 / 20)
    write_wav(os.path.join(OUT_DIR, "pop.wav"), st)
    print("pop.wav", round(N / SR, 3), "s")


def riser():
    """~0.45 s subtle filtered-noise rise plus a warm sub swell."""
    T = 0.45
    N = int(round(T * SR))
    t = np.arange(N) / SR
    p = t / T
    nz = rng.standard_normal(N)
    # Rising band: keep the noise airy and quiet so it reads as tension, not a whoosh slap.
    X = np.fft.rfft(nz)
    f = np.fft.rfftfreq(N, 1 / SR)

    def bp(fc, q=1.15):
        g = 1 / np.sqrt(1 + q ** 2 * (f / fc - fc / np.maximum(f, 1e-6)) ** 2)
        return np.fft.irfft(X * g, n=N)

    centre = 380 * (1 - p) + 2400 * (p ** 1.35)
    bands = [280, 560, 1100, 2200, 4200]
    noise = np.zeros(N)
    for fc in bands:
        w = np.exp(-0.5 * (np.log2(np.maximum(centre, 1.0) / fc) / 0.72) ** 2)
        noise += bp(fc) * w
    noise = fft_filter(noise, lo=180, hi=7200)
    noise /= max(np.max(np.abs(noise)), 1e-9)
    noise_env = (p ** 1.55) * np.minimum(t / 0.04, 1.0)
    noise_env *= np.exp(-np.maximum(t - 0.40, 0) / 0.025)
    # Sub swell: slow sine climb 42 Hz -> 68 Hz under the noise.
    sub_f = 42.0 + 26.0 * (p ** 1.2)
    sub_ph = 2 * np.pi * np.cumsum(sub_f) / SR
    sub = np.sin(sub_ph) * (p ** 1.35) * 0.72
    sub += 0.18 * np.sin(2 * sub_ph) * (p ** 1.6)
    out = 0.42 * noise * noise_env + sub
    out *= np.minimum(t / 0.02, 1.0)
    fade = int(0.018 * SR)
    out[-fade:] *= np.linspace(1, 0, fade)
    peak = np.max(np.abs(out))
    if peak > 0:
        out /= peak
    d = int(0.005 * SR)
    st = np.stack([out, 0.9 * np.roll(out, d) + 0.1 * out], 1)
    st *= 10 ** (-10 / 20)
    write_wav(os.path.join(OUT_DIR, "riser.wav"), st)
    print("riser.wav", round(N / SR, 3), "s")


def bass_hit():
    """~0.35 s clean warm cinematic sub-impact for hook drops and stat cards."""
    T = 0.35
    N = int(round(T * SR))
    t = np.arange(N) / SR
    freq = 38.0 + 34.0 * np.exp(-t / 0.045)
    phase = 2 * np.pi * np.cumsum(freq) / SR
    body = np.sin(phase) * np.exp(-t / 0.13)
    body += 0.22 * np.sin(2 * phase) * np.exp(-t / 0.07)
    # Soft mid knock so the hit reads on phone speakers without becoming a click.
    knock_f = 92.0 + 40.0 * np.exp(-t / 0.02)
    knock = np.sin(2 * np.pi * np.cumsum(knock_f) / SR) * np.exp(-t / 0.045) * 0.28
    click_n = int(0.008 * SR)
    click = np.zeros(N)
    click[:click_n] = rng.standard_normal(click_n) * np.exp(-np.arange(click_n) / SR / 0.0018)
    click = fft_filter(click, lo=900, hi=4200)
    click /= max(np.max(np.abs(click)), 1e-9)
    out = body + knock + 0.08 * click
    out *= np.minimum(t / 0.0025, 1.0)
    out = fft_filter(out, lo=28, hi=2800)
    peak = np.max(np.abs(out))
    if peak > 0:
        out /= peak
    fade = int(0.02 * SR)
    out[-fade:] *= np.linspace(1, 0, fade)
    d = int(0.002 * SR)
    st = np.stack([out, 0.94 * np.roll(out, d) + 0.06 * out], 1)
    st *= 10 ** (-6 / 20)
    write_wav(os.path.join(OUT_DIR, "bass_hit.wav"), st)
    print("bass_hit.wav", round(N / SR, 3), "s")


def main(argv=None):
    global OUT_DIR
    parser = argparse.ArgumentParser(
        description="Synthesize bg_beat.wav, whoosh.wav, pop.wav, riser.wav, and bass_hit.wav"
    )
    parser.add_argument("--out-dir", default=HERE, help="Directory for generated WAV files")
    args = parser.parse_args(argv)
    OUT_DIR = os.path.abspath(args.out_dir)
    os.makedirs(OUT_DIR, exist_ok=True)
    beat()
    whoosh()
    pop()
    riser()
    bass_hit()


if __name__ == "__main__":
    main()
