"""Builds any human of the cast from its recipe (cast_recipes.py): body, sewn clothes, strand hair, visemes,
review sheet beside the reference picture, and the Unity export.

    blender --background --factory-startup --python-exit-code 1 --python Blender/tools/cast_build.py -- --who Vikram --stage body dress
    python Production/tools/gpu_lock.py --owner cast -- blender --background --factory-startup --python-exit-code 1 --python Blender/tools/cast_build.py -- --who Vikram --stage render
    blender --background --factory-startup --python-exit-code 1 --python Blender/tools/cast_build.py -- --who Vikram --stage export

The body, visemes and FBX steps are those of cast_character.py; clothes and hair come from cast_wardrobe.py.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cast_mpfb as cast  # noqa: E402
import cast_character as character  # noqa: E402
import cast_fabric as fab  # noqa: E402
import cast_hair as hair  # noqa: E402
import cast_wardrobe as wardrobe  # noqa: E402
import mpfb_visemes as visemes  # noqa: E402

ROOT = cast.ROOT
ROLE = cast.ROLE
PREVIEWS = ROOT / "Blender" / "Previews"


def log(*parts):
    print("[build]", *parts, flush=True)


class Config:
    """Paths and settings of one character, in the shape cast_character.py expects."""

    EXPORT_BROWS = EXPORT_LASHES = ((0, 0, 0), 1.0)  # brows and lashes are strand cards here

    def __init__(self, name, recipe):
        self.NAME = name
        self.OUT_DIR = ROOT / "Blender" / "Characters" / f"{name}_MPFB"
        self.BODY_BLEND = self.OUT_DIR / f"{name}_MPFB_Body.blend"
        self.FULL_BLEND = self.OUT_DIR / f"{name}_MPFB.blend"
        self.TEXTURES = ROOT / "Unity" / "Assets" / "Art" / "Characters" / name / "Textures"
        self.CONCEPT = next((p for p in (self.OUT_DIR / f"{name}_Concept.jpg", ROOT / "Blender" / "Characters" / name / f"{name}_Concept.png")
                             if p.exists()), None)
        marks = self.OUT_DIR / f"{name}_Face.json"
        self.FACE_MARKS = marks if marks.exists() else None
        for key, value in recipe.items():
            setattr(self, key, value)


# --------------------------------------------------------------------------- body

def skin_source(svc, name):
    """Diffuse image named by a MakeHuman skin material."""
    mhmat = Path(cast.probe.asset(svc, "skins", f"{name}/{name}.mhmat"))
    for line in mhmat.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().lower().startswith("diffusetexture"):
            path = mhmat.parent / line.split(None, 1)[1].strip()
            if path.exists():
                return path.resolve()
    raise FileNotFoundError(f"no diffuse texture for skin {name}")


def proportions(cfg):
    """The recipe's targets with the head and shoulders brought from MakeHuman's heroic build to that of real people.
    `HEAD_SIZE` and `NARROW` in a recipe change the amounts."""
    man, grown = cfg.MACROS["gender"] > 0.5, cfg.MACROS["age"] > 0.3
    out = dict(cfg.TARGETS)

    def add(stem, amount):
        value = out.pop(f"{stem}-incr", 0.0) - out.pop(f"{stem}-decr", 0.0) + amount
        if abs(value) > 0.005:
            out[f"{stem}-incr" if value > 0 else f"{stem}-decr"] = min(abs(value), 1.0)
    head = getattr(cfg, "HEAD_SIZE", (0.32 if man else 0.2) if grown else 0.0)
    if head:
        add("head-scale-vert", head)
        add("head-scale-depth", head)
        add("head-scale-horiz", head * 0.75)
    narrow = getattr(cfg, "NARROW", 0.4 if man and grown else 0.0)
    if narrow:
        add("measure-shoulder-dist", -narrow)
    return out


def fit_shoulders(cfg, targets):
    """MakeHuman's adults are broader than people. Narrows shoulders, deltoids and rib cage together until the width at the
    joints is the recipe's `SHOULDERS` (share of the height, bare skin; measured from the reference picture)."""
    grown = cfg.MACROS["age"] > 0.3
    goal = getattr(cfg, "SHOULDERS", (0.248 if cfg.MACROS["gender"] > 0.5 else 0.236) if grown else None)
    if goal is None:
        return targets
    recipe = {"measure-shoulder-dist": 0.8, "torso-scale-horiz": 0.45, "torso-vshape": 0.35, "l-upperarm-shoulder-muscle": 0.7, "r-upperarm-shoulder-muscle": 0.7,
              "l-upperarm-muscle": 0.35, "r-upperarm-muscle": 0.35}

    def narrowed(s):
        out = dict(targets)
        for stem, amount in recipe.items():
            value = out.pop(f"{stem}-incr", 0.0) - out.pop(f"{stem}-decr", 0.0) - amount * s
            if abs(value) > 0.005:
                out[f"{stem}-incr" if value > 0 else f"{stem}-decr"] = min(abs(value), 1.2)
        return out

    def width(t):
        world, seen, _ = cast.bare_shape(cfg.MACROS, t)
        p = world[seen]
        z = (p[:, 2] - p[:, 2].min()) / np.ptp(p[:, 2])
        return 2 * float(np.abs(p[np.abs(z - 0.806) < 0.008][:, 0]).max()) / float(np.ptp(p[:, 2]))

    first, last = width(targets), width(narrowed(1.0))
    s = float(np.clip((first - goal) / max(first - last, 1e-4), 0, 1.35))
    out = narrowed(s)
    log("shoulders", round(first, 3), "->", round(width(out), 3), "of the height, wanted", goal, "strength", round(s, 2))
    return out


