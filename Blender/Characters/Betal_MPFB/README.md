# श्याम मुंशी उर्फ़ बेताल (MPFB rebuild)

This is the production Betal for Unity. He is built on an MPFB 2 (MakeHuman, CC0) body with the `mixamo_unity` 64-bone rig, the same pipeline as [Vikram](../Vikram_MPFB/README.md). His design follows the approved [Betal asset](../Betal/README.md). He is a former royal clerk of about 45, stands 1.75 m and faces negative Y.

**Face and groom**
- a long, gaunt face with hollow cheeks and a long, thin nose
- deep-set, tired eyes
- a thin moustache split at the lip
- a few days of stubble
- near-black hair with some grey, combed back from a side parting

**Costume**
- a worn grey angarkha to the knee, with a stand collar, cuffs and a diagonal closure with cotton ties
- an off-white handwoven dhoti that ends above the ankles, higher on the right
- a white cotton cloth over the right shoulder
- bare feet

![Review sheet](../../Previews/Betal_MPFB_Review.png)

## Ankle states

The story needs his right ankle in three states:
- **neutral:** no swelling and no wrap
- **swollen:** shown in the banyan scene
- **wrapped:** in a linen bandage, tied at the root in the last scene

| State | Blender | Unity |
| --- | --- | --- |
| Swelling | Shape key `STATE_RightAnkleSwelling` on `Betal.body` | Blend shape `STATE_RightAnkleSwelling` on `Betal_Body` (0 to 100) |
| Bandage | `Betal.ankle_wrap` and its knot, hidden in renders by default | `Betal_ankle_wrap` and `Betal_ankle_wrap_knot`, switched off in the prefab |

For the wrapped state, set the swelling to full and switch the bandage on. The bandage is shaped around the swollen ankle and has a turmeric stain painted into its linen.

![Ankle states](../../Previews/Betal_MPFB_Ankle_States.png)

## Files

| Asset | Use |
| --- | --- |
| `Betal_MPFB_Body.blend` | Shaped body, rig, eyes, brows, lashes, teeth and tongue, with the 34 face units. No costume. |
| `Betal_MPFB.blend` | Dressed character: costume, hair, moustache, mouth cavity, the 13 Hindi visemes and the ankle states |
| [Betal.fbx](../../../Unity/Assets/Art/Characters/Betal/Betal.fbx) | Unity export: 64 bones, face units `FX_*`, visemes `VIS_*`, the ankle state, covered skin removed |
| [Betal_Materials.json](../../../Unity/Assets/Art/Characters/Betal/Betal_Materials.json) | Material manifest for the Unity importer, including the pieces hidden by default |
| [Review sheet](../../Previews/Betal_MPFB_Review.png), [close-ups](../../Previews/Betal_MPFB_Details.png) and [ankle states](../../Previews/Betal_MPFB_Ankle_States.png) | Blender EEVEE review renders |
| [Unity review](../../Previews/Betal_MPFB_Unity.png) | The imported prefab rendered in URP |

## How it is built

The recipe `CAST["Betal"]` is in [cast_recipes_men.py](../../tools/cast_recipes_men.py) and is built by [cast_build.py](../../tools/cast_build.py), like every human in the series. [HUMAN_MODELS.md](../../../Production/HUMAN_MODELS.md) explains the method, the recipe settings and the commands for building, exporting and importing into Unity. Use `--who Betal`.

- The face is shaped from points marked on the reference picture (`Betal_Face.json`), and the skin detail comes from the same picture.
- The hair, brows and moustache are strand cards. The moustache is grown hair by hair inside the outline marked on the reference.
- The clothes are cut from patterns, sewn and settled by cloth simulation in the standing pose.
- The face units and the 13 Hindi visemes also move the moustache and the beard.

## Still open

- The four story poses from the older asset (on the branch, on Vikram's back, opening the bundle, tying the ankle) are not yet posed on this rig.
