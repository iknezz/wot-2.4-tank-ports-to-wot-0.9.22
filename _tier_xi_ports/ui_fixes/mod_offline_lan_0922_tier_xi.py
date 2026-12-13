import json
import os
import sys

TAG = '[Tier XI] '
MAX_LEVEL = 11
STOCK_MAX_LEVEL = 10
MARK = '_tier_xi_hook'
FILTER_BITS = 32
PREFERRED_BIT = 30
RUNTIME_MODULE = 'gui.mods.offline_lan_0922.battle_runtime'
STORE_LAYOUT_MODULE = 'gui.mods.mod_offline_lan_0922_store_layout'
ADDON_MODULE = 'gui.mods.mod_offline_lan_0922_ported_tanks'
GRANTS_FILE = 'tier_xi_grants.json'
TOP_MODULE = 'gui.mods.offline_lan_0922_tier_top'
EXTRA_TRACES = {'Chassis_Ch57_BZT_71': 1.864, 'Chassis_G182_Mausekonig': 1.307, 'Chassis_R124_Object_279': 1.396}
EXTRA_TRACES_FIELD = '_tierXiExtraTraces'
TERRAIN_UPDATE = '_CompoundAppearance__updateCurrTerrainMatKinds'
TERRAIN_KINDS = '_CompoundAppearance__currTerrainMatKind'
LEVEL_IMPORTERS = ('gui.Scaleform.daapi.view.lobby.hangar.filter_popover',
                   'gui.Scaleform.daapi.view.lobby.store.StoreComponent',
                   'gui.Scaleform.daapi.view.lobby.store.tabs',
                   'gui.Scaleform.daapi.view.lobby.vehicle_carousel.carousel_filter',
                   'gui.shared.tooltips.filter')
ENUMS = (('gui.Scaleform.locale.MENU', 'MENU', 'LEVELS_ROMAN_ENUM', '#menu:levels/roman/%d'),
         ('gui.Scaleform.locale.TOOLTIPS', 'TOOLTIPS', 'LEVEL_ENUM', '#tooltips:level/%d'),
         ('gui.Scaleform.locale.RES_ICONS', 'RES_ICONS', 'MAPS_ICONS_FILTERS_LEVELS_LEVEL_ENUM',
          '../maps/icons/filters/levels/level_%d.png'))
CAMPAIGN_HELPER = 'gui.Scaleform.daapi.view.lobby.missions.missions_helper'
STORE_TIERS_PER_ROW = 5
STORE_TILE_HEIGHT = 30.0
_state = {'installed': False, 'grown': set(), 'reported': set(), 'catalog_logged': False,
          'grants': {}, 'grants_pending': {}}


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


def all_levels():
    return range(1, MAX_LEVEL + 1)


def extra_levels():
    return range(STOCK_MAX_LEVEL + 1, MAX_LEVEL + 1)


def top_band():
    return set(range(STOCK_MAX_LEVEL, MAX_LEVEL + 1))


def band_window(window):
    window = set(window)
    return not window.intersection(extra_levels()) or window == top_band()


def top_level():
    import importlib
    try:
        return max(MAX_LEVEL, int(importlib.import_module(TOP_MODULE).MAX_LEVEL))
    except Exception:
        return MAX_LEVEL


def clamp_level(value):
    try:
        level = int(value)
    except (TypeError, ValueError):
        return value
    return STOCK_MAX_LEVEL if level > STOCK_MAX_LEVEL else level


def patch_level_lists():
    import importlib
    settings = importlib.import_module('gui.prb_control.settings')
    old = settings.VEHICLE_LEVELS
    if len(old) >= MAX_LEVEL:
        return 0
    settings.VEHICLE_LEVELS = all_levels()
    patched = 1
    for name in LEVEL_IMPORTERS:
        try:
            importlib.import_module(name)
        except Exception as error:
            log('%s not loaded: %s' % (name, error))
    for name, module in list(sys.modules.items()):
        if module is None or module is settings:
            continue
        try:
            if getattr(module, 'VEHICLE_LEVELS', None) is old:
                module.VEHICLE_LEVELS = all_levels()
                patched += 1
            if isinstance(getattr(module, '_VEHICLE_LEVEL_FILTERS', None), list):
                module._VEHICLE_LEVEL_FILTERS = ['level_%d' % level for level in all_levels()]
        except Exception:
            continue
    return patched


