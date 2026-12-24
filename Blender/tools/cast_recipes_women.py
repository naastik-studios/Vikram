"""Recipes of the women and children: Neighbour, Mausi, Chunni (id Daughter), Binda and the bell boy.
See cast_recipes.py for the conventions; references: Blender/Characters/<Name>_MPFB/<Name>_Concept.jpg.
"""

from __future__ import annotations

import bpy
import numpy as np
from mathutils import Vector

import cast_cloth as cloth
import cast_garments as gar
import cast_hair as hair
import cast_pieces as piece
from cast_recipes import CAST, face_paint
from cast_recipes_men import both, macros
from cast_wardrobe import unit

# Only male MakeHuman skins are installed, so the women use the smoothest of them with finer pores.
SOFT = {"young_asian_male": 0.7, "young_african_male": 0.3}
SOFT_DARK = {"young_asian_male": 0.45, "young_african_male": 0.55}
AGED = {"young_asian_male": 0.4, "middleage_african_male": 0.6}


def woman_face(W, scalp, lips=("#9a4f49", 0.4), brow=0.4, ink="#17110f", extra=()):
    face_paint(W, None, 0.0, scalp, scalp_ink=ink, brow=brow, lips=lips, extra=extra, parted=True)


# --------------------------------------------------------------------------- sari and jewellery

def sari(W, base, paint=None, pallu_paint=None, hem_girth=2.0, pallu_width=0.72, back_z=None, detail="Handloom", roughness=0.88, fabric="cotton", tuck=None):
    """Draped sari: a skirt with its pleats bunched in front and the free end taken from the right hip across the
    chest, over the left shoulder and down the back. Returns (skirt, pallu)."""
    L = W.L
    waist = float(L["waist_z"]) - 0.03
    hem = float(L["ankle_z"]) - 0.035
    skirt = W.skirt("sari", base, paint, top_z=waist, hem_z=hem, top_girth=W.Me.girth(waist) * 1.25, hem_girth=hem_girth, pleats=22, extra=0.008,
                    front_pleats=True, fabric=fabric, detail=detail, roughness=roughness, frames=0, tuck=tuck, swags=0.012, flutes=0.004)
    sh = float(L["LeftShoulder"][2])
    back_z = float(L["hips"][2]) - 0.30 if back_z is None else back_z  # long enough for its weight to pull it straight
    x_top = 0.118
    low = waist - 0.022  # it comes out of the waist of the skirt all the way from the right side to the left of the middle
    trunk = W.B.world[W.B.visible & (np.abs(W.B.world[:, 2] - waist) < 0.015) & (W.B.weights("Hips", "Spine", "Spine1") > 0.5)]
    right, left = float(trunk[:, 0].min()) + 0.006, 0.065
    start, wide = (right + left) / 2, (left - right) / 2
    slim = pallu_width * 0.30 / 2

    def cast_ray(origin, direction):
        return gar.surface_point(W.bvhs, origin, direction, 0.012)[0]

    front, back, top = [], [], []
    for t in np.linspace(0, 1, 26):
        p = cast_ray((start + (x_top - start) * t ** 1.1, -1.0, low + (sh - 0.03 - low) * t), (0, 1, 0))
        if p is not None:
            front.append(p)
    for z in np.linspace(sh - 0.015, back_z, 28):
        p = cast_ray((x_top, 1.0, z), (0, -1, 0))
        if p is not None:
            back.append(np.array(p))
    run = back[0][1]
    for p in back:  # hangs straight down from the shoulder blade
        run = max(run, p[1])
        p[1] = run
    for y in np.linspace(front[-1][1], back[0][1], 9)[1:-1]:
        p = cast_ray((x_top, y, 2.4), (0, 0, -1))
        if p is not None:
            top.append(p)
    path = np.array(front + top + back)
    for _ in range(12):
        path[1:-1] = (path[:-2] + 2 * path[1:-1] + path[2:]) / 4
    d = unit(np.gradient(path, axis=0))
    rising = np.arange(len(path)) < len(front)
    across = np.stack([np.where(rising, d[:, 2], 1.0), np.zeros(len(path)), np.where(rising, -d[:, 0], 0.0)], 1)
    peak = path[:, 2].max()

    def pin(s, _u, v):
        return np.maximum.reduce([np.clip(1 - np.abs(v[:, 2] - peak) / 0.03, 0, 1) * 0.9, np.clip(1 - s / 0.03, 0, 1), (s < 0.45) * np.clip((waist - v[:, 2]) / 0.02, 0, 1)])
    turn_y = float(front[-1][1]) + 0.01

    def lay(p, u):  # wide along the waist, narrow on the shoulder, on the body from the beginning
        if p[2] > sh - 0.035 or p[1] > turn_y:
            return None
        t = float(np.clip((p[2] - low) / (sh - 0.03 - low), 0, 1))
        half = wide + (slim - wide) * t ** 0.8
        hits = [gar.surface_point(W.bvhs, (float(p[0] + 2 * half * k), -1.0, float(p[2])), (0, 1, 0), 0.008) for k in u]
        if any(h[0] is None or h[0][1] > p[1] + 0.16 for h in hits):
            return None
        points, away = np.array([h[0] for h in hits]), np.array([[0.7 * float(k), -1.0, 0.1] for k in u])
        for _ in range(3):
            points[1:-1, 1] = np.minimum(points[1:-1, 1], (points[:-2, 1] + points[2:, 1]) / 2)  # spans hollows
        return points, unit(away)
    pallu = W.strip("pallu", base, path, across, pallu_width, paint=pallu_paint or paint, gather=0.30, gather_ends=(0.40, 0.42), pleats=6, pin=pin, press=0.009,
                    fabric=fabric, detail=detail, roughness=roughness, frames=56, lift=0.003, lay=lay)
    tuck_in(W, waist)
    if W.id("blouse") in bpy.data.objects:
        W.tuck_under("blouse", "pallu", gap=0.008)  # nothing of it shows through on the shoulder
    return skirt, pallu


