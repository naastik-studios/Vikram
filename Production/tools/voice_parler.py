"""Expressive Hindi dialogue for the locked SC04 cut with AI4Bharat Indic Parler-TTS.

Indic Parler-TTS (Apache-2.0, https://huggingface.co/ai4bharat/indic-parler-tts) speaks Hindi in named
voices and takes the delivery from a plain-text description: tone, emotion, pace and recording quality.
It needs no reference recordings. For every line of the Unity timeline this tool:

1. writes a description from the character's voice and the line's delivery note (questions probe,
   recollections hesitate, orders are firm) at a natural, slightly quick conversational pace;
2. renders several takes with different seeds on the GPU;
3. trims each take and rejects takes that run on or mumble (speech rate outside a sane range);
4. transcribes every take with Whisper (large-v3-turbo) and rejects takes whose words drift from the line;
5. keeps the take that fits the line's slot in the locked cut (from its start frame to just before the
   next line) with the best balance of phrase-level intonation (pitch contour over syllables) and a steady
   voice (little frame-to-frame pitch wobble, which is heard as a rolling or warbling sound);
6. resamples to 48 kHz and levels each line to -20 dBFS RMS (peaks under -1 dBFS).

It then writes the dialogue mix at the cut's length, rebuilds the lip-sync track (Rhubarb timing plus
the Hindi visemes from hindi_lipsync.py) into Unity/Assets/Art/E01/SC04/Unity_Visemes.json, and
updates the caption end frames in the Unity timeline.

Setup (once): a venv in Renders/Tools/IndicParler/venv with CUDA PyTorch,
``pip install git+https://github.com/huggingface/parler-tts.git soundfile "protobuf>=4.25,<5" sentencepiece==0.2.0``.
The weights (3.6 GB) download from Hugging Face on first use into HF_CACHE below. It must be an ASCII path:
the SentencePiece tokenizer cannot open files under the Devanagari project folder.

    $py = 'Renders/Tools/IndicParler/venv/Scripts/python.exe'
    & $py -X utf8 Production/tools/voice_parler.py --dry-run
    & $py -X utf8 Production/tools/voice_parler.py --takes 4
    & $py -X utf8 Production/tools/voice_parler.py --lines L01,L05 --takes 6
    & $py -X utf8 Production/tools/voice_parler.py --rescore     # re-judge existing takes, rebuild the mix
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import re
import sys
import wave

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parents[1]
sys.path.insert(0, str(TOOLS))
import hindi_lipsync  # noqa: E402
from voice_indicf5 import RHUBARB, rhubarb_cues  # noqa: E402

MODEL_REPO = "ai4bharat/indic-parler-tts"
TIMELINE = ROOT / "Production" / "E01" / "Unity_Review" / "E01_SC04_Unity_Timeline.json"
CUE_SHEET = ROOT / "Production" / "E01" / "E01_SC04_Dialogue_Cues.csv"
VISEMES = ROOT / "Unity" / "Assets" / "Art" / "E01" / "SC04" / "Unity_Visemes.json"
OUT = ROOT / "Renders" / "E01_SC04_Dialogue_Parler"
HF_CACHE = Path(r"D:\Tools\IndicParler\hf")
RATE = 48_000
TARGET_RMS_DB = -20.0
PEAK_DB = -1.0
GUARD_FRAMES = 3

# Named Indic Parler-TTS Hindi voices and how each character sounds.
CAST = {
    "Gopal": ("Aman", "a boatman in his thirties with a warm, clear, mid-pitched voice"),
    "Vikram": ("Rohit", "a king in his late thirties with a calm, smooth, low-pitched voice and quiet authority"),
}
QUALITY = ("The recording is of very high quality, with the voice sounding clear, smooth and very close up, "
           "with no background noise.")
ASR_REPO = "openai/whisper-large-v3-turbo"
MAX_CER = 0.35


def delivery(cue: dict) -> tuple[str, str]:
    """Mood and pace words for a line, from its text and the cue sheet's delivery note."""
    note = (cue.get("delivery") or "").lower()
    text = cue["dialogue_hi"]
    if "?" in text:
        mood = "probing, curious and intent"
    elif any(w in note for w in ("hesitat", "uncertain", "admit", "unsure", "doubt")):
        mood = "hesitant, honest and slightly troubled"
    elif any(w in note for w in ("recall", "remember", "memory", "attention", "niece")):
        mood = "vivid, reflective and slightly emotional"
    elif any(w in note for w in ("order", "record", "write", "command", "firm", "instruct", "clerk")):
        mood = "firm and decisive"
    elif any(w in note for w in ("emphas", "changed", "stress")):
        mood = "sincere and emphatic"
    else:
        mood = "natural and engaged"
    pace = "at a brisk, natural conversational pace" if len(text) > 40 else "at a natural, slightly quick pace"
    return mood, pace


