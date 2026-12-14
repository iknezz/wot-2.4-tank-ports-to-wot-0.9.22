import random
import sys

import host

PACKAGE = host.PACKAGE


class Vector(object):
    __slots__ = ('x', 'y', 'z')

    def __init__(self, x, y, z):
        self.x = x
        self.y = y
        self.z = z


class Broken(object):
    pass


class Avatar(object):
    spaceID = 7


class Bots(object):
    round_id = 3


class Backend(object):

    @staticmethod
    def engine_query_filter(*args):
        return None


class World(object):

    def __init__(self, sensor):
        self.sensor = sensor
        self.calls = []
        self.plan = {}
        self.serial = 0
        self.owner = None
        self.hits = {}

    def collide(self, space, start, end, flags, *rest):
        self.serial += 1
        key = (round(start.x, 3), round(start.y, 3), round(start.z, 3), round(end.x, 3), round(end.y, 3),
               round(end.z, 3), len(rest))
        self.calls.append((space, key, flags))
        action = self.plan.pop(self.serial, None)
        if action == 'type':
            raise TypeError('ray refused %d' % self.serial)
        if action == 'value':
            raise ValueError('ray value %d' % self.serial)
        if action == 'runtime':
            raise RuntimeError('ray runtime %d' % self.serial)
        if action == 'key':
            raise KeyError('ray key %d' % self.serial)
        if action == 'revision':
            self.sensor.g_offh_destr_spatial_revision = int(getattr(self.sensor, 'g_offh_destr_spatial_revision', 0)) + 1
        if action == 'generation':
            self.owner._generation += 1
        if rest:
            rest[0](1, 2, 3)
        if key[0] < -30.0:
            return None
        hit = self.hits.get(key)
        if hit is None:
            hit = self.hits[key] = ('hit',) + key
        return hit


class BigWorldStandIn(object):

    def __init__(self, world):
        self.wg_collideSegment = world.collide


class MathStandIn(object):
    Vector3 = Vector


class Runtime(object):

    def __init__(self, world):
        self.bigworld = BigWorldStandIn(world)
        self.math = MathStandIn()


class Owner(object):

    def __init__(self, world):
        self._avatar = Avatar()
        self._runtime = Runtime(world)
        self._generation = 5
        self._bots = Bots()


def build(module, sensor, flags=None):
    world = World(sensor)
    owner = Owner(world)
    world.owner = owner
    if flags is None:
        query = module.EngineQuery(owner, Backend())
    else:
        query = module.EngineQuery(owner, Backend(), 'native.sight.ray', flags)
    return world, owner, query


def points(rnd, count=24):
    return [Vector(rnd.uniform(-40, 40), rnd.uniform(0, 5), rnd.uniform(-40, 40)) for unused in range(count)]


def token(query, value):
    if value is query.failed:
        return 'FAILED'
    if value is query.unavailable:
        return 'UNAVAILABLE'
    return value


def scenario(module, sensor, seed, steps, flags=None):
    rnd = random.Random(seed)
    sensor.g_offh_destr_spatial_revision = 0
    world, owner, query = build(module, sensor, flags)
    ray = query.capabilities[7]
    pool = points(rnd)
    scopes = []
    seen = []
    filter_calls = [0]

    def collision_filter(*args):
        filter_calls[0] += 1
        return True

    transcript = []
    for step in range(steps):
        roll = rnd.random()
        if roll < 0.06:
            readonly = rnd.random() < 0.3
            try:
                scopes.append(query.begin_ray_scope(reuse_readonly=readonly))
                transcript.append(('begin', len(scopes)))
            except RuntimeError as error:
                transcript.append(('begin refused', str(error)))
        elif roll < 0.10 and scopes:
            query.end_ray_scope(scopes.pop())
            transcript.append(('end', len(scopes)))
        elif roll < 0.12:
            query.invalidate_ray_scope()
            transcript.append(('invalidate',))
        elif roll < 0.14:
            sensor.g_offh_destr_spatial_revision += 1
            transcript.append(('revision', sensor.g_offh_destr_spatial_revision))
        elif roll < 0.15:
            owner._readonly_world_rays = {}
            transcript.append(('readonly',))
        elif roll < 0.16:
            owner._generation += 1
            transcript.append(('owner changed',))
        elif roll < 0.17:
            owner._generation = query._generation
            transcript.append(('owner restored',))
        elif roll < 0.19:
            try:
                query.raise_failure()
                transcript.append(('no failure',))
            except Exception as error:
                transcript.append(('failure', type(error).__name__, str(error)))
        else:
            start = rnd.choice(pool)
            end = rnd.choice(pool)
            if rnd.random() < 0.02:
                start = Broken()
            ground = rnd.choice((False, True, 0, 1))
            chosen = collision_filter if rnd.random() < 0.45 else None
            fate = rnd.random()
            if fate < 0.05:
                world.plan[world.serial + 1] = rnd.choice(('type', 'value', 'runtime', 'key', 'revision', 'generation'))
            result = ray(start, end, chosen, ground)
            if result is not None and not isinstance(result, tuple):
                result = token(query, result)
            seen.append(result)
            transcript.append(('ray', result, len(world.calls), filter_calls[0],
                               [len(scope) for scope in query._ray_scopes],
                               None if query._error is None else type(query._error).__name__))
    return transcript, world.calls


def load():
    import importlib
    module = importlib.import_module(PACKAGE + '.native_engine_query')
    sensor = importlib.import_module(PACKAGE + '.destructibles_sensor')
    flags = importlib.import_module(PACKAGE + '.collision_flags')
    return module, sensor, flags


def timing_mix(module, sensor, rounds=40, repeat=5):
    import time
    rnd = random.Random(11)
    sensor.g_offh_destr_spatial_revision = 0
    world, owner, query = build(module, sensor)
    ray = query.capabilities[7]
    pool = points(rnd, 200)

    def collision_filter(*args):
        return True

    def plain(space, start, end, flags, *rest):
        return None

    owner._runtime.bigworld.wg_collideSegment = plain
    query = module.EngineQuery(owner, Backend())
    ray = query.capabilities[7]
    calls = []
    for index in range(880):
        start = pool[rnd.randrange(len(pool))]
        end = pool[rnd.randrange(len(pool))]
        if index < 76:
            first = pool[index % 52]
            calls.append((first, pool[(index % 52) + 60], None, False))
        else:
            calls.append((start, end, collision_filter, index % 3 == 0))
    rnd.shuffle(calls)
    best = None
    for unused in range(repeat):
        scope = query.begin_ray_scope()
        started = time.clock()
        for unused_round in range(rounds):
            for start, end, chosen, ground in calls:
                ray(start, end, chosen, ground)
        spent = time.clock() - started
        query.end_ray_scope(scope)
        per_call = spent / (rounds * len(calls))
        best = per_call if best is None else min(best, per_call)
    started = time.clock()
    for unused_round in range(rounds):
        for start, end, chosen, ground in calls:
            plain(7, start, end, 3)
    floor = (time.clock() - started) / (rounds * len(calls))
    return best * 1e6, floor * 1e6, type(ray).__name__
