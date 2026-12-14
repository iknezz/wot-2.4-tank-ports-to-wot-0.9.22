import random
import sys
import time

import host

SEEDS = tuple(range(1, 61))
CALLS = 400
NAN = float('nan')


class Point(object):

    def __init__(self, values):
        self.x, self.y, self.z = values

    def __getitem__(self, index):
        return (self.x, self.y, self.z)[index]


class Sensor(object):

    def __init__(self):
        self.revision = 0

    def _spatial_revision_1513(self):
        return self.revision


def build(runtime_class, ground):
    methods = runtime_class.__dict__

    class Stand(object):
        _suspension_ground_y = ground
        _suspension_ground_y_impl = methods['_suspension_ground_y_impl']
        _collide_down = methods['_collide_down']
        _stack_ground_hit = methods['_stack_ground_hit']
        _stack_ground_hit_impl = methods['_stack_ground_hit_impl']

        def __init__(self, world):
            self.world = world
            self.rays = []
            self._stack_context = None
            self._destructibles = Sensor()
            self._suspension_ground_probe_layers = ()

        def _vector(self, values):
            return Point(values)

        def _ground_filter(self, x, z):
            return self.world['column_filter']

        def _collision_shape(self, descriptor):
            return (1.5, 3.0)

        def _collide_static_down(self, start, end, ground_filter):
            self.rays.append((start.x, start.y, start.z, end.y, id(ground_filter) if ground_filter else 0))
            if self.world['broken'] and len(self.rays) % self.world['broken'] == 0:
                raise RuntimeError('engine refused the ray')
            for level, normal in self.world['layers'](start.x, start.z):
                if end.y <= level <= start.y:
                    return (Point((start.x, level, start.z)), Point(normal))
            return None

    return Stand


def layers_for(seed):
    def layers(x, z):
        rng = random.Random(hash((seed, round(x, 3), round(z, 3))))
        rows = []
        for unused in range(rng.randint(0, 5)):
            kind = rng.random()
            if kind < 0.55:
                normal = (rng.uniform(-0.3, 0.3), rng.uniform(0.6, 1.0), rng.uniform(-0.3, 0.3))
            elif kind < 0.8:
                normal = (rng.uniform(-1, 1), rng.uniform(-1.0, 0.5), rng.uniform(-1, 1))
            elif kind < 0.9:
                normal = (0.0, 0.0, 0.0)
            elif kind < 0.95:
                normal = (NAN, 1.0, 0.0)
            else:
                normal = (0.0, 3.0, 0.0)
            rows.append((rng.uniform(-3.0, 3.0) if rng.random() > 0.03 else NAN, normal))
        rows.sort(key=lambda row: -row[0] if row[0] == row[0] else 0.0)
        return rows
    return layers


def scenario(stand_class, queries, empty, seed):
    rng = random.Random(seed)
    filters = [empty, lambda *hit: True, lambda *hit: True, None]
    world = {'layers': layers_for(seed), 'column_filter': filters[1], 'broken': 0 if seed % 5 else 37}
    stand = stand_class(world)
    transcript = []
    columns = [(rng.uniform(-50, 50), rng.uniform(-50, 50)) for unused in range(12)]
    for call in range(CALLS):
        if call % 24 == 0:
            mode = rng.random()
            if mode < 0.08:
                stand._stack_context = None
            elif mode < 0.16:
                stand._stack_context = {'actor': {'id': 1, 'y': 0.0}, 'hits': []}
            else:
                candidates = []
                if mode < 0.26:
                    candidates = [(('bot', 7), {'x': 900.0, 'z': 900.0, 'yaw': 0.3, 'collision_shape': (1.5, 3.0)}, None)]
                stand._stack_context = {'actor': {'id': 1, 'y': 0.0}, 'hits': [], 'candidates': candidates,
                                        'queries': queries.SupportQueries(time.clock)}
            if stand._destructibles is None:
                stand._destructibles = Sensor()
            elif rng.random() < 0.03:
                stand._destructibles = None
            elif rng.random() < 0.1:
                stand._destructibles.revision += 1
        x, z = rng.choice(columns)
        low = rng.choice((-2.5, -1.0, -0.4, 0.0))
        high = low + rng.choice((0.5, 1.5, 4.0, -0.5))
        flat = rng.choice((None, high, low + 0.2, 0.1))
        chosen = rng.choice(filters)
        try:
            value = stand._suspension_ground_y(x, z, low, high, flat, chosen)
            row = ('value', value, stand._suspension_ground_probe_layers)
        except Exception as error:
            row = ('error', type(error).__name__, str(error), stand._suspension_ground_probe_layers)
        context = stand._stack_context
        batch = context.get('queries') if context else None
        state = None
        if batch is not None:
            calls = dict(batch.calls)
            cached = sorted((name, len(rows)) for name, rows in batch.cache.items())
            column = sorted(repr(item).replace(repr(id(filters[1])), 'A').replace(repr(id(filters[2])), 'B')
                            for item in batch.cache.get('suspension_column', {}).items())
            state = (sorted(calls.items()), cached, column)
        transcript.append(repr((row, len(stand.rays), stand.rays[-3:], state)).replace(repr(id(filters[1])), 'A').replace(
            repr(id(filters[2])), 'B').replace(repr(id(empty)), 'E'))
    return transcript


