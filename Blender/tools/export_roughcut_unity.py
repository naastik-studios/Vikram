"""Export the Chapter 1 rough-cut sets, secondary cast and story props to Unity.

Run from the repository root (see AGENTS.md for the Blender path):

    blender --background --factory-startup --python-exit-code 1 \
        --python Blender/tools/export_roughcut_unity.py -- [--sets Palace Smashan Sharan Town] \
        [--cast all | Halwai Nandu ...] [--props] [--only-json]

With no options everything is exported. Each source .blend is opened read-only (nothing is saved).

Output, under Unity/Assets/Art/E01/RoughCut/:

* Sets/SET_<Set>.fbx   set geometry (modifiers applied, instanced meshes kept shared, placeholders skipped),
                       one empty per Blender collection, plus the E01_Axis_* calibration empties.
* Sets/SET_<Set>.json  marks, cameras, lights and the material palette, all in Unity coordinates.
* Cast/<Id>/<Id>.fbx   rest-pose skinned character (rig + meshes + shape keys) and <Id>_Materials.json.
* Props/<Id>/<Id>.fbx  static props (horse, reed boat, documents) and <Id>_Materials.json (+ Textures/).
* Cast/Cast_Export.json  what was exported: bones, humanoid bone map, height, shape keys, notes.

Unity coordinates: Unity = (Blender x, Blender z, Blender y), i.e. +X east, +Y up, +Z north, metres.
That is the same convention as export_e01_unity_sightlines.UNITY_BASIS (a proper change of handedness,
not a mirror). Directions are exported as Unity forward/up vectors; Quaternion.LookRotation(forward, up)
gives the Unity rotation. For cameras forward is the view direction; for marks it is the empty's local +Y
(Blender's convention for these sets is that a standing figure faces the empty's -Y only by accident, so
use the rough cut's face targets instead of mark rotations unless a mark says otherwise).
"""

