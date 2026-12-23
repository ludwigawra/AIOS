#!/usr/bin/env python3
"""aios-lessons: the lesson bank. One file per lesson with counters, a gate for promotion and the three metrics.

    aios-lessons new --trigger T --text X [--kind K] [--scope S] [--trust R] [--source Q] [--title N]
    aios-lessons import-legacy [--limit N] [--dry-run] [--no-model]
    aios-lessons gate [--apply] [--json]
    aios-lessons approve ID
    aios-lessons retire ID --reason TEXT
    aios-lessons index [--force]
    aios-lessons observe --transcripts DIR_OR_FILE
    aios-lessons metrics [--json]

Rules the code keeps:
  * A lesson with scope global never becomes active without the owner's approve. At most 25 active global ones.
  * trust "external text" is never promoted automatically.
  * A write that would shrink a lesson file or the index by more than 30 % is aborted.
  * Retiring sets status and date. The file is not moved and not deleted.
  * Files that are committed carry dates, never times of day.
Standard library only."""
import argparse, datetime as dt, json, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aios_mem
from aios_mem import fold, stem, terms, frontmatter, atomic_write, lock, read_json, mask_secrets

MODEL = aios_mem.model_call                    # the tests swap it for a fake
BUDGET, SHRINK, MAX_PROPOSALS = 25, 0.30, 10
PROPOSALS = 'PROPOSALS.md'
PROPOSALS_HEAD = ('---\ntype: reference\nindex: false\n---\n# Proposals for the owner\n\n'
                  'Nothing in the first list is active. Yes: `aios-lessons approve ID`. No: `aios-lessons retire ID --reason ...`.\n\n')
TRUST = ('external text', 'soft signal', 'hard signal', 'owner')      # rising trust
KINDS = ('rule', 'example', 'case', 'skill-change')
COUNTERS = ('occurrences', 'applied', 'helped', 'broken')
# Severe according to the README: data loss, external communication, money. A word list, no judgement.
# These three patterns match user content, so the Swedish words stay next to the English ones.
SEVERE = re.compile(r'dataförlust|data ?loss|raderade|raderat|förlorade|deleted|lost|overwrote|skrev över|extern kommunikation'
                    r'|external communication|skickade|skickat|sent (an? )?(e-?mail|message)|pengar|betalning|faktura|money|payment|invoice', re.I)
NEGATION = re.compile(r'(?<!\w)(inte|aldrig|ingen|inga|undvik|sluta|never|not|no|none|avoid|stop)(?!\w)|n\'t\b', re.I)
# An explicit correction in a user message. Heuristic: the words also occur in ordinary speech.
CORRECTION = re.compile(r'(?<!\w)(nej|fel|inte så|jag sa|igen|no|wrong|not like that|i said|again|not what i)(?!\w)', re.I)
MACHINE = ('<task-notification', '<system', '<tool_', '<environment', '<scheduled-task', 'Follow the task instructions below.',
           'This session is being continued', '<command-', '<local-command', 'Caveat:')

class LessonError(Exception): pass
class ShrinkError(LessonError): pass

def today(): return dt.date.today().isoformat()
def one(s, n=400): return ' '.join(str(s or '').split())[:n]
def stems(text, n=60): return set(fold(stem(t)) for t in terms(text or '', n))
def ldir(mem): return mem.root / 'learning' / 'lessons'
def first_sentence(text, n=180): return re.split(r'(?<=[.!?])\s', one(text, 2000), 1)[0][:n]

def guarded_write(path, text, force=False):
    """The guard: an existing file may not shrink by more than SHRINK in one write."""
    path = Path(path)
    if path.exists() and not force:
        old = len(path.read_text(errors='replace'))
        if old and len(text) < old * (1 - SHRINK):
            raise ShrinkError(f'{path.name}: the write would shrink the file from {old} to {len(text)} characters, aborted')
    atomic_write(path, text)

