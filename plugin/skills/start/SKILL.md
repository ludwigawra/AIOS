---
name: start
description: Set up AIOS on this computer, from nothing to a working memory with a nightly run. Use when the person asks to set up, install, start or get going with AIOS, or when the AIOS check says there is no AIOS folder.
---

# Set up AIOS

The program does the work and says what is left. You run it and fix what it marks CLAUDE. What it marks PERSON is for the person: give them that one step in plain words, wait, and check again.

```sh
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aios_setup.py" check
```

If `CLAUDE_PLUGIN_ROOT` is empty in the shell, use the path of this skill's folder: the program is in `../../scripts/`.

The other AIOS skills named here (`aios-brain:night`, `aios-brain:get-to-know`) are in the folders next to this one: when they are not loaded as skills, read their SKILL.md and follow it, so the person does not have to start a new session for it.

**One yes, then you do the rest.** The person has already decided that they want this. Ask once, in step 2, and carry on to the end without asking again. Stop only for what a person has to do: a line marked PERSON, a sign-in, a permission the app itself asks for, or a step that has failed twice.

1. **Look first.** Run `check`. Run `python3 "${CLAUDE_PLUGIN_ROOT}/brain/programs/aios_history.py" --list` (from this skill's folder: `../../brain/programs/`), which counts their earlier conversations and Claude's own memory files and prints no contents. See which connectors you have in this session: mail, calendar, notes, chat, and above all **meeting transcripts** (Granola, Wispr Flow, Fireflies, Otter, or transcripts in their Drive). Do not open any of it yet. Find their full name yourself (`id -F` on a Mac, `git config user.name`).
   If there is no AIOS folder yet, make an empty one, `mkdir -p ~/AIOS`, and move the session there with `mcp__ccd_directory__change_directory` (full path; ToolSearch loads it). The move happens when your turn ends, that is, when you have asked in step 2. That is why it is done now: the nightly task can then be made in the turn that starts with their yes. Change nothing else before the yes.
2. **Ask for the one yes.** One short message, in their language:
   - what is made: the folder `~/AIOS` on this computer (made just now, still empty), where every Claude Code conversation is saved, and one scheduled task in the Claude app that once a day turns the day into notes on people, companies and decisions. The notes stay on this computer, Claude reads them on their own account, and the night uses some of their usage;
   - what you will read to get to know them, **each source by name**: the earlier conversations (say which folders), Claude's own memory files, the 20 latest meetings, and the last 90 days of each connected source you found. You only read: nothing is sent, changed or deleted;
   - and the question: **"Say yes, or tell me what to leave out."**

   A yes covers everything you named, and nothing you did not. What they leave out stays out. If a source is missing, say so in the same message, but do not make it a question. If the person has already said yes to exactly this, do not ask again. If they say no, take the empty folder away with `rmdir ~/AIOS`, and stop.
3. **Make the folder**: `... aios_setup.py setup --name "Full Name"`, then `check`. The lines about the computer, the hooks, the folder and the name must be ok: fix what is not. The three about getting to know the person, a saved conversation and the nightly run are steps 4 to 7 here. Do not act on them now, and do not ask for a new session yet. Setup never writes over a folder that has contents. If it stops, tell the person what it said. Do not move or empty anything to get past it.
4. **Turn on the night**: follow "Schedule it" in the skill `aios-brain:night`, but only create the task: the first run is step 6. Do it now, before you read anything and before you start any background work or agent: a task made in a turn that a person's own message started keeps the session's permission mode, and one made later may stop at night to ask.
5. **Get to know them**: follow the skill `aios-brain:get-to-know` from its step 2. The yes is already given.
6. **Start the first nightly run**, now that it has something to work on, as the end of "Schedule it" says, and run `check` again. One line may still be marked: nothing is saved yet. That is expected, because the plugin's hooks start in the next conversation.
7. **Hand over**, in one short message: what you made, the few lines you wrote about them, and that they can say if something is wrong. From now on they start a new session, in any folder, and work as usual: every conversation is saved, and the memory is searched at every message. The Claude app has to be open and the computer awake for the night. "check AIOS" shows that it works, and "ask me your questions" gives the few things that were unclear.

## If something is in the way

- **`xcode-select --install`** opens a dialog from Apple. The person accepts it and waits, often ten minutes. Then check again.
- **An AIOS folder is already there.** It may come from the app or a server. Leave it, and say what the check says.
- Do not use sudo, and do not change Claude settings the check did not name.
