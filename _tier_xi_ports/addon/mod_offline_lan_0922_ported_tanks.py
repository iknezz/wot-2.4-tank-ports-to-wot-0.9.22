import copy
import json
import os
import sys

TAG = '[Ported Tanks] '
REGISTRY_DIR = 'scripts/client/gui/mods/ported_vehicles'
APPEARANCE_KINDS = ((1, 'paints'), (2, 'camouflages'), (3, 'decals'), (5, 'modifications'))
MARK = '_ported_tanks_hook'
BOT_EXCLUDED_TAG = 'event_battles'
VEHICLE_CLASSES = ('lightTank', 'mediumTank', 'heavyTank', 'SPG', 'AT-SPG')
ROW_KEYS = ('crew', 'devices', 'directive', 'modules', 'style')
MODULE_SLOTS = ('chassis', 'engine', 'fuel_tank', 'gun', 'radio', 'turret')
SERVER_TABLE = ('_internal', 'servers', '0.9.22', 'src', 'res', 'scripts', 'client', 'gui', 'mods',
                'offline_lan_0922')
SERVER_HOOK = 'ported_bot_plans'
SERVER_FILES = ('bot_fitting_data.py', 'credit_coefficients.py')
SERVER_START = 'Starting the 0.9.22 LAN server from '
SESSION_LOGS = 50
RUNTIME_MODULE = 'gui.mods.offline_lan_0922.battle_runtime'
LAYOUT_ENTITIES = ('ammoBay', 'engine', 'fuelTank', 'radio', 'surveyingDevice', 'turretRotator')
LAYOUT_PARENTS = ('hull', 'turret')
LAYOUT_SOURCE = 'ported_template'
LAYOUT_SHAPES = {'engine': 'engine_compound_box', 'ammoBay': 'ammo_rack_boxes', 'fuelTank': 'capsule_longest',
                 'radio': 'box', 'turretRotator': 'elliptic_ring_capsules', 'surveyingDevice': 'ellipsoid'}
CREW_SHAPE = 'crew_capsule_head'
TIER_MODULE = 'gui.mods.offline_lan_0922.credit_coefficients'
TIER_TABLE = 'VEHICLE_TIERS'
MOVED_MODULES = (('gui.mods.offline_lan_0922.ai', 'planner', 'gui.mods.offline_lan_0922.bot_lineup'),)
STOCK_NATIONS = ('ussr', 'germany', 'usa', 'china', 'france', 'uk', 'japan', 'czech', 'sweden', 'poland')
TEMPLATE_NATION = 'poland'
LOCALE_MODULES = ('NATIONS', 'MENU', 'TOOLTIPS', 'DIALOGS', 'RES_ICONS')
FILTER_BITS = 32
PRICE_KEYS = ('vehicles', 'components', 'shells', 'artefacts', 'price_groups')
STYLE_GRANTS_FILE = 'ported_style_grants.json'
PORTED = set()
BOT_READY = set()
LAYOUTS = {}
LAYOUT_REPORTED = {}
_state = {'delivering': 0, 'registries': {}, 'installed': False, 'catalog_logged': None, 'server_hooked': None,
          'pool_logged': False, 'style_grants': {}, 'style_pending': {}}


def log(text):
    try:
        sys.stdout.write(TAG + text + '\n')
    except Exception:
        pass


def _resmgr_blobs():
    blobs = {}
    import ResMgr
    folder = ResMgr.openSection(REGISTRY_DIR)
    if folder is None:
        return blobs
    for name in list(folder.keys()):
        if not name.lower().endswith('.json'):
            continue
        section = ResMgr.openSection(REGISTRY_DIR + '/' + name)
        data = getattr(section, 'asBinary', None) if section is not None else None
        if data:
            blobs[name] = str(data)
    return blobs


def _disk_blobs():
    blobs = {}
    base = os.path.join(os.getcwd(), 'res_mods')
    if not os.path.isdir(base):
        return blobs
    for version in sorted(os.listdir(base), reverse=True):
        folder = os.path.join(base, version, *REGISTRY_DIR.split('/'))
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if name.lower().endswith('.json'):
                with open(os.path.join(folder, name), 'rb') as handle:
                    blobs[name] = handle.read()
        if blobs:
            break
    return blobs


def _parse(blobs, registries, errors):
    for name in sorted(blobs):
        if name in registries:
            continue
        try:
            registries[name] = json.loads(blobs[name])
            errors.pop(name, None)
        except Exception as error:
            errors[name] = error


def load_registries():
    registries = {}
    errors = {}
    try:
        _parse(_resmgr_blobs(), registries, errors)
    except Exception as error:
        log('registry folder could not be read through ResMgr: %s' % error)
    if not registries or errors:
        try:
            _parse(_disk_blobs(), registries, errors)
        except Exception as error:
            log('registry folder could not be read from disk: %s' % error)
    for name in sorted(errors):
        log('registry %s is not valid JSON: %s' % (name, errors[name]))
    return registries


def _price(value):
    price = [int(value[0]), int(value[1]), bool(value[2])]
    if len(value) > 3:
        price.append(int(value[3]))
    return tuple(price)


def merge_table(table, entries):
    added = 0
    for key, value in (entries or {}).items():
        key = str(key)
        if key in table:
            continue
        try:
            table[key] = _price(value)
        except Exception as error:
            log('price for %s ignored: %s' % (key, error))
            continue
        added += 1
    return added


def merge_group_prices(table, entries):
    added = []
    for key, source in sorted((entries or {}).items()):
        key = str(key)
        if key in table:
            continue
        price = table.get(str(source)) if isinstance(source, basestring) else None
        if price is None:
            try:
                price = _price(source)
            except Exception:
                log('price group %s ignored: %s has no price' % (key, source))
                continue
        table[key] = price
        added.append(key)
    return added


def merge_prices(catalogue, registries):
    totals = [0, 0, 0, 0, 0]
    for name in sorted(registries):
        registry = registries[name]
        if not any(registry.get(key) for key in PRICE_KEYS):
            continue
        counts = (merge_table(catalogue.VEHICLE_PRICES, registry.get('vehicles')),
                  merge_table(catalogue.COMPONENT_PRICES, registry.get('components')),
                  merge_table(catalogue.SHELL_PRICES, registry.get('shells')),
                  merge_table(catalogue.ARTEFACT_PRICES, registry.get('artefacts')),
                  len(merge_group_prices(catalogue.CUSTOMIZATION_GROUP_PRICES, registry.get('price_groups'))))
        for index, count in enumerate(counts):
            totals[index] += count
        if registry.get('price_groups'):
            log('%s: priced %d customization price group(s) %s' % (name, counts[4],
                                                                   ', '.join(sorted(registry['price_groups']))))
        elif 'nation' in registry and 'vehicle' not in registry:
            log('nation %s: priced %d consumable(s) %s' % (registry.get('nation'), counts[3],
                                                           ', '.join(sorted(registry.get('artefacts') or {}))))
        else:
            log('%s: priced %d vehicle(s), %d module(s), %d shell(s)' % (
                registry.get('vehicle', name), counts[0], counts[1], counts[2]))
    return totals


