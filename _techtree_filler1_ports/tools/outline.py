import sys
skip = set(sys.argv[2].split(','))
lines = open(sys.argv[1]).read().split('\n')
hide = None
for l in lines:
    ind = len(l) - len(l.lstrip())
    if hide is not None:
        if ind > hide:
            continue
        hide = None
    tag = l.strip().split('>')[0].lstrip('<')
    if tag in skip:
        hide = ind
        print(l + ' ...')
        continue
    print(l)
