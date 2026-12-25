"""Raw crowd voices for the effects library: short Hindi reactions in background voices, with Indic Parler-TTS.

The voices are not used by any locked character. sfx_library.py layers these clips into murmurs, gasps and laughter.
Clips go to Renders/SFX_Crowd/<group>_<voice>_<n>.wav; existing clips are kept, so the run can be resumed.

    Renders/Tools/IndicParler/venv/Scripts/python.exe -X utf8 Production/tools/sfx_crowd_voices.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import voice_chapter as vc  # noqa: E402
import voice_parler as vp  # noqa: E402

OUT = vc.ROOT / "Renders" / "SFX_Crowd"
VOICES = {"Divya": "a woman", "Sunita": "a woman", "Radha": "a woman", "Bhanu": "a man", "Varun": "a man",
          "Sanjay": "a man"}
GROUPS = {
    "murmur": ("speaks in a low, worried, conversational tone, as one person in a crowd",
               ["अरे, सुना तुमने? भूत ने फिर बोला।", "मुझे तो पहले से पता था, भाई।", "अब क्या होगा, कौन जाने।"]),
    "gasp": ("cries out in sudden shock and fear", ["हाय राम!", "हे भगवान!"]),
    "laugh": ("laughs out loud, very amused and joyful, laughing heartily", ["हा हा हा हा हा!", "अरे वाह! हा हा हा!"]),
}


def main() -> None:
    import numpy as np
    jobs = [(g, v, n, text) for g, (_, texts) in GROUPS.items() for v in VOICES for n, text in enumerate(texts, 1)
            if not (OUT / f"{g}_{v}_{n}.wav").is_file()]
    print(len(jobs), "clips to make", flush=True)
    if not jobs:
        return
    OUT.mkdir(parents=True, exist_ok=True)
    with vc.gpu_lock("voice", poll=1.0):
        tts = vp.load_parler()
        print("loaded", flush=True)
        for g, v, n, text in jobs:
            desc = f"{v}, {VOICES[v]}, {GROUPS[g][0]}, at a natural pace. {vp.QUALITY}"
            wav = vp.generate_takes(tts, desc, text, 7000 + n, 1, np)[0]
            if len(wav):
                vp.write_wav(OUT / f"{g}_{v}_{n}.wav", vp.level(wav, np), np)
            print(f"{g}_{v}_{n} {len(wav) / vp.RATE:.2f}s", flush=True)
            vc.refresh_lock()
        vp.release(tts)


if __name__ == "__main__":
    main()
