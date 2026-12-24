"""Recipes of the named guests of single chapters: Lallan, Girdhari, Ghasita, Telia, Rahmat, Potter, Pothiram, Somdatt,
Champat, Kamla, Bhola, Ganga and Ramu. See cast_recipes.py for the conventions. They have no reference sheet; they follow
the words of the chapters, quoted above each recipe.
"""

from __future__ import annotations

import numpy as np

import cast_hair as hair
import cast_pieces as piece
from cast_recipes import CAST, face_paint
from cast_recipes_crowd import groom, stained
from cast_recipes_men import DARK, WARM, YOUNG, both, macros
from cast_recipes_women import AGED, SOFT_DARK, sari, woman_face


def neck_top(L, depth):
    """Height of the front of a neckline cut to this depth."""
    return L["neck_base_z"] + 0.035 - depth - 0.002


def finger_ring(W, side, finger, mat):
    """Ring on the first joint of one finger."""
    B, bone = W.B, f"{side}Hand{finger}1"
    points = B.world[B.weights(bone) > 0.6]
    centre = points.mean(axis=0)
    axis = np.linalg.svd(points - centre, full_matrices=False)[2][0]
    near = points[np.abs((points - centre) @ axis) < 0.006]
    centre = near.mean(axis=0)
    flat = near - centre
    flat = flat - np.outer(flat @ axis, axis)
    u = np.cross(axis, [0.0, 1.0, 0.0])
    u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    t = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    path = centre + np.outer(np.cos(t), u) * (np.abs(flat @ u).max() + 0.0006) + np.outer(np.sin(t), v) * (np.abs(flat @ v).max() + 0.0006)
    W.tube(f"ring_{finger.lower()}", path, 0.0013, mat, closed=True, bone=bone, segments=8)


# --------------------------------------------------------------------------- the two clerks of Seth Motichand

def dress_lallan(W):
    """Chapters 3, 10, 24: the clerk with the ration contract. Friendly hands, folded at once when he is caught."""
    L = W.L
    waist, knee = L["waist_z"], L["knee_z"]
    W.trousers("dhoti", "#dcd3bd", piece.seams("#b0a488", hem=(0.012,), dust=0.15), hem_z=0.17, ease_thigh=0.10, ease_knee=0.25, ease_hem=0.11, gather=0.09)
    g = W.upper("kurta", "#b9975a", stained(piece.seams("#7d6130", hem=(0.018,), dust=0.1), "#d0b27c"), length_z=knee + 0.11, sleeve=0.98, ease=0.13, sleeve_ease=0.08,
                cuff_ease=0.07, neck="round", neck_depth=0.055, neck_half=0.074, flare=0.05, slit=waist - 0.2)
    low = neck_top(L, 0.055)
    piece.placket(W, g, low + 0.003, low - 0.17, 0.0, 0.03, "#b9975a", "#7d6130", 4, W.metal("Button", "#a97f45", 0.4))
    W.collar(g, 0.024, "#b9975a", "#7d6130", lean=0.26)
    W.sash("sash", "#5a2f3a", z=waist, height=0.075, folds=5, bulge=0.009, ends=70, end_length=0.28, end_width=0.14, seed=31)
    piece.sandals(W, "#5a3420")
    _, info = W.turban("#7a3040", lambda S, _i: S.edges(0.010, "#b58c45", sides="bt"), style="pagri", height=0.022, bulge=0.014, tilt=0.16, amp=0.014, seed=301)
    groom(W, 0.12, {"length": 0.015, "thick": 0.95, "curl": 0.6, "droop": 0.05, "reach": 1.02}, hat=info, grey=0.12)


CAST["Lallan"] = dict(
    WAIST_UP=0.05,
    MACROS=macros(0.62, 0.36, 0.66, 0.46, 0.46, race=(0.62, 0.18, 0.2)),
    TARGETS={"head-round": 0.2, "head-fat-incr": 0.2, **both(cheek_volume_incr=0.25, eye_bag_incr=0.3, eye_eyefold_down=0.15), "mouth-angles-up": 0.2,
             "nose-point-up": 0.12, "nose-point-width-incr": 0.1, "chin-prominent-decr": 0.2, "chin-width-decr": 0.1, "neck-double-incr": 0.2,
             "stomach-pregnant-incr": 0.1},
    EYEBROW="eyebrow009", SKIN=WARM, TONE="#a8734f", HEIGHT=1.66, SEED=301, DRESS=dress_lallan,
)


