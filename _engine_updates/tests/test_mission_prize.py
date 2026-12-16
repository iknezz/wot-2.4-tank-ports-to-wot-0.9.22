import imp
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PACK = os.path.dirname(HERE)
SOURCE = os.path.join(PACK, 'addon', 'mod_offline_lan_0922_mission_prize.py')
COMPILED = os.path.join(PACK, 'payload', 'res_mods', '0.9.22.0.1', 'scripts', 'client', 'gui', 'mods',
                        'mod_offline_lan_0922_mission_prize.pyc')
DAY = 86400
START = 1796083200
SEED = 'mission:%d:vehicle_normal_month' % START
_failures = []


def check(condition, text):
    print('%s  %s' % ('ok  ' if condition else 'FAIL', text))
    if not condition:
        _failures.append(text)


def client_root(argv):
    if '--client' in argv:
        return argv[argv.index('--client') + 1]
    return os.path.join(os.path.dirname(PACK), '_internal', 'servers', '0.9.22', 'src', 'res', 'scripts', 'client')


def load_rentals(client):
    path = os.path.join(client, 'gui', 'mods', 'offline_lan_0922', 'vehicle_rentals.py')
    return imp.load_source('rentals_under_test_%d' % random.randint(0, 10 ** 9), path)


def load_addon():
    return imp.load_source('mission_prize_under_test_%d' % random.randint(0, 10 ** 9), SOURCE)


def make_pool(count):
    return [dict(name='nation:T%03d' % index, cd=1000 + index, gold=1000 + 10 * index) for index in range(count)]


class Account(object):

    def __init__(self, pool, owned_share, rng):
        self.pool = pool
        self.records = {}
        for entry in pool:
            if rng.random() < owned_share:
                self.records[entry['cd']] = {'vehicleTypeCompactDescr': entry['cd']}

    def rows(self):
        return [dict(row) for row in self.records.values()]

    def rent(self, entry, until):
        row = self.records.get(entry['cd'])
        if row is None:
            self.records[entry['cd']] = {'vehicleTypeCompactDescr': entry['cd'], 'rent': [{}, until, 0, 0]}
        elif row.get('rent'):
            row['rent'] = [{}, max(int(row['rent'][1]), until), 0, 0]

    def buy(self, entry):
        self.records[entry['cd']] = {'vehicleTypeCompactDescr': entry['cd']}


def month(choose, rng_seed, avoid_prize):
    rng = random.Random(rng_seed)
    pool = make_pool(60)
    account = Account(pool, 0.3, rng)
    shown = []
    for day in range(30):
        now = START + day * DAY + 3600
        prize = choose(pool, account.rows(), 0, now, SEED)
        shown.append(prize['vehicle'])
        daily = choose(pool, account.rows(), 3, now, 'daily:%d' % day)
        account.rent(pool[[entry['name'] for entry in pool].index(daily['vehicle'])], now + 3 * DAY)
        if day % 7 == 0:
            weekly = choose(pool, account.rows(), 30, now, 'weekly:%d' % day)
            account.rent(pool[[entry['name'] for entry in pool].index(weekly['vehicle'])], now + 30 * DAY)
        if rng.random() < 0.3:
            free = [entry for entry in pool if entry['cd'] not in account.records
                    and not (avoid_prize and entry['name'] == prize['vehicle'])]
            if free:
                account.buy(rng.choice(free))
    return shown


def changes(shown):
    return sum(1 for before, after in zip(shown, shown[1:]) if before != after)


