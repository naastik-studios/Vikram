"""Strand-card hair for the MPFB cast: scalp hair, brows, lashes, moustaches and beards.

Every groom is a set of narrow alpha cards. A card starts at a root on the skin and is grown step by step
through a direction field (a function of position, surface normal and distance along the strand), kept outside
the skin, and textured with one tile of a painted strand atlas. Cards carry the scalp's normals, so the groom
is lit as one soft volume instead of as separate strips.

* strand_atlas: the RGBA atlas (colour, grey hairs, alpha) for one hair colour. Tiles, left to right:
  0-3 dense locks, 4-5 loose wisps, 6-7 separate short hairs (brows, stubble, beard edge).
* scatter: evenly spaced roots over a weighted region of the body.
* grow / cards: strands from roots, then the card mesh with uvs, normals and the root of every vertex.
* face_keys: face shapes and visemes for a groom. Each card moves with its root, so it never shears.

World space, metres, character facing -Y.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector, kdtree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cast_mpfb as cast  # noqa: E402

ROLE = cast.ROLE
TILES = 8
DENSE, WISP, FINE = (0, 1, 2, 3), (4, 5), (6,)
SINGLE, SHADES = 7, 6  # tile of single hairs: narrow columns from the darkest to the lightest


# --------------------------------------------------------------------------- atlas

def strand_atlas(path, base=(0.045, 0.032, 0.026), tip=(0.09, 0.062, 0.045), grey=0.0, silver=(0.62, 0.6, 0.57), seed=3,
                 size=1024):
    """Paint the strand atlas. base/tip are sRGB colours; `grey` is the share of silver strands."""
    from PIL import Image, ImageDraw, ImageFilter  # pylint: disable=import-outside-toplevel
    rng = np.random.default_rng(seed)
    ss = 2
    w = h = size * ss
    tile = w // TILES
    colour = Image.new("RGB", (w, h), tuple(int(c * 255) for c in base))
    alpha = Image.new("L", (w, h), 0)
    dc, da = ImageDraw.Draw(colour), ImageDraw.Draw(alpha)
    base, tip, silver = (np.array(c, np.float64) for c in (base, tip, silver))
    light = float(np.clip((base.mean() - 0.3) / 0.35, 0, 1))  # white hair is translucent: its back strands stay bright
    silver = np.maximum(silver, silver * (1 - light) + tip * light)
    for t in range(TILES):
        if t == SINGLE:
            col = tile / SHADES
            sheen = (tip * 0.35 + tip.mean() * np.array([0.62, 0.65, 0.70])) * 0.145 / max(tip.mean(), 1e-3)  # black hair shines in the colour of the light
            for k in range(SHADES):
                if light > 0.2:
                    tone = (silver, tip)[k % 2] * (0.18, 0.40, 0.66, 0.78, 0.88, 0.97)[k]
                else:
                    tone = (base * 0.55, base * 0.9, base * 0.5 + tip * 0.6, tip * 1.25, silver * 0.62, silver * 1.0)[k] if grey >= 0.05 else \
                        (base * 0.5, base * 0.8, base * 0.5 + tip * 0.5, tip, sheen * 1.6, sheen * 2.4)[k]
                mid = t * tile + (k + 0.5) * col
                for j, off in enumerate((-0.27, 0.25, -0.02)):  # three hairs that meet at the tip; the front one is the longest
                    end, bend = (0.80, 0.9, 1.0)[j], rng.normal(0, 0.05)
                    q = np.linspace(0, 1, 40)
                    x = mid + col * (off * (1 - 0.75 * q ** 1.5) + bend * np.sin(q * 3.1))
                    y = q * end * (h - 1)
                    shade = (0.72, 0.85, 1.08)[j]
                    for i in range(len(q) - 1):
                        fat = min(1.0, 0.55 + 3 * q[i]) * (1 - q[i] ** 2.2)
                        lw = max(1, int(round(col * 0.36 * fat)))
                        fill = tuple(int(v) for v in np.clip(tone * shade * (0.8 + 0.35 * q[i]) * 255, 0, 255))
                        seg = [(x[i], y[i]), (x[i + 1], y[i + 1])]
                        dc.line(seg, fill=fill, width=lw + 4)
                        da.line(seg, fill=255 if fat > 0.12 else 150, width=lw)
            continue
        dense, fine = t in DENSE, t in FINE
        count = 120 if dense else 34 if not fine else 15
        margin = tile * (0.05 if dense else 0.08)
        order = np.linspace(0, 1, count)  # back strands first and darker
        for depth in order:
            root = rng.uniform(margin, tile - margin)
            centre = tile * (0.5 + 0.1 * rng.normal())
            pull = rng.uniform(0.35, 0.95) if dense else rng.uniform(0.0, 0.5)
            end = root + (centre - root) * pull + rng.normal() * tile * 0.03
            length = 0.45 + 0.55 * rng.random() ** 0.8 if dense else rng.uniform(0.5, 0.99)  # uneven ends: a lock thins out
            start = 0.0 if dense else rng.uniform(0.0, 0.08)
            amp, freq, phase = rng.uniform(0.0, 0.035) * tile, rng.uniform(0.5, 1.8), rng.uniform(0, 6.28)
            s = np.linspace(start, length, 30)
            q = (s - start) / (length - start)
            x = root + (end - root) * q ** 1.4 + amp * np.sin(q * freq * 6.28 + phase) * q
            x = np.clip(x, 2, tile - 3) + t * tile
            y = s * (h - 1)
            is_grey = rng.random() < grey
            shade = (0.45 + 0.38 * light + (0.75 - 0.5 * light) * depth) * rng.uniform(0.8 + 0.1 * light, 1.2 - 0.1 * light)
            wide = (rng.uniform(2.0, 3.6) if dense else rng.uniform(2.6, 4.2) if not fine else rng.uniform(5.0, 7.5)) * ss / 2
            for i in range(len(s) - 1):
                c = (silver if is_grey else base + (tip - base) * q[i]) * shade
                fill = tuple(int(v) for v in np.clip(c * 255, 0, 255))
                taper = (1 - q[i] ** 3) * min(1.0, 0.45 + q[i] * 5)
                lw = max(1, int(round(wide * max(taper, 0.25))))
                seg = [(x[i], y[i]), (x[i + 1], y[i + 1])]
                dc.line(seg, fill=fill, width=lw + 2)
                da.line(seg, fill=int(255 * min(1.0, 0.35 + taper)), width=lw)
    # Bleed strand colour into the empty texels, so mip levels do not pick up a halo.
    rgb = np.asarray(colour, np.float64)
    a = np.asarray(alpha, np.float64)[..., None] / 255
    pre = Image.fromarray(np.clip(rgb * a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(14 * ss))
    cov = np.asarray(alpha.filter(ImageFilter.GaussianBlur(14 * ss)), np.float64)[..., None] / 255
    filled = np.asarray(pre, np.float64) / np.maximum(cov, 0.02)
    rgb = np.clip(rgb * a + filled * (1 - a), 0, 255)
    rgb = 255 * (rgb / 255) ** (1 + 0.42 * (1 - light))  # dark hair is darker between its silver strands
    out = np.dstack([rgb, a[..., 0] * 255]).astype(np.uint8)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out, "RGBA").resize((size, size), Image.LANCZOS).save(path)
    return path


def hair_material(name, atlas, roughness=0.6, alpha_power=0.8):
    """Blender preview of the hair cards: painted colour, alpha from the atlas, soft sheen."""
    mat = cast.image_material(name, atlas, roughness, specular=0.025)  # no pale edge on cards seen from the side
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tex = next(n for n in nt.nodes if n.type == "TEX_IMAGE")
    power = nt.nodes.new("ShaderNodeMath")
    power.operation = "POWER"
    power.inputs[1].default_value = alpha_power
    nt.links.new(tex.outputs["Alpha"], power.inputs[0])
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    gloss, add, clear, mix = (nt.nodes.new(f"ShaderNode{k}") for k in ("BsdfGlossy", "AddShader", "BsdfTransparent", "MixShader"))
    gain = nt.nodes.new("ShaderNodeVectorMath")  # each strand shines by its own colour, so a dark moustache shows no grey film
    gain.operation = "MULTIPLY_ADD"
    gain.inputs[1].default_value = (0.45,) * 3
    gain.inputs[2].default_value = (0.003, 0.003, 0.0035)  # even black hair carries a thin line of light
    nt.links.new(tex.outputs["Color"], gain.inputs[0])
    cap = nt.nodes.new("ShaderNodeVectorMath")  # white hair scatters light, it does not mirror the lamps
    cap.operation = "MINIMUM"
    cap.inputs[1].default_value = (0.10, 0.10, 0.10)
    nt.links.new(gain.outputs[0], cap.inputs[0])
    nt.links.new(cap.outputs[0], gloss.inputs["Color"])
    gloss.inputs["Roughness"].default_value = 0.42
    for link in list(bsdf.inputs["Alpha"].links):
        nt.links.remove(link)
    bsdf.inputs["Alpha"].default_value = 1.0
    nt.links.new(bsdf.outputs[0], add.inputs[0])
    nt.links.new(gloss.outputs[0], add.inputs[1])
    nt.links.new(power.outputs[0], mix.inputs[0])
    nt.links.new(clear.outputs[0], mix.inputs[1])
    nt.links.new(add.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "DITHERED"
    mat["hair_cards"] = True
    return mat


# --------------------------------------------------------------------------- roots

def scatter(B, weight, spacing, rng, threshold=0.05):
    """Poisson-like roots on the visible skin where `weight` (per body vertex) is high. The local density
    follows the weight, so a groom thins out towards its edge. Returns (points, normals, weights)."""
    w, n = B.world, B.normals
    tris, tw = [], []
    for p in B.polys:
        if not all(B.visible[i] for i in p):
            continue
        m = float(np.mean([weight[i] for i in p]))
        if m <= threshold:
            continue
        for k in range(1, len(p) - 1):
            tris.append((p[0], p[k], p[k + 1]))
            tw.append(m)
    if not tris:
        return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0)
    tris, tw = np.array(tris), np.array(tw)
    a, b, c = w[tris[:, 0]], w[tris[:, 1]], w[tris[:, 2]]
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
    want = int(area.sum() / (spacing ** 2) * 9)
    pick = rng.choice(len(tris), want, p=area / area.sum())
    r1, r2 = np.sqrt(rng.random(want)), rng.random(want)
    bary = np.stack([1 - r1, r1 * (1 - r2), r1 * r2], 1)
    pts = (w[tris[pick]] * bary[..., None]).sum(1)
    nrm = (n[tris[pick]] * bary[..., None]).sum(1)
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-12
    den = (weight[tris[pick]] * bary).sum(1)
    grid, keep = {}, []
    radii = (spacing / np.sqrt(np.maximum(den, 0.12))).tolist()
    cells = [tuple(c) for c in np.floor(pts / spacing).astype(int).tolist()]
    plain = pts.tolist()
    for i in range(want):  # greedy thinning on a hash grid
        r, cell, (px, py, pz) = radii[i], cells[i], plain[i]
        reach = int(math.ceil(r / spacing))
        ok = True
        for dx in range(-reach, reach + 1):
            for dy in range(-reach, reach + 1):
                for dz in range(-reach, reach + 1):
                    for j in grid.get((cell[0] + dx, cell[1] + dy, cell[2] + dz), ()):
                        qx, qy, qz = plain[j]
                        if (px - qx) ** 2 + (py - qy) ** 2 + (pz - qz) ** 2 < r * r:
                            ok = False
                            break
                    if not ok:
                        break
                if not ok:
                    break
            if not ok:
                break
        if ok:
            grid.setdefault(cell, []).append(i)
            keep.append(i)
    keep = np.array(keep, int)
    return pts[keep], nrm[keep], den[keep]


# --------------------------------------------------------------------------- strands

def unit(v):
    return v / (np.linalg.norm(v, axis=-1, keepdims=True) + 1e-12)


def grow(roots, normals, lengths, field, bvhs, lift, steps=8, inertia=0.55, sink=0.0015, cling=0.0, ease=1.0):
    """Grow one strand per root. field(p, n, s) -> direction per strand; lift(s) -> height above the skin
    (scalar or per strand, metres). ease > 1 takes shorter steps near the root, so that a long strand does not cut
    under the curve of the skull. Returns (paths N x steps+1 x 3, surface normals of the same shape)."""
    n = len(roots)
    if not isinstance(bvhs, (list, tuple)):
        bvhs = [bvhs]
    p = roots - normals * sink
    nrm = normals.copy()
    paths, norms = [p.copy()], [nrm.copy()]
    d = unit(field(roots, normals, 0.0))
    for k in range(1, steps + 1):
        s = (k / steps) ** ease
        target = unit(field(p, nrm, s))
        d = unit(d * inertia + target * (1 - inertia))
        q = p + d * (lengths * (s - ((k - 1) / steps) ** ease))[:, None]
        height = np.broadcast_to(np.asarray(lift(s), np.float64), (n,))
        for i in range(n):  # stay outside the skin (and any other surface given)
            for bvh in bvhs:
                loc, nn, _, dist = bvh.find_nearest(Vector(q[i]))
                if loc is None:
                    continue
                loc, nn = np.array(loc), np.array(nn)
                gap = float((q[i] - loc) @ nn)
                if dist < 0.05:
                    nrm[i] = nn
                if gap < height[i] and dist < 0.05:
                    q[i] = loc + nn * height[i]
                elif cling and bvh is bvhs[0] and gap > height[i] and dist < 0.05:  # combed hair lies on the head
                    q[i] -= nn * (gap - height[i]) * cling
        d = unit(q - p)
        p = q
        paths.append(p.copy())
        norms.append(nrm.copy())
    return np.stack(paths, 1), np.stack(norms, 1)


def cards(name, paths, norms, widths, tiles, material, coll, rng, roll=0.25, shade_centre=None, shade_mix=0.5, taper=0.55,
          v_range=(0.0, 1.0), root=1.0, shades=None, origins=None):
    """One mesh of ribbons along the strands. `roll` tilts cards out of the surface (radians, random);
    shading normals blend the skin normal with the direction from shade_centre."""
    n, m, _ = paths.shape
    t = unit(np.gradient(paths, axis=1))
    across = unit(np.cross(t, norms))
    ang = rng.normal(0, roll, n)[:, None, None]
    out = unit(np.cross(across, t))
    side = across * np.cos(ang) + out * np.sin(ang)
    s = np.linspace(0, 1, m)
    prof = np.asarray(widths)[:, None] * (1 - (1 - taper) * s[None, :] ** 2)
    prof = prof * (root + (1 - root) * np.minimum(1, s * 4))[None, :]  # narrow roots: no square card ends at the hairline
    left = paths - side * prof[..., None] / 2
    right = paths + side * prof[..., None] / 2
    verts = np.stack([left, right], 2).reshape(-1, 3)
    choice = rng.choice(np.asarray(tiles), n)
    flip = rng.random(n) < 0.5
    u0 = (choice + 0.03) / TILES
    u1 = (choice + 0.97) / TILES
    if shades is not None:  # single hairs of the chosen shade
        u0 = (SINGLE + (np.asarray(shades) + 0.04) / SHADES) / TILES
        u1 = (SINGLE + (np.asarray(shades) + 0.96) / SHADES) / TILES
    u0, u1 = np.where(flip, u1, u0), np.where(flip, u0, u1)
    v = 1 - (v_range[0] + (v_range[1] - v_range[0]) * s)  # texture row 0 (root) is at the top of the image
    uv = np.empty((n, m, 2, 2))
    uv[:, :, 0, 0], uv[:, :, 1, 0] = u0[:, None], u1[:, None]
    uv[:, :, :, 1] = v[None, :, None]
    i0 = (np.arange(n)[:, None] * m + np.arange(m - 1)[None, :]).ravel() * 2
    faces = np.stack([i0, i0 + 1, i0 + 3, i0 + 2], 1)
    obj = cast.mesh_object(name, verts, faces.tolist(), coll, uv.reshape(-1, 2), material)
    sn = norms.copy()
    if shade_centre is not None:
        sn = unit(sn * (1 - shade_mix) + unit(paths - np.asarray(shade_centre)) * shade_mix)
    sn = np.repeat(sn.reshape(-1, 3), 2, axis=0)
    obj.data.normals_split_custom_set_from_vertices([tuple(x) for x in sn])
    origin = np.repeat(paths[:, 0] if origins is None else origins, m * 2, axis=0)
    attr = obj.data.attributes.new("strand_root", "FLOAT_VECTOR", "POINT")
    attr.data.foreach_set("vector", origin.astype(np.float32).ravel())
    obj[ROLE] = "groom"
    obj["hair_cards"] = True
    return obj


def join(objs, name):
    objs = [o for o in objs if o is not None]
    first = objs[0]
    if len(objs) > 1:
        with bpy.context.temp_override(active_object=first, object=first, selected_objects=objs, selected_editable_objects=objs):
            bpy.ops.object.join()
    first.name = first.data.name = name
    return first


def face_keys(obj, B, key_names, k=3, reach=0.012):
    """Face shapes for a groom: every card takes the skin's movement at its root as one rigid shift."""
    body = B.obj
    keys = body.data.shape_keys.key_blocks
    count = len(body.data.vertices)
    basis = np.empty(count * 3)
    body.data.shape_keys.reference_key.data.foreach_get("co", basis)
    rot = np.array(body.matrix_world.to_3x3())
    n = len(obj.data.vertices)
    root = np.empty(n * 3, np.float32)
    obj.data.attributes["strand_root"].data.foreach_get("vector", root)
    root = root.reshape(-1, 3)
    uniq, inverse = np.unique(np.round(root, 6), axis=0, return_inverse=True)
    inverse = inverse.reshape(-1)
    vis = np.flatnonzero(B.visible)
    tree = kdtree.KDTree(len(vis))
    for i in vis:
        tree.insert(Vector(B.world[i]), int(i))
    tree.balance()
    idx, wgt = [], []
    for p in uniq:
        hits = tree.find_n(Vector(p), k)
        d = np.array([h[2] for h in hits])
        ww = 1 / np.maximum(d, 1e-5)
        idx.append([h[1] for h in hits])
        wgt.append(ww / ww.sum() * (1.0 if d.min() < reach else 0.0))
    idx, wgt = np.array(idx), np.array(wgt)
    local = np.empty(n * 3)
    obj.data.vertices.foreach_get("co", local)
    local = local.reshape(-1, 3)
    inv = np.array(obj.matrix_world.inverted().to_3x3())
    made = []
    for name in key_names:
        if name not in keys:
            continue
        co = np.empty(count * 3)
        keys[name].data.foreach_get("co", co)
        d = (co - basis).reshape(-1, 3) @ rot.T
        move = (d[idx] * wgt[..., None]).sum(1)
        if np.abs(move).max() < 2e-5:
            continue
        if obj.data.shape_keys is None:
            obj.shape_key_add(name="Basis", from_mix=False)
        key = obj.data.shape_keys.key_blocks.get(name) or obj.shape_key_add(name=name, from_mix=False)
        key.data.foreach_set("co", (local + move[inverse] @ inv.T).astype(np.float32).ravel())
        key.value = 0.0
        made.append(name)
    obj[cast.FACE_KEYS_PROP] = json.dumps(made)
    return made


