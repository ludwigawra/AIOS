#!/usr/bin/env python3
"""aios_setup.py: sets up AIOS on one computer from the plugin, without a server, and checks that it works.

    aios_setup.py check [--json] [--deep]      what works, what Claude can fix, what a person must do. Changes nothing
    aios_setup.py setup --name "Full Name" [--dir ~/AIOS]
    aios_setup.py update                       newer programs from the plugin into a folder this program made
    aios_setup.py night on                     the nightly run, done by a scheduled task in the Claude app
    aios_setup.py night on --terminal          the same without the app: the computer's own schedule and the claude command
    aios_setup.py night off|run|status

Rules the code keeps:
  * A folder that already has contents is never written over. An AIOS folder made another way (the app, a server) is
    only checked: its programs are updated by whatever made it.
  * Outside the AIOS folder only the schedule is written, and only with --terminal. No sudo.
  * check --deep makes one small model call, to see that the nightly run will be able to.
Standard library only, Python 3.9 or later (the one Apple ships with the command line tools)."""
import argparse, datetime as dt, json, os, plistlib, re, shutil, subprocess, sys, tempfile
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
PAYLOAD = PLUGIN / 'brain'
HOME = Path.home()
MAC = sys.platform == 'darwin'
HOST = 'mac' if MAC else 'server'              # the names the night program uses for the two kinds of machine
MARK = '.tools/aios/INSTALLED_BY_PLUGIN'       # holds the version; only folders with this file are updated from here
LABEL = 'io.aios.night'
TASK = 'aios-night'                            # the scheduled task in the Claude app
FETCH = 'aios-sources'                         # the one before it, which reads the connected sources
CRON = '# aios-night'
MIN_PY = (3, 9)

def run(cmd, timeout=60, **kw):
    try: r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=timeout, **kw)
    except (OSError, subprocess.TimeoutExpired) as e: return 127, '', str(e)
    return r.returncode, r.stdout.strip(), r.stderr.strip()

def version():
    return json.loads((PLUGIN / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))['version']

def read_json(p, default):
    try: return json.loads(Path(p).read_text(encoding='utf-8'))
    except (OSError, ValueError): return default

def write(p, text, mode=None):
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix='.tmp.')
    with os.fdopen(fd, 'w', encoding='utf-8') as f: f.write(text)
    os.chmod(tmp, mode or 0o644); os.replace(tmp, str(p))

def config_dir(): return Path(os.environ.get('CLAUDE_CONFIG_DIR') or HOME / '.claude')

def find_brain():
    """The same order as hooks/run.sh, so that this program and the hooks always mean the same folder."""
    d = os.environ.get('AIOS_DIR')
    if not d:
        try: m = re.search(r'^AIOS_DIR="?([^"\n]*)"?$', (HOME / '.config/aios/env').read_text(encoding='utf-8'), re.M)
        except OSError: m = None
        d = m.group(1) if m else ''
    if d: return Path(d).expanduser()
    for p in (HOME / 'AI-OS', HOME / 'AIOS/Brain', HOME / 'AIOS'):
        if (p / '.tools/aios_runtime.py').is_file(): return p
    return None

def python():
    """The python3 the schedule should name: a path that survives an upgrade, not a versioned one."""
    for c in ('/usr/bin/python3', shutil.which('python3'), sys.executable):
        if not c or not os.path.exists(c): continue
        if c == '/usr/bin/python3' and MAC and run(['xcode-select', '-p'])[0]: continue
        if run([c, '-c', f'import sys; sys.exit(sys.version_info < {MIN_PY})'])[0] == 0: return c
    return sys.executable

def night_py(brain): return brain / '.tools/aios/aios_night.py'
def benv(brain): return dict(os.environ, AIOS_BRAIN=str(brain), AIOS_SLEEP_HOST=HOST)

