"""How sewn clothes with sleeves follow the bones.

Clothes are sewn on hanging arms, so the side of a kurta lies against the arm. Weights taken from the nearest skin tie that
cloth to the arm: a raised arm lifts it like a wing, and a bent one turns it inside out. Here the place of the cloth in its
flat pattern says whether it is sleeve or body, and the lap of a long kurta hangs from hips and thighs in one soft piece.

`fit` is the last step of dressing; `refit` gives a finished character file the same weights without sewing it again:
    blender --background --factory-startup --python-exit-code 1 --python Blender/tools/cast_build.py -- --who Betal --stage refit
"""

from __future__ import annotations

import bpy
import numpy as np
from mathutils import Vector, kdtree

import cast_character as character
import cast_cloth as cloth
import cast_garments as gar
import cast_mpfb as cast

SIDES = (("Left", 1.0), ("Right", -1.0))
FINGERS = [f"Hand{f}{i}" for f in ("Thumb", "Index", "Middle", "Ring", "Pinky") for i in (1, 2, 3)]


def smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def world_coords(obj):
    mw = np.array(obj.matrix_world)
    return cloth.coords(obj) if np.allclose(mw, np.eye(4)) else np.array([(obj.matrix_world @ v.co)[:] for v in obj.data.vertices])


def table(obj, names):
    """Skin weights as rows over the given bones."""
    index = {g.index: names.index(g.name) for g in obj.vertex_groups if g.name in names}
    W = np.zeros((len(obj.data.vertices), len(names)))
    for v in obj.data.vertices:
        for g in v.groups:
            if g.group in index:
                W[v.index, index[g.group]] = g.weight
    return W


def store(obj, W, names, limit=4):
    obj.vertex_groups.clear()
    groups = [obj.vertex_groups.new(name=n) for n in names]
    top = np.argsort(W, axis=1)[:, ::-1][:, :limit]
    for i, row in enumerate(top):
        w = W[i, row]
        w = np.where(w > 0.004, w, 0)
        for g, x in zip(row, w / max(w.sum(), 1e-9)):
            if x > 0:
                groups[g].add([i], float(x), "REPLACE")


def pattern(obj):
    """(x, z, back) of every vertex in the flat pattern in metres, x from the middle, z from the neck point down; None if
    this is not a garment of a front and a back panel."""
    if not obj.data.uv_layers.active:
        return None
    n = len(obj.data.vertices)
    uv = np.zeros((n, 2))
    for loop, tex in zip(obj.data.loops, obj.data.uv_layers.active.data):
        uv[loop.vertex_index] = tex.uv
    back = uv[:, 1] > 0.5
    if not 0.35 < back.mean() < 0.65 or np.ptp(uv[:, 0]) < 0.9:
        return None
    flat = np.stack([(uv[:, 0] - 0.5) / 0.98, (uv[:, 1] - np.where(back, 0.51, 0.01)) / 0.48], 1)
    E = np.array([e.vertices[:] for e in obj.data.edges])
    E = E[back[E[:, 0]] == back[E[:, 1]]]
    d = (flat[E[:, 0]] - flat[E[:, 1]]) ** 2
    co = world_coords(obj)
    long_ = ((co[E[:, 0]] - co[E[:, 1]]) ** 2).sum(1)
    keep = long_ < np.percentile(long_, 90)
    size = np.sqrt(np.maximum(np.linalg.lstsq(d[keep], long_[keep], rcond=None)[0], 1e-6))
    return flat[:, 0] * size[0], (flat[:, 1] - flat[:, 1].max()) * size[1], back


def nearest(B, mask, W_body, points, k=4):
    ids = np.flatnonzero(mask)
    tree = kdtree.KDTree(len(ids))
    for i in ids:
        tree.insert(Vector(B.world[i]), int(i))
    tree.balance()
    out = np.zeros((len(points), W_body.shape[1]))
    for n, p in enumerate(points):
        hits = tree.find_n(Vector(p), k)
        w = np.array([1 / max(h[2], 1e-4) for h in hits])
        out[n] = (W_body[[h[1] for h in hits]] * w[:, None]).sum(0) / w.sum()
    return out / (out.sum(1, keepdims=True) + 1e-12)


