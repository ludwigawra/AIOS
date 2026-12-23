#!/usr/bin/env python3
"""aios_turn.py: one turn of the nightly run, when a Claude session does the thinking (a scheduled task in the Claude app).

    python3 .tools/aios/aios_turn.py          the nightly run. Run it again and again, until it says DONE
    python3 .tools/aios/aios_turn.py read-in  the same way for the first read-in (aios_onboard.py)

The night program runs in the background and puts each question in a file. This program waits for the next question and
prints where it is and where the answer goes. No claude command and no sign-in of its own is needed. If the session goes
away the program gives up by itself, publishes nothing half done, and the same conversations are taken the next time."""
import json, os, subprocess, sys, time
from pathlib import Path

BRAIN = Path(os.environ.get('AIOS_BRAIN') or Path(__file__).resolve().parents[2])
ASK = BRAIN / '.runtime/v2/ask'
WAIT = 90           # seconds in one turn: well under the time a session gives a command

def alive(pid):
    try: os.kill(pid, 0); return True
    except (OSError, TypeError): return False

def question():
    for q in sorted(ASK.glob('q-*.md')):
        if not q.with_name(q.name.replace('q-', 'a-', 1)).exists(): return q
    return None

def main():
    read_in = sys.argv[1:] == ['read-in']
    if sys.argv[1:] and not read_in: sys.exit(__doc__)
    ASK.mkdir(parents=True, exist_ok=True)
    pidfile, out = ASK / 'pid', ASK / 'output.log'
    try: pid = int(pidfile.read_text())
    except (OSError, ValueError): pid = 0
    if not (pid and alive(pid)):
        for p in ASK.iterdir(): p.unlink()
        # The parent leaves at once, so the run is no child of this turn and leaves no zombie that looks alive.
        code = ('import os,subprocess,sys\n'
                'p=subprocess.Popen([sys.executable,sys.argv[1],"run"],stdin=subprocess.DEVNULL,stdout=open(sys.argv[2],"w"),stderr=subprocess.STDOUT,start_new_session=True)\n'
                'open(sys.argv[3],"w").write(str(p.pid))')
        env = dict(os.environ, AIOS_BRAIN=str(BRAIN), AIOS_MODEL_DIR=str(ASK), AIOS_BACKGROUND='1',
                   AIOS_SLEEP_HOST='mac' if sys.platform == 'darwin' else 'server')
        subprocess.run([sys.executable, '-c', code, str(BRAIN / '.tools/aios' / ('aios_onboard.py' if read_in else 'aios-sleep')), str(out), str(pidfile)], env=env, check=True)
        pid = int(pidfile.read_text())
    end = time.time() + WAIT
    while time.time() < end:
        running = alive(pid)             # read before the question, so a last question is not missed
        q = question()
        if running and q:
            # The task may stand in any folder: outside the AIOS folder the paths are given in full.
            shown = q.relative_to(BRAIN) if Path.cwd().resolve() == BRAIN.resolve() else q
            print(f'QUESTION {shown}\nANSWER   {shown.with_name(shown.name.replace("q-", "a-", 1)).as_posix()}'); return
        if not running:
            print('DONE ' + ' '.join(out.read_text(errors='replace').split())[-300:])
            if read_in: return
            try: st = json.loads((BRAIN / '.runtime/v2/night/state.json').read_text()); print(f"night {st.get('day')}: {st.get('result')} {st.get('note') or ''}".strip())
            except (OSError, ValueError): pass
            for p in ASK.glob('[qa]-*.md'): p.unlink()
            return
        time.sleep(0.5)
    print('WAIT the program is working. Run this again.')

if __name__ == '__main__':
    main()
