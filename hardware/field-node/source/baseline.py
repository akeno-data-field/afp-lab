"""Optional comparison from the original concept BLENDs, passed as one directory."""
import json
from pathlib import Path
import sys
import bpy

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from print_geometry import POSES,check_mesh,measure
import build_d as d


def baseline(folder):
    records={}
    for mode in ("4W","6W"):
        bpy.ops.wm.open_mainfile(filepath=str(folder/f"D_{mode}.blend"))
        scene=bpy.context.scene
        parts={}
        for obj in list(scene.objects):
            if obj.type=="MESH" and obj.get("print_part"):
                parts.setdefault(obj["print_part"],[]).append(obj)
        data={}
        for name,objs in parts.items():
            base=objs[0]
            for extra in objs[1:]:
                d.boolean(base,extra,"UNION")
            # May contain disjoint proxy components from the old concept.
            data[name]={"geometry":check_mesh(base),
                        "poses":{p:measure(base,poses) for p,poses in POSES.items()}}
        records[mode]={"parts":data,"count":len(parts),"volume_mm3":round(sum(p["geometry"]["volume_mm3"] for p in data.values()),2)}
    return records


if __name__=="__main__":
    folder=Path(sys.argv[sys.argv.index("--")+1]).resolve()
    result=baseline(folder)
    (HERE.parent/"checks/baseline_geometry.json").write_text(json.dumps(result,indent=2))
    for name,info in result["4W"]["parts"].items():
        if name.startswith(("South","North")):
            print(name,info)
