"""Garment and groom geometry for the MPFB cast, measured from each shaped body.

Every recipe works in world space on the rest body (`cast_character.Body`) and its landmarks, so the
same recipe refits when the body or the targets change. Pieces come back as Blender objects tagged
with a role (`garment` or `groom`); `cast_character.finish_dress` gives them the rig weights and,
for pieces on the face, the face shapes and visemes.

Shared by build_vikram_mpfb.py, build_betal_mpfb.py and build_gopal_mpfb.py.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cast_mpfb as cast  # noqa: E402

ROLE = cast.ROLE


def tag(obj, role="garment"):
    obj[ROLE] = role
    return obj


def solidify(obj, thickness, offset=None):
    mod = obj.modifiers.new("Thickness", "SOLIDIFY")
    mod.thickness = thickness
    if offset is not None:
        mod.offset = offset
    return obj


# --------------------------------------------------------------------------- mesh topology helpers

def mesh_edges(polys):
    edges = set()
    for p in polys:
        for a, b in zip(p, p[1:] + p[:1]):
            edges.add((min(a, b), max(a, b)))
    return np.array(sorted(edges), np.int64)


def diffuse(values, edges, iterations, keep=0.5):
    """Smooth a per-vertex scalar over the mesh graph (each step mixes in the neighbour mean)."""
    v = np.asarray(values, np.float64).copy()
    n = len(v)
    degree = np.bincount(edges.ravel(), minlength=n).astype(np.float64)
    for _ in range(iterations):
        acc = np.zeros(n)
        np.add.at(acc, edges[:, 0], v[edges[:, 1]])
        np.add.at(acc, edges[:, 1], v[edges[:, 0]])
        mean = np.where(degree > 0, acc / np.maximum(degree, 1), v)
        v = keep * v + (1 - keep) * mean
    return v


def erode(mask, polys, rings):
    """Shrink a vertex selection by whole face rings (any face touching the outside drops its vertices)."""
    out = np.asarray(mask, bool).copy()
    for _ in range(rings):
        drop = np.zeros_like(out)
        for p in polys:
            if not all(out[i] for i in p):
                for i in p:
                    drop[i] = True
        out &= ~drop
    return out


def boundary_loops(obj):
    """World-space boundary loops of a mesh object (neck, cuffs and hems of a shell garment)."""
    mesh = obj.data
    mw = obj.matrix_world
    edges = {}
    for poly in mesh.polygons:
        vs = list(poly.vertices)
        for a, b in zip(vs, vs[1:] + vs[:1]):
            key = (min(a, b), max(a, b))
            edges[key] = edges.get(key, 0) + 1
    adj = {}
    for (a, b), count in edges.items():
        if count == 1:
            adj.setdefault(a, []).append(b)
            adj.setdefault(b, []).append(a)
    seen, loops = set(), []
    for start in adj:
        if start in seen:
            continue
        loop, cur, prev = [start], start, None
        seen.add(start)
        while True:
            nxt = [n for n in adj[cur] if n != prev and n not in seen]
            if not nxt:
                break
            prev, cur = cur, nxt[0]
            seen.add(cur)
            loop.append(cur)
        if len(loop) > 4:
            loops.append(np.array([mw @ mesh.vertices[i].co for i in loop]))
    return loops


def smooth_loop(loop, iterations=25):
    out = np.asarray(loop, np.float64).copy()
    for _ in range(iterations):
        out = (np.roll(out, 1, 0) + 2 * out + np.roll(out, -1, 0)) / 4
    return out


# --------------------------------------------------------------------------- ray casting

def surface_point(bvhs, origin, direction, offset):
    best = None
    for bvh in bvhs:
        hit = bvh.ray_cast(Vector(origin), Vector(direction))
        if hit[0] is not None and (best is None or hit[3] < best[3]):
            best = hit
    if best is None:
        return None, None
    loc, normal = np.array(best[0]), np.array(best[1])
    if np.dot(normal, direction) > 0:
        normal = -normal
    return loc + normal * offset, normal


def object_bvh(obj):
    deps = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(deps)
    mesh = ev.to_mesh()
    mw = obj.matrix_world
    verts = [mw @ v.co for v in mesh.vertices]
    polys = [tuple(p.vertices) for p in mesh.polygons]
    ev.to_mesh_clear()
    return BVHTree.FromPolygons(verts, polys)


def nearest_on(bvhs, p, offset=0.0):
    best = None
    for bvh in bvhs:
        loc, nrm, _, dist = bvh.find_nearest(Vector(p))
        if loc is not None and (best is None or dist < best[2]):
            best = (np.array(loc), np.array(nrm), dist)
    if best is None:
        return np.asarray(p, np.float64), np.array([0, 0, 1.0])
    loc, nrm, _ = best
    return loc + nrm * offset, nrm


# --------------------------------------------------------------------------- body rings

def ring_profile(B, z, sectors, centre, parts_mask):
    """Max radius of the body per angular sector in a thin slab at height z."""
    w = B.world
    slab = parts_mask & (np.abs(w[:, 2] - z) < 0.018)
    r = np.zeros(sectors)
    if slab.any():
        d = w[slab][:, :2] - centre
        ang = (np.arctan2(d[:, 1], d[:, 0]) % (2 * np.pi)) / (2 * np.pi) * sectors
        rad = np.linalg.norm(d, axis=1)
        for s, rr in zip(ang.astype(int) % sectors, rad):
            r[s] = max(r[s], rr)
        for _ in range(sectors):  # fill empty sectors from neighbours
            empty = r == 0
            if not empty.any():
                break
            r[empty] = np.maximum(np.roll(r, 1), np.roll(r, -1))[empty]
    return r


def waist_ring(B, z, extra, sectors=96, bones=("Hips", "Spine", "Spine1"), smooth=0):
    """Closed path around the trunk at height z, `extra` outside the skin (belts, waist wraps)."""
    centre = B.bone("Hips")[:2]
    torso = B.visible & (B.weights(*bones) > 0.3)
    r = ring_profile(B, z, sectors, centre, torso) + extra
    if smooth:
        r = smooth_loop(r[:, None], smooth)[:, 0]
    ang = np.arange(sectors) / sectors * 2 * np.pi
    return np.stack([centre[0] + np.cos(ang) * r, centre[1] + np.sin(ang) * r, np.full(sectors, z)], 1)


# --------------------------------------------------------------------------- cloth pieces

def skirt(B, L, name, hem_z, hem_radius, folds, amp, phase, clearance, material, rng, top_z=None, rows=34):
    """Gathered skirt from the waist to hem_z: follows the body, flares to hem_radius, folds near the hem."""
    centre = L["hips"][:2]
    top_z = L["waist_z"] if top_z is None else top_z
    sectors = 128
    torso_legs = B.visible & (B.weights("Hips", "Spine", "Spine1", "LeftUpLeg", "RightUpLeg", "LeftLeg", "RightLeg") > 0.3)
    ang = np.arange(sectors) / sectors * 2 * np.pi
    verts, uvs = [], []
    r_top = ring_profile(B, top_z, sectors, centre, torso_legs) + 0.014
    noise_phase = rng.uniform(0, 2 * np.pi, 3)
    for k in range(rows + 1):
        t = k / rows
        dip = 0.035 * np.sin(ang + noise_phase[0]) + 0.02 * np.sin(2 * ang + noise_phase[1])
        z_row = top_z + (hem_z + dip * t - top_z) * t
        body_r = ring_profile(B, float(np.mean(z_row)), sectors, centre, torso_legs)
        flare = r_top.mean() + (hem_radius - r_top.mean()) * (t ** 1.15)
        base = np.maximum(body_r + clearance * (0.4 + t), flare)
        base = r_top * (1 - min(t * 4, 1)) + base * min(t * 4, 1)
        fold = amp * (t ** 1.25) * (0.65 * np.sin(folds * ang + phase + noise_phase[2] * t)
                                     + 0.35 * np.sin(2.31 * folds * ang + phase * 1.7))
        rad = base + fold
        for s in range(sectors):
            verts.append((centre[0] + math.cos(ang[s]) * rad[s], centre[1] + math.sin(ang[s]) * rad[s], z_row[s]))
            uvs.append((ang[s] * hem_radius / 0.22, z_row[s] / 0.22))
    faces = []
    for k in range(rows):
        for s in range(sectors):
            a, b = k * sectors + s, k * sectors + (s + 1) % sectors
            faces.append([a, b, b + sectors, a + sectors])
    obj = cast.mesh_object(name, np.array(verts), faces, B.coll, np.array(uvs), material)
    solidify(obj, 0.004, 1.0)
    tag(obj)
    obj["skirt_top_z"] = top_z
    obj["skirt_hem_z"] = hem_z
    hem = [verts[rows * sectors + s] for s in range(sectors)] + [verts[rows * sectors]]
    return obj, np.array(hem)


def skirt_weights(top_z, hem_z, leg_share=0.62):
    """Hip/thigh blend for skirts so they swing with the legs without splitting between them."""
    def override(p):
        t = float(np.clip((top_z - p[2]) / max(top_z - hem_z, 1e-3), 0, 1))
        side = float(np.clip(p[0] / 0.16, -1, 1))
        legs = leg_share * t
        out = {"mixamorig:Hips": 1 - legs}
        if legs > 0.01:
            out["mixamorig:LeftUpLeg"] = legs * (1 + side) / 2
            out["mixamorig:RightUpLeg"] = legs * (1 - side) / 2
        return {k: v for k, v in out.items() if v > 1e-3}
    return override


def head_only(_p):
    return {"mixamorig:Head": 1.0}


def band_along(name, path, height, outward, material, coll, thickness=0.004, closed=False, axis=(0, 0, 1), shift=0.0):
    """Band (hem, collar or cuff trim) along a path, `height` wide along `axis`, pushed `outward`
    perpendicular to the axis and moved `shift` along it."""
    path = np.asarray(path, np.float64)
    axis = np.asarray(axis, np.float64) / np.linalg.norm(axis)
    if closed:
        path = np.vstack([path, path[:1]])
    path = path + axis * shift
    t = np.gradient(path, axis=0)
    t /= np.linalg.norm(t, axis=1, keepdims=True) + 1e-12
    side = axis[None, :] - t * (t @ axis)[:, None]
    verts, faces, uvs = cast.ribbon(path, np.full(len(path), height), side)
    centre = path.mean(axis=0)
    out = verts - centre
    out -= np.outer(out @ axis, axis)
    out /= np.linalg.norm(out, axis=1, keepdims=True) + 1e-12
    verts += out * outward
    uvs[:, 1] /= max(height * 4, 1e-3)
    obj = cast.mesh_object(name, verts, faces, coll, uvs, material)
    solidify(obj, thickness)
    return tag(obj)


def neckline_band(B, loop, name, material, width=0.024, lift=0.006, smooth=25):
    """Bound neckline lying on the shoulders along a garment's neck opening."""
    closed = smooth_loop(loop, smooth)
    closed = np.vstack([closed, closed[:1]])
    t = np.gradient(closed, axis=0)
    nrm = np.array([nearest_on([B.bvh], q)[1] for q in closed])
    side = np.cross(t, nrm)
    verts, faces, uvs = cast.ribbon(closed + nrm * lift, np.full(len(closed), width), side)
    uvs[:, 1] /= 0.1
    band = cast.mesh_object(name, verts, faces, B.coll, uvs, material)
    solidify(band, 0.003)
    return tag(band)


