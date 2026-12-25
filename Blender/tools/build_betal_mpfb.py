"""Shyam Munshi, called Betal, on the MPFB base: body and face, costume, groom, ankle states, Hindi visemes,
Unity export.

Design source: the approved Betal asset (Blender/Characters/Betal, README and renders). A former royal
clerk of about 45: lean and narrow-shouldered, long gaunt face with hollow cheeks, a long thin nose,
deep-set tired eyes, a thin moustache split at the lip and a few days of stubble, near-black hair with
grey in it, combed back from a side parting. A worn grey angarkha to the knee with a stand collar, a
diagonal closure with cotton ties and cuffs; an off-white handwoven dhoti ending above the ankles (the
right a little higher); a white cotton cloth over the right shoulder; barefoot.

Story states: the right ankle swells (shape key STATE_RightAnkleSwelling) and can be wrapped in a linen
bandage with a turmeric stain (Betal_ankle_wrap, off by default in Unity).

    blender --background --factory-startup --python-exit-code 1 --python Blender/tools/build_betal_mpfb.py -- --stage body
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
NAME = "Betal"
OUT_DIR = ROOT / "Blender" / "Characters" / "Betal_MPFB"
BODY_BLEND = OUT_DIR / "Betal_MPFB_Body.blend"
FULL_BLEND = OUT_DIR / "Betal_MPFB.blend"
TEXTURES = ROOT / "Unity" / "Assets" / "Art" / "Characters" / "Betal" / "Textures"
TEXTURE_SET = "Betal_"

MACROS = {
    "gender": 1.0, "age": 0.66, "muscle": 0.3, "weight": 0.2, "proportions": 0.55, "height": 0.5,
    "cupsize": 0.5, "firmness": 0.5, "race": {"caucasian": 0.5, "african": 0.35, "asian": 0.15},
}
TARGETS = {
    # Long, narrow, gaunt face with a high forehead and sunken temples.
    "head-oval": 0.45, "head-scale-horiz-decr": 0.12, "head-scale-vert-incr": 0.1, "head-age-incr": 0.3,
    "forehead-scale-vert-incr": 0.25, "forehead-temple-decr": 0.35,
    "l-cheek-volume-decr": 0.65, "r-cheek-volume-decr": 0.65, "l-cheek-bones-incr": 0.5, "r-cheek-bones-incr": 0.5,
    "l-cheek-inner-decr": 0.35, "r-cheek-inner-decr": 0.35,
    "chin-width-decr": 0.25, "chin-prominent-incr": 0.15, "chin-height-incr": 0.12, "chin-triangle": 0.2,
    # Long thin nose with a small hump and a dropped tip.
    "nose-hump-incr": 0.42, "nose-scale-vert-incr": 0.3, "nose-point-down": 0.25, "nose-width2-decr": 0.25,
    "nose-point-width-decr": 0.3, "nose-trans-forward": 0.12, "nose-flaring-decr": 0.2,
    # Deep-set, hooded, tired eyes.
    "l-eye-eyefold-down": 0.4, "r-eye-eyefold-down": 0.4, "l-eye-bag-incr": 0.35, "r-eye-bag-incr": 0.35,
    "l-eye-push1-in": 0.35, "r-eye-push1-in": 0.35, "l-eye-corner2-down": 0.2, "r-eye-corner2-down": 0.2,
    "l-eye-scale-decr": 0.08, "r-eye-scale-decr": 0.08,
    "eyebrows-trans-forward": 0.25, "eyebrows-trans-down": 0.12,
    # Thin, dry mouth.
    "mouth-upperlip-volume-decr": 0.35, "mouth-lowerlip-volume-decr": 0.2, "mouth-angles-down": 0.15,
    "mouth-scale-horiz-decr": 0.05,
    "l-ear-scale-incr": 0.1, "r-ear-scale-incr": 0.1, "l-ear-flap-incr": 0.15, "r-ear-flap-incr": 0.15,
    "neck-scale-horiz-decr": 0.15, "measure-neck-height-incr": 0.15,
    "measure-shoulder-dist-decr": 0.12, "torso-scale-horiz-decr": 0.08, "measure-waist-circ-decr": 0.1,
}
EYEBROW = "eyebrow010"
SKIN = "middleage_african_male/middleage_african_male.mhmat"
SKIN_TINT = {"painted_skin": TEXTURES / "Betal_Skin.png",
             "painted_eye": TEXTURES / "Betal_Eye.png",
             "grade": {"lift": 1.04, "warmth": (1.0, 0.96, 0.9), "smooth": 3}}
HEIGHT = 1.75
SKIN_TUNE = {"roughness": 0.68, "sss": 0.08, "specular": 0.28}
BROWS = ((0.024, 0.019, 0.016), 0.55)
LASHES = ((0.012, 0.009, 0.008), 1.4)
EXPORT_BROWS = ((0.09, 0.075, 0.065), 0.55)
EXPORT_LASHES = ((0.05, 0.038, 0.032), 1.4)
SWELL_KEY = "STATE_RightAnkleSwelling"
SWELL_RADIUS, SWELL_AMOUNT = 0.07, 0.02
HIDDEN_BY_DEFAULT = ["Betal_ankle_wrap", "Betal_ankle_wrap_knot"]
DHOTI_HEMS = {1: 0.184, -1: 0.234}  # left and right hem heights (m); the swollen right ankle shows
PART_X = 0.028  # side parting on his left
RNG = np.random.default_rng(1871)


def log(*parts):
    print("[betal]", *parts, flush=True)


def materials():
    tex = TEXTURES
    return {
        "grey": cast.image_material("Betal_Angarkha", tex / "Betal_Angarkha_Grey.png", 0.92, normal_strength=0.12, specular=0.2),
        "trim": cast.image_material("Betal_Trim", tex / "Betal_Trim.png", 0.88, normal_strength=0.25, specular=0.22),
        "dhoti": cast.image_material("Betal_Dhoti", tex / "Betal_Dhoti.png", 0.92, normal_strength=0.1, specular=0.2),
        "shawl": cast.image_material("Betal_Shawl", tex / "Betal_Shawl.png", 0.9, normal_strength=0.1, specular=0.2),
        "linen": cast.image_material("Betal_AnkleWrap", tex / "Betal_Linen.png", 0.95, normal_strength=0.2, specular=0.15),
        "hair": cast.image_material("Betal_Hair", tex / "Betal_Hair.png", 0.86, normal_strength=0.15, specular=0.12),
    }


# --------------------------------------------------------------------------- costume

def angarkha(B, L, M):
    w = B.world
    z = w[:, 2]
    torso = B.weights("Hips", "Spine", "Spine1", "Spine2", "LeftShoulder", "RightShoulder", "Neck")
    arms = B.weights("LeftArm", "RightArm", "LeftForeArm", "RightForeArm")
    # The coat reaches up inside the stand collar at the back and sides (hiding its edge), lower at the front opening.
    front = np.clip((float(L["neck"][1]) - 0.015 - w[:, 1]) / 0.03, 0, 1)
    neck_cut = L["neck_base_z"] + 0.03 - 0.024 * front
    select = B.visible & ((torso + arms) > 0.45) & (B.hands() < 0.25) & (z < neck_cut) & (z > L["hips"][2] - 0.1)
    offset = np.where(arms > torso, 0.016, 0.012)
    bodice = gar.body_shell(B, "Betal.angarkha_bodice", select, offset, M["grey"])
    skirt, _ = gar.skirt(B, L, "Betal.angarkha_skirt", L["knee_z"] - 0.03, 0.255, 9, 0.014, 0.7, 0.024, M["grey"], RNG)
    collar = gar.stand_collar(B, L, "Betal.angarkha_collar", M["grey"], height=0.038, clearance=0.015, base=-0.006)
    band = gar.band_along("Betal.angarkha_waistband", gar.waist_ring(B, L["waist_z"] + 0.004, 0.031, smooth=6),
                          0.03, 0.0, M["trim"], B.coll, thickness=0.004, closed=True)
    pieces = [bodice, skirt, collar, band]
    for loop in gar.boundary_loops(bodice):
        c = loop.mean(axis=0)
        if abs(c[0]) > 0.3 and c[2] < L["neck_base_z"] - 0.1:
            side = "Left" if c[0] > 0 else "Right"
            pieces.append(gar.limb_cuff(B, L, loop, f"Betal.angarkha_cuff_{side[0]}", M["trim"], side, width=0.04, shift=0.018))
    bpy.context.view_layer.update()
    bodice_bvh = gar.object_bvh(bodice)
    # Diagonal closure from the collar opening to his left side at the waist, with three cotton ties.
    trim, pts = gar.front_trim(B, "Betal.angarkha_wrap_trim", [bodice_bvh], -0.006, 0.13, L["neck_base_z"] - 0.02,
                               L["waist_z"] + 0.035, 0.022, M["trim"], power=1.3)
    pieces.append(trim)
    for k, t in enumerate((0.3, 0.58, 0.86)):
        p = pts[int(t * (len(pts) - 1))] + np.array([0.01, -0.004, 0])
        pieces.append(gar.tie(f"Betal.angarkha_tie_{k + 1}", p, M["trim"], B.coll, knot=0.006, lengths=(0.05, 0.04)))
    return pieces, select, bodice_bvh, gar.object_bvh(skirt), gar.object_bvh(band), gar.object_bvh(collar)


def dhoti(B, L, M):
    skirt_hem = L["knee_z"] - 0.03

    def loose(z):
        below = np.clip((skirt_hem + 0.03 - z) / 0.16, 0, 1) ** 0.8
        return 0.004 + 0.034 * below + 0.01 * np.clip((0.32 - z) / 0.1, 0, 1)

    shell, select = gar.leg_shell(B, L, "Betal.dhoti", M["dhoti"], L["waist_z"] - 0.02, DHOTI_HEMS, loose,
                                  folds=0.009, clearance=0.004)
    pieces = [shell]
    for loop in gar.boundary_loops(shell):
        c = loop.mean(axis=0)
        if c[2] < L["knee_z"]:
            side = "Left" if c[0] > 0 else "Right"
            pieces.append(gar.limb_cuff(B, L, loop, f"Betal.dhoti_hem_{side[0]}", M["dhoti"], side, width=0.022,
                                        outward=0.002, shift=0.009, arm=False, smooth=6))
    return pieces, select


def ankle_centre(L):
    return L["RightFoot"] + np.array([0.0, 0.004, -0.008])


def ankle_wrap(B, L, M):
    """Linen bandage over the swollen right ankle: a smooth helix of overlapping turns above the foot,
    fitted to the swollen leg's cross-section, tied off at the top."""
    centre = ankle_centre(L)
    swollen = B.world + character.swelling_delta(B.world, centre, SWELL_RADIUS, SWELL_AMOUNT)
    ankle_y = float(L["RightFoot"][1])
    y = swollen[:, 1]
    leg = B.visible & (B.weights("RightLeg", "RightFoot") > 0.35) & (B.world[:, 0] < 0) & (y > ankle_y - 0.04) & (y < ankle_y + 0.06)
    z_lo, z_hi = L["ankle_z"] - 0.012, L["ankle_z"] + 0.075
    levels = np.linspace(z_lo - 0.01, z_hi + 0.015, 14)
    sections = []
    for z in levels:
        pts = swollen[leg & (np.abs(swollen[:, 2] - z) < 0.007)][:, :2]
        sections.append(((pts.min(0) + pts.max(0)) / 2, (pts.max(0) - pts.min(0)) / 2) if len(pts) >= 6 else None)
    valid = [i for i, sec in enumerate(sections) if sec is not None]
    sections = [sections[min(valid, key=lambda j: abs(j - i))] for i in range(len(levels))]
    centres = np.array([sec[0] for sec in sections])
    axes = np.array([sec[1] for sec in sections])
    for _ in range(4):
        centres[1:-1] = (centres[:-2] + 2 * centres[1:-1] + centres[2:]) / 4
        axes[1:-1] = (axes[:-2] + 2 * axes[1:-1] + axes[2:]) / 4
    turns, n = 3.2, 220
    pts = []
    for i in range(n + 1):
        t = i / n
        th = 2 * np.pi * turns * t + 0.6
        z = z_lo + (z_hi - z_lo) * t + 0.007 * math.sin(th)
        c = np.array([np.interp(z, levels, centres[:, k]) for k in range(2)])
        ax = np.array([np.interp(z, levels, axes[:, k]) for k in range(2)]) + 0.0045
        pts.append((c[0] + math.cos(th) * ax[0], c[1] + math.sin(th) * ax[1], z))
    pts = np.array(pts)
    t = np.gradient(pts, axis=0)
    t /= np.linalg.norm(t, axis=1, keepdims=True) + 1e-9
    up = np.array([0, 0, 1.0])[None, :] - t * t[:, 2:3]  # across the bandage: up, square to its run
    verts, faces, uvs = cast.ribbon(pts, np.full(len(pts), 0.036), up)
    # Over the instep the foot rises inside the fitted ellipse: lift the bandage onto the swollen skin.
    swollen_bvh = cast.body_bvh(swollen, B.polys, B.visible)
    for _ in range(3):
        verts = cast.push_out(verts, swollen_bvh, 0.0035)
        verts[2:-2] = (verts[:-4] + 2 * verts[2:-2] + verts[4:]) / 4
    verts = cast.push_out(verts, swollen_bvh, 0.0035)
    uvs[:, 1] /= 0.13
    obj = cast.mesh_object("Betal.ankle_wrap", verts, faces, B.coll, uvs, M["linen"])
    gar.solidify(obj, 0.0025)
    gar.tag(obj)
    obj["keep_separate"] = True
    outward = pts[-1] - np.array([*np.array([np.interp(pts[-1][2], levels, centres[:, k]) for k in range(2)]), pts[-1][2]])
    outward /= np.linalg.norm(outward) + 1e-9
    knot = gar.tie("Betal.ankle_wrap_knot", pts[-1] + outward * 0.006, M["linen"], B.coll, knot=0.006, lengths=(0.03, 0.025))
    knot["keep_separate"] = True
    for o in (obj, knot):
        o.hide_render = True
    return [obj, knot]


