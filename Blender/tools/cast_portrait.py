"""The reference portrait's own skin on the model: pores, lines, moles, brows and stubble, with the studio light taken out.

`portrait_skin` finds the portrait's camera from the marked features (`<Name>_Face.json`, see cast_face), reads the
photograph through it onto the skin texture, fills the unseen side from the seen one, and deepens the normal map with the
same detail. The marks also hold `skin` (polygons of bare skin in the portrait) and `cut` (hair or cloth inside them)
and may hold `hair` (the seen half of the hair, whose lower edge is the hairline).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from cast_face import FACING, project, read_marks, rotation, view_direction

SKIN_SIZE = 4096
PICKS = Path(__file__).parent / "face_picks.json"  # feature -> vertex of the MakeHuman mesh
LUMA = np.array([0.3, 0.59, 0.11], np.float32)


def find_camera(world, picks, marks):
    """Camera of the portrait for a finished head; the shape stays as it is."""
    names = [k for k in marks["points"] if k in picks and k not in ("chin", "ear_front", "ear_back")]
    ids = np.array([picks[k] for k in names])
    goal = np.array([marks["points"][k][:2] for k in names], float)
    centre = world[ids].mean(axis=0) + [0, 0.05, 0]
    span = np.ptp(goal[:, 1]) / np.ptp(world[ids][:, 2])
    cam = np.array([0.0, -0.6, 0.0, *goal.mean(axis=0), np.log(span), np.log(1.5)])
    steps = np.array([1e-4, 1e-4, 1e-4, 0.1, 0.1, 1e-4, 1e-3])
    limit = 0.2 * np.array([1, 1, 1, 400, 400, 1, 1])
    for _ in range(40):
        r = (project(world[ids], cam, centre) - goal).ravel()
        J = np.array([((project(world[ids], cam + np.eye(7)[k] * steps[k], centre) - goal).ravel() - r) / steps[k] for k in range(7)]).T
        A = np.vstack([J, np.diag([1e-3] * 6 + [30.0])])
        b = -np.concatenate([r, [0] * 6, [(cam[6] - np.log(1.5)) * 30.0]])
        cam = cam + np.clip(np.linalg.lstsq(A, b, rcond=None)[0], -limit, limit)
    err = np.linalg.norm(project(world[ids], cam, centre) - goal, axis=1)
    return cam, centre, float(err.mean())


def raster(uv_loops, faces, values, box, size):
    """Per-vertex values (n x k) painted over the uv layout inside box = (x0, y0, x1, y1) texels; NaN where empty."""
    x0, y0, x1, y1 = box
    out = np.full((y1 - y0, x1 - x0, values.shape[1]), np.nan, np.float32)
    for loops, ids in zip(uv_loops, faces):
        for b, c in ((k, k + 1) for k in range(1, len(ids) - 1)):
            t = loops[[0, b, c]] * size - [x0, y0]
            lo = np.maximum(np.floor(t.min(0)).astype(int) - 1, 0)
            hi = np.minimum(np.ceil(t.max(0)).astype(int) + 2, [x1 - x0, y1 - y0])
            if (hi <= lo).any():
                continue
            x, y = np.meshgrid(np.arange(lo[0], hi[0]) + 0.5, np.arange(lo[1], hi[1]) + 0.5)
            d = (t[1, 1] - t[2, 1]) * (t[0, 0] - t[2, 0]) + (t[2, 0] - t[1, 0]) * (t[0, 1] - t[2, 1])
            if abs(d) < 1e-9:
                continue
            u = ((t[1, 1] - t[2, 1]) * (x - t[2, 0]) + (t[2, 0] - t[1, 0]) * (y - t[2, 1])) / d
            v = ((t[2, 1] - t[0, 1]) * (x - t[2, 0]) + (t[0, 0] - t[2, 0]) * (y - t[2, 1])) / d
            inside = (u > -0.03) & (v > -0.03) & (u + v < 1.03)
            val = u[..., None] * values[ids[0]] + v[..., None] * values[ids[b]] + (1 - u - v)[..., None] * values[ids[c]]
            out[lo[1]:hi[1], lo[0]:hi[0]][inside] = val[inside]
    return out


def blur(a, s):
    """Gaussian blur by three box passes, any number of channels."""
    a = np.asarray(a, np.float32)
    k = int(s // 3)
    if k >= 2:  # wide blurs on a reduced image look the same and take a fraction of the time
        from PIL import Image  # pylint: disable=import-outside-toplevel
        h, w = a.shape[:2]
        th, tw = -(-h // k), -(-w // k)
        flat = np.pad(a.reshape(h, w, -1), ((0, th * k - h), (0, tw * k - w), (0, 0)), mode="edge")
        small = blur(flat.reshape(th, k, tw, k, -1).mean(axis=(1, 3)), s / k)
        full = [np.asarray(Image.fromarray(small[..., c]).resize((tw * k, th * k), Image.BICUBIC))[:h, :w] for c in range(small.shape[2])]
        return np.stack(full, 2).reshape(a.shape)
    r = max(1, int(round(s * 0.98)))
    for _ in range(3):
        for axis in (0, 1):
            pad = [(0, 0)] * a.ndim
            pad[axis] = (r + 1, r)
            c = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis, dtype=np.float64)
            n = c.shape[axis]
            a = ((np.take(c, np.arange(2 * r + 1, n), axis=axis) - np.take(c, np.arange(0, n - 2 * r - 1), axis=axis)) / (2 * r + 1)).astype(np.float32)
    return a


def sample(img, uv):
    """Bilinear lookup at pixel coordinates."""
    h, w = img.shape[:2]
    x, y = np.clip(uv[..., 0], 0, w - 1.001), np.clip(uv[..., 1], 0, h - 1.001)
    i, j = x.astype(int), y.astype(int)
    fx, fy = (x - i)[..., None], (y - j)[..., None]
    if img.ndim == 2:
        img = img[..., None]
    return img[j, i] * (1 - fx) * (1 - fy) + img[j, i + 1] * fx * (1 - fy) + img[j + 1, i] * (1 - fx) * fy + img[j + 1, i + 1] * fx * fy


def smooth(a, lo, hi):
    t = np.clip((a - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


def allowed_area(marks, size):
    from PIL import Image, ImageDraw, ImageFilter  # pylint: disable=import-outside-toplevel
    allow = Image.new("L", size, 0)
    draw = ImageDraw.Draw(allow)
    grow = 2 * float(np.ptp([p[1] for p in marks["points"].values()])) / 500 * 8
    for key, fill in (("skin", 255), ("cut", 0)):
        for poly in marks.get(key, []):
            draw.polygon([tuple(p) for p in poly], fill=fill)
            if key == "cut" and marks.get("moustache") and len(poly) < 40:  # stray hairs around it go too
                draw.line([tuple(p) for p in poly] + [tuple(poly[0])], fill=0, width=int(grow), joint="curve")
    return np.asarray(allow.filter(ImageFilter.MinFilter(9)).filter(ImageFilter.GaussianBlur(7)), np.float32) / 255


def cut_area(marks, size):
    """The marked `cut` places around a moustache, a little widened."""
    from PIL import Image, ImageDraw, ImageFilter  # pylint: disable=import-outside-toplevel
    area = Image.new("L", size, 0)
    draw = ImageDraw.Draw(area)
    k = float(np.ptp([p[1] for p in marks["points"].values()])) / 500
    for poly in marks.get("cut", []) if marks.get("moustache") else []:
        if len(poly) < 40:
            draw.polygon([tuple(p) for p in poly], fill=255)
            draw.line([tuple(p) for p in poly] + [tuple(poly[0])], fill=255, width=int(24 * k), joint="curve")
    return np.asarray(area.filter(ImageFilter.GaussianBlur(4 * k)), np.float32) / 255


GROOM = ("brow", "moustache", "beard")  # marks: polygons of the hair on the seen half of the face


class Portrait:
    """A finished head seen through its reference portrait: where the picture shows hair, and points of it in space."""

    def __init__(self, B, marks_path):
        from PIL import Image  # pylint: disable=import-outside-toplevel
        self.B, self.marks = B, read_marks(marks_path)
        img = Image.open(Path(marks_path).parent / self.marks["image"]).convert("RGB")
        self.size = img.size
        self.photo = (np.asarray(img, np.float32) / 255) ** 2.2
        self.cam, self.centre, self.err = find_camera(B.world, json.loads(PICKS.read_text(encoding="utf-8")), self.marks)
        self.allow = allowed_area(self.marks, img.size)
        self.scale = float(np.ptp([p[1] for p in self.marks["points"].values()])) / 500  # portraits differ in resolution
        self.eye = self.centre + view_direction(self.cam) * np.exp(self.cam[6])

    def region(self, key, soft=4, grow=0):
        from PIL import Image, ImageDraw, ImageFilter  # pylint: disable=import-outside-toplevel
        mask = Image.new("L", self.size, 0)
        if self.marks.get(key):
            ImageDraw.Draw(mask).polygon([tuple(p) for p in self.marks[key]], fill=255)
        if grow:
            small = mask.resize((mask.width // 4, mask.height // 4)).filter(ImageFilter.MaxFilter(2 * max(int(grow * self.scale / 4), 1) + 1))
            mask = small.resize(mask.size, Image.BILINEAR)
        return np.asarray(mask.filter(ImageFilter.GaussianBlur(float(soft * self.scale))), np.float32) / 255

    def hairiness(self):
        """How far each pixel is from bare skin, 0..1: darker, or (white hair) less coloured."""
        if not hasattr(self, "_hair"):
            lg = np.log(self.photo @ LUMA + 0.004)
            top = self.photo.max(axis=2)
            sat = (top - self.photo.min(axis=2)) / (top + 0.01)
            groom = np.max([self.region(k) for k in GROOM], axis=0)
            w = self.allow * (1 - 0.98 * groom)
            s = 45 * self.scale
            ref, ref_sat = (blur(v * w, s) / np.maximum(blur(w, s), 1e-4) for v in (lg, sat))
            hair = smooth(ref - lg, 0.25, 0.8)
            if self.marks.get("white"):
                hair = np.maximum(hair * 0.4, smooth(ref_sat - sat, 0.06, 0.24))
            self._hair = hair
        return self._hair

    def seen_half(self, p):
        """The portrait shows the character's right: the other side takes the mirrored place."""
        return np.asarray(p) * np.where(np.asarray(p)[:, :1] > 0, [-1.0, 1, 1], [1.0, 1, 1])

    def read(self, image, p):
        return sample(image, project(self.seen_half(p), self.cam, self.centre))[:, 0]

    def density(self, key, p, plain=0.35):
        """Hair density at skin points inside a marked region."""
        image = self.region(key, 2.5) * (plain + (1 - plain) * blur(self.hairiness(), 3 * self.scale))
        return self.read(image, p)

    def lift(self, pixels, height=0.004):
        """Marked pixels as points in space, `height` over the skin; past the outline they keep the last depth."""
        from mathutils import Vector  # pylint: disable=import-outside-toplevel
        turn = (rotation(self.cam[:3]) @ FACING).T
        f = np.exp(self.cam[5] + self.cam[6])
        out, depth = [], None
        for px, py in pixels:
            d = turn @ np.array([(px - self.cam[3]) / f, (py - self.cam[4]) / f, 1.0])
            d /= np.linalg.norm(d)
            hit = self.B.bvh.ray_cast(Vector(self.eye), Vector(d))
            if hit[0] is not None:
                depth = hit[3] - height / max(-float(np.array(hit[1]) @ d), 0.35)
            out.append(self.eye + d * depth)
        return np.array(out)


