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
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9

if os.name == "nt":
    import ctypes as _ctypes

    class _BasicLimits(_ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", _ctypes.c_int64), ("PerJobUserTimeLimit", _ctypes.c_int64),
                    ("LimitFlags", _ctypes.c_uint32), ("MinimumWorkingSetSize", _ctypes.c_size_t),
                    ("MaximumWorkingSetSize", _ctypes.c_size_t), ("ActiveProcessLimit", _ctypes.c_uint32),
                    ("Affinity", _ctypes.c_size_t), ("PriorityClass", _ctypes.c_uint32), ("SchedulingClass", _ctypes.c_uint32)]

    class JobLimits(_ctypes.Structure):
        _fields_ = [("basic", _BasicLimits), ("io", _ctypes.c_uint64 * 6), ("ProcessMemoryLimit", _ctypes.c_size_t),
                    ("JobMemoryLimit", _ctypes.c_size_t), ("PeakProcessMemoryUsed", _ctypes.c_size_t),
                    ("PeakJobMemoryUsed", _ctypes.c_size_t)]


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
        self.kernel32.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
        self.process = None
        self.assigned = False
        self.handle = self.kernel32.CreateJobObjectW(None, None)
        if not self.handle:
            raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")
        limits = JobLimits()
        limits.basic.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self.kernel32.SetInformationJobObject(self.handle, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                                                     ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.get_last_error()
            self.close()
            raise OSError(error, "SetInformationJobObject failed")

    def adopt(self, process):
        self.process = process
        process_handle = int(process._handle)
        self.assigned = bool(self.kernel32.AssignProcessToJobObject(self.handle, process_handle))
        self.ntdll.NtResumeProcess(process_handle)

    def kill(self):
        if self.handle and self.assigned and self.kernel32.TerminateJobObject(self.handle, 124):
            return
        if self.process is not None:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.process.pid)], capture_output=True)

    def close(self):
        if self.handle:
            self.kernel32.CloseHandle(self.handle)
            self.handle = None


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
    specs = root / (config.get("specs_root") or "specs")
    exact = specs / issue
    if (exact / "CONTEXT.md").exists() or not specs.is_dir():
        return exact
    suffixed = sorted(path for path in specs.glob(f"{issue}-*") if path.is_dir())
    with_context = [path for path in suffixed if (path / "CONTEXT.md").exists()]
    if with_context:
        return with_context[0]
    if suffixed and not exact.exists():
        return suffixed[0]
    return exact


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
    return usage_totals(latest.values(), pricing)


def cost_of(model, usage, pricing):
    rate = price_for(model, pricing)
    creation = usage.get("cache_creation") or {}
    write_1h = creation.get("ephemeral_1h_input_tokens", 0)
    write_5m = creation.get("ephemeral_5m_input_tokens", usage.get("cache_creation_input_tokens", 0) - write_1h)
    cost = (usage.get("input_tokens", 0) * rate["input"]
            + usage.get("output_tokens", 0) * rate["output"]
            + usage.get("cache_read_input_tokens", 0) * rate["input"] * pricing["cache_read_multiplier"]
            + write_5m * rate["input"] * pricing["cache_write_5m_multiplier"]
            + write_1h * rate["input"] * pricing["cache_write_1h_multiplier"]) / 1_000_000
    return cost, write_5m + write_1h


def usage_totals(messages, pricing):
    totals = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "cost_usd": 0.0, "by_model": {}}
    for model, usage in messages:
        cost, cache_write = cost_of(model, usage, pricing)
        totals["input"] += usage.get("input_tokens", 0)
        totals["output"] += usage.get("output_tokens", 0)
        totals["cache_read"] += usage.get("cache_read_input_tokens", 0)
        totals["cache_write"] += cache_write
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
    own_id = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if own_id:
        own = sessions / f"{re.sub(r'[^0-9A-Za-z_-]', '_', own_id)}.json"
        if own.is_file():
            with own.open(encoding="utf-8") as handle:
                transcript = native_path(json.load(handle).get("transcript_path") or "")
            if transcript and Path(transcript).is_file():
                return transcript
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


def headless():
    return os.environ.get("JTGP_HEADLESS") == "1"


