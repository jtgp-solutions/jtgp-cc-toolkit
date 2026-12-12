# JTGP Claude Code Toolkit

A private, versioned plugin marketplace that standardizes spec-anchored development across multiple engineering engagements. Adapts to any engagement via interactive setup — install once, configure per workspace.

## Core idea

**Sessions are disposable. Specs are permanent.**

Context lives in files, not in a chat session. A living `SPEC.md` per issue is the source of truth — created before planning, kept current through implementation, synced to your knowledge base (Outline/Notion) if configured.

## Setup

Install the plugin, then run setup once per engagement workspace:

```
/plugin marketplace add jtgp-solutions/jtgp-cc-toolkit
/plugin install jtgp-core@jtgp
/jtgp:setup
```

Setup asks 26 questions covering: issue tracker, knowledge base, PR tool, language preferences (code, docs, terminal, commits, PR descriptions), code standards, test framework, branch conventions, and the executable definition of done (checks, attempts, cost cap). All answers are saved to `.jtgp/config.json` (git-ignored, stays local).

## The workflow

```
/jtgp:setup          → configure the engagement (once)
/jtgp:spec ISSUE-ID  → create the living spec (source of truth)
/jtgp:plan ISSUE-ID  → phased implementation plan from the spec
/jtgp:critique       → adversarial loop hardens the plan
/jtgp:execute        → autonomous implementation (stops at PR boundary)
/jtgp:verify         → evidence gate: PASS / CONCERNS / FAIL / WAIVED
                     → PR opened by human after PASS
```

Plus:

```
/jtgp:resume ISSUE-ID  → rebuild full context in a fresh session
/jtgp:review-pr N      → review a colleague's PR (isolated worktree)
/jtgp:learn            → capture a correction as a permanent rule
/jtgp:cleanup          → remove orphaned worktrees and stale branches
/jtgp:prompts          → prompt factory: build, lint, test and save a prompt for any task
```

## Prompt factory

`/jtgp:prompts` builds a prompt for any task from 21 layouts (code change, bug, review, bot system prompt, subagent brief, extraction, classification, summary, long-document Q&A, research, copy, rewrite, decision, plan, brainstorm, teaching, judge rubric, SQL, UI, image, video), all on one anatomy taken from the Anthropic, OpenAI and Google guides and the format research (`reference/prompts/discovery.md`). It lints the result, runs it once on a real input and saves it to a versioned library; it also diagnoses and rewrites an existing prompt.

```bash
jtgp prompt list | show NAME | new NAME --out FILE | lint FILE | save FILE --name N [--local] | library
```

Regression (no API cost, seconds): `python tests/prompts_regress.py`.

## What adapts per engagement

Everything in `.jtgp/config.json`:

| Category | Fields |
|---|---|
| Identity | engagement name, git email |
| Issue tracker | github / gitlab / jira / notion / linear / manual |
| Knowledge base | outline / notion / confluence / none |
| PR tool | gh / glab / manual |
| Languages | code, docs, terminal, commits, PR descriptions, PR reviews |
| Code standards | no-comments rule, code style, test framework, build tool |
| Conventions | branch pattern, commit convention |
| Definition of done | `checks`, `fixes`, `max_attempts`, `check_timeout_minutes`, `max_cost_usd` |

## Executable definition of done, run log and repository map

Ideas taken from open source agent orchestrators (harnaissance), adapted to an interactive, spec-anchored flow:

