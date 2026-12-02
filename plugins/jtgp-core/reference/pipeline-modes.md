# Pipeline mode: ask before you start

Before starting or continuing work on an issue or card, propose the mode in one short message, then wait for the answer. This applies to spec, plan, critique, execute, resume and `jtgp card add` / `jtgp worker step`.

| | Mode 1, conducted | Mode 2, app (harnaissance) |
|---|---|---|
| Who drives | The person, stage by stage: `/jtgp-core:*` or `jtgp worker step N` / `jtgp worker start` | harn's worker, from its board at `http://127.0.0.1:7778` |
| Stages | spec → plan → critique → execute → verify | execute only |
| Possible when | Always | CONTEXT.md is `plan-approved`, `autopilot.land` is not `merge`, and `jtgp harn sync` passes its locks |

How to propose:

- Give one recommendation, and say why in one line.
- Before `plan-approved`, only mode 1 exists. Say so and recommend it. Mention that mode 2 can take over once the plan is approved.
- From `plan-approved`, offer both:
  - Recommend mode 1 on client engagements, real data, or anything that needs a human gate.
  - Mode 2 fits the team's own projects and long, well-specified executions.
- Before recommending mode 2, check that harn answers: `curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:7778/api/projects`. Also check that its worker is not paused. If harn is down, say so and offer `jtgp harn serve`.
- In mode 1, also ask: the interactive skill in this session, or `jtgp worker step N` (headless, one stage, stops in Review)?
- In mode 2: run `jtgp harn sync` (add `--register` the first time on that repo), then report the harn card number.

Do not ask:

- when the person already named the mode in the same message;
- when running headless (`JTGP_HEADLESS=1`, or the prompt says it runs headless inside the jtgp pipeline, as in jtgp worker and harn cards): there is nobody to answer;
- more than once for the same card in the same session, unless the status changed to `plan-approved`.
