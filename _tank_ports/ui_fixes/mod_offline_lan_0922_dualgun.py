import json
import os
import sys
import time
import weakref

TAG = '[Dual gun] '
MARK = '_dualgun_hook'
DATA_DIR = 'scripts/client/gui/mods/ported_guns'
RUNTIME_MODULE = 'gui.mods.offline_lan_0922.battle_runtime'
GUN_MODULE = 'gui.mods.offline_lan_0922.gun_mechanics'
BURST_MODULE = 'gui.mods.offline_lan_0922.burst_mechanics'
SPEC = '_dgSpec'
STEP = 1.0e-6
SAME = 1.0e-9
RELOAD_TOLERANCE = 0.02
SALVO_INTERVAL = 0.01
CANCEL_LOCK = 0.18
PUMP_PERIOD = 0.03
IDLE_PERIOD = 0.5
LABEL_FONT = 'default_small.font'
LABEL_COLOUR = (255, 214, 92, 255)
LABEL_READY_COLOUR = (150, 230, 120, 255)
LABEL_CHARGE_COLOUR = (255, 140, 60, 255)
LABEL_OFFSET = (0.03, -0.11)
LABEL_MAGAZINE_Y = -0.094
LABEL_LIMIT = 0.95
NAMES = ('L', 'R')
_state = {'installed': False, 'data': None, 'gun': None, 'reported': set(), 'label': None,
          'pumping': False, 'key': None, 'salvo': None}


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


def now():
    try:
        import BigWorld
        return float(BigWorld.time())
    except Exception:
        return time.time()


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
    if len(times) != 2 or min(times) <= 0.0:
        raise ValueError('%d barrel reload times' % len(times))
    offsets = raw.get('offsets') or [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]
    if len(offsets) != 2 or any(len(offset) != 3 for offset in offsets):
        raise ValueError('barrel offsets are malformed')
    return {'times': times, 'reload': float(raw['reload']),
            'rate': max(0.0, float(raw.get('rate', 0.0))),
            'charge': max(0.1, float(raw.get('charge', 2.0))),
            'lock': max(0.0, float(raw.get('lock', 0.0))),
            'threshold': max(0.05, float(raw.get('threshold', 0.5))),
            'after': max(0.0, float(raw.get('after', 0.0))),
            'offsets': [tuple(float(value) for value in offset) for offset in offsets],
            'source': str(raw.get('source', '')), 'magazine': magazine_spec(raw.get('magazine'))}


