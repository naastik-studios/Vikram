"""Generate instrumental film cues locally with the ACE-Step 1.5 GGUF runtime."""

import argparse
import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time

from gpu_lock import gpu_lock


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RUNTIME = ROOT / "Renders" / "Tools" / "ACE-Step.cpp"
DEFAULT_OUTPUT = ROOT / "Renders" / "Audio" / "Music"
DEFAULT_MODEL = "acestep-v15-sft-Q8_0.gguf"
SUPPORT_MODELS = ("Qwen3-Embedding-0.6B-Q8_0.gguf", "vae-BF16.gguf")

# Sampler presets by DiT family. Turbo is distilled to 8 steps and ignores CFG.
# SFT and base follow the ACE-Step 1.5 "best quality" guidance for non-turbo
# DiTs (32-64 steps, APG guidance 7.0, shift 3.0). acestep.cpp implements the
# same APG guidance as the Python reference, so the scale carries over.
PRESETS = {
    "turbo": {"inference_steps": 8, "guidance_scale": 1.0, "shift": 3.0},
    "sft": {"inference_steps": 50, "guidance_scale": 7.0, "shift": 3.0},
    "base": {"inference_steps": 50, "guidance_scale": 7.0, "shift": 3.0},
}


def model_family(model):
    name = model.lower()
    for family in ("turbo", "sft", "base"):
        if f"-{family}" in name:
            return family
    raise ValueError(f"Cannot tell whether {model} is a turbo, SFT or base DiT. Pass --steps, --guidance and --shift.")


def model_tag(model):
    """Short label for file names, e.g. sft-Q8_0 or turbo-Q4_K_M."""
    stem = model.removesuffix(".gguf")
    return stem.removeprefix("acestep-v15-")


def cue_file_for(scope):
    return ROOT / "Production" / scope / "Audio" / "Music" / "Music_Cues.json"


def find_executable(runtime):
    name = "ace-synth.exe" if os.name == "nt" else "ace-synth"
    for directory in (runtime, runtime / "build" / "Release", runtime / "build"):
        executable = directory / name
        if executable.is_file():
            return executable
    raise FileNotFoundError(f"Could not find {name} under {runtime}. Set --runtime-dir to the ACE-Step.cpp folder.")


def make_request(cue, duration, seed, model, sampler, solver):
    return {
        "task_type": "text2music",
        "caption": cue["caption"],
        "lyrics": cue.get("lyrics", "[Instrumental]"),
        "bpm": cue["bpm"],
        "duration": duration,
        "keyscale": cue["keyscale"],
        "timesignature": cue["timesignature"],
        "vocal_language": "unknown",
        "synth_model": model,
        "synth_batch_size": 1,
        "inference_steps": sampler["inference_steps"],
        "guidance_scale": sampler["guidance_scale"],
        "shift": sampler["shift"],
        "solver": solver,
        # ace-synth peak-normalizes its output. 0 keeps every peak instead of
        # clipping the top 0.001 % of samples, so mastering sees the real waveform.
        "peak_clip": 0,
        "output_format": "wav24",
        "seed": seed,
    }


def read_wav_format(path):
    """Return (channels, rate, bits, frames) from a PCM RIFF/WAVE file."""
    with open(path, "rb") as stream:
        riff, _, wave_id = struct.unpack("<4sI4s", stream.read(12))
        if riff != b"RIFF" or wave_id != b"WAVE":
            raise ValueError(f"{path.name} is not a WAV file.")
        fmt = None
        while True:
            header = stream.read(8)
            if len(header) < 8:
                raise ValueError(f"{path.name} has no data chunk.")
            chunk, size = struct.unpack("<4sI", header)
            if chunk == b"fmt ":
                fmt = struct.unpack("<HHIIHH", stream.read(16))
                stream.seek(size - 16 + (size & 1), os.SEEK_CUR)
            elif chunk == b"data":
                if fmt is None:
                    raise ValueError(f"{path.name} has data before fmt.")
                _, channels, rate, _, block, bits = fmt
                sample = stream.read(min(size, 1 << 20))
                if not any(sample):
                    raise ValueError("ACE-Step produced a silent WAV.")
                return channels, rate, bits, size // block
            else:
                stream.seek(size + (size & 1), os.SEEK_CUR)