def spread(W, edges, rounds, rate=0.5):
    n = len(W)
    deg = np.maximum(np.bincount(edges.ravel(), minlength=n), 1)[:, None]
    rate = np.broadcast_to(np.asarray(rate, float).reshape(-1, 1) if np.ndim(rate) else rate, (n, 1))
    for _ in range(rounds):
        acc = np.zeros_like(W)
        np.add.at(acc, edges[:, 0], W[edges[:, 1]])
        np.add.at(acc, edges[:, 1], W[edges[:, 0]])
        W = W * (1 - rate) + acc / deg * rate
    return W


def arm_part(B, obj):
    names = cast.bone_groups(B.obj)
    return table(obj, names)[:, [i for i, x in enumerate(names) if x.endswith(("Arm", "ForeArm"))]].sum(1)


def has_sleeves(B, obj):
    return pattern(obj) is not None and 0.05 < (arm_part(B, obj) > 0.5).mean() < 0.9


def is_vest(B, obj):
    """A garment sewn as `vest` with its sleeves cut off (armhole=True). The armhole must not follow the arm."""
    return obj.name.split(".")[-1] == "vest" and not has_sleeves(B, obj)


def sleeve_share(B, obj):
    """0 on the body of a garment, 1 on its sleeves, soft across the armhole; and the sides of the pattern."""
    x, z, _ = pattern(obj)
    a = np.abs(x)
    levels = np.arange(z.min() + 0.012, -0.03, 0.012)
    body, cut = [], []
    for q in levels:  # a row of the pattern: the body, and below the underarm a gap before the sleeve
        row = np.sort(a[np.abs(z - q) < 0.011])
        gap = np.flatnonzero(np.diff(row) > 0.028) if len(row) else []
        cut.append(len(gap) > 0)
        body.append(row[gap[0]] if len(gap) else (row[-1] if len(row) else 0.0))
    body, cut = np.array(body), np.array(cut)
    if cut.any():
        k = int(np.flatnonzero(cut)[-1])
    else:  # short sleeves cut straight across: the first row that is wider than the body below it
        wide = np.flatnonzero(body > np.minimum.accumulate(body) + 0.022)
        k = max(int(wide[0]) - 1, 0) if len(wide) else len(levels) // 2
    under, edge = float(levels[k]), float(np.median(body[max(0, k - 3): k + 1]))
    joint = abs(float(B.bone("LeftArm")[0]))
    hole = np.array([[edge, under], [min(edge, max(joint + 0.012, edge * 0.86)), under * 0.45], [joint * 0.93, 0.0]])
    q = np.stack([a, z], 1)
    far = np.full(len(q), 9.0)
    for p0, p1 in zip(hole[:-1], hole[1:]):
        t = np.clip((q - p0) @ (p1 - p0) / ((p1 - p0) @ (p1 - p0)), 0, 1)
        far = np.minimum(far, np.linalg.norm(q - p0 - t[:, None] * (p1 - p0), axis=1))
    line = np.where(z >= under, np.interp(z, hole[:, 1], hole[:, 0]), np.interp(z, levels, np.where(levels <= under, body, edge)) + 0.014)
    signed = np.where(a > line, far, -far)
    low = np.interp(z, [under, under * 0.4], [1.0, 0.0])  # under the arm the change takes more cloth than on the shoulder
    inner, outer = 0.045 - 0.025 * low, 0.05 + 0.06 * low
    return smooth((signed + inner) / (inner + outer)), np.sign(x), dict(underarm=round(under, 3), half=round(edge, 3), joint=round(joint, 3))


def lap(B, P, back_share=0.62):
    """Hips, thighs and shins for a long kurta sat on the ground in: its front lies in the lap as one soft sheet, not tied to
    each knee, its back stays under the seat."""
    hip, knee = float(B.bone("LeftUpLeg")[2]), float(B.bone("LeftLeg")[2])
    mid, wide = float(B.bone("LeftUpLeg")[1]), 0.15
    front = smooth((mid + 0.05 - P[:, 1]) / 0.10)
    share = smooth((hip + 0.05 - P[:, 2]) / (0.24 - 0.08 * front)) * (back_share + (1 - back_share) * front)
    share = share * (1 - 0.35 * front * smooth((hip - P[:, 2]) / 0.25) * np.exp(-(P[:, 0] / 0.05) ** 2))  # sinks between the thighs, not on them
    left = smooth((P[:, 0] + wide) / (2 * wide))
    shin = 0.55 * smooth((knee + 0.05 - P[:, 2]) / 0.14)
    return share, left, shin