def issue_spend(events):
    interactive = sum((event.get("usage") or {}).get("cost_usd", 0.0) for event in events
                      if event.get("event") == "run_end" and not event.get("headless"))
    headless = sum(event.get("cost_usd", 0.0) for event in events if event.get("event") == "stage")
    return round(interactive + headless, 4)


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
            append_event(root, config, args.issue, {"event": "run_end", "phase": stale.get("phase"), "status": "abandoned", "usage": stale_usage,
                                                    "headless": headless()})
            events = read_events(root, config, args.issue)
        transcript = current_transcript(root)
        event = append_event(root, config, args.issue, {
            "event": "run_start",
            "phase": args.phase,
            "transcript": transcript,
            "offsets": snapshot_offsets(transcript) if transcript else {},
            "headless": headless(),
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
                                                    "status": args.status or "done", "usage": usage, "headless": headless()})
        print(json.dumps({"run_usage": usage, "issue_spent_usd": spent, "max_cost_usd": cap, "over_budget": over}, indent=1))
        return EXIT_BUDGET if over and args.action == "cost" else 0
    rows = []
    for event in events:
        if event.get("event") == "checks":
            rows.append(f"checks  phase={event.get('phase')} attempt={event.get('attempt')} passed={event.get('passed')} kind={event.get('kind', '-')}"
                        + (f" failed={short(event.get('failed_check'))}" if not event.get("passed") else ""))
        elif event.get("event") == "stage":
            rows.append(f"stage   {event.get('stage')} {event.get('outcome')} {event.get('seconds')}s cost=${event.get('cost_usd', 0)}")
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


def workspace(args):
    root = find_root(args.cwd)
    if not (root / ".jtgp" / "config.json").exists():
        raise RuntimeError("no .jtgp/config.json here or above: run /jtgp:setup first")
    return root, read_config(root)


def cmd_board(args):
    import board
    import worker
    root, config = workspace(args)
    print(board.render(root, config))
    reason = worker.held_back(root, worker.defaults(config))
    state = worker.read_state(root)
    alive = worker.worker_alive(root)
    status = f"running (pid {state['pid']})" if alive else "stopped"
    print(f"\nworker: {status}" + (f" | held back: {reason}" if reason else ""))
    return 0


def cmd_card(args):
    import board
    root, config = workspace(args)
    if args.action == "add":
        card = board.create(root, config, args.title, args.details, args.priority, args.issue, args.parent, args.epic,
                            "ready" if args.ready else None)
        print(f"{board.card_key(config, card)} created in {card['column']}")
    elif args.action == "move":
        card = board.move(root, args.number, args.column)
        print(f"{board.card_key(config, card)} -> {card['column']}")
    elif args.action == "note":
        card, route = board.note(root, args.number, args.text)
        print(f"{board.card_key(config, card)}: {route}; now in {card['column']}")
    elif args.action == "show":
        print(board.describe(root, config, args.number))
    else:
        print(board.tail_log(root, args.number))
    return 0


def cmd_worker(args):
    import board
    import worker
    root, config = workspace(args)
    knobs = worker.defaults(config)
    if args.action == "pause":
        worker.write_state(root, paused=True)
        print("paused: running cards finish, nothing new starts")
        return 0
    if args.action == "resume":
        worker.write_state(root, paused=False, paused_until=0, backoff_step=0)
        print("resumed")
        return 0
    if args.action == "status":
        state = worker.read_state(root)
        print(json.dumps({
            "pid": state.get("pid"),
            "alive": worker.worker_alive(root),
            "running": state.get("running"),
            "held_back": worker.held_back(root, knobs),
            "spent_24h_usd": worker.spent_last_24h(root),
            "budget_24h_usd": knobs["budget_24h_usd"],
            "autopilot": {key: knobs[key] for key in ("queue", "plan", "land", "max_parallel")},
        }, indent=1))
        return 0
    if args.action == "step":
        if not args.number:
            raise RuntimeError("worker step needs a card number")
        card = worker.step(root, config, args.number, knobs)
        print(f"{board.card_key(config, card)} {card['history'][-1]['text']}")
        return 0 if card["column"] != "failed" else 1
    worker.serve(root, config, once=args.once, log=lambda text: print(time.strftime("%H:%M:%S"), text, flush=True))
    return 0


def cmd_eval(args):
    import evals
    toplevel = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=args.cwd, capture_output=True, text=True)
    root = Path(toplevel.stdout.strip()) if toplevel.returncode == 0 else Path(args.cwd).resolve()
    if args.compare:
        report, regressions = evals.compare(*args.compare)
        print(report)
        return 1 if regressions else 0
    suite = args.suite or str(root / "evals" / "suite.json")
    output, results = evals.run_suite(root, suite, args.case, args.plugin_dir, args.keep,
                                      log=lambda text: print(time.strftime("%H:%M:%S"), text, flush=True))
    print(f"results: {output}")
    return 0 if all(result["passed"] for result in results) else EXIT_CHECKS_FAILED


def cmd_digest(args):
    import digest
    root, config = workspace(args)
    hours = digest.parse_window(args.since)
    if args.install:
        print(digest.install(root, args.install, hours))
        return 0
    target, content = digest.write(root, config, hours, args.out)
    print(content if args.print else f"digest: {target}")
    return 0


EXECUTION_STATUSES = {"plan-approved", "in-progress", "awaiting-verification", "blocked-checks"}


