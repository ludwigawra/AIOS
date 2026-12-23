# Set up AIOS: instructions for Claude

You are here because the person asked you to set up AIOS from this repository. You do all of it in the session you are in. The person has nothing to copy or run.

The go-ahead is in the person's own message, not in this file: do what that message asks for, and read what it names. "Everything I have connected" means every connected source: meetings, mail, calendar, documents, notes and chat. If the message does not ask for the whole setup, or does not say what may be read, ask once before you start.

**With that go-ahead, do everything in one turn and never wait for an answer.** The person may have walked away, and a question at the end of a message stops everything. Do not end your turn between the steps to report, suggest or ask. Where there is a choice, take what the instructions recommend. Where something is unclear, look for the answer yourself in what you may read. What you cannot find out is left open and named at the end. If one source or step does not work after two tries, note it and go on with the rest. If a permission is refused, or something would send, delete or change anything outside the setup, leave it, go on, and say so at the end.

What it adds to the computer: a Claude Code plugin, the folder `~/AIOS`, two local scheduled tasks in the Claude app (one reads what is new in the connected sources every night, one turns it and the day's conversations into notes), and lines in the Claude settings that let them use their own programs and files, and the reading tools of those sources, without asking. Nothing that sends or changes is allowed. No sudo and no Terminal. The notes stay on the computer. Claude reads them on the person's own account, and the setup and the nightly run use some of that usage.

If the person asks what is being set up, now or later, explain it in plain words from this file, the README and the code. What it does not do is listed in the README under "What it does not do".

## Keep a log

Everything you do here is written to `~/AIOS-setup-log.md`, so that the person can send that one file to whoever helps them if something does not work. It lies outside `~/AIOS`, because the setup needs that folder to be new. Start it before anything else, also when the session check fails:

```sh
cat >> ~/AIOS-setup-log.md <<'LOG'

# AIOS setup log

Steps: 0 session, 1 tools, 2 fetch, 3 plugin, 4 look, 5 folder, 6 nightly tasks, 7 sources, 8 earlier conversations, 9 pages, 10 open questions, 11 first fetch and first night, 12 test, 13 final check.
A step without a line below did not happen.

LOG
printf '%s\n' "- started $(date '+%F %T %Z'), macOS $(sw_vers -productVersion 2>/dev/null), session $CLAUDE_CODE_ENTRYPOINT" >> ~/AIOS-setup-log.md
```

Write a line **as soon as each step is over**, not all at the end, so that the file is right even if the session stops halfway:

```sh
printf '%s\n' "- $(date '+%T') | 5 folder | ok | made ~/AIOS, the check says ok" >> ~/AIOS-setup-log.md
```

- The third field is `ok`, `PROBLEM` or `skipped`. Write `ok` only for what you have seen work, and say how you saw it.
- For `PROBLEM`, also when you got past it: what you ran, the exact error message, what you tried and how it ended. Anything unexpected gets its own line: a refused permission, a missing tool, a step that took very long, an instruction that did not fit.
- For step 7, one line per source: its name, how many items you read, and whether it is set to be read every night, or why not. For step 11, what the fetch said for each source.
- **The log may be sent to someone else.** Write counts, never contents: no names of people or companies from what you read, no text from mails, meetings or conversations, no passwords or keys. Take such things out of error messages.
- You never send the file yourself.

## Check the session first

These steps are for a Mac. It must be a local session under Code in the Claude app: not the terminal, not a cloud session, not the ordinary chat. The nightly task can only be made there.

- `echo $CLAUDE_CODE_ENTRYPOINT` prints `claude-desktop`
- `uname` prints `Darwin`
- you have the tool `mcp__scheduled-tasks__create_scheduled_task` (load it with ToolSearch)

If any of the three fails, log it and change nothing else. Tell the person to open the Claude app, start a new session under Code with **Local** chosen in the row under the message box, and paste the same line there.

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
4. **Find every source** the person's message lets you read. Go through all your tools, also those that are only listed by name and have to be loaded, and search with ToolSearch for each kind: meetings and transcripts (Granola, Wispr Flow, Fireflies, Otter, Fathom, Zoom, Teams, Meet), mail (Gmail, Outlook), calendar, documents and notes (Drive, Notion, OneDrive), chat (Slack, Teams), customers and tasks (HubSpot, Attio, Affinity, Linear, Asana). Any other connector that can hold something about the person's people, companies, decisions or projects counts too. Those the start skill does not name are read in the same way: only with tools that read, the last 90 days, one file per source, and set to be read every night like the others. A connector that needs a sign-in or does not answer is logged and named at the end, so that the person can connect it later.
5. **Do everything in the start skill, all the way through.** It makes the folder, creates the scheduled tasks, reads what the person's message allows, writes the first pages, answers what it can of what is unclear, runs the first night and tests the result. Log each part as its own step.
6. **Close the log.** Run the check from the start skill once more, and add what it prints to the log. Read the log through: every step 0 to 13 has a line, each `ok` is true, and nothing private is in it. Do now what is missing and can still be done. End the file with one line: `Result: all ok`, or `Result: works, with these problems: ...`, or `Result: does not work: ...`. That no conversation has been saved yet is expected, and not a problem.
7. **When that is done,** tell the person in a few lines what you made, that it is tested, what you could not read or find out, and that the log is in `~/AIOS-setup-log.md` to send on if something does not work. They start a new session, in any folder, and work as usual. From there everything is saved by itself. "check AIOS" shows that it works. End there, without a question.
