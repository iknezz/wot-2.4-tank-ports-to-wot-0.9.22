import sys

TAG = '[Tree Owned] '
MARK = '_tree_owned_hook'
_state = {'installed': False, 'codes': (), 'shown': set(), 'reported': False}


def log(text):
    try:
        sys.stdout.write(TAG + text + '\n')
    except Exception:
        pass


def tree_loader_code(tree_class):
    loader = tree_class.__dict__['load']
    code = getattr(loader, '__code__', None)
    if code is None or code.co_name != 'load' or 'techtree' not in code.co_filename.replace('\\', '/'):
        raise RuntimeError('NationTreeData.load is not the stock tree loader')
    return code


def owned(vehicle):
    try:
        return bool(vehicle.isInInventory)
    except Exception:
        return False


def asked_by_tree(depth):
    try:
        return sys._getframe(depth).f_code in _state['codes']
    except Exception:
        return False


def note(vehicle):
    try:
        name = vehicle.name
    except Exception:
        name = '?'
    if name not in _state['shown']:
        _state['shown'].add(name)
        if not _state['reported']:
            _state['reported'] = True
            log('owned tank the shop hides is shown in the tech tree: %s' % name)


def hook_hidden(vehicle_class):
    current = vehicle_class.isHidden
    if getattr(current.fget, MARK, False):
        return
    read = current.fget

    def is_hidden(vehicle):
        hidden = read(vehicle)
        if hidden and asked_by_tree(2) and owned(vehicle):
            note(vehicle)
            return False
        return hidden

    setattr(is_hidden, MARK, True)
    vehicle_class.isHidden = property(is_hidden)


def install():
    if _state['installed']:
        return
    from gui.Scaleform.daapi.view.lobby.techtree.data import NationTreeData
    from gui.shared.gui_items.Vehicle import Vehicle
    _state['codes'] = (tree_loader_code(NationTreeData),)
    hook_hidden(Vehicle)
    _state['installed'] = True
    log('owned tanks the shop no longer sells are shown in the tech tree')


def init():
    try:
        install()
    except Exception as error:
        log('not active: %s' % error)


def fini():
    pass
