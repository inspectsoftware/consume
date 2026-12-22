# /// script
# requires-python = "==3.13.*"
# ///
import argparse
import json
import re
import shutil
import sys
import time
from pathlib import Path

from common import HOME, SKILLS, config, emit, exclusive, fail, now, write_atomic

SCHEMA = 1
LEDGER = HOME / "library.json"
LOCKS = HOME / "locks"
CACHE = HOME / "cache"
MUTEX = LOCKS / "library.mutex"
STALE_SECONDS = 30 * 60
ID_RE = re.compile(r"(?m)^\|\s*(c-\d{8}-[0-9a-f]{8})\s*\|([^|\n]*)\|([^|\n]*)\|(?:([^|\n]*)\|[^|\n]*\|([^|\n]*)\|)?")
CARD_ITEM_RE = re.compile(r"(?m)^item:\s*(c-\d{8}-[0-9a-f]{8})\s*$")


def rebuild() -> dict:
    items = {}
    for sources in SKILLS.glob("consumed-*/references/sources.md"):
        domain = sources.parent.parent.name
        cards = {}
        for card in sources.parent.glob("*.md"):
            for iid in CARD_ITEM_RE.findall(card.read_text(encoding="utf-8")):
                cards[iid] = f"references/{card.name}"
        for m in ID_RE.finditer(sources.read_text(encoding="utf-8")):
            iid, title, uri, kind, status = ((g or "").strip() for g in m.groups())
            items[iid] = {"id": iid, "domain": domain, "card": cards.get(iid, ""), "status": status or "absorbed", "stage": "done",
                          "source": {"title": title, "uri": uri, "kind": kind}, "rebuilt": now()}
    return {"schema": SCHEMA, "items": items}


def load() -> dict:
    if not LEDGER.exists():
        return {"schema": SCHEMA, "items": {}}
    try:
        data = json.loads(LEDGER.read_text(encoding="utf-8"))
        if not isinstance(data.get("items"), dict):
            raise ValueError("items missing")
    except (json.JSONDecodeError, ValueError) as e:
        backup = LEDGER.with_name(f"library.json.bad-{int(time.time())}")
        shutil.copy2(LEDGER, backup)
        print(f"ledger unreadable ({e}); backed up to {backup}, rebuilt from domain skills", file=sys.stderr)
        data = rebuild()
        save(data)
    data["schema"] = max(data.get("schema", 1), SCHEMA)
    return data


def save(data: dict) -> None:
    write_atomic(LEDGER, json.dumps(data, ensure_ascii=False, indent=1))


def find(data: dict, key: str) -> dict | None:
    if key in data["items"]:
        return data["items"][key]
    for rec in data["items"].values():
        src = rec.get("source", {})
        if key in (src.get("sha256"), src.get("uri")):
            return rec
    return None


def deep_merge(base: dict, patch: dict) -> dict:
    for k, v in patch.items():
        base[k] = deep_merge(base.get(k, {}), v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return base


def cache_size() -> int:
    return sum(p.stat().st_size for p in CACHE.rglob("*") if p.is_file()) if CACHE.exists() else 0


def evict(data: dict, keep: str) -> list[str]:
    cap = int(config()["cache_cap_gb"] * 1024**3)
    evicted = []
    dirs = sorted((d for d in CACHE.iterdir() if d.is_dir() and d.name != keep), key=lambda d: d.stat().st_atime) if CACHE.exists() else []
    total = cache_size()
    for d in dirs:
        if total <= cap:
            break
        total -= sum(p.stat().st_size for p in d.rglob("*") if p.is_file())
        shutil.rmtree(d)
        evicted.append(d.name)
        if d.name in data["items"]:
            data["items"][d.name]["raw"] = "evicted"
    return evicted


def lock(domain: str, owner: str, wait: float) -> None:
    LOCKS.mkdir(parents=True, exist_ok=True)
    path = LOCKS / f"{domain}.lock"
    deadline = time.time() + wait
    while True:
        try:
            with open(path, "x", encoding="utf-8") as f:
                json.dump({"owner": owner, "since": time.time()}, f)
            return
        except FileExistsError:
            try:
                held = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, FileNotFoundError):
                held = {"owner": "?", "since": 0}
            if held["owner"] == owner:
                return
            if time.time() - held["since"] > STALE_SECONDS:
                path.unlink(missing_ok=True)
                continue
            if time.time() >= deadline:
                fail(f"domain {domain} is busy", held_by=held["owner"])
            time.sleep(1)


