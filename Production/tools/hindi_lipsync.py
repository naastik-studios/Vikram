"""Hindi-aware lip-sync cues: Devanagari text -> visemes, timed by Rhubarb.

Rhubarb hears *when* the mouth opens and closes but only knows nine generic shapes. The script knows
*which* sounds are spoken: dental त vs retroflex ट, फ़ vs फ, rounded ओ vs spread ई. This tool turns the
Hindi line into a viseme sequence (with Hindi schwa deletion), then aligns it to Rhubarb's cues with
dynamic time warping, so every cue gets the Hindi mouth shape at Rhubarb's timing. The shapes are the
VIS_<name> keys built by Blender/tools/mpfb_visemes.py from Production/Series/Visemes/hindi_visemes.json.

  python Production/tools/hindi_lipsync.py --text "चौकी पर दीया था।" --phonemes
  python Production/tools/hindi_lipsync.py --text "चौकी पर दीया था।" --wav line.wav --out line.visemes.json
  python Production/tools/hindi_lipsync.py --unity Unity_Visemes.json --cues Production/E01/E01_SC04_Dialogue_Cues.csv

The --unity mode adds a "visemes" list ({start, end, value}) next to each cue's Rhubarb "mouthCues",
so the existing letter-based driver keeps working while the new cast reads the Hindi shapes.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import sys
import unicodedata

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parents[1]
RECIPES = ROOT / "Production" / "Series" / "Visemes" / "hindi_visemes.json"
PAUSE = "-"

# --------------------------------------------------------------------------- Devanagari -> phones

VIRAMA, NUKTA, ANUSVARA, CANDRABINDU, VISARGA = "्", "़", "ं", "ँ", "ः"

CONSONANTS = {
    "क": ("k", "Velar"), "ख": ("kh", "Velar"), "ग": ("g", "Velar"), "घ": ("gh", "Velar"), "ङ": ("ng", "Velar"),
    "च": ("ch", "Palatal"), "छ": ("chh", "Palatal"), "ज": ("j", "Palatal"), "झ": ("jh", "Palatal"), "ञ": ("ny", "Palatal"),
    "ट": ("T", "Retro"), "ठ": ("Th", "Retro"), "ड": ("D", "Retro"), "ढ": ("Dh", "Retro"), "ण": ("N", "Retro"),
    "त": ("t", "Dental"), "थ": ("th", "Dental"), "द": ("d", "Dental"), "ध": ("dh", "Dental"), "न": ("n", "Dental"),
    "प": ("p", "MBP"), "फ": ("ph", "MBP"), "ब": ("b", "MBP"), "भ": ("bh", "MBP"), "म": ("m", "MBP"),
    "य": ("y", "I"), "र": ("r", "Retro"), "ल": ("l", "Dental"), "व": ("v", "FV"),
    "श": ("sh", "Palatal"), "ष": ("Sh", "Palatal"), "स": ("s", "S"), "ह": ("h", "Velar"),
}
# Nukta forms (Urdu and English loans) override the base letter.
NUKTA_FORMS = {
    "क": ("q", "Velar"), "ख": ("x", "Velar"), "ग": ("gh", "Velar"), "ज": ("z", "S"),
    "ड": ("R", "Retro"), "ढ": ("Rh", "Retro"), "फ": ("f", "FV"),
}
PRECOMPOSED = {"क़": "क", "ख़": "ख", "ग़": "ग", "ज़": "ज", "ड़": "ड", "ढ़": "ढ", "फ़": "फ"}
INDEPENDENT_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ii", "उ": "u", "ऊ": "uu", "ऋ": "ri", "ए": "e", "ऐ": "ai",
    "ओ": "o", "औ": "au", "ऑ": "O",
}
MATRAS = {
    "ा": "aa", "ि": "i", "ी": "ii", "ु": "u", "ू": "uu", "ृ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "O",
}
VOWEL_VISEME = {"a": "A", "aa": "AA", "i": "I", "ii": "I", "u": "U", "uu": "U", "e": "E", "ai": "E",
                "o": "O", "au": "O", "O": "O"}
NASAL_BEFORE = {"MBP": "MBP", "Velar": "Velar", "Palatal": "Palatal", "Retro": "Retro", "Dental": "Dental", "S": "Dental"}


def word_phones(word: str) -> list[dict]:
    """Phones of one word: {'p': ipa-ish label, 'v': viseme, 'kind': 'C'|'V', 'inherent': bool, 'nasal': bool}."""
    phones: list[dict] = []
    chars = [PRECOMPOSED.get(c, c) + (NUKTA if c in PRECOMPOSED else "") for c in unicodedata.normalize("NFC", word)]
    chars = list("".join(chars))
    i = 0
    while i < len(chars):
        c = chars[i]
        if c in CONSONANTS:
            label, vis = CONSONANTS[c]
            if i + 1 < len(chars) and chars[i + 1] == NUKTA:
                label, vis = NUKTA_FORMS.get(c, (label, vis))
                i += 1
            phones.append({"p": label, "v": vis, "kind": "C"})
            nxt = chars[i + 1] if i + 1 < len(chars) else ""
            if nxt == VIRAMA:
                i += 2
                continue
            if nxt in MATRAS:
                vowel = MATRAS[nxt]
                i += 1
                if vowel == "ri":
                    phones += [{"p": "r", "v": "Retro", "kind": "C"}, {"p": "i", "v": "I", "kind": "V"}]
                else:
                    phones.append({"p": vowel, "v": VOWEL_VISEME[vowel], "kind": "V"})
            else:
                phones.append({"p": "a", "v": "A", "kind": "V", "inherent": True})
        elif c in INDEPENDENT_VOWELS:
            vowel = INDEPENDENT_VOWELS[c]
            if vowel == "ri":
                phones += [{"p": "r", "v": "Retro", "kind": "C"}, {"p": "i", "v": "I", "kind": "V"}]
            else:
                phones.append({"p": vowel, "v": VOWEL_VISEME[vowel], "kind": "V"})
        elif c in (ANUSVARA, CANDRABINDU) and phones:
            phones[-1]["nasal"] = True
        elif c == VISARGA:
            phones.append({"p": "h", "v": "Velar", "kind": "C"})
        i += 1
    # Hindi schwa deletion: drop the word-final inherent schwa, then medial ones in V C _ C V.
    if len(phones) > 2 and phones[-1].get("inherent"):
        phones.pop()
    j = len(phones) - 2
    while j >= 2:
        p = phones[j]
        if (p.get("inherent") and not p.get("nasal") and phones[j - 1]["kind"] == "C" and phones[j - 2]["kind"] == "V"
                and j + 2 < len(phones) and phones[j + 1]["kind"] == "C" and phones[j + 2]["kind"] == "V"):
            del phones[j]
            j -= 2
        else:
            j -= 1
    # Nasalised vowels close homorganically before a following consonant.
    out = []
    for k, p in enumerate(phones):
        out.append(p)
        if p.get("nasal") and k + 1 < len(phones) and phones[k + 1]["kind"] == "C":
            out.append({"p": "N", "v": NASAL_BEFORE.get(phones[k + 1]["v"], "Dental"), "kind": "C"})
    return out


def text_visemes(text: str) -> list[dict]:
    """Viseme tokens for a line; PAUSE marks word gaps and punctuation."""
    tokens: list[dict] = []
    word = ""
    for ch in text + " ":
        if ch.isspace() or ch in "।॥,.?!;:—-‘’'\"“”()":
            if word:
                for p in word_phones(word):
                    if tokens and tokens[-1]["v"] == p["v"] and tokens[-1]["v"] != PAUSE:
                        tokens[-1]["p"] += p["p"]
                        continue
                    tokens.append({"v": p["v"], "p": p["p"]})
                word = ""
            if ch in "।॥,.?!;:—" and (not tokens or tokens[-1]["v"] != PAUSE):
                tokens.append({"v": PAUSE, "p": ch})
        else:
            word += ch
    return tokens


# --------------------------------------------------------------------------- alignment

# Cost of showing text viseme (row) where Rhubarb heard shape (column). Lower is more compatible.
# Rhubarb's English recogniser often hears Hindi tongue stops (द त क) as closed lips ("A"), so those
# pairs are only mildly penalised.
COST = {
    "MBP":     {"A": 0.0, "X": 0.45, "B": 0.55},
    "FV":      {"G": 0.0, "B": 0.4, "A": 0.4},
    "AA":      {"D": 0.0, "C": 0.3, "E": 0.55, "B": 0.8, "A": 0.95},
    "A":       {"C": 0.0, "D": 0.2, "B": 0.45, "E": 0.45, "A": 0.8},
    "E":       {"C": 0.0, "B": 0.35, "D": 0.45, "A": 0.7},
    "I":       {"B": 0.15, "C": 0.3, "A": 0.6},
    "O":       {"E": 0.0, "F": 0.3, "D": 0.45, "C": 0.55, "A": 0.7},
    "U":       {"F": 0.0, "E": 0.3, "B": 0.6, "A": 0.55},
    "S":       {"B": 0.0, "C": 0.45, "A": 0.45},
    "Dental":  {"H": 0.0, "B": 0.2, "A": 0.35, "C": 0.4},
    "Retro":   {"B": 0.2, "H": 0.3, "A": 0.4, "C": 0.4},
    "Velar":   {"B": 0.25, "C": 0.3, "A": 0.45, "D": 0.45},
    "Palatal": {"B": 0.15, "E": 0.4, "A": 0.45, "F": 0.5},
    PAUSE:     {"X": 0.0, "A": 0.5},
}


def cost(token: str, shape: str) -> float:
    return COST.get(token, {}).get(shape, 1.0 if shape != "X" else 0.75)


def share_cost(duration: float) -> float:
    """Squeezing another sound into the same cue: cheap for long cues, expensive for short ones."""
    return 0.3 + 0.03 / max(duration, 0.01)


def align(tokens: list[dict], cues: list[dict], rhubarb_map: dict) -> list[dict]:
    """DTW over (text tokens x Rhubarb cues); returns cues with Hindi viseme values, split where needed."""
    n, m = len(tokens), len(cues)
    if not n or not m:
        return [{"start": c["start"], "end": c["end"], "value": rhubarb_map.get(c["value"]) or "Rest",
                 "rhubarb": c["value"]} for c in cues]
    inf = float("inf")
    d = [[inf] * (m + 1) for _ in range(n + 1)]
    back = [[None] * (m + 1) for _ in range(n + 1)]
    d[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            if i == 0 and j == 0:
                continue
            best, step = inf, None
            if i > 0 and j > 0:
                c = d[i - 1][j - 1] + cost(tokens[i - 1]["v"], cues[j - 1]["value"])
                if c < best:
                    best, step = c, (i - 1, j - 1)
            if j > 0 and i > 0:  # token i spans another cue
                c = d[i][j - 1] + cost(tokens[i - 1]["v"], cues[j - 1]["value"]) * 0.7 + 0.12
                if c < best:
                    best, step = c, (i, j - 1)
            if i > 0 and j > 0:  # another token shares cue j
                duration = cues[j - 1]["end"] - cues[j - 1]["start"]
                c = d[i - 1][j] + (0.05 if tokens[i - 1]["v"] == PAUSE else share_cost(duration))
                if c < best:
                    best, step = c, (i - 1, j)
            d[i][j], back[i][j] = best, step
    path, i, j = [], n, m
    while (i, j) != (0, 0) and back[i][j] is not None:
        path.append((i - 1, j - 1))
        i, j = back[i][j]
    path.reverse()
    per_cue: dict[int, list[int]] = {}
    for ti, cj in path:
        if ti >= 0 and cj >= 0:
            per_cue.setdefault(cj, [])
            if ti not in per_cue[cj]:
                per_cue[cj].append(ti)
    out = []
    for j, cue in enumerate(cues):
        owners = [t for t in per_cue.get(j, []) if tokens[t]["v"] != PAUSE] or []
        if cue["value"] == "X" and not owners:
            out.append({"start": cue["start"], "end": cue["end"], "value": "Rest", "rhubarb": "X"})
            continue
        if not owners:
            out.append({"start": cue["start"], "end": cue["end"], "value": rhubarb_map.get(cue["value"]) or "Rest",
                        "rhubarb": cue["value"]})
            continue
        span = (cue["end"] - cue["start"]) / len(owners)
        for k, t in enumerate(owners):
            out.append({"start": round(cue["start"] + k * span, 4), "end": round(cue["start"] + (k + 1) * span, 4),
                        "value": tokens[t]["v"], "rhubarb": cue["value"], "text": tokens[t]["p"]})
    return merge_and_hold(out)


def merge_and_hold(cues: list[dict], min_closure: float = 0.06) -> list[dict]:
    """Merge repeats and make lip closures last long enough to read on screen."""
    merged: list[dict] = []
    for c in cues:
        if merged and merged[-1]["value"] == c["value"] and abs(merged[-1]["end"] - c["start"]) < 1e-3:
            merged[-1]["end"] = c["end"]
            continue
        merged.append(dict(c))
    for k, c in enumerate(merged):
        if c["value"] == "MBP" and c["end"] - c["start"] < min_closure:
            need = min_closure - (c["end"] - c["start"])
            if k + 1 < len(merged) and merged[k + 1]["end"] - merged[k + 1]["start"] > need * 2:
                c["end"] = round(c["end"] + need, 4)
                merged[k + 1]["start"] = c["end"]
            elif k > 0 and merged[k - 1]["end"] - merged[k - 1]["start"] > need * 2:
                c["start"] = round(c["start"] - need, 4)
                merged[k - 1]["end"] = c["start"]
    return merged


# --------------------------------------------------------------------------- io

def load_recipes() -> dict:
    return json.loads(RECIPES.read_text(encoding="utf-8"))


def rhubarb_for(wav: Path) -> list[dict]:
    sys.path.insert(0, str(TOOLS))
    from voice_indicf5 import RHUBARB, rhubarb_cues  # pylint: disable=import-outside-toplevel
    return rhubarb_cues(RHUBARB, wav, ROOT / "Renders" / "LipSync" / "rhubarb", wav.name)


def enrich_unity(path: Path, cue_csv: Path, out: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    with cue_csv.open(encoding="utf-8-sig", newline="") as stream:
        texts = {row["cue_id"]: row["dialogue_hi"] for row in csv.DictReader(stream)}
    rmap = load_recipes()["rhubarb"]
    stats = {"cues": 0, "hindi_shapes": 0}
    for cue in data["cues"]:
        text = texts.get(cue.get("cue_id", ""))
        if not text:
            continue
        cue["visemes"] = align(text_visemes(text), cue["mouthCues"], rmap)
        stats["cues"] += 1
        stats["hindi_shapes"] += sum(1 for v in cue["visemes"] if v["value"] in ("Dental", "Retro", "Velar", "Palatal", "FV"))
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--text", help="Hindi line in Devanagari")
    parser.add_argument("--phonemes", action="store_true", help="print the viseme tokens for --text")
    parser.add_argument("--wav", type=Path, help="audio of --text; Rhubarb times the visemes")
    parser.add_argument("--out", type=Path, help="write aligned cues JSON")
    parser.add_argument("--unity", type=Path, help="Unity_Visemes.json to enrich with Hindi 'visemes' lists")
    parser.add_argument("--cues", type=Path, default=ROOT / "Production" / "E01" / "E01_SC04_Dialogue_Cues.csv")
    args = parser.parse_args()
    if args.unity:
        out = args.out or args.unity
        print(json.dumps(enrich_unity(args.unity, args.cues, out)), out)
        return
    if not args.text:
        parser.error("give --text (and --wav) or --unity")
    tokens = text_visemes(args.text)
    if args.phonemes or not args.wav:
        print(" ".join(f"{t['p']}:{t['v']}" for t in tokens))
    if args.wav:
        cues = align(tokens, rhubarb_for(args.wav), load_recipes()["rhubarb"])
        payload = {"text": args.text, "visemes": cues}
        if args.out:
            args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        for c in cues:
            print(f"{c['start']:7.3f}-{c['end']:7.3f}  {c['value']:8s} rhubarb {c['rhubarb']}  {c.get('text', '')}")


if __name__ == "__main__":
    main()
