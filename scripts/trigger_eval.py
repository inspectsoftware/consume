# /// script
# requires-python = "==3.13.*"
# ///
import argparse
import json
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import emit, fail


def run(prompt: str, skill: str, model: str | None, cwd: str) -> dict:
    exe = shutil.which("claude")
    cmd = [exe, "-p", prompt, "--output-format", "stream-json", "--verbose", "--max-turns", "2"] + (["--model", model] if model else [])
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240, cwd=cwd, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return {"prompt": prompt, "error": "timeout"}
    fired, used, tools, cost = False, [], [], 0.0
    for line in res.stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "assistant":
            for part in event["message"].get("content", []):
                if part.get("type") == "tool_use":
                    tools.append(part.get("name"))
                if part.get("type") == "tool_use" and part.get("name") == "Skill":
                    name = str(part.get("input", {}).get("skill", ""))
                    used.append(name)
                    fired |= name == skill or name.endswith(":" + skill)
        if event.get("type") == "result":
            cost = event.get("total_cost_usd") or 0.0
    return {"prompt": prompt, "fired": fired, "skills_used": used, "tools": tools, "cost_usd": round(cost, 4)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cases", help='JSON file: {"skill": "...", "should": [...], "should_not": [...]}')
    ap.add_argument("--model", help="model alias for the runs; default: the CLI default")
    ap.add_argument("--parallel", type=int, default=3)
    a = ap.parse_args()
    if not shutil.which("claude"):
        fail("claude CLI not found; trigger check skipped", skipped=True)
    cases = json.loads(Path(a.cases).read_text(encoding="utf-8"))
    skill = cases["skill"]
    jobs = [(p, True) for p in cases.get("should", [])] + [(p, False) for p in cases.get("should_not", [])]
    with tempfile.TemporaryDirectory() as cwd, ThreadPoolExecutor(a.parallel) as pool:
        results = list(pool.map(lambda j: run(j[0], skill, a.model, cwd) | {"expected": j[1]}, jobs))
    should = [r for r in results if r["expected"]]
    should_not = [r for r in results if not r["expected"]]
    fire = sum(r.get("fired", False) for r in should)
    false_fire = sum(r.get("fired", False) for r in should_not)
    passed = fire >= max(1, round(0.8 * len(should))) and false_fire <= max(0, round(0.2 * len(should_not)))
    emit({"ok": True, "skill": skill, "passed": passed, "fire": f"{fire}/{len(should)}", "false_fire": f"{false_fire}/{len(should_not)}",
          "cost_usd": round(sum(r.get("cost_usd", 0) for r in results), 2), "errors": [r for r in results if "error" in r],
          "misses": [{"prompt": r["prompt"], "tools": r.get("tools")} for r in should if not r.get("fired")], "false_fires": [r["prompt"] for r in should_not if r.get("fired")]})


if __name__ == "__main__":
    main()
