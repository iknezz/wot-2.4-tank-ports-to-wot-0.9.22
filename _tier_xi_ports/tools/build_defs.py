import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bwxml
from bwxml import Node
OLD = 'v0922/scripts/item_defs/vehicles/china/'
NEW = 'bzt/scripts/item_defs/vehicles/china/'
OUT = 'out/scripts/item_defs/vehicles/china/'
VEH = 'Ch57_BZT_70'
CHASSIS = 'Chassis_Ch57_BZT_70'
TURRET = 'Turret_1_Ch57_BZT_70'
GUN = '_180_mm_ZPL_70_47'
ENGINE = 'NORINCO_12150L_70_x2'
RADIO = 'A_220_70'
SHELLS = ['_180mm_Chuan_bei_572', '_180mm_Po_572', '_180mm_Sha_bao_28']
NEWID = 100
VEHID = 41
def emblem_slots(owner):
    cs = owner.get('customizationSlots')
    es = Node('emblemSlots')
    if cs is not None:
        for s in cs.all('slot'):
            st = s.get('slotType').text
            if st in ('clan', 'player', 'inscription', 'insigniaOnGun'):
                e = es.add(st)
                for k in ('rayStart', 'rayEnd', 'rayUp', 'size'):
                    e.add(k, s.get(k).text)
                h = s.get('hideIfDamaged')
                e.add('hideIfDamaged', h.text if h is not None else 'false')
    idx = next((i for i, c in enumerate(owner.children) if c.name == 'customizationSlots'), len(owner.children))
    owner.remove('customizationSlots', 'customization')
    owner.children.insert(min(idx, len(owner.children)), es)
def tiling(owner, value):
    owner.remove('camouflage')
    owner.add('camouflage', children=[Node('tiling', value)])
def components():
    for f, name in (('chassis', CHASSIS), ('turrets', TURRET)):
        c = bwxml.load(OLD + 'components/%s.xml' % f)
        c.get('ids').add(name, str(NEWID))
        bwxml.save(OUT + 'components/%s.xml' % f, c, f + '.xml')
    for f, name in (('guns', GUN), ('engines', ENGINE), ('radios', RADIO)):
        c = bwxml.load(OLD + 'components/%s.xml' % f)
        n = bwxml.load(NEW + 'components/%s.xml' % f)
        if any(int(x.text) == NEWID for x in c.get('ids').children):
            raise Exception('id used')
        c.get('ids').add(name, str(NEWID))
        item = n.get('shared').get(name).copy()
        c.get('shared').children.append(item)
        bwxml.save(OUT + 'components/%s.xml' % f, c, f + '.xml')
    c = bwxml.load(OLD + 'components/shells.xml')
    n = bwxml.load(NEW + 'components/shells.xml')
    icons = {'ap': 'ap', 'hc_premium': 'hc', 'he_modern': 'he'}
    used = set(int(x.get('id').text) for x in c.children if x.get('id') is not None)
    for i, s in enumerate(SHELLS):
        item = n.get(s).copy()
        if NEWID + i in used:
            raise Exception('shell id used')
        item.set('id', str(NEWID + i))
        item.set('icon', icons[item.get('icon').text])
        item.remove('mechanics', 'armorSpalls', 'improved')
        c.children.append(item)
    bwxml.save(OUT + 'components/shells.xml', c, 'shells.xml')
def vehicle_list():
    c = bwxml.load(OLD + 'list.xml')
    if any(int(x.get('id').text) == VEHID for x in c.children if x.get('id') is not None):
        raise Exception('vehicle id used')
    e = c.add(VEH)
    e.add('id', str(VEHID))
    e.add('userString', '#china_vehicles:' + VEH)
    e.add('description', '#china_vehicles:%s_descr' % VEH)
    e.add('shortUserString', '#china_vehicles:%s_short' % VEH)
    e.add('price', '22500').add('gold')
    e.add('tags', 'heavyTank improvedVentilation_class3_user enhancedTorsions5t_user largeCaliberTankRammer_user wetCombatPack_class2_user aimingStabilizer_Mk2_user HD disabledInRoaming')
    e.add('level', '10')
    bwxml.save(OUT + 'list.xml', c, 'list.xml')
def vehicle():
    v = bwxml.load(NEW + VEH + '.xml')
    v.remove('supplySlots', 'postProgressionTree', 'customRoleSlotOptions', 'optDevsOverrides', 'premiumVehicleXPFactor')
    inv = v.get('invisibility')
    inv.add('camouflageNetBonus', '0.05', before='firePenalty')
    cam = v.get('camouflage')
    cam.remove('density')
    cam.add('tiling', '1 1 0 0')
    cam.add('exclusionMask', '')
    hull = v.get('hull')
    emblem_slots(hull)
    tiling(hull, '1.8 1.8 0 0')
    ch = v.get('chassis').get(CHASSIS)
    ch.add('maxLoad', '115000', before='terrainResistance')
    ch.set('rotationIsAroundCenter', ch.get('rotationIsAroundCenter').text.lower())
    tr = ch.get('tracks')
    tp = tr.get('trackPair')
    tr.children = [tr.get('lodDist')] + [tp.get(k) for k in ('leftMaterial', 'rightMaterial', 'textureScale')]
    sd = ch.get('splineDesc')
    tp = sd.get('trackPair')
    sd.children = [tp.get(k) for k in ('segmentModelLeft', 'segmentModelRight', 'segment2ModelLeft', 'segment2ModelRight', 'left', 'right', 'segmentLength', 'segmentOffset', 'segment2Offset')] + [Node('lodDist', 'MEDIUM'), tp.get('atlas')]
    ch.remove('physicalTracks', 'customizationSlots', 'customization', 'repairTime')
    for n in ch.get('trackNodes').all('node'):
        for k, d in (('forwardElastK', '1'), ('backwardElastK', '1'), ('offset', '0')):
            if n.get(k) is None:
                n.add(k, d)
    t = v.get('turrets0').get(TURRET)
    emblem_slots(t)
    tiling(t, '1.9 1 0 0')
    t.add('showEmblemsOnGun', 'false')
    for a in t.get('armor').children:
        a.remove('tags')
    g = t.get('guns').get(GUN)
    emblem_slots(g)
    g.remove('unlocks', 'edgeByVisualModel')
    tiling(g, '1 0.5 0.5 0')
    ph = v.get('physics').get('detailed')
    ph.get('engines').get(ENGINE).remove('smplFwMaxSpeed')
    pc = ph.get('chassis').get(CHASSIS)
    rf = pc.get('grounds').get('medium').get('rollingFriction').text
    pc.children = [Node('grounds', children=[Node(k, children=[Node('medium', children=[Node('rollingFriction', rf)])]) for k in ('ground', 'sand', 'wood', 'snow', 'stone', 'metal')])]
    em = v.get('emblems')
    em.set('default', 'china_star')
    em.set('alpha', '1')
    bwxml.save(OUT + VEH + '.xml', v, VEH + '.xml')
components()
vehicle_list()
vehicle()
print('ok')