def career_save():
    from gui.mods.offline_lan_0922 import config as port_config
    return port_config.save_slot_mode() == port_config.SAVE_MODE_NEW_ACCOUNT


def _owned(bindings, compact_descr):
    try:
        return int(bindings.get(compact_descr, bindings.get(str(compact_descr), 0)) or 0)
    except (TypeError, ValueError):
        return 0


def _matches(item, vehicle_type):
    restriction = getattr(item, 'filter', None)
    return restriction is None or restriction.matchVehicleType(vehicle_type)


def grant_appearance(inventory, cache, vehicle_type, compact_descr, seeded, rental_battles):
    granted = 0
    styles = inventory.setdefault(4, {})
    for style_id, style in cache.styles.items():
        if not _matches(style, vehicle_type):
            continue
        bindings = styles.setdefault(int(style_id), {})
        if _owned(bindings, compact_descr) > 0:
            continue
        bindings[compact_descr] = max(1, int(rental_battles(style) or 0))
        granted += 1
    if not seeded:
        return granted
    for kind, collection_name in APPEARANCE_KINDS:
        stock = inventory.setdefault(kind, {})
        for identifier, item in getattr(cache, collection_name).items():
            if not item.isVehicleBound() or not _matches(item, vehicle_type):
                continue
            bindings = stock.setdefault(int(identifier), {})
            if _owned(bindings, compact_descr) >= 1000:
                continue
            bindings[compact_descr] = 1000
            granted += 1
    return granted


def grant_for_vehicle(snapshot, vehicles, compact_descr):
    if career_save():
        return False
    from gui.mods.offline_lan_0922.customization_rules import rental_battles
    compact_descr = int(compact_descr)
    vehicle_type = vehicles.getVehicleType(compact_descr)
    cache = vehicles.g_cache.customization20()
    inventory = copy.deepcopy(snapshot.get('customizationItems') or {})
    granted = grant_appearance(inventory, cache, vehicle_type, compact_descr,
                               bool(snapshot.get('appearanceStockSeed')), rental_battles)
    if not granted:
        return False
    snapshot['customizationItems'] = inventory
    log('granted %d style/appearance item(s) to %s' % (
        granted, getattr(vehicle_type, 'name', compact_descr)))
    return True


def _descr(value):
    return value[0] if isinstance(value, (tuple, list)) else value


def _outfit_ids(outfit):
    for name in ('paints', 'camouflages', 'decals'):
        for component in getattr(outfit, name, None) or ():
            yield name, int(component.id)
    for identifier in getattr(outfit, 'modifications', None) or ():
        yield 'modifications', int(identifier)


def _custom_outfit_key(record, parse):
    outfits = record.get('outfits')
    if not isinstance(outfits, dict) or not outfits:
        return None
    key = []
    for season in sorted(outfits):
        descr = _descr(outfits[season])
        if getattr(parse(descr), 'styleId', 0):
            return None
        key.append((int(season), str(descr)))
    return tuple(key)


def _level(vehicles, compact_descr):
    return int(getattr(vehicles.getVehicleType(int(compact_descr)), 'level', 0) or 0)


def tier_outfits(records, vehicles, target, parse):
    level = _level(vehicles, target['vehicleTypeCompactDescr'])
    peers = 0
    tally = {}
    sample = {}
    for record in records:
        if record is target or not isinstance(record, dict):
            continue
        try:
            if _level(vehicles, record.get('vehicleTypeCompactDescr') or 0) != level:
                continue
        except Exception:
            continue
        peers += 1
        try:
            key = _custom_outfit_key(record, parse)
        except Exception:
            key = None
        if key is None:
            continue
        tally[key] = tally.get(key, 0) + 1
        sample.setdefault(key, record)
    if not tally:
        return None, 0, peers
    key = max(sorted(tally), key=lambda candidate: tally[candidate])
    if tally[key] * 2 <= peers:
        return None, tally[key], peers
    return sample[key], tally[key], peers


def match_outfits(records, vehicles, target):
    if career_save() or target.get('outfits'):
        return False
    from items import customizations
    parse = customizations.parseOutfitDescr
    source, count, peers = tier_outfits(records, vehicles, target, parse)
    if source is None:
        return False
    vehicle_type = vehicles.getVehicleType(int(target['vehicleTypeCompactDescr']))
    cache = vehicles.g_cache.customization20()
    outfits = {}
    for season, value in source['outfits'].items():
        items = [getattr(cache, name).get(identifier)
                 for name, identifier in _outfit_ids(parse(_descr(value)))]
        if all(item is not None and _matches(item, vehicle_type) for item in items):
            outfits[season] = copy.deepcopy(value)
    if not outfits:
        return False
    target['outfits'] = outfits
    log('copied the tier %d outfits shared by %d of %d owned tanks to %s (%d season(s))' % (
        _level(vehicles, target['vehicleTypeCompactDescr']), count, peers,
        getattr(vehicle_type, 'name', target['vehicleTypeCompactDescr']), len(outfits)))
    return True


def _new_record(records, compact_descr):
    for record in reversed(records or []):
        if isinstance(record, dict) and int(record.get('vehicleTypeCompactDescr') or 0) == compact_descr:
            return record
    return None


def ported_names(registries):
    names = set()
    for registry in registries.values():
        if isinstance(registry, dict):
            names.update(str(key) for key in (registry.get('vehicles') or {}))
    return sorted(names)


def section_entries(registries, section):
    entries = {}
    for file_name in sorted(registries):
        registry = registries[file_name]
        found = registry.get(section) if isinstance(registry, dict) else None
        if not isinstance(found, dict):
            continue
        for name in sorted(found):
            entries.setdefault(str(name), found[name])
    return entries


def bot_entries(registries):
    return section_entries(registries, 'bots')


def _accepted(result):
    if isinstance(result, (tuple, list)):
        return bool(result) and bool(result[0])
    return bool(result)


