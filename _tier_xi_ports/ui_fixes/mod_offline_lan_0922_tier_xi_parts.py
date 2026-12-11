import math
import sys

TAG = '[Tier XI parts] '
MARK = '_tier_xi_parts_hook'
POD_FIELD = '_xiPod'
HANDLERS_FIELD = '_xiExtraHandlers'
PLACED_FIELD = '_xiPlaced'
TANK_PARTS = ('chassis', 'hull', 'turret', 'gun')
TURRET_PARTS = ('turret', 'gun')
EXTRAS = {
    'F135_AS_XX_40_t': (
        {'part': 'xi_pod', 'parent': 'hull', 'anchor': 'HP_turretJoint', 'crash_anchor': 'HP_turretJoint',
         'anchor_offset': (0.007122, 0.632554, -0.541755), 'offset': (0.0, 0.770385, -3.041093),
         'models': ('vehicles/french/F135_AS_XX_40_t/normal/lod0/Hull_animated.model',
                    'vehicles/french/F135_AS_XX_40_t/crash/lod0/Hull_animated.model'),
         'pod': True, 'probe': ('nonanimated', 'lid')},
    ),
    'It43_CAV_mod_71': (
        {'part': 'xi_crest', 'parent': 'gun', 'anchor': 'Gun', 'crash_anchor': 'HP_gunJoint',
         'anchor_offset': (0.0, 0.0, 0.0), 'offset': (0.0, 0.324, -0.485),
         'models': ('vehicles/italy/It43_CAV_mod_71/normal/lod0/Gun_02_animated.model',
                    'vehicles/italy/It43_CAV_mod_71/crash/lod0/Gun_02_animated.model'),
         'gun': 'Cannone_da_105_55_Sperimentale'},
    ),
}
OPEN_ANGLE = 70.0
LAYERS = {
    'open': (4.5, {
        'angle': ((0.0, 0.0), (3.5, 70.0)),
        'lid': ((1.6, 0.0), (2.1, -145.0)),
        'rod_y': ((3.5, 0.4), (4.0, 0.6)),
        'rod_z': ((3.5, -0.535), (4.0, -0.46)),
        'connector_y': ((3.7, 0.21), (4.0, 0.4)),
        'connector_z': ((3.7, -0.51), (4.0, -0.45)),
        'lower_y': ((0.0, -0.47), (3.5, -0.9586), (4.0, -0.96)),
    }),
    'close': (3.0, {
        'angle': ((0.5, 70.0), (3.0, 0.0)),
        'lid': ((1.0, -145.0), (1.7, 0.0)),
        'rod_y': ((0.0, 0.6), (0.5, 0.4)),
        'rod_z': ((0.0, -0.46), (0.5, -0.535)),
        'connector_y': ((0.0, 0.4), (0.3, 0.21)),
        'connector_z': ((0.0, -0.45), (0.3, -0.51)),
        'lower_y': ((0.0, -0.96), (0.5, -0.96), (3.0, -0.47)),
    }),
}
LID = (0.0, 0.45, -0.5754)
UPPER = (0.0, -0.4119, -0.1481)
TARGET = (0.0, -0.8814, -0.0509)
LOWER_Z = -0.0066
LOWER_PITCH = math.degrees(math.atan2(0.013, 1.0))
CONNECTOR_PITCH = -90.0
NODES = ('lid', 'rod', 'connector', 'upper_support', 'lower_support')
CLIP_SHARE = 0.5
DONE_LEFT = 0.05
WAIT_TICK = 0.25
HULL_NODE = 'hull'
REPORT_LIMIT = 3
REPORT_DELAY = 3.0
ADD_LIMIT = 8
_state = {'installed': False, 'reported': set(), 'pods': set(), 'ticking': False, 'files': {}, 'reports': {},
          'added': 0}


def log(text):
    try:
        sys.stdout.write(TAG + text + '\n')
    except Exception:
        pass


def log_once(key, text):
    if key not in _state['reported']:
        _state['reported'].add(key)
        log(text)


def _hooked(function):
    return getattr(function, MARK, False)


def _mark(function):
    setattr(function, MARK, True)
    return function


def sample(track, t):
    if t <= track[0][0]:
        return track[0][1]
    for (t0, v0), (t1, v1) in zip(track, track[1:]):
        if t <= t1:
            return v0 + (v1 - v0) * (t - t0) / (t1 - t0)
    return track[-1][1]


