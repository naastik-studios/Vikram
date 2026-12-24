"""Recipes of the supporting cast that returns over the chapters: Dharmpal, Motichand, Bhairavnath, Badri, Kotwal,
Hira and Rupa. See cast_recipes.py for the conventions. These seven have no reference sheet yet; they follow the
written descriptions of the chapters and are revised when their sheets exist.
"""

from __future__ import annotations

import numpy as np
from mathutils import Vector

import cast_character as character
import cast_garments as gar
import cast_hair as hair
import cast_pieces as piece
from cast_recipes import CAST, face_paint
from cast_recipes_men import DARK, WARM, YOUNG, both, macros
from cast_recipes_women import SOFT_DARK, woman_face


def under_turban(W, scalp, info, **kw):
    """Hair that shows below a turban."""
    brim = info["centre"][2]
    kw = dict(dict(kind="loose_long", length=0.022, volume=0.003, spacing=0.0042, layers=2, width=0.0055, curl=0.1), **kw)
    return W.scalp(scalp * np.clip((brim + 0.03 - W.B.world[:, 2]) / 0.02, 0, 1), **kw)


# --------------------------------------------------------------------------- Diwan Dharmpal: old minister, long white beard

def dress_dharmpal(W):
    L, B = W.L, W.B
    waist, knee = L["waist_z"], L["knee_z"]
    W.trousers("churidar", "#d8d0bd", piece.seams("#b0a68e", hem=(0.01,), dust=0.1), hem_z=0.085, ease_thigh=0.16, ease_knee=0.08, ease_hem=0.035, gather=0.10)

    def coat(P, g):
        piece.seams("#5c4a2c", hem=(), cuff=(), dust=0.1)(P, g)
        P.edge("hem", 0.035, "#8c6a35", "#d0a95e", at=(0.039,), motif="geo", motif_tint="#3e2c18")
        P.edge("cuff", 0.035, "#8c6a35", "#d0a95e", at=(0.039,), motif="geo", motif_tint="#3e2c18")
    g = W.upper("achkan", "#4a4f3c", coat, length_z=knee - 0.06, sleeve=1.0, ease=0.13, sleeve_ease=0.085, cuff_ease=0.07, neck="round", neck_depth=0.05,
                neck_half=0.068, flare=0.07, slit=waist - 0.25, fabric="wool")
    low = L["neck_base_z"] + 0.035 - 0.052
    piece.placket(W, g, low, waist + 0.065, 0.0, 0.034, "#4a4f3c", "#d0a95e", 6, W.metal("Gold", "#b58c45", 0.35), 0.006)
    W.collar(g, 0.042, "#4a4f3c", "#d0a95e", lean=0.26)
    W.sash("sash", "#7d2f2c", z=waist, height=0.10, folds=6, bulge=0.011, ends=-75, end_length=0.42, end_width=0.2, seed=8)

    def shawl(S, _g):
        S.edges(0.05, "#8c6a35", "vine", "#e0c78d", sides="lrbt", span=(0.06, 0.045))
    W.over_shoulder("shawl", "#cfc4ab", 1, front_z=knee + 0.12, back_z=knee + 0.06, width=0.24, gather=0.64, pleats=2, h=0.0125, paint=shawl, x_front=0.12, x_back=0.12,
                    x_top=0.13, fabric="wool")
    W.juttis("#4a2a1c", "#c29a55")
    W.hair_setup("#7d7872", "#c2bdb5", grey=0.80)
    beard = character.beard_mask(B, L, chin_depth=0.066, cheek_top=0.016)
    scalp = hair.scalp_weight(B, L, W.H, nape=0.045, sideburn=0.03)
    face_paint(W, beard, 0.12, scalp * 0.4, scalp_ink="#a29b92", brow=0.2, lips=("#84504a", 0.2))
    _, info = W.turban("#d9cfb8", lambda S, _i: S.edges(0.012, "#a37c3e", sides="bt"), style="pagri", height=0.034, bulge=0.022, tilt=0.14, amp=0.015,
                       seed=51)
    under_turban(W, scalp, info, kind="loose_long", length=0.06)
    W.brows(thick=0.90, length=0.0135, ragged=0.5)
    W.lashes()
    W.beard(beard, length=0.035, chin_extra=0.085, spacing=0.003, volume=0.009, curl=0.2, point=0.5)
    W.moustache(length=0.026, thick=1.3, droop=0.7, volume=0.0045)


