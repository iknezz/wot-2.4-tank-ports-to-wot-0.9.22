import collections
import json
import socket
import sys
import threading
import time
import weakref

TAG = '[Friends and Platoons] '
MARK = '_friends_platoons_hook'
ROLE = 'friends_platoons'
VERSION = 1
POLL_SECONDS = 0.25
CONNECT_SECONDS = 3.0
RETRY_SECONDS = 5.0
UNSUPPORTED_RETRY_SECONDS = 60.0
PING_SECONDS = 20.0
CREATE_SECONDS = 6.0
RESULTS_DELAY = 3.0
FRIEND_BASE = 7100000
BOT_BASE = 7900000
UNIT_BASE = 7300000
PREBATTLE_BASE = 7500
PLATOON_SIZE = 3
BOOTSTRAP = 'gui.mods.offline_lan_0922.bootstrap'
RUNTIME = 'gui.mods.offline_lan_0922.battle_runtime'
WORKER_MODE = 'simulation_worker'
INVITATIONS = 'gui.battle_control.arena_info.invitations'
AVATAR = 'PlayerAvatar'
STATUS_RECEIVED = 4
STATUS_SENT = 16
STATUS_ALL = 4 | 8 | 16 | 32
CHAT_COMMANDS = 'gui.battle_control.controllers.chat_cmd_ctrl'
GROUND_COMMAND = 'ATTACKENEMY'
CELL_ROWS = 'ABCDEFGHJK'
CELL_COLUMNS = '1234567890'
TITLE = 'Platoon'
CHAT_HISTORY = 20
CHAT_ASK_SECONDS = 5.0
CHAT_ACK_SECONDS = 5.0
CHAT_FAILED = 1
LOBBY_FILE = 'friends_platoons_lobby.json'
LOBBY_HOLD_SECONDS = 4.0
LOBBY_KEYS = ('bot_tier_mode', 'team_classes')
ROOM_TANK_RETRY_SECONDS = 2.0
GLOBAL_TITLE = 'LAN chat'
GLOBAL_CHAT_TYPE = 3
GLOBAL_CHANNEL_ID = -1001
GLOBAL_FLAG = 'lan_global_chat'
GLOBAL_HISTORY = 50
GLOBAL_ASK_SECONDS = 5.0
GLOBAL_ACK_SECONDS = 5.0
GLOBAL_COOLDOWN = 0.5
GLOBAL_REASONS = {'too_fast': 'too fast, wait a moment', 'empty': 'the message is empty'}
TEXTS = {
    'no_service': 'Platoons need the Friends and Platoons part on the LAN server. On the PC that hosts the server, '
                  'run install_friends_platoons.ps1 again (it has to be run after every launcher update).',
    'offline': 'The LAN server is not reachable yet, so the platoon could not be opened. The usual LAN room opens instead.',
    'joined': '%(name)s joined the platoon.',
    'declined': '%(name)s declined the platoon invitation.',
    'kicked': '%(name)s removed you from the platoon.',
    'not_ready': 'Not everyone is ready: %(names)s.',
    'press_ready': 'Press Ready in the platoon window first, then Battle!',
    'tier_spread': 'Platoon tanks must be within %(spread)s tier(s) of the commander: %(names)s.',
    'queue_stopped': 'The platoon left the battle queue.',
    'member_left': 'A platoon member left, the battle start was cancelled.',
    'join_timeout': 'A platoon member could not connect to the LAN room, the battle start was cancelled.',
    'start_timeout': 'The battle did not start in time, the battle start was cancelled.',
    'battle_running': 'A battle is running on the LAN server. The platoon enters the next one.',
    'waiting_host': 'The platoon is in the LAN room. %(name)s runs the room and starts the battle.',
    'start_denied': 'The LAN server is not ready to start yet (%(reason)s). Trying again.',
    'custom_lineup': 'The room uses a fixed line-up from the launcher, so platoon bots stay out of this battle.',
    'bot_dropped': 'No tank was free for the platoon bot %(name)s in this battle.',
    'invited': 'Invitation sent to %(names)s.',
    'queued': 'The platoon is entering the battle.',
    'error': 'The platoon request was refused (%(code)s).',
    'invite_title': 'Platoon invitation',
    'invite_text': '%(name)s invites you to a platoon.',
    'accept': 'Accept',
    'decline': 'Decline',
    'search_title': 'Platoon',
    'search_text': 'Fill the free seats with bot players picked for your tank, or invite players from the LAN server?',
    'search': 'Search players',
    'invite': 'Invite LAN players',
    'battle_invite': '%(name)s invites you to a platoon. Hold Ctrl and click the button beside that name in the '
                     'team list to accept.',
    'battle_unknown': 'That tank is not known to the LAN server, no invitation was sent.',
    'error_commander_only': 'Only the platoon commander can invite.',
    'error_full': 'The platoon is full.',
    'error_other_team': 'Only tanks of your own team can be invited.',
    'error_no_pack': 'That player does not have Friends and Platoons installed.',
    'error_in_platoon': 'That tank is already in a platoon.',
    'error_not_in_battle': 'The LAN server does not see you in a battle.',
    'error_busy': 'The platoon cannot take anybody right now.',
    'error_invite_gone': 'That invitation is no longer open.',
    'error_no_tanks': 'No tank nearby can take that order.',
    'ground_order': 'Moving to %(cell)s: %(names)s.',
    'mates_fighting': 'Your platoon mates are still in the battle: %(names)s. The Battle button comes back when '
                      'they are back in the platoon.',
    'round_running': 'The last battle is still running on the LAN server. The platoon can start when it is over.',
    'mates_back': 'Your platoon mates are back from the battle.',
    'classes_random': 'The vehicle classes ticked in your last LAN room cannot be filled for this tank, '
                      'so this platoon battle picks the bot classes at random.',
    'customize': 'Customize',
    'room_closed': 'Platoon battles keep these room settings. Press Battle! in the garage to start one.',
    'customize_busy': 'The platoon is entering a battle. The LAN room can be customized again when it is back.',
    'global_refused': 'LAN chat: the message was not sent (%(reason)s).',
    'global_offline': 'LAN chat: the LAN server is not reachable, the message was not sent.',
    'global_lost': 'LAN chat: the LAN server did not confirm the message.',
}
QUIET_ERRORS = ('not_ready', 'tier_spread')
_state = {
    'installed': False, 'channel': None, 'callback': None, 'link_id': 0, 'presence': [], 'friends': set(),
    'platoon': None, 'unit': None, 'unit_id': 0, 'unit_mgr': None, 'slots': {}, 'model': None,
    'pending': None, 'vehicle': None, 'joined_room': False, 'groups': [], 'groups_round': None,
    'told': {}, 'invites': {}, 'last_ping': 0.0, 'tier_spread': 1, 'runtime': None, 'battle_invites': {},
    'header': None, 'fight_disabled': False, 'chat_for': None, 'chat_log': [], 'chat_ready': False,
    'chat_asked': 0.0, 'chat_open': None, 'chat_seq': 0, 'chat_pending': {},
    'lobby_gen': None, 'lobby_hold': 0.0, 'lobby_saved': None, 'room_tank': None, 'room_tank_retry': 0.0,
    'squad_views': [], 'global_for': None, 'global_log': [], 'global_ready': False, 'global_asked': 0.0,
    'global_seq': 0, 'global_pending': {}, 'global_entity': None, 'global_primed': False, 'global_shown': 0,
    'global_sent': 0.0, 'global_classes': None,
}


def log(text):
    try:
        sys.stdout.write(TAG + text + '\n')
    except Exception:
        pass


def _hooked(function):
    return getattr(function, MARK, False)


def _mark(function):
    setattr(function, MARK, True)
    return function


def raw(owner, name):
    value = owner.__dict__.get(name)
    if value is None:
        value = getattr(owner, name)
    return getattr(value, '__func__', value)


def bootstrap():
    return sys.modules.get(BOOTSTRAP)


def is_worker():
    module = bootstrap()
    return getattr(module, '_client_mode', None) == WORKER_MODE


def session():
    module = bootstrap()
    found = getattr(module, '_session', None)
    if found is None or not hasattr(found, '_rejoin_room'):
        return None
    return found


def endpoint():
    found = session()
    config = getattr(found, '_config', None) or getattr(bootstrap(), '_config', None) or {}
    store = getattr(found, '_postbattle_store', None)
    key = getattr(store, 'account_key', '') or ''
    return (str(config.get('host', '127.0.0.1')), int(config.get('port', 28782)),
            config.get('name', 'Player'), str(key))


def later(delay, function, *args):
    import BigWorld

    def run():
        try:
            function(*args)
        except Exception as error:
            log('delayed call failed: %r' % (error,))

    return BigWorld.callback(delay, run)


def tell(key, kind='Information', **fields):
    text = TEXTS.get(key, key)
    try:
        text = text % fields
    except Exception:
        pass
    try:
        if in_battle():
            say(text)
        else:
            from gui import SystemMessages
            SystemMessages.pushMessage(text, type=getattr(SystemMessages.SM_TYPE, kind))
    except Exception:
        log(text)
    return text


def in_battle():
    try:
        import BigWorld
        player = BigWorld.player()
        arena = getattr(player, 'arena', None)
        return arena is not None and hasattr(arena, 'vehicles') and (
            player.__class__.__name__ == AVATAR or hasattr(player, 'playerVehicleID'))
    except Exception:
        return False


def say(text):
    from messenger import MessengerEntry
    MessengerEntry.g_instance.gui.addClientMessage(text, True)


def tell_once(key, seconds, kind='Warning', **fields):
    now = time.time()
    if now - _state['told'].get(key, 0.0) < seconds:
        return
    _state['told'][key] = now
    tell(key, kind, **fields)


class Buttons(object):

    def __init__(self, submit, close):
        self._submit = submit
        self._close = close

    def getLabels(self):
        return [{'id': 'submit', 'label': self._submit, 'focused': True},
                {'id': 'close', 'label': self._close, 'focused': False}]


def ask(title, text, submit, close, answer):
    from gui import DialogsInterface
    from gui.Scaleform.daapi.view.dialogs import SimpleDialogMeta
    DialogsInterface.showDialog(SimpleDialogMeta(title, text, Buttons(submit, close)), answer)


