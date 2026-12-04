"""Compare Rev.0.2 printable-part mesh with supplied official M5Stack STL.
Units mm. No solid volume / strength / port accessibility / swept fit certification.
Usage: python review_oem.py Cardputer_Mesh_Kit.stl assembly_folded.glb output_dir
Requires numpy, trimesh, vtk, Pillow (preview optional).
"""
import sys, hashlib, json
from pathlib import Path
import numpy as np
import trimesh
import vtk
from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray, vtk_to_numpy

source, old_path, out = map(Path, sys.argv[1:4])
out.mkdir(parents=True, exist_ok=True)
raw=source.read_bytes()
git_sha=hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()
expected='e6e3af2430adea272dfa37ae62de921dc61bc222'
if git_sha!=expected:
    raise ValueError('Unexpected OEM revision; review the coordinate transform.')
m=trimesh.load_mesh(source)
cs=m.split(only_watertight=False)
# 8 assembled shells near origin; duplicates of the individual parts lie farther along OEM Y.
assembled=[c for c in cs if c.bounds[1,1]<50]
assert len(cs)==16 and len(assembled)==8
T=np.array([[0,-1,0,0],[-1,0,0,27],[0,0,-1,-9],[0,0,0,1]],float)
assert np.linalg.det(T[:3,:3])==1
oem=[]
for c in sorted(assembled,key=lambda c:len(c.faces),reverse=True):
    d=c.copy();d.apply_transform(T);oem.append(d)
old=trimesh.load(old_path,force='scene')
parts=['carrier','battery_lid','gopro_adapter','upper_lock_L','upper_lock_R','stand']
# The original CAD exporter stores vertices in the global frame, with identity node transforms.
for k in parts:
    nodes=old.graph.geometry_nodes[k]
    assert len(nodes)==1
    assert np.allclose(old.graph[nodes[0]][0],np.eye(4))
def poly(mesh):
    pts=vtk.vtkPoints();pts.SetData(numpy_to_vtk(np.ascontiguousarray(mesh.vertices),deep=True))
    cells=vtk.vtkCellArray()
    offsets=np.arange(0,3*(len(mesh.faces)+1),3,dtype=np.int64)
    cells.SetData(numpy_to_vtkIdTypeArray(offsets,deep=True),numpy_to_vtkIdTypeArray(np.asarray(mesh.faces,dtype=np.int64).ravel(),deep=True))
    data=vtk.vtkPolyData();data.SetPoints(pts);data.SetPolys(cells)
    return data
def coll(a,b):
    fil=vtk.vtkCollisionDetectionFilter()
    fil.SetInputData(0,poly(a));fil.SetInputData(1,poly(b))
    t=vtk.vtkTransform(); mat=vtk.vtkMatrix4x4()
    fil.SetTransform(0,t);fil.SetMatrix(1,mat);fil.SetBoxTolerance(0.0);fil.SetCellTolerance(0.0);fil.SetNumberOfCellsPerNode(4);fil.SetCollisionModeToAllContacts();fil.Update()
    count=fil.GetNumberOfContacts()
    p=fil.GetContactsOutput().GetPoints()
    pts=vtk_to_numpy(p.GetData()) if count and p else np.empty((0,3))
    return count,pts
hits={}
for k in parts:
    hh=[]
    for i,c in enumerate(oem):
        a=old.geometry[k]
        if np.any(a.bounds[1]<c.bounds[0]) or np.any(a.bounds[0]>c.bounds[1]):continue
        n,q=coll(a,c)
        if n:hh.append(dict(oem_component=i,triangle_pairs=n,contact_bounds_mm=np.round([q.min(0),q.max(0)],5).tolist()))
    hits[k]=hh
colors=[[45,48,51,255],[60,65,69,255],[54,57,61,255],[28,33,35,255],[65,68,72,255],[65,68,72,255],[67,70,73,255],[112,159,151,255]]
scene=trimesh.Scene()
for k in parts:scene.add_geometry(old.geometry[k].copy(),node_name=k,geom_name=k)
for i,c in enumerate(oem):
    c.visual.face_colors=colors[i]
    scene.add_geometry(c,node_name=f'oem_{i}',geom_name=f'oem_{i}')
scene.export(out/'assembly_oem_review.glb')
# Antenna is absent from supplied OEM STL; it is intentionally omitted, not substituted.
report=dict(git_blob_sha=git_sha,sha256=hashlib.sha256(raw).hexdigest(),source_bytes=len(raw),
    source_component_count=len(cs),assembled_component_count=len(oem),
    transform_oem_to_cad=T.tolist(),oem_bounds_mm=trimesh.util.concatenate(oem).bounds.tolist(),
    components=[dict(id=i,faces=len(c.faces),bounds_mm=c.bounds.tolist()) for i,c in enumerate(oem)],
    triangle_surface_contacts=hits,
    interpretation='Inspect the triangle_surface_contacts entries. Mesh surface intersections cannot exclude containment, tolerance problems, or connector/control obstruction. Antenna is absent in OEM source.')
(out/'oem_geometry_review.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2))
