import math
import sys
import weakref

TAG = '[AS XX reload] '
MARK = '_tier_xi_reload_hook'
VEHICLE = 'F135_AS_XX_40_t'
RUNTIME_MODULE = 'gui.mods.offline_lan_0922.battle_runtime'
GUN_MODULE = 'gui.mods.offline_lan_0922.gun_mechanics'
PARTS_MODULE = 'gui.mods.mod_offline_lan_0922_tier_xi_parts'
PARTS_NAME = 'mod_offline_lan_0922_tier_xi_parts'
ROTATOR_YAW = '_VehicleGunRotator__getTurretYawLimits'
ROTATOR_PITCH = '_VehicleGunRotator__getGunPitchLimits'
ROTATOR_AVATAR = '_VehicleGunRotator__avatar'
HUD_AMMO = '_AmmoController__ammo'
HUD_SHELL = '_AmmoController__currShellCD'
PER_SHELL = '_xiPerShell'
CYCLE = '_xiCycle'
LOCK_YAW = 0.0
LOCK_PITCH = 0.0
STEP = 1.0e-6
SAME = 1.0e-9
_state = {'installed': False, 'gun': None, 'reported': set()}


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


def vehicle_name(descriptor):
    return str(getattr(descriptor, 'name', None) or '').split(':')[-1]


def per_shell(state):
    return bool(getattr(state, PER_SHELL, False)) and not getattr(state, '_offline_replay_owned', False)


def shell_time(state):
    return float(state.reload) / max(1, int(state.clip_size))


def target(state):
    index = int(state.shot_index)
    if index < 0 or index >= len(state.ammo):
        return 0
    return max(0, min(int(state.clip_size), int(state.ammo[index])))


def begin(state, start, factor=1.0):
    count = target(state) - int(start)
    duration = shell_time(state) * count * max(0.0, float(factor))
    if count <= 0 or duration <= 0.0:
        setattr(state, CYCLE, None)
        return False
    setattr(state, CYCLE, (int(start), count))
    state.reload_duration = duration
    state.reload_time = duration
    return True


def loaded(state, cycle):
    start, count = cycle
    duration = float(state.reload_duration)
    if duration <= 0.0 or state.reload_time <= 0.0:
        return start + count
    done = 1.0 - float(state.reload_time) / duration
    return start + max(0, min(count, int(done * count + STEP)))


def settle(state):
    cycle = getattr(state, CYCLE, None)
    if cycle is None:
        return
    limit = target(state)
    if state.reload_time <= 0.0:
        setattr(state, CYCLE, None)
        state.clip = min(limit, cycle[0] + cycle[1])
    else:
        state.clip = max(int(state.clip), min(limit, loaded(state, cycle)))


def loading(state):
    return per_shell(state) and getattr(state, CYCLE, None) is not None and state.reload_time > 0.0


def player_gun():
    ref = _state['gun']
    return ref() if ref is not None else None


def player_loading():
    gun = player_gun()
    return gun is not None and loading(gun)


def queued(state):
    pending = state.pending_index
    return (pending is not None and pending != state.shot_index and 0 <= pending < len(state.ammo) and
            state.ammo[pending] > 0)


def partial(state, original):
    settle(state)
    if queued(state):
        if not original(state):
            return False
        begin(state, 0)
        return True
    state.pending_index = None
    index = int(state.shot_index)
    if index >= len(state.ammo) or state.ammo[index] <= 0:
        return False
    if getattr(state, CYCLE, None) is not None and state.reload_time > 0.0:
        if int(state.clip) <= 0:
            return False
        setattr(state, CYCLE, None)
        state.reload_time = 0.0
        return True
    if int(state.clip) >= target(state):
        return False
    return begin(state, int(state.clip))


def rescale_cycle(state, factor):
    cycle = getattr(state, CYCLE)
    if state.reload_time <= 0.0:
        return False
    previous = float(state.reload_duration)
    following = shell_time(state) * cycle[1] * max(0.0, float(factor))
    if previous <= 0.0 or following <= 0.0 or abs(following - previous) <= SAME:
        return False
    fraction = max(0.0, min(1.0, float(state.reload_time) / previous))
    state.reload_duration = following
    state.reload_time = following * fraction
    return True


