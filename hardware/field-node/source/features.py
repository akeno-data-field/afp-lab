"""Machined mating features and printable parts for the Concept D PLA prototype."""
import math

from mathutils import Vector

import build_d as d

P=d.P["prototype"]
BOX,MESH,TUBE,ARM=d.BOX,d.MESH,d.TUBE,d.ARM
Z,U,V,N=d.Z,d.U,d.V,d.N
Y=Vector((0,1,0))
S=d.S


def loop_solid(name,loop,origin,ax,bx,normal,thick,color,group,part=None):
    origin,ax,bx,normal=map(Vector,(origin,ax,bx,normal))
    area=sum(x*loop[(i+1)%len(loop)][1]-y*loop[(i+1)%len(loop)][0]
             for i,(x,y) in enumerate(loop))
    if area*ax.cross(bx).dot(normal)<0:
        loop=loop[::-1]
    n=len(loop)
    vertices=[origin+ax*x+bx*y+normal*off for off in (-thick/2,thick/2) for x,y in loop]
    faces=[tuple(reversed(range(n))),tuple(range(n,2*n))]
    faces += [(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]
    return MESH(name,vertices,faces,color,group,part)


def rr(w,h,r):
    loop=[]
    for x,y,start in [(w/2-r,h/2-r,0),(-w/2+r,h/2-r,90),
                      (-w/2+r,-h/2+r,180),(w/2-r,-h/2+r,270)]:
        for i in range(7):
            angle=math.radians(start+i*15)
            loop.append((x+r*math.cos(angle),y+r*math.sin(angle)))
    return loop


def bore(name,center,axis,diameter,length,group="Temporary",color="dark",sides=32):
    axis=Vector(axis).normalized()
    a=(Z if abs(axis.z)<.9 else U).cross(axis).normalized()
    b=axis.cross(a)
    r=diameter/2
    loop=[(r*math.cos(2*math.pi*i/sides),r*math.sin(2*math.pi*i/sides)) for i in range(sides)]
    return loop_solid(name,loop,center,a,b,axis,length,color,group)


def tool(obj,center,axis,diameter,length):
    return d.boolean(obj,bore("Bore tool",center,axis,diameter,length))


def union(obj,feature):
    return d.boolean(obj,feature,"UNION")


def rect_y(name,x,y,z,w,h,depth,r,color="shell",group="Temporary",part=None):
    return loop_solid(name,rr(w,h,r),(x,y,z),U,Z,Y,depth,color,group,part)


def door_dims(index):
    wing=index==3
    return (d.bay_center(index)+(5 if wing else 0),P["door_opening_center_z_mm"],
            100 if wing else P["door_opening_mm"][0],P["door_opening_mm"][1],
            55 if wing else 58.5)


def gasket(name,x,y,z,w,h,gap,depth,group,color="gasket"):
    outer=rect_y(name,x,y,z,w+gap,h+gap,depth,7,color,group)
    inner=rect_y("Gasket inner",x,y,z,w-gap,h-gap,depth+1,4.8,color)
    return d.boolean(outer,inner)


def screw_model(name,center,axis,dia,length,group="Hardware"):
    center,axis=Vector(center),Vector(axis)
    bore(name+" shank",center,axis,dia,length,group,"steel",20)
    bore(name+" head",center+axis*(length/2+1.25),axis,dia*1.72,2.5,group,"steel",16)


def hardware_for_chamber(body,index):
    x,z,w,h,screw_x=door_dims(index)
    # Inboard transition opens the cavity while leaving a 1.8 mm front sealing land.
    opening=rect_y("Rounded dry service opening",x,-136,z,w,h,18,P["door_opening_radius_mm"])
    d.boolean(body,opening)
    boss_front=P["door_boss_front_y_mm"]
    for dx in (-screw_x,screw_x):
        for dz in (-45,45):
            location=x+dx
            pillar=bore("Molded door insert boss",(location,boss_front+5.2,z+dz),Y,8.5,10.4,
                        body["assembly_group"],"shell")
            union(body,pillar)
            depth=P["door_insert_depth_mm"]
            tool(body,(location,boss_front+(depth-.24)/2,z+dz),Y,P["door_insert_pilot_mm"],depth+.24)
    for gx in (P["gland_power_x_mm"],P["gland_radio_x_mm"],P["gland_wing_x_mm"])[index-1]:
        union(body,bore("Gland flat thickened boss",(gx,-118,d.FLOOR+2.7),Z,20,7.4,
                       body["assembly_group"],"shell"))
        tool(body,(gx,-118,d.FLOOR+3),Z,P["gland_hole_mm"],12)
    if index<3:
        sign=-1 if index==1 else 1
        for z_ in (-56,91):
            cx=sign*32
            tool(body,(cx,1.2,z_),Y,P["post_bolt_clearance_mm"],17)
            diameter=P["post_nut_across_flats_mm"]/math.cos(math.pi/6)
            seat=bore("Open hex nut seat",(cx,9-(P["post_nut_depth_mm"]-.25)/2,z_),
                      Y,diameter,P["post_nut_depth_mm"]+.25,sides=6)
            d.boolean(body,seat)
            bore("Captured stock M5 nut",(cx,6.6,z_),Y,8/math.cos(math.pi/6),4.0,"Clamp hardware","steel",6)
    if index==1:
        # Side entry angled down to match the 16 x 12 mm stock support on Model D.
        a=Vector((-117,-59,-49))
        e=Vector((-163,-56,-72))
        delta=(e-a).normalized()
        cross=Z.cross(delta).normalized()
        section=delta.cross(cross)
        aw,ah=P["env_arm_envelope_mm"]
        cutter=BOX("ENV stock arm slanted socket",a+delta*21,(36,aw+P["env_arm_clearance_mm"],ah+P["env_arm_clearance_mm"]),
                   "shell","Temporary",axes=(delta,cross,section))
        d.boolean(body,cutter)
        px=a+delta*13
        tool(body,px,Z,3.5,39)
    if index==2:
        for level in (-33,41):
            for yy in P["wing_screw_y_mm"]:
                tool(body,(139.6,yy,level),U,P["wing_insert_pilot_mm"],6.6)
    if index==3:
        for level in (-33,41):
            for yy in P["wing_screw_y_mm"]:
                tool(body,(142.0,yy,level),U,P["wing_screw_clearance_mm"],22)
                screw_model("M4 wing", (143.2,yy,level),U,4,12,"Wing hardware")


def service_cover(index):
    x,z,w,h,span=door_dims(index)
    group=f"Door {index}"
    part=f"Front door {index}"
    yy=P["door_mock_backface_y_mm"]-1.8
    panel=rect_y("Front service panel",x,yy,z,2*(span+4),h+15.5,3.6,3.5,"cover",group,part)
    # Rear face: groove stays continuous. Four holes sit outside its seal line.
    groove=gasket("Groove tool",x,yy+1.8-P["door_groove_depth_mm"]/2+.1,z,w+6.2,h+6.2,
                  P["door_groove_width_mm"],P["door_groove_depth_mm"]+.3,"Temporary")
    d.boolean(panel,groove)
    compression_fit=P["door_groove_depth_mm"]+abs(P["door_mock_backface_y_mm"]-d.FRONT)
    gasket("Removable continuous cord gasket",x,d.FRONT-compression_fit/2,z,w+6.2,h+6.2,
           P["door_seal_cord_mm"],compression_fit,group)
    # A shallow underside pull, kept above the flat printed face so edges sit on the plate.
    for dx in (-span,span):
        for dz in (-45,45):
            tool(panel,(x+dx,yy,z+dz),Y,P["door_screw_clearance_mm"],9)
            screw_model("M3 door",(x+dx,-137.9,z+dz),-Y,3,8,group)
    return panel


def pv_stop_and_terminal(index,pose,body):
    group=f"PV stop {index}"
    part=f"PV stop {index}"
    stop=BOX("Removable two-bolt laminate stop",pose(0,-60.5,-2.9),(99,5,5.5),"warm",
             group,part,(U,V,N))
    for sign in (-1,1):
        dx=sign*P["pv_stop_boss_half_pitch_mm"]
        root=bore("Stop boss integrated near eave",pose(dx,-60.5,-11.3),N,11.0,12.4,
                  body["assembly_group"],"shell")
        union(body,root)
        tool(body,pose(dx,-60.5,-7.4),N,P["door_insert_pilot_mm"],5.6)
        tool(stop,pose(dx,-60.5,-3.0),N,P["door_screw_clearance_mm"],10)
        screw_model("M3 PV stop",pose(dx,-60.5,-4.3),N,3,8,group)
    # Two access slots at the ridge ventilate the wet side without drilling the dry roof.
    for dx in (-28,28):
        cutter=BOX("Roof ridge vents",pose(dx,60.3,-6),(17,10,7.5),"shell","Temporary",axes=(U,V,N))
        d.boolean(body,cutter)
    group=f"PV cap {index}"
    part=f"PV terminal cap {index}"
    cap=BOX("Non-load-bearing rear terminal cap",pose(0,-6,-6.65),P["pv_terminal_cap_external_mm"],"warm",group,part,(U,V,N))
    cutter=BOX("Cap cavity open toward laminate",pose(0,-6,-4.6),(36,30,9),"warm","Temporary",axes=(U,V,N))
    d.boolean(cap,cutter)
    cutter=BOX("Downhill wire exit",pose(0,-22.1,-5.0),P["pv_terminal_wire_exit_mm"],"warm","Temporary",axes=(U,V,N))
    d.boolean(cap,cutter)
    for sign in (-1,1):
        pad=BOX("Tape-backed panel pad",pose(sign*20,-6,-2),(3.4,12,1.0),"warm",group,part,(U,V,N))
        union(cap,pad)
    return stop


def cassette(index):
    x=-65 if index==1 else 60
    group=f"Cassette {index}"
    part=f"Component plate {index}"
    plate=rect_y("Removable equipment plate",x,-81,-.6,95 if index==1 else 84,110,4,2.5,"tray",group,part)
    body=d.bpy.data.objects["South power shell" if index==1 else "South radio shell"]
    # Low seats create a physical removable carrier and an M3 pair accessible with the door open.
    for dx in (-31,31):
        xx=x+dx
        # Two risers fuse through the floor up to z=-56 on each bay.
        union(body,BOX("Cassette foot with pilot",(xx,-76,-60.5),(14,14,9.1),"shell",body["assembly_group"]))
        tool(body,(xx,-72,-55.9),Z,P["pilot_M3_mm"],8)
        # Small rear foot spanning into the print bed orientation avoids an isolated shelf.
        foot=BOX("Carrier foot and shelf",(xx,-76,-53.5),(14,14,5.0),"tray",group,part)
        union(plate,foot)
        tool(plate,(xx,-72,-53.5),Z,3.5,10)
    points= {1:[(-103,-9),(-103,9),(-24,-9),(-24,9),(-76,-48),(-76,-30),(-15,22),(-15,41),
                (-32,-50),(-32,-31),(-38,22),(-38,41)],
             2:[(43,12),(43,34),(87,12),(87,34),(27,-15),(48,-15),(59,-39),(74,-39),
                (59,-9),(74,-9)]}[index]
    for xx,zz in points:
        # Exclude holes outside plate outline; OEM parts receive detachable soft harness ties.
        if abs(xx-x)<(44 if index==1 else 39):
            tool(plate,(xx,-81,zz),Y,3.2,9)
    if index==2:
        seat=BOX("Vertical radio wing seat",(104,-47.5,-34),(24,5,62),"tray",group,part)
        ret=ARM("Diagonal radio carrier return",(98,-81,-36),(104,-47.5,-36),12,9,"tray",group,part)
        union(plate,ret)
        union(plate,seat)
        for zz in (-50,-19):
            for xx in (97,111):
                tool(plate,(xx,-47.5,zz),Y,3.2,9)
    return plate


def optics(cowl,dl):
    # Two M3 locations and a 48 x 54 mm stock clear window on an integral channel.
    for x in (-25.8,25.8):
        for y in (-28.3,28.3):
            center=dl+Vector((x,y,9))
            boss=bore("Integral DLight bezel boss",center,Z,8.5,10,"Rear closure saddle","rear")
            union(cowl,boss)
            tool(cowl,dl+Vector((x,y,12.0)),Z,P["pilot_M3_mm"],5.1)
    tool(cowl,dl+Vector((12.5,15,2)),Z,P["dlight_grommet_mm"],10)
    pg="DLight"
    bezel=loop_solid("DLight retaining bezel",rr(60,66,3),dl+Z*17,U,Y,Z,4,
                     "cover",pg,"DLight bezel")
    inside=loop_solid("Optical aperture",rr(44,50,3),dl+Z*17,U,Y,Z,8,"cover","Temporary")
    d.boolean(bezel,inside)
    seat=loop_solid("Window underside recess",rr(48.6,54.6,2),dl+Z*14.8,U,Y,Z,2.6,
                    "cover","Temporary")
    d.boolean(bezel,seat)
    for x in (-25.8,25.8):
        for y in (-28.3,28.3):
            tool(bezel,dl+Vector((x,y,17)),Z,3.5,8)
