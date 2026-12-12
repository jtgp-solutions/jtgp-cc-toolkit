# Prompt factory

Ready-made prompt layouts for any task, built on one anatomy and checked by a linter.

- `discovery.md` — what the vendor guides and the research say about prompt format, with sources
- `anatomy.md` — the canonical skeleton, twelve rules and the pre-ship checklist
- `layouts/` — one file per task type: when to use, intake questions, the skeleton with `{{placeholders}}`, notes

## Which layout

| Task | Layout |
|---|---|
| Implement a feature, refactor, migrate | `code-change` |
| Find the cause of a bug | `bug-investigation` |
| Review a diff or PR | `code-review` |
| System prompt for a bot or product agent | `agent-system-prompt` |
| Hand a task to another agent | `subagent-brief` |
| Pull fields into JSON or a table | `extraction-structured` |
| Tag or route items into fixed classes | `classification-routing` |
| Summarize meetings, threads, documents | `summarization` |
| Answer questions over long documents | `long-document-qa` |
| Research with sources | `research-report` |
| Posts, emails, ads, landing copy | `writing-copy` |
| Revise, shorten, change tone, translate | `editing-rewrite` |
| Compare options and recommend | `analysis-decision` |
| Spec, project plan, roadmap | `planning-spec` |
| Generate ideas | `brainstorm` |
| Explain or teach a concept | `teaching-explainer` |
| Grade outputs, evals, LLM-as-judge | `judge-rubric` |
| SQL, spreadsheets, metrics | `data-sql-analysis` |
| Screens, sites, components | `ui-design` |
| Image model prompts | `image-generation` |
| Video prompts, motion, storyboards | `video-motion` |
| Anything else | the skeleton in `anatomy.md` |

A task that mixes two types uses the layout of its output: a research task whose deliverable is a decision uses `analysis-decision`, with the research scope from `research-report` folded into `<context>`.

## CLI

```bash
jtgp prompt list                         # layouts with their use
jtgp prompt show code-review             # the whole layout
jtgp prompt new code-review --out p.md   # the skeleton only, to fill
jtgp prompt lint p.md --layout code-review   # mechanical checks from the checklist
jtgp prompt save p.md --name pr-review-java --layout code-review --model claude-opus-5-5 [--vars diff] [--local]
jtgp prompt library                      # saved prompts
```

The library lives in `~/.jtgp/prompts` (reusable everywhere) or, with `--local`, in `.jtgp/prompts` at the workspace root (`save` makes sure git ignores it). Prompts carrying client or personal data go to `--local` only.

`lint` and `save` treat `{{name}}` as an error, inside code blocks too, unless it is declared with `--vars` (a template filled on each run); `${{ ... }}` (GitHub Actions) is ignored. Tags inside code blocks are not checked for balance. `save` refuses a score under 90 unless `--force`. Saving under an existing name bumps the version and keeps the previous one in `history/`.
