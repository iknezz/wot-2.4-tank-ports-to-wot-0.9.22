import argparse
import imp
import json
import os
import socket
import subprocess
import sys
import threading
import time
import types
import unittest
import zipfile

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLE = os.path.dirname(HERE)
GAME = os.path.dirname(BUNDLE)
BUILD = os.path.join(BUNDLE, 'build')
ADDON = os.path.join(BUNDLE, 'addon', 'mod_offline_lan_0922_friends_platoons.py')
OFFLINE_CLIENT = os.path.join(GAME, '_internal', 'servers', '0.9.22', 'src', 'res', 'scripts', 'client')
PARTS = ('client', 'client_common', 'common')
WHOLE = [
    'PostProcessing', 'post_processing', 'AvatarInputHandler', 'Vibroeffects', 'LightFx', 'VOIP', 'WebBrowser',
    'CombatEquipmentManager', 'Vehicle', 'VehicleEffects', 'ProjectileMover', 'TriggersManager', 'MapActivities',
    'FlockManager', 'vehicle_systems', 'AreaDestructibles', 'DestructiblesCache', 'BattleReplay', 'SoundGroups',
    'MusicControllerWWISE', 'Avatar', 'AvatarPositionControl', 'DetachedTurret', 'ClientArena', 'physics_shared',
    'Weather', 'helpers.EffectsList', 'helpers.bound_effects', 'helpers.trajectory_drawer',
    'gui.ClientHangarSpace', 'VehicleStickers', 'CustomEffect', 'CustomEffectManager', 'AuxiliaryFx', 'FX',
    'Flock', 'OfflineMapCreator', 'battleground', 'AimSound', 'GasAttack', 'TmpConsoleCmds']
ENV = {'callbacks': [], 'messages': [], 'asked': [], 'answers': [], 'joins': []}


def stock_scripts(game):
    package = os.path.join(game, 'res', 'packages', 'scripts.pkg')
    target = os.path.join(BUILD, 'stock_scripts')
    stamp = os.path.join(BUILD, 'stock_scripts.stamp')
    signature = '%d %d' % (os.path.getsize(package), int(os.path.getmtime(package)))
    if os.path.isdir(target) and os.path.exists(stamp) and open(stamp).read() == signature:
        return target
    archive = zipfile.ZipFile(package)
    for info in archive.infolist():
        parts = info.filename.split('/')
        if len(parts) < 3 or parts[0] != 'scripts' or parts[1] not in PARTS or not info.filename.endswith('.pyc'):
            continue
        path = os.path.join(target, *parts[1:])
        if not os.path.isdir(os.path.dirname(path)):
            os.makedirs(os.path.dirname(path))
        with open(path, 'wb') as handle:
            handle.write(archive.read(info))
    with open(stamp, 'w') as handle:
        handle.write(signature)
    return target


def callback(delay, function):
    ENV['callbacks'].append(function)
    return len(ENV['callbacks'])


def pump(seconds=0.6, until=None):
    deadline = time.time() + seconds
    while True:
        pending = ENV['callbacks']
        ENV['callbacks'] = []
        for function in pending:
            function()
        if until is not None and until():
            return True
        if time.time() > deadline:
            return until is None
        time.sleep(0.03)


class Whole(object):

    def __init__(self, loader_module):
        self.mock = loader_module

    def find_module(self, fullname, path=None):
        for name in WHOLE:
            if fullname == name or fullname.startswith(name + '.'):
                return self
        return None

    def load_module(self, fullname):
        if fullname in sys.modules:
            return sys.modules[fullname]
        module = self.mock(fullname)
        module.__path__ = []
        module.__loader__ = self
        module.__file__ = '<whole %s>' % fullname
        sys.modules[fullname] = module
        return module


class Account(object):

    def __init__(self):
        from ClientUnitMgr import ClientUnitMgr
        self.databaseID = 1
        self.name = 'Anna'
        self.base = None
        self.unitMgr = ClientUnitMgr(self)
        self.events = []
        manager = self.unitMgr
        manager.onUnitJoined += lambda *args: self.events.append(('joined',) + args)
        manager.onUnitLeft += lambda *args: self.events.append(('left',) + args)
        manager.onUnitResponseReceived += lambda *args: self.events.append(('ok',) + args)
        manager.onUnitErrorReceived += lambda *args: self.events.append(('error',) + args)


class Session(object):

    def __init__(self, port):
        self._config = {'host': '127.0.0.1', 'port': port, 'name': 'Anna'}
        self._postbattle_store = type('Store', (), {'account_key': 'key-Anna'})()
        self.state = 'ready_to_join'
        self.client = None
        self._picker_open = False
        self.left = 0
        self.watchdog = 0

    def _schedule_round_end_watchdog(self):
        self.watchdog += 1
        return True

    def _rejoin_room(self, user_requested=True):
        ENV['joins'].append(bool(user_requested))
        self.client = object()
        self.state = 'waiting'
        return True

    def _publish_selected_vehicle(self):
        return True

    def leave_room(self):
        self.left += 1
        self.client = None
        self.state = 'ready_to_join'
        return True


class Header(object):

    def __init__(self):
        self.shown = []
        self.flashObject = self

    def _isDAAPIInited(self):
        return True

    def as_disableFightButton(self, value):
        self.shown.append(bool(value))

    def as_disableFightButtonS(self, value):
        from gui.Scaleform.daapi.view.lobby.header.LobbyHeader import LobbyHeader
        return call(LobbyHeader, 'as_disableFightButtonS', self, value)


