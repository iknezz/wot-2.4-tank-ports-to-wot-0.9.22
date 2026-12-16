import copy
import json
import random
import socket
import sys
import threading
import time

TAG = '[Friends and Platoons] '
ROLE = 'friends_platoons'
VERSION = 1
TIER_SPREAD = 1
MAP_LIMIT = 80
ROUND_LIMITS = (60, 14400)
SIZE_LIMITS = (1, 15)
PLATOON_SIZE = 3
SERVER_NAMES = ('lan_battle_server', '__main__')
HELLO_LIMIT = 4096
HELLO_SECONDS = 10.0
IDLE_SECONDS = 180.0
SEND_SECONDS = 3.0
TICK_SECONDS = 0.25
JOIN_REPEAT_SECONDS = 4.0
QUEUE_SECONDS = 60.0
START_REPEAT_SECONDS = 1.0
WAIT_SECONDS = 120.0
NAME_LIMIT = 32
VEHICLE_LIMIT = 96
CHAT_LIMIT = 512
CHAT_HISTORY = 20
CHAT_SECONDS = 0.5
GLOBAL_HISTORY = 50
ARTILLERY = 'SPG'
ROOM_SETTERS = ('set_team_size', 'set_team_class', 'set_bot_tier_mode', 'set_bot_skill_mode')
BOT_CLASSES = ('heavyTank', 'mediumTank', 'lightTank', 'AT-SPG')
SERVICE = None
WAITER = []


def log(text):
    try:
        print(TAG + text)
    except Exception:
        pass


def server_module():
    for name in SERVER_NAMES:
        module = sys.modules.get(name)
        if module is not None and hasattr(module, 'ClientHandler') and hasattr(module, 'BattleState'):
            return module
    return None


def clean_text(value, limit):
    if not isinstance(value, str):
        return ''
    return ''.join(ch for ch in value if ch.isprintable())[:limit].strip()


def peek_hello(conn):
    deadline = time.time() + HELLO_SECONDS
    data = b''
    try:
        conn.settimeout(HELLO_SECONDS)
        while time.time() < deadline:
            data = conn.recv(HELLO_LIMIT, socket.MSG_PEEK)
            if not data or b'\n' in data or len(data) >= HELLO_LIMIT:
                break
            time.sleep(0.02)
    except Exception:
        return None
    if b'\n' not in data:
        return None
    line = data.split(b'\n', 1)[0]
    try:
        hello = json.loads(line.decode('utf-8'))
    except Exception:
        return None
    if not isinstance(hello, dict) or hello.get('type') != 'hello' or hello.get('role') != ROLE:
        return None
    left = len(line) + 1
    try:
        while left > 0:
            chunk = conn.recv(left)
            if not chunk:
                return None
            left -= len(chunk)
    except Exception:
        return None
    return hello


class Link(object):

    def __init__(self, link_id, conn, name, account_key):
        self.id = link_id
        self.conn = conn
        self.name = name
        self.account_key = account_key
        self.vehicle = ''
        self.alive = True
        self.last_seen = time.time()
        self.platoon = None
        self.invites = set()
        self.last_chat = 0.0
        self.last_global = 0.0
        self.send_lock = threading.Lock()

    def send(self, message):
        if not self.alive:
            return False
        try:
            payload = (json.dumps(message, separators=(',', ':')) + '\n').encode('utf-8')
            with self.send_lock:
                self.conn.sendall(payload)
            return True
        except Exception:
            self.alive = False
            return False


class Platoon(object):

    def __init__(self, platoon_id, commander):
        self.id = platoon_id
        self.commander = commander
        self.members = [{'kind': 'player', 'id': commander}]
        self.ready = set()
        self.state = 'idle'
        self.queued_at = 0.0
        self.join_sent = {}
        self.started_at = 0.0
        self.last_try = 0.0
        self.noticed = set()
        self.team = 0
        self.next_bot = 1
        self.fighting = set()
        self.chat = []
        self.lobby = {}

    def humans(self):
        return [row['id'] for row in self.members if row['kind'] == 'player']

    def bots(self):
        return [row for row in self.members if row['kind'] == 'bot']


