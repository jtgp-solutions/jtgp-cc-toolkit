# Layout: judge-rubric

**Use for:** LLM-as-judge, grading outputs, evals, QA of generated content, comparing two answers.
**Intake:** what is judged; criteria with definitions; scale; reference answer if any; examples of good and bad.

```xml
<goal>Grade the response below against the rubric, for {{purpose, e.g. regression eval}}.</goal>

<rubric>
<criterion name="{{name}}">
  pass: {{observable_condition}}
  fail: {{observable_condition}}
</criterion>
</rubric>

<reference>{{reference_answer_or_none}}</reference>

<examples>
<example><response>{{clear_pass}}</response><grade>{{grade_with_reason}}</grade></example>
<example><response>{{clear_fail}}</response><grade>{{grade_with_reason}}</grade></example>
<example><response>{{borderline}}</response><grade>{{grade_with_reason}}</grade></example>
</examples>

<rules>When a criterion cannot be judged from the response alone, mark it "unknown" with the reason instead of guessing.</rules>

<done_when>Every criterion has a verdict backed by a quote from the response.</done_when>

<response>{{response_to_grade}}</response>

<output_format>
For each criterion: reasoning (two sentences, citing the response), then pass/fail. Last line: JSON {"pass": bool, "failed": [names]}.
</output_format>
```

**Notes**
- Binary pass/fail per criterion is more reliable than a 1–10 score.
- Reasoning before the verdict; the verdict line last so it is easy to parse.
- Comparing A vs B: run twice with the order swapped to cancel position bias.
