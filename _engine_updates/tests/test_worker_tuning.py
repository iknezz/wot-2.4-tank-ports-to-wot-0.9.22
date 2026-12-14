import json
import random
import subprocess
import sys
import time

import host


class Fake(object):
    pass


def reference_tier(positions, x, z, near, far):
    if not positions:
        return 0
    nearest = min(((x - p[0]) ** 2 + (z - p[2]) ** 2) ** 0.5 for p in positions)
    if nearest * nearest <= near * near:
        return 0
    if nearest * nearest <= far * far:
        return 1
    return 2


def planning(mode, role):
    host.setup(host.client_root(sys.argv), 'simulation_worker' if role == 'worker' else 'player')
    loaded, failed = host.import_client(('bot_runtime',))
    runtime = loaded['bot_runtime']
    cls = runtime.BotRuntime
    stock_tier = cls.__dict__['_planning_detail_tier']
    stock_update = cls.__dict__['update']
    clock = [0.0]
    cost = [0.0]

    def stub_update(self, dt, now, players=None, neighbours=None):
        clock[0] += cost[0]
        self._last_update_control_steps = 1
        return ('updated', dt, now, players, neighbours)

    cls.update = stub_update
    module = host.addon({'far_bot_planning': mode, 'diagnostic_fast_paths': False, 'engine_query_fast_ray': False,
                         'worker_priority': False})
    lines = []
    module.log = lines.append
    module.init()
    tier = cls.__dict__['_planning_detail_tier']
    update = cls.__dict__['update']
    report = {'mode': mode, 'role': role, 'tier_wrapped': tier is not stock_tier,
              'update_wrapped': update is not stub_update}
    rnd = random.Random(5)
    fake = Fake()
    fake._detail_tier = lambda state: cls.__dict__['_detail_tier'](fake, state)
    fake._control_clock = lambda: clock[0]
    fake._control_seconds = 0.1
    fake._last_update_control_steps = 0
    same_as_stock = 0
    same_as_reference = 0
    reduced = 0
    total = 0
    passthrough = True
    transitions = []
    for step in range(4000):
        if step < 1000:
            cost[0] = 0.02
        elif step < 2500:
            cost[0] = 0.11
        else:
            cost[0] = 0.03
        was = module._state['overloaded']
        result = update(fake, 0.1, step * 0.1, players=[step], neighbours=None)
        passthrough = passthrough and result == ('updated', 0.1, step * 0.1, [step], None)
        if module._state['overloaded'] != was:
            transitions.append((step, module._state['overloaded']))
        count = rnd.choice((0, 0, 1, 1, 1, 2, 5))
        fake._planning_positions = tuple((rnd.uniform(-500, 500), rnd.uniform(0, 30), rnd.uniform(-500, 500))
                                         for unused in range(count))
        fake._camera_position = None if rnd.random() < 0.9 else (rnd.uniform(-500, 500), 0.0, rnd.uniform(-500, 500))
        state = {'x': rnd.uniform(-500, 500), 'z': rnd.uniform(-500, 500)}
        if rnd.random() < 0.02:
            state = {}
        got = tier(fake, state)
        stock = stock_tier(fake, state)
        engaged = (fake._camera_position is None and fake._planning_positions and
                   (mode == 'always' or (mode == 'overload' and module._state['overloaded'])) and role == 'worker')
        wanted = reference_tier(fake._planning_positions, state.get('x', 0.0), state.get('z', 0.0),
                                runtime.DETAIL_NEAR_METRES, runtime.DETAIL_FAR_METRES) if engaged else stock
        total += 1
        same_as_stock += got == stock
        same_as_reference += got == wanted
        reduced += got != stock
    fake._planning_positions = 5
    fake._camera_position = None
    module._state['overloaded'] = True
    report['error_falls_back'] = tier(fake, {'x': 1.0, 'z': 2.0}) == stock_tier(fake, {'x': 1.0, 'z': 2.0})
    points = tuple((rnd.uniform(-500, 500), 0.0, rnd.uniform(-500, 500)) for unused in range(1))
    fake._planning_positions = points
    state = {'x': 10.0, 'z': 20.0}
    started = time.clock()
    for unused in xrange(200000):
        stock_tier(fake, state)
    stock_cost = (time.clock() - started) / 200000 * 1e6
    started = time.clock()
    for unused in xrange(200000):
        tier(fake, state)
    new_cost = (time.clock() - started) / 200000 * 1e6
    report.update({'total': total, 'same_as_stock': same_as_stock, 'same_as_reference': same_as_reference,
                   'reduced': reduced, 'passthrough': passthrough, 'transitions': transitions,
                   'stock_cost': stock_cost, 'new_cost': new_cost,
                   'log': [line for line in lines if 'planning' in line]})
    return report


def reference_budget(state, now, refresh, pairs_per_period, period, max_elapsed):
    paid = state['paid']
    if paid is None or not refresh:
        state['paid'] = now
        return pairs_per_period if refresh else 0
    pair_seconds = period / pairs_per_period
    paid = max(paid, now - max_elapsed)
    pairs = int(max(0.0, now - paid + 1.0e-9) / pair_seconds)
    state['paid'] = paid + pairs * pair_seconds
    return pairs


