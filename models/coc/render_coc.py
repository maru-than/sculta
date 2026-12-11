"""Render a Sculta GLB as a building sprite to the rules of art/reference/COC_BUILDING_DESIGN.md (Blender, Cycles).

    blender -b --factory-startup -P render_coc.py -- in.glb out.png [size]

What the rules ask for, and where it is done here:
  camera    orthographic, yaw 45, elevation 49 (a square footprint is a 4:3 diamond)         CAMERA
  light     warm steep key from camera-right, cool fill from the left, no ground shadow;
            top : right wall : left wall about 1 : 0.6 : 0.4 on screen                        LIGHTS
  surface   matte painted finish: every block, tile and board a little different in tone,
            slow warm/cool drift, darker toward the ground, dark cool crevices, no outline     paint()
  ground    soft warm near-black contact shadow hugging the footprint (occlusion, not a
            cast shadow) and a ragged grass fringe cut into the bottom edge                   GROUND
Parts whose name starts with "ground" are the base the grass overlaps (dirt patch, slab, plinth).

Environment (tuning and checks):
  COC_KEY="elev,azim,strength"   key light: degrees above the horizon, degrees from camera-right toward the viewer
  COC_FILL="elev,azim,strength"  fill light: azim measured from camera-left toward the viewer
  COC_AMBIENT=0.135               world strength
  COC_SAMPLES=128
  COC_FRAME="a.glb,b.glb"       frame the union of these GLBs (all levels of a building share one canvas)
  COC_PROBE="x,y,z;x,y,z"        print the rendered colour at these model points
  COC_PLAIN=1                    skip the painted variation (calibration renders)
"""
import math
import os
import random
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Vector

argv = sys.argv[sys.argv.index('--') + 1:]
src, out = argv[0], argv[1]
size = int(argv[2]) if len(argv) > 2 else 1200


def env3(name, default):
    return [float(v) for v in os.environ.get(name, default).split(',')]


KEY = env3('COC_KEY', '73,28,3.1')
FILL = env3('COC_FILL', '22,48,0.30')
AMBIENT = float(os.environ.get('COC_AMBIENT', '0.135'))
SAMPLES = int(os.environ.get('COC_SAMPLES', '128'))
PLAIN = os.environ.get('COC_PLAIN') == '1'

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in scene.objects if o.type == 'MESH']

# ---------------------------------------------------------------- CAMERA: orthographic, yaw 45, elevation 49
ELEV = 49.0
rot = Euler((math.radians(90 - ELEV), 0, math.radians(45)))
view = Vector((0, 0, -1))
view.rotate(rot)
right = Vector((1, 0, 0))
right.rotate(rot)
up = Vector((0, 1, 0))
up.rotate(rot)
toward = Vector((-view.x, -view.y, 0)).normalized()      # horizontal, from the model to the viewer
zup = Vector((0, 0, 1))


# ---------------------------------------------------------------- materials: matte painted finish
def base_of(mat):
    if mat.use_nodes:
        for n in mat.node_tree.nodes:
            if n.type == 'BSDF_PRINCIPLED':
                return tuple(n.inputs['Base Color'].default_value), n
    return (0.8, 0.8, 0.8, 1.0), None


