# Layout: long-document-qa

**Use for:** answering questions over contracts, manuals, regulations, codebases dumps, RAG results.
**Intake:** the documents; the question; whether outside knowledge is allowed; citation style.

```xml
<documents>
<document index="1"><source>{{title_or_url}}</source><content>{{text}}</content></document>
<document index="2"><source>{{title_or_url}}</source><content>{{text}}</content></document>
</documents>

<goal>Answer the question from these documents for {{reader}}, who will {{use}}.</goal>

<task>
First, copy the passages relevant to the question into <quotes>, each with its document index.
Then answer using only those quotes.
</task>

<rules>
- When the documents do not answer the question, say so and say what is missing.
- Cite each claim as [doc n].
- {{outside_knowledge_rule}}
</rules>

<done_when>Every claim in the answer traces to a quote.</done_when>

<question>{{question}}</question>

<output_format><quotes>…</quotes><answer>{{length}}, in {{language}}</answer></output_format>
```

**Notes**
- Documents on top and question at the end: up to 30% better on long multi-document inputs (Anthropic).
- On GPT, also state the core rules before the documents.
