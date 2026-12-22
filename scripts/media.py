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
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import config, emit, fail, redact, user_path, work_dir, write_chunks

MAX_FRAMES = 120
SAMPLE_ABOVE_SECONDS = 600
SEEKS_AT_ONCE = 4
SHEET_CELLS = 64
SAME_PICTURE_DIFFERENCE = 2.0
TRANSCRIPT_BLOCK_SECONDS = 20
BATCH_SIZE = 8


def ff(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["ffmpeg", "-hide_banner", "-y", *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


def seconds_of(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout
    try:
        return float(out.strip())
    except ValueError:
        return 0.0


def clock(t: float) -> str:
    return f"{int(t // 60):02d}:{int(t % 60):02d}"


def seconds_from(stamp: str) -> float:
    total = 0.0
    for part in stamp.replace(",", ".").split(":"):
        total = total * 60 + float(part)
    return total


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
        "webpage_url": meta.get("webpage_url"), "license": meta.get("license"), "description": (meta.get("description") or "")[:1000],
        "chapters": [{"start": c["start_time"], "title": c["title"]} for c in meta.get("chapters") or []],
    }
    (out / "meta.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    captions = {"captions": [str(p) for p in out.glob("source*.srt")]}
    human = out / f"source.{lang}.srt"
    if lang in (meta.get("subtitles") or {}) and human.exists():
        captions["human_captions"] = str(human)
    if (meta.get("duration") or 0) / 60 > max_minutes:
        return {"ok": True, "downloaded": None, "over_budget": True, "meta": summary, **captions}
    dl = subprocess.run(base + ["-f", "bv*[height<=720]+ba/b[height<=720]/b", "--merge-output-format", "mp4", url], capture_output=True, text=True, encoding="utf-8", errors="replace")
    files = [p for p in out.glob("source.*") if p.suffix not in (".srt", ".vtt", ".json", ".part")]
    if dl.returncode or not files:
        return {"ok": False, "reason": (dl.stderr.strip().splitlines() or ["download failed"])[-1], "meta": summary, **captions}
    return {"ok": True, "downloaded": str(files[0]), "meta": summary, **captions}


def sampled_frames(path: Path, out: Path, total: float) -> list[float]:
    import numpy as np

    fdir, scratch = out / "frames", out / "samples"
    scratch.mkdir(exist_ok=True)
    times = [(i + 0.5) * total / MAX_FRAMES for i in range(MAX_FRAMES)]

    def shoot(i: int) -> None:
        label = clock(times[i]).replace(":", "\\:")
        ff("-threads", "2", "-ss", f"{times[i]:.2f}", "-i", str(path), "-filter_complex",
           f"[0:v:0]split=3[a][b][c];[a]scale='min(1280,iw)':-2[full];[b]scale=384:-2,drawtext=text='{label}':x=4:y=4:fontsize=18:fontcolor=white:box=1:boxcolor=black@0.6[cell];[c]scale=32:18,format=gray[tiny]",
           "-map", "[full]", "-frames:v", "1", str(scratch / f"full-{i:03d}.jpg"), "-map", "[cell]", "-frames:v", "1", str(scratch / f"cell-{i:03d}.jpg"),
           "-map", "[tiny]", "-frames:v", "1", "-f", "rawvideo", str(scratch / f"tiny-{i:03d}.raw"))

    with ThreadPoolExecutor(SEEKS_AT_ONCE) as pool:
        list(pool.map(shoot, range(MAX_FRAMES)))
    kept, previous = [], None
    for i, t in enumerate(times):
        full, tiny = scratch / f"full-{i:03d}.jpg", scratch / f"tiny-{i:03d}.raw"
        if not full.exists() or not tiny.exists():
            continue
        picture = np.fromfile(tiny, np.uint8).astype(float)
        if previous is None or np.abs(picture - previous).mean() > SAME_PICTURE_DIFFERENCE:
            kept.append(t)
            full.replace(fdir / f"scene-{len(kept):04d}.jpg")
            previous = picture
    cells = sorted(scratch.glob("cell-*.jpg"))
    for n, i in enumerate(sorted({int(k * len(cells) / SHEET_CELLS) for k in range(SHEET_CELLS)}) if cells else []):
        cells[i].replace(scratch / f"sheet-cell-{n:03d}.jpg")
    ff("-i", str(scratch / "sheet-cell-%03d.jpg"), "-vf", "tile=4x4", "-fps_mode", "vfr", str(out / "sheet-%02d.jpg"))
    shutil.rmtree(scratch)
    return kept


def scene_frames(path: Path, out: Path, total: float, scene: float) -> list[float]:
    fdir = out / "frames"
    gap = total / MAX_FRAMES
    pick = f"select='gt(scene,{scene})*(isnan(prev_selected_t)+gte(t-prev_selected_t,{gap:.3f}))',showinfo,scale='min(1280,iw)':-2"
    sheet_step = max(total / SHEET_CELLS, 0.5) if total else 1
    tiles = f"fps=1/{sheet_step},scale=384:-2,drawtext=text='%{{pts\\:hms}}':x=4:y=4:fontsize=18:fontcolor=white:box=1:boxcolor=black@0.6,tile=4x4"
    res = ff("-i", str(path), "-filter_complex", f"[0:v:0]split[a][b];[a]{pick}[scenes];[b]{tiles}[sheets]",
             "-map", "[scenes]", "-fps_mode", "vfr", str(fdir / "scene-%04d.jpg"), "-map", "[sheets]", "-fps_mode", "vfr", str(out / "sheet-%02d.jpg"))
    stamps = [float(t) for t in re.findall(r"pts_time:([\d.]+)", res.stderr)]
    if len(stamps) < 6 and total:
        step = max(total / 24, 1)
        for p in fdir.glob("scene-*.jpg"):
            p.unlink()
        ff("-i", str(path), "-vf", f"fps=1/{step},scale='min(1280,iw)':-2", str(fdir / "scene-%04d.jpg"))
        stamps = [round(i * step, 2) for i in range(len(list(fdir.glob("scene-*.jpg"))))]
    return stamps


def frames(path: Path, out: Path, scene: float) -> dict:
    fdir = out / "frames"
    fdir.mkdir(exist_ok=True)
    for old in [*fdir.glob("scene-*.jpg"), *out.glob("sheet-*.jpg")]:
        old.unlink()
    total = seconds_of(path)
    stamps = sampled_frames(path, out, total) if total > SAMPLE_ABOVE_SECONDS else scene_frames(path, out, total, scene)
    named = []
    for p, t in zip(sorted(fdir.glob("scene-*.jpg")), stamps):
        named.append(p.rename(fdir / f"{p.stem}_{clock(t).replace(':', 'm')}s.jpg").name)
    return {"frames_dir": str(fdir), "frames": len(named), "first": named[:1], "last": named[-1:], "sheets": [str(p) for p in sorted(out.glob("sheet-*.jpg"))], "seconds": round(total, 2)}


def grab(path: Path, out: Path, stamps: list[str]) -> list[str]:
    fdir = out / "frames"
    fdir.mkdir(exist_ok=True)
    saved = []
    for stamp in stamps:
        t = seconds_from(stamp)
        target = fdir / f"at_{clock(t).replace(':', 'm')}s.jpg"
        ff("-ss", str(t), "-i", str(path), "-vf", "scale='min(1280,iw)':-2", "-frames:v", "1", str(target))
        if target.exists():
            saved.append(str(target))
    return saved


def write_transcript(lines: list[tuple[float, str]], out: Path) -> dict:
    blocks: list[tuple[float, list[str]]] = []
    for start, words in lines:
        if not blocks or start - blocks[-1][0] >= TRANSCRIPT_BLOCK_SECONDS:
            blocks.append((start, []))
        blocks[-1][1].append(words)
    text, secrets = redact("\n".join(f"[{clock(start)}] {' '.join(words)}" for start, words in blocks))
    (out / "transcript.md").write_text(text, encoding="utf-8")
    return {"transcript": str(out / "transcript.md"), "chunks": write_chunks(text, out / "chunks"), "secrets_redacted": secrets}


def from_captions(srt: Path, out: Path) -> dict:
    cues = re.findall(r"(\d+:\d+:\d+[,.]\d+) --> [^\n]*\n(.*?)(?=\n\s*\n|\Z)", srt.read_text(encoding="utf-8", errors="replace"), re.S)
    lines = [(seconds_from(start), " ".join(re.sub(r"<[^>]+>", "", words).split())) for start, words in cues]
    return {"source": "human captions", **write_transcript([line for line in lines if line[1]], out)}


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
    from faster_whisper import BatchedInferencePipeline, WhisperModel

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
            if dev == "cuda":
                segs, info = BatchedInferencePipeline(model).transcribe(audio, language=language, batch_size=BATCH_SIZE, without_timestamps=False)
            else:
                segs, info = model.transcribe(audio, vad_filter=True, language=language)
            segs = list(segs)
            break
        except (RuntimeError, ValueError) as e:
            print(f"{dev}/{ctype} failed: {e}", file=sys.stderr)
            model = None
    if model is None:
        fail("transcription failed on every device")
    took = time.time() - started
    written = write_transcript([(s.start, s.text.strip()) for s in segs], out)
    words = sum(len(s.text.split()) for s in segs)
    return {
        "source": "whisper", **written, "language": info.language,
        "language_probability": round(info.language_probability, 2), "audio_seconds": round(info.duration, 1),
        "speech_seconds": round(sum(s.end - s.start for s in segs), 1), "words": words, "device": dev, "compute_type": ctype,
        "speed_x": round(info.duration / max(took, 0.01), 1),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["fetch", "frames", "transcribe", "all", "grab"])
    ap.add_argument("source")
    ap.add_argument("--id", required=True)
    ap.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"])
    ap.add_argument("--language")
    ap.add_argument("--limit", type=float, help="seconds of audio to transcribe, from the start")
    ap.add_argument("--scene", type=float, default=0.3)
    ap.add_argument("--max-minutes", type=float, default=config()["budgets"]["media_minutes"], help="longest video to download from a URL")
    ap.add_argument("--at", help="grab: comma-separated timestamps, such as 12:41,1:02:05")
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
    path = user_path(src)
    if not path.exists():
        fail("file not found", path=src)
    if a.cmd == "grab":
        if not a.at:
            fail("grab needs --at")
        return emit({"ok": True, "images": grab(path, out, a.at.split(","))})
    human = result.get("fetch", {}).get("human_captions")
    with ThreadPoolExecutor(1) as pool:
        visual = pool.submit(frames, path, out, a.scene) if a.cmd in ("frames", "all") and has_stream(path, "v") else None
        if a.cmd == "all" and human:
            result["speech"] = from_captions(Path(human), out)
        elif a.cmd in ("transcribe", "all") and has_stream(path, "a"):
            result["speech"] = transcribe(path, out, a.device, a.language, a.limit)
        if visual:
            result["visual"] = visual.result()
    emit(result)


if __name__ == "__main__":
    main()
