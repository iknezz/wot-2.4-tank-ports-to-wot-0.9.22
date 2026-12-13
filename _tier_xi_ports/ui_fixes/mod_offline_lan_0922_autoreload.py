import json
import os
import sys
import weakref

TAG = '[Autoreload] '
MARK = '_autoreload_hook'
DATA_DIR = 'scripts/client/gui/mods/ported_guns'
RUNTIME_MODULE = 'gui.mods.offline_lan_0922.battle_runtime'
GUN_MODULE = 'gui.mods.offline_lan_0922.gun_mechanics'
SPEC = '_arSpec'
LEFT = '_arLeft'
TOTAL = '_arTotal'
LIVE = '_arLive'
BOOST = '_arBoost'
STEP = 1.0e-6
SAME = 1.0e-9
SUM_TOLERANCE = 0.02
LABEL_FONT = 'default_small.font'
LABEL_COLOUR = (255, 214, 92, 255)
LABEL_FULL_COLOUR = (150, 230, 120, 255)
LABEL_PERIOD = 0.1
LABEL_IDLE_PERIOD = 0.5
LABEL_OFFSET = (0.04, -0.07)
LABEL_LIMIT = 0.95
_state = {'installed': False, 'data': None, 'gun': None, 'reported': set(), 'label': None, 'pumping': False}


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


def _field(value, name, default=None):
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def vehicle_name(descriptor):
    return str(getattr(descriptor, 'name', None) or '').split(':')[-1]


def _resmgr_blobs():
    blobs = {}
    import ResMgr
    folder = ResMgr.openSection(DATA_DIR)
    if folder is None:
        return blobs
    for name in list(folder.keys()):
        if not name.lower().endswith('.json'):
            continue
        section = ResMgr.openSection(DATA_DIR + '/' + name)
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
        folder = os.path.join(base, version, *DATA_DIR.split('/'))
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if name.lower().endswith('.json'):
                with open(os.path.join(folder, name), 'rb') as handle:
                    blobs[name] = handle.read()
        if blobs:
            break
    return blobs


def normalize(raw):
    times = [float(value) for value in raw['times']]
    clip = int(raw['clip'])
    if clip < 1 or len(times) != clip or min(times) <= 0.0:
        raise ValueError('%d shells with %d load times' % (clip, len(times)))
    spec = {'times': times, 'clip': clip, 'reload': float(raw['reload']),
            'loads': [times[clip - 1 - count] for count in range(clip)],
            'revert': max(0.0, min(1.0, float(raw.get('revert', 1.0)))), 'boost': None,
            'source': str(raw.get('source', ''))}
    boost = raw.get('boost')
    if boost:
        fraction = float(boost['fraction'])
        if 0.0 < fraction < 1.0:
            spec['boost'] = {'start': max(0.0, float(boost['start'])),
                             'residue': max(0.0, float(boost['residue'])), 'fraction': fraction}
    return spec


def load_data():
    if _state['data'] is not None:
        return _state['data']
    blobs = {}
    try:
        blobs = _resmgr_blobs()
    except Exception as error:
        log('data folder not read through ResMgr: %s' % error)
    if not blobs:
        blobs = _disk_blobs()
    table = {}
    for name in sorted(blobs):
        try:
            document = json.loads(blobs[name])
        except Exception as error:
            log('%s is not valid JSON: %s' % (name, error))
            continue
        for vehicle, guns in sorted((document.get('autoreload') or {}).items()):
            for key, raw in sorted(guns.items()):
                try:
                    table[(str(vehicle), str(key))] = normalize(raw)
                except Exception as error:
                    log('%s %s %s left as a clip gun: %s' % (name, vehicle, key, error))
    _state['data'] = table
    log('%d auto-reloader guns on %d tanks from %d file(s)' % (
        len(table), len(set(vehicle for vehicle, unused in table)), len(blobs)))
    return table


def spec_for(descriptor):
    gun = _field(descriptor, 'gun', None)
    turret = _field(descriptor, 'turret', None)
    name = vehicle_name(descriptor)
    key = '%s/%s' % (_field(turret, 'name', ''), _field(gun, 'name', ''))
    spec = load_data().get((name, key))
    if spec is None:
        return None
    try:
        count = int((_field(gun, 'clip', None) or (1,))[0])
        reload_time = float(_field(gun, 'reloadTime', 0.0))
    except (TypeError, ValueError, IndexError):
        return None
    if count != spec['clip'] or abs(reload_time - spec['reload']) > SUM_TOLERANCE:
        log_once(('mismatch', name, key), '%s %s: installed clip %d, reload %.2f s does not match the auto-reloader data (%d, %.2f s); it stays a clip gun' % (
            name, key, count, reload_time, spec['clip'], spec['reload']))
        return None
    return spec