# --------------------------------------------------------------------------- head measurements

class Head:
    """Face and scalp measurements used by the grooms."""

    def __init__(self, B, L):
        self.B, self.L = B, L
        w = B.world
        ears = L["ears"]
        self.ear_y = float(ears[:, 1].mean())
        self.ear_x = float(np.abs(ears[:, 0]).mean())
        self.ear_top = float(ears[:, 2].max())
        self.ear_low = float(ears[:, 2].min())
        self.mouth = L["mouth"]
        self.lip_half = float(np.abs(L["lips"][:, 0] - self.mouth[0]).max())
        self.top = L["top"]
        scalp = L["scalp"]
        self.centre = np.array([0.0, float((scalp[:, 1].min() + scalp[:, 1].max()) / 2), self.ear_top + 0.01])
        self.front_y = float(scalp[:, 1].min())
        self.back_y = float(w[B.visible & (B.weights("Head") > 0.5)][:, 1].max())
        self.nape = np.array([0.0, float(np.percentile(w[B.visible & (B.weights("Neck") > 0.5)][:, 1], 96)), self.ear_low - 0.03])


# --------------------------------------------------------------------------- scalp hair

def scalp_weight(B, L, H, hairline=0.0, temples=0.0, nape=0.03, sideburn=0.02, bald=0.0):
    """Soft per-vertex hair weight. hairline > 0 raises the front line, temples > 0 cuts the corners back,
    bald > 0 clears the crown (0.5 receded, 1.0 only a fringe round the back and sides)."""
    import cast_garments as gar  # pylint: disable=import-outside-toplevel
    w = B.world
    x, y, z = np.abs(w[:, 0]), w[:, 1], w[:, 2]
    region = gar.hair_region(B, L, nape_drop=nape, sideburn=sideburn).astype(np.float64)
    if hairline or temples:
        cut = H.front_y + hairline + temples * np.clip((x - 0.025) / 0.035, 0, 1)
        region *= ~((y < cut) & (z > H.ear_top + 0.012))
    if bald:
        level = H.ear_top + 0.075 * (1 - bald) + 0.012
        dome = np.clip((z - level) / 0.02, 0, 1)
        region *= 1 - dome * np.clip(bald * 1.6, 0, 1)
    soft = gar.diffuse(region, B.edges, 2, keep=0.55) * ~B.group("ears")
    P = getattr(B, "portrait", None)
    marks = getattr(B, "face_marks", None)
    if P is None and marks:  # asked for before the face is painted
        import cast_portrait  # pylint: disable=import-outside-toplevel
        P = cast_portrait.Portrait(B, marks)
    if P is not None and P.marks.get("hair"):  # in front of the ears the hairline is the one in the picture
        ahead = np.clip((H.ear_y + 0.004 - y) / 0.012, 0, 1) * (z > H.ear_low) * (B.weights("Head", "Neck") > 0.3)
        soft = soft * (1 - ahead) + P.read(P.region("hair", 7, grow=48), w) * ahead * ~B.group("ears")
    from mathutils.kdtree import KDTree  # pylint: disable=import-outside-toplevel
    ear = w[B.group("ears")]  # nothing grows on the ear or in front of its lower half
    tree = KDTree(len(ear))
    for i, q in enumerate(ear):
        tree.insert(q, i)
    tree.balance()
    for i in np.flatnonzero((soft > 0) & (z < H.ear_top + 0.002) & (y < H.ear_y + 0.012)):  # it would lie across the ear on its way back
        soft[i] *= np.clip((tree.find(w[i])[2] - 0.004) / 0.005, 0, 1)
    return np.clip(soft * B.visible, 0, 1)


