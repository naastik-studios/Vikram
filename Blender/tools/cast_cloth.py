"""Sewn, simulated clothing for the MPFB cast.

Garments are cut as flat patterns from the measurements of each body, sewn around it and settled with
Blender's cloth solver, so folds, drape and looseness come from the cloth instead of from the anatomy:

* upper:    kurta, tunic, bodice or blouse (two panels: neckline, sleeves, side slits, flare, waist cinch)
* trousers: pyjama, churidar or dhoti-cut legs (two panels)
* skirt:    gathered or pleated tube (ghagra, lungi, angarkha skirt, sari skirt)
* strip:    draped length of cloth (gamchha, dupatta, shawl, sari pallu)
* veil:     square dropped over the head
* sash, turban: wound cloth, modelled as overlapping wraps

Each garment keeps its flat pattern as its UV map, so weave, borders and hems follow the thread. The textures
are painted by cast_fabric.py. World space, metres, character facing -Y, A-pose.
"""

from __future__ import annotations

import hashlib
import math
import sys
import time
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector, geometry
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cast_mpfb as cast  # noqa: E402
import cast_garments as gar  # noqa: E402

ROLE = cast.ROLE
CACHE = cast.ROOT / "Renders" / "Cloth_Cache"  # solver results by input, so repainting does not re-simulate


def log(*parts):
    print("[cloth]", *parts, flush=True)


def unit(v):
    v = np.asarray(v, np.float64)
    return v / (np.linalg.norm(v, axis=-1, keepdims=True) + 1e-12)


# --------------------------------------------------------------------------- measurements

def hull_perimeter(pts):
    """Perimeter of the convex hull of 2D points (a tape measure around the body)."""
    if len(pts) < 3:
        return 0.0
    idx = geometry.convex_hull_2d([Vector(p) for p in pts])
    h = np.asarray(pts)[idx]
    return float(np.linalg.norm(h - np.roll(h, 1, 0), axis=1).sum())


class Measure:
    """Tape measurements of a body in its A-pose."""

    def __init__(self, B, L):
        self.B, self.L = B, L
        w = B.world
        self.edges = gar.mesh_edges([list(p) for p in B.polys])
        self.trunk = B.visible & (B.weights("LeftArm", "RightArm", "LeftForeArm", "RightForeArm") + B.hands() < 0.35)
        self.legs = B.visible & (B.weights("LeftUpLeg", "RightUpLeg", "LeftLeg", "RightLeg", "LeftFoot", "RightFoot") > 0.3)
        self.torso = self.trunk & (B.weights("Head") < 0.3)
        self.hip = L["hips"]
        self.crotch_z = self._crotch()
        body = w[self.torso]
        self.y_front, self.y_back = float(body[:, 1].min()), float(body[:, 1].max())

    def _crotch(self):
        w = self.B.world
        near = self.B.visible & (np.abs(w[:, 0]) < 0.006) & (w[:, 2] > self.L["knee_z"]) & (w[:, 2] < self.L["waist_z"])
        return float(w[near][:, 2].min())

    def cut(self, mask, height):
        """Points where a plane cuts the body. `height` is the signed distance of every vertex to the plane. The mesh is
        coarse along the limbs, so picking the vertices near a plane can find none at all."""
        e = self.edges[mask[self.edges[:, 0]] & mask[self.edges[:, 1]]]
        a, b = height[e[:, 0]], height[e[:, 1]]
        hit = (a <= 0) != (b <= 0)
        e, a, b = e[hit], a[hit], b[hit]
        t = (a / (a - b))[:, None]
        return self.B.world[e[:, 0]] * (1 - t) + self.B.world[e[:, 1]] * t

    def dense(self, mask, spacing=0.004):
        """The masked skin as an even cloud of points along its edges, for slicing feet and hands."""
        e = self.edges[mask[self.edges[:, 0]] & mask[self.edges[:, 1]]]
        a, b = self.B.world[e[:, 0]], self.B.world[e[:, 1]]
        n = np.maximum((np.linalg.norm(b - a, axis=1) / spacing).astype(int), 1)
        idx = np.repeat(np.arange(len(e)), n)
        k = np.arange(len(idx)) - np.repeat(np.concatenate([[0], np.cumsum(n)[:-1]]), n)
        t = (k / n[idx])[:, None]
        return a[idx] * (1 - t) + b[idx] * t

    def girth(self, z, mask=None):
        return hull_perimeter(self.cut(self.torso if mask is None else mask, self.B.world[:, 2] - z)[:, :2])

    def leg_girth(self, z, side=1):
        w = self.B.world
        pts = self.cut(self.legs & (np.sign(w[:, 0]) == side), w[:, 2] - z)[:, :2]
        if len(pts) < 3:
            raise RuntimeError(f"no leg at height {z:.3f}")
        return hull_perimeter(pts), (pts.min(axis=0) + pts.max(axis=0)) / 2

    def arm(self, side="Left"):
        """Arm axis in XZ and its radius along it: (points K x 2, radii K)."""
        B, L = self.B, self.L
        a, e, h = L[side + "Arm"], L[side + "ForeArm"], L[side + "Hand"]
        mask = B.visible & (B.weights(side + "Arm", side + "ForeArm", side + "Hand") > 0.5)
        pts, rad = [], []
        for p, q in ((a, e), (e, h)):
            for t in np.linspace(0, 1, 7)[:-1] if p is a else np.linspace(0, 1, 7):
                c = p + (q - p) * t
                d = unit(q - p)
                ring = self.cut(mask, (B.world - c) @ d) - c
                ring = ring[np.linalg.norm(ring, axis=1) < 0.12]
                pts.append(c[[0, 2]])
                rad.append(float(np.percentile(np.linalg.norm(ring, axis=1), 80)) if len(ring) > 2 else (rad[-1] if rad else 0.05))
        return np.array(pts), np.array(rad)


# --------------------------------------------------------------------------- flat patterns

def resample(poly, h):
    """Evenly spaced points along a polyline, both ends included."""
    poly = np.asarray(poly, np.float64)
    seg = np.linalg.norm(np.diff(poly, axis=0), axis=1)
    keep = np.concatenate([[True], seg > 1e-6])
    poly = poly[keep]
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(poly, axis=0), axis=1))])
    n = max(2, int(round(s[-1] / h)) + 1)
    q = np.linspace(0, s[-1], n)
    return np.stack([np.interp(q, s, poly[:, k]) for k in range(poly.shape[1])], 1)


def panel(segments, h):
    """Triangulated panel from labelled right-half outline segments [(label, polyline)], mirrored in x.
    Returns verts (N x 2), tris, and {label: (right indices, left indices)} in outline order."""
    right, labels = [], []
    for label, poly in segments:
        pts = resample(poly, h)
        start = len(right)
        if right and np.linalg.norm(right[-1] - pts[0]) < h * 0.2:
            idx = [start - 1]
            pts = pts[1:]
        else:
            idx = []
        idx += list(range(start, start + len(pts)))
        right += list(pts)
        labels.append((label, idx))
    right = np.array(right)
    n = len(right)
    on_axis = np.abs(right[:, 0]) < h * 0.2
    right[on_axis, 0] = 0.0
    mirror = np.full(n, -1)
    left, m = [], n
    for i in range(n - 1, -1, -1):
        if on_axis[i]:
            mirror[i] = i
        else:
            mirror[i] = m
            left.append(right[i] * [-1, 1])
            m += 1
    loop = np.vstack([right, np.array(left)]) if left else right
    k = len(loop)
    lo, hi = loop.min(axis=0), loop.max(axis=0)
    rows = np.arange(lo[1] + h * 0.5, hi[1], h * 0.866)
    grid = []
    for r, z in enumerate(rows):
        xs = np.arange(-math.ceil(hi[0] / h) * h, hi[0] + h, h) + (h / 2 if r % 2 else 0)
        grid += [(x, z) for x in xs]
    grid = np.array(grid)
    inside = points_inside(grid, loop) & (outline_distance(grid, loop) > h * 0.62)
    pts = np.vstack([loop, grid[inside]])
    edges = [(i, (i + 1) % k) for i in range(k)]
    out = geometry.delaunay_2d_cdt([Vector(p) for p in pts], edges, [], 1, 1e-7)
    verts = np.array([v[:] for v in out[0]])
    tris = [tuple(f) for f in out[2]]
    where = {}
    for new, src in enumerate(out[3]):
        for s in src:
            where[s] = new
    result = {}
    for label, idx in labels:
        result[label] = ([where[i] for i in idx], [where[int(mirror[i])] for i in idx])
    return verts, tris, result


def points_inside(p, loop):
    x, y = p[:, 0], p[:, 1]
    inside = np.zeros(len(p), bool)
    a, b = loop, np.roll(loop, -1, 0)
    for (x0, y0), (x1, y1) in zip(a, b):
        if y0 == y1:
            continue
        hit = ((y0 > y) != (y1 > y)) & (x < (x1 - x0) * (y - y0) / (y1 - y0) + x0)
        inside ^= hit
    return inside


def outline_distance(p, loop, closed=True):
    a = loop if closed else loop[:-1]
    b = np.roll(loop, -1, 0) if closed else loop[1:]
    best = np.full(len(p), np.inf)
    for s, e in zip(a, b):
        d = e - s
        t = np.clip(((p - s) @ d) / max(d @ d, 1e-12), 0, 1)
        best = np.minimum(best, np.linalg.norm(p - s - t[:, None] * d, axis=1))
    return best


def bezier(p0, p1, p2, n=14):
    t = np.linspace(0, 1, n)[:, None]
    return (1 - t) ** 2 * np.asarray(p0) + 2 * t * (1 - t) * np.asarray(p1) + t ** 2 * np.asarray(p2)


# --------------------------------------------------------------------------- solver

FABRICS = {  # mass kg/m2 per vertex scale, stretch, shear, bend, air
    "cotton": dict(mass=0.25, tension=22, shear=7, bend=0.35, air=1.2),
    "heavy": dict(mass=0.4, tension=28, shear=10, bend=1.6, air=1.0),
    "wool": dict(mass=0.34, tension=24, shear=8, bend=0.9, air=1.0),
    "silk": dict(mass=0.18, tension=20, shear=4, bend=0.08, air=1.4),
    "muslin": dict(mass=0.14, tension=18, shear=4, bend=0.12, air=1.6),
    "veil": dict(mass=0.22, tension=20, shear=3, bend=0.05, air=0.08),
}


def collider(name, verts, faces, thickness=0.004, friction=12.0):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.modifiers.new("Collision", "COLLISION")
    c = obj.collision
    c.thickness_outer = thickness
    c.thickness_inner = 0.02
    c.cloth_friction = friction
    c.damping = 0.6
    return obj


def body_collider(B, exclude=None):
    keep = B.visible.copy()
    if exclude is not None:
        keep &= ~exclude
    faces = [p for p in B.polys if all(keep[i] for i in p)]
    used = sorted({i for f in faces for i in f})
    remap = {o: n for n, o in enumerate(used)}
    return collider("_sim_body", B.world[used], [[remap[i] for i in f] for f in faces])


def lap_collider(B, Me, worn, low):
    """Hull around both legs and what they wear, from the hips down to `low`: long shirts and coats lie across it
    instead of sinking in between the legs."""
    legs = B.world[Me.legs | Me.torso]
    pts = np.vstack([legs[legs[:, 2] < Me.crotch_z + 0.10], *[co[co[:, 2] < Me.crotch_z + 0.10] for co in worn]])
    ang = np.arange(64) / 64 * 2 * np.pi
    rays = np.stack([np.cos(ang), np.sin(ang)], 1)
    share = np.cos(ang[:, None] - ang[None])  # row: ray, column: support direction
    rows, last = [], np.zeros(64)
    torso = B.world[Me.torso]
    levels = np.arange(Me.crotch_z + 0.03, float(B.landmarks()["neck_base_z"]) - 0.25, 0.025)
    wide = [np.ptp(torso[np.abs(torso[:, 2] - z) < 0.018][:, 0]) for z in levels]
    belly = levels[int(np.argmax(wide))] if len(wide) and max(wide) > wide[0] * 1.03 else levels[0]
    pts = np.vstack([pts, torso])
    for z in np.arange(belly, max(low, 0.03), -0.025):
        cut = pts[np.abs(pts[:, 2] - z) < 0.018][:, :2]
        if len(cut) < 8:
            break
        c = (cut.min(axis=0) + cut.max(axis=0)) / 2
        support = ((cut - c) @ rays.T).max(axis=0)
        support = last = np.maximum(support, last * 0.985)
        r = np.where(share > 0.05, support[None] / np.maximum(share, 0.05), np.inf).min(axis=1) - 0.002
        rows.append(np.column_stack([c + rays * r[:, None], np.full(64, z)]))
    v = np.vstack(rows)
    n = len(rows)
    faces = [[i * 64 + j, (i + 1) * 64 + j, (i + 1) * 64 + (j + 1) % 64, i * 64 + (j + 1) % 64] for i in range(n - 1) for j in range(64)]
    faces += [[(n - 1) * 64 + j for j in range(64)][::-1], list(range(64))]
    return collider("_sim_lap", v, faces)


def near_colliders(colliders, lo, hi, friction=None):
    """Copies of the colliders cut down to the box lo..hi, in their own collection: the solver only tests what the cloth can reach."""
    group = bpy.data.collections.new("_sim_near")
    bpy.context.scene.collection.children.link(group)
    for src in colliders:
        co = coords(src)
        inside = ((co > lo) & (co < hi)).all(axis=1)
        faces = [tuple(p.vertices) for p in src.data.polygons if inside[list(p.vertices)].any()]
        if not faces:
            continue
        used = np.unique(np.concatenate([np.array(f) for f in faces]))
        remap = np.full(len(co), -1)
        remap[used] = np.arange(len(used))
        c = src.collision
        part = collider(f"{src.name}_near", co[used], [remap[list(f)].tolist() for f in faces], c.thickness_outer, c.cloth_friction if friction is None else friction)
        bpy.context.scene.collection.objects.unlink(part)
        group.objects.link(part)
    return group


def cloth_collider(obj, thickness=0.003):
    co = coords(obj)
    return collider(f"_sim_{obj.name}", co, [tuple(p.vertices) for p in obj.data.polygons], thickness, friction=20.0)


def coords(obj):
    n = len(obj.data.vertices)
    co = np.empty(n * 3)
    obj.data.vertices.foreach_get("co", co)
    mw = np.array(obj.matrix_world)
    return co.reshape(-1, 3) @ mw[:3, :3].T + mw[:3, 3]


def set_coords(obj, co):
    inv = np.array(obj.matrix_world.inverted())
    obj.data.vertices.foreach_set("co", (co @ inv[:3, :3].T + inv[:3, 3]).astype(np.float32).ravel())
    obj.data.update()


