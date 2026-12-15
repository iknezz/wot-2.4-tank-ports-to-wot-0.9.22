import math
import sys
import threading
import time

TAG = '[Friends and Platoons] '
PLATOONS = 'ported_ext_friends_platoons'
PLANNER = 'server_bot_ai'
SERVER_NAMES = ('lan_battle_server', '__main__')
MARK = 'platoon_orders'
GROUND = 'ATTENTIONTOCELL'
FOLLOW = 'FOLLOWME'
HELP = ('HELPME', 'HELPMEEX')
FOCUSED = ('HELPME', 'HELPMEEX', 'FOLLOWME')
ENEMY = 'ATTACKENEMY'
ARTILLERY = 'SPG'
GROUND_BOTS = 3
GROUND_SECONDS = 120.0
GROUND_HALF = 20.0
GROUND_ARRIVED = 30.0
HELP_SECONDS = 120.0
FOCUS_SECONDS = 20.0
FOLLOW_SECONDS = 3600.0
LIMIT = 5000.0
ORDERS = None
WAITER = []


def log(text):
    try:
        sys.stdout.write(TAG + text + '\n')
        sys.stdout.flush()
    except Exception:
        pass


def server_module():
    for name in SERVER_NAMES:
        module = sys.modules.get(name)
        if module is not None and hasattr(module, 'ClientHandler') and hasattr(module, 'BattleState'):
            return module
    return None


def service():
    carried = carried_service()
    if carried is not None:
        return carried
    module = sys.modules.get(PLATOONS)
    return getattr(module, 'SERVICE', None) if module is not None else None


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    if not math.isfinite(value) or abs(value) > LIMIT:
        return None
    return value


def contact_kind(kind):
    return 'human' if kind == 'player' else kind