def _named(items, name):
    for item in items or ():
        if item.name == name:
            return item
    return None


def _install(descr, item):
    if not _accepted(descr.mayInstallComponent(item.compactDescr, 0)):
        return '%s does not fit' % item.name
    descr.installComponent(item.compactDescr, 0)
    return None


def fitted_descriptor(vehicles, name, vehicle_type, modules):
    chassis = _named(vehicle_type.chassis, modules.get('chassis'))
    engine = _named(vehicle_type.engines, modules.get('engine'))
    radio = _named(vehicle_type.radios, modules.get('radio'))
    fuel_tank = _named(vehicle_type.fuelTanks, modules.get('fuel_tank'))
    turret = _named(vehicle_type.turrets[0], modules.get('turret'))
    gun = _named(turret.guns, modules.get('gun')) if turret is not None else None
    for slot, item in (('chassis', chassis), ('engine', engine), ('radio', radio),
                       ('fuel_tank', fuel_tank), ('turret', turret), ('gun', gun)):
        if item is None:
            return None, 'the tank has no %s %s' % (slot, modules.get(slot))
    descr = vehicles.VehicleDescr(typeName=name)
    for item in (chassis, engine):
        problem = _install(descr, item)
        if problem:
            return None, problem
    if not _accepted(descr.mayInstallTurret(turret.compactDescr, gun.compactDescr, 0)):
        return None, '%s with %s does not fit' % (turret.name, gun.name)
    descr.installTurret(turret.compactDescr, gun.compactDescr, 0)
    for item in (radio, fuel_tank):
        problem = _install(descr, item)
        if problem:
            return None, problem
    return descr, None


def devices_problem(vehicles, descr, names):
    devices = vehicles.g_cache.optionalDevices()
    identifiers = vehicles.g_cache.optionalDeviceIDs()
    for slot, device_name in enumerate(names):
        identifier = identifiers.get(device_name)
        device = devices.get(identifier) if identifier is not None else None
        if device is None:
            return 'there is no device %s' % device_name
        if not _accepted(descr.mayInstallOptionalDevice(device.compactDescr, slot)):
            return '%s does not fit' % device_name
        descr.installOptionalDevice(device.compactDescr, slot)
    return None


def directive_problem(vehicles, descr, directive):
    if directive is None:
        return None
    identifier = vehicles.g_cache.equipmentIDs().get(directive)
    equipment = vehicles.g_cache.equipments().get(identifier) if identifier is not None else None
    if equipment is None:
        return 'there is no directive %s' % directive
    check = getattr(equipment, 'checkCompatibilityWithVehicle', None)
    if check is not None and not _accepted(check(descr)):
        return 'directive %s does not fit' % directive
    return None


def style_problem(vehicles, vehicle_type, style_id, hull_camouflage):
    if style_id is None:
        return None
    if 'lockOutfit' in vehicle_type.tags:
        return 'the tank cannot wear a style'
    style = vehicles.g_cache.customization20().styles.get(style_id)
    if style is None:
        return 'there is no style %s' % style_id
    if not _matches(style, vehicle_type):
        return 'style %s does not fit' % style_id
    from items.components.c11n_constants import ApplyArea
    try:
        for outfit in style.outfits.values():
            hull_camouflage(outfit, ApplyArea.HULL)
    except Exception as error:
        return 'style %s: %s' % (style_id, error)
    return None


def row_problem(vehicles, name, vehicle_type, row, hull_camouflage):
    if not isinstance(row, dict) or set(row) != set(ROW_KEYS):
        return 'the row is malformed'
    if not isinstance(row['modules'], dict) or set(row['modules']) != set(MODULE_SLOTS):
        return 'the row is malformed'
    if row['crew'] not in (50, 75, 100) or not isinstance(row['devices'], list):
        return 'the row is malformed'
    descr, problem = fitted_descriptor(vehicles, name, vehicle_type, row['modules'])
    return (problem or devices_problem(vehicles, descr, row['devices']) or
            directive_problem(vehicles, descr, row.get('directive')) or
            style_problem(vehicles, vehicle_type, row.get('style'), hull_camouflage))


def plan_problem(vehicles, name, entry, tiers, hull_camouflage):
    if not isinstance(entry, dict) or entry.get('class') not in VEHICLE_CLASSES:
        return 'its bot class is missing'
    rows = entry.get('plans')
    if not isinstance(rows, dict) or set(rows) != set(tiers):
        return 'its bot rows do not cover %s' % ', '.join(tiers)
    vehicle_type = vehicles.getVehicleType(vehicles.makeVehicleTypeCompDescrByName(name))
    if entry['class'] not in vehicle_type.tags:
        return 'it is not a %s' % entry['class']
    for tier in tiers:
        problem = row_problem(vehicles, name, vehicle_type, rows[tier], hull_camouflage)
        if problem:
            return '%s row: %s' % (tier, problem)
    return None


def register_bot_plans(registries):
    from gui.mods.offline_lan_0922 import bot_fittings
    import items.vehicles as vehicles
    for name, entry in sorted(bot_entries(registries).items()):
        if name in bot_fittings.PLANS and name not in BOT_READY:
            continue
        try:
            problem = plan_problem(vehicles, name, entry, bot_fittings.TIERS, bot_fittings.hull_camouflage)
        except Exception as error:
            problem = str(error) or error.__class__.__name__
        if problem:
            log('bots will not drive %s: %s' % (name, problem))
            continue
        bot_fittings.PLANS[name] = copy.deepcopy(entry['plans'])
        bot_fittings.CLASSES[name] = entry['class']
        BOT_READY.add(name)
    return sorted(BOT_READY)


def game_roots():
    roots = []
    for folder in (os.getcwd(), os.path.dirname(os.path.abspath(sys.executable or ''))):
        if folder not in roots and os.path.isfile(os.path.join(folder, 'WorldOfTanks.exe')):
            roots.append(folder)
    return roots or [os.getcwd()]


def logged_server_folders():
    folders = []
    sessions = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'WoTOfflineBattles', 'session-logs')
    try:
        names = os.listdir(sessions)
    except (IOError, OSError):
        return folders
    stamped = []
    for name in names:
        try:
            stamped.append((os.path.getmtime(os.path.join(sessions, name)), name))
        except (IOError, OSError):
            continue
    for _, name in sorted(stamped, reverse=True)[:SESSION_LOGS]:
        try:
            with open(os.path.join(sessions, name, 'server.log'), 'rb') as handle:
                lines = [handle.readline() for _ in range(5)]
        except (IOError, OSError):
            continue
        for line in lines:
            if line.startswith(SERVER_START):
                folder = os.path.join(line[len(SERVER_START):].strip(), *SERVER_TABLE[2:])
                if folder not in folders:
                    folders.append(folder)
    return folders


