import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "plugins" / "jtgp-core" / "lib"
sys.path.insert(0, str(LIB))

import prompts  # noqa: E402

results = []


def check(name, condition, detail=""):
    results.append((name, bool(condition)))
    print(("PASS " if condition else "FAIL ") + name + ("" if condition else f"  -> {detail}"), flush=True)


def rules(report):
    return {item["rule"] for item in report["findings"]}


def cli(*args, home):
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home))
    return subprocess.run([sys.executable, str(LIB / "jtgp.py"), *args], capture_output=True, text=True, env=env, encoding="utf-8")


names = [item["name"] for item in prompts.layouts()]
check("21 layouts with a use line", len(names) == 21 and all(item["use"] for item in prompts.layouts()), names)

for name in names:
    filled = prompts.PLACEHOLDER.sub("X", prompts.skeleton(name))
    report = prompts.lint(filled, prompts.profile_for(name))
    check(f"layout {name} lints clean once filled", report["score"] == 100, report["findings"])

catalog = (prompts.REFERENCE / "README.md").read_text(encoding="utf-8")
check("catalog routes to every layout", all(f"`{name}`" in catalog for name in names), [n for n in names if f"`{n}`" not in catalog])

weak = "Escreva um texto bom para o Instagram. NUNCA use emoji. SEMPRE seja profissional. Não use gírias. Não fale de preço. Não cite concorrentes."
found = rules(prompts.lint(weak))
check("weak prompt flags goal, format, shouting, negatives, vague, done, exit",
      {"no-goal", "no-output-format", "shouting", "negative-instructions", "vague-words", "no-done-criteria", "no-exit"} <= found, found)

check("unfilled placeholder is an error", not prompts.lint("<goal>{{x}}</goal>")["ok"])
check("unclosed tag is an error", "unbalanced-tag" in rules(prompts.lint("<goal>x</goal>\n<context>\nfacts\n")))
check("tag named inside a sentence is a reference, not a tag",
      "unbalanced-tag" not in rules(prompts.lint("<goal>Use the facts in <context> only.</goal>\n<context>a</context>")))

late = "<goal>g</goal>\n<question>q?</question>\n<documents>" + "lorem " * 500 + "</documents>"
check("long documents after the question are flagged", "question-before-documents" in rules(prompts.lint(late)))
early = "<documents>" + "lorem " * 500 + "</documents>\n<goal>g</goal>\n<question>q?</question>"
check("documents before the question pass", "question-before-documents" not in rules(prompts.lint(early)))

check("one example is flagged", "few-examples" in rules(prompts.lint("<examples>\n<example>a</example>\n</examples>")))
check("media profile skips structure rules",
      not {"no-goal", "no-output-format", "no-exit"} & rules(prompts.lint("a red bicycle, studio light, 4:5", "media")))
check("frontmatter is ignored", "unfilled-placeholder" not in rules(prompts.lint("---\nname: {{x}}\n---\n<goal>g</goal>")))

for name in names:
    _, top_level, loose = prompts.walk(prompts.without_code(prompts.PLACEHOLDER.sub("X", prompts.skeleton(name))))
    repeated = {tag for tag in top_level if top_level.count(tag) > 1}
    check(f"layout {name} has unique top-level blocks and no loose lines", not repeated and not loose, (repeated, loose))

routing = prompts.skeleton("classification-routing")
examples = routing[routing.index("<examples>"):routing.index("</examples>")]
check("classification examples hold only input and JSON output", "<rules>" not in examples and examples.count('"confidence"') == 3, examples)
schema = prompts.skeleton("extraction-structured")
check("extraction schema declares source and uncertain", '"source"' in schema and '"uncertain"' in schema)

clean = "<goal>g</goal>\n<task>\n"
probes = {
    "html inside a code fence": clean + "```html\n<input type=text><img src=x>\n<div>\n```\n</task>",
    "inline <answer></answer> reference": "<goal>g</goal>\n<task>Put it in <answer></answer> after <thinking></thinking>.</task>",
    "line starting with a tag reference": "<goal>g</goal>\n<rules>\n<context> is the only source; cite it.\n</rules>\n<context>\na\n</context>",
    "GitHub Actions expression": clean + "```yaml\ntoken: ${{ secrets.GH_TOKEN }}\n```\nuse ${{ github.ref }}\n</task>",
    "multi-line goal closed at line end": "<goal>Long goal\ncontinues</goal>\n<context>\nc\n</context>",
}
for label, text in probes.items():
    found = rules(prompts.lint(text))
    check(f"no false error: {label}", not {"unbalanced-tag", "unfilled-placeholder"} & found, found)