import argparse
import json
import math
from pathlib import Path
import re
import shutil
import sys

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parents[2]
BLENDER = ROOT / 'Blender'
OUTPUT = ROOT / 'Unity/Assets/Art/E01/RoughCut'
UNITY_BASIS = Matrix(((1, 0, 0), (0, 0, 1), (0, 1, 0)))
GEOMETRY_TYPES = {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'}
SKIP_COLLECTIONS = ('PLACEHOLDER', 'Story marks', 'Cameras', 'Lights')

# ------------------------------------------------------------------------------------------------ sets

SETS = {
    'Palace': dict(frames={'morning': 1, 'evening': 2}, export_frame=2),
    'Smashan': dict(frames={'night': 1}, export_frame=1),
    'Sharan': dict(frames={'night': 1}, export_frame=1),
    'Town': dict(frames={'day': 1}, export_frame=1),
}

# Rough-cut mark ids that are not plain manifest keys: id -> Blender object name (or a callable source).
MARK_ALIASES = {
    'Palace': {'darbar': 'MARK | Darbar — crowd standing zone'},
    'Smashan': {
        'horse': 'MARK | Horse (outside the entrance)',
        'trunk': 'MARK | Banyan trunk',
        'cloth': 'MARK | Cloth lifts here',
        'heels': 'MARK | Heels',
        'carry': 'MARK | Vikram carries Betal here',
        'chabutra': 'MARK | Betal seat on chabutra',
        'root_seat': 'MARK | Betal seat on root (last scene)',
        'branch': 'MARK | Betal seat on low branch',
    },
    'Sharan': {
        'gopal_seat': 'SEAT 03 | Gopal (third on the list)',
        'mausi': 'MARK | Mausi sits beside Gopal',
        'board': 'MARK | Betal writes the list',
        'sailor_a': 'MARK | Sailor A writes the list',
        'sailor_b': 'MARK | Sailor B writes the list',
        'nandu': 'MARK | Nandu stands and tells everyone',
        'hut_door': 'MARK | Hut door (Vikram sets Betal down before it)',
        'veranda': 'MARK | Vikram sets Betal down on the veranda',
        'path_foot': 'MARK | Vikram starts the climb (foot of the path)',
    },
    'Town': {
        'halwai_roof_eye': 'MARK | Halwai roof eye (sees the ghat)',
        'halwai_parapet': 'MARK | Halwai west-parapet stance (looks down at the cattle place)',
        'oil_jar': 'MARK | Oil jar the Halwai saw floating',
        'front_roof_boy': 'MARK | Front roof — the boy who shouted',
        'cattle_place': 'MARK | Cattle place (where the neighbour unties the cattle)',
        'gate': 'MARK | Gate — lifting gate position (फाटक)',
        'ghat_top': 'MARK | Ghat top step centre (map origin)',
        'mandi_ridge': 'MARK | Mandi roof ridge (hides the gate from the Halwai roof)',
        'refuge_floor': 'MARK | Refuge floor zone (keep clear)',
    },
}

MARK_NOTES = {
    ('Smashan', 'heels'): "The hanging heels; Betal sits on the low branch above them (mark 'branch').",
    ('Palace', 'darbar'): "Alias of 'crowd' (centre of the darbar crowd standing zone).",
    ('Palace', 'window'): "The ghat window: position of the fixed 'window' camera, for face targets.",
    ('Sharan', 'seats'): "Centre of the 14 seats; the individual seats are seat_01 .. seat_14 (seat_03 is Gopal's).",
}

# ------------------------------------------------------------------------------------------------ cast

# id, source blend (relative to Blender/), collection, notes
CAST = [
    ('Guard', 'Characters/Sahayak_Pahredar/Sahayak_Pahredar.blend', 'CH_SahayakPahredar_Court',
     'Palace guard, court dress (default for the rough cut).'),
    ('Guard_Duty', 'Characters/Sahayak_Pahredar/Sahayak_Pahredar.blend', 'CH_SahayakPahredar',
     'Same guard in duty dress (tall headgear / spear: the bounds include it).'),
    ('Clerk', 'Characters/Sahayak_Darbari_Munshi/Sahayak_Darbari_Munshi.blend', 'CH_SahayakDarbariMunshi',
     'Court scribe. His slanted desk and papers are skinned to root and stay with the root.'),
    ('Halwai', 'Halwai.blend', 'CH_Halwai', 'Rooftop witness. Strand groom meshes make the file large.'),
    ('Neighbour', 'HalwaiNeighbour_Witness.blend', 'CH_HalwaiNeighbour',
     'Halwai\'s neighbour (cattle). Re-centred: the Blender rig stands at (0.46, -0.98) turned -90 deg.'),
    ('BellBoy', 'Characters/Ghanti_Ladka/Ghanti_Ladka.blend', 'CH_GhantiLadka', 'The bell boy (front roof).'),
    ('WitnessA', 'Characters/Citizen_Witnesses/Citizen_Witnesses.blend', 'CH_CitizenA', 'Citizen witness A, tall.'),
    ('WitnessB', 'Characters/Citizen_Witnesses/Citizen_Witnesses.blend', 'CH_CitizenB', 'Citizen witness B, short.'),
    ('Nandu', 'Nandu.blend', 'CH_Nandu',
     'Gatekeeper. The wrist rope pieces (Nandu_Jute *) are exported but start hidden; show them for hands_bound.'),
    ('Daughter', 'Nandu_Daughter.blend', 'CH_NanduDaughter', 'Nandu\'s daughter, child rig (rests in a T-pose).'),
    ('SailorA', 'Characters/Sailor_Assistants/Sailor_Assistants.blend', 'CH_SailorA', 'List-writing sailor A.'),
    ('SailorB', 'Characters/Sailor_Assistants/Sailor_Assistants.blend', 'CH_SailorB', 'List-writing sailor B.'),
    ('CrowdMan', 'Characters/Crowd_Kit/Crowd_Kit.blend', 'CH_CrowdMan', 'Crowd kit body.'),
    ('CrowdWoman', 'Characters/Crowd_Kit/Crowd_Kit.blend', 'CH_CrowdWoman',
     'Crowd kit body; also used for Mausi, so keep it away from Mausi in crowd shots.'),
    ('CrowdElder', 'Characters/Crowd_Kit/Crowd_Kit.blend', 'CH_CrowdElder', 'Crowd kit body.'),
    ('CrowdChild', 'Characters/Crowd_Kit/Crowd_Kit.blend', 'CH_CrowdChild', 'Crowd kit child, child rig.'),
]

# Rough-cut character ids -> exported cast ids (first one is the default).
ROUGH_CUT = {
    'Guard': ['Guard', 'Guard_Duty'],
    'Clerk': ['Clerk'],
    'Halwai': ['Halwai'],
    'Neighbour': ['Neighbour'],
    'BellBoy': ['BellBoy'],
    'Mausi': ['CrowdWoman'],
    'WitnessA': ['WitnessA'],
    'WitnessB': ['WitnessB'],
    'Nandu': ['Nandu'],
    'Daughter': ['Daughter'],
    'Sailors': ['SailorA', 'SailorB'],
    'Crowd': ['CrowdMan', 'CrowdWoman', 'CrowdElder', 'CrowdChild'],
}

# The shared cast skeleton (34 bones) -> Unity humanoid. Every secondary rig (including the 56/57-bone
# child, Halwai and Nandu rigs) keeps these names; the extra finger segments are added when present.
HUMAN_MAP = [
    ('hips', 'Hips'), ('spine', 'Spine'), ('chest', 'Chest'), ('neck', 'Neck'), ('head', 'Head'),
    ('eye.L', 'LeftEye'), ('eye.R', 'RightEye'),
    ('clavicle.L', 'LeftShoulder'), ('upper_arm.L', 'LeftUpperArm'), ('forearm.L', 'LeftLowerArm'), ('hand.L', 'LeftHand'),
    ('clavicle.R', 'RightShoulder'), ('upper_arm.R', 'RightUpperArm'), ('forearm.R', 'RightLowerArm'), ('hand.R', 'RightHand'),
    ('thigh.L', 'LeftUpperLeg'), ('shin.L', 'LeftLowerLeg'), ('foot.L', 'LeftFoot'), ('toes.L', 'LeftToes'),
    ('thigh.R', 'RightUpperLeg'), ('shin.R', 'RightLowerLeg'), ('foot.R', 'RightFoot'), ('toes.R', 'RightToes'),
]
FINGERS = [('thumb', 'Thumb'), ('finger_01', 'Index'), ('finger_02', 'Middle'), ('finger_03', 'Ring'), ('finger_04', 'Little')]
REQUIRED = ['hips', 'spine', 'chest', 'neck', 'head', 'upper_arm.L', 'forearm.L', 'hand.L', 'upper_arm.R', 'forearm.R',
            'hand.R', 'thigh.L', 'shin.L', 'foot.L', 'thigh.R', 'shin.R', 'foot.R']

# ------------------------------------------------------------------------------------------------ helpers


def slug(name):
    return re.sub('[^A-Za-z0-9]+', '_', name).strip('_') or 'x'


def v3(value):
    return [round(float(c), 5) for c in value]


def unity_point(p):
    return v3(UNITY_BASIS @ Vector(p))


def unity_dir(d):
    d = UNITY_BASIS @ Vector(d)
    return v3(d.normalized() if d.length > 1e-9 else d)


def camera_quaternion(matrix):
    """Unity rotation (x, y, z, w) of a Blender camera (looks along local -Z, up local +Y)."""
    forward = (UNITY_BASIS @ (matrix.to_3x3() @ Vector((0, 0, -1)))).normalized()
    up = (UNITY_BASIS @ (matrix.to_3x3() @ Vector((0, 1, 0)))).normalized()
    right = up.cross(forward).normalized()
    up = forward.cross(right)
    q = Matrix((right, up, forward)).transposed().to_quaternion()
    return [round(q.x, 6), round(q.y, 6), round(q.z, 6), round(q.w, 6)]


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


def open_blend(path):
    print(f'ROUGHCUT OPEN {path}', flush=True)
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)


def use_scene(scene):
    if bpy.context.window is not None:
        bpy.context.window.scene = scene
    return scene


def select_only(objects, view_layer):
    for obj in view_layer.objects:
        obj.select_set(False)
    for obj in objects:
        obj.hide_set(False, view_layer=view_layer)
        obj.hide_viewport = False
        obj.select_set(True, view_layer=view_layer)
    view_layer.objects.active = next(iter(objects))


def add_calibration(collection, parent=None):
    for key, position in {'Origin': (0, 0, 0), 'X': (1, 0, 0), 'Y': (0, 0, 1), 'Z': (0, 1, 0)}.items():
        marker = bpy.data.objects.new(f'E01_Axis_{key}', None)
        marker.location = position
        marker.parent = parent
        collection.objects.link(marker)
        yield marker


