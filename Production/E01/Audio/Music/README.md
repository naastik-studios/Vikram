# Local instrumental score

The generator now defaults to **ACE-Step 1.5 SFT 2B, Q8_0** (`acestep-v15-sft-Q8_0.gguf`) through the native `acestep.cpp` runtime. It runs 50 Euler steps with APG guidance 7.0 and shift 3.0, which is the ACE-Step 1.5 best-quality setting for non-turbo DiTs. The earlier takes came from **Turbo 2B, Q4_K_M**: 8 steps with no guidance on 4-bit weights. Those takes ring on sustained tones, which is the bell/drone sound described in review. The turbo path still works with `--model acestep-v15-turbo-Q4_K_M.gguf`, which selects 8 steps, guidance 1.0 and shift 3.0.

The workstation has an i5-10300H, 16 GB of RAM and a GTX 1650 with 4 GB of VRAM. The generator uses the diffusion model directly with an instrumental cue, a Q8 text encoder and the VAE. The 5 Hz LM planner is not used, because `ace-synth` only renders DiT and VAE. Its requests come from the separate `ace-lm` tool, which is not installed. The original models and this GGUF release are published under MIT. [ACE-Step model card](https://huggingface.co/ACE-Step/acestep-v15-sft) · [Native runtime](https://github.com/ServeurpersoCom/acestep.cpp/tree/973517b) · [GGUF files](https://huggingface.co/Serveurperso/ACE-Step-1.5-GGUF/tree/main) · [Inference settings](https://github.com/ace-step/ACE-Step-1.5/blob/main/docs/en/INFERENCE.md)

| Model considered | Fit for the film |
| --- | --- |
| ACE-Step 1.5 2B GGUF (SFT and Turbo) | Native Windows Vulkan and CPU backends, instrumental prompts and stereo 48 kHz output for multi-phrase underscore. [Runtime](https://github.com/ServeurpersoCom/acestep.cpp) |
| Stable Audio 3.0 Small-Music and Small-SFX | CPU inference and up to 120 seconds. The separate SFX model is useful for sound design. Self-hosting is governed by the Stability AI Community License. [Runtime comparison](https://stability.ai/explainers/self-hosted-vs-api-generative-audio-choosing-a-deployment-model) · [License terms](https://kb.stability.ai/knowledge-base/stable-audio-commerical-and-usage-licensing) |
| MusicGen Small and its Indian-classical derivatives | The 300M base is compact. Its weights are marked CC BY-NC 4.0, and the Indian-classical fine-tune builds on that base. [MusicGen model card](https://huggingface.co/facebook/musicgen-small) · [Indian-classical fine-tune](https://github.com/Tanishq-Soni77/musicgen-indian-classical) |
| DiffRhythm 2 | The project lists instrumental music generation as pending. The published inference example uses lyrics and a reference WAV. [Upstream repository](https://github.com/xiaomi-research/diffrhythm2) |

## Generate a cue

The cue sheet has three starting points. `river_mystery` uses bansuri and tanpura for the night river, `royal_court` uses a restrained sarangi motif, and `quiet_refuge` uses a warm drone and sparse tabla. These captions still ask for a tanpura drone and pakhawaj, so rewrite them in the style of the [series cue sheet](../../../Series/Audio/Music/Music_Cues.json) before you regenerate them. Edit the captions and seeds in [Music_Cues.json](Music_Cues.json) to audition variants. The script requests an instrumental and writes a stereo 48 kHz, 24-bit WAV into `Renders/Audio/Music/` by default. The file is named `<episode>_<cue>_<seconds>s_<seed>_<model>.wav`. Cue lengths describe the music sketch, so an editor can place and trim approved takes against picture and dialogue in Unity.

```powershell
$python = 'D:\Tools\Blender\blender-5.2.2-windows-x64\5.2\python\bin\python.exe'
& $python Production/tools/generate_music.py --list
& $python Production/tools/generate_music.py river_mystery --dry-run
& $python Production/tools/generate_music.py river_mystery --device Vulkan1 --takes 3
& $python Production/tools/generate_music.py river_mystery --model acestep-v15-turbo-Q4_K_M.gguf --device CPU
```

`--takes N` renders N takes with consecutive seeds, starting from the cue seed or `--seed`. `--steps`, `--guidance`, `--shift` and `--solver` override the model preset. The script defaults to the CPU backend. On this workstation the runtime enumerates the GTX 1650 as `Vulkan1`. GPU runs wait for the shared lock in [gpu_lock.py](../../../tools/gpu_lock.py), so they never overlap a Unity render or voice job. On the GTX 1650, an SFT take takes 7–15 minutes, against about 65 minutes on the CPU. Cues longer than about 30 seconds need `--split-cfg` to avoid a Vulkan device fault. Check every take with `Production/tools/music_post.py measure`, which rejects drone and bell takes. See the [series music notes](../../../Series/Audio/Music/README.md). To reuse the workflow for a later episode, put its cue sheet at `Production/E02/Audio/Music/Music_Cues.json` and run with `--episode E02`. Series-wide cues use `--episode Series`.

## SC04 score (current)

The testimony cut now uses two SFT takes written in the style of the [series cue sheet](../../../Series/Audio/Music/Music_Cues.json):

| Cue | Take | Sound | Gate |
| --- | --- | --- | --- |
| `sc04_court` | [E01_sc04_court_20s_4602.wav](Review/E01_sc04_court_20s_4602.wav) | Low legato cello and viola, pizzicato bass, muffled frame drum, a quiet sarangi phrase | Passes: drone 0.30 |
| `sc04_river` | [E01_sc04_river_20s_4623.wav](Review/E01_sc04_river_20s_4623.wav) | Dark cello line, pizzicato bass, hand-drum taps like water, short bansuri phrases, low piano | Passes |

How the takes were chosen:
- Each cue had three takes on the GTX 1650.
- The takes that failed `music_post.py measure` were rejected: court 4601, river 4611–4613, 4621 and 4622. In those, long held bansuri or tremolo notes read as drones.
- The river caption therefore asks for phrases that "never hold a note".

[compose_sc04_unity.py](../../../tools/compose_sc04_unity.py) places the takes:
- The court cue opens and closes the scene.
- Two river excerpts sit under the night inserts.
- The score is a quiet bed. In the opening, with no dialogue, it sits near -22 LUFS together with the foley.
- It fades in and out over 1.1-2.4 s, ducks further under each line and recovers slowly.
- It is low-passed at 6.5 kHz with a small dip near 2.8 kHz, so it stays behind the voices.
- The levels were lowered by about 7 dB after the first SFT mix was heard as too loud and overpowering.

The older turbo takes below are kept for reference only.

## Chapter rough-cut score

The five new scenes in the [rough cut](../../RoughCut/E01_RoughCut.json) have their own cues. They were written as a quiet bed under dialogue: sparse low strings, piano, plucked bass, short sarangi or bansuri phrases that "never hold a note", and no big rise. Each cue is 30 s, so the mixer can loop, crossfade or excerpt it to cover a 45–110 s scene. All takes are SFT Q8 on `Vulkan1` with `--split-cfg`. The chosen take for each cue is the passing take with the darkest sound and the least movement.

| Cue | Chosen take | Sound | Gate |
| --- | --- | --- | --- |
| `sc01_chamber` | [E01_sc01_chamber_30s_5102.wav](Review/E01_sc01_chamber_30s_5102.wav) | Dark, even bed: low piano, slow low strings, plucked bass | Passes: drone 0.33, LRA 5.2, centroid 588 Hz |
| `sc02_smashan` | [E01_sc02_smashan_30s_5201.wav](Review/E01_sc02_smashan_30s_5201.wav) | Low and steady: plucked bass and pizzicato figure, soft taps | Passes: drone 0.22, LRA 5.3, centroid 500 Hz |
| `sc03_reasoning` | [E01_sc03_reasoning_30s_5302.wav](Review/E01_sc03_reasoning_30s_5302.wav) | Patient piano and pizzicato bass under shifting low strings | Passes: drone 0.38, LRA 4.9, centroid 701 Hz |
| `sc05_darbar` | [E01_sc05_darbar_30s_5503.wav](Review/E01_sc05_darbar_30s_5503.wav) | Low strings and muted bass pulse, opening to a warmer close | Passes: drone 0.31, LRA 7.1, ring 5.6 s near 440 Hz |
| `sc06_dusk` | [E01_sc06_dusk_30s_5605.wav](Review/E01_sc06_dusk_30s_5605.wav) | Dark, calm piano and cello with plucked bass | Passes: drone 0.29, LRA 9.4, centroid 569 Hz |

Alternates that also pass are in [Review](Review/): sc01 5101 (bright and dynamic), sc02 5202 (sparse, with gaps), sc03 5301 and 5303 (5303 is brighter), sc05 5502 (bright), sc06 5603 (bright and dynamic). These takes failed the gate:
- sc01 5103: drone 0.47
- sc02 5203: drone 0.70, plus clipping
- sc05 5501: clipping
- sc06 5601: drone 0.52, plus clipping
- sc06 5602 and 5606: clipping
- sc06 5604: drone 0.41

None of the takes has been checked by ear. Picks were made from the measurements only.

## "भूत की बही" radio play

The new Chapter 1 reuses the passing takes above and adds one new cue, so only Scene 4 needed the GPU. Which take plays where is in [E01_RadioPlay.json](../../RoughCut/E01_RadioPlay.json), mixed by [radio_play.py](../../../tools/radio_play.py).

| Scene | Takes |
| --- | --- |
| SC01 | smashan 5202 |
| SC02 | court 4602, then chamber 5102 from Vikram's doubt |
| SC03 | smashan 5201, then reasoning 5302 and 5301; no music for the रुकिए pause |
| SC04 | [E01_bk_sc04_count_30s_6402.wav](Review/E01_bk_sc04_count_30s_6402.wav), then river 4623 at the ghat |
| SC05 | court 4602, no music for the buffalo joke, then darbar 5503 |
| SC06 | dusk 5605; no music for the रुकिए pause |

`bk_sc04_count` takes: 6402 passes (drone 0.30, LRA 3.5). 6403 fails with drone 0.59. 6401 crashed in the Vulkan runtime at load and was not repeated.

The music bed sits at -31 LUFS and drops another 8 dB under speech.

## First audition

[River at night](Review/E01_river_mystery_15s_4516.wav) is the first take from the `river_mystery` cue at seed `4516`. The engine wrote 15.04 seconds of stereo, 48 kHz, 16-bit audio. The first CPU run took about 9½ minutes, including weight loading. This is the raw model output for a listening review before placement and mixing against dialogue.

[Royal court](Review/E01_royal_court_18s_4517.wav) is the `royal_court` cue at seed `4517`. The same model wrote the full 18-second stereo WAV using `--device Vulkan1` on the GTX 1650. Both cues are used in the Unity testimony cut, with score ducking during dialogue.

Both turbo takes fail the drone/bell gate in `music_post.py measure`. In the royal court take, two pitch lines at 264 Hz and 393 Hz hold 63 % of the A-weighted sound. In the river take, tanpura lines at 440 Hz and 223 Hz hold 65 %. The limit is 40 %. Six of the seven SFT series takes score 19–30 %, and the seventh fails at 49 %. Replace these takes with SFT takes when the scene cues are regenerated.

## Runtime files

The default runtime directory is `Renders/Tools/ACE-Step.cpp`. The model files belong in its `models` folder. The `ace-synth.exe` and GGML DLLs belong in the same directory under `build/Release`. The Python wrapper uses the command-line synthesizer directly and generates locally after the one-time download. The weights have public download links. [Upstream Windows binaries](https://www.serveurperso.com/temp/acestep.cpp-win64/build/Release/) · [CLI source](https://github.com/ServeurpersoCom/acestep.cpp/blob/973517be024ff8b6bbd50e0adc9e308ab2ed71b3/tools/ace-synth.cpp)

| Filename | Role | Bytes |
| --- | --- | ---: |
| `acestep-v15-sft-Q8_0.gguf` | Default DiT | 2,549,527,936 |
| `acestep-v15-turbo-Q4_K_M.gguf` | Optional fast DiT | 1,445,710,272 |
| `Qwen3-Embedding-0.6B-Q8_0.gguf` | Text encoder | 784,144,960 |
| `vae-BF16.gguf` | VAE | 337,420,928 |
