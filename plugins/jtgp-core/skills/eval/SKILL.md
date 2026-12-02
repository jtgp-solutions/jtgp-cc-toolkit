---
name: eval
description: Measure the pipeline against a fixed suite of tasks — pass rate, check attempts, tokens, cost and time per case — and compare two runs to catch regressions in the plugin, the models or the harn version. Auto-invoke when the user says "eval", "benchmark the plugin", "did this change make it worse", or before bumping the pinned harn version.
---

# Skill: eval

A suite is JSON (default `evals/suite.json`):

```json
{
  "config": { "checks": ["node --test"], "max_cost_usd": 4 },
  "cases": [
    { "name": "unique-name", "fixture": "fixtures/pedidos", "title": "...", "task": "..." },
    { "name": "other", "repo": "../some-repo", "base": "05061bf", "task": "...", "checks": ["mvn -q verify"] }
  ]
}
```

`config` takes the same keys as `.jtgp/config.json`. `fixture` copies a folder into a fresh git repo; `repo` + `base` clones a repository at a revision. Each case runs as a card through every stage headless (as `jtgp worker` does), then the checks run once more on the result.

```bash
jtgp eval [--suite FILE] [--case NAME]... [--plugin-dir PATH] [--keep]
jtgp eval --compare BASELINE.jsonl CANDIDATE.jsonl
```

- `--plugin-dir plugins/jtgp-core` measures the plugin on the current branch instead of the installed one.
- Results append to `.jtgp/evals/<ms>.jsonl`, one line per case. Exit 1 if any case did not pass.
- `--compare` prints pass, attempts, cost and time per case, and exits 1 on any regression (passed before, fails now).

Runs cost real money: say roughly how many cases and stages before starting a full suite, and run long suites with `run_in_background: true`.

Gate rule: bump the pinned harn version, or merge a plugin change that touches skills or agents, only after `--compare` shows no regression.