def dress_girdhari(W):
    """Chapters 18-24: 'a lean man with sharp eyes', soft-spoken, always correct."""
    L = W.L
    waist, knee = L["waist_z"], L["knee_z"]
    W.trousers("churidar", "#d3cab4", piece.seams("#a89d82", hem=(0.01,), dust=0.05), hem_z=0.085, ease_thigh=0.13, ease_knee=0.07, ease_hem=0.035, gather=0.10)
    g = W.upper("angarkha", "#4c5560", piece.seams("#2f363f", hem=(0.018,), dust=0.05), length_z=knee - 0.03, sleeve=1.0, ease=0.11, sleeve_ease=0.065, cuff_ease=0.055,
                neck="round", neck_depth=0.052, neck_half=0.07, flare=0.06, slit=waist - 0.24)
    low = neck_top(L, 0.052)
    W.applied("wrap", g, [[0.0, low], [-0.045, low - 0.03], [-0.085, low - 0.08], [-0.10, low - 0.13], [-0.10, waist + 0.032]], 0.022, "#2f363f", "#9aa4ae")
    W.applied("wrap_low", g, [[-0.10, waist - 0.046], [-0.098, (waist + knee) / 2], [-0.096, knee]], 0.022, "#2f363f", "#9aa4ae")
    W.collar(g, 0.034, "#2f363f", "#9aa4ae", lean=0.26)
    W.sash("sash", "#8a6a34", z=waist, height=0.075, folds=5, bulge=0.008, ends=-70, end_length=0.32, end_width=0.13, seed=32)
    W.juttis("#3a2419", "#8f6d3e", part="shoe", point=0.018, curl=0.010)
    _, info = W.turban("#c9b98f", lambda S, _i: S.edges(0.010, "#4c5560", sides="bt"), style="pagri", height=0.024, bulge=0.014, tilt=0.12, amp=0.012, seed=311)
    groom(W, 0.10, {"length": 0.011, "thick": 0.72, "droop": 0.12, "reach": 0.94, "volume": 0.0016}, hat=info, brow=0.72)


CAST["Girdhari"] = dict(
    WAIST_UP=0.06,
    MACROS=macros(0.52, 0.4, 0.2, 0.6, 0.55, race=(0.68, 0.14, 0.18)),
    TARGETS={"head-oval": 0.3, "head-scale-horiz-decr": 0.15, **both(cheek_volume_decr=0.4, cheek_bones_incr=0.3, eye_push1_in=0.15), "nose-scale-vert-incr": 0.2,
             "nose-hump-incr": 0.18, "nose-point-down": 0.1, "chin-width-decr": 0.15, "eyebrows-angle-up": 0.2, "mouth-scale-horiz-decr": 0.1},
    EYEBROW="eyebrow010", SKIN=WARM, TONE="#a26e4c", HEIGHT=1.74, SEED=311, PORES=0.9, DRESS=dress_girdhari,
)


# --------------------------------------------------------------------------- Ghasita: the rival sweet-maker

def dress_ghasita(W):
    """Chapter 4: 'a clean dhoti, a sweet smile'."""
    L = W.L
    waist, knee = L["waist_z"], L["knee_z"]
    W.trousers("dhoti", "#e4ddcb", piece.seams("#bcb196", hem=(0.012,), dust=0), hem_z=0.17, ease_thigh=0.11, ease_knee=0.27, ease_hem=0.12, gather=0.09)

    def coat(P, g):
        piece.seams("#8c4a52", hem=(0.018,), dust=0)(P, g)
        for label in ("cuff", "hem"):
            P.edge(label, 0.02, "#8c4a52", "#e8c9a0", at=(0.024,))
    g = W.upper("kurta", "#d6a7a0", coat, length_z=knee + 0.10, sleeve=0.9, ease=0.12, sleeve_ease=0.08, cuff_ease=0.075, neck="round", neck_depth=0.055, neck_half=0.076,
                flare=0.05, slit=waist - 0.2)
    low = neck_top(L, 0.055)
    piece.placket(W, g, low + 0.003, low - 0.17, 0.0, 0.03, "#d6a7a0", "#8c4a52", 4, W.metal("Gold", "#c79a45", 0.3))
    W.collar(g, 0.024, "#d6a7a0", "#8c4a52", lean=0.26)
    W.over_shoulder("gamcha", "#e6dcc4", 1, front_z=waist - 0.10, back_z=waist - 0.14, width=0.17, gather=0.64, pleats=2, h=0.0125, paint=piece.checks("#8c4a52", 0.026, 0.0016, band=0.03),
                    x_front=0.125, x_back=0.13, x_top=0.14)
    piece.sandals(W, "#7a4a28")
    groom(W, 0.0, {"length": 0.014, "thick": 0.8, "curl": 0.9, "droop": 0.0, "reach": 1.08, "volume": 0.002}, hair_kw=dict(part=-0.03, length=0.05, volume=0.006), brow=0.7)
    piece.bindi(W, "#b0532a", 0.0036, z_offset=0.006)


CAST["Ghasita"] = dict(
    MACROS=macros(0.56, 0.42, 0.62, 0.52, 0.5, race=(0.66, 0.14, 0.2)),
    TARGETS={"head-oval": 0.2, "head-fat-incr": 0.18, **both(cheek_volume_incr=0.3, eye_scale_incr=0.04), "mouth-angles-up": 0.35, "mouth-scale-horiz-incr": 0.15,
             "chin-cleft-incr": 0.2, "nose-point-width-incr": 0.06, "neck-double-incr": 0.1},
    EYEBROW="eyebrow001", SKIN=WARM, TONE="#b07a55", HEIGHT=1.71, SEED=321, PORES=0.85, DRESS=dress_ghasita,
)


