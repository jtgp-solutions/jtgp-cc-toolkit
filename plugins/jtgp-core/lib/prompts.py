import json
import re
import shutil
import subprocess
import time
import unicodedata
from pathlib import Path

REFERENCE = Path(__file__).resolve().parent.parent / "reference" / "prompts"
LAYOUTS = REFERENCE / "layouts"

PLACEHOLDER = re.compile(r"(?<!\$)\{\{\s*([^{}]+?)\s*\}\}")
TAG = re.compile(r"<(/?)([A-Za-z_][\w-]*)(?:\s[^<>]*?)?(/?)>")
SAME_LINE_PAIR = re.compile(r"<([A-Za-z_][\w-]*)(?:\s[^<>\n]*?)?>([^\n]*?)</\1>")
FENCE = re.compile(r"^[ \t]*(```|~~~).*?^[ \t]*\1[ \t]*$", re.DOTALL | re.MULTILINE)
INLINE_CODE = re.compile(r"`[^`\n]+`")
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
SHOUTED = {"MUST", "NEVER", "ALWAYS", "CRITICAL", "IMPORTANT", "MANDATORY",
           "NUNCA", "SEMPRE", "OBRIGATÓRIO", "OBRIGATORIO", "CRÍTICO", "CRITICO", "IMPORTANTE", "JAMAIS"}
NEGATIVE_START = re.compile(r"^\s*(?:[-*\d.)]+\s*)?(?:don[’']t|do not|never|avoid|não|nao|nunca|evite|jamais)\b", re.IGNORECASE)
VAGUE = re.compile(r"\b(?:etc\.?|as needed|good quality|high quality|professional|the best possible|"
                   r"o melhor possível|de qualidade|profissional|bem feito|adequad[oa])\b", re.IGNORECASE)
GOAL = re.compile(r"<(?:goal|objective|objetivo|role_and_objective)>|^#+[^\n]*\b(?:goal|objective|objetivo|meta)\b|"
                  r"^\s*(?:goal|objective|objetivo)\s*:", re.IGNORECASE | re.MULTILINE)
OUTPUT = re.compile(r"<(?:output_format|return|formato|response_format)>|"
                    r"^#+[^\n]*\b(?:output|format|formato|saída|saida|response|resposta|entrega)\b|"
                    r"^\s*(?:output format|response format|formato(?: de (?:saída|saida|resposta))?)\s*:",
                    re.IGNORECASE | re.MULTILINE)
DONE = re.compile(r"<(?:done_when|success_criteria|pronto_quando|acceptance_criteria)>|done when|definition of done|success criteria|"
                  r"acceptance criteria|critério de pronto|criterio de pronto|pronto quando|concluído quando|concluido quando|"
                  r"critérios? de aceite|criterios? de aceite", re.IGNORECASE)
EXIT = re.compile(r"\b(?:if|when|se|quando|caso)\b[^.\n]{0,90}\b(?:missing|ambiguous|unclear|not (?:in|enough|found|available|known|stated)|"
                  r"does not|do not know|cannot|can't|blocks|conflict|disagree|falt|ambígu|ambigu|não (?:está|estiver|houver|souber|der|diz)|"
                  r"nao (?:esta|estiver|houver|souber)|não for possível)|instead of (?:guessing|inventing|choosing)|say so\b|diga (?:que|isso)|"
                  r"em vez de (?:inventar|chutar|adivinhar)|\[(?:FACT NEEDED|TO CONFIRM|A CONFIRMAR)",
                  re.IGNORECASE)
LATE_TAGS = {"question", "input", "query", "pergunta"}
EARLY_TAGS = {"documents", "document", "documentos"}
LONG_MATERIAL = 2000
MIN_SCORE = 90
WEIGHTS = {"error": 25, "warn": 10, "info": 3}
MEDIA_LAYOUTS = {"image-generation"}


