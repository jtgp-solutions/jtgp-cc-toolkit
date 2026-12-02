import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
INDEX_CAP_BYTES = 32 * 1024
MAX_SYMBOLS_PER_FILE = 40
MAX_FILE_BYTES = 1024 * 1024
ERROR_LINES_CAP = 60
ERROR_BYTES_CAP = 4096
TAIL_LINES = 40
EXIT_CHECKS_FAILED = 1
EXIT_USAGE = 2
EXIT_BUDGET = 3

SYMBOL_PATTERNS = {
    ".java": [r"^\s*(?:public|protected|private|abstract|final|static|sealed|\s)*\s*(?:class|interface|enum|record|@interface)\s+(\w+)",
              r"^\s*(?:public|protected)\s+(?:static\s+)?(?:final\s+)?(?:<[^>]+>\s+)?[\w<>\[\],.? ]+\s+(\w+)\s*\("],
    ".kt": [r"^\s*(?:data\s+|sealed\s+|abstract\s+|open\s+|enum\s+)*(?:class|interface|object)\s+(\w+)",
            r"^\s*(?:override\s+|suspend\s+|private\s+|internal\s+)*fun\s+(?:<[^>]+>\s+)?(?:\w+\.)?(\w+)\s*\("],
    ".ts": [r"^\s*export\s+(?:default\s+)?(?:async\s+)?(?:function|class|interface|type|enum|const|let)\s+(\w+)"],
    ".tsx": [r"^\s*export\s+(?:default\s+)?(?:async\s+)?(?:function|class|interface|type|enum|const|let)\s+(\w+)"],
    ".js": [r"^\s*export\s+(?:default\s+)?(?:async\s+)?(?:function|class|const|let)\s+(\w+)",
            r"^\s*(?:async\s+)?function\s+(\w+)\s*\(", r"^\s*module\.exports\.(\w+)\s*="],
    ".jsx": [r"^\s*export\s+(?:default\s+)?(?:async\s+)?(?:function|class|const|let)\s+(\w+)"],
    ".mjs": [r"^\s*export\s+(?:default\s+)?(?:async\s+)?(?:function|class|const|let)\s+(\w+)"],
    ".py": [r"^(?:async\s+)?def\s+(\w+)", r"^class\s+(\w+)", r"^    (?:async\s+)?def\s+([a-zA-Z]\w*)"],
    ".go": [r"^func\s+(?:\([^)]*\)\s+)?(\w+)", r"^type\s+(\w+)"],
    ".rs": [r"^\s*pub(?:\([^)]*\))?\s+(?:async\s+)?(?:fn|struct|enum|trait|type|mod)\s+(\w+)", r"^\s*impl(?:<[^>]+>)?\s+(?:\w+\s+for\s+)?(\w+)"],
    ".cs": [r"^\s*(?:public|internal|protected)\s+(?:static\s+|sealed\s+|abstract\s+|partial\s+)*(?:class|interface|record|enum|struct)\s+(\w+)",
            r"^\s*public\s+(?:static\s+|async\s+|virtual\s+|override\s+)*[\w<>\[\],? ]+\s+(\w+)\s*\("],
    ".sql": [r"(?i)^\s*create\s+(?:or\s+replace\s+)?(?:table|view|function|procedure|index|type)\s+(?:if\s+not\s+exists\s+)?([\w.\"]+)"],
}

TEST_PATH = re.compile(r"(^|/)(test|tests|__tests__|spec)(/|$)|(Test|Tests|IT|Spec)\.\w+$|\.(test|spec)\.\w+$|_test\.\w+$")

ERROR_LINE = re.compile(
    r"(?i)(\berror\b|\bfail(ed|ure|ing)?\b|exception|panicked|assert|expected|\bcannot\b|not found|undefined|"
    r"BUILD FAILURE|Tests run:.*Failures: [1-9]|✗|✖|^\s+at\s+[\w.$]+\(|^\s*-->\s|^\S+:\d+(:\d+)?)"
)


