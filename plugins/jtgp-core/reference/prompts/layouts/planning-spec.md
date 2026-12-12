# Layout: planning-spec

**Use for:** turning an idea into a spec, a project plan, a roadmap, a sprint, an implementation plan.
**Intake:** the goal and why; users; constraints; what exists; deadline; how success is measured.

```xml
<goal>Plan {{initiative}} so that {{outcome}} by {{date}}.</goal>

<context>
- Users: {{who}}; problem: {{pain}}
- Already exists: {{assets_code_tools}}
- Constraints: {{budget_people_rules}}
</context>

<task>
Ask up to {{n}} questions first if anything blocks a sound plan; otherwise state assumptions and plan.
Break the work into phases that each deliver something usable; give each phase its acceptance criteria and its risks.
</task>

<done_when>Every phase has a deliverable, acceptance criteria and an owner; assumptions are listed.</done_when>

<output_format>
Scope (in / out) · phases (deliverable, acceptance criteria, effort, dependencies) · risks with mitigation · first action tomorrow.
</output_format>
```

**Notes**
- "Each phase delivers something usable" avoids plans whose value arrives only at the end.
- For JTGP code work, `/jtgp:spec` and `/jtgp:plan` already apply this layout.
