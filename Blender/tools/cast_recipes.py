"""Recipes of the human cast: face and body, skin, hair and clothes of each character.

Each entry of CAST is read by cast_build.py. Colours are sRGB hex, lengths metres, x > 0 is the character's left.
The reference picture of each character is Blender/Characters/<Name>_MPFB/<Name>_Concept.jpg (Vikram: Characters/Vikram).
"""

from __future__ import annotations

import math

import numpy as np

import cast_character as character
import cast_garments as gar

CAST = {}


def hollows(B, mask, reach=0.022, rays=48):
    """How deep each vertex of `mask` sits in a hollow (0 open, 1 deep): the share of short rays that meet the body again."""
    from mathutils import Vector  # pylint: disable=import-outside-toplevel
    rng = np.random.default_rng(3)
    dirs = rng.normal(size=(rays, 3))
    dirs /= np.linalg.norm(dirs, axis=1, keepdims=True)
    out = np.zeros(len(B.world))
    for i in np.flatnonzero(mask):
        n, p = B.normals[i], B.world[i]
        d = dirs * np.where(dirs @ n < 0, -1, 1)[:, None] + 0.35 * n
        start = Vector(p + n * 0.0012)
        out[i] = np.mean([B.bvh.ray_cast(start, Vector(v), reach)[0] is not None for v in d])
    return np.clip((out - 0.30) / 0.45, 0, 1)


def face_paint(W, beard=None, stubble=0.0, scalp=None, scalp_ink="#1d1613", brow=0.45, lips=("#8a4a42", 0.18), extra=(), parted=False):
    """Skin layers every face needs: shade of the hair roots, brow bed, lip colour."""
    B = W.B
    amount = getattr(W.cfg, "AGE_LINES", None)
    if amount is None:
        amount = float(np.clip((W.cfg.MACROS["age"] - 0.52) * 1.9, 0, 0.9)) * (0.6 if W.cfg.MACROS["gender"] < 0.5 else 1.0)
    if W.cfg.FACE_MARKS:  # lines, moles, brows and stubble come from the portrait itself
        import cast_portrait  # pylint: disable=import-outside-toplevel
        W.cfg.TONE = cast_portrait.portrait_skin(B, character.work_dir(W.cfg), W.name, W.cfg.FACE_MARKS, getattr(W.cfg, "FACE_TONE", None))
        cast_portrait.shade_eyes(B, W.tex / f"{W.name}_Eye.png")
        brow, lips, stubble = 0, None, 0
        if scalp is not None:  # no hair on pictured bare skin
            import cast_hair  # pylint: disable=import-outside-toplevel
            scalp *= 1 - np.clip(B.portrait_cover * 1.3, 0, 1)
            scalp[:] = cast_hair.one_piece(B, scalp)
    elif amount > 0.02:
        import cast_age  # pylint: disable=import-outside-toplevel
        cast_age.age(B, W.L, W.H, character.work_dir(W.cfg), W.name, amount, getattr(W.cfg, "SEED", 5))
    z, ax = B.world[:, 2], np.abs(B.world[:, 0])
    layers = [dict(weight=hollows(B, B.group("ears") & B.visible), rgb="#36160c", opacity=0.62, blur=2.0, matte=False)]
    import cast_hair as hair_  # pylint: disable=import-outside-toplevel
    import cast_fabric as fab  # pylint: disable=import-outside-toplevel
    shaved = hair_.scalp_weight(B, W.L, W.H, nape=0.06, sideburn=0.05)  # the scans have a pale shaved scalp: give it the skin tone
    shaved = np.clip(gar.diffuse(shaved, B.edges, 5, keep=0.4) * 2.2, 0, 1) * B.visible * (1 - getattr(B, "portrait_cover", 0))
    layers.append(dict(weight=shaved, rgb=fab.skin_tone(W.cfg.TONE, 1.0 if W.cfg.FACE_MARKS else 0.8), opacity=0.8, blur=14, matte=False))
    if scalp is not None:
        shade = np.clip(scalp * 1.15, 0, 1)
        if parted:  # bare skin shows in the parting
            shade = shade * np.where(B.world[:, 1] < W.H.back_y - 0.05, np.clip(np.abs(B.world[:, 0]) / 0.006, 0.12, 1), 1)
        layers.append(dict(weight=shade, rgb=scalp_ink, opacity=0.86, blur=3 if parted else 7))
    if beard is not None and stubble:
        layers.append(dict(weight=beard, rgb=scalp_ink, opacity=stubble, blur=6, hair=True))
    if brow:
        import bpy  # pylint: disable=import-outside-toplevel,unused-import
        src = next(o for k, o in B.parts.items() if "eyebrow" in k)
        pts = np.array([src.matrix_world @ v.co for v in src.data.vertices])
        near = np.zeros(len(B.world))
        cand = np.flatnonzero(B.visible & (z > pts[:, 2].min() - 0.01) & (z < pts[:, 2].max() + 0.01) & (B.world[:, 1] < pts[:, 1].max() + 0.01))
        for i in cand:
            near[i] = np.clip(1 - np.linalg.norm(pts - B.world[i], axis=1).min() / 0.0055, 0, 1)
        layers.append(dict(weight=near, rgb=scalp_ink, opacity=brow, blur=4, matte=False))
    if lips:
        layers.append(dict(weight=(B.group("lips") & B.visible).astype(float), rgb=lips[0], opacity=lips[1], blur=4, matte=False))
    layers += list(extra)
    import cast_wardrobe as wardrobe  # pylint: disable=import-outside-toplevel
    wardrobe.paint_skin_layers(B, W.tex, layers)
    del ax


