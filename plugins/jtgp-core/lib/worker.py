import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
import uuid
from pathlib import Path

import board
import jtgp as core

STAGE_BY_STATUS = {
    None: "spec",
    "": "spec",
    "spec-draft": "spec",
    "spec-approved": "plan",
    "plan-draft": "critique",
    "plan-approved": "execute",
    "in-progress": "execute",
    "awaiting-verification": "verify",
}
FINAL_STATUSES = {"verified"}
BLOCKED_STATUSES = {"blocked-checks", "blocked-budget", "needs-input"}
RESUMABLE_BY_EXECUTE = {"verified", "blocked-checks", "blocked-budget"}
USAGE_LIMIT = re.compile(r"(?i)(usage limit|rate limit|limit reached|resets? at|overloaded|\b429\b)")
BACKOFF_MINUTES = [15, 30, 60]
POLL_SECONDS = 15
CARD_POLL_SECONDS = 5
MAX_STAGES_PER_RUN = 8
SAFE_BRANCH = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
PROTECTED_BRANCHES = {"main", "master", "develop", "trunk", "HEAD"}
SESSION_ENV = {"CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CLAUDE_PID", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_CHILD_NOTES_DIR",
               "CLAUDE_CODE_SESSION_ATTENDED", "CLAUDE_EFFORT", "CLAUDE_CODE_EXECPATH", "CLAUDE_CODE_SSE_PORT"}
SESSION_ENV_PREFIXES = ("CLAUDE_CODE_CHILD_", "CLAUDE_CODE_MESSAGING_")

ACTIVE = {}
ACTIVE_GUARD = threading.Lock()
STOPPING = threading.Event()
RUNNER_ID = uuid.uuid4().hex[:12]
RUNNER = {"handle": None, "worker": None}
RUNNER_GUARD = threading.Lock()

AUTONOMY = " ".join("""You are running headless inside the jtgp pipeline (no human is watching this session).
- Never ask the user a question and never wait for confirmation. Where a skill says to confirm with the user, decide yourself, follow the engagement rules, and record each assumption under an "Assumptions" heading in SPEC.md.
- If a decision truly belongs to a person (scope, business rule, destructive action, anything outside the card), stop: set CONTEXT.md status to `needs-input`, write the question under "## Open questions" in CONTEXT.md, and end your turn.
- Never merge, never push to a protected branch, never open or comment on a PR, never touch the issue tracker, unless this prompt says so.
- Use only the local repository and the plugin tools. Do not call external services.
- Finish by updating CONTEXT.md status exactly as the skill says.""".splitlines())


class Busy(Exception):
    pass


def defaults(config):
    autopilot = config.get("autopilot") or {}
    return {
        "queue": bool(autopilot.get("queue", False)),
        "plan": bool(autopilot.get("plan", False)),
        "land": autopilot.get("land", "review"),
        "max_parallel": int(autopilot.get("max_parallel", 1)),
        "budget_24h_usd": float(autopilot.get("budget_24h_usd", 0) or 0),
        "stage_timeout_minutes": float(autopilot.get("stage_timeout_minutes", 60)),
        "idle_minutes": float(autopilot.get("idle_minutes", 15)),
        "permission_mode": autopilot.get("permission_mode", "auto"),
        "allowed_tools": autopilot.get("allowed_tools") or [],
        "model": autopilot.get("model"),
        "strict_mcp": bool(autopilot.get("strict_mcp", True)),
        "plugin_dir": autopilot.get("plugin_dir"),
        "keep_env": autopilot.get("keep_env") or ["CLAUDE_CONFIG_DIR"],
        "stop_after": autopilot.get("stop_after"),
        "command": autopilot.get("command") or ["claude"],
    }


def context_status(root, config, issue):
    path = core.issue_dir(root, config, issue) / "CONTEXT.md"
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = re.match(r"^\s*status:\s*`?([a-z-]*)`?\s*$", line)
        if match:
            return match.group(1)
    return None


