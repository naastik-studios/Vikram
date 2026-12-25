# Story to video: the chapter pipeline

This is how a finished story becomes an episode. **Audio comes first.** A chapter is heard and approved as a radio play before any picture is rendered. Picture is the fast step: about an hour of Unity rendering per chapter. AI voice and music generation are the slow steps, so they are kept small and done once.

Every stage ends in a **gate** (✅): a check that has to pass before the next stage starts. Gates marked 🎧 need the user's ear.

| # | Stage | Output | Tool | Rough time |
| --- | --- | --- | --- | --- |
| 0 | Story | `अध्याय NN - <title>.md` | [STORY_RULES](STORY_RULES.md) checklist | — |
| 1 | Screenplay | `Production/ENN/RoughCut/ENN_RoughCut.json` | written by hand or by agent | 1–2 h |
| 2 | Voice bible (once per character) | `CAST` entries in `voice_chapter.py` | voice design pass | 20–40 min per new character |
| 3 | Dialogue | `Renders/ENN_Chapter_Voices/Chosen/*.wav` | `voice_chapter.py --takes 1` | ~1 h per chapter |
| 4 | Music and effects | per-scene cue picks, effects list | `generate_music.py`, `music_post.py` | 1–2 h, GPU |
| 5 | Radio play | `ENN_RadioPlay.wav` plus the timeline | `roughcut_timeline.py`, audio mix | 10 min |
| 6 | Assets | new characters, props, marks, cameras | Blender → `export_roughcut_unity.py` | varies |
| 7 | Blockout film | proof stills, then all scenes | `RoughCutBuild` (Unity) | 30–60 min |
| 8 | Polish passes | acting, lighting, effects | [ART_PASSES](../ART_PASSES.md) | ongoing |
| 9 | Assembly | `ENN_ChapterN.mp4` with intro and credits | `roughcut_assemble.py` | 15 min |

---

## 1. Screenplay: from story to script

Turn the story into the rough-cut script format, with scenes, then shots, then lines.

- **One line, one breath.** Each line is a single sentence of about 110 characters or fewer; split longer ones. Parler loses track on long prompts, which is why lines got dropped in Chapter 1.
- **Speaker and delivery on every line.** For example `"delivery": "dry, amused, a beat before the punchline"`. Delivery notes drive the voice and stop it from going flat.
- **Narration ≤ 15 %.** The narrator only links scenes. If a scene is being explained, rewrite it as dialogue or action.
- **Pauses are part of the script.** Give comic timing (`pause_after_s`) and the "रुकिए — आप क्या कहेंगे?" beats their own held shot and silence.
- **Every shot has:** a set and time of day, the actors at marks with a pose and facing, a camera (set camera or near framing), props and states.
- **Effects cues per shot,** for example `"sfx": ["buffalo_moo", "crowd_laugh"]`.

✅ **Gate 1:** read the script aloud with a stopwatch. The episode runs 9–11 minutes, every scene changes something, and the story checklist still passes.

## 2. Voice bible: design each voice once

Done once per character, then reused in every chapter. New characters get a design pass when they first appear: Chapter 1 adds the ojha, his apprentice and Chunni.

1. Pick 3–4 candidate voices and descriptions for the character.
2. Render 2–3 test lines that show their range (calm, angry, funny) with 2 seeds each.
3. 🎧 The user picks one by ear.
4. Lock the voice, description, seed and pitch target in `CAST`, and note the pick in `Production/Series/Audio/VOICE_BIBLE.md`.

Rules:
- No "rough", "raspy" or "gravelly" words; the tool strips them anyway.
- Narrator pace is about 10–12 characters a second.
- Betal's voice must clearly differ from Vikram's.

✅ **Gate 2:** 🎧 every speaker in the chapter has a locked, approved voice.

## 3. Dialogue: one take per line

- `voice_chapter.py --takes 1`: each line is rendered once with its locked settings.
- Automatic checks on every take: Whisper error rate, speech rate, pitch contour, wobble and length.
- Only failing lines are re-rendered: `--lines <ids> --force --takes 2`.
- A pick by ear always wins, and is never overwritten.

✅ **Gate 3:** no line is misheard and none is flat by the numbers.

## 4. Music and effects

- One music cue per scene, written in the style of the [series cue sheet](Audio/Music/Music_Cues.json): quiet, with lots of space for dialogue, and no tanpura drone, bells or swells.
- 2–3 takes per cue. Run `music_post.py measure` and keep the passing take with the darkest, steadiest sound.
- Score bed at about −28 LUFS, ducked under dialogue and low-passed so it stays behind the voices. The user's standing note: **music subtle, never overpowering.**
- Effects are reused from a shared library (wind, fire, crowd, water, footsteps, animals). New ones are added to that library, not generated per chapter.