def lanes(pairs, role):
    host.setup(host.client_root(sys.argv), 'simulation_worker' if role == 'worker' else 'player')
    loaded, failed = host.import_client(('bot_runtime',))
    runtime = loaded['bot_runtime']
    cls = runtime.BotRuntime
    budget = cls.__dict__['_supplemental_shot_lane_budget']
    module = host.addon({'shot_lane_pairs': pairs, 'diagnostic_fast_paths': False, 'engine_query_fast_ray': False,
                         'worker_priority': False})
    lines = []
    module.log = lines.append
    module.init()
    expected = pairs if role == 'worker' else 16
    report = {'pairs': pairs, 'role': role, 'constant': runtime.MAX_WORKER_SHOT_LANE_PAIRS_PER_FRAME,
              'same_function': cls.__dict__['_supplemental_shot_lane_budget'] is budget}
    rnd = random.Random(9)
    fake = Fake()
    fake._supplemental_lane_paid_time = None
    fake._control_seconds = runtime.WORKER_CONTROL_SECONDS
    state = {'paid': None}
    now = 0.0
    same = 0
    total = 0
    earned = 0
    for step in range(20000):
        now += rnd.choice((0.008, 0.02, 0.1, 0.111, 0.125, 0.2, 0.35))
        refresh = rnd.random() < 0.9
        got = budget(fake, now, refresh)
        wanted = reference_budget(state, now, refresh, expected, runtime.WORKER_CONTROL_SECONDS,
                                  runtime.MAX_CONTROL_ELAPSED_SECONDS)
        total += 1
        same += got == wanted and abs(fake._supplemental_lane_paid_time - state['paid']) < 1e-12
        earned += got
    fake._supplemental_lane_paid_time = None
    now = 0.0
    saturated = 0
    for step in range(1000):
        now += 0.111
        saturated += budget(fake, now, True)
    report.update({'total': total, 'same': same, 'expected': expected, 'per_second_saturated': saturated / now,
                   'log': [line for line in lines if 'lane' in line]})
    return report


def child(name, first, role):
    code = ('import sys, json; sys.argv = %r; sys.path.insert(0, %r); import test_worker_tuning; '
            'print(json.dumps(getattr(test_worker_tuning, %r)(%r, %r)))' % (sys.argv, host.HERE, name, first, role))
    output = subprocess.check_output([sys.executable, '-B', '-c', code])
    return json.loads(output.strip().splitlines()[-1])


def main():
    problems = []
    for mode, role in (('off', 'worker'), ('overload', 'worker'), ('always', 'worker'), ('always', 'player')):
        report = child('planning', mode, role)
        active = mode != 'off' and role == 'worker'
        ok = (report['same_as_reference'] == report['total'] and report['passthrough'] and
              report['tier_wrapped'] == active and report['update_wrapped'] == (mode == 'overload' and role == 'worker') and
              report['error_falls_back'])
        if not active:
            ok = ok and report['same_as_stock'] == report['total']
        if mode == 'overload' and role == 'worker':
            ok = ok and [flag for unused, flag in report['transitions']] == [True, False]
        print('far bot planning=%s in the %s: wrapped %s; %d of %d tier answers equal the offline mod, %d of %d equal '
              'the reference rule (nearest live player, 150 m / 350 m); %d answers reduced; update results passed '
              'through unchanged: %s; a broken position table falls back: %s'
              % (mode, role, report['tier_wrapped'], report['same_as_stock'], report['total'],
                 report['same_as_reference'], report['total'], report['reduced'], report['passthrough'],
                 report['error_falls_back']))
        if report['transitions']:
            print('    overload switch (20 ms, then 110 ms, then 30 ms bot steps of a 100 ms period): %s'
                  % ', '.join('%s at step %d' % ('on' if flag else 'off', step) for step, flag in report['transitions']))
        if active:
            print('    tier call %.3f us -> %.3f us' % (report['stock_cost'], report['new_cost']))
        for line in report['log']:
            print('    log: %s' % line)
        if not ok:
            problems.append('planning %s %s' % (mode, role))
    for pairs, role in ((16, 'worker'), (24, 'worker'), (32, 'worker'), (32, 'player')):
        report = child('lanes', pairs, role)
        ok = report['same'] == report['total'] and report['constant'] == report['expected'] and report['same_function']
        print('shot_lane_pairs=%d in the %s: the offline mod\'s own budget function runs with %d pairs per step; %d of '
              '%d budgets equal the reference formula; %.0f lane checks a second at a 111 ms bot step'
              % (pairs, role, report['constant'], report['same'], report['total'], report['per_second_saturated']))
        for line in report['log']:
            print('    log: %s' % line)
        if not ok:
            problems.append('lanes %s %s' % (pairs, role))
    print('RESULT worker_tuning %s' % ('PASS' if not problems else 'FAIL (%s)' % '; '.join(problems)))
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
