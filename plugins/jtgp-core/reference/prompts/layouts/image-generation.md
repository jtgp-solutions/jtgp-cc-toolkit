# Layout: image-generation

**Use for:** prompts for image models (illustrations, product shots, mockups, social art, references).
**Intake:** subject; use and aspect ratio; style references; light and mood; text in the image; what must not appear.

Image models read a dense description, not instructions. Order from most to least important.

```
{{subject, with concrete details: who/what, action, materials, count}},
{{setting and background}},
{{composition: framing, angle, lens, subject position, negative space for text}},
{{style: medium, era, technique, reference movement — not a living artist's name}},
{{light: source, time of day, contrast}}, {{color palette in named colors or hex}},
{{mood}}, {{aspect ratio, e.g. 4:5}}
Text in image: "{{exact_text}}" in {{font_style}}, {{position}}.
Avoid: {{negatives}}
```

**Notes**
- One subject per prompt; complex scenes come out better when built in layers (generate, then edit).
- Keep a fixed "style block" per brand and reuse it verbatim across prompts for consistency.
- For Claude-made visuals in code (SVG, canvas, CSS), use `ui-design` instead.
