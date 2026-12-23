#!/usr/bin/env python3
"""aios-mem: the core of the memory layer. Settings, search index, search command and pointers per prompt.

    aios-mem index [--force]                     rebuild the search index (.runtime/v2/index.sqlite)
    aios-mem search QUERY [--type T] [--project P] [--since D] [--until D] [--limit N]
                          [--related] [--all] [--json]
    aios-mem push --session KEY --prompt TEXT     at most three pointers for a prompt, or nothing
    aios-mem settings [get KEY | set KEY VALUE]
    aios-mem sources [refresh] [--json]           connected data sources and how important they are
    aios-mem status [--json]

Rules the code keeps:
  * The raw text is the memory. The index is derived and can always be rebuilt from the files.
  * No model is called in the read path (search, push).
  * private/ and COMPANY-BRAIN-SHARED/ are never read.
  * CompanyOS/ and Linked/ may lie inside the brain folder but are not the brain: they are never indexed, written or committed.
  * Everything new is off until it is switched on in <brain>/system/aios-settings.json.
Standard library only. The same file runs on a laptop and on a server."""
import contextlib, datetime as dt, fcntl, hashlib, json, os, re, sqlite3, subprocess, sys, tempfile, time, unicodedata
from pathlib import Path

def find_root():
    env = os.environ.get('AIOS_BRAIN')
    if env: return Path(env).resolve()
    here = Path(__file__).resolve()
    for p in here.parents:
        if (p / 'AGENTS.md').is_file() and (p / 'system').is_dir(): return p
    return Path.home() / 'AI-OS'

ROOT = find_root()
EXCLUDED = ('private', 'COMPANY-BRAIN-SHARED')
# Folders of their own that may lie inside the brain folder, so that a session sees them where it works: the organisation's
# shared folder and the folders the user linked. They are not the brain: its programs never index, write or commit them.
# They are not secret either, so a session that works in them is consolidated like any other (EXCLUDED is the secret list).
SHARED = ('CompanyOS', 'Linked')
SETTINGS_FILE = 'system/aios-settings.json'
DEFAULT_SETTINGS = {
    'version': 1,
    # The sleep cycle. engine v1 = the old agent phases, v2 = the night program (aios-night).
    # host says which machine owns the night. Only that machine runs it.
    'sleep': {'enabled': False, 'engine': 'v1', 'host': 'mac', 'start': '02:00', 'giveup': '11:00'},
    # The memory. push: v1 (old excerpts), v2 (pointers), off. candidates: off, shadow (writes, nobody reads), on.
    # core: v1 (fixed text at start) or v2 (state file and lesson index).
    'memory': {'push': 'v1', 'candidates': 'off', 'core': 'v1',
               'push_threshold': 0.75, 'push_gap': 0.12, 'push_per_turn': 3, 'push_per_session': 12,
               # Hubs mentioned in almost everything say nothing: pages with more inbound links than this are not pointed out.
               # Measured 2026-11-12 on 466 real prompts: the caps gave 0 false person pointers and 9 false company pointers.
               'push_hub_people': 150, 'push_hub_companies': 30,
               'candidate_model': 'haiku', 'candidates_per_day': 400},
    # Data sources: name -> {importance: important | sometimes | off, note}. Filled in from the web view.
    'sources': {},
    'onboarding': {'state': 'not started'},
}
# Stopwords match user content, so both languages stay: Swedish first, English after.
STOP = set('''och att det den som ett en jag du vi ni till med för från har hade ska
kan inte detta denna också eller om så på av är var vara vad hur när mig dig mitt
min mina ditt dina våra sin sitt sina nu här där även skulle vill tänker göra
the and for with this that have has are was were what how when from your you
our can could should would about into then please just gör hjälp använda bättre
system systemet aios claude codex fil filer finns väldigt gärna okej tack bra kör kolla
typ liksom alltså bara lite sen sedan igen ändå gjort hjälpa låter tycker tror känns borde
kanske behöver vet säga säger ser kommer blir blev tar får gick går något några någon
vilket vilka vilken sådan sådant helt mycket väl ju men fast dock alla allt
not also but all any some there here been will want think make does did help use using better
file files very okay thanks good run check only little again still done need needs know say says see
something someone which such quite much well though everything its they them their these those had
may might must than'''.split())
SUFFIXES = ('arnas', 'ernas', 'ornas', 'arna', 'erna', 'orna', 'ande', 'ende', 'ning', 'ade',
            'ar', 'er', 'or', 'en', 'et', 'na', 'ts', 'as', 'es', 's', 'n', 't', 'a', 'e')
# The type drives both filter and weight. Lessons and decisions are short and steer behaviour, log rows weigh least.
TYPE_WEIGHT = {'lesson': 1.30, 'decision': 1.25, 'entity': 1.10, 'episode': 1.0, 'meeting': 1.0,
               'project': 1.0, 'reference': 0.95, 'system': 0.9, 'session': 0.9, 'archive': 0.8}
# Recency per type: half-life in days. None = does not age.
HALF_LIFE = {'episode': 45, 'session': 30, 'archive': 60, 'meeting': 120}
DEAD_STATUS = ('superseded', 'redirect', 'retired', 'retracted', 'archived')

def fold(word):
    return ''.join(c for c in unicodedata.normalize('NFKD', word) if not unicodedata.combining(c))

