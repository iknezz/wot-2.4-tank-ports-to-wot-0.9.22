import dis
import marshal
import os
import sys
import types
import zipfile

MEMBER = 'scripts/common/potapov_quests.pyc'
FUNCTION = '__readQuestList'
OWNER = 'PQCache'
OLD = 10
LOADS = 2


def rebuild(code, consts):
    return types.CodeType(code.co_argcount, code.co_nlocals, code.co_stacksize, code.co_flags, code.co_code,
                          tuple(consts), code.co_names, code.co_varnames, code.co_filename, code.co_name,
                          code.co_firstlineno, code.co_lnotab, code.co_freevars, code.co_cellvars)


def const_uses(code, index):
    uses = 0
    raw = code.co_code
    position = 0
    while position < len(raw):
        op = ord(raw[position])
        if op >= dis.HAVE_ARGUMENT:
            argument = ord(raw[position + 1]) | ord(raw[position + 2]) << 8
            if op == dis.opmap['LOAD_CONST'] and argument == index:
                uses += 1
            position += 3
        else:
            position += 1
    return uses


def patch(code, path, found, new):
    consts = []
    for value in code.co_consts:
        if isinstance(value, types.CodeType):
            value = patch(value, path + (code.co_name,), found, new)
        consts.append(value)
    if code.co_name == FUNCTION and path[-1:] == (OWNER,):
        hits = [index for index, value in enumerate(consts) if type(value) is int and value == OLD]
        if len(hits) != 1 or const_uses(code, hits[0]) != LOADS:
            raise SystemExit('%s.%s in %s does not hold the tier limit %d in its two level reads' % (OWNER, FUNCTION, MEMBER, OLD))
        consts[hits[0]] = new
        found.append(code.co_firstlineno)
    return rebuild(code, consts)


def limits_of(code, top, path=()):
    found = []
    for value in code.co_consts:
        if isinstance(value, types.CodeType):
            found.extend(limits_of(value, top, path + (code.co_name,)))
    if code.co_name == FUNCTION and path[-1:] == (OWNER,):
        found.extend(value for value in code.co_consts if type(value) is int and value in (OLD, top))
    return found


def main(argv):
    if len(argv) != 4:
        raise SystemExit('usage: campaign_loader.py <scripts.pkg> <out potapov_quests.pyc> <top tier>')
    package, target, top = argv[1], argv[2], int(argv[3])
    if top <= OLD:
        raise SystemExit('the top tier must be above %d' % OLD)
    with zipfile.ZipFile(package) as archive:
        data = archive.read(MEMBER)
    found = []
    code = patch(marshal.loads(data[8:]), (), found, top)
    if len(found) != 1:
        raise SystemExit('%s has %d functions %s.%s' % (MEMBER, len(found), OWNER, FUNCTION))
    folder = os.path.dirname(target)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    with open(target, 'wb') as handle:
        handle.write(data[:8] + marshal.dumps(code))
    written = open(target, 'rb').read()
    if written[:8] != data[:8] or limits_of(marshal.loads(written[8:]), top) != [top]:
        raise SystemExit('%s does not read back with the tier limit %d' % (target, top))
    print('%s: %s.%s (line %d) reads missions for tiers 1 to %d' % (target, OWNER, FUNCTION, found[0], top))


if __name__ == '__main__':
    main(sys.argv)
