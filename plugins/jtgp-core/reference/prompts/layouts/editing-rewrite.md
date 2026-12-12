# Layout: editing-rewrite

**Use for:** revising, shortening, changing tone, translating, localizing, adapting a text to another channel.
**Intake:** the text; what must change; what must not change; target reader; length; language and variant (pt-BR, en-US).

```xml
<document>{{original_text}}</document>

<goal>Rewrite the text for {{target_reader}} on {{channel}}.</goal>

<change>{{what_to_change, e.g. cut to 120 words, warmer tone, plain language}}</change>
<keep>{{what_must_survive, e.g. all numbers, the legal disclaimer, the brand terms}}</keep>

<rules>If a change would require dropping something in <keep>, keep it and point out the conflict.</rules>

<done_when>Everything in <keep> is still there and the text meets <change>.</done_when>

<output_format>
The rewritten text only, in {{language_variant}}. Then a short list of meaning changes, if any.
</output_format>
```

**Notes**
- `<keep>` prevents the most common failure: a nicer text that lost a number or a condition.
- For translation, name the variant and the glossary of terms that stay in the original language.