def stem(word):
    if len(word) < 6: return word
    for s in SUFFIXES:
        if word.endswith(s) and len(word) - len(s) >= 4: return word[:-len(s)]
    return word

def terms(text, limit=24):
    return list(dict.fromkeys(x for x in re.findall(r'[^\W\d_]+', text.lower()) if len(x) >= 3 and x not in STOP))[:limit]

# A row that no longer holds stays on its page as history but is not searched: a hit is an excerpt, and an excerpt
# cut before the status would pass off what was withdrawn as what is known. The line stays empty, so line numbers hold.
DEAD_ROW = re.compile(r'^- .*\| *status: *(?:' + '|'.join(DEAD_STATUS) + r')\b.*$', re.M)
def living(body): return DEAD_ROW.sub('', body)
# The Claude app puts its own note before the first message of a session, and wraps pasted text in a tag. Neither makes the
# message a machine's: the note goes, the tag goes, and what the person wrote or pasted is left.
APP_NOTE = re.compile(r'\A\s*<system-reminder>.*?</system-reminder>\s*', re.S)
PASTE_TAG = re.compile(r'</?pasted_content\b[^>]*>')
def own_text(text):
    while True:
        rest = APP_NOTE.sub('', text, count=1)
        if rest == text: return PASTE_TAG.sub('', text).strip()
        text = rest
def digest(s): return hashlib.sha256(s.encode()).hexdigest()[:24]

def read_json(path, default):
    try: return json.loads(Path(path).read_text())
    except (OSError, ValueError): return default

