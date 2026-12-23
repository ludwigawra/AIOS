#!/usr/bin/env python3
"""refresh-runtime.py: brings a brain's session runtime (.tools/aios_runtime.py) up to the template's version.
   python3 memory/refresh-runtime.py <template .tools folder> <brain folder>
Only a runtime that is an unchanged earlier release (its sha256 is in runtime-versions.txt) is replaced; one
changed by hand is left alone. Run it as the brain's owner: the file keeps its mode, and a symlink is never followed."""
import hashlib, os, sys

tools, brain = sys.argv[1], sys.argv[2]
new, versions = os.path.join(tools, 'aios_runtime.py'), os.path.join(tools, 'runtime-versions.txt')
dst = os.path.join(brain, '.tools', 'aios_runtime.py')
if not (os.path.isfile(new) and os.path.isfile(versions)) or os.path.islink(dst) or not os.path.isfile(dst):
    sys.exit(0)
sha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()
have, known = sha(dst), {l.strip() for l in open(versions) if l.strip() and not l.startswith('#')}
if have not in known or have == sha(new):
    print('runtime left as it is' if have not in known else 'runtime already current')
    sys.exit(0)
tmp = dst + '.new'
if os.path.lexists(tmp):
    os.unlink(tmp)
with open(new, 'rb') as f, open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as g:
    g.write(f.read())
os.chmod(tmp, os.stat(dst).st_mode & 0o7777)
os.replace(tmp, dst)
print('runtime updated in ' + brain)
