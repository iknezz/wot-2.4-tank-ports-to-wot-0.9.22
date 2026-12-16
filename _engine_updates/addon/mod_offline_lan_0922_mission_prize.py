import binascii
import hashlib
import sys
import types

TAG = '[Mission Prize] '
MODULE = 'gui.mods.offline_lan_0922.vehicle_rentals'
EXPECTED = '84d09fdb'
MARK = '_mission_prize_stable'
RETRIES = 120
_state = {'installed': False, 'tries': 0, 'previous': None}


def log(text):
    try:
        sys.stdout.write(TAG + text + '\n')
    except Exception:
        pass


def fingerprint(function):
    function = getattr(function, '__func__', function)
    code = getattr(function, 'func_code', None)
    if code is None:
        return None
    value = [0]

    def feed(text):
        value[0] = binascii.crc32(text, value[0])

    def walk(item):
        feed(item.co_code)
        feed(repr((item.co_argcount, item.co_flags & 0x0c, item.co_names, item.co_varnames, item.co_freevars)))
        for const in item.co_consts:
            if isinstance(const, types.CodeType):
                walk(const)
            else:
                feed(repr(const))

    walk(code)
    return '%08x' % (value[0] & 0xffffffff)


def rank(seed, entry):
    text = '%s|%s' % (seed, entry['name'])
    if isinstance(text, unicode):
        text = text.encode('utf-8')
    return hashlib.sha256(text).hexdigest()


def make_choose(module):

    def choose(pool, records, days, now, seed):
        by_cd = dict((int(row['vehicleTypeCompactDescr']), row) for row in records)
        missing, rented = [], []
        for entry in pool:
            owned = by_cd.get(entry['cd'])
            rent = owned.get('rent') if owned is not None else None
            if owned is None or (rent and (int(rent[1]) <= now or not days)):
                missing.append(entry)
            elif rent:
                rented.append(entry)
        candidates = missing or rented or pool
        if not candidates:
            raise ValueError('No audited vehicle exists for this rental tier')
        selected = min(candidates, key=lambda row: rank(seed, row))
        owned = by_cd.get(selected['cd'])
        if not missing and not rented:
            return dict(kind='compensation', vehicle=selected['name'],
                        vehicle_type=selected['cd'], credits=module.compensation(selected['gold'], days))
        if not days:
            return dict(kind='vehicle', vehicle=selected['name'], vehicle_type=selected['cd'])
        previous = int(owned['rent'][1]) if owned and owned.get('rent') else 0
        return dict(kind='rental', vehicle=selected['name'], vehicle_type=selected['cd'],
                    days=int(days), expiry=max(now, previous) + int(days) * module.DAY,
                    extended=previous > now)

    setattr(choose, MARK, True)
    return choose


def install(module=None):
    if _state['installed']:
        return True
    if module is None:
        module = __import__(MODULE, fromlist=['choose'])
    current = getattr(module, 'choose')
    if getattr(current, MARK, False):
        _state['installed'] = True
        return True
    found = fingerprint(current)
    if found != EXPECTED:
        _state['installed'] = True
        log('not active: the offline mod\'s prize choice changed (checksum %s, expected %s), its own code stays'
            % (found, EXPECTED))
        return False
    _state['previous'] = current
    module.choose = make_choose(module)
    _state['installed'] = True
    log('mission prize tanks stay the same for the whole mission period')
    return True


def restore(module=None):
    if module is None:
        module = __import__(MODULE, fromlist=['choose'])
    if _state['previous'] is not None:
        module.choose = _state['previous']
    _state['previous'] = None
    _state['installed'] = False


def retry():
    _state['tries'] += 1
    try:
        install()
    except Exception as error:
        if _state['tries'] >= RETRIES:
            log('not active: %r' % (error,))
            return
        try:
            import BigWorld
            BigWorld.callback(1.0, retry)
        except Exception:
            log('not active: %r' % (error,))


def init():
    retry()


def fini():
    pass
