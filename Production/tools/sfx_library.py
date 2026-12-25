"""The shared effects library: every `sfx` cue named in a screenplay, built once and reused by all chapters.

Natural sounds (wind, crickets, steps, water, fire, cloth, paper, the buffalo) are synthesised here. Crowd sounds are
layered from the background-voice clips made by sfx_crowd_voices.py. Files are 48 kHz stereo 24-bit, peak -3 dBFS, in
Production/Series/Audio/SFX/<name>.wav; how loud each one plays is set in the chapter's radio-play plan.

    <python with numpy> -X utf8 Production/tools/sfx_library.py              # everything that is missing
    <python with numpy> -X utf8 Production/tools/sfx_library.py --only buffalo_moo,rope_creak --force
"""

from __future__ import annotations

import argparse
import sys
import zlib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import series_sound_design as sd  # noqa: E402

SR = sd.SR
OUT = sd.ROOT / "Production" / "Series" / "Audio" / "SFX"
CLIPS = sd.ROOT / "Renders" / "SFX_Crowd"


def bus(seconds):
    return np.zeros((int(seconds * SR), 2))


def slow(n, rate, rng, low=0.0):
    """A smooth random curve between low and 1, changing about `rate` times a second."""
    points = rng.uniform(low, 1, max(int(n / SR * rate) + 4, 4))
    x = np.linspace(0, len(points) - 1.001, n)
    i = x.astype(int)
    f = (1 - np.cos((x - i) * np.pi)) / 2
    return points[i] * (1 - f) + points[i + 1] * f


def loopable(x, fade_s=1.5):
    """Fold the tail over the head so the file repeats without a seam."""
    k = int(fade_s * SR)
    ramp = np.linspace(0, np.pi / 2, k)[:, None]
    out = x[:-k].copy()
    out[:k] = out[:k] * np.sin(ramp) + x[-k:] * np.cos(ramp)
    return out


# ---------------------------------------------------------------- beds

def night_wind(rng):
    out = bus(61.5)
    for c in range(2):
        low = sd.fft_filter(rng.standard_normal(len(out)), low=70, high=420, slope=2)
        airy = sd.fft_filter(rng.standard_normal(len(out)), low=500, high=1500, slope=2) * 0.35
        swell = slow(len(out), 0.35, np.random.default_rng(77), 0.25)
        out[:, c] = (low + airy * swell) * swell
    return loopable(out)


def crickets(rng):
    out = bus(41.5)
    for k in range(6):
        freq, rate, pan = rng.uniform(3300, 4700), rng.uniform(0.9, 1.7), rng.uniform(-0.9, 0.9)
        level, t = rng.uniform(0.15, 1.0), rng.uniform(0, 1)
        while t < 41:
            if rng.random() > 0.18:
                for p in range(int(rng.integers(2, 5))):
                    n = int(0.017 * SR)
                    tick = np.sin(2 * np.pi * freq * rng.uniform(0.995, 1.005) * np.arange(n) / SR) * np.hanning(n)
                    sd.place(out, tick, t + p * 0.029, level, pan, 0)
            t += 1 / rate * rng.uniform(0.85, 1.25)
    return loopable(out)


def river_lap(rng):
    out = bus(31.5)
    for c in range(2):
        out[:, c] = (sd.fft_filter(rng.standard_normal(len(out)), low=180, high=1100, slope=2)
                     * slow(len(out), 1.1, rng, 0.05) ** 2 * 0.5)
    t = 0.4
    while t < 30:
        n = int(rng.uniform(0.35, 0.7) * SR)
        lap = sd.fft_filter(rng.standard_normal(n), low=250, high=1700) * np.sin(np.pi * np.linspace(0, 1, n) ** 0.6) ** 2
        sd.place(out, lap, t, rng.uniform(0.5, 1.0), rng.uniform(-0.5, 0.5))
        for _ in range(int(rng.integers(1, 4))):
            f, s = rng.uniform(380, 800), rng.uniform(0.03, 0.07)
            drop = sd.sine_sweep(f, f * 1.7, s, "lin") * sd.envelope(int(s * SR), 0.004, s * 0.6)
            sd.place(out, drop, t + rng.uniform(0.1, 0.6), rng.uniform(0.15, 0.4), rng.uniform(-0.5, 0.5))
        t += rng.uniform(0.9, 1.9)
    return loopable(out)


