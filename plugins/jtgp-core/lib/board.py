import json
import os
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

COLUMNS = ["backlog", "ready", "running", "review", "failed", "done"]
PRIORITIES = ["P0", "P1", "P2", "P3"]
COLUMN_TITLES = {
    "backlog": "Backlog",
    "ready": "Ready",
    "running": "Running",
    "review": "Review",
    "failed": "Failed",
    "done": "Done",
}
MANUAL_MOVES = {
    "backlog": {"ready", "done"},
    "ready": {"backlog"},
    "review": {"done", "backlog", "ready"},
    "failed": {"ready", "backlog", "done"},
    "done": {"backlog"},
    "running": {"failed"},
}
LOCK_TIMEOUT_SECONDS = 60


class Moved(Exception):
    pass
_thread_locks = {}
_thread_locks_guard = threading.Lock()


def board_dir(root):
    path = root / ".jtgp" / "board"
    path.mkdir(parents=True, exist_ok=True)
    return path


def now_ms():
    return int(time.time() * 1000)


def card_path(root, number):
    return board_dir(root) / f"{int(number)}.json"


def retrying(action, attempts=40):
    for attempt in range(attempts):
        try:
            return action()
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.05)


def read_json(path):
    def read():
        with Path(path).open(encoding="utf-8") as handle:
            return json.load(handle)
    return retrying(read)


def write_json(path, data):
    path = Path(path)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:6]}.tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=1)
    try:
        retrying(lambda: temporary.replace(path))
    finally:
        temporary.unlink(missing_ok=True)


LOCK_OFFSET = 1 << 30


def try_os_lock(handle):
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(LOCK_OFFSET)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def os_unlock(handle):
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(LOCK_OFFSET)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    handle.close()


def hold(path, timeout=0.0):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + timeout
    while True:
        try:
            handle = open(path, "a+b")
        except PermissionError:
            handle = None
        if handle is not None:
            if try_os_lock(handle):
                return handle
            handle.close()
        if time.time() >= deadline:
            return None
        time.sleep(0.05)


def is_held(path):
    path = Path(path)
    if not path.exists():
        return False
    handle = hold(path)
    if handle is None:
        return True
    os_unlock(handle)
    return False


@contextmanager
def file_lock(path, timeout=LOCK_TIMEOUT_SECONDS):
    path = Path(path)
    with _thread_locks_guard:
        local = _thread_locks.setdefault(str(path), [threading.RLock(), 0, None])
    with local[0]:
        if local[1] == 0:
            handle = hold(path, timeout)
            if handle is None:
                raise RuntimeError(f"{path.name} stayed locked for {timeout:g}s")
            local[2] = handle
        local[1] += 1
        try:
            yield
        finally:
            local[1] -= 1
            if local[1] == 0:
                os_unlock(local[2])
                local[2] = None


def card_lock(root, number):
    return file_lock(board_dir(root) / f"{int(number)}.lock")


def load_card(root, number):
    path = card_path(root, number)
    if not path.exists():
        raise RuntimeError(f"card #{number} not found")
    return read_json(path)


def save_card(root, card):
    with card_lock(root, card["number"]):
        card["updated_at"] = now_ms()
        write_json(card_path(root, card["number"]), card)
    return card


def update(root, number, change):
    with card_lock(root, number):
        card = load_card(root, number)
        change(card)
        card["updated_at"] = now_ms()
        write_json(card_path(root, number), card)
        return card


def load_cards(root):
    cards = []
    for path in board_dir(root).glob("*.json"):
        try:
            cards.append(read_json(path))
        except (OSError, json.JSONDecodeError):
            continue
    return sorted(cards, key=lambda card: (PRIORITIES.index(card.get("priority", "P2")), card.get("order", 0), card["number"]))


def next_number(root):
    numbers = [int(path.stem) for path in board_dir(root).glob("*.json") if path.stem.isdigit()]
    return max(numbers, default=0) + 1


def card_key(config, card):
    if card.get("issue"):
        return card["issue"]
    prefix = config.get("board_prefix") or ""
    return f"{prefix}-{card['number']}" if prefix else f"#{card['number']}"


def issue_id(config, card):
    if card.get("issue"):
        return card["issue"]
    prefix = config.get("board_prefix") or "CARD"
    return f"{prefix}-{card['number']}"


def record(card, kind, text, **extra):
    card.setdefault("history", []).append({"ts": now_ms(), "kind": kind, "text": text, **extra})


def create(root, config, title, details="", priority="P2", issue=None, parent=None, epic=False, column=None):
    if priority not in PRIORITIES:
        raise RuntimeError(f"priority must be one of {', '.join(PRIORITIES)}")
    autopilot = config.get("autopilot") or {}
    start = column or ("ready" if autopilot.get("queue") and not epic else "backlog")
    with file_lock(board_dir(root) / "create.lock"):
        number = next_number(root)
        card = {
            "number": number,
            "title": title,
            "details": details,
            "priority": priority,
            "issue": issue,
            "parent": parent,
            "epic": bool(epic),
            "column": start,
            "order": now_ms(),
            "stage": None,
            "stages": [],
            "cost_usd": 0.0,
            "attempts": 0,
            "last_error": None,
            "last_action": None,
            "created_at": now_ms(),
        }
        record(card, "created", f"created in {start}")
        return save_card(root, card)


