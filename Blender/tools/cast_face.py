"""Head shapes solved from the reference portraits.

Each `<Name>_Face.json` lists where the features sit in the portrait (pixels). `solve` finds the camera and the mix of
MakeHuman head targets that put the model's features on those points, then a small smooth warp closes what is left. The
result is one ordinary MakeHuman target, `<Name>_Face.target.gz`, which `cast_build` loads with the recipe's own targets.
Runs in plain Python with numpy; no Blender needed.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import numpy as np

GROUPS = ("head", "forehead", "eyes", "nose", "mouth", "chin", "cheek", "ears", "neck")
SKIP = ("head-age", "head-fat", "mouth-dimples", "eye-corner", "head-trans", "head-angle", "neck-trans", "neck-scale", "neck-back", "measure-neck")
# The last six would tilt the head, sink it into the shoulders or thin the neck: a portrait cannot judge that.

# Feature -> where it lies on the unshaped head: ("front" | "side", pixel x, pixel y) in the picking views, see `pick`.
PICKS = {
    "eye_r_out": ("front", 413, 601), "eye_r_in": ("front", 556, 608), "eye_r_up": ("front", 485, 581), "eye_r_low": ("front", 485, 621),
    "eye_l_in": ("front", 742, 608), "eye_l_out": ("front", 887, 601), "eye_l_up": ("front", 815, 581), "eye_l_low": ("front", 815, 621),
    "nasion": ("front", 650, 575), "nose_tip": ("front", 650, 803), "subnasale": ("front", 650, 868),
    "ala_r": ("front", 552, 806), "ala_l": ("front", 750, 806),
    "mouth_r": ("front", 516, 970), "mouth_l": ("front", 784, 970), "lip_up": ("front", 650, 938), "lip_mid": ("front", 650, 966), "lip_low": ("front", 650, 1040),
    "chin_crease": ("front", 650, 1068), "chin": ("front", 650, 1196),
    "ear_top": ("side", 865, 557), "ear_lobe": ("side", 925, 853), "ear_back": ("side", 790, 668), "ear_front": ("side", 942, 622), "tragus": ("side", 925, 745),
}
MIRROR = {"eye_r_out": "eye_l_out", "eye_r_in": "eye_l_in", "eye_r_up": "eye_l_up", "eye_r_low": "eye_l_low", "ala_r": "ala_l", "mouth_r": "mouth_l"}
WEIGHT = {"lip_up": 0.5, "nasion": 0.6, "chin_crease": 0.5, "ear_back": 0.6, "ear_front": 0.5, "tragus": 0.6, "nose_tip": 0.8}


def pick(world, visible, mid_z, polys):
    """Vertex of every feature on the picking head (0.26 m orthographic views, 1300 px)."""
    used = np.zeros(len(world), bool)
    used[np.unique(polys[visible[np.maximum(polys, 0)].all(axis=1)])] = True
    out = {}
    for name, (view, px, py) in PICKS.items():
        a, z = (px - 650) * 0.0002, mid_z - (py - 650) * 0.0002
        if view == "front":
            d = np.hypot(world[:, 0] - a, world[:, 2] - z)
            depth = world[:, 1]
        else:
            d = np.hypot(-world[:, 1] - a, world[:, 2] - z)
            depth = world[:, 0]
        near = np.flatnonzero(used & (d < 0.006))
        near = near[depth[near] < depth[near].min() + 0.02]  # the surface facing the view
        out[name] = int(near[np.argmin(d[near])])
    return out


def load_targets(folder):
    """{name: (indices, metres)} of the head targets, left and right halves joined, opposites paired."""
    raw = {}
    for group in GROUPS:
        for f in sorted((Path(folder) / group).glob("*.target.gz")):
            name = f.name[:-10]
            if any(s in name for s in SKIP):
                continue
            rows = np.array([[float(v) for v in line.split()] for line in gzip.open(f, "rt") if line.strip() and line[0] != "#"])
            if len(rows):
                raw[name] = (rows[:, 0].astype(int), np.stack([rows[:, 1], -rows[:, 3], rows[:, 2]], 1) * 0.1)
    joined = {}
    for name, (i, d) in raw.items():
        if name.startswith("r-"):
            continue
        parts = [(i, d)]
        if name.startswith("l-") and f"r-{name[2:]}" in raw:
            parts.append(raw[f"r-{name[2:]}"])
        joined[name[2:] if name.startswith("l-") else name] = parts
    opposites = (("incr", "decr"), ("up", "down"), ("in", "out"), ("forward", "backward"), ("convex", "concave"), ("compress", "uncompress"))
    pairs, seen = [], set()
    for name in sorted(joined):
        if name in seen:
            continue
        other = None
        for a, b in opposites:
            for x, y in ((a, b), (b, a)):
                if name.endswith(f"-{x}") and name[: -len(x)] + y in joined:
                    other = name[: -len(x)] + y
        seen |= {name, other}
        pairs.append((name, other))
    return joined, pairs


def dense(parts, n):
    out = np.zeros((n, 3))
    for i, d in parts:
        ok = i < n
        np.add.at(out, i[ok], d[ok])
    return out


def rotation(w):
    a = np.linalg.norm(w)
    if a < 1e-9:
        return np.eye(3)
    k = w / a
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + np.sin(a) * K + (1 - np.cos(a)) * K @ K


FACING = np.array([[1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0]])  # model (x left, -y front, z up) -> camera (x right, y down, z away)


def project(p, cam, centre):
    """Perspective view. cam = [rx, ry, rz, tx, ty, log focal, log distance]; pixels."""
    q = (p - centre) @ FACING.T @ rotation(cam[:3]).T
    dist = np.exp(cam[6])
    f = np.exp(cam[5]) * dist
    return np.stack([q[:, 0] / (q[:, 2] + dist) * f + cam[3], q[:, 1] / (q[:, 2] + dist) * f + cam[4]], 1)


def view_direction(cam):
    """From the head towards the camera, in model space."""
    return -(FACING.T @ rotation(cam[:3]).T @ np.array([0, 0, 1.0]))


def outline_vertices(world, cam, centre, points, allowed, reach=14):
    """For every contour point: the vertex that currently forms the silhouette there. points: (px, py, nx, ny)."""
    uv = project(world[allowed], cam, centre)
    out = []
    for px, py, nx, ny in points:
        t = np.array([-ny, nx])
        rel = uv - [px, py]
        band = np.abs(rel @ t) < reach
        score = np.where(band, rel @ [nx, ny], -1e9)
        out.append(int(allowed[np.argmax(score)]))
    return out


FRONT_VERTS = ("eye_l_out", "eye_l_in", "eye_r_out", "eye_r_in", "chin")


def front_vertices(p, picks, allowed):
    """Eyes and chin, then the widest points of the face at the height of the eyes and of the mouth (left, right)."""
    ids = [picks[k] for k in FRONT_VERTS]
    ear = p[picks["tragus"], 1]
    for z, gap in ((p[ids[:4], 2].mean(), 0.012), (p[[picks["mouth_r"], picks["mouth_l"]], 2].mean(), 0.016)):
        band = allowed[(np.abs(p[allowed, 2] - z) < 0.006) & (p[allowed, 1] < ear - gap)]
        ids += [int(band[np.argmax(p[band, 0])]), int(band[np.argmin(p[band, 0])])]
    return np.array(ids)


def front_gaps(q, front):
    """How far the face seen from the front is from the picture, in metres: between the eyes, across the cheeks, across the jaw.
    front: those three as shares of the distance from the eyes to the chin. q: the points of `front_vertices`."""
    tall = q[:4, 2].mean() - q[4, 2]
    wide = np.array([q[:2, 0].mean() - q[2:4, 0].mean(), q[5, 0] - q[6, 0], q[7, 0] - q[8, 0]])
    return wide - np.asarray(front)[:3] * tall


def solve(world, visible, polys, picks, marks, targets_dir, log=print, rounds=64, prior=0.45, image_scale=1.0, front=None):
    """world: rest coordinates of the full MakeHuman mesh. marks: {"points": {name: [x, y]}, "outline": [[x, y, nx, ny]]}.
    front: widths of the face in the front view, see `front_gaps`; one three-quarter portrait cannot tell a wide head from a deep one.
    Returns (offset per vertex, camera, centre, report)."""
    n = len(world)
    front = front[:3] if front else None
    joined, pairs = load_targets(targets_dir)
    basis = [(dense(joined[a], n), dense(joined[b], n) if b else None) for a, b in pairs]
    names = [k for k in marks["points"] if k in picks and k != "chin"]
    ids = np.array([picks[k] for k in names])
    goal = np.array([marks["points"][k][:2] for k in names], float) * image_scale
    for k in ("eye_r", "eye_l"):  # the lid's edge lies a little under the crease that gets marked
        if f"{k}_up" in names and f"{k}_low" in names:
            up, low = names.index(f"{k}_up"), names.index(f"{k}_low")
            goal[up] += (goal[low] - goal[up]) * 0.14
    wt = np.array([WEIGHT.get(k, 1.0) for k in names])
    rows = [list(r) for r in marks.get("outline", [])]
    if "chin" in marks["points"]:  # the lowest edge of the chin, not one fixed vertex
        rows.append([*marks["points"]["chin"][:2], 0, 1])
    outline = np.array(rows, float).reshape(-1, 4)
    outline[:, :2] *= image_scale
    centre = world[ids].mean(axis=0) + [0, 0.05, 0]
    head = visible & (world[:, 2] > world[picks["chin"], 2] - 0.03)
    allowed = np.flatnonzero(head & (world[:, 1] < world[picks["tragus"], 1] - 0.004))
    # Camera first, from a rough three-quarter guess.
    span = np.ptp(goal[:, 1]) / np.ptp(world[ids][:, 2])
    cam = np.array([0.0, -0.6, 0.0, *goal.mean(axis=0), np.log(span), np.log(1.5)])
    w = np.zeros(len(pairs))

    def shape(w_):
        out = world.copy()
        for k, (a, b) in enumerate(basis):
            if w_[k]:
                out += (a if w_[k] > 0 or b is None else -b) * w_[k]
        return out

    def residuals(p, cam_, oid):
        r = ((project(p[ids], cam_, centre) - goal) * wt[:, None]).ravel()
        if len(oid):
            rel = project(p[oid], cam_, centre) - outline[:, :2]
            r = np.concatenate([r, (rel * outline[:, 2:]).sum(1) * 0.8])
        return r

    pull = span * np.array([2.0, 2.0, 1.6])  # metres of the front view as pixels of the portrait
    fid = np.array([], int)
    size = np.ptp(goal[:, 1]) / 330  # portraits differ in resolution
    unit_px = 5.0 * size
    p = world.copy()
    oid = np.array([], int)
    best = (np.inf, w, cam)
    for it in range(rounds):
        free = it >= 8
        if 4 <= it < rounds - 16 and len(outline):  # the last rounds settle on fixed points
            oid = np.array(outline_vertices(p, cam, centre, outline, allowed, 14 * size))
        r = residuals(p, cam, oid)
        if front and 16 <= it < rounds - 16:
            fid = front_vertices(p, picks, allowed)
        r_front = front_gaps(p[fid], front) * pull if len(fid) else np.zeros(0)
        if it >= rounds - 16:
            cost = ((r / unit_px) ** 2).sum() + ((r_front / unit_px) ** 2).sum() + ((w / prior) ** 2).sum()
            if cost < best[0]:
                best = (cost, w.copy(), cam.copy())
        J = []
        for k in range(7):
            step = np.zeros(7)
            step[k] = (1e-4, 1e-4, 1e-4, 0.1, 0.1, 1e-4, 1e-3)[k]
            J.append(np.concatenate([(residuals(p, cam + step, oid) - r) / step[k], np.zeros(len(r_front))]))
        reg, rr = [1e-3] * 6 + [6.0], [0.0] * 6 + [(cam[6] - np.log(1.5)) * 6.0]
        if free:
            sel = np.concatenate([ids, oid, fid]).astype(int)
            seen_ = len(ids) + len(oid)
            for k, (a, b) in enumerate(basis):
                d = (a if w[k] > 0 or b is None else -b)[sel] if w[k] else ((a - b) / 2 if b is not None else a)[sel]
                h = 0.02
                q = p[sel] + d * h
                r2 = ((project(q[: len(ids)], cam, centre) - goal) * wt[:, None]).ravel()
                if len(oid):
                    r2 = np.concatenate([r2, ((project(q[len(ids):seen_], cam, centre) - outline[:, :2]) * outline[:, 2:]).sum(1) * 0.8])
                j = (r2 - r) / h
                if len(fid):
                    j = np.concatenate([j, (front_gaps(q[seen_:], front) * pull - r_front) / h])
                J.append(j)
            reg += [1 / prior] * len(pairs)
            rr += list(w / prior)
        J = np.array(J).T / unit_px
        A = np.vstack([J, np.diag(reg)])
        b = -np.concatenate([r / unit_px, r_front / unit_px, rr])
        dx = np.linalg.lstsq(A, b, rcond=None)[0]
        cam = cam + np.clip(dx[:7], [-0.2] * 3 + [-80] * 2 + [-0.2] * 2, [0.2] * 3 + [80] * 2 + [0.2] * 2)
        if free:
            w = np.clip(w + np.clip(dx[7:] * (0.6 if it < 30 else 0.35), -0.2, 0.2), -1.3, 1.3)
            for k, (_, b_) in enumerate(basis):
                if b_ is None:
                    w[k] = max(w[k], 0.0)
            p = shape(w)
    if np.isfinite(best[0]):
        w, cam = best[1], best[2]
        p = shape(w)
    before = np.linalg.norm(project(p[ids], cam, centre) - goal, axis=1)
    # What the targets cannot reach: a smooth, mirrored warp in the picture plane.
    face = view_direction(cam)
    for _ in range(3):
        oid = np.array(outline_vertices(p, cam, centre, outline, allowed, 14 * size)) if len(outline) else np.array([], int)
        src = np.concatenate([ids, oid]).astype(int)
        err = goal - project(p[ids], cam, centre)
        if len(oid):
            gap = ((outline[:, :2] - project(p[oid], cam, centre)) * outline[:, 2:]).sum(1)
            err = np.vstack([err, gap[:, None] * outline[:, 2:]])
        scale = 1 / np.exp(cam[5])
        shift = np.column_stack([err * scale, np.zeros(len(err))]) @ rotation(cam[:3]) @ FACING
        shift *= np.minimum(1, 0.009 / np.maximum(np.linalg.norm(shift, axis=1), 1e-9))[:, None]
        at, mv = [p[src]], [shift]
        named = {k: i for i, k in enumerate(names)}
        for i, k in enumerate([*names, *[""] * len(oid)]):  # the unseen side follows the seen one
            if k and (MIRROR.get(k) in named or k in MIRROR.values()):
                continue
            if abs(p[src[i], 0]) > 0.006:
                at.append((p[src[i]] * [-1, 1, 1])[None])
                mv.append((shift[i] * [-1, 1, 1])[None])
        if front:
            fid = front_vertices(p, picks, allowed)
            for (i, j), g in zip((fid[5:7], fid[7:9]), front_gaps(p[fid], front)[1:]):
                for v, sign in ((i, -1), (j, 1)):
                    at.append(p[v][None])
                    mv.append(np.array([[sign * np.clip(g / 2, -0.009, 0.009), 0, 0]]))
        at, mv = np.vstack(at), np.vstack(mv)
        s = 0.016
        K = np.exp(-(np.linalg.norm(at[:, None] - at[None], axis=2) / s) ** 2)
        coef = np.linalg.solve(K + np.eye(len(at)) * 0.25, mv)
        near = np.flatnonzero(np.linalg.norm(p - p[picks["nose_tip"]], axis=1) < 0.22)
        G = np.exp(-(np.linalg.norm(p[near][:, None] - at[None], axis=2) / s) ** 2)
        p[near] += G @ coef
    after = np.linalg.norm(project(p[ids], cam, centre) - goal, axis=1)
    report = {k: (round(float(x)), round(float(y))) for k, x, y in zip(names, before, after)}
    used = sorted(((round(float(v), 2), pairs[k][0 if v > 0 else 1] or pairs[k][0]) for k, v in enumerate(w) if abs(v) > 0.25), key=lambda t: -abs(t[0]))
    log("[face] camera turn (deg)", np.round(np.degrees(cam[:3]), 1).tolist(), "distance", round(float(np.exp(cam[6])), 2))
    log("[face] feature error px after targets", round(float(before.mean()), 1), "after warp", round(float(after.mean()), 1), "worst", round(float(after.max()), 1))
    log("[face] strongest targets", used[:14])
    if front:
        q = p[front_vertices(p, picks, allowed)]
        got = np.asarray(front) + front_gaps(q, front) / (q[:4, 2].mean() - q[4, 2])
        log("[face] front view widths (eyes, cheeks, jaw)", np.round(got, 2).tolist(), "wanted", list(front))
    del face
    return p - world, cam, centre, report


def face_share(shape, visible, picks):
    """Eye line to chin as a share of the eye line's height above the ground."""
    eye = shape[[picks[k] for k in ("eye_r_out", "eye_r_in", "eye_l_in", "eye_l_out")], 2].mean()
    return float((eye - shape[picks["chin"], 2]) / (eye - shape[visible, 2].min()))


