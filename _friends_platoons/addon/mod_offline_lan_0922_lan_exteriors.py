import sys
import weakref

TAG = '[LAN Exteriors] '
MARK = '_lan_exteriors_hook'
BOOTSTRAP = 'gui.mods.offline_lan_0922.bootstrap'
RUNTIME = 'gui.mods.offline_lan_0922.battle_runtime'
APPEARANCE = 'vehicle_systems.CompoundAppearance'
GETTER = '_CompoundAppearance__getVehicleOutfit'
WORKER_MODE = 'simulation_worker'
POLL_SECONDS = 1.0
LOG_LIMIT = 32

_state = {'installed': False, 'callback': None, 'runtime': None, 'humans': {}, 'told': set(), 'logged': 0,
          'runtime_hook': False, 'appearance_hook': False, 'runtime_import': False}


def log(text):
    try:
        sys.stdout.write(TAG + text + '\n')
    except Exception:
        pass


def tell_once(key, text):
    if key in _state['told']:
        return
    _state['told'].add(key)
    log(text)


def _hooked(function):
    return getattr(function, MARK, False)


def _mark(function):
    setattr(function, MARK, True)
    return function


def raw(owner, name):
    value = owner.__dict__.get(name)
    if value is None:
        value = getattr(owner, name)
    return getattr(value, '__func__', value)


def is_worker():
    module = sys.modules.get(BOOTSTRAP)
    return getattr(module, '_client_mode', None) == WORKER_MODE


def current_runtime():
    held = _state['runtime']
    return held() if held is not None else None


def keep_runtime(runtime):
    if current_runtime() is runtime:
        return
    try:
        _state['runtime'] = weakref.ref(runtime)
    except TypeError:
        _state['runtime'] = lambda: runtime
    _state['humans'] = {}
    _state['logged'] = 0


def note_human(runtime, event):
    if not isinstance(event, dict) or event.get('kind') != 'player':
        return False
    record = (getattr(runtime, '_records', None) or {}).get(event.get('entity'))
    if not record or record.get('local') or record.get('engine_id') is None:
        return False
    keep_runtime(runtime)
    _state['humans'][int(record['engine_id'])] = event.get('id')
    return True


def lan_human(vehicle):
    if current_runtime() is None:
        return False
    try:
        return int(getattr(vehicle, 'id', 0) or 0) in _state['humans']
    except (TypeError, ValueError):
        return False


def viewer_hides_non_historical():
    module = sys.modules.get('BigWorld')
    try:
        return bool(getattr(module.player(), 'isC11nHistorical', False))
    except Exception:
        return False


def report(vehicle, descr, outfit):
    if _state['logged'] >= LOG_LIMIT:
        return
    _state['logged'] += 1
    try:
        historical = bool(outfit.isHistorical())
    except Exception as error:
        historical = 'unknown (%r)' % (error,)
    log('LAN EXTERIOR vehicle=%s player=%s bytes=%d style=%s historical=%s setting_hides=%s shown=True' % (
        getattr(vehicle, 'id', None), _state['humans'].get(int(getattr(vehicle, 'id', 0) or 0)),
        len(descr), getattr(outfit, 'id', 0), historical, viewer_hides_non_historical()))


def import_runtime():
    module = sys.modules.get(RUNTIME)
    if module is not None or _state['runtime_import']:
        return module
    _state['runtime_import'] = True
    try:
        return __import__(RUNTIME, fromlist=['BattleRuntime'])
    except Exception as error:
        log('battle runtime not loaded ahead of the first battle: %r' % (error,))
        return None


def hook_runtime():
    owner = getattr(import_runtime(), 'BattleRuntime', None)
    if owner is None or '_create_remote' not in owner.__dict__:
        return False
    previous = raw(owner, '_create_remote')
    if _hooked(previous):
        return True

    def _create_remote(self, event):
        result = previous(self, event)
        try:
            note_human(self, event)
        except Exception as error:
            tell_once('note', 'a LAN player tank was not noted: %r' % (error,))
        return result

    owner._create_remote = _mark(_create_remote)
    return True


def hook_appearance():
    module = sys.modules.get(APPEARANCE)
    if module is None:
        try:
            module = __import__(APPEARANCE, fromlist=['CompoundAppearance'])
        except Exception as error:
            tell_once('appearance_import', 'tank appearance module not loaded: %r' % (error,))
            return False
    owner = getattr(module, 'CompoundAppearance', None)
    outfit_class = getattr(module, 'Outfit', None)
    if owner is None or outfit_class is None or GETTER not in owner.__dict__:
        return False
    previous = raw(owner, GETTER)
    if _hooked(previous):
        return True

    def getVehicleOutfit(self):
        vehicle = getattr(self, '_CompoundAppearance__vehicle', None)
        if vehicle is None or getattr(vehicle, 'isPlayerVehicle', False) or not lan_human(vehicle):
            return previous(self)
        try:
            descr = vehicle.publicInfo['outfit']
        except Exception:
            descr = None
        if not descr:
            return previous(self)
        try:
            outfit = outfit_class(descr)
        except Exception as error:
            tell_once('build_%s' % (getattr(vehicle, 'id', None),),
                      'the exterior of LAN player tank %s cannot be built on this PC (%r); it is shown without it. '
                      'Both PCs need the same paints, camouflages and styles.' % (getattr(vehicle, 'id', None), error))
            return outfit_class()
        report(vehicle, descr, outfit)
        return outfit

    setattr(owner, GETTER, _mark(getVehicleOutfit))
    return True


def ensure_hooks():
    if not _state['runtime_hook']:
        _state['runtime_hook'] = hook_runtime()
    if not _state['appearance_hook']:
        _state['appearance_hook'] = hook_appearance()
    return _state['runtime_hook'] and _state['appearance_hook']


def schedule():
    import BigWorld
    _state['callback'] = BigWorld.callback(POLL_SECONDS, tick)


def tick():
    _state['callback'] = None
    try:
        if is_worker():
            return
        if ensure_hooks():
            log('LAN players see the exterior of each other\'s tanks, whatever "Hide non-historical elements" says')
            return
    except Exception as error:
        tell_once('tick', 'hooks not put on yet: %r' % (error,))
    schedule()


def install():
    if _state['installed']:
        return
    _state['installed'] = True
    schedule()


def init():
    try:
        install()
    except Exception as error:
        log('not active: %s' % error)


def fini():
    callback = _state['callback']
    _state['callback'] = None
    if callback is not None:
        try:
            import BigWorld
            BigWorld.cancelCallback(callback)
        except Exception:
            pass
