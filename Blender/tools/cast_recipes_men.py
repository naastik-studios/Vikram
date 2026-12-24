"""Recipes of the men who carry most chapters after Vikram: Betal, Gopal, the clerk (Munshi), the sweet-maker (Halwai),
the guard (Pahredar) and Nandu. See cast_recipes.py for the conventions; references: Blender/Characters/<Name>_MPFB/<Name>_Concept.jpg.
"""

from __future__ import annotations

import numpy as np

import cast_character as character
import cast_garments as gar
import cast_hair as hair
import cast_mpfb as cast
import cast_pieces as piece
from cast_recipes import CAST, face_paint

DARK = {"middleage_african_male": 0.75, "young_asian_male": 0.25}
WARM = {"middleage_african_male": 0.55, "young_asian_male": 0.45}
YOUNG = {"young_african_male": 0.6, "young_asian_male": 0.4}


def both(**kw):
    """Same value for the left and right version of a target: both(eye_bag_incr=0.3)."""
    out = {}
    for key, value in kw.items():
        for s in "lr":
            out[f"{s}-{key.replace('_', '-')}"] = value
    return out


def macros(age, muscle, weight, proportions=0.6, height=0.55, gender=1.0, race=(0.6, 0.2, 0.2)):
    return {"gender": gender, "age": age, "muscle": muscle, "weight": weight, "proportions": proportions, "height": height, "cupsize": 0.5,
            "firmness": 0.5, "race": dict(zip(("caucasian", "african", "asian"), race))}


# --------------------------------------------------------------------------- Betal

GREY, GREY_DARK, SLATE = "#77706c", "#625c59", "#3d4457"
SWELL_KEY = "STATE_RightAnkleSwelling"
SWELL, SWELL_AT = (0.085, 0.028), np.array([0.0, 0.004, -0.008])  # reach and height of the swelling in metres, its middle from the ankle joint


def dress_betal(W):
    L, B = W.L, W.B
    waist, knee = L["waist_z"], L["knee_z"]
    W.trousers("dhoti", "#d6cbb2", piece.seams("#a99c80", hem=(0.012,), dust=0.35), hem_z=0.275, ease_thigh=0.10, ease_knee=0.26, ease_hem=0.11, gather=0.14, swags=0.010)
    neck_z = L["neck_base_z"] + 0.035

    def coat(P, g):
        for label in ("hem", "cuff", "slit"):
            P.edge(label, 0.0, None, SLATE, at=(0.010,), thread=0.0036, pitch=0.0125)
        P.edge("shoulder", 0.0, None, GREY_DARK, at=(0.005,))
        for c in P.parts.values():
            c.stain("#5a5048", 0.3, 0.55)
        P.hem_dust(amount=0.4)
        for x, z, w, h, part in ((0.155, neck_z - 0.12, 0.016, 0.05, "front"), (-0.16, neck_z - 0.2, 0.05, 0.075, "front"),
                                 (-0.15, neck_z - 0.13, 0.02, 0.05, "back"), (0.12, waist - 0.28, 0.024, 0.018, "front")):  # worn-through spots
            c = P.parts[part]
            m = np.clip(1.2 - np.maximum(np.abs(c.x - x) / (w / 2), np.abs(c.z - z) / (h / 2)) ** 3, 0, 1)
            c.blend(m, "#b98d5c", 0.85, -0.0006, 0.8)
            c.stitches(np.abs(np.maximum(np.abs(c.x - x) / (w / 2), np.abs(c.z - z) / (h / 2)) - 1.15) * w / 2, c.x + c.z, 0.0, "#4c4540", mask=1.0)
    g = W.upper("angarkha", GREY, coat, length_z=knee - 0.05, sleeve=0.98, ease=0.10, sleeve_ease=0.07, cuff_ease=0.07, neck="round", neck_depth=0.055,
                neck_half=0.07, flare=0.075, slit=waist - 0.16, fabric="cotton", canvas=dict(mottling=0.2, fade=0.2, slub=1.5, creased=2.0))
    low = neck_z - 0.055
    W.applied("wrap", g, [[0.010, low + 0.006], [-0.020, low - 0.010], [-0.052, low - 0.028], [-0.080, low - 0.046], [-0.085, low - 0.062], [-0.085, low - 0.10], [-0.084, waist], [-0.080, knee - 0.04]], 0.02,
              GREY_DARK, SLATE)
    W.collar(g, 0.040, GREY, SLATE, lean=0.26, split=0.010)
    W.ties([piece.outside(W, g, -0.085, z) for z in (low - 0.09, low - 0.155, low - 0.22, low - 0.285)], "#4b4542", g, length=0.02, radius=0.0018)
    piece.patches(W, g, [(0.10, waist + 0.10, 0.055, 0.085, "front"), (-0.08, waist - 0.17, 0.05, 0.065, "back"), (0.115, neck_z - 0.24, 0.05, 0.06, "back"),
                         (-0.07, knee + 0.17, 0.055, 0.075, "back"), (0.125, waist - 0.10, 0.032, 0.045, "front"), (0.03, knee + 0.02, 0.026, 0.022, "front"),
                         (0.150, neck_z - 0.10, 0.016, 0.040, "front"), (0.02, waist - 0.125, 0.045, 0.06, "back")],
                  ["#8a837c", "#7f8076", "#847b74", "#b08a5e", "#c9bfa6", "#b9b3a6", "#c79a62", "#7b746d"])
    piece.cord_belt(W, waist - 0.035, "#4a4340", radius=0.0036, knot_x=0.012, hang=0.30, drop=0.01)

    def shawl(S, _g):
        for off in (0.02, 0.03):
            S.stitches(S.x, S.z, off + 0.02, SLATE, width=0.004, duty=0.98)
        for end in (S.z, S.size_m[1] - S.z):
            S.blend(np.clip((0.006 - np.abs(end - 0.05)) / 0.001, 0, 1), SLATE, 0.8)
        S.stain("#8a6f4c", 0.22, 0.64)
    W.over_shoulder("shawl", "#ddd3bd", -1, front_z=knee + 0.06, back_z=knee + 0.04, width=0.20, gather=0.62, pleats=2, h=0.0125, paint=shawl, x_front=0.152, x_back=0.145,
                    x_top=0.140, detail="Handloom")

    W.hair_setup("#121011", "#242122", grey=0.05)
    beard = character.beard_mask(B, L, chin_depth=0.066, cheek_top=0.018, moustache_band=0.7)
    scalp = hair.scalp_weight(B, L, W.H, hairline=0.002, temples=0.012, nape=0.03, sideburn=0.02)
    face_paint(W, beard, 0.34, scalp, brow=0.5, lips=("#7d4640", 0.25))
    temple = np.clip((W.H.ear_y - 0.014 - B.world[:, 1]) / 0.016, 0, 1) * np.clip((W.H.ear_top + 0.045 - B.world[:, 2]) / 0.02, 0, 1)  # greying in front of the ears
    size = lambda p: np.interp(p[:, 2], [W.H.ear_low, W.H.ear_top + 0.01, W.H.ear_top + 0.05], [0.035, 0.06, 0.12])
    top = lambda p: np.interp(p[:, 2], [W.H.ear_top, W.H.ear_top + 0.05, W.H.top - 0.02], [0.006, 0.017, 0.023])
    W.scalp(scalp * (1 - 0.85 * temple), kind="swept_back", length=size, volume=top, spacing=0.0046, layers=3, width=0.0062, curl=0.08, curl_turns=0.8, lock=0.013, clump=0.35, stray=0.45)
    W.scalp(scalp * temple, part="hair_temple", mat=W.hair_setup("#1d1a1a", "#4b4644", grey=0.22, second="Temple"), kind="swept_back", length=0.046, volume=0.005, spacing=0.0040, stray=0.5,
            layers=3, width=0.0052, edge=0.25)
    W.brows(thick=0.68, length=0.0105, width=0.0023)
    W.lashes()
    W.moustache(length=0.015, thick=1.2, droop=0.6, reach=1.04, volume=0.0026, gap=0.0)
    W.beard(beard * 0.8, part="stubble", mat=W.hair_setup("#5f5b57", "#a29e98", grey=0.5, second="Stubble"), length=0.0036, spacing=0.0031, width=0.0006, volume=0.0006, curl=0.1)
    ankle_wrap(W)


