import sys, os
import xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bwxml


def loadany(p):
    d = open(p, 'rb').read()
    if d[:4] == bytes([0x45, 0x4E, 0xA1, 0x62]):
        return bwxml.load(p)

    def conv(e):
        n = bwxml.Node(e.tag, (e.text or '').strip())
        for c in e:
            n.children.append(conv(c))
        return n
    return conv(ET.fromstring(d))


def paths(n, pre, out):
    for c in n.children:
        p = pre + '/' + c.name
        out.add(p)
        paths(c, p, out)
    return out


a = loadany(sys.argv[1])
b = loadany(sys.argv[2])
pa, pb = paths(a, '', set()), paths(b, '', set())
skip = sys.argv[3].split(';') if len(sys.argv) > 3 else []


def keep(p):
    return not any(k in p for k in skip)


print('ONLY IN FIRST:')
for p in sorted(pa - pb):
    if keep(p):
        print('  ', p)
print('ONLY IN SECOND:')
for p in sorted(pb - pa):
    if keep(p):
        print('  ', p)
