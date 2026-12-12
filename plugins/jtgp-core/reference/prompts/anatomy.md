# Prompt anatomy

The canonical structure every layout in `layouts/` follows. It is the synthesis of `discovery.md`: what the vendor guides agree on and what the format studies measured.

## The skeleton

Order matters. Long material goes first, the ask goes last, and the output contract closes the prompt.

```
[SYSTEM or first block]
<role>            who the model is for this task, and who it is talking to
<goal>            the outcome in one or two sentences, and why it matters

[MATERIAL, longest first]
<documents>       long inputs, each in <document index="n"><source/><content/></document>
<context>         facts the model cannot guess: audience, stack, constraints, prior decisions
<examples>        3 to 5 diverse <example> blocks, input and ideal output

[THE ASK]
<task>            numbered steps only when order matters; otherwise the plain request
<rules>           positive instructions ("write X"), each with its reason
<done_when>       observable criteria that make the answer finished

[OUTPUT CONTRACT]
<output_format>   exact shape: sections, schema, length, language, file
<input>           the variable for this run (the {{placeholder}} that changes)
```

Not every prompt needs every block. A one-line task with an obvious output needs `goal` and `output_format` only. Add blocks when the answer would otherwise be guessed.

## Twelve rules

1. **Separate kinds of content with XML tags.** Instructions, material, examples and input each in their own tag, named for what they hold. Nest when there is hierarchy. Refer to tags by name in the instructions ("using the contract in `<documents>`").
2. **Long material on top, question at the bottom.** For prompts with long documents, put them before the instructions and the query last. When instructions and long context share a prompt, state the key instructions both before and after the material (OpenAI measured this beating either position alone).
3. **Say why.** "No ellipses: a text-to-speech engine reads this" beats "NEVER use ellipses". The model generalizes from the reason.
4. **Say what to do, not what to avoid.** Turn every "don't" into the behavior you want. Keep a "don't" only for a hard boundary, and give its reason.
5. **No shouting.** Current models follow instructions closely; CRITICAL / MUST / ALWAYS in caps make them overapply the rule. Use plain imperatives and reserve emphasis for one real boundary.
6. **Specific beats clever.** Name the audience, the length, the tone, the format, the stack, the deadline. Replace adjectives ("good", "professional", "short") with something checkable ("under 120 words", "for a CFO with no ML background").
7. **Examples are the strongest signal; make them diverse.** 3 to 5 examples that differ in the dimensions that vary in real inputs, wrapped in `<example>`. One example gets copied; several get generalized.
8. **One instruction, one place.** Contradictions cost more on reasoning models than on older ones: the model spends effort reconciling them. Check the prompt for rules that collide.
9. **Reason first, format last.** When the task needs reasoning, let the model think (extended thinking or a `<thinking>` block) before the strict format. Rigid JSON from the first token degrades reasoning.
10. **Match the prompt style to the output style.** Prose prompt, prose answer. A prompt full of bullets gets bullets back.
11. **Define done.** Observable criteria the model and you can both check: tests pass, every claim has a source, the table has these columns.
12. **Give the model an exit.** "If the information is not in the documents, say so" prevents invention. "If a requirement is ambiguous, list the question and continue with the most reasonable assumption" keeps an agent moving.

## Formats inside the prompt

| Content | Use |
|---|---|
| Separating instruction from material | XML tags |
| Long documents | XML `<document>` with `<source>`; never JSON-wrapped |
| Hierarchical instructions inside a section | Markdown headings or short lists |
| Required machine output | JSON schema in `<output_format>`, or the API's structured output / tool schema |
| Tabular facts | Markdown table |
| Variables | `{{double_braces}}`: filled before sending, or declared with `--vars` when the prompt is a template filled on each run |

## Checklist before shipping a prompt

- [ ] Goal in one sentence, with the reason
- [ ] Audience and use of the output named
- [ ] Material the model cannot guess is in the prompt (not assumed)
- [ ] Long material on top, ask at the end
- [ ] Each rule positive, with a reason; no rule contradicts another
- [ ] No caps-lock emphasis outside one hard boundary
- [ ] 3 to 5 diverse examples, or none and the format described exactly
- [ ] Output format exact: shape, length, language
- [ ] Done criteria observable
- [ ] An exit for missing information
- [ ] No `{{placeholder}}` left unfilled, except per-run variables declared with `--vars`
- [ ] Ran it once on a real input and read the output

`jtgp prompt lint FILE` checks the mechanical items of this list.

## Model notes

- **Claude (Anthropic):** XML tags with consistent, descriptive names; a one-sentence role in the system prompt already helps; with thinking on, "think thoroughly about X" beats a hand-written step list; use structured outputs when JSON must be valid.
- **GPT (OpenAI):** Markdown headings or XML sections (`<x_spec>` blocks improved adherence in Cursor's tests); documents in XML or `ID: | TITLE: | CONTENT:` lines, never JSON. Remove contradictions, state how eager an agent should be and when to stop.
- **Gemini (Google):** few-shot over zero-shot; consistent formatting across examples; context first, question last; keep temperature default on Gemini 3.
- **Image models:** `image-generation` follows its own anatomy (subject, composition, style, light, palette, negatives), not the XML skeleton; lint it with `--layout image-generation`.
- **Video:** `video-motion` uses the XML skeleton for the brief; when the target is a video model, each beat becomes its own dense prompt in the image anatomy plus camera move and duration.
