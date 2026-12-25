"""Story props for Chapter 1 "भूत की बही" (metres, Z up; the front of a prop looks towards -Y).

Each builder returns the objects of one prop, built at the origin of an empty scene.  They are exported by
export_roughcut_unity.py (`--props`), which calls `PROPS` below.  To look at them without exporting:

    blender --background --factory-startup --python-exit-code 1 --python Blender/tools/chapter1_props.py -- <out.png> [prop ...]
"""

import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import story_kit as SK  # noqa: E402

TAU = math.tau


def _materials():
    m = SK.mat
    return dict(
        leaf=m('Prop | sal leaf', (.20, .26, .07), .7),
        leaf_dark=m('Prop | sal leaf rib', (.12, .15, .04), .75),
        jalebi=m('Prop | jalebi', (.90, .33, .03), .25),
        string=m('Prop | jute string', (.45, .34, .18), .9),
        cover=m('Prop | ledger red cloth', (.42, .035, .03), .85),
        page=m('Prop | ledger paper', (.80, .69, .47), .9),
        ink=m('Prop | ink', (.05, .035, .03), .7),
        red_ink=m('Prop | red ink', (.65, .04, .03), .7),
        wood=m('Prop | weathered boat wood', (.24, .15, .085), .85),
        wood_dark=m('Prop | wet boat wood', (.12, .075, .045), .6),
        wood_cut=m('Prop | fresh cut wood', (.78, .56, .30), .8),
        slit=m('Prop | saw cut', (.012, .008, .006), 1.),
        brick=m('Prop | altar brick', (.42, .13, .06), .9),
        lime=m('Prop | rangoli lime', (.85, .80, .70), .9),
        soot=m('Prop | soot', (.02, .017, .015), 1.),
        log=m('Prop | fire log', (.10, .055, .03), .95),
        flame=m('Prop | flame orange', (1., .28, .03), .6, emit=6.),
        flame_core=m('Prop | flame core', (1., .72, .18), .6, emit=9.),
        brass=m('Prop | brass', (.72, .46, .14), .28, metal=1.),
        bark=m('Prop | hollow bark', (.115, .066, .042), .95),
        hole=m('Prop | hollow dark', (.004, .004, .005), 1.),
        oil=m('Prop | mustard oil sheen', (.20, .12, .02), .06),
        thread=m('Prop | red thread', (.62, .03, .02), .85),
        glow=m('Prop | hollow green glow', (.16, .85, .30), .6, emit=2.2),
        glow_core=m('Prop | hollow green core', (.55, 1., .60), .6, emit=4.),
        bundle=m('Prop | bundle cotton', (.62, .42, .13), .95),
        bundle_patch=m('Prop | bundle patch cotton', (.12, .20, .34), .95),
        hide=m('Prop | buffalo hide', (.040, .036, .038), .55),
        hide_light=m('Prop | buffalo hide, dusty', (.085, .075, .070), .75),
        horn=m('Prop | buffalo horn', (.11, .095, .08), .45),
        muzzle=m('Prop | buffalo muzzle', (.022, .018, .018), .3),
        eye=m('Prop | buffalo eye', (.02, .012, .008), .08),
        stone=m('Prop | ghat stone', (.22, .23, .245), .92),
        stone_dark=m('Prop | ghat stone joint', (.075, .080, .087), 1.),
        white=m('Prop | buffalo tail tip', (.62, .58, .50), .9),
    )


def _collection():
    return bpy.context.scene.collection


# ------------------------------------------------------------------------------------------ jalebis


def _jalebi(b, centre, m, size=.026, tilt=0., spin=0.):
    points = []
    for i in range(34):
        t = i / 33
        a, r = spin + t * TAU * 2.6, size * (.22 + .78 * t)
        x, y = r * math.cos(a), r * math.sin(a)
        points.append((centre[0] + x, centre[1] + y * math.cos(tilt),
                       centre[2] + y * math.sin(tilt) + .002 * math.sin(a * 3)))
    b.tube(points, .0042, m['jalebi'], sides=6)