def limb_cuff(B, L, loop, name, material, side, width=0.05, outward=0.004, shift=0.024, arm=True, smooth=0):
    """Cuff band around a sleeve or trouser opening, laid along the limb."""
    if smooth:
        loop = smooth_loop(loop, smooth)
    if arm:
        axis = L[side + "ForeArm"] - L[side + "Hand"]
    else:
        axis = L[side + "Leg"] - L[side + "Foot"]
    return band_along(name, loop, width, outward, material, B.coll, closed=True, axis=axis, shift=shift)


def front_trim(B, name, bvhs, x0, x1, z0, z1, width, material, power=1.2, n=40, lift=0.0025, thickness=0.003):
    """Trim strip laid on the front of a garment from (x0, z0) to (x1, z1): wrap edges, plackets."""
    pts = []
    for i in range(n + 1):
        t = i / n
        p, _ = surface_point(bvhs, (x0 + (x1 - x0) * t ** power, -1.0, z0 + (z1 - z0) * t), (0, 1, 0), lift)
        if p is not None:
            pts.append(p)
    pts = np.array(pts)
    t = np.gradient(pts, axis=0)
    side = np.cross(t, np.tile([0, -1.0, 0], (len(pts), 1)))
    verts, faces, uvs = cast.ribbon(pts, np.full(len(pts), width), side)
    uvs[:, 1] /= width * 4
    obj = cast.mesh_object(name, verts, faces, B.coll, uvs, material)
    solidify(obj, thickness)
    return tag(obj), pts