def magazine_spec(raw):
    if not raw:
        return None
    times = [float(value) for value in raw['times']]
    clip = int(raw['clip'])
    if clip < 2 or len(times) != clip or min(times) <= 0.0:
        raise ValueError('magazine of %d shells with %d load times' % (clip, len(times)))
    return {'clip': clip, 'loads': [times[clip - 1 - count] for count in range(clip)],
            'revert': max(0.0, min(1.0, float(raw.get('revert', 1.0))))}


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
        for vehicle, guns in sorted((document.get('dualgun') or {}).items()):
            for key, raw in sorted(guns.items()):
                try:
                    table[(str(vehicle), str(key))] = normalize(raw)
                except Exception as error:
                    log('%s %s %s left a single gun: %s' % (name, vehicle, key, error))
    _state['data'] = table
    log('%d dual guns on %d tanks from %d file(s)' % (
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
    if count != wanted_clip(spec) or abs(reload_time - spec['reload']) > RELOAD_TOLERANCE:
        log_once(('mismatch', name, key), '%s %s: installed clip %d, reload %.2f s does not match the dual-gun data (clip %d, %.2f s); it stays as it is' % (
            name, key, count, reload_time, wanted_clip(spec), spec['reload']))
        return None
    return spec


def wanted_clip(spec):
    return spec['magazine']['clip'] if spec['magazine'] else 1


def active(state):
    return getattr(state, SPEC, None) is not None and not getattr(state, '_offline_replay_owned', False)


def factor(state):
    return max(0.0, float(getattr(state, '_reload_factor', 1.0))) * max(0.0, float(getattr(state, '_dgLive', 1.0)))


def barrel_time(state, barrel):
    return max(STEP, getattr(state, SPEC)['times'][barrel] * factor(state))


def ammo_left(state):
    index = int(state.shot_index)
    if index < 0 or index >= len(state.ammo):
        return 0
    return int(state.ammo[index])


def loaded_count(state):
    return sum(1 for value in state._dgLoaded if value)


def magazine(state):
    return getattr(state, SPEC)['magazine']


def barrel_cap(state):
    cap = ammo_left(state)
    if magazine(state):
        cap = min(cap, int(state.clip))
    return cap


def mag_target(state):
    return max(0, min(int(state.clip_size), ammo_left(state)))


def mag_time(state):
    loads = magazine(state)['loads']
    count = max(0, min(len(loads) - 1, int(state.clip)))
    return max(STEP, loads[count] * factor(state))


def mag_start(state, kept=0.0):
    total = mag_time(state)
    state._dgMagTotal = total
    state._dgMagLeft = max(STEP, total - max(0.0, min(float(kept), total)))


def mag_stop(state):
    state._dgMagLeft = None
    state._dgMagTotal = None


def mag_loading(state):
    if state._dgMagLeft is None or not state._dgMagTotal:
        return None
    return (max(0.0, float(state._dgMagTotal) - float(state._dgMagLeft)), float(state._dgMagTotal))


def mag_due(state):
    if int(state.clip) >= mag_target(state):
        if state._dgMagLeft is not None:
            mag_stop(state)
        return None
    if state._dgMagLeft is None:
        mag_start(state)
    return float(state._dgMagLeft)


def mag_empty(state):
    state.clip = 0
    mag_stop(state)
    if mag_target(state) > 0:
        mag_start(state)


def mag_after_shot(state, interrupted):
    kept = 0.0
    if interrupted is not None:
        kept = (1.0 - magazine(state)['revert']) * interrupted[0]
    mag_stop(state)
    if int(state.clip) < mag_target(state):
        mag_start(state, kept)


def barrel_due(state):
    if not state._dgQueue or loaded_count(state) >= barrel_cap(state):
        return None
    if state._dgLeft is None:
        start_head(state)
    return float(state._dgLeft)


def next_events(state):
    lock = float(state._dgLock)
    mag = mag_due(state)
    barrel = barrel_due(state) if lock <= 0.0 else None
    return lock if lock > 0.0 else None, mag, barrel


def run_magazine(state, dt):
    remaining = max(0.0, float(dt))
    state._dgSwitch = max(0.0, float(state._dgSwitch) - remaining)
    state._dgAfter = max(0.0, float(state._dgAfter) - remaining)
    for unused in range(64):
        if remaining <= 0.0:
            break
        lock, mag, barrel = next_events(state)
        events = [value for value in (lock, mag, barrel) if value is not None]
        if not events:
            break
        step = min([remaining] + events)
        remaining -= step
        if lock is not None:
            state._dgLock = 0.0 if lock - step <= STEP else lock - step
        if mag is not None:
            if mag - step <= STEP:
                state.clip = int(state.clip) + 1
                mag_stop(state)
            else:
                state._dgMagLeft = mag - step
        if barrel is not None:
            if barrel - step <= STEP:
                done = state._dgQueue.pop(0)
                state._dgLoaded[done] = True
                state._dgLeft = None
                state._dgTotal = None
                if state._dgQueue:
                    start_head(state)
            else:
                state._dgLeft = barrel - step


class Shadow(object):
    pass


SHADOWED = (SPEC, '_reload_factor', '_dgLive', 'shot_index', 'clip', 'clip_size', '_dgLeft', '_dgTotal', '_dgLock',
            '_dgSwitch', '_dgAfter', '_dgMagLeft', '_dgMagTotal', '_dgActive')


def magazine_wait(state, barrel):
    copy = Shadow()
    for name in SHADOWED:
        if hasattr(state, name):
            setattr(copy, name, getattr(state, name))
    copy.ammo = list(state.ammo)
    copy._dgLoaded = list(state._dgLoaded)
    copy._dgQueue = list(state._dgQueue)
    waited = 0.0
    for unused in range(64):
        if copy._dgLoaded[barrel]:
            return waited
        events = [value for value in next_events(copy) if value is not None]
        if not events:
            break
        step = max(STEP, min(events))
        run_magazine(copy, step)
        waited += step
    return waited + barrel_time(state, barrel)


def start_head(state, kept=0.0):
    if not state._dgQueue:
        state._dgLeft = None
        state._dgTotal = None
        return
    total = barrel_time(state, state._dgQueue[0])
    state._dgTotal = total
    state._dgLeft = max(STEP, total - max(0.0, min(float(kept), total)))


def queue_barrel(state, barrel):
    if barrel in state._dgQueue:
        return
    state._dgQueue.append(barrel)
    if len(state._dgQueue) == 1:
        start_head(state)


def restart_loader(state):
    if state._dgQueue:
        start_head(state)


def time_until_loaded(state, barrel):
    if state._dgLoaded[barrel]:
        return 0.0
    if magazine(state):
        return magazine_wait(state, barrel)
    wait = float(state._dgLock)
    for position, queued in enumerate(state._dgQueue):
        if position == 0:
            wait += float(state._dgLeft if state._dgLeft is not None else barrel_time(state, queued))
        else:
            wait += barrel_time(state, queued)
        if queued == barrel:
            return wait
    return wait + barrel_time(state, barrel)


def shot_wait(state):
    barrel = state._dgActive
    if state._dgLoaded[barrel]:
        return float(state._dgSwitch)
    return max(float(state._dgSwitch), time_until_loaded(state, barrel))


def publish(state, fresh=False):
    if not magazine(state):
        state.clip = loaded_count(state)
    wait = shot_wait(state)
    if wait <= STEP:
        state.reload_time = 0.0
        if state.reload_duration <= 0.0:
            state.reload_duration = barrel_time(state, state._dgActive)
        return
    state.reload_time = wait
    if fresh or state.reload_duration < wait:
        state.reload_duration = wait


def advance(state, dt):
    if magazine(state):
        run_magazine(state, dt)
        publish(state)
        return
    remaining = max(0.0, float(dt))
    state._dgSwitch = max(0.0, float(state._dgSwitch) - remaining)
    state._dgAfter = max(0.0, float(state._dgAfter) - remaining)
    if state._dgLock > 0.0:
        used = min(float(state._dgLock), remaining)
        state._dgLock = max(0.0, float(state._dgLock) - used)
        remaining -= used
        if state._dgLock <= STEP:
            state._dgLock = 0.0
    while state._dgQueue and remaining > 0.0:
        if loaded_count(state) >= ammo_left(state):
            break
        if state._dgLeft is None:
            start_head(state)
        left = float(state._dgLeft)
        if remaining < left - STEP:
            state._dgLeft = left - remaining
            remaining = 0.0
            break
        remaining = max(0.0, remaining - left)
        barrel = state._dgQueue.pop(0)
        state._dgLoaded[barrel] = True
        state._dgLeft = None
        state._dgTotal = None
        if state._dgQueue:
            start_head(state)
    publish(state)


def empty_both(state, first=None):
    first = state._dgActive if first is None else first
    state._dgLoaded = [False, False]
    state._dgQueue = [first, 1 - first]
    state._dgActive = first
    state._dgSwitch = 0.0
    state._dgLock = 0.0
    start_head(state)


def after_round(state, barrel, salvo, final_round):
    spec = getattr(state, SPEC)
    state._dgLoaded[barrel] = False
    state._dgActive = 1 - barrel
    if salvo:
        if not final_round:
            if not magazine(state):
                state.clip = loaded_count(state)
            state.reload_time = 0.0
            return
        first = 1 - barrel
        state._dgQueue = [first, barrel]
        state._dgActive = first
        state._dgLock = spec['lock']
        state._dgSwitch = 0.0
        state._dgAfter = spec['after']
        start_head(state)
        publish(state, fresh=True)
        return
    if state._dgQueue and state._dgQueue[0] != barrel:
        restart_loader(state)
    queue_barrel(state, barrel)
    state._dgSwitch = spec['rate'] if state._dgLoaded[state._dgActive] else 0.0
    state._dgAfter = spec['after']
    publish(state, fresh=True)


def rescale(state, reload_factor):
    live = max(0.0, float(reload_factor))
    if abs(live - float(getattr(state, '_dgLive', 1.0))) <= SAME:
        return False
    fraction = None
    if state._dgLeft is not None and state._dgTotal:
        fraction = max(0.0, min(1.0, float(state._dgLeft) / float(state._dgTotal)))
    shell = None
    if magazine(state) and mag_loading(state) is not None:
        shell = max(0.0, min(1.0, float(state._dgMagLeft) / float(state._dgMagTotal)))
    state._dgLive = live
    if fraction is not None and state._dgQueue:
        total = barrel_time(state, state._dgQueue[0])
        state._dgTotal = total
        state._dgLeft = max(STEP, total * fraction)
    if shell is not None:
        total = mag_time(state)
        state._dgMagTotal = total
        state._dgMagLeft = max(STEP, total * shell)
    before = state.reload_time
    publish(state, fresh=True)
    return abs(before - state.reload_time) > SAME


def describe(state, name, spec):
    text = '%s %s: dual gun, barrels %.2f / %.2f s one after the other, %.2f s to switch barrels, salvo after %.2f s charge (hold fire longer than %.2f s), %.2f s reload lock after a salvo' % (
        name, spec['source'] or 'port', barrel_time(state, 0), barrel_time(state, 1), spec['rate'],
        spec['charge'], spec['threshold'], spec['lock'])
    if any(abs(value) > 1.0e-4 for offset in spec['offsets'] for value in offset):
        text += ', barrel offsets %s' % ' / '.join('%+.3f %+.3f' % (offset[0], offset[1]) for offset in spec['offsets'])
    if spec['magazine']:
        text += ', both barrels fed from a %d-shell magazine, shell loads %s s (empty magazine first)' % (
            spec['magazine']['clip'], ' / '.join('%.2f' % (value * factor(state)) for value in spec['magazine']['loads']))
    return text


def adopt(state, descriptor):
    spec = spec_for(descriptor)
    if spec is None or int(state.clip_size) != wanted_clip(spec):
        return False
    setattr(state, SPEC, spec)
    if not spec['magazine']:
        state.clip_size = 2
    state._dgLive = 1.0
    state._dgLoaded = [False, False]
    state._dgQueue = []
    state._dgActive = 0
    state._dgLeft = None
    state._dgTotal = None
    state._dgLock = 0.0
    state._dgSwitch = 0.0
    state._dgAfter = 0.0
    state._dgSalvo = False
    state._dgMagLeft = None
    state._dgMagTotal = None
    state._dgOpening = True
    state.pending_index = None
    if spec['magazine']:
        mag_empty(state)
    empty_both(state, 0)
    publish(state, fresh=True)
    _state['gun'] = weakref.ref(state)
    log(describe(state, vehicle_name(descriptor), spec))
    schedule()
    return True


def hook_gun(gun_class):
    original_init = gun_class.__dict__['__init__']
    if _hooked(original_init):
        return 'already set'
    original_tick = gun_class.__dict__['tick']
    original_begin = gun_class.__dict__['begin_burst']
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
            log_once('adopt', 'dual gun not set up: %s' % error)

    def tick(self, dt, battle_live, *args, **kwargs):
        if not active(self):
            return original_tick(self, dt, battle_live, *args, **kwargs)
        saved = self.reload_time
        self.reload_time = 0.0
        try:
            result = original_tick(self, dt, battle_live, *args, **kwargs)
        finally:
            self.reload_time = saved
        if battle_live and self._burst_remaining <= 0:
            advance(self, dt)
        return result

    def begin_burst(self, count):
        if not active(self):
            return original_begin(self, count)
        salvo = _state['salvo'] is self and int(count) >= 2
        if not salvo:
            count = 1
            if not self._dgLoaded[self._dgActive]:
                return False
        result = original_begin(self, count)
        if result:
            self._dgSalvo = salvo and self._burst_total >= 2
        return result

    def commit_burst_round(self, final_round, reload_factor=1.0):
        if not active(self):
            return original_round(self, final_round, reload_factor)
        barrel = self._dgActive
        index = int(self.shot_index)
        salvo = bool(self._dgSalvo)
        shell = mag_loading(self) if magazine(self) else None
        result = original_round(self, final_round, reload_factor)
        if not result:
            return result
        self._dgLive = max(0.0, float(reload_factor))
        if bool(final_round):
            self._dgSalvo = False
        if magazine(self) and (bool(final_round) or int(self.shot_index) != index):
            mag_after_shot(self, shell if int(self.shot_index) == index else None)
        if int(self.shot_index) != index:
            empty_both(self, 1 - barrel)
            publish(self, fresh=True)
            return result
        after_round(self, barrel, salvo, bool(final_round))
        return result

    def cancel_burst(self, reload_factor=1.0):
        result = original_cancel(self, reload_factor)
        if result and active(self):
            self._dgLive = max(0.0, float(reload_factor))
            if self._dgSalvo:
                self._dgSalvo = False
                missing = [barrel for barrel in (0, 1) if not self._dgLoaded[barrel]]
                for barrel in missing:
                    queue_barrel(self, barrel)
                self._dgSwitch = 0.0
            publish(self, fresh=True)
        return result

    def sync_shell_index(self, index, instant=False):
        if not active(self):
            return original_sync(self, index, instant)
        loaded = list(self._dgLoaded)
        previous_clip = int(self.clip)
        result = original_sync(self, index, instant)
        if not result:
            return result
        if instant and magazine(self):
            self.clip = min(previous_clip, mag_target(self))
            mag_due(self)
        elif magazine(self):
            mag_empty(self)
        if instant:
            keep = min(sum(1 for value in loaded if value), barrel_cap(self))
            self._dgLoaded = [False, False]
            for barrel in (self._dgActive, 1 - self._dgActive):
                if keep > 0 and loaded[barrel]:
                    self._dgLoaded[barrel] = True
                    keep -= 1
            self._dgQueue = [barrel for barrel in self._dgQueue if not self._dgLoaded[barrel]]
            for barrel in (self._dgActive, 1 - self._dgActive):
                if not self._dgLoaded[barrel]:
                    queue_barrel(self, barrel)
        else:
            empty_both(self)
        publish(self, fresh=True)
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
        if magazine(self):
            mag_empty(self)
        empty_both(self)
        publish(self, fresh=True)
        return True

    def bind_client_contract(self, contract, ammo_layout):
        spec = getattr(self, SPEC, None)
        result = original_bind(self, contract, ammo_layout)
        if spec is not None:
            if spec['magazine'] and int(self.clip_size) == spec['magazine']['clip']:
                mag_empty(self)
                empty_both(self, 0)
                publish(self, fresh=True)
            elif spec['magazine'] or int(self.clip_size) not in (1, 2):
                setattr(self, SPEC, None)
            else:
                self.clip_size = 2
                empty_both(self, 0)
                publish(self, fresh=True)
        return result

    gun_class.__init__ = _mark(__init__)
    gun_class.tick = _mark(tick)
    gun_class.begin_burst = _mark(begin_burst)
    gun_class.commit_burst_round = _mark(commit_burst_round)
    gun_class.cancel_burst = _mark(cancel_burst)
    gun_class.sync_shell_index = _mark(sync_shell_index)
    gun_class.reload_partial_clip = _mark(reload_partial_clip)
    if original_bind is not None:
        gun_class.bind_client_contract = _mark(bind_client_contract)
    return 'two barrels, one loader'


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


def hook_planned(module):
    original = module.planned_count
    if _hooked(original):
        return 'already set'

    def planned_count(gun, ammunition, loaded_clip):
        state = _state['salvo']
        if state is not None and active(state):
            try:
                count = max(0, min(2, int(ammunition), int(loaded_clip)))
            except (TypeError, ValueError, OverflowError):
                count = 0
            return count, SALVO_INTERVAL
        return original(gun, ammunition, loaded_clip)
    module.planned_count = _mark(planned_count)
    return 'salvo fires both barrels as one group'


def hook_runtime(module):
    parts = []
    for label, step in (('gun', lambda: hook_gun(sys.modules[GUN_MODULE].GunState)),
                        ('crew factors', lambda: hook_rescale(module.BattleRuntime)),
                        ('salvo', lambda: hook_planned(sys.modules[BURST_MODULE])),
                        ('fire key', hook_keys),
                        ('barrels', hook_rotator),
                        ('aim', hook_aim)):
        try:
            parts.append('%s: %s' % (label, step()))
        except Exception as error:
            parts.append('%s not active (%s)' % (label, error))
    log('battle: %s' % '; '.join(parts))


def player_gun():
    ref = _state['gun']
    gun = ref() if ref is not None else None
    return gun if gun is not None and active(gun) else None


def player_ready():
    try:
        import BigWorld
        player = BigWorld.player()
        return player is not None and getattr(player, 'arena', None) is not None and bool(getattr(player, 'isVehicleAlive', True))
    except Exception:
        return False


def charge_allowed(gun):
    return (gun._dgLoaded[0] and gun._dgLoaded[1] and gun.reload_time <= 0.0 and gun._dgLock <= 0.0 and
            gun._dgAfter <= 0.0 and gun._burst_remaining <= 0 and ammo_left(gun) >= 2)


def trigger(gun, salvo):
    try:
        import BigWorld
        player = BigWorld.player()
        _state['salvo'] = gun if salvo else None
        try:
            player.shoot()
        finally:
            _state['salvo'] = None
    except Exception as error:
        _state['salvo'] = None
        log_once('trigger', 'could not fire: %s' % error)


def press(gun):
    key = _state['key']
    if key is not None and key.get('stage') in ('held', 'held_single', 'charging'):
        return
    if key is not None and key.get('blocked_until', 0.0) > now():
        _state['key'] = {'stage': 'blocked', 'gun': weakref.ref(gun)}
        return
    _state['key'] = {'stage': 'held', 'pressed': now(), 'gun': weakref.ref(gun)}
    schedule()


def release(gun):
    key = _state['key']
    if key is None:
        return
    stage = key.get('stage')
    if stage in ('held', 'held_single'):
        _state['key'] = None
        trigger(gun, False)
    elif stage == 'charging':
        _state['key'] = {'stage': 'idle', 'blocked_until': now() + CANCEL_LOCK}
        log_once('cancel', 'salvo charge cancelled by releasing fire early')
    else:
        _state['key'] = None


def drive_key(gun):
    key = _state['key']
    if key is None:
        return
    stage = key.get('stage')
    owner = key.get('gun')
    if stage in ('held', 'held_single', 'charging') and (owner is None or owner() is not gun):
        _state['key'] = None
        return
    spec = getattr(gun, SPEC)
    if stage == 'held':
        if now() - key['pressed'] >= spec['threshold']:
            if charge_allowed(gun):
                key['stage'] = 'charging'
                key['charge_start'] = now()
            else:
                key['stage'] = 'held_single'
    elif stage == 'held_single':
        if charge_allowed(gun):
            key['stage'] = 'charging'
            key['charge_start'] = now()
    elif stage == 'charging':
        if not charge_allowed(gun):
            key['stage'] = 'held_single'
            return
        if now() - key['charge_start'] >= spec['charge']:
            _state['key'] = {'stage': 'fired'}
            trigger(gun, True)


def charge_level(gun):
    key = _state['key']
    if key is None or key.get('stage') != 'charging':
        return None
    spec = getattr(gun, SPEC)
    return max(0.0, min(1.0, (now() - key['charge_start']) / spec['charge']))


def hook_keys():
    import AvatarInputHandler
    handler_class = AvatarInputHandler.AvatarInputHandler
    original = handler_class.__dict__['handleKeyEvent']
    if _hooked(original):
        return 'already set'

    def handleKeyEvent(self, event):
        gun = player_gun()
        if gun is not None:
            try:
                import game
                import CommandMapping
                is_down, key, mods, is_repeat = game.convertKeyEvent(event)
                if CommandMapping.g_instance.isFired(CommandMapping.CMD_CM_SHOOT, key):
                    started = getattr(self, '_AvatarInputHandler__isStarted', True)
                    detached = getattr(self, '_AvatarInputHandler__isDetached', False)
                    if not is_down:
                        holding = _state['key'] is not None
                        release(gun)
                        if holding:
                            return True
                    elif started and not detached and player_ready():
                        if not is_repeat:
                            press(gun)
                        return True
            except Exception as error:
                log_once('keys', 'fire key left to the game: %s' % error)
        return original(self, event)
    handler_class.handleKeyEvent = _mark(handleKeyEvent)
    return 'tap fires one barrel, hold charges a salvo'


def barrel_offset(gun):
    spec = getattr(gun, SPEC)
    return spec['offsets'][gun._dgActive]


def world_offset(gun, turret_yaw, vehicle_matrix):
    offset = barrel_offset(gun)
    if not any(abs(value) > 1.0e-6 for value in offset):
        return None
    import Math
    matrix = Math.Matrix()
    matrix.setRotateY(float(turret_yaw))
    matrix.postMultiply(Math.Matrix(vehicle_matrix))
    return matrix.applyVector(Math.Vector3(*offset))


def hook_rotator():
    import VehicleGunRotator
    rotator_class = VehicleGunRotator.VehicleGunRotator
    original = rotator_class.__dict__['getCurShotPosition']
    if _hooked(original):
        return 'already set'

    def getCurShotPosition(self):
        result = original(self)
        gun = player_gun()
        if gun is None or result is None:
            return result
        try:
            shift = world_offset(gun, self.turretYaw, self.getAvatarOwnVehicleStabilisedMatrix())
            if shift is None:
                return result
            import Math
            position, vector = result
            return Math.Vector3(position) + shift, vector
        except Exception as error:
            log_once('rotator', 'reticle stays on the gun centre: %s' % error)
            return result
    rotator_class.getCurShotPosition = _mark(getCurShotPosition)
    return 'reticle and shot follow the active barrel'


def hook_aim():
    import VehicleGunRotator
    original = VehicleGunRotator.getShotAngles
    if _hooked(original):
        return 'already set'

    def getShotAngles(descriptor, vehicle_matrix, angles, target, *args, **kwargs):
        gun = player_gun()
        if gun is not None and target is not None and player_ready():
            try:
                shift = world_offset(gun, angles[0], vehicle_matrix)
                if shift is not None:
                    import Math
                    target = Math.Vector3(target) - shift
            except Exception as error:
                log_once('aim point', 'turret aims with the gun centre: %s' % error)
        return original(descriptor, vehicle_matrix, angles, target, *args, **kwargs)
    VehicleGunRotator.getShotAngles = _mark(getShotAngles)
    return 'the active barrel aims at the aim point'


def barrel_ready(gun, barrel):
    return bool(gun._dgLoaded[barrel]) and not (barrel == gun._dgActive and gun._dgSwitch > STEP)


def opening(gun):
    if getattr(gun, '_dgOpening', False) and (gun._dgLoaded[0] or gun._dgLoaded[1]):
        gun._dgOpening = False
    return getattr(gun, '_dgOpening', False)


def barrel_text(gun, barrel):
    mark = '>' if barrel == gun._dgActive else ''
    if gun._dgLoaded[barrel] and barrel == gun._dgActive and gun._dgSwitch > STEP:
        return '%s%s %.1fs' % (mark, NAMES[barrel], gun._dgSwitch)
    if gun._dgLoaded[barrel]:
        return '%s%s ready' % (mark, NAMES[barrel])
    if barrel == gun._dgActive and opening(gun):
        return ''
    return '%s%s %.1fs' % (mark, NAMES[barrel], time_until_loaded(gun, barrel))


def label_parts(gun):
    left = barrel_text(gun, 0)
    right = barrel_text(gun, 1)
    if magazine(gun) and gun._dgMagLeft is not None:
        left = ('+%.1fs   %s' % (gun._dgMagLeft, left)).rstrip()
    level = charge_level(gun)
    if level is not None:
        right += '  SALVO %d%%' % int(round(level * 100))
    elif gun._dgLock > 0.0:
        right += '  lock %.1fs' % gun._dgLock
    return left, right


def label_text(gun):
    return '   '.join(part for part in label_parts(gun) if part)


def aim_offset():
    try:
        from AvatarInputHandler import aih_global_binding

        class Aim(object):
            offset = aih_global_binding.bindRO(aih_global_binding.BINDING_ID.AIM_OFFSET)
        value = Aim().offset
        return float(value.x), float(value.y)
    except Exception as error:
        log_once('aim', 'barrel timer stays at the screen centre: %s' % error)
        return 0.0, 0.0


def make_label(anchor, side):
    import GUI
    label = GUI.Text('')
    label.font = LABEL_FONT
    label.colour = LABEL_COLOUR
    label.horizontalAnchor = anchor
    label.verticalAnchor = 'CENTER'
    label.horizontalPositionMode = 'CLIP'
    label.verticalPositionMode = 'CLIP'
    label.position = (side * LABEL_OFFSET[0], LABEL_OFFSET[1], 0.5)
    label.visible = False
    GUI.addRoot(label)
    return label


def make_labels():
    left = make_label('RIGHT', -1.0)
    try:
        return left, make_label('LEFT', 1.0)
    except Exception:
        _state['label'] = (left,)
        drop_label()
        raise


def drop_label():
    labels = _state['label']
    _state['label'] = None
    for label in labels or ():
        try:
            import GUI
            GUI.delRoot(label)
        except Exception:
            pass


def label_drop(gun):
    return LABEL_MAGAZINE_Y if magazine(gun) else LABEL_OFFSET[1]


def label_colour(gun, barrel, charging):
    if charging:
        return LABEL_CHARGE_COLOUR
    return LABEL_READY_COLOUR if barrel_ready(gun, barrel) else LABEL_COLOUR


def pump():
    _state['pumping'] = False
    gun = player_gun()
    if gun is None or not player_ready():
        _state['key'] = None
        drop_label()
        if gun is not None:
            schedule(IDLE_PERIOD)
        return
    try:
        drive_key(gun)
    except Exception as error:
        log_once('drive', 'salvo charge stopped: %s' % error)
        _state['key'] = None
    try:
        if _state['label'] is None:
            _state['label'] = make_labels()
            log('barrel timers shown left and right of the reticle')
        x, y = aim_offset()
        height = max(-LABEL_LIMIT, min(LABEL_LIMIT, y + label_drop(gun)))
        charging = charge_level(gun) is not None
        texts = label_parts(gun)
        for barrel, label in enumerate(_state['label']):
            side = -1.0 if barrel == 0 else 1.0
            label.position = (max(-LABEL_LIMIT, min(LABEL_LIMIT, x + side * LABEL_OFFSET[0])), height, 0.5)
            label.text = texts[barrel]
            label.colour = label_colour(gun, barrel, charging)
            label.visible = True
    except Exception as error:
        log_once('label', 'barrel timer not shown: %s' % error)
        drop_label()
    schedule()


def schedule(delay=PUMP_PERIOD):
    if _state['pumping']:
        return
    try:
        import BigWorld
        BigWorld.callback(delay, pump)
        _state['pumping'] = True
    except Exception as error:
        log_once('callback', 'dual gun has no clock: %s' % error)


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
            log('dual gun not active: %s' % error)
        return module


def watch_runtime():
    runtime = sys.modules.get(RUNTIME_MODULE)
    if runtime is not None:
        hook_runtime(runtime)
        return 'hooked'
    if not any(isinstance(finder, RuntimeWatch) and finder.callback is hook_runtime for finder in sys.meta_path):
        sys.meta_path.insert(0, RuntimeWatch(hook_runtime))
    return 'waiting for the first battle'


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
