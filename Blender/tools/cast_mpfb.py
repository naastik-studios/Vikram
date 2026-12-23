"""Shared building blocks for the MPFB-based cast (Vikram first, then the rest of Chapter 1).

* build_body: an MPFB human from macros plus named face/body targets, a Unity-ready mixamo rig,
  eyes, brows, lashes, teeth, tongue, skin and the CC0 expression units as shape keys.
* Geometry helpers in world space: rest-pose coordinates and normals with all shape keys mixed,
  per-vertex bone-weight masks for selecting body regions, and a BVH for clearance checks.
* make_shell: garment shells offset from a body region, smoothed so muscles read as cloth.
* transfer_weights / transfer_face_keys: give attached meshes (garments, beard, hair) the body's
  skin weights and face shapes, so they follow the rig and the visemes.
* image_material: Principled BSDF with a painted texture, exportable to Unity.

All functions are pure Blender/numpy so character builders can be scripted headless.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector, kdtree
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mpfb_probe as probe  # noqa: E402  pylint: disable=wrong-import-position

ROLE = probe.ROLE
FACE_KEYS_PROP = probe.FACE_KEYS_PROP
RIG_NAME = "mixamo_unity"


def log(*parts):
    print("[cast]", *parts, flush=True)


# --------------------------------------------------------------------------- body

def target_path(svc, name):
    if str(name).endswith(".target.gz"):  # a solved head (cast_face)
        return str(name)
    path = svc["TargetService"].target_full_path(name)
    if not path:
        raise FileNotFoundError(f"MPFB target '{name}' not found")
    return path


def measure_height(basemesh):
    low, high = probe.evaluated_body_bounds(basemesh)
    return float(high[2] - low[2])


def bare_shape(macros, targets):
    """Coordinates, visible vertices and polygons of the shaped mesh without rig or parts."""
    probe.enable_mpfb()
    svc = probe.mpfb()
    body = svc["HumanService"].create_human(mask_helpers=True, detailed_helpers=True, extra_vertex_groups=True, feet_on_ground=True, scale=0.1,
                                            macro_detail_dict=dict(macros))
    for tname, value in targets.items():
        svc["TargetService"].load_target(body, target_path(svc, tname), weight=value, name=tname)
    world, _, polys = rest_mesh(body)
    seen = visible_mask(body)
    bpy.data.objects.remove(body, do_unlink=True)
    return world, seen, np.array([[*p, *[-1] * (4 - len(p))] for p in polys])


def build_body(name, macros, targets, eyebrow, skin_mhmat, skin_tint=None, target_height=None, collection=None):
    """Create the shaped MPFB body. Returns dict(body, rig, parts{name: obj}, face_keys, height)."""
    probe.enable_mpfb()
    svc = probe.mpfb()
    hs = svc["HumanService"]
    macros = dict(macros)
    slope = 1.25  # metres per unit of the height macro around adult heights (measured)
    previous = None
    for attempt in range(5):
        body = hs.create_human(mask_helpers=True, detailed_helpers=True, extra_vertex_groups=True,
                               feet_on_ground=True, scale=0.1, macro_detail_dict=macros)
        for tname, value in targets.items():
            svc["TargetService"].load_target(body, target_path(svc, tname), weight=value, name=Path(tname).name.replace(".target.gz", ""))
        height = measure_height(body)
        log(name, "attempt", attempt, "height macro", round(macros["height"], 4), "->", round(height, 4), "m")
        if target_height is None or abs(height - target_height) < 0.004 or attempt == 4:
            break
        if previous and abs(macros["height"] - previous[0]) > 1e-5:
            slope = max((height - previous[1]) / (macros["height"] - previous[0]), 0.3)  # secant
        previous = (macros["height"], height)
        macros["height"] = float(np.clip(macros["height"] + (target_height - height) / slope, 0.0, 1.0))
        bpy.data.objects.remove(body, do_unlink=True)
    log(name, "height", round(height, 3), "m with height macro", round(macros["height"], 3))
    body.name = f"{name}.body"
    subdiv = body.modifiers.new("Subdivision", "SUBSURF")
    subdiv.levels = 0
    subdiv.render_levels = 1
    rig = hs.add_builtin_rig(body, RIG_NAME, import_weights=True)
    rig.name = rig.data.name = f"{name}.rig"

    parts = {}
    loaded = {}
    for subdir, fragment, object_type, material, levels in [
        ("eyes", "high-poly/high-poly.mhclo", "Eyes", "MAKESKIN", 1),
        ("eyebrows", f"{eyebrow}/{eyebrow}.mhclo", "Eyebrows", "MAKESKIN", 0),
        ("eyelashes", "eyelashes01/eyelashes01.mhclo", "Eyelashes", "MAKESKIN", 0),
        ("teeth", "teeth_base/teeth_base.mhclo", "Teeth", "MAKESKIN", 0),
        ("tongue", "tongue01/tongue01.mhclo", "Tongue", "MAKESKIN", 0),
    ]:
        path = probe.asset(svc, subdir, fragment)
        part = hs.add_mhclo_asset(path, body, asset_type=object_type, subdiv_levels=levels, material_type=material)
        part[ROLE] = "bodypart"
        part["mhclo_path"] = path
        parts[subdir] = part
        loaded[part] = path

    skin = probe.asset(svc, "skins", skin_mhmat)
    hs.set_character_skin(skin, body, skin_type="ENHANCED_SSS", material_instances=True)
    body["skin_mhmat"] = skin
    if skin_tint and skin_tint.get("painted_skin"):
        # Painted, graded copies of the MakeHuman textures (see painted_textures.paint_skin / paint_eye).
        import painted_textures as paint  # pylint: disable=import-outside-toplevel
        diffuse = next(Path(skin).parent.glob("*diffuse*.png"))
        painted = paint.paint_skin(diffuse, skin_tint["painted_skin"], **skin_tint.get("grade", {}))
        swap_images(body, "diffuse", painted)
        body["painted_skin"] = str(painted)
    if skin_tint and skin_tint.get("painted_eye"):
        import painted_textures as paint  # pylint: disable=import-outside-toplevel
        eye_src = next(Path(probe.asset(svc, "eyes", "high-poly/high-poly.mhclo")).parents[1].glob("materials/brown_eye.png"))
        painted_eye = paint.paint_eye(eye_src, skin_tint["painted_eye"])
        swap_images(parts["eyes"], "eye", painted_eye)
        parts["eyes"]["painted_eye"] = str(painted_eye)

    face_paths = probe.expression_unit_targets(svc)
    face_keys = probe.load_face_targets(svc, body, face_paths)
    child_keys = probe.interpolate_face_keys(svc, body, face_keys, loaded)
    body.use_shape_key_edit_mode = True
    body[FACE_KEYS_PROP] = json.dumps(face_keys)
    for part in parts.values():
        part[FACE_KEYS_PROP] = json.dumps(child_keys.get(part.name, []))
    body[ROLE] = "body"
    rig[ROLE] = "rig"
    if collection:
        for obj in [rig, body, *parts.values()]:
            probe.move_to(obj, collection)
    for modifier in body.modifiers:
        if modifier.type == "MASK" and modifier.name.startswith("Delete."):
            modifier.show_render = modifier.show_viewport = False
    svc["ObjectService"].deselect_and_deactivate_all()
    return {"body": body, "rig": rig, "parts": parts, "face_keys": face_keys, "height": height, "svc": svc}


def swap_images(obj, contains, new_path):
    """Point every image texture whose file name contains `contains` at `new_path`."""
    image = bpy.data.images.load(str(new_path), check_existing=True)
    count = 0
    seen = set()

    def walk(tree):
        nonlocal count
        if tree is None or tree.name in seen:
            return
        seen.add(tree.name)
        for node in tree.nodes:
            if node.type == "TEX_IMAGE" and node.image and contains.lower() in Path(node.image.filepath).name.lower():
                node.image = image
                count += 1
            elif node.type == "GROUP":
                walk(node.node_tree)

    for slot in obj.material_slots:
        if slot.material:
            walk(slot.material.node_tree)
    log("swapped", count, "image nodes on", obj.name, "->", Path(new_path).name)
    return count


def tune_hair_cards(obj, rgb, alpha_power=0.55):
    """Brows and lashes: solid near-black colour, denser alpha (cards read as heavy painted strokes)."""
    for slot in obj.material_slots:
        mat = slot.material
        if not mat or not mat.node_tree:
            continue
        nt = mat.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        images = [n for n in nt.nodes if n.type == "TEX_IMAGE"]
        tex = next((n for n in images if "diffuse" in n.name.lower()), images[0] if images else None)
        if not bsdf or not tex:
            continue
        for link in list(bsdf.inputs["Base Color"].links):
            nt.links.remove(link)
        bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.92
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.08
        power = nt.nodes.new("ShaderNodeMath")
        power.operation = "POWER"
        power.inputs[1].default_value = alpha_power
        for link in list(bsdf.inputs["Alpha"].links):
            nt.links.remove(link)
        nt.links.new(tex.outputs["Alpha"], power.inputs[0])
        nt.links.new(power.outputs[0], bsdf.inputs["Alpha"])


def skin_groups(body):
    """The MPFB skin node groups used by the body's materials (each listed once)."""
    trees = {}
    for slot in body.material_slots:
        mat = slot.material
        if not mat or not mat.node_tree:
            continue
        for node in mat.node_tree.nodes:
            if node.type == "GROUP" and node.node_tree:
                trees.setdefault(node.node_tree.name, (node.node_tree, []))[1].append(node)
    return list(trees.values())


