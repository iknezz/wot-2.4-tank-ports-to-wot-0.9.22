import sys, os, json, math, glob, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xml.etree.ElementTree as ET
import bwxml
from bwxml import Node

ROOT_DROP = ('supplySlots', 'postProgressionTree', 'customRoleSlotOptions', 'optDevsOverrides', 'premiumVehicleXPFactor', 'mechanics', 'prefabs')
GUN_DROP = ('unlocks', 'edgeByVisualModel', 'muzzleBrake', 'shotOffset')
CHASSIS_DROP = ('physicalTracks', 'customizationSlots', 'customization', 'repairTime')
SHELL_DROP = ('mechanics', 'armorSpalls', 'improved')
LIST_TEXT = ('userString', 'description', 'shortUserString')
ICONS = {'ARMOR_PIERCING': 'ap', 'ARMOR_PIERCING_CR': 'ap_cr', 'HOLLOW_CHARGE': 'hc', 'HIGH_EXPLOSIVE': 'he'}
SLOTS = ('clan', 'player', 'inscription', 'insigniaOnGun')
GROUNDS = ('ground', 'sand', 'wood', 'snow', 'stone', 'metal')
SPLINE = ('segmentModelLeft', 'segmentModelRight', 'segment2ModelLeft', 'segment2ModelRight', 'left', 'right', 'segmentLength', 'segmentOffset', 'segment2Offset')
WILD = ('chassis', 'turrets0', 'guns', 'engines', 'fuelTanks', 'radios')
NAMED = ('wwsoundPC', 'wwsoundNPC', 'wwturretRotatorSoundManual', 'wwturretRotatorSoundGear', 'pixie', 'mud', 'textureSet', 'bufferPrefs', 'damagedStateGroup', 'lodDist', 'recoilEffect', 'reloadEffect', 'effects', 'default')
SHARED = ('guns', 'engines', 'radios', 'fuelTanks')
NATION_EMBLEMS = {'italy': 'italian_flag', 'poland': 'poland_chekers'}


def load(path):
    data = open(path, 'rb').read()
    if data[:4] == b'\x45\x4e\xa1\x62':
        return bwxml.load(path)

    def conv(e):
        n = Node(e.tag, (e.text or '').strip())
        for c in e:
            n.children.append(conv(c))
        return n
    return conv(ET.fromstring(data))


def num(x):
    return ('%.3f' % x).rstrip('0').rstrip('.')


def emblem_slots(owner):
    cs = owner.get('customizationSlots')
    es = Node('emblemSlots')
    if cs is not None:
        for s in cs.all('slot'):
            st = s.get('slotType').text
            if st in SLOTS:
                e = es.add(st)
                for k in ('rayStart', 'rayEnd', 'rayUp', 'size'):
                    e.add(k, s.get(k).text)
                h = s.get('hideIfDamaged')
                e.add('hideIfDamaged', h.text if h is not None else 'false')
    idx = next((i for i, c in enumerate(owner.children) if c.name == 'customizationSlots'), len(owner.children))
    owner.remove('customizationSlots', 'customization')
    owner.children.insert(min(idx, len(owner.children)), es)


def tiling(owner, template):
    value = template.get('camouflage/tiling') if template is not None else None
    owner.remove('camouflage')
    owner.add('camouflage', children=[Node('tiling', value.text if value is not None else '1 1 0 0')])


def replace_values(node, table):
    for c in node.children:
        if c.name in table and c.text.strip() in table[c.name]:
            c.text = table[c.name][c.text.strip()]
        replace_values(c, table)


def drop_model_sets(node, notes, where=''):
    for c in node.children:
        here = where + '/' + c.name
        if c.name == 'models' and c.get('sets') is not None:
            notes.append('%s: left out its 3D style model sets %s' % (here, ', '.join(s.name for s in c.get('sets').children)))
            c.remove('sets')
        drop_model_sets(c, notes, here)


def autoreload_to_clip(gun, notes, where):
    ar = gun.get('autoreload')
    if ar is None:
        return
    times = [float(x) for x in ar.get('reloadTime').text.split()]
    gun.remove('autoreload')
    clip = gun.get('clip')
    if clip is None:
        raise Exception('%s has autoreload but no clip' % where)
    if int(clip.get('count').text) != len(times):
        raise Exception('%s clip count differs from its autoreload times' % where)
    gun.set('reloadTime', num(sum(times)))
    notes.append('%s: autoreload %s became a %d-shell clip reloaded in %s s' % (where, ar.get('reloadTime').text.strip(), len(times), num(sum(times))))


