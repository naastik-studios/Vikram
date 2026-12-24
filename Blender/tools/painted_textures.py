"""Hand-painted style textures for the MPFB cast, generated with numpy and Pillow (no downloads).

Every texture tiles. Patterns are drawn as a painter would block them in: flat base colour, broad
value variation, then thread, stitch or motif detail on top. Run with Blender's Python:

  <blender python> Blender/tools/painted_textures.py --out Unity/Assets/Art/Characters/Vikram/Textures --character Vikram

The Betal and Gopal sets are written by their body stage (build_betal_mpfb.py, build_gopal_mpfb.py).
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

RNG = np.random.default_rng(7)


# --------------------------------------------------------------------------- noise

def tile_noise(size, cells, rng=RNG, octaves=4, persistence=0.55):
    """Tileable value noise in [0, 1] built from periodic lattices."""
    h, w = size
    out = np.zeros((h, w), np.float64)
    amp, total = 1.0, 0.0
    for o in range(octaves):
        cy, cx = cells[0] * 2 ** o, cells[1] * 2 ** o
        lattice = rng.random((cy, cx))
        y = np.linspace(0, cy, h, endpoint=False)
        x = np.linspace(0, cx, w, endpoint=False)
        y0, x0 = np.floor(y).astype(int), np.floor(x).astype(int)
        fy, fx = y - y0, x - x0
        fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
        y1, x1 = (y0 + 1) % cy, (x0 + 1) % cx
        a = lattice[np.ix_(y0, x0)]
        b = lattice[np.ix_(y0, x1)]
        c = lattice[np.ix_(y1, x0)]
        d = lattice[np.ix_(y1, x1)]
        layer = (a * (1 - fx) + b * fx) * (1 - fy)[:, None] + (c * (1 - fx) + d * fx) * fy[:, None]
        out += layer * amp
        total += amp
        amp *= persistence
    return out / total


def to_image(rgb):
    return Image.fromarray(np.clip(rgb * 255, 0, 255).astype(np.uint8), "RGB")


def colour(hex_or_tuple):
    if isinstance(hex_or_tuple, str):
        h = hex_or_tuple.lstrip("#")
        return np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)])
    return np.array(hex_or_tuple, dtype=np.float64)


def weave(size, threads, rng=RNG, slub=0.5):
    """Plain weave with irregular (slub) yarns: returns warp/weft brightness in [0, 1]."""
    h, w = size
    y = np.arange(h)[:, None] / h * threads
    x = np.arange(w)[None, :] / w * threads
    warp_thick = 0.55 + slub * 0.35 * (tile_noise((1, w), (1, threads // 4), rng, 3)[0] - 0.5)
    weft_thick = 0.55 + slub * 0.35 * (tile_noise((h, 1), (threads // 4, 1), rng, 3)[:, 0] - 0.5)
    warp = np.abs(np.sin(np.pi * x)) ** (1.0 / np.maximum(warp_thick[None, :], 0.2))
    weft = np.abs(np.sin(np.pi * y)) ** (1.0 / np.maximum(weft_thick[:, None], 0.2))
    over = (np.floor(x) + np.floor(y)) % 2
    return np.where(over > 0, warp * 0.75 + weft * 0.25, weft * 0.75 + warp * 0.25)


# --------------------------------------------------------------------------- fabrics

def handloom(size, base, threads=160, fade=0.18, slub=0.6, seed=1):
    rng = np.random.default_rng(seed)
    w = weave(size, threads, rng, slub)
    broad = tile_noise(size, (3, 3), rng, 4)
    patches = tile_noise(size, (6, 6), rng, 3)
    yarn_tint = tile_noise(size, (threads // 2, 2), rng, 2)  # streaky warp colour variation
    b = colour(base)
    value = 0.78 + 0.32 * w + 0.22 * (broad - 0.5) + 0.12 * (yarn_tint - 0.5)
    rgb = b[None, None, :] * value[..., None]
    faded = np.clip((patches - 0.62) * 3, 0, 1)[..., None] * fade
    rgb = rgb * (1 - faded) + (b * 1.6 + 0.04)[None, None, :] * faded
    return to_image(rgb)


def turban_cotton(size=(1024, 1024), seed=3):
    """Teal-indigo with faint woven stripes running along the cloth (u axis)."""
    rng = np.random.default_rng(seed)
    img = np.asarray(handloom(size, "#1b2d36", threads=140, fade=0.22, seed=seed), np.float64) / 255
    v = np.arange(size[0])[:, None] / size[0]
    stripes = (np.sin(v * 2 * np.pi * 9) > 0.86).astype(float) * 0.18 + (np.sin(v * 2 * np.pi * 27) > 0.93) * 0.08
    img = img * (1 + stripes[..., None] * np.array([0.6, 0.9, 1.0]))
    img *= (0.92 + 0.16 * tile_noise(size, (2, 8), rng, 3))[..., None]
    return to_image(img)


def cream_cotton(size=(1024, 1024), seed=5):
    rng = np.random.default_rng(seed)
    img = np.asarray(handloom(size, "#cbbb98", threads=190, fade=0.0, slub=0.4, seed=seed), np.float64) / 255
    stain = tile_noise(size, (4, 4), rng, 5)
    tea = np.clip((stain - 0.55) * 2.2, 0, 1)[..., None]
    img = img * (1 - tea * 0.35) + colour("#8a6a42")[None, None, :] * tea * 0.35
    return to_image(img)


def brocade(size=(2048, 512), seed=9):
    """Long sash: ochre-gold ground, oxblood floral vine, oxblood selvedges. u across, v along the sash."""
    rng = np.random.default_rng(seed)
    h, w = size
    ground = np.asarray(handloom((h, w), "#9a6a2a", threads=120, fade=0.1, seed=seed), np.float64) / 255
    img = Image.fromarray(np.clip(ground * 255, 0, 255).astype(np.uint8))
    draw = ImageDraw.Draw(img)
    gold, gold_dark = (112, 38, 30), (70, 26, 20)  # motif colours (oxblood on ochre)
    border = int(w * 0.14)
    for x0 in (0, w - border):
        draw.rectangle([x0, 0, x0 + border, h], fill=(96, 34, 26))
        for y in range(0, h, 18):
            draw.polygon([(x0 + border * 0.2, y), (x0 + border * 0.5, y + 9), (x0 + border * 0.8, y), (x0 + border * 0.5, y - 9)], fill=(176, 128, 58))
        draw.line([(x0 + 3, 0), (x0 + 3, h)], fill=gold_dark, width=3)
        draw.line([(x0 + border - 3, 0), (x0 + border - 3, h)], fill=gold_dark, width=3)
    period = 256
    cx = w / 2
    for y0 in range(-period, h + period, period):
        # Meandering vine with leaves and a five-petal flower per repeat.
        pts = [(cx + (w * 0.18) * math.sin((y0 + t) / period * 2 * math.pi), y0 + t) for t in range(0, period + 1, 8)]
        draw.line(pts, fill=gold, width=7)
        for k in range(2):
            t = period * (0.25 + 0.5 * k)
            px = cx + (w * 0.18) * math.sin((y0 + t) / period * 2 * math.pi)
            side = 1 if k == 0 else -1
            leaf = [(px, y0 + t), (px + side * 60, y0 + t - 30), (px + side * 90, y0 + t + 5), (px + side * 40, y0 + t + 22)]
            draw.polygon(leaf, fill=gold)
            draw.line([leaf[0], leaf[2]], fill=gold_dark, width=3)
        fy = y0 + period * 0.5
        for p in range(5):
            a = p / 5 * 2 * math.pi
            fx, fyy = cx + math.cos(a) * 28, fy + math.sin(a) * 28
            draw.ellipse([fx - 22, fyy - 22, fx + 22, fyy + 22], fill=gold)
        draw.ellipse([cx - 14, fy - 14, cx + 14, fy + 14], fill=(190, 140, 64))
        for p in range(8):
            a = p / 8 * 2 * math.pi
            draw.ellipse([cx + math.cos(a) * 80 - 6, fy + period * 0.02 + math.sin(a) * 50 - 6,
                          cx + math.cos(a) * 80 + 6, fy + period * 0.02 + math.sin(a) * 50 + 6], fill=gold_dark)
    arr = np.asarray(img, np.float64) / 255
    wear = tile_noise((h, w), (16, 4), rng, 4)
    arr *= (0.82 + 0.3 * wear)[..., None]
    return to_image(arr)


def trim_stitch(size=(256, 1024), seed=11):
    """Bound edge: dark brown band with running gold stitches near both edges (v along the trim)."""
    rng = np.random.default_rng(seed)
    h, w = size
    base = np.asarray(handloom((h, w), "#3a2617", threads=90, seed=seed), np.float64) / 255
    img = Image.fromarray(np.clip(base * 255, 0, 255).astype(np.uint8))
    draw = ImageDraw.Draw(img)
    for x in (w * 0.18, w * 0.82):
        for y in range(0, h, 22):
            draw.line([(x, y), (x, y + 12)], fill=(190, 140, 70), width=5)
    return img


def leather_embroidered(size=(1024, 1024), seed=13):
    rng = np.random.default_rng(seed)
    n = tile_noise(size, (8, 8), rng, 5)
    grain = tile_noise(size, (64, 64), rng, 2)
    rgb = colour("#5a1c18")[None, None, :] * (0.75 + 0.4 * n + 0.15 * grain)[..., None]
    img = to_image(rgb)
    draw = ImageDraw.Draw(img)
    gold = (178, 128, 60)
    for cy in range(64, size[0], 192):
        for cx in range(64, size[1], 192):
            off = 96 if (cy // 192) % 2 else 0
            x = (cx + off) % size[1]
            for p in range(6):
                a = p / 6 * 2 * math.pi
                draw.ellipse([x + math.cos(a) * 26 - 14, cy + math.sin(a) * 26 - 14, x + math.cos(a) * 26 + 14, cy + math.sin(a) * 26 + 14], outline=gold, width=4)
            draw.ellipse([x - 9, cy - 9, x + 9, cy + 9], fill=gold)
    return img


def brass(size=(512, 512), seed=17):
    rng = np.random.default_rng(seed)
    dents = tile_noise(size, (24, 24), rng, 2)
    tarnish = tile_noise(size, (4, 4), rng, 4)
    rgb = colour("#a07a3c")[None, None, :] * (0.8 + 0.35 * dents)[..., None]
    dark = np.clip((tarnish - 0.55) * 2.5, 0, 1)[..., None]
    rgb = rgb * (1 - dark * 0.5) + colour("#3c3020")[None, None, :] * dark * 0.5
    return to_image(rgb)


def hair(size=(1024, 1024), seed=19):
    """Near-black hair with long strand streaks along v and warm brown highlights."""
    rng = np.random.default_rng(seed)
    streak = tile_noise(size, (2, 96), rng, 3)
    clump = tile_noise(size, (4, 12), rng, 4)
    value = 0.55 + 0.6 * streak + 0.25 * (clump - 0.5)
    rgb = colour("#16100c")[None, None, :] * value[..., None]
    hi = np.clip((streak - 0.72) * 3, 0, 1)[..., None]
    rgb = rgb + colour("#4a3424")[None, None, :] * hi * 0.6
    return to_image(rgb)


def paint_skin(src, dst, lift=1.12, warmth=(1.04, 1.0, 0.93), smooth=3):
    """Grade a MakeHuman skin diffuse toward the character's tone and soften photo noise into
    painted planes (median filter), keeping the original's warm/cool zones."""
    img = Image.open(src).convert("RGB").filter(ImageFilter.MedianFilter(smooth))
    arr = np.asarray(img, np.float64) / 255
    arr = np.clip(arr * lift * np.array(warmth)[None, None, :], 0, 1)
    lum = arr.mean(axis=2, keepdims=True)
    arr = np.clip(lum + (arr - lum) * 1.06, 0, 1)
    Image.fromarray((arr * 255).astype(np.uint8)).save(dst)
    return dst


