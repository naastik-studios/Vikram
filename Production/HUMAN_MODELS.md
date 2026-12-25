# Human models: one tool for the whole series

**Standard (22 December 2026):** every human character, in Chapter 1 and all later chapters, is built with **MPFB 2 (MakeHuman for Blender)** through [cast_build.py](../Blender/tools/cast_build.py). Do not hand-sculpt humans, start from another base mesh or add a one-off builder script.

Animals, props and sets are not covered by this.

## The tool

| Part | What it does |
| --- | --- |
| MPFB 2.0.18 | MakeHuman body, face targets, rig, eyes, teeth and tongue. Installed in the portable Blender 5.2.2, with the CC0 MakeHuman system assets |
| [cast_build.py](../Blender/tools/cast_build.py) | The only entry point. Stages: `body`, `dress`, `render`, `details`, `states`, `export` |
| [cast_recipes.py](../Blender/tools/cast_recipes.py), [_men](../Blender/tools/cast_recipes_men.py), [_women](../Blender/tools/cast_recipes_women.py), [_support](../Blender/tools/cast_recipes_support.py), [_crowd](../Blender/tools/cast_recipes_crowd.py), [_guests](../Blender/tools/cast_recipes_guests.py) | One recipe per character in `CAST`: face, body, skin, height, clothes and hair |
| [cast_face.py](../Blender/tools/cast_face.py) | Shapes the head to the reference: solves the MakeHuman face targets from points marked on the portrait, then fits face width, skull depth and crown to the front view |
| [cast_portrait.py](../Blender/tools/cast_portrait.py), [cast_age.py](../Blender/tools/cast_age.py) | Skin detail (lines, moles, stubble) taken from the reference portrait, or painted by age when there is none |
| [cast_wardrobe.py](../Blender/tools/cast_wardrobe.py), [cast_cloth.py](../Blender/tools/cast_cloth.py), [cast_fabric.py](../Blender/tools/cast_fabric.py), [cast_pieces.py](../Blender/tools/cast_pieces.py) | Clothes cut from patterns, sewn and settled by cloth simulation, with painted fabric |
| [cast_hair.py](../Blender/tools/cast_hair.py) | Strand-card hair, brows, lashes, moustaches and beards |
| [mpfb_visemes.py](../Blender/tools/mpfb_visemes.py) | Mouth cavity and the 13 Hindi mouth shapes ([details](Series/Visemes/README.md)) |
| [CharacterImport.cs](../Unity/Assets/Editor/Series/CharacterImport.cs) | Unity import: URP materials, Humanoid rig, blend shapes and prefab |

## Adding a character

1. Save the reference picture as `Blender/Characters/<Name>_MPFB/<Name>_Concept.jpg`.
2. Add a `CAST["<Name>"]` entry to the matching recipe file. Copy the closest existing character and change its values.
3. Mark the face in `<Name>_Face.json` (corners of the eyes, nose, mouth, ear, chin, outline, and the areas of brow, moustache and beard), in pixels of the reference. Without this file the recipe's own `TARGETS` shape the face.
4. Run the stages below, and compare the review sheet with the reference before exporting.
5. Import into Unity (last command below), look at `Blender/Previews/<Name>_MPFB_Unity.png` and check the prefab against the [art gates](ART_PASSES.md).

A character who returns in a later chapter reuses the same prefab. Costume or state changes go into that character's recipe, not into a second model.

## Recipe settings that make the likeness

| Key | Meaning |
| --- | --- |
| `FRONT=(eyes, cheeks, jaw, chin)` | Widths in the front view, as shares of the distance from the eyes to the chin. The chin value is optional |
| `CROWN`, `DEEP`, `NECK` | Skull above the eyes, skull length from the side (shares of the same distance), extra neck length in metres |
| `FACE_SIZE`, `SHOULDERS`, `GIRTH` | Face, shoulder and belly size as shares of the body's height |
| `REVIEW_ARMS`, `LIFT` | Degrees the arms hang down and the collar bones are held up in the standing pose the clothes are cut in |
| `SWATCH` | Boxes on the reference picture from which each fabric takes its colour and thread |
| `BROW`, `BEARD`, `DYE`, `EYE`, `GAZE` | Hair and eye settings that override the defaults |
| `MOUSTACHE` | Moustache grown hair by hair inside the `moustache` outline of `<Name>_Face.json`: `length`, `width` and `spacing` of the hairs in metres, `volume` (how far it stands off the lip), `loose` (stray hairs), `grey` (share of silver hairs), `fade` (0 to 1, how much skin shows between short bristles) |
| `STATES` | Story states of one body part, such as Betal's swollen and bandaged ankle: the bone, the shape key and the pieces shown in each picture. The `states` stage renders them side by side |
| `SITS` | `True` for a long kurta worn sitting on the ground (Betal, the Clerk): its front lies in the lap as one soft sheet instead of being pulled apart by the knees |
| `SLIM_SLEEVES` | Share of the room left between arm and sleeve, for sleeves that look too wide with hanging arms (Vikram: 0.45) |

