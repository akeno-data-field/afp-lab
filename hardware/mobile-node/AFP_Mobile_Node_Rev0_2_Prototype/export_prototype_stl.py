"""Export Rev.0.2-P0 mechanical trial STLs from the existing STEP parts.
No change to Rev.0.2 geometry; no powered-battery or bicycle-use approval.
Run with Python, CadQuery, trimesh and numpy. All dimensions are mm.
"""
from pathlib import Path
import json
import cadquery as cq
import trimesh

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'prototype_stl'
OUT.mkdir(exist_ok=True)
NAMES = ('carrier', 'battery_lid', 'gopro_adapter', 'upper_lock_L', 'upper_lock_R', 'stand')

def export(name, shape):
    if not shape.isValid() or len(shape.Solids()) != 1:
        raise ValueError(f'{name}: invalid or multiple B-rep solids')
    target = OUT / f'{name}.stl'
    cq.exporters.export(shape, str(target), tolerance=0.05, angularTolerance=0.12)
    mesh = trimesh.load_mesh(target, process=True)
    if not mesh.is_volume or len(mesh.split()) != 1:
        raise ValueError(f'{name}: STL is not a single closed oriented volume')
    delta = abs(mesh.volume-shape.Volume()) / shape.Volume()
    if delta > .015:
        raise ValueError(f'{name}: STL volume differs excessively from STEP')
    return {'file': target.name, 'watertight': bool(mesh.is_watertight),
            'winding_consistent': bool(mesh.is_winding_consistent),
            'solid_count': 1, 'triangles': len(mesh.faces),
            'bounds_mm': [round(float(x), 3) for x in mesh.extents],
            'step_volume_mm3': round(shape.Volume(), 3),
            'stl_volume_mm3': round(float(mesh.volume), 3),
            'relative_volume_difference_pct': round(100*delta, 4)}

report = {}
parts = {n: cq.importers.importStep(str(ROOT / (n+'.step'))).val() for n in NAMES}
for n, shape in parts.items():
    report[n] = export(n, shape)
# Optional inert plastic gauges: solid proxy envelopes, not real battery holders or electronics.
# The design uses a 77 x 20.6 x 20.8 mm holder and a 50 x 14 x 7 mm board keepout.
for n, dims in {'GAUGE_holder_77x20p6x20p8': (77,20.6,20.8),
                'GAUGE_board_50x14x7': (50,14,7)}.items():
    report[n] = export(n, cq.Solid.makeBox(*dims))
(ROOT / 'prototype_stl_check.json').write_text(json.dumps(report, indent=2))
# Verify the actual nominal clear volumes carved from the carrier. No holder leads,
# plugs, cable bends, insulation, or screw hardware are included in this check.
carrier = parts['carrier']
volumes = {
    'holder_keepout': ((-38.5,24.2,1.85),(77,20.6,20.8)),
    'board_keepout': ((-25,6,2),(50,14,7)),
    'battery_to_board_passage': ((-3,20.4,2.1),(6,3.9,5.4)),
    'board_to_side_exit': ((27.8,10,3),(17.4,4,5)),
}
check = {}
for n, (pos, dims) in volumes.items():
    probe = cq.Solid.makeBox(*dims, cq.Vector(*pos))
    check[n] = {'origin_mm': pos, 'size_xyz_mm': dims,
                'intersection_with_carrier_mm3': round(probe.intersect(carrier).Volume(), 6)}
(ROOT / 'power_fit_check.json').write_text(json.dumps(check, indent=2))
print(json.dumps({'stl_count':len(report),'all_valid':True,'power_fit_check':check},indent=2))