# --------------------------------------------------------------------------- Telia Baba

def dress_telia(W):
    """Chapter 9: 'a bare-bodied man shining with oil, rudraksha round his neck'."""
    L, B = W.L, W.B
    waist = L["waist_z"]
    W.trousers("dhoti", "#a8552a", stained(piece.seams("#6e3216", hem=(0.012,), dust=0.2), "#7d3a1a"), hem_z=0.26, ease_thigh=0.11, ease_knee=0.27, ease_hem=0.11, gather=0.10,
               swags=0.016)
    W.sash("sash", "#c98a3a", z=waist - 0.062, height=0.08, folds=5, bulge=0.012, ends=-84, end_length=0.42, end_width=0.20, seed=33)  # over the top edge: he wears no shirt
    B.skin_rough = 0.36  # he shines with oil
    seed = W.plain_matter("Rudraksha", "#a4653f", 0.7)
    piece.beads(W, seed, None, 0.0066, 0.24, "mala_long", 0.088)
    piece.beads(W, seed, None, 0.0056, 0.14, "mala_short", 0.076)
    W.over_shoulder("cloth", "#c98a3a", -1, front_z=waist + 0.04, back_z=waist + 0.02, width=0.17, gather=0.64, pleats=2, h=0.0125, x_front=0.115, x_back=0.125, x_top=0.13,
                    paint=lambda S, _g: S.stain("#8a5420", 0.35, 0.5))
    W.bangles("Right", 1, W.metal("Copper", "#9a5a38", 0.35), radius=0.0032, part="kada")
    W.hair_setup("#171312", "#4a433f", grey=0.2)
    from cast_character import beard_mask  # pylint: disable=import-outside-toplevel
    beard = beard_mask(B, L, chin_depth=0.066, cheek_top=0.022)
    scalp = hair.scalp_weight(B, L, W.H, nape=0.04, sideburn=0.03)
    x, z = B.world[:, 0], B.world[:, 2]
    mark = np.clip((0.0045 - np.abs(x)) / 0.002, 0, 1) * np.clip((z - L["brow_top"]) / 0.004, 0, 1) * np.clip((L["brow_top"] + 0.034 - z) / 0.005, 0, 1) * B.visible
    face_paint(W, beard, 0.4, scalp, brow=0.5, lips=("#84483f", 0.25), extra=[dict(weight=mark * (B.world[:, 1] < W.H.centre[1]), rgb="#b4441f", opacity=0.75, blur=2)])
    knot = np.array([0.0, W.H.centre[1] + 0.03, W.H.top + 0.010])
    W.scalp(scalp, kind="drawn_up", gather=knot, length=0.13, volume=0.006, spacing=0.0055, layers=2)
    W.head.append(hair.bun(W.id("topknot"), knot + [0, 0.004, 0.010], 0.030, (0, 0.2, 1.0), W.hair_mat, B.coll, W.rng))
    W.brows(thick=0.85)
    W.lashes()
    W.beard(beard, length=0.024, chin_extra=0.03, spacing=0.003, volume=0.007, curl=0.45)
    W.moustache(length=0.020, thick=1.1, droop=0.5, volume=0.0036)


CAST["Telia"] = dict(
    WAIST_UP=0.03,
    MACROS=macros(0.6, 0.66, 0.62, 0.5, 0.52, race=(0.5, 0.32, 0.18)),
    TARGETS={"head-round": 0.25, "head-fat-incr": 0.15, **both(cheek_volume_incr=0.2, cheek_bones_incr=0.25, eye_bag_incr=0.2), "mouth-angles-up": 0.2,
             "nose-volume-incr": 0.12, "nose-point-width-incr": 0.2, "stomach-pregnant-incr": 0.14, "neck-scale-horiz-incr": 0.15},
    EYEBROW="eyebrow009", SKIN=DARK, TONE="#8a583a", HEIGHT=1.73, SEED=331, DRESS=dress_telia,
)


# --------------------------------------------------------------------------- Ustad Rahmat: the wrestlers' bonesetter

