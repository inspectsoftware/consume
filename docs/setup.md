# Setup guide

## Requirements

| Tool | Why | Check |
|---|---|---|
| [Claude Code](https://code.claude.com) | Runs the skill; `claude -p` runs the trigger check | `claude --version` |
| [uv](https://docs.astral.sh/uv/) 0.14+ | Runs every script in its own Python 3.13 env, downloading Python itself | `uv --version` |
| [ffmpeg](https://ffmpeg.org/download.html) and ffprobe on PATH | Video frames, audio decoding, spectrograms | `ffmpeg -version` |
| [Node.js](https://nodejs.org) 20+ and npm | 3D and SVG renders, repomix, yt-dlp's JavaScript runtime | `node --version` |
| git, and optionally [gh](https://cli.github.com) | Cloning repos to consume | `gh --version` |
| An NVIDIA GPU (optional) | Fast transcription; without one it runs on the CPU at about realtime | `nvidia-smi` |

Your system Python version does not matter: uv fetches Python 3.13 for the scripts.

Tested on Windows 10 with an RTX 4060 laptop GPU. The scripts are plain Python and Node, so macOS and Linux should work. CUDA wheels are skipped on macOS, where transcription runs on the CPU.

## 1. Install uv

Windows (PowerShell):
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```
macOS and Linux:
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```
Open a new terminal so `uv` is on PATH.

## 2. Install the skill

Clone it into your personal skills folder. The folder name must be `consume`.

Windows:
```powershell
git clone https://github.com/inspectsoftware/consume "$env:USERPROFILE\.claude\skills\consume"
```
macOS and Linux:
```bash
git clone https://github.com/inspectsoftware/consume ~/.claude/skills/consume
```

Claude Code picks up new skills while running; if `/consume` does not appear, run `/reload-skills` or restart.

## 3. Install the renderer and check the tools

From the skill folder:
```bash
cd ~/.claude/skills/consume/scripts
uv run --script setup.py --install-node --budget 0.02
```
- `--install-node` installs `three` and `playwright-core` into `scripts/node_modules` and downloads Playwright's headless Chromium (about 140 MB). It renders 3D models and SVGs; a regular browser is not used, because many have no WebGL in headless mode.
- `--budget 0.02` raises `skillListingBudgetFraction` in `~/.claude/settings.json` to 2% of the context window (a backup is written to `settings.json.consume-bak`). Claude Code drops skill descriptions once the skill listing passes its budget (1% by default), and a domain skill whose description is dropped stops triggering. Skip the flag if you have few skills.

The command prints JSON: every tool it found, the GPU, and whether the headless browser launches. `missing` must be empty.

## 4. First-run downloads

Each script declares its own dependencies, so the first use of a kind of material downloads them once into uv's cache:

| First use | Downloads |
|---|---|
| Any script | Python 3.13 (about 25 MB) |
| Documents | markitdown, PyMuPDF |
| Video or speech | faster-whisper, yt-dlp, CUDA libraries on Windows and Linux (about 1.5 GB), and the Whisper `turbo` model (about 1.6 GB) |
| Music | librosa, music21 |
| 3D | trimesh |
| `.blend` | bpy (about 360 MB) |

## 5. Configure (optional)

Create `~/.claude/consume/config.json` to change any default:

```json
{
  "cache_cap_gb": 10,
  "domain_cap": 15,
  "budgets": {"web_pages": 60, "pdf_pages": 200, "media_minutes": 90, "code_files": 400, "images": 50},
  "vault": "~/Documents/MyVault",
  "vault_folder": "Knowledge/Consumed"
}
```

| Key | Meaning |
|---|---|
| `cache_cap_gb` | Size cap of the raw-source cache; the least recently used items are evicted first. Distilled knowledge is never evicted. |
| `domain_cap` | Number of domain skills after which consume proposes merging two before creating another |
| `budgets` | How much of a huge source is consumed before you are asked |
| `vault` | Path to an [Obsidian](https://obsidian.md) vault. When set, every domain gets a note there. Unset means no notes. |
| `vault_folder` | Folder inside the vault for those notes |

## 6. Run the tests (optional)

```bash
cd ~/.claude/skills/consume/tests
uv run --python 3.13 --with pytest --with pyyaml pytest -q
```
The tests generate their own fixtures (speech via Windows text-to-speech, so the speech-based tests need Windows) and take about four minutes in sequence after the first-run downloads; add `--with pytest-xdist` and `-n 4` to run them in parallel. The trigger test makes billed `claude -p` runs and only runs with `CONSUME_TRIGGER_TESTS=1`.

## Uninstall

Delete `~/.claude/skills/consume`, any `~/.claude/skills/consumed-*` folders you no longer want, and `~/.claude/consume` (ledger, cache, work files). Remove `skillListingBudgetFraction` from `~/.claude/settings.json` if you added it.
