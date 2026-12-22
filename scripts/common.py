import contextlib
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

HOME = Path(os.environ.get("CONSUME_HOME", Path.home() / ".claude" / "consume"))
SKILLS = Path(os.environ.get("CONSUME_SKILLS", Path.home() / ".claude" / "skills"))
DEFAULTS = {
    "cache_cap_gb": 10,
    "domain_cap": 15,
    "budgets": {"web_pages": 60, "pdf_pages": 200, "media_minutes": 90, "code_files": 400, "images": 50},
    "vault": None,
    "vault_folder": "Knowledge/Consumed",
}

SECRET_PATTERNS = [
    re.compile(r"(?im)^\s*(?:export\s+)?[A-Z0-9_]*(?:SECRET|TOKEN|PASSWORD|PASSWD|API_KEY|APIKEY|PRIVATE_KEY)[A-Z0-9_]*\s*[=:]\s*['\"]?[^\s'\"\[]{6,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]+?-----END [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\b(?:sk|pk|rk)-(?:ant-|proj-|live_|test_)?[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{40,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s:/@]+:[^\s@/]{3,}@[^\s]+"),
]


def redact(text: str) -> tuple[str, int]:
    total = 0
    for pattern in SECRET_PATTERNS:
        text, n = pattern.subn("[secret removed]", text)
        total += n
    return text, total


def config() -> dict:
    path = HOME / "config.json"
    user = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    merged = {**DEFAULTS, **user}
    merged["budgets"] = {**DEFAULTS["budgets"], **user.get("budgets", {})}
    return merged


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def user_path(raw: str) -> Path:
    return Path(raw).expanduser()


def item_id(digest: str) -> str:
    return f"c-{datetime.now():%Y%m%d}-{digest[:8]}"


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def work_dir(iid: str) -> Path:
    d = HOME / "work" / iid
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    for attempt in range(50):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 49:
                os.unlink(tmp)
                raise
            time.sleep(0.05)


@contextlib.contextmanager
def exclusive(path: Path, wait: float = 30, stale: float = 60):
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + wait
    while True:
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL))
            break
        except (FileExistsError, PermissionError):
            with contextlib.suppress(OSError):
                if time.time() - path.stat().st_mtime > stale:
                    path.unlink()
            if time.time() > deadline:
                fail(f"{path.name} is held by another process")
            time.sleep(0.02)
    try:
        yield
    finally:
        for _ in range(50):
            try:
                path.unlink(missing_ok=True)
                break
            except PermissionError:
                time.sleep(0.02)


def est_tokens(text: str) -> int:
    wide = sum(1 for c in text if ord(c) > 127)
    return int((len(text) - wide) / 4 + wide / 1.5)


def write_chunks(text: str, out: Path, max_tokens: int = 15000) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.md"):
        old.unlink()
    tokens = est_tokens(text)
    max_chars = int(len(text) / max(tokens, 1) * max_tokens) or 1
    chunks, current = [], ""
    for block in re.split(r"(?m)^(?=#{1,3} )", text):
        if current and len(current) + len(block) > max_chars:
            chunks.append(current)
            current = ""
        current += block
        while len(current) > max_chars:
            cut = current.rfind("\n\n", 0, max_chars)
            cut = cut if cut > max_chars // 2 else max_chars
            chunks.append(current[:cut])
            current = current[cut:]
    if current.strip():
        chunks.append(current)
    for i, chunk in enumerate(chunks, 1):
        (out / f"{i:03d}.md").write_text(chunk, encoding="utf-8")
    return {"dir": str(out), "count": len(chunks), "est_tokens": tokens}


@contextlib.contextmanager
def stdout_to_stderr():
    sys.stdout.flush()
    saved = os.dup(1)
    os.dup2(2, 1)
    try:
        yield
    finally:
        sys.stdout.flush()
        os.dup2(saved, 1)
        os.close(saved)


def emit(obj) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


def fail(reason: str, **extra) -> None:
    emit({"ok": False, "reason": reason, **extra})
    sys.exit(1)
