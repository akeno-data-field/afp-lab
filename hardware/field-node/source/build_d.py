"""Concept D. Run in Blender 4.3+. Inputs are mm, axes E, N, up."""
import argparse
import json
import math
from pathlib import Path
import sys

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector
from mathutils.bvhtree import BVHTree

SRC = Path(__file__).resolve().parent
sys.path.insert(0,str(SRC))
import mesh_tools as mt

ROOT = SRC.parent
P = json.loads((SRC/"parameters.json").read_text())
mt.REFERENCES = json.loads((SRC/"reference/reference_geometry.json").read_text())
BOX, MESH, ARM, TUBE, ARC, LEGACY = mt.oriented_box, mt.mesh, mt.along, mt.tube, mt.arc, mt.legacy
S = mt.S
T = math.radians(P["roof_tilt_deg"])
U = Vector((1,0,0))
V = Vector((0,math.cos(T),math.sin(T)))
N = U.cross(V)
Z = Vector((0,0,1))
FLOOR = P["shell_bottom_z_mm"]
TOP = P["shell_top_z_mm"]
WALL = P["shell_inner_wall_mm"]
GY = P["pv_center_y_mm"]
GZ = P["pv_center_z_mm"]
OFFSET = P["roof_normal_offset_mm"]
RADIUS = P["pole_groove_radius_mm"]
SEAM = .55
FRONT = -136
MODES = ("4W","6W","internal","exploded","mechanism")


def bay_center(index):
    return P["pv_center_pitch_mm"]*(index-1.5) + (P["east_wing_clearance_offset_mm"] if index==3 else 0)


def footprint(inset=0):
    """Tapered shoulders and a south half-circle open towards the existing pole."""
    half = [(131-inset,FRONT+inset),(132-inset,-105),(132-inset,-47),(128-inset,-35),
            (115-inset,-28-inset),(81-inset,-26-inset),(55-inset,-18-inset),
            (40-inset,-4-inset),(39-inset,9-inset),(RADIUS+inset,9-inset)]
    angles = [i*math.pi/24 for i in range(25)]
    notch = [((RADIUS+inset)*math.cos(a),-(RADIUS+inset)*math.sin(a)) for a in angles]
    return half + notch + [(-x,y) for x,y in reversed(half)]


def prism(name,loop,bottom,top,color,group,part=None):
    count=len(loop)
    area=sum(x*loop[(i+1)%count][1]-y*loop[(i+1)%count][0] for i,(x,y) in enumerate(loop))
    if area<0:
        loop=list(reversed(loop))
    vs=[(x,y,z) for z in (bottom,top) for x,y in loop]
    fs=[tuple(reversed(range(count))),tuple(range(count,2*count))]
    fs.extend((i,(i+1)%count,(i+1)%count+count,i+count) for i in range(count))
    return MESH(name,vs,fs,color,group,part)


def boolean(target, other, operation="DIFFERENCE", consume=True):
    bpy.context.view_layer.objects.active=target
    mod=target.modifiers.new("Concept solid operation","BOOLEAN")
    mod.operation=operation
    mod.solver="EXACT"
    mod.object=other
    bpy.ops.object.modifier_apply(modifier=mod.name)
    if consume:
        bpy.data.objects.remove(other,do_unlink=True)
    if not len(target.data.polygons):
        raise ValueError(f"Empty shape after {operation}: {target.name}")
    return target


def trim_roof(target,offset):
    center=Vector((0,GY,GZ))+N*(offset+100)
    boolean(target,BOX("roof trim",center,(1000,600,200),"shell","Temporary",axes=(U,V,N)))


