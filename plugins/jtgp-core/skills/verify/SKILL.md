---
name: verify
description: Verification gate requiring fresh runtime evidence before PR. Dispatches the quality-gate agent which assigns PASS / CONCERNS / FAIL / WAIVED. Never accepts "should work" — demands proof of actual execution. Auto-invoke after execution completes.
---

# Skill: verify

## Preconditions

Read `.jtgp/config.json`.
Read CONTEXT.md (status should be `awaiting-verification`) and PLAN.md.

Language for verification report: `lang_docs`.
Language for terminal messages: `lang_terminal`.
Build tool from config: used to run the test suite.

If `gh_user` is set in config and `pr_tool` is `gh`, run before any `gh` command:
```bash
gh auth switch --user {gh_user}
```

## Executable definition of done

Run the configured checks fresh in the issue worktree before dispatching the gate:

```bash
jtgp run start --issue {ISSUE-ID} --phase verify
jtgp checks --issue {ISSUE-ID} --phase verify --workdir {worktree}
```

Same Bash rules as in `execute`: `timeout: 600000`, or `run_in_background: true` for suites longer than ~9 minutes. Close the run with `jtgp run end --issue {ISSUE-ID} --status {verdict}` after the gate, so verification spend counts against `max_cost_usd`.

A non-zero exit is an automatic **FAIL** (it cannot be WAIVED without the user naming the failing check). Hand the JSON output to `quality-gate` as evidence. Missing `checks` in config: redirect to `/jtgp:setup --update`.

## Evidence requirement

Beyond the checks, for every p0 and p1 acceptance item, require fresh runtime evidence:
- Tests actually run with output captured.
- The relevant code path exercised — a real request/response, log line, or command output.
- If the issue was a bug fix, the original reproduction no longer reproduces.

"Should work" is not evidence.

## Quality gate

Dispatch the `quality-gate` agent. It assigns:
- **PASS** — all p0/p1 items evidenced, conventions met, nothing blocking. Cleared for PR.
- **CONCERNS** — works and evidenced, but non-blocking issues noted. Cleared for PR with concerns logged in the PR description.
- **FAIL** — a p0/p1 item lacks evidence or a blocking issue exists. Returns to `/jtgp:execute`.
- **WAIVED** — a known issue consciously accepted by the user. Requires explicit confirmation and a recorded reason. Cleared for PR.

## KB sync on close

If `kb_sync_on_close` is true and a KB provider is configured:
- Push the final SPEC.md and VERIFICATION.md to the KB space.
- Best-effort: proceed if the MCP call fails.

## Output

Write `{specs_root}/{ISSUE-ID}/VERIFICATION.md`, including the checks result and the output of `jtgp run summary --issue {ISSUE-ID}` (attempts, tokens, estimated cost).
Update CONTEXT.md status: `verified` on PASS/CONCERNS/WAIVED, back to `in-progress` on FAIL.

On PASS/CONCERNS/WAIVED:
- Generate PR description draft in `{specs_root}/{ISSUE-ID}/pr-description.md`.
- Language for PR description: `lang_pr_description`.
- Tell the user the issue is ready — the PR is theirs to open and approve.

On FAIL: list exactly what lacks evidence and route back.