def prefetch(path):
    """Read a model file once, front to back, so the runtime's page faults hit the file cache.

    ace-synth memory-maps the GGUF files. On the project's laptop HDD its scattered
    page faults load at a few MB/s while other jobs use the disk, against roughly
    90 MB/s for one sequential read, so a cold load drops from minutes to seconds.
    """
    buffer = bytearray(8 << 20)
    with open(path, "rb", buffering=0) as stream:
        while stream.readinto(buffer):
            pass


def run_ace_synth(command, work, models, request):
    """Run ace-synth, echo its log, prefetch each model just before its stage, return stage timings."""
    prefetch(models / SUPPORT_MODELS[0])
    triggers = {"[Load] CondEncoder backend": models / request["synth_model"],
                "[Store] Unload DiT": models / SUPPORT_MODELS[1]}
    timings = {}
    process = subprocess.Popen(command, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for raw in process.stdout:
        line = raw.decode("utf-8", errors="replace").rstrip()
        print(line, flush=True)
        for marker, path in list(triggers.items()):
            if marker in line:
                threading.Thread(target=prefetch, args=(path,), daemon=True).start()
                del triggers[marker]
        found = re.search(r"\[(DiT-Generate)\] Total: ([\d.]+) ms|\[(VAE-Decode) Batch0\] Decode: ([\d.]+) ms", line)
        if found:
            stage, value = (found.group(1), found.group(2)) if found.group(1) else (found.group(3), found.group(4))
            timings[stage] = float(value) / 1000
    if process.wait() != 0:
        raise subprocess.CalledProcessError(process.returncode, command)
    return timings


def synthesize(runtime, device, request, destination, extra_args=()):
    executable = find_executable(runtime)
    models = runtime / "models"
    required = (request["synth_model"], *SUPPORT_MODELS)
    missing = [name for name in required if not (models / name).is_file()]
    if missing:
        raise FileNotFoundError(f"Missing model files in {models}: {', '.join(missing)}")
    if destination.exists():
        raise FileExistsError(f"Output already exists at {destination}. Use a different --seed or --output-dir.")

    # Windows builds of the native CLI use narrow paths. Relative ASCII names
    # work even when the project and the subprocess working directory use Hindi.
    with tempfile.TemporaryDirectory(prefix="cue-", dir=runtime) as temporary:
        work = Path(temporary)
        (work / "cue.json").write_text(json.dumps(request) + "\n", encoding="utf-8")
        command = [str(executable), "--models", "../models", "--request", "cue.json",
                   "--vae-chunk", "128", "--vae-overlap", "16"]
        if device != "auto":
            command.extend(("--device", device))
        command.extend(extra_args)
        started = time.perf_counter()
        timings = run_ace_synth(command, work, models, request)
        timings["total"] = time.perf_counter() - started

        # ace-synth writes one numbered WAV next to the request.
        audio = work / "cue0.wav"
        channels, rate, bits, frames = read_wav_format(audio)
        if (channels, rate, bits) != (2, 48000, 24):
            raise ValueError(f"Expected a stereo, 48 kHz, 24-bit WAV from ace-synth, got {channels} ch, {rate} Hz, {bits}-bit.")
        seconds = frames / rate
        if abs(seconds - request["duration"]) > 0.25:
            raise ValueError(f"Unexpected WAV duration: {seconds:.2f}s.")

        destination.parent.mkdir(parents=True, exist_ok=True)
        with audio.open("rb") as source, destination.open("xb") as output:
            try:
                shutil.copyfileobj(source, output)
            except BaseException:
                output.close()
                destination.unlink()
                raise
    return timings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cue", nargs="?", help="cue ID from the cue sheet")
    parser.add_argument("--episode", default="E01",
                        help="folder under Production that holds Audio/Music/Music_Cues.json: E01, E02... or Series (default: E01)")
    parser.add_argument("--list", action="store_true", help="list available cues and their durations")
    parser.add_argument("--dry-run", action="store_true", help="print the request without loading a model")
    parser.add_argument("--runtime-dir", default=DEFAULT_RUNTIME, type=Path, help="ACE-Step.cpp folder with models/")
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT, type=Path, help="directory for the generated WAVs")
    parser.add_argument("--device", default="CPU",
                        help="ACE-Step device (default: CPU). The GTX 1650 is Vulkan1; GPU runs wait for the shared GPU lock")
    parser.add_argument("--model", default=DEFAULT_MODEL,
                        help=f"DiT GGUF in the models folder (default: {DEFAULT_MODEL}; the old default was acestep-v15-turbo-Q4_K_M.gguf)")
    parser.add_argument("--steps", type=int, help="override the preset diffusion steps")
    parser.add_argument("--guidance", type=float, help="override the preset APG guidance scale (1.0 disables it)")
    parser.add_argument("--shift", type=float, help="override the preset timestep shift")
    parser.add_argument("--solver", default="euler", choices=("euler", "sde", "dpm3m", "stork4"), help="DiT solver (default: euler)")
    parser.add_argument("--duration", type=int, help="override the cue duration in seconds")
    parser.add_argument("--seed", type=int, help="override the cue seed")
    parser.add_argument("--takes", type=int, default=1, help="number of takes, with consecutive seeds from --seed (default: 1)")
    parser.add_argument("--split-cfg", action="store_true",
                        help="run the guided and unguided DiT passes separately (ace-synth --no-batch-cfg); "
                             "needed on the GTX 1650 for cues longer than about 30 s")
    parser.add_argument("--no-gpu-lock", action="store_true",
                        help="do not take the shared GPU lock, because the caller already holds it")
    args = parser.parse_args()
    if not re.fullmatch(r"E[0-9]{2,3}|Series", args.episode):
        parser.error("episode must look like E01, or be Series")
    cue_file = cue_file_for(args.episode)
    try:
        sheet = json.loads(cue_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        parser.error(f"could not read {cue_file}: {error}")
    # Keys that start with an underscore hold notes, not cues.
    cues = {name: cue for name, cue in sheet.items() if not name.startswith("_")}

    if args.list:
        for name, cue in cues.items():
            print(f"{name:<20} {cue['duration']:>3}s  {cue['label']}")
        return
    if args.cue is None:
        parser.error("select a cue or use --list")
    if args.cue not in cues:
        parser.error(f"unknown cue {args.cue!r}. Available cues: {', '.join(cues)}")

    cue = cues[args.cue]
    duration = cue["duration"] if args.duration is None else args.duration
    first_seed = cue["seed"] if args.seed is None else args.seed
    if not 10 <= duration <= 600:
        parser.error("duration must be between 10 and 600 seconds")
    if not 1 <= args.takes <= 20:
        parser.error("takes must be between 1 and 20")
    if not (0 <= first_seed and first_seed + args.takes <= 2**63):
        parser.error("seed must be a nonnegative signed 64-bit integer")
    if not args.model.endswith(".gguf") or Path(args.model).name != args.model:
        parser.error("model must be a .gguf file name inside the models folder")

    overrides = {"inference_steps": args.steps, "guidance_scale": args.guidance, "shift": args.shift}
    try:
        sampler = dict(PRESETS[model_family(args.model)])
    except ValueError as error:
        if None in overrides.values():
            parser.error(str(error))
        sampler = {}
    sampler.update({key: value for key, value in overrides.items() if value is not None})
    if not 1 <= sampler["inference_steps"] <= 100:
        parser.error("steps must be between 1 and 100")

    tag = model_tag(args.model)
    takes = []
    for seed in range(first_seed, first_seed + args.takes):
        request = make_request(cue, duration, seed, args.model, sampler, args.solver)
        destination = args.output_dir.resolve() / f"{args.episode}_{args.cue}_{duration}s_{seed}_{tag}.wav"
        takes.append((seed, request, destination))
    if args.dry_run:
        for _, request, destination in takes:
            print(json.dumps(request, indent=2))
            print(f"-> {destination}")
        return

    # The 4 GB GPU is shared with Unity renders and voice generation. One lock
    # covers all takes of this run, so another job cannot slip in between them.
    use_lock = args.device.upper() != "CPU" and not args.no_gpu_lock
    failures = 0
    try:
        with gpu_lock("music", poll=5.0) if use_lock else contextlib.nullcontext():
            for seed, request, destination in takes:
                try:
                    timings = synthesize(args.runtime_dir.resolve(), args.device, request, destination,
                                         ("--no-batch-cfg",) if args.split_cfg else ())
                except (OSError, ValueError, subprocess.CalledProcessError) as error:
                    print(f"Music generation failed for seed {seed}: {error}", file=sys.stderr)
                    failures += 1
                    continue
                stages = ", ".join(f"{name} {seconds:.0f}s" for name, seconds in timings.items() if name != "total")
                print(f"{destination}  ({timings['total']:.0f}s on {args.device}; {stages})", flush=True)
    except TimeoutError as error:
        parser.exit(1, f"Music generation did not start: {error}\n")
    if failures:
        parser.exit(1, f"{failures} of {args.takes} takes failed\n")


if __name__ == "__main__":
    # Preserve Devanagari paths when Windows redirects output to a pipe or log.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