def dress_rahmat(W):
    """Chapters 9, 11, 25: heavy voice, sure hands; he sets the bones of the wrestlers of the akhara."""
    L = W.L
    waist, knee = L["waist_z"], L["knee_z"]

    def lungi(S, _g):
        S.edges(0.02, "#d8cfb8", sides="b", offset=0.012)
        piece.checks("#7f93a0", 0.045, 0.0022)(S, _g)
    W.skirt("lungi", "#3c5563", lungi, top_z=waist - 0.03, hem_z=0.15, top_girth=0.98, hem_girth=1.35, pleats=9, extra=0.012, frames=46)
    g = W.upper("kurta", "#dcd6c8", stained(piece.seams("#aaa38f", hem=(0.018,), dust=0.12), "#b9b19c"), length_z=knee + 0.14, sleeve=0.8, ease=0.13, sleeve_ease=0.09,
                cuff_ease=0.09, neck="round", neck_depth=0.06, neck_half=0.082, flare=0.05, slit=waist - 0.18)
    low = neck_top(L, 0.06)
    piece.placket(W, g, low + 0.003, low - 0.15, 0.0, 0.03, "#dcd6c8", "#aaa38f", 3, W.metal("Button", "#7a5a34", 0.5))
    W.over_shoulder("cloth", "#7a3a30", -1, front_z=waist - 0.02, back_z=waist - 0.06, width=0.17, gather=0.64, pleats=2, h=0.0125, x_front=0.13, x_back=0.135, x_top=0.145,
                    paint=piece.checks("#d8c8a8", 0.024, 0.0016, band=0.03))
    piece.sandals(W, "#5a3420")
    _, info = W.turban("#e0dac9", lambda S, _i: S.stain("#b5ab93", 0.25, 0.55), style="pagri", height=0.014, bulge=0.010, tilt=0.12, amp=0.010, seed=341)
    groom(W, 0.0, {"length": 0.010, "thick": 0.8, "droop": 0.45, "volume": 0.0018}, hat=info, ink=("#4a4542", "#a09a93"), grey=0.6, brow=0.95, beard_len=0.026)


CAST["Rahmat"] = dict(
    MACROS=macros(0.76, 0.78, 0.62, 0.52, 0.58, race=(0.66, 0.16, 0.18)),
    TARGETS={"head-square": 0.3, **both(cheek_bones_incr=0.25, eye_bag_incr=0.3, eye_eyefold_down=0.2, upperarm_muscle_incr=0.3, lowerarm_muscle_incr=0.35),
             "chin-width-incr": 0.2, "nose-hump-incr": 0.2, "nose-volume-incr": 0.12, "neck-scale-horiz-incr": 0.25, "mouth-laugh-lines-in": 0.25},
    EYEBROW="eyebrow001", SKIN=DARK, TONE="#a06c4a", HEIGHT=1.78, SEED=341, MOTTLING=0.08, DRESS=dress_rahmat,
)


# --------------------------------------------------------------------------- the old potter

def dress_potter(W):
    """Chapters 12, 18, 25: one of the two old potters of Kumhartola, clay on his hands and knees."""
    L, B = W.L, W.B
    waist = L["waist_z"]
    W.trousers("dhoti", "#c2ad88", stained(piece.seams("#8f7a55", hem=(0.012,), dust=0.5), "#9a6a42", 0.35), hem_z=0.31, ease_thigh=0.09, ease_knee=0.22, ease_hem=0.10, gather=0.07)
    W.upper("vest", "#b8a98a", stained(piece.seams("#857656", hem=(0.012,), cuff=(0.01,), dust=0.3), "#94643e", 0.32), length_z=waist - 0.14, sleeve=0.42, ease=0.12,
            sleeve_ease=0.075, cuff_ease=0.08, neck="round", neck_depth=0.08, neck_half=0.08, slit=waist - 0.10)
    piece.cord_belt(W, waist - 0.03, "#7a6038", radius=0.0035, knot_x=0.03, hang=0.16)
    hands = np.clip(B.weights("LeftHand", "RightHand") * 1.4, 0, 1)
    for s in ("Left", "Right"):
        for finger in ("Thumb", "Index", "Middle", "Ring", "Pinky"):
            hands = np.maximum(hands, np.clip(sum(B.weights(f"{s}Hand{finger}{k}") for k in (1, 2, 3)), 0, 1))
    _, info = W.turban("#a9603a", lambda S, _i: S.stain("#7a4226", 0.35, 0.5), style="pagri", height=0.012, bulge=0.010, tilt=0.18, amp=0.013, seed=351)
    groom(W, 0.0, {"length": 0.022, "thick": 1.1, "droop": 0.6, "volume": 0.0038}, hat=info, ink=("#7d7872", "#c2bdb5"), grey=0.8, beard_len=0.008,
          extra=[dict(weight=hands * B.visible, rgb="#a8765a", opacity=0.85, blur=5, rough=True)])


CAST["Potter"] = dict(
    MACROS=macros(0.89, 0.42, 0.28, 0.48, 0.44, race=(0.5, 0.32, 0.18)),
    TARGETS={"head-oval": 0.25, "head-age-incr": 0.3, **both(cheek_volume_decr=0.4, cheek_bones_incr=0.45, eye_bag_incr=0.4, eye_eyefold_down=0.35),
             "nose-point-width-incr": 0.2, "mouth-laugh-lines-in": 0.35, "chin-prominent-incr": 0.12},
    EYEBROW="eyebrow001", SKIN=DARK, TONE="#7f5136", HEIGHT=1.62, SEED=351, PORES=1.1, MOTTLING=0.09, DRESS=dress_potter,
)


# --------------------------------------------------------------------------- Pothiram: the archivist