def one_piece(B, weight):
    """Hair without stray islands in front of the hairline."""
    import cast_garments as gar  # pylint: disable=import-outside-toplevel
    return weight * np.clip((gar.diffuse(weight, B.edges, 4, keep=0.4) - 0.30) / 0.15, 0, 1)


def outward(p, H):
    return unit(p - H.centre)


STYLES = {}


def style(fn):
    STYLES[fn.__name__] = fn
    return fn


@style
def swept_back(p, n, s, H, rng, o):
    d = np.stack([p[:, 0] * 2.2, np.full(len(p), 1.0), -0.15 - 1.1 * np.clip((p[:, 1] - H.centre[1]) / 0.08, 0, 1.4)], 1)
    side = (p[:, 2] < H.ear_top + 0.03)[:, None]
    return np.where(side, d * [0.4, 1, 1] + [0, 0, -0.35], d)


@style
def wavy_back(p, n, s, H, rng, o):
    """Full wavy hair thrown back and to the sides from a loose parting."""
    part = o.get("part", 0.02)
    away = np.where(p[:, 0] > part, 1.0, -1.0)
    top = np.clip((p[:, 2] - H.ear_top - 0.02) / 0.05, 0, 1)
    rear = np.clip((p[:, 1] - H.centre[1]) / 0.07, 0, 1.3)
    rise = np.clip((H.front_y + 0.045 - p[:, 1]) / 0.04, 0, 1) * (1 - s)  # stands up at the forehead, then falls back
    if o.get("fall"):  # loose locks over the forehead
        return np.stack([away * 0.35, np.full(len(p), -0.5 * (1 - s)), np.full(len(p), -0.9)], 1)
    away = away * np.clip(np.abs(p[:, 0] - part) / 0.03, 0.15, 1)  # no bald line where the hair divides
    return np.stack([away * (0.55 * top + 0.12), 0.95 - 0.55 * rear, 0.75 * rise - 0.25 - 0.95 * rear - 0.75 * (1 - top)], 1)


@style
def side_part(p, n, s, H, rng, o):
    part = o.get("part", 0.03)
    away = np.where(p[:, 0] > part, 1.0, -1.0)
    crown = np.clip((p[:, 1] - H.centre[1] + 0.01) / 0.04, 0, 1)  # behind the crown the parting closes
    away = away * (1 - crown * (1 - np.clip(np.abs(p[:, 0]) / 0.06, 0, 1)))
    front = np.clip((H.centre[1] - p[:, 1]) / 0.08, 0, 1)
    away = away * np.clip(np.abs(p[:, 0] - part) / 0.022, 0.35 + 0.65 * front ** 2, 1)  # combed back beside the parting, so that it stays a thin line
    down = np.clip(np.abs(p[:, 0]) / 0.07, 0, 1.2)
    return np.stack([away * (1.1 - 0.5 * down), 0.55 - 0.15 * front, -0.1 - 1.2 * np.maximum(down, crown)], 1)


