"""Fabric painter for the sewn cast garments (cast_cloth.py).

Every garment gets an albedo and a normal map in its own flat-pattern layout, so borders, stitching, plackets and
wear follow the cut of the cloth. Fine thread detail comes from small tiling maps shared by the whole cast
(`weave_details`), which Unity's Lit shader multiplies over the garment maps.

Colours are sRGB hex strings. Distances are metres.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import painted_textures as paint  # noqa: E402

DYE = {"strength": 0.7}  # worn, washed vegetable dyes: how much of a tint's saturation the cloth keeps


def colour(tint):
    """Cloth colour of a tint, washed out towards its own grey."""
    c = paint.colour(tint)
    grey = float(c @ [0.299, 0.587, 0.114])
    return grey + (c - grey) * DYE["strength"]


def skin_tone(tint, keep=0.8):
    """Skin colour of a tint: a little greyer, because the light scattered under the skin adds its own warmth."""
    c = paint.colour(tint)
    grey = float(c @ [0.299, 0.587, 0.114])
    return grey + (c - grey) * keep


def add_relief(path, height, px_per_m, strength=1.0):
    """Lay a second height field (metres) over a finished normal map."""
    n = np.asarray(Image.open(path).convert("RGB"), np.float64) / 127.5 - 1
    up = np.maximum(n[..., 2], 0.05)
    h = height
    if h.shape != up.shape:
        h = np.asarray(Image.fromarray(h.astype(np.float32), "F").resize((up.shape[1], up.shape[0]), Image.BICUBIC), np.float64)
        px_per_m = (px_per_m[0] * up.shape[1] / height.shape[1], px_per_m[1] * up.shape[0] / height.shape[0])
    dx, dy = -n[..., 0] / up + np.gradient(h, axis=1) * px_per_m[0] * strength, -n[..., 1] / up - np.gradient(h, axis=0) * px_per_m[1] * strength
    out = np.dstack([-dx, -dy, np.ones_like(dx)])
    out /= np.linalg.norm(out, axis=2, keepdims=True)
    Image.fromarray(((out * 0.5 + 0.5) * 255).round().astype(np.uint8), "RGB").save(path)


def save_rgb(arr, path):
    Image.fromarray((np.clip(arr, 0, 1) * 255).round().astype(np.uint8), "RGB").save(path)
    return Path(path)


def normal_map(height, px_per_m, path, strength=1.0):
    """height in metres on the pixel grid (row 0 at the top); px_per_m = (x, y)."""
    dx = np.gradient(height, axis=1) * px_per_m[0] * strength
    dy = -np.gradient(height, axis=0) * px_per_m[1] * strength
    n = np.dstack([-dx, -dy, np.ones_like(dx)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    Image.fromarray(((n * 0.5 + 0.5) * 255).round().astype(np.uint8), "RGB").save(path)
    return Path(path)


# --------------------------------------------------------------------------- shared thread detail

def hand_weave(size, threads, rng, uneven):
    """Tileable plain weave of hand-spun yarn: every thread has its own thickness, tone and wander, so no grid shows."""
    h, w = size

    def threads_of(n, cross, along):
        width = np.exp(rng.normal(0, 0.10 + 0.16 * uneven, n))
        edge = np.concatenate([[0], np.cumsum(width)]) / width.sum()
        tone, thick = rng.normal(0, 0.05 + 0.10 * uneven, n), 0.62 + 0.2 * uneven * (rng.random(n) - 0.5)
        wander = (paint.tile_noise((along, cross), (5, max(4, n // 5)), rng, 2) - 0.5) * 0.9 * uneven / n
        p = (np.arange(cross)[None, :] / cross + wander) % 1.0
        k = np.clip(np.searchsorted(edge, p, side="right") - 1, 0, n - 1)
        t = (p - edge[k]) / (edge[k + 1] - edge[k])
        fat = np.clip(thick[k] + 0.35 * uneven * (paint.tile_noise((along, cross), (9, n), rng, 1) - 0.5), 0.3, 1)
        return k, np.sin(np.pi * np.clip(t, 0, 1)) ** (0.55 / fat), 1 + tone[k]

    kx, warp, a = threads_of(threads, w, h)
    ky, weft, b = threads_of(threads, h, w)
    ky, weft, b = ky.T, weft.T, b.T
    over = (kx + ky) % 2
    fibre = 1 + 0.12 * (paint.tile_noise(size, (threads * 2, threads * 2), rng, 1) - 0.5)
    return np.where(over > 0, warp * a * 0.8 + weft * b * 0.2, weft * b * 0.8 + warp * a * 0.2) * fibre


def weave_details(folder):
    """Tiling thread maps: `<kind>_Detail.png` (grey, 0.5 = no change) and `<kind>_Detail_N.png`."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    for kind, threads, slub, seed in (("Handloom", 44, 0.40, 61), ("Fine", 64, 0.25, 62), ("Silk", 72, 0.15, 63)):
        a, n = folder / f"{kind}_Detail.png", folder / f"{kind}_Detail_N.png"
        if not a.is_file() or not n.is_file():
            rng = np.random.default_rng(seed)
            size = (512, 512)
            w = hand_weave(size, threads, rng, slub)
            w = np.clip((w - w.mean()) / (w.std() * 6), -0.5, 0.5)
            save_rgb(np.repeat((0.5 + w * (0.50 if kind != "Silk" else 0.24))[..., None], 3, 2), a)
            normal_map(w * 0.00042, (512 / 0.05, 512 / 0.05), n, 1.0 if kind != "Silk" else 0.55)
        out[kind] = (a, n)
    return out


