"""Age lines for the cast: forehead, frown, crow's feet, eye bags, smile folds, mouth corners and neck rings, painted in
skin space from the measured face. Adds to the pore normal map and darkens the creases, so any MakeHuman face can be 30 or 80.

`AGE_LINES` in a recipe sets the amount: 0 none, 0.4 a weathered man of forty, 0.7 sixty, 1.0 eighty.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

import painted_textures as paint


def position_map(B, mask, size):
    """World position of every texel of the faces whose vertices are all in `mask`: (size, size, 3), NaN outside."""
    out = np.full((size, size, 3), np.nan, np.float32)
    uv = B.obj.data.uv_layers.active.data
    world = B.world
    for poly in B.obj.data.polygons:
        ids = list(poly.vertices)
        if not all(mask[i] for i in ids):
            continue
        px = np.array([[uv[k].uv[0] * size, (1 - uv[k].uv[1]) * size] for k in poly.loop_indices])
        for a, b, c in ((0, k, k + 1) for k in range(1, len(ids) - 1)):
            t = px[[a, b, c]]
            lo = np.maximum(np.floor(t.min(axis=0)).astype(int) - 1, 0)
            hi = np.minimum(np.ceil(t.max(axis=0)).astype(int) + 2, size)
            if (hi <= lo).any():
                continue
            x, y = np.meshgrid(np.arange(lo[0], hi[0]) + 0.5, np.arange(lo[1], hi[1]) + 0.5)
            d = (t[1, 1] - t[2, 1]) * (t[0, 0] - t[2, 0]) + (t[2, 0] - t[1, 0]) * (t[0, 1] - t[2, 1])
            if abs(d) < 1e-9:
                continue
            u = ((t[1, 1] - t[2, 1]) * (x - t[2, 0]) + (t[2, 0] - t[1, 0]) * (y - t[2, 1])) / d
            v = ((t[2, 1] - t[0, 1]) * (x - t[2, 0]) + (t[0, 0] - t[2, 0]) * (y - t[2, 1])) / d
            w = 1 - u - v
            inside = (u > -0.02) & (v > -0.02) & (w > -0.02)
            p = u[..., None] * world[ids[a]] + v[..., None] * world[ids[b]] + w[..., None] * world[ids[c]]
            out[lo[1]:hi[1], lo[0]:hi[0]][inside] = p[inside]
    return out


def groove(dist, width):
    return np.exp(-(dist / width) ** 2)


def curve_distance(x, z, pts):
    """Distance to a polyline in the front view, and the position along it (0..1)."""
    best, along = np.full(x.shape, 9.0), np.zeros(x.shape)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    run = np.concatenate([[0], np.cumsum(seg)])
    for k in range(len(pts) - 1):
        d = pts[k + 1] - pts[k]
        t = np.clip(((x - pts[k, 0]) * d[0] + (z - pts[k, 1]) * d[1]) / (d @ d), 0, 1)
        r = np.hypot(x - pts[k, 0] - t * d[0], z - pts[k, 1] - t * d[1])
        near = r < best
        best = np.where(near, r, best)
        along = np.where(near, (run[k] + t * seg[k]) / run[-1], along)
    return best, along


def bend(a, b, c, n=16):
    t = np.linspace(0, 1, n)[:, None]
    a, b, c = (np.asarray(p, np.float64) for p in (a, b, c))
    return (1 - t) ** 2 * a + 2 * t * (1 - t) * b + t ** 2 * c


def eye_measure(B):
    """Centre x, centre z, radius and front y of his left eye."""
    eyes = next(o for k, o in B.parts.items() if "eyes" in k or "high-poly" in o.name)
    e = np.array([eyes.matrix_world @ v.co for v in eyes.data.vertices])
    e = e[e[:, 0] > 0]
    return (e[:, 0].min() + e[:, 0].max()) / 2, (e[:, 2].min() + e[:, 2].max()) / 2, np.ptp(e[:, 0]) / 2, e[:, 1].min()


def creases(B, L, H, pos, amount, seed):
    """Depth of the lines in metres on the texel grid."""
    rng = np.random.default_rng(seed)
    x, y, z = (np.nan_to_num(pos[..., k], nan=9.0).astype(np.float64) for k in range(3))
    ax = np.abs(x)
    size = x.shape
    rough = paint.tile_noise(size, (90, 90), rng, 3)
    drift = paint.tile_noise(size, (22, 22), rng, 3) - 0.5
    face = y < H.centre[1] + 0.01
    depth = np.zeros(size)
    ex, ez, er, ey = eye_measure(B)
    brow, mouth, half = float(L["brow_top"]), H.mouth, H.lip_half

    # Forehead: long waves that break up and fade towards the temples.
    for k in range(5):
        level = brow + 0.010 + k * 0.0092 + 0.0022 * np.cos(ax * 95 + k * 0.7) + drift * 0.0035 + rng.uniform(-0.001, 0.001)
        reach = np.clip((0.050 - 0.003 * k - ax) / 0.018, 0, 1)
        depth += groove(z - level, 0.00105) * reach * face * (0.35 + 1.1 * np.clip(rough - 0.15, 0, 0.8)) * 0.00042 * (1 - 0.12 * k)
    # Frown between the brows.
    for off, tall, amp in ((0.0065, 0.018, 0.00036), (0.0115, 0.012, 0.00018)):
        d = ax - off - (z - brow) * 0.10 - drift * 0.001
        depth += groove(d, 0.0011) * np.clip(1 - np.abs(z - brow + 0.002) / tall, 0, 1) * face * amp
    # Crow's feet: a fan behind the outer corner of the eye.
    behind = np.hypot(ax - (ex + er * 0.95), np.maximum(y - ey - 0.008, 0)) * np.where(ax > ex + er * 0.8, 1, 9)
    for ang in (-0.62, -0.30, 0.0, 0.32, 0.66):
        d = z - (ez + 0.001 + behind * ang + 14 * ang * np.minimum(behind, 0.04) ** 2) - drift * 0.002
        depth += groove(d, 0.0008) * np.clip((behind - 0.003) / 0.004, 0, 1) * np.clip((0.031 - behind) / 0.016, 0, 1) * 0.00032 * (0.5 + rough)
    # Under the eyes: the edge of the bag and finer lines above it.
    below = (ax > ex - er * 1.3) & (ax < ex + er * 1.35) & face
    for rx, rz, amp, wide in ((1.18, 1.02, 0.00022, 0.0009), (1.35, 1.38, 0.00040, 0.0016), (1.28, 1.2, 0.00016, 0.0008)):
        ring = np.hypot((ax - ex) / rx, (z - ez) / rz) - er
        depth += groove(ring - drift * 0.0015, wide) * below * amp * np.clip((ez - 0.002 - z) / 0.006, 0, 1)
    # Smile folds, from beside the nose round the mouth, and the lines falling from its corners.
    nose_z = mouth[2] + 0.024
    d, s = curve_distance(ax, z, bend((0.0175, nose_z), (half + 0.008, mouth[2] + 0.014), (half + 0.011, mouth[2] - 0.010)))
    depth += groove(d - drift * 0.001, 0.0019) * np.clip(np.minimum(s / 0.12, (1 - s) / 0.35), 0, 1) * face * 0.00075
    d, s = curve_distance(ax, z, bend((half + 0.002, mouth[2] - 0.003), (half + 0.006, mouth[2] - 0.012), (half + 0.004, mouth[2] - 0.026)))
    depth += groove(d, 0.0014) * np.clip(np.minimum(s / 0.15, (1 - s) / 0.4), 0, 1) * face * 0.00045
    # Old faces: lines down the cheek and above the upper lip.
    old = float(np.clip((amount - 0.55) / 0.4, 0, 1))
    if old > 0:
        for k in range(4):
            line = bend((half + 0.017 + 0.007 * k, mouth[2] + 0.016 - 0.002 * k), (half + 0.022 + 0.008 * k, mouth[2]), (half + 0.018 + 0.008 * k, mouth[2] - 0.022))
            d, s = curve_distance(ax, z, line)
            depth += groove(d - drift * 0.003, 0.0012) * np.clip(np.minimum(s, 1 - s) / 0.3, 0, 1) * face * 0.00034 * old * (0.4 + rough)
        for k in range(-5, 6):
            d = x - mouth[0] - k * 0.0036 - drift * 0.001
            depth += groove(d, 0.0006) * np.clip(1 - np.abs(z - mouth[2] - 0.010) / 0.006, 0, 1) * face * 0.0002 * old
    # Rings of the neck.
    neck = float(L["neck_base_z"])
    for level in (neck + 0.030, neck + 0.050, neck + 0.066):
        lv = level - 0.012 * np.clip(ax / 0.05, 0, 1) ** 2 + drift * 0.006
        depth += groove(z - lv, 0.0015) * np.clip((0.055 - ax) / 0.02, 0, 1) * (y < H.centre[1] + 0.02) * (z < mouth[2] - 0.045) * 0.00036 * (0.6 + 0.6 * rough)
    # Dry, crossed fine lines.
    fine = np.abs(paint.tile_noise(size, (210, 120), rng, 2) - 0.5) + np.abs(paint.tile_noise(size, (120, 210), rng, 2) - 0.5)
    depth += np.clip(0.16 - fine, 0, 1) * 0.00055 * (0.3 + 0.7 * old)
    return np.where(np.isfinite(pos[..., 0]), depth, 0) * amount


def spots(B, H, pos, amount, seed):
    """Age spots and moles on the cheeks and temples (0..1)."""
    rng = np.random.default_rng(seed + 9)
    out = np.zeros(pos.shape[:2])
    ids = np.flatnonzero(B.visible & (B.weights("Head") > 0.6) & (B.world[:, 1] < H.centre[1] + 0.02) & (B.world[:, 2] < H.top - 0.05)
                         & (np.abs(B.world[:, 0]) > 0.022))
    here = np.nan_to_num(pos, nan=9.0)
    for p in B.world[rng.choice(ids, int(22 * amount))]:
        r = rng.uniform(0.0007, 0.0019)
        out = np.maximum(out, np.clip(1.4 - np.linalg.norm(here - p, axis=2) / r, 0, 1) * rng.uniform(0.2, 0.7))
    return out


def age(B, L, H, work, name, amount, seed=5):
    """Write the aged skin colour and normal map and point the body at them. The untouched maps stay in `work`."""
    size = 2048
    base, normal = Path(B.obj["skin_base"]), Path(B.obj["skin_normal"])
    clean = work / f"{name}_SkinPores_N.png"
    if not clean.is_file() or clean.stat().st_mtime < base.stat().st_mtime:  # a new body brings its own pores
        clean.write_bytes(normal.read_bytes())
    pos = position_map(B, B.visible & ((B.weights("Head") > 0.02) | (B.weights("Neck") > 0.1)), size)
    depth = creases(B, L, H, pos, amount, seed)
    inside = np.isfinite(pos[..., 0])
    step = np.linalg.norm(np.diff(pos, axis=1), axis=2)
    px_per_m = 1 / float(np.nanmedian(step[(step > 1e-6) & (step < 0.002)]))
    n = np.asarray(Image.open(clean).convert("RGB"), np.float64) / 255 * 2 - 1
    slope = n[..., :2] / np.maximum(n[..., 2:], 0.2)
    slope[..., 0] += np.gradient(depth, axis=1) * px_per_m * inside
    slope[..., 1] -= np.gradient(depth, axis=0) * px_per_m * inside
    m = np.dstack([slope, np.ones(depth.shape)])
    m /= np.linalg.norm(m, axis=2, keepdims=True)
    Image.fromarray(((m * 0.5 + 0.5) * 255).round().astype(np.uint8), "RGB").save(normal)

    rgb = np.asarray(Image.open(base).convert("RGB"), np.float64) / 255
    dark = np.clip(depth / 0.0006, 0, 1)
    soft = np.asarray(Image.fromarray((dark * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2.2)), np.float64) / 255
    k = np.clip(0.45 * soft + 0.2 * dark, 0, 0.6)[..., None]
    rgb = rgb * (1 - k * np.array([0.72, 0.95, 1.0]))
    if amount > 0.45:
        rgb = rgb * (1 - spots(B, H, pos, amount, seed)[..., None] * np.array([0.35, 0.5, 0.55]))
    aged = work / f"{name}_SkinAged.png"
    Image.fromarray((np.clip(rgb, 0, 1) * 255).round().astype(np.uint8), "RGB").save(aged)
    B.obj["skin_base"] = str(aged)
    print("[age]", name, "amount", round(amount, 2), "texels per metre", round(px_per_m), "deepest line", round(float(depth.max()) * 1000, 2), "mm", flush=True)