def fit_garment(B, obj, names, W_body, sits=False, sleeves=True):
    """Sleeves follow the arms, the rest never does. sits: a kurta with a lap (see `lap`)."""
    P = world_coords(obj)
    col = {n.split(":")[1]: i for i, n in enumerate(names)}
    hands = B.hands() > 0.3
    arms = B.weights(*[s + b for s, _ in SIDES for b in ("Arm", "ForeArm")]) + B.hands() > 0.35
    arm_cols = [col[s + b] for s, _ in SIDES for b in ("Arm", "ForeArm", "Hand", *FINGERS) if s + b in col]
    keep = smooth((P[:, 2] - float(B.bone("LeftArm")[2]) + 0.05) / 0.06)[:, None]  # only the shoulder follows an arm a little
    near = nearest(B, B.visible & ~arms, W_body, P, 6)
    near[:, arm_cols] *= keep
    near /= near.sum(1, keepdims=True) + 1e-12
    T = table(obj, names)  # as it was, but what followed an arm follows the body beside it
    lost = T[:, arm_cols].sum(1, keepdims=True)
    T[:, arm_cols] = 0
    T += near * (lost + np.clip(1 - T.sum(1, keepdims=True) - lost, 0, 1))
    T /= T.sum(1, keepdims=True) + 1e-12
    if sits:
        share, left, shin = lap(B, P)
        L = np.zeros_like(T)
        L[:, col["Hips"]] = 1 - share
        for (s, _), side in zip(SIDES, (left, 1 - left)):
            L[:, col[s + "UpLeg"]] = share * side * (1 - shin)
            L[:, col[s + "Leg"]] = share * side * shin
        down = smooth((float(B.bone("LeftUpLeg")[2]) + 0.09 - P[:, 2]) / 0.05)[:, None]
        T = T * (1 - down) + L * down
    sleeve, side, info = sleeve_share(B, obj) if sleeves else (np.zeros(len(P)), np.sign(P[:, 0]), "vest")
    W = T * (1 - sleeve[:, None])
    for s, sign in SIDES:
        skin = B.visible & ~hands & (B.weights(s + "Arm", s + "ForeArm") > 0.35)
        on = (side == sign) | ((side == 0) & (sign > 0))
        W[on] += sleeve[on, None] * nearest(B, skin, W_body, P[on], 6)
    edges = np.array([e.vertices[:] for e in obj.data.edges])
    moved = np.clip(np.abs(W - table(obj, names)).sum(1) * 4, 0, 1)  # soft where something changed, untouched elsewhere
    W = spread(W, edges, 8, 0.5 * np.clip(spread(moved[:, None], edges, 6)[:, 0] * 2, 0, 1))
    store(obj, W, names)
    print("[fit]", obj.name, info, "sleeve", int((sleeve > 0.5).sum()), "of", len(P), flush=True)
    return sleeve, side


