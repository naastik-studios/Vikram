"""Recipes of the unnamed people: four crowd bodies, the two sailors who write the list, the two other witnesses, the
grocer and the duty guard. Their clothes follow the notes in Blender/Characters/{Crowd_Kit,Sailor_Assistants,Citizen_Witnesses}.
See cast_recipes.py for the conventions.
"""

from __future__ import annotations

import numpy as np

import cast_character as character
import cast_hair as hair
import cast_pieces as piece
from cast_recipes import CAST, face_paint
from cast_recipes_men import DARK, WARM, YOUNG, both, macros
from cast_recipes_women import AGED, SOFT, SOFT_DARK, back_plait, sari, woman_face


def stained(paint, tint, amount=0.24):
    """A panel painter with soft wear on top."""
    def both_layers(P, g):
        paint(P, g)
        for c in P.parts.values():
            c.stain(tint, amount, 0.6)
    return both_layers


def groom(W, stubble=0.25, moustache=None, scalp_kw=None, hair_kw=None, ink=("#14100f", "#2b221d"), grey=0.0, brow=0.9, beard_len=0.0, hat=None, extra=()):
    """Everyday head of a man: scalp hair (or the fringe under a turban), brows, stubble or short beard, moustache."""
    B, L = W.B, W.L
    W.hair_setup(*ink, grey=grey)
    beard = character.beard_mask(B, L, chin_depth=0.064, cheek_top=0.02)
    scalp = hair.scalp_weight(B, L, W.H, **{"nape": 0.03, "sideburn": 0.03 if hat is None else 0.012, **(scalp_kw or {})})
    face_paint(W, beard, stubble, scalp, brow=0.45, lips=("#8a4e44", 0.22), extra=extra)
    weight = scalp if hat is None else scalp * np.clip((hat["centre"][2] + 0.03 - B.world[:, 2]) / 0.02, 0, 1)
    style = dict(kind="side_part", part=0.03, length=0.055, volume=0.009, spacing=0.0057, layers=3) if hat is None else dict(
        kind="crop", length=0.02, volume=0.004, spacing=0.0052, layers=2)
    W.scalp(weight, **{**style, **(hair_kw or {})})
    W.brows(thick=brow)
    W.lashes()
    if beard_len:
        W.beard(beard, length=beard_len, spacing=0.0036, volume=0.0025, curl=0.2)
    if moustache:
        W.moustache(**{"length": 0.017, "thick": 0.95, "droop": 0.3, "reach": 1.04, "volume": 0.0025, **moustache})


# --------------------------------------------------------------------------- crowd

def dress_crowd_man(W):
    L = W.L
    waist, knee = L["waist_z"], L["knee_z"]
    W.trousers("dhoti", "#d5cbb4", piece.seams("#a99c80", hem=(0.012,), dust=0.3), hem_z=0.25, ease_thigh=0.08, ease_knee=0.24, ease_hem=0.12, gather=0.08)
    g = W.upper("kurta", "#d2c6aa", stained(piece.seams("#a08f6a", hem=(0.018,), dust=0.25), "#b09c74"), length_z=knee + 0.10, sleeve=0.95, ease=0.12,
                sleeve_ease=0.075, cuff_ease=0.07, neck="round", neck_depth=0.06, neck_half=0.074, flare=0.05, slit=waist - 0.2)
    low = L["neck_base_z"] + 0.035 - 0.062
    piece.placket(W, g, low + 0.003, low - 0.15, 0.0, 0.028, "#c9bc9e", "#a08f6a", 3, W.metal("Button", "#7a5a34", 0.5))
    gam = W.over_shoulder("gamcha", "#8a3a2c", 1, front_z=waist - 0.12, back_z=waist - 0.16, width=0.18, gather=0.64, pleats=2, h=0.0125,
                          paint=piece.checks("#c98a5a", 0.026, 0.0016, band=0.03), x_front=0.115, x_back=0.125, x_top=0.13)
    W.fringe("fringe0", gam, 0, "#8a3a2c", length=0.028, count=44)
    piece.sandals(W)
    _, info = W.turban("#c07c2c", lambda S, _i: S.stain("#92571a", 0.35, 0.55), style="pagri", height=0.020, bulge=0.012, tilt=0.18, amp=0.015, seed=205)
    groom(W, 0.32, {"droop": 0.4}, hat=info)


