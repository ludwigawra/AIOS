#!/bin/sh
# Hands a Claude Code event to the memory layer in the user's AIOS folder. The plugin holds no logic of its own:
# the runtime lives in the folder (.tools/aios_runtime.py), so the folder and its hooks are always the same version.
# The folder is found in this order: AIOS_DIR in the environment, AIOS_DIR in ~/.config/aios/env (written by the app
# and by aios-join), ~/AI-OS (the server), ~/AIOS/Brain and ~/AIOS (the defaults on a Mac).
# Without a folder, or without a usable python3, the hook does nothing and the session goes on undisturbed.
# When the user's own settings already hold the AIOS hooks (a server, an older setup) the plugin steps aside: nothing runs twice.
grep -qs 'aios_runtime\.py' "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.json" && exit 0
dir="${AIOS_DIR:-}"
if [ -z "$dir" ] && [ -f "$HOME/.config/aios/env" ]; then
  dir="$(sed -n 's/^AIOS_DIR="\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' "$HOME/.config/aios/env" | head -1)"
fi
if [ -z "$dir" ]; then
  for d in "$HOME/AI-OS" "$HOME/AIOS/Brain" "$HOME/AIOS"; do [ -f "$d/.tools/aios_runtime.py" ] && { dir="$d"; break; }; done
fi
[ -n "$dir" ] && [ -f "$dir/.tools/aios_runtime.py" ] || exit 0
py="$(command -v python3 2>/dev/null)" || exit 0
# On a Mac without Apple's developer tools /usr/bin/python3 is a stub that opens an install dialog.
if [ "$py" = /usr/bin/python3 ] && [ "$(uname)" = Darwin ] && ! xcode-select -p >/dev/null 2>&1; then exit 0; fi
if [ "${1:-}" = failure ]; then
  [ -f "$dir/.tools/hooks/tool-failure.sh" ] && exec bash "$dir/.tools/hooks/tool-failure.sh"
  exit 0
fi
exec "$py" "$dir/.tools/aios_runtime.py" hook --provider claude
