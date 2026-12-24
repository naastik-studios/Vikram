"""Build pipeline for an MPFB cast member: shaped body, costume, review renders and the Unity export.

A character is a module (build_<name>_mpfb.py) that defines:

    NAME, OUT_DIR, BODY_BLEND, FULL_BLEND, TEXTURES
    MACROS, TARGETS, EYEBROW, SKIN, SKIN_TINT, HEIGHT      MPFB body recipe (see cast_mpfb.build_body)
    SKIN_TUNE        dict(roughness, sss, specular) for the matte painted skin
    BROWS, LASHES    (rgb, alpha power) for the Blender hair cards
    EXPORT_BROWS, EXPORT_LASHES   the same, baked into the Unity textures
    dress(B, L)      builds the costume and groom, returns outfit(...)

and optionally:

    TEXTURE_SET          painted_textures prefix generated at the start of the body stage
    after_dress(B)       extra work on the dressed file before it is saved (state shape keys)
    export_extras(body, children, rig)   the same on the Unity copy, after the visemes
    HIDDEN_BY_DEFAULT    exported object names the Unity prefab starts with switched off

The module's __main__ calls cast_character.main(sys.modules[__name__]). Stages:

    body         MPFB body, rig, eyes, brows, lashes, teeth, tongue, face units -> BODY_BLEND
    body-review  review renders of the bare body
    dress        costume, groom, mouth cavity and Hindi visemes -> FULL_BLEND
    render       turnaround and portrait sheets in Blender/Previews
    export       Unity FBX, textures and material manifest next to TEXTURES
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cast_mpfb as cast  # noqa: E402
import cast_garments as gar  # noqa: E402
import mpfb_visemes as visemes  # noqa: E402

ROOT = cast.ROOT
ROLE = cast.ROLE
PREVIEWS = ROOT / "Blender" / "Previews"
PART_MATERIALS = {  # body part name fragment -> exported material name
    "high-poly": "Eye", "eyebrow": "Eyebrows", "eyelashes": "Eyelashes", "teeth": "Teeth", "tongue": "Tongue",
}
STATE_PREFIX = "STATE_"  # story-state shape keys (swelling and the like), kept through the export


def save_blend(path, compress=True):
    """Save the open file without the user's own folder, which Blender keeps in its file browser (the repository is public)."""
    for screen in bpy.data.screens:
        for space in (space for area in screen.areas for space in area.spaces if space.type == "FILE_BROWSER"):
            if space.params is not None:
                space.params.directory = b"." * 600  # the old text stays behind a shorter one
                space.params.directory = b"//"
    bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=compress)


def log(*parts):
    print("[character]", *parts, flush=True)


def work_dir(cfg):
    return ROOT / "Renders" / f"{cfg.NAME}_MPFB"


# --------------------------------------------------------------------------- body and landmarks