def above_shoulders(shape, picks, low, high):
    """Weight that rises from 0 to 1 over the neck, `low` to `high` metres below the chin, and leaves the shoulders alone
    even where they reach as high as the neck (children)."""
    chin = shape[picks["chin"]]
    tall = shape[[picks[k] for k in ("eye_r_out", "eye_l_out")], 2].mean() - chin[2]
    t = np.clip((shape[:, 2] - (chin[2] - low)) / (low - high), 0, 1)
    near = np.clip((1.0 * tall - np.abs(shape[:, 0])) / (0.4 * tall), 0, 1)
    near = np.maximum(near, np.clip((shape[:, 2] - chin[2] + 0.012) / 0.02, 0, 1))
    t = t * near
    return t * t * (3 - 2 * t)


def fit_head(shape, visible, picks, goal):
    """Scales the whole head about the top of the neck until `face_share` is the one measured in the reference picture.
    The neck takes up the change, so nothing moves below its base. Returns (new shape, scale)."""
    chin = shape[picks["chin"]]
    pivot = np.array([0.0, shape[picks["tragus"], 1], chin[2] - 0.03])
    weight = above_shoulders(shape, picks, 0.075, 0.005)[:, None]
    scale = 1.0
    for _ in range(6):
        out = shape + (shape - pivot) * weight * (scale - 1)
        scale *= goal / face_share(out, visible, picks)
    return shape + (shape - pivot) * weight * (scale - 1), scale