def context_field(root, config, issue, field):
    path = core.issue_dir(root, config, issue) / "CONTEXT.md"
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = re.match(rf"^\s*{field}:\s*(.+?)\s*$", line)
        if match:
            return match.group(1).strip("`")
    return None


def next_stage(status):
    if status in FINAL_STATUSES:
        return "land"
    if status in BLOCKED_STATUSES:
        return None
    return STAGE_BY_STATUS.get(status, "spec")


def agent_env(knobs, card_number):
    keep = set(knobs["keep_env"])
    env = {key: value for key, value in os.environ.items()
           if key in keep or not (key in SESSION_ENV or key.startswith(SESSION_ENV_PREFIXES))}
    env["JTGP_HEADLESS"] = "1"
    env["JTGP_CARD"] = str(card_number)
    return env


def stage_prompt(config, card, stage, issue, notes, resumed_from=None):
    lines = [f"/jtgp-core:{stage} {issue}", ""]
    if stage == "spec":
        lines += [
            "The issue is this board card (issue tracker: treat as `manual`, the card is the description):",
            f"Title: {card['title']}",
            f"Details: {card.get('details') or '(none)'}",
            "Goal type: Implement, unless the card clearly says it is a bug fix or an investigation.",
        ]
    if resumed_from:
        lines += ["", f"This is a resume: CONTEXT.md status is `{resumed_from}` and the card owner sent the messages below. "
                      "Continue on the same branch and worktree, apply them, and finish the skill as usual."]
    if notes:
        lines += ["", "Messages from the person who owns this card (they override the plan where they conflict):"]
        lines += [f"- {item['text']}" for item in notes]
    return "\n".join(lines)


def claude_command(knobs, prompt, budget):
    base = list(knobs["command"]) if isinstance(knobs["command"], list) else [knobs["command"]]
    base[0] = shutil.which(core.native_path(base[0])) or core.native_path(base[0])
    through_shell = base[0].lower().endswith((".cmd", ".bat"))
    command = [*base, "-p", *([] if through_shell else [prompt]), "--output-format", "stream-json", "--verbose",
               "--permission-mode", knobs["permission_mode"], "--append-system-prompt", AUTONOMY]
    if knobs["model"]:
        command += ["--model", knobs["model"]]
    if knobs["allowed_tools"]:
        command += ["--allowedTools", *knobs["allowed_tools"]]
    if knobs["strict_mcp"]:
        command += ["--strict-mcp-config"]
    if knobs["plugin_dir"]:
        command += ["--plugin-dir", knobs["plugin_dir"]]
    if budget is not None:
        command += ["--max-budget-usd", f"{max(budget, 0.01):.2f}"]
    return command, prompt if through_shell else None


def describe_tool(block):
    name = block.get("name", "tool")
    data = block.get("input") or {}
    detail = data.get("command") or data.get("file_path") or data.get("pattern") or data.get("description") or data.get("skill") or ""
    return f"{name}: {board.short(str(detail), 100)}"


def estimate_cost(messages):
    if not messages:
        return 0.0
    pricing = core.load_pricing()
    return round(sum(core.cost_of(model, usage, pricing)[0] for model, usage in messages.values()), 4)


def set_last_action(root, number, action):
    def change(card):
        if card["column"] == "running":
            card["last_action"] = action
    try:
        board.update(root, number, change)
    except (RuntimeError, OSError):
        pass


def run_agent(root, number, invocation, knobs, cwd):
    command, stdin_text = invocation
    log = board.log_path(root, number)
    job = core.WindowsJob() if os.name == "nt" else None
    options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | core.CREATE_SUSPENDED} if job else {"start_new_session": True}
    try:
        process = subprocess.Popen(command, cwd=cwd, env=agent_env(knobs, number), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   stdin=subprocess.PIPE if stdin_text else subprocess.DEVNULL, **options)
    except OSError:
        if job:
            job.close()
        raise
    if job:
        job.adopt(process)
    with ACTIVE_GUARD:
        ACTIVE[process.pid] = (process, job)
    try:
        return watch_agent(root, number, process, job, knobs, log, stdin_text)
    finally:
        with ACTIVE_GUARD:
            ACTIVE.pop(process.pid, None)
        try:
            core.kill_tree(process, job)
        except OSError:
            pass
        if process.poll() is None:
            process.kill()
        if job:
            job.close()