def active(state):
    return getattr(state, SPEC, None) is not None and not getattr(state, '_offline_replay_owned', False)


def target(state):
    index = int(state.shot_index)
    if index < 0 or index >= len(state.ammo):
        return 0
    return max(0, min(int(state.clip_size), int(state.ammo[index])))


def factor(state):
    return max(0.0, float(getattr(state, '_reload_factor', 1.0))) * max(0.0, float(getattr(state, LIVE, 1.0)))


def load_time(state, count):
    loads = getattr(state, SPEC)['loads']
    count = max(0, min(len(loads) - 1, int(count)))
    return max(STEP, loads[count] * factor(state) * float(getattr(state, BOOST, 1.0)))


def loading(state):
    left = getattr(state, LEFT, None)
    total = getattr(state, TOTAL, None)
    if left is None or not total:
        return None
    return (max(0.0, float(total) - float(left)), float(total))


def start_load(state, kept=0.0):
    total = load_time(state, int(state.clip))
    setattr(state, TOTAL, total)
    setattr(state, LEFT, max(STEP, total - max(0.0, min(float(kept), total))))


def stop_load(state):
    setattr(state, LEFT, None)
    setattr(state, TOTAL, None)
    setattr(state, BOOST, 1.0)


def mirror(state):
    left = getattr(state, LEFT, None)
    if int(state.clip) <= 0 and left is not None:
        state.reload_time = float(left)
        state.reload_duration = float(getattr(state, TOTAL))


def advance(state, dt):
    remaining = max(0.0, float(dt))
    if int(state.clip) > 0 and state.reload_time > 0.0:
        state.reload_time = max(0.0, float(state.reload_time) - remaining)
        if state.reload_time <= STEP:
            state.reload_time = 0.0
    while True:
        if int(state.clip) >= target(state):
            if getattr(state, LEFT, None) is not None:
                stop_load(state)
            break
        if getattr(state, LEFT, None) is None:
            start_load(state)
        left = float(getattr(state, LEFT))
        if remaining < left - STEP:
            setattr(state, LEFT, left - remaining)
            break
        remaining = max(0.0, remaining - left)
        state.clip = int(state.clip) + 1
        stop_load(state)
        if int(state.clip) == 1:
            state.reload_time = 0.0
    mirror(state)


def charge(state, spec, elapsed, total):
    boost = spec.get('boost')
    if not boost:
        return 0.0
    begin = float(state.clip_reload) + boost['start']
    full = float(total) - boost['residue']
    if elapsed <= begin:
        return 0.0
    if full <= begin or elapsed >= full:
        return 1.0
    return (float(elapsed) - begin) / (full - begin)


def boost_factor(state, spec, elapsed, total):
    boost = spec.get('boost')
    if not boost:
        return 1.0
    return 1.0 - (1.0 - boost['fraction']) * charge(state, spec, elapsed, total)


def after_shot(state, interrupted, index_before):
    spec = getattr(state, SPEC)
    multiplier = 1.0
    kept = 0.0
    if interrupted is not None and int(state.shot_index) == int(index_before):
        elapsed, total = interrupted
        multiplier = boost_factor(state, spec, elapsed, total)
        kept = (1.0 - spec['revert']) * elapsed
    stop_load(state)
    if int(state.clip) < target(state):
        setattr(state, BOOST, multiplier)
        start_load(state, kept)
    mirror(state)


def refill_from_empty(state):
    state.clip = 0
    stop_load(state)
    if target(state) > 0:
        start_load(state)
    mirror(state)


def rescale(state, reload_factor):
    live = max(0.0, float(reload_factor))
    if abs(live - float(getattr(state, LIVE, 1.0))) <= SAME:
        return False
    current = loading(state)
    setattr(state, LIVE, live)
    if current is None:
        return False
    elapsed, total = current
    fraction = max(0.0, min(1.0, (total - elapsed) / total))
    following = load_time(state, int(state.clip))
    setattr(state, TOTAL, following)
    setattr(state, LEFT, max(STEP, following * fraction))
    mirror(state)
    return int(state.clip) <= 0


def describe(state, name, spec):
    loads = ' / '.join('%.2f' % (value * factor(state)) for value in spec['loads'])
    text = '%s %s: auto-reloader, %d shells, shell loads %s s (empty magazine first), %.2f s between shots' % (
        name, spec['source'] or 'port', int(state.clip_size), loads, float(state.clip_reload))
    boost = spec.get('boost')
    if boost:
        text += ', boost down to %d%% of the next load (from %.1f s after a load starts, full %.1f s before it ends)' % (
            int(round(boost['fraction'] * 100)), boost['start'], boost['residue'])
    if spec['revert'] < 1.0:
        text += ', %d%% of a load kept when firing' % int(round((1.0 - spec['revert']) * 100))
    return text


