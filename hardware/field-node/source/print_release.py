"""Save native scenes and verified, separately positioned millimetre STLs."""
import argparse
import csv
import json
import math
from pathlib import Path
import struct
import sys

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

SRC=Path(__file__).resolve().parent
sys.path.insert(0,str(SRC))
import build_d as d
import features as h
from print_geometry import POSES,check_mesh,geometry,measure

ROOT=SRC.parent
ID = {
    "South power shell": ("01_power_shell","front_opening_up_x_long"),
    "South radio shell": ("02_radio_shell","front_opening_up_x_long"),
    "North cowl clamp and DLight seat": ("03_north_cowl","east_side_down"),
    "East wing shell": ("04_east_wing","west_side_down"),
    "Front door 1": ("05_power_door","front_face_down"),
    "Front door 2": ("06_radio_door","front_face_down"),
    "Front door 3": ("07_wing_door","front_face_down"),
    "Component plate 1": ("08_power_carrier","front_face_down"),
    "Component plate 2": ("09_radio_carrier","front_face_down"),
    "PV stop 1": ("10_power_pv_stop","pv_flat"),
    "PV stop 2": ("11_radio_pv_stop","pv_flat"),
    "PV stop 3": ("12_wing_pv_stop","pv_flat"),
    "PV terminal cap 1": ("13_power_terminal_cap","pv_flat"),
    "PV terminal cap 2": ("14_radio_terminal_cap","pv_flat"),
    "PV terminal cap 3": ("15_wing_terminal_cap","pv_flat"),
    "DLight bezel": ("16_dlight_bezel","inverted"),
    "ENV fork": ("17_env_fork","floor_down"),
    "ENV internal cradle": ("18_env_cradle","floor_down"),
}
POSES["pv_flat"]=Matrix.Rotation(-d.T,3,"X")
WING_ONLY={"East wing shell","Front door 3","PV stop 3","PV terminal cap 3"}
COLLECTIONS_FOR_ASSEMBLY_CHECK=("Shell 1","Shell 2","Shell 3","Rear closure saddle")
BIN=np.dtype([("normal","<f4",(3,)),("v","<f4",(3,3)),("a","<u2")])


def print_objects():
    objects={}
    for ob in bpy.context.scene.objects:
        if ob.type=="MESH" and "print_part" in ob:
            name=ob["print_part"]
            if name in objects:
                raise ValueError("Unjoined printable geometry "+name)
            if name not in ID:
                raise ValueError("Unlisted printable body "+name)
            objects[name]=ob
    return objects


def retessellate_collinear_faces(ob):
    def nonzero(points,faces,pose):
        a=pose_points(points,pose).astype(np.float32).astype(float)[faces]
        return np.all(np.linalg.norm(np.cross(a[:,1]-a[:,0],a[:,2]-a[:,0]),axis=1)>1e-12)
    points,faces=geometry(ob)
    orientations=(Matrix.Identity(3),POSES[ID[ob["print_part"]][1]])
    if all(nonzero(points,faces,pose) for pose in orientations):
        return
    bm=bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.triangulate(bm,faces=list(bm.faces),quad_method="BEAUTY",ngon_method="BEAUTY")
    for f in list(bm.faces):
        if not f.is_valid or f.calc_area()>5e-13:
            continue
        e=max(f.edges,key=lambda edge:edge.calc_length())
        if len(e.link_faces)!=2:
            continue
        neighbor=next(other for other in e.link_faces if other!=f)
        spine=e.verts[1].co-e.verts[0].co
        if neighbor.calc_area()<1e-12 or not spine.length:
            continue
        # Flip the spanning edge of a collinear ear along its planar neighbor.
        bmesh.ops.rotate_edges(bm,edges=[e],use_ccw=True)
    bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces))
    bm.to_mesh(ob.data)
    bm.free()


def clean_print_bodies(objs):
    # Preserve verified topology if cleanup would merge two separate thin edges.
    for ob in objs.values():
        original=ob.data.copy()
        bm=bmesh.new()
        bm.from_mesh(ob.data)
        bmesh.ops.remove_doubles(bm,verts=list(bm.verts),dist=1e-6)
        bmesh.ops.dissolve_degenerate(bm,edges=list(bm.edges),dist=1e-6)
        bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces))
        bm.to_mesh(ob.data)
        bm.free()
        result=check_mesh(ob)
        if (result["components"],result["non_manifold_edges"],result["inconsistent_winding_edges"])!=(1,0,0):
            ob.data=original
            result=check_mesh(ob)
        else:
            bpy.data.meshes.remove(original)
        retessellate_collinear_faces(ob)
        result=check_mesh(ob)
        assert (result["components"],result["non_manifold_edges"],result["inconsistent_winding_edges"])==(1,0,0),(ob.name,result)


