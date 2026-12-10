import sys, os, json, glob, math, copy, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bwxml, strip_props, mo, port_defs, port_text
from bwxml import Node

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
BUILD = os.path.join(PORTS, 'build')
SRC = os.path.join(BUILD, 'src091', 'vehicles')
STOCK = os.path.join(BUILD, 'stock', 'scripts', 'item_defs', 'vehicles')
OUT = os.path.join(BUILD, 'defs', 'scripts', 'item_defs', 'vehicles')
TEXT_OUT = os.path.join(BUILD, 'defs', 'text', 'lc_messages')
TEXT091 = r'D:\World_of_Tanks_0.09.01.00.00_EU_0719_HD\res\text\lc_messages'
TEXT0922 = os.path.join(GAME, 'res', 'text', 'lc_messages')
SECTION = {'germany': 'germany_vehicles', 'uk': 'gb_vehicles', 'france': 'france_vehicles', 'usa': 'usa_vehicles', 'ussr': 'ussr_vehicles', 'china': 'china_vehicles', 'japan': 'japan_vehicles'}
SHOT_KEYS = ('defaultPortion', 'speed', 'gravity', 'maxDistance', 'piercingPower')
SHELL_KEYS = ('kind', 'caliber', 'damage/armor', 'damage/devices', 'explosionRadius')
ITEM_KEYS = {'engines': ('power', 'weight', 'fireStartingChance', 'maxHealth'), 'radios': ('distance', 'weight', 'maxHealth'), 'fuelTanks': ('weight', 'maxHealth')}
DEFAULT_TRANSITION = math.degrees(0.4)
SMPL_POWER_FACTOR = 1.05728
TEXT_KEYS = []
DROP_TAGS = ('secret', 'unrecoverable', 'special', 'HD', 'disabledInRoaming', 'inGame')
GUN_KEEP = ('maxAmmo', 'unlocks', 'armor', 'pitchLimits', 'turretYawLimits', 'shotDispersionRadius', 'reloadTime', 'aimingTime', 'shotDispersionFactors', 'clip', 'models', 'hitTester', 'emblemSlots', 'animateEmblemSlots')


def num(x):
    s = ('%.6f' % x).rstrip('0').rstrip('.')
    return s if s not in ('-0', '') else '0'


def text_of(node, path, default=None):
    n = node.get(path)
    return n.text.strip() if n is not None else default


def model_box(packages, model_rel):
    model = bwxml.loads(packages.read(model_rel), model_rel)
    base = text_of(model, 'nodefullVisual') or text_of(model, 'nodelessVisual')
    for ext in ('.visual_processed', '.visual'):
        if base and packages.has(base + ext):
            visual = bwxml.loads(packages.read(base + ext), base + ext)
            low = [float(x) for x in text_of(visual, 'boundingBox/min').split()]
            high = [float(x) for x in text_of(visual, 'boundingBox/max').split()]
            return [h - l for l, h in zip(low, high)]
    raise SystemExit('no visual for %s' % model_rel)


def matrix_rows(node):
    rows = [node.get('row%d' % i) for i in range(4)]
    if all(r is not None for r in rows):
        values = [float(x) for r in rows for x in r.text.split()]
    else:
        values = [float(x) for x in node.text.split()]
    if len(values) != 12:
        raise SystemExit('transform with %d values' % len(values))
    return [values[i:i + 3] for i in range(0, 12, 3)]


def scaled_decals(template_decals, ratio):
    out = Node('AODecals')
    for decal in template_decals.children:
        rows = matrix_rows(decal.get('transform'))
        rows = [[v * ratio[i] for v in rows[i]] for i in range(3)] + [[v * r for v, r in zip(rows[3], ratio)]]
        transform = Node('transform', children=[Node('row%d' % i, ' '.join(bwxml.f32(v) for v in row)) for i, row in enumerate(rows)])
        out.children.append(Node(decal.name, children=[transform]))
    return out


def hit_tester(owner):
    ht = owner.get('hitTester')
    if ht is None:
        return
    path = ht.get('collisionModel')
    if path is None:
        return
    p = path.text.strip()
    ht.children = [Node('collisionModelServer', p), Node('collisionModelClient', p.replace('/collision/', '/collision_client/'))]


