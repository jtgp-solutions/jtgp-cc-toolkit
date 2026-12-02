---
name: board
description: Show and manage the engagement's card board (Backlog, Ready, Running, Review, Failed, Done) from the terminal — add cards, queue them, leave notes, read a card's history. Auto-invoke when the user says "board", "fila", "quadro", "add a card", or asks what is running, waiting or failed.
---

# Skill: board

The board lives in `.jtgp/board/` (one JSON per card, never committed). It is the queue for both modes:

- **Mode 1 (conducted):** you or the dev move cards and run each stage (`jtgp worker step N`, or the `/jtgp:*` skills in a session).
- **Mode 2 (app):** cards whose plan is approved are sent to the harnaissance board by `jtgp harn sync` for execution.

## Pipeline mode (ask first)

Unless this runs headless or the person already chose, propose mode 1 (conducted) or mode 2 (harnaissance app) for this card and wait for the answer. The rules for when each mode applies and how to recommend are in `${CLAUDE_PLUGIN_ROOT}/reference/pipeline-modes.md`. Ask when a card is added or when the person asks to move a card forward.

## Commands (plugin `bin/`, on the Bash PATH)

```bash
jtgp board                                   # columns, costs, last action, worker state
jtgp card add "Title" --details "..." --priority P1 [--issue ERP-12] [--parent N] [--epic] [--ready]
jtgp card move N ready|backlog|done          # manual moves only; the worker does the rest
jtgp card note N "message"                   # routed by column (see below)
jtgp card show N                             # details and history
jtgp card log N                              # tail of the agent's stream for the card
```

A card without `--issue` gets `{board_prefix}-{N}` as its issue ID, and its specs go to `{specs_root}/{that ID}/`.

## Where a note goes

| Column | Note |
|---|---|
| Backlog | Planner note: the spec is rewritten with it |
| Ready | Added to the card details |
| Review | Change request: back to Ready, continues on the same branch |
| Failed | Fix instruction: back to Ready, resumes the stage that stopped |

## Rules

- Epics never run; they close on their own when every child is done.
- Never move a card to `done` without the user saying the PR is merged.
- Show the board output to the user as is; it is already compact.