def sleeve_skin(B, obj, sleeve, side, margin=0.045):
    """Skin inside the sleeves up to a little before the cuff: a bent elbow would come through the cloth."""
    P = world_coords(obj)
    out = np.zeros(len(B.world), bool)
    for s, sign in SIDES:
        a, e, h = (B.bone(s + b) for b in ("Arm", "ForeArm", "Hand"))
        l1, l2 = np.linalg.norm(e - a), np.linalg.norm(h - e)

        def along(q, a=a, e=e, h=h, l1=l1, l2=l2):
            """Way along the arm and distance from its middle line."""
            t1 = np.clip((q - a) @ (e - a) / l1 ** 2, 0, 1)
            t2 = np.clip((q - e) @ (h - e) / l2, 0, None)
            d1, d2 = np.linalg.norm(q - a - t1[:, None] * (e - a), axis=1), np.linalg.norm(q - e - t2[:, None] * (h - e) / l2, axis=1)
            return np.where(d1 < d2, t1 * l1, l1 + t2), np.minimum(d1, d2)
        on = (sleeve > 0.9) & (side == sign)
        if on.sum() < 50:
            continue
        way, far = along(P[on])
        cuff = float(np.percentile(way, 99))
        wide = float(np.median(far[way > cuff - 0.03]))
        skin = B.visible & (B.weights(s + "Arm", s + "ForeArm") > 0.5)
        way_skin, far_skin = along(B.world)
        arm = float(np.median(far_skin[skin & (np.abs(way_skin - cuff) < 0.03)])) if (skin & (np.abs(way_skin - cuff) < 0.03)).any() else 0.035
        limit = cuff - margin - 1.2 * max(0.0, wide - arm - 0.012)
        out |= skin & (way_skin > 0.0) & (way_skin < limit)
        print("[fit]  ", s, "cuff at", round(cuff, 3), "wide", round(wide, 3), "arm", round(arm, 3), "skin hidden to", round(limit, 3), flush=True)
    return out


def take_in(B, obj, sleeve, keep=0.5, near=0.012):
    """Slimmer sleeves: of the room between arm and cloth beyond `near` only the share `keep` is left. Done once per garment."""
    if obj.get("taken_in"):
        return
    P = world_coords(obj)
    arm = B.weights(*[s + b for s, _ in SIDES for b in ("Arm", "ForeArm", "Shoulder")]) > 0.4
    skin = cloth.mesh_bvh(B.world, [p for p in B.polys if all(arm[i] and B.visible[i] for i in p)])
    pull = np.zeros_like(P)
    for i in np.flatnonzero(sleeve > 0.02):
        loc, _, _, d = skin.find_nearest(Vector(P[i]))
        if d is not None and d > near:
            pull[i] = (np.array(loc) - P[i]) * (1 - (near + keep * (d - near)) / d) * sleeve[i]
    edges = np.array([e.vertices[:] for e in obj.data.edges])
    P = P + spread(pull, edges, 10)
    back = np.linalg.inv(np.array(obj.matrix_world))
    obj.data.vertices.foreach_set("co", (P @ back[:3, :3].T + back[:3, 3]).astype(np.float32).ravel())
    obj.data.update()
    obj["taken_in"] = keep


def under_cloth(B, garments, rings=3):
    """Skin with cloth straight above it, or pressed a little into it, a few rows inside every edge: shoulders and sides come
    through when an arm moves. Forearms and hands only hang beside the cloth."""
    bvhs = [cloth.obj_bvh(o) for o in garments]
    low, head = float(B.bone("Hips")[2]), B.weights("Head", "Neck", *[s + b for s, _ in SIDES for b in ("ForeArm", "Hand", *FINGERS)]) > 0.3
    trunk = B.weights("LeftArm", "RightArm") < 0.1  # loose cloth can stand far from the sides
    out = ~B.visible
    for i in np.flatnonzero(B.visible & ~head & (B.world[:, 2] > low)):
        n = Vector(B.normals[i])
        out[i] = any(h.ray_cast(Vector(B.world[i]) - n * 0.045, n, 0.205 if trunk[i] else 0.105)[0] is not None for h in bvhs)
    return gar.erode(out, B.polys, rings) & B.visible


def fit(B, garments, sits=False, slim=None):
    """New weights for the garments with sleeves (body and clothes stand in the dressing stance). Returns the skin their sleeves hide."""
    names = cast.bone_groups(B.obj)
    W_body = table(B.obj, names)
    hidden = np.zeros(len(B.world), bool)
    done = []
    for obj in garments:
        if has_sleeves(B, obj):
            sleeve, side = fit_garment(B, obj, names, W_body, sits)
            hidden |= sleeve_skin(B, obj, sleeve, side)
            if slim:
                take_in(B, obj, sleeve, slim)
            done.append((obj, sleeve))
        elif is_vest(B, obj):
            done.append((obj, fit_garment(B, obj, names, W_body, sits, sleeves=False)[0]))
    sleeved = [o for o, sleeve in done if sleeve.any()]
    if sleeved:
        hidden |= under_cloth(B, sleeved)
    return done, hidden


