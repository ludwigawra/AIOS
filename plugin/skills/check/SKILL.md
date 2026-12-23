---
name: check
description: Check that AIOS works on this computer and repair it. Use when the person says "check AIOS", asks whether their conversations are being saved, asks why something is missing from the memory, or wants AIOS updated.
---

# Check AIOS

```sh
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aios_setup.py" check --deep
```

If `CLAUDE_PLUGIN_ROOT` is empty in the shell, use the path of this skill's folder: the program is in `../../scripts/`.

- **Everything ok**: say so in one or two lines, with how many conversations are saved and when the night last ran. Nothing more.
- **CLAUDE**: run the command after the arrow, then check again. If the same line comes back twice, stop and show what it says.
- **PERSON**: tell them that one step in plain words. Do not list the lines that are fine.
- **No AIOS folder**: use the skill `start`.

This conversation itself is a good test: your working memory is named at the start of the session. Write one line in it about what was checked. A working memory nobody wrote in is removed when the session ends.

## Update

In the Claude app: + next to the message box, Plugins, Manage plugins. With the `claude` command: `claude plugin marketplace update aios-system && claude plugin update aios-brain@aios-system`.

Then a new session, and the check there. If it says the folder has older programs than the plugin, run the command it gives. The person's own notes are never touched by an update.