def parts_module():
    module = sys.modules.get(PARTS_MODULE)
    if module is not None:
        return module
    for name, candidate in list(sys.modules.items()):
        if candidate is not None and name.split('.')[-1] == PARTS_NAME:
            return candidate
    return None


def update_pod(state):
    if state is not player_gun():
        return
    try:
        drive = getattr(parts_module(), 'drive', None)
        if drive is None:
            return
        import BigWorld
        vehicle_id = getattr(BigWorld.player(), 'playerVehicleID', None)
        if vehicle_id is not None:
            drive(vehicle_id, loading(state))
    except Exception as error:
        log_once('pod', 'loader pod not driven by the loading: %s' % error)


def adopt(state, descriptor):
    if vehicle_name(descriptor) != VEHICLE or int(state.clip_size) <= 1:
        _state['gun'] = None
        return
    setattr(state, PER_SHELL, True)
    begin(state, 0)
    _state['gun'] = weakref.ref(state)
    log('%s loads one shell at a time: %d shells, %.2f s each; C stops the loader, C again tops the clip up' % (
        VEHICLE, int(state.clip_size), shell_time(state)))


def hook_gun(gun_class):
    original_init = gun_class.__dict__['__init__']
    if _hooked(original_init):
        return 'already set'
    original_tick = gun_class.__dict__['tick']
    original_round = gun_class.__dict__['commit_burst_round']
    original_cancel = gun_class.__dict__['cancel_burst']
    original_sync = gun_class.__dict__['sync_shell_index']
    original_partial = gun_class.__dict__['reload_partial_clip']

    def __init__(self, descriptor, *args, **kwargs):
        original_init(self, descriptor, *args, **kwargs)
        try:
            adopt(self, descriptor)
        except Exception as error:
            log_once('adopt', 'shell-by-shell loading not set up: %s' % error)

    def tick(self, *args, **kwargs):
        result = original_tick(self, *args, **kwargs)
        if per_shell(self):
            settle(self)
            update_pod(self)
        return result

    def commit_burst_round(self, final_round, reload_factor=1.0):
        result = original_round(self, final_round, reload_factor)
        if result and per_shell(self) and int(self.clip) == 0 and self.reload_time > 0.0:
            begin(self, 0, reload_factor)
            update_pod(self)
        return result

    def cancel_burst(self, reload_factor=1.0):
        result = original_cancel(self, reload_factor)
        if result and per_shell(self) and int(self.clip) == 0 and self.reload_time > 0.0:
            begin(self, 0, reload_factor)
            update_pod(self)
        return result

    def sync_shell_index(self, index, instant=False):
        result = original_sync(self, index, instant)
        if result and per_shell(self) and int(self.clip) == 0 and self.reload_time > 0.0:
            begin(self, 0)
            update_pod(self)
        return result

    def reload_partial_clip(self):
        if not per_shell(self):
            return original_partial(self)
        result = partial(self, original_partial)
        update_pod(self)
        return result

    gun_class.__init__ = _mark(__init__)
    gun_class.tick = _mark(tick)
    gun_class.commit_burst_round = _mark(commit_burst_round)
    gun_class.cancel_burst = _mark(cancel_burst)
    gun_class.sync_shell_index = _mark(sync_shell_index)
    gun_class.reload_partial_clip = _mark(reload_partial_clip)
    return 'shells load one by one'


def hook_rescale(runtime_class):
    original = runtime_class.__dict__['_rescale_current_reload'].__func__
    if _hooked(original):
        return 'already set'

    def _rescale_current_reload(state, reload_factor):
        if state is not None and per_shell(state) and getattr(state, CYCLE, None) is not None:
            return rescale_cycle(state, reload_factor)
        return original(state, reload_factor)
    runtime_class._rescale_current_reload = staticmethod(_mark(_rescale_current_reload))
    return 'crew and module factors keep the loaded share'


def locked_aim(sender):
    if not player_loading():
        return None
    import BigWorld
    rotator = getattr(BigWorld.player(), 'gunRotator', None)
    if rotator is None:
        return None
    unused_position, vehicle_yaw = sender.owner.local_pose()
    aim_yaw = float(vehicle_yaw) + float(rotator.turretYaw)
    gun_pitch = float(rotator.gunPitch)
    saved = (sender.aim_yaw, sender.gun_pitch)
    sender.aim_yaw, sender.gun_pitch = aim_yaw, gun_pitch
    return saved