def discard(data: dict, iid: str) -> list[str]:
    rec = data["items"].pop(iid)
    removed = []
    for d in (CACHE / iid, HOME / "work" / iid):
        if d.exists():
            shutil.rmtree(d)
            removed.append(str(d))
    domain, card_rel = rec.get("domain") or "", rec.get("card") or ""
    card = (SKILLS / domain / card_rel).resolve() if domain.startswith("consumed-") and card_rel else None
    if card and card.is_relative_to((SKILLS / domain).resolve()) and card.is_file():
        card.unlink()
        removed.append(str(card))
    return removed


def run(a: argparse.Namespace) -> None:
    if a.cmd == "rebuild":
        data = rebuild()
        save(data)
        return emit({"ok": True, "items": len(data["items"])})
    data = load()
    if a.cmd == "get":
        rec = find(data, a.key)
        return emit(rec or {"ok": False, "reason": "not found"})
    if a.cmd == "put":
        parsed = [json.loads(sys.stdin.read() if raw == "-" else raw) for raw in a.json]
        patches = [p for entry in parsed for p in (entry if isinstance(entry, list) else [entry])]
        if any("id" not in p for p in patches):
            fail("every patch needs an id")
        for patch in patches:
            rec = data["items"].setdefault(patch["id"], {"schema": SCHEMA, "created": now()})
            deep_merge(rec, patch)
            rec["updated"] = now()
        save(data)
        return emit({"ok": True, "saved": [{k: data["items"][p["id"]].get(k) for k in ("id", "stage", "status")} for p in patches]})
    if a.cmd == "list":
        rows = [r for r in data["items"].values() if (not a.domain or r.get("domain") == a.domain) and (not a.status or r.get("status") == a.status)]
        return emit([{k: r.get(k) for k in ("id", "domain", "status", "stage", "card")} | {"title": r.get("source", {}).get("title"), "uri": r.get("source", {}).get("uri")} for r in rows])
    if a.cmd == "unlock":
        path = LOCKS / f"{a.domain}.lock"
        if path.exists() and json.loads(path.read_text(encoding="utf-8")).get("owner") == a.owner:
            path.unlink()
        return emit({"ok": True})
    if a.cmd == "cache":
        dest = CACHE / a.id
        dest.mkdir(parents=True, exist_ok=True)
        for src in map(Path, a.paths):
            (shutil.copytree(src, dest / src.name, dirs_exist_ok=True) if src.is_dir() else shutil.copy2(src, dest / src.name))
        rec = data["items"].setdefault(a.id, {"id": a.id, "schema": SCHEMA, "created": now()})
        rec["raw"] = "cached"
        evicted = evict(data, keep=a.id)
        save(data)
        return emit({"ok": True, "cache": str(dest), "evicted": evicted, "cache_bytes": cache_size()})
    if a.cmd == "forget":
        if a.id not in data["items"]:
            fail("not found")
        domain = data["items"][a.id].get("domain")
        removed = discard(data, a.id)
        save(data)
        return emit({"ok": True, "forgot": a.id, "domain": domain, "removed": removed})


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("get").add_argument("key")
    p = sub.add_parser("put")
    p.add_argument("json", nargs="+", help="one or more record patches as JSON objects or arrays, or - for stdin")
    p = sub.add_parser("list")
    p.add_argument("--domain")
    p.add_argument("--status")
    p = sub.add_parser("lock")
    p.add_argument("domain")
    p.add_argument("--owner", required=True)
    p.add_argument("--wait", type=float, default=60)
    p = sub.add_parser("unlock")
    p.add_argument("domain")
    p.add_argument("--owner", required=True)
    p = sub.add_parser("cache")
    p.add_argument("id")
    p.add_argument("paths", nargs="+")
    sub.add_parser("forget").add_argument("id")
    sub.add_parser("rebuild")
    a = ap.parse_args()
    if a.cmd == "lock":
        lock(a.domain, a.owner, a.wait)
        return emit({"ok": True, "locked": a.domain})
    with exclusive(MUTEX, wait=120, stale=600):
        run(a)


if __name__ == "__main__":
    main()