Measure these on the reference picture and check the result beside it: `Renders/<Name>_MPFB/compare.jpg` is written with every review render.

## Clothes worn over each other

Use these in the recipe, after both garments exist, instead of moving points by hand:

| Call | When |
| --- | --- |
| `W.press_under(lower, upper)` | The lower garment shows between the folds of a shawl or stole: its covered part is laid flat on the body |
| `W.upper(..., armhole=True)` | A vest. It is sewn with a sleeve, which holds it on the shoulder, and then cut round the arm |
| `W.tuck_under(lower, upper)` | A few points of the lower garment stick out through the upper one, or a hem goes inside a waistband |
| `sleeves=False` (both calls) | A shirt with sleeves under a vest: the sleeves hanging beside the body stay as they are. `above=` keeps `press_under` off the trousers, `spare="collar"` leaves the seam at the collar alone |
| `W.hold(part, over, z)` | A belt goes over a hanging cloth: draws the cloth in at height `z`. Call it before `W.belt` |

After `W.finish` the rig is back in its rest pose, but the measurements in `B.world` still belong to the standing pose. A shape key made in `AFTER_DRESS` must take both the skin and the joints from the rest pose (see `after_betal`).

### Sleeves in motion

Clothes are sewn on hanging arms, so the side of a kurta lies against the arm. `Blender/tools/cast_fit.py` decides from the flat pattern what is sleeve and what is body, so that a raised arm does not lift the side like a wing; it also hides the skin inside the sleeves and under the cloth, relaxes the underarm, and stores the surface directions of the hanging arms (the ones of the rest pose turn into black patches in Unity). `dress` does this as its last step. For a character that is already dressed, `--stage refit` does the same without sewing or painting anything again; export afterwards.

## Commands

Run from the repository root. Replace `Vikram` with the character's name.

```powershell
& 'D:\Tools\Blender\blender-5.2.2-windows-x64\blender.exe' --background --factory-startup --python-exit-code 1 --python Blender/tools/cast_build.py -- --who Vikram --stage body dress
```

Rendering uses the GPU, so it goes through the shared lock:

```powershell
python Production/tools/gpu_lock.py --owner cast -- 'D:\Tools\Blender\blender-5.2.2-windows-x64\blender.exe' --background --factory-startup --python-exit-code 1 --python Blender/tools/cast_build.py -- --who Vikram --stage render
```

```powershell
& 'D:\Tools\Blender\blender-5.2.2-windows-x64\blender.exe' --background --factory-startup --python-exit-code 1 --python Blender/tools/cast_build.py -- --who Vikram --stage export
```

Unity import, after the export. Several names separated by commas share one start of the editor. Close the project in the Unity editor first:

```powershell
python Production/tools/gpu_lock.py --owner cast -- 'D:\Unity\Hub\Editor\6000.3.25f1\Editor\Unity.exe' -batchmode -quit -force-d3d11 -projectPath Unity -executeMethod Vikram.Editor.Series.CharacterImport.ImportAndCheck -vikramCharacter Vikram,Betal -logFile Unity/Logs/cast_import.log
```

## Replaced

These stay in the repository for reference. Do not use them for new work:

- `build_vikram_mpfb.py`, `build_betal_mpfb.py`, `build_gopal_mpfb.py` and `vikram_mpfb_dress.py`: the first MPFB versions, with one script per character.
- The older hand-built models and their builders, such as `build_cast.py`, `build_nandu.py`, `build_halwai.py` and `build_halwai_neighbour.py`.

`cast_character.py`, `cast_mpfb.py` and `cast_garments.py` are still in use: `cast_build.py` or its recipes call them.

## Status

**Finished on 25 December 2026: all 42 characters.** They cover every person in Chapter 1, the main cast, and the named guests of the later chapters. Each has a Blender file, a review sheet and a humanoid Unity prefab with the Hindi mouth shapes. Their clothes are tested with raised and bent arms and, for Betal and the Clerk, sitting. The [cast page](../Blender/Characters/CAST.md) lists them with their pictures.

**Use these characters in every video.** In each new chapter:

1. Look the person up on the cast page and use the prefab `Unity/Assets/Art/Characters/<Name>/<Name>.prefab`. Do not build the person again, and do not use the older models.
2. For a person in a crowd, use the crowd and support characters.
3. Only for a named person who is not on the cast page, add a recipe as described under [Adding a character](#adding-a-character), and then a row on the cast page.
4. If something looks wrong in a shot, fix the recipe or the builder, so that every later video gets the fix.