def dress_pothiram(W):
    """Chapters 14, 20-24: 'old, white eyebrows, eyes half shut'. His left leg is short from childhood: that is acted."""
    L = W.L
    waist, knee = L["waist_z"], L["knee_z"]
    W.trousers("dhoti", "#dbd3c0", piece.seams("#b0a68c", hem=(0.012,), dust=0.12), hem_z=0.18, ease_thigh=0.08, ease_knee=0.23, ease_hem=0.11, gather=0.08)
    g = W.upper("kurta", "#8a8468", stained(piece.seams("#5f5a42", hem=(0.018,), dust=0.12), "#aaa386"), length_z=knee + 0.05, sleeve=1.0, ease=0.13, sleeve_ease=0.08, cuff_ease=0.07,
                neck="round", neck_depth=0.052, neck_half=0.07, flare=0.05, slit=waist - 0.2)
    low = neck_top(L, 0.052)
    piece.placket(W, g, low + 0.003, low - 0.17, 0.0, 0.028, "#8a8468", "#5f5a42", 4, W.metal("Button", "#5a4028", 0.5))
    W.collar(g, 0.024, "#8a8468", "#5f5a42", lean=0.26)

    def shawl(S, _g):
        S.edges(0.03, "#5a3a30", sides="lrbt", offset=0.012)
        S.stain("#8a6a58", 0.22, 0.6)
    W.over_shoulder("shawl", "#a58a74", 1, front_z=waist - 0.20, back_z=waist - 0.24, width=0.23, gather=0.64, pleats=2, h=0.0125, paint=shawl, x_front=0.125, x_back=0.125, x_top=0.145,
                    top_width=0.13, fabric="wool")
    W.juttis("#4e3626", "#8a7252", part="shoe", point=0.012, curl=0.006)
    groom(W, 0.0, {"length": 0.018, "thick": 1.0, "droop": 0.55, "volume": 0.0032}, scalp_kw=dict(hairline=0.02, temples=0.02, bald=0.8),
          hair_kw=dict(kind="swept_back", length=0.04, volume=0.005, width=0.0055, spacing=0.0044), ink=("#a8a39b", "#dcd8d0"), grey=0.95, brow=1.15)


CAST["Pothiram"] = dict(
    MACROS=macros(0.94, 0.26, 0.28, 0.5, 0.46, race=(0.7, 0.14, 0.16)),
    TARGETS={"head-oval": 0.35, "head-age-incr": 0.45, **both(cheek_volume_decr=0.4, cheek_bones_incr=0.25, eye_bag_incr=0.5, eye_eyefold_down=0.6), "nose-point-down": 0.25,
             "nose-scale-vert-incr": 0.15, "mouth-upperlip-volume-decr": 0.3, "mouth-laugh-lines-in": 0.4, "eyebrows-trans-down": 0.1},
    EYEBROW="eyebrow001", SKIN=DARK, TONE="#aa7a59", HEIGHT=1.64, SEED=361, PORES=1.1, MOTTLING=0.1, GAZE=0.2, DRESS=dress_pothiram,
)


# --------------------------------------------------------------------------- Somdatt: the royal astrologer

def dress_somdatt(W):
    """Chapter 15: a true scholar who still sees the king as a boy of eight."""
    L = W.L
    waist, knee = L["waist_z"], L["knee_z"]
    W.trousers("dhoti", "#e6dcc3", piece.seams("#c79a45", hem=(0.012,), dust=0), hem_z=0.15, ease_thigh=0.11, ease_knee=0.27, ease_hem=0.12, gather=0.09)

    def coat(P, g):
        P.edge("hem", 0.035, "#b07a2c", "#efd69a", at=(0.039,), motif="temple", motif_tint="#5a2418")
        P.edge("cuff", 0.03, "#b07a2c", "#efd69a", at=(0.034,), motif="temple", motif_tint="#5a2418")
    g = W.upper("kurta", "#d9a441", coat, length_z=knee + 0.03, sleeve=1.0, ease=0.14, sleeve_ease=0.09, cuff_ease=0.08, neck="round", neck_depth=0.055, neck_half=0.074, flare=0.06,
                slit=waist - 0.22)
    low = neck_top(L, 0.055)
    gold = W.metal("Gold", "#c79a45", 0.28)
    piece.placket(W, g, low + 0.003, low - 0.17, 0.0, 0.03, "#d9a441", "#8a5a1c", 4, gold)
    W.collar(g, 0.026, "#b07a2c", "#efd69a", lean=0.26)

    def shawl(S, _g):  # a night sky: small gold stars on deep blue
        S.edges(0.045, "#b58c45", "temple", "#1c2238", sides="lrbt", span=(0.05, 0.03))
        S.motif("buti", "#d8b566", ((S.x > 0.06) & (S.x < S.size_m[0] - 0.06)).astype(float), span=(0.07, 0.07))
    W.over_shoulder("shawl", "#27305a", 1, front_z=knee + 0.14, back_z=knee + 0.10, width=0.24, gather=0.64, pleats=2, h=0.0125, paint=shawl, x_front=0.13, x_back=0.13, x_top=0.145,
                    top_width=0.14, fabric="wool")
    piece.beads(W, W.plain_matter("Rudraksha", "#a4653f", 0.75), None, 0.0052, 0.20, "mala", 0.082)
    W.juttis("#7a3a20", "#d0a95e")
    _, info = W.turban("#e3d6b4", lambda S, _i: S.edges(0.014, "#b0532a", sides="bt"), style="pagri", height=0.034, bulge=0.022, tilt=0.14, amp=0.015, seed=371)
    groom(W, 0.0, {"length": 0.024, "thick": 1.2, "droop": 0.55, "volume": 0.004}, hat=info, ink=("#9a958d", "#d8d3ca"), grey=0.9, brow=1.0, beard_len=0.012)
    piece.bindi(W, "#c08a2c", 0.0052, z_offset=0.012)


