"""Screen the original main shells for a diagonal orientation before changing the geometry."""
import itertools
import json
import math
from pathlib import Path
import sys

import bpy
import numpy as np
from mathutils import Euler,Matrix

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from print_geometry import geometry,measure


def main():
    base=Path(sys.argv[sys.argv.index("--")+1]).resolve()
    bpy.ops.wm.open_mainfile(filepath=str(base))
    objects=[o for o in bpy.context.scene.objects if o.get("print_part") in
             ("South power shell","South radio shell","North cowl clamp and DLight seat")]
    logs={}
    for obj in objects:
        verts,faces=geometry(obj)
        best=None
        for angles in itertools.product(range(0,181,15),range(0,181,15),range(0,91,15)):
            matrix=Euler(tuple(math.radians(a) for a in angles),"XYZ").to_matrix()
            dims=np.ptp(verts @ np.array(matrix).T,axis=0)
            q=max(dims[0]+12,dims[1]+12,dims[2]+6)
            if best is None or q<best[0]:
                best=(q,angles,matrix)
        assert best
        q,angles,matrix=best
        logs[obj["print_part"]]={"screening_step_degrees":15,
            "minimum_worst_dimension_including_xy_12_z_6_mm":round(float(q),2),
            "xyz_angles_deg":angles,"CAD":measure(obj,matrix)}
    (HERE.parent/"checks/baseline_diagonal_screen.json").write_text(json.dumps(logs,indent=2))
    print(json.dumps(logs,indent=2))


if __name__=="__main__":
    main()
