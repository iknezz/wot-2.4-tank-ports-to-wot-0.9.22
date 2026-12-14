import io
import json
import re
import sys

PAIR = re.compile(r'(\w+)=([^\s]+)')
STAMP = re.compile(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+)')
ECHO = re.compile(r'BOT SHOT TIMING stage=echo .*?echo_wait_ms=([0-9.]+)')
POSE = re.compile(r'BOT SHOT POSE READY .*?wait_ms=([0-9.]+)')
DISPLAY = re.compile(r'"display_delay_us":([0-9.]+)')
ADDON = '[Engine Updates] '
STAGES = ('bots_update', 'bot_events', 'bot_present', 'local', 'sync', 'house', 'spot', 'critical', 'outline',
          'prewarm', 'lock')


def fields(text):
    return dict(PAIR.findall(text))


def first(value):
    return float(value.split('/')[0])


def part(value, index):
    return float(value.split('/')[index])


def percentile(values, share):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(share * (len(ordered) - 1))))]


def read(path):
    windows = []
    extra = {'echo': [], 'pose': [], 'display': [], 'replay': [], 'addon': [], 'lane': []}
    current = None
    parts = {}
    with io.open(path, 'r', encoding='utf-8', errors='replace') as handle:
        for line in handle:
            if ADDON in line:
                extra['addon'].append(line.split(ADDON, 1)[1].strip())
                continue
            if 'PERF summary ' in line:
                row = fields(line.split('PERF summary ', 1)[1])
                stamp = STAMP.match(line)
                current = {'summary': row, 'stages': {}, 'poll': {}, 'stamp': stamp.group(1) if stamp else ''}
                windows.append(current)
            elif 'PERF stages_ms_avg_max ' in line and current is not None:
                current['stages'] = fields(line.split('PERF stages_ms_avg_max ', 1)[1])
            elif 'PERF lan_poll ' in line and current is not None:
                current['poll'] = fields(line.split('PERF lan_poll ', 1)[1])
            elif 'PERF combat_summary_part ' in line:
                stamp = STAMP.match(line)
                try:
                    piece = json.loads(line.split('PERF combat_summary_part ', 1)[1])
                    parts.setdefault(stamp.group(1) if stamp else '', []).append((int(piece['part']), piece['data']))
                except (ValueError, KeyError, TypeError):
                    pass
            elif 'BOT SHOT TIMING stage=echo' in line:
                found = ECHO.search(line)
                if found:
                    extra['echo'].append(float(found.group(1)))
            elif 'BOT SHOT POSE READY' in line:
                found = POSE.search(line)
                if found:
                    extra['pose'].append(float(found.group(1)))
            elif 'BOT FIRE PRESENT' in line:
                found = DISPLAY.search(line)
                if found:
                    extra['display'].append(float(found.group(1)) / 1000.0)
            elif 'REPLAY_PROCESS ' in line and '"capture_ms_avg"' in line:
                try:
                    extra['replay'].append(json.loads(line.split('REPLAY_PROCESS ', 1)[1]))
                except ValueError:
                    pass
    for stamp in sorted(parts):
        text = ''.join(body for head, body in sorted(parts[stamp]))
        for found in re.finditer(r'"completed_wait"\s*:\s*(\{[^{}]*\})', text):
            try:
                wait = json.loads(found.group(1))
            except ValueError:
                continue
            if wait.get('count'):
                extra['lane'].append(wait)
    return windows, extra


def weighted(windows, getter):
    total = 0.0
    weight = 0.0
    for window in windows:
        try:
            value = getter(window)
            samples = float(window['summary'].get('samples', 0))
        except (KeyError, ValueError, IndexError):
            continue
        total += value * samples
        weight += samples
    return total / weight if weight else None


def summarise(path, phase, roles):
    windows, extra = read(path)
    result = {'path': path, 'extra': extra, 'roles': {}}
    for role in roles:
        chosen = [w for w in windows if w['summary'].get('role') == role and
                  (phase == 'all' or w['summary'].get('phase') == phase) and int(w['summary'].get('samples', 0)) > 0]
        if not chosen:
            continue
        row = {'windows': len(chosen), 'maps': sorted(set(w['summary'].get('map', '?') for w in chosen))}
        seconds = sum(float(w['summary'].get('seconds', 0)) for w in chosen)
        samples = sum(float(w['summary'].get('samples', 0)) for w in chosen)
        row['seconds'] = seconds
        row['fps'] = samples / seconds if seconds else None
        row['fps_worst_window'] = min(float(w['summary'].get('fps', 0)) for w in chosen)
        row['gap_p50'] = percentile([part(w['summary']['gap_ms_p50_p95_p99_max'], 0) for w in chosen], 0.5)
        row['gap_p95'] = percentile([part(w['summary']['gap_ms_p50_p95_p99_max'], 1) for w in chosen], 0.5)
        row['gap_p99'] = percentile([part(w['summary']['gap_ms_p50_p95_p99_max'], 2) for w in chosen], 0.5)
        row['gap_max'] = max(part(w['summary']['gap_ms_p50_p95_p99_max'], 3) for w in chosen)
        row['python_avg'] = weighted(chosen, lambda w: first(w['summary']['exec_ms_avg_max']))
        row['python_p95'] = percentile([part(w['summary']['python_ms_p50_p95_p99_max'], 1) for w in chosen], 0.5)
        row['engine_avg'] = weighted(chosen, lambda w: first(w['summary']['outside_ms_avg_max']))
        row['sim_caps_share'] = (sum(float(w['summary'].get('sim_caps', 0)) for w in chosen) / samples) if samples else None
        over = [w['summary'].get('over_50_67_100', '0/0/0').split('/') for w in chosen]
        row['over_100_share'] = (sum(float(item[2]) for item in over) / samples) if samples else None
        row['stages'] = {}
        for stage in STAGES:
            value = weighted(chosen, lambda w: first(w['stages'][stage]))
            if value is not None:
                row['stages'][stage] = value
        for name in ('poll', 'handle', 'notify'):
            value = weighted(chosen, lambda w: first(w['poll'][name]))
            if value is not None:
                row['stages']['lan_' + name] = value
        result['roles'][role] = row
    return result


