import binascii
import json
import math
import os
import struct
import sys
import types

TAG = '[Engine Updates] '
VERSION = '1.0'
PACKAGE = 'gui.mods.offline_lan_0922'
CONFIG_PATH = 'scripts/client/gui/mods/engine_updates.json'
MODE_ENV = 'OFFLINE_LAN_0922_CLIENT_MODE'
WORKER_MODE = 'simulation_worker'
DETAIL_ENV = 'WOT_OFFLINE_DIAGNOSTICS'
SPIKE_ENV = 'WOT_OFFLINE_SPIKE_PROFILE'
DIAGNOSTICS = PACKAGE + '.worker_diagnostics'
INPUT_DIAGNOSTICS = PACKAGE + '.native_input_diagnostics'
ENGINE_QUERY = PACKAGE + '.native_engine_query'
SENSOR = PACKAGE + '.destructibles_sensor'
COLLISION_FLAGS = PACKAGE + '.collision_flags'
BOT_RUNTIME = PACKAGE + '.bot_runtime'
LAST_MODULE = PACKAGE + '.battle_runtime'
SUPPORT_QUERIES = PACKAGE + '.support_queries'
PHYSICS = PACKAGE + '.vehicle_physics'
WATCHED = frozenset(PACKAGE + '.' + name for name in (
    'worker_diagnostics', 'native_input_diagnostics', 'native_engine_query', 'bot_runtime', 'battle_runtime',
    'ai.adapter', 'ai.driver', 'ai.local_height', 'ai.navigation', 'ai.traffic', 'battle_visibility',
    'bot_tactics_runtime', 'destructibles_sensor', 'native_control_core', 'native_destructibles', 'native_navigation',
    'native_navigation_query', 'native_weapons', 'native_world', 'spg_positions', 'vehicle_physics',
    'world_collision', 'native_motion_core', 'native_navigation_core', 'vehicle_control.geometry'))
DEFAULTS = {
    'diagnostic_fast_paths': True,
    'engine_query_fast_ray': True,
    'worker_priority': False,
    'far_bot_planning': 'off',
    'shot_lane_pairs': 16,
    'max_frame_rate': 0,
    'own_tank_fast_ground': True,
}
PLANNING_MODES = ('off', 'overload', 'always')
STOCK_LANE_PAIRS = 16
MIN_FRAME_RATE = 30
MAX_FRAME_RATE = 1000
MAX_LANE_PAIRS = 64
OVERLOAD_ON = 0.75
OVERLOAD_OFF = 0.50
OVERLOAD_WEIGHT = 0.1
ABOVE_NORMAL_PRIORITY_CLASS = 0x8000
RAY_SLOT = 7
RAY_SCOPE_LIMIT = 256
REVISION_NAME = 'g_offh_destr_spatial_revision'
EXPECTED = {
    'observed': '7842f5fc',
    'timed': '48869388',
    'detailed_observed': 'f32446da',
    'current': 'd8489420',
    'count': '4fa225de',
    'observed_call': '082cb74d',
    'observed_ray': 'f19b5a1b',
    'begin_frame': 'db184f4a',
    'detailed_enabled': 'ae6e16fb',
    'query_init': '901f95ec',
    'query_ray': '4e62f50c',
    'query_live': 'ebf2e721',
    'query_remember': '0d7766d4',
    'spatial_revision': '35aefa8a',
    'planning_detail_tier': '60466432',
    'detail_tier': 'eee97dfe',
    'lane_budget': '8995523c',
    'ground_y': 'ddeb51ed',
    'ground_y_impl': 'ae730366',
    'collide_down': '33f2ce87',
    'stack_ground_hit': 'c2b5b1ca',
    'stack_ground_hit_impl': 'a6f0d1a4',
    'support_get': '45341666',
    'support_call': '25f61a52',
    'support_count': 'c8d07d30',
}
_state = {
    'config': None, 'role': None, 'loading': set(), 'done': set(), 'logged': set(), 'restore': [],
    'stripped': False, 'ray_classes': [], 'failures': {}, 'overloaded': False, 'slice': None,
    'tier_calls': 0, 'tier_reduced': 0, 'fast_rays': 0, 'strip_totals': [0, 0, 0], 'fast_ground': 0,
}
_NOTHING = {}


