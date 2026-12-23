"""Costume pieces shared by many recipes: cord belts, sandals, checked cloth, plackets, patches, head bands,
bindis, necklaces. All take the Wardrobe (cast_wardrobe.py) first.
"""

from __future__ import annotations

import math

import numpy as np

import cast_cloth as cloth
import cast_fabric as fab
import cast_garments as gar
import cast_hair as hair
import cast_mpfb as cast
from cast_wardrobe import ROLE, surface, unit


# --------------------------------------------------------------------------- painters

def checks(line="#e8dfc4", pitch=0.028, width=0.0022, band=None, band_tint="#efe6d0", band_width=0.05, band_at=0.06):
    """Gamcha: fine check over the ground colour, broad woven bands near the ends and one side."""
    def paint(S, _g):
        for axis in (S.x, S.z):
            d = np.abs((axis / pitch) % 1.0 - 0.5) * pitch
            S.blend(np.clip((width - (pitch / 2 - d)) / 0.0008, 0, 1), line, 0.7, 0.0002)
        for end in (S.z, S.size_m[1] - S.z):
            S.blend(np.clip((band_width / 2 - np.abs(end - band_at - band_width / 2)) / 0.001, 0, 1), band_tint, 0.9, 0.0002)
        if band:
            S.blend(np.clip((band - np.abs(S.x - 0.04)) / 0.001, 0, 1), band_tint, 0.9, 0.0002)
    return paint


def gingham(tint, pitch=0.05):
    """Two-tone woven check (warp and weft stripes that darken where they cross)."""
    def paint(S, _g):
        for axis in (S.x, S.z):
            S.blend(np.clip((np.abs((axis / pitch) % 1.0 - 0.5) - 0.25) * 60 + 0.5, 0, 1), tint, 0.55, 0.0001)
    return paint


def border(width, tint, motif=None, motif_tint=None, sides="lr", stitch=None):
    def paint(S, _g):
        S.edges(width, tint, motif, motif_tint, sides=sides)
        if stitch:
            S.edges(0.0, None, sides=sides, stitch=stitch, at=(width + 0.004,))
    return paint


def seams(tint, hem=(0.02,), cuff=(0.018,), side=True, dust=0.25):
    """Everyday sewing: stitched hem, cuffs, shoulder and side seams, road dust."""
    def paint(P, _g):
        P.edge("hem", 0.0, None, tint, at=hem)
        P.edge("cuff", 0.0, None, tint, at=cuff)
        P.edge("shoulder", 0.0, None, tint, at=(0.005,))
        P.edge("slit", 0.0, None, tint, at=(0.01,))
        if side:
            P.edge("side", 0.0, None, tint, at=(0.005,))
        if dust:
            P.hem_dust(amount=dust)
    return paint


# --------------------------------------------------------------------------- closures

def outside(W, g, x, z, offset=0.004, panel="front"):
    """Point and outward normal on a sewn garment at a pattern position."""
    p = g.at(x, z, panel)
    across = g.at(x + 0.02, z, panel) - g.at(x - 0.02, z, panel)
    up = g.at(x, z + 0.02, panel) - g.at(x, z - 0.02, panel)
    n = unit(np.cross(across, up))
    if n @ (p - np.array([0, float(W.L["spine1"][1]), p[2]])) < 0:
        n = -n
    return p + n * offset, n