def shoulder_cloth(B, L, M, surfaces):
    hips = float(L["hips"][2])
    return gar.shoulder_cloth(B, L, "Betal.shoulder_cloth", -1, surfaces, M["shawl"], hips - 0.12, hips - 0.04,
                              width=0.15, side_x=0.085, offset=0.01, conform=True)


# --------------------------------------------------------------------------- groom

def hair(B, L, M):
    w = B.world
    region = gar.hair_region(B, L, nape_drop=0.035, sideburn=0.018, recede=0.012)
    ears = L["ears"]
    ear_top = float(ears[:, 2].max())
    front_y = float(L["scalp"][:, 1].min())
    head_y = float(L["head"][1])
    x, y, z = w[:, 0], w[:, 1], w[:, 2]
    top = np.clip((z - ear_top) / 0.07, 0, 1)
    thick = 0.0055 + 0.0055 * top + 0.003 * np.clip((y - head_y) / 0.06, 0, 1) * top
    thick += 0.003 * np.exp(-((y - front_y - 0.03) / 0.03) ** 2) * (z > ear_top + 0.04)
    part = np.exp(-((x - PART_X) / 0.007) ** 2) * np.clip((front_y + 0.11 - y) / 0.03, 0, 1) * (z > ear_top + 0.05)
    thick *= 1 - 0.3 * part
    shell, ramp = gar.hair_shell(B, L, "Betal.hair_mass", region, thick, M["hair"])
    bpy.context.view_layer.update()
    surf = [gar.object_bvh(shell)]
    top_z = L["top"] + 0.05
    starts, dirs, lengths, widths = [], [], [], []
    for k, yy in enumerate(np.linspace(front_y + 0.012, front_y + 0.11, 8)):
        starts.append((PART_X - 0.007, yy, top_z))  # the long side, combed over to his right and back
        dirs.append((-0.85, 0.5, -0.05))
        lengths.append(0.11 + 0.02 * RNG.random())
        widths.append(0.012)
        starts.append((PART_X + 0.007, yy, top_z))  # the short side
        dirs.append((0.8, 0.45, -0.2))
        lengths.append(0.06 + 0.015 * RNG.random())
        widths.append(0.01)
    for a in np.linspace(-1.9, 1.9, 9):  # crown to the nape
        starts.append((math.sin(a) * 0.05, head_y + 0.035 + math.cos(a) * 0.035, top_z))
        dirs.append((math.sin(a), 0.7 + 0.3 * math.cos(a), -0.6))
        lengths.append(0.1 + 0.02 * RNG.random())
        widths.append(0.013)
    strokes = gar.hair_strokes(B, "Betal.hair_strokes", surf, starts, dirs, lengths, widths, M["hair"], droop=0.5)
    return [shell, strokes], ramp, region