def simulate(verts, faces, colliders, frames, fabric="cotton", sew=None, gravity=1.0, gravity_from=0, pin=None, shrink=None, shrink_to=0.0,
             self_collision=False, quality=7, distance=0.004, sewing_force=12.0, start=None, damping=5.0, fall=0.2, friction=None):
    """Run the cloth solver and return the settled coordinates. `verts` is the rest shape (and the start
    unless `start` is given); sew = [(i, j)] pairs drawn together; pin and shrink are per-vertex weights;
    fall = how far below its start the cloth can drop (metres)."""
    begin = time.time()
    digest = hashlib.sha1(repr((frames, FABRICS[fabric], gravity, gravity_from, shrink_to, self_collision, quality, distance, sewing_force,
                                damping, len(faces), sew[:5] if sew else None, *([] if friction is None else [friction]))).encode())
    for part in (verts, start, pin, shrink, *[coords(c) for c in colliders]):
        digest.update(b"-" if part is None else np.round(np.asarray(part, np.float64), 5).tobytes())
    cached = CACHE / f"{digest.hexdigest()}.npy"
    if cached.is_file():
        log("cached simulation", cached.name[:10])
        return np.load(cached)
    scene = bpy.context.scene
    mesh = bpy.data.meshes.new("_sim_cloth")
    mesh.from_pydata([tuple(v) for v in verts], [tuple(e) for e in sew] if sew else [], [tuple(f) for f in faces])
    mesh.update()
    obj = bpy.data.objects.new("_sim_cloth", mesh)
    scene.collection.objects.link(obj)
    spec = FABRICS[fabric]
    mod = obj.modifiers.new("Cloth", "CLOTH")
    st, col = mod.settings, mod.collision_settings
    area = 0.0
    v = np.asarray(verts)
    for f in faces:
        area += np.linalg.norm(np.cross(v[f[1]] - v[f[0]], v[f[2]] - v[f[0]])) / 2 * (2 if len(f) == 4 else 1)
    st.quality = quality
    st.mass = max(0.02, spec["mass"] * area / len(v) * 900)  # keep the weight independent of the mesh density
    st.air_damping = spec["air"]
    st.tension_stiffness = st.compression_stiffness = spec["tension"]
    st.shear_stiffness = spec["shear"]
    st.bending_stiffness = spec["bend"]
    st.tension_damping = st.compression_damping = st.shear_damping = damping
    st.bending_damping = 0.6
    if sew:
        st.use_sewing_springs = True
        st.sewing_force_max = sewing_force
    if start is not None:
        obj.shape_key_add(name="Basis", from_mix=False)
        key = obj.shape_key_add(name="Start", from_mix=False)
        key.data.foreach_set("co", np.asarray(start, np.float32).ravel())
        key.value = 1.0
        st.rest_shape_key = obj.data.shape_keys.reference_key
    if pin is not None:
        g = obj.vertex_groups.new(name="pin")
        for i in np.flatnonzero(pin > 0.01):
            g.add([int(i)], float(pin[i]), "REPLACE")
        st.vertex_group_mass = "pin"
        st.pin_stiffness = 6.0
    if shrink is not None:
        g = obj.vertex_groups.new(name="shrink")
        for i in np.flatnonzero(shrink > 0.01):
            g.add([int(i)], float(shrink[i]), "REPLACE")
        st.vertex_group_shrink = "shrink"
        st.shrink_min = 0.0
        st.shrink_max = shrink_to
    begin_at = np.asarray(verts if start is None else start, np.float64)
    near = near_colliders(colliders, np.minimum(begin_at.min(0), np.asarray(verts).min(0)) - [0.1, 0.1, fall],
                          np.maximum(begin_at.max(0), np.asarray(verts).max(0)) + [0.1, 0.1, 0.08], friction)
    col.use_collision = True
    col.collection = near
    col.collision_quality = 3
    col.distance_min = distance
    col.use_self_collision = self_collision
    col.self_distance_min = 0.004
    col.self_friction = 5.0
    w = st.effector_weights
    if gravity_from:
        w.gravity = 0.0
        w.keyframe_insert("gravity", frame=gravity_from)
        w.gravity = gravity
        w.keyframe_insert("gravity", frame=gravity_from + 10)
    else:
        w.gravity = gravity
    mod.point_cache.frame_start = 1
    mod.point_cache.frame_end = frames + 1
    scene.frame_start, scene.frame_end = 1, frames + 1
    scene.gravity = (0, 0, -9.81)
    for f in range(1, frames + 2):
        scene.frame_set(f)
        if f % 15 == 0:
            log(f"  frame {f}/{frames} {time.time() - begin:.0f}s")
    deps = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(deps)
    out = np.empty(len(verts) * 3)
    ev.data.vertices.foreach_get("co", out)
    out = out.reshape(-1, 3)
    bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.meshes.remove(mesh)
    remove(list(near.objects))
    bpy.data.collections.remove(near)
    scene.frame_set(1)
    if not np.isfinite(out).all():
        raise RuntimeError("cloth simulation diverged")
    CACHE.mkdir(parents=True, exist_ok=True)
    np.save(cached, out)
    log(f"simulated {len(verts)} verts, {frames} frames in {time.time() - begin:.0f}s")
    return out


def remove(objs):
    for o in objs:
        bpy.data.objects.remove(o, do_unlink=True)


def weld(verts, faces, loop_uv, pairs):
    """Merge sewn vertex pairs at their midpoint. loop_uv: per-face lists of uv, kept as they are."""
    parent = np.arange(len(verts))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a, b in pairs:
        parent[find(b)] = find(a)
    root = np.array([find(i) for i in range(len(verts))])
    uniq, inv = np.unique(root, return_inverse=True)
    inv = inv.reshape(-1)
    out = np.zeros((len(uniq), 3))
    np.add.at(out, inv, verts)
    out /= np.bincount(inv)[:, None]
    new_faces, new_uv = [], []
    for f, uv in zip(faces, loop_uv):
        g = [int(inv[i]) for i in f]
        if len(set(g)) == len(g):
            new_faces.append(g)
            new_uv.append(uv)
    return out, new_faces, new_uv, inv


def untangle(v, faces, rounds=30):
    """Evens out the few spots where a seam left the threads knotted: points whose threads turn back on themselves."""
    edges = gar.mesh_edges([list(f) for f in faces])
    out = v.copy()
    for _ in range(rounds):
        ln = np.linalg.norm(out[edges[:, 0]] - out[edges[:, 1]], axis=1)
        usual = np.median(ln)
        bad = np.zeros(len(v), bool)
        for a, b in ((0, 1), (1, 0)):
            np.logical_or.at(bad, edges[:, a], (ln < usual * 0.22) | (ln > usual * 3.0))
        away = out - smooth_verts(out, faces, 1, 1.0)
        bad |= np.linalg.norm(away, axis=1) > usual * 0.7
        if not bad.any():
            break
        for a, b in ((0, 1), (1, 0)):  # and their neighbours
            np.logical_or.at(bad, edges[:, a], bad[edges[:, b]])
        out[bad] -= 0.6 * away[bad]
    return out


def settle(v, faces, colliders, frames, fabric, start=None, self_collision=True, **kw):
    """simulate(), checked: cloth that bursts is laid again from an untangled start, at last without touching itself."""
    edges = gar.mesh_edges([list(f) for f in faces])
    begin = v if start is None else start
    calm = untangle(begin, faces)
    for turn, (first, touch) in enumerate(((begin, self_collision), (calm, self_collision), (calm, False))):
        out = simulate(v if turn == 0 else (calm if start is None else v), faces, colliders, frames, fabric,
                       start=start if turn == 0 else (None if start is None else first), self_collision=touch, **kw)
        long_ = np.linalg.norm(out[edges[:, 0]] - out[edges[:, 1]], axis=1) / np.maximum(np.linalg.norm(begin[edges[:, 0]] - begin[edges[:, 1]], axis=1), 0.004)
        if np.percentile(long_, 99.5) < 2.5 and np.linalg.norm(out - begin, axis=1).max() < 0.45:
            return out if turn == 0 else smooth_verts(out, faces, 6, 0.5)
        log("  cloth burst at try", turn + 1, "longest thread", round(float(long_.max()), 1))
    log("  kept as it was cut")
    return calm


def smooth_verts(verts, faces, iterations, factor=0.4, pinned=None):
    edges = gar.mesh_edges([list(f) for f in faces])
    n = len(verts)
    deg = np.bincount(edges.ravel(), minlength=n)[:, None]
    v = verts.copy()
    for _ in range(iterations):
        acc = np.zeros_like(v)
        np.add.at(acc, edges[:, 0], v[edges[:, 1]])
        np.add.at(acc, edges[:, 1], v[edges[:, 0]])
        move = (acc / np.maximum(deg, 1) - v) * factor
        if pinned is not None:
            move[pinned] = 0
        v += move
    return v


def iron_points(v, faces, rounds=6, sharp=0.40):
    """Single cloth points pinched in or out against all their neighbours go back into the surface; folds keep their shape."""
    edges = gar.mesh_edges([list(f) for f in faces])
    tri = np.array([(f[0], f[k], f[k + 1]) for f in faces for k in range(1, len(f) - 1)])
    deg = np.maximum(np.bincount(edges.ravel(), minlength=len(v)), 1)[:, None]
    v, bad = v.copy(), np.zeros(len(v), bool)
    span = float(np.median(np.linalg.norm(v[edges[:, 0]] - v[edges[:, 1]], axis=1)))

    def around(q):
        total = np.zeros_like(q)
        for a, b in ((0, 1), (1, 0)):
            np.add.at(total, edges[:, a], q[edges[:, b]])
        return total / deg

    for _ in range(rounds):
        n = np.zeros_like(v)
        fn = unit(np.cross(v[tri[:, 1]] - v[tri[:, 0]], v[tri[:, 2]] - v[tri[:, 0]]))
        for k in range(3):
            np.add.at(n, tri[:, k], fn)
        n = unit(around(unit(n)))  # a pinched point bends its own direction: ask the neighbours
        out = ((around(v) - v) * n).sum(axis=1)
        peak = np.abs(out) > sharp * span
        for a, b in ((0, 1), (1, 0)):  # the neighbours of a pinch stand out too, but less
            lower = np.abs(out[edges[:, a]]) < np.abs(out[edges[:, b]])
            peak[edges[lower, a]] = False
        bad |= peak
        if not bad.any():
            break
        v[bad] += n[bad] * out[bad][:, None]
    return v, int(bad.sum())


def soften_seams(v, faces, seam, rounds=16, reach=(1.0, 0.9, 0.6, 0.25)):
    """Press the sewn seams flat: they come out of the sewing crumpled. The open edges keep their line."""
    count = {}
    for f in faces:
        for a, b in zip(f, [*f[1:], f[0]]):
            count[(min(a, b), max(a, b))] = count.get((min(a, b), max(a, b)), 0) + 1
    edges = np.array(list(count))
    border = np.array(list(count.values())) == 1
    rim = np.zeros(len(v), bool)
    rim[edges[border].ravel()] = True
    # A rim point follows its two rim neighbours only; an inner point follows all of its neighbours.
    a, b = np.concatenate([edges[:, 0], edges[:, 1]]), np.concatenate([edges[:, 1], edges[:, 0]])
    ok = ~rim[a] | np.concatenate([border, border])
    a, b = a[ok], b[ok]
    k = np.zeros(len(v))
    k[seam] = reach[0]
    front = np.zeros(len(v), bool)
    front[seam] = True
    for r in reach[1:]:
        grown = front.copy()
        np.logical_or.at(grown, edges[:, 0], front[edges[:, 1]])
        np.logical_or.at(grown, edges[:, 1], front[edges[:, 0]])
        k[grown & ~front] = r
        front = grown
    v = v.copy()
    degree = np.bincount(a, minlength=len(v))
    for i in range(rounds * 2):  # shrink and swell in turn, so the tube keeps its girth
        acc = np.zeros_like(v)
        np.add.at(acc, a, v[b])
        move = np.where((degree > 0)[:, None], acc / np.maximum(degree, 1)[:, None] - v, 0)
        v += move * ((0.5 if i % 2 == 0 else -0.40) * k)[:, None]
    return v


def true_lengths(v, pattern, faces, inv, bvhs, rounds=90):
    """Bring every thread of the sewn cloth back to the length it has in the flat pattern. Sewing leaves some of
    it crushed or stretched; as a rest shape that looks tight and makes the solver crawl."""
    f = np.array([x[:3] for x in faces])
    a, b = np.concatenate([f[:, 0], f[:, 1], f[:, 2]]), np.concatenate([f[:, 1], f[:, 2], f[:, 0]])
    rest = np.linalg.norm(pattern[a] - pattern[b], axis=1)
    a, b = inv[a], inv[b]
    keep = a != b
    a, b, rest = a[keep], b[keep], rest[keep]
    n = len(v)
    count = np.maximum(np.bincount(a, minlength=n) + np.bincount(b, minlength=n), 1)[:, None]
    v = v.copy()

    def error():
        return np.abs(np.linalg.norm(v[a] - v[b], axis=1) / rest - 1)
    before = error()
    for k in range(rounds):
        d = v[b] - v[a]
        ln = np.linalg.norm(d, axis=1)
        move = d * ((ln - rest) / np.maximum(ln, 1e-6) * 0.5)[:, None]
        acc = np.zeros_like(v)
        for axis in range(3):
            acc[:, axis] = np.bincount(a, move[:, axis], n) - np.bincount(b, move[:, axis], n)
        v += acc / count * 1.7
        if k % 15 == 14:
            v = clear_of(v, bvhs, 0.004)
    after = error()
    log("  thread length error mean", round(float(before.mean()) * 100, 1), "->", round(float(after.mean()) * 100, 1), "% worst",
        round(float(before.max()) * 100), "->", round(float(after.max()) * 100), "%")
    return v


def clear_of(verts, bvhs, clearance):
    """Lift the cloth off the body (first) and off the garments already worn. Garments are open surfaces, so 'behind'
    one only means 'under it' when it is close by."""
    out = verts.copy()
    for k, bvh in enumerate(bvhs):
        reach = 0.07 if k == 0 else 0.02
        for i, p in enumerate(out):
            loc, normal, _, dist = bvh.find_nearest(Vector(p), reach)
            if loc is not None and (dist < clearance or (Vector(p) - loc).dot(normal) < 0):
                out[i] = loc + normal * clearance
    return out


def mesh_bvh(co, faces):
    return BVHTree.FromPolygons([Vector(c) for c in co], [tuple(f) for f in faces])


def obj_bvh(obj):
    return mesh_bvh(coords(obj), [p.vertices for p in obj.data.polygons])


def build_object(name, verts, faces, loop_uv, material, coll):
    obj = cast.mesh_object(name, verts, faces, coll, None, material)
    layer = obj.data.uv_layers.new(name="UVMap")
    layer.data.foreach_set("uv", np.array([c for uv in loop_uv for c in uv], np.float32).ravel())
    obj[ROLE] = "garment"
    return obj


def fair_edge(v, faces, ids, rounds=5, factor=0.5, follow=2):
    """Even out an open edge along its own line; the cloth next to it goes along, less with every row."""
    count = {}
    for f in faces:
        for a, b in zip(f, [*f[1:], f[0]]):
            key = (min(a, b), max(a, b))
            count[key] = count.get(key, 0) + 1
    ids = {int(i) for i in ids}
    nbr = {}
    for (a, b), c in count.items():
        if c == 1 and a in ids and b in ids:
            nbr.setdefault(a, []).append(b)
            nbr.setdefault(b, []).append(a)
    line = np.array([i for i, n in nbr.items() if len(n) == 2], int)
    if not len(line):
        return v
    pair = np.array([nbr[int(i)] for i in line])
    out = np.array(v, np.float64)
    for _ in range(rounds):
        out[line] += (out[pair].mean(axis=1) - out[line]) * factor
    move = out - v
    move *= np.minimum(1, 0.004 / np.maximum(np.linalg.norm(move, axis=1), 1e-9))[:, None]  # corners stay corners
    edges, done = np.array(list(count)), np.zeros(len(v), bool)
    done[list(ids)] = True
    for _ in range(follow):
        total, cnt = np.zeros_like(move), np.zeros(len(v))
        for a, b in ((0, 1), (1, 0)):
            near = done[edges[:, a]] & ~done[edges[:, b]]
            np.add.at(total, edges[near, b], move[edges[near, a]])
            np.add.at(cnt, edges[near, b], 1)
        new = cnt > 0
        move[new] = total[new] / cnt[new][:, None] * 0.6
        done |= new
    return v + move