def stage_body(cfg):
    character.clear_scene()
    coll = cast.probe.collection(f"{cfg.NAME} | Character")
    main_skin = max(cfg.SKIN, key=cfg.SKIN.get)
    targets = fit_shoulders(cfg, proportions(cfg))
    character.clear_scene()
    coll = cast.probe.collection(f"{cfg.NAME} | Character")
    if cfg.FACE_MARKS:  # the head of the reference portrait
        import cast_face  # pylint: disable=import-outside-toplevel
        import cast_portrait  # pylint: disable=import-outside-toplevel
        world, seen, polys = cast.bare_shape(cfg.MACROS, targets)
        folder = Path(cast.target_path(cast.probe.mpfb(), "chin-width-incr")).parents[1]
        offset, _, _, report = cast_face.solve(world, seen, polys, json.loads(cast_portrait.PICKS.read_text(encoding="utf-8")),
                                               cast_face.read_marks(cfg.FACE_MARKS), folder, log=log, front=getattr(cfg, "FRONT", None))
        if getattr(cfg, "FRONT", None):
            boxed, scales = cast_face.fit_box(world + offset, seen, json.loads(cast_portrait.PICKS.read_text(encoding="utf-8")), cfg.FRONT, getattr(cfg, "DEEP", 1.62), getattr(cfg, "SIDE", 0.68))
            offset = cast_face.spread(world + offset, boxed, polys, json.loads(cast_portrait.PICKS.read_text(encoding="utf-8"))) - world
            log("eyes, cheeks, jaw, chin, temples, back of the skull times", scales)
        if getattr(cfg, "GIRTH", None):
            wide, k = cast_face.fit_girth(world + offset, seen, cfg.GIRTH)
            offset = wide - world
            log("belly widened by", round(k, 2))
        if getattr(cfg, "NECK", None):
            offset = cast_face.fit_neck(world + offset, json.loads(cast_portrait.PICKS.read_text(encoding="utf-8")), cfg.NECK) - world
        if getattr(cfg, "CROWN", None):
            low, k = cast_face.fit_crown(world + offset, seen, json.loads(cast_portrait.PICKS.read_text(encoding="utf-8")), cfg.CROWN)
            offset = low - world
            log("crown height times", round(k, 2))
        if getattr(cfg, "FRONT", None):
            offset = cast_face.fit_dome(world + offset, seen, json.loads(cast_portrait.PICKS.read_text(encoding="utf-8"))) - world
        if getattr(cfg, "FACE_SIZE", None):  # head as large against the body as in the picture
            picks = json.loads(cast_portrait.PICKS.read_text(encoding="utf-8"))
            before = cast_face.face_share(world + offset, seen, picks)
            fitted, scale = cast_face.fit_head(world + offset, seen, picks, cfg.FACE_SIZE)
            offset = fitted - world
            log("head", round(before, 4), "->", round(cast_face.face_share(fitted, seen, picks), 4), "of the eye height, scaled", round(scale, 3))
        solved = cfg.OUT_DIR / f"{cfg.NAME}_Face.target.gz"
        log("solved head:", cast_face.write_target(solved, offset), "vertices moved; px before and after the warp", report)
        targets[str(solved)] = 1.0
        character.clear_scene()
        coll = cast.probe.collection(f"{cfg.NAME} | Character")
    made = cast.build_body(cfg.NAME, cfg.MACROS, targets, cfg.EYEBROW, f"{main_skin}/{main_skin}.mhmat", target_height=cfg.HEIGHT, collection=coll)
    body, svc = made["body"], made["svc"]
    if cfg.FACE_MARKS:  # the solved lips lie closer to the teeth
        for key in ("teeth", "tongue"):
            mesh = made["parts"][key].data
            for block in ([k.data for k in mesh.shape_keys.key_blocks] if mesh.shape_keys else []) + [mesh.vertices]:
                for v in block:
                    v.co.y += 0.004
    body["height_m"] = made["height"]
    cfg.TEXTURES.mkdir(parents=True, exist_ok=True)
    work = character.work_dir(cfg)
    work.mkdir(parents=True, exist_ok=True)
    base, normal = work / f"{cfg.NAME}_SkinBase.png", cfg.TEXTURES / f"{cfg.NAME}_Skin_N.png"
    fab.blend_skins([skin_source(svc, n) for n in cfg.SKIN], list(cfg.SKIN.values()), cfg.TONE, base, normal, strength=getattr(cfg, "PORES", 1.0),
                    mottling=getattr(cfg, "MOTTLING", 0.05), seed=getattr(cfg, "SEED", 5))
    body["skin_base"], body["skin_normal"], body["painted_skin"] = str(base), str(normal), str(base)
    eye_src = next(Path(cast.probe.asset(svc, "eyes", "high-poly/high-poly.mhclo")).parents[1].glob("materials/brown_eye.png"))
    eye = fab.paint_eye(eye_src, cfg.TEXTURES / f"{cfg.NAME}_Eye.png", **getattr(cfg, "EYE", {}))
    cast.swap_images(made["parts"]["eyes"], "eye", eye)
    cast.tune_eyes(made["parts"]["eyes"], 0.12, 0.5)
    cfg.OUT_DIR.mkdir(parents=True, exist_ok=True)
    character.save_blend(cfg.BODY_BLEND)
    log("saved", cfg.BODY_BLEND.name, "height", round(made["height"], 3))