def server_folders(root=None):
    folders = []
    for base in ([root] if root else game_roots()):
        folders.append(os.path.join(base, *SERVER_TABLE))
        try:
            subs = sorted(os.listdir(base))
        except (IOError, OSError):
            subs = []
        for sub in subs:
            if os.path.isdir(os.path.join(base, sub, SERVER_TABLE[0])):
                folders.append(os.path.join(base, sub, *SERVER_TABLE))
    if not root:
        folders.extend(folder for folder in logged_server_folders() if folder not in folders)
    return folders


def server_hooked(root=None):
    if not root and _state['server_hooked'] is not None:
        return _state['server_hooked']
    hooked = False
    for folder in server_folders(root):
        try:
            found = True
            for name in SERVER_FILES:
                with open(os.path.join(folder, name), 'rb') as handle:
                    found = found and SERVER_HOOK in handle.read()
        except (IOError, OSError):
            continue
        if found and os.path.isfile(os.path.join(folder, SERVER_HOOK + '.py')):
            hooked = True
            break
    if not root:
        _state['server_hooked'] = hooked
    return hooked


def bot_excluded_names():
    if server_hooked():
        return sorted(PORTED - BOT_READY), True
    return sorted(PORTED), False


class RuntimeWatch(object):
    def __init__(self, callback):
        self.callback = callback
        self.busy = False

    def find_module(self, fullname, path=None):
        if fullname == RUNTIME_MODULE and not self.busy:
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
            self.callback(module)
        except Exception as error:
            log('bot pool check not active: %s' % error)
        return module


def hook_bot_pool(runtime):
    runtime_class = runtime.BattleRuntime
    excluded = runtime_class.__dict__['_vehicle_excluded']
    if _hooked(excluded.__func__):
        return
    original = excluded.__func__
    field = getattr(runtime, '_field', None)

    def _vehicle_excluded(entry):
        if original(entry):
            return True
        if not PORTED:
            return False
        name = field(entry, 'name') if field else getattr(entry, 'name', None)
        try:
            names, hooked = bot_excluded_names()
        except Exception as error:
            log('bot pool check failed, every ported tank stays out of bot line-ups: %s' % error)
            names, hooked = sorted(PORTED), False
        if name not in names:
            return False
        if not _state['pool_logged']:
            _state['pool_logged'] = True
            log('bots in battle draw no ported tank of: %s%s' % (', '.join(names), '' if hooked else
                ' (the LAN server has no ported bot rows; run install_tank_ports.ps1 or install_techtree_ports.ps1 again)'))
        return True
    runtime_class._vehicle_excluded = staticmethod(_mark(_vehicle_excluded))


def watch_bot_pool():
    runtime = sys.modules.get(RUNTIME_MODULE)
    if runtime is not None:
        hook_bot_pool(runtime)
        return
    if not any(isinstance(finder, RuntimeWatch) for finder in sys.meta_path):
        sys.meta_path.insert(0, RuntimeWatch(hook_bot_pool))


def bot_excluded_rows(rows, names):
    result = []
    marked = []
    for row in rows:
        if isinstance(row, dict) and row.get('name') in names:
            tags = row.get('tags')
            tags = [str(tag) for tag in tags] if isinstance(tags, (list, tuple)) else []
            if BOT_EXCLUDED_TAG not in tags:
                tags.append(BOT_EXCLUDED_TAG)
            row = dict(row, tags=sorted(tags))
            marked.append(str(row['name']))
        result.append(row)
    return result, sorted(marked)


def hook_catalog(descriptor_donation):
    catalog = descriptor_donation.vehicle_catalog
    if _hooked(catalog):
        return

    def vehicle_catalog(*args, **kwargs):
        rows = catalog(*args, **kwargs)
        if not PORTED or not isinstance(rows, list):
            return rows
        try:
            names, hooked = bot_excluded_names()
        except Exception as error:
            log('bot line-up check failed, every ported tank stays out of bot line-ups: %s' % error)
            names, hooked = sorted(PORTED), False
        rows, marked = bot_excluded_rows(rows, set(names))
        message = (hooked, tuple(marked))
        if _state['catalog_logged'] != message:
            _state['catalog_logged'] = message
            allowed = sorted(PORTED - set(marked))
            if allowed:
                log('bots may drive: %s' % ', '.join(allowed))
            if marked:
                log('kept out of bot line-ups: %s%s' % (', '.join(marked), '' if hooked else
                    ' (the LAN server has no ported bot rows; run install_tank_ports.ps1 or install_techtree_ports.ps1 again)'))
        return rows
    descriptor_donation.vehicle_catalog = _mark(vehicle_catalog)


def _hooked(function):
    return getattr(function, MARK, False)


def _mark(function):
    setattr(function, MARK, True)
    return function


def hook_delivery(bootstrap):
    deliver = bootstrap._deliver_launcher_purchases
    build = bootstrap._build_purchased_vehicle
    if not _hooked(deliver):
        def deliver_launcher_purchases(*args, **kwargs):
            _state['delivering'] += 1
            try:
                return deliver(*args, **kwargs)
            finally:
                _state['delivering'] -= 1
        bootstrap._deliver_launcher_purchases = _mark(deliver_launcher_purchases)
    if not _hooked(build):
        def build_purchased_vehicle(*args, **kwargs):
            compact_descr = build(*args, **kwargs)
            if _state['delivering']:
                snapshot = args[0] if args else kwargs.get('snapshot')
                vehicles = args[1] if len(args) > 1 else kwargs.get('vehicles')
                try:
                    grant_for_vehicle(snapshot, vehicles, compact_descr)
                except Exception as error:
                    log('launcher delivery kept without extra styles: %s' % error)
                try:
                    records = snapshot.get('vehicles') or []
                    target = _new_record(records, int(compact_descr))
                    if target is not None:
                        match_outfits(records, vehicles, target)
                except Exception as error:
                    log('launcher delivery kept without tier outfits: %s' % error)
            return compact_descr
        bootstrap._build_purchased_vehicle = _mark(build_purchased_vehicle)