CAST["Dharmpal"] = dict(
    WAIST_UP=0.05,
    MACROS=macros(0.93, 0.36, 0.4, 0.6, 0.55, race=(0.7, 0.14, 0.16)),
    TARGETS={
        "head-rectangular": 0.3, "head-age-incr": 0.35, **both(cheek_volume_decr=0.35, cheek_bones_incr=0.4, eye_bag_incr=0.45, eye_eyefold_down=0.45),
        "nose-hump-incr": 0.35, "nose-scale-vert-incr": 0.25, "nose-point-down": 0.2, "eyebrows-trans-down": 0.15, "mouth-laugh-lines-in": 0.35,
        "chin-prominent-incr": 0.1,
    },
    EYEBROW="eyebrow009", SKIN=DARK, TONE="#ab7b5a", HEIGHT=1.75, SEED=131, PORES=1.0, MOTTLING=0.09, DRESS=dress_dharmpal,
)


# --------------------------------------------------------------------------- Seth Motichand: rich merchant in cream silk

def dress_motichand(W):
    L, B = W.L, W.B
    waist, knee = L["waist_z"], L["knee_z"]
    W.trousers("churidar", "#dcd3bf", piece.seams("#b9ae94", hem=(0.01,), dust=0), hem_z=0.085, ease_thigh=0.18, ease_knee=0.09, ease_hem=0.04, gather=0.10)

    def coat(P, g):
        P.edge("hem", 0.045, "#a97f3c", "#e2c27a", at=(0.049,), motif="vine", motif_tint="#6a2a22")
        P.edge("cuff", 0.04, "#a97f3c", "#e2c27a", at=(0.044,), motif="vine", motif_tint="#6a2a22")
        P.edge("shoulder", 0.0, None, "#c2a467", at=(0.005,))
        for c in P.parts.values():
            c.motif("buti", "#c9ab6c", 1.0, span=(0.09, 0.09), opacity=0.6)
    g = W.upper("angarkha", "#e0d6bf", coat, length_z=knee + 0.02, sleeve=1.0, ease=0.14, sleeve_ease=0.09, cuff_ease=0.065, neck="round", neck_depth=0.06,
                neck_half=0.074, flare=0.05, slit=waist - 0.32, fabric="cotton", detail="Silk", roughness=0.6)  # heavier than silk: the skirt hangs still
    low = L["neck_base_z"] + 0.035 - 0.062
    W.applied("wrap", g, [[0.0, low - 0.002], [-0.05, low - 0.03], [-0.10, low - 0.08], [-0.115, low - 0.13], [-0.115, waist + 0.025]], 0.03, "#a97f3c",
              "#e2c27a", detail="Silk", roughness=0.6)
    W.applied("wrap_low", g, [[-0.115, waist - 0.064], [-0.113, (waist + knee) / 2], [-0.11, knee + 0.05]], 0.03, "#a97f3c", "#e2c27a", detail="Silk",
              roughness=0.6)  # not over the sash
    W.collar(g, 0.036, "#a97f3c", "#e2c27a", lean=0.26)
    W.sash("sash", "#7a2a35", z=waist - 0.01, height=0.10, folds=6, bulge=0.011, ends=-105, end_length=0.45, end_width=0.2, seed=12, detail="Silk", roughness=0.6)

    def stole(S, _g):
        S.edges(0.05, "#b58c45", "temple", "#4d1a22", sides="lrbt", span=(0.05, 0.03))
        S.motif("buti", "#b58c45", ((S.x > 0.06) & (S.x < S.size_m[0] - 0.06)).astype(float), span=(0.09, 0.09))
    W.over_shoulder("stole", "#7a2a35", 1, front_z=knee + 0.16, back_z=knee + 0.12, width=0.20, gather=0.64, pleats=2, h=0.0125, paint=stole, x_front=0.13, x_back=0.13,
                    x_top=0.14, fabric="silk", detail="Silk", roughness=0.58)
    gold = W.metal("Gold", "#c79a45", 0.25)
    pearl = W.metal("Pearl", "#dcd6c8", 0.25)
    piece.beads(W, pearl, None, 0.0042, 0.21, "pearls", 0.082)
    piece.beads(W, gold, None, 0.0036, 0.14, "goldchain", 0.076)
    W.juttis("#6b2a24", "#d0a95e")
    W.hair_setup("#1a1513", "#3a302b", grey=0.25)
    beard = character.beard_mask(B, L, chin_depth=0.066, cheek_top=0.018)
    scalp = hair.scalp_weight(B, L, W.H, nape=0.038, sideburn=0.012)
    face_paint(W, beard, 0.18, scalp, brow=0.5, lips=("#9a564c", 0.28))
    _, info = W.turban("#8c2f36", lambda S, _i: S.edges(0.012, "#c79a45", sides="bt"), style="pagri", height=0.034, bulge=0.022, tilt=0.16, amp=0.015,
                       seed=63, detail="Silk", roughness=0.62)
    under_turban(W, scalp, info)
    W.brows(thick=0.74)
    W.lashes()
    W.moustache(length=0.021, thick=1.1, curl=0.7, droop=0.1, reach=1.08, volume=0.0032)
    piece.hoop(W, 1, gold, 0.007, 0.0014)
    piece.hoop(W, -1, gold, 0.007, 0.0014)