class Service(object):

    def __init__(self, module):
        self.module = module
        self.state = None
        self.links = {}
        self.platoons = {}
        self.next_link = 1
        self.next_platoon = 1
        self.presence_dirty = False
        self.saved_lineup = None
        self.saved_classes = None
        self.groups = []
        self.groups_round = None
        self.global_chat = []
        self.next_global = 1
        self.thread = None
        self.boot = threading.Lock()
        self.random = random.Random()
        self.allowed = None
        self.true_tiers = None
        self.true_count = 0
        self.kept_round = None
        self.stock_abandoned = None
        self.next_chat = 1

    def attach(self, state, threaded=True):
        with self.boot:
            if self.state is None:
                self.state = state
            if threaded and self.thread is None:
                self.thread = threading.Thread(target=self.loop, name='friends-platoons', daemon=True)
                self.thread.start()

    def loop(self):
        while True:
            time.sleep(TICK_SECONDS)
            try:
                self.tick()
            except Exception as error:
                log('tick failed: %r' % (error,))

    def listed(self):
        for module in list(sys.modules.values()):
            if hasattr(module, 'listed_levels') and hasattr(module, 'registry_folder') and hasattr(module, 'game_root'):
                try:
                    import os
                    root = module.game_root(os.path.dirname(os.path.abspath(module.__file__)))
                    folder = module.registry_folder(root) if root else None
                    return module.listed_levels(folder) if folder else {}
                except Exception as error:
                    log('true tiers of ported tanks not read: %r' % (error,))
                    return {}
        return {}

    def tiers(self):
        table = self.module.credit_coefficients.VEHICLE_TIERS
        if self.true_tiers is None or self.true_count != len(table):
            merged = dict(table)
            listed = self.listed()
            for name in merged:
                if name in listed and listed[name] > merged[name]:
                    merged[name] = listed[name]
            self.true_tiers = merged
            self.true_count = len(table)
        return self.true_tiers

    def classes(self):
        from gui.mods.offline_lan_0922.bot_fitting_data import CLASSES
        return CLASSES

    def tier_of(self, vehicle):
        return self.tiers().get(vehicle) or 0

    def serve(self, handler, hello):
        conn = handler.request
        state = handler.server.game_server.state
        self.attach(state)
        name = clean_text(hello.get('name'), NAME_LIMIT) or 'Player'
        account_key = clean_text(hello.get('account_key'), 64)
        with state.lock:
            for other in list(self.links.values()):
                if account_key and other.account_key == account_key:
                    self.drop(other)
            link = Link(self.next_link, conn, name, account_key)
            self.next_link += 1
            self.links[link.id] = link
            link.vehicle = clean_text(hello.get('vehicle'), VEHICLE_LIMIT)
            link.send({'type': 'welcome', 'role': ROLE, 'version': VERSION, 'id': link.id,
                       'tier_spread': TIER_SPREAD, 'size': PLATOON_SIZE})
            self.presence_dirty = True
            self.flush()
        log('link %d %s connected' % (link.id, link.name))
        buffer = b''
        try:
            conn.settimeout(SEND_SECONDS)
            while link.alive:
                try:
                    chunk = conn.recv(4096)
                except socket.timeout:
                    if time.time() - link.last_seen > IDLE_SECONDS:
                        break
                    continue
                if not chunk:
                    break
                link.last_seen = time.time()
                buffer += chunk
                if len(buffer) > 65536:
                    break
                while b'\n' in buffer:
                    line, _, buffer = buffer.partition(b'\n')
                    if not line.strip():
                        continue
                    try:
                        message = json.loads(line.decode('utf-8'))
                    except Exception:
                        continue
                    if isinstance(message, dict):
                        self.receive(link, message)
        except Exception:
            pass
        finally:
            with state.lock:
                self.drop(link)
                self.flush()
            log('link %d %s left' % (link.id, link.name))

    def receive(self, link, message):
        kind = message.get('type')
        method = getattr(self, 'on_' + kind, None) if isinstance(kind, str) and kind.isidentifier() else None
        if method is None:
            return False
        with self.state.lock:
            try:
                method(link, message)
            except Exception as error:
                log('%s from %s failed: %r' % (kind, link.name, error))
                self.error(link, kind, 'failed')
            self.flush()
        return True

    def error(self, link, request, code):
        link.send({'type': 'error', 'request': request, 'code': code})

    def notice(self, platoon, code, once=False, **fields):
        if once:
            if code in platoon.noticed:
                return
            platoon.noticed.add(code)
        message = dict(fields, type='notice', code=code)
        for link_id in platoon.humans():
            link = self.links.get(link_id)
            if link is not None:
                link.send(message)

    def drop(self, link):
        if self.links.get(link.id) is not link:
            return
        link.alive = False
        self.leave(link)
        del self.links[link.id]
        self.presence_dirty = True
        try:
            link.conn.close()
        except Exception:
            pass

    def room_player(self, link):
        best = None
        for player in self.state.players.values():
            if not player.connected:
                continue
            if link.account_key and getattr(player, 'account_key', None) == link.account_key:
                return player
            if not link.account_key and player.name == link.name:
                best = player
        return best

    def presence_rows(self):
        rows = []
        waiting = self.state.phase == 'waiting'
        for link in sorted(self.links.values(), key=lambda item: item.id):
            player = self.room_player(link)
            platoon = self.platoons.get(link.platoon)
            rows.append({
                'id': link.id, 'name': link.name, 'vehicle': link.vehicle,
                'tier': self.tier_of(link.vehicle), 'platoon': link.platoon or 0,
                'commander': bool(platoon is not None and platoon.commander == link.id),
                'busy': bool(player is not None and not waiting)})
        return rows

    def platoon_wire(self, platoon):
        fighting = self.fighting(platoon)
        platoon.fighting = fighting
        members = []
        for row in platoon.members:
            if row['kind'] == 'player':
                link = self.links.get(row['id'])
                if link is None:
                    continue
                members.append({
                    'key': 'p%d' % link.id, 'kind': 'player', 'id': link.id, 'name': link.name,
                    'vehicle': link.vehicle, 'tier': self.tier_of(link.vehicle),
                    'ready': link.id in platoon.ready, 'in_battle': 'p%d' % link.id in fighting})
            else:
                members.append({
                    'key': row['key'], 'kind': 'bot', 'id': 0, 'name': row['name'],
                    'vehicle': row['vehicle'], 'tier': self.tier_of(row['vehicle']), 'ready': True,
                    'in_battle': row['key'] in fighting})
        return {'id': platoon.id, 'commander': platoon.commander, 'state': platoon.state,
                'team': platoon.team, 'size': PLATOON_SIZE, 'members': members}

    def round_live(self):
        state = self.state
        return state is not None and state.phase in ('loading', 'battle') and state.battle_result is None

    def bot_ident(self, group, name):
        wanted = set(group.get('bot_ids') or ())
        lowered = str(name).lower()
        for row in self.state.bot_roster:
            if row.get('id') in wanted and str(row.get('name', '')).lower() == lowered:
                return row['id']
        return None

    def bot_alive(self, ident):
        row = self.state.bot_states.get(ident)
        if row is None:
            return True
        try:
            health = float(row.get('health', 1))
        except (TypeError, ValueError):
            health = 1.0
        return bool(row.get('alive', health > 0)) and health > 0

    def fighting(self, platoon):
        if platoon.state != 'battle' or not self.round_live():
            return set()
        group = self.battle_group(platoon)
        found = set()
        for row in platoon.members:
            if row['kind'] == 'player':
                link = self.links.get(row['id'])
                player = self.room_player(link) if link is not None else None
                if player is None or not player.participating:
                    continue
                if group is None or player.player_id in group['player_ids']:
                    found.add('p%d' % row['id'])
            elif group is not None:
                ident = self.bot_ident(group, row['name'])
                if ident is not None and self.bot_alive(ident):
                    found.add(row['key'])
        return found

    def refresh(self, platoon):
        if self.fighting(platoon) == platoon.fighting:
            return False
        self.publish(platoon)
        return True

    def keeps_battle(self, state):
        if state is not self.state or state.phase != 'battle' or state.battle_result is not None:
            return []
        if any(player.connected and player.participating for player in state.players.values()):
            return []
        kept = []
        for platoon in sorted(self.platoons.values(), key=lambda item: item.id):
            if not any(link_id in self.links and self.links[link_id].alive for link_id in platoon.humans()):
                continue
            fighting = self.fighting(platoon)
            names = [row['name'] for row in platoon.bots() if row['key'] in fighting]
            if names:
                kept.append((platoon, names))
        return kept

    def keep_round(self, state, kept):
        if self.kept_round != state.round_id:
            self.kept_round = state.round_id
            for platoon, names in kept:
                log('round %s: no player is left in the battle, it goes on for the bots of platoon %d (%s)' % (
                    state.round_id, platoon.id, ', '.join(names)))
        for platoon, names in kept:
            self.refresh(platoon)

    def tick_battle(self):
        state = self.state
        for platoon in list(self.platoons.values()):
            if platoon.state == 'battle':
                self.refresh(platoon)
        if self.kept_round is None:
            return
        if self.kept_round != state.round_id or state.phase != 'battle' or state.battle_result is not None:
            self.kept_round = None
            return
        if self.keeps_battle(state):
            return
        if any(player.connected and player.participating for player in state.players.values()):
            return
        self.kept_round = None
        log('round %s: the platoon bots are out of the battle, the round is closed' % state.round_id)
        if self.stock_abandoned is not None:
            self.stock_abandoned(state)

    def settle_bots(self, platoon):
        if platoon.state != 'idle':
            return 0
        bots = platoon.bots()
        commander = self.links.get(platoon.commander)
        tier = self.tier_of(commander.vehicle) if commander is not None else 0
        if not bots or tier <= 0:
            return 0
        fits = [abs(self.tier_of(row['vehicle']) - tier) <= TIER_SPREAD for row in bots]
        taken = set(row['vehicle'] for row, fit in zip(bots, fits) if fit)
        changed = 0
        for row, fit in zip(bots, fits):
            if fit:
                continue
            picked = self.pick_bots(commander.vehicle, 1, taken)
            if picked:
                row['vehicle'] = picked[0]
                taken.add(picked[0])
                changed += 1
        if changed:
            log('platoon %d: %d bot tank(s) changed to fit tier %d' % (platoon.id, changed, tier))
        return changed

    def publish(self, platoon):
        try:
            self.settle_bots(platoon)
        except Exception as error:
            log('platoon bot tiers not settled: %r' % (error,))
        wire = self.platoon_wire(platoon)
        for link_id in platoon.humans():
            link = self.links.get(link_id)
            if link is not None:
                link.send({'type': 'platoon', 'platoon': wire})
        self.presence_dirty = True

    def flush(self):
        if not self.presence_dirty:
            return
        self.presence_dirty = False
        message = {'type': 'presence', 'players': self.presence_rows()}
        for link in list(self.links.values()):
            link.send(message)

    def create(self, link):
        platoon = self.platoons.get(link.platoon)
        if platoon is not None:
            return platoon
        platoon = Platoon(self.next_platoon, link.id)
        self.next_platoon += 1
        self.platoons[platoon.id] = platoon
        link.platoon = platoon.id
        link.invites.clear()
        log('platoon %d created by %s' % (platoon.id, link.name))
        return platoon

    def leave(self, link):
        platoon = self.platoons.get(link.platoon)
        link.platoon = None
        if platoon is None:
            return
        platoon.members = [row for row in platoon.members
                           if not (row['kind'] == 'player' and row['id'] == link.id)]
        platoon.ready.discard(link.id)
        if link.alive:
            link.send({'type': 'platoon', 'platoon': None})
        humans = platoon.humans()
        if not humans:
            self.disband(platoon)
            return
        if platoon.commander == link.id:
            platoon.commander = humans[0]
            platoon.ready.discard(humans[0])
        if platoon.state == 'queue':
            self.dequeue(platoon, 'member_left')
        self.publish(platoon)

    def disband(self, platoon):
        self.platoons.pop(platoon.id, None)
        for other in self.links.values():
            other.invites.discard(platoon.id)
        self.presence_dirty = True
        log('platoon %d closed' % platoon.id)

    def dequeue(self, platoon, code=None):
        if platoon.state != 'queue':
            return
        platoon.state = 'idle'
        platoon.join_sent.clear()
        platoon.noticed.clear()
        if code:
            self.notice(platoon, code)
        for link_id in platoon.humans():
            link = self.links.get(link_id)
            if link is not None:
                link.send({'type': 'leave_room'})

    def pick_bots(self, vehicle, count, taken, allowed=None):
        tiers = self.tiers()
        classes = self.classes()
        tier = tiers.get(vehicle)
        if tier is None or count <= 0:
            return []
        own = classes.get(vehicle)
        excluded = set(self.state.bot_excluded_vehicles)
        if allowed is None:
            allowed = self.allowed
        if allowed is None:
            rows = [{'name': name, 'tags': ()} for name in classes]
            allowed = set(self.module._bot_lineup_allowed_names(rows))
        pool = [name for name in classes
                if name in tiers and name not in excluded and classes[name] in BOT_CLASSES
                and (allowed is None or name in allowed) and abs(tiers[name] - tier) <= TIER_SPREAD]
        wanted = own if own in BOT_CLASSES else 'mediumTank'
        ranks = (
            [name for name in pool if classes[name] == wanted and tiers[name] == tier],
            [name for name in pool if classes[name] == wanted],
            [name for name in pool if tiers[name] == tier],
            pool)
        picked = []
        for rank in ranks:
            rows = sorted(name for name in rank if name not in picked and name not in taken and name != vehicle)
            self.random.shuffle(rows)
            for name in rows:
                if len(picked) >= count:
                    return picked
                picked.append(name)
        if len(picked) < count:
            spare = sorted(name for rank in ranks for name in rank)
            while spare and len(picked) < count:
                picked.append(self.random.choice(spare))
        return picked

    def bot_names(self, count, taken):
        names = [name for name in getattr(self.module, 'BOT_CALLSIGNS_0922', ()) if name.lower() not in taken]
        self.random.shuffle(names)
        while len(names) < count:
            names.append('Bot %d' % (len(names) + 1))
        return names[:count]

    def on_ping(self, link, message):
        link.send({'type': 'pong'})

    def chat_text(self, value):
        if not isinstance(value, str):
            return ''
        return ''.join(ch if ch.isprintable() else ' ' for ch in value).strip()[:CHAT_LIMIT].strip()

    def on_chat(self, link, message):
        seq = message.get('seq') if isinstance(message.get('seq'), int) else 0
        platoon = self.platoons.get(link.platoon)
        text = self.chat_text(message.get('text'))
        now = time.time()
        code = None
        if platoon is None:
            code = 'not_in_platoon'
        elif not text:
            code = 'empty'
        elif now - link.last_chat < CHAT_SECONDS:
            code = 'too_fast'
        if code is not None:
            link.send({'type': 'chat_ack', 'seq': seq, 'ok': False, 'code': code})
            return
        link.last_chat = now
        row = {'n': self.next_chat, 'sender': link.id, 'name': link.name, 'text': text, 'at': now}
        self.next_chat += 1
        platoon.chat.append(row)
        del platoon.chat[:-CHAT_HISTORY]
        link.send({'type': 'chat_ack', 'seq': seq, 'ok': True})
        wire = dict(row, type='chat', platoon=platoon.id)
        for link_id in platoon.humans():
            other = self.links.get(link_id)
            if other is not None:
                other.send(wire)

    def on_chat_history(self, link, message):
        platoon = self.platoons.get(link.platoon)
        link.send({'type': 'chat_history', 'platoon': platoon.id if platoon is not None else 0,
                   'messages': list(platoon.chat) if platoon is not None else []})

    def on_global_chat(self, link, message):
        seq = message.get('seq') if isinstance(message.get('seq'), int) else 0
        text = self.chat_text(message.get('text'))
        now = time.time()
        code = None
        if not text:
            code = 'empty'
        elif now - link.last_global < CHAT_SECONDS:
            code = 'too_fast'
        if code is not None:
            link.send({'type': 'global_chat_ack', 'seq': seq, 'ok': False, 'code': code})
            return
        link.last_global = now
        row = {'n': self.next_global, 'sender': link.id, 'name': link.name, 'text': text, 'at': now}
        self.next_global += 1
        self.global_chat.append(row)
        del self.global_chat[:-GLOBAL_HISTORY]
        link.send({'type': 'global_chat_ack', 'seq': seq, 'ok': True})
        wire = dict(row, type='global_chat')
        for other in list(self.links.values()):
            other.send(wire)

    def on_global_chat_history(self, link, message):
        link.send({'type': 'global_chat_history', 'messages': list(self.global_chat)})

    def on_vehicle(self, link, message):
        vehicle = clean_text(message.get('vehicle'), VEHICLE_LIMIT)
        if vehicle == link.vehicle:
            return
        link.vehicle = vehicle
        self.presence_dirty = True
        platoon = self.platoons.get(link.platoon)
        if platoon is not None:
            if platoon.state == 'idle':
                platoon.ready.discard(link.id)
            self.publish(platoon)

    def on_create(self, link, message):
        platoon = self.create(link)
        self.publish(platoon)

    def on_invite(self, link, message):
        targets = message.get('targets')
        if not isinstance(targets, list) or len(targets) > 32:
            return self.error(link, 'invite', 'bad_request')
        platoon = self.create(link)
        if platoon.commander != link.id:
            return self.error(link, 'invite', 'commander_only')
        if platoon.state != 'idle':
            return self.error(link, 'invite', 'busy')
        sent = []
        for target_id in targets:
            target = self.links.get(target_id) if isinstance(target_id, int) else None
            if target is None or target is link or target.platoon == platoon.id:
                continue
            target.invites.add(platoon.id)
            target.send({'type': 'invite', 'platoon': platoon.id, 'from': link.id, 'name': link.name,
                         'vehicle': link.vehicle})
            sent.append(target.name)
        link.send({'type': 'invited', 'names': sent})
        self.publish(platoon)

    def on_accept(self, link, message):
        platoon = self.platoons.get(message.get('platoon'))
        if platoon is None or platoon.id not in link.invites:
            return self.error(link, 'accept', 'invite_gone')
        group = None
        player = None
        if platoon.state == 'battle':
            player = self.room_player(link)
            group = self.battle_group(platoon)
            if player is None or group is None or player.team != group['team']:
                return self.error(link, 'accept', 'busy')
        elif platoon.state != 'idle':
            return self.error(link, 'accept', 'busy')
        if len(platoon.humans()) >= PLATOON_SIZE:
            return self.error(link, 'accept', 'full')
        own = self.platoons.get(link.platoon)
        if group is not None and own is not None and own.state == 'battle':
            return self.error(link, 'accept', 'in_platoon')
        fielded = set(group['bots']) if group is not None else set()
        spare = [row for row in platoon.bots() if row['name'] not in fielded]
        if len(platoon.members) - len(spare) >= PLATOON_SIZE:
            return self.error(link, 'accept', 'full')
        if link.platoon is not None:
            self.leave(link)
        while len(platoon.members) >= PLATOON_SIZE and spare:
            platoon.members.remove(spare.pop())
        link.invites.discard(platoon.id)
        link.platoon = platoon.id
        platoon.members.append({'kind': 'player', 'id': link.id})
        if group is not None:
            group['players'].append(player.name)
            group['player_ids'].append(player.player_id)
            self.send_groups()
        self.notice(platoon, 'joined', name=link.name)
        self.publish(platoon)

    def battle_group(self, platoon):
        if self.groups_round != self.state.round_id:
            return None
        for group in self.groups:
            if group['platoon'] == platoon.id:
                return group
        return None

    def send_groups(self):
        message = {'type': 'battle_platoons', 'round_id': self.groups_round, 'groups': self.groups}
        for link in list(self.links.values()):
            link.send(message)

    def enter_battle(self, platoon, player):
        state = self.state
        if self.groups_round != state.round_id:
            self.groups = []
            self.groups_round = state.round_id
        group = self.battle_group(platoon)
        if group is None:
            group = {'platoon': platoon.id, 'team': player.team, 'players': [player.name],
                     'player_ids': [player.player_id], 'bots': [], 'bot_ids': [],
                     'commander_id': player.player_id}
            self.groups.append(group)
        if platoon.state == 'idle':
            platoon.state = 'battle'
            platoon.team = player.team
            platoon.ready.clear()
        return group

    def player_link(self, player):
        for link in self.links.values():
            if self.room_player(link) is player:
                return link
        return None

    def room_editor(self, state, player_id):
        if player_id is None or player_id == state.host_player_id or state.phase != 'waiting':
            return False
        player = state.players.get(player_id)
        if player is None or not player.connected:
            return False
        link = self.player_link(player)
        platoon = self.platoons.get(link.platoon) if link is not None else None
        return platoon is not None and platoon.commander == link.id and platoon.state == 'idle'

    def on_battle_invite(self, link, message):
        state = self.state
        player = self.room_player(link)
        if player is None or state.phase == 'waiting':
            return self.error(link, 'battle_invite', 'not_in_battle')
        kind = message.get('kind')
        ident = message.get('id')
        if kind not in ('player', 'bot') or not isinstance(ident, int):
            return self.error(link, 'battle_invite', 'bad_request')
        platoon = self.platoons.get(link.platoon)
        if platoon is not None and platoon.commander != link.id:
            return self.error(link, 'battle_invite', 'commander_only')
        if platoon is not None and platoon.state not in ('idle', 'battle'):
            return self.error(link, 'battle_invite', 'busy')
        group = self.battle_group(platoon) if platoon is not None else None
        fielded = set(group['bots']) if group is not None else set()
        spare = [row for row in platoon.bots() if row['name'] not in fielded] if platoon is not None else []
        if platoon is not None and len(platoon.members) - len(spare) >= PLATOON_SIZE:
            return self.error(link, 'battle_invite', 'full')
        if kind == 'bot':
            row = next((item for item in state.bot_roster if item['id'] == ident), None)
            if row is None or row['team'] != player.team:
                return self.error(link, 'battle_invite', 'other_team')
            if any(ident in other.get('bot_ids', ()) for other in self.groups) and self.groups_round == state.round_id:
                return self.error(link, 'battle_invite', 'in_platoon')
            vehicle = clean_text(state._actor_vehicle_name('bot', ident), 96)
            if not vehicle:
                vehicle = (self.pick_bots(link.vehicle, 1, set()) or [''])[0]
            platoon = self.create(link)
            group = self.enter_battle(platoon, player)
            while len(platoon.members) >= PLATOON_SIZE and spare:
                platoon.members.remove(spare.pop())
            platoon.members.append({'kind': 'bot', 'key': 'b%d' % platoon.next_bot, 'name': row['name'],
                                    'vehicle': vehicle})
            platoon.next_bot += 1
            group['bots'].append(row['name'])
            group['bot_ids'].append(ident)
            self.send_groups()
            self.notice(platoon, 'joined', name=row['name'])
            self.publish(platoon)
            log('platoon %d: %s took the bot %s in battle' % (platoon.id, link.name, row['name']))
            return
        other = state.players.get(ident)
        if other is None or other is player or not other.connected or other.team != player.team:
            return self.error(link, 'battle_invite', 'other_team')
        target = self.player_link(other)
        if target is None:
            return self.error(link, 'battle_invite', 'no_pack')
        if target.platoon is not None:
            return self.error(link, 'battle_invite', 'in_platoon')
        platoon = self.create(link)
        self.enter_battle(platoon, player)
        target.invites.add(platoon.id)
        target.send({'type': 'invite', 'platoon': platoon.id, 'from': link.id, 'name': link.name,
                     'vehicle': link.vehicle, 'battle': True, 'player_id': player.player_id})
        link.send({'type': 'invited', 'names': [target.name], 'battle': True, 'player_id': other.player_id})
        self.publish(platoon)

    def on_decline(self, link, message):
        platoon = self.platoons.get(message.get('platoon'))
        link.invites.discard(message.get('platoon'))
        if platoon is None:
            return
        commander = self.links.get(platoon.commander)
        if commander is not None:
            player = self.room_player(link)
            commander.send({'type': 'notice', 'code': 'declined', 'name': link.name,
                            'player_id': player.player_id if player is not None else 0})

    def on_leave(self, link, message):
        self.leave(link)

    def on_kick(self, link, message):
        platoon = self.platoons.get(link.platoon)
        if platoon is None or platoon.commander != link.id:
            return self.error(link, 'kick', 'commander_only')
        if platoon.state != 'idle':
            return self.error(link, 'kick', 'busy')
        key = message.get('member')
        for row in list(platoon.members):
            if row['kind'] == 'bot' and row['key'] == key:
                platoon.members.remove(row)
                self.publish(platoon)
                return
            if row['kind'] == 'player' and 'p%d' % row['id'] == key and row['id'] != link.id:
                target = self.links.get(row['id'])
                if target is not None:
                    target.send({'type': 'notice', 'code': 'kicked', 'name': link.name})
                    self.leave(target)
                return
        self.error(link, 'kick', 'not_found')

    def on_ready(self, link, message):
        platoon = self.platoons.get(link.platoon)
        if platoon is None:
            return self.error(link, 'ready', 'no_platoon')
        if platoon.state != 'idle':
            return self.error(link, 'ready', 'busy')
        if message.get('ready'):
            if self.tier_of(link.vehicle) <= 0:
                return self.error(link, 'ready', 'vehicle')
            platoon.ready.add(link.id)
        else:
            platoon.ready.discard(link.id)
        self.publish(platoon)

    def on_fill(self, link, message):
        platoon = self.platoons.get(link.platoon) or self.create(link)
        if platoon.commander != link.id:
            return self.error(link, 'fill', 'commander_only')
        if platoon.state != 'idle':
            return self.error(link, 'fill', 'busy')
        free = PLATOON_SIZE - len(platoon.members)
        if free <= 0:
            return self.error(link, 'fill', 'full')
        taken = set(row['vehicle'] for row in platoon.bots())
        vehicles = self.pick_bots(link.vehicle, free, taken)
        if not vehicles:
            return self.error(link, 'fill', 'no_vehicle')
        used = set(row['name'].lower() for row in platoon.bots())
        used.update(other.name.lower() for other in self.links.values())
        names = self.bot_names(len(vehicles), used)
        for name, vehicle in zip(names, vehicles):
            platoon.members.append({'kind': 'bot', 'key': 'b%d' % platoon.next_bot, 'name': name, 'vehicle': vehicle})
            platoon.next_bot += 1
        self.publish(platoon)

    def on_clear_bots(self, link, message):
        platoon = self.platoons.get(link.platoon)
        if platoon is None or platoon.commander != link.id or platoon.state != 'idle':
            return self.error(link, 'clear_bots', 'commander_only')
        platoon.members = [row for row in platoon.members if row['kind'] != 'bot']
        self.publish(platoon)

    def on_queue(self, link, message):
        platoon = self.platoons.get(link.platoon)
        if platoon is None or platoon.commander != link.id:
            return self.error(link, 'queue', 'commander_only')
        if not message.get('start'):
            if platoon.state == 'queue':
                self.dequeue(platoon, 'queue_stopped')
                self.publish(platoon)
            return
        if platoon.state != 'idle':
            return self.error(link, 'queue', 'busy')
        if self.tier_of(link.vehicle) <= 0:
            return self.error(link, 'queue', 'vehicle')
        present = [link_id for link_id in platoon.humans() if link_id in self.links]
        waiting = [self.links[link_id].name for link_id in present
                   if link_id not in platoon.ready and (link_id != link.id or len(present) > 1)]
        if waiting:
            link.send({'type': 'notice', 'code': 'not_ready', 'names': waiting})
            return self.error(link, 'queue', 'not_ready')
        spread = [self.links[link_id].name for link_id in platoon.humans()
                  if link_id in self.links
                  and abs(self.tier_of(self.links[link_id].vehicle) - self.tier_of(link.vehicle)) > TIER_SPREAD]
        if spread:
            link.send({'type': 'notice', 'code': 'tier_spread', 'names': spread, 'spread': TIER_SPREAD})
            return self.error(link, 'queue', 'tier_spread')
        platoon.lobby = self.lobby_of(message.get('lobby'))
        platoon.state = 'queue'
        platoon.queued_at = time.time()
        platoon.started_at = 0.0
        platoon.last_try = 0.0
        platoon.join_sent.clear()
        platoon.noticed.clear()
        self.publish(platoon)
        log('platoon %d queued by %s, last LAN room: %s' % (platoon.id, link.name, self.lobby_text(platoon.lobby)))

    def lobby_of(self, value):
        if not isinstance(value, dict):
            return {}
        module = self.module
        lobby = {}
        name = value.get('map')
        if isinstance(name, str) and 0 < len(name) <= MAP_LIMIT and name.isprintable():
            lobby['map'] = name
        seconds = value.get('round_seconds')
        if type(seconds) is int and ROUND_LIMITS[0] <= seconds <= ROUND_LIMITS[1]:
            lobby['round_seconds'] = seconds
        sizes = value.get('team_sizes')
        if isinstance(sizes, dict):
            kept = {}
            for team in (1, 2):
                size = sizes.get(str(team))
                if type(size) is int and SIZE_LIMITS[0] <= size <= SIZE_LIMITS[1]:
                    kept[team] = size
            if kept:
                lobby['team_sizes'] = kept
        skill = value.get('bot_skill_mode')
        if isinstance(skill, str) and module.bot_gunnery.normalize_skill_mode(skill) == skill:
            lobby['bot_skill_mode'] = skill
        tier = value.get('bot_tier_mode')
        if isinstance(tier, str) and module.lineup_rules.normalize_bot_tier_mode(tier) == tier:
            lobby['bot_tier_mode'] = tier
        classes = value.get('team_classes')
        if isinstance(classes, dict):
            try:
                lobby['team_classes'] = module.bot_tactics.team_class_choices(classes)
            except Exception:
                pass
        return lobby

    def lobby_text(self, lobby):
        if not lobby:
            return 'none sent, the room keeps its settings'
        sizes = lobby.get('team_sizes') or {}
        classes = lobby.get('team_classes') or {}
        parts = ['map=%s' % lobby.get('map', '-'), 'seconds=%s' % lobby.get('round_seconds', '-'),
                 'sizes=%s:%s' % (sizes.get(1, '-'), sizes.get(2, '-')),
                 'skill=%s' % lobby.get('bot_skill_mode', '-'), 'tier=%s' % lobby.get('bot_tier_mode', '-')]
        for side in ('1', '2'):
            row = classes.get(side)
            if row is not None:
                parts.append('classes%s=%s' % (side, 'random' if row['random'] else '+'.join(row['order'])))
        return ' '.join(parts)

    def set_classes(self, classes):
        state = self.state
        if classes == state.team_classes:
            return False
        state.team_classes = copy.deepcopy(classes)
        for team in (1, 2):
            state._trim_team_classes(team)
        return True

    def apply_lobby(self, lobby, need, host_id):
        state = self.state
        if state.lineup_locked:
            return
        changed = False
        skill = lobby.get('bot_skill_mode')
        if skill and skill != state.bot_skill_mode:
            state.bot_skill_mode = skill
            changed = True
        tier = lobby.get('bot_tier_mode')
        if tier and tier != state.bot_tier_mode:
            state.bot_tier_mode = tier
            changed = True
        sizes = lobby.get('team_sizes') or {}
        for team in (1, 2):
            size = min(SIZE_LIMITS[1], max(sizes.get(team, state.team_sizes[team]), need))
            if size != state.team_sizes[team]:
                done, error = state.set_team_size(host_id, team, size)
                if not done:
                    log('platoon team %d size %d refused: %s' % (team, size, error))
        classes = lobby.get('team_classes')
        if classes and self.set_classes(classes):
            changed = True
        if changed:
            state.state_revision += 1

    def launch(self, leader, lobby):
        state = self.state
        random_map = getattr(self.module, 'DEFAULT_MAP', None)
        chosen = lobby.get('map') or random_map
        seconds = lobby.get('round_seconds')
        relaxed = False
        start, error = state.request_start(leader.player_id, chosen, seconds, 'regular', False)
        if start is None and error == 'invalid_round_length' and seconds is not None:
            seconds = None
            start, error = state.request_start(leader.player_id, chosen, seconds, 'regular', False)
        if start is None and error == 'invalid_map' and chosen != random_map:
            chosen = random_map
            start, error = state.request_start(leader.player_id, chosen, seconds, 'regular', False)
        if start is None and error == 'invalid_map':
            start, error = state.request_start(leader.player_id, None, seconds, 'regular', False)
        if (start is None and error == 'bot_class_pool_empty'
                and not all(row['random'] for row in state.team_classes.values())):
            saved = copy.deepcopy(state.team_classes)
            for row in state.team_classes.values():
                row['random'] = True
            start, error = state.request_start(leader.player_id, chosen, seconds, 'regular', False)
            if start is None:
                state.team_classes = saved
            else:
                relaxed = True
                if self.saved_classes is None:
                    self.saved_classes = saved
        return start, error, relaxed

    def on_room_lobby(self, link, message):
        state = self.state
        player = self.room_player(link)
        if (state is None or player is None or state.phase != 'waiting' or state.lineup_locked
                or player.player_id != state.host_player_id):
            return link.send({'type': 'room_lobby', 'applied': []})
        lobby = self.lobby_of(message.get('lobby'))
        applied = []
        tier = lobby.get('bot_tier_mode')
        if tier and state.set_bot_tier_mode(player.player_id, tier)[0]:
            applied.append('bot_tier_mode')
        classes = lobby.get('team_classes')
        if classes:
            if self.set_classes(classes):
                state.state_revision += 1
            applied.append('team_classes')
        link.send({'type': 'room_lobby', 'applied': applied})

    def complete(self, platoon):
        players = []
        for link_id in platoon.humans():
            link = self.links.get(link_id)
            player = self.room_player(link) if link is not None else None
            if player is None:
                return None
            players.append(player)
        return players

    def old_room_tank(self, link, player):
        return bool(link.vehicle) and getattr(player, 'vehicle', link.vehicle) != link.vehicle

    def old_room_tanks(self, platoon):
        names = []
        for link_id in platoon.humans():
            link = self.links.get(link_id)
            player = self.room_player(link) if link is not None else None
            if player is not None and self.old_room_tank(link, player):
                names.append(link.name)
        return names

    def restore(self):
        state = self.state
        if self.saved_lineup is not None:
            state.bot_lineup = self.saved_lineup
            self.saved_lineup = None
            state.state_revision += 1
        if self.saved_classes is not None:
            state.team_classes = self.saved_classes
            self.saved_classes = None
            state.state_revision += 1
        state.friends_platoons_names = {}

    def tick(self):
        state = self.state
        if state is None:
            return
        launch = None
        with state.lock:
            now = time.time()
            for link in list(self.links.values()):
                if not link.alive or now - link.last_seen > IDLE_SECONDS:
                    self.drop(link)
            if state.phase == 'waiting':
                self.kept_round = None
                launch = self.tick_waiting(now)
            else:
                for platoon in self.platoons.values():
                    if platoon.state == 'queue':
                        platoon.queued_at = now
                        self.notice(platoon, 'battle_running', once=True)
                self.tick_battle()
            self.flush()
        if launch is not None:
            state.broadcast_loading_transition(launch)

    def tick_waiting(self, now):
        state = self.state
        if self.saved_lineup is not None or self.saved_classes is not None:
            self.restore()
        ended = [platoon for platoon in self.platoons.values() if platoon.state == 'battle']
        for platoon in ended:
            platoon.state = 'idle'
            platoon.ready.clear()
            platoon.noticed.clear()
            self.publish(platoon)
        queued = sorted((platoon for platoon in self.platoons.values() if platoon.state == 'queue'),
                        key=lambda item: item.queued_at)
        if ended:
            self.groups = []
            self.presence_dirty = True
        ready = []
        pending = False
        for platoon in queued:
            for link_id in platoon.humans():
                link = self.links.get(link_id)
                if link is None:
                    continue
                player = self.room_player(link)
                if player is not None and not self.old_room_tank(link, player):
                    continue
                if player is not None and 'tank:%d' % link_id not in platoon.noticed:
                    platoon.noticed.add('tank:%d' % link_id)
                    log('platoon %d start held: %s has %s in the LAN room and %s in the garage' % (
                        platoon.id, link.name, player.vehicle, link.vehicle))
                if now - platoon.join_sent.get(link_id, 0.0) >= JOIN_REPEAT_SECONDS:
                    platoon.join_sent[link_id] = now
                    link.send({'type': 'join_room', 'platoon': platoon.id})
            if self.complete(platoon) is None or self.old_room_tanks(platoon):
                if now - platoon.queued_at > QUEUE_SECONDS:
                    self.dequeue(platoon, 'join_timeout')
                    self.publish(platoon)
                else:
                    pending = True
                continue
            if not platoon.started_at:
                platoon.started_at = now
            ready.append(platoon)
        if not ready or pending:
            return None
        inside = set()
        for platoon in ready:
            inside.update(player.player_id for player in self.complete(platoon))
        outsiders = [player for player in state.players.values()
                     if player.connected and player.player_id not in inside]
        if outsiders:
            host = state.players.get(state.host_player_id)
            for platoon in ready:
                self.notice(platoon, 'waiting_host', once=True, name=getattr(host, 'name', ''))
                if now - platoon.started_at > WAIT_SECONDS:
                    self.dequeue(platoon, 'start_timeout')
                    self.publish(platoon)
            return None
        lead = ready[0]
        if now - lead.last_try < START_REPEAT_SECONDS:
            return None
        lead.last_try = now
        leader = self.room_player(self.links[lead.commander])
        old_host = state.host_player_id
        state.host_player_id = leader.player_id
        lobby = lead.lobby or {}
        try:
            self.apply_lobby(lobby, max(len(platoon.members) for platoon in ready), leader.player_id)
        except Exception as error:
            log('platoon LAN room settings not applied: %r' % (error,))
        start, error, relaxed = self.launch(leader, lobby)
        if start is None:
            state.host_player_id = old_host if old_host in state.players else leader.player_id
            for platoon in ready:
                self.notice(platoon, 'start_denied', once=True, reason=error)
                if now - platoon.started_at > QUEUE_SECONDS:
                    self.dequeue(platoon, 'start_timeout')
                    self.publish(platoon)
            log('platoon start refused: %s' % error)
            return None
        if relaxed:
            for platoon in ready:
                self.notice(platoon, 'classes_random')
        log('platoon battle round=%s map=%s platoons=%d sizes=%s:%s skill=%s tier=%s seconds=%s%s' % (
            start.get('round_id'), start.get('map'), len(ready), state.team_sizes[1], state.team_sizes[2],
            state.bot_skill_mode, state.bot_tier_mode, int(state.battle_duration_seconds),
            ' classes=random (saved choice could not be filled)' if relaxed else ''))
        return start

    def before_start(self, state):
        if state is not self.state or state.phase != 'waiting':
            return None
        entries = []
        for platoon in sorted(self.platoons.values(), key=lambda item: item.queued_at):
            if platoon.state != 'queue':
                continue
            players = self.complete(platoon)
            if players:
                entries.append((platoon, players))
        if not entries:
            return None
        token = {'lineup': list(state.bot_lineup), 'groups': [], 'saved': self.saved_lineup is None}
        host_catalog = state.vehicle_catalogs.get(state.host_player_id) or ()
        allowed = set(self.module._bot_lineup_allowed_names(host_catalog)) - set(state.bot_excluded_vehicles)
        if host_catalog:
            self.allowed = set(allowed)
        rows = dict(((row['team'], row['slot']), dict(row)) for row in state.bot_lineup)
        names = {}
        load = {1: 0, 2: 0}
        for platoon, players in entries:
            commander = self.room_player(self.links[platoon.commander])
            asked = state._requested_team_for_player(commander)
            team = asked if asked in (1, 2) and load[asked] == 0 else min((1, 2), key=lambda side: (load[side], side))
            load[team] += 1
            platoon.team = team
            for player in players:
                state.select_team(player.player_id, team)
            group = {'platoon': platoon.id, 'team': team,
                     'players': [player.name for player in players],
                     'player_ids': [player.player_id for player in players],
                     'bots': [], 'slots': [], 'commander_id': commander.player_id}
            bots = platoon.bots()
            if bots and state.lineup_locked:
                self.notice(platoon, 'custom_lineup', once=True)
                bots = []
            humans = set(player.slot for player in state.players.values()
                         if player.connected and player.team == team)
            free = [slot for slot in reversed(list(state._team_slots(team)))
                    if slot not in humans and (team, slot) not in names]
            taken = set()
            for row in bots:
                vehicle = row['vehicle']
                if vehicle not in allowed:
                    again = self.pick_bots(commander.vehicle, 1, taken, allowed)
                    vehicle = again[0] if again and again[0] in allowed else None
                if vehicle is None or not free:
                    self.notice(platoon, 'bot_dropped', name=row['name'])
                    continue
                slot = free.pop(0)
                taken.add(vehicle)
                rows[(team, slot)] = dict(rows.get((team, slot)) or {'team': team, 'slot': slot}, vehicle=vehicle)
                names[(team, slot)] = row['name']
                group['bots'].append(row['name'])
                group['slots'].append(slot)
            token['groups'].append(group)
        if names:
            if self.saved_lineup is None:
                self.saved_lineup = token['lineup']
            state.bot_lineup = sorted(rows.values(), key=lambda item: (item['team'], item['slot']))
        state.friends_platoons_names = names
        token['entries'] = entries
        return token

    def after_start(self, state, token, result):
        if token is None:
            return
        start = result[0] if isinstance(result, tuple) else None
        if start is None:
            state.bot_lineup = token['lineup']
            if token['saved']:
                self.saved_lineup = None
            state.friends_platoons_names = {}
            return
        roster = dict(((row['team'], row['slot']), row) for row in state.bot_roster)
        groups = []
        for group in token['groups']:
            ids = [roster[(group['team'], slot)]['id'] for slot in group['slots'] if (group['team'], slot) in roster]
            groups.append({'platoon': group['platoon'], 'team': group['team'], 'players': group['players'],
                           'player_ids': group['player_ids'], 'bots': group['bots'], 'bot_ids': ids,
                           'commander_id': group['commander_id']})
        self.groups = groups
        self.groups_round = start.get('round_id')
        message = {'type': 'battle_platoons', 'round_id': self.groups_round, 'groups': groups}
        for link in list(self.links.values()):
            link.send(message)
        for platoon, players in token['entries']:
            platoon.state = 'battle'
            platoon.ready.clear()
            platoon.join_sent.clear()
            self.publish(platoon)
        self.flush()

    def rename(self, state, roster):
        names = getattr(state, 'friends_platoons_names', None)
        if not names:
            return roster
        spares = [row['name'] for row in roster if (row['team'], row['slot']) in names]
        for row in roster:
            key = (row['team'], row['slot'])
            if key in names:
                row['name'] = names[key]
        taken = set(name.lower() for name in names.values())
        for row in roster:
            if (row['team'], row['slot']) not in names and row['name'].lower() in taken and spares:
                row['name'] = spares.pop()
        return roster


