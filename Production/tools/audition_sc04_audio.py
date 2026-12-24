"""Build an audio-only listening pack for SC04, so voice and score can be judged before any Unity rebuild.

Writes into Renders/Audition_SC04:

- Voices_A_then_B.wav: for every line, the previous chosen take (A), a short gap, then the new chosen take (B).
- Voices_B_alternatives.wav: for every line, the three best-scoring new takes in order, so a different take
  can be picked by ear (``--pick L05=3``).
- SC04_Mix_new.wav: the full scene soundtrack (new voices, foley, quieter score) from compose_sc04_unity.py.
- SC04_Mix_previous.wav: the soundtrack currently in Unity, for comparison.
- index.txt: what plays when, with each take's measurements.

    $py = 'Renders/Tools/IndicParler/venv/Scripts/python.exe'
    & $py -X utf8 Production/tools/audition_sc04_audio.py --ffmpeg <ffmpeg.exe> --ffprobe <ffprobe.exe>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import wave

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
NEW = ROOT / "Renders" / "E01_SC04_Dialogue_Parler"
OLD = ROOT / "Renders" / "E01_SC04_Dialogue_Parler_v1"
OUT = ROOT / "Renders" / "Audition_SC04"
TIMELINE = ROOT / "Production" / "E01" / "Unity_Review" / "E01_SC04_Unity_Timeline.json"
UNITY_SOUNDTRACK = ROOT / "Unity" / "Assets" / "Art" / "E01" / "SC04" / "Soundtrack.wav"
RATE = 48_000


def read(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as stream:
        return np.frombuffer(stream.readframes(stream.getnframes()), "<i2").astype(np.float32) / 32767


def write(path: Path, signal: np.ndarray) -> None:
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(RATE)
        stream.writeframes(np.clip(np.rint(signal * 32767), -32768, 32767).astype("<i2").tobytes())


def silence(seconds: float) -> np.ndarray:
    return np.zeros(int(seconds * RATE), np.float32)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    new = json.loads((NEW / "takes_report.json").read_text(encoding="utf-8"))
    old = json.loads((OLD / "takes_report.json").read_text(encoding="utf-8"))
    timeline = json.loads(TIMELINE.read_text(encoding="utf-8"))
    lines = {c["cue_id"]: c for c in timeline["cues"]}

    ab, alts, index = [], [], ["Voices_A_then_B.wav  (A = previous take, B = new take)"]
    clock = 0.0
    for cid in sorted(new):
        entry = new[cid]
        a = next(k for k in old[cid]["takes"] if k["take"] == old[cid]["chosen"])
        b = next(k for k in entry["takes"] if k["take"] == entry["chosen"])
        a_sig = read(Path(a["file"].replace("E01_SC04_Dialogue_Parler", "E01_SC04_Dialogue_Parler_v1")))
        b_sig = read(Path(b["file"]))
        index.append(f"{clock:6.1f}s  {cid[-3:]}  {lines[cid]['speaker_id']}: {lines[cid]['dialogue_hi']}")
        index.append(f"         A then B (new take {b['take']}: contour {b.get('contour_st')} st, "
                     f"wobble {b.get('wobble_st')} st, heard '{b.get('heard', '')}')")
        for part in (a_sig, silence(0.6), b_sig, silence(1.4)):
            ab.append(part)
            clock += len(part) / RATE
    write(OUT / "Voices_A_then_B.wav", np.concatenate(ab))

    index += ["", "Voices_B_alternatives.wav  (three best new takes per line, best first)"]
    clock = 0.0
    for cid in sorted(new):
        ranked = sorted([k for k in new[cid]["takes"] if k["fits"] and k["sane"]],
                        key=lambda k: k.get("score", 0), reverse=True)[:3]
        index.append(f"{clock:6.1f}s  {cid[-3:]}: takes {', '.join(str(k['take']) for k in ranked)}")
        for k in ranked:
            for part in (read(Path(k["file"])), silence(0.7)):
                alts.append(part)
                clock += len(part) / RATE
        alts.append(silence(1.0))
        clock += 1.0
    write(OUT / "Voices_B_alternatives.wav", np.concatenate(alts))

    if UNITY_SOUNDTRACK.is_file():
        shutil.copy2(UNITY_SOUNDTRACK, OUT / "SC04_Mix_previous.wav")
    subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "Production" / "tools" / "compose_sc04_unity.py"),
                    "--mix-only", "--dialogue", str(NEW / "E01_SC04_Dialogue_Mix.wav"), "--timeline", str(TIMELINE),
                    "--output", str(OUT / "SC04_Mix_new.wav"), "--ffmpeg", args.ffmpeg, "--ffprobe", args.ffprobe],
                   check=True)
    (OUT / "index.txt").write_text("\n".join(index) + "\n", encoding="utf-8")
    print("\n".join(index))
    print("written to", OUT)


if __name__ == "__main__":
    main()