class Channel(object):

    def __init__(self, address):
        self.address = address
        self.inbox = collections.deque()
        self.sock = None
        self.status = 'offline'
        self.stopped = False
        self.lock = threading.Lock()
        self.hello = {}
        self.thread = threading.Thread(target=self.run, name='friends-platoons')
        self.thread.daemon = True

    def start(self, hello):
        self.hello = hello
        self.thread.start()

    def stop(self):
        self.stopped = True
        self.close()

    def close(self):
        sock = self.sock
        self.sock = None
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass

    def send(self, message):
        sock = self.sock
        if sock is None or self.status != 'online':
            return False
        try:
            payload = json.dumps(message, separators=(',', ':')) + '\n'
            with self.lock:
                sock.sendall(payload)
            return True
        except Exception:
            self.close()
            return False

    def run(self):
        while not self.stopped:
            pause = RETRY_SECONDS
            try:
                pause = self.serve()
            except Exception:
                pass
            self.close()
            if self.status == 'online':
                self.status = 'offline'
            self.inbox.append({'type': '_closed'})
            waited = 0.0
            while waited < pause and not self.stopped:
                time.sleep(0.25)
                waited += 0.25

    def serve(self):
        sock = socket.create_connection(self.address, CONNECT_SECONDS)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.settimeout(CONNECT_SECONDS)
        sock.sendall(json.dumps(self.hello, separators=(',', ':')) + '\n')
        self.sock = sock
        buffer = ''
        first = True
        while not self.stopped:
            try:
                chunk = sock.recv(65536)
            except socket.timeout:
                if first:
                    return RETRY_SECONDS
                continue
            if not chunk:
                return RETRY_SECONDS
            buffer += chunk
            while '\n' in buffer:
                line, _, buffer = buffer.partition('\n')
                if not line.strip():
                    continue
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(message, dict):
                    continue
                if first:
                    first = False
                    if message.get('type') != 'welcome' or message.get('role') != ROLE:
                        self.status = 'unsupported'
                        return UNSUPPORTED_RETRY_SECONDS
                    self.status = 'online'
                    sock.settimeout(1.0)
                self.inbox.append(message)
        return RETRY_SECONDS


def channel():
    return _state['channel']


def online():
    found = channel()
    return found is not None and found.status == 'online'


def send(message):
    found = channel()
    return found is not None and found.send(message)


def current_vehicle():
    try:
        from CurrentVehicle import g_currentVehicle
        item = g_currentVehicle.item
        if item is None:
            return None
        return {'name': item.descriptor.type.name, 'cd': int(item.intCD), 'inv': int(item.invID)}
    except Exception:
        return None


def my_dbid():
    try:
        from account_helpers import getAccountDatabaseID
        return int(getAccountDatabaseID() or 0)
    except Exception:
        return 0


def vehicle_cd(name):
    try:
        from items import vehicles
        nation, vehicle = vehicles.g_list.getIDsByName(str(name))
        return vehicles.makeIntCompactDescrByID('vehicle', nation, vehicle)
    except Exception:
        return None


def member_dbid(row):
    if row.get('kind') == 'bot':
        return BOT_BASE + int(str(row.get('key'))[1:])
    if row.get('id') == _state['link_id']:
        return my_dbid()
    return FRIEND_BASE + int(row.get('id'))


def member_key(dbid):
    platoon = _state['platoon'] or {}
    for row in platoon.get('members') or ():
        if member_dbid(row) == dbid:
            return row.get('key')
    return None


def in_platoon():
    return _state['platoon'] is not None


def is_commander():
    platoon = _state['platoon']
    return platoon is not None and platoon.get('commander') == _state['link_id']


def my_row():
    platoon = _state['platoon'] or {}
    for row in platoon.get('members') or ():
        if row.get('kind') == 'player' and row.get('id') == _state['link_id']:
            return row
    return None


def all_ready(platoon):
    commander = platoon.get('commander')
    for row in platoon.get('members') or ():
        if row.get('kind') == 'player' and row.get('id') != commander and not row.get('ready'):
            return False
    return True


def commander_ready(platoon):
    commander = platoon.get('commander')
    players = [row for row in platoon.get('members') or () if row.get('kind') == 'player']
    if len(players) < 2:
        return True
    return any(row.get('id') == commander and row.get('ready') for row in players)


def mates_in_battle(platoon=None):
    if platoon is None:
        platoon = _state['platoon']
    names = []
    for row in (platoon or {}).get('members') or ():
        if row.get('kind') == 'player' and row.get('id') == _state['link_id']:
            continue
        if row.get('in_battle'):
            names.append(row.get('name') or '?')
    return names


def platoon_fighting():
    platoon = _state['platoon']
    return platoon is not None and online() and (platoon.get('state') == 'battle' or bool(mates_in_battle(platoon)))


def notify_waiting():
    names = mates_in_battle()
    if names:
        tell_once('mates_fighting', 3.0, names=', '.join(names))
    else:
        tell_once('round_running', 3.0)


def fight_blocked():
    platoon = _state['platoon']
    if platoon is None or not online():
        return False
    if platoon_fighting():
        return True
    if not is_commander():
        return True
    return platoon.get('state') == 'idle' and not (all_ready(platoon) and commander_ready(platoon))


def lobby_header():
    held = _state['header']
    return held() if held is not None else None


def check_return():
    platoon = _state['platoon']
    if platoon is None or not online() or in_battle() or lobby_header() is None:
        return False
    names = mates_in_battle(platoon)
    told = _state.get('waiting_told')
    if names:
        key = (platoon.get('id'), _state['groups_round'])
        if told != key:
            _state['waiting_told'] = key
            tell('mates_fighting', 'Warning', names=', '.join(names))
            return True
        return False
    if told is not None and platoon.get('state') != 'battle':
        _state['waiting_told'] = None
        tell('mates_back')
        return True
    return False


def refresh_fight_button():
    header = lobby_header()
    if header is None:
        return False
    try:
        header.as_disableFightButtonS(_state['fight_disabled'])
    except Exception as error:
        log('battle button not refreshed: %r' % (error,))
        return False
    return True


def show_team_ready():
    platoon = _state['platoon']
    if platoon is None:
        return False
    from constants import PREBATTLE_TYPE
    from gui.prb_control.dispatcher import g_prbLoader
    from gui.prb_control.events_dispatcher import g_eventDispatcher
    dispatcher = g_prbLoader.getDispatcher()
    entity = dispatcher.getEntity() if dispatcher is not None else None
    kind = entity.getEntityType() if entity is not None else PREBATTLE_TYPE.SQUAD
    if kind not in PREBATTLE_TYPE.SQUAD_PREBATTLES:
        return False
    g_eventDispatcher.setSquadTeamReadyInCarousel(kind, all_ready(platoon))
    return True


def unit_manager():
    try:
        import BigWorld
        return getattr(BigWorld.player(), 'unitMgr', None)
    except Exception:
        return None


def unit_class():
    found = _state.get('unit_class')
    if found is None:
        from UnitBase import UnitBase
        from ops_pack import OpsPacker

        class OfflineUnit(OpsPacker, UnitBase):

            def __init__(self, *args, **kwargs):
                OpsPacker.__init__(self)
                UnitBase.__init__(self, *args, **kwargs)

        found = _state['unit_class'] = OfflineUnit
    return found


def unit_model(platoon):
    rows = list(platoon.get('members') or ())
    commander = platoon.get('commander')
    rows.sort(key=lambda row: 0 if (row.get('kind') == 'player' and row.get('id') == commander) else 1)
    slots = _state['slots']
    wanted = [member_dbid(row) for row in rows]
    for dbid in list(slots):
        if dbid not in wanted:
            del slots[dbid]
    model = []
    own = current_vehicle()
    mine = my_dbid()
    for index, row in enumerate(rows[:PLATOON_SIZE]):
        dbid = wanted[index]
        if index == 0:
            for other in list(slots):
                if slots[other] == 0 and other != dbid:
                    del slots[other]
            slots[dbid] = 0
        elif dbid not in slots or slots[dbid] == 0:
            free = [slot for slot in range(1, PLATOON_SIZE) if slot not in slots.values()]
            slots[dbid] = free[0] if free else index
        slot = slots[dbid]
        if dbid == mine and row.get('kind') == 'player' and own is not None:
            vehicle = (own['cd'], own['inv'])
        else:
            compact = vehicle_cd(row.get('vehicle')) if row.get('vehicle') else None
            vehicle = (compact, slot + 1) if compact else None
        arena = bool(row.get('in_battle')) and not (row.get('kind') == 'player' and row.get('id') == _state['link_id'])
        model.append({'dbid': dbid, 'name': row.get('name') or '', 'slot': slot, 'commander': index == 0,
                      'vehicle': vehicle, 'ready': bool(row.get('ready')), 'arena': arena})
    return model


def member_role(row):
    from UnitBase import UNIT_ROLE
    role = UNIT_ROLE.CREATOR if row['commander'] else UNIT_ROLE.DEFAULT
    if row.get('arena'):
        role |= UNIT_ROLE.IN_ARENA
    return role


def ready_mask(model):
    mask = 0
    for row in model:
        if row['ready']:
            mask |= 1 << row['slot']
    return mask


def add_member(unit, row):
    unit._addPlayer(row['dbid'], role=member_role(row),
                    accountID=row['dbid'], nickName=row['name'], rating=0, timeJoin=int(time.time()))
    unit._setMember(row['dbid'], row['slot'])
    if row['vehicle'] is not None:
        unit._setVehicle(row['dbid'], row['vehicle'][0], row['vehicle'][1])


def build_unit(model):
    from UnitBase import ROSTER_TYPE
    from constants import PREBATTLE_TYPE
    unit = unit_class()(rosterTypeID=ROSTER_TYPE.SQUAD_ROSTER, prebattleTypeID=PREBATTLE_TYPE.SQUAD,
                        slotCount=PLATOON_SIZE)
    for row in model:
        add_member(unit, row)
    unit._readyMask = ready_mask(model)
    unit.popPackedOps()
    return unit


def publish_full(manager, platoon):
    model = unit_model(platoon)
    unit = build_unit(model)
    _state['unit'] = unit
    _state['model'] = model
    _state['unit_id'] = UNIT_BASE + int(platoon.get('id'))
    _state['unit_mgr'] = manager
    manager.onUnitUpdate(_state['unit_id'], unit.pack(), '')


