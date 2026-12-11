import struct, base64
class Node(object):
    def __init__(self, name, text='', children=None):
        self.name = name
        self.text = text
        self.children = children if children is not None else []
    def get(self, path):
        n = self
        for p in path.split('/'):
            n = next((c for c in n.children if c.name == p), None)
            if n is None:
                return None
        return n
    def all(self, name):
        return [c for c in self.children if c.name == name]
    def remove(self, *names):
        self.children = [c for c in self.children if c.name not in names]
    def add(self, name, text='', children=None, before=None):
        n = Node(name, text, children)
        if before is not None:
            for i, c in enumerate(self.children):
                if c.name == before:
                    self.children.insert(i, n)
                    return n
        self.children.append(n)
        return n
    def set(self, name, text):
        n = self.get(name)
        if n is None:
            n = self.add(name)
        n.text = text
        return n
    def copy(self):
        return Node(self.name, self.text, [c.copy() for c in self.children])
def f32(x):
    for p in range(1, 10):
        s = '%.*g' % (p, x)
        if struct.pack('<f', float(s)) == struct.pack('<f', x):
            break
    if 'e' in s:
        s = '%.9f' % x
        s = s.rstrip('0').rstrip('.')
    return s
def _val(t, raw, name):
    if t == 1:
        return raw.decode('utf8', 'replace')
    if t == 2:
        n = len(raw)
        if n == 0:
            return '0'
        return str(struct.unpack({1: '<b', 2: '<h', 4: '<i', 8: '<q'}[n], raw)[0])
    if t == 3:
        n = len(raw) // 4
        return ' '.join(f32(x) for x in struct.unpack('<%df' % n, raw))
    if t == 4:
        return 'true' if raw and raw != b'\0' else 'false'
    if t == 5:
        return base64.b64encode(raw).decode()
    return ''
def _elem(d, p, names, name):
    n = struct.unpack('<H', d[p:p + 2])[0]
    p += 2
    own = struct.unpack('<I', d[p:p + 4])[0]
    p += 4
    kids = []
    for i in range(n):
        ni, di = struct.unpack('<HI', d[p:p + 6])
        p += 6
        kids.append((ni, di))
    base = p
    oend = own & 0x0fffffff
    ot = own >> 28
    node = Node(name, _val(ot, d[base:base + oend], name) if ot != 0 else '')
    node.rawtype = ot
    prev = oend
    for ni, di in kids:
        end = di & 0x0fffffff
        t = di >> 28
        if t == 0:
            c, _ = _elem(d, base + prev, names, names[ni])
        else:
            c = Node(names[ni], _val(t, d[base + prev:base + end], names[ni]))
            c.rawtype = t
            c.rawlen = end - prev
        node.children.append(c)
        prev = end
    return node, base + prev
def load(path):
    return loads(open(path, 'rb').read(), path)
def loads(d, label='data'):
    if d[:4] != b'\x45\x4e\xa1\x62':
        raise Exception('not packed: ' + label)
    names = []
    p = 5
    while True:
        e = d.index(b'\0', p)
        s = d[p:e]
        p = e + 1
        if not s:
            break
        names.append(s.decode('latin1'))
    node, _ = _elem(d, p, names, 'root')
    return node
def esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
def dump(n, ind=0, out=None, rootname=None):
    top = out is None
    if top:
        out = []
    name = rootname if (top and rootname) else n.name
    t = '\t' * ind
    kids = [c for c in n.children if ':' not in c.name]
    if n.name == 'transform' and getattr(n, 'rawtype', 0) == 3 and len(n.text.split()) == 12 and not kids:
        v = n.text.split()
        out.append('%s<%s>' % (t, name))
        for r in range(4):
            out.append('%s\t<row%d>\t%s\t</row%d>' % (t, r, ' '.join(v[r * 3:r * 3 + 3]), r))
        out.append('%s</%s>' % (t, name))
    elif not kids:
        out.append('%s<%s>\t%s\t</%s>' % (t, name, esc(n.text), name))
    else:
        out.append('%s<%s>%s' % (t, name, ('\t' + esc(n.text)) if n.text else ''))
        for c in kids:
            dump(c, ind + 1, out)
        out.append('%s</%s>' % (t, name))
    if top:
        return '\n'.join(out) + '\n'
def save(path, n, rootname):
    import os
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, 'w', encoding='utf8', newline='\n').write(dump(n, rootname=rootname))
