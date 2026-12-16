import io
import json
import os
import sys

TAG = '[Player Name] '
ACCOUNT = 'offline_account'
BOOTSTRAP = 'gui.mods.offline_lan_0922.bootstrap'
CONFIG = os.path.join('.', 'mods', 'configs', 'offline_lan_0922', 'config.json')
MARK = '_player_name_shown'
RETRIES = 120
TARGETS = (
    ('gui.Scaleform.daapi.view.lobby.header.LobbyHeader', 'LobbyHeader', 'as_nameResponseS'),
    ('gui.Scaleform.daapi.view.lobby.header.AccountPopover', 'AccountPopover', 'as_setDataS'),
    ('gui.Scaleform.daapi.view.lobby.BadgesPage', 'BadgesPage', 'as_setStaticDataS'),
    ('gui.Scaleform.daapi.view.lobby.profile.ProfileSummary', 'ProfileSummary', 'as_setUserDataS'),
)
_state = {'hooked': set(), 'tries': 0, 'file': None, 'told': set()}


def log(text):
    try:
        sys.stdout.write(TAG + text + '\n')
    except Exception:
        pass


def file_name(path=None):
    path = path or CONFIG
    if _state['file'] is not None and _state['file'][0] == path:
        return _state['file'][1]
    name = None
    try:
        with io.open(path, encoding='utf-8-sig') as handle:
            name = json.load(handle).get('name')
    except Exception:
        name = None
    _state['file'] = (path, name)
    return name


def display_name():
    config = getattr(sys.modules.get(BOOTSTRAP), '_config', None)
    name = config.get('name') if isinstance(config, dict) else None
    if not name:
        name = file_name()
    if not isinstance(name, basestring):
        return None
    name = name.strip()
    if not name or name == ACCOUNT:
        return None
    return name


def escaped(name):
    return name.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def put(text, name):
    if ACCOUNT not in text:
        return text
    if '<' in text:
        name = escaped(name)
    if isinstance(text, unicode):
        if not isinstance(name, unicode):
            name = name.decode('utf-8', 'replace')
    elif isinstance(name, unicode):
        name = name.encode('utf-8')
    return text.replace(ACCOUNT, name)


def swap(value, name):
    if isinstance(value, basestring):
        return put(value, name)
    if isinstance(value, dict):
        for key in list(value.keys()):
            value[key] = swap(value[key], name)
        return value
    if isinstance(value, list):
        for index in range(len(value)):
            value[index] = swap(value[index], name)
        return value
    if isinstance(value, tuple):
        return tuple(swap(item, name) for item in value)
    return value


def hook(owner, method):
    previous = getattr(owner, method)
    if getattr(previous, MARK, False):
        return False

    def shown(self, data, *args, **kwargs):
        try:
            name = display_name()
            if name:
                data = swap(data, name)
        except Exception as error:
            if method not in _state['told']:
                _state['told'].add(method)
                log('name left as it was: %r' % (error,))
        return previous(self, data, *args, **kwargs)

    setattr(shown, MARK, True)
    setattr(owner, method, shown)
    return True


def install():
    missing = []
    for module_name, class_name, method in TARGETS:
        key = '%s.%s' % (class_name, method)
        if key in _state['hooked']:
            continue
        try:
            module = __import__(module_name, fromlist=[class_name])
            hook(getattr(module, class_name), method)
            _state['hooked'].add(key)
        except Exception as error:
            missing.append((key, error))
    if missing:
        raise RuntimeError(missing)
    log('the garage header, account menu, badges page and profile show the launcher name instead of %s' % ACCOUNT)


def retry():
    _state['tries'] += 1
    try:
        install()
    except Exception as error:
        if _state['tries'] >= RETRIES:
            log('not active everywhere: %r' % (error,))
            return
        try:
            import BigWorld
            BigWorld.callback(1.0, retry)
        except Exception:
            log('not active everywhere: %r' % (error,))


def init():
    retry()


def fini():
    pass
