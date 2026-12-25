# Chapter 1 production plan

Goal: a finished, production-quality Unity film of **सात गवाह, एक आवाज़** in a stylized painterly look: graphic-novel lighting, hand-painted surfaces, real anatomy, warm firelight against cool moonlight. The series intro and end credits are reusable for every episode.

## Decisions

| Area | Choice |
| --- | --- |
| Look | Stylized painterly (proper anatomy, sculpted faces, painted textures, strong rim light, fog, film grade) |
| Renderer | Unity 6.3 URP, Linear colour, HDR, ACES, MSAA 4× + SMAA, SSAO, soft shadows. HDRP is too heavy for a 4 GB GPU |
| Characters | Rebuilt on MPFB2 / MakeHuman CC0 bases plus the existing Human Base Mesh heroes, then stylized costumes and painted textures |
| Lip sync | Our own 13 Hindi visemes built from CC0 MakeHuman units ([Visemes](Series/Visemes/README.md)), timed by Rhubarb and aligned to the Devanagari script |
| Voices | AI4Bharat IndicF5 (MIT) cloning the delivery of emotional reference clips recorded by consenting performers. See `Production/E01/Audio/Voice/REFERENCE_RECORDING.md` |
| Music | ACE-Step 1.5 SFT at Q8 (not the 4-bit turbo), prompts without drones or bells, several takes per cue, mixed under dialogue |
| Mix targets | Dialogue around −23 LUFS per line with emotional dynamics kept; score ducked 10–14 dB under speech; masters at −16 LUFS, −1.5 dBTP |
| Text | All Hindi text is shaped by Windows WPF (`Production/tools/render_text.ps1`). TextMeshPro cannot join Devanagari correctly |
| Delivery | 2560 × 1440 at 24 fps, H.264 CRF 15 review masters, PNG frame sequences under `Renders/` |

## Chapter 1 scene breakdown

| Scene | Place and time | Story beats | Main assets |
| --- | --- | --- | --- |
| Intro | Series card | Naastik emblem, title over the smashan, chapter card | Done: `Production/Series`, `Unity/Assets/Series` |
| SC01 | Palace private chamber, evening | Vikram compares the seven statements; the window shows three dry steps; the guard reports the search of Shyam's house; Vikram orders his horse | Palace set, Vikram, guard, documents, window view of the ghat |
| SC02 | Smashan, night | Horse tied; the cloth lifts to show two heels; Betal on the branch; Vikram climbs, scrapes his knee and carries Betal | Smashan set, banyan, Betal ankle states, horse |
| SC03 | Chabutra and the refuge slope, night | The statements are read; the Halwai's roof view is blocked by the grain-market shed; the refuge list shows Gopal third; Vikram's realisation; he carries Betal up to the hut | Chabutra, documents, inserts of the roof, the tether and the sailors writing the list, refuge slope and hut |
| SC04 | Interrogation room, next morning | Chalk map on the floor; Halwai, neighbour, bell boy, mausi and two others trace the name back to Gopal; Gopal's testimony (the existing 62 s pilot) | Court set, chalk map, six witnesses, clerk, river inserts |
| SC05 | Open court (darbar) | Nandu is brought in; his daughter and the reed boat; Vikram withdraws his own order; the rope is untied; "where did the water come from?" | Darbar, crowd, Nandu, daughter, rope and boat props |
| SC06 | Smashan, dusk | Betal ties his ankle at the root; the page with one blank mohalla; the second page carries Vikram's own seal (hook into Chapter 2) | Smashan at dusk, documents |
| Credits | Series card | End card, next chapter, credit roll, Naastik brand card | Done |

Estimated runtime 12–13 minutes plus 15 s intro and 32 s credits.

## Twelve Unity art passes (applied to every scene)

Each pass ends with a 1440p still or a short turntable that must be approved before the next pass starts.

| # | Pass | What it adds | Accept when |
| --- | --- | --- | --- |
| 1 | Colour script | One painted key frame per beat: palette, value structure, warm/cool split | Every beat reads in greyscale at thumbnail size |
| 2 | Render baseline | URP asset, exposure reference, ACES, Linear, 24 fps timebase, camera lenses | Neutral grey card and skin chart match Blender within 0.1 EV |
| 3 | Layout and cameras | Shot cameras, lens choice, eyelines, screen direction, blocking at final timing | Animatic plays at full length with locked dialogue |
| 4 | Set dressing and silhouettes | Displaced ground, foliage cards, props, clutter, scale cues, foreground framing | Every shot has foreground, midground and background layers |
| 5 | Surface materials | Triplanar PBR (`Vikram/Series/Triplanar Lit`), wear, grime at contact, macro colour variation | No surface reads as flat colour at shot distance |
| 6 | Character look | Skin with warm subsurface tint, eyes with wet highlight, hair cards, cloth weave, jewellery | Close-ups hold up at 1440p; faces keep contrast under firelight |
| 7 | Key lighting | Motivated key, fill and rim; practical lights (diya, lantern, fire) with flicker | Faces and eyes read in every shot; silhouettes separate from backgrounds |
| 8 | Atmosphere | Fog bands, moonlit veils, smoke, light shafts, depth haze | Depth reads in three planes; no hard card edges |
| 9 | Effects | Embers, dust motes, water ripples and splashes, cloth wind, flame | Effects are timed to sound and story and never steal focus |
| 10 | Performance polish | Weight shifts, contacts, secondary motion, blinks, gaze, lip sync to IndicF5 dialogue | No foot sliding or hand popping at full speed |
| 11 | Post and grade | Bloom, depth of field, film grain, vignette, split toning, per-scene grade | Shots match across cuts; skin stays natural |
| 12 | Painterly finish and QC | Brush or Kuwahara stylization, edge ink where wanted, titles and subtitles, sound against picture, final decode check | The master passes the delivery checklist in `Production/ART_PASSES.md` |

## Order of work

1. **Foundation.** URP, packages, shared shaders, text renderer and the intro and credits pipeline.
2. **Voices and music.** Record reference clips, generate IndicF5 dialogue for SC04, regenerate the score with the new model, remix SC04 and judge it by ear.
3. **Characters.** Done: all 42 are finished on MPFB2 bases (face shapes, visemes, Unity rigs). Use them from the [cast page](../Blender/Characters/CAST.md) in every scene.
4. **SC04 gold shot.** Take the existing 62 s testimony through all twelve passes. It becomes the reference for every other scene.
5. **Remaining scenes.** SC02 and SC03 (smashan), SC01 (palace), SC05 (darbar), SC06 (dusk), each through the twelve passes.
6. **Edit.** Assemble the full chapter with the intro and credits; final mix; delivery masters.

## Hardware

i5-10300H (4 cores), 16 GB RAM, GTX 1650 4 GB, about 35 GB free on D:.

* Offline frame rendering in URP at 1440p is fine on this GPU. Only one GPU job runs at a time (`Production/tools/gpu_lock.py`).
* Close other heavy jobs (Blender batches from other projects) while Unity compiles or renders. They triple build times.
* Frames take about 4 GB per minute of 1440p film. Encode, review and then delete PNG sequences under `Renders/`.
* A cloud GPU (24 GB) is only worth renting for AI 3D generation or very long music batches.
