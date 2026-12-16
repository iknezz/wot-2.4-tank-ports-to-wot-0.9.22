import imp
import math
import os
import random
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
PACK = os.path.dirname(HERE)
SOURCE = os.path.join(PACK, 'addon', 'mod_offline_lan_0922_clip_ammo_window.py')
COMPILED = os.path.join(PACK, 'payload', 'res_mods', '0.9.22.0.1', 'scripts', 'client', 'gui', 'mods',
                        'mod_offline_lan_0922_clip_ammo_window.pyc')
MODULE = 'gui.Scaleform.daapi.view.lobby.hangar.TechnicalMaintenance'
PORTED = (
    ('CAV mod. 71', 70, 4), ('Progetto C50 mod. 66', 42, 4), ('Prototipo 6', 50, 3), ('Caliban', 25, 2),
    ('ST-62 var. 2', 50, 3), ('Object 265T', 50, 3), ('KV-4 Zeitz', 105, 2), ('Object 278', 35, 3),
    ('Mausekonig', 70, 6), ('T-62AV', 50, 3), ('T-72SH', 50, 3), ('Object 287', 43, 4), ('HSTV-L', 54, 4),
    ('XM1-90', 50, 3), ('AMBT', 35, 3), ('Ares 75 MC AAAC', 350, 26), ('Ares 75 ADMAG', 350, 28),
    ('Ares MTB', 300, 17), ('Ares 85 Super', 400, 28), ('Ares 85 MC AAAC', 300, 19), ('IS-3 auto', 28, 3),
    ('Leopard 2K-ST', 58, 3), ('Leopard 2FK', 58, 3), ('Ares 90', 250, 13), ('Ares 90 C', 250, 13),
    ('TF-2 Clark', 1400, 60), ('LOSAT', 21, 4))
STOCK_RULE = (('Progetto M40 mod. 65', 60, 4), ('T57 Heavy', 24, 4), ('Bat.-Chatillon 25 t', 30, 5),
              ('single shot gun', 50, 1))
SEEDS = 10
RUNS = 150
GUARD = 100


class Overflow(Exception):
    pass


def js_round(value):
    return math.floor(value + 0.5)


class Stepper(object):
    def __init__(self):
        self.step, self.low, self.high, self.value, self.changed = 1, 0, 10, 0, None

    def set_maximum(self, value):
        if self.high == value:
            return
        self.high = self.step * math.floor(float(value) / self.step)
        self.set_value(self.value)

    def set_value(self, value):
        value = max(self.low, min(self.high, self.step * js_round(float(value) / self.step)))
        if value == self.value:
            return
        self.value = value
        if self.changed:
            self.changed()


class Slider(object):
    def __init__(self):
        self.low, self.high, self.value, self.snap, self.changed = 0, 10, 0, 1, None

    def set_value(self, value):
        value = max(self.low, min(self.high, value))
        self.value = js_round(float(value) / self.snap) * self.snap
        if self.changed:
            self.changed()


class Row(object):
    depth = [0]

    def __init__(self, count, capacity, step):
        self.count, self.capacity, self.step, self.others, self.listener = count, capacity, step, [], None

    def dispatch(self):
        Row.depth[0] += 1
        try:
            if Row.depth[0] > GUARD:
                raise Overflow()
            if self.listener:
                self.listener()
        finally:
            Row.depth[0] -= 1

    def take(self, value):
        self.count = int(value)
        self.dispatch()

    def set_count(self, value):
        if self.count == value:
            return
        self.count = value
        total = int(self.count)
        biggest = None
        for other in self.others:
            total = int(total + other.count)
            if biggest is None or other.count > biggest.count:
                biggest = other
        if total > self.capacity:
            self.count -= total - self.capacity
            total = self.capacity
        over = max(0, int(total - self.capacity))
        for other in self.others:
            other.take(other.count - (over if other is biggest else 0))
        self.dispatch()


