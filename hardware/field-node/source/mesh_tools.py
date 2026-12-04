"""Geometry helpers reused from Rev.0.4. Input coordinates are millimetres."""
import math

import bpy
from mathutils import Vector

S = .001
Z = Vector((0,0,1))
REFERENCES = {}
MATERIALS = {
    "shell": (.23,.45,.41,1), "rear": (.16,.32,.31,1), "cover": (.8,.84,.79,1),
    "pv": (.035,.095,.17,1), "grid": (.16,.26,.36,1), "pole": (.32,.39,.43,1),
    "steel": (.52,.59,.64,1), "dark": (.058,.083,.093,1), "gasket": (.12,.20,.20,1),
    "warm": (.95,.44,.16,1), "glass": (.47,.73,.78,1), "wire": (.88,.52,.22,1),
    "tray": (.45,.61,.59,1), "shade": (.86,.90,.86,1), "amber": (.63,.44,.19,1),
}

def material(key, rgba=None):
    color = rgba if rgba is not None else MATERIALS[key]
    key = key if rgba is None else "legacy_" + "_".join(str(round(v, 4)) for v in rgba)
    mat = bpy.data.materials.get(key)
    if mat is None:
        mat = bpy.data.materials.new(key)
        mat.diffuse_color = color
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = color
        bsdf.inputs["Roughness"].default_value = .65
        bsdf.inputs["Alpha"].default_value = color[3]
    return mat


def mesh(name, coords, faces, color, group, print_id=None, rgba=None):
    shape = bpy.data.meshes.new(name)
    shape.from_pydata([Vector(v)*S for v in coords], [], faces)
    shape.update()
    ob = bpy.data.objects.new(name, shape)
    scene = bpy.context.scene
    collection = scene.collection.children.get(group)
    if collection is None:
        collection = bpy.data.collections.new(group)
        scene.collection.children.link(collection)
    collection.objects.link(ob)
    shape.materials.append(material(color, rgba))
    ob["assembly_group"] = group
    if print_id:
        ob["print_part"] = print_id
    return ob


def oriented_box(name, center, size, color, group, part=None, axes=None):
    axes = axes or (Vector((1, 0, 0)), Vector((0, 1, 0)), Z)
    center = Vector(center)
    vertices = [center + (axes[0]*size[0]*x + axes[1]*size[1]*y + axes[2]*size[2]*z)/2
                for z in (-1, 1) for y in (-1, 1) for x in (-1, 1)]
    faces = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    return mesh(name, vertices, faces, color, group, part)


def along(name, start, end, width, depth, color, group, part=None):
    start, end = Vector(start), Vector(end)
    direction = (end-start).normalized()
    side = (Z if abs(direction.z)<.98 else Vector((0, 1, 0))).cross(direction).normalized()
    return oriented_box(name, (start+end)/2, ((end-start).length, width, depth), color, group,
                        part, (direction, side, direction.cross(side)))


def arc(name, z, height, inner, outer, degrees, color, group, part=None, center=(0,0)):
    first, last = degrees
    n = max(5, round((last-first)/7.5))
    angles = [math.radians(first+(last-first)*i/n) for i in range(n+1)]
    angles = angles[:-1] if last-first == 360 else angles
    vertices = [(center[0]+r*math.cos(a), center[1]+r*math.sin(a), z+dz*height/2)
                for a in angles for r, dz in ((inner,-1), (outer,-1), (outer,1), (inner,1))]
    faces = []
    for i in range(n):
        a, b = i*4, ((i+1)%len(angles))*4
        faces += [(a+k, a+(k+1)%4, b+(k+1)%4, b+k) for k in range(4)]
    if last-first != 360:
        faces += [(0,3,2,1), tuple(len(vertices)-4+k for k in range(4))]
    return mesh(name, vertices, [f[::-1] for f in faces], color, group, part)


def tube(name, points, radius, color, group):
    vertices, faces = [], []
    points = [Vector(p) for p in points]
    for a, b in zip(points, points[1:]):
        direction = (b-a).normalized()
        if not direction.length:
            continue
        u = direction.cross(Z if abs(direction.z)<.9 else Vector((1,0,0))).normalized()
        v = direction.cross(u)
        base = len(vertices)
        for center in (a, b):
            vertices += [center+radius*(u*math.cos(i*math.pi/4)+v*math.sin(i*math.pi/4)) for i in range(8)]
        faces += [tuple(base+i for i in range(7,-1,-1)), tuple(base+8+i for i in range(8))]
        faces += [(base+i, base+(i+1)%8, base+8+(i+1)%8, base+8+i) for i in range(8)]
    return mesh(name, vertices, faces, color, group)


def legacy(group, transform, target, skip=(), override=None):
    for name, coords, faces, rgba in REFERENCES[group]:
        if name in skip:
            continue
        color = None if not override else override.get(name)
        part = {"ENV_support_fork":"ENV fork", "ENV_open_frame":"ENV internal cradle",
                "DLight_cup":"DLight head", "DLight_bezel":"DLight bezel"}.get(name)
        mesh(name, [transform(*p) for p in coords], faces, color or "dark", target, part,
             None if color else rgba)