def tuck_in(W, waist, depth=0.005):
    """The start of the pallu goes under the waist of the skirt in front, so it rises out of it without a loose end."""
    over, obj = cloth.obj_bvh(bpy.data.objects[W.id("sari")]), bpy.data.objects[W.id("pallu")]
    co, hips, count = cloth.coords(obj), float(W.L["hips"][1]), 0
    for i in np.flatnonzero((co[:, 2] < waist + 0.004) & (co[:, 1] < hips + 0.02)):
        loc, normal, _, _ = over.find_nearest(Vector(co[i]), 0.06)
        if loc is not None:
            k = float(np.clip((waist + 0.004 - co[i, 2]) / 0.012, 0, 1))
            inside = np.array(loc - normal * depth)
            inside[2] = min(inside[2], co[i, 2])
            co[i], count = co[i] * (1 - k) + inside * k, count + 1
    obj.data.vertices.foreach_set("co", co.astype(np.float32).ravel())
    obj.data.update()
    print(f"[wardrobe] pallu: {count} points tucked into the waist")


def wrap_edge(S, curve, tint, motif_tint, width=0.034, inset=0.012):
    """Edge of the outer round of a sari crossing the skirt: border, running stitch and the shadow it throws.
    curve: (share of the way round from the back over his right, height above the hem) points."""
    us, zs = np.array(curve, np.float64).T
    line = np.interp(S.x[0] / S.size_m[0], us, zs)
    slope = np.gradient(line, S.x[0])
    d = (S.z - line[None]) / np.sqrt(1 + np.minimum(slope, 6) ** 2)[None]
    px = S.px[1]
    band = np.clip((d - inset) * px, 0, 1) * np.clip((inset + width - d) * px, 0, 1)
    S.blend(band, tint, 1.0, 0.0003)
    along = np.concatenate([[0], np.cumsum(np.hypot(np.diff(S.x[0]), np.diff(line)))])
    S.motif("geo", motif_tint, band, x=(d - inset) / width * 0.05, y=np.broadcast_to(along, S.x.shape), span=(0.02, 0.016))
    S.stitches(d, np.broadcast_to(along, S.x.shape), inset + width + 0.012, tint)
    S.h = S.h + 0.0014 * np.clip(d / 0.002 + 0.5, 0, 1)
    S.shade(np.clip(1 + d / 0.018, 0, 1) * (d < 0), 0.42)


