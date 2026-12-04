"""Blender geometry measurements for print poses. No slicer assumptions are baked into STL."""
import math

import bmesh
import numpy as np
from mathutils import Matrix, Vector

POSES={
    "floor_down":Matrix.Identity(3),
    "front_opening_up":Matrix.Rotation(-math.pi/2,3,"X"),
    "front_face_down":Matrix.Rotation(math.pi/2,3,"X"),
    "east_side_down":Matrix.Rotation(math.pi/2,3,"Y"),
    "west_side_down":Matrix.Rotation(-math.pi/2,3,"Y"),
    "roof_plane_down":Matrix.Rotation(math.pi+math.radians(40),3,"X"),
}
POSES["front_opening_up_x_long"]=Matrix.Rotation(math.pi/2,3,"Z") @ POSES["front_opening_up"]
POSES["right_side_down_x_long"]=Matrix.Rotation(math.pi/2,3,"Z") @ POSES["east_side_down"]
POSES["left_side_down_x_long"]=Matrix.Rotation(math.pi/2,3,"Z") @ POSES["west_side_down"]
POSES["pv_flat"]=Matrix.Rotation(-math.radians(40),3,"X")
POSES["inverted"]=Matrix.Rotation(math.pi,3,"X")


def geometry(obj):
    obj.data.calc_loop_triangles()
    points=np.array([tuple((obj.matrix_world @ v.co)*1000) for v in obj.data.vertices])
    faces=np.array([p.vertices[:] for p in obj.data.loop_triangles])
    return points,faces


def merge(vertices,tol=1e-4):
    values=np.round(vertices/tol).astype(np.int64)
    return np.unique(values,axis=0,return_index=True,return_inverse=True)


def measure(obj,matrix=None):
    points,faces=geometry(obj)
    if matrix is not None:
        points=points @ np.array(matrix).T
    triangles=points[faces]
    normal=np.cross(triangles[:,1]-triangles[:,0],triangles[:,2]-triangles[:,0])
    area=np.linalg.norm(normal,axis=1)*.5
    zmin=points[:,2].min()
    base=(abs(triangles[:,:,2]-zmin)<.04).all(axis=1)
    down=(normal[:,2]<-2*area*math.cos(math.pi/4)) & ~base
    span=points.max(0)-points.min(0)
    # Includes only theoretical angled downward surfaces, not support volume or accessibility.
    return {"xyz_mm":np.round(span,2).tolist(),
            "bed_contact_mm2":round(float(area[base].sum()),1),
            "downward_gt45_mm2":round(float(area[down].sum()),1),
            "fits_nominal_256":bool((span<=256).all()),
            "fits_with_6mm_brim_box":bool(span[0]+12<=256 and span[1]+12<=256 and span[2]<=250)}


def check_mesh(obj):
    bm=bmesh.new()
    bm.from_mesh(obj.data)
    bad_edges=sum(not e.is_manifold for e in bm.edges)
    flips=sum(e.is_manifold and not e.is_contiguous for e in bm.edges)
    all_=set(bm.verts)
    components=0
    while all_:
        components+=1
        todo=[all_.pop()]
        while todo:
            current=todo.pop()
            for edge in current.link_edges:
                neighbour=edge.other_vert(current)
                if neighbour in all_:
                    all_.remove(neighbour)
                    todo.append(neighbour)
    volume=bm.calc_volume(signed=True)*1e9
    bm.free()
    return {"components":components,"non_manifold_edges":bad_edges,
            "inconsistent_winding_edges":flips,"volume_mm3":round(volume,2)}
