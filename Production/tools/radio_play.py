"""Mix a chapter as a radio play: voices, quiet music and effects, no picture (gate before any picture work).

Reads the timing (E01_RoughCut_Timeline.json) and the sound plan (E01_RadioPlay.json), and writes to
Renders/<episode>_RadioPlay: <scene>.wav, the joined <episode>_RadioPlay.wav and .mp3, index.txt with the time of
every line, and report.json. The report measures, for every line, how far the voice stands above music and effects;
a line under --min-clear dB is listed as MASKED and the run exits 1.

    <python with numpy> -X utf8 Production/tools/radio_play.py
    <python with numpy> -X utf8 Production/tools/radio_play.py --scenes SC01,SC04      # remix two, then rejoin
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import music_post as mp  # noqa: E402
import series_sound_design as sd  # noqa: E402

ROOT, SR = sd.ROOT, sd.SR
SFX = ROOT / "Production" / "Series" / "Audio" / "SFX"
TAIL_S = 1.5  # room tone and reverb after the last shot; scene_gap_s in the plan includes it
# reverb seconds, damping Hz, wet level for each kind of place; the narrator is always dry
ROOMS = {"open": (0.35, 2200, 0.05), "street": (0.45, 2600, 0.06), "hall": (1.5, 2600, 0.16)}


def db(x):
    return 10 ** (x / 20)


def load(path: Path) -> np.ndarray:
    """Any PCM WAV as 48 kHz stereo."""
    data, rate = mp.read_wav(path)
    if data.shape[1] == 1:
        data = np.repeat(data, 2, 1)
    if rate != SR:
        n = int(round(len(data) * SR / rate))
        if SR % rate == 0:  # band-limited: pad the spectrum
            data = np.stack([np.fft.irfft(np.fft.rfft(data[:, c]), n) * n / len(data) for c in range(2)], 1)
        else:
            x = np.linspace(0, len(data) - 1, n)
            data = np.stack([np.interp(x, np.arange(len(data)), data[:, c]) for c in range(2)], 1)
    return data


def fast_length(n: int) -> int:
    """The next length that is quick for an FFT (only factors 2, 3 and 5)."""
    while True:
        m = n
        for f in (2, 3, 5):
            while m % f == 0:
                m //= f
        if m == 1:
            return n
        n += 1


def lufs(x: np.ndarray) -> float:
    """Integrated loudness (ITU-R BS.1770, gated), computed in memory; within 0.1 LU of FFmpeg's ebur128."""
    n = fast_length(len(x))
    z = np.exp(-2j * np.pi * np.arange(n // 2 + 1) / n)
    shelf = ((1.53512485958697 - 2.69169618940638 * z + 1.19839281085285 * z ** 2)
             / (1 - 1.69065929318241 * z + 0.73248077421585 * z ** 2))
    high = (1 - 2 * z + z ** 2) / (1 - 1.99004745483398 * z + 0.99007225036621 * z ** 2)
    power = sum(np.fft.irfft(np.fft.rfft(x[:, c], n) * shelf * high, n)[:len(x)] ** 2 for c in range(2))
    hop = SR // 10
    tenth = power[:len(power) // hop * hop].reshape(-1, hop).mean(1)
    block = np.convolve(tenth, np.ones(4) / 4, "valid")
    block = block[block > 10 ** ((-70 + 0.691) / 10)]
    block = block[block > block.mean() * 0.1]
    return float(-0.691 + 10 * np.log10(block.mean()))


def looped(x: np.ndarray, n: int, fade_s: float) -> np.ndarray:
    """Repeat x to n samples with equal-power crossfades."""
    k = min(int(fade_s * SR), len(x) // 3)
    ramp = np.linspace(0, np.pi / 2, k)[:, None]
    out = x.copy()
    while len(out) < n:
        out[-k:] = out[-k:] * np.cos(ramp) + x[:k] * np.sin(ramp)
        out = np.concatenate([out, x[k:]])
    return out[:n].copy()


def fades(x: np.ndarray, fin: float, fout: float) -> np.ndarray:
    a, b = min(int(fin * SR), len(x) // 3), min(int(fout * SR), len(x) // 2)
    if a:
        x[:a] *= np.sin(np.linspace(0, np.pi / 2, a))[:, None]
    if b:
        x[-b:] *= np.cos(np.linspace(0, np.pi / 2, b))[:, None]
    return x


def duck(spans: list, n: int, depth_db: float) -> np.ndarray:
    """1 in the gaps, down by depth_db under speech: down in 0.3 s before a line, back over 0.9 s after it."""
    rate = 100
    m = n * rate // SR + 2
    talk = np.zeros(m)
    for a, b in spans:
        talk[int(a * rate):int(b * rate) + 1] = 1
    for i in range(1, m):
        talk[i] = max(talk[i], talk[i - 1] - 1 / (0.9 * rate))
    for i in range(m - 2, -1, -1):
        talk[i] = max(talk[i], talk[i + 1] - 1 / (0.3 * rate))
    talk = talk * talk * (3 - 2 * talk)
    return db(np.interp(np.arange(n) / SR, np.arange(m) / rate, talk * depth_db))[:, None]


def scene_mix(scene: dict, plan: dict, levels: dict, fps: int, music_dir: Path, out: Path, missing: list) -> dict:
    sid = scene["id"]
    n = int((scene["total_frames"] / fps + TAIL_S) * SR)
    shots = {s["id"]: s for s in scene["shots"]}

    def span(item):
        first, last = shots[item.get("from", scene["shots"][0]["id"])], shots[item.get("to", scene["shots"][-1]["id"])]
        end = n / SR if last is scene["shots"][-1] else last["end_frame_exclusive"] / fps
        return first["start_frame"] / fps, end

    # voices
    dry, wet, ghost, spans, lines = np.zeros((n, 2)), np.zeros((n, 2)), np.zeros((n, 2)), [], []
    for shot in scene["shots"]:
        for line in shot.get("lines", []):
            voice = load(ROOT / line["audio"])
            voice = np.stack([sd.fft_filter(voice[:, c], low=75, slope=2) for c in range(2)], 1)
            start = line["start_frame"] / fps
            target = dry if line["speaker"] == "Narrator" else wet
            if "as the ghost" in line.get("delivery", ""):  # inside a hollow trunk, but clearly the same man
                voice, target = np.stack([sd.fft_filter(voice[:, c], low=170, high=2900, slope=2) for c in range(2)], 1), ghost
            sd.place(target, voice, start)
            spans.append((start, start + len(voice) / SR))
            lines.append((line, start, start + len(voice) / SR))
    seconds, damping, level = ROOMS[plan["room"]]
    rng = np.random.default_rng(25)
    voices = dry + sd.convolve(wet, sd.reverb_ir(seconds, damping, rng=rng), level)[:n]
    if ghost.any():
        echo = sd.convolve(ghost, sd.reverb_ir(1.1, 1500, predelay=0.03, rng=rng), 0.55)[:n]
        rms = [np.sqrt((voices[int(a * SR):int(b * SR)] ** 2).mean()) for a, b in spans]
        rms_ghost = [np.sqrt((echo[int(a * SR):int(b * SR)] ** 2).mean()) for a, b in spans]
        others = [v for v, g in zip(rms, rms_ghost) if v > g]
        haunted = [g for v, g in zip(rms, rms_ghost) if g >= v]
        voices += echo * db(1.5) * np.median(others) / np.median(haunted)  # the echo must not make him shout
    voices *= db(levels["voice_lufs"] - lufs(voices))

    # music
    music = np.zeros((n, 2))
    for item in plan.get("music", []):
        path = music_dir / item["take"]
        if not path.is_file():
            missing.append(f"{sid}: music {item['take']}")
            continue
        take = load(path)[int(item.get("start_s", 0) * SR):]
        take = np.stack([sd.fft_filter(take[:, c], low=55, high=6500, slope=2) for c in range(2)], 1)
        a, b = span(item)
        bed = looped(take, int((b - a) * SR), 2.0)
        bed *= db(item.get("lufs", levels["music_lufs"]) - lufs(bed))
        sd.place(music, fades(bed, 1.5, 2.2), a)
    music *= duck(spans, n, levels["music_duck_db"])

    # room tone and effects
    beds, hits = np.zeros((n, 2)), np.zeros((n, 2))
    for item in plan.get("beds", []) + plan.get("effects", []):
        path = SFX / f"{item['sfx']}.wav"
        if not path.is_file():
            missing.append(f"{sid}: effect {item['sfx']}")
            continue
        sound = load(path)
        if "rms_db" in item:
            a, b = span(item)
            bed = looped(sound, int((b - a) * SR), 1.5)
            bed *= db(item["rms_db"]) / np.sqrt((bed ** 2).mean())
            sd.place(beds, fades(bed, 0.8, 1.3), a)
            continue
        shot = shots[item["shot"]]
        if "after" in item:
            at = shot["lines"][item["after"] - 1]["end_frame_exclusive"] / fps + item.get("offset", 0)
        else:
            at = shot["start_frame"] / fps + item["at"]
        sd.place(hits, sd.norm_peak(sound, item["peak_db"]), max(at, 0))
    beds *= duck(spans, n, levels["bed_duck_db"])

    under = music + beds + hits
    rows = []
    for line, a, b in lines:
        v, u = voices[int(a * SR):int(b * SR)], under[int(a * SR):int(b * SR)]
        clear = 10 * np.log10((v ** 2).mean() / ((u ** 2).mean() + 1e-12))
        level = {name: round(float(10 * np.log10((x[int(a * SR):int(b * SR)] ** 2).mean() + 1e-12)), 1)
                 for name, x in (("voice", voices), ("music", music), ("beds", beds), ("effects", hits))}
        rows.append({"line": line["line_id"], "speaker": line["speaker"], "text": line["text"], "start": round(a, 2),
                     "end": round(b, 2), "clear_db": round(float(clear), 1), "rms_db": level})
    # 6 dB of headroom; the join applies one gain to every scene
    sd.write_wav(out / f"{sid}_unlevelled.wav", (voices + under) * 0.5)
    return {"seconds": n / SR, "lines": rows,
            "music_rms_db": round(float(20 * np.log10(np.sqrt((music ** 2).mean()) + 1e-9)), 1)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--episode", default="E01")
    parser.add_argument("--scenes", help="comma-separated scenes to remix; the others are reused")
    parser.add_argument("--min-clear", type=float, default=15.0, help="least voice level above music and effects, dB")
    args = parser.parse_args()
    ep = args.episode
    folder = ROOT / "Production" / ep / "RoughCut"
    timeline = json.loads((folder / f"{ep}_RoughCut_Timeline.json").read_text(encoding="utf-8"))
    plan = json.loads((folder / f"{ep}_RadioPlay.json").read_text(encoding="utf-8"))
    levels, fps = plan["levels"], timeline["fps"]
    out = ROOT / "Renders" / f"{ep}_RadioPlay"
    out.mkdir(parents=True, exist_ok=True)
    report_path = out / "report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.is_file() else {"scenes": {}}
    wanted = {s.strip() for s in args.scenes.split(",")} if args.scenes else None
    missing: list[str] = []
    order = [s["id"] for s in timeline["scenes"]]
    for scene in timeline["scenes"]:
        sid = scene["id"]
        if wanted and sid not in wanted and (out / f"{sid}_unlevelled.wav").is_file() and sid in report["scenes"]:
            continue
        report["scenes"][sid] = scene_mix(scene, plan["scenes"][sid], levels, fps,
                                          ROOT / "Production" / ep / "Audio" / "Music" / "Review", out, missing)
        print(f"{sid} mixed", flush=True)

    # one gain for the whole chapter, then a true-peak limiter scene by scene
    parts = [mp.read_wav(out / f"{sid}_unlevelled.wav")[0] for sid in order]
    gain = db(levels["program_lufs"] - lufs(np.concatenate(parts)))
    gap = np.zeros((int(max(plan["scene_gap_s"] - TAIL_S, 0) * SR), 2))
    joined, index, t = [], ["Chapter radio play: time in the whole file, line and text.", ""], 0.0
    for sid, part in zip(order, parts):
        padded = np.zeros((fast_length(len(part)), 2))
        padded[:len(part)] = part * gain
        limited, cut = mp.true_peak_limit(padded, levels["true_peak_db"])
        part = limited[:len(part)]
        sd.write_wav(out / f"{sid}.wav", part)
        report["scenes"][sid].update({"starts_at": round(t, 2), "limiter_db": cut})
        title = next(s["title"] for s in timeline["scenes"] if s["id"] == sid)
        index += [f"===== {sid} {title} ====="]
        for row in report["scenes"][sid]["lines"]:
            at = t + row["start"]
            index.append(f"{int(at // 60)}:{at % 60:04.1f}  {row['line']}  {row['speaker']}: {row['text']}")
        index.append("")
        joined += [part, gap]
        t += (len(part) + len(gap)) / SR
    wav = out / f"{ep}_RadioPlay.wav"
    sd.write_wav(wav, np.concatenate(joined))
    subprocess.run([str(sd.FFMPEG), "-hide_banner", "-loglevel", "error", "-y", "-i", str(wav), "-b:a", "192k",
                    str(wav.with_suffix(".mp3"))], check=True)
    (out / "index.txt").write_text("\n".join(index) + "\n", encoding="utf-8")
    final = mp.ffmpeg_loudness(wav, sd.FFMPEG)
    masked = [r for sid in order for r in report["scenes"][sid]["lines"] if r["clear_db"] < args.min_clear]
    report.update({"seconds": round(t, 1), "final": final, "missing": missing, "masked": [r["line"] for r in masked]})
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    clear = sorted(r["clear_db"] for sid in order for r in report["scenes"][sid]["lines"])
    print(f"{wav}\n{t:.1f} s | {final}")
    print(f"voice above music and effects: worst {clear[0]} dB, median {clear[len(clear) // 2]} dB")
    print("limiter:", {sid: report["scenes"][sid]["limiter_db"] for sid in order})
    for r in masked:
        print(f"MASKED {r['line']} {r['clear_db']} dB {r['text']}")
    for m in missing:
        print("MISSING", m)
    return 1 if masked or missing else 0


if __name__ == "__main__":
    sys.exit(main())