def shade_eyes(B, texture):
    """Soft shade of the lids and corners on the eyeballs (painted, the same in Blender and Unity)."""
    from PIL import Image  # pylint: disable=import-outside-toplevel
    eyes = next(o for k, o in B.parts.items() if "high-poly" in k)
    mesh = eyes.data
    co = np.array([eyes.matrix_world @ v.co for v in mesh.vertices])
    lids = B.world[B.visible]
    lids = lids[np.linalg.norm(lids[:, None] - np.array([co[co[:, 0] > 0].mean(0), co[co[:, 0] < 0].mean(0)]), axis=2).min(1) < 0.03]
    shade = np.ones(len(co))
    for i, p in enumerate(co):
        d = np.linalg.norm(lids - p, axis=1)
        k = np.argsort(d)[:6]
        above = np.clip((lids[k, 2].mean() - p[2]) / 0.004, 0, 1)  # the upper lid throws the longer shade
        shade[i] = 1 - (0.35 + 0.3 * above) * np.exp(-(d[k[0]] / (0.0018 + 0.0022 * above)) ** 2)
    uv = mesh.uv_layers.active.data
    img = Image.open(texture).convert("RGBA")
    size = img.size[0]
    front = co[:, 1] < np.where(co[:, 0] > 0, co[co[:, 0] > 0][:, 1].mean(), co[co[:, 0] < 0][:, 1].mean())
    faces, loops = [], []
    for poly in mesh.polygons:
        if all(front[i] for i in poly.vertices):
            faces.append(list(poly.vertices))
            loops.append(np.array([[uv[k].uv[0], 1 - uv[k].uv[1]] for k in poly.loop_indices]))
    layer = np.nan_to_num(raster(loops, faces, shade[:, None], (0, 0, size, size), size)[..., 0], nan=1.0)
    rgba = np.asarray(img, np.float32) / 255
    rgba[..., :3] *= blur(layer, size / 400)[..., None]
    Image.fromarray((rgba * 255 + 0.5).astype(np.uint8), "RGBA").save(texture)


