# Hindi mouth shapes (visemes)

The rebuilt cast speaks with our own 13 mouth shapes. They are built from MakeHuman's CC0 expression units plus two procedural sculpts, so no third-party viseme pack or unclear licence is involved. The set is tuned for Hindi: it separates dental त/द from retroflex ट/ड, labial फ from labiodental फ़/व, and rounded ओ/उ from spread ए/ई.

![Viseme review: front and three-quarter close-ups](../../../Blender/Previews/MPFB_Visemes.png)

| Shape | Hindi sounds | Mouth |
| --- | --- | --- |
| `VIS_MBP` | प फ ब भ म | Lips sealed and lightly pressed |
| `VIS_FV` | फ़ व | Lower lip tucked under the upper teeth |
| `VIS_AA` | आ ा | Widest jaw opening, relaxed lips |
| `VIS_A` | अ (schwa) | Neutral half-open |
| `VIS_E` | ए ऐ े ै | Half-open, spread |
| `VIS_I` | इ ई ि ी य | Nearly closed, spread, teeth showing |
| `VIS_O` | ओ औ ो ौ ऑ | Half-open, rounded |
| `VIS_U` | उ ऊ ु ू | Small, tight, pushed forward |
| `VIS_S` | स ज़ | Teeth together, lips slightly spread |
| `VIS_Dental` | त थ द ध न ल | Slightly open, tongue tip behind the upper teeth |
| `VIS_Retro` | ट ठ ड ढ ण ड़ ढ़ र ऋ | Slightly open, tongue tip curled back |
| `VIS_Velar` | क ख ग घ ङ ह क़ ख़ ग़ | Open, back of the tongue raised |
| `VIS_Palatal` | च छ ज झ ञ श ष | Teeth nearly closed, lips funnelled, tongue raised |

The recipes (unit weights and sculpt sizes) are in [hindi_visemes.json](hindi_visemes.json). Change a weight there and rebuild; Blender and the lip-sync tool read the same file.

Each character also gets a dark mouth cavity. MakeHuman heads are open inside, so without it an open mouth seen from the side shows the inside of the head. The cavity faces inward and is single-sided, so it never shows through the skin, and its floor drops with the jaw.

## Build, review and export

Run from the repository root with Blender 5.2.2 (full path in [AGENTS.md](../../../AGENTS.md)). The character `.blend` must have MPFB's expression units loaded, as `Blender/tools/mpfb_probe.py` does.

```powershell
$blender = 'D:\Tools\Blender\blender-5.2.2-windows-x64\blender.exe'
& $blender --background Blender/Characters/_MPFB_Probe/MPFB_Probe.blend --factory-startup --python-exit-code 1 --python Blender/tools/mpfb_visemes.py -- --stage build
& $blender --background Blender/Characters/_MPFB_Probe/MPFB_Probe_Visemes.blend --factory-startup --python-exit-code 1 --python Blender/tools/mpfb_visemes.py -- --stage render
& $blender --background Blender/Characters/_MPFB_Probe/MPFB_Probe_Visemes.blend --factory-startup --python-exit-code 1 --python Blender/tools/mpfb_visemes.py -- --stage export
```

`export` writes an FBX with the 13 `VIS_` shapes on the body, teeth, tongue and cavity, plus the 34 expression units renamed `FX_<unit>` for blinks, brows and smiles. It re-imports the file and checks every shape and bone. The test character passes: 64 bones, 47 moving body shapes, and the visemes on all four meshes.

## Timing from Hindi text

`Production/tools/hindi_lipsync.py` turns a Devanagari line into sounds (with Hindi schwa deletion, nukta letters and nasal assimilation), then lines them up with [Rhubarb](https://github.com/DanielSWolf/rhubarb-lip-sync)'s timing. Rhubarb hears when the mouth opens and closes; the script decides which Hindi shape it is.

```powershell
$python = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
& $python -X utf8 Production/tools/hindi_lipsync.py --text "चौकी पर दीया था।" --phonemes
& $python -X utf8 Production/tools/hindi_lipsync.py --text "चौकी पर दीया था।" --wav line.wav --out line.visemes.json
& $python -X utf8 Production/tools/hindi_lipsync.py --unity Unity_Visemes.json --out Unity_Visemes_hindi.json
```

`--unity` keeps Rhubarb's letter cues (`mouthCues`) for the existing Unity driver and adds a `visemes` list per line for the new cast. On the 12 SC04 lines it produced 149 dental, retroflex, velar, palatal and फ़/व shapes that Rhubarb alone cannot express, with no cue under 20 ms. Lip closures are held for at least 60 ms so they read on screen.

## Unity playback

[HindiVisemes.cs](../../../Unity/Assets/Scripts/HindiVisemes.cs) plays the timings on the rebuilt cast (Vikram, Betal and Gopal).

- **Binding:** it finds every `VIS_` shape on a character's body, moustache, teeth, tongue and cavity.
- **Blending:** each shape rises and falls with the `timing` values from the JSON:
  - 45 ms attack
  - 70 ms release
  - the mouth leads the sound by 30 ms
- **Strength:** neighbouring shapes crossfade instead of popping. Lip closures (`MBP`, `FV`) always reach full strength, and very short open shapes are softened so fast speech does not flap.
- **Blinks:** idle blinks run on the `FX_eye-*-closure` units, on a schedule seeded per character.

It plays in two ways:

| Use | How |
| --- | --- |
| Edited scenes | [DialogueLipSync](../../../Unity/Assets/Scripts/DialogueLipSync.cs) reads a dialogue track such as `Unity/Assets/Art/E01/SC04/Unity_Visemes.json`. A speaker with `VIS_` shapes plays its `visemes` list, or its Rhubarb cues mapped to Hindi shapes when a line has no list. Older rigs keep the `Mouth_*` shapes. |
| One line from an AudioSource | Add [HindiLipSyncPlayer](../../../Unity/Assets/Scripts/HindiLipSyncPlayer.cs) and give it the character, the voice AudioSource and the line's `hindi_lipsync.py --out` JSON. |

### Lip-sync check

Run this with the editor closed:

```powershell
& 'D:\Unity\Hub\Editor\6000.3.25f1\Editor\Unity.exe' -batchmode -force-d3d11 -projectPath Unity -executeMethod Vikram.Editor.Series.LipSyncCheck.RenderAll -logFile Renders/LipSync/unity.log -quit
```

```powershell
& Renders/Tools/FFmpeg/ffmpeg-9.1-essentials_build/bin/ffmpeg.exe -y -framerate 24 -i Renders/LipSync/SC04/frame_%05d.png -i Unity/Assets/Art/E01/SC04/Soundtrack.wav -c:v libx264 -pix_fmt yuv420p -crf 18 -c:a aac -shortest Production/E01/Unity_Review/E01_SC04_LipSync_Check.mp4
```

- **Video:** Gopal and Vikram speak the 12 SC04 lines side by side in face close-ups. The result is [E01_SC04_LipSync_Check.mp4](../../E01/Unity_Review/E01_SC04_LipSync_Check.mp4).
- **Mouth shapes:** the run also writes [the 13 shapes on Gopal's face](../../../Blender/Previews/Gopal_MPFB_Visemes_Unity.png).
- **Batch renders:** they bake each frame's skinned pose into proxy meshes ([BakedSkinning.cs](../../../Unity/Assets/Editor/Series/BakedSkinning.cs)). Otherwise repeated renders in one editor update reuse stale blend shapes.

## Still to do

* Paint the teeth, gums and tongue in the character look pass. MakeHuman's tongue is a flat slab and the back teeth read grey inside the mouth.