class Orders(object):

    def __init__(self, module):
        self.module = module
        self.round = None
        self.ground = {}
        self.helpers = {}
        self.focus = {}
        self.serial = 0

    def hz(self):
        return float(getattr(self.module, 'TICK_HZ', 30.0))

    def sync(self, state):
        key = (id(state), state.round_id)
        if self.round != key:
            self.round = key
            self.ground = {}
            self.helpers = {}
            self.focus = {}

    def commander(self, state, ident):
        player = state.players.get(ident)
        if player is None or not player.connected or not player.alive:
            return None
        if not getattr(player, 'participating', True):
            return None
        return player

    def bot_alive(self, state, ident):
        return bool((state.bot_states.get(ident) or {}).get('alive'))

    def target_alive(self, state, kind, ident):
        if kind == 'player':
            player = state.players.get(ident)
            return bool(player is not None and player.alive)
        return self.bot_alive(state, ident)

    def note_damage(self, state, attacker, target):
        if attacker is None or target is None or attacker == target:
            return
        self.sync(state)
        try:
            if state._vehicle_team(*attacker) == state._vehicle_team(*target):
                return
        except Exception:
            return
        if attacker[0] == 'player':
            self.focus.setdefault(attacker[1], {})['shot'] = (target[0], int(target[1]), state.tick)
        if target[0] == 'player':
            self.focus.setdefault(target[1], {})['hit'] = (attacker[0], int(attacker[1]), state.tick)

    def focus_of(self, state, ident):
        rows = self.focus.get(ident)
        if not rows:
            return None
        oldest = state.tick - FOCUS_SECONDS * self.hz()
        live = [row for row in rows.values() if row[2] >= oldest and self.target_alive(state, row[0], row[1])]
        if not live:
            return None
        kind, target, tick = max(live, key=lambda row: row[2])
        return {'target_kind': contact_kind(kind), 'target_id': target}

    def order(self, state, name, command, player, bots, issued, expires):
        return {'command_id': 'fp:%s:%d:%d' % (name, state.round_id, player.player_id),
                'command_seq': 0,
                'round_id': int(state.round_id),
                'command': command,
                'team': int(player.team),
                'issuer_id': int(player.player_id),
                'issued_tick': int(issued),
                'expires_tick': int(expires),
                'recipient_bot_ids': list(bots)}

    def platoon_orders(self, state):
        found = service()
        if found is None or found.groups_round != state.round_id:
            return []
        result = []
        for group in found.groups:
            bots = [ident for ident in group.get('bot_ids') or () if self.bot_alive(state, ident)]
            if not bots:
                continue
            leaders = [group.get('commander_id')] + list(group.get('player_ids') or ())
            player = next((row for row in (self.commander(state, ident) for ident in leaders) if row is not None), None)
            if player is None:
                continue
            result.append(self.order(state, 'follow%d' % int(group.get('platoon') or 0), FOLLOW, player, bots,
                                     1, state.tick + FOLLOW_SECONDS * self.hz()))
        return result

    def learn_helpers(self, state, stock):
        for row in stock:
            if row.get('command') not in HELP:
                continue
            until = int(row.get('issued_tick') or state.tick) + int(HELP_SECONDS * self.hz())
            for ident in row.get('recipient_bot_ids') or ():
                self.helpers[int(ident)] = {'issuer': int(row.get('issuer_id') or 0), 'until': until}

    def helper_orders(self, state):
        by_issuer = {}
        for ident, row in list(self.helpers.items()):
            player = self.commander(state, row['issuer'])
            if state.tick >= row['until'] or player is None or not self.bot_alive(state, ident):
                self.helpers.pop(ident, None)
                continue
            by_issuer.setdefault(row['issuer'], []).append(ident)
        result = []
        for issuer, bots in sorted(by_issuer.items()):
            player = self.commander(state, issuer)
            until = max(self.helpers[ident]['until'] for ident in bots)
            result.append(self.order(state, 'help', FOLLOW, player, sorted(bots), 2, until))
        return result

    def ground_orders(self, state):
        result = []
        for issuer, row in list(self.ground.items()):
            player = self.commander(state, issuer)
            bots = [ident for ident in row['recipient_bot_ids'] if self.bot_alive(state, ident)]
            if player is None or not bots or state.tick >= row['expires_tick']:
                self.ground.pop(issuer, None)
                continue
            row['recipient_bot_ids'] = bots
            result.append(dict(row))
        return result

    def active(self, state, stock):
        self.sync(state)
        self.learn_helpers(state, stock)
        newest = {}
        for row in stock:
            if row.get('command') in ('POSITIVE', 'NEGATIVE'):
                continue
            issuer = int(row.get('issuer_id') or 0)
            newest[issuer] = max(newest.get(issuer, 0), int(row.get('issued_tick') or 0))
        for issuer, row in list(self.ground.items()):
            if newest.get(issuer, 0) > row['issued_tick']:
                self.ground.pop(issuer, None)
        added = self.platoon_orders(state) + self.helper_orders(state) + self.ground_orders(state)
        for row in list(stock) + added:
            if row.get('command') in FOCUSED or 'ported_point' in row:
                focus = self.focus_of(state, int(row.get('issuer_id') or 0))
                if focus is not None:
                    row['ported_focus'] = focus
        return added

    def cell(self, state, x, z):
        try:
            bounds = tuple(float(value) for value in state._bot_defense_context()['arena_bounds'])
        except Exception:
            return 0
        if len(bounds) != 4 or bounds[0] >= bounds[2] or bounds[1] >= bounds[3]:
            return 0
        column = min(9, max(0, int((x - bounds[0]) / (bounds[2] - bounds[0]) * 10.0)))
        row = min(9, max(0, int((bounds[3] - z) / (bounds[3] - bounds[1]) * 10.0)))
        return column * 10 + row

    def pick(self, state, player):
        rows = []
        for bot in state._team_command_bots_locked(player.team):
            if bot.get('class_tag') == ARTILLERY:
                continue
            try:
                if not state._team_command_bot_can_respond(bot, None, GROUND):
                    continue
                distance = math.hypot(float(bot['x']) - player.x, float(bot['z']) - player.z)
            except Exception:
                continue
            rows.append((distance, bot['id']))
        rows.sort()
        return [ident for distance, ident in rows[:GROUND_BOTS]]

    def send_ground(self, found, link, message):
        state = found.state
        self.sync(state)
        player = found.room_player(link)
        if player is None or state.phase == 'waiting' or not player.alive:
            return found.error(link, 'ground_order', 'not_in_battle')
        x = number(message.get('x'))
        z = number(message.get('z'))
        if x is None or z is None:
            return found.error(link, 'ground_order', 'bad_request')
        bots = self.pick(state, player)
        if not bots:
            return found.error(link, 'ground_order', 'no_tanks')
        index = self.cell(state, x, z)
        row = self.order(state, 'ground', GROUND, player, bots, state.tick,
                         state.tick + GROUND_SECONDS * self.hz())
        self.serial += 1
        row['command_id'] = '%s:%d' % (row['command_id'], self.serial)
        row['cell_index'] = index
        row['ported_point'] = {'x': round(x, 3), 'z': round(z, 3)}
        self.ground[player.player_id] = row
        for ident in bots:
            self.helpers.pop(ident, None)
        state._next_bot_planner_tick = min(state._next_bot_planner_tick, state.tick)
        names = dict((item['id'], item['name']) for item in state.bot_roster)
        link.send({'type': 'ground_order', 'names': [names.get(ident, '') for ident in bots], 'bot_ids': bots,
                   'cell': index, 'x': row['ported_point']['x'], 'z': row['ported_point']['z']})
        log('%s sent %d tanks to %.0f, %.0f' % (link.name, len(bots), x, z))


def apply_point(order, bot, team_order):
    point = team_order.get('ported_point') if isinstance(team_order, dict) else None
    if not isinstance(point, dict) or order.get('team_command') != GROUND:
        return order
    state = bot.get('state') if isinstance(bot.get('state'), dict) else {}
    try:
        height = float(state.get('y') or 0.0)
    except (TypeError, ValueError):
        height = 0.0
    target = {'x': float(point['x']), 'y': round(height, 3), 'z': float(point['z'])}
    order['combat_mode'] = 'team_attention_cell'
    order['move_position'] = target
    order['move_area_bounds'] = [round(target['x'] - GROUND_HALF, 3), round(target['z'] - GROUND_HALF, 3),
                                 round(target['x'] + GROUND_HALF, 3), round(target['z'] + GROUND_HALF, 3)]
    order['face_position'] = dict(target)
    order['throttle_override'] = None
    return order