def hook_purchase(garage):
    state_class = garage.GarageState
    buy = state_class.buy_vehicle
    if _hooked(buy):
        return

    def buy_vehicle(self, *args, **kwargs):
        record = buy(self, *args, **kwargs)
        changed = False
        try:
            compact_descr = int(record.get('vehicleTypeCompactDescr', 0))
            if compact_descr and grant_for_vehicle(
                    self._snapshot, self._vehicles_module(), compact_descr):
                changed = True
        except Exception as error:
            log('shop purchase kept without extra styles: %s' % error)
        try:
            if record.get('vehicleTypeCompactDescr') and match_outfits(
                    self._snapshot.get('vehicles') or [], self._vehicles_module(), record):
                changed = True
        except Exception as error:
            log('shop purchase kept without tier outfits: %s' % error)
        if changed:
            self.revision += 1
        return record
    state_class.buy_vehicle = _mark(buy_vehicle)


def ported_compact_descrs(vehicles, registries):
    found = {}
    for registry in registries.values():
        if not isinstance(registry, dict):
            continue
        for key, price in (registry.get('vehicles') or {}).items():
            try:
                nation_id, type_id = vehicles.g_list.getIDsByName(str(key))
                found[int(vehicles.makeIntCompactDescrByID('vehicle', nation_id, type_id))] = price
            except Exception:
                continue
    return found


def collector_compact_descrs(vehicles, registries):
    found = set()
    for key in section_entries(registries, 'collectors'):
        try:
            nation_id, type_id = vehicles.g_list.getIDsByName(str(key))
            found.add(int(vehicles.makeIntCompactDescrByID('vehicle', nation_id, type_id)))
        except Exception:
            continue
    return found


def research_entries(vehicles, economy, compact_descr):
    listed = getattr(economy, 'unlock_descriptors', None)
    if listed is not None:
        return listed(vehicles, compact_descr)
    return list(getattr(vehicles.getVehicleType(int(compact_descr)), 'unlocksDescrs', ()) or ())


def research_grants(vehicles, economy, registries, career):
    ported = ported_compact_descrs(vehicles, registries)
    sources = vehicles.getUnlocksSources() if career else {}
    collectors = collector_compact_descrs(vehicles, registries) if career else set()
    grants = set()
    starters = []
    for compact_descr in sorted(ported):
        if career:
            price = ported[compact_descr]
            if compact_descr in sources or (any(price[:3]) and compact_descr not in collectors):
                continue
            grants.add(compact_descr)
            starters.append(compact_descr)
        else:
            grants.add(compact_descr)
            for entry in research_entries(vehicles, economy, compact_descr):
                grants.add(int(entry[1]))
        grants.update(economy.autounlocked_items(vehicles, compact_descr))
    return grants, starters


def grant_research(snapshot):
    from items import vehicles
    from gui.mods.offline_lan_0922.account_rpc import economy
    career = career_save()
    grants, starters = research_grants(vehicles, economy, _state['registries'], career)
    unlocks = snapshot.get('unlockItemCompactDescrs')
    if not isinstance(unlocks, set):
        unlocks = set(unlocks or ())
        snapshot['unlockItemCompactDescrs'] = unlocks
    added = grants - unlocks
    unlocks.update(added)
    if not added:
        return
    if career:
        names = [getattr(vehicles.getVehicleType(compact_descr), 'name', compact_descr) for compact_descr in starters]
        log('research: %d item(s) unlocked for the ported starter(s) %s' % (len(added), ', '.join(names)))
    else:
        log('research: %d item(s) of ported tanks unlocked in this sandbox' % len(added))


def bundle_styles(cache):
    found = {}
    for key in section_entries(_state['registries'], 'styles'):
        try:
            style = cache.styles.get(int(key))
        except (TypeError, ValueError):
            continue
        if style is not None:
            found[int(key)] = style
    return found


def grants_path(store):
    path = getattr(store, '_path', None)
    return os.path.join(os.path.dirname(path), STYLE_GRANTS_FILE) if path else None


def read_grants(path):
    if path in _state['style_grants']:
        return _state['style_grants'][path]
    data = None
    if os.path.isfile(path):
        with open(path, 'rb') as handle:
            data = json.load(handle)
    grants = {}
    for key, owners in ((data.get('styles') or {}).items() if isinstance(data, dict) else ()):
        try:
            grants[int(key)] = set(int(owner) for owner in owners)
        except (TypeError, ValueError):
            continue
    _state['style_grants'][path] = grants
    return grants


def write_grants(path, grants):
    from gui.mods.offline_lan_0922 import config as port_config
    port_config.write_json(path, {'styles': dict((str(key), sorted(grants[key])) for key in sorted(grants)
                                                 if grants[key])})


def catch_up_styles(store, snapshot):
    path = grants_path(store)
    degraded = getattr(store, 'restore_degraded', None)
    if path is None or career_save() or (callable(degraded) and degraded()):
        return
    from items import vehicles
    from gui.mods.offline_lan_0922.customization_rules import rental_battles
    styles = bundle_styles(vehicles.g_cache.customization20())
    if not styles:
        return
    grants = read_grants(path)
    pending = _state['style_pending'].setdefault(path, set())
    inventory = snapshot.setdefault('customizationItems', {})
    recorded = 0
    given = []
    for record in snapshot.get('vehicles') or ():
        try:
            compact_descr = int(record['vehicleTypeCompactDescr'])
            vehicle_type = vehicles.getVehicleType(compact_descr)
        except Exception:
            continue
        for style_id in sorted(styles):
            done = grants.setdefault(style_id, set())
            if compact_descr in done or not _matches(styles[style_id], vehicle_type):
                continue
            bindings = inventory.setdefault(4, {}).setdefault(style_id, {})
            if _owned(bindings, compact_descr) > 0:
                done.add(compact_descr)
                recorded += 1
                continue
            bindings[compact_descr] = max(1, int(rental_battles(styles[style_id]) or 0))
            pending.add((style_id, compact_descr))
            given.append('%s (style %d)' % (getattr(vehicle_type, 'name', compact_descr), style_id))
    if recorded:
        write_grants(path, grants)
    if given:
        store.mark_dirty()
        log('gave %d style(s) of the ported nations to tank(s) already in the garage: %s' % (
            len(given), ', '.join(given)))