class Body:
    """The rest body of a character file: world-space vertices, normals, polygons, rig and landmarks."""

    def __init__(self, name):
        self.name = name
        self.obj = next(o for o in bpy.data.objects if o.get(ROLE) == "body")
        self.rig = next(o for o in bpy.data.objects if o.get(ROLE) == "rig")
        self.parts = {o.name.split(".")[-1]: o for o in bpy.data.objects if o.get(ROLE) == "bodypart"}
        self.world, self.normals, self.polys = cast.rest_mesh(self.obj)
        self.visible = cast.visible_mask(self.obj)
        self.bvh = cast.body_bvh(self.world, self.polys, self.visible)
        self.coll = cast.probe.collection(f"{name} | Costume")
        self._edges = None
        self.moves = {}  # bone name -> world matrix that carries its skin from the rest pose to the dressing stance

    def _skin_rows(self, obj):
        """Per vertex the blended 3 x 4 matrix of the dressing stance."""
        n = len(obj.data.vertices)
        mix, total = np.zeros((n, 12)), np.zeros(n)
        index = {g.index: self.moves[g.name][:3].ravel() for g in obj.vertex_groups if g.name in self.moves}
        for v in obj.data.vertices:
            for g in v.groups:
                if g.group in index and g.weight > 0:
                    mix[v.index] += g.weight * index[g.group]
                    total[v.index] += g.weight
        loose = total < 1e-6
        mix[~loose] /= total[~loose, None]
        mix[loose] = np.eye(4)[:3].ravel()
        return mix.reshape(n, 3, 4)

    def take_stance(self):
        """Measure and dress the body in the pose the rig holds now (arms hanging) instead of the rest pose. Clothes
        cut on raised arms bunch up at the shoulders as soon as the arms come down."""
        bpy.context.view_layer.update()
        mw = np.array(self.rig.matrix_world)
        back = np.linalg.inv(mw)
        self.moves = {b.name: mw @ np.array(b.matrix) @ np.linalg.inv(np.array(b.bone.matrix_local)) @ back for b in self.rig.pose.bones}
        m = self._skin_rows(self.obj)
        self.world = np.einsum("nij,nj->ni", m[:, :, :3], self.world) + m[:, :, 3]
        self.normals = np.einsum("nij,nj->ni", m[:, :, :3], self.normals)
        self.normals /= np.linalg.norm(self.normals, axis=1, keepdims=True) + 1e-12
        self.bvh = cast.body_bvh(self.world, self.polys, self.visible)

    def leave_stance(self, objs, shaded=None):
        """Carry finished, weighted pieces back to the rest pose, so that the rig brings them exactly to what was sewn.
        shaded: name of a piece with sleeves -> 0..1 per vertex. It also keeps the surface directions of the stance, because the
        game turns the stored directions with the bones and those of the rest pose are folded over beside the arms. Where the
        value is above 0 (under the arms) the cloth was crushed in the stance: there it is drawn smooth between spread arms."""
        for obj in objs:
            m = self._skin_rows(obj)
            directions = None
            if shaded and obj.name in shaded:
                old = obj.data.attributes.get("custom_normal")
                if old is not None:
                    obj.data.attributes.remove(old)
                obj.data.update()
                directions = np.array([c.vector[:] for c in obj.data.corner_normals]) @ np.array(obj.matrix_world)[:3, :3].T
            mw = np.array(obj.matrix_world)
            co = np.empty(len(m) * 3)
            obj.data.vertices.foreach_get("co", co)
            p = co.reshape(-1, 3) @ mw[:3, :3].T + mw[:3, 3]
            p = np.linalg.solve(m[:, :, :3], (p - m[:, :, 3])[..., None])[..., 0]
            p = (p - mw[:3, 3]) @ np.linalg.inv(mw[:3, :3]).T
            if directions is not None and not obj.get("relaxed"):
                e, soft = np.array([x.vertices[:] for x in obj.data.edges]), shaded[obj.name][:, None]
                count = np.maximum(np.bincount(e.ravel(), minlength=len(p)), 1)[:, None]
                for _ in range(150):
                    mean = np.zeros_like(p)
                    np.add.at(mean, e[:, 0], p[e[:, 1]])
                    np.add.at(mean, e[:, 1], p[e[:, 0]])
                    p += 0.7 * soft * (mean / count - p)
                obj["relaxed"] = True
            obj.data.vertices.foreach_set("co", p.astype(np.float32).ravel())
            obj.data.update()
            if directions is not None:
                corner = np.array([c.vertex_index for c in obj.data.loops])
                rest = np.linalg.solve(m[corner][:, :, :3], directions[..., None])[..., 0] @ np.linalg.inv(mw[:3, :3]).T
                rest /= np.linalg.norm(rest, axis=1, keepdims=True) + 1e-12
                now, soft = np.array([c.vector[:] for c in obj.data.corner_normals]), np.clip(2 * shaded[obj.name][corner, None], 0, 1)
                rest = rest * (1 - soft) + now * soft
                rest /= np.linalg.norm(rest, axis=1, keepdims=True) + 1e-12
                obj.data.normals_split_custom_set(rest.tolist())
        for b in self.rig.pose.bones:
            b.matrix_basis.identity()
        bpy.context.view_layer.update()

    @property
    def edges(self):
        if self._edges is None:
            self._edges = gar.mesh_edges(self.polys)
        return self._edges

    def bone(self, name, tail=False):
        if self.moves:
            b = self.rig.pose.bones[f"mixamorig:{name}"]
            return np.array(self.rig.matrix_world @ (b.tail if tail else b.head))
        b = self.rig.data.bones[f"mixamorig:{name}"]
        return np.array(self.rig.matrix_world @ (b.tail_local if tail else b.head_local))

    def weights(self, *bones):
        return cast.group_weights(self.obj, {f"mixamorig:{b}" for b in bones})

    def group(self, name):
        return cast.group_weights(self.obj, {name}) > 0.5

    def hands(self):
        return self.weights("LeftHand", "RightHand", *[f"{s}Hand{f}{i}" for s in ("Left", "Right")
                                                        for f in ("Thumb", "Index", "Middle", "Ring", "Pinky") for i in (1, 2, 3)])

    def feet(self):
        return self.weights("LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase")

    def landmarks(self):
        L = {}
        L["hips"] = self.bone("Hips")
        L["spine"] = self.bone("Spine")
        L["spine1"] = self.bone("Spine1")
        L["spine2"] = self.bone("Spine2")
        L["neck"] = self.bone("Neck")
        L["head"] = self.bone("Head")
        for side in ("Left", "Right"):
            for b in ("Shoulder", "Arm", "ForeArm", "Hand", "UpLeg", "Leg", "Foot", "ToeBase"):
                L[side + b] = self.bone(side + b)
        scalp = self.group("scalp") & self.visible
        L["scalp"] = self.world[scalp]
        L["top"] = float(self.world[self.visible][:, 2].max())
        brows = next(o for k, o in self.parts.items() if "eyebrow" in k)
        bco = np.array([brows.matrix_world @ v.co for v in brows.data.vertices])
        L["brow_top"] = float(bco[:, 2].max())
        L["brow_bottom"] = float(bco[:, 2].min())
        lips = self.group("lips") & self.visible
        L["mouth"] = self.world[lips].mean(axis=0)
        L["lips"] = self.world[lips]
        ears = self.group("ears") & self.visible
        L["ears"] = self.world[ears]
        L["waist_z"] = float(L["spine"][2] * 0.55 + L["spine1"][2] * 0.45)
        L["neck_base_z"] = float(L["neck"][2] - 0.02)
        L["ankle_z"] = float(L["LeftFoot"][2])
        L["knee_z"] = float(L["LeftLeg"][2])
        return L


# --------------------------------------------------------------------------- skin paint and cover

def face_frame(L):
    mouth = L["mouth"]
    ears = L["ears"]
    return mouth, float(ears[:, 2].mean()), float(np.abs(ears[:, 0]).mean())