def look_at(angle):
    radians = math.radians(-angle)
    c, s = math.cos(radians), math.sin(radians)
    y = TARGET[1] * c - TARGET[2] * s - UPPER[1]
    z = TARGET[1] * s + TARGET[2] * c - UPPER[2]
    return math.degrees(math.atan2(-z, -y))


def vehicle_name(descriptor):
    return str(getattr(descriptor, 'name', None) or '').split(':')[-1]


def extras_for(descriptor, detached=False):
    found = []
    for spec in EXTRAS.get(vehicle_name(descriptor), ()):
        if detached and spec['parent'] in TURRET_PARTS:
            continue
        if 'gun' in spec and getattr(getattr(descriptor, 'gun', None), 'name', None) != spec['gun']:
            continue
        found.append(spec)
    return found


def model_ready(path):
    known = _state['files'].get(path)
    if known is None:
        import ResMgr
        known = ResMgr.openSection(path) is not None
        _state['files'][path] = known
        if not known:
            log('%s is missing, the part is left out' % path)
    return known


def has_node(compound, name):
    if compound is None:
        return False
    try:
        return compound.node(name) is not None
    except Exception:
        return False


def local_offset(spec):
    return tuple(a - b for a, b in zip(spec['offset'], spec['anchor_offset']))


def anchor_of(spec, state):
    return spec['anchor'] if state == 'undamaged' else spec['crash_anchor']


def part_present(compound, spec):
    return any(has_node(compound, name) for name in (spec['part'],) + tuple(spec.get('probe', ())))


def present(compound, descriptor):
    if compound is None or vehicle_name(descriptor) not in EXTRAS:
        return []
    return [spec for spec in extras_for(descriptor) if part_present(compound, spec)]


def set_pose(matrix, pitch, translation):
    import Math
    matrix.setRotateYPR(Math.Vector3(0.0, math.radians(pitch), 0.0))
    matrix.translation = Math.Vector3(*translation)


class PodController(object):
    def __init__(self, spec):
        import Math
        self.slot = local_offset(spec)
        self.root = Math.Matrix()
        self.nodes = tuple(Math.Matrix() for name in NODES)
        self.layer = None
        self.started = 0.0
        self.close_at = None
        self.shots = 0
        self.timed = False
        self.driven = False
        self.animated = False
        self.angle = 0.0
        self.pose('close', LAYERS['close'][0])

    def pose(self, layer, t):
        tracks = LAYERS[layer][1]
        self.angle = sample(tracks['angle'], t)
        set_pose(self.root, self.angle, self.slot)
        lid, rod, connector, upper, lower = self.nodes
        set_pose(lid, sample(tracks['lid'], t), LID)
        set_pose(rod, 0.0, (0.0, sample(tracks['rod_y'], t), sample(tracks['rod_z'], t)))
        set_pose(connector, CONNECTOR_PITCH,
                 (0.0, sample(tracks['connector_y'], t), sample(tracks['connector_z'], t)))
        set_pose(upper, look_at(self.angle), UPPER)
        set_pose(lower, LOWER_PITCH, (0.0, sample(tracks['lower_y'], t), LOWER_Z))

    def bind(self, compound, part, damaged):
        self.layer = None
        self.close_at = None
        self.shots = 0
        self.animated = not damaged
        self.pose('close', LAYERS['close'][0])
        compound.node(part, self.root)
        if not damaged:
            for name, matrix in zip(NODES, self.nodes):
                compound.node(name, matrix)

    def start(self, layer, now):
        if not self.animated or self.layer == layer:
            return
        if self.layer is None and (self.angle >= OPEN_ANGLE - 0.01) == (layer == 'open'):
            return
        if layer == 'open':
            offset = 0.0 if self.angle <= 0.01 else 3.5 * self.angle / OPEN_ANGLE
        else:
            offset = 0.0 if self.angle >= OPEN_ANGLE - 0.01 else 0.5 + 2.5 * (1.0 - self.angle / OPEN_ANGLE)
        self.layer = layer
        self.started = now - offset
        watch(self)

    def is_up(self):
        return self.layer == 'open' or (self.layer is None and self.angle >= OPEN_ANGLE - 0.01)

    def advance(self, now):
        duration = LAYERS[self.layer][0]
        t = min(now - self.started, duration)
        self.pose(self.layer, t)
        if t >= duration:
            self.layer = None


def watch(pod):
    _state['pods'].add(pod)
    if not _state['ticking']:
        import BigWorld
        _state['ticking'] = True
        BigWorld.callback(0.0, tick)


