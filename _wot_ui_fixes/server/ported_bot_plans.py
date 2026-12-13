import json
import os
import sys

TAG = '[Ported Tanks] '
REGISTRY_PARTS = ('scripts', 'client', 'gui', 'mods', 'ported_vehicles')
TIERS = ('rookie', 'regular', 'veteran', 'elite')
CLASSES = ('lightTank', 'mediumTank', 'heavyTank', 'SPG', 'AT-SPG')
ROW_KEYS = ('crew', 'devices', 'directive', 'modules', 'style')
MODULE_SLOTS = ('chassis', 'engine', 'fuel_tank', 'gun', 'radio', 'turret')
SERVER_MODULE = 'lan_battle_server'
SERVER_CLASS = 'BattleState'
RESPOND_CHECK = '_team_command_bot_can_respond'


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


def merge(plans, classes, start=None):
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
