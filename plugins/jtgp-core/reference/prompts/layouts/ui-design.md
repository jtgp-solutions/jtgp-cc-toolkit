# Layout: ui-design

**Use for:** screens, sites, landing pages, app flows, components, visual prototypes in HTML/React.
**Intake:** the user and the job of the screen; content (real); brand tokens; reference products; devices; states (empty, error, loading).

```xml
<role>You are a product designer who builds in code. {{design_system_or_brand}} is the visual source of truth.</role>

<goal>Design {{screen_or_flow}} so that {{user}} can {{job}} in {{time_or_steps}}.</goal>

<context>
- Content (real, not lorem): {{content}}
- Brand tokens: {{colors_type_radius_spacing}}
- Reference patterns: {{products_to_follow, e.g. Nubank home, Strava feed}} — name the pattern taken from each
- Devices: {{devices}}; stack: {{html_react_tailwind}}
</context>

<rules>
- One primary action per screen, visually dominant.
- Design the states: empty, loading, error, long content.
- Accessible contrast (WCAG AA) and touch targets of at least 44px.
- If content or a state is missing, use a realistic placeholder marked [TO CONFIRM] instead of lorem ipsum.
</rules>

<done_when>It works at 375px and 1440px widths, all states are reachable, and nothing overflows.</done_when>

<output_format>A single {{file_type}} file; then a list of design decisions with the reason for each.</output_format>
```

**Notes**
- Naming reference products and the exact pattern taken from each beats style adjectives.
- In this workspace, run `tools\auditoria-site` (14 profiles) before calling it done.