def watch_agent(root, number, process, job, knobs, log, stdin_text):
    if stdin_text:
        try:
            process.stdin.write(stdin_text.encode("utf-8"))
            process.stdin.close()
        except OSError:
            pass
    state = {"last_output": time.time(), "result": None, "action": None, "messages": {}}

    def reader():
        with log.open("a", encoding="utf-8") as sink:
            for raw in process.stdout:
                text = raw.decode("utf-8", errors="replace")
                sink.write(text)
                sink.flush()
                state["last_output"] = time.time()
                try:
                    event = json.loads(text)
                except json.JSONDecodeError:
                    continue
                if event.get("type") == "assistant":
                    message = event.get("message") or {}
                    usage, message_id = message.get("usage"), message.get("id")
                    if usage and message_id:
                        kept = state["messages"].get(message_id)
                        if kept is None or usage.get("output_tokens", 0) >= kept[1].get("output_tokens", 0):
                            state["messages"][message_id] = (message.get("model") or "unknown", usage)
                    for block in message.get("content") or []:
                        if block.get("type") == "tool_use":
                            state["action"] = describe_tool(block)
                elif event.get("type") == "result":
                    state["result"] = event

    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    started = time.time()
    outcome = None
    cancelled = False
    written_action = None
    last_card_check = started
    while process.poll() is None:
        time.sleep(1)
        current = time.time()
        if state["action"] != written_action:
            written_action = state["action"]
            set_last_action(root, number, written_action)
        if current - last_card_check >= CARD_POLL_SECONDS:
            last_card_check = current
            try:
                column = board.load_card(root, number)["column"]
            except (RuntimeError, OSError, ValueError):
                column = "running"
            if column != "running":
                outcome, cancelled = f"stopped: card moved to {column}", True
        if STOPPING.is_set():
            outcome = "worker stopped while this card was running"
        elif knobs["stage_timeout_minutes"] and current - started > knobs["stage_timeout_minutes"] * 60:
            outcome = f"stage timed out after {knobs['stage_timeout_minutes']:g} min"
        elif knobs["idle_minutes"] and current - state["last_output"] > knobs["idle_minutes"] * 60:
            outcome = f"agent printed nothing for {knobs['idle_minutes']:g} min: stuck"
        if outcome:
            break
    try:
        core.kill_tree(process, job)
    except OSError:
        pass
    try:
        process.wait(timeout=30)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=30)
    thread.join(timeout=10)
    return {
        "result": state["result"],
        "outcome": outcome,
        "cancelled": cancelled,
        "seconds": round(time.time() - started, 1),
        "estimated_cost": estimate_cost(state["messages"]),
    }


def stop_all():
    STOPPING.set()
    with ACTIVE_GUARD:
        running = list(ACTIVE.values())
    for process, job in running:
        try:
            core.kill_tree(process, job)
        except OSError:
            pass


def spend_path(root):
    return root / ".jtgp" / "spend.jsonl"


def spent_last_24h(root):
    path = spend_path(root)
    if not path.exists():
        return 0.0
    cutoff = (time.time() - 86400) * 1000
    total = 0.0
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if entry.get("ts", 0) >= cutoff:
            total += entry.get("cost_usd", 0.0)
    return round(total, 4)


def record_spend(root, card_number, stage, cost, estimated=False):
    if not cost:
        return
    entry = {"ts": board.now_ms(), "card": card_number, "stage": stage, "cost_usd": cost}
    if estimated:
        entry["estimated"] = True
    with board.file_lock(spend_path(root).with_suffix(".lock")):
        with spend_path(root).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")


