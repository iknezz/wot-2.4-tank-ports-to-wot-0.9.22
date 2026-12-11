import struct, sys, re
def sections(path):
    d = open(path, 'rb').read()
    magic = d[:4].hex()
    tl = struct.unpack('<I', d[-4:])[0]
    t = d[-4 - tl:-4]
    out = []
    p = 0
    off = 4
    while p < len(t):
        sz = struct.unpack('<I', t[p:p + 4])[0]
        p += 20
        nl = struct.unpack('<I', t[p:p + 4])[0]
        p += 4
        name = t[p:p + nl].decode('latin1')
        p += (nl + 3) & ~3
        out.append((name, off, sz))
        off += (sz + 3) & ~3
    return magic, d, out
for path in sys.argv[1:]:
    magic, d, secs = sections(path)
    print(path.split('scratchpad/')[-1], 'magic', magic, 'size', len(d))
    for name, off, sz in secs:
        head = d[off:off + 96]
        txt = re.findall(rb'[A-Za-z0-9_]{4,}', head)
        print('   ', name, sz, head[:8].hex(), [x.decode() for x in txt][:4])