def pose_points(points,matrix):
    positioned=points @ np.array(matrix).T
    return positioned-positioned.min(0)


def triangles_to_binary(path,points,faces):
    a=points[faces].astype(np.float32).astype(float)
    area=np.cross(a[:,1]-a[:,0],a[:,2]-a[:,0])
    norm=np.linalg.norm(area,axis=1)
    assert np.all(norm>1e-12),(path,float(norm.min()))
    result=np.zeros(len(a),dtype=BIN)
    result["v"]=a
    result["normal"]=area/norm[:,None]
    title=b"Concept D Rev P0.1 | millimeters | geometry only"
    path.write_bytes(title.ljust(80,b" ")+struct.pack("<I",len(a))+result.tobytes())


def crosses_with_margin(a,b,tol=.015):
    """Use physical edge margin for Blender BVH's float contact candidates."""
    def edge_crosses(source,target):
        e1,e2=target[1]-target[0],target[2]-target[0]
        normal=np.cross(e1,e2)
        area=np.linalg.norm(normal)
        if area<1e-8:
            return False
        normal/=area
        lengths=[np.linalg.norm(target[i]-target[(i+1)%3]) for i in range(3)]
        for i in range(3):
            p,q=source[i],source[(i+1)%3]
            first,second=np.dot(p-target[0],normal),np.dot(q-target[0],normal)
            if first*second>=0 or min(abs(first),abs(second))<tol:
                continue
            hit=p+(q-p)*(first/(first-second))
            margins=[np.dot(np.cross(target[(j+1)%3]-target[j],hit-target[j]),normal)/lengths[j]
                     for j in range(3)]
            if min(margins)>tol:
                return True
        return False
    return edge_crosses(a,b) or edge_crosses(b,a)


def independent_stl_check(path,expected):
    raw=path.read_bytes()
    count,=struct.unpack_from("<I",raw,80)
    assert len(raw)==84+50*count
    t=np.frombuffer(raw,dtype=BIN,offset=84)
    flat=t["v"].reshape(-1,3).astype(float)
    assert np.isfinite(flat).all()
    assert np.allclose(np.ptp(flat,axis=0),expected,atol=.02)
    assert abs(flat[:,2].min())<1e-5
    directed={}
    edge_owners={}
    points,inverse=np.unique(flat,return_inverse=True,axis=0)
    faces=inverse.reshape(-1,3)
    assert np.all(np.linalg.norm(np.cross(flat[1::3]-flat[0::3],flat[2::3]-flat[0::3]),axis=1)>1e-12)
    for i,(x,y,z) in enumerate(faces):
        assert len({x,y,z})==3
        for a,b in ((x,y),(y,z),(z,x)):
            aa,bb=sorted((a,b))
            k=(aa,bb)
            edge_owners.setdefault(k,[]).append(i)
            directed[k]=directed.get(k,0)+(1 if a==aa else -1)
    assert all(len(owners)==2 for owners in edge_owners.values()),path
    assert all(v==0 for v in directed.values()),path
    adjacency=[[] for _ in faces]
    for a,b in edge_owners.values():
        adjacency[a].append(b);adjacency[b].append(a)
    reached={0};frontier=[0]
    while frontier:
        for n in adjacency[frontier.pop()]:
            if n not in reached:
                reached.add(n);frontier.append(n)
    assert len(reached)==count,path
    assert len(set(tuple(sorted(tri)) for tri in faces))==len(faces),path
    v=flat.reshape(-1,3,3)
    volume=np.einsum("ij,ij->i",v[:,0],np.cross(v[:,1],v[:,2])).sum()/6
    assert volume>0,path
    tree=BVHTree.FromPolygons([Vector(x) for x in points],faces.tolist(),all_triangles=True)
    crossings=[]
    near_contacts=0
    for i,j in tree.overlap(tree):
        if i<j and not set(faces[i]).intersection(faces[j]):
            if crosses_with_margin(v[i],v[j]):
                crossings.append((i,j))
            else:
                near_contacts+=1
    assert not crossings,(path,crossings[:10])
    return {"triangles":count,"volume_mm3":round(float(volume),2),
            "finite_positive_closed_connected":True,"nonadjacent_crossings_gt_0p015mm":0,
            "near_boundary_BVH_contacts":near_contacts}


def tree(ob,offset=(0,0,0)):
    shift=Vector(offset)*.001
    return BVHTree.FromPolygons([ob.matrix_world@v.co+shift for v in ob.data.vertices],
                               [p.vertices[:] for p in ob.data.polygons])


def hits(targets,ob,offset=(0,0,0)):
    a=tree(ob,offset)
    return [name for name,b in targets.items() if a.overlap(b)]


