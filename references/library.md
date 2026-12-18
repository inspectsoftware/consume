# Library: ledger, cache, vault

## Layout
```
~/.claude/consume/
  config.json     optional overrides: cache_cap_gb, domain_cap, budgets{}, vault (Obsidian vault path; unset = no notes), vault_folder
  library.json    the ledger
  cache/<id>/     raw copies, LRU-evicted past cache_cap_gb (default 10)
  work/<id>/      extracts, frames, renders, quiz.json, trigger.json
  locks/          per-domain locks, stale after 30 minutes
```

## Ledger record
```json
{
  "id": "c-20261218-3f9a1c2b",
  "source": {"kind": "video", "uri": "https://...", "title": "...", "sha256": "...", "fetched_at": "2026-12-18T17:40:00+02:00", "license": "unknown"},
  "domain": "consumed-blender-modeling",
  "card": "references/bevel-workflow.md",
  "status": "mastered | absorbed | partial | in_progress | empty | failed",
  "stage": "extract | quiz | distill | verify | done",
  "scores": {"quiz": 9, "apply": "win", "trigger": {"fire": "5/5", "false_fire": "0/5"}},
  "unconsumed": [],
  "raw": "cached | evicted | none"
}
```
`ledger.py put` deep-merges a patch into the record by `id`. A corrupt ledger is backed up and rebuilt from every domain's `sources.md` automatically.

## Vault note (optional)
`S vault.py "<Domain Title>" <block.md> --summary "<one line under 110 chars>"` writes `Knowledge/Consumed/<Domain Title>.md` in the Obsidian vault. Only the text between `<!-- consume:start -->` and `<!-- consume:end -->` is managed; anything the user writes outside it is kept.

Block template:
```markdown
# <Domain Title>

<Two sentences: what this domain covers, and that the skill `consumed-<domain>` applies it.>

## Sources
- [<title>](<url or file:///path>) · <kind> · <YYYY-MM-DD> · <status>

## Key procedures
- When <situation> → <action>

## Disputed
- <claim, both sides>

## Related
- [[<other vault note>]]
```
Never write secrets, tokens, `.env` values or server addresses into the vault.