def hook_sender(sender_class):
    original = sender_class.__dict__['send_current']
    if _hooked(original):
        return 'already set'

    def send_current(self, *args, **kwargs):
        saved = None
        try:
            saved = locked_aim(self)
        except Exception as error:
            log_once('aim', 'locked turret angle not sent: %s' % error)
        try:
            return original(self, *args, **kwargs)
        finally:
            if saved is not None:
                self.aim_yaw, self.gun_pitch = saved
    sender_class.send_current = _mark(send_current)
    return 'the server sees the locked turret'


def hook_runtime(module):
    parts = []
    for label, step in (('gun', lambda: hook_gun(sys.modules[GUN_MODULE].GunState)),
                        ('crew factors', lambda: hook_rescale(module.BattleRuntime)),
                        ('turret angle', lambda: hook_sender(module._LANInputSender))):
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
            log('shell-by-shell loading not active: %s' % error)
        return module


def watch_runtime():
    runtime = sys.modules.get(RUNTIME_MODULE)
    if runtime is not None:
        hook_runtime(runtime)
        return 'hooked'
    if not any(isinstance(finder, RuntimeWatch) for finder in sys.meta_path):
        sys.meta_path.insert(0, RuntimeWatch(hook_runtime))
    return 'waiting for the first battle'


def locked(rotator):
    try:
        if not player_loading():
            return False
        avatar = getattr(rotator, ROTATOR_AVATAR, None)
        return vehicle_name(getattr(avatar, 'vehicleTypeDescriptor', None)) == VEHICLE
    except Exception:
        return False


def pitch_lock():
    full = 2.0 * math.pi
    return {'minPitch': ((0.0, LOCK_PITCH), (full, LOCK_PITCH)),
            'maxPitch': ((0.0, LOCK_PITCH), (full, LOCK_PITCH)),
            'absolute': (LOCK_PITCH, LOCK_PITCH)}


def hook_rotator():
    from VehicleGunRotator import VehicleGunRotator
    yaw_limits = VehicleGunRotator.__dict__[ROTATOR_YAW]
    pitch_limits = VehicleGunRotator.__dict__[ROTATOR_PITCH]
    if _hooked(yaw_limits):
        return 'already set'

    def turret_yaw_limits(self):
        if locked(self):
            return (LOCK_YAW, LOCK_YAW)
        return yaw_limits(self)

    def gun_pitch_limits(self):
        if locked(self):
            return pitch_lock()
        return pitch_limits(self)
    setattr(VehicleGunRotator, ROTATOR_YAW, _mark(turret_yaw_limits))
    setattr(VehicleGunRotator, ROTATOR_PITCH, _mark(gun_pitch_limits))
    return 'turret and gun go to their default place while loading'


def hide_clip(controller, time_left):
    if float(time_left) <= 0.0 or not player_loading():
        return None
    ammo = getattr(controller, HUD_AMMO)
    shell = getattr(controller, HUD_SHELL)
    entry = ammo.get(shell)
    if entry is None or int(entry[1]) <= 0:
        return None
    ammo[shell] = (entry[0], 0)

    def restore():
        ammo[shell] = entry
    return restore


def hook_hud():
    from gui.battle_control.controllers.consumables.ammo_ctrl import AmmoController
    original = AmmoController.__dict__['setGunReloadTime']
    if _hooked(original):
        return 'already set'

    def setGunReloadTime(self, timeLeft, baseTime, *args, **kwargs):
        restore = None
        try:
            restore = hide_clip(self, timeLeft)
        except Exception as error:
            log_once('hud', 'reload bar keeps the clip interval: %s' % error)
        try:
            return original(self, timeLeft, baseTime, *args, **kwargs)
        finally:
            if restore is not None:
                restore()
    AmmoController.setGunReloadTime = _mark(setGunReloadTime)
    return 'reload bar shows the whole loading'


def install():
    if _state['installed']:
        return
    _state['installed'] = True
    parts = []
    for label, step in (('turret', hook_rotator), ('HUD', hook_hud), ('runtime', watch_runtime)):
        try:
            parts.append('%s %s' % (label, step()))
        except Exception as error:
            parts.append('%s not active (%s)' % (label, error))
    log('%s: %s' % (VEHICLE, '; '.join(parts)))


def init():
    try:
        install()
    except Exception as error:
        log('not active: %s' % error)


def fini():
    pass