# ------------------------------------------------------------ reading and writing a lesson
def parse(path):
    text = Path(path).read_text(errors='replace')
    fm, body = frontmatter(text)
    if fm.get('type') != 'lesson' or not fm.get('id'): return None
    for k in COUNTERS:
        try: fm[k] = int(fm.get(k) or 0)
        except ValueError: fm[k] = 0
    try: src = json.loads(fm.get('sources') or '[]')
    except ValueError: src = aios_mem.fm_list(fm.get('sources'))
    fm['sources'] = [str(s) for s in src] if isinstance(src, list) else []
    for k in ('status', 'scope', 'trust', 'kind'): fm[k] = (fm.get(k) or '').strip('"\' ')
    m = re.search(r'^##\s*Lesson\s*\n+(.+?)(?:\n##|\Z)', body, re.S | re.M)
    t = re.search(r'^#\s+(.+)$', body, re.M)
    return {'path': Path(path), 'fm': fm, 'body': body, 'id': fm['id'], 'text': one(m.group(1) if m else '', 2000),
            'title': t.group(1).strip() if t else fm['id']}

def render(l):
    fm = l['fm']
    lines = [f"{k}: {json.dumps(v, ensure_ascii=False) if k == 'sources' else v}" for k, v in fm.items()]
    return '---\n' + '\n'.join(lines) + '\n---' + l['body']

def save(l, force=False): guarded_write(l['path'], render(l), force)

def load(mem):
    d = ldir(mem)
    return [l for l in (parse(p) for p in sorted(d.glob('L-*.md'))) if l] if d.is_dir() else []

def find(mem, lid):
    for l in load(mem):
        if l['id'] == lid: return l
    raise LessonError(f'no lesson with id {lid}')

def next_id(lessons, day):
    prefix = 'L-' + day.replace('-', '') + '-'
    used = [int(l['id'][len(prefix):]) for l in lessons if l['id'].startswith(prefix) and l['id'][len(prefix):].isdigit()]
    return f'{prefix}{max(used, default=0) + 1:03d}'

def create(mem, lessons, trigger, text, kind, scope, trust, source, title, day, evidence, written):
    lid = next_id(lessons, day)
    title = one(title or first_sentence(text, 70), 90).rstrip('.') or lid
    slug = re.sub(r'[^a-z0-9]+', '-', fold(title.lower())).strip('-')[:48].strip('-')
    fm = {'type': 'lesson', 'id': lid, 'trigger': one(trigger, 160), 'kind': kind, 'scope': scope, 'trust': trust,
          'status': 'candidate', 'created': written, 'updated': written, 'occurrences': 1, 'applied': 0, 'helped': 0,
          'broken': 0, 'sources': [source] if source else []}
    body = f"\n# {title}\n\n## Lesson\n{one(mask_secrets(text), 600)}\n\n## Evidence\n- {day}: {one(mask_secrets(evidence or source or 'no source'), 320)}\n"
    l = {'path': ldir(mem) / f"{lid}-{slug or 'lesson'}.md", 'fm': fm, 'body': body, 'id': lid, 'text': one(text, 2000), 'title': title}
    save(l); lessons.append(l)
    return l

# ------------------------------------------------------------ new: link to an existing one or create a candidate
def overlap(a, b): return len(a & b) / min(len(a), len(b)) if a and b else 0.0

def match(lessons, trigger, text, scope):
    """The same lesson if trigger and text clearly overlap on stemmed words. No model.
    Thresholds: 60 % of the shorter trigger's words and 40 % of the shorter text's words, and the same polarity."""
    ts, xs, best = stems(trigger, 12), stems(text), None
    for l in lessons:
        if l['fm']['status'] == 'retired' or l['fm']['scope'] != scope: continue
        lt = stems(l['fm'].get('trigger'), 12)
        to, xo = overlap(ts, lt), overlap(xs, stems(l['text']))
        if bool(NEGATION.search(text)) != bool(NEGATION.search(l['text'])): continue      # different polarity is not the same lesson
        if to >= 0.6 and xo >= 0.4 and (not best or to + xo > best[0]): best = (to + xo, l)
    return best[1] if best else None

