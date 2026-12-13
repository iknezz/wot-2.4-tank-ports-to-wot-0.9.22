import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bwxml
from bwxml import Node

PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
VEHICLES = os.path.join(PAYLOAD, 'scripts', 'item_defs', 'vehicles')
INSTALLED = os.path.join(GAME, 'res_mods', VERSION, 'scripts', 'item_defs', 'vehicles')
MODS_DIR = os.path.join(PAYLOAD, 'scripts', 'client', 'gui', 'mods')
DATA_DIR = os.path.join(MODS_DIR, 'ported_guns')
UI_FIXES = os.path.join(PORTS, 'ui_fixes')
MODULES = ('mod_offline_lan_0922_autoreload.py', 'mod_offline_lan_0922_dualgun.py')
PYTHON27 = r'C:\Python27\python.exe'
PY27_MAGIC = b'\x03\xf3\x0d\x0a'
FIXED_MTIME = 1577836800
SUM_TOLERANCE = 0.011
SKIP = ('list.xml', 'customization.xml')
BUNDLE = os.path.basename(PORTS).lstrip('_')
SOURCE_KINDS = (('2.4', 'src24'), ('lesta', 'src_lesta'))
_cache = {}


def load(path):
    if path in _cache:
        return _cache[path]
    node = None
    if os.path.exists(path):
        data = open(path, 'rb').read()
        if data[:4] == b'\x45\x4e\xa1\x62':
            node = bwxml.load(path)
        else:
            def conv(element):
                result = Node(element.tag, (element.text or '').strip())
                for child in element:
                    result.children.append(conv(child))
                return result
            node = conv(ET.fromstring(data))
    _cache[path] = node
    return node


def text(node, name):
    child = node.get(name) if node is not None else None
    return (child.text or '').strip() if child is not None else None


def sub(local, shared, name, key):
    for node in (local, shared):
        child = node.get(name) if node is not None else None
        value = text(child, key) if child is not None else None
        if value:
            return value
    return None


def section(local, shared, name):
    child = local.get(name)
    if child is None and shared is not None:
        child = shared.get(name)
    return child


def source_roots(folder_name):
    own = glob.glob(os.path.join(PORTS, 'build', '**', folder_name, 'scripts', 'item_defs', 'vehicles'), recursive=True)
    other = glob.glob(os.path.join(GAME, '_*', 'build', '**', folder_name, 'scripts', 'item_defs', 'vehicles'), recursive=True)
    roots = []
    for root in own + sorted(other, key=lambda path: -len(glob.glob(os.path.join(path, '*', '*.xml')))):
        root = os.path.normpath(root)
        if root not in roots:
            roots.append(root)
    return roots


def shared_guns(root, nation):
    document = load(os.path.join(root, nation, 'components', 'guns.xml'))
    return document.get('shared') if document is not None else None


def turrets_of(vehicle):
    turrets = vehicle.get('turrets0')
    return dict((turret.name, turret) for turret in (turrets.children if turrets is not None else []))


def vector(value):
    parts = [float(part) for part in (value or '').split()]
    return parts if len(parts) == 3 else None


def guns_of(vehicle, shared):
    result = {}
    turrets = vehicle.get('turrets0')
    if turrets is None:
        return result
    for turret in turrets.children:
        guns = turret.get('guns')
        if guns is None:
            continue
        for gun in guns.children:
            result[(turret.name, gun.name)] = (gun, shared.get(gun.name) if shared is not None else None)
    return result


def source_autoreload(roots, nation, tank):
    for root in roots:
        path = os.path.join(root, nation, tank + '.xml')
        if not os.path.exists(path):
            continue
        found = {}
        shared = shared_guns(root, nation)
        for key, (gun, gun_shared) in guns_of(load(path), shared).items():
            autoreload = section(gun, gun_shared, 'autoreload')
            if autoreload is None:
                continue
            entry = {'times': [float(value) for value in text(autoreload, 'reloadTime').split()],
                     'clip': int(sub(gun, gun_shared, 'clip', 'count') or 1),
                     'rate': float(sub(gun, gun_shared, 'clip', 'rate') or 0)}
            boost = dict((name, text(autoreload, name)) for name in ('boostStartTime', 'boostResidueTime', 'boostFraction'))
            if all(boost.values()):
                entry['boost'] = {'start': float(boost['boostStartTime']), 'residue': float(boost['boostResidueTime']),
                                  'fraction': float(boost['boostFraction'])}
            if text(autoreload, 'revertFraction'):
                entry['revert'] = float(text(autoreload, 'revertFraction'))
            found[key] = entry
        return found
    return {}


