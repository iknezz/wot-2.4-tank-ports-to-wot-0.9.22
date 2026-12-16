import json
import os
import sys

TAG = '[Reward Slots] '
MARK = '_reward_slots_hook'
SOURCE_FIELD = 'personalMissionVehicleSource'
RECORD_FILE = 'reward_slot_grants.json'
_state = {'installed': False, 'known': {}, 'pending': {}}


def log(text):
    try:
        sys.stdout.write(TAG + text + '\n')
    except Exception:
        pass


def _hooked(function):
    return getattr(function, MARK, False)


def _mark(function):
    setattr(function, MARK, True)
    return function


def whole(value):
    if isinstance(value, bool) or value is None:
        return 0
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


def add_slot(snapshot):
    slots = whole(snapshot.get('accountSlots', 0))
    if slots <= 0:
        return 0
    snapshot['accountSlots'] = slots + 1
    return slots + 1


def owned_ids(state):
    return set(whole(row.get('id', 0)) for row in state._records())


def record_of(state, compact_descr):
    target = whole(compact_descr)
    return next((row for row in state._records()
                 if whole(row.get('vehicleTypeCompactDescr', 0)) == target), None)


def record_path(store):
    path = getattr(store, '_path', None)
    return os.path.join(os.path.dirname(path), RECORD_FILE) if path else None


def read_known(path):
    if path in _state['known']:
        return _state['known'][path]
    data = None
    if os.path.isfile(path):
        with open(path, 'rb') as handle:
            data = json.load(handle)
    sources = data.get('sources') if isinstance(data, dict) else None
    known = set(str(source) for source in sources) if isinstance(sources, list) else set()
    _state['known'][path] = known
    return known


def write_known(path, known):
    from gui.mods.offline_lan_0922 import config as port_config
    port_config.write_json(path, {'sources': sorted(known)})


def note_source(source):
    if source:
        _state['pending'].setdefault(None, set()).add(str(source))


def settle_prize(state, award, before):
    if not isinstance(award, dict) or award.get('kind') != 'vehicle':
        return
    record = record_of(state, award.get('vehicle_type'))
    if record is None or whole(record.get('id', 0)) in before:
        return
    slots = add_slot(state.snapshot())
    if slots:
        log('prize tank %s came with a garage slot (%d slots)' % (award.get('vehicle', ''), slots))


def settle_campaign(state, effect, before):
    if not isinstance(effect, dict) or effect.get('kind') != 'vehicle':
        return
    note_source(effect.get('source'))
    if effect.get('restored'):
        return
    record = record_of(state, effect.get('vehicle_type'))
    if record is None or whole(record.get('id', 0)) in before:
        return
    slots = add_slot(state.snapshot())
    if slots:
        log('campaign tank %s came with a garage slot (%d slots)' % (effect.get('vehicle', ''), slots))


def hook_prize(module):
    original = module.grant
    if _hooked(original):
        return

    def grant(state, tier, days, now, seed):
        before = None
        try:
            before = owned_ids(state)
        except Exception as error:
            log('garage before the prize not read: %s' % error)
        award = original(state, tier, days, now, seed)
        if before is not None:
            try:
                settle_prize(state, award, before)
            except Exception as error:
                log('prize tank kept without a garage slot of its own: %s' % error)
        return award

    module.grant = _mark(grant)


def hook_campaign(module):
    original = module.grant
    if _hooked(original):
        return

    def grant(state, name, create):
        before = None
        try:
            before = owned_ids(state)
        except Exception as error:
            log('garage before the campaign tank not read: %s' % error)
        effect = original(state, name, create)
        if before is not None:
            try:
                settle_campaign(state, effect, before)
            except Exception as error:
                log('campaign tank kept without a garage slot of its own: %s' % error)
        return effect

    module.grant = _mark(grant)


def catch_up(store, snapshot):
    path = record_path(store)
    degraded = getattr(store, 'restore_degraded', None)
    if path is None or (callable(degraded) and degraded()):
        return 0
    known = read_known(path)
    pending = _state['pending'].setdefault(path, set())
    given = []
    for record in snapshot.get('vehicles') or ():
        source = record.get(SOURCE_FIELD) if isinstance(record, dict) else None
        if not source or record.get('rent'):
            continue
        source = str(source)
        if source in known:
            continue
        if not add_slot(snapshot):
            break
        pending.add(source)
        given.append(str(record.get('vehicleTypeName') or source))
    if given:
        store.mark_dirty()
        log('%d campaign tank(s) already in the garage got a garage slot of their own (%d slots): %s' % (
            len(given), whole(snapshot.get('accountSlots', 0)), ', '.join(given)))
    return len(given)


def remember_written(store, payload):
    path = record_path(store)
    if path is None:
        return
    pending = _state['pending'].pop(path, set()) | _state['pending'].pop(None, set())
    known = read_known(path)
    added = pending - known
    if not added:
        return
    known.update(added)
    write_known(path, known)


def hook_store(garage_store):
    store_class = garage_store.GarageStore
    apply = store_class.apply
    write = store_class._write_state
    if not _hooked(apply):
        def apply_saved(self, snapshot, *args, **kwargs):
            restored = apply(self, snapshot, *args, **kwargs)
            if restored:
                try:
                    catch_up(self, snapshot)
                except Exception as error:
                    log('campaign tanks already in the garage left as saved: %s' % error)
            return restored

        store_class.apply = _mark(apply_saved)
    if not _hooked(write):
        def write_state(self, payload, *args, **kwargs):
            written = write(self, payload, *args, **kwargs)
            if written:
                try:
                    remember_written(self, payload)
                except Exception as error:
                    log('garage slots of campaign tanks not recorded: %s' % error)
            return written

        store_class._write_state = _mark(write_state)


def install():
    if _state['installed']:
        return
    from gui.mods.offline_lan_0922 import personal_campaign_vehicles, vehicle_rentals
    from gui.mods.offline_lan_0922.account_rpc import garage_store
    hook_prize(vehicle_rentals)
    hook_campaign(personal_campaign_vehicles)
    hook_store(garage_store)
    _state['installed'] = True
    log('tanks won for good in missions and the campaign bring a garage slot of their own')


def init():
    try:
        install()
    except Exception as error:
        log('not active: %s' % error)


def fini():
    pass