def toggle(name, p, material, coll, length=0.022, radius=0.0034):
    """Wooden or cord toggle button lying across a placket."""
    s = np.linspace(-1, 1, 9)
    path = np.stack([p[0] + s * length / 2, np.full_like(s, p[1] - radius * 0.6), np.full_like(s, p[2])], 1)
    r = radius * np.clip(np.cos(s * np.pi / 2) ** 0.4, 0.35, 1)
    v, f, u = cast.sweep(path, r, r, 8)
    return tag(cast.mesh_object(name, v, f, coll, u, material))


def tie(name, p, material, coll, knot=0.008, lengths=(0.085, 0.07)):
    """Cloth tie: a small knot with two hanging cords."""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=10, v_segments=6, radius=knot)
    for v in bm.verts:
        v.co += Vector(p)
    for k, (dx, length) in enumerate(((-0.008, lengths[0]), (0.007, lengths[1]))):
        path = np.array([p + np.array([dx * s, -0.004 - 0.004 * s, -length * s + 0.01 * math.sin(s * 3) * k]) for s in np.linspace(0, 1, 9)])
        verts, faces, _ = cast.sweep(path, np.linspace(0.0035, 0.0022, 9), np.linspace(0.0035, 0.0022, 9), 6)
        new = [bm.verts.new(v) for v in verts]
        bm.verts.ensure_lookup_table()
        for f in faces:
            bm.faces.new([new[i] for i in f])
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for poly in mesh.polygons:
        poly.use_smooth = True
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    return tag(obj)


def medallion_mesh(name, centre, facing, radius, material, coll):
    """Solid metal disc: base plate, raised rim, inner ring of petals and a central boss."""
    bm = bmesh.new()

    def disc(r, z0, z1):
        g = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=48, radius1=r, radius2=r, depth=z1 - z0)
        bmesh.ops.translate(bm, vec=(0, 0, (z0 + z1) / 2), verts=g["verts"])

    disc(radius, 0.0, 0.006)
    g = bmesh.ops.create_cone(bm, cap_ends=True, segments=48, radius1=radius * 1.04, radius2=radius * 0.97, depth=0.004)
    bmesh.ops.translate(bm, vec=(0, 0, 0.007), verts=g["verts"])
    disc(radius * 0.82, 0.006, 0.008)
    disc(radius * 0.3, 0.008, 0.015)
    k_ = radius / 0.044
    for count, ring, long_, wide, high in ((8, 0.50, 0.24, 0.13, 0.30), (32, 0.90, 0.045, 0.045, 0.08)):  # petals, beaded rim
        for p in range(count):
            a = p / count * 2 * math.pi
            g = bmesh.ops.create_uvsphere(bm, u_segments=10, v_segments=6, radius=radius)
            bmesh.ops.scale(bm, vec=(long_, wide, high * 0.3), verts=g["verts"])
            bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(a, 3, "Z"), verts=g["verts"])
            bmesh.ops.translate(bm, vec=(math.cos(a) * radius * ring, math.sin(a) * radius * ring, 0.0085), verts=g["verts"])
    bmesh.ops.scale(bm, vec=(1, 1, min(1.0, 0.35 + 0.65 * k_)), verts=bm.verts)  # small ones are thinner too
    rot = Vector((0, 0, 1)).rotation_difference(Vector(facing)).to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=rot, verts=bm.verts)
    bmesh.ops.translate(bm, vec=Vector(centre), verts=bm.verts)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    uv = mesh.uv_layers.new(name="UVMap")
    for loop in mesh.loops:
        co = mesh.vertices[loop.vertex_index].co
        uv.data[loop.index].uv = (co.x * 8, co.z * 8)
    for poly in mesh.polygons:
        poly.use_smooth = True
    mesh.set_sharp_from_angle(angle=math.radians(50))
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    return tag(obj)