def tune_skin(body, roughness=0.62, sss=None, specular=None):
    for tree, nodes in skin_groups(body):
        for node in nodes:
            if "Roughness" in node.inputs:
                node.inputs["Roughness"].default_value = roughness
            for name in ("Clearcoat", "colorMixInStrength"):
                if name in node.inputs:
                    node.inputs[name].default_value = 0.0
            if sss is not None and "SSS strength" in node.inputs:
                node.inputs["SSS strength"].default_value = sss
        bsdf = next((n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is not None and specular is not None and "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = specular


def groom_mask(body, mask_path, roughness=0.95, specular=0.04):
    """Painted beard/hair areas are matte: blend roughness and specular towards hair values by a mask
    texture laid out on the body UVs."""
    image = bpy.data.images.load(str(mask_path), check_existing=True)
    image.reload()
    image.colorspace_settings.name = "Non-Color"
    for tree, _nodes in skin_groups(body):
        nodes, links = tree.nodes, tree.links
        bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
        tex = nodes.get("GroomMask") or nodes.new("ShaderNodeTexImage")
        tex.name = tex.label = "GroomMask"
        tex.image = image
        coords = next((n for n in nodes if n.type == "TEX_COORD"), None)
        if coords is not None:
            links.new(coords.outputs["UV"], tex.inputs["Vector"])
        rough_in = bsdf.inputs["Roughness"]
        source = rough_in.links[0].from_socket if rough_in.links else None
        if source is not None and source.node.name == "GroomRoughness":
            source = source.node.inputs[6].links[0].from_socket if source.node.inputs[6].links else None
        mix = nodes.get("GroomRoughness") or nodes.new("ShaderNodeMix")
        mix.name = "GroomRoughness"
        mix.data_type = "FLOAT"
        if source is not None:
            links.new(source, mix.inputs[2])
        else:
            mix.inputs[2].default_value = rough_in.default_value
        mix.inputs[3].default_value = roughness
        links.new(tex.outputs["Color"], mix.inputs["Factor"])
        links.new(mix.outputs[0], rough_in)
        if "Specular IOR Level" in bsdf.inputs:
            spec_in = bsdf.inputs["Specular IOR Level"]
            if spec_in.links and spec_in.links[0].from_node.name == "GroomSpecular":
                base = spec_in.links[0].from_node.inputs[2].default_value
            else:
                base = spec_in.default_value
            smix = nodes.get("GroomSpecular") or nodes.new("ShaderNodeMix")
            smix.name = "GroomSpecular"
            smix.data_type = "FLOAT"
            smix.inputs[2].default_value = base
            smix.inputs[3].default_value = specular
            links.new(tex.outputs["Color"], smix.inputs["Factor"])
            links.new(smix.outputs[0], spec_in)


def tune_eyes(eyes, roughness=0.25, specular=0.35):
    for slot in eyes.material_slots:
        mat = slot.material
        if not mat or not mat.node_tree:
            continue
        for node in mat.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED":
                node.inputs["Roughness"].default_value = roughness
                if "Specular IOR Level" in node.inputs:
                    node.inputs["Specular IOR Level"].default_value = specular


def eye_centres(eyes):
    """{1: left, -1: right} middle of the ball that fits the white of each eye, in world space. It lies some millimetres
    behind the middle of the mesh, whose back is flat: turned about any other point the white comes out through the lids."""
    co = np.array([eyes.matrix_world @ v.co for v in eyes.data.vertices])
    out = {}
    for sign in (1, -1):
        q = co[co[:, 0] * sign > 0]
        keep = np.ones(len(q), bool)
        for _ in range(6):  # without the cornea and the flat back
            s = np.linalg.lstsq(np.c_[2 * q[keep], np.ones(keep.sum())], (q[keep] ** 2).sum(axis=1), rcond=None)[0]
            miss = np.abs(np.linalg.norm(q - s[:3], axis=1) - np.sqrt(s[3] + (s[:3] ** 2).sum()))
            keep = miss <= max(np.percentile(miss, 70), 1e-5)
        out[sign] = s[:3]
    return out


def seat_eye_bones(rig, eyes):
    """Move the eye bones into the middle of the eyeballs, so that a glance in Unity rolls them in place."""
    back, moved = rig.matrix_world.inverted(), []
    centres = eye_centres(eyes)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    for sign, side in ((1, "Left"), (-1, "Right")):
        bone = rig.data.edit_bones[f"mixamorig:{side}Eye"]
        shift = back @ Vector(centres[sign].tolist()) - bone.head
        bone.use_connect = False
        bone.head, bone.tail = bone.head + shift, bone.tail + shift
        moved.append(round(shift.length * rig.matrix_world.to_scale()[0] * 1000, 1))
    bpy.ops.object.mode_set(mode="OBJECT")
    return moved


def clear_cornea(eyes):
    """The iris is a recessed disc behind a clear shell: keep the iris matte and let only the shell reflect."""
    for slot in eyes.material_slots:
        nt = slot.material.node_tree if slot.material else None
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None) if nt else None
        if not bsdf or not bsdf.inputs["Alpha"].is_linked:
            continue
        alpha = bsdf.inputs["Alpha"].links[0].from_socket
        nt.links.remove(bsdf.inputs["Alpha"].links[0])
        bsdf.inputs["Alpha"].default_value = 1.0
        bsdf.inputs["Roughness"].default_value = 0.14
        if bsdf.inputs["Base Color"].is_linked:  # wet white of the eye, matt iris: a sheen on the iris disc greys its colour
            bright, wet = nt.nodes.new("ShaderNodeRGBToBW"), nt.nodes.new("ShaderNodeMapRange")
            wet.inputs["From Min"].default_value, wet.inputs["From Max"].default_value = 0.22, 0.42
            wet.inputs["To Max"].default_value = 0.4
            nt.links.new(bsdf.inputs["Base Color"].links[0].from_socket, bright.inputs[0])
            nt.links.new(bright.outputs[0], wet.inputs["Value"])
            nt.links.new(wet.outputs["Result"], bsdf.inputs["Specular IOR Level"])
        else:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
        shell, clear, gloss, fres, both = (nt.nodes.new(k) for k in ("ShaderNodeMixShader", "ShaderNodeBsdfTransparent", "ShaderNodeBsdfAnisotropic",
                                                                     "ShaderNodeValue", "ShaderNodeMixShader"))
        gloss.inputs["Roughness"].default_value = 0.08
        fres.outputs[0].default_value = 0.018  # a small bright glint, no grey veil over the iris
        nt.links.new(fres.outputs[0], shell.inputs[0])
        nt.links.new(clear.outputs[0], shell.inputs[1])
        nt.links.new(gloss.outputs[0], shell.inputs[2])
        nt.links.new(alpha, both.inputs[0])
        nt.links.new(shell.outputs[0], both.inputs[1])
        nt.links.new(bsdf.outputs[0], both.inputs[2])
        nt.links.new(both.outputs[0], out.inputs["Surface"])


# --------------------------------------------------------------------------- rest geometry

def rest_mesh(body):
    """World-space coordinates and vertex normals of the body with its current shape-key mix (no rig)."""
    key = body.shape_key_add(name="__rest_mix", from_mix=True)
    co = np.empty(len(key.data) * 3, np.float64)
    key.data.foreach_get("co", co)
    body.shape_key_remove(key)
    co = co.reshape(-1, 3)
    mesh = body.data.copy()
    mesh.vertices.foreach_set("co", co.astype(np.float32).ravel())
    mesh.update()
    normals = np.array([v.normal[:] for v in mesh.vertices], np.float64)
    polys = [tuple(p.vertices) for p in mesh.polygons]
    bpy.data.meshes.remove(mesh)
    mw = np.array(body.matrix_world)
    world = co @ mw[:3, :3].T + mw[:3, 3]
    nrm = normals @ np.linalg.inv(mw[:3, :3])  # inverse-transpose for normals
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-12
    return world, nrm, polys


def group_weights(obj, names):
    """Sum of the named vertex-group weights per vertex."""
    idx = {g.index for g in obj.vertex_groups if g.name in names}
    out = np.zeros(len(obj.data.vertices))
    for v in obj.data.vertices:
        for g in v.groups:
            if g.group in idx:
                out[v.index] += g.weight
    return out


def visible_mask(body):
    """True for real skin vertices (not MPFB helper geometry)."""
    helper = group_weights(body, {"HelperGeometry", "JointCubes"})
    return helper < 0.5


def body_bvh(world, polys, visible):
    keep = [p for p in polys if all(visible[i] for i in p)]
    return BVHTree.FromPolygons([Vector(c) for c in world], keep)


# --------------------------------------------------------------------------- mesh building

def mesh_object(name, verts, faces, collection, uvs=None, material=None, smooth=True):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    mesh.update()
    if uvs is not None:
        layer = mesh.uv_layers.new(name="UVMap")
        loop_uv = np.array([uvs[l.vertex_index] for l in mesh.loops], np.float32)
        layer.data.foreach_set("uv", loop_uv.ravel())
    if smooth:
        for p in mesh.polygons:
            p.use_smooth = True
    if material:
        mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    return obj


def laplacian(verts, faces, iterations, pinned=None, factor=0.5):
    n = len(verts)
    nbrs = [set() for _ in range(n)]
    for f in faces:
        for a, b in zip(f, f[1:] + f[:1]):
            nbrs[a].add(b)
            nbrs[b].add(a)
    v = verts.copy()
    for _ in range(iterations):
        avg = np.array([v[list(s)].mean(axis=0) if s else v[i] for i, s in enumerate(nbrs)])
        move = (avg - v) * factor
        if pinned is not None:
            move[pinned] = 0
        v += move
    return v


def boundary_vertices(faces, n):
    edges = {}
    for f in faces:
        for a, b in zip(f, f[1:] + f[:1]):
            key = (min(a, b), max(a, b))
            edges[key] = edges.get(key, 0) + 1
    out = np.zeros(n, bool)
    for (a, b), c in edges.items():
        if c == 1:
            out[a] = out[b] = True
    return out


def push_out(verts, bvh, clearance):
    """Move any vertex closer than `clearance` to the body surface back outside it."""
    out = verts.copy()
    for i, p in enumerate(verts):
        loc, normal, _, dist = bvh.find_nearest(Vector(p))
        if loc is None:
            continue
        to_p = Vector(p) - loc
        inside = to_p.dot(normal) < 0
        if inside or dist < clearance:
            out[i] = np.array(loc + normal * clearance)
    return out


def make_shell(name, world, normals, polys, select, offset, collection, bvh, smooth=6, clearance=None,
               material=None, uv_scale=0.25, solidify=0.0, pin_boundary=False):
    """Offset shell over the selected body faces. `select` is a per-vertex bool mask; `offset` a scalar
    or per-vertex array (metres)."""
    faces_src = [p for p in polys if all(select[i] for i in p)]
    used = sorted({i for f in faces_src for i in f})
    remap = {old: new for new, old in enumerate(used)}
    faces = [[remap[i] for i in f] for f in faces_src]
    off = offset[used] if isinstance(offset, np.ndarray) else np.full(len(used), offset)
    verts = world[used] + normals[used] * off[:, None]
    pinned = boundary_vertices(faces, len(used))
    verts = laplacian(verts, faces, smooth, pinned=pinned if pin_boundary else None, factor=0.45)
    if clearance:
        verts = push_out(verts, bvh, clearance)
    uvs = cylindrical_uv(verts, uv_scale)
    obj = mesh_object(name, verts, faces, collection, uvs, material)
    obj["source_vertices"] = json.dumps(used) if len(used) < 40000 else ""
    if solidify:
        mod = obj.modifiers.new("Thickness", "SOLIDIFY")
        mod.thickness = solidify
        mod.offset = -1.0
    return obj, np.array(used)


def cylindrical_uv(verts, scale, centre=None):
    c = verts.mean(axis=0) if centre is None else centre
    ang = np.arctan2(verts[:, 0] - c[0], -(verts[:, 1] - c[1]))
    r = np.linalg.norm(verts[:, :2] - c[:2], axis=1).mean()
    return np.stack([ang * r / scale, verts[:, 2] / scale], 1)


# --------------------------------------------------------------------------- rig and face shapes

def bone_groups(body):
    return [g.name for g in body.vertex_groups if g.name.startswith("mixamorig:")]


def transfer_weights(obj, body, rig, world, visible, k=4, override=None, second=None):
    """Inverse-distance weights from the k nearest visible body vertices; `override(world_co) -> {bone: w}`.
    second: (mask over the vertices of obj, other visible mask) - those vertices take their weights from the other set."""
    names = bone_groups(body)
    gi = {body.vertex_groups[n].index: j for j, n in enumerate(names)}
    W = np.zeros((len(world), len(names)), np.float32)
    for v in body.data.vertices:
        for g in v.groups:
            j = gi.get(g.group)
            if j is not None:
                W[v.index, j] = g.weight
    trees = []
    for mask in (visible, second[1] if second else None):
        if mask is None:
            continue
        tree = kdtree.KDTree(int(mask.sum()))
        for i in np.flatnonzero(mask):
            tree.insert(Vector(world[i]), int(i))
        tree.balance()
        trees.append(tree)
    groups = {n: obj.vertex_groups.get(n) or obj.vertex_groups.new(name=n) for n in names}
    mw = obj.matrix_world
    for v in obj.data.vertices:
        p = mw @ v.co
        if override:
            custom = override(np.array(p))
            if custom:
                for bone, w in custom.items():
                    groups[bone].add([v.index], float(w), "REPLACE")
                continue
        hits = trees[1 if second and second[0][v.index] else 0].find_n(p, k)
        acc = np.zeros(len(names))
        total = 0.0
        for _, idx, dist in hits:
            w = 1.0 / max(dist, 1e-4)
            acc += W[idx] * w
            total += w
        acc /= max(total, 1e-9)
        top = np.argsort(acc)[::-1][:4]
        s = acc[top].sum()
        for j in top:
            if acc[j] > 1e-3:
                groups[names[j]].add([v.index], float(acc[j] / s), "REPLACE")
    mod = obj.modifiers.get("Armature") or obj.modifiers.new("Armature", "ARMATURE")
    mod.object = rig
    obj.parent = rig
    obj.matrix_parent_inverse = rig.matrix_world.inverted()


def transfer_face_keys(obj, body, world, visible, key_names, reach=0.02, k=3):
    """Copy face shape-key deltas from the nearest body vertices onto an attached mesh (beard, hair)."""
    keys = body.data.shape_keys.key_blocks
    basis = np.empty(len(body.data.vertices) * 3, np.float64)
    body.data.shape_keys.reference_key.data.foreach_get("co", basis)
    basis = basis.reshape(-1, 3)
    rot = np.array(body.matrix_world.to_3x3())
    deltas = {}
    for name in key_names:
        if name in keys:
            co = np.empty(len(basis) * 3, np.float64)
            keys[name].data.foreach_get("co", co)
            d = (co.reshape(-1, 3) - basis) @ rot.T
            if np.abs(d).max() > 1e-6:
                deltas[name] = d
    if not deltas:
        return []
    moving = np.flatnonzero(visible & (np.max([np.abs(d).max(axis=1) for d in deltas.values()], axis=0) > 1e-6))
    tree = kdtree.KDTree(len(moving))
    for i in moving:
        tree.insert(Vector(world[i]), int(i))
    tree.balance()
    if obj.data.shape_keys is None:
        obj.shape_key_add(name="Basis", from_mix=False)
    mw = obj.matrix_world
    inv = np.array(mw.inverted().to_3x3())
    local = np.array([v.co[:] for v in obj.data.vertices])
    pts = [mw @ v.co for v in obj.data.vertices]
    near = [tree.find_n(p, k) for p in pts]
    made = []
    # Inverse-distance blend of the nearest deltas, faded out with distance from the skin.
    blend = []
    for hits in near:
        idx = np.array([h[1] for h in hits])
        dist = np.array([h[2] for h in hits])
        w = 1.0 / np.maximum(dist, 1e-4)
        blend.append((idx, w / w.sum(), max(0.0, 1.0 - dist.min() / reach)))
    for name, d in deltas.items():
        out = np.zeros_like(local)
        for vi, (idx, w, fade) in enumerate(blend):
            if fade > 0:
                out[vi] = (d[idx] * w[:, None]).sum(axis=0) * fade
        if np.abs(out).max() < 1e-6:
            continue
        key = obj.data.shape_keys.key_blocks.get(name) or obj.shape_key_add(name=name, from_mix=False)
        key.data.foreach_set("co", (local + out @ inv.T).astype(np.float32).ravel())
        key.value = 0.0  # new keys must start neutral
        made.append(name)
    obj[FACE_KEYS_PROP] = json.dumps(made)
    return made


# --------------------------------------------------------------------------- materials

def image_material(name, image_path, roughness=0.8, metallic=0.0, tint=None, normal_strength=0.0, sheen=0.0, specular=0.5):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    if hasattr(mat, "use_nodes") and not mat.use_nodes:
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(image_path), check_existing=True)
    tex.location = (-500, 0)
    bsdf.location = (-150, 0)
    if tint:
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        mix.inputs[7].default_value = (*tint, 1.0)
        nt.links.new(tex.outputs["Color"], mix.inputs[6])
        nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    else:
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular
    if sheen and "Sheen Weight" in bsdf.inputs:
        bsdf.inputs["Sheen Weight"].default_value = sheen
    if normal_strength:
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = normal_strength
        bump.inputs["Distance"].default_value = 0.002
        nt.links.new(tex.outputs["Color"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def flat_material(name, rgb, roughness=0.6, metallic=0.0):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    if hasattr(mat, "use_nodes") and not mat.use_nodes:
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
        bsdf.inputs["Roughness"].default_value = roughness
        bsdf.inputs["Metallic"].default_value = metallic
    mat.diffuse_color = (*rgb, 1.0)
    return mat


# --------------------------------------------------------------------------- sweeps

def frame_along(path, up_hint=(0, 0, 1)):
    """Tangents and a rotation-minimising normal frame along a polyline (N x 3)."""
    t = np.gradient(path, axis=0)
    t /= np.linalg.norm(t, axis=1, keepdims=True) + 1e-12
    n0 = np.cross(t[0], up_hint)
    if np.linalg.norm(n0) < 1e-6:
        n0 = np.cross(t[0], (1, 0, 0))
    n0 /= np.linalg.norm(n0)
    normals = [n0]
    for i in range(1, len(path)):
        n = normals[-1] - t[i] * np.dot(normals[-1], t[i])
        n /= np.linalg.norm(n) + 1e-12
        normals.append(n)
    normals = np.array(normals)
    binormals = np.cross(t, normals)
    return t, normals, binormals


def sweep(path, radius_a, radius_b, segments=12, twist=None, up_hint=(0, 0, 1), cap=True):
    """Elliptical tube along a path. radius_a/b: arrays per path point. Returns verts, faces, uvs."""
    t, n, b = frame_along(np.asarray(path, np.float64), up_hint)
    verts, uvs = [], []
    length = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    for i, p in enumerate(path):
        rot = twist[i] if twist is not None else 0.0
        for s in range(segments):
            a = 2 * math.pi * s / segments + rot
            verts.append(p + n[i] * math.cos(a) * radius_a[i] + b[i] * math.sin(a) * radius_b[i])
            uvs.append((s / segments, length[i]))
    faces = []
    for i in range(len(path) - 1):
        for s in range(segments):
            a0, a1 = i * segments + s, i * segments + (s + 1) % segments
            b0, b1 = a0 + segments, a1 + segments
            faces.append([a0, a1, b1, b0])
    if cap:
        faces.append(list(range(segments))[::-1])
        last = (len(path) - 1) * segments
        faces.append(list(range(last, last + segments)))
    return np.array(verts), faces, np.array(uvs)


def ribbon(path, widths, side_vectors, thickness=0.0):
    """Flat strip along a path; side_vectors give the across direction per point. u across, v along."""
    verts, uvs = [], []
    length = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    for i, p in enumerate(path):
        s = side_vectors[i] / (np.linalg.norm(side_vectors[i]) + 1e-12)
        verts.append(p - s * widths[i] / 2)
        verts.append(p + s * widths[i] / 2)
        uvs += [(0.0, length[i]), (1.0, length[i])]
    faces = [[2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2] for i in range(len(path) - 1)]
    return np.array(verts), faces, np.array(uvs)
