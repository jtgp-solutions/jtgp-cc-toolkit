---
name: digest
description: Summarize what the pipeline did — spend, cards waiting for you in Review, failures with their reason, what is running and what comes next — as a short markdown digest, on demand or every morning. Auto-invoke when the user says "digest", "resumo", "o que rolou", "morning summary", or asks what happened overnight.
---

# Skill: digest

```bash
jtgp digest --print [--since 12h]       # show it now
jtgp digest [--since 12h] [--out FILE]  # write .jtgp/digest/<date>.md
jtgp digest --install 07:30             # every day at 07:30 (Windows Task Scheduler; prints a crontab line elsewhere)
```

Language follows `lang_terminal`. Sections: spend in the window and in the last 24 h, Review (with PR links), Failed (with reasons), Running, next in Ready, Done in the window, and one **next action** for the person.

When the user asks in a session, run `jtgp digest --print` and show the output as is.
