import struct, sys
class T(object):
    def __init__(self):
        self.name = None
        self.templates = []
        self.parent = 0
        self.format = None
        self.subtype = None
        self.size = None
        self.align = None
        self.fields = None
        self.flags = 0
def vint(d, p):
    b = d[p]
    if b & 0x80 == 0:
        return b, p + 1
    t = b >> 3
    if t <= 0x17:
        return ((b << 8) | d[p + 1]) & 0x3fff, p + 2
    if t <= 0x1b:
        return ((b << 16) | (d[p + 1] << 8) | d[p + 2]) & 0x1fffff, p + 3
    if t == 0x1c:
        return int.from_bytes(d[p:p + 4], 'big') & 0x7ffffff, p + 4
    if t == 0x1d:
        return int.from_bytes(d[p:p + 5], 'big') & 0x7ffffffff, p + 5
    if t == 0x1e:
        return int.from_bytes(d[p:p + 8], 'big') & 0x7ffffffffffffff, p + 8
    return int.from_bytes(d[p + 1:p + 9], 'big'), p + 9
class File(object):
    def __init__(self, path):
        d = open(path, 'rb').read()
        self.d = d
        self.chunks = {}
        self.walk(0, len(d))
        self.data = self.chunks[b'DATA']
        tstr = self.chunks[b'TST1'].split(b'\0')
        fstr = self.chunks[b'FST1'].split(b'\0')
        tn = self.chunks[b'TNA1']
        n, p = vint(tn, 0)
        self.types = [T() for i in range(n)]
        for i in range(1, n):
            t = self.types[i]
            s, p = vint(tn, p)
            t.name = tstr[s].decode('latin1')
            k, p = vint(tn, p)
            for j in range(k):
                a, p = vint(tn, p)
                b, p = vint(tn, p)
                t.templates.append((tstr[a].decode('latin1'), b))
        tb = self.chunks[b'TBDY']
        p = 0
        while p < len(tb):
            i, p = vint(tb, p)
            if i == 0:
                continue
            t = self.types[i]
            t.parent, p = vint(tb, p)
            fl, p = vint(tb, p)
            if fl & 1:
                t.format, p = vint(tb, p)
            if fl & 2:
                t.subtype, p = vint(tb, p)
            if fl & 4:
                v, p = vint(tb, p)
            if fl & 8:
                t.size, p = vint(tb, p)
                t.align, p = vint(tb, p)
            if fl & 0x10:
                t.flags, p = vint(tb, p)
            if fl & 0x20:
                nf, p = vint(tb, p)
                t.fields = []
                for j in range(nf & 0xffff):
                    a, p = vint(tb, p)
                    b, p = vint(tb, p)
                    c, p = vint(tb, p)
                    e, p = vint(tb, p)
                    t.fields.append((fstr[a].decode('latin1'), c, e))
            if fl & 0x40:
                ni, p = vint(tb, p)
                for j in range(ni):
                    a, p = vint(tb, p)
                    b, p = vint(tb, p)
            if fl & 0x80:
                a, p = vint(tb, p)
        it = self.chunks[b'ITEM']
        self.items = []
        for i in range(len(it) // 12):
            a, off, cnt = struct.unpack('<III', it[i * 12:i * 12 + 12])
            self.items.append((a & 0xffffff, a >> 24, off, cnt))
    def walk(self, p, end):
        d = self.d
        while p < end:
            sz = struct.unpack('>I', d[p:p + 4])[0]
            leaf = sz >> 30 & 1
            sz &= 0x3fffffff
            tag = d[p + 4:p + 8]
            if leaf:
                self.chunks[tag] = d[p + 8:p + sz]
            else:
                self.walk(p + 8, p + sz)
            p += sz
    def fmt(self, i):
        t = self.types[i]
        while t.format is None and t.parent:
            t = self.types[t.parent]
        return t.format or 0
    def size(self, i):
        t = self.types[i]
        while t.size is None and t.parent:
            t = self.types[t.parent]
        return t.size or 0
    def sub(self, i):
        t = self.types[i]
        while t.subtype is None and t.parent:
            t = self.types[t.parent]
        return t.subtype or 0
    def allfields(self, i):
        out = []
        t = self.types[i]
        chain = []
        while True:
            chain.append(t)
            if not t.parent:
                break
            t = self.types[t.parent]
        for t in reversed(chain):
            if t.fields:
                out.extend(t.fields)
        return out
    def tname(self, i):
        t = self.types[i]
        if t.templates:
            return t.name + '<' + ','.join(self.tname(v) if k[0] == 't' else str(v) for k, v in t.templates) + '>'
        return t.name
    def item(self, idx):
        if idx == 0 or idx >= len(self.items):
            return None
        ty, kind, off, cnt = self.items[idx]
        sz = self.size(ty)
        f = self.fmt(ty) & 0x1f
        if f == 4 and sz == 1 and self.types[ty].name == 'char':
            return self.data[off:off + cnt].split(b'\0')[0].decode('latin1')
        if kind & 0x20:
            return [self.read(ty, off + k * sz) for k in range(cnt)]
        return self.read(ty, off)
    def read(self, ty, off):
        d = self.data
        fm = self.fmt(ty)
        k = fm & 0x1f
        sz = self.size(ty)
        t = self.types[ty]
        if k == 2:
            return int.from_bytes(d[off:off + sz], 'little') != 0
        if k == 3:
            return self.item(int.from_bytes(d[off:off + sz], 'little'))
        if k == 4:
            return int.from_bytes(d[off:off + sz], 'little', signed=bool(fm & 0x200))
        if k == 5:
            if sz == 4:
                return struct.unpack('<f', d[off:off + 4])[0]
            if sz == 8:
                return struct.unpack('<d', d[off:off + 8])[0]
            if sz == 2:
                return struct.unpack('<e', d[off:off + 2])[0]
            return d[off:off + sz]
        if k == 6:
            return self.item(int.from_bytes(d[off:off + sz], 'little'))
        if k == 8:
            st = self.sub(ty)
            if fm >> 8:
                n = fm >> 8
                es = self.size(st)
                return [self.read(st, off + j * es) for j in range(n)]
            return self.item(int.from_bytes(d[off:off + sz], 'little')) or []
        if k == 7 or t.fields is not None or self.allfields(ty):
            out = {'_type': self.tname(ty)}
            for name, fo, ft in self.allfields(ty):
                out[name] = self.read(ft, off + fo)
            return out
        return d[off:off + sz]
if __name__ == '__main__':
    f = File(sys.argv[1])
    for i, t in enumerate(f.types):
        if i and t.fields is not None:
            print(i, f.tname(i), 'size', f.size(i), 'fmt', hex(f.fmt(i)), 'parent', f.tname(t.parent) if t.parent else None)
            for name, fo, ft in t.fields:
                print('     +%d %s : %s (fmt %s size %d sub %s)' % (fo, name, f.tname(ft), hex(f.fmt(ft)), f.size(ft), f.tname(f.sub(ft)) if f.sub(ft) else ''))
    print(len(f.items), f.items[:12])
