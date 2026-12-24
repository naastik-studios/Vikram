"""Convert Poly Haven ARM maps (R = AO, G = roughness, B = metal) into URP Lit mask maps.

The output <id>_mask_2k.png stores metal in R, AO in G and smoothness (1 - roughness) in A, so one
texture serves as URP Lit's _MetallicGlossMap (reads R and A) and _OcclusionMap (reads G).

  <blender python> Production/tools/polyhaven_to_urp.py
"""

from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "Unity" / "Assets" / "Art" / "Shared" / "Textures" / "PolyHaven"


def main():
    count = 0
    for arm in sorted(FOLDER.glob("*/*_arm_2k.jpg")):
        out = arm.with_name(arm.name.replace("_arm_2k.jpg", "_mask_2k.png"))
        if out.exists() and out.stat().st_mtime > arm.stat().st_mtime:
            continue
        a = np.asarray(Image.open(arm).convert("RGB"))
        mask = np.zeros(a.shape[:2] + (4,), np.uint8)
        mask[..., 0] = a[..., 2]
        mask[..., 1] = a[..., 0]
        mask[..., 3] = 255 - a[..., 1]
        Image.fromarray(mask, "RGBA").save(out, optimize=True)
        count += 1
    print(f"converted {count} mask maps in {FOLDER}")


if __name__ == "__main__":
    main()