# --------------------------------------------------------------------------- clothes and hair

def stage_dress(cfg):
    cast.probe.enable_mpfb()
    bpy.ops.wm.open_mainfile(filepath=str(cfg.BODY_BLEND))
    eye_src = next(Path(cast.probe.asset(cast.probe.mpfb(), "eyes", "high-poly/high-poly.mhclo")).parents[1].glob("materials/brown_eye.png"))
    fab.paint_eye(eye_src, cfg.TEXTURES / f"{cfg.NAME}_Eye.png", **getattr(cfg, "EYE", {}))
    B = character.Body(cfg.NAME)
    import cast_face  # pylint: disable=import-outside-toplevel
    shut, before, after = cast_face.close_lips(B.world, B.polys, B.visible, B.group("lips"))
    move = (shut - B.world) @ np.linalg.inv(np.array(B.obj.matrix_world)[:3, :3]).T
    for block in [k.data for k in B.obj.data.shape_keys.key_blocks] + [B.obj.data.vertices]:  # every shape alike: they are offsets from the first
        co = np.empty(len(block) * 3, np.float32)
        block.foreach_get("co", co)
        block.foreach_set("co", (co.reshape(-1, 3) + move).astype(np.float32).ravel())
    B = character.Body(cfg.NAME)
    log("lips closed: gap", round(before, 2), "->", round(after, 2), "mm")
    B.face_marks = cfg.FACE_MARKS
    arms_down(B.rig, getattr(cfg, "REVIEW_ARMS", 27), getattr(cfg, "LIFT", 4.0))
    B.take_stance()
    L = B.landmarks()
    L["waist_z"] += getattr(cfg, "WAIST_UP", 0.0)
    log("landmarks", {k: round(float(L[k]), 3) for k in ("top", "brow_top", "neck_base_z", "waist_z", "knee_z", "ankle_z")})
    W = wardrobe.Wardrobe(B, L, cfg)
    W.swatches()
    cfg.DRESS(W)
    for key in [k for k in B.parts if "eyebrow" in k or "eyelash" in k]:  # replaced by strand cards
        bpy.data.objects.remove(B.parts.pop(key), do_unlink=True)
    if getattr(B, "portrait", None) is not None:  # the review looks from where the reference portrait was taken
        B.obj["portrait_view"] = [float(v) for v in (*B.portrait.cam, *B.portrait.centre)]
        B.obj["portrait_size"] = [int(v) for v in B.portrait.size]
    W.finish(keep_skin=getattr(cfg, "KEEP_SKIN", None))
    finish_face(cfg, B, W)
    if hasattr(cfg, "AFTER_DRESS"):
        cfg.AFTER_DRESS(B, W)
    character.save_blend(cfg.FULL_BLEND)
    tris = sum(len(p.vertices) - 2 for o in bpy.data.objects if o.type == "MESH" and o.get(ROLE) in ("garment", "groom") for p in o.data.polygons)
    log("saved", cfg.FULL_BLEND.name, "costume and hair triangles", tris)


