import os
import cPickle
import struct
import base64
import zipfile
import xml.etree.ElementTree as ET

from fake_math import Matrix, Vector2, Vector3, Vector4

VFS = None
OVERLAYS = []
CACHE = {}
MISSES = []


class Vfs(object):
    def __init__(self, game, mods, cache):
        self.mods = mods
        self.res = os.path.join(game, 'res')
        packages = os.path.join(self.res, 'packages')
        names = sorted(name for name in os.listdir(packages) if name.endswith('.pkg'))
        signature = [(name, os.path.getsize(os.path.join(packages, name)), int(os.path.getmtime(os.path.join(packages, name))))
                     for name in names]
        stored = cPickle.load(open(cache, 'rb')) if os.path.exists(cache) else None
        if stored is not None and stored[0] == signature:
            self.index = stored[1]
        else:
            self.index = {}
            for name in names:
                full = os.path.join(packages, name)
                for info in zipfile.ZipFile(full).infolist():
                    key = info.filename.lower().rstrip('/')
                    if key not in self.index:
                        self.index[key] = (full, info.filename)
            cPickle.dump((signature, self.index), open(cache, 'wb'), 2)
        self.zips = {}
        self.dirs = None

    def norm(self, path):
        return path.replace('\\', '/').strip('/')

    def local(self, path):
        rel = self.norm(path)
        for base in (self.mods, self.res):
            full = os.path.join(base, *rel.split('/'))
            if os.path.isfile(full):
                return full
        return None

    def read(self, path):
        full = self.local(path)
        if full:
            return open(full, 'rb').read()
        hit = self.index.get(self.norm(path).lower())
        if hit is None:
            return None
        package, member = hit
        if package not in self.zips:
            self.zips[package] = zipfile.ZipFile(package)
        return self.zips[package].read(member)

    def tree(self):
        if self.dirs is None:
            self.dirs = {}
            for key, (package, member) in self.index.items():
                parts = member.replace('\\', '/').strip('/').split('/')
                for cut in range(1, len(parts)):
                    self.dirs.setdefault('/'.join(parts[:cut]).lower(), set()).add(parts[cut])
            self.dirs.setdefault('', set()).update(set(k.split('/')[0] for k in self.dirs))
        return self.dirs

    def listdir(self, path):
        rel = self.norm(path)
        names = set()
        for base in (self.mods, self.res):
            full = os.path.join(base, *rel.split('/')) if rel else base
            if os.path.isdir(full):
                names.update(os.listdir(full))
        names.update(self.tree().get(rel.lower(), ()))
        return sorted(names)

    def isdir(self, path):
        rel = self.norm(path)
        for base in (self.mods, self.res):
            if os.path.isdir(os.path.join(base, *rel.split('/'))):
                return True
        return rel.lower() in self.tree()


def _f32(x):
    for p in range(1, 10):
        s = '%.*g' % (p, x)
        if struct.pack('<f', float(s)) == struct.pack('<f', x):
            return s
    return repr(x)


