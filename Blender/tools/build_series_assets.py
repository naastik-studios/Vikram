"""Build the reusable series title assets and export them for Unity.

Parts (run each with the matching source file):

  brand    (factory startup) 3D Naastik emblem from Production/Series/Brand/naastik_logo_vector.json and
           extruded Devanagari titles from Unity/Assets/Series/Text/*.outline.json
  carry    (Blender/Characters/Betal/Betal_Hero.blend) static Vikram-carries-Betal pose
  smashan  (Blender/Sets/SET_Smashan.blend) banyan, cloth, chabutra and cremation ground, with a
           leaf-card canopy, extra aerial roots and a displaced ground replacing the blockout pieces
  props    (factory startup) lantern and the SCIENCE / REASON / HUMANITY / LOGIC book stack for the credits

  blender --background --factory-startup --python-exit-code 1 --python Blender/tools/build_series_assets.py -- --part brand
  blender --background Blender/Characters/Betal/Betal_Hero.blend --python-exit-code 1 --python Blender/tools/build_series_assets.py -- --part carry
  blender --background Blender/Sets/SET_Smashan.blend --python-exit-code 1 --python Blender/tools/build_series_assets.py -- --part smashan
  blender --background --factory-startup --python-exit-code 1 --python Blender/tools/build_series_assets.py -- --part props

All meshes are built facing -Y (Blender front view) and exported with the project's Unity FBX axes.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector, noise

ROOT = Path(__file__).resolve().parents[2]
UNITY = ROOT / "Unity" / "Assets" / "Series"
BRAND_JSON = ROOT / "Production" / "Series" / "Brand" / "naastik_logo_vector.json"
TEXT = UNITY / "Text"


# ---------------------------------------------------------------- helpers

def clear_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def material(name, color, roughness=0.5, metallic=0.0, emission=None):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1.0)
    mat.roughness = roughness
    mat.metallic = metallic
    return mat


def link(obj, collection=None):
    (collection or bpy.context.scene.collection).objects.link(obj)
    return obj


def extrude_loops(name, loops, depth, bevel=0.0, bevel_segments=2, mat=None):
    """Fill closed 2D loops (holes by nesting) and extrude; result faces -Y, spans y in [-d/2, d/2]."""
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "2D"
    curve.fill_mode = "BOTH"
    curve.extrude = max(depth / 2 - bevel, 0.0)
    curve.bevel_depth = bevel
    curve.bevel_resolution = bevel_segments
    curve.resolution_u = 1
    for loop in loops:
        spline = curve.splines.new("POLY")
        spline.points.add(len(loop) - 1)
        for point, (x, y) in zip(spline.points, loop):
            point.co = (x, y, 0.0, 1.0)
        spline.use_cyclic_u = True
    obj = link(bpy.data.objects.new(name + "_curve", curve))
    depsgraph = bpy.context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph))
    bpy.data.objects.remove(obj, do_unlink=True)
    mesh.name = name
    mesh.transform(Matrix.Rotation(math.radians(90), 4, "X"))  # +Z face -> -Y
    out = link(bpy.data.objects.new(name, mesh))
    if mat:
        out.data.materials.append(mat)
    return out


def circle(r, n=192, cx=0.0, cy=0.0, clockwise=False):
    pts = [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]
    return pts[::-1] if clockwise else pts


def rounded_rect(center, length, width, angle_deg, corner, steps=8):
    a = math.radians(angle_deg)
    u = Vector((math.cos(a), math.sin(a)))
    v = Vector((-u.y, u.x))
    c = Vector(center)
    hl, hw = length / 2, width / 2
    pts = []
    for sx, sy, start in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        corner_c = c + u * sx * (hl - corner) + v * sy * (hw - corner)
        for i in range(steps + 1):
            t = math.radians(start + 90 * i / steps)
            p = corner_c + u * math.cos(t) * corner + v * math.sin(t) * corner
            pts.append((p.x, p.y))
    return pts


def smart_uv(obj, island_margin=0.02):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=island_margin, scale_to_bounds=False)
    bpy.ops.object.mode_set(mode="OBJECT")


def export(objects, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    result = bpy.ops.export_scene.fbx(
        filepath=str(path), use_selection=True, object_types={"MESH", "EMPTY"},
        use_mesh_modifiers=True, mesh_smooth_type="FACE", add_leaf_bones=False,
        axis_forward="-Z", axis_up="Y", apply_scale_options="FBX_SCALE_UNITS",
        bake_space_transform=True, bake_anim=False, use_tspace=True)
    if result != {"FINISHED"} or not path.is_file():
        raise RuntimeError(f"FBX export failed: {path}")
    print(f"SERIES FBX {path.relative_to(ROOT)}: {len(objects)} objects, {path.stat().st_size:,} bytes", flush=True)


# ---------------------------------------------------------------- brand

def build_brand():
    clear_scene()
    data = json.loads(BRAND_JSON.read_text(encoding="utf-8"))
    red = material("M_Emblem_Red", (0.62, 0.008, 0.012), roughness=0.38)
    bar_red = material("M_Emblem_BarRed", (0.45, 0.005, 0.008), roughness=0.42)
    white = material("M_Emblem_White", (0.86, 0.86, 0.84), roughness=0.3)
    black = material("M_Emblem_Black", (0.012, 0.012, 0.014), roughness=0.25)

    o, w = data["outer_ring"], data["white_ring"]
    parts = []
    plate = extrude_loops("Emblem_Backplate", [circle(1.0, 256)], 0.05, 0.012, 3, black)
    plate.location.y = 0.07
    parts.append(plate)
    ring = extrude_loops("Emblem_OuterRing", [circle(1.0, 256), circle(o["inner"], 256, clockwise=True)], 0.12, 0.012, 3, red)
    parts.append(ring)
    ring2 = extrude_loops("Emblem_WhiteRing", [circle(w["outer"], 256), circle(w["inner"], 256, clockwise=True)], 0.06, 0.003, 2, white)
    parts.append(ring2)
    b = data["bar"]
    bar = extrude_loops("Emblem_Bar", [rounded_rect(b["center"], b["length"], b["width"], b["angle_deg"], b["corner"])], 0.08, 0.01, 3, bar_red)
    bar.location.y = -0.02
    parts.append(bar)
    glyph = extrude_loops("Emblem_Glyph", [[tuple(p) for p in data["glyph"]["outline"]]], 0.16, 0.012, 3, white)
    glyph.location.y = -0.06
    parts.append(glyph)
    d = data["dot"]
    dot = extrude_loops("Emblem_Dot", [circle(d["radius"], 96, *d["center"])], 0.12, d["radius"] * 0.45, 4, red)
    dot.location.y = -0.11
    parts.append(dot)
    for p in parts:
        for poly in p.data.polygons:
            poly.use_smooth = True
        p.data.set_sharp_from_angle(angle=math.radians(40))
    export(parts, UNITY / "Brand" / "Models" / "Naastik_Emblem3D.fbx")

    clear_scene()
    title_parts = []
    stone = material("M_Title_Stone", (0.55, 0.5, 0.44), roughness=0.8)
    for item, depth, bevel in (("Title_VikramBetal", 0.20, 0.018), ("Title_TarkPachisi", 0.12, 0.010)):
        source = TEXT / f"{item}.outline.json"
        if not source.is_file():
            print(f"SKIP {item}: render text first ({source})")
            continue
        loops = json.loads(source.read_text(encoding="utf-8"))["loops"]
        obj = extrude_loops(item, loops, depth, bevel, 2, stone)
        # Centre horizontally, put the baseline region at z = 0 (ink bottom).
        xs = [v.co.x for v in obj.data.vertices]
        zs = [v.co.z for v in obj.data.vertices]
        obj.data.transform(Matrix.Translation((-(min(xs) + max(xs)) / 2, 0, -min(zs))))
        for poly in obj.data.polygons:
            poly.use_smooth = True
        obj.data.set_sharp_from_angle(angle=math.radians(35))
        smart_uv(obj)
        title_parts.append(obj)
    if title_parts:
        export(title_parts, UNITY / "Intro" / "Models" / "Series_Title3D.fbx")


# ---------------------------------------------------------------- carry pose

def build_carry():
    scene = next(s for s in bpy.data.scenes if "Vikram" in s.name and "back" in s.name)
    bpy.context.window.scene = scene
    depsgraph = bpy.context.evaluated_depsgraph_get()
    groups = {"Carry_Vikram": [], "Carry_Betal": [], "Carry_Props": []}
    for obj in scene.objects:
        if obj.type != "MESH" or obj.hide_render or obj.name.startswith("Ground"):
            continue
        name = obj.name.lower()
        key = "Carry_Vikram" if name.startswith("vikram") else ("Carry_Betal" if ("betal" in name or "shyam" in name) else "Carry_Props")
        groups[key].append(obj)
    target = bpy.data.scenes.new("Series export")
    bpy.context.window.scene = target
    exported = []
    lowest = None
    for name, objs in groups.items():
        if not objs:
            continue
        bm = bmesh.new()
        mats = []
        for obj in objs:
            evaluated = obj.evaluated_get(depsgraph)
            mesh = bpy.data.meshes.new_from_object(evaluated, depsgraph=depsgraph)
            mesh.transform(obj.matrix_world)
            remap = []
            for slot in mesh.materials:
                if slot not in mats:
                    mats.append(slot)
                remap.append(mats.index(slot))
            for poly in mesh.polygons:
                poly.material_index = remap[poly.material_index] if remap else 0
            temp = bmesh.new()
            temp.from_mesh(mesh)
            tmp_mesh = bpy.data.meshes.new("tmp")
            temp.to_mesh(tmp_mesh)
            bm.from_mesh(tmp_mesh)
            temp.free()
            bpy.data.meshes.remove(tmp_mesh)
            bpy.data.meshes.remove(mesh)
        joined = bpy.data.meshes.new(name)
        bm.to_mesh(joined)
        bm.free()
        for m in mats:
            joined.materials.append(m)
        obj = link(bpy.data.objects.new(name, joined), target.collection)
        exported.append(obj)
        zmin = min(v.co.z for v in joined.vertices)
        lowest = zmin if lowest is None else min(lowest, zmin)
    # Ground the pair at the origin, keep the facing of the review camera in metadata.
    bounds = [v.co for o in exported for v in o.data.vertices]
    mid = Vector(((min(p.x for p in bounds) + max(p.x for p in bounds)) / 2,
                  (min(p.y for p in bounds) + max(p.y for p in bounds)) / 2, lowest))
    for obj in exported:
        obj.data.transform(Matrix.Translation(-mid))
    cam = scene.camera
    meta = {"camera_from_pair": list(cam.matrix_world.translation - mid) if cam else None,
            "objects": {o.name: len(o.data.vertices) for o in exported}}
    out = UNITY / "Intro" / "Models"
    export(exported, out / "Intro_VikramBetal_Carry.fbx")
    (out / "Intro_VikramBetal_Carry.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- smashan

def leaf_atlas(path: Path, size=1024, seed=7):
    """Four banyan leaf-cluster variants (2x2) with alpha, drawn procedurally."""
    import numpy as np
    from PIL import Image, ImageDraw
    rng = random.Random(seed)
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    cell = size // 2
    for cell_index in range(4):
        ox, oy = (cell_index % 2) * cell, (cell_index // 2) * cell
        layer = Image.new("RGBA", (cell * 2, cell * 2), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        for _ in range(46):
            cx = rng.gauss(cell, cell * 0.36)
            cy = rng.gauss(cell, cell * 0.36)
            if abs(cx - cell) > cell * 0.82 or abs(cy - cell) > cell * 0.82:
                continue
            length = rng.uniform(0.16, 0.26) * cell * 2 * 0.5
            width = length * rng.uniform(0.5, 0.62)
            ang = rng.uniform(0, 2 * math.pi)
            shade = rng.uniform(0.55, 1.0)
            base = (int(34 * shade), int(58 * shade), int(26 * shade), 255)
            pts = []
            for i in range(40):
                t = 2 * math.pi * i / 40
                # Ovate leaf with a pointed tip (banyan leaves are broad and leathery).
                x = math.cos(t) * length
                y = math.sin(t) * width * (1 - 0.25 * math.cos(t)) * (1 - 0.35 * max(0, math.cos(t)) ** 6)
                pts.append((cx + x * math.cos(ang) - y * math.sin(ang), cy + x * math.sin(ang) + y * math.cos(ang)))
            draw.polygon(pts, fill=base)
            rib = (int(base[0] * 1.5), int(base[1] * 1.35), int(base[2] * 1.2), 255)
            draw.line([(cx - math.cos(ang) * length * 0.9, cy - math.sin(ang) * length * 0.9),
                       (cx + math.cos(ang) * length * 0.9, cy + math.sin(ang) * length * 0.9)], fill=rib, width=3)
        layer = layer.resize((cell, cell), Image.LANCZOS)
        img.alpha_composite(layer, (ox, oy))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)


def build_smashan():
    scene = bpy.context.scene
    keep = []
    skip_prefix = ("Ground | ash earth", "Mark |", "Heels |", "Banyan | crown leaves")
    for obj in scene.objects:
        if obj.type != "MESH" or obj.hide_render or obj.name.startswith(skip_prefix):
            continue
        keep.append(obj)
    rng = random.Random(1912)
    collection = scene.collection

    # Leaf-card canopy distributed over the blockout crown volume.
    crown = scene.objects.get("Banyan | crown leaves")
    samples = []
    if crown:
        mw = crown.matrix_world
        polys = list(crown.data.polygons)
        for _ in range(1500):
            p = rng.choice(polys)
            samples.append((mw @ p.center, (mw.to_3x3() @ p.normal).normalized()))
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    for centre, normal in samples:
        size = rng.uniform(0.9, 1.7)
        pos = centre - normal * rng.uniform(0.0, 0.45)
        # Random card orientation biased to face outwards.
        n = (normal + Vector((rng.uniform(-.7, .7), rng.uniform(-.7, .7), rng.uniform(-.4, .6)))).normalized()
        t = n.cross(Vector((0, 0, 1)))
        if t.length < 1e-3:
            t = Vector((1, 0, 0))
        t.normalize()
        b = n.cross(t).normalized()
        rot = rng.uniform(0, 2 * math.pi)
        t, b = t * math.cos(rot) + b * math.sin(rot), b * math.cos(rot) - t * math.sin(rot)
        corners = [pos + (t * sx + b * sy) * size * 0.5 for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        verts = [bm.verts.new(c) for c in corners]
        face = bm.faces.new(verts)
        cell = rng.randrange(4)
        u0, v0 = (cell % 2) * 0.5, (cell // 2) * 0.5
        for loop, (u, v) in zip(face.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
            loop[uv_layer].uv = (u0 + u * 0.5, v0 + v * 0.5)
    leaves_mesh = bpy.data.meshes.new("Banyan | leaf cards")
    bm.to_mesh(leaves_mesh)
    bm.free()
    leaf_mat = material("Smashan | banyan leaf cards", (0.13, 0.2, 0.09), roughness=0.7)
    leaves_mesh.materials.append(leaf_mat)
    leaves = link(bpy.data.objects.new("Banyan | leaf cards", leaves_mesh), collection)
    keep.append(leaves)
    leaf_atlas(UNITY / "Intro" / "Textures" / "Banyan_LeafCluster_Atlas.png")

    # Extra hanging aerial roots: tapered strands from the crown underside towards the ground.
    root_mat = bpy.data.materials.get("Smashan | banyan aerial roots") or material("Smashan | banyan aerial roots", (0.2, 0.14, 0.1))
    bm = bmesh.new()
    anchors = [c for c, n in samples if n.z < 0.2] or [c for c, _ in samples]
    for _ in range(170):
        top = rng.choice(anchors).copy()
        top.z = max(top.z - rng.uniform(0.2, 0.8), 2.4)
        length = rng.uniform(0.6, 1.0) * top.z
        segments = 9
        radius = rng.uniform(0.008, 0.03)
        sway = Vector((rng.uniform(-.25, .25), rng.uniform(-.25, .25), 0))
        rings = []
        for i in range(segments + 1):
            f = i / segments
            centre = top + Vector((0, 0, -length * f)) + sway * (f * f)
            r = radius * (1 - 0.65 * f)
            ring = []
            for k in range(5):
                a = 2 * math.pi * k / 5
                ring.append(bm.verts.new(centre + Vector((math.cos(a) * r, math.sin(a) * r, 0))))
            rings.append(ring)
        for i in range(segments):
            for k in range(5):
                bm.faces.new((rings[i][k], rings[i][(k + 1) % 5], rings[i + 1][(k + 1) % 5], rings[i + 1][k]))
    roots_mesh = bpy.data.meshes.new("Banyan | hanging aerial roots")
    bm.to_mesh(roots_mesh)
    bm.free()
    roots_mesh.materials.append(root_mat)
    keep.append(link(bpy.data.objects.new("Banyan | hanging aerial roots", roots_mesh), collection))

    # Displaced ground with a gentle mound under the banyan and a worn path.
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=160, y_segments=160, size=40.0)
    for v in bm.verts:
        x, y = v.co.x, v.co.y + 4.0
        v.co.y = y
        h = noise.fractal(Vector((x * 0.08, y * 0.08, 0.3)), 0.6, 2.2, 5) * 0.35
        h += 0.25 * math.exp(-((x - 4.5) ** 2 + (y - 4.5) ** 2) / 30.0)
        path = math.exp(-(x ** 2) / 1.2) if -10 < y < 8 else 0.0
        v.co.z = h * (1 - 0.8 * path) - 0.06 * path - 0.12
    uv = bm.loops.layers.uv.new("UVMap")
    for face in bm.faces:
        for loop in face.loops:
            loop[uv].uv = (loop.vert.co.x / 4.0, loop.vert.co.y / 4.0)
    ground_mesh = bpy.data.meshes.new("Ground | displaced ash earth")
    bm.to_mesh(ground_mesh)
    bm.free()
    ground_mesh.materials.append(bpy.data.materials.get("Smashan | packed ash earth") or material("Smashan | packed ash earth", (0.1, 0.09, 0.08)))
    for poly in ground_mesh.polygons:
        poly.use_smooth = True
    keep.append(link(bpy.data.objects.new("Ground | displaced ash earth", ground_mesh), collection))

    # Bake the cloth's resting shape (frame 1) and export.
    scene.frame_set(1)
    out = UNITY / "Intro" / "Models" / "Intro_Smashan.fbx"
    export(keep, out)
    marks = {o.name: list(o.matrix_world.translation) for o in scene.objects if o.type == "EMPTY"}
    marks.update({o.name: list(o.matrix_world.translation) for o in scene.objects if o.type == "LIGHT"})
    (out.parent / "Intro_Smashan_Marks.json").write_text(json.dumps(marks, indent=1, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------- credits props

def build_props():
    clear_scene()
    parts = []
    leather = [("M_Book_Oxblood", (0.18, 0.03, 0.025)), ("M_Book_Umber", (0.16, 0.09, 0.05)),
               ("M_Book_Indigo", (0.04, 0.05, 0.1)), ("M_Book_Black", (0.03, 0.028, 0.026))]
    paper = material("M_Book_Pages", (0.62, 0.55, 0.42), roughness=0.9)
    titles = ["SCIENCE", "REASON", "HUMANITY", "LOGIC"]
    z = 0.0
    rng = random.Random(3)
    books = []
    for i, title in enumerate(reversed(titles)):
        w, d, h = rng.uniform(0.30, 0.34), rng.uniform(0.22, 0.25), rng.uniform(0.055, 0.075)
        name = f"Book_{title.title()}"
        mat_cover = material(*leather[i % len(leather)], roughness=0.55)
        bm = bmesh.new()
        # Cover block, slightly larger than the page block, with a rounded spine side facing -Y.
        cover = bmesh.ops.create_cube(bm, size=1.0)["verts"]
        bmesh.ops.scale(bm, vec=(w, d, h), verts=cover)
        bmesh.ops.bevel(bm, geom=[e for e in bm.edges], offset=0.006, segments=2, affect="EDGES")
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(mat_cover)
        obj = link(bpy.data.objects.new(name, mesh))
        obj.location = (rng.uniform(-0.02, 0.02), rng.uniform(-0.01, 0.01), z + h / 2)
        obj.rotation_euler.z = rng.uniform(-0.12, 0.12)
        # Page block visible on the back and sides.
        pbm = bmesh.new()
        pv = bmesh.ops.create_cube(pbm, size=1.0)["verts"]
        bmesh.ops.scale(pbm, vec=(w - 0.018, d - 0.012, h - 0.012), verts=pv)
        bmesh.ops.translate(pbm, vec=(0, 0.008, 0), verts=pv)
        pmesh = bpy.data.meshes.new(name + "_Pages")
        pbm.to_mesh(pmesh)
        pbm.free()
        pmesh.materials.append(paper)
        pages = link(bpy.data.objects.new(name + "_Pages", pmesh))
        pages.parent = obj
        parts += [obj, pages]
        books.append({"object": name, "title": title, "center": list(obj.location), "yaw_deg": math.degrees(obj.rotation_euler.z),
                      "size": [w, d, h]})
        z += h

    # Lantern: base, fuel tank, glass chimney, wire cage, top cap, bail handle and wick.
    brass = material("M_Lantern_Iron", (0.06, 0.05, 0.045), roughness=0.45, metallic=0.9)
    glass = material("M_Lantern_Glass", (0.8, 0.75, 0.65), roughness=0.05)
    wick = material("M_Lantern_Flame", (1.0, 0.55, 0.15))
    lantern_parts = []

    def lathe(name, profile, mat, segments=48):
        bm = bmesh.new()
        rings = []
        for r, zz in profile:
            ring = [bm.verts.new((math.cos(2 * math.pi * k / segments) * r, math.sin(2 * math.pi * k / segments) * r, zz))
                    for k in range(segments)]
            rings.append(ring)
        for a, b in zip(rings[:-1], rings[1:]):
            for k in range(segments):
                bm.faces.new((a[k], a[(k + 1) % segments], b[(k + 1) % segments], b[k]))
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        bm.free()
        for poly in mesh.polygons:
            poly.use_smooth = True
        mesh.materials.append(mat)
        obj = link(bpy.data.objects.new(name, mesh))
        lantern_parts.append(obj)
        return obj

    lathe("Lantern_Base", [(0.001, 0), (0.085, 0), (0.09, 0.01), (0.088, 0.05), (0.07, 0.07), (0.06, 0.075)], brass)
    lathe("Lantern_Glass", [(0.045, 0.075), (0.07, 0.12), (0.078, 0.17), (0.07, 0.22), (0.05, 0.255), (0.04, 0.26)], glass)
    lathe("Lantern_Cap", [(0.04, 0.26), (0.075, 0.27), (0.07, 0.285), (0.03, 0.31), (0.012, 0.33), (0.001, 0.335)], brass)
    lathe("Lantern_Flame", [(0.001, 0.12), (0.012, 0.135), (0.01, 0.16), (0.004, 0.18), (0.0005, 0.19)], wick, 16)
    # Cage wires.
    bm = bmesh.new()
    for k in range(6):
        a = 2 * math.pi * k / 6
        pts = [Vector((math.cos(a) * r, math.sin(a) * r, zz)) for r, zz in ((0.075, 0.07), (0.09, 0.17), (0.075, 0.27))]
        for p0, p1 in zip(pts[:-1], pts[1:]):
            geom = bmesh.ops.create_cone(bm, cap_ends=True, segments=6, radius1=0.003, radius2=0.003, depth=(p1 - p0).length)
            direction = (p1 - p0).normalized()
            rot = direction.to_track_quat("Z", "Y").to_matrix().to_4x4()
            bmesh.ops.transform(bm, matrix=Matrix.Translation((p0 + p1) / 2) @ rot, verts=geom["verts"])
    for zz, r in ((0.17, 0.09), (0.12, 0.083), (0.22, 0.083)):
        geom = bmesh.ops.create_circle(bm, cap_ends=False, segments=48, radius=r)
        bmesh.ops.translate(bm, vec=(0, 0, zz), verts=geom["verts"])
    mesh = bpy.data.meshes.new("Lantern_Cage")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(brass)
    cage = link(bpy.data.objects.new("Lantern_Cage", mesh))
    lantern_parts.append(cage)
    # Bail handle (half torus).
    bm = bmesh.new()
    seg = 32
    for k in range(seg + 1):
        a = math.pi * k / seg
        c = Vector((math.cos(a) * 0.085, 0, 0.30 + math.sin(a) * 0.09))
        geom = bmesh.ops.create_uvsphere(bm, u_segments=8, v_segments=4, radius=0.004)
        bmesh.ops.translate(bm, vec=c, verts=geom["verts"])
    mesh = bpy.data.meshes.new("Lantern_Handle")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(brass)
    lantern_parts.append(link(bpy.data.objects.new("Lantern_Handle", mesh)))
    for obj in lantern_parts:
        obj.location = (0.03, -0.02, z)
    parts += lantern_parts

    for obj in parts:
        if obj.type == "MESH" and not obj.name.startswith("Lantern_Flame"):
            smart_uv(obj, 0.01)
    out = UNITY / "Credits" / "Models" / "Credits_BooksLantern.fbx"
    export(parts, out)
    meta = {"units": "Blender metres, Z up, spines face -Y", "books": books, "lantern_base": [0.03, -0.02, z],
            "flame_height": 0.155}
    (out.parent / "Credits_BooksLantern.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--part", choices=["brand", "carry", "smashan", "props"], required=True)
    args = parser.parse_args(argv)
    {"brand": build_brand, "carry": build_carry, "smashan": build_smashan, "props": build_props}[args.part]()


if __name__ == "__main__":
    main()