def fire_crackle(rng):
    out = bus(41.5)
    sd.place(out, sd.flame(41.5, rng) * 0.35, 0)
    sd.place(out, sd.crackle(41.5, 7, rng, 4200) * 1.0, 0, 1.0, -0.2)
    sd.place(out, sd.crackle(41.5, 2, rng, 2200) * 2.0, 0, 1.0, 0.25)
    return loopable(out)


# ---------------------------------------------------------------- one-shots

def grains(seconds, count, low, high, rng, spread=1.0):
    """Many tiny noise ticks under one step-shaped envelope: gravel, leaves, a dropped leaf bowl."""
    n = int(seconds * SR)
    out = np.zeros(n)
    for at in np.minimum(rng.exponential(seconds * 0.22 * spread, count), seconds * 0.9):
        k = int(rng.uniform(0.002, 0.009) * SR)
        i = int(at * SR)
        burst = rng.standard_normal(k) * np.exp(-np.arange(k) / (k * 0.3)) * rng.uniform(0.2, 1)
        out[i:i + k] += burst[:max(0, n - i)]
    return sd.fft_filter(out, low=low, high=high)


def step(rng, weight=1.0, gravel=1.0):
    n = int(0.24 * SR)
    thud = sd.fft_filter(rng.standard_normal(n), low=55, high=210) * sd.envelope(n, 0.004, 0.09, 5) * 3 * weight
    return thud + grains(0.24, 34, 700, 5200, rng) * gravel


def footsteps_gravel(rng):
    out, t = bus(6.2), 0.1
    for k in range(10):
        sd.place(out, step(rng), t, rng.uniform(0.75, 1.0), 0.12 * (-1) ** k)
        t += rng.uniform(0.53, 0.6)
    return out


def running_feet(rng):
    out = bus(3.0)
    for start, gap, pan in ((0.05, 0.19, -0.35), (0.32, 0.165, 0.2)):
        t = start
        while t < 2.6:
            far = t / 2.7
            sound = sd.fft_filter(step(rng, 1.3), high=5000 * (1 - far) + 700)
            sd.place(out, sound, t, (1 - far) ** 1.3 + 0.03, pan + 0.7 * far)
            t += gap * rng.uniform(0.92, 1.1)
    return out


def hop_steps(rng):
    out = bus(3.0)
    for k, t in enumerate((0.1, 0.52, 0.95, 1.42, 1.86, 2.3)):
        sd.place(out, step(rng, 1.7, 0.8), t, 1.0 - 0.13 * k, -0.4 + 0.14 * k)
        n = int(0.16 * SR)
        swish = sd.fft_filter(rng.standard_normal(n), low=500, high=2200) * np.hanning(n) * 0.10
        sd.place(out, swish, t - 0.09, 1.0 - 0.13 * k, -0.4 + 0.14 * k)
    return out


def dona_drop(rng):
    out = bus(1.0)
    sd.place(out, sd.thock(150, 0.12) * 0.5 + 0, 0.03)
    sd.place(out, grains(0.35, 60, 900, 6000, rng) * 0.9, 0.02)
    for t in (0.14, 0.23, 0.29, 0.43):
        n = int(0.07 * SR)
        pat = sd.fft_filter(rng.standard_normal(n), low=130, high=800) * sd.envelope(n, 0.002, 0.03, 5)
        sd.place(out, pat, t, rng.uniform(0.6, 1.0), rng.uniform(-0.3, 0.3))
    return out