def _value(kind, raw):
    if kind == 1:
        return raw
    if kind == 2:
        n = len(raw)
        if n == 0:
            return '0'
        return str(struct.unpack({1: '<b', 2: '<h', 4: '<i', 8: '<q'}[n], raw)[0])
    if kind == 3:
        return ' '.join(_f32(x) for x in struct.unpack('<%df' % (len(raw) // 4), raw))
    if kind == 4:
        return 'true' if raw and raw != '\0' else 'false'
    if kind == 5:
        return base64.b64encode(raw)
    return ''


def _element(data, pos, names, name):
    count = struct.unpack('<H', data[pos:pos + 2])[0]
    pos += 2
    own = struct.unpack('<I', data[pos:pos + 4])[0]
    pos += 4
    kids = []
    for _ in range(count):
        kids.append(struct.unpack('<HI', data[pos:pos + 6]))
        pos += 6
    base = pos
    end = own & 0x0fffffff
    kind = own >> 28
    node = [name, _value(kind, data[base:base + end]) if kind else '', []]
    previous = end
    for index, info in kids:
        stop = info & 0x0fffffff
        kind = info >> 28
        if kind == 0:
            child, _ = _element(data, base + previous, names, names[index])
        else:
            child = [names[index], _value(kind, data[base + previous:base + stop]), []]
        node[2].append(child)
        previous = stop
    return node, base + previous


def parse(data, name):
    if data[:4] == '\x45\x4e\xa1\x62':
        names = []
        pos = 5
        while True:
            end = data.index('\0', pos)
            text = data[pos:end]
            pos = end + 1
            if not text:
                break
            names.append(text)
        node, _ = _element(data, pos, names, name)
        return node
    if data[:3] == '\xef\xbb\xbf':
        data = data[3:]

    def convert(element):
        return [element.tag, (element.text or '').encode('utf-8') if isinstance(element.text, unicode) else (element.text or ''),
                [convert(child) for child in element]]
    root = convert(ET.fromstring(data))
    root[0] = name
    return root


def _floats(text, count):
    try:
        values = [float(x) for x in text.split()]
    except ValueError:
        return None
    if len(values) != count:
        return None
    return values


class DataSection(object):
    def __init__(self, node, path):
        self._node = node
        self._path = path

    def __repr__(self):
        return '<DataSection %s>' % self._path

    @property
    def name(self):
        return self._node[0]

    def _kids(self):
        return self._node[2]

    def _child(self, name):
        if name == '':
            return self
        if '/' in name:
            section = self
            for part in name.split('/'):
                if section is None:
                    return None
                section = section._child(part)
            return section
        for kid in self._node[2]:
            if kid[0] == name:
                return DataSection(kid, self._path + '/' + name)
        return None

    def __getitem__(self, name):
        if isinstance(name, int):
            return self.child(name)
        return self._child(name)

    def __contains__(self, name):
        return self._child(name) is not None

    def has_key(self, name):
        return self._child(name) is not None

    def __len__(self):
        return len(self._node[2])

    def __nonzero__(self):
        return True

    def __iter__(self):
        return iter(self.values())

    def child(self, index):
        kid = self._node[2][index]
        return DataSection(kid, self._path + '/' + kid[0])

    def childName(self, index):
        return self._node[2][index][0]

    def keys(self):
        return [kid[0] for kid in self._node[2]]

    def values(self):
        return [DataSection(kid, self._path + '/' + kid[0]) for kid in self._node[2]]

    def items(self):
        return [(kid[0], DataSection(kid, self._path + '/' + kid[0])) for kid in self._node[2]]

    @property
    def asString(self):
        return self._node[1].strip()

    @property
    def asWideString(self):
        return self._node[1].strip().decode('utf-8', 'replace')

    @property
    def asBinary(self):
        return self._node[1]

    @property
    def asInt(self):
        text = self._node[1].strip()
        try:
            return int(text)
        except ValueError:
            try:
                return int(float(text))
            except ValueError:
                return 0

    @property
    def asInt64(self):
        return self.asInt

    @property
    def asFloat(self):
        try:
            return float(self._node[1].strip())
        except ValueError:
            return 0.0

    @property
    def asDouble(self):
        return self.asFloat

    @property
    def asBool(self):
        text = self._node[1].strip().lower()
        if text in ('true', '1'):
            return True
        return False

    @property
    def asVector2(self):
        values = _floats(self._node[1], 2)
        return Vector2(*values) if values else Vector2(0.0, 0.0)

    @property
    def asVector3(self):
        values = _floats(self._node[1], 3)
        return Vector3(*values) if values else Vector3(0.0, 0.0, 0.0)

    @property
    def asVector4(self):
        values = _floats(self._node[1], 4)
        return Vector4(*values) if values else Vector4(0.0, 0.0, 0.0, 0.0)

    @property
    def asMatrix(self):
        values = _floats(self._node[1], 12)
        if values is None and self._child('row0') is not None:
            values = []
            for index in range(4):
                row = self._child('row%d' % index)
                values.extend(_floats(row._node[1], 3) if row is not None and _floats(row._node[1], 3) else [0.0, 0.0, 0.0])
        return Matrix.from_floats(values) if values else Matrix()

    def readMatrix(self, name, default=None):
        return self._read(name, 'asMatrix', default if default is not None else Matrix())

    def _read(self, name, attribute, default):
        section = self._child(name)
        if section is None:
            return default
        return getattr(section, attribute)

    def readString(self, name, default=''):
        return self._read(name, 'asString', default)

    def readWideString(self, name, default=u''):
        return self._read(name, 'asWideString', default)

    def readInt(self, name, default=0):
        return self._read(name, 'asInt', default)

    def readInt64(self, name, default=0):
        return self._read(name, 'asInt64', default)

    def readFloat(self, name, default=0.0):
        return self._read(name, 'asFloat', default)

    def readDouble(self, name, default=0.0):
        return self._read(name, 'asFloat', default)

    def readBool(self, name, default=False):
        return self._read(name, 'asBool', default)

    def readVector2(self, name, default=None):
        return self._read(name, 'asVector2', default if default is not None else Vector2(0.0, 0.0))

    def readVector3(self, name, default=None):
        return self._read(name, 'asVector3', default if default is not None else Vector3(0.0, 0.0, 0.0))

    def readVector4(self, name, default=None):
        return self._read(name, 'asVector4', default if default is not None else Vector4(0.0, 0.0, 0.0, 0.0))

    def readBlob(self, name, default=''):
        return self._read(name, 'asBinary', default)

    def _all(self, name):
        return [DataSection(kid, self._path + '/' + name) for kid in self._node[2] if kid[0] == name]

    def readStrings(self, name):
        return tuple(section.asString for section in self._all(name))

    def readWideStrings(self, name):
        return tuple(section.asWideString for section in self._all(name))

    def readInts(self, name):
        return tuple(section.asInt for section in self._all(name))

    def readFloats(self, name):
        return tuple(section.asFloat for section in self._all(name))

    def readVector3s(self, name):
        return tuple(section.asVector3 for section in self._all(name))


def _load(path):
    key = path.replace('\\', '/').strip('/').lower()
    if key in CACHE:
        return CACHE[key]
    data = None
    for base in OVERLAYS:
        full = os.path.join(base, *path.replace('\\', '/').strip('/').split('/'))
        if os.path.isfile(full):
            data = open(full, 'rb').read()
            break
    if data is None:
        data = VFS.read(path)
    if data is None:
        CACHE[key] = None
        return None
    name = path.replace('\\', '/').strip('/').split('/')[-1]
    node = parse(data, name)
    CACHE[key] = node
    return node


def openSection(path, createIfMissing=False):
    clean = path.replace('\\', '/').strip('/')
    parts = clean.split('/')
    for cut in range(len(parts), 0, -1):
        head = '/'.join(parts[:cut])
        if '.' not in parts[cut - 1] and cut != len(parts):
            continue
        try:
            node = _load(head)
        except Exception as error:
            raise IOError('cannot parse %s: %s' % (head, error))
        if node is None:
            continue
        section = DataSection(node, head)
        for part in parts[cut:]:
            section = section._child(part)
            if section is None:
                break
        if section is not None:
            return section
        break
    if VFS.isdir(clean):
        names = VFS.listdir(clean)
        return DataSection([parts[-1], '', [[n, '', []] for n in names]], clean)
    MISSES.append(clean)
    return None


def isFile(path):
    return VFS.read(path) is not None


def isDir(path):
    return VFS.isdir(path)


def purge(path, recursive=False):
    pass


def resolveToAbsolutePath(path):
    return path


def activeConsumer():
    return None