def paint(mat):
    col, old = base_of(mat)
    emis = None
    rough, metal = 0.8, 0.0
    if old is not None:
        rough = old.inputs['Roughness'].default_value
        metal = old.inputs['Metallic'].default_value
        e = old.inputs['Emission Color'].default_value
        if old.inputs['Emission Strength'].default_value > 0 and max(e[:3]) > 0:
            emis = tuple(e[:3]) + (1.0,)
            emis_strength = old.inputs['Emission Strength'].default_value
    shiny = metal > 0.3 or rough < 0.3          # metal, glass and liquid keep their gloss; the rest is matte paint
    nt = mat.node_tree
    nt.nodes.clear()
    new, link = nt.nodes.new, nt.links.new
    o = new('ShaderNodeOutputMaterial')
    b = new('ShaderNodeBsdfPrincipled')
    link(b.outputs['BSDF'], o.inputs['Surface'])

    rgb = new('ShaderNodeRGB')
    # Sculta writes its sRGB colours to the GLB as linear values and Blender reads them as linear: use them as they are.
    # The light is set so that a top face shows about the colour written in the model.
    rgb.outputs[0].default_value = tuple(col[:3]) + (1.0,)
    colour = rgb.outputs[0]
    geo = new('ShaderNodeNewGeometry')

    if not PLAIN:
        # every separate block, tile or board gets its own tone: value +-5 %, a little hue and saturation
        hsv = new('ShaderNodeHueSaturation')
        val = new('ShaderNodeMapRange')
        val.inputs['To Min'].default_value, val.inputs['To Max'].default_value = 0.95, 1.05
        link(geo.outputs['Random Per Island'], val.inputs['Value'])
        wn = new('ShaderNodeTexWhiteNoise')
        wn.noise_dimensions = '1D'
        link(geo.outputs['Random Per Island'], wn.inputs['W'])
        hue = new('ShaderNodeMapRange')
        hue.inputs['To Min'].default_value, hue.inputs['To Max'].default_value = 0.494, 0.506
        link(wn.outputs['Value'], hue.inputs['Value'])
        sat = new('ShaderNodeMapRange')
        sat.inputs['To Min'].default_value, sat.inputs['To Max'].default_value = 0.96, 1.05
        link(wn.outputs['Color'], sat.inputs['Value'])
        link(hue.outputs['Result'], hsv.inputs['Hue'])
        link(sat.outputs['Result'], hsv.inputs['Saturation'])
        link(val.outputs['Result'], hsv.inputs['Value'])
        link(colour, hsv.inputs['Color'])
        colour = hsv.outputs['Color']
        # slow drift over the surface: a warm patch here, a cool patch there, nothing fine
        noise = new('ShaderNodeTexNoise')
        noise.inputs['Scale'].default_value = 0.55
        noise.inputs['Detail'].default_value = 0.0
        link(geo.outputs['Position'], noise.inputs['Vector'])
        drift = new('ShaderNodeMix')
        drift.data_type = 'RGBA'
        drift.inputs['A'].default_value = (0.90, 0.95, 1.03, 1.0)
        drift.inputs['B'].default_value = (1.06, 1.01, 0.93, 1.0)
        link(noise.outputs['Fac'], drift.inputs['Factor'])
        mul = new('ShaderNodeMix')
        mul.data_type = 'RGBA'
        mul.blend_type = 'MULTIPLY'
        mul.inputs['Factor'].default_value = 1.0
        link(colour, mul.inputs['A'])
        link(drift.outputs['Result'], mul.inputs['B'])
        colour = mul.outputs['Result']
        # darker and cooler toward the ground
        sep = new('ShaderNodeSeparateXYZ')
        link(geo.outputs['Position'], sep.inputs[0])
        low = new('ShaderNodeMapRange')
        low.inputs['From Min'].default_value, low.inputs['From Max'].default_value = 0.0, 1.5
        low.inputs['To Min'].default_value, low.inputs['To Max'].default_value = 1.0, 0.0
        link(sep.outputs['Z'], low.inputs['Value'])
        fall = new('ShaderNodeMix')
        fall.data_type = 'RGBA'
        fall.blend_type = 'MULTIPLY'
        link(low.outputs['Result'], fall.inputs['Factor'])
        link(colour, fall.inputs['A'])
        fall.inputs['B'].default_value = (0.74, 0.72, 0.80, 1.0)
        colour = fall.outputs['Result']

    # crevices: wide, strong ambient occlusion multiplied with a cool dark
    ao = new('ShaderNodeAmbientOcclusion')
    ao.samples = 16
    ao.inputs['Distance'].default_value = 0.55
    aor = new('ShaderNodeMapRange')
    aor.inputs['From Min'].default_value, aor.inputs['From Max'].default_value = 0.15, 1.0
    aor.inputs['To Min'].default_value, aor.inputs['To Max'].default_value = 1.0, 0.0
    link(ao.outputs['AO'], aor.inputs['Value'])
    dark = new('ShaderNodeMix')
    dark.data_type = 'RGBA'
    dark.blend_type = 'MULTIPLY'
    link(aor.outputs['Result'], dark.inputs['Factor'])
    link(colour, dark.inputs['A'])
    dark.inputs['B'].default_value = (0.24, 0.21, 0.30, 1.0)
    link(dark.outputs['Result'], b.inputs['Base Color'])

    b.inputs['Roughness'].default_value = rough if shiny else max(rough, 0.8)
    b.inputs['Metallic'].default_value = metal
    if emis:
        b.inputs['Emission Color'].default_value = emis
        b.inputs['Emission Strength'].default_value = emis_strength