def patch_enums():
    import importlib
    added = []
    for module_name, owner_name, attribute, pattern in ENUMS:
        try:
            owner = getattr(importlib.import_module(module_name), owner_name)
        except Exception as error:
            log('%s not loaded: %s' % (module_name, error))
            continue
        values = getattr(owner, attribute, None)
        if values is None:
            continue
        entries = [pattern % level for level in extra_levels() if pattern % level not in values]
        if entries:
            setattr(owner, attribute, tuple(values) + tuple(entries))
            added.append('%s.%s' % (owner_name, attribute))
    return added


def pad_levels(values):
    if isinstance(values, list) and len(values) < MAX_LEVEL:
        values.extend([False] * (MAX_LEVEL - len(values)))
        return True
    return False


def pad_filter(section):
    changed = 0
    if isinstance(section, dict):
        if pad_levels(section.get('selectedLevels')):
            changed += 1
        if 'level_%d' % STOCK_MAX_LEVEL in section:
            for level in extra_levels():
                if 'level_%d' % level not in section:
                    section['level_%d' % level] = False
                    changed += 1
    return changed


def patch_account_settings():
    import importlib
    module = importlib.import_module('account_helpers.AccountSettings')
    changed = 0
    pad_levels(getattr(module, 'DEFAULT_LEVELS_FILTERS', None))
    filters = module.DEFAULT_VALUES.get(module.KEY_FILTERS) or {}
    for section in filters.values():
        changed += pad_filter(section)
    owner = module.AccountSettings
    raw = owner.__dict__.get('getFilter')
    if isinstance(raw, staticmethod) and not _hooked(raw.__func__):
        original = raw.__func__

        def getFilter(name):
            result = original(name)
            try:
                pad_filter(result)
            except Exception:
                pass
            return result
        owner.getFilter = staticmethod(_mark(getFilter))
    return changed


def _used_bits(section):
    used = set(int(bit) for bit in section.masks.values())
    for offset in (getattr(section, 'offsets', None) or {}).values():
        mask = int(getattr(offset, 'mask', 0) or 0)
        used.update(bit for bit in range(FILTER_BITS) if mask >> bit & 1)
    return used


def patch_server_sections():
    from account_helpers.settings_core.ServerSettingsManager import ServerSettingsManager
    assigned = []
    for name in sorted(ServerSettingsManager.SECTIONS):
        section = ServerSettingsManager.SECTIONS[name]
        masks = getattr(section, 'masks', None)
        if not isinstance(masks, dict) or 'level_%d' % STOCK_MAX_LEVEL not in masks:
            continue
        for level in extra_levels():
            key = 'level_%d' % level
            if key not in masks:
                used = _used_bits(section)
                free = [bit for bit in [PREFERRED_BIT] + range(PREFERRED_BIT - 1, -1, -1) if bit not in used]
                if not free:
                    log('%s has no free bit for %s' % (name, key))
                    continue
                masks[key] = free[0]
            assigned.append('%s %s=%s' % (name, key, masks[key]))
    return assigned


def hook_catalog(descriptor_donation):
    catalog = descriptor_donation.vehicle_catalog
    if _hooked(catalog):
        return

    def vehicle_catalog(*args, **kwargs):
        rows = catalog(*args, **kwargs)
        if not isinstance(rows, list):
            return rows
        result = []
        clamped = []
        for row in rows:
            if isinstance(row, dict) and clamp_level(row.get('level')) != row.get('level'):
                clamped.append(str(row.get('name')))
                row = dict(row, level=clamp_level(row.get('level')))
            result.append(row)
        if clamped and not _state['catalog_logged']:
            _state['catalog_logged'] = True
            log('LAN server sees tier %d for: %s' % (STOCK_MAX_LEVEL, ', '.join(sorted(clamped))))
        return result
    descriptor_donation.vehicle_catalog = _mark(vehicle_catalog)


