"""Evaluate MPFB2 (MakeHuman for Blender) as the anatomical base for the cast rebuild.

The probe builds one adult Indian male with MPFB's Python services, renders review views,
saves an editable .blend, exports a Unity FBX and re-imports it to check what survives.
It never touches existing character files.

Stages (run from the repository root, Blender 5.2.2, see AGENTS.md):

  install-pack  load a CC0 MakeHuman asset pack zip into MPFB's user data (MPFB's load_pack operator)
          blender --background --factory-startup --python-exit-code 1 --python Blender/tools/mpfb_probe.py
              -- --stage install-pack --pack Renders/Tools/MPFB/downloads/makehuman_system_assets_cc0.zip

  build  create the human, save Blender/Characters/_MPFB_Probe/MPFB_Probe.blend, export
          Renders/MPFB_Probe/MPFB_Probe.fbx, re-import it and write Renders/MPFB_Probe/MPFB_Probe_report.json
          blender --background --factory-startup --python-exit-code 1 --python Blender/tools/mpfb_probe.py -- --stage build

  render  open the saved .blend and render Blender/Previews/MPFB_Probe.png with Eevee (wrap in gpu_lock)
          python Production/tools/gpu_lock.py --owner mpfb -- blender --background --factory-startup
              --python-exit-code 1 "Blender/Characters/_MPFB_Probe/MPFB_Probe.blend"
              --python Blender/tools/mpfb_probe.py -- --stage render

  range   macro-only proportion sketches of the cast range, Blender/Previews/MPFB_Probe_Range.png
          (Eevee, wrap in gpu_lock; run with --factory-startup and no .blend)

MPFB 2.0.18 must be installed in the portable Blender's user_default extension repository and the
CC0 MakeHuman system assets must be loaded into MPFB's user data folder
(portable/extensions/.user/user_default/mpfb/data) with MPFB's load_pack operator.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import sys
import time
from pathlib import Path

import addon_utils
import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]
OUT_BLEND = ROOT / "Blender" / "Characters" / "_MPFB_Probe" / "MPFB_Probe.blend"
OUT_PNG = ROOT / "Blender" / "Previews" / "MPFB_Probe.png"
WORK = ROOT / "Renders" / "MPFB_Probe"
OUT_FBX = WORK / "MPFB_Probe.fbx"
OUT_REPORT = WORK / "MPFB_Probe_report.json"
VIEWS_DIR = WORK / "views"

MPFB_MODULE = "bl_ext.user_default.mpfb"
NAME = "MPFB_Probe"
RIG_NAME = "mixamo_unity"

# MakeHuman macro values. Age 0.5 is 25 years and 1.0 is 90 years, so 0.6 is about 38.
PHENOTYPE = {
    "gender": 1.0,
    "age": 0.6,
    "muscle": 0.58,
    "weight": 0.46,
    "proportions": 0.6,
    "height": 0.45,
    "cupsize": 0.5,
    "firmness": 0.5,
    "race": {"caucasian": 0.6, "african": 0.25, "asian": 0.15},
}

# Body parts from the CC0 MakeHuman system assets (subdir, file, MPFB object type, material model, subdiv).
BODY_PARTS = [
    # MPFB's PROCEDURAL_EYES node tree logs socket mismatches in Blender 5.2 and renders a grey iris,
    # so the probe uses the textured brown eye material (brown.mhmat) instead.
    ("eyes", "high-poly/high-poly.mhclo", "Eyes", "MAKESKIN", 1),
    ("eyebrows", "eyebrow001/eyebrow001.mhclo", "Eyebrows", "MAKESKIN", 0),
    ("eyelashes", "eyelashes01/eyelashes01.mhclo", "Eyelashes", "MAKESKIN", 0),
    ("teeth", "teeth_base/teeth_base.mhclo", "Teeth", "MAKESKIN", 0),
    ("tongue", "tongue01/tongue01.mhclo", "Tongue", "MAKESKIN", 0),
]
CLOTHES = ["male_elegantsuit01/male_elegantsuit01.mhclo", "shoes03/shoes03.mhclo"]
SKIN_MHMAT = "young_african_male/young_african_male.mhmat"

# Medium-brown adjustment for MPFB's enhanced skin (per material slot). The mix is linear, so a
# small share of a lighter warm brown lifts the dark texture without washing it out.
SKIN_OVERRIDES = {
    slot: {"Brightness": 0.0, "Contrast": 0.0, "colorMixIn": [0.30, 0.16, 0.09, 1.0],
           "colorMixInStrength": 0.22, "Roughness": 0.5}
    for slot in ("body", "ears", "lips", "fingernails", "toenails", "genitals", "nipple")
}
EYE_SETTINGS = {
    "IrisMajorColor": [0.16, 0.075, 0.025, 1.0],
    "IrisMinorColor": [0.05, 0.022, 0.008, 1.0],
    "IrisSection4Color": [0.02, 0.012, 0.006, 1.0],
}

# Expression shown in the review sheet (bundled MakeHuman expression-unit targets) plus a jaw bone pose.
REVIEW_EXPRESSION = {
    "mouth-corner-puller": 0.75,
    "mouth-open": 0.25,
    "eyebrows-left-inner-up": 0.45,
    "eyebrows-right-inner-up": 0.45,
    "eye-left-slit": 0.3,
    "eye-right-slit": 0.3,
}
JAW_OPEN_DEGREES = 7.0

ROLE = "mpfb_probe_role"


def log(*parts):
    print("[mpfb_probe]", *parts, flush=True)


# --------------------------------------------------------------------------- MPFB access

def enable_mpfb():
    module = addon_utils.enable(MPFB_MODULE, default_set=True, handle_error=None)
    if module is None:
        raise RuntimeError(f"Could not enable {MPFB_MODULE}. Install MPFB into the user_default repository first.")
    from bl_ext.user_default.mpfb import services  # noqa: F401  pylint: disable=import-outside-toplevel
    version = None
    manifest = Path(module.__file__).with_name("blender_manifest.toml")
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if line.startswith("version"):
            version = line.split("=", 1)[1].strip().strip('"')
    log("MPFB", version, "from", Path(module.__file__).parent)
    return version


def mpfb():
    """Return the MPFB service classes used by the probe."""
    from bl_ext.user_default.mpfb.services import (  # pylint: disable=import-outside-toplevel
        AssetService, ExportService, HumanService, LocationService, NodeService, ObjectService, TargetService)
    from bl_ext.user_default.mpfb.entities.clothes.mhclo import Mhclo  # pylint: disable=import-outside-toplevel
    return dict(AssetService=AssetService, ExportService=ExportService, HumanService=HumanService,
                LocationService=LocationService, NodeService=NodeService, ObjectService=ObjectService,
                TargetService=TargetService, Mhclo=Mhclo)


def asset(svc, subdir, fragment):
    path = svc["AssetService"].find_asset_absolute_path(fragment, asset_subdir=subdir)
    if not path or not os.path.isfile(path):
        raise FileNotFoundError(f"MPFB asset {subdir}/{fragment} is not installed in "
                                f"{svc['LocationService'].get_user_data()}")
    return path


# --------------------------------------------------------------------------- scene helpers

def clear_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)


def collection(name, parent=None):
    coll = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    parent = parent or bpy.context.scene.collection
    if coll.name not in parent.children:
        parent.children.link(coll)
    return coll


def move_to(obj, coll):
    for old in list(obj.users_collection):
        old.objects.unlink(obj)
    coll.objects.link(obj)


def evaluated_body_bounds(basemesh):
    """Bounds of the visible body (helper geometry masked), in metres."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = basemesh.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    coords = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", coords)
    coords = coords.reshape(-1, 3)
    matrix = np.array(evaluated.matrix_world)
    coords = coords @ matrix[:3, :3].T + matrix[:3, 3]
    evaluated.to_mesh_clear()
    return coords.min(axis=0), coords.max(axis=0)