@style
def crop(p, n, s, H, rng, o):
    """Short hair lying forward and down from the crown."""
    crown = np.array([0.012, H.centre[1] + 0.035, H.top])
    d = unit(p - crown)
    d[:, 2] -= 0.35
    return d + n * (0.35 * (1 - s))


@style
def centre_part_back(p, n, s, H, rng, o):
    """Parted in the middle, drawn over the ears to a gather point at the nape (bun or plait)."""
    g = o["gather"]
    to = unit(g - p)
    sign = np.where(p[:, 0] >= 0, 1.0, -1.0)
    front = np.clip((H.centre[1] + 0.03 - p[:, 1]) / 0.09, 0, 1)[:, None]
    side = np.stack([sign * 0.85, np.full(len(p), 0.75), -o.get("dip", 0.5) * np.clip(np.abs(p[:, 0]) / 0.045, 0.1, 1)], 1)  # beside the parting along the hairline, not down over the forehead
    keep = np.clip((np.abs(p[:, 0]) - 0.045) / 0.03, 0, 1)[:, None]
    d = to * (1 - front * (1 - keep)) + side * front * (1 - keep) + to * 0.35
    above = np.clip((H.ear_top + 0.016 - p[:, 2]) / 0.012, 0, 1) * np.clip((H.ear_y + 0.014 - p[:, 1]) / 0.010, 0, 1)
    return np.where(above[:, None] > 0, d * (1 - above[:, None]) + np.stack([sign * -0.12, np.ones(len(p)), np.full(len(p), 0.95)], 1) * above[:, None], d)  # over the ear, not across it


@style
def drawn_up(p, n, s, H, rng, o):
    """Drawn up to a gather point on the crown (topknot)."""
    return unit(o["gather"] - p) + n * 0.12


@style
def loose_long(p, n, s, H, rng, o):
    sign = np.where(p[:, 0] >= 0, 1.0, -1.0)
    up = np.clip((p[:, 2] - H.ear_top) / 0.08, 0, 1)
    return np.stack([sign * (0.7 * up + 0.1), 0.45 * up + 0.05, -0.35 - 0.8 * (1 - up)], 1)


def scalp_hair(B, L, H, name, material, coll, rng, weight, kind="swept_back", length=0.1, spread=0.25, width=0.011,
               spacing=0.0062, volume=0.008, layers=2, steps=8, roll=0.18, curl=0.0, surfaces=(), under_hat=False, cling=None, edge=0.3, clump=0.55, lock=0.013, **opts):
    """Scalp hair in one or more layers. `length` may be a function of the root positions."""
    fn = STYLES[kind]
    cling = {"swept_back": 0.7, "side_part": 0.55, "crop": 0.4, "centre_part_back": 0.6, "wavy_back": 0.4}.get(kind, 0.0) if cling is None else cling
    pieces = []
    long_ = kind in ("centre_part_back", "drawn_up")
    tuck = 0.72 if kind == "wavy_back" else 0.35  # full hair bends back to the head at its ends
    for layer in range(layers):
        gap = spacing * (1.0 if layer == 0 else 1.25)
        roots, nrm, den = scatter(B, weight, gap, rng, threshold=edge)
        if not len(roots):
            continue
        base = length(roots) if callable(length) else np.full(len(roots), float(length))
        size = base * rng.uniform(1 - spread, 1 + spread, len(roots)) * (0.55 + 0.45 * np.clip(den * 1.4, 0, 1))
        if kind in ("centre_part_back", "drawn_up"):
            size = np.linalg.norm(opts["gather"] - roots, axis=1) * rng.uniform(1.0, 1.16, len(roots))
        # Hair in front of the ear is a sideburn: it grows down and leaves the ear free.
        burn = np.zeros(len(roots)) if kind not in ("swept_back", "side_part", "crop") else (
            np.clip((H.ear_top + 0.006 - roots[:, 2]) / 0.010, 0, 1) * np.clip((H.ear_y + 0.004 - roots[:, 1]) / 0.006, 0, 1))
        size = size * (1 - burn) + np.minimum(size, 0.016) * burn
        if kind == "side_part":  # hair above the ear ends on it: longer, the ear would push it out like a wing
            over = np.clip(1 - (np.abs(roots[:, 1] - H.ear_y) - 0.016) / 0.010, 0, 1) * (roots[:, 2] > H.ear_top)
            size = size * (1 - over) + np.minimum(size, (roots[:, 2] - H.ear_top) * 1.1 + 0.010) * over
        stray = 0.13 * opts.get("stray", 1.0)  # combed hair strays less
        noise = rng.normal(0, stray, (len(roots), 3))
        # Locks: strands near one another share a wave, a lift and, towards the tip, a path.
        heads = roots[rng.permutation(len(roots))[:max(3, int(len(roots) * (gap / lock) ** 2 * 1.4))]]
        mine = np.argmin(np.linalg.norm(roots[:, None] - heads[None], axis=2), axis=1)
        wave_phase = (roots @ [38.0, 31.0, 45.0]) + rng.uniform(-0.7, 0.7, len(heads))[mine]
        noise = noise * 0.45 + rng.normal(0, stray, (len(heads), 3))[mine]
        size = size * rng.uniform(0.86, 1.14, len(heads))[mine]
        full = volume(roots) if callable(volume) else volume
        height = (0.0012 + full * (0.35 + 0.65 * layer / max(layers - 1, 1)) * np.clip(den, 0.15, 1)) * rng.uniform(0.7, 1.15, len(roots))

        def field(p, n, s, noise=noise, phase=wave_phase, burn=burn[:, None]):
            d = unit(fn(p, n, s, H, rng, opts)) * (1 - burn) + np.array([0, 0.22, -1.0]) * burn + noise * (1 - 0.6 * burn)
            if curl:
                side = np.cross(d, n)
                d = d + side * (curl * np.sin(phase + s * opts.get("curl_turns", 2.5) * 6.28))[:, None]
            return d

        def lift(s, height=height):
            return height * min(1.0, 0.25 + s * 2.2) * (1.0 - tuck * s ** 1.6)

        paths, norms = grow(roots, nrm, size, field, [B.bvh, *surfaces], lift, steps=steps + 5 * long_, cling=cling, ease=1.5 if long_ else 1.0, sink=0.0004 if long_ else 0.0015)
        if clump:
            rel = paths - paths[:, :1]
            total = np.maximum(np.bincount(mine, minlength=len(heads)), 1)[:, None, None]
            mean, base_at = np.zeros((len(heads), *paths.shape[1:])), np.zeros((len(heads), 1, 3))
            np.add.at(mean, mine, rel)
            np.add.at(base_at, mine, paths[:, :1])
            guide = (mean / total + base_at / total)[mine]
            t = (np.linspace(0, 1, paths.shape[1]) ** 1.3)[None, :, None] * clump
            paths = paths * (1 - t) + (guide + (paths - guide) * 0.15) * t
        w = width * rng.uniform(0.75, 1.25, len(roots)) * (0.6 + 0.4 * np.clip(den, 0, 1))
        tiles = DENSE if layer < layers - 1 or layers == 1 else (*DENSE, *WISP)
        pieces.append(cards(f"{name}_{layer}", paths, norms, w, tiles, material, coll, rng, roll=roll, shade_centre=H.centre, root=0.22,
                            taper=opts.get("taper", 0.35)))
    return join(pieces, name)


def strand_tube(name, path, radius, material, coll, rng, turns=0.0, segments=14, repeat=1.0):
    """Solid lock along a path (plait strands, buns): a tube textured with the dense tiles, running lengthwise."""
    path = np.asarray(path, np.float64)
    r = np.broadcast_to(np.asarray(radius, np.float64), (len(path),))
    s = np.linspace(0, 1, len(path))
    v, f, uv = cast.sweep(path, r, r * 0.86, segments, twist=s * turns * 6.28, cap=True)
    tile = rng.choice(DENSE)
    uv = np.stack([(tile + 0.12 + 0.76 * (1 - np.abs(uv[:, 0] * 2 - 1))) / TILES,
                   0.9 - 0.55 * ((np.repeat(s, segments) * repeat) % 1.0)], 1)
    obj = cast.mesh_object(name, v, f, coll, uv, material)
    origin = np.repeat(path[:1], len(v), axis=0)
    attr = obj.data.attributes.new("strand_root", "FLOAT_VECTOR", "POINT")
    attr.data.foreach_set("vector", origin.astype(np.float32).ravel())
    obj[ROLE] = "groom"
    obj["hair_cards"] = True
    return obj


