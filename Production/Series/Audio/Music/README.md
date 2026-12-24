# Series music

These are the two reusable cues for every episode. Both are local ACE-Step 1.5 generations, mastered to 48 kHz stereo 24-bit WAV at −16 LUFS integrated, with the true peak at or below −2.0 dBTP.

| File | Length | Source take | Use |
| --- | ---: | --- | --- |
| [Series_Intro_Theme.wav](Series_Intro_Theme.wav) | 15.000 s | `series_intro` seed 1501 | Episode intro. The take's strongest low-frequency hit lands at 5.50 s, on the title reveal. |
| [Series_Intro_Theme_alt.wav](Series_Intro_Theme_alt.wav) | 15.000 s | `series_intro` seed 1503 | Second choice. A hit lands at 5.50 s and the biggest one at 10.75 s, before the chapter card. |
| [Series_End_Credits.wav](Series_End_Credits.wav) | 32.94 s | `series_end_credits` seed 3202 | End credits. The take ends on its own with a 2 s decay. |
| [Series_End_Credits_alt.wav](Series_End_Credits_alt.wav) | 34.60 s | `series_end_credits` seed 3200 | Second choice. Its own ending is abrupt, so a 2.5 s fade leads into it. |

The captions, picture beats and avoid list are in [Music_Cues.json](Music_Cues.json). The raw takes are in `Renders/Audio/Music/Series/`.

## Model and settings

The model is `acestep-v15-sft-Q8_0.gguf` (ACE-Step 1.5 SFT 2B, 8-bit), run through `acestep.cpp` `ace-synth` with 50 Euler steps, APG guidance 7.0 and shift 3.0. `peak_clip` is 0 and the output is 24-bit. ACE-Step's guide recommends 32–64 steps, guidance 7.0–9.0 and shift 3.0 for the best quality from non-turbo DiTs. `acestep.cpp` implements the same APG guidance as the Python reference. The earlier E01 takes came from the 4-bit turbo model with 8 steps and no guidance. [Inference guide](https://github.com/ace-step/ACE-Step-1.5/blob/main/docs/en/INFERENCE.md) · [SFT model card](https://huggingface.co/ACE-Step/acestep-v15-sft)

The 5 Hz LM planner is not used. `ace-synth` only renders the DiT and VAE. Planner output comes from the separate `ace-lm` tool, which this install does not include, so the 1.7B LM was not downloaded.

The captions name only warm acoustic and orchestral parts: low strings, cello, sarangi or esraj, bansuri, soft frame drum and low toms, and piano for the credits. The DiT has no negative prompt, and naming an instrument, even to exclude it, pulls the conditioning towards it. The avoid list is enforced by leaving those words out and by measuring the takes.

## Quality gate

`Production/tools/music_post.py measure` fails a take on any of the following:

- **Drone/bell score above 0.40.** This is the share of the A-weighted long-term spectrum held by the two strongest pitch lines, each about 18 Hz wide. The rejected turbo takes score 0.63 (royal court, 264 and 393 Hz) and 0.65 (river, 440 and 223 Hz).
- **Ringing.** One pitch keeps at least 35 % of the sound for 6 s or more.
- **Harsh top or hiss.** The 8–16 kHz band is above −14 dB of the whole spectrum, or above −20 dB in the quietest fifth of the take.
- **Clipping.** More than 8 flat-topped runs, or a run longer than 16 samples. The runtime flattens a few peaks of up to 14 samples in every take, and the master inherits them at −2 dBTP.

Loudness comes from FFmpeg `loudnorm`, with `ebur128` as a cross-check (±0.2 LU on these files). The centroid is the librosa magnitude-weighted mean; by this definition the old royal court take measures 914 Hz.

| Take | LUFS | True peak dBTP | LRA | Centroid Hz | Drone (two lines) | Longest ring | 8–16 kHz / quiet dB | Clip runs/longest | Gate |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | --- |
| intro 1500 | −12.9 | +0.00 | 2.7 | 684 | 0.24 (328, 293 Hz) | 4.5 s / 37 % | −51.4 / −49.5 | 2/14 | pass |
| intro 1501 | −15.8 | +0.08 | 6.3 | 1069 | 0.28 (469, 662 Hz) | 2.4 s / 34 % | −40.7 / −42.3 | 3/7 | pass |
| intro 1502 | −13.8 | +0.02 | 9.2 | 872 | 0.19 (879, 440 Hz) | 3.0 s / 45 % | −41.6 / −54.5 | 3/9 | pass |
| intro 1503 (CPU) | −12.7 | +0.01 | 4.5 | 768 | 0.30 (328, 352 Hz) | 3.7 s / 28 % | −46.2 / −41.1 | 4/7 | pass |
| credits 3200 | −13.7 | +0.02 | 4.0 | 1182 | 0.25 (393, 785 Hz) | 3.6 s / 43 % | −40.1 / −36.7 | 5/10 | pass |
| credits 3201 | −12.9 | +0.05 | 9.3 | 1040 | 0.49 (522, 440 Hz) | 3.8 s / 48 % | −43.9 / −47.4 | 6/13 | **fail** |
| credits 3202 | −14.5 | +0.01 | 4.1 | 1197 | 0.26 (522, 785 Hz) | 4.1 s / 34 % | −41.2 / −34.5 | 6/10 | pass |
| **Series_Intro_Theme** | −16.0 | −2.00 | 4.1 | 1027 | 0.21 | 2.5 s / 33 % | −41.0 / −42.9 | 3/7 | pass |
| **Series_Intro_Theme_alt** | −16.0 | −3.24 | 3.8 | 796 | 0.30 | 3.6 s / 33 % | −45.9 / −40.9 | 4/7 | pass |
| **Series_End_Credits** | −16.0 | −2.00 | 4.9 | 1204 | 0.26 | 4.1 s / 34 % | −41.1 / −34.6 | 6/10 | pass |
| **Series_End_Credits_alt** | −16.0 | −2.41 | 3.7 | 1183 | 0.24 | 3.4 s / 42 % | −40.1 / −36.7 | 5/10 | pass |

