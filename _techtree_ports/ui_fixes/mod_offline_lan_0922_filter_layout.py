import math
import sys

TAG = '[Filter Layout] '
MARK = '_filter_layout_hook'
DONE = '_filter_layout_done'
TILE_WIDTH = 45.0
TILE_HEIGHT = 34.0
STOCK_NATIONS = 10
_state = {'installed': False, 'reported': False}


def log(text):
    try:
        sys.stdout.write(TAG + text + '\n')
    except Exception:
        pass


def number(value, default=0.0):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def extra_height(count, list_width, list_y, label_y, tile_width, tile_height, gap_x, gap_y):
    room = max(1, int((label_y - list_y + gap_y) // (tile_height + gap_y)))
    per_row = int(math.ceil(STOCK_NATIONS / float(room)))
    if list_width >= tile_width:
        per_row = max(per_row, int((list_width + gap_x) // (tile_width + gap_x)))
    rows = int(math.ceil(count / float(per_row)))
    return max(0, rows - room) * (tile_height + gap_y), rows, room, per_row


def fit_nations(view, data):
    if getattr(view, DONE, False) or not view._isDAAPIInited():
        return
    nations = data.get('nations') if isinstance(data, dict) else None
    if not nations:
        return
    form = view.flashObject
    flags = form.listNationType
    label = form.lblVehicleLevel
    levels = form.listVehicleLevels
    shift, rows, room, per_row = extra_height(len(nations), number(flags.width), float(flags.y), float(label.y),
                                              number(flags.tileWidth, TILE_WIDTH), number(flags.tileHeight, TILE_HEIGHT),
                                              number(flags.horizontalGap), number(flags.verticalGap))
    setattr(view, DONE, True)
    if shift > 0:
        label.y = float(label.y) + shift
        levels.y = float(levels.y) + shift
    if not _state['reported']:
        _state['reported'] = True
        if shift > 0:
            log('%d nations need %d rows of %d flags, room for %d, tier section moved down %d px' % (
                len(nations), rows, per_row, room, shift))
        else:
            log('%d nations fit in %d rows of %d flags, nothing moved' % (len(nations), room, per_row))


def _wrap(owner, name):
    original = owner.__dict__[name]
    if getattr(original, MARK, False):
        return

    def wrapped(view, data, *args, **kwargs):
        result = original(view, data, *args, **kwargs)
        try:
            fit_nations(view, data)
        except Exception as error:
            if not _state['reported']:
                _state['reported'] = True
                log('popover left as it is: %s: %s' % (type(error).__name__, error))
        return result

    setattr(wrapped, MARK, True)
    wrapped.__name__ = name
    setattr(owner, name, wrapped)


def install():
    if _state['installed']:
        return
    from gui.Scaleform.daapi.view.meta.TankCarouselFilterPopoverMeta import TankCarouselFilterPopoverMeta
    _wrap(TankCarouselFilterPopoverMeta, 'as_setInitDataS')
    _state['installed'] = True
    log('vehicle filter popover sizing is active')


def init():
    try:
        install()
    except Exception as error:
        log('not active: %s' % error)


def fini():
    pass