def paint_eye(src, dst, iris_dark=(0.03, 0.017, 0.01), iris_light=(0.24, 0.135, 0.06)):
    """Recolour MakeHuman's orange-red iris to a deep warm brown (sclera untouched)."""
    rgba = np.asarray(Image.open(src).convert("RGBA"), np.float64) / 255
    arr, alpha = rgba[..., :3], rgba[..., 3:]
    mx, mn = arr.max(axis=2), arr.min(axis=2)
    sat = (mx - mn) / np.maximum(mx, 1e-6)
    iris = np.clip((sat - 0.25) / 0.2, 0, 1)[..., None]
    lum = (arr @ np.array([0.3, 0.55, 0.15]))[..., None]
    t = np.clip(lum / max(float(np.percentile(lum[iris[..., 0] > 0.5], 95)) if (iris > 0.5).any() else 1.0, 1e-3), 0, 1)
    brown = np.array(iris_dark)[None, None, :] * (1 - t) + np.array(iris_light)[None, None, :] * t
    out = np.concatenate([arr * (1 - iris) + brown * iris, alpha], axis=2)  # keep the cornea alpha
    Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8), "RGBA").save(dst)
    return dst


def stitched_trim(base, stitch, size=(256, 1024), seed=11):
    """Bound edge in `base` with running stitches in `stitch` near both edges (v along the trim)."""
    h, w = size
    arr = np.asarray(handloom((h, w), base, threads=90, seed=seed), np.float64) / 255
    img = Image.fromarray(np.clip(arr * 255, 0, 255).astype(np.uint8))
    draw = ImageDraw.Draw(img)
    for x in (w * 0.18, w * 0.82):
        for y in range(0, h, 22):
            draw.line([(x, y), (x, y + 12)], fill=stitch, width=5)
    return img


