# /// script
# requires-python = "==3.13.*"
# dependencies = ["pymupdf==2.3", "pillow==13.0.0"]
# ///
import json
import subprocess
import sys
import zipfile
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

from common import config, emit, sha256_file, HOME

VIDEO_HOSTS = ("youtube.com", "youtu.be", "vimeo.com", "twitch.tv", "tiktok.com", "dailymotion.com", "x.com", "twitter.com", "bilibili.com", "streamable.com")
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", "target", ".next", ".cache", ".idea", ".vs"}
EXT = {
    "text": {"md", "markdown", "txt", "rst", "adoc", "org", "tex", "csv", "tsv", "log"},
    "code": {"py", "js", "mjs", "cjs", "ts", "tsx", "jsx", "rs", "go", "java", "kt", "c", "h", "cpp", "hpp", "cc", "cs", "rb", "php", "swift", "lua", "luau", "sh", "ps1", "bat", "sql", "html", "css", "scss", "vue", "svelte", "json", "yaml", "yml", "toml", "ini", "xml", "gd", "glsl", "hlsl", "wgsl", "zig", "dart", "r", "jl", "ex", "exs", "hs", "ml", "scala", "nim", "pl"},
    "document": {"pdf", "docx", "pptx", "xlsx", "xls", "epub", "odt", "rtf", "ipynb"},
    "image": {"png", "jpg", "jpeg", "gif", "webp", "bmp", "tif", "tiff", "heic", "avif", "ico"},
    "layered2d": {"psd", "aseprite", "ase", "svg", "kra", "xcf"},
    "video": {"mp4", "mkv", "webm", "mov", "avi", "m4v", "wmv", "flv", "mpg", "mpeg", "ts"},
    "audio": {"mp3", "wav", "flac", "ogg", "opus", "m4a", "aac", "wma", "aiff", "aif"},
    "score": {"mid", "midi", "musicxml", "mxl", "abc", "krn"},
    "model3d": {"glb", "gltf", "fbx", "obj", "stl", "ply", "dae", "3ds", "3mf", "usdz", "usd", "usda", "usdc", "wrl", "vox", "amf", "off"},
    "blend": {"blend"},
    "archive": {"zip", "7z", "rar", "tar", "gz", "tgz"},
}
BY_EXT = {e: k for k, exts in EXT.items() for e in exts}
MAGIC = [
    (b"%PDF", "document", "pdf"), (b"\x89PNG", "image", "png"), (b"\xff\xd8\xff", "image", "jpg"), (b"GIF8", "image", "gif"),
    (b"BM", "image", "bmp"), (b"8BPS", "layered2d", "psd"), (b"glTF", "model3d", "glb"), (b"MThd", "score", "mid"),
    (b"Kaydara FBX Binary", "model3d", "fbx"), (b"BLENDER", "blend", "blend"), (b"fLaC", "audio", "flac"), (b"OggS", "audio", "ogg"),
    (b"ID3", "audio", "mp3"), (b"\x1aE\xdf\xa3", "video", "mkv"), (b"7z\xbc\xaf", "archive", "7z"), (b"Rar!", "archive", "rar"),
]


def sniff(path: Path) -> tuple[str, str]:
    ext = path.suffix.lower().lstrip(".")
    head = path.open("rb").read(64)
    for magic, kind, real in MAGIC:
        if head.startswith(magic):
            return kind, real
    if head[:4] == b"RIFF":
        return {b"WAVE": ("audio", "wav"), b"WEBP": ("image", "webp"), b"AVI ": ("video", "avi")}.get(head[8:12], ("unknown", ext))
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"heic", b"heix", b"mif1", b"avif"):
            return "image", "avif" if brand == b"avif" else "heic"
        return ("audio", "m4a") if brand in (b"M4A ", b"M4B ") else ("video", "mp4")
    if len(head) > 6 and head[4:6] == b"\xe0\xa5":
        return "layered2d", "aseprite"
    if head[:2] == b"\xff\xfb" or head[:2] == b"\xff\xf3":
        return "audio", "mp3"
    if head[:2] == b"PK":
        try:
            names = set(zipfile.ZipFile(path).namelist())
        except zipfile.BadZipFile:
            return "unknown", ext
        for marker, kind, real in (("word/document.xml", "document", "docx"), ("ppt/presentation.xml", "document", "pptx"), ("xl/workbook.xml", "document", "xlsx"), ("META-INF/container.xml", "document", "epub"), ("3D/3dmodel.model", "model3d", "3mf")):
            if marker in names:
                return kind, real
        if any(n.endswith((".usdc", ".usda", ".usd")) for n in names):
            return "model3d", "usdz"
        if any(n.endswith(".xml") for n in names) and "META-INF/container.xml" in names:
            return "score", "mxl"
        return "archive", "zip"
    if b"\x00" in head and ext not in BY_EXT:
        return "unknown", ext
    return BY_EXT.get(ext, "text" if b"\x00" not in head else "unknown"), ext