def arguments(function):
    code = getattr(function, '__code__', None)
    return tuple(code.co_varnames[:code.co_argcount]) if code is not None else ()


def tier_set(number, values, fallback):
    return set(int(number(value)) for value in (values or fallback) if 1 <= number(value) <= MAX_LEVEL)


def matchmaker_functions(planner):
    number = planner._number

    def choose_match_tiers(player_tier, mode_roll, side_roll=0.5, available_tiers=(), required_tiers=()):
        player_tier = max(1, min(MAX_LEVEL, int(number(player_tier, 1))))
        available = tier_set(number, available_tiers, all_levels())
        required = tier_set(number, required_tiers, ())
        required.add(player_tier)
        available.update(required)
        if max(required) - min(required) > 2:
            return tuple(sorted(required))
        if required.issubset(top_band()):
            return tuple(sorted(required.union(top_band().intersection(available))))
        preferred = 1 if number(mode_roll) < 0.28 else (2 if number(mode_roll) < 0.72 else 3)
        minimum = max(required) - min(required) + 1
        preferred = max(preferred, minimum)
        for width in range(preferred, minimum - 1, -1):
            windows = []
            for low in range(max(1, player_tier - width + 1), min(player_tier, MAX_LEVEL + 1 - width) + 1):
                window = tuple(range(low, low + width))
                if required.issubset(window) and set(window).issubset(available) and band_window(window):
                    windows.append(window)
            if windows:
                index = min(len(windows) - 1, int(max(0.0, min(1.0, number(side_roll))) * len(windows)))
                return windows[index]
        return tuple(sorted(required))

    def bot_match_tiers(player_tier, mode, mode_roll=0.5, side_roll=0.5, available_tiers=(), required_tiers=()):
        try:
            player_tier = max(1, min(MAX_LEVEL, int(player_tier)))
        except Exception:
            player_tier = 1
        available = set()
        for value in (available_tiers or all_levels()):
            try:
                value = int(value)
            except Exception:
                continue
            if 1 <= value <= MAX_LEVEL:
                available.add(value)
        available.add(player_tier)
        mode = planner.normalize_bot_tier_mode(mode)
        if mode == planner.BOT_TIER_MODE_RANDOM:
            return planner.choose_match_tiers(player_tier, mode_roll, side_roll, available, required_tiers)
        desired = {
            planner.BOT_TIER_MODE_SAME: (player_tier,),
            planner.BOT_TIER_MODE_MINUS2_0: (player_tier - 2, player_tier - 1, player_tier),
            planner.BOT_TIER_MODE_0_PLUS2: (player_tier, player_tier + 1, player_tier + 2),
            planner.BOT_TIER_MODE_MINUS1_0: (player_tier - 1, player_tier),
            planner.BOT_TIER_MODE_0_PLUS1: (player_tier, player_tier + 1),
            planner.BOT_TIER_MODE_MINUS1_PLUS1: (player_tier - 1, player_tier, player_tier + 1),
        }[mode]
        return tuple(value for value in desired if value in available)

    def vehicle_in_bot_tier_mode(player_tier, candidate_tier, mode):
        try:
            candidate_tier = int(candidate_tier)
        except Exception:
            return False
        if planner.normalize_bot_tier_mode(mode) == planner.BOT_TIER_MODE_RANDOM:
            return planner.vehicle_in_battle_tier_band(player_tier, candidate_tier)
        return candidate_tier in planner.bot_match_tiers(player_tier, mode, available_tiers=all_levels())

    return (('choose_match_tiers', choose_match_tiers,
             ('player_tier', 'mode_roll', 'side_roll', 'available_tiers', 'required_tiers')),
            ('bot_match_tiers', bot_match_tiers,
             ('player_tier', 'mode', 'mode_roll', 'side_roll', 'available_tiers', 'required_tiers')),
            ('vehicle_in_bot_tier_mode', vehicle_in_bot_tier_mode, ('player_tier', 'candidate_tier', 'mode')))


