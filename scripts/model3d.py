# /// script
# requires-python = "==3.13.*"
# dependencies = ["trimesh==5.2.5", "numpy==2.5.5", "pillow==13.0.0"]
# ///
import argparse
import json
import shutil
import struct
import subprocess
from pathlib import Path

from common import emit, user_path, work_dir

TRIMESH_FORMATS = {".glb", ".gltf", ".obj", ".stl", ".ply", ".off", ".3mf"}
SCRIPTS = Path(__file__).parent


def gltf_json(path: Path) -> dict | None:
    if path.suffix.lower() == ".gltf":
        return json.loads(path.read_text(encoding="utf-8"))
    if path.suffix.lower() == ".glb":
        data = path.read_bytes()
        if data[:4] != b"glTF":
            return None
        length = struct.unpack_from("<I", data, 12)[0]
        return json.loads(data[20:20 + length])
    return None


def gltf_facts(doc: dict) -> dict:
    return {
        "generator": doc.get("asset", {}).get("generator"),
        "nodes": len(doc.get("nodes", [])),
        "materials": [m.get("name") for m in doc.get("materials", [])],
        "textures": len(doc.get("textures", [])),
        "skins": [{"name": s.get("name"), "joints": len(s.get("joints", []))} for s in doc.get("skins", [])],
        "animations": [{"name": a.get("name"), "channels": len(a.get("channels", []))} for a in doc.get("animations", [])],
        "extensions": doc.get("extensionsUsed", []),
        "morph_targets": sum(len(p.get("targets", [])) for m in doc.get("meshes", []) for p in m.get("primitives", [])),
    }


def mesh_facts(path: Path) -> dict:
    import trimesh

    scene = trimesh.load(path, force="scene")
    meshes = list(scene.geometry.values())
    if not meshes:
        return {"error": "no geometry"}
    combined = trimesh.util.concatenate([m for m in meshes if isinstance(m, trimesh.Trimesh)]) if any(isinstance(m, trimesh.Trimesh) for m in meshes) else None
    facts = {
        "geometries": len(meshes),
        "vertices": int(sum(len(m.vertices) for m in meshes)),
        "faces": int(sum(len(getattr(m, "faces", [])) for m in meshes)),
        "bounds": scene.bounds.round(4).tolist() if scene.bounds is not None else None,
        "extents": scene.extents.round(4).tolist() if scene.extents is not None else None,
        "units": scene.units,
        "has_uv": any(getattr(getattr(m, "visual", None), "uv", None) is not None for m in meshes),
    }
    if combined is not None:
        facts |= {
            "watertight": bool(combined.is_watertight),
            "winding_consistent": bool(combined.is_winding_consistent),
            "euler_number": int(combined.euler_number),
            "area": round(float(combined.area), 4),
            "volume": round(float(combined.volume), 4) if combined.is_watertight else None,
        }
    return facts


def contact_sheet(images: list[str], target: Path) -> str:
    from PIL import Image, ImageDraw

    cell, cols = 384, min(4, len(images))
    canvas = Image.new("RGB", (cell * cols, cell * -(-len(images) // cols)))
    for i, image in enumerate(images):
        with Image.open(image) as view:
            canvas.paste(view.convert("RGB").resize((cell, cell), Image.Resampling.LANCZOS), (i % cols * cell, i // cols * cell))
        ImageDraw.Draw(canvas).text((i % cols * cell + 8, i // cols * cell + 8), Path(image).stem, fill="white")
    canvas.save(target)
    return str(target)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--id", required=True)
    ap.add_argument("--views", type=int, default=8)
    a = ap.parse_args()
    path = user_path(a.path).resolve()
    out = work_dir(a.id)
    result = {"ok": True, "format": path.suffix.lower().lstrip(".")}
    if path.suffix.lower() in TRIMESH_FORMATS:
        try:
            result["mesh"] = mesh_facts(path)
        except Exception as e:
            result["mesh"] = {"error": str(e)}
    try:
        doc = gltf_json(path)
        if doc:
            result["gltf"] = gltf_facts(doc)
    except (json.JSONDecodeError, struct.error, UnicodeDecodeError) as e:
        result["gltf"] = {"error": str(e)}
    if not (SCRIPTS / "node_modules" / "three").exists():
        subprocess.run([shutil.which("npm") or "npm", "install", "--silent"], cwd=SCRIPTS)
    res = subprocess.run(["node", str(SCRIPTS / "render3d.mjs"), str(path), str(out / "renders"), str(a.views)], capture_output=True, text=True, timeout=300)
    try:
        render = json.loads(res.stdout.strip().splitlines()[-1])
        images = render.pop("images", [])
        if images:
            render |= {"sheet": contact_sheet(images, out / "sheet.png"), "views_dir": str(out / "renders"), "views": len(images)}
        result["render"] = render
    except (IndexError, json.JSONDecodeError):
        result["render"] = {"ok": False, "reason": (res.stderr or "render failed")[-400:]}
    if not result["render"].get("ok") and "error" in result.get("mesh", {"error": True}):
        result["ok"] = False
    emit(result)


if __name__ == "__main__":
    main()
