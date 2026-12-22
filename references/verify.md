# Verify mastery

Verify the domain once per run, not once per item. Start check 2 in the background, then check 1.

## 1. Quiz and applied task (≥ 80%, no wrong advice)
Spawn one fresh subagent. It may read only `~/.claude/skills/consumed-<domain>/` and `questions.md`: no web, no `answers.md`, no other work or cache files. It answers every question, then does one realistic task that needs this knowledge without naming it (a tutorial: "set up X for Y"; art: "describe how to paint Z in this style"; a repo: "plan feature F in this codebase").

Grade it yourself, strictly: against `answers.md` (partial = wrong) and, for the task, against the cards: `win` when it applies the relevant procedures and contradicts none. Each miss is a gap: add the fact or procedure to the card with the locator from `answers.md`.

## 2. Trigger check (≥ 4/5 fire, ≤ 1/5 false fire)
Only when the domain is new or its description changed; otherwise keep the last score.

Write `work/<id>/trigger.json`: `{"skill": "consumed-<domain>", "should": [5 prompts that need the domain but do not name it], "should_not": [5 near-miss prompts from neighbouring fields]}`, then `S trigger_eval.py <file> --model sonnet`. Ten billed `claude -p` calls, under $1 in all: say so before the first run of a session.

- Misses: add the missing nouns and situations to the description. False fires: narrow it.
- `skipped: true` (CLI missing, logged out, failed runs): record `trigger: "unverified"` with the reason and leave the description alone.

## Baseline comparison (`review` only)
Give the applied task to a second fresh subagent without the skill, then have a third grade both answers blind (A and B in random order) against the cards. With-skill must win.

## Repair
Fix the gaps and re-run only what failed: for a quiz, only the missed questions.

## Scores
`{"quiz": "9/10", "apply": "win", "trigger": {"fire": "5/5", "false_fire": "0/5"}}`