class Renderer(object):
    def __init__(self, row):
        self.row, self.stepper, self.slider = row, Stepper(), Slider()
        row.listener = self.redraw

    def listen(self, on):
        self.stepper.changed = self.from_stepper if on else None
        self.slider.changed = self.from_slider if on else None

    def redraw(self):
        self.listen(False)
        self.stepper.step = self.slider.snap = self.row.step
        self.stepper.set_maximum(self.row.capacity)
        self.slider.high = self.row.capacity
        self.listen(True)
        count = self.row.count
        self.stepper.set_value(count)
        self.slider.set_value(count)

    def from_slider(self):
        if self.stepper.value != self.slider.value:
            self.stepper.set_value(self.slider.value)
            self.row.set_count(self.slider.value)

    def from_stepper(self):
        if self.stepper.value != self.slider.value:
            self.slider.set_value(self.stepper.value)
            self.row.set_count(self.stepper.value)


def window(capacity, step, counts, actions):
    rows = [Row(count, capacity, step) for count in counts]
    for row in rows:
        row.others = [other for other in rows if other is not row]
    renderers = [Renderer(row) for row in rows]
    try:
        for renderer in renderers:
            renderer.redraw()
        for index, value in actions:
            renderer = renderers[index]
            if value == '-':
                renderer.stepper.set_value(renderer.stepper.value - renderer.stepper.step)
            elif value == '+':
                renderer.stepper.set_value(renderer.stepper.value + renderer.stepper.step)
            else:
                renderer.slider.set_value(value)
    except Overflow:
        return None
    return [row.count for row in rows]


def stub_module():
    for name in ('gui', 'gui.Scaleform', 'gui.Scaleform.daapi', 'gui.Scaleform.daapi.view',
                 'gui.Scaleform.daapi.view.lobby', 'gui.Scaleform.daapi.view.lobby.hangar'):
        module = sys.modules.get(name) or types.ModuleType(name)
        module.__path__ = []
        sys.modules[name] = module
    module = types.ModuleType(MODULE)

    class Meta(object):
        def __init__(self):
            self.sent = []

        def as_setDataS(self, data):
            self.sent.append(data)
            return 'flash'

    class TechnicalMaintenance(Meta):
        pass

    class BCTechnicalMaintenance(TechnicalMaintenance):
        pass

    module.Meta = Meta
    module.TechnicalMaintenance = TechnicalMaintenance
    module.BCTechnicalMaintenance = BCTechnicalMaintenance
    sys.modules[MODULE] = module
    return module


def data_for(capacity, clip, gun=1):
    return {'maxAmmo': capacity, 'gunIntCD': gun, 'casseteFieldText': 'clips of %d' % clip,
            'shells': [{'id': str(index), 'step': clip, 'maxAmmo': capacity, 'userCount': count}
                       for index, count in enumerate((capacity, 0, 0))]}


def load_addon(compiled):
    for name in list(sys.modules):
        if name.startswith('mod_offline_lan_0922_clip_ammo_window'):
            del sys.modules[name]
    if compiled:
        return imp.load_compiled('mod_offline_lan_0922_clip_ammo_window', COMPILED)
    return imp.load_source('mod_offline_lan_0922_clip_ammo_window', SOURCE)


def check(condition, text, failures):
    if not condition:
        failures.append(text)
        print('FAIL ' + text)


def random_actions(rng, capacity):
    actions = []
    for _ in range(rng.randint(1, 8)):
        actions.append((rng.randrange(3), rng.choice(['-', '+', capacity, rng.randint(0, capacity), 0])))
    return actions


