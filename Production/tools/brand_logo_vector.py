"""Rebuild the Naastik emblem as clean vector layers from the supplied raster logo.

Input: Production/Series/Brand/Source/naastik_src_5.png (1254 px, emblem without wordmark).
Output (Production/Series/Brand/):
  naastik_logo_vector.json  layer geometry in emblem units (outer ring radius = 1, +y up)
  naastik_logo_vector.svg   clean vector emblem for print and web
  Layers/*.png              2048 px transparent layer renders for compositing

Layers: outer red ring, thin white ring, red slash bar, white न glyph, red dot.
Rings, bar and dot are fitted to exact primitives; the glyph outline is traced.
Run with Blender's Python (numpy + Pillow):
  <blender python> Production/tools/brand_logo_vector.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
BRAND = ROOT / "Production" / "Series" / "Brand"
SOURCE = BRAND / "Source" / "naastik_src_5.png"
RED = (214, 10, 18)
BAR_RED = (190, 8, 14)
WHITE = (245, 245, 245)


def masks(path):
    rgb = np.asarray(Image.open(path).convert("RGB")).astype(np.int32)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    red = (r > 110) & (g < 75) & (b < 75) & (r > 2 * g)
    white = (r > 190) & (g > 190) & (b > 190)
    return red, white


def trace_largest(mask):
    """Outline of the largest blob along pixel edges, as an ordered (x, y) polygon."""
    m = np.pad(mask.astype(bool), 1)
    edges = {}
    # Top, right, bottom and left boundary edges, oriented clockwise in image space.
    for dy, dx, a, b in ((-1, 0, (0, 0), (1, 0)), (0, 1, (1, 0), (1, 1)),
                         (1, 0, (1, 1), (0, 1)), (0, -1, (0, 1), (0, 0))):
        neighbour = np.roll(np.roll(m, -dy, 0), -dx, 1)
        ys, xs = np.nonzero(m & ~neighbour)
        for y, x in zip(ys.tolist(), xs.tolist()):
            edges[(x + a[0], y + a[1])] = (x + b[0], y + b[1])
    loops = []
    while edges:
        start, current = edges.popitem()
        loop = [start]
        while current != start and current in edges:
            loop.append(current)
            current = edges.pop(current)
        loops.append(loop)
    return np.array(max(loops, key=len), dtype=np.float64) - 1.0


def smooth(points, passes=2):
    for _ in range(passes):
        points = (np.roll(points, 1, 0) + 2 * points + np.roll(points, -1, 0)) / 4
    return points


def rdp(points, tolerance):
    if len(points) < 3:
        return points
    start, end = points[0], points[-1]
    line = end - start
    norm = np.hypot(*line) or 1.0
    distances = np.abs(np.cross(line, points - start)) / norm
    index = int(np.argmax(distances))
    if distances[index] > tolerance:
        left = rdp(points[: index + 1], tolerance)
        right = rdp(points[index:], tolerance)
        return np.vstack([left[:-1], right])
    return np.array([start, end])


def closed_rdp(points, tolerance):
    far = int(np.argmax(np.hypot(*(points - points[0]).T)))
    a = rdp(points[: far + 1], tolerance)
    b = rdp(np.vstack([points[far:], points[:1]]), tolerance)
    return np.vstack([a[:-1], b[:-1]])


def components(mask):
    """Simple 4-connected labelling (pure numpy flood fill)."""
    labels = np.zeros(mask.shape, np.int32)
    current = 0
    h, w = mask.shape
    for y0, x0 in zip(*np.nonzero(mask)):
        if labels[y0, x0]:
            continue
        current += 1
        stack = [(y0, x0)]
        labels[y0, x0] = current
        while stack:
            y, x = stack.pop()
            for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not labels[ny, nx]:
                    labels[ny, nx] = current
                    stack.append((ny, nx))
    return labels, current


def main():
    red, white = masks(SOURCE)
    h, w = red.shape
    ry, rx = np.nonzero(red)
    cx, cy = (rx.min() + rx.max()) / 2.0, (ry.min() + ry.max()) / 2.0
    yy, xx = np.mgrid[:h, :w]
    radius = np.hypot(xx - cx, yy - cy)

    ring_red = red & (radius > 470)
    ring_white = white & (radius > 430) & (radius < 480)
    def ring_fit(mask):
        mean_r = radius[mask].mean()
        thickness = mask.sum() / (2 * math.pi * mean_r)
        return mean_r - thickness / 2, mean_r + thickness / 2
    outer_in, outer_out = ring_fit(ring_red)
    white_in, white_out = ring_fit(ring_white)
    unit = outer_out  # emblem unit

    inner_red = red & (radius < 440)
    labels, count = components(inner_red)
    sizes = [(labels == i).sum() for i in range(1, count + 1)]
    order = np.argsort(sizes)[::-1]
    bar_mask = labels == order[0] + 1
    # Dot: the most circular sizeable component that is not the bar.
    dot_mask = None
    for idx in order[1:]:
        candidate = labels == idx + 1
        if candidate.sum() > 500:
            dot_mask = candidate
            break
    if dot_mask is None:
        raise RuntimeError("Red dot not found")

    dy, dx = np.nonzero(dot_mask)
    dot_c = (dx.mean(), dy.mean())
    dot_r = math.sqrt(dot_mask.sum() / math.pi)

    by, bx = np.nonzero(bar_mask)
    pts = np.stack([bx, by], 1).astype(np.float64)
    centre = pts.mean(0)
    cov = np.cov((pts - centre).T)
    evals, evecs = np.linalg.eigh(cov)
    axis = evecs[:, np.argmax(evals)]
    if axis[0] < 0:
        axis = -axis
    normal = np.array([-axis[1], axis[0]])
    along = (pts - centre) @ axis
    across = (pts - centre) @ normal
    lo, hi = np.percentile(along, [0.2, 99.8])
    wlo, whi = np.percentile(across, [0.5, 99.5])
    bar_centre = centre + axis * (lo + hi) / 2 + normal * (wlo + whi) / 2
    bar_len, bar_w = hi - lo, whi - wlo
    bar_angle = math.degrees(math.atan2(-axis[1], axis[0]))  # y-up angle

    glyph_mask = white & (radius < 425)
    glabels, gcount = components(glyph_mask)
    gsizes = [(glabels == i).sum() for i in range(1, gcount + 1)]
    glyph_mask = glabels == int(np.argmax(gsizes)) + 1
    # Trace at 4x from the anti-aliased luminance for sub-pixel accurate curves.
    ys, xs = np.nonzero(glyph_mask)
    x0, y0, x1, y1 = xs.min() - 4, ys.min() - 4, xs.max() + 5, ys.max() + 5
    lum = np.asarray(Image.open(SOURCE).convert("L"), dtype=np.uint8)[y0:y1, x0:x1].copy()
    lum[~np.pad(glyph_mask, 0)[y0:y1, x0:x1] & (lum > 190)] = 0  # keep only the glyph blob
    big = np.asarray(Image.fromarray(lum).resize(((x1 - x0) * 4, (y1 - y0) * 4), Image.BICUBIC)) > 150
    outline = trace_largest(big) / 4.0 + np.array([x0, y0])
    outline = closed_rdp(smooth(outline, 6), 0.35)

    def to_unit(p):
        p = np.asarray(p, dtype=np.float64)
        return np.stack([(p[..., 0] - cx) / unit, -(p[..., 1] - cy) / unit], -1)

    data = {
        "source": SOURCE.relative_to(ROOT).as_posix(),
        "units": "outer ring radius = 1, origin = emblem centre, +y up",
        "colors": {"red": RED, "bar_red": BAR_RED, "white": WHITE, "background": (6, 6, 8)},
        "outer_ring": {"inner": outer_in / unit, "outer": 1.0},
        "white_ring": {"inner": white_in / unit, "outer": white_out / unit},
        "bar": {"center": to_unit(bar_centre).tolist(), "length": bar_len / unit, "width": bar_w / unit,
                 "angle_deg": bar_angle, "corner": 0.22 * bar_w / unit},
        "dot": {"center": to_unit(dot_c).tolist(), "radius": dot_r / unit},
        "glyph": {"outline": to_unit(outline).round(5).tolist()},
    }
    BRAND.mkdir(parents=True, exist_ok=True)
    (BRAND / "naastik_logo_vector.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    write_svg(data, BRAND / "naastik_logo_vector.svg")
    write_layers(data, BRAND / "Layers", 2048)
    print(f"centre=({cx:.1f},{cy:.1f}) unit={unit:.1f}px ring={outer_in:.1f}-{outer_out:.1f} white={white_in:.1f}-{white_out:.1f}")
    print(f"bar len={bar_len:.1f} w={bar_w:.1f} angle={bar_angle:.2f} dot r={dot_r:.1f} glyph points={len(outline)}")


def bar_polygon(bar, steps=6):
    cxy = np.array(bar["center"])
    a = math.radians(bar["angle_deg"])
    u = np.array([math.cos(a), math.sin(a)])
    v = np.array([-u[1], u[0]])
    hl, hw, rc = bar["length"] / 2, bar["width"] / 2, bar["corner"]
    pts = []
    for sx, sy, start in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        corner = cxy + u * sx * (hl - rc) + v * sy * (hw - rc)
        for i in range(steps + 1):
            t = math.radians(start + 90 * i / steps)
            pts.append(corner + u * math.cos(t) * rc + v * math.sin(t) * rc)
    return np.array(pts)


def write_svg(data, path):
    s = 512
    def p(xy):
        return f"{(xy[0] + 1.05) * s / 2.1:.2f},{(1.05 - xy[1]) * s / 2.1:.2f}"
    def circle_path(r):
        c = s / 2
        rr = r * s / 2.1
        return f"M{c - rr:.2f},{c:.2f}a{rr:.2f},{rr:.2f} 0 1,0 {2 * rr:.2f},0a{rr:.2f},{rr:.2f} 0 1,0 {-2 * rr:.2f},0z"
    red = "#%02x%02x%02x" % tuple(data["colors"]["red"])
    bar_red = "#%02x%02x%02x" % tuple(data["colors"]["bar_red"])
    white = "#%02x%02x%02x" % tuple(data["colors"]["white"])
    o, wr = data["outer_ring"], data["white_ring"]
    glyph = " ".join(p(q) for q in data["glyph"]["outline"])
    bar = " ".join(p(q) for q in bar_polygon(data["bar"]))
    dot = data["dot"]
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {s} {s}" width="{s}" height="{s}">
  <title>Naastik emblem</title>
  <circle cx="{s/2}" cy="{s/2}" r="{s/2}" fill="#060608"/>
  <path fill="{red}" fill-rule="evenodd" d="{circle_path(o['outer'])} {circle_path(o['inner'])}"/>
  <path fill="{white}" fill-rule="evenodd" d="{circle_path(wr['outer'])} {circle_path(wr['inner'])}"/>
  <polygon fill="{bar_red}" points="{bar}"/>
  <polygon fill="{white}" points="{glyph}"/>
  <circle fill="{red}" cx="{p(dot['center']).split(',')[0]}" cy="{p(dot['center']).split(',')[1]}" r="{dot['radius'] * s / 2.1:.2f}"/>
</svg>
'''
    path.write_text(svg, encoding="utf-8")


def write_layers(data, folder, size):
    folder.mkdir(parents=True, exist_ok=True)
    scale = size / 2.1
    def px(xy):
        return ((xy[0] + 1.05) * scale, (1.05 - xy[1]) * scale)
    def ring(name, inner, outer, color):
        im = Image.new("RGBA", (size * 2, size * 2), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        c = size
        d.ellipse([c - outer * scale * 2, c - outer * scale * 2, c + outer * scale * 2, c + outer * scale * 2], fill=color + (255,))
        d.ellipse([c - inner * scale * 2, c - inner * scale * 2, c + inner * scale * 2, c + inner * scale * 2], fill=(0, 0, 0, 0))
        im.resize((size, size), Image.LANCZOS).save(folder / f"{name}.png")
    def poly(name, points, color):
        im = Image.new("RGBA", (size * 2, size * 2), (0, 0, 0, 0))
        ImageDraw.Draw(im).polygon([(x * 2, y * 2) for x, y in map(px, points)], fill=color + (255,))
        im.resize((size, size), Image.LANCZOS).save(folder / f"{name}.png")
    ring("Logo_OuterRing", data["outer_ring"]["inner"], 1.0, tuple(data["colors"]["red"]))
    ring("Logo_WhiteRing", data["white_ring"]["inner"], data["white_ring"]["outer"], tuple(data["colors"]["white"]))
    poly("Logo_Bar", bar_polygon(data["bar"]), tuple(data["colors"]["bar_red"]))
    poly("Logo_Glyph", data["glyph"]["outline"], tuple(data["colors"]["white"]))
    dot = data["dot"]
    circle = [(dot["center"][0] + dot["radius"] * math.cos(t), dot["center"][1] + dot["radius"] * math.sin(t))
              for t in np.linspace(0, 2 * math.pi, 96, endpoint=False)]
    poly("Logo_Dot", circle, tuple(data["colors"]["red"]))


if __name__ == "__main__":
    main()