# --------------------------------------------------------------------------- Vikram

INDIGO, INDIGO_DARK, THREAD = "#302f3d", "#262532", "#a8713f"
MAROON, GOLD = "#5a2a26", "#a2753c"


def dress_vikram(W):
    L, Me = W.L, W.Me
    waist = L["waist_z"]
    knee = L["knee_z"]

    # Dhoti-cut trousers: cream handloom, washed-out rust along the inner leg.
    def dhoti(P, g):
        def leg(_name, c):
            inner = np.exp(-((np.abs(c.x) - 0.035) / 0.075) ** 2) * np.clip((Me.crotch_z - 0.04 - c.z) / 0.1, 0, 1)
            c.blend(inner, "#a45c45", 0.9, 0, 0.6)
        P.each(leg)
        P.hem_dust(amount=0.35, height=0.2)
        P.edge("hem", 0.012, None, "#8d7a58", at=(0.008,))
    W.trousers("dhoti", "#c6b189", dhoti, hem_z=0.135, ease_thigh=0.05, ease_knee=0.42, ease_hem=0.045, gather=0.06, swags=0.024, fabric="cotton",
               canvas=dict(mottling=0.24, fade=0.1))

    # Skirts of the angarkha, two tiers, the lower one a hand longer.
    def tier(S, g):
        S.edges(0.0, None, sides="b", stitch=THREAD, at=(0.012, 0.03))
        S.edges(0.028, INDIGO_DARK, sides="b", offset=0.0)
        S.edges(0.0, None, sides="b", stitch=THREAD, at=(0.012, 0.026))
        S.stain("#7a6a58", 0.18, 0.66)
    W.skirt("undertier", INDIGO_DARK, tier, top_z=waist - 0.01, hem_z=knee - 0.200, top_girth=1.0, hem_girth=1.75, pleats=20, extra=0.006,
            self_collision=False, flutes=0.008, canvas=dict(slub=2.2, mottling=0.24))
    W.skirt("overtier", INDIGO, tier, top_z=waist - 0.002, hem_z=knee - 0.115, top_girth=1.1, hem_girth=2.15, pleats=17, extra=0.010, flutes=0.024,
            canvas=dict(slub=2.2, mottling=0.24))

    # Bodice with crossed front.
    def bodice(P, g):
        P.edge("shoulder", 0.0, None, THREAD, at=(0.004,))
        P.edge("cuff", 0.05, INDIGO_DARK, THREAD, at=(0.006, 0.026, 0.046))
        P.edge("side", 0.0, None, "#5a5468", at=(0.006,))
        for part, c in P.parts.items():  # armhole seams
            arm = np.array([[0.178, L["neck_base_z"] + 0.03], [0.172, L["neck_base_z"] - 0.05], [0.158, L["neck_base_z"] - 0.12], [0.168, L["LeftArm"][2] - 0.10]])
            P.line(arm, 0.0, None, THREAD, part, mirror=True, sides=False)
            c.stain("#6e6a7c", 0.2, 0.62)
    g = W.upper("angarkha", INDIGO, bodice, length_z=waist - 0.07, sleeve=0.98, ease=0.06, sleeve_ease=0.055, cuff_ease=0.04, neck="v", neck_depth=0.135,
                neck_half=0.070, fabric="cotton", below=waist, canvas=dict(slub=2.2, mottling=0.26, creased=1.8))
    W.cinch(waist)
    base_z = L["neck_base_z"] + 0.035
    low = base_z - 0.135
    wrap = np.array([[0.052, low + 0.085], [0.022, low + 0.022], [-0.030, low - 0.030], [-0.080, low - 0.072], [-0.112, low - 0.098], [-0.120, low - 0.125], [-0.12, waist - 0.01]])
    W.applied("wrap", g, wrap, 0.036, INDIGO, THREAD)
    W.collar(g, 0.036, INDIGO, THREAD, lean=0.2, stand=0.0, smooth=1)

    def on(x, z):
        p = g.at(x, z)
        q = g.at(x + 0.02, z) - g.at(x - 0.02, z)
        n = np.cross(q, [0, 0, 1.0])
        return p + n / np.linalg.norm(n) * 0.004, n
    W.ties([on(-0.120, low - 0.100), on(-0.124, (low - 0.11 + waist) / 2 + 0.005)], "#4a4046", g)

    # Brocade over the left shoulder, held by the belt.
    def brocade(S, g):
        w = S.size_m[0]
        mid = ((S.x > w * 0.30) & (S.x < w * 0.70)).astype(float)
        S.motif("vine", GOLD, mid, span=(w * 0.16, w * 0.19), x=S.x - w * 0.27, raise_=0.0005)
        S.motif("buti", GOLD, mid, span=(w * 0.115, w * 0.10), x=S.x - w * 0.27, opacity=0.75)
        S.stain("#8a5a34", 0.3, 0.5, cells=(8, 12))
        for off, width in ((0.0, w * 0.135), (w * 0.15, w * 0.13)):
            S.edges(width, "#a87a40", "geo", "#5f3a1d", sides="lr", offset=off, span=(0.05, 0.034))
        S.edges(0.055, "#a87a40", "geo", "#5f3a1d", sides="bt", offset=0.004, span=(0.05, 0.034))
        S.edges(0.02, "#a87a40", "temple", "#5f2a24", sides="bt", offset=0.066, span=(0.05, 0.03))
    s = W.over_shoulder("brocade", "#642c2a", 1, front_z=knee + 0.06, back_z=knee + 0.17, width=0.29, gather=0.84, pleats=2, paint=brocade, x_front=0.112,
                        x_back=0.115, x_top=0.182, x_waist=0.062, top_width=0.130, pin_waist=True, detail="Silk", roughness=0.7, fabric="cotton")
    W.press_under("angarkha", "brocade")
    W.press_under("wrap", "brocade", offset=0.0065)
    side = float(L["hips"][1])  # the belt holds the brocade in front; behind, the brocade hangs over it
    W.hold("brocade", "angarkha", waist, where=lambda p: p[:, 1] < side)
    W.fringe("tassels", s, 0, "#a5733a", length=0.035, tassel=7)

    # Hammered brass belt with a flower buckle.
    import cast_fabric as fab  # pylint: disable=import-outside-toplevel
    S = fab.Sheet((0.95, 0.06), "#7d5a30", (2048, 256), seed=5, slub=0.0, mottling=0.5, fade=0.35)
    S.motif("geo", "#c39a57", 1.0, span=(0.032, 0.032), raise_=0.0009)
    S.edges(0.006, "#b98f4e", sides="bt")
    S.stain("#2c2016", 0.55, 0.5, cells=(3, 30))
    W.belt("belt", waist, 0.056, S.save("Vikram_Belt", W.tex, strength=1.6), roughness=0.42, metallic=0.75, offset=0.006)
    W.tuck_under("brocade", "belt", gap=0.003, where=lambda p: (p[:, 1] < side) & (np.abs(p[:, 2] - waist) < 0.045))
    W.tuck_under("belt", "brocade", gap=0.004, where=lambda p: p[:, 1] >= side)
    brass = W.metal("Brass", "#7c5535", 0.5)
    p, n = gar.surface_point(W.bvhs, (0.004, -1.0, waist), (0, 1, 0), 0.005)
    W.rigid(gar.medallion_mesh(W.id("buckle"), p, (0, -1, 0.02), 0.044, brass, W.B.coll), "Spine")

    W.juttis("#4c2c22", "#96683c")

    # Groom.
    W.hair_setup("#1b1310", "#47342a", grey=0.02)
    beard = character.beard_mask(W.B, L, chin_depth=0.062, cheek_top=0.026, sideburn_drop=0.0)
    import cast_hair as hair  # pylint: disable=import-outside-toplevel
    scalp = hair.scalp_weight(W.B, L, W.H, nape=0.05, sideburn=0.03)
    face_paint(W, beard, 0.62, scalp, brow=0.45, lips=("#8f5044", 0.4))

    def stripes(S, info):  # a few lines of gold running stitch along every third wrap
        k, q, along = info["wrap"]
        for at, wide in ((-0.34, 0.02), (-0.22, 0.032), (-0.1, 0.02)):
            line = np.clip((wide - np.abs(q - at)) / 0.012, 0, 1) * (k % 3 == 1)
            S.blend(line * np.clip(1.5 + 3 * np.sin(along * 210), 0, 1), "#b08a55", 0.7, 0.0003, 0.4)
        S.stain("#142a32", 0.4, 0.5)
        S.stain("#4d6468", 0.25, 0.6, cells=(9, 9))
    turban, info = W.turban("#1f3842", stripes, style="royal", height=-0.006, bulge=0.024, tilt=0.26, amp=0.023, peak=0.15, folds=(5, 6), shade=0.85, seed=9, drop=0.058, canvas=dict(slub=2.2, mottling=0.3))
    front = info["points"]
    p, n = gar.surface_point([W.bvhs[-1]], (0.058, -1.0, info["centre"][2] + 0.086), (0, 1, 0), 0.0)
    around = [gar.surface_point([W.bvhs[-1]], (0.058 + dx, -1.0, info["centre"][2] + 0.086 + dz), (0, 1, 0), 0.0)[0]
              for dx, dz in ((-0.02, 0), (0.02, 0), (0, -0.02), (0, 0.02))]
    n = np.cross(around[1] - around[0], around[3] - around[2])  # lie flat on the cloth, not on one fold
    n /= np.linalg.norm(n)
    p = np.mean(around, axis=0) + n * 0.002
    W.rigid(gar.medallion_mesh(W.id("medallion"), p, n, 0.0185, brass, W.B.coll), "Head")
    del front, turban
    brim = info["centre"][2]
    low_hair = scalp * np.clip((brim + 0.03 - W.B.world[:, 2]) / 0.02, 0, 1)
    low_hair = np.where(low_hair < 0.4, 0, low_hair)  # no lone strands at the temples
    W.scalp(low_hair, kind="wavy_back", length=lambda q: np.where(q[:, 1] < W.H.ear_y + 0.01, 0.034, 0.056), curl=1.25, curl_turns=1.7, volume=0.013, spacing=0.0042, layers=3,
            width=0.0060, lock=0.012, clump=0.7)
    W.brows(thick=0.74, length=0.012, width=0.0024, spacing=0.0018)
    W.lashes()
    W.beard(beard, length=0.010, chin_extra=0.005, spacing=0.0029, volume=0.0026, curl=0.15, width=0.0042)
    W.moustache(length=0.021, thick=1.5, curl=0.6, droop=0.18, reach=1.08, volume=0.004, gap=0.0)