TRANSIENT_LINE = re.compile(
    r"(?i)(ECONNRESET|ETIMEDOUT|EAI_AGAIN|ENOTFOUND|connection (reset|refused|timed out)|could not resolve host|"
    r"temporary failure in name resolution|network is unreachable|(status|http|code)[ :=/]*(429|502|503|504)\b|too many requests|rate limit|"
    r"could not transfer artifact|failed to download|socket hang up|TLS handshake timeout|lock file .* exists|"
    r"another git process seems to be running|text file busy)"
)


TEST_FAILURE = re.compile(
    r"(?i)(Tests run:.*(Failures|Errors): [1-9]|AssertionError|AssertionFailedError|expected:?\s*<|\bFAILED\b|"
    r"\d+ (failed|failing)\b|✗|✖|BUILD FAILURE.*compil|cannot find symbol|error\[E\d+\]|error TS\d+)"
)


def classify_failure(code, output, errors):
    if code == 124:
        return "timeout"
    if TEST_FAILURE.search(output):
        return "real"
    if TRANSIENT_LINE.search(errors):
        return "transient"
    return "real"


def read_config(root):
    path = root / ".jtgp" / "config.json"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def find_root(start):
    current = Path(start).resolve()
    for candidate in [current, *current.parents]:
        if (candidate / ".jtgp" / "config.json").exists():
            return candidate
    return current


def git(args, cwd):
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"git {' '.join(args)} failed")
    return result.stdout


def excluded(rel, config):
    prefixes = [".jtgp/", ".git/", (config.get("worktrees_root") or ".worktrees").strip("/") + "/"]
    return any(rel.startswith(prefix) for prefix in prefixes)


def null_split(text):
    return [item for item in text.split("\0") if item]


def tracked_files(repo):
    blobs = {}
    for record in null_split(git(["ls-files", "-s", "-z"], repo)):
        meta, _, path = record.partition("\t")
        parts = meta.split()
        if len(parts) >= 2:
            blobs[path] = parts[1]
    for path in null_split(git(["ls-files", "-m", "-z"], repo)):
        blobs[path] = None
    for path in null_split(git(["ls-files", "--others", "--exclude-standard", "-z"], repo)):
        blobs.setdefault(path, None)
    return blobs


def file_hash(path):
    digest = hashlib.sha1()
    with path.open("rb") as handle:
        digest.update(handle.read())
    return digest.hexdigest()


def extract_symbols(path, text):
    patterns = SYMBOL_PATTERNS.get(path.suffix.lower())
    if not patterns:
        return []
    compiled = [re.compile(pattern) for pattern in patterns]
    found = []
    seen = set()
    for line in text.splitlines():
        for regex in compiled:
            match = regex.match(line)
            if match:
                name = match.group(1).strip('"')
                if name not in seen and name not in {"if", "for", "while", "switch", "return", "new", "catch"}:
                    seen.add(name)
                    found.append(name)
                break
    return found


def build_index(repo, out_dir, config):
    out_dir.mkdir(parents=True, exist_ok=True)
    index_path = out_dir / "index.json"
    previous = {}
    if index_path.exists():
        with index_path.open(encoding="utf-8") as handle:
            previous = json.load(handle).get("files", {})
    entries = {}
    reused = 0
    for rel, blob in sorted(tracked_files(repo).items()):
        path = repo / rel
        if excluded(rel, config) or not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
            continue
        key = blob or file_hash(path)
        cached = previous.get(rel)
        if cached and cached.get("hash") == key:
            entries[rel] = cached
            reused += 1
            continue
        raw = path.read_bytes()
        if b"\0" in raw[:8192]:
            continue
        text = raw.decode("utf-8", errors="replace")
        entries[rel] = {
            "hash": key,
            "size": len(raw),
            "lines": text.count("\n") + (0 if text.endswith("\n") or not text else 1),
            "symbols": extract_symbols(path, text),
        }
    with index_path.open("w", encoding="utf-8") as handle:
        json.dump({"generated_at": int(time.time()), "files": entries}, handle, indent=1)
    markdown = render_map(entries)
    (out_dir / "index.md").write_text(markdown, encoding="utf-8")
    return {"files": len(entries), "reused": reused, "map_bytes": len(markdown.encode("utf-8"))}