CAST["Somdatt"] = dict(
    MACROS=macros(0.86, 0.36, 0.6, 0.52, 0.5, race=(0.72, 0.12, 0.16)),
    TARGETS={"head-round": 0.35, "head-age-incr": 0.2, "head-fat-incr": 0.15, **both(cheek_volume_incr=0.2, eye_bag_incr=0.35, eye_eyefold_down=0.25), "mouth-angles-up": 0.2,
             "mouth-laugh-lines-in": 0.3, "nose-volume-incr": 0.1, "nose-point-width-incr": 0.1, "stomach-pregnant-incr": 0.1},
    EYEBROW="eyebrow009", SKIN=WARM, TONE="#b5835f", HEIGHT=1.68, SEED=371, PORES=0.95, MOTTLING=0.08, DRESS=dress_somdatt,
)


# --------------------------------------------------------------------------- Champat: the dice man

def dress_champat(W):
    """Chapter 17: 'a thin moustache, a shining turban, three rings on his fingers'."""
    L = W.L
    waist, knee = L["waist_z"], L["knee_z"]
    W.trousers("churidar", "#2f2b3a", piece.seams("#5d5570", hem=(0.01,), dust=0.05), hem_z=0.085, ease_thigh=0.13, ease_knee=0.07, ease_hem=0.035, gather=0.10)

    def coat(P, g):
        P.edge("hem", 0.03, "#c08a2c", "#f0d490", at=(0.034,), motif="geo", motif_tint="#5a1d2a")
        P.edge("cuff", 0.03, "#c08a2c", "#f0d490", at=(0.034,), motif="geo", motif_tint="#5a1d2a")
        for c in P.parts.values():
            c.motif("buti", "#d0a24c", 1.0, span=(0.08, 0.08), opacity=0.55)
    g = W.upper("coat", "#6a2440", coat, length_z=knee + 0.04, sleeve=1.0, ease=0.11, sleeve_ease=0.07, cuff_ease=0.06, neck="round", neck_depth=0.052, neck_half=0.07, flare=0.07,
                slit=waist - 0.22, detail="Silk", roughness=0.6)
    low = neck_top(L, 0.052)
    gold = W.metal("Gold", "#c79a45", 0.25)
    piece.placket(W, g, low, waist + 0.065, 0.0, 0.03, "#6a2440", "#d0a24c", 5, gold)
    W.collar(g, 0.034, "#c08a2c", "#f0d490", lean=0.26)
    W.sash("sash", "#c08a2c", z=waist, height=0.08, folds=5, bulge=0.009, ends=-70, end_length=0.34, end_width=0.14, seed=35, detail="Silk", roughness=0.55)
    W.juttis("#7a2430", "#d0a95e")
    for finger in ("Index", "Middle", "Ring"):
        finger_ring(W, "Right", finger, gold)
    _, info = W.turban("#d8a62e", lambda S, _i: S.edges(0.012, "#8a2436", sides="bt"), style="pagri", height=0.030, bulge=0.018, tilt=0.18, amp=0.015, seed=381, detail="Silk",
                       roughness=0.5)
    W.turban_tail("#d8a62e", info, 0.16, 0.065)
    groom(W, 0.0, {"length": 0.012, "thick": 0.6, "curl": 0.9, "droop": 0.0, "reach": 1.12, "volume": 0.0013}, hat=info, brow=0.7)
    piece.hoop(W, 1, gold, 0.008, 0.0014)


CAST["Champat"] = dict(
    WAIST_UP=0.06,
    MACROS=macros(0.48, 0.5, 0.36, 0.62, 0.52, race=(0.62, 0.2, 0.18)),
    TARGETS={"head-triangular": 0.25, "head-scale-horiz-decr": 0.08, **both(cheek_bones_incr=0.4, cheek_volume_decr=0.2), "mouth-angles-up": 0.25, "chin-width-decr": 0.2,
             "chin-prominent-incr": 0.12, "nose-scale-vert-incr": 0.12, "nose-point-up": 0.08, "eyebrows-angle-up": 0.35},
    EYEBROW="eyebrow010", SKIN=YOUNG, TONE="#a06a47", HEIGHT=1.73, SEED=381, PORES=0.85, DRESS=dress_champat,
)