def class_window_function():
    def matching_tiers(candidates, needed, humans, proposed, random_mode, groups=(), slot_tiers=()):
        proposed = tuple(sorted(set(proposed)))
        needed = set(needed)
        if not needed and not groups and not slot_tiers:
            return proposed

        def covered(tiers):
            present = set(tag for level, tag in candidates if level in tiers)
            return (needed.issubset(present) and
                    all(set(group).intersection(present) for group in groups) and
                    all(set(levels).intersection(tiers) for levels in slot_tiers))
        if covered(proposed):
            return proposed
        if not random_mode:
            return None
        humans = set(humans)
        windows = []
        if humans and humans.issubset(top_band()):
            band = tuple(sorted(top_band()))
            return band if covered(band) else None
        for low in range(1, MAX_LEVEL + 1):
            for width in (1, 2, 3):
                window = tuple(range(low, min(MAX_LEVEL + 1, low + width)))
                if len(window) != width or not humans.issubset(window) or not band_window(window):
                    continue
                if covered(window):
                    windows.append(window)
        if not windows:
            return None
        return min(windows, key=lambda w: (abs(len(w) - len(proposed)), len(set(w) ^ set(proposed)), w))
    return matching_tiers


def replace_function(module, name, function, expected):
    original = getattr(module, name, None)
    if original is None:
        return '%s missing' % name
    if _hooked(original):
        return None
    if arguments(original) != expected:
        return '%s has other arguments %s' % (name, ', '.join(arguments(original)))
    setattr(module, name, _mark(function))
    return None


def hook_runtime(runtime):
    from gui.mods.offline_lan_0922.ai import planner
    from gui.mods.offline_lan_0922 import team_class_policy
    problems = []
    for name, function, expected in matchmaker_functions(planner):
        problem = replace_function(planner, name, function, expected)
        if problem:
            problems.append(problem)
    problem = replace_function(team_class_policy, 'matching_tiers', class_window_function(),
                               ('candidates', 'needed', 'humans', 'proposed', 'random_mode', 'groups', 'slot_tiers'))
    if problem:
        problems.append(problem)
    if problems:
        log('battle line-ups stay at tiers 1-%d where: %s' % (STOCK_MAX_LEVEL, '; '.join(problems)))
    else:
        log('battle line-ups cover tiers 1-%d, %d tiers apart at most, tiers %d-%d always together' % (
            MAX_LEVEL, int(getattr(planner, 'BATTLE_TIER_RADIUS', 2)), STOCK_MAX_LEVEL, MAX_LEVEL))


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
            log('battle line-ups not opened to tier XI: %s' % error)
        return module


def watch_runtime():
    runtime = sys.modules.get(RUNTIME_MODULE)
    if runtime is not None:
        hook_runtime(runtime)
        return
    if not any(isinstance(finder, RuntimeWatch) for finder in sys.meta_path):
        sys.meta_path.insert(0, RuntimeWatch(hook_runtime))


def hook_dossier_cache():
    from dossiers2.custom import cache

    def widen(data):
        if not isinstance(data, dict):
            return
        current = data.get('vehicles8p')
        for level in extra_levels():
            extra = (data.get('vehiclesByLevel') or {}).get(level)
            if extra and isinstance(current, (set, frozenset)) and not extra <= current:
                current = current | extra
                data['vehicles8p'] = current

    original = cache.buildCache
    if not _hooked(original):
        def buildCache(*args, **kwargs):
            result = original(*args, **kwargs)
            try:
                widen(getattr(cache, '_g_cache', None))
            except Exception:
                pass
            return result
        cache.buildCache = _mark(buildCache)
    widen(getattr(cache, '_g_cache', None))


def tier_rows(count, per_row):
    return (count + per_row - 1) // per_row


def store_extra():
    return (tier_rows(MAX_LEVEL, STORE_TIERS_PER_ROW) - tier_rows(STOCK_MAX_LEVEL, STORE_TIERS_PER_ROW)) * STORE_TILE_HEIGHT


