# SC04 voice workflow

This is how the Hindi dialogue for the SC04 testimony is made. The same steps are meant for later scenes.

The rest of Chapter 1 (the rough cut) is voiced with [voice_chapter.py](../../../tools/voice_chapter.py). See [CHAPTER_VOICES.md](CHAPTER_VOICES.md) for that tool, the voice mapping and the commands.

The voices come from [AI4Bharat Indic Parler-TTS](https://huggingface.co/ai4bharat/indic-parler-tts) (Apache-2.0). Gopal is the Hindi voice "Aman" and Vikram is "Rohit". Each line's delivery is written as a short description, built from the [cue sheet](../../E01_SC04_Dialogue_Cues.csv) notes by [voice_parler.py](../../../tools/voice_parler.py).

## Steps

1. **Render takes.** Render 8 takes per line. Takes that run on or mumble are flagged.
2. **Judge the takes.** Whisper large-v3-turbo transcribes every take, and takes where it hears the wrong words are set aside. The rest are ranked by natural rise and fall in pitch and by how little the pitch wobbles. Whisper runs in fp32, because fp16 returns only "!!!" on the GTX 1650.
3. **Audition without Unity.** [audition_sc04_audio.py](../../../tools/audition_sc04_audio.py) writes `Renders/Audition_SC04` with:
   - the scene mix, next to the previous mix
   - A/B and alternative-take reels
   - every take as its own file in `Lines/<line>_<speaker>/`
4. **Pick by ear.** The ranking only matched 2 of the 12 lines picked by ear, so a person always makes the final choice. The picks are stored in `takes_report.json` with `picked_by_ear`.
5. **Integrate.** Run the assembly without `--no-unity`. This writes the dialogue mix, the Unity lip sync and the caption timing. Then rebuild the soundtrack and the film as in the [Unity README](../../../../Unity/README.md).

## Commands

Set the paths once:

```powershell
$py = 'Renders/Tools/IndicParler/venv/Scripts/python.exe'
$ff = 'Renders/Tools/FFmpeg/ffmpeg-9.1-essentials_build/bin'
```

Render the takes, judge them and write an audition mix only (steps 1 and 2):

```powershell
& $py -X utf8 Production/tools/voice_parler.py --takes 8 --no-unity
```

Build the audition pack (step 3):

```powershell
& $py -X utf8 Production/tools/audition_sc04_audio.py --ffmpeg "$ff/ffmpeg.exe" --ffprobe "$ff/ffprobe.exe"
```

Apply the picks and write the Unity lip sync and captions (steps 4 and 5):

```powershell
& $py -X utf8 Production/tools/voice_parler.py --assemble-only --pick L01=1,L02=8,L03=6,L04=8,L05=1,L06=6,L07=8,L08=8,L09=8,L10=3,L11=6,L12=7
```

Wrap the render in `Production/tools/gpu_lock.py --owner voice --` when other GPU jobs may run.

## Mix treatment

[compose_sc04_unity.py](../../../tools/compose_sc04_unity.py) treats the voices in this order:
1. a high-pass at 75 Hz
2. a 2 dB dip at 3.6 kHz
3. a 2.5 dB cut above 9 kHz, for the synthetic top end
4. light compression
5. a very short, quiet room echo
