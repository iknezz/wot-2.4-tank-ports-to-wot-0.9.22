import json
import os
import subprocess
import sys

import host
import ray_world

SEEDS = tuple(range(1, 41))
STEPS = 3000


def run(patched, role):
    host.setup(host.client_root(sys.argv), 'simulation_worker' if role == 'worker' else 'player')
    if patched:
        module = host.addon({})
        module.init()
    engine, sensor, flags = ray_world.load()
    if patched:
        assert module._state['stripped'], 'diagnostic fast paths did not install'
        assert module._state['ray_classes'], 'fast rays did not install'
    rows = []
    for seed in SEEDS:
        other = None if seed % 4 else flags.VEHICLE_SKIP_FLAGS + 1
        transcript, calls = ray_world.scenario(engine, sensor, seed, STEPS, other)
        rows.append((seed, repr(transcript), repr(calls), sum(1 for row in transcript if row[0] == 'ray')))
    per_call, floor, kind = ray_world.timing_mix(engine, sensor)
    return {'rows': rows, 'per_call': per_call, 'floor': floor, 'kind': kind,
            'fast': module._state['fast_rays'] if patched else 0}


def child(patched, role):
    code = ('import sys, json; sys.argv = %r; sys.path.insert(0, %r); import test_fast_ray; '
            'print(json.dumps(test_fast_ray.run(%r, %r)))' % (sys.argv, host.HERE, patched, role))
    output = subprocess.check_output([sys.executable, '-B', '-c', code])
    return json.loads(output.strip().splitlines()[-1])


def main():
    stock = child(False, 'worker')
    problems = 0
    for role in ('worker', 'player'):
        fast = child(True, role)
        rays = 0
        same = 0
        for before, after in zip(stock['rows'], fast['rows']):
            rays += before[3]
            if before == after:
                same += 1
            else:
                problems += 1
        print('fast engine rays, %s: %d of %d recorded scenarios identical to the offline mod (%d ray calls, results, '
              'engine call order, cache sizes and stored errors compared); %d queries got the fast callback'
              % (role, same, len(stock['rows']), rays, fast['fast']))
        saved = stock['per_call'] - fast['per_call']
        print('fast engine rays, %s: callback overhead %.3f us -> %.3f us per ray on the 880-ray mix of one logged bot '
              'step (stand-in engine ray %.3f us); %.3f us saved per ray, %.2f ms per 880 rays'
              % (role, stock['per_call'], fast['per_call'], stock['floor'], saved, saved * 880 / 1000.0))
    print('RESULT fast_ray %s' % ('PASS' if not problems else 'FAIL (%d scenarios differ)' % problems))
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