def _dona(b, m):
    sides = 28

    def wall(u, v):
        a = TAU * u
        r = .034 + .046 * v ** .7 + .004 * v * math.sin(a * 6)
        return r * math.cos(a), r * math.sin(a), .048 * v ** 1.3 + .004 * v * math.cos(a * 5)
    b.surface(sides, 6, wall, m['leaf'])
    b.ellipsoid((0, 0, .002), (.036, .036, .003), m['leaf_dark'], rings=4, sides=sides)
    for i in range(6):
        a = TAU * i / 6
        b.tube([(.034 * math.cos(a), .034 * math.sin(a), .003), (.062 * math.cos(a), .062 * math.sin(a), .020),
                (.082 * math.cos(a), .082 * math.sin(a), .050)], .0012, m['leaf_dark'], sides=4)
    rng = random.Random(4)
    for i in range(6):
        a = TAU * i / 5
        r = .032 if i < 5 else 0
        _jalebi(b, (r * math.cos(a), r * math.sin(a), .050 + (.017 if i == 5 else .005 * (i % 2))), m,
                size=.030, tilt=rng.uniform(-.35, .35), spin=rng.uniform(0, TAU))


def jalebi_dona():
    m, b = _materials(), SK.MeshBuilder()
    _dona(b, m)
    return [b.build('Jalebi dona', _collection(), solidify=.0012)]


def jalebi_dona_string():
    """The dona on a string: three strands to one cord that runs 2.6 m straight up."""
    m, b = _materials(), SK.MeshBuilder()
    _dona(b, m)
    for i in range(3):
        a = TAU * i / 3 + .4
        b.tube([(.080 * math.cos(a), .080 * math.sin(a), .047), (0, 0, .21)], .0014, m['string'], sides=5)
    b.tube([(0, 0, .205), (.004, .002, .9), (0, 0, 2.6)], .0022, m['string'], sides=6)
    return [b.build('Jalebi dona on a string', _collection())]


# ------------------------------------------------------------------------------------------ ledger and seal


def ledger():
    """The open bahi: red cloth cover, two pages of numbered lines, most of them crossed in red (38 of 41)."""
    m, b = _materials(), SK.MeshBuilder()
    b.box((.40, .29, .004), (0, 0, .002), m['cover'])
    b.tube([(0, -.145, .004), (0, .145, .004)], .007, m['cover'], sides=10)
    for s in (-1, 1):
        def sheet(u, v, s=s):
            x = u * .188
            return s * (.004 + x), -.135 + .27 * v, .006 + .013 * math.sin(min(1., u * 1.15) * math.pi) ** .8 * (1 - .35 * u)
        b.surface(14, 2, sheet, m['page'])
        for row in range(11):
            y = .118 - row * .0225
            for seg in range(3):  # writing: broken strokes that follow the page curve
                x0, x1 = .030 + seg * .040, .030 + seg * .040 + (.034 if (row + seg) % 4 else .022)
                pts = [Vector(sheet(x / .188, .5)) for x in (x0, (x0 + x1) / 2, x1)]
                b.tube([(p.x, y, p.z + .0008) for p in pts], .0011, m['ink'], sides=4)
            x = .165
            z = sheet(x / .188, .5)[2] + .0010
            right = (row, s) in ((2, -1), (6, -1), (4, 1))
            if right:
                b.tube([(s * (x - .005), y, z), (s * x, y - .005, z), (s * (x + .008), y + .007, z)], .0012, m['ink'], sides=4)
            else:
                for d in (-1, 1):
                    b.tube([(s * x - .006, y - .006 * d, z), (s * x + .006, y + .006 * d, z)], .0012, m['red_ink'], sides=4)
    return [b.build('Ghost ledger', _collection())]


def royal_seal():
    m, b = _materials(), SK.MeshBuilder()
    b.lathe([(.0, 0), (.026, 0), (.027, .004), (.026, .010), (.012, .016), (.008, .028), (.011, .040), (.016, .052),
             (.015, .062), (.007, .069), (.0, .071)], m['brass'], sides=28)
    return [b.build('Royal seal', _collection())]


