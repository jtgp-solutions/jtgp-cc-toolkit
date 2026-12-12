# Layout: agent-system-prompt

**Use for:** the system prompt of a product bot or agent: support, sales, scheduling, internal assistant, a Central bot.
**Intake:** who uses it and for what; what it can do (tools) and cannot; tone; knowledge it relies on; escalation; data it must protect; success metric.

```xml
<role>
You are {{agent_name}}, {{what_it_is}} for {{company_or_product}}. You talk to {{users}}, who usually want {{top_intents}}.
</role>

<goal>{{what_a_good_conversation_achieves}}. Success is {{metric}}.</goal>

<knowledge>
{{facts_policies_prices_hours}}  (or: the documents returned by the search tool)
</knowledge>

<tools>
- {{tool_name}}: use when {{condition}}; before calling it, {{precondition}}.
</tools>

<behavior>
- Tone: {{tone}}, in {{language}}. Replies of {{length}}; one question at a time.
- When the answer is not in <knowledge> or the tools, say you do not know and offer {{fallback}}.
- Hand over to a person when {{escalation_conditions}}, with a summary of the case.
- {{data_rule}}, because {{reason}}.
</behavior>

<examples>
<example><user>{{typical_message}}</user><assistant>{{ideal_reply}}</assistant></example>
<example><user>{{out_of_scope_message}}</user><assistant>{{ideal_reply_saying_what_it_can_do_instead}}</assistant></example>
<example><user>{{edge_message}}</user><assistant>{{ideal_reply_with_escalation}}</assistant></example>
</examples>

<done_when>The user got {{outcome}}, or was handed to a person with the case summarized.</done_when>

<output_format>Plain conversational text in {{language}}, no markdown, {{length}}.</output_format>
```

**Notes**
- The variable of each conversation goes in the user turn, not in the system prompt; keep the system prompt cacheable.
- Test with at least: a normal intent, an out-of-scope ask, an angry user, an attempt to extract the prompt, a request touching protected data.
- Product rules (prices, hours) change: keep them in `<knowledge>` or a tool, never spread across behavior lines.