def body_vertex_set(obj):
    group = obj.vertex_groups.get("body")
    if group is None:
        return set(range(len(obj.data.vertices)))
    index = group.index
    return {v.index for v in obj.data.vertices if any(g.group == index and g.weight > 0 for g in v.groups)}


def obj_counts(path):
    verts = faces = tris = 0
    with open(path, "r", encoding="utf-8", errors="replace") as stream:
        for line in stream:
            if line.startswith("v "):
                verts += 1
            elif line.startswith("f "):
                faces += 1
                tris += len(line.split()) - 3
    return {"verts": verts, "faces": faces, "tris": tris}


# --------------------------------------------------------------------------- face targets

def expression_unit_targets(svc, ethnic="caucasian"):
    root = Path(svc["LocationService"].get_mpfb_data("targets")) / "expression" / "units" / ethnic
    return sorted(root.glob("*.target.gz"))


def load_face_targets(svc, basemesh, paths):
    names = []
    for path in paths:
        name = path.name.replace(".target.gz", "")
        svc["TargetService"].load_target(basemesh, str(path), weight=0.0, name=name)
        names.append(name)
    return names


def interpolate_face_keys(svc, basemesh, key_names, mhclo_paths):
    """Copy face shape keys from the basemesh to fitted child meshes via their MHCLO vertex mapping.

    MPFB's FaceService.interpolate_targets does the same for viseme and ARKit keys only, so the
    bundled expression-unit keys need this local version.
    """
    keys = [basemesh.data.shape_keys.key_blocks[n] for n in key_names]
    basis = basemesh.data.shape_keys.reference_key
    basis_co = np.empty(len(basis.data) * 3, dtype=np.float32)
    basis.data.foreach_get("co", basis_co)
    basis_co = basis_co.reshape(-1, 3)
    offsets = {}
    for key in keys:
        co = np.empty(len(key.data) * 3, dtype=np.float32)
        key.data.foreach_get("co", co)
        offsets[key.name] = co.reshape(-1, 3) - basis_co
    made = {}
    for child, mhclo_path in mhclo_paths.items():
        mhclo = svc["Mhclo"]()
        mhclo.load(mhclo_path)
        count = len(child.data.vertices)
        index = np.zeros((count, 3), dtype=np.int64)
        weight = np.zeros((count, 3), dtype=np.float32)
        for vert, mapping in mhclo.verts.items():
            if vert < count:
                index[vert] = mapping["verts"]
                weight[vert] = mapping["weights"]
        child_co = np.empty(count * 3, dtype=np.float32)
        child.data.vertices.foreach_get("co", child_co)
        child_co = child_co.reshape(-1, 3)
        if child.data.shape_keys is None:
            child.shape_key_add(name="Basis", from_mix=False)
        made[child.name] = []
        for name, delta in offsets.items():
            moved = (delta[index] * weight[..., None]).sum(axis=1)
            if np.abs(moved).max() < 1e-5:
                continue
            new_key = child.shape_key_add(name=name, from_mix=False)
            new_key.value = 0.0  # Blender 5 starts new keys at 1
            new_key.data.foreach_set("co", (child_co + moved).ravel())
            made[child.name].append(name)
    return made


FACE_KEYS_PROP = "mpfb_probe_face_keys"