CAST["Motichand"] = dict(
    WAIST_UP=0.04,
    MACROS=macros(0.68, 0.38, 0.74, 0.45, 0.48, race=(0.7, 0.12, 0.18)),
    TARGETS={
        "head-round": 0.25, "head-fat-incr": 0.35, **both(cheek_volume_incr=0.3, eye_bag_incr=0.3, eye_eyefold_down=0.2), "neck-double-incr": 0.4,
        "stomach-pregnant-incr": 0.2, "nose-point-width-incr": 0.12, "nose-hump-incr": 0.15, "mouth-angles-up": 0.1, "chin-width-incr": 0.1,
    },
    EYEBROW="eyebrow001", SKIN=WARM, TONE="#b3805c", HEIGHT=1.69, SEED=141, PORES=0.95, DRESS=dress_motichand,
)


# --------------------------------------------------------------------------- Bhairavnath Ojha: showman healer

def dress_bhairavnath(W):
    L, B = W.L, W.B
    waist, knee = L["waist_z"], L["knee_z"]
    W.trousers("dhoti", "#4a1c26", piece.seams("#7a4a30", hem=(0.012,)), hem_z=0.20, ease_thigh=0.12, ease_knee=0.34, ease_hem=0.10, gather=0.08, swags=0.014)

    def robe(P, g):
        piece.seams("#5a2c18", hem=(), cuff=(), dust=0.4)(P, g)
        P.edge("hem", 0.045, "#3a2620", "#8a5230", at=(0.049,), motif="geo", motif_tint="#7a4a34")
        P.edge("cuff", 0.028, "#3a2620", "#8a5230", at=(0.032,), motif="geo", motif_tint="#7a4a34")
        for c in P.parts.values():
            c.stain("#5e2f1c", 0.35, 0.55)
    g = W.upper("robe", "#9a4620", robe, length_z=knee - 0.12, sleeve=0.80, ease=0.12, sleeve_ease=0.085, cuff_ease=0.14, neck="v", neck_depth=0.14, neck_half=0.078,
                flare=0.08, slit=waist - 0.28, sleeve_flare=0.05, canvas=dict(slub=1.5, creased=2.0))
    del g
    piece.cord_belt(W, waist - 0.02, "#1f1a19", radius=0.0085, knot_x=0.05, hang=0.34)
    W.over_shoulder("shawl", "#201d1e", -1, front_z=knee + 0.05, back_z=knee, width=0.23, gather=0.64, pleats=2, h=0.0125, x_front=0.125, x_back=0.12, x_top=0.13,
                    fabric="wool")
    seed = W.plain_matter("Rudraksha", "#7b4629", 0.75)
    piece.beads(W, seed, None, 0.0062, 0.25, "mala_long", 0.088)
    piece.beads(W, seed, None, 0.0068, 0.13, "mala_short", 0.076)
    piece.sandals(W, "#4a2d1c")
    W.hair_setup("#110f0f", "#4a4543", grey=0.05)
    beard = character.beard_mask(B, L, chin_depth=0.068, cheek_top=0.022)
    scalp = hair.scalp_weight(B, L, W.H, nape=0.05, sideburn=0.04)
    z, x, y = B.world[:, 2], B.world[:, 0], B.world[:, 1]
    top = L["brow_top"]
    front = (y < W.H.centre[1]) & B.visible
    ash = sum(np.clip(1 - np.abs(z - (top + d)) / 0.0032, 0, 1) for d in (0.012, 0.021, 0.030)) * np.clip((0.036 - np.abs(x)) / 0.006, 0, 1) * front
    face_paint(W, beard, 0.45, scalp, brow=0.55, lips=("#7a4038", 0.25), extra=[dict(weight=ash, rgb="#cfc8bb", opacity=0.22, blur=5)])
    ash_mat = W.plain_matter("Ash", "#dcd8cf", 0.95)
    for k, d in enumerate((0.010, 0.0165, 0.023)):  # three lines of ash drawn with the fingers
        line = []
        for u in np.linspace(-1, 1, 25):
            p, n = gar.surface_point([B.bvh], (u * (0.026 - 0.002 * k), -1.0, top + d + 0.0012 * (1 - u * u)), (0, 1, 0), 0.0)
            line.append(p - n * 0.0003)
        W.tube(f"ash{k}", line, 0.0013 * np.interp(np.linspace(-1, 1, 25), [-1, -0.9, 0.85, 1], [0.35, 1, 0.9, 0.3]), ash_mat, bone="Head", segments=6, squash=0.55)
    piece.bindi(W, "#96231c", 0.0040, z_offset=float(top + 0.0165 - ((L["brow_top"] + L["brow_bottom"]) / 2 + 0.006)))
    knot = np.array([0.0, W.H.centre[1] + 0.05, W.H.top + 0.012])
    W.scalp(scalp, kind="drawn_up", gather=knot, length=0.13, volume=0.006, spacing=0.0055, layers=2)
    W.head.append(hair.bun(W.id("topknot"), knot + [0, 0.004, 0.012], 0.036, (0, 0.25, 1.0), W.hair_mat, B.coll, W.rng))
    W.brows(thick=0.96, length=0.013, ragged=0.4)
    W.lashes()
    middle = np.clip((0.024 - np.abs(x)) / 0.018, 0, 1) * (z < W.H.mouth[2] - 0.012)  # the tuft on the chin is silver
    W.beard(beard * (1 - middle), length=0.010, chin_extra=0.02, spacing=0.003, volume=0.005, curl=0.3)
    W.beard(beard * middle, part="beard_chin", mat=W.hair_setup("#1f1c1b", "#625d59", grey=0.3, second="Temple"), length=0.022, chin_extra=0.060, spacing=0.0026, volume=0.008, curl=0.3,
            point=0.6)
    W.moustache(length=0.026, thick=1.35, droop=0.55, volume=0.0045)
    brass = W.metal("Brass", "#a97f45", 0.35)
    piece.hoop(W, 1, brass, 0.012, 0.0018)
    piece.hoop(W, -1, brass, 0.012, 0.0018)


