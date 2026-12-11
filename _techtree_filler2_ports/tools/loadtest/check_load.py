import imp
import json
import os
import shutil
import sys
import tempfile
import traceback
import types
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import fake_math
import fake_resmgr

VERSION = '0.9.22.0.1'
WORK = os.path.join(tempfile.gettempdir(), 'ported_mods_loadtest')
SCRIPT_PARTS = ('common', 'client')
TREES = 'gui/flash/techtree'
OFFLINE_MOD = ('_internal', 'servers', '0.9.22', 'src', 'res', 'scripts', 'client', 'gui', 'mods', 'offline_lan_0922')
ADDON = ('scripts', 'client', 'gui', 'mods', 'mod_offline_lan_0922_ported_tanks.pyc')
REGISTRIES = ('scripts', 'client', 'gui', 'mods', 'ported_vehicles')
CUSTOMIZATION_KINDS = ('paints', 'camouflages', 'decals', 'modifications', 'styles')
MOCKED = []


class Mock(object):
    def __init__(self, name='mock', *args, **kwargs):
        object.__setattr__(self, '_name', name if isinstance(name, str) else 'mock')

    def __getattr__(self, name):
        if name.startswith('__') and name.endswith('__'):
            raise AttributeError(name)
        return Mock(self._name + '.' + name)

    def __call__(self, *args, **kwargs):
        return Mock(self._name + '()')

    def __iter__(self):
        return iter(())

    def __nonzero__(self):
        return False

    def __len__(self):
        return 0

    def __int__(self):
        return 0

    def __float__(self):
        return 0.0

    def __getitem__(self, key):
        return Mock(self._name + '[]')

    def __setitem__(self, key, value):
        pass

    def __contains__(self, key):
        return False

    def __or__(self, other):
        return self

    __ror__ = __and__ = __rand__ = __add__ = __radd__ = __sub__ = __mul__ = __or__

    def __repr__(self):
        return '<Mock %s>' % self._name


class MockModule(types.ModuleType):
    def __getattr__(self, name):
        if name.startswith('__') and name.endswith('__'):
            raise AttributeError(name)
        value = Mock(self.__name__ + '.' + name)
        setattr(self, name, value)
        return value


def make_bigworld():
    module = MockModule('BigWorld')
    module.component = 'client'
    module.time = lambda: 0.0
    module.serverTime = lambda: 0.0
    module.isPlayerAvatar = lambda: False
    module.player = lambda: None
    module.entities = {}
    module.callback = lambda *args, **kwargs: 0
    module.cancelCallback = lambda *args, **kwargs: None
    module.wg_getProductVersion = lambda: VERSION
    module.getWatcher = lambda *args: ''
    module.isRelease = lambda: True

    def log(*args, **kwargs):
        if args and str(args[0]).upper().startswith(('ERROR', 'CRITICAL')):
            sys.stderr.write('[log] %r\n' % (args,))
    for name in ('logError', 'logWarning', 'logInfo', 'logDebug', 'logTrace', 'logCritical', 'logNotice', 'logHack'):
        setattr(module, name, log)
    return module


def make_resmgr():
    module = MockModule('ResMgr')
    for name in ('openSection', 'isFile', 'isDir', 'purge', 'resolveToAbsolutePath', 'activeConsumer'):
        setattr(module, name, getattr(fake_resmgr, name))
    module.DataSection = fake_resmgr.DataSection
    return module


def make_math():
    module = MockModule('Math')
    for name in ('Vector2', 'Vector3', 'Vector4', 'Matrix'):
        setattr(module, name, getattr(fake_math, name))
    return module


STUBS = {'BigWorld': make_bigworld, 'ResMgr': make_resmgr, 'Math': make_math}


class Finder(object):
    def find_module(self, fullname, path=None):
        if fullname in STUBS:
            return self
        if path is None and '.' not in fullname:
            if fullname in sys.builtin_module_names:
                return None
            try:
                found = imp.find_module(fullname, sys.path)
            except ImportError:
                return self
            if found[0]:
                found[0].close()
        return None

    def load_module(self, fullname):
        if fullname in sys.modules:
            return sys.modules[fullname]
        if fullname in STUBS:
            module = STUBS[fullname]()
        else:
            module = MockModule(fullname)
            MOCKED.append(fullname)
        module.__loader__ = self
        module.__file__ = '<stub %s>' % fullname
        sys.modules[fullname] = module
        return module


