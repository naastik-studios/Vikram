"""Hindi voice takes for every dialogue line of the Chapter 1 rough cut, with Indic Parler-TTS.

Reads Production/E01/RoughCut/E01_RoughCut.json (shots with ``lines``; ``insert_film`` shots are skipped) and,
for every line ``<shot_id>_L<n>``:

1. builds a voice description from the speaker's cast entry below and the line's ``delivery`` note;
2. renders N takes with seeds fixed per line (long lines are spoken sentence group by sentence group and
   joined with a short pause, because Parler drifts on long prompts);
3. trims, levels to -20 dBFS RMS (peaks under -1 dBFS) and writes 48 kHz mono takes;
4. judges every take with the voice_parler checks: speech rate 7-24 chars/s, Whisper large-v3-turbo CER,
   intonation contour and pitch wobble, and rejects takes longer than 1.6x the line's median take;
5. picks the best take (a pick made by ear is never overwritten) and exports the audition folder and the
   chosen takes.

GPU work runs under the shared lock (gpu_lock.py, owner "voice"). Parler and Whisper are loaded one after
the other. Re-runs only render lines that are missing takes and only judge takes that have not been judged.

    $py = 'Renders/Tools/IndicParler/venv/Scripts/python.exe'
    & $py -X utf8 Production/tools/voice_chapter.py --dry-run
    & $py -X utf8 Production/tools/voice_chapter.py --takes 8
    & $py -X utf8 Production/tools/voice_chapter.py --scenes SC02,SC03 --takes 8
    & $py -X utf8 Production/tools/voice_chapter.py --lines SC02_SH05_L1 --force   # re-render a line
    & $py -X utf8 Production/tools/voice_chapter.py --rescore                      # re-judge, re-pick
    & $py -X utf8 Production/tools/voice_chapter.py --pick SC01_SH05_L1=3,SC02_SH07_L2=5
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
import zlib

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parents[1]
sys.path.insert(0, str(TOOLS))
import voice_parler as vp  # noqa: E402
from gpu_lock import gpu_lock, refresh as refresh_lock  # noqa: E402

os.environ.setdefault("HF_HOME", str(vp.HF_CACHE))  # before torch/transformers are imported

ROUGH_CUT = ROOT / "Production" / "E01" / "RoughCut" / "E01_RoughCut.json"
OUT = ROOT / "Renders" / "E01_Chapter_Voices"
AUDITION = ROOT / "Renders" / "Audition_Chapter"
BASE_SEED = 9100
LONG_RATIO = 1.6       # takes longer than this times the line's median take are rejected
CHUNK_CHARS = 110      # lines longer than this are spoken in sentence groups of at most this many characters
CHUNK_GAP_S = 0.28
CLEAN_CER = 0.12       # passing takes within this CER (or best + 0.05) are preferred when picking

# Speaker -> (Parler voice, who they are, pronoun). The model card lists four Hindi voices: Rohit and Aman
# (male), Divya and Rani (female). Vikram and Gopal keep their SC04 voices. Hindi has no third male voice,
# so Betal, the Guard, the Halwai and Nandu borrow named male voices of the same model from other languages.
# A probe (one Hindi line, 3 takes each, Whisper CER and median pitch) chose them; Sanjay and Karan were
# dropped because they stopped mid-line. See Production/E01/Audio/Voice/CHAPTER_VOICES.md.
#   Aman 104 Hz, Rohit 137 Hz | Bhanu 172 Hz (Chhattisgarhi), Aryan 141 Hz, most expressive (Sanskrit),
#   Nikhil 146 Hz and Varun 128 Hz (Marathi); CER 0.03-0.09 for all of these.
CAST = {
    "Vikram": ("Rohit", "a king in his late thirties with a calm, smooth, low-pitched voice and quiet authority", "he"),
    "Gopal": ("Aman", "a boatman in his thirties with a warm, clear, mid-pitched voice", "he"),
    "Narrator": ("Divya", "a woman in her thirties, a calm and warm storyteller with a clear, mid-pitched voice", "she"),
    "Betal": ("Bhanu", "a dry, wry, sharp-witted man in his late forties with a clear, slightly high-pitched voice", "he"),
    "Guard": ("Nikhil", "a young palace guard in his twenties with a plain, clear, mid-pitched voice", "he"),
    "Halwai": ("Aryan", "a plump, older sweet-seller in his fifties with a full, round, warm voice", "he"),
    "Nandu": ("Varun", "a tired gatekeeper in his thirties with a plain, soft, low-pitched voice", "he"),
}
# The series voice bible (Production/Series/Audio/VOICE_BIBLE.json, written by voice_design.py --pick) wins over
# CAST: a locked character keeps the same voice, description and seed in every chapter.
BIBLE = ROOT / "Production" / "Series" / "Audio" / "VOICE_BIBLE.json"
BIBLE_SEEDS: dict[str, int] = {}
if BIBLE.is_file():
    for _name, _v in json.loads(BIBLE.read_text(encoding="utf-8")).get("voices", {}).items():
        CAST[_name] = (_v["voice"], _v["person"], _v.get("pronoun", "he"))
        if _v.get("seed") is not None:
            BIBLE_SEEDS[_name] = int(_v["seed"])

# Words that made Parler voices sound gravelly or breathy: never put them in a description.
BANNED = re.compile(r"\b(rough|raspy|rasping|gravelly|gravel|hoarse|harsh|gruff|husky|breathy|whisper\w*)\b", re.I)


# --------------------------------------------------------------------------- script and descriptions

def load_lines(scenes: set | None = None) -> list[dict]:
    cut = json.loads(ROUGH_CUT.read_text(encoding="utf-8"))
    lines = []
    for scene in cut["scenes"]:
        if scenes and scene["id"] not in scenes:
            continue
        for shot in scene["shots"]:
            if shot.get("insert_film"):
                continue
            for n, line in enumerate(shot.get("lines", []), 1):
                lines.append({"line_id": f"{shot['id']}_L{n}", "scene": scene["id"], "shot": shot["id"],
                              "speaker": line["speaker"], "text": line["text"],
                              "delivery": line.get("delivery", "")})
    return lines


def tone(note: str) -> str:
    """The delivery note as a tone phrase: stage directions out, 'slow' read as 'measured'."""
    note = BANNED.sub("", note.lower())
    note = re.sub(r"\bafter a pause;?\s*", "", note)
    note = re.sub(r"\b(very |slightly )?slow(er)?\b", "measured", note)
    note = re.sub(r"\s*;\s*", ", ", note)
    return re.sub(r"\s{2,}", " ", note).strip(" ,") or "natural and engaged"


def description(line: dict, cast: dict = CAST) -> str:
    if line["speaker"] not in cast:
        raise SystemExit(f"{line['speaker']} has no voice yet: audition it with voice_design.py and lock it with --pick")
    voice, person, pronoun = cast[line["speaker"]]
    poss = "her" if pronoun == "she" else "his"
    if line["speaker"] == "Narrator":
        pace = "at a natural, slightly quick storytelling pace"  # "calm ... pace" gave about 9 chars/s: too slow
    elif len(line["text"]) > 40:
        pace = "at a brisk, natural conversational pace"
    else:
        pace = "at a natural, slightly quick pace"
    mood = tone(line["delivery"])
    if "?" in line["text"] and "question" not in mood and "prob" not in mood:
        mood += ", asking a real question"
    text = (f"{voice} speaks {pace}, and the delivery is {mood}. {poss.capitalize()} speech is expressive, with "
            f"natural rises and falls in pitch, and {poss} Hindi diction is clear. {pronoun.capitalize()} is "
            f"{person}. {vp.QUALITY}")
    return BANNED.sub("", text)


def chunks(text: str, limit: int = CHUNK_CHARS) -> list[str]:
    """Sentence groups of at most ``limit`` characters (a single longer sentence stays whole)."""
    if limit <= 0 or len(text) <= limit:
        return [text]
    sentences = [s.strip() for s in re.findall(r"[^।?!]+[।?!]*", text) if s.strip()]
    out = []
    for sentence in sentences:
        if out and len(out[-1]) + 1 + len(sentence) <= limit:
            out[-1] += " " + sentence
        else:
            out.append(sentence)
    return out


def line_seed(line_id: str, take: int = 1) -> int:
    return BASE_SEED + zlib.crc32(line_id.encode()) % 5000 + 97 * (take - 1)


# --------------------------------------------------------------------------- render and judge

def batch_takes(tts: dict, desc: str, text: str, seed: int, count: int, np) -> list:
    """generate_takes, halving the batch if the 4 GB card runs out of memory."""
    import torch
    try:
        return vp.generate_takes(tts, desc, text, seed, count, np)
    except torch.cuda.OutOfMemoryError:
        if count == 1:
            raise
        torch.cuda.empty_cache()
        half = count // 2
        print(f"    out of GPU memory at batch {count}; splitting", flush=True)
        return (batch_takes(tts, desc, text, seed, half, np)
                + batch_takes(tts, desc, text, seed + 1, count - half, np))


def render_line(tts: dict, line: dict, takes: int, np, out: Path = OUT, cast: dict = CAST, batch: int = 4,
                chunk_chars: int = CHUNK_CHARS) -> dict:
    """Takes are made in batches of ``batch``; batch b of chunk c is seeded line_seed + 97 b + 13 c."""
    lid, desc = line["line_id"], description(line, cast)
    parts = chunks(line["text"], chunk_chars)
    gap = np.zeros(int(CHUNK_GAP_S * vp.RATE), np.float32)
    per_part = [[] for _ in parts]
    seeds = []
    for b, first in enumerate(range(0, takes, batch)):
        count = min(batch, takes - first)
        seed = BIBLE_SEEDS.get(line["speaker"], line_seed(lid, 1)) + 97 * b
        seeds += [seed] * count
        for c, part in enumerate(parts):
            per_part[c] += batch_takes(tts, desc, part, seed + 13 * c, count, np)
        refresh_lock()
    rendered = []
    for k in range(1, takes + 1):
        seed = seeds[k - 1]
        pieces = []
        for c in range(len(parts)):
            pieces += [per_part[c][k - 1], gap] if c + 1 < len(parts) else [per_part[c][k - 1]]
        wav = np.concatenate(pieces) if pieces else np.zeros(0, np.float32)
        seconds = len(wav) / vp.RATE
        rate = vp.speech_chars(line["text"]) / max(seconds, 1e-3)
        sane = 7.0 <= rate <= 24.0 and seconds > 0.4
        path = out / "Takes" / lid / f"{lid}_{line['speaker']}_t{k}.wav"
        vp.write_wav(path, vp.level(wav, np) if len(wav) else wav, np)
        rendered.append({"take": k, "seed": seed, "seconds": round(seconds, 3), "chars_per_s": round(rate, 1),
                         "sane": sane, "file": path.relative_to(ROOT).as_posix()})
        print(f"  {lid} t{k}: {seconds:5.2f}s {rate:4.1f} ch/s{'' if sane else ' REJECT rate'}", flush=True)
    return {"scene": line["scene"], "shot": line["shot"], "speaker": line["speaker"],
            "voice": cast[line["speaker"]][0], "text": line["text"], "delivery": line["delivery"],
            "description": desc, "chunks": len(parts), "takes": rendered, "chosen": None, "picked_by_ear": False}


def judge_take(asr, take: dict, text: str, np) -> None:
    signal = vp.read_wav(ROOT / take["file"], np)
    take.update(vp.voice_quality(signal, vp.RATE, np))
    take["heard"] = vp.transcribe(asr, signal)
    take["cer"] = round(vp.cer(text, take["heard"]), 3)
    take["score"] = round(vp.take_score(take), 3)


def eligible(take: dict) -> bool:
    return take["sane"] and not take.get("too_long") and take.get("cer", 1.0) <= vp.MAX_CER


def choose(entry: dict) -> None:
    """Mark over-long takes and pick the best one, unless a person already picked by ear."""
    import statistics
    takes = entry["takes"]
    lengths = [k["seconds"] for k in takes if k["seconds"] > 0.4]
    median = statistics.median(lengths) if lengths else 0.0
    for k in takes:
        k["too_long"] = bool(median) and k["seconds"] > LONG_RATIO * median
    entry["all_failed_whisper"] = not any(k.get("cer", 1.0) <= vp.MAX_CER for k in takes)
    numbers = {k["take"] for k in takes}
    if entry.get("picked_by_ear") and entry.get("chosen") in numbers:
        return
    entry["picked_by_ear"] = False
    # Among passing takes prefer those whose words are nearly as clean as the line's best take: a lively
    # contour should not win over an inserted or repeated phrase (CER 0.16 against 0.06 in the trial).
    passing = [k for k in takes if eligible(k)]
    clean = max(CLEAN_CER, min((k["cer"] for k in passing), default=0.0) + 0.05)
    pool = ([k for k in passing if k["cer"] <= clean] or passing
            or [k for k in takes if k["sane"] and not k["too_long"]]
            or [k for k in takes if not k["too_long"]] or takes)
    entry["chosen"] = max(pool, key=lambda k: k.get("score", -99))["take"]


def ranked(entry: dict) -> list[dict]:
    return sorted(entry["takes"], key=lambda k: (k["take"] != entry["chosen"], not eligible(k), -k.get("score", -99)))


# --------------------------------------------------------------------------- export

def export(report: dict, order: list[str], np) -> None:
    """Chosen takes, chosen.json, the audition folder and its index."""
    chosen_dir = OUT / "Chosen"
    chosen_dir.mkdir(parents=True, exist_ok=True)
    summary, index = {}, ["Chapter 1 voice takes. Files are ranked best-first; _CHOSEN is the current pick.",
                          f"Flags: REJECT-rate (speech rate outside 7-24 chars/s), LONG (over {LONG_RATIO}x the "
                          f"median take), MISHEARD (Whisper CER over {vp.MAX_CER}).", ""]
    totals: dict[str, float] = {}
    scene_seen = None
    for lid in order:
        entry = report.get(lid)
        if not entry or entry.get("chosen") is None:
            continue
        if entry["scene"] != scene_seen:
            scene_seen = entry["scene"]
            index += [f"===== {scene_seen} =====", ""]
        best = next(k for k in entry["takes"] if k["take"] == entry["chosen"])
        target = chosen_dir / f"{lid}.wav"
        shutil.copyfile(ROOT / best["file"], target)
        summary[lid] = {"scene": entry["scene"], "shot": entry["shot"], "speaker": entry["speaker"],
                        "text": entry["text"], "take": best["take"], "seconds": best["seconds"],
                        "picked_by_ear": entry.get("picked_by_ear", False),
                        "file": target.relative_to(ROOT).as_posix()}
        totals[entry["scene"]] = totals.get(entry["scene"], 0.0) + best["seconds"]

        folder = AUDITION / entry["scene"] / f"{lid}_{entry['speaker']}"
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
        how = "by ear" if entry.get("picked_by_ear") else "auto"
        index += [f"{lid}  {entry['speaker']} ({entry['voice']})  chosen take {best['take']} ({how})"
                  + ("  [ALL TAKES MISHEARD]" if entry.get("all_failed_whisper") else ""),
                  f"  line : {entry['text']}", f"  mood : {entry['delivery']}"]
        for rank, k in enumerate(ranked(entry), 1):
            tag = "_CHOSEN" if k["take"] == entry["chosen"] else ""
            shutil.copyfile(ROOT / k["file"], folder / f"{rank}_{lid}_take{k['take']}{tag}.wav")
            flags = " ".join(f for f, bad in (("REJECT-rate", not k["sane"]), ("LONG", k.get("too_long")),
                                              ("MISHEARD", k.get("cer", 1.0) > vp.MAX_CER)) if bad)
            index.append(f"  {rank}. take {k['take']}{' *' if tag else '  '} {k['seconds']:5.2f}s "
                         f"score {k.get('score', 0):6.2f} cer {k.get('cer', 1.0):4.2f} {flags:<10s} | "
                         f"{k.get('heard', '')}")
        index.append("")
    index.append("Chosen dialogue per scene: " + ", ".join(f"{s} {t:.1f}s" for s, t in totals.items()))
    AUDITION.mkdir(parents=True, exist_ok=True)
    (AUDITION / "index.txt").write_text("\n".join(index) + "\n", encoding="utf-8")
    (OUT / "chosen.json").write_text(json.dumps({"source": "Indic Parler-TTS, voice_chapter.py", "rate": vp.RATE,
                                                 "scene_seconds": {s: round(t, 2) for s, t in totals.items()},
                                                 "lines": summary}, ensure_ascii=False, indent=1) + "\n",
                                     encoding="utf-8")
    print("chosen dialogue:", ", ".join(f"{s} {t:.1f}s" for s, t in totals.items()))
    print("audition", AUDITION, "| chosen", chosen_dir)


# --------------------------------------------------------------------------- main

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--takes", type=int, default=8)
    parser.add_argument("--scenes", help="comma-separated scene ids (SC02,SC03); default all")
    parser.add_argument("--lines", help="comma-separated line ids (SC02_SH05_L1) or shot ids; default all")
    parser.add_argument("--batch", type=int, default=4, help="takes rendered together on the GPU")
    parser.add_argument("--chunk-chars", type=int, default=CHUNK_CHARS,
                        help="speak lines longer than this in sentence groups of at most this many characters; "
                             "a small value (e.g. 40) renders one sentence at a time")
    parser.add_argument("--force", action="store_true", help="re-render the selected lines even if takes exist")
    parser.add_argument("--rescore", action="store_true", help="re-judge the existing takes of the selected lines")
    parser.add_argument("--pick", help="takes chosen by ear, e.g. SC01_SH05_L1=3 (no rendering; re-exports)")
    parser.add_argument("--dry-run", action="store_true", help="print the lines and descriptions only")
    args = parser.parse_args()

    scenes = {s.strip() for s in args.scenes.split(",")} if args.scenes else None
    every = load_lines()
    order = [l["line_id"] for l in every]
    lines = [l for l in every if not scenes or l["scene"] in scenes]
    if args.lines:
        wanted = [w.strip() for w in args.lines.split(",")]
        lines = [l for l in lines if l["line_id"] in wanted or l["shot"] in wanted]
    for line in lines:
        print(f"{line['line_id']:15s} {line['speaker']:8s} {len(chunks(line['text'], args.chunk_chars))} part(s) | {description(line)}")
    print(len(lines), "lines")
    if args.dry_run:
        return

    import numpy as np
    report_path = OUT / "takes_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.is_file() else {}

    def save():
        report_path.parent.mkdir(parents=True, exist_ok=True)
        ordered = {k: report[k] for k in order if k in report}
        ordered.update({k: v for k, v in report.items() if k not in ordered})
        report_path.write_text(json.dumps(ordered, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    if args.pick:
        for item in args.pick.split(","):
            lid, take = (s.strip() for s in item.split("="))
            if lid not in report or not any(k["take"] == int(take) for k in report[lid]["takes"]):
                raise SystemExit(f"{lid} has no take {take}")
            report[lid]["chosen"], report[lid]["picked_by_ear"] = int(take), True
        save()
        export(report, order, np)
        return

    def needs_render(line):
        entry = report.get(line["line_id"])
        if args.force or entry is None:
            return True
        same = entry["text"] == line["text"] and entry["description"] == description(line)
        files = all((ROOT / k["file"]).is_file() for k in entry["takes"])
        return not (same and files and len(entry["takes"]) >= args.takes)

    todo = [] if args.rescore else [l for l in lines if needs_render(l)]
    with gpu_lock("voice", poll=1.0):
        if todo:
            tts = vp.load_parler()
            print("loaded", vp.MODEL_REPO, "on", tts["device"], flush=True)
            for line in todo:
                old = report.get(line["line_id"])
                entry = render_line(tts, line, args.takes, np, batch=args.batch, chunk_chars=args.chunk_chars)
                if old and old.get("picked_by_ear"):  # keep the person's pick if that take number still exists
                    entry["chosen"], entry["picked_by_ear"] = old["chosen"], True
                    print(f"  {line['line_id']}: kept the pick by ear (take {old['chosen']}); re-audition it")
                report[line["line_id"]] = entry
                save()
            vp.release(tts)
        judge = [l["line_id"] for l in lines if l["line_id"] in report
                 and (args.rescore or any("cer" not in k for k in report[l["line_id"]]["takes"]))]
        if judge:
            print("judging", len(judge), "lines with", vp.ASR_REPO, flush=True)
            asr = vp.load_asr()
            for lid in judge:
                entry = report[lid]
                for take in entry["takes"]:
                    if args.rescore or "cer" not in take:
                        judge_take(asr, take, entry["text"], np)
                refresh_lock()
                choose(entry)
                best = next(k for k in entry["takes"] if k["take"] == entry["chosen"])
                print(f"  {lid}: take {best['take']} {best['seconds']:.2f}s score {best['score']} "
                      f"cer {best['cer']}{' ALL MISHEARD' if entry['all_failed_whisper'] else ''} | {best['heard']}",
                      flush=True)
                save()
            vp.release(asr)
    for lid in report:
        if report[lid].get("chosen") is None:
            choose(report[lid])
    save()
    export(report, order, np)


if __name__ == "__main__":
    main()
