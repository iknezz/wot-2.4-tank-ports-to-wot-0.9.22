import argparse
import imp
import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import types

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLE = os.path.dirname(HERE)
GAME = os.path.dirname(BUNDLE)
ADDON = os.path.join(BUNDLE, 'addon', 'mod_offline_lan_0922_friends_platoons.py')
SCRIPTS = os.path.join(BUNDLE, 'build', 'stock_scripts')
LOADTEST = os.path.join(GAME, '_wot_heat_ports', 'tools', 'loadtest')
OFFLINE_CLIENT = os.path.join(GAME, '_internal', 'servers', '0.9.22', 'src', 'res', 'scripts', 'client')
SERVER = os.path.join(HERE, 'global_chat_test_server.py')
BUILD = os.path.join(BUNDLE, 'build', 'global_chat_test')
PYTHON3 = r'C:\Users\Knez\AppData\Local\Programs\Python\Python312\python.exe'
WHOLE = [
    'PostProcessing', 'post_processing', 'AvatarInputHandler', 'Vibroeffects', 'LightFx', 'VOIP', 'WebBrowser',
    'CombatEquipmentManager', 'Vehicle', 'VehicleEffects', 'ProjectileMover', 'TriggersManager', 'MapActivities',
    'FlockManager', 'vehicle_systems', 'AreaDestructibles', 'DestructiblesCache', 'BattleReplay', 'SoundGroups',
    'MusicControllerWWISE', 'Avatar', 'AvatarPositionControl', 'DetachedTurret', 'ClientArena', 'physics_shared',
    'Weather', 'helpers.EffectsList', 'helpers.bound_effects', 'helpers.trajectory_drawer',
    'gui.ClientHangarSpace', 'VehicleStickers', 'CustomEffect', 'CustomEffectManager', 'AuxiliaryFx', 'FX',
    'Flock', 'OfflineMapCreator', 'battleground', 'AimSound', 'GasAttack', 'TmpConsoleCmds']
ENV = {'callbacks': [], 'told': [], 'i18n': [], 'checks': [], 'player': None, 'events': [], 'loads': []}


def say(text):
    sys.stdout.write(text + '\n')
    sys.stdout.flush()


def check(label, condition, detail=''):
    ENV['checks'].append((label, bool(condition)))
    say('%s  %s%s' % ('PASS' if condition else 'FAIL', label, ('  [%s]' % (detail,)) if detail != '' else ''))
    return bool(condition)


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


class Passthrough(object):

    def __getattr__(self, name):
        return lambda *args: args[-1] if args else None


class Account(object):
    databaseID = 1
    name = 'Anna'


class Avatar(object):
    databaseID = 1
    name = 'Anna'
    playerVehicleID = 101

    def __init__(self):
        self.arena = type('Arena', (), {'vehicles': {101: {'name': 'Anna', 'accountDBID': 1}}})()


class Session(object):

    def __init__(self, port):
        self._config = {'host': '127.0.0.1', 'port': port, 'name': 'Anna'}
        self._postbattle_store = type('Store', (), {'account_key': 'key-Anna'})()
        self.state = 'ready_to_join'
        self.client = None

    def _rejoin_room(self, user_requested=True):
        return True


class Server(object):

    def __init__(self, port=0, stock=False):
        command = [ENV['python3'], '-B', SERVER, '--port', str(port)] + (['--stock'] if stock else [])
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.replies = []
        self.lines = []
        self.thread = threading.Thread(target=self.read)
        self.thread.daemon = True
        self.thread.start()
        hello = self.wait()
        self.port = hello['port']
        self.global_chat = hello['global_chat']

    def read(self):
        for line in iter(self.process.stdout.readline, ''):
            if line.startswith('@@'):
                self.replies.append(json.loads(line[2:]))
            else:
                self.lines.append(line.rstrip())

    def wait(self, seconds=30.0):
        deadline = time.time() + seconds
        while not self.replies:
            if time.time() > deadline or self.process.poll() is not None:
                raise AssertionError('test server did not answer: %r' % (self.lines,))
            time.sleep(0.05)
        return self.replies.pop(0)

    def ask(self, **command):
        self.process.stdin.write(json.dumps(command) + '\n')
        self.process.stdin.flush()
        return self.wait()

    def close(self):
        try:
            self.ask(cmd='quit')
            self.process.wait()
        except Exception:
            self.process.kill()