def publish_changes(manager, platoon):
    from UnitBase import UNIT_OP
    unit = _state['unit']
    old = dict((row['dbid'], row) for row in _state['model'])
    model = unit_model(platoon)
    new = dict((row['dbid'], row) for row in model)
    for dbid, row in old.items():
        fresh = new.get(dbid)
        if fresh is None or fresh['slot'] != row['slot'] or fresh['commander'] != row['commander']:
            if fresh is not None:
                return False
            unit._delMemberBySlot(row['slot'])
            unit._removePlayer(dbid)
    for row in model:
        before = old.get(row['dbid'])
        if before is None:
            add_member(unit, row)
            continue
        if before['vehicle'] != row['vehicle']:
            if row['vehicle'] is None:
                unit._clearVehicle(row['dbid'])
            else:
                unit._setVehicle(row['dbid'], row['vehicle'][0], row['vehicle'][1])
        if bool(before.get('arena')) != bool(row.get('arena')):
            unit._changePlayerRole(row['dbid'], member_role(row))
    mask = ready_mask(model)
    if mask != unit._readyMask:
        unit._readyMask = mask
        unit.storeOp(UNIT_OP.READY_MASK, mask)
    _state['model'] = model
    ops = unit.popPackedOps()
    if ops:
        manager.onUnitUpdate(_state['unit_id'], '', ops)
    return True


def publish_unit():
    manager = unit_manager()
    platoon = _state['platoon']
    if manager is None:
        return False
    if platoon is None:
        _state['unit'] = None
        _state['model'] = None
        _state['slots'].clear()
        if getattr(manager, 'id', 0):
            manager.onUnitUpdate(0, '', '')
        _state['unit_id'] = 0
        _state['unit_mgr'] = manager
        return True
    same = (_state['unit'] is not None and _state['unit_mgr'] is manager
            and _state['unit_id'] == UNIT_BASE + int(platoon.get('id'))
            and getattr(manager, 'id', 0) == _state['unit_id'])
    if same:
        try:
            if publish_changes(manager, platoon):
                return True
        except Exception as error:
            log('platoon update rebuilt: %r' % (error,))
    publish_full(manager, platoon)
    return True


def answer(manager, request, ok=True):
    def reply():
        if ok:
            manager.onUnitCallOk(request)
        else:
            from UnitBase import UNIT_ERROR
            manager.onUnitError(request, getattr(manager, 'id', 0), UNIT_ERROR.FAIL_UNIT_METHOD, '')

    later(0.0, reply)


def settle_pending(ok):
    pending = _state['pending']
    _state['pending'] = None
    if pending is not None:
        manager, request, stamp = pending
        if manager is unit_manager():
            if ok:
                manager.onUnitCallOk(request)
            else:
                from UnitBase import UNIT_ERROR
                manager.onUnitError(request, 0, UNIT_ERROR.FAIL_UNIT_METHOD, '')


def send_vehicle(force=False):
    own = current_vehicle()
    name = own['name'] if own else ''
    if force or name != _state['vehicle']:
        if send({'type': 'vehicle', 'vehicle': name}):
            _state['vehicle'] = name
            return True
    return False


def sync_room_tank(now):
    found = session()
    client = getattr(found, 'client', None)
    if client is None or getattr(found, 'state', None) != 'waiting' or getattr(found, '_start_requested', False):
        return False
    own = current_vehicle()
    if own is None:
        return False
    key = (getattr(found, '_client_generation', None), id(client), own['name'])
    if _state['room_tank'] == key or now < _state['room_tank_retry']:
        return False
    if found._publish_selected_vehicle():
        _state['room_tank'] = key
        _state['room_tank_retry'] = 0.0
        return True
    _state['room_tank_retry'] = now + ROOM_TANK_RETRY_SECONDS
    return False


def lobby_path():
    import os
    from gui.mods.offline_lan_0922 import config
    return os.path.join(config.USER_DATA_DIR, LOBBY_FILE)


def load_lobby():
    if _state['lobby_saved'] is None:
        saved = {}
        try:
            with open(lobby_path(), 'rb') as stream:
                value = json.load(stream)
            if isinstance(value, dict) and value.get('schema') == 1:
                saved = dict((key, value[key]) for key in LOBBY_KEYS if value.get(key) is not None)
        except Exception:
            saved = {}
        _state['lobby_saved'] = saved
    return _state['lobby_saved']


def save_lobby(values):
    from gui.mods.offline_lan_0922 import config
    payload = dict(values)
    payload['schema'] = 1
    try:
        config.write_json(lobby_path(), payload)
    except Exception as error:
        if not _state['told'].get('lobby_save'):
            _state['told']['lobby_save'] = time.time()
            log('last LAN room settings not saved: %r' % (error,))
        return False
    _state['lobby_saved'] = dict(values)
    log('last LAN room settings saved: bot tier %s' % (values.get('bot_tier_mode'),))
    return True


def last_lobby():
    prefs = getattr(session(), '_room_preferences', None) or {}
    lobby = {}
    for key in ('map', 'round_seconds', 'bot_skill_mode'):
        if prefs.get(key):
            lobby[key] = prefs[key]
    sizes = prefs.get('team_sizes') or {}
    if sizes:
        lobby['team_sizes'] = dict((str(team), size) for team, size in sizes.items())
    lobby.update(load_lobby())
    return lobby


def queue_start():
    lobby = {}
    try:
        lobby = last_lobby()
    except Exception as error:
        log('last LAN room settings not read: %r' % (error,))
    return send({'type': 'queue', 'start': True, 'lobby': lobby})


def watch_lobby(now):
    found = session()
    client = getattr(found, 'client', None)
    if client is None or getattr(found, 'state', None) != 'waiting':
        return
    if not getattr(client, 'ready', False) or getattr(client, 'phase', None) != 'waiting':
        return
    if getattr(client, 'lineup_locked', False) or not found._is_local_host():
        return
    platoon = _state['platoon']
    if platoon is not None and platoon.get('state') != 'idle':
        return
    current = dict((key, getattr(client, key, None)) for key in LOBBY_KEYS)
    if None in current.values():
        return
    saved = load_lobby()
    differs = [key for key in saved if saved[key] != current.get(key)]
    generation = getattr(found, '_client_generation', None)
    if _state['lobby_gen'] != generation:
        if differs:
            if not online():
                return
            send({'type': 'room_lobby', 'lobby': dict((key, saved[key]) for key in differs)})
            _state['lobby_hold'] = now + LOBBY_HOLD_SECONDS
        else:
            _state['lobby_hold'] = 0.0
        _state['lobby_gen'] = generation
        return
    if _state['lobby_hold']:
        if differs and now < _state['lobby_hold']:
            return
        _state['lobby_hold'] = 0.0
    if any(saved.get(key) != current[key] for key in LOBBY_KEYS):
        save_lobby(current)


def on_room_lobby(message):
    applied = message.get('applied') or []
    log('last LAN room settings restored: %s' % (', '.join(applied) if applied else 'none (not the room host)'))


def toggle_ready():
    row = my_row()
    if row is None:
        return False
    send_vehicle(True)
    return send({'type': 'ready', 'ready': not row.get('ready')})


def start_battle():
    send_vehicle(True)
    platoon = _state['platoon'] or {}
    if platoon.get('state') == 'queue':
        return send({'type': 'queue', 'start': False})
    if platoon_fighting():
        notify_waiting()
        return False
    if platoon.get('state') == 'idle' and not commander_ready(platoon):
        tell_once('press_ready', 3.0)
        return False
    return queue_start()


def unit_command(manager, request, command, number, flag, text):
    from UnitBase import CLIENT_UNIT_CMD as CMD
    if command == CMD.LEAVE_UNIT:
        if not send({'type': 'leave'}):
            _state['platoon'] = None
            later(0.0, publish_unit)
        return True
    if command == CMD.SET_UNIT_VEHICLE:
        send_vehicle(True)
        if flag:
            row = my_row()
            if row is not None and not row.get('ready') and not is_commander():
                send({'type': 'ready', 'ready': True})
        return True
    if command == CMD.SET_UNIT_MEMBER_READY:
        if bool(number):
            send_vehicle(True)
        send({'type': 'ready', 'ready': bool(number)})
        return True
    if command == CMD.KICK_UNIT_PLAYER:
        key = member_key(int(number))
        return key is not None and send({'type': 'kick', 'member': key})
    if command == CMD.START_UNIT_BATTLE:
        return queue_start()
    if command == CMD.STOP_UNIT_BATTLE:
        return send({'type': 'queue', 'start': False})
    if command == CMD.GIVE_LEADERSHIP:
        return False
    return True


def unit_request(manager, request, method, args):
    if method == 'create':
        if not online():
            return False
        if _state['platoon'] is not None:
            later(0.0, publish_unit)
            return True
        if not send({'type': 'create'}):
            return False
        _state['pending'] = (manager, request, time.time())
        return None
    if method == 'join':
        if not send({'type': 'accept', 'platoon': int(args[0]) - UNIT_BASE}):
            return False
        _state['pending'] = (manager, request, time.time())
        return None
    if method == 'doCmd':
        return unit_command(manager, request, args[1], args[2] if len(args) > 2 else 0,
                            args[3] if len(args) > 3 else 0, args[4] if len(args) > 4 else '')
    if method == 'sendInvites':
        targets = [int(dbid) - FRIEND_BASE for dbid in (args[1] or ()) if FRIEND_BASE < int(dbid) < BOT_BASE]
        return bool(targets) and send({'type': 'invite', 'targets': targets})
    return True


def hook_unit_manager():
    from ClientUnitMgr import ClientUnitMgr
    if _hooked(raw(ClientUnitMgr, '_callAPI')):
        return

    def call_api(self, methodName, *args):
        self._ClientUnitMgr__requestID += 1
        request = self._ClientUnitMgr__requestID
        handled = False
        log('platoon request %s %r' % (methodName, args))
        try:
            handled = unit_request(self, request, methodName, args)
        except Exception as error:
            log('platoon request %s failed: %r' % (methodName, error))
        if handled is not None:
            answer(self, request, bool(handled))
        return request

    ClientUnitMgr._callAPI = _mark(call_api)


def users_storage():
    from messenger.storage import storage_getter

    class Holder(object):

        @storage_getter('users')
        def users(self):
            return None

    return Holder().users


def apply_presence(rows):
    _state['presence'] = rows
    from messenger.m_constants import USER_TAG, GAME_ONLINE_STATUS
    from messenger.proto.entities import SharedUserEntity
    from messenger.proto.events import g_messengerEvents
    storage = users_storage()
    if storage is None:
        return False
    mine = _state['link_id']
    wanted = dict((FRIEND_BASE + int(row['id']), row) for row in rows if row.get('id') != mine)
    contacts = getattr(storage, '_UsersStorage__contacts', None)
    for dbid in list(_state['friends']):
        if dbid not in wanted and contacts is not None:
            contacts.pop(dbid, None)
    for dbid, row in wanted.items():
        name = row.get('name') or ''
        if isinstance(name, unicode):
            name = name.encode('utf-8')
        user = storage.getUser(dbid)
        if user is None:
            storage.addUser(SharedUserEntity(dbid, name=name, tags=set((USER_TAG.FRIEND, USER_TAG.SUB_TO)),
                                             gos=GAME_ONLINE_STATUS.ONLINE))
        else:
            user.update(name=name, gos=GAME_ONLINE_STATUS.ONLINE)
    _state['friends'] = set(wanted)
    g_messengerEvents.users.onUsersListReceived(set((USER_TAG.FRIEND,)))
    return True


