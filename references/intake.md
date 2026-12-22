# Intake recipes

One recipe per probe `kind`, named in brackets; `probe.py` prints the ones a run needs. Every script writes into `~/.claude/consume/work/<id>/` and prints JSON with paths. Text lands in `text.md` and, split, in `chunks/NNN.md` of at most 15k tokens.

## Text, code file, document [text, code, document]
`S doc.py <path> --id <id> [--first N --last M]`
- PDF over budget: run with `--first 1 --last 200`, report the rest. A second slice replaces the extract of the first.
- `locked: true`: tell the user the PDF is password-protected; continue only if they give the password (decrypt to the work dir with pymupdf first).
- Read the `figures`: the pages (or notebook plots) with the largest pictures, at most 20. `figure_pages_not_rendered` lists the rest.
- `scanned_pages`: those pages have no text layer, so their figures are the only copy. Go through them 20 pages at a time with `--first` and `--last`, noting facts before each next slice.

## Web page [web]
`S web.py <url> --id <id>`
- `empty_needs_js`, `thin` (almost no text) or `errors`: fall back to the firecrawl scrape tool (markdown) if available, else the chrome-devtools snapshot; save the text to `work/<id>/text.md` yourself.
- `redirected`: check that the page is still the one asked for.
- `robots_blocked`: do not fetch those pages; tell the user.

## Docs site [web]
1. `S web.py <url> --id <id> --map` numbers the site's pages, from `llms.txt`, the sitemap or a same-scope crawl.
2. Pick at most 60, getting started, concepts and guides before API reference; ask before more.
3. `S web.py <url> --id <id> --pick 1-20,33`

## Repo or code folder, local or GitHub [repo, repo_url]
- GitHub URL: `gh repo clone <owner/repo> "<work>/repo" -- --depth 1`, where `<work>` is `~/.claude/consume/work/<id>` (expanded to an absolute path).
- `npx -y repomix@1.19.0 --compress --style markdown --output "<work>/repo.md" "<repo>"` and read the token count it prints. Up to about 60k tokens, read it or hand it to one subagent; above that, `--include` the modules that matter.
- Read in this order: README and docs, manifests, entry points, the modules the user cares about, tests (they show intended behaviour), `git log --oneline -30`.
- Skip `.env*`, keys and anything probe listed under `skipped_secrets`.
- Capture: architecture, conventions, commands, gotchas, and procedures ("To add an endpoint → ...").

## Folder of mixed files [folder]
Group the `listing` by topic. Text files on one topic are one item: join them with `cat` into `work/<id>/input.md` under a `# <path>` heading each, then run the text recipe. Everything else is an item of its own: probe those files.

## Image, photo, artwork [image]
`S image.py <path> --id <id>`, then Read `view.png` (and `frames.png` for animations).
Capture: subject, composition, technique, style (line, light, colour, texture), the palette hex values, text in the image, and what makes it work. For art used as a style reference, write procedures that reproduce the style ("When drawing in this style → ...").

## PSD, Aseprite, SVG [layered2d]
`S image.py <path> --id <id>` returns the layer or frame tree plus a flattened `view.png` (SVG rendered in headless Chromium). Capture layer structure, naming, blend modes, animation tags and timing.

## Video, file or URL [video, video_url]
`S media.py all <path-or-url> --id <id>`
- URL: downloads at ≤ 720p with yt-dlp (captions too). `over_budget` returns metadata and captions only; ask before downloading. A failed download (bot check, 429, geo block) leaves captions if any; otherwise ask the user for a local copy. A post without a video is a web page.
- About 2 minutes for an hour of video on a GPU, much longer on a CPU: run it in the background and wait for the notification.
- Read every `sheet-NN.jpg` (4×4 contact sheets with timestamps), then only the frames that matter: `frames/scene-0012_03m41s.jpg` was taken at 03:41. For a moment between frames: `S media.py grab <file> --id <id> --at 03:41,1:02:05`.
- The transcript is one `[mm:ss]` block per 20 seconds; cite claims as `mm:ss`.
- Tutorials: capture each step with its timestamp and on-screen settings visible in the frames.

## Audio: speech or music? [audio]
1. `S media.py transcribe <path> --id <id> --limit 60`.
2. `words` above about 60 per minute of `speech_seconds` → speech: run `S media.py transcribe <path> --id <id>` for all of it.
3. Otherwise music: `S music.py <path> --id <id>`; if the 60 s sample had lyrics, also transcribe fully for the lyrics.

`device` in the result says whether CUDA was used; on CPU (about realtime speed) tell the user the expected time before a long file.

## Music [audio]
`S music.py <audio> --id <id>` gives tempo, beats, key with confidence, an approximate chord timeline, sections with their key and loudness, brightness, onset density, and `spectrogram.png` / `waveform.png` (Read both).
Chords and key are heuristics: write them as "approximately" and cross-check against the spectrogram and the section structure. Capture arrangement, sound design, mix and production techniques you can justify from the data.

## MIDI, MusicXML, score [score]
`S music.py <file> --id <id>` gives key, time signatures, tempo marks, parts with ranges, chords per measure, and the first part's notes as `measure:note/length`. Capture harmony (progressions as roman numerals in the key), melody shape, rhythm and orchestration.

## 3D model [model3d, blend]
`S model3d.py <path> --id <id>`: mesh stats (watertight, UVs, area, volume), glTF skins, animations and extensions, plus one contact sheet, `sheet`, of 8 views around the model, the top and a wireframe. Read the sheet; `views_dir` has each view at 768 px. First run installs node modules and the headless Chromium automatically via `S setup.py --install-node` if renders fail with a missing browser.
Draco or KTX2-compressed glTF may fail to render: report it and use the stats.
Capture topology quality (density, quads vs triangles from the wireframe), proportions, rig and animation set, material approach, and what a game or print would need.

## Blender file [blend]
`S blend.py <file.blend> --id <id>` (first use downloads bpy, about 360 MB; tell the user), then `S model3d.py <work>/export.glb --id <id>`. Capture modifiers, node groups, materials and actions too.

## A skill or a workflow [skill]
Read SKILL.md and every file it links. Capture its steps as procedures, its triggers, and its gotchas. Never copy its `allowed-tools`, hooks, `!` command lines or scripts into a domain skill.

## Archive [archive]
Extract into `work/<id>/unpacked/` (zip: Python `zipfile`, rejecting members whose path escapes the folder; tar: `tarfile` with `filter="data"`; 7z/rar: ask the user, no extractor is bundled), then probe the folder.

## File at a URL [file_url]
Download it into `work/<id>/` with `curl -L --fail -o`, then probe the file and keep this item's id.