def ribbon_grid(path, width, across, cols):
    """Strip along a path with `cols` columns across its width (so it can bend over a curved body).
    Vertices are row-major (cols + 1 per path point); u runs across 0..1, v along the length."""
    path = np.asarray(path, np.float64)
    a = across / (np.linalg.norm(across, axis=1, keepdims=True) + 1e-12)
    length = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    u = np.linspace(0, 1, cols + 1)
    verts = (path[:, None, :] + a[:, None, :] * ((u - 0.5) * width)[None, :, None]).reshape(-1, 3)
    uvs = np.stack(np.broadcast_arrays(u[None, :], length[:, None]), -1).reshape(-1, 2)
    w = cols + 1
    faces = [[i * w + j, i * w + j + 1, (i + 1) * w + j + 1, (i + 1) * w + j]
             for i in range(len(path) - 1) for j in range(cols)]
    return verts, faces, uvs


def conform_to(verts, hanging, surfaces, offset, smooth=3, stride=2):
    """Lay cloth vertices onto the surfaces they cover (nearest point, `offset` outside), so the whole width
    wraps the chest and back. Hanging vertices (below the waist) stay as they are. `stride` is the number of
    vertices per row of the strip, for smoothing along its length."""
    moved = verts.copy()
    for i, p in enumerate(verts):
        if not hanging[i]:
            moved[i] = nearest_on(surfaces, p, offset)[0]
    k = stride
    for _ in range(smooth):  # even out the strip lengthwise, column by column
        moved[k:-k] = (moved[:-2 * k] + 2 * moved[k:-k] + moved[2 * k:]) / 4
    for i, p in enumerate(moved):  # smoothing pulls a curved strip inwards: push it back out
        if not hanging[i]:
            loc, nrm = nearest_on(surfaces, p, 0.0)
            if (p - loc) @ nrm < offset * 0.8:
                moved[i] = loc + nrm * offset
    return moved


def shoulder_cloth(B, L, name, side, surfaces, material, front_end_z, back_end_z, width=0.17, side_x=0.115,
                   offset=0.012, tassels=0, tassel_material=None, flat_below=None, conform=False):
    """Long cloth over one shoulder (side +1 = the character's left, -1 = right), hanging to
    front_end_z in front and back_end_z behind. Raycast onto the clothed body, so it lies on the garments;
    with conform the whole width follows the chest and back instead of only its centre line."""
    shoulder = L["LeftShoulder" if side > 0 else "RightShoulder"]
    top_z = float(shoulder[2] + 0.07)
    pts, normals = [], []
    n_front = 44
    for i in range(n_front + 1):  # front: from the end up to the shoulder
        t = i / n_front
        z = front_end_z + (top_z - 0.06 - front_end_z) * t
        x = side * (side_x + 0.03 * math.sin(t * math.pi) + 0.04 * t ** 3)
        p, nrm = surface_point(surfaces, (x, -1.0, z), (0, 1, 0), offset)
        if p is not None:
            pts.append(p)
            normals.append(nrm)
    front_top = pts[-1]
    for i in range(1, 12):  # over the shoulder
        p, nrm = surface_point(surfaces, (side * (side_x + 0.055), float(np.interp(i, [0, 12], [front_top[1], -front_top[1]])), top_z + 0.5),
                               (0, 0, -1), offset)
        if p is not None:
            pts.append(p)
            normals.append(nrm)
    for i in range(n_front + 1):  # back: shoulder down to the end
        t = i / n_front
        z = top_z - 0.06 + (back_end_z - top_z + 0.06) * t
        x = side * (side_x + 0.04 * (1 - t) ** 3 + 0.02 * math.sin(t * math.pi))
        p, nrm = surface_point(surfaces, (x, 1.0, z), (0, -1, 0), offset)
        if p is not None:
            pts.append(p)
            normals.append(nrm)
    pts = np.array(pts)
    flat_below = L["waist_z"] + 0.03 if flat_below is None else flat_below
    # Below the waist the cloth hangs straight over the fold crests: keep the outermost depth nearby.
    n = len(pts)
    front = np.arange(n) < n // 2
    for i in range(n):
        if pts[i, 2] < flat_below:
            window = slice(max(0, i - 3), min(n, i + 4))
            pts[i, 1] = pts[window, 1].min() if front[i] else pts[window, 1].max()
    smooth = pts.copy()
    for _ in range(14):
        smooth[1:-1] = (smooth[:-2] + 2 * smooth[1:-1] + smooth[2:]) / 4
    t = np.gradient(smooth, axis=0)
    t /= np.linalg.norm(t, axis=1, keepdims=True) + 1e-12
    out = smooth.copy()
    out[:, 0] = 0.0
    out[:, 2] = 0.0
    out[:, 1] = np.where(front, -1.0, 1.0)
    out[np.abs(smooth[:, 2] - smooth[:, 2].max()) < 0.03] = [0, 0, 1.0]
    for _ in range(10):
        out[1:-1] = (out[:-2] + 2 * out[1:-1] + out[2:]) / 4
    across = np.cross(t, out)
    if conform:
        cols = 8
        verts, faces, uvs = ribbon_grid(smooth, width, across, cols)
        verts = conform_to(verts, np.repeat(smooth[:, 2] < flat_below, cols + 1), surfaces, offset, stride=cols + 1)
    else:
        verts, faces, uvs = cast.ribbon(smooth, np.full(len(smooth), width), across)
    uvs[:, 1] /= width * 4
    obj = cast.mesh_object(name, verts, faces, B.coll, uvs, material)
    solidify(obj, 0.004)
    pieces = [tag(obj)]
    for end in (0, len(smooth) - 1) if tassels else ():
        for k in range(tassels):
            a = across[end] / (np.linalg.norm(across[end]) + 1e-9)
            root = smooth[end] + a * (k - (tassels - 1) / 2) * 0.034 + np.array([0, 0, -0.004])
            path = np.array([root + np.array([0, 0, -0.07 * s]) for s in np.linspace(0, 1, 7)])
            v, f, u = cast.sweep(path, np.linspace(0.005, 0.009, 7), np.linspace(0.005, 0.009, 7), 8)
            tas = cast.mesh_object(f"{name}_tassel_{end}_{k}", v, f, B.coll, u, tassel_material or material)
            pieces.append(tag(tas))
    return pieces


