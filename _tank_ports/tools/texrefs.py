import glob
import os
import pickle
import re
import subprocess
import sys

PXML = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pxml.py')

if len(sys.argv) < 5:
    raise SystemExit('usage: texrefs.py <converted_model_folder> <VehicleName> <old.idx> <new.idx>')
root, vehicle = sys.argv[1], sys.argv[2].lower()
old = pickle.load(open(sys.argv[3], 'rb'))
new = pickle.load(open(sys.argv[4], 'rb'))
refs = set()
for p in glob.glob(root + '/**/*', recursive=True):
    if p.endswith('.visual_processed') or p.endswith('.model'):
        t = subprocess.run([sys.executable, '-I', PXML, p], capture_output=True, text=True).stdout
        for m in re.findall(r'<(?:Texture|parent|nodefullVisual|nodelessVisual)> (\S+)', t):
            refs.add(m)
for r in sorted(refs):
    k = r.lower()
    cands = [k] if k.endswith('.dds') else [k + '.model', k + '.visual_processed']
    for c in cands:
        if vehicle in c:
            st = 'own ' + ('ok' if c in new else 'MISSING-IN-NEW')
        else:
            st = ('in0922' if c in old else 'NOT-in-0922') + (' ' + new[c][0] if c in new else ' not-in-new')
        print(st.ljust(40), c)
