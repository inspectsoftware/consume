# Conflicts

A **conflict** is a claim in the new card that contradicts a claim in an existing card of the same domain (different value, opposite advice, incompatible procedure). Newer is not automatically right: verify first.

## Protocol
1. List each conflict: old claim with its card and locator, new claim with its locator.
2. Check scope first: different versions, platforms or contexts often make both true. If so, rewrite both claims with their scope ("in Blender 4.x …", "in 5.x …") and stop.
3. Research: primary sources first (official docs, specs, release notes, changelogs, source code, the author's own errata), then reputable secondary sources. Aim for at least two independent sources. Record each URL.
4. Decide:
   - **Verified**: the evidence supports one side. The winner stays or is written; the loser moves to the losing card's `## Superseded` section as `~~claim~~ superseded by <item/source> on <date>: <reason>. (<urls>)`.
   - **Unresolved** (no evidence, offline, sources split): keep both, add a `## Disputed` line to the domain SKILL.md, and tell the user.
5. Report every conflict with its outcome.

## Never
- Silently overwrite an old claim.
- Pick the newer source without evidence.
- Delete a superseded claim: its history explains later changes.