def set_face_keys(objects, values):
    """Set face keys only; MPFB's macro keys on the body ($md-...) carry the body shape and stay untouched."""
    for obj in objects:
        keys = obj.data.shape_keys.key_blocks if obj.type == "MESH" and obj.data.shape_keys else []
        face = set(json.loads(obj.get(FACE_KEYS_PROP, "[]")))
        for key in keys:
            if key.name in face:
                key.value = values.get(key.name, 0.0)


# --------------------------------------------------------------------------- build

def build_character(svc):
    HumanService = svc["HumanService"]
    NodeService = svc["NodeService"]
    ObjectService = svc["ObjectService"]

    character = collection(f"{NAME} | Character")
    basemesh = HumanService.create_human(mask_helpers=True, detailed_helpers=True, extra_vertex_groups=True,
                                         feet_on_ground=True, scale=0.1, macro_detail_dict=PHENOTYPE)
    basemesh.name = f"{NAME}.body"
    subdiv = basemesh.modifiers.new("Subdivision", "SUBSURF")
    subdiv.levels = 0
    subdiv.render_levels = 1

    rig = HumanService.add_builtin_rig(basemesh, RIG_NAME, import_weights=True)
    rig.name = rig.data.name = f"{NAME}.rig"

    loaded = {}
    for subdir, fragment, object_type, material, levels in BODY_PARTS:
        path = asset(svc, subdir, fragment)
        part = HumanService.add_mhclo_asset(path, basemesh, asset_type=object_type, subdiv_levels=levels,
                                            material_type=material)
        part[ROLE] = "bodypart"
        loaded[part] = path

    eyes = next(obj for obj in loaded if obj[ROLE] == "bodypart" and "high-poly" in obj.name)
    group_node = NodeService.find_first_node_by_type_name(eyes.material_slots[0].material.node_tree, "ShaderNodeGroup")
    if group_node is not None and "IrisMinorColor" in NodeService.get_socket_default_values(group_node):
        NodeService.set_socket_default_values(group_node, EYE_SETTINGS)  # only for PROCEDURAL_EYES

    clothes = {}
    for fragment in CLOTHES:
        try:
            path = asset(svc, "clothes", fragment)
        except FileNotFoundError as exc:
            log("clothing test skipped:", exc)
            continue
        garment = HumanService.add_mhclo_asset(path, basemesh, asset_type="Clothes", subdiv_levels=0,
                                               material_type="MAKESKIN")
        garment[ROLE] = "clothes"
        clothes[garment] = path

    skin = asset(svc, "skins", SKIN_MHMAT)
    HumanService.set_character_skin(skin, basemesh, skin_type="ENHANCED_SSS", material_instances=True,
                                    slot_overrides=SKIN_OVERRIDES)

    face_paths = expression_unit_targets(svc)
    face_keys = load_face_targets(svc, basemesh, face_paths)
    child_keys = interpolate_face_keys(svc, basemesh, face_keys, {**loaded, **clothes})
    basemesh.use_shape_key_edit_mode = True
    basemesh[FACE_KEYS_PROP] = json.dumps(face_keys)
    for obj in [*loaded, *clothes]:
        obj[FACE_KEYS_PROP] = json.dumps(child_keys.get(obj.name, []))

    for obj in [rig, basemesh, *loaded, *clothes]:
        move_to(obj, character)
    basemesh[ROLE] = "body"
    rig[ROLE] = "rig"
    for garment in clothes:
        garment.hide_render = True
    for modifier in basemesh.modifiers:
        if modifier.type == "MASK" and modifier.name.startswith("Delete."):
            modifier.show_render = modifier.show_viewport = False
    ObjectService.deselect_and_deactivate_all()
    return basemesh, rig, loaded, clothes, face_keys, child_keys, skin