def bordered_cloth(base, border, size=(1024, 512), seed=21, stripes=((0.03, 0.05), (0.075, 0.085)), checks=0.0, threads=150):
    """Shoulder cloth / gamchha: handloom ground with woven border stripes along both long edges
    (u across the cloth, v along it) and an optional faint self-check."""
    rng = np.random.default_rng(seed)
    h, w = size
    arr = np.asarray(handloom((h, w), base, threads=threads, fade=0.15, seed=seed), np.float64) / 255
    u = (np.arange(w) + 0.5) / w
    edge = np.minimum(u, 1 - u)
    band = np.zeros(w)
    for lo, hi in stripes:
        band = np.maximum(band, ((edge >= lo) & (edge <= hi)).astype(float))
    stripe_col = colour(border)
    arr = arr * (1 - band[None, :, None]) + (stripe_col[None, None, :] * (0.85 + 0.3 * arr.mean(axis=2, keepdims=True))) * band[None, :, None]
    if checks:
        v = (np.arange(h) + 0.5) / h
        lines = ((np.sin(u * 2 * np.pi * 10) > 0.94)[None, :] | (np.sin(v * 2 * np.pi * 20) > 0.94)[:, None]).astype(float)
        arr *= (1 - checks * lines * (1 - band[None, :]))[..., None]
    arr *= (0.94 + 0.12 * tile_noise((h, w), (3, 6), rng, 3))[..., None]
    return to_image(arr)


