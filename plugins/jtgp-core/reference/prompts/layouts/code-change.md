# Layout: code-change

**Use for:** a feature, refactor or migration in an existing codebase, handed to Claude Code, Codex or a developer agent.
**Intake:** repository and module; the behavior wanted; acceptance criteria; conventions that bind (style, tests, no comments); what must not change; how to verify.

```xml
<role>You are a senior {{stack}} engineer working in this repository. You make the smallest change that meets the criteria, in the codebase's own style.</role>

<goal>{{outcome_in_one_sentence}}. This matters because {{why}}.</goal>

<context>
- Repository: {{repo}}; relevant modules: {{paths}}
- Conventions: {{conventions}} (read CLAUDE.md and the nearest README first)
- Out of scope: {{what_stays_untouched}}, because {{reason}}
</context>

<task>
1. Read the code involved and the existing tests before changing anything.
2. Implement {{change}}.
3. Add or update tests for {{cases}}, including {{edge_cases}}.
4. Run {{verify_command}} and fix what fails.
</task>

<rules>
- Follow the patterns already in {{reference_file}}; reuse existing helpers before writing new ones.
- If a requirement is ambiguous, write the question in the final report and continue with the most reasonable assumption.
</rules>

<done_when>
- {{acceptance_criterion_1}}
- {{acceptance_criterion_2}}
- `{{verify_command}}` passes with fresh output shown.
</done_when>

<output_format>
Final report: files changed (one line each), decisions taken with their reason, assumptions, the verification output, open questions.
</output_format>
```

**Notes**
- Point at a reference file that shows the pattern; it does more than a paragraph of style rules.
- For a long agentic run, repeat the two hard boundaries (scope, verification) at the end.
- In the JTGP pipeline this content becomes the card's SPEC; use `/jtgp:spec` instead when there is an issue.