def stage_refit(cfg):
    """New weights for the sleeves and laps of a finished character; nothing is sewn or painted again."""
    import cast_fit  # pylint: disable=import-outside-toplevel
    bpy.ops.wm.open_mainfile(filepath=str(cfg.FULL_BLEND))
    B = character.Body(cfg.NAME)
    arms_down(B.rig, getattr(cfg, "REVIEW_ARMS", 27), getattr(cfg, "LIFT", 4.0))
    B.take_stance()
    cast_fit.refit(B, getattr(cfg, "SITS", False), getattr(cfg, "SLIM_SLEEVES", None))
    character.save_blend(cfg.FULL_BLEND)
    log("saved", cfg.FULL_BLEND.name)


def keep_inside(B, cavity, margin=0.003):
    """The floor of the mouth stays above the skin under the chin, however short the neck."""
    rows = np.array([(cavity.matrix_world @ v.co)[:] for v in cavity.data.vertices])
    chin = rows[:, 2].min() + 0.35 * np.ptp(rows[:, 2])
    back = cavity.matrix_world.inverted()
    moved = {}
    for i in np.flatnonzero(rows[:, 2] < chin):
        loc, normal, _, _ = B.bvh.find_nearest(Vector(rows[i]))
        if loc is not None and (Vector(rows[i]) - loc).dot(normal) > -margin:
            moved[int(i)] = back @ (loc - normal * margin)
    for block in ([k.data for k in cavity.data.shape_keys.key_blocks] if cavity.data.shape_keys else []) + [cavity.data.vertices]:
        for i, co in moved.items():
            block[i].co = co
    if moved:
        log("mouth floor lifted at", len(moved), "points")


def fit_jaw(B, parts, margin=0.0045):
    """Presses gums, tongue and mouth floor evenly together where they would reach through the skin under a short chin (children)."""
    lips = B.world[B.group("lips") & B.visible]
    top, x0, y0 = float(lips[:, 2].min()) - 0.002, 0.026, float(lips[:, 1].min())
    grid = []
    for y in np.linspace(y0, y0 + 0.085, 18):
        for x in np.linspace(-x0, x0, 9):
            hit = B.bvh.ray_cast(Vector((float(x), float(y), top - 0.12)), Vector((0, 0, 1)))
            if hit[0] is not None and hit[1][2] < -0.1 and hit[0][2] > top - 0.05:
                grid.append((y, hit[0][2]))
    if not grid:
        return
    grid = np.array(grid)
    ys = np.unique(grid[:, 0])
    floor = np.array([grid[grid[:, 0] == y, 1].max() for y in ys]) + margin
    for _ in range(2):
        floor = np.maximum(floor, np.convolve(np.pad(floor, 1, "edge"), [0.25, 0.5, 0.25], "valid"))
    for part in parts:
        to, back = part.matrix_world, part.matrix_world.inverted()
        co = np.array([(to @ v.co)[:] for v in part.data.vertices])
        low = float(co[:, 2].min())
        share = np.clip((top - np.interp(co[:, 1], ys, floor)) / max(top - low, 1e-4), 0.15, 1)
        if share.min() > 0.999:
            continue
        for block in ([k.data for k in part.data.shape_keys.key_blocks] if part.data.shape_keys else []) + [part.data.vertices]:
            for i, v in enumerate(block):
                p = to @ v.co
                if p.z < top and share[i] < 1:
                    p.z = top - (top - p.z) * float(share[i])
                    v.co = back @ p
        part.data.update()
        log("pressed up under the chin:", part.name, "to", round(float(share.min()), 2))


def finish_face(cfg, B, W):
    """Face shapes on the face hair, mouth cavity and the Hindi visemes."""
    units = json.loads(B.obj.get(cast.FACE_KEYS_PROP, "[]"))
    face = W.pack_face()
    log("face keys on hair", len(hair.face_keys(face, B, units)))
    teeth = next(o for o in B.parts.values() if "teeth" in o.name)
    tongue = next(o for o in B.parts.values() if "tongue" in o.name)
    cavity = visemes.make_mouth_cavity(B.obj, teeth, B.rig, f"{cfg.NAME}.mouth_cavity")
    fit_jaw(B, (teeth, tongue))
    fit_jaw(B, (cavity,), margin=0.0115)  # the skin under the chin rises when the head and shoulders move
    keep_inside(B, cavity)
    cavity[cast.FACE_KEYS_PROP] = json.dumps(["mouth-open"])
    movers = [*B.parts.values(), cavity, face]
    for obj in movers:  # bodies stored earlier still hold teeth and tongue in the open mouth's place
        for key in obj.data.shape_keys.key_blocks[1:] if obj.data.shape_keys else []:
            key.value = 0.0
    made = visemes.build_visemes(B.obj, movers, tongue, visemes.recipes(), units)
    log("visemes", {k: len(v) for k, v in made.items() if v})
    for obj in [B.obj, *movers]:
        keys = json.loads(obj.get(cast.FACE_KEYS_PROP, "[]"))
        obj[cast.FACE_KEYS_PROP] = json.dumps(sorted(set(keys) | set(made.get(obj.name, []))))