def layouts():
    found = []
    for path in sorted(LAYOUTS.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        use = re.search(r"\*\*Use for:\*\*\s*(.+)", text)
        found.append({"name": path.stem, "use": use.group(1).strip() if use else ""})
    return found


def layout_path(name):
    path = LAYOUTS / f"{name}.md"
    if not path.is_file():
        known = ", ".join(item["name"] for item in layouts())
        raise RuntimeError(f"unknown layout '{name}'; known: {known}")
    return path


def skeleton(name):
    text = layout_path(name).read_text(encoding="utf-8")
    block = re.search(r"```[a-z]*\n(.*?)\n```", text, re.DOTALL)
    if not block:
        raise RuntimeError(f"layout '{name}' has no skeleton block")
    return block.group(1) + "\n"


def split_frontmatter(text):
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            return parse_meta(text[4:end]), text[end + 5:]
    return {}, text


def strip_frontmatter(text):
    return split_frontmatter(text)[1]


def parse_meta(block):
    meta = {}
    for line in block.splitlines():
        key, _, value = line.partition(":")
        meta.setdefault(key.strip(), value.strip())
    return meta


def without_code(text):
    text = FENCE.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    return INLINE_CODE.sub("", text)


def join_split_tags(lines):
    joined, buffer = [], None
    for line in lines:
        if buffer is not None:
            buffer += " " + line.strip()
            if ">" in line:
                joined.append(buffer)
                joined += [""] * (buffer.count("\x01"))
                buffer = None
            else:
                buffer += "\x01"
            continue
        if re.match(r"^\s*<[A-Za-z_][\w-]*(?:\s[^<>]*)?$", line):
            buffer = line
        else:
            joined.append(line)
    if buffer is not None:
        joined.append(buffer)
    return [line.replace("\x01", "") for line in joined]


def structural_tags(text):
    collapsed = text
    while True:
        reduced = SAME_LINE_PAIR.sub(lambda m: f"\x00{m.group(1)}\x00", collapsed)
        if reduced == collapsed:
            break
        collapsed = reduced
    lines = [line.strip() for line in join_split_tags(collapsed.splitlines())]
    has_closing = set(re.findall(r"</([\w-]+)>", text))

    def opens(line, name):
        return re.match(rf"<{re.escape(name)}[\s>]", line) is not None

    def closed_by_text_line(name, after):
        for line in lines[after + 1:]:
            if opens(line, name):
                return False
            if line.endswith(f"</{name}>") and not line.startswith("<"):
                return True
        return False

    def closed_later_at_line_start(name, after):
        for line in lines[after + 1:]:
            if opens(line, name):
                return False
            if line.startswith(f"</{name}>"):
                return True
        return False

    tags, inline_open, block_open = [], [], []
    for number, line in enumerate(lines):
        if re.fullmatch(r"(?:\x00[\w-]+\x00)+", line):
            for name in re.findall(r"\x00([\w-]+)\x00", line):
                tags += [(number, False, name), (number, True, name)]
            continue
        if line.startswith("<"):
            for match in TAG.finditer(line):
                prefix = line[:match.start()]
                if prefix and not re.fullmatch(r"(?:<[^<>]*>)*", prefix):
                    break
                closing, name, self_closing = match.group(1), match.group(2), match.group(3)
                if self_closing or (name.lower() in VOID and name not in has_closing):
                    continue
                rest = line[match.end():].strip()
                trailing_text = rest and not rest.startswith("<")
                if closing:
                    tags.append((number, True, name))
                    for stack in (block_open, inline_open):
                        if name in stack:
                            del stack[len(stack) - 1 - stack[::-1].index(name)]
                            break
                    continue
                if trailing_text:
                    if closed_by_text_line(name, number):
                        tags.append((number, False, name))
                        inline_open.append(name)
                    elif name not in has_closing:
                        tags.append((number, False, name))
                    break
                tags.append((number, False, name))
                block_open.append(name)
        else:
            closing = re.search(r"</([\w-]+)>$", line)
            if not closing:
                continue
            name = closing.group(1)
            if name in inline_open:
                tags.append((number, True, name))
                del inline_open[len(inline_open) - 1 - inline_open[::-1].index(name)]
            elif name in block_open and not closed_later_at_line_start(name, number):
                tags.append((number, True, name))
                del block_open[len(block_open) - 1 - block_open[::-1].index(name)]
    return lines, tags


def walk(text):
    lines, tags = structural_tags(text)
    stack, problems, top_level = [], [], []
    for _, closing, name in tags:
        if not closing:
            if not stack:
                top_level.append(name)
            stack.append(name)
        elif name in stack:
            while stack and stack[-1] != name:
                problems.append(f"<{stack.pop()}> not closed")
            stack.pop()
        else:
            problems.append(f"</{name}> without opening tag")
    problems += [f"<{name}> not closed" for name in stack]
    loose = []
    if len(top_level) >= 3:
        events = {}
        for number, closing, _ in tags:
            events.setdefault(number, []).append(-1 if closing else 1)
        depth = 0
        for number, line in enumerate(lines):
            starting = depth
            depth = max(0, depth + sum(events.get(number, [])))
            if starting == 0 and depth == 0 and line and number not in events:
                loose.append(line)
    return problems, top_level, loose


def unbalanced_tags(text):
    return walk(without_code(strip_frontmatter(text)))[0]


def material_length(text):
    return sum(len(m.group(1)) for m in re.finditer(r"<documents?[^>]*>(.*?)</documents?>", text, re.DOTALL))


def lint(text, profile="text", declared=()):
    meta, text = split_frontmatter(text)
    declared = set(declared) | {item.strip() for item in meta.get("vars", "").split(",") if item.strip()}
    prose = without_code(text)
    findings = []

    def add(level, rule, detail):
        findings.append({"level": level, "rule": rule, "detail": detail})

    holes = sorted({m.group(1) for m in PLACEHOLDER.finditer(text)})
    unfilled = [hole for hole in holes if hole not in declared]
    variables = [hole for hole in holes if hole in declared]
    if unfilled:
        add("error", "unfilled-placeholder", "fill, remove or declare as a per-run variable (--vars): " + ", ".join(unfilled[:8]))
    if variables:
        add("note", "template-variables", "filled on each run: " + ", ".join(variables))
    problems, top_level, loose = walk(prose)
    for problem in problems[:5]:
        add("error", "unbalanced-tag", problem)
    seen = {}
    for name in top_level:
        seen[name] = seen.get(name, 0) + 1
    def straddles_material(name):
        positions = [i for i, tag in enumerate(top_level) if tag == name]
        return any(top_level[i] in EARLY_TAGS for i in range(positions[0] + 1, positions[-1]))

    repeated = sorted(name for name, count in seen.items()
                      if count > 1 and name not in {"document", "example"} and not straddles_material(name))
    if repeated:
        add("warn", "duplicate-block", "merge the repeated top-level blocks: " + ", ".join(f"<{name}>" for name in repeated))
    if loose:
        add("info", "untagged-instructions", f"{len(loose)} line(s) outside any block, e.g. \"{loose[0][:60]}\"; move them into the block they belong to")
    if profile == "text" and not GOAL.search(prose):
        add("warn", "no-goal", "state the outcome and why it matters in <goal>")
    if profile == "text" and not OUTPUT.search(prose):
        add("warn", "no-output-format", "describe the exact shape of the answer in <output_format>")
    shouted = [word for word in re.findall(r"\b[A-ZÁÉÍÓÚÂÊÔÃÕÇ]{4,}\b", prose) if word in SHOUTED]
    if len(shouted) > 1:
        add("warn", "shouting", f"{len(shouted)} caps-lock emphases ({', '.join(sorted(set(shouted)))}); use plain imperatives with a reason")
    sentences = [part for part in re.split(r"(?<=[.!?])\s+|\n", prose) if part.strip() and not part.strip().startswith("<")]
    negatives = [line for line in sentences if NEGATIVE_START.match(line)]
    if len(negatives) >= 3 and len(negatives) * 3 > len([line for line in sentences if re.match(r"^\s*[-*\d]", line)]):
        add("warn", "negative-instructions", f"{len(negatives)} rules say what not to do; rewrite as the behavior wanted")
    order = top_level
    question_at = next((i for i, name in enumerate(order) if name in LATE_TAGS), None)
    documents_at = next((i for i, name in enumerate(order) if name in EARLY_TAGS), None)
    if question_at is not None and documents_at is not None and question_at < documents_at and material_length(prose) > LONG_MATERIAL:
        add("warn", "question-before-documents", "move long <documents> above the question; ask at the end")
    if re.search(r'"(?:content|text|document)"\s*:\s*"[^"]{500,}', text):
        add("warn", "json-wrapped-documents", "put long documents in <document> tags, not JSON strings")
    vague = sorted({m.group(0).lower() for m in VAGUE.finditer(prose)})
    if vague:
        add("info", "vague-words", "replace with something checkable: " + ", ".join(vague))
    examples = len(re.findall(r"<example[\s>]", prose))
    if examples in (1, 2):
        add("info", "few-examples", f"{examples} example(s) tend to be copied; use 3 to 5 diverse ones")
    if profile == "text" and not DONE.search(prose):
        add("info", "no-done-criteria", "add observable criteria in <done_when>")
    if profile == "text" and not EXIT.search(prose):
        add("info", "no-exit", "say what to do when information is missing or ambiguous")
    score = max(0, 100 - sum(WEIGHTS.get(item["level"], 0) for item in findings))
    return {"score": score, "ok": not any(item["level"] == "error" for item in findings), "findings": findings}


def profile_for(layout):
    if layout:
        layout_path(layout)
    return "media" if layout in MEDIA_LAYOUTS else "text"


def find_root(start):
    current = Path(start).resolve()
    for candidate in [current, *current.parents]:
        if (candidate / ".jtgp" / "config.json").exists() or (candidate / ".git").exists():
            return candidate
    return current


def library_dir(cwd, local):
    return (find_root(cwd) / ".jtgp" / "prompts") if local else (Path.home() / ".jtgp" / "prompts")


def ensure_ignored(root):
    try:
        probe = subprocess.run(["git", "check-ignore", "-q", ".jtgp/prompts/x.md"], cwd=root, capture_output=True)
    except OSError:
        return None
    if probe.returncode != 1:
        return None
    ignore = root / ".gitignore"
    current = ignore.read_text(encoding="utf-8") if ignore.exists() else ""
    ignore.write_text(current + ("" if not current or current.endswith("\n") else "\n") + ".jtgp/\n", encoding="utf-8")
    return ignore


def slugify(name):
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
    if not slug:
        raise RuntimeError("name must contain letters or digits")
    return slug


def single_line(label, value):
    if value and re.search(r"[\r\n]", value):
        raise RuntimeError(f"--{label} must be a single line")
    return value


def read_meta(path):
    return split_frontmatter(path.read_text(encoding="utf-8"))[0]


def read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as error:
        raise RuntimeError(f"cannot read {path}: {error.strerror or error}")


def save(source, name, layout, model, cwd, local, notes="", declared=(), force=False):
    model, notes = single_line("model", model), single_line("notes", notes)
    meta, text = split_frontmatter(read_text(source))
    declared = list(declared) or [item.strip() for item in meta.get("vars", "").split(",") if item.strip()]
    report = lint(text, profile_for(layout), declared)
    if not report["ok"]:
        raise RuntimeError("lint errors, not saved: " + "; ".join(f["detail"] for f in report["findings"] if f["level"] == "error"))
    if report["score"] < MIN_SCORE and not force:
        raise RuntimeError(f"score {report['score']} is below {MIN_SCORE}, not saved; fix the findings or pass --force with a reason in --notes")
    folder = library_dir(cwd, local)
    ignored_by = ensure_ignored(find_root(cwd)) if local else None
    folder.mkdir(parents=True, exist_ok=True)
    slug = slugify(name)
    target = folder / f"{slug}.md"
    version = 1
    if target.exists():
        previous = re.match(r"\d+", read_meta(target).get("version") or "1")
        version = (int(previous.group(0)) if previous else 1) + 1
        history = folder / "history"
        history.mkdir(exist_ok=True)
        shutil.copyfile(target, history / f"{slug}.v{version - 1}.md")
    header = [
        "---",
        f"name: {slug}",
        f"layout: {layout or 'custom'}",
        f"model: {model or 'unspecified'}",
        f"version: {version}",
        f"score: {report['score']}",
        f"saved: {time.strftime('%Y-%m-%d')}",
    ]
    if declared:
        header.append(f"vars: {', '.join(declared)}")
    if notes:
        header.append(f"notes: {notes}")
    header.append("---")
    target.write_text("\n".join(header) + "\n" + text.lstrip("\n"), encoding="utf-8")
    return target, version, report, ignored_by


def library(cwd):
    entries = []
    for scope, folder in (("local", library_dir(cwd, True)), ("global", library_dir(cwd, False))):
        if folder.is_dir():
            for path in sorted(folder.glob("*.md")):
                entries.append({"scope": scope, "path": str(path), **read_meta(path)})
    return entries


def render_lint(report):
    lines = [f"score {report['score']}/100 — {'ok' if report['ok'] else 'errors'}"]
    lines += [f"  [{item['level']}] {item['rule']}: {item['detail']}" for item in report["findings"]]
    return "\n".join(lines)


def declared_vars(args):
    return [item.strip() for item in (args.vars or "").split(",") if item.strip()]


def main(args):
    if args.action == "list":
        width = max(len(item["name"]) for item in layouts())
        print("\n".join(f"{item['name'].ljust(width)}  {item['use']}" for item in layouts()))
        return 0
    if args.action in ("show", "new", "lint", "save") and not args.target:
        raise RuntimeError(f"{args.action} needs a {'layout name' if args.action in ('show', 'new') else 'file'}")
    if args.action == "show":
        print(layout_path(args.target).read_text(encoding="utf-8"))
        return 0
    if args.action == "new":
        content = skeleton(args.target)
        if args.out:
            out = Path(args.out)
            try:
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(content, encoding="utf-8")
            except OSError as error:
                raise RuntimeError(f"cannot write {out}: {error.strerror or error}")
            print(f"wrote {out}: fill every {{{{placeholder}}}}, then `jtgp prompt lint {out}`")
        else:
            print(content, end="")
        return 0
    if args.action == "lint":
        report = lint(read_text(args.target), profile_for(args.layout), declared_vars(args))
        print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else render_lint(report))
        return 0 if report["ok"] else 1
    if args.action == "save":
        if not args.name:
            raise RuntimeError("save needs --name")
        target, version, report, ignored_by = save(args.target, args.name, args.layout, args.model, args.cwd, args.local,
                                                   args.notes or "", declared_vars(args), args.force)
        print(f"saved {target} (v{version}, score {report['score']})")
        if ignored_by:
            print(f"added .jtgp/ to {ignored_by} so local prompts stay out of git")
        return 0
    if args.action == "library":
        entries = library(args.cwd)
        if args.json:
            print(json.dumps(entries, ensure_ascii=False, indent=2))
        elif not entries:
            print("library is empty; save one with `jtgp prompt save FILE --name NAME`")
        else:
            for entry in entries:
                print(f"{entry['scope']:6}  {entry.get('name', '?'):28} {entry.get('layout', ''):22} v{entry.get('version', '1')}  {entry.get('model', '')}")
        return 0
    raise RuntimeError(f"unknown action {args.action}")