def tick():
    import BigWorld
    _state['ticking'] = False
    now = BigWorld.time()
    busy = False
    for pod in list(_state['pods']):
        try:
            if pod.close_at is not None and now >= pod.close_at:
                pod.close_at = None
                pod.start('close', now)
            if pod.layer is not None:
                pod.advance(now)
        except Exception as error:
            log_once('tick', 'pod animation stopped: %s' % error)
            pod.layer = None
            pod.close_at = None
        if pod.layer is None and pod.close_at is None:
            _state['pods'].discard(pod)
        elif pod.layer is not None:
            busy = True
    if _state['pods']:
        _state['ticking'] = True
        BigWorld.callback(0.0 if busy else WAIT_TICK, tick)


def point_of(provider):
    import Math
    return Math.Matrix(provider).translation


def node_line(compound, names):
    import Math
    found = []
    hull = None
    try:
        hull_node = compound.node(HULL_NODE)
        if hull_node is not None:
            hull = Math.Matrix(hull_node.matrix)
            hull.invert()
    except Exception:
        hull = None
    for name in names:
        try:
            node = compound.node(name)
        except Exception as error:
            found.append('%s: error %s' % (name, error))
            continue
        if node is None:
            found.append('%s: none' % name)
            continue
        try:
            world = point_of(node.matrix)
            local = point_of(node.localMatrix)
            in_hull = hull.applyPoint(world) if hull is not None else None
            found.append('%s: world (%.2f %.2f %.2f) local (%.3f %.3f %.3f)%s' % (
                name, world.x, world.y, world.z, local.x, local.y, local.z,
                ' hull (%.3f %.3f %.3f)' % (in_hull.x, in_hull.y, in_hull.z) if in_hull is not None else ''))
        except Exception as error:
            found.append('%s: present, matrix unreadable (%s)' % (name, error))
    return '; '.join(found)


def report_nodes(context, compound, descriptor, specs, when):
    key = (context, when)
    count = _state['reports'].get(key, 0)
    if count >= REPORT_LIMIT:
        return
    _state['reports'][key] = count + 1
    names = [HULL_NODE]
    for spec in specs:
        names += [spec['anchor'], spec['part']] + list(spec.get('probe', ()))
    try:
        log('%s %s %s: %s' % (context, when, getattr(descriptor, 'name', '?'), node_line(compound, names)))
    except Exception as error:
        log('%s %s nodes not readable: %s' % (context, when, error))


def report_missing(context, compound, descriptor, count):
    key = (context, 'missing')
    seen = _state['reports'].get(key, 0)
    if seen >= REPORT_LIMIT:
        return
    _state['reports'][key] = seen + 1
    specs = EXTRAS.get(vehicle_name(descriptor), ())
    parts = [spec['part'] for spec in specs]
    names = [HULL_NODE]
    for spec in specs:
        names += [spec['anchor'], spec['crash_anchor'], spec['part']] + list(spec.get('probe', ()))
    log('%s: %s has no extra part (%s), %d fashions%s' % (
        context, getattr(descriptor, 'name', '?'), ', '.join(parts), count,
        '; ' + node_line(compound, names) if compound is not None else ''))


def report_later(context, compound, descriptor, specs):
    import BigWorld

    def later():
        report_nodes(context, compound, descriptor, specs, 'after %.0f s' % REPORT_DELAY)
    BigWorld.callback(REPORT_DELAY, later)


def place_still(owner, compound, spec):
    import Math
    matrix = Math.Matrix()
    matrix.setTranslate(Math.Vector3(*local_offset(spec)))
    compound.node(spec['part'], matrix)
    placed = getattr(owner, PLACED_FIELD, None)
    if placed is None:
        placed = {}
        setattr(owner, PLACED_FIELD, placed)
    placed[spec['part']] = matrix


def bind_extras(owner, compound, descriptor, specs, damaged, context='battle'):
    report_nodes(context, compound, descriptor, specs, 'at bind')
    try:
        report_later(context, compound, descriptor, specs)
    except Exception as error:
        log_once('report-later', 'delayed node report not scheduled: %s' % error)
    for spec in specs:
        if spec.get('pod'):
            pod = getattr(owner, POD_FIELD, None)
            if pod is None or pod.slot != local_offset(spec):
                pod = PodController(spec)
                setattr(owner, POD_FIELD, pod)
            pod.bind(compound, spec['part'], damaged)
            _state['pods'].discard(pod)
            log_once('bound-%s-%s-%s' % (context, descriptor.name, damaged), '%s: %s pod %s' % (
                context, descriptor.name, 'fixed down on the wreck' if damaged else 'bound to the reload'))
        else:
            place_still(owner, compound, spec)
            log_once('placed-%s-%s-%s' % (context, descriptor.name, spec['part']), '%s: %s %s placed on its %s' % (
                context, descriptor.name, spec['part'], spec['parent']))