def hem_fold(verts, faces, loop_uv, width=0.009, depth=0.0024):
    """Turn every open edge inwards, so hems, cuffs and necklines read as folded cloth with thickness."""
    count, owner = {}, {}
    for fi, f in enumerate(faces):
        for k in range(len(f)):
            a, b = f[k], f[(k + 1) % len(f)]
            key = (min(a, b), max(a, b))
            count[key] = count.get(key, 0) + 1
            owner[key] = (fi, k)
    border = [k for k, c in count.items() if c == 1]
    if not border:
        return verts, faces, loop_uv
    v = np.asarray(verts, np.float64)
    fn = np.zeros_like(v)
    centre = np.zeros_like(v)
    cnt = np.zeros(len(v))
    for f in faces:
        n = np.cross(v[f[1]] - v[f[0]], v[f[2]] - v[f[0]])
        c = v[list(f)].mean(axis=0)
        for i in f:
            fn[i] += n
            centre[i] += c
            cnt[i] += 1
    fn = unit(fn)
    inward = centre / np.maximum(cnt, 1)[:, None] - v
    rim = sorted({i for e in border for i in e})
    nbr = {i: [] for i in rim}
    for a, b in border:
        nbr[a].append(b)
        nbr[b].append(a)
    base = len(v)
    index = {i: n for n, i in enumerate(rim)}
    ring1, ring2, turn = [], [], []
    for i in rim:
        t = unit(v[nbr[i][-1]] - v[nbr[i][0]]) if len(nbr[i]) > 1 else np.zeros(3)
        d = inward[i] - t * (inward[i] @ t)
        turn.append(unit(d - fn[i] * (d @ fn[i])))
    turn, face_n = np.array(turn), fn[rim]
    beside = [[index[j] for j in nbr[i]] for i in rim]
    for _ in range(3):  # neighbours fold the same way, or the fold crosses itself in sharp corners
        turn = unit(np.array([turn[k] * 2 + turn[n].sum(axis=0) for k, n in enumerate(beside)]))
        face_n = unit(np.array([face_n[k] * 2 + face_n[n].sum(axis=0) for k, n in enumerate(beside)]))
    for k, i in enumerate(rim):
        ring1.append(v[i] - face_n[k] * depth)
        ring2.append(v[i] - face_n[k] * depth * 1.1 + turn[k] * width)
    m = len(rim)
    out = np.vstack([v, ring1, ring2])
    faces, loop_uv = list(faces), list(loop_uv)
    for key in border:
        fi, k = owner[key]
        f, uv = faces[fi], loop_uv[fi]
        a, b = f[k], f[(k + 1) % len(f)]
        ua, ub = uv[k], uv[(k + 1) % len(f)]
        a1, b1 = base + index[a], base + index[b]
        faces.append([b, a, a1, b1])
        loop_uv.append([ub, ua, ua, ub])
        faces.append([b1, a1, a1 + m, b1 + m])
        loop_uv.append([ub, ua, ua, ub])
    return out, faces, loop_uv


# --------------------------------------------------------------------------- sewn garments

class Garment:
    """Result of a sewn garment: the object plus its flat pattern, for the fabric painter."""

    def __init__(self, obj, outlines, frame, kind):
        self.obj, self.outlines, self.frame, self.kind = obj, outlines, frame, kind
        self.folds = None  # (level line, strength, pitch, seed, depth) of hanging folds, painted sharper than the mesh can hold them


def silhouette(collider_obj, grow=0.007, cell=0.004):
    """Front view of the body as a grid: (mask, low corner, cell). True where the body is in the way of a seam."""
    co = coords(collider_obj)[:, [0, 2]]
    lo = co.min(axis=0) - 0.12
    size = np.ceil((co.max(axis=0) + 0.12 - lo) / cell).astype(int)
    mask = np.zeros(size, bool)
    for poly in collider_obj.data.polygons:
        t = co[list(poly.vertices)]
        n = max(2, int(np.ptp(t, axis=0).max() / cell) + 2)
        a = np.linspace(0, 1, n)
        if len(t) == 4:
            u, v = np.meshgrid(a, a)
            u, v = u.ravel()[:, None], v.ravel()[:, None]
            q = (t[0] * (1 - u) + t[1] * u) * (1 - v) + (t[3] * (1 - u) + t[2] * u) * v
        else:
            u, v = np.meshgrid(a, a)
            keep = u + v <= 1.0001
            u, v = u[keep][:, None], v[keep][:, None]
            q = t[0] * (1 - u - v) + t[1] * u + t[2] * v
        i = ((q - lo) / cell).astype(int)
        mask[i[:, 0], i[:, 1]] = True
    for _ in range(int(round(grow / cell))):
        mask[1:-1, 1:-1] |= mask[2:, 1:-1] | mask[:-2, 1:-1] | mask[1:-1, 2:] | mask[1:-1, :-2]
    return mask, lo, cell


def clear_seams(verts, seam_ids, body, reach=0.10, soft=0.07):
    """Start positions with every seam moved beside the limb it would catch on (arm, thigh), the cloth around it
    following smoothly. A seam point in front of the body can never meet its partner behind it."""
    mask, lo, cell = silhouette(body)
    free = np.argwhere(~mask)
    ids = np.array(sorted(seam_ids))
    pts = verts[ids][:, [0, 2]]
    shift = np.zeros((len(ids), 2))
    centre = lo + (free + 0.5) * cell
    for n, q in enumerate(pts):
        i = ((q - lo) / cell).astype(int)
        if (i < 0).any() or (i >= mask.shape).any() or not mask[i[0], i[1]]:
            continue
        near = centre[(np.abs(centre - q) < reach).all(axis=1) & (np.sign(centre[:, 0]) == np.sign(q[0] if q[0] else 1.0))]
        if len(near):
            d = near - q
            k = np.argmin(np.hypot(d[:, 0], d[:, 1] * 1.6))  # sideways rather than along the limb
            if np.hypot(*d[k]) < reach:
                shift[n] = d[k]
    moved = np.hypot(*shift.T) > 1e-6
    if not moved.any():
        return verts, 0
    order = np.lexsort((pts[:, 1], np.sign(pts[:, 0])))
    for _ in range(3):  # neighbours along the seam move together
        shift[order[1:-1]] = np.where(moved[order[1:-1], None], (shift[order[:-2]] + 2 * shift[order[1:-1]] + shift[order[2:]]) / 4, shift[order[1:-1]])
    out = verts.copy()
    for start in range(0, len(verts), 2000):
        part = verts[start:start + 2000][:, [0, 2]]
        dist = np.hypot(part[:, None, 0] - pts[None, :, 0], part[:, None, 1] - pts[None, :, 1])
        w = 1 / (dist ** 2 + 1e-6)
        mean = (w[..., None] * shift[None]).sum(1) / w.sum(1)[:, None]
        fade = np.exp(-(dist.min(axis=1) / soft) ** 2)[:, None]
        out[start:start + 2000, 0] += (mean * fade)[:, 0]
        out[start:start + 2000, 2] += (mean * fade)[:, 1]
    out[ids, 0] = verts[ids, 0] + shift[:, 0]
    out[ids, 2] = verts[ids, 2] + shift[:, 1]
    return out, int(moved.sum())


