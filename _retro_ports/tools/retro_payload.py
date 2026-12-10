import glob
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
BUILD = os.path.join(PORTS, 'build')
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
TANKS = os.path.join(PORTS, 'tanks')
DEFS = os.path.join(HERE, 'defs')
BUILT_DEFS = os.path.join(BUILD, 'defs')
MODELS = os.path.join(BUILD, 'models')
LISTING = os.path.join(BUILD, 'models_retro.json')
REGISTRY = 'scripts/client/gui/mods/ported_vehicles/%s.json'
TEXT = {'germany': 'germany_vehicles', 'uk': 'gb_vehicles', 'france': 'france_vehicles', 'usa': 'usa_vehicles', 'ussr': 'ussr_vehicles', 'china': 'china_vehicles', 'japan': 'japan_vehicles'}
OWN_FOLDERS = ('scripts/item_defs', 'text/lc_messages', 'vehicles', 'gui/maps/icons/vehicle')


def files_under(root):
    for folder, dirs, files in os.walk(root):
        for name in files:
            yield os.path.relpath(os.path.join(folder, name), root).replace(os.sep, '/')


def copy(source_root, rel):
    target = os.path.join(PAYLOAD, *rel.split('/'))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.copyfile(os.path.join(source_root, *rel.split('/')), target)


def clear():
    for rel in list(files_under(PAYLOAD)) if os.path.isdir(PAYLOAD) else []:
        if rel.startswith(OWN_FOLDERS):
            os.remove(os.path.join(PAYLOAD, *rel.split('/')))
    for folder, dirs, files in os.walk(PAYLOAD, topdown=False):
        if folder != PAYLOAD and not os.listdir(folder):
            os.rmdir(folder)


def main(argv):
    with open(LISTING, encoding='utf-8') as handle:
        models = json.load(handle)
    clear()
    defs = sorted(files_under(BUILT_DEFS))
    for rel in defs:
        copy(BUILT_DEFS, rel)
    os.makedirs(TANKS, exist_ok=True)
    total = len(defs)
    for config in sorted(glob.glob(os.path.join(DEFS, '*.json'))):
        cfg = json.load(open(config, encoding='utf-8'))
        name = cfg['vehicle']
        own = models[name]
        for rel in own:
            copy(MODELS, rel)
        total += len(own)
        nation = next(rel.split('/')[3] for rel in defs if rel.endswith('/%s.xml' % name))
        unlock = cfg['unlock']['vehicle']
        shared = [rel for rel in defs if rel.startswith('scripts/item_defs/vehicles/%s/' % nation) and (
            '/components/' in rel or rel.endswith(('/list.xml', '/%s.xml' % name, '/%s.xml' % unlock)))]
        shared += ['text/lc_messages/%s.mo' % TEXT[nation], REGISTRY % name]
        rows = sorted(set(shared + own), key=str.lower)
        with open(os.path.join(TANKS, name + '.txt'), 'w', encoding='utf-8', newline='\r\n') as handle:
            handle.write('\n'.join(rows) + '\n')
        print('%s: %d files of its own, %d shared nation files, unlocked from %s' % (name, len(own), len(shared), unlock))
    print('%d payload files copied' % total)


if __name__ == '__main__':
    main(sys.argv)
