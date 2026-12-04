"""AFP Mobile Node -- P1-B JST-priority power packaging study.
Run: python build_model.py (cadquery, trimesh, numpy). Units mm.
P1: layout study only; no print-ready files. See README.md for limitations.
Axes: X width, Y bottom to top, Z positive towards rear. Lower bare rear Z=0.
OEM envelopes reconstructed from published dimensions/photo, NOT OEM CAD.
Do not use these meshes for road/field service before fit and strength validation.
"""
from pathlib import Path
import math, json
import cadquery as cq
import numpy as np
import trimesh

OUT=Path(__file__).resolve().parent
# Core and estimated assembly datums
W=84.; H=54.; BODY_D=16.; BODY_TOP_D=19.6
CAP_REAR=15.; CAP_FRONT=-9.; CAP_LOWER=48.; CAP_TOP=63.287
FRAME_W=90.; HALF=FRAME_W/2; CLEAR=.4; BASE_Z=.4
BOT_Y=-8.; BOT_Z=11.5; FLAT_Y=15.5; TOP_Y=48.0; BACK_Z=24.8
# Placeholder cell holder envelope only; protected 18650, holder leads, connector and tolerances TBD.
BAT_X=78.; BAT_Y0=26.; BAT_Y1=47.; BAT_Z0=1.6; BAT_Z1=22.9
LID_X=85.6; LID_Y0=25.3; LID_Y1=47.8; LID_Z=23.0
MOUNT_Y=19.5; MOUNT_Z=34.0; MOUNT_SPACING=24.; MOUNT_FINGER=3.; MOUNT_GAP=3.3
PIVOT_Y=15.3; PIVOT_Z=22.9; STAND_X=34.; STAND_LENGTH=24.8; STAND_ANGLE=-110.

def box(x0,x1,y0,y1,z0,z1):
    return cq.Solid.makeBox(x1-x0,y1-y0,z1-z0,cq.Vector(x0,y0,z0))
def yzpoly(points,x0,x1):
    return cq.Workplane('YZ',origin=(x0,0,0)).polyline(points).close().extrude(x1-x0).val()
def cyl(r,h,base,axis):
    return cq.Solid.makeCylinder(r,h,cq.Vector(*base),cq.Vector(*axis))
def join(*shapes):
    s=shapes[0]
    for t in shapes[1:]: s=s.fuse(t)
    return s.clean()
def cut(s,*tools):
    for t in tools: s=s.cut(t)
    return s.clean()

def exterior_z(y): return BOT_Z+(BACK_Z-BOT_Z)*(y-BOT_Y)/(FLAT_Y-BOT_Y) if y<FLAT_Y else BACK_Z
# OEM proxies: all protrusions approximate, no screw/port claims.
body=join(box(-42,42,0,54,-16,0),yzpoly([(36,-16),(39,-19.6),(54,-19.6),(54,-16)],-42,42))
cap=yzpoly([(48,-1),(48,0),(54,7),(54,15),(63.287,15),(63.287,-9),(54,-9),(54,-1)],-42,42)
# Actual cap profile is angled and overlaps the Cardputer upper rear; trim proxy to avoid double volume.
cap=cap.cut(body).clean()
antenna=cyl(4.65,108,(34,CAP_TOP,7.4),(0,1,0))
# Main rear carrier: one continuous tapered envelope, lower slide-in side rails and bottom stops.
carrier=yzpoly([(BOT_Y,BASE_Z),(46.5,BASE_Z),(47.5,2.0),(52.5,8.6),(52.5,14.8),(TOP_Y,BACK_Z),(FLAT_Y,BACK_Z),(BOT_Y,BOT_Z)],-HALF,HALF)
# Small edge relief on the outer side faces; keep the datum dimensions unchanged.
carrier=carrier.fillet(1.25,[e for e in carrier.Edges() if e.BoundingBox().xlen<.001])
for s in [-1,1]:
    def xb(a,b):return (a,b) if s==1 else (-b,-a)
    # Two long side rails (upper side ports left uncovered). Lip runs along only the outermost edge.
    carrier=join(carrier,box(*xb(42.4,45),0,32,-16.5,2),
                 box(*xb(40.9,45),1,31,-17.8,-16.5),
                 box(*xb(33,45),-2,0,-16.5,2))