for m in bpy.data.materials:
    m.use_nodes = True
    paint(m)

# Weld each solid back into one shell (the GLB splits vertices per face), so that "Random Per Island" gives one tone
# per block, tile or board. Shade smooth with face-area weighted normals: the big faces stay flat, the bevels turn
# into soft rounded edges that catch a lighter line where they face the light.
for ob in meshes:
    me = ob.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bm.to_mesh(me)
    bm.free()
    if 'custom_normal' in me.attributes:
        me.attributes.remove(me.attributes['custom_normal'])
    for poly in me.polygons:
        poly.use_smooth = True
    wn_mod = ob.modifiers.new('weighted_normals', 'WEIGHTED_NORMAL')
    wn_mod.mode = 'FACE_AREA'
    wn_mod.weight = 100
    wn_mod.keep_sharp = False

# ---------------------------------------------------------------- bounds
def grow(objects, lo, hi):
    for ob in objects:
        for v in ob.bound_box:
            w = ob.matrix_world @ Vector(v)
            lo = Vector(map(min, lo, w))
            hi = Vector(map(max, hi, w))
    return lo, hi


lo, hi = grow(meshes, Vector((1e9, 1e9, 1e9)), Vector((-1e9, -1e9, -1e9)))
# Same canvas and anchor for every level: COC_FRAME lists the GLBs of all levels, the camera frames their union.
for path in filter(None, os.environ.get('COC_FRAME', '').split(',')):
    before = set(scene.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    extra = [o for o in scene.objects if o not in before]
    bpy.context.view_layer.update()
    lo, hi = grow([o for o in extra if o.type == 'MESH'], lo, hi)
    for o in extra:
        bpy.data.objects.remove(o, do_unlink=True)
centre = (lo + hi) / 2

cam_data = bpy.data.cameras.new('cam')
cam_data.type = 'ORTHO'
cam = bpy.data.objects.new('cam', cam_data)
scene.collection.objects.link(cam)
cam.rotation_euler = rot
cam.location = centre - view * 40
corners = [Vector((x, y, z)) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)]
xs = [(c - centre).dot(right) for c in corners]
ys = [(c - centre).dot(up) for c in corners]
MARGIN = 1.10          # room for the contact shadow around the footprint
span = max(max(xs) - min(xs), max(ys) - min(ys)) * MARGIN
cam_data.ortho_scale = span
cam.location += right * (max(xs) + min(xs)) / 2 + up * (max(ys) + min(ys)) / 2
cam_data.clip_end = 200
scene.camera = cam
cam_centre = centre + right * (max(xs) + min(xs)) / 2 + up * (max(ys) + min(ys)) / 2


def to_pixel(p):
    d = Vector(p) - cam_centre
    return (0.5 + d.dot(right) / span) * size, (0.5 - d.dot(up) / span) * size