def nose_ring(W, mat, side=-1, radius=0.0052):
    """Small ring through one nostril."""
    w = W.B.world
    tip = w[W.B.visible & (np.abs(w[:, 0]) < 0.004) & (w[:, 2] > W.H.mouth[2]) & (w[:, 2] < W.L["brow_bottom"])]
    tip = tip[np.argmin(tip[:, 1])]
    p, _ = gar.surface_point([W.B.bvh], (side * 0.2, tip[1] + 0.017, tip[2] - 0.004), (-side, 0, 0), 0.0004)
    t = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    c = p + np.array([side * 0.0006, -0.001, -radius * 0.75])
    ring = c + np.stack([0.0008 * np.sin(t) * side, np.cos(t) * radius, np.sin(t) * radius], 1)
    W.tube("nosering", ring, 0.00055, mat, closed=True, bone="Head", segments=6)


# --------------------------------------------------------------------------- Neighbour

def dress_neighbour(W):
    L, B = W.L, W.B
    waist = L["waist_z"]

    def ghagra(S, _g):
        S.motif("phool", "#7d5c30", 1.0, span=(0.135, 0.135), opacity=0.85)
        S.edges(0.0, None, sides="b", stitch="#8f8468", at=(0.022,))
    W.skirt("ghagra", "#2d3350", ghagra, top_z=waist - 0.015, hem_z=L["ankle_z"] + 0.055, top_girth=1.12, hem_girth=2.05, pleats=24, extra=0.008, frames=60, flutes=0.010)

    def blouse(P, g):
        piece.seams("#1f3a2f", hem=(0.012,), cuff=(), dust=0)(P, g)
        for label in ("cuff", "neck", "hem"):
            P.edge(label, 0.0, None, "#7d8a72", at=(0.012,))
    W.upper("blouse", "#2f5040", blouse, length_z=waist - 0.012, sleeve=0.48, ease=0.035, sleeve_ease=0.035, cuff_ease=0.03, neck="round", neck_depth=0.125,
            neck_half=0.098)

    silver = W.metal("Silver", "#b9b6b0", 0.3)
    for side in ("Left", "Right"):
        W.bangles(side, 4, silver, spread=0.0058, radius=0.0024)
    W.hair_setup("#161414", "#322f2d", grey=0.12)
    scalp = hair.scalp_weight(B, L, W.H, nape=0.045, sideburn=-0.004)
    woman_face(W, scalp)
    piece.bun_hair(W, scalp, radius=0.032)
    W.brows(thick=0.68, length=0.0085)
    W.lashes(length=0.0085)
    nose_ring(W, silver, 1)

    def odhni(S, _g):
        S.edges(0.045, "#2b3150", "geo", "#c9a659", sides="lrbt", span=(0.05, 0.034))
        S.edges(0.0, None, sides="lrbt", stitch="#3a3a4c", at=(0.052,))
        S.stain("#8f6a26", 0.2, 0.62)
    W.veil("odhni", "#b98a32", odhni, width=1.12, length=0.72, front=0.040, point=0.24, sweep=0.0)


CAST["Neighbour"] = dict(
    FRONT=(0.583, 1.28, 1.13, 0.94), FACE_SIZE=0.0743,
    SHOULDERS=0.23,
    WAIST_UP=0.04,
    MACROS=macros(0.64, 0.42, 0.58, 0.55, 0.5, gender=0.0, race=(0.62, 0.2, 0.18)),
    TARGETS={
        "head-oval": 0.35, "head-age-incr": 0.2, **both(cheek_bones_incr=0.3, cheek_volume_incr=0.1, eye_bag_incr=0.25, eye_eyefold_down=0.2,
                                                         eye_scale_incr=0.06),
        "nose-hump-incr": 0.1, "nose-scale-vert-incr": 0.08, "nose-point-width-incr": 0.08, "mouth-lowerlip-volume-incr": 0.15, "mouth-laugh-lines-in": 0.25,
        "chin-prominent-incr": 0.05,
    },
    EYEBROW="eyebrow010", SKIN=AGED, TONE="#a36d4b", HEIGHT=1.58, SEED=81, PORES=0.85, DRESS=dress_neighbour,
    SWATCH={"#2f5040": (1294, 410, 1438, 500), "#2d3350": (1310, 1188, 1347, 1230), "#b98a32": (127, 902, 276, 1082)},
)