def fit_neck(shape, picks, lift):
    """Lengthens the neck by `lift` metres (negative shortens it). Shoulders and head keep their shape."""
    out = shape.copy()
    out[:, 2] += lift * above_shoulders(shape, picks, 0.062, 0.007)
    return out


def fit_box(shape, visible, picks, front, deep=1.62, side=0.68):
    """The portrait cannot tell a wide or deep head from a nearer one. Brings the breadth of the eyes and cheeks to the front view
    of the reference, and the head seen from the side to natural lengths (shares of the distance from the eyes to the chin; `side`: from
    the ear to the corner of the eye, `deep`: the whole skull)."""
    head = np.flatnonzero(visible & (shape[:, 2] > shape[picks["chin"], 2] - 0.03) & (shape[:, 1] < shape[picks["tragus"], 1] - 0.004))
    q = shape[front_vertices(shape, picks, head)]
    eye, tall = q[:4, 2].mean(), q[:4, 2].mean() - q[4, 2]
    want = np.asarray(front)[:3] * tall
    eyes, cheeks = np.clip(want[:2] / (want + front_gaps(q, front))[:2], 0.84, 1.12)
    low = np.clip((shape[:, 2] - (q[4, 2] - 0.045)) / 0.05, 0, 1)  # the neck keeps its place
    low = low * low * (3 - 2 * low)
    inner, outer = np.abs(q[:4, 0]).mean(), np.abs(q[5:7, 0]).mean()
    t = np.clip((np.abs(shape[:, 0]) - inner) / max(outer - inner, 1e-4), 0, 1)
    t = t * t * (3 - 2 * t)
    out = shape.copy()
    out[:, 0] *= 1 + (eyes + (cheeks - eyes) * t - 1) * low
    f = out[front_vertices(out, picks, head)]  # then the jaw alone, fading out towards the cheekbones and the throat
    jaw = float(np.clip(want[2] / (want + front_gaps(f, front))[2], 0.82, 1.12))
    mouth = shape[[picks["mouth_r"], picks["mouth_l"]], 2].mean()
    band = np.clip((eye - 0.012 - shape[:, 2]) / max(eye - 0.012 - mouth, 1e-4), 0, 1) * low
    band = band * band * (3 - 2 * band)
    side_ = np.clip((np.abs(out[:, 0]) - 0.018) / max(np.abs(f[7:9, 0]).mean() - 0.018, 1e-4), 0, 1)  # lips and chin keep their form
    ahead_ = np.clip((shape[picks["tragus"], 1] + 0.012 - shape[:, 1]) / 0.03, 0, 1)
    out[:, 0] *= 1 + (jaw - 1) * band * side_ * side_ * (3 - 2 * side_) * ahead_
    under = (mouth + q[4, 2]) / 2  # and halfway from the mouth to the chin, where a jaw gets square or oval
    share = front[3] if len(front) > 3 else front[2] * 0.80
    base = out.copy()
    fall = np.clip((mouth + 0.006 - shape[:, 2]) / (mouth + 0.006 - under), 0, 1) * np.clip((shape[:, 2] - (q[4, 2] - 0.040)) / 0.032, 0, 1)
    fall = fall * fall * (3 - 2 * fall)
    chin = 1.0
    for _ in range(4):
        row = head[np.abs(shape[head, 2] - under) < 0.005]
        now = np.ptp(out[row, 0])
        chin = float(np.clip(chin * share * tall / now, 0.68, 1.10))
        edge = np.clip((np.abs(base[:, 0]) - 0.012) / max(np.ptp(base[row, 0]) / 2 - 0.012, 1e-4), 0, 1)
        out[:, 0] = base[:, 0] * (1 + (chin - 1) * fall * edge * ahead_)
    ear = shape[picks["tragus"], 1]
    ahead = np.clip(ear - shape[:, 1], 0, None)
    reach = ear - shape[[picks["eye_r_out"], picks["eye_l_out"]], 1].mean()
    kf = float(np.clip(side * tall / reach, 0.6, 1.15))
    slow = np.clip((shape[:, 2] - (q[4, 2] - 0.095)) / 0.10, 0, 1)  # the throat follows over its whole length, without a crease
    slow = slow * slow * (3 - 2 * slow)
    out[:, 1] += np.minimum(ahead, reach) * (1 - kf) * slow  # the temples and cheeks grow shorter, eyes and nose keep their form
    skull = visible & (np.abs(shape[:, 2] - eye - 0.03) < 0.012)
    y0, y1 = shape[skull, 1].min(), shape[skull, 1].max()
    y0 += reach * (1 - kf)
    k = float(np.clip((y0 + deep * tall - ear) / (y1 - ear), 0.7, 1.25))
    behind = np.clip(shape[:, 1] - ear, 0, None)
    high = np.clip((shape[:, 2] - (q[4, 2] - 0.01)) / 0.06, 0, 1)
    high = high * high * (3 - 2 * high)
    out[:, 1] -= behind * (1 - k) * high
    return out, (round(float(eyes), 3), round(float(cheeks), 3), round(jaw, 3), round(chin, 3), round(kf, 3), round(k, 3))