def grow_menu(view, menu, extra):
    name = view.getName()
    if extra <= 0:
        return
    layout = sys.modules.get(STORE_LAYOUT_MODULE)
    base = getattr(layout, '_state', {}).get('base') if layout is not None else None
    if isinstance(base, dict):
        if name not in _state['grown']:
            if name in base:
                base[name] += extra
            else:
                base[name] = float(menu.height) + extra
            _state['grown'].add(name)
            layout.fit_menu(view)
    else:
        own = _state.setdefault('base', {}).setdefault(name, float(menu.height))
        if abs(float(menu.height) - (own + extra)) > 0.5:
            menu.height = own + extra
    log_once('menu:' + name, '%s filter menu grown by %d px for the tier XI row' % (name, extra))


def fit_store(view):
    if view._isDAAPIInited():
        grow_menu(view, view.flashObject.form.menu, store_extra())


def _wrap_store(owner, name):
    original = owner.__dict__[name]
    if _hooked(original):
        return

    def wrapped(view, *args, **kwargs):
        result = original(view, *args, **kwargs)
        try:
            fit_store(view)
        except Exception as error:
            log_once('fit', 'store filter menu left as it is: %s' % error)
        return result

    wrapped.__name__ = name
    setattr(owner, name, _mark(wrapped))


def hook_tips():
    from helpers import tips
    owner = tips._TipsCriteria
    original = owner.setLevel
    if _hooked(original):
        return 'already set'

    def setLevel(self, level):
        return original(self, clamp_level(level))
    owner.setLevel = _mark(setLevel)
    return 'capped at tier %d' % STOCK_MAX_LEVEL


class TopStockTier(object):
    __slots__ = ('_vehicle_type',)

    def __init__(self, vehicle_type):
        self._vehicle_type = vehicle_type

    def __getattr__(self, name):
        if name == 'level':
            return STOCK_MAX_LEVEL
        return getattr(self._vehicle_type, name)


def hook_customization():
    from items.components.c11n_components import VehicleFilter
    owner = VehicleFilter.FilterNode
    original = owner.matchVehicleType
    if _hooked(original):
        return 'already set'

    def matchVehicleType(self, vehicleType):
        level = getattr(vehicleType, 'level', 0)
        if level > STOCK_MAX_LEVEL and self.levels and level not in self.levels:
            return original(self, TopStockTier(vehicleType))
        return original(self, vehicleType)
    owner.matchVehicleType = _mark(matchVehicleType)
    return 'tier %d items open to tier %d' % (STOCK_MAX_LEVEL, MAX_LEVEL)


class PairedTraces(object):
    def __init__(self, inner):
        self.inner = inner
        self.fieldName = getattr(inner, 'fieldName', None)

    def __get__(self, instance, owner=None):
        return self.inner.__get__(instance, owner)

    def __set__(self, instance, value):
        if value is None:
            try:
                instance.extraVehicleTraces = None
            except Exception as error:
                log_once('traces-clear', 'second track marks not cleared: %s' % error)
        self.inner.__set__(instance, value)


def add_extra_traces(appearance, vehicle_filter, lod_link, assembler):
    chassis = getattr(getattr(appearance, 'typeDescriptor', None), 'chassis', None)
    offset = EXTRA_TRACES.get(getattr(chassis, 'name', None))
    if offset is None or appearance.vehicleTraces is None:
        return False
    config = chassis.traces
    textures = {}
    for kind_name, texture in assembler.DecalMap.g_instance.getTextureSet(config.textureSet).iteritems():
        if kind_name != 'bump':
            for kind in assembler.material_kinds.EFFECT_MATERIAL_IDS_BY_NAMES[kind_name]:
                textures[kind] = texture
    traces = assembler.Vehicular.VehicleTraces()
    traces.setTrackTraces(config.bufferPrefs, textures, offset, config.size)
    traces.setCompound(appearance.compoundModel)
    provider = appearance.flyingInfoProvider
    traces.setFlyingInfo(assembler.DataLinks.createBoolLink(provider, 'isLeftSideFlying'),
                         assembler.DataLinks.createBoolLink(provider, 'isRightSideFlying'))
    traces.setLodLink(lod_link)
    traces.setLodSettings(assembler.shared_components.LodSettings(config.lodDist, assembler.DEFAULT_MAX_LOD_PRIORITY))
    traces.setMovementInfo(vehicle_filter.movementInfo)
    appearance.extraVehicleTraces = traces
    kinds = getattr(appearance, TERRAIN_KINDS, None)
    if kinds:
        traces.setCurrTerrainMatKinds(kinds[0], kinds[1])
    log_once('traces-' + chassis.name, 'second track marks for %s at %.3f m' % (chassis.name, offset))
    return True


