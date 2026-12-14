import json
import subprocess
import sys
import time
import types

import host


def wrapper_census(codes):
    found = {}
    prefix = host.PACKAGE + '.'
    for name, module in sorted(sys.modules.items()):
        if module is None or not name.startswith(prefix):
            continue
        for attribute, value in list(vars(module).items()):
            target = getattr(value, '__func__', value) if isinstance(value, (staticmethod, classmethod)) else value
            if isinstance(target, types.FunctionType) and target.func_code in codes:
                found[(name, '', attribute)] = value
            if isinstance(value, (type, types.ClassType)) and getattr(value, '__module__', None) == name:
                for member, inner in list(vars(value).items()):
                    target = getattr(inner, '__func__', inner) if isinstance(inner, (staticmethod, classmethod)) else inner
                    if isinstance(target, types.FunctionType) and target.func_code in codes:
                        found[(name, value.__name__, member)] = inner
    return found


def owner_of(key):
    module = sys.modules[key[0]]
    return getattr(module, key[1]) if key[1] else module


def best(function, count=200000, repeat=5):
    result = None
    for unused in range(repeat):
        started = time.clock()
        for unused_index in xrange(count):
            function()
        spent = (time.clock() - started) / count * 1e6
        result = spent if result is None else min(result, spent)
    return result


def overheads(diagnostics, inputs):
    def plain(a, b=1):
        return a

    def ray(space, start, end, *rest):
        return None

    class Holder(object):
        _combat_diagnostics = None

        def method(self, a):
            return a

    Holder.timed = diagnostics.timed('engine_updates.bench')(Holder.__dict__['method'])
    observed = diagnostics.observed('engine_updates.bench')(plain)
    detailed = diagnostics.detailed_observed('engine_updates.bench')(plain)
    idle = Holder()
    idle._combat_diagnostics = diagnostics.WorkerCombatDiagnostics.audit_sample(time.clock)
    capture = Holder()
    capture._combat_diagnostics = diagnostics.WorkerCombatDiagnostics.audit_sample(time.clock)
    capture._combat_diagnostics.begin_frame(1, 1.0, 'bench')
    base = best(lambda: plain(1))
    method = best(lambda: idle.method(1))
    return {
        'observed': best(lambda: observed(1)) - base,
        'detailed_observed': best(lambda: detailed(1)) - base,
        'timed_idle': best(lambda: idle.timed(1)) - method,
        'timed_capture': best(lambda: capture.timed(1), 50000) - method,
        'count': best(lambda: diagnostics.count('engine_updates.bench')) - best(lambda: None),
        'observed_ray': best(lambda: diagnostics.observed_ray('s', ray, 1, 2, 3)) - best(lambda: ray(1, 2, 3)),
        'detailed_enabled': best(lambda: inputs.detailed_enabled()) - best(lambda: None),
        'capture_active': bool(capture._combat_diagnostics.active),
    }


def after_overheads(module):
    def plain(a, b=1):
        return a

    def ray(space, start, end, *rest):
        return None
    base = best(lambda: plain(1))
    return {
        'count': best(lambda: module.quiet_count('engine_updates.bench')) - best(lambda: None),
        'observed_ray': best(lambda: module.direct_ray('s', ray, 1, 2, 3)) - best(lambda: ray(1, 2, 3)),
        'detailed_enabled': best(lambda: module.never_detailed()) - best(lambda: None),
    }