def claude_bin():
    for c in (os.environ.get('AIOS_CLAUDE'), HOME / '.local/bin/claude', HOME / '.claude/local/claude', '/opt/homebrew/bin/claude', '/usr/local/bin/claude'):
        if c and os.path.exists(str(c)): return str(c)
    return shutil.which('claude')

def clean_env():
    """The night has none of the variables a Claude session sets, so the check must not lean on them either."""
    return {k: v for k, v in os.environ.items() if k == 'CLAUDE_CONFIG_DIR' or not k.startswith(('CLAUDE', 'ANTHROPIC_'))}

# ------------------------------------------------------------ schedule
def plist(): return HOME / 'Library/LaunchAgents' / (LABEL + '.plist')

def schedule_on(brain):
    prog = [python(), str(brain / '.tools/aios/aios-sleep'), 'run']
    env = {'AIOS_BRAIN': str(brain), 'AIOS_SLEEP_HOST': HOST,
           'PATH': f'{HOME}/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin'}
    if os.environ.get('CLAUDE_CONFIG_DIR'): env['CLAUDE_CONFIG_DIR'] = os.environ['CLAUDE_CONFIG_DIR']
    (brain / 'learning').mkdir(exist_ok=True)
    log = str(brain / 'learning/night-schedule.log')
    if MAC:
        plist().parent.mkdir(parents=True, exist_ok=True)
        with plist().open('wb') as f:
            # Every 30 minutes while the computer is awake: the program itself runs at most one night a day, in its window.
            plistlib.dump({'Label': LABEL, 'ProgramArguments': prog, 'EnvironmentVariables': env, 'StartInterval': 1800,
                           'ProcessType': 'Background', 'StandardOutPath': log, 'StandardErrorPath': log}, f)
        dom = f'gui/{os.getuid()}'
        run(['launchctl', 'bootout', f'{dom}/{LABEL}'])
        rc, _, err = run(['launchctl', 'bootstrap', dom, plist()])
        if rc: run(['sleep', '2']); rc, _, err = run(['launchctl', 'bootstrap', dom, plist()])     # bootout finishes a moment later
        return '' if not rc else f'launchctl: {err}'
    if not shutil.which('crontab'): return 'crontab is missing on this computer'
    import shlex
    line = '*/30 * * * * ' + ' '.join(f'{k}={shlex.quote(v)}' for k, v in env.items()) + ' ' + ' '.join(map(shlex.quote, prog)) + f' >> {shlex.quote(log)} 2>&1 {CRON}'
    return cron_set(line)

def cron_set(line):
    rc, out, err = run(['crontab', '-l'])
    if rc and 'no crontab' not in err.lower(): return f'crontab could not be read: {err}'
    keep = [l for l in out.splitlines() if not l.endswith(CRON)]
    r = subprocess.run(['crontab', '-'], input='\n'.join(keep + ([line] if line else [])) + '\n', text=True, capture_output=True)
    return r.stderr.strip() if r.returncode else ''

def schedule_off():
    if MAC:
        run(['launchctl', 'bootout', f'gui/{os.getuid()}/{LABEL}'])
        if plist().exists(): plist().unlink()
        return ''
    return cron_set('') if schedule_loaded() else ''

def schedule_loaded():
    if MAC: return run(['launchctl', 'print', f'gui/{os.getuid()}/{LABEL}'])[0] == 0
    return any(l.endswith(CRON) for l in run(['crontab', '-l'])[1].splitlines())

# ------------------------------------------------------------ setup
def task_file(name=TASK):
    """The app names the task aios-night-2 when the name is taken."""
    d = config_dir() / 'scheduled-tasks'
    return next(iter(sorted(d.glob(name + '*/SKILL.md'))), d / name / 'SKILL.md')