# Rear-access battery cavity and ledge for removable lid.
carrier=cut(carrier,box(-BAT_X/2,BAT_X/2,BAT_Y0,BAT_Y1,BAT_Z0,27),
            box(-43.1,43.1,LID_Y0-.2,LID_Y1+.2,LID_Z,27))
# Front-access board bay; keep high load mount bridge solid at rear.
# Last two cuts form nominal battery-to-board (6 x 5.4 cross section)
# and board-to-side (4 x 5 cross section) bare-wire passages.
# Holder-end lead relief, cable retention, actual connector route and electrical safety TBD.
carrier=cut(carrier,box(-28,28,5.5,20.5,.2,10.5),
            yzpoly([(8.5,10.4),(15.5,16.2),(20.5,16.2),(20.5,10.4)],-28,28),
            
            box(-3,3,20.4,24.3,2.1,7.5),box(27.8,45.2,10,14,3,8))
# Power layout study: full board envelope, leads, and plug opening, not production electronics.
charger=box(-27,5,-6.5,19.8,1.5,8.7)
boost=box(9,26.8,6.5,17.8,1.5,7.1)
# Front access cavities with nominal clearance, connector and wire relief from BATT/LOAD upper edge.
charger_bay=box(-27.6,5.6,-6.9,20.2,.2,9.3)
boost_bay=box(8.4,27.4,5.9,18.4,.2,7.7)
plug=box(-17,-5,-25,-6.49,0.8,9.4)
# nominal plug shell approach; USB-C actual axis and dimensions require physical measurement
wire_relief=box(-27,27,19.6,26.4,.4,9.2)
jst_batt=box(-10.6,-2.5,19.8,25.8,1.5,8.7)
jst_load=box(-19.5,-11.4,19.8,25.8,1.5,8.7)
# local end lead access, away from lid screw columns and hinge pins
end_reliefs=[box(-42,-37.8,26,31,2,10),box(37.8,42,26,31,2,10)]
end_channels=[box(-42,-26.6,24.6,27,2,9),box(26.6,42,24.6,27,2,9)]
side_wire=box(-33,-26.6,6,26.4,.4,8.7)
carrier=cut(carrier,charger_bay,boost_bay,plug,wire_relief,side_wire,*end_reliefs,*end_channels)
# Shallow pockets in non-bearing bays above and beside the electronics pocket.
# Keep the solid side rail, mount screw columns, hinge ears and battery perimeter intact.
for x0,x1 in [(-37,-30),(30,37)]:
    carrier=cut(carrier,yzpoly([(7.5,.3),(20.8,.3),(20.8,14.5),(15.5,14.5),(7.5,8.0)],x0,x1))
# Optional sensor adapter attachment: blind pilot holes, 12 mm pitch, avoid battery cavity.
for sign in [-1,1]:
    for y in [27.,39.]:
        carrier=cut(carrier,cyl(1.05,3.6,(sign*45.1,y,12.5),(-sign,0,0)))
# Lid and its two screw pilots, outside the cell envelope.
lid=box(-LID_X/2,LID_X/2,LID_Y0,LID_Y1,LID_Z,BACK_Z)
for x in [-41.1,41.1]:
    carrier=cut(carrier,cyl(.85,5,(x,36.5,23.1),(0,0,-1)))
    lid=cut(lid,cyl(1.1,3,(x,36.5,22.7),(0,0,1)))
# Fixed mount bridge, two blind screw pilots in carrier. Mount plate not part of removable lid.
for x in [-MOUNT_SPACING/2,MOUNT_SPACING/2]:
    carrier=cut(carrier,cyl(1.3,7,(x,MOUNT_Y,24.9),(0,0,-1)))