def bun(name, centre, radius, facing, material, coll, rng, flatten=0.62):
    """Coiled bun: overlapping spiral locks on a flattened ball, plus a few loose cards over it."""
    facing = unit(np.asarray(facing, np.float64))
    a = unit(np.cross(facing, [0, 0, 1.0]) + 1e-6)
    b = np.cross(facing, a)
    pieces = []
    for ring, (r, lift, thick) in enumerate(((0.72, 0.05, 0.40), (0.46, 0.34, 0.36), (0.2, 0.52, 0.32))):
        t = np.linspace(0, 2 * np.pi * 1.12, 40) + ring * 1.7
        wob = 1 + 0.05 * np.sin(t * 3 + ring)
        path = centre + radius * ((np.cos(t) * r * wob)[:, None] * a + (np.sin(t) * r * wob)[:, None] * b
                                  + (lift * flatten + 0.05 * np.sin(t * 0.5))[:, None] * facing)
        pieces.append(strand_tube(f"{name}_{ring}", path, np.full(40, radius * thick), material, coll, rng, turns=1.6, repeat=2.0))
    return join(pieces, name)


def plait(name, path, radius, material, coll, rng, turns=7):
    """Three-strand plait along a path, tapering to the end."""
    path = np.asarray(path, np.float64)
    n = turns * 14
    s = np.linspace(0, 1, n)
    src = np.linspace(0, 1, len(path))
    core = np.stack([np.interp(s, src, path[:, k]) for k in range(3)], 1)
    t, nn, bb = cast.frame_along(core, up_hint=(0, 1, 0))
    r = radius * (1 - 0.55 * s ** 1.5)
    pieces = []
    for k in range(3):
        ph = s * turns * 2 * np.pi + k * 2 * np.pi / 3
        strand = core + nn * (np.sin(ph) * r * 0.85)[:, None] + bb * (np.sin(2 * ph) * r * 0.42)[:, None]
        pieces.append(strand_tube(f"{name}_{k}", strand, r * 0.62, material, coll, rng, turns=1.0, segments=10, repeat=turns / 2))
    return join(pieces, name)


# --------------------------------------------------------------------------- face hair from the portrait

def portrait_roots(B, key, spacing, rng, reach=0.07):
    """Roots on the skin where the portrait shows hair (see cast_portrait.Portrait), as dense as it is there."""
    P = B.portrait
    middle = B.world[B.visible & (B.portrait_cover > 0.5)].mean(axis=0)
    zone = ((np.linalg.norm(B.world - middle, axis=1) < reach * 2) & B.visible).astype(float)
    dens = np.where(zone > 0, P.density(key, B.world), 0)
    near = np.array(dens)
    for _ in range(2):  # the net is coarser than the hair: take the neighbours too, the points decide
        np.maximum.at(near, B.edges[:, 0], near[B.edges[:, 1]])
        np.maximum.at(near, B.edges[:, 1], near[B.edges[:, 0]])
    pts, nrm, _ = scatter(B, (near > 0.03).astype(float), spacing, rng)
    den = P.density(key, pts)
    keep = (den > 0.12) & (rng.random(len(pts)) < den * 1.6)
    return pts[keep], nrm[keep], den[keep]


def portrait_brows(B, H, name, material, coll, rng, spacing=0.0011, length=0.0085, width=0.0016, inner=0.0):
    """Brow hairs as pictured: up at the inner end, then outwards along the brow."""
    roots, nrm, den = portrait_roots(B, "brow", spacing, rng)
    apart = np.abs(roots[:, 0]) > inner * rng.uniform(0.85, 1.25, len(roots))  # the frown between the brows is shade, not hair
    roots, nrm, den = roots[apart], nrm[apart], den[apart]
    sign, ax = np.sign(roots[:, 0]), np.abs(roots[:, 0])
    t = (ax - np.percentile(ax, 1)) / (np.percentile(ax, 99) - np.percentile(ax, 1))
    line = np.polyfit(ax, roots[:, 2], 3)  # spine of the brow
    slope = np.polyval(np.polyder(line), ax)
    off = np.clip((roots[:, 2] - np.polyval(line, ax)) / 0.004, -1, 1)  # the edges comb towards the spine
    up = slope - off * 0.45 + np.interp(t, [0, 0.12, 0.35, 1], [1.4, 0.7, 0.2, 0.0])
    noise = rng.normal(0, 0.13, (len(roots), 3))
    d = np.stack([sign, np.full(len(roots), 0.15), up], 1)
    size = length * rng.uniform(0.7, 1.2, len(roots)) * np.interp(t, [0, 0.2, 0.8, 1], [0.7, 1, 0.85, 0.6]) * (0.6 + 0.4 * den)
    paths, norms = grow(roots, nrm, size, lambda p, n, s: unit(d) + noise, B.bvh, lambda s: 0.0003 + 0.0009 * math.sin(math.pi * min(1, s * 0.8 + 0.2)), steps=4, sink=0.0004)
    return cards(name, paths, norms, np.full(len(roots), width), FINE, material, coll, rng, roll=0.12)


def picture_ground(P, box, cell, weight):
    """Distance from the portrait's camera to the skin and the skin's normal on a grid of pixels; the nose does not count."""
    from cast_face import FACING, rotation  # pylint: disable=import-outside-toplevel
    turn, f = (rotation(P.cam[:3]) @ FACING).T, np.exp(P.cam[5] + P.cam[6])
    xs, ys = np.arange(box[0], box[2] + cell, cell, float), np.arange(box[1], box[3] + cell, cell, float)
    gx, gy = np.meshgrid(xs, ys)

    def rays(q):
        d = np.stack([(q[..., 0] - P.cam[3]) / f, (q[..., 1] - P.cam[4]) / f, np.ones(q.shape[:-1])], -1) @ turn.T
        return d / np.linalg.norm(d, axis=-1, keepdims=True)
    d = rays(np.stack([gx, gy], -1))
    far, nrm = np.full(gx.shape, np.nan), np.zeros((*gx.shape, 3))
    for i in np.ndindex(gx.shape):
        hit = P.B.bvh.ray_cast(Vector(P.eye), Vector(d[i]))
        if hit[0] is not None:
            far[i], nrm[i] = hit[3], hit[1]
    x, y = (gx - gx.mean()) / np.ptp(gx), (gy - gy.mean()) / np.ptp(gy)
    A = np.stack([np.ones_like(x), x, y, x * x, x * y, y * y], -1)
    ok = np.isfinite(far)
    much = weight(np.stack([gx, gy], -1)) + 0.02
    w = ok * much
    for _ in range(12):
        fit = np.linalg.lstsq((A * w[..., None])[ok], (far * w)[ok], rcond=None)[0]
        off = np.where(ok, np.nan_to_num(far) - A @ fit, 0)
        w = np.where(ok, much / (1 + (off / 0.004) ** 2), 0)
    base = A @ fit
    far = np.where(ok, np.maximum(np.nan_to_num(far), base - 0.014), base)
    for _ in range(3):  # hair bridges the small hollows
        p = np.pad(far, 1, mode="edge")
        far = (4 * far + p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:]) / 8
    nrm = np.where(ok[..., None], nrm, -d)
    return rays, far, unit(nrm), (box[0], box[1], cell)