def wrap_panels(start, n_front, faces, pairs, bvhs, gap=0.010, hang_from=None):
    """Lay both flat panels onto the body from the front and from behind, meeting at their seams: the garment is
    closed before the solver sees it, so nothing has to be dragged around an arm or a leg."""
    v = np.asarray(start, np.float64).copy()
    n = len(v)
    front = np.arange(n) < n_front
    near, far = np.full(n, np.nan), np.full(n, np.nan)
    for i in range(n):
        for bvh in bvhs:
            hit = bvh.ray_cast(Vector((v[i, 0], -1.5, v[i, 2])), Vector((0, 1, 0)))
            if hit[0] is not None:
                near[i] = hit[0][1] if np.isnan(near[i]) else min(near[i], hit[0][1])
            hit = bvh.ray_cast(Vector((v[i, 0], 1.5, v[i, 2])), Vector((0, -1, 0)))
            if hit[0] is not None:
                far[i] = hit[0][1] if np.isnan(far[i]) else max(far[i], hit[0][1])
    if hang_from is not None:  # below the chest the cloth falls straight from the fullest point above, bridging the waist
        cell = 0.012
        col = np.round(v[:, 0] / cell).astype(int)
        for part, value, pick in ((front, near, np.fmin), (~front, far, np.fmax)):
            for c in np.unique(col[part]):
                ids = np.flatnonzero(part & (np.abs(col - c) <= 1) & (v[:, 2] < hang_from) & ~np.isnan(value))
                mine = np.flatnonzero(part & (col == c) & (v[:, 2] < hang_from) & ~np.isnan(value))
                if len(ids) < 3 or not len(mine):
                    continue
                order = ids[np.argsort(-v[ids, 2])]
                best = pick.accumulate(value[order])
                z = v[order, 2]
                fall = best[np.clip(np.searchsorted(-z, -v[mine, 2], side="right") - 1, 0, len(z) - 1)]
                (near if value is near else far)[mine] = fall
    y = np.where(front, near - gap, far + gap)
    mid = (near + far) / 2
    known = np.flatnonzero(~np.isnan(mid))
    miss = np.flatnonzero(np.isnan(mid))
    for part in np.array_split(miss, max(1, len(miss) // 500)):  # beside the body: halfway between front and back
        if len(part):
            d = np.hypot(v[part][:, None, 0] - v[known][None, :, 0], v[part][:, None, 2] - v[known][None, :, 2])
            y[part] = mid[known[np.argmin(d, axis=1)]]
    a, b = np.array(pairs).T
    y[a] = y[b] = (y[a] + y[b]) / 2
    edges = gar.mesh_edges([list(f) for f in faces])
    deg = np.maximum(np.bincount(edges.ravel(), minlength=n), 1)
    for _ in range(6):
        mean = (np.bincount(edges[:, 0], y[edges[:, 1]], n) + np.bincount(edges[:, 1], y[edges[:, 0]], n)) / deg
        y = np.where(front, np.minimum(mean, np.where(np.isnan(near), np.inf, near - gap)), np.maximum(mean, np.where(np.isnan(far), -np.inf, far + gap)))
        y[a] = y[b] = (y[a] + y[b]) / 2
    v[:, 1] = y
    return v


def sew_panels(B, name, front, back, seams, material, colliders, spec, bvhs, y_front, y_back, pin_fn=None, shrink_fn=None, waist_fit=None):
    """Sew two flat panels around the body and settle the result. front/back come from `panel`; seams lists
    the labels joined between them. Returns a Garment whose UVs are the pattern, front in the lower half."""
    (vf, tf, lf), (vb, tb, lb) = front, back
    nf = len(vf)
    verts = np.vstack([np.column_stack([vf[:, 0], np.full(nf, y_front), vf[:, 1]]),
                       np.column_stack([vb[:, 0], np.full(len(vb), y_back), vb[:, 1]])])
    # Front faces look at -Y: x to the right (seen from behind) and z up need the winding checked.
    def wind(tris, v2, sign):
        out = []
        for a, b, c in tris:
            area = float((v2[b] - v2[a])[0] * (v2[c] - v2[a])[1] - (v2[b] - v2[a])[1] * (v2[c] - v2[a])[0])
            out.append((a, b, c) if area * sign > 0 else (a, c, b))
        return out
    faces = wind(tf, vf, 1) + [tuple(i + nf for i in t) for t in wind(tb, vb, -1)]
    pairs = []
    for label in seams:
        for side in (0, 1):
            a, b = lf[label][side], lb[label][side]
            if len(a) != len(b):
                raise RuntimeError(f"{name}: seam '{label}' does not match ({len(a)} vs {len(b)})")
            pairs += [(i, j + nf) for i, j in zip(a, b)]
    pairs = sorted(set(pairs))
    lo = np.minimum(vf.min(axis=0), vb.min(axis=0))
    hi = np.maximum(vf.max(axis=0), vb.max(axis=0))
    size = hi - lo
    uv = np.vstack([(vf - lo) / size * [0.98, 0.48] + [0.01, 0.01], (vb - lo) / size * [0.98, 0.48] + [0.01, 0.51]])
    loop_uv = [[tuple(uv[i]) for i in f] for f in faces]
    shrink = shrink_fn(verts) if shrink_fn else None
    posed = spec["pose"](verts) if spec.get("pose") else verts  # cut flat, laid onto the body's own stance
    begin_flat, moved = clear_seams(posed, {i for pair in pairs for i in pair}, colliders[0])
    if moved:
        log(name, moved, "seam points moved beside the body")
    if callable(spec.get("wrap")):  # the garment knows its own round shape
        out = np.vstack([spec["wrap"](vf, True), spec["wrap"](vb, False)])
        a_, b_ = np.array(pairs).T
        out[a_] = out[b_] = (out[a_] + out[b_]) / 2
    elif spec.get("wrap"):
        out = wrap_panels(begin_flat, nf, faces, pairs, bvhs, hang_from=spec.get("hang_from"))
        if spec.get("tube"):
            out = spec["tube"](verts[:, [0, 2]], out, nf)
            a_, b_ = np.array(pairs).T
            out[a_] = out[b_] = (out[a_] + out[b_]) / 2
    else:
        out = simulate(verts, faces, colliders, spec.get("sew_frames", 46), spec["fabric"], sew=pairs, gravity=0.35, gravity_from=26, start=begin_flat if moved else None,
                       friction=spec.get("friction"), shrink=shrink, shrink_to=spec.get("cinch", 0.0), quality=spec.get("quality", 7))
    gap = np.linalg.norm(out[[p[0] for p in pairs]] - out[[p[1] for p in pairs]], axis=1)
    log(name, "seam gap mean", round(float(gap.mean()) * 1000, 1), "mm max", round(float(gap.max()) * 1000, 1), "mm")
    for label in seams:  # where a seam stayed open
        for side in (0, 1):
            i, j = np.array(lf[label][side]), np.array(lb[label][side]) + nf
            d = np.linalg.norm(out[i] - out[j], axis=1)
            k = int(np.argmax(d))
            if d[k] > 0.02:
                log("  open:", label, "side", side, round(float(d[k]) * 1000), "mm at pattern", np.round(verts[i[k]], 3).tolist(), "front", np.round(out[i[k]], 3).tolist(),
                    "back", np.round(out[j[k]], 3).tolist(), "points over 2 cm:", int((d > 0.02).sum()), "of", len(d))
    v, f, luv, inv = weld(out, faces, loop_uv, pairs)
    v = clear_of(v, bvhs, 0.004)
    v = smooth_verts(v, f, 2, 0.3)
    v = true_lengths(v, verts, faces, inv, bvhs, 300 if spec.get("wrap") else 90)
    pin = pin_fn(v) if pin_fn else None
    begin = waist_fit(v) if waist_fit else None
    v = settle(v, f, colliders, spec.get("settle_frames", 40), spec["fabric"], gravity=1.0, pin=pin, start=begin,
               self_collision=spec.get("self_collision", True), quality=spec.get("quality", 7), friction=spec.get("settle_friction"))
    v = smooth_verts(v, f, 1, 0.35)
    v = soften_seams(v, f, np.unique([inv[i] for pair in pairs for i in pair]))
    v, ironed = iron_points(v, f)
    log("  pinched points ironed out:", ironed, "of", len(v))
    if "neck" in lf:
        v = fair_edge(v, f, [inv[i] for s in (0, 1) for i in lf["neck"][s]] + [inv[i + nf] for s in (0, 1) for i in lb["neck"][s]])
    if spec.get("drape"):
        v = spec["drape"](v)
    v = clear_of(v, bvhs, 0.0035)
    flat = v
    v, f, luv = hem_fold(v, f, luv)
    obj = build_object(name, v, f, luv, material, B.coll)
    obj["cloth_verts"] = len(flat)
    outlines = {"front": {k: vf[i[0]] for k, i in lf.items()}, "back": {k: vb[i[0]] for k, i in lb.items()}}
    g = Garment(obj, outlines, dict(lo=lo, size=size), "panels")
    # The sewn edges in 3D, right side then left side, for collars, cuffs and ties; `at` maps pattern points to the cloth.
    g.edges = {"front": {k: [flat[inv[np.array(i[s])]] for s in (0, 1)] for k, i in lf.items()},
               "back": {k: [flat[inv[np.array(i[s]) + nf]] for s in (0, 1)] for k, i in lb.items()}}
    g.cloth = {"front": flat[inv[:nf]], "back": flat[inv[nf:]]}

    def at(x, z, part="front", k=5):
        """Point on the finished cloth for a pattern point: blend of the nearest pattern vertices."""
        flat2, cloth3 = (vf, g.cloth["front"]) if part == "front" else (vb, g.cloth["back"])
        d = np.hypot(flat2[:, 0] - x, flat2[:, 1] - z)
        idx = np.argpartition(d, k)[:k]
        w = 1 / (d[idx] ** 2 + 1e-7)
        return (cloth3[idx] * w[:, None]).sum(0) / w.sum()

    g.at = at
    return g


def dummy_form(B, L, bvhs, top_z, low_z, sectors=60, step=0.02):
    """A tailor's dummy: one smooth tube round the trunk and everything worn on it, bridging the waist, so that a loose
    garment slides down instead of catching on a waistband. Returns its collider."""
    arms = B.weights("LeftArm", "LeftForeArm", "LeftHand", "RightArm", "RightForeArm", "RightHand") > 0.4
    fingers = (np.abs(B.world[:, 0]) > np.abs(L["LeftForeArm"][0]) - 0.02) & (B.world[:, 2] > L["knee_z"])
    keep = B.visible & ~(arms | fingers)
    trunk = mesh_bvh(B.world, [p for p in B.polys if all(keep[i] for i in p)])
    zs = np.arange(top_z, low_z, -step)
    ang = np.arange(sectors) / sectors * 2 * np.pi
    dirs = np.stack([np.cos(ang), np.sin(ang)], 1)
    cy = float(L["hips"][1])
    R = np.zeros((len(zs), sectors))
    for i, z in enumerate(zs):
        for j, d in enumerate(dirs):
            for bvh in (trunk, *bvhs[1:]):
                hit = bvh.ray_cast(Vector((d[0] * 0.6, cy + d[1] * 0.6, z)), Vector((-d[0], -d[1], 0)), 0.6)
                if hit[0] is not None:
                    R[i, j] = max(R[i, j], 0.6 - hit[3])
    for i in range(1, len(zs)):  # below the fullest point the form narrows only slowly
        R[i] = np.maximum(R[i], R[i - 1] - (0.03 if zs[i] > L["waist_z"] - 0.12 else 0.16) * step)
    for _ in range(3):
        soft = (np.roll(R, 1, 1) + 2 * R + np.roll(R, -1, 1)) / 4
        soft[1:-1] = (soft[:-2] + 2 * soft[1:-1] + soft[2:]) / 4
        R = np.maximum(soft, R - 0.004)
    fall = np.clip((zs[0] - 0.12 - zs) / 0.45, 0, 1)[:, None]  # soft uneven folds that deepen towards the hem
    wander = ang[None] + 0.10 * np.sin(zs * 7)[:, None]
    R += fall * 0.0065 * (np.sin(wander * 7 + 0.6) * 0.6 + np.sin(wander * 11 + 2.1 + 1.3 * np.sin(ang)[None]) * 0.6)
    R[0] -= 0.014  # the upper edge slips under the cloth
    R[1] -= 0.005
    R += 0.002
    P = np.stack([dirs[None, :, 0] * R, cy + dirs[None, :, 1] * R, np.repeat(zs[:, None], sectors, 1)], -1).reshape(-1, 3)
    faces = [(i * sectors + j, (i + 1) * sectors + j, (i + 1) * sectors + (j + 1) % sectors, i * sectors + (j + 1) % sectors)
             for i in range(len(zs) - 1) for j in range(sectors)]
    return collider("_sim_form", P, faces, 0.003, friction=2.0)


def upper(B, L, Me, name, material, colliders, bvhs, length_z, sleeve=1.0, ease=0.1, sleeve_ease=0.05, cuff_ease=0.04, neck="round", neck_depth=0.075,
          neck_half=0.078, flare=0.0, slit=None, cinch=0.0, fabric="cotton", h=0.0135, back_depth=0.022, sleeve_flare=0.0, settle=40, sew=46, neck_slit=0.0, slit_half=0.012):
    """Kurta, tunic, bodice or blouse. length_z: hem height; sleeve: 0..1 share of the arm to the wrist;
    ease values are added to the girths; neck: round, v, deep, boat or band; slit: height the side slits reach."""
    axis, rad = Me.arm("Left")
    # The forearm bends forward: the flat pattern gets the length that the front view hides.
    a3, e3, h3 = L["LeftArm"], L["LeftForeArm"], L["LeftHand"]
    real = float(np.linalg.norm(e3 - a3) + np.linalg.norm(h3 - e3))
    last = unit(axis[-1] - axis[-2])
    axis = np.vstack([axis, axis[-1] + last * max(real - np.linalg.norm(np.diff(axis, axis=0), axis=1).sum(), 0.001) + last * 0.06])
    rad = np.append(rad, rad[-1])
    s_arm = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(axis, axis=0), axis=1))])
    total = min(real * sleeve, s_arm[-1])
    t = np.linspace(0, total, 24)
    pts = np.stack([np.interp(t, s_arm, axis[:, k]) for k in range(2)], 1)
    r = np.interp(t, s_arm, rad)
    # Cut with the sleeves raised, like a real kurta: with the arm hanging the underarm seam would end at the waist.
    pivot = pts[0].copy()
    turn = float(np.clip(np.arctan2(pts[0, 1] - pts[-1, 1], pts[-1, 0] - pts[0, 0]) - np.radians(16), 0, np.radians(34)))
    rot = np.array([[np.cos(turn), -np.sin(turn)], [np.sin(turn), np.cos(turn)]])
    pts = pivot + (pts - pivot) @ rot.T
    d = unit(np.gradient(pts, axis=0))
    up = np.stack([-d[:, 1], d[:, 0]], 1)
    up *= np.sign(up[:, 1:2])
    q = t / max(total, 1e-6)
    e = sleeve_ease + (cuff_ease - sleeve_ease) * q + sleeve_flare * q ** 2
    half = (np.pi * r + e) / 2
    # On the shoulder the seam lies close to the skin; further down the sleeve is centred on the arm.
    centred = np.clip(q / 0.4, 0, 1)
    top_off = np.minimum(half, r * 1.02 + e * 0.3 + 0.006) * (1 - centred) + half * centred
    top = pts + up * top_off[:, None]
    low = pts - up * (2 * half - top_off)[:, None]
    neck_side_z = L["neck_base_z"] + 0.035
    n_pt = np.array([neck_half, neck_side_z + 0.012])
    joint = float(pts[0, 0])
    keep = top[:, 0] > joint * 0.98
    line = []
    for x in np.linspace(neck_half, joint, 12)[2:-1]:  # the seam follows the slope of the shoulder
        hit = B.bvh.ray_cast(Vector((x, float(L["LeftShoulder"][1]) + 0.01, 2.4)), Vector((0, 0, -1)))
        if hit[0] is not None:
            line.append([x, min(float(hit[0][2]) + 0.009, n_pt[1])])
    line = np.array([n_pt, *line, top[keep][0]])
    for _ in range(3):
        line[1:-1] = (line[:-2] + 2 * line[1:-1] + line[2:]) / 4
    shoulder_seam = np.vstack([line, top[keep][1:]])
    run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(shoulder_seam, axis=0), axis=1))])
    even = np.linspace(0, run[-1], 48)
    shoulder_seam = np.stack([np.interp(even, run, shoulder_seam[:, k]) for k in range(2)], 1)
    for _ in range(14):  # one soft line over the shoulder into the sleeve
        shoulder_seam[1:-1] = (shoulder_seam[:-2] + 2 * shoulder_seam[1:-1] + shoulder_seam[2:]) / 4
    under_z = float(L["LeftArm"][2]) - 0.10
    waist_z = float(L["waist_z"])

    def width(z):
        m = Me.torso if z > Me.crotch_z else (Me.torso | Me.legs)
        return Me.girth(max(z, Me.crotch_z - 0.15), m) / 4 + ease / 4

    zs = np.linspace(under_z, length_z, 40)
    base = np.array([width(z) for z in zs])
    for _ in range(4):
        base[1:-1] = (base[:-2] + 2 * base[1:-1] + base[2:]) / 4
    chest = base[0]
    if cinch <= 0:  # straight cut: never narrower than a little inside the chest
        base = np.maximum(base, chest * 0.96)
    low_part = np.maximum.accumulate(np.where(zs < waist_z, base, 0))
    base = np.where(zs < waist_z, np.maximum(base, low_part), base)
    base += flare * np.clip((waist_z + 0.05 - zs) / max(waist_z + 0.05 - length_z, 0.05), 0, 1) ** 1.1
    side = np.stack([base, zs], 1)
    # Underarm: where the lower sleeve edge meets the side line, eased with a curve (the gusset).
    hit = None
    for i in range(len(low)):
        w_here = np.interp(-low[i, 1], -zs, base) if low[i, 1] < under_z else base[0]
        if low[i, 0] > w_here + 0.03:
            hit = i
            break
    if hit is None:
        hit = len(low) - 2
    arm_side = low[hit:][::-1]
    below = side[side[:, 1] < low[hit, 1] - 0.045]
    if len(below) < 2:  # very short bodice: the underarm curve runs almost to the hem
        below = side[-2:]
        while hit > 1 and low[hit, 1] < below[0, 1] + 0.03:
            hit -= 1
        arm_side = low[hit:][::-1]
    corner = np.array([below[0, 0], low[hit, 1] + 0.012])
    gusset = bezier(arm_side[-1], corner, below[0], 10)
    under = np.vstack([arm_side, gusset[1:], below[1:]])
    cuff = np.vstack([top[-1], low[-1]])
    if slit is not None:
        cut = np.argmax(under[:, 1] < slit) if (under[:, 1] < slit).any() else len(under) - 1
        sewn, open_ = under[:cut + 1], under[cut:]
    else:
        sewn, open_ = under, None
    end = under[-1]
    hem = bezier(end, (end[0] * 0.5, length_z - 0.006), (0, length_z - 0.006), 12)

    def neckline(front):
        depth = neck_depth if front else back_depth
        low_pt = np.array([0.0, n_pt[1] - 0.012 - depth])
        if front and neck == "v":
            return bezier(low_pt, (neck_half * 0.55, low_pt[1] + depth * 0.45), n_pt, 14)
        if front and neck == "deep":
            return bezier(low_pt, (neck_half * 1.05, low_pt[1]), n_pt, 16)
        if front and neck_slit:  # a short opening below the round neck, a little wider at the top
            top_ = np.array([slit_half, low_pt[1] + 0.002])
            down = np.array([0.0, low_pt[1] - neck_slit])
            cut_ = np.stack([np.linspace(0, 1, 7) ** 0.8 * top_[0], np.linspace(down[1], top_[1], 7)], 1)
            return np.vstack([cut_, bezier(top_, (neck_half * 0.98, low_pt[1] + 0.001), n_pt, 13)[1:]])
        return bezier(low_pt, (neck_half * 0.98, low_pt[1] - 0.002), n_pt, 14)

    panels = []
    for front in (True, False):
        seg = [("neck", neckline(front)), ("shoulder", shoulder_seam), ("cuff", cuff), ("side", sewn)]
        if open_ is not None and len(open_) > 1:
            seg.append(("slit", open_))
        seg.append(("hem", hem))
        panels.append(panel(seg, h))
    # No cloth-on-cloth test while a bodice settles: it is slow under the arms and changes nothing one can see.
    spec = dict(fabric=fabric, cinch=cinch, sew_frames=sew, settle_frames=settle, self_collision=False, wrap=True, settle_friction=2.0,  # it must slide down over the waist, not hang on it
                hang_from=under_z if length_z < waist_z - 0.1 else None)

    raised = pts.copy()
    run_ = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(raised, axis=0), axis=1))])

    def pose(v):
        """Pattern to stance: the sleeves turn down about the shoulder, the body panel stays."""
        out_ = v.copy()
        q2 = np.stack([np.abs(v[:, 0]), v[:, 2]], 1)
        dist = np.linalg.norm(q2[:, None] - raised[None], axis=2)
        k = dist.argmin(axis=1)
        s = np.clip(run_[k] / 0.11, 0, 1)
        near_ = np.clip((half[k] + 0.06 - dist[np.arange(len(v)), k]) / 0.06, 0, 1)
        beyond = np.clip((q2[:, 0] - pivot[0]) / 0.03, 0, 1)
        a_ = -turn * (s * s * (3 - 2 * s)) * near_ * beyond
        rel = q2 - pivot
        x_ = pivot[0] + rel[:, 0] * np.cos(a_) - rel[:, 1] * np.sin(a_)
        out_[:, 0] = np.where(v[:, 0] < 0, -x_, x_)
        out_[:, 2] = pivot[1] + rel[:, 0] * np.sin(a_) + rel[:, 1] * np.cos(a_)
        return out_

    spec["pose"] = pose

    def tube(flat, out_, nf):
        """Sleeves begin as round tubes about the hanging arm; only the body of the garment is laid on flat."""
        out_ = out_.copy()
        fine = np.linspace(0, total, 140)
        line_ = np.stack([np.interp(fine, t, pts[:, c]) for c in range(2)], 1)
        up_ = np.stack([np.interp(fine, t, up[:, c]) for c in range(2)], 1)
        half_, off_, ease_ = np.interp(fine, t, half), np.interp(fine, t, top_off), np.interp(fine, t, e)
        turn_ = np.linspace(-np.pi, np.pi, 49)
        for sign, side_ in ((1.0, "Left"), (-1.0, "Right")):
            a_, e_, h_ = (np.asarray(L[side_ + k], np.float64) for k in ("Arm", "ForeArm", "Hand"))
            upper_, fore_ = np.linalg.norm(e_ - a_), np.linalg.norm(h_ - e_)
            mask = B.visible & (B.weights(side_ + "Arm", side_ + "ForeArm", side_ + "Hand") > 0.5)
            stations = np.linspace(0, total, 26)
            mids, ups, fwds, radii, shift = [], [], [], [], np.zeros(3)
            for s in stations:
                c = a_ + (e_ - a_) * s / upper_ if s < upper_ else e_ + (h_ - e_) * (s - upper_) / fore_
                bend = np.clip((s - upper_) / 0.05 * 0.5 + 0.5, 0, 1)
                d_ = unit(unit(e_ - a_) * (1 - bend) + unit(h_ - e_) * bend)
                u_ = np.array([-d_[2], 0.0, d_[0]])
                u_ = unit(u_ * (np.sign(u_[2]) if abs(u_[2]) > 1e-6 else 1.0))
                f_ = np.cross(d_, u_)
                f_ = unit(f_ * -np.sign(f_[1]))
                dirs = np.cos(turn_)[:, None] * u_ + np.sin(turn_)[:, None] * f_
                radius = radii[-1] if radii else np.full(len(turn_), 0.05)
                if s <= upper_ + fore_:
                    ring = Me.cut(mask, (B.world - c) @ d_) - c
                    ring = ring[np.linalg.norm(ring, axis=1) < 0.12]
                    if len(ring) > 4:
                        shift = u_ * (((ring @ u_).max() + (ring @ u_).min()) / 2) + f_ * (((ring @ f_).max() + (ring @ f_).min()) / 2)
                        radius = ((ring - shift) @ dirs.T).max(axis=0)
                mids.append(c + shift)
                ups.append(u_)
                fwds.append(f_)
                radii.append(radius)
            mids, ups, fwds, radii = map(np.array, (mids, ups, fwds, radii))
            for arr in (mids, radii):
                for _ in range(3):
                    arr[1:-1] = (arr[:-2] + 2 * arr[1:-1] + arr[2:]) / 4
            ids = np.flatnonzero(flat[:, 0] * sign > pivot[0] - 0.02)
            q2 = np.stack([np.abs(flat[ids, 0]), flat[ids, 1]], 1)
            k = np.linalg.norm(q2[:, None] - line_[None], axis=2).argmin(axis=1)
            s = fine[k]
            u = (((q2 - line_[k]) * up_[k]).sum(1) - off_[k] + half_[k]) / half_[k]
            w = np.clip((s - 0.05) / 0.09, 0, 1)
            w = w * w * (3 - 2 * w) * np.clip((u + 1.6) / 0.5, 0, 1)
            ang = (1 - np.clip(u, -1, 1)) * np.pi / 2 * np.where(ids < nf, 1.0, -1.0)
            at_ = s / total * (len(stations) - 1)
            i = np.clip(np.floor(at_).astype(int), 0, len(stations) - 2)
            f = (at_ - i)[:, None]
            g_ = (ang + np.pi) / (2 * np.pi) * 48
            j = np.clip(np.floor(g_).astype(int), 0, 47)
            y_ = (g_ - j)[:, None]
            rr = (radii[i, j][:, None] * (1 - y_) + radii[i, j + 1][:, None] * y_) * (1 - f)
            rr = rr + (radii[i + 1, j][:, None] * (1 - y_) + radii[i + 1, j + 1][:, None] * y_) * f
            rr = rr + (ease_[k] / np.pi)[:, None] + 0.003
            u3, f3 = ups[i] * (1 - f) + ups[i + 1] * f, fwds[i] * (1 - f) + fwds[i + 1] * f
            p = mids[i] * (1 - f) + mids[i + 1] * f + (np.cos(ang)[:, None] * u3 + np.sin(ang)[:, None] * f3) * rr
            out_[ids] = out_[ids] * (1 - w[:, None]) + p * w[:, None]
        return out_

    if sleeve > 0.2:
        spec["tube"] = tube

    def shrink(v):
        return np.exp(-((v[:, 2] - waist_z) / 0.055) ** 2)

    form = None
    if cinch <= 0 and length_z < waist_z - 0.1:
        form = dummy_form(B, L, bvhs, under_z - 0.02, length_z - 0.05)
        colliders, bvhs = [colliders[0], form], [bvhs[0], *bvhs[1:], obj_bvh(form)]
    g = sew_panels(B, name, panels[0], panels[1], ["shoulder", "side"], material, colliders, spec, bvhs, Me.y_front - 0.035, Me.y_back + 0.035,
                   shrink_fn=shrink if cinch else None)
    if form is not None:
        remove([form])
    g.kind = "upper"
    g.slit_top = neck_slit + 0.002 if neck_slit else None
    limit = float(low[hit, 1])

    def trunk(obj):
        """Which vertices of the finished garment belong to the body and not to a sleeve (from their place in the pattern)."""
        uv = np.zeros((len(obj.data.vertices), 2))
        for loop, tex in zip(obj.data.loops, obj.data.uv_layers.active.data):
            uv[loop.vertex_index] = tex.uv
        lo_, size_ = np.asarray(g.frame["lo"]), np.asarray(g.frame["size"])
        x = (uv[:, 0] - 0.01) / 0.98 * size_[0] + lo_[0]
        z = (uv[:, 1] - np.where(uv[:, 1] > 0.5, 0.51, 0.01)) / 0.48 * size_[1] + lo_[1]
        return (z < limit - 0.02) & (np.abs(x) < np.interp(-z, -zs, base) + 0.02)

    g.trunk = trunk
    deep = under_z - 0.04
    corner_ = np.array([joint * 0.93, np.interp(joint * 0.93, shoulder_seam[:, 0], shoulder_seam[:, 1]) + 0.03])
    line = bezier(corner_, (corner_[0] - 0.012, deep + 0.004), (float(np.interp(-deep, -zs, base)) + 0.02, deep), 40)

    def rings(near):
        """The closed loops of points in a table of neighbours."""
        left, loops = set(near), []
        while left:
            loop = [left.pop()]
            while True:
                step = [n for n in near[loop[-1]] if n in left]
                if not step:
                    break
                loop.append(step[0])
                left.discard(step[0])
            if len(loop) > 12 and loop[0] in near[loop[-1]]:
                loops.append(loop)
        return loops

    def cut_armholes():
        """Take the sleeves off to make a vest: cut the finished garment along a curve of the pattern."""
        from mathutils import kdtree  # pylint: disable=import-outside-toplevel
        obj = g.obj
        mesh = bmesh.new()
        mesh.from_mesh(obj.data)
        uv = mesh.loops.layers.uv.active
        lo_, size_ = np.asarray(g.frame["lo"]), np.asarray(g.frame["size"])

        def beyond(uvs):
            """Distance in the pattern past the line of the armhole; positive on the sleeve."""
            u, v = uvs
            x = abs((u - 0.01) / 0.98 * size_[0] + lo_[0])
            z = (v - (0.51 if v > 0.5 else 0.01)) / 0.48 * size_[1] + lo_[1]
            return x - float(np.interp(z, line[::-1, 1], line[::-1, 0]) if z > deep else np.interp(-z, -zs, base) + 0.02)

        before = {e for e in mesh.edges if e.is_boundary}
        side_ = {v: beyond(v.link_loops[0][uv].uv) for v in mesh.verts if v.link_loops}
        cuts = set()
        for e in list(mesh.edges):  # a clean line through the cloth, not along its triangles
            a_, b_ = e.verts
            fa, fb = side_.get(a_, 0.0), side_.get(b_, 0.0)
            if fa * fb >= 0:
                continue
            t_ = fa / (fa - fb)
            if min(t_, 1 - t_) < 0.12:  # the line passes next to a corner: take the corner
                v = a_ if t_ < 0.5 else b_
                side_[v] = 0.0
                cuts.add(v)
                continue
            rim_ = e in before
            new_edge, v = bmesh.utils.edge_split(e, a_, t_)
            side_[v] = 0.0
            cuts.add(v)
            if rim_:
                before.update((e, new_edge))
        for face in list(mesh.faces):
            on = [v for v in face.verts if v in cuts]
            if len(on) == 2 and not any(set(e.verts) == set(on) for e in face.edges):
                bmesh.utils.face_split(face, on[0], on[1])
        gone = [face for face in mesh.faces if np.mean([side_.get(v, 0.0) for v in face.verts]) > 0]
        bmesh.ops.delete(mesh, geom=gone, context="FACES")
        bmesh.ops.triangulate(mesh, faces=[face for face in mesh.faces if len(face.verts) > 4])
        left, scraps = set(mesh.faces), []
        while left:  # small flaps caught in the side seam are cut off as well
            patch = [left.pop()]
            for face in patch:
                for e in face.edges:
                    if len(e.link_faces) == 2:
                        for other in e.link_faces:
                            if other in left:
                                left.discard(other)
                                patch.append(other)
            if len(patch) < 60:
                scraps += patch
        bmesh.ops.delete(mesh, geom=scraps, context="FACES")
        rim = {e for e in mesh.edges if e.is_boundary and e not in before}
        todo = list(rim)
        while todo:  # the old open edge under the arm belongs to the same hole
            for v in todo.pop().verts:
                for e in v.link_edges:
                    if e.is_boundary and e not in rim:
                        rim.add(e)
                        todo.append(e)
        near = {}
        for e in rim:
            for a_, b_ in ((e.verts[0], e.verts[1]), (e.verts[1], e.verts[0])):
                near.setdefault(a_, []).append(b_)
        near = {v: n for v, n in near.items() if len(n) == 2}
        for _ in range(8):
            new = {v: v.co * 0.5 + (n[0].co + n[1].co) * 0.25 for v, n in near.items()}
            for v, co in new.items():
                v.co = co
        was = [v.co.copy() for v in mesh.verts]
        edge = {v for v in mesh.verts if v.is_boundary}
        for _ in range(3):  # the folded hems stay as they are
            edge |= {e.other_vert(v) for v in edge for e in v.link_edges}
        inner = [v for v in mesh.verts if v not in edge and v.link_edges]
        for _ in range(14):  # stiff cloth: small folds that the sleeve pushed into the front are pressed out
            new = [v.co * 0.5 + sum((e.other_vert(v).co for e in v.link_edges), Vector()) * (0.5 / len(v.link_edges)) for v in inner]
            for v, co in zip(inner, new):
                v.co = co
        # Only the body counts here: the open top edge of a skirt below would pull dents into the vest.
        ribs = mesh_bvh(B.world, [p for p in B.polys if all(Me.torso[i] and B.visible[i] for i in p)])
        for v, co in zip(inner, clear_of(np.array([v.co[:] for v in inner]), [ribs], 0.005)):
            v.co = co
        # The sleeve left spare cloth in folds round the hole. The edge becomes one smooth closed curve, and the cloth
        # beside it is laid flat up to that curve.
        low = min(v.co.z for v in near)
        for loop in rings(near):
            wave = np.fft.rfft(np.array([v.co[:] for v in loop]), axis=0)
            wave *= np.exp(-(np.arange(len(wave)) / 4.0) ** 4)[:, None]
            for v, co in zip(loop, clear_of(np.fft.irfft(wave, len(loop), axis=0), [ribs], 0.012)):
                v.co = v.co.lerp(Vector(co), float(np.clip((low + 0.20 - v.co.z) / 0.08, 0, 1)))  # the shoulders lie well already
        hems = {v for e in before - rim if e.is_valid for v in e.verts}
        reach = kdtree.KDTree(len(near))
        for i, v in enumerate(near):
            reach.insert(v.co, i)
        reach.balance()
        share = {}
        for v in mesh.verts:
            if v not in near and v not in hems and v.link_edges:
                k = float(np.clip((0.12 - reach.find(v.co)[2]) / 0.07, 0, 1)) * float(np.clip((low + 0.17 - v.co.z) / 0.06, 0, 1))
                if k > 0:
                    share[v] = 0.5 * k
        keys = list(share)
        for turn in range(120):
            new = [v.co * (1 - share[v]) + sum((e.other_vert(v).co for e in v.link_edges), Vector()) * (share[v] / len(v.link_edges)) for v in keys]
            if turn % 10 == 9:
                new = clear_of(np.array([co[:] for co in new]), [ribs], 0.012)
            for v, co in zip(keys, new):
                v.co = co
        moved = np.array([v.co[:] for v in mesh.verts]) - np.array([c[:] for c in was])
        tree = kdtree.KDTree(len(was))
        for i, co in enumerate(was):
            tree.insert(co, i)
        tree.balance()
        for key, points in g.cloth.items():  # buttons and bands sewn on later follow the cloth
            found = [tree.find(Vector(p)) for p in points]
            g.cloth[key] = np.array([p + moved[n] if d < 0.012 else p for p, (_, n, d) in zip(points, found)])
        mesh.to_mesh(obj.data)
        mesh.free()
        obj.data.update()
        print(f"[cloth] armholes cut: {len(gone)} faces and {len(scraps)} of loose flaps, rim of {len(rim)} edges")

    g.cut_armholes = cut_armholes
    return g


