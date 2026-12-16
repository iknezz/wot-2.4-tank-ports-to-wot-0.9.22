import importlib.util
import os
import sys
import types
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ADDON = os.path.join(os.path.dirname(HERE), 'addon', 'mod_offline_lan_0922_lan_exteriors.py')


class Outfit(object):
    def __init__(self, descr=None):
        if descr == b'unknown-item':
            raise KeyError(40999)
        self.descr = descr or b''
        self.id = 40130 if self.descr.startswith(b'style') else 0

    def isHistorical(self):
        return self.descr.startswith(b'hist')

    def isEmpty(self):
        return not self.descr


class Player(object):
    isC11nHistorical = True


class CompoundAppearance(object):
    def __init__(self, vehicle):
        self.__vehicle = vehicle

    def __getVehicleOutfit(self):
        if not self.__vehicle:
            return Outfit()
        outfit = Outfit(self.__vehicle.publicInfo['outfit'])
        if not (self.__vehicle.isPlayerVehicle or outfit.isHistorical()) and sys.modules['BigWorld'].player().isC11nHistorical:
            outfit = Outfit()
        return outfit

    def applied(self):
        return self.__getVehicleOutfit()


class BattleRuntime(object):
    def __init__(self):
        self._records = {}
        self._next = 100

    def _create_remote(self, event):
        self._next += 1
        self._records[event['entity']] = {'engine_id': self._next, 'kind': event['kind'], 'local': False}
        return None


class Vehicle(object):
    def __init__(self, ident, outfit, own=False):
        self.id = ident
        self.publicInfo = {'outfit': outfit}
        self.isPlayerVehicle = own


def install_fakes():
    bigworld = types.ModuleType('BigWorld')
    bigworld.player = lambda: Player()
    bigworld.callback = lambda delay, function: 1
    bigworld.cancelCallback = lambda handle: None
    sys.modules['BigWorld'] = bigworld
    appearance = types.ModuleType('vehicle_systems.CompoundAppearance')
    appearance.CompoundAppearance = CompoundAppearance
    appearance.Outfit = Outfit
    sys.modules['vehicle_systems'] = types.ModuleType('vehicle_systems')
    sys.modules['vehicle_systems.CompoundAppearance'] = appearance
    for name in ('gui', 'gui.mods', 'gui.mods.offline_lan_0922'):
        sys.modules[name] = types.ModuleType(name)
    runtime = types.ModuleType('gui.mods.offline_lan_0922.battle_runtime')
    runtime.BattleRuntime = BattleRuntime
    sys.modules['gui.mods.offline_lan_0922.battle_runtime'] = runtime
    bootstrap = types.ModuleType('gui.mods.offline_lan_0922.bootstrap')
    bootstrap._client_mode = 'visible'
    sys.modules['gui.mods.offline_lan_0922.bootstrap'] = bootstrap


def load_addon():
    spec = importlib.util.spec_from_file_location('lan_exteriors_under_test', ADDON)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LanExteriorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        install_fakes()
        cls.stock = (CompoundAppearance.__dict__['_CompoundAppearance__getVehicleOutfit'],
                     BattleRuntime.__dict__['_create_remote'])

    def setUp(self):
        CompoundAppearance._CompoundAppearance__getVehicleOutfit = self.stock[0]
        BattleRuntime._create_remote = self.stock[1]
        self.addon = load_addon()
        self.runtime = BattleRuntime()

    def create(self, kind, ident):
        self.runtime._create_remote({'type': 'create', 'entity': '%s:%s' % (kind, ident), 'kind': kind, 'id': ident})
        return self.runtime._records['%s:%s' % (kind, ident)]['engine_id']

    def test_stock_client_hides_a_non_historical_style_of_another_player(self):
        engine_id = self.create('player', 7)
        shown = CompoundAppearance(Vehicle(engine_id, b'style40130')).applied()
        self.assertTrue(shown.isEmpty())

    def test_hooked_client_shows_the_lan_player_style_and_keeps_bots_and_own_tank_stock(self):
        self.assertTrue(self.addon.ensure_hooks())
        human = self.create('player', 7)
        bot = self.create('bot', 3)
        self.assertEqual(b'style40130', CompoundAppearance(Vehicle(human, b'style40130')).applied().descr)
        self.assertTrue(CompoundAppearance(Vehicle(bot, b'style40130')).applied().isEmpty())
        self.assertEqual(b'hist-camo', CompoundAppearance(Vehicle(bot, b'hist-camo')).applied().descr)
        self.assertEqual(b'paint', CompoundAppearance(Vehicle(999, b'paint', own=True)).applied().descr)

    def test_hooks_are_put_on_once(self):
        self.assertTrue(self.addon.ensure_hooks())
        getter = CompoundAppearance.__dict__['_CompoundAppearance__getVehicleOutfit']
        create = BattleRuntime.__dict__['_create_remote']
        second = load_addon()
        self.assertTrue(second.ensure_hooks())
        self.assertIs(getter, CompoundAppearance.__dict__['_CompoundAppearance__getVehicleOutfit'])
        self.assertIs(create, BattleRuntime.__dict__['_create_remote'])

    def test_a_new_battle_forgets_the_last_battle_players(self):
        self.assertTrue(self.addon.ensure_hooks())
        human = self.create('player', 7)
        self.runtime = BattleRuntime()
        self.runtime._next = 0
        bot = self.create('bot', 3)
        self.assertNotEqual(human, bot)
        self.assertFalse(self.addon.lan_human(Vehicle(human, b'style40130')))

    def test_an_outfit_this_pc_cannot_build_gives_the_default_look(self):
        self.assertTrue(self.addon.ensure_hooks())
        human = self.create('player', 7)
        self.assertTrue(CompoundAppearance(Vehicle(human, b'unknown-item')).applied().isEmpty())

    def test_an_empty_outfit_falls_back_to_stock(self):
        self.assertTrue(self.addon.ensure_hooks())
        human = self.create('player', 7)
        self.assertTrue(CompoundAppearance(Vehicle(human, b'')).applied().isEmpty())


if __name__ == '__main__':
    unittest.main(verbosity=2)
