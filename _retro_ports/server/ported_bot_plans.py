import json
import os

TAG = '[Ported Tanks] '
REGISTRY_PARTS = ('scripts', 'client', 'gui', 'mods', 'ported_vehicles')
TIERS = ('rookie', 'regular', 'veteran', 'elite')
CLASSES = ('lightTank', 'mediumTank', 'heavyTank', 'SPG', 'AT-SPG')
ROW_KEYS = ('crew', 'devices', 'directive', 'modules', 'style')
MODULE_SLOTS = ('chassis', 'engine', 'fuel_tank', 'gun', 'radio', 'turret')


def log(text):
    try:
        print(TAG + text)
    except Exception:
        pass


def game_root(start):
    folder = os.path.abspath(start)
    while True:
        if os.path.isfile(os.path.join(folder, 'WorldOfTanks.exe')):
            return folder
        parent = os.path.dirname(folder)
        if parent == folder:
            return None
        folder = parent


def registry_folder(root):
    base = os.path.join(root, 'res_mods')
    if not os.path.isdir(base):
        return None
    for version in sorted(os.listdir(base), reverse=True):
        folder = os.path.join(base, version, *REGISTRY_PARTS)
        if os.path.isdir(folder):
            return folder
    return None


def valid_entry(entry):
    if not isinstance(entry, dict) or entry.get('class') not in CLASSES:
        return False
    rows = entry.get('plans')
    if not isinstance(rows, dict) or set(rows) != set(TIERS):
        return False
    for row in rows.values():
        if not isinstance(row, dict) or set(row) != set(ROW_KEYS):
            return False
        if not isinstance(row['modules'], dict) or set(row['modules']) != set(MODULE_SLOTS):
            return False
        if not isinstance(row['devices'], list) or row['crew'] not in (50, 75, 100):
            return False
    return True


def merge(plans, classes, start=None):
    root = game_root(start or os.path.dirname(os.path.abspath(__file__)))
    folder = registry_folder(root) if root else None
    if folder is None:
        log('no ported_vehicles folder found; bots drive stock tanks only')
        return 0
    added = []
    for file_name in sorted(os.listdir(folder)):
        if not file_name.lower().endswith('.json'):
            continue
        try:
            with open(os.path.join(folder, file_name), 'r', encoding='utf-8') as handle:
                registry = json.load(handle)
        except Exception as error:
            log('%s skipped: %s' % (file_name, error))
            continue
        bots = registry.get('bots') if isinstance(registry, dict) else None
        for name in sorted(bots or {}):
            if name in plans:
                continue
            if not valid_entry(bots[name]):
                log('%s: bot rows for %s are malformed and were skipped' % (file_name, name))
                continue
            plans[name] = bots[name]['plans']
            classes[name] = bots[name]['class']
            added.append(name)
    log('bot rows added for %d ported tank(s)%s' % (len(added), (': ' + ', '.join(added)) if added else ''))
    return len(added)