def trousers(B, L, Me, name, material, colliders, bvhs, hem_z, waist_z=None, ease_thigh=0.12, ease_knee=0.1, ease_hem=0.07, fabric="cotton", h=0.014,
             drop=0.035, settle=36, sew=44, gather=0.0, swags=0.0, seed=5):
    """Pyjama or dhoti-cut legs from the waist to hem_z. The ease values are added to the leg girths. gather is spare
    length: the legs are cut that much longer and pushed up to hem_z, so they fall in swags over the calf (dhoti, churidar)."""
    waist_z = float(L["waist_z"]) - 0.02 if waist_z is None else waist_z
    crotch = Me.crotch_z - drop
    knee = float(L["knee_z"])
    low_cut = hem_z - gather
    bend_z = max(knee, hem_z + 0.14)

    def worn(z):  # height on the leg of a height in the pattern
        return np.where(z < bend_z, bend_z - (bend_z - z) * (bend_z - hem_z) / (bend_z - low_cut), z)

    zs = np.linspace(crotch, low_cut, 30)
    half = []
    for z in worn(zs):
        g, _ = Me.leg_girth(z)
        e = np.interp(-z, [-crotch, -knee, -max(hem_z, 0.02)], [ease_thigh, ease_knee, ease_hem])
        half.append((g + e) / 4)
    half = np.array(half)
    for _ in range(3):
        half[1:-1] = (half[:-2] + 2 * half[1:-1] + half[2:]) / 4
    leg_x = np.array([Me.leg_girth(z)[1][0] for z in worn(zs)])
    centre = np.maximum(leg_x, half + 0.012 + 0.02 * np.clip((crotch - zs) / 0.2, 0, 1))
    outer, inner = np.stack([centre + half, zs], 1), np.stack([centre - half, zs], 1)
    zt = np.linspace(waist_z, crotch, 14)[:-1]
    hips = np.array([Me.girth(z, Me.torso | Me.legs) / 4 + ease_thigh / 4 for z in zt])
    hips = np.maximum.accumulate(hips)
    blend = np.clip((waist_z - zt) / (waist_z - crotch), 0, 1) ** 2
    hips = hips * (1 - blend) + np.maximum(hips, outer[0, 0]) * blend
    side = np.vstack([np.stack([hips, zt], 1), outer])
    waist = np.array([[0, waist_z], [hips[0], waist_z]])
    hem = np.vstack([outer[-1], inner[-1]])
    inseam = np.vstack([inner[::-1], [[0.0, crotch + 0.012]]])
    # The outline closes along the centre line (x = 0) from the crotch to the waist by mirroring.
    seg = [("waist", waist), ("side", side), ("hem", hem), ("inseam", inseam)]
    front, back = panel(seg, h), panel(seg, h)
    ring = gar.waist_ring(B, waist_z, 0.005, bones=("Hips", "Spine", "Spine1"), smooth=2)

    def fit(v):  # draw the waistband onto the body (drawstring)
        out = v.copy()
        c = ring[:, :2].mean(axis=0)
        ang_r = np.arctan2(ring[:, 1] - c[1], ring[:, 0] - c[0])
        order = np.argsort(ang_r)
        rr = np.linalg.norm(ring[:, :2] - c, axis=1)
        ang = np.arctan2(v[:, 1] - c[1], v[:, 0] - c[0])
        target = np.interp(ang, ang_r[order], rr[order], period=2 * np.pi)
        top = v[:, 2].max()
        k = np.clip(1 - (top - v[:, 2]) / 0.05, 0, 1)
        cur = np.linalg.norm(v[:, :2] - c, axis=1)
        new = cur * (1 - k) + np.minimum(cur, target) * k
        out[:, :2] = c + (v[:, :2] - c) * (new / np.maximum(cur, 1e-6))[:, None]
        out[:, 2] += (waist_z - top) * np.clip(1 - (top - v[:, 2]) / 0.30, 0, 1)  # pulled back up from where it slid to
        if gather:
            low = v[:, 2].min()
            q = np.clip(1 - (v[:, 2] - low) / (bend_z + 0.06 - low), 0, 1)
            out[:, 2] += (hem_z - low) * q
            out[:, :2] += np.random.default_rng(3).normal(0, 0.0015, (len(v), 2)) * q[:, None]
        return out

    def pin(v):
        p = np.clip(1 - (v[:, 2].max() - v[:, 2]) / 0.022, 0, 1)
        if gather:
            p = np.maximum(p, np.clip(1 - (v[:, 2] - v[:, 2].min()) / 0.02, 0, 1))
        return p

    # Each leg starts as a round tube about the leg, the seat as a tube about the hips.
    levels = np.linspace(hem_z, waist_z, 40)
    turn = np.linspace(-np.pi, np.pi, 49)
    rays = np.stack([np.cos(turn), np.sin(turn)], 1)

    def tube(mask, z, ease):
        pts = Me.cut(mask, B.world[:, 2] - z)[:, :2]
        mid = (pts.min(axis=0) + pts.max(axis=0)) / 2
        return np.append(mid, 0), ((pts - mid) @ rays.T).max(axis=0) + ease / (2 * np.pi) + 0.003

    legs = {}
    for side_ in (1, -1):
        mask = Me.legs & (B.world[:, 0] * side_ > 0)
        rows_ = [tube(mask, float(min(z, Me.crotch_z - 0.02)), np.interp(-z, [-crotch, -knee, -max(hem_z, 0.02)], [ease_thigh, ease_knee, ease_hem])) for z in levels]
        legs[side_] = (np.array([r[0] for r in rows_]), np.array([r[1] for r in rows_]))
    rows_ = [tube(Me.torso | Me.legs, float(max(z, Me.crotch_z - 0.03)), ease_thigh) for z in levels]
    seat = (np.array([r[0] for r in rows_]), np.array([r[1] for r in rows_]))

    def around(table, z, ang):
        centres, radii = table
        f = np.clip((z - levels[0]) / (levels[1] - levels[0]), 0, len(levels) - 1.001)
        i, t_ = np.floor(f).astype(int), f - np.floor(f)
        c_ = centres[i] * (1 - t_)[:, None] + centres[i + 1] * t_[:, None]
        g_ = (ang + np.pi) / (2 * np.pi) * 48
        j, s_ = np.clip(np.floor(g_).astype(int), 0, 47), g_ - np.floor(g_)
        r = (radii[i, j] * (1 - s_) + radii[i, j + 1] * s_) * (1 - t_) + (radii[i + 1, j] * (1 - s_) + radii[i + 1, j + 1] * s_) * t_
        return np.stack([c_[:, 0] + np.cos(ang) * r, c_[:, 1] + np.sin(ang) * r, z], 1)

    def rounded(flat2, front_):
        x, z = np.asarray(flat2)[:, 0], np.asarray(flat2)[:, 1]
        zb = worn(z)
        sign = -1.0 if front_ else 1.0
        w_ = np.interp(-z, -side[:, 1], side[:, 0])
        u_ = np.clip(x / w_, -1, 1)
        out = around(seat, zb, sign * (np.pi / 2 - u_ * np.pi / 2))
        k = np.clip((crotch + 0.02 - z) / 0.09, 0, 1)
        k = k * k * (3 - 2 * k)
        for side_ in (1, -1):
            m = (x * side_ > 0) & (k > 0)
            if m.any():
                mid, hw = np.interp(-z[m], -zs, centre), np.interp(-z[m], -zs, half)
                u_ = np.clip((x[m] * side_ - mid) / hw, -1, 1) * side_
                leg = around(legs[side_], zb[m], sign * (np.pi / 2 - u_ * np.pi / 2))
                out[m] = out[m] * (1 - k[m])[:, None] + leg * k[m][:, None]
        return out

    if gather:  # the long legs pass over the feet before they are pushed up
        shin = B.world[:, 2] > hem_z - 0.02
        bvhs = [mesh_bvh(B.world, [p for p in B.polys if all(shin[i] and B.visible[i] for i in p)]), *bvhs[1:]]
    rng_ = np.random.default_rng(seed)
    a_, b_ = rng_.uniform(0, 6.28, 2)

    def folds(v):
        """Where the hanging folds of a dhoti run, from the outside of the knee down to the inside of the ankle:
        (level line, how strong, centre of the leg) for every point."""
        line, much, mid = np.zeros(len(v)), np.zeros(len(v)), v[:, :2].copy()
        for side_ in (1, -1):
            centres = legs[side_][0]
            m = np.flatnonzero((v[:, 0] * side_ > 0) & (v[:, 2] < crotch - 0.03))
            if not len(m):
                continue
            z = v[m, 2]
            mid[m] = np.stack([np.interp(z, levels, centres[:, k]) for k in range(2)], 1)
            rel = v[m, :2] - mid[m]
            ang = np.arctan2(rel[:, 1], rel[:, 0] * side_)  # 0 outside, pi inside, minus in front
            across = (1 - np.cos(ang)) / 2
            q = z + 0.30 * across - 0.07 * np.sin(np.pi * across) + 0.010 * np.sin(2 * ang + a_ + side_)
            line[m] = q + 0.012 * np.sin(3 * ang + 8 * z + b_) + (3.1 if side_ < 0 else 0)
            much[m] = (0.72 + 0.28 * np.sin(3 * ang + 9 * z + a_)) * np.clip((crotch - 0.03 - z) / 0.12, 0, 1) * np.clip((z - hem_z - 0.004) / 0.03, 0, 1)
        return line, much, mid

    def drape(v):
        out = v.copy()
        line, much, mid = folds(v)
        rel = v[:, :2] - mid
        r_ = np.maximum(np.linalg.norm(rel, axis=1), 1e-4)
        ridge, size, _ = swag_folds(line, SWAG_PITCH, b_)
        for side_ in (1, -1):
            m = np.flatnonzero((v[:, 0] * side_ > 0) & (v[:, 2] < crotch - 0.03))
            if len(m):
                z = v[m, 2]
                even = np.clip((crotch - 0.05 - z) / 0.10, 0, 1) * np.clip((z - hem_z) / 0.05, 0, 1)
                ang = np.arctan2(rel[m, 1], rel[m, 0] * side_)
                out[m, :2] += rel[m] / r_[m, None] * ((even_radius(z, ang, r_[m]) - r_[m]) * 0.9 * even)[:, None]
        out[:, :2] += rel / r_[:, None] * (swags * ridge * size * much)[:, None]
        return out

    spec = dict(fabric=fabric, sew_frames=sew, settle_frames=settle, friction=1.0, wrap=rounded, drape=drape if swags else None)
    g = sew_panels(B, name, front, back, ["side", "inseam"], material, colliders, spec, bvhs, Me.y_front - 0.02, Me.y_back + 0.05,
                   pin_fn=pin, waist_fit=fit)
    g.kind = "trousers"
    if swags:
        g.folds = (*folds(coords(g.obj))[:2], SWAG_PITCH, b_, swags)
    return g


