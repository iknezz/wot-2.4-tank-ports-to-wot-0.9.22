import argparse
import importlib.util
import json
import os
import socket
import sys
import threading
import time
import unittest

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLE = os.path.dirname(HERE)
GAME = os.path.dirname(BUNDLE)
DEFAULT_SERVER = os.path.join(GAME, '_internal', 'servers', '0.9.22', 'server')
ENV = {}
MEDIUM = 'mediumTank'


def load_plans():
    path = os.path.join(BUNDLE, 'server', 'ported_bot_plans.py')
    spec = importlib.util.spec_from_file_location('friends_platoons_bot_plans', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def prepare(server_root, fixtures):
    sys.path.insert(0, fixtures)
    sys.path.insert(0, server_root)
    plans = load_plans()
    sys.modules['gui.mods.offline_lan_0922.ported_bot_plans'] = plans
    count = plans.extensions()
    extension = plans.EXTENSIONS.get('ported_ext_friends_platoons')
    ENV['deferred'] = extension is not None and extension.SERVICE is None and bool(extension.WAITER)
    import lan_battle_server as server
    deadline = time.time() + 10.0
    while extension.SERVICE is None and time.time() < deadline:
        time.sleep(0.05)
    import bot_tactics_fixture
    import effective_params_fixture
    from gui.mods.offline_lan_0922.bot_fitting_data import CLASSES
    ENV.update(plans=plans, count=count, extension=extension, server=server, tactics=bot_tactics_fixture,
               params=effective_params_fixture.effective_params, classes=CLASSES,
               tiers=server.credit_coefficients.VEHICLE_TIERS)


def class_rows(first, second=None):
    rows = {}
    for side, order in (('1', first), ('2', second)):
        tags = ('lightTank', 'mediumTank', 'heavyTank', 'AT-SPG', 'SPG')
        if order:
            row = dict((tag, tag in order) for tag in tags)
            row.update(random=False, order=list(order))
        else:
            row = dict((tag, True) for tag in tags)
            row.update(random=True, order=list(tags))
        rows[side] = row
    return rows


def vehicle_of(tier, tag=MEDIUM):
    names = sorted(name for name, value in ENV['classes'].items()
                   if value == tag and ENV['tiers'].get(name) == tier)
    return names[0]


class Peer(object):

    def __init__(self, port, hello):
        self.sock = socket.create_connection(('127.0.0.1', port), timeout=5.0)
        self.buffer = b''
        self.seen = []
        self.send(hello)

    def send(self, message):
        self.sock.sendall((json.dumps(message) + '\n').encode('utf-8'))

    def pump(self, seconds):
        self.sock.settimeout(seconds)
        try:
            chunk = self.sock.recv(1 << 20)
        except socket.timeout:
            return True
        except OSError:
            return False
        if not chunk:
            return False
        self.buffer += chunk
        while b'\n' in self.buffer:
            line, _, self.buffer = self.buffer.partition(b'\n')
            if line.strip():
                self.seen.append(json.loads(line.decode('utf-8')))
        return True

    def expect(self, kind, check=None, seconds=8.0):
        deadline = time.time() + seconds
        while True:
            for index, message in enumerate(self.seen):
                if message.get('type') == kind and (check is None or check(message)):
                    del self.seen[:index + 1]
                    return message
            if time.time() > deadline:
                raise AssertionError('no %s message; seen %s' % (kind, [m.get('type') for m in self.seen]))
            if not self.pump(0.1):
                raise AssertionError('connection closed while waiting for %s' % kind)

    def absent(self, kind, seconds=1.0):
        deadline = time.time() + seconds
        while time.time() < deadline:
            self.pump(0.1)
        return not any(message.get('type') == kind for message in self.seen)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class Room(object):

    def __init__(self, team_size=7, **options):
        server = ENV['server']
        self.server = server
        self.state = server.BattleState(team1_size=team_size, team2_size=team_size,
                                        bot_tactics_path=ENV['tactics'].EMPTY_PATH,
                                        bot_excluded_vehicles=[], **options)
        self.tcp = server.ThreadedTCPServer(('127.0.0.1', 0), server.ClientHandler)
        self.tcp.game_server = type('GameServer', (), {'state': self.state, 'vehicle_overlay': None})()
        self.port = self.tcp.server_address[1]
        self.thread = threading.Thread(target=self.tcp.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        self.thread.start()
        self.peers = []
        service = ENV['extension'].SERVICE
        service.state = None
        service.links.clear()
        service.platoons.clear()
        service.saved_lineup = None
        service.saved_classes = None
        service.groups = []
        self.service = service

    def worker(self):
        server = self.server
        sink = type('Sink', (), {'sendall': lambda self, payload: None})()
        worker, error = self.state.add_simulation_worker(sink, ('127.0.0.1', 2000), {
            'role': 'simulation_worker', 'client_build': server.CLIENT_BUILD_0922,
            'capabilities': [
                server.PROJECTILE_CAPABILITY, server.DESTRUCTIBLE_CATALOG_V5_CAPABILITY,
                server.SIMULATION_WORKER_CAPABILITY, server.HUMAN_RAM_TIMELINE_CAPABILITY,
                server.RAM_CONTACT_LEDGER_CAPABILITY, server.PLAYER_PROJECTILE_OWNER_CAPABILITY,
                server.PLAYER_ENVIRONMENT_CAPABILITY, server.EFFECTIVE_PARAMS_CAPABILITY,
                server.RICOCHET_CONTINUATION_CAPABILITY]})
        if error is not None:
            raise AssertionError(error)
        return worker

    def control(self, name, vehicle):
        peer = Peer(self.port, {'type': 'hello', 'role': 'friends_platoons', 'name': name,
                                'account_key': 'key-' + name, 'vehicle': vehicle})
        peer.name = name
        peer.vehicle = vehicle
        peer.welcome = peer.expect('welcome')
        peer.id = peer.welcome['id']
        self.peers.append(peer)
        return peer

    def player(self, control, team=None):
        server = self.server
        hello = {
            'type': 'hello', 'protocol': server.PROTOCOL_VERSION, 'role': 'player',
            'client_build': server.CLIENT_BUILD_0922,
            'capabilities': [
                server.PROJECTILE_CAPABILITY, server.DESTRUCTIBLE_CATALOG_V5_CAPABILITY,
                server.HUMAN_RAM_TIMELINE_CAPABILITY, server.RAM_CONTACT_LEDGER_CAPABILITY,
                server.PLAYER_PROJECTILE_OWNER_CAPABILITY, server.PLAYER_ENVIRONMENT_CAPABILITY,
                server.EFFECTIVE_PARAMS_CAPABILITY, server.RICOCHET_CONTINUATION_CAPABILITY],
            'name': control.name, 'vehicle': control.vehicle, 'max_health': 900,
            'account_key': 'key-' + control.name, 'vehicle_compact_descr': 'dGVzdA==',
            'effective_params': ENV['params'](), 'marks_on_gun': 0}
        if team is not None:
            hello['requested_team'] = team
        peer = Peer(self.port, hello)
        peer.welcome = peer.expect('welcome')
        peer.id = peer.welcome['player_id']
        rows = [{'name': name, 'tags': [tag]} for name, tag in sorted(ENV['classes'].items())
                if name in ENV['tiers']][:1000]
        if control.vehicle not in set(row['name'] for row in rows):
            rows.append({'name': control.vehicle, 'tags': [MEDIUM]})
        peer.send({'type': 'descriptor_catalog', 'vehicles': rows})
        self.peers.append(peer)
        return peer

    def close(self):
        for peer in self.peers:
            peer.close()
        self.tcp.shutdown()
        self.tcp.server_close()
        time.sleep(0.3)
        self.service.state = None


class Base(unittest.TestCase):

    def setUp(self):
        self.room = None

    def tearDown(self):
        if self.room is not None:
            self.room.close()

    def open(self, **options):
        self.room = Room(**options)
        return self.room

    def platoon_of(self, peer, check=None):
        return peer.expect('platoon', check)['platoon']

    def commander_ready(self, peer):
        peer.send({'type': 'ready', 'ready': True})
        return self.platoon_of(peer, lambda m: m['platoon']['members'][0]['ready'])


class LoaderTests(Base):

    def test_extension_loaded_after_the_server_classes_appear(self):
        extension = ENV['extension']
        self.assertEqual(2, ENV['count'])
        self.assertTrue(ENV['deferred'])
        self.assertIsNotNone(extension.SERVICE)
        self.assertTrue(ENV['server'].ClientHandler.handle.friends_platoons)
        self.assertTrue(extension.install())
        self.assertEqual(2, ENV['plans'].extensions())

    def test_stock_probe_and_stock_refusal_still_answer(self):
        room = self.open()
        server = ENV['server']
        probe = Peer(room.port, {'type': 'hello', 'protocol': server.PROTOCOL_VERSION, 'role': 'probe',
                                 'client_build': server.CLIENT_BUILD_0922,
                                 'capabilities': list(server.MODERN_CLIENT_REQUIRED_CAPABILITIES)})
        room.peers.append(probe)
        self.assertEqual(server.CLIENT_BUILD_0922, probe.expect('welcome')['client_build'])
        odd = Peer(room.port, {'type': 'hello', 'protocol': server.PROTOCOL_VERSION, 'role': 'something_else'})
        room.peers.append(odd)
        self.assertEqual('unsupported_role', odd.expect('error')['code'])
        old = Peer(room.port, {'type': 'hello', 'protocol': 1, 'role': 'player'})
        room.peers.append(old)
        self.assertEqual('protocol', old.expect('error')['code'])


class FriendsTests(Base):

    def test_everybody_online_is_listed_and_leaves_the_list(self):
        room = self.open()
        vehicle = vehicle_of(6)
        anna = room.control('Anna', vehicle)
        first = anna.expect('presence')
        self.assertEqual(['Anna'], [row['name'] for row in first['players']])
        boris = room.control('Boris', vehicle_of(7))
        both = anna.expect('presence', lambda m: len(m['players']) == 2)
        self.assertEqual(['Anna', 'Boris'], [row['name'] for row in both['players']])
        self.assertEqual([6, 7], [row['tier'] for row in both['players']])
        boris.send({'type': 'vehicle', 'vehicle': vehicle_of(5)})
        changed = anna.expect('presence', lambda m: any(row['tier'] == 5 for row in m['players']))
        self.assertEqual(vehicle_of(5), changed['players'][1]['vehicle'])
        boris.close()
        alone = anna.expect('presence', lambda m: len(m['players']) == 1)
        self.assertEqual('Anna', alone['players'][0]['name'])


class PlatoonTests(Base):

    def pair(self, room, tier_a=6, tier_b=6):
        anna = room.control('Anna', vehicle_of(tier_a))
        boris = room.control('Boris', vehicle_of(tier_b))
        anna.send({'type': 'invite', 'targets': [boris.id]})
        invite = boris.expect('invite')
        self.assertEqual('Anna', invite['name'])
        boris.send({'type': 'accept', 'platoon': invite['platoon']})
        platoon = self.platoon_of(anna, lambda m: m['platoon'] and len(m['platoon']['members']) == 2)
        self.assertEqual(anna.id, platoon['commander'])
        return anna, boris, platoon

    def test_invite_accept_ready_and_start_puts_both_in_one_team(self):
        room = self.open()
        room.worker()
        anna, boris, platoon = self.pair(room)
        anna.send({'type': 'fill'})
        filled = self.platoon_of(anna, lambda m: len(m['platoon']['members']) == 3)
        bot = filled['members'][2]
        self.assertEqual('bot', bot['kind'])
        self.assertEqual(MEDIUM, ENV['classes'][bot['vehicle']])
        self.assertLessEqual(abs(bot['tier'] - 6), 1)
        anna.send({'type': 'queue', 'start': True})
        self.assertEqual(['Anna', 'Boris'],
                         sorted(anna.expect('notice', lambda m: m['code'] == 'not_ready')['names']))
        self.assertEqual('not_ready', anna.expect('error')['code'])
        boris.send({'type': 'ready', 'ready': True})
        self.platoon_of(anna, lambda m: m['platoon']['members'][1]['ready'])
        anna.send({'type': 'queue', 'start': True})
        self.assertEqual(['Anna'], anna.expect('notice', lambda m: m['code'] == 'not_ready')['names'])
        self.assertEqual('not_ready', anna.expect('error')['code'])
        self.commander_ready(anna)
        anna.send({'type': 'queue', 'start': True})
        self.assertEqual('queue', self.platoon_of(anna, lambda m: m['platoon']['state'] == 'queue')['state'])
        anna.expect('join_room')
        boris.expect('join_room')
        game_a = room.player(anna)
        game_b = room.player(boris)
        start_a = game_a.expect('battle_start', seconds=15.0)
        start_b = game_b.expect('battle_start', seconds=15.0)
        self.assertEqual(start_a['round_id'], start_b['round_id'])
        teams = dict((row['name'], row['team']) for row in start_a['players'])
        self.assertEqual(teams['Anna'], teams['Boris'])
        self.assertEqual('random', start_a['bot_tier_mode'])
        groups = anna.expect('battle_platoons')
        group = groups['groups'][0]
        self.assertEqual(start_a['round_id'], groups['round_id'])
        self.assertEqual(sorted([game_a.id, game_b.id]), sorted(group['player_ids']))
        self.assertEqual([bot['name']], group['bots'])
        mates = [row for row in start_a['bots'] if row['id'] in group['bot_ids']]
        self.assertEqual([bot['name']], [row['name'] for row in mates])
        self.assertEqual(teams['Anna'], mates[0]['team'])
        pins = [row for row in start_a['bot_lineup'] if row.get('vehicle')]
        self.assertEqual([(mates[0]['team'], mates[0]['slot'], bot['vehicle'])],
                         [(row['team'], row['slot'], row['vehicle']) for row in pins])
        self.assertEqual(1, len([row for row in start_a['bots'] if row['name'].lower() == bot['name'].lower()]))
        self.assertEqual('battle', self.platoon_of(boris, lambda m: m['platoon']['state'] == 'battle')['state'])
        with room.state.lock:
            room.state._reset_round()
        after = self.platoon_of(anna, lambda m: m['platoon']['state'] == 'idle')
        self.assertEqual([False, False, True], [row['ready'] for row in after['members']])
        deadline = time.time() + 3.0
        while room.state.bot_lineup and time.time() < deadline:
            time.sleep(0.05)
        self.assertEqual([], room.state.bot_lineup)
        self.assertEqual('random', room.state.bot_tier_mode)

    def test_a_tank_changed_in_the_garage_reaches_the_room_before_the_start(self):
        room = self.open()
        room.worker()
        anna, boris, platoon = self.pair(room)
        game_a = room.player(anna)
        game_b = room.player(boris)
        boris.send({'type': 'ready', 'ready': True})
        self.platoon_of(anna, lambda m: m['platoon']['members'][1]['ready'])
        other = sorted(name for name, value in ENV['classes'].items()
                       if value == MEDIUM and ENV['tiers'].get(name) == 6 and name != anna.vehicle)[0]
        anna.send({'type': 'vehicle', 'vehicle': other})
        self.commander_ready(anna)
        anna.send({'type': 'queue', 'start': True})
        self.platoon_of(anna, lambda m: m['platoon']['state'] == 'queue')
        anna.expect('join_room')
        self.assertTrue(boris.absent('join_room', 0.6))
        self.assertTrue(game_a.absent('battle_start', 1.5))
        anna.expect('join_room', seconds=6.0)
        game_a.send({'type': 'select_vehicle', 'vehicle': other, 'max_health': 900,
                     'vehicle_compact_descr': 'dGVzdA==', 'effective_params': ENV['params'](), 'marks_on_gun': 0})
        start = game_a.expect('battle_start', seconds=15.0)
        game_b.expect('battle_start', seconds=15.0)
        tanks = dict((row['name'], row['vehicle']) for row in start['players'])
        self.assertEqual({'Anna': other, 'Boris': boris.vehicle}, tanks)

    def test_single_player_gets_two_bot_mates(self):
        room = self.open()
        room.worker()
        anna = room.control('Anna', vehicle_of(8, 'heavyTank'))
        anna.send({'type': 'fill'})
        platoon = self.platoon_of(anna, lambda m: m['platoon'] and len(m['platoon']['members']) == 3)
        bots = platoon['members'][1:]
        self.assertEqual(['bot', 'bot'], [row['kind'] for row in bots])
        for row in bots:
            self.assertEqual('heavyTank', ENV['classes'][row['vehicle']])
            self.assertLessEqual(abs(row['tier'] - 8), 1)
        self.assertEqual(2, len(set(row['name'] for row in bots)))
        anna.send({'type': 'queue', 'start': True})
        anna.expect('join_room')
        game = room.player(anna)
        start = game.expect('battle_start', seconds=15.0)
        group = anna.expect('battle_platoons')['groups'][0]
        self.assertEqual(2, len(group['bot_ids']))
        mine = [row for row in start['players'] if row['name'] == 'Anna'][0]
        mates = [row for row in start['bots'] if row['id'] in group['bot_ids']]
        self.assertEqual([mine['team']] * 2, [row['team'] for row in mates])
        self.assertEqual(sorted(row['name'] for row in bots), sorted(row['name'] for row in mates))
        pinned = sorted(row['vehicle'] for row in start['bot_lineup'] if row.get('vehicle'))
        self.assertEqual(sorted(row['vehicle'] for row in bots), pinned)

    def test_artillery_commander_gets_no_artillery_mates(self):
        room = self.open()
        anna = room.control('Anna', vehicle_of(6, 'SPG'))
        anna.send({'type': 'fill'})
        platoon = self.platoon_of(anna, lambda m: m['platoon'] and len(m['platoon']['members']) == 3)
        for row in platoon['members'][1:]:
            self.assertNotEqual('SPG', ENV['classes'][row['vehicle']])
            self.assertLessEqual(abs(row['tier'] - 6), 1)

    def test_bot_mates_follow_the_commander_to_another_tank(self):
        room = self.open()
        anna = room.control('Anna', vehicle_of(4))
        anna.send({'type': 'fill'})
        first = self.platoon_of(anna, lambda m: m['platoon'] and len(m['platoon']['members']) == 3)
        anna.send({'type': 'vehicle', 'vehicle': vehicle_of(9, 'heavyTank')})
        moved = self.platoon_of(anna, lambda m: m['platoon']['members'][0]['tier'] == 9)
        self.assertEqual([row['name'] for row in first['members']], [row['name'] for row in moved['members']])
        for row in moved['members'][1:]:
            self.assertEqual('heavyTank', ENV['classes'][row['vehicle']])
            self.assertLessEqual(abs(row['tier'] - 9), 1)

    def test_tier_spread_refuses_a_start(self):
        room = self.open()
        anna, boris, platoon = self.pair(room, 6, 9)
        boris.send({'type': 'ready', 'ready': True})
        self.platoon_of(anna, lambda m: m['platoon']['members'][1]['ready'])
        self.commander_ready(anna)
        anna.send({'type': 'queue', 'start': True})
        self.assertEqual('tier_spread', anna.expect('error')['code'])

    def test_decline_kick_leave_and_disconnect(self):
        room = self.open()
        anna = room.control('Anna', vehicle_of(6))
        boris = room.control('Boris', vehicle_of(6))
        clara = room.control('Clara', vehicle_of(6))
        anna.send({'type': 'invite', 'targets': [boris.id, clara.id]})
        boris.send({'type': 'decline', 'platoon': boris.expect('invite')['platoon']})
        self.assertEqual('Boris', anna.expect('notice', lambda m: m['code'] == 'declined')['name'])
        clara.send({'type': 'accept', 'platoon': clara.expect('invite')['platoon']})
        self.platoon_of(anna, lambda m: len(m['platoon']['members']) == 2)
        boris.send({'type': 'kick', 'member': 'p%d' % clara.id})
        self.assertEqual('commander_only', boris.expect('error')['code'])
        anna.send({'type': 'kick', 'member': 'p%d' % clara.id})
        self.assertEqual('Anna', clara.expect('notice', lambda m: m['code'] == 'kicked')['name'])
        self.assertIsNone(clara.expect('platoon', lambda m: m['platoon'] is None)['platoon'])
        self.platoon_of(anna, lambda m: len(m['platoon']['members']) == 1)
        anna.send({'type': 'invite', 'targets': [clara.id]})
        clara.send({'type': 'accept', 'platoon': clara.expect('invite')['platoon']})
        self.platoon_of(clara, lambda m: m['platoon'] and len(m['platoon']['members']) == 2)
        anna.send({'type': 'leave'})
        handed = self.platoon_of(clara, lambda m: m['platoon'] and len(m['platoon']['members']) == 1)
        self.assertEqual(clara.id, handed['commander'])
        clara.close()
        gone = anna.expect('presence', lambda m: len(m['players']) == 2)
        self.assertEqual([0, 0], [row['platoon'] for row in gone['players']])
        self.assertEqual({}, room.service.platoons)

    def test_accepting_a_full_platoon_pushes_a_bot_out(self):
        room = self.open()
        anna = room.control('Anna', vehicle_of(6))
        boris = room.control('Boris', vehicle_of(6))
        anna.send({'type': 'fill'})
        self.platoon_of(anna, lambda m: m['platoon'] and len(m['platoon']['members']) == 3)
        anna.send({'type': 'invite', 'targets': [boris.id]})
        boris.send({'type': 'accept', 'platoon': boris.expect('invite')['platoon']})
        platoon = self.platoon_of(boris, lambda m: m['platoon'] is not None)
        self.assertEqual(['player', 'bot', 'player'], [row['kind'] for row in platoon['members']])

    def test_room_host_outside_the_platoon_keeps_the_start_button(self):
        room = self.open()
        room.worker()
        host_control = room.control('Host', vehicle_of(6))
        host = room.player(host_control, team=1)
        anna, boris, platoon = self.pair(room)
        anna.send({'type': 'fill'})
        boris.send({'type': 'ready', 'ready': True})
        self.platoon_of(anna, lambda m: m['platoon']['members'][1]['ready'] and len(m['platoon']['members']) == 3)
        self.commander_ready(anna)
        anna.send({'type': 'queue', 'start': True})
        anna.expect('join_room')
        game_a = room.player(anna, team=1)
        game_b = room.player(boris, team=2)
        self.assertEqual('Host', anna.expect('notice', lambda m: m['code'] == 'waiting_host')['name'])
        self.assertTrue(game_a.absent('battle_start', 1.0))
        self.assertEqual('waiting', room.state.phase)
        host.send({'type': 'start_battle', 'round_id': host.welcome['round_id']})
        try:
            start = game_a.expect('battle_start', seconds=15.0)
        except AssertionError:
            host.pump(0.5)
            raise AssertionError([m for m in host.seen if m.get('type') != 'roster'])
        teams = dict((row['name'], row['team']) for row in start['players'])
        self.assertEqual(teams['Anna'], teams['Boris'])
        self.assertEqual('random', start['bot_tier_mode'])
        group = anna.expect('battle_platoons')['groups'][0]
        self.assertEqual(1, len(group['bot_ids']))
        self.assertNotIn(host.id, group['player_ids'])

    def test_two_platoons_meet_on_opposite_teams(self):
        room = self.open()
        room.worker()
        anna, boris, platoon = self.pair(room)
        clara = room.control('Clara', vehicle_of(7))
        clara.send({'type': 'fill'})
        self.platoon_of(clara, lambda m: m['platoon'] and len(m['platoon']['members']) == 3)
        boris.send({'type': 'ready', 'ready': True})
        self.platoon_of(anna, lambda m: m['platoon']['members'][1]['ready'])
        self.commander_ready(anna)
        anna.send({'type': 'queue', 'start': True})
        clara.send({'type': 'queue', 'start': True})
        anna.expect('join_room')
        clara.expect('join_room')
        game_a = room.player(anna)
        game_b = room.player(boris)
        game_c = room.player(clara)
        start = game_c.expect('battle_start', seconds=15.0)
        teams = dict((row['name'], row['team']) for row in start['players'])
        self.assertEqual(teams['Anna'], teams['Boris'])
        self.assertNotEqual(teams['Anna'], teams['Clara'])
        groups = clara.expect('battle_platoons')['groups']
        self.assertEqual(2, len(groups))
        self.assertEqual(sorted([1, 2]), sorted(group['team'] for group in groups))

    def test_start_without_the_hidden_worker_is_reported_and_retried(self):
        room = self.open()
        anna = room.control('Anna', vehicle_of(6))
        anna.send({'type': 'create'})
        self.platoon_of(anna)
        anna.send({'type': 'queue', 'start': True})
        anna.expect('join_room')
        game = room.player(anna)
        denied = anna.expect('notice', lambda m: m['code'] == 'start_denied')
        self.assertEqual('simulation_worker_required', denied['reason'])
        self.assertEqual('waiting', room.state.phase)
        self.assertEqual('random', room.state.bot_tier_mode)
        room.worker()
        game.expect('battle_start', seconds=15.0)
        anna.send({'type': 'queue', 'start': False})
        self.assertTrue(anna.absent('leave_room', 0.5))

    def test_stopping_the_queue_sends_members_out_of_the_room(self):
        room = self.open()
        anna = room.control('Anna', vehicle_of(6))
        anna.send({'type': 'create'})
        self.platoon_of(anna)
        anna.send({'type': 'queue', 'start': True})
        anna.expect('join_room')
        anna.send({'type': 'queue', 'start': False})
        anna.expect('leave_room')
        self.assertEqual('idle', self.platoon_of(anna, lambda m: m['platoon']['state'] == 'idle')['state'])


class LobbyTests(Base):

    def platoon(self, room, vehicle, bots=True):
        anna = room.control('Anna', vehicle)
        if bots:
            anna.send({'type': 'fill'})
            self.platoon_of(anna, lambda m: m['platoon'] and len(m['platoon']['members']) == 3)
        else:
            anna.send({'type': 'create'})
            self.platoon_of(anna)
        return anna

    def queue(self, anna, lobby):
        anna.send({'type': 'queue', 'start': True, 'lobby': lobby})
        anna.expect('join_room')

    def test_the_platoon_battle_takes_the_last_lan_room(self):
        room = self.open()
        room.worker()
        anna = self.platoon(room, vehicle_of(6))
        pool = sorted(room.state._active_map_pool())
        chosen = pool[len(pool) // 2]
        self.queue(anna, {'map': chosen, 'round_seconds': 600, 'team_sizes': {'1': 10, '2': 10},
                          'bot_skill_mode': 'brutal', 'bot_tier_mode': 'same',
                          'team_classes': class_rows(['mediumTank', 'heavyTank'])})
        game = room.player(anna)
        start = game.expect('battle_start', seconds=15.0)
        self.assertEqual(chosen, start['map'])
        self.assertEqual({'1': 10, '2': 10}, start['team_sizes'])
        self.assertEqual('brutal', start['bot_skill_mode'])
        self.assertEqual('same', start['bot_tier_mode'])
        self.assertEqual(['mediumTank', 'heavyTank'], start['team_classes']['1']['order'])
        self.assertFalse(start['team_classes']['1']['random'])
        self.assertTrue(start['team_classes']['2']['random'])
        self.assertEqual(600.0, room.state.battle_duration_seconds)
        self.assertEqual(19, len(start['bots']))
        group = anna.expect('battle_platoons')['groups'][0]
        self.assertEqual(2, len(group['bot_ids']))
        with room.state.lock:
            room.state._reset_round()
        self.platoon_of(anna, lambda m: m['platoon']['state'] == 'idle')
        self.assertEqual('same', room.state.bot_tier_mode)
        self.assertEqual({1: 10, 2: 10}, room.state.team_sizes)

    def test_an_unknown_map_and_too_small_teams_still_start_the_platoon(self):
        room = self.open()
        room.worker()
        anna = self.platoon(room, vehicle_of(6))
        self.queue(anna, {'map': '90_baretest', 'round_seconds': 30, 'team_sizes': {'1': 1, '2': 1},
                          'bot_tier_mode': 'nonsense', 'team_classes': {'1': 'bad'}})
        game = room.player(anna)
        start = game.expect('battle_start', seconds=15.0)
        self.assertIn(start['map'], room.state._active_map_pool())
        self.assertEqual({'1': 3, '2': 3}, start['team_sizes'])
        self.assertEqual('random', start['bot_tier_mode'])
        self.assertEqual(900.0, room.state.battle_duration_seconds)
        group = anna.expect('battle_platoons')['groups'][0]
        self.assertEqual(2, len(group['bot_ids']))

    def test_classes_that_cannot_be_filled_are_random_for_one_battle(self):
        room = self.open()
        room.worker()
        anna = self.platoon(room, vehicle_of(1, 'lightTank'), bots=False)
        self.queue(anna, {'bot_tier_mode': 'same', 'team_classes': class_rows(['SPG'], ['SPG'])})
        game = room.player(anna)
        start = game.expect('battle_start', seconds=15.0)
        anna.expect('notice', lambda m: m['code'] == 'classes_random')
        self.assertTrue(start['team_classes']['1']['random'])
        self.assertTrue(start['team_classes']['2']['random'])
        with room.state.lock:
            room.state._reset_round()
        deadline = time.time() + 3.0
        while room.state.team_classes['1']['random'] and time.time() < deadline:
            time.sleep(0.05)
        self.assertFalse(room.state.team_classes['1']['random'])
        self.assertEqual(['SPG'], room.state.team_classes['1']['order'])

    def test_the_room_host_gets_bot_tier_and_classes_back(self):
        room = self.open()
        room.worker()
        anna = room.control('Anna', vehicle_of(6))
        boris = room.control('Boris', vehicle_of(6))
        room.player(anna)
        room.player(boris)
        lobby = {'bot_tier_mode': 'minus2_0', 'team_classes': class_rows(['heavyTank', 'lightTank'])}
        boris.send({'type': 'room_lobby', 'lobby': lobby})
        self.assertEqual([], boris.expect('room_lobby')['applied'])
        self.assertEqual('random', room.state.bot_tier_mode)
        anna.send({'type': 'room_lobby', 'lobby': lobby})
        self.assertEqual(['bot_tier_mode', 'team_classes'], anna.expect('room_lobby')['applied'])
        self.assertEqual('minus2_0', room.state.bot_tier_mode)
        self.assertEqual(['heavyTank', 'lightTank'], room.state.team_classes['1']['order'])
        self.assertFalse(room.state.team_classes['1']['random'])
        anna.send({'type': 'room_lobby', 'lobby': {'bot_tier_mode': 'nonsense'}})
        self.assertEqual([], anna.expect('room_lobby')['applied'])

    def wait_for(self, check, seconds=5.0):
        deadline = time.time() + seconds
        while time.time() < deadline:
            if check():
                return True
            time.sleep(0.05)
        return False

    def test_the_platoon_commander_changes_the_room_without_being_its_host(self):
        room = self.open()
        room.worker()
        anna = room.control('Anna', vehicle_of(6))
        boris = room.control('Boris', vehicle_of(6))
        anna_game = room.player(anna)
        boris_game = room.player(boris)
        state = room.state
        self.assertEqual(anna_game.id, state.host_player_id)
        boris_game.send({'type': 'set_bot_tier_mode', 'mode': 'minus2_0'})
        boris_game.expect('bot_tier_mode_denied')
        self.assertEqual('random', state.bot_tier_mode)
        boris.send({'type': 'create'})
        self.platoon_of(boris, lambda m: m['platoon'] and m['platoon']['commander'] == boris.id)
        boris_game.send({'type': 'set_bot_tier_mode', 'mode': 'minus2_0'})
        boris_game.send({'type': 'set_bot_skill_mode', 'mode': 'brutal'})
        boris_game.send({'type': 'set_team_size', 'team': 2, 'size': 5})
        boris_game.send({'type': 'set_team_class', 'team': 2, 'class_tag': 'random', 'allowed': False})
        boris_game.send({'type': 'set_team_class', 'team': 2, 'class_tag': 'heavyTank', 'allowed': False})
        self.assertTrue(self.wait_for(lambda: (state.bot_tier_mode, state.bot_skill_mode, state.team_sizes[2])
                                      == ('minus2_0', 'brutal', 5)),
                        (state.bot_tier_mode, state.bot_skill_mode, state.team_sizes))
        self.assertTrue(self.wait_for(lambda: not state.team_classes['2']['random']
                                      and 'heavyTank' not in state.team_classes['2']['order']),
                        state.team_classes['2'])
        self.assertEqual(anna_game.id, state.host_player_id)
        boris.send({'type': 'invite', 'targets': [anna.id]})
        anna.send({'type': 'accept', 'platoon': anna.expect('invite')['platoon']})
        self.platoon_of(boris, lambda m: len(m['platoon']['members']) == 2)
        anna.send({'type': 'ready', 'ready': True})
        self.platoon_of(boris, lambda m: m['platoon']['members'][1]['ready'])
        boris.send({'type': 'ready', 'ready': True})
        self.platoon_of(boris, lambda m: m['platoon']['members'][0]['ready'])
        boris.send({'type': 'vehicle', 'vehicle': vehicle_of(6, 'heavyTank')})
        self.platoon_of(boris, lambda m: not m['platoon']['members'][0]['ready'])
        boris.send({'type': 'leave'})
        self.platoon_of(anna, lambda m: m['platoon'] and m['platoon']['commander'] == anna.id)
        boris.send({'type': 'create'})
        self.platoon_of(boris, lambda m: m['platoon'] and m['platoon']['commander'] == boris.id)
        boris.send({'type': 'queue', 'start': True})
        self.platoon_of(boris, lambda m: m['platoon']['state'] == 'queue')
        boris_game.send({'type': 'set_bot_tier_mode', 'mode': 'same'})
        boris_game.expect('bot_tier_mode_denied')
        self.assertEqual('minus2_0', state.bot_tier_mode)


class BotOrderTests(Base):

    def battle(self, room):
        control = room.control('Anna', vehicle_of(6))
        game = room.player(control, team=1)
        game.send({'type': 'start_battle', 'round_id': game.welcome['round_id']})
        start = game.expect('battle_start', seconds=15.0)
        team = [row for row in start['players'] if row['id'] == game.id][0]['team']
        allies = [row for row in start['bots'] if row['team'] == team]
        enemies = [row for row in start['bots'] if row['team'] != team]
        state = room.state
        with state.lock:
            player = state.players[game.id]
            player.x, player.z, player.alive, player.client_position = 0.0, 0.0, True, True
            for index, row in enumerate(allies + enemies):
                pose = dict(state.bot_states.get(row['id']) or {})
                pose.update(id=row['id'], team=row['team'], alive=True, world_pose=True,
                            x=10.0 * (index + 1), y=0.0, z=5.0)
                state.bot_states[row['id']] = pose
            state.bot_manifest = [{'id': row['id'], 'team': row['team'],
                                   'profile': {'class_tag': 'SPG' if row is allies[0] else MEDIUM}}
                                  for row in allies + enemies]
        return control, game, team, allies, enemies

    def orders(self):
        return sys.modules['ported_ext_platoon_orders']

    def test_ground_order_sends_the_three_nearest_tanks_without_artillery(self):
        room = self.open()
        room.worker()
        control, game, team, allies, enemies = self.battle(room)
        state = room.state
        expected = [row['id'] for row in allies[1:4]]
        control.send({'type': 'ground_order', 'x': 'left', 'z': 3})
        self.assertEqual('bad_request', control.expect('error')['code'])
        control.send({'type': 'ground_order', 'x': 120.5, 'z': -40.25})
        answer = control.expect('ground_order')
        self.assertEqual(expected, answer['bot_ids'])
        self.assertEqual(3, len([name for name in answer['names'] if name]))
        with state.lock:
            active = state._active_team_commands_locked()
        ground = [row for row in active if 'ported_point' in row]
        self.assertEqual(1, len(ground))
        self.assertEqual(('ATTENTIONTOCELL', game.id, expected, {'x': 120.5, 'z': -40.25}),
                         (ground[0]['command'], ground[0]['issuer_id'], ground[0]['recipient_bot_ids'],
                          ground[0]['ported_point']))
        planner = type(state.bot_planner)
        order = {'move_position': {'x': 0.0, 'y': 0.0, 'z': 0.0}, 'combat_mode': 'route'}
        bot = {'id': expected[0], 'team': team, 'state': {'x': 10.0, 'y': 7.5, 'z': 5.0}, 'profile': {}}
        planner._apply_team_order(order, bot, ground[0], [], {'arena_bounds': None}, None, None)
        self.assertEqual(('team_attention_cell', {'x': 120.5, 'y': 7.5, 'z': -40.25}, [100.5, -60.25, 140.5, -20.25]),
                         (order['combat_mode'], order['move_position'], order['move_area_bounds']))
        control.send({'type': 'ground_order', 'x': 5.0, 'z': 5.0})
        control.expect('ground_order')
        with state.lock:
            active = state._active_team_commands_locked()
        self.assertEqual([{'x': 5.0, 'z': 5.0}], [row['ported_point'] for row in active if 'ported_point' in row])

    def test_platoon_bots_follow_the_commander_and_take_his_target(self):
        room = self.open()
        room.worker()
        control, game, team, allies, enemies = self.battle(room)
        state = room.state
        mate = allies[0]['id']
        control.send({'type': 'battle_invite', 'kind': 'bot', 'id': mate})
        control.expect('battle_platoons')
        with state.lock:
            active = state._active_team_commands_locked()
        follow = [row for row in active if row['command'] == 'FOLLOWME']
        self.assertEqual([(game.id, [mate])], [(row['issuer_id'], row['recipient_bot_ids']) for row in follow])
        self.assertNotIn('ported_focus', follow[0])
        with state.lock:
            self.orders().ORDERS.note_damage(state, ('player', game.id), ('bot', enemies[0]['id']))
            self.orders().ORDERS.note_damage(state, ('bot', allies[1]['id']), ('player', game.id))
            active = state._active_team_commands_locked()
        follow = [row for row in active if row['command'] == 'FOLLOWME'][0]
        self.assertEqual({'target_kind': 'bot', 'target_id': enemies[0]['id']}, follow['ported_focus'])
        with state.lock:
            state.tick += 1
            self.orders().ORDERS.note_damage(state, ('bot', enemies[1]['id']), ('player', game.id))
            active = state._active_team_commands_locked()
        follow = [row for row in active if row['command'] == 'FOLLOWME'][0]
        self.assertEqual(enemies[1]['id'], follow['ported_focus']['target_id'])
        planner = state.bot_planner
        planner._ported_focus = {mate: follow['ported_focus']}
        contact = {'target_kind': 'bot', 'id': enemies[1]['id'], 'visible': True, 'shootable_by_bot_ids': [mate]}
        stock = type(planner)._contacts_for_bot
        type(planner)._contacts_for_bot = classmethod(lambda cls, bot, contacts, now=None: [contact])
        try:
            bot = {'id': mate, 'team': team, 'state': {'x': 0.0, 'z': 0.0, 'alive': True, 'ammo_remaining': [5]}, 'profile': {}}
            assigned = planner._assign_targets([bot], [], 0.0)
            self.assertEqual({mate: contact}, assigned)
            planner._ported_focus = {}
            self.assertEqual({}, planner._assign_targets([bot], [], 0.0))
            wrapped = sys.modules['ported_ext_platoon_orders']
            self.assertTrue(getattr(type(planner), wrapped.MARK))
        finally:
            type(planner)._contacts_for_bot = stock
        with state.lock:
            state.bot_states[enemies[1]['id']]['alive'] = False
            active = state._active_team_commands_locked()
        follow = [row for row in active if row['command'] == 'FOLLOWME'][0]
        self.assertEqual(enemies[0]['id'], follow['ported_focus']['target_id'])

    def test_helpers_keep_following_after_the_call_and_a_ground_order_takes_them(self):
        room = self.open()
        room.worker()
        control, game, team, allies, enemies = self.battle(room)
        state = room.state
        helpers = [allies[0]['id'], allies[1]['id']]
        with state.lock:
            state.team_commands['1:1:1'] = {
                'command_id': '1:1:1', 'command_seq': 1, 'round_id': state.round_id, 'command': 'HELPME',
                'team': team, 'issuer_id': game.id, 'issued_tick': state.tick,
                'expires_tick': state.tick + 5, 'recipient_bot_ids': list(helpers)}
            first = state._active_team_commands_locked()
            state.team_commands.clear()
            second = state._active_team_commands_locked()
        self.assertEqual(2, len([row for row in first if row['recipient_bot_ids'] == helpers]))
        kept = [row for row in second if row['command'] == 'FOLLOWME']
        self.assertEqual([(game.id, helpers)], [(row['issuer_id'], row['recipient_bot_ids']) for row in kept])
        control.send({'type': 'ground_order', 'x': 50.0, 'z': 50.0})
        answer = control.expect('ground_order')
        with state.lock:
            third = state._active_team_commands_locked()
        left = [row for row in third if row['command'] == 'FOLLOWME']
        self.assertEqual([], [ident for row in left for ident in row['recipient_bot_ids'] if ident in answer['bot_ids']])
        with state.lock:
            state.players[game.id].alive = False
            last = state._active_team_commands_locked()
        self.assertEqual([], last)


class BattleInviteTests(Base):

    def battle(self, room, names):
        controls = [room.control(name, vehicle_of(6)) for name in names]
        games = [room.player(control, team=1) for control in controls]
        games[0].send({'type': 'start_battle', 'round_id': games[0].welcome['round_id']})
        start = games[0].expect('battle_start', seconds=15.0)
        return controls, games, start

    def test_player_and_bot_join_a_platoon_during_the_battle(self):
        room = self.open()
        room.worker()
        (anna, boris), (game_a, game_b), start = self.battle(room, ['Anna', 'Boris'])
        teams = dict((row['id'], row['team']) for row in start['players'])
        self.assertEqual(teams[game_a.id], teams[game_b.id])
        allies = [row for row in start['bots'] if row['team'] == teams[game_a.id]]
        enemies = [row for row in start['bots'] if row['team'] != teams[game_a.id]]
        anna.send({'type': 'battle_invite', 'kind': 'bot', 'id': enemies[0]['id']})
        self.assertEqual('other_team', anna.expect('error')['code'])
        anna.send({'type': 'battle_invite', 'kind': 'player', 'id': game_b.id})
        invite = boris.expect('invite')
        self.assertTrue(invite['battle'])
        self.assertEqual(game_a.id, invite['player_id'])
        sent = anna.expect('invited')
        self.assertEqual((['Boris'], game_b.id), (sent['names'], sent['player_id']))
        boris.send({'type': 'accept', 'platoon': invite['platoon']})
        groups = boris.expect('battle_platoons', lambda m: any(len(g['player_ids']) == 2 for g in m['groups']))
        self.assertEqual(start['round_id'], groups['round_id'])
        group = [g for g in groups['groups'] if g['platoon'] == invite['platoon']][0]
        self.assertEqual([game_a.id, game_b.id], group['player_ids'])
        self.assertEqual(game_a.id, group['commander_id'])
        platoon = self.platoon_of(anna, lambda m: m['platoon'] and len(m['platoon']['members']) == 2)
        self.assertEqual('battle', platoon['state'])
        boris.send({'type': 'battle_invite', 'kind': 'bot', 'id': allies[1]['id']})
        self.assertEqual('commander_only', boris.expect('error')['code'])
        anna.send({'type': 'battle_invite', 'kind': 'bot', 'id': allies[1]['id']})
        groups = anna.expect('battle_platoons', lambda m: any(g['bot_ids'] == [allies[1]['id']] for g in m['groups']))
        self.assertEqual('joined', anna.expect('notice')['code'])
        full = self.platoon_of(boris, lambda m: m['platoon'] and len(m['platoon']['members']) == 3)
        self.assertEqual(allies[1]['name'], full['members'][2]['name'])
        self.assertTrue(full['members'][2]['vehicle'])
        anna.send({'type': 'battle_invite', 'kind': 'bot', 'id': allies[2]['id']})
        self.assertEqual('full', anna.expect('error')['code'])
        with room.state.lock:
            room.state._reset_round()
        after = self.platoon_of(anna, lambda m: m['platoon']['state'] == 'idle')
        self.assertEqual(3, len(after['members']))

    def test_alone_in_a_battle_a_bot_becomes_the_mate(self):
        room = self.open()
        room.worker()
        (anna,), (game,), start = self.battle(room, ['Anna'])
        team = [row for row in start['players'] if row['id'] == game.id][0]['team']
        allies = [row for row in start['bots'] if row['team'] == team]
        anna.send({'type': 'battle_invite', 'kind': 'bot', 'id': allies[0]['id']})
        groups = anna.expect('battle_platoons')
        self.assertEqual(start['round_id'], groups['round_id'])
        group = groups['groups'][0]
        self.assertEqual(([game.id], [allies[0]['id']], game.id),
                         (group['player_ids'], group['bot_ids'], group['commander_id']))
        platoon = self.platoon_of(anna, lambda m: m['platoon'] and len(m['platoon']['members']) == 2)
        self.assertEqual(('battle', team), (platoon['state'], platoon['team']))
        anna.send({'type': 'battle_invite', 'kind': 'bot', 'id': 999999})
        self.assertEqual('other_team', anna.expect('error')['code'])
        anna.send({'type': 'battle_invite', 'kind': 'bot', 'id': allies[0]['id']})
        self.assertEqual('in_platoon', anna.expect('error')['code'])

    def test_refused_outside_a_battle_and_for_a_player_without_the_pack(self):
        room = self.open()
        room.worker()
        anna = room.control('Anna', vehicle_of(6))
        anna.send({'type': 'battle_invite', 'kind': 'bot', 'id': 1})
        self.assertEqual('not_in_battle', anna.expect('error')['code'])
        game = room.player(anna, team=1)
        plain = type('Plain', (), {'name': 'Carl', 'vehicle': vehicle_of(6)})()
        carl = room.player(plain, team=1)
        game.send({'type': 'start_battle', 'round_id': game.welcome['round_id']})
        game.expect('battle_start', seconds=15.0)
        anna.send({'type': 'battle_invite', 'kind': 'player', 'id': carl.id})
        self.assertEqual('no_pack', anna.expect('error')['code'])
        anna.send({'type': 'battle_invite', 'kind': 'player', 'id': game.id})
        self.assertEqual('other_team', anna.expect('error')['code'])

    def test_decline_and_a_commander_of_his_own_battle_platoon(self):
        room = self.open()
        room.worker()
        (anna, boris), (game_a, game_b), start = self.battle(room, ['Anna', 'Boris'])
        team = [row for row in start['players'] if row['id'] == game_a.id][0]['team']
        allies = [row for row in start['bots'] if row['team'] == team]
        anna.send({'type': 'battle_invite', 'kind': 'player', 'id': game_b.id})
        invite = boris.expect('invite')
        boris.send({'type': 'decline', 'platoon': invite['platoon']})
        declined = anna.expect('notice', lambda m: m['code'] == 'declined')
        self.assertEqual(('Boris', game_b.id), (declined['name'], declined['player_id']))
        anna.send({'type': 'battle_invite', 'kind': 'player', 'id': game_b.id})
        invite = boris.expect('invite')
        boris.send({'type': 'battle_invite', 'kind': 'bot', 'id': allies[0]['id']})
        self.assertEqual(2, len(boris.expect('battle_platoons')['groups']))
        boris.send({'type': 'accept', 'platoon': invite['platoon']})
        self.assertEqual('invite_gone', boris.expect('error')['code'])
        anna.send({'type': 'battle_invite', 'kind': 'player', 'id': game_b.id})
        self.assertEqual('in_platoon', anna.expect('error')['code'])


class EarlyLeaveTests(Base):

    def platoon_battle(self, room, humans):
        anna = room.control('Anna', vehicle_of(6))
        controls = [anna]
        if humans > 1:
            boris = room.control('Boris', vehicle_of(6))
            anna.send({'type': 'invite', 'targets': [boris.id]})
            boris.send({'type': 'accept', 'platoon': boris.expect('invite')['platoon']})
            self.platoon_of(anna, lambda m: m['platoon'] and len(m['platoon']['members']) == 2)
            boris.send({'type': 'ready', 'ready': True})
            self.platoon_of(anna, lambda m: m['platoon']['members'][1]['ready'])
            self.commander_ready(anna)
            controls.append(boris)
        anna.send({'type': 'fill'})
        self.platoon_of(anna, lambda m: m['platoon'] and len(m['platoon']['members']) == 3)
        anna.send({'type': 'queue', 'start': True})
        for control in controls:
            control.expect('join_room')
        games = [room.player(control) for control in controls]
        start = games[0].expect('battle_start', seconds=15.0)
        group = anna.expect('battle_platoons')['groups'][0]
        state = room.state
        with state.lock:
            state.phase = 'battle'
            for row in start['bots']:
                state.bot_states[row['id']] = {'id': row['id'], 'team': row['team'], 'alive': True,
                                               'health': 500, 'world_pose': True, 'x': 0.0, 'y': 0.0, 'z': 0.0}
        return controls, games, start, group

    def in_battle(self, platoon):
        return dict((row['name'], row['in_battle']) for row in platoon['members'])

    def leave(self, game, start):
        game.send({'type': 'leave_battle', 'round_id': start['round_id'], 'voluntary': True})

    def kill(self, room, ident):
        with room.state.lock:
            room.state.bot_states[ident].update(alive=False, health=0)

    def wait_result(self, room, seconds=5.0):
        deadline = time.time() + seconds
        while time.time() < deadline:
            if room.state.battle_result is not None:
                return room.state.battle_result
            time.sleep(0.05)
        return None

    def test_bot_mates_keep_the_battle_until_they_are_destroyed(self):
        room = self.open()
        room.worker()
        (anna, boris), (game_a, game_b), start, group = self.platoon_battle(room, 2)
        bot = group['bots'][0]
        ident = group['bot_ids'][0]
        first = self.platoon_of(anna, lambda m: m['platoon']['state'] == 'battle')
        self.assertEqual({'Anna': True, 'Boris': True, bot: True}, self.in_battle(first))
        self.leave(game_a, start)
        left = self.platoon_of(anna, lambda m: not self.in_battle(m['platoon'])['Anna'])
        self.assertEqual({'Anna': False, 'Boris': True, bot: True}, self.in_battle(left))
        self.assertEqual(('battle', None), (room.state.phase, room.state.battle_result))
        self.leave(game_b, start)
        alone = self.platoon_of(boris, lambda m: not self.in_battle(m['platoon'])['Boris'])
        self.assertEqual({'Anna': False, 'Boris': False, bot: True}, self.in_battle(alone))
        self.assertEqual('battle', alone['state'])
        time.sleep(0.6)
        self.assertEqual(('battle', None), (room.state.phase, room.state.battle_result))
        self.assertEqual(start['round_id'], room.service.kept_round)
        self.kill(room, ident)
        self.assertIsNotNone(self.wait_result(room))
        back = self.platoon_of(anna, lambda m: not any(self.in_battle(m['platoon']).values()))
        self.assertEqual('battle', back['state'])
        self.assertIsNone(room.service.kept_round)
        with room.state.lock:
            room.state._reset_round()
        idle = self.platoon_of(anna, lambda m: m['platoon']['state'] == 'idle')
        self.assertEqual(3, len(idle['members']))
        self.assertFalse(any(self.in_battle(idle).values()))

    def test_one_player_and_two_bot_mates_one_destroyed_after_the_other(self):
        room = self.open()
        room.worker()
        (anna,), (game,), start, group = self.platoon_battle(room, 1)
        first, second = group['bot_ids']
        self.leave(game, start)
        kept = self.platoon_of(anna, lambda m: not self.in_battle(m['platoon'])['Anna'])
        self.assertEqual([True, True], [row['in_battle'] for row in kept['members'][1:]])
        self.kill(room, first)
        one = self.platoon_of(anna, lambda m: sum(self.in_battle(m['platoon']).values()) == 1)
        self.assertEqual(1, sum(self.in_battle(one).values()))
        time.sleep(0.6)
        self.assertIsNone(room.state.battle_result)
        self.kill(room, second)
        self.assertIsNotNone(self.wait_result(room))

    def test_leaving_the_platoon_ends_a_kept_battle(self):
        room = self.open()
        room.worker()
        (anna,), (game,), start, group = self.platoon_battle(room, 1)
        self.leave(game, start)
        self.platoon_of(anna, lambda m: not self.in_battle(m['platoon'])['Anna'])
        time.sleep(0.4)
        self.assertIsNone(room.state.battle_result)
        anna.send({'type': 'leave'})
        self.assertIsNone(anna.expect('platoon', lambda m: m['platoon'] is None)['platoon'])
        self.assertIsNotNone(self.wait_result(room))

    def test_a_battle_without_platoon_bots_still_ends_at_once(self):
        room = self.open()
        room.worker()
        anna = room.control('Anna', vehicle_of(6))
        game = room.player(anna, team=1)
        game.send({'type': 'start_battle', 'round_id': game.welcome['round_id']})
        start = game.expect('battle_start', seconds=15.0)
        with room.state.lock:
            room.state.phase = 'battle'
        self.leave(game, start)
        self.assertIsNotNone(self.wait_result(room, 3.0))
        self.assertIsNone(room.service.kept_round)


class ChatTests(Base):

    def trio(self, room):
        anna = room.control('Anna', vehicle_of(6))
        boris = room.control('Boris', vehicle_of(6))
        clara = room.control('Clara', vehicle_of(6))
        anna.send({'type': 'invite', 'targets': [boris.id]})
        boris.send({'type': 'accept', 'platoon': boris.expect('invite')['platoon']})
        platoon = self.platoon_of(anna, lambda m: m['platoon'] and len(m['platoon']['members']) == 2)
        return anna, boris, clara, platoon

    def test_a_message_reaches_every_player_of_the_platoon_and_nobody_else(self):
        room = self.open()
        anna, boris, clara, platoon = self.trio(room)
        anna.send({'type': 'chat', 'seq': 7, 'text': '  Hello\tplatoon \u00e9\u4e2d  '})
        self.assertEqual({'type': 'chat_ack', 'seq': 7, 'ok': True}, anna.expect('chat_ack'))
        mine = anna.expect('chat')
        theirs = boris.expect('chat')
        self.assertEqual(mine, theirs)
        self.assertEqual('Hello platoon \u00e9\u4e2d', theirs['text'])
        self.assertEqual((anna.id, 'Anna', platoon['id']), (theirs['sender'], theirs['name'], theirs['platoon']))
        self.assertAlmostEqual(time.time(), theirs['at'], delta=5.0)
        self.assertTrue(clara.absent('chat', 0.5))
        time.sleep(0.6)
        boris.send({'type': 'chat', 'seq': 1, 'text': 'x' * 600})
        self.assertTrue(boris.expect('chat_ack')['ok'])
        long = anna.expect('chat')
        self.assertEqual(512, len(long['text']))
        self.assertEqual(theirs['n'] + 1, long['n'])
        clara.send({'type': 'chat_history'})
        self.assertEqual({'type': 'chat_history', 'platoon': 0, 'messages': []}, clara.expect('chat_history'))
        anna.send({'type': 'invite', 'targets': [clara.id]})
        clara.send({'type': 'accept', 'platoon': clara.expect('invite')['platoon']})
        self.platoon_of(clara, lambda m: m['platoon'] and len(m['platoon']['members']) == 3)
        clara.send({'type': 'chat_history'})
        history = clara.expect('chat_history')
        self.assertEqual(platoon['id'], history['platoon'])
        self.assertEqual(['Anna', 'Boris'], [row['name'] for row in history['messages']])
        self.assertEqual(512, len(history['messages'][1]['text']))

    def test_refused_messages_are_answered_and_the_history_keeps_twenty(self):
        room = self.open()
        anna, boris, clara, platoon = self.trio(room)
        clara.send({'type': 'chat', 'seq': 3, 'text': 'hi'})
        self.assertEqual({'type': 'chat_ack', 'seq': 3, 'ok': False, 'code': 'not_in_platoon'},
                         clara.expect('chat_ack'))
        anna.send({'type': 'chat', 'seq': 4, 'text': ' \n '})
        self.assertEqual('empty', anna.expect('chat_ack')['code'])
        anna.send({'type': 'chat', 'seq': 5, 'text': 42})
        self.assertEqual('empty', anna.expect('chat_ack')['code'])
        anna.send({'type': 'chat', 'seq': 6, 'text': 'one'})
        anna.send({'type': 'chat', 'seq': 7, 'text': 'two'})
        self.assertTrue(anna.expect('chat_ack', lambda m: m['seq'] == 6)['ok'])
        self.assertEqual('too_fast', anna.expect('chat_ack', lambda m: m['seq'] == 7)['code'])
        names = type(room.service).on_chat.__globals__
        saved = names['CHAT_SECONDS']
        names['CHAT_SECONDS'] = 0.0
        try:
            for number in range(25):
                boris.send({'type': 'chat', 'seq': 100 + number, 'text': 'line %d' % number})
            self.assertTrue(boris.expect('chat_ack', lambda m: m['seq'] == 124)['ok'])
        finally:
            names['CHAT_SECONDS'] = saved
        boris.send({'type': 'chat_history'})
        history = boris.expect('chat_history')['messages']
        self.assertEqual(20, len(history))
        self.assertEqual(['line %d' % number for number in range(5, 25)], [row['text'] for row in history])
        anna.send({'type': 'leave'})
        boris.send({'type': 'leave'})
        boris.expect('platoon', lambda m: m['platoon'] is None)
        anna.send({'type': 'create'})
        fresh = self.platoon_of(anna, lambda m: m['platoon'] is not None and m['platoon']['id'] != platoon['id'])
        self.assertNotEqual(platoon['id'], fresh['id'])
        anna.send({'type': 'chat_history'})
        self.assertEqual([], anna.expect('chat_history')['messages'])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--server', default=DEFAULT_SERVER)
    parser.add_argument('--fixtures', required=True)
    args, rest = parser.parse_known_args()
    prepare(os.path.abspath(args.server), os.path.abspath(args.fixtures))
    unittest.main(argv=[sys.argv[0]] + rest, verbosity=2)


if __name__ == '__main__':
    main()
