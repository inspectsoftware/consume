# /// script
# requires-python = "==3.13.*"
# dependencies = ["pillow==13.0.0", "psd-tools==1.28.0", "aseprite-reader==1.1.0", "numpy==2.5.5"]
# ///
import argparse
import subprocess
from pathlib import Path

from PIL import ExifTags, Image, ImageOps

from common import emit, fail, user_path, work_dir

MAX_EDGE = 1568
LAYERS_SHOWN = 200
EXIF_KEEP = {"Make", "Model", "LensModel", "DateTimeOriginal", "DateTime", "Software", "Artist", "Copyright", "ExposureTime", "FNumber", "ISOSpeedRatings", "FocalLength", "ImageDescription"}


def fit(im: Image.Image) -> Image.Image:
    im = ImageOps.exif_transpose(im)
    if max(im.size) > MAX_EDGE:
        im = im.copy()
        im.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
    return im


def palette(im: Image.Image, colors: int = 8) -> list[dict]:
    small = im.convert("RGBA")
    small.thumbnail((200, 200))
    rgb = Image.new("RGB", small.size, (255, 255, 255))
    rgb.paste(small, mask=small.getchannel("A"))
    q = rgb.quantize(colors=colors, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()
    counts = sorted(q.getcolors(), reverse=True)
    total = sum(c for c, _ in counts)
    return [{"hex": "#%02x%02x%02x" % tuple(pal[i * 3:i * 3 + 3]), "share": round(c / total, 3)} for c, i in counts if c / total >= 0.01]


def exif(im: Image.Image) -> dict:
    raw = im.getexif()
    tags = {ExifTags.TAGS.get(k, str(k)): v for k, v in {**raw, **raw.get_ifd(0x8769)}.items()}
    return {k: str(v)[:200] for k, v in tags.items() if k in EXIF_KEEP}


def save(im: Image.Image, target: Path) -> str:
    fit(im).convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB").save(target)
    return str(target)


def sheet(frames: list[Image.Image], target: Path) -> str:
    cell = 384
    cols = min(4, len(frames))
    rows = (len(frames) + cols - 1) // cols
    canvas = Image.new("RGBA", (cell * cols, cell * rows), (40, 40, 40, 255))
    for i, f in enumerate(frames):
        f = f.convert("RGBA")
        f.thumbnail((cell, cell), Image.Resampling.NEAREST if max(f.size) < cell // 2 else Image.Resampling.LANCZOS)
        if max(f.size) < cell // 2:
            scale = (cell // 2) // max(f.size)
            f = f.resize((f.width * scale, f.height * scale), Image.Resampling.NEAREST)
        canvas.paste(f, ((i % cols) * cell, (i // cols) * cell), f)
    canvas.save(target)
    return str(target)


def raster(path: Path, out: Path) -> dict:
    with Image.open(path) as im:
        n = getattr(im, "n_frames", 1)
        info = {"size": list(im.size), "mode": im.mode, "format": im.format, "frames": n, "has_alpha": "A" in im.getbands() or "transparency" in im.info, "exif": exif(im)}
        if n > 1:
            picks = sorted({int(i * (n - 1) / 7) for i in range(8)})
            frames = []
            for i in picks:
                im.seek(i)
                frames.append(im.copy())
            info["contact_sheet"] = sheet(frames, out / "frames.png")
            im.seek(0)
        info["view"] = save(im, out / "view.png")
        info["palette"] = palette(im)
    return info


def psd(path: Path, out: Path) -> dict:
    from psd_tools import PSDImage

    doc = PSDImage.open(path)

    def walk(layers, depth=0):
        rows = []
        for layer in layers:
            blend = str(layer.blend_mode).split(".")[-1].lower()
            traits = [layer.kind, "" if blend in ("normal", "pass_through") else blend, "" if layer.opacity == 255 else f"{layer.opacity / 255:.0%}",
                      "" if layer.visible else "hidden", f"text: {layer.text[:200]!r}" if layer.kind == "type" else ""]
            rows.append("  " * depth + f"{layer.name} [{', '.join(t for t in traits if t)}] {'x'.join(map(str, layer.size))}@{layer.left},{layer.top}")
            if layer.is_group():
                rows += walk(layer, depth + 1)
        return rows

    composite = doc.composite()
    layers = walk(doc)
    (out / "layers.txt").write_text("\n".join(layers), encoding="utf-8")
    return {"size": [doc.width, doc.height], "color_mode": str(doc.color_mode).split(".")[-1], "layer_count": len(layers), "layers": layers[:LAYERS_SHOWN], "all_layers": str(out / "layers.txt"),
            "view": save(composite, out / "view.png"), "palette": palette(composite)}


def simple(obj) -> dict:
    return {k: v for k, v in vars(obj).items() if isinstance(v, (str, int, float, bool)) and not k.startswith("_")}


def aseprite(path: Path, out: Path) -> dict:
    from aseprite_reader import AsepriteFile
    from aseprite_reader.render import frame_to_image

    f = AsepriteFile(path)
    frames = [frame_to_image(f, fr) for fr in f.frames]
    picks = frames if len(frames) <= 16 else [frames[int(i * (len(frames) - 1) / 15)] for i in range(16)]
    return {"header": simple(f.header), "frames": len(frames), "durations_ms": [getattr(fr, "duration", None) for fr in f.frames][:64],
            "tags": [simple(t) for t in f.tags], "layers": [simple(l) for l in f.layers],
            "contact_sheet": sheet(picks, out / "frames.png"), "view": save(frames[0], out / "view.png"), "palette": palette(frames[0])}


def svg(path: Path, out: Path) -> dict:
    import re

    text = path.read_text(encoding="utf-8", errors="replace")
    snap = Path(__file__).with_name("snap.mjs")
    res = subprocess.run(["node", str(snap), str(path), str(out / "view.png")], capture_output=True, text=True)
    return {"elements": dict(sorted({t: len(re.findall(rf"<{t}\b", text)) for t in ("path", "rect", "circle", "ellipse", "line", "polygon", "polyline", "text", "g", "use", "image", "linearGradient", "radialGradient", "filter", "animate")}.items())),
            "text": re.findall(r"<text[^>]*>([^<]{1,200})</text>", text)[:50], "viewBox": (re.search(r'viewBox="([^"]+)"', text) or [None, None])[1],
            "colors": sorted(set(re.findall(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b", text)))[:40],
            "view": str(out / "view.png") if res.returncode == 0 else None, "render_error": res.stderr[-300:] if res.returncode else None}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--id", required=True)
    a = ap.parse_args()
    path = user_path(a.path)
    out = work_dir(a.id)
    ext = path.suffix.lower()
    try:
        if ext == ".psd" or path.open("rb").read(4) == b"8BPS":
            info = psd(path, out)
        elif ext in (".aseprite", ".ase"):
            info = aseprite(path, out)
        elif ext == ".svg":
            info = svg(path, out)
        else:
            info = raster(path, out)
    except Exception as e:
        fail(f"could not read image: {e}")
    emit({"ok": True, **info})


if __name__ == "__main__":
    main()
