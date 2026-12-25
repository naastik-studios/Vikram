"""Vikram's costume, turban and groom on the MPFB body.

Every piece is built from landmarks measured on the shaped body and its mixamo rig, so the recipes
refit when the body changes. The shared pieces (skirts, bands, shoulder cloths, painting, weights,
visemes and the Unity export) live in cast_garments.py and cast_character.py.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cast_mpfb as cast  # noqa: E402
import cast_character as character  # noqa: E402
import cast_garments as gar  # noqa: E402
import build_vikram_mpfb as vk  # noqa: E402

ROLE = cast.ROLE
TEX = vk.TEXTURES
RNG = np.random.default_rng(1984)


def log(*parts):
    print("[dress]", *parts, flush=True)


# --------------------------------------------------------------------------- materials

def materials():
    return {
        "indigo": cast.image_material("Vikram_Angarkha", TEX / "Vikram_Angarkha_Indigo.png", 0.9, normal_strength=0.12, specular=0.22),
        "trim": cast.image_material("Vikram_Trim", TEX / "Vikram_Trim_Stitch.png", 0.85, normal_strength=0.3, specular=0.25),
        "sash": cast.image_material("Vikram_Sash", TEX / "Vikram_Sash_Brocade.png", 0.78, normal_strength=0.15, specular=0.3),
        "turban": cast.image_material("Vikram_Turban", TEX / "Vikram_Turban.png", 0.9, normal_strength=0.12, specular=0.2),
        "cream": cast.image_material("Vikram_Dhoti", TEX / "Vikram_Dhoti_Cream.png", 0.92, normal_strength=0.1, specular=0.22),
        "lining": cast.image_material("Vikram_DhotiLining", TEX / "Vikram_Sash_Brocade.png", 0.85, tint=(0.75, 0.55, 0.5), specular=0.25),
        "leather": cast.image_material("Vikram_Jutti", TEX / "Vikram_Jutti_Leather.png", 0.6, normal_strength=0.3, specular=0.4),
        "brass": cast.image_material("Vikram_Brass", TEX / "Vikram_Brass.png", 0.38, metallic=0.85, normal_strength=0.5),
        "hair": cast.image_material("Vikram_Hair", TEX / "Vikram_Hair.png", 0.9, normal_strength=0.15, specular=0.1),
    }


# --------------------------------------------------------------------------- angarkha

def bodice_and_sleeves(B, L, M):
    w = B.world
    torso = B.weights("Hips", "Spine", "Spine1", "Spine2", "LeftShoulder", "RightShoulder", "Neck")
    arms = B.weights("LeftArm", "RightArm", "LeftForeArm", "RightForeArm")
    z = w[:, 2]
    select = B.visible & ((torso + arms) > 0.45) & (B.hands() < 0.25) & (z < L["neck_base_z"]) & (z > L["hips"][2] - 0.1)
    offset = np.where(arms > torso, 0.017, 0.011)
    return gar.body_shell(B, "Vikram.angarkha_bodice", select, offset, M["indigo"])


def wrap_trim(B, L, M, bodice_bvh):
    """Diagonal bound edge of the angarkha wrap: right neck -> across the chest -> left waist."""
    pts = []
    n = 40
    for i in range(n + 1):
        t = i / n
        x = -0.05 + 0.2 * t ** 1.2
        z = L["neck_base_z"] - 0.015 - (L["neck_base_z"] - L["waist_z"] - 0.04) * t
        p, _ = gar.surface_point([bodice_bvh], (x, -1.0, z), (0, 1, 0), 0.0025)
        if p is not None:
            pts.append(p)
    pts = np.array(pts)
    t = np.gradient(pts, axis=0)
    side = np.cross(t, np.tile([0, -1.0, 0], (len(pts), 1)))
    verts, faces, uvs = cast.ribbon(pts, np.full(len(pts), 0.028), side)
    uvs[:, 1] /= 0.11
    obj = cast.mesh_object("Vikram.angarkha_wrap_trim", verts, faces, B.coll, uvs, M["trim"])
    gar.solidify(obj, 0.003)
    ties = []
    for t_tie in (0.35, 0.62, 0.88):
        p = pts[int(t_tie * (len(pts) - 1))] + np.array([0.012, -0.004, 0])
        ties.append(gar.tie(f"Vikram.angarkha_tie_{len(ties) + 1}", p, M["trim"], B.coll))
    return [gar.tag(obj), *ties]


def collar_and_cuffs(B, L, M, bodice):
    out = []
    for loop in gar.boundary_loops(bodice):
        c = loop.mean(axis=0)
        if c[2] > L["neck_base_z"] - 0.12 and abs(c[0]) < 0.1:
            out.append(gar.neckline_band(B, loop, "Vikram.angarkha_neckline", M["trim"]))
        elif abs(c[0]) > 0.3 and c[2] < L["neck_base_z"] - 0.1:
            side = "Left" if c[0] > 0 else "Right"
            out.append(gar.limb_cuff(B, L, loop, f"Vikram.angarkha_cuff_{side[0]}", M["trim"], side))
    return out


def sash(B, L, M, surfaces):
    """Brocade sash over the left shoulder, hanging to the knees in front and behind."""
    knee = L["knee_z"]
    return gar.shoulder_cloth(B, L, "Vikram.sash", 1, surfaces, M["sash"], knee + 0.05, knee + 0.02,
                              width=0.17, tassels=5)


def belt(B, L, M):
    path = gar.waist_ring(B, L["waist_z"] + 0.005, 0.036)
    band = gar.band_along("Vikram.belt", path, 0.062, 0.0, M["brass"], B.coll, thickness=0.006, closed=True)
    front = path[np.argmin(path[:, 1])]
    medallion = gar.medallion_mesh("Vikram.belt_medallion", front + np.array([0, -0.008, 0]), (0, -1, 0), 0.042, M["brass"], B.coll)
    return [band, medallion]


def dhoti(B, L, M):
    w = B.world
    legs = B.weights("LeftUpLeg", "RightUpLeg", "LeftLeg", "RightLeg")
    hips = B.weights("Hips")
    z = w[:, 2]
    ankle = L["ankle_z"]
    knee = L["knee_z"]
    select = B.visible & ((legs + hips * (z < L["hips"][2])) > 0.45) & (z > ankle + 0.02) & (z < L["hips"][2] + 0.04)
    # Loose drape: generous through thigh and calf, gathered at the ankle.
    t = np.clip((z - ankle) / (knee - ankle), 0, 2)
    below_knee = np.clip(1.25 - t, 0, 1)  # 1 under the knee, fading to 0 just above it
    offset = 0.004 + 0.058 * np.sin(np.clip(t, 0, 1.0) * np.pi * 0.85) ** 0.7 * below_knee
    leg_ang = np.arctan2(w[:, 1], np.abs(w[:, 0]) - 0.1)
    offset = offset + 0.011 * np.sin(leg_ang * 7 + z * 9) * below_knee
    shell, _ = cast.make_shell("Vikram.dhoti", w, B.normals, B.polys, select, offset, B.coll, B.bvh,
                               smooth=6, clearance=0.004, material=M["cream"], uv_scale=0.2)
    gar.tag(shell)
    # Front pleats of the dhoti (kachha) hanging between the legs.
    top_z, bot_z = knee - 0.02, ankle + 0.09
    front_y = float(w[select & (np.abs(z - knee) < 0.05)][:, 1].min()) - 0.035
    rows, cols, width = 18, 16, 0.12
    verts, uvs = [], []
    for r in range(rows + 1):
        zz = top_z + (bot_z - top_z) * r / rows
        for c in range(cols + 1):
            u = c / cols - 0.5
            x = u * width * (1 + 0.4 * r / rows)
            y = front_y + 0.012 * ((c % 2) * 2 - 1) * (0.6 + 0.4 * r / rows)
            verts.append((x, y, zz))
            uvs.append((c / cols, r / rows * 2))
    faces = [[r * (cols + 1) + c, r * (cols + 1) + c + 1, (r + 1) * (cols + 1) + c + 1, (r + 1) * (cols + 1) + c]
             for r in range(rows) for c in range(cols)]
    pleats = cast.mesh_object("Vikram.dhoti_pleats_0", np.array(verts), faces, B.coll, np.array(uvs), M["cream"])
    gar.solidify(pleats, 0.003)
    return [shell, gar.tag(pleats)]


def juttis(B, L, M):
    """Lofted slippers fitted to each foot's measured outline: closed toe box with an upturned tip, a vamp
    over the instep, an open heel wall and a flat sole. The skin inside is removed (hide_covered_skin)."""
    return [jutti(B, L, M, side) for side in (1, -1)]


def jutti(B, L, M, side):
    w = B.world
    ankle = L["ankle_z"]
    fv = w[B.visible & (B.feet() > 0.3) & (np.sign(w[:, 0]) == side) & (w[:, 2] < ankle + 0.015)]
    y0, y1 = float(fv[:, 1].min()) - 0.008, float(fv[:, 1].max()) + 0.006
    ns, m = 36, 32
    ts = np.linspace(0, 1, ns)
    prof = []
    for t in ts:
        y = y0 + (y1 - y0) * t
        near = fv[np.abs(fv[:, 1] - y) < 0.008]
        if len(near) < 4:
            near = fv[np.argsort(np.abs(fv[:, 1] - y))[:12]]
        prof.append((near[:, 0].min(), near[:, 0].max(), near[:, 2].max()))
    prof = np.array(prof)
    for _ in range(4):
        prof[1:-1] = (prof[:-2] + 2 * prof[1:-1] + prof[2:]) / 4
    wall = ankle - 0.022  # heel wall and throat height
    t_open = 0.5
    verts, uvs = [], []
    for k, t in enumerate(ts):
        xmin, xmax, ztop = prof[k]
        cx = (xmin + xmax) / 2
        a = (xmax - xmin) / 2 + 0.007
        top = ztop + 0.007 if t < t_open else wall
        # Rounded closed tip and heel, a narrow pointed toe.
        a *= (0.3 + 0.7 * min(1.0, t / 0.2) ** 0.6) * (1.0 - 0.75 * max(0.0, (t - 0.88) / 0.12) ** 2)
        lift = 0.024 * max(0.0, 1 - t / 0.16) ** 2.2
        y = y0 + (y1 - y0) * t - 0.022 * max(0.0, 1 - t / 0.16) ** 2
        bottom = 0.003 + lift
        height = max(top - bottom, 0.012) * (0.55 + 0.45 * min(1.0, t / 0.18) ** 0.7)
        zc = bottom + height / 2
        for j in range(m + 1):
            phi = -math.pi / 2 + 2 * math.pi * j / m  # seam under the sole
            c, s_ = math.cos(phi), math.sin(phi)
            x = cx + a * math.copysign(abs(c) ** (2 / 3.5), c)
            z = zc + height / 2 * math.copysign(abs(s_) ** (2 / 2.4), s_)
            z = max(z, bottom)
            verts.append((x, y, z))
            uvs.append((j / m * 2.5, t * 2.0))
    faces = []
    for k in range(ns - 1):
        open_slice = ts[k] >= t_open and ts[k + 1] >= t_open
        for j in range(m):
            q = [k * (m + 1) + j, k * (m + 1) + j + 1, (k + 1) * (m + 1) + j + 1, (k + 1) * (m + 1) + j]
            if open_slice and min(verts[i][2] for i in q) > wall - 0.004:
                continue  # leave the top open behind the throat
            faces.append(q)
    # Close the tip and heel with fans.
    for k in (0, ns - 1):
        centre = len(verts)
        ring = [k * (m + 1) + j for j in range(m)]
        verts.append(tuple(np.mean([verts[i] for i in ring], axis=0)))
        uvs.append((0.5, ts[k] * 2.0))
        for j in range(m):
            a_, b_ = ring[j], ring[(j + 1) % m]
            faces.append([a_, b_, centre] if k == 0 else [b_, a_, centre])
    obj = cast.mesh_object(f"Vikram.jutti_{'L' if side > 0 else 'R'}", np.array(verts), faces, B.coll, np.array(uvs), M["leather"])
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(obj.data)
    bm.free()
    gar.solidify(obj, 0.004, -1.0)
    return gar.tag(obj)


# --------------------------------------------------------------------------- turban

def turban(B, L, M):
    scalp = L["scalp"]
    c = scalp[:, :2].mean(axis=0) + np.array([0, 0.008])
    rim_z = L["brow_top"] + 0.018
    head = B.world[B.visible & (np.abs(B.world[:, 2] - rim_z) < 0.01) & (B.weights("Head") > 0.5)]
    rx = np.abs(head[:, 0] - c[0]).max() + 0.011
    ry = np.abs(head[:, 1] - c[1]).max() + 0.011
    top = L["top"]
    pieces = []
    wraps = 8
    for i in range(wraps):
        family = i % 2
        k = i / (wraps - 1)
        n = 120
        th = np.linspace(0, 2 * np.pi, n, endpoint=False)
        bulge = 1.0 + 0.075 * math.sin(k * math.pi * 0.9) - 0.09 * k ** 2
        ax, ay = rx * bulge + 0.0015 * i, ry * bulge + 0.0013 * i
        x = c[0] + np.cos(th) * ax
        y = c[1] + np.sin(th) * ay
        front_low = rim_z + 0.004 + 0.0135 * i
        back_high = rim_z + 0.03 + 0.0105 * i
        # Back is higher than the front; alternate wraps cross diagonally (left/right rising).
        z = front_low + (back_high - front_low) * (np.sin(th) + 1) / 2
        z += (0.022 if family else -0.022) * np.cos(th) * (0.4 + 0.6 * k)
        z = np.minimum(z, top + 0.04 + 0.01 * i * 0.3)
        sag = 0.004 * np.sin(th * 5 + i)
        path = np.stack([x, y, z + sag], 1)
        path = np.vstack([path, path[:1]])
        crease = 0.024 + 0.004 * np.sin(np.linspace(0, 2 * np.pi * 7, n + 1) + i * 1.3)
        thick = np.full(n + 1, 0.0095 + 0.0015 * (i % 3))
        verts, faces, uvs = cast.sweep(path, thick, crease, 14, cap=False)
        uvs = np.stack([uvs[:, 1] / 0.22, uvs[:, 0]], 1)
        obj = cast.mesh_object(f"Vikram.turban_wrap_{i:02d}", verts, faces, B.coll, uvs, M["turban"])
        obj[ROLE] = "groom"
        pieces.append(obj)
    # Crown: a squashed dome closing the top.
    crown_z = rim_z + 0.03 + 0.0105 * (wraps - 1) + 0.008
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=40, v_segments=20, radius=1.0)
    for v in bm.verts:
        v.co = Vector((c[0] + v.co.x * (rx * 0.95 + 0.012), c[1] + v.co.y * (ry * 0.95 + 0.012),
                       max(crown_z - 0.035 + v.co.z * 0.075, rim_z + 0.02)))
    mesh = bpy.data.meshes.new("Vikram.turban_crown")
    bm.to_mesh(mesh)
    bm.free()
    uv = mesh.uv_layers.new(name="UVMap")
    for loop in mesh.loops:
        co = mesh.vertices[loop.vertex_index].co
        uv.data[loop.index].uv = (co.x * 4, co.y * 4)
    for p in mesh.polygons:
        p.use_smooth = True
    mesh.materials.append(M["turban"])
    crown = bpy.data.objects.new("Vikram.turban_crown", mesh)
    B.coll.objects.link(crown)
    crown[ROLE] = "groom"
    pieces.append(crown)
    # Bronze medallion on the front-left (the character's left is +X).
    a = math.radians(-62)
    direction = np.array([math.cos(a), math.sin(a), 0.0])
    bpy.context.view_layer.update()
    wraps_bvh = [gar.object_bvh(p) for p in pieces]
    origin = np.array([c[0], c[1], rim_z + 0.055]) + direction * 0.5
    pos, nrm = gar.surface_point(wraps_bvh, origin, -direction, 0.004)
    if pos is None:
        pos, nrm = origin - direction * 0.38, direction
    facing = direction * 0.6 + np.array(nrm) * 0.4
    pieces.append(gar.medallion_mesh("Vikram.turban_medallion", pos, tuple(facing / np.linalg.norm(facing)), 0.03, M["brass"], B.coll))
    pieces[-1][ROLE] = "groom"
    return pieces, rim_z, c, rx, ry


# --------------------------------------------------------------------------- groom

def scalp_hair(B, L, rim_z):
    """Short dark hair under the turban: scalp, the back of the head down to the nape, and sideburns
    in front of the ears that join the beard."""
    w = B.world
    mouth, _, ear_x = character.face_frame(L)
    ears = L["ears"]
    ear_y = float(ears[:, 1].mean())
    ear_bottom = float(ears[:, 2].min())
    z, y = w[:, 2], w[:, 1]
    ax = np.abs(w[:, 0] - mouth[0])
    head = B.weights("Head", "Neck") > 0.3
    behind = y > ear_y + 0.012
    nape_line = ear_bottom - 0.03 - 0.012 * np.clip(1 - ax / ear_x, 0, 1)
    back = behind & (z > nape_line) & head
    side = (ax > ear_x - 0.02) & (y < ear_y + 0.012) & (y > ear_y - 0.032) & (z > ear_bottom + 0.005) & (z < rim_z)
    hair = (B.group("scalp") | back | side) & B.visible & (z < rim_z + 0.02) & ~B.group("ears")
    return hair.astype(np.float64)


def moustache(B, L, M):
    """Black moustache with ends curled up past the lip corners."""
    mouth, _, _ = character.face_frame(L)
    lips = L["lips"]
    half = float(np.abs(lips[:, 0] - mouth[0]).max())
    top_lip = float(mouth[2] + 0.0075)
    n = 41
    path = []
    for i in range(n):
        u = -1 + 2 * i / (n - 1)
        a = abs(u)
        x = mouth[0] + u * (half + 0.009)
        zz = top_lip + 0.0035 - 0.0045 * a ** 2 + 0.013 * max(0.0, a - 0.82) ** 1.6 * 9
        p, _ = gar.surface_point([B.bvh], (x, -1.0, zz), (0, 1, 0), 0.0035)
        if p is None:
            continue
        if a > 0.85:
            p = p + np.array([u * 0.004, -0.002, 0.003]) * (a - 0.85) / 0.15
        path.append(p)
    path = np.array(path)
    for _ in range(4):
        path[1:-1] = (path[:-2] + 2 * path[1:-1] + path[2:]) / 4
    u = np.linspace(-1, 1, len(path))
    prof = np.clip(1.0 - (np.abs(u) - 0.45) ** 2 * 3.2, 0.12, 1.0) * (0.78 + 0.22 * np.clip(np.abs(u) / 0.25, 0, 1))
    ra = 0.0052 * prof + 0.0005  # vertical
    rb = 0.0032 * prof + 0.0004  # depth
    verts, faces, uvs = cast.sweep(path, ra, rb, 12, up_hint=(0, -1, 0))
    obj = cast.mesh_object("Vikram.moustache", verts, faces, B.coll, uvs * [1, 12], M["hair"])
    obj[ROLE] = "groom"
    return [obj]


def hair_cap_and_curls(B, L, M, rim_z, c, rx, ry):
    curls = []
    for th in np.linspace(math.radians(32), math.radians(148), 11):
        back = max(0.0, math.sin(th)) ** 2
        base_out = np.array([math.cos(th), math.sin(th), 0.0])
        start = np.array([c[0] + base_out[0] * rx * 0.97, c[1] + base_out[1] * ry * 0.97, rim_z - 0.002])
        length = 0.04 + 0.075 * back + 0.015 * RNG.random()
        pts = []
        for s in np.linspace(0, 1, 20):
            probe = start + np.array([0, 0, -length * s])
            hit, _ = gar.surface_point([B.bvh], probe + base_out * 0.2, -base_out, 0.0025 + 0.002 * s)
            p = hit if hit is not None else probe + base_out * 0.01
            wave = np.cross(base_out, [0, 0, 1]) * 0.006 * math.sin(s * math.pi * 2.2 + th * 3)
            pts.append(p + wave + base_out * 0.003 * math.sin(s * math.pi * 2.2 + 1))
        path = np.array(pts)
        width = np.linspace(0.03, 0.007, len(path)) * (1.0 + 0.25 * back)
        across = np.tile(np.cross([0, 0, 1.0], base_out), (len(path), 1))
        v, f, u = cast.ribbon(path, width, across)
        obj = cast.mesh_object(f"Vikram.lock_{len(curls):02d}", v, f, B.coll, u * [1, 8], M["hair"])
        gar.solidify(obj, 0.003)
        obj[ROLE] = "groom"
        curls.append(obj)
    return curls


def covered_skin(B, L):
    w = B.world
    ankle = L["ankle_z"]
    covered = (w[:, 2] < L["neck_base_z"] - 0.03) & (w[:, 2] > ankle + 0.05) & (B.hands() < 0.2)
    covered |= (B.feet() > 0.4) & (w[:, 2] < ankle - 0.032)  # inside the juttis
    return covered


# --------------------------------------------------------------------------- outfit

def dress(B, L):
    M = materials()
    bodice = bodice_and_sleeves(B, L, M)
    hem_z_outer = L["knee_z"] - 0.11
    outer, _ = gar.skirt(B, L, "Vikram.angarkha_skirt", hem_z_outer, 0.36, 13, 0.03, 0.0, 0.03, M["indigo"], RNG)
    inner, _ = gar.skirt(B, L, "Vikram.angarkha_underskirt", hem_z_outer - 0.07, 0.38, 11, 0.026, 1.3, 0.03, M["indigo"], RNG)
    bpy.context.view_layer.update()
    bodice_bvh = gar.object_bvh(bodice)
    skirt_bvh = gar.object_bvh(outer)
    garments = [bodice, outer, inner]
    garments += collar_and_cuffs(B, L, M, bodice)
    garments += wrap_trim(B, L, M, bodice_bvh)
    belt_pieces = belt(B, L, M)
    garments += belt_pieces
    bpy.context.view_layer.update()
    garments += sash(B, L, M, [bodice_bvh, skirt_bvh, gar.object_bvh(belt_pieces[0])])
    garments += dhoti(B, L, M)
    garments += juttis(B, L, M)
    turban_pieces, rim_z, c, rx, ry = turban(B, L, M)
    groom_paint = np.maximum(character.beard_mask(B, L), scalp_hair(B, L, rim_z))
    character.paint_into_skin(B, [dict(weight=groom_paint, rgb=(0.028, 0.022, 0.019), opacity=0.94, blur=7, stipple=True)])
    stache = moustache(B, L, M)
    hair = hair_cap_and_curls(B, L, M, rim_z, c, rx, ry)
    character.hide_skin(B, covered_skin(B, L))
    log(len(garments), "garment pieces,", len(turban_pieces), "turban pieces,", len(hair), "locks")
    overrides = {s.name: gar.skirt_weights(s["skirt_top_z"], s["skirt_hem_z"]) for s in (outer, inner)}
    return character.outfit(garments, head=turban_pieces + hair, face=stache, overrides=overrides)
