---
name: plan
description: Produce an implementation plan from an existing living spec. Reads the spec, dispatches the planner agent, and writes a phased file-level plan with edge cases classified p0/p1/p2. Auto-invoke after a spec exists and the user says "plan" or asks how to implement the issue.
---

# Skill: plan

## Preconditions

Read `.jtgp/config.json`. If missing, redirect to `/jtgp:setup`.

Read `{specs_root}/{ISSUE-ID}/SPEC.md`. If missing, redirect to `/jtgp:spec {ISSUE-ID}`.

Language for plan content: `lang_docs`. Language for terminal messages: `lang_terminal`.

## Pipeline mode (ask first)

Unless this runs headless or the person already chose, propose mode 1 (conducted) or mode 2 (harnaissance app) for this card and wait for the answer. The rules for when each mode applies and how to recommend are in `${CLAUDE_PLUGIN_ROOT}/reference/pipeline-modes.md`. Only mode 1 exists before `plan-approved`.

## Repository map

Run `jtgp run start --issue {ISSUE-ID} --phase plan` and `jtgp index` (plugin `bin/`, on the Bash PATH), then pass the printed `map` file to the planner. Close with `jtgp run end --issue {ISSUE-ID} --status done` after writing PLAN.md, so planning spend counts against `max_cost_usd`. It lists every file with its symbols, so the planner names files without exploring the repo.

## Dispatch

Delegate to the `planner` agent with the spec content, the repository map, code style, test framework, build tool and the configured `checks` from config as context. The planner is model-intensive — this is where plan quality is determined. It runs on `opus` at high effort; see `reference/model-matrix.md` before changing that.

## Plan structure

- **Approach** — chosen technical approach traced to the spec
- **Phases** — ordered, each independently testable and expected to pass the configured `checks` at its end
- **Files impacted** — explicit list with role of each file
- **Edge cases** — each marked p0/p1/p2, traced to spec evidence
- **Risks** — what could break, rollback for `large` sizing
- **Out of scope** — YAGNI items carried from the spec

## Priority classification

- **p0** — must ship, blocks the feature
- **p1** — should ship, materially improves quality
- **p2** — nice to have, requires explicit opt-in

Implementation focuses on p0 and p1 only.

## Output

Write `{specs_root}/{ISSUE-ID}/PLAN.md`.
Update CONTEXT.md status to `plan-draft`.

Direct the user to `/jtgp:critique {ISSUE-ID}`. Do not skip critique for medium or large sizing.
