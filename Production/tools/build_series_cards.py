"""Build the reusable series intro (15 s) and end credits for one episode.

Stages (default: all, in order):
  text     render every title, card and credit line with correct Devanagari shaping (render_text.ps1)
  blender  build the 3D emblem, 3D titles, carry pose, smashan set and credits props (once; --force to rebuild)
  unity    build the Unity scenes and render the frames (Vikram.Editor.Series.BuildSeriesCards)
  audio    mix the theme music with the procedural sound design
  encode   encode review movies with FFmpeg

Per-episode text lives in Production/Series/Episodes/<EP>.json, series text and credits in
Production/Series/series.json. Only the episode JSON changes between episodes.

  python Production/tools/build_series_cards.py --episode E01
  python Production/tools/build_series_cards.py --episode E02 --stage text unity audio encode
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
SERIES = ROOT / "Production" / "Series"
UNITY_PROJECT = ROOT / "Unity"
UNITY_SERIES = UNITY_PROJECT / "Assets" / "Series"
BLENDER = Path(r"D:\Tools\Blender\blender-5.2.2-windows-x64\blender.exe")
UNITY = Path(r"D:\Unity\Hub\Editor\6000.3.25f1\Editor\Unity.exe")
FFMPEG_DIR = ROOT / "Renders" / "Tools" / "FFmpeg" / "ffmpeg-9.1-essentials_build" / "bin"
RENDER = ROOT / "Renders" / "Series"
FPS = 24

ROZHA, TIRO, MUKTA, ANTON = "RozhaOne/#Rozha One", "TiroDevanagariHindi/#Tiro Devanagari Hindi", "Mukta/#Mukta", "Anton/#Anton"


def display(text: str) -> str:
    """Rozha One has no Devanagari digit glyphs (it draws १ as 1), so titles with digits use Tiro."""
    return TIRO if any("०" <= ch <= "९" for ch in text) else ROZHA


def run(command, **kwargs):
    print("+", " ".join(str(c) for c in command), flush=True)
    subprocess.run([str(c) for c in command], check=True, **kwargs)


def render_spec(items, output: Path, name: str):
    spec = {"fontRoot": "Production/Series/Fonts", "output": output.relative_to(ROOT).as_posix(), "items": items}
    path = RENDER / "specs" / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
         ROOT / "Production" / "tools" / "render_text.ps1", "-Spec", path])


def stage_text(episode: dict, series: dict):
    brand = series["brand"]
    items = [
        {"id": "Title_VikramBetal", "text": series["seriesTitleHi"], "font": display(series["seriesTitleHi"]), "size": 256, "outline": True},
        {"id": "Title_TarkPachisi", "text": series["seriesSubtitleHi"], "font": TIRO, "size": 220, "outline": True},
        {"id": "Intro_Presents", "text": series["presentsHi"], "font": MUKTA, "weight": "SemiBold", "size": 120},
        {"id": "Brand_Wordmark", "text": brand["wordmark"], "font": ANTON, "size": 260},
        {"id": "Brand_Tagline", "text": brand["tagline"], "font": MUKTA, "weight": "Medium", "size": 110},
        {"id": "Brand_TaglineHi", "text": brand["taglineHi"], "font": MUKTA, "weight": "Bold", "size": 120},
        {"id": "Brand_Website", "text": brand["website"], "font": MUKTA, "weight": "SemiBold", "size": 96},
        {"id": "Brand_Email", "text": brand["email"], "font": MUKTA, "weight": "Regular", "size": 80},
        {"id": "Credits_Disclaimer", "text": series["disclaimerHi"], "font": MUKTA, "weight": "Regular", "size": 64},
    ]
    for i, social in enumerate(brand["socials"]):
        items.append({"id": f"Social_{i:02d}_Label", "text": social["label"], "font": MUKTA, "weight": "Bold", "size": 64})
        items.append({"id": f"Social_{i:02d}_Handle", "text": social["handle"], "font": MUKTA, "weight": "Regular", "size": 64})
    for title in ("SCIENCE", "REASON", "HUMANITY", "LOGIC"):
        items.append({"id": f"Spine_{title.title()}", "text": title, "font": TIRO, "size": 150})
    roll = []
    for i, block in enumerate(series["credits"]):
        names = episode.get(block["episodeKey"], block["names"]) if block.get("episodeKey") else block["names"]
        items.append({"id": f"Credit_{i:02d}_RoleHi", "text": block["roleHi"], "font": MUKTA, "weight": "SemiBold", "size": 72})
        items.append({"id": f"Credit_{i:02d}_RoleEn", "text": block["roleEn"].upper(), "font": MUKTA, "weight": "Medium", "size": 48})
        roll.append({"kind": "roleHi", "id": f"Credit_{i:02d}_RoleHi"})
        roll.append({"kind": "roleEn", "id": f"Credit_{i:02d}_RoleEn"})
        for j, name in enumerate(names):
            item_id = f"Credit_{i:02d}_Name_{j}"
            items.append({"id": item_id, "text": name, "font": MUKTA, "weight": "Bold", "size": 84})
            roll.append({"kind": "name", "id": item_id})
        roll.append({"kind": "gap"})
    render_spec(items, UNITY_SERIES / "Text", "series_text")

    ep_dir = UNITY_SERIES / "Episodes" / episode["episode"]
    ep_items = [
        {"id": "Card_ChapterNumber", "text": episode["chapterNumberHi"], "font": MUKTA, "weight": "SemiBold", "size": 130},
        {"id": "Card_ChapterTitle", "text": episode["chapterTitleHi"], "font": display(episode["chapterTitleHi"]), "size": 230},
        {"id": "Card_ChapterTitleEn", "text": episode["chapterTitleEn"].upper(), "font": MUKTA, "weight": "Medium", "size": 70},
        {"id": "End_Title", "text": episode["endHi"], "font": display(episode["endHi"]), "size": 200},
        {"id": "End_NextLabel", "text": episode["nextLabelHi"], "font": MUKTA, "weight": "Medium", "size": 90},
        {"id": "End_NextTitle", "text": episode["nextTitleHi"], "font": display(episode["nextTitleHi"]), "size": 150},
    ]
    render_spec(ep_items, ep_dir / "Text", f"{episode['episode']}_text")
    layout = {"episode": episode["episode"], "roll": roll,
              "socials": [{"label": f"Social_{i:02d}_Label", "handle": f"Social_{i:02d}_Handle"} for i in range(len(brand["socials"]))]}
    (ep_dir / "SeriesCards.json").write_text(json.dumps(layout, ensure_ascii=False, indent=1), encoding="utf-8")


def stage_blender(force: bool):
    script = ROOT / "Blender" / "tools" / "build_series_assets.py"
    jobs = [
        ("brand", None, UNITY_SERIES / "Intro" / "Models" / "Series_Title3D.fbx"),
        ("carry", ROOT / "Blender" / "Characters" / "Betal" / "Betal_Hero.blend", UNITY_SERIES / "Intro" / "Models" / "Intro_VikramBetal_Carry.fbx"),
        ("smashan", ROOT / "Blender" / "Sets" / "SET_Smashan.blend", UNITY_SERIES / "Intro" / "Models" / "Intro_Smashan.fbx"),
        ("props", None, UNITY_SERIES / "Credits" / "Models" / "Credits_BooksLantern.fbx"),
    ]
    logs = RENDER / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    for part, blend, output in jobs:
        if output.is_file() and not force:
            print(f"skip blender {part}: {output.name} exists")
            continue
        command = [BLENDER, "--background"]
        command += [blend] if blend else ["--factory-startup"]
        command += ["--python-exit-code", "1", "--python", script, "--", "--part", part]
        with open(logs / f"blender_{part}.log", "w", encoding="utf-8", errors="replace") as log:
            run(command, stdout=log, stderr=subprocess.STDOUT)


def stage_unity(episode: str, only: str = ""):
    log = RENDER / "logs" / f"unity_{episode}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    lock = [sys.executable, ROOT / "Production" / "tools" / "gpu_lock.py", "--owner", "unity-series", "--"]
    run(lock + [UNITY, "-batchmode", "-force-d3d11", "-projectPath", UNITY_PROJECT,
                "-executeMethod", "Vikram.Editor.Series.BuildSeriesCards.BuildAndRender",
                "-vikramEpisode", episode, "-vikramOutput", RENDER / episode, "-vikramOnly", only or "all",
                "-logFile", log, "-quit"])


def stage_audio(episode: str):
    run([BLENDER.parent / "5.2" / "python" / "bin" / "python.exe", "-X", "utf8", ROOT / "Production" / "tools" / "series_sound_design.py", "--episode", episode])


def stage_encode(episode: str, only: str = ""):
    ffmpeg = FFMPEG_DIR / "ffmpeg.exe"
    out = RENDER / episode
    review = ROOT / "Production" / episode / "Unity_Review"
    review.mkdir(parents=True, exist_ok=True)
    for name, audio in (("Intro", out / "Intro_Mix.wav"), ("Credits", out / "Credits_Mix.wav")):
        if only and only != name.lower():
            continue
        frames = out / name / "frame_%05d.png"
        movie = review / f"{episode}_Series_{name}.mp4"
        command = [ffmpeg, "-hide_banner", "-loglevel", "warning", "-y", "-framerate", FPS, "-start_number", 0, "-i", frames]
        if audio.is_file():
            command += ["-i", audio, "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "256k", "-ar", 48000, "-shortest"]
        command += ["-c:v", "libx264", "-preset", "slow", "-crf", 15, "-pix_fmt", "yuv420p", "-movflags", "+faststart", movie]
        run(command)
        print(f"MOVIE {movie}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--episode", default="E01")
    parser.add_argument("--stage", nargs="*", default=["text", "blender", "unity", "audio", "encode"])
    parser.add_argument("--force", action="store_true", help="rebuild Blender assets even if exported")
    parser.add_argument("--only", choices=["intro", "credits"], help="render and encode only the intro or the credits")
    args = parser.parse_args()
    episode = json.loads((SERIES / "Episodes" / f"{args.episode}.json").read_text(encoding="utf-8"))
    series = json.loads((SERIES / "series.json").read_text(encoding="utf-8"))
    os.environ["PATH"] = str(FFMPEG_DIR) + os.pathsep + os.environ.get("PATH", "")
    for stage in args.stage:
        {"text": lambda: stage_text(episode, series), "blender": lambda: stage_blender(args.force),
         "unity": lambda: stage_unity(args.episode, args.only or ""), "audio": lambda: stage_audio(args.episode),
         "encode": lambda: stage_encode(args.episode, args.only or "")}[stage]()


if __name__ == "__main__":
    main()