def adopt(state, descriptor):
    spec = spec_for(descriptor)
    if spec is None or int(state.clip_size) != spec['clip']:
        return False
    setattr(state, SPEC, spec)
    setattr(state, LIVE, 1.0)
    setattr(state, BOOST, 1.0)
    setattr(state, LEFT, None)
    setattr(state, TOTAL, None)
    state.pending_index = None
    refill_from_empty(state)
    _state['gun'] = weakref.ref(state)
    log(describe(state, vehicle_name(descriptor), spec))
    start_label()
    return True


def hook_gun(gun_class):
    original_init = gun_class.__dict__['__init__']
    if _hooked(original_init):
        return 'already set'
    original_tick = gun_class.__dict__['tick']
    original_round = gun_class.__dict__['commit_burst_round']
    original_cancel = gun_class.__dict__['cancel_burst']
    original_sync = gun_class.__dict__['sync_shell_index']
    original_partial = gun_class.__dict__['reload_partial_clip']
    original_bind = gun_class.__dict__.get('bind_client_contract')

    def __init__(self, descriptor, *args, **kwargs):
        original_init(self, descriptor, *args, **kwargs)
        try:
            adopt(self, descriptor)
        except Exception as error:
            setattr(self, SPEC, None)
            log_once('adopt', 'auto-reloader not set up: %s' % error)

    def tick(self, dt, battle_live, *args, **kwargs):
        if not active(self):
            return original_tick(self, dt, battle_live, *args, **kwargs)
        saved = self.reload_time
        self.reload_time = 0.0
        try:
            result = original_tick(self, dt, battle_live, *args, **kwargs)
        finally:
            self.reload_time = saved
        if battle_live:
            advance(self, dt)
        return result

    def commit_burst_round(self, final_round, reload_factor=1.0):
        if not active(self):
            return original_round(self, final_round, reload_factor)
        interrupted = loading(self)
        index = int(self.shot_index)
        result = original_round(self, final_round, reload_factor)
        if result and bool(final_round):
            setattr(self, LIVE, max(0.0, float(reload_factor)))
            after_shot(self, interrupted, index)
        return result

    def cancel_burst(self, reload_factor=1.0):
        result = original_cancel(self, reload_factor)
        if result and active(self):
            setattr(self, LIVE, max(0.0, float(reload_factor)))
            if int(self.clip) <= 0 and loading(self) is None and target(self) > 0:
                start_load(self)
            mirror(self)
        return result

    def sync_shell_index(self, index, instant=False):
        if not active(self):
            return original_sync(self, index, instant)
        previous_clip = int(self.clip)
        current = loading(self)
        result = original_sync(self, index, instant)
        if not result:
            return result
        if instant:
            self.clip = min(previous_clip, target(self))
            if self.clip >= target(self):
                stop_load(self)
            elif current is None:
                start_load(self)
            if self.clip > 0:
                self.reload_time = 0.0
            mirror(self)
        else:
            refill_from_empty(self)
        return result

    def reload_partial_clip(self):
        if not active(self):
            return original_partial(self)
        pending = self.pending_index
        self.pending_index = None
        if (pending is None or pending == self.shot_index or pending < 0 or pending >= len(self.ammo) or
                self.ammo[pending] <= 0):
            return False
        self.shot_index = pending
        self.load_started = False
        refill_from_empty(self)
        return True

    def bind_client_contract(self, contract, ammo_layout):
        result = original_bind(self, contract, ammo_layout)
        if active(self):
            if int(self.clip_size) != getattr(self, SPEC)['clip']:
                setattr(self, SPEC, None)
            else:
                refill_from_empty(self)
        return result

    gun_class.__init__ = _mark(__init__)
    gun_class.tick = _mark(tick)
    gun_class.commit_burst_round = _mark(commit_burst_round)
    gun_class.cancel_burst = _mark(cancel_burst)
    gun_class.sync_shell_index = _mark(sync_shell_index)
    gun_class.reload_partial_clip = _mark(reload_partial_clip)
    if original_bind is not None:
        gun_class.bind_client_contract = _mark(bind_client_contract)
    return 'shells load into the magazine one at a time'