def chamber(name,index):
    import features as h
    sign=-1 if index==1 else 1
    if index<3:
        outer=footprint()
        inner=footprint(WALL)
        center_plane=sign*SEAM
        x_front=sign*65
        install_right=index==2
    else:
        c=bay_center(index)
        outer=[(c-53,FRONT),(c+65,FRONT),(c+66,-97),(c+65,-47),(c+60,-40),
               (c-59,-40),(c-61.5,-48),(c-61.5,-113),(c-54,-122)]
        inner=[(c-48,FRONT+WALL),(c+60,FRONT+WALL),(c+61,-97),(c+60,-49),(c+56,-45),
               (c-53,-45),(c-54,-49),(c-54,-112),(c-48,-123)]
        x_front=c
        install_right=False
    group=f"Shell {index}"
    body=prism(name,outer,FLOOR,TOP,"shell",group,name)
    inside=prism("Dry cavity volume",inner,FLOOR+P["prototype"]["floor_mm"],TOP-WALL,"shell","Temporary")
    if index<3:
        boolean(body,BOX("Split at center",(center_plane-sign*200,0,0),(400,500,600),"shell","Temporary"))
        seam_inner=center_plane+sign*P["prototype"]["center_web_mm"]
        boolean(inside,BOX("Dry center web",(seam_inner-sign*200,0,0),(400,500,600),"shell","Temporary"))
    trim_roof(body,-OFFSET)
    trim_roof(inside,-OFFSET-P["prototype"]["wall_roof_mm"])
    boolean(body,inside)
    if index<3:
        for z in (-56,91):
            jaw=BOX("Jaw lug molded with shell",(sign*32,-4.5,z),(18,27,16),"shell",group,name)
            # The contact groove itself is untouched by the lug.
            boolean(body,jaw,"UNION")
    if install_right:
        for z in (-33,41):
            boolean(body,BOX("Cast-in extension interface",(134,-108,z),(17,39,18),
                             "shell",group,name),"UNION")
    if index==3:
        for z in (-33,41):
            pocket=BOX("Recess for integrated extension load key",(137.4,-108,z),(12,40.6,18.6),
                       "shell","Temporary")
            boolean(body,pocket)
    detail_sign=-1 if index==1 else 1
    side=bay_center(index)+detail_sign*66
    chase_height=56.5-(FLOOR+2.5)
    chase_center=56.5-chase_height/2
    boolean(body,BOX("Integral eave wire chase molding",(side+detail_sign*1.8,-128,chase_center),
                     (11,15,chase_height),"shell",group,name),"UNION")
    boolean(body,BOX("Open drainable wire groove",(side+detail_sign*5.0,-128,chase_center),
                     (5.8,6.2,chase_height+2),"shell","Temporary"))
    if index==1:
        for z in (-57,-42):
            boolean(body,BOX("Integral ENV arm pocket",(-127,-59,z),(31,24,15),
                             "shell",group,name),"UNION")
    h.hardware_for_chamber(body,index)
    return body


def roof_xy(x):
    origin=Vector((x,GY,GZ))
    def to_world(dx=0,q=0,n=0):
        return origin+U*dx+V*q+N*n
    return to_world