def render_map(entries):
    header = "# Repository map\n\nOne line per file: path (lines) symbols. Read this before exploring with ls, find or grep.\n\n"
    production = []
    tests = []
    for rel, entry in entries.items():
        symbols = entry["symbols"][:MAX_SYMBOLS_PER_FILE]
        line = f"- {rel} ({entry['lines']})"
        if symbols:
            line += ": " + ", ".join(symbols)
        (tests if TEST_PATH.search(rel) else production).append(line)
    body = []
    size = len(header.encode("utf-8"))
    omitted = 0
    for line in production + ["", "## Tests", ""] + tests:
        cost = len(line.encode("utf-8")) + 1
        if size + cost > INDEX_CAP_BYTES - 128:
            omitted += 1
            continue
        body.append(line)
        size += cost
    if omitted:
        body.append(f"\n_{omitted} lines omitted to keep the map under {INDEX_CAP_BYTES // 1024} KiB._")
    return header + "\n".join(body) + "\n"


def shell_command(command):
    if os.name != "nt":
        return ["sh", "-c", command]
    git_path = shutil.which("git")
    if git_path:
        git_dir = Path(git_path).resolve().parent
        for candidate in (git_dir.parent / "bin" / "bash.exe", git_dir.parent.parent / "bin" / "bash.exe", git_dir / "bash.exe"):
            if candidate.exists():
                return [str(candidate), "-c", command]
    raise RuntimeError("Git Bash not found: install Git for Windows so checks run with bash, not cmd.exe")


CREATE_SUSPENDED = 0x00000004


class WindowsJob:
    def __init__(self):
        import ctypes
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.ntdll = ctypes.WinDLL("ntdll")
        self.kernel32.CreateJobObjectW.restype = ctypes.c_void_p
        self.kernel32.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.kernel32.TerminateJobObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        self.kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        self.ntdll.NtResumeProcess.argtypes = [ctypes.c_void_p]
        self.handle = self.kernel32.CreateJobObjectW(None, None)

    def adopt(self, process):
        process_handle = int(process._handle)
        self.kernel32.AssignProcessToJobObject(self.handle, process_handle)
        self.ntdll.NtResumeProcess(process_handle)

    def kill(self):
        self.kernel32.TerminateJobObject(self.handle, 124)

    def close(self):
        self.kernel32.CloseHandle(self.handle)


def kill_tree(process, job):
    if job:
        job.kill()
        return
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def run_command(command, cwd, timeout_seconds):
    started = time.time()
    job = WindowsJob() if os.name == "nt" else None
    options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | CREATE_SUSPENDED} if job else {"start_new_session": True}
    process = subprocess.Popen(shell_command(command), cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               stdin=subprocess.DEVNULL, **options)
    if job:
        job.adopt(process)
    try:
        raw, _ = process.communicate(timeout=timeout_seconds or None)
        code = process.returncode
        suffix = ""
    except subprocess.TimeoutExpired:
        kill_tree(process, job)
        try:
            raw, _ = process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            raw = b""
        code = 124
        suffix = f"\nTIMEOUT after {timeout_seconds}s"
    finally:
        if job:
            job.close()
    output = (raw or b"").decode("utf-8", errors="replace") + suffix
    return code, output, round(time.time() - started, 1)


def compress_errors(output):
    lines = output.splitlines()
    picked = []
    seen = set()
    for number, line in enumerate(lines):
        if ERROR_LINE.search(line):
            for neighbour in lines[max(0, number - 1): number + 2]:
                normalized = neighbour.strip()
                if normalized and normalized not in seen:
                    seen.add(normalized)
                    picked.append(neighbour.rstrip())
        if len(picked) >= ERROR_LINES_CAP:
            break
    if not picked:
        picked = [line.rstrip() for line in lines[-TAIL_LINES:] if line.strip()]
    text = "\n".join(picked)
    encoded = text.encode("utf-8")
    if len(encoded) > ERROR_BYTES_CAP:
        text = encoded[:ERROR_BYTES_CAP].decode("utf-8", errors="ignore") + "\n[truncated]"
    return text