def timing(stand_class, queries, empty):
    world = {'layers': lambda x, z: ((0.1, (0.0, 1.0, 0.0)),), 'column_filter': None, 'broken': 0}
    stand = stand_class(world)
    best = None
    for unused in range(7):
        stand.rays = []
        stand._stack_context = {'actor': {'id': 1, 'y': 0.0}, 'hits': [], 'candidates': [],
                                'queries': queries.SupportQueries(time.clock)}
        started = time.clock()
        for index in range(22000):
            stand._suspension_ground_y(float(index), 1.0, -1.0, 1.0, None, empty)
        spent = (time.clock() - started) * 1000000.0 / 22000
        best = spent if best is None else min(best, spent)
    return best


def main():
    host.setup(host.client_root(sys.argv), 'player')
    loaded, failed = host.import_client(('battle_runtime', 'support_queries', 'vehicle_physics'))
    if failed:
        raise SystemExit('could not import: %s' % failed)
    battle = loaded['battle_runtime']
    queries = loaded['support_queries']
    stock = battle.BattleRuntime.__dict__['_suspension_ground_y']
    module = host.addon({})
    module.init()
    module.install_fast_ground()
    fast = battle.BattleRuntime.__dict__['_suspension_ground_y']
    if fast is stock:
        print('RESULT fast_ground FAIL (the add-on did not install its ground probe)')
        return 1
    empty = battle._EMPTY_GROUND_FILTER
    stock_stand = build(battle.BattleRuntime, stock)
    fast_stand = build(battle.BattleRuntime, fast)
    same = 0
    rows = 0
    first = None
    for seed in SEEDS:
        before = scenario(stock_stand, queries, empty, seed)
        after = scenario(fast_stand, queries, empty, seed)
        rows += len(before)
        if before == after:
            same += 1
        elif first is None:
            index = [i for i in range(len(before)) if before[i] != after[i]][0]
            spot = [i for i in range(min(len(before[index]), len(after[index]))) if before[index][i] != after[index][i]]
            spot = spot[0] if spot else 0
            first = (seed, index, before[index][max(0, spot - 300):spot + 200], after[index][max(0, spot - 300):spot + 200])
    print('own tank ground probes: %d of %d recorded scenarios identical to the offline mod (%d probe calls; heights, '
          'layer verdicts, errors, engine ray order, call counts and the per-solve caches compared); %d probes took the '
          'short path' % (same, len(SEEDS), rows, module._state['fast_ground']))
    if first is not None:
        print('first difference: seed %d call %d\n  mod:   %s\n  short: %s' % first)
    slow = timing(stock_stand, queries, empty)
    quick = timing(fast_stand, queries, empty)
    print('own tank ground probes: %.2f us -> %.2f us per probe around a stand-in engine ray; at 22 probes a frame '
          'that is %.3f ms -> %.3f ms' % (slow, quick, slow * 22 / 1000.0, quick * 22 / 1000.0))
    problems = len(SEEDS) - same
    print('RESULT fast_ground %s' % ('PASS' if not problems else 'FAIL (%d scenarios differ)' % problems))
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