# ------------------------------------------------------------------------------------------------ materials


def _socket_color(socket, groups, depth=0):
    """A representative linear RGB for a colour socket, or None when it is a procedural pattern we cannot read."""
    if depth > 14:
        return None
    if not socket.is_linked:
        value = socket.default_value
        try:
            values = tuple(value)
        except TypeError:
            return (float(value),) * 3
        return tuple(values[:3]) if len(values) >= 3 else (values[0],) * 3
    link = socket.links[0]
    return _node_color(link.from_node, link.from_socket, groups, depth + 1)


def _named_input(node, *names, kind=None):
    for socket in node.inputs:
        if socket.name in names and socket.enabled and (kind is None or socket.type == kind):
            return socket
    return None


def _node_color(node, out, groups, depth):
    kind = node.type
    if kind == 'RGB':
        return tuple(out.default_value[:3])
    if kind == 'VALTORGB':
        elements = node.color_ramp.elements
        if out.name == 'Alpha':
            a = sum(e.color[3] for e in elements) / len(elements)
            return (a, a, a)
        # The ramp's middle is what most of the surface shows.
        return tuple(sum(e.color[i] for e in elements) / len(elements) for i in range(3))
    if kind in {'MIX', 'MIX_RGB'}:
        colour = [s for s in node.inputs if s.enabled and s.type == 'RGBA']
        if len(colour) < 2:
            return None
        factor_socket = _named_input(node, 'Factor', 'Fac')
        factor = .5
        if factor_socket is not None and not factor_socket.is_linked:
            value = factor_socket.default_value
            factor = float(value[0] if hasattr(value, '__len__') else value)
        a = _socket_color(colour[0], groups, depth)
        b = _socket_color(colour[1], groups, depth)
        if a is None or b is None:
            return a or b
        blend = getattr(node, 'blend_type', 'MIX')
        if blend == 'MULTIPLY':
            return tuple(x * (1 - factor + factor * y) for x, y in zip(a, b))
        if blend == 'ADD':
            return tuple(x + factor * y for x, y in zip(a, b))
        return tuple(x * (1 - factor) + y * factor for x, y in zip(a, b))
    if kind == 'TEX_IMAGE' and node.image is not None and node.image.size[0] > 0:
        return image_average(node.image)
    if kind in {'HUE_SAT', 'BRIGHTCONTRAST', 'GAMMA', 'CURVE_RGB', 'RGBTOBW'}:
        socket = _named_input(node, 'Color', kind='RGBA')
        return _socket_color(socket, groups, depth) if socket else None
    if kind == 'INVERT':
        socket = _named_input(node, 'Color', kind='RGBA')
        c = _socket_color(socket, groups, depth) if socket else None
        return tuple(1 - x for x in c) if c else None
    if kind == 'GROUP' and node.node_tree is not None:
        output = next((n for n in node.node_tree.nodes if n.type == 'GROUP_OUTPUT' and n.is_active_output), None)
        output = output or next((n for n in node.node_tree.nodes if n.type == 'GROUP_OUTPUT'), None)
        inner = output and next((s for s in output.inputs if s.name == out.name), None)
        if inner is None:
            return None
        return _socket_color(inner, groups + [node], depth)
    if kind == 'GROUP_INPUT' and groups:
        outer = next((s for s in groups[-1].inputs if s.name == out.name), None)
        return _socket_color(outer, groups[:-1], depth) if outer else None
    if kind == 'REROUTE':
        return _socket_color(node.inputs[0], groups, depth)
    return None


_image_cache = {}


