import sys

TAG = '[Rental Slots] '
MARK = '_rental_slots_hook'
FLAG = 'offlineRentalSlot'
_state = {'installed': False}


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


def rental_of(record):
    rent = record.get('rent') if isinstance(record, dict) else None
    if isinstance(rent, (list, tuple)) and len(rent) == 4 and isinstance(rent[0], dict):
        return rent
    return None


def flagged(record):
    rent = rental_of(record)
    return bool(rent is not None and rent[0].get(FLAG))


def add_slot(snapshot, record):
    rent = rental_of(record)
    if rent is None or rent[0].get(FLAG):
        return False
    slots = whole(snapshot.get('accountSlots', 0))
    if slots <= 0:
        return False
    rent[0][FLAG] = 1
    snapshot['accountSlots'] = slots + 1
    return True


def vehicle_name(compact_descr):
    try:
        from items import vehicles
        return vehicles.getVehicleType(compact_descr).name
    except Exception:
        return str(compact_descr)


def settle(state, award, before):
    if not isinstance(award, dict) or award.get('kind') != 'rental':
        return
    target = whole(award.get('vehicle_type'))
    record = next((row for row in state._records()
                   if whole(row.get('vehicleTypeCompactDescr', 0)) == target), None)
    rent = rental_of(record)
    if rent is None:
        return
    if whole(record.get('id', 0)) in before:
        rent[0][FLAG] = 1
        return
    snapshot = state.snapshot()
    if add_slot(snapshot, record):
        log('rental %s came with a garage slot (%d slots)' % (
            award.get('vehicle', target), whole(snapshot.get('accountSlots', 0))))


def hook_grant(module):
    original = module.grant
    if _hooked(original):
        return

    def grant(state, tier, days, now, seed):
        before = set()
        try:
            before = set(whole(row.get('id', 0)) for row in state._records() if flagged(row))
        except Exception as error:
            log('rentals before the prize not read: %s' % error)
        award = original(state, tier, days, now, seed)
        try:
            settle(state, award, before)
        except Exception as error:
            log('rental kept without a garage slot of its own: %s' % error)
        return award

    module.grant = _mark(grant)


def hook_sale(garage):
    state_class = garage.GarageState
    sell = state_class.sell_vehicle
    if _hooked(sell):
        return

    def sell_vehicle(self, vehicle_inventory_id, *args, **kwargs):
        with self._transaction():
            try:
                record = self._record(vehicle_inventory_id, touch=False)
            except Exception:
                record = None
            had_slot = record is not None and flagged(record)
            result = sell(self, vehicle_inventory_id, *args, **kwargs)
            if had_slot:
                slots = whole(self._snapshot.get('accountSlots', 0))
                if slots > 1:
                    self._snapshot['accountSlots'] = slots - 1
                    log('rental %s left with its garage slot (%d slots)' % (
                        vehicle_name(whole(record.get('vehicleTypeCompactDescr', 0))), slots - 1))
            return result

    state_class.sell_vehicle = _mark(sell_vehicle)


def catch_up(store, snapshot):
    degraded = getattr(store, 'restore_degraded', None)
    if callable(degraded) and degraded():
        return 0
    given = []
    for record in snapshot.get('vehicles') or ():
        if add_slot(snapshot, record):
            given.append(vehicle_name(whole(record.get('vehicleTypeCompactDescr', 0))))
    if given:
        store.mark_dirty()
        log('%d rental tank(s) already in the garage got a garage slot of their own (%d slots): %s' % (
            len(given), whole(snapshot.get('accountSlots', 0)), ', '.join(given)))
    return len(given)


def hook_store(garage_store):
    store_class = garage_store.GarageStore
    apply = store_class.apply
    if _hooked(apply):
        return

    def apply_saved(self, snapshot, *args, **kwargs):
        restored = apply(self, snapshot, *args, **kwargs)
        if restored:
            try:
                catch_up(self, snapshot)
            except Exception as error:
                log('rentals already in the garage left as saved: %s' % error)
        return restored

    store_class.apply = _mark(apply_saved)


def install():
    if _state['installed']:
        return
    from gui.mods.offline_lan_0922 import vehicle_rentals
    from gui.mods.offline_lan_0922.account_rpc import garage, garage_store
    hook_grant(vehicle_rentals)
    hook_sale(garage)
    hook_store(garage_store)
    _state['installed'] = True
    log('rental tanks bring a garage slot of their own and take it back when they leave')


def init():
    try:
        install()
    except Exception as error:
        log('not active: %s' % error)


def fini():
    pass
