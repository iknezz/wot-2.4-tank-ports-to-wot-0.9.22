import collections
import glob
import os
import re
import subprocess
import sys

PXML = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pxml.py')
root = sys.argv[1]
fx = collections.Counter()
props = collections.Counter()
other = collections.Counter()
for p in glob.glob(root + '/**/*', recursive=True):
    if p.endswith('.visual_processed') or p.endswith('.model') or p.endswith('.track'):
        t = subprocess.run([sys.executable, '-I', PXML, p], capture_output=True, text=True).stdout
        for l in t.split('\n'):
            s = l.strip()
            if s.startswith('<fx>'):
                fx[s[5:]] += 1
            elif s.startswith('<property>'):
                props[s[11:]] += 1
            else:
                m = re.match(r'<([^>]+)>', s)
                if m and not m.group(1).startswith('row') and m.group(1) not in ('identifier', 'transform', 'node', 'Texture', 'Bool', 'Float', 'Vector4', 'Int'):
                    other[os.path.splitext(p)[1] + ':' + m.group(1)] += 1
print('FX', dict(fx))
print('PROPS', sorted(props))
print('TAGS', sorted(other))