def log(text):
    try:
        sys.stdout.write(TAG + text + '\n')
    except Exception:
        pass


def log_once(key, text):
    if key in _state['logged']:
        return
    _state['logged'].add(key)
    log(text)


def role():
    if _state['role'] is None:
        mode = (os.environ.get(MODE_ENV) or '').strip()
        _state['role'] = 'worker' if mode == WORKER_MODE else 'player'
    return _state['role']


def _config_blob():
    try:
        import ResMgr
        section = ResMgr.openSection(CONFIG_PATH)
        data = getattr(section, 'asBinary', None) if section is not None else None
        if data:
            return str(data)
    except Exception:
        pass
    base = os.path.join(os.getcwd(), 'res_mods')
    if os.path.isdir(base):
        for version in sorted(os.listdir(base), reverse=True):
            path = os.path.join(base, version, *CONFIG_PATH.split('/'))
            if os.path.isfile(path):
                with open(path, 'rb') as handle:
                    return handle.read()
    return None


def clean_config(raw):
    config = dict(DEFAULTS)
    notes = []
    if not isinstance(raw, dict):
        return config, ['settings are not a table, defaults used']
    for name in ('diagnostic_fast_paths', 'engine_query_fast_ray', 'worker_priority', 'own_tank_fast_ground'):
        if name in raw:
            if isinstance(raw[name], bool):
                config[name] = raw[name]
            else:
                notes.append('%s must be true or false, default used' % name)
    if 'far_bot_planning' in raw:
        value = raw['far_bot_planning']
        if value is False:
            value = 'off'
        if value is True:
            value = 'always'
        if value in PLANNING_MODES:
            config['far_bot_planning'] = str(value)
        else:
            notes.append('far_bot_planning must be off, overload or always, default used')
    if 'shot_lane_pairs' in raw:
        value = raw['shot_lane_pairs']
        if isinstance(value, int) and not isinstance(value, bool) and STOCK_LANE_PAIRS <= value <= MAX_LANE_PAIRS:
            config['shot_lane_pairs'] = int(value)
        else:
            notes.append('shot_lane_pairs must be a whole number from %d to %d, default used'
                         % (STOCK_LANE_PAIRS, MAX_LANE_PAIRS))
    if 'max_frame_rate' in raw:
        value = raw['max_frame_rate']
        if isinstance(value, int) and not isinstance(value, bool) and (value == 0 or MIN_FRAME_RATE <= value <= MAX_FRAME_RATE):
            config['max_frame_rate'] = int(value)
        else:
            notes.append('max_frame_rate must be 0 or a whole number from %d to %d, default used'
                         % (MIN_FRAME_RATE, MAX_FRAME_RATE))
    return config, notes


def load_config():
    if _state['config'] is not None:
        return _state['config']
    notes = []
    raw = {}
    try:
        blob = _config_blob()
        if blob is None:
            notes.append('engine_updates.json not found, defaults used')
        else:
            if blob[:3] == '\xef\xbb\xbf':
                blob = blob[3:]
            raw = json.loads(blob)
    except Exception as error:
        notes.append('engine_updates.json could not be read (%s), defaults used' % error)
        raw = {}
    config, more = clean_config(raw)
    _state['config'] = config
    for note in notes + more:
        log(note)
    return config


def fingerprint(function):
    function = getattr(function, '__func__', function)
    code = getattr(function, 'func_code', None)
    if code is None:
        return None
    value = [0]

    def feed(text):
        value[0] = binascii.crc32(text, value[0])

    def walk(item):
        feed(item.co_code)
        feed(repr((item.co_argcount, item.co_flags & 0x0c, item.co_names, item.co_varnames, item.co_freevars)))
        for const in item.co_consts:
            if isinstance(const, types.CodeType):
                walk(const)
            else:
                feed(repr(const))

    walk(code)
    return '%08x' % (value[0] & 0xffffffff)


def known(name, function):
    try:
        return fingerprint(function) == EXPECTED[name]
    except Exception:
        return False


def unknown(pairs):
    return [name for name, function in pairs if not known(name, function)]