def pod_of(vehicle):
    return getattr(getattr(vehicle, 'appearance', None), POD_FIELD, None)


class ExtraParts(tuple):
    chassis = property(lambda self: self[0])
    hull = property(lambda self: self[1])
    turret = property(lambda self: self[2])
    gun = property(lambda self: self[3])
    extras = property(lambda self: self[4:])


def with_extras(fashions, specs):
    import BigWorld
    base = tuple(fashions)[:4]
    parts = ExtraParts(base + tuple(BigWorld.WGBaseFashion() if base[TANK_PARTS.index(spec['parent'])] is not None
                                    else None for spec in specs))
    parts.specs = tuple(specs)
    return parts


def dress_extra(camouflages, fashion, spec, descriptor, damaged, outfit):
    import BigWorld
    index = TANK_PARTS.index(spec['parent'])
    camo = camouflages.getCamo(outfit, index, descriptor, spec['parent'], damaged)
    if camo:
        handler = BigWorld.PyCamoHandler()
        fashion.setCamouflage()
        fashion.addMaterialHandler(handler)
        handler.setCamoParams(camo)
    repaint = camouflages.getRepaint(outfit, index, descriptor)
    if repaint:
        handler = BigWorld.PyRepaintHandler()
        fashion.addMaterialHandler(handler)
        handler.setRepaintParams(repaint)


def add_extras(assembler, descriptor, state, detached):
    added = []
    for spec in extras_for(descriptor, detached):
        model = spec['models'][0 if state == 'undamaged' else 1]
        if not model_ready(model):
            continue
        anchor = anchor_of(spec, state)
        assembler.addPart(model, anchor, spec['part'])
        added.append(spec['part'])
        if _state['added'] < ADD_LIMIT:
            _state['added'] += 1
            log('%s: %s added on node %s of the %s, model %s' % (vehicle_name(descriptor), spec['part'], anchor,
                                                               spec['parent'], model))
    return added


def hook_assembler():
    from vehicle_systems import model_assembler, vehicle_assembler
    original = model_assembler.prepareCompoundAssembler
    if _hooked(original):
        return 'already set'

    def prepareCompoundAssembler(vehicleDesc, modelStateName, *args, **kwargs):
        assembler = original(vehicleDesc, modelStateName, *args, **kwargs)
        try:
            detached = bool(kwargs.get('isTurretDetached', args[1] if len(args) > 1 else False))
            add_extras(assembler, vehicleDesc, modelStateName, detached)
        except Exception as error:
            log_once('add', 'parts not added to %s: %s' % (getattr(vehicleDesc, 'name', '?'), error))
        return assembler
    wrapped = _mark(prepareCompoundAssembler)
    model_assembler.prepareCompoundAssembler = wrapped
    if getattr(vehicle_assembler, 'prepareCompoundAssembler', None) is original:
        vehicle_assembler.prepareCompoundAssembler = wrapped
    return 'for %s' % ', '.join(sorted(EXTRAS))


def hook_battle():
    from vehicle_systems.CompoundAppearance import CompoundAppearance
    name = '_CompoundAppearance__setFashions'
    original = CompoundAppearance.__dict__[name]
    if _hooked(original):
        return 'already set'

    def setFashions(self, fashions, isTurretDetached=False):
        compound = getattr(self, '_CompoundAppearance__compoundModel', None)
        descriptor = getattr(self, '_CompoundAppearance__typeDesc', None)
        specs = present(compound, descriptor) if len(fashions) == 4 else []
        if not specs:
            if vehicle_name(descriptor) in EXTRAS:
                report_missing('battle', compound, descriptor, len(fashions))
            return original(self, fashions, isTurretDetached)
        parts = with_extras(fashions, specs)
        if isTurretDetached:
            self._CompoundAppearance__fashions = parts
            self._CompoundAppearance__fashion = parts.chassis
            compound.setupFashions((parts.chassis, parts.hull) + parts.extras)
            result = None
        else:
            result = original(self, parts, isTurretDetached)
        try:
            bind_extras(self, compound, descriptor, specs, parts.hull is None, 'battle')
        except Exception as error:
            log_once('bind', 'pod left still: %s' % error)
        return result
    wrapped = _mark(setFashions)
    setattr(CompoundAppearance, name, wrapped)
    prop = CompoundAppearance.__dict__.get('fashions')
    if isinstance(prop, property) and prop.fset is original:
        CompoundAppearance.fashions = property(prop.fget, wrapped, prop.fdel)
    return 'part fashions and pod pose'