def red_thread():
    """The other half of the broken thread, laid as a loose 11 cm curl."""
    m, b = _materials(), SK.MeshBuilder()
    path = SK.spline([(-.05, 0, .002), (-.02, .014, .003), (.01, -.008, .002), (.035, .010, .003), (.055, .002, .002)], 6)
    b.tube(path, .0016, m['thread'], sides=6)
    for k in (-1, 0, 1):
        b.tube([(.054, .002, .002), (.062, .002 + .005 * k, .003 + .002 * k)], .0007, m['thread'], sides=4)
    return [b.build('Red thread piece', _collection())]


# ------------------------------------------------------------------------------------------ the sawn boat


def cut_plank():
    """One bottom plank (1.3 m along X) with a dead-straight saw cut: pale, clean edges and no rot."""
    m, b = _materials(), SK.MeshBuilder()
    length, width, thick, gap = 1.3, .24, .032, .012
    side = (width - gap) / 2
    for s in (-1, 1):
        b.box((length, side, thick), (0, s * (gap + side) / 2, thick / 2), m['wood'])
        b.box((length * .72, .011, thick * 1.02), (0, s * (gap / 2 + .0055), thick / 2 + .0008), m['wood_cut'])
    for s in (-1, 1):  # the cut stops short of both ends
        b.box((length * .14, gap, thick), (s * length * .43, 0, thick / 2), m['wood'])
    b.box((length * .72, gap, .004), (0, 0, .003), m['slit'])
    rng = random.Random(9)
    for i in range(34):  # saw tooth marks across the pale edges
        x = -length * .355 + i * length * .71 / 33
        for s in (-1, 1):
            b.box((.0015, .010, .001), (x, s * (gap / 2 + .0058), thick * 1.02 + .0012), m['wood_dark'], yaw=.35 + rng.uniform(-.06, .06))
    for x in (-.58, .58):
        for y in (-.075, .075):
            b.ellipsoid((x, y, thick), (.007, .007, .003), m['wood_dark'], rings=5, sides=10)
    return [b.build('Sawn boat plank', _collection())]


def gopal_boat():
    """Gopal's boat, 4.6 m along Y, upright on its keel at Z = 0; the saw cut shows on the bottom (starboard side)."""
    m, b = _materials(), SK.MeshBuilder()
    lift = .10
    stations = [(-2.3, .03, .60), (-1.95, .22, .54), (-1.5, .40, .51), (-.75, .54, .50), (0, .56, .50), (.75, .54, .50),
                (1.5, .40, .51), (1.95, .22, .54), (2.3, .03, .60)]

    def ring(y, w, top, inset=0.):
        w, base = max(.005, w - inset), inset
        half = [(0, -.10 + base), (w * .40, -.045 + base), (w * .72, .05 + base), (w * .92, .26), (w, top)]
        return [(-x, y, z + lift) for x, z in reversed(half[1:])] + [(x, y, z + lift) for x, z in half]
    for inset, material in ((0., m['wood']), (.028, m['wood_dark'])):
        rings = [ring(*s, inset=inset) for s in stations]
        n = len(rings[0])
        verts = [p for r in rings for p in r]
        faces = [(i * n + j, i * n + j + 1, (i + 1) * n + j + 1, (i + 1) * n + j)
                 for i in range(len(rings) - 1) for j in range(n - 1)]
        b.add(verts, faces, material)
    for k in (0, 1, 2, 3, 5, 6, 7, 8):  # strakes and gunwale
        b.tube(SK.spline([ring(*s)[k] for s in stations], 4), .024 if k in (0, 8) else .011, m['wood_dark'], sides=6)
    b.tube([(0, y, -.10 + lift) for y in (-2.0, 0, 2.0)], .022, m['wood_dark'], sides=6)  # keel
    for y in (-1.2, -.3, 1.0):  # seats
        w = .47 if abs(y) < 1.1 else .42
        b.box((w * 2, .24, .035), (0, y, .33 + lift), m['wood'])
    slope = math.atan2(.095, .56 * .32)
    centre = Vector((.56 * .56, 0, .0025 + lift))
    down = Vector((math.sin(slope), 0, -math.cos(slope)))
    b.box((.060, 1.22, .006), tuple(centre + down * .003), m['wood_cut'], tilt=(0, -slope))
    b.box((.014, 1.16, .006), tuple(centre + down * .0062), m['slit'], tilt=(0, -slope))
    return [b.build('Gopal boat', _collection())]


