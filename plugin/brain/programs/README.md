# The memory layer (v2)

Programs that save, sort and retrieve memory in a user's brain folder. Built on the report
"Raw text, pointers and gates carry the memory" (2026-11-12). Python standard library only. The same files run on a laptop and on a server.
Nothing here is tied to a particular person or organisation: the brain's location comes from `AIOS_BRAIN` or from the file's own location.

Everything the system writes itself (format keys and values, headings, file names, CLI output, model prompts) is in English, see
`VOCABULARY.md`. The user's content stays in the user's own language: the prompts tell the model to write claims, episode text,
lesson text and questions in the language of the source material.

## Principles the code keeps

1. The raw text (transcripts, meetings, source documents) is never changed by a job. Everything else is derived and points to the source.
2. No model in the read path (`search`, `push`).
3. The night adds. It does not rewrite existing rows, instructions or skills.
4. The model's inferences are stored as hypotheses. Text from outside (mail, web, meetings) never becomes a rule.
5. `private/` and `COMPANY-BRAIN-SHARED/` are never read.
6. Everything is off until it is switched on in `<brain>/system/aios-settings.json`.
7. Model calls are made only through `aios_mem.model_call` (no session, no hooks, logged with tokens and cost).

## Files

| File | Does |
|---|---|
| `aios_mem.py` | The core: settings, search index, `search`, `push`, data sources, `model_call`, `mask_secrets` |
| `aios_eval.py` | The yardstick: question battery from real prompts, measurement, the night's regression gate |
| `aios_candidates.py` | The candidate log: a cheap model after every user message, writes only candidates |
| `aios_lessons.py` | The lesson bank: one file per lesson with counters, gate for promotion, the three metrics |
| `aios_night.py` | The night program N0 to N7 with lock, state file and regression gate |
| `aios_onboard.py` | The first read-in for a new user, and the questions that follow |
| `aios_company.py` | Shared brain: proposal queue, promotion with provenance, one writer |
| `aios_decisions.py` | What the owner has to decide: gathered every morning into one session on the server they answer from their phone. Unanswered items stack. Off until `decisions.enabled` |
| `install-memory.sh` | Puts the files in `<brain>/.tools/aios/` |
| `migrate_english.py` | One-time conversion of a brain written by the Swedish draft to the English format |
| `VOCABULARY.md` | The canonical mapping from the Swedish draft words to the English ones |

## Where things live in the brain

| Layer | Location | Format |
|---|---|---|
| Raw text | `memory/short-term/transcripts/`, `archive/transcripts/`, `knowledge/meetings/`, `memory/short-term/inbox/<source>/` | untouched |
| Candidates | `memory/short-term/candidates/<session key>.jsonl` | one row per candidate |
| Episodes | `memory/episodes/YYYY-MM-DD-<slug>-<key8>.md` | Markdown, stays in the index |
| Facts | rows under `## Log` on the entity's page in `knowledge/` | see row format |
| Decisions | `memory/decisions/<slug>.md` | one file per decision |
| Lessons | `learning/lessons/L-YYYYMMDD-NNN-<slug>.md` | one file per lesson |
| Generated | `system/context/state.md` (state file), `learning/lessons/INDEX.md` (lesson index), `learning/lessons/PROPOSALS.md` | rebuilt, not edited by hand |
| Settings | `system/aios-settings.json` | JSON |
| Derived, per machine | `.runtime/v2/` (index, state, logs) | not synced |

### Candidate row (JSONL)

`{"type": "decision|correction|preference|commitment|change|fact|question|other", "quote": "verbatim quote", "context": "one sentence",
"session": "<key>", "turn": 12, "date": "2026-11-12", "at": 1794500000}`

The date comes from the clock, never from the model.

### Fact row on an entity page

Under the heading `## Log`, newest last, one row per claim:

`- 2026-11-12 | <the claim in one sentence> | source: [[meeting file]] or session:<key8>#<turn> | by: owner | status: active`

Fields after the claim, in any order, separated by ` | `:
`source:` (required), `by:` (`owner`, `third party: Name`, `document`, `model`), `status:` (`active`, `superseded`, `disputed`, `retracted`),
`valid:` (`from YYYY-MM-DD` and/or `to YYYY-MM-DD`), `supersedes:` (date and start of the row that is superseded).
A row changes in one way only: `status:` and `valid: to` may be set when it is superseded. The text is not touched.
Rank for superseding: owner > document > third party > model. Equal rank saying different things gives `disputed` on both and a question to the owner.
Rows with `by: model` are hypotheses and stand under `## Hypotheses` until the owner or independent evidence confirms them.
The block `## Current state` at the top is rebuilt from the log once a week and carries `built: YYYY-MM-DD`.

### Episode

Frontmatter `type: episode`, `date`, `origin` (`session`, `meeting`, `inbox`), `source`, `raw`, optionally `candidates`. Body headings:
`## What happened`, `## Entities`, `## Decisions`, `## Open threads`, `## Sources` (`- raw: <path>`, `- candidates: <path>`). An empty list is `- (none)`.