class Server(object):

    def __init__(self, python3, fixtures):
        script = os.path.join(HERE, 'room_server.py')
        self.log = open(os.path.join(BUILD, 'test_client_server.log'), 'w')
        self.process = subprocess.Popen([python3, '-B', script, '--fixtures', fixtures], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.replies = []
        self.thread = threading.Thread(target=self.read)
        self.thread.daemon = True
        self.thread.start()
        self.port = self.wait()['port']

    def read(self):
        for line in iter(self.process.stdout.readline, ''):
            if line.startswith('@@'):
                self.replies.append(json.loads(line[2:]))
            else:
                self.log.write(line)
        self.log.flush()

    def wait(self, seconds=60.0):
        deadline = time.time() + seconds
        while not self.replies:
            if time.time() > deadline or self.process.poll() is not None:
                raise AssertionError('the room server did not answer')
            time.sleep(0.05)
        return self.replies.pop(0)

    def ask(self, **command):
        self.process.stdin.write(json.dumps(command) + '\n')
        self.process.stdin.flush()
        return self.wait()

    def close(self):
        try:
            self.process.stdin.write(json.dumps({'cmd': 'quit'}) + '\n')
            self.process.stdin.flush()
            self.process.wait()
        except Exception:
            self.process.kill()
        self.log.close()


class Peer(object):

    def __init__(self, port, name, vehicle):
        self.sock = socket.create_connection(('127.0.0.1', port), 5.0)
        self.buffer = ''
        self.seen = []
        self.send({'type': 'hello', 'role': 'friends_platoons', 'name': name, 'account_key': 'key-' + name,
                   'vehicle': vehicle})
        self.id = self.expect('welcome')['id']

    def send(self, message):
        self.sock.sendall(json.dumps(message) + '\n')

    def expect(self, kind, check=None, seconds=8.0):
        deadline = time.time() + seconds
        while True:
            for index, message in enumerate(self.seen):
                if message.get('type') == kind and (check is None or check(message)):
                    del self.seen[:index + 1]
                    return message
            if time.time() > deadline:
                raise AssertionError('no %s message; seen %s' % (kind, [m.get('type') for m in self.seen]))
            pump(0.05)
            self.sock.settimeout(0.05)
            try:
                chunk = self.sock.recv(1 << 16)
            except socket.timeout:
                continue
            self.buffer += chunk
            while '\n' in self.buffer:
                line, _, self.buffer = self.buffer.partition('\n')
                if line.strip():
                    self.seen.append(json.loads(line))


def prepare(args):
    sys.path.insert(0, args.loadtest)
    import check_load
    import fake_resmgr
    scripts = stock_scripts(args.game)
    empty = os.path.join(BUILD, 'empty_res_mods')
    if not os.path.isdir(empty):
        os.makedirs(empty)
    fake_resmgr.VFS = fake_resmgr.Vfs(args.game, empty, os.path.join(BUILD, 'vfs.cache'))
    stock_bigworld = check_load.make_bigworld

    def make_bigworld():
        module = stock_bigworld()
        module.wg_getPreferencesFilePath = lambda *a: os.path.join(BUILD, 'prefs', 'preferences.xml')
        module.callback = callback
        module.player = lambda: ENV.get('account')
        return module

    check_load.STUBS['BigWorld'] = make_bigworld
    sys.meta_path.insert(0, check_load.Finder())
    sys.meta_path.insert(0, Whole(check_load.MockModule))
    for part in PARTS:
        sys.path.insert(0, os.path.join(scripts, part))
    sys.path.append(OFFLINE_CLIENT)
    import nations
    import items
    items._g_itemTypes = items._readItemTypes()
    from items import stun
    stun.init()
    from items import vehicles
    vehicles.init(False, None)
    ENV['server'] = Server(args.python3, args.fixtures)
    ENV['vehicle'] = str(ENV['server'].ask(cmd='vehicle', tier=6)['vehicle'])
    ENV['other'] = str(ENV['server'].ask(cmd='vehicle', tier=7)['vehicle'])
    nation, vehicle = vehicles.g_list.getIDsByName(ENV['vehicle'])
    compact = vehicles.makeIntCompactDescrByID('vehicle', nation, vehicle)
    import CurrentVehicle as current
    item = type('Item', (), {})()
    item.descriptor = type('Descriptor', (), {'type': type('Type', (), {'name': ENV['vehicle']})()})()
    item.intCD = compact
    item.invID = 42
    import gui.mods
    gui.mods.__path__.append(os.path.join(OFFLINE_CLIENT, 'gui', 'mods'))
    from gui.mods.offline_lan_0922 import queue_ui
    ENV['lan_room'] = []
    ENV['join_ui'] = queue_ui.JoinButtonUI(lambda map_id=None, action=None: ENV['lan_room'].append(action))
    ENV['join_ui'].install()
    current.g_currentVehicle = type('Current', (), {'item': item})()
    ENV['compact'] = compact
    ENV['account'] = Account()
    ENV['session'] = Session(ENV['server'].port)
    boot = types.ModuleType('gui.mods.offline_lan_0922.bootstrap')
    boot._client_mode = None
    boot._session = ENV['session']
    boot._config = ENV['session']._config
    ENV['boot'] = boot
    try:
        from gui.mods.offline_lan_0922 import battle_runtime
        ENV['runtime'] = 'real'
    except Exception as error:
        ENV['runtime'] = 'not importable here: %r' % (error,)
    addon = imp.load_source('mod_offline_lan_0922_friends_platoons', ADDON)
    ENV['addon'] = addon
    ENV['lobby_file'] = os.path.join(BUILD, 'friends_platoons_lobby.json')
    if os.path.exists(ENV['lobby_file']):
        os.remove(ENV['lobby_file'])
    addon.lobby_path = lambda: ENV['lobby_file']
    addon.tell = lambda key, kind='Information', **fields: ENV['messages'].append((key, fields))

    def ask(title, text, submit, close, answer):
        ENV['asked'].append((title, text, submit, close))
        answer(ENV['answers'].pop(0))

    addon.ask = ask


def addon():
    return ENV['addon']


def call(owner, name, *args):
    return ENV['addon'].raw(owner, name)(*args)


class A_WorkerTests(unittest.TestCase):

    def test_1_nothing_happens_in_the_hidden_worker_or_before_the_session(self):
        module = addon()
        module.init()
        pump(0.6)
        self.assertIsNone(module._state['channel'])
        from ClientUnitMgr import ClientUnitMgr
        self.assertFalse(module._hooked(module.raw(ClientUnitMgr, '_callAPI')))
        sys.modules[module.BOOTSTRAP] = ENV['boot']
        ENV['boot']._client_mode = module.WORKER_MODE
        pump(0.6)
        self.assertIsNone(module._state['channel'])
        self.assertFalse(module._hooked(module.raw(ClientUnitMgr, '_callAPI')))
        ENV['boot']._client_mode = None


class B_FlowTests(unittest.TestCase):

    def manager(self):
        return ENV['account'].unitMgr

    def players(self):
        return self.manager().unit.getPlayers()

    def names(self):
        return sorted(row['nickName'] for row in self.players().values())

    def test_2_hooks_sit_on_the_real_classes_over_the_offline_mod(self):
        module = addon()
        sys.modules[module.BOOTSTRAP] = ENV['boot']
        self.assertTrue(pump(8.0, module.online))
        from ClientUnitMgr import ClientUnitMgr
        from gui.Scaleform.daapi.view.lobby.header.LobbyHeader import LobbyHeader
        from gui.Scaleform.daapi.view.lobby.header.SquadTypeSelectPopover import SquadTypeSelectPopover
        from gui.Scaleform.daapi.view.lobby.prb_windows.squad_view import SquadView
        from messenger.proto.migration.plugin import MigrationPlugin
        from messenger.gui.Scaleform.view.lobby.ContactsListPopover import ContactsListPopover
        for owner, name in ((ClientUnitMgr, '_callAPI'), (LobbyHeader, 'showSquad'), (LobbyHeader, 'fightClick'),
                            (SquadTypeSelectPopover, 'selectFight'), (SquadView, 'inviteFriendRequest'),
                            (SquadView, 'toggleReadyStateRequest'), (MigrationPlugin, 'isConnected'),
                            (ContactsListPopover, '_populate')):
            self.assertTrue(module._hooked(module.raw(owner, name)), name)
        self.assertEqual('real', ENV['runtime'])
        from gui.mods.offline_lan_0922.battle_runtime import BattleRuntime
        self.assertTrue(module._hooked(module.raw(BattleRuntime, '_lan_prebattle_id')))
        self.assertTrue(call(MigrationPlugin, 'isConnected', object()))
        self.assertFalse(MigrationPlugin.contacts.fget(type('Plugin', (), {'_MigrationPlugin__contacts': None})())
                         .isGroupSupported())
        header = object()
        call(LobbyHeader, 'fightClick', header, 0, 'random')
        self.assertEqual(['random'], ENV['lan_room'])
        del ENV['lan_room'][:]
        ENV['join_ui'].uninstall()
        ENV['join_ui'].install()
        self.assertFalse(module._hooked(module.raw(LobbyHeader, 'fightClick')))
        pump(0.6)
        self.assertTrue(module._hooked(module.raw(LobbyHeader, 'fightClick')))
        self.assertTrue(module._hooked(module.raw(LobbyHeader, 'showSquad')))
        call(LobbyHeader, 'fightClick', header, 0, 'random')
        self.assertEqual(['random'], ENV['lan_room'])
        del ENV['lan_room'][:]

    def test_3_create_platoon_without_the_server_part_opens_the_lan_room(self):
        module = addon()
        from gui.Scaleform.daapi.view.lobby.header.LobbyHeader import LobbyHeader
        from gui.Scaleform.daapi.view.lobby.header.SquadTypeSelectPopover import SquadTypeSelectPopover
        channel = module._state['channel']
        channel.status = 'unsupported'
        try:
            call(LobbyHeader, 'showSquad', object())
            call(SquadTypeSelectPopover, 'selectFight', object(), 'squad')
        finally:
            channel.status = 'online'
        self.assertEqual(['random', 'random'], ENV['lan_room'])
        self.assertEqual('no_service', ENV['messages'][-1][0])
        del ENV['lan_room'][:]

    def test_4_two_players_and_a_bot_through_the_stock_unit_manager(self):
        module = addon()
        from UnitBase import UNIT_ROLE
        from constants import PREBATTLE_TYPE
        from gui.Scaleform.daapi.view.lobby.header.LobbyHeader import LobbyHeader
        from gui.Scaleform.daapi.view.lobby.prb_windows.squad_view import SquadView
        from messenger.m_constants import USER_TAG
        boris = Peer(ENV['server'].port, 'Boris', ENV['other'])
        ENV['boris'] = boris
        friend = module.FRIEND_BASE + boris.id
        storage = module.users_storage()
        self.assertTrue(pump(5.0, lambda: storage.getUser(friend) is not None))
        user = storage.getUser(friend)
        self.assertEqual('Boris', user.getName())
        self.assertTrue(user.isOnline())
        self.assertTrue(user.isFriend())
        self.assertIn(USER_TAG.FRIEND, user.getTags())
        self.assertEqual([friend], sorted(module._state['friends']))
        account = ENV['account']
        manager = self.manager()
        request = manager.createSquad()
        self.assertTrue(pump(5.0, lambda: manager.unit is not None))
        unit_id = manager.id
        self.assertEqual([('ok', request), ('joined', unit_id, PREBATTLE_TYPE.SQUAD)], account.events)
        self.assertGreater(unit_id, module.UNIT_BASE)
        me = self.players()[1]
        self.assertEqual('Anna', me['nickName'])
        self.assertEqual(UNIT_ROLE.CREATOR, me['role'] & UNIT_ROLE.CREATOR)
        vehicle = manager.unit.getVehicles()[1][0]
        self.assertEqual((42, ENV['compact'], 6), (vehicle.vehInvID, vehicle.vehTypeCompDescr, vehicle.vehLevel))
        del account.events[:]
        added = []
        manager.unit.onUnitPlayerAdded += lambda *args: added.append(args)
        invite = manager.invite([friend], '')
        asked = boris.expect('invite')
        self.assertEqual('Anna', asked['name'])
        self.assertIn(('ok', invite), account.events)
        self.assertEqual(('invited', {'names': 'Boris'}), ENV['messages'][-1])
        boris.send({'type': 'accept', 'platoon': asked['platoon']})
        self.assertTrue(pump(5.0, lambda: len(self.players()) == 2))
        self.assertEqual(['Anna', 'Boris'], self.names())
        self.assertEqual(1, len(added))
        self.assertEqual([], [event for event in account.events if event[0] == 'joined'])
        self.assertEqual({0: 1, 1: friend},
                         dict((slot, row['accountDBID']) for slot, row in manager.unit.getMembers().items()))
        self.assertEqual(7, manager.unit.getVehicles()[friend][0].vehLevel)
        view = object()
        ENV['answers'].append(True)
        call(SquadView, 'inviteFriendRequest', view)
        self.assertEqual(module.TEXTS['search'], ENV['asked'][-1][2])
        self.assertTrue(pump(5.0, lambda: len(self.players()) == 3))
        bot = [dbid for dbid in self.players() if dbid >= module.BOT_BASE][0]
        if bot in manager.unit.getVehicles():
            self.assertLessEqual(abs(manager.unit.getVehicles()[bot][0].vehLevel - 6), 1)
        self.assertEqual(1 << 2, manager.unit._readyMask)
        self.assertTrue(module.fight_blocked())
        call(LobbyHeader, 'fightClick', object(), 0, 'random')
        self.assertTrue(pump(5.0, lambda: ENV['messages'][-1][0] == 'press_ready'))
        call(SquadView, 'toggleReadyStateRequest', object())
        self.assertTrue(pump(5.0, lambda: manager.unit._readyMask == (1 << 0) | (1 << 2)))
        self.assertTrue(module.fight_blocked())
        call(LobbyHeader, 'fightClick', object(), 0, 'random')
        self.assertTrue(pump(5.0, lambda: ENV['messages'][-1][0] == 'not_ready'))
        self.assertEqual('Boris', ENV['messages'][-1][1]['names'])
        boris.send({'type': 'ready', 'ready': True})
        self.assertTrue(pump(5.0, lambda: manager.unit._readyMask == (1 << 0) | (1 << 1) | (1 << 2)))
        self.assertFalse(module.fight_blocked())
        call(LobbyHeader, 'fightClick', object(), 0, 'random')
        self.assertTrue(pump(5.0, lambda: bool(ENV['joins'])))
        self.assertEqual([False], ENV['joins'])
        self.assertEqual([], ENV['lan_room'])
        self.assertIn(('queued', {}), ENV['messages'])
        server = ENV['server']
        anna_id = server.ask(cmd='join', name='Anna', vehicle=ENV['vehicle'])['player_id']
        boris_id = server.ask(cmd='join', name='Boris', vehicle=ENV['other'])['player_id']
        start = server.ask(cmd='start', name='Anna')
        self.assertTrue(pump(5.0, lambda: bool(module._state['groups'])))
        group = module._state['groups'][0]
        teams = dict((row['name'], row['team']) for row in start['players'])
        self.assertEqual(teams['Anna'], teams['Boris'])
        from gui.mods.offline_lan_0922.battle_runtime import BattleRuntime
        runtime = type('Runtime', (), {'_start_message': start})()
        mark = BattleRuntime._lan_prebattle_id.__func__
        self.assertEqual(module.PREBATTLE_BASE + group['platoon'], mark(runtime, {'id': anna_id, 'team': teams['Anna']}, 'player'))
        self.assertEqual(module.PREBATTLE_BASE + group['platoon'], mark(runtime, {'id': boris_id, 'team': teams['Anna']}, 'player'))
        self.assertEqual(module.PREBATTLE_BASE + group['platoon'], mark(runtime, {'id': group['bot_ids'][0]}, 'bot'))
        other = [row['id'] for row in start['bots'] if row['id'] not in group['bot_ids']][0]
        self.assertEqual(0, mark(runtime, {'id': other}, 'bot'))
        self.assertEqual(0, mark(runtime, {'id': 99, 'team': teams['Anna']}, 'player'))
        later = type('Runtime', (), {'_start_message': dict(start, round_id=start['round_id'] + 1)})()
        self.assertEqual(teams['Anna'], mark(later, {'id': anna_id, 'team': teams['Anna']}, 'player'))
        self.assertEqual(0, mark(later, {'id': group['bot_ids'][0]}, 'bot'))

    def test_4b_the_battle_buttons_reach_the_server_and_marks_follow(self):
        module = addon()
        from gui.battle_control.arena_info.invitations import _SquadInvitationsHandler
        self.assertTrue(module._hooked(module.raw(_SquadInvitationsHandler, 'send')))
        self.assertTrue(module._hooked(module.raw(_SquadInvitationsHandler, 'accept')))
        self.assertTrue(module._hooked(module.raw(_SquadInvitationsHandler, 'reject')))
        group = module._state['groups'][0]
        anna_id, boris_id = group['player_ids']
        self.assertEqual(anna_id, group['commander_id'])
        records = {'player:%d' % anna_id: {'engine_id': 101}, 'player:%d' % boris_id: {'engine_id': 102},
                   'bot:%d' % group['bot_ids'][0]: {'engine_id': 103}, 'bot:4242': {'engine_id': 104},
                   'bot:4243': {'engine_id': 105, 'tombstone': True}}
        runtime = type('Runtime', (), {
            '_start_message': {'round_id': module._state['groups_round']}, '_records': records})()
        module.keep_runtime(runtime)
        self.assertIs(runtime, module.battle_runtime())
        self.assertEqual(('bot', 4242), module.actor(104))
        self.assertIsNone(module.actor(105))
        self.assertEqual(102, module.entity_of('player', boris_id))
        updated = []
        rows = dict((entity, {'prebattleID': 0, 'isPrebattleCreator': False}) for entity in (101, 102, 103, 104))
        arena = type('Arena', (), {'vehicles': rows, 'onVehicleUpdated': staticmethod(updated.append)})()
        account = ENV['account']
        statuses = []
        real_status = module.invite_status
        module.invite_status = lambda entity, include=0, exclude=0: statuses.append((entity, include, exclude))
        self.assertFalse(module.in_battle())
        self.assertEqual(0, module.apply_marks())
        ENV['account'] = type('Avatar', (), {'arena': arena, 'playerVehicleID': 101})()
        try:
            self.assertTrue(module.in_battle())
            self.assertEqual(3, module.apply_marks())
            mark = module.PREBATTLE_BASE + group['platoon']
            self.assertEqual([101, 102, 103], sorted(updated))
            self.assertEqual({'prebattleID': mark, 'isPrebattleCreator': True}, rows[101])
            self.assertEqual({'prebattleID': mark, 'isPrebattleCreator': False}, rows[102])
            self.assertEqual({'prebattleID': mark, 'isPrebattleCreator': False}, rows[103])
            self.assertEqual({'prebattleID': 0, 'isPrebattleCreator': False}, rows[104])
            self.assertEqual(0, module.apply_marks())
            del ENV['messages'][:]
            call(_SquadInvitationsHandler, 'send', object(), 104)
            self.assertTrue(pump(5.0, lambda: ('error_full', {}) in ENV['messages']))
            call(_SquadInvitationsHandler, 'send', object(), 999)
            self.assertEqual(('battle_unknown', {}), ENV['messages'][-1])
            del statuses[:]
            module.on_invite({'type': 'invite', 'battle': True, 'player_id': boris_id, 'platoon': 987, 'name': 'Boris'})
            self.assertEqual([(102, module.STATUS_RECEIVED, 0)], statuses)
            self.assertEqual(('battle_invite', {'name': 'Boris'}), ENV['messages'][-1])
            self.assertEqual({boris_id: 987}, module._state['battle_invites'])
            from gui.battle_control.controllers.chat_cmd_ctrl import ChatCommandsController
            self.assertTrue(module._hooked(module.raw(ChatCommandsController, 'sendTargetedCommand')))
            self.assertEqual('E3', module.cell_name(24))
            real_point = module.aim_point
            passed = []
            real_targeted = ChatCommandsController.__dict__['sendTargetedCommand']
            try:
                module.aim_point = lambda: None
                self.assertFalse(module.ground_send())
                module.aim_point = lambda: (12.5, -7.25)
                del ENV['messages'][:]
                call(ChatCommandsController, 'sendTargetedCommand', object(), 'ATTACKENEMY', None)
                self.assertTrue(pump(5.0, lambda: bool(ENV['messages'])))
                self.assertIn(ENV['messages'][-1][0], ('error_not_in_battle', 'error_no_tanks'))
                module.on_ground_order({'type': 'ground_order', 'names': ['Kurt', 'Olaf'], 'cell': 24})
                self.assertEqual(('ground_order', {'cell': 'E3', 'names': 'Kurt, Olaf'}), ENV['messages'][-1])
            finally:
                module.aim_point = real_point
            call(_SquadInvitationsHandler, 'accept', object(), 102)
            self.assertEqual((102, 0, module.STATUS_ALL), statuses[-1])
            self.assertEqual({}, module._state['battle_invites'])
            self.assertTrue(pump(5.0, lambda: ('error_invite_gone', {}) in ENV['messages']))
            module.on_invited({'type': 'invited', 'battle': True, 'player_id': boris_id, 'names': ['Boris']})
            self.assertEqual((102, module.STATUS_SENT, 0), statuses[-1])
            module.on_notice({'type': 'notice', 'code': 'declined', 'name': 'Boris', 'player_id': boris_id})
            self.assertEqual((102, 0, module.STATUS_ALL), statuses[-1])
            module.invite_status = real_status
            from helpers import dependency
            seen = []
            row = object()
            arena_dp = type('ArenaDP', (), {'updateInvitationStatus': lambda self, entity, include=0, exclude=0:
                                            (seen.append((entity, include, exclude)) or 1, row)})()
            target = type('Target', (), {'_invokeListenersMethod': lambda self, *args: seen.append(args)})()
            provider = type('Provider', (), {'getArenaDP': lambda self: arena_dp})()
            provider._BattleSessionProvider__arenaListeners = type('Listeners', (), {})()
            provider._BattleSessionProvider__arenaListeners._ListenersCollection__invitations = target
            real_instance = dependency.instance
            dependency.instance = lambda kind: provider
            try:
                self.assertTrue(module.invite_status(102, include=module.STATUS_SENT))
            finally:
                dependency.instance = real_instance
            self.assertEqual([(102, module.STATUS_SENT, 0), ('invalidateInvitationsStatuses', [row], arena_dp)], seen)
        finally:
            module.invite_status = real_status
            ENV['account'] = account

    def test_5_the_platoon_comes_back_in_the_new_account_after_the_battle(self):
        module = addon()
        from constants import PREBATTLE_TYPE
        old = self.manager()
        unit_id = old.id
        ENV['account'] = Account()
        ENV['server'].ask(cmd='reset')
        manager = self.manager()
        self.assertTrue(pump(5.0, lambda: manager.unit is not None and manager.unit._readyMask == 1 << 2
                             and module._state['platoon']['state'] == 'idle'))
        self.assertEqual(('joined', unit_id, PREBATTLE_TYPE.SQUAD), ENV['account'].events[0])
        self.assertEqual(3, len(self.players()))
        self.assertEqual('idle', module._state['platoon']['state'])

    def test_5b_mates_still_in_the_battle_hold_the_battle_button(self):
        module = addon()
        from UnitBase import UNIT_ROLE
        from gui.Scaleform.daapi.view.lobby.header.LobbyHeader import LobbyHeader
        from gui.Scaleform.daapi.view.lobby.prb_windows.squad_view import SquadView
        manager = self.manager()
        saved = json.loads(json.dumps(module._state['platoon']))
        self.assertEqual([False, False, False], [row['in_battle'] for row in saved['members']])
        mine = module._state['link_id']
        names = [row['name'] for row in saved['members'] if not (row['kind'] == 'player' and row['id'] == mine)]

        def variant(state, fighting):
            platoon = json.loads(json.dumps(saved))
            platoon['state'] = state
            for row in platoon['members']:
                own = row['kind'] == 'player' and row['id'] == mine
                row['in_battle'] = fighting and not own
                if row['kind'] == 'player':
                    row['ready'] = True
            return {'type': 'platoon', 'platoon': platoon}

        header = Header()
        try:
            header.as_disableFightButtonS(False)
            self.assertIs(header, module.lobby_header())
            module.on_platoon(variant('idle', False))
            self.assertTrue(module.is_commander())
            self.assertFalse(module.fight_blocked())
            self.assertFalse(header.shown[-1])
            del ENV['messages'][:]
            module.on_platoon(variant('battle', True))
            roles = dict((dbid, row['role']) for dbid, row in self.players().items())
            self.assertEqual(0, roles[1] & UNIT_ROLE.IN_ARENA)
            self.assertEqual([UNIT_ROLE.IN_ARENA] * 2,
                             [roles[dbid] & UNIT_ROLE.IN_ARENA for dbid in sorted(roles) if dbid != 1])
            self.assertEqual(UNIT_ROLE.CREATOR, roles[1] & UNIT_ROLE.CREATOR)
            self.assertEqual(names, module.mates_in_battle())
            self.assertTrue(module.fight_blocked())
            self.assertTrue(header.shown[-1])
            self.assertTrue(pump(2.0, lambda: ('mates_fighting', {'names': ', '.join(names)}) in ENV['messages']))
            self.assertFalse(module.check_return())
            del ENV['messages'][:]
            module._state['told'].pop('mates_fighting', None)
            call(LobbyHeader, 'fightClick', object(), 0, 'random')
            call(SquadView, 'toggleReadyStateRequest', object())
            self.assertEqual([('mates_fighting', {'names': ', '.join(names)})], ENV['messages'])
            self.assertEqual([], ENV['lan_room'])
            session = ENV['session']
            self.assertTrue(module._hooked(module.raw(Session, '_rejoin_room')))
            old_state, old_client, joins = session.state, session.client, list(ENV['joins'])
            try:
                session.state = 'awaiting_round_end'
                session._departed_round_id = 7
                self.assertTrue(session._rejoin_room(user_requested=False))
                self.assertEqual((joins, 'awaiting_round_end', 1), (ENV['joins'], session.state, session.watchdog))
                self.assertTrue(session._rejoin_room(user_requested=True))
                self.assertEqual(joins + [True], ENV['joins'])
            finally:
                session.state, session.client = old_state, old_client
                del ENV['joins'][:]
                ENV['joins'].extend(joins)
            module.on_platoon(variant('battle', False))
            self.assertTrue(module.fight_blocked())
            self.assertEqual([0, 0, 0], [row['role'] & UNIT_ROLE.IN_ARENA for row in self.players().values()])
            del ENV['messages'][:]
            module.on_platoon(variant('idle', False))
            self.assertFalse(module.fight_blocked())
            self.assertFalse(header.shown[-1])
            self.assertTrue(pump(2.0, lambda: ('mates_back', {}) in ENV['messages']))
            module.on_platoon({'type': 'platoon', 'platoon': saved})
            self.assertEqual(3, len(self.players()))
        finally:
            module._state['header'] = None

    def test_5c_platoon_chat_runs_through_the_stock_unit_chat(self):
        module = addon()
        from constants import PREBATTLE_TYPE
        from messenger.proto.bw_chat2.provider import BWChatProvider
        from messenger.proto.bw_chat2.chat_handlers import UnitChatHandler
        from messenger.proto.events import g_messengerEvents
        from messenger_common_chat2 import messageArgs
        self.assertTrue(module._hooked(module.raw(BWChatProvider, '_BWChatProvider__sendAction')))
        boris = ENV['boris']
        friend = module.FRIEND_BASE + boris.id
        platoon_id = module._state['platoon']['id']

        class Filters(object):

            def chainIn(self, dbid, text):
                return text

            def chainOut(self, text, limits):
                return text

        class Admin(object):

            def parseLine(self, text):
                return False, None

        class Arena(object):
            ready = True

            def isInited(self):
                return self.ready

        filters, admin, arena = Filters(), Admin(), Arena()
        provider = BWChatProvider()
        provider.setFilters(filters)
        provider.setEnable(True)
        handler = UnitChatHandler(provider, admin)
        handler.registerHandlers()
        plugin = type('Plugin', (), {'provider': provider, 'unitChat': handler, 'arenaChat': arena,
                                     'isConnected': lambda self: True})()
        got, errors = [], []

        def received(message, channel):
            got.append((message, channel))

        g_messengerEvents.channels.onMessageReceived += received
        g_messengerEvents.onErrorReceived += errors.append
        real_plugin = module.chat_plugin
        module.chat_plugin = lambda: plugin
        account = ENV['account']
        saved = module._state['platoon']
        try:
            self.assertTrue(pump(5.0, lambda: handler.isInited() and module._state['chat_open'] == platoon_id))
            channel = handler.getUnitChannel()
            self.assertEqual(PREBATTLE_TYPE.SQUAD, channel.getPrebattleType())
            boris.send({'type': 'chat', 'seq': 1, 'text': u'Hi Anna \u00e9'})
            self.assertTrue(boris.expect('chat_ack')['ok'])
            self.assertTrue(pump(5.0, lambda: len(got) == 1))
            message, where = got[0]
            self.assertIs(channel, where)
            self.assertEqual((u'Hi Anna \u00e9', friend, u'Boris'), (message.text, message.accountDBID, message.accountName))
            self.assertAlmostEqual(time.time(), message.sentAt, delta=5.0)
            handler.broadcast(u'Hello Boris')
            heard = boris.expect('chat', lambda m: m['name'] == 'Anna')
            self.assertEqual((u'Hello Boris', u'Anna', platoon_id), (heard['text'], heard['name'], heard['platoon']))
            self.assertTrue(pump(5.0, lambda: len(got) == 2 and not module._state['chat_pending']
                                 and not handler._reqIDs))
            self.assertEqual((u'Hello Boris', 1), (got[1][0].text, got[1][0].accountDBID))
            module.on_chat(dict(heard))
            self.assertEqual([u'Hi Anna \u00e9', u'Hello Boris'], [row['text'] for row in module._state['chat_log']])
            self.assertEqual([], errors)
            handler.pushRq(55)
            module._state['chat_pending'][999] = (55, time.time())
            module.on_chat_ack({'type': 'chat_ack', 'seq': 999, 'ok': False, 'code': 'too_fast'})
            self.assertTrue(pump(2.0, lambda: len(errors) == 1))
            handler.pushRq(56)
            module._state['chat_pending'][1000] = (56, time.time() - 60.0)
            module.expire_chat(time.time())
            self.assertTrue(pump(2.0, lambda: len(errors) == 2))
            self.assertEqual({}, module._state['chat_pending'])
            self.assertFalse(module.chat_send(57, messageArgs(strArg1=u'   ')))
            del got[:]
            handler.disconnect()
            self.assertFalse(handler.isInited())
            rows = {101: {'name': 'Anna', 'accountDBID': 1}, 102: {'name': 'Boris', 'accountDBID': 555}}
            ENV['account'] = type('Avatar', (), {'arena': type('Arena', (), {'vehicles': rows})(),
                                                 'playerVehicleID': 101, 'databaseID': 1})()
            arena.ready = False
            pump(0.6)
            self.assertFalse(handler.isInited())
            arena.ready = True
            self.assertTrue(pump(3.0, lambda: handler.isInited()))
            handler.addHistory()
            self.assertEqual([(u'Hi Anna \u00e9', 555), (u'Hello Boris', 1)],
                             [(message.text, message.accountDBID) for message, _ in got])
            time.sleep(0.6)
            boris.send({'type': 'chat', 'seq': 2, 'text': 'In the battle'})
            self.assertTrue(pump(5.0, lambda: len(got) == 3))
            self.assertEqual((u'In the battle', 555), (got[2][0].text, got[2][0].accountDBID))
            ENV['account'] = account
            module._state['platoon'] = dict(saved, id=platoon_id + 100)
            self.assertTrue(pump(3.0, lambda: not handler.isInited() and module._state['chat_open'] is None))
            self.assertIsNone(handler.getUnitChannel())
            module._state['platoon'] = saved
            self.assertTrue(pump(5.0, lambda: handler.isInited() and module._state['chat_open'] == platoon_id))
            self.assertEqual(3, len(module._state['chat_log']))
        finally:
            ENV['account'] = account
            module._state['platoon'] = saved
            module.chat_plugin = real_plugin
            module._state['chat_open'] = None
            g_messengerEvents.channels.onMessageReceived -= received
            g_messengerEvents.onErrorReceived -= errors.append

    def test_6_leaving_through_the_stock_call_hands_the_platoon_over(self):
        module = addon()
        boris = ENV['boris']
        manager = self.manager()
        unit_id = manager.id
        del ENV['account'].events[:]
        request = manager.leave()
        self.assertTrue(pump(5.0, lambda: manager.id == 0))
        self.assertItemsEqual([('ok', request), ('left', unit_id)], ENV['account'].events)
        self.assertIsNone(manager.unit)
        handed = boris.expect('platoon', lambda m: m['platoon'] and m['platoon']['commander'] == boris.id)
        self.assertEqual(2, len(handed['platoon']['members']))

    def test_7_an_invitation_is_asked_and_the_ready_button_reaches_the_commander(self):
        module = addon()
        from UnitBase import UNIT_ROLE
        from gui.Scaleform.daapi.view.lobby.header.LobbyHeader import LobbyHeader
        boris = ENV['boris']
        manager = self.manager()
        ENV['answers'].append(True)
        boris.send({'type': 'invite', 'targets': [module._state['link_id']]})
        self.assertTrue(pump(5.0, lambda: manager.unit is not None))
        self.assertEqual((module.TEXTS['invite_title'], 'Boris invites you to a platoon.'), ENV['asked'][-1][:2])
        friend = module.FRIEND_BASE + boris.id
        members = dict((slot, row['accountDBID']) for slot, row in manager.unit.getMembers().items())
        self.assertEqual(friend, members[0])
        self.assertIn(1, members.values())
        self.assertEqual(UNIT_ROLE.CREATOR, self.players()[friend]['role'] & UNIT_ROLE.CREATOR)
        self.assertEqual(0, self.players()[1]['role'] & UNIT_ROLE.CREATOR)
        self.assertFalse(module.is_commander())
        from gui.Scaleform.daapi.view.lobby.prb_windows.squad_view import SquadView
        self.assertTrue(module._hooked(module.raw(LobbyHeader, 'as_disableFightButtonS')))
        self.assertTrue(module.fight_blocked())
        self.assertFalse(module.all_ready({'commander': 5, 'members': [
            {'kind': 'player', 'id': 5, 'ready': False}, {'kind': 'player', 'id': 6, 'ready': False}]}))
        self.assertTrue(module.all_ready({'commander': 5, 'members': [
            {'kind': 'player', 'id': 5, 'ready': False}, {'kind': 'player', 'id': 6, 'ready': True},
            {'kind': 'bot', 'id': 0, 'ready': True}]}))
        self.assertFalse(module.commander_ready({'commander': 5, 'members': [
            {'kind': 'player', 'id': 5, 'ready': False}, {'kind': 'player', 'id': 6, 'ready': True}]}))
        self.assertTrue(module.commander_ready({'commander': 5, 'members': [
            {'kind': 'player', 'id': 5, 'ready': True}, {'kind': 'player', 'id': 6, 'ready': True}]}))
        self.assertTrue(module.commander_ready({'commander': 5, 'members': [
            {'kind': 'player', 'id': 5, 'ready': False}, {'kind': 'bot', 'id': 0, 'ready': True},
            {'kind': 'bot', 'id': 1, 'ready': True}]}))
        call(LobbyHeader, 'fightClick', object(), 0, 'random')
        pump(1.0)
        self.assertFalse(module.my_row().get('ready'))
        self.assertEqual([], ENV['lan_room'])
        call(SquadView, 'toggleReadyStateRequest', object())
        ready = boris.expect('platoon', lambda m: any(row['name'] == 'Anna' and row['ready']
                                                      for row in m['platoon']['members']))
        self.assertEqual('idle', ready['platoon']['state'])
        slot = [slot for slot, dbid in members.items() if dbid == 1][0]
        self.assertTrue(pump(5.0, lambda: manager.unit._readyMask & (1 << slot)))
        self.assertEqual([], ENV['lan_room'])

    def test_7b_the_last_lan_room_is_kept_restored_and_sent_with_the_start(self):
        module = addon()
        session = ENV['session']
        before = (session.client, session.state, module._state['platoon'])
        from gui.mods.offline_lan_0922 import bot_tactics
        first = bot_tactics.team_class_choices({
            '1': {'lightTank': False, 'mediumTank': True, 'heavyTank': True, 'AT-SPG': False, 'SPG': False,
                  'random': False, 'order': ['heavyTank', 'mediumTank']},
            '2': {'lightTank': True, 'mediumTank': True, 'heavyTank': True, 'AT-SPG': True, 'SPG': True,
                  'random': True}})
        client = type('Client', (), {})()
        client.ready = True
        client.phase = 'waiting'
        client.lineup_locked = False
        client.bot_tier_mode = 'same'
        client.team_classes = first
        replies = []
        real_reply = module.HANDLERS['room_lobby']
        module.HANDLERS['room_lobby'] = replies.append
        try:
            session.client = client
            session.state = 'waiting'
            session._is_local_host = lambda: True
            session._client_generation = 7
            session._room_preferences = {'map': '05_prohorovka', 'round_seconds': 600, 'team': 1,
                                         'team_sizes': {1: 10, 2: 10}, 'bot_skill_mode': 'brutal'}
            module._state['platoon'] = None
            module._state['lobby_saved'] = None
            module._state['lobby_gen'] = None
            now = time.time()
            module.watch_lobby(now)
            self.assertFalse(os.path.exists(ENV['lobby_file']))
            module.watch_lobby(now)
            saved = json.load(open(ENV['lobby_file']))
            self.assertEqual(1, saved['schema'])
            self.assertEqual('same', saved['bot_tier_mode'])
            self.assertEqual(['heavyTank', 'mediumTank'], saved['team_classes']['1']['order'])
            lobby = module.last_lobby()
            self.assertEqual({'map': '05_prohorovka', 'round_seconds': 600, 'bot_skill_mode': 'brutal',
                              'team_sizes': {'1': 10, '2': 10}, 'bot_tier_mode': 'same', 'team_classes': first},
                             lobby)
            client.bot_tier_mode = 'random'
            session._client_generation = 8
            module._state['lobby_saved'] = None
            module.watch_lobby(now)
            self.assertTrue(pump(5.0, lambda: bool(replies)))
            self.assertEqual('room_lobby', replies[0]['type'])
            module.watch_lobby(now + 1.0)
            self.assertEqual('same', json.load(open(ENV['lobby_file']))['bot_tier_mode'])
            module.watch_lobby(now + module.LOBBY_HOLD_SECONDS + 1.0)
            self.assertEqual('random', json.load(open(ENV['lobby_file']))['bot_tier_mode'])
            module._state['platoon'] = {'state': 'queue'}
            client.bot_tier_mode = 'minus2_0'
            module.watch_lobby(now + 10.0)
            self.assertEqual('random', json.load(open(ENV['lobby_file']))['bot_tier_mode'])
        finally:
            module.HANDLERS['room_lobby'] = real_reply
            session.client, session.state, module._state['platoon'] = before
            for name in ('_is_local_host', '_client_generation', '_room_preferences'):
                session.__dict__.pop(name, None)
            module._state['lobby_saved'] = None
            module._state['lobby_gen'] = None
            module._state['lobby_hold'] = 0.0

    def test_7c_a_tank_picked_in_the_garage_is_sent_to_the_lan_room(self):
        module = addon()
        session = ENV['session']
        import CurrentVehicle as current
        kind = current.g_currentVehicle.item.descriptor.type
        before = (session.client, session.state, kind.name)
        sent = []
        answers = []

        def publish():
            sent.append(kind.name)
            return answers.pop(0) if answers else True

        session._publish_selected_vehicle = publish
        try:
            session.client = object()
            session.state = 'waiting'
            module._state['room_tank'] = None
            module._state['room_tank_retry'] = 0.0
            self.assertTrue(pump(2.0, lambda: len(sent) == 1))
            pump(0.6)
            self.assertEqual([ENV['vehicle']], sent)
            answers[:] = [False]
            kind.name = ENV['other']
            self.assertTrue(pump(2.0, lambda: len(sent) == 2))
            pump(0.6)
            self.assertEqual([ENV['vehicle'], ENV['other']], sent)
            self.assertTrue(pump(4.0, lambda: len(sent) == 3))
            pump(0.6)
            self.assertEqual([ENV['vehicle'], ENV['other'], ENV['other']], sent)
            session.state = 'battle'
            kind.name = ENV['vehicle']
            pump(0.8)
            self.assertEqual(3, len(sent))
            session.state = 'waiting'
            self.assertTrue(pump(2.0, lambda: len(sent) == 4))
            self.assertEqual(ENV['vehicle'], sent[-1])
            session.client = object()
            self.assertTrue(pump(2.0, lambda: len(sent) == 5))
            pump(0.6)
            self.assertEqual(5, len(sent))
        finally:
            session.__dict__.pop('_publish_selected_vehicle', None)
            session.client, session.state, kind.name = before
            module._state['room_tank'] = None
            module._state['room_tank_retry'] = 0.0

    def test_7d_commander_ready_customize_button_lan_room_and_artillery(self):
        module = addon()
        from gui.Scaleform.daapi.view.lobby.prb_windows.squad_view import SquadView
        from gui.prb_control.entities.random.squad.entity import RandomSquadEntity
        from gui.mods.offline_lan_0922 import waiting_room_ui
        boot = ENV['boot']
        saved = (module._state['platoon'], boot._session, module.start_battle, module.later, module.send_vehicle,
                 module.lobby_entity)
        me = module._state['link_id']
        mate = me + 1000
        platoon = {'id': 9, 'commander': me, 'state': 'idle', 'members': [
            {'kind': 'player', 'id': me, 'name': 'Anna', 'vehicle': ENV['vehicle'], 'ready': True},
            {'kind': 'player', 'id': mate, 'name': 'Boris', 'vehicle': ENV['vehicle'], 'ready': False}]}
        calls = []

        class Room(object):

            def __init__(self):
                self.client = type('Client', (), {'player_id': 2})()
                self._host_player_id = 1
                self._training_mode = False
                self._start_requested = False
                self.state = 'waiting'
                self._queue = type('Surface', (), {'_message': 'Starting 100 - Splitland...'})()

            def _is_local_host(self):
                return self.client.player_id == self._host_player_id

            def _rejoin_room(self, user_requested=True):
                return True

            def join(self, unused_map_id=None, unused_action_name=None):
                calls.append(('join', self._is_local_host()))
                return True

            def request_start(self, map_name, endpoint=None):
                calls.append(('stock_start', map_name))
                return True

            def _remember_map(self, map_name):
                calls.append(('map', map_name))
                return True

            def _close_picker_after_event(self):
                calls.append(('close',))
                return True

            def set_bot_tier_mode(self, mode):
                calls.append(('tier', mode, self._is_local_host()))
                return True

            def _open_map_window(self):
                calls.append(('maps', self._is_local_host()))
                return True

            def _ensure_queue_background(self):
                calls.append(('queue_background',))
                return False

        class Flash(object):

            def __init__(self):
                self.shown = []

            def as_setCustomize(self, visible, label):
                self.shown.append((visible, label))

        class View(object):

            def __init__(self):
                self.flashObject = Flash()
                self.left = 0

            def _doLeave(self):
                self.left += 1

        settings = type('Settings', (), {'getMaxSPGinSquads': lambda self: 0})()
        entity = type('Entity', (), {'lobbyContext': type('Context', (), {
            'getServerSettings': lambda self: settings})()})()
        room = Room()
        try:
            module._state['platoon'] = platoon
            boot._session = room
            module.send_vehicle = lambda force=False: calls.append(('vehicle',)) or True
            module.later = lambda delay, function, *args: function(*args)
            module.start_battle = lambda: calls.append(('platoon_start',)) or True
            model = module.unit_model(platoon)
            self.assertEqual([True, False], [row['ready'] for row in model])
            self.assertEqual(1, module.ready_mask(model))
            self.assertTrue(module._hooked(module.raw(RandomSquadEntity, 'getMaxSPGCount')))
            self.assertEqual(module.PLATOON_SIZE, call(RandomSquadEntity, 'getMaxSPGCount', entity))
            view = View()
            self.assertTrue(module.show_customize(view))
            self.assertEqual([(True, 'Customize')], view.flashObject.shown)
            self.assertIsNone(call(SquadView, 'leaveSquad', view, 'customize'))
            self.assertEqual([('vehicle',), ('join', False)], calls)
            self.assertEqual('', room._queue._message)
            self.assertEqual(0, view.left)
            call(SquadView, 'leaveSquad', view)
            self.assertEqual(1, view.left)
            del calls[:]
            self.assertTrue(module.hook_room())
            self.assertTrue(room.request_start('99_elustametat'))
            self.assertEqual([('map', '99_elustametat'), ('close',), ('platoon_start',)], calls)
            del calls[:]
            self.assertTrue(room.set_bot_tier_mode('same'))
            self.assertTrue(room._open_map_window())
            self.assertEqual([('tier', 'same', True), ('maps', True)], calls)
            del calls[:]
            squad = type('Squad', (), {})()
            pre_queue = type('PreQueue', (), {'queue': lambda self, ctx=None, callback=None: True})()
            module.lobby_entity = lambda: squad
            self.assertTrue(room._ensure_queue_background())
            self.assertEqual([], calls)
            room._training_mode = True
            self.assertFalse(room._ensure_queue_background())
            room._training_mode = False
            module.lobby_entity = lambda: pre_queue
            self.assertFalse(room._ensure_queue_background())
            module._state['platoon'] = None
            module.lobby_entity = lambda: squad
            self.assertFalse(room._ensure_queue_background())
            module._state['platoon'] = platoon
            self.assertEqual([('queue_background',)] * 3, calls)
            self.assertEqual(1, room._host_player_id)
            self.assertFalse(room._is_local_host())
            ui = waiting_room_ui.WaitingRoomUI(lambda *args: True, lambda: [], host=lambda: False)
            self.assertTrue(ui._host())
            platoon['state'] = 'queue'
            self.assertFalse(ui._host())
            del calls[:]
            self.assertIsNone(call(SquadView, 'leaveSquad', view, 'customize'))
            self.assertEqual([], calls)
            platoon['state'] = 'idle'
            platoon['commander'] = mate
            self.assertFalse(ui._host())
            self.assertFalse(module.show_customize(view))
            self.assertEqual((False, 'Customize'), view.flashObject.shown[-1])
            self.assertTrue(room.request_start('05_prohorovka'))
            self.assertTrue(room.set_bot_tier_mode('random'))
            self.assertEqual([('stock_start', '05_prohorovka'), ('tier', 'random', False)], calls)
        finally:
            module._state['platoon'], boot._session = saved[0], saved[1]
            module.start_battle, module.later, module.send_vehicle = saved[2], saved[3], saved[4]
            module.lobby_entity = saved[5]

    def test_7e_platoon_room_buttons_and_results_after_an_early_leave(self):
        module = addon()
        from gui.mods.offline_lan_0922 import waiting_room_ui, waiting_room_flash
        boot = ENV['boot']
        saved = (module._state['platoon'], boot._session, module.later, module._state.get('left_early'))
        me = module._state['link_id']
        mate = me + 1000
        platoon = {'id': 9, 'commander': me, 'state': 'idle', 'members': [
            {'kind': 'player', 'id': me, 'name': 'Anna', 'vehicle': ENV['vehicle'], 'ready': True},
            {'kind': 'player', 'id': mate, 'name': 'Boris', 'vehicle': ENV['vehicle'], 'ready': True}]}
        shown, rejoins, closed = [], [], []

        class Session(object):

            def __init__(self):
                self._status_notifier = shown.append
                self.state = 'awaiting_round_end'
                self._picker_dismissed = True
                self._departed_round_id = 4

            def _rejoin_room(self, user_requested=True):
                rejoins.append(user_requested)
                return True

        class Room(object):

            def __init__(self):
                self.training = False

            def _training_status(self):
                return (self.training, False)

            def close(self):
                closed.append('close')
                boot._session._status_notifier('You left the LAN room. Click Battle! to join again.')
                return True

        def stock_model(room):
            return {'controls': {'start': {'visible': True, 'enabled': True},
                                 'close': {'visible': True, 'enabled': True},
                                 'map': {'visible': True, 'enabled': True}}}

        previous_model = waiting_room_flash.model
        previous_activate = waiting_room_ui.WaitingRoomUI.__dict__['activate']

        def stock_activate(self, role):
            if role == 'close':
                return self.close()
            return 'stock ' + role

        try:
            boot._session = Session()
            module.later = lambda delay, function, *args: function(*args)
            waiting_room_flash.model = stock_model
            waiting_room_ui.WaitingRoomUI.activate = stock_activate
            self.assertTrue(module.hook_room_buttons())
            self.assertTrue(module._hooked(waiting_room_flash.model))
            self.assertTrue(module.hook_room_buttons())
            room = Room()
            module._state['platoon'] = None
            self.assertEqual((), module.platoon_room_hidden(room))
            data = waiting_room_flash.model(room)
            self.assertTrue(data['controls']['start']['visible'] and data['controls']['close']['visible'])
            module._state['platoon'] = platoon
            self.assertEqual(('start', 'close'), module.platoon_room_hidden(room))
            data = waiting_room_flash.model(room)
            self.assertEqual([False, False, False, False], [data['controls'][key][field] for key in ('start', 'close')
                                                            for field in ('visible', 'enabled')])
            self.assertTrue(data['controls']['map']['visible'])
            self.assertFalse(call(waiting_room_ui.WaitingRoomUI, 'activate', room, 'start'))
            self.assertEqual('stock map', call(waiting_room_ui.WaitingRoomUI, 'activate', room, 'map'))
            self.assertTrue(call(waiting_room_ui.WaitingRoomUI, 'activate', room, 'close'))
            self.assertEqual([module.TEXTS['room_closed']], shown)
            self.assertEqual(shown.append, boot._session._status_notifier)
            platoon['state'] = 'queue'
            self.assertEqual(('close',), module.platoon_room_hidden(room))
            data = waiting_room_flash.model(room)
            self.assertEqual((True, False), (data['controls']['start']['visible'], data['controls']['close']['visible']))
            self.assertEqual('stock start', call(waiting_room_ui.WaitingRoomUI, 'activate', room, 'start'))
            del shown[:]
            call(waiting_room_ui.WaitingRoomUI, 'activate', room, 'close')
            self.assertEqual(['You left the LAN room. Click Battle! to join again.'], shown)
            platoon['state'] = 'idle'
            room.training = True
            self.assertEqual((), module.platoon_room_hidden(room))
            self.assertEqual('stock start', call(waiting_room_ui.WaitingRoomUI, 'activate', room, 'start'))
            del shown[:]
            module.with_notice(None, lambda: boot._session._status_notifier('You left the LAN room.'))
            self.assertEqual([], shown)

            fighting = json.loads(json.dumps(platoon))
            fighting['state'] = 'battle'
            fighting['members'][1]['in_battle'] = True
            over = json.loads(json.dumps(platoon))
            self.assertTrue(module.fighting_in(fighting))
            self.assertFalse(module.fighting_in(over))
            module._state['platoon'] = fighting
            module._state['left_early'] = None
            module.on_platoon({'type': 'platoon', 'platoon': over})
            self.assertEqual([], rejoins)
            module._state['platoon'] = fighting
            module._state['left_early'] = 4
            module.on_platoon({'type': 'platoon', 'platoon': over})
            self.assertEqual([False], rejoins)
            self.assertIsNone(module._state['left_early'])
            del rejoins[:]
            module._state['left_early'] = 4
            boot._session.state = 'waiting'
            boot._session._picker_dismissed = False
            self.assertFalse(module.fetch_results())
            self.assertEqual([], rejoins)
            module._state['left_early'] = 4
            boot._session.state = 'awaiting_battle_start'
            self.assertFalse(module.fetch_results())
            module._state['left_early'] = 4
            boot._session.state = 'ready_to_join'
            self.assertTrue(module.fetch_results())
            self.assertEqual([False], rejoins)
        finally:
            waiting_room_flash.model = previous_model
            waiting_room_ui.WaitingRoomUI.activate = previous_activate
            module._state['platoon'], boot._session, module.later = saved[0], saved[1], saved[2]
            module._state['left_early'] = saved[3]

    def test_8_a_lost_server_closes_the_platoon_and_empties_the_friends_list(self):
        module = addon()
        manager = self.manager()
        storage = module.users_storage()
        friend = module.FRIEND_BASE + ENV['boris'].id
        ENV['server'].close()
        self.assertTrue(pump(10.0, lambda: manager.id == 0 and storage.getUser(friend) is None))
        self.assertIsNone(module._state['platoon'])
        self.assertEqual(set(), module._state['friends'])
        self.assertFalse(module.online())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--game', default=GAME)
    parser.add_argument('--loadtest', default=os.path.join(GAME, '_wot_heat_ports', 'tools', 'loadtest'))
    parser.add_argument('--fixtures', required=True)
    parser.add_argument('--python3', default='python')
    args, rest = parser.parse_known_args()
    if not os.path.isdir(BUILD):
        os.makedirs(BUILD)
    prepare(args)
    try:
        unittest.main(argv=[sys.argv[0]] + rest, verbosity=2)
    finally:
        server = ENV.get('server')
        if server is not None and server.process.poll() is None:
            server.close()
        found = ENV['addon']._state['channel']
        if found is not None:
            found.stop()


if __name__ == '__main__':
    main()