# ------------------------------------------------------------------------------------------ the fire altar


def _flame(b, base, height, width, material, lean, phase):
    stations = []
    for i in range(9):
        t = i / 8
        r = width * (.55 + .9 * t) * (1 - t) ** .8 + .0015
        stations.append(((base[0] + lean[0] * t * t + .02 * math.sin(phase + t * 5), base[1] + lean[1] * t * t,
                          base[2] + height * t), r, r * .8))
    b.loft(stations, material, sides=10)


def yagya_vedi():
    """The yagya altar: three brick steps with rangoli edges, crossed logs, flames, a kalash and a coin plate."""
    m, b = _materials(), SK.MeshBuilder()
    for i, size in enumerate((1.25, 1.0, .78)):
        z = .11 * i
        b.box((size, size, .11), (0, 0, z + .055), m['brick'])
        for s in (-1, 1):
            b.box((size * .96, .018, .003), (0, s * (size / 2 - .03), z + .1115), m['lime'])
            b.box((.018, size * .96, .003), (s * (size / 2 - .03), 0, z + .1115), m['lime'])
            for k in range(7):  # dots on the risers
                x = (k - 3) * size * .13
                b.ellipsoid((x, s * size / 2, z + .055), (.014, .003, .014), m['lime'], rings=5, sides=8)
                b.ellipsoid((s * size / 2, x, z + .055), (.003, .014, .014), m['lime'], rings=5, sides=8)
    b.box((.56, .56, .006), (0, 0, .332), m['soot'])
    for i in range(3):
        o = (i - 1) * .13
        b.tube([(-.25, o, .36), (.25, o + .02, .365)], .030, m['log'], sides=9)
        b.tube([(o, -.25, .41), (o + .02, .25, .405)], .028, m['log'], sides=9)
    rng = random.Random(12)
    for i in range(9):
        a = TAU * i / 9
        r = .13 if i % 2 else .07
        _flame(b, (r * math.cos(a), r * math.sin(a), .41), rng.uniform(.26, .46), .055, m['flame'],
               (-.05 * math.cos(a), -.05 * math.sin(a)), i)
    for i in range(3):
        a = TAU * i / 3 + .5
        _flame(b, (.03 * math.cos(a), .03 * math.sin(a), .42), .34 + .05 * i, .040, m['flame_core'], (0, 0), i * 2.)
    b.lathe([(.0, 0), (.045, 0), (.060, .02), (.078, .07), (.070, .115), (.040, .14), (.052, .160), (.046, .164), (.0, .150)],
            m['brass'], sides=24, centre=(.53, -.53, .11))
    b.lathe([(.0, 0), (.13, 0), (.15, .012), (.146, .014), (.125, .005), (.0, .005)], m['brass'], sides=28, centre=(-.53, -.53, .11))
    for i in range(16):
        a, r = rng.uniform(0, TAU), rng.uniform(0, .10)
        b.lathe([(.0, 0), (.015, 0), (.015, .003), (.0, .003)], m['brass'], sides=12,
                centre=(-.53 + r * math.cos(a), -.53 + r * math.sin(a), .117 + .003 * (i % 4)))
    return [b.build('Yagya altar', _collection())]


# ------------------------------------------------------------------------------------------ the hollow