def hook_outfits():
    from vehicle_systems import camouflages
    original = camouflages.updateFashions
    if _hooked(original):
        return 'already set'

    def updateFashions(fashions, vDesc, isDamaged, outfit, *args, **kwargs):
        result = original(fashions, vDesc, isDamaged, outfit, *args, **kwargs)
        if isinstance(fashions, ExtraParts):
            for spec, fashion in zip(fashions.specs, fashions.extras):
                if fashion is None:
                    continue
                try:
                    dress_extra(camouflages, fashion, spec, vDesc, isDamaged, outfit)
                except Exception as error:
                    log_once('dress', '%s left without camouflage and paint: %s' % (spec['part'], error))
        return result
    camouflages.updateFashions = _mark(updateFashions)
    return 'camouflage and paint of the parent part'


def hangar_parts(stock, specs):
    def parts(*args):
        if len(args) == 4:
            return with_extras(args, specs)
        return stock(*args)
    return parts


def hook_hangar():
    from gui import ClientHangarSpace as space
    from vehicle_systems import camouflages
    owner = space._VehicleAppearance
    prefix = '_VehicleAppearance__'
    assemble = owner.__dict__[prefix + 'assembleModel']
    if _hooked(assemble):
        return 'already set'
    init_handlers = owner.__dict__[prefix + 'initMaterialHandlers']
    update_camo = owner.__dict__[prefix + 'updateCamouflage']
    update_paint = owner.__dict__[prefix + 'updatePaint']

    def assembleModel(self):
        descriptor = getattr(self, prefix + 'vDesc', None)
        specs = []
        if vehicle_name(descriptor) in EXTRAS:
            try:
                specs = present(getattr(self, prefix + 'resources')[descriptor.name], descriptor)
            except Exception:
                specs = []
        if not specs:
            if vehicle_name(descriptor) in EXTRAS:
                report_missing('hangar', None, descriptor, 4)
            return assemble(self)
        stock = space.VehiclePartsTuple
        space.VehiclePartsTuple = hangar_parts(stock, specs)
        try:
            result = assemble(self)
        finally:
            space.VehiclePartsTuple = stock
        try:
            bind_extras(self, result, descriptor, specs, bool(getattr(self, prefix + 'isVehicleDestroyed', False)),
                        'hangar')
        except Exception as error:
            log_once('hangar-bind', 'hangar pod left as modelled: %s' % error)
        return result

    def dressed(self):
        fashions = getattr(self, prefix + 'fashions', None)
        handlers = getattr(self, HANDLERS_FIELD, None)
        if not isinstance(fashions, ExtraParts) or not handlers:
            return []
        return [(spec, fashion, pair) for spec, fashion, pair in zip(fashions.specs, fashions.extras, handlers)
                if fashion is not None]

    def initMaterialHandlers(self):
        result = init_handlers(self)
        fashions = getattr(self, prefix + 'fashions', None)
        if isinstance(fashions, ExtraParts):
            import BigWorld
            handlers = []
            for fashion in fashions.extras:
                pair = (BigWorld.PyCamoHandler(), BigWorld.PyRepaintHandler())
                if fashion is not None:
                    for handler in pair:
                        fashion.addMaterialHandler(handler)
                handlers.append(pair)
            setattr(self, HANDLERS_FIELD, handlers)
        return result

    def updateCamouflage(self, outfit, *args, **kwargs):
        result = update_camo(self, outfit, *args, **kwargs)
        for spec, fashion, pair in dressed(self):
            try:
                camo = camouflages.getCamo(outfit, TANK_PARTS.index(spec['parent']), getattr(self, prefix + 'vDesc'),
                                           spec['parent'],
                                           getattr(self, prefix + 'vState', 'undamaged') != 'undamaged')
                if camo:
                    fashion.setCamouflage()
                    pair[0].setCamoParams(camo)
                else:
                    fashion.removeCamouflage()
            except Exception as error:
                log_once('hangar-camo', 'hangar %s camouflage not set: %s' % (spec['part'], error))
        return result

    def updatePaint(self, outfit, *args, **kwargs):
        result = update_paint(self, outfit, *args, **kwargs)
        for spec, fashion, pair in dressed(self):
            try:
                pair[1].setRepaintParams(camouflages.getRepaint(outfit, TANK_PARTS.index(spec['parent']),
                                                                getattr(self, prefix + 'vDesc')))
            except Exception as error:
                log_once('hangar-paint', 'hangar %s paint not set: %s' % (spec['part'], error))
        return result

    setattr(owner, prefix + 'assembleModel', _mark(assembleModel))
    setattr(owner, prefix + 'initMaterialHandlers', _mark(initMaterialHandlers))
    setattr(owner, prefix + 'updateCamouflage', _mark(updateCamouflage))
    setattr(owner, prefix + 'updatePaint', _mark(updatePaint))
    return 'parts shown with camouflage and paint, pod down'


