"""Design each character's voice once, then lock it for every chapter (STORY_TO_VIDEO.md stage 2).

Reads Production/Series/Audio/voice_design.json. Every candidate (a Parler voice plus a description of the person)
reads the character's test lines once per seed. The script judges every take the same way voice_chapter.py does
(Whisper CER, speech rate, pitch contour and wobble, plus the median pitch) and writes an audition folder:

    Renders/Voice_Design/<Character>/<rank>_<Character>_<candidate>-<voice>_s<seed>_l<line>.wav
    Renders/Voice_Design/index.txt          ranked per character, with what Whisper heard

The user listens and picks. ``--pick`` writes the pick to Production/Series/Audio/VOICE_BIBLE.json (voice,
description, seed). voice_chapter.py reads the bible for every chapter, so a character sounds the same
everywhere and each line needs only one take.

    $py = 'Renders/Tools/IndicParler/venv/Scripts/python.exe'
    & $py -X utf8 Production/tools/voice_design.py --dry-run
    & $py -X utf8 Production/tools/voice_design.py                       # render and judge every audition
    & $py -X utf8 Production/tools/voice_design.py --characters Ojha,Chela
    & $py -X utf8 Production/tools/voice_design.py --pick Vikram=B:4101,Betal=A:4202
    & $py -X utf8 Production/tools/voice_design.py --lock-rest            # also lock "locked_without_audition"

GPU work runs under the shared lock (owner "voice"). Re-runs render only missing takes.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import sys

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parents[1]
sys.path.insert(0, str(TOOLS))
import voice_parler as vp  # noqa: E402

os.environ.setdefault("HF_HOME", str(vp.HF_CACHE))

SPEC = ROOT / "Production" / "Series" / "Audio" / "voice_design.json"
BIBLE = ROOT / "Production" / "Series" / "Audio" / "VOICE_BIBLE.json"
OUT = ROOT / "Renders" / "Voice_Design"


def jobs(spec: dict, only: set | None) -> list[dict]:
    out = []
    for char, entry in spec["characters"].items():
        if only and char not in only:
            continue
        for cand in entry["candidates"]:
            for n, line in enumerate(entry["lines"], 1):
                for seed in spec["seeds"]:
                    out.append({"character": char, "candidate": cand["id"], "voice": cand["voice"], "person": cand["person"],
                                "pronoun": entry.get("pronoun", "he"), "line": n, "text": line["text"],
                                "delivery": line["delivery"], "seed": seed,
                                "file": f"Renders/Voice_Design/{char}/takes/{char}_{cand['id']}-{cand['voice']}_s{seed}_l{n}.wav"})
    return out


def describe(job: dict) -> str:
    import voice_chapter as vc
    cast = {job["character"]: (job["voice"], job["person"], job["pronoun"])}
    return vc.description({"speaker": job["character"], "text": job["text"], "delivery": job["delivery"]}, cast)


def f0_median(signal, np) -> float:
    frame, hop = int(vp.RATE * 0.04), int(vp.RATE * 0.02)
    lo, hi = int(vp.RATE / 320), int(vp.RATE / 65)
    if len(signal) < frame:
        return 0.0
    level = np.sqrt((signal ** 2).mean()) + 1e-9
    f0 = []
    for s in range(0, len(signal) - frame, hop):
        x = signal[s:s + frame]
        if np.sqrt((x ** 2).mean()) < level * 0.5:
            continue
        x = x - x.mean()
        ac = np.correlate(x, x, "full")[frame - 1:]
        if ac[0] > 0:
            lag = lo + int(np.argmax(ac[lo:hi]))
            if ac[lag] / ac[0] > 0.45:
                f0.append(vp.RATE / lag)
    return float(np.median(f0)) if f0 else 0.0


def render(todo: list[dict], report: dict, np) -> None:
    import voice_chapter as vc
    from gpu_lock import gpu_lock, refresh
    with gpu_lock("voice", poll=1.0):
        tts = vp.load_parler()
        for job in todo:
            wav = vc.batch_takes(tts, describe(job), job["text"], job["seed"], 1, np)[0]
            path = ROOT / job["file"]
            vp.write_wav(path, vp.level(wav, np) if len(wav) else wav, np)
            seconds = len(wav) / vp.RATE
            report[job["file"]] = {**job, "description": describe(job), "seconds": round(seconds, 3),
                                   "chars_per_s": round(vp.speech_chars(job["text"]) / max(seconds, 1e-3), 1)}
            print(f"  {job['character']:8s} {job['candidate']}-{job['voice']:8s} s{job['seed']} l{job['line']}: {seconds:5.2f}s",
                  flush=True)
            refresh()
            save(report)
        vp.release(tts)
        asr = vp.load_asr()
        for take in report.values():
            if "cer" in take:
                continue
            signal = vp.read_wav(ROOT / take["file"], np)
            take.update(vp.voice_quality(signal, vp.RATE, np))
            take["f0_hz"] = round(f0_median(signal, np), 1)
            take["heard"] = vp.transcribe(asr, signal)
            take["cer"] = round(vp.cer(take["text"], take["heard"]), 3)
            take["sane"] = 7.0 <= take["chars_per_s"] <= 24.0 and take["seconds"] > 0.4
            take["score"] = round(vp.take_score(take), 3)
        vp.release(asr)
    save(report)


def save(report: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "design_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def export(report: dict, spec: dict) -> None:
    """Ranked listening folders: one per character, best candidate first (mean score over its takes)."""
    index = ["Voice design auditions. Listen per character and pick one candidate and seed:",
             "  voice_design.py --pick <Character>=<candidate>:<seed>", ""]
    for char in spec["characters"]:
        takes = [t for t in report.values() if t["character"] == char and "cer" in t]
        if not takes:
            continue
        folder = OUT / char
        for old in folder.glob("*.wav"):
            old.unlink()
        groups = {}
        for t in takes:
            groups.setdefault((t["candidate"], t["seed"]), []).append(t)
        ranked = sorted(groups.items(), key=lambda kv: -sum(t["score"] if t["sane"] and t["cer"] <= vp.MAX_CER else -1
                                                             for t in kv[1]) / len(kv[1]))
        index.append(f"== {char}")
        for rank, ((cand, seed), group) in enumerate(ranked, 1):
            first = group[0]
            ok = all(t["sane"] and t["cer"] <= vp.MAX_CER for t in group)
            index.append(f"  {rank}. {cand} ({first['voice']}) seed {seed}  {'ok' if ok else 'CHECK'}  "
                         f"pitch {sum(t['f0_hz'] for t in group) / len(group):.0f} Hz  "
                         f"contour {sum(t['contour_st'] for t in group) / len(group):.1f} st  "
                         f"cer {max(t['cer'] for t in group):.2f}  | {first['person']}")
            for t in sorted(group, key=lambda t: t["line"]):
                name = f"{rank}_{char}_{cand}-{t['voice']}_s{seed}_l{t['line']}.wav"
                shutil.copyfile(ROOT / t["file"], folder / name)
                index.append(f"       l{t['line']} {t['seconds']:.1f}s {t['chars_per_s']} ch/s heard: {t['heard']}")
        index.append("")
    (OUT / "index.txt").write_text("\n".join(index) + "\n", encoding="utf-8")
    print(OUT / "index.txt")


def pick(spec: dict, picks: str, lock_rest: bool) -> None:
    bible = json.loads(BIBLE.read_text(encoding="utf-8")) if BIBLE.is_file() else {"voices": {}}
    for item in filter(None, (p.strip() for p in picks.split(","))):
        char, choice = item.split("=")
        cand_id, seed = choice.split(":")
        entry = spec["characters"][char]
        cand = next(c for c in entry["candidates"] if c["id"] == cand_id)
        bible["voices"][char] = {"voice": cand["voice"], "person": cand["person"], "pronoun": entry.get("pronoun", "he"),
                                 "seed": int(seed), "picked_from": f"voice_design {cand_id}:{seed}"}
        print(f"{char}: {cand['voice']} seed {seed} | {cand['person']}")
    if lock_rest:
        for char, entry in spec.get("locked_without_audition", {}).items():
            bible["voices"].setdefault(char, {**entry, "seed": None, "picked_from": "locked without audition"})
    BIBLE.write_text(json.dumps(bible, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(BIBLE)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--characters", help="comma-separated characters; default all in the spec")
    parser.add_argument("--pick", help="lock picks, e.g. Vikram=B:4101,Betal=A:4202 (no rendering)")
    parser.add_argument("--lock-rest", action="store_true", help="also lock the spec's locked_without_audition voices")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    if args.pick or args.lock_rest:
        pick(spec, args.pick or "", args.lock_rest)
        return
    only = set(args.characters.split(",")) if args.characters else None
    todo_all = jobs(spec, only)
    report_path = OUT / "design_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.is_file() else {}
    todo = [j for j in todo_all if j["file"] not in report or not (ROOT / j["file"]).is_file()]
    print(f"{len(todo_all)} audition takes, {len(todo)} to render")
    if args.dry_run:
        for j in todo_all[:3]:
            print(j["file"], "|", describe(j))
        return
    import numpy as np
    if todo:
        render(todo, report, np)
    export(report, spec)


if __name__ == "__main__":
    main()