def _hollow(glow):
    """A knot-hole that sits proud of the banyan trunk: bark lip, oil on the lower lip, a red thread in the bark."""
    m, b = _materials(), SK.MeshBuilder()
    profile = ((0., .90, .030), (.2, 1.02, -.040), (.45, 1.26, -.078), (.7, 1.58, -.050), (1., 2.05, .045))

    def lip(u, v, off=0.):
        """u: angle in turns; v: 0 at the dark mouth, 1 where the lip runs into the trunk."""
        a = TAU * u
        for (v0, s0, y0), (v1, s1, y1) in zip(profile, profile[1:]):
            if v <= v1:
                t = (v - v0) / (v1 - v0)
                t = t * t * (3 - 2 * t)
                scale, y = s0 + (s1 - s0) * t, y0 + (y1 - y0) * t
                break
        wob = 1 + .06 * math.sin(3 * a + .7) + .035 * math.sin(7 * a)
        x = .150 * wob * scale * math.cos(a)
        z = .265 * wob * (1 + (scale - 1) * .62) * math.sin(a)
        ridge = .010 * math.sin(a * 13 + v * 5) + .006 * math.sin(a * 29 + v * 9)
        return x, y + ridge * min(1., v * 3) + x * x * .9 * v - off, z
    b.surface(96, 18, lip, m['bark'])
    # The dark inside is a closed, flattened body: build() orients loose flat faces at random, and Unity drops back faces.
    b.ellipsoid((0, .040, 0), (.160, .022, .285), m['glow'] if glow else m['hole'], rings=16, sides=40)
    if glow:
        b.ellipsoid((0, .026, -.03), (.082, .016, .145), m['glow_core'], rings=12, sides=32)
    # Mustard oil: a wet film on the lower lip, and a few runs that follow the bark down.
    b.surface(26, 8, lambda u, v: lip(.655 + .19 * u, .06 + (.30 + .10 * math.sin(u * 17) + .06 * math.sin(u * 7)) * v,
                                      .0035), m['oil'])
    for u, end, r in ((.685, .72, .0060), (.712, .95, .0075), (.748, .80, .0055), (.776, 1., .0080), (.812, .66, .0055)):
        pts = [lip(u, .25 + (end - .25) * k / 8, .002) for k in range(9)]
        b.tube(pts, lambda t, r=r: r * (.75 + .5 * t), m['oil'], sides=8)
        b.ellipsoid(pts[-1], (r * 1.35, r * 1.1, r * 1.8), m['oil'], rings=7, sides=10)
    snag = SK.spline([lip(.085, .30, .004), lip(.060, .42, .010), lip(.035, .46, .016), lip(.010, .44, .020),
                      lip(.985, .50, .024)], 7)
    b.tube(snag, .0036, m['thread'], sides=7)
    b.ellipsoid(tuple(snag[0]), (.010, .008, .007), m['thread'], rings=6, sides=10)
    last = Vector(snag[-1])
    for k in (-1, 0, 1):  # frayed, broken end
        b.tube([last, last + Vector((.009 * k, -.002, -.024 - .006 * (k == 0)))], .0015, m['thread'], sides=4)
    return [b.build('Banyan hollow glowing' if glow else 'Banyan hollow', _collection())]


def tree_hollow():
    return _hollow(False)


def tree_hollow_glow():
    return _hollow(True)


# ------------------------------------------------------------------------------------------ bundle and buffalo


def family_bundle():
    """A household tied in one cloth, with a brass lota on the side."""
    m, b = _materials(), SK.MeshBuilder()

    def cloth(u, v):
        a, t = TAU * u, v * math.pi
        fold = 1 + .05 * math.sin(a * 7) * math.sin(t) + .035 * math.sin(a * 11 + 1)
        r = .21 * math.sin(t) ** .75 * fold if 0 < v < 1 else 0
        return r * math.cos(a), r * math.sin(a) * .85, .15 - .15 * math.cos(t) + .03 * v ** 6
    b.surface(48, 16, cloth, m['bundle'])
    b.ellipsoid((0, 0, .325), (.045, .040, .030), m['bundle'], rings=8, sides=14)
    for k, (x, y) in enumerate(((.13, .03), (-.12, .05), (.05, -.12), (-.06, -.10))):
        b.loft([((0, 0, .325), .022, .014), ((x * .5, y * .5, .372), .030, .012), ((x, y, .345 + .01 * k), .012, .004)],
               m['bundle_patch'] if k % 2 else m['bundle'], sides=8)
    b.box((.12, .006, .11), (.02, -.172, .13), m['bundle_patch'], tilt=(.12, 0), yaw=.1)
    b.lathe([(.0, 0), (.035, 0), (.055, .025), (.058, .055), (.036, .085), (.040, .100), (.035, .102), (.0, .090)],
            m['brass'], sides=22, centre=(.27, -.08, 0))
    return [b.build('Family bundle', _collection())]


