import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_atlases
import retro_trees
import tier_xi
import ui_fix_files

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
MODS_DIR = os.path.join(PAYLOAD, 'scripts', 'client', 'gui', 'mods')
ADDON_SOURCE = os.path.join(PORTS, 'addon', 'mod_offline_lan_0922_ported_tanks.py')
UI_FIXES = os.path.join(PORTS, 'ui_fixes')
REGISTRY_DIR = os.path.join(MODS_DIR, 'ported_vehicles')
PY27_MAGIC = b'\x03\xf3\x0d\x0a'
FIXED_MTIME = 1577836800


def mod_sources():
    names = sorted(name for name in os.listdir(UI_FIXES) if name.startswith('mod_') and name.endswith('.py'))
    return [ADDON_SOURCE] + [os.path.join(UI_FIXES, name) for name in names]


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


def listing():
    rows = []
    for root, dirs, files in os.walk(PAYLOAD):
        for name in files:
            rows.append(os.path.relpath(os.path.join(root, name), PAYLOAD).replace(os.sep, '/'))
    return sorted(rows, key=lambda row: row.lower())


def main(argv):
    python27 = argv[1] if len(argv) > 1 else r'C:\Python27\python.exe'
    for source in mod_sources():
        compile_mod(python27, source)
    build_atlases.main([])
    tier_xi.main(['tier_xi.py', python27])
    retro_trees.main([])
    ui_fix_files.main([])
    rows = listing()
    with open(os.path.join(PORTS, 'installed_files.txt'), 'w', encoding='utf-8', newline='\r\n') as handle:
        handle.write('\n'.join(rows) + '\n')
    registries = sorted(os.listdir(REGISTRY_DIR)) if os.path.isdir(REGISTRY_DIR) else []
    print('%d payload files, %d registries: %s' % (len(rows), len(registries), ', '.join(registries)))


if __name__ == '__main__':
    main(sys.argv)