def move(root, number, target, by="you", reason=None):
    if target not in COLUMNS:
        raise RuntimeError(f"column must be one of {', '.join(COLUMNS)}")

    def change(card):
        source = card["column"]
        if by == "you" and target != source and target not in MANUAL_MOVES.get(source, set()):
            raise RuntimeError(f"cannot move #{number} from {source} to {target} by hand")
        if card.get("epic") and target in ("ready", "running"):
            raise RuntimeError("an epic never runs; queue its cards instead")
        card["column"] = target
        if target == "ready":
            card["last_error"] = None
        if source == "running" and target == "failed" and by == "you":
            card["last_error"] = reason or "stopped by you"
        record(card, "move", f"{source} -> {target}" + (f": {reason}" if reason else ""), by=by)

    card = update(root, number, change)
    close_finished_epics(root)
    return card


def note(root, number, text):
    routes = {
        "backlog": "planner note: rewrite the spec with it",
        "ready": "added to the card details",
        "review": "change request: continue on the same branch",
        "failed": "fix instruction: continue on the same branch",
        "running": "queued for the next stage",
        "done": "kept as a comment",
    }
    routed = {}

    def change(card):
        route = routes[card["column"]]
        routed["route"] = route
        card.setdefault("notes", []).append({"id": uuid.uuid4().hex[:10], "ts": now_ms(), "text": text, "consumed": False})
        if card["column"] == "ready":
            card["details"] = (card.get("details") or "") + f"\n\n{text}"
        record(card, "note", text, route=route)
        if card["column"] in ("review", "failed") and not card.get("epic"):
            card["column"] = "ready"
            card["resume"] = True
            card["last_error"] = None
            record(card, "move", "-> ready (your note re-queues it)", by="you")

    card = update(root, number, change)
    return card, routed["route"]


def pending_notes(card):
    return [item for item in card.get("notes", []) if not item.get("consumed")]


def consume_notes(card, ids):
    for item in card.get("notes", []):
        if item.get("id", item["text"]) in ids:
            item["consumed"] = True


def close_finished_epics(root):
    cards = load_cards(root)
    for epic in (card for card in cards if card.get("epic") and card["column"] != "done"):
        children = [card for card in cards if card.get("parent") == epic["number"]]
        if children and all(card["column"] == "done" for card in children):
            def change(card):
                if card["column"] != "done":
                    card["column"] = "done"
                    record(card, "move", "-> done (last card finished)", by="harness")
            update(root, epic["number"], change)


def short(text, width):
    text = " ".join((text or "").split())
    return text if len(text) <= width else text[: width - 1] + "…"


def render(root, config, cards=None, width=30):
    cards = load_cards(root) if cards is None else cards
    lines = []
    for column in COLUMNS:
        column_cards = [card for card in cards if card["column"] == column]
        if column == "done":
            column_cards = column_cards[-5:]
        lines.append(f"\n{COLUMN_TITLES[column]} ({len([c for c in cards if c['column'] == column])})")
        for card in column_cards:
            tags = [card.get("priority", "P2")]
            if card.get("epic"):
                children = [c for c in cards if c.get("parent") == card["number"]]
                tags.append(f"epic {sum(1 for c in children if c['column'] == 'done')}/{len(children)}")
            if card.get("stage"):
                tags.append(card["stage"])
            if card.get("cost_usd"):
                tags.append(f"${card['cost_usd']:.2f}")
            line = f"  {card_key(config, card):<10} {short(card['title'], 60):<60} [{' '.join(tags)}]"
            detail = card.get("last_error") if column == "failed" else card.get("last_action") if column == "running" else None
            lines.append(line)
            if detail:
                lines.append(f"  {'':<10} └ {short(detail, 90)}")
    return "\n".join(lines).lstrip("\n")


def describe(root, config, number):
    card = load_card(root, number)
    lines = [
        f"{card_key(config, card)}  {card['title']}",
        f"column={card['column']} priority={card.get('priority')} stage={card.get('stage')} cost=${card.get('cost_usd', 0):.2f}",
    ]
    if card.get("details"):
        lines += ["", card["details"].strip()]
    if card.get("last_error"):
        lines += ["", f"last error: {card['last_error']}"]
    lines += ["", "history:"]
    for item in card.get("history", [])[-25:]:
        stamp = time.strftime("%d/%m %H:%M", time.localtime(item["ts"] / 1000))
        lines.append(f"  {stamp} {item['kind']:<7} {short(item['text'], 110)}")
    return "\n".join(lines)


def log_path(root, number):
    return board_dir(root) / f"{int(number)}.log"


def tail_log(root, number, lines=40):
    path = log_path(root, number)
    if not path.exists():
        return ""
    content = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(content[-lines:])