def curve(lo, regions, transition):
    points = []
    for start, end, value in regions:
        points.append((start, end, value))
    xs = [(0.0, lo)]
    for start, end, value in sorted(points):
        a = (start - transition) / 360.0
        b = start / 360.0
        c = end / 360.0
        d = (end + transition) / 360.0
        xs += [(a, lo), (b, value), (c, value), (d, lo)]
    xs.append((1.0, lo))
    out = []
    for x, v in xs:
        x = min(1.0, max(0.0, x))
        if out and abs(out[-1][0] - x) < 1e-9:
            out[-1] = (x, v)
            continue
        out.append((x, v))
    return ' '.join('%s %s' % (num(x), num(v)) for x, v in out)


def pitch_limits(gun):
    pl = gun.get('pitchLimits')
    extra = gun.get('extraPitchLimits')
    gun.remove('extraPitchLimits')
    if pl is None or pl.get('minPitch') is not None:
        return
    lo, hi = [float(x) for x in pl.text.split()]
    low_regions, high_regions = [], []
    transition = DEFAULT_TRANSITION
    if extra is not None:
        t = extra.get('transition')
        if t is not None:
            transition = float(t.text)
        for key, center in (('front', 0.0), ('back', 180.0)):
            e = extra.get(key)
            if e is None:
                continue
            pmin, pmax, half = [float(x) for x in e.text.split()]
            spans = [(center - half, center + half)] if center else []
            if not center:
                spans = [(-half, half), (360.0 - half, 360.0 + half)]
            for s, en in spans:
                if pmin != lo:
                    low_regions.append((s, en, pmin))
                if pmax != hi:
                    high_regions.append((s, en, pmax))
    pl.text = ''
    pl.children = [Node('minPitch', curve(lo, low_regions, transition) if low_regions else '0 %s 1 %s' % (num(lo), num(lo))),
                   Node('maxPitch', curve(hi, high_regions, transition) if high_regions else '0 %s 1 %s' % (num(hi), num(hi)))]


class Nation(object):
    def __init__(self, nation):
        self.nation = nation
        self.cache = {}
        self.notes = []

    def path(self, rel):
        out = os.path.join(OUT, self.nation, rel)
        return out if os.path.exists(out) else os.path.join(STOCK, self.nation, rel)

    def file(self, rel):
        if rel not in self.cache:
            self.cache[rel] = port_defs.load(self.path(rel))
        return self.cache[rel]

    def src(self, rel):
        return port_defs.load(os.path.join(SRC, self.nation, rel))

    def save(self, rel):
        bwxml.save(os.path.join(OUT, self.nation, rel), self.file(rel), os.path.basename(rel))