def remember_written(store, payload):
    path = grants_path(store)
    pending = _state['style_pending'].pop(path, set())
    styles = section_entries(_state['registries'], 'styles')
    if path is None or not (styles or pending):
        return
    ledger = payload.get('ledger') if isinstance(payload, dict) else None
    owned = ((ledger or {}).get('customizations') or {}).get(4) or {}
    found = set(pending)
    for key in styles:
        try:
            style_id = int(key)
        except (TypeError, ValueError):
            continue
        for owner, count in (owned.get(style_id) or {}).items():
            if int(owner) and int(count) > 0:
                found.add((style_id, int(owner)))
    grants = read_grants(path)
    added = [(style_id, owner) for style_id, owner in sorted(found) if owner not in grants.get(style_id, ())]
    if not added or career_save():
        return
    for style_id, owner in added:
        grants.setdefault(style_id, set()).add(owner)
    write_grants(path, grants)


def hook_research(garage_store):
    store_class = garage_store.GarageStore
    apply = store_class.apply
    if _hooked(apply):
        return

    def apply_saved(self, snapshot, *args, **kwargs):
        restored = apply(self, snapshot, *args, **kwargs)
        if restored:
            try:
                grant_research(snapshot)
            except Exception as error:
                log('research of ported tanks left as saved: %s' % error)
            try:
                catch_up_styles(self, snapshot)
            except Exception as error:
                log('styles of tanks already in the garage left as saved: %s' % error)
        return restored
    store_class.apply = _mark(apply_saved)


def hook_saving(garage_store):
    store_class = garage_store.GarageStore
    write = store_class._write_state
    if _hooked(write):
        return

    def write_state(self, payload, *args, **kwargs):
        written = write(self, payload, *args, **kwargs)
        if written:
            try:
                remember_written(self, payload)
            except Exception as error:
                log('style grants of the ported nations not recorded: %s' % error)
        return written
    store_class._write_state = _mark(write_state)


def install_prices(registries):
    from gui.mods.offline_lan_0922 import price_catalogue
    totals = merge_prices(price_catalogue, registries)
    log('%d registry file(s), %d vehicle(s), %d module(s), %d shell(s), %d consumable(s), %d customization price group(s) '
        'added to the offline price list' % (len(registries), totals[0], totals[1], totals[2], totals[3], totals[4]))


def install_garage_hooks(registries):
    from gui.mods.offline_lan_0922 import bootstrap
    hook_delivery(bootstrap)
    from gui.mods.offline_lan_0922.account_rpc import garage
    hook_purchase(garage)
    from gui.mods.offline_lan_0922.account_rpc import garage_store
    hook_research(garage_store)
    hook_saving(garage_store)
    log('style grants, tier outfits and research grants for ported tanks are active')


def install_moved_modules(registries):
    import importlib
    for package_name, name, target_name in MOVED_MODULES:
        full_name = '%s.%s' % (package_name, name)
        try:
            importlib.import_module(full_name)
            continue
        except ImportError:
            pass
        package = importlib.import_module(package_name)
        target = importlib.import_module(target_name)
        sys.modules[full_name] = target
        setattr(package, name, target)
        log('%s answers for %s, which this offline mod no longer has' % (target_name, full_name))


def install_tiers(registries):
    import importlib
    import items.vehicles as vehicles
    names = ported_names(registries)
    table = getattr(importlib.import_module(TIER_MODULE), TIER_TABLE, None)
    if not isinstance(table, dict):
        log('battle tiers unchanged: the offline mod keeps no tier table')
        return
    for name in names:
        if name in table:
            continue
        try:
            table[name] = int(vehicles.getVehicleType(vehicles.makeVehicleTypeCompDescrByName(name)).level)
        except Exception as error:
            log('%s has no battle tier: %s' % (name, str(error) or error.__class__.__name__))
    log('battle tiers ready for %d of %d ported vehicle(s)' % (len([name for name in names if name in table]), len(names)))


def install_bots(registries):
    PORTED.update(ported_names(registries))
    try:
        ready = register_bot_plans(registries)
        log('bot rows ready for %d of %d ported vehicle(s)' % (len(ready), len(PORTED)))
    finally:
        try:
            watch_bot_pool()
        finally:
            from gui.mods.offline_lan_0922 import descriptor_donation
            hook_catalog(descriptor_donation)


def _fractions(value):
    if not isinstance(value, list) or len(value) != 3:
        return None
    try:
        numbers = tuple(float(item) for item in value)
    except (TypeError, ValueError):
        return None
    if not all(0.0 <= number <= 1.0 for number in numbers):
        return None
    return numbers


def module_zone(zone):
    if not isinstance(zone, list) or len(zone) != 5:
        return None
    entity, parent, zone_id, center, half = zone
    center, half = _fractions(center), _fractions(half)
    if entity not in LAYOUT_ENTITIES or parent not in LAYOUT_PARENTS or not zone_id or None in (center, half):
        return None
    return (str(entity), str(parent), str(zone_id), center, half)


def crew_zone(zone):
    if not isinstance(zone, list) or len(zone) != 4:
        return None
    parent, zone_id, center, half = zone
    center, half = _fractions(center), _fractions(half)
    if parent not in LAYOUT_PARENTS or not zone_id or None in (center, half):
        return None
    return (str(parent), str(zone_id), center, half)


def _roles(crew):
    return tuple(tuple(str(role) for role in roles) for roles in crew)


def layout_profile(entry, vehicle_type):
    if not isinstance(entry, dict) or entry.get('class') not in VEHICLE_CLASSES:
        return None, 'its layout class is missing'
    if entry['class'] not in vehicle_type.tags:
        return None, 'it is not a %s' % entry['class']
    crew = entry.get('crew_roles')
    if not isinstance(crew, list) or not all(isinstance(roles, list) for roles in crew):
        return None, 'its crew list is malformed'
    crew_roles = _roles(vehicle_type.crewRoles)
    if _roles(crew) != crew_roles:
        return None, 'its crew changed since the layout was made'
    module_zones = [module_zone(zone) for zone in entry.get('module_zones') or ()]
    crew_zones = [crew_zone(zone) for zone in entry.get('crew_zones') or ()]
    if not module_zones or None in module_zones:
        return None, 'a module zone is malformed'
    missing = set(LAYOUT_ENTITIES) - set(zone[0] for zone in module_zones)
    if missing:
        return None, 'it has no zone for %s' % ', '.join(sorted(missing))
    if len(crew_zones) != len(crew_roles) or None in crew_zones:
        return None, 'its crew zones do not match the crew'
    zone_ids = [zone[2] for zone in module_zones] + [zone[1] for zone in crew_zones]
    if len(set(zone_ids)) != len(zone_ids):
        return None, 'two zones share a name'
    tier = entry.get('tier')
    if not isinstance(tier, int) or isinstance(tier, bool):
        return None, 'its tier is missing'
    source_id = '%s:%s:%s' % (LAYOUT_SOURCE, entry.get('source'), entry.get('template'))
    return (source_id, entry['class'], tier, LAYOUT_SOURCE, crew_roles, tuple(module_zones), tuple(crew_zones)), None


