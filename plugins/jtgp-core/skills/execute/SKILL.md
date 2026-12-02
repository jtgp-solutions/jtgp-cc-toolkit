---
name: execute
description: Autonomously implement an approved, hardened plan. Plan-to-bypass handoff — runs implementation, tests, and self-review without stopping for per-step confirmation, halting only at the PR boundary. Auto-invoke when the user says "execute" or "build it" on an issue with an approved plan.
---

# Skill: execute

## Preconditions

Read `.jtgp/config.json`. Read PLAN.md and CONTEXT.md.
CONTEXT.md status must be `plan-approved`. If not, redirect to `/jtgp:critique {ISSUE-ID}`.
Exception, a resume: when the prompt says "This is a resume" (status `verified`, `blocked-checks` or `blocked-budget`) and carries messages from the card owner, continue on the same branch and worktree, apply the messages, and run from the phase they touch. `in-progress` also continues where it stopped.

Language for code: `lang_code`.
Language for terminal: `lang_terminal`.
Language for commit messages: `lang_commit_messages`.
No-comments rule: `code_no_comments` — if true, code carries zero inline comments.
Test framework: `test_framework`.
Build tool: `build_tool`.
Branch pattern: `branch_pattern`.
Commit convention: `commit_convention`.
Definition of done: `checks` (ordered commands), `fixes` (run before checks, failures ignored), `max_attempts` (default 3), `max_cost_usd` (0 = no cap).

If `checks` is empty, stop and redirect to `/jtgp:setup --update`: execution without an executable definition of done is not allowed.

## Pipeline mode (ask first)

Unless this runs headless or the person already chose, propose mode 1 (conducted) or mode 2 (harnaissance app) for this card and wait for the answer. The rules for when each mode applies and how to recommend are in `${CLAUDE_PLUGIN_ROOT}/reference/pipeline-modes.md`. If the person picks mode 2, do not implement here. Run `jtgp harn sync` and report the harn card instead.

## Worktree setup

Create a worktree named for the issue under `{worktrees_root}/{ISSUE-ID}/` using the branch pattern from config. Never implement from a branch belonging to another issue.

## Run log and budget

The `jtgp` command ships in the plugin's `bin/` and is on the Bash PATH (fallback: `${CLAUDE_PLUGIN_ROOT}/bin/jtgp`).

```bash
jtgp run start --issue {ISSUE-ID} --phase execute
```

Exit code 3 means the issue already spent `max_cost_usd`: stop, set CONTEXT.md status to `blocked-budget`, report the spend and ask the user to raise the cap or waive it.
Every event goes to `{specs_root}/{ISSUE-ID}/runs.jsonl` (checks, attempts, tokens, estimated cost). It is the issue's history and the raw material for future evals.

## Repository map

Before the first phase, build the map once and hand it to every agent instead of letting them explore with `ls`, `find` and `grep`:

```bash
jtgp index --repo {worktree}
```

It prints the `map` path (for a worktree, under the main repo's `.jtgp/maps/`, never inside the worktree, so it cannot leak into a commit). Pass that file to `developer`, `tester` and `critic` as part of their context. The update is incremental (blob hash, working-tree hash for modified files), so re-running after a phase is cheap.

## Implementation rules

- Implement p0 and p1 items only. p2 requires explicit opt-in.
- Code identifiers, class names, method names: `lang_code`.
- Zero inline comments if `code_no_comments` is true.
- Use TodoWrite to track each phase.
- Delegate implementation to `developer` agent. Delegate tests to `tester` agent. Run both in parallel when the signature is stable.
- Model selection follows `reference/model-matrix.md`. Agents run on their frontmatter default; override `developer` to `fable` at effort `xhigh` only for a full autonomous run on a large or high-blast-radius issue.
- After each phase, run the checks loop below, then update CONTEXT.md.

## Checks loop (executable definition of done)

After each phase, from the main session:

```bash
jtgp checks --issue {ISSUE-ID} --phase {N} --workdir {worktree}
```

Run it with the Bash tool's `timeout` set to `600000`. If the suite can take longer than ~9 minutes (full Maven/Gradle builds, integration tests), run it with `run_in_background: true` and wait for the completion notification instead; the JSON is in the task output and in `runs.jsonl`. Never let the Bash tool kill it: a killed run leaves no exit code to decide on.

The attempt number is derived from `runs.jsonl` (transient failures do not count; a pass resets it). The JSON carries `attempt`, `max_attempts`, `kind` and `exhausted`.

- Exit 0: the phase is done. Commit it on the issue branch (one verified commit per phase).
- Exit 1 with `kind: "transient"` (network, registry, rate limit, lock file): wait about a minute and run the checks again without involving the developer (it does not consume an attempt). Two transient failures in a row on the same check: treat it as `real`.
- Exit 1 with `kind: "timeout"`: the check hung (`check_timeout_minutes`). Treat as `real`, but tell the developer it timed out, since a hang usually means a deadlock or a waiting prompt, not a wrong assertion.
- Exit 1 with `kind: "real"`: send the `developer` that wrote the phase **only** the JSON `errors` field and the `failed_check`, by continuing the same agent (SendMessage), never a fresh one and never the whole log. Then run the checks again.
- `exhausted: true` (the phase used `max_attempts` real attempts): stop. Leave the changes uncommitted in the worktree, set CONTEXT.md status to `blocked-checks` with the last compressed errors, and report. Do not move to the next phase.
- After each attempt, `jtgp run cost --issue {ISSUE-ID}`. Exit 3 = cap reached: stop the same way with status `blocked-budget`.

"Tests pass on my machine" from an agent is not a passed check. Only the command's exit code counts.

## Self-review before declaring done

1. Dispatch `critic` against the actual diff — not the plan.
2. Dispatch `tester` to confirm p0/p1 edge case coverage.
3. Address blocking and major findings. Log minor ones.

## Keep the spec alive

Update `SPEC.md` wherever the implementation diverged from the original. The spec must always describe the real, current state.

## Commit

Use `commit_convention` format. Language: `lang_commit_messages`.
The commit message must not mention Claude, AI, or any AI tool.

## Stop at PR boundary

Do not open the PR. Close the run log and set CONTEXT.md status to `awaiting-verification`:

```bash
jtgp run end --issue {ISSUE-ID} --status done
```

On any stop (`blocked-checks`, `blocked-budget`, ambiguity), close it with that status instead.

Before any `gh` command (push, pr create, pr view), if `gh_user` is set in config:
```bash
gh auth switch --user {gh_user}
```
This ensures the correct GitHub account is active for this engagement, regardless of what other sessions may have switched to.

Report phases completed, files changed, test results, and the output of `jtgp run summary --issue {ISSUE-ID}` (check attempts per phase, tokens, estimated cost against the cap).
Direct the user to `/jtgp:verify {ISSUE-ID}`.