# --------------------------------------------------------------------------- Kamla: Betal's sister

def dress_kamla(W):
    """Chapters 18, 25: Shyam's sister, alive, working for the potters of Sonpur."""
    L, B = W.L, W.B
    waist = L["waist_z"]
    W.upper("blouse", "#7c3b34", piece.seams("#4f2420", hem=(0.012,), cuff=(0.012,), dust=0.1), length_z=waist + 0.05, sleeve=0.5, ease=0.05, sleeve_ease=0.045, cuff_ease=0.04,
            neck="round", neck_depth=0.075, neck_half=0.08)

    def ground(S, _g):
        S.edges(0.022, "#7c3b34", sides="b", offset=0.008)
        S.stain("#8f9a94", 0.22, 0.6)
    sari(W, "#6c7f86", ground, lambda S, _g: S.edges(0.022, "#7c3b34", sides="lrt", offset=0.008), hem_girth=1.9, pallu_width=0.66)
    glass = W.metal("Bangle", "#3f5f6b", 0.25)
    for side in ("Left", "Right"):
        W.bangles(side, 2, glass)
    W.hair_setup("#15110f", "#39302b", grey=0.08)
    scalp = hair.scalp_weight(B, L, W.H, nape=0.032, sideburn=0.006)
    woman_face(W, scalp, lips=("#8d4a44", 0.3))
    piece.bun_hair(W, scalp, radius=0.040)
    W.brows(thick=0.62, length=0.0085)
    W.lashes(length=0.0085)


CAST["Kamla"] = dict(
    WAIST_UP=0.07,
    MACROS=macros(0.52, 0.42, 0.3, 0.56, 0.52, gender=0.0, race=(0.62, 0.2, 0.18)),
    TARGETS={"head-oval": 0.45, "head-scale-horiz-decr": 0.06, **both(cheek_bones_incr=0.35, cheek_volume_decr=0.2, eye_bag_incr=0.15, eye_push1_in=0.12), "nose-scale-vert-incr": 0.14,
             "nose-hump-incr": 0.12, "mouth-lowerlip-volume-incr": 0.12, "chin-height-incr": 0.08},  # his long face and thin nose
    EYEBROW="eyebrow010", SKIN=SOFT_DARK, TONE="#93603f", HEIGHT=1.60, SEED=391, PORES=0.7, DRESS=dress_kamla,
)


# --------------------------------------------------------------------------- Bhola: keeper of the cremation ground

def dress_bhola(W):
    """Chapter 19: 'an old man gathering wood, a white cloth on his head, ash on his hands'."""
    L, B = W.L, W.B
    waist = L["waist_z"]
    W.trousers("dhoti", "#8f8878", stained(piece.seams("#5f594b", hem=(0.012,), dust=0.5), "#6b655a", 0.3), hem_z=0.32, ease_thigh=0.09, ease_knee=0.22, ease_hem=0.10, gather=0.07)
    W.upper("kurta", "#6d6256", stained(piece.seams("#453d34", hem=(0.018,), dust=0.45), "#8d8478", 0.32), length_z=waist - 0.24, sleeve=0.74, ease=0.13, sleeve_ease=0.08,
            cuff_ease=0.08, neck="v", neck_depth=0.10, neck_half=0.076, slit=waist - 0.16)
    piece.cord_belt(W, waist - 0.03, "#4f4638", radius=0.0036, knot_x=-0.03, hang=0.2)
    hands = np.clip(B.weights("LeftHand", "RightHand") * 1.4, 0, 1)
    for s in ("Left", "Right"):
        for finger in ("Thumb", "Index", "Middle", "Ring", "Pinky"):
            hands = np.maximum(hands, np.clip(sum(B.weights(f"{s}Hand{finger}{k}") for k in (1, 2, 3)), 0, 1))
    _, info = W.turban("#e2ded3", lambda S, _i: S.stain("#b9b4a8", 0.3, 0.5), style="pagri", height=0.008, bulge=0.009, tilt=0.16, amp=0.012, seed=401)
    W.turban_tail("#e2ded3", info, 0.18, 0.07)
    groom(W, 0.0, {"length": 0.024, "thick": 1.2, "droop": 0.65, "volume": 0.004}, hat=info, ink=("#6d6863", "#bdb8b0"), grey=0.75, brow=1.0, beard_len=0.020,
          extra=[dict(weight=hands * B.visible, rgb="#a9a49b", opacity=0.6, blur=5, rough=True)])


CAST["Bhola"] = dict(
    MACROS=macros(0.87, 0.5, 0.3, 0.52, 0.5, race=(0.48, 0.36, 0.16)),
    TARGETS={"head-rectangular": 0.25, "head-age-incr": 0.3, **both(cheek_volume_decr=0.35, cheek_bones_incr=0.4, eye_bag_incr=0.4, eye_eyefold_down=0.3, eye_push1_in=0.2),
             "nose-point-width-incr": 0.22, "nose-volume-incr": 0.1, "mouth-laugh-lines-in": 0.35, "chin-width-incr": 0.1},
    EYEBROW="eyebrow001", SKIN=DARK, TONE="#754a31", HEIGHT=1.70, SEED=401, PORES=1.1, MOTTLING=0.09, DRESS=dress_bhola,
)