# --------------------------------------------------------------------------- Mausi

def dress_mausi(W):
    L, B = W.L, W.B
    waist = L["waist_z"]

    def blouse(P, g):
        piece.seams("#1f2b45", hem=(0.012,), cuff=(0.012,), dust=0)(P, g)
    W.upper("blouse", "#2f4266", blouse, length_z=waist - 0.035, sleeve=0.55, ease=0.055, sleeve_ease=0.04, cuff_ease=0.035, neck="v", neck_depth=0.115,
            neck_half=0.105)

    def cloth_paint(S, _g):
        S.edges(0.034, "#b0813c", "geo", "#96682c", sides="b", span=(0.02, 0.016), offset=0.012)
        S.edges(0.0, None, sides="b", stitch="#b0813c", at=(0.056,))
        wrap_edge(S, [(0.0, 0.11), (0.03, 0.13), (0.12, 0.22), (0.21, 0.31), (0.29, 0.37), (0.37, 0.46), (0.46, 0.62), (0.53, 0.82), (0.57, 0.98), (0.575, 9), (0.90, 9),
                      (0.905, 0.02), (0.95, 0.07), (1.0, 0.11)], "#b0813c", "#96682c")

    def pallu_paint(S, _g):
        S.edges(0.034, "#b0813c", "geo", "#96682c", sides="lrt", span=(0.02, 0.016), offset=0.012)
        S.edges(0.0, None, sides="lrt", stitch="#b0813c", at=(0.056,))
    sari(W, "#6b2023", cloth_paint, pallu_paint, hem_girth=2.5, detail="Handloom", roughness=0.85, tuck=(0.84, L["knee_z"] + 0.22), back_z=float(L["hips"][2]) - 0.34)

    green = W.metal("Bangle", "#2f6b46", 0.22)
    red = W.metal("BangleRed", "#8d1f24", 0.22)
    gold = W.metal("Gold", "#c79a45", 0.28)
    for side in ("Left", "Right"):
        W.bangles(side, 8, green, spread=0.0044, radius=0.0019)
        for at, k in ((0.0, 0), (0.0396, 1)):
            W.bangles(side, 1, red, radius=0.0021, part=f"bangle_red{k}", start=0.0136 + at)
    W.hair_setup("#100d0c", "#231b18", grey=0.0)
    scalp = hair.scalp_weight(B, L, W.H, nape=0.045, sideburn=-0.004)
    middle = np.flatnonzero(B.visible & (scalp > 0.4) & (np.abs(B.world[:, 0]) < 0.008) & (B.world[:, 1] < W.H.ear_y))
    start = B.world[middle[np.argmin(B.world[middle, 2])]]
    off = (B.world - start - [0, 0.006, 0.009]) / [0.0030, 0.011, 0.0065]  # sindoor at the parting
    woman_face(W, scalp, lips=("#93453f", 0.42), extra=[dict(weight=np.exp(-(off ** 2).sum(1)) * B.visible, rgb="#9a1b1c", opacity=0.9, blur=2, matte=True)])
    bun = piece.bun_hair(W, scalp, radius=0.047, centre_drop=0.036)
    W.brows(thick=0.72, length=0.0085)
    W.lashes(length=0.0088)
    piece.bindi(W, "#a31f1f", 0.0045)
    nose_ring(W, gold, 1)
    piece.jhumka(W, 1, gold)
    piece.jhumka(W, -1, gold)
    for side in (-1, 1):  # pins with a gold drop beside the bun
        for k in range(4):
            q = bun + np.array([side * (0.030 + 0.007 * k), -0.004 - 0.006 * k, 0.030 + 0.003 * k])
            p, n = gar.nearest_on([B.bvh], q)[:2]
            W.rigid(piece._ball(W, f"pin{side}{k}", np.asarray(p) + np.asarray(n) * 0.013, 0.0024, gold))  # pylint: disable=protected-access