CAST["Bhairavnath"] = dict(
    MACROS=macros(0.68, 0.55, 0.4, 0.65, 0.58, race=(0.55, 0.3, 0.15)),
    TARGETS={
        "head-diamond": 0.3, **both(cheek_bones_incr=0.55, cheek_volume_decr=0.35, eye_push1_in=0.3, eye_scale_incr=0.06, eye_bag_incr=0.3), "nose-hump-incr": 0.35,
        "nose-scale-vert-incr": 0.22, "nose-point-down": 0.15, "eyebrows-angle-down": 0.3, "eyebrows-trans-down": 0.25, "chin-prominent-incr": 0.15,
        "mouth-laugh-lines-in": 0.25,
    },
    EYEBROW="eyebrow009", SKIN=DARK, TONE="#96633f", HEIGHT=1.79, SEED=151, PORES=1.0, MOTTLING=0.08, DRESS=dress_bhairavnath,
)


# --------------------------------------------------------------------------- Badri: contractor with an open smile

def dress_badri(W):
    L, B = W.L, W.B
    waist, knee = L["waist_z"], L["knee_z"]
    W.trousers("pyjama", "#cfc6b0", piece.seams("#a69b80", hem=(0.015, 0.02)), hem_z=0.10, ease_thigh=0.18, ease_knee=0.15, ease_hem=0.11)

    def coat(P, g):
        piece.seams("#3d4a2c", hem=(0.02,), cuff=(0.03,), dust=0.2)(P, g)
        for c in P.parts.values():
            c.stain("#8c9670", 0.22, 0.6)
    g = W.upper("kurta", "#66724a", coat, length_z=knee + 0.12, sleeve=0.84, ease=0.13, sleeve_ease=0.095, cuff_ease=0.09, neck="round", neck_depth=0.055,
                neck_half=0.074, flare=0.04, slit=waist - 0.2)
    low = L["neck_base_z"] + 0.035 - 0.057
    piece.placket(W, g, low + 0.003, low - 0.17, 0.0, 0.032, "#66724a", "#3d4a2c", 4, W.metal("Button", "#b08a4c", 0.45))
    W.collar(g, 0.024, "#66724a", "#3d4a2c", lean=0.26)

    def vest(P, g_):
        piece.seams("#3e2718", hem=(0.012,), cuff=(0.01,), dust=0)(P, g_)
        P.edge("neck", 0.014, "#4a2f1e", "#9a7248", at=(0.017,))
    v = W.upper("vest", "#5b3c28", vest, length_z=waist - 0.09, armhole=True, ease=0.15, neck="v", neck_depth=0.15, neck_half=0.092)
    W.press_under("kurta", "vest", offset=0.008, sleeves=False, above=waist + 0.03, spare="collar")
    W.tuck_under("kurta", "vest", gap=0.005, sleeves=False, spare="collar")
    top = L["neck_base_z"] + 0.035 - 0.155
    piece.placket(W, v, top, waist - 0.06, 0.0, 0.026, "#5b3c28", "#9a7248", 5, W.metal("Button", "#b08a4c", 0.45), part="vest_front")
    piece.sandals(W, "#7a4a28")
    W.hair_setup("#14100f", "#2c231e", grey=0.05)
    beard = character.beard_mask(B, L, chin_depth=0.064, cheek_top=0.02)
    scalp = hair.scalp_weight(B, L, W.H, nape=0.035, sideburn=0.006)
    face_paint(W, beard, 0.22, scalp, brow=0.5, lips=("#90524a", 0.25))
    W.scalp(scalp, kind="side_part", part=0.032, length=lambda p: np.interp(p[:, 2], [W.H.ear_low, W.H.ear_top, W.H.ear_top + 0.03], [0.022, 0.045, 0.06]), volume=0.008, spacing=0.0055, layers=3)
    W.brows(thick=0.74)
    W.lashes()
    W.moustache(length=0.015, thick=1.05, droop=0.35, reach=1.0, volume=0.0024)


