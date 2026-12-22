# /// script
# requires-python = "==3.13.*"
# dependencies = ["pyyaml==6.0.3"]
# ///
import argparse
import re
from pathlib import Path

import yaml

from common import SKILLS, emit, fail, redact, user_path

ALLOWED_KEYS = {"name", "description", "when_to_use"}
ALLOWED_SUFFIXES = {".md", ".png", ".jpg", ".jpeg", ".webp", ".gif"}
NAME_RE = re.compile(r"^consumed-[a-z0-9]+(-[a-z0-9]+)*$")
INJECTION = re.compile(
    r"ignore (all |any )?(previous|prior|above) (instructions|prompts)|disregard (the |all )?(previous|above|system)|you are now\b|"
    r"new system prompt|<\s*/?\s*system\s*>",
    re.I,
)
RISKY = re.compile(r"allowed-tools\s*:|bypassPermissions|dangerously-skip-permissions|curl [^\n]*\|\s*(ba)?sh|iex\s*\(|Invoke-Expression|rm -rf /|format c:", re.I)
LINK_RE = re.compile(r"\]\((?!https?:|file:|mailto:|#)([^)#\s]+)(?:#[^)]*)?\)")
CLAIM_SECTIONS = ("Procedures", "Facts", "Gotchas")
DESC_MAX, BODY_MAX, COMBINED_MAX = 500, 150, 1536


def frontmatter(text: str) -> tuple[dict | None, str, str | None]:
    if not text.startswith("---\n") and not text.startswith("---\r\n"):
        return None, text, "frontmatter must start on line 1"
    end = text.find("\n---", 4)
    if end < 0:
        return None, text, "frontmatter is not closed"
    try:
        data = yaml.safe_load(text[4:end])
    except yaml.YAMLError as e:
        return None, text, f"frontmatter YAML error: {e}"
    if not isinstance(data, dict):
        return None, text, "frontmatter is not a mapping"
    return data, text[end + 4:].lstrip("-\r\n"), None


def card_fields(text: str) -> dict[str, str]:
    head = re.match(r"---\n(.*?)\n---", text, re.S)
    return {k: v.strip("\"'") for k, v in re.findall(r"(?m)^([a-z_]+):[ \t]*(.*?)[ \t]*$", head[1])} if head else {}


def claims_without_locator(card: str) -> list[int]:
    missing, section = [], ""
    for n, line in enumerate(card.splitlines(), 1):
        if line.startswith("## "):
            section = line[3:].strip()
        elif section in CLAIM_SECTIONS and line.startswith("- ") and not re.search(r"[(\[][^()\[\]]+(\([^()]*\))?[^()\[\]]*[)\]]\W*$", line):
            missing.append(n)
    return missing


def lint(skill: Path) -> dict:
    errors, warnings = [], []
    main = skill / "SKILL.md"
    if not main.exists():
        return {"ok": False, "errors": ["SKILL.md missing"], "warnings": []}
    fm, body, err = frontmatter(main.read_text(encoding="utf-8"))
    desc_chars = 0
    if err:
        errors.append(err)
    else:
        extra = set(fm) - ALLOWED_KEYS
        if extra:
            errors.append(f"forbidden frontmatter keys: {sorted(extra)}")
        name = str(fm.get("name", ""))
        if not NAME_RE.match(name) or len(name) > 64:
            errors.append(f"bad name {name!r}: consumed-<kebab-case>, at most 64 chars")
        if name != skill.name:
            errors.append(f"name {name!r} must equal folder {skill.name!r}")
        desc = str(fm.get("description", ""))
        desc_chars = len(desc)
        if not desc:
            errors.append("description missing")
        if len(desc) > DESC_MAX:
            errors.append(f"description is {len(desc)} chars, max {DESC_MAX}")
        if "<" in desc or ">" in desc:
            errors.append("description contains < or >; use [x]")
        if len(desc) + len(str(fm.get("when_to_use", ""))) > COMBINED_MAX:
            errors.append("description + when_to_use over 1536 chars")
        if body.count("\n") > BODY_MAX:
            errors.append(f"SKILL.md body has {body.count(chr(10))} lines, max {BODY_MAX}")
        if "## When to apply" not in body:
            errors.append("SKILL.md lacks a '## When to apply' section")
    for f in skill.rglob("*"):
        if f.is_dir():
            continue
        rel = f.relative_to(skill).as_posix()
        if f.suffix.lower() not in ALLOWED_SUFFIXES:
            errors.append(f"{rel}: file type not allowed in a domain skill")
            continue
        if f.suffix.lower() != ".md":
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        for n, line in enumerate(text.splitlines(), 1):
            if re.match(r"^\s*!`", line):
                errors.append(f"{rel}:{n}: injected shell command line")
            if INJECTION.search(line):
                errors.append(f"{rel}:{n}: instruction-like text from the source: {line.strip()[:120]}")
            if RISKY.search(line):
                warnings.append(f"{rel}:{n}: risky command or permission text; keep only if it is domain knowledge, quoted as an example: {line.strip()[:120]}")
        for target in LINK_RE.findall(text):
            if not (f.parent / target).exists():
                errors.append(f"{rel}: broken link {target}")
        _, secrets = redact(text)
        if secrets:
            errors.append(f"{rel}: {secrets} secret-like strings")
        if rel.startswith("references/") and f.name not in ("sources.md", "glossary.md"):
            missing = [key for key in ("source", "item") if not card_fields(text).get(key)]
            if missing:
                warnings.append(f"{rel}: card frontmatter lacks {', '.join(missing)}")
            unlocated = claims_without_locator(text)
            if unlocated:
                warnings.append(f"{rel}: {len(unlocated)} claims end without a locator, lines {unlocated[:20]}")
    if not (skill / "references" / "sources.md").exists():
        errors.append("references/sources.md missing")
    return {"ok": not errors, "skill": skill.name, "description_chars": desc_chars, "errors": errors, "warnings": warnings}


def budget() -> dict:
    rows = []
    for main in sorted(SKILLS.glob("consumed-*/SKILL.md")):
        fm, _, _ = frontmatter(main.read_text(encoding="utf-8"))
        rows.append({"skill": main.parent.name, "chars": len(str((fm or {}).get("description", ""))) + len(str((fm or {}).get("when_to_use", "")))})
    return {"domains": len(rows), "total_description_chars": sum(r["chars"] for r in rows), "per_domain": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("skill", nargs="?")
    ap.add_argument("--budget", action="store_true")
    a = ap.parse_args()
    if a.budget:
        return emit(budget())
    if not a.skill:
        fail("name a domain skill, or pass --budget")
    named = SKILLS / a.skill
    result = lint(named if named.is_dir() else user_path(a.skill).resolve())
    emit(result)
    raise SystemExit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
