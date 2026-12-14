import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
MODS_DIR = os.path.join(PAYLOAD, 'scripts', 'client', 'gui', 'mods')
ADDON_DIR = os.path.join(PORTS, 'addon')
RECORD = os.path.join(PORTS, 'installed_files.txt')
PY27_MAGIC = b'\x03\xf3\x0d\x0a'
FIXED_MTIME = 1577836800


def mod_sources():
    return [os.path.join(ADDON_DIR, name) for name in sorted(os.listdir(ADDON_DIR)) if name.endswith('.py')]


def compile_mod(python27, source_path):
    name = os.path.basename(source_path)
    target = os.path.join(MODS_DIR, name + 'c')
    os.makedirs(MODS_DIR, exist_ok=True)
    code = ('import py_compile,sys;'
            'py_compile.compile(sys.argv[1], cfile=sys.argv[2], dfile=sys.argv[3], doraise=True)')
    folder = tempfile.mkdtemp()
    source = os.path.join(folder, name)
    try:
        shutil.copyfile(source_path, source)
        os.utime(source, (FIXED_MTIME, FIXED_MTIME))
        subprocess.check_call([python27, '-B', '-c', code, source, target, name])
    finally:
        shutil.rmtree(folder)
    with open(target, 'rb') as handle:
        if handle.read(4) != PY27_MAGIC:
            raise SystemExit('%s was not compiled by Python 2.7' % name)
    return target


def listing():
    rows = []
    for root, dirs, files in os.walk(PAYLOAD):
        for name in files:
            rows.append(os.path.relpath(os.path.join(root, name), PAYLOAD).replace(os.sep, '/'))
    return sorted(rows, key=lambda row: row.lower())


def main(argv):
    python27 = argv[1] if len(argv) > 1 else r'C:\Python27\python.exe'
    wanted = set()
    for source in mod_sources():
        wanted.add(os.path.basename(compile_mod(python27, source)).lower())
    for name in os.listdir(MODS_DIR):
        if name.lower() not in wanted:
            os.remove(os.path.join(MODS_DIR, name))
    rows = listing()
    with open(RECORD, 'w', encoding='utf-8', newline='\r\n') as handle:
        handle.write(''.join(row + '\n' for row in rows))
    size = sum(os.path.getsize(os.path.join(PAYLOAD, *row.split('/'))) for row in rows)
    print('%d add-on module(s) compiled with Python 2.7; %d payload files, %.1f MB; %s written'
          % (len(wanted), len(rows), size / 1048576.0, os.path.basename(RECORD)))


if __name__ == '__main__':
    main(sys.argv)
