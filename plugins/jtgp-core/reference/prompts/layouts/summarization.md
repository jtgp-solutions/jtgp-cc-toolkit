# Layout: summarization

**Use for:** summaries of meetings, threads, documents, transcripts, PRs; executive briefs.
**Intake:** source; reader and what they will decide with it; length; what to keep (decisions, numbers, owners); language.

```xml
<documents>
<document index="1"><source>{{source_name}}</source><content>{{text}}</content></document>
</documents>

<goal>Summarize for {{reader}}, who will use it to {{decision_or_action}}.</goal>

<rules>
- Keep every decision, number, date and owner exactly as in the source.
- Lead with what changed or what is needed from the reader.
- When sources disagree, show both and name each source.
- Leave out {{noise_to_drop}}, because the reader {{reason}}.
- If the source does not say who owns an action or by when, write "owner not stated" instead of guessing.
</rules>

<done_when>A reader who skipped the source knows what was decided and what is expected of them.</done_when>

<output_format>
{{length, e.g. 5 bullets or 150 words}}, in {{language}}:
1. One-line headline
2. Decisions · open questions · next actions (owner, date)
</output_format>
```

**Notes**
- Quote extraction first (`<quotes>` then summary) for long or contentious sources: it anchors the summary in the text.
- A summary for "everyone" is a summary for no one; always name the reader.