class Retro(object):
    def __init__(self, config):
        self.cfg = json.load(open(config, encoding='utf-8'))
        self.veh = self.cfg['vehicle']
        self.nation = os.path.basename(os.path.dirname(glob.glob(os.path.join(SRC, '*', self.cfg['source'] + '.xml'))[0]))
        self.n = Nation(self.nation)
        self.notes = self.n.notes
        self.v = self.n.src(self.cfg['source'] + '.xml')
        self.t = port_defs.load(os.path.join(STOCK, self.nation, self.cfg['template'] + '.xml'))
        self.rename = dict(self.cfg.get('rename', {}))
        self.newid = int(self.cfg['newid'])
        self.old_folder = None

    def free_id(self, comp, wanted, where):
        used = set(int(x.text) for x in comp.get('ids').children)
        while wanted in used:
            wanted += 1
        return wanted

    def components(self):
        v = self.v
        for f, items in (('chassis', v.get('chassis').children), ('turrets', v.get('turrets0').children)):
            c = self.n.file('components/%s.xml' % f)
            for item in items:
                name = self.rename.get(item.name, item.name)
                if c.get('ids').get(name) is not None:
                    raise SystemExit('%s %s already has an id' % (f, name))
                i = self.free_id(c, self.newid, f)
                c.get('ids').add(name, str(i))
                self.notes.append('%s %s id %d' % (f, name, i))
            self.n.save('components/%s.xml' % f)
        self.guns()
        for f in ('engines', 'radios', 'fuelTanks'):
            self.items(f)

    def guns(self):
        guns = []
        for t in self.v.get('turrets0').children:
            for g in t.get('guns').children:
                if g.name not in guns:
                    guns.append(g.name)
        old = self.n.src('components/guns.xml')
        new = self.n.file('components/guns.xml')
        old_shells = self.n.src('components/shells.xml')
        new_shells = self.n.file('components/shells.xml')
        changed = False
        for name in guns:
            o = old.get('shared').get(name)
            s = new.get('shared').get(name)
            if s is None:
                raise SystemExit('gun %s is not in 0.9.22' % name)
            diffs = []
            for shot in o.get('shots').children:
                for key in SHELL_KEYS:
                    a, b = text_of(old_shells.get(shot.name), key), text_of(new_shells.get(shot.name), key) if new_shells.get(shot.name) is not None else None
                    if a != b:
                        raise SystemExit('shell %s %s is %s in 0.9.1 but %s in 0.9.22' % (shot.name, key, a, b))
                ns = s.get('shots').get(shot.name)
                if ns is None:
                    raise SystemExit('gun %s has no shot %s in 0.9.22' % (name, shot.name))
                for key in SHOT_KEYS:
                    a, b = text_of(shot, key), text_of(ns, key)
                    if a is not None and (b is None or [float(x) for x in a.split()] != [float(x) for x in b.split()]):
                        diffs.append((shot.name, key, a, b))
            if not diffs:
                self.notes.append('gun %s: 0.9.22 has it with the same shots' % name)
                continue
            copy_name = name + '_R'
            if new.get('ids').get(copy_name) is None:
                item = s.copy()
                item.name = copy_name
                for shot_name, key, a, b in diffs:
                    item.get('shots').get(shot_name).set(key, a)
                i = self.free_id(new, self.newid, 'guns')
                new.get('ids').add(copy_name, str(i))
                new.get('shared').children.append(item)
                changed = True
                self.notes.append('gun %s: copy %s (id %d) with the 0.9.1 shots: %s' % (name, copy_name, i, '; '.join('%s %s %s (0.9.22 %s)' % d for d in diffs)))
            self.rename[name] = copy_name
        if changed:
            self.n.save('components/guns.xml')

    def items(self, f):
        old = self.n.src('components/%s.xml' % f)
        new = self.n.file('components/%s.xml' % f)
        known = set()
        for path in glob.glob(os.path.join(STOCK, '*', 'components', f + '.xml')):
            for it in port_defs.load(path).get('shared').children:
                known.update(c.name for c in it.children)
        changed = False
        for item in self.v.get(f).children:
            name = item.name
            o = old.get('shared').get(name)
            s = new.get('shared').get(name)
            if s is not None:
                diffs = [(k, text_of(o, k), text_of(s, k)) for k in ITEM_KEYS[f] if text_of(o, k) != text_of(s, k)]
                if diffs:
                    raise SystemExit('%s %s differs: %s' % (f, name, diffs))
                self.notes.append('%s %s: 0.9.22 has it with the same values' % (f, name))
                continue
            ref_name = self.cfg.get('sound', {}).get(name)
            if ref_name is None:
                raise SystemExit('%s %s is not in 0.9.22 and has no "sound" reference' % (f, name))
            ref = new.get('shared').get(ref_name)
            port = o.copy()
            dropped = [c.name for c in port.children if c.name not in known]
            port.remove(*dropped)
            for k in ('wwsoundPC', 'wwsoundNPC', 'rpm_min', 'rpm_max'):
                r = ref.get(k)
                if r is not None:
                    port.set(k, r.text)
            i = self.free_id(new, self.newid, f)
            new.get('ids').add(name, str(i))
            new.get('shared').children.append(port)
            TEXT_KEYS.extend(c.text.strip() for c in port.children if c.text.strip().startswith('#'))
            changed = True
            self.notes.append('%s %s: ported from 0.9.1 (id %d), sounds and rpm from %s, left out %s' % (f, name, i, ref_name, ', '.join(dropped) or 'nothing'))
        if changed:
            self.n.save('components/%s.xml' % f)

    def vehicle_list(self):
        c = self.n.file('list.xml')
        if c.get(self.veh) is not None:
            raise SystemExit('%s is already in list.xml' % self.veh)
        vehid = int(self.cfg['vehid'])
        if vehid > 255 or any(int(x.get('id').text) == vehid for x in c.children if x.get('id') is not None):
            raise SystemExit('vehicle id %d is taken or too big' % vehid)
        src = self.n.src('list.xml').get(self.cfg['source']) or next(x for x in self.n.src('list.xml').children if x.name.lower() == self.cfg['source'].lower())
        sec = SECTION[self.nation]
        e = c.add(self.veh)
        e.add('id', str(vehid))
        e.add('userString', '#%s:%s' % (sec, self.veh))
        e.add('description', '#%s:%s_descr' % (sec, self.veh))
        e.add('shortUserString', '#%s:%s_short' % (sec, self.veh))
        e.add('price', str(self.cfg['price']))
        tags = [x for x in self.cfg['tags'].split() if x not in DROP_TAGS]
        e.add('tags', ' '.join(tags))
        e.add('level', src.get('level').text.strip())
        self.n.save('list.xml')

    def relocate(self, node):
        for c in node.children:
            t = c.text.strip()
            if t.startswith(self.old_folder + '/'):
                c.text = self.cfg['folder'] + t[len(self.old_folder):]
            self.relocate(c)

    def vehicle(self):
        v, t = self.v, self.t
        self.old_folder = '/'.join(v.get('hull/models/undamaged').text.strip().split('/')[:3])
        self.relocate(v)
        out = Node('root')
        for k in ('crew', 'speedLimits'):
            out.children.append(v.get(k))
        out.children.append(t.get('invisibility').copy())
        for k in ('repairCost', 'crewXpFactor'):
            out.children.append(v.get(k))
        cam = v.get('camouflage')
        mask = text_of(cam, 'exclusionMask', '')
        tiling = text_of(cam, 'tiling', '1 1 0 0')
        cam.children = [x for x in cam.children if x.name == 'priceFactor'] + [Node('tiling', tiling), Node('exclusionMask', '')]
        out.children.append(cam)
        hull = v.get('hull')
        hit_tester(hull)
        if mask.endswith('_CM.dds'):
            hull.add('hangarShadowTexture', mask[:-len('_CM.dds')] + '_HangarShadowMap.dds')
        out.children.append(hull)
        chassis = v.get('chassis')
        tch = t.get('chassis').children[0]
        for ch in chassis.children:
            ch.name = self.rename.get(ch.name, ch.name)
            hit_tester(ch)
            ch.remove('soundPC', 'soundNPC')
            for k in ('wwsoundPC', 'wwsoundNPC'):
                ch.add(k, text_of(tch, k), before='hullPosition')
            eff = tch.get('effects')
            if eff is not None:
                idx = next(i for i, x in enumerate(ch.children) if x.name == 'effects')
                ch.children[idx] = eff.copy()
            tr = ch.get('tracks')
            if tr is not None and tr.get('lodDist') is not None:
                tr.get('lodDist').text = text_of(tch, 'tracks/lodDist', 'MEDIUM_TRACK')
            r = ch.get('rotationIsAroundCenter')
            if r is not None:
                r.text = r.text.strip().lower()
            if ch.get('AODecals') is None:
                self.ao_decals(ch, tch)
        out.children.append(chassis)
        turrets = v.get('turrets0')
        tt = t.get('turrets0').children[0]
        tg = tt.get('guns').children[0]
        for tu in turrets.children:
            tu.name = self.rename.get(tu.name, tu.name)
            hit_tester(tu)
            turret_tiling = text_of(tu, 'camouflage/tiling', tiling)
            tu.remove('turretRotatorSoundManual', 'turretRotatorSoundGear', 'camouflage')
            for k in ('wwturretRotatorSoundManual', 'wwturretRotatorSoundGear'):
                if tt.get(k) is not None:
                    tu.add(k, text_of(tt, k))
            if tt.get('ceilless') is not None and tu.get('ceilless') is None:
                tu.children.insert(0, Node('ceilless', text_of(tt, 'ceilless')))
            tu.add('camouflage', children=[Node('exclusionMask', ''), Node('tiling', turret_tiling)])
            for g in tu.get('guns').children:
                g.name = self.rename.get(g.name, g.name)
                hit_tester(g)
                gun_tiling = text_of(g, 'camouflage/tiling', turret_tiling)
                pitch_limits(g)
                u = g.get('unlocks')
                if u is not None:
                    for x in u.children:
                        x.text = self.rename.get(x.text.strip(), x.text.strip())
                dropped = [c.name for c in g.children if c.name not in GUN_KEEP and c.name != 'camouflage']
                g.children = [c for c in g.children if c.name in GUN_KEEP]
                for k in ('invisibilityFactorAtShot',):
                    if tg.get(k) is not None:
                        g.add(k, text_of(tg, k))
                if g.get('clip') is not None and tg.get('reloadEffect') is not None:
                    g.add('reloadEffect', text_of(tg, 'reloadEffect'))
                g.add('camouflage', children=[Node('exclusionMask', ''), Node('tiling', gun_tiling)])
                if dropped:
                    self.notes.append('gun %s on %s: left out %s' % (g.name, tu.name, ', '.join(dropped)))
        out.children.append(turrets)
        for k in ('engines', 'fuelTanks', 'radios'):
            sec = v.get(k)
            for c in sec.children:
                c.name = self.rename.get(c.name, c.name)
            out.children.append(sec)
        out.children.append(self.physics())
        out.children.append(Node('clientAdjustmentFactors'))
        out.children.append(t.get('effects').copy())
        out.children.append(v.get('emblems'))
        self.out_vehicle = out
        bwxml.save(os.path.join(OUT, self.nation, self.veh + '.xml'), out, self.veh + '.xml')

    def ao_decals(self, ch, tch):
        from retro_models import Packages, OLD_PACKAGES, NEW_PACKAGES, OLD_INDEX, NEW_INDEX
        template_decals = tch.get('AODecals')
        if template_decals is None or not template_decals.children:
            raise SystemExit('template %s has no AODecals for %s' % (self.cfg['template'], ch.name))
        mine = text_of(ch, 'models/undamaged')
        old = self.old_folder + mine[len(self.cfg['folder']):] if mine.startswith(self.cfg['folder'] + '/') else mine
        old_packages = Packages(OLD_PACKAGES, OLD_INDEX)
        new_packages = Packages(NEW_PACKAGES, NEW_INDEX)
        try:
            source = model_box(old_packages, old)
            template = model_box(new_packages, text_of(tch, 'models/undamaged'))
        finally:
            old_packages.close()
            new_packages.close()
        ratio = [s / t for s, t in zip(source, template)]
        ch.children.insert(next(i for i, x in enumerate(ch.children) if x.name == 'hullPosition') + 1, scaled_decals(template_decals, ratio))
        self.notes.append('chassis %s: AODecals from %s scaled %s (0.9.1 has none; CompoundAppearance reads the first one)' % (
            ch.name, self.cfg['template'], ' '.join('%.3f' % r for r in ratio)))

    def physics(self):
        t = self.t
        tph = t.get('physics/detailed')
        engines = self.n.file('components/engines.xml').get('shared')
        factor = SMPL_POWER_FACTOR
        ph = Node('physics')
        det = ph.add('detailed')
        es = det.add('engines')
        for e in self.v.get('engines').children:
            power = float(engines.get(e.name).get('power').text)
            es.add(e.name, children=[Node('smplEnginePower', num(power * factor))])
        rf = text_of(tph.get('chassis').children[0], 'grounds/ground/medium/rollingFriction')
        cs = det.add('chassis')
        for ch in self.v.get('chassis').children:
            cs.add(ch.name, children=[Node('grounds', children=[Node(k, children=[Node('medium', children=[Node('rollingFriction', rf)])]) for k in port_defs.GROUNDS])])
        self.notes.append('physics: smplEnginePower = engine power x %.5f, rollingFriction %s (from %s)' % (factor, rf, self.cfg['template']))
        return ph

    def unlock(self):
        u = self.cfg.get('unlock')
        if not u:
            return
        rel = u['vehicle'] + '.xml'
        path = os.path.join(OUT, self.nation, rel)
        if not os.path.exists(path):
            path = os.path.join(STOCK, self.nation, rel)
        data = open(path, 'rb').read()
        head, names, root = strip_props.parse(data)

        def kid(n, name):
            return next((c for c in n.children if c.name == name), None)

        def walk(n):
            for c in n.children:
                yield c
                for x in walk(c):
                    yield x
        sample_vehicle = next((c for c in walk(root) if c.name == 'vehicle' and c.element and kid(c, 'cost') is not None), None)
        sample_unlocks = next((c for c in walk(root) if c.name == 'unlocks'), None)
        if sample_vehicle is None or sample_unlocks is None:
            raise SystemExit('%s has no vehicle unlock to copy the shape of' % rel)
        turret = kid(kid(root, 'turrets0'), u['turret'])
        gun = kid(kid(turret, 'guns'), u['gun'])
        unlocks = kid(gun, 'unlocks')
        if unlocks is None:
            unlocks = strip_props.Raw('unlocks', sample_unlocks.kind, b'', True, [])
            gun.children.insert(1, unlocks)
        if any(c.name == 'vehicle' and c.text() == self.veh for c in unlocks.children):
            raise SystemExit('%s already unlocks %s' % (rel, self.veh))
        entry = copy.deepcopy(sample_vehicle)
        entry.raw = self.veh.encode('latin1')
        cost = kid(entry, 'cost')
        cost.raw = struct.pack('<i', int(u['cost'])) if cost.kind == 2 else str(u['cost']).encode('latin1')
        if u.get('first'):
            unlocks.children.insert(0, entry)
        else:
            unlocks.children.append(entry)
        out = strip_props.encode(head, names, root)
        os.makedirs(os.path.join(OUT, self.nation), exist_ok=True)
        open(os.path.join(OUT, self.nation, rel), 'wb').write(out)
        back = bwxml.loads(out)
        got = [(c.name, c.text) for c in back.get('turrets0').get(u['turret']).get('guns').get(u['gun']).get('unlocks').children]
        self.notes.append('%s: %s/%s unlocks %s' % (rel, u['turret'], u['gun'], ', '.join('%s %s' % x for x in got)))

    def check(self):
        class Probe(object):
            pass
        p = Probe()
        p.stock, p.out, p.veh = STOCK, os.path.join(OUT, self.nation), self.veh
        port_defs.Port.check(p)

    def run(self):
        self.components()
        self.vehicle_list()
        self.vehicle()
        self.unlock()
        print('%s (%s, from 0.9.1 %s):' % (self.veh, self.nation, self.cfg['source']))
        for n in self.notes:
            print('  ' + n)
        self.check()


