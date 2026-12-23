# AIOS

A memory for Claude Code that lives in a folder on your own computer.

- **Every conversation is saved** in `~/AIOS`, whichever folder you started it in.
- **The memory is searched at every message**, and Claude is pointed to what fits: people, companies, decisions, earlier corrections.
- **Once a day your connected sources are read** for what is new or changed: meeting notes, mail, calendar, documents, chat. Only the ones you said yes to.
- **Then the notes are put in order**: conversations become short episodes, dated facts, and one page per person and company.

It is plain text files. There is no server and no account other than your Claude account.

## Install

You need a Mac or Linux computer, a Claude subscription, git and Python 3.9 or later. On a Mac, `xcode-select --install` gives you both.

**On a Mac, let Claude do all of it.** In the Claude app, start a new session under Code with Local chosen, and write:

> Set up AIOS from github.com/ludwigawra/AIOS. Follow SETUP.md there to the end, without asking me anything. You may read my earlier Claude conversations now, and everything I have connected now and every night, add the plugin and its permissions to my Claude settings, and create the two nightly tasks.

**Or step by step in the Claude app** (Code, a local session), ask Claude:

> Add the plugin marketplace ludwigawra/AIOS to my Claude settings and turn on the plugin aios-brain@aios-system.

It adds this to `~/.claude/settings.json`:

```json
{
  "extraKnownMarketplaces": { "aios-system": { "source": { "source": "github", "repo": "ludwigawra/AIOS" } } },
  "enabledPlugins": { "aios-brain@aios-system": true }
}
```

**In the terminal:** `claude plugin install aios-brain --marketplace ludwigawra/AIOS -y`

Then start a new session and write `/aios-brain:start`. Claude tells you what it will make and what it will read, you say yes or name what to leave out, and it does the rest.

## Skills

| Skill | What it does |
|---|---|
| `/aios-brain:start` | Sets up AIOS on this computer |
| `/aios-brain:get-to-know` | Reads your earlier Claude Code conversations and the sources you choose, and writes the first pages |
| `/aios-brain:recall` | Searches the memory. Claude uses it by itself |
| `/aios-brain:check` | Checks that it works, repairs it, updates it |
| `/aios-brain:night` | The nightly run: on, off, now, and what it did |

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

## Good to know

- The folder stays on your computer. Claude reads it like any other file you work with, and the nightly run sends the day's conversations and what is new in your sources to Claude on your own account, which counts against your usage.
- So that a night does not stop to ask, the setup adds lines to the allowed list in `~/.claude/settings.json`: the night's own two programs, their question files, and the tools that read the sources you said yes to. The reading tools are then allowed in your other Claude Code sessions too. Nothing that sends, changes or deletes is added. `night off` takes them away.
- The first read-in takes only the sources you said yes to. They can include `~/.claude/CLAUDE.md` and the notes Claude keeps about your projects.
- What you write in Claude Code is saved as it is. Known patterns for passwords and keys are masked before the nightly run reads them, but do not count on every secret being caught.
- `private/` is never searched, indexed or summarized.
- Turn off: `/aios-brain:night` and say off, then `claude plugin uninstall aios-brain@aios-system`. Your folder is left as it is.

## If you had version 0.1

This is a new program with another folder layout. Remove the old one with `claude plugin uninstall aios@aios`. The folder it made is not touched and not converted.

MIT license. This repository is built from another one, so changes made directly here are overwritten.
