# How AIOS is set up, and what you may change

Read this when {{NAME}} asks you to set something up, change a setting or fix something that does not work.
This AIOS lives on one computer. There is no server.

## The parts

| Part | Where | What it does |
|---|---|---|
| The AIOS folder (this brain) | `~/AIOS` | Every conversation, decision and page. It exists only here, so it should be part of the computer's backup |
| The plugin | In Claude Code, `aios-brain@aios-system` | Saves each conversation in this folder, in whatever folder it is started. Works in the terminal and in local sessions in the Claude app |
| The daily fetch | The scheduled task `aios-sources` in the Claude app, 01:00 | Reads what is new or changed in the connected sources listed in `system/night-sources.json` |
| The nightly run | The scheduled task `aios-night` in the Claude app, 02:00 | Turns the day's conversations and what was fetched into episodes, facts and pages |

## What you can do yourself

| Task | How |
|---|---|
| Check that everything works, repair, update | The skill `/aios-brain:check` |
| Turn the nightly run on or off, run it now, see what it did, choose which sources are read every night | The skill `/aios-brain:night` |
| Change a setting of the memory or the night | `system/aios-settings.json`. Read the current value first and say what you changed |

## What it does not do

| Situation | What happens |
|---|---|
| Ordinary Claude chat, Cowork, cloud sessions, claude.ai in the browser, the phone | Not saved, and the memory is not searched there. It works in Claude Code on this computer: under Code in the Claude app with Local chosen, and in the terminal. Any folder will do |
| A session that was open before the setup | The plugin starts in the next new session |
| New and changed meetings, mail, calendar, documents and chat | Read once a night, not at once. A source connected after the setup is not read until you ask Claude to "read this source every night too" |
| The computer is off or asleep, or the Claude app is closed | No nightly run. It is taken when the app is open and the computer awake again. Conversations are saved anyway |
| Another computer | Has its own memory. Nothing is synced or shared |
| The computer is lost or breaks | The folder exists only there. Have it in your backup |
| Something in `private/` | Never searched, indexed or summarized |

Using it from the phone, or with the computer off, needs a server. This version has none, but the folder can be moved to one later.

## Limits

- Ask before external communication, payments and deleting data, as always.
- Never print keys, tokens or the content of `private/`.
- Do not change files under `.tools/`: they are replaced when AIOS is updated.
- Conversations may hold confidential things. Ask {{NAME}} before this folder is put in a shared or synced place.
- If you are not sure a change is safe, say what you would do and ask.