CAST["Mausi"] = dict(
    FRONT=(0.605, 1.35, 1.24, 1.02), FACE_SIZE=0.0741,
    GAZE=0.3,
    SHOULDERS=0.241, NECK=-0.018,
    WAIST_UP=0.11,
    MACROS=macros(0.60, 0.4, 0.66, 0.5, 0.48, gender=0.0, race=(0.6, 0.22, 0.18)),
    TARGETS={
        "head-round": 0.3, "head-fat-incr": 0.2, **both(cheek_volume_incr=0.3, eye_bag_incr=0.15, eye_scale_incr=0.08), "nose-point-width-incr": 0.12,
        "mouth-lowerlip-volume-incr": 0.2, "mouth-angles-up": 0.1, "neck-double-incr": 0.15, "chin-width-incr": 0.05,
    },
    EYEBROW="eyebrow010", SKIN=SOFT_DARK, TONE="#a87150", HEIGHT=1.56, SEED=91, PORES=0.7, DRESS=dress_mausi,
    SWATCH={"#6b2023": (870, 1220, 987, 1484), "#2f4266": (64, 1272, 233, 1484)},
)


# --------------------------------------------------------------------------- Binda

def dress_binda(W):
    L, B = W.L, W.B
    waist = L["waist_z"]
    W.upper("blouse", "#d3ccbc", piece.seams("#aaa28f", hem=(0.012,), cuff=(0.012,), dust=0), length_z=waist + 0.05, sleeve=0.5, ease=0.05, sleeve_ease=0.05,
            cuff_ease=0.045, neck="round", neck_depth=0.07, neck_half=0.08)

    def plain(S, _g):
        S.edges(0.008, "#8b8a88", sides="b", offset=0.006)
        S.stain("#b5ab95", 0.2, 0.6)
    sari(W, "#d8d1c1", plain, lambda S, _g: S.edges(0.008, "#8b8a88", sides="lrt", offset=0.006), hem_girth=1.8, pallu_width=0.62)
    W.hair_setup("#5f5a55", "#a8a29a", grey=0.75)
    scalp = hair.scalp_weight(B, L, W.H, hairline=0.006, nape=0.030, sideburn=0.006)
    face_paint(W, None, 0.0, scalp * 0.4, scalp_ink="#8a837b", brow=0.2, lips=("#8a5048", 0.25))
    piece.bun_hair(W, scalp, radius=0.032)
    W.brows(thick=0.56, length=0.0085)
    W.lashes(length=0.007)


CAST["Binda"] = dict(
    MACROS=macros(0.90, 0.3, 0.32, 0.5, 0.42, gender=0.0, race=(0.6, 0.22, 0.18)),
    TARGETS={
        "head-oval": 0.35, "head-age-incr": 0.35, **both(cheek_volume_decr=0.35, cheek_bones_incr=0.35, eye_bag_incr=0.45, eye_eyefold_down=0.4),
        "mouth-laugh-lines-in": 0.4, "mouth-upperlip-volume-decr": 0.3, "nose-point-down": 0.15,
    },
    WAIST_UP=0.07,
    EYEBROW="eyebrow010", SKIN=AGED, TONE="#9f6e50", HEIGHT=1.52, SEED=101, PORES=1.3, MOTTLING=0.09, DRESS=dress_binda,
)


# --------------------------------------------------------------------------- children

def back_plait(W, scalp, length=0.34, radius=0.0175, turns=7, tint="#c9982f"):
    """Centre-parted hair drawn into one plait down the back, its end wound with thread."""
    nape = gar.surface_point(W.bvhs, (0.0, 1.0, W.H.ear_low + 0.004), (0, -1, 0), 0.012)[0]  # the plait starts at the skin, not behind the skull
    tie = np.array([0.0, float(nape[1]), W.H.ear_low + 0.004])
    W.scalp(scalp, kind="centre_part_back", gather=tie, spacing=0.0040, volume=0.006, width=0.0060, layers=3, edge=0.42)
    path = []
    for z in np.linspace(tie[2], tie[2] - length, 14):
        hit = gar.surface_point(W.bvhs, (0.0, 1.0, z), (0, -1, 0), 0.014)[0]
        path.append([0.0, hit[1] if hit is not None else tie[1], z])
    path = np.array(path)
    path[:, 1] = np.maximum(path[:, 1], np.linspace(tie[1] + 0.005, path[-1, 1], 14))
    for _ in range(4):
        path[1:-1] = (path[:-2] + 2 * path[1:-1] + path[2:]) / 4
    W.head.append(hair.plait(W.id("plait"), path, radius, W.hair_mat, W.B.coll, W.rng, turns=turns))
    thread = W.plain_matter("BraidThread", tint, 0.85)
    spot = path[11]
    for k in range(7):  # yellow thread wound round the end of the plait
        t = np.linspace(0, 2 * np.pi, 20, endpoint=False)
        ring = spot + np.stack([0.60 * radius * np.cos(t), 0.543 * radius * np.sin(t), np.full(20, 0.011 - 0.0036 * k)], 1)
        W.tube(f"braid_thread{k}", ring, 0.0019, thread, closed=True, bone="Head", segments=6)