def leg_axis_centre(L, side, z):
    """Centre of the leg (side 'Left'/'Right') at height z, along hip -> knee -> ankle."""
    hip, knee, ankle = L[side + "UpLeg"], L[side + "Leg"], L[side + "Foot"]
    if z >= knee[2]:
        t = (z - knee[2]) / max(hip[2] - knee[2], 1e-6)
        return knee + (hip - knee) * min(t, 1.0)
    t = (z - ankle[2]) / max(knee[2] - ankle[2], 1e-6)
    return ankle + (knee - ankle) * max(t, 0.0)


def leg_shell(B, L, name, material, top_z, hem_z, loose, folds=0.009, inner_tight=0.65, clearance=0.004, smooth=6,
              uv_scale=0.2):
    """Loose cloth over the hips and both legs (dhoti, pyjama trousers) from top_z down to per-side hems.

    hem_z: {+1: left hem z, -1: right hem z}. loose(z) -> outward offset (array). Above the knee the side
    facing the other leg stays close (inner_tight) so the two legs do not meet."""
    w = B.world
    z = w[:, 2]
    legs = B.weights("LeftUpLeg", "RightUpLeg", "LeftLeg", "RightLeg")
    trunk = B.weights("Hips", "Spine")
    side = np.where(w[:, 0] >= 0, 1, -1)
    hem = np.where(side > 0, hem_z[1], hem_z[-1])
    select = B.visible & ((legs + trunk) > 0.45) & (z > hem) & (z < top_z)
    offset = np.asarray(loose(z), np.float64)
    knee = float(L["LeftLeg"][2])
    centres = np.array([leg_axis_centre(L, "Left" if s > 0 else "Right", zz) for s, zz in zip(side, z)])
    radial = w[:, :2] - centres[:, :2]
    radial /= np.linalg.norm(radial, axis=1, keepdims=True) + 1e-9
    inner = np.clip(-radial[:, 0] * side, 0, 1)
    thigh = np.clip((z - knee) / 0.1, 0, 1) * (z < L["hips"][2])
    offset = offset * (1 - inner_tight * inner * thigh)
    ang = np.arctan2(radial[:, 1], radial[:, 0])
    below_hip = np.clip((L["hips"][2] - z) / 0.25, 0, 1)
    offset = offset + folds * np.sin(ang * 7 + z * 9) * below_hip * (1 - 0.8 * inner * thigh)
    shell, used = cast.make_shell(name, w, B.normals, B.polys, select, offset, B.coll, B.bvh, smooth=smooth,
                                  clearance=clearance, material=material, uv_scale=uv_scale)
    tag(shell)
    return shell, select


def body_shell(B, name, select, offset, material, smooth=10, clearance=0.007, uv_scale=0.22):
    shell, _ = cast.make_shell(name, B.world, B.normals, B.polys, select, offset, B.coll, B.bvh,
                               smooth=smooth, clearance=clearance, material=material, uv_scale=uv_scale)
    return tag(shell)