def dress(B, L):
    M = materials()
    coat, coat_select, bodice_bvh, skirt_bvh, band_bvh, collar_bvh = angarkha(B, L, M)
    legs, leg_select = dhoti(B, L, M)
    bpy.context.view_layer.update()
    cloth = shoulder_cloth(B, L, M, [bodice_bvh, skirt_bvh, band_bvh, collar_bvh])
    wrap = ankle_wrap(B, L, M)
    hair_pieces, ramp, region = hair(B, L, M)
    stache = gar.moustache(B, L, "Betal.moustache", M["hair"], extend=0.0, thickness=0.0014, depth=0.0012,
                           droop=0.0045, gap=0.0045, lift=0.003, rise=0.003)
    hair_paint = np.clip((ramp - 0.2) / 0.4, 0, 1) * (region | (ramp > 0.2))
    stubble = character.beard_mask(B, L, chin_depth=0.066, cheek_top=0.02, moustache_band=0.25)
    character.paint_into_skin(B, [
        dict(weight=hair_paint, rgb=(0.035, 0.03, 0.027), opacity=0.93, blur=5, stipple=True),
        dict(weight=stubble, rgb=(0.06, 0.05, 0.045), opacity=0.4, blur=6, stipple=True),
    ])
    covered = gar.erode(coat_select | leg_select, B.polys, 3)
    character.hide_skin(B, covered)
    garments = coat + legs + cloth + wrap
    log(len(garments), "garment pieces,", len(hair_pieces), "hair pieces")
    skirt = next(g for g in coat if g.name == "Betal.angarkha_skirt")
    overrides = {skirt.name: gar.skirt_weights(skirt["skirt_top_z"], skirt["skirt_hem_z"], 0.55)}
    return character.outfit(garments, face=[stache] + hair_pieces, overrides=overrides)


