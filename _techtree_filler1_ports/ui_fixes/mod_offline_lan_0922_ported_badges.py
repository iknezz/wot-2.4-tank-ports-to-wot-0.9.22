import sys

TAG = '[Ported badges] '
MARK = '_ported_badges_hook'
MASTERY_MODULE = 'gui.mods.offline_lan_0922.battle_mastery'
TOP_TIER = 10
TIER_SCALE = {11: 1.10, 12: 1.18}
_state = {'installed': False, 'reported': set()}


def log(text):
    try:
        sys.stdout.write(TAG + text + '\n')
    except Exception:
        pass


def log_once(key, text):
    if key not in _state['reported']:
        _state['reported'].add(key)
        log(text)


def _hooked(function):
    return getattr(function, MARK, False)


def _mark(function):
    setattr(function, MARK, True)
    return function


def whole(value):
    if isinstance(value, bool) or value is None:
        return 0
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


def defined_profile(vehicle_cd):
    try:
        from items import vehicles
        vehicle_type = vehicles.getVehicleType(vehicle_cd)
        return int(vehicle_type.level), tuple(vehicle_type.tags)
    except Exception as error:
        log_once(('type', vehicle_cd), 'vehicle %d has no definition, no badges: %s' % (vehicle_cd, error))
        return None


def scaled(row, factor):
    return tuple(int(round(value * factor)) for value in row)


def extend_catalog(catalog):
    added = 0
    for table in (catalog.MARKS_DAMAGE_FALLBACK, catalog.MASTERY_XP_FALLBACK):
        for (tier, vehicle_class), row in list(table.items()):
            if tier != TOP_TIER:
                continue
            for higher, factor in sorted(TIER_SCALE.items()):
                if (higher, vehicle_class) not in table:
                    table[(higher, vehicle_class)] = scaled(row, factor)
                    added += 1
    return added


def hook_mastery(module):
    original = module.__dict__['vehicle_profile']
    if _hooked(original):
        return 'already set'
    catalog = module.mastery_catalog
    added = extend_catalog(catalog)

    def vehicle_profile(vehicle_type_cd, tier=None, tags=None):
        if tier is None or tags is None:
            key = whole(vehicle_type_cd)
            if key and key not in catalog.VEHICLE_PROFILE:
                found = defined_profile(key)
                if found is not None:
                    if tier is None:
                        tier = found[0]
                    if tags is None:
                        tags = found[1]
        return original(vehicle_type_cd, tier=tier, tags=tags)
    module.vehicle_profile = _mark(vehicle_profile)
    return 'ported tanks read their tier and class from their definitions; %d tier %s rows from tier %d' % (
        added, '/'.join(str(tier) for tier in sorted(TIER_SCALE)), TOP_TIER)


class MasteryWatch(object):
    def __init__(self, callback):
        self.callback = callback
        self.busy = False

    def find_module(self, fullname, path=None):
        if fullname == MASTERY_MODULE and not self.busy:
            return self
        return None

    def load_module(self, fullname):
        import importlib
        self.busy = True
        try:
            module = importlib.import_module(fullname)
        finally:
            self.busy = False
        if self in sys.meta_path:
            sys.meta_path.remove(self)
        try:
            log(self.callback(module))
        except Exception as error:
            log('not active: %s' % error)
        return module


def watch_mastery():
    module = sys.modules.get(MASTERY_MODULE)
    if module is not None:
        log(hook_mastery(module))
        return 'hooked'
    if not any(isinstance(finder, MasteryWatch) for finder in sys.meta_path):
        sys.meta_path.insert(0, MasteryWatch(hook_mastery))
    return 'waiting for the badge module'


def install():
    if _state['installed']:
        return
    _state['installed'] = True
    log('badges %s' % watch_mastery())


def init():
    try:
        install()
    except Exception as error:
        log('not active: %s' % error)


def fini():
    pass
