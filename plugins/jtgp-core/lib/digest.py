import json
import re
import subprocess
import sys
import time
from pathlib import Path

import board
import worker

TEXT = {
    "pt": {
        "title": "Resumo da esteira",
        "window": "Janela: últimas {hours:g} h (até {now})",
        "spent": "Gasto na janela: ${spent:.2f} em {stages} estágios · últimas 24 h: ${day:.2f}",
        "held": "Worker parado: {reason}",
        "review": "Esperando você (Review)",
        "failed": "Falharam",
        "running": "Rodando agora",
        "ready": "Próximos em Ready",
        "done": "Concluídos na janela",
        "empty": "nada",
        "pr": "PR",
        "next": "Próxima ação",
        "next_review": "revisar {key} e abrir ou aprovar o PR",
        "next_failed": "ler o erro de {key} e responder com `jtgp card note {number} \"...\"`",
        "next_ready": "nada pendente com você; o worker segue a fila",
        "next_idle": "fila vazia: escreva os próximos cards",
    },
    "en": {
        "title": "Pipeline digest",
        "window": "Window: last {hours:g} h (until {now})",
        "spent": "Spent in window: ${spent:.2f} over {stages} stages · last 24 h: ${day:.2f}",
        "held": "Worker held back: {reason}",
        "review": "Waiting for you (Review)",
        "failed": "Failed",
        "running": "Running now",
        "ready": "Next in Ready",
        "done": "Done in window",
        "empty": "nothing",
        "pr": "PR",
        "next": "Next action",
        "next_review": "review {key} and open or approve its PR",
        "next_failed": "read {key}'s error and answer with `jtgp card note {number} \"...\"`",
        "next_ready": "nothing waits on you; the worker keeps going",
        "next_idle": "queue is empty: write the next cards",
    },
}


def language(config):
    lang = (config.get("lang_terminal") or config.get("lang_docs") or "").lower()
    return "pt" if lang.startswith("port") or lang.startswith("pt") else "en"


def parse_window(text):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([hd])", text or "12h")
    if not match:
        raise RuntimeError("--since takes a number followed by h or d, e.g. 12h or 2d")
    value = float(match.group(1))
    return value * 24 if match.group(2) == "d" else value


def touched_since(card, cutoff_ms):
    return any(item["ts"] >= cutoff_ms for item in card.get("history", []))


def build(root, config, hours):
    text = TEXT[language(config)]
    cutoff_ms = (time.time() - hours * 3600) * 1000
    cards = board.load_cards(root)
    spend = worker.spend_path(root)
    window_cost = 0.0
    stages = 0
    if spend.exists():
        for line in spend.read_text(encoding="utf-8").splitlines():
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("ts", 0) >= cutoff_ms:
                window_cost += entry.get("cost_usd", 0.0)
                stages += 1
    knobs = worker.defaults(config)
    lines = [f"# {text['title']}", "", text["window"].format(hours=hours, now=time.strftime("%d/%m %H:%M")),
             text["spent"].format(spent=window_cost, stages=stages, day=worker.spent_last_24h(root))]
    reason = worker.held_back(root, knobs)
    if reason:
        lines.append(text["held"].format(reason=reason))

    def section(title, selected, detail):
        lines.extend(["", f"## {title} ({len(selected)})"])
        if not selected:
            lines.append(f"- {text['empty']}")
        for card in selected:
            extra = detail(card)
            lines.append(f"- **{board.card_key(config, card)}** {card['title']} · ${card.get('cost_usd', 0):.2f}" + (f" — {extra}" if extra else ""))

    review = [card for card in cards if card["column"] == "review"]
    failed = [card for card in cards if card["column"] == "failed"]
    section(text["review"], review, lambda card: f"{text['pr']}: {card['pr_url']}" if card.get("pr_url") else card["history"][-1]["text"])
    section(text["failed"], failed, lambda card: board.short(card.get("last_error"), 200))
    section(text["running"], [card for card in cards if card["column"] == "running"], lambda card: card.get("last_action") or card.get("stage"))
    section(text["ready"], [card for card in cards if card["column"] == "ready"][:5], lambda card: card.get("priority"))
    section(text["done"], [card for card in cards if card["column"] == "done" and touched_since(card, cutoff_ms)], lambda card: None)

    if review:
        action = text["next_review"].format(key=board.card_key(config, review[0]))
    elif failed:
        action = text["next_failed"].format(key=board.card_key(config, failed[0]), number=failed[0]["number"])
    elif any(card["column"] in ("ready", "running") for card in cards):
        action = text["next_ready"]
    else:
        action = text["next_idle"]
    lines.extend(["", f"**{text['next']}:** {action}", ""])
    return "\n".join(lines)


def write(root, config, hours, out=None):
    content = build(root, config, hours)
    target = Path(out) if out else root / ".jtgp" / "digest" / f"{time.strftime('%Y-%m-%d')}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target, content


def install(root, at, hours):
    if not re.fullmatch(r"\d{2}:\d{2}", at or ""):
        raise RuntimeError("--install takes HH:MM, e.g. 07:30")
    script = Path(__file__).resolve().parent / "jtgp.py"
    name = "jtgp-digest-" + re.sub(r"[^0-9A-Za-z]+", "-", root.name)
    command = f'"{sys.executable}" "{script}" --cwd "{root}" digest --since {hours:g}h'
    if sys.platform.startswith("win"):
        launcher = root / ".jtgp" / "digest" / "run-digest.cmd"
        launcher.parent.mkdir(parents=True, exist_ok=True)
        launcher.write_text(f"@echo off\r\n{command}\r\n", encoding="utf-8")
        result = subprocess.run(["schtasks", "/Create", "/F", "/SC", "DAILY", "/ST", at, "/TN", name, "/TR", f'"{launcher}"'],
                                capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip())
        return f"scheduled task {name} runs daily at {at}; output in .jtgp/digest/<date>.md (remove: schtasks /Delete /TN {name} /F)"
    hour, minute = at.split(":")
    return f"add to crontab -e:\n{int(minute)} {int(hour)} * * * {command}"