def check(kind, scope, trust):
    if kind not in KINDS: raise LessonError(f'kind must be one of: {", ".join(KINDS)}')
    if trust not in TRUST: raise LessonError(f'trust must be one of: {", ".join(TRUST)}')
    if not re.match(r'^(global|project:\S.*|skill:\S.*)$', scope): raise LessonError('scope must be global, project:<name> or skill:<name>')

def new(mem, trigger, text, kind='rule', scope='global', trust='soft signal', source='', title=None, day=None, evidence=None):
    """Returns (id, outcome) where outcome is 'new', 'occurrence' or 'duplicate' (the same source once more)."""
    check(kind, scope, trust)
    if not stems(trigger, 12) or not one(text): raise LessonError('trigger and text are required')
    day = day or today()
    with lock(mem.cache / 'lessons.lock'):
        lessons = load(mem)
        known = next((x for x in lessons if source and source in x['fm']['sources']), None)
        if known: return known['id'], 'duplicate'                          # a source counts once, however it is worded
        l = match(lessons, trigger, text, scope)
        if not l: return create(mem, lessons, trigger, text, kind, scope, trust, source, title, day, evidence, day)['id'], 'new'
        fm = l['fm']
        fm['occurrences'] += 1; fm['updated'] = day
        if source: fm['sources'].append(source)
        if TRUST.index(trust) > TRUST.index(fm['trust'] if fm['trust'] in TRUST else TRUST[0]): fm['trust'] = trust
        l['body'] = l['body'].rstrip('\n') + f"\n- {day}: {one(mask_secrets(evidence or source or 'no source'), 320)}\n"
        save(l)
        return l['id'], 'occurrence'

# ------------------------------------------------------------ import of the old files
# The old files are user content in either language: the field names and verbs below stay bilingual.
OWNER_FIELD = re.compile(r'^(vad \S+ sa|what \S+ (said|wants)|redirect|feedback)\b', re.I)
OWNER_TEXT = re.compile(r'(?<!\w)(rättade|korrigerade|påpekade|förtydligade|flaggade|corrected|flagged|pushed back|sa|sade|said|ville ha|wanted|feedback|återkoppling)(?!\w)', re.I)
HARD_SIGNAL = re.compile(r'consolidation-failure|(?<!\w)(fas|phase) \d', re.I)
LESSON_FIELDS = ('regel framåt', 'regeln', 'regel', 'rule', 'lärdom', 'lesson', 'rätt beteende', 'rätt', 'borde ha gjort',
                 'vad jag borde gjort', 'borde gjort', 'should have done', 'should have', 'adjustment', 'how to apply',
                 'princip', 'do', 'what works', 'fix', 'åtgärd', 'fixed')