CAST["Badri"] = dict(
    MACROS=macros(0.60, 0.55, 0.6, 0.52, 0.52, race=(0.6, 0.22, 0.18)),
    TARGETS={
        "head-round": 0.2, "head-fat-incr": 0.12, **both(cheek_volume_incr=0.22, cheek_bones_incr=0.2, eye_bag_incr=0.12), "mouth-scale-horiz-incr": 0.2, "mouth-angles-up": 0.25,
        "nose-point-width-incr": 0.12, "chin-width-incr": 0.15, "chin-cleft-incr": 0.1,
    },
    EYEBROW="eyebrow001", SKIN=WARM, TONE="#a26c49", HEIGHT=1.71, SEED=161, DRESS=dress_badri,
)


# --------------------------------------------------------------------------- Kotwal Bhimsen: head of the town watch

def dress_kotwal(W):
    L, B = W.L, W.B
    waist, knee = L["waist_z"], L["knee_z"]
    W.trousers("churidar", "#c9bea3", piece.seams("#998d70", hem=(0.01,)), hem_z=0.085, ease_thigh=0.14, ease_knee=0.06, ease_hem=0.035, gather=0.12)

    def coat(P, g):
        piece.seams("#1b2233", hem=(), cuff=(), dust=0.25)(P, g)
        P.edge("hem", 0.03, "#6d2524", "#c19a50", at=(0.034,))
        P.edge("cuff", 0.05, "#6d2524", "#c19a50", at=(0.054,))
    g = W.upper("coat", "#2a344c", coat, length_z=knee + 0.03, sleeve=1.0, ease=0.13, sleeve_ease=0.08, cuff_ease=0.06, neck="round", neck_depth=0.05, neck_half=0.072,
                flare=0.08, slit=waist - 0.22, cinch=0.08, fabric="heavy")
    low = L["neck_base_z"] + 0.035 - 0.052
    piece.placket(W, g, low, waist + 0.075, 0.0, 0.036, "#6d2524", "#c19a50", 5, W.metal("Brass", "#a97f45", 0.35), 0.0075)
    W.collar(g, 0.044, "#6d2524", "#c19a50", lean=0.26)
    W.sash("sash", "#7a2a28", z=waist + 0.01, height=0.10, folds=6, bulge=0.010, seed=14)
    import cast_fabric as fab  # pylint: disable=import-outside-toplevel
    S = fab.Sheet((1.05, 0.05), "#3f2818", (2048, 256), seed=8, slub=0.05, mottling=0.35)
    S.edges(0.0, None, sides="bt", stitch="#94704a", at=(0.005,))
    W.belt("belt", waist - 0.02, 0.046, S.save("Kotwal_Belt", W.tex), roughness=0.45, metallic=0.0, offset=0.004)
    brass = W.metal("Brass", "#a97f45", 0.35)
    key_ring(W, brass, waist - 0.05)
    W.juttis("#33211a", "#7d5a38", part="shoe", point=0.016, curl=0.008, cut=0.055)
    W.hair_setup("#14100f", "#2f2620", grey=0.12)
    beard = character.beard_mask(B, L, chin_depth=0.066, cheek_top=0.02, sideburn_drop=0.0)
    scalp = hair.scalp_weight(B, L, W.H, nape=0.03, sideburn=0.05)
    face_paint(W, beard, 0.38, scalp, brow=0.55, lips=("#80483f", 0.22))
    _, info = W.turban("#33405e", lambda S_, _i: S_.edges(0.014, "#c19a50", sides="bt"), style="pagri", height=0.034, bulge=0.022, tilt=0.12, amp=0.015, seed=73)
    W.turban_tail("#33405e", info, 0.15, 0.07)
    under_turban(W, scalp, info)
    W.brows(thick=1.02, length=0.0115)
    W.lashes()
    W.moustache(length=0.030, thick=1.5, curl=0.9, droop=0.05, reach=1.3, volume=0.005, gap=0.0003)