def issue_dir(root, config, issue):
    return root / (config.get("specs_root") or "specs") / issue


def append_event(root, config, issue, event):
    directory = issue_dir(root, config, issue)
    directory.mkdir(parents=True, exist_ok=True)
    event = {"ts": int(time.time() * 1000), **event}
    with (directory / "runs.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")
    return event


def read_events(root, config, issue):
    path = issue_dir(root, config, issue) / "runs.jsonl"
    if not path.exists():
        return []
    events = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return events


def next_attempt(events, phase):
    attempt = 0
    for event in events:
        if event.get("event") != "checks" or event.get("phase") != phase:
            continue
        if event.get("passed"):
            attempt = 0
        elif event.get("kind") != "transient":
            attempt = event.get("attempt") or attempt + 1
    return attempt + 1


def cmd_checks(args):
    root = find_root(args.cwd)
    config = read_config(root)
    workdir = Path(args.workdir).resolve() if args.workdir else root
    checks = config.get("checks") or []
    fixes = config.get("fixes") or []
    timeout_seconds = float(config.get("check_timeout_minutes") or 15) * 60
    max_attempts = int(config.get("max_attempts") or 3)
    if not checks:
        print(json.dumps({"passed": None, "reason": "no checks configured in .jtgp/config.json (run /jtgp:setup --update)"}))
        return EXIT_USAGE
    for fix in fixes:
        run_command(fix, workdir, timeout_seconds)
    results = []
    failed = None
    for check in checks:
        code, output, seconds = run_command(check, workdir, timeout_seconds)
        entry = {"check": check, "exit": code, "seconds": seconds}
        if code != 0:
            entry["errors"] = compress_errors(output)
            entry["kind"] = classify_failure(code, output, entry["errors"])
            failed = entry
            results.append(entry)
            break
        results.append(entry)
    attempt = args.attempt or next_attempt(read_events(root, config, args.issue) if args.issue else [], args.phase)
    summary = {
        "passed": failed is None,
        "attempt": attempt,
        "max_attempts": max_attempts,
        "phase": args.phase,
        "checks": results,
    }
    if failed:
        summary["failed_check"] = failed["check"]
        summary["errors"] = failed["errors"]
        summary["kind"] = failed["kind"]
        summary["exhausted"] = failed["kind"] in ("real", "timeout") and attempt >= max_attempts
    if args.issue:
        append_event(root, config, args.issue, {"event": "checks", **summary})
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0 if failed is None else EXIT_CHECKS_FAILED


def cmd_index(args):
    root = find_root(args.cwd)
    repo = Path(args.repo).resolve() if args.repo else root
    if args.out:
        out_dir = Path(args.out).resolve()
    elif repo == root:
        out_dir = root / ".jtgp"
    else:
        out_dir = root / ".jtgp" / "maps" / repo.name
    stats = build_index(repo, out_dir, read_config(root))
    print(json.dumps({"map": str(out_dir / "index.md"), **stats}))
    return 0


def load_pricing():
    with (PLUGIN_ROOT / "reference" / "pricing.json").open(encoding="utf-8") as handle:
        return json.load(handle)


def price_for(model, pricing):
    for entry in pricing["models"]:
        if model and model.startswith(entry["prefix"]):
            return entry
    return pricing["fallback"]


def native_path(raw):
    match = re.match(r"^/([a-zA-Z])/(.*)$", raw or "")
    if os.name == "nt" and match:
        return f"{match.group(1).upper()}:/{match.group(2)}"
    return raw


def transcript_files(transcript):
    main = Path(native_path(transcript))
    files = [main] if main.exists() else []
    subagents = main.with_suffix("") / "subagents"
    if subagents.is_dir():
        files.extend(sorted(subagents.glob("*.jsonl")))
    return files


