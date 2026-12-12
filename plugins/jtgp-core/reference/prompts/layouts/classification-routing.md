# Layout: classification-routing

**Use for:** tagging messages, tickets, transactions or leads into a fixed set of classes; routing to a queue or agent.
**Intake:** the classes with definitions; borderline cases; what to do with "none"; confidence needs; volume and cost.

```xml
<goal>Classify each {{item}} into one of the categories below, so that {{downstream_action}}.</goal>

<categories>
<category name="{{name}}">{{definition}}. Includes {{typical}}. Excludes {{look_alike}} (that is {{other_name}}).</category>
<category name="other">Nothing above fits.</category>
</categories>

<rules>When the item is ambiguous between two categories, pick the closer one, set confidence to low and name the other in the reason.</rules>

<done_when>The category is one of the names above, exactly as written.</done_when>

<examples>
<example><input>{{clear_case}}</input><output>{"category": "{{category}}", "confidence": "high", "reason": "{{reason}}"}</output></example>
<example><input>{{borderline_case}}</input><output>{"category": "{{category}}", "confidence": "low", "reason": "{{reason_naming_the_other_category}}"}</output></example>
<example><input>{{none_case}}</input><output>{"category": "other", "confidence": "medium", "reason": "{{reason}}"}</output></example>
</examples>

<input>{{item_text}}</input>

<output_format>{"category": "...", "confidence": "high|medium|low", "reason": "one sentence"}</output_format>
```

**Notes**
- The "Excludes" line per category is where accuracy comes from; borderline examples matter more than easy ones.
- For high volume, a small model (Haiku class) with this layout is usually enough; measure on 30 labeled items first.
- Put the static part (categories, examples) first so it caches; the item goes last.
