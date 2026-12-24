# Chapter 1 voices

[voice_chapter.py](../../../tools/voice_chapter.py) makes Hindi voice takes for every dialogue line in the [rough-cut script](../../RoughCut/E01_RoughCut.json). It skips the `insert_film` shot, because the SC04 testimony keeps its own voices from the [SC04 workflow](SC04_VOICE_WORKFLOW.md). It reuses the SC04 tooling in [voice_parler.py](../../../tools/voice_parler.py): the same model, trimming, levelling, Whisper check and take score.

Line ids are `<shot_id>_L<n>`, where `n` counts the lines in the shot from 1. For example, `SC02_SH07_L3` is Betal's third line on Vikram's back.

## Voices

All voices are named speakers of [Indic Parler-TTS](https://huggingface.co/ai4bharat/indic-parler-tts). The model card lists only four Hindi voices: Rohit and Aman (male), and Divya and Rani (female). The other male characters therefore borrow male voices that the model has for other languages. A probe read one Hindi line with each candidate voice, 3 takes per voice, and was judged by Whisper and median pitch.

| Character | Voice | Card language | Why |
| --- | --- | --- | --- |
| Vikram | Rohit | Hindi | Same as SC04 (median pitch 137 Hz) |
| Gopal | Aman | Hindi | Same as SC04 (104 Hz). He has no lines in this cut. |
| Narrator | Divya | Hindi | Calm female storyteller, a recommended Hindi voice |
| Betal | Bhanu | Chhattisgarhi | Clear Hindi (CER 0.06), and the highest pitch (172 Hz), so he is easy to tell from Rohit and Aman |
| Halwai | Aryan | Sanskrit | The most expressive pitch movement, which suits eager and self-important; clear Hindi (CER 0.06) |
| Guard | Nikhil | Marathi | Plain and clear (146 Hz, CER 0.09) |
| Nandu | Varun | Marathi | Plain and lower (128 Hz, CER 0.08) |

Two candidates were dropped: Sanjay and Karan stopped partway through the line in some takes. The probe takes are in `Renders/E01_Chapter_Voices/Voice_Probe/`, with the numbers in `probe.json`.

Each description combines the character entry in `CAST` with the line's `delivery` note. Every description asks for:
- expressive, natural rises and falls in pitch
- clear Hindi diction
- a very high quality, close recording with no background noise

Pace is natural and slightly quick for characters, and a natural, slightly quick storytelling pace for the Narrator. "A calm storytelling pace" came out at about 9 characters per second, which was too slow. "Slow" in a delivery note is turned into "measured". Words that made voices sound gravelly or breathy (rough, raspy, hoarse and so on) are never used.

## How takes are made and judged

1. **Render.** Each line gets 8 takes, rendered 4 at a time on the GPU. Rendering in a batch is several times faster than one take at a time. Seeds are fixed per line, so a re-render gives the same takes. Lines over 110 characters are spoken in sentence groups, which are then joined with a 0.28 s pause, because Parler drifts on long prompts.
2. **Level.** Every take is saved at 48 kHz mono, levelled to -20 dBFS RMS with peaks under -1 dBFS.
3. **Judge.** A take is rejected if any of these apply:
   - its speech rate is outside 7–24 characters per second
   - it is longer than 1.6 times the line's median take
   - Whisper hears different words (CER above 0.35)

   The remaining takes are ranked by the voice_parler score: intonation, minus pitch wobble and misread words. Takes whose CER is within 0.05 of the line's best take (or at most 0.12) are preferred. This stops a lively take with an inserted phrase from winning. There is no slot limit, because the rough cut's timing follows the voice.
4. **Pick.** The best take is chosen automatically. A pick made by ear always wins, and re-runs keep it.

GPU work runs under `gpu_lock("voice")` (see [gpu_lock.py](../../../tools/gpu_lock.py)). Parler and Whisper are loaded one after the other. A re-run renders only lines that are missing takes or whose text or description changed, and judges only takes that have not been judged yet.

## Outputs

| Path | Contents |
| --- | --- |
| `Renders/E01_Chapter_Voices/Takes/<line_id>/` | Every take |
| `Renders/E01_Chapter_Voices/takes_report.json` | Per line: speaker, voice, text, description, each take's metrics and what Whisper heard, `chosen`, `picked_by_ear` |
| `Renders/E01_Chapter_Voices/Chosen/<line_id>.wav` | The chosen take of each line, for the Unity builder |
| `Renders/E01_Chapter_Voices/chosen.json` | The chosen file, take and duration of each line, plus the total per scene |
| `Renders/Audition_Chapter/<scene>/<line_id>_<speaker>/` | Every take, ranked best-first, named like `1_SC02_SH05_L1_take3_CHOSEN.wav` |
| `Renders/Audition_Chapter/index.txt` | Each line's text, then each take's rank, length, score, CER, flags and what Whisper heard |

## Commands

From the repository root in PowerShell:

```powershell
$py = 'Renders/Tools/IndicParler/venv/Scripts/python.exe'
& $py -X utf8 Production/tools/voice_chapter.py --dry-run                 # lines and descriptions only
& $py -X utf8 Production/tools/voice_chapter.py --takes 8                 # render, judge, export
& $py -X utf8 Production/tools/voice_chapter.py --scenes SC02,SC03        # only some scenes
& $py -X utf8 Production/tools/voice_chapter.py --lines SC02_SH05_L1 --force   # re-render a line
& $py -X utf8 Production/tools/voice_chapter.py --rescore                 # re-judge all takes and re-pick
& $py -X utf8 Production/tools/voice_chapter.py --pick SC01_SH05_L1=3,SC02_SH07_L2=5   # picks by ear
```

Parler sometimes stops at the end of a sentence, or drops a sentence. On the first full run this happened in most takes of `SC04_SHA4_L1`, `SC06_SH01_L1` and `SC03_SH04_L1`. To re-render such lines one sentence at a time:

```powershell
& $py -X utf8 Production/tools/voice_chapter.py --lines SC04_SHA4_L1,SC06_SH01_L1,SC03_SH04_L1 --force --chunk-chars 40
```

`--pick` does no GPU work. It stores the picks with `picked_by_ear` and rewrites `Chosen/`, `chosen.json` and the audition folder. `--lines` also accepts shot ids. `--batch` sets how many takes render together; use 2 if the GPU runs out of memory (the tool already halves the batch on its own when that happens).

## Next chapters: one take per line

The Chapter 1 run used 8 takes per line (320 takes). That took about 8.5 hours on the GTX 1650 and held up every render. From the next chapter on:

1. **Design each voice once.** Before any chapter is voiced, run a short voice-design pass per character. Try a few voice and description settings on two or three test lines, choose by ear, and save the winners as the character's fixed entry in `CAST` (voice, description, seed).
2. **Render one take per line** with those saved settings: `voice_chapter.py --takes 1`.
3. **Test and re-render only failures.** Whisper and the pitch checks judge every take. Only lines that fail are re-rendered, for example with `--lines <ids> --force --takes 2`.

The voices still need improvement, so step 1 is the next voice task.