def number(value, digits=2):
    return '-' if value is None else ('%.' + str(digits) + 'f') % value


def change(before, after):
    if before is None or after is None or not before:
        return ''
    return '%+.1f%%' % ((after - before) / before * 100.0)


def rows_for(row):
    rows = [
        ('measured seconds', row['seconds'], 0), ('frames per second', row['fps'], 1),
        ('frames per second, worst 30 s window', row['fps_worst_window'], 1),
        ('frame gap ms, median', row['gap_p50'], 2), ('frame gap ms, p95', row['gap_p95'], 2),
        ('frame gap ms, p99', row['gap_p99'], 2), ('frame gap ms, longest', row['gap_max'], 1),
        ('mod Python ms per frame', row['python_avg'], 2), ('mod Python ms per frame, p95', row['python_p95'], 2),
        ('game engine ms per frame', row['engine_avg'], 2),
        ('share of frames over 100 ms', None if row['over_100_share'] is None else row['over_100_share'] * 100.0, 1),
        ('share of frames with capped simulation time', None if row['sim_caps_share'] is None else row['sim_caps_share'] * 100.0, 1)]
    for stage in STAGES + ('lan_poll', 'lan_handle', 'lan_notify'):
        if stage in row['stages']:
            rows.append(('stage %s ms per frame' % stage, row['stages'][stage], 3))
    return rows


def extra_rows(extra):
    rows = []
    for key, label in (('echo', 'bot shot echo wait ms'), ('pose', 'bot shot pose wait ms'),
                       ('display', 'bot shot display delay ms')):
        values = extra[key]
        rows.append((label + ', count', float(len(values)) if values else None, 0))
        rows.append((label + ', median', percentile(values, 0.5), 1))
        rows.append((label + ', p95', percentile(values, 0.95), 1))
    lanes = [item for item in extra['lane'] if isinstance(item, dict)]
    for key, label in (('p50_ms', 'median'), ('p95_ms', 'p95'), ('max_kept_ms', 'longest')):
        values = [float(item[key]) for item in lanes if isinstance(item.get(key), (int, float))]
        rows.append(('firing lane queue wait ms, %s' % label,
                     max(values) if values and key == 'max_kept_ms' else percentile(values, 0.5), 0))
    if extra['replay']:
        last = extra['replay'][-1]
        rows.append(('replay recording ms per record', float(last.get('capture_ms_avg', 0.0)), 3))
        rows.append(('replay recording ms, longest', float(last.get('capture_ms_max', 0.0)), 2))
    return rows


def table(title, before_rows, after_rows):
    print(title)
    after = dict((label, value) for label, value, digits in after_rows) if after_rows is not None else None
    for label, value, digits in before_rows:
        if after is None:
            if value is not None:
                print('  %-52s %12s' % (label, number(value, digits)))
        else:
            other = after.get(label)
            if value is not None or other is not None:
                print('  %-52s %12s %12s %9s' % (label, number(value, digits), number(other, digits), change(value, other)))
    print('')


def option(argv, name, default):
    for index, value in enumerate(argv):
        if value == name and index + 1 < len(argv):
            return argv[index + 1]
    return default


def main(argv):
    paths = []
    skip = False
    for value in argv[1:]:
        if skip:
            skip = False
        elif value in ('--phase',):
            skip = True
        elif not value.startswith('--'):
            paths.append(value)
    if not paths or len(paths) > 2:
        print('use: perf_report.py <log> [<log after>] [--phase live|all]')
        print('logs: offline-worker-python.log (bot simulation) and offline-player-python.log (your game) in the game folder')
        return 2
    phase = option(argv, '--phase', 'live')
    reports = [summarise(path, phase, ('worker', 'guest', 'host', 'offline')) for path in paths]
    for report in reports:
        print('%s' % report['path'])
        for line in report['extra']['addon'][:12]:
            print('  add-on: %s' % line)
        if not report['extra']['addon']:
            print('  add-on: no Engine Updates line in this log')
        print('')
    roles = [role for role in ('worker', 'guest', 'host', 'offline') if any(role in report['roles'] for report in reports)]
    if not roles:
        print('no PERF summary line of phase %s in the log' % phase)
        return 1
    for role in roles:
        name = 'bot simulation (hidden worker)' if role == 'worker' else 'player game (%s)' % role
        first_row = reports[0]['roles'].get(role)
        if len(reports) == 1:
            if first_row:
                table('%s, %d windows, maps %s' % (name, first_row['windows'], ', '.join(first_row['maps'])),
                      rows_for(first_row), None)
        else:
            second_row = reports[1]['roles'].get(role)
            if first_row and second_row:
                print('%-54s %12s %12s %9s' % ('', 'before', 'after', 'change'))
                table('%s, %d and %d windows' % (name, first_row['windows'], second_row['windows']),
                      rows_for(first_row), rows_for(second_row))
    if len(reports) == 1:
        table('shots and recording', extra_rows(reports[0]['extra']), None)
    else:
        table('shots and recording', extra_rows(reports[0]['extra']), extra_rows(reports[1]['extra']))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
