"""Vikram on the MPFB base: shaped body and face, painted costume, groom, Hindi visemes, Unity export.

Design source: Blender/Characters/Vikram/Vikram_Concept.png (late-30s Raja, lean and upright, long
face, deep-set eyes, trimmed beard with an upturned moustache, curly hair under a large wrapped
teal-indigo turban with a bronze medallion, layered indigo angarkha, gold-brocade sash over the
left shoulder, brass belt medallion, cream dhoti trousers, embroidered oxblood juttis).

The costume recipe is in vikram_mpfb_dress.py; the stages are shared with the rest of the cast
(cast_character.py). Each stage loads the previous stage's file:
  blender --background --factory-startup --python-exit-code 1 --python Blender/tools/build_vikram_mpfb.py -- --stage body
  blender --background --factory-startup --python-exit-code 1 --python Blender/tools/build_vikram_mpfb.py -- --stage dress
  python Production/tools/gpu_lock.py --owner vikram -- blender --background --factory-startup --python-exit-code 1 --python Blender/tools/build_vikram_mpfb.py -- --stage render
  blender --background --factory-startup --python-exit-code 1 --python Blender/tools/build_vikram_mpfb.py -- --stage export
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cast_mpfb as cast  # noqa: E402

ROOT = cast.ROOT
NAME = "Vikram"
OUT_DIR = ROOT / "Blender" / "Characters" / "Vikram_MPFB"
BODY_BLEND = OUT_DIR / "Vikram_MPFB_Body.blend"
FULL_BLEND = OUT_DIR / "Vikram_MPFB.blend"
TEXTURES = ROOT / "Unity" / "Assets" / "Art" / "Characters" / "Vikram" / "Textures"
PREVIEWS = ROOT / "Blender" / "Previews"

MACROS = {
    "gender": 1.0, "age": 0.615, "muscle": 0.68, "weight": 0.42, "proportions": 0.8, "height": 0.6,
    "cupsize": 0.5, "firmness": 0.5, "race": {"caucasian": 0.55, "african": 0.25, "asian": 0.2},
}

# Face and body sculpt from MakeHuman's CC0 targets, tuned against the concept sheet.
TARGETS = {
    "head-oval": 0.55, "head-scale-vert-incr": 0.14, "head-scale-horiz-decr": 0.06,
    "l-cheek-bones-incr": 0.45, "r-cheek-bones-incr": 0.42, "l-cheek-volume-decr": 0.35, "r-cheek-volume-decr": 0.35,
    "l-cheek-inner-decr": 0.2, "r-cheek-inner-decr": 0.2,
    "chin-prominent-incr": 0.22, "chin-width-decr": 0.08, "chin-height-incr": 0.15, "chin-bones-incr": 0.45,
    "nose-hump-incr": 0.32, "nose-scale-vert-incr": 0.22, "nose-point-width-decr": 0.22, "nose-width2-decr": 0.12,
    "nose-trans-forward": 0.1, "nose-point-down": 0.12,
    "l-eye-eyefold-down": 0.35, "r-eye-eyefold-down": 0.32, "l-eye-height2-decr": 0.15, "r-eye-height2-decr": 0.15,
    "l-eye-push1-in": 0.25, "r-eye-push1-in": 0.25, "l-eye-bag-incr": 0.15, "r-eye-bag-incr": 0.12,
    "eyebrows-trans-down": 0.3, "eyebrows-angle-down": 0.18, "eyebrows-trans-forward": 0.3,
    "mouth-upperlip-volume-decr": 0.12, "mouth-lowerlip-volume-incr": 0.15, "mouth-scale-horiz-incr": 0.06,
    "neck-scale-horiz-incr": 0.15,
    "torso-vshape-incr": 0.35, "measure-shoulder-dist-incr": 0.15, "measure-waist-circ-decr": 0.15,
    "l-ear-scale-decr": 0.1, "r-ear-scale-decr": 0.1,
}
EYEBROW = "eyebrow009"
SKIN = "middleage_african_male/middleage_african_male.mhmat"
SKIN_TINT = {"painted_skin": TEXTURES / "Vikram_Skin.png",
             "painted_eye": TEXTURES / "Vikram_Eye.png",
             "grade": {"lift": 1.06, "warmth": (1.0, 0.99, 0.95), "smooth": 3}}
HEIGHT = 1.84
SKIN_TUNE = {"roughness": 0.66, "sss": 0.08, "specular": 0.3}
BROWS = ((0.022, 0.016, 0.012), 0.5)
LASHES = ((0.012, 0.009, 0.008), 1.4)
EXPORT_BROWS = ((0.085, 0.062, 0.05), 0.5)
EXPORT_LASHES = ((0.05, 0.038, 0.032), 1.4)


def dress(B, L):
    import vikram_mpfb_dress  # pylint: disable=import-outside-toplevel
    return vikram_mpfb_dress.dress(B, L)


if __name__ == "__main__":
    import cast_character  # pylint: disable=import-outside-toplevel
    cast_character.main(sys.modules[__name__])