def placket(W, g, top, bottom, x=0.0, width=0.03, tint="#888888", stitch=None, buttons=4, button_mat=None, radius=0.0058, part="placket"):
    """Front placket with small round buttons."""
    strip = W.applied(part, g, [[x, top], [x, (top + bottom) / 2], [x, bottom]], width, tint, stitch, lift=0.0026)
    if buttons and button_mat is not None:
        for k, z in enumerate(np.linspace(top - 0.018, bottom + 0.018, buttons)):
            p, n = outside(W, g, x, z, 0.0045)
            a = unit(np.cross(n, [0, 0, 1.0]))
            b = np.cross(n, a)
            v, f = [p + n * 0.0028], []
            for r, h in ((0.55, 0.0028), (0.85, 0.0024), (1.0, 0.001), (0.9, -0.001)):
                for t in np.linspace(0, 2 * np.pi, 14, endpoint=False):
                    v.append(p + (a * math.cos(t) + b * math.sin(t)) * radius * r + n * h)
            f += [[0, 1 + j, 1 + (j + 1) % 14] for j in range(14)]
            for ring in range(3):
                s = 1 + ring * 14
                f += [[s + j, s + 14 + j, s + 14 + (j + 1) % 14, s + (j + 1) % 14] for j in range(14)]
            v = np.array(v)
            o = cast.mesh_object(W.id(f"{part}_button{k}"), v, f, W.B.coll, v[:, [0, 2]] * 10, button_mat)
            o[ROLE] = "garment"
            W.follow.append((o, g.obj))
    return strip


def patches(W, g, spots, tints, stitch="#d8cdb4", part="patch"):
    """Sewn-on mending patches: spots = (x, z, w, h, panel)."""
    for k, (x, z, w, h, panel) in enumerate(spots):
        def ragged(S, _g, w=w, h=h):
            S.edges(0.0, None, sides="bt", stitch=stitch, at=(0.005,))
            S.shade(np.clip(1 - np.minimum(S.z, h - S.z) / 0.004, 0, 1), 0.35)
            S.stain("#5d5040", 0.3, 0.5)
        W.applied(f"{part}{k}", g, [[x, z + h / 2], [x, z], [x, z - h / 2]], w, tints[k % len(tints)], stitch, panel, 0.0016, ragged)


def buckle(W, part, at, along, normal, width, mat):
    """Brass frame with a tongue, lying on a strap of the given width."""
    t = unit(np.asarray(along, np.float64))
    n = unit(np.asarray(normal, np.float64))
    a = unit(np.cross(t, n))
    c = np.asarray(at, np.float64) + n * 0.0045
    q = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    square = lambda x: np.sign(x) * np.abs(x) ** 0.35  # rounded rectangle
    ring = c + np.outer(square(np.cos(q)) * (width / 2 + 0.005), a) + np.outer(square(np.sin(q)) * width * 0.42, t)
    out = [W.tube(f"{part}_frame", ring, 0.0021, mat, closed=True)]
    tongue = c + np.outer(np.linspace(-0.42, 0.46, 8) * width, t) + np.outer(0.002 * np.sin(np.linspace(0.2, 3, 8)), n)
    out.append(W.tube(f"{part}_tongue", tongue, 0.0014, mat))
    return out


# --------------------------------------------------------------------------- waist