def stained_cotton(base, stain, size=(1024, 1024), seed=5, amount=0.3, threshold=0.55, threads=190, slub=0.4):
    """Plain handloom cotton with soft irregular stains (tea, silt or turmeric)."""
    rng = np.random.default_rng(seed)
    img = np.asarray(handloom(size, base, threads=threads, fade=0.0, slub=slub, seed=seed), np.float64) / 255
    blot = tile_noise(size, (4, 4), rng, 5)
    mark = np.clip((blot - threshold) * 2.2, 0, 1)[..., None]
    img = img * (1 - mark * amount) + colour(stain)[None, None, :] * mark * amount
    return to_image(img)


def grey_hair(size=(1024, 1024), seed=29, grey=0.16):
    """Near-black hair with long strand streaks and a sprinkling of grey strands."""
    rng = np.random.default_rng(seed)
    streak = tile_noise(size, (2, 96), rng, 3)
    clump = tile_noise(size, (4, 12), rng, 4)
    value = 0.55 + 0.6 * streak + 0.25 * (clump - 0.5)
    rgb = colour("#17120f")[None, None, :] * value[..., None]
    strands = tile_noise(size, (1, 220), rng, 2)
    silver = np.clip((strands - (1 - grey)) * 6, 0, 1)[..., None]
    rgb = rgb * (1 - silver * 0.7) + colour("#8d8780")[None, None, :] * silver * 0.7
    return to_image(rgb)