def after_dress(B):
    L = B.landmarks()
    character.swelling_key(B.obj, SWELL_KEY, ankle_centre(L), SWELL_RADIUS, SWELL_AMOUNT, world=B.world)


def export_extras(body, _children, rig):
    foot = np.array(rig.matrix_world @ rig.data.bones["mixamorig:RightFoot"].head_local)
    character.swelling_key(body, SWELL_KEY, foot + np.array([0.0, 0.004, -0.008]), SWELL_RADIUS, SWELL_AMOUNT)


def stage_states(cfg, args):
    """Close-up of the right ankle in its three story states: neutral, swollen, swollen and wrapped."""
    from PIL import Image  # pylint: disable=import-outside-toplevel
    from mathutils import Vector  # pylint: disable=import-outside-toplevel
    bpy.ops.wm.open_mainfile(filepath=str(cfg.FULL_BLEND))
    body = next(o for o in bpy.data.objects if o.get(cast.ROLE) == "body")
    rig = next(o for o in bpy.data.objects if o.get(cast.ROLE) == "rig")
    cams = character.review_rig(cfg.NAME, body.get("height_m", HEIGHT))
    ankle = np.array(rig.matrix_world @ rig.data.bones["mixamorig:RightFoot"].head_local)
    cam = bpy.data.objects.new("Cam.Ankle", bpy.data.cameras.new("Cam.Ankle"))
    bpy.context.scene.collection.objects.link(cam)
    loc = ankle + np.array([-0.55, -0.75, 0.22])
    cam.location = Vector(loc)
    cam.rotation_euler = (Vector(ankle + np.array([0, 0, 0.03])) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = 85
    cams["Ankle"] = cam
    wrap = [o for o in bpy.data.objects if o.name.startswith("Betal.ankle_wrap")]
    key = body.data.shape_keys.key_blocks[SWELL_KEY]
    tiles = []
    for label, swell, wrapped in (("neutral", 0.0, False), ("swollen", 1.0, False), ("wrapped", 1.0, True)):
        key.value = swell
        for o in wrap:
            o.hide_render = not wrapped
        out = character.work_dir(cfg) / f"Ankle_{label}.png"
        character.render_sheet(cfg, cams, [("Ankle", 520, 620)], out, args.samples)
        tiles.append(Image.open(out).convert("RGB"))
    sheet = Image.new("RGB", (sum(t.width for t in tiles) + 16, tiles[0].height), (18, 18, 20))
    for i, t in enumerate(tiles):
        sheet.paste(t, (i * (t.width + 8), 0))
    out = character.PREVIEWS / "Betal_MPFB_Ankle_States.png"
    sheet.save(out)
    log("ankle states", out)


EXTRA_STAGES = {"states": stage_states}


if __name__ == "__main__":
    character.main(sys.modules[__name__])
