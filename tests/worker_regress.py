import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent / "plugins" / "jtgp-core" / "lib"
SCRATCH = Path(tempfile.mkdtemp(prefix="jtgp-regress-"))
FAKE = (Path(__file__).resolve().parent / "fake_claude.py").as_posix()
sys.path.insert(0, str(LIB))

import board  # noqa: E402
import jtgp as core  # noqa: E402
import worker  # noqa: E402

results = []


def check(name, condition, detail=""):
    results.append((name, bool(condition)))
    print(("PASS " if condition else "FAIL ") + name + ("" if condition else f"  -> {detail}"), flush=True)


def fresh(name, **autopilot):
    root = SCRATCH / "regress" / name
    shutil.rmtree(root, ignore_errors=True)
    (root / ".jtgp").mkdir(parents=True)
    config = {"specs_root": "specs", "checks": ["true"], "board_prefix": "ERP", "max_cost_usd": 5,
              "autopilot": {"command": [sys.executable.replace("\\", "/"), FAKE], "stage_timeout_minutes": 0.25,
                            "idle_minutes": 0.2, **autopilot}}
    (root / ".jtgp" / "config.json").write_text(json.dumps(config), encoding="utf-8")
    return root, config


def cli(root, *args, env=None, timeout=180):
    full = dict(os.environ, **(env or {}))
    return subprocess.run([sys.executable, str(LIB / "jtgp.py"), "--cwd", str(root), *args], capture_output=True, text=True,
                          env=full, timeout=timeout)


def card(root, number):
    return board.load_card(root, number)


def alive(pid):
    if os.name != "nt":
        try:
            os.kill(int(pid), 0)
            return True
        except OSError:
            return False
    found = subprocess.run(["tasklist", "/FI", f"PID eq {int(pid)}", "/NH", "/FO", "CSV"], capture_output=True, text=True)
    return f'"{int(pid)}"' in found.stdout


root, config = fresh("flow")
cli(root, "card", "add", "Fluxo normal", "--ready")
out = cli(root, "worker", "start", "--once")
c = card(root, 1)
check("flow: card reaches Review after 5 stages", c["column"] == "review" and [s["stage"] for s in c["stages"]] ==
      ["spec", "plan", "critique", "execute", "verify"], (c["column"], c.get("stages"), out.stderr[-500:]))
check("flow: cost 5 x 0.25", abs(c["cost_usd"] - 1.25) < 1e-6, c["cost_usd"])
check("flow: runner_pid cleared", "runner_pid" not in c, c.get("runner_pid"))
prompts = [json.loads(line) for line in (root / ".fake" / "prompts.log").read_text().splitlines()]
check("env: session id stripped, headless set", all(p["session"] is None and p["headless"] == "1" for p in prompts), prompts[0])

root, config = fresh("step")
cli(root, "card", "add", "Passo a passo")
first = cli(root, "worker", "step", "1")
c = card(root, 1)
check("step: one stage then Review", c["column"] == "review" and len(c["stages"]) == 1 and "step done" in c["history"][-1]["text"],
      (c["column"], first.stdout, first.stderr[-300:]))
cli(root, "worker", "step", "1")
c = card(root, 1)
check("step: second step runs plan", [s["stage"] for s in c["stages"]] == ["spec", "plan"], c["stages"])
board.move(root, 1, "done")
refused = cli(root, "worker", "step", "1")
check("step: refuses a Done card", refused.returncode != 0 and "done" in refused.stderr + refused.stdout, refused.stderr[-200:])
cli(root, "card", "add", "Epico", "--epic")
refused = cli(root, "worker", "step", "2")
check("step: refuses an epic", refused.returncode != 0, refused.stdout + refused.stderr)

root, config = fresh("hang")
cli(root, "card", "add", "Trava", "--ready")
cli(root, "worker", "start", "--once", env={"FAKE_MODE": "hang"})
c = card(root, 1)
plan_stage = [s for s in c["stages"] if s["stage"] == "plan"]
check("hang: timed-out stage goes to Failed", c["column"] == "failed" and ("timed out" in c["last_error"] or "stuck" in c["last_error"]),
      (c["column"], c.get("last_error")))
check("hang: killed stage cost estimated > 0", plan_stage and plan_stage[0]["estimated"] and plan_stage[0]["cost_usd"] > 0, plan_stage)
pid = (root / ".fake" / "ERP-1.pid").read_text()
check("hang: agent process is dead", not alive(pid), pid)

