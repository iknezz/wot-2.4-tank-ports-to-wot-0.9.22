import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hktag

f = hktag.File(sys.argv[1])
root = f.item(1)


def show(o, d=0, maxd=5):
    if isinstance(o, dict):
        for k, v in o.items():
            if isinstance(v, (dict, list)) and d < maxd:
                print('  ' * d + k + (' [%d]' % len(v) if isinstance(v, list) else ''))
                show(v if isinstance(v, dict) else v[:int(sys.argv[3])], d + 1, maxd)
            else:
                print('  ' * d + k + ' = ' + repr(v)[:110])
    elif isinstance(o, list):
        for v in o:
            if isinstance(v, (dict, list)):
                show(v, d, maxd)
                print('  ' * d + '--')
            else:
                print('  ' * d + repr(v)[:110])


for nv in root['namedVariants']:
    print('VARIANT', nv['name'], nv['className'])
    show(nv['variant'], 1, int(sys.argv[2]))