# --------------------------------------------------------------------------- tubes and lengths of cloth

def skirt(B, L, Me, name, material, colliders, bvhs, top_z, hem_z, top_girth, hem_girth, pleats=36, fabric="cotton", h=0.016, extra=0.012, frames=60,
          front_pleats=False, open_front=False, self_collision=True, base=None, petals=None, swags=0.0, seed=5, flutes=0.0, tuck=None):
    """Gathered tube from the waist. top_girth/hem_girth: cloth length around the top and hem (metres).
    front_pleats bunches the fullness at the centre front (sari, dhoti front). petals=(rise, width in radians): the hem climbs
    in a curve to the middle in front and behind (wrapped dhoti); swags: depth of the folds hanging from hip to middle; flutes: depth of the
    standing pleats of a gathered skirt at the hem, which the simulation lets fall flat."""
    cols = max(48, int(hem_girth / h))
    rows = max(6, int((top_z - hem_z) / h))
    ring = base if base is not None else gar.waist_ring(B, top_z, extra, smooth=3)
    fingers = [f"{s}Hand{f}{i}" for s in ("Left", "Right") for f in ("Thumb", "Index", "Middle", "Ring", "Pinky") for i in (1, 2, 3)]
    limbs = B.weights("LeftArm", "RightArm", "LeftForeArm", "RightForeArm", "LeftHand", "RightHand", *fingers) > 0.4
    from mathutils import kdtree  # pylint: disable=import-outside-toplevel
    seen = np.flatnonzero(B.visible)
    near = kdtree.KDTree(len(seen))
    for i in seen:
        near.insert(Vector(B.world[i]), int(i))
    near.balance()

    def reach_in(bvh, start, d):
        """Distance to the first thing under the skirt that is not an arm hanging beside it."""
        gone = 0.0
        for _ in range(8):
            hit = bvh.ray_cast(start + d * gone, d, 0.6 - gone)
            if hit[0] is None:
                return None
            gone += hit[3]
            if not limbs[near.find(hit[0])[1]]:
                return gone
            gone += 0.002
        return None

    c = ring[:, :2].mean(axis=0)
    ang_r = np.arctan2(ring[:, 1] - c[1], ring[:, 0] - c[0])
    order = np.argsort(ang_r)
    rr = np.linalg.norm(ring[:, :2] - c, axis=1)
    u = np.arange(cols) / cols
    if front_pleats:  # more cloth per degree around -90 degrees (the front)
        dens = 1 + 5.5 * np.exp(-((u - 0.5) / 0.075) ** 2)
        warp = np.cumsum(1 / dens)
        ang = warp / warp[-1] * 2 * np.pi + np.pi / 2
        local = dens / dens.mean()
    else:
        ang = u * 2 * np.pi + np.pi / 2
        local = np.ones(cols)
    r0 = np.interp((ang + np.pi) % (2 * np.pi) - np.pi, ang_r[order], rr[order], period=2 * np.pi)
    verts = np.empty((rows + 1, cols, 3))
    rng = np.random.default_rng(len(name) + cols)
    jitter = np.interp(u * pleats, np.arange(pleats + 1), np.append(rng.normal(0, 0.35, pleats), 0))
    phase = u * pleats * 2 * np.pi + jitter
    low = np.full(cols, float(hem_z))
    if petals:
        side = np.abs(np.arcsin(np.clip(np.cos(ang), -1, 1)))  # angle away from the middle, in front and behind
        low = low + petals[0] * np.clip(1 - side / petals[1], 0, 1) ** 1.35
    for k in range(rows + 1):
        t = k / rows
        want = top_girth + (hem_girth - top_girth) * t
        spread = 1 + (0.18 * hem_girth / max(top_girth, 0.1)) * t
        radius = r0 * spread + 0.02 * t
        if k:
            under = np.zeros(cols)
            for j, a in enumerate(ang):
                d = Vector((math.cos(a), math.sin(a), 0.0))
                start = Vector((c[0], c[1], top_z + (low[j] - top_z) * t)) + d * 0.6
                for bvh in bvhs:
                    gone = reach_in(bvh, start, -d)
                    if gone is not None:
                        under[j] = max(under[j], 0.6 - gone)
            under = np.where(under > r0 + 0.27, 0, under)  # hands and sleeves
            for _ in range(8):
                under = np.maximum(under, (np.roll(under, 1) + 2 * under + np.roll(under, -1)) / 4)
            ease_in = min(1.0, k / 4)
            widest = np.maximum(widest, (under + 0.006) * ease_in)
            radius = np.maximum(radius, widest)
        else:
            widest = np.zeros(cols)
        lo, hi = 0.0, 0.2
        for _ in range(22):
            amp = (lo + hi) / 2
            r = radius + amp * local ** 0.6 * (1 + np.sin(phase))
            p = np.stack([np.cos(ang) * r, np.sin(ang) * r], 1)
            length = np.linalg.norm(p - np.roll(p, 1, 0), axis=1).sum()
            lo, hi = (amp, hi) if length < want else (lo, amp)
        verts[k, :, :2] = c + p
        verts[k, :, 2] = top_z + (low - top_z) * t
    v = verts.reshape(-1, 3)
    faces, luv = [], []
    for k in range(rows):
        for s in range(cols):
            if open_front and s == cols // 2:
                continue
            a, b = k * cols + s, k * cols + (s + 1) % cols
            faces.append([a, a + cols, b + cols, b])
            u0, u1, v0, v1 = s / cols, (s + 1) / cols, 1 - k / rows, 1 - (k + 1) / rows
            luv.append([(u0, v0), (u0, v1), (u1, v1), (u1, v0)])
    pin = np.zeros(len(v))
    pin[:cols] = 1.0
    pin[cols:2 * cols] = 0.6
    out = v.copy()
    if frames:  # 0: pleats laid by hand hang as they were folded, a free fall would swing them to one side
        out = simulate(v, faces, colliders, frames, fabric, gravity=1.0, pin=pin, self_collision=self_collision, quality=7, friction=1.0)
    out = smooth_verts(out, faces, 1, 0.3)
    if rows > 16 and not front_pleats:  # the hem hangs on in the line of the cloth above it instead of curling up
        net = out.reshape(rows + 1, cols, 3)
        drop, at = 6, rows - 6
        run = net[at] - net[at - 6]
        for _ in range(3):
            run = (np.roll(run, 1, 0) + 2 * run + np.roll(run, -1, 0)) / 4
        run = unit(run)
        step = np.linalg.norm(np.diff(verts, axis=0), axis=2)[at:].mean(axis=0)
        for i in range(1, drop + 1):
            w_ = min(1.0, i / 3)
            net[at + i] = net[at + i] * (1 - w_) + (net[at] + run * (step * i)[:, None]) * w_
        out = net.reshape(-1, 3)
    if flutes:
        rel = out[:, :2] - c
        r_ = np.maximum(np.linalg.norm(rel, axis=1), 1e-4)
        turn = np.tile(u * pleats, rows + 1)
        deep = rng.uniform(0.35, 1.3, pleats + 1)
        deep[-1] = deep[0]
        wave = np.sin(2 * np.pi * turn + np.tile(jitter, rows + 1)) + 0.3 * np.sin(4 * np.pi * turn + 1.1)
        fall = np.repeat(np.linspace(0, 1, rows + 1), cols)
        out[:, :2] += rel / r_[:, None] * (flutes * wave * np.interp(turn, np.arange(pleats + 1), deep) * np.clip(0.25 + 0.9 * fall, 0, 1) * np.clip(fall / 0.06, 0, 1))[:, None]
    if tuck:  # a dhoti gathers in below the knee: (share of the width left at the hem, height where it starts)
        fall = np.clip((tuck[1] - out[:, 2]) / max(tuck[1] - hem_z, 1e-3), 0, 1)
        out[:, :2] = c + (out[:, :2] - c) * (1 - (1 - tuck[0]) * fall ** 1.6)[:, None]
    if swags:
        a, b = rng.uniform(0, 6.28, 2)

        def folds(v):
            """Level line and strength of the folds that fan out from the waist and level off at the hip."""
            rel_ = v[:, :2] - c
            out_ = np.abs(rel_[:, 0]) / np.maximum(np.linalg.norm(rel_, axis=1), 1e-4)  # 0 at the middle, 1 at the side
            turn = np.arctan2(rel_[:, 1], rel_[:, 0])
            q = v[:, 2] + 0.36 * np.sin(out_ * np.pi / 2) ** 1.25 + 0.016 * np.sin(3 * turn + a) + 0.012 * np.sin(5 * turn + 9 * v[:, 2] + b)
            foot = np.interp((turn - np.pi / 2) / (2 * np.pi) % 1.0, u, low, period=1.0)
            much = np.clip(0.25 + 1.1 * out_, 0, 1) * (0.72 + 0.28 * np.sin(4 * turn + 7 * v[:, 2] + a))
            return q, much * np.clip((top_z - 0.06 - v[:, 2]) / 0.12, 0, 1) * np.clip((v[:, 2] - foot) / 0.03, 0, 1)

        line, much = folds(out)
        rel = out[:, :2] - c
        ridge, size, _ = swag_folds(line, SWAG_PITCH, b + seed)
        out[:, :2] += rel / np.maximum(np.linalg.norm(rel, axis=1), 1e-4)[:, None] * (swags * ridge * size * much)[:, None]
    out = clear_of(clear_of(out, bvhs[:1], 0.009), bvhs, 0.0035) if swags else clear_of(out, bvhs, 0.0035)  # wide folds need room over the calf
    out, faces, luv = hem_fold(out, faces, luv)
    obj = build_object(name, out, faces, luv, material, B.coll)
    g = Garment(obj, None, dict(size=np.array([(top_girth + hem_girth) / 2, top_z - hem_z])), "skirt")
    if swags:
        g.folds = (*folds(coords(obj)), SWAG_PITCH, b + seed, swags)
    return g


def taut(verts, laid):
    """Stretch the laid rows of a strip straight over the hollows of the body in front: cloth laid into the hollow under
    the chest is too long and slides down into a bunch at the waist. Changes verts (rows x columns x 3) in place."""
    rows = np.flatnonzero(laid)
    run = max(np.split(rows, np.flatnonzero(np.diff(rows) > 1) + 1), key=len)
    y, before = verts[run, :, 1].copy(), np.linalg.norm(np.diff(verts[run], axis=0), axis=2).sum(0)
    for _ in range(1500):
        y[1:-1] = np.minimum(y[1:-1], (y[:-2] + y[2:]) / 2)
    verts[run, :, 1] = y
    after = np.linalg.norm(np.diff(verts[run], axis=0), axis=2).sum(0)
    print(f"[cloth] strip: {len(run)} rows stretched over hollows, up to {(before - after).max() * 1000:.0f} mm of slack taken out")