def arm_t(L, w, side):
    """Position along the upper arm, 0 at the shoulder joint and 1 at the elbow, per vertex."""
    a, b = L[side + "Arm"], L[side + "ForeArm"]
    d = b - a
    return ((w - a) @ d) / max(float(d @ d), 1e-9)


def stand_collar(B, L, name, material, height=0.042, clearance=0.011, front_gap=0.016, rows=4, flare=0.004, base=-0.012):
    """Stand (band) collar around the neck, open at the front, following the forward lean of the neck.
    It starts `base` from the neck base, so the garment below should reach up under it."""
    w = B.world
    # The neck itself, not the trapezius: two clean cross-sections above its base give an ellipse and the
    # forward lean; the collar is that ellipse, moved along the lean.
    neck = B.visible & (B.weights("Neck") > 0.5) & (np.abs(w[:, 0] - L["neck"][0]) < 0.08)

    def section(z):
        pts = w[neck & (np.abs(w[:, 2] - z) < 0.006)][:, :2]
        if len(pts) < 8:
            raise RuntimeError(f"stand_collar: too few neck vertices at z={z:.3f}")
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        return (lo + hi) / 2, (hi - lo) / 2

    za, zb = L["neck_base_z"] + 0.015, L["neck_base_z"] + 0.04
    (ca, ra), (cb, rb) = section(za), section(zb)
    axes = (ra + rb) / 2
    z0 = L["neck_base_z"] + base
    sectors = 72
    ang = np.arange(sectors + 1) / sectors * 2 * np.pi - np.pi / 2  # start and end at the front (-y)
    verts, uvs = [], []
    for k in range(rows + 1):
        h = k / rows
        z = z0 + height * h
        centre = ca + (cb - ca) * (z - za) / (zb - za)
        ex, ey = axes + clearance + flare * h
        r = np.hypot(ex * np.cos(ang[:-1]), ey * np.sin(ang[:-1]))  # mean radius, for the front gap
        for s, a in enumerate(ang):
            dz = -0.012 * max(0.0, -math.sin(a)) ** 2  # lower at the front
            verts.append((centre[0] + math.cos(a) * ex, centre[1] + math.sin(a) * ey, z + dz))
            uvs.append((s / sectors * 3.0, h * 0.4))
    faces = []
    gap = front_gap / max(float(np.mean(r)), 1e-3) / (2 * np.pi) * sectors
    for k in range(rows):
        for s in range(sectors):
            if s < gap / 2 or s > sectors - gap / 2:
                continue
            a, b = k * (sectors + 1) + s, k * (sectors + 1) + s + 1
            faces.append([a, b, b + sectors + 1, a + sectors + 1])
    used = sorted({i for f in faces for i in f})
    remap = {o: n for n, o in enumerate(used)}
    obj = cast.mesh_object(name, np.array(verts)[used], [[remap[i] for i in f] for f in faces], B.coll,
                           np.array(uvs)[used], material)
    solidify(obj, 0.0035, 1.0)
    return tag(obj)


# --------------------------------------------------------------------------- hair

def hair_region(B, L, nape_drop=0.03, sideburn=0.03, recede=0.0, temple_gap=0.0):
    """Hair-covered skin: scalp, the back of the head down to a nape line, and the temples/sideburns
    in front of the ears. `recede` pulls the front hairline back at the temples."""
    w = B.world
    ears = L["ears"]
    ear_y = float(ears[:, 1].mean())
    ear_top = float(ears[:, 2].max())
    ear_bottom = float(ears[:, 2].min())
    ear_x = float(np.abs(ears[:, 0]).mean())
    z, y = w[:, 2], w[:, 1]
    ax = np.abs(w[:, 0])
    head = B.weights("Head", "Neck") > 0.3
    behind = y > ear_y + 0.012
    nape_line = ear_bottom - nape_drop - 0.012 * np.clip(1 - ax / ear_x, 0, 1)
    back = behind & (z > nape_line) & head
    side = (ax > ear_x - 0.025) & (y < ear_y + 0.014) & (y > ear_y - 0.03 - temple_gap) & (z > ear_bottom + 0.035 - sideburn) & head
    above_ear = (ax > ear_x - 0.03) & (y > ear_y - 0.03) & (y < ear_y + 0.02) & (z > ear_top - 0.004) & head
    scalp = B.group("scalp")
    if recede:
        front_y = float(w[scalp & B.visible][:, 1].min())
        scalp = scalp & ~((y < front_y + recede) & (ax > 0.02))
    hair = (scalp | back | side | above_ear) & B.visible & ~B.group("ears")
    return hair


def subdivide(obj, levels=2):
    """Apply Catmull-Clark subdivision to a fresh mesh object (before it gets rig modifiers)."""
    mod = obj.modifiers.new("Subdivide", "SUBSURF")
    mod.levels = mod.render_levels = levels
    with bpy.context.temp_override(object=obj, active_object=obj, selected_objects=[obj], selected_editable_objects=[obj]):
        bpy.ops.object.modifier_apply(modifier=mod.name)