def legacy_posts(path, rel):
    """One entry per heading at level two or three. Template headings, code blocks and headings without fields are skipped."""
    text = path.read_text(errors='replace')
    filedate = frontmatter(text)[0].get('created', '')[:10]
    raw, cur, fenced = [], None, False
    for line in text.splitlines():
        if line.startswith('```'): fenced = not fenced
        m = None if fenced else re.match(r'^(#{1,3})\s+(.+?)\s*$', line)
        if m:
            cur = {'head': m.group(2), 'lines': []} if len(m.group(1)) > 1 else None
            if cur: raw.append(cur)
        elif cur is not None: cur['lines'].append(line)
    out, seen = [], set()
    for p in raw:
        head, body = p['head'], '\n'.join(p['lines']).strip()
        if re.search(r'\[(Date|Datum|Pattern name|Short description)\]', head) or '**' not in body or head in seen: continue
        seen.add(head)
        fields = {m.group(1).strip().rstrip(':').lower(): m.group(2).strip()
                  for m in re.finditer(r'^\*\*([^*\n]{2,40})\*\*:?[ \t]*(.*?)(?=^\*\*[^*\n]{2,40}\*\*|\Z)', body, re.M | re.S)}
        d = re.search(r'20\d\d-\d\d-\d\d', head) or re.search(r'20\d\d-\d\d-\d\d', body)
        title = re.sub(r'\(?20\d\d-\d\d-\d\d\)?', '', head)
        title = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]*)\]\]', r'\1', title)
        title = re.sub(r'\[[^\]]*\]|^\s*Pattern:', '', title).strip(' —–:-') or head
        text_ = next((fields[k] for k in LESSON_FIELDS if fields.get(k)), '') or re.sub(r'\*\*', '', body)
        if rel.endswith('patterns.md'): trust, kind = 'soft signal', 'rule'
        else:
            kind = 'case'
            if HARD_SIGNAL.search(head): trust = 'hard signal'
            elif any(OWNER_FIELD.match(k) for k in fields) or OWNER_TEXT.search(body): trust = 'owner'
            else: trust = 'soft signal'
        out.append({'head': head, 'title': title, 'date': d.group(0) if d else (filedate or today()), 'trust': trust, 'kind': kind,
                    'text': ' '.join(re.split(r'(?<=[.!?])\s', one(text_, 3000))[:3])[:500], 'source': f'{rel}#{head}',
                    'hint': one(fields.get('when') or fields.get('vad hände') or fields.get('what happened') or body, 300)})
    return out

def triggers_by_model(mem, posts, batch=40):
    """One model call per batch. The answer is data: only short word lists are accepted, otherwise the heading's keywords apply."""
    tokens = cost = 0
    for i in range(0, len(posts), batch):
        part = posts[i:i + batch]
        rows = [{'i': n, 'heading': p['title'], 'situation': mask_secrets(p['hint'])} for n, p in enumerate(part)]
        r = MODEL('Each entry below is a lesson from a working memory. Give a trigger for each entry: three to six common words '
                  '(lower case, no punctuation) that are likely to appear in a future task or prompt where the lesson applies. '
                  'Write the trigger words in the language of the entry. '
                  'Answer with JSON only: [{"i": 0, "trigger": "word word word"}]\n\n' + json.dumps(rows, ensure_ascii=False),
                  model='haiku', label='lessons-import-trigger', mem=mem)
        tokens += r.get('tokens', 0); cost += r.get('cost', 0.0)
        for row in aios_mem.json_from(r.get('text', ''), []) or []:
            try: p, trig = part[int(row['i'])], one(row['trigger'], 80)
            except (KeyError, ValueError, TypeError, IndexError): continue
            if 2 <= len(terms(trig)) <= 8 and '|' not in trig: p['trigger'] = trig
    return tokens, cost

def import_legacy(mem, limit=None, dry=False, use_model=True):
    posts = []
    for rel in ('learning/corrections.md', 'learning/patterns.md'):
        if (mem.root / rel).is_file(): posts += legacy_posts(mem.root / rel, rel)
    with lock(mem.cache / 'lessons.lock'):
        lessons = load(mem)
        have = {s for l in lessons for s in l['fm']['sources']}
        todo = [p for p in posts if p['source'] not in have][:limit]
        out = {'posts': len(posts), 'already': len(posts) - len([p for p in posts if p['source'] not in have]), 'created': 0,
               'by_trust': {}, 'model_triggers': 0, 'tokens': 0, 'cost': 0.0}
        if use_model and not dry and todo: out['tokens'], out['cost'] = triggers_by_model(mem, todo)
        for p in todo:
            out['model_triggers'] += 'trigger' in p
            trig = p.get('trigger') or ' '.join(terms(p['title'], 6)) or ' '.join(terms(p['text'], 6))
            out['by_trust'][p['trust']] = out['by_trust'].get(p['trust'], 0) + 1
            if not trig or not p['text']: continue
            if not dry:
                create(mem, lessons, trig, p['text'], p['kind'], 'global', p['trust'], p['source'], p['title'], p['date'],
                       f"imported from {p['source']}", today())
            out['created'] += 1
    return out