def note_failure(name, error):
    failures = _state['failures']
    failures[name] = failures.get(name, 0) + 1
    if failures[name] == 1:
        log('%s: the offline mod\'s own code is used after an error (%s: %s)' % (name, type(error).__name__, error))


def remember(owner, name, value):
    _state['restore'].append((owner, name, value))


def set_attribute(owner, name, value):
    if isinstance(owner, dict):
        remember(owner, name, owner.get(name, _NOTHING))
        owner[name] = value
        return
    remember(owner, name, owner.__dict__.get(name, _NOTHING))
    setattr(owner, name, value)


def restore_all():
    restored = 0
    for owner, name, value in reversed(_state['restore']):
        try:
            if isinstance(owner, dict):
                if value is _NOTHING:
                    owner.pop(name, None)
                else:
                    owner[name] = value
            elif value is _NOTHING:
                delattr(owner, name)
            else:
                setattr(owner, name, value)
            restored += 1
        except Exception:
            pass
    del _state['restore'][:]
    _state['done'].clear()
    _state['stripped'] = False
    _state['strip_totals'] = [0, 0, 0]
    _state.pop('aliases', None)
    del _state['ray_classes'][:]
    return restored


def package_modules():
    prefix = PACKAGE + '.'
    found = []
    for name, module in list(sys.modules.items()):
        if module is None or not (name == PACKAGE or name.startswith(prefix)):
            continue
        if name in _state['loading']:
            continue
        if isinstance(getattr(module, '__dict__', None), dict):
            found.append((name, module))
    return sorted(found)


def wrapper_codes(diagnostics):
    def sample(*args, **kwargs):
        return None
    codes = {}
    for maker, cell in ((diagnostics.observed, 'function'), (diagnostics.detailed_observed, 'function'),
                        (diagnostics.timed, 'method')):
        wrapped = maker('engine_updates.sample')(sample)
        names = wrapped.func_code.co_freevars
        if cell not in names or wrapped.func_closure[names.index(cell)].cell_contents is not sample:
            raise ValueError('a diagnostic wrapper has another shape')
        codes[wrapped.func_code] = cell
    return codes


def unwrapped(function, codes):
    seen = 0
    while isinstance(function, types.FunctionType) and function.func_code in codes and seen < 8:
        names = function.func_code.co_freevars
        function = function.func_closure[names.index(codes[function.func_code])].cell_contents
        seen += 1
    return function, seen


def strip_namespace(owner, namespace, codes):
    changed = 0
    for name, value in list(namespace.items()):
        kind = None
        target = value
        if isinstance(value, staticmethod):
            kind, target = staticmethod, value.__func__
        elif isinstance(value, classmethod):
            kind, target = classmethod, value.__func__
        if not isinstance(target, types.FunctionType) or target.func_code not in codes:
            continue
        original, depth = unwrapped(target, codes)
        if not depth or not callable(original):
            continue
        replacement = kind(original) if kind is not None else original
        remember(owner, name, value)
        setattr(owner, name, replacement)
        changed += 1
    return changed


def quiet_count(name, value=1):
    return None


def quiet_current():
    return None


def direct_call(stage, function, *args, **kwargs):
    return function(*args, **kwargs)


def direct_ray(stage, function, space, start, end, *args):
    return function(space, start, end, *args)


def never_begin(self, frame, now, trigger=None):
    return False


def never_detailed():
    return False


def diagnostics_wanted():
    return os.environ.get(DETAIL_ENV) == '1' or os.environ.get(SPIKE_ENV) == '1'