def fit_crown(shape, visible, picks, share):
    """Height of the skull above the eyes as a share of the distance from the eyes to the chin. The brow keeps its place."""
    eye = shape[[picks[k] for k in ("eye_r_out", "eye_r_in", "eye_l_in", "eye_l_out")], 2].mean()
    up = shape[:, 2] - eye
    top = up[visible & (np.abs(shape[:, 0]) < 0.02)].max()
    k = np.clip(share * (eye - shape[picks["chin"], 2]) / top, 0.7, 1.3)
    t = np.clip(up / top / 0.45, 0, 1)
    t = t * t * (3 - 2 * t)  # full above the forehead, so the dome keeps its curve
    out = shape.copy()
    out[:, 2] += np.where(up > 0, up * (k - 1) * t, 0)
    return out, float(k)


def spread(before, after, polys, picks, rounds=4):
    """Hands a change of shape on to the neighbouring skin below the eyes, so that it ends without a crease."""
    pairs = np.unique(np.sort(np.vstack([[(p[i], p[i - 1]) for i in range(len(p))] for p in polys]), axis=1), axis=0)
    a, b = pairs[:, 0], pairs[:, 1]
    count = np.maximum(np.bincount(a, minlength=len(before)) + np.bincount(b, minlength=len(before)), 1)[:, None]
    move = after - before
    eye = before[picks["eye_r_out"], 2]
    much = np.clip((eye - 0.02 - before[:, 2]) / 0.03, 0, 1)[:, None] * np.clip((before[:, 1] - before[picks["chin"], 1] - 0.012) / 0.02, 0, 1)[:, None]
    for _ in range(rounds):  # the front of the face keeps the exact fit
        near = np.zeros_like(move)
        np.add.at(near, a, move[b])
        np.add.at(near, b, move[a])
        move = move + (near / count - move) * 0.6 * much
    return before + move