def portrait_moustache(B, H, name, material, coll, rng, length=0.011, spacing=0.00085, width=0.00075, volume=0.0036, loose=1.0, grey=0.0, light=False,
                       down=0.55, tip_lift=0.004, fade=0.0):
    """The pictured moustache hair by hair: every hair starts where the portrait shows hair, follows the direction the hairs have
    there, ends at the pictured edge (`loose`: how far some stray over it) and takes the shade of its place.
    fade: 1 lets skin show between the hairs where the portrait shows it (short bristles)."""
    from cast_portrait import LUMA, blur, sample  # pylint: disable=import-outside-toplevel
    P = B.portrait
    k = P.scale
    ppm = float(np.exp(P.cam[5]))  # pixels per metre at the face
    guide = np.array(P.marks["guide"], float)
    seg = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(guide, axis=0), axis=1))])
    t = np.linspace(0, 1, 140)
    spine = np.stack([np.interp(t * seg[-1], seg, guide[:, j]) for j in range(2)], 1)
    for _ in range(25):
        spine[1:-1] = (spine[:-2] + 2 * spine[1:-1] + spine[2:]) / 4
    along = unit(np.gradient(spine, axis=0))
    pad = 0.012 * ppm
    marks = np.vstack([np.array(P.marks["moustache"], float), guide])
    x0, y0 = np.maximum(marks.min(0) - pad, 0).astype(int)
    x1, y1 = np.minimum(marks.max(0) + pad, np.array(P.size) - 1).astype(int)
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(float)
    # Place: the marked polygon, and past it a tip that thins out along the guide.
    body = P.region("moustache", 1.5)[y0:y1, x0:x1]
    inner = blur(body, 3 * k)
    inside = sample(inner, spine - [x0, y0])[:, 0]
    tip0 = int(np.flatnonzero(inside > 0.45).max()) if (inside > 0.45).any() else len(t) - 1
    tip0 = max(tip0 - 6, 0)
    wide = 0.0
    for r in np.arange(1, 0.012 * ppm, 1.0):  # half width of the moustache where the tip begins
        cross = np.array([-along[tip0][1], along[tip0][0]])
        if min(sample(body, (spine[tip0] + side * r * cross - [x0, y0])[None])[0, 0] for side in (-1, 1)) < 0.5:
            wide = r
            break
    place = body.copy()
    for i in range(tip0, len(t)):
        r = wide * (1 - (i - tip0) / max(len(t) - 1 - tip0, 1)) ** 0.8 + 0.0004 * ppm
        place = np.maximum(place, np.clip(r + 0.5 - np.hypot(xx - spine[i, 0], yy - spine[i, 1]), 0, 1))
    thick = np.clip(blur(place, 0.0022 * ppm) * 1.7 - 0.55, 0.05, 1)
    # Direction of the pictured hairs: lines of equal brightness.
    lum = np.log(P.photo[y0:y1, x0:x1] @ LUMA + 0.004)
    soft = blur(lum, max(1.0, 1.2 * k))
    gy, gx = np.gradient(soft)
    w = place + 1e-4
    s = 6 * k
    xx_, yy_, xy_ = (blur(v * w, s) / blur(w, s) for v in (gx * gx, gy * gy, gx * gy))
    angle = 0.5 * np.arctan2(2 * xy_, xx_ - yy_) + np.pi / 2
    sure = np.sqrt((xx_ - yy_) ** 2 + 4 * xy_ ** 2) / (xx_ + yy_ + 1e-9)
    near = np.argmin(np.stack([(xx[::4, ::4] - q[0]) ** 2 + (yy[::4, ::4] - q[1]) ** 2 for q in spine[::2]]), 0) * 2
    near = np.repeat(np.repeat(near, 4, 0), 4, 1)[:yy.shape[0], :xx.shape[1]]
    share = near / (len(t) - 1)
    free = smoothstep(share, max(t[tip0] - 0.12, 0.4), min(t[tip0] + 0.10, 1.0)) if tip0 < len(t) - 8 else np.zeros_like(share)
    want = along[near] + np.stack([np.zeros_like(share), down * (1 - free)], -1)
    want = unit(want)
    line = np.stack([np.cos(angle), np.sin(angle)], -1)
    agree = (line * want).sum(-1)
    line *= np.sign(agree)[..., None]
    trust = np.clip(sure * 1.6, 0, 1) * smoothstep(np.abs(agree), 0.15, 0.6) * (1 - 0.7 * free)
    to_spine = (spine[near] - np.stack([xx, yy], -1)) / max(wide, 1.0)
    flow = unit(want * (1 - trust[..., None]) + line * trust[..., None] + np.clip(to_spine, -1, 1) * (0.45 * free)[..., None])
    flow = unit(blur(flow.astype(np.float32), 2 * k))

    rays, far, nrm, (gx0, gy0, cell) = picture_ground(P, (x0, y0, x1, y1), max(3, int(round(0.0008 * ppm))),
                                               lambda q: sample(place, q - [x0, y0])[..., 0])
    hairy = blur(P.hairiness()[y0:y1, x0:x1], 2 * k)
    top = np.percentile(lum[place > 0.6], [4, 96])
    sheets = []
    for side in (-1, 1):  # the seen half and its other half, each with its own hairs
        step = spacing * ppm
        px, py = np.meshgrid(np.arange(x0, x1, step), np.arange(y0, y1, step))
        p = np.stack([px.ravel(), py.ravel()], 1) + rng.uniform(-0.5, 0.5, (px.size, 2)) * step
        at = p - [x0, y0]
        keep = (sample(place, at)[:, 0] > 0.35) & (rng.random(len(p)) < (0.45 + 0.75 * sample(hairy, at)[:, 0]) * (1 - fade) + fade * np.clip(1.5 * sample(hairy, at)[:, 0] - 0.12, 0.03, 1))
        p = p[keep]
        n = len(p)
        reach = length * ppm * rng.uniform(0.6, 1.2, n)
        fine = 24
        path = np.empty((n, fine + 1, 2))
        path[:, 0] = p
        wild = rng.random(n) < 0.07 * loose  # a few hairs leave the bundle and catch the light
        lean = rng.normal(0, 0.10 * loose, n) * np.where(wild, 3.5, 1)  # every hair keeps its own small deviation
        for i in range(fine):
            d = sample(flow, path[:, i] - [x0, y0])
            turned = np.stack([d[:, 0] - lean * d[:, 1], d[:, 1] + lean * d[:, 0]], 1)
            path[:, i + 1] = path[:, i] + unit(turned) * (reach / fine)[:, None]
        held = sample(place, path.reshape(-1, 2) - [x0, y0]).reshape(n, -1) > 0.4
        out = np.where(held.all(1), fine, np.argmin(held, 1)) / fine
        stray = (rng.exponential(0.0007 * loose, n) + wild * 0.0022) * ppm / reach
        end = np.clip(out + stray, 0.0012 * ppm / reach, 1)
        steps = 6
        go = end[:, None] * np.linspace(0, 1, steps + 1)[None] * fine
        lo = np.minimum(go.astype(int), fine - 1)
        fr = (go - lo)[..., None]
        row = np.arange(n)[:, None]
        path = path[row, lo] * (1 - fr) + path[row, lo + 1] * fr
        flat = path.reshape(-1, 2)
        g = (flat - [gx0, gy0]) / cell
        depth, normal = sample(far, g)[:, 0], unit(sample(nrm, g))
        ray = rays(flat)
        s_ = np.tile(np.linspace(0, 1, steps + 1), n)
        layer = np.repeat(rng.random(n) ** 0.8, steps + 1)
        dome = sample(thick, flat - [x0, y0])[:, 0]
        off_tip = sample(free, flat - [x0, y0])[:, 0]
        height = 0.0002 + volume * dome * layer * np.minimum(1, 0.25 + 2.5 * s_) * (1 - 0.55 * off_tip) + tip_lift * off_tip
        height += np.repeat(0.0005 * loose * rng.random(n) + wild * rng.uniform(0.0008, 0.0022, n), steps + 1) * s_ ** 2
        height = np.where((s_ == 0) & (off_tip < 0.05) & (layer < 0.6), -0.0004, height)
        pts = P.eye + ray * (depth - height / np.maximum(-(normal * ray).sum(1), 0.45))[:, None]
        idx = sample(near.astype(float), flat - [x0, y0])[:, 0].astype(int)
        c = spine[idx]
        gc = (c - [gx0, gy0]) / cell
        core = P.eye + rays(c) * (sample(far, gc)[:, 0] + 0.002)[:, None]
        around = pts - core
        normal = unit(normal + np.clip(around / 0.006, -1, 1) * 0.8)
        pts, normal = pts.reshape(n, -1, 3), normal.reshape(n, -1, 3)
        root = P.eye + rays(spine[np.minimum(idx.reshape(n, -1)[:, 0], tip0)]) * sample(far, (spine[np.minimum(idx.reshape(n, -1)[:, 0], tip0)] - [gx0, gy0]) / cell)
        origin = np.where((off_tip.reshape(n, -1)[:, 0] > 0.05)[:, None], root, pts[:, 0])
        tone = sample(blur(lum, 0.8 * k), flat - [x0, y0])[:, 0].reshape(n, -1)[:, :-1].mean(1)
        ok = pts[..., 0].max(1) < 0.0006
        # Half by the picture, half by chance: light and dark hairs lie side by side; over the cheek the picture shows skin.
        rank = np.argsort(np.argsort(tone / max(float(tone.std()), 1e-3) + rng.normal(0, 1.0, n))) / max(n - 1, 1)
        rank = np.where(off_tip.reshape(n, -1)[:, 0] > 0.1, rng.random(n), rank)
        if light:
            q = np.clip((tone - top[0]) / (top[1] - top[0]), 0, 1)
            shade = np.digitize(q + rng.normal(0, 0.05, n), [0.22, 0.42, 0.60, 0.75, 0.88])
        elif grey >= 0.05:
            shade = np.where(rank > 1 - grey * 0.55, 5, np.where(rank > 1 - grey, 4, np.minimum((rank / max(1 - grey, 0.01) * 4).astype(int), 3)))
        else:
            shade = np.minimum((rank ** 1.3 * SHADES).astype(int), SHADES - 1)
        top_shade = SHADES - 1 - (rng.random(n) < 0.4)
        if grey >= 0.05 and not light:  # only greying men have white strays
            top_shade = np.where(rng.random(n) < grey * 2, top_shade, 3)
        shade = np.where(wild, top_shade, shade)
        if side > 0:
            pts, normal, origin = pts * [-1, 1, 1], normal * [-1, 1, 1], origin * [-1, 1, 1]
        size = width * rng.uniform(0.75, 1.25, n) * (1 - 0.25 * off_tip.reshape(n, -1)[:, 0])
        sheets.append(cards(f"{name}_{side}", pts[ok], normal[ok], size[ok], FINE, material, coll, rng, roll=0.5, taper=0.55, shades=shade[ok], origins=origin[ok]))
    print("[hair] moustache:", sum(len(o.data.polygons) for o in sheets) // 6, "hairs, tip from", round(float(t[tip0]), 2), flush=True)
    return join(sheets, name)


def pick_shades(chance, grey=0.0, light=False):
    """Column of the single-hair tile for every hair: 0 dark .. 5 light."""
    if light:
        return np.digitize(chance, [0.06, 0.16, 0.35, 0.6, 0.85])
    if grey >= 0.05:
        return np.where(chance > 1 - grey * 0.55, 5, np.where(chance > 1 - grey, 4, np.minimum((chance / max(1 - grey, 0.01) * 4).astype(int), 3)))
    return np.minimum((chance ** 1.3 * SHADES).astype(int), SHADES - 1)


def portrait_beard(B, H, name, material, coll, rng, length=0.0095, spacing=0.0013, width=0.0007, volume=0.0026, curl=0.3, chin_extra=0.0, down=1.0, back=0.35,
                   grey=0.0, light=False):
    """Beard as dense as pictured: down the cheeks, forward and down on the chin."""
    roots, nrm, den = portrait_roots(B, "beard", spacing, rng)
    ax = np.abs(roots[:, 0])
    chin = np.clip(1 - ax / 0.045, 0, 1) * np.clip((H.mouth[2] - 0.004 - roots[:, 2]) / 0.03, 0, 1)
    size = (length + chin_extra * chin) * rng.uniform(0.65, 1.2, len(roots)) * (0.5 + 0.5 * den)
    noise = rng.normal(0, 0.26, (len(roots), 3))
    phase = rng.uniform(0, 6.28, len(roots))
    fall = np.stack([np.zeros(len(roots)), -0.45 * chin + back * (1 - chin) * 0.0, np.full(len(roots), -down)], 1) + noise

    def field(p, n, s):
        return fall + n * 0.35 + np.stack([np.sin(phase + s * 7), np.zeros(len(p)), np.zeros(len(p))], 1) * curl
    thick = 0.0005 + volume * np.clip(den, 0.2, 1) * rng.uniform(0.5, 1.2, len(roots))
    paths, norms = grow(roots, nrm, size, field, B.bvh, lambda s: thick * min(1.0, 0.25 + 1.6 * s), steps=6, sink=0.0006)
    return cards(name, paths, norms, width * rng.uniform(0.7, 1.3, len(roots)), FINE, material, coll, rng, roll=0.5, taper=0.5,
                 shade_centre=np.array([0, H.ear_y, H.mouth[2] - 0.055]), shade_mix=0.6, shades=pick_shades(rng.random(len(roots)), grey, light))


def smoothstep(a, lo, hi):
    t = np.clip((a - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


# --------------------------------------------------------------------------- face hair


def brows(B, L, H, name, material, coll, rng, spacing=0.0009, length=0.0095, width=0.0006, arch=0.0, thick=1.0, ragged=0.0, grey=0.0, light=False):
    """Brow hairs along the MakeHuman brow card, laid on the skin: up at the inner end, then outwards."""
    src = next(o for k, o in B.parts.items() if "eyebrow" in k)
    co = np.array([src.matrix_world @ v.co for v in src.data.vertices])
    roots, nrm = [], []
    for sign in (-1, 1):
        side = co[np.sign(co[:, 0]) == sign]
        ax = np.abs(side[:, 0])
        x0, x1 = np.percentile(ax, 2), np.percentile(ax, 98)
        bins = np.linspace(x0, x1, 9)
        mid = []
        for a, b in zip(bins[:-1], bins[1:]):
            m = side[(ax >= a) & (ax <= b)]
            mid.append(m[:, 2].mean() if len(m) else np.nan)
        mid = np.array(mid)
        ok = ~np.isnan(mid)
        xs = (bins[:-1] + bins[1:]) / 2
        coef = np.polyfit(xs[ok], mid[ok], 2)
        for x in np.arange(x0, x1, spacing * 0.62):
            t = (x - x0) / (x1 - x0)
            half = 0.0044 * thick * np.interp(t, [0, 0.12, 0.45, 0.8, 1], [0.55, 1.0, 0.95, 0.6, 0.22])
            rows = max(2, int(2 * half / (spacing * 0.8)))
            for row in np.linspace(-1, 1, rows):
                if rng.random() < 0.65 * max(0.0, abs(row) - 0.6) / 0.4:  # thinner towards its edges
                    continue
                z = np.polyval(coef, x) + arch * math.sin(math.pi * min(t / 1.3, 1)) + row * half + rng.normal(0, 0.0005 + ragged * 0.001)
                xx = sign * (x + rng.normal(0, spacing * 0.6))
                hit = B.bvh.ray_cast(Vector((xx, -1.0, z)), Vector((0, 1, 0)))
                if hit[0] is not None:
                    roots.append(np.array(hit[0]))
                    nrm.append(np.array(hit[1]))
    roots, nrm = np.array(roots), np.array(nrm)
    sign = np.sign(roots[:, 0])
    ax = np.abs(roots[:, 0])
    t = (ax - ax.min()) / (ax.max() - ax.min())
    up = np.interp(t, [0, 0.15, 0.5, 1], [1.3, 0.55, 0.12, -0.35])
    noise = rng.normal(0, 0.12 + 0.12 * ragged, (len(roots), 3))
    d = np.stack([sign * np.ones(len(roots)), np.full(len(roots), 0.15), up], 1)
    size = length * rng.uniform(0.75, 1.2, len(roots)) * np.interp(t, [0, 0.2, 1], [0.8, 1, 0.8])
    paths, norms = grow(roots, nrm, size, lambda p, n, s: unit(d) + noise, B.bvh, lambda s: 0.0005 + 0.0011 * math.sin(math.pi * s), steps=4,
                        sink=0.0004)
    return cards(name, paths, norms, width * rng.uniform(0.7, 1.25, len(roots)), FINE, material, coll, rng, roll=0.3, taper=0.5, shades=pick_shades(rng.random(len(roots)), grey, light))


def lashes(B, L, name, material, coll, rng, length=0.0075, lower=0.35):
    """Upper lashes from the MakeHuman lash cards' roots; lower lashes much shorter and sparser."""
    src = next(o for k, o in B.parts.items() if "eyelash" in k)
    eyes = next(o for k, o in B.parts.items() if "high-poly" in k)
    mw = src.matrix_world
    co = np.array([mw @ v.co for v in src.data.vertices])
    eco = np.array([eyes.matrix_world @ v.co for v in eyes.data.vertices])
    pieces = []
    for sign in (-1, 1):
        mine = co[np.sign(co[:, 0]) == sign]
        ball = eco[np.sign(eco[:, 0]) == sign].mean(axis=0)
        radius = np.linalg.norm(eco[np.sign(eco[:, 0]) == sign] - ball, axis=1).max()
        for upper in (True, False):
            if not upper and lower <= 0:
                continue
            band = mine[(mine[:, 2] > ball[2]) == upper]
            xs = np.linspace(band[:, 0].min() + 0.001, band[:, 0].max() - 0.001, 26 if upper else 16)
            roots = []
            for x in xs:
                near = band[np.abs(band[:, 0] - x) < 0.0022]
                if not len(near):
                    continue
                r = np.linalg.norm(near - ball, axis=1)
                roots.append(near[np.argmin(r)])
            roots = np.array(roots)
            if len(roots) < 4:
                continue
            for _ in range(2):
                roots[1:-1] = (roots[:-2] + 2 * roots[1:-1] + roots[2:]) / 4
            fan = (roots[:, 0] - ball[0]) / radius
            vert = 0.25 if upper else -0.35
            d = unit(np.stack([fan * 0.7, np.full(len(roots), -1.0), np.full(len(roots), vert)], 1))
            size = length * (1.0 if upper else lower) * rng.uniform(0.85, 1.15, len(roots)) * np.interp(fan * sign, [-1, 0, 1], [0.65, 0.95, 1.15])
            m = 5
            s = np.linspace(0, 1, m)
            bend = np.stack([np.zeros(m), np.zeros(m), (0.55 if upper else -0.2) * s ** 2], 1)
            paths = roots[:, None] + (d[:, None] * s[None, :, None] + bend[None]) * size[:, None, None]
            norms = np.tile(np.array([0, -0.4, 0.9 if upper else -0.9]), (len(roots), m, 1))
            pieces.append(cards(f"{name}_{sign}_{upper}", paths, unit(norms), np.full(len(roots), 0.0034), FINE, material, coll, rng, roll=0.1))
    return join(pieces, name)


def moustache(B, L, H, name, material, coll, rng, length=0.02, thick=1.0, curl=0.0, droop=0.25, reach=1.05, spacing=0.0007, width=0.00042,
              gap=0.0004, volume=0.0022, grey=0.0, light=False, loose=1.0):
    """Moustache hairs on the upper lip, combed outwards from the philtrum. curl turns the ends up,
    droop pulls them down past the lip corners."""
    w = B.world
    mouth, half = H.mouth, H.lip_half
    lips = B.group("lips") & B.visible
    top_lip = float(np.percentile(w[lips][:, 2], 97))
    nose = float(w[B.visible & (np.abs(w[:, 0]) < 0.004) & (w[:, 2] > top_lip) & (w[:, 2] < top_lip + 0.03)][:, 1].min())  # tip depth
    roots, nrm, frac = [], [], []
    band = 0.0095 * thick
    for sign in (-1, 1):
        for x in np.arange(gap, half * reach, spacing):
            a = x / (half * reach)
            high = band * np.interp(a, [0, 0.25, 0.7, 1], [0.7, 1.0, 0.8, 0.3])
            base = top_lip + 0.0008 - 0.004 * a ** 2
            for z in np.arange(base, base + high, spacing * 0.8):
                edge = (z - base) / high  # the upper border and the ends thin out, hair by hair
                if rng.random() < 0.75 * np.clip((edge - 0.55) / 0.45, 0, 1) + 0.6 * np.clip((a - 0.82) / 0.18, 0, 1) * (1 - min(1, curl)):
                    continue
                q = (sign * x + rng.normal(0, spacing * 0.35), -1.0, z + rng.normal(0, spacing * 0.35))
                hit = B.bvh.ray_cast(Vector(q), Vector((0, 1, 0)))
                if hit[0] is not None and hit[0][1] > nose + 0.002:
                    roots.append(np.array(hit[0]))
                    nrm.append(np.array(hit[1]))
                    frac.append(a)
    roots, nrm, frac = np.array(roots), np.array(nrm), np.array(frac)
    sign = np.sign(roots[:, 0])
    noise = rng.normal(0, 0.085 * loose, (len(roots), 3))
    fall = 0.95 * (1 - min(1, curl))

    def field(p, n, s):
        past = np.clip((np.abs(p[:, 0]) - half * 0.8) / (half * 0.5), 0, 1.6)
        dz = -droop * (0.35 + 0.9 * past) * (1 - min(1, curl)) - 0.25 * (1 - s) * (1 - frac) + curl * past ** 1.2 * 1.7 - 0.28 * min(curl, 1) * (1 - np.clip(past, 0, 1))
        dz = dz - fall * np.interp(frac, [0, 0.35, 1], [1.0, 0.8, 0.25])  # uncurled hairs hang towards the lip, not along it
        fan = np.clip(frac / 0.22, 0.4, 1)  # under the nose the hairs fall straight and close the parting
        return np.stack([sign * fan * (1.0 - 0.45 * np.clip(past - 0.7, 0, 1) * min(curl, 1)), np.full(len(p), 0.12), dz - 0.12 * (1 - fan)], 1) + noise

    layer = rng.uniform(0.15, 1.35, len(roots))
    size = length * rng.uniform(0.6, 1.15, len(roots)) * (0.75 + 0.35 * frac) * np.interp(frac, [0, 0.22], [0.42, 1])  # short above the lip
    steep = fall * np.interp(frac, [0, 0.35, 1], [1.0, 0.8, 0.25])
    room = np.maximum(roots[:, 2] - top_lip, 0) + 0.0035 + 0.004 * thick * rng.uniform(0.2, 1, len(roots)) + 0.012 * frac  # trimmed at the lip
    size = np.where(steep > 0.05, np.minimum(size, room * np.sqrt(1 + 1 / np.maximum(steep, 0.05) ** 2)), size)
    paths, norms = grow(roots, nrm, size, field, B.bvh, lambda s: 0.0004 + layer * volume * math.sin(math.pi * min(1.0, s * 0.9 + 0.1)), steps=7, sink=0.0005)
    chance = np.clip(0.75 * rng.random(len(roots)) + 0.25 * layer / 1.35, 0, 1)  # the lighter hairs lie on top
    shade = pick_shades(chance, grey, light)
    return cards(name, paths, norms, width * rng.uniform(0.75, 1.25, len(roots)), FINE, material, coll, rng, roll=0.5, taper=0.55, shades=shade)


def beard(B, L, H, name, material, coll, rng, weight, length=0.012, spacing=0.0034, width=0.0055, volume=0.003, down=1.0, forward=0.25,
          curl=0.25, chin_extra=0.0, point=0.0, grey=0.0, light=False):
    """Beard over a per-vertex weight (cast_character.beard_mask). chin_extra lengthens the chin; point draws
    the ends together below it (long beards)."""
    single = length <= 0.014 and width > 0.002  # a short beard shows every hair
    if single:
        spacing, width = 0.0017, 0.0008
    elif length > 0.014:  # a long beard: many thin locks, and none that start on the upper lip and hang over the mouth
        spacing, width = spacing * 0.75, width * 0.55
        weight = weight * ~((B.world[:, 2] > H.mouth[2] - 0.002) & (np.abs(B.world[:, 0]) < H.lip_half * 1.1))
    roots, nrm, den = scatter(B, weight, spacing, rng, threshold=0.22)
    chin = np.clip(1 - np.abs(roots[:, 0]) / 0.045, 0, 1) * np.clip((H.mouth[2] - 0.004 - roots[:, 2]) / 0.03, 0, 1)
    size = (length + chin_extra * chin) * rng.uniform(0.7, 1.2, len(roots)) * (0.45 + 0.55 * np.clip(den * 1.2, 0, 1))
    noise = rng.normal(0, 0.16, (len(roots), 3))
    phase = rng.uniform(0, 6.28, len(roots))
    tip = np.array([0.0, float(H.mouth[1]) + 0.004, float(H.mouth[2]) - 0.06 - chin_extra * 1.1])

    def field(p, n, s):
        d = np.stack([np.zeros(len(p)), np.full(len(p), -forward), np.full(len(p), -down)], 1) + n * 0.3 + noise
        if point:
            d = d + unit(tip - p) * (point * s)[..., None] if np.ndim(s) else d + unit(tip - p) * point * s
        if curl:
            d = d + np.stack([np.sin(phase + s * 9), np.zeros(len(p)), np.zeros(len(p))], 1) * curl
        return d

    thick = 0.0009 + volume * np.clip(den, 0.2, 1) * rng.uniform(0.6, 1.2, len(roots))
    paths, norms = grow(roots, nrm, size, field, B.bvh, lambda s: thick * min(1.0, 0.3 + 1.6 * s), steps=6 if length < 0.03 else 9, sink=0.0006)
    if single:
        return cards(name, paths, norms, width * rng.uniform(0.75, 1.25, len(roots)), FINE, material, coll, rng, roll=0.5, taper=0.5, shades=pick_shades(rng.random(len(roots)), grey, light))
    tiles = (*WISP, *FINE) if length < 0.02 else (*DENSE, *WISP)
    return cards(name, paths, norms, np.full(len(roots), width), tiles, material, coll, rng, roll=0.35, taper=0.45,
                 shade_centre=np.array([0, H.ear_y, H.mouth[2] - 0.055]), shade_mix=0.6)