class Peer(object):

    def __init__(self, port, name):
        self.sock = socket.create_connection(('127.0.0.1', port), 5.0)
        self.buffer = ''
        self.seen = []
        self.send({'type': 'hello', 'role': 'friends_platoons', 'name': name, 'account_key': 'key-' + name,
                   'vehicle': ''})
        self.id = self.expect('welcome')['id']

    def send(self, message):
        self.sock.sendall(json.dumps(message) + '\n')

    def expect(self, kind, check_=None, seconds=8.0):
        deadline = time.time() + seconds
        while True:
            for index, message in enumerate(self.seen):
                if message.get('type') == kind and (check_ is None or check_(message)):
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

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


def pump(seconds=0.3, until=None):
    module = ENV.get('addon')
    deadline = time.time() + seconds
    while True:
        pending = ENV['callbacks']
        ENV['callbacks'] = []
        for function in pending:
            function()
        if module is not None:
            module.ensure_channel()
            module.drain()
            module.tick_global_chat()
        if until is not None and until():
            return True
        if time.time() > deadline:
            return until is None
        time.sleep(0.05)


def prepare(python3):
    ENV['python3'] = python3
    sys.path.insert(0, LOADTEST)
    import check_load
    import fake_resmgr
    for folder in ('empty_res_mods', 'prefs'):
        if not os.path.isdir(os.path.join(BUILD, folder)):
            os.makedirs(os.path.join(BUILD, folder))
    fake_resmgr.VFS = fake_resmgr.Vfs(GAME, os.path.join(BUILD, 'empty_res_mods'), os.path.join(BUILD, 'vfs.cache'))
    stock_bigworld = check_load.make_bigworld

    def make_bigworld():
        module = stock_bigworld()
        module.wg_getPreferencesFilePath = lambda *a: os.path.join(BUILD, 'prefs', 'preferences.xml')
        module.callback = lambda delay, function: ENV['callbacks'].append(function) or len(ENV['callbacks'])
        module.player = lambda: ENV['player']
        module.time = time.time
        module.WGSpamFilter = Passthrough
        module.WGOLFilter = Passthrough
        return module

    check_load.STUBS['BigWorld'] = make_bigworld
    sys.meta_path.insert(0, check_load.Finder())
    sys.meta_path.insert(0, Whole(check_load.MockModule))
    for part in ('client', 'client_common', 'common'):
        sys.path.insert(0, os.path.join(SCRIPTS, part))
    sys.path.append(OFFLINE_CLIENT)
    import nations
    import items
    items._g_itemTypes = items._readItemTypes()
    from items import stun
    stun.init()
    from items import vehicles
    vehicles.init(False, None)
    from Event import Event
    from helpers import dependency
    from skeletons.gui.lobby_context import ILobbyContext
    from skeletons.account_helpers.settings_core import ISettingsCore

    class LobbyContext(object):

        def getPlayerFullName(self, pName, clanInfo=None, clanAbbrev=None, regionCode=None, pDBID=None):
            return pName if isinstance(pName, unicode) else unicode(pName, 'utf-8', 'ignore')

        def getRegionCode(self, dbID):
            return None

    class SettingsCore(object):

        def __init__(self):
            self.onSettingsChanged = Event()

        def getSetting(self, name):
            return None

    def config(manager):
        manager.addInstance(ILobbyContext, LobbyContext())
        manager.addInstance(ISettingsCore, SettingsCore())

    dependency.configure(config)
    from messenger import MessengerEntry, g_settings
    from messenger.m_constants import MESSENGER_SCOPE
    entry = MessengerEntry.g_instance
    g_settings.init()
    entry.gui.init()
    entry._MessengerEntry__msgFiltersChain.init()
    entry._MessengerEntry__protoPlugins.init()
    entry.gui.switch(MESSENGER_SCOPE.LOBBY)
    ENV['messenger'] = entry
    ENV['lobby'] = entry.gui.getEntry(MESSENGER_SCOPE.LOBBY)
    ENV['player'] = Account()
    from gui.shared import g_eventBus, EVENT_BUS_SCOPE
    from messenger.gui.Scaleform.view.lobby import MESSENGER_VIEW_ALIAS

    def loaded(event):
        ENV['loads'].append(event)

    ENV['loaded'] = loaded
    g_eventBus.addListener(MESSENGER_VIEW_ALIAS.LOBBY_CHANNEL_WINDOW, loaded, scope=EVENT_BUS_SCOPE.LOBBY)
    from gui import SystemMessages
    SystemMessages.pushI18nMessage = lambda key, *args, **kwargs: ENV['i18n'].append(key)
    from messenger.proto.events import g_messengerEvents
    g_messengerEvents.channels.onMessageReceived += lambda message, channel: ENV['events'].append(
        ('message', message, channel))
    g_messengerEvents.channels.onHistoryReceived += lambda history, channel: ENV['events'].append(
        ('history', list(history), channel))


