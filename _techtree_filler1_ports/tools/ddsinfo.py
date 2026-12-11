import sys, struct, glob, os, collections
c = collections.Counter()
for p in glob.glob(sys.argv[1] + '/**/*.dds', recursive=True):
    d = open(p, 'rb').read(148)
    h, w, _, _, mips = struct.unpack('<5I', d[12:32])
    fourcc = d[84:88]
    fmt = fourcc.decode('latin1') if fourcc != b'\0\0\0\0' else 'RGB%d' % struct.unpack('<I', d[88:92])[0]
    if fourcc == b'DX10':
        fmt = 'DX10:%d' % struct.unpack('<I', d[128:132])[0]
    key = os.path.basename(p).split('_')[-1].replace('.dds', '')
    if key == 'hd':
        key = os.path.basename(p).split('_')[-2] + '_hd'
    c[(key, fmt)] += 1
    if len(sys.argv) > 2:
        print(os.path.basename(p), w, h, mips, fmt)
for k, v in sorted(c.items()):
    print(k, v)