class Contacts(object):

    def isGroupSupported(self):
        return False

    def isNoteSupported(self):
        return False

    def isBidiFriendshipSupported(self):
        return False

    def __getattr__(self, name):
        def refuse(*args, **kwargs):
            return False

        return refuse


def hook_contacts():
    from messenger.proto.migration.plugin import MigrationPlugin
    from messenger.gui.Scaleform.view.lobby.ContactsListPopover import ContactsListPopover
    if not _hooked(raw(MigrationPlugin, 'isConnected')):
        stock_connected = raw(MigrationPlugin, 'isConnected')
        stock_contacts = MigrationPlugin.__dict__['contacts']

        def isConnected(self):
            if online():
                return True
            try:
                return stock_connected(self)
            except Exception:
                return False

        def contacts(self):
            found = None
            try:
                found = stock_contacts.fget(self)
            except Exception:
                pass
            if found is None and online():
                found = _state.setdefault('contacts', Contacts())
            return found

        MigrationPlugin.isConnected = _mark(isConnected)
        MigrationPlugin.contacts = property(contacts)
    if not _hooked(raw(ContactsListPopover, '_populate')):
        stock_populate = raw(ContactsListPopover, '_populate')

        def _populate(self):
            try:
                stock_populate(self)
            finally:
                if online():
                    try:
                        self.as_hideWaitingS()
                    except Exception as error:
                        log('contacts list: %r' % (error,))

        ContactsListPopover._populate = _mark(_populate)


def open_platoon(action_name=None):
    from gui.prb_control.entities.base.ctx import PrbAction
    from gui.prb_control.settings import PREBATTLE_ACTION_NAME
    from gui.prb_control.dispatcher import g_prbLoader
    dispatcher = g_prbLoader.getDispatcher()
    if dispatcher is None:
        return False
    name = action_name or PREBATTLE_ACTION_NAME.SQUAD

    def done(result):
        log('create platoon: action %s answered %r' % (name, result))

    waiting = dispatcher.doSelectAction(PrbAction(name))
    if callable(waiting):
        waiting(done)
    else:
        done(waiting)
    return True


def platoon_ready():
    found = channel()
    if found is None or found.status == 'offline':
        tell_once('offline', 10.0)
        return False
    if found.status == 'unsupported':
        tell_once('no_service', 10.0)
        return False
    return True


def hook_header():
    from gui.Scaleform.daapi.view.lobby.header.LobbyHeader import LobbyHeader
    from gui.Scaleform.daapi.view.lobby.header.SquadTypeSelectPopover import SquadTypeSelectPopover
    previous_show = raw(LobbyHeader, 'showSquad')
    if not _hooked(previous_show):
        def showSquad(self):
            log('create platoon pressed, link %s' % getattr(channel(), 'status', None))
            try:
                if platoon_ready() and open_platoon():
                    return None
            except Exception as error:
                log('create platoon fell back to the LAN room: %r' % (error,))
            return previous_show(self)

        LobbyHeader.showSquad = _mark(showSquad)
    previous_select = raw(SquadTypeSelectPopover, 'selectFight')
    if not _hooked(previous_select):
        def selectFight(self, actionName):
            try:
                if platoon_ready() and open_platoon(actionName):
                    return None
            except Exception as error:
                log('create platoon fell back to the LAN room: %r' % (error,))
            return previous_select(self, actionName)

        SquadTypeSelectPopover.selectFight = _mark(selectFight)
    previous_fight = raw(LobbyHeader, 'fightClick')
    if not _hooked(previous_fight):
        def fightClick(self, mapID, actionName):
            try:
                if in_platoon() and online():
                    if is_commander():
                        start_battle()
                    return None
            except Exception as error:
                log('platoon battle button fell back: %r' % (error,))
            return previous_fight(self, mapID, actionName)

        LobbyHeader.fightClick = _mark(fightClick)
    previous_disable = raw(LobbyHeader, 'as_disableFightButtonS')
    if not _hooked(previous_disable):
        def as_disableFightButtonS(self, isDisabled):
            blocked = False
            try:
                held = _state['header']
                if held is None or held() is not self:
                    _state['header'] = weakref.ref(self)
                _state['fight_disabled'] = bool(isDisabled)
                blocked = fight_blocked()
            except Exception as error:
                log('battle button state fell back: %r' % (error,))
            return previous_disable(self, True if blocked else isDisabled)

        LobbyHeader.as_disableFightButtonS = _mark(as_disableFightButtonS)


def hook_squad_view():
    from gui.Scaleform.daapi.view.lobby.prb_windows.squad_view import SquadView
    previous_invite = raw(SquadView, 'inviteFriendRequest')
    if not _hooked(previous_invite):
        def inviteFriendRequest(self):
            try:
                platoon = _state['platoon']
                if platoon is not None and is_commander() and online():
                    free = PLATOON_SIZE - len(platoon.get('members') or ())
                    others = [row for row in _state['presence'] if row.get('id') != _state['link_id']]
                    if free > 0 and not others:
                        send_vehicle(True)
                        send({'type': 'fill'})
                        return None
                    if free > 0:
                        def chosen(search):
                            if search:
                                send_vehicle(True)
                                send({'type': 'fill'})
                            else:
                                previous_invite(self)

                        ask(TEXTS['search_title'], TEXTS['search_text'], TEXTS['search'], TEXTS['invite'], chosen)
                        return None
            except Exception as error:
                log('search players fell back to the invitation window: %r' % (error,))
            return previous_invite(self)

        SquadView.inviteFriendRequest = _mark(inviteFriendRequest)
    previous_ready = raw(SquadView, 'toggleReadyStateRequest')
    if not _hooked(previous_ready):
        def toggleReadyStateRequest(self):
            try:
                if in_platoon() and online():
                    if platoon_fighting():
                        notify_waiting()
                    else:
                        toggle_ready()
                    return None
            except Exception as error:
                log('platoon ready button fell back: %r' % (error,))
            return previous_ready(self)

        SquadView.toggleReadyStateRequest = _mark(toggleReadyStateRequest)
    previous_leave = raw(SquadView, 'leaveSquad')
    if not _hooked(previous_leave):
        def leaveSquad(self, *args):
            if args and args[0] == 'customize':
                try:
                    open_customize()
                except Exception as error:
                    log('customize button failed: %r' % (error,))
                return None
            return previous_leave(self)

        SquadView.leaveSquad = _mark(leaveSquad)
    previous_state = raw(SquadView, '_setActionButtonState')
    if not _hooked(previous_state):
        def _setActionButtonState(self, *args, **kwargs):
            result = previous_state(self, *args, **kwargs)
            try:
                show_customize(self)
            except Exception as error:
                log('customize button not refreshed: %r' % (error,))
            return result

        SquadView._setActionButtonState = _mark(_setActionButtonState)


def customize_wanted():
    platoon = _state['platoon']
    return platoon is not None and online() and is_commander()


def show_customize(view):
    flash = getattr(view, 'flashObject', None)
    if flash is None:
        return False
    wanted = customize_wanted()
    views = _state['squad_views']
    del views[:]
    views.append(weakref.ref(view))
    flash.as_setCustomize(wanted, TEXTS['customize'])
    return wanted


def refresh_customize():
    for ref in list(_state['squad_views']):
        view = ref()
        if view is None or getattr(view, 'flashObject', None) is None:
            continue
        try:
            show_customize(view)
        except Exception as error:
            log('customize button not refreshed: %r' % (error,))


def room_editor():
    platoon = _state['platoon']
    return (platoon is not None and online() and is_commander() and platoon.get('state') == 'idle'
            and not platoon_fighting())


def open_customize():
    if not customize_wanted():
        return False
    if platoon_fighting():
        notify_waiting()
        return False
    if (_state['platoon'] or {}).get('state') != 'idle':
        tell_once('customize_busy', 3.0)
        return False
    found = session()
    if found is None:
        return False
    send_vehicle(True)
    room = getattr(found, '_queue', None)
    if room is not None and getattr(room, '_message', None):
        room._message = ''
    log('LAN room opened to customize the platoon battle (room host: %s)' % (
        'this player' if found.client is not None and found._is_local_host() else 'another player'))
    return bool(found.join(None, None))


def as_room_editor(owner, call):
    client = getattr(owner, 'client', None)
    own = getattr(client, 'player_id', None)
    if own is None or owner._is_local_host() or not room_editor():
        return call()
    saved = owner._host_player_id
    owner._host_player_id = own
    try:
        return call()
    finally:
        owner._host_player_id = saved


def lobby_entity():
    from gui.prb_control.dispatcher import g_prbLoader
    dispatcher = g_prbLoader.getDispatcher()
    return dispatcher.getEntity() if dispatcher is not None else None


def platoon_lobby():
    if _state['platoon'] is None:
        return False
    entity = lobby_entity()
    return entity is not None and not callable(getattr(entity, 'queue', None))


def platoon_room_hidden(room):
    platoon = _state['platoon']
    if platoon is None or not online():
        return ()
    try:
        if room._training_status()[0]:
            return ()
    except Exception:
        pass
    if platoon.get('state') == 'queue':
        return ('close',)
    return ('start', 'close')


def with_notice(text, call):
    found = session()
    notifier = None if found is None else found.__dict__.get('_status_notifier')
    if notifier is None:
        return call()

    def told(unused_text):
        if text:
            notifier(text)

    found._status_notifier = told
    try:
        return call()
    finally:
        found._status_notifier = notifier


def hidden_model(room, data):
    hidden = platoon_room_hidden(room)
    controls = data.get('controls') if isinstance(data, dict) else None
    if not hidden or not isinstance(controls, dict):
        return data
    for key in hidden:
        row = controls.get(key)
        if isinstance(row, dict):
            row['visible'] = False
            row['enabled'] = False
    return data