def strip(B, name, path, across, width, material, colliders, bvhs, gather=0.4, pleats=5, fabric="cotton", h=0.016, frames=50, pin=None, normal=None,
          self_collision=True, lift=0.0, gather_ends=None, press=0.0, lay=None):
    """Length of cloth laid along `path` (K x 3) with `across` directions, `width` wide when flat and pleated
    down to width * gather. gather_ends: (start, end) gather at the two ends (they fan out). pin(s, u) -> weight.
    press: how high (metres) the folds may stand where the cloth crosses its highest point, a shoulder.
    lay(point of the path, u) -> (points, normals) of a row that lies on the body instead of straight across, or None."""
    path = np.asarray(path, np.float64)
    s_src = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    length = s_src[-1]
    rows = max(8, int(length / h))
    cols = max(8, int(width / h))
    s = np.linspace(0, 1, rows + 1)
    p = np.stack([np.interp(s * length, s_src, path[:, k]) for k in range(3)], 1)
    a = np.stack([np.interp(s * length, s_src, np.asarray(across, np.float64)[:, k]) for k in range(3)], 1)
    t = unit(np.gradient(p, axis=0))
    a = unit(a - t * (a * t).sum(1)[:, None])
    n = np.cross(a, t) if normal is None else unit(np.stack([np.interp(s * length, s_src, np.asarray(normal)[:, k]) for k in range(3)], 1))
    g = np.full(rows + 1, float(gather))
    if gather_ends:
        g = np.interp(s, [0, 0.3, 0.7, 1], [gather_ends[0], gather, gather, gather_ends[1]])
    u = np.linspace(-0.5, 0.5, cols + 1)
    verts = np.empty((rows + 1, cols + 1, 3))
    laid = np.zeros(rows + 1, bool)
    for i in range(rows + 1):
        w = width * g[i]
        row = lay(p[i], u) if lay else None
        laid[i] = row is not None
        if row is not None:
            w = float(np.linalg.norm(np.diff(row[0], axis=0), axis=1).sum())
        lo, hi = 0.0, 0.12
        x = u * w
        for _ in range(20):  # pleat depth that keeps the full cloth width
            amp = (lo + hi) / 2
            y = amp * (1 - np.cos((u + 0.5) * pleats * 2 * np.pi)) / 2
            ln = np.hypot(np.diff(x), np.diff(y)).sum()
            lo, hi = (amp, hi) if ln < width else (lo, amp)
        verts[i] = p[i] + a[i] * x[:, None] + n[i] * (y + lift)[:, None] if row is None else row[0] + row[1] * (y + lift)[:, None]
    if laid.sum() > 3:
        taut(verts, laid)
    v = verts.reshape(-1, 3)
    c = cols + 1
    faces, luv = [], []
    for i in range(rows):
        for j in range(cols):
            faces.append([i * c + j, i * c + j + 1, (i + 1) * c + j + 1, (i + 1) * c + j])
            u0, u1, v0, v1 = j / cols, (j + 1) / cols, i / rows, (i + 1) / rows
            luv.append([(u0, v0), (u1, v0), (u1, v1), (u0, v1)])
    ps, pu = np.repeat(s, c), np.tile(u + 0.5, rows + 1)
    weights = pin(ps, pu, v) if pin else None
    out = simulate(v, faces, colliders, frames, fabric, gravity=1.0, pin=weights, self_collision=self_collision, quality=7, friction=9.0)
    out = smooth_verts(out, faces, 1, 0.3)
    out = clear_of(out, bvhs, 0.003)
    if press:  # folded flat on the shoulder, as it is laid there by hand
        peak = path[:, 2].max()
        k = np.clip((out[:, 2] - (peak - 0.17)) / 0.08, 0, 1)
        flat = out.copy()
        for i in np.flatnonzero(k > 0):
            best = None
            for bvh in bvhs:
                loc, _, _, dist = bvh.find_nearest(Vector(out[i]), 0.2)
                if loc is not None and (best is None or dist < best[1]):
                    best = (np.array(loc), dist)
            if best and best[1] > 0.004:
                low_ = 0.004 + press * math.tanh((best[1] - 0.004) / press)
                flat[i] = best[0] + (out[i] - best[0]) / best[1] * low_
        out = out + (flat - out) * k[:, None]
        for _ in range(3):
            soft = smooth_verts(out, faces, 1, 0.5)
            out = out + (soft - out) * k[:, None]
        out = clear_of(out, bvhs, 0.003)
    ends = (out[:c].copy(), out[-c:].copy())  # first and last row, for fringes and tassels
    out, faces, luv = hem_fold(out, faces, luv, width=0.006, depth=0.0018)
    obj = build_object(name, out, faces, luv, material, B.coll)
    g = Garment(obj, None, dict(size=np.array([width, length])), "strip")
    g.ends = ends
    return g


SWAG_PITCH = 0.066


def swag_folds(line, pitch, seed):
    """Folds of hanging cloth along level lines: thin crests that fall off steeply on one side, wide soft hollows, never two
    alike. Returns ridge (-0.35..0.65), size and the side of the crest that lies in shade (0..1)."""
    t = line / pitch + 0.42 * np.sin(line * 9 + seed) + 0.20 * np.sin(line * 23 + 2.1 * seed)
    size = np.random.default_rng(int(seed * 100)).uniform(0.18, 1.15, 64)  # some folds deep, some hardly there
    k = np.floor(t + 0.5)
    u = t - k  # -0.5..0.5 across one fold
    ridge = np.where(u < 0, np.exp(-(u / 0.27) ** 2), np.exp(-(u / 0.13) ** 2))
    return ridge - 0.35, size[k.astype(int) % 64], np.exp(-((u - 0.17) / 0.10) ** 2)


def even_radius(z, ang, r, dz=0.02, turns=20):
    """Radius of a tube without its small dents: mean over height and angle, softened."""
    lo = z.min()
    rows = int((z.max() - lo) / dz) + 2
    fz, fa = (z - lo) / dz, (ang + np.pi) / (2 * np.pi) * turns
    i, j = np.floor(fz).astype(int), np.floor(fa).astype(int) % turns
    tz, ta = fz - np.floor(fz), fa - np.floor(fa)
    total, weight = np.zeros((rows, turns)), np.zeros((rows, turns))
    corners = [(i + a, (j + b) % turns, (tz if a else 1 - tz) * (ta if b else 1 - ta)) for a in (0, 1) for b in (0, 1)]
    for p, q, w in corners:
        np.add.at(total, (p, q), r * w)
        np.add.at(weight, (p, q), w)
    for _ in range(6):
        for a in (total, weight):
            a[:] = (np.roll(a, 1, 1) + 2 * a + np.roll(a, -1, 1)) / 4
            pad = np.vstack([a[:1], a, a[-1:]])
            a[:] = (pad[:-2] + 2 * a + pad[2:]) / 4
    mean = total / np.maximum(weight, 1e-6)
    return sum(mean[p, q] * w for p, q, w in corners)


