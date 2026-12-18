# /// script
# requires-python = "==3.13.*"
# ///
import argparse
import re
import sys
from datetime import date
from pathlib import Path

from common import config, emit, redact, write_atomic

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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("title")
    ap.add_argument("body", help="markdown file with the managed block, or - for stdin")
    ap.add_argument("--summary", default="")
    ap.add_argument("--remove", action="store_true")
    ap.add_argument("--vault")
    a = ap.parse_args()
    cfg = config()
    if not (a.vault or cfg["vault"]):
        return emit({"ok": False, "skipped": True, "reason": "no vault configured; set \"vault\" in ~/.claude/consume/config.json"})
    vault = Path(a.vault or cfg["vault"]).expanduser()
    if not vault.is_dir():
        return emit({"ok": False, "skipped": True, "reason": f"vault not found at {vault}"})
    path = note_path(a.title, vault, cfg["vault_folder"])
    today = date.today().isoformat()
    existing = path.read_text(encoding="utf-8") if path.exists() else None
    if a.remove:
        if existing is None:
            return emit({"ok": True, "removed": False})
        kept = re.sub(rf"\n?{re.escape(START)}.*?{re.escape(END)}\n?", "\n", existing, flags=re.S)
        user_text = re.sub(r"^---\n.*?\n---\n", "", kept, flags=re.S).strip()
        if user_text:
            write_atomic(path, set_front(kept, "updated", today))
        else:
            path.unlink()
        return emit({"ok": True, "removed": True, "deleted_file": not user_text, "path": str(path)})
    body = sys.stdin.read() if a.body == "-" else Path(a.body).read_text(encoding="utf-8")
    body, secrets = redact(body.strip())
    block = f"{START}\n{body}\n{END}"
    summary = a.summary.replace(":", " -").replace("\n", " ")[:110]
    if existing is None:
        text = f"---\ntags: [knowledge, consumed]\nsummary: {summary}\nupdated: {today}\n---\n{block}\n"
    else:
        text = existing.replace(existing[existing.index(START):existing.index(END) + len(END)], block) if START in existing and END in existing else existing.rstrip() + "\n\n" + block + "\n"
        text = set_front(text, "updated", today)
        if summary:
            text = set_front(text, "summary", summary)
    write_atomic(path, text)
    emit({"ok": True, "path": str(path), "created": existing is None, "secrets_redacted": secrets})


if __name__ == "__main__":
    main()
