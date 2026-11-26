# Converts a Unity humanoid animation clip (.anim, e.g. a VRChat emote) into a Minecraft Bedrock
# animation for the player model (bones root, waist, head, leftArm, rightArm, leftLeg, rightLeg).
#
#   py tools/convert_emote.py "<clip>.anim" <animation id> <out.json> [--fps 20]
#
# How: the clip stores Unity's humanoid "muscles" (-1..1 per degree of freedom). They are turned
# into bone rotations with Unity's default muscle ranges, a forward-kinematics body is posed with
# them, and each Minecraft bone gets the rotation that points it the same way:
#   - the arms point from the shoulder to the wrist and the legs from the hip to the ankle
#     (Minecraft limbs have no elbow / knee, so a bent arm points at its hand)
#   - waist = spine + chest, head = neck + head, root = the body's position and rotation (RootT / RootQ)
# Character space: x = the character's right, y = up, z = forward (the same axes as Unity's).
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from unityanim import Curve, clip_settings, parse_float_curves  # noqa: E402

# ---- Minecraft's conventions (checked in the game with test poses)
# A bone rotation [x, y, z] (degrees) is Rz(z) * Ry(y) * Rx(x) in character space with:
#   x > 0: the head nods down / a limb swings back      (vanilla: arms forward = x -90)
#   z > 0: the right arm goes out to the side           (built-in wave emote: right arm z 160)
#   y > 0: turns toward the character's right
SIGN_Y = 1.0
# bone positions (pixels): x > 0 moves toward the character's left, z > 0 backward
POS_SIGN = (-1.0, 1.0, -1.0)
PX_PER_UNIT = 12.0
# a bent arm points between its elbow and its hand (1 = at the hand: a raised flexed arm would point straight up)
FOREARM_WEIGHT = 0.5  # Unity's humanoid root motion is normalized (hips ~1.0 high); the player's hips are 12 px high


# ---------------------------------------------------------------- 3x3 matrices
def mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def app(m, v):
    return [sum(m[i][k] * v[k] for k in range(3)) for i in range(3)]


def tr(m):
    return [[m[j][i] for j in range(3)] for i in range(3)]


def rx(d):
    c, s = math.cos(math.radians(d)), math.sin(math.radians(d))
    return [[1, 0, 0], [0, c, -s], [0, s, c]]


def ry(d):
    c, s = math.cos(math.radians(d)), math.sin(math.radians(d))
    return [[c, 0, s], [0, 1, 0], [-s, 0, c]]


def rz(d):
    c, s = math.cos(math.radians(d)), math.sin(math.radians(d))
    return [[c, -s, 0], [s, c, 0], [0, 0, 1]]


def chain(*ms):
    r = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    for m in ms:
        r = mul(r, m)
    return r


def quat(x, y, z, w):
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    x, y, z, w = x / n, y / n, z / n, w / n
    return [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]


def norm(v):
    n = math.sqrt(sum(c * c for c in v)) or 1.0
    return [c / n for c in v]


def align(a, b):
    """Shortest rotation taking unit vector a to unit vector b."""
    a, b = norm(a), norm(b)
    v = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
    c = sum(a[i] * b[i] for i in range(3))
    if c < -0.999999:  # opposite: 180 degrees around any perpendicular axis
        p = norm([0, -a[2], a[1]] if abs(a[0]) < 0.9 else [-a[2], 0, a[0]])
        return [[2 * p[i] * p[j] - (1 if i == j else 0) for j in range(3)] for i in range(3)]
    k = 1.0 / (1.0 + c)
    vx = [[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]]
    vx2 = mul(vx, vx)
    return [[(1 if i == j else 0) + vx[i][j] + vx2[i][j] * k for j in range(3)] for i in range(3)]