def register_layouts(registries):
    import items.vehicles as vehicles
    for name, entry in sorted(section_entries(registries, 'layout').items()):
        try:
            vehicle_type = vehicles.getVehicleType(vehicles.makeVehicleTypeCompDescrByName(name))
            profile, problem = layout_profile(entry, vehicle_type)
        except Exception as error:
            profile, problem = None, str(error) or error.__class__.__name__
        if problem:
            LAYOUTS.pop(name, None)
            log('%s keeps no interior layout: %s' % (name, problem))
            continue
        LAYOUTS[name] = profile
    return sorted(LAYOUTS)


def ported_candidates(profile, crew, official_geometry):
    candidates = []
    for entity, parent, zone_id, center, half in profile['module_zones']:
        if entity in official_geometry:
            continue
        candidates.append({'entity': entity, 'kind': 'module', 'parent': parent, 'zone_id': zone_id,
                           'center_fractions': center, 'half_fractions': half, 'role_data': None,
                           'shape_hint': LAYOUT_SHAPES.get(entity, 'box')})
    for index, role_data in enumerate(crew):
        if index >= len(profile['crew_zones']) or role_data['entity'] in official_geometry:
            continue
        parent, zone_id, center, half = profile['crew_zones'][index]
        candidates.append({'entity': role_data['entity'], 'kind': 'crew', 'parent': parent, 'zone_id': zone_id,
                           'center_fractions': center, 'half_fractions': half, 'role_data': role_data,
                           'shape_hint': CREW_SHAPE})
    return candidates, frozenset(), []


def hook_candidates(layouts):
    decoded = getattr(layouts, '_decoded_candidates', None)
    if decoded is None or _hooked(decoded):
        return

    def _decoded_candidates(vehicle_descriptor, profile, crew, bounds, official_geometry, *args, **kwargs):
        if isinstance(profile, dict) and profile.get('confidence') == LAYOUT_SOURCE:
            return ported_candidates(profile, crew, official_geometry)
        return decoded(vehicle_descriptor, profile, crew, bounds, official_geometry, *args, **kwargs)
    layouts._decoded_candidates = _mark(_decoded_candidates)


def hook_profiles(layouts):
    hook_candidates(layouts)
    compiled = layouts._compiled_profile
    if _hooked(compiled):
        return
    profile_key = layouts._profile_key

    def _compiled_profile(vehicle_name):
        key, profile = compiled(vehicle_name)
        ported = LAYOUTS.get(str(vehicle_name)) if profile is None else None
        if ported is None:
            return key, profile
        return key or profile_key(vehicle_name), ported
    layouts._compiled_profile = _mark(_compiled_profile)
    cache = getattr(layouts, '_LAYOUT_CACHE', None)
    if isinstance(cache, dict):
        for cache_key in [item for item in cache if isinstance(item, tuple) and item and item[0] in LAYOUTS]:
            del cache[cache_key]


def report_layout(name, layout):
    outcome = None
    if isinstance(layout, dict) and layout.get('valid'):
        outcome = str(layout.get('profile_source_id') or '')
    if name in LAYOUT_REPORTED and LAYOUT_REPORTED[name] == outcome:
        return
    LAYOUT_REPORTED[name] = outcome
    if outcome is None:
        log('%s has no interior layout this time; the offline mod logs why on its "MODULE layout unavailable" line'
            % name)
    elif outcome.startswith(LAYOUT_SOURCE + ':'):
        log('%s uses the interior of %s (%d zones)' % (name, outcome.split(':', 2)[2], len(layout.get('targets') or ())))
    else:
        log('%s uses the offline mod\'s own interior layout' % name)


def hook_layout_builder(critical_damage):
    build = critical_damage._offh_internal_layout
    if _hooked(build):
        return

    def _offh_internal_layout(td):
        name = None
        if LAYOUTS:
            try:
                name = str(td.type.name)
            except Exception:
                name = None
            if name in LAYOUTS:
                try:
                    from gui.mods.offline_lan_0922 import internal_hit_layouts
                    hook_profiles(internal_hit_layouts)
                except Exception as error:
                    if LAYOUT_REPORTED.get(name, '') != str(error):
                        LAYOUT_REPORTED[name] = str(error)
                        log('%s interior layout not active: %s' % (name, error))
                    name = None
        layout = build(td)
        if name in LAYOUTS:
            report_layout(name, layout)
        return layout
    critical_damage._offh_internal_layout = _mark(_offh_internal_layout)


def install_layouts(registries):
    ready = register_layouts(registries)
    if ready:
        from gui.mods.offline_lan_0922 import critical_damage
        hook_layout_builder(critical_damage)
    log('interior layouts ready for %d of %d ported vehicle(s)' % (len(ready), len(ported_names(registries))))


def added_nations():
    import nations
    return [name for name in nations.NAMES if name not in STOCK_NATIONS]


def extend_filter_defaults(account_settings, extra):
    changed = 0
    filters = account_settings.DEFAULT_VALUES.get(account_settings.KEY_FILTERS) or {}
    for section in filters.values():
        if not isinstance(section, dict) or TEMPLATE_NATION not in section:
            continue
        for nation in extra:
            if nation not in section:
                section[nation] = section[TEMPLATE_NATION]
                changed += 1
    return changed


def _used_bits(section):
    used = set(int(bit) for bit in section.masks.values())
    for offset in (section.offsets or {}).values():
        mask = int(getattr(offset, 'mask', 0) or 0)
        used.update(bit for bit in range(FILTER_BITS) if mask >> bit & 1)
    return used


def extend_server_sections(manager_class, extra):
    assigned = {}
    for name in sorted(manager_class.SECTIONS):
        section = manager_class.SECTIONS[name]
        masks = getattr(section, 'masks', None)
        if not isinstance(masks, dict) or TEMPLATE_NATION not in masks:
            continue
        for nation in extra:
            if nation in masks:
                assigned.setdefault(nation, set()).add(masks[nation])
                continue
            free = [bit for bit in range(FILTER_BITS) if bit not in _used_bits(section)]
            if not free:
                raise ValueError('%s has no free bit for %s' % (name, nation))
            masks[nation] = free[0]
            assigned.setdefault(nation, set()).add(free[0])
    return assigned


