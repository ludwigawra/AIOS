# How AIOS is set up, and what you may change

Read this when {{NAME}} asks you to set something up, change a setting or fix something that does not work.
This AIOS lives on one computer. There is no server.

## The parts

| Part | Where | What it does |
|---|---|---|
| The AIOS folder (this brain) | `~/AIOS` | Every conversation, decision and page. It exists only here, so it should be part of the computer's backup |
| The plugin | In Claude Code, `aios-brain@aios-system` | Saves each conversation in this folder, in whatever folder it is started. Works in the terminal and in local sessions in the Claude app |
| The nightly run | The scheduled task `aios-night` in the Claude app | Turns the day's conversations into episodes, facts and pages |

## What you can do yourself

| Task | How |
|---|---|
| Check that everything works, repair, update | The skill `/aios-brain:check` |
| Turn the nightly run on or off, run it now, see what it did | The skill `/aios-brain:night` |
| Change a setting of the memory or the night | `system/aios-settings.json`. Read the current value first and say what you changed |

## Limits

- Ask before external communication, payments and deleting data, as always.
- Never print keys, tokens or the content of `private/`.
- Do not change files under `.tools/`: they are replaced when AIOS is updated.
- Conversations may hold confidential things. Ask {{NAME}} before this folder is put in a shared or synced place.
- If you are not sure a change is safe, say what you would do and ask.