CAST["Vikram"] = dict(
    SLIM_SLEEVES=0.45, FRONT=(0.51, 1.24, 1.08), NECK=0.018, FACE_SIZE=0.056,
    SHOULDERS=0.252, MOUSTACHE=dict(length=0.012, volume=0.0034, loose=1.1, spacing=0.00066, width=0.0006),
    SWATCH={INDIGO: (60, 740, 200, 900), INDIGO_DARK: (30, 850, 150, 990), "#1f3842": (330, 60, 420, 150, 1.12)},
    MACROS={"gender": 1.0, "age": 0.66, "muscle": 0.6, "weight": 0.42, "proportions": 0.8, "height": 0.6, "cupsize": 0.5, "firmness": 0.5,
            "race": {"caucasian": 0.62, "african": 0.18, "asian": 0.2}},
    TARGETS={
        "head-oval": 0.55, "head-scale-horiz-decr": 0.2, "head-scale-depth-decr": 0.12,
        "l-cheek-bones-incr": 0.45, "r-cheek-bones-incr": 0.42, "l-cheek-volume-decr": 0.35, "r-cheek-volume-decr": 0.35,
        "l-cheek-inner-decr": 0.2, "r-cheek-inner-decr": 0.2,
        "chin-prominent-incr": 0.22, "chin-width-decr": 0.08, "chin-height-incr": 0.15, "chin-bones-incr": 0.45,
        "nose-hump-incr": 0.32, "nose-scale-vert-incr": 0.22, "nose-point-width-decr": 0.22, "nose-width2-decr": 0.12,
        "nose-trans-forward": 0.1, "nose-point-down": 0.12,
        "l-eye-eyefold-down": 0.35, "r-eye-eyefold-down": 0.32, "l-eye-height2-decr": 0.15, "r-eye-height2-decr": 0.15,
        "l-eye-push1-in": 0.25, "r-eye-push1-in": 0.25, "l-eye-bag-incr": 0.4, "r-eye-bag-incr": 0.36,
        "eyebrows-trans-down": 0.35, "eyebrows-angle-down": 0.32, "eyebrows-trans-forward": 0.3,
        "mouth-upperlip-volume-decr": 0.25, "mouth-lowerlip-volume-decr": 0.12, "mouth-laugh-lines-in": 0.35, "mouth-angles-up": 0.22, "mouth-scale-horiz-incr": 0.06,
        "neck-scale-horiz-incr": 0.15,
        "torso-vshape-incr": 0.2, "measure-shoulder-dist-decr": 0.3, "measure-waist-circ-decr": 0.15,
        "l-ear-scale-decr": 0.1, "r-ear-scale-decr": 0.1,
    },
    EYEBROW="eyebrow009",
    SKIN={"middleage_african_male": 0.85, "young_asian_male": 0.15},
    TONE="#a9714f", HEIGHT=1.84, SEED=11, DRESS=dress_vikram, WAIST_UP=0.07, PORES=1.4, DYE=0.9, MOTTLING=0.09, HEAD_SIZE=0.2, NARROW=0.1,
)

_ = math
