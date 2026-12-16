import imp
import io
import os
import random
import shutil
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
PACK = os.path.dirname(HERE)
SOURCE = os.path.join(PACK, 'addon', 'mod_offline_lan_0922_player_name.py')
COMPILED = os.path.join(PACK, 'payload', 'res_mods', '0.9.22.0.1', 'scripts', 'client', 'gui', 'mods',
                        'mod_offline_lan_0922_player_name.pyc')
STOCK_SCRIPTS = os.path.join(os.path.dirname(PACK), '_friends_platoons', 'build', 'stock_scripts', 'client')
_failures = []


def check(condition, text):
    print('%s  %s' % ('ok  ' if condition else 'FAIL', text))
    if not condition:
        _failures.append(text)


def load(compiled):
    name = 'player_name_under_test_%d' % random.randint(0, 10 ** 9)
    if compiled:
        return imp.load_compiled(name, COMPILED)
    return imp.load_source(name, SOURCE)


def stub_targets(module, skip=(), only=None):
    made = {}
    for module_name, class_name, method in module.TARGETS:
        if only is not None and module_name not in only:
            continue
        if module_name in skip:
            sys.modules.pop(module_name, None)
            continue
        sent = []

        def setter(self, data, *args, **kwargs):
            self.sent.append(data)
            return 'sent'

        owner = type(class_name, (object,), {method: setter, 'sent': sent})
        parts = module_name.split('.')
        for index in range(1, len(parts)):
            parent = '.'.join(parts[:index])
            if parent not in sys.modules:
                package = types.ModuleType(parent)
                package.__path__ = []
                sys.modules[parent] = package
        stub = types.ModuleType(module_name)
        setattr(stub, class_name, owner)
        sys.modules[module_name] = stub
        made[class_name] = owner
    return made


def clear_targets(module):
    for module_name, unused_class, unused_method in module.TARGETS:
        sys.modules.pop(module_name, None)
    sys.modules.pop(module.BOOTSTRAP, None)


def set_bootstrap(module, config):
    stub = types.ModuleType(module.BOOTSTRAP)
    stub._config = config
    sys.modules[module.BOOTSTRAP] = stub


def stock_reads_player_name():
    import marshal
    wanted = (('gui/Scaleform/daapi/view/lobby/header/LobbyHeader.pyc', '__setClanInfo', 'as_nameResponseS'),
              ('gui/Scaleform/daapi/view/lobby/header/AccountPopover.pyc', '__syncUserInfo', 'as_setDataS'),
              ('gui/Scaleform/daapi/view/lobby/BadgesPage.pyc', '_populate', 'as_setStaticDataS'),
              ('gui/Scaleform/daapi/view/lobby/profile/ProfileSummary.pyc', '__updateUserInfo', 'as_setUserDataS'))
    found = []

    def find(code, name):
        for const in code.co_consts:
            if isinstance(const, types.CodeType):
                if const.co_name == name:
                    return const
                inner = find(const, name)
                if inner is not None:
                    return inner
        return None

    for rel, function, setter in wanted:
        path = os.path.join(STOCK_SCRIPTS, rel)
        if not os.path.isfile(path):
            return None
        code = find(marshal.loads(open(path, 'rb').read()[8:]), function)
        found.append(code is not None and setter in code.co_names)
    return found