def dress_chunni(W):
    L, B = W.L, W.B
    waist = L["waist_z"]

    def skirt(S, _g):
        S.edges(0.082, "#202b47", "geo", "#d5d2c6", sides="b", offset=0.030, span=(0.058, 0.082))  # printed band between mustard stripes
        for at in (0.0, 0.013, 0.116, 0.129, 0.142):
            S.edges(0.0075, "#c0902f", sides="b", offset=at)
    W.skirt("ghagra", "#2c3c60", skirt, top_z=waist - 0.02, hem_z=L["ankle_z"] + 0.050, top_girth=0.9, hem_girth=1.75, pleats=14, extra=0.004, h=0.0145, flutes=0.010,
            frames=54)

    def top(P, g):
        piece.seams("#9a6d1c", hem=(0.012,), cuff=(0.012,), dust=0.15)(P, g)
    W.upper("kurti", "#c08d2f", top, length_z=waist - 0.29, sleeve=0.74, ease=0.10, sleeve_ease=0.035, cuff_ease=0.035, neck="round", neck_depth=0.080,
            neck_half=0.091, h=0.012, flare=0.03)
    W.tuck_under("ghagra", "kurti", reach=0.05)
    W.hair_setup("#130f0e", "#2a211d")
    scalp = hair.scalp_weight(B, L, W.H, nape=0.022, sideburn=0.004)
    woman_face(W, scalp, lips=("#9d534b", 0.3), brow=0.35)
    back_plait(W, scalp)
    W.brows(thick=0.60, length=0.0075)
    W.lashes(length=0.0082)
    piece.bindi(W, "#8f1d1d", 0.0026)
    green, red = W.metal("BangleGreen", "#2c5a35", 0.22), W.metal("BangleRed", "#8f2222", 0.22)
    for side in ("Left", "Right"):
        W.bangles(side, 2, green, spread=0.013, radius=0.0017)
        W.bangles(side, 1, red, spread=0.013, radius=0.0017, part="bangle_red")


CAST["Daughter"] = dict(
    FRONT=(0.655, 1.40, 1.24, 1.04), DEEP=1.88, SIDE=0.76, NECK=0.020, FACE_SIZE=0.081, SKIN_ROUGH=0.56, CROWN=1.13,
    GAZE=0.0, EYE=dict(iris=1.2, pupil=0.42, sclera=0.98), BROW=dict(length=0.0056, width=0.0009, spacing=0.0012),
    SWATCH={"#c08d2f": (170, 1430, 430, 1640), "#2c3c60": (1352, 1060, 1442, 1272)},
    MACROS=macros(0.20, 0.42, 0.38, 0.5, 0.5, gender=0.0, race=(0.55, 0.22, 0.23)),
    TARGETS={"head-oval": 0.3, **both(eye_scale_incr=0.12, cheek_volume_decr=0.1, ear_wing_decr=0.5), "nose-point-width-incr": 0.05, "mouth-lowerlip-volume-incr": 0.1,
             "measure-hips-circ-decr": 0.7, "hip-scale-horiz-decr": 0.35, "measure-waist-circ-incr": 0.35},  # a child has no waist and hips yet
    EYEBROW="eyebrow010", SKIN=SOFT, TONE="#a06b48", HEIGHT=1.38, SEED=111, PORES=0.45, MOTTLING=0.03, DRESS=dress_chunni,
)