def rig_checks(count):
    objects=print_objects()
    assemblies=[(o.name,tree(o)) for c in COLLECTIONS_FOR_ASSEMBLY_CHECK[:]
                for o in (list(d.collection(c).objects) if d.collection(c) else [])
                if o.type=="MESH" and o.get("print_part")]
    pairs={f"{a} / {b}":len(x.overlap(y)) for i,(a,x) in enumerate(assemblies) for b,y in assemblies[i+1:]}
    panels=[o for o in bpy.context.scene.objects if o.name.startswith("SY-M2W laminate")]
    assert len(panels)==count
    door_hits={o.name:hits(dict(assemblies),o) for part,o in objects.items() if part.startswith("Front door")}
    # Aperture check with doors removed; PV uses native 40° rails and lower stop hardware removed.
    structure=dict(assemblies)
    motion={}
    for o in panels:
        cap_group=o.get("assembly_group").replace("PV ","PV cap ")
        cap=next(obj for obj in d.collection(cap_group).objects if obj.get("print_part"))
        motion[o.name]={
            "laminate":{x:hits(structure,o,-d.V*x) for x in range(0,126,5)},
            "terminal_cap":{x:hits(structure,cap,-d.V*x) for x in range(0,126,5)},
        }
        vertices=d.object_vertices(o)
        span=np.ptp(vertices@np.array([tuple(d.U),tuple(d.V),tuple(d.N)]).T,axis=0)
        assert np.allclose(span,[116,116,3],atol=.01)
    board_obstructions={}
    for o in d.collection("Electronics").objects:
        # Device mesh vs structure, excluding board-mounted plated details that share meshes.
        candidate=hits(structure,o)
        if candidate:
            board_obstructions[o.name]=candidate
    cells=[o for o in d.collection("Electronics").objects if o.name.startswith("LiIon_cell")]
    battery_candidates={o.name:{x:hits(structure,o,(0,-x,0)) for x in range(0,133,4)} for o in cells}
    plug_checks={}
    # Occupied space for the reversible insertion at each plug. Cable bends remain a bench check.
    plug_samples=[("ATOM USB insertion",(.0,-105,42),(22,14,12)),
                  ("A130 Grove insertion",(92,-98,18),(17,12,10)),
                  ("HUB plug arrival",(75,-91,-26),(11,13,12)),
                  ("RTC plug arrival",(35,-92,-7),(18,12,10))]
    for name,origin,extent in plug_samples:
        if name.startswith("ATOM"):
            origin=(55,-105,42)
        plug=d.BOX(name,origin,extent,"amber","Service gauges")
        plug_checks[name]=hits(structure,plug)
    poles=[o for o in bpy.context.scene.objects if o.name=="Pole sample"]
    lam_clearances={}
    rod=bpy.data.objects["Factory_rod"]
    targets={"pole":poles,"panel":panels,"metal clamp bolts":list(d.collection("Bolts").objects)}
    verts=[rod.matrix_world @ v.co for v in rod.data.vertices]
    for label,objs in targets.items():
        trees=[tree(o) for o in objs]
        lam_clearances[label]=round(1000*min(t.find_nearest(p)[3] for t in trees for p in verts),1)
    d.prune(("Service gauges",))
    assert not any(pairs.values()),pairs
    assert not any(door_hits.values()),door_hits
    assert not any(v for p in motion.values() for samples in p.values() for v in samples.values()),motion
    assert not board_obstructions,board_obstructions
    assert not any(h for s in battery_candidates.values() for h in s.values()),battery_candidates
    assert not any(plug_checks.values()),plug_checks
    return {"shell_pair_intersection_triangle_pairs":pairs,"panel_sample_motion_5mm":motion,
            "electronics_mesh_vs_shell":board_obstructions,"doors_vs_shell":door_hits,"battery_pull_south_4mm":battery_candidates,
            "plug_gauge_vs_shell":plug_checks,"antenna_sampled_clearance_mm":lam_clearances}


def set_camera(label):
    s=bpy.context.scene
    eye=Vector((1,-1.5,1))
    rot=eye.to_track_quat("Z","Y")
    camera=bpy.data.objects.new(label,bpy.data.cameras.new(label))
    s.collection.objects.link(camera)
    coords=[rot.inverted()@(o.matrix_world@Vector(pt)) for o in s.objects if o.type=="MESH"
            for pt in o.bound_box]
    low,high=Vector(map(min,zip(*coords))),Vector(map(max,zip(*coords)))
    camera.location=rot@((low+high)/2)+eye.normalized()*2.5
    camera.rotation_euler=rot.to_euler()
    camera.data.type="ORTHO"
    camera.data.ortho_scale=max((high.x-low.x)*1.13,(high.y-low.y)*1.6)
    s.camera=camera
    for screen in bpy.data.screens:
        for a in screen.areas:
            if a.type=="VIEW_3D":
                a.spaces.active.shading.color_type="MATERIAL"
                a.spaces.active.region_3d.view_perspective="CAMERA"