def beard_mask(B, L, chin_depth=0.07, cheek_rise=0.035, cheek_top=0.028, moustache_band=0.45, sideburn_drop=0.01):
    """Per-vertex beard weight: jaw, chin and cheeks below a cheek line, outside the lips and mouth."""
    w = B.world
    mouth, ear_z, ear_x = face_frame(L)
    lips = L["lips"]
    lip_half = float(np.abs(lips[:, 0] - mouth[0]).max())
    x = w[:, 0] - mouth[0]
    z = w[:, 2] - mouth[2]
    y = w[:, 1]
    ax = np.abs(x)
    head = B.weights("Head", "Neck", "Jaw") > 0.3
    upper = np.interp(ax, [0, lip_half + 0.003, lip_half + 0.016, ear_x * 0.72, ear_x * 0.92],
                      [0.004, 0.004, 0.006, cheek_top, ear_z - mouth[2] - sideburn_drop])
    lower = -chin_depth + cheek_rise * np.clip(ax / ear_x, 0, 1) ** 1.5
    front = y < (L["ears"][:, 1].mean() + 0.012)
    outer = ~B.group("lips") & ~((ax < lip_half + 0.01) & (y > mouth[1] + 0.004) & (np.abs(z) < 0.013))
    lip_zone = (ax < lip_half + 0.002) & (z > -0.01) & (z < 0.01)
    inside = np.minimum(upper - z, z - lower)
    core = np.clip(inside / 0.007, 0, 1) * (B.visible & head & front & outer & ~lip_zone & (ax < ear_x + 0.01))
    above_lip = (ax < lip_half * 0.85) & (z > 0.005) & (z < 0.015)
    return np.maximum(core, above_lip * B.visible * outer * moustache_band)


def paint_into_skin(B, layers, suffix="_Beard"):
    """Rasterise per-vertex weights into the skin texture through the body UVs, one layer over the next.

    layers: dicts with weight (per vertex), rgb (sRGB 0-1), opacity, blur (px), stipple (hair grain) and
    matte (adds to the groom mask that makes the painted area rough in Blender and Unity)."""
    from PIL import Image, ImageDraw, ImageFilter  # pylint: disable=import-outside-toplevel
    import painted_textures as paint  # pylint: disable=import-outside-toplevel
    skin_path = Path(B.obj["painted_skin"])
    skin = Image.open(skin_path).convert("RGB")
    size = skin.size
    uv = B.obj.data.uv_layers.active.data
    out = np.asarray(skin, np.float64) / 255
    matte = np.zeros(out.shape[:2])
    for n, layer in enumerate(layers):
        weight = layer["weight"]
        mask = Image.new("L", size, 0)
        draw = ImageDraw.Draw(mask)
        for poly in B.obj.data.polygons:
            w = float(np.mean([weight[i] for i in poly.vertices]))
            if w <= 0.01:
                continue
            pts = [(uv[li].uv[0] * size[0], (1 - uv[li].uv[1]) * size[1]) for li in poly.loop_indices]
            draw.polygon(pts, fill=int(w * 255))
        mask = mask.filter(ImageFilter.GaussianBlur(layer.get("blur", 6)))
        cells = (220, 220) if layer.get("stipple") else (8, 160)
        grain = paint.tile_noise((size[1], size[0]), cells, np.random.default_rng(23 + n), 2)
        opacity = layer["opacity"]
        a = (np.asarray(mask, np.float64) / 255)[..., None] * opacity * (0.7 + 0.3 * grain[..., None])
        out = out * (1 - a) + np.array(layer["rgb"])[None, None, :] * a
        if layer.get("matte", True):
            matte = np.maximum(matte, np.clip(a[..., 0] / max(opacity, 1e-6), 0, 1))
    stem = skin_path.stem.replace(suffix, "")
    target = skin_path.with_name(stem + suffix + ".png")
    Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8)).save(target)
    mask_path = skin_path.with_name(stem + "_GroomMask.png")
    Image.fromarray((matte * 255).astype(np.uint8)).save(mask_path)
    cast.swap_images(B.obj, skin_path.name, target)
    cast.groom_mask(B.obj, mask_path)
    B.obj["painted_skin"] = str(target)
    B.obj["groom_mask"] = str(mask_path)
    return target


def hide_skin(B, covered):
    """Remove skin under the costume (MASK modifier on a Delete.* group; the MPFB export bakes it)."""
    label = f"Delete.{B.name}_Costume"
    group = B.obj.vertex_groups.get(label) or B.obj.vertex_groups.new(name=label)
    group.add([int(i) for i in np.flatnonzero(covered)], 1.0, "REPLACE")
    mod = B.obj.modifiers.get(label) or B.obj.modifiers.new(label, "MASK")
    mod.vertex_group = group.name
    mod.invert_vertex_group = True
    mod.show_render = mod.show_viewport = True
    log("hidden skin vertices", int(covered.sum()))


def swelling_delta(co, centre, radius, amount):
    """World-space push for a soft radial swelling around a point, a little longer along the leg."""
    centre = np.asarray(centre, np.float64)
    d = co - centre
    d[:, 2] *= 0.7
    f = np.clip(1 - np.linalg.norm(d, axis=1) / radius, 0, 1)
    fall = f * f * (3 - 2 * f)
    radial = co - centre
    radial[:, 2] = 0
    radial /= np.linalg.norm(radial, axis=1, keepdims=True) + 1e-9
    return radial * (amount * fall)[:, None]


