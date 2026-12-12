# Discovery: which prompt format works best

Checked against primary sources on 2026-12-11. `anatomy.md` turns these findings into the structure the layouts use.

## Conclusion

There is no single magic format, but there is a format that wins on average and loses rarely:

1. **Delimited sections** (XML tags, or Markdown headings) that separate instructions, material, examples and input.
2. **Long material first, the question last**, with the key instructions also stated before the material on long prompts.
3. **Instructions that are explicit, positive and justified**, without contradictions.
4. **3 to 5 diverse examples** when the output has a shape the model cannot infer.
5. **Reasoning before format**: let the model think freely, then convert to the strict shape.
6. **An exact output contract** and observable done criteria.

Format sensitivity is real and large on small models (tens of points), smaller but still present on frontier models. So the factory standardizes the format, and every prompt that matters is run on real inputs before it is saved.

## Vendor guides

| Finding | Source |
|---|---|
| XML tags that give each kind of content its own tag reduce misinterpretation; use consistent, descriptive tag names | Anthropic, [Prompting best practices](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices) |
| For 20k+ token inputs put documents at the top, query at the end: "can improve response quality by up to 30 percent in tests" | same |
| Clear, explicit instructions; explain why ("Claude can generalize from the explanation"); a one-sentence role in the system prompt already makes a difference | same |
| 3 to 5 relevant, diverse examples in `<example>` tags | same |
| Say what to do instead of what not to do; matching prompt style to output style (less markdown in, less markdown out) | same |
| With thinking on, "think thoroughly" often beats a hand-written step-by-step plan; numbered steps when order or completeness matters | same |
| "Colleague test": if a person with little context would be confused by the prompt, so will the model | same |
| Skeleton: Role and Objective, Instructions, Reasoning Steps, Output Format, Examples, Context, Final instructions | OpenAI, [GPT-4.1 prompting guide](https://developers.openai.com/cookbook/examples/gpt4-1_prompting_guide) |
| Long context: instructions at both start and end beat either alone; if once, above the context | same |
| Documents: XML and `ID: | TITLE: | CONTENT:` performed well; "JSON performed particularly poorly" | same |
| Contradictory or vague instructions are more damaging to GPT-5: it spends reasoning tokens reconciling them | OpenAI, [GPT-5 prompting guide](https://developers.openai.com/cookbook/examples/gpt-5/gpt-5_prompting_guide) |
| Agent eagerness is tunable: context-gathering criteria and lower effort make it less eager; persistence prompts make it more | same |
| Structured XML specs (`<x_spec>`) improved instruction adherence in Cursor's tests | same |
| "Always include few-shot examples"; identical structure across examples | Google, [Prompting strategies](https://aistudio.google.com/docs/prompting-strategies) |
| Context first, instructions or question at the very end; XML or Markdown, one format used consistently | same |
| Gemini 3: direct, well-structured prompts; keep temperature, top_p, top_k at defaults | same |

## Research on format and position

| Finding | Source |
|---|---|
| Changing only the template (plain text, Markdown, JSON, YAML) moved GPT-3.5-turbo by up to 40% on code translation; GPT-4 was more robust | He et al. 2024, [Does Prompt Formatting Have Any Impact on LLM Performance?](https://arxiv.org/abs/2411.10541) |
| Formatting changes in few-shot prompts produced up to 76 accuracy points of difference on LLaMA-2-13B; the sensitivity persists with larger models, more examples and instruction tuning | Sclar et al. 2023, [FormatSpread](https://arxiv.org/abs/2310.11324) |
| Performance is highest when the relevant information is at the beginning or end of a long context, and drops in the middle | Liu et al. 2023, [Lost in the Middle](https://arxiv.org/abs/2307.03172) |
| Strict format restrictions (JSON mode worst) reduce reasoning; answering freely and converting to the format ("NL-to-Format") performs almost as well as unrestricted. On classification, format restrictions can help | Tam et al. 2024, [Let Me Speak Freely?](https://arxiv.org/abs/2408.02442) |
| Chain-of-thought examples raised a 540B model to state of the art on GSM8K | Wei et al. 2022, [Chain-of-Thought Prompting](https://arxiv.org/abs/2201.11903) |
| Taxonomy of 58 text prompting techniques, 40 for other modalities | Schulhoff et al. 2024, [The Prompt Report](https://arxiv.org/abs/2406.06608) |

## What this means for the factory

- **Standard skeleton, not free-form.** Every layout uses the same order and tags, so a prompt from the factory reads the same way across tasks and models.
- **XML by default.** It wins or ties in every vendor guide that compares; Markdown headings are the fallback for GPT-only system prompts. Documents never go in JSON.
- **Position rule built in.** `<documents>` on top, `<input>` and `<output_format>` at the end.
- **Classification and extraction** may use strict output (it helps there). **Analysis, planning and writing** reason first, then format.
- **Every saved prompt records the model it was tested on**, because sensitivity to format differs by model.

## Open

- A newer OpenAI guide (GPT-5.5 era) was not verified; leave its advice out until checked against the source.