def hook_room_buttons():
    from gui.mods.offline_lan_0922 import waiting_room_ui, waiting_room_flash
    previous_model = waiting_room_flash.model
    if not _hooked(previous_model):
        def model(room):
            data = previous_model(room)
            try:
                return hidden_model(room, data)
            except Exception as error:
                log('LAN room buttons left as they were: %r' % (error,))
                return data

        waiting_room_flash.model = _mark(model)
    room = waiting_room_ui.WaitingRoomUI
    previous_activate = raw(room, 'activate')
    if not _hooked(previous_activate):
        def activate(self, role):
            decision = None
            try:
                hidden = platoon_room_hidden(self)
                if role == 'start' and 'start' in hidden:
                    decision = 'refuse'
                elif role == 'close' and 'start' in hidden:
                    decision = 'notice'
            except Exception as error:
                log('LAN room button check fell back: %r' % (error,))
            if decision == 'refuse':
                log('LAN room start refused in a platoon: Battle! in the garage starts platoon battles')
                return False
            if decision == 'notice':
                return with_notice(TEXTS['room_closed'], lambda: previous_activate(self, role))
            return previous_activate(self, role)

        room.activate = _mark(activate)
    previous_contents = raw(room, '_refresh_contents') if hasattr(room, '_refresh_contents') else None
    if previous_contents is not None and not _hooked(previous_contents):
        def _refresh_contents(self, *args, **kwargs):
            result = previous_contents(self, *args, **kwargs)
            try:
                if 'start' in platoon_room_hidden(self):
                    for parts in (getattr(self, '_controls', None) or {}, getattr(self, '_labels', None) or {}):
                        component = parts.get('start')
                        if component is not None:
                            self._set(component, 'visible', False)
            except Exception as error:
                log('LAN room start button left as it was: %r' % (error,))
            return result

        room._refresh_contents = _mark(_refresh_contents)
    return True


def hook_room():
    found = session()
    if found is None:
        return False
    owner = type(found)
    previous_start = raw(owner, 'request_start') if hasattr(owner, 'request_start') else None
    if previous_start is not None and not _hooked(previous_start):
        def request_start(self, map_name, endpoint=None):
            try:
                if room_editor() and not getattr(self, '_training_mode', False):
                    if getattr(self, '_start_requested', False) or self.client is None:
                        return False
                    self._remember_map(map_name)
                    self._close_picker_after_event()
                    log('LAN room start taken as the platoon start, map %s' % (map_name,))
                    later(0.0, start_battle)
                    return True
            except Exception as error:
                log('LAN room start fell back: %r' % (error,))
            return previous_start(self, map_name, endpoint)

        owner.request_start = _mark(request_start)
    for name in ('set_team_class', 'set_team_size', 'set_bot_tier_mode', 'set_bot_skill_mode', '_open_map_window'):
        if not hasattr(owner, name):
            continue
        previous = raw(owner, name)
        if _hooked(previous):
            continue

        def make(previous):
            def editor_call(self, *args, **kwargs):
                return as_room_editor(self, lambda: previous(self, *args, **kwargs))

            return editor_call

        setattr(owner, name, _mark(make(previous)))
    previous_background = raw(owner, '_ensure_queue_background') if hasattr(owner, '_ensure_queue_background') else None
    if previous_background is not None and not _hooked(previous_background):
        def _ensure_queue_background(self):
            try:
                if not getattr(self, '_training_mode', False) and platoon_lobby():
                    if not _state['told'].get('room_over_garage'):
                        _state['told']['room_over_garage'] = time.time()
                        log('LAN room opens over the garage in a platoon (no random queue behind it)')
                    return True
            except Exception as error:
                log('LAN room background check fell back: %r' % (error,))
            return previous_background(self)

        owner._ensure_queue_background = _mark(_ensure_queue_background)
    hook_room_buttons()
    from gui.mods.offline_lan_0922 import waiting_room_ui
    room = waiting_room_ui.WaitingRoomUI
    previous_init = raw(room, '__init__')
    if not _hooked(previous_init):
        def __init__(self, *args, **kwargs):
            previous_init(self, *args, **kwargs)
            stock_host = self._host

            def host():
                if stock_host():
                    return True
                try:
                    return room_editor()
                except Exception:
                    return False

            self._host = host

        room.__init__ = _mark(__init__)
    return True


def hook_spg():
    from gui.prb_control.entities.random.squad.entity import RandomSquadEntity
    previous = raw(RandomSquadEntity, 'getMaxSPGCount')
    if _hooked(previous):
        return True

    def getMaxSPGCount(self):
        try:
            if session() is not None:
                return max(int(previous(self) or 0), PLATOON_SIZE)
        except Exception as error:
            log('platoon artillery limit fell back: %r' % (error,))
        return previous(self)

    RandomSquadEntity.getMaxSPGCount = _mark(getMaxSPGCount)
    return True


def platoon_mark(runtime, state, kind):
    groups = _state['groups']
    start = getattr(runtime, '_start_message', None) or {}
    ident = state.get('id')
    name = state.get('name')
    if not groups or start.get('round_id') != _state['groups_round']:
        platoon = _state['platoon']
        own = getattr(getattr(runtime, 'client', None), 'player_id', None)
        if kind == 'player' and platoon is not None and ident is not None and ident == own:
            return PREBATTLE_BASE + int(platoon.get('id') or 0)
        return None
    for index, group in enumerate(groups):
        mark = PREBATTLE_BASE + int(group.get('platoon') or index + 1)
        if kind == 'player':
            if ident in (group.get('player_ids') or ()) or (ident is None and name in (group.get('players') or ())):
                return mark
        elif ident in (group.get('bot_ids') or ()) or (ident is None and name in (group.get('bots') or ())):
            return mark
    return 0


def hook_runtime():
    module = sys.modules.get(RUNTIME)
    if module is None and not _state['told'].get('runtime_import'):
        _state['told']['runtime_import'] = time.time()
        try:
            module = __import__(RUNTIME, fromlist=['BattleRuntime'])
            log('battle runtime loaded ahead of the first battle for the platoon marks')
        except Exception as error:
            log('battle runtime not loaded ahead of the first battle: %r' % (error,))
    runtime = getattr(module, 'BattleRuntime', None)
    if runtime is None or '_lan_prebattle_id' not in runtime.__dict__:
        return False
    previous = raw(runtime, '_lan_prebattle_id')
    if _hooked(previous):
        return True

    def _lan_prebattle_id(self, state, kind):
        try:
            keep_runtime(self)
            found = platoon_mark(self, state, kind)
            if found is not None:
                return found
        except Exception as error:
            log('platoon marks fell back: %r' % (error,))
        return previous(self, state, kind)

    runtime._lan_prebattle_id = _mark(_lan_prebattle_id)
    return True


def keep_runtime(runtime):
    held = _state['runtime']
    if held is not None and held() is runtime:
        return
    try:
        _state['runtime'] = weakref.ref(runtime)
    except TypeError:
        _state['runtime'] = lambda: runtime
    _state['battle_invites'] = {}


def battle_runtime():
    held = _state['runtime']
    return held() if held is not None else None


def actor(entity_id):
    runtime = battle_runtime()
    for key, record in (getattr(runtime, '_records', None) or {}).items():
        if record.get('engine_id') == entity_id and not record.get('tombstone'):
            kind, _, ident = str(key).partition(':')
            if kind in ('player', 'bot') and ident.isdigit():
                return kind, int(ident)
    return None


def entity_of(kind, ident):
    runtime = battle_runtime()
    record = (getattr(runtime, '_records', None) or {}).get('%s:%d' % (kind, int(ident)))
    return record.get('engine_id') if record else None


def invite_status(entity_id, include=0, exclude=0):
    if not entity_id:
        return False
    from helpers import dependency
    from skeletons.gui.battle_session import IBattleSessionProvider
    provider = dependency.instance(IBattleSessionProvider)
    arena_dp = provider.getArenaDP()
    if arena_dp is None:
        return False
    flags, row = arena_dp.updateInvitationStatus(entity_id, include=include, exclude=exclude)
    if row is None or not flags:
        return False
    listeners = getattr(provider, '_BattleSessionProvider__arenaListeners', None)
    target = getattr(listeners, '_ListenersCollection__invitations', None)
    if target is not None:
        target._invokeListenersMethod('invalidateInvitationsStatuses', [row], arena_dp)
    return True


def battle_send(entity_id):
    found = actor(entity_id)
    if found is None:
        tell('battle_unknown', 'Warning')
        return True
    return bool(send({'type': 'battle_invite', 'kind': found[0], 'id': found[1]}))


def battle_answer(entity_id, accepted):
    found = actor(entity_id)
    platoon = _state['battle_invites'].pop(found[1], None) if found is not None and found[0] == 'player' else None
    if platoon is None:
        return False
    invite_status(entity_id, exclude=STATUS_ALL)
    return bool(send({'type': 'accept' if accepted else 'decline', 'platoon': platoon}))


def battle_accept(entity_id):
    return battle_answer(entity_id, True)


def battle_reject(entity_id):
    return battle_answer(entity_id, False)


def hook_invitations():
    module = __import__(INVITATIONS, fromlist=['_SquadInvitationsHandler'])
    handler = module._SquadInvitationsHandler

    def wrap(previous, action):
        def method(self, playerID):
            try:
                if online() and in_battle() and action(int(playerID)):
                    return None
            except Exception as error:
                log('battle invitation fell back: %r' % (error,))
            return previous(self, playerID)
        return _mark(method)

    for name, action in (('send', battle_send), ('accept', battle_accept), ('reject', battle_reject)):
        previous = raw(handler, name)
        if not _hooked(previous):
            setattr(handler, name, wrap(previous, action))
    return True


def aim_point():
    import BigWorld
    handler = getattr(BigWorld.player(), 'inputHandler', None)
    point = handler.getDesiredShotPoint() if handler is not None else None
    if point is None:
        return None
    return float(point.x), float(point.z)


GROUND_REPEAT_SECONDS = 2.0


GROUND_MARK_SECONDS = 8.0
GROUND_MARK_SIZE = 14.0
GROUND_MARK_COLOUR = 0xFF40FF40


def drop_ground_mark():
    area = _state.get('ground_mark')
    _state['ground_mark'] = None
    if area is None:
        return
    try:
        area.destroy()
    except Exception:
        pass


def show_ground_mark():
    import BigWorld
    import Math
    import CombatSelectedArea
    handler = getattr(BigWorld.player(), 'inputHandler', None)
    point = handler.getDesiredShotPoint() if handler is not None else None
    if point is None:
        return False
    drop_ground_mark()
    area = CombatSelectedArea.CombatSelectedArea()
    area.setup(Math.Vector3(point), Math.Vector3(0.0, 0.0, 1.0), Math.Vector2(GROUND_MARK_SIZE, GROUND_MARK_SIZE),
               CombatSelectedArea.DEFAULT_RADIUS_MODEL, GROUND_MARK_COLOUR, None)
    _state['ground_mark'] = area
    serial = _state['ground_serial'] = _state.get('ground_serial', 0) + 1

    def expire():
        if _state.get('ground_serial') == serial:
            drop_ground_mark()

    BigWorld.callback(GROUND_MARK_SECONDS, expire)
    return True