def game_scripts(game):
    package = os.path.join(game, 'res', 'packages', 'scripts.pkg')
    target = os.path.join(WORK, 'scripts')
    stamp = os.path.join(WORK, 'scripts.stamp')
    signature = '%d %d' % (os.path.getsize(package), int(os.path.getmtime(package)))
    if os.path.isdir(target) and os.path.exists(stamp) and open(stamp).read() == signature:
        return target
    if os.path.isdir(target):
        shutil.rmtree(target)
    with zipfile.ZipFile(package) as archive:
        for info in archive.infolist():
            parts = info.filename.split('/')
            if len(parts) < 3 or parts[0] != 'scripts' or parts[1] not in SCRIPT_PARTS or parts[2] == 'Lib':
                continue
            if not info.filename.endswith('.pyc'):
                continue
            path = os.path.join(target, *parts[1:])
            if not os.path.isdir(os.path.dirname(path)):
                os.makedirs(os.path.dirname(path))
            with open(path, 'wb') as handle:
                handle.write(archive.read(info))
    with open(stamp, 'w') as handle:
        handle.write(signature)
    return target


def build_pyroot(scripts, mods):
    root = os.path.join(WORK, 'pyroot')
    if os.path.isdir(root):
        shutil.rmtree(root)
    for part in SCRIPT_PARTS:
        shutil.copytree(os.path.join(scripts, part), os.path.join(root, part))
        base = os.path.join(mods, 'scripts', part)
        for folder, dirs, files in os.walk(base):
            for name in files:
                if name.endswith('.pyc') or name.endswith('.py'):
                    source = os.path.join(folder, name)
                    target = os.path.join(root, part, os.path.relpath(source, base))
                    if not os.path.isdir(os.path.dirname(target)):
                        os.makedirs(os.path.dirname(target))
                    shutil.copyfile(source, target)
    return root


def load_vehicles(nations, vehicles, only):
    failures = []
    total = 0
    for nation_id, nation in enumerate(nations.NAMES):
        if only and nation not in only:
            continue
        listing = vehicles.g_list.getList(nation_id)
        for type_id in sorted(listing):
            total += 1
            try:
                vehicle = vehicles.g_cache.vehicle(nation_id, type_id)
                for turrets in vehicle.turrets:
                    for turret in turrets:
                        for gun in turret.guns:
                            for shot in gun.shots:
                                shot.shell.kind
            except Exception:
                failures.append(('%s:%s' % (nation, listing[type_id].name), traceback.format_exc()))
        print '%s: %d vehicles' % (nation, len(listing))
    return total, failures


def tree_settings(shared):
    found = {}
    for _, settings in shared['settings-set'].items():
        values = {}
        for _, item in settings.items():
            values[item.readString('name').strip()] = item.readString('value').strip()
        found[settings.asString.strip()] = values.get('hasRoot') == 'True'
    return found


def check_tree(nation, nation_id, vehicles, has_root, announced):
    problems = []
    path = '%s/%s-tree.xml' % (TREES, nation)
    tree = fake_resmgr.openSection(path)
    if tree is None:
        return ['%s cannot be read' % path], 0
    settings = tree.readString('settings').strip()
    if settings not in has_root:
        return ['%s: settings %r are not in tree-shared.xml' % (path, settings)], 0
    rows = tree['grid'].readInt('rows')
    columns = tree['grid'].readInt('columns')
    known = set(item.name.split(':')[-1] for item in vehicles.g_list.getList(nation_id).itervalues()) | announced
    cells = {}
    count = 0
    for name, node in tree['nodes'].items():
        count += 1
        row, column = node.readInt('row'), node.readInt('column')
        if name not in known:
            problems.append('%s: %s is not a %s vehicle' % (path, name, nation))
        if has_root[settings] and row > 1 and column == 1:
            problems.append('%s: %s is in column 1 at row %d, only the root may be there, at row 1' % (path, name, row))
        elif row < 1 or column < 1 or row > rows or column > columns:
            problems.append('%s: %s at row %d, column %d is outside the %d x %d grid' % (path, name, row, column, rows, columns))
        if (row, column) in cells:
            problems.append('%s: %s and %s share row %d, column %d' % (path, cells[(row, column)], name, row, column))
        cells[(row, column)] = name
        lines = node['lines']
        for line in (lines.keys() if lines is not None else []):
            if line not in known:
                problems.append('%s: line %s -> %s points at no %s vehicle' % (path, name, line, nation))
    return problems, count


def check_trees(nations, vehicles):
    shared = fake_resmgr.openSection(TREES + '/tree-shared.xml')
    if shared is None:
        return ['tree-shared.xml cannot be read']
    has_root = tree_settings(shared)
    announced = set(shared['announcements'].keys()) if shared['announcements'] is not None else set()
    problems = []
    listed = [section.asString.strip() for section in shared['available-nations'].values()]
    for nation in listed:
        if nation not in nations.INDICES:
            problems.append('tree-shared.xml lists %s, which is no nation' % nation)
            continue
        found, count = check_tree(nation, nations.INDICES[nation], vehicles, has_root, announced)
        problems += found
        print 'tree %s: %d nodes%s' % (nation, count, ', %d problem(s)' % len(found) if found else '')
    return problems