CAST["CrowdMan"] = dict(
    MACROS=macros(0.58, 0.55, 0.48, 0.55, 0.5, race=(0.55, 0.27, 0.18)),
    TARGETS={"head-oval": 0.25, **both(cheek_bones_incr=0.3, eye_bag_incr=0.12), "nose-point-width-incr": 0.1, "nose-hump-incr": 0.12, "chin-width-incr": 0.1},
    EYEBROW="eyebrow001", SKIN=WARM, TONE="#96623f", HEIGHT=1.70, SEED=201, DRESS=dress_crowd_man,
)


def dress_crowd_woman(W):
    L, B = W.L, W.B
    waist = L["waist_z"]
    W.upper("blouse", "#b07a2c", piece.seams("#7d5418", hem=(0.012,), cuff=(0.012,), dust=0), length_z=waist + 0.05, sleeve=0.45, ease=0.045, sleeve_ease=0.04,
            cuff_ease=0.035, neck="round", neck_depth=0.08, neck_half=0.082)

    def ground(S, _g):
        S.edges(0.03, "#a5762c", "temple", "#22423a", sides="b", span=(0.05, 0.03))
        S.stain("#557a6c", 0.22, 0.6)

    def pallu(S, _g):
        S.edges(0.028, "#a5762c", "temple", "#22423a", sides="lrt", span=(0.05, 0.03))
    sari(W, "#2f5a50", ground, pallu)
    glass = W.metal("Bangle", "#8c2f2a", 0.25)
    for side in ("Left", "Right"):
        W.bangles(side, 3, glass)
    W.hair_setup("#14100f", "#2d2420")
    scalp = hair.scalp_weight(B, L, W.H, nape=0.035, sideburn=0.006)
    woman_face(W, scalp)
    piece.bun_hair(W, scalp, radius=0.043)
    W.brows(thick=0.66, length=0.0085)
    W.lashes(length=0.0088)
    piece.bindi(W, "#8f1d1d", 0.0038)


CAST["CrowdWoman"] = dict(
    WAIST_UP=0.07,
    MACROS=macros(0.52, 0.42, 0.5, 0.5, 0.5, gender=0.0, race=(0.55, 0.25, 0.2)),
    TARGETS={"head-oval": 0.35, **both(cheek_bones_incr=0.2, eye_scale_incr=0.08), "mouth-lowerlip-volume-incr": 0.15, "nose-hump-incr": 0.08},
    EYEBROW="eyebrow010", SKIN=SOFT_DARK, TONE="#8f5d3e", HEIGHT=1.57, SEED=211, PORES=0.7, DRESS=dress_crowd_woman,
)


def dress_crowd_elder(W):
    L = W.L
    waist, knee = L["waist_z"], L["knee_z"]
    W.trousers("dhoti", "#d9d1be", piece.seams("#b3a88f", hem=(0.012,), dust=0.25), hem_z=0.22, ease_thigh=0.08, ease_knee=0.22, ease_hem=0.11, gather=0.08)
    g = W.upper("kurta", "#c5bca8", stained(piece.seams("#93886f", hem=(0.018,), dust=0.2), "#a09478"), length_z=knee + 0.02, sleeve=1.0, ease=0.14,
                sleeve_ease=0.08, cuff_ease=0.075, neck="round", neck_depth=0.055, neck_half=0.072, flare=0.06, slit=waist - 0.2)
    W.collar(g, 0.024, "#c5bca8", "#93886f", lean=0.26)
    piece.sandals(W, "#6a4226")

    def shawl(S, _g):
        S.edges(0.03, "#6d6a68", sides="lr", offset=0.012)
        S.edges(0.05, "#6d6a68", sides="bt", offset=0.03)
        S.stain("#a29d96", 0.25, 0.6)
    W.over_shoulder("shawl", "#8d8984", -1, front_z=waist - 0.24, back_z=waist - 0.28, width=0.25, gather=0.64, pleats=2, h=0.0125, paint=shawl, x_front=0.13, x_back=0.13,
                    x_top=0.15, top_width=0.13, fabric="wool")  # clear of the collar
    groom(W, 0.0, {"length": 0.021, "thick": 1.15, "droop": 0.6, "volume": 0.004}, scalp_kw=dict(hairline=0.02, temples=0.02, bald=0.35),
          hair_kw=dict(kind="swept_back", length=0.045, volume=0.005, width=0.0055, spacing=0.0044), ink=("#7d7872", "#c2bdb5"), grey=0.8, brow=1.0, beard_len=0.016)


