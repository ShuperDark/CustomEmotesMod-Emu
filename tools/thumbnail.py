# Draws an emote's thumbnail like the game's (a grey Minecraft figure in the emote's pose, seen
# from the front-left, on a transparent 256x256 picture) from the converted pose at time t.
import math
import os
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import convert_emote as ce  # noqa: E402

CUBES = ce.CUBES
FACES = [  # corner indices (bit 0 x, bit 1 y, bit 2 z) and the face's normal
    ((0, 2, 6, 4), (-1, 0, 0)), ((1, 5, 7, 3), (1, 0, 0)),
    ((0, 4, 5, 1), (0, -1, 0)), ((2, 3, 7, 6), (0, 1, 0)),
    ((0, 1, 3, 2), (0, 0, -1)), ((4, 6, 7, 5), (0, 0, 1)),
]


def render(anim_path, t, out, size=256, yaw=-28.0, pitch=8.0):
    P = ce.Pose(ce.parse_float_curves(anim_path))
    s = ce.sample(P, t)
    world = ce.model_world(s)
    view = ce.mul(ce.rx(pitch), ce.ry(yaw))
    light = ce.norm([-0.4, 0.8, 0.6])
    polys = []
    for bone, (mn, sz, _, col) in CUBES.items():
        m = world[bone]
        corners = []
        for c in range(8):
            v = [mn[i] + (sz[i] if c >> i & 1 else 0) for i in range(3)]
            corners.append(ce.app(view, ce.apply(m, v)))
        for idx, n in FACES:
            nw = ce.app(view, ce.app(m[0], n))
            if nw[2] <= 0.02:  # facing away from the camera (which looks at the character's front, -z)
                continue
            pts = [corners[i] for i in idx]
            depth = sum(p[2] for p in pts) / 4
            shade = 0.55 + 0.45 * max(0.0, sum(nw[i] * light[i] for i in range(3)))
            polys.append((depth, [(-p[0], -p[1]) for p in pts], tuple(min(255, int(c * shade)) for c in col)))
    xs = [x for _, ps, _ in polys for x, _ in ps]
    ys = [y for _, ps, _ in polys for _, y in ps]
    ss = 4
    margin = 0.08 * size
    scale = (size - 2 * margin) / max(max(xs) - min(xs), max(ys) - min(ys))
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    img = Image.new('RGBA', (size * ss, size * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for _, ps, col in sorted(polys, key=lambda p: p[0]):
        q = [((x - cx) * scale * ss + size * ss / 2, (y - cy) * scale * ss + size * ss / 2) for x, y in ps]
        d.polygon(q, fill=col + (255,), outline=tuple(int(c * 0.55) for c in col) + (255,), width=ss)
    img.resize((size, size), Image.LANCZOS).save(out, format='PNG')


if __name__ == '__main__':
    render(sys.argv[1], float(sys.argv[2]), sys.argv[3])
