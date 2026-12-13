import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import port_models
import xi_models

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
SETTINGS = os.path.join(HERE, 'defs', 'tier_xi.json')
LESTA_DEFS = os.path.join(PORTS, 'build', 'src_lesta', 'scripts', 'item_defs', 'vehicles')
ORIGINAL = os.path.join(PORTS, 'build', 'src_lesta_orig', 'scripts', 'item_defs', 'vehicles')
BASE = port_models.Packages
NAMED = ('list.xml', os.path.join('components', 'chassis.xml'), os.path.join('components', 'turrets.xml'))


def renames():
    with open(SETTINGS, encoding='utf-8') as handle:
        table = json.load(handle)['lesta'].get('renames', {})
    for nation, pairs in table.items():
        for old, new in pairs.items():
            if len(old) != len(new):
                raise SystemExit('%s -> %s: the packed files need names of the same length' % (old, new))
            yield nation, old, new


def swap(data, old, new):
    for a, b in ((old, new), (old.lower(), new.lower())):
        data = data.replace(a.encode('ascii'), b.encode('ascii'))
    return data


def source():
    for nation, old, new in renames():
        folder = os.path.join(LESTA_DEFS, nation)
        keep = os.path.join(ORIGINAL, nation)
        for rel in NAMED + (old + '.xml',):
            backup = os.path.join(keep, rel)
            if not os.path.isfile(backup):
                os.makedirs(os.path.dirname(backup), exist_ok=True)
                shutil.copy2(os.path.join(folder, rel), backup)
        for rel in NAMED:
            with open(os.path.join(keep, rel), 'rb') as handle:
                data = handle.read()
            with open(os.path.join(folder, rel), 'wb') as handle:
                handle.write(swap(data, old, new))
        with open(os.path.join(keep, old + '.xml'), 'rb') as handle:
            data = handle.read()
        with open(os.path.join(folder, new + '.xml'), 'wb') as handle:
            handle.write(swap(data, old, new))
        print('%s: %s written as %s (list.xml, chassis.xml, turrets.xml and the tank file renamed byte for byte)' % (nation, old, new))


class Renamed(BASE):
    pairs = []

    def back(self, rel):
        for old, new in self.pairs:
            rel = rel.replace(new, old).replace(new.lower(), old.lower())
        return rel

    def read(self, rel):
        data = BASE.read(self, self.back(rel))
        for old, new in self.pairs:
            data = swap(data, old, new)
        return data

    def real(self, rel):
        member = BASE.real(self, self.back(rel))
        for old, new in self.pairs:
            member = member.replace(old, new).replace(old.lower(), new.lower())
        return member

    def has(self, rel):
        return BASE.has(self, self.back(rel))


def models(argv):
    Renamed.pairs = [(old, new) for nation, old, new in renames()]
    port_models.Packages = Renamed
    xi_models.main([argv[0]] + argv[2:])


if __name__ == '__main__':
    if sys.argv[1:2] == ['source']:
        source()
    elif sys.argv[1:2] == ['models']:
        models(sys.argv)
    else:
        raise SystemExit('usage: xi_rename.py source | models --lesta <nation> [names]')