def strip_modules(diagnostics, inputs):
    codes = wrapper_codes(diagnostics)
    swapped = _state.get('aliases')
    if swapped is None:
        swapped = _state['aliases'] = dict((id(old), (old, new)) for old, new in (
            (diagnostics.count, quiet_count), (diagnostics.observed_call, direct_call),
            (diagnostics.observed_ray, direct_ray), (diagnostics.current, quiet_current),
            (inputs.detailed_enabled, never_detailed)))
    totals = {'wrappers': 0, 'aliases': 0, 'modules': 0}
    for name, module in package_modules():
        if module is diagnostics or module is inputs:
            continue
        namespace = module.__dict__
        before = totals['wrappers'] + totals['aliases']
        totals['wrappers'] += strip_namespace(module, namespace, codes)
        for attribute, value in list(namespace.items()):
            if isinstance(value, (type, types.ClassType)) and getattr(value, '__module__', None) == name:
                totals['wrappers'] += strip_namespace(value, vars(value), codes)
            elif isinstance(value, types.FunctionType):
                pair = swapped.get(id(value))
                if pair is not None and pair[0] is value:
                    remember(module, attribute, value)
                    setattr(module, attribute, pair[1])
                    totals['aliases'] += 1
        if totals['wrappers'] + totals['aliases'] > before:
            _state['done'].add(name)
    totals['modules'] = len(_state['done'])
    return totals


def install_diagnostic_fast_paths(final=False):
    config = load_config()
    if not config['diagnostic_fast_paths'] or _state.get('diagnostics_refused'):
        return
    diagnostics = sys.modules.get(DIAGNOSTICS)
    if diagnostics is None or DIAGNOSTICS in _state['loading'] or INPUT_DIAGNOSTICS in _state['loading']:
        return
    inputs = sys.modules.get(INPUT_DIAGNOSTICS)
    if inputs is None:
        import importlib
        inputs = importlib.import_module(INPUT_DIAGNOSTICS)
    if not _state['stripped']:
        if diagnostics_wanted():
            _state['diagnostics_refused'] = True
            log_once('diagnostics wanted', 'diagnostic fast paths not active: the launcher asked for detailed diagnostics')
            return
        changed = unknown((
            ('observed', diagnostics.observed), ('timed', diagnostics.timed),
            ('detailed_observed', diagnostics.detailed_observed), ('current', diagnostics.current),
            ('count', diagnostics.count), ('observed_call', diagnostics.observed_call),
            ('observed_ray', diagnostics.observed_ray),
            ('begin_frame', diagnostics.WorkerCombatDiagnostics.__dict__['begin_frame']),
            ('detailed_enabled', inputs.detailed_enabled)))
        if changed:
            _state['diagnostics_refused'] = True
            log_once('diagnostics changed', 'diagnostic fast paths not active: this offline mod version has other '
                     'diagnostic code (%s)' % ', '.join(changed))
            return
        if role() == 'worker':
            set_attribute(diagnostics.WorkerCombatDiagnostics, 'begin_frame', never_begin)
        _state['stripped'] = True
    totals = strip_modules(diagnostics, inputs)
    done = _state['strip_totals'] = [_state['strip_totals'][0] + totals['wrappers'],
                                     _state['strip_totals'][1] + totals['aliases'], totals['modules']]
    if (totals['wrappers'] or totals['aliases']) and (final or not _state.get('strip_logged')):
        _state['strip_logged'] = True
        log('diagnostic fast paths active in the %s: %d timing wrappers and %d counter hooks bypassed in %d modules '
            'so far%s' % (role(), done[0], done[1], done[2],
                          ', combat capture of the worker off' if role() == 'worker' else ''))


def make_fast_ray(query, sensor, vehicle_flags, thread_ident):
    owner = query.owner
    avatar = query._avatar
    runtime = query._runtime
    space = query._space
    generation = query._generation
    bots = query._bots
    round_id = query._round
    thread = query._thread
    native_ray = query._native_ray
    skip_flags = query._skip_flags
    shared = skip_flags == vehicle_flags
    scopes = query._ray_scopes
    unavailable = query.unavailable
    keep = query._remember
    original = query._ray
    sensor_globals = sensor.__dict__
    pack = struct.pack
    limit = RAY_SCOPE_LIMIT
    name = REVISION_NAME

    def fast_ray(start, end, collision_filter, ground):
        try:
            if (thread_ident() != thread or owner._avatar is not avatar or owner._runtime is not runtime or
                    avatar.spaceID != space or owner._generation != generation or owner._bots is not bots or
                    (None if bots is None else bots.round_id) != round_id):
                return original(start, end, collision_filter, ground)
            key = None
            if collision_filter is None and shared and scopes:
                scope = scopes[-1]
                revision = int(sensor_globals.get(name, 0))
                key = (pack('6d', start.x, start.y, start.z, end.x, end.y, end.z), bool(ground), revision)
                if key in scope:
                    return scope[key]
        except Exception:
            return original(start, end, collision_filter, ground)
        try:
            if collision_filter is None:
                result = native_ray(space, start, end, skip_flags)
            else:
                result = native_ray(space, start, end, skip_flags, collision_filter)
            if (thread_ident() != thread or owner._avatar is not avatar or owner._runtime is not runtime or
                    avatar.spaceID != space or owner._generation != generation or owner._bots is not bots or
                    (None if bots is None else bots.round_id) != round_id):
                raise RuntimeError('Native engine query owner changed')
            if key is not None and revision == int(sensor_globals.get(name, 0)):
                if len(scope) >= limit:
                    scope.clear()
                scope[key] = result
            return result
        except (AttributeError, IndexError, TypeError, ValueError) as error:
            return unavailable if ground else keep(error)
        except Exception as error:
            return keep(error)

    return fast_ray


