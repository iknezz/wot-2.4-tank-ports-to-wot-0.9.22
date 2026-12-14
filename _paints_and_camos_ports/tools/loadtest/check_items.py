import imp
import os
import struct
import sys
import traceback
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import check_load
import fake_resmgr

ADDON = ('scripts', 'client', 'gui', 'mods', 'mod_offline_lan_0922_paints_camos.pyc')
ID_BASE = 40000
FORMATS = ('DXT1', 'DXT3', 'DXT5')
KINDS = (('paints', 1), ('camouflages', 2))
STYLES = 'styles'
STYLE_PRICE = 'style gold'
UNSEEN = ('custom paint notInShop', 'legacy notInShop')
PNG = '\x89PNG\r\n\x1a\n'


def read_file(payload, path):
    full = os.path.join(payload, *path.replace('\\', '/').split('/'))
    if os.path.isfile(full):
        with open(full, 'rb') as handle:
            return handle.read()
    return fake_resmgr.VFS.read(path)


def sample_vehicles(nations, vehicles):
    chosen = []
    for nation_id, nation in enumerate(nations.NAMES):
        listing = vehicles.g_list.getList(nation_id)
        seen = set()
        for type_id in sorted(listing):
            entry = listing[type_id]
            key = (entry.level, 'premium' in entry.tags)
            if key in seen:
                continue
            seen.add(key)
            try:
                chosen.append(vehicles.g_cache.vehicle(nation_id, type_id))
            except Exception:
                pass
    return chosen


