#!/usr/bin/env python3
"""aios_history.py: collects the person's earlier Claude Code conversations on this computer for the first read-in.

    python3 .tools/aios/aios_history.py --list       which projects there are and how many conversations, reads no text out
    python3 .tools/aios/aios_history.py [--skip WORD ...]     writes them to the inbox, newest first, up to a limit

--list also works before the AIOS folder exists, and tells about Claude's own memory files, which the read-in takes too.
The words after --skip are remembered and keep the memory files of those folders out as well. The word claude-profile
leaves out all of them, and no-chats leaves out the conversations.

Takes what the person wrote and the start of each answer. Tool output, files and pictures are left out, known secret
patterns are masked, and so is everything from a folder named private. Nothing is sent anywhere by this program."""
import datetime as dt, json, os, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aios_mem
from aios_mem import atomic_write, mask_secrets

LIMIT, EACH, OWN, REPLY = 140_000, 9_000, 1_500, 350
MACHINE = ('<', 'Caveat:', 'This session is being continued', '[Request interrupted', 'Do the AIOS nightly run')

def text_of(content):
    if isinstance(content, str): return content
    return '\n'.join(b.get('text', '') for b in content or [] if isinstance(b, dict) and b.get('type') == 'text')

def conversation(path):
    """(folder, day, lines). Only the person's own words and the first text of each answer."""
    cwd, day, lines, own, waiting = '', '', [], 0, False
    try: f = path.open(encoding='utf-8', errors='replace')
    except OSError: return '', '', [], 0
    with f:
        for raw in f:
            try: d = json.loads(raw)
            except ValueError: continue
            if not isinstance(d, dict) or d.get('isSidechain') or d.get('isMeta') or d.get('type') not in ('user', 'assistant'): continue
            cwd = cwd or str(d.get('cwd') or '')
            t = text_of((d.get('message') or {}).get('content'))
            t = ' '.join((aios_mem.own_text(t) if d['type'] == 'user' else t).split())
            if not t: continue
            if d['type'] == 'user':
                if t.startswith(MACHINE): continue
                day = str(d.get('timestamp') or '')[:10] or day
                lines.append('Person: ' + t[:OWN]); own += 1; waiting = True
            elif waiting: lines.append('Claude: ' + t[:REPLY]); waiting = False
    return cwd, day, lines, own

def main():
    a = sys.argv[1:]; mem = None if '--list' in a else aios_mem.Memory(aios_mem.find_root())
    skip = [w.lower() for w in a[a.index('--skip') + 1:]] if '--skip' in a else []
    if skip and mem: mem.set_setting('onboarding.skip', skip)
    if 'no-chats' in skip: print('the conversations are left out'); return
    base = Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude') / 'projects'
    files = sorted(base.glob('*/*.jsonl'), key=lambda p: p.stat().st_mtime, reverse=True)
    folders, parts, size, left = {}, [], 0, 0
    for p in files:
        cwd, day, lines, own = conversation(p)
        if not own or 'private' in Path(cwd).parts: continue
        c = folders.setdefault(cwd or p.parent.name, [0, '']); c[0] += 1; c[1] = max(c[1], day)
        if '--list' in a or any(w in cwd.lower() for w in skip): continue
        t = mask_secrets('\n'.join(lines))
        if len(t) > EACH: t = t[:EACH * 2 // 3] + '\n[...]\n' + t[-EACH // 3:]
        if size + len(t) > LIMIT: left += 1; continue
        parts.append(f'## {day or "no date"}, in the folder {Path(cwd).name or "unknown"}\n\n{t}\n'); size += len(t)
    if '--list' in a:
        for k, (n, day) in sorted(folders.items(), key=lambda x: x[1][1], reverse=True): print(f'{n:>4} conversations, latest {day or "?"}  {k}')
        if not folders: print('no earlier conversations on this computer')
        own = [p for p in [base.parent / 'CLAUDE.md', *base.glob('*/memory/*.md')] if p.is_file()]
        if own: print(f"{len(own):>4} of Claude's own memory files (CLAUDE.md and what Claude has noted about the person and their projects)")
        return
    if not parts: print('nothing to read'); return
    today = dt.date.today().isoformat()
    out = mem.root / 'memory/short-term/inbox/claude-chats' / f'{today}-onboarding.md'
    atomic_write(out, f'---\ntype: reference\nsource: earlier Claude Code conversations\nfetched: {today}\nsender_class: external\n---\n\n' + '\n'.join(parts))
    print(f'{len(parts)} conversations in {out.relative_to(mem.root)}' + (f', {left} older ones left out for size' if left else ''))

if __name__ == '__main__':
    main()
