# Reads the float curves of a Unity .anim file (YAML text, "Force Text" serialization) and
# evaluates them like Unity does (cubic Hermite between keys with their in / out slopes).
# Humanoid clips keep their muscles here: path "" + attribute "Left Arm Down-Up", "RootT.x", ...
import bisect
import re


def parse_float_curves(path):
    """{(path, attribute): [key dicts]} of the clip's m_FloatCurves."""
    lines = open(path, encoding='utf-8').read().split('\n')
    s = next(i for i, l in enumerate(lines) if l.startswith('  m_FloatCurves:'))
    e = next(i for i in range(s + 1, len(lines)) if re.match(r'^  m_\w+:', lines[i]))
    curves = {}
    keys, cur, attr = [], None, None
    fields = ('time', 'value', 'inSlope', 'outSlope', 'weightedMode', 'inWeight', 'outWeight')
    for l in lines[s + 1:e]:
        t = l.strip()
        if l.startswith('  - ') and t.startswith('- serializedVersion'):
            keys = []  # a new curve
        elif t.startswith('- serializedVersion: 3'):
            cur = {}
            keys.append(cur)
        elif cur is not None and ':' in t and t.split(':')[0] in fields:
            k, v = t.split(':', 1)
            cur[k] = float(v)
        elif t.startswith('attribute:'):
            attr = t.split(':', 1)[1].strip()
        elif t.startswith('path:'):
            curves[(t.split(':', 1)[1].strip(), attr)] = keys
            cur = None
    return curves


def clip_settings(path):
    """(start, stop, loop) of the clip."""
    txt = open(path, encoding='utf-8').read()
    g = lambda k, d: float(re.search(r'\n\s*' + k + r':\s*([-\d.eE]+)', txt).group(1)) if re.search(r'\n\s*' + k + ':', txt) else d
    return g('m_StartTime', 0.0), g('m_StopTime', 0.0), g('m_LoopTime', 0.0) != 0


class Curve:
    def __init__(self, keys):
        self.k = sorted(keys, key=lambda k: k['time'])
        self.t = [k['time'] for k in self.k]

    def __call__(self, x):
        k = self.k
        if not k:
            return 0.0
        if x <= k[0]['time']:
            return k[0]['value']
        if x >= k[-1]['time']:
            return k[-1]['value']
        i = bisect.bisect_right(self.t, x) - 1
        a, b = k[i], k[i + 1]
        dt = b['time'] - a['time']
        if dt <= 0:
            return b['value']
        m0, m1 = a.get('outSlope', 0.0), b.get('inSlope', 0.0)
        if abs(m0) == float('inf') or abs(m1) == float('inf'):
            return a['value']  # constant (stepped) key
        s = (x - a['time']) / dt
        h00 = 2 * s ** 3 - 3 * s ** 2 + 1
        h10 = s ** 3 - 2 * s ** 2 + s
        h01 = -2 * s ** 3 + 3 * s ** 2
        h11 = s ** 3 - s ** 2
        return h00 * a['value'] + h10 * dt * m0 + h01 * b['value'] + h11 * dt * m1
