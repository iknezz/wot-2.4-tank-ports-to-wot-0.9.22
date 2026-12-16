import os
import shutil
import subprocess
import sys
import tempfile

PACK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PACK, 'payload', 'res_mods', VERSION)
MODS = os.path.join(PAYLOAD, 'scripts', 'client', 'gui', 'mods')
ADDON = os.path.join(PACK, 'addon')
RECORD = os.path.join(PACK, 'installed_files.txt')
PYTHON27 = r'C:\Python27\python.exe'
PY27_MAGIC = b'\x03\xf3\r\n'
FIXED_MTIME = 1577836800
NAMES = ('mod_offline_lan_0922_engine_updates', 'mod_offline_lan_0922_reward_slots', 'mod_offline_lan_0922_clip_ammo_window',
         'mod_offline_lan_0922_mission_prize', 'mod_offline_lan_0922_player_name')
SHARED = ('mod_offline_lan_0922_reward_slots',)
PREFIX = 'scripts/client/gui/mods/'
CONFIG = 'engine_updates.json'
COMPILE = 'import py_compile,sys;py_compile.compile(sys.argv[1], cfile=sys.argv[2], dfile=sys.argv[3], doraise=True)'


def compile_mod(python27, source, target):
    folder = tempfile.mkdtemp()
    try:
        name = os.path.basename(source)
        shown = name if name[:-3] in SHARED else PREFIX + name
        copy = os.path.join(folder, name)
        shutil.copyfile(source, copy)
        os.utime(copy, (FIXED_MTIME, FIXED_MTIME))
        built = os.path.join(folder, 'built.pyc')
        subprocess.check_call([python27, '-B', '-c', COMPILE, copy, built,
                               shown])
        with open(built, 'rb') as handle:
            data = handle.read()
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if data[:4] != PY27_MAGIC:
        raise SystemExit('%s is not Python 2.7 bytecode' % target)
    if os.path.isfile(target):
        with open(target, 'rb') as handle:
            if handle.read() == data:
                return False
    with open(target, 'wb') as handle:
        handle.write(data)
    return True


def files_under(root):
    found = []
    for folder, _, names in os.walk(root):
        for name in names:
            found.append(os.path.relpath(os.path.join(folder, name), root).replace(os.sep, '/'))
    return sorted(found, key=str.lower)


def main():
    python27 = sys.argv[1] if len(sys.argv) > 1 else PYTHON27
    if not os.path.isfile(python27):
        sys.exit('there is no %s; pass the path of a Python 2.7' % python27)
    os.makedirs(MODS, exist_ok=True)
    written = 0
    for name in NAMES:
        written += compile_mod(python27, os.path.join(ADDON, name + '.py'), os.path.join(MODS, name + '.pyc'))
    source = os.path.join(ADDON, CONFIG)
    target = os.path.join(MODS, CONFIG)
    with open(source, 'rb') as handle:
        config = handle.read()
    if not os.path.isfile(target) or open(target, 'rb').read() != config:
        with open(target, 'wb') as handle:
            handle.write(config)
        written += 1
    keep = set(name + '.pyc' for name in NAMES) | {CONFIG}
    for name in os.listdir(MODS):
        if name not in keep:
            os.remove(os.path.join(MODS, name))
    wanted = files_under(PAYLOAD)
    with open(RECORD, 'w', encoding='utf-8', newline='\r\n') as handle:
        handle.write(''.join(rel + '\n' for rel in wanted))
    print('%d files in the payload (%d written, the others already in place); installed_files.txt written'
          % (len(wanted), written))
    for rel in wanted:
        print('  %s  %d bytes' % (rel, os.path.getsize(os.path.join(PAYLOAD, rel))))


if __name__ == '__main__':
    main()