def key_ring(W, mat, z):
    """Iron ring of keys on the left hip."""
    d = np.array([0.8, -0.6, 0.0])
    hang = [gar.surface_point(W.bvhs, np.array([0.0, float(W.L["hips"][1]), z - low]) + d, -d, 0.008) for low in (0.0, 0.025, 0.05, 0.075)]
    p, n = hang[0]
    p = p + d * max(float((q[0] - p) @ d) for q in hang) * [1, 1, 0]  # the coat widens below the belt: the keys hang in front of it
    side = np.array([-n[1], n[0], 0.0]) / np.hypot(n[0], n[1])
    t = np.linspace(0, 2 * np.pi, 30, endpoint=False)
    c = p + np.array([0, 0, -0.024])
    parts = [W.tube("keyring", c + np.outer(np.cos(t) * 0.024, side) + np.outer(np.sin(t) * 0.024, [0, 0, 1.0]), 0.0018, mat, closed=True, bone="Hips")]
    for k, a in enumerate((-0.5, -0.12, 0.25, 0.6)):
        down = np.array([0, 0, -1.0]) * np.cos(a) + side * np.sin(a)
        head = c + down * 0.024 + n * 0.003 * (k % 2)
        across = np.cross(down, n)
        parts.append(W.tube(f"keybow{k}", head + down * 0.008 + np.outer(np.cos(t) * 0.008, down) + np.outer(np.sin(t) * 0.007, across), 0.0014, mat, closed=True, bone="Hips"))
        parts.append(W.tube(f"keyshaft{k}", [head + down * 0.016, head + down * 0.062], 0.0018, mat, bone="Hips"))
        parts.append(W.tube(f"keybit{k}", [head + down * 0.056, head + down * 0.056 + across * 0.011], 0.0026, mat, bone="Hips", squash=0.5))
    return parts


CAST["Kotwal"] = dict(
    WAIST_UP=0.07,
    MACROS=macros(0.64, 0.82, 0.62, 0.6, 0.62, race=(0.62, 0.22, 0.16)),
    TARGETS={
        "head-square": 0.45, "head-scale-horiz-incr": 0.08, **both(cheek_bones_incr=0.35, eye_push1_in=0.25, eye_eyefold_down=0.25, eye_bag_incr=0.2), "chin-width-incr": 0.35,
        "chin-bones-incr": 0.5, "eyebrows-trans-down": 0.3, "eyebrows-angle-down": 0.2, "eyebrows-trans-forward": 0.3, "nose-volume-incr": 0.12, "nose-hump-incr": 0.2,
        "neck-scale-horiz-incr": 0.35, "measure-neck-circ-incr": 0.25, "torso-vshape-incr": 0.2, "measure-shoulder-dist-incr": 0.1, "torso-muscle-pectoral-incr": 0.3,
    },
    EYEBROW="eyebrow001", SKIN=DARK, TONE="#93603f", HEIGHT=1.83, SEED=171, PORES=1.15, DRESS=dress_kotwal,
)


# --------------------------------------------------------------------------- Hira: early-teen boy

def dress_hira(W):
    L, B = W.L, W.B
    waist = L["waist_z"]
    W.trousers("pyjama", "#8b7a5c", piece.seams("#62543a", hem=(0.012, 0.018), dust=0.4), hem_z=0.17, ease_thigh=0.16, ease_knee=0.14, ease_hem=0.13, h=0.013)

    def shirt(P, g):
        piece.seams("#7a3620", hem=(0.015,), cuff=(0.025,), dust=0.25)(P, g)
        for c in P.parts.values():
            c.stain("#cc8d64", 0.24, 0.6)
    g = W.upper("kurta", "#a9552f", shirt, length_z=waist - 0.22, sleeve=0.6, ease=0.11, sleeve_ease=0.055, cuff_ease=0.065, neck="v", neck_depth=0.08, neck_half=0.065,
                h=0.0125, slit=waist - 0.14)
    piece.patches(W, g, [(0.09, waist - 0.09, 0.045, 0.05, "front")], ["#7d6a4a"])
    piece.cord_belt(W, waist - 0.03, "#6b5a3c", radius=0.003, knot_x=0.03, hang=0.17)
    W.hair_setup("#130f0e", "#2a201b")
    scalp = hair.scalp_weight(B, L, W.H, nape=0.038, sideburn=0.002)
    face_paint(W, None, 0.0, scalp, brow=0.4, lips=("#8f4c44", 0.25))
    W.scalp(scalp, kind="wavy_back", part=-0.025, length=lambda p: np.interp(p[:, 2], [W.H.ear_low, W.H.ear_top, W.H.ear_top + 0.05], [0.026, 0.042, 0.085]), curl=0.75,
            curl_turns=1.2, volume=lambda p: np.interp(p[:, 2], [W.H.ear_top, W.H.top - 0.02], [0.008, 0.024]), spacing=0.005, layers=3, width=0.0060, lock=0.014, clump=0.4,
            stray=0.3)
    W.brows(thick=0.64, length=0.0088)
    W.lashes(length=0.0078)


