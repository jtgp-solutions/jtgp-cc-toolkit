# Layout: teaching-explainer

**Use for:** explaining a concept, lesson plans, study guides, quizzes, material for kids or teams.
**Intake:** the topic; the learner (age, level, what they know); goal of learning; format; time available.

```xml
<goal>Teach {{concept}} to {{learner}}, who already knows {{prior_knowledge}}, so they can {{can_do_after}}.</goal>

<rules>
- Start from something they know ({{everyday_anchor}}), then name the concept.
- One idea per step; a concrete example for each.
- Values in examples are marked as illustrative.
- Check understanding with {{n}} questions at the end, with answers separate.
</rules>

<done_when>The learner can {{can_do_after}} after answering the check questions. If {{concept}} depends on something they do not know yet, teach that first in one step.</done_when>

<output_format>{{format, e.g. 5-minute lesson, one-page handout, 10 flashcards}}, in {{language}}, reading level {{level}}.</output_format>
```

**Notes**
- "So they can ..." (an observable skill) gives better material than "understand X".
- For children, give the age; the model calibrates vocabulary from it.