def hook_traces():
    from svarog_script.py_component_system import ComponentDescriptor
    from vehicle_systems import model_assembler
    from vehicle_systems.CompoundAppearance import CompoundAppearance
    if 'extraVehicleTraces' not in CompoundAppearance.__dict__:
        extra = ComponentDescriptor()
        extra.fieldName = EXTRA_TRACES_FIELD
        CompoundAppearance.extraVehicleTraces = extra
    main = CompoundAppearance.__dict__['vehicleTraces']
    if not isinstance(main, PairedTraces):
        CompoundAppearance.vehicleTraces = PairedTraces(main)
    terrain = CompoundAppearance.__dict__[TERRAIN_UPDATE]
    if not _hooked(terrain):
        def update_terrain(self, *args, **kwargs):
            result = terrain(self, *args, **kwargs)
            extra_traces = getattr(self, 'extraVehicleTraces', None)
            kinds = getattr(self, TERRAIN_KINDS, None)
            if extra_traces is not None and kinds:
                extra_traces.setCurrTerrainMatKinds(kinds[0], kinds[1])
            return result
        setattr(CompoundAppearance, TERRAIN_UPDATE, _mark(update_terrain))
    assemble = model_assembler.assembleVehicleTraces
    if not _hooked(assemble):
        def assembleVehicleTraces(appearance, vehicle_filter, lod_link, *args, **kwargs):
            result = assemble(appearance, vehicle_filter, lod_link, *args, **kwargs)
            try:
                add_extra_traces(appearance, vehicle_filter, lod_link, model_assembler)
            except Exception as error:
                log_once('traces-add', 'second track marks not added: %s' % error)
            return result
        model_assembler.assembleVehicleTraces = _mark(assembleVehicleTraces)
    return 'for %s' % ', '.join(sorted(EXTRA_TRACES))


def grants_path(store):
    path = getattr(store, '_path', None)
    return os.path.join(os.path.dirname(path), GRANTS_FILE) if path else None


def read_grants(path):
    if path in _state['grants']:
        return _state['grants'][path]
    done = set()
    if os.path.isfile(path):
        try:
            with open(path, 'rb') as handle:
                data = json.load(handle)
            done = set(int(value) for value in data.get('vehicles') or ())
        except Exception as error:
            log('%s unreadable, tier %d grants checked again: %s' % (GRANTS_FILE, MAX_LEVEL, error))
    _state['grants'][path] = done
    return done


def catch_up_grants(store, snapshot):
    addon = sys.modules.get(ADDON_MODULE)
    path = grants_path(store)
    degraded = getattr(store, 'restore_degraded', None)
    if addon is None or path is None or addon.career_save() or (callable(degraded) and degraded()):
        return
    from items import vehicles
    done = read_grants(path)
    pending = _state['grants_pending'].setdefault(path, set())
    given = []
    for record in snapshot.get('vehicles') or ():
        try:
            compact_descr = int(record['vehicleTypeCompactDescr'])
            vehicle_type = vehicles.getVehicleType(compact_descr)
        except Exception:
            continue
        if compact_descr in done or int(getattr(vehicle_type, 'level', 0) or 0) <= STOCK_MAX_LEVEL:
            continue
        if addon.grant_for_vehicle(snapshot, vehicles, compact_descr):
            given.append(getattr(vehicle_type, 'name', str(compact_descr)))
        pending.add(compact_descr)
    if given:
        store.mark_dirty()
        log('styles and items of tier %d given to tier %d tank(s) already in the garage: %s' % (
            STOCK_MAX_LEVEL, MAX_LEVEL, ', '.join(given)))


