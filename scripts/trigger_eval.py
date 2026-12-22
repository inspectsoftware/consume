# /// script
# requires-python = "==3.13.*"
# ///
import argparse
import json
import shutil
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

from common import emit, fail, user_path

TIMEOUT_SECONDS = 180
FLAGS = ["--output-format", "stream-json", "--verbose", "--max-turns", "2", "--strict-mcp-config", "--no-session-persistence"]


def skills_called(event: dict) -> list[str]:
    parts = event["message"].get("content", []) if event.get("type") == "assistant" else []
    return [str(p.get("input", {}).get("skill", "")) for p in parts if p.get("type") == "tool_use" and p.get("name") == "Skill"]


def run(prompt: str, skill: str, model: str | None, cwd: str) -> dict:
    cmd = [shutil.which("claude"), "-p", prompt, *FLAGS] + (["--model", model] if model else [])
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", cwd=cwd)
    expired = threading.Event()
    timer = threading.Timer(TIMEOUT_SECONDS, lambda: (expired.set(), proc.kill()))
    timer.start()
    used, answered, error = [], False, None
    try:
        for line in proc.stdout:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            answered |= event.get("type") == "assistant" and not event.get("error")
            used += skills_called(event)
            if used:
                break
            if event.get("type") == "result" and event.get("is_error") and event.get("subtype") != "error_max_turns":
                error = str(event.get("result") or event.get("subtype"))[:200]
    finally:
        timer.cancel()
        proc.kill()
        proc.wait()
    if expired.is_set():
        error = "timeout"
    elif not answered:
        error = error or "claude returned no answer"
    fired = any(name == skill or name.endswith(":" + skill) for name in used)
    return {"prompt": prompt, "fired": fired, "used": used} | ({"error": error} if error and not fired else {})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cases", help='JSON file: {"skill": "...", "should": [...], "should_not": [...]}')
    ap.add_argument("--model", help="model alias for the runs; default: the CLI default")
    ap.add_argument("--parallel", type=int, default=5)
    a = ap.parse_args()
    if not shutil.which("claude"):
        fail("claude CLI not found; trigger check skipped", skipped=True)
    cases = json.loads(user_path(a.cases).read_text(encoding="utf-8"))
    skill = cases["skill"]
    jobs = [(p, True) for p in cases.get("should", [])] + [(p, False) for p in cases.get("should_not", [])]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as cwd, ThreadPoolExecutor(a.parallel) as pool:
        results = list(pool.map(lambda j: run(j[0], skill, a.model, cwd) | {"expected": j[1]}, jobs))
    errors = [{"prompt": r["prompt"], "error": r["error"]} for r in results if "error" in r]
    if errors:
        fail("some runs failed, so the check proves nothing; fix the cause and re-run", skipped=True, errors=errors)
    should = [r for r in results if r["expected"]]
    should_not = [r for r in results if not r["expected"]]
    fire = sum(r["fired"] for r in should)
    false_fire = sum(r["fired"] for r in should_not)
    passed = fire >= round(0.8 * len(should)) and false_fire <= round(0.2 * len(should_not))
    emit({"ok": True, "skill": skill, "passed": passed, "fire": f"{fire}/{len(should)}", "false_fire": f"{false_fire}/{len(should_not)}",
          "misses": [{"prompt": r["prompt"], "used": r["used"]} for r in should if not r["fired"]], "false_fires": [r["prompt"] for r in should_not if r["fired"]]})


if __name__ == "__main__":
    main()