def description(cue: dict) -> str:
    speaker, voice = CAST[cue["speaker_id"]]
    mood, pace = delivery(cue)
    return (f"{speaker} speaks {pace} in a {mood} tone. His speech is expressive, with natural rises and falls "
            f"in pitch, and his Hindi diction is clear. He is {voice}. {QUALITY}")


# --------------------------------------------------------------------------- audio analysis

def trim(signal, rate, np):
    """Cut model edge silence and any long trailing pause (with whatever follows it)."""
    block = rate // 100
    padded = np.pad(signal, (0, -len(signal) % block)).reshape(-1, block)
    rms = np.sqrt((padded ** 2).mean(axis=1))
    active = rms > max(0.004, rms.max() * 0.04)
    idx = np.flatnonzero(active)
    if not len(idx):
        return signal[:0]
    first, last = idx[0], idx[-1]
    # A silence longer than 0.7 s after speech usually precedes a hallucinated tail: stop there.
    run = 0
    for i in range(first, last + 1):
        run = 0 if active[i] else run + 1
        if run > 70:
            last = i - run
            break
    start = max(0, first - 3) * block
    end = min(len(signal), (last + 6) * block)
    out = signal[start:end].copy()
    fade = min(len(out) // 2, rate // 200)
    if fade:
        ramp = np.linspace(0, 1, fade)
        out[:fade] *= ramp
        out[-fade:] *= ramp[::-1]
    return out


def pitch_track(signal, rate, np):
    """Voiced pitch in semitones about the median, every 10 ms (autocorrelation, 40 ms frames); NaN when unvoiced."""
    frame, hop = int(rate * 0.04), int(rate * 0.01)
    lo, hi = int(rate / 300), int(rate / 70)
    level = np.sqrt((signal ** 2).mean()) + 1e-9
    f0 = []
    for start in range(0, len(signal) - frame, hop):
        x = signal[start:start + frame]
        value = np.nan
        if np.sqrt((x ** 2).mean()) >= level * 0.5:
            x = x - x.mean()
            ac = np.correlate(x, x, "full")[frame - 1:]
            if ac[0] > 0:
                lag = lo + int(np.argmax(ac[lo:hi]))
                if ac[lag] / ac[0] > 0.45:
                    value = rate / lag
        f0.append(value)
    f0 = np.array(f0, float)
    voiced = ~np.isnan(f0)
    if voiced.sum() < 8:
        return f0
    semis = np.full_like(f0, np.nan)
    semis[voiced] = 12 * np.log2(f0[voiced] / np.median(f0[voiced]))
    semis[np.abs(semis) > 12] = np.nan  # octave errors
    return semis


def voice_quality(signal, rate, np) -> dict:
    """Intonation (contour spread after smoothing out wobble) and wobble (10 ms pitch jitter), in semitones."""
    semis = pitch_track(signal, rate, np)
    voiced = ~np.isnan(semis)
    if voiced.sum() < 12:
        return {"contour_st": 0.0, "wobble_st": 9.0, "voiced": round(float(voiced.mean()), 3) if len(semis) else 0.0}
    steps = []
    smooth = np.full_like(semis, np.nan)
    for i in np.flatnonzero(voiced):
        smooth[i] = np.nanmedian(semis[max(0, i - 7):i + 8])
        if i + 1 < len(semis) and voiced[i + 1]:
            steps.append(abs(semis[i + 1] - semis[i]))
    contour = float(np.nanstd(smooth))
    wobble = float(np.median(steps)) if steps else 9.0
    return {"contour_st": round(contour, 2), "wobble_st": round(wobble, 3), "voiced": round(float(voiced.mean()), 3)}


def normalise_hindi(text: str) -> str:
    """Devanagari letters only; nukta dropped and chandrabindu read as anusvara, as Whisper often writes them."""
    return re.sub(r"[^\u0900-\u097F]|[\u0964\u0965\u093C]", "", text).replace("\u0901", "\u0902")


def cer(reference: str, hypothesis: str) -> float:
    ref, hyp = normalise_hindi(reference), normalise_hindi(hypothesis)
    if not ref:
        return 0.0
    row = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, row[0] = row[0], i
        for j, h in enumerate(hyp, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (r != h))
    return row[-1] / len(ref)


def take_score(take: dict) -> float:
    """Higher is better: intonation, minus wobble and misread words."""
    return take.get("contour_st", 0.0) - 6.0 * take.get("wobble_st", 0.0) - 4.0 * take.get("cer", 0.0)


def choose(entry: dict) -> None:
    takes = entry["takes"]
    pool = ([k for k in takes if k["sane"] and k["fits"] and k.get("cer", 0) <= MAX_CER]
            or [k for k in takes if k["sane"] and k["fits"]] or [k for k in takes if k["fits"]])
    entry["chosen"] = (max(pool, key=take_score) if pool else min(takes, key=lambda k: k["seconds"]))["take"]


def load_parler():
    """Indic Parler-TTS on the GPU in fp16 with the DAC codec in fp32. Returns a dict for generate_take()."""
    import os
    os.environ.setdefault("HF_HOME", str(HF_CACHE))
    import torch
    from parler_tts import ParlerTTSForConditionalGeneration
    from transformers import AutoTokenizer
    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32
    model = ParlerTTSForConditionalGeneration.from_pretrained(MODEL_REPO, torch_dtype=dtype).to(device)
    model.audio_encoder.float()  # the DAC codec returns silence/NaN in half precision on the GTX 1650
    return {"model": model, "device": device, "native": model.config.sampling_rate,
            "tokenizer": AutoTokenizer.from_pretrained(MODEL_REPO),
            "desc_tokenizer": AutoTokenizer.from_pretrained(model.config.text_encoder._name_or_path)}


def generate_take(tts: dict, description_text: str, text: str, seed: int, np):
    """One sampled take at RATE, trimmed but not levelled."""
    import torch
    import torchaudio
    device = tts["device"]
    desc = tts["desc_tokenizer"](description_text, return_tensors="pt").to(device)
    prompt = tts["tokenizer"](text, return_tensors="pt").to(device)
    torch.manual_seed(seed)
    with torch.no_grad():
        audio = tts["model"].generate(input_ids=desc.input_ids, attention_mask=desc.attention_mask,
                                      prompt_input_ids=prompt.input_ids, prompt_attention_mask=prompt.attention_mask,
                                      do_sample=True, temperature=1.0)
    wav = torchaudio.functional.resample(audio.float().cpu().reshape(1, -1), tts["native"], RATE)[0].numpy()
    return trim(wav, RATE, np)


def generate_takes(tts: dict, description_text: str, text: str, seed: int, count: int, np) -> list:
    """``count`` sampled takes in one batch (much faster than one at a time on a small GPU).

    The batch is seeded once, so the takes are reproducible for a given seed and count, not one by one."""
    import torch
    import torchaudio
    device = tts["device"]
    desc = tts["desc_tokenizer"]([description_text] * count, return_tensors="pt").to(device)
    prompt = tts["tokenizer"]([text] * count, return_tensors="pt").to(device)
    torch.manual_seed(seed)
    with torch.no_grad():
        out = tts["model"].generate(input_ids=desc.input_ids, attention_mask=desc.attention_mask,
                                    prompt_input_ids=prompt.input_ids, prompt_attention_mask=prompt.attention_mask,
                                    do_sample=True, temperature=1.0, return_dict_in_generate=True)
    takes = []
    for audio, length in zip(out.sequences, out.audios_length):
        wav = torchaudio.functional.resample(audio[:length].float().cpu().reshape(1, -1), tts["native"], RATE)[0]
        takes.append(trim(wav.numpy(), RATE, np))
    return takes


def release(obj) -> None:
    """Drop a model and free GPU memory before loading the next one (4 GB card)."""
    import gc
    import torch
    if isinstance(obj, dict):
        obj.clear()
    elif hasattr(obj, "model"):
        obj.model = None  # a transformers pipeline
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def load_asr():
    import os
    os.environ.setdefault("HF_HOME", str(HF_CACHE))
    import torch
    from transformers import pipeline
    device = "cuda" if torch.cuda.is_available() else "cpu"
    # Full precision: in fp16 Whisper returns only "!!!" on the GTX 1650 (Turing 16-series).
    return pipeline("automatic-speech-recognition", model=ASR_REPO, device=device, torch_dtype=torch.float32)


def transcribe(asr, signal) -> str:
    """What Whisper hears in a RATE-Hz take (empty for takes under 0.25 s)."""
    import torch
    import torchaudio
    if len(signal) <= RATE // 4:
        return ""
    mono16 = torchaudio.functional.resample(torch.from_numpy(signal.copy()), RATE, 16000).numpy()
    return asr({"raw": mono16, "sampling_rate": 16000},
               generate_kwargs={"language": "hindi", "task": "transcribe"})["text"].strip()


def judge(report: dict, cues: list, np) -> None:
    """Transcribe and measure every take, then choose one per line."""
    asr = load_asr()
    for cue in cues:
        entry = report[cue["cue_id"]]
        for take in entry["takes"]:
            signal = read_wav(Path(take["file"]), np)
            take.update(voice_quality(signal, RATE, np))
            heard = transcribe(asr, signal)
            take["heard"] = heard
            take["cer"] = round(cer(cue["dialogue_hi"], heard), 3)
            take["score"] = round(take_score(take), 3)
        choose(entry)
        best = next(k for k in entry["takes"] if k["take"] == entry["chosen"])
        print(f"  {cue['cue_id']}: take {best['take']} score {best['score']} contour {best['contour_st']} "
              f"wobble {best['wobble_st']} cer {best['cer']} | {best['heard']}", flush=True)
    release(asr)


def read_wav(path: Path, np):
    with wave.open(str(path), "rb") as stream:
        return np.frombuffer(stream.readframes(stream.getnframes()), "<i2").astype(np.float32) / 32767


def speech_chars(text: str) -> int:
    return len(re.sub(r"[\s।,.?!'\"‘’“”—-]", "", text))


def level(signal, np):
    rms = math.sqrt(float((signal ** 2).mean())) + 1e-9
    gain = min(10 ** (TARGET_RMS_DB / 20) / rms, 10 ** (PEAK_DB / 20) / (float(np.abs(signal).max()) + 1e-9))
    return signal * gain


def write_wav(path: Path, signal, np):
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(np.rint(signal * 32767), -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(RATE)
        stream.writeframes(pcm.tobytes())


# --------------------------------------------------------------------------- main

def slots(timeline: dict) -> dict:
    """Latest end frame for each line: before the next line starts, or its shot's end."""
    fps = timeline["fps"]
    shots = {s["id"]: s for s in timeline["shots"]}
    cues = timeline["cues"]
    out = {}
    for i, cue in enumerate(cues):
        nxt = cues[i + 1]["start_frame"] if i + 1 < len(cues) else timeline["total_frames"] - fps // 2
        shot_end = shots[cue["shot_id"]]["end_frame_exclusive"]
        out[cue["cue_id"]] = min(nxt, max(shot_end, cue["end_frame_exclusive"])) - GUARD_FRAMES
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--takes", type=int, default=8)
    parser.add_argument("--lines", help="comma-separated cue suffixes (L01,L05); default all")
    parser.add_argument("--seed", type=int, default=7100)
    parser.add_argument("--dry-run", action="store_true", help="print the descriptions and slots only")
    parser.add_argument("--assemble-only", action="store_true", help="rebuild the mix and lip sync from chosen takes")
    parser.add_argument("--rescore", action="store_true", help="re-judge the existing takes, then rebuild the mix")
    parser.add_argument("--pick", help="takes chosen by ear, e.g. L01=1,L05=3 (applied before assembling)")
    parser.add_argument("--no-unity", action="store_true",
                        help="audition only: write the dialogue mix, leave the Unity lip sync and timeline alone")
    args = parser.parse_args()

    timeline = json.loads(TIMELINE.read_text(encoding="utf-8"))
    with CUE_SHEET.open(encoding="utf-8-sig", newline="") as stream:
        notes = {row["cue_id"]: row.get("delivery", "") for row in csv.DictReader(stream)}
    for cue in timeline["cues"]:
        cue.setdefault("delivery", notes.get(cue["cue_id"], ""))
    fps = timeline["fps"]
    limit = slots(timeline)
    wanted = {f"E01_SC04_{s.strip()}" for s in args.lines.split(",")} if args.lines else None
    cues = [c for c in timeline["cues"] if wanted is None or c["cue_id"] in wanted]
    for cue in cues:
        seconds = (limit[cue["cue_id"]] - cue["start_frame"]) / fps
        print(f"{cue['cue_id']} {cue['speaker_id']:6s} slot {seconds:5.2f}s | {description(cue)}")
    if args.dry_run:
        return

    import numpy as np
    chosen_dir = OUT / "Chosen"
    report_path = OUT / "takes_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.is_file() else {}
    if not (args.assemble_only or args.rescore):
        tts = load_parler()
        print("loaded", MODEL_REPO, "on", tts["device"], "at", tts["native"], "Hz", flush=True)
        for cue in cues:
            cid = cue["cue_id"]
            slot = (limit[cid] - cue["start_frame"]) / fps
            takes = []
            for t in range(args.takes):
                seed = args.seed + 97 * t + int(cid[-2:]) * 7
                wav = generate_take(tts, description(cue), cue["dialogue_hi"], seed, np)
                seconds = len(wav) / RATE
                rate = speech_chars(cue["dialogue_hi"]) / max(seconds, 1e-3)
                ok = 7.0 <= rate <= 24.0 and seconds > 0.4
                path = OUT / "Takes" / cid / f"{cid}_{cue['speaker_id']}_t{t + 1}.wav"
                write_wav(path, level(wav, np) if len(wav) else wav, np)
                takes.append({"take": t + 1, "seed": seed, "seconds": round(seconds, 3), "chars_per_s": round(rate, 1),
                              "fits": seconds <= slot, "sane": ok, "file": str(path)})
                print(f"  {cid} t{t + 1}: {seconds:5.2f}s (slot {slot:.2f}) {rate:4.1f} ch/s"
                      f"{'' if ok else ' REJECT'}", flush=True)
            report[cid] = {"description": description(cue), "slot_s": round(slot, 3), "takes": takes, "chosen": 1}
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

        release(tts)
    if not args.assemble_only:
        import os
        os.environ.setdefault("HF_HOME", str(HF_CACHE))
        print("judging takes with", ASR_REPO, flush=True)
        judge(report, [c for c in cues if c["cue_id"] in report], np)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if args.pick:
        # Choices made by ear override the automatic pick and are kept in the report.
        for item in args.pick.split(","):
            line, take = item.strip().split("=")
            entry = report[f"E01_SC04_{line.strip()}"]
            take = int(take)
            if not any(k["take"] == take for k in entry["takes"]):
                raise SystemExit(f"{line} has no take {take}")
            entry["chosen"], entry["picked_by_ear"] = take, True
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    # ---------------------------------------------------------------- assemble the mix and lip sync
    total = math.ceil(timeline["total_frames"] * RATE / fps)
    mix = np.zeros(total, np.float32)
    lip = json.loads(VISEMES.read_text(encoding="utf-8"))
    lip_by_id = {c.get("cue_id"): c for c in lip["cues"]}
    rmap = hindi_lipsync.load_recipes()["rhubarb"]
    for cue in timeline["cues"]:
        cid = cue["cue_id"]
        if cid not in report:
            raise SystemExit(f"No Parler take for {cid}; render it first")
        entry = report[cid]
        take = next(k for k in entry["takes"] if k["take"] == entry["chosen"])
        signal = read_wav(Path(take["file"]), np)
        slot_samples = int((limit[cid] - cue["start_frame"]) / fps * RATE)
        if len(signal) > slot_samples:  # last resort: a short fade rather than overlapping the next line
            print(f"  {cid}: chosen take runs {len(signal) / RATE:.2f}s over a {slot_samples / RATE:.2f}s slot; trimming")
            signal = signal[:slot_samples]
            signal[-RATE // 50:] *= np.linspace(1, 0, RATE // 50)
        chosen = chosen_dir / f"{cid}_{cue['speaker_id']}.wav"
        write_wav(chosen, signal, np)
        start = round(cue["start_frame"] * RATE / fps)
        mix[start:start + len(signal)] += signal
        mouth = rhubarb_cues(RHUBARB, chosen, OUT / "Rhubarb", chosen.name)
        target = lip_by_id.get(cid)
        if target is None:
            target = {"speaker": cue["speaker_id"], "cue_id": cid}
            lip["cues"].append(target)
        target.update(start=round(cue["start_frame"] / fps, 6), duration=round(len(signal) / RATE, 6),
                      mouthCues=mouth,
                      visemes=hindi_lipsync.align(hindi_lipsync.text_visemes(cue["dialogue_hi"]), mouth, rmap))
        cue["end_frame_exclusive"] = min(limit[cid] + GUARD_FRAMES, cue["start_frame"] + math.ceil(len(signal) / RATE * fps) + 8)
        cue["audio_file"] = chosen.relative_to(ROOT).as_posix()
        print(f"{cid}: take {entry['chosen']}, {len(signal) / RATE:.2f}s, {len(target['visemes'])} visemes")
    mix_path = OUT / "E01_SC04_Dialogue_Mix.wav"
    write_wav(mix_path, np.clip(mix, -1, 1), np)
    if args.no_unity:
        print("mix", mix_path, "| Unity lip sync and timeline left unchanged (--no-unity)")
        return
    VISEMES.write_text(json.dumps(lip, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    timeline["dialogue_source"] = f"Indic Parler-TTS ({MODEL_REPO}), {mix_path.relative_to(ROOT).as_posix()}"
    TIMELINE.write_text(json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("mix", mix_path, "| lip sync", VISEMES, "| timeline", TIMELINE)


if __name__ == "__main__":
    main()