def rope_creak(rng):
    out = bus(2.6)
    for start, length, f in ((0.1, 0.55, 34), (0.95, 0.5, 41), (1.75, 0.6, 37)):
        n = int(length * SR)
        rate = f * (0.7 + 0.8 * slow(n, 6, rng))
        phase = np.cumsum(rate) / SR
        pulses = np.zeros(n)
        hits = np.flatnonzero(np.diff(np.floor(phase)) > 0)
        pulses[hits] = rng.uniform(0.4, 1.0, len(hits))
        body = sum(sd.fft_filter(pulses, low=c * 0.88, high=c * 1.12, slope=3) * g
                   for c, g in ((430, 1.0), (880, 0.8), (1650, 0.45)))
        sd.place(out, body * np.sin(np.pi * np.linspace(0, 1, n)) ** 0.7, start, 1.0, -0.15)
    return out


def wind_gust(rng):
    out = bus(3.4)
    for c in range(2):
        n = len(out)
        t = np.linspace(0, 1, n)
        shape = np.sin(np.pi * t ** 0.75) ** 2
        low = sd.fft_filter(rng.standard_normal(n), low=90, high=600, slope=2)
        high = sd.fft_filter(rng.standard_normal(n), low=600, high=2400, slope=2) * 0.5 * shape
        out[:, c] = (low + high) * shape
    return out


def cloth_flap(rng):
    out, t = bus(2.4), 0.15
    while t < 2.0:
        n = int(rng.uniform(0.07, 0.15) * SR)
        flap = sd.fft_filter(rng.standard_normal(n), low=140, high=1300) * sd.envelope(n, 0.008, 0.05, 4)
        sd.place(out, flap, t, rng.uniform(0.35, 1.0), rng.uniform(-0.2, 0.3))
        t += rng.uniform(0.09, 0.34)
    return out


def ghost_hum(rng):
    n = int(4.0 * SR)
    t = np.arange(n) / SR
    f = 118 * (1 + 0.03 * np.sin(2 * np.pi * 0.45 * t)) * (1 + 0.012 * slow(n, 5, rng))
    phase = 2 * np.pi * np.cumsum(f) / SR
    voice = sum(np.sin(phase * k) / k ** 1.5 for k in range(1, 9))
    voice = sd.fft_filter(voice, low=90, high=620, slope=2)
    breath = sd.fft_filter(rng.standard_normal(n), low=250, high=900) * 0.5
    x = (voice + breath) * np.sin(np.pi * t / t[-1]) ** 1.2 * (0.6 + 0.4 * slow(n, 3, rng))
    return sd.convolve(sd.stereo(x), sd.reverb_ir(1.4, 1500, rng=rng), 0.8)


def buffalo_moo(rng):
    """A buffalo: a rough low glottal buzz through a mouth that opens (mm - aa) and closes again."""
    seconds = 2.1
    n = int(seconds * SR)
    u = np.linspace(0, 1, n)
    pitch = np.interp(u, [0, 0.15, 0.45, 0.8, 1], [92, 118, 136, 112, 84])
    pitch = pitch * (1 + 0.02 * (slow(n, 14, rng) - 0.5) + 0.012 * np.sin(2 * np.pi * 5.2 * u * seconds))
    phase = np.cumsum(pitch) / SR
    buzz = 2 * (phase % 1) - 1
    buzz = buzz * (1 + 0.35 * np.sin(np.pi * phase)) + 0.16 * rng.standard_normal(n)  # half-rate roughness

    def mouth(formants):
        return sum(sd.fft_filter(buzz, low=c * 0.8, high=c * 1.2, slope=2) * g for c, g in formants)
    shut = mouth(((230, 1.0), (900, 0.08)))
    wide = mouth(((390, 1.0), (760, 0.75), (1900, 0.22), (2700, 0.10)))
    openness = np.interp(u, [0, 0.18, 0.4, 0.75, 1], [0, 0.15, 1, 0.8, 0.1])
    x = (shut * (1 - openness) + wide * openness) * np.interp(u, [0, 0.08, 0.4, 0.8, 1], [0, 0.55, 1, 0.7, 0])
    return sd.convolve(sd.stereo(x, 0.25), sd.reverb_ir(0.5, 2500, rng=rng), 0.12)