def buffalo():
    """Lakshmi, the Halwai's buffalo: 1.36 m at the shoulder, head low, sickle horns swept back.  Faces -Y."""
    m, b = _materials(), SK.MeshBuilder()
    coat, dust = m['hide'], m['hide_light']
    run = [(.98, .98, .17, .19), (.84, 1.04, .27, .29), (.55, 1.02, .33, .36), (.12, .96, .37, .41), (-.30, .98, .34, .40),
           (-.62, 1.04, .27, .34), (-.80, 1.06, .20, .26)]
    b.loft([((0, y, z), rx, ry) for y, z, rx, ry in run], coat, sides=26)
    b.ellipsoid((0, -.45, 1.27), (.17, .30, .12), coat, rings=10, sides=16)
    b.ellipsoid((0, .74, 1.24), (.20, .24, .10), coat, rings=8, sides=14)
    b.ellipsoid((0, .10, .70), (.29, .58, .20), dust, rings=10, sides=20)
    for s in (-1, 1):
        b.ellipsoid((s * .22, -.44, .98), (.14, .24, .28), coat, rot=(-.1, 0, 0), rings=10, sides=14)
        b.ellipsoid((s * .24, .66, 1.00), (.16, .27, .30), coat, rot=(.2, 0, 0), rings=10, sides=14)
    b.loft([((0, -.74, 1.06), .175, .24), ((0, -.96, 1.05), .150, .20), ((0, -1.14, 1.04), .125, .165)], coat, sides=18)
    b.loft([((0, -1.08, 1.08), .120, .135), ((0, -1.22, 1.02), .128, .145), ((0, -1.38, .90), .098, .125),
            ((0, -1.52, .78), .082, .100), ((0, -1.58, .73), .076, .080)], coat, sides=18)
    b.ellipsoid((0, -1.60, .715), (.088, .062, .062), m['muzzle'], rings=8, sides=16)
    b.tube([(-.055, -1.652, .690), (0, -1.660, .684), (.055, -1.652, .690)], .004, coat, sides=4)
    for s in (-1, 1):
        b.ellipsoid((s * .036, -1.652, .725), (.014, .012, .012), coat, rings=6, sides=10)
        b.ellipsoid((s * .112, -1.250, 1.035), (.024, .030, .022), dust, rings=8, sides=12)
        b.ellipsoid((s * .122, -1.262, 1.036), (.015, .018, .016), m['eye'], rings=8, sides=12)
        b.ellipsoid((s * .215, -1.09, 1.02), (.100, .038, .052), coat, rot=(0, s * .35, s * .35), rings=8, sides=12)
        curve = SK.spline([(s * .085, -1.13, 1.17), (s * .215, -1.06, 1.20), (s * .335, -.92, 1.21), (s * .345, -.76, 1.28),
                           (s * .245, -.70, 1.385)], 7)
        stations = [(p, .062 * (1 - .86 * (i / (len(curve) - 1)) ** 1.2), .042 * (1 - .80 * (i / (len(curve) - 1)) ** 1.2))
                    for i, p in enumerate(curve)]
        b.loft(stations, m['horn'], sides=10)
    for x, y, front in ((.20, -.50, True), (-.20, -.50, True), (.22, .70, False), (-.22, .70, False)):
        if front:
            pts = [(x, y, .92), (x, y, .66), (x, y - .01, .44), (x, y, .24), (x, y, .08)]
            radii = [(.120, .110), (.080, .074), (.056, .058), (.044, .046), (.052, .054)]
        else:
            pts = [(x, y - .06, .92), (x, y - .12, .66), (x, y - .02, .45), (x, y - .04, .24), (x, y, .08)]
            radii = [(.160, .130), (.098, .086), (.056, .060), (.045, .047), (.052, .054)]
        b.loft([(p, r[0], r[1]) for p, r in zip(pts, radii)], coat, sides=14)
        for dx in (-.018, .018):
            b.ellipsoid((x + dx, y - .012, .036), (.026, .055, .038), m['horn'], rings=8, sides=12)
    tail = SK.spline([(0, .97, 1.10), (0, 1.08, 1.00), (.02, 1.10, .72), (.03, 1.07, .46)], 6)
    b.tube(tail, lambda t: .022 * (1 - .6 * t), coat, sides=8)
    b.ellipsoid((.03, 1.07, .36), (.030, .032, .12), m['white'], rings=8, sides=12)
    return [b.build('Lakshmi buffalo', _collection())]


