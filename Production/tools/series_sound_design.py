"""Sound design and final mix for the reusable series intro (15 s) and end credits (32 s).

Synthesises the hits, whooshes, risers, ember crackle and night ambience on the picture beats, mixes
them under the series music (Production/Series/Audio/Music/*.wav, if present) and masters to
-16 LUFS integrated, -1.5 dBTP with FFmpeg. Nothing here is bell-like: impacts are pitched-down
sines with fast decays and filtered noise, so there are no sustained partials.

  <blender python> Production/tools/series_sound_design.py --episode E01
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SR = 48000
MUSIC = ROOT / "Production" / "Series" / "Audio" / "Music"
FFMPEG = ROOT / "Renders" / "Tools" / "FFmpeg" / "ffmpeg-9.1-essentials_build" / "bin" / "ffmpeg.exe"
RNG = np.random.default_rng(1912)


# ---------------------------------------------------------------- primitives

def t_axis(seconds):
    return np.arange(int(seconds * SR)) / SR


def noise(seconds, rng=RNG):
    return rng.standard_normal(int(seconds * SR))


def one_pole_lowpass(x, cutoff):
    cutoff = np.broadcast_to(np.asarray(cutoff, dtype=np.float64), x.shape)
    a = np.exp(-2 * np.pi * cutoff / SR)
    y = np.empty_like(x)
    acc = 0.0
    for i in range(len(x)):
        acc = (1 - a[i]) * x[i] + a[i] * acc
        y[i] = acc
    return y


def fft_filter(x, low=None, high=None, slope=4):
    """Zero-phase band shaping in the frequency domain (smooth Butterworth-like magnitude)."""
    n = len(x)
    spectrum = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1 / SR)
    gain = np.ones_like(f)
    if high:
        gain *= 1 / np.sqrt(1 + (f / high) ** (2 * slope))
    if low:
        gain *= 1 / np.sqrt(1 + (low / np.maximum(f, 1e-3)) ** (2 * slope))
    return np.fft.irfft(spectrum * gain, n)


def envelope(n, attack, decay, curve=4.0):
    t = np.arange(n) / SR
    env = np.minimum(1, t / max(attack, 1e-4))
    return env * np.exp(-curve * np.maximum(t - attack, 0) / max(decay, 1e-4))


def sine_sweep(f0, f1, seconds, curve="exp"):
    t = t_axis(seconds)
    if curve == "exp":
        freq = f1 + (f0 - f1) * np.exp(-t * 9 / seconds)
    else:
        freq = f0 + (f1 - f0) * (t / seconds)
    return np.sin(2 * np.pi * np.cumsum(freq) / SR)


def stereo(mono, pan=0.0, width=0.0, rng=RNG):
    left = mono * np.sqrt(0.5 * (1 - pan))
    right = mono * np.sqrt(0.5 * (1 + pan))
    if width:
        d = int(0.0004 * SR)
        right = (1 - width) * right + width * np.concatenate([np.zeros(d), right[:-d]])
    return np.stack([left, right], 1)


def reverb_ir(seconds, damping=3000.0, predelay=0.012, rng=RNG):
    n = int(seconds * SR)
    t = np.arange(n) / SR
    tail = rng.standard_normal((n, 2)) * np.exp(-6.9 * t / seconds)[:, None]
    tail[:, 0] = fft_filter(tail[:, 0], low=120, high=damping, slope=2)
    tail[:, 1] = fft_filter(tail[:, 1], low=120, high=damping, slope=2)
    ir = np.concatenate([np.zeros((int(predelay * SR), 2)), tail])
    return ir / np.sqrt((ir ** 2).sum() / 2)


def convolve(x, ir, wet):
    n = len(x) + len(ir) - 1
    size = 1 << (n - 1).bit_length()
    out = np.zeros((n, 2))
    for c in range(2):
        out[:, c] = np.fft.irfft(np.fft.rfft(x[:, c], size) * np.fft.rfft(ir[:, c], size), size)[:n]
    dry = np.zeros((n, 2))
    dry[: len(x)] = x
    return dry + out * wet


# ---------------------------------------------------------------- sound recipes

def impact(size=1.0, low=48.0, tail=1.6):
    """Cinematic hit: pitched-down sub, short body thump and a band-limited transient."""
    n_tail = int((tail + 0.1) * SR)
    sub = sine_sweep(low * 2.2, low, tail + 0.1) * envelope(n_tail, 0.004, tail * 0.55, 3.2)
    body = fft_filter(noise(0.6), low=70, high=900) * envelope(int(0.6 * SR), 0.002, 0.12, 5)
    click = fft_filter(noise(0.05), low=1500, high=6000) * envelope(int(0.05 * SR), 0.0005, 0.02, 6) * 0.5
    out = np.zeros(n_tail)
    out[: len(sub)] += sub * 0.9
    out[: len(body)] += body * 0.55
    out[: len(click)] += click
    return out * size


def thock(freq=160.0, seconds=0.14):
    n = int(seconds * SR)
    tone = sine_sweep(freq * 1.6, freq, seconds) * envelope(n, 0.002, seconds * 0.4, 5)
    knock = fft_filter(noise(seconds), low=300, high=2500) * envelope(n, 0.001, 0.025, 6) * 0.4
    return tone * 0.7 + knock


def whoosh(seconds, f_start, f_end, peak=0.6, rng=RNG):
    n = int(seconds * SR)
    src = rng.standard_normal(n)
    t = np.arange(n) / SR
    cutoff = f_start * (f_end / f_start) ** (t / seconds)
    lp = one_pole_lowpass(src, cutoff)
    hp = lp - one_pole_lowpass(lp, cutoff * 0.25)
    shape = np.sin(np.pi * np.clip(t / seconds, 0, 1)) ** 1.5
    shape *= np.where(t / seconds < peak, (t / seconds / peak) ** 1.6, 1.0)
    return hp * shape


def riser(seconds):
    n = int(seconds * SR)
    t = np.arange(n) / SR
    swell = whoosh(seconds, 200, 5000, peak=0.98) * (t / seconds) ** 2
    sub = sine_sweep(32, 46, seconds, curve="lin") * (t / seconds) ** 3 * 0.5
    return swell + sub


def crackle(seconds, density, rng=RNG, bright=4500.0):
    n = int(seconds * SR)
    out = np.zeros(n)
    count = int(density * seconds)
    for pos in rng.integers(0, max(n - 400, 1), count):
        length = int(rng.uniform(0.002, 0.012) * SR)
        burst = rng.standard_normal(length) * np.exp(-np.arange(length) / (length * 0.25))
        out[pos:pos + length] += burst * rng.uniform(0.15, 1.0)
    return fft_filter(out, low=600, high=bright)


def wind(seconds, level=1.0, rng=RNG):
    n = int(seconds * SR)
    base = fft_filter(rng.standard_normal(n), low=60, high=900, slope=2)
    gust = fft_filter(rng.standard_normal(n), high=0.35, slope=1)
    gust = 0.6 + 0.4 * gust / (np.abs(gust).max() + 1e-9)
    return base * gust * level


def flame(seconds, rng=RNG):
    n = int(seconds * SR)
    roar = fft_filter(rng.standard_normal(n), low=40, high=320, slope=2)
    flutter = fft_filter(rng.standard_normal(n), high=6, slope=1)
    flutter = 0.7 + 0.3 * flutter / (np.abs(flutter).max() + 1e-9)
    return roar * flutter


def place(bus, sound, at, gain=1.0, pan=0.0, width=0.3):
    s = stereo(sound, pan, width) if sound.ndim == 1 else sound
    start = int(at * SR)
    end = min(len(bus), start + len(s))
    if end > start:
        bus[start:end] += s[: end - start] * gain


def norm_peak(x, peak_db):
    peak = np.abs(x).max() + 1e-12
    return x * (10 ** (peak_db / 20) / peak)


# ---------------------------------------------------------------- cues

def intro_sfx(duration=15.0):
    bus = np.zeros((int(duration * SR), 2))
    place(bus, sine_sweep(36, 52, 1.4, curve="lin") * envelope(int(1.4 * SR), 0.9, 0.5, 2) * 0.6, 0.15, 0.9)
    place(bus, whoosh(0.9, 300, 3500, 0.7), 0.35, 0.35, pan=-0.3)
    place(bus, whoosh(0.7, 400, 4200, 0.6), 0.6, 0.3, pan=0.3)
    place(bus, whoosh(0.45, 600, 5000, 0.8), 1.15, 0.45, pan=0.6)
    place(bus, impact(1.0, 46, 1.7), 1.58, 1.0)
    place(bus, crackle(1.2, 90), 1.6, 0.25, pan=0.2, width=0.6)
    place(bus, thock(170), 1.50, 0.45)
    place(bus, thock(210, 0.12), 2.30, 0.55, pan=-0.25)
    place(bus, whoosh(0.9, 2500, 9000, 0.5) * 0.35, 2.55, 0.35, pan=0.5)
    place(bus, crackle(0.8, 140), 3.7, 0.4, width=0.8)
    place(bus, whoosh(0.75, 5000, 250, 0.35), 3.75, 0.7)
    place(bus, impact(0.5, 40, 1.2), 4.18, 0.55)
    # Night: wind, distant fire (screen left) and its embers.
    amb = stereo(wind(duration - 4.1, 1.0), 0.0, 0.9) * 0.12
    fire = stereo(flame(duration - 4.1), -0.45, 0.5) * 0.10 + stereo(crackle(duration - 4.1, 22, bright=3500), -0.4, 0.6) * 0.18
    bed = amb + fire
    ramp = np.minimum(1, np.arange(len(bed)) / (0.6 * SR))[:, None]
    place(bus, bed * ramp, 4.1)
    place(bus, riser(0.95), 4.6, 0.5)
    place(bus, impact(1.25, 38, 2.6), 5.52, 1.0)
    place(bus, crackle(1.6, 120), 5.55, 0.35, width=0.8)
    place(bus, impact(0.4, 60, 0.9), 6.62, 0.6)
    place(bus, whoosh(0.9, 300, 6000, 0.85), 10.05, 0.55)
    place(bus, crackle(1.2, 110), 10.2, 0.3, width=0.8)
    place(bus, impact(0.45, 44, 1.6), 11.2, 0.55)
    place(bus, whoosh(0.6, 3000, 600, 0.3) * 0.5, 13.95, 0.35)
    place(bus, crackle(0.8, 80), 14.0, 0.22, width=0.8)
    fade = np.ones(len(bus))
    fade[int(14.2 * SR):] = np.linspace(1, 0, len(bus) - int(14.2 * SR)) ** 2
    bus *= fade[:, None]
    return convolve(bus, reverb_ir(2.4, 3800), 0.22)[: len(bus)]


def credits_sfx(duration=32.0):
    bus = np.zeros((int(duration * SR), 2))
    room = stereo(fft_filter(RNG.standard_normal(len(bus)), low=50, high=500, slope=2), 0, 0.9) * 0.03
    lamp = stereo(flame(duration), -0.35, 0.3) * 0.05 + stereo(crackle(duration, 5, bright=2500), -0.35, 0.4) * 0.06
    bus += room + lamp
    place(bus, impact(0.35, 46, 1.4), 0.9, 0.45)
    place(bus, whoosh(1.0, 300, 3000, 0.6) * 0.5, 2.3, 0.3)
    place(bus, whoosh(0.8, 2500, 400, 0.3) * 0.5, 5.9, 0.25)
    place(bus, impact(0.4, 44, 1.8), 23.9, 0.5)
    bus[: int(1.2 * SR)] *= np.linspace(0, 1, int(1.2 * SR))[:, None]
    bus[int(31.2 * SR):] *= np.linspace(1, 0, len(bus) - int(31.2 * SR))[:, None]
    return convolve(bus, reverb_ir(1.6, 3000), 0.18)[: len(bus)]


# ---------------------------------------------------------------- io and mastering

def read_wav(path: Path, duration):
    with wave.open(str(path), "rb") as w:
        sr, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if width == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3)
        data = ((b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16)) << 8 >> 8) / 8388608.0
    else:
        data = np.frombuffer(raw, "<i2") / 32768.0
    data = data.reshape(-1, ch)
    if ch == 1:
        data = np.repeat(data, 2, 1)
    if sr != SR:
        idx = np.arange(int(len(data) * SR / sr)) * sr / SR
        data = np.stack([np.interp(idx, np.arange(len(data)), data[:, c]) for c in range(2)], 1)
    out = np.zeros((int(duration * SR), 2))
    out[: min(len(out), len(data))] = data[: len(out)]
    return out


def write_wav(path: Path, x):
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(x, -1, 1)
    ints = (pcm * 8388607).astype(np.int32)
    b = np.stack([(ints >> s) & 0xFF for s in (0, 8, 16)], -1).astype(np.uint8)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(3)
        w.setframerate(SR)
        w.writeframes(b.reshape(-1).tobytes())


def master(raw: Path, out: Path, duration):
    """Two-pass loudnorm to -16 LUFS / -1.5 dBTP, trimmed to the exact picture length."""
    probe = subprocess.run([str(FFMPEG), "-hide_banner", "-nostats", "-i", str(raw), "-af",
                            "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    text = probe.stderr[probe.stderr.rfind("{"):]
    import json
    m = json.loads(text[: text.rfind("}") + 1])
    af = (f"loudnorm=I=-16:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
          f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,"
          f"aresample=48000,atrim=duration={duration:.6f}")
    subprocess.run([str(FFMPEG), "-hide_banner", "-loglevel", "error", "-y", "-i", str(raw), "-af", af,
                    "-c:a", "pcm_s24le", "-ar", "48000", str(out)], check=True)
    return m


def build(episode: str):
    out_dir = ROOT / "Renders" / "Series" / episode
    unity_audio = ROOT / "Unity" / "Assets" / "Series" / "Episodes" / episode / "Audio"
    for name, duration, sfx_fn, music_file in (("Intro", 15.0, intro_sfx, "Series_Intro_Theme.wav"),
                                               ("Credits", 32.0, credits_sfx, "Series_End_Credits.wav")):
        sfx = sfx_fn(duration)
        music_path = MUSIC / music_file
        if music_path.is_file():
            music = read_wav(music_path, duration)
            # Themes can run past the picture; land them with the picture's own fade to black.
            tail = int(1.1 * SR)
            music[-tail:] *= np.linspace(1, 0, tail)[:, None] ** 1.5
            mix =norm_peak(music, -3.0) * 0.85 + norm_peak(sfx, -4.0) * 0.6
            note = f"music + sfx ({music_path.name})"
        else:
            mix = norm_peak(sfx, -3.0)
            note = "sfx only (music not generated yet)"
        raw = out_dir / f"{name}_Mix_raw.wav"
        final = out_dir / f"{name}_Mix.wav"
        write_wav(raw, mix * 0.5)
        measured = master(raw, final, duration)
        raw.unlink()
        unity_audio.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(final, unity_audio / f"{episode}_{name}_Mix.wav")
        print(f"{name}: {note}, input {measured['input_i']} LUFS -> -16 LUFS, {final}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--episode", default="E01")
    build(parser.parse_args().episode)


if __name__ == "__main__":
    main()
