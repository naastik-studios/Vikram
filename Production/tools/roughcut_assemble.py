"""Mix, caption and join the Chapter 1 rough cut.

Inputs:
- Production/E01/RoughCut/E01_RoughCut_Timeline.json (roughcut_timeline.py)
- Unity frames per scene in Renders/RoughCut/<scene>/frames/frame_00000.png ... (the Unity rough-cut builder)
- chosen voice takes (Renders/E01_Chapter_Voices/Chosen) and each scene's `music_take` in the rough-cut script
- the SC04 testimony frames and soundtrack, re-encoded here without their title captions
- the series intro and end credits movies

Per scene it writes Renders/RoughCut/<scene>/<scene>.mp4 with Hindi captions and a mix of voices and a quiet
score bed (looped with crossfades, about -28 LUFS before ducking, softened and ducked under speech, as approved
for SC04). Then it joins intro, scenes and credits into
Production/E01/Unity_Review/E01_Chapter1_RoughCut.mp4 at 1920x1080, 24 fps, with every part levelled to the
same loudness.

    python -X utf8 Production/tools/roughcut_assemble.py --ffmpeg <ffmpeg.exe> --ffprobe <ffprobe.exe>
    python -X utf8 Production/tools/roughcut_assemble.py --scenes SC02 --no-join ...
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import wave

import numpy as np

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parents[1]
sys.path.insert(0, str(TOOLS))
import compose_sc04_unity as sc04  # noqa: E402

SCRIPT = ROOT / "Production" / "E01" / "RoughCut" / "E01_RoughCut.json"
TIMELINE = ROOT / "Production" / "E01" / "RoughCut" / "E01_RoughCut_Timeline.json"
WORK = ROOT / "Renders" / "RoughCut"
OUTPUT = ROOT / "Production" / "E01" / "Unity_Review" / "E01_Chapter1_RoughCut.mp4"
SC04_FRAMES = ROOT / "Renders" / "Unity" / "E01_SC04" / "frames"
SC04_TIMELINE = ROOT / "Production" / "E01" / "Unity_Review" / "E01_SC04_Unity_Timeline.json"
SC04_SOUNDTRACK = ROOT / "Unity" / "Assets" / "Art" / "E01" / "SC04" / "Soundtrack.wav"
RATE = 48_000
BED_LUFS = -28.0
PART_LUFS = -19.0
WIDTH, HEIGHT = 1920, 1080

VOICE_CHAIN = ("highpass=f=75,equalizer=f=3600:t=q:w=1.4:g=-2,highshelf=f=9000:g=-2.5,"
               "acompressor=threshold=.13:ratio=2:attack=6:release=120:makeup=1.12,"
               "aecho=in_gain=1:out_gain=.95:delays=23|37|61:decays=.07|.05|.03")
SCORE_CHAIN = "highpass=f=55,lowpass=f=6500,equalizer=f=2800:t=q:w=1.2:g=-3"


def run(cmd, **kw):
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as stream:
        rate, channels, width = stream.getframerate(), stream.getnchannels(), stream.getsampwidth()
        raw = stream.readframes(stream.getnframes())
    if width == 2:
        data = np.frombuffer(raw, "<i2").astype(np.float32) / 32767
    elif width == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3)
        data = ((b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16))
                << 8 >> 8).astype(np.float32) / 8388607
    else:
        raise ValueError(f"{path}: unsupported sample width {width}")
    return data.reshape(-1, channels), rate


def write_wav(path: Path, data: np.ndarray) -> None:
    data = data if data.ndim == 2 else data[:, None]
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(data.shape[1])
        stream.setsampwidth(2)
        stream.setframerate(RATE)
        stream.writeframes(np.clip(np.rint(data * 32767), -32768, 32767).astype("<i2").tobytes())


def loudness(args, path: Path) -> float:
    out = subprocess.run([args.ffmpeg, "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    match = re.findall(r"I:\s+(-?[\d.]+) LUFS", out)
    return float(match[-1]) if match else -70.0


def resample(data: np.ndarray, rate: int) -> np.ndarray:
    if rate == RATE:
        return data
    n = int(round(len(data) * RATE / rate))
    x = np.linspace(0, len(data) - 1, n)
    return np.stack([np.interp(x, np.arange(len(data)), data[:, c]) for c in range(data.shape[1])], 1).astype(np.float32)


def score_bed(args, take: Path, seconds: float, work: Path) -> Path:
    """The scene's score take looped with 2 s equal-power crossfades to the scene length, at BED_LUFS."""
    data, rate = read_wav(take)
    data = resample(data if data.shape[1] == 2 else np.repeat(data[:, :1], 2, 1), rate)
    need, fade = int(seconds * RATE), 2 * RATE
    bed = data.copy()
    while len(bed) < need:
        ramp = np.linspace(0, math.pi / 2, fade)[:, None]
        bed[-fade:] = bed[-fade:] * np.cos(ramp) + data[:fade] * np.sin(ramp)
        bed = np.concatenate([bed, data[fade:]])
    bed = bed[:need]
    raw = work / "score_raw.wav"
    write_wav(raw, bed)
    gain = 10 ** ((BED_LUFS - loudness(args, raw)) / 20)
    bed *= gain
    fin, fout = min(len(bed) // 4, int(1.5 * RATE)), min(len(bed) // 4, int(2.2 * RATE))
    bed[:fin] *= np.linspace(0, 1, fin)[:, None]
    bed[-fout:] *= np.linspace(1, 0, fout)[:, None]
    path = work / "score_bed.wav"
    write_wav(path, bed)
    return path


def captions(scene: dict, fps: int, font: str) -> str:
    head = sc04.subtitle_script({"fps": fps, "shots": [{"end_frame_exclusive": 1}], "cues": []}, font, titles=False)
    rows = [f"Dialogue: 0,0:00:00.00,{sc04.ass_time(round(fps * 2.6), fps)},Scene,,0,0,0,,"
            rf"{{\fad(400,500)}}{scene['title']}"]
    for shot in scene["shots"]:
        for line in shot.get("lines", []):
            text = line["text"].replace("{", "｛").replace("}", "｝")
            style = "Dialogue"
            if line["speaker"] == "Narrator":
                text = r"{\i1}" + text
            end = max(line["end_frame_exclusive"] + 6, line["start_frame"] + fps)
            rows.append(f"Dialogue: 0,{sc04.ass_time(line['start_frame'], fps)},{sc04.ass_time(end, fps)},"
                        f"{style},,0,0,0,,{text}")
    return head + "\n".join(rows) + "\n"


def scene_movie(args, scene: dict, fps: int, music: dict) -> Path:
    sid = scene["id"]
    work = WORK / sid
    work.mkdir(parents=True, exist_ok=True)
    frames = work / "frames"
    total = scene["total_frames"]
    seconds = total / fps
    missing = [i for i in range(total) if not (frames / f"frame_{i:05d}.png").is_file()]
    if missing:
        raise FileNotFoundError(f"{sid}: {len(missing)} of {total} frames missing in {frames} (first {missing[0]})")

    dialogue = np.zeros(int(math.ceil(seconds * RATE)) + RATE, np.float32)
    for shot in scene["shots"]:
        for line in shot.get("lines", []):
            if not line.get("audio"):
                continue
            data, rate = read_wav(ROOT / line["audio"])
            voice = resample(data[:, :1], rate)[:, 0]
            start = int(line["start_frame"] / fps * RATE)
            dialogue[start:start + len(voice)] += voice[:len(dialogue) - start]
    dpath = work / "dialogue.wav"
    write_wav(dpath, dialogue[:int(seconds * RATE)])

    inputs = ["-i", dpath]
    take = music.get(scene.get("music"))
    if take:
        inputs += ["-i", score_bed(args, ROOT / take, seconds, work)]
        graph = (f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,{VOICE_CHAIN},asplit=2[dlg][key];"
                 f"[1:a]aformat=sample_rates=48000:channel_layouts=stereo,{SCORE_CHAIN}[bed];"
                 "[bed][key]sidechaincompress=threshold=.02:ratio=6:attack=25:release=600[ducked];"
                 "[dlg][ducked]amix=inputs=2:duration=first:normalize=0,"
                 f"alimiter=limit=.92:level=disabled,apad,atrim=duration={seconds:.6f}[mix]")
    else:
        graph = (f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,{VOICE_CHAIN},"
                 f"alimiter=limit=.92:level=disabled,apad,atrim=duration={seconds:.6f}[mix]")
    mix = work / "mix.wav"
    run([args.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph,
         "-map", "[mix]", "-c:a", "pcm_s16le", "-ar", "48000", mix])

    (work / "captions.ass").write_text(captions(scene, fps, args.font), encoding="utf-8")
    movie = work / f"{sid}.mp4"
    run([args.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-framerate", fps, "-start_number", 0,
         "-i", frames / "frame_%05d.png", "-i", mix, "-map", "0:v:0", "-map", "1:a:0",
         "-vf", f"scale={WIDTH}:{HEIGHT}:flags=lanczos,ass=captions.ass", "-frames:v", total,
         "-c:v", "libx264", "-crf", 18, "-preset", "fast", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-ar", 48000, movie], cwd=work)
    print(f"{sid}: {movie} ({seconds:.1f} s)")
    return movie


def testimony_movie(args) -> Path:
    out = WORK / "SC04_Testimony.mp4"
    run([sys.executable, "-X", "utf8", TOOLS / "compose_sc04_unity.py", "--frames", SC04_FRAMES,
         "--timeline", SC04_TIMELINE, "--use-soundtrack", SC04_SOUNDTRACK, "--no-titles", "--output", out,
         "--ffmpeg", args.ffmpeg, "--ffprobe", args.ffprobe])
    return out


def join(args, parts: list[Path]) -> None:
    """Scale every part to 1920x1080 at 24 fps, level each to PART_LUFS, and concatenate."""
    inputs, chains = [], []
    for i, part in enumerate(parts):
        gain = PART_LUFS - loudness(args, part)
        inputs += ["-i", str(part)]
        chains.append(f"[{i}:v]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease:flags=lanczos,"
                      f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,fps=24,setsar=1,format=yuv420p[v{i}];"
                      f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={gain:.2f}dB[a{i}]")
    graph = ";".join(chains) + ";" + "".join(f"[v{i}][a{i}]" for i in range(len(parts))) + \
        f"concat=n={len(parts)}:v=1:a=1[v][a];[a]alimiter=limit=.95:level=disabled[af]"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = WORK / "chapter_tmp.mp4"
    run([args.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph,
         "-map", "[v]", "-map", "[af]", "-c:v", "libx264", "-crf", 19, "-preset", "medium", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", tmp])
    os.replace(tmp, OUTPUT)
    duration = float(subprocess.check_output([args.ffprobe, "-v", "error", "-show_entries", "format=duration",
                                              "-of", "csv=p=0", str(OUTPUT)], text=True))
    print(f"{OUTPUT} {duration:.1f} s, {loudness(args, OUTPUT):.1f} LUFS")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    parser.add_argument("--font", default="Nirmala UI" if os.name == "nt" else "FreeSans")
    parser.add_argument("--scenes", help="comma-separated scene ids to (re)build; default all")
    parser.add_argument("--no-join", action="store_true", help="build scene movies only")
    args = parser.parse_args()
    timeline = json.loads(TIMELINE.read_text(encoding="utf-8"))
    script = json.loads(SCRIPT.read_text(encoding="utf-8"))
    music = {s["music"]: s.get("music_take") for s in script["scenes"]}
    fps = timeline["fps"]
    wanted = set(args.scenes.split(",")) if args.scenes else None
    movies = {}
    for scene in timeline["scenes"]:
        movie = WORK / scene["id"] / f"{scene['id']}.mp4"
        if wanted is None or scene["id"] in wanted:
            movie = scene_movie(args, scene, fps, music)
        movies[scene["id"]] = movie
    if args.no_join:
        return
    testimony = testimony_movie(args)
    parts = []
    for item in timeline["assembly"]:
        if item.endswith(".mp4"):
            parts.append(ROOT / item)
        else:
            parts.append(movies[item])
            if item == "SC04":
                parts.append(testimony)
    join(args, parts)


if __name__ == "__main__":
    main()
