import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

args = sys.argv[1:]
prompt = args[args.index("-p") + 1]
stage, issue = re.match(r"/jtgp-core:(\w+) (\S+)", prompt).groups()
mode = os.environ.get("FAKE_MODE", "ok")
root = Path.cwd()
issue_dir = root / "specs" / issue
issue_dir.mkdir(parents=True, exist_ok=True)
context = issue_dir / "CONTEXT.md"
transitions = {"spec": "spec-approved", "plan": "plan-draft", "critique": "plan-approved", "execute": "awaiting-verification", "verify": "verified"}
(root / ".fake").mkdir(exist_ok=True)
(root / ".fake" / f"{issue}.pid").write_text(str(os.getpid()))
with (root / ".fake" / "prompts.log").open("a", encoding="utf-8") as handle:
    handle.write(json.dumps({"issue": issue, "stage": stage, "prompt": prompt,
                             "session": os.environ.get("CLAUDE_CODE_SESSION_ID"),
                             "bash": os.environ.get("CLAUDE_CODE_GIT_BASH_PATH"),
                             "headless": os.environ.get("JTGP_HEADLESS")}) + "\n")


def emit(event):
    print(json.dumps(event), flush=True)


usage = {"input_tokens": 10, "output_tokens": 1000, "cache_read_input_tokens": 100000}
emit({"type": "system", "subtype": "init"})
emit({"type": "assistant", "message": {"id": "m1", "model": "claude-sonnet-4-5", "usage": usage,
                                       "content": [{"type": "tool_use", "name": "Bash", "input": {"command": f"fake {stage} {issue}"}}]}})
if mode == "hang" and stage == "plan":
    time.sleep(120)
if mode == "slow" and stage == "plan":
    for tick in range(60):
        emit({"type": "assistant", "message": {"id": f"s{tick}", "model": "claude-sonnet-4-5", "usage": usage, "content": []}})
        time.sleep(1)
if mode == "child" and stage == "spec":
    child = subprocess.Popen([sys.executable, "-c", "import time,os,pathlib;pathlib.Path('.fake/child.pid').write_text(str(os.getpid()));time.sleep(300)"],
                             stdout=sys.stdout, stderr=sys.stderr)
if mode == "limit" and stage == "plan":
    emit({"type": "result", "is_error": True, "result": "Claude AI usage limit reached|1796300000", "total_cost_usd": 0.0})
    sys.exit(1)
if mode == "error429" and stage == "plan":
    emit({"type": "result", "is_error": True, "result": "boom", "total_cost_usd": 0.1, "usage": {"output_tokens": 429}})
    sys.exit(1)
status = transitions[stage]
if mode == "blocked" and stage == "execute":
    status = "blocked-checks"
if mode == "stuck" and stage == "critique":
    status = "plan-draft"
lines = [f"# {issue}", "", "## Current state", f"status: {status}", "branch: feat/x", "worktree: ."]
context.write_text("\n".join(lines) + "\n", encoding="utf-8")
if stage == "verify":
    (issue_dir / "pr-description.md").write_text("fake", encoding="utf-8")
emit({"type": "result", "is_error": False, "result": f"{stage} done", "total_cost_usd": 0.25, "num_turns": 3,
      "session_id": "fake", "usage": {"input_tokens": 10, "output_tokens": 100, "cache_read_input_tokens": 1000}})