def offline_catalogue(game, mods):
    path = os.path.join(game, *(OFFLINE_MOD + ('price_catalogue.py',)))
    if not os.path.isfile(path):
        return None, 'there is no offline mod price list at %s' % path
    catalogue = imp.load_source('offline_price_catalogue', path)
    addon_path = os.path.join(mods, *ADDON)
    if not os.path.isfile(addon_path):
        return catalogue, 'the offline mod prices (no add-on in the tested folder)'
    addon = imp.load_compiled('ported_tanks_addon', addon_path)
    addon.log = lambda text: None
    folder = os.path.join(mods, *REGISTRIES)
    registries = {}
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
        if name.lower().endswith('.json'):
            with open(os.path.join(folder, name), 'rb') as handle:
                registries[name] = json.load(handle)
    addon.merge_prices(catalogue, registries)
    return catalogue, 'the offline mod prices with what the add-on adds from %d registries' % len(registries)


def check_customization_prices(game, mods, vehicles):
    catalogue, source = offline_catalogue(game, mods)
    if catalogue is None:
        print 'customization prices not checked: %s' % source
        return []
    problems = []
    count = 0
    cache = vehicles.g_cache.customization20()
    for kind in CUSTOMIZATION_KINDS:
        for identifier, item in sorted(getattr(cache, kind).items()):
            count += 1
            if catalogue.CUSTOMIZATION_GROUP_PRICES.get(item.priceGroup) is None:
                problems.append('%s %d: unknown customization price group %r' % (kind, identifier, item.priceGroup))
    print 'customization prices: %d items checked against %s' % (count, source)
    return problems


def check_suspensions(nations, vehicles, only):
    problems = []
    for nation_id, nation in enumerate(nations.NAMES):
        if only and nation not in only:
            continue
        listing = vehicles.g_list.getList(nation_id)
        for type_id in sorted(listing):
            try:
                vehicle = vehicles.g_cache.vehicle(nation_id, type_id)
            except Exception:
                continue
            for chassis in vehicle.chassis:
                ground = getattr(chassis, 'groundNodes', None)
                if ground is None or not (len(ground.groups) or len(ground.nodes)):
                    continue
                if getattr(chassis, 'trackParams', None) is None:
                    problems.append('%s chassis %s has groundNodes but neither trackNodes nor splineDesc, so it has no '
                                    'track params and the tank stops in model_assembler.createSuspension when it enters a '
                                    'battle' % (listing[type_id].name, chassis.name))
    return problems


def main(argv):
    if len(argv) < 2:
        raise SystemExit('usage: check_load.py <game folder> [<res_mods folder>] [<nation,nation>]')
    game = os.path.abspath(argv[1])
    mods = os.path.abspath(argv[2]) if len(argv) > 2 and argv[2] else os.path.join(game, 'res_mods', VERSION)
    only = set(argv[3].split(',')) if len(argv) > 3 and argv[3] else None
    if not os.path.isdir(WORK):
        os.makedirs(WORK)
    fake_resmgr.VFS = fake_resmgr.Vfs(game, mods, os.path.join(WORK, 'pkg_index.pickle'))
    root = build_pyroot(game_scripts(game), mods)
    sys.path[1:1] = [os.path.join(root, part) for part in SCRIPT_PARTS]
    sys.meta_path.insert(0, Finder())
    print 'testing %s over %s' % (mods, os.path.join(game, 'res'))
    import nations
    import items
    items._g_itemTypes = items._readItemTypes()
    from items import stun
    stun.init()
    from items import vehicles
    vehicles.init(False, None)
    total, failures = load_vehicles(nations, vehicles, only)
    print 'loaded %d vehicles, %d failed' % (total, len(failures))
    for name, text in failures:
        print '==== %s' % name
        print text.rstrip()[-1500:]
    broken = len(failures)
    for label, prices in (('items.init(True, None)', None), ('items.init(True, prices)', {})):
        try:
            items.init(True, prices)
            print '%s: passed' % label
        except Exception:
            broken += 1
            print '%s: FAILED' % label
            print traceback.format_exc().rstrip()[-3000:]
    from items import tankmen
    for nation_id, nation in enumerate(nations.NAMES):
        try:
            tankmen.getNationConfig(nation_id)
        except Exception:
            broken += 1
            print 'crew %s: FAILED' % nation
            print traceback.format_exc().rstrip()[-2000:]
    print 'crews of %d nations read' % len(nations.NAMES)
    try:
        problems = check_customization_prices(game, mods, vehicles)
    except Exception:
        problems = ['the check itself failed:\n' + traceback.format_exc().rstrip()[-2000:]]
    for problem in problems:
        print 'price problem: %s' % problem
    broken += len(problems)
    problems = check_trees(nations, vehicles)
    for problem in problems:
        print 'tree problem: %s' % problem
    broken += len(problems)
    problems = check_suspensions(nations, vehicles, only)
    for problem in problems:
        print 'suspension problem: %s' % problem
    broken += len(problems)
    if MOCKED:
        print 'engine modules replaced by stand-ins: %s' % ', '.join(sorted(set(MOCKED)))
    print 'RESULT: %s' % ('every definition loads' if not broken else '%d problem(s)' % broken)
    return 1 if broken else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
