import json
import os
import re
import sys

TAG = '[Ported Tanks] '
REGISTRY_PARTS = ('scripts', 'client', 'gui', 'mods', 'ported_vehicles')
LIST_PARTS = ('scripts', 'item_defs', 'vehicles')
LIST_FILE = 'list.xml'
VEHICLE_BLOCK = re.compile(r'<([A-Za-z0-9_\-]+)>\s*<id>\s*\d+\s*</id>(.*?)</\1>', re.S)
LEVEL = re.compile(r'<level>\s*(\d+)\s*</level>')
SERVER_TOP_TIER = 10
TIERS = ('rookie', 'regular', 'veteran', 'elite')
CLASSES = ('lightTank', 'mediumTank', 'heavyTank', 'SPG', 'AT-SPG')
ROW_KEYS = ('crew', 'devices', 'directive', 'modules', 'style')
MODULE_SLOTS = ('chassis', 'engine', 'fuel_tank', 'gun', 'radio', 'turret')
SERVER_MODULE = 'lan_battle_server'
SERVER_CLASS = 'BattleState'
RESPOND_CHECK = '_team_command_bot_can_respond'
EXTENSION_PREFIX = 'ported_ext_'
EXTENSIONS = {}
ROOT_VARIABLE = 'WOT_0922_VEHICLE_OVERLAY_ROOT'
LAUNCHER_SETTINGS = ('WoTOfflineBattles', 'launcher.json')
GAME_EXE = 'WorldOfTanks.exe'


def log(text):
    try:
        print(TAG + text)
    except Exception:
        pass


def is_game(folder):
    return bool(folder) and os.path.isfile(os.path.join(folder, GAME_EXE))


def launcher_root():
    base = os.environ.get('LOCALAPPDATA')
    if not base:
        return None
    try:
        with open(os.path.join(base, *LAUNCHER_SETTINGS), 'r', encoding='utf-8-sig') as handle:
            folder = json.load(handle).get('game_root')
    except Exception:
        return None
    return os.path.abspath(folder) if isinstance(folder, str) and is_game(folder) else None


def game_root(start):
    forced = str(os.environ.get(ROOT_VARIABLE) or '').strip()
    if is_game(forced):
        return os.path.abspath(forced)
    folder = os.path.abspath(start)
    while True:
        if is_game(folder):
            return folder
        parent = os.path.dirname(folder)
        if parent == folder:
            return launcher_root()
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


def artillery_bot(server, bot, classes):
    name = None
    try:
        name = server._actor_vehicle_name('bot', bot.get('id'))
    except Exception:
        pass
    if not name and isinstance(bot, dict):
        name = bot.get('vehicle')
    if not name:
        return False
    if classes.get(name) == 'SPG':
        return True
    try:
        return bool(server._vehicle_is_spg(name))
    except Exception:
        return False


def keep_artillery_off_radio(classes):
    module = sys.modules.get(SERVER_MODULE)
    battle = getattr(module, SERVER_CLASS, None)
    check = battle.__dict__.get(RESPOND_CHECK) if battle is not None else None
    if check is None:
        log('command wheel: %s.%s not found, artillery bots may still answer' % (SERVER_CLASS, RESPOND_CHECK))
        return False
    if getattr(check, 'ported_no_artillery', False):
        return True
    static = isinstance(check, staticmethod)
    stock = check.__func__ if static else check

    def can_respond(self, bot, current_order, command):
        if artillery_bot(self, bot, classes):
            return False
        if static:
            return stock(bot, current_order, command)
        return stock(self, bot, current_order, command)

    can_respond.ported_no_artillery = True
    setattr(battle, RESPOND_CHECK, can_respond)
    log('command wheel: artillery bots no longer answer orders')
    return True


def extensions(start=None):
    folder = start or os.path.dirname(os.path.abspath(__file__))
    try:
        import importlib.util
        names = sorted(os.listdir(folder))
    except (ImportError, OSError):
        return 0
    for file_name in names:
        if not (file_name.startswith(EXTENSION_PREFIX) and file_name.endswith('.py')):
            continue
        name = file_name[:-3]
        if name in EXTENSIONS:
            continue
        EXTENSIONS[name] = None
        try:
            spec = importlib.util.spec_from_file_location(name, os.path.join(folder, file_name))
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            EXTENSIONS[name] = module
            module.install()
            log('server extension %s loaded' % name)
        except Exception as error:
            log('server extension %s not loaded: %s' % (name, error))
    return len(EXTENSIONS)


def registries(folder):
    for file_name in sorted(os.listdir(folder)):
        if not file_name.lower().endswith('.json'):
            continue
        try:
            with open(os.path.join(folder, file_name), 'r', encoding='utf-8') as handle:
                registry = json.load(handle)
        except Exception as error:
            log('%s skipped: %s' % (file_name, error))
            continue
        if isinstance(registry, dict):
            yield file_name, registry


def listed_levels(folder):
    levels = {}
    version = folder
    for part in REGISTRY_PARTS:
        version = os.path.dirname(version)
    base = os.path.join(version, *LIST_PARTS)
    if not os.path.isdir(base):
        return levels
    for nation in sorted(os.listdir(base)):
        path = os.path.join(base, nation, LIST_FILE)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as handle:
                text = handle.read()
        except Exception as error:
            log('%s/%s skipped: %s' % (nation, LIST_FILE, error))
            continue
        for block in VEHICLE_BLOCK.finditer(text):
            level = LEVEL.search(block.group(2))
            if level:
                levels['%s:%s' % (nation, block.group(1))] = int(level.group(1))
    return levels


def tiers(table, start=None):
    extensions()
    root = game_root(start or os.path.dirname(os.path.abspath(__file__)))
    folder = registry_folder(root) if root else None
    if folder is None:
        log('no ported_vehicles folder found; only stock tanks can join a battle')
        return 0
    levels = listed_levels(folder)
    names = set()
    for file_name, registry in registries(folder):
        names.update(str(name) for name in (registry.get('vehicles') or {}))
    added = []
    missing = []
    for name in sorted(names):
        if name in table:
            continue
        if name not in levels:
            missing.append(name)
            continue
        table[name] = max(1, min(SERVER_TOP_TIER, levels[name]))
        added.append(name)
    log('battle tiers added for %d ported tank(s)%s' % (
        len(added), ('; no tier found for ' + ', '.join(missing)) if missing else ''))
    return len(added)


def merge(plans, classes, start=None):
    extensions()
    try:
        keep_artillery_off_radio(classes)
    except Exception as error:
        log('command wheel: artillery filter not installed: %s' % error)
    root = game_root(start or os.path.dirname(os.path.abspath(__file__)))
    folder = registry_folder(root) if root else None
    if folder is None:
        log('no ported_vehicles folder found; bots drive stock tanks only')
        return 0
    added = []
    for file_name, registry in registries(folder):
        bots = registry.get('bots')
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