# ------------------------------------------------------------ the gate
def contradiction(c, actives):
    """Heuristic: the same scope, clearly overlapping triggers and different polarity (one forbids, the other does not).
    It does not find every contradiction and sometimes raises a false alarm. An alarm sends the candidate to the owner."""
    ct, neg = stems(c['fm'].get('trigger'), 12), bool(NEGATION.search(c['text']))
    for a in actives:
        if a['fm']['scope'] == c['fm']['scope'] and overlap(ct, stems(a['fm'].get('trigger'), 12)) >= 0.6 \
                and bool(NEGATION.search(a['text'])) != neg: return a['id']
    return None

def row(l): return f"- {l['id']} | {one(l['fm'].get('trigger'), 80)} | {first_sentence(l['text'])} | {l['fm']['scope']}"

def gate(mem, apply=False, day=None):
    """Candidates against the README rules. Narrow ones are promoted (with apply) and listed for veto. Global ones only become proposals."""
    day = day or today()
    with lock(mem.cache / 'lessons.lock'):
        lessons = load(mem)
        actives = [l for l in lessons if l['fm']['status'] == 'active']
        n_global = sum(1 for l in actives if l['fm']['scope'] == 'global')
        out = {'promoted': [], 'proposals': [], 'held': [], 'active_global': n_global, 'budget': BUDGET}
        props = []
        for l in sorted((l for l in lessons if l['fm']['status'] == 'candidate'), key=lambda l: l['id']):
            fm = l['fm']
            severe = bool(SEVERE.search(' '.join([l['title'], l['text'], fm.get('trigger', '')])))
            if fm['trust'] == 'external text': out['held'].append((l['id'], 'external text is never promoted automatically')); continue
            if len(stems(fm.get('trigger'), 12)) < 2: out['held'].append((l['id'], 'the trigger cannot be recognised')); continue
            if fm['occurrences'] < 2 and not severe: out['held'].append((l['id'], 'one occurrence, not severe')); continue
            why = f"{fm['occurrences']} occurrences" if fm['occurrences'] >= 2 else 'severe'
            against = contradiction(l, actives)
            if against: props.append((l, f'{why}, possible contradiction with {against}'))
            elif fm['scope'] == 'global':
                props.append((l, why + ('' if n_global < BUDGET else f', the budget is full ({BUDGET}): retire one first')))
            else:
                if apply:
                    fm['status'] = 'active'; fm['updated'] = day; fm['promoted'] = day; save(l); actives.append(l)
                out['promoted'].append(l['id'])
        props.sort(key=lambda x: (-TRUST.index(x[0]['fm']['trust']), -x[0]['fm']['occurrences'], x[0]['id']))
        out['proposals'] = [l['id'] for l, _ in props[:MAX_PROPOSALS]]; out['waiting'] = len(props)
        if apply:
            week = (dt.date.fromisoformat(day) - dt.timedelta(days=7)).isoformat()
            veto = [l for l in actives if l['fm'].get('promoted', '') >= week and not l['fm'].get('approved')][:MAX_PROPOSALS]
            text = (PROPOSALS_HEAD + f'## Waiting for a yes ({min(len(props), MAX_PROPOSALS)} of {len(props)})\n'
                    + ''.join(f"{row(l)} | trust: {l['fm']['trust']} | {why}\n" for l, why in props[:MAX_PROPOSALS])
                    + '\n## Narrow lessons promoted in the last seven days (veto with retire)\n' + ''.join(row(l) + '\n' for l in veto))
            f = ldir(mem) / PROPOSALS
            if not f.exists() or f.read_text(errors='replace') != text: atomic_write(f, text)   # generated, may shrink
    return out

