import os
import subprocess
import sys

PACK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GAME = os.path.dirname(PACK)
TESTS = os.path.join(PACK, 'tests')
BUILD = os.path.join(PACK, 'build')
PYTHON27 = r'C:\Python27\python.exe'
CLIENT = os.path.join(GAME, '_internal', 'servers', '0.9.22', 'src', 'res', 'scripts', 'client')
STEPS = (
    ('fingerprints', [os.path.join(PACK, 'tools', 'fingerprints.py')]),
    ('load', [os.path.join(TESTS, 'test_load.py')]),
    ('diagnostics', [os.path.join(TESTS, 'test_diagnostics.py'), '--counts', os.path.join(TESTS, 'logged_counts.json')]),
    ('fast_ray', [os.path.join(TESTS, 'test_fast_ray.py')]),
    ('worker_tuning', [os.path.join(TESTS, 'test_worker_tuning.py')]),
    ('fast_ground', [os.path.join(TESTS, 'test_fast_ground.py')]),
    ('clip_ammo_window', [os.path.join(TESTS, 'test_clip_ammo_window.py')]),
    ('mission_prize', [os.path.join(TESTS, 'test_mission_prize.py')]),
    ('player_name', [os.path.join(TESTS, 'test_player_name.py')]),
)


def main():
    client = sys.argv[1] if len(sys.argv) > 1 else CLIENT
    label = sys.argv[2] if len(sys.argv) > 2 else 'installed_source'
    os.makedirs(BUILD, exist_ok=True)
    target = os.path.join(BUILD, 'tests_%s.txt' % label)
    failed = []
    text = ['offline mod client scripts: %s\n' % client]
    for name, command in STEPS:
        done = subprocess.run([PYTHON27, '-B'] + command + ['--client', client], cwd=TESTS, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT)
        output = done.stdout.decode('utf-8', 'replace').replace('\r\n', '\n')
        text.append('== %s (exit %d)\n%s\n' % (name, done.returncode, output))
        if done.returncode:
            failed.append(name)
    text.append('ALL PASS\n' if not failed else 'FAILED: %s\n' % ', '.join(failed))
    with open(target, 'w', encoding='utf-8', newline='\r\n') as handle:
        handle.write(''.join(text))
    print('%s: %s' % (target, 'all pass' if not failed else 'failed: ' + ', '.join(failed)))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