def shoulder_path(L, side, bvhs, front_z, back_z, x_front=0.1, x_back=0.1, x_top=0.115, offset=0.02, x_waist=None):
    """Path of a cloth thrown over one shoulder, from its front end up and over to its back end."""
    top = 2.4
    pts = []
    sh_z = float(L["LeftShoulder"][2])
    for z in np.linspace(front_z, sh_z - 0.02, 26):
        k = np.clip((z - front_z) / max(sh_z - front_z, 0.1), 0, 1)
        x = x_front + (x_top - x_front) * k ** 2
        if x_waist is not None:  # crosses the chest to the belt and falls from there
            x = np.interp(z, [front_z, float(L["waist_z"]) - 0.06, float(L["waist_z"]) + 0.03, sh_z], [x_front, x_waist + 0.012, x_waist, x_top])
        p, _ = gar.surface_point(bvhs, (side * x, -1.0, z), (0, 1, 0), offset)
        if p is not None:
            pts.append(p)
    y0 = pts[-1][1]
    back = []
    for z in np.linspace(sh_z - 0.02, back_z, 26):
        k = np.clip((sh_z - z) / max(sh_z - back_z, 0.1), 0, 1)
        p, _ = gar.surface_point(bvhs, (side * (x_top + (x_back - x_top) * k ** 0.7), 1.0, z), (0, -1, 0), offset)
        if p is not None:
            back.append(p)
    y1 = back[0][1]
    for y in np.linspace(y0, y1, 9)[1:-1]:
        p, _ = gar.surface_point(bvhs, (side * x_top, y, top), (0, 0, -1), offset)
        if p is not None:
            pts.append(p)
    pts = np.array(pts + back)
    n = len(pts)
    front = np.arange(n) < n / 2
    run = pts.copy()  # cloth hangs straight down from the most forward point above it
    acc = pts[0, 1]
    for i in range(n // 2, -1, -1):
        acc = min(acc if i < n // 2 else pts[i, 1], pts[i, 1])
        run[i, 1] = acc
    acc = pts[n // 2, 1]
    for i in range(n // 2, n):
        acc = max(acc, pts[i, 1])
        run[i, 1] = acc
    del front
    for _ in range(6):
        run[1:-1] = (run[:-2] + 2 * run[1:-1] + run[2:]) / 4
    return run


def veil(B, L, name, material, colliders, bvhs, width=1.05, length=1.5, front=0.055, fabric="veil", h=0.015, frames=110, point=0.0, sweep=0.0):
    """Square of cloth dropped over the head: the front edge sits `front` behind the hairline, the rest
    falls over the shoulders and back (odhni, sari end over the head). sweep: how far the lower
    front corners are cut back, so the edge runs from the face out over the arms. point: how much shorter the sides are than the middle."""
    scalp = L["scalp"]
    y0 = float(scalp[:, 1].min()) + front
    top = float(L["top"]) + 0.014
    cols, rows = int(width / h), int(length / h)
    head_r = 0.097
    xs = np.linspace(-width / 2, width / 2, cols + 1)
    ys = np.linspace(0, length, rows + 1)
    flat, verts = [], []
    turn = 0.95  # the cloth is laid round the head up to this angle, then runs down like a tent over the shoulders
    for y0_ in ys:
        for x in xs:
            ax = abs(x)
            y = y0_ * (1 - point * ax / (width / 2)) + sweep * np.clip((ax - 0.16) / (width / 2 - 0.16), 0, 1) ** 1.2 * (1 - y0_ / length)
            flat.append((x, y0 + y, top))
            a = min(ax / head_r, turn)
            out_ = max(0.0, ax - head_r * turn)
            back = max(0.0, y - 0.17)
            verts.append((math.copysign(head_r * math.sin(a) + out_ * math.cos(turn), x), y0 + min(y, 0.17) + back * 0.42,
                          top - head_r * (1 - math.cos(a)) - out_ * math.sin(turn) - back * 0.907))
    c = cols + 1
    faces, luv = [], []
    for i in range(rows):
        for j in range(cols):
            faces.append([i * c + j, i * c + j + 1, (i + 1) * c + j + 1, (i + 1) * c + j])
            u0, u1, v0, v1 = j / cols, (j + 1) / cols, i / rows, (i + 1) / rows
            luv.append([(u0, v0), (u1, v0), (u1, v1), (u0, v1)])
    v = np.array(verts)
    pin = np.zeros(len(v))
    row, col = np.divmod(np.arange(len(v)), c)
    crown = np.clip((0.10 - np.abs(xs[col])) / 0.05, 0, 1) * np.clip((0.19 - ys[row]) / 0.05, 0, 1)
    pin = np.maximum(pin, 0.35 * crown)  # it rests on the hair and does not slide off to one side
    pin[row <= 1] = np.maximum(pin[row <= 1], 0.05)  # lightly held: the border sinks onto the shoulders and arms but stays in front of them
    pin[row <= 3] = np.maximum(pin[row <= 3], np.clip((0.115 - np.abs(xs[col[row <= 3]])) / 0.03, 0, 1))  # caught in the hair along the hairline
    out = simulate(np.array(flat), faces, colliders, frames, fabric, gravity=1.0, start=v, pin=pin, self_collision=True, quality=7, fall=1.4)
    out = smooth_verts(out, faces, 2, 0.4)
    out = clear_of(out, bvhs, 0.003)
    out, ironed = iron_points(out, faces, rounds=10)  # a point caught on an ear or an earring
    print(f"[cloth] {name}: pinched points ironed out: {ironed} of {len(out)}")
    out, faces, luv = hem_fold(out, faces, luv, width=0.006, depth=0.0016)
    obj = build_object(name, out, faces, luv, material, B.coll)
    return Garment(obj, None, dict(size=np.array([width, length])), "strip")


# --------------------------------------------------------------------------- wound cloth

def grid_object(name, P, closed_u, uv_scale, material, coll, role="garment"):
    """Quad grid (rows x cols x 3) as an object; closed_u joins the last column to the first."""
    rows, cols, _ = P.shape
    faces, luv = [], []
    for i in range(rows - 1):
        for j in range(cols if closed_u else cols - 1):
            k = (j + 1) % cols
            faces.append([i * cols + j, i * cols + k, (i + 1) * cols + k, (i + 1) * cols + j])
            u0, u1 = j / (cols if closed_u else cols - 1), (j + 1) / (cols if closed_u else cols - 1)
            v0, v1 = i / (rows - 1), (i + 1) / (rows - 1)
            luv.append([(u0 * uv_scale[0], v0 * uv_scale[1]), (u1 * uv_scale[0], v0 * uv_scale[1]),
                        (u1 * uv_scale[0], v1 * uv_scale[1]), (u0 * uv_scale[0], v1 * uv_scale[1])])
    obj = build_object(name, P.reshape(-1, 3), faces, luv, material, coll)
    obj[ROLE] = role
    return obj


def normal_from_height(height, path, metres, strength=1.0, wrap_u=True):
    """Tangent-space normal map (OpenGL, +Y up) from a height field in metres. metres = (width, height)."""
    from PIL import Image  # pylint: disable=import-outside-toplevel
    h, w = height.shape
    left, right = (np.roll(height, 1, 1), np.roll(height, -1, 1)) if wrap_u else (np.pad(height, ((0, 0), (1, 0)), "edge")[:, :-1],
                                                                                np.pad(height, ((0, 0), (0, 1)), "edge")[:, 1:])
    down, up = np.pad(height, ((0, 1), (0, 0)), "edge")[1:], np.pad(height, ((1, 0), (0, 0)), "edge")[:-1]
    dx = (right - left) / (2 * metres[0] / w) * strength
    dy = (up - down) / (2 * metres[1] / h) * strength
    n = np.dstack([-dx, -dy, np.ones_like(dx)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    Image.fromarray(((n * 0.5 + 0.5) * 255).round().astype(np.uint8), "RGB").save(path)
    return path


def sash(B, name, z, height, material, bvh_objs, folds=6, bulge=0.012, tilt=0.0, seed=1, offset=0.004, cols=220, rows=30, knot=None, loosest=0.10):
    """Cloth wound round the waist: a band whose surface is a few soft, wandering folds. Lies on whatever is
    already worn. Returns (object, ring path)."""
    rng = np.random.default_rng(seed)
    c = B.bone("Hips")[:2]
    ang = np.arange(cols) / cols * 2 * np.pi
    P = np.empty((rows, cols, 3))
    vs = np.linspace(-0.5, 0.5, rows)
    base = np.empty((rows, cols))
    for i, v in enumerate(vs):
        zz = z + v * height
        for j, a in enumerate(ang):
            d = np.array([math.cos(a), math.sin(a), 0.0])
            far = 0.0
            for bvh in bvh_objs:
                hit = bvh.ray_cast(Vector((c[0] + d[0] * 0.9, c[1] + d[1] * 0.9, zz + tilt * d[1])), Vector(-d))
                if hit[0] is not None:
                    far = max(far, 0.9 - hit[3])
            base[i, j] = far
    ring_ = gar.waist_ring(B, z, 0.0, sectors=cols, smooth=3)
    skin = np.linalg.norm(ring_[:, :2] - c, axis=1)
    near = np.where(base > skin[None, :] + loosest, np.nan, base)  # further out it is a sleeve
    usual = np.nanmedian(near - skin[None, :]) if np.isfinite(near).any() else 0.01
    base = np.where(np.isnan(near), skin[None, :] + usual, near)
    r = base.max(axis=0) * 0.6 + base.mean(axis=0) * 0.4
    for _ in range(12):
        r = (np.roll(r, 1) + 2 * r + np.roll(r, -1)) / 4
    r = np.maximum(r, np.minimum(base.max(axis=0), r + 0.01))
    wander = np.zeros((folds, cols))
    for k in range(folds):
        for m in range(1, 4):
            wander[k] += rng.normal(0, 0.11 / m) * np.sin(m * ang + rng.uniform(0, 6.28))
    surf = np.zeros((rows, cols))
    for k in range(folds):
        centre = (k + 0.5) / folds - 0.5 + wander[k] / folds * 2.2
        q = (vs[:, None] - centre[None, :]) * folds * 0.85
        surf = np.maximum(surf, np.sqrt(np.clip(1 - q ** 2, 0, 1)) * (0.7 + 0.3 * rng.random()))
    edge = np.clip((0.5 - np.abs(vs)) / 0.1, 0, 1)[:, None] ** 0.5
    if bulge:  # each turn of the cloth leans over the one below it: a sharp lower lip, a flat upper part
        surf = np.zeros((rows, cols))
        for k in range(folds):
            low_edge = k / folds - 0.5 + wander[k] / folds * 1.5
            q = np.clip((vs[:, None] - low_edge[None, :]) * folds / 1.7, 0, 1)
            lip = np.where(vs[:, None] >= low_edge[None, :], (1 - q) ** 1.3 * np.clip(q / 0.10, 0, 1) ** 0.5, 0)
            surf = np.maximum(surf, lip * (0.65 + 0.35 * rng.random()))
        crease = sum(rng.uniform(0.4, 1) * np.sin(m * ang[None, :] + 9 * vs[:, None] * rng.uniform(-1, 1) + rng.uniform(0, 6.28)) for m in (11, 17, 23)) / 3
        surf = surf + 0.16 * crease
    rad = r[None, :] + offset + bulge * surf * edge
    rad[0] = rad[-1] = r + offset * 0.3
    P[..., 0] = c[0] + np.cos(ang)[None, :] * rad
    P[..., 1] = c[1] + np.sin(ang)[None, :] * rad
    drawn = np.ones(cols)
    if knot is not None:  # the cloth is drawn together where it is tied
        off = (ang - math.radians(knot) + np.pi) % (2 * np.pi) - np.pi
        drawn = 1 - 0.42 * np.exp(-(off / 0.42) ** 2)
    ragged = sum(rng.uniform(0.3, 1) / m * np.sin(m * ang + rng.uniform(0, 6.28)) for m in (2, 3, 5)) * 0.05 * height if bulge else 0.0
    P[..., 2] = z + vs[:, None] * height * drawn[None, :] + ragged + tilt * np.sin(ang)[None, :]
    obj = grid_object(name, P, True, (1.0, 1.0), material, B.coll)
    obj["cloth_size"] = [float(2 * np.pi * r.mean()), float(height)]
    ring = np.stack([c[0] + np.cos(ang) * (r + offset + bulge), c[1] + np.sin(ang) * (r + offset + bulge), np.full(cols, z) + tilt * np.sin(ang)], 1)
    return obj, ring


def turban_folds(rng, count, spread=0.62):
    """Edges (0..1) and heights of the folds in one family of wraps: never evenly spaced."""
    w = rng.uniform(1 - spread, 1 + spread, count)
    return np.concatenate([[0], np.cumsum(w) / w.sum()]), rng.uniform(0.6, 1.0, count)


TURBANS = {  # folds in the upper and lower family, height of the wraps, how round the opening over the brow is, crumpling
    "pagri": dict(folds=(6, 8), round=0.05, rough=0.25), "royal": dict(folds=(5, 5), round=0.13, rough=1.0),
    "loose": dict(folds=(5, 6), round=0.10, rough=0.55)}


def turban(B, L, name, material, normal_path, style="pagri", height=0.075, bulge=0.028, tilt=0.16, folds=None, seed=5, drop=0.024, grow=0.008, amp=0.013,
           peak=0.26, ear=-0.30, cap=0.55, side=1, ear_drop=0.12):
    """Wound turban over the crown: two families of folds fan out from above the ears and cross over the forehead, so the
    opening is a pointed arch and the crown shows as a small cap at the back.
    peak, ear: how high (sine of the elevation) the edge runs over the brow and above the ear; cap: where the wraps end at the
    back; side: +1 the upper family starts at his right ear; tilt lifts the front; height is the crown above the head;
    bulge the width of the roll; amp the depth of the wraps. Geometry carries the folds, the normal map their fine pleats."""
    rng = np.random.default_rng(seed)
    kind = TURBANS[style]
    counts = folds or kind["folds"]
    head = B.visible & (B.weights("Head") > 0.6) & ~B.group("ears")
    w = B.world[head]
    brim = float(L["brow_top"]) + 0.03 - drop
    ring = w[np.abs(w[:, 2] - (brim + 0.012)) < 0.014]
    cx, cy = 0.0, float((ring[:, 1].min() + ring[:, 1].max()) / 2)
    rx, ry = float(np.abs(ring[:, 0]).max()) + grow, float((ring[:, 1].max() - ring[:, 1].min()) / 2) + grow
    top = float(L["top"])
    rows, cols, low = 110, 320, -0.42
    far, sink = 1.9, 0.72  # where the folds of a family meet, beyond the ear
    lean = 0.13
    m0 = (peak + sink - lean) / far
    sink_ear = ear + sink - m0 * (far - 1)  # bends the edge down to the wanted height above the ear
    fam = [turban_folds(rng, counts[0]), turban_folds(rng, counts[1])]
    ph = rng.uniform(0, 6.28, (2, 4))

    def slopes(x, y, z, k):
        """Position in the fan of family k: slope of the line to its meeting point, minus the slope of its lowest edge."""
        s_ = side if k == 0 else -side
        u = far + s_ * x
        v = z + sink + lean * y - sink_ear * np.clip(-s_ * x, 0, 1) ** 2
        t = np.clip((y + 0.15) / 0.75, 0, 1)
        t = t * t * (3 - 2 * t)
        first = m0 + (0.29 - m0) * t
        last = (1.42 if k == 0 else 1.25) * (1 - t) + ((cap + sink + lean) / far) * t
        m = v / u + 0.016 * kind["rough"] * (np.sin(3.1 * u + ph[k, 0]) + 0.6 * np.sin(6.3 * u + 2 * y + ph[k, 1]))
        return (m - first) / (last - first), m - first, u

    def field(az, el, fine=None):
        x, y, z = np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)
        out = 0.10 * np.ones(az.shape)
        shade = 0.10 * np.ones(az.shape)
        lay = np.zeros((3, *az.shape))
        for k in (1, 0):  # the second lies on the first
            q, over, u = slopes(x, y, z, k)
            edges, tall = fam[k]
            n = len(tall)
            i = np.clip(np.searchsorted(edges, q, side="right") - 1, 0, n - 1)
            t = np.clip((q - edges[i]) / (edges[i + 1] - edges[i]), 0, 1)
            swell = 1 + 0.35 * kind["rough"] * np.sin(2.3 * u + 1.7 * i + ph[k, 2])
            lip = np.sin(np.clip(t / 0.16, 0, 1) * np.pi / 2) * (1 - 0.86 * t ** 0.75)
            crease = 0.5 + 0.5 * np.sin(q * n * 11 + 1.5 * np.sin(u * 3 + i * 2.1) + ph[k, 3]) if fine is not None else 0.5
            h = (0.30 if k else 0.62) + 0.40 * lip * tall[i] * swell + 0.045 * crease * (1 + kind["rough"])
            pleat = 0.0
            if fine is not None:  # sharp lines where the cloth is folded on itself, running out along the wrap
                f = np.mod(q * n * 1.9 + 0.10 * np.sin(u * 2.6 + i * 1.3 + ph[k, 1]), 1.0) - 0.5
                pleat = np.exp(-(f / 0.055) ** 2) * np.clip(np.sin(u * 2.2 + i * 2.4 + ph[k, 0]) * 1.4 + 0.45, 0, 1)
                h = h - 0.07 * pleat
            if fine is not None:
                h = h + 0.003 * fine
            ends = np.clip((1 - q) / 0.06, 0, 1) ** 0.5
            h = 0.10 + (h - 0.10) * ends
            on = q > 0
            under = np.exp(-np.clip(-over, 0, None) / 0.035) * 0.75  # the lower family lies in the shadow of the upper edge
            shade = np.where(on, np.maximum(np.maximum(0.95 * t ** 16, 0.30 * t ** 4), np.maximum(0.10 * (1 - crease), 0.62 * pleat)), np.maximum(shade, under * (q > -0.5)))
            past = np.exp(-np.clip(q - 1, 0, None) / 0.05) * 0.6 * (q >= 1)
            shade = np.where(q >= 1, past, shade)
            out = np.where(on, h, out)
            lay = np.where(on[None], np.stack([i + 10.0 * k, 2 * t - 1, u * 1.2]), lay)
        return out * amp, shade, lay

    # The lower edge: in front it follows the lowest folds, behind it goes down to the nape.
    az = np.arange(cols) / cols * 2 * np.pi
    scan = np.linspace(low, 1.2, 400)
    azs, els = np.meshgrid(az, scan)
    edge = []
    for k in (0, 1):
        q = slopes(np.cos(els) * np.cos(azs), np.cos(els) * np.sin(azs), np.sin(els), k)[0]
        edge.append(scan[np.argmax(q > 0.0, axis=0)])
    r = kind["round"]
    start = -r * np.log(np.exp(-edge[0] / r) + np.exp(-edge[1] / r)) + r * 0.25
    back = np.clip((np.sin(az) + 0.05) / 0.35, 0, 1)
    start = np.maximum(start * (1 - back) + low * back, low)
    for _ in range(3):
        start = (np.roll(start, 1) + 2 * start + np.roll(start, -1)) / 4

    def surface(azg, share, fine=None):
        first = np.interp(azg, np.append(az, 2 * np.pi), np.append(start, start[0]))
        elg = first + (np.pi / 2 - first) * share
        h, shade, lay = field(azg, elg, fine)
        ce, se = np.cos(elg), np.sin(elg)
        lip = np.sqrt(np.clip(1 - (1 - np.clip((elg - first) / 0.13, 0, 1)) ** 2, 0, 1))
        roll = bulge * np.exp(-((elg - 0.26) / np.where(elg < 0.26, 0.42, 0.8)) ** 2) * (1 - 0.45 * np.clip(-np.sin(azg), 0, 1) ** 2)
        rad = np.maximum(ce, 0) ** 0.66
        x = (rx + (roll + h) * lip) * rad * np.cos(azg)
        y = (ry + (roll * 1.05 + h) * lip) * rad * np.sin(azg)
        z = np.where(se > 0, se * (top - brim + height) + h * se, se * ear_drop)
        dimple = 0.06 * height * np.exp(-((np.pi / 2 - elg) / 0.4) ** 2)
        return x, y, z - dimple, h, shade, lay

    share = np.linspace(0, 1, rows - 8) ** 0.92
    share = np.sort(np.concatenate([share, np.linspace(0.004, 0.07, 8)]))
    azg, shg = np.meshgrid(az, share)
    x, y, z = surface(azg, shg)[:3]
    P = np.empty((rows, cols, 3))
    P[..., 0] = cx + x
    P[..., 1] = cy + y * math.cos(tilt) + z * math.sin(tilt)
    P[..., 2] = brim + 0.022 + z * math.cos(tilt) - y * math.sin(tilt)
    pull = np.zeros((cols, 3))  # the edge rests on the forehead
    for j in range(cols):
        d = np.array([math.cos(az[j]), math.sin(az[j]), 0.0])
        hit = B.bvh.ray_cast(Vector(P[0, j] + d * 0.05), Vector(-d), 0.12)
        if hit[0] is not None and hit[1].dot(Vector(d)) > 0.2:
            pull[j] = np.clip((np.array(hit[0]) + d * 0.0015 - P[0, j]) @ d, -0.022, 0.008) * d
        else:
            pull[j] = -0.004 * d
    for _ in range(6):
        pull = (np.roll(pull, 1, 0) + 2 * pull + np.roll(pull, -1, 0)) / 4
    for i in range(12):
        P[i] += pull * (1 - i / 12) ** 1.5
    for _ in range(3):  # the grid is coarser than the folds: round off the steps it cuts into them
        mid = (np.roll(P, 1, 1) + 2 * P + np.roll(P, -1, 1)) / 4
        mid[1:-1] = (mid[:-2] + 2 * mid[1:-1] + mid[2:]) / 4
        P[1:-1] = mid[1:-1]
    obj = grid_object(name, P, True, (1.0, 1.0), material, B.coll, role="groom")
    # The picture is laid out like the mesh: its rows follow `share` through the vertex texture coordinates.
    tw, th = 2048, 1024
    ta, ts = np.meshgrid((np.arange(tw) + 0.5) / tw * 2 * np.pi, np.interp(np.linspace(1, 0, th), np.linspace(0, 1, rows), share))
    import painted_textures as paint  # pylint: disable=import-outside-toplevel
    noise = paint.tile_noise((th, tw), (6, 24), rng, 3) - 0.5
    h, shade, lay = surface(ta, ts, noise)[3:]
    coarse = h.copy()
    size = (2 * np.pi * (rx + ry) / 2, (np.pi / 2 + 0.42) * (rx + ry) / 2 * 1.1)
    kernel = 11
    for axis in (0, 1):  # the mesh already has the broad shape: keep only what is finer than its grid
        acc = np.zeros_like(coarse)
        for o in range(-kernel, kernel + 1):
            acc += np.roll(coarse, o, axis)
        coarse = acc / (2 * kernel + 1)
    normal_from_height(h - coarse, normal_path, size, 0.9)
    j = int(cols * 0.25)
    info = {"shade": shade, "wrap": lay, "centre": np.array([cx, cy, brim]), "front": P[int(rows * 0.36), int(cols * 0.75)], "size": size, "brim": brim,
            "back": P[8, j], "nape": P[0, j], "points": P, "ear_low": float(L["ears"][:, 2].min())}
    return obj, info


# --------------------------------------------------------------------------- weights and covered skin

def soften_weights(obj, rounds=8, below=None, extra=30, limit=4):
    """Diffuse the skin weights over the garment (more below `below`), so loose cloth moves as one piece."""
    names = [g.name for g in obj.vertex_groups]
    n = len(obj.data.vertices)
    W = np.zeros((n, len(names)), np.float32)
    for v in obj.data.vertices:
        for g in v.groups:
            W[v.index, g.group] = g.weight
    edges = gar.mesh_edges([list(p.vertices) for p in obj.data.polygons])
    deg = np.maximum(np.bincount(edges.ravel(), minlength=n), 1)[:, None].astype(np.float32)
    z = coords(obj)[:, 2]
    mask = np.ones(n, np.float32) if below is None else np.clip((below - z) / 0.08, 0, 1).astype(np.float32)

    def step(rate):
        nonlocal W
        acc = np.zeros_like(W)
        np.add.at(acc, edges[:, 0], W[edges[:, 1]])
        np.add.at(acc, edges[:, 1], W[edges[:, 0]])
        W = W * (1 - rate[:, None]) + acc / deg * rate[:, None]

    for _ in range(rounds):
        step(np.full(n, 0.5, np.float32))
    if below is not None:
        for _ in range(extra):
            step(0.6 * mask)
    keep = np.argsort(W, axis=1)[:, ::-1][:, :limit]
    obj.vertex_groups.clear()
    groups = [obj.vertex_groups.new(name=x) for x in names]
    for i in range(n):
        w = W[i, keep[i]]
        total = w.sum()
        if total <= 0:
            continue
        for g, x in zip(keep[i], w / total):
            if x > 0.004:
                groups[g].add([i], float(x), "REPLACE")


def covered_skin(B, objs, reach=0.09, rings=2, keep=None):
    """Body vertices hidden under cloth: rays along the normal (and tilted around it) all hit a garment."""
    bvhs = [obj_bvh(o) for o in objs]
    out = np.zeros(len(B.world), bool)
    head = B.weights("Head") > 0.25
    for i in np.flatnonzero(B.visible & ~head):
        n = B.normals[i]
        a = unit(np.cross(n, [0.31, 0.57, 0.76]))
        b = np.cross(n, a)
        ok = True
        for d in (n, n + 0.75 * a, n - 0.75 * a, n + 0.75 * b, n - 0.75 * b):
            d = Vector(unit(d))
            o = Vector(B.world[i] - n * 0.010)  # from inside, so skin that pushes a little through a fold counts as covered
            if not any(h.ray_cast(o, d, reach)[0] is not None for h in bvhs):
                ok = False
                break
        out[i] = ok
    out |= ~B.visible
    out = gar.erode(out, B.polys, rings) & B.visible
    if keep is not None:
        out &= ~keep
    return out