# --------------------------------------------------------------------------- motifs (tileable masks, 0..1)

def _canvas(w, h):
    img = Image.new("L", (w, h), 0)
    return img, ImageDraw.Draw(img)


def petal(draw, cx, cy, ang, length, width, fill):
    c, s = math.cos(ang), math.sin(ang)
    pts = []
    for t in np.linspace(0, 1, 12):
        pts.append((t * length, math.sin(math.pi * t ** 0.8) * width))
    for t in np.linspace(1, 0, 12):
        pts.append((t * length, -math.sin(math.pi * t ** 0.8) * width))
    draw.polygon([(cx + c * x - s * y, cy + s * x + c * y) for x, y in pts], fill=fill)


def flower(draw, cx, cy, r, petals=8, fill=255, core=90):
    for k in range(petals):
        petal(draw, cx, cy, k / petals * 2 * math.pi, r, r * 0.26, fill)
    draw.ellipse([cx - r * 0.26, cy - r * 0.26, cx + r * 0.26, cy + r * 0.26], fill=core)
    draw.ellipse([cx - r * 0.13, cy - r * 0.13, cx + r * 0.13, cy + r * 0.13], fill=fill)


def vine_tile(w=512, h=768):
    """Flowering vine: large blossoms on a meandering stem, with leaves and buds."""
    img, d = _canvas(w, h * 3)
    for off in (0, h, 2 * h):
        stem = [(w / 2 + w * 0.2 * math.sin(t / h * 2 * math.pi), off + t) for t in range(0, h + 1, 6)]
        d.line(stem, fill=235, width=int(w * 0.017))
        for k, t in enumerate((0.25, 0.75)):
            sx = w / 2 + w * 0.2 * math.sin(t * 2 * math.pi)
            fx = w * (0.30 if k == 0 else 0.70)
            flower(d, fx, off + h * t, w * 0.19, 8)
            d.line([(sx, off + h * t), (fx, off + h * t)], fill=235, width=int(w * 0.012))
        for t in np.arange(0.04, 1.0, 0.115):
            sx = w / 2 + w * 0.2 * math.sin(t * 2 * math.pi)
            for sgn in (-1, 1):
                petal(d, sx, off + h * t, math.pi / 2 - sgn * 1.05, w * 0.135, w * 0.033, 220)
        for t, x in ((0.5, 0.2), (0.0, 0.8), (1.0, 0.8), (0.5, 0.83), (0.02, 0.16)):
            flower(d, w * x, off + h * t, w * 0.07, 6)
    return np.asarray(img.crop((0, h, w, 2 * h)), np.float64) / 255


def geo_border(w=256, h=256):
    """Woven border: beaded rails and linked lozenges with a small flower in each."""
    img, d = _canvas(w, h)
    for x in (0.05, 0.95):
        d.rectangle([w * (x - 0.025), 0, w * (x + 0.025), h], fill=255)
    for x in (0.13, 0.87):
        for k in range(8):
            y = (k + 0.5) / 8 * h
            d.ellipse([w * x - w * 0.025, y - w * 0.03, w * x + w * 0.025, y + w * 0.03], fill=255)
    for off in (-h, 0, h):
        d.line([(w * 0.5, off), (w * 0.79, off + h / 2), (w * 0.5, off + h), (w * 0.21, off + h / 2), (w * 0.5, off)], fill=255, width=9)
        flower(d, w * 0.5, off + h / 2, w * 0.15, 8)
    for x in (0.22, 0.78):
        for y in (0, h):
            flower(d, w * x, y, w * 0.085, 6)
    return np.asarray(img, np.float64) / 255


def buti_tile(w=256, h=256, petals=6, r=0.12):
    img, d = _canvas(w, h)
    for cx, cy in ((0.25, 0.25), (0.75, 0.75)):
        flower(d, w * cx, h * cy, w * r, petals)
        petal(d, w * cx, h * (cy + r * 0.9), math.pi / 2, h * 0.1, w * 0.02, 230)
    return np.asarray(img, np.float64) / 255


def phool_tile(w=256, h=256):
    """Block-printed flower of four round petals, set in alternate rows."""
    img, d = _canvas(w, h)
    for cx, cy in ((0.25, 0.25), (0.75, 0.75)):
        x, y, r = w * cx, h * cy, w * 0.058
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            d.ellipse([x + dx * r * 1.15 - r, y + dy * r * 1.15 - r, x + dx * r * 1.15 + r, y + dy * r * 1.15 + r], fill=255)
        d.ellipse([x - r * 0.55, y - r * 0.55, x + r * 0.55, y + r * 0.55], fill=70)
    return np.asarray(img, np.float64) / 255


def dots_tile(w=256, h=256, n=4, r=0.045):
    img, d = _canvas(w, h)
    for i in range(n):
        for j in range(n):
            cx, cy = (i + 0.5) / n * w, (j + 0.5) / n * h
            d.ellipse([cx - w * r, cy - h * r, cx + w * r, cy + h * r], outline=255, width=max(2, int(w * r * 0.5)))
    return np.asarray(img, np.float64) / 255