def hair_shell(B, L, name, region, thickness, material, smooth=6, ramp_iters=5, clearance=0.0012, uv_scale=0.06,
               levels=2):
    """Sculpted hair mass over a region of the scalp. Thickness tapers to nothing at the hairline, so the
    painted hairline under it carries the edge. Strands (texture v) run front to back over the head.
    The mass is subdivided so strokes laid on it follow a smooth surface, not the scalp's coarse facets."""
    edges = B.edges
    ramp = diffuse(region.astype(np.float64), edges, ramp_iters)
    edge = np.clip((ramp - 0.42) / 0.5, 0, 1) ** 0.75
    offset = np.asarray(thickness, np.float64) * edge
    offset = np.where(region, np.maximum(offset, 0.0008), 0.0)
    shell, _ = cast.make_shell(name, B.world, B.normals, B.polys, region, offset, B.coll, B.bvh, smooth=smooth,
                               clearance=clearance, material=material)
    if levels:
        subdivide(shell, levels)
        co = np.array([v.co[:] for v in shell.data.vertices])
        shell.data.vertices.foreach_set("co", cast.push_out(co, B.bvh, clearance).astype(np.float32).ravel())
        shell.data.update()
    head = L["head"]
    co = np.array([v.co[:] for v in shell.data.vertices])
    cz = float(head[2] + 0.04)
    r = 0.09
    u = np.arctan2(co[:, 2] - cz, co[:, 0] - head[0]) * r / uv_scale
    v = co[:, 1] / uv_scale
    layer = shell.data.uv_layers.active
    layer.data.foreach_set("uv", np.array([(u[l.vertex_index], v[l.vertex_index]) for l in shell.data.loops], np.float32).ravel())
    shell[ROLE] = "groom"
    return shell, ramp


def hair_strokes(B, name, surfaces, starts, directions, lengths, widths, material, lift=0.0006, steps=14,
                 droop=0.35, thickness=0.0014):
    """Painterly locks laid on the hair mass: each starts at a point, travels along the surface in its
    direction (bending down with gravity) and tapers to a point."""
    verts_all, faces_all, uvs_all = [], [], []
    for start, direction, length, width in zip(starts, directions, lengths, widths):
        p, nrm = nearest_on(surfaces, start, lift)
        d = np.asarray(direction, np.float64)
        d /= np.linalg.norm(d) + 1e-9
        path, normals = [p], [nrm]
        step = length / steps
        for i in range(steps):
            d = d - nrm * (d @ nrm)
            d = d + np.array([0, 0, -droop * i / steps]) * 0.3
            d /= np.linalg.norm(d) + 1e-9
            p, nrm = nearest_on(surfaces, p + d * step, lift + 0.0005 * math.sin(math.pi * (i + 1) / steps))
            path.append(p)
            normals.append(nrm)
        path = np.array(path)
        normals = np.array(normals)
        t = np.gradient(path, axis=0)
        across = np.cross(t, normals)
        s = np.linspace(0, 1, len(path))
        prof = width * np.clip(np.sin(np.pi * s) ** 0.6, 0.06, 1.0)  # brush stroke: tapered at both ends
        v, f, u = cast.ribbon(path, prof, across)
        base = sum(len(x) for x in verts_all)
        verts_all.append(v)
        faces_all += [[i + base for i in face] for face in f]
        uvs_all.append(u * [1, 8])
    obj = cast.mesh_object(name, np.vstack(verts_all), faces_all, B.coll, np.vstack(uvs_all), material)
    solidify(obj, thickness, -1.0)
    obj[ROLE] = "groom"
    return obj


def moustache(B, L, name, material, extend=0.007, thickness=0.0042, depth=0.003, droop=0.006, gap=0.0, curl=0.0,
              lift=0.0034, rise=0.0035, flare=0.0):
    """Moustache along the upper lip, one piece or split at the philtrum (gap > 0). droop pulls the ends
    down past the lip corners; curl turns them up; flare thickens towards the ends."""
    mouth = L["mouth"]
    lips = L["lips"]
    half = float(np.abs(lips[:, 0] - mouth[0]).max())
    top_lip = float(mouth[2] + 0.0075)
    reach = half + extend
    parts = [(-1.0, -gap / reach), (gap / reach, 1.0)] if gap > 0 else [(-1.0, 1.0)]
    verts_all, faces_all, uvs_all = [], [], []
    for u0, u1 in parts:
        n = 24 if gap > 0 else 41
        path = []
        for u in np.linspace(u0, u1, n):
            a = abs(u)
            x = mouth[0] + u * reach
            zz = top_lip + rise - droop * a ** 2.2 + curl * max(0.0, a - 0.8) ** 1.6 * 9
            p, _ = surface_point([B.bvh], (x, -1.0, zz), (0, 1, 0), lift)
            if p is not None:
                path.append(p)
        path = np.array(path)
        for _ in range(4):
            path[1:-1] = (path[:-2] + 2 * path[1:-1] + path[2:]) / 4
        s = np.linspace(u0, u1, len(path))
        a = np.abs(s)
        if gap > 0:
            inner_taper = np.clip((a - abs(u0 if u0 > 0 else u1 if u1 < 0 else 0)) / 0.18, 0, 1) ** 0.5
            outer_taper = np.clip((1 - a) / 0.22, 0, 1) ** 0.7
            prof = np.maximum(inner_taper * outer_taper, 0.12) * (1 + flare * a)
        else:
            prof = np.clip(1.0 - (a - 0.45) ** 2 * 3.2, 0.12, 1.0) * (0.78 + 0.22 * np.clip(a / 0.25, 0, 1))
        ra = thickness * prof + 0.0004
        rb = depth * prof + 0.0003
        v, f, uv = cast.sweep(path, ra, rb, 10, up_hint=(0, -1, 0))
        base = sum(len(x) for x in verts_all)
        verts_all.append(v)
        faces_all += [[i + base for i in face] for face in f]
        uvs_all.append(uv * [1, 12])
    obj = cast.mesh_object(name, np.vstack(verts_all), faces_all, B.coll, np.vstack(uvs_all), material)
    obj[ROLE] = "groom"
    return obj