class Port(object):
    def __init__(self, config, source, base, stock, out):
        self.cfg = json.load(open(config, encoding='utf-8'))
        self.veh = self.cfg['vehicle']
        self.source, self.base, self.stock, self.out = source, base, stock, out
        self.nation = os.path.basename(os.path.normpath(base))
        self.stock_nation = os.path.join(stock, self.nation)
        self.replace = self.cfg.get('replace', {})
        self.notes = []
        self.v = load(os.path.join(source, self.veh + '.xml'))
        tpl = self.cfg.get('template')
        tpl_nation = self.nation
        if tpl and ':' in tpl:
            tpl_nation, tpl = tpl.split(':', 1)
        self.t = load(os.path.join(stock, tpl_nation, tpl + '.xml')) if tpl else None
        self.newid = int(self.cfg['newid'])

    def base_file(self, rel):
        return load(os.path.join(self.base, rel))

    def names(self):
        n = {'chassis': [c.name for c in self.v.get('chassis').children], 'turrets': [c.name for c in self.v.get('turrets0').children]}
        guns = []
        for t in self.v.get('turrets0').children:
            for g in t.get('guns').children:
                if g.name not in guns:
                    guns.append(g.name)
        n['guns'] = guns
        for f in ('engines', 'radios', 'fuelTanks'):
            n[f] = [c.name for c in self.v.get(f).children]
        return n

    def template_parts(self):
        if self.t is None:
            return None, None, None
        tu = self.t.get('turrets0').children[-1]
        return self.t.get('hull'), tu, tu.get('guns').children[-1]

    def known_children(self, comp, section, kind):
        known = set()
        sources = [comp] + [load(f) for f in glob.glob(os.path.join(self.stock, '*', 'components', kind + '.xml'))]
        for src in sources:
            for item in src.get(section).children if section else src.children:
                for c in item.children:
                    known.add(c.name)
        return known

    def clean(self, item, known, where):
        dropped = [c.name for c in item.children if c.name not in known]
        item.remove(*dropped)
        if dropped:
            self.notes.append('%s: left out %s (not in 0.9.22)' % (where, ', '.join(sorted(set(dropped)))))

    def free_id(self, comp, wanted, where):
        used = set(int(x.text) for x in comp.get('ids').children)
        if wanted in used:
            raise Exception('id %d already used in %s' % (wanted, where))

    def components(self, names):
        written = {}
        for f, key in (('chassis', 'chassis'), ('turrets', 'turrets')):
            c = self.base_file('components/%s.xml' % f)
            for i, name in enumerate(names[key]):
                if c.get('ids').get(name) is None:
                    self.free_id(c, self.newid + i, f)
                    c.get('ids').add(name, str(self.newid + i))
            written[f] = c
        shells = []
        for f in SHARED:
            c = self.base_file('components/%s.xml' % f)
            src = load(os.path.join(self.source, 'components', '%s.xml' % f))
            known = self.known_children(c, 'shared', f)
            added = False
            for i, name in enumerate(names[f]):
                if f == 'guns':
                    for s in src.get('shared').get(name).get('shots').children:
                        if s.name not in shells:
                            shells.append(s.name)
                if c.get('ids').get(name) is not None:
                    self.notes.append('%s %s is already in 0.9.22 and stays as it is' % (f, name))
                    continue
                self.free_id(c, self.newid + i, f)
                c.get('ids').add(name, str(self.newid + i))
                item = src.get('shared').get(name).copy()
                if f == 'guns':
                    item.remove(*GUN_DROP)
                    autoreload_to_clip(item, self.notes, 'shared gun ' + name)
                replace_values(item, self.replace)
                self.clean(item, known, '%s %s' % (f, name))
                c.get('shared').children.append(item)
                added = True
            if added:
                written[f] = c
        c = self.base_file('components/shells.xml')
        src = load(os.path.join(self.source, 'components', 'shells.xml'))
        known = self.known_children(c, None, 'shells')
        used = set(int(x.get('id').text) for x in c.children if x.get('id') is not None)
        for i, name in enumerate(shells):
            if c.get(name) is not None:
                self.notes.append('shell %s is already in 0.9.22 and stays as it is' % name)
                continue
            if self.newid + i in used:
                raise Exception('shell id %d already used' % (self.newid + i))
            item = src.get(name).copy()
            item.set('id', str(self.newid + i))
            p = item.get('price')
            kind = item.get('kind').text.strip()
            icon = ICONS[kind]
            if kind == 'HIGH_EXPLOSIVE' and p is not None and p.get('gold') is not None:
                icon = 'he_premium'
            item.set('icon', icon)
            item.remove(*SHELL_DROP)
            replace_values(item, self.replace)
            self.clean(item, known, 'shell ' + name)
            c.children.append(item)
        written['shells'] = c
        for f, c in written.items():
            bwxml.save(os.path.join(self.out, 'components', '%s.xml' % f), c, f + '.xml')
        self.shells = shells
        return written

    def vehicle_list(self):
        c = self.base_file('list.xml')
        if c.get(self.veh) is not None:
            raise Exception('%s is already in list.xml' % self.veh)
        vehid = int(self.cfg['vehid'])
        if vehid > 255:
            raise Exception('vehicle ids above 255 do not fit the 0.9.22 compact descriptor')
        if any(int(x.get('id').text) == vehid for x in c.children if x.get('id') is not None):
            raise Exception('vehicle id %d used' % vehid)
        src = load(os.path.join(self.source, 'list.xml')).get(self.veh)
        e = c.add(self.veh)
        e.add('id', str(vehid))
        for k in LIST_TEXT:
            e.add(k, src.get(k).text)
        p = e.add('price', str(self.cfg['price']))
        if self.cfg.get('gold', True):
            p.add('gold')
        if self.cfg.get('notInShop'):
            e.add('notInShop', 'true')
        e.add('tags', self.cfg['tags'])
        e.add('level', src.get('level').text)
        bwxml.save(os.path.join(self.out, 'list.xml'), c, 'list.xml')

    def weight(self, written):
        v = self.v

        def shared(f, name):
            c = written.get(f) or self.base_file('components/%s.xml' % f)
            return float(c.get('shared').get(name).get('weight').text)
        tu = v.get('turrets0').children[-1]
        gun = tu.get('guns').children[-1]
        gw = float(gun.get('weight').text) if gun.get('weight') is not None else shared('guns', gun.name)
        total = float(v.get('hull/weight').text) + float(tu.get('weight').text) + gw
        total += shared('engines', v.get('engines').children[-1].name) + shared('radios', v.get('radios').children[-1].name) + shared('fuelTanks', v.get('fuelTanks').children[-1].name)
        return total

    def vehicle(self, written):
        v = self.v
        th, tt, tg = self.template_parts()
        v.remove(*ROOT_DROP)
        net = self.t.get('invisibility/camouflageNetBonus') if self.t is not None else None
        inv = v.get('invisibility')
        if inv.get('camouflageNetBonus') is None:
            inv.add('camouflageNetBonus', net.text if net is not None else '0.05', before='firePenalty')
        cam = v.get('camouflage')
        cam.remove('density', 'tiling', 'exclusionMask')
        root_tiling = self.t.get('camouflage/tiling') if self.t is not None else None
        cam.add('tiling', root_tiling.text if root_tiling is not None else '1 1 0 0')
        cam.add('exclusionMask', '')
        hull = v.get('hull')
        emblem_slots(hull)
        tiling(hull, th)
        body = self.weight(written)
        margin = float(self.cfg.get('loadMargin', 1.08))
        for ch in v.get('chassis').children:
            if ch.get('maxLoad') is None:
                load_ = int(math.ceil((body + float(ch.get('weight').text)) * margin / 1000.0) * 1000)
                ch.add('maxLoad', str(load_), before='terrainResistance')
                self.notes.append('chassis %s: maxLoad %d for %s kg' % (ch.name, load_, num(body + float(ch.get('weight').text))))
            r = ch.get('rotationIsAroundCenter')
            if r is not None:
                r.text = r.text.lower()
            tr = ch.get('tracks')
            tp = tr.get('trackPair')
            if tp is not None:
                tr.children = [x for x in [tr.get('lodDist')] + [tp.get(k) for k in ('leftMaterial', 'rightMaterial', 'textureScale')] if x is not None]
            sd = ch.get('splineDesc')
            tp = sd.get('trackPair') if sd is not None else None
            if sd is not None and len(sd.all('trackPair')) > 1:
                ch.remove('splineDesc')
                self.notes.append('chassis %s: %d track loops per side, no splineDesc (mesh tracks)' % (ch.name, len(sd.all('trackPair'))))
                tp = None
            if tp is not None:
                sd.children = [x for x in [tp.get(k) for k in SPLINE] if x is not None] + [Node('lodDist', 'MEDIUM')] + ([tp.get('atlas')] if tp.get('atlas') is not None else [])
            ch.remove(*CHASSIS_DROP)
            ht = ch.get('hitTester')
            if ht is not None:
                ht.remove('trackPairIdx')
            tn = ch.get('trackNodes')
            if tn is not None:
                for n in tn.all('node'):
                    for k, d in (('forwardElastK', '1'), ('backwardElastK', '1'), ('offset', '0')):
                        if n.get(k) is None:
                            n.add(k, d)
            if ch.get('splineDesc') is None and tn is None and ch.get('groundNodes') is not None:
                ch.remove('groundNodes')
                self.notes.append('chassis %s: neither splineDesc nor trackNodes, so no groundNodes (no suspension, as on the stock chassis without either)' % ch.name)
        show = tt.get('showEmblemsOnGun') if tt is not None else None
        for t in v.get('turrets0').children:
            emblem_slots(t)
            tiling(t, tt)
            if t.get('showEmblemsOnGun') is None:
                t.add('showEmblemsOnGun', show.text if show is not None else 'false')
            for a in t.get('armor').children:
                a.remove('tags')
            for g in t.get('guns').children:
                emblem_slots(g)
                g.remove(*GUN_DROP)
                autoreload_to_clip(g, self.notes, 'gun %s on %s' % (g.name, t.name))
                tiling(g, tg)
        ph = v.get('physics').get('detailed')
        for e in ph.get('engines').children:
            e.remove('smplFwMaxSpeed')
        for pc in ph.get('chassis').children:
            rf = pc.get('grounds').get('medium').get('rollingFriction').text
            pc.children = [Node('grounds', children=[Node(k, children=[Node('medium', children=[Node('rollingFriction', rf)])]) for k in GROUNDS])]
        em = v.get('emblems')
        for k in ('default', 'alpha'):
            tv = self.t.get('emblems/' + k) if self.t is not None else None
            if tv is not None:
                em.set(k, tv.text)
        if self.nation in NATION_EMBLEMS:
            em.set('default', NATION_EMBLEMS[self.nation])
        else:
            own = stock_emblems(self.stock_nation)
            had = em.get('default').text.strip() if em.get('default') is not None else ''
            if own and had not in own:
                em.set('default', max(sorted(own), key=own.get))
                self.notes.append('emblem %s -> %s (no stock %s tank carries %s)' % (had, em.get('default').text, self.nation, had))
        drop_model_sets(v, self.notes)
        replace_values(v, self.replace)
        bwxml.save(os.path.join(self.out, self.veh + '.xml'), v, self.veh + '.xml')

    def check(self):
        def norm(parent, name):
            if parent in WILD:
                return '*'
            return re.sub(r'^armor_\d+$', 'armor_N', name)

        def walk(n, pre, paths, values):
            for c in n.children:
                p = pre + '/' + norm(n.name, c.name)
                paths.add(p)
                if c.name in NAMED and not c.children:
                    values.setdefault(c.name, set()).add(c.text.strip())
                walk(c, p, paths, values)
        stock_paths, stock_values = set(), {}
        for f in glob.glob(os.path.join(self.stock, '*', '*.xml')):
            if os.path.basename(f) in ('list.xml', 'customization.xml'):
                continue
            try:
                walk(load(f), '', stock_paths, stock_values)
            except Exception:
                pass
        for f in glob.glob(os.path.join(self.stock, '*', 'components', '*.xml')):
            walk(load(f), '', set(), stock_values)
        paths, values = set(), {}
        walk(load(os.path.join(self.out, self.veh + '.xml')), '', paths, values)
        for f in glob.glob(os.path.join(self.out, 'components', '*.xml')):
            walk(load(f), '', set(), values)
        unknown = sorted(p for p in paths - stock_paths if '/emblemSlots/' not in p and not re.search(r'/transform/row\d$', p))
        for p in unknown:
            print('  path no stock 0.9.22 vehicle has:', p)
        for k, vs in sorted(values.items()):
            for x in sorted(vs - stock_values.get(k, set())):
                if x and not re.match(r'^[-0-9. ]+$', x):
                    print('  %s value no stock 0.9.22 item uses: %s' % (k, x))

    def run(self):
        names = self.names()
        written = self.components(names)
        self.vehicle_list()
        self.vehicle(written)
        print('%s: %s' % (self.veh, ', '.join('%d %s' % (len(v), k) for k, v in sorted(names.items()))), 'and %d shells' % len(self.shells))
        for n in self.notes:
            print('  ' + n)
        self.check()
        print('ok')


def stock_emblems(folder):
    counts = {}
    for path in sorted(glob.glob(os.path.join(folder, '*.xml'))):
        if os.path.basename(path) == 'list.xml':
            continue
        node = load(path)
        default = node.get('emblems/default') if node is not None else None
        if default is not None:
            counts[default.text.strip()] = counts.get(default.text.strip(), 0) + 1
    return counts


if __name__ == '__main__':
    Port(*sys.argv[1:6]).run()