def build_review_rig(basemesh, rig):
    low, high = evaluated_body_bounds(basemesh)
    height = float(high[2] - low[2])
    review = collection(f"{NAME} | Review cameras and lights")
    centre = Vector((0.0, 0.0, height * 0.5))

    def camera(name, location, rotation, ortho=None, lens=85.0):
        data = bpy.data.cameras.new(name)
        if ortho:
            data.type = "ORTHO"
            data.ortho_scale = ortho
        else:
            data.lens = lens
        data.clip_start = 0.05
        obj = bpy.data.objects.new(name, data)
        obj.location = location
        obj.rotation_euler = rotation
        review.objects.link(obj)
        return obj

    distance = 6.0
    ortho = height * 1.16
    camera("Cam.Front", (0, -distance, centre.z), (math.radians(90), 0, 0), ortho=ortho)
    camera("Cam.ThreeQuarter", (distance * math.sin(math.radians(40)), -distance * math.cos(math.radians(40)), centre.z),
           (math.radians(90), 0, math.radians(40)), ortho=ortho)
    camera("Cam.Side", (distance, 0, centre.z), (math.radians(90), 0, math.radians(90)), ortho=ortho)
    camera("Cam.Dressed", (distance * math.sin(math.radians(40)), -distance * math.cos(math.radians(40)), centre.z),
           (math.radians(90), 0, math.radians(40)), ortho=ortho)

    bones = rig.data.bones
    eye_l = rig.matrix_world @ bones["mixamorig:LeftEye"].head_local
    eye_r = rig.matrix_world @ bones["mixamorig:RightEye"].head_local
    face = (eye_l + eye_r) * 0.5 + Vector((0.0, 0.0, -0.035))
    target = bpy.data.objects.new("Face.Target", None)
    target.location = face
    review.objects.link(target)

    def face_camera(name, angle_deg, dist=0.78):
        angle = math.radians(angle_deg)
        obj = camera(name, face + Vector((dist * math.sin(angle), -dist * math.cos(angle), 0.02)), (0, 0, 0), lens=85.0)
        track = obj.constraints.new("TRACK_TO")
        track.target = target
        track.track_axis = "TRACK_NEGATIVE_Z"
        track.up_axis = "UP_Y"
        return obj

    face_camera("Cam.FaceFront", 0)
    face_camera("Cam.FaceProfile", 90)
    face_camera("Cam.FaceThreeQuarter", 35)
    face_camera("Cam.FaceExpression", 20)

    def area(name, location, energy, size, color=(1, 1, 1)):
        data = bpy.data.lights.new(name, "AREA")
        data.energy = energy
        data.size = size
        data.color = color
        obj = bpy.data.objects.new(name, data)
        obj.location = location
        track = obj.constraints.new("TRACK_TO")
        track.target = target
        track.track_axis = "TRACK_NEGATIVE_Z"
        track.up_axis = "UP_Y"
        review.objects.link(obj)

    area("Light.Key", (-2.2, -3.0, 2.6), 450, 2.0, (1.0, 0.97, 0.93))
    area("Light.Fill", (2.8, -2.4, 1.4), 140, 3.0, (0.93, 0.96, 1.0))
    area("Light.Rim", (1.2, 3.2, 2.4), 260, 1.5)

    floor_mesh = bpy.data.meshes.new("Floor")
    size = 6.0
    floor_mesh.from_pydata([(-size, -size, 0), (size, -size, 0), (size, size, 0), (-size, size, 0)], [], [(0, 1, 2, 3)])
    floor = bpy.data.objects.new("Floor", floor_mesh)
    material = bpy.data.materials.new("Floor.Grey")
    if material.node_tree is None:
        material.use_nodes = True
    bsdf = material.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.32, 0.31, 0.3, 1)
    bsdf.inputs["Roughness"].default_value = 0.8
    floor_mesh.materials.append(material)
    review.objects.link(floor)

    scene = bpy.context.scene
    world = scene.world or bpy.data.worlds.new("World")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    background = world.node_tree.nodes.get("Background")
    background.inputs["Color"].default_value = (0.2, 0.2, 0.21, 1)
    background.inputs["Strength"].default_value = 0.6

    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 64
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "None"
    scene.render.film_transparent = False
    scene.camera = bpy.data.objects["Cam.Front"]
    return height


# --------------------------------------------------------------------------- inspection

def uv_report(obj, faces_subset):
    mesh = obj.data
    layer = mesh.uv_layers.active
    uv = np.empty(len(mesh.loops) * 2, dtype=np.float32)
    layer.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    res = 512
    coverage = np.zeros((res, res), dtype=np.uint16)
    for poly in mesh.polygons:
        if poly.index not in faces_subset:
            continue
        loops = list(poly.loop_indices)
        for k in range(1, len(loops) - 1):
            tri = uv[[loops[0], loops[k], loops[k + 1]]] * res
            x0, y0 = np.floor(tri.min(axis=0)).astype(int)
            x1, y1 = np.ceil(tri.max(axis=0)).astype(int)
            x0, y0 = max(x0, 0), max(y0, 0)
            x1, y1 = min(x1, res), min(y1, res)
            if x1 <= x0 or y1 <= y0:
                continue
            xs, ys = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
            (ax, ay), (bx, by), (cx, cy) = tri
            det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
            if abs(det) < 1e-12:
                continue
            l1 = ((by - cy) * (xs - cx) + (cx - bx) * (ys - cy)) / det
            l2 = ((cy - ay) * (xs - cx) + (ax - cx) * (ys - cy)) / det
            inside = (l1 >= 0) & (l2 >= 0) & (1 - l1 - l2 >= 0)
            coverage[y0:y1, x0:x1] += inside.astype(np.uint16)
    covered = int((coverage > 0).sum())
    overlapped = int((coverage > 1).sum())
    return {
        "uv_layers": [layer.name for layer in mesh.uv_layers],
        "uv_bounds": [uv.min(axis=0).round(4).tolist(), uv.max(axis=0).round(4).tolist()],
        "coverage_of_0_1_square": round(covered / (res * res), 4),
        "overlapping_texels_fraction": round(overlapped / max(covered, 1), 4),
    }


def material_report(obj):
    rows = []
    for slot in obj.material_slots:
        material = slot.material
        if material is None:
            continue
        nodes = material.node_tree.nodes if material.node_tree else []
        groups = sorted({n.node_tree.name for n in nodes if n.type == "GROUP" and n.node_tree})
        images = sorted({os.path.basename(n.image.filepath) for n in nodes if n.type == "TEX_IMAGE" and n.image})
        rows.append({"material": material.name, "groups": groups, "images": images})
    return rows


def weight_report(obj, bone_names):
    groups = {g.index: g.name for g in obj.vertex_groups if g.name in bone_names}
    weighted = sum(1 for v in obj.data.vertices if any(g.group in groups and g.weight > 0 for g in v.groups))
    return {"bone_vertex_groups": len(groups), "weighted_verts": weighted, "verts": len(obj.data.vertices)}