check("tag named in the goal does not count as the question",
      "question-before-documents" not in rules(prompts.lint("<goal>Answer the <question> at the end.</goal>\n<documents>\n" + "lorem " * 500 + "\n</documents>\n<question>q</question>")))
check("repeated top-level block is flagged", "duplicate-block" in rules(prompts.lint("<goal>g</goal>\n<rules>a</rules>\n<task>\nt\n</task>\n<rules>b</rules>")))
check("instruction outside any block is flagged", "untagged-instructions" in rules(prompts.lint("<goal>g</goal>\n<context>\nc\n</context>\nLoose rule.\n<output_format>o</output_format>")))
check("typographic apostrophe counts as negative", "negative-instructions" in rules(prompts.lint("Don’t a.\nDon’t b.\nDon’t c.")))
check("Markdown headings satisfy goal, format and done",
      not {"no-goal", "no-output-format", "no-done-criteria"} & rules(prompts.lint("# Goal\nx\n# Response format\ny\n# Success criteria\nz")))
long_docs = "<documents>\n" + "lorem " * 500 + "\n</documents>"
check("placeholder inside inline code is still an error", not prompts.lint("<goal>g</goal>\n<task>\nRun `{{verify}}`.\n</task>")["ok"])
check("placeholder inside a fence is still an error", not prompts.lint("<goal>g</goal>\n<task>\n```diff\n{{diff}}\n```\n</task>")["ok"])
check("multi-line <input> before long documents is flagged",
      "question-before-documents" in rules(prompts.lint("<goal>g</goal>\n<input>\nQual o prazo?\n</input>\n" + long_docs)))
check("rules repeated on both sides of the documents are allowed",
      "duplicate-block" not in rules(prompts.lint("<goal>g</goal>\n<rules>Cite.</rules>\n" + long_docs + "\n<rules>Cite.</rules>")))
check("opening tag with text and no closing anywhere is an error",
      "unbalanced-tag" in rules(prompts.lint("<goal>Write the summary.\n<context>\nc\n</context>")))
check("attributes spread over lines are one tag",
      prompts.lint("<goal>g</goal>\n<documents>\n<document index=\"1\"\nsource=\"a.pdf\">\ntext\n</document>\n</documents>")["ok"])
check("closing tag named at the end of a sentence inside the block is not the close",
      prompts.lint("<goal>g</goal>\n<context>\nEach section ends with </context>\nmore\n</context>")["ok"])
check("tag reference before a block closed on a text line is not an open",
      prompts.lint("<goal>g</goal>\n<rules>\n<context> is the only source.\n</rules>\n<context>\nfato 1.\nfato 2.</context>")["ok"])
check("inline markup at line start is not a block",
      "duplicate-block" not in rules(prompts.lint("<goal>g</goal>\n<b>Note</b>: short.\n<b>Note</b>: cite.")))
declared = prompts.lint("<goal>g</goal>\n<input>{{ticket}}</input>", declared=["ticket"])
check("declared per-run variable is not an error", declared["ok"] and "template-variables" in rules(declared), declared)