def source_dualgun(roots, nation, tank):
    for root in roots:
        path = os.path.join(root, nation, tank + '.xml')
        if not os.path.exists(path):
            continue
        found = {}
        vehicle = load(path)
        shared = shared_guns(root, nation)
        turrets = turrets_of(vehicle)
        for key, (gun, gun_shared) in guns_of(vehicle, shared).items():
            dual = section(gun, gun_shared, 'dualGun')
            if dual is None:
                continue
            times = [float(value) for value in (text(dual, 'reloadTimes') or '').split()]
            multi = turrets[key[0]].get('multiGun')
            positions = [vector(text(barrel, 'position')) for barrel in (multi.children if multi is not None else [])]
            entry = {'times': times, 'rate': float(text(dual, 'rateTime') or 0),
                     'charge': float(text(dual, 'chargeTime') or 2),
                     'lock': float(text(dual, 'reloadLockTime') or 0),
                     'threshold': float(text(dual, 'chargeThreshold') or 0.5),
                     'after': float(text(dual, 'afterShotDelay') or 0),
                     'positions': positions if len(positions) == 2 and all(positions) else None,
                     'clip': int(sub(gun, gun_shared, 'clip', 'count') or 1)}
            found[key] = entry
        return found
    return {}


def installed_gun(gun, shared):
    reload_time = text(gun, 'reloadTime') or (text(shared, 'reloadTime') if shared is not None else None)
    return (int(sub(gun, shared, 'clip', 'count') or 1), float(sub(gun, shared, 'clip', 'rate') or 0),
            float(reload_time) if reload_time else None)


def dualgun_entry(entry, installed_turret, kind):
    centre = vector(text(installed_turret, 'gunPosition')) or [0.0, 0.0, 0.0]
    offsets = [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]
    if entry['positions']:
        offsets = [[round(position[0] - centre[0], 6), round(position[1] - centre[1], 6), round(position[2] - centre[2], 6)] for position in entry['positions']]
        if offsets[0][0] > offsets[1][0]:
            offsets.reverse()
    result = dict((name, entry[name]) for name in ('times', 'rate', 'charge', 'lock', 'threshold', 'after'))
    result['offsets'] = offsets
    result['source'] = kind
    return result


def collect_dualgun(roots, preferred, nation, tank, vehicle, installed, notes, magazines):
    sources = dict((kind, source_dualgun(roots[kind], nation, tank)) for kind, unused in SOURCE_KINDS)
    turrets = turrets_of(vehicle)
    found = {}
    for key in sorted(set(key for guns in sources.values() for key in guns)):
        if key not in installed:
            notes.append('%s %s/%s: dual gun only in a source gun the port does not have' % (tank, key[0], key[1]))
            continue
        count, rate, reload_time = installed_gun(*installed[key])
        matches = [kind for kind, guns in sorted(sources.items()) if key in guns and len(guns[key]['times']) == 2 and
                   guns[key]['clip'] == 1 and count == 1 and reload_time is not None and
                   abs(guns[key]['times'][0] - reload_time) < SUM_TOLERANCE]
        fed = [kind for kind, guns in sorted(sources.items()) if key in guns and len(guns[key]['times']) == 2 and
               guns[key]['clip'] > 1 and count == guns[key]['clip'] and reload_time is not None and
               key in magazines.get(kind, {}) and magazines[kind][key]['clip'] == count and
               abs(sum(magazines[kind][key]['times']) - reload_time) < SUM_TOLERANCE]
        if not matches and not fed:
            notes.append('%s %s/%s: installed clip %d, reload %s matches no source dual gun (%s); left as it is' % (
                tank, key[0], key[1], count, reload_time,
                ', '.join('%s clip %d %s' % (kind, guns[key]['clip'], guns[key]['times']) for kind, guns in sorted(sources.items()) if key in guns)))
            continue
        if matches:
            kind = preferred if preferred in matches else matches[0]
            entry = dualgun_entry(sources[kind][key], turrets.get(key[0]), kind)
            entry['reload'] = round(reload_time, 4)
        else:
            kind = preferred if preferred in fed else fed[0]
            entry = dualgun_entry(sources[kind][key], turrets.get(key[0]), kind)
            magazine = magazines[kind][key]
            entry['reload'] = round(sum(magazine['times']), 4)
            entry['magazine'] = dict((name, magazine[name]) for name in ('clip', 'times', 'revert') if name in magazine)
            if magazine.get('boost'):
                notes.append('%s %s/%s: the magazine boost is not used with two barrels' % (tank, key[0], key[1]))
        found['%s/%s' % key] = entry
    return found