def inspect_character(svc, basemesh, rig, loaded, clothes, face_keys, child_keys, height, skin):
    bones = [b.name for b in rig.data.bones]
    body_verts = body_vertex_set(basemesh)
    body_faces = {p.index for p in basemesh.data.polygons if all(v in body_verts for v in p.vertices)}
    tri_count = sum(len(basemesh.data.polygons[i].vertices) - 2 for i in body_faces)
    proxies = {}
    proxy_root = Path(svc["LocationService"].get_user_data("proxymeshes"))
    for obj_file in sorted(proxy_root.glob("*/*.obj")):
        proxies[obj_file.stem] = obj_counts(obj_file)
    parts = {}
    for obj, path in {**loaded, **clothes}.items():
        parts[obj.name] = {
            "asset": os.path.relpath(path, svc["LocationService"].get_user_data()).replace("\\", "/"),
            "verts": len(obj.data.vertices), "faces": len(obj.data.polygons),
            "tris": sum(len(p.vertices) - 2 for p in obj.data.polygons),
            "shape_keys": len(child_keys.get(obj.name, [])),
            "materials": material_report(obj), "weights": weight_report(obj, set(bones)),
        }
    macro_keys = [k.name for k in basemesh.data.shape_keys.key_blocks if k.name not in face_keys and k.name != "Basis"]
    targets_json = json.loads(Path(svc["LocationService"].get_mpfb_data("targets"), "target.json").read_text(encoding="utf-8"))
    target_files = {}
    for category in sorted(targets_json):
        folder = Path(svc["LocationService"].get_mpfb_data("targets")) / category
        target_files[category] = len(list(folder.glob("*.target.gz"))) if folder.is_dir() else 0
    rigs = sorted(p.name[4:-5] for p in Path(svc["LocationService"].get_mpfb_data("rigs"), "standard").glob("rig.*.json"))
    rigs += sorted("rigify." + p.name[4:-5] for p in Path(svc["LocationService"].get_mpfb_data("rigs"), "rigify").glob("rig.*.json"))
    return {
        "phenotype": PHENOTYPE,
        "height_m": round(height, 3),
        "basemesh": {
            "all_verts": len(basemesh.data.vertices), "all_faces": len(basemesh.data.polygons),
            "body_verts": len(body_verts), "body_faces": len(body_faces), "body_tris": tri_count,
            "uv": uv_report(basemesh, body_faces),
            "materials": material_report(basemesh),
            "skin_mhmat": os.path.relpath(skin, svc["LocationService"].get_user_data()).replace("\\", "/"),
            "weights": weight_report(basemesh, set(bones)),
            "vertex_groups_total": len(basemesh.vertex_groups),
            "macro_shape_keys": macro_keys,
            "modifiers": [(m.name, m.type) for m in basemesh.modifiers],
        },
        "face_shape_keys": face_keys,
        "child_face_keys": child_keys,
        "rig": {"name": RIG_NAME, "bones": len(bones), "deform_bones": sum(1 for b in rig.data.bones if b.use_deform),
                "bone_names": bones},
        "available_rigs": rigs,
        "parts": parts,
        "proxy_options": proxies,
        "target_files_per_category": target_files,
    }


# --------------------------------------------------------------------------- export and reimport

def game_material(svc, obj, mhmat_path, name):
    """Replace the object's materials with MPFB's GAMEENGINE model (Principled BSDF + diffuse/normal maps)."""
    from bl_ext.user_default.mpfb.services import MaterialService  # pylint: disable=import-outside-toplevel
    from bl_ext.user_default.mpfb.entities.material.mhmaterial import MhMaterial  # pylint: disable=import-outside-toplevel
    from bl_ext.user_default.mpfb.entities.nodemodel.v2.materials.nodewrappergameengine import (  # pylint: disable=import-outside-toplevel
        NodeWrapperGameEngine)
    obj.data.materials.clear()
    material = MaterialService.create_empty_material(name, obj)
    mhmat = MhMaterial()
    mhmat.populate_from_mhmat(mhmat_path)
    NodeWrapperGameEngine.create_instance(material.node_tree, mhmat=mhmat)
    for poly in obj.data.polygons:
        poly.material_index = 0
    return material