def load_addon(port):
    boot = types.ModuleType('gui.mods.offline_lan_0922.bootstrap')
    boot._client_mode = None
    boot._session = Session(port)
    boot._config = boot._session._config
    sys.modules['gui.mods.offline_lan_0922.bootstrap'] = boot
    module = imp.load_source('mod_offline_lan_0922_friends_platoons', ADDON)
    module.tell = lambda key, kind='Information', **fields: ENV['told'].append((key, fields))
    ENV['addon'] = module
    return module


class FlashRecorder(object):

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)

        def record(*args):
            self.calls.append((name, args))
            if name == 'as_getMembersDP':
                return FlashRecorder()
            return None

        return record

    def lines(self):
        return [args[0] for name, args in self.calls if name == 'as_addMessage']


def daapi(view):
    recorder = FlashRecorder()
    owner = type(view)
    view.__class__ = type(owner.__name__, (owner,), {'flashObject': recorder, '_isDAAPIInited': lambda self: True,
                                                     '__module__': owner.__module__})
    return recorder


def carousel_item(cid):
    handler = ENV['lobby']._LobbyEntry__carouselHandler
    for item in handler._ChannelsCarouselHandler__channelsDP.collection:
        if item['clientID'] == cid:
            return item
    return None


def messages_since(mark):
    return [event for event in ENV['events'][mark:] if event[0] == 'message']


