import sys, os, struct, glob, base64

MAGIC = b'\x45\x4e\xa1\x62'
NEW_PROPERTIES = ('DetailsMaps', 'g_defaultDetail', 'g_detailParams', 'g_dirtLevel', 'g_glossMax', 'g_glossMin',
                  'g_heatColorGradient', 'g_heatEmissionCoefficient', 'g_heatMap', 'g_metallicDetailInfluence',
                  'g_tilingRatio', 'g_useOverheatMechanic', 'ditherTestEnable')
NEW_SECTIONS = ('missingBspMaterial', 'projAreaCoeff')
PATTERNS = ('*.visual_processed', '*.model')


class Raw(object):
    def __init__(self, name, kind, raw, element, children):
        self.name, self.kind, self.raw, self.element, self.children = name, kind, raw, element, children

    def text(self):
        return self.raw.decode('utf8', 'replace').strip() if self.kind == 1 else ''


def parse(data):
    if data[:4] != MAGIC:
        raise ValueError('not packed')
    names = []
    p = 5
    while True:
        e = data.index(b'\0', p)
        s = data[p:e]
        p = e + 1
        if not s:
            break
        names.append(s.decode('latin1'))

    def elem(p, name):
        n = struct.unpack('<H', data[p:p + 2])[0]
        own = struct.unpack('<I', data[p + 2:p + 6])[0]
        p += 6
        kids = [struct.unpack('<HI', data[p + i * 6:p + i * 6 + 6]) for i in range(n)]
        base = p + n * 6
        oend = own & 0x0fffffff
        node = Raw(name, own >> 28, data[base:base + oend], True, [])
        prev = oend
        for ni, di in kids:
            end = di & 0x0fffffff
            t = di >> 28
            if t == 0:
                c, _ = elem(base + prev, names[ni])
            else:
                c = Raw(names[ni], t, data[base + prev:base + end], False, [])
            node.children.append(c)
            prev = end
        return node, base + prev
    root, _ = elem(p, 'root')
    return data[:5], names, root


def encode(head, names, root):
    used = []

    def collect(n):
        for c in n.children:
            if c.name not in used:
                used.append(c.name)
            collect(c)
    collect(root)
    order = [x for x in names if x in used] + [x for x in used if x not in names]
    index = dict((x, i) for i, x in enumerate(order))

    def elem(n):
        blob = n.raw
        descs = b''
        for c in n.children:
            if c.element:
                blob += elem(c)
                t = 0
            else:
                blob += c.raw
                t = c.kind
            descs += struct.pack('<HI', index[c.name], (t << 28) | len(blob))
        return struct.pack('<HI', len(n.children), (n.kind << 28) | len(n.raw)) + descs + blob
    return head + b''.join(x.encode('latin1') + b'\0' for x in order) + b'\0' + elem(root)


def strip(root):
    removed = []

    def walk(n):
        keep = []
        handles = set()
        for c in n.children:
            if c.name == 'property' and c.kind == 1 and b'\n' in c.raw.strip():
                c.raw = c.raw.strip().split(b'\n')[0].strip()
                removed.append('name of ' + c.text())
            name = base64.b64encode(c.raw).decode('latin1') if c.kind == 5 else c.text()
            if c.name == 'property' and name in NEW_PROPERTIES:
                removed.append(name)
                continue
            if c.name in NEW_SECTIONS:
                removed.append(c.name)
                continue
            if c.name == 'ikHandle':
                handle = next((base64.b64encode(k.raw).decode('latin1') if k.kind == 5 else k.text() for k in c.children if k.name == 'identifier'), None)
                if handle is not None and handle in handles:
                    removed.append('second ikHandle ' + handle)
                    continue
                handles.add(handle)
            walk(c)
            keep.append(c)
        n.children = keep
    walk(root)
    return removed


def main(argv):
    folder = argv[1]
    total = 0
    paths = [p for pattern in PATTERNS for p in glob.glob(os.path.join(folder, '**', pattern), recursive=True)]
    for path in sorted(paths):
        data = open(path, 'rb').read()
        if data[:4] != MAGIC:
            continue
        head, names, root = parse(data)
        if encode(head, names, root) != data:
            raise SystemExit('round trip differs: ' + path)
        removed = strip(root)
        if removed:
            out = encode(head, names, root)
            check = parse(out)[2]
            if strip(check):
                raise SystemExit('strip did not hold: ' + path)
            open(path, 'wb').write(out)
            total += 1
            print('%s: removed %d (%s)' % (os.path.relpath(path, folder), len(removed), ', '.join(sorted(set(removed)))))
    print('%d file(s) changed' % total)


if __name__ == '__main__':
    main(sys.argv)
