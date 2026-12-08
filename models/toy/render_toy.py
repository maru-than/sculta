"""Render a Sculta GLB as a stylized isometric game building (Blender, Cycles).

    blender -b --factory-startup -P render_toy.py -- in.glb out.png [size]

Orthographic 2:1 dimetric camera (rotation X 60, Z 45), a warm key light from the top left of the frame, a cool fill
from the opposite side, a rim light from behind, ambient occlusion in every crevice, a soft contact shadow on a shadow
catcher, transparent background. Materials keep the GLB base colours and get a hand-painted treatment: crevices
darkened by AO, top-facing surfaces warmed and lifted, a slightly glossy toy coat.
"""
import math
import sys

import bpy
from mathutils import Euler, Vector

argv = sys.argv[sys.argv.index('--') + 1:]
src, out = argv[0], argv[1]
size = int(argv[2]) if len(argv) > 2 else 1200

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in scene.objects if o.type == 'MESH']


# ---------------------------------------------------------------- materials: painted look
def base_of(mat):
    if mat.use_nodes:
        for n in mat.node_tree.nodes:
            if n.type == 'BSDF_PRINCIPLED':
                return tuple(n.inputs['Base Color'].default_value), n
    return (0.8, 0.8, 0.8, 1.0), None


def srgb_to_linear(v):
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def paint(mat):
    col, old = base_of(mat)
    emis = None
    rough, metal = 0.6, 0.0
    if old is not None:
        rough = old.inputs['Roughness'].default_value
        metal = old.inputs['Metallic'].default_value
        e = old.inputs['Emission Color'].default_value
        if old.inputs['Emission Strength'].default_value > 0 and max(e[:3]) > 0:
            emis = tuple(srgb_to_linear(v) for v in e[:3]) + (1.0,)
    nt = mat.node_tree
    nt.nodes.clear()
    o = nt.nodes.new('ShaderNodeOutputMaterial')
    b = nt.nodes.new('ShaderNodeBsdfPrincipled')
    nt.links.new(b.outputs['BSDF'], o.inputs['Surface'])

    rgb = nt.nodes.new('ShaderNodeRGB')
    # the Sculta colours were written as sRGB values; glTF stores them as linear, so convert them back
    rgb.outputs[0].default_value = tuple(srgb_to_linear(v) for v in col[:3]) + (1.0,)
    # warm lift on top-facing surfaces (light catching the top edges)
    geo = nt.nodes.new('ShaderNodeNewGeometry')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    nt.links.new(geo.outputs['Normal'], sep.inputs[0])
    top = nt.nodes.new('ShaderNodeMapRange')
    top.inputs['From Min'].default_value, top.inputs['From Max'].default_value = 0.35, 1.0
    top.inputs['To Min'].default_value, top.inputs['To Max'].default_value = 0.0, 0.14
    nt.links.new(sep.outputs['Z'], top.inputs['Value'])
    warm = nt.nodes.new('ShaderNodeMix')
    warm.data_type = 'RGBA'
    warm.blend_type = 'SCREEN'
    nt.links.new(top.outputs['Result'], warm.inputs['Factor'])
    nt.links.new(rgb.outputs[0], warm.inputs['A'])
    warm.inputs['B'].default_value = (1.0, 0.88, 0.62, 1.0)
    # crevices darkened by ambient occlusion, tinted a little cool-purple rather than grey
    ao = nt.nodes.new('ShaderNodeAmbientOcclusion')
    ao.samples = 16
    ao.inputs['Distance'].default_value = 0.35
    aor = nt.nodes.new('ShaderNodeMapRange')
    aor.inputs['From Min'].default_value, aor.inputs['From Max'].default_value = 0.0, 1.0
    aor.inputs['To Min'].default_value, aor.inputs['To Max'].default_value = 1.0, 0.0
    nt.links.new(ao.outputs['AO'], aor.inputs['Value'])
    dark = nt.nodes.new('ShaderNodeMix')
    dark.data_type = 'RGBA'
    dark.blend_type = 'MULTIPLY'
    nt.links.new(aor.outputs['Result'], dark.inputs['Factor'])
    nt.links.new(warm.outputs['Result'], dark.inputs['A'])
    dark.inputs['B'].default_value = (0.42, 0.36, 0.48, 1.0)
    nt.links.new(dark.outputs['Result'], b.inputs['Base Color'])

    b.inputs['Roughness'].default_value = min(rough, 0.55)
    b.inputs['Metallic'].default_value = metal
    b.inputs['Coat Weight'].default_value = 0.18
    b.inputs['Coat Roughness'].default_value = 0.25
    if emis:
        b.inputs['Emission Color'].default_value = emis
        b.inputs['Emission Strength'].default_value = 3.0