def swelling_key(obj, name, centre, radius, amount, world=None):
    """Story-state shape key: soft swelling around a point (the injured ankle), off by default."""
    if obj.data.shape_keys is None:
        obj.shape_key_add(name="Basis", from_mix=False)
    basis = np.empty(len(obj.data.vertices) * 3, np.float64)
    obj.data.shape_keys.reference_key.data.foreach_get("co", basis)
    basis = basis.reshape(-1, 3)
    mw = np.array(obj.matrix_world)
    co = basis @ mw[:3, :3].T + mw[:3, 3] if world is None else world
    delta = swelling_delta(co, centre, radius, amount)
    fall = np.linalg.norm(delta, axis=1)
    local = delta @ np.linalg.inv(mw[:3, :3]).T
    key = obj.data.shape_keys.key_blocks.get(name) or obj.shape_key_add(name=name, from_mix=False)
    key.data.foreach_set("co", (basis + local).astype(np.float32).ravel())
    key.value = 0.0
    log("state key", name, "on", obj.name, int((fall > 0).sum()), "verts")
    return key


def outfit(garments=(), head=(), face=(), overrides=None):
    """What finish_dress needs: garments (body weights, optional per-object override by name), pieces
    locked to the head, and pieces that follow the face shapes and visemes (moustache)."""
    return {"garments": list(garments), "head": list(head), "face": list(face), "overrides": dict(overrides or {})}


# --------------------------------------------------------------------------- review rig and renders

def review_rig(name, subject_height):
    coll = cast.probe.collection(f"{name} | Review")
    world = bpy.context.scene.world or bpy.data.worlds.new("World")
    bpy.context.scene.world = world
    if hasattr(world, "use_nodes") and not world.use_nodes:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.055, 0.052, 0.05, 1.0)
        bg.inputs["Strength"].default_value = 1.0
    head_z = subject_height - 0.12

    def camera(cam_name, loc, target, lens):
        cam = bpy.data.objects.get(cam_name) or bpy.data.objects.new(cam_name, bpy.data.cameras.new(cam_name))
        if cam.name not in coll.objects:
            coll.objects.link(cam)
        cam.location = Vector(loc)
        cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        return cam

    def area(light_name, loc, energy, size, rgb=(1, 1, 1)):
        light = bpy.data.objects.get(light_name) or bpy.data.objects.new(light_name, bpy.data.lights.new(light_name, "AREA"))
        if light.name not in coll.objects:
            coll.objects.link(light)
        light.location = Vector(loc)
        light.rotation_euler = (Vector((0, 0, subject_height * 0.6)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        light.data.energy = energy
        light.data.size = size
        light.data.color = rgb

    area("Key", (-2.2, -3.0, 2.8), 620, 2.0, (1.0, 0.94, 0.86))
    area("Fill", (2.6, -2.4, 1.4), 120, 3.0, (0.85, 0.9, 1.0))
    area("Rim", (0.8, 3.0, 2.6), 520, 1.5, (1.0, 0.92, 0.8))
    floor = bpy.data.objects.get("Floor")
    if floor is None:
        mesh = bpy.data.meshes.new("Floor")
        mesh.from_pydata([(-4, -4, 0), (4, -4, 0), (4, 4, 0), (-4, 4, 0)], [], [(0, 1, 2, 3)])
        floor = bpy.data.objects.new("Floor", mesh)
        coll.objects.link(floor)
        floor.data.materials.append(cast.flat_material("Floor", (0.06, 0.055, 0.05), 0.9))
    mid = subject_height * 0.52
    return {
        "Front": camera("Cam.Front", (0, -6.2, mid), (0, 0, mid), 50),
        "ThreeQuarter": camera("Cam.ThreeQuarter", (3.9, -4.8, mid), (0, 0, mid), 50),
        "Side": camera("Cam.Side", (6.2, 0, mid), (0, 0, mid), 50),
        "Back": camera("Cam.Back", (0, 6.2, mid), (0, 0, mid), 50),
        "FaceFront": camera("Cam.FaceFront", (0, -1.15, head_z), (0, 0, head_z - 0.01), 85),
        "FaceThreeQuarter": camera("Cam.FaceThreeQuarter", (0.7, -0.9, head_z + 0.02), (0, 0, head_z - 0.01), 85),
        "FaceProfile": camera("Cam.FaceProfile", (1.15, -0.02, head_z), (0, 0, head_z - 0.01), 85),
    }


def render_sheet(cfg, cams, panels, out_png, samples=48):
    scene = bpy.context.scene
    engines = {e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items}
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = samples
    scene.render.image_settings.file_format = "PNG"
    scene.render.resolution_percentage = 100
    transforms = [i.identifier for i in bpy.types.ColorManagedViewSettings.bl_rna.properties["view_transform"].enum_items]
    scene.view_settings.view_transform = "AgX" if "AgX" in transforms else "Filmic"
    scene.view_settings.exposure = -0.6
    try:
        looks = [i.identifier for i in scene.view_settings.bl_rna.properties["look"].enum_items]
        punchy = next((n for n in looks if "Punchy" in n), None)
        if punchy:
            scene.view_settings.look = punchy
    except (KeyError, TypeError):
        pass
    from PIL import Image  # pylint: disable=import-outside-toplevel
    tiles = []
    work = work_dir(cfg)
    work.mkdir(parents=True, exist_ok=True)
    for cam_key, w, h in panels:
        scene.camera = cams[cam_key]
        scene.render.resolution_x, scene.render.resolution_y = w, h
        path = work / f"{cam_key}.png"
        scene.render.filepath = str(path)
        start = time.time()
        bpy.ops.render.render(write_still=True)
        log("rendered", cam_key, f"{time.time() - start:.1f}s")
        tiles.append(Image.open(path).convert("RGB"))
    height = max(t.height for t in tiles)
    sheet = Image.new("RGB", (sum(t.width for t in tiles) + 8 * (len(tiles) - 1), height), (18, 18, 20))
    x = 0
    for t in tiles:
        sheet.paste(t, (x, height - t.height))
        x += t.width + 8
    out_png.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_png)
    log("sheet", out_png, sheet.size)


# --------------------------------------------------------------------------- stages

def clear_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)