def print_sheet(meshes):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version=0
    scene=bpy.context.scene
    scene.unit_settings.system="METRIC"
    scene.unit_settings.length_unit="MILLIMETERS"
    for n, (id_,pts,faces) in enumerate(meshes,0):
        offset=np.array([(n%3)*280,(n//3)*285,0])
        obj=d.MESH(id_,pts+offset,faces,"shell",f"Plate {n+1:02}")
        obj["stl_relative_path"]="stl_oriented_mm/"+id_+".stl"
    set_camera("Print layout | one part per reference plate")
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/"models/RevP01_print_parts.blend"),compress=True)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--inspect",action="store_true")
    p.add_argument("--assembly-only",action="store_true",help="Create public assembly previews without replacing print STLs")
    args=p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    volume={}
    stats={"scope":"public geometry only; detailed reference meshes and shield omitted; no rig/interference validation"}
    for label,count in (("4W",2),("6W",3),("internal",2)):
        d.model(count,label)
        objs=print_objects()
        clean_print_bodies(objs)
        expected=(14 if count==2 else 18)-(2 if label=="internal" else 0)
        assert len(objs)==expected,(label,list(objs))
        stats[label]={"print_part_count":len(objs),"assembly_checks":"not repeated with public reference envelopes"}
        bpy.context.scene["publication_scope"]="Radiation Shield omitted; electronic envelopes; not validated assembly"
        if not args.inspect:
            set_camera(label)
            bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/"models"/f"RevP01_{label}.blend"),compress=True)
    if args.inspect:
        (ROOT/"checks/public_inspect_assembly.json").write_text(json.dumps(stats,indent=2))
        return
    if args.assembly_only:
        print("Public assembly previews created; original fit-test STLs unchanged.")
        return
    # Export the complete printable set from the full assembly.
    bpy.ops.wm.open_mainfile(filepath=str(ROOT/"models/RevP01_6W.blend"))
    objects=print_objects()
    parts={}
    sheet=[]
    ids=sorted(ID,key=lambda key:ID[key][0])
    for name in ids:
        ob=objects[name]
        id_,pose=ID[name]
        geom=check_mesh(ob)
        assert geom["components"]==1 and geom["non_manifold_edges"]==0 and geom["inconsistent_winding_edges"]==0,(name,geom)
        points,faces=geometry(ob)
        views={}
        for folder,mat in (("stl_mm",Matrix.Identity(3)),("stl_oriented_mm",POSES[pose])):
            pts=pose_points(points,mat)
            out=ROOT/folder/f"{id_}.stl"
            triangles_to_binary(out,pts,faces)
            views[folder]=independent_stl_check(out,np.ptp(pts,axis=0))
        optimized=measure(ob,POSES[pose])
        all_poses={k:measure(ob,POSES[k]) for k in ("floor_down","front_opening_up","front_face_down",
                                                    "east_side_down","west_side_down")}
        parts[name]={"id":id_,"applies_4w":name not in WING_ONLY,"pose":pose,"mating_pose":measure(ob),
                     "oriented":optimized,"other_standard_poses":all_poses,"geometry":geom,"stl_checks":views}
        assert optimized["fits_with_6mm_brim_box"],(name,optimized)
        sheet.append((id_,pose_points(points,POSES[pose]),faces))
    volume={"4W":round(sum(p["geometry"]["volume_mm3"] for p in parts.values() if p["applies_4w"]),2),
            "6W":round(sum(p["geometry"]["volume_mm3"] for p in parts.values()),2)}
    stats["print_parts"]=parts
    stats["total_resin_volume_mm3"]=volume
    (ROOT/"checks/public_refined_geometry.json").write_text(json.dumps(stats,indent=2))
    with (ROOT/"checks/public_print_layout.csv").open("w",newline="") as file:
        writer=csv.writer(file)
        writer.writerow(["part","file","4W","print_pose","x_mm","y_mm","z_mm","contact_mm2","downward_gt45_mm2","CAD_volume_mm3"])
        for name,v in parts.items():
            w=v["oriented"]
            writer.writerow([name,v["id"]+".stl",v["applies_4w"],v["pose"],*w["xyz_mm"],w["bed_contact_mm2"],
                             w["downward_gt45_mm2"],v["geometry"]["volume_mm3"]])
    print_sheet(sheet)
    for filename in ("RevP01_4W.blend","RevP01_6W.blend","RevP01_internal.blend","RevP01_print_parts.blend"):
        bpy.ops.wm.open_mainfile(filepath=str(ROOT/"models"/filename))
        assert bpy.context.scene.unit_settings.length_unit=="MILLIMETERS"
        assert bpy.context.scene.camera
    print("Validated native files and two STL sets, mm.")


if __name__=="__main__":
    main()