def euler_zyx(m):
    """[x, y, z] degrees with m = Rz(z) Ry(y) Rx(x)."""
    sy = max(-1.0, min(1.0, -m[2][0]))
    y = math.asin(sy)
    if abs(sy) < 0.99999:
        x = math.atan2(m[2][1], m[2][2])
        z = math.atan2(m[1][0], m[0][0])
    else:  # gimbal lock: put everything into x
        x = math.atan2(-m[1][2], m[1][1])
        z = 0.0
    return [math.degrees(x), math.degrees(y), math.degrees(z)]


# ---------------------------------------------------------------- Unity's muscles
def mus(m, lo, hi):
    """muscle value -> degrees with Unity's default range (min for -1, max for +1)."""
    return m * hi if m >= 0 else -m * lo


class Pose:
    def __init__(self, curves):
        self.c = {a: Curve(k) for (p, a), k in curves.items() if p == ''}

    def get(self, name, t, d=0.0):
        c = self.c.get(name)
        return c(t) if c else d


def spine_rot(fb, lr, tw, rng=40.0):
    # "Front-Back" -1 = bend forward (Rx > 0), "Left-Right" +1 = lean right, "Twist Left-Right" +1 = turn right
    return chain(ry(tw * rng), rz(-lr * rng), rx(-fb * rng))


def head_rot(nod, tilt, turn, rng=40.0):
    # "Nod Down-Up" +1 = look up, "Tilt Left-Right" +1 = tilt right, "Turn Left-Right" +1 = turn right
    return chain(ry(turn * rng), rz(-tilt * rng), rx(-nod * rng))


def arm(P, t, side):
    """Minecraft arm rotation relative to the chest. side: -1 left (-x), +1 right (+x)."""
    n = 'Left' if side < 0 else 'Right'
    s_du = mus(P.get(n + ' Shoulder Down-Up', t), -15, 30)
    s_fb = mus(P.get(n + ' Shoulder Front-Back', t), -15, 15)
    du = mus(P.get(n + ' Arm Down-Up', t), -60, 100)
    fb = mus(P.get(n + ' Arm Front-Back', t), -100, 100)
    tw = mus(P.get(n + ' Arm Twist In-Out', t), -90, 90)
    st = P.get(n + ' Forearm Stretch', t, 1.0)
    # Unity's arm muscles are centred 40 degrees below the T-pose (Down-Up 0.4 = horizontal)
    elev = du - 40.0 + s_du
    fwd = -(fb + s_fb)  # "Front-Back": -1 = forward
    upper = chain(ry(-side * fwd), rz(side * elev), rx(-tw))  # (from the T-pose: arm along side * x)
    bend = max(0.0, 80.0 - 80.0 * st)  # elbow: Stretch 1 = straight, 0 = 80 degrees
    fore = mul(upper, ry(-side * bend))  # the forearm bends to the arm's front (+z in the T-pose)
    tdir = [side, 0.0, 0.0]
    to_hand = [a + FOREARM_WEIGHT * b for a, b in zip(app(upper, tdir), app(fore, tdir))]
    rest = mul(upper, rz(side * 90.0))  # the Minecraft arm (hanging down) turned into the upper arm
    return mul(align(app(rest, [0, -1, 0]), to_hand), rest)


def leg(P, t, side):
    """Minecraft leg rotation relative to the hips. side: -1 left, +1 right."""
    n = 'Left' if side < 0 else 'Right'
    back = mus(P.get(n + ' Upper Leg Front-Back', t, 0.6), -90, 50) - 30.0  # 0.6 = straight down
    out = mus(P.get(n + ' Upper Leg In-Out', t), -60, 60)
    tw = mus(P.get(n + ' Upper Leg Twist In-Out', t), -60, 60)
    st = P.get(n + ' Lower Leg Stretch', t, 1.0)
    upper = chain(rx(back), rz(side * out), ry(side * tw))
    knee = max(0.0, 80.0 - 80.0 * st)
    shin = mul(upper, rx(knee))  # the shin bends backward
    down = [0.0, -1.0, 0.0]
    to_ankle = [a + b for a, b in zip(app(upper, down), app(shin, down))]
    return mul(align(app(upper, down), to_ankle), upper)