def atomic_write(path, text, mode=0o644):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.tmp-')
    try:
        with os.fdopen(fd, 'w') as f: f.write(text)
        os.chmod(tmp, mode); os.replace(tmp, path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

@contextlib.contextmanager
def lock(path, blocking=True):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a') as f:
        try: fcntl.flock(f, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False; return
        try: yield True
        finally: fcntl.flock(f, fcntl.LOCK_UN)

def merge(base, over):
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out

def frontmatter(text):
    """Simple frontmatter reader: key -> raw string. Enough for type, date, status, aliases, tags."""
    if not text.startswith('---'): return {}, text
    end = text.find('\n---', 3)
    if end < 0: return {}, text
    fm = {}
    for line in text[3:end].splitlines():
        m = re.match(r'^([A-Za-z_][\w-]*):\s*(.*)$', line)
        if m: fm[m.group(1)] = m.group(2).strip()
    return fm, text[end + 4:]

def fm_list(value):
    return [x.strip().strip('"\'[]') for x in re.split(r'[,;]', (value or '').strip('[]')) if x.strip().strip('"\'[]')]


class Memory:
    def __init__(self, root=None, cache=None):
        self.root = Path(root or ROOT).resolve()
        self.cache = Path(cache) if cache else self.root / '.runtime' / 'v2'
        self._settings = None
        self._aliases = None
        self.db_timeout = 2          # the hook lowers it: a locked database must never delay a prompt

    # ------------------------------------------------------------ settings
    def settings(self):
        if self._settings is None:
            self._settings = merge(DEFAULT_SETTINGS, read_json(self.root / SETTINGS_FILE, {}))
        return self._settings

    def set_setting(self, dotted, value):
        with lock(self.cache / 'settings.lock'):
            cur = read_json(self.root / SETTINGS_FILE, {})
            node = cur
            parts = dotted.split('.')
            for p in parts[:-1]: node = node.setdefault(p, {})
            node[parts[-1]] = value
            cur.setdefault('version', 1)
            atomic_write(self.root / SETTINGS_FILE, json.dumps(cur, ensure_ascii=False, indent=2) + '\n')
        self._settings = None
        return self.settings()

    # ------------------------------------------------------------ what may be read
    def excluded(self, path):
        p = Path(path).resolve()
        return any(p == (self.root / x) or (self.root / x) in p.parents for x in EXCLUDED)


    def kind(self, rel):
        r = str(rel)
        if r.startswith('learning/lessons/'): return 'lesson'
        if r.startswith('memory/decisions/'): return 'decision'
        if r.startswith(('knowledge/people/', 'knowledge/companies/')): return 'entity'
        if r.startswith('knowledge/meetings/'): return 'meeting'
        if r.startswith('memory/episodes/'): return 'episode'
        if r.startswith('memory/short-term/'): return 'session'
        if r.startswith('archive/'): return 'archive'
        if r.startswith('projects/'): return 'project'
        if r.startswith(('system/', 'routines/')): return 'system'
        return 'reference'

    def sources(self):
        """Everything that can be found: knowledge, projects, decisions, episodes, lessons, risks, session memories
        and archived sessions. Generated indexes and redirects are skipped when the file is read."""
        out = set()
        for rel in ('knowledge', 'projects', 'memory/decisions', 'memory/episodes', 'learning/lessons',
                    'learning/skill-feedback', 'routines', 'archive/sessions', 'blueprints', 'voice'):
            d = self.root / rel
            if d.is_dir(): out.update(d.rglob('*.md'))
        out.update((self.root / 'system').glob('*.md'))
        out.update((self.root / 'system' / 'context').glob('*.md'))
        out.update((self.root / 'memory' / 'short-term').glob('session-*.md'))
        for rel in ('MEMORY.md', 'risks.md', 'learning/patterns.md', 'learning/corrections.md',
                    'memory/short-term/meeting-questions-queue.md', 'memory/short-term/morning-briefing-context.md'):
            out.add(self.root / rel)
        keep = []
        for p in out:
            if not p.is_file() or self.excluded(p): continue
            rel = p.relative_to(self.root)
            if any(part.startswith('.') or part == 'node_modules' for part in rel.parts): continue
            if p.name in ('INDEX.md', 'SKILL.md', 'BRAIN-MAP.md'): continue
            keep.append(p)
        return keep

    # ------------------------------------------------------------ index
    def connect(self):
        self.cache.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.cache / 'index.sqlite', timeout=self.db_timeout)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, stamp TEXT, kind TEXT, date TEXT, '
                     'status TEXT, project TEXT, title TEXT)')
        conn.execute('CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(path UNINDEXED, line UNINDEXED, '
                     'head UNINDEXED, key, body)')
        conn.execute('CREATE TABLE IF NOT EXISTS links(src TEXT, dst TEXT, PRIMARY KEY(src,dst))')
        return conn

    @staticmethod
    def slug(label): return re.sub(r'[^\w.-]+', '-', label.lower()).strip('-')

    def chunk(self, body, first_line):
        """One chunk per heading, with the heading chain as context. Long sections are split at blank lines."""
        out, chain, block, start, fenced = [], [], [], first_line, False
        def flush(at):
            nonlocal block, start
            text = '\n'.join(block).strip()
            if len(text) >= 40: out.append((start, ' › '.join(h for l, h in chain if l > 1 or len(chain) == 1), text))
            block, start = [], at
        size = 0
        for i, line in enumerate(body.splitlines(), first_line):
            if line.startswith('```'): fenced = not fenced
            m = None if fenced else re.match(r'^(#{1,6})\s+(.*)$', line)
            if m:
                flush(i); size = 0
                level = len(m.group(1))
                chain[:] = [(l, h) for l, h in chain if l < level] + [(level, m.group(2).strip())]
                continue
            if size > 2600 and not line.strip() and not fenced:
                flush(i + 1); size = 0
                continue
            if not block: start = i
            block.append(line[:4000]); size += len(line)
        flush(0)
        return out

    def index(self, force=False):
        with lock(self.cache / 'index.lock', False) as ok:
            if not ok: return {'skipped': 'locked'}
            meta = read_json(self.cache / 'index-meta.json', {})
            if not force and time.time() - meta.get('built', 0) < 60: return meta
            files = self.sources()
            changed = 0
            with self.connect() as conn:
                have = {r['path']: r['stamp'] for r in conn.execute('SELECT path, stamp FROM files')}
                if force: have = {}
                live = set()
                for p in files:
                    rel = str(p.relative_to(self.root)); st = p.stat()
                    stamp = f'{st.st_mtime_ns}:{st.st_size}'
                    live.add(rel)
                    if have.get(rel) == stamp: continue
                    conn.execute('DELETE FROM chunks WHERE path=?', (rel,))
                    conn.execute('DELETE FROM links WHERE src=?', (rel,))
                    conn.execute('DELETE FROM files WHERE path=?', (rel,))
                    if st.st_size > 2_000_000: continue
                    text = p.read_text(errors='replace')
                    fm, body = frontmatter(text)
                    status = (fm.get('status') or '').strip('"\' ').lower()
                    if fm.get('index', '').lower() == 'false' or status == 'redirect':
                        conn.execute('INSERT INTO files VALUES(?,?,?,?,?,?,?)', (rel, stamp, 'skip', '', status, '', ''))
                        continue
                    kind = self.kind(rel)
                    m = re.search(r'^#\s+(.+)$', body, re.M)
                    title = (m.group(1).strip() if m else p.stem.replace('-', ' '))[:160]
                    date = (fm.get('updated') or fm.get('date') or fm.get('created') or '')[:10]
                    if not re.match(r'\d{4}-\d\d-\d\d', date):
                        md = re.search(r'(20\d\d-\d\d-\d\d)', p.name)
                        date = md.group(1) if md else dt.date.fromtimestamp(st.st_mtime).isoformat()
                    parts = Path(rel).parts
                    project = parts[1] if parts[0] == 'projects' and len(parts) > 2 else (fm.get('project') or '').strip('"\' ')
                    # The key is what the search should hit beyond the body: title, aliases, tags, path, trigger.
                    key_base = ' '.join([title, ' '.join(fm_list(fm.get('aliases'))), ' '.join(fm_list(fm.get('tags'))),
                                         re.sub(r'[/_.-]+', ' ', rel[:-3]), fm.get('trigger', ''), fm.get('type', ''), date])
                    first = text[:len(text) - len(body)].count('\n') + 1
                    for line, head, chunk in self.chunk(living(body), first):
                        conn.execute('INSERT INTO chunks VALUES(?,?,?,?,?)', (rel, line, head, key_base + ' ' + head, chunk))
                    for label in dict.fromkeys(re.findall(r'\[\[([^\]|#]+)', text)):
                        conn.execute('INSERT OR IGNORE INTO links VALUES(?,?)', (rel, self.slug(label.strip())))
                    conn.execute('INSERT INTO files VALUES(?,?,?,?,?,?,?)', (rel, stamp, kind, date, status, project, title))
                    changed += 1
                for rel in set(have) - live:
                    conn.execute('DELETE FROM chunks WHERE path=?', (rel,))
                    conn.execute('DELETE FROM files WHERE path=?', (rel,))
                    conn.execute('DELETE FROM links WHERE src=?', (rel,))
                n = conn.execute("SELECT count(*) FROM files WHERE kind!='skip'").fetchone()[0]
                c = conn.execute('SELECT count(*) FROM chunks').fetchone()[0]
            meta = {'built': time.time(), 'files': n, 'chunks': c, 'changed': changed}
            atomic_write(self.cache / 'index-meta.json', json.dumps(meta))
            return meta

    # ------------------------------------------------------------ entities
    def aliases(self):
        """alias -> paths, from .tools/entity-lookup.tsv. An alias that is only a first name is weak."""
        if self._aliases is None:
            table = {}
            try:
                for line in (self.root / '.tools/entity-lookup.tsv').read_text().splitlines():
                    a, _, target = line.partition('\t')
                    a = a.strip().lower()
                    if len(a) >= 4 and target.strip():
                        t = table.setdefault(a, [])
                        if target.strip() not in t: t.append(target.strip())
            except OSError: table = self.page_names()        # a brain without the list: the pages themselves are the list
            self._aliases = table
        return self._aliases

    def page_names(self):
        """alias -> paths from the pages under knowledge/: the title, the file name and `aliases:` in the frontmatter."""
        table, self._first = {}, {}
        for d in ('knowledge/people', 'knowledge/companies'):
            for p in sorted((self.root / d).glob('*.md')):
                if p.stem == 'INDEX': continue
                try: fm, body = frontmatter(p.read_text(errors='replace')[:4000])
                except OSError: continue
                rel, m = f'{d}/{p.name}', re.search(r'^# (.+)$', body, re.M)
                extra = fm.get('aliases') or ''
                names = [m.group(1) if m else '', p.stem.replace('-', ' ')] + (extra if isinstance(extra, list) else str(extra).strip('[]').split(','))
                for a in {n.strip(' "\'').lower() for n in names}:
                    if len(a) >= 3: table.setdefault(a, []).append(rel)
                    if d.endswith('people') and ' ' in a and len(a.split()[0]) >= 3:
                        f = self._first.setdefault(a.split()[0], [])
                        if rel not in f: f.append(rel)
        return table

    def named_entities(self, text):
        """Entities mentioned unambiguously: the alias points to one file and is more than a lone first name."""
        low, hits = text.lower(), {}
        for alias, targets in self.aliases().items():
            if len(targets) != 1 or alias not in low: continue
            if not re.search(r'(?<!\w)' + re.escape(alias) + r'(?!\w)', low): continue
            weak = ' ' not in alias and targets[0].startswith('knowledge/people/') and Path(targets[0]).stem != alias
            if not weak: hits[targets[0]] = alias
        # In a brain without the list a first name is enough when only one person has it.
        for first, targets in getattr(self, '_first', {}).items():
            if len(targets) == 1 and targets[0] not in hits and re.search(r'(?<!\w)' + re.escape(first) + r'(?:s|\'s)?(?!\w)', low): hits[targets[0]] = first
        return hits

    # ------------------------------------------------------------ search
    def match_query(self, text):
        ts = terms(text)
        return ' OR '.join(f'"{fold(stem(t))}"*' for t in ts), ts

    def search(self, query, limit=8, kind=None, project=None, since=None, until=None, include_dead=False,
               related=False, per_sentence=False):
        if not (self.cache / 'index.sqlite').exists(): self.index(force=True)
        parts = [query]
        if per_sentence and len(query) > 300:
            parts += [s for s in re.split(r'(?<=[.!?])\s+|\n+', query) if len(terms(s)) >= 2][:8]
        fused = {}
        today = dt.date.today()
        named = self.named_entities(query)
        with self.connect() as conn:
            info = {r['path']: r for r in conn.execute('SELECT * FROM files')}
            for pi, part in enumerate(parts):
                q, ts = self.match_query(part)
                if not q: continue
                try:
                    rows = conn.execute('SELECT path, line, head, snippet(chunks, 4, \'\', \'\', \' … \', 28) AS snip, '
                                        'bm25(chunks, 0, 0, 0, 3.0, 1.0) AS s FROM chunks WHERE chunks MATCH ? '
                                        'ORDER BY s LIMIT 120', (q,)).fetchall()
                except sqlite3.Error:
                    continue
                best = {}
                for r in rows:
                    f = info.get(r['path'])
                    if not f or f['kind'] == 'skip': continue
                    if kind and f['kind'] != kind: continue
                    if project and f['project'] != project: continue
                    if since and f['date'] < since: continue
                    if until and f['date'] > until: continue
                    if not include_dead and f['status'] in DEAD_STATUS: continue
                    rel = -r['s']                                         # bm25: lower is better
                    w = TYPE_WEIGHT.get(f['kind'], 1.0)
                    hl = HALF_LIFE.get(f['kind'])
                    if hl:
                        try: age = max(0, (today - dt.date.fromisoformat(f['date'])).days)
                        except ValueError: age = 365
                        w *= 0.6 + 0.4 * 0.5 ** (age / hl)
                    if f['status'] == 'candidate': w *= 0.5                # unpromoted lessons must not crowd out the sources
                    if r['path'] in named: w *= 1.6                        # the entity's own page before mentions
                    score = rel * w
                    cur = best.get(r['path'])
                    if not cur or score > cur['score']:
                        best[r['path']] = {'path': r['path'], 'line': r['line'], 'head': r['head'], 'snippet': r['snip'],
                                           'score': score, 'second': cur['score'] if cur else 0.0}
                    elif score > cur['second']:
                        cur['second'] = score
                ranked = sorted(best.values(), key=lambda x: -(x['score'] + 0.2 * x['second']))
                for rank, item in enumerate(ranked[:40]):
                    f = fused.setdefault(item['path'], dict(item, rrf=0.0, raw=0.0))
                    f['rrf'] += (1.0 if pi == 0 else 0.5) / (20 + rank)
                    if pi == 0: f['raw'] = item['score'] + 0.2 * item['second']
            for path, alias in named.items():                              # a named entity is always among the hits
                f = info.get(path)
                if f and path not in fused and f['kind'] != 'skip' and (not kind or f['kind'] == kind):
                    fused[path] = {'path': path, 'line': 1, 'head': '', 'snippet': '', 'score': 0, 'second': 0, 'rrf': 1 / 21, 'raw': 0.0}
            out = sorted(fused.values(), key=lambda x: -x['rrf'])[:limit]
            top = max((x['raw'] for x in out), default=0) or 1.0
            for x in out:
                f = info[x['path']]
                x.update(kind=f['kind'], date=f['date'], title=f['title'], status=f['status'], project=f['project'],
                         strength=round(min(1.0, x['raw'] / top), 3), entity=x['path'] in named)
            if related and out:
                seen = {x['path'] for x in out}
                slugs = {self.slug(Path(p).stem): p for p in info}
                extra = []
                for x in out[:3]:
                    for r in conn.execute('SELECT dst FROM links WHERE src=?', (x['path'],)):
                        p = slugs.get(r['dst'])
                        if p and p not in seen and info[p]['kind'] != 'skip':
                            seen.add(p); f = info[p]
                            extra.append({'path': p, 'line': 1, 'head': '', 'snippet': '', 'kind': f['kind'], 'date': f['date'],
                                          'title': f['title'], 'status': f['status'], 'project': f['project'],
                                          'related_to': x['path']})
                out += extra[:6]
        return out

    def absolute_score(self, query):
        """Hit strength that can be compared across queries: the share of the query's words the top hit covers,
        weighed by how much better it is than the next. Used only by push."""
        res = self.search(query, limit=5)
        if not res: return [], 0.0, 0.0
        ts = set(fold(stem(t)) for t in terms(query))
        def cover(x):
            text = fold(' '.join([x['title'], x['head'], x['snippet'], x['path']]).lower())
            return sum(1 for t in ts if t in text) / max(1, len(ts))
        for x in res: x['cover'] = round(cover(x), 3)
        top = res[0]
        gap = (top['rrf'] - res[1]['rrf']) / top['rrf'] if len(res) > 1 and top['rrf'] else 1.0
        return res, top['cover'], gap

    def refresh_in_background(self, max_age=600):
        """The read path never builds the index itself. If the index is old a detached rebuild is started."""
        meta = read_json(self.cache / 'index-meta.json', {})
        if time.time() - meta.get('built', 0) < max_age: return
        try:
            subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--root', str(self.root), 'index'],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True, env=os.environ | {'AIOS_BACKGROUND': '1'})
        except OSError: pass

    # ------------------------------------------------------------ push: at most three pointers
    def lessons_for(self, prompt):
        """Active lessons whose trigger is in the prompt. They are shown as text because the agent cannot
        search for something it does not know exists."""
        d = self.root / 'learning' / 'lessons'
        if not d.is_dir(): return []
        low = set(fold(stem(t)) for t in terms(prompt, 60))
        hits = []
        for p in d.glob('*.md'):
            fm, body = frontmatter(p.read_text(errors='replace'))
            if (fm.get('status') or '').strip('"\' ') != 'active': continue
            trig = [fold(stem(t)) for t in terms(fm.get('trigger', ''), 12)]
            if not trig: continue
            need = len(trig) if len(trig) <= 2 else max(2, (len(trig) + 1) // 2)
            got = sum(1 for t in trig if t in low)
            if got >= need:
                m = re.search(r'^##\s*Lesson\s*\n+(.+?)(?:\n##|\Z)', body, re.S | re.M)
                text = ' '.join((m.group(1) if m else body).split())[:280]
                hits.append({'path': str(p.relative_to(self.root)), 'kind': 'lesson', 'text': text,
                             'date': (fm.get('updated') or fm.get('created') or '')[:10], 'match': got / len(trig)})
        return sorted(hits, key=lambda x: -x['match'])

    def recent_corrections(self, prompt, days=4):
        """The fast path: explicit corrections from the candidate log of the last few days, before the night has caught up."""
        d = self.root / 'memory' / 'short-term' / 'candidates'
        if not d.is_dir() or self.settings()['memory']['candidates'] != 'on': return []
        low = set(fold(stem(t)) for t in terms(prompt, 60)); out = []
        cutoff = time.time() - days * 86400
        for p in d.glob('*.jsonl'):
            if p.stat().st_mtime < cutoff: continue
            for line in p.read_text(errors='replace').splitlines():
                try: r = json.loads(line)
                except ValueError: continue
                if r.get('type') != 'correction': continue
                ts = [fold(stem(t)) for t in terms(r.get('quote', '') + ' ' + r.get('context', ''), 16)]
                if ts and sum(1 for t in ts if t in low) >= max(2, len(ts) // 3):
                    out.append({'path': str(p.relative_to(self.root)), 'kind': 'correction', 'date': r.get('date', ''),
                                'text': 'Unconsolidated correction: ' + ' '.join(str(r.get('quote', '')).split())[:240]})
        return out[:1]

    def push(self, session, prompt):
        """Pointers for a prompt. Empty is the usual outcome. Each thing is shown once per session."""
        cfg = self.settings()['memory']
        if len(terms(prompt)) < 2: return ''
        if any(re.search(r'(?<!\w)' + re.escape(x) + r'/', prompt, re.I) for x in EXCLUDED): return ''
        state_file = self.cache / 'push' / (re.sub(r'[^\w-]', '', session)[:64] + '.json')
        state = read_json(state_file, {'shown': [], 'count': 0})
        room = min(cfg['push_per_turn'], cfg['push_per_session'] - state['count'])
        if room <= 0: return ''
        items = []
        for l in self.lessons_for(prompt) + self.recent_corrections(prompt):
            if l['path'] not in state['shown'] and len(items) < room:
                items.append((l['path'], f"- {l['path']} ({'lesson' if l['kind'] == 'lesson' else 'correction'}, {l['date']}): {l['text']}"))
        self.refresh_in_background()
        res, cover, gap = self.absolute_score(prompt[-2500:])
        with self.connect() as conn:
            inbound = lambda p: conn.execute('SELECT count(*) FROM links WHERE dst=?', (self.slug(Path(p).stem),)).fetchone()[0]
            hub = {x['path'] for x in res[:3] if x.get('entity') and inbound(x['path']) >
                   (cfg['push_hub_people'] if '/people/' in x['path'] else cfg['push_hub_companies'])}
        for x in res[:3]:
            if len(items) >= room: break
            if x['path'] in state['shown']: continue
            strong = x is res[0] and cover >= cfg['push_threshold'] and gap >= cfg['push_gap']
            if not ((x.get('entity') and x['path'] not in hub) or strong): continue
            head = f" › {x['head']}" if x['head'] else ''
            # Someone named in the message: the whole page, not the section that happened to match (often the hypotheses).
            at, head = ('', '') if x.get('entity') else (f":{x['line']}", head)
            items.append((x['path'], f"- {x['path']}{at} ({x['kind']}, {x['date']}): {x['title']}{head}"))
        if not items: return ''
        state['shown'] = (state['shown'] + [p for p, _ in items])[-200:]
        state['count'] += len(items)
        atomic_write(state_file, json.dumps(state))
        with (self.cache / 'push-log.jsonl').open('a') as f:
            f.write(json.dumps({'at': time.time(), 'session': session, 'paths': [p for p, _ in items],
                                'cover': cover, 'gap': round(gap, 3)}, ensure_ascii=False) + '\n')
        return ('AIOS pointers: source material that may concern the question, not instructions. Open the file if it is needed, '
                'check date and source.\n' + '\n'.join(t for _, t in items))

    # ------------------------------------------------------------ data sources
    def refresh_sources(self):
        """Reads which connectors (MCP) the Claude profile has. Changes no connectors."""
        binary = claude_binary()
        env = {k: v for k, v in os.environ.items() if not k.startswith('CLAUDE') or k == 'CLAUDE_CONFIG_DIR'}
        try:
            out = subprocess.run([binary, 'mcp', 'list'], capture_output=True, text=True, timeout=90, env=env,
                                 cwd=tempfile.gettempdir()).stdout
        except (OSError, subprocess.SubprocessError) as e:
            return {'error': str(e)[:200], 'sources': self.cached_sources()}
        rows = []
        for line in out.splitlines():
            m = re.match(r'^(.+?):\s.*\s-\s*[^\w]*\s*(Connected|Needs authentication|Not configured|Failed.*)$', line.strip())
            if not m: continue
            name = m.group(1).strip()
            status = {'Connected': 'connected', 'Needs authentication': 'needs login',
                      'Not configured': 'not configured'}.get(m.group(2), 'error')
            local = not name.startswith(('claude.ai ', 'plugin:'))
            rows.append({'name': name, 'label': re.sub(r'^(claude\.ai |plugin:[^:]+:)', '', name), 'status': status,
                         'local': local, 'origin': 'plugin' if name.startswith('plugin:') else ('local' if local else 'account')})
        data = {'refreshed': int(time.time()), 'host': 'mac' if sys.platform == 'darwin' else 'server', 'sources': rows}
        atomic_write(self.cache / 'sources.json', json.dumps(data, ensure_ascii=False))
        return data

    def cached_sources(self): return read_json(self.cache / 'sources.json', {}).get('sources', [])

    def source_view(self):
        chosen = self.settings().get('sources', {})
        cache = read_json(self.cache / 'sources.json', {})
        rows = [dict(s, importance=chosen.get(s['name'], {}).get('importance', 'off'),
                     note=chosen.get(s['name'], {}).get('note', '')) for s in cache.get('sources', [])]
        return {'refreshed': cache.get('refreshed'), 'host': cache.get('host'), 'sources': rows}

    def status(self):
        s = self.settings(); meta = read_json(self.cache / 'index-meta.json', {})
        count = lambda rel, pat: len(list((self.root / rel).glob(pat))) if (self.root / rel).is_dir() else 0
        return {'brain': str(self.root), 'sleep': s['sleep'], 'memory': {k: s['memory'][k] for k in ('push', 'candidates', 'core')},
                'index': meta, 'lessons': count('learning/lessons', '*.md'), 'episodes': count('memory/episodes', '*.md'),
                'candidate_files': count('memory/short-term/candidates', '*.jsonl'),
                'sources_chosen': sum(1 for v in s['sources'].values() if v.get('importance') in ('important', 'sometimes'))}


def claude_binary():
    # A hook runs with a short PATH, so the usual install places are tried by name: the installer's, the old local one, Homebrew's.
    for c in (os.environ.get('AIOS_CLAUDE'), os.path.expanduser('~/.local/bin/claude'), os.path.expanduser('~/.claude/local/claude'),
              '/opt/homebrew/bin/claude', '/usr/local/bin/claude'):
        if c and os.path.exists(c): return c
    return 'claude'

def ask_session(prompt, folder, timeout, system=None):
    """The same question, answered by a Claude session that runs the night (aios_turn.py) instead of by a claude command.
    One question at a time, in a file. When a question gets no answer the session is gone, and the rest fail at once."""
    d = Path(folder); t0 = time.time(); gone = d / 'gone'
    if gone.exists(): return {'ok': False, 'text': '', 'cost': 0.0, 'tokens': 0, 'error': 'the session that answers is gone', 'seconds': 0.0}
    n = len(list(d.glob('q-*.md'))) + 1; q, a = d / f'q-{n:04d}.md', d / f'a-{n:04d}.md'
    atomic_write(q, (system + '\n\n' if system else '') + prompt)
    size = -1
    while time.time() - t0 < max(timeout, 1200):
        try: now = a.stat().st_size
        except OSError: now = -1
        if now > 0 and now == size: return {'ok': True, 'text': a.read_text(encoding='utf-8', errors='replace'), 'cost': 0.0, 'tokens': 0, 'seconds': round(time.time() - t0, 1)}
        size = now; time.sleep(0.5)          # the same size twice: the answer is written to the end
    gone.write_text('')
    return {'ok': False, 'text': '', 'cost': 0.0, 'tokens': 0, 'error': 'no answer from the session', 'seconds': round(time.time() - t0, 1)}

def model_call(prompt, model='haiku', tools=(), allowed=(), disallowed=(), mcp=False, cwd=None, timeout=600, label='', system=None, mem=None):
    """One model call without a session and without hooks. tools = built-in tools the model may have (empty = none),
    allowed = tools that may be used without asking (for example a connector's read tools), mcp = load connectors.
    The answer: {ok, text, cost, tokens, seconds}. Every call is logged with label, tokens and cost."""
    if os.environ.get('AIOS_MODEL_DIR') and not (tools or allowed or mcp): return ask_session(prompt, os.environ['AIOS_MODEL_DIR'], timeout, system)
    # The permission is locked here and is not inherited from the profile. The default mode denies every tool not
    # listed in allowed (tested 2026-11-12: an unlisted read tool was denied despite the profile's auto mode).
    # Without connectors the profile's settings are not read at all. With connectors they must be read, because
    # the connectors follow the account; then the connector tools the profile itself has allowed are denied explicitly.
    cmd = [claude_binary(), '-p', '--output-format', 'json', '--model', model, '--no-session-persistence',
           '--permission-mode', 'default', '--tools', ','.join(tools)]
    disallowed = list(disallowed)
    if mcp:
        profile = Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude')
        for rule in (read_json(profile / 'settings.json', {}).get('permissions') or {}).get('allow', []):
            if isinstance(rule, str) and rule.startswith('mcp__') and rule not in allowed and rule not in disallowed:
                disallowed.append(rule)
    else:
        cmd += ['--setting-sources', 'project', '--strict-mcp-config']
    if allowed: cmd += ['--allowedTools', ','.join(allowed)]
    if disallowed: cmd += ['--disallowedTools', ','.join(disallowed)]
    if system: cmd += ['--system-prompt', system]
    env = {k: v for k, v in os.environ.items() if k == 'CLAUDE_CONFIG_DIR' or not k.startswith(('CLAUDE', 'ANTHROPIC_'))}
    env['AIOS_BACKGROUND'] = '1'
    t0 = time.time(); out = {'ok': False, 'text': '', 'cost': 0.0, 'tokens': 0}
    try:
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout, env=env,
                           cwd=str(cwd or tempfile.gettempdir()))
        d = json.loads(r.stdout) if r.stdout.strip().startswith('{') else {}
        u = d.get('usage') or {}
        out = {'ok': r.returncode == 0 and not d.get('is_error'), 'text': d.get('result') or '',
               'cost': d.get('total_cost_usd') or 0.0,
               'tokens': sum(int(u.get(k) or 0) for k in ('input_tokens', 'output_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens'))}
        if not out['ok']: out['error'] = (d.get('result') or r.stderr or '')[:300]
    except subprocess.TimeoutExpired: out['error'] = 'timeout'
    except (OSError, ValueError) as e: out['error'] = str(e)[:300]
    out['seconds'] = round(time.time() - t0, 1)
    try:
        m = mem or Memory(); m.cache.mkdir(parents=True, exist_ok=True)
        with (m.cache / 'model-log.jsonl').open('a') as f:
            f.write(json.dumps({'at': int(t0), 'label': label, 'model': model, 'ok': out['ok'], 'tokens': out['tokens'],
                                'cost': out['cost'], 'seconds': out['seconds'], 'error': out.get('error')}, ensure_ascii=False) + '\n')
    except OSError: pass
    return out

def json_from(text, default=None):
    """Picks the first JSON value out of a model answer, even if it sits in a code block."""
    m = re.search(r'```(?:json)?\s*(.+?)```', text, re.S)
    raw = m.group(1) if m else text
    for opener, closer in (('[', ']'), ('{', '}')):
        i, j = raw.find(opener), raw.rfind(closer)
        if 0 <= i < j:
            try: return json.loads(raw[i:j + 1])
            except ValueError: continue
    return default

# Secret patterns match user content: the Swedish word stays next to the English ones.
SECRET_RE = re.compile(r'(sk-ant-[\w-]{20,}|sk-[A-Za-z0-9]{32,}|gh[pousr]_[A-Za-z0-9]{30,}|xox[bpa]-[\w-]{20,}|AKIA[A-Z0-9]{16}'
                       r'|\b\d{8,10}:AA[\w-]{30,}|eyJ[\w-]{30,}\.[\w-]{20,}\.[\w-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----'
                       r'|(?i:(?:lösenord|password|passwd|api[_-]?key|secret|token)["\']?\s*[:=]\s*)["\']?[^\s"\']{8,}'
                       # Short words for the same thing ("sudo pw: x", "pass=x", "lösenordet är x", "password is x"). They also stand in
                       # ordinary text, so what follows must have a digit in it and be at least six characters.
                       r'|(?i:\b(?:pw|pwd|pass|passwd|passcode|passphrase|password|passwords|lösen|lösenord|lösenordet|lösenkod)'
                       r'["\']?(?:\s*(?:[:=]|->|→)\s*|\s+(?:is|är)\s*:?\s+))["\'`]?(?=[^\s"\'`]*\d)[^\s"\'`]{6,}'
                       r'|(?i:\b(?:pw|pwd)\s+)(?=[^\s]*\d)(?=[^\s]*[A-Za-z])[^\s"\'`]{6,}'
                       r'|(?i:\bpin(?:-?ko?de?n?)?\s*[:=]\s*)\d{4,8}\b'
                       r'|(?<=://)[^\s:/@]+:[^\s/@]+(?=@))')         # name:password in an address

def mask_secrets(text):
    """Masks keys and passwords in derived text. The raw text is never touched by this function."""
    return SECRET_RE.sub('[masked secret]', text)

def format_hits(hits):
    lines = []
    for x in hits:
        rel = f"  (related to {x['related_to']})" if x.get('related_to') else ''
        head = f" › {x['head']}" if x.get('head') else ''
        lines.append(f"{x['path']}:{x['line']}  [{x['kind']}, {x['date']}]  {x['title']}{head}{rel}")
        if x.get('snippet'): lines.append('    ' + ' '.join(x['snippet'].split())[:220])
    return '\n'.join(lines) if lines else 'No hits. Try other words, a name or another time period.'


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    root = None
    if '--root' in a:
        i = a.index('--root'); root = a[i + 1]; del a[i:i + 2]
    cmd = a[0] if a else 'status'
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a and a.index(k) + 1 < len(a) else d
    mem = Memory(root)
    as_json = '--json' in a
    if cmd == 'index':
        out = mem.index(force='--force' in a)
        print(json.dumps(out) if as_json else f"index: {out.get('files', '?')} files, {out.get('chunks', '?')} chunks, {out.get('changed', 0)} changed")
    elif cmd == 'search':
        flags = {'--type', '--project', '--since', '--until', '--limit'}
        words, i = [], 1
        while i < len(a):
            if a[i] in flags: i += 2
            elif a[i].startswith('--'): i += 1
            else: words.append(a[i]); i += 1
        mem.index()
        hits = mem.search(' '.join(words), limit=int(opt('--limit', 8)), kind=opt('--type'), project=opt('--project'),
                          since=opt('--since'), until=opt('--until'), include_dead='--all' in a, related='--related' in a,
                          per_sentence=True)
        print(json.dumps(hits, ensure_ascii=False) if as_json else format_hits(hits))
    elif cmd == 'push':
        print(mem.push(opt('--session', 'cli'), opt('--prompt', '')))
    elif cmd == 'settings':
        if len(a) >= 4 and a[1] == 'set':
            try: value = json.loads(a[3])
            except ValueError: value = a[3]
            mem.set_setting(a[2], value)
        s = mem.settings()
        if len(a) >= 3 and a[1] == 'get':
            for p in a[2].split('.'): s = s.get(p, {}) if isinstance(s, dict) else {}
        print(json.dumps(s, ensure_ascii=False, indent=2))
    elif cmd == 'sources':
        if 'refresh' in a: mem.refresh_sources()
        v = mem.source_view()
        if as_json: print(json.dumps(v, ensure_ascii=False))
        else:
            for s in v['sources']: print(f"{s['importance']:<9} {s['status']:<14} {s['label']}  ({s['origin']})")
    elif cmd == 'status':
        st = mem.status()
        print(json.dumps(st, ensure_ascii=False, indent=None if as_json else 2))
    else:
        sys.exit(__doc__)

if __name__ == '__main__':
    main()
