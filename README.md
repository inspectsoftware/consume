# consume

A [Claude Code](https://code.claude.com) skill that absorbs material and keeps it. Hand it a PDF, a docs site, a repo, a YouTube tutorial, a song, a piece of art, a 3D model or the workflow you just did. It extracts what Claude can perceive, distills the knowledge that is new to the model, and files it into a **domain skill** (`consumed-<domain>`) that later sessions apply on their own, then checks that the knowledge stuck.

```
/consume https://www.youtube.com/watch?v=...      a tutorial
/consume ./docs/handbook.pdf ./notes/             files and folders
/consume https://docs.example.com/                 a docs site (mapped, then consumed in slices)
/consume https://github.com/owner/repo             a codebase's conventions
/consume ./track.wav ./scene.glb ./character.psd   music, 3D, layered art
learn what we just did                             the current conversation's workflow
```

## What it does with each kind of material

| Material | What Claude ends up seeing |
|---|---|
| PDF, Word, PowerPoint, Excel, EPUB, HTML, Markdown, code | Markdown text in chunks, plus page images of figures |
| Web pages and docs sites | Main text as Markdown; sites are mapped from `llms.txt`, the sitemap or links, and robots.txt is respected |
| Repos | A compressed outline (repomix), README, manifests, entry points, tests, history |
| Images and art | The image (downscaled), EXIF, an 8-colour palette in hex; animated GIF/WebP as a contact sheet |
| PSD, Aseprite, SVG | The layer or frame tree, plus a flattened render |
| Video (file or YouTube and other yt-dlp sites) | Scene keyframes, timestamped 4×4 contact sheets, a timestamped transcript, captions |
| Speech | A timestamped transcript (faster-whisper `turbo`, on the GPU when there is one) |
| Music | Tempo, key, an approximate chord timeline, sections, loudness, spectrogram and waveform images |
| MIDI, MusicXML | Key, time signature, tempo marks, parts, chords per measure, the melody as text |
| 3D models (glb, gltf, fbx, obj, stl, ply, dae, 3ds, 3mf, usdz, vrml, vox) | Mesh stats, rig and animation list, 8 turntable renders, a top view and a wireframe |
| `.blend` | Objects, modifiers, materials and actions via `bpy`, then the 3D path |
| Another skill, or "what we just did" | Its steps, triggers and gotchas as procedures |

## How it works

```mermaid
flowchart LR
  I[inputs] --> P[probe] --> X[extract]
  X --> Q[quiz from the raw source] --> D[distill into cards and procedures]
  D --> S[consumed-domain skill, linted] --> V[verify mastery]
  V --> L[ledger and optional Obsidian note]
```

1. **Probe** each input by its content, not its extension, and skip what was already consumed.
2. **Budget**: huge sources (over 60 pages, 200 PDF pages, 90 minutes of media, 400 code files) are mapped in full, the first slice is consumed, and you are asked before the rest.
3. **Extract** with the scripts in `scripts/`. Up to 20k tokens of text is read directly; more goes to subagents, about 60k tokens each, that return only facts with locators.
4. **Quiz**: a fresh subagent writes 10 to 20 questions per domain from the raw source before anything is distilled. Sources under 4k tokens skip the quiz and stay **absorbed**.
5. **Distill** into a **card**: only what the model would not already know, every claim with a locator (page, timestamp, `file:line`, frame), procedures phrased "When [situation] → [action]".
6. **File** the card into a domain skill. Contradictions with earlier cards are researched in primary sources before anything is replaced; the loser is kept as superseded, or both are marked disputed. A linter blocks tool grants, shell injection lines, prompt-injection text and secrets.
7. **Verify**: one subagent takes a closed-book quiz (≥ 80%) and an applied task. When the domain's description is new or changed, a trigger check confirms that it fires on fitting prompts (≥ 4/5) and not on near misses (≤ 1/5). Passing makes an item **mastered**; otherwise it stays **absorbed** with its gaps listed. `/consume review` adds a blind comparison against a no-skill baseline.
8. **Record** it in the ledger, update the optional vault note, and report what Claude can now do.

## Guides

- [Setup guide](docs/setup.md): requirements, install, first-run downloads, configuration.
- [Usage guide](docs/usage.md): commands, what a run looks like, managing domains, costs, troubleshooting.

## Layout

```
SKILL.md           the skill's steps
references/        intake recipes, distillation, domain skill format, conflicts, verification, library
scripts/           probe, doc, web, media, music, image, model3d, blend, ledger, publish, lint_skill, vault, trigger_eval, setup
tests/             pytest suite and fixture generator
evals/             cases for `claude plugin eval`
```

## Licence

MIT, see [LICENSE](LICENSE). Dependencies are installed at run time and keep their own licences; note that PyMuPDF and pymupdf4llm are AGPL-3.0.
