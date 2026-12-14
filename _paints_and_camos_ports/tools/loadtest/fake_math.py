import math


class _Vector(object):
    SIZE = 0
    NAMES = 'xyzw'

    def __init__(self, *args):
        if len(args) == 1 and hasattr(args[0], '__iter__'):
            args = tuple(args[0])
        if len(args) == 1:
            args = (args[0],) * self.SIZE
        if not args:
            args = (0.0,) * self.SIZE
        if len(args) != self.SIZE:
            raise TypeError('%s needs %d values, got %r' % (type(self).__name__, self.SIZE, args))
        object.__setattr__(self, '_v', [float(a) for a in args])

    def __getattr__(self, name):
        if name in self.NAMES[:self.SIZE]:
            return self._v[self.NAMES.index(name)]
        raise AttributeError(name)

    def __setattr__(self, name, value):
        if name in self.NAMES[:self.SIZE]:
            self._v[self.NAMES.index(name)] = float(value)
        else:
            object.__setattr__(self, name, value)

    def __iter__(self):
        return iter(self._v)

    def __len__(self):
        return self.SIZE

    def __getitem__(self, index):
        return self._v[index]

    def __setitem__(self, index, value):
        self._v[index] = float(value)

    def __repr__(self):
        return '(%s)' % ', '.join('%g' % v for v in self._v)

    def _other(self, other):
        if isinstance(other, (int, long, float)):
            return [float(other)] * self.SIZE
        return list(other)

    def __add__(self, other):
        return type(self)(*[a + b for a, b in zip(self._v, self._other(other))])

    __radd__ = __add__

    def __sub__(self, other):
        return type(self)(*[a - b for a, b in zip(self._v, self._other(other))])

    def __rsub__(self, other):
        return type(self)(*[b - a for a, b in zip(self._v, self._other(other))])

    def __mul__(self, other):
        return type(self)(*[a * b for a, b in zip(self._v, self._other(other))])

    __rmul__ = __mul__

    def __div__(self, other):
        return type(self)(*[a / b for a, b in zip(self._v, self._other(other))])

    __truediv__ = __div__

    def __neg__(self):
        return type(self)(*[-a for a in self._v])

    def __eq__(self, other):
        try:
            return list(self._v) == [float(x) for x in other]
        except TypeError:
            return False

    def __ne__(self, other):
        return not self.__eq__(other)

    def __hash__(self):
        return hash(tuple(self._v))

    def tuple(self):
        return tuple(self._v)

    def list(self):
        return list(self._v)

    def length(self):
        return math.sqrt(sum(a * a for a in self._v))

    @property
    def lengthSquared(self):
        return sum(a * a for a in self._v)

    def dot(self, other):
        return sum(a * b for a, b in zip(self._v, other))

    def normalise(self):
        size = self.length()
        if size:
            self._v = [a / size for a in self._v]

    def set(self, *args):
        if len(args) == 1:
            args = tuple(args[0])
        self._v = [float(a) for a in args]

    def scale(self, factor):
        return type(self)(*[a * factor for a in self._v])

    def distTo(self, other):
        return math.sqrt(sum((a - b) ** 2 for a, b in zip(self._v, other)))

    def distSqrTo(self, other):
        return sum((a - b) ** 2 for a, b in zip(self._v, other))


class Vector2(_Vector):
    SIZE = 2


class Vector3(_Vector):
    SIZE = 3

    def cross(self, other):
        a = self._v
        b = list(other)
        return Vector3(a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])

    @property
    def yaw(self):
        return math.atan2(self._v[0], self._v[2])

    @property
    def pitch(self):
        return -math.atan2(self._v[1], math.hypot(self._v[0], self._v[2]))


class Vector4(_Vector):
    SIZE = 4


class Matrix(object):
    def __init__(self, *args):
        self.rows = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
        if len(args) == 1 and isinstance(args[0], Matrix):
            self.rows = [list(row) for row in args[0].rows]

    @classmethod
    def from_floats(cls, values):
        matrix = cls()
        for index in range(4):
            matrix.rows[index][:3] = values[index * 3:index * 3 + 3]
        return matrix

    def get(self, row, column):
        return self.rows[row][column]

    def setTranslate(self, vector):
        self.rows[3][:3] = list(vector)[:3]

    def setIdentity(self):
        self.rows = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]

    def preMultiply(self, other):
        pass

    def postMultiply(self, other):
        pass

    def __getattr__(self, name):
        def method(*args, **kwargs):
            return None
        return method

    @property
    def translation(self):
        return Vector3(self.rows[3][:3])

    def applyPoint(self, point):
        return Vector3(point)

    def applyVector(self, vector):
        return Vector3(vector)
