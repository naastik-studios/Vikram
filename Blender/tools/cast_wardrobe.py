"""Dressing room for the MPFB cast: puts sewn garments, wound cloth, footwear, ornaments and hair on a body and
hands the finished pieces to the exporter. Recipes for the characters are in cast_build.py.

A Wardrobe keeps the order of dressing: each garment is draped over everything already worn, painted in its own
flat pattern (cast_fabric.py), and given soft skin weights.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cast_mpfb as cast  # noqa: E402
import cast_garments as gar  # noqa: E402
import cast_cloth as cloth  # noqa: E402
import cast_fabric as fab  # noqa: E402
import cast_hair as hair  # noqa: E402

ROOT = cast.ROOT
ROLE = cast.ROLE
SHARED = ROOT / "Unity" / "Assets" / "Art" / "Characters" / "_Shared" / "Textures"
unit = cloth.unit


def log(*parts):
    print("[wardrobe]", *parts, flush=True)


# --------------------------------------------------------------------------- materials

def surface(name, albedo, normal=None, roughness=0.88, metallic=0.0, detail=None, tiling=(1, 1), normal_strength=1.0, sheen=0.0, specular=0.3,
            kind="cloth"):
    """Principled material with albedo, normal and a tiling thread detail. The same settings are stored on the
    material for the Unity manifest."""
    if kind == "cloth" and not metallic:  # handloom drinks the light: no pale film over the dye
        specular, sheen = specular * 0.12, 0.0
    mat = cast.image_material(name, albedo, roughness, metallic, sheen=sheen, specular=specular)
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tex = next(n for n in nt.nodes if n.type == "TEX_IMAGE")
    tex.image.reload()

    def image(path):
        node = nt.nodes.new("ShaderNodeTexImage")
        node.image = bpy.data.images.load(str(path), check_existing=True)
        node.image.reload()
        node.image.colorspace_settings.name = "Non-Color"
        return node

    n_node = None
    if normal:
        n_node = nt.nodes.new("ShaderNodeNormalMap")
        n_node.inputs["Strength"].default_value = normal_strength
        nt.links.new(image(normal).outputs["Color"], n_node.inputs["Color"])
    if detail:
        d_alb, d_nrm = fab.weave_details(SHARED)[detail]
        coord, mapping = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeMapping")
        mapping.inputs["Scale"].default_value = (tiling[0], tiling[1], 1)
        nt.links.new(coord.outputs["UV"], mapping.inputs["Vector"])
        da, dn = image(d_alb), image(d_nrm)
        nt.links.new(mapping.outputs[0], da.inputs["Vector"])
        nt.links.new(mapping.outputs[0], dn.inputs["Vector"])
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
        show = fab.CONTRAST.get(Path(albedo).name, 0.7)
        mix.inputs["Factor"].default_value = show
        gain = nt.nodes.new("ShaderNodeVectorMath")
        gain.operation = "SCALE"
        gain.inputs["Scale"].default_value = 2.0
        nt.links.new(da.outputs["Color"], gain.inputs[0])
        nt.links.new(tex.outputs["Color"], mix.inputs[6])
        nt.links.new(gain.outputs[0], mix.inputs[7])
        nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
        d_map = nt.nodes.new("ShaderNodeNormalMap")
        d_map.inputs["Strength"].default_value = 1.1 * show
        nt.links.new(dn.outputs["Color"], d_map.inputs["Color"])
        if n_node:  # add the two tangent normals
            add = nt.nodes.new("ShaderNodeVectorMath")
            add.operation = "ADD"
            norm = nt.nodes.new("ShaderNodeVectorMath")
            norm.operation = "NORMALIZE"
            nt.links.new(n_node.outputs[0], add.inputs[0])
            nt.links.new(d_map.outputs[0], add.inputs[1])
            less = nt.nodes.new("ShaderNodeVectorMath")  # both hold the plain surface: take one off, or each works at half strength
            less.operation = "SUBTRACT"
            nt.links.new(add.outputs[0], less.inputs[0])
            nt.links.new(nt.nodes.new("ShaderNodeNewGeometry").outputs["Normal"], less.inputs[1])
            nt.links.new(less.outputs[0], norm.inputs[0])
            nt.links.new(norm.outputs[0], bsdf.inputs["Normal"])
        else:
            nt.links.new(d_map.outputs[0], bsdf.inputs["Normal"])
        mat["detail"] = detail
        mat["detail_scale"] = float(show)
        mat["tiling"] = [float(tiling[0]), float(tiling[1])]
    elif n_node:
        nt.links.new(n_node.outputs[0], bsdf.inputs["Normal"])
    mat["albedo"] = Path(albedo).name
    mat["normal"] = Path(normal).name if normal else ""
    mat["kind"] = kind
    return mat


def skin_material(name, albedo, normal, mask=None, rough=0.5):
    """Skin with a little scattering, tighter highlights on nose and lips, matte where hair is painted."""
    mat = cast.image_material(name, albedo, rough, specular=0.2)
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tex = next(n for n in nt.nodes if n.type == "TEX_IMAGE")
    tex.image.reload()
    grey, wet = nt.nodes.new("ShaderNodeRGBToBW"), nt.nodes.new("ShaderNodeMapRange")  # pictured hair and shade carry no sheen
    for k, v in (("From Min", 0.02), ("From Max", 0.075), ("To Min", 0.0), ("To Max", 0.2 if rough > 0.4 else 0.36)):  # oiled skin throws more light back
        wet.inputs[k].default_value = v
    nt.links.new(tex.outputs["Color"], grey.inputs[0])
    nt.links.new(grey.outputs[0], wet.inputs["Value"])
    nt.links.new(wet.outputs["Result"], bsdf.inputs["Specular IOR Level"])
    node = nt.nodes.new("ShaderNodeTexImage")
    node.image = bpy.data.images.load(str(normal), check_existing=True)
    node.image.reload()
    node.image.colorspace_settings.name = "Non-Color"
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nmap.inputs["Strength"].default_value = 0.6
    nt.links.new(node.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs[0], bsdf.inputs["Normal"])
    bsdf.inputs["Subsurface Weight"].default_value = 0.2
    bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.2)
    bsdf.inputs["Subsurface Scale"].default_value = 0.008
    if mask:
        m = nt.nodes.new("ShaderNodeTexImage")
        m.image = bpy.data.images.load(str(mask), check_existing=True)
        m.image.reload()
        m.image.colorspace_settings.name = "Non-Color"
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "FLOAT"
        mix.inputs[2].default_value, mix.inputs[3].default_value = rough, 0.92
        nt.links.new(m.outputs["Color"], mix.inputs["Factor"])
        nt.links.new(mix.outputs[0], bsdf.inputs["Roughness"])
    mat["kind"] = "skin"
    mat["normal"] = Path(normal).name
    return mat


def paint_skin_layers(B, folder, layers):
    """Paint per-vertex masks into the skin (hairline, beard shadow, brows, lips, silt, bindi) and write the matte mask."""
    from PIL import Image, ImageDraw, ImageFilter  # pylint: disable=import-outside-toplevel
    import painted_textures as paint  # pylint: disable=import-outside-toplevel
    base = Path(B.obj["skin_base"])
    img = np.asarray(Image.open(base).convert("RGB"), np.float32) / 255
    scale = img.shape[0] / 2048
    size = (img.shape[1], img.shape[0])
    uv = B.obj.data.uv_layers.active.data
    matte = np.zeros(img.shape[:2], np.float32)
    skin = Image.new("L", size, 0)  # where the picture holds skin: beyond the edges a blur finds nothing and would fade
    draw = ImageDraw.Draw(skin)
    for poly in B.obj.data.polygons:
        draw.polygon([(uv[k].uv[0] * size[0], (1 - uv[k].uv[1]) * size[1]) for k in poly.loop_indices], fill=255)
    held = {}
    for n, layer in enumerate(layers):
        weight = np.asarray(layer["weight"], np.float64)
        mask = Image.new("L", size, 0)
        draw = ImageDraw.Draw(mask)
        for poly in B.obj.data.polygons:
            w = [weight[i] for i in poly.vertices]
            if max(w) <= 0.01:
                continue
            pts = np.array([(uv[k].uv[0] * size[0], (1 - uv[k].uv[1]) * size[1]) for k in poly.loop_indices])
            if len(w) == 4:  # bilinear fill in small cells, so masks do not show the polygons
                for a in range(4):
                    for b in range(4):
                        corner = []
                        for da, db in ((0, 0), (1, 0), (1, 1), (0, 1)):
                            s, t = (a + da) / 4, (b + db) / 4
                            corner.append(tuple(pts[0] * (1 - s) * (1 - t) + pts[1] * s * (1 - t) + pts[2] * s * t + pts[3] * (1 - s) * t))
                        s, t = (a + 0.5) / 4, (b + 0.5) / 4
                        val = w[0] * (1 - s) * (1 - t) + w[1] * s * (1 - t) + w[2] * s * t + w[3] * (1 - s) * t
                        draw.polygon(corner, fill=int(np.clip(val, 0, 1) * 255))
            else:
                draw.polygon([tuple(p) for p in pts], fill=int(np.clip(np.mean(w), 0, 1) * 255))
        if layer.get("flecks"):  # dried in scattered flakes instead of an even coat
            rng = np.random.default_rng(23)
            spots = paint.tile_noise((size[1], size[0]), (150, 150), rng, 3) * 0.7 + paint.tile_noise((size[1], size[0]), (24, 24), rng, 2) * 0.3
            mask = Image.fromarray((np.asarray(mask, np.float32) * np.clip((spots - layer["flecks"]) * 9, 0, 1)).astype(np.uint8), "L")
        soft = layer.get("blur", 5) * scale
        if soft not in held:
            held[soft] = np.maximum(np.asarray(skin.filter(ImageFilter.GaussianBlur(soft)), np.float64) / 255, 0.15)
        m = np.clip(np.asarray(mask.filter(ImageFilter.GaussianBlur(soft)), np.float64) / 255 / held[soft], 0, 1)
        if layer.get("hair"):  # short separate hairs instead of a flat tint
            rng = np.random.default_rng(40 + n)
            grain = paint.tile_noise(img.shape[:2], (300, 420), rng, 2)
            m = np.clip(m * 1.25 - 0.55 * grain * (1 - m * 0.6), 0, 1)
        elif layer.get("rough"):
            m = m * (0.55 + 0.75 * paint.tile_noise(img.shape[:2], (40, 40), np.random.default_rng(60 + n), 4))
        a = np.clip(m * layer["opacity"], 0, 1).astype(np.float32)[..., None]
        ink = np.array(paint.colour(layer["rgb"]), np.float32)[None, None, :]
        img = img * (1 - a) + (img * ink * 1.6 if layer.get("multiply") else ink) * a
        if layer.get("matte", True):
            matte = np.maximum(matte, a[..., 0])
    out = folder / f"{B.name}_Skin.png"
    fab.save_rgb(img, out)
    mask_path = folder / f"{B.name}_GroomMask.png"
    Image.fromarray((matte * 255).astype(np.uint8)).save(mask_path)
    B.obj["painted_skin"] = str(out)
    if hasattr(B, "skin_rough"):  # Unity gets the same shine
        B.obj["skin_rough"] = float(B.skin_rough)
    B.obj["groom_mask"] = str(mask_path)
    mat = skin_material(f"{B.name}_Skin", out, B.obj["skin_normal"], mask_path, rough=getattr(B, "skin_rough", 0.5))
    B.obj.data.materials.clear()
    B.obj.data.materials.append(mat)
    for p in B.obj.data.polygons:
        p.material_index = 0


def copy_weights(obj, source, rig, k=4):
    """Skin weights of a sewn-on piece from the garment under it, so the two never part."""
    from mathutils import kdtree  # pylint: disable=import-outside-toplevel
    co = cloth.coords(source)
    tree = kdtree.KDTree(len(co))
    for i, p in enumerate(co):
        tree.insert(Vector(p), i)
    tree.balance()
    names = [g.name for g in source.vertex_groups]
    W = np.zeros((len(co), len(names)))
    for v in source.data.vertices:
        for g in v.groups:
            W[v.index, g.group] = g.weight
    obj.vertex_groups.clear()
    groups = [obj.vertex_groups.new(name=n) for n in names]
    for i, p in enumerate(cloth.coords(obj)):
        hits = tree.find_n(Vector(p), k)
        ww = np.array([1 / (h[2] ** 2 + 1e-7) for h in hits])
        w = (W[[h[1] for h in hits]] * ww[:, None]).sum(0) / ww.sum()
        top = np.argsort(w)[::-1][:4]
        total = w[top].sum()
        for g in top:
            if w[g] > 0.004:
                groups[g].add([i], float(w[g] / total), "REPLACE")
    mod = obj.modifiers.get("Armature") or obj.modifiers.new("Armature", "ARMATURE")
    mod.object = rig
    obj.parent = rig
    obj.matrix_parent_inverse = rig.matrix_world.inverted()


# --------------------------------------------------------------------------- wardrobe

def held_roll(a, k, axis=0):
    """np.roll for open lines: the ends keep their own value."""
    n = a.shape[axis]
    return np.take(a, np.clip(np.arange(n) - k, 0, n - 1), axis=axis)


class Wardrobe:
    def __init__(self, B, L, cfg):
        self.B, self.L, self.cfg = B, L, cfg
        self.name = B.name
        self.tex = cfg.TEXTURES
        self.tex.mkdir(parents=True, exist_ok=True)
        self.Me = cloth.Measure(B, L)
        self.H = hair.Head(B, L)
        self.rng = np.random.default_rng(getattr(cfg, "SEED", 11))
        fab.DYE["strength"] = getattr(cfg, "DYE", 0.7)
        fingers = [f"{s}Hand{f}{i}" for s in ("Left", "Right") for f in ("Thumb", "Index", "Middle", "Ring", "Pinky") for i in (1, 2, 3)]
        self.body_col = cloth.body_collider(B, exclude=B.weights("LeftHand", "RightHand", *fingers) > 0.6)
        self.colliders = [self.body_col]
        B.skin_rough = getattr(cfg, "SKIN_ROUGH", 0.5)
        self.no_hands = None
        self.trunk_col = None
        self.bvhs = [cloth.obj_bvh(self.body_col)]
        self.soft, self.head, self.face, self.solid = [], [], [], []
        self.cover, self.follow = [], []
        self.worn = {}
        self.blank = cast.flat_material("_blank", (0.5, 0.5, 0.5))

    def id(self, part):
        return f"{self.name}.{part}"

    def _wear(self, g, collide=True, cover=True, below=None, rounds=8, extra=30):
        obj = g.obj if isinstance(g, cloth.Garment) else g
        self.soft.append((obj, below, rounds, extra))
        self.bvhs.append(cloth.obj_bvh(obj))
        if collide:
            self.colliders.append(cloth.cloth_collider(obj))
        self.worn[obj.name] = (g if isinstance(g, cloth.Garment) else None, len(self.bvhs) - 1, len(self.colliders) - 1 if collide else None)
        if cover:
            self.cover.append(obj)
        return g

    def _finish(self, g, part, stem, folder_paint, roughness, detail, sheen=0.04):
        """Assign the painted material of a garment; the thread detail is scaled to its real size."""
        albedo, normal = folder_paint
        obj = g.obj
        if g.kind in ("upper", "trousers"):
            span = np.array([g.frame["size"][0] / 0.98, g.frame["size"][1] / 0.48])
        else:
            span = np.array(g.frame["size"], np.float64)
        mat = surface(f"{self.name}_{stem}", albedo, normal, roughness, detail=detail, tiling=span / 0.050, sheen=sheen)
        obj.data.materials.clear()
        obj.data.materials.append(mat)
        return mat

    def _on_arms(self, co):
        """Which points lie nearer to an arm than to the body: the sleeves."""
        arm = self.B.weights(*[f"{s}{b}" for s in ("Left", "Right") for b in ("Arm", "ForeArm")]) + self.B.hands() > 0.5
        near = [cloth.mesh_bvh(self.B.world, [p for p in self.B.polys if all(part[i] for i in p)]) for part in (arm, self.B.visible & ~arm)]
        return np.array([near[0].find_nearest(Vector(p))[3] < near[1].find_nearest(Vector(p))[3] for p in co])

    def _beside(self, co, part, reach=0.016):
        """Which points lie close to another garment they are sewn to, such as the collar."""
        tree = cloth.obj_bvh(bpy.data.objects[self.id(part)])
        return np.array([tree.find_nearest(Vector(p), reach)[0] is not None for p in co])

    def tuck_under(self, lower, upper, gap=0.007, reach=0.03, where=None, sleeves=True, spare=None):
        """Push the parts of one worn garment that show through a garment over it back beneath that one.
        where(points) -> mask: only these parts of it; sleeves=False: not the sleeves hanging beside the body, below the armpit;
        spare: a garment sewn to this one (the collar): the seam stays where it is."""
        over, obj = cloth.obj_bvh(bpy.data.objects[self.id(upper)]), bpy.data.objects[self.id(lower)]
        co, count = cloth.coords(obj), 0
        body = cloth.obj_bvh(self.no_hands) if self.no_hands else self.B.bvh  # a hand hanging beside the hip is not what the cloth lies on
        if co[:, 2].max() < self.L["waist_z"] + 0.1:  # nor is a forearm, under a skirt or dhoti
            arms = self.B.weights(*[f"{s}{b}" for s in ("Left", "Right") for b in ("Arm", "ForeArm")]) + self.B.hands() > 0.3
            body = cloth.mesh_bvh(self.B.world, [p for p in self.B.polys if not any(arms[i] for i in p)])
        use = np.ones(len(co), bool) if where is None else where(co)
        if not sleeves:
            use &= ~(self._on_arms(co) & (co[:, 2] < self.L["LeftArm"][2] - 0.08))
        if spare:
            use &= ~self._beside(co, spare)
        for i, p in enumerate(co):
            loc, normal, _, _ = over.find_nearest(Vector(p), reach) if use[i] else (None,) * 4
            if loc is None:
                continue
            if normal.dot(body.find_nearest(loc)[1]) < 0:  # the turned-in side of a hem faces the body
                normal = -normal
            d = Vector(p) - loc
            h = d.dot(normal)
            if h > -gap and (d - normal * h).length < 0.007:  # and just past its hem, or the cloth between would cut through it
                co[i], count = np.array(loc - normal * gap), count + 1
                if spare or not sleeves:  # where both lie close on the skin, not under it
                    skin, out, _, _ = body.find_nearest(Vector(co[i]))
                    if (Vector(co[i]) - skin).dot(out) < 0.002:
                        co[i] = np.array(skin + out * 0.002)
        obj.data.vertices.foreach_set("co", co.astype(np.float32).ravel())
        obj.data.update()
        print(f"[wardrobe] {lower}: {count} points tucked under {upper}")

    def press_under(self, lower, upper, offset=0.004, reach=0.04, sleeves=True, above=None, spare=None):
        """Lay the part of a garment that a folded cloth covers flat on the body, so that it cannot show between the folds.
        sleeves=False leaves everything that lies on the arms as it is; above: only what is higher than this."""
        over, obj = cloth.obj_bvh(bpy.data.objects[self.id(upper)]), bpy.data.objects[self.id(lower)]
        co, body = cloth.coords(obj), cloth.obj_bvh(self.no_hands) if self.no_hands else self.B.bvh
        covered, flat = np.zeros(len(co)), co.copy()
        skip = np.zeros(len(co), bool) if sleeves else self._on_arms(co)
        if above is not None:
            skip |= co[:, 2] < above
        if spare:
            skip |= self._beside(co, spare)
        for i, p in enumerate(co):
            loc, normal, _, dist = body.find_nearest(Vector(p))
            if loc is None or dist > 0.08 or skip[i]:
                continue
            hit = over.ray_cast(loc, normal, dist + reach)[0]
            if hit is not None:
                covered[i], flat[i] = 1.0, np.array(loc + normal * min(offset, dist))
        edges = np.empty(len(obj.data.edges) * 2, np.int32)
        obj.data.edges.foreach_get("vertices", edges)
        a, b = edges.reshape(-1, 2).T
        ends, near, k = np.r_[a, b], np.maximum(np.bincount(np.r_[a, b], minlength=len(co)), 1), covered.copy()
        for _ in range(3):  # eases in from the edge of the cloth
            k = np.minimum((k + np.bincount(ends, np.r_[k[b], k[a]], len(co)) / near) / 2, covered)
        co = co + (flat - co) * k[:, None]
        obj.data.vertices.foreach_set("co", co.astype(np.float32).ravel())
        obj.data.update()
        print(f"[wardrobe] {lower}: {int(covered.sum())} points pressed flat under {upper}")

    def cinch(self, z, offset=0.007, band=0.03, soft=0.12, step=0.003, keep=0.14, reach=0.17):
        """Draw everything worn so far onto the waist at height z, as a belt or drawstring does. The gathers keep
        `keep` of their depth; call it after the garments the belt holds and before anything laid over them."""
        levels = z + np.linspace(-band - soft, band + soft, 9)
        sectors = 96
        rings = []
        for level in levels:
            ring = gar.waist_ring(self.B, float(level), offset, sectors=sectors, smooth=3)
            rings.append(np.linalg.norm(ring[:, :2] - self.B.bone("Hips")[:2], axis=1))
        rings = np.array(rings)
        c = self.B.bone("Hips")[:2]

        def drawn(p, n):
            k = np.clip(1 - (np.abs(p[:, 2] - z) - band) / soft, 0, 1)
            k = k * k * (3 - 2 * k)
            d = p[:, :2] - c
            cur = np.maximum(np.linalg.norm(d, axis=1), 1e-6)
            a = (np.arctan2(d[:, 1], d[:, 0]) / (2 * np.pi) * sectors) % sectors
            i0, fa = np.floor(a).astype(int) % sectors, a - np.floor(a)
            lv = np.clip((p[:, 2] - levels[0]) / (levels[1] - levels[0]), 0, len(levels) - 1.001)
            j0, fl = np.floor(lv).astype(int), lv - np.floor(lv)
            i1 = (i0 + 1) % sectors
            body = (rings[j0, i0] * (1 - fa) + rings[j0, i1] * fa) * (1 - fl) + (rings[j0 + 1, i0] * (1 - fa) + rings[j0 + 1, i1] * fa) * fl
            want = body + step * n
            k = k * np.clip((want + reach - cur) / 0.03, 0, 1)  # sleeves beside the waist stay where they are
            tight = np.where(cur > want, want + (cur - want) * keep, cur)
            out = p.copy()
            out[:, :2] = c + d * ((cur * (1 - k) + tight * k) / cur)[:, None]
            return cloth.clear_of(out, [self.B.bvh], 0.003 + step * n * 0.6)

        from mathutils import kdtree  # pylint: disable=import-outside-toplevel
        for n, (obj, *_rest) in enumerate(self.soft):
            g, at_bvh, at_col = self.worn[obj.name]
            old_co = cloth.coords(obj)
            sleeve = ~g.trunk(obj) if g is not None and hasattr(g, "trunk") else np.zeros(len(old_co), bool)
            tree = None
            if sleeve.any():
                tree = kdtree.KDTree(len(old_co))
                for i, p in enumerate(old_co):
                    tree.insert(Vector(p), i)
                tree.balance()

            def held(p, tree=tree, sleeve=sleeve, n=n):  # a belt does not catch the sleeves hanging beside it
                p = np.asarray(p)
                out = drawn(p, n)
                if tree is not None:
                    free = np.array([sleeve[tree.find(Vector(q))[1]] for q in p])
                    out[free] = p[free]
                return out

            moved = drawn(old_co, n)
            moved[sleeve] = old_co[sleeve]
            cloth.set_coords(obj, moved)
            if g is not None and hasattr(g, "cloth"):
                g.cloth = {k: held(v) for k, v in g.cloth.items()}
                g.edges = {k: {lab: [held(e) for e in ends] for lab, ends in v.items()} for k, v in g.edges.items()}
            self.bvhs[at_bvh] = cloth.obj_bvh(obj)
            if at_col is not None:
                old = self.colliders[at_col]
                self.colliders[at_col] = cloth.cloth_collider(obj)
                cloth.remove([old])

    def hold(self, part, over, z, band=0.036, soft=0.10, gap=0.003, keep=0.10, where=None):
        """Draw a hanging cloth flat onto the garment under it at height z, where a belt will go over both. Above and below
        it swings free again within `soft`."""
        obj, under = bpy.data.objects[self.id(part)], cloth.obj_bvh(bpy.data.objects[self.id(over)])
        co, c = cloth.coords(obj), self.B.bone("Hips")[:2]
        use = np.ones(len(co), bool) if where is None else where(co)
        k = np.clip(1 - (np.abs(co[:, 2] - z) - band) / soft, 0, 1) * use
        k, count = k * k * (3 - 2 * k), 0
        for i in np.flatnonzero(k > 0):
            d = co[i, :2] - c
            cur = float(np.linalg.norm(d))
            hit = under.ray_cast(Vector((*c, co[i, 2])), Vector((*(d / max(cur, 1e-6)), 0.0)), 0.6)
            if hit[0] is None or not hit[3] < cur < hit[3] + 0.15:
                continue
            want = hit[3] + gap + (cur - hit[3]) * keep
            co[i, :2] = c + d * ((cur + (min(want, cur) - cur) * k[i]) / cur)
            count += 1
        cloth.set_coords(obj, co)
        self.bvhs[self.worn[obj.name][1]] = cloth.obj_bvh(obj)
        print(f"[wardrobe] {part}: {count} points drawn onto {over} for the belt")

    # ---- sewn garments

    def upper(self, part, base, paint=None, size=2048, roughness=0.9, detail="Handloom", canvas=None, below=None, armhole=False, **kw):
        """armhole: a vest. It is sewn with a sleeve, which holds it on the shoulder, and then cut round the arm."""
        if armhole:
            kw = {"sleeve_ease": 0.12, "cuff_ease": 0.12, **kw, "sleeve": 0.4}
        lap = []
        if kw.get("length_z", 9) < self.Me.crotch_z - 0.04:
            legs = [cloth.coords(o) for o, *_ in self.soft if getattr(self.worn.get(o.name, (None,))[0], "kind", "") == "trousers"]
            lap = [cloth.lap_collider(self.B, self.Me, legs, kw["length_z"] - 0.03)]
        # The skirts of a coat must not catch on the bare forearms and hands hanging beside them.
        fingers = [f"{s}Hand{f}{i}" for s in ("Left", "Right") for f in ("Thumb", "Index", "Middle", "Ring", "Pinky") for i in (1, 2, 3)]
        beyond = self.B.weights("LeftHand", "RightHand", *fingers) > 0.5
        for s in ("Left", "Right"):
            a, h = np.array(self.L.get(f"{s}Arm", self.L["LeftArm"] * [-1, 1, 1])), np.array(self.L.get(f"{s}Hand", self.L["LeftHand"] * [-1, 1, 1]))
            share = (self.B.world - a) @ (h - a) / ((h - a) @ (h - a))
            beyond |= (self.B.weights(f"{s}ForeArm", f"{s}Hand") > 0.4) & (share > kw.get("sleeve", 1.0) + 0.05)
        cloth.remove([self.no_hands] if self.no_hands else [])
        self.no_hands = cloth.body_collider(self.B, exclude=beyond)
        self.no_hands.name = "_sim_no_hands"
        if kw.get("neck_half", 0.078) < 0.09:  # the neckline lies round this neck, slim or thick
            z = self.B.world[:, 2] - self.L["neck_base_z"] - 0.035
            neck = self.B.world[self.B.visible & (self.B.weights("Neck", "Neck1", "Head") > 0.4) & (np.abs(z) < 0.014)]
            if len(neck):
                half = float(np.abs(neck[:, 0]).max())
                kw["neck_half"] = float(np.clip(kw.get("neck_half", 0.078), half + 0.003, half + 0.016))
        g = cloth.upper(self.B, self.L, self.Me, self.id(part), self.blank, [self.no_hands, *self.colliders[1:], *lap],
                        [cloth.obj_bvh(self.no_hands), *self.bvhs[1:]], **kw)
        cloth.remove(lap)
        P = fab.Panels(g, base, size, **(canvas or {}))
        if paint:
            paint(P, g)
        self._finish(g, part, part.title(), P.save(f"{self.name}_{part.title()}", self.tex, fab.cavity_values(g.obj)), roughness, detail)
        if armhole:
            g.cut_armholes()
        return self._wear(g, below=self.L["hips"][2] + 0.02 if below is None else below)

    def trousers(self, part, base, paint=None, size=2048, roughness=0.92, detail="Handloom", canvas=None, **kw):
        g = cloth.trousers(self.B, self.L, self.Me, self.id(part), self.blank, self.colliders, self.bvhs, **kw)
        P = fab.Panels(g, base, size, **(canvas or {}))
        if paint:
            paint(P, g)
        self._finish(g, part, part.title(), P.save(f"{self.name}_{part.title()}", self.tex, fab.cavity_values(g.obj, gain=0.25 if kw.get("swags") else 1.0)), roughness, detail)
        return self._wear(g, rounds=6)

    def skirt(self, part, base, paint=None, size=(2048, 1024), roughness=0.9, detail="Handloom", canvas=None, collide=True, **kw):
        if self.trunk_col is None:  # skirts must not catch on the hands hanging beside them
            arms = self.B.weights("LeftArm", "LeftForeArm", "LeftHand", "RightArm", "RightForeArm", "RightHand") > 0.4
            fingers = (np.abs(self.B.world[:, 0]) > np.abs(self.L["LeftForeArm"][0]) - 0.02) & (self.B.world[:, 2] > self.L["knee_z"])
            self.trunk_col = cloth.body_collider(self.B, exclude=arms | fingers)
            self.trunk_col.name = "_sim_trunk"
        g = cloth.skirt(self.B, self.L, self.Me, self.id(part), self.blank, [self.trunk_col, *self.colliders[1:]], [cloth.obj_bvh(self.trunk_col), *self.bvhs[1:]], **kw)
        S = fab.Sheet(g.frame["size"], base, size, **(canvas or {}))
        if paint:
            paint(S, g)
        self._finish(g, part, part.title(), S.save(f"{self.name}_{part.title()}", self.tex, g.obj, fab.cavity_values(g.obj, gain=0.25 if kw.get("swags") else 1.2), garment=g), roughness, detail)
        return self._wear(g, collide=collide, below=kw["top_z"] - 0.06, extra=70)

    def strip(self, part, base, path, across, width, paint=None, size=(1024, 2048), roughness=0.88, detail="Handloom", canvas=None, collide=True,
              below=None, **kw):
        g = cloth.strip(self.B, self.id(part), path, across, width, self.blank, self.colliders, self.bvhs, **kw)
        S = fab.Sheet(g.frame["size"], base, size, **(canvas or {}))
        if paint:
            paint(S, g)
        self._finish(g, part, part.title(), S.save(f"{self.name}_{part.title()}", self.tex, g.obj, fab.cavity_values(g.obj, gain=0.45)), roughness, detail)
        return self._wear(g, collide=collide, cover=False, below=self.L["waist_z"] if below is None else below, extra=40)

    def over_shoulder(self, part, base, side=1, front_z=None, back_z=None, width=0.5, gather=0.34, paint=None, x_front=0.1, x_back=0.1, x_top=0.125,
                      pin_waist=False, x_waist=None, top_width=0.15, **kw):
        """Cloth thrown over one shoulder (+1 his left)."""
        hips = float(self.L["hips"][2])
        top = min(gather, top_width / width)  # folded narrow where it crosses the shoulder, so its edge does not stand out over the arm
        x_top = min(x_top, abs(float(self.L["LeftArm"][0])) + 0.022 - width * top / 2)
        path = cloth.shoulder_path(self.L, side, self.bvhs, hips - 0.05 if front_z is None else front_z, hips if back_z is None else back_z,
                                   x_front, x_back, x_top, offset=0.012, x_waist=x_waist)
        # The cloth lies on the slope of the shoulder: tilt its width where it crosses the top.
        slope = np.zeros(len(path))
        peak = path[:, 2].max()
        reach = width * top * 0.4
        for i, p in enumerate(path):
            if p[2] > peak - 0.05:
                a, b = (gar.surface_point(self.bvhs, (p[0] + side * dx, p[1], 2.4), (0, 0, -1), 0.0)[0] for dx in (-reach, reach))
                if a is not None and b is not None and abs(b[2] - a[2]) < 0.12:
                    slope[i] = side * (b[2] - a[2]) / (2 * reach)
        for _ in range(4):
            slope[1:-1] = (slope[:-2] + 2 * slope[1:-1] + slope[2:]) / 4
        across = np.stack([np.ones(len(path)), np.zeros(len(path)), slope], 1)
        waist = self.L["waist_z"]

        def pin(s, u, v):
            top = path[:, 2].max()
            w = np.clip(1 - np.abs(v[:, 2] - top) / 0.03, 0, 1) * np.clip((0.27 - np.abs(u - 0.5)) / 0.10, 0, 1) * 0.95
            w = np.maximum(w, 0.10 * np.clip(1.4 - 2.2 * np.abs(u - 0.5), 0, 1))  # keeps hanging where it was laid
            if pin_waist:
                w = np.maximum(w, np.clip(1 - np.abs(v[:, 2] - waist) / 0.02, 0, 1))
            return w

        kw["h"] = min(kw.get("h", 0.0125), width / kw.get("pleats", 2) / 9)  # a pleat needs nine threads of the grid to stay smooth
        return self.strip(part, base, path, across, width, paint=paint, gather=top, gather_ends=(gather, gather), pin=pin, lift=0.004, press=kw.pop("press", 0.013), **kw)

    def veil(self, part, base, paint=None, size=(2048, 2048), detail="Fine", roughness=0.86, canvas=None, surfaces=(), **kw):
        ball = []
        if getattr(self, "bun", None):  # the cloth lies over the bun
            c, r = self.bun
            t, a = np.meshgrid(np.linspace(0.02, np.pi - 0.02, 14), np.arange(24) / 24 * 2 * np.pi, indexing="ij")
            v = np.stack([np.sin(t) * np.cos(a), np.sin(t) * np.sin(a), np.cos(t)], -1).reshape(-1, 3) * r + np.asarray(c)
            f = [(i * 24 + j, (i + 1) * 24 + j, (i + 1) * 24 + (j + 1) % 24, i * 24 + (j + 1) % 24) for i in range(13) for j in range(24)]
            ball = [cloth.collider("_sim_bun", v, f)]
        g = cloth.veil(self.B, self.L, self.id(part), self.blank, [*self.colliders, *surfaces, *ball], [*self.bvhs, *map(cloth.obj_bvh, ball)], **kw)
        cloth.remove(ball)
        S = fab.Sheet(g.frame["size"], base, size, **(canvas or {}))
        if paint:
            paint(S, g)
        self._finish(g, part, part.title(), S.save(f"{self.name}_{part.title()}", self.tex, g.obj, fab.cavity_values(g.obj)), roughness, detail)
        self._wear(g, collide=False, cover=False, below=float(self.L["neck_base_z"]), extra=20)
        return g

    # ---- wound cloth

    def sash(self, part, base, z=None, height=0.085, paint=None, folds=6, bulge=0.011, tilt=0.0, seed=1, ends=None, roughness=0.9, detail="Handloom",
             end_length=0.42, end_width=0.16, canvas=None, end_paint=None, tails=2, fringe=0.0):
        """Waist cloth; `ends` is the angle (degrees, -90 = front) where the knot sits and two ends hang."""
        z = self.L["waist_z"] if z is None else z
        self.cinch(z, band=height / 2, keep=0.2)
        obj, ring = cloth.sash(self.B, self.id(part), z, height, self.blank, self.bvhs[1:] or self.bvhs, folds, bulge * 0.40, tilt, seed, knot=ends)
        size = obj["cloth_size"]
        S = fab.Sheet((size[0], size[1]), base, (2048, 256), **(canvas or {}))
        S.wraps(int(folds * 9 * size[0]), seed)
        if paint:
            paint(S, obj)
        a, n = S.save(f"{self.name}_{part.title()}", self.tex, obj, fab.cavity_values(obj, gain=1.3))
        mat = surface(f"{self.name}_{part.title()}", a, n, roughness, detail=detail, tiling=(size[0] / 0.050, size[1] / 0.050), sheen=0.04)
        obj.data.materials.clear()
        obj.data.materials.append(mat)
        self.solid.append(obj)
        self.cover.append(obj)
        self.bvhs.append(cloth.obj_bvh(obj))
        self.colliders.append(cloth.cloth_collider(obj))
        pieces = [obj]
        if ends is not None:
            c = ring[:, :2].mean(axis=0)
            ang = np.degrees(np.arctan2(ring[:, 1] - c[1], ring[:, 0] - c[0]))
            at = ring[np.argmin(np.abs((ang - ends + 180) % 360 - 180))]
            out = unit(np.append(at[:2] - c, 0))
            across = np.array([-out[1], out[0], 0])
            import cast_pieces as piece  # pylint: disable=import-outside-toplevel
            pieces.append(self.knot(f"{part}_knot", at + out * 0.004, out, height * 0.36, mat))
            turn = math.atan2(out[0], -out[1])
            for k, (shift, length, wide) in enumerate(((-0.012, end_length, 0.80), (0.020, end_length * 0.72, 0.62))[:tails]):
                span = end_width * wide
                S = fab.Sheet((span * 1.25, length), base, (512, 1024), seed=seed + 5 + k, **(canvas or {}))
                (end_paint or paint_sheet_edges)(S, None)
                a_, n_ = S.save(f"{self.name}_{part.title()}End{k}", self.tex)
                cloth_mat = surface(f"{self.name}_{part.title()}End{k}", a_, n_, roughness, detail=detail, tiling=(span * 1.25 / 0.050, length / 0.050), sheen=0.04)
                pieces.append(piece.ribbon(self, f"{part}_end{k}", at + across * shift + out * (0.010 - 0.004 * k) + [0, 0, -height * 0.12],
                                           across * (0.020 - 0.045 * k) + np.array([0, 0, -length]), (span * 0.30, span), cloth_mat, seed=seed + k, turn=turn,
                                           folds=2.5 - k, front=True, over=self.bvhs[1:]))
                if fringe:
                    from types import SimpleNamespace  # pylint: disable=import-outside-toplevel
                    self.fringe(f"{part}_fringe{k}", SimpleNamespace(ends=[None, self.ribbon_row], obj=pieces[-1]), 1, base, length=fringe, count=30, radius=0.0014)
        return pieces, ring

    def knot(self, part, at, facing, radius, mat):
        """Tied knot: two crossing soft loops."""
        out = unit(facing)
        side = unit(np.cross([0, 0, 1.0], out))
        up = np.cross(out, side)
        pieces = []
        for k, tilt in enumerate((0.5, -0.6)):
            t = np.linspace(0, 2 * np.pi, 26)
            a = side * math.cos(tilt) + up * math.sin(tilt)
            b = np.cross(out, a)
            path = at + np.outer(np.cos(t) * radius * 0.75, a) + np.outer(np.sin(t) * radius * 0.42, b) + np.outer(0.25 * radius * np.sin(t * 2 + k) + radius * 0.2 * k, out)
            v, f, uv = cast.sweep(path, np.full(26, radius * 0.42), np.full(26, radius * 0.34), 12, cap=False)
            o = cast.mesh_object(self.id(f"{part}_{k}"), v, f, self.B.coll, uv * [0.1, 1.5], mat)
            o[ROLE] = "garment"
            pieces.append(o)
            self.solid.append(o)
        return pieces[0]

    def belt(self, part, z, height, albedo_normal, roughness=0.36, metallic=0.85, offset=0.004, tilt=0.0):
        """Stiff belt (metal plates or leather) on top of everything worn."""
        obj, ring = cloth.sash(self.B, self.id(part), z, height, self.blank, self.bvhs[1:] or self.bvhs, 1, 0.0, tilt, 1, offset=offset, rows=9)
        co = cloth.coords(obj)
        cols = 220
        c = self.B.bone("Hips")[:2]
        for i, bulge in enumerate((-0.004, 0.0008, 0.0022, 0.003, 0.0032, 0.003, 0.0022, 0.0008, -0.004)):
            row = slice(i * cols, (i + 1) * cols)
            co[row, :2] += unit(np.column_stack([co[row, :2] - c])) * bulge
        cloth.set_coords(obj, co)
        mat = surface(f"{self.name}_{part.title()}", *albedo_normal, roughness, metallic, kind="metal" if metallic > 0.5 else "leather", specular=0.5)
        obj.data.materials.clear()
        obj.data.materials.append(mat)
        self.solid.append(obj)
        self.cover.append(obj)
        self.bvhs.append(cloth.obj_bvh(obj))
        return obj, ring

    def turban(self, base, paint=None, detail="Handloom", roughness=0.92, shade=0.8, canvas=None, **kw):
        normal = self.tex / f"{self.name}_Turban_N.png"
        obj, info = cloth.turban(self.B, self.L, self.id("turban"), self.blank, normal, **kw)
        S = fab.Sheet(info["size"], base, (2048, 1024), **(canvas or {}))
        if paint:
            paint(S, info)
        S.crumple(0.55)
        fab.add_relief(normal, S.h, S.px)
        from PIL import Image  # pylint: disable=import-outside-toplevel
        shade_img = np.asarray(Image.fromarray((np.clip(info["shade"], 0, 1) * 255).astype(np.uint8)), np.float64) / 255
        rgb = S.rgb * (1 - 0.62 * shade * shade_img)[..., None] * fab.cavity_image(obj, S.rgb.shape[:2], fab.cavity_values(obj, gain=1.2))[..., None]
        albedo = fab.save_rgb(rgb, self.tex / f"{self.name}_Turban.png")
        fab.CONTRAST[albedo.name] = round(0.25 + 0.75 * S.contrast, 3)
        obj.data.materials.clear()
        obj.data.materials.append(surface(f"{self.name}_Turban", albedo, normal, roughness, detail=detail,
                                          tiling=(info["size"][0] / 0.050, info["size"][1] / 0.050), sheen=0.04))
        self.head.append(obj)
        self.bvhs.append(cloth.obj_bvh(obj))
        return obj, info

    def turban_tail(self, base, info, length=0.16, width=0.075, side=0.0, knot=False, count=1, seed=3, **kw):
        """Loose end of the turban hanging at the nape, out from under its edge or from a knot."""
        import cast_pieces as piece  # pylint: disable=import-outside-toplevel
        S = fab.Sheet((width * 1.25, length), base, (512, 1024), seed=seed, **kw)
        paint_sheet_edges(S, None)
        mat = surface(f"{self.name}_TurbanTail", *S.save(f"{self.name}_TurbanTail", self.tex), 0.92, detail="Handloom", tiling=(width * 1.25 / 0.050, length / 0.050),
                      sheen=0.04)
        at = info["nape"] + [side, 0.006, 0.006]
        if knot:
            at = info["nape"] + [side, 0.014, 0.008]
            before = len(self.solid)
            self.knot("turban_knot", at, [0, 1.0, 0.0], 0.019, mat)
            self.head += self.solid[before:]
            del self.solid[before:]
        for k in range(count):
            piece.ribbon(self, f"turban_tail{k}", at + [0.006 * (1 - 2 * k) * (count > 1), 0.004 + 0.004 * k, -0.004], [0.014 - 0.03 * k, 0.012, -length * (1 - 0.2 * k)],
                         (width * 0.32, width), mat, seed=seed + k, folds=2.5)

    def turban_tuck(self, base, info, width=0.034, tall=0.05, seed=4):
        """End of the cloth folded over the lower edge at the back and pushed in: a short pleated roll."""
        S = fab.Sheet((width * 2.4, tall * 2), base, (512, 512), seed=seed)
        mat = surface(f"{self.name}_TurbanTuck", *S.save(f"{self.name}_TurbanTuck", self.tex), 0.92, detail="Handloom", tiling=(3, 4), sheen=0.04)
        u, s = np.meshgrid(np.linspace(-1, 1, 41), np.linspace(0, 1, 18))
        low, high = info["nape"], info["points"][min(22, len(info["points"]) - 1), info["points"].shape[1] // 4]
        rise = max(tall, float(high[2] - low[2]) * 0.8)
        wide = width * (0.72 + 0.35 * np.sin(np.pi * s) + 0.25 * (1 - s))
        ridge = 0.5 + 0.5 * np.cos(u * np.pi * 4.2 + 0.6 * np.sin(s * 3))
        out = (0.016 * np.sin(np.pi * np.clip(s * 1.05 + 0.02, 0, 1)) ** 0.6) * np.sqrt(np.clip(1 - u ** 2, 0, 1)) * (0.8 + 0.2 * ridge) - 0.003
        base_y = low[1] + (high[1] - low[1]) * np.clip(s * 1.1, 0, 1) ** 0.8
        P = np.stack([low[0] + u * wide / 2 * 2, base_y + out + 0.002, low[2] - 0.006 + s * rise], -1)
        obj = cloth.grid_object(self.id("turban_tuck"), P, False, (1, 1), mat, self.B.coll, role="groom")
        self.head.append(obj)
        return obj

    # ---- small pieces

    def rigid(self, obj, bone="Head"):
        """A stiff ornament that follows one bone."""
        obj["bone"] = bone
        (self.head if bone == "Head" else self.solid).append(obj)
        return obj

    def collar(self, g, height, base, stitch, part="collar", lean=0.25, v_front=1.0, stand=0.65, braid=None, vine=None, smooth=5, split=None):
        """Band collar standing on the sewn neckline: upright at the nape, lying along the opening in front.
        On a neckline with a slit it ends at the slit. braid: tint of two raised lines; vine: tint of embroidery between them."""
        fr, bk = g.edges["front"]["neck"], g.edges["back"]["neck"]
        gap = getattr(g, "slit_top", None)
        if split is not None:  # the neckline is closed, only the band is open in front: `split` wide on each side of the middle
            gap, kept = split, []
            for e in fr:
                e = np.asarray(e)
                e = e if abs(e[0, 0]) < abs(e[-1, 0]) else e[::-1]
                ax = np.abs(e[:, 0])
                first = np.array([np.interp(split, ax, e[:, k]) for k in range(3)])
                kept.append(np.vstack([first, e[ax > split + 0.003]]))
            fr = kept
        elif gap is not None:
            kept = []
            for e in fr:  # leave out the sides of the slit, measured along the edge from its foot
                e = np.asarray(e)
                run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(e, axis=0), axis=1))])
                kept.append(e[(run if e[0, 2] <= e[-1, 2] else run[-1] - run) > gap])
            fr = kept
        roll = (lambda a, k, axis=0: np.roll(a, k, axis)) if gap is None else held_roll
        loop = np.vstack([fr[0], bk[0][::-1][1:], bk[1][1:], fr[1][::-1][1:-1 if gap is None else None]])
        loop = loop[np.concatenate([[True], np.linalg.norm(np.diff(loop, axis=0), axis=1) > 1e-5])]
        sewn = loop.copy()
        ends = loop[[0, -1]].copy()
        for _ in range(smooth):
            loop = (roll(loop, 1) + 2 * loop + roll(loop, -1)) / 4
            if gap is not None:  # an open band keeps its ends where the opening is
                loop[[0, -1]] = ends
        drift = loop - sewn  # smoothing may not carry the band off the neckline it is sewn to
        loop = sewn + drift * np.minimum(1, 0.004 / np.maximum(np.linalg.norm(drift, axis=1), 1e-9))[:, None]
        closed = np.vstack([loop, loop[:1]]) if gap is None else loop
        t = unit(roll(loop, -1) - roll(loop, 1))
        nrm = np.array([gar.nearest_on([self.B.bvh], p)[1] for p in loop])
        for _ in range(6):
            nrm = (roll(nrm, 1) + 2 * nrm + roll(nrm, -1)) / 4
        side = unit(np.cross(t, nrm))
        centre = loop.mean(axis=0) + [0, 0, 0.03]
        side *= np.sign((side * (centre - loop)).sum(1))[:, None]
        back = np.clip((loop[:, 1] - loop[:, 1].min()) / np.ptp(loop[:, 1]), 0, 1)[:, None]
        # stand: 0 lies along the opening, 1 upright
        up = unit(side * (1 - 0.8 * back) * (1 - stand) + np.array([0, 0, 1.0]) * (0.25 + stand + back) + nrm * lean * back)
        rows = []
        tall = height * (v_front + (1 - v_front) * back)
        room = np.full(len(loop), height * 2)  # under a heavy jaw the band is only as high as there is room for
        for j, p in enumerate(loop):
            for out_ in (0.003, 0.007, 0.012):
                gone = self.B.bvh.ray_cast(Vector(p + nrm[j] * out_ + up[j] * 0.003), Vector(up[j]), height * 1.6)[3]
                if gone is not None:
                    room[j] = min(room[j], gone - 0.004)
        low = np.minimum(tall[:, 0], np.maximum(room, height * 0.3))
        step = 0.3 * np.linalg.norm(roll(loop, -1) - loop, axis=1).mean()  # and slopes down to there gently
        for _ in range(len(loop)):
            low = np.minimum(low, np.minimum(roll(low, 1), roll(low, -1)) + step)
        for _ in range(4):
            low = np.minimum(low, (roll(low, 1) + 2 * low + roll(low, -1)) / 4)
        if (low < tall[:, 0] - 0.002).any():
            print(f"[wardrobe] {part}: lowered under the jaw to {low.min() * 1000:.0f} mm")
        tall = low[:, None]
        thick = 0.0032
        profile = [(-0.12, 0.0015), (0.0, 0.004), (0.35, 0.0052), (0.7, 0.0055), (0.97, 0.0048), (1.0, 0.0035), (0.97, 0.0048 - thick), (0.5, 0.0052 - thick), (0.0, 0.0008)]
        for h, o in profile:
            rows.append(loop + up * tall * h + nrm * o)
        P = np.array(rows)
        axis = np.array([0.0, float(self.B.bone("Neck")[1]), 0.0])
        for i in range(P.shape[0]):  # never inside the neck: compare with the skin at the same height and angle
            for j in range(P.shape[1]):
                d = (P[i, j] - axis) * [1, 1, 0]
                d /= max(np.linalg.norm(d), 1e-6)
                hit = self.B.bvh.ray_cast(Vector(P[i, j] + d * 0.035), Vector(-d), 0.06)
                if hit[0] is not None and hit[1].dot(Vector(d)) > 0:
                    P[i, j] += d * max(0.0, 0.0045 + 0.035 - hit[3])
        for clear in (0.004, 0.0035, 0.003):
            P = cast.push_out(P.reshape(-1, 3), self.B.bvh, clear).reshape(P.shape)
            for _ in range(2):
                tips = P[:, [0, -1]].copy()
                P = (roll(P, 1, 1) + 2 * P + roll(P, -1, 1)) / 4
                if gap is not None:
                    P[:, [0, -1]] = tips
        length = float(np.linalg.norm(np.diff(closed, axis=0), axis=1).sum())
        if gap is not None:  # a band rounds off towards the slit
            n_ = P.shape[1]
            near = np.minimum(np.arange(n_), n_ - 1 - np.arange(n_)) / max(n_ * 0.045, 1)
            P = P[:1] + (P - P[:1]) * (np.clip(near, 0, 1) ** 0.5 * 0.45 + 0.55)[None, :, None]
        P[0] = sewn - side * 0.004 + nrm * 0.0006  # tucked under the neckline all the way round
        obj = cloth.grid_object(self.id(part), P, gap is None, (1, 1), self.blank, self.B.coll)
        S = fab.Sheet((length, height * 2.1), base, (2048, 256), seed=31)
        if vine:
            S.edges(height * 0.50, None, "vine", vine, sides="b", offset=height * 0.40, span=(0.075, height * 1.3))
        if braid:
            for at in (0.18, 0.26, 1.02, 1.10):
                S.edges(0.0017, braid, sides="b", offset=height * at)
        else:
            S.stitches(S.z, S.x, height * 0.22, stitch)
            S.stitches(S.z, S.x, height * 0.92, stitch)
        a, nm = S.save(f"{self.name}_{part.title()}", self.tex)
        obj.data.materials.clear()
        obj.data.materials.append(surface(f"{self.name}_{part.title()}", a, nm, 0.9, detail="Handloom", tiling=(length / 0.050, height * 2.1 / 0.050), sheen=0.1))
        self.follow.append((obj, g.obj))
        return obj

    def rolled(self, g, label, height, base, stitch=None, part="roll", thick=0.0065, seed=3):
        """Turned-up end of both sleeves ("cuff") or both legs ("hem"): a thick, slightly uneven band."""
        rng = np.random.default_rng(seed)
        made = []
        for side in (0, 1):
            a, b = np.asarray(g.edges["front"][label][side]), np.asarray(g.edges["back"][label][side])
            if np.linalg.norm(a[-1] - b[0]) > np.linalg.norm(a[-1] - b[-1]):
                b = b[::-1]
            loop = np.vstack([a, b[1:]])
            loop = np.vstack([loop, loop[:1]])
            s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(loop, axis=0), axis=1))])
            n = 72
            t = np.linspace(0, s[-1], n, endpoint=False)
            loop = gar.smooth_loop(np.stack([np.interp(t, s, loop[:, k]) for k in range(3)], 1), 3)
            c = loop.mean(axis=0)
            axis = unit(np.cross(loop - c, np.roll(loop, -1, 0) - c).sum(axis=0))
            near = cloth.coords(g.obj)
            near = near[np.linalg.norm(near - c, axis=1) < 0.16]
            axis *= np.sign((near.mean(axis=0) - c) @ axis)
            out = loop - c
            out = unit(out - np.outer(out @ axis, axis))
            ang = np.arange(n) / n * 2 * np.pi
            wave = sum(rng.uniform(0.3, 1) / k * np.sin(k * ang + rng.uniform(0, 6.28)) for k in (2, 3, 5, 7))
            crease = sum(rng.uniform(0.3, 1) * np.sin(k * ang + rng.uniform(0, 6.28)) for k in (6, 9, 13)) / 3
            rows = []
            for h, o in ((0.06, 0.0005), (-0.05, 0.4), (0.0, 0.85), (0.22, 1.1), (0.45, 1.0), (0.52, 0.8), (0.60, 1.12), (0.85, 1.05), (0.97, 0.85), (1.0, 0.5), (0.95, 0.12)):
                tall = height * h * (1 + 0.05 * wave * h)
                rows.append(loop + np.outer(tall * np.ones(n), axis) + out * (0.0012 + thick * o + 0.0014 * crease * min(1.0, o))[:, None])
            obj = cloth.grid_object(self.id(f"{part}{side}"), np.array(rows), True, (1, 1), self.blank, self.B.coll)
            length = float(s[-1])
            S = fab.Sheet((length, height * 1.5), base, (1024, 256), seed=seed)
            if stitch:
                S.stitches(S.z, S.x, height * 1.32, stitch)
            tex = S.save(f"{self.name}_{part.title()}", self.tex)
            obj.data.materials.clear()
            obj.data.materials.append(surface(f"{self.name}_{part.title()}", *tex, 0.92, detail="Handloom", tiling=(length / 0.050, height * 1.5 / 0.050), sheen=0.04))
            self.follow.append((obj, g.obj))
            made.append(obj)
        return made

    def applied(self, part, g, poly, width, base, stitch=None, panel="front", lift=0.003, paint=None, detail="Handloom", roughness=0.9):
        """Strip of cloth sewn onto a garment along a line of its flat pattern (wrap edge, placket, patch, border)."""
        poly = np.asarray(poly, np.float64)
        s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(poly, axis=0).T))])
        t = np.linspace(0, s[-1], max(4, int(s[-1] / 0.009)))
        q = np.stack([np.interp(t, s, poly[:, k]) for k in range(2)], 1)
        for _ in range(3):
            q[1:-1] = (q[:-2] + 2 * q[1:-1] + q[2:]) / 4
        d = unit(np.gradient(q, axis=0))
        side = np.stack([d[:, 1], -d[:, 0]], 1)
        us = np.linspace(-0.5, 0.5, 9)  # even, so the stitches painted on it fall where they should
        P = np.array([[g.at(*(q[i] + side[i] * u * width), panel) for u in us] for i in range(len(q))])
        for _ in range(2):
            P[1:-1] = (P[:-2] + 2 * P[1:-1] + P[2:]) / 4
        nrm = unit(np.cross(np.gradient(P, axis=0), np.gradient(P, axis=1)))
        axis = np.array([0.0, float(self.L["spine1"][1]), 0.0])
        nrm = nrm * np.sign((nrm * ((P - axis) * [1, 1, 0])).sum(-1).mean())
        P = P + nrm * (lift * np.array([-0.2, 0.85, 1.0, 1.0, 1.0, 1.0, 1.0, 0.85, -0.2]))[None, :, None]
        obj = cloth.grid_object(self.id(part), P, False, (1, 1), self.blank, self.B.coll)
        if np.array(obj.data.polygons[len(obj.data.polygons) // 2].normal) @ nrm[len(q) // 2, 3] < 0:
            obj.data.flip_normals()
        S = fab.Sheet((width, float(s[-1])), base, (256, 1024), seed=17)
        if stitch:
            S.edges(0.0, None, sides="lr", stitch=stitch, at=(min(0.0062, width * 0.2),))
        if paint:
            paint(S, g)
        a, nm = S.save(f"{self.name}_{part.title()}", self.tex)
        obj.data.materials.clear()
        obj.data.materials.append(surface(f"{self.name}_{part.title()}", a, nm, roughness, detail=detail, tiling=(width / 0.050, float(s[-1]) / 0.050), sheen=0.1))
        self.follow.append((obj, g.obj))
        return obj

    def fringe(self, part, g, end, tint, length=0.03, count=40, radius=0.0011, tassel=0):
        """Loose threads (or `tassel` bigger tassels) along one end of a strip (end 0 = first row, 1 = last)."""
        row = g.ends[end]
        verts, faces = [], []

        def add(path, r):
            v, f, _ = cast.sweep(path, r, r, 5)
            base = sum(len(x) for x in verts)
            verts.append(np.asarray(v))
            faces.extend([i + base for i in q] for q in f)

        n = tassel or count
        for k in range(n):
            t = (k + 0.5) / n * (len(row) - 1)
            i = min(int(t), len(row) - 2)
            p = row[i] * (1 - (t - i)) + row[i + 1] * (t - i)
            for _ in range(9 if tassel else 1):
                sway = self.rng.normal(0, 0.0035 if tassel else 0.003, 3) * [1, 1, 0]
                s = np.linspace(0, 1, 5)
                ln = length * self.rng.uniform(0.8, 1.15)
                path = p + np.outer(s, [0, 0, -ln]) + np.outer(s ** 1.5, sway)
                add(path, radius * np.array([1.3, 1.1, 1.0, 0.9, 0.5]))
            if tassel:
                s = np.linspace(0, 1, 6)
                add(p + np.outer(s, [0, 0, -0.012]), 0.0042 * np.array([0.4, 0.95, 1, 0.8, 1.0, 0.7]))
        S = fab.Sheet((0.05, 0.05), tint, (128, 128), seed=3)
        a, nm = S.save(f"{self.name}_{part.title()}", self.tex)
        v = np.vstack(verts)
        obj = cast.mesh_object(self.id(part), v, faces, self.B.coll, v[:, [0, 2]] * 15, surface(f"{self.name}_{part.title()}", a, nm, 0.9))
        obj[ROLE] = "garment"
        self.follow.append((obj, g.obj))
        return obj

    def ties(self, points, tint, g=None, part="ties", length=0.1, radius=0.0032):
        """Tied cloth cords: a bow of two loops and two hanging ends at each point (position, outward normal)."""
        verts, faces = [], []
        for p, out in points:
            out = unit(out)
            side = unit(np.cross([0, 0, 1.0], out))
            up = np.array([0, 0, 1.0])
            s = np.linspace(0, 1, 16)
            runs = []
            for k, sg in enumerate((-1, 1)):
                loop = p + np.outer(np.sin(s * np.pi) * 0.03 * sg, side) + np.outer(np.sin(s * 2 * np.pi) * 0.007 - 0.012 * np.sin(s * np.pi), up) + np.outer(0.004 + 0.007 * np.sin(s * np.pi), out)
                runs.append((loop, radius))
                hang = p + np.outer(0.012 * sg * s ** 0.7 + 0.004 * np.sin(s * 5 + k), side) + np.outer(-(length * (1 - 0.18 * k)) * s, up) + np.outer(0.005 + 0.002 * np.sin(s * 6), out)
                runs.append((hang, radius * 0.95))
            ball = p + np.outer(np.linspace(-0.006, 0.006, 6), side) + out * 0.006
            runs.append((ball, radius * 1.9))
            for path, r in runs:
                rr = np.full(len(path), r) * np.clip(1.15 - 0.15 * np.arange(len(path)) / len(path), 0.5, 2)
                v, f, _ = cast.sweep(path, rr, rr * 0.8, 7)
                base = sum(len(x) for x in verts)
                verts.append(v)
                faces += [[i + base for i in q] for q in f]
        v = np.vstack(verts)
        S = fab.Sheet((0.1, 0.1), tint, (128, 128), seed=5)
        a, n = S.save(f"{self.name}_{part.title()}", self.tex)
        obj = cast.mesh_object(self.id(part), v, faces, self.B.coll, v[:, [0, 2]] * 20, surface(f"{self.name}_{part.title()}", a, n, 0.92))
        obj[ROLE] = "garment"
        if g is None:
            self.soft.append((obj, None, 0, 0))
        else:
            self.follow.append((obj, g.obj))
        return obj

    def juttis(self, base, thread, part="jutti", point=0.034, curl=0.022, roughness=0.55, cut=0.062, sole="#2a1a12"):
        """Embroidered leather shoes: last-shaped shells with a pointed, slightly turned-up toe and a sole."""
        out = []
        for side in ("Left", "Right"):
            foot = self.B.visible & (self.B.weights(side + "Foot", side + "ToeBase", side + "Leg") > 0.5)
            pts = self.Me.dense(foot)
            pts = pts[pts[:, 2] < 0.13]
            sgn = 1 if side == "Left" else -1
            heel, toe = pts[:, 1].max(), pts[:, 1].min()
            rows, cols = 52, 48
            P = np.empty((rows, cols, 3))
            ys = np.linspace(heel + 0.006, toe - point, rows)
            prev = None
            for i, y in enumerate(ys):
                yy = np.clip(y, toe + 0.016, heel - 0.012)
                sl = pts[np.abs(pts[:, 1] - yy) < 0.012]
                x0, x1 = np.percentile(sl[:, 0], 1), np.percentile(sl[:, 0], 99)
                top = min(sl[:, 2].max(), 0.1)
                cx, hw, ht = (x0 + x1) / 2, (x1 - x0) / 2 + 0.0055, top + 0.006
                front = np.clip((toe + 0.05 - y) / (0.05 + point), 0, 1)
                back = np.clip((y - (heel - 0.03)) / 0.036, 0, 1)
                hw *= max(1 - front ** 1.9, 0.0) ** 0.72 * math.sqrt(max(1 - 0.75 * back ** 3, 0.02)) + 0.02 * (1 - front) + 0.0035
                ht *= 1 - 0.45 * front ** 1.5
                cur = np.array([cx, hw, ht])
                if prev is not None:
                    cur = prev * 0.45 + cur * 0.55
                prev = cur
                cx, hw, ht = cur
                rise = curl * front ** 2.2
                for j in range(cols):
                    a = j / cols * 2 * np.pi
                    sx, sz = math.sin(a), -math.cos(a)
                    ex = math.copysign(abs(sx) ** 0.8, sx)
                    z = ht * (0.5 + 0.5 * math.copysign(abs(sz) ** 0.72, sz))
                    P[i, j] = (cx + hw * ex * (1 + 0.05 * (z < 0.012)), y, z + rise)
            flat = P.reshape(-1, 3)
            for _ in range(3):
                q = flat.reshape(P.shape)
                q[1:-1] = (q[:-2] + 2 * q[1:-1] + q[2:]) / 4
            v = q.reshape(-1, 3)
            faces, luv = [], []
            opening = heel - 0.172
            for i in range(rows - 1):
                for j in range(cols):
                    k = (j + 1) % cols
                    f = [i * cols + j, (i + 1) * cols + j, (i + 1) * cols + k, i * cols + k]
                    c = v[f].mean(axis=0)
                    lim = cut - 0.02 * np.clip((heel - c[1]) / 0.1, 0, 1)
                    if c[1] > opening + 0.042 * min(abs(c[0] - np.interp(-c[1], -ys, q[:, :, 0].mean(axis=1))) / 0.030, 1.4) ** 2 and c[2] > lim:
                        continue
                    if sgn:
                        f = f[::-1]
                    faces.append(f)
                    luv.append([((b % cols + (cols if (b % cols == 0 and j == cols - 1) else 0)) / cols, (b // cols) / (rows - 1)) for b in f])
            rim = {}
            for f in faces:
                for a, b in zip(f, f[1:] + f[:1]):
                    rim[(a, b)] = (b, a) not in rim and rim.get((a, b), True)
            rim = [e for e in rim if (e[1], e[0]) not in rim and min(e) >= cols and max(e) < (rows - 1) * cols]
            near = {}
            for a, b in rim:
                near.setdefault(a, []).append(b)
                near.setdefault(b, []).append(a)
            for _ in range(14):  # the cut edge runs in a smooth line, not along the grid
                v_ = v.copy()
                for a, others in near.items():
                    if len(others) == 2:
                        v_[a] = v[a] * 0.4 + (v[others[0]] + v[others[1]]) * 0.3
                v = v_
            cap = [(rows - 1) * cols + j for j in range(cols)]
            faces.append(cap)
            luv.append([(0.5, 0.99)] * cols)
            heel_cap = [j for j in range(cols) if v[j, 2] <= cut]
            faces.append(heel_cap[::-1] if len(heel_cap) > 2 else cap[::-1])
            luv.append([(b / cols, 0.01) for b in (heel_cap[::-1] if len(heel_cap) > 2 else cap[::-1])])
            v2, f2, u2 = cloth.hem_fold(v, faces, luv, width=0.008, depth=0.0026)
            out.append(cloth.build_object(self.id(f"{part}_{side[0]}"), v2, f2, u2, self.blank, self.B.coll))
        S = fab.Sheet((0.32, 0.3), base, (1024, 1024), seed=9, slub=0.1, mottling=0.3)
        centre = np.abs(S.x - 0.16)
        if thread is None:
            thread = base
        else:
            S.motif("vine", thread, (centre < 0.05) * (S.z > 0.12), scale=0.42, x=S.x - 0.128, raise_=0.0004)
            S.motif("dots", thread, (centre > 0.055) * (centre < 0.09), scale=0.5, raise_=0.0004)
        S.stitches(np.abs(centre - 0.053), S.z, 0.0, thread, pitch=0.006)
        S.stitches(np.abs(centre - 0.092), S.z, 0.0, thread, pitch=0.006)
        S.blend(np.clip((centre - 0.118) / 0.006, 0, 1), sole, 1.0)
        a, n = S.save(f"{self.name}_{part.title()}", self.tex)
        mat = surface(f"{self.name}_{part.title()}", a, n, roughness, kind="leather", specular=0.45)
        for o in out:
            o.data.materials.clear()
            o.data.materials.append(mat)
            self.soft.append((o, None, 4, 0))
            self.cover.append(o)
        return out

    def tube(self, part, path, radius, mat, closed=False, bone=None, segments=8, role="garment", squash=1.0):
        path = np.asarray(path, np.float64)
        if closed:
            path = np.vstack([path, path[:1]])
        r = np.broadcast_to(np.asarray(radius, np.float64), (len(path),))
        v, f, u = cast.sweep(path, r, r * squash, segments, cap=not closed)
        o = cast.mesh_object(self.id(part), v, f, self.B.coll, u, mat)
        o[ROLE] = role
        if bone:
            self.rigid(o, bone)
        else:
            self.soft.append((o, None, 0, 0))
        return o

    def bangles(self, side, count, mat, spread=0.008, radius=0.0021, part="bangle", grow=0.004, start=0.018):
        """Bangles above the wrist; returns the path of each."""
        paths = []
        a, b = self.L[side + "ForeArm"], self.L[side + "Hand"]
        d = unit(b - a)
        skin = self.B.visible & (self.B.weights(side + "ForeArm", side + "Hand") > 0.5)
        u = unit(np.cross(d, [0, 1.0, 0]))
        v = np.cross(d, u)
        for k in range(count):
            c = b - d * (start + k * spread)
            ring = self.Me.cut(skin, (self.B.world - c) @ d) - c
            pu, pv = ring @ u, ring @ v
            cu, cv = (pu.max() + pu.min()) / 2, (pv.max() + pv.min()) / 2
            r = max(np.ptp(pu), np.ptp(pv)) / 2 + grow
            t = np.linspace(0, 2 * np.pi, 40, endpoint=False)
            path = c + np.outer(cu + np.cos(t) * r, u) + np.outer(cv + np.sin(t) * r * 0.92, v)
            self.tube(f"{part}_{side[0]}{k}", path, radius, mat, closed=True, bone=side + "ForeArm")
            paths.append(path)
        return paths

    def metal(self, label, tint, roughness=0.32, seed=3):
        """Aged metal shared by a character's ornaments."""
        S = fab.Sheet((0.1, 0.1), tint, (256, 256), seed=seed, slub=0.0, mottling=0.35, fade=0.2)
        a, n = S.save(f"{self.name}_{label}", self.tex)
        return surface(f"{self.name}_{label}", a, n, roughness, 0.9, kind="metal", specular=0.5)

    def plain_matter(self, label, tint, roughness=0.8, seed=3):
        """Seed beads, thread, ash, reed: plain matter. Metal with nothing bright to mirror turns black in Unity."""
        S = fab.Sheet((0.1, 0.1), tint, (256, 256), seed=seed, slub=0.0, mottling=0.35, fade=0.2)
        a, n = S.save(f"{self.name}_{label}", self.tex)
        return surface(f"{self.name}_{label}", a, n, roughness, 0.0, kind="solid", specular=0.3)

    def swatches(self):
        """Cloth colours and weaves of the reference picture for the tints named in the recipe's SWATCH: a box in pixels and,
        for cloth that hangs in the shade of the picture, a fifth number that brightens the dye."""
        fab.SWATCHES.clear()
        for tint, box in getattr(self.cfg, "SWATCH", {}).items():
            if self.cfg.CONCEPT:
                portrait = box[0] < 0.42 * self.sheet_width()
                fab.SWATCHES[tint] = (str(self.cfg.CONCEPT), tuple(box), (0.00022 if portrait else 0.00115) * 2496 / self.sheet_width())

    def sheet_width(self):
        from PIL import Image  # pylint: disable=import-outside-toplevel
        return Image.open(self.cfg.CONCEPT).size[0]

    # ---- hair

    def hair_setup(self, base="#1c1613", tip="#33261e", grey=0.0, seed=7, second=None):
        """Strand picture and material of the hair. second: name of an extra colour (greying temples); returns its material only."""
        stem = f"{self.name}_Hair{second or ''}"
        atlas = hair.strand_atlas(self.tex / f"{stem}.png", fab.paint.colour(base), fab.paint.colour(tip), grey, seed=seed)
        if second:
            return hair.hair_material(stem, atlas)
        self.hair_mat = hair.hair_material(stem, atlas)
        self.hair_tint = base
        tone = float(np.mean(fab.paint.colour(base)))
        self.hair_look = dict(grey=grey, light=tone > 0.37)
        return self.hair_mat

    def scalp(self, weight, part="hair", face=False, surfaces=(), mat=None, **kw):
        if not isinstance(part, str):  # a number is the place of the parting, a word the name of the piece
            kw["part"], part = part, "hair"
        o = hair.scalp_hair(self.B, self.L, self.H, self.id(part), mat or self.hair_mat, self.B.coll, self.rng, weight, surfaces=surfaces, **kw)
        self.head.append(o)
        return o

    def press_hair(self, ring, z, height, soft=0.03):
        """A band tied over the hair presses it down: hair behind the band stays inside it and swells again beyond.
        ring: (angles, radii) of the band about the head centre, z: its height at those angles."""
        c = self.H.centre
        for o in self.head:
            if not o.get("hair_cards"):
                continue
            co = cloth.coords(o)
            d = co[:, :2] - c[:2]
            r = np.linalg.norm(d, axis=1)
            a = np.arctan2(d[:, 1], d[:, 0]) % (2 * np.pi)
            limit = np.interp(a, ring[0], ring[1], period=2 * np.pi) - 0.0025
            off = np.clip((np.abs(co[:, 2] - np.interp(a, ring[0], z, period=2 * np.pi)) - height / 2) / soft, 0, 1)
            limit = limit + 0.034 * off ** 1.6
            k = np.where((off < 1) & (r > limit), limit / np.maximum(r, 1e-6), 1.0)
            co[:, :2] = c[:2] + d * k[:, None]
            o.data.vertices.foreach_set("co", co.ravel().astype(np.float32))
            o.data.update()

    def pictured(self, key):
        """The reference portrait shows this hair: it is planted from the picture, not from the recipe's numbers."""
        P = getattr(self.B, "portrait", None)
        return P is not None and bool(P.marks.get(key))

    def brows(self, **kw):
        if self.pictured("brow"):
            o = hair.portrait_brows(self.B, self.H, self.id("brows"), self.hair_mat, self.B.coll, self.rng, **getattr(self.cfg, "BROW", {}))
        else:
            o = hair.brows(self.B, self.L, self.H, self.id("brows"), self.hair_mat, self.B.coll, self.rng, **{**self.hair_look, **kw})
        self.face.append(o)
        return o

    def lashes(self, **kw):
        mat = self.hair_mat
        if self.hair_look["grey"] >= 0.5 or self.hair_look["light"]:  # white lashes glow in Unity's light like the rim of a pair of glasses
            mat = self.hair_setup("#2e2520", "#4a3e36", second="Lash")
        o = hair.lashes(self.B, self.L, self.id("lashes"), mat, self.B.coll, self.rng, **kw)
        self.face.append(o)
        return o

    def moustache(self, **kw):
        if self.pictured("moustache"):
            o = hair.portrait_moustache(self.B, self.H, self.id("moustache"), self.hair_mat, self.B.coll, self.rng, **{**self.hair_look, **getattr(self.cfg, "MOUSTACHE", {})})
        else:
            o = hair.moustache(self.B, self.L, self.H, self.id("moustache"), self.hair_mat, self.B.coll, self.rng, **{**self.hair_look, **kw})
        self.face.append(o)
        return o

    def beard(self, weight, part="beard", **kw):
        mat = kw.pop("mat", None)
        if mat is not None:  # single grey bristles over the pictured stubble
            o = hair.beard(self.B, self.L, self.H, self.id(part), mat, self.B.coll, self.rng, weight, **kw)
            self.face.append(o)
            return o
        if getattr(self.B, "portrait", None) is not None and not self.pictured("beard"):
            return None  # stubble: the portrait skin carries it
        if self.pictured("beard"):
            o = hair.portrait_beard(self.B, self.H, self.id(part), self.hair_mat, self.B.coll, self.rng, **{**self.hair_look, **getattr(self.cfg, "BEARD", {})})
        else:
            o = hair.beard(self.B, self.L, self.H, self.id(part), self.hair_mat, self.B.coll, self.rng, weight, **{**self.hair_look, **kw})
        self.face.append(o)
        return o

    # ---- rigging the outfit

    def finish(self, keep_skin=None):
        """Weights for every piece, covered skin hidden, simulation helpers removed."""
        B = self.B
        bpy.context.view_layer.update()
        fingers = [f"{s}Hand{f}{i}" for s in ("Left", "Right") for f in ("Thumb", "Index", "Middle", "Ring", "Pinky") for i in (1, 2, 3)]
        hands = B.weights("LeftHand", "RightHand", *fingers) > 0.3
        arms = B.weights("LeftArm", "RightArm", "LeftForeArm", "RightForeArm", "LeftHand", "RightHand", *fingers) > 0.35
        body_only, sleeved = B.visible & ~arms, B.visible & ~hands
        for obj, below, rounds, extra in self.soft:
            g = self.worn.get(obj.name, (None,))[0]
            trunk = g.trunk(obj) if g is not None and hasattr(g, "trunk") else None  # the arms hang beside the clothes: only sleeves follow them
            cast.transfer_weights(obj, B.obj, B.rig, B.world, body_only if trunk is None else sleeved, k=4,
                                  override=getattr(self, "overrides", {}).get(obj.name), second=None if trunk is None else (trunk, body_only))
            if rounds:
                cloth.soften_weights(obj, rounds, below, extra)
        for obj in self.solid:
            bone = obj.get("bone")
            if bone:
                cast.transfer_weights(obj, B.obj, B.rig, B.world, B.visible, override=lambda p, b=bone: {f"mixamorig:{b}": 1.0})
            else:
                cast.transfer_weights(obj, B.obj, B.rig, B.world, body_only, k=6)
                cloth.soften_weights(obj, 14)
        for obj, source in self.follow:
            copy_weights(obj, source, B.rig)
        for obj in self.head + self.face:
            if "strand_root" in obj.data.attributes:
                self._root_weights(obj)
            else:
                cast.transfer_weights(obj, B.obj, B.rig, B.world, B.visible, override=gar.head_only)
        import cast_fit  # pylint: disable=import-outside-toplevel
        mains = [obj for obj, *_ in self.soft if getattr(self.worn.get(obj.name, (None,))[0], "kind", "") == "upper"]
        done, sleeved_skin = cast_fit.fit(B, mains, getattr(self.cfg, "SITS", False), getattr(self.cfg, "SLIM_SLEEVES", None))
        names = cast.bone_groups(B.obj)
        for obj, source in self.follow:
            sleeve = next((s for o, s in done if o == source), None)
            if sleeve is not None:
                cast_fit.follow(B, obj, source, sleeve, names)
        covered = cloth.covered_skin(B, self.cover, keep=keep_skin) | sleeved_skin
        import cast_character as character  # pylint: disable=import-outside-toplevel
        character.hide_skin(B, covered)
        if B.moves:
            B.leave_stance([*(o for o, *_ in self.soft), *self.solid, *(o for o, _ in self.follow)], cast_fit.underarms(B, done))
        cloth.remove([*self.colliders, *(o for o in (self.trunk_col, self.no_hands) if o)])

    def _root_weights(self, obj):
        """Hair cards follow the skin at their root as a whole."""
        n = len(obj.data.vertices)
        root = np.empty(n * 3, np.float32)
        obj.data.attributes["strand_root"].data.foreach_get("vector", root)
        root = np.round(root.reshape(-1, 3), 5)
        neck = self.B.weights("Neck", "Spine2", "LeftShoulder", "RightShoulder")
        from mathutils import kdtree  # pylint: disable=import-outside-toplevel
        vis = np.flatnonzero(self.B.visible)
        tree = kdtree.KDTree(len(vis))
        for i in vis:
            tree.insert(Vector(self.B.world[i]), int(i))
        tree.balance()
        uniq, inv = np.unique(root, axis=0, return_inverse=True)
        share = np.array([min(1.0, neck[tree.find(Vector(p))[1]]) for p in uniq])[inv.reshape(-1)]
        for g in cast.bone_groups(self.B.obj):
            if not obj.vertex_groups.get(g):
                obj.vertex_groups.new(name=g)
        head, nk = obj.vertex_groups["mixamorig:Head"], obj.vertex_groups["mixamorig:Neck"]
        for i in range(n):
            if share[i] < 0.98:
                head.add([i], float(1 - share[i]), "REPLACE")
            if share[i] > 0.02:
                nk.add([i], float(share[i]), "REPLACE")
        mod = obj.modifiers.get("Armature") or obj.modifiers.new("Armature", "ARMATURE")
        mod.object = self.B.rig
        obj.parent = self.B.rig
        obj.matrix_parent_inverse = self.B.rig.matrix_world.inverted()

    def pack_face(self):
        """One object for all hair that moves with the face."""
        o = hair.join(self.face, self.id("facehair"))
        o[cast.FACE_KEYS_PROP] = json.dumps([])
        self.face = [o]
        return o


def paint_sheet_edges(S, _g):
    S.edges(0.012, None, sides="b", stitch="#8a7a60", at=(0.006,))