def snapshot_offsets(transcript):
    return {str(path): path.stat().st_size for path in transcript_files(transcript)}


def usage_since(offsets, transcript, pricing):
    totals = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "cost_usd": 0.0, "by_model": {}}
    latest = {}
    for path in transcript_files(transcript):
        start = offsets.get(str(path), 0)
        with path.open("rb") as handle:
            handle.seek(start)
            chunk = handle.read().decode("utf-8", errors="replace")
        for line in chunk.splitlines():
            if '"usage"' not in line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            message = record.get("message") or {}
            usage = message.get("usage")
            message_id = message.get("id")
            if not usage or not message_id:
                continue
            kept = latest.get(message_id)
            if kept is None or usage.get("output_tokens", 0) >= kept[1].get("output_tokens", 0):
                latest[message_id] = (message.get("model") or "unknown", usage)
    for model, usage in latest.values():
        rate = price_for(model, pricing)
        creation = usage.get("cache_creation") or {}
        write_1h = creation.get("ephemeral_1h_input_tokens", 0)
        write_5m = creation.get("ephemeral_5m_input_tokens", usage.get("cache_creation_input_tokens", 0) - write_1h)
        tokens_in = usage.get("input_tokens", 0)
        tokens_out = usage.get("output_tokens", 0)
        cache_read = usage.get("cache_read_input_tokens", 0)
        cost = (tokens_in * rate["input"]
                + tokens_out * rate["output"]
                + cache_read * rate["input"] * pricing["cache_read_multiplier"]
                + write_5m * rate["input"] * pricing["cache_write_5m_multiplier"]
                + write_1h * rate["input"] * pricing["cache_write_1h_multiplier"]) / 1_000_000
        totals["input"] += tokens_in
        totals["output"] += tokens_out
        totals["cache_read"] += cache_read
        totals["cache_write"] += write_5m + write_1h
        totals["cost_usd"] += cost
        per_model = totals["by_model"].setdefault(model, {"messages": 0, "cost_usd": 0.0})
        per_model["messages"] += 1
        per_model["cost_usd"] += cost
    totals["cost_usd"] = round(totals["cost_usd"], 4)
    for per_model in totals["by_model"].values():
        per_model["cost_usd"] = round(per_model["cost_usd"], 4)
    return totals


def current_transcript(root):
    sessions = root / ".jtgp" / "sessions"
    candidates = []
    for pointer in sessions.glob("*.json") if sessions.is_dir() else []:
        try:
            with pointer.open(encoding="utf-8") as handle:
                transcript = Path(native_path(json.load(handle).get("transcript_path") or ""))
        except (OSError, json.JSONDecodeError):
            continue
        if transcript.is_file():
            candidates.append((transcript.stat().st_mtime, str(transcript)))
    return max(candidates)[1] if candidates else None


def open_run(events):
    for event in reversed(events):
        if event.get("event") == "run_end":
            return None
        if event.get("event") == "run_start":
            return event
    return None


def issue_spend(events):
    return round(sum(event.get("usage", {}).get("cost_usd", 0.0) for event in events if event.get("event") == "run_end"), 4)


def short(text, limit=80):
    first = (text or "").splitlines()[0] if text else ""
    return first if len(first) <= limit else first[: limit - 3] + "..."


