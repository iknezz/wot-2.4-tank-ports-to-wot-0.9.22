import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
PACK = os.path.dirname(HERE)
ADDON = os.path.join(PACK, 'addon')
ADDON_NAME = 'mod_offline_lan_0922_engine_updates'
PACKAGE = 'gui.mods.offline_lan_0922'
MODE_ENV = 'OFFLINE_LAN_0922_CLIENT_MODE'
CLIENT_MODULES = (
    'worker_diagnostics', 'native_input_diagnostics', 'collision_flags', 'destructibles_sensor', 'native_engine_query',
    'native_world', 'bot_runtime', 'battle_runtime', 'ai.adapter', 'ai.driver', 'ai.local_height', 'ai.navigation',
    'ai.traffic', 'battle_visibility', 'bot_tactics_runtime', 'native_control_core', 'native_destructibles',
    'native_navigation', 'native_navigation_query', 'native_weapons', 'spg_positions', 'vehicle_physics',
    'world_collision', 'snapshot_sync', 'lan_client', 'compat')


def client_root(argv):
    for index, value in enumerate(argv):
        if value == '--client' and index + 1 < len(argv):
            return argv[index + 1]
    return os.environ.get('OFFLINE_MOD_CLIENT', '')


def setup(root, mode=None):
    sys.dont_write_bytecode = True
    if not os.path.isdir(os.path.join(root, 'gui', 'mods', 'offline_lan_0922')):
        raise SystemExit('pass --client <folder holding gui\\mods\\offline_lan_0922 of the offline mod>')
    for name, sub in (('gui', 'gui'), ('gui.mods', os.path.join('gui', 'mods'))):
        module = types.ModuleType(name)
        module.__path__ = [os.path.join(root, sub)]
        sys.modules[name] = module
    sys.modules['gui'].mods = sys.modules['gui.mods']
    if mode is None:
        os.environ.pop(MODE_ENV, None)
    else:
        os.environ[MODE_ENV] = mode
    if ADDON not in sys.path:
        sys.path.insert(0, ADDON)


def import_client(names=CLIENT_MODULES):
    import importlib
    loaded = {}
    failed = {}
    for name in names:
        try:
            loaded[name] = importlib.import_module(PACKAGE + '.' + name)
        except Exception as error:
            failed[name] = '%s: %s' % (type(error).__name__, error)
    return loaded, failed


def addon(config=None):
    import importlib
    module = importlib.import_module(ADDON_NAME)
    if config is not None:
        cleaned, notes = module.clean_config(config)
        module._state['config'] = cleaned
    return module