def patch(module):
    global SERVICE
    handler = module.ClientHandler
    battle = module.BattleState
    running = getattr(handler.handle, 'friends_platoons', None)
    if running:
        if isinstance(running, Service) or type(running).__name__ == 'Service':
            SERVICE = running
        return True
    service = Service(module)
    SERVICE = service
    stock_handle = handler.handle
    stock_start = battle.request_start
    stock_roster = battle._new_bot_roster
    stock_abandoned = battle._finish_abandoned_battle

    def handle(self):
        hello = peek_hello(self.request)
        if hello is None:
            return stock_handle(self)
        try:
            service.serve(self, hello)
        except Exception as error:
            log('control connection failed: %r' % (error,))

    def request_start(self, *args, **kwargs):
        with self.lock:
            token = None
            try:
                token = service.before_start(self)
            except Exception as error:
                log('platoon line-up failed: %r' % (error,))
            result = stock_start(self, *args, **kwargs)
            try:
                service.after_start(self, token, result)
            except Exception as error:
                log('platoon start report failed: %r' % (error,))
            return result

    def _new_bot_roster(self, *args, **kwargs):
        roster = stock_roster(self, *args, **kwargs)
        try:
            return service.rename(self, roster)
        except Exception as error:
            log('platoon bot names failed: %r' % (error,))
            return roster

    def _finish_abandoned_battle(self, *args, **kwargs):
        try:
            kept = service.keeps_battle(self)
            if kept:
                service.keep_round(self, kept)
                return False
        except Exception as error:
            log('platoon battle check failed: %r' % (error,))
        return stock_abandoned(self, *args, **kwargs)

    handle.friends_platoons = service
    service.stock_abandoned = stock_abandoned
    handler.handle = handle
    battle.request_start = request_start
    battle._new_bot_roster = _new_bot_roster
    battle._finish_abandoned_battle = _finish_abandoned_battle
    for name in ROOM_SETTERS:
        stock = getattr(battle, name, None)
        if stock is None:
            log('room setting %s not found, the platoon commander cannot change it' % name)
            continue

        def make(stock, name):
            def setter(self, player_id, *args, **kwargs):
                with self.lock:
                    editor = False
                    try:
                        editor = service.room_editor(self, player_id)
                    except Exception as error:
                        log('room editor check failed: %r' % (error,))
                    if not editor:
                        return stock(self, player_id, *args, **kwargs)
                    host = self.host_player_id
                    self.host_player_id = player_id
                    try:
                        result = stock(self, player_id, *args, **kwargs)
                    finally:
                        self.host_player_id = host
                    log('room setting %s%r by the platoon commander: %r' % (name, args, result))
                    return result

            return setter

        setattr(battle, name, make(stock, name))
    log('service ready: friends list and platoons on the LAN port (tier spread %d)' % TIER_SPREAD)
    return True


def wait_for_server():
    for _ in range(600):
        module = server_module()
        if module is not None:
            try:
                patch(module)
            except Exception as error:
                log('service not installed: %r' % (error,))
            return
        time.sleep(0.2)
    log('service not installed: the LAN server classes never appeared')


def install():
    module = server_module()
    if module is not None:
        return patch(module)
    if not WAITER:
        thread = threading.Thread(target=wait_for_server, name='friends-platoons-install', daemon=True)
        WAITER.append(thread)
        thread.start()
    return False
