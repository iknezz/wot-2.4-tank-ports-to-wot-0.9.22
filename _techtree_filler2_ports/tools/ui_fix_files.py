import fnmatch
import hashlib
import os
import re
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
SOURCE = os.path.join(GAME, '_ui_fixes', 'res_mods', VERSION)
RECORD = os.path.join(PORTS, 'ui_fixes', 'res_mods_files.txt')
SKIP = os.path.join(PORTS, 'ui_fixes', 'res_mods_skip.txt')
MO_MAGIC = 0x950412de
SHARED = 'gui/flash/techtree/tree-shared.xml'
NATIONS_BLOCK = re.compile(r'(<available-nations>)(.*?)(</available-nations>)', re.S)
NATION = re.compile(r'<nation>\s*([^<\s]+)\s*</nation>')


def sha1(data):
    return hashlib.sha1(data).hexdigest()


def read_bytes(path):
    with open(path, 'rb') as handle:
        return handle.read()


def write_bytes(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as handle:
        handle.write(data)


def read_mo(data, label):
    magic, revision, count, keys, values = struct.unpack_from('<5I', data, 0)
    if magic != MO_MAGIC:
        raise SystemExit('%s is not a .mo file' % label)
    entries = {}
    for index in range(count):
        key_length, key_at = struct.unpack_from('<2I', data, keys + index * 8)
        value_length, value_at = struct.unpack_from('<2I', data, values + index * 8)
        entries[data[key_at:key_at + key_length]] = data[value_at:value_at + value_length]
    return entries


def write_mo(entries):
    order = sorted(entries)
    count = len(order)
    keys_at = 28
    values_at = keys_at + count * 8
    blob_at = values_at + count * 8
    tables = bytearray()
    blob = bytearray()
    for key in order:
        tables += struct.pack('<2I', len(key), blob_at + len(blob))
        blob += key + b'\0'
    for key in order:
        value = entries[key]
        tables += struct.pack('<2I', len(value), blob_at + len(blob))
        blob += value + b'\0'
    return struct.pack('<7I', MO_MAGIC, 0, count, keys_at, values_at, 0, blob_at) + bytes(tables) + bytes(blob)


def nations_of(text, label):
    match = NATIONS_BLOCK.search(text)
    if not match:
        raise SystemExit('%s has no available-nations list' % label)
    return match, NATION.findall(match.group(2))


def merge_nations(text, fix_text):
    match, names = nations_of(text, SHARED)
    order = nations_of(fix_text, 'the UI fix ' + SHARED)[1]
    wanted = order + [name for name in names if name not in order]
    if wanted == names:
        return text, names
    body = ''.join('\n\t\t<nation>\t%s\t</nation>' % name for name in wanted) + '\n\t'
    return text[:match.start(2)] + body + text[match.end(2):], wanted


def read_record():
    record = {}
    if os.path.isfile(RECORD):
        with open(RECORD, encoding='utf-8') as handle:
            for line in handle:
                parts = line.rstrip('\r\n').split('\t')
                if len(parts) == 3:
                    record[parts[1]] = (parts[0], parts[2])
    return record


def write_record(record):
    rows = ['%s\t%s\t%s' % (record[rel][0], rel, record[rel][1]) for rel in sorted(record, key=str.lower)]
    with open(RECORD, 'w', encoding='utf-8', newline='\n') as handle:
        handle.write('\n'.join(rows) + '\n')


def skip_patterns():
    if not os.path.isfile(SKIP):
        return []
    with open(SKIP, encoding='utf-8-sig') as handle:
        return [line.strip().replace('\\', '/').lower() for line in handle if line.strip()]


def source_files(skip):
    rows = []
    skipped = []
    for root, dirs, files in os.walk(SOURCE):
        for name in files:
            rel = os.path.relpath(os.path.join(root, name), SOURCE).replace(os.sep, '/')
            if any(fnmatch.fnmatchcase(rel.lower(), pattern) for pattern in skip):
                skipped.append(rel)
            else:
                rows.append(rel)
    return sorted(rows, key=str.lower), sorted(skipped, key=str.lower)


def remove_empty(folder):
    while os.path.normcase(folder) != os.path.normcase(PAYLOAD) and os.path.isdir(folder) and not os.listdir(folder):
        os.rmdir(folder)
        folder = os.path.dirname(folder)


def main(argv):
    if not os.path.isdir(SOURCE):
        print('UI fixes: no %s, the payload keeps the UI fix files it has' % SOURCE)
        return {}
    old = read_record()
    record = {}
    counts = {'copied': 0, 'same': 0, 'merged': 0, 'replaced': 0, 'removed': 0}
    wanted, skipped = source_files(skip_patterns())
    for rel in skipped:
        print('UI fixes: left out %s (%s)' % (rel, os.path.relpath(SKIP, PORTS)))
    for rel in wanted:
        fix = read_bytes(os.path.join(SOURCE, *rel.split('/')))
        target = os.path.join(PAYLOAD, *rel.split('/'))
        mine = read_bytes(target) if os.path.isfile(target) else None
        earlier = old.get(rel)
        if mine is not None and earlier and earlier[1] == 'copied' and sha1(mine) == earlier[0]:
            mine = None
        lower = rel.lower()
        if mine is not None and lower.startswith('text/lc_messages/') and lower.endswith('.mo'):
            entries = read_mo(mine, rel)
            entries.update(read_mo(fix, 'the UI fix ' + rel))
            result = write_mo(entries)
            how = 'merged'
        elif mine is not None and lower == SHARED:
            text, names = merge_nations(mine.decode('utf-8'), fix.decode('utf-8'))
            result = text.encode('utf-8')
            how = 'nations'
            print('UI fixes: %s nations %s' % (SHARED, ' '.join(names)))
        else:
            result = fix
            how = 'copied'
            if mine is not None and mine != fix:
                counts['replaced'] += 1
                print('UI fixes: replaced the payload\'s own %s' % rel)
        if mine == result or (mine is None and os.path.isfile(target) and read_bytes(target) == result):
            counts['same'] += 1
        else:
            write_bytes(target, result)
            counts['merged' if how != 'copied' else 'copied'] += 1
        record[rel] = (sha1(result), how)
    for rel, (digest, how) in old.items():
        if rel in record or how != 'copied':
            continue
        target = os.path.join(PAYLOAD, *rel.split('/'))
        if os.path.isfile(target) and sha1(read_bytes(target)) == digest:
            os.remove(target)
            remove_empty(os.path.dirname(target))
            counts['removed'] += 1
    write_record(record)
    print('UI fixes: %d files from %s (%d written, %d merged, %d already in place, %d left out, %d no longer wanted removed)'
          % (len(record), os.path.relpath(SOURCE, GAME), counts['copied'], counts['merged'], counts['same'], len(skipped),
             counts['removed']))
    return record


if __name__ == '__main__':
    main(sys.argv)
