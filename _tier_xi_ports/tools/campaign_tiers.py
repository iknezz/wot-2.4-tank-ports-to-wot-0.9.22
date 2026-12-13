import os
import subprocess
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bwxml
import port_defs

HERE = os.path.dirname(os.path.abspath(__file__))
LOADER = os.path.join(HERE, 'campaign_loader.py')
LIST_MEMBER = 'scripts/item_defs/potapov_quests/list.xml'
SCRIPT_TARGET = ('scripts', 'common', 'potapov_quests.pyc')
STOCK_TOP = 10
BRANCH = 'regular_'


def values(node):
    return [(quest.name, [(field.name, field.text) for field in quest.children]) for quest in node.children]


def build_list(package, payload, level):
    with zipfile.ZipFile(package) as archive:
        data = archive.read(LIST_MEMBER)
    stock = bwxml.loads(data, LIST_MEMBER)
    node = bwxml.loads(data, LIST_MEMBER)
    raised = []
    for quest in node.children:
        top = quest.get('maxLevel')
        if quest.name.startswith(BRANCH) and top is not None and int(top.text) == STOCK_TOP:
            top.text = str(level)
            raised.append(quest.name)
    target = os.path.join(payload, *LIST_MEMBER.split('/'))
    bwxml.save(target, node, 'list.xml')
    written = values(port_defs.load(target))
    expected = values(stock)
    if len(written) != len(expected):
        raise SystemExit('%s: %d missions written, %d in the stock list' % (target, len(written), len(expected)))
    for (name, fields), (stock_name, stock_fields) in zip(written, expected):
        if name != stock_name or [key for key, _ in fields] != [key for key, _ in stock_fields]:
            raise SystemExit('%s: %s does not keep the stock fields' % (target, name))
        for (key, text), (_, stock_text) in zip(fields, stock_fields):
            want = str(level) if key == 'maxLevel' and name in raised else stock_text.strip()
            if text != want:
                raise SystemExit('%s: %s %s is %r, wanted %r' % (target, name, key, text, want))
    return '%s: %d regular missions up to tier %d (were up to %d), %d other missions as stock' % (
        LIST_MEMBER, len(raised), level, STOCK_TOP, len(expected) - len(raised))


def build_loader(python27, package, payload, level):
    target = os.path.join(payload, *SCRIPT_TARGET)
    result = subprocess.run([python27, '-E', '-s', '-B', LOADER, package, target, str(level)],
                            capture_output=True, text=True)
    if result.returncode:
        raise SystemExit('campaign_loader.py failed:\n%s%s' % (result.stdout, result.stderr))
    return result.stdout.strip()


def build(python27, package, payload, level):
    return [build_loader(python27, package, payload, level), build_list(package, payload, level)]


def main(argv):
    if len(argv) != 5:
        raise SystemExit('usage: campaign_tiers.py <python27> <scripts.pkg> <payload res_mods folder> <top tier>')
    for line in build(argv[1], argv[2], argv[3], int(argv[4])):
        print(line)


if __name__ == '__main__':
    main(sys.argv)