# --------------------------------------------------------------------------- review sheet

def studio(height):
    """The light of the reference sheets: large warm key from the front left, soft fill, a faint rim, plain dark sweep.
    Returns the empty that carries it all, so the back view is lit like the front."""
    from mathutils import Vector  # pylint: disable=import-outside-toplevel
    coll = cast.probe.collection("Studio")
    scene = bpy.context.scene
    for coll_old in [c for c in bpy.data.collections if c.name.endswith("| Review")]:
        for o in list(coll_old.objects):
            bpy.data.objects.remove(o, do_unlink=True)
    world = scene.world or bpy.data.worlds.new("World")
    scene.world = world
    bg = world.node_tree.nodes.get("Background") if world.node_tree else None
    if bg:
        bg.inputs["Color"].default_value = (0.16, 0.15, 0.145, 1.0)
        bg.inputs["Strength"].default_value = 0.9
    stand = bpy.data.objects.new("Stand", None)
    coll.objects.link(stand)

    def area(name, loc, energy, size, rgb, aim):
        light = bpy.data.objects.new(name, bpy.data.lights.new(name, "AREA"))
        coll.objects.link(light)
        light.location = Vector(loc)
        light.rotation_euler = (Vector(aim) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        light.data.energy, light.data.size, light.data.color = energy, size, rgb
        light.parent = stand

    h = height
    area("Key", (-1.9, -2.7, h + 0.75), 132, 1.4, (1.0, 0.97, 0.935), (0, 0, h * 0.72))
    area("Fill", (2.4, -2.6, h * 0.8), 17, 2.6, (0.92, 0.95, 1.0), (0, 0, h * 0.6))
    area("Low", (0, -3.4, 0.7), 14, 2.5, (1.0, 0.97, 0.93), (0, 0, 0.5))
    area("RimL", (2.7, 0.6, h + 0.35), 26, 1.3, (1.0, 0.95, 0.88), (0, 0, h * 0.75))
    area("RimR", (-1.5, 2.2, h + 0.35), 9, 0.8, (1.0, 0.95, 0.89), (0, 0, h * 0.7))
    curve = [(-9.0, 0.0), (2.2, 0.0)] + [(2.2 + 1.8 * math.sin(a), 1.8 - 1.8 * math.cos(a)) for a in np.linspace(0.12, math.pi / 2, 12)] + [(4.0, 7.0)]
    mesh = bpy.data.meshes.new("Backdrop")
    mesh.from_pydata([(x, y, z) for y, z in curve for x in (-9.0, 9.0)], [], [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(curve) - 1)])
    for p in mesh.polygons:
        p.use_smooth = True
    floor = bpy.data.objects.new("Backdrop", mesh)
    floor.data.materials.append(cast.flat_material("Backdrop", (0.115, 0.098, 0.09), 0.95))
    coll.objects.link(floor)
    floor.parent = stand
    return stand


def arms_down(rig, degrees, lift=5.0):
    """Lower the arms from the A pose for the review, as in the reference. Lowered arms drag the shoulders down with them: the
    collar bones hold them up by `lift` degrees."""
    from mathutils import Matrix  # pylint: disable=import-outside-toplevel
    for side, sign in (("Left", 1), ("Right", -1)):
        for name, angle, about in (("Shoulder", -lift, "Y"), ("UpLeg", 11.0, "Z")):  # and the toes point a little outwards
            bone = rig.pose.bones[f"mixamorig:{side}{name}"]
            head = rig.matrix_world @ bone.head
            turn = Matrix.Translation(head) @ Matrix.Rotation(math.radians(angle) * sign, 4, about) @ Matrix.Translation(-head)
            bone.matrix = rig.matrix_world.inverted() @ turn @ rig.matrix_world @ bone.matrix
            bpy.context.view_layer.update()
        bone = rig.pose.bones[f"mixamorig:{side}Arm"]
        head = rig.matrix_world @ bone.head
        turn = Matrix.Translation(head) @ Matrix.Rotation(math.radians(degrees + lift) * sign, 4, "Y") @ Matrix.Translation(-head)
        bone.matrix = rig.matrix_world.inverted() @ turn @ rig.matrix_world @ bone.matrix
        bpy.context.view_layer.update()
        fore, hand = rig.pose.bones[f"mixamorig:{side}ForeArm"], rig.pose.bones[f"mixamorig:{side}Hand"]
        a, b, c = (rig.matrix_world @ q.head for q in (bone, fore, hand))
        now, line = (c - b).normalized(), (b - a).normalized()
        want = (line * 0.62 + now * 0.38).normalized()  # the elbow hangs nearly straight
        turn = Matrix.Translation(b) @ now.rotation_difference(want).to_matrix().to_4x4() @ Matrix.Translation(-b)
        fore.matrix = rig.matrix_world.inverted() @ turn @ rig.matrix_world @ fore.matrix
        bpy.context.view_layer.update()
        for name, angle in (("UpLeg", 2.6), ("Foot", -2.6)):  # the feet stand under the hips, soles flat
            bone = rig.pose.bones[f"mixamorig:{side}{name}"]
            head = rig.matrix_world @ bone.head
            turn = Matrix.Translation(head) @ Matrix.Rotation(math.radians(angle) * sign, 4, "Y") @ Matrix.Translation(-head)
            bone.matrix = rig.matrix_world.inverted() @ turn @ rig.matrix_world @ bone.matrix
            bpy.context.view_layer.update()
        rest_hand(rig, side, sign)


