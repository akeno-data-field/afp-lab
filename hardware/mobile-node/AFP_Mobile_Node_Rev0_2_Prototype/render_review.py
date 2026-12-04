"""Render OEM-integrated review scenes; uses input GLBs, not synthetic device models."""
from pathlib import Path
import sys
import numpy as np
import trimesh
import vtk
from vtk.util.numpy_support import numpy_to_vtk,numpy_to_vtkIdTypeArray
from PIL import Image,ImageDraw,ImageFont
O=Path(__file__).resolve().parent
S=trimesh.load(O/'assembly_oem_review.glb',force='scene')
OEM={k:v for k,v in S.geometry.items() if k.startswith('oem_')}
new={k:v for k,v in S.geometry.items() if not k.startswith('oem_')}
old_path=Path(sys.argv[1]) if len(sys.argv)>1 else O.parent/'AFP_Mobile_Node_OEM_Review/assembly_oem_review.glb'
old=trimesh.load(old_path,force='scene') if old_path.exists() else None
open_s=trimesh.load(O/'assembly_stand_open.glb',force='scene')
service=trimesh.load(O/'assembly_service.glb',force='scene')
open_parts={**OEM,**new,'stand':open_s.geometry['stand']}
service_parts={**OEM,**{k:v for k,v in new.items() if k!='battery_lid'},'cell_proxy':service.geometry['cell_proxy'],'board_keepout':service.geometry['board_keepout']}
for name,parts in [('assembly_oem_stand_open',open_parts),('assembly_oem_service',service_parts)]:
    scene=trimesh.Scene()
    for k,m in parts.items():scene.add_geometry(m.copy(),node_name=k,geom_name=k)
    scene.export(O/(name+'.glb'))

def actor(m):
    pts=vtk.vtkPoints();pts.SetData(numpy_to_vtk(np.ascontiguousarray(m.vertices),deep=True))
    cells=vtk.vtkCellArray(); offsets=np.arange(0,3*(len(m.faces)+1),3,dtype=np.int64)
    cells.SetData(numpy_to_vtkIdTypeArray(offsets,deep=True),numpy_to_vtkIdTypeArray(np.asarray(m.faces,dtype=np.int64).ravel(),deep=True))
    p=vtk.vtkPolyData();p.SetPoints(pts);p.SetPolys(cells)
    n=vtk.vtkPolyDataNormals();n.SetInputData(p);n.ComputePointNormalsOn();n.ComputeCellNormalsOff();n.SetFeatureAngle(35);n.Update()
    mapper=vtk.vtkPolyDataMapper();mapper.SetInputConnection(n.GetOutputPort());mapper.ScalarVisibilityOff()
    a=vtk.vtkActor();a.SetMapper(mapper);prop=a.GetProperty();prop.SetColor(*(np.asarray(m.visual.face_colors[0,:3])/255));prop.SetAmbient(.46);prop.SetDiffuse(.72);prop.SetSpecular(.15);prop.SetSpecularPower(22)
    return a

def render(name,parts,pos,focus=(0,30,8),scale=46,size=(700,480)):
    r=vtk.vtkRenderer();r.SetBackground(.945,.953,.953);w=vtk.vtkRenderWindow();w.SetOffScreenRendering(1);w.SetSize(*size);w.SetMultiSamples(4);w.AddRenderer(r)
    for k,m in parts.items():r.AddActor(actor(m))
    c=r.GetActiveCamera();c.SetPosition(*pos);c.SetFocalPoint(*focus);c.SetViewUp(0,1,0);c.ParallelProjectionOn();c.SetParallelScale(scale);r.ResetCameraClippingRange();w.Render()
    f=vtk.vtkWindowToImageFilter();f.SetInput(w);f.Update();writer=vtk.vtkPNGWriter();writer.SetInputConnection(f.GetOutputPort());writer.SetFileName(str(O/(name+'.png')));writer.Write();w.Finalize()

views=[('front','01  Front / OEM geometry',{**OEM,**new},(105,78,-190)),('rear','02  Rear / tapered shell',{**OEM,**new},(105,75,190)),('stand_open','03  Stand deployed / 148 deg',open_parts,(-125,70,190)),('battery_access','04  Battery lid removed',service_parts,(65,90,210))]
for name,_,parts,pos in views:render(name,parts,pos)
render('carrier_internal',{'carrier':new['carrier']},(100,68,-190),focus=(0,26,8))
if old is not None:render('old_side',old.geometry,(220,30,10),focus=(0,30,10),scale=42,size=(700,490))
render('new_side',S.geometry,(220,30,10),focus=(0,30,10),scale=42,size=(700,490))
font=lambda n,b=False:ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans'+('-Bold' if b else '')+'.ttf',n)
canvas=Image.new('RGB',(1440,1148),'white');d=ImageDraw.Draw(canvas)
d.text((24,17),'AFP MOBILE NODE  /  REV.0.2',fill='#243b38',font=font(34,True));d.text((25,65),'TAPERED BACK  /  OEM MESH  /  -14.7% POLYMER VOLUME',fill='#546861',font=font(19))
for i,(name,label,*_) in enumerate(views):
    x=12+i%2*718;y=102+i//2*520
    d.text((x+7,y),label,fill='#293f3b',font=font(22,True));canvas.paste(Image.open(O/(name+'.png')).convert('RGB'),(x,y+32))
d.text((24,1130),'Review model. Antenna absent in supplied OEM STL; battery is a reference envelope.',fill='#52665f',font=font(15))
canvas.save(O/'design_preview.png')
if old is not None:
    canvas=Image.new('RGB',(1440,645),'white');d=ImageDraw.Draw(canvas);d.text((24,17),'SIDE PROFILE  /  REVISION COMPARISON',fill='#243b38',font=font(32,True))
    for i,(nm,label) in enumerate([('old_side','REV.0.1  /  62.93 mm'),('new_side','REV.0.2  /  60.93 mm')]):
        x=12+i*718;d.text((x+12,72),label,font=font(24,True),fill='#243b38');canvas.paste(Image.open(O/(nm+'.png')),(x,110))
    d.text((25,615),'Same scale; antenna omitted. Total thickness includes mount.',font=font(17),fill='#52665f');canvas.save(O/'comparison.png')