def underarms(B, done):
    """1 at the underarm of every garment with sleeves, 0 from a hand's width away (for `leave_stance`)."""
    out = {}
    for obj, sleeve in done:
        if not sleeve.any():
            out[obj.name] = np.zeros(len(sleeve))
            continue
        x, z, _ = pattern(obj)
        info = sleeve_share(B, obj)[2]
        size = min(info["half"] / 0.3, 1.0)
        down = z - info["underarm"]
        down = np.where(down < 0, down * 2.6, down)  # little on the side below: it would sink into the belly and the waistband
        out[obj.name] = 1 - smooth((np.hypot(np.abs(x) - info["half"], down) / size - 0.07) / 0.11)
    return out


def to_stance(B, obj):
    m = B._skin_rows(obj)  # pylint: disable=protected-access
    p = world_coords(obj)
    p = np.einsum("nij,nj->ni", m[:, :, :3], p) + m[:, :, 3]
    back = np.linalg.inv(np.array(obj.matrix_world))
    obj.data.vertices.foreach_set("co", (p @ back[:3, :3].T + back[:3, 3]).astype(np.float32).ravel())
    obj.data.update()


def follow(B, obj, source, sleeve, names, k=4):
    """Weights of a sewn-on piece from the garment under it. A cuff follows only the sleeve, and what never lay on a sleeve
    (shawl, belt) never follows one."""
    P, W = world_coords(obj), table(source, names)
    arm = table(obj, names)[:, [i for i, n in enumerate(names) if n.endswith(("LeftArm", "RightArm", "ForeArm"))]].sum(1).mean()
    ids = np.flatnonzero(sleeve > 0.9) if arm > 0.7 else np.flatnonzero(sleeve < 0.02) if arm < 0.25 else np.arange(len(W))
    tree = kdtree.KDTree(len(ids))
    for i, p in zip(ids, world_coords(source)[ids]):
        tree.insert(Vector(p), int(i))
    tree.balance()
    out = np.zeros((len(P), len(names)))
    for n, p in enumerate(P):
        hits = tree.find_n(Vector(p), k)
        w = np.array([1 / (h[2] ** 2 + 1e-7) for h in hits])
        out[n] = (W[[h[1] for h in hits]] * w[:, None]).sum(0) / w.sum()
    store(obj, out, names)


def refit(B, sits=False, slim=None):
    """The same for a finished file. B stands in the dressing stance."""
    names = cast.bone_groups(B.obj)
    worn = [o for o in bpy.data.objects if o.type == "MESH" and o.get(cast.ROLE) == "garment"]
    mains = [o for o in worn if has_sleeves(B, o) or is_vest(B, o)]
    before = {g.name: table(g, names) for g in mains}
    sewn_on = []
    for o in worn:  # collars, cuffs, patches, ties: they carry the weights of the garment under them
        if o in mains:
            continue
        step = max(1, len(o.data.vertices) // 200)
        P, W = world_coords(o)[::step], table(o, names)[::step]
        for g in mains:
            tree = kdtree.KDTree(len(g.data.vertices))
            for i, p in enumerate(world_coords(g)):
                tree.insert(Vector(p), i)
            tree.balance()
            hits = [tree.find(Vector(p)) for p in P]
            ids = [h[1] for h in hits]
            if np.median([h[2] for h in hits]) < 0.03 and np.median(np.abs(before[g.name][ids] - W).sum(1)) < 0.12:
                sewn_on.append((o, g, ids))
                break
    for o in [*mains, *(o for o, *_ in sewn_on)]:
        to_stance(B, o)
    done, hidden = fit(B, mains, sits, slim)
    share = {o.name: sleeve for o, sleeve in done}
    moved = []
    for o, g, ids in sewn_on:
        if np.abs(table(g, names)[ids] - before[g.name][ids]).sum(1).max() > 0.02:  # the cloth under it changed
            follow(B, o, g, share[g.name], names)
            moved.append(o.name)
    print("[fit] sleeves", list(share), "sewn on", moved, flush=True)
    character.hide_skin(B, hidden)
    B.leave_stance([*mains, *(o for o, *_ in sewn_on)], underarms(B, done))