def texture_problem(payload, kind, item):
    data = read_file(payload, item.texture) if item.texture else None
    if not data:
        return 'texture %r is not in the payload or the game' % item.texture
    if kind == 'paints':
        return None if data[:8] == PNG else 'icon %s is not a PNG picture' % item.texture
    if data[:4] != 'DDS ':
        return 'texture %s is not a DDS file' % item.texture
    fourcc = data[84:88]
    if fourcc not in FORMATS:
        return 'texture %s has the format %r' % (item.texture, fourcc)
    height, width = struct.unpack('<2I', data[12:20])
    levels = max(1, struct.unpack('<I', data[28:32])[0])
    block = 8 if fourcc == 'DXT1' else 16
    size = sum(max(1, (max(1, width >> i) + 3) // 4) * max(1, (max(1, height >> i) + 3) // 4) * block
               for i in range(levels))
    if len(data) != 128 + size:
        return 'texture %s is %d bytes, its header says %d' % (item.texture, len(data), 128 + size)
    return None


def lowest_bit(mask):
    return mask & -mask


def outfit_problem(customizations, constants, cache, kind, item, vehicle):
    if kind == 'paints':
        area = lowest_bit(constants.ApplyArea.USER_PAINT_ALLOWED_REGIONS_VALUE & constants.ApplyArea.HULL_PAINT_REGIONS_VALUE
                          if hasattr(constants.ApplyArea, 'HULL_PAINT_REGIONS_VALUE')
                          else constants.ApplyArea.USER_PAINT_ALLOWED_REGIONS_VALUE)
        if item.getAmount(area) is None:
            return 'no paint amount for area %d' % area
        outfit = customizations.CustomizationOutfit(paints=[customizations.PaintComponent(item.id, area)])
    else:
        area = item.componentsCovering or (item.compatibleParts & constants.ApplyArea.HULL) or lowest_bit(item.compatibleParts)
        outfit = customizations.CustomizationOutfit(camouflages=[customizations.CamouflageComponent(
            item.id, len(item.scales) - 1, area, len(item.palettes) - 1)])
    descr = outfit.makeCompDescr()
    back = customizations.parseOutfitDescr(descr)
    found = [c.id for c in (back.paints if kind == 'paints' else back.camouflages)]
    if found != [item.id]:
        return 'the outfit descriptor reads back %r' % (found,)
    if vehicle is None:
        return None
    for season in constants.SeasonType.COMMON_SEASONS:
        if not item.season & season:
            continue
        result = cache.validateOutfit(vehicle, back, set(), season)
        if not result[0]:
            return 'validateOutfit: %s' % (result[1],)
    return None


def check_items(payload, game, nations, vehicles, added):
    from items import customizations
    from items.components import c11n_components
    from items.components import c11n_constants
    import items as items_module
    cache = vehicles.g_cache.customization20()
    catalogue = imp.load_source('offline_price_catalogue_items', os.path.join(game, *(check_load.OFFLINE_MOD + ('price_catalogue.py',))))
    sample = sample_vehicles(nations, vehicles)
    print 'sample of %d vehicle types for the filters' % len(sample)
    problems = []
    fitted = {}
    for kind, type_id in KINDS:
        storage = getattr(cache, kind)
        fitting = []
        for identifier in sorted(added[kind]):
            item = storage[identifier]
            label = '%s %d' % (kind, identifier)
            if identifier < ID_BASE or identifier > 65535:
                problems.append('%s: id outside this pack\'s range' % label)
            if c11n_components.splitIntDescr(item.compactDescr) != (type_id, identifier):
                problems.append('%s: compact descriptor %r does not split back' % (label, item.compactDescr))
            if items_module.parseIntCompactDescr(item.compactDescr)[2] != identifier:
                problems.append('%s: compact descriptor does not hold the id' % label)
            price = catalogue.CUSTOMIZATION_GROUP_PRICES.get(item.priceGroup)
            if price is None:
                problems.append('%s: the offline mod has no price for group %r' % (label, item.priceGroup))
            elif (price[2] and item.priceGroup not in UNSEEN) or not (price[0] or price[1]):
                problems.append('%s: price group %r is hidden or free (%r)' % (label, item.priceGroup, price))
            if cache.itemToPriceGroup.get(item.compactDescr) is None:
                problems.append('%s: the game has no price group entry' % label)
            if not item.userString or item.userString.startswith('#'):
                problems.append('%s: name %r' % (label, item.userString))
            if not item.season & c11n_constants.SeasonType.ALL:
                problems.append('%s: season %r' % (label, item.season))
            if item.tags:
                problems.append('%s: tags %r' % (label, sorted(item.tags)))
            if kind == 'camouflages':
                if not item.palettes or any(len(palette) != 4 for palette in item.palettes):
                    problems.append('%s: palettes %r' % (label, item.palettes))
                if not item.scales or len(item.scales) < 1:
                    problems.append('%s: scales %r' % (label, item.scales))
            else:
                if item.color is None or not (0.0 <= item.gloss <= 1.0) or not (0.0 <= item.metallic <= 1.0):
                    problems.append('%s: colour %r gloss %r metallic %r' % (label, item.color, item.gloss, item.metallic))
            found = texture_problem(payload, kind, item)
            if found:
                problems.append('%s: %s' % (label, found))
            matching = [v for v in sample if item.filter is None or item.filter.matchVehicleType(v)]
            fitting.append(len(matching))
            if not matching:
                problems.append('%s: fits none of the sample vehicles (filter %s)' % (label, item.filter))
            try:
                found = outfit_problem(customizations, c11n_constants, cache, kind, item, matching[0] if matching else None)
            except Exception:
                found = traceback.format_exc().rstrip()[-600:]
            if found:
                problems.append('%s: %s' % (label, found))
        fitted[kind] = fitting
        if fitting:
            print '%s: %d new items checked; they fit %d to %d of the %d sample vehicles' % (
                kind, len(fitting), min(fitting), max(fitting), len(sample))
    problems += check_styles(payload, catalogue, cache, customizations, c11n_constants, sample, added)
    return problems


def check_styles(payload, catalogue, cache, customizations, constants, sample, added):
    problems = []
    fitting = []
    parts = 0
    unseen = 0
    for identifier in sorted(added[STYLES]):
        item = cache.styles[identifier]
        label = 'style %d' % identifier
        if identifier < ID_BASE or identifier > 65535:
            problems.append('%s: id outside this pack\'s range' % label)
        price = catalogue.CUSTOMIZATION_GROUP_PRICES.get(item.priceGroup)
        if item.priceGroup != STYLE_PRICE or price is None or price[2] or not (price[0] or price[1]):
            problems.append('%s: price group %r (%r)' % (label, item.priceGroup, price))
        if cache.itemToPriceGroup.get(item.compactDescr) is None:
            problems.append('%s: the game has no price group entry' % label)
        if not item.userString or item.userString.startswith('#'):
            problems.append('%s: name %r' % (label, item.userString))
        data = read_file(payload, item.texture) if item.texture else None
        if not data or data[:8] != PNG:
            problems.append('%s: picture %r is not a PNG in the payload' % (label, item.texture))
        if item.isRent or item.tags:
            problems.append('%s: rental %r tags %r' % (label, item.isRent, sorted(item.tags)))
        matching = [v for v in sample if item.filter is None or item.filter.matchVehicleType(v)]
        fitting.append(len(matching))
        if not matching:
            problems.append('%s: fits none of the sample vehicles' % label)
        if not item.outfits:
            problems.append('%s: no outfit' % label)
        for season, outfit in sorted(item.outfits.items()):
            try:
                if not (outfit.paints or outfit.camouflages) and season in constants.SeasonType.COMMON_SEASONS:
                    problems.append('%s: the outfit of season %r is empty' % (label, season))
                for component, storage in [(c, cache.paints) for c in outfit.paints] + [(c, cache.camouflages) for c in outfit.camouflages]:
                    parts += 1
                    if component.id not in storage:
                        problems.append('%s: part %d is not in the game' % (label, component.id))
                        continue
                    part = storage[component.id]
                    if part.priceGroup in UNSEEN:
                        unseen += 1
                    if hasattr(component, 'palette') and not 0 <= component.palette < len(part.palettes):
                        problems.append('%s: palette %d of camouflage %d' % (label, component.palette, component.id))
                    if hasattr(component, 'patternSize') and not 0 <= component.patternSize < len(part.scales):
                        problems.append('%s: pattern size %d of camouflage %d' % (label, component.patternSize, component.id))
                for effect in outfit.modifications:
                    if effect not in cache.modifications:
                        problems.append('%s: effect %d is not in the game' % (label, effect))
                back = customizations.parseOutfitDescr(outfit.makeCompDescr())
                if sorted(c.id for c in back.camouflages) != sorted(c.id for c in outfit.camouflages) or \
                        sorted(c.id for c in back.paints) != sorted(c.id for c in outfit.paints):
                    problems.append('%s: the outfit of season %r does not read back' % (label, season))
            except Exception:
                problems.append('%s: %s' % (label, traceback.format_exc().rstrip()[-500:]))
    if fitting:
        print 'styles: %d new styles checked; they fit %d to %d of the %d sample vehicles; %d parts in their outfits, %d of them unseen items' % (
            len(fitting), min(fitting), max(fitting), len(sample), parts, unseen)
    return problems


def offline_prices(game, vehicles, added):
    catalogue = imp.load_source('offline_price_catalogue_run', os.path.join(game, *(check_load.OFFLINE_MOD + ('price_catalogue.py',))))
    cache = vehicles.g_cache.customization20()
    prices = {}
    hidden = set()
    count = 0
    for collection_name in ('paints', 'camouflages', 'decals', 'modifications', 'styles'):
        for item in getattr(cache, collection_name).values():
            price = catalogue.CUSTOMIZATION_GROUP_PRICES.get(item.priceGroup)
            if price is None:
                if collection_name in added and item.id in added[collection_name]:
                    raise ValueError('unknown customization price group %r' % item.priceGroup)
                continue
            prices[item.compactDescr] = catalogue.money(price)
            if price[2]:
                hidden.add(item.compactDescr)
            count += 1
    mine = [getattr(cache, kind)[identifier].compactDescr for kind in added for identifier in added[kind]]
    sold = [cd for cd in mine if cd in prices and cd not in hidden]
    kept = [cd for cd in mine if cd in prices and cd in hidden]
    print 'offline mod price loop: %d items priced; of this pack\'s %d, %d are on sale (%s) and %d are unseen parts of styles' % (
        count, len(mine), len(sold), ', '.join(sorted(set(repr(prices[cd]) for cd in sold))), len(kept))
    return [] if len(sold) + len(kept) == len(mine) else ['%d items of this pack have no price' % (len(mine) - len(sold) - len(kept))]


def hook_problems(addon, vehicles):
    problems = []
    cache = vehicles.g_cache.customization20()
    again = addon.inject()
    if sum(again.values()) != sum(addon._state['counts'].values()) or addon._state['cache'] is not cache:
        problems.append('a second inject changed the result')
    from items.readers import c11n_readers
    from items.components import c11n_components
    import ResMgr
    try:
        addon.read_file(ResMgr, c11n_readers, cache, c11n_components.PaintItem, 'paint', 'paints', 'all')
        problems.append('reading a file twice was not refused')
    except ValueError as error:
        print 'a second read is refused: %s' % error
    package = types.ModuleType('gui.mods.offline_lan_0922')
    bootstrap = types.ModuleType('gui.mods.offline_lan_0922.bootstrap')
    calls = []
    bootstrap._selected_vehicle = lambda *args, **kwargs: calls.append(args) or 'record'
    package.bootstrap = bootstrap
    saved = dict((name, sys.modules.get(name)) for name in ('gui.mods.offline_lan_0922', 'gui.mods.offline_lan_0922.bootstrap'))
    sys.modules['gui.mods.offline_lan_0922'] = package
    sys.modules['gui.mods.offline_lan_0922.bootstrap'] = bootstrap
    try:
        addon.hook_bootstrap()
        addon.hook_bootstrap()
        if bootstrap._selected_vehicle('config') != 'record' or calls != [('config',)]:
            problems.append('the wrapped bootstrap._selected_vehicle does not pass its call on')
        else:
            print 'bootstrap._selected_vehicle is wrapped once and passes its call on'
    finally:
        for name, module in saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module
    return problems


def main(argv):
    if len(argv) < 4:
        raise SystemExit('usage: check_items.py <game folder> <res_mods folder or -> <payload res_mods folder>')
    game = os.path.abspath(argv[1])
    work = check_load.WORK
    if not os.path.isdir(work):
        os.makedirs(work)
    empty = os.path.join(work, 'no_mods')
    if not os.path.isdir(empty):
        os.makedirs(empty)
    mods = empty if argv[2] == '-' else os.path.abspath(argv[2])
    payload = os.path.abspath(argv[3])
    fake_resmgr.VFS = fake_resmgr.Vfs(game, mods, os.path.join(work, 'pkg_index.pickle'))
    root = check_load.build_pyroot(check_load.game_scripts(game), mods)
    sys.path[1:1] = [os.path.join(root, part) for part in check_load.SCRIPT_PARTS]
    sys.meta_path.insert(0, check_load.Finder())
    print 'testing %s on top of %s over %s' % (payload, 'the stock game alone' if mods == empty else mods, os.path.join(game, 'res'))
    import nations
    import items
    items._g_itemTypes = items._readItemTypes()
    from items import stun
    stun.init()
    from items import vehicles
    vehicles.init(False, None)
    cache = vehicles.g_cache.customization20()
    before = dict((kind, set(getattr(cache, kind))) for kind in [k for k, t in KINDS] + [STYLES])
    print 'before: %d paints, %d camouflages, nations %s' % (len(before['paints']), len(before['camouflages']), ', '.join(nations.NAMES))
    fake_resmgr.OVERLAYS.insert(0, payload)
    addon = imp.load_compiled('paints_camos_addon', os.path.join(payload, *ADDON))
    lines = []
    addon.log = lambda text: lines.append(text)
    counts = addon.inject()
    for line in lines:
        print 'add-on: %s' % line
    added = dict((kind, set(getattr(cache, kind)) - before[kind]) for kind in before)
    print 'after: %d paints (+%d), %d camouflages (+%d), %d styles (+%d)' % (
        len(cache.paints), len(added['paints']), len(cache.camouflages), len(added['camouflages']), len(cache.styles), len(added[STYLES]))
    problems = list(addon._state['problems'])
    for kind in sorted(added):
        if counts.get(kind) != len(added[kind]) or not added[kind]:
            problems.append('%s: the add-on reports %r, the cache gained %d' % (kind, counts.get(kind), len(added[kind])))
    try:
        problems += check_items(payload, game, nations, vehicles, added)
        problems += offline_prices(game, vehicles, added)
        problems += hook_problems(addon, vehicles)
    except Exception:
        problems.append('the check itself failed:\n' + traceback.format_exc().rstrip()[-2500:])
    for problem in problems[:60]:
        print 'problem: %s' % problem
    if len(problems) > 60:
        print '... and %d more' % (len(problems) - 60)
    print 'RESULT: %s' % ('every new paint, camouflage and preset style loads, is priced and can be put on a tank' if not problems
                          else '%d problem(s)' % len(problems))
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