def remember_grants(store):
    path = grants_path(store)
    pending = _state['grants_pending'].pop(path, set())
    if path is None or not pending:
        return
    done = read_grants(path)
    if pending <= done:
        return
    done.update(pending)
    from gui.mods.offline_lan_0922 import config as port_config
    port_config.write_json(path, {'vehicles': sorted(done)})


def hook_grants():
    from gui.mods.offline_lan_0922.account_rpc import garage_store
    owner = garage_store.GarageStore
    apply = owner.apply
    write = owner._write_state
    if not _hooked(apply):
        def apply_saved(self, snapshot, *args, **kwargs):
            restored = apply(self, snapshot, *args, **kwargs)
            if restored:
                try:
                    catch_up_grants(self, snapshot)
                except Exception as error:
                    log('tier %d tanks already in the garage left as saved: %s' % (MAX_LEVEL, error))
            return restored
        owner.apply = _mark(apply_saved)
    if not _hooked(write):
        def write_state(self, payload, *args, **kwargs):
            written = write(self, payload, *args, **kwargs)
            if written:
                try:
                    remember_grants(self)
                except Exception as error:
                    log('tier %d grants not recorded: %s' % (MAX_LEVEL, error))
            return written
        owner._write_state = _mark(write_state)
    return 'once per tank, recorded in ' + GRANTS_FILE


def install_store_layout():
    from gui.Scaleform.daapi.view.meta.StoreComponentMeta import StoreComponentMeta
    _wrap_store(StoreComponentMeta, 'as_initFiltersDataS')
    _wrap_store(StoreComponentMeta, 'as_setFilterOptionsS')


class TopConstants(object):
    __slots__ = ('_constants', 'MAX_VEHICLE_LEVEL')

    def __init__(self, constants, top):
        self._constants = constants
        self.MAX_VEHICLE_LEVEL = top

    def __getattr__(self, name):
        return getattr(self._constants, name)


def patch_campaign_helper():
    import importlib
    module = importlib.import_module(CAMPAIGN_HELPER)
    shared = getattr(module, 'constants', None)
    old = getattr(shared, 'MAX_VEHICLE_LEVEL', None)
    if not isinstance(old, int):
        return 'no tier limit in %s' % CAMPAIGN_HELPER
    top = top_level()
    if old < top:
        module.constants = TopConstants(getattr(shared, '_constants', shared), top)
    return 'mission tank lists up to tier %d' % module.constants.MAX_VEHICLE_LEVEL


def install():
    global MAX_LEVEL
    if _state['installed']:
        return
    _state['installed'] = True
    MAX_LEVEL = top_level()
    steps = (('tier lists', lambda: '%d module(s)' % patch_level_lists()),
             ('lookup tables', lambda: ', '.join(patch_enums()) or 'already set'),
             ('filter defaults', lambda: '%d entr(ies)' % patch_account_settings()),
             ('server filter bits', lambda: ', '.join(patch_server_sections()) or 'none'),
             ('store tier row', install_store_layout),
             ('personal missions', patch_campaign_helper),
             ('dossier cache', hook_dossier_cache),
             ('battle loading tips', hook_tips),
             ('customization', hook_customization),
             ('garage grants', hook_grants),
             ('second track marks', hook_traces))
    parts = []
    for label, step in steps:
        try:
            outcome = step()
            parts.append('%s %s' % (label, outcome if outcome else 'ready'))
        except Exception as error:
            parts.append('%s not active (%s)' % (label, error))
    try:
        from gui.mods.offline_lan_0922 import descriptor_donation
        hook_catalog(descriptor_donation)
        parts.append('LAN catalog capped at tier %d' % STOCK_MAX_LEVEL)
    except Exception as error:
        parts.append('LAN catalog not capped (%s)' % error)
    try:
        watch_runtime()
    except Exception as error:
        parts.append('battle line-ups not opened to tier XI (%s)' % error)
    log('tier %d active: %s' % (MAX_LEVEL, '; '.join(parts)))


def init():
    try:
        install()
    except Exception as error:
        log('not active: %s' % error)


def fini():
    pass
