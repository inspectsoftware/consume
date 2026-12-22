# /// script
# requires-python = "==3.13.*"
# dependencies = ["bpy==5.3.1"]
# ///
import argparse
import json
from pathlib import Path

import bpy

from common import emit, user_path, work_dir

OBJECTS_SHOWN = 60


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--id", required=True)
    a = ap.parse_args()
    bpy.ops.wm.open_mainfile(filepath=str(user_path(a.path).resolve()))
    scene = bpy.context.scene
    objects = [{"name": o.name, "type": o.type, "modifiers": [m.type for m in getattr(o, "modifiers", [])],
                "materials": [s.material.name for s in getattr(o, "material_slots", []) if s.material],
                "vertices": len(o.data.vertices) if o.type == "MESH" else None,
                "polygons": len(o.data.polygons) if o.type == "MESH" else None} for o in scene.objects]
    facts = {
        "scene": scene.name, "frame_range": [scene.frame_start, scene.frame_end], "fps": scene.render.fps,
        "render_engine": scene.render.engine, "unit_system": scene.unit_settings.system, "objects": objects,
        "materials": [m.name for m in bpy.data.materials], "actions": [a.name for a in bpy.data.actions],
        "node_groups": [g.name for g in bpy.data.node_groups], "images": [i.name for i in bpy.data.images][:100],
        "collections": [c.name for c in bpy.data.collections],
    }
    out = work_dir(a.id)
    glb = out / "export.glb"
    bpy.ops.export_scene.gltf(filepath=str(glb), export_format="GLB", export_animations=True)
    (out / "blend.json").write_text(json.dumps(facts, indent=1), encoding="utf-8")
    emit({"ok": True, **facts, "objects": objects[:OBJECTS_SHOWN], "object_count": len(objects), "all_facts": str(out / "blend.json"), "glb": str(glb), "next": "run model3d.py on the glb for renders"})


if __name__ == "__main__":
    main()