def stage_body(cfg, _args):
    if getattr(cfg, "TEXTURE_SET", None):
        import painted_textures as paint  # pylint: disable=import-outside-toplevel
        for path in paint.generate(cfg.TEXTURES, prefix=cfg.TEXTURE_SET):
            log("texture", path.name)
    clear_scene()
    coll = cast.probe.collection(f"{cfg.NAME} | Character")
    made = cast.build_body(cfg.NAME, cfg.MACROS, cfg.TARGETS, cfg.EYEBROW, cfg.SKIN, cfg.SKIN_TINT,
                           target_height=cfg.HEIGHT, collection=coll)
    body = made["body"]
    body["height_m"] = made["height"]
    cast.tune_skin(body, **cfg.SKIN_TUNE)
    cast.tune_eyes(made["parts"]["eyes"])
    cast.tune_hair_cards(made["parts"]["eyebrows"], *cfg.BROWS)
    cast.tune_hair_cards(made["parts"]["eyelashes"], *cfg.LASHES)
    review_rig(cfg.NAME, made["height"])
    cfg.OUT_DIR.mkdir(parents=True, exist_ok=True)
    save_blend(cfg.BODY_BLEND, compress=False)
    log("saved", cfg.BODY_BLEND, "height", round(made["height"], 3))


def stage_body_review(cfg, args):
    bpy.ops.wm.open_mainfile(filepath=str(cfg.BODY_BLEND))
    body = next(o for o in bpy.data.objects if o.get(ROLE) == "body")
    cams = review_rig(cfg.NAME, body.get("height_m", cfg.HEIGHT))
    render_sheet(cfg, cams, [("FaceFront", 640, 760), ("FaceThreeQuarter", 640, 760), ("FaceProfile", 640, 760), ("Front", 560, 1000)],
                 PREVIEWS / f"{cfg.NAME}_MPFB_Body.png", args.samples)


def stage_dress(cfg, _args):
    bpy.ops.wm.open_mainfile(filepath=str(cfg.BODY_BLEND))
    B = Body(cfg.NAME)
    L = B.landmarks()
    log("landmarks waist", round(L["waist_z"], 3), "neck", round(L["neck_base_z"], 3), "brow", round(L["brow_top"], 3),
        "knee", round(L["knee_z"], 3), "ankle", round(L["ankle_z"], 3))
    finish_dress(cfg, B, cfg.dress(B, L))


def finish_dress(cfg, B, made):
    """Rig weights, face shapes on the face pieces, mouth cavity and the Hindi visemes; saves FULL_BLEND."""
    garments, head, face, overrides = made["garments"], made["head"], made["face"], made["overrides"]
    for g in garments:
        co = np.array([g.matrix_world @ v.co for v in g.data.vertices])
        ext = co.max(axis=0) - co.min(axis=0)
        if ext[2] > 0.3 and max(ext[0], ext[1]) < 0.05:
            log("thin tall piece", g.name, np.round(co.min(axis=0), 3), np.round(ext, 3))
    for g in garments:
        cast.transfer_weights(g, B.obj, B.rig, B.world, B.visible, override=overrides.get(g.name))
    for g in head:
        cast.transfer_weights(g, B.obj, B.rig, B.world, B.visible, override=overrides.get(g.name, gar.head_only))
    for g in face:
        cast.transfer_weights(g, B.obj, B.rig, B.world, B.visible, override=overrides.get(g.name))

    units = json.loads(B.obj.get(cast.FACE_KEYS_PROP, "[]"))
    moving = []
    for g in face:
        keys = cast.transfer_face_keys(g, B.obj, B.world, B.visible, units, reach=0.03)
        log("face keys on", g.name, len(keys))
        if keys:
            moving.append(g)
        else:  # too far from the moving skin: a static piece (its thickness can then be applied on export)
            if g.data.shape_keys:
                g.shape_key_clear()
            g[cast.FACE_KEYS_PROP] = "[]"

    teeth = next(o for o in B.parts.values() if "teeth" in o.name)
    cavity = visemes.make_mouth_cavity(B.obj, teeth, B.rig, f"{cfg.NAME}.mouth_cavity")
    cavity[cast.FACE_KEYS_PROP] = json.dumps(["mouth-open"])
    tongue = next(o for o in B.parts.values() if "tongue" in o.name)
    movers = [*B.parts.values(), cavity, *moving]
    made_keys = visemes.build_visemes(B.obj, movers, tongue, visemes.recipes(), units)
    log("visemes", {k: len(v) for k, v in made_keys.items() if v})
    for obj in [B.obj, *movers]:
        keys = json.loads(obj.get(cast.FACE_KEYS_PROP, "[]"))
        obj[cast.FACE_KEYS_PROP] = json.dumps(sorted(set(keys) | set(made_keys.get(obj.name, []))))
    if hasattr(cfg, "after_dress"):
        cfg.after_dress(B)
    save_blend(cfg.FULL_BLEND, compress=False)
    log("saved", cfg.FULL_BLEND, len(garments), "garment pieces,", len(head), "head pieces,", len(face), "face pieces")