def solar(x,index,visible=True):
    import features as h
    w,length,thick=P["pv_width_length_thickness_mm"]
    pose=roof_xy(x)
    group=f"PV {index}"
    shell_group=f"Shell {index}"
    body=next(iter(bpy.context.scene.collection.children[shell_group].objects))
    name=body["print_part"]
    def b(label,coord,size,color,collection=group,part=None):
        return BOX(label,pose(*coord),size,color,collection,part,(U,V,N))
    def molded(label,coord,size):
        feature=b(label,coord,size,"shell",shell_group,name)
        boolean(body,feature,"UNION")
    for d in (-1,1):
        wall_center=P["prototype"]["PV_side_spacing_mm"]/2+2.5
        molded("Integral slot outer wall",(d*wall_center,0,-8.9),(5,123,24.2))
        molded("Integral bearing ledge",(d*57.7,0,-4.55),(9.0,118,4.5))
        lip_lower=-2.3+P["prototype"]["PV_slot_depth_mm"]
        lip_profile=[(56.0,3.9),(62.5,3.9),(62.5,-.5),(58.8,lip_lower),(56.0,lip_lower)]
        if d<0:
            lip_profile=[(-x,n) for x,n in lip_profile]
        lip=h.loop_solid("Integral tapered PV capture lip",lip_profile,pose(0,0,0),U,N,V,118,
                         "shell",shell_group,name)
        boolean(body,lip,"UNION")
        for along in (-41,37):
            b("Compliant edge contact",(d*55.6,along,-1.92),(4.3,10,0.72),"gasket","PV hardware")
    molded("Integral uphill closed end",(0,60.95,-8),(124,5.1,23))
    if visible:
        b("SY-M2W laminate",(0,0,0),(w,length,thick),"pv")
        for v in (-29,0,29):
            b("Cell guide",(v,0,1.53),(.55,109,.05),"grid")
            b("Cell guide",(0,v,1.53),(109,.55,.05),"grid")
        for d in (-1,1):
            b("SY-M2W rear pad placeholder",(d*6,-7,-1.69),(4,4,.38),"warm")
        h.pv_stop_and_terminal(index,pose,body)
        b("Strain relief stub",(0,-41,-9),(12,13,7),"dark",f"PV branch {index}")
        direction=-1 if index==1 else 1
        points=[pose(0,-21,-8),pose(0,-31,-12),pose(direction*22,-42,-12),
                pose(direction*44,-57,-12)]
        TUBE("Branch wire in wet bay",points,1.45,"wire",f"PV branch {index}")
        # The cable re-enters from below. A molded cheek chase reserves its route on the wet side.
        side=x+direction*71
        gland=(-96,88,218)[index-1]
        TUBE("PV eave chase and gland route",[points[-1],(side,-130,62),
             (side,-129,-65),(side,-119,-82),(gland,-118,-85),(gland,-118,-74)],
             1.5,"wire","Routing")
    return pose


def service_cover(index):
    import features as h
    return h.service_cover(index)


def electronics():
    import features as h
    # Each purchased component is translated rigidly from the Rev.0.3 envelope.
    # The service approach is from the south, with the dry deck behind the devices.
    locations={
        "Holder":(-32,-79,20),"Battery":(-32,-79,20),"Fuse":(-38,-79,17),
        "Charger":(-45,-79,92),"Boost":(-46,-79,48),
        "Controller":(83,-79,-44),"Hub":(115,-79,-42),"RTC":(48,-79,-49),
        "Radio":(49,-43,26),
    }
    for name,(dx,y0,dz) in locations.items():
        def place(x,up,front):
            return (x+dx,y0-front,up+dz)
        LEGACY(name,place,"Electronics")
    for index in (1,2):
        h.cassette(index)
    for i,x in enumerate((-96,-54,32,48,69,88),1):
        outer=h.bore(f"Bulkhead gland {i}",(x,-118,-68),Z,15,8,"Routing","dark",16)
        h.tool(outer,(x,-118,-68),Z,5.0,12)
    TUBE("Detachable cable joining dry bays via underside", [(-54,-118,-73),(-54,-118,-83),
         (-34,-118,-92),(29,-118,-92),(48,-118,-84),(48,-118,-73)],2.4,"wire","Routing")