def install_fast_ray():
    config = load_config()
    if not config['engine_query_fast_ray'] or _state.get('ray_refused'):
        return
    module = sys.modules.get(ENGINE_QUERY)
    if module is None or ENGINE_QUERY in _state['loading'] or ENGINE_QUERY in _state['ray_classes']:
        return
    if not _state['stripped']:
        if not config['diagnostic_fast_paths'] or _state.get('diagnostics_refused'):
            _state['ray_refused'] = True
            log_once('ray needs strip', 'fast engine rays not active: they need the diagnostic fast paths')
        return
    sensor = sys.modules.get(SENSOR)
    flags = sys.modules.get(COLLISION_FLAGS)
    if sensor is None or flags is None or SENSOR in _state['loading']:
        return
    query_class = module.EngineQuery
    changed = unknown((
        ('query_init', query_class.__dict__['__init__']), ('query_ray', query_class.__dict__['_ray']),
        ('query_live', query_class.__dict__['_live']), ('query_remember', query_class.__dict__['_remember']),
        ('spatial_revision', sensor._spatial_revision_1513)))
    if changed or module.VEHICLE_SKIP_FLAGS is not flags.VEHICLE_SKIP_FLAGS:
        _state['ray_refused'] = True
        log_once('ray changed', 'fast engine rays not active: this offline mod version has other ray code (%s)'
                 % ', '.join(changed or ['skip flags']))
        return
    original_init = query_class.__dict__['__init__']
    vehicle_flags = flags.VEHICLE_SKIP_FLAGS
    thread_ident = module._thread_ident

    def init_with_fast_ray(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            capabilities = self.capabilities
            slot = capabilities[RAY_SLOT]
            if getattr(slot, '__self__', None) is self and getattr(slot, '__func__', None) is query_class.__dict__['_ray']:
                fast = make_fast_ray(self, sensor, vehicle_flags, thread_ident)
                self.capabilities = capabilities[:RAY_SLOT] + (fast,) + capabilities[RAY_SLOT + 1:]
                _state['fast_rays'] += 1
        except Exception as error:
            note_failure('fast engine rays', error)

    set_attribute(query_class, '__init__', init_with_fast_ray)
    _state['ray_classes'].append(ENGINE_QUERY)
    log('fast engine rays active in the %s: the ray callback of every new engine query skips repeated owner '
        'checks and diagnostics' % role())


def planning_tier(positions, x, z, near_squared, far_squared):
    nearest = None
    for point in positions:
        dx = x - point[0]
        dz = z - point[2]
        distance = dx * dx + dz * dz
        if nearest is None or distance < nearest:
            nearest = distance
    if nearest is None or nearest <= near_squared:
        return 0
    if nearest <= far_squared:
        return 1
    return 2


def install_far_bot_planning():
    config = load_config()
    mode = config['far_bot_planning']
    if mode == 'off' or role() != 'worker' or _state.get('planning_done'):
        return
    module = sys.modules.get(BOT_RUNTIME)
    if module is None or BOT_RUNTIME in _state['loading']:
        return
    _state['planning_done'] = True
    runtime_class = module.BotRuntime
    changed = unknown((('planning_detail_tier', runtime_class.__dict__['_planning_detail_tier']),
                       ('detail_tier', runtime_class.__dict__['_detail_tier'])))
    if changed:
        log('far bot planning not active: this offline mod version has other planning code (%s)' % ', '.join(changed))
        return
    original_tier = runtime_class.__dict__['_planning_detail_tier']
    original_update = runtime_class.__dict__['update']
    near_squared = float(module.DETAIL_NEAR_METRES) ** 2
    far_squared = float(module.DETAIL_FAR_METRES) ** 2
    always = mode == 'always'

    def tier_by_humans(self, state):
        try:
            if self._camera_position is None and (always or _state['overloaded']):
                positions = self._planning_positions
                if positions:
                    _state['tier_calls'] += 1
                    result = planning_tier(positions, state.get('x', 0.0), state.get('z', 0.0),
                                           near_squared, far_squared)
                    if result:
                        _state['tier_reduced'] += 1
                    return result
        except Exception as error:
            note_failure('far bot planning', error)
        return original_tier(self, state)

    def update_with_load(self, *args, **kwargs):
        clock = self._control_clock
        started = clock()
        result = original_update(self, *args, **kwargs)
        try:
            if self._last_update_control_steps > 0:
                spent = clock() - started
                period = float(self._control_seconds)
                average = _state['slice']
                average = spent if average is None else average + (spent - average) * OVERLOAD_WEIGHT
                _state['slice'] = average
                if period > 0.0:
                    if not _state['overloaded'] and average >= period * OVERLOAD_ON:
                        _state['overloaded'] = True
                        log('far bot planning: bot control takes %.0f ms of every %.0f ms, bots far from every '
                            'player now plan less often' % (average * 1000.0, period * 1000.0))
                    elif _state['overloaded'] and average <= period * OVERLOAD_OFF:
                        _state['overloaded'] = False
                        log('far bot planning: bot control is back to %.0f ms, every bot plans at the full rate'
                            % (average * 1000.0))
        except Exception as error:
            note_failure('far bot planning load meter', error)
        return result

    set_attribute(runtime_class, '_planning_detail_tier', tier_by_humans)
    if not always:
        set_attribute(runtime_class, 'update', update_with_load)
    log('far bot planning active in the worker (%s): bots beyond %.0f m of every player plan every %.2f s, beyond '
        '%.0f m every %.2f s, the others every %.2f s as before'
        % ('always' if always else 'only while bot control is overloaded', module.DETAIL_NEAR_METRES,
           module.DECISION_SECONDS * module.DECISION_TIER_FACTOR[1], module.DETAIL_FAR_METRES,
           module.DECISION_SECONDS * module.DECISION_TIER_FACTOR[2], module.DECISION_SECONDS))


def install_lane_pairs():
    config = load_config()
    pairs = config['shot_lane_pairs']
    if pairs == STOCK_LANE_PAIRS or role() != 'worker' or _state.get('lane_done'):
        return
    module = sys.modules.get(BOT_RUNTIME)
    if module is None or BOT_RUNTIME in _state['loading']:
        return
    _state['lane_done'] = True
    runtime_class = module.BotRuntime
    if (getattr(module, 'MAX_WORKER_SHOT_LANE_PAIRS_PER_FRAME', None) != STOCK_LANE_PAIRS or
            not known('lane_budget', runtime_class.__dict__['_supplemental_shot_lane_budget'])):
        log('shot lane pairs unchanged: this offline mod version has another lane budget')
        return
    set_attribute(module, 'MAX_WORKER_SHOT_LANE_PAIRS_PER_FRAME', pairs)
    log('shot lane pairs active in the worker: %d bot-to-target firing lanes checked per control step instead of %d'
        % (pairs, STOCK_LANE_PAIRS))


def install_worker_priority():
    config = load_config()
    if not config['worker_priority'] or role() != 'worker' or _state.get('priority_done'):
        return
    _state['priority_done'] = True
    try:
        import ctypes
        kernel = ctypes.windll.kernel32
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.GetPriorityClass.argtypes = [ctypes.c_void_p]
        kernel.GetPriorityClass.restype = ctypes.c_ulong
        kernel.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        process = kernel.GetCurrentProcess()
        before = kernel.GetPriorityClass(process)
        if before in (0x80, 0x100):
            log('worker priority unchanged: the process already runs at a higher class (0x%x)' % before)
            return
        if not kernel.SetPriorityClass(process, ABOVE_NORMAL_PRIORITY_CLASS):
            log('worker priority unchanged: Windows refused the change')
            return
        log('worker priority active: the hidden simulation process runs above normal (was 0x%x, now 0x%x)'
            % (before, kernel.GetPriorityClass(process)))
    except Exception as error:
        log('worker priority unchanged (%s)' % error)


def install_frame_limit():
    config = load_config()
    limit = config['max_frame_rate']
    if not limit or role() != 'player' or _state.get('frame_limit_done'):
        return
    _state['frame_limit_done'] = True
    try:
        import BigWorld
        setter = getattr(BigWorld, 'wg_setMaxFrameRate', None)
        if setter is None:
            log('frame limit unchanged: this client has no wg_setMaxFrameRate')
            return
        setter(limit)
        log('frame limit active: the game may draw up to %d frames a second (the client ships with 120)' % limit)
    except Exception as error:
        log('frame limit unchanged (%s)' % error)


def make_fast_ground(original, empty, allowed, error_text):
    sqrt = math.sqrt
    malformed = (AttributeError, IndexError, TypeError, ValueError, OverflowError)

    def fast_ground(self, x, z, minimum_y, maximum_y, flat_maximum_y=None, prepared_filter=None):
        context = self._stack_context
        sensor = self._destructibles
        if not context or sensor is None or prepared_filter is None or context.get('candidates', True):
            return original(self, x, z, minimum_y, maximum_y, flat_maximum_y, prepared_filter)
        batch = context.get('queries')
        revision = sensor._spatial_revision_1513
        if batch is None or revision is None:
            return original(self, x, z, minimum_y, maximum_y, flat_maximum_y, prepared_filter)
        references = batch.references
        references.append(prepared_filter)
        key = (x, z, minimum_y, maximum_y, flat_maximum_y, id(prepared_filter), revision())
        calls = batch.calls
        get = calls.get
        caches = batch.cache
        cache = caches.get('suspension_column')
        if cache is None:
            cache = caches['suspension_column'] = {}
        if key in cache:
            calls['suspension_column_cache_hit'] = get('suspension_column_cache_hit', 0) + 1
            height, layers = cache[key]
            self._suspension_ground_probe_layers = layers
            return height
        calls['suspension_column_cache_miss'] = get('suspension_column_cache_miss', 0) + 1
        calls['suspension_column'] = get('suspension_column', 0) + 1
        self._suspension_ground_probe_layers = layers = ()
        low = float(minimum_y)
        high = float(maximum_y)
        if high < low:
            low, high = high, low
        ground_filter = None if prepared_filter is empty else prepared_filter
        filter_id = id(ground_filter)
        height = None
        start_y = high
        for unused_layer in (0, 1, 2):
            try:
                start = self._vector((x, start_y, z))
                end = self._vector((x, low, z))
                calls['support_ray'] = get('support_ray', 0) + 1
                references.append(ground_filter)
                terrain = caches.get('terrain')
                if terrain is None:
                    terrain = caches['terrain'] = {}
                ray = ((start[0], start[1], start[2]), (end[0], end[1], end[2]), filter_id)
                if ray in terrain:
                    calls['terrain_cache_hit'] = get('terrain_cache_hit', 0) + 1
                    hit = terrain[ray]
                else:
                    calls['terrain_cache_miss'] = get('terrain_cache_miss', 0) + 1
                    calls['terrain'] = get('terrain', 0) + 1
                    hit = terrain[ray] = self._collide_static_down(start, end, ground_filter)
                calls['roof_stage'] = get('roof_stage', 0) + 1
            except Exception as error:
                raise RuntimeError('native suspension ground query failed: %s' % error_text(error))
            if hit is None:
                break
            try:
                level = float(hit[0].y)
                normal = hit[1]
                normal_x = float(normal.x)
                normal_y = float(normal.y)
                normal_z = float(normal.z)
                length = sqrt(normal_x * normal_x + normal_y * normal_y + normal_z * normal_z)
            except malformed as error:
                raise RuntimeError('native suspension ground hit is malformed: %s' % error_text(error))
            if level - level != 0.0 or length - length != 0.0 or length <= 0.000001:
                raise RuntimeError('native suspension ground hit is malformed')
            normal_y /= length
            if not low - 0.01 <= level <= high + 0.01:
                verdict = 'outside_band'
            elif normal_y <= 0.5:
                verdict = 'underside_or_wall'
            elif not allowed(level, normal_y, flat_maximum_y):
                verdict = 'above_flat_limit'
            else:
                verdict = 'support'
            self._suspension_ground_probe_layers = layers = layers + ((level, normal_y, verdict),)
            if verdict == 'support':
                height = level
                break
            next_y = level - 0.02
            if next_y <= low + 0.01 or next_y >= start_y:
                break
            start_y = next_y
        cache[key] = (height, layers)
        _state['fast_ground'] += 1
        return height

    return fast_ground


def install_fast_ground():
    config = load_config()
    if not config['own_tank_fast_ground'] or _state.get('ground_done'):
        return
    module = sys.modules.get(LAST_MODULE)
    if module is None or LAST_MODULE in _state['loading']:
        return
    _state['ground_done'] = True
    queries = sys.modules.get(SUPPORT_QUERIES)
    if queries is None:
        import importlib
        queries = importlib.import_module(SUPPORT_QUERIES)
    physics = sys.modules.get(PHYSICS)
    runtime_class = module.BattleRuntime
    methods = runtime_class.__dict__
    batch = queries.SupportQueries.__dict__
    changed = unknown((
        ('ground_y', methods['_suspension_ground_y']), ('ground_y_impl', methods['_suspension_ground_y_impl']),
        ('collide_down', methods['_collide_down']), ('stack_ground_hit', methods['_stack_ground_hit']),
        ('stack_ground_hit_impl', methods['_stack_ground_hit_impl']), ('support_get', batch['get']),
        ('support_call', batch['call']), ('support_count', batch['count'])))
    if (changed or physics is None or not hasattr(module, '_EMPTY_GROUND_FILTER') or
            not callable(getattr(module, '_error_text', None))):
        log('own tank ground probes unchanged: this offline mod version has other ground code (%s)'
            % (', '.join(changed) or 'support rule missing'))
        return
    set_attribute(runtime_class, '_suspension_ground_y', make_fast_ground(
        methods['_suspension_ground_y'], module._EMPTY_GROUND_FILTER, physics.suspension_support_allowed,
        module._error_text))
    log('own tank ground probes active: each suspension probe goes to the engine through one function instead of nine')


STEPS = (
    ('diagnostic fast paths', install_diagnostic_fast_paths),
    ('fast engine rays', install_fast_ray),
    ('far bot planning', install_far_bot_planning),
    ('shot lane pairs', install_lane_pairs),
    ('own tank ground probes', install_fast_ground),
)


def apply_loaded(final=False):
    for label, step in STEPS:
        try:
            if step is install_diagnostic_fast_paths:
                step(final)
            else:
                step()
        except Exception as error:
            note_failure(label, error)


class ModuleWatch(object):

    def find_module(self, fullname, path=None):
        if fullname in WATCHED and fullname not in _state['loading'] and fullname not in sys.modules:
            return self
        return None

    def load_module(self, fullname):
        import importlib
        _state['loading'].add(fullname)
        try:
            module = importlib.import_module(fullname)
        finally:
            _state['loading'].discard(fullname)
        apply_loaded(fullname == LAST_MODULE)
        return module


def install():
    if _state.get('installed'):
        return
    _state['installed'] = True
    config = load_config()
    log('version %s in the %s: %s' % (VERSION, role(), ', '.join(
        '%s=%s' % (name, str(config[name]).lower() if isinstance(config[name], bool) else config[name])
        for name in sorted(config))))
    install_worker_priority()
    install_frame_limit()
    if not any(isinstance(finder, ModuleWatch) for finder in sys.meta_path):
        sys.meta_path.insert(0, ModuleWatch())
    apply_loaded()


def init():
    try:
        install()
    except Exception as error:
        log('not active: %s' % error)


def fini():
    pass
