import os
import struct
import sys
import zipfile
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_flags as bf

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
GUI_PACKAGE = os.path.join(GAME, 'res', 'packages', 'gui.pkg')
MEMBER = 'gui/flash/common_i18n.swf'
TARGET = os.path.join(PORTS, 'payload', 'res_mods', VERSION, 'gui', 'flash', 'common_i18n.swf')
LOOKUPS = ('nations', 'nation_tree_title', 'maps_icons_tankmen_icons_barracks', 'getFilterNation')
CALL_PROPERTY = 0x46
PUSH_BYTE = 0x24
IF_NE = 0x14
OPEN = b'\x29\x02\x10'


def find_check(abc, name):
    strings, multinames, instances, bodies = bf.abc_layout(bytes(abc))
    marker = strings.index('[%s]:locale key "' % name)
    hits = []
    for body in bodies.values():
        start, end = body['code']
        ops = bf.decode(bytes(abc[start:end]), branches=True)
        if not any(op == 0x2C and args and args[0] == marker for at, op, args, after in ops):
            continue
        for index in range(1, len(ops) - 1):
            at, op, args, after = ops[index]
            if (op == PUSH_BYTE and args[0] == 0xFF and ops[index + 1][1] == IF_NE and
                    ops[index - 1][1] == CALL_PROPERTY):
                hits.append((start + at, ops[index + 1][2][0], start, end))
    if len(hits) != 1:
        raise SystemExit('%s: expected one key list check, found %d' % (name, len(hits)))
    return hits[0]


def open_lookup(abc, name):
    at, target, start, end = find_check(abc, name)
    abc[at] = OPEN[0]
    abc[at + 1] = OPEN[1]
    abc[at + 2] = OPEN[2]
    ops = bf.decode(bytes(abc[start:end]), branches=True)
    jumps = [entry for entry in ops if entry[0] == at + 2 - start]
    if not jumps or jumps[0][1] != 0x10 or jumps[0][2][0] != target:
        raise SystemExit('%s: the patched jump does not reach the key return' % name)


def patch(data):
    tags = bf.read_tags(data, bf.body_start(data), len(data))
    output = []
    done = []
    for code, body in tags:
        if code in (bf.DO_ABC, bf.DO_ABC_OLD):
            head = body[:body.index(b'\0', 4) + 1] if code == bf.DO_ABC else b''
            abc = bytearray(body[len(head):])
            strings = bf.abc_layout(bytes(abc))[0]
            for name in LOOKUPS:
                if '[%s]:locale key "' % name in strings:
                    open_lookup(abc, name)
                    done.append(name)
            body = head + bytes(abc)
        output.append((code, body))
    missing = [name for name in LOOKUPS if name not in done]
    if missing:
        raise SystemExit('lookups not found: %s' % ', '.join(missing))
    body = b''.join(bf.write_tag(c, b) for c, b in output)
    rect = data[8:bf.body_start(data)]
    full = data[:4] + struct.pack('<I', 8 + len(rect) + len(body)) + rect + body
    return b'CWS' + full[3:8] + zlib.compress(full[8:], 9), done


def main(argv):
    source = bf.uncompress(zipfile.ZipFile(GUI_PACKAGE).read(MEMBER))
    data, done = patch(source)
    check = bf.uncompress(data)
    if len(check) != len(source):
        raise SystemExit('the patched file changed size')
    if sum(a != b for a, b in zip(check, source)) != 3 * len(done):
        raise SystemExit('the patch touched more than the key list checks')
    os.makedirs(os.path.dirname(TARGET), exist_ok=True)
    with open(TARGET, 'wb') as handle:
        handle.write(data)
    print('%s: %s return their key even when it is missing from the stock key list' % (
        os.path.relpath(TARGET, PORTS), ', '.join(done)))


if __name__ == '__main__':
    main(sys.argv)