def rear_collaring():
    import features as h
    group="Rear closure saddle"
    part="North cowl clamp and DLight seat"
    r=P["pole_diameter_mm"]/2
    pieces=[]
    for z in (-56,91):
        pieces.append(ARC("North half-jaw",z,23,RADIUS,37,(25,155),"rear",group,part))
        ARC("Compliant pole liner",z,18,r,RADIUS,(0,360),"gasket","Pole hardware")
        for x in (-32,32):
            pieces.append(BOX("Rear jaw bolt seat",(x,18.4,z),(18,18,17),"rear",group,part))

    # Cowl joins both jaw levels and supports the optical cup on the north side.
    spine=BOX("North cowl half-jaws and integral optical well",(0,29,46),(29,11,224),"rear",group,part)
    pieces.append(ARM("Integral upper optical shelf",(0,28,148),(0,58,155),34,11,"rear",group,part))
    dl=Vector(P["dlight_base_xyz_mm"])
    def dl_position(x,y,z):
        return dl+Vector((x-165,-z-43,y-292))
    pieces.append(BOX("Integral optical well floor",dl+Z*1.5,(60,66,3),"rear",group,part))
    for sign in (-1,1):
        pieces.append(BOX("Integral optical well end",dl+Vector((0,sign*31,7)),(60,4,14),"rear",group,part))
        pieces.append(BOX("Integral optical well side",dl+Vector((sign*28,0,7)),(4,66,14),"rear",group,part))
    for piece in pieces:
        boolean(spine,piece,"UNION")
    for z in (-56,91):
        for x in (-32,32):
            h.tool(spine,(x,18.5,z),Vector((0,1,0)),P["prototype"]["post_bolt_clearance_mm"],24)
            h.screw_model("M5x25 pole clamp",(x,15,z),Vector((0,1,0)),5,25,"Bolts")
    h.optics(spine,dl)
    LEGACY("DLight_head",dl_position,"DLight",
           skip=("Light_band","Light_tube","DLight_cup","DLight_bezel"),override={"Flat_window":"glass"})
    TUBE("DLight lead in molded cowl groove",[dl+Vector((16,1,-3)),(19,31,142),(24,33,23),
         (42,0,-65),(61,-80,-83),(69,-118,-84),(69,-118,-74)],1.6,"wire","Routing")


def env_mount():
    # External Radiation Shield is intentionally NOT modeled or distributed.
    # Keep the AFP mounting fork, cradle, dimension-only sensor and arm.
    origin=Vector(P["env_base_xyz_mm"])
    stats={"external_shield_geometry":"excluded"}
    def env_position(x,y,z):
        return origin+Vector((x+285,-z-43,y+198))
    LEGACY("ENV_mount_and_sensor",env_position,"ENV head")
    import bmesh
    for o in list(bpy.context.scene.collection.children["ENV head"].objects):
        if o.get("print_part"):
            bm=bmesh.new()
            bm.from_mesh(o.data)
            bmesh.ops.remove_doubles(bm,verts=list(bm.verts),dist=1e-7)
            bm.to_mesh(o.data)
            bm.free()
    for x,y in ((0,54.125),(-46.87,-27.06),(46.87,-27.06)):
        start=origin+Vector((x,y,-5))
        TUBE("M3 unscaled through-rod",[start,start+Vector((0,0,93))],1.5,"steel","ENV head")
    ARM("Stock isolating ENV arm",(-117,-59,-49),(-163,-56,-72),16,12,"rear","ENV arm")
    ARM("Stock isolating ENV arm extension",(-163,-56,-72),origin+Vector((0,0,-7)),
        16,12,"rear","ENV arm")
    TUBE("ENV lead and drip loop",[origin+Vector((17,-8,-11)),(-300,-37,-166),
         (-147,-64,-75),(-133,-103,-77),(-85,-126,-93),(32,-118,-87),(32,-118,-73)],1.65,"wire","Routing")
    return stats


def accessory(index,count):
    if index==3:
        return  # The east wing's sockets are cut into its own shell at the height of the two load keys.
    x=-124 if index==1 else 124
    group=f"Shell {index}"
    name="South power shell" if index==1 else "South radio shell"
    for z in (-37,-7):
        ledge=BOX("Molded 30 mm interface ledge",(x,-69,z),(21,13,10),"shell",group,name)
        boolean(bpy.data.objects[name],ledge,"UNION")
        BOX("Proposed accessory engagement zone",(x,-76,z),(6,1.1,5),"dark","Expansion marks")