def patch_planner(planner):
    if getattr(planner, MARK, False):
        return True
    stock_build = planner.build_orders
    stock_assign = planner._assign_targets
    stock_apply = planner.__dict__['_apply_team_order']
    stock_focus = planner.__dict__['_team_order_focus']
    apply_function = stock_apply.__func__ if isinstance(stock_apply, staticmethod) else stock_apply
    focus_function = stock_focus.__func__ if isinstance(stock_focus, staticmethod) else stock_focus

    def build_orders(self, manifest, bot_states, players, now, defense=None, team_orders=None, *args, **kwargs):
        wanted = {}
        try:
            for row in team_orders or ():
                focus = row.get('ported_focus') if isinstance(row, dict) else None
                if focus:
                    for ident in row.get('recipient_bot_ids') or ():
                        wanted[int(ident)] = focus
        except Exception as error:
            log('target sharing skipped: %r' % (error,))
            wanted = {}
        self._ported_focus = wanted
        return stock_build(self, manifest, bot_states, players, now, defense, team_orders, *args, **kwargs)

    def _assign_targets(self, bots, contacts, now):
        assigned = stock_assign(self, bots, contacts, now)
        wanted = getattr(self, '_ported_focus', None)
        if not wanted or not isinstance(assigned, dict):
            return assigned
        try:
            for bot in bots:
                focus = wanted.get(bot['id'])
                if focus is None:
                    continue
                request = {'command': ENEMY, 'target_kind': focus['target_kind'], 'target_id': focus['target_id']}
                contact = focus_function(request, bot, self._contacts_for_bot(bot, contacts, now))
                if contact is not None:
                    assigned[bot['id']] = contact
        except Exception as error:
            log('target sharing failed: %r' % (error,))
        return assigned

    def _apply_team_order(order, bot, team_order, *args, **kwargs):
        result = apply_function(order, bot, team_order, *args, **kwargs)
        try:
            apply_point(order, bot, team_order)
        except Exception as error:
            log('ground order not applied: %r' % (error,))
        return result

    planner.build_orders = build_orders
    planner._assign_targets = _assign_targets
    planner._apply_team_order = staticmethod(_apply_team_order)
    setattr(planner, MARK, True)
    return True


def patch(module):
    global ORDERS
    battle = module.BattleState
    running = getattr(battle, MARK, None)
    if running is not None:
        ORDERS = running
        return True
    planner = getattr(sys.modules.get(PLANNER), 'BotPlanner', None) or getattr(module, 'BotPlanner', None)
    if planner is None:
        log('bot orders not installed: the planner was not found')
        return False
    orders = Orders(module)
    ORDERS = orders
    patch_planner(planner)
    stock_active = battle._active_team_commands_locked
    stock_damage = battle._record_damage

    def _active_team_commands_locked(self):
        active = stock_active(self)
        try:
            return list(active) + orders.active(self, active)
        except Exception as error:
            log('platoon orders skipped: %r' % (error,))
            return active

    def _record_damage(self, attacker, target, *args, **kwargs):
        try:
            orders.note_damage(self, attacker, target)
        except Exception as error:
            log('damage note failed: %r' % (error,))
        return stock_damage(self, attacker, target, *args, **kwargs)

    battle._active_team_commands_locked = _active_team_commands_locked
    battle._record_damage = _record_damage
    setattr(battle, MARK, orders)
    log('bot orders ready: ground order, platoon bots follow, helpers share the target')
    return True


def on_ground_order(self, link, message):
    orders = ORDERS
    if orders is None:
        return self.error(link, 'ground_order', 'failed')
    return orders.send_ground(self, link, message)


def carried_service():
    server = server_module()
    handler = getattr(server, 'ClientHandler', None) if server is not None else None
    return getattr(getattr(handler, 'handle', None), 'friends_platoons', None)


def patch_service():
    module = sys.modules.get(PLATOONS)
    kinds = []
    kind = getattr(module, 'Service', None) if module is not None else None
    if kind is not None:
        kinds.append(kind)
    found = getattr(module, 'SERVICE', None) if module is not None else None
    if found is not None:
        kinds.append(type(found))
    carried = carried_service()
    if carried is not None:
        kinds.append(type(carried))
    for kind in kinds:
        if getattr(kind, 'on_ground_order', None) is None:
            kind.on_ground_order = on_ground_order
    return carried is not None


def wait_for_server():
    done = False
    for _ in range(600):
        module = server_module()
        if module is not None and not done:
            try:
                done = bool(patch(module))
            except Exception as error:
                log('bot orders not installed: %r' % (error,))
                return
        if done and patch_service():
            return
        time.sleep(0.2)
    log('bot orders not installed: the LAN server or the platoon service never appeared')


def install():
    module = server_module()
    if module is not None and patch(module) and patch_service():
        return True
    if not WAITER:
        thread = threading.Thread(target=wait_for_server, name='platoon-orders-install', daemon=True)
        WAITER.append(thread)
        thread.start()
    return False