with tempfile.TemporaryDirectory() as scratch:
    scratch = Path(scratch)
    home, work = scratch / "home", scratch / "work"
    home.mkdir()
    work.mkdir()
    skeleton_file = work / "p.md"
    result = cli("prompt", "new", "summarization", "--out", str(skeleton_file), home=home)
    check("new writes the skeleton", result.returncode == 0 and "{{reader}}" in skeleton_file.read_text(encoding="utf-8"), result.stdout + result.stderr)
    result = cli("prompt", "lint", str(skeleton_file), home=home)
    check("lint of an unfilled skeleton exits 1", result.returncode == 1, result.stdout)
    result = cli("--cwd", str(work), "prompt", "save", str(skeleton_file), "--name", "x", home=home)
    check("save refuses a prompt with lint errors", result.returncode != 0 and "not saved" in result.stdout, result.stdout)

    good = work / "good.md"
    good.write_text(prompts.PLACEHOLDER.sub("X", prompts.skeleton("summarization")), encoding="utf-8")
    first = cli("--cwd", str(work), "prompt", "save", str(good), "--name", "Resumo Reunião", "--layout", "summarization", "--model", "claude-opus-5-5", home=home)
    second = cli("--cwd", str(work), "prompt", "save", str(good), "--name", "Resumo Reunião", "--layout", "summarization", "--model", "claude-opus-5-5", home=home)
    saved = home / ".jtgp" / "prompts" / "resumo-reuniao.md"
    check("save goes to the global library with metadata", first.returncode == 0 and saved.is_file() and "layout: summarization" in saved.read_text(encoding="utf-8"), first.stdout)
    check("second save bumps the version and keeps history",
          "v2" in second.stdout and (home / ".jtgp" / "prompts" / "history" / "resumo-reuniao.v1.md").is_file(), second.stdout)
    local = cli("--cwd", str(work), "prompt", "save", str(good), "--name", "cliente", "--local", home=home)
    check("--local saves in the workspace", local.returncode == 0 and (work / ".jtgp" / "prompts" / "cliente.md").is_file(), local.stdout)
    listing = cli("--cwd", str(work), "prompt", "library", home=home)
    check("library lists local and global", "local" in listing.stdout and "global" in listing.stdout and "resumo-reuniao" in listing.stdout, listing.stdout)
    template = work / "tpl.md"
    template.write_text(good.read_text(encoding="utf-8").replace("<content>X</content>", "<content>{{transcript}}</content>"), encoding="utf-8")
    refused = cli("--cwd", str(work), "prompt", "save", str(template), "--name", "tpl", "--layout", "summarization", home=home)
    kept = cli("--cwd", str(work), "prompt", "save", str(template), "--name", "tpl", "--layout", "summarization", "--vars", "transcript", home=home)
    check("template saves only with its variables declared", refused.returncode != 0 and kept.returncode == 0
          and "vars: transcript" in (home / ".jtgp" / "prompts" / "tpl.md").read_text(encoding="utf-8"), refused.stdout + kept.stdout)
    weak_file = work / "weak.md"
    weak_file.write_text("<goal>g</goal>\nUse it.", encoding="utf-8")
    low = cli("--cwd", str(work), "prompt", "save", str(weak_file), "--name", "weak", home=home)
    forced = cli("--cwd", str(work), "prompt", "save", str(weak_file), "--name", "weak", "--force", "--notes", "draft", home=home)
    check("score under 90 needs --force", low.returncode != 0 and "below" in low.stdout and forced.returncode == 0, low.stdout + forced.stdout)
    injected = cli("--cwd", str(work), "prompt", "save", str(good), "--name", "inj", "--notes", "a\nversion: 99", home=home)
    check("newline in --notes is refused", injected.returncode != 0 and "single line" in injected.stdout, injected.stdout)
    repo = scratch / "repo"
    (repo / "sub" / "deep").mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    nested = cli("--cwd", str(repo / "sub" / "deep"), "prompt", "save", str(good), "--name", "cli", "--local", home=home)
    check("--local from a subfolder saves at the repo root and ignores .jtgp",
          nested.returncode == 0 and (repo / ".jtgp" / "prompts" / "cli.md").is_file()
          and ".jtgp/" in (repo / ".gitignore").read_text(encoding="utf-8")
          and subprocess.run(["git", "check-ignore", "-q", ".jtgp/prompts/cli.md"], cwd=repo).returncode == 0, nested.stdout)
    mono = scratch / "mono"
    engagement = mono / "sub" / "eng"
    (engagement / ".jtgp").mkdir(parents=True)
    (engagement / ".jtgp" / "config.json").write_text("{}", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=mono, check=True)
    inner = cli("--cwd", str(engagement), "prompt", "save", str(good), "--name", "cli", "--local", home=home)
    check("--local in an engagement inside a repo stays out of git",
          inner.returncode == 0 and (engagement / ".jtgp" / "prompts" / "cli.md").is_file()
          and subprocess.run(["git", "check-ignore", "-q", "sub/eng/.jtgp/prompts/cli.md"], cwd=mono).returncode == 0, inner.stdout)
    missing = cli("prompt", "lint", str(work / "nope.md"), home=home)
    check("missing file is a usage error, not a traceback", missing.returncode == 2 and "cannot read" in missing.stdout, missing.stdout + missing.stderr)
    deep_out = work / "a" / "b" / "p.md"
    made = cli("prompt", "new", "brainstorm", "--out", str(deep_out), home=home)
    check("new creates the output folder", made.returncode == 0 and deep_out.is_file(), made.stdout + made.stderr)
    bad_layout = cli("prompt", "lint", str(good), "--layout", "imagem", home=home)
    check("lint with an unknown layout is a usage error", bad_layout.returncode == 2, bad_layout.stdout)
    unknown = cli("prompt", "show", "nope", home=home)
    check("unknown layout is a usage error", unknown.returncode == 2 and "known:" in unknown.stdout, unknown.stdout)

failed = [name for name, ok in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} passed")
sys.exit(1 if failed else 0)