def issue_from_branch(config, branch):
    prefixes = [prefix.rstrip("-") for prefix in config.get("issue_prefixes") or []]
    prefixes += [config.get("board_prefix") or "", "CARD", "EVAL"]
    for prefix in (p for p in prefixes if p):
        match = re.search(rf"(?i)(?:^|[/_-])({re.escape(prefix)})-(\d+)(?=$|[/_-])", branch)
        if match:
            return f"{prefix}-{match.group(2)}"
    return None


def cmd_gate(args):
    import worker
    root, config = workspace(args)
    issue = args.issue
    if not issue:
        branch = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=args.cwd, capture_output=True, text=True).stdout.strip()
        issue = issue_from_branch(config, branch)
        if not issue:
            print(f"gate: branch '{branch}' names no known issue; this card did not come through the pipeline")
            return EXIT_CHECKS_FAILED
    status = worker.context_status(root, config, issue)
    if status not in EXECUTION_STATUSES:
        print(f"gate: {issue} is '{status or 'no spec'}'; execution needs spec and plan approved first (plan-approved)")
        return EXIT_CHECKS_FAILED
    print(f"gate: {issue} is {status}")
    return 0


def cmd_prompt(args):
    import prompts
    return prompts.main(args)


def cmd_harn(args):
    import harnbridge
    if args.action == "serve":
        return harnbridge.serve(args.web)
    root, config = workspace(args)
    if args.action == "sync":
        project, sent, pulled = harnbridge.sync(root, config, args.url, args.register,
                                                log=lambda text: print(time.strftime("%H:%M:%S"), text, flush=True))
        print(f"harn project {project.get('name')}: {sent} sent, {pulled} updated")
        return 0
    target = harnbridge.init(root, config, args.repo or root, args.force, args.plugin_dir)
    print(f"wrote {target} (excluded from git). Open the board with `jtgp harn serve` and add this repo there.")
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

    board_cmd = commands.add_parser("board")
    board_cmd.set_defaults(handler=cmd_board)

    card = commands.add_parser("card")
    card_actions = card.add_subparsers(dest="action", required=True)
    add = card_actions.add_parser("add")
    add.add_argument("title")
    add.add_argument("--details", default="")
    add.add_argument("--priority", default="P2")
    add.add_argument("--issue")
    add.add_argument("--parent", type=int)
    add.add_argument("--epic", action="store_true")
    add.add_argument("--ready", action="store_true")
    for name in ("move", "note", "show", "log"):
        sub = card_actions.add_parser(name)
        sub.add_argument("number", type=int)
        if name == "move":
            sub.add_argument("column")
        if name == "note":
            sub.add_argument("text")
    card.set_defaults(handler=cmd_card)

    work = commands.add_parser("worker")
    work.add_argument("action", choices=["start", "step", "pause", "resume", "status"])
    work.add_argument("number", type=int, nargs="?")
    work.add_argument("--once", action="store_true")
    work.set_defaults(handler=cmd_worker)

    evaluation = commands.add_parser("eval")
    evaluation.add_argument("--suite")
    evaluation.add_argument("--case", action="append")
    evaluation.add_argument("--plugin-dir")
    evaluation.add_argument("--keep", action="store_true")
    evaluation.add_argument("--compare", nargs=2, metavar=("BASELINE", "CANDIDATE"))
    evaluation.set_defaults(handler=cmd_eval)

    digest_cmd = commands.add_parser("digest")
    digest_cmd.add_argument("--since", default="12h")
    digest_cmd.add_argument("--out")
    digest_cmd.add_argument("--install", metavar="HH:MM")
    digest_cmd.add_argument("--print", action="store_true")
    digest_cmd.set_defaults(handler=cmd_digest)

    gate = commands.add_parser("gate")
    gate.add_argument("--issue")
    gate.set_defaults(handler=cmd_gate)

    prompt = commands.add_parser("prompt")
    prompt.add_argument("action", choices=["list", "show", "new", "lint", "save", "library"])
    prompt.add_argument("target", nargs="?")
    prompt.add_argument("--out")
    prompt.add_argument("--name")
    prompt.add_argument("--layout")
    prompt.add_argument("--model")
    prompt.add_argument("--notes")
    prompt.add_argument("--vars")
    prompt.add_argument("--force", action="store_true")
    prompt.add_argument("--local", action="store_true")
    prompt.add_argument("--json", action="store_true")
    prompt.set_defaults(handler=cmd_prompt)

    harn = commands.add_parser("harn")
    harn.add_argument("action", choices=["init", "serve", "sync"])
    harn.add_argument("--url", default=os.environ.get("HARN_URL", "http://127.0.0.1:7778"))
    harn.add_argument("--register", action="store_true")
    harn.add_argument("--repo")
    harn.add_argument("--force", action="store_true")
    harn.add_argument("--plugin-dir")
    harn.add_argument("--web")
    harn.set_defaults(handler=cmd_harn)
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