# --------------------------------------------------------------------------- head accessories

def headband(B, L, name, surfaces, z_front, z_back, height, material, offset=0.003, tail_length=0.1, knot_material=None):
    """Cloth band around the head (front lower than the back), lying on the slope of the forehead and the
    hair, tied at the back with two short tails hanging close to the head."""
    head = L["head"]
    c = np.array([head[0], float(L["scalp"][:, 1].mean())])
    n = 96
    pts, nrms = [], []
    for th in np.linspace(0, 2 * np.pi, n, endpoint=False):
        d = np.array([math.cos(th), math.sin(th), 0.0])
        z = z_front + (z_back - z_front) * (math.sin(th) + 1) / 2
        p, nrm = surface_point(surfaces, (c[0] + d[0] * 0.4, c[1] + d[1] * 0.4, z), -d, offset)
        if p is None:
            p, nrm = np.array([c[0] + d[0] * 0.09, c[1] + d[1] * 0.1, z]), d
        pts.append(p)
        nrms.append(nrm)
    pts = smooth_loop(np.array(pts), 6)
    nrms = smooth_loop(np.array(nrms), 6)
    nrms /= np.linalg.norm(nrms, axis=1, keepdims=True) + 1e-9
    up = np.array([0, 0, 1.0])[None, :] - nrms * nrms[:, 2:3]  # "up" along the surface
    closed = np.vstack([pts, pts[:1]])
    up = np.vstack([up, up[:1]])
    verts, faces, uvs = cast.ribbon(closed, np.full(len(closed), height), up)
    uvs[:, 1] /= height * 4
    band = cast.mesh_object(name, verts, faces, B.coll, uvs, material)
    solidify(band, 0.004)
    band[ROLE] = "groom"
    back_i = int(np.argmax(pts[:, 1]))
    back, back_n = pts[back_i], nrms[back_i]
    pieces = [band]
    bm = bmesh.new()
    g = bmesh.ops.create_uvsphere(bm, u_segments=14, v_segments=8, radius=1.0)
    bmesh.ops.scale(bm, vec=(0.015, 0.009, 0.013), verts=g["verts"])
    bmesh.ops.translate(bm, vec=Vector(back + back_n * 0.006), verts=g["verts"])
    mesh = bpy.data.meshes.new(name + "_knot")
    bm.to_mesh(mesh)
    bm.free()
    uv = mesh.uv_layers.new(name="UVMap")
    for loop in mesh.loops:
        co = mesh.vertices[loop.vertex_index].co
        uv.data[loop.index].uv = (co.x * 20, co.z * 20)
    for p in mesh.polygons:
        p.use_smooth = True
    mesh.materials.append(knot_material or material)
    knot = bpy.data.objects.new(name + "_knot", mesh)
    B.coll.objects.link(knot)
    knot[ROLE] = "groom"
    pieces.append(knot)
    for k, sx in enumerate((-1, 1)):
        path = []
        for s_ in np.linspace(0, 1, 12):
            probe = back + np.array([sx * (0.006 + 0.02 * s_ ** 1.3), 0.0, -0.004 - tail_length * s_])
            hit, _ = nearest_on(surfaces, probe, 0.006 + 0.004 * s_)
            path.append(hit if s_ < 0.75 else probe + back_n * (0.012 + 0.02 * (s_ - 0.75)))
        path = np.array(path)
        for _ in range(3):
            path[1:-1] = (path[:-2] + 2 * path[1:-1] + path[2:]) / 4
        across = np.tile([1.0, 0, 0], (len(path), 1))
        width = np.linspace(height * 0.8, height * 0.55, len(path))
        v, f, u = cast.ribbon(path, width, across)
        tail = cast.mesh_object(f"{name}_tail_{k}", v, f, B.coll, u * [1, 5], knot_material or material)
        solidify(tail, 0.003)
        tail[ROLE] = "groom"
        pieces.append(tail)
    return pieces


def earring(B, L, name, side, material, radius=0.0068, wire=0.0011):
    """Small hoop through the lobe of one ear (side +1 left, -1 right)."""
    ears = L["ears"]
    mine = ears[np.sign(ears[:, 0]) == side]
    lobe = mine[np.argmin(mine[:, 2])]
    centre = lobe + np.array([side * 0.002, -0.002, -radius * 0.75])
    ang = np.linspace(0, 2 * np.pi, 33)
    path = np.stack([np.full_like(ang, centre[0]), centre[1] + np.cos(ang) * radius, centre[2] + np.sin(ang) * radius], 1)
    v, f, u = cast.sweep(path, np.full(len(path), wire), np.full(len(path), wire), 8, cap=False)
    obj = cast.mesh_object(name, v, f, B.coll, u, material)
    obj[ROLE] = "groom"
    return obj