def model(count,mode):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version=0
    s=bpy.context.scene
    s.unit_settings.system="METRIC"
    s.unit_settings.length_unit="MILLIMETERS"
    lo,hi=P["pole_segment_z_min_max_mm"]
    r=P["pole_diameter_mm"]/2
    ARC("Pole sample",(hi+lo)/2,hi-lo,r-1.8,r,(0,360),"pole","Reference pole")
    pitch=P["pv_center_pitch_mm"]
    for index,name in enumerate(("South power shell","South radio shell","East wing shell")[:count],1):
        chamber(name,index)
        px=bay_center(index)
        solar(px,index)
        if mode!="internal":
            service_cover(index)
        accessory(index,count)
    electronics()
    if count==3:
        import features as h
        gland=h.bore("Wing bulkhead gland",(218,-118,-68),Z,15,8,"Routing","dark",16)
        h.tool(gland,(218,-118,-68),Z,5.0,12)
    rear_collaring()
    shield_stats=env_mount()
    marks={"power":(-75,-114,4),"control":(56,-109,22),"radio":(104,-62,63),
           "jaw":(34,8,91),"lid":(-65,-141,-16),"env":tuple(Vector(P["env_base_xyz_mm"])+Z*75),
           "light":tuple(Vector(P["dlight_base_xyz_mm"])+Z*16),
           "slot":tuple(roof_xy(65)(61,-15,3)),"wet":tuple(roof_xy(65)(0,-58,-9)),
           "extra":(bay_center(count),GY,GZ),"left_pv":(-pitch/2,GY,GZ)}
    if mode=="exploded":
        for k,v in {"Shell 1":(-75,-20,0),"Shell 2":(69,-20,0),"Rear closure saddle":(0,82,0),
                    "Bolts":(0,95,0),"PV 1":(-75,-51,102),"PV 2":(69,-51,102),
                    "PV stop 1":(-75,-79,-1),"PV stop 2":(69,-79,-1),
                    "DLight":(0,82,80),"Door 1":(-80,-135,-12),"Door 2":(80,-135,-12),
                    "ENV shield":(-66,0,-1),"ENV head":(-66,0,-1),
                    "Electronics":(0,-58,0),"Cassette 1":(0,-55,0),"Cassette 2":(0,-55,0),
                    "PV hardware":(0,0,0),"Expansion marks":(0,0,0)}.items():
            shift(k,v)
        prune(("Routing","PV branch 1","PV branch 2","PV hardware","Expansion marks"))
        for tag,delta in {"lid":(-80,-135,-12),"jaw":(0,82,0),"light":(0,82,80),"left_pv":(-75,-51,102),
                          "env":(-66,0,-1)}.items():
            marks[tag]=tuple(Vector(marks[tag])+Vector(delta))
    if mode=="mechanism":
        # A copy of the right roof is isolated, the panel is withdrawn along its native tracks.
        keep=("Shell 2","PV 2","PV stop 2","PV branch 2")
        prune(tuple(c.name for c in s.collection.children if c.name not in keep))
        ob=next(o for o in s.objects if o.get("print_part")=="South radio shell" and "runner" not in o.name
                and "South radio shell" in o.name)
        boolean(ob,BOX("Mechanism detail trim",(0,0,-155),(900,900,385),"shell","Temporary"))
        accessory_parts=[o for o in list(collection("Shell 2").objects) if o!=ob]
        for object_ in accessory_parts:
            bpy.data.objects.remove(object_,do_unlink=True)
        shift("PV 2",tuple(-V*35+N*18))
        shift("PV stop 2",tuple(-V*65))
        marks["clip"]=tuple(roof_xy(65)(0,-126,-1))
        marks["terminal"]=tuple(roof_xy(65)(0,-42,8))
        marks["bulkhead"]=tuple(roof_xy(65)(38,-25,-17))
    bpy.context.view_layer.update()
    return marks,shield_stats