CAST["CrowdElder"] = dict(
    MACROS=macros(0.88, 0.36, 0.34, 0.5, 0.45, race=(0.58, 0.25, 0.17)),
    TARGETS={
        "head-oval": 0.3, "head-age-incr": 0.35, **both(cheek_volume_decr=0.4, cheek_bones_incr=0.35, eye_bag_incr=0.45, eye_eyefold_down=0.4), "nose-point-down": 0.2,
        "nose-hump-incr": 0.2, "mouth-laugh-lines-in": 0.35,
    },
    EYEBROW="eyebrow001", SKIN=DARK, TONE="#8d5c40", HEIGHT=1.66, SEED=221, PORES=1.0, MOTTLING=0.09, DRESS=dress_crowd_elder,
)


def dress_crowd_child(W):
    L, B = W.L, W.B
    waist, knee = L["waist_z"], L["knee_z"]
    W.trousers("shorts", "#8a7757", piece.seams("#5d4e34", hem=(0.012,), dust=0.3), hem_z=knee - 0.06, ease_thigh=0.16, ease_knee=0.16, ease_hem=0.14, h=0.0115)
    W.upper("kurta", "#3a4a70", stained(piece.seams("#c9a659", hem=(0.012,), cuff=(0.012,), dust=0.2), "#5c6d92"), length_z=knee + 0.07, sleeve=0.62, ease=0.10,
            sleeve_ease=0.065, cuff_ease=0.065, neck="round", neck_depth=0.045, neck_half=0.056, h=0.0112, flare=0.03, slit=waist - 0.12)
    W.hair_setup("#130f0e", "#2a211d")
    scalp = hair.scalp_weight(B, L, W.H, nape=0.022, sideburn=0.004)
    woman_face(W, scalp, lips=("#9d534b", 0.25), brow=0.3)
    back_plait(W, scalp, length=0.24, radius=0.0145, turns=6, tint="#8f2f2a")
    W.brows(thick=0.42, length=0.0060, width=0.00038, spacing=0.0009)
    W.lashes(length=0.0055)


CAST["CrowdChild"] = dict(
    MACROS=macros(0.13, 0.45, 0.44, 0.5, 0.5, gender=0.3, race=(0.55, 0.22, 0.23)),
    TARGETS={"head-round": 0.15, **both(eye_scale_incr=0.1), "mouth-lowerlip-volume-incr": 0.08,
             "measure-hips-circ-decr": 0.7, "hip-scale-horiz-decr": 0.35, "measure-waist-circ-incr": 0.35},
    EYEBROW="eyebrow010", SKIN=SOFT, TONE="#94603f", HEIGHT=1.08, SEED=231, PORES=0.4, MOTTLING=0.03, DRESS=dress_crowd_child,
)


# --------------------------------------------------------------------------- the two sailors

def river_silt(W):
    """Dried silt from the soles to the calves."""
    return dict(weight=np.clip((0.24 - W.B.world[:, 2]) / 0.14, 0, 1) * W.B.visible, rgb="#c9c1b0", opacity=0.55, blur=6, rough=True)