def cord_belt(W, z, tint, radius=0.0036, knot_x=0.0, hang=0.28, part="cord", drop=0.0):
    """Twisted cotton cord round the waist, tied in front with two hanging ends."""
    W.cinch(z, band=0.008, soft=0.17, keep=0.6)
    probe, ring = cloth.sash(W.B, W.id("_probe"), z, 0.012, W.blank, W.bvhs[1:] or W.bvhs, 1, 0.0, 0.0, 1, offset=radius * 0.6, rows=5, loosest=0.05)
    cloth.remove([probe])
    ring = ring + np.array([0, 0, 1.0]) * (-drop * np.clip(-(ring[:, 1] - ring[:, 1].mean()) / np.ptp(ring[:, 1]) * 2, 0, 1))[:, None]
    S = fab.Sheet((0.02, 0.05), tint, (128, 256), seed=5, slub=0.9)
    S.shade(np.clip(np.abs(((S.x / 0.02 + S.z / 0.012) % 1.0) - 0.5) * 2.6 - 0.55, 0, 1), 0.55)
    mat = surface(f"{W.name}_{part.title()}", *S.save(f"{W.name}_{part.title()}", W.tex), 0.92)

    def twisted(path, name, closed):
        path = np.asarray(path)
        n = len(path)
        ln = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
        t, a, b = cast.frame_along(path)
        for k in range(2):
            ph = ln / 0.006 + k * np.pi
            strand = path + a * (np.cos(ph) * radius * 0.55)[:, None] + b * (np.sin(ph) * radius * 0.55)[:, None]
            r = np.full(n, radius * 0.72)
            v, f, u = cast.sweep(strand, r, r, 6, cap=not closed)
            o = cast.mesh_object(W.id(f"{name}{k}"), v, f, W.B.coll, u * [1, 12], mat)
            o[ROLE] = "garment"
            W.solid.append(o)

    s = np.linspace(0, len(ring), 520, endpoint=False)
    loop = np.stack([np.interp(s, np.arange(len(ring) + 1), np.append(ring[:, k], ring[0, k])) for k in range(3)], 1)
    twisted(np.vstack([loop, loop[:1]]), part, True)
    front = loop[np.argmin(np.hypot(loop[:, 0] - knot_x, loop[:, 1] - loop[:, 1].min()))]
    W.solid.append(_ball(W, f"{part}_knot", front + [0, -radius, 0], radius * 2.5, mat))
    for k, (dx, ln) in enumerate(((-0.006, hang), (0.007, hang * 0.8))):
        q = np.linspace(0, 1, 60)
        pts = []
        for i in q:
            zz = front[2] - ln * i
            hit, _ = gar.surface_point(W.bvhs, (front[0] + dx * (1 + 1.2 * i), -1.0, zz), (0, 1, 0), radius * 1.4)
            pts.append([front[0] + dx * (1 + 1.2 * i), hit[1] if hit is not None else front[1], zz])
        pts = np.array(pts)
        acc = np.minimum.accumulate(pts[:, 1])
        pts[:, 1] = np.minimum(pts[:, 1], acc + 0.004)
        for _ in range(6):
            pts[1:-1] = (pts[:-2] + 2 * pts[1:-1] + pts[2:]) / 4
        twisted(pts, f"{part}_end{k}_", False)
        W.solid.append(_ball(W, f"{part}_tip{k}", pts[-1], radius * 1.7, mat))
    return loop


def _ball(W, name, centre, r, mat):
    v, f = [], []
    rows, cols = 7, 12
    for i in range(rows):
        th = np.pi * i / (rows - 1)
        for j in range(cols):
            ph = 2 * np.pi * j / cols
            v.append(np.asarray(centre) + r * np.array([math.sin(th) * math.cos(ph), math.sin(th) * math.sin(ph), math.cos(th) * 0.85]))
    for i in range(rows - 1):
        for j in range(cols):
            k = (j + 1) % cols
            f.append([i * cols + j, (i + 1) * cols + j, (i + 1) * cols + k, i * cols + k])
    v = np.array(v)
    o = cast.mesh_object(W.id(name), v, f, W.B.coll, (v[:, [0, 2]] - v[0, [0, 2]]) * 10, mat)
    o[ROLE] = "garment"
    return o


# --------------------------------------------------------------------------- feet

