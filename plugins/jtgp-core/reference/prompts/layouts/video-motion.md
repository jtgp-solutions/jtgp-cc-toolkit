# Layout: video-motion

**Use for:** video generation prompts, motion scripts, storyboards, coded animations (render pipelines).
**Intake:** duration and format; the message; shot list or beats; style bible; audio; text on screen.

```xml
<goal>A {{duration}} {{format, e.g. 9:16 vertical}} video that makes {{audience}} {{understand_or_do}}.</goal>

<style>{{style_bible_reference_or_rules}}</style>

<beats>
<beat t="0-3s">Hook: {{visual}} · on-screen text "{{text}}" · audio {{audio}}</beat>
<beat t="3-12s">{{visual}} · camera {{move}} · text "{{text}}"</beat>
<beat t="12-15s">Close: {{visual}} · call to action "{{cta}}"</beat>
</beats>

<rules>
- Every number shown is sourced, or marked as illustrative on screen.
- {{brand_or_channel_rule}}
</rules>

<done_when>Beats add up to {{duration}}, every on-screen number is sourced or marked illustrative. If the message does not fit the duration, say what to cut.</done_when>

<output_format>{{shot list table | render code | per-shot prompts for a video model}}</output_format>
```

**Notes**
- For a video model, turn each beat into its own prompt: subject + action + camera move + light + duration.
- Time-coded beats keep pacing explicit; models otherwise pad the middle.