# ---------------------------------------------------------------- LIGHTS: warm steep key from camera-right, cool fill from the left
def sun(name, towards_light, colour, strength, angle, shadow=True):
    d = bpy.data.lights.new(name, 'SUN')
    d.color, d.energy, d.angle = colour, strength, math.radians(angle)
    d.use_shadow = shadow
    ob = bpy.data.objects.new(name, d)
    ob.rotation_euler = towards_light.normalized().to_track_quat('Z', 'Y').to_euler()
    scene.collection.objects.link(ob)


def direction(elev, azim, side):
    e, a = math.radians(elev), math.radians(azim)
    return math.cos(e) * (math.cos(a) * side + math.sin(a) * toward) + math.sin(e) * zup


# Overhangs in the source throw only a short soft band, not the long shadow a steep sun would: most of the key casts
# no shadow, the rest a very soft one; the dark under eaves comes from the occlusion in the materials.
sun('key', direction(KEY[0], KEY[1], right), (1.0, 0.94, 0.86), KEY[2] * 0.62, 9, shadow=False)
sun('key_shadow', direction(KEY[0], KEY[1], right), (1.0, 0.94, 0.86), KEY[2] * 0.38, 28)
sun('fill', direction(FILL[0], FILL[1], -right), (0.52, 0.78, 1.0), FILL[2], 30, shadow=False)
# thin cool edge light from behind-left, so dark forms stay apart from the ground
sun('rim', view * 1.0 - right * 0.6 + zup * 0.9, (0.72, 0.76, 1.0), 0.22, 6, shadow=False)

world = bpy.data.worlds.new('world')
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes['Background']
bg.inputs['Color'].default_value = (0.60, 0.66, 0.82, 1.0)
bg.inputs['Strength'].default_value = AMBIENT

# ---------------------------------------------------------------- GROUND: contact shadow and grass fringe
# The ground is invisible except where the building occludes it: a soft, warm near-black blob that hugs the footprint.
bpy.ops.mesh.primitive_plane_add(size=120, location=(centre.x, centre.y, lo.z - 0.002))
ground = bpy.context.active_object
gm = bpy.data.materials.new('contact_shadow')
gm.use_nodes = True
nt = gm.node_tree
nt.nodes.clear()
g_out = nt.nodes.new('ShaderNodeOutputMaterial')
g_mix = nt.nodes.new('ShaderNodeMixShader')
g_tr = nt.nodes.new('ShaderNodeBsdfTransparent')
g_em = nt.nodes.new('ShaderNodeEmission')
g_em.inputs['Color'].default_value = (0.012, 0.008, 0.006, 1.0)
g_ao = nt.nodes.new('ShaderNodeAmbientOcclusion')
g_ao.samples = 64
g_ao.inputs['Distance'].default_value = 0.85
g_map = nt.nodes.new('ShaderNodeMapRange')
g_map.inputs['From Min'].default_value, g_map.inputs['From Max'].default_value = 0.42, 0.97
g_map.inputs['To Min'].default_value, g_map.inputs['To Max'].default_value = 0.62, 0.0
nt.links.new(g_ao.outputs['AO'], g_map.inputs['Value'])
nt.links.new(g_map.outputs['Result'], g_mix.inputs['Fac'])
nt.links.new(g_tr.outputs['BSDF'], g_mix.inputs[1])
nt.links.new(g_em.outputs['Emission'], g_mix.inputs[2])
nt.links.new(g_mix.outputs['Shader'], g_out.inputs['Surface'])
ground.data.materials.append(gm)

