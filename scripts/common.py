import contextlib
import hashlib
import json
import os
import re
import sys
import tempfile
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
    os.replace(tmp, path)


def write_chunks(text: str, out: Path, max_chars: int = 24000) -> list[str]:
    out.mkdir(parents=True, exist_ok=True)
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
    paths = []
    for i, chunk in enumerate(chunks, 1):
        p = out / f"{i:03d}.md"
        p.write_text(chunk, encoding="utf-8")
        paths.append(str(p))
    return paths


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
    print(json.dumps(obj, ensure_ascii=False, indent=1))


def fail(reason: str, **extra) -> None:
    emit({"ok": False, "reason": reason, **extra})
    sys.exit(1)
