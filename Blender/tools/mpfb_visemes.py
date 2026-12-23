"""Build the Hindi-aware viseme shape keys on an MPFB character, review them and export for Unity.

The recipes live in Production/Series/Visemes/hindi_visemes.json. Each viseme becomes a shape key
VIS_<name> on the body and on every fitted part it moves (teeth, tongue). A viseme is a weighted mix
of MakeHuman's CC0 expression units (already loaded as shape keys by Blender/tools/mpfb_probe.py)
plus two procedural sculpts: a lower-lip tuck for फ़/व and tongue-tip, -body and -back positions for
dental, retroflex, velar and palatal consonants. No third-party viseme packs are used.

Stages (run on a character .blend that has the expression-unit shape keys):

  blender --background Blender/Characters/_MPFB_Probe/MPFB_Probe.blend --factory-startup --python-exit-code 1 \
      --python Blender/tools/mpfb_visemes.py -- --stage build
  python Production/tools/gpu_lock.py --owner visemes -- blender --background \
      Blender/Characters/_MPFB_Probe/MPFB_Probe_Visemes.blend --factory-startup --python-exit-code 1 \
      --python Blender/tools/mpfb_visemes.py -- --stage render
  blender --background Blender/Characters/_MPFB_Probe/MPFB_Probe_Visemes.blend --factory-startup \
      --python-exit-code 1 --python Blender/tools/mpfb_visemes.py -- --stage export

`build` saves <name>_Visemes.blend next to the input. `render` writes a sheet of every viseme
(front and three-quarter mouth close-ups). `export` writes an FBX with the VIS_ keys and the
expression units renamed FX_<unit>, re-imports it and writes a report.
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
from mathutils import Vector, kdtree

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mpfb_probe as probe  # noqa: E402  pylint: disable=wrong-import-position

RECIPES = ROOT / "Production" / "Series" / "Visemes" / "hindi_visemes.json"
OUT_PNG = ROOT / "Blender" / "Previews" / "MPFB_Visemes.png"
OUT_FBX = ROOT / "Renders" / "MPFB_Probe" / "MPFB_Probe_Visemes.fbx"
OUT_REPORT = ROOT / "Renders" / "MPFB_Probe" / "MPFB_Probe_Visemes_report.json"
VIEWS = ROOT / "Renders" / "MPFB_Probe" / "viseme_views"


def log(*parts):
    print("[visemes]", *parts, flush=True)


def recipes():
    return json.loads(RECIPES.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- geometry helpers

def key_coords(key):
    co = np.empty(len(key.data) * 3, dtype=np.float64)
    key.data.foreach_get("co", co)
    return co.reshape(-1, 3)


def unit_deltas(obj, unit_names):
    """Delta of every expression-unit key present on obj, relative to its Basis."""
    keys = obj.data.shape_keys.key_blocks if obj.data.shape_keys else {}
    if not keys:
        return {}, None
    basis = key_coords(obj.data.shape_keys.reference_key)
    deltas = {}
    for name in unit_names:
        if name in keys:
            deltas[name] = key_coords(keys[name]) - basis
    return deltas, basis


def group_indices(obj, name):
    group = obj.vertex_groups.get(name)
    if group is None:
        return np.array([], dtype=np.int64)
    gi = group.index
    return np.array([v.index for v in obj.data.vertices if any(g.group == gi and g.weight > 0.5 for g in v.groups)], dtype=np.int64)


def mm(obj, value):
    """Millimetres to the object's local units."""
    return value / 1000.0 / max(obj.matrix_world.to_scale().x, 1e-9)


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def lower_lip_tuck(body, basis, up_mm, back_mm):
    """Raise the lower lip and pull it in under the upper teeth, fading into the chin."""
    lips = group_indices(body, "lips")
    if not len(lips):
        log("no 'lips' vertex group on", body.name, "- FV tuck skipped")
        return np.zeros_like(basis)
    lip_co = basis[lips]
    centre = lip_co.mean(axis=0)
    lower = lips[lip_co[:, 2] < centre[2]]
    half_width = np.abs(lip_co[:, 0] - centre[0]).max()
    tree = kdtree.KDTree(len(lower))
    for i, idx in enumerate(lower):
        tree.insert(Vector(basis[idx]), i)
    tree.balance()
    reach = mm(body, 9.0)
    delta = np.zeros_like(basis)
    front = basis[:, 1] < centre[1] + mm(body, 12.0)
    candidates = np.flatnonzero(front & (np.abs(basis[:, 0] - centre[0]) < half_width * 1.3)
                                & (basis[:, 2] < centre[2] + mm(body, 0.5)) & (basis[:, 2] > centre[2] - mm(body, 25.0)))
    lower_set = set(lower.tolist())
    for idx in candidates:
        if idx in lower_set:
            w = 1.0
        else:
            _, _, dist = tree.find(Vector(basis[idx]))
            w = float(1.0 - smoothstep(0.0, reach, dist))
        if w <= 0:
            continue
        across = abs(basis[idx, 0] - centre[0]) / half_width
        w *= float(1.0 - 0.75 * smoothstep(0.35, 1.0, across))  # corners move less
        delta[idx] = (0.0, mm(body, back_mm) * w, mm(body, up_mm) * w)
    return delta