root, config = fresh("limit")
cli(root, "card", "add", "Limite", "--ready")
cli(root, "worker", "start", "--once", env={"FAKE_MODE": "limit"})
c = card(root, 1)
state = worker.read_state(root)
check("limit: card back to Ready, backoff 1", c["column"] == "ready" and state.get("backoff_step") == 1, (c["column"], state))
cli(root, "worker", "resume")
worker.write_state(root, backoff_step=2)
cli(root, "worker", "start", "--once")
check("limit: backoff reset after a good stage", worker.read_state(root).get("backoff_step") == 0, worker.read_state(root))

root, config = fresh("e429")
cli(root, "card", "add", "Erro 429 no usage", "--ready")
cli(root, "worker", "start", "--once", env={"FAKE_MODE": "error429"})
c = card(root, 1)
check("usage-limit regex ignores usage numbers", c["column"] == "failed" and "boom" in c["last_error"], (c["column"], c.get("last_error")))

root, config = fresh("blocked")
cli(root, "card", "add", "Bloqueia", "--ready")
cli(root, "worker", "start", "--once", env={"FAKE_MODE": "blocked"})
c = card(root, 1)
check("blocked: Failed with needs-you", c["column"] == "failed" and "blocked-checks" in c["last_error"], c.get("last_error"))
cli(root, "card", "note", "1", "use o validador X")
c = card(root, 1)
check("note: Failed card back to Ready with resume", c["column"] == "ready" and c.get("resume"), c)
cli(root, "worker", "start", "--once")
c = card(root, 1)
prompts = [json.loads(line) for line in (root / ".fake" / "prompts.log").read_text().splitlines()]
resumed = [p for p in prompts if "This is a resume" in p["prompt"]]
check("note: resume runs execute with the note", resumed and resumed[0]["stage"] == "execute" and "validador X" in resumed[0]["prompt"], prompts[-3:])
check("note: card ends in Review, note consumed, resume gone", c["column"] == "review" and all(n["consumed"] for n in c["notes"])
      and "resume" not in c, (c["column"], c.get("notes")))
cli(root, "card", "note", "1", "renomeie o campo")
cli(root, "worker", "start", "--once")
prompts = [json.loads(line) for line in (root / ".fake" / "prompts.log").read_text().splitlines()]
check("note on Review (verified) reruns execute", "renomeie" in prompts[-2]["prompt"] and prompts[-2]["stage"] == "execute"
      and card(root, 1)["column"] == "review", [p["stage"] for p in prompts])