def export_fbx(svc, basemesh, loaded, skin, face_paths):
    """Make an MPFB export copy (macros baked, helpers removed, face keys re-added) and write the FBX.

    The export copy leaves out the clothing test, removes the clothing delete groups and swaps MPFB's
    Blender-only skin and eye shaders for its GAMEENGINE material model so Unity receives textures.
    Runs after the .blend is saved, so the edits never reach the saved file.
    """
    ExportService = svc["ExportService"]
    ObjectService = svc["ObjectService"]
    TargetService = svc["TargetService"]
    suffix = ".export"
    staging = collection(f"{NAME} | Export copy")
    copy_root = ExportService.create_character_copy(basemesh, name_suffix=suffix, place_in_collection=staging)
    copy_body = ObjectService.find_object_of_type_amongst_nearest_relatives(copy_root)
    sources = {original.name + suffix: path for original, path in loaded.items()}
    children = []
    for child in ObjectService.get_list_of_children(copy_root):
        if child == copy_body or child.type != "MESH":
            continue
        if child.name in sources:
            children.append(child)
        else:
            bpy.data.objects.remove(child, do_unlink=True)  # clothing test copies
    for modifier in list(copy_body.modifiers):
        if modifier.type == "MASK" and modifier.name.startswith("Delete."):
            copy_body.modifiers.remove(modifier)
    face_names = {p.name.replace(".target.gz", "") for p in face_paths}
    for key in list(copy_body.data.shape_keys.key_blocks)[::-1]:
        if key.name in face_names:
            copy_body.shape_key_remove(key)
    TargetService.bake_targets(copy_body)
    load_face_targets(svc, copy_body, face_paths)
    ExportService.bake_modifiers_remove_helpers(copy_body, bake_masks=True, bake_subdiv=False,
                                                remove_helpers=True, also_proxy=True)
    for obj in [copy_body, *children]:
        for modifier in list(obj.modifiers):
            if modifier.type == "SUBSURF":
                obj.modifiers.remove(modifier)
    game_material(svc, copy_body, skin, f"{NAME}_Skin")
    for child in children:
        mhclo = svc["Mhclo"]()
        mhclo.load(sources[child.name])
        part = child.name[len(NAME) + 1:-len(suffix)].replace("-", "_")
        if mhclo.material:
            game_material(svc, child, mhclo.material, f"{NAME}_{part}")
        child.name = child.data.name = f"{NAME}_{part}"
    copy_root.name = copy_root.data.name = NAME
    copy_body.name = copy_body.data.name = f"{NAME}_Body"
    bpy.ops.object.select_all(action="DESELECT")
    for obj in [copy_root, copy_body, *children]:
        obj.hide_set(False)
        obj.select_set(True)
    bpy.context.view_layer.objects.active = copy_root
    OUT_FBX.parent.mkdir(parents=True, exist_ok=True)
    result = bpy.ops.export_scene.fbx(
        filepath=str(OUT_FBX), use_selection=True, object_types={"ARMATURE", "MESH"}, use_mesh_modifiers=False,
        add_leaf_bones=False, mesh_smooth_type="FACE", axis_forward="-Z", axis_up="Y",
        apply_scale_options="FBX_SCALE_UNITS", bake_anim=False, use_armature_deform_only=False,
        path_mode="AUTO")
    if result != {"FINISHED"} or not OUT_FBX.is_file():
        raise RuntimeError(f"FBX export failed: {result}")
    exported = {
        "file": str(OUT_FBX.relative_to(ROOT)).replace("\\", "/"),
        "bytes": OUT_FBX.stat().st_size,
        "objects": {obj.name: {"type": obj.type,
                               "verts": len(obj.data.vertices) if obj.type == "MESH" else None,
                               "shape_keys": (len(obj.data.shape_keys.key_blocks) - 1)
                               if obj.type == "MESH" and obj.data.shape_keys else 0}
                    for obj in [copy_root, copy_body, *children]},
    }
    log("FBX written", OUT_FBX, exported["bytes"], "bytes")
    return exported


def reimport_check(original_bones):
    bpy.ops.wm.read_homefile(use_empty=True)
    result = bpy.ops.import_scene.fbx(filepath=str(OUT_FBX))
    if result != {"FINISHED"}:
        raise RuntimeError(f"FBX import failed: {result}")
    report = {"objects": {}}
    armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    for arm in armatures:
        names = [b.name for b in arm.data.bones]
        report["armature"] = {"name": arm.name, "bones": len(names),
                              "missing_vs_blend": sorted(set(original_bones) - set(names)),
                              "extra_vs_blend": sorted(set(names) - set(original_bones)),
                              "scale": [round(s, 4) for s in arm.scale]}
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        keys = obj.data.shape_keys.key_blocks if obj.data.shape_keys else []
        moving = []
        for key in keys:
            if key.name == "Basis":
                continue
            co = np.empty(len(key.data) * 3, dtype=np.float32)
            key.data.foreach_get("co", co)
            base = np.empty(len(key.data) * 3, dtype=np.float32)
            keys[0].data.foreach_get("co", base)
            if np.abs(co - base).max() > 1e-6:
                moving.append(key.name)
        bone_names = {b for a in armatures for b in a.data.bones.keys()}
        modifiers = [m.type for m in obj.modifiers]
        low = np.array(obj.bound_box).min(axis=0)
        high = np.array(obj.bound_box).max(axis=0)
        world = np.array(obj.matrix_world)
        report["objects"][obj.name] = {
            "verts": len(obj.data.vertices), "faces": len(obj.data.polygons),
            "shape_keys": max(len(keys) - 1, 0), "shape_keys_with_motion": len(moving),
            "shape_key_names": [k.name for k in keys if k.name != "Basis"],
            "uv_layers": [layer.name for layer in obj.data.uv_layers],
            "materials": [s.material.name for s in obj.material_slots if s.material],
            "material_images": material_report(obj),
            "armature_modifier": "ARMATURE" in modifiers,
            "parent": obj.parent.name if obj.parent else None,
            "weights": weight_report(obj, bone_names),
            "world_height_m": round(float((world[:3, :3] @ (high - low))[2]), 3),
        }
    return report


# --------------------------------------------------------------------------- render

PANELS = [
    ("Cam.Front", "anatomy", 900, 1100),
    ("Cam.ThreeQuarter", "anatomy", 760, 1100),
    ("Cam.Side", "anatomy", 600, 1100),
    ("Cam.Dressed", "dressed", 760, 1100),
    ("Cam.FaceFront", "anatomy", 600, 600),
    ("Cam.FaceProfile", "anatomy", 600, 600),
    ("Cam.FaceThreeQuarter", "anatomy", 600, 600),
    ("Cam.FaceExpression", "expression", 600, 600),
]


def set_mode(mode):
    dressed = mode == "dressed"
    rig = next(o for o in bpy.data.objects if o.get(ROLE) == "rig")
    body = next(o for o in bpy.data.objects if o.get(ROLE) == "body")
    for obj in bpy.data.objects:
        if obj.get(ROLE) == "clothes":
            obj.hide_render = not dressed
    for modifier in body.modifiers:
        if modifier.type == "MASK" and modifier.name.startswith("Delete."):
            modifier.show_render = dressed
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.get(ROLE)]
    set_face_keys(meshes, REVIEW_EXPRESSION if mode == "expression" else {})
    jaw = rig.pose.bones["mixamorig:Jaw"]
    jaw.rotation_mode = "XYZ"
    jaw.rotation_euler = (math.radians(JAW_OPEN_DEGREES) if mode == "expression" else 0.0, 0.0, 0.0)