def flash_runs(capacity, step, seed):
    rng = random.Random(seed)
    loops = over = 0
    for _ in range(RUNS):
        start = rng.choice([[capacity, 0, 0], [0, capacity, 0], [capacity // 2, capacity - capacity // 2, 0]])
        result = window(capacity, step, start, random_actions(rng, capacity))
        if result is None:
            loops += 1
        elif sum(result) > capacity:
            over += 1
    return loops, over


def main():
    sys.setrecursionlimit(20000)
    failures = []
    module = stub_module()
    for compiled in (False, True):
        if compiled and not os.path.isfile(COMPILED):
            check(False, 'compiled add-on missing: %s' % COMPILED, failures)
            continue
        label = 'compiled' if compiled else 'source'
        if 'as_setDataS' in module.TechnicalMaintenance.__dict__:
            delattr(module.TechnicalMaintenance, 'as_setDataS')
        addon = load_addon(compiled)
        addon.init()
        check(addon._state['installed'], '%s: installed' % label, failures)
        first = module.TechnicalMaintenance.__dict__.get('as_setDataS')
        addon._state['installed'] = False
        addon.install()
        check(module.TechnicalMaintenance.__dict__.get('as_setDataS') is first, '%s: second install keeps one wrapper' % label, failures)
        for name, capacity, clip in PORTED:
            data = data_for(capacity, clip)
            view = module.TechnicalMaintenance()
            check(view.as_setDataS(data) == 'flash', '%s %s: stock call result passed on' % (label, name), failures)
            sent = view.sent[0] if view.sent else {}
            steps = set(row['step'] for row in sent.get('shells', []))
            want = addon.divisor(capacity, clip)
            check(sent is data and steps == set([want]), '%s %s: step %r, want %d' % (label, name, steps, want), failures)
            check(capacity % want == 0, '%s %s: step divides the capacity' % (label, name), failures)
            check(sent.get('casseteFieldText') == 'clips of %d' % clip, '%s %s: clip text kept' % (label, name), failures)
        for name, capacity, clip in STOCK_RULE:
            data = data_for(capacity, clip)
            view = module.BCTechnicalMaintenance()
            view.as_setDataS(data)
            check(set(row['step'] for row in data['shells']) == set([clip]), '%s %s: stock step kept' % (label, name), failures)
        for odd in (None, 'text', {'shells': None}, {'shells': ['x', None, {'step': 'four', 'maxAmmo': 70}]},
                    {'maxAmmo': 70, 'shells': [{'step': 4}]}):
            view = module.TechnicalMaintenance()
            try:
                view.as_setDataS(odd)
                passed = view.sent and view.sent[0] is odd
            except Exception as error:
                passed = False
                print('  %r raised %r' % (odd, error))
            check(passed, '%s: odd data %r passed on unchanged in kind' % (label, odd), failures)
        print('%s: %d ported guns, %d stock-rule guns, 5 odd inputs checked' % (label, len(PORTED), len(STOCK_RULE)))
    loops_clip = loops_fit = over_fit = 0
    for name, capacity, clip in PORTED:
        fitted = addon.divisor(capacity, clip)
        clip_loops = sum(flash_runs(capacity, clip, seed)[0] for seed in range(SEEDS))
        fit = [flash_runs(capacity, fitted, seed) for seed in range(SEEDS)]
        fit_loops, fit_over = sum(row[0] for row in fit), sum(row[1] for row in fit)
        loops_clip += clip_loops
        loops_fit += fit_loops
        over_fit += fit_over
        print('  %-20s %4d rounds, clip %2d: window loops in %4d of %d runs with the clip step, %d with step %d'
              % (name, capacity, clip, clip_loops, SEEDS * RUNS, fit_loops, fitted))
    check(window(70, 4, [70, 0, 0], []) is None, 'the CAV window loops with the clip step at once', failures)
    check(window(70, 2, [70, 0, 0], [(0, '-'), (1, '+'), (2, '+')]) == [68, 2, 0], 'the CAV window with step 2', failures)
    check(loops_clip > 0, 'the replayed window loops with the clip step', failures)
    check(loops_fit == 0 and over_fit == 0, 'no loop and no overfill with the fitted step', failures)
    for name, capacity, clip in STOCK_RULE:
        loops = sum(flash_runs(capacity, clip, seed)[0] for seed in range(SEEDS))
        check(loops == 0, '%s: the stock rule never loops (%d)' % (name, loops), failures)
    print('replayed window: %d loops with the clip step, %d with the fitted step, %d overfilled'
          % (loops_clip, loops_fit, over_fit))
    print('ALL PASS' if not failures else 'FAILED: %d' % len(failures))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