def on_reload(vehicle_id, time_left, base_time):
    import BigWorld
    vehicle = BigWorld.entity(vehicle_id)
    pod = pod_of(vehicle)
    if pod is None or not pod.animated:
        return
    pod.timed = True
    if pod.driven:
        return
    gun = vehicle.typeDescriptor.gun
    if int(gun.clip[0]) <= 1:
        return
    now = BigWorld.time()
    if time_left > DONE_LEFT and base_time >= CLIP_SHARE * float(gun.reloadTime):
        pod.close_at = now + time_left
        pod.start('open', now)
        watch(pod)
    elif time_left <= DONE_LEFT and (pod.close_at is not None or pod.is_up()):
        pod.close_at = None
        pod.start('close', now)


def on_shot(vehicle, burst):
    import BigWorld
    pod = pod_of(vehicle)
    if pod is None or pod.timed or not pod.animated:
        return
    gun = vehicle.typeDescriptor.gun
    clip = int(gun.clip[0])
    if clip <= 1:
        return
    pod.shots += max(1, int(burst or 1))
    if pod.shots >= clip:
        pod.shots = 0
        now = BigWorld.time()
        pod.close_at = now + float(gun.reloadTime)
        pod.start('open', now)
        watch(pod)


def drive(vehicle_id, up):
    import BigWorld
    pod = pod_of(BigWorld.entity(vehicle_id))
    if pod is None or not pod.animated:
        return False
    pod.driven = True
    pod.timed = True
    pod.close_at = None
    pod.start('open' if up else 'close', BigWorld.time())
    return True


def hook_triggers():
    from Avatar import PlayerAvatar
    from Vehicle import Vehicle
    done = []
    reload_time = PlayerAvatar.__dict__.get('updateVehicleGunReloadTime')
    if reload_time is not None and not _hooked(reload_time):
        def updateVehicleGunReloadTime(self, vehicleID, timeLeft, baseTime, *args, **kwargs):
            result = reload_time(self, vehicleID, timeLeft, baseTime, *args, **kwargs)
            try:
                on_reload(vehicleID, float(timeLeft), float(baseTime))
            except Exception as error:
                log_once('reload', 'pod ignores the reload timer: %s' % error)
            return result
        PlayerAvatar.updateVehicleGunReloadTime = _mark(updateVehicleGunReloadTime)
        done.append('player reload')
    shooting = Vehicle.__dict__.get('showShooting')
    if shooting is not None and not _hooked(shooting):
        def showShooting(self, burstCount, *args, **kwargs):
            result = shooting(self, burstCount, *args, **kwargs)
            try:
                on_shot(self, burstCount)
            except Exception as error:
                log_once('shot', 'pod ignores shots: %s' % error)
            return result
        Vehicle.showShooting = _mark(showShooting)
        done.append('shots of other tanks')
    return ', '.join(done) or 'already set'


def install():
    if _state['installed']:
        return
    _state['installed'] = True
    steps = (('models', hook_assembler),
             ('battle', hook_battle),
             ('outfits', hook_outfits),
             ('hangar', hook_hangar),
             ('pod triggers', hook_triggers))
    parts = []
    for label, step in steps:
        try:
            outcome = step()
            parts.append('%s %s' % (label, outcome if outcome else 'ready'))
        except Exception as error:
            parts.append('%s not active (%s)' % (label, error))
    log('extra parts: %s' % '; '.join(parts))


def init():
    try:
        install()
    except Exception as error:
        log('not active: %s' % error)


def fini():
    pass
