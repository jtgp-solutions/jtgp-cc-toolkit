import json
import shutil
import subprocess
import time
from pathlib import Path

import board
import jtgp as core
import worker


def load_suite(path):
    suite_path = Path(path).resolve()
    with suite_path.open(encoding="utf-8") as handle:
        suite = json.load(handle)
    names = [case["name"] for case in suite.get("cases", [])]
    if len(names) != len(set(names)):
        raise RuntimeError("case names must be unique")
    return suite_path, suite


def git(args, cwd):
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout.strip()


def prepare(suite_path, suite, case, work):
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    if case.get("fixture"):
        source = (suite_path.parent / case["fixture"]).resolve()
        shutil.copytree(source, work, ignore=shutil.ignore_patterns(".jtgp", "node_modules", "target", ".git"))
        git(["init", "-q"], work)
        git(["-c", "user.name=jtgp-eval", "-c", "user.email=eval@jtgp.local", "add", "-A"], work)
        git(["-c", "user.name=jtgp-eval", "-c", "user.email=eval@jtgp.local", "commit", "-q", "-m", "fixture"], work)
    else:
        source = (suite_path.parent / case["repo"]).resolve() if not Path(case["repo"]).is_absolute() else Path(case["repo"])
        git(["clone", "-q", "--no-hardlinks", str(source), str(work)], suite_path.parent)
        if case.get("base"):
            git(["checkout", "-q", case["base"]], work)
    git(["config", "user.name", "jtgp-eval"], work)
    git(["config", "user.email", "eval@jtgp.local"], work)
    config = {**(suite.get("config") or {}), **(case.get("config") or {})}
    if case.get("checks"):
        config["checks"] = case["checks"]
    config.setdefault("specs_root", "specs")
    config.setdefault("worktrees_root", ".worktrees")
    config.setdefault("issue_tracker", "manual")
    config["autopilot"] = {**(config.get("autopilot") or {}), "land": "review", "queue": False, "plan": False}
    (work / ".jtgp").mkdir(exist_ok=True)
    (work / ".jtgp" / "config.json").write_text(json.dumps(config, indent=1), encoding="utf-8")
    exclude = work / ".git" / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    with exclude.open("a", encoding="utf-8") as handle:
        handle.write("\n.jtgp/\n.worktrees/\n")
    return config


def final_checks(work, config, issue):
    worktree = worker.context_field(work, config, issue, "worktree")
    where = Path(worktree) if worktree and Path(worktree).is_absolute() else work / (worktree or ".")
    if not where.exists():
        where = work
    timeout_seconds = float(config.get("check_timeout_minutes") or 15) * 60
    for check in config.get("checks") or []:
        code, output, _ = core.run_command(check, where, timeout_seconds)
        if code != 0:
            return False, check, core.compress_errors(output)
    return True, None, None


def run_case(suite_path, suite, case, out_root, plugin_dir, keep, log):
    work = out_root / "work" / f"{time.strftime('%Y%m%d-%H%M%S')}-{case['name']}"
    started = time.time()
    config = prepare(suite_path, suite, case, work)
    knobs = worker.defaults(config)
    if plugin_dir:
        knobs["plugin_dir"] = str(Path(plugin_dir).resolve())
    if case.get("stop_after"):
        knobs["stop_after"] = case["stop_after"]
    card = board.create(work, config, case.get("title") or case["name"], case["task"], issue=f"EVAL-{case['name']}", column="ready")
    log(f"[{case['name']}] running in {work}")
    card = worker.safe_advance(work, config, card["number"], knobs)
    issue = board.issue_id(config, card)
    passed, failed_check, errors = final_checks(work, config, issue) if card["column"] == "review" else (False, None, card.get("last_error"))
    events = core.read_events(work, config, issue)
    attempts = sum(1 for event in events if event.get("event") == "checks" and event.get("kind") != "transient" and event.get("phase") != "verify")
    usage = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    for event in events:
        if event.get("event") == "stage":
            data = event.get("usage") or {}
            usage["input"] += data.get("input_tokens", 0)
            usage["output"] += data.get("output_tokens", 0)
            usage["cache_read"] += data.get("cache_read_input_tokens", 0)
            usage["cache_write"] += data.get("cache_creation_input_tokens", 0)
    result = {
        "case": case["name"],
        "passed": bool(passed),
        "column": card["column"],
        "stages": [stage["stage"] for stage in card.get("stages", [])],
        "check_attempts": attempts,
        "cost_usd": round(card.get("cost_usd", 0.0), 4),
        "seconds": round(time.time() - started, 1),
        "tokens": usage,
        "failed_check": failed_check,
        "error": board.short(errors or "", 400) or None,
        "plugin_dir": knobs.get("plugin_dir"),
        "work": str(work) if keep else None,
    }
    if not keep:
        shutil.rmtree(work, ignore_errors=True)
    return result


def run_suite(root, suite_file, only, plugin_dir, keep, log=print):
    suite_path, suite = load_suite(suite_file)
    cases = [case for case in suite.get("cases", []) if not only or case["name"] in only]
    missing = set(only or []) - {case["name"] for case in cases}
    if missing:
        raise RuntimeError(f"unknown case(s): {', '.join(sorted(missing))}")
    out_root = root / ".jtgp" / "evals"
    out_root.mkdir(parents=True, exist_ok=True)
    output = out_root / f"{int(time.time() * 1000)}.jsonl"
    results = []
    for case in cases:
        result = run_case(suite_path, suite, case, out_root, plugin_dir, keep, log)
        results.append(result)
        with output.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(result, ensure_ascii=False) + "\n")
        log(f"[{case['name']}] {'PASS' if result['passed'] else 'FAIL'} attempts={result['check_attempts']} "
            f"cost=${result['cost_usd']:.2f} time={result['seconds']:.0f}s stages={','.join(result['stages'])}")
    return output, results


def read_results(path):
    with Path(path).open(encoding="utf-8") as handle:
        return {row["case"]: row for row in (json.loads(line) for line in handle if line.strip())}


def compare(baseline, candidate):
    before = read_results(baseline)
    after = read_results(candidate)
    lines = [f"{'case':<28} {'pass':>9} {'attempts':>10} {'cost $':>16} {'seconds':>14}"]
    totals = {"before": 0.0, "after": 0.0}
    for name in sorted(set(before) | set(after)):
        old, new = before.get(name), after.get(name)
        if not old or not new:
            lines.append(f"{name:<28} only in {'candidate' if new else 'baseline'}")
            continue
        totals["before"] += old["cost_usd"]
        totals["after"] += new["cost_usd"]
        lines.append(
            f"{name:<28} {('Y' if old['passed'] else 'N') + '->' + ('Y' if new['passed'] else 'N'):>9} "
            f"{old['check_attempts']:>4}->{new['check_attempts']:<4} "
            f"{old['cost_usd']:>7.2f}->{new['cost_usd']:<7.2f} {old['seconds']:>6.0f}->{new['seconds']:<6.0f}"
        )
    regressions = [name for name in set(before) & set(after) if before[name]["passed"] and not after[name]["passed"]]
    lines.append(f"\ntotal cost ${totals['before']:.2f} -> ${totals['after']:.2f}; regressions: {', '.join(sorted(regressions)) or 'none'}")
    return "\n".join(lines), regressions
