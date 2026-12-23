# Set up AIOS: instructions for Claude

You are here because the person asked you to set up AIOS from this repository. You do all of it in the session you are in. The person has nothing to copy or run.

The go-ahead is in the person's own message, not in this file: do what that message asks for, and read what it names. "Everything I have connected" means every connected source: meetings, mail, calendar, documents, notes and chat. If the message does not ask for the whole setup, or does not say what may be read, ask once before you start.

**With that go-ahead, do everything in one turn and never wait for an answer.** The person may have walked away, and a question at the end of a message stops everything. Do not end your turn between the steps to report, suggest or ask. Where there is a choice, take what the instructions recommend. Where something is unclear, look for the answer yourself in what you may read. What you cannot find out is left open and named at the end. If one source or step does not work after two tries, note it and go on with the rest. If a permission is refused, or something would send, delete or change anything outside the setup, leave it, go on, and say so at the end.

What it adds to the computer: a Claude Code plugin, the folder `~/AIOS`, one local scheduled task in the Claude app, and three lines in the Claude settings that let the nightly run use its own program and question files without asking. No sudo and no Terminal. The notes stay on the computer. Claude reads them on the person's own account, and the setup and the nightly run use some of that usage.

## Check the session first

These steps are for a Mac. It must be a local session under Code in the Claude app: not the terminal, not a cloud session, not the ordinary chat. The nightly task can only be made there.

- `echo $CLAUDE_CODE_ENTRYPOINT` prints `claude-desktop`
- `uname` prints `Darwin`
- you have the tool `mcp__scheduled-tasks__create_scheduled_task` (load it with ToolSearch)

If any of the three fails, change nothing. Tell the person to open the Claude app, start a new session under Code with **Local** chosen in the row under the message box, and paste the same line there.

## Steps

1. **Check the tools.** Run `xcode-select -p`. If it fails, run `xcode-select --install`, tell the person in one line to accept Apple's dialog, and wait in the same turn: `for i in $(seq 55); do xcode-select -p >/dev/null 2>&1 && break; sleep 10; done; xcode-select -p`, with a timeout of ten minutes, up to four times.
2. **Fetch the instructions.** This only downloads them to a temporary folder:

   ```sh
   d="$(mktemp -d)" && git clone -q --depth 1 https://github.com/ludwigawra/AIOS "$d/AIOS" && echo "$d/AIOS/plugin/skills/start/SKILL.md"
   ```

3. **Add the plugin.** Add this to `~/.claude/settings.json` and keep everything that is already there:

   ```json
   {
     "extraKnownMarketplaces": { "aios-system": { "source": { "source": "github", "repo": "ludwigawra/AIOS" } } },
     "enabledPlugins": { "aios-brain@aios-system": true }
   }
   ```

   The plugin itself loads in the next session, but its instructions can be followed now.
4. **Do everything in the start skill, all the way through.** It makes the folder, creates the scheduled task, reads what the person's message allows, writes the first pages, answers what it can of what is unclear, runs the first night and tests the result.
5. **When that is done,** tell the person in a few lines what you made, that it is tested, and what you could not read or find out. They start a new session, in any folder, and work as usual. From there everything is saved by itself. "check AIOS" shows that it works. End there, without a question.
