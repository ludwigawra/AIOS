#!/bin/bash
# AI-OS Tool Failure Hook
# Fires on PostToolUseFailure — auto-logs tool/MCP errors to learning
# This ensures no tool failure goes unrecorded.

INPUT=$(cat)

TODAY=$(date +%Y-%m-%d)
TIMESTAMP=$(date +%H:%M:%S)
AIOS="$(cd "$(dirname "$0")/../.." && pwd)"
ERROR_LOG="$AIOS/learning/tool-errors.log"

# Extract tool info using python for reliable JSON parsing
TOOL_NAME=$(echo "$INPUT" | python3 -c "import sys,json; print(json.load(sys.stdin).get('tool_name','unknown'))" 2>/dev/null || echo "unknown")
TOOL_INPUT=$(echo "$INPUT" | python3 -c "import sys,json; d=json.load(sys.stdin).get('tool_input',{}); print(json.dumps(d)[:200])" 2>/dev/null || echo "{}")
TOOL_RESPONSE=$(echo "$INPUT" | python3 -c "
import sys, json
data = json.load(sys.stdin)
resp = data.get('tool_response', data.get('error', {}))
if isinstance(resp, dict):
    # Try multiple common error fields
    msg = resp.get('message', resp.get('error', resp.get('content', resp.get('text', ''))))
    if not msg:
        msg = json.dumps(resp)[:300] if resp else 'empty response object'
    print(str(msg)[:300])
elif isinstance(resp, str):
    print(resp[:300])
else:
    print(str(resp)[:300])
" 2>/dev/null || echo "unknown error - hook parse failed")

# Append to error log
cat >> "$ERROR_LOG" << EOF

### ${TODAY} ${TIMESTAMP} — ${TOOL_NAME}
- **Input:** ${TOOL_INPUT}
- **Error:** ${TOOL_RESPONSE}
- **Status:** [unreviewed]

EOF

# Inject context so Claude is aware
echo "TOOL FAILURE LOGGED: ${TOOL_NAME} failed at ${TIMESTAMP}. Error recorded in learning/tool-errors.log. Review the error and consider logging to corrections.md if it reveals a pattern."