def cmd_run(args):
    root = find_root(args.cwd)
    config = read_config(root)
    events = read_events(root, config, args.issue)
    cap = float(config.get("max_cost_usd") or 0)
    if args.action == "start":
        stale = open_run(events)
        if stale:
            stale_usage = usage_since(stale.get("offsets", {}), stale["transcript"], load_pricing()) if stale.get("transcript") else {}
            append_event(root, config, args.issue, {"event": "run_end", "phase": stale.get("phase"), "status": "abandoned", "usage": stale_usage})
            events = read_events(root, config, args.issue)
        transcript = current_transcript(root)
        event = append_event(root, config, args.issue, {
            "event": "run_start",
            "phase": args.phase,
            "transcript": transcript,
            "offsets": snapshot_offsets(transcript) if transcript else {},
        })
        spent = issue_spend(events)
        print(json.dumps({"run_start": event["ts"], "issue_spent_usd": spent, "max_cost_usd": cap,
                          "cost_tracking": bool(transcript)}))
        return EXIT_BUDGET if cap and spent >= cap else 0
    run = open_run(events)
    if args.action in ("cost", "end"):
        if not run:
            print(json.dumps({"error": "no open run; call `jtgp run start` first"}))
            return EXIT_USAGE
        usage = usage_since(run.get("offsets", {}), run["transcript"], load_pricing()) if run.get("transcript") else {}
        spent = round(issue_spend(events) + usage.get("cost_usd", 0.0), 4)
        over = bool(cap) and spent >= cap
        if args.action == "end":
            append_event(root, config, args.issue, {"event": "run_end", "phase": run.get("phase"),
                                                    "status": args.status or "done", "usage": usage})
        print(json.dumps({"run_usage": usage, "issue_spent_usd": spent, "max_cost_usd": cap, "over_budget": over}, indent=1))
        return EXIT_BUDGET if over and args.action == "cost" else 0
    rows = []
    for event in events:
        if event.get("event") == "checks":
            rows.append(f"checks  phase={event.get('phase')} attempt={event.get('attempt')} passed={event.get('passed')} kind={event.get('kind', '-')}"
                        + (f" failed={short(event.get('failed_check'))}" if not event.get("passed") else ""))
        elif event.get("event") == "run_end":
            usage = event.get("usage") or {}
            rows.append(f"run     phase={event.get('phase')} status={event.get('status')} "
                        f"in={usage.get('input', 0)} out={usage.get('output', 0)} cache_read={usage.get('cache_read', 0)} "
                        f"cost=${usage.get('cost_usd', 0)}")
    attempts = sum(1 for event in events if event.get("event") == "checks" and event.get("kind") != "transient")
    rows.append(f"total   check_runs={attempts} spent=${issue_spend(events)} cap=${cap or 'none'}")
    print("\n".join(rows))
    return 0


def cmd_session(args):
    payload = json.loads(sys.stdin.read() or "{}")
    root = find_root(payload.get("cwd") or args.cwd)
    if not (root / ".jtgp").is_dir() or not payload.get("transcript_path") or not payload.get("session_id"):
        return 0
    target = root / ".jtgp" / "sessions"
    target.mkdir(exist_ok=True)
    safe_id = re.sub(r"[^\w-]", "_", payload["session_id"])
    with (target / f"{safe_id}.json").open("w", encoding="utf-8") as handle:
        json.dump({"session_id": payload.get("session_id"), "transcript_path": payload["transcript_path"],
                   "updated_at": int(time.time())}, handle)
    return 0


def parser():
    main = argparse.ArgumentParser(prog="jtgp")
    main.add_argument("--cwd", default=os.getcwd())
    commands = main.add_subparsers(dest="command", required=True)

    index = commands.add_parser("index")
    index.add_argument("--repo")
    index.add_argument("--out")
    index.set_defaults(handler=cmd_index)

    checks = commands.add_parser("checks")
    checks.add_argument("--issue")
    checks.add_argument("--phase")
    checks.add_argument("--attempt", type=int)
    checks.add_argument("--workdir")
    checks.set_defaults(handler=cmd_checks)

    run = commands.add_parser("run")
    run.add_argument("action", choices=["start", "cost", "end", "summary"])
    run.add_argument("--issue", required=True)
    run.add_argument("--phase")
    run.add_argument("--status")
    run.set_defaults(handler=cmd_run)

    session = commands.add_parser("session")
    session.set_defaults(handler=cmd_session)
    return main


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parser().parse_args()
    try:
        return args.handler(args)
    except RuntimeError as error:
        print(json.dumps({"error": str(error)}))
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
