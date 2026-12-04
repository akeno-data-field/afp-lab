"""Measure old and refined assemblies with the same exclusion list."""
import json
from pathlib import Path
import sys

import bpy
import numpy as np

SRC=Path(__file__).resolve().parent
sys.path.insert(0,str(SRC))
from print_geometry import geometry

EXCLUDE={"ENV arm","ENV head","ENV shield","Routing","Reference pole","Temporary","Service gauges"}


def envelope(path):
    bpy.ops.wm.open_mainfile(filepath=str(path))
    sets=[geometry(o)[0] for o in bpy.context.scene.objects if o.type=="MESH" and
          o.get("assembly_group") not in EXCLUDE]
    return np.round(np.ptp(np.concatenate(sets),axis=0),2).tolist()


def main():
    original=Path(sys.argv[sys.argv.index("--")+1]).resolve()
    here=SRC.parent
    rows={}
    for label in ("4W","6W"):
        rows[label]={"original_xyz_mm":envelope(original/f"D_{label}.blend"),
                     "P01_xyz_mm":envelope(here/"models"/f"RevP01_{label}.blend")}
    (here/"checks/assembly_envelopes.json").write_text(json.dumps(rows,indent=2))


if __name__=="__main__":
    main()
