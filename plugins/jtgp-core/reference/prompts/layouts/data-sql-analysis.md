# Layout: data-sql-analysis

**Use for:** SQL queries, spreadsheet formulas, data analysis, dashboards, metrics definitions.
**Intake:** schema (tables, columns, types); the question in business terms; definitions of metrics; filters and period; engine or tool.

```xml
<schema>
{{DDL_or_table_list_with_columns_and_types}}
</schema>

<context>
- Engine: {{postgres_bigquery_excel}}
- Definitions: {{metric}} = {{definition}}; {{business_rules, e.g. exclude canceled}}
</context>

<goal>Answer: {{business_question}} for {{period}}.</goal>

<task>
State how you interpret the question in one line, then write the query, then explain how to check that the result is right (a sanity check with a known number).
</task>

<rules>If a column or rule needed to answer is not in <schema> or <context>, say which and do not invent it.</rules>

<done_when>The query runs on {{engine}} and the sanity check matches a number known to be right.</done_when>

<output_format>Interpretation · query in a code block · sanity check · assumptions.</output_format>
```

**Notes**
- The metric definition is where most wrong answers come from; write it out.
- Ask for the sanity check: it turns a plausible query into a verified one.