def mc_rot(m, prev=None):
    """Minecraft rotation of matrix m; of its two Euler solutions (and their 360 degree turns) the one
    nearest to the previous frame's, so that the bone does not flip around when it is interpolated."""
    x, y, z = euler_zyx(m)
    best = None
    for c in ([x, y, z], [x + 180.0, 180.0 - y, z + 180.0]):
        c = [c[0], SIGN_Y * c[1], c[2]]
        if prev is not None:
            c = unwrap(prev, c)
        else:
            c = [v - 360.0 * round(v / 360.0) for v in c]
        d = sum((a - b) ** 2 for a, b in zip(c, prev)) if prev is not None else sum(v * v for v in c)
        if best is None or d < best[0]:
            best = (d, c)
    return best[1]


def mc_pos(v):
    return [v[i] * POS_SIGN[i] for i in range(3)]


def sample(P, t):
    hips = quat(P.get('RootQ.x', t), P.get('RootQ.y', t), P.get('RootQ.z', t), P.get('RootQ.w', t, 1.0))
    hip_pos = [P.get('RootT.x', t) * PX_PER_UNIT, P.get('RootT.y', t, 1.0) * PX_PER_UNIT, P.get('RootT.z', t) * PX_PER_UNIT]
    # root: rotates around the feet (pivot 0,0,0) - move it so the rotation happens around the hips (12 px up)
    rest_hip = app(hips, [0, 12.0, 0])
    root_pos = [hip_pos[i] - rest_hip[i] for i in range(3)]
    waist = mul(spine_rot(P.get('Spine Front-Back', t), P.get('Spine Left-Right', t), P.get('Spine Twist Left-Right', t)),
                spine_rot(P.get('Chest Front-Back', t), P.get('Chest Left-Right', t), P.get('Chest Twist Left-Right', t)))
    head = mul(head_rot(P.get('Neck Nod Down-Up', t), P.get('Neck Tilt Left-Right', t), P.get('Neck Turn Left-Right', t)),
               head_rot(P.get('Head Nod Down-Up', t), P.get('Head Tilt Left-Right', t), P.get('Head Turn Left-Right', t)))
    return {
        'root': (hips, mc_pos(root_pos)),
        'waist': (waist, None),
        'head': (head, None),
        'leftArm': (arm(P, t, -1), None),
        'rightArm': (arm(P, t, 1), None),
        'leftLeg': (leg(P, t, -1), None),
        'rightLeg': (leg(P, t, 1), None),
    }


# ---------------------------------------------------------------- the player model in the pose
# the model's cubes in character space (x = right, y = up, z = forward): (min, size, pivot, colour of the thumbnail)
CUBES = {
    'head': ((-4, 24, -4), (8, 8, 8), (0, 24, 0), (205, 205, 205)),
    'body': ((-4, 12, -2), (8, 12, 4), (0, 24, 0), (232, 232, 232)),
    'rightArm': ((4, 12, -2), (4, 12, 4), (5, 22, 0), (190, 190, 190)),
    'leftArm': ((-8, 12, -2), (4, 12, 4), (-5, 22, 0), (190, 190, 190)),
    'rightLeg': ((-0.1, 0, -2), (4, 12, 4), (1.9, 12, 0), (110, 110, 112)),
    'leftLeg': ((-3.9, 0, -2), (4, 12, 4), (-1.9, 12, 0), (110, 110, 112)),
}


def affine(rot, pivot, pos=(0, 0, 0)):
    """x -> pos + pivot + rot (x - pivot)"""
    return (rot, [pos[i] + pivot[i] - sum(rot[i][k] * pivot[k] for k in range(3)) for i in range(3)])


def compose(a, b):
    ra, ta = a
    rb, tb = b
    return (mul(ra, rb), [ta[i] + sum(ra[i][k] * tb[k] for k in range(3)) for i in range(3)])


def apply(m, v):
    r, t = m
    return [t[i] + sum(r[i][k] * v[k] for k in range(3)) for i in range(3)]