def rest_hand(rig, side, sign):
    """Fingers of a hanging hand: a little bent, more towards the little finger, the thumb lying near the index."""
    from mathutils import Matrix, Quaternion, Vector  # pylint: disable=import-outside-toplevel

    def bone(name):
        return rig.pose.bones[f"mixamorig:{side}Hand{name}"]

    def at(b, tail=False):
        return rig.matrix_world @ (b.tail if tail else b.head)

    def turn(b, rot):
        head = at(b)
        b.matrix = rig.matrix_world.inverted() @ Matrix.Translation(head) @ rot.to_matrix().to_4x4() @ Matrix.Translation(-head) @ rig.matrix_world @ b.matrix
        bpy.context.view_layer.update()

    wrist = at(rig.pose.bones[f"mixamorig:{side}Hand"])
    palm = (at(bone("Index1")) - wrist).cross(at(bone("Pinky1")) - wrist).normalized()
    if palm.dot(Vector((-sign, 0, 0))) < 0:  # the palm looks at the thigh
        palm = -palm
    middle = (at(bone("Middle2")) - at(bone("Middle1"))).normalized()
    for name, bends in (("Index", (12, 20, 12)), ("Middle", (17, 25, 15)), ("Ring", (21, 29, 17)), ("Pinky", (25, 31, 18))):
        first = bone(f"{name}1")
        now = (at(bone(f"{name}2")) - at(first)).normalized()
        turn(first, Quaternion().slerp(now.rotation_difference(middle), 0.55))  # close the spread
        for i, angle in enumerate(bends, 1):
            b = bone(f"{name}{i}")
            along = (at(b, True) - at(b)).normalized()
            turn(b, Quaternion(along.cross(palm).normalized(), math.radians(angle)))
    thumb = bone("Thumb1")
    now = (at(bone("Thumb3")) - at(thumb)).normalized()
    turn(thumb, Quaternion().slerp(now.rotation_difference((middle + palm * 0.35).normalized()), 0.45))


def picture_camera(cam, B_or_view, size, res):
    """Put the camera where the reference portrait was taken from. B_or_view: the solved view stored at dressing."""
    from mathutils import Matrix  # pylint: disable=import-outside-toplevel
    import cast_face as face_  # pylint: disable=import-outside-toplevel
    view = np.array(B_or_view[:7])
    centre = np.array(B_or_view[7:10])
    axes = face_.rotation(view[:3]) @ face_.FACING  # rows: right, down, away in model space
    dist = float(np.exp(view[6]))
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = axes[0], -axes[1], -axes[2], centre - axes[2] * dist
    cam.matrix_world = Matrix(m.tolist())
    high = size[1]
    wide = high * res[0] / res[1]
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.lens = float(np.exp(view[5])) * dist / wide * cam.data.sensor_width
    cam.data.shift_x = 0.5 - view[3] / wide
    cam.data.shift_y = (view[4] / high - 0.5) * high / wide