def sandals(W, tint="#7a4a28", sole="#4a2f1c", part="sandal", band=0.034):
    """Leather chappals: shaped sole, a wide band over the forefoot and a toe loop."""
    from mathutils import Vector  # pylint: disable=import-outside-toplevel
    S = fab.Sheet((0.12, 0.12), tint, (512, 512), seed=9, slub=0.05, mottling=0.35)
    S.edges(0.0, None, sides="lr", stitch="#c9a06a", at=(0.006,))
    leather = surface(f"{W.name}_Leather", *S.save(f"{W.name}_Leather", W.tex), 0.5, kind="leather", specular=0.45)
    S2 = fab.Sheet((0.3, 0.3), sole, (256, 256), seed=10, slub=0.05, mottling=0.4)
    bottom = surface(f"{W.name}_Sole", *S2.save(f"{W.name}_Sole", W.tex), 0.7, kind="leather")
    for side in ("Left", "Right"):
        foot = W.B.visible & (W.B.weights(side + "Foot", side + "ToeBase") > 0.5)
        cloud = W.Me.dense(foot)
        pts = cloud[cloud[:, 2] < 0.05]
        lo, hi = pts[:, 1].min() - 0.008, pts[:, 1].max() + 0.006
        ys = np.linspace(lo, hi, 26)
        left, right = [], []
        for y in ys:
            sl = pts[np.abs(pts[:, 1] - np.clip(y, lo + 0.018, hi - 0.018)) < 0.014]
            c, h = (sl[:, 0].min() + sl[:, 0].max()) / 2, np.ptp(sl[:, 0]) / 2 + 0.008
            t = (y - lo) / (hi - lo)
            h *= math.sqrt(max(1 - max(0, 1 - t / 0.16) ** 2.4, 0.02)) * math.sqrt(max(1 - max(0, (t - 0.86) / 0.14) ** 2.4, 0.02))
            left.append([c - h, y])
            right.append([c + h, y])
        loop = np.array(left + right[::-1])
        loop = gar.smooth_loop(np.column_stack([loop, np.zeros(len(loop))]), 2)[:, :2]
        n = len(loop)
        v = np.vstack([np.column_stack([loop, np.full(n, 0.003)]), np.column_stack([loop, np.full(n, -0.014)])])
        f = [list(range(n))[::-1], list(range(n, 2 * n))] + [[i, (i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)]
        o = cast.mesh_object(W.id(f"{part}_sole{side[0]}"), v, f, W.B.coll, v[:, :2] * 3, bottom)
        import bmesh  # pylint: disable=import-outside-toplevel
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(o.data)
        bm.free()
        o[ROLE] = "garment"
        W.soft.append((o, None, 0, 0))
        length = hi - lo
        for name, at, wide in (("band", lo + length * 0.30, band), ("back", lo + length * 0.52, band * 0.7)):
            P = []
            for dy in np.linspace(-0.5, 0.5, 5):
                y = at + dy * wide
                sl = pts[np.abs(pts[:, 1] - y) < 0.014]
                x0, x1 = sl[:, 0].min() - 0.003, sl[:, 0].max() + 0.003
                row = [[x0 - 0.002, y, 0.001]]
                for a in np.linspace(0.03, 0.97, 18):
                    x = x0 + (x1 - x0) * (0.5 - 0.5 * math.cos(math.pi * a))
                    hit = W.B.bvh.ray_cast(Vector((x, y, 0.13)), Vector((0, 0, -1)))
                    z = hit[0][2] if hit[0] is not None else 0.0
                    row.append([x, y, max(z + 0.0055, 0.004)])
                row.append([x1 + 0.002, y, 0.001])
                P.append(row)
            P = np.array(P)
            for _ in range(2):
                P[:, 1:-1] = np.maximum((P[:, :-2] + 2 * P[:, 1:-1] + P[:, 2:]) / 4, P[:, 1:-1] * [1, 1, 1] - [0, 0, 0.001])
            strap = cloth.grid_object(W.id(f"{part}_{name}{side[0]}"), P, False, (1, 1), leather, W.B.coll)
            gar.solidify(strap, 0.0038)
            W.soft.append((strap, None, 0, 0))


# --------------------------------------------------------------------------- head

def ribbon(W, part, start, along, width, mat, seed=1, turn=0.0, folds=2.0, front=False, over=()):
    """Hanging end of a tied cloth: gathered in the knot, opening into soft lengthwise folds. along: from knot to end.
    It faces the back (head ties) or the front (waist cloths); over: what it lies on."""
    rng = np.random.default_rng(seed)
    rows, cols = 22, 17
    s = np.linspace(0, 1, rows)
    start, along = np.asarray(start, np.float64), np.asarray(along, np.float64)
    length = float(np.linalg.norm(along))
    down = along / length
    face = np.array([math.sin(turn), -math.cos(turn) if front else math.cos(turn), 0.0])
    want = face.copy()
    across = np.cross(face, down)
    across /= np.linalg.norm(across)
    face = np.cross(down, across)
    face *= np.sign(face @ want) or 1
    wide = width[0] + (width[1] - width[0]) * np.clip(s / 0.45, 0, 1) ** 0.8
    u = np.linspace(-1, 1, cols)
    ph = rng.uniform(0, 6.28, 3)
    size = 1 + 1.1 * float(front)
    bow = (0.02 if front else 0.10) * length * np.sin(np.pi * s ** 0.8)  # stands off a little under the knot, then falls
    P = np.zeros((rows, cols, 3))
    for i in range(rows):
        depth = (0.0070 - 0.0028 * s[i]) * (0.5 + 0.5 * np.sin(np.pi * min(1, s[i] * 1.5 + 0.2)))
        fold = size * depth * np.sin(u * np.pi * folds + ph[0] + 0.9 * s[i]) + 0.0022 * np.sin(u * 5 + s[i] * 6 + ph[1])
        end = 0.006 * u * (rng.uniform(0.6, 1) if i == rows - 1 else 0.8) * s[i] ** 3  # the end is cut a little askew
        P[i] = start + down * (s[i] * length) + np.outer(u * wide[i] / 2, across) + np.outer(fold + bow[i], face) + np.outer(end, down)
    if over:  # lie on the clothes below, hanging free where they fall away
        from mathutils import Vector  # pylint: disable=import-outside-toplevel
        need = np.zeros(rows)
        for i in range(rows):
            for j in range(0, cols, 2):
                for bvh in over:
                    hit = bvh.ray_cast(Vector(P[i, j] + face * 0.25), Vector(-face), 0.32)
                    if hit[0] is not None:
                        need[i] = max(need[i], 0.25 - hit[3] + 0.005)
        for i in range(1, rows):
            need[i] = max(need[i], need[i - 1] - 0.004)
        for _ in range(5):
            need[1:-1] = np.maximum((need[:-2] + 2 * need[1:-1] + need[2:]) / 4, need[1:-1] - 0.001)
        P += need[:, None, None] * face
    W.ribbon_row = P[-1].copy()
    o = cloth.grid_object(W.id(part), P, False, (1, 1), mat, W.B.coll, role="garment" if front else "groom")
    mod = o.modifiers.new("Thick", "SOLIDIFY")
    mod.thickness, mod.offset = 0.0012, 0
    import bpy  # pylint: disable=import-outside-toplevel
    with bpy.context.temp_override(object=o, active_object=o, selected_objects=[o], selected_editable_objects=[o]):
        bpy.ops.object.modifier_apply(modifier=mod.name)
    (W.solid if front else W.head).append(o)
    return o


def head_band(W, tint, z_front, z_back, height=0.03, tails=(0.2, 0.16), surfaces=(), part="headband", roughness=0.9):
    """Cloth band round the head over the hair, knotted at the back with two hanging ends."""
    from mathutils import Vector  # pylint: disable=import-outside-toplevel
    H, B = W.H, W.B
    c = np.array([0.0, H.centre[1]])
    cols, rows = 120, 9
    ang = np.arange(cols) / cols * 2 * np.pi
    zc = z_front + (z_back - z_front) * (np.sin(ang) + 1) / 2
    base = np.zeros((rows, cols))
    vs = np.linspace(-0.5, 0.5, rows)
    head_only = [B.bvh, *surfaces]
    for i, v in enumerate(vs):
        for j, a in enumerate(ang):
            d = np.array([math.cos(a), math.sin(a), 0.0])
            for bvh in head_only:
                hit = bvh.ray_cast(Vector((*(c + d[:2] * 0.4), zc[j] + v * height)), Vector(-d))
                if hit[0] is not None and hit[3] < 0.4:
                    base[i, j] = max(base[i, j], 0.4 - hit[3])
    for _ in range(4):
        base = (np.roll(base, 1, 1) + 2 * base + np.roll(base, -1, 1)) / 4
    fold = np.array([0.0, 0.0022, 0.0030, 0.0022, 0.0034, 0.0024, 0.0032, 0.002, 0.0])
    rad = base + 0.0065 + fold[:, None]  # over a flattened layer of hair
    W.press_hair((ang, rad.max(axis=0) - 0.0025), zc, height)
    P = np.stack([c[0] + np.cos(ang)[None] * rad, c[1] + np.sin(ang)[None] * rad, zc[None] + vs[:, None] * height], -1)
    obj = cloth.grid_object(W.id(part), P, True, (1, 1), W.blank, B.coll, role="groom")
    length = float(2 * np.pi * rad.mean())
    S = fab.Sheet((length, height), tint, (1024, 128), seed=4)
    S.shade(np.clip(np.sin(S.z / height * np.pi * 6 + 1.5 * np.sin(S.x * 12)), 0, 1), 0.25)
    mat = surface(f"{W.name}_{part.title()}", *S.save(f"{W.name}_{part.title()}", W.tex), roughness, detail="Handloom", tiling=(length / 0.050, height / 0.050), sheen=0.1)
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    W.head.append(obj)
    W.bvhs.append(cloth.obj_bvh(obj))
    back = P[rows // 2, cols // 4]
    knot = _ball(W, f"{part}_knot", back + [0, 0.006, 0], 0.0135, mat)
    knot[ROLE] = "groom"
    W.head.append(knot)
    for k, ln in enumerate(tails):
        side = 1 - 2 * k
        ribbon(W, f"{part}_tail{k}", back + [side * 0.004, 0.012, -0.004], [side * 0.030, 0.006, -ln], (0.016, 0.044), mat, seed=k + 3, turn=side * 0.35)
    return obj


def hoop(W, side, mat, radius=0.008, wire=0.0013):
    W.head.append(gar.earring(W.B, W.L, W.id(f"earring_{'L' if side > 0 else 'R'}"), side, mat, radius, wire))


def jhumka(W, side, mat, size=0.0075):
    """Bell-shaped earring under a small flower stud, with a drop below it."""
    ear = W.L["ears"][np.sign(W.L["ears"][:, 0]) == side]
    low = ear[ear[:, 2] < ear[:, 2].min() + 0.008]
    p = low.mean(axis=0)
    p = np.array([p[0] + side * 0.0035, p[1] - 0.001, ear[:, 2].min() + 0.004])
    tag = "L" if side > 0 else "R"
    made = [_ball(W, f"earring_{tag}_stud", p, size * 0.42, mat)]
    top = p - [0, 0, size * 0.75]
    prof = [(0.12, 0.0), (0.35, -0.10), (0.62, -0.32), (0.85, -0.62), (1.0, -0.95), (1.08, -1.0), (0.95, -1.03), (0.6, -0.8), (0.2, -0.5)]
    n = 24
    v = np.array([top + [math.cos(t) * r * size, math.sin(t) * r * size, h * size] for r, h in prof for t in np.linspace(0, 2 * np.pi, n, endpoint=False)])
    f = [[i * n + j, (i + 1) * n + j, (i + 1) * n + (j + 1) % n, i * n + (j + 1) % n] for i in range(len(prof) - 1) for j in range(n)]
    made.append(cast.mesh_object(W.id(f"earring_{tag}_bell"), v, f, W.B.coll, v[:, [0, 2]] * 10, mat))
    for t in np.linspace(0, 2 * np.pi, 10, endpoint=False):
        made.append(_ball(W, f"earring_{tag}_bead{t:.1f}", top + [math.cos(t) * size, math.sin(t) * size, -size * 1.12], size * 0.16, mat))
    made.append(_ball(W, f"earring_{tag}_drop", top - [0, 0, size * 1.45], size * 0.26, mat))
    for o in made:
        if o in W.soft or o in W.head:
            continue
        o[ROLE] = "groom"
        W.head.append(o)


def beads(W, mat, count=None, radius=0.0045, drop=0.16, part="mala", half=0.075):
    """String of beads round the neck, lying on whatever is worn: down the chest, over the shoulders and behind the neck.
    The beads touch one another unless `count` is given."""
    from mathutils import Vector  # pylint: disable=import-outside-toplevel
    nz, ny = float(W.L["neck_base_z"]) + 0.03, float(W.L["neck"][1])

    def outer(origin, direction):  # what the string meets first, coming from outside
        best = None
        for bvh in W.bvhs:
            hit = bvh.ray_cast(Vector(origin), Vector(direction))
            if hit[0] is not None and (best is None or hit[3] < best[3]):
                best = hit
        return best

    nape = outer((0.0, 1.0, nz + 0.005), (0, -1, 0))
    nape = np.array(nape[0]) if nape else np.array([0.0, ny + 0.06, nz])
    halves = []
    for sign in (-1, 1):
        pts = []
        for b in np.linspace(0, 1, 40):  # from the low point up the chest, until the shoulder turns back
            z = nz - drop + (drop + 0.02) * (1 - np.cos(b * np.pi / 2)) ** 0.9
            hit = outer((sign * half * np.sin(b * np.pi / 2) ** 0.85, -1.0, z), (0, 1, 0))
            if hit is None or hit[0][1] > ny - 0.035 or (pts and hit[0][1] - pts[-1][1] > 0.03):
                break
            pts.append(np.array(hit[0]) + np.array(hit[1]) * radius * 0.9)
        a, last = np.linspace(0, 1, 24)[1:], pts[-1]
        for t in a:  # over the shoulder to the nape
            x = last[0] * np.cos(t * np.pi / 2) ** 0.7
            y = last[1] + (nape[1] + radius - last[1]) * np.sin(t * np.pi / 2) ** 0.8
            hit = outer((x, y, nz + 0.045), (0, 0, -1))
            pts.append(np.array(hit[0]) + np.array(hit[1]) * radius * 0.9 if hit else np.array([x, y, nz]))
        halves.append(np.array(pts))
    path = np.vstack([halves[0][::-1], halves[1][1:]])
    for _ in range(6):  # a string does not follow every fold
        path[1:-1] = (path[:-2] + 2 * path[1:-1] + path[2:]) / 4
    path = cloth.clear_of(path, W.bvhs, radius * 0.7)
    run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    count = count or int(run[-1] / (2.06 * radius))
    for k, at in enumerate((np.arange(count) + 0.5) / count * run[-1]):
        b = _ball(W, f"{part}{k}", np.array([np.interp(at, run, path[:, c]) for c in range(3)]), radius, mat)
        W.soft.append((b, None, 0, 0))


def bindi(W, tint="#8f1d1d", radius=0.0042, z_offset=0.0):
    """Round mark between the brows."""
    L = W.L
    z = (L["brow_top"] + L["brow_bottom"]) / 2 + 0.006 + z_offset
    p, n = gar.surface_point([W.B.bvh], (0, -1.0, z), (0, 1, 0), 0.0006)
    a = unit(np.cross(n, [0, 0, 1.0]))
    b = np.cross(n, a)
    v = [p + n * 0.0004] + [p + (a * math.cos(t) + b * math.sin(t)) * radius for t in np.linspace(0, 2 * np.pi, 20, endpoint=False)]
    f = [[0, 1 + i, 1 + (i + 1) % 20] for i in range(20)]
    o = cast.mesh_object(W.id("bindi"), np.array(v), f, W.B.coll, np.zeros((21, 2)) + 0.5, W.metal("Bindi", tint, 0.7))
    o[ROLE] = "groom"
    if np.array(o.data.polygons[0].normal) @ n < 0:
        o.data.flip_normals()
    W.head.append(o)


def bun_hair(W, weight, centre_drop=0.03, radius=0.042, back=0.03, **kw):
    """Centre-parted hair drawn back into a coiled bun at the nape."""
    H = W.H
    gather = np.array([0.0, H.back_y + back * 0.4, H.ear_low + 0.035 - centre_drop])
    W.scalp(weight, kind="centre_part_back", gather=gather, spacing=0.0045, volume=0.005, width=0.0085, layers=3, **kw)
    line = weight * np.clip((0.022 - np.abs(W.B.world[:, 0])) / 0.008, 0, 1) * (W.B.world[:, 2] > H.ear_top)  # close along the parting
    W.scalp(line, part="parting", kind="centre_part_back", gather=gather, dip=0.05, spacing=0.0026, volume=0.003, width=0.006, layers=2, **kw)
    W.bun = (gather + [0, back * 0.6 + radius * 0.2, 0], radius * 1.12)
    o = hair.bun(W.id("bun"), gather + [0, back * 0.6, 0], radius, (0, 1.0, 0.15), W.hair_mat, W.B.coll, W.rng)
    W.head.append(o)
    return gather
