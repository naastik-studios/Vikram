"""Render expressive Hindi dialogue takes with AI4Bharat IndicF5.

IndicF5 copies the voice and delivery of a short reference recording. Every line
of a cue CSV is rendered several times, each take with a different seed and,
where available, a different reference clip for the line's character and
emotion. Takes are edge-trimmed, resampled from the model's native 24 kHz to
48 kHz mono 24-bit, and loudness-normalised to -23 LUFS plus the emotion's
level offset, so a whisper stays quieter than a raised voice. The chosen take of
each line is analysed with Rhubarb, and the mouth cues are collected into a
track in the same JSON layout as Unity/Assets/Art/E01/SC04/Unity_Visemes.json.

Setup (once, from the repository root, in PowerShell)
-----------------------------------------------------
The venv lives in Renders/Tools/IndicF5/venv. The model is gated on Hugging
Face, so you fetch it yourself:

1. Sign in at https://huggingface.co and accept the terms on
   https://huggingface.co/ai4bharat/IndicF5
2. In your own terminal (skip "auth login" if you are already signed in)::

     $env:PYTHONUTF8 = '1'
     $py = 'Renders\\Tools\\IndicF5\\venv\\Scripts\\python.exe'
     & $py -m huggingface_hub.cli.hf auth login
     & $py -m huggingface_hub.cli.hf download ai4bharat/IndicF5 --local-dir Renders/Tools/IndicF5/weights

To rebuild the venv (system Python 3.12; constraints.txt holds the pins
torch==2.8.0, torchaudio==2.8.0, transformers==4.49.0, tokenizers<0.22,
huggingface_hub<1.0, numpy<=1.26.4, pyarrow<21, datasets<4)::

     & $py -m pip install torch==2.8.0 torchaudio==2.8.0 --index-url https://download.pytorch.org/whl/cu126
     & $py -m pip install -c Renders/Tools/IndicF5/constraints.txt git+https://github.com/ai4bharat/IndicF5.git

The vocoder (charactr/vocos-mel-24khz) is expected in
Renders/Tools/IndicF5/vocos-mel-24khz.

Use
---
::

    & $py -X utf8 Production/tools/voice_indicf5.py --dry-run
    & $py -X utf8 Production/tools/voice_indicf5.py --lines L01,L10 --takes 3
    & $py -X utf8 Production/tools/voice_indicf5.py --relipsync --choose L01=2
    & $py -X utf8 Production/tools/voice_indicf5.py --analyze some.wav other.wav

Cue CSV columns: a line id (cue_id), character (speaker_id), Hindi text
(dialogue_hi) and optionally emotion, delivery, start_frame, speed, level_db and
wav_filename. Without an emotion column the emotion is inferred from keywords in
the delivery note, then from the character's usual register.

Outputs (default Renders/E01_Voice_IndicF5): Takes/<cue>/<cue>_<Character>_t<n>.wav,
takes_manifest.json (durations, loudness, pitch spread, timing per take; edit
"chosen_take" or use --choose, then --relipsync), Chosen/<wav_filename>,
LipSync/<name>.json (raw Rhubarb output), Unity_Visemes.json and Dialogue_Mix.wav
(chosen takes placed at their cue starts).

Unity_Visemes.json has the same schema the DialogueLipSync driver reads
({"cues": [{speaker, start, cue_id, duration, mouthCues: [{start, end, value}],
alignment}]}, shapes A-H and X). It differs from the Kokoro track only in
content: "alignment" is "Rhubarb phonetic" instead of "model IPA timings",
Rhubarb times are rounded to 10 ms, and durations follow the new takes, so a take
longer than its slot overlaps the next cue until the cut is retimed. Unity plays
one mixed Soundtrack.wav, which compose_sc04_unity.py builds; pass it
Dialogue_Mix.wav with --dialogue. Its --timeline still carries the Kokoro end
frames for captions.

GPU work runs inside Production/tools/gpu_lock.py, because the 4 GB GPU is
shared with Unity and music jobs.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import datetime as dt
import hashlib
import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zlib

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parents[1]
EPISODE = ROOT / "Production" / "E01"
VOICE = EPISODE / "Audio" / "Voice"
RUNTIME = ROOT / "Renders" / "Tools" / "IndicF5"
DEFAULT_CUES = EPISODE / "E01_SC04_Dialogue_Cues.csv"
DEFAULT_REFERENCES = VOICE / "references.json"
DEFAULT_TIMELINE = ROOT / "Renders" / "E01_SC04_Dialogue" / "E01_SC04_Animatic_Timeline.json"
DEFAULT_OUTPUT = ROOT / "Renders" / "E01_Voice_IndicF5"
TEST_OUTPUT = ROOT / "Renders" / "E01_Voice_IndicF5_Test"
# Temporary files stay off the small drive C:. The path is ASCII, which Rhubarb needs.
TEMPORARY = Path("D:/Tools/tmp/vikram-betal/temp")
if TEMPORARY.is_dir():
    tempfile.tempdir = str(TEMPORARY)
RHUBARB = ROOT / "Renders" / "Tools" / "Rhubarb" / "Rhubarb-Lip-Sync-1.14.0-Windows" / "rhubarb.exe"
MANIFEST = "takes_manifest.json"

MODEL_REPO = "ai4bharat/IndicF5"
VOCOS_REPO = "charactr/vocos-mel-24khz"
# F5-TTS Base, which IndicF5 fine-tunes.
DIT_CONFIG = dict(dim=1024, depth=22, heads=16, ff_mult=2, text_dim=512, conv_layers=4)
NATIVE_RATE = 24_000
OUTPUT_RATE = 48_000
TARGET_LUFS = -23.0
TRUE_PEAK_CEILING = -1.0
REFERENCE_WARN_SECONDS = 12.0
REFERENCE_MAX_SECONDS = 20.0
SLOT_GUARD_FRAMES = 3


@dataclass(frozen=True)
class Emotion:
    level_db: float
    fallbacks: tuple[str, ...]
    note: str


# Level offsets are relative to TARGET_LUFS. Fallbacks are tried in order when a
# character has no reference clip for the requested emotion; the line keeps its
# own level offset either way.
EMOTIONS = {
    "neutral": Emotion(0.0, (), "plain conversational reading"),
    "formal": Emotion(0.0, ("neutral",), "respectful report or reading back"),
    "firm": Emotion(0.0, ("neutral",), "measured, precise, quietly authoritative"),
    "commanding": Emotion(2.0, ("firm", "neutral"), "a clear order"),
    "reflective": Emotion(-2.0, ("hesitant", "neutral"), "thinking aloud, admitting doubt"),
    "warm": Emotion(-1.0, ("tender", "neutral"), "kind and reassuring"),
    "tender": Emotion(-4.0, ("warm", "neutral"), "soft and emotional"),
    "recall": Emotion(-1.0, ("neutral",), "picturing and describing what one saw"),
    "hesitant": Emotion(-2.0, ("reflective", "recall", "neutral"), "unsure, certainty draining"),
    "wry": Emotion(0.0, ("neutral",), "teasing, dry humour"),
    "pained": Emotion(-1.0, ("neutral",), "speaking through physical pain"),
    "probing": Emotion(1.0, ("wry", "firm", "neutral"), "sharp, challenging question"),
    "serious": Emotion(-2.0, ("reflective", "neutral"), "quiet and weighty"),
    "worried": Emotion(0.0, ("hesitant", "neutral"), "anxious"),
    "excited": Emotion(2.0, ("neutral",), "animated, carried away"),
    "raised": Emotion(3.0, ("commanding", "shout", "neutral"), "raised voice, anger"),
    "shout": Emotion(4.0, ("raised", "commanding", "excited", "neutral"), "calling out across a distance"),
    "whisper": Emotion(-6.0, ("tender", "neutral"), "whispered"),
}

# Delivery-note keywords, tried in order, for cue sheets without an emotion column.
DELIVERY_HINTS = (
    (r"whisper", "whisper"),
    (r"\bshout|\byell|call(s|ing)? out", "shout"),
    (r"\braised\b|\bangr|\bloud", "raised"),
    (r"\bquieter\b|\bsoft(ly|er)?\b|\bgentl|\btender", "tender"),
    (r"\bdrain|\bunsure|\buncertain|\bhesitant\b|\bdoubt", "hesitant"),
    (r"\brecall|\bremember", "recall"),
    (r"\bwry|\bteas|\bjok", "wry"),
    (r"\bdictat|\binstruction|\bprecise|\bdirect question|\bmeasured", "firm"),
)
CHARACTER_DEFAULTS = {
    "vikram": "firm", "betal": "wry", "gopal": "recall", "halwai": "recall", "mausi": "recall",
    "pahredar": "formal", "darbari_munshi": "formal",
}
CSV_COLUMNS = {
    "cue_id": ("cue_id", "line_id", "id"),
    "character": ("speaker_id", "character", "speaker"),
    "text": ("dialogue_hi", "text", "hindi", "line"),
    "emotion": ("emotion",),
    "delivery": ("delivery",),
    "start_frame": ("start_frame",),
    "speed": ("speed",),
    "level_db": ("level_db",),
    "wav_filename": ("wav_filename", "wav"),
}


@dataclass
class Line:
    cue_id: str
    character: str
    text: str
    emotion: str
    emotion_source: str
    delivery: str = ""
    start_seconds: float | None = None
    slot_seconds: float | None = None
    speed: float = 1.0
    level_db: float = 0.0
    wav_filename: str = ""


@dataclass
class Reference:
    wav: Path
    transcript: str
    emotion: str
    source: str


@dataclass
class Plan:
    line: Line
    reference_emotion: str | None
    takes: list[tuple[int, int, Reference]] = field(default_factory=list)  # (take, seed, reference)


def log(message: str) -> None:
    print(message, flush=True)


def relative(path: Path, base: Path = ROOT) -> str:
    try:
        return Path(path).resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return Path(path).as_posix()


# ---------------------------------------------------------------------------
# Cue sheet and references
# ---------------------------------------------------------------------------

def pick_column(row: dict, key: str) -> str:
    for name in CSV_COLUMNS[key]:
        if row.get(name, "").strip():
            return row[name].strip()
    return ""


def infer_emotion(character: str, delivery: str) -> tuple[str, str]:
    for pattern, emotion in DELIVERY_HINTS:
        match = re.search(pattern, delivery, re.IGNORECASE)
        if match:
            return emotion, f"delivery note '{match.group(0)}'"
    default = CHARACTER_DEFAULTS.get(character.lower())
    if default:
        return default, "character default"
    return "neutral", "default"


def read_cues(path: Path, timeline_path: Path | None, fps: float) -> list[Line]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    timeline = {}
    total_frames = None
    if timeline_path and timeline_path.is_file():
        data = json.loads(timeline_path.read_text(encoding="utf-8"))
        fps = float(data.get("fps", fps))
        total_frames = data.get("total_frames")
        timeline = {cue["cue_id"]: int(cue["start_frame"]) for cue in data.get("cues", [])}
    lines = []
    starts = []
    for number, row in enumerate(rows, start=2):
        cue_id, character, text = (pick_column(row, key) for key in ("cue_id", "character", "text"))
        if not (cue_id and character and text):
            raise ValueError(f"{path.name} row {number}: needs a line id, character and Hindi text")
        delivery = pick_column(row, "delivery")
        emotion = pick_column(row, "emotion").lower()
        source = "emotion column"
        if not emotion:
            emotion, source = infer_emotion(character, delivery)
        if emotion not in EMOTIONS:
            raise ValueError(f"{cue_id}: unknown emotion {emotion!r}; use one of {', '.join(EMOTIONS)}")
        level = pick_column(row, "level_db")
        speed = pick_column(row, "speed")
        lines.append(Line(cue_id, character, text, emotion, source, delivery,
                          speed=float(speed) if speed else 1.0,
                          level_db=float(level) if level else EMOTIONS[emotion].level_db,
                          wav_filename=pick_column(row, "wav_filename") or f"{cue_id}_{character}.wav"))
        frame = timeline.get(cue_id)
        if frame is None and pick_column(row, "start_frame"):
            frame = int(float(pick_column(row, "start_frame")))
        starts.append(frame)
    for index, (line, frame) in enumerate(zip(lines, starts)):
        if frame is None:
            continue
        line.start_seconds = frame / fps
        following = next((f for f in starts[index + 1:] if f is not None), None)
        end = following if following is not None else (total_frames - fps if total_frames else None)
        if end is not None:
            line.slot_seconds = max(0.0, (end - SLOT_GUARD_FRAMES - frame) / fps)
    return lines


def select_lines(lines: list[Line], wanted: str | None) -> list[Line]:
    if not wanted:
        return lines
    tokens = [token for token in re.split(r"[,\s]+", wanted) if token]
    chosen = [line for line in lines
              if any(line.cue_id == t or line.cue_id.endswith("_" + t) for t in tokens)]
    unknown = [t for t in tokens if not any(l.cue_id == t or l.cue_id.endswith("_" + t) for l in chosen)]
    if unknown:
        raise ValueError(f"No cue matches {', '.join(unknown)}")
    return chosen


def read_transcript(wav: Path, fallback: str) -> str:
    text_file = wav.with_suffix(".txt")
    if text_file.is_file():
        text = text_file.read_text(encoding="utf-8-sig").strip()
        if text:
            return text
    return fallback.strip()


def load_references(path: Path) -> tuple[dict[str, dict[str, list[Reference]]], list[str]]:
    """Merge references.json with clips dropped into References/<Character>/<emotion>_<n>.wav."""
    base = path.parent
    found: dict[str, dict[str, list[Reference]]] = {}
    missing: list[str] = []
    seen: set[Path] = set()

    def add(character: str, emotion: str, wav: Path, transcript: str, source: str) -> None:
        wav = wav.resolve()
        if wav in seen:
            return
        seen.add(wav)
        if not wav.is_file():
            missing.append(relative(wav))
            return
        text = read_transcript(wav, transcript)
        if not text:
            log(f"WARNING: {relative(wav)} has no transcript; skipped (IndicF5 needs the exact words)")
            return
        if emotion not in EMOTIONS:
            log(f"WARNING: {relative(wav)} uses unknown emotion {emotion!r}; skipped")
            return
        found.setdefault(character, {}).setdefault(emotion, []).append(Reference(wav, text, emotion, source))

    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    for character, emotions in data.items():
        if character.startswith("_") or not isinstance(emotions, dict):
            continue
        for emotion, items in emotions.items():
            if emotion.startswith("_"):
                continue
            for item in items:
                add(character, emotion, base / item["wav"], item.get("transcript", ""), "references.json")
    folder = base / "References"
    if folder.is_dir():
        for wav in sorted(folder.glob("*/*.wav")):
            match = re.fullmatch(r"([a-z]+)_(\d+)", wav.stem)
            if match:
                add(wav.parent.name, match.group(1), wav, "", "folder")
    return found, missing


def character_references(references: dict, character: str) -> dict[str, list[Reference]]:
    for name, emotions in references.items():
        if name.lower() == character.lower():
            return emotions
    return {}


def pick_references(references: dict, line: Line) -> tuple[str | None, list[Reference]]:
    have = character_references(references, line.character)
    for emotion in (line.emotion, *EMOTIONS[line.emotion].fallbacks, "neutral"):
        if have.get(emotion):
            return emotion, have[emotion]
    for emotion, clips in have.items():
        if clips:
            return emotion, clips
    return None, []


def stable_seed(base: int, cue_id: str, take: int) -> int:
    return (base + zlib.crc32(cue_id.encode("utf-8")) + 7919 * take) % 2**31


def build_plan(lines: list[Line], references: dict, takes: int, seed: int) -> list[Plan]:
    plans = []
    for line in lines:
        emotion, clips = pick_references(references, line)
        plan = Plan(line, emotion)
        for take in range(1, takes + 1 if clips else 1):
            plan.takes.append((take, stable_seed(seed, line.cue_id, take), clips[(take - 1) % len(clips)]))
        plans.append(plan)
    return plans


def print_plan(plans: list[Plan]) -> None:
    for plan in plans:
        line = plan.line
        slot = f"{line.slot_seconds:.2f}s" if line.slot_seconds is not None else "-"
        log(f"{line.cue_id}  {line.character:<9} {line.emotion:<10} ({line.emotion_source}; "
            f"{line.level_db:+.0f} dB; slot {slot})  {line.text}")
        if not plan.takes:
            log("    MISSING: no reference clip for this character yet")
            continue
        if plan.reference_emotion != line.emotion:
            log(f"    note: no '{line.emotion}' clip, using '{plan.reference_emotion}'")
        for take, seed, reference in plan.takes:
            log(f"    take {take}: seed {seed}, {relative(reference.wav)}")


# ---------------------------------------------------------------------------
# Audio helpers
# ---------------------------------------------------------------------------

def _biquad(kind: str, rate: int, fc: float, q: float, gain_db: float = 0.0):
    """RBJ cookbook biquads with the BS.1770 K-weighting parameters."""
    import numpy as np
    a = 10 ** (gain_db / 40)
    w0 = 2 * math.pi * fc / rate
    alpha = math.sin(w0) / (2 * q)
    cos = math.cos(w0)
    if kind == "shelf":
        root = 2 * math.sqrt(a) * alpha
        b = [a * ((a + 1) + (a - 1) * cos + root), -2 * a * ((a - 1) + (a + 1) * cos),
             a * ((a + 1) + (a - 1) * cos - root)]
        den = [(a + 1) - (a - 1) * cos + root, 2 * ((a - 1) - (a + 1) * cos), (a + 1) - (a - 1) * cos - root]
    else:
        b = [(1 + cos) / 2, -(1 + cos), (1 + cos) / 2]
        den = [1 + alpha, -2 * cos, 1 - alpha]
    return np.array(b) / den[0], np.array(den) / den[0]


def integrated_loudness(signal, rate: int) -> float:
    """ITU-R BS.1770-4 integrated loudness (LUFS) of a mono signal."""
    import numpy as np
    from scipy.signal import lfilter
    y = np.asarray(signal, dtype=np.float64)
    for kind, fc, q, gain in (("shelf", 1681.974450955533, 0.7071752369554196, 3.999843853973347),
                              ("highpass", 38.13547087602444, 0.5003270373238773, 0.0)):
        b, a = _biquad(kind, rate, fc, q, gain)
        y = lfilter(b, a, y)
    block, step = int(0.4 * rate), int(0.1 * rate)
    if len(y) < block:
        power = np.array([np.mean(y * y)])
    else:
        power = np.array([np.mean(y[i:i + block] ** 2) for i in range(0, len(y) - block + 1, step)])
    with np.errstate(divide="ignore"):
        loudness = -0.691 + 10 * np.log10(power)
    gated = power[loudness > -70]
    if not len(gated):
        return -math.inf
    relative_gate = -0.691 + 10 * math.log10(gated.mean()) - 10
    gated = power[(loudness > -70) & (loudness > relative_gate)]
    return -0.691 + 10 * math.log10(gated.mean())


def true_peak_db(signal) -> float:
    import numpy as np
    from scipy.signal import resample_poly
    peak = float(np.max(np.abs(resample_poly(signal, 4, 1)))) if len(signal) else 0.0
    return 20 * math.log10(peak) if peak > 0 else -math.inf


def trim_edges(signal, rate: int, pre: float = 0.06, post: float = 0.15):
    """Cut model edge silence, keeping a short breath either side."""
    import numpy as np
    x = np.asarray(signal, dtype=np.float64).reshape(-1)
    x = x - x.mean()
    size = rate // 100
    blocks = np.pad(x, (0, -len(x) % size)).reshape(-1, size)
    rms = np.sqrt(np.mean(blocks * blocks, axis=1))
    active = np.flatnonzero(rms > max(1e-4, rms.max() * 0.02))
    if not len(active):
        raise ValueError("silent audio")
    start = max(0, active[0] * size - int(pre * rate))
    end = min(len(x), (active[-1] + 1) * size + int(post * rate))
    x = x[start:end].copy()
    fade_in, fade_out = min(int(0.005 * rate), len(x) // 2), min(int(0.03 * rate), len(x) // 2)
    x[:fade_in] *= np.linspace(0, 1, fade_in)
    x[len(x) - fade_out:] *= np.linspace(1, 0, fade_out)
    return x, start / rate


def finish_take(wave24, target_lufs: float):
    """Trim, upsample to 48 kHz and set the line's loudness under a -1 dBTP ceiling."""
    import numpy as np
    from scipy.signal import resample_poly
    trimmed, offset = trim_edges(wave24, NATIVE_RATE)
    y = resample_poly(trimmed, OUTPUT_RATE // NATIVE_RATE, 1)
    measured = integrated_loudness(y, OUTPUT_RATE)
    gain_db = target_lufs - measured
    peak = true_peak_db(y) + gain_db
    limited = peak > TRUE_PEAK_CEILING
    if limited:
        gain_db -= peak - TRUE_PEAK_CEILING
    y = y * 10 ** (gain_db / 20)
    stats = {
        "duration_s": round(len(y) / OUTPUT_RATE, 4),
        "trimmed_lead_s": round(offset, 3),
        "raw_lufs": round(measured, 2),
        "gain_db": round(gain_db, 2),
        "lufs": round(integrated_loudness(y, OUTPUT_RATE), 2),
        "true_peak_dbtp": round(true_peak_db(y), 2),
        "peak_limited": bool(limited),
    }
    return np.clip(y, -1.0, 1.0).astype(np.float32), stats


def pitch_stats(signal, rate: int) -> dict:
    """F0 spread in semitones around the line's median, from pYIN on voiced frames."""
    import numpy as np
    import librosa
    from scipy.signal import resample_poly
    divisor = math.gcd(16_000, rate)
    y = resample_poly(np.asarray(signal, dtype=np.float64), 16_000 // divisor, rate // divisor)
    f0, voiced, _ = librosa.pyin(y.astype(np.float32), fmin=65, fmax=600, sr=16_000,
                                 frame_length=1024, hop_length=160)
    f = f0[voiced & np.isfinite(f0)]
    if len(f) < 10:
        return {"voiced_fraction": round(len(f) / max(1, len(f0)), 3)}
    semitones = 12 * np.log2(f / np.median(f))
    return {
        "f0_median_hz": round(float(np.median(f)), 1),
        "f0_std_st": round(float(np.std(semitones)), 2),
        "f0_range_st": round(float(np.percentile(semitones, 95) - np.percentile(semitones, 5)), 2),
        "voiced_fraction": round(len(f) / len(f0), 3),
    }


def read_mono(path: Path):
    import numpy as np
    import soundfile
    data, rate = soundfile.read(str(path), dtype="float32", always_2d=True)
    return data.mean(axis=1).astype(np.float32), rate


def write_wave(path: Path, signal, rate: int = OUTPUT_RATE) -> None:
    import soundfile
    path.parent.mkdir(parents=True, exist_ok=True)
    soundfile.write(str(path), signal, rate, subtype="PCM_24")


# ---------------------------------------------------------------------------
# IndicF5 engine
# ---------------------------------------------------------------------------

class _Silent:
    """Stands in for tqdm/gradio progress inside F5-TTS."""

    def __call__(self, iterable, *args, **kwargs):
        return iterable

    def tqdm(self, iterable, *args, **kwargs):
        return iterable


def library_ref_text(text: str) -> str:
    """The reference-transcript ending used by F5-TTS preprocess_ref_audio_text."""
    if not text.endswith(". ") and not text.endswith("。"):
        text += " " if text.endswith(".") else ". "
    return text


def clean_text(text: str) -> str:
    for mark in "‘’“”\"":
        text = text.replace(mark, "")
    return " ".join(text.replace("…", "...").split())


class Engine:
    def __init__(self, runtime: Path, device: str, precision: str, nfe: int, cfg: float,
                 random_weights: bool = False, extra_text: str = ""):
        import torch
        from f5_tts.infer import utils_infer
        from f5_tts.model import DiT
        self.torch, self.f5 = torch, utils_infer
        self.device, self.nfe, self.cfg = device, nfe, cfg
        weights = runtime / "weights" / "model.safetensors"
        vocab = runtime / "weights" / "checkpoints" / "vocab.txt"
        vocos = runtime / "vocos-mel-24khz"
        if not (vocos / "config.yaml").is_file() or not (vocos / "pytorch_model.bin").is_file():
            raise FileNotFoundError(f"Vocoder missing: download {VOCOS_REPO} into {vocos}")
        temporary = None
        if random_weights:
            # Plumbing test only: untrained weights produce noise, but exercise every step and
            # time the model at its real size.
            temporary = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
            chars = sorted(set(extra_text) | set(" .,!?-।'"))
            temporary.write("\n".join([" "] + [c for c in chars if c != " "]) + "\n")
            temporary.close()
            vocab = Path(temporary.name)
        elif not weights.is_file() or not vocab.is_file():
            raise FileNotFoundError(f"IndicF5 weights missing in {weights.parent} (see --help for the download steps)")
        self.vocab = set(line.rstrip("\n") for line in vocab.read_text(encoding="utf-8").splitlines(True))
        self.vocoder = utils_infer.load_vocoder(vocoder_name="vocos", is_local=True, local_path=str(vocos),
                                                device=device)
        self.model = utils_infer.load_model(DiT, DIT_CONFIG, mel_spec_type="vocos", vocab_file=str(vocab),
                                            device=device)
        if temporary:
            os.unlink(temporary.name)
        self.weights_info = {"random_weights": True}
        if not random_weights:
            self.weights_info = self._load_weights(weights)
        self.model.eval()
        self.vocoder.eval()
        self.dtype = torch.float32
        if precision == "fp16" or (precision == "auto" and device == "cuda"):
            self.dtype = torch.float16
        # Only the transformer changes precision; the mel front end stays fp32 for the fp32 reference audio.
        self.model.transformer.to(self.dtype)
        self.auto_precision = precision == "auto"

    def _load_weights(self, path: Path) -> dict:
        from safetensors.torch import load_file
        state = load_file(str(path), device="cpu")
        model_state, vocoder_state = {}, {}
        for key, value in state.items():
            key = key.replace("_orig_mod.", "")
            target = model_state
            if key.startswith("vocoder."):
                key, target = key[len("vocoder."):], vocoder_state
            while key.startswith("ema_model."):
                key = key[len("ema_model."):]
            if target is model_state and not key.startswith("transformer."):
                continue  # EMA bookkeeping ('initted', 'step') and fixed mel front-end buffers
            target[key] = value
        if not model_state:
            raise ValueError(f"No IndicF5 model tensors recognised in {path.name}: {list(state)[:5]}")
        missing, unexpected = self.model.load_state_dict(model_state, strict=False)
        missing = [key for key in missing if not key.startswith("mel_spec.")]
        if missing or unexpected:
            raise ValueError(f"IndicF5 weights do not match F5-TTS Base: missing {missing[:5]}, "
                             f"unexpected {unexpected[:5]}")
        if vocoder_state:
            # The published checkpoint embeds the vocoder it was saved with; use it as the
            # official AutoModel path would.
            missing, unexpected = self.vocoder.load_state_dict(vocoder_state, strict=False)
            if missing:
                raise ValueError(f"Embedded vocoder is incomplete: {missing[:5]}")
        return {"random_weights": False, "weights": relative(path), "weights_bytes": path.stat().st_size,
                "model_tensors": len(model_state), "embedded_vocoder_tensors": len(vocoder_state)}

    def text_for_model(self, text: str) -> str:
        text = clean_text(text)
        if "।" not in self.vocab:
            text = text.replace("।", ".")
        unknown = sorted({c for c in text if c not in self.vocab and not c.isspace()})
        if unknown:
            log(f"WARNING: characters outside the IndicF5 vocabulary are read as spaces: {''.join(unknown)}")
        return text

    def prepare_reference(self, reference: Reference):
        import numpy as np
        audio, rate = read_mono(reference.wav)
        audio, _ = trim_edges(audio, rate, pre=0.02, post=0.05)
        seconds = len(audio) / rate
        if seconds > REFERENCE_MAX_SECONDS:
            raise ValueError(f"{relative(reference.wav)} is {seconds:.1f}s; keep references under 12 s")
        if seconds > REFERENCE_WARN_SECONDS:
            log(f"WARNING: {relative(reference.wav)} is {seconds:.1f}s; 6-12 s works best")
        audio = np.concatenate([audio, np.zeros(int(0.05 * rate))]).astype(np.float32)
        tensor = self.torch.from_numpy(audio).unsqueeze(0)
        return tensor, rate, library_ref_text(self.text_for_model(reference.transcript)), seconds

    def synthesize(self, prepared, text: str, seed: int, speed: float):
        import numpy as np
        torch = self.torch
        audio, rate, ref_text, seconds = prepared
        gen_text = self.text_for_model(text)
        max_chars = int(len(ref_text.encode("utf-8")) / seconds * (25 - seconds))
        batches = self.f5.chunk_text(gen_text, max_chars=max_chars)
        for attempt in range(2):
            torch.manual_seed(seed)
            if self.device == "cuda":
                torch.cuda.manual_seed_all(seed)
            with torch.inference_mode():
                wave, out_rate, _ = self.f5.infer_batch_process(
                    (audio.clone(), rate), ref_text, batches, self.model, self.vocoder,
                    mel_spec_type="vocos", progress=_Silent(), nfe_step=self.nfe,
                    cfg_strength=self.cfg, speed=speed, device=self.device)
            wave = np.asarray(wave).reshape(-1)
            wave = wave.astype(np.float32) / 32768 if wave.dtype == np.int16 else wave.astype(np.float32)
            if out_rate != NATIVE_RATE:
                raise ValueError(f"Unexpected IndicF5 sample rate {out_rate}")
            healthy = len(wave) and np.isfinite(wave).all() and np.abs(wave).max() > 1e-4
            if healthy:
                return wave
            if attempt == 0 and self.auto_precision and self.dtype == torch.float16:
                log("WARNING: fp16 produced invalid audio on this GPU; switching to fp32")
                self.dtype = torch.float32
                self.model.transformer.to(self.dtype)
                continue
            break
        raise ValueError("IndicF5 returned empty or non-finite audio")


# ---------------------------------------------------------------------------
# Generation, lip sync and outputs
# ---------------------------------------------------------------------------

def load_manifest(output: Path) -> dict:
    path = output / MANIFEST
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"lines": []}


def save_manifest(output: Path, manifest: dict) -> None:
    output.mkdir(parents=True, exist_ok=True)
    (output / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def choose_take(entry: dict) -> None:
    takes = entry["takes"]
    fitting = [take for take in takes if take.get("fits_slot", True)]
    if fitting:
        entry["chosen_take"], entry["chosen_reason"] = fitting[0]["take"], "first take that fits the slot"
    else:
        best = min(takes, key=lambda take: take["duration_s"])
        entry["chosen_take"], entry["chosen_reason"] = best["take"], "no take fits the slot; shortest"


def resolve_device(requested: str) -> str:
    import torch
    if requested == "auto":
        return "cuda" if torch.cuda.is_available() else "cpu"
    if requested == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA requested but torch.cuda.is_available() is False")
    return requested


def generate(plans: list[Plan], args, output: Path, manifest: dict) -> None:
    import torch
    device = resolve_device(args.device)
    extra = "".join(plan.line.text + "".join(r.transcript for _, _, r in plan.takes) for plan in plans)
    if device == "cuda":
        from gpu_lock import LOCK, gpu_lock
        lock = gpu_lock("voice")
    else:
        LOCK, lock = None, contextlib.nullcontext()
    entries = {entry["cue_id"]: entry for entry in manifest["lines"]}
    rendered = []
    with lock:
        started = time.perf_counter()
        engine = Engine(args.runtime, device, args.precision, args.nfe, args.cfg, args.random_weights, extra)
        load_seconds = time.perf_counter() - started
        log(f"Loaded IndicF5 on {device} ({str(engine.dtype).replace('torch.', '')}) in {load_seconds:.1f}s")
        manifest.update({
            "tool": "Production/tools/voice_indicf5.py",
            "model": MODEL_REPO, "vocoder": VOCOS_REPO, **engine.weights_info,
            "device": device, "gpu": torch.cuda.get_device_name() if device == "cuda" else None,
            "torch": torch.__version__, "nfe_steps": args.nfe, "cfg_strength": args.cfg,
            "native_rate": NATIVE_RATE, "output_rate": OUTPUT_RATE, "output_format": "WAV PCM 24-bit mono",
            "target_lufs": TARGET_LUFS, "true_peak_ceiling_dbtp": TRUE_PEAK_CEILING,
            "test_reference": bool(args.test_reference), "updated": dt.datetime.now().isoformat(timespec="seconds"),
        })
        prepared_refs = {}
        for plan in plans:
            line = plan.line
            if not plan.takes:
                log(f"Skipped {line.cue_id}: no reference clip for {line.character}")
                continue
            target = TARGET_LUFS + line.level_db
            entry = {
                "cue_id": line.cue_id, "character": line.character, "text": line.text,
                "emotion": line.emotion, "emotion_source": line.emotion_source,
                "reference_emotion": plan.reference_emotion, "level_offset_db": line.level_db,
                "target_lufs": target, "speed": line.speed, "start_s": line.start_seconds,
                "slot_s": None if line.slot_seconds is None else round(line.slot_seconds, 3),
                "chosen_file": line.wav_filename, "takes": [],
            }
            for take, seed, reference in plan.takes:
                if reference.wav not in prepared_refs:
                    prepared_refs[reference.wav] = engine.prepare_reference(reference)
                prepared = prepared_refs[reference.wav]
                if device == "cuda":
                    torch.cuda.synchronize()
                    torch.cuda.reset_peak_memory_stats()
                tick = time.perf_counter()
                wave = engine.synthesize(prepared, line.text, seed, line.speed)
                if device == "cuda":
                    torch.cuda.synchronize()
                seconds = time.perf_counter() - tick
                native = len(wave) / NATIVE_RATE
                signal, stats = finish_take(wave, target)
                path = output / "Takes" / line.cue_id / f"{line.cue_id}_{line.character}_t{take}.wav"
                write_wave(path, signal)
                info = {
                    "take": take, "file": relative(path, output), "seed": seed,
                    "reference": relative(reference.wav), "reference_emotion": reference.emotion,
                    "reference_seconds": round(prepared[3], 2),
                    "generation_s": round(seconds, 2), "native_audio_s": round(native, 3),
                    "real_time_factor": round(seconds / native, 3) if native else None,
                    **stats,
                }
                if device == "cuda":
                    info["peak_vram_mb"] = round(torch.cuda.max_memory_allocated() / 2**20)
                if line.slot_seconds is not None:
                    info["fits_slot"] = stats["duration_s"] <= line.slot_seconds
                entry["takes"].append(info)
                log(f"{line.cue_id} take {take}: {stats['duration_s']:.2f}s audio in {seconds:.1f}s "
                    f"(RTF {info['real_time_factor']}), {stats['lufs']} LUFS")
                if LOCK is not None:
                    with contextlib.suppress(OSError):
                        os.utime(LOCK)  # keep the shared GPU lock fresh during long batches
            choose_take(entry)
            entries[line.cue_id] = entry
            rendered.append(entry)
            manifest["lines"] = [entries[key] for key in entries]
            save_manifest(output, manifest)
        del engine
        if device == "cuda":
            torch.cuda.empty_cache()
    # Pitch analysis is CPU-only, so it runs after the shared GPU is released.
    for entry in rendered:
        for info in entry["takes"]:
            info.update(pitch_stats(read_mono(output / info["file"])[0], OUTPUT_RATE))
        spreads = ", ".join(str(info.get("f0_std_st", "-")) for info in entry["takes"])
        log(f"{entry['cue_id']} F0 spread per take (semitones): {spreads}")
    save_manifest(output, manifest)


def ascii_rhubarb(executable: Path) -> Path:
    """Rhubarb cannot find its own res/ folder under a non-ASCII path, so run a cached ASCII copy."""
    if str(executable).isascii():
        return executable
    copy = Path(tempfile.gettempdir()) / f"e01-{executable.parent.name}"
    if not str(copy).isascii():
        raise ValueError("Set TEMP to an ASCII directory so Rhubarb can run outside the Hindi project path")
    if not (copy / executable.name).is_file() or not (copy / "res").is_dir():
        shutil.rmtree(copy, ignore_errors=True)
        shutil.copytree(executable.parent / "res", copy / "res")
        shutil.copy2(executable, copy / executable.name)
    return copy / executable.name


def rhubarb_cues(executable: Path, wav: Path, destination: Path, label: str) -> list[dict]:
    """Rhubarb's language-independent phonetic recogniser, cached by audio hash."""
    executable = ascii_rhubarb(executable)
    destination.mkdir(parents=True, exist_ok=True)
    audio = wav.read_bytes()
    output = destination / f"{wav.stem}.json"
    fingerprint = output.with_suffix(".sha256")
    signature = f"{hashlib.sha256(audio).hexdigest()}\nphonetic/GHX\n"
    if not output.is_file() or not fingerprint.is_file() or fingerprint.read_text() != signature:
        # Work in ASCII TEMP: the native build cannot resolve paths under the Hindi project folder.
        with tempfile.TemporaryDirectory(prefix="e01-lipsync-") as temporary:
            work = Path(temporary)
            (work / "line.wav").write_bytes(audio)
            subprocess.run([str(executable), "-r", "phonetic", "-f", "json", "--extendedShapes", "GHX",
                            "--threads", "2", "--quiet", "-o", "mouth.json", "line.wav"], cwd=work, check=True)
            data = json.loads((work / "mouth.json").read_text(encoding="utf-8"))
        data["metadata"]["soundFile"] = label
        output.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        fingerprint.write_text(signature)
    data = json.loads(output.read_text(encoding="utf-8"))
    return data["mouthCues"]


def check_coverage(cues: list[dict], duration: float, cue_id: str) -> None:
    previous = 0.0
    for cue in cues:
        if abs(cue["start"] - previous) > 0.025 or cue["end"] < cue["start"] or cue["value"] not in "ABCDEFGHX":
            raise ValueError(f"Invalid mouth cue coverage in {cue_id}")
        previous = cue["end"]
    if abs(previous - duration) > 0.04:
        raise ValueError(f"Mouth cues for {cue_id} end at {previous:.2f}s, audio at {duration:.2f}s")


def finalize(output: Path, manifest: dict, rhubarb: Path, lipsync: bool, choices: dict[str, int]) -> None:
    import numpy as np
    entries = [entry for entry in manifest["lines"] if entry.get("takes")]
    for entry in entries:
        for key, take in choices.items():
            if entry["cue_id"] == key or entry["cue_id"].endswith("_" + key):
                if not any(t["take"] == take for t in entry["takes"]):
                    raise ValueError(f"{entry['cue_id']} has no take {take}")
                entry["chosen_take"], entry["chosen_reason"] = take, "chosen by hand"
    if lipsync and not rhubarb.is_file():
        log(f"WARNING: Rhubarb not found at {rhubarb}; skipping mouth cues")
        lipsync = False
    unity, placed, cursor = [], [], 0.0
    for entry in entries:
        take = next(t for t in entry["takes"] if t["take"] == entry["chosen_take"])
        source = output / take["file"]
        chosen = output / "Chosen" / entry["chosen_file"]
        chosen.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, chosen)
        signal, _ = read_mono(chosen)
        duration = len(signal) / OUTPUT_RATE
        start = entry["start_s"] if entry.get("start_s") is not None else cursor
        cursor = start + duration + 0.5
        placed.append((start, signal))
        entry["chosen_path"] = relative(chosen, output)
        if lipsync:
            cues = rhubarb_cues(rhubarb, chosen, output / "LipSync", entry["chosen_path"])
            check_coverage(cues, duration, entry["cue_id"])
            entry["lipsync"] = f"LipSync/{chosen.stem}.json"
            unity.append({"speaker": entry["character"], "start": start, "cue_id": entry["cue_id"],
                          "duration": duration, "mouthCues": cues, "alignment": "Rhubarb phonetic"})
            log(f"Lip sync {entry['cue_id']}: take {entry['chosen_take']}, {len(cues)} mouth shapes")
    if unity:
        unity.sort(key=lambda cue: cue["start"])
        (output / "Unity_Visemes.json").write_text(json.dumps({"cues": unity}, indent=2) + "\n", encoding="utf-8")
    if placed:
        end = max(start + len(signal) / OUTPUT_RATE for start, signal in placed) + 1.0
        mix = np.zeros(int(end * OUTPUT_RATE), dtype=np.float32)
        for start, signal in placed:
            offset = int(round(start * OUTPUT_RATE))
            mix[offset:offset + len(signal)] += signal
        if np.abs(mix).max() > 1.0:
            log("WARNING: overlapping takes clip in Dialogue_Mix.wav; check slot lengths")
        write_wave(output / "Dialogue_Mix.wav", np.clip(mix, -1, 1))
    manifest["unity_track"] = "Unity_Visemes.json" if unity else None
    manifest["dialogue_mix"] = "Dialogue_Mix.wav" if placed else None
    save_manifest(output, manifest)


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def environment_report(args) -> None:
    weights = args.runtime / "weights" / "model.safetensors"
    vocos = args.runtime / "vocos-mel-24khz" / "pytorch_model.bin"
    log(f"IndicF5 weights: {'found' if weights.is_file() else 'MISSING'} ({relative(weights)})")
    log(f"Vocoder:         {'found' if vocos.is_file() else 'MISSING'} ({relative(vocos)})")
    log(f"Rhubarb:         {'found' if args.rhubarb.is_file() else 'MISSING'} ({relative(args.rhubarb)})")
    try:
        import torch
        cuda = torch.cuda.is_available()
        name = f", {torch.cuda.get_device_name()}" if cuda else ""
        log(f"PyTorch:         {torch.__version__}, CUDA {'available' if cuda else 'NOT available'}{name}")
    except ImportError:
        log("PyTorch:         not importable; run with Renders/Tools/IndicF5/venv/Scripts/python.exe")


def analyze(paths: list[Path]) -> int:
    log("file | seconds | LUFS | F0 median Hz | F0 std st | F0 5-95% range st | voiced")
    for path in paths:
        signal, rate = read_mono(path)
        stats = pitch_stats(signal, rate)
        log(f"{path.name} | {len(signal) / rate:.2f} | {integrated_loudness(signal, rate):.1f} | "
            f"{stats.get('f0_median_hz', '-')} | {stats.get('f0_std_st', '-')} | "
            f"{stats.get('f0_range_st', '-')} | {stats['voiced_fraction']}")
    return 0


def init_references(path: Path) -> int:
    """Create References/<Character>/ folders with the .txt transcript beside each expected WAV."""
    data = json.loads(path.read_text(encoding="utf-8"))
    created = 0
    for character, emotions in data.items():
        if character.startswith("_") or not isinstance(emotions, dict):
            continue
        for emotion, items in emotions.items():
            if emotion.startswith("_"):
                continue
            for item in items:
                text_file = (path.parent / item["wav"]).with_suffix(".txt")
                text_file.parent.mkdir(parents=True, exist_ok=True)
                if not text_file.exists():
                    text_file.write_text(item["transcript"].strip() + "\n", encoding="utf-8")
                    created += 1
    log(f"Wrote {created} new transcript files under {relative(path.parent / 'References')}")
    return 0


def parse_choices(text: str | None) -> dict[str, int]:
    choices = {}
    for item in re.split(r"[,\s]+", text or ""):
        if item:
            key, _, take = item.partition("=")
            choices[key] = int(take)
    return choices


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cues", type=Path, default=DEFAULT_CUES, help="Cue CSV (default: the SC04 cue sheet)")
    parser.add_argument("--references", type=Path, default=DEFAULT_REFERENCES)
    parser.add_argument("--timeline", type=Path, default=DEFAULT_TIMELINE,
                        help="Locked timeline JSON for cue starts and fps; ignored if missing")
    parser.add_argument("--fps", type=float, default=24.0)
    parser.add_argument("--output", type=Path, help=f"Default {relative(DEFAULT_OUTPUT)}")
    parser.add_argument("--lines", help="Cue ids or suffixes, e.g. L01,L10 (default: all)")
    parser.add_argument("--takes", type=int, default=3, help="Takes per line (default 3)")
    parser.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    parser.add_argument("--precision", choices=("auto", "fp16", "fp32"), default="auto",
                        help="auto: fp16 on CUDA, falling back to fp32 if the GPU returns invalid audio")
    parser.add_argument("--nfe", type=int, default=32, help="Flow-matching steps (default 32)")
    parser.add_argument("--cfg", type=float, default=2.0, help="Classifier-free guidance strength")
    parser.add_argument("--seed", type=int, default=1234)
    parser.add_argument("--runtime", type=Path, default=RUNTIME)
    parser.add_argument("--rhubarb", type=Path, default=RHUBARB)
    parser.add_argument("--no-lipsync", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="Show the plan and environment; render nothing")
    parser.add_argument("--relipsync", action="store_true",
                        help="Redo chosen copies, Rhubarb, Unity track and mix from the existing manifest")
    parser.add_argument("--choose", help="Pick takes by hand, e.g. L01=2,L10=3")
    parser.add_argument("--test-reference", type=Path, help="TESTING ONLY: one reference WAV for every line")
    parser.add_argument("--test-transcript", help="Transcript for --test-reference, or @file.txt")
    parser.add_argument("--random-weights", action="store_true",
                        help="TESTING ONLY: untrained model of the real size; checks plumbing and speed")
    parser.add_argument("--analyze", type=Path, nargs="+", metavar="WAV", help="Print loudness and pitch stats")
    parser.add_argument("--init-references", action="store_true",
                        help="Create the References folders and .txt transcripts listed in references.json")
    args = parser.parse_args(argv)
    args.runtime = args.runtime.resolve()
    if args.analyze:
        return analyze(args.analyze)
    if args.init_references:
        return init_references(args.references)
    if args.takes < 1:
        parser.error("--takes must be at least 1")
    testing = bool(args.test_reference) or args.random_weights
    output = (args.output or (TEST_OUTPUT if testing else DEFAULT_OUTPUT)).resolve()
    if testing and output == DEFAULT_OUTPUT.resolve():
        parser.error("test renders must not go into the production output folder")

    manifest = load_manifest(output)
    if args.relipsync:
        if not manifest["lines"]:
            parser.error(f"no {MANIFEST} in {output}")
        finalize(output, manifest, args.rhubarb, not args.no_lipsync, parse_choices(args.choose))
        return 0

    lines = select_lines(read_cues(args.cues, args.timeline, args.fps), args.lines)
    if args.test_reference:
        transcript = args.test_transcript or ""
        if transcript.startswith("@"):
            transcript = Path(transcript[1:]).read_text(encoding="utf-8-sig").strip()
        transcript = transcript or read_transcript(args.test_reference, "")
        if not transcript:
            parser.error("--test-reference needs --test-transcript")
        clip = Reference(args.test_reference.resolve(), transcript, "neutral", "test")
        references = {line.character: {"neutral": [clip]} for line in lines}
        missing = []
    else:
        references, missing = load_references(args.references)
    plans = build_plan(lines, references, args.takes, args.seed)
    print_plan(plans)
    if missing:
        log(f"{len(missing)} reference clips listed but not recorded yet (first: {missing[0]})")
    if args.dry_run:
        environment_report(args)
        return 0
    if not any(plan.takes for plan in plans):
        log("Nothing to render: record reference clips first (see Production/E01/Audio/Voice/REFERENCE_RECORDING.md)")
        return 2
    generate(plans, args, output, manifest)
    finalize(output, manifest, args.rhubarb, not args.no_lipsync, parse_choices(args.choose))
    log(f"Takes, manifest and lip sync written to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