def permissions(brain):
    """What the scheduled task may do without asking, in this folder only: one program, and its question and answer files."""
    path = brain / '.claude/settings.json'; s = read_json(path, {} if not path.exists() else None)
    if not isinstance(s, dict): return
    allow = s.setdefault('permissions', {}).setdefault('allow', [])
    new = [r for r in ('Bash(python3 .tools/aios/aios_turn.py)', 'Bash(python3 .tools/aios/aios_mem.py search:*)', 'Read(/.runtime/v2/ask/**)', 'Edit(/.runtime/v2/ask/**)') if r not in allow]
    if new: allow += new; write(path, json.dumps(s, indent=2, ensure_ascii=False) + '\n')

def night_rules(brain):
    """The same three things, written so that they hold in any folder: the scheduled task gets the folder its session happened to stand in."""
    b = brain.as_posix()
    return [f'Bash(python3 {b}/.tools/aios/aios_turn.py)', f'Read(/{b}/.runtime/v2/ask/**)', f'Edit(/{b}/.runtime/v2/ask/**)']

def source_rules(brain):
    """For the daily fetch: its program, its files, and the reading tools of the sources that were added, by their full names.
    Returns the rules to have, and those of sources that were taken away."""
    b, c = brain.as_posix(), read_json(brain / 'system/night-sources.json', {})
    on = [t for s in c.values() if s.get('on') for t in s.get('tools') or []]
    gone = [t for s in c.values() for t in (s.get('dropped') or []) + ([] if s.get('on') else s.get('tools') or [])]
    own = [f'Bash(python3 {b}/.tools/aios/aios_sources.py)', f'Read(/{b}/.runtime/v2/fetch/**)', f'Edit(/{b}/.runtime/v2/fetch/**)']
    return (own + on if on else []), [r for r in gone + ([] if on else own) if r not in on]

def allow_night(brain, on=True):
    path = config_dir() / 'settings.json'; s = read_json(path, {} if not path.exists() else None)
    if not isinstance(s, dict): return f'{path} cannot be read. Nothing was changed.'
    p = s.get('permissions') if isinstance(s.get('permissions'), dict) else {}
    have = p.get('allow') if isinstance(p.get('allow'), list) else []
    more, gone = source_rules(brain); rules = night_rules(brain) + more
    new = [r for r in have if r not in gone] + [r for r in dict.fromkeys(rules) if r not in have] if on else [r for r in have if r not in rules + gone]
    if new != have: s['permissions'] = dict(p, allow=new); write(path, json.dumps(s, indent=2, ensure_ascii=False) + '\n')
    return ''

def put_programs(brain):
    dst = brain / '.tools/aios'; dst.mkdir(parents=True, exist_ok=True)
    for f in sorted((PAYLOAD / 'programs').iterdir()):
        if f.is_file(): write(dst / f.name, f.read_text(encoding='utf-8'), 0o755 if f.suffix != '.md' else 0o644)
    (dst / 'VERSION').write_text('plugin ' + version() + '\n', encoding='utf-8')

def index(brain): return run([python(), brain / '.tools/aios/aios_mem.py', 'index', '--force'], timeout=180, env=benv(brain))