def collection(name):
    return bpy.context.scene.collection.children.get(name)


def shift(name,delta):
    c=collection(name)
    if c:
        for obj in c.objects:
            obj.location+=Vector(delta)*S


def prune(names):
    for name in names:
        c=collection(name)
        if c:
            for obj in list(c.objects):
                bpy.data.objects.remove(obj,do_unlink=True)


def render(mode,marks):
    loc={"4W":(1,-1.8,.90),"6W":(1,-1.8,.90),"internal":(-.35,-1.8,.38),
         "exploded":(1,-1.5,.97),"mechanism":(1,-1.40,.70),"back":(1,1.7,.66)}
    scene=bpy.context.scene
    camera=bpy.data.objects.new("Review | "+mode,bpy.data.cameras.new("Review orthographic camera"))
    scene.collection.objects.link(camera)
    eye=Vector(loc[mode])
    rot=eye.to_track_quat("Z","Y")
    coords=[rot.inverted()@(o.matrix_world@Vector(p)) for o in scene.objects if o.type=="MESH"
            for p in o.bound_box]
    low,high=Vector(map(min,zip(*coords))),Vector(map(max,zip(*coords)))
    camera.location=rot@((low+high)/2)+eye.normalized()*2.1
    camera.rotation_euler=rot.to_euler()
    camera.data.type="ORTHO"
    ratio=1400/990
    camera.data.ortho_scale=max((high.x-low.x)*1.19,(high.y-low.y)*1.19*ratio)
    scene.camera=camera
    scene.render.engine="BLENDER_WORKBENCH"
    scene.render.resolution_x,scene.render.resolution_y=1400,990
    scene.render.resolution_percentage=100
    scene.render.film_transparent=True
    shading=scene.display.shading
    shading.light="STUDIO"
    shading.studio_light="paint.sl"
    shading.color_type="MATERIAL"
    shading.show_shadows=True
    shading.show_cavity=True
    shading.cavity_type="BOTH"
    scene.display.render_aa="16"
    scene.view_settings.view_transform="Standard"
    bpy.context.view_layer.update()
    scene.render.filepath=str(ROOT/"png"/f"{mode}_raw.png")
    bpy.ops.render.render(write_still=True)
    projections={k:world_to_camera_view(scene,camera,Vector(v)*S) for k,v in marks.items()}
    projections={k:[round(v.x,4),round(1-v.y,4)] for k,v in projections.items()}
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=="VIEW_3D":
                area.spaces.active.shading.color_type="MATERIAL"
                area.spaces.active.region_3d.view_perspective="CAMERA"
    return projections


def object_vertices(ob):
    return np.array([tuple((ob.matrix_world @ v.co)/S) for v in ob.data.vertices])


def cut_segments(ob,axis,value):
    """Produce section linework from actual Blender mesh triangles."""
    xyz=object_vertices(ob)
    ob.data.calc_loop_triangles()
    triangles=xyz[np.array([tri.vertices[:] for tri in ob.data.loop_triangles])]
    if not len(triangles):
        return []
    crosses=[]
    tol=.000001
    for tri in triangles[(triangles[:,:,axis].min(1)<value-tol) & (triangles[:,:,axis].max(1)>value+tol)]:
        signed=tri[:,axis]-value
        line=[]
        for i in range(3):
            j=(i+1)%3
            if abs(signed[i])<tol:
                line.append(tri[i])
            elif signed[i]*signed[j]<0 and abs(signed[j])>tol:
                line.append(tri[i]+(tri[j]-tri[i])*signed[i]/(signed[i]-signed[j]))
        if len(line)==2:
            projection=(0,1) if axis==2 else (1,2)
            crosses.append([[round(float(e[k]),3) for k in projection] for e in line])
    return crosses


