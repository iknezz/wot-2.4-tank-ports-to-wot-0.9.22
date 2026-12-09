import struct, sys, base64
def rd_dict(d, p):
    names = []
    while True:
        e = d.index(b'\0', p)
        s = d[p:e]
        p = e + 1
        if not s:
            break
        names.append(s.decode('latin1'))
    return names, p
def val(d, t, raw):
    if t == 1:
        return raw.decode('utf8', 'replace')
    if t == 2:
        n = len(raw)
        if n == 0:
            return '0'
        return str(struct.unpack({1: '<b', 2: '<h', 4: '<i', 8: '<q'}[n], raw)[0])
    if t == 3:
        n = len(raw) // 4
        return ' '.join('%g' % x for x in struct.unpack('<%df' % n, raw))
    if t == 4:
        return 'true' if raw and raw != b'\0' else 'false'
    if t == 5:
        return base64.b64encode(raw).decode()
    return raw.hex()
def elem(d, p, names, name, out, ind):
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
    prev = oend
    text = val(d, ot, d[base:base + oend]) if ot != 0 else ''
    out.append('%s<%s> %s' % ('  ' * ind, name, text))
    for ni, di in kids:
        end = di & 0x0fffffff
        t = di >> 28
        if t == 0:
            elem(d, base + prev, names, names[ni], out, ind + 1)
        else:
            out.append('%s<%s> %s' % ('  ' * (ind + 1), names[ni], val(d, t, d[base + prev:base + end])))
        prev = end
    return base + prev
d = open(sys.argv[1], 'rb').read()
if d[:4] != b'\x45\x4e\xa1\x62':
    sys.stdout.write(d.decode('utf8', 'replace'))
else:
    names, p = rd_dict(d, 5)
    out = []
    elem(d, p, names, 'root', out, 0)
    sys.stdout.write('\n'.join(out) + '\n')