CAST["Hira"] = dict(
    MACROS=macros(0.29, 0.5, 0.36, 0.55, 0.5, race=(0.55, 0.25, 0.2)),
    TARGETS={"head-oval": 0.35, **both(cheek_volume_decr=0.15, eye_scale_incr=0.06), "nose-point-width-incr": 0.06, "mouth-lowerlip-volume-incr": 0.12},
    EYEBROW="eyebrow010", SKIN=YOUNG, TONE="#8f5c3d", HEIGHT=1.52, SEED=181, PORES=0.6, MOTTLING=0.04, DRESS=dress_hira,
)


# --------------------------------------------------------------------------- Rupa: boatwoman, sun-dark and strong

def dress_rupa(W):
    L, B = W.L, W.B
    waist, knee = L["waist_z"], L["knee_z"]

    def lower(S, _g):
        S.edges(0.035, "#c0a066", "geo", "#2b4a4a", sides="b", offset=0.006, span=(0.05, 0.03))
        S.stain("#6d9a94", 0.25, 0.58)
        S.shade(np.clip(1 - S.z / 0.16, 0, 1), 0.25)  # wet hem
    W.skirt("ghagra", "#35605f", lower, top_z=waist + 0.008, hem_z=knee - 0.22, top_girth=1.05, hem_girth=2.1, pleats=24, extra=0.007, frames=54, flutes=0.010)

    def blouse(P, g):
        piece.seams("#6f2d1d", hem=(0.012,), cuff=(0.015,), dust=0.15)(P, g)
        for c in P.parts.values():
            c.stain("#c98058", 0.25, 0.58)
    W.upper("choli", "#9b4a2e", blouse, length_z=waist + 0.045, sleeve=0.5, ease=0.07, sleeve_ease=0.055, cuff_ease=0.05, neck="round", neck_depth=0.075, neck_half=0.08)

    def stole(S, _g):
        S.edges(0.03, "#2b4a4a", sides="lrbt", stitch="#e0c589", at=(0.035,))
        S.stain("#a48a4f", 0.25, 0.58)
    W.over_shoulder("odhni", "#c7ab6a", 1, front_z=waist - 0.03, back_z=waist - 0.14, width=0.62, gather=0.22, pleats=6, paint=stole, x_front=0.07, x_back=0.10, x_top=0.115,
                    pin_waist=True)
    W.press_under("choli", "odhni")
    piece.cord_belt(W, waist - 0.005, "#a08a5c", radius=0.0065, knot_x=0.05, hang=0.24)
    W.hair_setup("#15100e", "#3a2b22", grey=0.06)
    scalp = hair.scalp_weight(B, L, W.H, nape=0.035, sideburn=0.006)
    woman_face(W, scalp, lips=("#7f4038", 0.32), brow=0.45)
    piece.bun_hair(W, scalp, radius=0.043)
    W.brows(thick=0.64, length=0.0088)
    W.lashes(length=0.0082)
    silver = W.metal("Silver", "#aaa69e", 0.35)
    W.bangles("Left", 3, silver, spread=0.008)
    piece.hoop(W, 1, silver, 0.0075, 0.0013)
    piece.hoop(W, -1, silver, 0.0075, 0.0013)


CAST["Rupa"] = dict(
    WAIST_UP=0.06,
    MACROS=macros(0.55, 0.68, 0.42, 0.62, 0.55, gender=0.0, race=(0.5, 0.35, 0.15)),
    TARGETS={
        "head-oval": 0.3, **both(cheek_bones_incr=0.45, cheek_volume_decr=0.15, upperarm_muscle_incr=0.25, lowerarm_muscle_incr=0.25), "chin-bones-incr": 0.2,
        "nose-point-width-incr": 0.1, "mouth-lowerlip-volume-incr": 0.2, "measure-shoulder-dist-incr": 0.12,
    },
    EYEBROW="eyebrow010", SKIN=SOFT_DARK, TONE="#7a4c33", HEIGHT=1.63, SEED=191, PORES=0.8, MOTTLING=0.06, DRESS=dress_rupa,
)