def stage_render(cfg, args):
    bpy.ops.wm.open_mainfile(filepath=str(cfg.FULL_BLEND))
    body = next(o for o in bpy.data.objects if o.get(ROLE) == "body")
    cams = review_rig(cfg.NAME, body.get("height_m", cfg.HEIGHT))
    render_sheet(cfg, cams, [("Front", 620, 1100), ("ThreeQuarter", 620, 1100), ("Side", 620, 1100), ("Back", 620, 1100)],
                 PREVIEWS / f"{cfg.NAME}_MPFB_Turnaround.png", args.samples)
    render_sheet(cfg, cams, [("FaceFront", 640, 760), ("FaceThreeQuarter", 640, 760), ("FaceProfile", 640, 760)],
                 PREVIEWS / f"{cfg.NAME}_MPFB_Portrait.png", args.samples)


# --------------------------------------------------------------------------- Unity export

def apply_modifier(obj, name):
    with bpy.context.temp_override(object=obj, active_object=obj, selected_objects=[obj], selected_editable_objects=[obj]):
        bpy.ops.object.modifier_apply(modifier=name)


def diffuse_image(obj):
    """The image that colours a body part (MPFB names it diffuseTexture; fall back to any image)."""
    images = []
    for slot in obj.material_slots:
        if slot.material and slot.material.node_tree:
            images += [n for n in slot.material.node_tree.nodes if n.type == "TEX_IMAGE" and n.image]
    node = next((n for n in images if "diffuse" in n.name.lower()), images[0] if images else None)
    return Path(bpy.path.abspath(node.image.filepath)) if node else None


def hair_card_texture(src, dst, rgb, alpha_power):
    """Bake the Blender hair-card tune (solid dark colour, alpha curve) into a texture Unity can use as is."""
    from PIL import Image  # pylint: disable=import-outside-toplevel
    rgba = np.asarray(Image.open(src).convert("RGBA"), np.float64) / 255
    out = np.empty_like(rgba)
    out[..., :3] = np.array(rgb)[None, None, :]
    out[..., 3] = rgba[..., 3] ** alpha_power
    Image.fromarray((out * 255).round().astype(np.uint8), "RGBA").save(dst)


def skin_metal_smooth(mask_path, dst, skin_smooth, hair_smooth, albedo=None):
    """URP metallic/smoothness map: R metallic (0), A smoothness (matte where the groom is painted)."""
    from PIL import Image  # pylint: disable=import-outside-toplevel
    mask = np.asarray(Image.open(mask_path).convert("L"), np.float64) / 255
    if albedo is not None:  # hair and shade pictured on the skin are matte as well
        rgb = np.asarray(Image.open(albedo).convert("RGB").resize(mask.shape[::-1], Image.BOX), np.float64) / 255
        t = np.clip(((rgb ** 2.2) @ [0.2126, 0.7152, 0.0722] - 0.02) / 0.055, 0, 1)
        mask = np.maximum(mask, 1 - t)
    out = np.zeros(mask.shape + (4,), np.uint8)
    out[..., 3] = ((skin_smooth * (1 - mask) + hair_smooth * mask) * 255).round().astype(np.uint8)
    Image.fromarray(out, "RGBA").save(dst)


def bsdf_of(mat):
    return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if mat and mat.node_tree else None