def image_average(image):
    if image.name in _image_cache:
        return _image_cache[image.name]
    try:
        pixels = list(image.pixels[:])
        step = max(4, (len(pixels) // 4 // 4096) * 4)
        samples = [pixels[i:i + 3] for i in range(0, len(pixels) - 3, step)]
        colour = tuple(sum(s[i] for s in samples) / len(samples) for i in range(3))
        if image.colorspace_settings.name.lower().startswith('srgb'):
            colour = tuple(((c + .055) / 1.055) ** 2.4 if c > .04045 else c / 12.92 for c in colour)
    except Exception:  # noqa: BLE001 - a missing file just means no estimate
        colour = None
    _image_cache[image.name] = colour
    return colour


def _base_image(socket, depth=0):
    """The image texture directly behind a Base Color socket (through at most a couple of colour nodes)."""
    if not socket.is_linked or depth > 3:
        return None
    node = socket.links[0].from_node
    if node.type == 'TEX_IMAGE' and node.image is not None:
        return node.image
    for inner in node.inputs:
        if inner.type == 'RGBA' and inner.is_linked:
            found = _base_image(inner, depth + 1)
            if found:
                return found
    return None


def _shader_nodes(material):
    if not material.node_tree:
        return None, None
    output = next((n for n in material.node_tree.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output), None)
    output = output or next((n for n in material.node_tree.nodes if n.type == 'OUTPUT_MATERIAL'), None)
    if output is None or not output.inputs['Surface'].is_linked:
        return None, None
    surface = output.inputs['Surface'].links[0].from_node
    principled = surface if surface.type == 'BSDF_PRINCIPLED' else None
    if principled is None:
        principled = next((n for n in material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    return surface, principled


def describe_material(material, unity_name, texture_dir=None):
    """Plain URP-ready numbers for a Blender material (procedural colour is reduced to its average)."""
    row = dict(name=unity_name, sourceName=material.name if material else 'Unassigned')
    if material is None:
        row.update(color=[.5, .5, .5, 1], roughness=.8, metallic=0, smoothness=.2, emission=[0, 0, 0], emissionStrength=0,
                   alphaClip=0, transparent=False, twoSided=False, albedo='')
        return row
    viewport = tuple(material.diffuse_color[:3])
    surface, principled = _shader_nodes(material)
    colour, roughness, metallic, alpha = None, material.roughness, material.metallic, 1.0
    emission, strength, albedo, linked = (0, 0, 0), 0.0, None, False
    transparent = material.blend_method in {'BLEND'} or getattr(material, 'surface_render_method', '') == 'BLENDED'
    if principled is not None:
        base = principled.inputs['Base Color']
        linked = base.is_linked
        colour = _socket_color(base, [])
        image = _base_image(base)
        if image is not None and texture_dir is not None:
            albedo = save_image(image, texture_dir)
        r = principled.inputs['Roughness']
        roughness = r.default_value if not r.is_linked else (_socket_color(r, []) or (.75,))[0]
        m = principled.inputs['Metallic']
        metallic = m.default_value if not m.is_linked else 0.0
        a = principled.inputs['Alpha']
        alpha = a.default_value if not a.is_linked else .5
        e = principled.inputs.get('Emission Color')
        s = principled.inputs.get('Emission Strength')
        if e is not None and s is not None and not s.is_linked and s.default_value > 0:
            emission, strength = tuple(_socket_color(e, []) or (0, 0, 0)), s.default_value
    if surface is not None and surface.type in {'EMISSION', 'MIX_SHADER', 'ADD_SHADER'} and principled is None:
        node = surface if surface.type == 'EMISSION' else next(
            (n for n in material.node_tree.nodes if n.type == 'EMISSION'), None)
        if node is not None:
            emission = tuple(_socket_color(node.inputs['Color'], []) or viewport)
            strength = node.inputs['Strength'].default_value if not node.inputs['Strength'].is_linked else 2.0
            colour = emission
            transparent = transparent or any(n.type == 'BSDF_TRANSPARENT' for n in material.node_tree.nodes)
    # The set and cast generators give every procedural material a hand-picked viewport colour; it is a better
    # summary of a noise/ramp pattern than the ramp average, so prefer it whenever the base colour is a pattern.
    default_grey = all(abs(c - .8) < 1e-3 for c in viewport)
    if colour is None or (linked and not albedo and not default_grey):
        colour = viewport if not default_grey or colour is None else colour
    if albedo:
        colour = (1, 1, 1)
    name_key = material.name.lower()
    two_sided = any(k in name_key for k in ('cloth', 'cotton', 'silk', 'leaf', 'leaves', 'saree', 'pallu', 'dupatta',
                                             'flag', 'paper', 'doc', 'drape', 'shawl', 'gamchha', 'dhoti', 'jali', 'hair',
                                             'strand', 'brow', 'lash', 'turban', 'fabric', 'kurta', 'textile'))
    row.update(color=v3((*colour[:3], alpha)), viewportColor=v3(viewport), roughness=round(float(roughness), 4),
               metallic=round(float(metallic), 4), smoothness=round(1 - min(1.0, max(0.0, float(roughness))), 4),
               emission=v3(emission), emissionStrength=round(float(strength), 4),
               alphaClip=.4 if (alpha < .999 and not transparent) else 0, transparent=bool(transparent),
               twoSided=two_sided or bool(material.use_backface_culling is False and 'paper' in name_key),
               albedo=albedo or '')
    return row


def save_image(image, folder):
    folder.mkdir(parents=True, exist_ok=True)
    name = slug(Path(image.name).stem) + '.png'
    destination = folder / name
    if destination.exists():
        return name
    source = Path(bpy.path.abspath(image.filepath)) if image.filepath else None
    if image.packed_file is not None:
        data = image.packed_file.data
        if data[:8] == b'\x89PNG\r\n\x1a\n':
            destination.write_bytes(data)
            return name
    if source is not None and source.is_file() and source.suffix.lower() == '.png':
        shutil.copyfile(source, destination)
        return name
    image.save_render(str(destination))
    return name


class Palette:
    """Renames materials to unique ASCII names (Unity remaps by name) and records their numbers."""

    def __init__(self, prefix, texture_dir=None):
        self.prefix = prefix
        self.texture_dir = texture_dir
        self.rows = {}
        self.used = set()
        self.fallback = None

    def take(self, material):
        if material is None:
            if self.fallback is None:
                self.fallback = bpy.data.materials.new(f'{self.prefix}_Unassigned')
                self.rows[self.fallback.name] = describe_material(None, self.fallback.name)
            return self.fallback
        if material.get('_roughcut_name'):
            return material
        base = f'{self.prefix}_{slug(material.name)}'
        name, n = base, 1
        while name in self.used:
            n += 1
            name = f'{base}_{n}'
        self.used.add(name)
        row = describe_material(material, name, self.texture_dir)
        material.name = name
        material['_roughcut_name'] = name
        self.rows[name] = row
        return material

    def assign(self, objects):
        for obj in objects:
            if not hasattr(obj.data, 'materials'):
                continue
            if len(obj.data.materials) == 0:
                obj.data.materials.append(self.take(None))
            for slot in obj.material_slots:
                slot.material = self.take(slot.material)
                if slot.link == 'OBJECT':
                    # FBX carries mesh materials only; keep the object override as the mesh material.
                    slot.link = 'DATA'
                    slot.material = self.take(slot.material)


# ------------------------------------------------------------------------------------------------ set export


def set_marks(name, scene, manifest):
    objects = {obj.name: obj for obj in scene.objects}

    def from_object(obj):
        m = obj.matrix_world
        return dict(object=obj.name, position=unity_point(m.translation), blender=v3(m.translation),
                    forward=unity_dir(m.to_3x3() @ Vector((0, 1, 0))), up=unity_dir(m.to_3x3() @ Vector((0, 0, 1))))

    def from_point(point, z=0.0):
        p = list(point) + [z] * (3 - len(point))
        return dict(object=None, position=unity_point(p), blender=v3(p), forward=[0, 0, 1], up=[0, 1, 0])

    marks = {}
    for key, entry in (manifest.get('story_marks') or {}).items():
        obj = objects.get(entry['name'])
        marks[key] = from_object(obj) if obj else from_point(entry['world'])
    for key, point in (manifest.get('anchors') or {}).items():
        alias = MARK_ALIASES.get(name, {}).get(key)
        if alias in objects:
            marks[key] = from_object(objects[alias])
        elif point and isinstance(point[0], (list, tuple)):
            centre = [sum(p[i] for p in point) / len(point) for i in range(len(point[0]))]
            marks[key] = from_point(centre)
        else:
            marks[key] = from_point(point)
    for key, alias in MARK_ALIASES.get(name, {}).items():
        if key not in marks and alias in objects:
            marks[key] = from_object(objects[alias])
    seating = manifest.get('seating')
    if seating:
        seats = []
        for seat in seating['seats']:
            obj = next((o for n, o in objects.items() if n.startswith(f"SEAT {seat['n']:02d} |")), None)
            mark = from_object(obj) if obj else from_point((seat['x'], seat['y'], seat['z']))
            marks[f"seat_{seat['n']:02d}"] = mark
            seats.append(mark['position'])
        centre = [sum(p[i] for p in seats) / len(seats) for i in range(3)]
        marks['seats'] = dict(object=None, position=v3(centre), forward=[0, 0, 1], up=[0, 1, 0], positions=seats)
    if name == 'Palace':
        camera = objects.get(manifest['cameras']['window']['name'])
        if camera is not None:
            floor = Vector(camera.matrix_world.translation)
            floor.z = 10.0
            marks['window'] = from_point(floor)
    for (set_name, key), note in MARK_NOTES.items():
        if set_name == name and key in marks:
            marks[key]['note'] = note
    # Every MARK / SEAT / PATH empty, by its Blender name, for anything the rough cut does not name yet.
    named = {}
    for obj in scene.objects:
        if obj.type in {'EMPTY', 'CURVE'} and obj.name.split(' ')[0] in {'MARK', 'SEAT', 'PATH'}:
            row = from_object(obj)
            if obj.type == 'CURVE':
                points = []
                for spline in obj.data.splines:
                    for point in list(spline.bezier_points) + list(spline.points):
                        points.append(unity_point(obj.matrix_world @ Vector(point.co[:3])))
                row['path'] = points
            named[obj.name] = row
    return marks, named


def set_cameras(name, scene, manifest):
    aliases = {}
    cameras = manifest.get('cameras')
    if isinstance(cameras, dict):
        aliases = {entry['name']: key for key, entry in cameras.items()}
    rows = []
    aspect = scene.render.resolution_x / scene.render.resolution_y
    for obj in sorted((o for o in scene.objects if o.type == 'CAMERA'), key=lambda o: o.name):
        data = obj.data
        frame = data.view_frame(scene=scene)
        tangent = max(abs(c.y / c.z) for c in frame) if data.type != 'ORTHO' else 0
        m = obj.matrix_world
        rows.append(dict(
            id=aliases.get(obj.name, obj.name), name=obj.name, position=unity_point(m.translation), blender=v3(m.translation),
            forward=unity_dir(m.to_3x3() @ Vector((0, 0, -1))), up=unity_dir(m.to_3x3() @ Vector((0, 1, 0))),
            rotation=camera_quaternion(m), lensMm=round(data.lens, 3), sensorWidthMm=data.sensor_width,
            sensorFit=data.sensor_fit, aspect=round(aspect, 5),
            verticalFov=round(2 * math.degrees(math.atan(tangent)), 4) if tangent else 0,
            orthographic=data.type == 'ORTHO', orthographicSize=round(data.ortho_scale / 2 / aspect, 4) if data.type == 'ORTHO' else 0,
            near=round(data.clip_start, 4), far=round(data.clip_end, 3)))
    return rows


def set_lights(scene, frames):
    result = {}
    for label, frame in frames.items():
        scene.frame_set(frame)
        rows = []
        for obj in scene.objects:
            if obj.type != 'LIGHT' or obj.hide_render:
                continue
            data = obj.data
            m = obj.matrix_world
            rows.append(dict(name=obj.name, type=data.type, color=v3(data.color), energy=round(data.energy, 4),
                             position=unity_point(m.translation), forward=unity_dir(m.to_3x3() @ Vector((0, 0, -1))),
                             up=unity_dir(m.to_3x3() @ Vector((0, 1, 0))),
                             spotAngle=round(math.degrees(getattr(data, 'spot_size', 0)), 3),
                             radius=round(getattr(data, 'shadow_soft_size', 0), 4)))
        world = scene.world
        background, strength = (.05, .05, .06), 1.0
        if world and world.node_tree:
            node = next((n for n in world.node_tree.nodes if n.type == 'BACKGROUND'), None)
            if node is not None:
                background = _socket_color(node.inputs['Color'], []) or tuple(world.color)
                strength = node.inputs['Strength'].default_value
        elif world:
            background = tuple(world.color)
        result[label] = dict(frame=frame, lights=rows, worldColor=v3(background), worldStrength=round(strength, 4),
                             exposure=round(scene.view_settings.exposure, 3))
    return result


def exported_collections(scene):
    rows = []

    def walk(collection, parent):
        for child in collection.children:
            if any(child.name.startswith(p) or p in child.name for p in SKIP_COLLECTIONS) or child.hide_render:
                print(f'ROUGHCUT SKIP collection {child.name}', flush=True)
                continue
            rows.append((child, parent))
            walk(child, child)

    walk(scene.collection, None)
    return rows


def face_floors_up(objects):
    """Flip flat ground meshes that only face down: Blender shows both sides, Unity would not draw them from above."""
    for mesh in {o.data for o in objects if o.type == 'MESH' and re.search('ground|floor', o.name, re.I)}:
        if mesh.polygons and all(p.normal.z < -.5 for p in mesh.polygons):
            mesh.flip_normals()
            print(f'ROUGHCUT SET floor faced down, flipped: {mesh.name}', flush=True)


def export_set(name, output, only_json=False):
    open_blend(BLENDER / 'Sets' / f'SET_{name}.blend')
    scene = use_scene(bpy.context.scene)
    manifest = json.loads((BLENDER / 'Sets' / f'SET_{name}_Manifest.json').read_text(encoding='utf-8'))
    config = SETS[name]
    marks, named = set_marks(name, scene, manifest)
    cameras = set_cameras(name, scene, manifest)
    lights = set_lights(scene, config['frames'])
    scene.frame_set(config['export_frame'])
    folder = output / 'Sets'
    folder.mkdir(parents=True, exist_ok=True)

    collections = exported_collections(scene)
    view_layer = bpy.context.view_layer
    groups = {}
    root = bpy.data.objects.new(f'SET_{name}', None)
    scene.collection.objects.link(root)
    taken = set()
    sections = []
    for collection, parent in collections:
        empty = bpy.data.objects.new(collection.name, None)
        scene.collection.objects.link(empty)
        empty.parent = groups.get(parent.name) if parent is not None else root
        groups[collection.name] = empty
        members = [o for o in collection.objects if o.type in GEOMETRY_TYPES and not o.hide_render and o not in taken
                   and o.name in view_layer.objects]
        taken.update(members)
        sections.append((collection.name, members))
    exported = set(taken)
    world = {obj: obj.matrix_world.copy() for obj in exported}
    owner = {}
    for collection_name, members in sections:
        for obj in members:
            owner[obj] = groups[collection_name]
    for obj in exported:
        if obj.parent is None or obj.parent not in exported:
            obj.parent = owner[obj]
            obj.matrix_parent_inverse = Matrix.Identity(4)
            obj.matrix_world = world[obj]
    face_floors_up(exported)
    palette = Palette(f'RC_{name}')
    palette.assign(exported)
    calibration = list(add_calibration(scene.collection, root))

    triangles, counts = 0, {}
    graph = bpy.context.evaluated_depsgraph_get()
    unique = {}
    for obj in exported:
        key = obj.data.name if obj.type == 'MESH' and not obj.modifiers else obj.name
        if key in unique:
            continue
        evaluated = obj.evaluated_get(graph)
        mesh = evaluated.to_mesh()
        unique[key] = sum(len(p.vertices) - 2 for p in mesh.polygons)
        evaluated.to_mesh_clear()
    for obj in exported:
        key = obj.data.name if obj.type == 'MESH' and not obj.modifiers else obj.name
        triangles += unique[key]
        counts[owner[obj].name] = counts.get(owner[obj].name, 0) + 1
    unique_triangles = sum(unique.values())

    fbx = folder / f'SET_{name}.fbx'
    if not only_json:
        select_only([root, *groups.values(), *exported, *calibration], view_layer)
        result = bpy.ops.export_scene.fbx(
            filepath=str(fbx), use_selection=True, object_types={'MESH', 'EMPTY', 'OTHER'},
            use_mesh_modifiers=True, use_triangles=True, bake_anim=False, add_leaf_bones=False,
            mesh_smooth_type='FACE', apply_unit_scale=True, apply_scale_options='FBX_SCALE_UNITS',
            axis_forward='-Z', axis_up='Y', use_custom_props=False, path_mode='STRIP')
        if result != {'FINISHED'} or not fbx.is_file():
            raise RuntimeError(f'FBX export failed for {name}: {result}')
    data = dict(
        schemaVersion=1, set=name, source=f'Blender/Sets/SET_{name}.blend', fbx=f'SET_{name}.fbx',
        coordinates='Unity metres: x = Blender x (east), y = Blender z (up), z = Blender y (north). '
                    'forward/up are Unity direction vectors; rotation is a Unity quaternion (x, y, z, w).',
        blenderUnits=manifest.get('units'), exportFrame=config['export_frame'],
        skippedCollections=[c.name for c in bpy.data.collections if any(p in c.name for p in ('PLACEHOLDER',))],
        collections=[dict(name=n, objects=counts.get(n, 0)) for n, _ in sections],
        triangles=triangles, uniqueTriangles=unique_triangles, objects=len(exported),
        marks=marks, namedMarks=named, cameras=cameras, timeOfDay=lights,
        materials=sorted(palette.rows.values(), key=lambda r: r['name']))
    write_json(folder / f'SET_{name}.json', data)
    size = fbx.stat().st_size if fbx.is_file() else 0
    print(f'ROUGHCUT SET {name}: {len(exported)} objects, {triangles:,} triangles ({unique_triangles:,} unique), '
          f'{len(palette.rows)} materials, {len(marks)} marks, {len(cameras)} cameras, {size:,} bytes', flush=True)
    return dict(set=name, fbx=str(fbx.relative_to(ROOT)).replace('\\', '/'), bytes=size, triangles=triangles,
                objects=len(exported))


# ------------------------------------------------------------------------------------------------ cast export


def bake_extra_modifiers(objects):
    """Rest pose, then bake every non-armature modifier into the mesh (or drop it when the mesh has shape keys,
    because FBX cannot carry shape keys through applied modifiers)."""
    graph = bpy.context.evaluated_depsgraph_get()
    dropped = []
    for obj in objects:
        if obj.type != 'MESH':
            continue
        extra = [m for m in obj.modifiers if m.type != 'ARMATURE']
        if not extra:
            continue
        keep = [m for m in extra if m.type not in {'COLLISION', 'PARTICLE_SYSTEM', 'CLOTH', 'SOFT_BODY'}]
        if obj.data.shape_keys or not keep:
            for m in extra:
                if m.type not in {'COLLISION', 'PARTICLE_SYSTEM', 'CLOTH', 'SOFT_BODY'}:
                    dropped.append(f'{obj.name}:{m.type}')
                obj.modifiers.remove(m)
            continue
        armatures = [m for m in obj.modifiers if m.type == 'ARMATURE']
        for m in armatures:
            m.show_viewport = False
        for m in extra:
            if m not in keep:
                obj.modifiers.remove(m)
        graph.update()
        evaluated = obj.evaluated_get(graph)
        mesh = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True, depsgraph=graph)
        old = obj.data
        obj.data = mesh
        for m in list(obj.modifiers):
            if m.type != 'ARMATURE':
                obj.modifiers.remove(m)
        for m in armatures:
            m.show_viewport = True
        if not old.users:
            bpy.data.meshes.remove(old)
    return dropped


def human_map(bones):
    names = set(bones)
    rows = [dict(bone=b, human=h) for b, h in HUMAN_MAP if b in names]
    for side, unity_side in (('L', 'Left'), ('R', 'Right')):
        for finger, unity_finger in FINGERS:
            proximal = f'{finger}.{side}'
            if proximal not in names:
                continue
            rows.append(dict(bone=proximal, human=f'{unity_side} {unity_finger} Proximal'))
            middle, tip = f'{finger}_mid.{side}', f'{finger}_tip.{side}'
            if middle in names:
                rows.append(dict(bone=middle, human=f'{unity_side} {unity_finger} Intermediate'))
                if tip in names:
                    rows.append(dict(bone=tip, human=f'{unity_side} {unity_finger} Distal'))
            elif tip in names:
                rows.append(dict(bone=tip, human=f'{unity_side} {unity_finger} Intermediate'))
    return rows


def export_character(cast_id, collection_name, notes, output, only_json=False):
    collection = bpy.data.collections[collection_name]
    scene = next(s for s in bpy.data.scenes if collection.name in {c.name for c in s.collection.children_recursive})
    use_scene(scene)
    view_layer = scene.view_layers[0]
    for layer_collection in view_layer.layer_collection.children:
        if layer_collection.collection == collection:
            layer_collection.exclude = False
            layer_collection.hide_viewport = False
    objects = [o for o in collection.all_objects if o.type in {'ARMATURE', 'MESH', 'EMPTY'}]
    rigs = [o for o in objects if o.type == 'ARMATURE']
    if len(rigs) != 1:
        raise ValueError(f'{collection_name}: expected one armature, found {[r.name for r in rigs]}')
    rig = rigs[0]
    rig.data.pose_position = 'REST'
    for bone in rig.pose.bones:
        bone.matrix_basis = Matrix.Identity(4)
    hidden = [o.name for o in objects if o.hide_render]
    objects = [o for o in objects if o.type != 'EMPTY' or o.children]
    # Re-centre on the rig: the character stands at the origin facing Blender -Y.
    inverse = rig.matrix_world.inverted()
    identity = Matrix.Identity(4)
    if any(abs(rig.matrix_world[i][j] - identity[i][j]) > 1e-6 for i in range(4) for j in range(4)):
        roots = [o for o in objects if o.parent is None or o.parent not in objects]
        world = {o: o.matrix_world.copy() for o in roots}
        for o in roots:
            o.matrix_world = inverse @ world[o]
    bpy.context.view_layer.update()
    dropped = bake_extra_modifiers(objects)
    folder = output / 'Cast' / cast_id
    palette = Palette(cast_id, folder / 'Textures')
    palette.assign([o for o in objects if o.type == 'MESH'])
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    lows, highs, tris, keys = [], [], 0, set()
    for o in objects:
        if o.type != 'MESH' or o.hide_render:
            continue
        evaluated = o.evaluated_get(graph)
        mesh = evaluated.to_mesh()
        if mesh.vertices:
            zs = [(evaluated.matrix_world @ v.co).z for v in mesh.vertices]
            lows.append(min(zs))
            highs.append(max(zs))
        tris += sum(len(p.vertices) - 2 for p in mesh.polygons)
        evaluated.to_mesh_clear()
        if o.data.shape_keys:
            keys.update(k.name for k in o.data.shape_keys.key_blocks if k.name != 'Basis')
    bones = [b.name for b in rig.data.bones]
    mapping = human_map(bones)
    missing = [b for b in REQUIRED if b not in bones]
    head = rig.data.bones.get('head')
    eyes = [rig.data.bones.get('eye.L'), rig.data.bones.get('eye.R')]
    face_forward = None
    if head and all(eyes):
        forward = (eyes[0].head_local + eyes[1].head_local) / 2 - head.head_local
        forward.z = 0
        face_forward = v3(forward.normalized()) if forward.length > 1e-6 else None
    fbx = folder / f'{cast_id}.fbx'
    folder.mkdir(parents=True, exist_ok=True)
    if not only_json:
        select_only(objects, view_layer)
        result = bpy.ops.export_scene.fbx(
            filepath=str(fbx), use_selection=True, object_types={'ARMATURE', 'MESH', 'EMPTY'},
            axis_forward='-Z', axis_up='Y', apply_scale_options='FBX_SCALE_UNITS', use_mesh_modifiers=False,
            add_leaf_bones=False, bake_anim=False, mesh_smooth_type='FACE', use_custom_props=False,
            use_armature_deform_only=False, path_mode='STRIP')
        if result != {'FINISHED'} or not fbx.is_file():
            raise RuntimeError(f'FBX export failed for {cast_id}: {result}')
    materials = sorted(palette.rows.values(), key=lambda r: r['name'])
    write_json(folder / f'{cast_id}_Materials.json',
               dict(character=cast_id, fbx=f'{cast_id}.fbx', materials=materials, hidden=hidden))
    size = fbx.stat().st_size if fbx.is_file() else 0
    row = dict(id=cast_id, source=f'Blender/{Path(bpy.data.filepath).relative_to(BLENDER).as_posix()}',
               collection=collection_name, rig=rig.name, fbx=f'Assets/Art/E01/RoughCut/Cast/{cast_id}/{cast_id}.fbx',
               bytes=size, bones=bones, humanBones=mapping, missingRequiredBones=missing,
               heightM=round(max(highs) - min(lows), 4) if highs else 0, feetZ=round(min(lows), 4) if lows else 0,
               faceForwardBlender=face_forward, triangles=tris, shapeKeys=sorted(keys), hiddenAtStart=hidden,
               droppedModifiers=dropped, materials=len(materials), notes=notes)
    print(f'ROUGHCUT CAST {cast_id}: {len(bones)} bones, {len(mapping)} human bones, height {row["heightM"]} m, '
          f'{tris:,} triangles, {len(keys)} shape keys, {len(materials)} materials, {size:,} bytes'
          + (f', MISSING {missing}' if missing else '') + (f', dropped {dropped}' if dropped else ''), flush=True)
    return row


def export_cast(selected, output, only_json=False):
    rows = []
    by_blend = {}
    for cast_id, blend, collection, notes in CAST:
        if selected and cast_id not in selected:
            continue
        by_blend.setdefault(blend, []).append((cast_id, collection, notes))
    for blend, entries in by_blend.items():
        for cast_id, collection, notes in entries:
            # Re-open per character: modifier baking and re-centring change the file in memory.
            open_blend(BLENDER / blend)
            rows.append(export_character(cast_id, collection, notes, output, only_json))
    return rows


# ------------------------------------------------------------------------------------------------ props


def export_static(prop_id, objects, output, notes, origin=None, only_json=False):
    scene = bpy.context.scene
    view_layer = bpy.context.view_layer
    folder = output / 'Props' / prop_id
    folder.mkdir(parents=True, exist_ok=True)
    roots = [o for o in objects if o.parent is None or o.parent not in objects]
    shift = Matrix.Translation(-Vector(origin)) if origin is not None else Matrix.Identity(4)
    for o in roots:
        o.matrix_world = shift @ o.matrix_world
    bpy.context.view_layer.update()
    palette = Palette(prop_id, folder / 'Textures')
    palette.assign(objects)
    graph = bpy.context.evaluated_depsgraph_get()
    tris, keys, points = 0, set(), []
    for o in objects:
        evaluated = o.evaluated_get(graph)
        mesh = evaluated.to_mesh()
        tris += sum(len(p.vertices) - 2 for p in mesh.polygons)
        points.extend(evaluated.matrix_world @ v.co for v in mesh.vertices)
        evaluated.to_mesh_clear()
        if o.type == 'MESH' and o.data.shape_keys:
            keys.update(k.name for k in o.data.shape_keys.key_blocks if k.name != 'Basis')
    size_blender = [max(p[i] for p in points) - min(p[i] for p in points) for i in range(3)] if points else [0, 0, 0]
    fbx = folder / f'{prop_id}.fbx'
    if not only_json:
        select_only(objects, view_layer)
        result = bpy.ops.export_scene.fbx(
            filepath=str(fbx), use_selection=True, object_types={'MESH', 'EMPTY', 'OTHER'},
            axis_forward='-Z', axis_up='Y', apply_scale_options='FBX_SCALE_UNITS', use_mesh_modifiers=not keys,
            add_leaf_bones=False, bake_anim=False, mesh_smooth_type='FACE', path_mode='STRIP')
        if result != {'FINISHED'} or not fbx.is_file():
            raise RuntimeError(f'FBX export failed for {prop_id}: {result}')
    materials = sorted(palette.rows.values(), key=lambda r: r['name'])
    write_json(folder / f'{prop_id}_Materials.json', dict(character=prop_id, fbx=f'{prop_id}.fbx', materials=materials, hidden=[]))
    size = fbx.stat().st_size if fbx.is_file() else 0
    print(f'ROUGHCUT PROP {prop_id}: {len(objects)} objects, {tris:,} triangles, {len(keys)} shape keys, {size:,} bytes',
          flush=True)
    return dict(id=prop_id, fbx=f'Assets/Art/E01/RoughCut/Props/{prop_id}/{prop_id}.fbx', bytes=size, triangles=tris,
                sizeM=v3((size_blender[0], size_blender[2], size_blender[1])), shapeKeys=sorted(keys), notes=notes)


DOCUMENTS = {
    'order': ('order_original', 'The royal order to arrest Nandu (SC05), with the royal seal.'),
    'order_returned': ('order_returned', 'The same order with the clerk\'s return written beneath.'),
    'list': ('arrival_list', 'The sailors\' arrival-order list from the refuge slope.'),
    'page_seal': ('royal_decree', 'Page with Vikram\'s own seal (SC06), same seal as the order.'),
    'page_mohalla': ('death_tally', 'The mohalla tally page Betal hands over (SC06).'),
    **{f'statement_{n}': (f'statement_{n}', f'Witness statement {n} of 7 (SC01 reading).') for n in range(1, 8)},
}


def export_props(output, only_json=False, only=()):
    """All props, or just the named Chapter 1 ones (`only`)."""
    import chapter1_props
    unknown = set(only) - set(chapter1_props.PROPS)
    if unknown:
        raise SystemExit(f'Unknown props {sorted(unknown)}; choose from {list(chapter1_props.PROPS)}')
    rows = [] if only else _export_base_props(output, only_json)
    for prop_id, (builder, notes) in chapter1_props.PROPS.items():
        if only and prop_id not in only:
            continue
        bpy.ops.wm.read_factory_settings(use_empty=True)
        rows.append(export_static(prop_id, builder(), output, notes, only_json=only_json))
    return rows


def _export_base_props(output, only_json=False):
    rows = []
    open_blend(BLENDER / 'Props/Story/Vikram_Journey.blend')
    horse = [o for o in bpy.context.scene.objects if o.type == 'MESH' and o.name.startswith('Horse')]
    rows.append(export_static('Horse', horse, output,
                              'group_horse: Vikram\'s horse with bridle, mane, saddle and tether rope. Static mesh '
                              '(no rig). Origin between the hooves; it faces Blender -Y like the cast.',
                              only_json=only_json))
    for prop_id, (sheet, notes) in DOCUMENTS.items():
        open_blend(BLENDER / 'Props/Documents/Documents.blend')
        obj = bpy.data.objects[f'DOC • {sheet}']
        rows.append(export_static(prop_id, [obj], output, notes + ' Paper 0.24 x 0.32 m, origin at its centre; '
                                  'shape keys Fold_Half, Fold_Third, Corner_Curl, Crumple.',
                                  origin=obj.matrix_world.translation.copy(), only_json=only_json))
    open_blend(BLENDER / 'Props/Documents/Documents.blend')
    potli = bpy.data.objects['DOC • potli_tied']
    rows.append(export_static('potli', [potli], output, 'Oil-cloth bundle; shape keys Open, Tied, In_Hand.',
                              origin=potli.matrix_world.translation.copy(), only_json=only_json))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    import reed_boat
    collection = bpy.data.collections.new('Reed boat')
    bpy.context.scene.collection.children.link(collection)
    boat = reed_boat.build(collection)
    rows.append(export_static('reed_boat', [boat], output,
                              'Reed toy boat (13 cm), origin and grip point at the centre of the hull bottom, length along '
                              'Blender X.', only_json=only_json))
    return rows


# ------------------------------------------------------------------------------------------------ main


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    parser.add_argument('--sets', nargs='*', help='Sets to export (default all when nothing is selected)')
    parser.add_argument('--cast', nargs='*', help='Cast ids to export, or "all"')
    parser.add_argument('--props', nargs='*', help='Props to export: none named = all, or ids from chapter1_props.PROPS')
    parser.add_argument('--only-json', action='store_true', help='Rewrite the JSON files without the FBX files')
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
    everything = args.sets is None and args.cast is None and args.props is None
    output = args.output.resolve()
    report_path = output / 'Cast' / 'Cast_Export.json'
    report = json.loads(report_path.read_text(encoding='utf-8')) if report_path.is_file() else {}

    if everything or args.sets is not None:
        names = args.sets or list(SETS)
        report.setdefault('sets', {})
        for name in names:
            report['sets'][name] = export_set(name, output, args.only_json)
    if everything or args.cast is not None:
        selected = set() if not args.cast or 'all' in args.cast else set(args.cast)
        report.setdefault('cast', {})
        for row in export_cast(selected, output, args.only_json):
            report['cast'][row['id']] = row
    if everything or args.props is not None:
        rows = {row['id']: row for row in export_props(output, args.only_json, args.props or ())}
        report['props'] = {**report.get('props', {}), **rows} if args.props else rows
    report['roughCut'] = ROUGH_CUT
    report['coordinates'] = 'Unity = (Blender x, Blender z, Blender y); metres; +Y up, +Z north.'
    write_json(report_path, report)
    print(f'ROUGHCUT EXPORT COMPLETE -> {output}', flush=True)


if __name__ == '__main__':
    main()