def leaves_rustle(rng):
    out = bus(2.6)
    n = len(out)
    for c in range(2):
        shape = slow(n, 7, rng) ** 2 * np.sin(np.pi * np.linspace(0, 1, n)) ** 0.7
        out[:, c] = sd.fft_filter(rng.standard_normal(n), low=1500, high=6500, slope=2) * shape * 0.5
    sd.place(out, grains(2.4, 260, 1200, 6500, rng, 1.6), 0.05, 1.0)
    return out


def paper_flutter(rng):
    n = int(2.2 * SR)
    u = np.arange(n) / SR
    beat = np.abs(np.sin(np.pi * np.cumsum(13 + 8 * slow(n, 3, rng)) / SR)) ** 5
    x = sd.fft_filter(rng.standard_normal(n), low=900, high=5200) * beat * np.interp(u, [0, 0.1, 1.5, 2.0, 2.2],
                                                                                     [0, 1, 0.55, 0.15, 0])
    out = sd.stereo(x, 0.2, 0.3)
    k = int(0.09 * SR)
    sd.place(out, sd.fft_filter(rng.standard_normal(k), low=300, high=2600) * sd.envelope(k, 0.002, 0.04, 5), 2.0, 0.6)
    return out


# ---------------------------------------------------------------- crowds, from real clips

def clips(group):
    files = sorted(CLIPS.glob(f"{group}_*.wav"))
    if not files:
        raise FileNotFoundError(f"no {group} clips in {CLIPS}: run sfx_crowd_voices.py first")
    found = []
    import wave
    for f in files:
        with wave.open(str(f), "rb") as w:
            seconds = w.getnframes() / w.getframerate()
        if seconds < 0.5:  # a failed take: only a blip
            continue
        x = sd.read_wav(f, seconds)[:, 0]
        found.append(x / (np.sqrt((x ** 2).mean()) + 1e-9) * 0.1)
    return found


def bend(x, factor):
    """Play faster or slower (pitch moves too), so one voice can stand for several people."""
    return np.interp(np.arange(0, len(x) - 1, factor), np.arange(len(x)), x)


def room(x, wet=0.35, rng=None):
    return sd.convolve(x, sd.reverb_ir(0.9, 2600, rng=rng), wet)


def crowd_murmur(rng):
    out, voices = bus(31.5), clips("murmur")
    for person in range(16):
        t, pan, bent = rng.uniform(-1, 1.5), rng.uniform(-0.9, 0.9), rng.uniform(0.9, 1.1)
        distance = rng.uniform(900, 2200)
        while t < 31:
            x = sd.fft_filter(bend(voices[rng.integers(len(voices))], bent), low=140, high=distance, slope=2)
            sd.place(out, x, max(t, 0), rng.uniform(0.3, 0.8), pan)
            t += len(x) / SR + rng.uniform(0.2, 2.2)
    return loopable(room(out, 0.5, rng)[:len(out)])


def crowd_whisper(rng):
    """The murmur clips with their voicing removed: noise shaped by each clip's changing spectrum."""
    out = bus(6.0)
    win, hop = 1024, 256
    w = np.hanning(win)
    for person, x in enumerate(clips("murmur")[:12]):
        x = bend(x, rng.uniform(0.95, 1.1))
        y = np.zeros(len(x) + win)
        for i in range(0, len(x) - win, hop):
            mag = np.abs(np.fft.rfft(x[i:i + win] * w))
            mag = np.convolve(mag, np.ones(9) / 9, "same")
            y[i:i + win] += np.fft.irfft(mag * np.exp(2j * np.pi * rng.random(len(mag)))) * w
        y = sd.fft_filter(y, low=700, high=5000)
        sd.place(out, y / (np.abs(y).max() + 1e-9), rng.uniform(0, 2.2), rng.uniform(0.3, 0.8), rng.uniform(-0.9, 0.9))
    n = len(out)
    return room(out, 0.3, rng)[:n] * np.interp(np.arange(n) / SR, [0, 0.4, 4.5, 6], [0, 1, 0.8, 0])[:, None]