def dress_sailor_a(W):
    L = W.L
    waist = L["waist_z"]
    W.trousers("trousers", "#a8966e", piece.seams("#756541", hem=(0.012, 0.045), dust=0.45), hem_z=0.27, ease_thigh=0.15, ease_knee=0.14, ease_hem=0.13)
    W.upper("tunic", "#cfc3a6", stained(piece.seams("#9a8a64", hem=(0.015,), dust=0.3), "#a99669", 0.3), length_z=waist - 0.17, sleeve=0.6, ease=0.12, sleeve_ease=0.08,
            cuff_ease=0.085, neck="v", neck_depth=0.12, neck_half=0.078)
    piece.cord_belt(W, waist - 0.035, "#8c7142", radius=0.005, knot_x=-0.04, hang=0.24)
    extra = [river_silt(W)]
    groom(W, 0.4, {"thick": 0.75}, hair_kw=dict(curl=0.3, length=0.06), extra=extra)
    piece.head_band(W, "#9a5248", L["brow_top"] + 0.042, W.H.ear_top - 0.004, 0.03, (0.10, 0.13))
    # The reed pen he keeps behind his right ear.
    ear = L["ears"][L["ears"][:, 0] < 0]
    top = np.array([ear[:, 0].min() + 0.004, ear[:, 1].mean(), ear[:, 2].max() + 0.004])
    s = np.linspace(-0.05, 0.075, 9)
    W.tube("reedpen", top + np.outer(s, [0.05, -0.96, 0.14]), 0.0028, W.plain_matter("Reed", "#b08a4a", 0.7), bone="Head")


CAST["SailorA"] = dict(
    MACROS=macros(0.46, 0.62, 0.36, 0.6, 0.52, race=(0.5, 0.32, 0.18)),
    TARGETS={"head-rectangular": 0.2, **both(cheek_bones_incr=0.4, cheek_volume_decr=0.25), "chin-bones-incr": 0.25, "nose-hump-incr": 0.15,
             **both(upperarm_muscle_incr=0.2, lowerarm_muscle_incr=0.25)},
    EYEBROW="eyebrow009", SKIN=YOUNG, TONE="#875636", HEIGHT=1.76, SEED=241, DRESS=dress_sailor_a,
)


def dress_sailor_b(W):
    L, B = W.L, W.B
    waist, knee = L["waist_z"], L["knee_z"]
    W.trousers("shorts", "#5f5a50", piece.seams("#3f3b34", hem=(0.012,), dust=0.4), hem_z=knee - 0.02, ease_thigh=0.14, ease_knee=0.14, ease_hem=0.13)

    def lungi(S, _g):
        S.edges(0.02, "#93a0b8", sides="b", offset=0.012)
        S.stain("#4c5b80", 0.3, 0.55)
    W.skirt("lungi", "#2f3c5e", lungi, top_z=waist - 0.03, hem_z=knee - 0.02, top_girth=0.98, hem_girth=1.25, pleats=9, extra=0.012, frames=46)
    W.upper("vest", "#3f7a74", stained(piece.seams("#285450", hem=(0.012,), cuff=(0.01,), dust=0.25), "#7faea6", 0.24), length_z=waist - 0.13, armhole=True,
            ease=0.10, neck="v", neck_depth=0.13, neck_half=0.08)
    W.tuck_under("lungi", "vest", gap=0.005)
    piece.cord_belt(W, waist - 0.03, "#6a4d70", radius=0.004, knot_x=0.05, hang=0.2)
    W.over_shoulder("neckcloth", "#c9832f", 1, front_z=waist + 0.035, back_z=waist + 0.02, width=0.17, gather=0.64, h=0.0125, pleats=2,
                    paint=piece.checks("#e6bd72", 0.02, 0.0014), x_front=0.115, x_back=0.125, x_top=0.13)
    W.hair_setup("#14100f", "#2b221d")
    scalp = hair.scalp_weight(B, L, W.H, nape=0.035, sideburn=0.006)
    beard = character.beard_mask(B, L, chin_depth=0.064, cheek_top=0.018)
    face_paint(W, beard, 0.2, scalp, brow=0.45, lips=("#8a4e44", 0.22), extra=[river_silt(W)])
    piece.bun_hair(W, scalp, radius=0.03)
    W.brows(thick=0.72)
    W.lashes()


