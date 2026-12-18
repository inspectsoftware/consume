# Domain skills

A **domain skill** `~/.claude/skills/consumed-<domain>/` is how consumed knowledge gets applied later: Claude Code lists its description in every session and loads the body when a task matches. One domain per field of practice (`consumed-blender-modeling`, `consumed-music-production`, `consumed-acme-api`), never one per item.

## Layout
```
consumed-<domain>/
  SKILL.md                 frontmatter + When to apply + Cards + Disputed (≤ 150 lines)
  references/<slug>.md     one card per consumed item
  references/sources.md    the source table (the ledger rebuilds from it)
  references/glossary.md   optional, shared terms
```
Only `.md` and images. No scripts, no hooks, no tool grants.

## SKILL.md template
```markdown
---
name: consumed-<domain>
description: <Domain> know-how from consumed sources, covering <3-6 concrete capabilities>. Use when <the situations, tools, file types and terms that signal this domain>.
---
# <Domain title>

Knowledge consumed from <n> sources (see [sources](references/sources.md)), last updated <YYYY-MM-DD>. Cards hold the facts with locators; read the card before relying on a procedure.

## When to apply
- When <situation> → <action> ([card](references/<slug>.md#procedures))

## Cards
| Card | Covers | Status |
|---|---|---|
| [<title>](references/<slug>.md) | <one line> | mastered |

## Disputed
- <claim>: <side A, source> vs <side B, source>. Check before relying on it.
```

## Description rules
- At most 500 characters, frontmatter keys `name`, `description` and optionally `when_to_use` only.
- Trigger-first and concrete: the nouns a user would type (tool names, file extensions, task verbs), not "knowledge about X".
- Square brackets for placeholders; angle brackets render as `&lt;`.
- Rewrite it whenever the domain's scope grows; the trigger check (verify.md) tests it.

## When to apply
- The highest-value lines: the procedures most likely to matter, each linking to its card.
- Keep under ~60 lines; when it grows past that, group by sub-topic headings.

## sources.md
```markdown
| Item | Title | Source | Kind | Consumed | Status |
|---|---|---|---|---|---|
| c-20261218-3f9a1c2b | Bevel tutorial | https://... | video | 2026-12-18 | mastered |
```
Keep the first three columns in this order: `ledger.py rebuild` parses them.

## Choosing and merging domains
- Fit an existing domain when a practitioner of that domain would want the item in the same toolbox.
- An item spanning two domains: file it in the best fit, add a one-line cross-reference under the other domain's When to apply.
- At 15 domains, propose merging the two closest before creating another; ask the user.
