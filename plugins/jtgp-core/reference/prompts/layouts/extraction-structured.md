# Layout: extraction-structured

**Use for:** pulling fields from text, PDFs, emails, receipts, transcripts into JSON or a table.
**Intake:** source documents; target schema with types; how to handle missing, ambiguous or repeated values; volume.

```xml
<documents>
<document index="1"><source>{{name}}</source><content>{{text}}</content></document>
</documents>

<goal>Extract {{entity}} from each document into the schema below, for {{downstream_use}}.</goal>

<schema>
{
  "{{field}}": "{{type}} — {{definition_and_format, e.g. ISO date}}",
  "{{field_2}}": "{{type}} | null",
  "source": "integer — index of the source document",
  "uncertain": "string[] — names of fields whose value is a best guess"
}
</schema>

<rules>
- Copy values as written in the source; normalize only {{fields_to_normalize}} to {{format}}.
- When a field is absent, use null; when it is ambiguous, use the most likely value and add the field name to "uncertain".
- One object per {{unit}}; keep the source document index in "source".
</rules>

<examples>
<example><input>{{short_source}}</input><output>{{expected_json}}</output></example>
<example><input>{{source_with_missing_field}}</input><output>{{json_with_null}}</output></example>
<example><input>{{source_with_ambiguous_value}}</input><output>{{json_with_uncertain}}</output></example>
</examples>

<done_when>Every {{unit}} in the documents has one object, and every value can be found in its source.</done_when>

<output_format>A JSON array only, valid against the schema.</output_format>
```

**Notes**
- With the API, prefer structured outputs / a tool schema to guarantee valid JSON; keep the field definitions in the prompt anyway.
- If a field needs judgment (category, sentiment), let the model reason in a `reasoning` field placed before the answer field.