CAST["SailorB"] = dict(
    MACROS=macros(0.5, 0.7, 0.6, 0.5, 0.48, race=(0.48, 0.32, 0.2)),
    TARGETS={"head-round": 0.2, **both(cheek_volume_incr=0.12, cheek_bones_incr=0.2, upperarm_muscle_incr=0.25), "nose-point-width-incr": 0.15, "chin-width-incr": 0.15},
    EYEBROW="eyebrow001", SKIN=YOUNG, TONE="#7f5033", HEIGHT=1.67, SEED=251, DRESS=dress_sailor_b,
)


# --------------------------------------------------------------------------- the two other witnesses

def dress_witness_a(W):
    L = W.L
    waist, knee = L["waist_z"], L["knee_z"]
    W.trousers("pyjama", "#b9a680", piece.seams("#86754f", hem=(0.015,), dust=0.25), hem_z=0.11, ease_thigh=0.16, ease_knee=0.13, ease_hem=0.10)
    g = W.upper("angarkha", "#3d4c6c", stained(piece.seams("#7e8cab", hem=(0.018,), dust=0.2), "#6476a0"), length_z=knee - 0.02, sleeve=1.0, ease=0.12, sleeve_ease=0.07,
                cuff_ease=0.06, neck="v", neck_depth=0.10, neck_half=0.072, flare=0.08, slit=waist - 0.22)
    low = L["neck_base_z"] + 0.035 - 0.112
    W.applied("wrap", g, [[0.004, low + 0.004], [-0.05, low - 0.05], [-0.095, low - 0.11], [-0.105, waist + 0.035]], 0.026, "#2e3a55", "#7e8cab")
    W.applied("wrap_low", g, [[-0.105, waist - 0.046], [-0.103, (waist + knee) / 2], [-0.10, knee]], 0.026, "#2e3a55", "#7e8cab")  # not over the sash
    W.sash("sash", "#8f4a2c", z=waist, height=0.085, folds=5, bulge=0.010, ends=-70, end_length=0.36, end_width=0.16, seed=26)
    piece.sandals(W)
    _, info = W.turban("#96502f", lambda S, _i: S.stain("#6e3820", 0.35, 0.55), style="pagri", height=0.020, bulge=0.012, tilt=0.18, amp=0.015, seed=265)
    W.turban_tail("#96502f", info, 0.17, 0.065, 0.01)
    groom(W, 0.2, {"length": 0.019, "curl": 0.4}, hat=info)


CAST["WitnessA"] = dict(
    WAIST_UP=0.06,
    MACROS=macros(0.58, 0.48, 0.34, 0.68, 0.6, race=(0.62, 0.2, 0.18)),
    TARGETS={"head-oval": 0.45, "head-scale-horiz-decr": 0.12, **both(cheek_bones_incr=0.35, cheek_volume_decr=0.3), "nose-scale-vert-incr": 0.2, "nose-hump-incr": 0.2,
             "chin-height-incr": 0.12},
    EYEBROW="eyebrow009", SKIN=WARM, TONE="#a06c4a", HEIGHT=1.79, SEED=261, DRESS=dress_witness_a,
)