def model_world(s):
    """The world transform of each cube's bone for a sample() result (character space, pixels)."""
    root = affine(s['root'][0], (0, 0, 0), mc_pos(s['root'][1]))  # (mc_pos is its own inverse)
    waist = compose(root, affine(s['waist'][0], (0, 12, 0)))
    return {
        'body': waist,
        'head': compose(waist, affine(s['head'][0], CUBES['head'][2])),
        'rightArm': compose(waist, affine(s['rightArm'][0], CUBES['rightArm'][2])),
        'leftArm': compose(waist, affine(s['leftArm'][0], CUBES['leftArm'][2])),
        'rightLeg': compose(root, affine(s['rightLeg'][0], CUBES['rightLeg'][2])),
        'leftLeg': compose(root, affine(s['leftLeg'][0], CUBES['leftLeg'][2])),
    }


def lowest_y(s):
    """The lowest point of the posed model (pixels; 0 = the ground under the player)."""
    world = model_world(s)
    low = None
    for bone, (mn, sz, _, _) in CUBES.items():
        for c in range(8):
            y = apply(world[bone], [mn[i] + (sz[i] if c >> i & 1 else 0) for i in range(3)])[1]
            low = y if low is None else min(low, y)
    return low


def unwrap(prev, cur):
    return [c + 360.0 * round((p - c) / 360.0) for p, c in zip(prev, cur)]


def keep(keys, eps):
    """Drops keys that the straight line between their neighbours reproduces within eps."""
    if len(keys) <= 2:
        return keys
    out = [keys[0]]
    for i in range(1, len(keys) - 1):
        (t0, a), (t1, b), (t2, c) = out[-1], keys[i], keys[i + 1]
        f = (t1 - t0) / (t2 - t0)
        if any(abs(a[k] + (c[k] - a[k]) * f - b[k]) > eps for k in range(3)):
            out.append(keys[i])
    out.append(keys[-1])
    return out


def convert(anim_path, anim_id, fps=20.0):
    curves = parse_float_curves(anim_path)
    start, stop, loop = clip_settings(anim_path)
    P = Pose(curves)
    length = stop - start
    n = int(math.floor(length * fps + 1e-6))
    times = [i / fps for i in range(n + 1)]
    if times[-1] < length - 1e-4:
        times.append(length)
    tracks = {}
    for t in times:
        smp = sample(P, start + t)
        # The Minecraft model's torso and head are long for its legs (20 px against 12; a person's are about
        # as long as the legs): upside down or lying, its head would go into the ground. The whole body is
        # raised so that its lowest point stays on the ground (the pose itself is kept).
        low = lowest_y(smp)
        if low < 0:
            rot, pos = smp['root']
            smp['root'] = (rot, [pos[0], pos[1] - low * POS_SIGN[1], pos[2]])
        for bone, (rot, pos) in smp.items():
            tr_ = tracks.setdefault(bone, {'rotation': [], 'position': []})
            rot = mc_rot(rot, tr_['rotation'][-1][1] if tr_['rotation'] else None)
            tr_['rotation'].append((t, rot))
            if pos is not None:
                tr_['position'].append((t, pos))
    bones = {}
    for bone, ch in tracks.items():
        out = {}
        for kind, eps in (('rotation', 0.25), ('position', 0.02)):
            ks = keep(ch[kind], eps)
            if ks:
                out[kind] = {f'{t:.4g}': [round(v, 2) for v in vals] for t, vals in ks}
        bones[bone] = out
    return {'loop': bool(loop), 'animation_length': round(length, 4), 'bones': bones}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('anim')
    ap.add_argument('id')
    ap.add_argument('out')
    ap.add_argument('--fps', type=float, default=20.0)
    a = ap.parse_args()
    anim = convert(a.anim, a.id, a.fps)
    doc = {'format_version': '1.8.0', 'animations': {a.id: anim}}
    with open(a.out, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(doc, f, separators=(',', ':'))
    print(f'{a.out}: {os.path.getsize(a.out)} bytes, {anim["animation_length"]} s')


if __name__ == '__main__':
    main()