def texts(configs):
    by_nation = {}
    for cfg_path in configs:
        cfg = json.load(open(cfg_path, encoding='utf-8'))
        nation = os.path.basename(os.path.dirname(glob.glob(os.path.join(SRC, '*', cfg['source'] + '.xml'))[0]))
        by_nation.setdefault(nation, []).append(cfg)
    for nation, cfgs in by_nation.items():
        sec = SECTION[nation]
        base = mo.read(os.path.join(TEXT0922, sec + '.mo'))
        old = mo.read(os.path.join(TEXT091, sec + '.mo'))
        added = []
        for cfg in cfgs:
            veh = cfg['vehicle']
            tx = cfg['text']
            for key, value in ((veh, tx['name']), (veh + '_short', tx['short']), (veh + '_descr', old.get(tx['descr']) or base.get(tx['descr']))):
                if value is None:
                    raise SystemExit('no text for %s' % key)
                base[key] = value
                added.append(key)
        import re
        bodies = [open(os.path.join(OUT, nation, cfg['vehicle'] + '.xml'), encoding='utf-8').read() for cfg in cfgs] + TEXT_KEYS
        for body in bodies:
            for key in re.findall(r'#%s:([^\s<]+)' % sec, body):
                if key in base:
                    continue
                if key in old:
                    base[key] = old[key]
                    added.append(key)
                else:
                    print('  %s: no text for %s in either client' % (sec, key))
        out = os.path.join(TEXT_OUT, sec + '.mo')
        port_text.write(out, base)
        check = mo.read(out)
        if any(check.get(k) != base[k] for k in base):
            raise SystemExit('%s does not read back the same' % out)
        print('%s.mo: %d strings, added %s' % (sec, len(check), ', '.join('%s = %r' % (k, check[k][:60]) for k in added)))


def main(argv):
    configs = argv[1:] or sorted(glob.glob(os.path.join(HERE, 'defs', '*.json')))
    if os.path.isdir(os.path.join(BUILD, 'defs')):
        import shutil
        shutil.rmtree(os.path.join(BUILD, 'defs'))
    for c in configs:
        Retro(c).run()
    texts(configs)


if __name__ == '__main__':
    main(sys.argv)