root, config = fresh("cancel", stage_timeout_minutes=2, idle_minutes=1)
cli(root, "card", "add", "Cancela", "--ready")
env = dict(os.environ, FAKE_MODE="slow")
running = subprocess.Popen([sys.executable, str(LIB / "jtgp.py"), "--cwd", str(root), "worker", "start", "--once"], env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
for _ in range(60):
    time.sleep(1)
    if card(root, 1).get("stage") == "plan" and card(root, 1)["column"] == "running":
        break
time.sleep(3)
cli(root, "card", "move", "1", "failed")
running.wait(timeout=60)
c = card(root, 1)
pid = (root / ".fake" / "ERP-1.pid").read_text()
check("cancel: manual move to Failed stops the agent", c["column"] == "failed" and not alive(pid), (c["column"], c.get("last_error")))
check("cancel: card keeps your move and its cost", c["last_error"] == "stopped by you" and c["stages"][-1]["stage"] == "plan"
      and c["stages"][-1]["cost_usd"] > 0, (c.get("last_error"), c["stages"]))

if os.name == "nt":
    root, config = fresh("orphan", stage_timeout_minutes=2, idle_minutes=1)
    cli(root, "card", "add", "Mata o worker", "--ready")
    running = subprocess.Popen([sys.executable, str(LIB / "jtgp.py"), "--cwd", str(root), "worker", "start", "--once"], env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        time.sleep(1)
        if card(root, 1).get("stage") == "plan":
            break
    time.sleep(2)
    pid = (root / ".fake" / "ERP-1.pid").read_text()
    running.kill()
    time.sleep(2)
    check("hard kill of the worker also kills its agent (job close)", not alive(pid), pid)
    cli(root, "worker", "start", "--once")
    c = card(root, 1)
    check("next worker recovers the orphaned Running card", c["column"] == "failed" and "worker stopped" in c["last_error"], c.get("last_error"))

root, config = fresh("child")
cli(root, "card", "add", "Filho em background")
started = time.time()
cli(root, "worker", "step", "1", env={"FAKE_MODE": "child"})
elapsed = time.time() - started
child = (root / ".fake" / "child.pid").read_text() if (root / ".fake" / "child.pid").exists() else "0"
check("background child does not hang the stage and dies", elapsed < 25 and not alive(child), (elapsed, child))

root, config = fresh("race")
board.create(root, config, "Corrida")
errors = []


def add_notes(prefix):
    for index in range(25):
        try:
            board.note(root, 1, f"{prefix}-{index}")
        except Exception as error:
            errors.append(error)


def churn():
    for index in range(50):
        worker.set_last_action(root, 1, f"action {index}")
        board.update(root, 1, lambda entry: entry.update(order=index))


threads = [threading.Thread(target=add_notes, args=(name,)) for name in "abcd"] + [threading.Thread(target=churn)]
[thread.start() for thread in threads]
[thread.join() for thread in threads]
c = card(root, 1)
check("race: 100 concurrent notes all kept", len(c["notes"]) == 100 and not errors, (len(c.get("notes", [])), errors[:2]))
check("race: no leftover tmp files", not list(board.board_dir(root).glob("*.tmp")), list(board.board_dir(root).iterdir()))
holder = subprocess.Popen([sys.executable, "-c", "import sys,time;sys.path.insert(0,sys.argv[1]);import board;from pathlib import Path;"
                           "h=board.hold(Path(sys.argv[2])/'.jtgp'/'board'/'1.lock');print('held',flush=True);time.sleep(300)",
                           str(LIB), str(root)], stdout=subprocess.PIPE, text=True)
holder.stdout.readline()
blocked = board.hold(board.board_dir(root) / "1.lock")
holder.kill(); holder.wait()
started = time.time()
board.update(root, 1, lambda entry: entry.update(order=1))
check("lock: held while owner lives, freed at once when it dies", blocked is None and time.time() - started < 2, (blocked, time.time() - started))
check("runner: unknown/dead runner id is not alive", not worker.runner_alive(root, "deadbeef0000"))
worker.claim(root, 1, "land", "verified", False)
board.move(root, 1, "failed")
c = worker.finish(root, 1, "review", "draft PR opened")
check("finish keeps a person's move made during the stage", c["column"] == "failed" and "runner" not in c, (c["column"], c.get("runner")))
handle = worker.lock(root)
check("worker lock: second lock refused, alive detected", worker.worker_alive(root) and board.hold(worker.worker_lock_path(root)) is None)
worker.unlock(handle)
check("worker lock: released", not board.is_held(worker.worker_lock_path(root)))

events = [{"event": "stage", "cost_usd": 1.0}, {"event": "run_end", "usage": {"cost_usd": 0.8}, "headless": True},
          {"event": "run_end", "usage": {"cost_usd": 0.3}}]
check("cost: headless run_end not double counted", core.issue_spend(events) == 1.3, core.issue_spend(events))

root, config = fresh("issuedir")
(root / "specs" / "ERP-1").mkdir(parents=True)
(root / "specs" / "ERP-1" / "runs.jsonl").write_text("")
(root / "specs" / "ERP-1-titulo").mkdir()
(root / "specs" / "ERP-1-titulo" / "CONTEXT.md").write_text("status: spec-approved\n")
check("issue_dir prefers the dir with CONTEXT.md", core.issue_dir(root, config, "ERP-1").name == "ERP-1-titulo",
      core.issue_dir(root, config, "ERP-1"))

repo = SCRATCH / "regress" / f"git-{int(time.time())}"
shutil.rmtree(repo, ignore_errors=True)
repo.mkdir(parents=True, exist_ok=True)
for command in [] if (repo / ".git").exists() else (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "x"], ["branch", "feat/ERP-1-ok"], ["branch", "harn/erp-2"]):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *command], cwd=repo, check=True)


def refused(branch, prefix=None):
    try:
        worker.checked_branch(repo, {}, branch, prefix)
        return False
    except RuntimeError:
        return True


check("branch: protected/unsafe/missing refused", all(refused(b) for b in ["main", "--force", "feat/none", "a..b", "", None]))
check("branch: existing feature branch accepted", not refused("feat/ERP-1-ok"))
check("branch: harn prefix enforced", refused("feat/ERP-1-ok", "harn/") and not refused("harn/erp-2", "harn/"))

os.environ["CLAUDE_CODE_SESSION_ID"] = "abc"
os.environ["CLAUDE_CODE_GIT_BASH_PATH"] = "C:/git/bash.exe"
os.environ["CLAUDE_CODE_USE_BEDROCK"] = "1"
env = worker.agent_env(worker.defaults({}), 7)
check("env: denylist keeps git bash path and bedrock, drops session",
      "CLAUDE_CODE_SESSION_ID" not in env and env.get("CLAUDE_CODE_GIT_BASH_PATH") and env.get("CLAUDE_CODE_USE_BEDROCK"), sorted(k for k in env if "CLAUDE" in k))

failed = [name for name, ok in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} passed")
sys.exit(1 if failed else 0)
