#!/usr/bin/env python3
"""aios-eval: the yardstick. A question battery from real prompts with file-level ground truth, and measurement against it.

    aios-eval battery [--force]      build the battery from .runtime/retrieval-turns.jsonl (once, then frozen)
    aios-eval run [--split dev|held] [--json]   recall@3, recall@10 and false pointers, the new index against the old
    aios-eval gate                   regression gate for the night: 0 if not worse than the last approved run

The ground truth is the files the agent actually opened after the prompt. It is a weak ground truth (a file may
have been opened for other reasons) and counts as unconfirmed until the owner has gone through it. Negative cases
are prompts where the agent neither searched nor read anything: nothing should be pointed out there. No model is used."""
import hashlib, json, os, re, shutil, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aios_mem

MACHINE = ('<task-notification', '<system', '<tool_', '<environment', '<scheduled-task', 'Follow the task instructions below.',
           'This session is being continued', '<command-', '<local-command', 'Caveat:')

def battery_path(mem): return mem.root / 'system' / 'eval' / 'battery.jsonl'

def build_battery(mem, force=False):
    out = battery_path(mem)
    if out.exists() and not force: return sum(1 for _ in out.open())
    src = mem.root / '.runtime' / 'retrieval-turns.jsonl'
    indexable = {str(p.relative_to(mem.root)) for p in mem.sources()}
    seen, rows = set(), []
    for line in src.read_text(errors='replace').splitlines():
        try: t = json.loads(line)
        except ValueError: continue
        prompt = (t.get('prompt') or '').strip()
        if prompt.startswith(MACHINE) or len(aios_mem.terms(prompt)) < 3: continue
        if any(re.search(r'(?<!\w)' + x + r'/', prompt, re.I) for x in aios_mem.EXCLUDED): continue
        h = hashlib.sha256(prompt.encode()).hexdigest()
        if h in seen: continue
        seen.add(h)
        reads = [r for r in t.get('reads') or [] if r in indexable and '/session-' not in r]
        if reads:
            kind = 'positive'
        elif not t.get('reads') and not t.get('searched') and not t.get('writes'):
            kind = 'negative'
        else:
            continue
        rows.append({'id': h[:10], 'split': 'held' if int(h[:4], 16) % 5 == 0 else 'dev', 'kind': kind, 'day': t.get('day'),
                     'prompt': prompt[:2500], 'expected': reads, 'ground_truth': 'unconfirmed'})
    pos = [r for r in rows if r['kind'] == 'positive']; neg = [r for r in rows if r['kind'] == 'negative']
    neg = neg[-max(len(pos) // 2, 40):]                       # at least a quarter negatives, the most recent
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in pos + neg))
    return len(pos) + len(neg)

def load(mem, split):
    return [r for r in map(json.loads, battery_path(mem).read_text().splitlines()) if split in (None, r['split'])]

def old_ranker(mem):
    """The old index, on a copy so that the measurement does not touch the runtime's state."""
    tools = mem.root / '.tools'
    if not (tools / 'aios_runtime.py').exists() or not (mem.root / '.runtime' / 'index.sqlite').exists(): return None
    sys.path.insert(0, str(tools))
    import aios_runtime
    tmp = Path(tempfile.mkdtemp(prefix='aios-eval-'))
    shutil.copy(mem.root / '.runtime' / 'index.sqlite', tmp / 'index.sqlite')
    rt = aios_runtime.Runtime(mem.root, cache=tmp)
    def rank(prompt):
        try: return [x['path'] for x in rt.rank(rt.cue(prompt[-2500:]), min_activation=0.0)[:10]]
        except Exception: return []
    return rank

