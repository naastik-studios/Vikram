"""Measure and master generated music takes.

measure: loudness, true peak, spectral centroid, drone/bell score, clipping,
         high-frequency hiss and the strongest low-frequency onsets, with a
         pass/fail quality gate that catches these failures before anyone listens.
master:  trim or shift a take, apply musical fades, and master it to a
         48 kHz stereo 24-bit WAV at a target loudness and true-peak ceiling.

Needs numpy and FFmpeg. FFmpeg is found under Renders/Tools/FFmpeg unless
--ffmpeg is given.

    python Production/tools/music_post.py measure take1.wav take2.wav --json metrics.json
    python Production/tools/music_post.py master take.wav out.wav --length 15 --align-onset 5.5 --fade-out 0.8
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FFMPEG = ROOT / "Renders" / "Tools" / "FFmpeg" / "ffmpeg-9.1-essentials_build" / "bin" / "ffmpeg.exe"
RATE = 48000

# Quality gate.
#
# drone_score: share of the A-weighted long-term spectrum held by the two
# strongest pitch lines (3 FFT bins, about 18 Hz, each). That is the measured
# cause of the "bad bell" sound. The rejected turbo takes score 0.63 (royal
# court: 264 and 393 Hz) and 0.65 (river: tanpura lines at 440 and 223 Hz).
# A synthetic legato melody over changing chords scores 0.21, and the same
# melody with a C4/G4 drone mixed under it scores 0.40.
#
# ring: the longest stretch in which one line keeps 15 % or more of the
# A-weighted energy (0.5 s windows). A bell or pure tone rings on one line; a
# melody note moves on. Only a long hold with a large share fails.
GATE = {
    "drone_score_max": 0.40,
    "ring_hold_max_s": 6.0,      # fails only together with ring_share_min
    "ring_share_min": 0.35,
    "hf_share_db_max": -14.0,    # energy at 8-16 kHz relative to 40 Hz-16 kHz
    "hiss_floor_db_max": -20.0,  # the same ratio in the quietest fifth of the active frames
    "clip_runs_max": 8,          # flat-topped runs of 3+ samples at the peak level
    "clip_longest_max": 16,      # samples in the longest flat run
}


# ---------------------------------------------------------------- WAV I/O

def read_wav(path: Path) -> tuple[np.ndarray, int]:
    """Read PCM 16/24/32-bit or float32 WAV into float64 (frames, channels)."""
    data = Path(path).read_bytes()
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError(f"{path} is not a WAV file")
    offset, fmt, payload = 12, None, None
    while offset + 8 <= len(data):
        chunk, size = struct.unpack_from("<4sI", data, offset)
        body = data[offset + 8: offset + 8 + size]
        if chunk == b"fmt ":
            tag, channels, rate, _, block, bits = struct.unpack_from("<HHIIHH", body)
            if tag == 0xFFFE:
                tag = struct.unpack_from("<H", body, 24)[0]
            fmt = (tag, channels, rate, block, bits)
        elif chunk == b"data":
            payload = body
            break
        offset += 8 + size + (size & 1)
    if fmt is None or payload is None:
        raise ValueError(f"{path} has no fmt or data chunk")
    tag, channels, rate, block, bits = fmt
    frames = len(payload) // block
    raw = np.frombuffer(payload[: frames * block], dtype=np.uint8)
    if tag == 3 and bits == 32:
        audio = raw.view("<f4").astype(np.float64)
    elif tag == 1 and bits == 16:
        audio = raw.view("<i2").astype(np.float64) / 32768.0
    elif tag == 1 and bits == 24:
        triplets = raw.reshape(-1, 3).astype(np.int32)
        value = triplets[:, 0] | (triplets[:, 1] << 8) | (triplets[:, 2] << 16)
        value = np.where(value >= 1 << 23, value - (1 << 24), value)
        audio = value.astype(np.float64) / float(1 << 23)
    elif tag == 1 and bits == 32:
        audio = raw.view("<i4").astype(np.float64) / float(1 << 31)
    else:
        raise ValueError(f"{path}: unsupported WAV format tag {tag}, {bits}-bit")
    return audio.reshape(frames, channels), rate


def write_wav24(path: Path, audio: np.ndarray, rate: int = RATE) -> None:
    clipped = np.clip(audio, -1.0, 1.0 - 1.0 / (1 << 23))
    ints = np.round(clipped * (1 << 23)).astype(np.int32).reshape(-1)
    packed = np.empty((ints.size, 3), dtype=np.uint8)
    packed[:, 0] = ints & 0xFF
    packed[:, 1] = (ints >> 8) & 0xFF
    packed[:, 2] = (ints >> 16) & 0xFF
    payload = packed.tobytes()
    channels = audio.shape[1]
    header = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(payload), b"WAVE", b"fmt ", 16, 1,
                         channels, rate, rate * channels * 3, channels * 3, 24, b"data", len(payload))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.wav")
    tmp.write_bytes(header + payload)
    os.replace(tmp, path)


# ---------------------------------------------------------------- FFmpeg loudness

def ffmpeg_loudness(path: Path, ffmpeg: Path) -> dict:
    """Integrated loudness, LRA and true peak from loudnorm (2 decimals) and ebur128."""
    command = [str(ffmpeg), "-hide_banner", "-nostats", "-i", str(path), "-filter_complex",
               "ebur128=peak=true,loudnorm=I=-16:TP=-1.5:LRA=20:print_format=json", "-f", "null", "-"]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed on {path}:\n{result.stderr[-2000:]}")
    text = result.stderr
    block = text[text.rfind("{"): text.rfind("}") + 1]
    loudnorm = json.loads(block)
    summary = text[text.rfind("Summary:"):]
    ebu_i = re.search(r"I:\s+(-?[\d.]+|-inf) LUFS", summary)
    ebu_tp = re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", summary)
    return {
        "lufs": float(loudnorm["input_i"]),
        "true_peak_db": float(loudnorm["input_tp"]),
        "lra": float(loudnorm["input_lra"]),
        "ebur128_lufs": float(ebu_i.group(1)) if ebu_i else None,
        "ebur128_true_peak_db": float(ebu_tp.group(1)) if ebu_tp else None,
    }


# ---------------------------------------------------------------- spectral analysis

def stft_power(mono: np.ndarray, n_fft: int, hop: int) -> np.ndarray:
    if mono.size < n_fft:
        mono = np.pad(mono, (0, n_fft - mono.size))
    frames = np.lib.stride_tricks.sliding_window_view(mono, n_fft)[::hop]
    window = np.hanning(n_fft)
    spectra = np.empty((frames.shape[0], n_fft // 2 + 1))
    for start in range(0, frames.shape[0], 256):
        block = np.fft.rfft(frames[start:start + 256] * window, axis=1)
        spectra[start:start + 256] = block.real ** 2 + block.imag ** 2
    return spectra


def a_weighting(freqs: np.ndarray) -> np.ndarray:
    """IEC 61672 A-weighting as a power gain, so bass energy counts as loud as it sounds."""
    f2 = np.maximum(freqs, 1.0) ** 2
    ra = (12194.0 ** 2 * f2 ** 2) / ((f2 + 20.6 ** 2) * np.sqrt((f2 + 107.7 ** 2) * (f2 + 737.9 ** 2)) * (f2 + 12194.0 ** 2))
    return (ra / 0.7943) ** 2  # 0 dB at 1 kHz


def tone_lines(power: np.ndarray, freqs: np.ndarray, active: np.ndarray, count: int = 3) -> list[dict]:
    """The strongest pitch lines (3 FFT bins each) of the A-weighted long-term spectrum."""
    weighted = power[active].mean(axis=0) * a_weighting(freqs)
    total = weighted[(freqs >= 40) & (freqs <= 16000)].sum() + 1e-30
    line = weighted.copy()
    line[1:] += weighted[:-1]
    line[:-1] += weighted[1:]
    line[(freqs < 40) | (freqs > 12000)] = 0.0
    tones = []
    for _ in range(count):
        k = int(np.argmax(line))
        tones.append({"hz": round(float(freqs[k]), 1), "share": round(float(line[k] / total), 3)})
        line[max(k - 3, 0): k + 4] = 0.0
    return tones


def ringing_lines(power: np.ndarray, freqs: np.ndarray, active: np.ndarray, hop_s: float,
                  share_min: float = 0.15, hold_min: float = 3.0) -> tuple[list[dict], float]:
    """Find single pitches that carry a large share of the sound for a long, unbroken time.

    Each frequency line is three FFT bins (about 18 Hz wide at 48 kHz / 8192).
    Its share of the A-weighted energy is measured over a sliding 0.5 s window,
    and the hold is the longest stretch where that share stays at or above
    share_min. A melody returns to a note and moves on; a drone, a sustained
    pure tone or a bell keeps one line on top. Also returns the fraction of the
    active time covered by holds of at least hold_min seconds.
    """
    weighted = power * a_weighting(freqs)
    total = weighted[:, (freqs >= 40) & (freqs <= 16000)].sum(axis=1)
    line = weighted.copy()
    line[:, 1:] += weighted[:, :-1]
    line[:, :-1] += weighted[:, 1:]
    width = max(1, int(round(0.5 / hop_s)))
    kernel = np.ones(width)
    smooth_total = np.convolve(total, kernel, mode="same") + 1e-30
    band = np.flatnonzero((freqs >= 40) & (freqs <= 12000))
    share = np.empty((line.shape[0], band.size))
    for column, k in enumerate(band):
        share[:, column] = np.convolve(line[:, k], kernel, mode="same") / smooth_total
    share[~active] = 0.0
    strong = share >= share_min
    holds = []
    covered = np.zeros(share.shape[0], dtype=bool)
    for column in np.flatnonzero(strong.any(axis=0)):
        edges = np.diff(np.concatenate([[0], strong[:, column].astype(np.int8), [0]]))
        starts, ends = np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)
        for begin, end in zip(starts, ends):
            if (end - begin) * hop_s >= hold_min:
                covered[begin:end] = True
        longest = int(np.argmax(ends - starts))
        begin, end = starts[longest], ends[longest]
        holds.append({"bin": int(band[column]), "hz": round(float(freqs[band[column]]), 1),
                      "hold_s": round(float((end - begin) * hop_s), 1), "at_s": round(float(begin * hop_s), 1),
                      "share": round(float(share[begin:end, column].mean()), 2)})
    # One entry per pitch: the longest hold within +-3 bins.
    holds.sort(key=lambda h: (-h["hold_s"], -h["share"]))
    kept: list[dict] = []
    for hold in holds:
        if all(abs(hold["bin"] - other["bin"]) > 3 for other in kept):
            kept.append(hold)
    ring_fraction = float(covered[active].mean()) if active.any() else 0.0
    return kept[:3], ring_fraction


def low_onsets(mono: np.ndarray, rate: int, top: int = 6) -> tuple[list[dict], np.ndarray, float]:
    """Low-band (30-200 Hz) spectral flux onsets: [(time, strength relative to the strongest)]."""
    n_fft, hop = 2048, 256
    power = stft_power(mono, n_fft, hop)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / rate)
    band = (freqs >= 30) & (freqs <= 200)
    magnitude = np.sqrt(power[:, band])
    flux = np.maximum(np.diff(magnitude, axis=0, prepend=magnitude[:1]), 0.0).sum(axis=1)
    flux = np.convolve(flux, np.ones(3) / 3, mode="same")
    times = (np.arange(flux.size) * hop + n_fft / 2) / rate
    order = np.argsort(flux)[::-1]
    picked: list[int] = []
    for index in order:
        if all(abs(times[index] - times[p]) > 0.35 for p in picked):
            picked.append(int(index))
        if len(picked) == top:
            break
    strongest = flux[picked[0]] if picked else 1.0
    median = float(np.median(flux)) + 1e-12
    onsets = [{"time": round(float(times[i]), 3), "strength": round(float(flux[i] / strongest), 3),
               "over_median": round(float(flux[i] / median), 1)} for i in picked]
    return onsets, flux, hop / rate


def analyse(audio: np.ndarray, rate: int) -> dict:
    mono = audio.mean(axis=1)
    n_fft, hop = 8192, 2048
    power = stft_power(mono, n_fft, hop)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / rate)
    frame_energy = power.sum(axis=1)
    active = frame_energy > frame_energy.max() * 10 ** (-35 / 10)

    # Spectral centroid as librosa defines it (magnitude-weighted, 2048-point
    # frames), averaged over frames within 35 dB of the loudest.
    short = stft_power(mono, 2048, 512)
    short_freqs = np.fft.rfftfreq(2048, 1.0 / rate)
    short_energy = short.sum(axis=1)
    short_active = short_energy > short_energy.max() * 10 ** (-35 / 10)
    magnitude = np.sqrt(short[short_active])
    centroid = float(((magnitude * short_freqs).sum(axis=1) / (magnitude.sum(axis=1) + 1e-20)).mean())
    ltas = power[active].mean(axis=0)
    total_band = (freqs >= 40) & (freqs <= 16000)
    hf = (freqs >= 8000) & (freqs <= 16000)
    hf_share_db = 10 * math.log10(ltas[hf].sum() / ltas[total_band].sum() + 1e-30)
    # Hiss shows in quiet passages: high-band share in the quietest 20 % of active frames.
    quiet = active & (frame_energy <= np.quantile(frame_energy[active], 0.2))
    q = power[quiet].mean(axis=0)
    hiss_floor_db = 10 * math.log10(q[hf].sum() / q[total_band].sum() + 1e-30)

    holds, ring_fraction = ringing_lines(power, freqs, active, hop / rate)
    tones = tone_lines(power, freqs, active)

    # Clipping: flat tops, i.e. 3+ consecutive samples within 2 LSB (24-bit) of
    # each other at the take's peak level. A peak-normalized but unclipped low
    # note also sits near full scale for several samples, but it is not flat.
    left, right = audio[:, 0], audio[:, -1]
    peak = float(np.abs(audio).max())
    clip_runs = clip_longest = 0
    for channel in range(audio.shape[1]):
        x = audio[:, channel]
        flat = ((np.abs(x[1:]) >= 0.99 * peak) & (np.abs(np.diff(x)) <= 2.0 / (1 << 23))).astype(np.int8)
        edges = np.diff(np.concatenate([[0], flat, [0]]))
        starts, ends = np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)
        lengths = ends - starts + 1  # samples in each flat run
        clip_runs += int((lengths >= 3).sum())
        clip_longest = max(clip_longest, int(lengths.max()) if lengths.size else 0)
    correlation = float(np.corrcoef(left, right)[0, 1]) if audio.shape[1] > 1 else 1.0

    onsets, _, _ = low_onsets(mono, rate)
    tail = mono[-int(1.0 * rate):]
    body_rms = math.sqrt(float(np.mean(mono[rate: -rate] ** 2)) + 1e-30)
    tail_db = 20 * math.log10(math.sqrt(float(np.mean(tail ** 2)) + 1e-30) / body_rms)

    return {
        "seconds": round(audio.shape[0] / rate, 3),
        "centroid_hz": round(centroid),
        "hf_share_db": round(hf_share_db, 1),
        "hiss_floor_db": round(hiss_floor_db, 1),
        "drone_score": round(sum(tone["share"] for tone in tones[:2]), 3),
        "tone_lines": tones,
        "ring_hold_s": holds[0]["hold_s"] if holds else 0.0,
        "ring_share": holds[0]["share"] if holds else 0.0,
        "ring_at_s": holds[0]["at_s"] if holds else None,
        "ring_hz": holds[0]["hz"] if holds else None,
        "ring_fraction": round(ring_fraction, 3),
        "ringing_lines": holds,
        "clip_runs": clip_runs,
        "clip_longest": clip_longest,
        "sample_peak_db": round(20 * math.log10(float(np.abs(audio).max()) + 1e-30), 2),
        "stereo_correlation": round(correlation, 2),
        "low_onsets": onsets,
        "tail_db": round(tail_db, 1),
        "music_end_s": round(music_end(mono, rate), 2),
        "pauses": pauses(mono, rate),
    }


def gate(metrics: dict) -> list[str]:
    reasons = []
    if metrics["drone_score"] > GATE["drone_score_max"]:
        lines = " and ".join(f"{tone['hz']:.0f} Hz" for tone in metrics["tone_lines"][:2])
        reasons.append(f"two pitch lines ({lines}) hold {metrics['drone_score']:.0%} of the sound")
    if metrics["ring_hold_s"] >= GATE["ring_hold_max_s"] and metrics["ring_share"] >= GATE["ring_share_min"]:
        reasons.append(f"{metrics['ring_hz']:.0f} Hz rings for {metrics['ring_hold_s']} s at {metrics['ring_share']:.0%} of the sound")
    if metrics["hf_share_db"] > GATE["hf_share_db_max"]:
        reasons.append(f"harsh top end ({metrics['hf_share_db']} dB at 8-16 kHz)")
    if metrics["hiss_floor_db"] > GATE["hiss_floor_db_max"]:
        reasons.append(f"hiss in quiet passages ({metrics['hiss_floor_db']} dB at 8-16 kHz)")
    if metrics["clip_runs"] > GATE["clip_runs_max"] or metrics["clip_longest"] > GATE["clip_longest_max"]:
        reasons.append(f"clipping: {metrics['clip_runs']} flat runs, longest {metrics['clip_longest']} samples")
    return reasons


def measure(path: Path, ffmpeg: Path) -> dict:
    audio, rate = read_wav(path)
    if rate != RATE:
        raise ValueError(f"{path}: expected {RATE} Hz, got {rate}")
    metrics = {"file": str(path)}
    metrics.update(ffmpeg_loudness(path, ffmpeg))
    metrics.update(analyse(audio, rate))
    metrics["gate_failures"] = gate(metrics)
    metrics["pass"] = not metrics["gate_failures"]
    return metrics


# ---------------------------------------------------------------- mastering

def fade_curve(length: int, rising: bool) -> np.ndarray:
    u = (np.arange(length) + 0.5) / max(length, 1)
    curve = np.sin(0.5 * np.pi * u) ** 2  # raised cosine: smooth start and end
    return curve if rising else curve[::-1]


def oversample4(x: np.ndarray) -> np.ndarray:
    """4x band-limited oversampling by FFT zero-padding, per channel."""
    n = x.shape[0]
    spectrum = np.fft.rfft(x, axis=0)
    padded = np.zeros((4 * n // 2 + 1, x.shape[1]), dtype=complex)
    padded[: spectrum.shape[0]] = spectrum
    return np.fft.irfft(padded, n=4 * n, axis=0) * 4


def true_peak_db(x: np.ndarray) -> float:
    return 20 * math.log10(float(np.abs(oversample4(x)).max()) + 1e-30)


def true_peak_limit(x: np.ndarray, ceiling_db: float, rate: int = RATE,
                    attack_ms: float = 5.0, release_ms: float = 120.0) -> tuple[np.ndarray, float]:
    """Lookahead limiter driven by the 4x oversampled peak, run at a 1 kHz control rate.

    Returns the limited signal and the deepest gain reduction in dB."""
    ceiling = 10 ** (ceiling_db / 20)
    peaks = np.abs(oversample4(x)).max(axis=1).reshape(-1, 4).max(axis=1)
    block = rate // 1000
    blocks = math.ceil(peaks.size / block)
    padded = np.zeros(blocks * block)
    padded[: peaks.size] = peaks
    need = np.minimum(1.0, ceiling / np.maximum(padded.reshape(blocks, block).max(axis=1), 1e-12))
    if need.min() >= 1.0:
        return x, 0.0
    need = np.minimum(need, np.minimum(np.roll(need, 1), np.roll(need, -1)))
    gain = need.copy()
    attack = max(1, int(attack_ms))
    for i in range(blocks - 2, -1, -1):  # ramp down ahead of each peak
        gain[i] = min(gain[i], gain[i + 1] + (1.0 - gain[i + 1]) / attack)
    release = math.exp(-1.0 / release_ms)
    for i in range(1, blocks):  # smooth recovery after it
        gain[i] = min(gain[i], 1.0 - (1.0 - gain[i - 1]) * release)
    centres = (np.arange(blocks) + 0.5) * block
    smooth = np.interp(np.arange(x.shape[0]), centres, gain)
    return x * smooth[:, None], round(-20 * math.log10(float(gain.min())), 2)


def natural_end(mono: np.ndarray, rate: int, earliest: float, latest: float) -> float | None:
    """Time where the take has decayed 40 dB below its body for good, if that is between earliest and latest."""
    hop = rate // 100
    frames = mono[: mono.size // hop * hop].reshape(-1, hop)
    level = 10 * np.log10((frames ** 2).mean(axis=1) + 1e-20)
    body = np.percentile(level, 75)
    quiet = level < body - 40
    for i in range(int(earliest * 100), min(int(latest * 100), quiet.size)):
        if quiet[i:].all():
            return i / 100
    return None


def music_end(mono: np.ndarray, rate: int, drop_db: float = 25.0) -> float:
    """Last time the 100 ms level is within drop_db of the take's body (75th percentile)."""
    hop = rate // 10
    frames = mono[: mono.size // hop * hop].reshape(-1, hop)
    level = 10 * np.log10((frames ** 2).mean(axis=1) + 1e-20)
    loud = np.flatnonzero(level >= np.percentile(level, 75) - drop_db)
    return float((loud[-1] + 1) * hop / rate) if loud.size else 0.0


def pauses(mono: np.ndarray, rate: int, drop_db: float = 30.0, min_s: float = 0.3) -> list[dict]:
    """Near-silent stretches inside the music (not the tail): a musical stop or a dropout to check by ear."""
    hop = rate // 50
    frames = mono[: mono.size // hop * hop].reshape(-1, hop)
    level = 10 * np.log10((frames ** 2).mean(axis=1) + 1e-20)
    quiet = (level < np.percentile(level, 75) - drop_db).astype(np.int8)
    end = music_end(mono, rate) * 50
    edges = np.diff(np.concatenate([[0], quiet, [0]]))
    found = []
    for begin, stop in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
        if begin > 0 and stop < end and (stop - begin) / 50 >= min_s:
            found.append({"at_s": round(float(begin) / 50, 2), "seconds": round(float(stop - begin) / 50, 2)})
    return found


def master(src: Path, out: Path, ffmpeg: Path, length: float, align_onset: float | None,
           fade_in: float | None, fade_out: float, lufs: float, tp_max: float) -> dict:
    audio, rate = read_wav(src)
    if rate != RATE or audio.shape[1] != 2:
        raise ValueError("master expects a 48 kHz stereo take")
    mono = audio.mean(axis=1)
    total = round(length * rate)
    info: dict = {"source": str(src)}

    if align_onset is not None:
        onsets, flux, step = low_onsets(mono, rate, top=12)
        duration = audio.shape[0] / rate
        ends = music_end(mono, rate)
        # The strongest LF onset whose window fits inside the take (at most 1 s of
        # pre-roll) and keeps the music playing until the fade-out starts.
        fits = [o for o in onsets
                if o["time"] - align_onset >= -1.0
                and o["time"] - align_onset + length <= duration
                and ends >= o["time"] - align_onset + length - fade_out]
        if not fits:
            raise ValueError("no low-frequency onset lets the window fit inside the take")
        chosen = max(fits, key=lambda o: o["strength"])
        start = round((chosen["time"] - align_onset) * rate)
        info.update(onset=chosen, onset_global=onsets[0], music_end_s=round(ends, 2), offset_s=round(start / rate, 3))
        end_index = start + total
        trimmed = np.zeros((total, 2))
        lo = max(start, 0)
        trimmed[lo - start: lo - start + min(end_index, audio.shape[0]) - lo] = audio[lo: min(end_index, audio.shape[0])]
        default_fade_in = 1.0 if start > 0.25 * rate else 0.05
    else:
        # Keep the take's own ending when it stops between 2 s short of and 3 s past
        # the target, and fade into it so the last phrase does not stop dead.
        # Otherwise cut at the target length under the fade.
        end = natural_end(mono, rate, length - 2.0, length + 3.0)
        cut = round((end + 0.3) * rate) if end is not None else total
        cut = min(cut, audio.shape[0])
        trimmed = audio[:cut].copy()
        info.update(natural_end_s=end, offset_s=0.0)
        default_fade_in = 0.02

    fi = round((default_fade_in if fade_in is None else fade_in) * rate)
    fo = round(fade_out * rate)
    if fi:
        trimmed[:fi] *= fade_curve(fi, True)[:, None]
    if fo:
        trimmed[-fo:] *= fade_curve(fo, False)[:, None]
    info.update(fade_in_s=round(fi / rate, 3), fade_out_s=round(fo / rate, 3), seconds=round(trimmed.shape[0] / rate, 3))

    # Loudness to target, then true-peak limit, repeated until both hold.
    tmp = out.with_name(out.stem + ".measure.wav")
    signal = trimmed
    ceiling = tp_max - 0.5
    gain_db = 0.0
    reduction = 0.0
    try:
        write_wav24(tmp, signal)
        measured = ffmpeg_loudness(tmp, ffmpeg)["lufs"]
        for _ in range(6):
            gain_db += lufs - measured
            candidate, reduction = true_peak_limit(trimmed * 10 ** (gain_db / 20), ceiling)
            write_wav24(tmp, candidate)
            stats = ffmpeg_loudness(tmp, ffmpeg)
            measured = stats["lufs"]
            peak = max(stats["true_peak_db"], true_peak_db(candidate))
            if peak > tp_max - 0.1:
                ceiling -= peak - (tp_max - 0.1) + 0.05
            elif abs(measured - lufs) <= 0.1:
                signal = candidate
                break
            signal = candidate
    finally:
        if tmp.exists():
            tmp.unlink()
    write_wav24(out, signal)
    final = ffmpeg_loudness(out, ffmpeg)
    info.update(gain_db=round(gain_db, 2), limiter_ceiling_db=round(ceiling, 2), limiter_max_reduction_db=reduction, **{f"final_{k}": v for k, v in final.items()},
                final_true_peak_numpy_db=round(true_peak_db(read_wav(out)[0]), 2))
    return info


# ---------------------------------------------------------------- CLI

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ffmpeg", type=Path, default=DEFAULT_FFMPEG)
    commands = parser.add_subparsers(dest="command", required=True)
    m = commands.add_parser("measure", help="measure takes and apply the quality gate")
    m.add_argument("files", nargs="+", type=Path)
    m.add_argument("--json", type=Path, help="write all metrics to this JSON file")
    s = commands.add_parser("master", help="edit and master one take")
    s.add_argument("source", type=Path)
    s.add_argument("output", type=Path)
    s.add_argument("--length", type=float, required=True, help="target length in seconds")
    s.add_argument("--align-onset", type=float, help="place the strongest low-frequency onset at this time")
    s.add_argument("--fade-in", type=float, help="fade-in seconds (default: 1.0 when cutting into the take, else 0.02-0.05)")
    s.add_argument("--fade-out", type=float, default=3.0, help="fade-out seconds at the end (default: 3.0)")
    s.add_argument("--lufs", type=float, default=-16.0)
    s.add_argument("--true-peak", type=float, default=-1.5)
    args = parser.parse_args()
    if not args.ffmpeg.is_file():
        parser.error(f"FFmpeg not found at {args.ffmpeg}")

    if args.command == "measure":
        results = []
        for path in args.files:
            metrics = measure(path, args.ffmpeg)
            results.append(metrics)
            verdict = "PASS" if metrics["pass"] else "FAIL: " + "; ".join(metrics["gate_failures"])
            tones = ", ".join(f"{t['hz']:.0f} Hz {t['share']:.0%}" for t in metrics["tone_lines"][:2])
            onset = metrics["low_onsets"][0] if metrics["low_onsets"] else {"time": None}
            print(f"{path.name}\n  {metrics['lufs']:.2f} LUFS  TP {metrics['true_peak_db']:.2f} dBTP  LRA {metrics['lra']:.1f}  "
                  f"centroid {metrics['centroid_hz']} Hz  HF {metrics['hf_share_db']} dB  hiss {metrics['hiss_floor_db']} dB\n"
                  f"  drone {metrics['drone_score']:.2f} ({tones})  ring {metrics['ring_hold_s']} s at {metrics['ring_hz']} Hz "
                  f"{metrics['ring_share']:.0%}  clip {metrics['clip_runs']}/{metrics['clip_longest']}  "
                  f"LF onset {onset['time']} s  music ends {metrics['music_end_s']} s  pauses {metrics['pauses'] or 'none'}\n  {verdict}", flush=True)
        if args.json:
            args.json.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return 0

    info = master(args.source, args.output, args.ffmpeg, args.length, args.align_onset,
                  args.fade_in, args.fade_out, args.lufs, args.true_peak)
    print(json.dumps(info, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