def run(role, addon_first):
    host.setup(host.client_root(sys.argv), 'simulation_worker' if role == 'worker' else 'player')
    report = {'role': role, 'addon_first': addon_first}
    module = host.addon({})
    if addon_first:
        module.init()
    loaded, failed = host.import_client()
    report['not_importable'] = sorted(failed)
    diagnostics = loaded['worker_diagnostics']
    inputs = loaded['native_input_diagnostics']
    if not addon_first:
        codes = module.wrapper_codes(diagnostics)
        before = wrapper_census(codes)
        report['wrappers_before'] = len(before)
        report['overheads'] = overheads(diagnostics, inputs)
        stock_begin = diagnostics.WorkerCombatDiagnostics.__dict__['begin_frame']
        stock_count = diagnostics.count
        stock_detailed = inputs.detailed_enabled
        module.init()
    else:
        module.apply_loaded()
    codes = module.wrapper_codes(diagnostics)
    remaining = wrapper_census(codes)
    report['wrappers_left'] = len(remaining)
    report['left'] = sorted('.'.join(part for part in key if part) for key in remaining)[:20]
    report['bypassed'] = module._state.get('strip_totals')
    wrong = []
    checked = 0
    for owner, name, old in module._state['restore']:
        target = getattr(old, '__func__', old) if isinstance(old, (staticmethod, classmethod)) else old
        if not isinstance(target, types.FunctionType) or target.func_code not in codes:
            continue
        expected, depth = module.unwrapped(target, codes)
        current = owner.__dict__[name] if not isinstance(owner, dict) else owner[name]
        current = getattr(current, '__func__', current) if isinstance(current, (staticmethod, classmethod)) else current
        checked += 1
        if current is not expected or type(owner.__dict__[name]) is not type(old):
            wrong.append('%s.%s' % (getattr(owner, '__name__', owner), name))
    report['identity_checked'] = checked
    report['identity_wrong'] = wrong
    runtime = loaded['bot_runtime']
    state = {'critical': {'devices': [{'name': 'engineHealth', 'hp': 12.5, 'state': 'critical'}], 'destroyed': ['radioHealth']},
             '_critical_parts_tick_cache': 1, 'x': 1.5, 'health': 900}
    samples = []
    for owner, name, old in module._state['restore']:
        if owner is runtime and name in ('_copy_runtime_state', '_cache_critical_parts_for_tick'):
            fresh = getattr(runtime, name)
            first = old(dict(state))
            second = fresh(dict(state))
            samples.append((name, first == second or repr(first) == repr(second)))
    report['sample_calls_equal'] = samples
    sampler = diagnostics.WorkerCombatDiagnostics.audit_sample(time.clock)
    began = sampler.begin_frame(1, 1.0, 'lane_queue')
    report['capture_begins'] = bool(began or sampler.active)
    report['detailed_enabled'] = inputs.detailed_enabled()
    report['count_returns'] = repr(diagnostics.count('x', 2))
    report['after'] = after_overheads(module)
    if not addon_first:
        restored = module.restore_all()
        back = wrapper_census(codes)
        report['restored'] = restored
        report['wrappers_after_restore'] = len(back)
        report['restore_identical'] = (
            all(back.get(key) is value for key, value in before.items()) and len(back) == len(before) and
            diagnostics.WorkerCombatDiagnostics.__dict__['begin_frame'] is stock_begin and
            diagnostics.count is stock_count and inputs.detailed_enabled is stock_detailed)
    return report


def child(role, addon_first):
    code = ('import sys, json; sys.argv = %r; sys.path.insert(0, %r); import test_diagnostics; '
            'print(json.dumps(test_diagnostics.run(%r, %r)))' % (sys.argv, host.HERE, role, addon_first))
    output = subprocess.check_output([sys.executable, '-B', '-c', code])
    return json.loads(output.strip().splitlines()[-1])


def slice_counts(argv):
    for index, value in enumerate(argv):
        if value == '--counts' and index + 1 < len(argv):
            with open(argv[index + 1], 'rb') as handle:
                return json.load(handle)
    return None


def main():
    problems = []
    reference = None
    for role in ('worker', 'player'):
        for addon_first in (False, True):
            report = child(role, addon_first)
            label = '%s, add-on loaded %s the offline mod\'s modules' % (role, 'before' if addon_first else 'after')
            wanted_capture = False if role == 'worker' else True
            ok = (not report['wrappers_left'] and not report['identity_wrong'] and report['identity_checked'] > 0 and
                  report['capture_begins'] == wanted_capture and report['detailed_enabled'] is False and
                  report['count_returns'] == 'None' and all(equal for unused, equal in report['sample_calls_equal']))
            if not addon_first:
                reference = reference or report
                ok = ok and report['restore_identical'] and report['wrappers_before'] == report['identity_checked']
                print('diagnostic fast paths, %s: %d wrappers found, %d replaced by the exact function they wrap, %d left; '
                      'restore puts all %d back: %s' % (label, report['wrappers_before'], report['identity_checked'],
                                                         report['wrappers_left'], report['wrappers_after_restore'],
                                                         report['restore_identical']))
            else:
                print('diagnostic fast paths, %s: %d wrappers replaced by the exact function they wrap, %d left'
                      % (label, report['identity_checked'], report['wrappers_left']))
            print('    worker combat capture starts: %s, counters return %s, sample calls equal: %s, modules the test '
                  'could not import outside the game: %s' % (report['capture_begins'], report['count_returns'],
                                                             report['sample_calls_equal'], report['not_importable'] or 'none'))
            if not ok:
                problems.append(label)
    before = reference['overheads']
    after = reference['after']
    print('cost per call before -> after (microseconds): observed wrapper %.3f -> 0, timed wrapper %.3f (%.3f while a '
          'capture runs) -> 0, counter %.3f -> %.3f, ray label %.3f -> %.3f, detail switch %.3f -> %.3f'
          % (before['observed'], before['timed_idle'], before['timed_capture'], before['count'], after['count'],
             before['observed_ray'], after['observed_ray'], before['detailed_enabled'], after['detailed_enabled']))
    counts = slice_counts(sys.argv)
    if counts:
        quiet = (counts['stage_calls'] * before['observed'] +
                 counts['counters'] * (before['count'] - after['count'])) / 1000.0
        capture = counts['stage_calls'] * before['timed_capture'] / 1000.0
        print('with the logged call counts of one bot step (%d timed stage calls, %d counters): %.2f ms saved per step '
              'outside a capture window, at least %.2f ms inside one, of %.0f ms'
              % (counts['stage_calls'], counts['counters'], quiet, capture, counts['slice_ms']))
    print('RESULT diagnostics %s' % ('PASS' if not problems else 'FAIL (%s)' % '; '.join(problems)))
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