def fit_dome(shape, visible, picks, square=2.25):
    """Rounds the skull above the forehead and behind the ears to an even dome of the same height, breadth and length."""
    eye = shape[[picks[k] for k in ("eye_r_out", "eye_r_in", "eye_l_in", "eye_l_out")], 2].mean()
    ear = shape[picks["tragus"], 1]
    base = eye + 0.012
    up = shape[:, 2] - base
    top = up[visible & (np.abs(shape[:, 0]) < 0.02)].max()
    ring = visible & (np.abs(up - top * 0.22) < top * 0.12)
    y0, y1 = shape[ring, 1].min(), shape[ring, 1].max()
    c = np.array([0.0, (y0 + y1) / 2, base])
    a, b = np.percentile(np.abs(shape[ring, 0]), 96), (y1 - y0) / 2 * 1.015
    rel = shape - c
    size = (np.abs(rel[:, 0] / a) ** square + np.abs(rel[:, 1] / b) ** square + np.abs(np.clip(rel[:, 2], 0, None) / top) ** square) ** (1 / square)
    t = np.clip((up / top - 0.30) / 0.35, 0, 1)
    back = np.clip((shape[:, 1] - ear - 0.02) / 0.04, 0, 1) * np.clip(up / top / 0.25, 0, 1)
    t = np.maximum(t, back)
    t = (t * t * (3 - 2 * t) * (up > 0))[:, None]
    return np.where(t > 0, c + rel * (1 + (1 / np.maximum(size, 1e-3)[:, None] - 1) * t), shape)