mount=box(-17,17,15.7,23.0,BACK_Z,BACK_Z+2.8)
for x in [-(MOUNT_FINGER+MOUNT_GAP)/2,(MOUNT_FINGER+MOUNT_GAP)/2]:
    mount=join(mount,box(x-MOUNT_FINGER/2,x+MOUNT_FINGER/2,15.5,23.5,BACK_Z+2.6,MOUNT_Z),
               cyl(7.25,MOUNT_FINGER,(x-MOUNT_FINGER/2,MOUNT_Y,MOUNT_Z),(1,0,0)))
mount=cut(mount,cyl(2.65,20,(-10,MOUNT_Y,MOUNT_Z),(1,0,0)))
for x in [-12,12]:mount=cut(mount,cyl(1.65,5,(x,MOUNT_Y,BACK_Z-.1),(0,0,1)))
# Replaceable slide-in upper locks: prevent extraction towards +Y. Port/antenna keepouts require real fit check.
locks=[]
for s in [-1,1]:
    def xb(a,b):return (a,b) if s==1 else (-b,-a)
    carrier=cut(carrier,box(*xb(42.5,45.1),39,53,.4,8.8))
    clip=join(box(*xb(42.65,45),39.2,46.5,.55,8.6),
              box(*xb(42.65,45),46.3,55.9,.55,3.5),
              box(*xb(42.65,45),54.4,56.3,-17.6,3.5),
              box(*xb(40.6,45),54.4,56.3,-17.6,-10.1))
    # Through hole in clip and blind pilot in fixed sidewall.
    clip=cut(clip,cyl(1.1,3,(s*42.5,42.5,5),(s,0,0)))
    carrier=cut(carrier,cyl(.85,3.1,(s*42.55,42.5,5),(-s,0,0)))
    locks.append(clip)
# Foldable U stand, following slope. Axis X. A hard stop / friction hinge is TBD.
# local plane basis: v down the taper, n outward; arm thickness 2.8mm.
dy,dz=BOT_Y-FLAT_Y,BOT_Z-BACK_Z
L=math.hypot(dy,dz); vy,vz=dy/L,dz/L; ny,nz=vz,-vy
# v=(-y,-z), n=(-y,+z). Transform local longitudinal t, outward n.
def pos(t,q):return (PIVOT_Y+vy*t+ny*q,PIVOT_Z+vz*t+nz*q)
def arm_segment(x0,x1,t0,t1,q0,q1):return yzpoly([pos(t0,q0),pos(t1,q0),pos(t1,q1),pos(t0,q1)],x0,x1)
stand_parts=[]; grooves=[]
for x in [-STAND_X,STAND_X]:
    stand_parts.extend([arm_segment(x-2.5,x+2.5,0,STAND_LENGTH,-1.4,1.4),cyl(2.8,5,(x-2.5,PIVOT_Y,PIVOT_Z),(1,0,0))])
    grooves.extend([arm_segment(x-2.85,x+2.85,-.5,STAND_LENGTH+.45,-1.75,8),cyl(3.1,5.7,(x-2.85,PIVOT_Y,PIVOT_Z),(1,0,0))])