def main(argv):
    client = client_root(argv)
    rentals = load_rentals(client)
    module = load_addon()
    stock = rentals.choose
    check(module.fingerprint(stock) == module.EXPECTED,
          'the offline mod\'s choose has the checksum the add-on expects (%s)' % module.fingerprint(stock))
    check(os.path.isfile(COMPILED), 'the compiled add-on is in the payload')

    stock_changes = [changes(month(stock, number, True)) for number in range(20)]
    check(sum(stock_changes) > 0,
          'the stock choice changes the monthly prize inside one month (%d changes over 20 accounts)'
          % sum(stock_changes))

    check(module.install(rentals) is True, 'install swaps the choice')
    stable = rentals.choose
    check(getattr(stable, module.MARK, False), 'vehicle_rentals.choose is the stable choice')
    check(rentals.grant.__globals__['choose'] is stable, 'grant() reaches the stable choice through the module')
    check(module.install(rentals) is True and rentals.choose is stable, 'a second install changes nothing')

    stable_changes = [changes(month(stable, number, True)) for number in range(20)]
    check(sum(stable_changes) == 0,
          'with daily and weekly rentals, expiries and purchases the monthly prize never changes (%r)'
          % stable_changes)

    pool = make_pool(12)
    now = START + 5 * DAY
    first = stable(pool, [], 0, now, SEED)
    check(first['kind'] == 'vehicle', 'a permanent prize on an empty account is a vehicle')
    picked = [entry for entry in pool if entry['name'] == first['vehicle']][0]
    rented = [{'vehicleTypeCompactDescr': picked['cd'], 'rent': [{}, now + 3 * DAY, 0, 0]}]
    check(stable(pool, rented, 0, now, SEED)['vehicle'] == first['vehicle'],
          'renting the prize tank keeps it as the permanent prize')
    rental = stable(pool, rented, 3, now, SEED)
    check(rental['kind'] == 'rental' and rental['vehicle'] != first['vehicle'],
          'a rental prize still prefers a tank the player does not have')
    bought = [{'vehicleTypeCompactDescr': picked['cd']}]
    after = stable(pool, bought, 0, now, SEED)
    check(after['kind'] == 'vehicle' and after['vehicle'] != first['vehicle'],
          'buying the prize tank moves the prize to another tank')
    check(stable(pool, bought + [{'vehicleTypeCompactDescr': 9999}], 0, now, SEED)['vehicle'] == after['vehicle'],
          'and that one stays as well')
    everything = [{'vehicleTypeCompactDescr': entry['cd']} for entry in pool]
    paid = stable(pool, everything, 0, now, SEED)
    check(paid['kind'] == 'compensation' and paid['credits'] == rentals.compensation(
        [entry for entry in pool if entry['name'] == paid['vehicle']][0]['gold'], 0),
          'owning every tank pays the stock compensation')
    all_rented = [{'vehicleTypeCompactDescr': entry['cd'], 'rent': [{}, now + DAY, 0, 0]} for entry in pool]
    extended = stable(pool, all_rented, 3, now, SEED)
    check(extended['kind'] == 'rental' and extended['extended'] and extended['expiry'] == now + DAY + 3 * DAY,
          'a rental prize on a rented tank extends it like the stock code')
    expired = [{'vehicleTypeCompactDescr': entry['cd'], 'rent': [{}, now - DAY, 0, 0]} for entry in pool]
    renewed = stable(pool, expired, 3, now, SEED)
    check(renewed['kind'] == 'rental' and not renewed['extended'] and renewed['expiry'] == now + 3 * DAY,
          'an expired rental counts as missing like the stock code')
    other = stable(pool, [], 0, now, 'mission:%d:vehicle_normal_month' % (START + 31 * DAY))
    picks = set(stable(pool, [], 0, now, 'mission:%d:vehicle_normal_month' % (START + month_index * 31 * DAY))[
        'vehicle'] for month_index in range(12))
    check(len(picks) > 1, 'a new period (new seed) draws a new prize (%d different over 12 months)' % len(picks))
    check(other['kind'] == 'vehicle', 'the next period draws a vehicle too')
    try:
        stable([], [], 0, now, SEED)
        check(False, 'an empty pool is refused like the stock code')
    except ValueError:
        check(True, 'an empty pool is refused like the stock code')

    module.restore(rentals)
    check(rentals.choose is stock, 'restore puts the offline mod\'s choice back')
    changed = load_rentals(client)
    changed.choose = lambda pool, records, days, now, seed: None
    module_two = load_addon()
    check(module_two.install(changed) is False and not getattr(changed.choose, module_two.MARK, False),
          'a changed offline mod keeps its own choice')

    print('ALL PASS' if not _failures else 'FAILED: %d' % len(_failures))
    return 1 if _failures else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