✅ **Gate 4:** 🎧 each cue is heard once against its scene.

## 5. Radio play: the audio approval

`roughcut_timeline.py` times every shot from the chosen takes. The dialogue, music and effects are then mixed into one WAV with nothing on screen, and the user listens straight through.

- [radio_play.py](../tools/radio_play.py) does the mix. The sound plan is `Production/<episode>/RoughCut/<episode>_RadioPlay.json`: which music, room tone and effects play in which shot.
- Effects come from the shared library, `Audio/SFX`, built by [sfx_library.py](../tools/sfx_library.py). Crowd sounds are layered from background voices made by [sfx_crowd_voices.py](../tools/sfx_crowd_voices.py). Build a sound once and reuse it.
- Reuse music takes that already passed the gate before generating new ones.
- The mix fails its check if any line stands less than 15 dB above the music and effects.

🎧 **Gate 5, the big one.** Is it gripping, clear and funny **by ear alone**? Fix the script, the delivery or the timing here, where it is cheap. Picture work starts only when this passes.

## 6. Assets

- List the new characters and props from the chapter's निर्माण नोट.
- Use the finished characters from the [cast page](../../Blender/Characters/CAST.md). Only a named person who is not listed there is built new, with MPFB 2 through `cast_build.py` ([HUMAN_MODELS.md](../HUMAN_MODELS.md)). Build the props in Blender, and add marks and cameras to the sets.
- Chapter props live in one script per chapter (`Blender/tools/chapter1_props.py`): one builder per prop, listed in `PROPS`. Run it with a picture path to look at them.
- `export_roughcut_unity.py -- --props <ids>`, then `RoughCutImport.ImportProps` in Unity (new props only), or `ImportAll` for sets and cast too.

✅ **Gate 6:** every actor, prop, mark and camera in the script exists in `RoughCut_Manifest.json`.

## 7. Blockout film

1. **Stage every shot** in the script JSON. Staging fields never change the timing, so the approved sound stays in place. Rerun `roughcut_timeline.py` after each change.
2. **Proof stills:** `RoughCutBuild.RenderShotProofs`, one still per camera setup. Check framing, faces, hands, blocking and anything in front of the camera, and fix those before the full render. `ImportPropsAndRenderShotProofs` also imports new props first.
3. **All scenes:** `RoughCutBuild.RenderScenes`, then `roughcut_assemble.py`, which lays the picture on the approved radio play without remixing it.

### Staging fields

Positions are Blender metres `[x, y, z]`; bearings are compass degrees (0 is north, +Y).

| Field | What it does |
| --- | --- |
| `camera` | `{"near": actor, "framing", "from" or "yaw"}`, `{"over": actor, "near": actor, "side"}` over the shoulder, `{"two": [actors], "side"}`, `{"eye", "look", "fov"}`, or `{"set_camera"}`. All take `push` (slow move in) and `follow`. |
| `cuts` | `[{"line": 2, "camera": ...}, {"at_s": 1.5, ...}]`: a new setup inside the shot, starting just before that line. It may replace `camera`, `actors`, `set_props` or `hide`. |
| `actors` | `at` or `mark`, `face`, `look`, `pose`, `legs` (`stand`, `sit`, `sit_ground`, `kneel`, `ride`), `prop` and `prop_l` in the hands, `hand_l` and `hand_r` (a hand target), `point_at`, `move_to`, `attach` (carried). `spots` and `cast` place a crowd. |
| `set_props` | `prop`, `at`, `face` or `yaw`, `tilt`, `to` and `window` (it moves), `light` (`color`, `range`, `intensity`, `from`, `flicker`). |

Rules that made Chapter 1 readable: cut to whoever speaks, keep the camera on one side of two people, give every line a visible speaker or a reason not to, and show each clue in its own close-up.

✅ **Gate 7:** 🎧👀 the user watches the blockout.

## 8–9. Polish and assembly

Polish follows the [art passes](../ART_PASSES.md): acting, lip sync, lighting, effects and costume. Then the final assembly adds the series intro and the Naastik credits.

---

## Running it fast

- **GPU, one job at a time.** One lock file, `Renders/Tools/gpu.lock`, is shared with other projects. Don't run other GPU work while a chapter is in voices, music or render.
- **AI generation stays small.** One voice take per line and three music takes per cue. The 8-take run in Chapter 1 cost about 8.5 hours.
- **Audio approval before picture.** Changing a line after the picture is rendered means re-voicing, re-timing and re-rendering. Changing it at the radio-play stage costs minutes.
