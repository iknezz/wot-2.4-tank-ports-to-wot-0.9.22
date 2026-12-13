import dis
import marshal
import os
import sys
import types
import zipfile

MEMBER = 'scripts/common/items/vehicles.pyc'
FUNCTION = '_readLevel'
OLD = 10
NEW = 11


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


def patch(code, found):
    consts = []
    for value in code.co_consts:
        if isinstance(value, types.CodeType):
            value = patch(value, found)
        consts.append(value)
    if code.co_name == FUNCTION:
        hits = [index for index, value in enumerate(consts) if type(value) is int and value == OLD]
        if len(hits) != 1 or const_uses(code, hits[0]) != 1:
            raise SystemExit('%s in %s does not hold the tier limit %d once' % (FUNCTION, MEMBER, OLD))
        consts[hits[0]] = NEW
        found.append(code.co_firstlineno)
    return rebuild(code, consts)


def main(argv):
    global NEW
    if len(argv) < 3:
        raise SystemExit('usage: tier_xi_loader.py <scripts.pkg> <out vehicles.pyc> [top tier]')
    package, target = argv[1:3]
    NEW = int(argv[3]) if len(argv) > 3 else NEW
    with zipfile.ZipFile(package) as archive:
        data = archive.read(MEMBER)
    found = []
    code = patch(marshal.loads(data[8:]), found)
    if len(found) != 1:
        raise SystemExit('%s has %d functions named %s' % (MEMBER, len(found), FUNCTION))
    folder = os.path.dirname(target)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    with open(target, 'wb') as handle:
        handle.write(data[:8] + marshal.dumps(code))
    check = marshal.loads(open(target, 'rb').read()[8:])
    limits = []

    def collect(item):
        for value in item.co_consts:
            if isinstance(value, types.CodeType):
                collect(value)
        if item.co_name == FUNCTION:
            limits.extend(value for value in item.co_consts if type(value) is int and value in (OLD, NEW))
    collect(check)
    if limits != [NEW]:
        raise SystemExit('%s reads back with tier limits %r' % (target, limits))
    print('%s: %s (line %d) accepts tiers 1 to %d' % (target, FUNCTION, found[0], NEW))


if __name__ == '__main__':
    main(sys.argv)
