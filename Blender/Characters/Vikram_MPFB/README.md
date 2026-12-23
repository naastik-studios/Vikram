# Vikram (MPFB rebuild)

This is the production Vikram for Unity. It is built on an MPFB 2 (MakeHuman, CC0) body with the `mixamo_unity` 64-bone rig, and dressed by script to match [the concept](../Vikram/Vikram_Concept.png):
- dark indigo angarkha with a stitched wrap and ties
- ochre-and-oxblood brocade sash
- brass belt
- loose cream dhoti
- embroidered juttis
- slate-teal turban with a bronze medallion
- short beard, sideburns and hair under the turban
- curled moustache

He faces negative Y and stands 1.84 m.

![Unity review](../../Previews/Vikram_MPFB_Unity.png)

| Asset | Use |
| --- | --- |
| [Vikram_MPFB_Body.blend](Vikram_MPFB_Body.blend) | Shaped body, rig, eyes, brows, lashes, teeth and tongue, with the 34 face units. No costume. |
| [Vikram_MPFB.blend](Vikram_MPFB.blend) | Dressed character for review: costume, turban, groom, mouth cavity and the 13 Hindi visemes |
| [Vikram.fbx](../../../Unity/Assets/Art/Characters/Vikram/Vikram.fbx) | Unity export: 64 bones, face units `FX_*`, visemes `VIS_*`, covered skin removed |
| [Vikram_Materials.json](../../../Unity/Assets/Art/Characters/Vikram/Vikram_Materials.json) | Material manifest the Unity importer turns into URP Lit materials |
| [Review sheet](../../Previews/Vikram_MPFB_Review.png) and [close-ups](../../Previews/Vikram_MPFB_Details.png) | Blender EEVEE review renders |
| [Unity review](../../Previews/Vikram_MPFB_Unity.png) | The imported prefab rendered in URP |

## How it is built

The recipe `CAST["Vikram"]` is in [cast_recipes.py](../../tools/cast_recipes.py) and is built by [cast_build.py](../../tools/cast_build.py), like every human in the series. [HUMAN_MODELS.md](../../../Production/HUMAN_MODELS.md) explains the method, the recipe settings and the commands for building, exporting and importing into Unity. Use `--who Vikram`.

- The face is shaped from points marked on the reference picture (`Vikram_Face.json`), and the skin detail comes from the same picture.
- The hair, brows and moustache are strand cards. The moustache is grown hair by hair inside the outline marked on the reference.
- The clothes are cut from patterns, sewn and settled by cloth simulation in the standing pose.
- The face units and the 13 Hindi visemes also move the moustache and the beard.