- **Checks loop.** `execute` runs the configured `checks` after every phase. On failure only the compressed errors of the failing command go back to the same `developer` agent, up to `max_attempts`; then it stops with `blocked-checks`. `verify` runs them fresh: a failing check is an automatic FAIL.
- **Run log and budget.** Every check attempt and every run's tokens and estimated cost (read from the session transcripts, priced by `reference/pricing.json`) go to `{specs_root}/{ISSUE-ID}/runs.jsonl`. `max_cost_usd` stops an issue with `blocked-budget`. `jtgp run summary --issue ID` prints the history.
- **Repository map.** `jtgp index` writes `.jtgp/index.md`: one line per file with its symbols (Java, Kotlin, TS/JS, Python, Go, Rust, C#, SQL), incremental by blob hash, capped at 32 KiB. Planner, developer, tester, critic and investigator read it instead of exploring with `ls`/`grep`.

`jtgp` ships in the plugin's `bin/` (on the Bash tool PATH while the plugin is enabled) and needs Python 3. A `SessionStart`/`UserPromptSubmit` hook writes each session's transcript path to `.jtgp/sessions/<session_id>.json`; `jtgp run` prices the session whose transcript was written most recently (the one calling it). Checks run in Git Bash on Windows (required) and `sh` elsewhere; a timed-out check has its whole process tree killed (a Job Object on Windows, a process group elsewhere; on Windows a process the check itself sends to the background with `&` can outlive it).

## Two ways to run the pipeline

Same contract in both: checks, cost caps and conventions come from `.jtgp/config.json`, and the same skills and agents do the work.

| | Mode 1 — conducted (default) | Mode 2 — app (harnaissance) |
|---|---|---|
| Who drives | You or the dev, stage by stage | The harn worker, from Ready |
| Where | Claude Code session (`/jtgp:*`) or terminal (`jtgp worker step N`, `jtgp board`) | Web board at `http://127.0.0.1:7778` |
| Stages | spec → plan → critique → execute → verify | execute only, on cards already `plan-approved` |
| Use for | Client engagements, real data, anything with a human gate | JTGP and personal projects; client cards only after approval |
| Merge | Never automatic | Never automatic (`land = review`, or a draft PR) |

```
jtgp card add "Title" --details "..." --ready     # board in the terminal (/jtgp:board)
jtgp worker step N | worker start [--once]        # headless stages (/jtgp:autopilot)
jtgp harn init | harn serve | harn sync           # hand approved cards to harnaissance
jtgp eval [--plugin-dir ...] | eval --compare A B # measure the pipeline (/jtgp:eval)
jtgp digest --print | digest --install 07:30      # morning digest (/jtgp:digest)
```

Headless agents start with `--strict-mcp-config` (zero MCP servers), so an overnight agent never reaches databases, trackers or chat tools. The worker drops the variables of the session that started it; harn keeps only the `CLAUDE_*` listed in `keep_env`. One executor per repository: never `jtgp worker` and `harn serve` on the same repo at once. harnaissance runs from upstream, pinned to a build; bump it only after `jtgp eval --compare` shows no regression. See [docs/harnaissance.md](docs/harnaissance.md).

Worker regression (fake agent, no API cost, about 3 min): `python tests/worker_regress.py`. Run it after any change to `board.py`, `worker.py` or `harnbridge.py`.

## Multi-engagement example

```
workspace/project1/    → /jtgp:setup → github + outline + gh + pt-br docs + java-spring
workspace/project2/     → /jtgp:setup → gitlab + outline + glab + pt-br docs + java-spring
workspace/project3/     → /jtgp:setup → notion + notion  + gh  + pt-br docs + react-ts
workspace/new-project/    → /jtgp:setup → any combination
```

## Components

- **skills/** — 16 workflow commands namespaced `/jtgp:*` (including `board`, `autopilot`, `eval`, `digest`, `prompts`)
- **agents/** — planner, critic, developer, tester, investigator, quality-gate (Opus for reasoning, Sonnet for execution, Fable as escalation)
- **reference/** — `model-matrix.md`: which model each agent runs on, when to escalate, and why effort comes before model; `pricing.json`: prices used for cost estimates; `prompts/`: the prompt factory (discovery, anatomy, 21 layouts)
- **hooks/** — git identity guard (reads from config), no-comments guard (respects config), spec-sync reminder, session pointer for cost tracking
- **bin/** — `jtgp`: `index`, `checks`, `run`, `board`, `card`, `worker`, `eval`, `digest`, `prompt`, `harn`
- **lib/** — `context.sh` loads config into env vars for hooks; `jtgp.py` (CLI), `board.py`, `worker.py`, `evals.py`, `digest.py`, `harnbridge.py`, `prompts.py`
- **evals/** (repo root) — `suite.json` and the `pedidos` fixture used to measure the plugin
- **templates/** — `SPEC.md`, `CONTEXT.md`, `config.json`

## Security

`.jtgp/config.json` is always git-ignored. It contains your corporate email and engagement-specific IDs — it must never be committed.
