import sys, os, re, struct, unicodedata
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mo


def plain(text):
    return ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c))


def write(path, entries):
    items = sorted((k.encode('utf8'), v.encode('utf8')) for k, v in entries.items())
    n = len(items)
    o1 = 28
    o2 = o1 + n * 8
    pos = o2 + n * 8
    kt = b''
    vt = b''
    blob = b''
    for k, v in items:
        kt += struct.pack('<2I', len(k), pos + len(blob))
        blob += k + b'\0'
    for k, v in items:
        vt += struct.pack('<2I', len(v), pos + len(blob))
        blob += v + b'\0'
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, 'wb').write(struct.pack('<7I', 0x950412de, 0, n, o1, o2, 0, 0) + kt + vt + blob)


def main(argv):
    base_path, source_path, out_path = argv[1:4]
    section = os.path.splitext(os.path.basename(out_path))[0]
    base = mo.read(base_path)
    source = mo.read(source_path)
    wanted = []
    for f in argv[4:]:
        for key in re.findall(r'#%s:([^\s<]+)' % re.escape(section), open(f, encoding='utf8', errors='replace').read()):
            if key not in wanted:
                wanted.append(key)
    copied, missing = [], []
    for key in wanted:
        if key in base:
            continue
        if key in source:
            base[key] = plain(source[key])
            copied.append(key)
        else:
            missing.append(key)
    write(out_path, base)
    check = mo.read(out_path)
    if any(check.get(k) != base[k] for k in base) or len(check) != len(base):
        raise SystemExit('the written file does not read back the same')
    print('%s: %d strings, %d copied: %s' % (out_path, len(check), len(copied), ', '.join(copied)))
    for key in copied:
        print('  %s = %r' % (key, check[key][:80]))
    for key in missing:
        print('  missing in both files: %s' % key)


if __name__ == '__main__':
    main(sys.argv)
