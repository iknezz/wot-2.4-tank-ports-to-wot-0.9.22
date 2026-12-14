import sys

TAG = '[Paints and Camos] '
FOLDER = 'scripts/item_defs/customization/'
KINDS = (('paint', 'paints', 'PaintItem'), ('camouflage', 'camouflages', 'CamouflageItem'), ('style', 'styles', 'StyleItem'))
FILE = FOLDER + '%s/ported_%s.xml'
COMMON = 'all'
MARK = '_paints_and_camos_hook'
_state = {'cache': None, 'counts': {}, 'problems': []}


def log(text):
    try:
        sys.stdout.write(TAG + text + '\n')
    except Exception:
        pass


def section_ids(section, kind):
    found = []
    for name, group in section.items():
        if name != 'itemGroup':
            continue
        for item_name, item in group.items():
            if item_name == kind:
                found.append(item.readInt('id', 0))
    return found


def read_file(resmgr, readers, cache, item_class, kind, folder, scope):
    path = FILE % (folder, scope)
    section = resmgr.openSection(path)
    if section is None:
        return None
    try:
        storage = getattr(cache, folder)
        identifiers = section_ids(section, kind)
        taken = sorted(set(i for i in identifiers if i in storage))
        if taken:
            raise ValueError('%s: %d id(s) are already in the game, first %d; nothing of this file was added'
                             % (path, len(taken), taken[0]))
        before = len(storage)
        readers._readItems(cache, item_class, (None, path), section, kind, storage)
        return len(storage) - before
    finally:
        try:
            resmgr.purge(path)
        except Exception:
            pass


def scopes(nations):
    return [COMMON] + [name for name in nations.NAMES]


def inject(cache=None):
    import ResMgr
    import nations
    from items import vehicles
    from items.readers import c11n_readers
    from items.components import c11n_components
    if cache is None:
        cache = vehicles.g_cache.customization20()
    if _state['cache'] is cache:
        return _state['counts']
    counts = {}
    problems = []
    for kind, folder, class_name in KINDS:
        total = 0
        for scope in scopes(nations):
            try:
                added = read_file(ResMgr, c11n_readers, cache, getattr(c11n_components, class_name), kind, folder, scope)
            except Exception as error:
                problems.append('%s %s: %s' % (folder, scope, error))
                continue
            if added:
                total += added
        counts[folder] = total
    _state['cache'] = cache
    _state['counts'] = counts
    _state['problems'] = problems
    log('%d paints, %d camouflages and %d preset styles added to the Exterior screen'
        % (counts.get('paints', 0), counts.get('camouflages', 0), counts.get('styles', 0)))
    for problem in problems:
        log('not added: %s' % problem)
    return counts


def ensure():
    try:
        inject()
        return True
    except Exception as error:
        log('items not added yet: %s' % error)
        return False


def hook_bootstrap():
    from gui.mods.offline_lan_0922 import bootstrap
    original = bootstrap._selected_vehicle
    if getattr(original, MARK, False):
        return

    def selected_vehicle(*args, **kwargs):
        ensure()
        return original(*args, **kwargs)
    setattr(selected_vehicle, MARK, True)
    bootstrap._selected_vehicle = selected_vehicle


def init():
    ensure()
    try:
        hook_bootstrap()
    except Exception as error:
        log('the offline mod was not found, prices come from the game alone: %s' % error)


def fini():
    pass
