# /// script
# requires-python = "==3.13.*"
# dependencies = [
#   "faster-whisper==1.2.1",
#   "nvidia-cublas-cu12>=12,<13; sys_platform != 'darwin'",
#   "nvidia-cudnn-cu12>=9,<10; sys_platform != 'darwin'",
#   "yt-dlp[default,curl-cffi]==2026.12.12",
#   "numpy==2.5.5",
# ]
# ///
import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from common import emit, fail, redact, work_dir, write_chunks

MAX_FRAMES = 120


def ff(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["ffmpeg", "-hide_banner", "-y", *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


def seconds_of(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout
    try:
        return float(out.strip())
    except ValueError:
        return 0.0


def has_stream(path: Path, kind: str) -> bool:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", kind, "-show_entries", "stream=index", "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout
    return bool(out.strip())


def fetch(url: str, out: Path, max_minutes: float) -> dict:
    base = [sys.executable, "-m", "yt_dlp", "--js-runtimes", "node", "--no-playlist", "--restrict-filenames", "-o", str(out / "source.%(ext)s")]
    info = subprocess.run(base + ["-J", url], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if info.returncode:
        return {"ok": False, "reason": info.stderr.strip().splitlines()[-1] if info.stderr.strip() else "yt-dlp failed"}
    meta = json.loads(info.stdout)
    langs = [l for l in ("en", "en-orig") if l in (meta.get("subtitles") or {}) or l in (meta.get("automatic_captions") or {})]
    lang = meta.get("language") or "en"
    if lang not in langs and (lang in (meta.get("subtitles") or {}) or lang in (meta.get("automatic_captions") or {})):
        langs.insert(0, lang)
    if langs:
        subprocess.run(base + ["--skip-download", "--write-subs", "--write-auto-subs", "--sub-langs", ",".join(langs[:2]), "--convert-subs", "srt", url], capture_output=True)
    summary = {
        "title": meta.get("title"), "uploader": meta.get("uploader"), "duration": meta.get("duration"), "upload_date": meta.get("upload_date"),
        "webpage_url": meta.get("webpage_url"), "license": meta.get("license"), "description": (meta.get("description") or "")[:3000],
        "chapters": [{"start": c["start_time"], "title": c["title"]} for c in meta.get("chapters") or []],
    }
    (out / "meta.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    if (meta.get("duration") or 0) / 60 > max_minutes:
        return {"ok": True, "downloaded": None, "over_budget": True, "meta": summary, "captions": [str(p) for p in out.glob("source*.srt")]}
    dl = subprocess.run(base + ["-f", "bv*[height<=720]+ba/b[height<=720]/b", "--merge-output-format", "mp4", url], capture_output=True, text=True, encoding="utf-8", errors="replace")
    files = [p for p in out.glob("source.*") if p.suffix not in (".srt", ".vtt", ".json", ".part")]
    if dl.returncode or not files:
        return {"ok": False, "reason": (dl.stderr.strip().splitlines() or ["download failed"])[-1], "meta": summary, "captions": [str(p) for p in out.glob("source*.srt")]}
    return {"ok": True, "downloaded": str(files[0]), "meta": summary, "captions": [str(p) for p in out.glob("source*.srt")]}


def frames(path: Path, out: Path, scene: float) -> dict:
    fdir = out / "frames"
    fdir.mkdir(exist_ok=True)
    total = seconds_of(path)
    res = ff("-i", str(path), "-vf", f"select='gt(scene,{scene})',showinfo,scale='min(1280,iw)':-2", "-fps_mode", "vfr", "-frames:v", str(MAX_FRAMES), str(fdir / "scene-%04d.jpg"))
    stamps = [float(t) for t in re.findall(r"pts_time:([\d.]+)", res.stderr)]
    if len(stamps) < 6 and total:
        step = max(total / 24, 1)
        for p in fdir.glob("scene-*.jpg"):
            p.unlink()
        ff("-i", str(path), "-vf", f"fps=1/{step},scale='min(1280,iw)':-2", "-frames:v", str(MAX_FRAMES), str(fdir / "scene-%04d.jpg"))
        stamps = [round(i * step, 2) for i in range(len(list(fdir.glob("scene-*.jpg"))))]
    names = sorted(fdir.glob("scene-*.jpg"))
    index = [{"frame": p.name, "t": round(t, 2), "ts": f"{int(t // 60):02d}:{int(t % 60):02d}"} for p, t in zip(names, stamps)]
    (fdir / "index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    sheets = []
    if names:
        sheet_step = max(total / 64, 0.5) if total else 1
        ff("-i", str(path), "-vf", f"fps=1/{sheet_step},scale=384:-2,drawtext=text='%{{pts\\:hms}}':x=4:y=4:fontsize=18:fontcolor=white:box=1:boxcolor=black@0.6,tile=4x4", "-fps_mode", "vfr", str(out / "sheet-%02d.jpg"))
        sheets = [str(p) for p in sorted(out.glob("sheet-*.jpg"))]
    return {"frames": [str(p) for p in names], "frame_index": str(fdir / "index.json"), "sheets": sheets, "seconds": round(total, 2)}


def load_cuda_dlls() -> None:
    spec = importlib.util.find_spec("nvidia")
    if not spec or not spec.submodule_search_locations:
        return
    for b in Path(spec.submodule_search_locations[0]).glob("*/bin"):
        os.add_dll_directory(str(b))
        os.environ["PATH"] = str(b) + os.pathsep + os.environ["PATH"]


def transcribe(path: Path, out: Path, device: str, language: str | None, limit: float | None) -> dict:
    import numpy as np

    load_cuda_dlls()
    from faster_whisper import WhisperModel

    cut = ["-t", str(limit)] if limit else []
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), *cut, "-vn", "-f", "f32le", "-ac", "1", "-ar", "16000", "-"], capture_output=True)
    if pcm.returncode:
        fail("could not decode audio", detail=pcm.stderr.decode(errors="replace")[-300:])
    audio = np.frombuffer(pcm.stdout, np.float32)
    if not audio.size or float(np.abs(audio).max()) < 1e-4:
        return {"empty": True}
    model = None
    for dev, ctype in ([("cuda", "float16"), ("cuda", "int8_float16")] if device in ("auto", "cuda") else []) + [("cpu", "int8")]:
        try:
            model = WhisperModel("turbo", device=dev, compute_type=ctype)
            started = time.time()
            segs, info = model.transcribe(audio, vad_filter=True, language=language)
            segs = list(segs)
            break
        except (RuntimeError, ValueError) as e:
            print(f"{dev}/{ctype} failed: {e}", file=sys.stderr)
            model = None
    if model is None:
        fail("transcription failed on every device")
    took = time.time() - started
    lines = [f"[{int(s.start // 60):02d}:{s.start % 60:05.2f}] {s.text.strip()}" for s in segs]
    text, secrets = redact("\n".join(lines))
    (out / "transcript.md").write_text(text, encoding="utf-8")
    words = sum(len(s.text.split()) for s in segs)
    return {
        "transcript": str(out / "transcript.md"), "chunks": write_chunks(text, out / "chunks"), "language": info.language,
        "language_probability": round(info.language_probability, 2), "audio_seconds": round(info.duration, 1),
        "speech_seconds": round(sum(s.end - s.start for s in segs), 1), "words": words, "device": dev, "compute_type": ctype,
        "speed_x": round(info.duration / max(took, 0.01), 1), "secrets_redacted": secrets,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["fetch", "frames", "transcribe", "all"])
    ap.add_argument("source")
    ap.add_argument("--id", required=True)
    ap.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"])
    ap.add_argument("--language")
    ap.add_argument("--limit", type=float, help="seconds of audio to transcribe, from the start")
    ap.add_argument("--scene", type=float, default=0.3)
    ap.add_argument("--max-minutes", type=float, default=90)
    a = ap.parse_args()
    out = work_dir(a.id)
    result = {"ok": True}
    src = a.source
    if a.cmd == "fetch" or src.lower().startswith(("http://", "https://")):
        got = fetch(src, out, a.max_minutes)
        result["fetch"] = got
        if a.cmd == "fetch" or not got.get("downloaded"):
            result["ok"] = got["ok"]
            return emit(result)
        src = got["downloaded"]
    path = Path(src)
    if not path.exists():
        fail("file not found", path=src)
    if a.cmd in ("frames", "all") and has_stream(path, "v"):
        result["visual"] = frames(path, out, a.scene)
    if a.cmd in ("transcribe", "all") and has_stream(path, "a"):
        result["speech"] = transcribe(path, out, a.device, a.language, a.limit)
    emit(result)


if __name__ == "__main__":
    main()