def fit_girth(shape, visible, share, at=0.62, reach=(0.42, 0.79)):
    """Breadth of a big belly as a share of the body's height, which MakeHuman's own targets do not reach. Swells the trunk
    between hips and armpits, more to the front than to the back; arms, shoulders and knees keep their place."""
    z0, tall = shape[visible, 2].min(), np.ptp(shape[visible, 2])
    z = (shape[:, 2] - z0) / tall
    trunk = visible & (np.abs(z - at) < 0.012) & (np.abs(shape[:, 0]) < 0.17 * tall)
    half = np.abs(shape[trunk, 0]).max()
    k = share * tall / 2 / half
    rise = np.clip((z - reach[0]) / (at - 0.03 - reach[0]), 0, 1) * np.clip((reach[1] - z) / (reach[1] - at), 0, 1)
    rise = rise * rise * (3 - 2 * rise)
    limit = half * (1.12 + 0.5 * np.clip((at - z) / 0.1, 0, 1))
    inside = np.clip((limit * 1.25 - np.abs(shape[:, 0])) / (limit * 0.25), 0, 1)
    middle = shape[trunk, 1].mean()
    out = shape.copy()
    out[:, 0] *= 1 + (k - 1) * rise * inside
    deep = shape[:, 1] - middle
    out[:, 1] = middle + deep * (1 + (k - 1) * rise * inside * np.where(deep < 0, 0.75, 0.45))
    return out, float(k)