stand_parts.append(arm_segment(-STAND_X,STAND_X,STAND_LENGTH-3.0,STAND_LENGTH,-1.4,1.4))
grooves.append(arm_segment(-STAND_X-2.85,STAND_X+2.85,STAND_LENGTH-3.35,STAND_LENGTH+.45,-1.75,8))
stand=join(*stand_parts)
carrier=cut(carrier,*grooves)
for x in [-STAND_X,STAND_X]:
    # Local reinforcing bosses at both ends of each hinge barrel; keep the arm slot clear.
    carrier=join(carrier,cyl(3.5,3,(x-5.85,PIVOT_Y,PIVOT_Z),(1,0,0)),
                 cyl(3.5,3,(x+2.85,PIVOT_Y,PIVOT_Z),(1,0,0)))
    # Positive opening stop: contacts near -149 deg, verified nominally by sweep.
    carrier=join(carrier,box(x-2.7,x+2.7,17.62,20.5,24.2,28.3))
    carrier=cut(carrier,cyl(3.1,5.7,(x-2.85,PIVOT_Y,PIVOT_Z),(1,0,0)))
    stand=cut(stand,cyl(1.1,7,(x-3.5,PIVOT_Y,PIVOT_Z),(1,0,0)))
    sign=1 if x>0 else -1
    # Side-accessible steel M2 hinge screw; blind pilot on inboard ear.
    carrier=cut(carrier,cyl(1.12,45.2-(abs(x)-2.85),(sign*45.2,PIVOT_Y,PIVOT_Z),(-sign,0,0)),
                cyl(.85,3.5,(x-sign*2.8,PIVOT_Y,PIVOT_Z),(-sign,0,0)))
stand_open=stand.rotate((0,PIVOT_Y,PIVOT_Z),(1,PIVOT_Y,PIVOT_Z),STAND_ANGLE)
# Reference envelopes and cell. Holder and electronics shown separately from actual printable parts.
holder=box(-38.5,38.5,26.2,46.8,1.85,22.65)
cell=cyl(9.6,70,(-35,36.5,12.25),(1,0,0))
board=box(-25,25,6,20,2,9)
# Representative two-prong mate swept around mount axis, not a purchased accessory model.
# 3-finger mate arm envelope evaluated at angles below the pivot (downward opening).
mate=box(-7.8,7.8,MOUNT_Y-31,MOUNT_Y-7.25,MOUNT_Z-5.5,MOUNT_Z+5.5)
# Break rear lid edges, without changing their interface.
try:
    lid=lid.fillet(.5,[e for e in lid.Edges() if abs(e.Center().z-BACK_Z)<.02 and e.Length()>10])
except Exception: pass
# Color-coded assembly and component exports.
parts={'carrier':carrier,'battery_lid':lid,'gopro_adapter':mount,'upper_lock_L':locks[0],'upper_lock_R':locks[1],'stand':stand}
refs={'cardputer_proxy':body,'cap_lora_proxy':cap,'antenna_proxy':antenna,'cell_proxy':cell,'holder_envelope':holder,'board_keepout':board,'bq25185_envelope':charger,'tps61023_envelope':boost,'JST_batt_keepout':jst_batt,'JST_load_keepout':jst_load}
colors={'carrier':(.19,.25,.25),'battery_lid':(.26,.33,.32),'gopro_adapter':(.13,.16,.17),'upper_lock_L':(.19,.25,.25),'upper_lock_R':(.19,.25,.25),'stand':(.72,.52,.26),'cardputer_proxy':(.76,.78,.79),'cap_lora_proxy':(.25,.27,.30),'antenna_proxy':(.12,.13,.14),'cell_proxy':(.3,.65,.45),'board_keepout':(.13,.50,.35),'holder_envelope':(.38,.55,.48),'bq25185_envelope':(.16,.40,.65),'tps61023_envelope':(.57,.35,.66),'JST_batt_keepout':(.78,.61,.23),'JST_load_keepout':(.78,.61,.23)}

def save_assy(name,components):
    a=cq.Assembly(name=name)
    for k,v in components.items():a.add(v,name=k,color=cq.Color(*colors.get(k,(.55,.6,.6))))
    a.save(str(OUT/(name+'.step')))
    scene=trimesh.Scene()
    for k,v in components.items():
        vs,fs=v.tessellate(.12,.12); mesh=trimesh.Trimesh(vertices=[p.toTuple() for p in vs],faces=fs,process=True)
        mesh.visual.face_colors=[*map(lambda c:int(c*255),colors.get(k,(.55,.6,.6))),255]
        scene.add_geometry(mesh,node_name=k,geom_name=k)
    scene.export(OUT/(name+'.glb'))

