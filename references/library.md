# Library: ledger, cache, vault

```
~/.claude/consume/
  config.json     optional overrides: cache_cap_gb, domain_cap, budgets{}, vault (Obsidian vault path; unset = no notes), vault_folder
  library.json    the ledger
  cache/<id>/     raw copies, LRU-evicted past cache_cap_gb (default 10)
  work/<id>/      extracts, frames, renders, questions.md, answers.md, trigger.json
  locks/          per-domain locks, stale after 30 minutes
```

## Ledger record
```json
{
  "id": "c-20261218-3f9a1c2b",
  "source": {"kind": "video", "uri": "https://...", "title": "...", "license": "unknown"},
  "domain": "consumed-blender-modeling",
  "card": "references/bevel-workflow.md",
  "status": "mastered | absorbed | partial | in_progress | empty | failed",
  "stage": "extract | distill | verify | done",
  "scores": {"quiz": "9/10", "apply": "win", "trigger": {"fire": "5/5", "false_fire": "0/5"}},
  "unconsumed": [],
  "raw": "cached | evicted | none"
}
```
`ledger.py put` deep-merges patches by `id`; `publish.py` fills `domain`, `card` and `title` from the card. A corrupt ledger is backed up and rebuilt from every domain's `sources.md` and cards.

## Vault note (optional)
`publish.py` writes `Knowledge/Consumed/<Domain Title>.md` from the domain skill: its description, sources, When to apply and Disputed lines. Only the text between `<!-- consume:start -->` and `<!-- consume:end -->` is managed, and links under its `## Related` are kept.
