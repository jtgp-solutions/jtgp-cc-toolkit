---
name: prompts
description: Prompt factory — build a production-ready prompt for any task (code, review, bot system prompt, subagent brief, extraction, classification, summary, research, copy, rewrite, decision, plan, brainstorm, teaching, eval rubric, SQL, UI, image, video) from 21 tested layouts, lint it, test it on a real input and save it to a versioned library; or diagnose and rewrite an existing prompt. Auto-invoke when the user says "fábrica de prompts", "prompt factory", "cria um prompt", "escreve um prompt", "melhora esse prompt", "revisa meu prompt", "system prompt para", "prompt para o Codex/GPT/Gemini/Midjourney", or pastes a prompt asking whether it is good.
---

# Skill: prompts (prompt factory)

References, read on demand, not all at once:
- `${CLAUDE_PLUGIN_ROOT}/reference/prompts/README.md` — which layout for which task
- `${CLAUDE_PLUGIN_ROOT}/reference/prompts/anatomy.md` — skeleton, twelve rules, checklist, model notes
- `${CLAUDE_PLUGIN_ROOT}/reference/prompts/layouts/<name>.md` — the chosen layout
- `${CLAUDE_PLUGIN_ROOT}/reference/prompts/discovery.md` — the evidence, when the user asks why

Works with or without `.jtgp/config.json`. With it, talk in `lang_terminal`; without it, in the user's language. The prompt itself is written in the language of its final use (ask only if unclear); XML tag names stay in English.

## Mode A — build a new prompt

1. **Route.** From the request, pick the layout with the table in `README.md`. A task mixing two types uses the layout of its output. Say the choice in one line ("Layout: `analysis-decision`").
2. **Intake.** Read the layout's **Intake** line. Fill what the conversation, the repository or the files already answer. Ask only for what is missing and changes the prompt, at most 3 questions in one AskUserQuestion call; for the rest, assume and list the assumption.
3. **Fill.** `jtgp prompt new <layout> --out <file>` gives the skeleton. Replace every `{{placeholder}}` with specific content; delete blocks that do not apply instead of leaving them empty. When the user is building a template, keep the per-run variables (the `<input>` of each call) as `{{name}}` and declare them in every lint and save with `--vars name1,name2`; any other placeholder is an error.
4. **Apply the anatomy.** Check the result against the twelve rules in `anatomy.md`: reasons attached to rules, positive phrasing, no caps-lock emphasis, material on top and ask at the end, 3 to 5 diverse examples or none, exact output format, done criteria, an exit for missing information. Apply the **Model notes** for the target model.
5. **Lint.** `jtgp prompt lint <file> --layout <layout> [--vars ...]`. Always pass `--layout`: it picks the right profile (an image prompt is not judged for `<goal>`). Fix every error and warning; fix infos unless there is a reason not to (say it). Target: `ok` and score ≥ 90; `save` refuses less unless `--force` with the reason in `--notes`.
6. **Test.** For text prompts, run it once on a real or realistic input in a fresh context (Agent tool, general-purpose, the filled prompt as the whole brief) and read the output against `<done_when>`. Revise the prompt for each gap and run again, at most 2 rounds. Skip for image and video model prompts; say they were not executed.
7. **Deliver.** The final prompt in one code block, then: layout, target model, assumptions, test result in one line, variables to fill per run. Offer to save.
8. **Save** (when the user agrees or asked for the library):
   `jtgp prompt save <file> --name <slug> --layout <layout> --model <model-id> [--vars ...] [--local] [--notes "..."]`.
   Use `--local` (`.jtgp/prompts` at the workspace root; `save` adds `.jtgp/` to `.gitignore` if git does not ignore it yet) whenever the prompt carries client data, personal data, internal names or secrets; the global library (`~/.jtgp/prompts`) is for reusable, sanitized prompts only. Saving again under the same name bumps the version and keeps the previous one in `history/`.

## Mode B — improve an existing prompt

1. Identify the task type and its layout first.
2. Save the pasted prompt to a scratch file and run `jtgp prompt lint <file> --layout <layout>`; compare the prompt to the layout and the anatomy.
3. Report the diagnosis first: the 3 changes with the most impact, each with its reason (cite `discovery.md` when it is about format or position).
4. Rewrite it in the layout's structure, keeping every fact, constraint and example of the original. Lint, test as in Mode A step 6 when the user can provide an input, deliver the before/after scores (both linted with the same `--layout`) and the new prompt.

## Library

- `jtgp prompt library` lists saved prompts (local first, then global) with layout, version and model.
- Reusing a saved prompt: read it, fill the per-run variables, run.
- When a saved prompt fails on a new input, fix it in the library (new version) instead of patching a copy.

## Rules

- Never put credentials, client data or personal data in the global library or in any file that is committed.
- Facts inside a prompt (prices, laws, product rules) come from the user or a primary source; when the prompt depends on a fact that changes, put it in `<context>` or `<knowledge>` with its date so it is easy to update.
- Do not invent proof, testimonials or numbers to fill a copy prompt; leave `[FACT NEEDED: …]` and say so.