for m in bpy.data.materials:
    m.use_nodes = True
    paint(m)

# ---------------------------------------------------------------- bounds
lo = Vector((1e9, 1e9, 1e9))
hi = Vector((-1e9, -1e9, -1e9))
for ob in meshes:
    for v in ob.bound_box:
        w = ob.matrix_world @ Vector(v)
        lo = Vector(map(min, lo, w))
        hi = Vector(map(max, hi, w))
centre = (lo + hi) / 2

# ---------------------------------------------------------------- camera: orthographic 2:1 dimetric
rot = Euler((math.radians(60), 0, math.radians(45)))
view = Vector((0, 0, -1))
view.rotate(rot)
right = Vector((1, 0, 0))
right.rotate(rot)
up = Vector((0, 1, 0))
up.rotate(rot)
cam_data = bpy.data.cameras.new('cam')
cam_data.type = 'ORTHO'
cam = bpy.data.objects.new('cam', cam_data)
scene.collection.objects.link(cam)
cam.rotation_euler = rot
cam.location = centre - view * 30
corners = [Vector((x, y, z)) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)]
xs = [(c - centre).dot(right) for c in corners]
ys = [(c - centre).dot(up) for c in corners]
span = max(max(xs) - min(xs), max(ys) - min(ys))
cam_data.ortho_scale = span * 1.06
cam.location += right * (max(xs) + min(xs)) / 2 + up * (max(ys) + min(ys)) / 2
cam_data.clip_end = 100
scene.camera = cam


# ---------------------------------------------------------------- lights: warm key top-left, cool fill opposite, rim from behind
def sun(name, towards_light, colour, strength, angle):
    d = bpy.data.lights.new(name, 'SUN')
    d.color, d.energy, d.angle = colour, strength, math.radians(angle)
    ob = bpy.data.objects.new(name, d)
    ob.rotation_euler = towards_light.normalized().to_track_quat('Z', 'Y').to_euler()
    scene.collection.objects.link(ob)


sun('key', -right * 0.8 + up * 0.9 - view * 0.5, (1.0, 0.90, 0.74), 3.2, 6)
sun('fill', right * 0.9 + up * 0.2 - view * 0.6, (0.66, 0.76, 1.0), 0.42, 20)
sun('rim', view * 1.0 + up * 0.7, (1.0, 0.97, 0.92), 2.2, 4)

world = bpy.data.worlds.new('world')
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes['Background']
bg.inputs['Color'].default_value = (0.62, 0.68, 0.80, 1.0)
bg.inputs['Strength'].default_value = 0.26

# ---------------------------------------------------------------- soft contact shadow on a transparent ground
bpy.ops.mesh.primitive_plane_add(size=60, location=(centre.x, centre.y, lo.z + 0.001))
catcher = bpy.context.active_object
catcher.is_shadow_catcher = True

# ---------------------------------------------------------------- render
scene.render.engine = 'CYCLES'
cy = scene.cycles
cy.samples = 96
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
print('bounds', tuple(round(v, 2) for v in lo), tuple(round(v, 2) for v in hi))