def portrait_skin(B, work, name, marks_path, tone=None, keep_shade=0.42):
    """Returns the skin tone used (sRGB). tone None keeps the portrait's own."""
    from PIL import Image  # pylint: disable=import-outside-toplevel
    P = Portrait(B, marks_path)
    import hashlib  # pylint: disable=import-outside-toplevel
    normal_, base_ = Path(B.obj["skin_normal"]), Path(B.obj["skin_base"])
    pores = work / f"{name}_SkinPores_N.png"
    if not pores.is_file() or pores.stat().st_mtime < base_.stat().st_mtime:  # a new body brings its own pores
        pores.write_bytes(normal_.read_bytes())
    seed = hashlib.sha1()
    for part in (np.round(B.world, 5).tobytes(), P.photo.tobytes(), Path(marks_path).read_bytes(), base_.read_bytes(), pores.read_bytes(), Path(__file__).read_bytes(),
                 repr((None if tone is None else [round(float(v), 5) for v in tone], keep_shade, SKIN_SIZE)).encode()):
        seed.update(part)
    kept, out = work / f"{name}_SkinPortrait.npz", work / f"{name}_SkinPortrait.png"
    if kept.is_file() and out.is_file():
        old = np.load(kept)
        if str(old["key"]) == seed.hexdigest():
            normal_.write_bytes(old["normal"].tobytes())
            B.obj["skin_base"] = str(out)
            B.portrait, B.portrait_cover = P, old["cover"]
            print("[face]", name, "portrait skin kept from the last dressing", flush=True)
            return old["tone"]
    photo, cam, centre, err, allow, extent = P.photo, P.cam, P.centre, P.err, P.allow, P.size
    eye = P.eye.astype(np.float32)
    groom = np.max([P.region(k) for k in GROOM], axis=0)
    ears = B.world[B.group("ears") & B.visible]
    ear = np.array([np.exp(-(np.linalg.norm(ears - p, axis=1).min() / 0.007) ** 2) for p in B.world])
    held = np.clip((B.weights("Head", "Neck") - 0.15) / 0.6, 0, 1)

    size = SKIN_SIZE
    mask = B.visible & ((B.weights("Head") > 0.02) | (B.weights("Neck") > 0.05))
    uv = B.obj.data.uv_layers.active.data
    faces, loops = [], []
    for poly in B.obj.data.polygons:
        ids = list(poly.vertices)
        if all(mask[i] for i in ids):
            faces.append(ids)
            loops.append(np.array([[uv[k].uv[0], 1 - uv[k].uv[1]] for k in poly.loop_indices]))
    allp = np.vstack(loops) * size
    box = (*np.maximum(np.floor(allp.min(0)).astype(int) - 8, 0), *np.minimum(np.ceil(allp.max(0)).astype(int) + 8, size))
    data = raster(loops, faces, np.hstack([B.world, B.normals, ear[:, None], held[:, None]]), box, size)
    ok = np.isfinite(data[..., 0])
    step = np.linalg.norm(np.diff(data[..., :3], axis=1), axis=2)
    texel = float(np.median(step[ok[:, 1:] & ok[:, :-1]]))
    mm = 0.001 / texel
    pos, nrm = np.nan_to_num(data[..., :3]), np.nan_to_num(data[..., 3:6])
    ear, held = np.nan_to_num(data[..., 6]), smooth(np.nan_to_num(data[..., 7]), 0, 1)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=2, keepdims=True), 1e-6)

    def view(p, n):
        """Photo coordinates and how well the photograph sees the point."""
        q = project(p.reshape(-1, 3).astype(np.float64), cam, centre).reshape(*p.shape[:2], 2)
        ray = eye - p
        far = np.linalg.norm(ray, axis=2)
        facing = (n * ray).sum(2) / far
        cell = 6
        gw, gh = extent[0] // cell + 2, extent[1] // cell + 2
        gx, gy = np.floor(q[..., 0] / cell).astype(int), np.floor(q[..., 1] / cell).astype(int)
        inside = ok & (gx >= 0) & (gy >= 0) & (gx < gw) & (gy < gh)
        depth = np.full(gw * gh, np.inf)
        front = inside & (facing > 0)
        np.minimum.at(depth, (gy * gw + gx)[front], far[front])
        seen = np.zeros(p.shape[:2], bool)
        seen[inside] = far[inside] < depth[(gy * gw + gx)[inside]] + 0.007
        return q, (smooth(facing, 0.18, 0.55) * seen * sample(allow, q)[..., 0]).astype(np.float32)

    flip = np.array([-1, 1, 1], np.float32)
    q1, w1 = view(pos, nrm)
    q2, w2 = view(pos * flip, nrm * flip)
    # Hair that stands off the face (tips of a moustache) belongs to neither side's skin.
    seen_q = np.where((pos[..., 0] < 0)[..., None], q1, q2)
    free = 1 - sample(cut_area(P.marks, extent), seen_q)[..., 0]
    w1, w2 = (w1 * free).astype(np.float32), (w2 * free).astype(np.float32)
    # The better view per place, with a soft border between the two.
    own = smooth(blur((w1 > w2 * 0.8).astype(np.float32), 5 * mm), 0.35, 0.65) * (w1 > 0.01)
    own = np.where(w2 < 0.02, 1.0, own).astype(np.float32)
    c1, c2 = (np.nan_to_num(np.clip(sample(photo, q), 0, None)).astype(np.float32) for q in (q1, q2))
    # Where both views meet, the mirrored one takes the brightness and colour of the other, so no line runs down the face.
    both = ((w1 > 0.04) & (w2 > 0.04)).astype(np.float32) * np.exp(-((own - 0.5) / 0.49) ** 8)
    both = both + 0.02 * ((w1 > 0.04) & (w2 > 0.04))
    # Bare skin alone tells the difference: hair, nostrils and lamps lie elsewhere in the two views.
    dark, lit = c1 @ LUMA + 0.004, c2 @ LUMA + 0.004
    level = np.median(lit[(w1 > 0.3) | (w2 > 0.3)])
    both *= (1 - sample(groom, seen_q)[..., 0]) * (np.minimum(dark, lit) > 0.35 * level) * (np.maximum(dark, lit) < 2.2 * level) + 1e-4
    gap = blur(np.log(dark / lit)[..., None] * both[..., None], 9 * mm) / np.maximum(blur(both, 9 * mm), 1e-6)[..., None]
    seam = np.clip(blur(((own > 0.02) & (own < 0.98)).astype(np.float32), 7 * mm) * 6, 0, 1) * (w1 > 0.0) * (w2 > 0.02)
    c2 = c2 * np.exp(np.clip(gap, -0.45, 0.45) * blur(seam, 3 * mm)[..., None])
    colour = c1 * own[..., None] + c2 * (1 - own[..., None])
    cover = (w1 * own + w2 * (1 - own)) * held
    bare = 1 - 0.98 * (sample(groom, q1)[..., 0] * own + sample(groom, q2)[..., 0] * (1 - own))
    bare = np.minimum(bare, 1 - 0.98 * sample(groom, seen_q)[..., 0])  # the far half of a moustache is no skin either
    solid = (cover > 0.3).astype(np.float32)

    def local(a, s, w=solid):
        w3 = w[..., None] if a.ndim == 3 else w
        return blur(a * w3, s) / np.maximum(blur(w3, s), 1e-3)

    # Studio light out: even the broad brightness, keep everything finer than about two centimetres.
    lg = np.log(colour @ LUMA + 0.004)
    broad = local(lg, 17 * mm, solid * bare)  # hair does not count as shade
    even = np.exp((float(np.percentile(broad[cover > 0.6], 62)) - broad) * (1 - keep_shade))
    shine = np.exp(np.minimum(0.10 - (lg - local(lg, 1.6 * mm)), 0) * 0.8)  # wet highlights belong to the renderer
    glare = np.exp(np.minimum(0.10 - (lg + np.log(shine) - local(lg, 7 * mm, solid * bare)), 0) * 0.75)  # the studio's rim and window lights
    albedo = colour * (even * shine * blur(glare, 0.4 * mm))[..., None]
    # Reflections of the studio lamps are paler than the skin around them: fill them from it.
    pale = 1 - albedo[..., 2] / np.maximum(albedo[..., 0], 1e-3)
    usual = float(np.median(pale[(cover > 0.6) & (bare > 0.8)]))
    white = smooth(usual * 0.86 - pale, 0.0, usual * 0.22) * smooth(lg - local(lg, 9 * mm, solid * bare), -0.12, 0.04) * bare
    white = np.clip(blur(white.astype(np.float32), 0.5 * mm) * 1.5, 0, 1)
    albedo += (local(albedo, 5 * mm, solid * bare * (1 - white) + 1e-4) - albedo) * (0.92 * white)[..., None]
    albedo += (local(albedo, 4 * mm) - albedo) * (0.85 * ear)[..., None]  # folds of the ear are not the model's
    middle = np.median(albedo[(cover > 0.6) & (bare > 0.8)], axis=0)
    goal = middle if tone is None else np.asarray(tone, np.float32) ** 2.2
    albedo = np.clip(albedo * (goal / middle)[None, None], 0, None)

    x0, y0, x1, y1 = box
    area = np.s_[y0:y1, x0:x1]
    a = smooth(blur(cover, 1.5 * mm), 0.05, 0.6)[..., None]
    base = Path(B.obj["skin_base"])
    rgb = np.array(Image.open(base).convert("RGB").resize((size, size), Image.LANCZOS))
    under = (rgb[area].astype(np.float32) / 255) ** 2.2
    if tone is None:  # the scan under it takes the portrait's tone
        lin = np.median((rgb[::16, ::16].astype(np.float32) / 255).reshape(-1, 3) ** 2.2, axis=0)
        gain = goal / np.maximum(lin, 1e-4)
        rgb = (np.clip((rgb.astype(np.float32) / 255) ** 2.2 * gain, 0, 1) ** (1 / 2.2) * 255 + 0.5).astype(np.uint8)
        under = under * gain
    # The scan around it takes the colour of the nearest portrait skin, so no edge shows.
    w = solid * np.clip(bare, 0, 1)
    ratio = local(np.log((albedo + 0.002) / (under + 0.002)), 22 * mm, w)
    near = smooth(blur(w, 22 * mm), 0.0, 0.22) * ok * held
    under = under * np.exp(np.clip(ratio, -0.45, 0.45) * near[..., None])
    skin = under * (1 - a) + albedo * a
    # Skin seen at a glancing angle came out grey: give it back the colour of the lit face, at the same lightness.
    fair = np.clip(np.where(a[..., 0] > 0.5, bare, 1), 0, 1) * ok
    wide_ = local(skin, 5 * mm, fair + 1e-4)
    grey = 1 - wide_[..., 2] / np.maximum(wide_[..., 0], 1e-3)
    want = 1 - goal[2] / max(float(goal[0]), 1e-3)
    pull = 0.85 * smooth(want * 1.0 - grey, 0.0, want * 0.22) * blur(fair.astype(np.float32), 1 * mm) * held
    tint_ = goal / float(goal @ LUMA) * (wide_ @ LUMA)[..., None] / np.maximum(wide_, 1e-3)
    skin = skin * (1 + (np.clip(tint_, 0.4, 2.5) - 1) * pull[..., None])
    rgb[area] = (np.clip(skin, 0, 1) ** (1 / 2.2) * 255 + 0.5).astype(np.uint8)
    out = work / f"{name}_SkinPortrait.png"
    Image.fromarray(rgb, "RGB").save(out, compress_level=1)
    B.obj["skin_base"] = str(out)

    normal = Path(B.obj["skin_normal"])
    clean = work / f"{name}_SkinPores_N.png"
    nm = np.array(Image.open(clean).convert("RGB").resize((size, size), Image.BICUBIC))
    fine = lg + np.log(shine)
    calm = 1 - np.clip(blur((own * (1 - own) * 4).astype(np.float32), 0.8 * mm) * 1.6, 0, 1)  # the join of the two views is no crease
    relief = (1 - 0.8 * ear) * calm * np.clip(local(fine, 0.25 * mm) - local(fine, 2.2 * mm), -0.5, 0.35) * 0.00055  # dark lines are creases
    part = nm[area].astype(np.float32) / 255 * 2 - 1
    slope = part[..., :2] / np.maximum(part[..., 2:], 0.2) * (1 - 0.6 * a)
    slope[..., 0] -= np.gradient(relief, axis=1) / texel * a[..., 0]
    slope[..., 1] += np.gradient(relief, axis=0) / texel * a[..., 0]
    block = np.dstack([slope, np.ones(slope.shape[:2], np.float32)])
    nm[area] = ((block / np.linalg.norm(block, axis=2, keepdims=True) * 0.5 + 0.5) * 255 + 0.5).astype(np.uint8)
    Image.fromarray(nm, "RGB").save(normal, compress_level=4)
    srgb = np.clip(goal, 0, 1) ** (1 / 2.2)
    B.portrait = P
    B.portrait_cover = np.zeros(len(B.world))
    for uvs, ids in zip(loops, faces):
        at = np.clip((uvs * size).astype(int) - [x0, y0], 0, [x1 - x0 - 1, y1 - y0 - 1])
        B.portrait_cover[ids] = np.maximum(B.portrait_cover[ids], a[at[:, 1], at[:, 0], 0])
    np.savez(kept, key=seed.hexdigest(), normal=np.frombuffer(normal.read_bytes(), np.uint8), cover=B.portrait_cover, tone=srgb)
    print("[face]", name, "portrait skin: camera error", round(err, 1), "px, texel", round(texel * 1000, 3), "mm, covered", round(float((cover > 0.3).sum() / ok.sum()) * 100),
          "%%, tone #%02x%02x%02x" % tuple(int(v) for v in srgb * 255), flush=True)
    return srgb
