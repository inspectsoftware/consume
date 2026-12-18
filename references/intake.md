# Intake recipes

One recipe per probe `kind`. `S` = `uv run --script "${CLAUDE_SKILL_DIR}/scripts/<name>.py"`. Every script writes into `~/.claude/consume/work/<id>/` and prints JSON with paths. Chunks are `chunks/NNN.md` of about 6k tokens; hand each chunk to a subagent.

## Text, code file, document (pdf, docx, pptx, xlsx, epub, html, ipynb)
`S doc.py <path> --id <id> [--first N --last M]`
- PDF over budget: run with `--first 1 --last 200`, report the rest.
- `locked: true`: tell the user the PDF is password-protected; continue only if they give the password (decrypt to the work dir with pymupdf first).
- Read every `figures/page-NNNN.png`: diagrams and tables often hold the key facts.

## Web page
`S web.py <url> --id <id>`
- `empty_needs_js` or `errors`: fall back to the firecrawl scrape tool (markdown) if available, else the chrome-devtools snapshot; save the text to `work/<id>/text.md` yourself.
- `robots_blocked`: do not fetch those pages; tell the user.

## Docs site
1. `S web.py <url> --id <id> --map` lists pages from `llms.txt`, the sitemap, or a same-scope crawl.
2. Over 60 pages: pick the first 60 in reading order (getting started, concepts, guides before API reference), ask before the rest.
3. `S web.py <url> --id <id> --pages <url1> <url2> ...`

## Repo or code folder (local or GitHub URL)
- GitHub URL: `gh repo clone <owner/repo> "<work>/repo" -- --depth 1`, where `<work>` is `~/.claude/consume/work/<id>` (expanded to an absolute path).
- `npx -y repomix@1.19.0 --compress --style markdown --output "<work>/repo.md" "<repo>"` and read the token count it prints.
- Read in this order: README and docs, manifests, entry points, the modules the user cares about, tests (they show intended behaviour), `git log --oneline -30`.
- Skip `.env*`, keys and anything probe listed under `skipped_secrets`.
- Capture: architecture, conventions, commands, gotchas, and procedures ("To add an endpoint → ...").

## Image, photo, artwork
`S image.py <path> --id <id>`, then Read `view.png` (and `frames.png` for animations).
Capture: subject, composition, technique, style (line, light, colour, texture), the palette hex values, text in the image, and what makes it work. For art used as a style reference, write procedures that reproduce the style ("When drawing in this style → ...").

## PSD, Aseprite, SVG
`S image.py <path> --id <id>` returns the layer or frame tree plus a flattened `view.png` (SVG rendered in headless Chromium). Capture layer structure, naming, blend modes, animation tags and timing.

## Video (file or URL)
`S media.py all <path-or-url> --id <id>`
- URL: downloads at ≤ 720p with yt-dlp (captions too). `over_budget` returns metadata and captions only; ask before downloading. A failed download (bot check, 429, geo block) leaves captions if any; otherwise ask the user for a local copy.
- Read every `sheet-NN.jpg` (4×4 contact sheets with timestamps) first, then the scene frames that matter; `frames/index.json` maps each frame to its timestamp.
- The transcript is `[mm:ss]` lines; cite claims as `mm:ss`.
- Tutorials: capture each step with its timestamp and on-screen settings visible in the frames.

## Audio: speech or music?
1. `S media.py transcribe <path> --id <id> --limit 60`.
2. `words` above about 60 per minute of `speech_seconds` → speech: run `S media.py transcribe <path> --id <id>` for all of it.
3. Otherwise music: `S music.py <path> --id <id>`; if the 60 s sample had lyrics, also transcribe fully for the lyrics.

`device` in the result says whether CUDA was used; on CPU (about realtime speed) tell the user the expected time before a long file.

## Music
`S music.py <audio> --id <id>` gives tempo, beats, key with confidence, an approximate chord timeline, sections with their key and loudness, brightness, onset density, and `spectrogram.png` / `waveform.png` (Read both).
Chords and key are heuristics: write them as "approximately" and cross-check against the spectrogram and the section structure. Capture arrangement, sound design, mix and production techniques you can justify from the data.

## MIDI, MusicXML, score
`S music.py <file> --id <id>` gives key, time signatures, tempo marks, parts with ranges, chords per measure, and the first part's notes as `measure:note/length`. Capture harmony (progressions as roman numerals in the key), melody shape, rhythm and orchestration.

## 3D model (glb, gltf, fbx, obj, stl, ply, dae, 3ds, 3mf, usdz, wrl, vox)
`S model3d.py <path> --id <id>`: mesh stats (watertight, UVs, area, volume), glTF skins, animations and extensions, plus renders `renders/view-01..08.png`, `top.png`, `wireframe.png` (Read them). First run installs node modules and the headless Chromium automatically via `S setup.py --install-node` if renders fail with a missing browser.
Draco or KTX2-compressed glTF may fail to render: report it and use the stats.
Capture topology quality (density, quads vs triangles from the wireframe), proportions, rig and animation set, material approach, and what a game or print would need.

## Blender file
`S blend.py <file.blend> --id <id>` (first use downloads bpy, about 360 MB; tell the user), then `S model3d.py <work>/export.glb --id <id>`. Capture modifiers, node groups, materials and actions too.

## A skill or a workflow
Read SKILL.md and every file it links. Capture its steps as procedures, its triggers, and its gotchas. Never copy its `allowed-tools`, hooks, `!` command lines or scripts into a domain skill.

## Archive (zip, 7z)
Extract into `work/<id>/unpacked/` (zip: Python `zipfile`, rejecting members whose path escapes the folder; 7z/rar: ask the user, no extractor is bundled), then probe the folder.

## File URL (a PDF, image, audio or model at a URL)
Download it into `work/<id>/` with `curl -L --fail -o`, then probe the file.