def tongue_sculpt(tongue, basis, spec):
    """Move part of the tongue: 'tip', 'middle', 'back' or 'body'. +y is into the head (face looks -Y)."""
    y = basis[:, 1]
    tip_y, root_y = y.min(), y.max()
    t = (root_y - y) / max(root_y - tip_y, 1e-9)  # 0 at the root, 1 at the tip
    region = spec.get("region", "tip")
    if region == "tip":
        w = smoothstep(0.5, 1.0, t)
    elif region == "middle":
        w = np.exp(-((t - 0.55) / 0.2) ** 2)
    elif region == "back":
        w = np.exp(-((t - 0.28) / 0.16) ** 2)
    else:
        w = np.ones_like(t)
    up = mm(tongue, spec.get("up_mm", 0.0))
    back = mm(tongue, spec.get("back_mm", 0.0))
    delta = np.zeros_like(basis)
    if spec.get("curl"):
        delta[:, 2] = up * w
        delta[:, 1] = back * w ** 2
    else:
        delta[:, 2] = up * w
        delta[:, 1] = back * w
    return delta


# --------------------------------------------------------------------------- mouth cavity

def make_mouth_cavity(body, teeth, rig, name):
    """Dark inward-facing ellipsoid behind the teeth. MakeHuman heads have no mouth interior, so open
    mouths otherwise show the inside of the head. Its lower half follows the lower teeth through a
    'mouth-open' key sampled from the teeth, so every viseme that opens the jaw opens the cavity too."""
    import bmesh  # pylint: disable=import-outside-toplevel
    old = bpy.data.objects.get(name)
    if old is not None:
        bpy.data.objects.remove(old, do_unlink=True)
    teeth_basis = key_coords(teeth.data.shape_keys.reference_key)
    teeth_world = np.array([teeth.matrix_world @ Vector(c) for c in teeth_basis])
    low, high = teeth_world.min(axis=0), teeth_world.max(axis=0)
    centre = (low + high) / 2
    half = (high - low) / 2
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=1.0)
    def boxy(c, power=0.55):
        return math.copysign(abs(c) ** power, c)

    for v in bm.verts:
        x, y, z = v.co
        # Superellipsoid: stays wide up to just behind the incisors so the lip corners never show
        # the inside of the cheeks; the floor is flattened so a wide-open jaw never pushes it
        # through the chin.
        bx, by = boxy(x), boxy(y)
        v.co = Vector((centre[0] + bx * half[0] * 1.15,
                       centre[1] + half[1] * 0.3 + by * half[1] * 1.05,
                       centre[2] + (z * half[2] * 0.9 if z > 0 else z * half[2] * 0.5)))
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for poly in mesh.polygons:
        poly.use_smooth = True
    mat = bpy.data.materials.get("Mouth cavity") or bpy.data.materials.new("Mouth cavity")
    mat.diffuse_color = (0.09, 0.015, 0.018, 1.0)
    # Inward-facing and back-face culled (as in Unity): only the far inner wall renders, so any part
    # that pokes outside the head or in front of the teeth stays invisible.
    mat.use_backface_culling = True
    if mat.node_tree is None and hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF") if mat.node_tree else None
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = (0.09, 0.015, 0.018, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.45
    mesh.materials.append(mat)
    cavity = bpy.data.objects.new(name, mesh)
    for coll in body.users_collection:
        coll.objects.link(cavity)
    cavity.parent = rig
    cavity.matrix_parent_inverse = rig.matrix_world.inverted()
    head = cavity.vertex_groups.new(name="mixamorig:Head")
    head.add(list(range(len(mesh.vertices))), 1.0, "REPLACE")
    modifier = cavity.modifiers.new("Armature", "ARMATURE")
    modifier.object = rig
    cavity[probe.ROLE] = "cavity"
    # mouth-open: lower half follows the nearest lower-teeth vertex.
    keys = teeth.data.shape_keys.key_blocks
    if "mouth-open" in keys:
        open_delta = key_coords(keys["mouth-open"]) - teeth_basis
        moving = np.flatnonzero(np.linalg.norm(open_delta, axis=1) > 1e-5)
        tree = kdtree.KDTree(len(moving))
        for i, idx in enumerate(moving):
            tree.insert(Vector(teeth_world[idx]), int(idx))
        tree.balance()
        cavity.shape_key_add(name="Basis", from_mix=False)
        key = cavity.shape_key_add(name="mouth-open", from_mix=False)
        key.value = 0.0  # Blender 5 starts new keys at 1
        mid_z = centre[2]
        rot = np.array(teeth.matrix_world.to_3x3())
        inv = np.array(cavity.matrix_world.inverted().to_3x3())
        for v, kv in zip(mesh.vertices, key.data):
            world = cavity.matrix_world @ v.co
            _, idx, _ = tree.find(world)
            weight = float(smoothstep(mid_z + 0.002, mid_z - 0.01, np.array([world.z]))[0])
            delta_world = rot @ open_delta[idx] * weight
            kv.co = v.co + Vector(inv @ delta_world)
    return cavity


# --------------------------------------------------------------------------- build

def character_meshes():
    body = next(o for o in bpy.data.objects if o.type == "MESH" and o.data.shape_keys
                and "mouth-open" in o.data.shape_keys.key_blocks and len(o.data.vertices) > 5000)
    parts = [o for o in bpy.data.objects if o.type == "MESH" and o is not body and o.data.shape_keys]
    tongue = next((o for o in bpy.data.objects if o.type == "MESH" and "tongue" in o.name.lower()), None)
    return body, parts, tongue


def build_visemes(body, parts, tongue, data, unit_names, prefix=None):
    """Create (or replace) VIS_<name> keys on body and parts. Returns {object name: [keys]}."""
    prefix = prefix or data["prefix"]
    made = {}
    for obj in [body, *parts]:
        if obj.data.shape_keys is None:
            obj.shape_key_add(name="Basis", from_mix=False)
        for key in list(obj.data.shape_keys.key_blocks):
            if key.name.startswith(prefix):
                obj.shape_key_remove(key)
        deltas, basis = unit_deltas(obj, unit_names)
        if basis is None:
            continue
        made[obj.name] = []
        for name, recipe in data["visemes"].items():
            total = np.zeros_like(basis)
            for unit, weight in recipe.get("units", {}).items():
                if unit in deltas:
                    total += deltas[unit] * weight
            sculpt = recipe.get("sculpt", {})
            if obj is body and "lower_lip_tuck" in sculpt:
                tuck = sculpt["lower_lip_tuck"]
                total += lower_lip_tuck(body, basis, tuck.get("up_mm", 0.0), tuck.get("back_mm", 0.0))
            if obj is tongue and "tongue" in sculpt:
                total += tongue_sculpt(tongue, basis, sculpt["tongue"])
            if np.abs(total).max() < 1e-7:
                continue
            key = obj.shape_key_add(name=prefix + name, from_mix=False)
            key.data.foreach_set("co", (basis + total).astype(np.float32).ravel())
            key.value = 0.0
            made[obj.name].append(prefix + name)
    return made


def stage_build(source: Path):
    probe.enable_mpfb()
    data = recipes()
    body, parts, tongue = character_meshes()
    teeth = next(o for o in parts if "teeth" in o.name.lower())
    rig = next(o for o in bpy.data.objects if o.get(probe.ROLE) == "rig")
    cavity = make_mouth_cavity(body, teeth, rig, f"{probe.NAME}.mouth_cavity")
    parts.append(cavity)
    units = [k.name for k in body.data.shape_keys.key_blocks if k.name in json.loads(body.get(probe.FACE_KEYS_PROP, "[]"))]
    made = build_visemes(body, parts, tongue, data, units)
    for obj in [body, *parts]:
        keys = json.loads(obj.get(probe.FACE_KEYS_PROP, "[]"))
        obj[probe.FACE_KEYS_PROP] = json.dumps(sorted(set(keys) | set(made.get(obj.name, []))))
    out = source.with_name(source.stem + "_Visemes.blend")
    bpy.ops.wm.save_as_mainfile(filepath=str(out), copy=False)
    log("built", {k: len(v) for k, v in made.items()}, "->", out)


# --------------------------------------------------------------------------- render

def mouth_point(body):
    lips = group_indices(body, "lips")
    co = np.array([body.matrix_world @ body.data.vertices[i].co for i in lips])
    return Vector(co.mean(axis=0)), float(co[:, 0].max() - co[:, 0].min())


def mouth_cameras(body):
    centre, width = mouth_point(body)
    cams = []
    for name, yaw in (("Cam.MouthFront", 0.0), ("Cam.MouthThreeQuarter", 38.0)):
        cam = bpy.data.objects.get(name)
        if cam is None:
            cam = bpy.data.objects.new(name, bpy.data.cameras.new(name))
            bpy.context.scene.collection.objects.link(cam)
        dist = 0.36
        a = math.radians(yaw)
        cam.location = centre + Vector((math.sin(a) * dist, -math.cos(a) * dist, 0.035))
        direction = centre + Vector((0, 0, 0.012)) - cam.location
        cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = 85.0
        cam.data.sensor_width = 36.0
        cams.append(cam)
    # A soft key from the front-left keeps the teeth and tongue readable inside the mouth.
    light = bpy.data.objects.get("Light.MouthKey")
    if light is None:
        light = bpy.data.objects.new("Light.MouthKey", bpy.data.lights.new("Light.MouthKey", "AREA"))
        bpy.context.scene.collection.objects.link(light)
    light.location = centre + Vector((-0.25, -0.45, 0.18))
    light.rotation_euler = (centre - light.location).to_track_quat("-Z", "Y").to_euler()
    light.data.energy = 40.0
    light.data.size = 0.35
    return cams


def set_viseme(meshes, prefix, name):
    for obj in meshes:
        if not obj.data.shape_keys:
            continue
        for key in obj.data.shape_keys.key_blocks:
            if key.name.startswith(prefix):
                key.value = 1.0 if name and key.name == prefix + name else 0.0


def stage_render(samples):
    data = recipes()
    prefix = data["prefix"]
    body, parts, _ = character_meshes()
    meshes = [body, *parts]
    probe.set_mode("anatomy")
    cams = mouth_cameras(body)
    scene = bpy.context.scene
    scene.eevee.taa_render_samples = samples
    scene.render.resolution_x = scene.render.resolution_y = 360
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    # Preview what Unity shows: single-sided skin, so the inside of the lips and cheeks is culled.
    for slot in body.material_slots:
        if slot.material:
            slot.material.use_backface_culling = True
    names = [None, *data["visemes"].keys()]
    VIEWS.mkdir(parents=True, exist_ok=True)
    rows = []
    for cam in cams:
        scene.camera = cam
        row = []
        for name in names:
            set_viseme(meshes, prefix, name)
            path = VIEWS / f"{cam.name}_{name or 'Rest'}.png"
            scene.render.filepath = str(path)
            start = time.time()
            bpy.ops.render.render(write_still=True)
            log("rendered", cam.name, name or "Rest", f"{time.time() - start:.1f}s")
            row.append(path)
        rows.append(row)
    set_viseme(meshes, prefix, None)
    compose_sheet(rows, ["Rest", *data["visemes"].keys()])


def compose_sheet(rows, labels):
    """Front and three-quarter strips with Latin labels (Pillow here cannot shape Devanagari)."""
    from PIL import Image, ImageDraw, ImageFont  # pylint: disable=import-outside-toplevel
    tile = 360
    cols = len(labels)
    per_row = 7
    strips = math.ceil(cols / per_row)
    label_h = 34
    sheet = Image.new("RGB", (per_row * tile, strips * len(rows) * (tile + label_h)), (22, 22, 24))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype(str(ROOT / "Production" / "Series" / "Fonts" / "Mukta" / "Mukta-SemiBold.ttf"), 22)
    except OSError:
        font = ImageFont.load_default()
    y = 0
    for strip in range(strips):
        for row in rows:
            for c in range(per_row):
                i = strip * per_row + c
                if i >= cols:
                    continue
                img = Image.open(row[i]).convert("RGB").resize((tile, tile))
                sheet.paste(img, (c * tile, y))
                draw.text((c * tile + 10, y + tile + 4), labels[i], fill=(240, 200, 120), font=font)
            y += tile + label_h
    OUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(OUT_PNG)
    log("sheet", OUT_PNG, sheet.size)


# --------------------------------------------------------------------------- export

def stage_export():
    probe.enable_mpfb()
    svc = probe.mpfb()
    data = recipes()
    body, parts, _ = character_meshes()
    body_obj = next(o for o in bpy.data.objects if o.get(probe.ROLE) == "body")
    rig = next(o for o in bpy.data.objects if o.get(probe.ROLE) == "rig")
    original_bones = [b.name for b in rig.data.bones]
    loaded = {}
    for subdir, fragment, _type, _material, _levels in probe.BODY_PARTS:
        path = probe.asset(svc, subdir, fragment)
        stem = Path(fragment).stem
        obj = next((o for o in bpy.data.objects if o.get(probe.ROLE) == "bodypart" and stem in o.name), None)
        if obj is not None:
            loaded[obj] = path
    face_paths = probe.expression_unit_targets(svc)
    unit_names = [p.name.replace(".target.gz", "") for p in face_paths]

    suffix = ".export"
    staging = probe.collection(f"{probe.NAME} | Export copy")
    copy_root = svc["ExportService"].create_character_copy(body_obj, name_suffix=suffix, place_in_collection=staging)
    copy_body = svc["ObjectService"].find_object_of_type_amongst_nearest_relatives(copy_root)
    sources = {original.name + suffix: path for original, path in loaded.items()}
    children = []
    for child in svc["ObjectService"].get_list_of_children(copy_root):
        if child == copy_body or child.type != "MESH":
            continue
        if child.name in sources or child.name.startswith(f"{probe.NAME}.mouth_cavity"):
            children.append(child)
        else:
            bpy.data.objects.remove(child, do_unlink=True)
    for modifier in list(copy_body.modifiers):
        if modifier.type == "MASK" and modifier.name.startswith("Delete."):
            copy_body.modifiers.remove(modifier)
    keep = set(unit_names)
    for key in list(copy_body.data.shape_keys.key_blocks)[::-1]:
        if key.name in keep or key.name.startswith(data["prefix"]):
            copy_body.shape_key_remove(key)
    svc["TargetService"].bake_targets(copy_body)
    probe.load_face_targets(svc, copy_body, face_paths)
    svc["ExportService"].bake_modifiers_remove_helpers(copy_body, bake_masks=True, bake_subdiv=False,
                                                       remove_helpers=True, also_proxy=True)
    for obj in [copy_body, *children]:
        for modifier in list(obj.modifiers):
            if modifier.type == "SUBSURF":
                obj.modifiers.remove(modifier)
    copy_tongue = next((c for c in children if "tongue" in c.name.lower()), None)
    made = build_visemes(copy_body, children, copy_tongue, data, unit_names)
    for obj in [copy_body, *children]:
        for key in obj.data.shape_keys.key_blocks if obj.data.shape_keys else []:
            if key.name in keep:
                key.name = "FX_" + key.name
    probe.game_material(svc, copy_body, probe.asset(svc, "skins", probe.SKIN_MHMAT), f"{probe.NAME}_Skin")
    for child in children:
        if child.name not in sources:
            child.name = child.data.name = f"{probe.NAME}_MouthCavity"
            continue
        mhclo = svc["Mhclo"]()
        mhclo.load(sources[child.name])
        part = child.name[len(probe.NAME) + 1:-len(suffix)].replace("-", "_")
        if mhclo.material:
            probe.game_material(svc, child, mhclo.material, f"{probe.NAME}_{part}")
        child.name = child.data.name = f"{probe.NAME}_{part}"
    copy_root.name = copy_root.data.name = probe.NAME
    copy_body.name = copy_body.data.name = f"{probe.NAME}_Body"
    bpy.ops.object.select_all(action="DESELECT")
    for obj in [copy_root, copy_body, *children]:
        obj.hide_set(False)
        obj.select_set(True)
    bpy.context.view_layer.objects.active = copy_root
    OUT_FBX.parent.mkdir(parents=True, exist_ok=True)
    result = bpy.ops.export_scene.fbx(
        filepath=str(OUT_FBX), use_selection=True, object_types={"ARMATURE", "MESH"}, use_mesh_modifiers=False,
        add_leaf_bones=False, mesh_smooth_type="FACE", axis_forward="-Z", axis_up="Y",
        apply_scale_options="FBX_SCALE_UNITS", bake_anim=False, use_armature_deform_only=False, path_mode="AUTO")
    if result != {"FINISHED"}:
        raise RuntimeError(f"FBX export failed: {result}")
    log("FBX", OUT_FBX, OUT_FBX.stat().st_size, "bytes", {k: len(v) for k, v in made.items()})
    probe.OUT_FBX = OUT_FBX
    report = probe.reimport_check(original_bones)
    vis = {name: [k for k in info["shape_key_names"] if k.startswith(data["prefix"])]
           for name, info in report["objects"].items()}
    report["viseme_keys"] = vis
    report["expected_visemes"] = list(data["visemes"].keys())
    OUT_REPORT.write_text(json.dumps(report, indent=1), encoding="utf-8")
    body_report = next(v for k, v in report["objects"].items() if k.endswith("_Body"))
    log("re-import: bones", report["armature"]["bones"], "missing", report["armature"]["missing_vs_blend"],
        "| body keys", body_report["shape_keys"], "moving", body_report["shape_keys_with_motion"],
        "| visemes per object", {k: len(v) for k, v in vis.items() if v})


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("build", "render", "export"), required=True)
    parser.add_argument("--samples", type=int, default=48)
    args = parser.parse_args(argv)
    source = Path(bpy.data.filepath)
    if args.stage == "build":
        stage_build(source)
    elif args.stage == "render":
        stage_render(args.samples)
    else:
        stage_export()


if __name__ == "__main__":
    main()
