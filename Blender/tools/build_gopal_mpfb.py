"""Gopal the boatman on the MPFB base: body and face, work clothes, groom, dry river silt, Hindi visemes,
Unity export.

Design source: the approved Gopal asset (Blender/Characters/Gopal, README and renders). A boatman in his
mid-thirties with a rower's shoulders and forearms; broad cheekbones and jaw, a thin moustache in two
parts, near-black hair swept back under a turquoise cloth headband, a small brass hoop in the right ear.
A sun-faded teal short-sleeved kurta with a V neck, bound edges and three toggles; loose khaki pyjama to
mid-calf with turned hems; a brown cotton waist wrap knotted at his left; an ochre gamchha over the left
shoulder; barefoot, with dry river silt on the feet.

    blender --background --factory-startup --python-exit-code 1 --python Blender/tools/build_gopal_mpfb.py -- --stage body
    ... --stage dress, --stage render (inside gpu_lock.py), --stage export
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cast_mpfb as cast  # noqa: E402
import cast_character as character  # noqa: E402
import cast_garments as gar  # noqa: E402

ROOT = cast.ROOT
NAME = "Gopal"
OUT_DIR = ROOT / "Blender" / "Characters" / "Gopal_MPFB"
BODY_BLEND = OUT_DIR / "Gopal_MPFB_Body.blend"
FULL_BLEND = OUT_DIR / "Gopal_MPFB.blend"
TEXTURES = ROOT / "Unity" / "Assets" / "Art" / "Characters" / "Gopal" / "Textures"
TEXTURE_SET = "Gopal_"

MACROS = {
    "gender": 1.0, "age": 0.57, "muscle": 0.75, "weight": 0.5, "proportions": 0.62, "height": 0.55,
    "cupsize": 0.5, "firmness": 0.5, "race": {"caucasian": 0.5, "african": 0.3, "asian": 0.2},
}
TARGETS = {
    # Broad, square face: wide cheekbones and jaw, a slightly broad nose, a full lower lip.
    "head-square": 0.35, "head-scale-horiz-incr": 0.06, "forehead-scale-vert-decr": 0.1,
    "l-cheek-bones-incr": 0.55, "r-cheek-bones-incr": 0.55, "l-cheek-volume-incr": 0.12, "r-cheek-volume-incr": 0.12,
    "chin-width-incr": 0.25, "chin-bones-incr": 0.4, "chin-prominent-incr": 0.1, "chin-height-decr": 0.05,
    "nose-point-width-incr": 0.08, "nose-scale-vert-decr": 0.05,
    # Eyes narrowed against the sun on the water.
    "l-eye-height2-decr": 0.14, "r-eye-height2-decr": 0.14, "l-eye-bag-incr": 0.1, "r-eye-bag-incr": 0.1,
    "l-eye-eyefold-down": 0.2, "r-eye-eyefold-down": 0.2,
    "eyebrows-trans-down": 0.15, "eyebrows-trans-forward": 0.2,
    "mouth-scale-horiz-incr": 0.1, "mouth-lowerlip-volume-incr": 0.2, "mouth-upperlip-volume-incr": 0.05,
    # A rower's build.
    "neck-scale-horiz-incr": 0.25, "measure-neck-circ-incr": 0.2,
    "torso-vshape-incr": 0.3, "measure-shoulder-dist-incr": 0.2, "torso-muscle-pectoral-incr": 0.25,
    "torso-muscle-dorsi-incr": 0.3,
    "l-upperarm-muscle-incr": 0.35, "r-upperarm-muscle-incr": 0.35, "l-lowerarm-muscle-incr": 0.35,
    "r-lowerarm-muscle-incr": 0.35, "l-lowerleg-muscle-incr": 0.2, "r-lowerleg-muscle-incr": 0.2,
}
EYEBROW = "eyebrow001"
SKIN = "young_african_male/young_african_male.mhmat"
SKIN_TINT = {"painted_skin": TEXTURES / "Gopal_Skin.png",
             "painted_eye": TEXTURES / "Gopal_Eye.png",
             "grade": {"lift": 1.28, "warmth": (1.08, 0.98, 0.84), "smooth": 3}}
HEIGHT = 1.78
SKIN_TUNE = {"roughness": 0.64, "sss": 0.08, "specular": 0.3}
BROWS = ((0.018, 0.014, 0.011), 0.45)
LASHES = ((0.012, 0.009, 0.008), 1.4)
EXPORT_BROWS = ((0.075, 0.058, 0.048), 0.45)
EXPORT_LASHES = ((0.05, 0.038, 0.032), 1.4)
PYJAMA_HEM = 0.28  # metres above the floor, mid-calf
SILT = (0.5, 0.43, 0.34)
RNG = np.random.default_rng(1902)


def log(*parts):
    print("[gopal]", *parts, flush=True)


def materials():
    tex = TEXTURES
    return {
        "teal": cast.image_material("Gopal_Kurta", tex / "Gopal_Kurta_Teal.png", 0.9, normal_strength=0.12, specular=0.22),
        "trim": cast.image_material("Gopal_Trim", tex / "Gopal_Trim.png", 0.88, normal_strength=0.25, specular=0.22),
        "pyjama": cast.image_material("Gopal_Pyjama", tex / "Gopal_Pyjama.png", 0.93, normal_strength=0.1, specular=0.2),
        "gamchha": cast.image_material("Gopal_Gamchha", tex / "Gopal_Gamchha.png", 0.9, normal_strength=0.1, specular=0.2),
        "band": cast.image_material("Gopal_Headband", tex / "Gopal_Headband.png", 0.88, normal_strength=0.12, specular=0.22),
        "waist": cast.image_material("Gopal_Waist", tex / "Gopal_Waist.png", 0.92, normal_strength=0.15, specular=0.18),
        "hair": cast.image_material("Gopal_Hair", tex / "Gopal_Hair.png", 0.84, normal_strength=0.15, specular=0.14),
        "brass": cast.image_material("Gopal_Brass", tex / "Gopal_Brass.png", 0.36, metallic=0.85, normal_strength=0.4),
    }


# --------------------------------------------------------------------------- costume

def kurta(B, L, M):
    """Short-sleeved kurta to the hips with a V neck, bound edges, a placket and three toggles."""
    w = B.world
    x, y, z = w[:, 0], w[:, 1], w[:, 2]
    hem_z = float(L["hips"][2]) + 0.045
    torso = B.weights("Hips", "Spine", "Spine1", "Spine2", "LeftShoulder", "RightShoulder", "Neck")
    upper = B.weights("LeftArm", "RightArm")
    sleeve = np.zeros(len(w), bool)
    for side, sign in (("Left", 1), ("Right", -1)):
        sleeve |= (np.sign(x) == sign) & (gar.arm_t(L, w, side) < 0.48)
    apex_z = L["neck_base_z"] - 0.11
    v_half = 0.055 * np.clip((z - apex_z) / (L["neck_base_z"] - apex_z), 0, 1) + 0.004
    v_cut = (y < float(L["spine2"][1]) - 0.03) & (z > apex_z) & (np.abs(x) < v_half)
    select = B.visible & (((torso > 0.45) & (z > hem_z)) | ((upper > 0.3) & sleeve)) & (z < L["neck_base_z"]) & ~v_cut
    select &= B.hands() < 0.2
    offset = np.where(upper > torso, 0.02, 0.013)
    shell = gar.body_shell(B, "Gopal.kurta", select, offset, M["teal"], smooth=10, clearance=0.008)
    pieces = [shell]
    for loop in gar.boundary_loops(shell):
        c = loop.mean(axis=0)
        if abs(c[0]) < 0.1 and c[2] > L["neck_base_z"] - 0.16:
            pieces.append(gar.neckline_band(B, loop, "Gopal.kurta_neckline", M["trim"], width=0.02, lift=0.005, smooth=8))
        elif abs(c[0]) > 0.15 and c[2] > hem_z + 0.15:
            side = "Left" if c[0] > 0 else "Right"
            axis = L[side + "Arm"] - L[side + "ForeArm"]
            pieces.append(gar.band_along(f"Gopal.kurta_sleeve_{side[0]}", gar.smooth_loop(loop, 4), 0.028, 0.004,
                                         M["trim"], B.coll, closed=True, axis=axis, shift=0.012))
    bpy.context.view_layer.update()
    bvh = gar.object_bvh(shell)
    placket, pts = gar.front_trim(B, "Gopal.kurta_placket", [bvh], 0.0, 0.0, apex_z + 0.004, apex_z - 0.13, 0.014,
                                  M["trim"], power=1.0, n=20)
    pieces.append(placket)
    for k, t in enumerate((0.15, 0.5, 0.85)):
        p = pts[int(t * (len(pts) - 1))]
        pieces.append(gar.toggle(f"Gopal.kurta_toggle_{k + 1}", p + np.array([0, -0.003, 0]), M["trim"], B.coll))
    return pieces, select, bvh


def pyjama(B, L, M):
    hips = float(L["hips"][2])

    def loose(z):
        return 0.008 + 0.03 * np.clip((hips - 0.05 - z) / 0.3, 0, 1) ** 0.8

    shell, select = gar.leg_shell(B, L, "Gopal.pyjama", M["pyjama"], hips + 0.1, {1: PYJAMA_HEM, -1: PYJAMA_HEM}, loose,
                                  folds=0.008, clearance=0.005)
    pieces = [shell]
    for loop in gar.boundary_loops(shell):
        c = loop.mean(axis=0)
        if c[2] < L["knee_z"]:
            side = "Left" if c[0] > 0 else "Right"
            pieces.append(gar.limb_cuff(B, L, loop, f"Gopal.pyjama_cuff_{side[0]}", M["pyjama"], side, width=0.045,
                                        outward=0.005, shift=0.018, arm=False, smooth=6))
    return pieces, select


def waist_wrap(B, L, M):
    """Brown cotton wrap over the kurta hem and the pyjama, knotted at his left hip with a hanging end."""
    z = float(L["hips"][2]) + 0.065
    path = gar.waist_ring(B, z, 0.03, smooth=6)
    band = gar.band_along("Gopal.waist_wrap", path, 0.075, 0.0, M["waist"], B.coll, thickness=0.006, closed=True)
    ang = np.arctan2(path[:, 1] - path[:, 1].mean(), path[:, 0] - path[:, 0].mean())
    knot_at = path[np.argmin(np.abs(ang - math.radians(-35)))]  # front of his left hip
    out = knot_at - np.array([path[:, 0].mean(), path[:, 1].mean(), knot_at[2]])
    out[2] = 0
    out /= np.linalg.norm(out)
    knot = gar.tie("Gopal.waist_knot", knot_at + out * 0.012, M["waist"], B.coll, knot=0.016, lengths=(0.035, 0.03))
    end = np.array([knot_at + out * (0.016 + 0.004 * s) + np.array([0.012 * math.sin(s * 2.5), 0, -0.2 * s])
                    for s in np.linspace(0, 1, 14)])
    across = np.tile(np.cross(out, [0, 0, 1.0]), (len(end), 1))
    v, f, u = cast.ribbon(end, np.linspace(0.06, 0.05, len(end)), across)
    hanging = cast.mesh_object("Gopal.waist_end", v, f, B.coll, u * [1, 4], M["waist"])
    gar.solidify(hanging, 0.004)
    return [band, knot, gar.tag(hanging)]


def gamchha(B, L, M, surfaces):
    hips = float(L["hips"][2])
    return gar.shoulder_cloth(B, L, "Gopal.gamchha", 1, surfaces, M["gamchha"], hips - 0.06, L["waist_z"] - 0.04,
                              width=0.17, side_x=0.1, offset=0.011, flat_below=hips + 0.03, conform=True)


# --------------------------------------------------------------------------- groom

def hair(B, L, M):
    w = B.world
    region = gar.hair_region(B, L, nape_drop=0.025, sideburn=0.03)
    ears = L["ears"]
    ear_top = float(ears[:, 2].max())
    front_y = float(L["scalp"][:, 1].min())
    x, y, z = w[:, 0], w[:, 1], w[:, 2]
    top = np.clip((z - ear_top) / 0.07, 0, 1)
    thick = 0.006 + 0.006 * top + 0.007 * np.exp(-((y - front_y - 0.035) / 0.035) ** 2) * top  # swept up off the brow
    shell, ramp = gar.hair_shell(B, L, "Gopal.hair_mass", region, thick, M["hair"])
    bpy.context.view_layer.update()
    surf = [gar.object_bvh(shell)]
    top_z = L["top"] + 0.05
    starts, dirs, lengths, widths = [], [], [], []
    for xx in np.linspace(-0.055, 0.055, 9):  # swept straight back from the hairline
        starts.append((xx, front_y + 0.012, top_z))
        dirs.append((xx * 1.5, 1.0, 0.15))
        lengths.append(0.14 + 0.03 * RNG.random())
        widths.append(0.013)
    for sign in (1, -1):  # the sides, back over the ears
        for zz in np.linspace(ear_top - 0.005, ear_top + 0.05, 3):
            starts.append((sign * 0.09, float(ears[:, 1].mean()) - 0.025, zz))
            dirs.append((0.0, 1.0, -0.15))
            lengths.append(0.08 + 0.02 * RNG.random())
            widths.append(0.012)
    strokes = gar.hair_strokes(B, "Gopal.hair_strokes", surf, starts, dirs, lengths, widths, M["hair"], droop=0.35)
    return [shell, strokes], ramp, region, surf


def silt(B, L):
    """Dry river silt: caked on the soles and toes, splashed thinner up to the ankles."""
    w = B.world
    z = w[:, 2]
    feet = B.feet() + B.weights("LeftLeg", "RightLeg") * (z < L["ankle_z"] + 0.06)
    caked = np.clip((L["ankle_z"] - 0.01 - z) / 0.04, 0, 1)
    splash = np.clip((L["ankle_z"] + 0.07 - z) / 0.08, 0, 1) * 0.55
    return np.clip(np.maximum(caked, splash) * (feet > 0.3) * B.visible, 0, 1)


def dress(B, L):
    M = materials()
    top, top_select, kurta_bvh = kurta(B, L, M)
    legs, leg_select = pyjama(B, L, M)
    wrap = waist_wrap(B, L, M)
    bpy.context.view_layer.update()
    cloth = gamchha(B, L, M, [kurta_bvh, gar.object_bvh(wrap[0])])
    hair_pieces, ramp, region, hair_surf = hair(B, L, M)
    band = gar.headband(B, L, "Gopal.headband", hair_surf + [B.bvh], L["brow_top"] + 0.035, L["brow_top"] + 0.052, 0.028,
                        M["band"], offset=0.003, tail_length=0.09)
    ring = gar.earring(B, L, "Gopal.earring", -1, M["brass"])
    stache = gar.moustache(B, L, "Gopal.moustache", M["hair"], extend=0.005, thickness=0.0015, depth=0.0013,
                           droop=0.005, gap=0.004, lift=0.0032, rise=0.0035, flare=0.3)
    hair_paint = np.clip((ramp - 0.2) / 0.4, 0, 1) * (region | (ramp > 0.2))
    shadow = character.beard_mask(B, L, chin_depth=0.064, cheek_top=0.018, moustache_band=0.0)
    character.paint_into_skin(B, [
        dict(weight=hair_paint, rgb=(0.03, 0.025, 0.022), opacity=0.93, blur=5, stipple=True),
        dict(weight=shadow, rgb=(0.07, 0.055, 0.045), opacity=0.14, blur=7, stipple=True),
        dict(weight=silt(B, L), rgb=SILT, opacity=0.82, blur=4, stipple=True),
    ])
    covered = gar.erode(top_select | leg_select, B.polys, 3)
    character.hide_skin(B, covered)
    garments = top + legs + wrap + cloth
    log(len(garments), "garment pieces,", len(hair_pieces) + len(band) + 1, "groom pieces")
    return character.outfit(garments, head=band + [ring], face=[stache] + hair_pieces)


if __name__ == "__main__":
    character.main(sys.modules[__name__])
