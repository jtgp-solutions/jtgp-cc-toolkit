# Layout: subagent-brief

**Use for:** delegating to another agent (Agent tool, a worker, Codex, a teammate model) that starts with no context.
**Intake:** the goal; what is already known or ruled out; where to look; the scope boundary; what to return.

```xml
<goal>{{what_to_find_or_do}}, so that I can {{next_step_it_unblocks}}.</goal>

<known>
- Already ruled out: {{ruled_out}}
- Already true: {{facts}}
</known>

<where>Start at {{files_urls_or_docs}}. {{tools_to_use}}.</where>

<scope>Stay within {{boundary}}. Read-only / may edit {{paths}}.</scope>

<done_when>{{observable_condition_that_ends_the_task}}. If it cannot be reached, stop and report what blocked it.</done_when>

<return>
{{format}}, under {{n}} words: conclusion first, then the evidence (paths, lines, URLs), then what you could not verify.
</return>
```

**Notes**
- The brief is the only context the agent has: name files and decisions instead of saying "the usual place".
- Give the question, not your hypothesis; a subagent handed a hypothesis tends to confirm it.
- Ask for "what you could not verify" so confident mistakes surface.