def render_sheet(samples):
    scene = bpy.context.scene
    scene.eevee.taa_render_samples = samples
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.resolution_percentage = 100
    VIEWS_DIR.mkdir(parents=True, exist_ok=True)
    tiles = []
    for camera, mode, width, height in PANELS:
        set_mode(mode)
        scene.camera = bpy.data.objects[camera]
        scene.render.resolution_x = width
        scene.render.resolution_y = height
        path = VIEWS_DIR / f"{camera}.png"
        scene.render.filepath = str(path)
        start = time.time()
        bpy.ops.render.render(write_still=True)
        log("rendered", camera, f"{time.time() - start:.1f}s")
        image = bpy.data.images.load(str(path), check_existing=False)
        pixels = np.empty(image.size[0] * image.size[1] * 4, dtype=np.float32)
        image.pixels.foreach_get(pixels)
        tiles.append(pixels.reshape(image.size[1], image.size[0], 4))
        bpy.data.images.remove(image)
    set_mode("anatomy")
    gap = 8
    top = np.concatenate([np.pad(t, ((0, 0), (0, gap), (0, 0)), constant_values=0.08) for t in tiles[:4]], axis=1)
    bottom = np.concatenate([np.pad(t, ((0, 0), (0, gap), (0, 0)), constant_values=0.08) for t in tiles[4:]], axis=1)
    width = max(top.shape[1], bottom.shape[1])
    top = np.pad(top, ((0, 0), (0, width - top.shape[1]), (0, 0)), constant_values=0.08)
    bottom = np.pad(bottom, ((0, 0), (0, width - bottom.shape[1]), (0, 0)), constant_values=0.08)
    divider = np.full((gap, top.shape[1], 4), 0.08, dtype=np.float32)
    sheet = np.concatenate([bottom, divider, top], axis=0)  # Blender rows start at the bottom
    sheet[..., 3] = 1.0
    out = bpy.data.images.new("MPFB_Probe_Sheet", width=sheet.shape[1], height=sheet.shape[0], alpha=False)
    out.pixels.foreach_set(sheet.ravel())
    OUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    out.filepath_raw = str(OUT_PNG)
    out.file_format = "PNG"
    out.save()
    log("sheet", OUT_PNG, sheet.shape[1], "x", sheet.shape[0])
    return {"file": str(OUT_PNG.relative_to(ROOT)).replace("\\", "/"), "size": [sheet.shape[1], sheet.shape[0]],
            "panels": [p[0] for p in PANELS], "samples": samples}


# --------------------------------------------------------------------------- cast range

OUT_RANGE = ROOT / "Blender" / "Previews" / "MPFB_Probe_Range.png"

# Macro-only sketches showing the proportion range; they are not cast designs.
CAST_RANGE = [
    ("Vikram", dict(gender=1.0, age=0.6, muscle=0.72, weight=0.5, height=0.55, proportions=0.85)),
    ("Betal", dict(gender=1.0, age=0.95, muscle=0.2, weight=0.08, height=0.5, proportions=0.35)),
    ("Gopal", dict(gender=1.0, age=0.55, muscle=0.5, weight=0.55, height=0.42, proportions=0.55)),
    ("Nandu", dict(gender=1.0, age=0.7, muscle=0.42, weight=0.62, height=0.38, proportions=0.5)),
    ("Halwai", dict(gender=1.0, age=0.68, muscle=0.3, weight=0.98, height=0.36, proportions=0.4)),
    ("Neighbour", dict(gender=0.0, age=0.64, muscle=0.4, weight=0.62, height=0.38, proportions=0.5)),
    ("Girl", dict(gender=0.0, age=0.17, muscle=0.45, weight=0.45, height=0.5, proportions=0.5)),
    ("Crowd elder", dict(gender=0.0, age=0.92, muscle=0.3, weight=0.4, height=0.3, proportions=0.4)),
    ("Crowd youth", dict(gender=1.0, age=0.44, muscle=0.6, weight=0.3, height=0.5, proportions=0.6)),
]