def measure(mem, rows, with_old=True):
    old = old_ranker(mem) if with_old else None
    pos = [r for r in rows if r['kind'] == 'positive']; neg = [r for r in rows if r['kind'] == 'negative']
    res = {'cases': len(rows), 'positives': len(pos), 'negatives': len(neg)}
    def recall(rank):
        r3 = r10 = 0
        for r in pos:
            got = rank(r['prompt'])
            r3 += any(e in got[:3] for e in r['expected']); r10 += any(e in got[:10] for e in r['expected'])
        return round(r3 / max(1, len(pos)), 3), round(r10 / max(1, len(pos)), 3)
    new = lambda p: [x['path'] for x in mem.search(p[-2500:], limit=10, per_sentence=True)]
    res['new_recall3'], res['new_recall10'] = recall(new)
    if old: res['old_recall3'], res['old_recall10'] = recall(old)
    # Push: temporary state per case, so that "once per session" does not affect the measurement.
    scratch = aios_mem.Memory(mem.root, cache=mem.cache)
    pushdir = Path(tempfile.mkdtemp(prefix='aios-push-'))
    def pushed(prompt, i):
        real, scratch.cache = scratch.cache, pushdir
        try:
            (pushdir / 'index.sqlite').exists() or os.symlink(real / 'index.sqlite', pushdir / 'index.sqlite')
            text = scratch.push(f'eval{i}', prompt)
        finally: scratch.cache = real
        return re.findall(r'^- (\S+?\.md)', text, re.M)
    hit = shown = false = 0
    for i, r in enumerate(pos):
        got = pushed(r['prompt'], i)
        if got: shown += 1; hit += any(g in r['expected'] for g in got)
    for i, r in enumerate(neg):
        false += bool(pushed(r['prompt'], 10_000 + i))
    res.update(push_shown=shown, push_right_file=hit, push_precision=round(hit / max(1, shown), 3),
               false_pointers=false, false_share=round(false / max(1, len(neg)), 3))
    shutil.rmtree(pushdir, ignore_errors=True)
    return res

GATE_MARGIN = 2

def gate(mem, live=None):
    """The night is published only if its changes have not made the battery worse (margin 2 cases).

    With `live` (the brain as it stands before the night) the night's working copy is compared with a measurement of
    that brain taken now, so the gate judges what the night changed. Comparing with a stored run from an earlier day
    blocked every night once ordinary daytime growth had moved the battery by more than the margin. Without `live`
    the stored baseline is the reference. The baseline file is kept as a record of the best published state."""
    rows = load(mem, 'dev'); cur = measure(mem, rows, with_old=False)
    base_file = mem.root / 'system' / 'eval' / 'gate-baseline.json'
    base = aios_mem.read_json(base_file, None)
    ref = dict(measure(live, rows, with_old=False), at='before the night') if live is not None else base
    # Compared in whole cases: the stored shares are rounded to three decimals, which made a loss of exactly two cases fail.
    hits = lambda m, k: round(m[k] * m['positives'])
    ok = ref is None or all(hits(cur, k) >= hits(ref, k) - GATE_MARGIN for k in ('new_recall3', 'new_recall10'))
    if ok and (base is None or live is not None or cur['new_recall10'] >= base['new_recall10']):
        aios_mem.atomic_write(base_file, json.dumps(dict(cur, at=time.strftime('%Y-%m-%d %H:%M')), ensure_ascii=False, indent=2) + '\n')
    return ok, cur, ref

def main():
    a = sys.argv[1:]; cmd = a[0] if a else 'run'
    mem = aios_mem.Memory()
    if cmd == 'battery':
        print('cases in the battery:', build_battery(mem, '--force' in a)); return
    if not battery_path(mem).exists(): build_battery(mem)
    mem.index()
    if cmd == 'gate':
        ok, cur, base = gate(mem)
        print(json.dumps({'ok': ok, 'now': cur, 'base': base}, ensure_ascii=False)); sys.exit(0 if ok else 1)
    split = a[a.index('--split') + 1] if '--split' in a else 'dev'
    res = measure(mem, load(mem, split))
    print(json.dumps(res, ensure_ascii=False) if '--json' in a else '\n'.join(f'{k:<18}{v}' for k, v in res.items()))

if __name__ == '__main__':
    main()
