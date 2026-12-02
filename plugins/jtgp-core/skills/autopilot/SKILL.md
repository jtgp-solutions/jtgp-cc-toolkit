---
name: autopilot
description: Run the card pipeline headless — one stage at a time (conducted mode) or as a worker that takes Ready cards through spec, plan, critique, execute and verify with budgets, timeouts and usage-limit backoff; or hand approved cards to the harnaissance app. Auto-invoke when the user says "autopilot", "worker", "esteira", "roda a fila", "run overnight" or "harn".
---

# Skill: autopilot

Read `.jtgp/config.json`. The `autopilot` block (all optional):

```json
"autopilot": {
  "queue": false,              "plan": false,             "land": "review",
  "max_parallel": 1,           "budget_24h_usd": 0,       "stage_timeout_minutes": 60,
  "idle_minutes": 15,          "permission_mode": "auto", "model": null,
  "strict_mcp": true,          "plugin_dir": null,        "keep_env": ["CLAUDE_CONFIG_DIR"],
  "allowed_tools": []
}
```

- `queue`: new cards go straight to Ready. `plan`: when Ready runs dry, take the top untouched Backlog card. Keep both **false** on client engagements: spec and plan approval stay with a person.
- `land`: `review` (default, stops for a person) or `pr` (push the branch and open a **draft** PR with `pr-description.md`). Never merges.
- `strict_mcp` true: headless agents start with **zero MCP servers**, so they never reach databases, trackers or chat tools.
- `keep_env`: in mode 2, the only `CLAUDE_*` variables harn passes to agents; keep `CLAUDE_CONFIG_DIR`, or the agent runs on the default profile. The worker (mode 1) drops only the variables tied to the current session (`CLAUDE_CODE_SESSION_ID`, `CLAUDECODE` and similar), so `CLAUDE_CODE_GIT_BASH_PATH`, Bedrock and Vertex settings still reach the agent.

## Two modes

**Mode 1 — conducted (default).** The person drives:

```bash
jtgp worker step N          # run only the card's next stage; the card stops in Review (Failed if blocked)
jtgp worker start --once    # drain Ready, then exit
jtgp worker start           # keep running (poll every 15 s); Ctrl+C to stop
jtgp worker pause|resume|status
```

To let the worker carry a stepped card on, move it to Ready. Moving a Running card to Failed (`jtgp card move N failed`) stops its agent within seconds.

Stages follow CONTEXT.md status: none → spec → plan → critique → execute → verify → land. Each stage is a fresh headless `claude -p "/jtgp-core:<stage> <ISSUE>"` with an autonomy prompt: the agent never asks, records assumptions in SPEC.md, or stops with `needs-input`. A stage that ends without moving the status fails the card.

When asked to start the worker from a session, run it with `run_in_background: true` and report what `jtgp board` shows. Never start a second worker; the lock file refuses it.

**Mode 2 — app (harnaissance, upstream, pinned).** Execution only, after spec and plan were approved in mode 1:

```bash
jtgp harn init [--repo PATH] [--plugin-dir PATH]   # harn.toml from config, excluded from git
jtgp harn serve                                    # board at http://127.0.0.1:7778
jtgp harn sync [--register]                        # send plan-approved Ready cards; pull results back
```

The generated `harn.toml` keeps `--strict-mcp-config` and `CLAUDE_CONFIG_DIR`, turns the reviewer on, sets `push = "off"` and leaves `queue`, `plan` and merge off; its first check is `jtgp gate`, so a card that skipped spec and plan cannot execute. `sync` refuses to run if any lock is missing (contract: `docs/harn-contract.md`). Cards arrive in harn as `/jtgp-core:execute ISSUE` on the `jtgp` profile; harn's checks and reviewer run on top. With `land = "pr"`, `sync` opens the draft PR when the card reaches Review.

One executor per repository: never run `jtgp worker` and `harn serve` on the same repo at once. Bump the pinned harn build only after `jtgp eval --compare` shows no regression.

## Limits that keep it safe to leave running

- `max_cost_usd` per card (passed as `--max-budget-usd` to each stage) and `budget_24h_usd` across cards.
- Usage limit: the card goes back to Ready and the worker waits 15, 30, then 60 min (`jtgp worker resume` clears it).
- `stage_timeout_minutes` and `idle_minutes` kill the agent's whole process tree.
- If the worker stops mid-card, its agents die with it (Windows: even when the worker is killed hard; macOS/Linux: on Ctrl+C or SIGTERM) and the card goes to Failed (or Ready when `queue` is on).
- A stage killed by a timeout is still charged, from the tokens it streamed (`estimated: true` in `runs.jsonl`).
- A note on a Failed or Review card sends it back to Ready; the next run resumes with `execute` on the same branch and passes the note along.
- `land = pr` pushes only an existing, non-protected branch named in CONTEXT.md, from the repository root.

Report with `jtgp board` and `jtgp digest --print`.