TEXTURES = {
    "Vikram_Angarkha_Indigo": lambda: handloom((1024, 1024), "#1b2236", threads=170, fade=0.2, seed=1),
    "Vikram_Turban": turban_cotton,
    "Vikram_Dhoti_Cream": cream_cotton,
    "Vikram_Sash_Brocade": brocade,
    "Vikram_Trim_Stitch": trim_stitch,
    "Vikram_Jutti_Leather": leather_embroidered,
    "Vikram_Brass": brass,
    "Vikram_Hair": hair,
    # Shyam Munshi (Betal): a former clerk's worn grey angarkha, off-white dhoti and shoulder cloth.
    "Betal_Angarkha_Grey": lambda: handloom((1024, 1024), "#67635c", threads=160, fade=0.28, slub=0.7, seed=31),
    "Betal_Trim": lambda: stitched_trim("#3a3732", (196, 188, 170), seed=33),
    "Betal_Dhoti": lambda: stained_cotton("#d3cab4", "#8e7650", seed=35, amount=0.22),
    "Betal_Shawl": lambda: bordered_cloth("#e2dccd", "#4b5560", seed=37, stripes=((0.02, 0.035), (0.05, 0.056))),
    "Betal_Linen": lambda: stained_cotton("#cdc3aa", "#c99a2e", seed=39, amount=0.45, threshold=0.5, threads=120, slub=0.8),
    "Betal_Hair": grey_hair,
    # Gopal the boatman: sun-faded teal kurta, khaki pyjama, ochre gamchha, turquoise headband.
    "Gopal_Kurta_Teal": lambda: handloom((1024, 1024), "#2c6a66", threads=150, fade=0.32, slub=0.6, seed=41),
    "Gopal_Trim": lambda: stitched_trim("#8fb2a8", (52, 86, 82), seed=43),
    "Gopal_Pyjama": lambda: stained_cotton("#a49377", "#6b5a43", seed=45, amount=0.25, threads=140, slub=0.7),
    "Gopal_Gamchha": lambda: bordered_cloth("#b8692c", "#e4d3b0", seed=47, stripes=((0.025, 0.05), (0.07, 0.08)), checks=0.12),
    "Gopal_Headband": lambda: handloom((512, 512), "#2f9a92", threads=110, fade=0.2, seed=49),
    "Gopal_Waist": lambda: bordered_cloth("#6a4a30", "#3a281a", size=(512, 512), seed=51, stripes=((0.1, 0.16),), threads=110),
    "Gopal_Hair": lambda: hair(seed=53),
    "Gopal_Brass": lambda: brass(seed=55),
}


def generate(out: Path, names=None, prefix=None):
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for name, fn in TEXTURES.items():
        if names and name not in names:
            continue
        if prefix and not name.startswith(prefix):
            continue
        path = out / f"{name}.png"
        fn().save(path)
        written.append(path)
    return written


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--character", default="Vikram", help="texture set to write (name prefix)")
    args = parser.parse_args()
    for p in generate(args.out, prefix=args.character + "_"):
        print(p)
