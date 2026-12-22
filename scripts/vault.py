# /// script
# requires-python = "==3.13.*"
# ///
import argparse
import re
import sys
from datetime import date
from pathlib import Path

from common import config, emit, redact, user_path, write_atomic

START, END = "<!-- consume:start -->", "<!-- consume:end -->"


def note_path(title: str, vault: Path, folder: str) -> Path:
    safe = re.sub(r'[\\/:*?"<>|#^\[\]]', "-", title).strip() or "Untitled"
    return vault / folder / f"{safe}.md"


def set_front(text: str, key: str, value: str) -> str:
    if not text.startswith("---\n"):
        return text
    end = text.find("\n---", 4)
    head, rest = text[4:end], text[end:]
    line = f"{key}: {value}"
    head = re.sub(rf"(?m)^{key}:.*$", line, head) if re.search(rf"(?m)^{key}:", head) else head + "\n" + line
    return "---\n" + head + rest


def locate(title: str, vault: str | None) -> tuple[Path | None, str]:
    cfg = config()
    if not (vault or cfg["vault"]):
        return None, 'no vault configured; set "vault" in ~/.claude/consume/config.json'
    root = user_path(vault or cfg["vault"])
    return (note_path(title, root, cfg["vault_folder"]), "") if root.is_dir() else (None, f"vault not found at {root}")


def managed_block(title: str, vault: str | None = None) -> str:
    path, _ = locate(title, vault)
    text = path.read_text(encoding="utf-8") if path and path.exists() else ""
    return text[text.index(START) + len(START):text.index(END)].strip() if START in text and END in text else ""


def remove_note(title: str, vault: str | None = None) -> dict:
    path, problem = locate(title, vault)
    if not path:
        return {"ok": False, "skipped": True, "reason": problem}
    if not path.exists():
        return {"ok": True, "removed": False}
    kept = re.sub(rf"\n?{re.escape(START)}.*?{re.escape(END)}\n?", "\n", path.read_text(encoding="utf-8"), flags=re.S)
    user_text = re.sub(r"^---\n.*?\n---\n", "", kept, flags=re.S).strip()
    if user_text:
        write_atomic(path, set_front(kept, "updated", date.today().isoformat()))
    else:
        path.unlink()
    return {"ok": True, "removed": True, "deleted_file": not user_text, "path": str(path)}


def write_note(title: str, body: str, summary: str = "", vault: str | None = None) -> dict:
    path, problem = locate(title, vault)
    if not path:
        return {"ok": False, "skipped": True, "reason": problem}
    today = date.today().isoformat()
    body, secrets = redact(body.strip())
    block = f"{START}\n{body}\n{END}"
    summary = summary.replace(":", " -").replace("\n", " ")[:110]
    existing = path.read_text(encoding="utf-8") if path.exists() else None
    if existing is None:
        fallback = next((line for line in body.splitlines() if line and not line.startswith("#")), title).replace(":", " -")[:110]
        text = f"---\ntags: [knowledge, consumed]\nsummary: {summary or fallback}\nupdated: {today}\n---\n{block}\n"
    else:
        managed = START in existing and END in existing
        text = existing[:existing.index(START)] + block + existing[existing.index(END) + len(END):] if managed else existing.rstrip() + "\n\n" + block + "\n"
        text = set_front(text, "updated", today)
        if summary:
            text = set_front(text, "summary", summary)
    write_atomic(path, text)
    return {"ok": True, "path": str(path), "created": existing is None, "secrets_redacted": secrets}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("title")
    ap.add_argument("body", help="markdown file with the managed block, or - for stdin")
    ap.add_argument("--summary", default="")
    ap.add_argument("--remove", action="store_true")
    ap.add_argument("--vault")
    a = ap.parse_args()
    if a.remove:
        return emit(remove_note(a.title, a.vault))
    body = sys.stdin.read() if a.body == "-" else user_path(a.body).read_text(encoding="utf-8")
    emit(write_note(a.title, body, a.summary, a.vault))


if __name__ == "__main__":
    main()