def blink_cell(cell):
    from helpers import dependency
    from skeletons.gui.battle_session import IBattleSessionProvider
    feedback = dependency.instance(IBattleSessionProvider).shared.feedback
    if feedback is not None:
        feedback.markCellOnMinimap(int(cell))


def ground_send():
    point = aim_point()
    if point is None:
        return False
    sent = bool(send({'type': 'ground_order', 'x': round(point[0], 2), 'z': round(point[1], 2)}))
    if sent:
        try:
            show_ground_mark()
        except Exception as error:
            log('ground mark not shown: %r' % (error,))
    return sent


def hook_ground():
    module = __import__(CHAT_COMMANDS, fromlist=['ChatCommandsController'])
    controller = module.ChatCommandsController
    previous = raw(controller, 'sendTargetedCommand')
    if _hooked(previous):
        return True

    def sendTargetedCommand(self, cmdName, targetID):
        try:
            if targetID is None and cmdName == GROUND_COMMAND and online() and in_battle() and ground_send():
                return None
        except Exception as error:
            log('ground order fell back: %r' % (error,))
        return previous(self, cmdName, targetID)

    controller.sendTargetedCommand = _mark(sendTargetedCommand)
    return True


def cursor_target(function, own):
    import BigWorld
    found = BigWorld.target()
    if found is not None:
        return found
    for world in (own, (getattr(function, 'func_globals', None) or {}).get('BigWorld')):
        getter = getattr(getattr(world, 'target', None), '_target_getter', None)
        if callable(getter):
            return getter()
    return None


def hook_ground_key():
    module = __import__(CHAT_COMMANDS, fromlist=['ChatCommandsController'])
    controller = module.ChatCommandsController
    previous = raw(controller, 'handleShortcutChatCommand')
    if _hooked(previous) or getattr(previous, '__name__', '') == 'ground_key':
        return True

    def ground_key(self, key):
        try:
            import CommandMapping
            fired = CommandMapping.g_instance.isFired
            if (fired(CommandMapping.CMD_CHAT_SHORTCUT_ATTACK_MY_TARGET, key)
                    or fired(CommandMapping.CMD_CHAT_SHORTCUT_ATTACK, key)):
                target = cursor_target(previous, globals().get('BigWorld'))
                import time
                now = time.time()
                if target is None and now - _state.get('ground_time', 0.0) < GROUND_REPEAT_SECONDS:
                    return None
                sent = target is None and online() and in_battle() and ground_send()
                if sent:
                    _state['ground_time'] = now
                log('attack key: tank under the crosshair %s, link %s, in battle %s, ground order sent %s' % (
                    target is not None, online(), in_battle(), bool(sent)))
                if sent:
                    return None
        except Exception as error:
            log('ground order key fell back: %r' % (error,))
        return previous(self, key)

    controller.handleShortcutChatCommand = _mark(ground_key)
    log('attack keys are read for the ground order (over %s)' % getattr(previous, '__name__', '?'))
    return True


def cell_name(index):
    column, row = divmod(int(index), 10)
    return '%s%s' % (CELL_ROWS[row], CELL_COLUMNS[column])


def tank_name(ident, fallback):
    try:
        import BigWorld
        entity_id = entity_of('bot', ident)
        info = BigWorld.player().arena.vehicles.get(entity_id) if entity_id else None
        return info['vehicleType'].type.shortUserString or fallback
    except Exception:
        return fallback


def on_ground_order(message):
    players = list(message.get('names') or ())
    idents = list(message.get('bot_ids') or ())
    if len(idents) == len(players):
        names = [tank_name(ident, name) for ident, name in zip(idents, players)]
    else:
        names = players
    names = [name for name in names if name]
    try:
        blink_cell(message.get('cell') or 0)
    except Exception as error:
        log('minimap cell not marked: %r' % (error,))
    try:
        cell = cell_name(message.get('cell') or 0)
    except Exception:
        cell = '?'
    tell('ground_order', cell=cell, names=', '.join(names))


def apply_marks():
    runtime = battle_runtime()
    groups = _state['groups']
    if runtime is None or not groups or not in_battle():
        return 0
    if (getattr(runtime, '_start_message', None) or {}).get('round_id') != _state['groups_round']:
        return 0
    import BigWorld
    arena = BigWorld.player().arena
    changed = 0
    for group in groups:
        mark = PREBATTLE_BASE + int(group.get('platoon') or 0)
        rows = [('player', ident) for ident in group.get('player_ids') or ()]
        rows += [('bot', ident) for ident in group.get('bot_ids') or ()]
        for kind, ident in rows:
            entity_id = entity_of(kind, ident)
            info = arena.vehicles.get(entity_id) if entity_id else None
            if info is None:
                continue
            creator = kind == 'player' and ident == group.get('commander_id')
            if info.get('prebattleID') == mark and bool(info.get('isPrebattleCreator')) == creator:
                continue
            info['prebattleID'] = mark
            info['isPrebattleCreator'] = creator
            arena.onVehicleUpdated(entity_id)
            try:
                invite_status(entity_id, exclude=STATUS_ALL)
            except Exception as error:
                log('invitation mark not cleared: %r' % (error,))
            changed += 1
    return changed


def chat_plugin():
    try:
        from messenger import MessengerEntry
        plugin = MessengerEntry.g_instance.protos.BW_CHAT2
    except Exception:
        return None
    if plugin is None or not plugin.isConnected():
        return None
    return plugin


def chat_actions():
    from messenger_common_chat2 import MESSENGER_ACTION_IDS
    return MESSENGER_ACTION_IDS


def chat_publish(plugin, action, request, **fields):
    from messenger_common_chat2 import messageArgs
    plugin.provider.onActionReceived(action, request, messageArgs(**fields))


def chat_text(value):
    if isinstance(value, str):
        value = value.decode('utf-8', 'ignore')
    if not isinstance(value, unicode):
        return u''
    return value


def chat_row(message):
    return {'n': message.get('n'), 'sender': message.get('sender'), 'name': chat_text(message.get('name')),
            'text': chat_text(message.get('text')), 'at': message.get('at') or time.time()}


def arena_dbid(name):
    try:
        import BigWorld
        arena = getattr(BigWorld.player(), 'arena', None)
        for info in (getattr(arena, 'vehicles', None) or {}).values():
            if info.get('name') == name and info.get('accountDBID'):
                return int(info['accountDBID'])
    except Exception:
        pass
    return 0


def chat_dbid(row):
    if row.get('sender') == _state['link_id']:
        return my_dbid()
    if in_battle():
        found = arena_dbid(row.get('name'))
        if found:
            return found
    return FRIEND_BASE + int(row.get('sender') or 0)


def chat_stamp(at):
    try:
        from helpers import time_utils
        return float(at) + float(time_utils._g_instance.timeCorrection)
    except Exception:
        return float(at)


def chat_history(rows):
    import cPickle
    import zlib
    packed = [(chat_stamp(row['at']), chat_dbid(row), row['name'], row['text']) for row in rows]
    return zlib.compress(cPickle.dumps(packed, 2), 1)


def chat_wanted():
    platoon = _state['platoon']
    if platoon is None or not online():
        return None
    return platoon.get('id')


def chat_reply(request, ok):
    if not request:
        return

    def reply():
        plugin = chat_plugin()
        if plugin is None:
            return
        actions = chat_actions()
        chat_publish(plugin, actions.RESPONSE_SUCCESS if ok else actions.RESPONSE_FAILURE, request,
                     int32Arg1=0 if ok else CHAT_FAILED)

    later(0.0, reply)


def chat_send(request, args):
    text = chat_text((args or {}).get('strArg1'))
    if _state['chat_open'] is None or not text.strip() or not online():
        chat_reply(request, False)
        return False
    _state['chat_seq'] += 1
    seq = _state['chat_seq']
    if not send({'type': 'chat', 'seq': seq, 'text': text}):
        chat_reply(request, False)
        return False
    _state['chat_pending'][seq] = (request, time.time())
    return True


def expire_chat(now, everything=False):
    pending = _state['chat_pending']
    for seq, (request, stamp) in list(pending.items()):
        if everything or now - stamp > CHAT_ACK_SECONDS:
            del pending[seq]
            chat_reply(request, False)


def enable_chat(handler):
    if getattr(handler, '_EntityChatHandler__isEnabled', True):
        return
    from messenger.m_constants import USER_TAG
    handler._EntityChatHandler__me_onUsersListReceived(set([USER_TAG.IGNORED, USER_TAG.IGNORED_TMP]))


def sync_chat(now=None):
    now = time.time() if now is None else now
    wanted = chat_wanted()
    if wanted != _state['chat_for']:
        _state['chat_for'] = wanted
        _state['chat_log'] = []
        _state['chat_ready'] = False
        _state['chat_asked'] = 0.0
    if wanted is not None and not _state['chat_ready'] and now - _state['chat_asked'] > CHAT_ASK_SECONDS:
        if send({'type': 'chat_history'}):
            _state['chat_asked'] = now
    expire_chat(now)
    plugin = chat_plugin()
    if plugin is None:
        _state['chat_open'] = None
        return False
    handler = plugin.unitChat
    actions = chat_actions()
    if _state['chat_open'] is not None and _state['chat_open'] != wanted:
        _state['chat_open'] = None
        if handler.isInited():
            chat_publish(plugin, actions.DEINIT_UNIT_CHAT, 0)
            log('platoon chat closed')
    if wanted is None or not _state['chat_ready']:
        return False
    if handler.isInited():
        _state['chat_open'] = wanted
        enable_chat(handler)
        return False
    if in_battle() and not plugin.arenaChat.isInited():
        return False
    from constants import PREBATTLE_TYPE
    enable_chat(handler)
    _state['chat_open'] = wanted
    chat_publish(plugin, actions.INIT_UNIT_CHAT, 0, int32Arg1=PREBATTLE_TYPE.SQUAD,
                 strArg1=chat_history(_state['chat_log']))
    log('platoon chat opened for platoon %s with %d message(s)%s' % (
        wanted, len(_state['chat_log']), ' in the battle' if in_battle() else ''))
    return True


def show_chat(row):
    plugin = chat_plugin()
    if plugin is None or _state['chat_open'] != _state['chat_for'] or not plugin.unitChat.isInited():
        return False
    chat_publish(plugin, chat_actions().ON_UNIT_MESSAGE_BROADCAST, 0, floatArg1=chat_stamp(row['at']),
                 int64Arg1=chat_dbid(row), strArg1=row['text'], strArg2=row['name'])
    return True