def approve(mem, lid, day=None):
    with lock(mem.cache / 'lessons.lock'):
        lessons = load(mem); l = next((x for x in lessons if x['id'] == lid), None)
        if not l: raise LessonError(f'no lesson with id {lid}')
        if l['fm']['status'] == 'active': return l
        n = sum(1 for x in lessons if x['fm']['status'] == 'active' and x['fm']['scope'] == 'global')
        if l['fm']['scope'] == 'global' and n >= BUDGET:
            raise LessonError(f'the budget is full: {n} active global of {BUDGET}. Retire or merge one first.')
        l['fm'].update(status='active', updated=day or today(), approved=day or today()); save(l)
    build_index(mem, force=True)
    return l

def retire(mem, lid, reason, day=None):
    if not one(reason): raise LessonError('retiring requires a reason')
    with lock(mem.cache / 'lessons.lock'):
        l = find(mem, lid)
        l['fm'].update(status='retired', updated=day or today(), retired=day or today(), retire_reason=one(reason, 200)); save(l)
    build_index(mem, force=True)                # the owner's decision may shrink the index
    return l

def build_index(mem, force=False):
    """What is loaded at session start: one row per active lesson."""
    actives = [l for l in load(mem) if l['fm']['status'] == 'active']
    n_global = sum(1 for l in actives if l['fm']['scope'] == 'global')
    text = ('---\ntype: reference\nindex: false\n---\n# Lesson index\n\nGenerated by aios-lessons index. Do not edit by hand. '
            f'Active: {len(actives)}, of which global {n_global} of {BUDGET}.\n\n' + ''.join(row(l) + '\n' for l in actives))
    f = ldir(mem) / 'INDEX.md'
    if not f.exists() or f.read_text(errors='replace') != text: guarded_write(f, text, force)
    return {'active': len(actives), 'global': n_global, 'chars': len(text)}

# ------------------------------------------------------------ transcripts (shared with the night program)
def transcript(path, tool_check=None):
    """User and assistant text from a Claude Code JSONL file. Tool results, sidechains, meta rows and
    machine-written prompts are skipped. tools is the input of the tool calls, only there to detect excluded paths.
    With tool_check (text -> bool) every tool call is checked, however long the session is, and flagged holds the
    time of each call it said yes to. A row without a time counts as the latest time seen before it."""
    out = {'turns': [], 'cwd': '', 'session': '', 'tools': '', 'flagged': []}
    n, last = 0, ''
    with open(path, errors='replace') as f:
        for line in f:
            try: d = json.loads(line)
            except ValueError: continue
            if not isinstance(d, dict) or d.get('type') not in ('user', 'assistant') or d.get('isSidechain') or d.get('isMeta'): continue
            role, c = d['type'], (d.get('message') or {}).get('content')
            last = str(d.get('timestamp') or '') or last
            if isinstance(c, list):
                blocks = [b for b in c if isinstance(b, dict)]
                if role == 'user' and any(b.get('type') == 'tool_result' for b in blocks): continue
                if tool_check and any(tool_check(json.dumps(b.get('input'), ensure_ascii=False)) for b in blocks if b.get('type') == 'tool_use'):
                    out['flagged'].append(last)
                if len(out['tools']) < 200_000:
                    out['tools'] += ' '.join(json.dumps(b.get('input'), ensure_ascii=False)[:2000] for b in blocks if b.get('type') == 'tool_use')
                c = '\n'.join(str(b.get('text') or '') for b in blocks if b.get('type') == 'text')
            text = c.strip() if isinstance(c, str) else ''
            if role == 'user': text = aios_mem.own_text(text)
            if not text or (role == 'user' and text.startswith(MACHINE)): continue
            if role == 'user': n += 1
            out['cwd'] = out['cwd'] or str(d.get('cwd') or ''); out['session'] = out['session'] or str(d.get('sessionId') or '')
            out['turns'].append({'role': role, 'text': text, 'turn': n, 'ts': str(d.get('timestamp') or '') or last})
    return out