def media_seconds(path: Path) -> float | None:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True, timeout=60).stdout.strip()
        return round(float(out), 2)
    except (ValueError, subprocess.SubprocessError, FileNotFoundError):
        return None


def ledger_hit(sha: str | None, uri: str) -> str | None:
    path = HOME / "library.json"
    if not path.exists():
        return None
    try:
        items = json.loads(path.read_text(encoding="utf-8")).get("items", {})
    except json.JSONDecodeError:
        return None
    for iid, rec in items.items():
        src = rec.get("source", {})
        if (sha and src.get("sha256") == sha) or (not sha and src.get("uri") == uri):
            return iid
    return None


def probe_file(path: Path, budgets: dict) -> dict:
    kind, fmt = sniff(path)
    size = path.stat().st_size
    entry = {"input": str(path), "kind": kind, "format": fmt, "bytes": size}
    if size == 0:
        entry["kind"] = "empty"
        return entry
    entry["sha256"] = sha256_file(path)
    if fmt == "pdf":
        import pymupdf
        try:
            doc = pymupdf.open(path)
            entry["pages"] = doc.page_count
            entry["locked"] = bool(doc.needs_pass)
            entry["over_budget"] = doc.page_count > budgets["pdf_pages"]
        except Exception as e:
            entry["error"] = str(e)
    elif kind in ("video", "audio"):
        seconds = media_seconds(path)
        entry["seconds"] = seconds
        if seconds:
            entry["over_budget"] = seconds / 60 > budgets["media_minutes"]
    elif kind == "image":
        from PIL import Image
        try:
            with Image.open(path) as im:
                entry["size"] = list(im.size)
                entry["frames"] = getattr(im, "n_frames", 1)
        except Exception as e:
            entry["error"] = str(e)
    elif kind in ("text", "code"):
        try:
            entry["est_tokens"] = len(path.read_text(encoding="utf-8")) // 4
        except UnicodeDecodeError:
            entry["kind"] = "unknown"
    entry["seen"] = ledger_hit(entry["sha256"], str(path))
    return entry


def probe_dir(path: Path, budgets: dict) -> dict:
    if (path / "SKILL.md").exists():
        return {"input": str(path), "kind": "skill", "files": sum(1 for _ in path.rglob("*") if _.is_file())}
    counts, files, skipped = Counter(), 0, []
    for p in path.rglob("*"):
        if any(part in SKIP_DIRS for part in p.relative_to(path).parts):
            continue
        if p.is_file():
            if p.name.startswith(".env") or p.suffix in (".pem", ".key", ".pfx", ".p12"):
                skipped.append(str(p.relative_to(path)))
                continue
            files += 1
            counts[BY_EXT.get(p.suffix.lower().lstrip("."), "other")] += 1
    is_repo = (path / ".git").exists() or counts["code"] >= max(3, files // 3)
    return {
        "input": str(path), "kind": "repo" if is_repo else "folder", "files": files, "by_kind": dict(counts),
        "skipped_secrets": skipped, "over_budget": files > budgets["code_files"],
    }


def probe_url(url: str) -> dict:
    u = urlparse(url)
    host = u.netloc.lower().removeprefix("www.").removeprefix("m.")
    parts = [p for p in u.path.split("/") if p]
    if any(host == h or host.endswith("." + h) for h in VIDEO_HOSTS):
        kind = "video_url"
    elif host == "github.com" and (len(parts) == 2 or (len(parts) >= 4 and parts[2] == "tree")):
        kind = "repo_url"
    else:
        ext = Path(u.path).suffix.lower().lstrip(".")
        kind = "file_url" if BY_EXT.get(ext) not in (None, "code", "text") else "web"
    return {"input": url, "kind": kind, "seen": ledger_hit(None, url)}


def main(args: list[str]) -> None:
    budgets = config()["budgets"]
    out = []
    for raw in args:
        if raw.lower().startswith(("http://", "https://")):
            out.append(probe_url(raw))
            continue
        path = Path(raw).expanduser()
        if not path.exists():
            out.append({"input": raw, "kind": "missing", "error": "path not found"})
        elif path.is_dir():
            out.append(probe_dir(path.resolve(), budgets))
        else:
            try:
                out.append(probe_file(path.resolve(), budgets))
            except OSError as e:
                out.append({"input": raw, "kind": "unreadable", "error": str(e)})
    emit(out)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: probe.py <path|url>...", file=sys.stderr)
        sys.exit(2)
    main(sys.argv[1:])