def crowd_gasp(rng):
    out = bus(3.0)
    for k in range(9):
        n = int(rng.uniform(0.28, 0.5) * SR)
        inhale = sd.fft_filter(rng.standard_normal(n), low=700, high=3600) * np.linspace(0, 1, n) ** 1.5
        inhale *= np.minimum(1, np.linspace(12, 0, n))
        sd.place(out, inhale, rng.uniform(0, 0.16), 0.05, rng.uniform(-0.8, 0.8))
    voices = clips("gasp")
    for k in rng.permutation(len(voices)):
        x = sd.fft_filter(bend(voices[k], rng.uniform(0.93, 1.08)), low=150, high=3200, slope=2)
        sd.place(out, x, rng.uniform(0.28, 0.75), rng.uniform(0.25, 0.7), rng.uniform(-0.8, 0.8))
    return room(out, 0.45, rng)


def crowd_laugh(rng):
    out, voices = bus(5.0), clips("laugh")
    for person in range(20):
        x = bend(voices[person % len(voices)], rng.uniform(0.88, 1.14))
        x = sd.fft_filter(x, low=150, high=rng.uniform(1800, 4200), slope=2)
        sd.place(out, x, abs(rng.normal(0.1, 0.55)), rng.uniform(0.25, 0.8), rng.uniform(-0.9, 0.9))
    out = room(out, 0.45, rng)
    return out * np.interp(np.arange(len(out)) / SR, [0, 0.12, 3.0, 5.0], [0.4, 1, 0.8, 0])[:, None]


BEDS = {"night_wind", "crickets", "river_lap", "fire_crackle", "crowd_murmur"}
RECIPES = {f.__name__: f for f in (night_wind, crickets, river_lap, fire_crackle, footsteps_gravel, running_feet,
                                  hop_steps, dona_drop, rope_creak, wind_gust, cloth_flap, ghost_hum, buffalo_moo,
                                  leaves_rustle, paper_flutter, crowd_murmur, crowd_whisper, crowd_gasp, crowd_laugh)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", help="comma-separated effect names; default all")
    parser.add_argument("--force", action="store_true", help="rebuild files that exist")
    args = parser.parse_args()
    names = [n.strip() for n in args.only.split(",")] if args.only else list(RECIPES)
    unknown = [n for n in names if n not in RECIPES]
    if unknown:
        parser.error(f"unknown effects: {', '.join(unknown)}")
    failed = 0
    for name in names:
        path = OUT / f"{name}.wav"
        if path.is_file() and not args.force:
            print(f"{name:17s} kept")
            continue
        try:
            x = RECIPES[name](np.random.default_rng(zlib.crc32(name.encode())))
        except FileNotFoundError as error:
            print(f"{name:17s} SKIPPED: {error}")
            failed += 1
            continue
        if not np.isfinite(x).all():
            raise ValueError(f"{name}: not finite")
        x = sd.norm_peak(x - x.mean(0), -3)
        if name not in BEDS:  # no click at either end
            k = int(0.004 * SR)
            x[:k] *= np.linspace(0, 1, k)[:, None]
            x[-k:] *= np.linspace(1, 0, k)[:, None]
        sd.write_wav(path, x)
        rms = 20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-9)
        spec = np.abs(np.fft.rfft(x[:, 0])) ** 2
        centroid = (spec * np.fft.rfftfreq(len(x), 1 / SR)).sum() / spec.sum()
        print(f"{name:17s} {len(x) / SR:5.1f}s rms {rms:6.1f} dB centroid {centroid:6.0f} Hz", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