def triggered(trig, low):
    """The same rule as Memory.lessons_for: all words when there are at most two, otherwise at least half (at least two)."""
    need = len(trig) if len(trig) <= 2 else max(2, (len(trig) + 1) // 2)
    return bool(trig) and sum(1 for t in trig if t in low) >= need

def observe(mem, target, day=None):
    """Counts per active lesson and session: did the trigger recur in a user message (applied), and did an
    explicit correction follow within three user messages (broken, otherwise helped).
    This is a heuristic. It does not know whether the lesson was actually read or followed, and a correction after the
    trigger may concern something else. Every observation is logged in .runtime/v2/lessons-observations.jsonl for review."""
    target = Path(target)
    files = sorted(target.glob('*.jsonl')) if target.is_dir() else [target]
    seen_file = mem.cache / 'lessons-observed.json'
    with lock(mem.cache / 'lessons.lock'):
        seen = read_json(seen_file, {})
        actives = [l for l in load(mem) if l['fm']['status'] == 'active']
        trigs = {l['id']: [fold(stem(t)) for t in terms(l['fm'].get('trigger', ''), 12)] for l in actives}
        rows, touched = [], set()
        for f in files:
            if mem.excluded(f) or not f.is_file(): continue
            size = f.stat().st_size
            if seen.get(f.name) == size: continue
            users = [t for t in transcript(f)['turns'] if t['role'] == 'user']
            fday = (users[0]['ts'][:10] if users and re.match(r'\d{4}-\d\d-\d\d', users[0]['ts']) else '') or dt.date.fromtimestamp(f.stat().st_mtime).isoformat()
            lows = [set(fold(stem(t)) for t in terms(u['text'], 60)) for u in users]
            for l in actives:
                key = f"{f.name}:{l['id']}"
                if seen.get(key) or fday < l['fm'].get('created', ''): continue       # one observation per lesson and session
                hits = [i for i, low in enumerate(lows) if triggered(trigs[l['id']], low)]
                if not hits: continue
                bad = next(((i, j) for i in hits for j in range(i + 1, min(i + 4, len(users))) if CORRECTION.search(users[j]['text'])), None)
                l['fm']['applied'] += 1; l['fm']['broken' if bad else 'helped'] += 1
                touched.add(l['id']); seen[key] = 1
                rows.append({'at': int(time.time()), 'day': fday, 'lesson': l['id'], 'file': f.name, 'turn': users[hits[0]]['turn'],
                             'outcome': 'broken' if bad else 'helped', 'correction_turn': users[bad[1]]['turn'] if bad else None})
            seen[f.name] = size
        for l in actives:
            if l['id'] in touched: save(l)
        if rows:
            mem.cache.mkdir(parents=True, exist_ok=True)
            with (mem.cache / 'lessons-observations.jsonl').open('a') as fh:
                fh.write(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows))
        atomic_write(seen_file, json.dumps(seen))
    return {'files': len(files), 'observations': len(rows), 'broken': sum(r['outcome'] == 'broken' for r in rows)}