def look_at(eyes, target, share=1.0, limit=28):
    """Turn both eyeballs towards a point (review only: the file is not saved)."""
    from mathutils import Matrix, Vector  # pylint: disable=import-outside-toplevel
    mesh = eyes.data
    mw = eyes.matrix_world
    co = np.array([mw @ v.co for v in mesh.vertices])
    layers = [k.data for k in mesh.shape_keys.key_blocks] if mesh.shape_keys else [mesh.vertices]
    centres = cast.eye_centres(eyes)
    for sign in (1, -1):
        ids = np.flatnonzero(co[:, 0] * sign > 0)
        c = Vector(centres[sign].tolist())
        goal = (Vector(target) - c).normalized()
        turn = Vector((0, -1, 0)).rotation_difference(goal)
        axis, angle = turn.to_axis_angle()
        angle = min(angle * share, math.radians(limit))
        m = mw.inverted() @ Matrix.Translation(c) @ Matrix.Rotation(angle, 4, axis) @ Matrix.Translation(-c) @ mw
        for layer in layers:
            for i in ids:
                layer[int(i)].co = m @ layer[int(i)].co
    mesh.update()


def stage_render(cfg, samples=40, views=("portrait", "front", "back"), suffix="Review"):
    from mathutils import Vector  # pylint: disable=import-outside-toplevel
    from PIL import Image  # pylint: disable=import-outside-toplevel
    bpy.ops.wm.open_mainfile(filepath=str(cfg.FULL_BLEND))
    body = next(o for o in bpy.data.objects if o.get(ROLE) == "body")
    rig = next(o for o in bpy.data.objects if o.get(ROLE) == "rig")
    height = float(body.get("height_m", cfg.HEIGHT))
    stand = studio(height)
    cast.clear_cornea(next(o for o in bpy.data.objects if o.type == "MESH" and "high-poly" in o.name))
    arms_down(rig, getattr(cfg, "REVIEW_ARMS", 27), getattr(cfg, "LIFT", 4.0))
    head = np.array(rig.matrix_world @ rig.pose.bones["mixamorig:Head"].head)
    scene = bpy.context.scene
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    engines = {e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items}
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = samples
    scene.eevee.clamp_surface_direct = 2.5  # otherwise the glint in the eyes breaks up into grains
    if hasattr(scene.eevee, "use_raytracing"):
        scene.eevee.use_raytracing = True
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"  # shows the painted colours as they are
    scene.view_settings.exposure = 0.0
    face = head + [0, -0.02, 0.055]
    s = height / 1.84
    mid = np.array([0, 0, height * 0.53])
    setups = {
        "portrait": (face + np.array([-0.5, -1.24, 0.02]) * s, face + [0.02 * s, 0, -0.012 * s], 104, (900, 1200)),
        "close": (face + np.array([0.0, -0.95, 0.0]) * s, face, 105, (760, 860)),
        "profile": (face + np.array([-1.15, -0.05, 0.0]) * s, face + [0, 0.02, 0], 90, (760, 860)),
        "front": (mid + np.array([0, -6.6, 0.12]) * s, mid, 112, (620, 1200)),
        "back": (mid + np.array([0, 6.6, 0.12]) * s, mid, 112, (620, 1200)),
        "side": (mid + np.array([-6.6, 0, 0.12]) * s, mid, 112, (620, 1200)),
    }
    work = character.work_dir(cfg)
    work.mkdir(parents=True, exist_ok=True)
    tiles = []
    eyes = next(o for o in bpy.data.objects if o.type == "MESH" and "high-poly" in o.name)
    straight = [[v.co.copy() for v in layer] for layer in ([k.data for k in eyes.data.shape_keys.key_blocks] if eyes.data.shape_keys else [eyes.data.vertices])]
    for view in views:
        loc, aim, lens, res = setups[view]
        for layer, old in zip([k.data for k in eyes.data.shape_keys.key_blocks] if eyes.data.shape_keys else [eyes.data.vertices], straight):
            for v, co in zip(layer, old):
                v.co = co
        cam.data.shift_x = cam.data.shift_y = 0.0
        cam.data.sensor_fit = "AUTO"
        stand.rotation_euler[2] = {"back": math.pi, "profile": -math.pi / 2, "side": -math.pi / 2}.get(view, 0.0)
        cam.location, cam.data.lens = Vector(loc), lens
        cam.rotation_euler = (Vector(aim) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        if view == "portrait" and body.get("portrait_view"):
            picture_camera(cam, list(body["portrait_view"]), list(body["portrait_size"]), res)
        if view == "portrait":
            look_at(eyes, tuple(cam.matrix_world.translation if body.get("portrait_view") else Vector(loc)), getattr(cfg, "GAZE", 1.0))
        scene.render.resolution_x, scene.render.resolution_y = res
        path = work / f"{view}.png"
        scene.render.filepath = str(path)
        t = time.time()
        bpy.ops.render.render(write_still=True)
        log("rendered", view, f"{time.time() - t:.1f}s")
        tiles.append(Image.open(path).convert("RGB"))
    high = max(t.height for t in tiles)
    row = Image.new("RGB", (sum(t.width for t in tiles) + 6 * (len(tiles) - 1), high), (24, 22, 21))
    x = 0
    for t in tiles:
        row.paste(t, (x, high - t.height))
        x += t.width + 6
    out = PREVIEWS / f"{cfg.NAME}_MPFB_{suffix}.png"
    row.save(out)
    log("sheet", out.name, row.size)
    if cfg.CONCEPT and suffix == "Review":  # reference above, model below
        ref = Image.open(cfg.CONCEPT).convert("RGB")
        ref = ref.resize((row.width, round(ref.height * row.width / ref.width)), Image.LANCZOS)
        both = Image.new("RGB", (row.width, ref.height + 8 + row.height), (24, 22, 21))
        both.paste(ref, (0, 0))
        both.paste(row, (0, ref.height + 8))
        both.save(work / "compare.jpg", quality=90)


# --------------------------------------------------------------------------- entry point

def stage_states(cfg, samples=40):
    """Close-ups of one body part in the states the story needs. The recipe names them:
    STATES=dict(name="Ankle", bone="RightFoot", offset=(x, y, z), key=shape key, parts=object name prefix, tiles=((label, key value, parts shown), ...))."""
    from PIL import Image  # pylint: disable=import-outside-toplevel
    st = cfg.STATES
    bpy.ops.wm.open_mainfile(filepath=str(cfg.FULL_BLEND))
    body = next(o for o in bpy.data.objects if o.get(ROLE) == "body")
    rig = next(o for o in bpy.data.objects if o.get(ROLE) == "rig")
    studio(float(body.get("height_m", cfg.HEIGHT)))
    spot = np.array(rig.matrix_world @ rig.data.bones[f"mixamorig:{st['bone']}"].head_local)
    scene = bpy.context.scene
    cam = bpy.data.objects.new("Cam.State", bpy.data.cameras.new("Cam.State"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    loc, cam.data.lens = Vector(spot + np.array(st["offset"])), 85
    cam.location, cam.rotation_euler = loc, (Vector(spot + [0, 0, 0.03]) - loc).to_track_quat("-Z", "Y").to_euler()
    engines = {e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items}
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = samples
    scene.render.image_settings.file_format, scene.view_settings.view_transform = "PNG", "Standard"
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 520, 620, 100
    key = body.data.shape_keys.key_blocks[st["key"]]
    parts = [o for o in bpy.data.objects if o.name.startswith(st["parts"])]
    work, tiles = character.work_dir(cfg), []
    for label, value, shown in st["tiles"]:
        key.value = value
        for o in parts:
            o.hide_render = not shown
        scene.render.filepath = str(work / f"{st['name']}_{label}.png")
        bpy.ops.render.render(write_still=True)
        tiles.append(Image.open(scene.render.filepath).convert("RGB"))
    sheet = Image.new("RGB", (528 * len(tiles) - 8, 620), (18, 18, 20))
    for i, t in enumerate(tiles):
        sheet.paste(t, (i * 528, 0))
    sheet.save(PREVIEWS / f"{cfg.NAME}_MPFB_{st['name']}_States.png")


def main():
    import cast_recipes  # pylint: disable=import-outside-toplevel
    import cast_recipes_men  # noqa: F401  pylint: disable=import-outside-toplevel,unused-import
    import cast_recipes_women  # noqa: F401  pylint: disable=import-outside-toplevel,unused-import
    import cast_recipes_support  # noqa: F401  pylint: disable=import-outside-toplevel,unused-import
    import cast_recipes_crowd  # noqa: F401  pylint: disable=import-outside-toplevel,unused-import
    import cast_recipes_guests  # noqa: F401  pylint: disable=import-outside-toplevel,unused-import
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(prog="cast_build.py")
    parser.add_argument("--who", nargs="+", required=True)
    parser.add_argument("--stage", nargs="+", required=True, choices=["body", "dress", "refit", "render", "details", "states", "export"])
    parser.add_argument("--samples", type=int, default=40)
    args = parser.parse_args(argv)
    bpy.context.preferences.filepaths.save_version = 0
    for who in args.who:
        cfg = Config(who, cast_recipes.CAST[who])
        for stage in args.stage:
            t = time.time()
            if stage == "body":
                stage_body(cfg)
            elif stage == "dress":
                stage_dress(cfg)
            elif stage == "refit":
                stage_refit(cfg)
            elif stage == "render":
                stage_render(cfg, args.samples)
            elif stage == "details":
                stage_render(cfg, args.samples, ("close", "profile", "side"), "Details")
            elif stage == "states":
                stage_states(cfg, args.samples)
            else:
                character.stage_export(cfg, args)
            log(who, stage, f"{time.time() - t:.0f}s")


if __name__ == "__main__":
    main()