def setup(name, where):
    name = ' '.join(name.split())
    if not name or re.search(r'[{}<>\\]', name): sys.exit('give the name of the person this is for: --name "Full Name"')
    have = find_brain()
    if have and (have / 'AGENTS.md').is_file():
        sys.exit(f'there is already an AIOS folder in {have}. Nothing was changed. Run check instead.')
    brain = Path(where or have or HOME / 'AIOS').expanduser().absolute()
    if where and brain not in (HOME / 'AI-OS', HOME / 'AIOS/Brain', HOME / 'AIOS'):
        sys.exit('the folder must be ~/AIOS (or ~/AIOS/Brain, ~/AI-OS): that is where the hooks look')
    if brain.exists() and [x for x in brain.iterdir() if x.name not in ('.DS_Store', '.claude')]:      # the app may have made .claude for the session that stands there
        sys.exit(f'{brain} already has contents and is not an AIOS folder. Nothing was changed. Ask the owner what it is.')
    stage = Path(tempfile.mkdtemp(dir=str(HOME), prefix='.aios-setup-'))       # a stopped setup leaves no half folder
    try:
        new = stage / 'brain'; shutil.copytree(str(PAYLOAD / 'template'), str(new))
        for p in new.rglob('*.md'):
            t = p.read_text(encoding='utf-8')
            p.write_text(t.replace('{{DATE}}', dt.date.today().isoformat()).replace('{{NAME}}', name), encoding='utf-8')
        for d in ('memory/episodes', 'memory/short-term/candidates', 'memory/short-term/inbox', 'learning/lessons', 'system/eval'):
            (new / d).mkdir(parents=True, exist_ok=True)
        # Every message from the person is matched against the memory, and pointers to what fits go along. No model is used for it.
        f = new / 'system/aios-settings.json'; s = read_json(f, {}); s.setdefault('memory', {}).update(push='v2', core='v2', candidates='off')
        write(f, json.dumps(s, indent=2) + '\n')
        put_programs(new); (new / MARK).write_text(version() + '\n', encoding='utf-8')
        os.chmod(str(new), 0o700)
        if brain.exists():      # an empty folder, and the session may stand in it: fill it, do not swap it. .tools last: without it, it is no AIOS folder
            os.chmod(str(brain), 0o700)
            for x in sorted(new.iterdir(), key=lambda x: x.name == '.tools'): os.replace(str(x), str(brain / x.name))
        else: brain.parent.mkdir(parents=True, exist_ok=True); os.replace(str(new), str(brain))
    finally: shutil.rmtree(str(stage), ignore_errors=True)
    rc, out, err = index(brain)
    if rc: sys.exit(f'the folder {brain} is made, but its index was not: {err or out}')
    print(f'made {brain} for {name}. The next session is saved in it.')

def update():
    brain = find_brain()
    if not brain or not (brain / MARK).is_file(): sys.exit('no AIOS folder made by this plugin on this computer. Nothing was changed.')
    old = (brain / MARK).read_text().strip()
    put_programs(brain)
    rc, out, err = run([python(), PAYLOAD / 'refresh-runtime.py', PAYLOAD / 'template/.tools', brain])
    (brain / MARK).write_text(version() + '\n', encoding='utf-8'); index(brain)
    print(f'{brain}: programs {old} -> {version()}. {out or err}'.strip())

# ------------------------------------------------------------ night
def night(action, terminal=False):
    brain = find_brain()
    if not brain or not night_py(brain).is_file(): sys.exit('no AIOS folder with the night program. Run setup first.')
    if action == 'status':
        rc, out, err = run([python(), night_py(brain), 'status'], env=benv(brain))
        print(out or err); print(run([python(), brain / '.tools/aios/aios_sources.py', 'list'], env=benv(brain))[1]); print('schedule: ' + ('on' if schedule_loaded() else 'off')); return
    if action == 'run':
        if not claude_bin(): sys.exit('without the claude command a session does the run: follow "Do the run" in the skill night')
        rc = subprocess.run([python(), str(night_py(brain)), 'run', '--force'], cwd=str(brain), env=benv(brain)).returncode
        sys.exit(rc)
    if not (brain / MARK).is_file(): sys.exit('this AIOS folder was made by the app or a server, which runs the night itself. Nothing was changed.')
    if action == 'allow':
        err = allow_night(brain); print(err or 'allowed without asking, in any folder: ' + ', '.join(night_rules(brain) + source_rules(brain)[0])); sys.exit(1 if err else 0)
    path = brain / 'system/aios-settings.json'; s = read_json(path, None)
    if not isinstance(s, dict): sys.exit(f'{path} cannot be read. Nothing was changed.')
    if action == 'off':
        err = schedule_off(); allow_night(brain, False); s.setdefault('sleep', {})['enabled'] = False; write(path, json.dumps(s, indent=2, ensure_ascii=False) + '\n')
        print(err or 'the nightly run is off'); sys.exit(1 if err else 0)
    rc, out, err = run([python(), night_py(brain), 'setup'], timeout=180, env=benv(brain))
    if rc: sys.exit(f'the night program could not be prepared: {err or out}')
    s['sleep'] = dict(s.get('sleep', {}), enabled=True, engine='v2', host=HOST, via='terminal' if terminal else 'app')
    # In the app the task's own time decides, also when a missed run is taken later. In the terminal the window is wide,
    # because a laptop sleeps at night: the run happens soon after the lid is opened, once a day.
    s['sleep'].update({'start': '02:00', 'giveup': '20:00'} if terminal else {'start': '00:00', 'giveup': '23:59'})
    s.setdefault('memory', {})['candidates'] = 'shadow' if terminal else 'off'        # they are made by the claude command
    write(path, json.dumps(s, indent=2, ensure_ascii=False) + '\n')
    if terminal:
        err = schedule_on(brain)
        if err: sys.exit(f'the nightly run is prepared but not scheduled: {err}')
        print('the nightly run is on: once a day from 02:00, or soon after the computer wakes'); return
    if schedule_loaded(): schedule_off()
    permissions(brain)
    print(f'the folder is ready for the nightly run. ' + ('The scheduled task is there.' if task_file().is_file() else f'Now make the scheduled task {TASK} in the Claude app: see "Schedule it" in the skill night.'))

