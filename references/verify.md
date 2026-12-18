# Verify mastery

An item is **mastered** only when all three checks pass. Record scores with `S ledger.py put '{"id":"<id>","scores":{...}}'`.

## 1. Closed-book quiz (≥ 8/10)
- Spawn a fresh subagent. Give it the domain skill path (`~/.claude/skills/consumed-<domain>/`) and the 10 questions from `work/<id>/quiz.json` without answers. It may read only the domain skill folder: no web, no work or cache folders.
- Grade its answers against the quiz answers yourself, strictly: partial = wrong.
- Each miss is a gap: add the missing fact or procedure to the card (with its locator from the quiz).

## 2. Applied task (with-skill beats baseline)
- Write one realistic task a user might give that needs this knowledge without naming it (for a tutorial: "set up X for Y"; for art: "describe how to paint Z in this style"; for a repo: "add feature F following this codebase's conventions" as a plan).
- Run two fresh subagents in parallel: one told to read the domain skill first, one with no skill.
- A third fresh subagent grades both outputs blind (labelled A and B in random order) against the card's facts: which is more correct and specific? With-skill must win.

## 3. Trigger check (≥ 4/5 fire, ≤ 1/5 false fire)
- Write `work/<id>/trigger.json`: `{"skill": "consumed-<domain>", "should": [5 prompts that need the domain but do not name it], "should_not": [5 near-miss prompts from neighbouring fields]}`.
- `S trigger_eval.py <work>/trigger.json --model sonnet`. Each prompt is a `claude -p` run (about $0.20 each on sonnet, so about $2 per item); say so before the first run of a session.
- Misses: rewrite the description with the missing nouns and situations. False fires: narrow it.
- `claude` CLI missing or not logged in: record `trigger: "unverified"` and say why.

## Repair loop
Fix the gaps, re-run only the failed checks, at most two rounds. Still failing: `status: absorbed`, and list the gaps in the report.

## Scores
```json
{"quiz": 9, "apply": "win", "trigger": {"fire": "5/5", "false_fire": "0/5"}}
```
