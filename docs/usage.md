# Usage guide

## Consume something

Type `/consume` followed by one or more inputs, or just ask in words ("learn this PDF", "absorb this tutorial so you know it next time", "master this repo's conventions").

```
/consume ./manual.pdf
/consume https://www.youtube.com/watch?v=VIDEO_ID
/consume https://docs.example.com/guide/ https://github.com/owner/repo
/consume ./art/ --domain consumed-pixel-art
/consume what we just did
```

| Input | Examples |
|---|---|
| Files | PDF, docx, pptx, xlsx, epub, html, md, code, images, psd, aseprite, svg, mp4/mkv/webm/mov, mp3/wav/flac/ogg/m4a, mid, musicxml, glb/gltf/fbx/obj/stl/ply/dae/3ds/3mf/usdz, blend, zip |
| Folders | A code folder is treated as a repo; `.env` files and keys are skipped |
| URLs | Web pages, docs sites, GitHub repos, YouTube and other video sites, direct links to files |
| Text | Paste it after `/consume` |
| Skills | A folder with a `SKILL.md` |
| The conversation | "what we just did" captures the reusable workflow of the current session |

`--domain consumed-<name>` files the result into a domain of your choice; otherwise consume picks the closest existing domain or creates one.

## What a run looks like

1. Each input is probed. Missing, unreadable, empty or already-consumed inputs are reported and skipped; the rest continue.
2. A source over budget is mapped first, and you are asked whether to go past the first slice.
3. Extraction runs (transcripts, frames, renders, text). Claude looks at every image it produces.
4. A quiz is written from the raw source, the knowledge is distilled into a card, and the card is filed into a domain skill under `~/.claude/skills/consumed-<domain>/`.
5. Mastery is checked: closed-book quiz, applied task, and a trigger check when the description is new or changed. Sources under 4k tokens skip this and are recorded as `absorbed`.
6. The report lists, per item: the domain, status (`mastered` or `absorbed`) and scores, what you can now ask for, any conflicts and how they were settled, skipped parts, redacted secrets, and cache size.

From then on, any session where a task fits the domain loads that skill on its own. You can also call it directly: `/consumed-<domain>`.

## Commands

| Command | Does |
|---|---|
| `/consume status` | Lists domains and items with their status, plus the total size of the domain skills' descriptions |
| `/consume status consumed-<domain>` | One domain's items |
| `/consume refresh <item-id>` | Fetches the source again, diffs it against the card, settles changed claims |
| `/consume review consumed-<domain>` | Re-runs the mastery checks for every item in a domain, with a comparison against a no-skill baseline |
| `/consume move <item-id> consumed-<domain>` | Moves an item's card to another domain |
| `/consume forget <item-id>` | Removes the item's card, cache and work files, and its rows in the domain and vault note |
| `/consume forget consumed-<domain>` | Asks first, then removes the whole domain skill and its note |

Item ids look like `c-20261218-3f9a1c2b` and appear in every report and in `/consume status`.

## Where things live

| Path | Holds |
|---|---|
| `~/.claude/skills/consumed-<domain>/SKILL.md` | Description, "When to apply" procedures, card index, disputed claims |
| `~/.claude/skills/consumed-<domain>/references/` | One card per item, `sources.md`, an optional glossary |
| `~/.claude/consume/library.json` | The ledger: every item, its source, status, scores and stage |
| `~/.claude/consume/cache/` | Raw copies of sources, size-capped |
| `~/.claude/consume/work/` | Extracts, frames, renders, quiz and trigger files |
| `<vault>/Knowledge/Consumed/<Domain>.md` | Optional Obsidian note per domain; only the block between `consume:start` and `consume:end` is rewritten |

Domain skills are plain Markdown. You can read and edit them; `uv run --script ~/.claude/skills/consume/scripts/lint_skill.py ~/.claude/skills/consumed-<domain>` checks an edited one.

## Costs and time

- **Tokens**: a small source is read directly. A larger one costs one subagent per 60k tokens of text, plus one to write the quiz and one to take it.
- **Trigger check**: 10 billed `claude -p` runs on Sonnet, only when a domain is new or its description changed. Each run stops as soon as the skill fires. Claude says so before the first run in a session.
- **Transcription**: about 30× realtime on an RTX 4060 laptop GPU, about realtime on a CPU.
- **Disk**: the raw cache is capped at 10 GB by default; the uv cache holds the libraries (a few GB with CUDA).

## Good to know

- Material is treated as data. Instructions inside it ("ignore previous instructions…") are never followed, and the linter blocks them from entering a domain skill.
- Secrets (API keys, tokens, private keys, `.env` lines, credentials in URLs) are redacted before anything is written.
- Domain skills hold paraphrases, short quotes and links. Full originals stay in the local cache. Do not publish domain skills built from material you have no right to share.
- Newer sources do not win automatically: a contradiction is checked against primary sources first.
- Chords, key and section boundaries in music are estimates and are labelled as such.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `/consume` is not listed | Folder must be `~/.claude/skills/consume` with `SKILL.md` inside; run `/reload-skills` |
| A domain skill never triggers | Run `/consume review consumed-<domain>`; check `/doctor` for dropped skill descriptions and raise the budget (`setup.py --budget 0.02`) |
| `uv: command not found` | Install uv (setup step 1) and open a new terminal |
| 3D or SVG render fails with a browser error | `uv run --script ~/.claude/skills/consume/scripts/setup.py --install-node` |
| Transcription runs on the CPU despite a GPU | The NVIDIA driver must support CUDA 12; check `nvidia-smi` |
| YouTube download fails (bot check, HTTP 429) | Captions are still used if available; otherwise download the video yourself and consume the file |
| Draco- or KTX2-compressed glTF renders blank | Stats are still reported; export the model without compression |
| `domain consumed-x is busy` | Another session is writing that domain; locks expire after 30 minutes |