def extend_crew_recruits(crew_recruits, extra):
    missing = tuple(nation for nation in extra if nation not in crew_recruits.NATIONS)
    if missing:
        crew_recruits.NATIONS = tuple(crew_recruits.NATIONS) + missing
    return len(missing)


def nation_entry(value):
    if value.startswith('#'):
        return value.split(':', 1)[-1].split('/')[-1] == TEMPLATE_NATION
    return value.startswith('../maps/') and TEMPLATE_NATION in value.split('/')[-1]


def renamed(value, nation):
    head, _, leaf = value.rpartition('/')
    if value.startswith('#') and not head:
        domain, _, key = value.partition(':')
        return '%s:%s' % (domain, nation)
    return '%s/%s' % (head, leaf.replace(TEMPLATE_NATION, nation))


def provided(value):
    if value.startswith('#'):
        return True
    import ResMgr
    path = 'gui/' + value[3:]
    check = getattr(ResMgr, 'isFile', None)
    if check is not None:
        return bool(check(path))
    return ResMgr.openSection(path) is not None


def extend_locale(extra):
    import importlib
    added = 0
    for module_name in LOCALE_MODULES:
        holder = getattr(importlib.import_module('gui.Scaleform.locale.' + module_name), module_name, None)
        if holder is None:
            continue
        for attribute in dir(holder):
            values = getattr(holder, attribute, None)
            if not attribute.endswith('_ENUM') or not isinstance(values, tuple):
                continue
            new = []
            for value in values:
                if not isinstance(value, str) or not nation_entry(value):
                    continue
                for nation in extra:
                    candidate = renamed(value, nation)
                    if candidate not in values and candidate not in new and provided(candidate):
                        new.append(candidate)
            if new:
                setattr(holder, attribute, values + tuple(new))
                added += len(new)
    return added


def extend_new_year(new_year_types, extra):
    import nations
    template_id = nations.INDICES[TEMPLATE_NATION]
    by_name = getattr(new_year_types, 'SETTING_BY_NATION', None)
    added = 0
    for nation in extra:
        nation_id = nations.INDICES[nation]
        for attribute, template, key in (('SETTING_BY_NATION', TEMPLATE_NATION, nation),
                                         ('SETTING_BY_NATION_ID', template_id, nation_id),
                                         ('SETTING_ID_BY_NATION_ID', template_id, nation_id)):
            table = getattr(new_year_types, attribute, None)
            if isinstance(table, dict) and template in table and key not in table:
                table[key] = table[template]
                added += 1
    groups = getattr(new_year_types, 'NATIONS_BY_SETTING', None)
    setting = by_name.get(TEMPLATE_NATION) if isinstance(by_name, dict) else None
    if isinstance(groups, dict) and isinstance(groups.get(setting), tuple):
        missing = tuple(nation for nation in extra if nation not in groups[setting])
        groups[setting] = groups[setting] + missing
        added += len(missing)
    return added


def _children(section, name):
    found = section[name] if section is not None else None
    return [child for child in (found.values() if found is not None else [])]


def extend_sound_modes(extra):
    import ResMgr
    import SoundGroups
    holder = getattr(getattr(SoundGroups, 'g_instance', None), 'soundModes', None)
    modes = getattr(holder, '_SoundModes__modes', None)
    presets = getattr(holder, '_SoundModes__nationalPresets', None)
    if not isinstance(modes, dict) or not isinstance(presets, dict):
        return 'voice modes not ready'
    parts = []
    for nation in extra:
        section = ResMgr.openSection('gui/soundModes/%s_sound_modes.xml' % nation)
        if section is None:
            parts.append('%s has no voice' % nation)
            continue
        added = []
        for child in _children(section, 'modes'):
            if child.name == 'mode':
                mode = SoundGroups.SoundModes.SoundModeDesc(child)
                if mode.name not in modes:
                    modes[mode.name] = mode
                    added.append(mode.name)
        for child in _children(section, 'nationalPresetsOverrides'):
            if child.name != 'preset':
                continue
            override = SoundGroups.SoundModes.NationalPresetDesc(child)
            target = presets.get(override.name)
            if target is None:
                continue
            for name, mode_name in override.mapping.items():
                if name not in target.mapping:
                    target.mapping[name] = mode_name
                    added.append('%s:%s' % (override.name, name))
        mapped = sorted(set(preset.mapping.get(nation) for preset in presets.values() if preset.mapping.get(nation)))
        parts.append('%s voice %s%s' % (nation, '/'.join(mapped) or 'none',
                                        ' (registered %s here)' % ', '.join(added) if added else ''))
    return ', '.join(parts)


def install_nations(registries):
    extra = added_nations()
    if not extra:
        return
    import importlib
    account_settings = importlib.import_module('account_helpers.AccountSettings')
    from account_helpers.settings_core.ServerSettingsManager import ServerSettingsManager
    parts = ['%d carousel filter default(s)' % extend_filter_defaults(account_settings, extra)]
    bits = extend_server_sections(ServerSettingsManager, extra)
    parts.append('server filter bit(s) %s' % ', '.join('%s=%s' % (nation, '/'.join(str(bit) for bit in sorted(bits[nation])))
                                                       for nation in sorted(bits)))
    try:
        from gui.mods.offline_lan_0922 import crew_recruits
        parts.append('%d crew hand-off nation(s)' % extend_crew_recruits(crew_recruits, extra))
    except Exception as error:
        parts.append('crew hand-off unchanged (%s)' % error)
    try:
        new_year_types = importlib.import_module('items.new_year_types')
        parts.append('%d New Year entr(ies)' % extend_new_year(new_year_types, extra))
    except Exception as error:
        parts.append('New Year tables unchanged (%s)' % error)
    parts.append('%d locale entr(ies)' % extend_locale(extra))
    try:
        parts.append(extend_sound_modes(extra))
    except Exception as error:
        parts.append('voice modes unchanged (%s)' % error)
    log('nation(s) %s: %s' % (', '.join(extra), ', '.join(parts)))


def install():
    if _state['installed']:
        return
    registries = load_registries()
    _state['registries'] = registries
    for label, step in (('nations', install_nations), ('prices', install_prices), ('garage hooks', install_garage_hooks),
                        ('moved modules', install_moved_modules), ('battle tiers', install_tiers),
                        ('bot line-ups', install_bots),
                        ('interior layouts', install_layouts)):
        try:
            step(registries)
        except Exception as error:
            log('%s not active: %s' % (label, error))
    _state['installed'] = True


def init():
    try:
        install()
    except Exception as error:
        log('not active: %s' % error)


def fini():
    pass
