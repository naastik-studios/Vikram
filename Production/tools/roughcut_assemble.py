"""Caption and join the Chapter 1 rough cut on the approved radio play.

Inputs:
- Production/E01/RoughCut/E01_RoughCut_Timeline.json (roughcut_timeline.py)
- Unity frames per scene in Renders/RoughCut/<scene>/frames/frame_00000.png ... (RoughCutBuild)
- the approved sound of each scene, Renders/E01_RadioPlay/<scene>.wav (radio_play.py); it is used as it is
- the series intro and end credits movies

Per scene it writes Renders/RoughCut/<scene>/<scene>.mp4 with Hindi captions. The sound of a scene runs a little
past its last frame (room tone), so the last picture is held and fades out over that tail. Then it joins intro, scenes
and credits into Production/E01/Unity_Review/E01_Chapter1_RoughCut.mp4 at 1920x1080, 24 fps. The scenes keep the
levels of the approved mix; only intro and credits are levelled to it.

    python -X utf8 Production/tools/roughcut_assemble.py --ffmpeg <ffmpeg.exe> --ffprobe <ffprobe.exe>
    python -X utf8 Production/tools/roughcut_assemble.py --scenes SC02 --no-join ...
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import wave

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parents[1]
sys.path.insert(0, str(TOOLS))
import compose_sc04_unity as sc04  # noqa: E402

TIMELINE = ROOT / "Production" / "E01" / "RoughCut" / "E01_RoughCut_Timeline.json"
WORK = ROOT / "Renders" / "RoughCut"
OUTPUT = ROOT / "Production" / "E01" / "Unity_Review" / "E01_Chapter1_RoughCut.mp4"
RADIO = ROOT / "Renders" / "E01_RadioPlay"
PART_LUFS = -16.0  # intro and credits; the approved mix is at -16.1
FADE_S = 1.0  # picture fade at the end of a scene, inside the sound's tail
WIDTH, HEIGHT = 1920, 1080

def run(cmd, **kw):
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as stream:
        return stream.getnframes() / stream.getframerate()


def loudness(args, path: Path) -> float:
    out = subprocess.run([args.ffmpeg, "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    match = re.findall(r"I:\s+(-?[\d.]+) LUFS", out)
    return float(match[-1]) if match else -70.0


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


def scene_movie(args, scene: dict, fps: int) -> Path:
    sid = scene["id"]
    work = WORK / sid
    work.mkdir(parents=True, exist_ok=True)
    frames = work / "frames"
    total = scene["total_frames"]
    missing = [i for i in range(total) if not (frames / f"frame_{i:05d}.png").is_file()]
    if missing:
        raise FileNotFoundError(f"{sid}: {len(missing)} of {total} frames missing in {frames} (first {missing[0]})")
    sound = RADIO / f"{sid}.wav"
    seconds = wav_seconds(sound)
    tail = seconds - total / fps
    if not 0 <= tail < 5:
        raise ValueError(f"{sid}: the radio play ({seconds:.1f} s) does not fit the picture ({total / fps:.1f} s)")

    (work / "captions.ass").write_text(captions(scene, fps, args.font), encoding="utf-8")
    movie = work / f"{sid}.mp4"
    run([args.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-framerate", fps, "-start_number", 0,
         "-i", frames / "frame_%05d.png", "-i", sound, "-map", "0:v:0", "-map", "1:a:0",
         "-vf", f"scale={WIDTH}:{HEIGHT}:flags=lanczos,ass=captions.ass,tpad=stop_mode=clone:stop_duration={tail:.4f},"
                f"fade=t=out:st={seconds - FADE_S:.4f}:d={FADE_S}", "-frames:v", round(seconds * fps),
         "-c:v", "libx264", "-crf", 18, "-preset", "fast", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "256k", "-ar", 48000, movie], cwd=work)
    print(f"{sid}: {movie} ({seconds:.1f} s)")
    return movie


def join(args, parts: list[tuple[Path, bool]]) -> None:
    """Scale every part to 1920x1080 at 24 fps, level the ones marked True to PART_LUFS, and concatenate."""
    inputs, chains = [], []
    for i, (part, level) in enumerate(parts):
        gain = PART_LUFS - loudness(args, part) if level else 0.0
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
    fps = timeline["fps"]
    wanted = set(args.scenes.split(",")) if args.scenes else None
    movies = {}
    for scene in timeline["scenes"]:
        movie = WORK / scene["id"] / f"{scene['id']}.mp4"
        if wanted is None or scene["id"] in wanted:
            movie = scene_movie(args, scene, fps)
        movies[scene["id"]] = movie
    if args.no_join:
        return
    parts = [(ROOT / item, True) if item.endswith(".mp4") else (movies[item], False) for item in timeline["assembly"]]
    join(args, parts)


if __name__ == "__main__":
    main()