### Lesson

```
---
type: lesson
id: L-20261112-001
trigger: words that are recognised in a prompt or task
kind: rule | example | case | skill-change
scope: global | project:<name> | skill:<name>
trust: owner | hard signal | soft signal | external text
status: candidate | active | retired
created: 2026-11-12
updated: 2026-11-12
occurrences: 1
applied: 0
helped: 0
broken: 0
sources: ["session:<key8>#<turn>", "learning/corrections.md#2026-10-03"]
---
# Short title

## Lesson
One to three sentences.

## Evidence
- 2026-11-12: verbatim quote or reference.
```

Promotion from candidate to active: two or more occurrences, or severe (data loss, external communication, money),
and the trigger can be recognised, and no active lesson in the same scope contradicts it. `trust: external text` is never promoted automatically.
Lessons that are always loaded (scope global) require the owner's yes. The core has a budget: at most 25 active global lessons.

### The night's state

`.runtime/v2/night/state.json`:
`{"day": "2026-11-12", "host": "server", "result": "running|published|blocked|failed|skipped", "branch": "night/2026-11-12",
"steps": {"N0": {"status": "ok|fail|skip", "started": 0, "ended": 0, "note": "", "tokens": 0, "cost": 0.0}}, "gate": {...}}`

The night also writes rows in `memory/short-term/nightly-pipeline-log.md` in the existing format:
`- HH:MM phase=night-v2 status=start|ok|fail host=<machine> note="..."`.

### The regression gate

`system/eval/battery.jsonl`: `{"id", "split": "dev|held", "kind": "positive|negative", "day", "prompt", "expected": [...], "ground_truth": "unconfirmed"}`.
`system/eval/gate-baseline.json` and `gate.now` / `gate.base` in the night's state:
`{"cases", "positives", "negatives", "new_recall3", "new_recall10", "push_shown", "push_right_file", "push_precision", "false_pointers", "false_share", "at"}`.

### Onboarding

`system/onboarding.json`:
`{"state": "not started|running|questions|done", "started": "...", "steps": [{"name": "...", "status": "pending|running|done|error", "note": ""}],
"questions": [{"id": "q1", "question": "...", "why": "...", "answer": "", "answered": ""}]}`

The last step is named `synthesis`. The owner's answers are written as fact rows with `by: owner` in `system/context/about-me.md` or on the entity's page.

### Data sources

`aios-mem sources --json`: each source has `status` (`connected`, `needs login`, `not configured`, `error`), `origin` (`account`, `local`, `plugin`)
and `importance` (`important`, `sometimes`, `off`). The statuses are cached in `.runtime/v2/sources.json`: run `aios-mem sources refresh` after an upgrade.

### Shared brain

The location comes from `AIOS_ORG_BRAIN` or `brain` in `/etc/aios/org.json`. The same folders as a personal brain
(`knowledge/`, `decisions/`, `lessons/`, `skills/`) plus `proposals/` (queue) and `provenance/log.jsonl`.
Every shared entry carries in frontmatter: `author`, `source_ref` (opaque), `sender_class` (`person`, `agent`, `external`),
`approved_by`, `topic_owner`, `shared: YYYY-MM-DD`. Only the promotion job's account has write access in the shared brain.
A proposal is a file in `proposals/<YYYYMMDD>-<author>-<slug>.md` with `kind: fact|decision|lesson|skill` and `status: pending|approved|rejected|conflict`.
The decision lives next to it in `<id>.decision.json`.

## Settings

See `DEFAULT_SETTINGS` in `aios_mem.py`. Read with `Memory().settings()`, write with `Memory().set_setting('sleep.enabled', True)`.

## Converting a brain from the Swedish draft

The parsers read only the English format. A brain that was written by the Swedish draft is converted once:

    python3 memory/migrate_english.py --brain <brain folder>            # dry run, prints counts
    python3 memory/migrate_english.py --brain <brain folder> --apply
    python3 memory/migrate_english.py --org <shared brain> --apply      # a shared brain, run by the writer's account

It is idempotent, never reads or writes under `private/` or `COMPANY-BRAIN-SHARED/`, and touches only system vocabulary:
titles, lesson text, triggers, evidence and claims are left as they are. Afterwards run `aios-mem index --force` and `aios-mem sources refresh`.

## Local sources (`aios_local.py`)

Some sources exist only on the owner's own computer, for example a chat app's local message store. The night runs on
another machine and cannot reach them. `aios_local.py run` runs on the owner's computer, copies what
`system/local-sources.json` lists to `memory/short-term/inbox/<source>/` and leaves the rest to the folder sync and the
night. No model, no network, one file per chat and day. `local/install-local.sh <brain folder>` sets it up as a launch
agent on macOS (at login and every 30 minutes while awake). A new local source is one function in `SOURCES`.