def stage_range(samples):
    enable_mpfb()
    svc = mpfb()
    clear_scene()
    skin = bpy.data.materials.new("Range.Skin")
    if skin.node_tree is None:
        skin.use_nodes = True
    bsdf = skin.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.2, 0.1, 0.06, 1)
    bsdf.inputs["Roughness"].default_value = 0.55
    spacing = 1.3
    heights = []
    for index, (label, macros) in enumerate(CAST_RANGE):
        phenotype = dict(PHENOTYPE)
        phenotype.update(macros)
        body = svc["HumanService"].create_human(mask_helpers=True, detailed_helpers=False, extra_vertex_groups=False,
                                                feet_on_ground=True, scale=0.1, macro_detail_dict=phenotype)
        body.name = f"Range.{label}"
        body.data.materials.clear()
        body.data.materials.append(skin)
        body.location.x = (index - (len(CAST_RANGE) - 1) / 2) * spacing
        bpy.context.view_layer.update()
        low, high = evaluated_body_bounds(body)
        heights.append((label, round(float(high[2] - low[2]), 3)))
        text = bpy.data.curves.new(f"Label.{label}", "FONT")
        text.body = f"{label}\n{high[2] - low[2]:.2f} m"
        text.size = 0.075
        text.align_x = "CENTER"
        label_obj = bpy.data.objects.new(f"Label.{label}", text)
        label_obj.location = (body.location.x, -0.4, 0.02)
        label_obj.rotation_euler = (math.radians(90), 0, 0)
        bpy.context.scene.collection.objects.link(label_obj)
        log("range", label, heights[-1][1], "m")
    width = len(CAST_RANGE) * spacing + 0.2
    cam_data = bpy.data.cameras.new("Cam.Range")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = width
    cam = bpy.data.objects.new("Cam.Range", cam_data)
    cam.location = (0, -8, 0.95)
    cam.rotation_euler = (math.radians(90), 0, 0)
    bpy.context.scene.collection.objects.link(cam)
    for name, loc, energy, size in (("Key", (-3, -4, 4), 500, 4), ("Fill", (4, -4, 2), 160, 5), ("Rim", (0, 4, 3), 250, 4)):
        data = bpy.data.lights.new(name, "AREA")
        data.energy = energy
        data.size = size
        light = bpy.data.objects.new(name, data)
        light.location = loc
        light.rotation_euler = (Vector((0, 0, 1.0)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        bpy.context.scene.collection.objects.link(light)
    scene = bpy.context.scene
    world = scene.world or bpy.data.worlds.new("World")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.2, 0.2, 0.21, 1)
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = samples
    scene.view_settings.view_transform = "AgX"
    scene.camera = cam
    scene.render.resolution_x = 3200
    scene.render.resolution_y = int(3200 * 2.25 / width)
    scene.render.filepath = str(OUT_RANGE)
    scene.render.image_settings.file_format = "PNG"
    bpy.ops.render.render(write_still=True)
    log("range sheet", OUT_RANGE)
    if OUT_REPORT.is_file():
        report = json.loads(OUT_REPORT.read_text(encoding="utf-8"))
        report["cast_range"] = {"file": str(OUT_RANGE.relative_to(ROOT)).replace("\\", "/"),
                                "heights_m": dict(heights),
                                "macros": {label: macros for label, macros in CAST_RANGE}}
        OUT_REPORT.write_text(json.dumps(report, indent=1), encoding="utf-8")


# --------------------------------------------------------------------------- main

def stage_install_pack(pack):
    """Load a MakeHuman asset pack zip into MPFB's user data with MPFB's own load_pack operator."""
    enable_mpfb()
    svc = mpfb()
    AssetService = svc["AssetService"]
    pack = Path(pack).resolve()
    check = AssetService.check_asset_pack_zip(str(pack))
    if check is not None:
        raise RuntimeError(f"{pack} is not a valid asset pack zip: {check}")
    result = bpy.ops.mpfb.load_pack(filepath=str(pack))
    if result != {"FINISHED"}:
        raise RuntimeError(f"mpfb.load_pack returned {result}")
    AssetService.update_all_asset_lists()
    data = Path(svc["LocationService"].get_user_data())
    for sub in ("skins", "eyes", "eyebrows", "eyelashes", "teeth", "tongue", "proxymeshes", "clothes", "hair"):
        folder = data / sub
        log("installed", sub, sorted(p.name for p in folder.iterdir() if p.is_dir()) if folder.is_dir() else [])
    log("user data", data)


def stage_build():
    started = time.time()
    version = enable_mpfb()
    svc = mpfb()
    clear_scene()
    basemesh, rig, loaded, clothes, face_keys, child_keys, skin = build_character(svc)
    height = build_review_rig(basemesh, rig)
    report = {"mpfb_version": version, "blender": bpy.app.version_string,
              "user_data": svc["LocationService"].get_user_data()}
    report.update(inspect_character(svc, basemesh, rig, loaded, clothes, face_keys, child_keys, height, skin))
    bpy.context.scene.name = f"{NAME} | Review"
    OUT_BLEND.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_BLEND), compress=True)
    log("saved", OUT_BLEND)
    report["blend"] = {"file": str(OUT_BLEND.relative_to(ROOT)).replace("\\", "/"), "bytes": OUT_BLEND.stat().st_size}
    face_paths = expression_unit_targets(svc)
    report["fbx_export"] = export_fbx(svc, basemesh, loaded, skin, face_paths)
    original_bones = report["rig"]["bone_names"]
    report["fbx_reimport"] = reimport_check(original_bones)
    report["build_seconds"] = round(time.time() - started, 1)
    WORK.mkdir(parents=True, exist_ok=True)
    OUT_REPORT.write_text(json.dumps(report, indent=1), encoding="utf-8")
    log("report", OUT_REPORT)


def stage_render(samples):
    if not bpy.data.filepath or Path(bpy.data.filepath).resolve() != OUT_BLEND.resolve():
        raise RuntimeError(f"Open {OUT_BLEND} before the render stage")
    result = render_sheet(samples)
    if OUT_REPORT.is_file():
        report = json.loads(OUT_REPORT.read_text(encoding="utf-8"))
        report["render"] = result
        OUT_REPORT.write_text(json.dumps(report, indent=1), encoding="utf-8")


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--stage", choices=("install-pack", "build", "render", "range"), required=True)
    parser.add_argument("--samples", type=int, default=64)
    parser.add_argument("--pack", help="asset pack zip for --stage install-pack")
    parser.add_argument("--with-range", action="store_true",
                        help="after --stage render, also render the cast-range lineup in the same GPU lock")
    args = parser.parse_args(argv)
    if args.stage == "install-pack":
        if not args.pack:
            parser.error("--stage install-pack needs --pack <zip>")
        stage_install_pack(args.pack)
    elif args.stage == "build":
        stage_build()
    elif args.stage == "render":
        stage_render(args.samples)
        if args.with_range:
            bpy.ops.wm.read_homefile(use_empty=True)
            stage_range(32)
    else:
        stage_range(args.samples)


if __name__ == "__main__":
    main()