def dress_witness_b(W):
    L, B = W.L, W.B
    waist = L["waist_z"]
    W.trousers("pyjama", "#4b4744", piece.seams("#2f2c2a", hem=(0.015,), dust=0.3), hem_z=0.10, ease_thigh=0.08, ease_knee=0.20, ease_hem=0.15)
    g = W.upper("kurta", "#a45a35", stained(piece.seams("#743c20", hem=(0.018,), dust=0.25), "#c98a62"), length_z=waist - 0.26, sleeve=0.92, ease=0.13, sleeve_ease=0.08,
                cuff_ease=0.075, neck="round", neck_depth=0.06, neck_half=0.074, flare=0.02, slit=waist - 0.18)
    low = L["neck_base_z"] + 0.035 - 0.062
    piece.placket(W, g, low + 0.003, low - 0.14, 0.0, 0.028, "#a45a35", "#743c20", 3, W.metal("Button", "#5a4028", 0.5))
    W.over_shoulder("shawl", "#5d6a42", -1, front_z=waist - 0.16, back_z=waist - 0.2, width=0.21, gather=0.64, pleats=2, h=0.0125,
                    paint=lambda S, _g: (S.edges(0.02, "#8d9a6c", sides="lrbt", offset=0.018), S.stain("#7d8a60", 0.24, 0.6)), x_front=0.12, x_back=0.12, x_top=0.125,
                    fabric="wool")
    W.juttis("#5a4632", "#8a7252", part="shoe", point=0.012, curl=0.006)
    W.hair_setup("#14100f", "#2b221d", grey=0.05)
    scalp = hair.scalp_weight(B, L, W.H, nape=0.035, sideburn=0.006)
    face_paint(W, None, 0.0, scalp, brow=0.42, lips=("#8f5048", 0.26))
    piece.bun_hair(W, scalp, radius=0.036)
    W.brows(thick=0.64)
    W.lashes()


CAST["WitnessB"] = dict(
    MACROS=macros(0.6, 0.5, 0.64, 0.48, 0.46, gender=0.75, race=(0.55, 0.25, 0.2)),
    TARGETS={"head-round": 0.3, "head-fat-incr": 0.15, **both(cheek_volume_incr=0.25, eye_bag_incr=0.15), "nose-point-width-incr": 0.15, "chin-width-incr": 0.15},
    EYEBROW="eyebrow001", SKIN=AGED, TONE="#91603f", HEIGHT=1.63, SEED=271, DRESS=dress_witness_b,
)


# --------------------------------------------------------------------------- grocer

def dress_grocer(W):
    L = W.L
    waist, knee = L["waist_z"], L["knee_z"]
    W.trousers("dhoti", "#ddd5c2", piece.seams("#b3a78c", hem=(0.012,), dust=0.2), hem_z=0.22, ease_thigh=0.11, ease_knee=0.26, ease_hem=0.12, gather=0.09)
    g = W.upper("kurta", "#8fa08a", stained(piece.seams("#5f7059", hem=(0.018,), dust=0.2), "#b4c0ac"), length_z=knee + 0.14, sleeve=0.86, ease=0.13, sleeve_ease=0.085,
                cuff_ease=0.08, neck="round", neck_depth=0.06, neck_half=0.076, flare=0.05, slit=waist - 0.2)
    low = L["neck_base_z"] + 0.035 - 0.062
    piece.placket(W, g, low + 0.003, low - 0.16, 0.0, 0.03, "#8fa08a", "#5f7059", 4, W.metal("Button", "#b08a4c", 0.45))
    W.over_shoulder("gamcha", "#d9cdb0", 1, front_z=waist - 0.08, back_z=waist - 0.12, width=0.17, gather=0.64, pleats=2, h=0.0125, paint=piece.checks("#a5483a", 0.024, 0.0016, band=0.03),
                    x_front=0.12, x_back=0.125, x_top=0.135)
    piece.sandals(W)
    groom(W, 0.18, {"length": 0.016, "thick": 1.1, "droop": 0.2}, scalp_kw=dict(hairline=0.02, temples=0.02, bald=0.5), hair_kw=dict(kind="swept_back", length=0.04),
          grey=0.25)


CAST["Grocer"] = dict(
    MACROS=macros(0.66, 0.42, 0.72, 0.5, 0.48, race=(0.62, 0.2, 0.18)),
    TARGETS={"head-round": 0.35, "head-fat-incr": 0.25, **both(cheek_volume_incr=0.3, eye_bag_incr=0.25), "neck-double-incr": 0.2, "nose-point-width-incr": 0.12,
             "stomach-pregnant-incr": 0.12},
    EYEBROW="eyebrow001", SKIN=WARM, TONE="#a5704e", HEIGHT=1.67, SEED=281, DRESS=dress_grocer,
)
