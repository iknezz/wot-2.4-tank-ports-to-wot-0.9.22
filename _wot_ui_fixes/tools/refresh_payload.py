import hashlib
import os
import shutil
import sys

PORTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
SOURCE = os.path.join(GAME, '_ui_fixes', 'res_mods', VERSION)
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
RECORD = os.path.join(PORTS, 'installed_files.txt')


def sha1(path):
    digest = hashlib.sha1()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def files_under(root):
    found = []
    for folder, _, names in os.walk(root):
        for name in names:
            found.append(os.path.relpath(os.path.join(folder, name), root).replace(os.sep, '/'))
    return sorted(found, key=str.lower)


def remove_empty(root):
    for folder, _, _ in sorted(os.walk(root), key=lambda row: -len(row[0])):
        if folder != root and not os.listdir(folder):
            os.rmdir(folder)


def main():
    if not os.path.isdir(SOURCE):
        sys.exit('there is no %s' % SOURCE)
    wanted = files_under(SOURCE)
    counts = {'copied': 0, 'same': 0, 'removed': 0}
    for rel in wanted:
        source = os.path.join(SOURCE, rel)
        target = os.path.join(PAYLOAD, rel)
        if os.path.isfile(target) and os.path.getsize(target) == os.path.getsize(source) and sha1(target) == sha1(source):
            counts['same'] += 1
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy2(source, target)
        counts['copied'] += 1
    keep = set(rel.lower() for rel in wanted)
    for rel in files_under(PAYLOAD):
        if rel.lower() not in keep:
            os.remove(os.path.join(PAYLOAD, rel))
            counts['removed'] += 1
    remove_empty(PAYLOAD)
    with open(RECORD, 'w', encoding='utf-8', newline='\r\n') as handle:
        handle.write(''.join(rel + '\n' for rel in wanted))
    print('%d files from %s (%d copied, %d already in place, %d no longer wanted removed); %s written'
          % (len(wanted), os.path.relpath(SOURCE, GAME), counts['copied'], counts['same'], counts['removed'],
             os.path.relpath(RECORD, GAME)))


if __name__ == '__main__':
    main()