def overlap(a,b):
    r=a.intersect(b);return round(r.Volume(),4)

if __name__=='__main__':
    # Export editable CAD components, NOT manufacturing-approved files.
    for k,v in parts.items():
        cq.exporters.export(v,str(OUT/(k+'.step')))
    save_assy('assembly_folded',{**parts,**{k:v for k,v in refs.items() if k not in ('cell_proxy','board_keepout','holder_envelope','bq25185_envelope','tps61023_envelope','JST_batt_keepout','JST_load_keepout')}})
    save_assy('assembly_stand_open',{**parts,'stand':stand_open,**{k:v for k,v in refs.items() if k not in ('cell_proxy','board_keepout','holder_envelope','bq25185_envelope','tps61023_envelope','JST_batt_keepout','JST_load_keepout')}})
    save_assy('assembly_service',{**{k:v for k,v in parts.items() if k!='battery_lid'},**{k:v for k,v in refs.items() if k!='board_keepout'}})
    # Check only nominal proxy geometry; does not prove physical fit or safety.
    valid={k:bool(v.isValid()) for k,v in {**parts,**refs}.items()}
    pairs={'carrier_vs_core':(carrier,body),'carrier_vs_cap':(carrier,cap),'lid_vs_carrier':(lid,carrier),'holder_vs_carrier':(holder,carrier),'holder_vs_lid':(holder,lid),'cell_vs_carrier':(cell,carrier),'board_vs_carrier':(board,carrier),'BQ_vs_carrier':(charger,carrier),'boost_vs_carrier':(boost,carrier),'BQ_vs_holder':(charger,holder),'boost_vs_holder':(boost,holder),'BQ_vs_stand':(charger,stand),'boost_vs_stand':(boost,stand),'plug_vs_carrier':(plug,carrier),'plug_vs_stand':(plug,stand),'plug_vs_body':(plug,body),'jst_batt_vs_carrier':(jst_batt,carrier),'jst_load_vs_carrier':(jst_load,carrier),'jst_batt_vs_holder':(jst_batt,holder),'jst_load_vs_holder':(jst_load,holder),'mount_vs_carrier':(mount,carrier),'folded_stand_vs_carrier':(stand,carrier),'open_stand_vs_carrier':(stand_open,carrier),'lock_L_vs_core':(locks[0],body),'lock_R_vs_core':(locks[1],body),'lock_L_vs_cap':(locks[0],cap),'lock_R_vs_cap':(locks[1],cap),'lock_L_vs_carrier':(locks[0],carrier),'lock_R_vs_carrier':(locks[1],carrier)}
    collision={k:overlap(*v) for k,v in pairs.items()}
    sweep={str(a):overlap(join(carrier,lid,mount,body,cap),stand.rotate((0,PIVOT_Y,PIVOT_Z),(1,PIVOT_Y,PIVOT_Z),a)) for a in list(range(0,-106,-15))+[-110,-113,-115,-117,-120,-125,-130]}
    mount_sweep={str(a):overlap(join(carrier,lid,cap),mate.rotate((0,MOUNT_Y,MOUNT_Z),(1,MOUNT_Y,MOUNT_Z),a)) for a in range(-45,46,15)}
    report={'valid_brep':valid,'nominal_overlap_mm3':collision,'stand_sweep_overlap_mm3':sweep,'representative_mate_sweep_overlap_mm3':mount_sweep,'polymer_volumes_cm3':{k:round(v.Volume()/1000,2) for k,v in parts.items()},'component_bounds_mm':{k:[round(v.BoundingBox().xlen,2),round(v.BoundingBox().ylen,2),round(v.BoundingBox().zlen,2)] for k,v in parts.items()},'notes':'Separate OEM mesh review required; no strength analysis, hardware or fit testing. Mount mate is a simplified rectangular arm excluding mating fingers and thumbscrew. Opening stop modeled; folded latch, hinge fasteners and strength remain unverified.'}
    (OUT/'geometry_check.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))
