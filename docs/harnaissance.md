# Mode 2: harnaissance as the app

[harnaissance](https://github.com/lucianodiisouza/harnaissance) is an open source (Apache-2.0 / MIT) orchestrator for coding agents with a web board. We run it **as is, from upstream, pinned to a build**. No fork, no Rust patches. jtgp-core talks to it only through its config file and its HTTP API.

## Install (Windows, no admin)

1. Rust, user scope, GNU toolchain:
   `rustup-init.exe -y --default-host x86_64-pc-windows-gnu --profile minimal --no-modify-path`
2. MinGW binutils (the GNU toolchain needs `dlltool`): extract [w64devkit](https://github.com/skeeto/w64devkit/releases) to `%USERPROFILE%\tools\w64devkit`.
3. w64devkit has no `libgcc_eh`. Create an empty one: `ar rcs %USERPROFILE%\tools\rust-shim\libgcc_eh.a`.
4. Build. Put w64devkit **after** Git's tools on PATH, because its busybox shadows `ls`, `sh` and others:
   ```bash
   export PATH="$HOME/.cargo/bin:$PATH:$HOME/tools/w64devkit/bin" RUSTFLAGS="-L $(cygpath -w ~/tools/rust-shim)"
   git clone https://github.com/lucianodiisouza/harnaissance && cd harnaissance
   cargo build --release --locked
   (cd web && npm ci && npm run build)
   cp target/release/harn.exe ~/.cargo/bin/ && rm -rf ~/.harn/web && cp -r web/dist ~/.harn/web
   ```
   Note the commit you built (`git rev-parse --short HEAD`): that is the pinned version.

macOS and Linux: `cargo install --git https://github.com/lucianodiisouza/harnaissance --rev <commit> harn`, then build `web/` the same way.

The "Update and restart" button only works when harn runs from its own source checkout. Running the copied binary keeps it pinned. To upgrade, rebuild at a new commit, then run `jtgp eval --compare` against the last baseline before switching.

## Wire a repository

```bash
jtgp harn init            # writes harn.toml from .jtgp/config.json, adds it to .git/info/exclude
jtgp harn serve           # http://127.0.0.1:7778 (Git's sh on PATH so checks run)
jtgp harn sync --register # first time: registers the repo on the board
```

The generated `harn.toml`:

- `checks`, `fixes`, `max_attempts` and `max_cost_usd` come from the engagement config: one definition of done for both modes.
- `[agent] extra_args = ["--strict-mcp-config"]`: agents start with zero MCP servers.
- `keep_env = ["CLAUDE_CONFIG_DIR"]`: harn strips every other `CLAUDE_*`. Without this the agent runs on the default profile.
- `sandbox = false` on Windows (harn's sandbox needs `sandbox-exec` or `bwrap`). Isolation there comes from strict MCP plus `allowed_tools`/`auto` mode.
- `[agents.jtgp]` carries the engagement conventions. `[agents.reviewer]` is adversarial and read-only.
- `[review] enabled = true`, `[autopilot] queue = false, plan = false, land = "review", push = "off"`. With `push = "auto"`, a Merge pressed in Review would reach the remote without a PR.
- The first check is `jtgp gate`. It reads the issue from the `harn/<slug>` branch and fails unless CONTEXT.md is `plan-approved` or later, so a card created or dragged into Ready by hand on the harn board never executes. The gate path points at the plugin install: re-run `jtgp harn init --force` after a plugin update.
- `jtgp harn sync` refuses to run when any of these locks is missing.

The neutral contract between a pipeline and harn (states, locks, column mapping, failure outcome) is [harn-contract.md](harn-contract.md).

## The flow

1. Spec, plan and critique run in **mode 1** with a person approving: `/jtgp:spec`, `/jtgp:plan`, `/jtgp:critique`, or `jtgp worker step N`.
2. A Ready card whose CONTEXT.md says `plan-approved` is sent by `jtgp harn sync` as `/jtgp-core:execute ISSUE`, on the `jtgp` profile, with `source = {kind: "jtgp", externalId: ISSUE}`.
3. harn runs it in its own worktree, then its checks and reviewer.
4. The next `jtgp harn sync` pulls the result back: Review → card in Review ("run /jtgp:verify"), or a draft PR when `autopilot.land = "pr"`. Failed → card Failed (blocked) with harn's error, plus a `harness_failure` event in `runs.jsonl`. Done → Done.

Run `sync` on a schedule if you want it hands-off, e.g. every 10 minutes with Task Scheduler or `/loop 10m jtgp harn sync`.

## Exposure

`harn serve` listens on `127.0.0.1`. Settings → auth offers a password with tokens, or proxy mode (Cloudflare Access / Tailscale). Expose it beyond localhost only behind one of them: anyone who reaches the port can start agents that run shell commands. With password auth on, give `jtgp harn sync` a token in `HARN_TOKEN`.
