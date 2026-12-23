# गोपाल, नाविक (MPFB rebuild)

This is the production Gopal for Unity. He is built on an MPFB 2 (MakeHuman, CC0) body with the `mixamo_unity` 64-bone rig, the same pipeline as [Vikram](../Vikram_MPFB/README.md). His design follows the approved [Gopal asset](../Gopal/README.md). He is a boatman in his mid-thirties, stands 1.78 m and faces negative Y.

**Face and build**
- a rower's shoulders and forearms
- broad cheekbones and jaw
- a thin moustache in two parts
- near-black hair swept back under a turquoise cloth headband
- a small brass hoop in the right ear

**Costume**
- a sun-faded teal kurta with short sleeves, a V neck, bound edges, a placket and three toggles
- a loose khaki pyjama to mid-calf with turned hems
- a brown cotton waist wrap knotted at his left hip
- an ochre gamchha over the left shoulder
- bare feet with dry river silt on them

![Review sheet](../../Previews/Gopal_MPFB_Review.png)

## Files

| Asset | Use |
| --- | --- |
| `Gopal_MPFB_Body.blend` | Shaped body, rig, eyes, brows, lashes, teeth and tongue, with the 34 face units. No costume. |
| `Gopal_MPFB.blend` | Dressed character: costume, hair, headband, earring, moustache, mouth cavity and the 13 Hindi visemes |
| [Gopal.fbx](../../../Unity/Assets/Art/Characters/Gopal/Gopal.fbx) | Unity export: 64 bones, face units `FX_*`, visemes `VIS_*`, covered skin removed |
| [Gopal_Materials.json](../../../Unity/Assets/Art/Characters/Gopal/Gopal_Materials.json) | Material manifest for the Unity importer |
| [Review sheet](../../Previews/Gopal_MPFB_Review.png) and [close-ups](../../Previews/Gopal_MPFB_Details.png) | Blender EEVEE review renders |
| [Unity review](../../Previews/Gopal_MPFB_Unity.png) | The imported prefab rendered in URP |

## How it is built

The recipe `CAST["Gopal"]` is in [cast_recipes_men.py](../../tools/cast_recipes_men.py) and is built by [cast_build.py](../../tools/cast_build.py), like every human in the series. [HUMAN_MODELS.md](../../../Production/HUMAN_MODELS.md) explains the method, the recipe settings and the commands for building, exporting and importing into Unity. Use `--who Gopal`.

- The face is shaped from points marked on the reference picture (`Gopal_Face.json`), and the skin detail comes from the same picture.
- The hair, brows and moustache are strand cards. The moustache is grown hair by hair inside the outline marked on the reference.
- The clothes are cut from patterns, sewn and settled by cloth simulation in the standing pose.
- The face units and the 13 Hindi visemes also move the moustache and the beard.

## Still open

- The older asset's poses (at the oar, the oblique testimony, reaching toward his niece) are not yet posed on this rig.