def run(module, label):
    print('-- %s' % label)
    clear_targets(module)
    folder = tempfile.mkdtemp()
    try:
        path = os.path.join(folder, 'config.json')
        with io.open(path, 'w', encoding='utf-8-sig') as handle:
            handle.write(u'{"name": "Dripy", "host": "127.0.0.1"}')
        module.CONFIG = path
        check(module.display_name() == u'Dripy', '%s: without the offline mod loaded the name comes from config.json'
              % label)
        set_bootstrap(module, {'name': u'Anna \u010cech'})
        check(module.display_name() == u'Anna \u010cech', '%s: the loaded offline mod config wins' % label)
        set_bootstrap(module, {'name': 'offline_account'})
        module._state['file'] = None
        module.CONFIG = os.path.join(folder, 'missing.json')
        check(module.display_name() is None, '%s: a name equal to the account name changes nothing' % label)
        set_bootstrap(module, {'name': '   '})
        check(module.display_name() is None, '%s: a blank name changes nothing' % label)
        set_bootstrap(module, {})
        check(module.display_name() is None, '%s: no name anywhere changes nothing' % label)

        header = {'userVO': {'fullName': 'offline_account', 'userName': 'offline_account', 'clanAbbrev': None},
                  'isTeamKiller': False, 'tooltip': '#tooltips:header/account', 'boosterText': None}
        swapped = module.swap(header, u'Dripy')
        check(swapped['userVO'] == {'fullName': u'Dripy', 'userName': u'Dripy', 'clanAbbrev': None},
              '%s: header name and full name swapped' % label)
        check(swapped['tooltip'] == '#tooltips:header/account' and swapped['isTeamKiller'] is False,
              '%s: the other header fields stay' % label)
        text = module.put('Profil \xc4\x8d: offline_account', u'Dr\u010dipy')
        check(text == 'Profil \xc4\x8d: Dr\xc4\x8dipy' and isinstance(text, str),
              '%s: a byte string with UTF-8 gets the name as UTF-8' % label)
        text = module.put(u'Profile: offline_account', 'Dripy')
        check(text == u'Profile: Dripy' and isinstance(text, unicode), '%s: a unicode string stays unicode' % label)
        text = module.put('<font face="$TitleFont">offline_account</font>', u'A<b>&')
        check(text == '<font face="$TitleFont">A&lt;b&gt;&amp;</font>', '%s: styled text gets the name escaped' % label)
        check(module.put('offline_account', u'A<b>') == 'A<b>', '%s: plain text keeps the name as it is' % label)
        nested = module.swap({'rows': [('offline_account', 1), ['x', 'offline_account [ABC]']]}, u'Dripy')
        check(nested == {'rows': [(u'Dripy', 1), ['x', u'Dripy [ABC]']]}, '%s: lists and tuples inside' % label)
        check(module.swap('someone_else', u'Dripy') == 'someone_else', '%s: other names untouched' % label)

        made = stub_targets(module, skip=('gui.Scaleform.daapi.view.lobby.BadgesPage',))
        try:
            module.install()
            check(False, '%s: a lobby module that is not there yet is retried' % label)
        except RuntimeError:
            check(True, '%s: a lobby module that is not there yet is retried' % label)
        check(len(module._state['hooked']) == 3, '%s: the other three are hooked meanwhile' % label)
        made.update(stub_targets(module, only=('gui.Scaleform.daapi.view.lobby.BadgesPage',)))
        module.install()
        check(len(module._state['hooked']) == 4, '%s: all four hooked once the module is there' % label)
        set_bootstrap(module, {'name': u'Dripy'})
        for module_name, class_name, method in module.TARGETS:
            owner = made[class_name]
            check(getattr(getattr(owner, method), module.MARK, False), '%s: %s.%s wrapped' % (label, class_name,
                                                                                            method))
            check(module.hook(owner, method) is False, '%s: %s.%s not wrapped twice' % (label, class_name, method))
            instance = owner()
            result = getattr(instance, method)({'userName': 'offline_account', 'other': 7})
            check(result == 'sent' and owner.sent[-1] == {'userName': u'Dripy', 'other': 7},
                  '%s: %s.%s sends the launcher name' % (label, class_name, method))
        set_bootstrap(module, {'name': 'offline_account'})
        data = {'userName': 'offline_account'}
        made['LobbyHeader']().as_nameResponseS(data)
        check(made['LobbyHeader'].sent[-1] is data and data == {'userName': 'offline_account'},
              '%s: without a launcher name the data goes through untouched' % label)
        stock = module.display_name
        module.display_name = lambda: 1 / 0
        data = {'userName': 'offline_account'}
        made['AccountPopover']().as_setDataS(data)
        module.display_name = stock
        check(made['AccountPopover'].sent[-1] is data, '%s: an error leaves the data as it was' % label)
    finally:
        clear_targets(module)
        shutil.rmtree(folder, ignore_errors=True)


def main(argv):
    stock = stock_reads_player_name()
    if stock is None:
        print('skip stock check: no stock scripts in %s' % STOCK_SCRIPTS)
    else:
        check(all(stock), 'the stock header, account menu, badges page and profile summary send the name through '
                          'the wrapped setters (%s)' % stock)
    run(load(False), 'source')
    check(os.path.isfile(COMPILED), 'the compiled add-on is in the payload')
    if os.path.isfile(COMPILED):
        run(load(True), 'compiled')
    print('ALL PASS' if not _failures else 'FAILED: %d' % len(_failures))
    return 1 if _failures else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