def stage_export(cfg, _args):
    """Unity copy: MPFB export copy with the macros baked, covered skin and helpers removed, garment thickness
    applied, face units (FX_), Hindi visemes (VIS_) and story states (STATE_) rebuilt on the baked meshes,
    one material per surface, plus a material manifest the Unity importer turns into URP materials."""
    from PIL import Image  # pylint: disable=import-outside-toplevel
    name, tex = cfg.NAME, cfg.TEXTURES
    out_fbx = tex.parent / f"{name}.fbx"
    out_manifest = tex.parent / f"{name}_Materials.json"
    out_report = work_dir(cfg) / f"{name}_Export_Report.json"
    probe = cast.probe
    bpy.ops.wm.open_mainfile(filepath=str(cfg.FULL_BLEND))
    probe.enable_mpfb()
    svc = probe.mpfb()
    body = next(o for o in bpy.data.objects if o.get(ROLE) == "body")
    rig = next(o for o in bpy.data.objects if o.get(ROLE) == "rig")
    log("eye bones moved to the middle of the eyes, mm", cast.seat_eye_bones(rig, next(o for o in bpy.data.objects if o.type == "MESH" and "high-poly" in o.name)))
    original_bones = [b.name for b in rig.data.bones]
    data = visemes.recipes()
    face_paths = probe.expression_unit_targets(svc)
    unit_names = [p.name.replace(".target.gz", "") for p in face_paths]
    keep = set(unit_names)
    skin_path = Path(body["painted_skin"])
    groom_mask = Path(body["groom_mask"])
    skin_group = next((n for n in body.material_slots[0].material.node_tree.nodes if n.type == "GROUP"), None)
    skin_rough = float(skin_group.inputs["Roughness"].default_value) if skin_group and "Roughness" in skin_group.inputs else body.get("skin_rough", 0.66)

    for obj in bpy.data.objects:  # pieces hidden for the review (state props) still go to Unity
        if obj.get(ROLE) in ("garment", "groom"):
            obj.hide_render = False
            obj.hide_set(False)
    suffix = ".export"
    staging = probe.collection(f"{name} | Export copy")
    copy_root = svc["ExportService"].create_character_copy(body, name_suffix=suffix, place_in_collection=staging)
    copy_body = svc["ObjectService"].find_object_of_type_amongst_nearest_relatives(copy_root)
    children = []
    for child in svc["ObjectService"].get_list_of_children(copy_root):
        if child == copy_body:
            continue
        if child.type != "MESH":
            bpy.data.objects.remove(child, do_unlink=True)
            continue
        children.append(child)
    log("export copy:", copy_root.name, copy_body.name, len(children), "child meshes")

    # Body: bake the shape macros/targets, reload the face units, bake masks (covered skin, helpers).
    for key in list(copy_body.data.shape_keys.key_blocks)[::-1]:
        if key.name in keep or key.name.startswith((data["prefix"], STATE_PREFIX)):
            copy_body.shape_key_remove(key)
    svc["TargetService"].bake_targets(copy_body)
    probe.load_face_targets(svc, copy_body, face_paths)
    before = len(copy_body.data.vertices)
    svc["ExportService"].bake_modifiers_remove_helpers(copy_body, bake_masks=True, bake_subdiv=False,
                                                       remove_helpers=True, also_proxy=True)
    log("body verts", before, "->", len(copy_body.data.vertices), "after removing helpers and covered skin")

    # Children: no subdivision; garment and hair thickness applied (FBX export does not apply modifiers).
    movers = []
    for child in [copy_body, *children]:
        for modifier in list(child.modifiers):
            if modifier.type == "SUBSURF":
                child.modifiers.remove(modifier)
            elif modifier.type == "SOLIDIFY":
                apply_modifier(child, modifier.name)
        if child is not copy_body and child.data.shape_keys and any(k.name in keep or k.name.startswith(data["prefix"])
                                                                    for k in child.data.shape_keys.key_blocks):
            movers.append(child)
    tongue = next((c for c in movers if "tongue" in c.name.lower()), None)
    made = visemes.build_visemes(copy_body, movers, tongue, data, unit_names)
    for obj in [copy_body, *movers]:
        for key in obj.data.shape_keys.key_blocks if obj.data.shape_keys else []:
            if key.name in keep:
                key.name = "FX_" + key.name
    log("visemes on export copy", {k: len(v) for k, v in made.items() if v})
    if hasattr(cfg, "export_extras"):
        cfg.export_extras(copy_body, children, copy_root)

    # Static pieces (no face shapes) merge per material: one skinned renderer per surface in Unity.
    groups = {}
    for child in children:
        if child in movers or child.get(ROLE) not in ("garment", "groom") or not child.data.materials:
            continue
        if child.get("keep_separate"):
            continue
        groups.setdefault(child.data.materials[0].name, []).append(child)
    for mat_name, group in groups.items():
        label = mat_name[len(name) + 1:] if mat_name.startswith(name + "_") else mat_name
        target = group[0]
        if len(group) > 1:
            with bpy.context.temp_override(active_object=target, object=target, selected_objects=group,
                                           selected_editable_objects=group):
                bpy.ops.object.join()
            for other in group[1:]:
                children.remove(other)
        target.name = f"{name}.{label}{suffix}"
    log("merged static pieces:", {k: len(v) for k, v in groups.items()}, "->", len(children), "child meshes")

    # Materials: one per surface; textures live next to the FBX.
    manifest = []

    def entry(mat_name, albedo=None, color=(1, 1, 1), smoothness=0.3, metallic=0.0, alpha_clip=None, two_sided=False, metal_smooth=None,
              normal=None, detail=None, tiling=(1, 1), kind="", detail_scale=1.0):
        manifest.append({"name": mat_name, "albedo": albedo or "", "color": list(color), "smoothness": round(smoothness, 3),
                         "metallic": round(metallic, 3), "alphaClip": alpha_clip if alpha_clip is not None else -1.0,
                         "twoSided": two_sided, "metalSmooth": metal_smooth or "", "normal": normal or "", "detail": detail or "",
                         "tiling": [round(float(t), 3) for t in tiling], "kind": kind, "detailScale": round(float(detail_scale), 3)})

    def single_material(obj, mat):
        obj.data.materials.clear()
        obj.data.materials.append(mat)
        for poly in obj.data.polygons:
            poly.material_index = 0

    skin_tex = skin_path.name
    metal_smooth = f"{name}_Skin_MetalSmooth.png"
    skin_normal = Path(body["skin_normal"]).name if "skin_normal" in body else None  # strand-hair cast (cast_build.py)
    if skin_normal:
        skin_rough = 0.52
    skin_metal_smooth(groom_mask, tex / metal_smooth, 1 - skin_rough, 0.06, tex / skin_tex if skin_normal else None)
    single_material(copy_body, cast.image_material(f"{name}_Skin", tex / skin_tex, skin_rough, specular=0.3))
    entry(f"{name}_Skin", skin_tex, smoothness=1.0, metal_smooth=metal_smooth, normal=skin_normal, kind="skin" if skin_normal else "")

    seen = set()
    taken = {f"{name}_body"}
    for child in children:
        raw = child.name[:-len(suffix)] if child.name.endswith(suffix) else child.name
        role = child.get(ROLE)
        part_key = next((k for k in PART_MATERIALS if k in raw), None) if role == "bodypart" else None
        if part_key:
            label = PART_MATERIALS[part_key]
            src = diffuse_image(child)
            mat_name = f"{name}_{label}"
            if label == "Eye":
                tex_name = f"{name}_Eye.png"
                alpha = np.asarray(Image.open(tex / tex_name).convert("RGBA"))[..., 3]
                entry(mat_name, tex_name, smoothness=0.82, alpha_clip=0.5 if alpha.min() < 250 else None)
            elif label in ("Eyebrows", "Eyelashes"):
                tex_name = f"{name}_{label}.png"
                rgb, power = cfg.EXPORT_BROWS if label == "Eyebrows" else cfg.EXPORT_LASHES
                hair_card_texture(src, tex / tex_name, rgb, power)
                entry(mat_name, tex_name, smoothness=0.1, alpha_clip=0.35, two_sided=True)
            else:
                tex_name = f"{name}_{label}.png"
                Image.open(src).convert("RGBA").save(tex / tex_name)
                entry(mat_name, tex_name, smoothness=0.55 if label == "Teeth" else 0.45)
            single_material(child, cast.image_material(mat_name, tex / tex_name, 0.4))
        elif role == "cavity":
            mat = cast.flat_material(f"{name}_MouthCavity", (0.12, 0.03, 0.03), 0.7)
            single_material(child, mat)
            entry(mat.name, None, (0.12, 0.03, 0.03), 0.25)
        else:
            for slot in child.material_slots:
                mat = slot.material
                if mat is None or mat.name in seen:
                    continue
                seen.add(mat.name)
                bsdf = bsdf_of(mat)
                image = next((n.image for n in mat.node_tree.nodes if n.type == "TEX_IMAGE" and n.image), None)
                tex_name = Path(bpy.path.abspath(image.filepath)).name if image else None
                rough = float(bsdf.inputs["Roughness"].default_value) if bsdf else 0.8
                metal = float(bsdf.inputs["Metallic"].default_value) if bsdf else 0.0
                if mat.get("hair_cards"):
                    entry(mat.name, tex_name, smoothness=0.5, alpha_clip=0.33, two_sided=True, kind="hair")
                elif mat.get("kind"):
                    entry(mat.name, mat["albedo"], smoothness=1 - rough, metallic=metal, normal=mat["normal"], detail=mat.get("detail"),
                          tiling=mat.get("tiling", (1, 1)), kind=mat["kind"], two_sided=mat["kind"] == "cloth", detail_scale=mat.get("detail_scale", 1.0))
                else:
                    entry(mat.name, tex_name, smoothness=1 - rough, metallic=metal)
        clean = "_".join(part for part in raw.replace("-", "_").split(".") if part != name)
        final = f"{name}_{clean}"
        while final.lower() in taken:  # names that differ only by case confuse Unity bindings
            final += "_2"
        taken.add(final.lower())
        child.name = child.data.name = final
    copy_root.name = copy_root.data.name = name
    copy_body.name = copy_body.data.name = f"{name}_Body"

    bpy.ops.object.select_all(action="DESELECT")
    for obj in [copy_root, copy_body, *children]:
        obj.hide_set(False)
        obj.hide_render = False
        obj.select_set(True)
    bpy.context.view_layer.objects.active = copy_root
    out_fbx.parent.mkdir(parents=True, exist_ok=True)
    result = bpy.ops.export_scene.fbx(
        filepath=str(out_fbx), use_selection=True, object_types={"ARMATURE", "MESH"}, use_mesh_modifiers=False,
        add_leaf_bones=False, mesh_smooth_type="FACE", axis_forward="-Z", axis_up="Y",
        apply_scale_options="FBX_SCALE_UNITS", bake_anim=False, use_armature_deform_only=False, path_mode="STRIP")
    if result != {"FINISHED"} or not out_fbx.is_file():
        raise RuntimeError(f"FBX export failed: {result}")
    manifest_doc = {"character": name, "fbx": out_fbx.name, "materials": manifest,
                    "hidden": list(getattr(cfg, "HIDDEN_BY_DEFAULT", []))}
    out_manifest.write_text(json.dumps(manifest_doc, indent=1), encoding="utf-8")
    log("FBX", out_fbx, out_fbx.stat().st_size, "bytes;", len(manifest), "materials")

    probe.OUT_FBX = out_fbx
    report = probe.reimport_check(original_bones)
    report["viseme_keys"] = {n: [k for k in info["shape_key_names"] if k.startswith(data["prefix"])]
                             for n, info in report["objects"].items()}
    out_report.parent.mkdir(parents=True, exist_ok=True)
    out_report.write_text(json.dumps(report, indent=1), encoding="utf-8")
    body_report = report["objects"][f"{name}_Body"]
    unweighted = [n for n, info in report["objects"].items() if not info.get("armature_modifier")]
    log("re-import: bones", report["armature"]["bones"], "missing", report["armature"]["missing_vs_blend"],
        "| body verts", body_report["verts"], "keys", body_report["shape_keys"], "moving", body_report["shape_keys_with_motion"],
        "| height", body_report["world_height_m"], "| objects", len(report["objects"]), "| without armature", unweighted)
    log("visemes per object", {k: len(v) for k, v in report["viseme_keys"].items() if v})


# --------------------------------------------------------------------------- entry point

STAGES = {"body": stage_body, "body-review": stage_body_review, "dress": stage_dress,
          "render": stage_render, "export": stage_export}


def main(cfg):
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    stages = {**STAGES, **getattr(cfg, "EXTRA_STAGES", {})}
    parser = argparse.ArgumentParser(prog=f"build_{cfg.NAME.lower()}_mpfb.py")
    parser.add_argument("--stage", required=True, choices=list(stages))
    parser.add_argument("--samples", type=int, default=48)
    args = parser.parse_args(argv)
    bpy.context.preferences.filepaths.save_version = 0  # no .blend1 backups next to the character files
    stages[args.stage](cfg, args)