def temple_border(w=256, h=128):
    img, d = _canvas(w, h)
    d.rectangle([0, 0, w * 0.45, h], fill=255)
    d.polygon([(w * 0.45, 0), (w * 0.95, h / 2), (w * 0.45, h)], fill=255)
    return np.asarray(img, np.float64) / 255


MOTIFS = {"vine": (vine_tile, (0.15, 0.225)), "geo": (geo_border, (0.05, 0.05)), "buti": (buti_tile, (0.085, 0.085)), "phool": (phool_tile, (0.10, 0.10)),
          "dots": (dots_tile, (0.05, 0.05)), "temple": (temple_border, (0.04, 0.02))}
_cache = {}


def sample(kind, x, y, scale=1.0, span=None):
    """Motif mask at metric coordinates. span=(w, h) sets the size of one repeat."""
    if kind not in _cache:
        _cache[kind] = MOTIFS[kind][0]()
    tile = _cache[kind]
    w, h = span or tuple(np.array(MOTIFS[kind][1]) * scale)
    th, tw = tile.shape
    i = np.floor((y / h) % 1.0 * th).astype(int) % th
    j = np.floor((x / w) % 1.0 * tw).astype(int) % tw
    return tile[i, j]


# --------------------------------------------------------------------------- canvas

CONTRAST = {}  # albedo file -> how strongly its threads show, see `Cloth.threads`
SWATCHES = {}  # base tint -> (picture, (x0, y0, x1, y1), metres per pixel): cloth taken from the reference picture


