import imp
import json
import os
import shutil
import subprocess
import sys
import tempfile

import host

PAYLOAD = os.path.join(host.PACK, 'payload', 'res_mods', '0.9.22.0.1')
PYC = os.path.join(PAYLOAD, 'scripts', 'client', 'gui', 'mods', host.ADDON_NAME + '.pyc')
CASES = (
    ('shipped settings', None),
    ('everything off', {'diagnostic_fast_paths': False, 'engine_query_fast_ray': False, 'worker_priority': False,
                        'far_bot_planning': 'off', 'shot_lane_pairs': 16}),
    ('rays without fast paths', {'diagnostic_fast_paths': False, 'worker_priority': False}),
    ('all trade-offs on', {'far_bot_planning': 'overload', 'shot_lane_pairs': 24, 'worker_priority': False}),
    ('wrong values', {'diagnostic_fast_paths': 'yes', 'far_bot_planning': 'fast', 'shot_lane_pairs': 500,
                      'worker_priority': False}),
    ('broken file', '{ not json'),
    ('worker priority on', {'worker_priority': True}),
)


def run(role, case, launcher_diagnostics):
    label, settings = CASES[case]
    host.setup(host.client_root(sys.argv), 'simulation_worker' if role == 'worker' else 'player')
    if launcher_diagnostics:
        os.environ['WOT_OFFLINE_DIAGNOSTICS'] = '1'
    else:
        os.environ.pop('WOT_OFFLINE_DIAGNOSTICS', None)
    os.environ.pop('WOT_OFFLINE_SPIKE_PROFILE', None)
    folder = tempfile.mkdtemp()
    try:
        game = os.path.join(folder, 'game')
        shutil.copytree(PAYLOAD, os.path.join(game, 'res_mods', '0.9.22.0.1'))
        target = os.path.join(game, 'res_mods', '0.9.22.0.1', 'scripts', 'client', 'gui', 'mods', 'engine_updates.json')
        if settings is not None:
            with open(target, 'wb') as handle:
                handle.write(settings if isinstance(settings, str) else json.dumps(settings))
        os.chdir(game)
        lines = []

        class Capture(object):
            def write(self, text):
                lines.append(text)

            def flush(self):
                pass

        real = sys.stdout
        sys.stdout = Capture()
        try:
            module = imp.load_compiled(host.ADDON_NAME, PYC)
            if not settings or 'worker_priority' not in (settings if isinstance(settings, dict) else {}):
                module.install_worker_priority = lambda: None
            module.init()
            loaded, failed = host.import_client()
            module.init()
            module.fini()
        finally:
            sys.stdout = real
            os.chdir(host.HERE)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    text = ''.join(lines)
    return {'lines': [line for line in text.splitlines() if line.startswith(module.TAG)],
            'other': [line for line in text.splitlines() if line and not line.startswith(module.TAG)],
            'failed': failed, 'finders': sum(1 for finder in sys.meta_path if type(finder).__name__ == 'ModuleWatch'),
            'config': module._state['config'], 'failures': module._state['failures'],
            'stripped': module._state['stripped'], 'rays': bool(module._state['ray_classes'])}


def child(role, case, launcher_diagnostics=False):
    code = ('import sys, json; sys.argv = %r; sys.path.insert(0, %r); import test_load; '
            'sys.__stdout__.write(json.dumps(test_load.run(%r, %r, %r)))'
            % (sys.argv, host.HERE, role, case, launcher_diagnostics))
    output = subprocess.check_output([sys.executable, '-B', '-c', code])
    return json.loads(output.strip().splitlines()[-1])


def main():
    problems = []
    with open(PYC, 'rb') as handle:
        magic = handle.read(4)
    print('payload add-on %s: Python 2.7 bytecode: %s' % (os.path.basename(PYC), magic == '\x03\xf3\r\n'))
    for role in ('worker', 'player'):
        for case, (label, settings) in enumerate(CASES):
            report = child(role, case)
            wanted_strip = case in (0, 3, 4, 5, 6)
            ok = (not report['failures'] and not report['failed'] and report['finders'] == 1 and
                  report['stripped'] == wanted_strip and report['rays'] == wanted_strip)
            if case == 6:
                raised = any('worker priority active' in line for line in report['lines'])
                ok = ok and raised == (role == 'worker')
            print('%s, %s: %s' % (role, label, 'ok' if ok else 'NOT AS EXPECTED'))
            for line in report['lines']:
                print('    %s' % line)
            if not ok:
                problems.append('%s %s %r' % (role, label, report))
    report = child('worker', 0, True)
    ok = not report['stripped'] and not report['rays'] and not report['failures']
    print('worker, shipped settings, launcher started with detailed diagnostics: %s' % ('ok' if ok else 'NOT AS EXPECTED'))
    for line in report['lines']:
        print('    %s' % line)
    if not ok:
        problems.append('diagnostic launcher')
    print('RESULT load %s' % ('PASS' if not problems else 'FAIL (%s)' % '; '.join(problems)))
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
