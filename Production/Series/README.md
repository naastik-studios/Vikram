# Series intro and end credits

Every episode opens with the same 15-second intro and closes with the same 32-second end credits. Only the episode card text changes. Both are real-time Unity scenes rendered frame-exact at 24 fps.

| Episode | Intro | Credits |
| --- | --- | --- |
| E01 | [E01_Series_Intro.mp4](../E01/Unity_Review/E01_Series_Intro.mp4) | [E01_Series_Credits.mp4](../E01/Unity_Review/E01_Series_Credits.mp4) |

## Intro (15 s)

| Time | Picture | Sound |
| --- | --- | --- |
| 0.0–4.2 s | The 3D Naastik emblem assembles out of black: the red ring and white ring spin in, the न rises, the red bar slams in at 1.6 s and the dot pops at 2.3 s. **NAASTIK** and **नास्तिक की प्रस्तुति** burn in below; the emblem flares into embers | Sub swell, ring whooshes, the bar impact, ember crackle |
| 4.2–11 s | A low crane through moonlit mist at the smashan: banyan, hanging cloth, a pyre and the silhouette of Vikram carrying Betal. The forged-stone **विक्रम-बेताल** rises at 5.5 s, **तर्क पच्चीसी** follows at 6.6 s, both lift away in embers at 10 s | Night wind and fire, a riser into the title hit |
| 11–15 s | Episode card over the dimmed set: **अध्याय १ · सात गवाह, एक आवाज़** with the English title, burning away into black | Card hit, ember tail |

## End credits (32 s)

A lantern on a stack of books (SCIENCE, REASON, HUMANITY, LOGIC) on the left; text on the right. **अध्याय १ समाप्त** and the next chapter's title, then the credit roll, then the Naastik brand card with the website, every social handle and the e-mail address.

## Change the text

* Episode text: `Production/Series/Episodes/<EP>.json` (chapter number and title, English title, end line, next chapter, voice credits).
* Series text and credits: `Production/Series/series.json` (titles, brand, socials, credit blocks, disclaimer).

Create `E02.json` from `E01.json` for the next episode and run the build with `--episode E02`.

## Build and render

Run from the repository root. Close the Unity editor for this project first, because the build runs Unity in batch mode.

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -X utf8 Production/tools/build_series_cards.py --episode E01
```

| Stage | What it does |
| --- | --- |
| `text` | Renders every Hindi and English line with correct Devanagari shaping (`render_text.ps1`, WPF) into `Unity/Assets/Series/Text` and `Unity/Assets/Series/Episodes/<EP>/Text` |
| `blender` | Builds the 3D emblem and titles, the Vikram-carries-Betal pose, the smashan set and the credits props (`Blender/tools/build_series_assets.py`). Runs once; add `--force` to rebuild |
| `unity` | Builds `Unity/Assets/Series/Episodes/<EP>/<EP>_SeriesIntro.unity` and `<EP>_SeriesCredits.unity` and renders 2560 × 1440 frames to `Renders/Series/<EP>` |
| `audio` | Synthesises the sound design and mixes it under the series themes in `Production/Series/Audio/Music`, mastered to −16 LUFS |
| `encode` | Writes the review movies to `Production/<EP>/Unity_Review` |

Pick stages with `--stage text unity audio encode`.

## Edit in Unity

Open `Unity/Assets/Series/Episodes/E01/E01_SeriesIntro.unity`. The `SeriesSequence` component on the root holds every camera shot, pose, light, reveal and particle cue as editable tracks. Scrub with **Preview Time** in Edit Mode, or press Play to watch it with the soundtrack. **Tools ▸ Vikram ▸ Series** rebuilds the scenes and renders proofs.

## Brand assets

`Production/Series/Brand` holds the supplied logos and banners (`Source/`), a clean vector rebuild of the emblem (`naastik_logo_vector.svg` and `.json`) and transparent 2048 px layers. `Production/tools/brand_logo_vector.py` regenerates them.

## Licences

Fonts: Rozha One, Tiro Devanagari Hindi, Mukta, Anton, Bebas Neue and Yatra One, SIL Open Font Licence (licence files next to each font). Textures: Poly Haven, CC0. Character anatomy: Blender Studio Human Base Meshes, CC0.