def ghat_riser():
    """The top riser of the ghat steps, which SET_Town leaves open: one course of stone blocks, 0.42 m high."""
    m, b = _materials(), SK.MeshBuilder()
    b.box((36, .08, .41), (0, .03, -.215), m['stone_dark'])
    x, k = -18., 0
    while x < 18:
        wide = 1.15 + .55 * abs(math.sin(k * 2.3 + .4))
        b.box((wide - .018, .10, .405), (x + wide / 2, .004 * math.sin(k * 5.1), -.205), m['stone'])
        x, k = x + wide, k + 1
    return [b.build('Ghat top riser', _collection())]


PROPS = {
    'jalebi_dona': (jalebi_dona, 'Leaf bowl of jalebis (16 cm); origin at the bottom centre.'),
    'jalebi_dona_string': (jalebi_dona_string, 'The same dona on a string that runs 2.6 m up (SC01_SH05).'),
    'ledger': (ledger, 'The ghost ledger, open: 41 lines, 38 crossed in red. Lies flat, top edge towards Blender +Y.'),
    'royal_seal': (royal_seal, 'Vikram\'s brass seal, 7 cm, standing on its face.'),
    'red_thread': (red_thread, 'The other half of the broken red thread (11 cm).'),
    'cut_plank': (cut_plank, 'Boat plank 1.3 m along Blender X with a dead-straight saw cut; lies flat.'),
    'gopal_boat': (gopal_boat, 'Gopal\'s boat, 4.6 m along Blender Y, keel at the origin; saw cut under the bottom, +X side.'),
    'yagya_vedi': (yagya_vedi, 'Three-step fire altar 1.25 m wide with flames, kalash and coin plate.'),
    'tree_hollow': (tree_hollow, 'Hollow of the banyan with oil and a broken red thread; front faces Blender -Y, origin at its centre.'),
    'tree_hollow_glow': (tree_hollow_glow, 'The same hollow with the pale green glow inside.'),
    'family_bundle': (family_bundle, 'Gopal\'s household bundle (0.42 m) with a lota.'),
    'ghat_riser': (ghat_riser, 'Top riser of the ghat, 36 m along Blender X; origin at the quay edge, top at z 0.'),
    'buffalo': (buffalo, 'Lakshmi the buffalo, 2.7 m long, faces Blender -Y; origin on the ground at mid-body.'),
}


def _preview(path, only=()):
    """The named props (default all) in one picture, each scaled to about the same size."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    for i, (name, (builder, _)) in enumerate((k, v) for k, v in PROPS.items() if not only or k in only):
        for obj in builder():
            box = [Vector(c) for c in obj.bound_box]
            if name == 'jalebi_dona_string':
                box = [Vector((c.x, c.y, min(c.z, .3))) for c in box]
            size = max(max(c[k] for c in box) - min(c[k] for c in box) for k in range(3))
            centre = sum(box, Vector()) / 8
            obj.scale = (1.5 / size,) * 3
            flip = name == 'gopal_boat'
            obj.rotation_euler = (0, math.pi, .9) if flip else (.75, 0, 0) if name in ('ledger', 'cut_plank', 'red_thread', 'jalebi_dona') else (0, 0, .5)
            bpy.context.view_layer.update()
            obj.location = Vector(((i % 4) * 2.1, 0, -(i // 4) * 2.1)) - obj.matrix_world.to_3x3() @ centre
    rows = math.ceil((len(only) or len(PROPS)) / 4)
    SK.stage(scene, 840, 230 * rows, 8, 1.1)
    SK.lamp(scene, 'Key', (0, -9, 6), (3, 0, -2), 1600, size=5)
    cam = SK.camera(scene, 'Preview', (3.15, -17, 1.05 - 1.05 * rows), (3.15, 0, 1.05 - 1.05 * rows), 68)
    SK.render(scene, cam, path)


if __name__ == '__main__' and '--' in sys.argv:
    _args = sys.argv[sys.argv.index('--') + 1:]
    _preview(_args[0], _args[1:])