# Grass fringe: small blades standing along the camera-facing outline of the "ground*" parts, rendered as holdouts,
# so they cut pointed notches into the bottom edge of the sprite.
random.seed(7)
blades_v, blades_f = [], []
total_h = max(ys) - min(ys)
blade_h = (0.014 * total_h, 0.034 * total_h)          # notches of 2-4 % of the sprite height (a blade starts below the edge)
for ob in meshes:
    if not ob.name.lower().startswith('ground'):
        continue
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bm.transform(ob.matrix_world)
    zmin = min(v.co.z for v in bm.verts)
    low = lambda v: v.co.z < zmin + 1e-3
    for e in bm.edges:
        if not (low(e.verts[0]) and low(e.verts[1])):
            continue
        flat = [f for f in e.link_faces if all(low(v) for v in f.verts)]
        if len(flat) != 1:
            continue
        a, c = e.verts[0].co, e.verts[1].co
        inner = flat[0].calc_center_median()
        n = Vector((-(c - a).y, (c - a).x, 0)).normalized()
        if n.dot(inner - a) > 0:
            n = -n
        if n.dot(toward) < 0.05:          # only the edges that face the viewer
            continue
        length = (c - a).length
        k = max(1, round(length / (0.016 * total_h)))
        for i in range(k):
            t = (i + random.uniform(0.2, 0.8)) / k
            p = a.lerp(c, t) + n * 0.01 + zup * 0.01
            h = random.uniform(*blade_h)
            w = 0.016 * total_h * random.uniform(0.9, 1.5)
            lean = random.uniform(-0.5, 0.5) * w
            i0 = len(blades_v)
            blades_v += [p - right * w / 2 - up * 0.3 * h, p + right * w / 2 - up * 0.3 * h, p + up * h + right * lean]
            blades_f.append((i0, i0 + 1, i0 + 2))
    bm.free()
if blades_f:
    me = bpy.data.meshes.new('grass_fringe')
    me.from_pydata([tuple(v) for v in blades_v], [], blades_f)
    fringe = bpy.data.objects.new('grass_fringe', me)
    scene.collection.objects.link(fringe)
    hm = bpy.data.materials.new('holdout')
    hm.use_nodes = True
    hm.node_tree.nodes.clear()
    h_out = hm.node_tree.nodes.new('ShaderNodeOutputMaterial')
    h_ho = hm.node_tree.nodes.new('ShaderNodeHoldout')
    hm.node_tree.links.new(h_ho.outputs['Holdout'], h_out.inputs['Surface'])
    me.materials.append(hm)
    for flag in ('visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow'):
        setattr(fringe, flag, False)

# ---------------------------------------------------------------- render
scene.render.engine = 'CYCLES'
cy = scene.cycles
cy.samples = SAMPLES
cy.use_denoising = True
try:
    prefs = bpy.context.preferences.addons['cycles'].preferences
    prefs.compute_device_type = 'METAL'
    prefs.get_devices()
    for dev in prefs.devices:
        dev.use = True
    cy.device = 'GPU'
except Exception:
    cy.device = 'CPU'
scene.render.film_transparent = True
scene.render.resolution_x = scene.render.resolution_y = size
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGBA'
scene.view_settings.view_transform = 'Standard'
scene.view_settings.look = 'None'
scene.render.filepath = out
bpy.ops.render.render(write_still=True)
print('bounds', tuple(round(v, 2) for v in lo), tuple(round(v, 2) for v in hi), 'blades', len(blades_f))

# ---------------------------------------------------------------- probes: the rendered colour at model points
probe = os.environ.get('COC_PROBE')
if probe:
    img = bpy.data.images.load(out)
    px = np.array(img.pixels[:]).reshape(size, size, 4)[::-1]          # rows top to bottom, display values
    for item in probe.split(';'):
        x, y = to_pixel([float(v) for v in item.split(',')])
        xi, yi = int(round(x)), int(round(y))
        patch = px[yi - 3:yi + 4, xi - 3:xi + 4, :3].reshape(-1, 3).mean(axis=0)
        lum = 0.2126 * patch[0] + 0.7152 * patch[1] + 0.0722 * patch[2]
        print('probe %s -> #%02x%02x%02x lum %.3f' % ((item,) + tuple(int(round(v * 255)) for v in patch) + (lum,)))