def on_chat(message):
    if _state['chat_for'] is None or message.get('platoon') != _state['chat_for'] or not _state['chat_ready']:
        return
    row = chat_row(message)
    if row['n'] is not None and any(old['n'] == row['n'] for old in _state['chat_log']):
        return
    _state['chat_log'].append(row)
    del _state['chat_log'][:-CHAT_HISTORY]
    show_chat(row)


def on_chat_history(message):
    if _state['chat_for'] is None or message.get('platoon') != _state['chat_for']:
        return
    _state['chat_log'] = [chat_row(row) for row in message.get('messages') or () if isinstance(row, dict)][-CHAT_HISTORY:]
    _state['chat_ready'] = True
    sync_chat()


def on_chat_ack(message):
    pending = _state['chat_pending'].pop(message.get('seq'), None)
    if pending is not None:
        chat_reply(pending[0], bool(message.get('ok')))


def hook_chat():
    from messenger.proto.bw_chat2.provider import BWChatProvider
    name = '_BWChatProvider__sendAction'
    previous = raw(BWChatProvider, name)
    if _hooked(previous):
        return True

    def send_action(self, actionID, reqID, args):
        try:
            if actionID == chat_actions().BROADCAST_UNIT_MESSAGE:
                return chat_send(reqID, args)
        except Exception as error:
            log('platoon chat message not sent: %r' % (error,))
            return False
        return previous(self, actionID, reqID, args)

    setattr(BWChatProvider, name, _mark(send_action))
    return True


def hook_session():
    found = session()
    if found is None:
        return False
    owner = type(found)
    previous = raw(owner, '_rejoin_room')
    if _hooked(previous):
        return True

    def _rejoin_room(self, user_requested=True):
        try:
            if not user_requested and getattr(self, 'state', None) == 'awaiting_round_end' and platoon_fighting():
                round_id = getattr(self, '_departed_round_id', None)
                if _state['told'].get('rejoin_put_off') != round_id:
                    _state['told']['rejoin_put_off'] = round_id
                    log('LAN room rejoin put off for round %r: the platoon is still in the battle' % (round_id,))
                self._schedule_round_end_watchdog()
                return True
        except Exception as error:
            log('LAN room rejoin check fell back: %r' % (error,))
        return previous(self, user_requested)

    owner._rejoin_room = _mark(_rejoin_room)
    previous_leave = raw(owner, '_on_local_battle_leave') if hasattr(owner, '_on_local_battle_leave') else None
    if previous_leave is not None and not _hooked(previous_leave):
        def _on_local_battle_leave(self):
            result = previous_leave(self)
            try:
                if result and _state['platoon'] is not None:
                    _state['left_early'] = getattr(self, '_departed_round_id', None) or True
                    log('left platoon round %r before its end: its results are fetched when it is over'
                        % (_state['left_early'],))
                    if not platoon_fighting():
                        later(RESULTS_DELAY, fetch_results)
            except Exception as error:
                log('early leave not noted: %r' % (error,))
            return result

        owner._on_local_battle_leave = _mark(_on_local_battle_leave)
    return True


def join_room():
    found = session()
    if found is None:
        return False
    state = getattr(found, 'state', None)
    if getattr(found, 'client', None) is not None and state in (
            'waiting', 'connecting', 'retrying', 'awaiting_battle_start'):
        if state == 'waiting':
            found._publish_selected_vehicle()
        return True
    _state['joined_room'] = True
    return bool(found._rejoin_room(user_requested=False))


def leave_room():
    found = session()
    if found is None or not _state['joined_room']:
        return False
    _state['joined_room'] = False
    if getattr(found, 'client', None) is not None and getattr(found, 'state', None) in (
            'waiting', 'connecting', 'retrying') and not getattr(found, '_picker_open', False):
        return bool(with_notice(None, found.leave_room))
    return False


def fighting_in(platoon):
    if not platoon:
        return False
    if platoon.get('state') == 'battle':
        return True
    return any(row.get('in_battle') for row in platoon.get('members') or ()
               if not (row.get('kind') == 'player' and row.get('id') == _state['link_id']))


def fetch_results():
    left = _state.get('left_early')
    _state['left_early'] = None
    found = session()
    if left is None or found is None or in_battle():
        return False
    state = getattr(found, 'state', None)
    if state == 'waiting' and not getattr(found, '_picker_dismissed', True):
        return False
    if state not in ('awaiting_round_end', 'waiting', 'ready_to_join'):
        return False
    log('the platoon round left early (%r) is over: LAN room rejoined quietly for its results' % (left,))
    return bool(found._rejoin_room(user_requested=False))


def accept_invite(platoon):
    try:
        from constants import PREBATTLE_TYPE
        from gui.prb_control.dispatcher import g_prbLoader
        from gui.prb_control.entities.base.unit.ctx import JoinUnitCtx
        dispatcher = g_prbLoader.getDispatcher()
        if dispatcher is not None:
            waiting = dispatcher.join(JoinUnitCtx(UNIT_BASE + int(platoon), PREBATTLE_TYPE.SQUAD))
            if callable(waiting):
                waiting(lambda result: log('platoon %s joined: %r' % (platoon, result)))
            return True
    except Exception as error:
        log('invitation accepted without the lobby dispatcher: %r' % (error,))
    return send({'type': 'accept', 'platoon': platoon})


def on_welcome(message):
    _state['link_id'] = message.get('id', 0)
    _state['tier_spread'] = message.get('tier_spread', 1)
    _state['vehicle'] = None
    send_vehicle(True)
    log('connected to the LAN server as link %s' % _state['link_id'])


def on_presence(message):
    apply_presence(message.get('players') or [])


def on_platoon(message):
    before = _state['platoon']
    was_fighting = fighting_in(before)
    _state['platoon'] = message.get('platoon')
    if was_fighting and not fighting_in(_state['platoon']) and _state.get('left_early') is not None:
        later(RESULTS_DELAY, fetch_results)
    settle_pending(_state['platoon'] is not None)
    publish_unit()
    after = _state['platoon']
    if after is not None and after.get('state') == 'queue' and (before or {}).get('state') != 'queue':
        tell('queued')
    if after is None:
        leave_room()
    refresh_fight_button()
    refresh_customize()
    if after is not None:
        later(0.3, show_team_ready)


def on_invite(message):
    platoon = message.get('platoon')
    name = message.get('name') or ''
    if message.get('battle') and in_battle():
        sender = message.get('player_id')
        _state['battle_invites'][sender] = platoon
        invite_status(entity_of('player', sender), include=STATUS_RECEIVED)
        tell('battle_invite', name=name)
        return

    def chosen(accepted):
        if accepted:
            accept_invite(platoon)
        else:
            send({'type': 'decline', 'platoon': platoon})

    ask(TEXTS['invite_title'], TEXTS['invite_text'] % {'name': name}, TEXTS['accept'], TEXTS['decline'], chosen)


def on_invited(message):
    names = message.get('names') or []
    if message.get('battle') and in_battle():
        invite_status(entity_of('player', message.get('player_id')), include=STATUS_SENT)
    if names:
        tell('invited', names=', '.join(names))


def on_notice(message):
    fields = dict(message)
    code = fields.pop('code', '')
    fields.pop('type', None)
    if isinstance(fields.get('names'), list):
        fields['names'] = ', '.join(fields['names'])
    if code == 'declined' and fields.get('player_id') and in_battle():
        invite_status(entity_of('player', fields['player_id']), exclude=STATUS_ALL)
    if code in TEXTS:
        tell(code, 'Warning' if code not in ('joined', 'queue_stopped') else 'Information', **fields)


def on_error(message):
    if _state['pending'] is not None and message.get('request') in ('create', 'accept'):
        settle_pending(False)
    code = message.get('code')
    if 'error_%s' % code in TEXTS and message.get('request') in ('battle_invite', 'accept', 'ground_order'):
        tell('error_%s' % code, 'Warning')
    elif code not in QUIET_ERRORS:
        tell('error', 'Warning', code=code)


def on_join_room(message):
    join_room()


def on_leave_room(message):
    leave_room()


def on_battle_platoons(message):
    _state['groups'] = message.get('groups') or []
    _state['groups_round'] = message.get('round_id')
    apply_marks()


def on_closed(message):
    _state['link_id'] = 0
    _state['vehicle'] = None
    settle_pending(False)
    expire_chat(time.time(), True)
    if _state['platoon'] is not None:
        _state['platoon'] = None
        publish_unit()
    refresh_fight_button()
    if _state['presence']:
        apply_presence([])


class GlobalChat(object):

    def isInited(self):
        return _state['global_entity'] is not None

    def addHistory(self):
        return None

    def isBroadcastInCooldown(self):
        return time.time() - _state['global_sent'] < GLOBAL_COOLDOWN

    def broadcast(self, text, *args):
        return global_send(text)

    def send(self, decorator):
        return None


GLOBAL_CHAT = GlobalChat()


def global_members():
    rows = []
    mine = _state['link_id']
    for row in _state['presence'] or ():
        name = row.get('name') or ''
        if isinstance(name, unicode):
            name = name.encode('utf-8')
        dbid = my_dbid() if row.get('id') == mine else FRIEND_BASE + int(row.get('id') or 0)
        rows.append((dbid, name))
    return rows


def global_classes():
    found = _state['global_classes']
    if found is not None:
        return found
    from messenger.gui.Scaleform.channels.bw_chat2.lobby_controllers import LobbyChannelController
    from messenger.proto.bw_chat2.entities import BWMemberEntity, _BWChannelEntity

    class LanChannelEntity(_BWChannelEntity):
        lan_global_chat = True

        def __init__(self):
            super(LanChannelEntity, self).__init__(GLOBAL_CHAT_TYPE, None)

        def getID(self):
            return GLOBAL_CHANNEL_ID

        def getName(self):
            return GLOBAL_TITLE

        def getFullName(self):
            return GLOBAL_TITLE

        def getMembers(self):
            return [BWMemberEntity(dbid, name) for dbid, name in global_members()]

        def hasMember(self, memberID):
            return any(dbid == memberID for dbid, _ in global_members())

    class LanChannelController(LobbyChannelController):

        def _getChat(self):
            return GLOBAL_CHAT

    found = _state['global_classes'] = (LanChannelEntity, LanChannelController)
    return found


def hook_global_chat():
    from messenger.gui.Scaleform.channels.bw_chat2.factories import LobbyControllersFactory
    previous = raw(LobbyControllersFactory, 'factory')
    if _hooked(previous):
        return True

    def factory(self, channel):
        if getattr(channel, GLOBAL_FLAG, False):
            return global_classes()[1](channel)
        return previous(self, channel)

    LobbyControllersFactory.factory = _mark(factory)
    return True


