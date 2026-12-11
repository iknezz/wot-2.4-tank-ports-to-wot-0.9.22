import struct
def load(path):
    d = open(path, 'rb').read()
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
        out.append((name, d[off:off + sz]))
        off += (sz + 3) & ~3
    return out
def save(path, secs):
    body = b'\x65\x4e\xa1\x42'
    table = b''
    for name, data in secs:
        body += data + b'\0' * (-len(data) % 4)
        nb = name.encode('latin1')
        table += struct.pack('<I', len(data)) + b'\0' * 16 + struct.pack('<I', len(nb)) + nb + b'\0' * (-len(nb) % 4)
    open(path, 'wb').write(body + table + struct.pack('<I', len(table)))