def collect():
    roots = dict((kind, source_roots(folder)) for kind, folder in SOURCE_KINDS)
    preferred = 'lesta' if 'lesta' in BUNDLE else '2.4'
    table = {}
    dual = {}
    notes = []
    for path in sorted(glob.glob(os.path.join(VEHICLES, '*', '*.xml'))):
        nation = os.path.basename(os.path.dirname(path))
        tank = os.path.basename(path)[:-4]
        if os.path.basename(path) in SKIP:
            continue
        shared = shared_guns(VEHICLES, nation)
        if shared is None:
            shared = shared_guns(INSTALLED, nation)
        vehicle = load(path)
        installed = guns_of(vehicle, shared)
        sources = dict((kind, source_autoreload(roots[kind], nation, tank)) for kind, unused in SOURCE_KINDS)
        guns = collect_dualgun(roots, preferred, nation, tank, vehicle, installed, notes, sources)
        if guns:
            dual[tank] = guns
        fed = set(tuple(name.split('/', 1)) for name, entry in guns.items() if 'magazine' in entry)
        for key in sorted(set(key for found in sources.values() for key in found)):
            if key in fed:
                continue
            if key not in installed:
                notes.append('%s %s/%s: auto-reloader only in a source gun the port does not have' % (tank, key[0], key[1]))
                continue
            count, rate, reload_time = installed_gun(*installed[key])
            matches = [kind for kind, found in sorted(sources.items()) if key in found and found[key]['clip'] == count and
                       reload_time is not None and abs(sum(found[key]['times']) - reload_time) < SUM_TOLERANCE]
            if not matches:
                notes.append('%s %s/%s: installed clip %d, reload %s matches no source auto-reloader (%s); left a clip gun' % (
                    tank, key[0], key[1], count, reload_time,
                    ', '.join('%s %s' % (kind, found[key]['times']) for kind, found in sorted(sources.items()) if key in found)))
                continue
            kind = preferred if preferred in matches else matches[0]
            entry = dict(sources[kind][key])
            entry['reload'] = round(sum(entry['times']), 4)
            entry['source'] = kind
            table.setdefault(tank, {})['%s/%s' % key] = entry
    return table, dual, notes


def compile_mod(name):
    source_path = os.path.join(UI_FIXES, name)
    target = os.path.join(MODS_DIR, name + 'c')
    os.makedirs(MODS_DIR, exist_ok=True)
    code = ('import py_compile,sys;'
            'py_compile.compile(sys.argv[1], cfile=sys.argv[2], dfile=sys.argv[3], doraise=True)')
    folder = tempfile.mkdtemp()
    source = os.path.join(folder, name)
    try:
        shutil.copyfile(source_path, source)
        os.utime(source, (FIXED_MTIME, FIXED_MTIME))
        subprocess.check_call([PYTHON27, '-B', '-c', code, source, target, name])
    finally:
        shutil.rmtree(folder)
    with open(target, 'rb') as handle:
        if handle.read(4) != PY27_MAGIC:
            raise SystemExit('%s was not compiled by Python 2.7' % name)


def write_listing():
    rows = []
    for root, dirs, files in os.walk(PAYLOAD):
        for name in files:
            rows.append(os.path.relpath(os.path.join(root, name), PAYLOAD).replace(os.sep, '/'))
    rows.sort(key=lambda row: row.lower())
    with open(os.path.join(PORTS, 'installed_files.txt'), 'w', encoding='utf-8', newline='\r\n') as handle:
        handle.write('\n'.join(rows) + '\n')
    return len(rows)


def main(argv):
    autoreload, dual, notes = collect()
    target = os.path.join(DATA_DIR, BUNDLE + '.json')
    for note in notes:
        print('  note: ' + note)
    if autoreload or dual:
        os.makedirs(DATA_DIR, exist_ok=True)
        document = {'bundle': BUNDLE, 'autoreload': autoreload, 'dualgun': dual}
        with open(target, 'w', encoding='utf-8', newline='\n') as handle:
            json.dump(document, handle, indent=1, sort_keys=True)
            handle.write('\n')
        for name in MODULES:
            compile_mod(name)
    elif os.path.exists(target):
        os.remove(target)
    for tank, guns in sorted(autoreload.items()):
        for key, entry in sorted(guns.items()):
            print('  auto-reloader %s %s: %s %s%s' % (tank, key, entry['source'], entry['times'], ' boost' if 'boost' in entry else ''))
    for tank, guns in sorted(dual.items()):
        for key, entry in sorted(guns.items()):
            print('  dual gun %s %s: %s %s switch %s charge %s lock %s offsets %s%s' % (
                tank, key, entry['source'], entry['times'], entry['rate'], entry['charge'], entry['lock'], entry['offsets'],
                (' magazine %d %s' % (entry['magazine']['clip'], entry['magazine']['times'])) if 'magazine' in entry else ''))
    count = write_listing()
    print('%s: %d auto-reloader guns on %d tanks, %d dual guns on %d tanks, %d payload files' % (
        BUNDLE, sum(len(guns) for guns in autoreload.values()), len(autoreload),
        sum(len(guns) for guns in dual.values()), len(dual), count))


if __name__ == '__main__':
    main(sys.argv)
