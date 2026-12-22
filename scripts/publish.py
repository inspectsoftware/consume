# /// script
# requires-python = "==3.13.*"
# dependencies = ["pyyaml==6.0.3"]
# ///
import argparse
import re
import shutil
from pathlib import Path

import ledger
from common import SKILLS, emit, exclusive, fail, write_atomic
from lint_skill import budget, card_fields, frontmatter, lint
from vault import managed_block, remove_note, write_note

HEADER = "| Item | Title | Source | Kind | Consumed | Status |\n|---|---|---|---|---|---|\n"
NOT_CARDS = ("sources.md", "glossary.md")
PROCEDURES_IN_NOTE = 20


def cell(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("|", "/")).strip()


def register_cards(skill: Path) -> list[dict]:
    rows = []
    with exclusive(ledger.MUTEX, wait=120, stale=600):
        data = ledger.load()
        for card in sorted((skill / "references").glob("*.md")):
            fields = card_fields(card.read_text(encoding="utf-8"))
            for iid in re.findall(r"c-\d{8}-[0-9a-f]{8}", fields.get("item", "")) if card.name not in NOT_CARDS else []:
                record = data["items"].setdefault(iid, {"id": iid, "schema": ledger.SCHEMA, "created": ledger.now(), "stage": "verify", "status": "in_progress"})
                record |= {"domain": skill.name, "card": f"references/{card.name}"}
                record.setdefault("source", {}).setdefault("title", fields.get("title", card.stem))
                rows.append({"item": iid, "title": fields.get("title", card.stem), "source": fields.get("source", ""), "kind": fields.get("kind", ""),
                             "consumed": fields.get("fetched", ""), "status": record.get("status") or "in_progress"})
        ledger.save(data)
    return sorted(rows, key=lambda r: (r["consumed"], r["item"]))


def section(body: str, heading: str) -> str:
    found = re.search(rf"(?ms)^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", body)
    return found[1].strip() if found else ""


def source_line(row: dict) -> str:
    link = f"[{row['title']}]({row['source']})" if row["source"].startswith("http") else row["title"]
    return f"- {link} · {row['kind']} · {row['consumed']} · {row['status']}"


def note_body(skill: Path, title: str, rows: list[dict], related: list[str]) -> str:
    fields, body, _ = frontmatter((skill / "SKILL.md").read_text(encoding="utf-8"))
    about = str((fields or {}).get("description", "")).split(" Use when")[0].strip()
    bullets = [line for line in section(body, "When to apply").splitlines() if line.startswith("- ")]
    procedures = [re.sub(r"\s*\((?:\[[^\]]*\]\([^)]*\)[;,]?\s*)+\)", "", line) for line in bullets[:PROCEDURES_IN_NOTE]]
    links = list(dict.fromkeys(re.findall(r"\[\[[^\]]+\]\]", section(managed_block(title), "Related")) + [f"[[{name.strip('[]')}]]" for name in related]))
    parts = [f"# {title}", f"{about} The skill `{skill.name}` applies it.", "## Sources\n" + "\n".join(map(source_line, rows)), "## Key procedures\n" + "\n".join(procedures)]
    disputed = section(body, "Disputed")
    if disputed:
        parts.append("## Disputed\n" + disputed)
    if links:
        parts.append("## Related\n" + "\n".join(f"- {link}" for link in links))
    return "\n\n".join(parts)


def main() -> None:
    ap = argparse.ArgumentParser(description="Regenerate a domain's sources.md from its cards and the ledger, lint it, and refresh its vault note.")
    ap.add_argument("domain")
    ap.add_argument("--related", nargs="*", default=[], help="vault notes to link")
    ap.add_argument("--remove", action="store_true", help="delete the domain skill, its items and its vault block")
    a = ap.parse_args()
    skill = SKILLS / a.domain
    if not re.fullmatch(r"consumed-[a-z0-9-]+", a.domain) or not (skill / "SKILL.md").is_file():
        fail(f"no domain skill {a.domain}")
    title = a.domain.removeprefix("consumed-").replace("-", " ").title()
    if a.remove:
        with exclusive(ledger.MUTEX, wait=120, stale=600):
            data = ledger.load()
            gone = [iid for iid, record in data["items"].items() if record.get("domain") == a.domain]
            for iid in gone:
                ledger.discard(data, iid)
            ledger.save(data)
        shutil.rmtree(skill)
        return emit({"ok": True, "removed": a.domain, "items": gone, "vault": remove_note(title)})
    rows = register_cards(skill)
    write_atomic(skill / "references" / "sources.md", HEADER + "".join("| " + " | ".join(cell(v) for v in row.values()) + " |\n" for row in rows))
    checked = lint(skill)
    result = {**checked, "items": {row["item"]: row["status"] for row in rows}}
    if checked["ok"] and any(row["status"] != "in_progress" for row in rows):
        result["vault"] = write_note(title, note_body(skill, title, rows, a.related))
    totals = budget()
    emit(result | {"domains": totals["domains"], "total_description_chars": totals["total_description_chars"]})
    raise SystemExit(0 if checked["ok"] else 1)


if __name__ == "__main__":
    main()