def dress_bellboy(W):
    L, B = W.L, W.B
    waist, knee = L["waist_z"], L["knee_z"]
    g = W.trousers("shorts", "#7d6747", piece.seams("#54442d", hem=(0.012, 0.02), dust=0.3), hem_z=knee - 0.07, ease_thigh=0.14, ease_knee=0.17, ease_hem=0.15,
               h=0.0125)
    piece.patches(W, g, [(-0.095, knee + 0.07, 0.062, 0.082, "front")], ["#4b372c"], stitch="#2f221b")

    def shirt(P, g):
        piece.seams("#4e6a83", hem=(0.015,), cuff=(0.03,), dust=0.2)(P, g)
        front, hem = P.parts["front"], waist - 0.245
        for cx, cz, r in ((-0.105, hem + 0.05, 0.013), (0.105, hem + 0.045, 0.012), (0.07, L["neck_base_z"] - 0.06, 0.013)):  # hand-darned stars
            for k in range(4):
                a = k * np.pi / 4 + 0.3
                u, v = (front.x - cx) * np.cos(a) + (front.z - cz) * np.sin(a), -(front.x - cx) * np.sin(a) + (front.z - cz) * np.cos(a)
                front.blend(np.clip(1.6 - np.abs(v) / 0.0009, 0, 1) * (np.abs(u) < r), "#b9b7a6", 0.95, 0.0006, 0.1)
    g = W.upper("kurta", "#7793ab", shirt, length_z=waist - 0.245, sleeve=0.50, ease=0.12, sleeve_ease=0.045, cuff_ease=0.11, neck="round", neck_depth=0.034, neck_slit=0.088, slit_half=0.014,
                neck_half=0.068, h=0.012, slit=waist - 0.17, canvas=dict(slub=1.2, creased=1.6))
    low = L["neck_base_z"] + 0.035 - 0.125
    piece.placket(W, g, low + 0.004, low - 0.055, 0.0, 0.022, "#7793ab", "#4e6a83", 0)
    W.bangles("Right", 2, W.plain_matter("RedThread", "#8f2a22", 0.9), spread=0.003, radius=0.0015, part="thread", grow=0.0015)
    W.collar(g, 0.022, "#7793ab", "#4e6a83", lean=0.26)
    W.hair_setup("#130f0e", "#2a211d")
    scalp = hair.scalp_weight(B, L, W.H, nape=0.03, sideburn=0.02)
    face_paint(W, None, 0.0, scalp, brow=0.35, lips=("#9d534b", 0.25))
    front = B.world[:, 1] < W.H.front_y + 0.05
    W.scalp(scalp, kind="crop", part=0.035, length=lambda p: np.where(p[:, 2] > W.H.ear_top + 0.02, 0.056, 0.022), curl=0.4, volume=0.010, spacing=0.0048,
            layers=3, lock=0.015, clump=0.6)
    W.scalp(scalp * front * (B.world[:, 2] > L["brow_top"] + 0.03), part="forelock", kind="wavy_back", length=0.042, curl=0.4, volume=0.006, spacing=0.0055, layers=2,
            width=0.0065, lock=0.014, clump=0.7, fall=True)
    W.brows(thick=0.68, length=0.0078)
    W.lashes(length=0.0075)


CAST["BellBoy"] = dict(
    FRONT=(0.633, 1.28, 1.10, 0.85), DEEP=1.88, SIDE=0.84, CROWN=1.08, FACE_SIZE=0.0753, SKIN_ROUGH=0.56,
    SWATCH={"#7793ab": (150, 1290, 480, 1560), "#7d6747": (1452, 1018, 1558, 1166)},
    MACROS=macros(0.19, 0.45, 0.42, 0.5, 0.5, gender=1.0, race=(0.55, 0.22, 0.23)),
    TARGETS={"head-oval": 0.2, **both(eye_scale_incr=0.1), "mouth-angles-up": 0.15, "mouth-lowerlip-volume-incr": 0.1},
    EYEBROW="eyebrow010", SKIN=SOFT, TONE="#9a6644", HEIGHT=1.34, SEED=121, PORES=0.45, MOTTLING=0.03, DRESS=dress_bellboy,
)
