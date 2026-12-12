# Layout: analysis-decision

**Use for:** comparing options, build vs buy, choosing a tool, pricing, go/no-go, ADRs.
**Intake:** the decision and who decides; options; criteria and their weights; constraints; data available; deadline.

```xml
<goal>Recommend one option for {{decision}}, for {{decider}}, by {{deadline}}.</goal>

<options>
<option name="{{a}}">{{description}}</option>
<option name="{{b}}">{{description}}</option>
</options>

<criteria>{{criterion}} (weight {{w}}), …</criteria>
<constraints>{{budget_time_team_rules}}</constraints>
<data>{{numbers_quotes_benchmarks}}</data>

<task>
Think it through before answering: test each option against each criterion with the data, find what would make the recommendation wrong, then decide.
</task>

<rules>When data for a criterion is missing, say so in that cell and state the assumption used.</rules>

<done_when>Every option is scored on every criterion with a reason, and the recommendation follows from the table.</done_when>

<output_format>
Recommendation in one sentence · comparison table (option × criterion, with the reason in each cell) · risks of the chosen option and how to reduce them · what would change the decision.
</output_format>
```

**Notes**
- "What would make it wrong" forces the counter-case and catches one-sided analyses.
- Money decisions: ask for net values (fees, taxes, refunds), not gross.
