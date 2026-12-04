"""Create review views from CAD GLBs, not a production drawing."""
from pathlib import Path
import numpy as np
import trimesh
import vtk
from vtk.util.numpy_support import numpy_to_vtk,numpy_to_vtkIdTypeArray
from PIL import Image,ImageDraw,ImageFont
O=Path(__file__).resolve().parent

def actor(m,opacity=1.):
    pts=vtk.vtkPoints();pts.SetData(numpy_to_vtk(np.ascontiguousarray(m.vertices),deep=True))
    cells=vtk.vtkCellArray(); offsets=np.arange(0,3*(len(m.faces)+1),3,dtype=np.int64)
    cells.SetData(numpy_to_vtkIdTypeArray(offsets,deep=True),numpy_to_vtkIdTypeArray(np.asarray(m.faces,dtype=np.int64).ravel(),deep=True))
    p=vtk.vtkPolyData();p.SetPoints(pts);p.SetPolys(cells)
    n=vtk.vtkPolyDataNormals();n.SetInputData(p);n.ComputePointNormalsOn();n.ComputeCellNormalsOff();n.SetFeatureAngle(35);n.Update()
    mapper=vtk.vtkPolyDataMapper();mapper.SetInputConnection(n.GetOutputPort());mapper.ScalarVisibilityOff()
    a=vtk.vtkActor();a.SetMapper(mapper);prop=a.GetProperty();prop.SetColor(*(np.asarray(m.visual.face_colors[0,:3])/255));prop.SetAmbient(.46);prop.SetDiffuse(.72);prop.SetSpecular(.12);prop.SetSpecularPower(22);prop.SetOpacity(opacity)
    return a

def render(name,parts,pos,focus=(0,29,8),scale=42,size=(600,430),ghost=False):
    r=vtk.vtkRenderer();r.SetBackground(.95,.955,.96);w=vtk.vtkRenderWindow();w.SetOffScreenRendering(1);w.SetSize(*size);w.SetMultiSamples(4);w.AddRenderer(r)
    for k,m in parts.items():r.AddActor(actor(m,.18 if ghost and k=='carrier' else .25 if k=='holder_envelope' else 1.))
    c=r.GetActiveCamera();c.SetPosition(*pos);c.SetFocalPoint(*focus);c.SetViewUp(0,1,0);c.ParallelProjectionOn();c.SetParallelScale(scale);r.ResetCameraClippingRange();w.Render()
    f=vtk.vtkWindowToImageFilter();f.SetInput(w);f.Update();writer=vtk.vtkPNGWriter();writer.SetInputConnection(f.GetOutputPort());writer.SetFileName(str(O/(name+'.png')));writer.Write();w.Finalize()

for label,path in [('A',O),('B',O/'jst_priority')]:
    fold=trimesh.load(path/'assembly_oem_review.glb',force='scene'); service=trimesh.load(path/'assembly_service.glb',force='scene')
    render(label+'_side',fold.geometry,(220,29,8),scale=42,size=(600,430))
    refs={k:v for k,v in service.geometry.items() if k in ('carrier','holder_envelope','cell_proxy','bq25185_envelope','tps61023_envelope','JST_batt_keepout','JST_load_keepout')}
    render(label+'_layout',refs,(0,29,-180),scale=42,size=(600,430),ghost=True)
    # OEM review with exact-size power envelopes and nominal connector clearance.
    scene=trimesh.Scene()
    for k,m in fold.geometry.items():scene.add_geometry(m.copy(),geom_name=k,node_name=k)
    for k,m in refs.items():
        if k!='carrier':scene.add_geometry(m.copy(),geom_name=k,node_name=k)
    scene.export(path/'assembly_power_review.glb')
old=trimesh.load(O.parent/'AFP_Mobile_Node_Rev0_2_Prototype'/'assembly_oem_review.glb',force='scene')
render('P0_side',old.geometry,(220,29,8),scale=42,size=(600,430))
font=lambda n,b=False:ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans'+('-Bold' if b else '')+'.ttf',n)
canvas=Image.new('RGB',(1840,1080),'white');d=ImageDraw.Draw(canvas)
d.text((24,17),'AFP MOBILE NODE  /  POWER PACKAGING REVIEW',fill='#243b38',font=font(34,True));d.text((24,65),'Identical maximum width and depth  /  direct bottom USB-C charging',fill='#546861',font=font(21))
for i,(f,l,sub) in enumerate([('P0_side','P0  /  previous','65.04 mm high'),('A_side','P1-A  /  compact','66.04 mm high'),('B_side','P1-B  /  JST priority','71.04 mm high')]):
    x=12+i*610;d.text((x+10,106),l,font=font(23,True),fill='#243b38');d.text((x+10,137),sub,font=font(17),fill='#546861');canvas.paste(Image.open(O/(f+'.png')).convert('RGB'),(x,165))
for i,(f,l) in enumerate([('A_layout','P1-A  /  board envelopes'),('B_layout','P1-B  /  board + connector keepouts')]):
    x=12+i*610;d.text((x+10,617),l,font=font(20,True),fill='#243b38');canvas.paste(Image.open(O/(f+'.png')).convert('RGB'),(x,650))
for i,(color,title,desc) in enumerate([('#4d8b72','18650 / holder','77 x 20.6 x 20.8 mm assumed'),('#2966a6','BQ25185 #6091','32 x 26.3 x 7.2 mm'),('#9159a8','TPS61023 #4654','17.8 x 11.3 x 5.6 mm'),('#c79c3b','JST keepouts (B only)','6 mm beyond board edge')]):
    y=654+i*78;d.rounded_rectangle((1250,y,1281,y+31),radius=4,fill=color);d.text((1295,y),title,font=font(19,True),fill='#243b38');d.text((1295,y+28),desc,font=font(15),fill='#546861')
d.text((1250,980),'Review only. Actual plugs, wire bends,',font=font(15),fill='#546861');d.text((1250,1002),'fasteners and thermal behavior TBD.',font=font(15),fill='#546861')
canvas.save(O/'power_layout_review.png')
