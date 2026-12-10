import sys

TAG = '[Store Layout] '
STOCK_ROWS = 6
MARK = '_store_layout_hook'
_state = {'installed': False, 'base': {}, 'reported': False}


def log(text):
    try:
        sys.stdout.write(TAG + text + '\n')
    except Exception:
        pass


def fit_menu(view):
    if not view._isDAAPIInited():
        return
    menu = view.flashObject.form.menu
    entries = menu.dataProvider
    if not entries:
        return
    extra = max(0, len(entries) - STOCK_ROWS)
    height = float(menu.height)
    base = _state['base'].setdefault(view.getName(), height)
    target = base + extra * (float(menu.rowHeight) + float(menu.gap))
    if abs(height - target) > 0.5:
        menu.height = target
        if not _state['reported']:
            _state['reported'] = True
            log('menu height %d -> %d for %d categories' % (height, target, len(entries)))


def _wrap(owner, name):
    original = owner.__dict__[name]
    if getattr(original, MARK, False):
        return

    def wrapped(view, *args, **kwargs):
        result = original(view, *args, **kwargs)
        try:
            fit_menu(view)
        except Exception as error:
            if not _state['reported']:
                _state['reported'] = True
                log('menu left as it is: %s' % error)
        return result

    setattr(wrapped, MARK, True)
    wrapped.__name__ = name
    setattr(owner, name, wrapped)


def install():
    if _state['installed']:
        return
    from gui.Scaleform.daapi.view.meta.StoreComponentMeta import StoreComponentMeta
    _wrap(StoreComponentMeta, 'as_initFiltersDataS')
    _wrap(StoreComponentMeta, 'as_setFilterOptionsS')
    _state['installed'] = True
    log('store filter menu sizing is active')


def init():
    try:
        install()
    except Exception as error:
        log('not active: %s' % error)


def fini():
    pass