def channels_storage():
    from messenger.storage import storage_getter

    class Holder(object):

        @storage_getter('channels')
        def channels(self):
            return None

    return Holder().channels


def lobby_controllers():
    from messenger import MessengerEntry
    from messenger.m_constants import MESSENGER_SCOPE
    entry = MessengerEntry.g_instance.gui.getEntry(MESSENGER_SCOPE.LOBBY)
    return getattr(entry, 'channelsCtrl', None)


def global_filters():
    try:
        from messenger import MessengerEntry
        return getattr(MessengerEntry.g_instance, '_MessengerEntry__msgFiltersChain', None)
    except Exception:
        return None


def global_escape(dbid, text):
    chain = global_filters()
    if chain is not None:
        try:
            return chain.chainIn(dbid, text)
        except Exception as error:
            log('LAN chat filters skipped: %r' % (error,))
    return text.replace(u'&', u'&amp;').replace(u'<', u'&lt;').replace(u'>', u'&gt;')


def global_reset_flood(rows):
    chain = global_filters()
    if chain is None:
        return
    for dbid in set(chat_dbid(row) for row in rows):
        try:
            chain.reset(dbid)
        except Exception:
            return


def global_message(row):
    from messenger.proto.bw_chat2.wrappers import UnitMessageVO
    dbid = chat_dbid(row)
    text = global_escape(dbid, row['text'])
    if not text:
        return None
    try:
        user = users_storage().getUser(dbid)
        if user is not None and user.isIgnored():
            return None
    except Exception:
        pass
    return UnitMessageVO(floatArg1=chat_stamp(row['at']), int64Arg1=dbid, strArg1=text, strArg2=row['name'])


def global_show(entity):
    from messenger.proto.events import g_messengerEvents
    rows = [row for row in _state['global_log'] if not _state['global_primed'] or row['n'] > _state['global_shown']]
    if not _state['global_primed']:
        global_reset_flood(rows)
    messages = [message for message in (global_message(row) for row in rows) if message is not None]
    if not _state['global_primed']:
        _state['global_primed'] = True
        g_messengerEvents.channels.onHistoryReceived(messages, entity)
    else:
        for message in messages:
            g_messengerEvents.channels.onMessageReceived(message, entity)
    if rows:
        _state['global_shown'] = rows[-1]['n']
    return len(messages)


def global_open():
    storage = channels_storage()
    controllers = lobby_controllers()
    if storage is None or controllers is None:
        return False
    from messenger.proto.events import g_messengerEvents
    entity = _state['global_entity']
    if entity is None or storage.getChannel(entity) is None:
        if entity is not None:
            g_messengerEvents.channels.onChannelDestroyed(entity)
        entity = global_classes()[0]()
        found = storage.getChannel(entity)
        if found is not None:
            entity = found
        else:
            storage.addChannel(entity)
        _state['global_entity'] = entity
        _state['global_primed'] = False
        _state['global_shown'] = 0
        log('LAN chat channel %s added' % entity.getClientID())
    if controllers.getController(entity.getClientID()) is None:
        g_messengerEvents.channels.onChannelInited(entity)
        if controllers.getController(entity.getClientID()) is None:
            if not _state['told'].get('global_controller'):
                _state['told']['global_controller'] = time.time()
                log('LAN chat has no lobby controller')
            return False
    global_show(entity)
    return True


def global_close():
    entity = _state['global_entity']
    _state['global_entity'] = None
    _state['global_primed'] = False
    _state['global_shown'] = 0
    if entity is None:
        return False
    from messenger.proto.events import g_messengerEvents
    storage = channels_storage()
    if storage is not None and storage.getChannel(entity) is not None:
        storage.removeChannel(entity, clear=False)
    g_messengerEvents.channels.onChannelDestroyed(entity)
    entity.clear()
    log('LAN chat channel removed')
    return True


def global_send(text):
    text = chat_text(text)
    if not text.strip():
        return False
    if not online() or not _state['global_ready']:
        tell_once('global_offline', 3.0)
        return False
    _state['global_seq'] += 1
    seq = _state['global_seq']
    if not send({'type': 'global_chat', 'seq': seq, 'text': text}):
        tell_once('global_offline', 3.0)
        return False
    _state['global_sent'] = time.time()
    _state['global_pending'][seq] = _state['global_sent']
    return True


def expire_global(now, everything=False):
    pending = _state['global_pending']
    for seq, stamp in list(pending.items()):
        if everything or now - stamp > GLOBAL_ACK_SECONDS:
            del pending[seq]
            tell_once('global_lost', 3.0)


def global_wanted():
    if not online():
        return None
    return _state['link_id'] or None


def sync_global_chat(now=None):
    now = time.time() if now is None else now
    wanted = global_wanted()
    if wanted != _state['global_for']:
        _state['global_for'] = wanted
        _state['global_log'] = []
        _state['global_ready'] = False
        _state['global_asked'] = 0.0
        _state['global_primed'] = False
        _state['global_shown'] = 0
        if _state['global_pending']:
            expire_global(now, True)
    if wanted is not None and not _state['global_ready'] and now - _state['global_asked'] > GLOBAL_ASK_SECONDS:
        if send({'type': 'global_chat_history'}):
            _state['global_asked'] = now
    expire_global(now)
    if in_battle():
        return False
    if wanted is None or not _state['global_ready']:
        if _state['global_entity'] is not None:
            global_close()
        return False
    return global_open()


def tick_global_chat():
    try:
        hook_global_chat()
        sync_global_chat()
    except Exception as error:
        if not _state['told'].get('global_sync'):
            _state['told']['global_sync'] = time.time()
            log('LAN chat not synced: %r' % (error,))


def global_rows(rows):
    return [chat_row(row) for row in rows or () if isinstance(row, dict) and row.get('n') is not None]


def on_global_chat(message):
    if _state['global_for'] is None or not _state['global_ready']:
        return
    row = chat_row(message)
    if row['n'] is None or any(old['n'] == row['n'] for old in _state['global_log']):
        return
    _state['global_log'].append(row)
    del _state['global_log'][:-GLOBAL_HISTORY]
    entity = _state['global_entity']
    if entity is not None and not in_battle():
        global_show(entity)


def on_global_chat_history(message):
    if _state['global_for'] is None:
        return
    known = set(row['n'] for row in _state['global_log'])
    merged = _state['global_log'] + [row for row in global_rows(message.get('messages')) if row['n'] not in known]
    merged.sort(key=lambda row: row['n'])
    _state['global_log'] = merged[-GLOBAL_HISTORY:]
    _state['global_ready'] = True
    sync_global_chat()


def on_global_chat_ack(message):
    stamp = _state['global_pending'].pop(message.get('seq'), None)
    if stamp is not None and not message.get('ok'):
        code = message.get('code') or 'refused'
        tell('global_refused', 'Warning', reason=GLOBAL_REASONS.get(code, code))


HANDLERS = {
    'welcome': on_welcome, 'presence': on_presence, 'platoon': on_platoon, 'invite': on_invite,
    'invited': on_invited, 'notice': on_notice, 'error': on_error, 'join_room': on_join_room,
    'leave_room': on_leave_room, 'battle_platoons': on_battle_platoons, 'ground_order': on_ground_order, '_closed': on_closed,
    'chat': on_chat, 'chat_history': on_chat_history, 'chat_ack': on_chat_ack, 'room_lobby': on_room_lobby,
    'global_chat': on_global_chat, 'global_chat_history': on_global_chat_history,
    'global_chat_ack': on_global_chat_ack,
}


def drain():
    found = channel()
    if found is None:
        return 0
    count = 0
    while found.inbox and count < 64:
        message = found.inbox.popleft()
        count += 1
        handler = HANDLERS.get(message.get('type'))
        if handler is None:
            continue
        try:
            handler(message)
        except Exception as error:
            log('%s not handled: %r' % (message.get('type'), error))
    return count


def ensure_hooks():
    for hook in (hook_unit_manager, hook_header, hook_squad_view, hook_contacts, hook_runtime, hook_invitations,
                 hook_ground, hook_ground_key, hook_session, hook_chat, hook_room, hook_spg):
        try:
            hook()
        except Exception as error:
            key = 'hook:' + hook.__name__
            if key not in _state['told']:
                _state['told'][key] = time.time()
                log('%s not active: %r' % (hook.__name__, error))


def ensure_channel():
    if _state['channel'] is not None or session() is None:
        return
    host, port, name, key = endpoint()
    found = Channel((host, port))
    _state['channel'] = found
    found.start({'type': 'hello', 'role': ROLE, 'version': VERSION, 'name': name, 'account_key': key,
                 'vehicle': (current_vehicle() or {}).get('name', '')})


def watch_account():
    manager = unit_manager()
    if manager is None or manager is _state['unit_mgr']:
        return
    _state['unit_mgr'] = manager
    _state['unit'] = None
    if _state['platoon'] is not None:
        publish_unit()


def tick():
    import BigWorld
    _state['callback'] = BigWorld.callback(POLL_SECONDS, tick)
    try:
        if is_worker() or session() is None:
            return
        ensure_channel()
        ensure_hooks()
        drain()
        watch_account()
        apply_marks()
        check_return()
        try:
            watch_lobby(time.time())
        except Exception as error:
            if not _state['told'].get('lobby_watch'):
                _state['told']['lobby_watch'] = time.time()
                log('last LAN room settings not watched: %r' % (error,))
        try:
            sync_chat()
        except Exception as error:
            if not _state['told'].get('chat_sync'):
                _state['told']['chat_sync'] = time.time()
                log('platoon chat not synced: %r' % (error,))
        tick_global_chat()
        try:
            sync_room_tank(time.time())
        except Exception as error:
            if not _state['told'].get('room_tank'):
                _state['told']['room_tank'] = time.time()
                log('garage tank not sent to the LAN room: %r' % (error,))
        if online():
            send_vehicle()
            now = time.time()
            if now - _state['last_ping'] > PING_SECONDS:
                _state['last_ping'] = now
                send({'type': 'ping'})
            pending = _state['pending']
            if pending is not None and now - pending[2] > CREATE_SECONDS:
                settle_pending(False)
    except Exception as error:
        log('tick failed: %r' % (error,))


def install():
    if _state['installed']:
        return
    import BigWorld
    _state['installed'] = True
    _state['callback'] = BigWorld.callback(POLL_SECONDS, tick)
    log('friends list and platoons for the LAN server are loaded')


def init():
    try:
        install()
    except Exception as error:
        log('not active: %s' % error)


def fini():
    found = _state['channel']
    if found is not None:
        found.stop()
