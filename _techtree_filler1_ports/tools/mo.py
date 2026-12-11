import struct, sys
def read(path):
    d = open(path, 'rb').read()
    magic, ver, n, o1, o2 = struct.unpack('<5I', d[:20])
    out = {}
    for i in range(n):
        l, o = struct.unpack('<2I', d[o1 + i * 8:o1 + i * 8 + 8])
        k = d[o:o + l].decode('utf8')
        l, o = struct.unpack('<2I', d[o2 + i * 8:o2 + i * 8 + 8])
        out[k] = d[o:o + l].decode('utf8')
    return out
if __name__ == '__main__':
    m = read(sys.argv[1])
    for k in sorted(m):
        if any(s in k for s in sys.argv[2].split(';')):
            print(repr(k), '=>', repr(m[k])[:300])
