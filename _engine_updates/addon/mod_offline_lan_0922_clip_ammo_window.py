import sys

TAG = '[Clip Ammo Window] '
MARK = '_clip_ammo_window_hook'
MODULE = 'gui.Scaleform.daapi.view.lobby.hangar.TechnicalMaintenance'
RETRIES = 120
_state = {'installed': False, 'logged': set(), 'tries': 0}


def log(text):
    try:
        sys.stdout.write(TAG + text + '\n')
    except Exception:
        pass


def whole(value):
    if isinstance(value, bool) or value is None:
        return 0
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


def divisor(first, second):
    while second:
        first, second = second, first % second
    return first


def fit_steps(data):
    if not isinstance(data, dict):
        return []
    shells = data.get('shells')
    if not isinstance(shells, list):
        return []
    fitted = []
    for row in shells:
        if not isinstance(row, dict):
            continue
        step = whole(row.get('step'))
        capacity = whole(row.get('maxAmmo', data.get('maxAmmo')))
        if step <= 1 or capacity <= 0 or capacity % step == 0:
            continue
        row['step'] = max(1, divisor(capacity, step))
        fitted.append((capacity, step, row['step']))
    return fitted


def note(data, fitted):
    gun = data.get('gunIntCD')
    if gun in _state['logged']:
        return
    _state['logged'].add(gun)
    capacity, clip, step = fitted[0]
    log('gun %s holds %d rounds in clips of %d: the ammunition window steps by %d' % (gun, capacity, clip, step))


def hook(owner):
    previous = getattr(owner, 'as_setDataS')
    if getattr(previous, MARK, False):
        return False

    def as_setDataS(self, data, *args, **kwargs):
        try:
            fitted = fit_steps(data)
            if fitted:
                note(data, fitted)
        except Exception as error:
            log('step left as it was: %r' % (error,))
        return previous(self, data, *args, **kwargs)

    setattr(as_setDataS, MARK, True)
    owner.as_setDataS = as_setDataS
    return True


def install():
    if _state['installed']:
        return
    module = __import__(MODULE, fromlist=['TechnicalMaintenance'])
    hook(module.TechnicalMaintenance)
    _state['installed'] = True
    log('clip guns whose capacity is no whole number of clips get a fitting step in the ammunition window')


def retry():
    _state['tries'] += 1
    try:
        install()
    except Exception as error:
        if _state['tries'] >= RETRIES:
            log('not active: %r' % (error,))
            return
        try:
            import BigWorld
            BigWorld.callback(1.0, retry)
        except Exception:
            log('not active: %r' % (error,))


def init():
    retry()


def fini():
    pass