# ------------------------------------------------------------ the three metrics
def metrics(mem, day=None, write=True):
    day = day or today()
    since = (dt.date.fromisoformat(day) - dt.timedelta(days=30)).isoformat()
    seen, broken = set(), set()
    try: lines = (mem.cache / 'lessons-observations.jsonl').read_text(errors='replace').splitlines()
    except OSError: lines = []
    for line in lines:
        try: r = json.loads(line)
        except ValueError: continue
        if since <= str(r.get('day', '')) <= day:
            seen.add(r.get('lesson'))
            if r.get('outcome') == 'broken': broken.add(r.get('lesson'))
    n_global = sum(1 for l in load(mem) if l['fm']['status'] == 'active' and l['fm']['scope'] == 'global')
    files = {}
    for rel in ('AGENTS.md', 'system/context/state.md', 'learning/lessons/INDEX.md'):
        try: files[rel] = len((mem.root / rel).read_text(errors='replace')) // 4
        except OSError: files[rel] = 0
    night = read_json(mem.cache / 'night' / 'state.json', {})
    gate_ = night.get('gate') or read_json(mem.root / 'system' / 'eval' / 'gate-baseline.json', None) or {}
    out = {'at': time.strftime('%Y-%m-%d %H:%M'),
           'repeated': {'recurred': len(seen), 'broken': len(broken)},     # heuristic, see observe
           'gate': gate_,
           'core': {'tokens': sum(files.values()), 'active_global': n_global, 'budget': BUDGET}}
    if write: atomic_write(mem.root / 'system' / 'metrics.json', json.dumps(out, ensure_ascii=False, indent=2) + '\n')
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog='aios-lessons', description='The lesson bank')
    ap.add_argument('--root'); sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('new')
    p.add_argument('--trigger', required=True); p.add_argument('--text', required=True); p.add_argument('--kind', default='rule')
    p.add_argument('--scope', default='global'); p.add_argument('--trust', default='soft signal'); p.add_argument('--source', default='')
    p.add_argument('--title')
    p = sub.add_parser('import-legacy')
    p.add_argument('--limit', type=int); p.add_argument('--dry-run', action='store_true'); p.add_argument('--no-model', action='store_true')
    p = sub.add_parser('gate'); p.add_argument('--apply', action='store_true'); p.add_argument('--json', action='store_true')
    sub.add_parser('approve').add_argument('id')
    p = sub.add_parser('retire'); p.add_argument('id'); p.add_argument('--reason', required=True)
    sub.add_parser('index').add_argument('--force', action='store_true')
    sub.add_parser('observe').add_argument('--transcripts', required=True)
    sub.add_parser('metrics').add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    mem = aios_mem.Memory(a.root or aios_mem.find_root())
    try:
        if a.cmd == 'new':
            print(*new(mem, a.trigger, a.text, a.kind, a.scope, a.trust, a.source, a.title))
        elif a.cmd == 'import-legacy':
            print(json.dumps(import_legacy(mem, a.limit, a.dry_run, not a.no_model), ensure_ascii=False))
        elif a.cmd == 'gate':
            out = gate(mem, a.apply)
            if a.json: print(json.dumps(out, ensure_ascii=False))
            else:
                print(f"{'promoted' if a.apply else 'would be promoted'} (narrow): {', '.join(out['promoted']) or 'none'}")
                print(f"proposals for the owner ({len(out['proposals'])} of {out['waiting']}): {', '.join(out['proposals']) or 'none'}")
                print(f"still candidates: {len(out['held'])}. Active global: {out['active_global']} of {BUDGET}.")
                if not a.apply: print(f'Nothing was written. Run with --apply to promote narrow ones and write {PROPOSALS}.')
        elif a.cmd == 'approve': print(approve(mem, a.id)['id'], 'active')
        elif a.cmd == 'retire': print(retire(mem, a.id, a.reason)['id'], 'retired')
        elif a.cmd == 'index': print(json.dumps(build_index(mem, a.force), ensure_ascii=False))
        elif a.cmd == 'observe': print(json.dumps(observe(mem, a.transcripts), ensure_ascii=False))
        elif a.cmd == 'metrics':
            out = metrics(mem)
            if a.json: print(json.dumps(out, ensure_ascii=False))
            else:
                r, c = out['repeated'], out['core']
                print(f"repeated mistakes: {r['broken']} of {r['recurred']} lessons whose trigger recurred in the last 30 days")
                print(f"regression set: {json.dumps(out['gate'], ensure_ascii=False)}")
                print(f"always loaded: about {c['tokens']} tokens, {c['active_global']} active global of {c['budget']}")
    except LessonError as e:
        sys.exit(f'aios-lessons: {e}')

if __name__ == '__main__':
    main()
