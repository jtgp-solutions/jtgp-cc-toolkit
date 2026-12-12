# Layout: brainstorm

**Use for:** ideas for names, products, content, campaigns, features, solutions to a problem.
**Intake:** the problem; who it is for; constraints; what has been tried or rejected; how ideas will be judged.

```xml
<goal>Generate ideas for {{problem}} for {{audience}}.</goal>

<context>
- Constraints: {{constraints}}
- Already tried or rejected: {{rejected}} (because {{why}})
- Judged by: {{criteria}}
</context>

<task>
Produce {{n}} ideas spread across different approaches: {{axes, e.g. cheap/expensive, digital/physical, safe/bold}}. Then pick the best 3 against the criteria.
</task>

<rules>If the constraints rule out every approach, say so and name the constraint to relax, with the reason.</rules>

<done_when>{{n}} ideas across at least {{k}} approaches, none from the rejected list, and a test for each of the top 3.</done_when>

<output_format>
Ideas grouped by approach, one line each · top 3 with why, the cheapest way to test each, and its main risk.
</output_format>
```

**Notes**
- Name the axes; otherwise ideas cluster around the most obvious one.
- Rejected ideas with reasons stop the model from proposing them again.