# --------------------------------------------------------------------------- Ganga: Dharmpal's old nurse

def dress_ganga(W):
    """Chapter 20: the very old woman who brought up the Diwan."""
    L, B = W.L, W.B
    waist = L["waist_z"]
    W.upper("blouse", "#8d8f86", piece.seams("#64665e", hem=(0.012,), cuff=(0.012,), dust=0), length_z=waist + 0.05, sleeve=0.6, ease=0.055, sleeve_ease=0.05, cuff_ease=0.045,
            neck="round", neck_depth=0.065, neck_half=0.078)

    def plain(S, _g):
        S.edges(0.022, "#6f7f5a", sides="b", offset=0.008)
        S.stain("#b7b096", 0.22, 0.6)
    sari(W, "#cfc9b2", plain, lambda S, _g: S.edges(0.022, "#6f7f5a", sides="lrt", offset=0.008), hem_girth=1.8, pallu_width=0.62)
    W.bangles("Right", 1, W.metal("Copper", "#9a5a38", 0.4), radius=0.0026, part="kada")
    W.hair_setup("#a8a39b", "#dedad2", grey=0.97)
    scalp = hair.scalp_weight(B, L, W.H, hairline=0.010, nape=0.030, sideburn=0.006)
    face_paint(W, None, 0.0, scalp * 0.4, scalp_ink="#b0aaa1", brow=0.12, lips=("#8a544c", 0.22))
    piece.bun_hair(W, scalp, radius=0.027)
    W.brows(thick=0.5, length=0.008)
    W.lashes(length=0.0062)


CAST["Ganga"] = dict(
    WAIST_UP=0.07,
    MACROS=macros(0.97, 0.24, 0.42, 0.46, 0.38, gender=0.0, race=(0.56, 0.24, 0.2)),
    TARGETS={"head-round": 0.25, "head-age-incr": 0.55, **both(cheek_volume_decr=0.25, cheek_bones_incr=0.25, eye_bag_incr=0.55, eye_eyefold_down=0.5), "mouth-laugh-lines-in": 0.5,
             "mouth-upperlip-volume-decr": 0.4, "mouth-lowerlip-volume-decr": 0.25, "nose-point-width-incr": 0.15, "nose-point-down": 0.2, "chin-prominent-incr": 0.15},
    EYEBROW="eyebrow010", SKIN=AGED, TONE="#8f5e42", HEIGHT=1.47, SEED=411, PORES=1.4, MOTTLING=0.1, DRESS=dress_ganga,
)


# --------------------------------------------------------------------------- Ramu: the washerman of Pipalghat

def dress_ramu(W):
    """Chapters 2-22: the washerman whose family goes home first."""
    L = W.L
    waist = L["waist_z"]
    W.trousers("dhoti", "#d6d2c4", piece.seams("#a9a594", hem=(0.012,), dust=0.15), hem_z=0.34, ease_thigh=0.09, ease_knee=0.22, ease_hem=0.10, gather=0.07)
    W.upper("kurta", "#7fa0ad", stained(piece.seams("#54737f", hem=(0.018,), cuff=(0.02,), dust=0.1), "#b3c6cc", 0.3), length_z=waist - 0.20, sleeve=0.55, ease=0.12, sleeve_ease=0.075,
            cuff_ease=0.08, neck="v", neck_depth=0.10, neck_half=0.076, slit=waist - 0.13)
    piece.cord_belt(W, waist - 0.03, "#8c7a56", radius=0.0036, knot_x=0.04, hang=0.18)
    W.over_shoulder("towel", "#e4e0d2", 1, front_z=waist + 0.02, back_z=waist, width=0.17, gather=0.64, pleats=2, h=0.0125, x_front=0.115, x_back=0.125, x_top=0.135,
                    paint=piece.checks("#b8563f", 0.06, 0.0022))
    piece.sandals(W)
    groom(W, 0.16, {"length": 0.014, "thick": 0.9, "droop": 0.3}, scalp_kw=dict(sideburn=0.006), hair_kw=dict(part=-0.03, length=0.045))


CAST["Ramu"] = dict(
    MACROS=macros(0.55, 0.56, 0.34, 0.52, 0.48, race=(0.52, 0.3, 0.18)),
    TARGETS={"head-oval": 0.15, "head-square": 0.12, **both(cheek_bones_incr=0.3, cheek_volume_decr=0.15, eye_bag_incr=0.18, lowerarm_muscle_incr=0.3), "nose-point-width-incr": 0.16,
             "mouth-lowerlip-volume-incr": 0.1, "chin-height-decr": 0.1},
    EYEBROW="eyebrow001", SKIN=WARM, TONE="#85553a", HEIGHT=1.68, SEED=421, DRESS=dress_ramu,
)