def swatch_contrast(spec):
    """How strongly single threads show in a pictured cloth, 0..1: coarse grey handloom near 1, fine white cotton near 0.2."""
    path, box, _pitch = spec
    g = np.asarray(Image.open(path).convert("L").crop(box[:4]), np.float64)
    im = Image.fromarray(g.astype(np.float32), "F")
    low = np.asarray(im.resize((max(2, im.width // 6), max(2, im.height // 6)), Image.BOX).resize(im.size, Image.BICUBIC), np.float64)
    d = np.abs(g - low) / (low + 45)  # picture noise in dark cloth is not thread
    return float(np.clip(np.median(d) * 1.48 / 0.055, 0.18, 1.0))


def swatch_colour(spec, x, z, seed=5):
    """Painted colour of a pictured cloth over a metric grid: its own dye and thread, without the studio shade.
    Folds and shadows of the picture are taken out, and the piece is laid in overlapping shifted patches, so
    neither shows up again as a repeating pattern."""
    path, box, pitch = spec
    img = np.asarray(Image.open(path).convert("RGB").crop(box[:4]), np.float64) / 255
    flat = img.mean(axis=2)
    dye = np.median(img.reshape(-1, 3), axis=0) * (box[4] if len(box) > 4 else 0.95)  # the studio light is a little stronger than the picture's
    h, w = flat.shape
    r = max(3, int(0.0013 / pitch))  # finer than any crease of the picture
    grain = np.zeros_like(img)
    for c in range(3):
        im = Image.fromarray(img[..., c].astype(np.float32), "F")
        low = np.asarray(im.resize((max(2, w // r), max(2, h // r)), Image.BOX).resize((w, h), Image.BICUBIC), np.float64)
        grain[..., c] = (img[..., c] - low) / np.maximum(low, 0.06)
    limit = 2.3 * np.median(np.abs(grain)) + 1e-4  # threads, not the creases between folds
    grain = limit * np.tanh(grain / limit)
    rng = np.random.default_rng(seed)
    x, z = np.asarray(x) / pitch, -np.asarray(z) / pitch
    cell = 0.62 * min(h, w)

    def layer(shift):
        i, j = np.floor(x / cell + shift).astype(int), np.floor(z / cell + shift).astype(int)
        table = rng.random((64, 64, 2))
        t = table[i % 64, j % 64]
        u, v = (x / cell + shift - i) * cell + t[..., 0] * (w - cell - 1), (z / cell + shift - j) * cell + t[..., 1] * (h - cell - 1)
        edge = np.minimum(np.minimum(x / cell + shift - i, 1 - (x / cell + shift - i)), np.minimum(z / cell + shift - j, 1 - (z / cell + shift - j)))
        return grain[np.clip(v.astype(int), 0, h - 1), np.clip(u.astype(int), 0, w - 1)], edge

    a, ea = layer(0.0)
    b, eb = layer(0.5)
    k = np.clip(0.5 + (ea - eb) * 4, 0, 1)[..., None]
    k = k * k * (3 - 2 * k)
    mix = (a * k + b * (1 - k)) / np.sqrt(k * k + (1 - k) ** 2)
    return np.clip(dye * (1 + 0.25 * mix), 0, 1)  # the threads themselves come from the weave detail


class Cloth:
    """Albedo and height layers over a metric grid. x, z: metres per pixel centre; row 0 is the top."""

    def __init__(self, x, z, px, base, seed=1, slub=0.5, mottling=0.16, fade=0.14, creased=1.0):
        self.creased = creased  # linen creases more than cotton
        self.x, self.z, self.px = x, z, px
        rng = np.random.default_rng(seed)
        self.rng = rng
        shape = x.shape
        broad = paint.tile_noise(shape, (3, 3), rng, 5) - 0.5
        self.contrast = swatch_contrast(SWATCHES[base]) if base in SWATCHES else 0.6
        warp, weft = self.threads()
        value = 1 + mottling * 1.6 * broad + min(slub, 2.5) * self.contrast * (0.036 * warp + 0.030 * weft)
        if base in SWATCHES:
            self.rgb = swatch_colour(SWATCHES[base], x, z) * (1 + mottling * 0.7 * broad + min(slub, 2.5) * self.contrast * (0.036 * warp + 0.030 * weft))[..., None]
            fade = fade * 0.15
        else:
            self.rgb = colour(base)[None, None, :] * value[..., None]
        worn = np.clip((paint.tile_noise(shape, (5, 5), rng, 4) - 0.6) * 3, 0, 1)[..., None] * fade
        self.rgb = self.rgb * (1 - worn) + (self.rgb * 1.45 + 0.035) * worn
        self.h = 0.00010 * (warp + weft)

    def threads(self):
        """Thicker and thinner stretches of single hand-spun threads, a hand long: (warp, weft), about -1..1 each."""
        shape, rng = self.x.shape, self.rng
        wide, tall = float(np.ptp(self.x)), float(np.ptp(self.z))

        def lay(cross, along, n_cross, n_along):
            out = np.zeros((n_along, n_cross))
            for width, length, amount in ((0.0018, 0.060, 0.65), (0.0036, 0.11, 0.35)):
                cells = (max(2, int(along / length)), max(4, min(int(cross / width), n_cross // 2)))
                n = paint.tile_noise((n_along, n_cross), cells, rng, 1) - 0.5
                out += amount * np.sign(n) * np.abs(2 * n) ** 1.4
            return out

        return lay(wide, tall, shape[1], shape[0]), lay(tall, wide, shape[0], shape[1]).T

    def crumple(self, amount=1.0):
        """Creases of worn handloom, finer than the simulated folds: thin crossing ridges in the height, a touch of light and shade in the colour."""
        amount = amount * self.creased
        shape = self.x.shape
        wide, tall = float(np.ptp(self.x)), float(np.ptp(self.z))
        rng = np.random.default_rng(97)

        def field(across, down, octaves=1):
            cells = (max(2, int(round(tall / down))), max(2, int(round(wide / across))))
            if max(cells[0] * 3 > shape[0], cells[1] * 3 > shape[1]):
                return np.zeros(shape)
            return paint.tile_noise(shape, cells, rng, octaves) - 0.5

        soft = 0.75 * field(0.085, 0.26, 2) + 0.45 * field(0.17, 0.075, 2)  # drag folds along the cloth, slack ones across
        lines = self.creases(rng, wide, tall)
        crinkle = field(0.016, 0.020, 2)
        self.h = self.h + amount * (0.0075 * soft + 0.0010 * lines + 0.0006 * crinkle)
        light = 0.17 * soft + 0.045 * (lines - lines.mean()) + 0.04 * crinkle
        self.rgb = self.rgb * np.clip(1 + amount * light, 0.72, 1.16)[..., None]
        return self

    def wraps(self, count, seed=7, deep=1.0):
        """Folds of a cloth pulled round the body: long, nearly level, thinning out and running into each other."""
        rng = np.random.default_rng(seed)
        left, wide, low, tall = float(self.x.min()), float(np.ptp(self.x)), float(self.z.min()), float(np.ptp(self.z))
        out = np.zeros(self.x.shape)
        for k in range(count):
            half, thick = rng.uniform(0.05, 0.17), rng.uniform(0.0016, 0.0050)
            at, z0 = left + rng.uniform(0, wide), low + tall * (((k * 0.618) % 1) * 0.92 + 0.04)
            run = (self.x - at + wide / 2) % wide - wide / 2
            fade = np.clip(1 - (run / half) ** 2, 0, 1) ** 0.8
            t = self.z - z0 - rng.normal(0, 0.10) * run - rng.normal(0, 0.45) * run * run
            w = thick * (0.45 + 0.55 * fade)
            out += rng.uniform(0.4, 1) * fade * np.where(t > 0, np.exp(-(t / (2.2 * w)) ** 2), np.exp(-(t / (0.6 * w)) ** 2))  # soft above, sharp lip below
            out -= 0.7 * fade * np.exp(-((t + 1.3 * w) / (0.7 * w)) ** 2)
        out = np.clip(out, -1.2, 1.6)
        self.h = self.h + deep * 0.0016 * out
        self.rgb = self.rgb * np.clip(1 + deep * np.where(out < 0, 0.38, 0.05) * out, 0.5, 1.1)[..., None]
        return self

    def creases(self, rng, wide, tall):
        """Short soft creases, nearly straight and fading out at both ends, laid mostly aslant: 0 flat, 1 on a ridge, below 0 beside it."""
        shape = self.x.shape
        out = np.zeros(shape)
        px, pz = shape[1] / max(wide, 1e-6), shape[0] / max(tall, 1e-6)
        for _ in range(int(min(900, 150 * wide * tall))):
            half, thick = rng.uniform(0.018, 0.065), rng.uniform(0.0022, 0.0060)
            turn, bend, size = rng.normal(0.55, 0.45) * rng.choice([-1, 1]), rng.normal(0, 2.2), rng.uniform(0.35, 1.0)
            ci, cj = rng.uniform(0, shape[0]), rng.uniform(0, shape[1])
            ri, rj = int((half + 0.02) * pz) + 1, int((half + 0.02) * px) + 1
            i0, i1, j0, j1 = max(0, int(ci) - ri), min(shape[0], int(ci) + ri), max(0, int(cj) - rj), min(shape[1], int(cj) + rj)
            if i1 - i0 < 3 or j1 - j0 < 3:
                continue
            u, v = (np.arange(j0, j1) - cj)[None, :] / px, (np.arange(i0, i1) - ci)[:, None] / pz
            run, off = u * np.cos(turn) + v * np.sin(turn), -u * np.sin(turn) + v * np.cos(turn)
            t = off - bend * (run * run - half * half * 0.3)
            fade = np.clip(1 - (run / half) ** 2, 0, 1) ** 1.5
            w = thick * (0.55 + 0.45 * fade)
            out[i0:i1, j0:j1] += size * fade * (np.exp(-(t / w) ** 2) - 0.45 * np.exp(-((t - 1.9 * w) / (1.6 * w)) ** 2))
        return np.clip(out, -0.8, 1.3)

    def blend(self, mask, tint, opacity=1.0, raise_=0.0, texture=0.25):
        m = np.clip(mask, 0, 1)
        lum = self.rgb.mean(axis=2) / max(float(self.rgb.mean()), 1e-6)
        ink = colour(tint)[None, None, :] * (1 - texture + texture * lum)[..., None]
        a = (m * opacity)[..., None]
        self.rgb = self.rgb * (1 - a) + ink * a
        self.h = self.h + raise_ * m
        return self

    def shade(self, mask, amount):
        self.rgb = self.rgb * (1 - np.clip(mask, 0, 1) * amount)[..., None]
        return self

    def motif(self, kind, tint, mask=1.0, scale=1.0, span=None, raise_=0.0003, x=None, y=None, opacity=0.92):
        m = sample(kind, self.x if x is None else x, self.z if y is None else y, scale, span)
        return self.blend(m * mask, tint, opacity, raise_, 0.3)

    def stitches(self, dist, along, at, tint, pitch=0.0085, width=0.0016, duty=0.62, mask=1.0):
        """Running stitch at distance `at` from an edge."""
        line = np.clip(1.4 - np.abs(dist - at) / (width * 0.5), 0, 1)
        dash = np.clip((duty / 2 - np.abs((along / pitch) % 1.0 - 0.5)) * 12, 0, 1)
        self.blend(line * dash * mask, tint, 0.45, 0.0004, 0.2)  # thread of nearly the cloth's own colour
        self.h -= 0.00035 * np.clip(1 - np.abs(dist - at) / (width * 2.2), 0, 1) * mask  # the thread pulls the cloth in
        return self

    def stain(self, tint, amount=0.3, threshold=0.58, mask=1.0, cells=(4, 4)):
        blot = paint.tile_noise(self.x.shape, cells, self.rng, 5)
        return self.blend(np.clip((blot - threshold) * 3, 0, 1) * mask, tint, amount, 0, 0.6)


def polyline_field(x, z, poly):
    """Distance to a polyline and the arc length of the nearest point (computed at half resolution)."""
    xs, zs = x[::2, ::2], z[::2, ::2]
    p = np.stack([xs.ravel(), zs.ravel()], 1)
    best = np.full(len(p), 1e9)
    along = np.zeros(len(p))
    run = 0.0
    for a, b in zip(poly[:-1], poly[1:]):
        d = b - a
        ln = float(np.hypot(*d))
        if ln < 1e-7:
            continue
        t = np.clip(((p - a) @ d) / (ln * ln), 0, 1)
        q = np.hypot(p[:, 0] - a[0] - t * d[0], p[:, 1] - a[1] - t * d[1])
        m = q < best
        best[m] = q[m]
        along[m] = run + t[m] * ln
        run += ln

    def full(v, nearest=False):
        img = Image.fromarray(v.reshape(xs.shape).astype(np.float32), "F")
        return np.asarray(img.resize((x.shape[1], x.shape[0]), Image.NEAREST if nearest else Image.BILINEAR), np.float64)

    return full(best), full(along)


class Panels:
    """Front and back canvases of a sewn garment (kurta, trousers), with fields measured from its seams."""

    def __init__(self, garment, base, size=2048, **kw):
        self.g = garment
        self.size = size
        lo, span = garment.frame["lo"], garment.frame["size"]
        half = size // 2
        u = (np.arange(size) + 0.5) / size
        self.parts = {}
        for name, v0 in (("front", 0.01), ("back", 0.51)):
            # v grows upwards: the front occupies the lower half of the image.
            v = v0 - 0.01 + (np.arange(half)[::-1] + 0.5) / size
            xx = (u - 0.01) / 0.98 * span[0] + lo[0]
            zz = (v - v0) / 0.48 * span[1] + lo[1]
            x, z = np.meshgrid(xx, zz)
            px = (size * 0.98 / span[0], size * 0.48 / span[1])
            self.parts[name] = Cloth(x, z, px, base, seed=kw.pop("seed", 1) + (7 if name == "back" else 0) if "seed" in kw else (1 if name == "front" else 8),
                                     **{k: v2 for k, v2 in kw.items() if k != "seed"})
        self._fields = {}

    def field(self, part, label):
        """(distance, arc length) to a seam or edge, mirrored onto both sides."""
        key = (part, label)
        if key not in self._fields:
            poly = self.g.outlines[part].get(label)
            c = self.parts[part]
            if poly is None:
                self._fields[key] = (np.full(c.x.shape, 9.0), np.zeros(c.x.shape))
            else:
                self._fields[key] = polyline_field(np.abs(c.x), c.z, np.asarray(poly))
        return self._fields[key]

    def edge(self, label, width, tint=None, stitch=None, at=None, motif=None, motif_tint=None, parts=("front", "back"), raise_=0.0006, mask=None,
             span=None, thread=0.0016, pitch=0.0085):
        """Border along an edge: a band of colour, a motif in it and running stitches at the given distances."""
        for part in parts:
            c = self.parts[part]
            d, s = self.field(part, label)
            m = np.clip((width - d) * c.px[0] * 0.7, 0, 1) if width else np.ones_like(d)
            if mask is not None:
                m = m * mask(c)
            if tint:
                c.blend(m, tint, 1.0, raise_)
                c.shade(np.clip(1 - np.abs(d - width - 0.002) / 0.003, 0, 1) * (1 if mask is None else mask(c)), 0.22)
            if motif:
                c.motif(motif, motif_tint, m, x=d / max(width, 1e-6) * 0.05, y=s, span=span or (0.05, 0.05))
            for k in at or ():
                c.stitches(d, s, k, stitch, pitch=pitch, width=thread, mask=1.0 if mask is None else mask(c))
        return self

    def line(self, poly, width, tint=None, stitch=None, part="front", raise_=0.0007, mirror=False, sides=True):
        """Applied strip along any polyline on one panel (wrap edge, placket, patch)."""
        c = self.parts[part]
        d, s = polyline_field(np.abs(c.x) if mirror else c.x, c.z, np.asarray(poly, np.float64))
        half = width / 2
        if tint:
            c.blend(np.clip((half - d) * c.px[0] * 0.7, 0, 1), tint, 1.0, raise_)
            c.shade(np.clip(1 - np.abs(d - half - 0.0018) / 0.003, 0, 1), 0.3)
        if stitch and sides:
            c.stitches(d, s, half - 0.0035, stitch)
        elif stitch:
            c.stitches(d, s, 0.0, stitch)
        return self

    def each(self, fn):
        for name, c in self.parts.items():
            fn(name, c)
        return self

    def hem_dust(self, tint="#7a6248", height=0.12, amount=0.4):
        for part in ("front", "back"):
            c = self.parts[part]
            d, _ = self.field(part, "hem")
            c.blend(np.clip(1 - d / height, 0, 1) ** 1.6 * (0.5 + paint.tile_noise(c.x.shape, (9, 9), c.rng, 4)), tint, amount, 0, 0.7)
        return self

    def image(self):
        return np.vstack([self.parts["back"].rgb, self.parts["front"].rgb])

    def save(self, stem, folder, cavity=None, strength=1.0, crumple=1.0):
        for c in self.parts.values():
            c.crumple(crumple)
        rgb = self.image()
        if cavity is not None:
            rgb = rgb * cavity_image(self.g.obj, rgb.shape[:2], cavity)[..., None]
        deep = 0.0
        if self.g.folds:
            deep, light = fold_layers(self.g, rgb.shape[:2])
            rgb = rgb * light[..., None]
        folder = Path(folder)
        a = save_rgb(rgb, folder / f"{stem}.png")
        CONTRAST[a.name] = round(0.25 + 0.75 * self.parts["front"].contrast, 3)
        h = np.vstack([self.parts["back"].h, self.parts["front"].h]) + deep
        n = normal_map(h, self.parts["front"].px, folder / f"{stem}_N.png", strength)
        return a, n


class Sheet(Cloth):
    """Canvas for a rectangle of cloth (skirt, strip, sash, turban): x across, z along, both from 0."""

    def __init__(self, size_m, base, size=(1024, 1024), **kw):
        w, h = size
        self.size_m = size_m
        x, z = np.meshgrid((np.arange(w) + 0.5) / w * size_m[0], (np.arange(h)[::-1] + 0.5) / h * size_m[1])
        super().__init__(x, z, (w / size_m[0], h / size_m[1]), base, **kw)

    def edges(self, width, tint=None, motif=None, motif_tint=None, sides="lr", stitch=None, at=(), span=None, offset=0.0):
        """Borders: l/r along the length, b/t across the ends."""
        for s in sides:
            d = {"l": self.x, "r": self.size_m[0] - self.x, "b": self.z, "t": self.size_m[1] - self.z}[s] - offset
            along = self.z if s in "lr" else self.x
            m = np.clip((width - d) * self.px[0 if s in "lr" else 1], 0, 1) * np.clip(d * self.px[0] + 0.5, 0, 1)
            if tint:
                self.blend(m, tint, 1.0, 0.0003)
            if motif:
                self.motif(motif, motif_tint, m, x=d / width * 0.05, y=along, span=span or (0.05, 0.05))
            for k in at:
                self.stitches(d, along, k, stitch)
        return self

    def save(self, stem, folder, obj=None, cavity=None, strength=1.0, height=None, shade=None, crumple=0.8, garment=None):
        if obj is not None:  # cloth of a garment, not leather, metal or a trimming
            self.crumple(crumple)
        rgb = self.rgb
        if cavity is not None and obj is not None:
            rgb = rgb * cavity_image(obj, rgb.shape[:2], cavity)[..., None]
        if garment is not None and garment.folds:
            deep, light = fold_layers(garment, rgb.shape[:2])
            rgb = rgb * light[..., None]
            height = deep if height is None else height + deep
        if shade is not None:
            img = Image.fromarray((np.clip(shade, 0, 1) * 255).astype(np.uint8)).resize((rgb.shape[1], rgb.shape[0]), Image.BILINEAR)
            rgb = rgb * (1 - 0.55 * np.asarray(img, np.float64) / 255)[..., None]
        folder = Path(folder)
        a = save_rgb(rgb, folder / f"{stem}.png")
        CONTRAST[a.name] = round(0.25 + 0.75 * self.contrast, 3)
        n = normal_map(self.h if height is None else self.h + height, self.px, folder / f"{stem}_N.png", strength)
        return a, n


# --------------------------------------------------------------------------- fold shading

def cavity_values(obj, rounds=3, gain=1.0):
    """Per-vertex light factor: folds' valleys below 1, crests slightly above."""
    import cast_garments as gar  # pylint: disable=import-outside-toplevel
    mesh = obj.data
    n = len(mesh.vertices)
    co = np.empty(n * 3)
    mesh.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    nrm = np.empty(n * 3, np.float32)
    mesh.vertices.foreach_get("normal", nrm)
    nrm = nrm.reshape(-1, 3).astype(np.float64)
    edges = gar.mesh_edges([list(p.vertices) for p in mesh.polygons])
    deg = np.maximum(np.bincount(edges.ravel(), minlength=n), 1)[:, None]
    smooth = co.copy()
    total = np.zeros(n)
    for _ in range(rounds):
        for _ in range(3):
            acc = np.zeros_like(smooth)
            np.add.at(acc, edges[:, 0], smooth[edges[:, 1]])
            np.add.at(acc, edges[:, 1], smooth[edges[:, 0]])
            smooth = 0.4 * smooth + 0.6 * acc / deg
        total += ((co - smooth) * nrm).sum(1)
    depth = np.clip(total / rounds / 0.006, -1, 1)
    for _ in range(2):  # a single pinched point is no fold: it must not turn into a dark spot
        acc = np.zeros(n)
        np.add.at(acc, edges[:, 0], depth[edges[:, 1]])
        np.add.at(acc, edges[:, 1], depth[edges[:, 0]])
        depth = np.maximum(depth, acc / deg[:, 0] - 0.12)
    return np.where(depth < 0, 1 + 0.34 * gain * depth, 1 + 0.08 * gain * depth)


def uv_field(obj, shape, values):
    """Smooth per-vertex values over the picture, blended inside each face and carried a little past the edges."""
    h, w = shape
    mesh, uv = obj.data, obj.data.uv_layers.active.data
    out, seen = np.zeros(shape), np.zeros(shape, bool)
    mesh.calc_loop_triangles()
    for t in mesh.loop_triangles:
        q = np.array([uv[i].uv[:] for i in t.loops]) * [w, -h] + [0, h]
        if np.ptp(q[:, 0]) > w * 0.5:
            continue
        val = [values[i] for i in t.vertices]
        x0, y0 = np.maximum(np.floor(q.min(0)).astype(int) - 1, 0)
        x1, y1 = np.minimum(np.ceil(q.max(0)).astype(int) + 2, [w, h])
        (ax, ay), (bx, by), (cx, cy) = q
        area = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
        if abs(area) < 1e-9 or x1 <= x0 or y1 <= y0:
            continue
        x, y = np.arange(x0, x1)[None, :] + 0.5, np.arange(y0, y1)[:, None] + 0.5
        k1 = ((x - ax) * (cy - ay) - (cx - ax) * (y - ay)) / area
        k2 = ((bx - ax) * (y - ay) - (x - ax) * (by - ay)) / area
        m = (k1 > -0.05) & (k2 > -0.05) & (k1 + k2 < 1.05)
        out[y0:y1, x0:x1][m] = (val[0] + k1 * (val[1] - val[0]) + k2 * (val[2] - val[0]))[m]
        seen[y0:y1, x0:x1] |= m
    for _ in range(5):
        for ax in (0, 1):
            for k in (1, -1):
                near = np.roll(seen, k, ax) & ~seen
                out[near] = np.roll(out, k, ax)[near]
                seen |= near
    return out


def fold_layers(g, shape):
    """Hanging folds of a garment drawn per pixel: (height in metres, light factor)."""
    import cast_cloth as cloth  # pylint: disable=import-outside-toplevel
    line, much, pitch, seed, depth = g.folds
    small = (shape[0] // 2, shape[1] // 2)

    def full(v):
        im = Image.fromarray(uv_field(g.obj, small, v).astype(np.float32), "F")
        return np.asarray(im.resize((shape[1], shape[0]), Image.BICUBIC), np.float64)

    ridge, size, shady = cloth.swag_folds(full(line), pitch, seed)
    size = Image.fromarray((size * full(much)).astype(np.float32), "F")  # neighbouring folds differ in depth: ease from one to the next
    size = np.asarray(size.resize((shape[1] // 8, shape[0] // 8), Image.BOX).resize((shape[1], shape[0]), Image.BICUBIC), np.float64)
    size = np.clip(size, 0, 1.2)
    return depth * 0.42 * ridge * size, 1 + size * (0.10 * np.clip(ridge / 0.6, 0, 1) - 0.34 * shady)


def cavity_image(obj, shape, values):
    """Rasterise per-vertex values through the garment's uvs, softened."""
    h, w = shape
    scale = 0.5
    size = (int(w * scale), int(h * scale))
    img = Image.new("L", size, 212)
    draw = ImageDraw.Draw(img)
    uv = obj.data.uv_layers.active.data
    for p in obj.data.polygons:
        pts = [(uv[i].uv[0] * size[0], (1 - uv[i].uv[1]) * size[1]) for i in p.loop_indices]
        if max(a[0] for a in pts) - min(a[0] for a in pts) > size[0] * 0.5:
            continue
        val = float(np.mean([values[i] for i in p.vertices]))
        draw.polygon(pts, fill=int(np.clip(val * 212, 0, 255)))
    img = img.filter(ImageFilter.GaussianBlur(max(2.0, size[0] / 420))).resize((w, h), Image.BILINEAR)
    return np.asarray(img, np.float64) / 212


# --------------------------------------------------------------------------- skin

def blend_skins(sources, weights, tone, dst, normal_dst, blush=0.05, strength=1.0, mottling=0.05, seed=5):
    """Indian skin from MakeHuman's scans: mix the maps, then move the average to `tone` (sRGB hex) while keeping
    the pores, lips, creases and warm/cool zones. Also writes a pore and crease normal map."""
    mix = None
    for path, w in zip(sources, weights):
        arr = np.asarray(Image.open(path).convert("RGB").resize((2048, 2048), Image.LANCZOS), np.float64) / 255
        mix = arr * w if mix is None else mix + arr * w
    mix /= sum(weights)
    lin = mix ** 2.2
    ref = np.median(lin[300:1700:7, 300:1700:7].reshape(-1, 3), axis=0)
    ratio = lin / ref[None, None, :]
    lum = ratio.mean(axis=2, keepdims=True)
    ratio = lum ** (0.92 * min(max(strength, 1.0), 2.0) ** 0.45) * (ratio / np.maximum(lum, 1e-4)) ** 0.85
    out = (skin_tone(tone) ** 2.2)[None, None, :] * ratio
    rng = np.random.default_rng(seed)
    n = paint.tile_noise((2048, 2048), (24, 24), rng, 5) - 0.5
    out *= 1 + mottling * 2 * n[..., None] * np.array([0.7, 1.0, 1.15])
    out = np.clip(out, 0, 1) ** (1 / 2.2)
    save_rgb(out, dst)
    grey = Image.fromarray((np.clip(lum[..., 0] / 2, 0, 1) * 255).astype(np.uint8))
    fine = np.asarray(grey, np.float64) / 255 - np.asarray(grey.filter(ImageFilter.GaussianBlur(5)), np.float64) / 255
    pores = paint.tile_noise((2048, 2048), (420, 420), rng, 2) - 0.5
    height = np.clip(fine, -0.12, 0.12) * 0.0022 + pores * 0.00010
    normal_map(height, (2048 / 1.6, 2048 / 1.6), normal_dst, strength)
    return Path(dst)


def resize_iris(rgb, size, pupil=None):
    """Scales the two painted irises about their centres; the white next to them is squeezed, its outer edge stays."""
    side = rgb.shape[0]
    yy, xx = np.mgrid[0:side, 0:side].astype(float)
    dark = rgb.max(axis=2) < 0.22
    out = rgb.copy()
    for half in (yy + xx < side, yy + xx >= side):
        ids = dark & half
        cy, cx = np.median(yy[ids]), np.median(xx[ids])
        ids &= np.hypot(yy - cy, xx - cx) < side * 0.2
        rim = float(np.sqrt(ids.sum() / np.pi))
        r = np.hypot(yy - cy, xx - cx)
        share = pupil or 0.31
        far = rim * 1.95
        src = np.interp(r, [0, rim * size * share, rim * size, far], [0, rim * 0.31, rim, far])
        k = np.where(r < far, src / np.maximum(r, 1e-6), 1.0)
        sy, sx = np.clip(cy + (yy - cy) * k, 0, side - 1.001), np.clip(cx + (xx - cx) * k, 0, side - 1.001)
        y0, x0 = sy.astype(int), sx.astype(int)
        fy, fx = (sy - y0)[..., None], (sx - x0)[..., None]
        near = (rgb[y0, x0] * (1 - fx) + rgb[y0, x0 + 1] * fx) * (1 - fy) + (rgb[y0 + 1, x0] * (1 - fx) + rgb[y0 + 1, x0 + 1] * fx) * fy
        zone = r < far
        out[zone] = near[zone]
    return out


def paint_eye(src, dst, iris_dark=(0.045, 0.023, 0.012), iris_light=(0.24, 0.125, 0.055), sclera=0.90, iris=1.12, pupil=0.34):
    """Brown iris and a natural, slightly warm sclera (the source is too white and glows in shade).
    iris: size against MakeHuman's (a child's fills more of the opening); pupil: share of the iris it takes, 0.31 as supplied."""
    paint.paint_eye(src, dst, iris_dark, iris_light)
    rgba = np.asarray(Image.open(dst).convert("RGBA"), np.float64) / 255
    rgb = rgba[..., :3]
    white = np.clip((rgb.min(axis=2) - 0.45) / 0.2, 0, 1)[..., None]
    rgb = rgb * (1 - white) + rgb * np.array([1.0, 0.93, 0.86]) * sclera * white
    if iris != 1.0 or pupil:
        rgb = resize_iris(rgb, iris, pupil)
    Image.fromarray((np.dstack([rgb, rgba[..., 3]]) * 255).round().astype(np.uint8), "RGBA").save(dst)
    return Path(dst)
