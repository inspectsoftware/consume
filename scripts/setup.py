# /// script
# requires-python = "==3.13.*"
# ///
import argparse
import json
import shutil
import subprocess
from pathlib import Path

from common import HOME, emit, write_atomic

SCRIPTS = Path(__file__).parent
SETTINGS = Path.home() / ".claude" / "settings.json"


def tool(name: str) -> str | None:
    return shutil.which(name)


def gpu() -> str | None:
    if not tool("nvidia-smi"):
        return None
    out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"], capture_output=True, text=True).stdout.strip()
    return out or None


def node_ready() -> bool:
    return (SCRIPTS / "node_modules" / "three").exists() and (SCRIPTS / "node_modules" / "playwright-core").exists()


def browser_ready() -> bool:
    if not node_ready():
        return False
    res = subprocess.run(["node", "--input-type=module", "-e", "import {chromium} from 'playwright-core';const b=await chromium.launch();await b.close();"], cwd=SCRIPTS, capture_output=True, timeout=60)
    return res.returncode == 0


def set_budget(fraction: float) -> dict:
    data = json.loads(SETTINGS.read_text(encoding="utf-8")) if SETTINGS.exists() else {}
    current = data.get("skillListingBudgetFraction")
    if isinstance(current, (int, float)) and current >= fraction:
        return {"changed": False, "value": current}
    if SETTINGS.exists():
        shutil.copy2(SETTINGS, SETTINGS.with_name("settings.json.consume-bak"))
    data["skillListingBudgetFraction"] = fraction
    write_atomic(SETTINGS, json.dumps(data, indent=4, ensure_ascii=False) + "\n")
    return {"changed": True, "value": fraction, "previous": current}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--install-node", action="store_true", help="npm install three + playwright-core and the headless Chromium")
    ap.add_argument("--budget", type=float, help="raise skillListingBudgetFraction in ~/.claude/settings.json to at least this")
    a = ap.parse_args()
    HOME.mkdir(parents=True, exist_ok=True)
    result = {"ok": True}
    if a.install_node:
        subprocess.run([shutil.which("npm") or "npm", "install", "--silent"], cwd=SCRIPTS, check=False)
        subprocess.run(["node", "node_modules/playwright-core/cli.js", "install", "chromium-headless-shell"], cwd=SCRIPTS, check=False)
    if a.budget:
        result["budget"] = set_budget(a.budget)
    result["tools"] = {t: tool(t) for t in ("uv", "ffmpeg", "ffprobe", "node", "npm", "claude", "gh", "git")}
    result["gpu"] = gpu()
    result["node_modules"] = node_ready()
    result["headless_browser"] = browser_ready()
    result["missing"] = [t for t in ("ffmpeg", "ffprobe", "node") if not result["tools"][t]]
    result["home"] = str(HOME)
    emit(result)


if __name__ == "__main__":
    main()