def sections():
    out={}
    for name,axis,key in (("horizontal",2,"horizontal_section_z_mm"),
                          ("vertical",0,"vertical_section_x_mm")):
        val=P[key]+.0217  # Avoid exact model vertex planes while keeping labelled cut unchanged.
        entries=[]
        for ob in bpy.context.scene.objects:
            if ob.type!="MESH":
                continue
            group=ob.get("assembly_group")
            if group in ("ENV arm","ENV head","ENV shield","Expansion marks"):
                continue
            bounds=ob.bound_box
            coords=[((ob.matrix_world@Vector(v))/S)[axis] for v in bounds]
            if min(coords)<val<max(coords):
                entries.append({"name":ob.name,"group":group,"segments":cut_segments(ob,axis,val)})
        out[name]=entries
    (ROOT/"section_geometry.json").write_text(json.dumps(out,separators=(",",":")))


def optical_check():
    """Three declinations, 5 min steps, window center plus four near-corners."""
    parts=[]
    faces=[]
    for ob in bpy.context.scene.objects:
        if ob.type!="MESH" or ob.get("assembly_group")=="DLight":
            continue
        at=len(parts)
        parts.extend([ob.matrix_world@v.co for v in ob.data.vertices])
        faces.extend([tuple(at+i for i in poly.vertices) for poly in ob.data.polygons])
    tree=BVHTree.FromPolygons(parts,faces)
    x,y,z=P["dlight_base_xyz_mm"]
    points=[Vector((x+i,y+j,z+17.1))*S for i,j in [(0,0),(-21,-24),(-21,24),(21,-24),(21,24)]]
    lat=math.radians(36)
    rows=[]
    for declination in (-23.44,0,23.44):
        d=math.radians(declination)
        sun=[]
        for minute in range(-717,720,5):
            h=math.radians(minute/4)
            v=Vector((-math.cos(d)*math.sin(h),math.cos(lat)*math.sin(d)-math.sin(lat)*math.cos(d)*math.cos(h),
                      math.sin(lat)*math.sin(d)+math.cos(lat)*math.cos(d)*math.cos(h)))
            if v.z>=math.sin(math.radians(10)):
                sun.append(v)
        hits=sum(any(tree.ray_cast(p,v)[0] is not None for p in points) for v in sun)
        rows.append({"declination_deg":declination,"blocked_samples":hits,"tested_solar_times":len(sun)})
    return rows


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--mode",action="append",choices=MODES)
    ap.add_argument("--no-render",action="store_true")
    args=ap.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    for mode in args.mode or MODES:
        count=3 if mode=="6W" else 2
        marks, shield=model(count,mode)
        stats={"geometry_objects":sum(o.type=="MESH" for o in bpy.context.scene.objects),
               "printed_parts":sorted({o["print_part"] for o in bpy.context.scene.objects if "print_part" in o}),
               "external_shield":shield}
        if mode=="4W":
            sections()
        if mode=="6W":
            stats["DLight_shadows"]=optical_check()
        components=[o for o in bpy.context.scene.objects if o.type=="MESH" and
                    o.get("assembly_group") not in ("ENV arm","ENV head","ENV shield","Routing","Reference pole")]
        corners=[(o.matrix_world@Vector(c))/S for o in components for c in o.bound_box]
        stats["shell_with_pv_and_dlight_mm"]=np.round(np.ptp(np.array(corners),axis=0),1).tolist()
        rawname=f"D_{mode}"
        if not args.no_render:
            stats["callouts"]=render(mode,marks)
        bpy.context.scene.render.filepath=f"//{rawname}.png"
        bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/"models"/f"{rawname}.blend"),compress=True)
        if mode=="4W" and not args.no_render:
            stats["rear_callouts"]=render("back",marks)
        (ROOT/"models"/f"{rawname}.json").write_text(json.dumps(stats,indent=2))


if __name__=="__main__":
    sys.modules["build_d"]=sys.modules[__name__]
    main()