def lip_gap(world, polys, visible, lips, columns=41):
    """Per column across the mouth the lower and upper edge of the slit between the lips (metres, seen from the front)."""
    from mathutils import Vector  # pylint: disable=import-outside-toplevel
    from mathutils.bvhtree import BVHTree  # pylint: disable=import-outside-toplevel
    near = np.zeros(len(world), bool)
    q = world[lips & visible]
    lo, hi = q.min(axis=0), q.max(axis=0)
    near[(world[:, 0] > lo[0] - 0.01) & (world[:, 0] < hi[0] + 0.01) & (world[:, 2] > lo[2] - 0.01) & (world[:, 2] < hi[2] + 0.01) & (world[:, 1] < hi[1] + 0.03)] = True
    tree = BVHTree.FromPolygons([Vector(c) for c in world], [p for p in polys if all(visible[i] and near[i] for i in p)])
    xs, rows = np.linspace(lo[0] + 0.004, hi[0] - 0.004, columns), []
    for x in xs:
        zs = np.arange(lo[2], hi[2], 0.00015)
        ys = np.array([h[0].y if (h := tree.ray_cast(Vector((float(x), float(lo[1]) - 0.05, float(z))), Vector((0, 1, 0)), 0.12))[0] is not None else 9.0 for z in zs])
        front = np.minimum.accumulate(ys), np.minimum.accumulate(ys[::-1])[::-1]  # the nearer lip on either side of the slit
        deep = np.flatnonzero(ys > np.maximum(*front) + 0.0045)
        if not len(deep):
            rows.append((np.nan, np.nan))
            continue
        runs = np.split(deep, np.flatnonzero(np.diff(deep) > 1) + 1)
        run = max(runs, key=len)
        rows.append((zs[run[0]] - 0.000075, zs[run[-1]] + 0.000075))
    return xs, np.array(rows)