# --------------------------------------------------------------------------- the ojha's young apprentice


def clear_of_skin(B, points, gap):
    """The points, each moved out of the body until it lies gap above the skin."""
    out = []
    for p in points:
        skin, normal, _, _ = B.bvh.find_nearest(Vector(p))
        rise = (Vector(p) - skin).dot(normal)
        out.append(np.array(Vector(p) + normal * max(0.0, gap - rise)))
    return np.array(out)


def dress_apprentice(W):
    L, B = W.L, W.B
    waist = L["waist_z"]
    W.trousers("dhoti", "#cfc6ab", piece.seams("#a89b7a", hem=(0.012,), dust=0.25), hem_z=0.33, ease_thigh=0.13, ease_knee=0.20, ease_hem=0.10, gather=0.07, swags=0.010)

    def shirt(P, g):
        piece.seams("#6b3a1c", hem=(0.015,), cuff=(0.02,), dust=0.3)(P, g)
        for c in P.parts.values():
            c.stain("#b9693a", 0.22, 0.6)
    W.upper("kurta", "#a34f26", shirt, length_z=waist - 0.17, sleeve=0.72, ease=0.105, sleeve_ease=0.055, cuff_ease=0.065, neck="round", neck_depth=0.035,
            neck_half=0.070, neck_slit=0.085, slit_half=0.010)
    piece.cord_belt(W, waist - 0.02, "#241c19", radius=0.0040, knot_x=0.0, hang=0.26)
    piece.beads(W, W.plain_matter("Rudraksha", "#a4653f", 0.75), None, 0.0048, 0.25, "mala", 0.075)
    red = W.plain_matter("RedThread", "#b81f1a", 0.9)
    loop = W.bangles("Right", 2, red, spread=0.0042, radius=0.0019, part="thread", grow=0.0015)
    a, b = L["RightForeArm"], L["RightHand"]
    d = (b - a) / np.linalg.norm(b - a)
    near = b - d * 0.018 + np.array([-0.022, -0.012, -0.006])
    start = loop[0][np.argmin(np.linalg.norm(loop[0] - near, axis=1))]  # the snapped end hangs frayed from a knot on the loop
    W.tube("thread_knot", np.array([start - d * 0.0045, start, start + d * 0.002]), 0.0032, red, bone="RightForeArm", segments=8)
    s = np.linspace(0, 1, 9)
    for k, (dx, ln) in enumerate(((0.0, 0.045), (0.004, 0.03), (-0.004, 0.026))):
        end = start + np.outer(s, [dx, -0.002, -ln]) + np.outer(np.sin(s * 5 + k) * 0.0015, [1, 0, 0])
        W.tube(f"thread_end{k}", clear_of_skin(B, end, 0.0022), 0.0015 if k == 0 else 0.0009, red, bone="RightForeArm", segments=6)
    W.hair_setup("#130f0e", "#2a201b")
    beard = character.beard_mask(B, L, chin_depth=0.06, cheek_top=0.02)
    scalp = hair.scalp_weight(B, L, W.H, nape=0.038, sideburn=0.002)
    face_paint(W, beard, 0.1, scalp, brow=0.45, lips=("#8a4a42", 0.22))
    W.scalp(scalp, kind="wavy_back", part=0.03, length=lambda p: np.interp(p[:, 2], [W.H.ear_low, W.H.ear_top, W.H.ear_top + 0.05], [0.022, 0.036, 0.085]), curl=0.45,
            curl_turns=1.0, volume=lambda p: np.interp(p[:, 2], [W.H.ear_top, W.H.top - 0.02], [0.007, 0.024]), spacing=0.005, layers=3, width=0.0060, lock=0.014, clump=0.4,
            stray=0.3)
    W.brows(thick=0.67, length=0.0095)
    W.lashes()
    W.moustache(length=0.0060, thick=0.62, droop=0.1, reach=0.96, volume=0.0007, width=0.00032, spacing=0.00075, gap=0.0004)  # the first soft down


CAST["Apprentice"] = dict(
    MACROS=macros(0.42, 0.48, 0.3, 0.58, 0.52, race=(0.55, 0.27, 0.18)),
    TARGETS={"head-oval": 0.4, **both(cheek_volume_decr=0.25, cheek_bones_incr=0.2, eye_scale_incr=0.06), "nose-hump-incr": 0.08, "chin-width-decr": 0.08,
             "mouth-lowerlip-volume-incr": 0.12, "eyebrows-angle-up": 0.15},
    EYEBROW="eyebrow010", SKIN=YOUNG, TONE="#8e5c3e", HEIGHT=1.68, SEED=201, PORES=0.75, MOTTLING=0.04, DRESS=dress_apprentice,
)
