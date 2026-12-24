"""Time the Chapter 1 rough cut from its script and the chosen voice takes.

Reads Production/E01/RoughCut/E01_RoughCut.json and the chosen takes in Renders/E01_Chapter_Voices/Chosen
(written by voice_chapter.py), and writes Production/E01/RoughCut/E01_RoughCut_Timeline.json with, per scene,
frame ranges for every shot and the start frame, duration and file of every line. The Unity rough-cut builder
and roughcut_assemble.py both read that timeline.

A shot lasts head_s + each line (voice length + line_gap_s) + tail_s, or its hold_s, whichever is longer.
A line with no chosen take yet gets a placeholder length from its text (about 11 characters a second).

    python -X utf8 Production/tools/roughcut_timeline.py
    python -X utf8 Production/tools/roughcut_timeline.py --lipsync   # also write the Unity viseme track

With --lipsync it runs Rhubarb on every chosen take and aligns the Hindi visemes from the text
(hindi_lipsync.py), writing Unity/Assets/Art/E01/RoughCut/RoughCut_Visemes.json in the same format as the SC04
Unity_Visemes.json, with each cue's start in seconds from the start of its scene and its scene id.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
import re
import wave

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "Production" / "E01" / "RoughCut" / "E01_RoughCut.json"
TIMELINE = ROOT / "Production" / "E01" / "RoughCut" / "E01_RoughCut_Timeline.json"
CHOSEN = ROOT / "Renders" / "E01_Chapter_Voices" / "Chosen"
VISEMES = ROOT / "Unity" / "Assets" / "Art" / "E01" / "RoughCut" / "RoughCut_Visemes.json"


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as stream:
        return stream.getnframes() / stream.getframerate()


def placeholder_seconds(text: str) -> float:
    return max(1.0, len(re.sub(r"[\s।,.?!'\"‘’“”—-]", "", text)) / 11.0)


def build(script: dict) -> dict:
    fps = script["fps"]
    head, tail, gap = script["head_s"], script["tail_s"], script["line_gap_s"]
    scenes = []
    missing = []
    for scene in script["scenes"]:
        frame = 0
        shots = []
        for shot in scene["shots"]:
            if "insert_film" in shot:
                shots.append({**shot, "start_frame": frame, "end_frame_exclusive": frame})
                continue
            t = head
            lines = []
            for n, line in enumerate(shot.get("lines", []), 1):
                line_id = f"{shot['id']}_L{n}"
                take = CHOSEN / f"{line_id}.wav"
                if take.is_file():
                    seconds, audio = wav_seconds(take), take.relative_to(ROOT).as_posix()
                else:
                    seconds, audio = placeholder_seconds(line["text"]), None
                    missing.append(line_id)
                start = frame + round(t * fps)
                lines.append({**line, "line_id": line_id, "start_frame": start, "seconds": round(seconds, 3),
                              "end_frame_exclusive": start + math.ceil(seconds * fps), "audio": audio})
                t += seconds + gap + line.get("pause_after_s", 0)
            t = max(t - (gap if lines else 0) + tail, shot.get("hold_s", 0))
            length = math.ceil(t * fps)
            shots.append({**shot, "lines": lines, "start_frame": frame, "end_frame_exclusive": frame + length})
            frame += length
        scenes.append({k: v for k, v in scene.items() if k != "shots"} | {"shots": shots, "total_frames": frame})
    return {"episode": script["episode"], "fps": fps, "source": SCRIPT.relative_to(ROOT).as_posix(),
            "scenes": scenes, "assembly": script["assembly"], "missing_voice": missing}


def lipsync(timeline: dict) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import hindi_lipsync
    from voice_indicf5 import RHUBARB, rhubarb_cues
    rmap = hindi_lipsync.load_recipes()["rhubarb"]
    work = ROOT / "Renders" / "E01_Chapter_Voices" / "Rhubarb"
    cues = []
    fps = timeline["fps"]
    for scene in timeline["scenes"]:
        for shot in scene["shots"]:
            for line in shot.get("lines", []):
                if not line.get("audio") or line["speaker"] == "Narrator":
                    continue
                wav = ROOT / line["audio"]
                mouth = rhubarb_cues(RHUBARB, wav, work, wav.name)
                cues.append({"speaker": line["speaker"], "scene": scene["id"], "cue_id": line["line_id"],
                             "start": round(line["start_frame"] / fps, 6), "duration": line["seconds"],
                             "mouthCues": mouth,
                             "visemes": hindi_lipsync.align(hindi_lipsync.text_visemes(line["text"]), mouth, rmap)})
                print(f"  {line['line_id']}: {len(cues[-1]['visemes'])} visemes", flush=True)
    VISEMES.parent.mkdir(parents=True, exist_ok=True)
    VISEMES.write_text(json.dumps({"cues": cues}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(VISEMES)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lipsync", action="store_true", help="also write the Unity viseme track")
    args = parser.parse_args()
    script = json.loads(SCRIPT.read_text(encoding="utf-8"))
    timeline = build(script)
    TIMELINE.write_text(json.dumps(timeline, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    fps = timeline["fps"]
    for scene in timeline["scenes"]:
        print(f"{scene['id']}: {len(scene['shots'])} shots, {scene['total_frames'] / fps:6.1f} s")
    total = sum(s["total_frames"] for s in timeline["scenes"]) / fps
    print(f"scenes {total:.1f} s (plus the SC04 testimony film, intro and credits)")
    if timeline["missing_voice"]:
        print(f"{len(timeline['missing_voice'])} lines use placeholder timing (no chosen take yet)")
    print(TIMELINE)
    if args.lipsync:
        lipsync(timeline)


if __name__ == "__main__":
    main()