def close_lips(world, polys, visible, lips, rounds=4, reach=0.0055, overlap=0.00025, limit=0.0022):
    """Bring the two lips of a resting face together; the skin above and below follows softly. Returns (world, gap before, gap after) in mm."""
    out, first = world.copy(), None
    front = world[lips & visible, 1].min()
    for _ in range(rounds):
        xs, rows = lip_gap(out, polys, visible, lips)
        open_ = ~np.isnan(rows[:, 0])
        wide = np.where(open_, rows[:, 1] - rows[:, 0], 0)
        if first is None:
            first = float(wide.max()) * 1000
        if open_.sum() < 2 or wide.max() < 0.0002:
            break
        mid = np.interp(xs, xs[open_], rows[open_].mean(axis=1))
        half = np.convolve(np.pad(np.where(open_, wide / 2 + overlap, 0), 1, "edge"), [0.25, 0.5, 0.25], "valid")
        half = np.minimum(np.maximum(half, np.where(open_, wide / 2 + overlap, 0)), limit)
        x, z = out[:, 0], out[:, 2]
        line, push = np.interp(x, xs, mid), np.interp(x, xs, half, left=0, right=0)
        d = z - line
        soft = np.exp(-(np.maximum(np.abs(d) - push, 0) / reach) ** 2) * np.clip((front + 0.030 - out[:, 1]) / 0.012, 0, 1)
        out[:, 2] -= np.sign(d) * push * soft
    xs, rows = lip_gap(out, polys, visible, lips)
    return out, first, float(np.nan_to_num(rows[:, 1] - rows[:, 0]).max()) * 1000


def write_target(path, offset):
    """Save per-vertex offsets (metres, model space) as a MakeHuman target."""
    rows = np.flatnonzero(np.linalg.norm(offset, axis=1) > 2e-6)
    with gzip.open(path, "wt", encoding="ascii") as f:
        for i in rows:
            x, y, z = offset[i] * 10
            f.write(f"{i} {x:.5f} {z:.5f} {-y:.5f}\n")
    return len(rows)


def read_marks(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