def ankle_wrap(W):
    """Linen bandage round the swollen right ankle, off until the story needs it. It starts on the instep, turns with the
    foot into the leg, so that every round lies square to it, and ends in a knot on the outer side."""
    import cast_cloth as cloth  # pylint: disable=import-outside-toplevel
    import cast_fabric as fab  # pylint: disable=import-outside-toplevel
    from cast_wardrobe import surface  # pylint: disable=import-outside-toplevel
    B = W.B
    ankle, toe, knee = B.bone("RightFoot"), B.bone("RightToeBase"), B.bone("RightLeg")
    swollen = B.world + character.swelling_delta(B.world.copy(), ankle + SWELL_AT, *SWELL)
    limb = B.visible & (B.weights("RightLeg", "RightFoot", "RightToeBase") > 0.15)  # low, or the strip where leg and foot meet is missing
    bvh = cloth.mesh_bvh(swollen, [p for p in B.polys if all(limb[k] for k in p)])
    unit = cloth.unit
    # Middle line of the limb: the instep, a round bend through the ankle, the leg.
    a, b, c = ankle + (toe - ankle) * 0.58 + [0, 0, -0.020], ankle + [0, 0.004, -0.012], ankle + unit(knee - ankle) * 0.115
    q = np.linspace(0, 1, 200)[:, None]
    line = (1 - q) ** 2 * a + 2 * q * (1 - q) * b + q ** 2 * c
    way = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    turns, n, cols = 10.0, 10 * 56, 7
    angle = np.linspace(0, turns * 2 * np.pi, n) + np.pi
    q = np.clip((np.linspace(0, turns, n) - 0.85) / (turns - 1.85), 0, 1) * way[-1]  # the first and the last round lie level, one on the other
    axis = np.stack([np.interp(q, way, line[:, k]) for k in range(3)], 1)
    slopes = unit(np.gradient(line, axis=0))
    along = unit(np.stack([np.interp(q, way, slopes[:, k]) for k in range(3)], 1))
    wide = unit(np.cross(np.cross(along, [1.0, 0, 0]), along))  # across the foot
    third = np.cross(along, wide)
    out = wide * np.cos(angle)[:, None] + third * np.sin(angle)[:, None]
    reach = lambda p, d: (bvh.ray_cast(cloth.Vector(p), cloth.Vector(d), 0.12)[3] or 0.03)  # noqa: E731
    for _ in range(2):  # the middle line goes through the middle of the foot, or a round would miss the skin
        for d in (wide, third):
            axis = axis + d * np.array([(reach(p, e) - reach(p, -e)) / 2 for p, e in zip(axis, d)])[:, None]
        for _ in range(30):
            axis[1:-1] = (axis[:-2] + 2 * axis[1:-1] + axis[2:]) / 4
    P = np.full((n, cols, 3), np.nan)
    across = np.linspace(-0.0145, 0.0145, cols)
    for k in range(n):
        for m, v in enumerate(across):
            start = axis[k] + along[k] * v
            hit = bvh.ray_cast(cloth.Vector(start), cloth.Vector(out[k]), 0.12)[0]
            if hit is not None:
                P[k, m] = np.array(hit) + out[k] * (0.0020 + 0.0005 * k / 56 + 0.0014 * max(0.0, k / 56 - turns + 1) + 0.0016 * (1 - m / (cols - 1)))  # its lower edge lies over the round before
    for m in range(cols):
        ok = np.isfinite(P[:, m, 0])
        for x in range(3):
            P[:, m, x] = np.interp(np.arange(n), np.flatnonzero(ok), P[ok, m, x])
    for _ in range(3):
        P[1:-1] = (P[:-2] + 2 * P[1:-1] + P[2:]) / 4
    flat = cloth.clear_of(P.reshape(-1, 3), [bvh], 0.0016)
    P = flat.reshape(P.shape)
    S = fab.Sheet((0.03, 2.2), "#d9cdb2", (128, 4096), seed=14, slub=1.2, mottling=0.3)
    S.edges(0.0, None, sides="lr", stitch="#a89a7c", at=(0.002,))
    S.shade(np.clip(1 - np.minimum(S.x, 0.03 - S.x) / 0.0035, 0, 1), 0.38)  # shadow where the rounds overlap
    S.stain("#b98f4a", 0.45, 0.55, cells=(9, 1))
    mat = surface("Betal_AnkleWrap", *S.save("Betal_AnkleWrap", W.tex), 0.95)
    obj = cloth.grid_object("Betal.ankle_wrap", P, False, (1, 1), mat, B.coll)
    # The knot: a small ball of cloth with two short ends.
    at = P[-1, cols // 2]
    away, up = out[-1], along[-1]
    side = np.cross(up, away)
    parts = [piece._ball(W, "ankle_wrap_knot", at + away * 0.003, 0.0075, mat)]  # pylint: disable=protected-access
    for sign, drop in ((1, 0.040), (-1, 0.032)):
        t = np.linspace(0, 1, 9)
        mid = at + away * 0.005 + side * (sign * 0.016 * np.sqrt(t))[:, None] - up * (drop * t ** 1.3)[:, None]
        strip = np.stack([mid + side * v * (0.35 + 0.65 * t[:, None] ** 0.5) + away * 0.0015 * np.cos(v * 400) for v in np.linspace(-0.0065, 0.0065, 5)], 1)
        hang = cloth.clear_of(strip.reshape(-1, 3), [bvh], 0.0065)
        parts.append(cloth.grid_object(f"_tie{sign}", hang.reshape(strip.shape), False, (0.45, 0.03), mat, B.coll))
    knot = hair.join(parts, "Betal.ankle_wrap_knot")
    for o in (obj, knot):
        o["keep_separate"] = True
        o.hide_render = True
        W.soft.append((o, None, 0, 0))


def after_betal(B, _W):
    """The swelling as a shape key. Body and rig stand in the rest pose again by now, so both are measured there."""
    ankle = np.array(B.rig.matrix_world @ B.rig.data.bones["mixamorig:RightFoot"].head_local)
    character.swelling_key(B.obj, SWELL_KEY, ankle + SWELL_AT, *SWELL, world=cast.rest_mesh(B.obj)[0])


def export_betal(body, _children, rig):
    foot = np.array(rig.matrix_world @ rig.data.bones["mixamorig:RightFoot"].head_local)
    character.swelling_key(body, SWELL_KEY, foot + SWELL_AT, *SWELL)


CAST["Betal"] = dict(
    SITS=True, FRONT=(0.505, 1.08, 0.98, 0.76), FACE_SIZE=0.0714, CROWN=0.90, MOUSTACHE=dict(length=0.0064, width=0.0005, spacing=0.00062, volume=0.0014, loose=0.8, fade=0.35, grey=0.22), BROW=dict(width=0.0013, length=0.0075),
    GAZE=0.45,
    SHOULDERS=0.238,
    WAIST_UP=0.05,
    SWATCH={GREY: (742, 1250, 933, 1484), "#d6cbb2": (1272, 1145, 1378, 1251, 1.28), "#ddd3bd": (1267, 445, 1314, 742)},
    MOTTLING=0.09,
    MACROS=macros(0.72, 0.34, 0.24, 0.55, 0.5, race=(0.62, 0.28, 0.1)),
    TARGETS={
        "head-oval": 0.45, "head-scale-horiz-decr": 0.12, "head-scale-vert-incr": 0.1, "head-age-incr": 0.3,
        "forehead-scale-vert-incr": 0.25, "forehead-temple-decr": 0.3, **both(cheek_volume_decr=0.55, cheek_bones_incr=0.5, cheek_inner_decr=0.3),
        "chin-width-decr": 0.2, "chin-prominent-incr": 0.15, "chin-height-incr": 0.12, "chin-triangle": 0.15,
        "nose-hump-incr": 0.35, "nose-scale-vert-incr": 0.28, "nose-point-down": 0.2, "nose-width2-decr": 0.15, "nose-point-width-decr": 0.1,
        "nose-trans-forward": 0.12, "mouth-angles-up": 0.3, **both(eye_height2_incr=0.15, eye_scale_incr=0.12, eye_eyefold_down=0.3, eye_bag_incr=0.6, eye_push1_in=0.3, eye_corner2_down=0.15),
        "eyebrows-trans-forward": 0.25, "eyebrows-trans-down": 0.12, "mouth-upperlip-volume-decr": 0.25, "mouth-lowerlip-volume-decr": 0.05,
        "mouth-laugh-lines-in": 0.3, **both(ear_scale_incr=0.1, ear_flap_incr=0.15), "neck-scale-horiz-decr": 0.12, "measure-neck-height-incr": 0.12,
        "measure-shoulder-dist-decr": 0.08, "torso-scale-horiz-decr": 0.06, "measure-waist-circ-decr": 0.1,
    },
    EYEBROW="eyebrow010", SKIN=DARK, TONE="#8d5b3c", HEIGHT=1.75, SEED=23, PORES=1.8, DRESS=dress_betal, AFTER_DRESS=after_betal, export_extras=export_betal,
    HIDDEN_BY_DEFAULT=["Betal_ankle_wrap", "Betal_ankle_wrap_knot"],
    STATES=dict(name="Ankle", bone="RightFoot", offset=(-0.55, -0.75, 0.22), key=SWELL_KEY, parts="Betal.ankle_wrap",
                tiles=(("neutral", 0.0, False), ("swollen", 1.0, False), ("wrapped", 1.0, True))),
)


# --------------------------------------------------------------------------- Gopal

TEAL, TEAL_DARK, KHAKI, BROWN = "#42787b", "#336163", "#97855f", "#55392f"


def dress_gopal(W):
    L, B = W.L, W.B
    waist = L["waist_z"]
    neck_z = L["neck_base_z"] + 0.035

    def legs(P, g):
        piece.seams("#7f6f4c", hem=(), dust=0.25)(P, g)
        for part in P.parts:
            P.parts[part].stain("#6f5f43", 0.25, 0.6)
    g = W.trousers("trousers", KHAKI, legs, hem_z=0.30, ease_thigh=0.11, ease_knee=0.125, ease_hem=0.115, drop=0.012)
    W.rolled(g, "hem", 0.042, KHAKI, "#7f6f4c", part="turnup")

    def shirt(P, g):
        piece.seams(TEAL_DARK, hem=(0.015,), cuff=())(P, g)
        P.edge("neck", 0.013, "#bcae92", "#94835f", at=(0.011,))
        for c in P.parts.values():
            c.stain("#9fc0bb", 0.28, 0.6)
        c, yoke = P.parts["back"], neck_z - 0.105  # yoke with the cloth gathered below it
        for off in (0.0, 0.006):
            c.blend(np.clip(1.5 - np.abs(c.z - yoke - off) / 0.0009, 0, 1) * (np.abs(c.x) < 0.2), TEAL_DARK, 0.7, 0.0004)
        for k, at in enumerate(np.linspace(-0.045, 0.045, 7)):
            fall = np.clip((yoke - c.z) / 0.004, 0, 1) * np.clip(1 - (yoke - c.z) / (0.07 + 0.05 * (k % 3)), 0, 1)
            c.blend(np.clip(1 - np.abs(c.x - at) / 0.0035, 0, 1) * fall, TEAL_DARK, 0.55, -0.0008)
    g = W.upper("kurta", TEAL, shirt, length_z=waist - 0.085, sleeve=0.52, ease=0.10, sleeve_ease=0.022, cuff_ease=0.045, neck="round", neck_depth=0.040,
                neck_half=0.076, neck_slit=0.095, slit_half=0.016, fabric="cotton", canvas=dict(mottling=0.2, fade=0.24, slub=1.3, creased=1.6))
    W.rolled(g, "cuff", 0.034, "#c9b896", "#a8956f", part="cuff")
    low = neck_z - 0.135
    W.applied("placket", g, [[0, low + 0.004], [0, low - 0.05], [0, low - 0.10]], 0.030, TEAL, TEAL_DARK)
    cord = W.plain_matter("Toggle", "#2f5f5e", 0.8)
    for k, z in enumerate((low - 0.008, low - 0.042, low - 0.076)):
        p, n = piece.outside(W, g, 0.0, z, 0.006)
        o = gar.toggle(W.id(f"toggle{k}"), p, cord, B.coll, length=0.034, radius=0.0036)
        W.follow.append((o, g.obj))

    # Working cloth round the hips, tied in front.
    W.skirt("hipwrap", BROWN, lambda S, _g: (S.edges(0.0, None, sides="b", stitch="#8d6a54", at=(0.012, 0.02)), S.stain("#43302a", 0.4, 0.5)),
            top_z=waist - 0.045, hem_z=waist - 0.27, top_girth=0.96, hem_girth=1.06, pleats=5, extra=0.014, frames=46)
    W.sash("sash", BROWN, z=waist - 0.045, height=0.085, folds=5, bulge=0.012, ends=-84, end_length=0.36, end_width=0.17, seed=4, tails=1,
           paint=lambda S, _o: S.blend(np.clip((0.013 + 0.006 * np.sin(S.x * 7) - np.abs(S.z - 0.063)) / 0.003, 0, 1), "#a89468", 0.85, 0.0004))

    gam = W.over_shoulder("gamcha", "#b07a35", 1, front_z=waist - 0.19, back_z=waist - 0.24, width=0.26, gather=0.62, pleats=2, h=0.0125,
                          paint=piece.checks("#c9a262", 0.021, 0.0011, band=0.02, band_tint="#d8c9a0", band_width=0.010), x_front=0.116, x_back=0.122, x_top=0.126, top_width=0.135)
    for end in (0, 1):
        W.fringe(f"fringe{end}", gam, end, "#b5823f", length=0.034, count=52)

    W.hair_setup("#0f0e10", "#1d1b1e")
    beard = character.beard_mask(B, L, chin_depth=0.066, cheek_top=0.022)
    scalp = hair.scalp_weight(B, L, W.H, nape=0.03, sideburn=0.012)
    z = B.world[:, 2]
    silt = np.clip((0.11 - z) / 0.08, 0, 1) * B.visible
    face_paint(W, beard, 0.32, scalp, brow=0.55, lips=("#7a4640", 0.22), extra=[dict(weight=silt, rgb="#c9c1b0", opacity=0.75, blur=1.5, flecks=0.57, rough=True)])
    def long(p):  # full on top, over the tips of the ears at the sides, short on the neck
        back = p[:, 1] > W.H.ear_y + 0.012
        return np.where(back, np.interp(p[:, 2], [W.H.ear_low - 0.03, W.H.ear_low + 0.02, W.H.ear_top + 0.05], [0.026, 0.055, 0.105]),
                        np.interp(p[:, 2], [W.H.ear_top - 0.03, W.H.ear_top + 0.01, W.H.ear_top + 0.05], [0.016, 0.046, 0.115]))
    W.scalp(scalp, kind="wavy_back", part=0.03, length=long, curl=0.62, curl_turns=1.1, spacing=0.0046, spread=0.14, volume=lambda p: np.interp(p[:, 2], [W.H.ear_top, W.H.ear_top + 0.05, W.H.top - 0.02], [0.010, 0.027, 0.032]), layers=3, width=0.0052, lock=0.013, clump=0.32, edge=0.42, stray=0.14)
    piece.head_band(W, TEAL, L["brow_top"] + 0.050, W.H.ear_top - 0.022, 0.026, (0.10, 0.12))
    x, y = B.world[:, 0], B.world[:, 1]
    fore = scalp * (y < W.H.front_y + 0.045) * (z > L["brow_top"] + 0.052) * np.clip((x - 0.012) / 0.008, 0, 1) * np.clip((0.046 - x) / 0.01, 0, 1)
    thin = scalp * (y < W.H.front_y + 0.03) * (z > L["brow_top"] + 0.052) * (np.abs(x + 0.03) < 0.010)
    for name, spot, size, gap in (("forelock", fore, 0.066, 0.0046), ("forelock_thin", thin, 0.045, 0.0085)):  # thrown loose over the band
        W.scalp(spot, part=name, kind="wavy_back", length=size, spread=0.2, curl=0.95, curl_turns=1.0, volume=0.010, cling=0.6, spacing=gap * 0.85, layers=2, width=0.0036, lock=0.016,
                clump=0.55, stray=0.3, surfaces=[W.bvhs[-1]], fall=True)
    W.brows(thick=0.95, length=0.010, width=0.0024, spacing=0.0017)
    W.lashes()
    W.moustache(length=0.017, thick=1.75, droop=0.75, reach=1.06, volume=0.0042, gap=0.0)
    W.beard(beard * 0.7, length=0.0022, spacing=0.0027, width=0.0013, volume=0.0003, curl=0.0)
    piece.hoop(W, -1, W.metal("Gold", "#c79a45", 0.3), 0.0085, 0.0014)


CAST["Gopal"] = dict(
    FRONT=(0.575, 1.22, 1.12, 0.86), FACE_SIZE=0.0736, NECK=0.014, LIFT=7.0,
    SHOULDERS=0.272,
    PORES=1.9, MOTTLING=0.1, AGE_LINES=0.65, MOUSTACHE=dict(length=0.0105, volume=0.0040, loose=1.5, fade=0.55, width=0.00062),
    MACROS=macros(0.68, 0.68, 0.52, 0.62, 0.55, race=(0.5, 0.35, 0.15)),
    TARGETS={
        "head-square": 0.45, "head-scale-horiz-incr": 0.2, "head-age-incr": 0.35, "head-fat-incr": 0.12, "forehead-scale-vert-decr": 0.1, **both(cheek_bones_incr=0.5, cheek_volume_incr=0.3),
        "chin-width-incr": 0.25, "chin-bones-incr": 0.4, "chin-prominent-incr": 0.1, "nose-point-width-incr": 0.2, "nose-scale-horiz-incr": 0.18, "nose-scale-vert-incr": 0.08, "mouth-laugh-lines-in": 0.35,
        "nose-hump-incr": 0.12, **both(eye_height2_decr=0.12, eye_bag_incr=0.4, eye_eyefold_down=0.3), "eyebrows-trans-down": 0.15,
        "eyebrows-trans-forward": 0.2, "mouth-scale-horiz-incr": 0.1, "mouth-angles-up": 0.35, "mouth-lowerlip-volume-incr": 0.2, "neck-scale-horiz-incr": 0.25,
        "measure-neck-circ-incr": 0.2, "torso-vshape-incr": 0.2, "measure-shoulder-dist-decr": 0.1, "torso-muscle-pectoral-incr": 0.2,
        "torso-muscle-dorsi-incr": 0.3, **both(upperarm_muscle_incr=0.75, lowerarm_muscle_incr=0.8, lowerleg_muscle_incr=0.55),
    },
    EYEBROW="eyebrow001", SKIN={"middleage_african_male": 0.8, "young_asian_male": 0.2}, TONE="#976240", HEIGHT=1.78, SEED=31,
    SWATCH={TEAL: (92, 1334, 383, 1610), KHAKI: (1226, 920, 1334, 1165), BROWN: (1226, 812, 1349, 889)},
    DRESS=dress_gopal,
)


# --------------------------------------------------------------------------- Clerk (Munshi)

def dress_clerk(W):
    L, B = W.L, W.B
    waist, knee = L["waist_z"], L["knee_z"]
    neck_z = L["neck_base_z"] + 0.035
    W.trousers("dhoti", "#d9d2c2", piece.seams("#b8ae98", hem=(0.012,)), hem_z=0.125, ease_thigh=0.13, ease_knee=0.20, ease_hem=0.045, gather=0.10, swags=0.012)

    def coat(P, g):
        piece.seams("#b9b2a2", hem=(0.02, 0.026))(P, g)
        c = P.parts["front"]
        c.stain("#2a2f45", 0.35, 0.74, mask=np.clip((c.z < waist + 0.1).astype(float), 0, 1), cells=(18, 18))  # ink
    g = W.upper("kurta", "#dcd5c6", coat, length_z=knee + 0.03, sleeve=1.0, ease=0.12, sleeve_ease=0.055, cuff_ease=0.06, neck="round", neck_depth=0.040,
                neck_half=0.066, neck_slit=0.075, slit_half=0.009, flare=0.04, slit=waist - 0.18, canvas=dict(slub=1.1, creased=1.8))
    low = neck_z - 0.062
    W.applied("placket", g, [[0, low - 0.072], [0, low - 0.16], [0, low - 0.27]], 0.022, "#dcd5c6", "#b0a78f", lift=0.002)
    W.collar(g, 0.036, "#dcd5c6", "#b0a78f", lean=0.26, stand=0.9)
    W.ties([piece.outside(W, g, 0.0, low - d) for d in (0.068, 0.135, 0.205)], "#c9c0ab", g, length=0.040, radius=0.0016)
    shawl = W.over_shoulder("shawl", "#8b8a88", 1, front_z=knee + 0.12, back_z=knee + 0.10, width=0.235, gather=0.68, pleats=2, h=0.0125, x_front=0.105, x_back=0.115, x_top=0.12,
                    fabric="wool")
    for end in (0, 1):
        W.fringe(f"fringe{end}", shawl, end, "#8b8a88", length=0.022, count=46)
    piece.sandals(W, "#43281a", band=0.046)
    W.hair_setup("#8e8a86", "#d2cec8", grey=0.7)
    beard = character.beard_mask(B, L, chin_depth=0.062, cheek_top=0.014)
    scalp = hair.scalp_weight(B, L, W.H, nape=0.035, sideburn=0.03)
    face_paint(W, beard, 0.25, scalp * 0.5, scalp_ink="#77706a", brow=0.3, lips=("#7d4a42", 0.2))
    turban, info = W.turban("#c98a5c", lambda S, _i: S.stain("#a8683f", 0.3, 0.55), style="pagri", height=-0.003, bulge=0.016, tilt=0.22, amp=0.0115, folds=(9, 9), seed=21, peak=0.19, drop=0.038)
    del turban
    W.turban_tuck("#c98a5c", info)
    brim = info["centre"][2]
    W.scalp(scalp * np.clip((brim + 0.03 - B.world[:, 2]) / 0.02, 0, 1), kind="loose_long", length=0.024, volume=0.003, spacing=0.0036, layers=2, width=0.0036, curl=0.1)
    W.brows(thick=0.83, length=0.012, ragged=0.5)
    W.lashes()
    W.beard(beard, length=0.012, chin_extra=0.006, spacing=0.0032, volume=0.0042, curl=0.25)
    W.moustache(length=0.019, thick=1.15, droop=0.5, volume=0.0036)


CAST["Clerk"] = dict(
    SITS=True, CROWN=0.99, MOUSTACHE=dict(length=0.0068, width=0.0005, spacing=0.0008, volume=0.0018, loose=0.8, fade=1.0), FRONT=(0.55, 1.18, 0.98), FACE_SIZE=0.074,
    SHOULDERS=0.23,
    MACROS=macros(0.86, 0.36, 0.32, 0.55, 0.5, race=(0.6, 0.22, 0.18)),
    TARGETS={
        "head-oval": 0.4, "head-scale-horiz-decr": 0.08, "head-age-incr": 0.9, **both(cheek_volume_decr=0.7, cheek_bones_incr=0.55, eye_bag_incr=0.9,
                                                                                         eye_eyefold_down=0.4, eye_push1_in=0.25, eye_corner2_down=0.2),
        "nose-hump-incr": 0.28, "nose-scale-vert-incr": 0.22, "nose-point-down": 0.2, "nose-point-width-incr": 0.08, "chin-height-incr": 0.1,
        "mouth-upperlip-volume-decr": 0.3, "mouth-laugh-lines-in": 0.4, **both(ear_scale_incr=0.18), "neck-scale-horiz-decr": 0.1,
        "measure-shoulder-dist-decr": 0.1,
    },
    EYEBROW="eyebrow009", SKIN=DARK, TONE="#875940", HEIGHT=1.70, SEED=43, PORES=1.0, MOTTLING=0.1, AGE_LINES=1.4, DRESS=dress_clerk,
    SWATCH={"#dcd5c6": (60, 1100, 260, 1290), "#c98a5c": (280, 120, 520, 260), "#8b8a88": (1450, 500, 1540, 900)},
)


# --------------------------------------------------------------------------- Halwai

def dress_halwai(W):
    L, B = W.L, W.B
    waist, knee = L["waist_z"], L["knee_z"]
    neck_z = L["neck_base_z"] + 0.035
    def petals(S, _g):  # one front laid over the other: a turned edge running from the hip down to the middle
        S.edges(0.0, None, sides="b", stitch="#b9af98", at=(0.012,))
        u, v = S.x / S.size_m[0], S.z / S.size_m[1]
        for mid, lean in ((0.5, -0.085), (0.0, 0.07), (1.0, 0.07)):
            d = (u - mid - lean * np.clip(v / 0.75, 0, 1) ** 0.8) * S.size_m[0] * np.sign(-lean)
            S.h += 0.0028 * np.clip(d / 0.002 + 0.5, 0, 1) * np.clip((0.30 - d) / 0.2, 0, 1)
            S.shade(np.exp(-(d / 0.007) ** 2) * (d < 0), 0.45)
            S.stitches(d, S.z, 0.010, "#b9af98", mask=(d > 0) * 1.0)
    W.skirt("dhoti", "#ded7c6", petals, top_z=waist - 0.03, hem_z=0.155, top_girth=1.50, hem_girth=0.68, pleats=7, extra=0.008, petals=(0.155, 1.05), swags=0.019, tuck=(0.74, knee + 0.17))

    def coat(P, g):
        piece.seams("#a8791f", hem=(0.02,), cuff=())(P, g)
        c = P.parts["front"]
        for x, z, r in ((-0.075, waist - 0.08, 0.05), (-0.13, neck_z - 0.10, 0.022), (0.06, waist - 0.12, 0.028)):  # ghee and syrup
            d = np.hypot(c.x - x, (c.z - z) * 0.8)
            c.blend(np.clip((r - d) / 0.02, 0, 1) * (0.4 + 0.6 * (c.rgb.mean(2) / c.rgb.mean())), "#9a5712", 0.72, 0, 0.7)
            for k, (dx, run) in enumerate(((-0.45, 0.9), (0.05, 1.7), (0.5, 1.2))):  # it ran down before it dried
                fall = np.clip((z - c.z) / (r * run + 1e-6), 0, 1)
                c.blend(np.clip(1.4 - np.abs(c.x - x - dx * r - 0.0012 * np.sin(c.z * 160 + k)) / (0.0034 - 0.0016 * fall), 0, 1) * (c.z < z) * np.clip((c.z - z + r * (0.8 + run)) / 0.01, 0, 1), "#a8651a", 0.42, 0)
    g = W.upper("kurta", "#c9982f", coat, length_z=knee + 0.12, sleeve=0.76, ease=0.085, sleeve_ease=0.075, cuff_ease=0.075, neck="round", neck_depth=0.045,
                neck_half=0.082, neck_slit=0.055, flare=0.0, slit=waist - 0.26, canvas=dict(slub=1.6, creased=1.3))
    W.rolled(g, "cuff", 0.045, "#c9982f", "#a8791f", part="cuff")
    W.tuck_under("dhoti", "kurta")
    low = neck_z - 0.102
    piece.placket(W, g, low + 0.004, low - 0.13, 0.0, 0.034, "#c9982f", "#a8791f", 3, W.metal("Button", "#5a3220", 0.45))
    W.collar(g, 0.024, "#c9982f", "#a8791f", lean=0.22, smooth=12, v_front=0.75)
    gam = W.over_shoulder("gamcha", "#d8d5c4", 1, front_z=waist - 0.18, back_z=waist - 0.22, width=0.21, gather=0.62, pleats=2, h=0.0125, paint=piece.gingham("#255343", 0.030),
                          x_front=0.15, x_back=0.15, x_top=0.15)
    for end in (0, 1):
        W.fringe(f"fringe{end}", gam, end, "#5c8272", length=0.040, tassel=9)
    piece.sandals(W, "#5a2a12", sole="#2c1a10", band=0.044)
    W.hair_setup("#1c1817", "#3a3432", grey=0.12)
    scalp = hair.scalp_weight(B, L, W.H, bald=0.72, nape=0.035, sideburn=0.03)
    beard = character.beard_mask(B, L, chin_depth=0.07, cheek_top=0.018)
    face_paint(W, beard, 0.12, scalp, scalp_ink="#2b2422", brow=0.5, lips=("#94544a", 0.25))
    front = np.clip((W.H.ear_y + 0.03 - B.world[:, 1]) / 0.035, 0, 1)  # silver at the temples, dark behind
    W.scalp(scalp * (1 - 0.8 * front), kind="swept_back", length=0.034, volume=0.006, spacing=0.0046, layers=2, width=0.007)
    W.scalp(scalp * front, part="hair_temple", mat=W.hair_setup("#2a2625", "#6b6562", grey=0.42, second="Temple"), kind="swept_back", length=0.036, volume=0.007,
            spacing=0.0040, layers=3, width=0.0050, edge=0.25)
    W.brows(thick=1.02, length=0.011, arch=0.0015)
    W.lashes()
    W.moustache(length=0.030, thick=1.35, curl=1.1, droop=0.0, reach=1.3, volume=0.0048, gap=0.0003)


CAST["Halwai"] = dict(
    EYE=dict(iris_light=(0.50, 0.29, 0.10)), FRONT=(0.54, 1.49, 1.49, 1.30), FACE_SIZE=0.0836, CROWN=0.86, LIFT=-1.5, NECK=0.014, MOUSTACHE=dict(length=0.013, volume=0.0044, loose=1.2, grey=0.38), GIRTH=0.305, REVIEW_ARMS=20,
    SHOULDERS=0.325,
    MACROS=macros(0.68, 0.4, 0.98, 0.4, 0.42, race=(0.6, 0.2, 0.2)),
    TARGETS={
        "head-round": 0.45, "head-fat-incr": 0.65, **both(cheek_volume_incr=0.55, eye_bag_incr=0.2, eye_scale_incr=0.06), "neck-double-incr": 0.75,
        "neck-scale-horiz-incr": 0.35, **both(ear_wing_decr=0.6), "stomach-pregnant-incr": 0.42, "stomach-tone-decr": 0.4, "nose-volume-incr": 0.3, "nose-point-width-incr": 0.3,
        "nose-hump-incr": 0.05, "chin-width-incr": 0.2, "mouth-angles-up": 0.15, "mouth-scale-horiz-incr": 0.12, "eyebrows-angle-up": 0.15,
        "torso-scale-horiz-incr": 0.6, "torso-scale-depth-incr": 0.4, "measure-underbust-circ-incr": 0.7, "hip-scale-horiz-incr": 0.2, "measure-hips-circ-incr": 0.35,
        **both(upperleg_fat_incr=0.6, lowerleg_fat_incr=0.5, upperarm_fat_incr=0.7, lowerarm_fat_incr=0.6),
    },
    EYEBROW="eyebrow001", SKIN=WARM, TONE="#a8704a", HEIGHT=1.68, SEED=53, DRESS=dress_halwai,
    SWATCH={"#c9982f": (260, 1130, 560, 1290), "#ded7c6": (1450, 1100, 1560, 1200)},
)


# --------------------------------------------------------------------------- Guard (Pahredar)

RED, RED_DARK, BRASS_THREAD = "#7e2419", "#5f1a13", "#b58a45"


def dress_guard(W):
    L, B = W.L, W.B
    waist, knee = L["waist_z"], L["knee_z"]
    neck_z = L["neck_base_z"] + 0.035
    W.trousers("churidar", "#d3c8ae", piece.seams("#a89b7e", hem=(0.01,)), hem_z=0.085, ease_thigh=0.13, ease_knee=0.075, ease_hem=0.035, gather=0.22, drop=0.015)

    def coat(P, g):
        piece.seams(RED_DARK, hem=())(P, g)
        P.edge("hem", 0.0, None, BRASS_THREAD, at=(0.028, 0.032))
        P.edge("cuff", 0.0, None, BRASS_THREAD, at=(0.028, 0.032))
        P.edge("slit", 0.0, None, BRASS_THREAD, at=(0.026, 0.030))
        P.line([[0.0, neck_z - 0.06], [0.0, waist], [0.0, knee - 0.1]], 0.0026, "#2c100d", sides=False)
    g = W.upper("coat", RED, coat, length_z=knee + 0.012, sleeve=1.0, ease=0.09, sleeve_ease=0.045, cuff_ease=0.06, neck="round", neck_depth=0.045, neck_half=0.068,
                flare=0.0, slit=waist - 0.2, cinch=0.12, fabric="heavy", canvas=dict(slub=1.0, creased=1.0))
    W.collar(g, 0.044, RED, BRASS_THREAD, lean=0.26, braid="#b58a48", vine="#a34f38", split=0.006)
    clothes = list(W.bvhs)
    W.sash("sash", "#d6cbb2", z=waist, height=0.115, folds=7, bulge=0.014, ends=-38, end_length=0.33, end_width=0.15, seed=6, tails=1, fringe=0.06)

    # Leather baldric from his right shoulder to the left hip, where it goes under the sash.
    path = []
    sh = L["RightShoulder"]
    for t in np.linspace(0, 1, 26):
        x, z = -0.115 + 0.235 * t, sh[2] + 0.02 - (sh[2] - waist + 0.0) * t
        p, _ = gar.surface_point(clothes, (x, -1.0, z), (0, 1, 0), 0.004)
        path.append(p)
    back = []
    for t in np.linspace(0, 1, 26):
        x, z = 0.12 - 0.235 * t, waist + (sh[2] + 0.02 - waist) * t
        p, _ = gar.surface_point(clothes, (x, 1.0, z), (0, -1, 0), 0.004)
        back.append(p)
    over = []
    for y in np.linspace(back[-1][1], path[0][1], 9)[1:-1]:
        p, _ = gar.surface_point(clothes, (-0.115, y, 2.4), (0, 0, -1), 0.004)
        over.append(p)
    hip = []
    for a in np.linspace(-0.45, 0.45, 7):
        d = np.array([np.cos(a), np.sin(a), 0])
        p, _ = gar.surface_point(clothes, np.array([0.0, (path[-1][1] + back[0][1]) / 2, waist]) + d * 0.205, -d, 0.004)
        hip.append(p)
    loop = gar.smooth_loop(np.array(path + hip + back + over), 6)
    strap(W, loop, 0.044, "#3a2418", under=(clothes, waist + 0.044))
    ring, facing = W.strap_line
    k = int(np.argmin(np.linalg.norm(ring - path[14], axis=1)))
    piece.buckle(W, "buckle", ring[k], ring[(k + 2) % len(ring)] - ring[k - 2], facing[k], 0.044, W.metal("Brass", "#b08a48", 0.35))
    W.juttis("#24150f", None, part="shoe", point=0.032, curl=0.010, cut=0.055, sole="#9a7b52")

    W.hair_setup("#14100f", "#2b221d")
    beard = character.beard_mask(B, L, chin_depth=0.064, cheek_top=0.02)
    scalp = hair.scalp_weight(B, L, W.H, nape=0.03, sideburn=0.035)
    face_paint(W, beard, 0.26, scalp, brow=0.5, lips=("#8a4e44", 0.2))
    turban, info = W.turban(RED, lambda S, _i: S.stain(RED_DARK, 0.4, 0.5), style="pagri", height=-0.010, bulge=0.018, tilt=0.20, amp=0.0125, folds=(8, 9), seed=33, drop=0.056, peak=0.16)
    del turban
    W.turban_tail(RED, info, 0.115, 0.062)
    brim = info["centre"][2]
    W.scalp(scalp * np.clip((brim + 0.03 - B.world[:, 2]) / 0.02, 0, 1), kind="loose_long", length=0.020, volume=0.0022, spacing=0.0030, layers=2, width=0.0040, curl=0.05)
    W.brows(thick=0.86)
    W.lashes()
    W.moustache(length=0.027, thick=1.15, curl=1.25, droop=0.0, reach=1.22, volume=0.004, gap=0.0004)


def strap(W, loop, width, tint, part="baldric", under=None):
    """Closed leather strap lying on the clothes; `under=(surfaces, z)`: below z it goes under the sash."""
    import cast_cloth as cloth  # pylint: disable=import-outside-toplevel
    import cast_fabric as fab  # pylint: disable=import-outside-toplevel
    from cast_wardrobe import surface, unit  # pylint: disable=import-outside-toplevel
    clothes = under[0][1:] if under else W.bvhs[1:]
    t = unit(np.roll(loop, -1, 0) - np.roll(loop, 1, 0))
    n = np.array([gar.nearest_on(clothes, p)[1] for p in loop])
    n = gar.smooth_loop(n, 8)
    loop = cloth.clear_of(loop, clothes, 0.006)  # smoothing cuts corners: back on top of the clothes
    loop = gar.smooth_loop(loop, 2)
    W.strap_line = (loop.copy(), n.copy())
    a = unit(np.cross(t, n))
    P = np.array([loop + a * u * width + n * o for u, o in ((-0.5, -0.001), (-0.5, 0.003), (-0.2, 0.0038), (0.2, 0.0038), (0.5, 0.003), (0.5, -0.001))])
    lifted = cloth.clear_of(P.reshape(-1, 3), clothes, 0.003).reshape(P.shape)
    P = P + np.maximum(((lifted - P) * n).sum(-1), 0).max(axis=0)[None, :, None] * n  # the leather stays flat across its width
    if under:
        P = P - (np.clip((under[1] - P[..., 2]) / 0.02, 0, 1) ** 2 * 0.03)[..., None] * n
    length = float(np.linalg.norm(np.diff(np.vstack([loop, loop[:1]]), axis=0), axis=1).sum())
    S = fab.Sheet((length, width), tint, (2048, 128), seed=12, slub=0.05, mottling=0.35)
    S.edges(0.0, None, sides="bt", stitch="#8a6a48", at=(0.004,))
    obj = cloth.grid_object(W.id(part), P, True, (1, 1), surface(f"{W.name}_{part.title()}", *S.save(f"{W.name}_{part.title()}", W.tex), 0.62, kind="leather", specular=0.35),
                            W.B.coll)
    if np.array(obj.data.polygons[len(loop) * 2].normal) @ n[0] < 0:
        obj.data.flip_normals()
    W.soft.append((obj, None, 10, 0))
    return obj


CAST["Guard"] = dict(
    FRONT=(0.51, 1.08, 1.02, 0.83), FACE_SIZE=0.0698,
    GAZE=0.0, EYE=dict(iris_dark=(0.025, 0.013, 0.008), iris_light=(0.17, 0.088, 0.042)),
    SHOULDERS=0.238,
    WAIST_UP=0.07, DYE=1.0, PORES=1.5, MOTTLING=0.08,
    BROW=dict(width=0.0013, length=0.0078, spacing=0.0013, inner=0.0105),
    SWATCH={RED: (600, 1300, 720, 1500, 0.82), "#d6cbb2": (1258, 570, 1480, 645), "#d3c8ae": (1230, 1166, 1304, 1272)},
    MACROS=macros(0.58, 0.6, 0.45, 0.75, 0.6, race=(0.62, 0.22, 0.16)),
    TARGETS={
        "head-rectangular": 0.3, "head-oval": 0.2, **both(cheek_bones_incr=0.5, cheek_volume_decr=0.2, eye_push1_in=0.2), "chin-bones-incr": 0.5, "chin-cleft-incr": 0.25,
        "chin-prominent-incr": 0.2, "nose-hump-incr": 0.2, "nose-scale-vert-incr": 0.18, "nose-point-width-decr": 0.1, "eyebrows-trans-down": 0.25,
        "torso-vshape-incr": 0.15, "measure-shoulder-dist-decr": 0.25, "neck-scale-horiz-incr": 0.18, "mouth-lowerlip-volume-incr": 0.15,
    },
    EYEBROW="eyebrow009", SKIN=WARM, TONE="#a06a48", HEIGHT=1.80, SEED=61, DRESS=dress_guard,
)


# --------------------------------------------------------------------------- Nandu

LINEN = "#cabfa9"


def dress_nandu(W):
    L, B = W.L, W.B
    waist, knee = L["waist_z"], L["knee_z"]
    neck_z = L["neck_base_z"] + 0.035
    g = W.trousers("breeches", "#a5762f", piece.seams("#7c5620", hem=(0.012,), dust=0.5), hem_z=0.40, ease_thigh=0.12, ease_knee=0.27, ease_hem=0.09, gather=0.09)
    piece.patches(W, g, [(0.13, knee + 0.05, 0.055, 0.05, "front")], ["#96855a"], part="kneepatch")

    def coat(P, g):
        piece.seams("#9c8f76", hem=(0.015,), cuff=(0.03,), dust=0.45)(P, g)
        for c in P.parts.values():
            c.stain("#8f7d5f", 0.25, 0.58)
    g = W.upper("kurta", LINEN, coat, length_z=knee + 0.14, sleeve=0.80, ease=0.13, sleeve_ease=0.09, cuff_ease=0.09, neck="round", neck_depth=0.038, neck_half=0.080, neck_slit=0.10, slit_half=0.018,
                flare=0.05, slit=waist - 0.2, canvas=dict(mottling=0.22, fade=0.2, slub=1.5, creased=2.0))
    W.rolled(g, "cuff", 0.042, LINEN, "#9c8f76", part="cuff")
    low = neck_z - 0.138
    piece.placket(W, g, low + 0.004, low - 0.055, 0.0, 0.026, LINEN, "#9c8f76", 2, W.metal("Button", "#8d7a58", 0.6))
    piece.patches(W, g, [(0.42, neck_z - 0.30, 0.05, 0.05, "front"), (-0.42, neck_z - 0.30, 0.05, 0.05, "back")], ["#b3a68b"], part="elbow")
    piece.cord_belt(W, waist - 0.03, "#8a744c", radius=0.0034, knot_x=-0.045, hang=0.26)
    shawl = W.over_shoulder("shawl", "#6e2b2c", 1, front_z=waist - 0.24, back_z=waist - 0.30, width=0.21, gather=0.66, pleats=2, h=0.0125, x_front=0.115, x_back=0.13, x_top=0.13,
                    paint=lambda S, _g: (S.edges(0.0, None, sides="bt", stitch="#9a5a4a", at=(0.012,)), S.stain("#8f4b43", 0.3, 0.55)))
    for end in (0, 1):
        W.fringe(f"fringe{end}", shawl, end, "#7a3634", length=0.016, count=44)
    W.hair_setup("#131011", "#2f2a28", grey=0.12)
    beard = character.beard_mask(B, L, chin_depth=0.064, cheek_top=0.024)
    scalp = hair.scalp_weight(B, L, W.H, nape=0.05, sideburn=0.03)
    face_paint(W, beard, 0.55, scalp, brow=0.5, lips=("#6f3f39", 0.25))
    turban, info = W.turban("#cdc2ab", lambda S, _i: S.stain("#9a8a6c", 0.35, 0.55), style="pagri", height=-0.013, bulge=0.012, tilt=0.18, amp=0.013, seed=45, peak=0.13, folds=(9, 9), cap=0.9)
    del turban
    W.turban_tail("#cdc2ab", info, 0.10, 0.034, knot=True, count=2)
    brim = info["centre"][2]
    W.scalp(scalp * np.clip((brim + 0.03 - B.world[:, 2]) / 0.02, 0, 1), kind="loose_long", length=0.032, curl=0.7, curl_turns=1.2, volume=0.007, spacing=0.0048, layers=3, width=0.0055, lock=0.012, clump=0.45)
    W.brows(thick=0.70)
    W.lashes()
    W.beard(beard, length=0.009, chin_extra=0.004, spacing=0.0034, volume=0.0022, curl=0.2)
    W.moustache(length=0.017, thick=1.0, droop=0.45, volume=0.0026)


CAST["Nandu"] = dict(
    CROWN=0.90, FRONT=(0.565, 1.11, 0.95), FACE_SIZE=0.0726,
    GAZE=0.5, MOUSTACHE=dict(length=0.015, volume=0.0034, loose=2.0, fade=0.5, width=0.00065, grey=0.08),
    SHOULDERS=0.237,
    WAIST_UP=0.05,
    MACROS=macros(0.62, 0.5, 0.24, 0.55, 0.52, race=(0.5, 0.35, 0.15)),
    TARGETS={
        "head-oval": 0.4, "head-scale-horiz-decr": 0.08, **both(cheek_volume_decr=0.5, cheek_bones_incr=0.45, cheek_inner_decr=0.2, eye_bag_incr=0.4, eye_push1_in=0.3,
                                                                  eye_eyefold_down=0.25, eye_corner2_down=0.2),
        "nose-hump-incr": 0.12, "nose-scale-vert-incr": 0.15, "nose-point-width-incr": 0.08, "eyebrows-angle-up": 0.25, "mouth-angles-down": 0.2,
        "chin-width-decr": 0.1, "neck-scale-horiz-decr": 0.05,
    },
    EYEBROW="eyebrow010", SKIN=DARK, TONE="#8b5c3e", HEIGHT=1.72, SEED=71, PORES=1.0, MOTTLING=0.08, DRESS=dress_nandu,
    SWATCH={LINEN: (32, 1325, 276, 1590), "#cdc2ab": (350, 148, 551, 276), "#6e2b2c": (1489, 350, 1569, 594), "#a5762f": (1272, 1039, 1378, 1145)},
)

_ = cast