def hook_rescale(runtime_class):
    original = runtime_class.__dict__['_rescale_current_reload'].__func__
    if _hooked(original):
        return 'already set'

    def _rescale_current_reload(state, reload_factor):
        if state is not None and active(state):
            return rescale(state, reload_factor)
        return original(state, reload_factor)
    runtime_class._rescale_current_reload = staticmethod(_mark(_rescale_current_reload))
    return 'crew and module factors keep the loaded share'


def hook_runtime(module):
    parts = []
    for label, step in (('gun', lambda: hook_gun(sys.modules[GUN_MODULE].GunState)),
                        ('crew factors', lambda: hook_rescale(module.BattleRuntime))):
        try:
            parts.append('%s: %s' % (label, step()))
        except Exception as error:
            parts.append('%s not active (%s)' % (label, error))
    log('battle: %s' % '; '.join(parts))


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
            log('auto-reloader not active: %s' % error)
        return module


def watch_runtime():
    runtime = sys.modules.get(RUNTIME_MODULE)
    if runtime is not None:
        hook_runtime(runtime)
        return 'hooked'
    if not any(isinstance(finder, RuntimeWatch) for finder in sys.meta_path):
        sys.meta_path.insert(0, RuntimeWatch(hook_runtime))
    return 'waiting for the first battle'


def player_gun():
    ref = _state['gun']
    gun = ref() if ref is not None else None
    return gun if gun is not None and active(gun) else None


def label_text(state):
    current = loading(state)
    if current is None:
        return ''
    elapsed, total = current
    text = '+%.1f s' % max(0.0, total - elapsed)
    spec = getattr(state, SPEC)
    if spec.get('boost'):
        level = charge(state, spec, elapsed, total)
        if level > 0.0:
            text += '  boost %d%%' % int(round((1.0 - boost_factor(state, spec, elapsed, total)) * 100))
    return text


def aim_offset():
    try:
        from AvatarInputHandler import aih_global_binding

        class Aim(object):
            offset = aih_global_binding.bindRO(aih_global_binding.BINDING_ID.AIM_OFFSET)
        value = Aim().offset
        return float(value.x), float(value.y)
    except Exception as error:
        log_once('aim', 'magazine timer stays at the screen centre: %s' % error)
        return 0.0, 0.0


def make_label():
    import GUI
    label = GUI.Text('')
    label.font = LABEL_FONT
    label.colour = LABEL_COLOUR
    label.horizontalAnchor = 'LEFT'
    label.verticalAnchor = 'CENTER'
    label.horizontalPositionMode = 'CLIP'
    label.verticalPositionMode = 'CLIP'
    label.position = (LABEL_OFFSET[0], LABEL_OFFSET[1], 0.5)
    label.visible = False
    GUI.addRoot(label)
    return label


def drop_label():
    label = _state['label']
    _state['label'] = None
    if label is not None:
        try:
            import GUI
            GUI.delRoot(label)
        except Exception:
            pass


def in_battle():
    import BigWorld
    player = BigWorld.player()
    return player is not None and hasattr(player, 'arena') and getattr(player, 'arena', None) is not None, player


def pump():
    _state['pumping'] = False
    gun = player_gun()
    try:
        battle, player = in_battle()
    except Exception:
        battle, player = False, None
    if gun is None or not battle:
        drop_label()
        if gun is not None:
            schedule(LABEL_IDLE_PERIOD)
        return
    try:
        if _state['label'] is None:
            _state['label'] = make_label()
            log('magazine timer shown beside the reticle')
        label = _state['label']
        alive = bool(getattr(player, 'isVehicleAlive', True))
        label.visible = alive
        if alive:
            x, y = aim_offset()
            label.position = (max(-LABEL_LIMIT, min(LABEL_LIMIT, x + LABEL_OFFSET[0])),
                              max(-LABEL_LIMIT, min(LABEL_LIMIT, y + LABEL_OFFSET[1])), 0.5)
            label.text = label_text(gun)
            label.colour = LABEL_FULL_COLOUR if loading(gun) is None else LABEL_COLOUR
    except Exception as error:
        log_once('label', 'magazine timer not shown: %s' % error)
        drop_label()
        return
    schedule()


def schedule(delay=LABEL_PERIOD):
    if _state['pumping']:
        return
    try:
        import BigWorld
        BigWorld.callback(delay, pump)
        _state['pumping'] = True
    except Exception as error:
        log_once('callback', 'magazine timer has no clock: %s' % error)


def start_label():
    drop_label()
    schedule()


def install():
    if _state['installed']:
        return
    _state['installed'] = True
    log('runtime %s' % watch_runtime())


def init():
    try:
        install()
    except Exception as error:
        log('not active: %s' % error)


def fini():
    drop_label()