def state_path(root):
    return root / ".jtgp" / "worker.json"


def read_state(root):
    path = state_path(root)
    if not path.exists():
        return {}
    try:
        return board.read_json(path)
    except (json.JSONDecodeError, OSError):
        return {}


def write_state(root, **values):
    with board.file_lock(root / ".jtgp" / "worker-state.lock"):
        state = read_state(root)
        state.update(values)
        board.write_json(state_path(root), state)
        return state


def git_output(args, cwd):
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else None


def checked_branch(root, config, branch, prefix=None):
    if not branch or not SAFE_BRANCH.match(branch) or ".." in branch or branch.endswith((".lock", "/")):
        raise RuntimeError(f"branch {branch!r} is not a safe branch name")
    if prefix and not branch.startswith(prefix):
        raise RuntimeError(f"branch {branch!r} does not start with {prefix}")
    protected = set(PROTECTED_BRANCHES)
    if config.get("pr_base_branch"):
        protected.add(config["pr_base_branch"])
    default = git_output(["symbolic-ref", "--short", "refs/remotes/origin/HEAD"], root)
    if default:
        protected.add(default.split("/", 1)[-1])
    if branch in protected:
        raise RuntimeError(f"branch {branch!r} is protected; the pipeline never pushes it")
    if git_output(["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], root) is None:
        raise RuntimeError(f"branch {branch!r} does not exist in this repository")
    return branch


def gh_env(config):
    env = dict(os.environ)
    if config.get("gh_user"):
        token = subprocess.run(["gh", "auth", "token", "-u", config["gh_user"]], capture_output=True, text=True)
        if token.returncode == 0:
            env["GH_TOKEN"] = token.stdout.strip()
    return env


def open_draft_pr(root, config, issue, title, branch, prefix=None, require_body=True):
    try:
        branch = checked_branch(root, config, branch, prefix)
    except RuntimeError as error:
        return "failed", f"no PR: {error}", None
    body = core.issue_dir(root, config, issue) / "pr-description.md"
    if require_body and not body.exists():
        return "failed", "no PR: pr-description.md is missing", None
    env = gh_env(config)
    push = subprocess.run(["git", "push", "-u", "origin", f"refs/heads/{branch}:refs/heads/{branch}"],
                          cwd=root, capture_output=True, text=True, env=env)
    if push.returncode != 0:
        return "failed", f"git push failed: {board.short(push.stderr, 200)}", None
    command = ["gh", "pr", "create", "--draft", "--head", branch, "--title", f"{issue}: {title}"]
    command += ["--body-file", str(body)] if body.exists() else ["--body", f"{issue}: verify pending (/jtgp:verify {issue})"]
    if config.get("pr_base_branch"):
        command += ["--base", config["pr_base_branch"]]
    created = subprocess.run(command, cwd=root, capture_output=True, text=True, env=env)
    if created.returncode != 0:
        return "failed", f"gh pr create failed: {board.short(created.stderr, 200)}", None
    url = created.stdout.strip().splitlines()[-1]
    return "review", f"draft PR opened: {url} (merge stays with a person)", url


def land(root, config, card, issue, knobs):
    if knobs["land"] != "pr":
        return "review", "verified: open the PR yourself (land = review)", {}
    column, message, url = open_draft_pr(root, config, issue, card["title"], context_field(root, config, issue, "branch"))
    return column, message, {"pr_url": url} if url else {}


def stage_budget(root, config, card, knobs):
    limits = []
    cap = float(config.get("max_cost_usd") or 0)
    if cap:
        limits.append(cap - card.get("cost_usd", 0.0))
    if knobs["budget_24h_usd"]:
        limits.append(knobs["budget_24h_usd"] - spent_last_24h(root))
    return min(limits) if limits else None


def runners_dir(root):
    return root / ".jtgp" / "runners"


def runner_id(root):
    with RUNNER_GUARD:
        if RUNNER["handle"] is None:
            RUNNER["handle"] = board.hold(runners_dir(root) / f"{RUNNER_ID}.lock", timeout=5)
            if RUNNER["handle"] is None:
                raise RuntimeError("could not register this process as a runner")
    return RUNNER_ID


def runner_alive(root, runner):
    if not runner:
        return False
    if runner == RUNNER_ID:
        return True
    path = runners_dir(root) / f"{runner}.lock"
    if board.is_held(path):
        return True
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
    return False


def claim(root, number, stage, status, resumed):
    me = runner_id(root)

    def change(card):
        runner = card.get("runner")
        if card["column"] == "running" and runner and runner != me and runner_alive(root, runner):
            raise Busy(f"card #{number} is already running in another process")
        card.pop("resume", None)
        card["stage"] = stage
        card["column"] = "running"
        card["runner"] = me
        card["runner_pid"] = os.getpid()
        card["claimed_at"] = board.now_ms()
        board.record(card, "stage", f"{stage} {'resumed with your note' if resumed else 'started'} (status {status or 'none'})")
    return board.update(root, number, change)


def advance(root, config, number, knobs, single_stage=False):
    card = board.load_card(root, number)
    issue = board.issue_id(config, card)
    resume = bool(card.get("resume"))
    for run in range(MAX_STAGES_PER_RUN):
        if run and card["column"] != "running":
            return card
        if run and not single_stage:
            reason = held_back(root, knobs)
            if reason:
                return finish(root, number, "ready", f"held back before the next stage: {reason}")
        status = context_status(root, config, issue)
        stage = next_stage(status)
        resumed_from = None
        if resume:
            resume = False
            if status in RESUMABLE_BY_EXECUTE:
                stage, resumed_from = "execute", status
            elif status == "needs-input":
                stage = (card.get("stages") or [{}])[-1].get("stage") or "spec"
                resumed_from = status
        if stage is None:
            return finish(root, number, "failed", f"status {status}: needs you (see {issue}/CONTEXT.md)")
        if stage == "land":
            card = claim(root, number, "land", status, False)
            column, message, fields = land(root, config, card, issue, knobs)
            return finish(root, number, column, message, **fields)
        budget = stage_budget(root, config, card, knobs)
        if budget is not None and budget <= 0:
            return finish(root, number, "failed", f"budget exhausted before {stage}: card ${card.get('cost_usd', 0):.2f}, "
                                                  f"last 24 h ${spent_last_24h(root):.2f}")
        notes = board.pending_notes(card)
        card = claim(root, number, stage, status, bool(resumed_from))
        card["issue_id"] = issue
        run_info = run_agent(root, number, claude_command(knobs, stage_prompt(config, card, stage, issue, notes, resumed_from), budget),
                             knobs, root)
        result = run_info["result"]
        estimated = result is None or result.get("total_cost_usd") is None
        cost = run_info["estimated_cost"] if estimated else float(result["total_cost_usd"])
        succeeded = not run_info["outcome"] and result is not None and not result.get("is_error")
        consumed = {item.get("id", item["text"]) for item in notes} if succeeded else set()

        def account(entry):
            entry["cost_usd"] = round(entry.get("cost_usd", 0.0) + cost, 4)
            entry["issue_id"] = issue
            entry.setdefault("stages", []).append({"stage": stage, "seconds": run_info["seconds"], "cost_usd": cost,
                                                   "estimated": estimated, "turns": (result or {}).get("num_turns"),
                                                   "session": (result or {}).get("session_id")})
            if consumed:
                board.consume_notes(entry, consumed)
        card = board.update(root, number, account)
        record_spend(root, number, stage, cost, estimated)
        core.append_event(root, config, issue, {"event": "stage", "stage": stage, "seconds": run_info["seconds"], "cost_usd": cost,
                                                "estimated": estimated, "usage": (result or {}).get("usage"),
                                                "outcome": run_info["outcome"] or ("error" if (result or {}).get("is_error") else "ok")})
        text = str((result or {}).get("result") or "")
        if run_info["cancelled"]:
            return board.update(root, number, release)
        if run_info["outcome"] == "worker stopped while this card was running":
            return finish(root, number, "ready" if knobs["queue"] else "failed", run_info["outcome"])
        if run_info["outcome"]:
            return finish(root, number, "failed", f"{stage}: {run_info['outcome']}")
        if result is None:
            return finish(root, number, "failed", f"{stage}: agent exited without a result (see .jtgp/board/{number}.log)")
        if result.get("is_error") and USAGE_LIMIT.search(text):
            pause(root)
            return finish(root, number, "ready", f"usage limit reached during {stage}; back to Ready")
        if result.get("is_error"):
            return finish(root, number, "failed", f"{stage}: {board.short(text, 300)}")
        clear_backoff(root)
        after = context_status(root, config, issue)
        card = board.update(root, number, lambda entry: board.record(
            entry, "stage", f"{stage} done in {run_info['seconds']:.0f}s, ${cost:.2f}, status {status or 'none'} -> {after or 'none'}"))
        if after == status:
            return finish(root, number, "failed", f"{stage} ended without moving CONTEXT.md status ({status}): {board.short(text, 200)}")
        if single_stage:
            column = "failed" if after in BLOCKED_STATUSES else "review"
            return finish(root, number, column, f"step done: {stage} -> {after}; `jtgp worker step {number}` runs the next stage, "
                                                "or move it to Ready for the worker")
        if knobs["stop_after"] and stage == knobs["stop_after"]:
            return finish(root, number, "failed" if after in BLOCKED_STATUSES else "review", f"stopped after {stage} ({after})")
    return finish(root, number, "failed", f"{MAX_STAGES_PER_RUN} stages in one go without reaching verified: look at the card")


def release(entry):
    for key in ("runner", "runner_pid", "claimed_at"):
        entry.pop(key, None)
    entry["last_action"] = None


def moved_by_person(entry):
    claimed = entry.get("claimed_at")
    return bool(claimed) and any(item["ts"] >= claimed and item["kind"] == "move" and item.get("by") == "you"
                                 for item in entry.get("history", []))


def finish(root, card, column, message, by="harness", **fields):
    number = card["number"] if isinstance(card, dict) else card

    def change(entry):
        if by == "harness" and moved_by_person(entry):
            release(entry)
            board.record(entry, "stage", f"result kept off the board, you moved the card: {message}")
            return
        release(entry)
        entry["column"] = column
        entry.update(fields)
        if column == "failed":
            entry["last_error"] = message
        board.record(entry, "move", f"-> {column}: {message}", by=by)

    updated = board.update(root, number, change)
    board.close_finished_epics(root)
    return updated


def pause(root):
    with board.file_lock(root / ".jtgp" / "worker-pause.lock"):
        state = read_state(root)
        step = min(state.get("backoff_step", 0), len(BACKOFF_MINUTES) - 1)
        write_state(root, paused_until=time.time() + BACKOFF_MINUTES[step] * 60, backoff_step=step + 1, pause_reason="usage limit")


def clear_backoff(root):
    if read_state(root).get("backoff_step"):
        write_state(root, backoff_step=0)


def held_back(root, knobs, manual=False):
    state = read_state(root)
    if state.get("paused") and not manual:
        return "paused by you (jtgp worker resume)"
    if state.get("paused_until", 0) > time.time():
        minutes = (state["paused_until"] - time.time()) / 60
        return f"usage limit: waiting {minutes:.0f} more min"
    if knobs["budget_24h_usd"] and spent_last_24h(root) >= knobs["budget_24h_usd"]:
        return f"24h budget reached (${spent_last_24h(root):.2f} of ${knobs['budget_24h_usd']:.2f})"
    return None


def pick(root, knobs, busy):
    cards = board.load_cards(root)
    ready = [card for card in cards if card["column"] == "ready" and not card.get("epic") and card["number"] not in busy]
    if ready:
        return ready[0]
    if knobs["plan"] and not any(card["column"] == "ready" for card in cards):
        candidates = [card for card in cards if card["column"] == "backlog" and not card.get("epic")
                      and not card.get("stages") and not card.get("last_error")]
        if candidates:
            return board.move(root, candidates[0]["number"], "ready", by="harness", reason="autopilot plan: Ready ran dry")
    return None


def worker_lock_path(root):
    return root / ".jtgp" / "worker.lock"


def lock(root):
    handle = board.hold(worker_lock_path(root))
    if handle is None:
        raise RuntimeError(f"another worker is running (pid {read_state(root).get('pid')}); stop it first")
    RUNNER["worker"] = handle
    return handle


def unlock(handle):
    board.os_unlock(handle)
    RUNNER["worker"] = None


def worker_alive(root):
    return RUNNER["worker"] is not None or board.is_held(worker_lock_path(root))


def recover(root, config, only_mine=False):
    knobs = defaults(config)
    for card in board.load_cards(root):
        if card["column"] != "running" or card.get("harn_task"):
            continue
        runner = card.get("runner")
        if only_mine:
            if runner != RUNNER_ID:
                continue
        elif runner and runner != RUNNER_ID and runner_alive(root, runner):
            continue
        finish(root, card["number"], "ready" if knobs["queue"] else "failed", "worker stopped while this card was running")


def interrupt(signum, frame):
    raise KeyboardInterrupt


def serve(root, config, once=False, log=print):
    knobs = defaults(config)
    lock_handle = lock(root)
    STOPPING.clear()
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, interrupt)
    threads = {}
    try:
        recover(root, config)
        write_state(root, pid=os.getpid(), started_at=time.time())
        while True:
            for number, thread in list(threads.items()):
                if not thread.is_alive():
                    threads.pop(number)
                    card = board.load_card(root, number)
                    log(f"#{number} {card['history'][-1]['text']}")
            reason = held_back(root, knobs)
            while not reason and len(threads) < knobs["max_parallel"]:
                card = pick(root, knobs, set(threads))
                if not card:
                    break
                log(f"#{card['number']} starting: {card['title']}")
                thread = threading.Thread(target=safe_advance, args=(root, config, card["number"], knobs), daemon=True)
                threads[card["number"]] = thread
                thread.start()
                reason = held_back(root, knobs)
            write_state(root, held_back=reason, running=sorted(threads))
            if once and not threads and (reason or not pick_preview(root, knobs)):
                break
            time.sleep(2 if threads else POLL_SECONDS)
    finally:
        stop_all()
        for thread in threads.values():
            thread.join(timeout=20)
        recover(root, config, only_mine=True)
        write_state(root, pid=None, running=[])
        unlock(lock_handle)


def pick_preview(root, knobs):
    cards = board.load_cards(root)
    if any(card["column"] == "ready" and not card.get("epic") for card in cards):
        return True
    return knobs["plan"] and any(card["column"] == "backlog" and not card.get("epic") and not card.get("stages")
                                 and not card.get("last_error") for card in cards)


def step(root, config, number, knobs):
    card = board.load_card(root, number)
    if card.get("epic"):
        raise RuntimeError("an epic never runs; step one of its cards")
    if card["column"] == "done":
        raise RuntimeError(f"card #{number} is done; move it to Backlog first to rework it")
    if card.get("harn_task") and card["column"] == "running":
        raise RuntimeError(f"card #{number} is running on the harn board")
    reason = held_back(root, knobs, manual=True)
    if reason:
        raise RuntimeError(f"not starting: {reason}")
    return safe_advance(root, config, number, knobs, single_stage=True)


def safe_advance(root, config, number, knobs, single_stage=False):
    try:
        return advance(root, config, number, knobs, single_stage)
    except Busy:
        if single_stage:
            raise
        return board.load_card(root, number)
    except Exception as error:
        return finish(root, number, "failed", f"worker error: {error}")