The intro pick depends on where the hit falls. Take 1501's strongest low-frequency onset is at 5.49 s, 116 times the median onset strength, so it needed only a 7 ms shift. The strongest hits in 1500, 1502 and 1503 fall at 10.9 s, 16.1 s and 10.2 s. A 15 s window built around those leaves too little music after the hit before the take ends at about 17 s. For the credits, take 3202 ends on its own at 32.6 s, closest to the 32 s target, and take 3201 fails the drone score.

## Listen for

- In the intro, take 1501 stops for 0.6 s at 11.0 s and hits again at 11.6 s, under the chapter card. Check whether it reads as a dramatic stop or a dropout. If it is a dropout, the alt has no pause.
- The intro take opens on a hit. A 1 s fade-in turns it into a swell under the logo build. After true-peak limiting (at most 1.6 dB at the 5.5 s hit), the hit at 12.3 s measures about 20 % stronger in the master.
- Instrument identity (sarangi, bansuri, esraj, no bells) is not measured, only drone and bell dominance.

## Timing on this workstation

| Run | Cue length | Total per take | DiT (50 steps) | VAE decode |
| --- | ---: | ---: | ---: | ---: |
| GPU, GTX 1650 `Vulkan1`, batched CFG | 20 s | 11.5–14 min | 515–576 s | 37–89 s |
| GPU, split CFG (`--split-cfg`) | 36 s | 7.3–15.6 min | 279–604 s | 13–72 s |
| CPU, i5-10300H, 4 threads | 20 s | 65 min | 3305 s (66 s/step) | 292 s |

These runs shared the machine with Unity and Blender batch jobs, and the CPU figure is from a fully loaded processor. During the credits batch the GPU reached 92 °C and its SM clock dropped to 300 MHz. That throttling explains the spread in GPU times. Model loading from the laptop HDD took up to 9 minutes per stage before the generator started prefetching each GGUF sequentially. With prefetch it takes 4–130 s per stage, depending on disk contention. On the GTX 1650, 36 s cues need `--split-cfg`, because batched CFG at that length caused a Vulkan device address fault.

## Regenerate

From the repository root in PowerShell:

```powershell
$python = 'D:\Tools\Blender\blender-5.2.2-windows-x64\5.2\python\bin\python.exe'
$takes = 'Renders/Audio/Music/Series'
& $python Production/tools/generate_music.py --episode Series series_intro --seed 1500 --takes 4 --device Vulkan1 --output-dir $takes
& $python Production/tools/generate_music.py --episode Series series_end_credits --seed 3200 --takes 3 --device Vulkan1 --split-cfg --output-dir $takes
& $python Production/tools/music_post.py measure (Get-ChildItem "$takes/*.wav").FullName --json "$takes/metrics.json"
& $python Production/tools/music_post.py master "$takes/Series_series_intro_20s_1501_sft-Q8_0.wav" Production/Series/Audio/Music/Series_Intro_Theme.wav --length 15 --align-onset 5.5 --fade-in 1.0 --fade-out 0.8
& $python Production/tools/music_post.py master "$takes/Series_series_intro_20s_1503_sft-Q8_0.wav" Production/Series/Audio/Music/Series_Intro_Theme_alt.wav --length 15 --align-onset 5.5 --fade-out 0.8
& $python Production/tools/music_post.py master "$takes/Series_series_end_credits_36s_3202_sft-Q8_0.wav" Production/Series/Audio/Music/Series_End_Credits.wav --length 32 --fade-out 1.5
& $python Production/tools/music_post.py master "$takes/Series_series_end_credits_36s_3200_sft-Q8_0.wav" Production/Series/Audio/Music/Series_End_Credits_alt.wav --length 32 --fade-out 2.5
```

The same seed and settings reproduce a take. GPU runs wait for the shared lock in [gpu_lock.py](../../../tools/gpu_lock.py), and one lock covers every take in a run.

`master --align-onset` places the strongest low-frequency onset at the given time, with at most 1 s of pre-roll, as long as the music keeps playing until the fade-out. Without it, `master` keeps a natural ending that falls between 2 s before and 3 s after `--length`, and fades into it. If there is none, it cuts at `--length` under the fade. Fades are raised-cosine. Loudness is set with a 4× oversampled lookahead true-peak limiter at a −2.0 dBTP ceiling, repeated until both targets hold.