def run():
    module = ENV['addon']
    lobby = ENV['lobby']
    from messenger.m_constants import PROTO_TYPE
    from messenger.gui.Scaleform.channels.bw_chat2.lobby_controllers import LobbyChannelController, UnitChannelController
    from messenger.gui.Scaleform.channels.bw_chat2.factories import LobbyControllersFactory
    from messenger.gui.Scaleform.view.lobby.LobbyChannelWindow import LobbyChannelWindow
    from messenger.gui.Scaleform.view.lobby.ChannelComponent import ChannelComponent
    from messenger.gui.Scaleform.view.lobby import MESSENGER_VIEW_ALIAS
    from messenger.gui.Scaleform.data.MembersDataProvider import MembersDataProvider
    from messenger.proto.bw_chat2.entities import BWUnitChannelEntity
    from constants import PREBATTLE_TYPE

    say('--- 1. link online, LAN chat channel registered the stock way')
    check('add-on link online and history received', pump(10.0, lambda: module.online() and
                                                            module._state['global_entity'] is not None))
    entity = module._state['global_entity']
    cid = entity.getClientID()
    storage = module.channels_storage()
    check('entity sits in the stock ChannelsStorage', storage.getChannel(entity) is entity,
          'clientID=%r protoType=%r name=%r' % (cid, entity.getProtoType(), entity.getFullName()))
    check('proto type is BW_CHAT2, client ID generated by channel_num_gen', entity.getProtoType() == PROTO_TYPE.BW_CHAT2
          and cid > 0)
    controller = lobby.channelsCtrl.getController(cid)
    check('LobbyControllers made our controller through the hooked bw_chat2 factory',
          isinstance(controller, LobbyChannelController) and type(controller).__name__ == 'LanChannelController',
          type(controller).__mro__[1].__module__ + '.' + type(controller).__mro__[1].__name__)
    check('factory hook leaves stock unit channels alone', type(LobbyControllersFactory().factory(
        BWUnitChannelEntity(None, PREBATTLE_TYPE.SQUAD))) is UnitChannelController)
    handler = lobby._LobbyEntry__carouselHandler
    item = carousel_item(cid)
    check('carousel handler got LOBBY_CHANNEL_CTRL_INITED and added the item', item is not None and
          cid in handler._ChannelsCarouselHandler__handlers, item and dict((k, item[k]) for k in
                                                                         ('label', 'canClose', 'isNotified', 'order')))
    del ENV['loads'][:]
    handler._ChannelsCarouselHandler__handlers[cid][1]()
    check('carousel open handler loads LOBBY_CHANNEL_WINDOW for our clientID', len(ENV['loads']) == 1 and
          ENV['loads'][0].ctx == {'clientID': cid}, ENV['loads'] and (ENV['loads'][0].eventType, ENV['loads'][0].ctx))

    say('--- 2. stock LobbyChannelWindow + ChannelComponent on our controller')
    window = None
    try:
        window = LobbyChannelWindow({'clientID': cid})
        window_flash = daapi(window)
        window._populate()
        check('LobbyChannelWindow found the controller and populated', window._controller is controller,
              [(name, args) for name, args in window_flash.calls][:6])
    except Exception:
        check('LobbyChannelWindow found the controller and populated', False, traceback.format_exc().splitlines()[-1])
        traceback.print_exc(file=sys.stdout)
    component = ChannelComponent()
    flash = daapi(component)
    if window is not None:
        window._onRegisterFlashComponent(component, MESSENGER_VIEW_ALIAS.CHANNEL_COMPONENT)
    else:
        controller.setView(component)
    check('ChannelComponent attached: controller activated, joined', controller._activated and
          ('as_setJoined', (True,)) in flash.calls and component.isJoined())
    check('component history and max length come from stock code', component.getHistory() == '' and
          component.getMessageMaxLength() > 0, 'maxLength=%r' % (component.getMessageMaxLength(),))
    members = controller._membersDP
    if members is None:
        members = MembersDataProvider()
        members.setFlashObject(FlashRecorder())
        controller.setMembersDP(members)
    names = sorted(row['userName'] for row in members.collection)
    check('members list built by the stock MembersDataProvider from presence', names == [u'Anna', u'Boris'], names)

    say('--- 3. sending from the stock component goes through our _getChat().broadcast to the server')
    boris = ENV['boris']
    mark = len(ENV['events'])
    sent = component.sendMessage(u'Hello LAN \u00e9')
    heard = boris.expect('global_chat', lambda m: m['name'] == 'Anna')
    check('ChannelComponent.sendMessage returned True and Boris got the row', sent is True and
          heard['text'] == u'Hello LAN \u00e9', heard)
    check('the add-on got its ack', pump(3.0, lambda: not module._state['global_pending']))
    check('own echo reached g_messengerEvents.channels.onMessageReceived', pump(3.0, lambda: messages_since(mark)))
    event = messages_since(mark)[0]
    message = event[1]
    check('echo message fields read by the formatter', event[2] is entity and
          (message.accountDBID, message.accountName, message.text) == (1, u'Anna', u'Hello LAN \u00e9') and
          abs(message.sentAt - time.time()) < 5.0,
          '%s dbid=%r name=%r text=%r sentAt=%r' % (type(message).__name__, message.accountDBID, message.accountName,
                                                    message.text, message.sentAt))
    lines = flash.lines()
    check('window component received the formatted line', len(lines) == 1 and u'Anna' in lines[0] and
          u'Hello LAN' in lines[0], lines)

    say('--- 4. incoming row from another LAN player')
    mark = len(ENV['events'])
    boris.send({'type': 'global_chat', 'seq': 1, 'text': u'<b>bold</b> hi Anna'})
    check('Boris got his ack', boris.expect('global_chat_ack')['ok'])
    check('row from Boris reached onMessageReceived', pump(3.0, lambda: messages_since(mark)))
    message = messages_since(mark)[0][1]
    friend = module.FRIEND_BASE + boris.id
    check('fields: dbid = FRIEND_BASE + link id, name, html escaped by the stock filter chain',
          (message.accountDBID, message.accountName) == (friend, u'Boris') and u'&lt;b&gt;' in message.text,
          'dbid=%r name=%r text=%r' % (message.accountDBID, message.accountName, message.text))
    lines = flash.lines()
    check('formatted with the friend template (Boris is a friend via presence)', len(lines) == 2 and
          u'Boris' in lines[1] and u'&lt;b&gt;' in lines[1], lines[-1])
    check('channel history keeps formatted lines for the window', len(controller.getHistory()) == 2 and
          component.getHistory().count(u'\n') == 1)

    say('--- 5. limits: client cooldown (stock canSendMessage) and server flood refusal')
    module._state['global_sent'] = time.time()
    del ENV['i18n'][:]
    refused = component.sendMessage(u'too soon')
    check('stock canSendMessage refuses during the cooldown and pushes the stock error', refused is False and
          len(ENV['i18n']) == 1, ENV['i18n'])
    module._state['global_sent'] = 0.0
    del ENV['told'][:]
    time.sleep(0.6)
    component.sendMessage(u'one')
    module._state['global_sent'] = 0.0
    component.sendMessage(u'two')
    check('server refused the second (too_fast) and the add-on told the player',
          pump(3.0, lambda: any(key == 'global_refused' for key, _ in ENV['told'])) and len(ENV['told']) == 1,
          ENV['told'])
    pump(0.6)
    boris.send({'type': 'global_chat', 'seq': 2, 'text': u''})
    check('server refuses an empty text', boris.expect('global_chat_ack', lambda m: m['seq'] == 2)['code'] == 'empty')

    say('--- 6. minimized window: carousel item gets notified')
    component.minimize()
    check('minimize deactivates the controller (stock)', not controller._activated)
    before = len(flash.lines())
    time.sleep(0.6)
    boris.send({'type': 'global_chat', 'seq': 3, 'text': u'are you there?'})
    check('carousel item isNotified after a message while minimized', pump(3.0, lambda: carousel_item(cid)['isNotified']))
    check('minimized view got no line, channel history did', len(flash.lines()) == before and
          controller.getHistory()[-1].find(u'are you there?') >= 0)
    if window is not None:
        window._onRegisterFlashComponent(component, MESSENGER_VIEW_ALIAS.CHANNEL_COMPONENT)

    say('--- 7. late joiner gets the history from the server')
    carl = Peer(ENV['server'].port, 'Carl')
    carl.send({'type': 'global_chat_history'})
    rows = carl.expect('global_chat_history')['messages']
    check('history reply holds the earlier rows', [row['text'] for row in rows] == [
        u'Hello LAN \u00e9', u'<b>bold</b> hi Anna', u'one', u'are you there?'], [row['text'] for row in rows])

    say('--- 8. battle: rows are kept, shown on the way back to the garage')
    ENV['player'] = Avatar()
    mark = len(ENV['events'])
    time.sleep(0.6)
    boris.send({'type': 'global_chat', 'seq': 4, 'text': u'gl hf'})
    pump(1.0)
    check('nothing pushed to the stock events in battle', not messages_since(mark) and
          module._state['global_log'][-1]['text'] == u'gl hf')
    ENV['player'] = Account()
    check('pushed when back in the lobby', pump(3.0, lambda: messages_since(mark)) and
          messages_since(mark)[0][1].text == u'gl hf')

    say('--- 9. link lost and back: channel removed, then rebuilt with the server history')
    old_entity = entity
    module.channel().close()
    check('link drop removes the channel from storage, controllers and carousel',
          pump(4.0, lambda: module._state['global_entity'] is None) and storage.getChannel(old_entity) is None and
          lobby.channelsCtrl.getController(cid) is None and carousel_item(cid) is None and
          cid not in handler._ChannelsCarouselHandler__handlers)
    mark = len(ENV['events'])
    check('reconnect re-creates the channel', pump(15.0, lambda: module._state['global_entity'] is not None))
    entity = module._state['global_entity']
    history = [event for event in ENV['events'][mark:] if event[0] == 'history']
    controller = lobby.channelsCtrl.getController(entity.getClientID())
    chain = ENV['messenger']._MessengerEntry__msgFiltersChain
    say('stock in-filters active: %s' % ([info['name'] for info in chain._FiltersChain__inFilters],))
    check('history pushed once through onHistoryReceived into the new controller', len(history) == 1 and
          history[0][2] is entity and len(controller.getHistory()) == len(module._state['global_log']),
          '%d rows, %d lines' % (len(module._state['global_log']), len(controller.getHistory())))
    check('history lines in server order', [row['text'] for row in module._state['global_log']] ==
          [u'Hello LAN \u00e9', u'<b>bold</b> hi Anna', u'one', u'are you there?', u'gl hf'] and
          all(row['text'].replace(u'<', u'&lt;').replace(u'>', u'&gt;') in line
              for row, line in zip(module._state['global_log'], controller.getHistory())))
    check('history does not blink the carousel', carousel_item(entity.getClientID())['isNotified'] is False)

    say('--- 9b. lobby entry closed for a battle and shown again (stock GUI switch): controller and item kept')
    from messenger.m_constants import MESSENGER_SCOPE
    cid = entity.getClientID()
    lobby.close(MESSENGER_SCOPE.BATTLE)
    lobby.show()
    pump(0.6)
    check('same entity, same controller, carousel item still there', module._state['global_entity'] is entity and
          lobby.channelsCtrl.getController(cid) is controller and carousel_item(cid) is not None)

    say('--- 9c. logout path (LOGIN close removes controllers, storage cleared): the tick rebuilds the channel')
    lobby.close(MESSENGER_SCOPE.LOGIN)
    storage.clear()
    check('stock LOGIN close removed our controller and carousel item', lobby.channelsCtrl.getController(cid) is None
          and carousel_item(cid) is None and storage.getChannel(entity) is None)
    lobby.show()
    check('tick added a new entity, controller and carousel item', pump(3.0, lambda: module._state['global_entity']
                                                                         is not None and module._state['global_entity']
                                                                         is not entity and carousel_item(
        module._state['global_entity'].getClientID()) is not None))
    entity = module._state['global_entity']
    controller = lobby.channelsCtrl.getController(entity.getClientID())
    check('history restored into the rebuilt channel', len(controller.getHistory()) == len(module._state['global_log']))

    say('--- 9d. link lost and back during a battle (server restarted meanwhile): history replaced, not appended')
    ENV['player'] = Avatar()
    kept = module._state['global_entity']
    module.channel().close()
    pump(1.0)
    check('in battle the channel is left alone while the link is down', module._state['global_entity'] is kept and
          storage.getChannel(kept) is kept)
    check('link back while still in battle', pump(15.0, lambda: module.online() and module._state['global_ready']))
    module._state['global_log'] = module._state['global_log'][:2]
    ENV['player'] = Account()
    pump(1.0)
    controller = lobby.channelsCtrl.getController(kept.getClientID())
    check('back in the garage the channel holds exactly the server history', module._state['global_entity'] is kept
          and len(controller.getHistory()) == 2, '%d lines' % len(controller.getHistory()))

    say('--- 10. LAN server gone: channel removed')
    carl.close()
    boris.close()
    ENV['server'].close()
    check('server stop removes the channel', pump(8.0, lambda: module._state['global_entity'] is None and
                                                  carousel_item(kept.getClientID()) is None))

    say('--- 11. server without the global chat part: no channel')
    ENV['server'] = Server(port=ENV['port'], stock=True)
    check('stock server extension answers the link', pump(15.0, module.online))
    pump(7.0)
    check('no history answer, so no channel', module._state['global_entity'] is None and
          not module._state['global_ready'])
    ENV['server'].close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--python3', default=PYTHON3)
    args = parser.parse_args()
    started = time.time()
    prepare(args.python3)
    server = Server()
    ENV['server'] = server
    ENV['port'] = server.port
    say('test server on port %d, global chat part loaded: %r' % (server.port, server.global_chat))
    module = load_addon(server.port)
    pump(10.0, module.online)
    ENV['boris'] = Peer(server.port, 'Boris')
    from messenger.proto.entities import CurrentUserEntity
    module.users_storage().addUser(CurrentUserEntity(1, name='Anna'))
    try:
        run()
    except Exception:
        check('test run finished without an exception', False, traceback.format_exc().splitlines()[-1])
        traceback.print_exc(file=sys.stdout)
    finally:
        found = module._state['channel']
        if found is not None:
            found.stop()
        if ENV['server'].process.poll() is None:
            ENV['server'].close()
    failed = [label for label, ok in ENV['checks'] if not ok]
    say('--- %d checks, %d failed, %.1f s' % (len(ENV['checks']), len(failed), time.time() - started))
    say('add-on log lines are above, prefixed with [Friends and Platoons]')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