# ------------------------------------------------------------ check
def check(deep=False):
    rows = []
    def add(id, ok, text, who='', fix=''):
        rows.append(dict({'id': id, 'ok': bool(ok), 'text': text}, **({} if ok else {'who': who, 'fix': fix})))
    me = f'python3 "{Path(__file__).resolve()}"'
    add('python', sys.version_info >= MIN_PY, 'Python %d.%d' % sys.version_info[:2], 'person', 'run xcode-select --install and accept the dialog')
    git_ok = not (MAC and run(['xcode-select', '-p'])[0]) and run(['git', '--version'])[0] == 0
    add('git', git_ok, 'git works' if git_ok else 'git is missing', 'person', 'run xcode-select --install and accept the dialog')

    entry = os.environ.get('CLAUDE_CODE_ENTRYPOINT', '')
    if entry and not task_file().is_file() and not schedule_loaded():      # only the app has the tool that makes the scheduled task
        add('app', entry == 'claude-desktop', 'this is a session in the Claude app' if entry == 'claude-desktop' else f'this session runs outside the Claude app ({entry}), where the scheduled task cannot be made', 'person', 'open the Claude app, go to Code, start a new local session and go on there')

    settings = read_json(config_dir() / 'settings.json', {})
    enabled = settings.get('enabledPlugins') or {}
    old = [k for k, v in enabled.items() if v and k == 'aios@aios']
    add('old-plugin', not old, 'the first AIOS plugin (0.1.0) is not in the way' if not old else 'the first AIOS plugin (0.1.0) is on and saves in its own way', 'claude', 'claude plugin uninstall aios@aios')
    off = settings.get('disableAllHooks') is True
    add('hooks', not off, 'hooks are allowed' if not off else 'disableAllHooks is on in the Claude settings, so nothing is saved', 'person', 'agree to remove disableAllHooks from ' + str(config_dir() / 'settings.json'))

    brain = find_brain()
    ok = bool(brain and (brain / 'AGENTS.md').is_file() and (brain / '.tools/aios_runtime.py').is_file())
    add('folder', ok, f'the AIOS folder is {brain}' if ok else 'there is no AIOS folder' if not brain else f'{brain} is not a complete AIOS folder', 'claude', f'{me} setup --name "<the person\'s name>"')
    if not ok: return rows

    mine = (brain / MARK).is_file()
    if mine:
        have = (brain / MARK).read_text().strip()
        add('version', have == version(), f'the programs in the folder are version {have}' + ('' if have == version() else f', the plugin has {version()}'), 'claude', f'{me} update')
    held = [f'{p.relative_to(HOME)}' for p in (HOME / 'Desktop', HOME / 'Documents', HOME / 'Library/Mobile Documents') if MAC and p in brain.resolve().parents]
    add('place', not held, 'the folder is in a place the nightly run can read' if not held else f'the folder is under {held[0]}, which macOS hides from background programs', 'person', 'agree to move the folder to ~/AIOS')
    left = [str(p.relative_to(brain)) for p in (brain / 'AGENTS.md', brain / 'system/aios-guide.md') if p.is_file() and '{{NAME}}' in p.read_text(encoding='utf-8')]
    add('name', not left, 'the name is filled in' if not left else 'the name is missing in ' + ', '.join(left), 'claude', 'replace {{NAME}} in those files with the person\'s name')
    saved = sorted((brain / 'memory/short-term/transcripts').glob('transcript-*'), key=lambda p: p.stat().st_mtime) if (brain / 'memory/short-term/transcripts').is_dir() else []
    if mine:
        m = read_json(brain / 'system/aios-settings.json', {}).get('memory', {})
        add('recall', m.get('push') == 'v2', 'the memory is searched at every message' if m.get('push') == 'v2' else 'the memory is not searched at every message', 'claude', 'set memory.push to "v2" in system/aios-settings.json')
        known = (brain / 'system/context/about-me.md').is_file()
        add('about-me', known, 'there is a page about the person' if known else 'AIOS does not know the person yet', 'claude', 'use the skill aios-brain:get-to-know')
    notes = list((brain / 'memory/short-term').glob('session-*.md'))
    add('saving', saved or notes, f'{len(saved)} saved conversations, {len(notes)} working memories' if saved or notes else 'no conversation has been saved yet', 'person', 'start one new session (the plugin starts working in the next one), write a message, then run the check again')
    if run(['git', '-C', brain, 'rev-parse', 'HEAD'])[0] == 0:
        remote = run(['git', '-C', brain, 'remote'])[1]
        tracked = run(['git', '-C', brain, 'ls-files', 'memory/short-term/transcripts', 'private'])[1].splitlines()
        bad = remote and [t for t in tracked if not t.endswith('.gitkeep')]
        add('private', not bad, 'no conversations are in a shared git history' if not bad else 'the folder has a git remote, and conversations are in its history', 'person', 'decide whether the remote should be there: anyone who can read it can read the conversations')
    if not mine:
        rows.append({'id': 'night', 'ok': True, 'text': 'this folder was made by the app or a server, which looks after the nightly run'}); return rows
    s = read_json(brain / 'system/aios-settings.json', {}).get('sleep', {})
    on = s.get('enabled') is True and s.get('engine') == 'v2' and s.get('host') == HOST
    terminal = s.get('via') == 'terminal'
    if terminal:
        cli = claude_bin()
        add('cli', cli, f'the claude command is {cli}' if cli else 'the claude command is missing. The nightly run without the app needs it', 'claude', 'curl -fsSL https://claude.ai/install.sh | bash')
        signed = False
        if cli:
            rc, out, _ = run([cli, 'auth', 'status'], env=clean_env())
            try: signed = json.loads(out).get('loggedIn') is True
            except (ValueError, AttributeError): signed = False
            add('signed-in', signed, 'the claude command is signed in' if signed else 'the claude command is not signed in', 'person', f'open Terminal, run: {cli} auth login   and sign in in the browser with the usual account')
        if signed and deep:
            rc, out, err = run([cli, '-p', '--model', 'haiku', '--no-session-persistence', '--setting-sources', 'project', '--strict-mcp-config', '--tools', ''],
                               input='Answer with the single word: ready',
                               timeout=120, env=dict(clean_env(), AIOS_BACKGROUND='1'), cwd=tempfile.gettempdir())
            add('model', rc == 0 and out, 'a background call to Claude works' if rc == 0 and out else f'a background call to Claude failed: {(out or err)[:200]}', 'person', 'read the message: a usage limit passes by itself, a sign-in problem needs claude auth login')
    loaded = schedule_loaded() if terminal else task_file().is_file()
    add('night', on and loaded, 'the nightly run is on and scheduled' if on and loaded else 'the nightly run is not on' if not on else 'the nightly run is on but not scheduled', 'claude',
        f'{me} night on' + (' --terminal' if terminal else '') if not on or terminal else f'make the scheduled task {TASK} in the Claude app: see "Schedule it" in the skill night')
    if on and not terminal:
        rc, out, _ = run([python(), brain / '.tools/aios/aios_sources.py', 'list', '--json'], env=benv(brain))
        try: src = json.loads(out)
        except ValueError: src = []
        if not src: rows.append({'id': 'sources', 'ok': True, 'text': 'no connected sources are read at night, only the conversations'})
        else:
            made = task_file(FETCH).is_file()
            add('sources', made, f"{len(src)} sources are read every night: " + ', '.join(x['label'] for x in src) if made else 'there are sources to read at night, but no scheduled task for it', 'claude', f'make the scheduled task {FETCH} in the Claude app: see "Schedule it" in the skill night')
            for x in src:
                late = x['read'] and (dt.date.today() - dt.date.fromisoformat(x['read'])).days > 3
                add('source-' + x['name'], x['ok'] and not late, f"{x['label']}: {x['note']}" + (f" (last read {x['read']})" if x['read'] else ''), 'claude', 'do the daily fetch once with the skill night. If it needs a sign-in, the person does that in the Claude app under Connectors')
    if on:
        rc, out, err = run([python(), night_py(brain), 'preflight'], env=dict(benv(brain), **({} if terminal else {'AIOS_MODEL_DIR': 'session'})))
        add('night-ready', rc == 0, 'the night program has what it needs' if rc == 0 else f'the night program: {out or err}', 'claude', f'{me} night on')
        st = read_json(brain / '.runtime/v2/night/state.json', {})
        if st.get('day'):
            age = (dt.date.today() - dt.date.fromisoformat(st['day'])).days
            good = st.get('result') in ('published', 'skipped', 'running') and age <= 3
            if not good and st.get('result') in ('published', 'skipped'): st['note'] = 'nothing since: is the task on in the Claude app, and is the app open?'
            add('last-night', good, f"last nightly run {st['day']}: {st.get('result')}" + (f" ({st['note']})" if st.get('note') else ''), 'claude', f'read learning/sleep-runner.log and {me} night status, then do the run once with the skill night')
    return rows

def show(rows):
    for r in rows:
        print(('ok      ' if r['ok'] else 'CLAUDE  ' if r['who'] == 'claude' else 'PERSON  ') + r['text'] + ('' if r['ok'] else '\n          -> ' + r['fix']))

def main():
    ap = argparse.ArgumentParser(prog='aios_setup'); sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('check'); p.add_argument('--json', action='store_true'); p.add_argument('--deep', action='store_true')
    p = sub.add_parser('setup'); p.add_argument('--name', required=True); p.add_argument('--dir')
    sub.add_parser('update')
    p = sub.add_parser('night'); p.add_argument('action', choices=('on', 'off', 'allow', 'run', 'status')); p.add_argument('--terminal', action='store_true')
    a = ap.parse_args()
    if a.cmd == 'check':
        rows = check(a.deep); print(json.dumps(rows, ensure_ascii=False, indent=1)) if a.json else show(rows)
        sys.exit(0 if all(r['ok'] for r in rows) else 1)
    if a.cmd == 'setup': setup(a.name, a.dir)
    elif a.cmd == 'update': update()
    else: night(a.action, a.terminal)

if __name__ == '__main__':
    main()
