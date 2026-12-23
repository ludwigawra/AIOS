---
name: recall
description: Search the person's AIOS memory. Use before answering anything about a person, company, project, meeting, decision or earlier conversation, when the person says "we", "last time", "as we decided" or "what do you know about", and before writing a message to someone or preparing a meeting.
---

# Search the memory

```sh
python3 ~/AIOS/.tools/aios/aios_mem.py search "<words>" [--type lesson|decision|entity|meeting|episode] [--since YYYY-MM-DD] [--related]
```

If the AIOS folder is somewhere else, the start of the session names it.

1. Search with the names and words of the question. When the first answer is weak, search again with other words, also in the person's other language.
2. Open the files that fit. A search hit is a pointer, not an answer.
3. Newer rows go before older ones. Rows marked `superseded` no longer hold. What stands under Hypotheses is a guess: say so if you use it.
4. Answer the question, and name the source and its date when something important rests on it. If the memory has nothing, say that rather than guess.

What the person tells you that is new belongs in the memory at once: a decision in `memory/decisions/`, a fact on the page of the person or company, a correction in `learning/corrections.md`.
