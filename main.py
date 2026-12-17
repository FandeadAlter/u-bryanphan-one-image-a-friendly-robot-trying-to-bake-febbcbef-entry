#!/usr/bin/env python3
"""The Champion Loaf.

A tiny flour-dusted kitchen robot lifts its hilariously lopsided sourdough
overhead like a championship trophy, flour falling as confetti.

Procedural, deterministic, Python standard library only. Renders at 2x and
box-downsamples to a 1024x1024 PNG written to /output/entry.png (or a path
given as argv[1]; falls back to ./entry.png when /output is unavailable).
"""
import math
import os
import struct
import sys
import zlib

SS = 2                 # supersampling factor
SIZE = 1024
W = SIZE * SS

INK = (74, 44, 26)         # warm dark-brown outline
CREAM = (255, 243, 220)
TEAL = (38, 166, 154)
TEAL_DARK = (24, 116, 110)
CORAL = (244, 96, 76)
GOLD = (245, 176, 65)
PINK = (250, 150, 150)


class Canvas:
    def __init__(self):
        self.px = bytearray(W * W * 3)

    def blend(self, x, y, color, alpha=1.0):
        if 0 <= x < W and 0 <= y < W:
            i = (y * W + x) * 3
            if alpha >= 1.0:
                self.px[i], self.px[i + 1], self.px[i + 2] = color
            else:
                a = alpha
                self.px[i] = int(self.px[i] * (1 - a) + color[0] * a)
                self.px[i + 1] = int(self.px[i + 1] * (1 - a) + color[1] * a)
                self.px[i + 2] = int(self.px[i + 2] * (1 - a) + color[2] * a)

    def fill_rect(self, x0, y0, x1, y1, color, alpha=1.0):
        for y in range(int(y0 * SS), int(y1 * SS)):
            for x in range(int(x0 * SS), int(x1 * SS)):
                self.blend(x, y, color, alpha)

    def vgradient(self, top, bottom, y0=0, y1=SIZE):
        for yy in range(int(y0 * SS), int(y1 * SS)):
            t = (yy / SS - y0) / max(1.0, (y1 - y0))
            c = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
            row = bytes(c) * W
            start = yy * W * 3
            self.px[start:start + W * 3] = row

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0, rot=0.0):
        ca, sa = math.cos(rot), math.sin(rot)
        ext = max(rx, ry)
        for yy in range(int((cy - ext) * SS), int((cy + ext) * SS) + 1):
            for xx in range(int((cx - ext) * SS), int((cx + ext) * SS) + 1):
                dx, dy = xx / SS - cx, yy / SS - cy
                u = (dx * ca + dy * sa) / rx
                v = (-dx * sa + dy * ca) / ry
                if u * u + v * v <= 1.0:
                    self.blend(xx, yy, color, alpha)

    def capsule(self, x1, y1, x2, y2, r, color, alpha=1.0):
        vx, vy = x2 - x1, y2 - y1
        length2 = vx * vx + vy * vy or 1.0
        for yy in range(int((min(y1, y2) - r) * SS), int((max(y1, y2) + r) * SS) + 1):
            for xx in range(int((min(x1, x2) - r) * SS), int((max(x1, x2) + r) * SS) + 1):
                px, py = xx / SS, yy / SS
                t = max(0.0, min(1.0, ((px - x1) * vx + (py - y1) * vy) / length2))
                dx, dy = px - (x1 + t * vx), py - (y1 + t * vy)
                if dx * dx + dy * dy <= r * r:
                    self.blend(xx, yy, color, alpha)

    def polyline(self, points, r, color, alpha=1.0, closed=False):
        pts = list(points) + ([points[0]] if closed else [])
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            self.capsule(x1, y1, x2, y2, r, color, alpha)

    def polygon(self, points, color, alpha=1.0):
        """Scanline polygon fill (points in 1024-space)."""
        ys = [p[1] for p in points]
        for yy in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
            py = yy / SS
            nodes = []
            n = len(points)
            for i in range(n):
                x1, y1 = points[i]
                x2, y2 = points[(i + 1) % n]
                if (y1 <= py < y2) or (y2 <= py < y1):
                    nodes.append(x1 + (py - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for a, b in zip(nodes[0::2], nodes[1::2]):
                for xx in range(int(a * SS), int(b * SS) + 1):
                    self.blend(xx, yy, color, alpha)

    def rounded_rect(self, x0, y0, x1, y1, r, color, alpha=1.0):
        self.fill_rect(x0 + r, y0, x1 - r, y1, color, alpha)
        self.fill_rect(x0, y0 + r, x1, y1 - r, color, alpha)
        for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                       (x0 + r, y1 - r), (x1 - r, y1 - r)):
            self.ellipse(cx, cy, r, r, color, alpha)


def smooth_closed(points, samples=10):
    """Catmull-Rom spline through closed control points."""
    out = []
    n = len(points)
    for i in range(n):
        p0, p1 = points[i - 1], points[i]
        p2, p3 = points[(i + 1) % n], points[(i + 2) % n]
        for s in range(samples):
            t = s / samples
            t2, t3 = t * t, t * t * t
            out.append(tuple(
                0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t
                       + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
                       + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)
                for k in (0, 1)))
    return out


def star(cv, cx, cy, r, color):
    pts = []
    for i in range(8):
        ang = math.pi / 4 * i - math.pi / 2
        rad = r if i % 2 == 0 else r * 0.32
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    cv.polygon(pts, color)


def draw_background(cv):
    cv.vgradient((255, 214, 150), (255, 240, 214))
    # Trophy spotlight: pale sun disc + rays behind the loaf.
    cx, cy = 512, 330
    for i in range(12):
        a0 = i * math.pi / 6 + 0.13
        a1 = a0 + 0.16
        cv.polygon([(cx, cy),
                    (cx + 760 * math.cos(a0), cy + 760 * math.sin(a0)),
                    (cx + 760 * math.cos(a1), cy + 760 * math.sin(a1))],
                   (255, 226, 170), alpha=0.55)
    cv.ellipse(cx, cy, 400, 400, (255, 232, 186), alpha=0.75)
    # Kitchen tile floor.
    cv.fill_rect(0, 862, SIZE, SIZE, (222, 128, 92))
    rows = [(862, 902, 128), (902, 952, 170), (952, 1024, 230)]
    for ri, (y0, y1, tile) in enumerate(rows):
        offset = tile // 2 if ri % 2 else 0
        x = -offset
        col = ri % 2
        while x < SIZE:
            if col % 2 == 0:
                cv.fill_rect(x, y0, x + tile, y1, (246, 205, 168))
            x += tile
            col += 1
        cv.fill_rect(0, y0, SIZE, y0 + 5, (190, 96, 66))
    cv.fill_rect(0, 857, SIZE, 864, INK)
    # Ground shadow.
    cv.ellipse(512, 902, 265, 42, (160, 78, 52), alpha=0.45)


def draw_loaf(cv):
    # Hilariously lopsided: tall proud dome on the left, the right side
    # sliding down into a droopy melt-lobe.
    control = [
        (238, 382), (224, 296), (276, 196), (388, 122), (512, 104),
        (636, 142), (748, 218), (824, 318), (836, 404), (786, 452),
        (700, 420), (560, 404), (420, 396), (312, 394),
    ]
    outline = smooth_closed(control, samples=12)
    cv.polygon([(x, y + 14) for x, y in outline], (146, 82, 38))  # crust shade
    cv.polygon(outline, (214, 138, 62))
    # Golden top light, clipped by eye to the dome.
    cv.ellipse(462, 204, 178, 62, (238, 172, 88), alpha=0.8, rot=-0.06)
    cv.ellipse(424, 180, 108, 38, (250, 199, 120), alpha=0.85, rot=-0.08)
    # Droop shading on the sagging right lobe.
    cv.ellipse(758, 348, 70, 82, (196, 112, 48), alpha=0.75, rot=0.35)
    # Sourdough scoring slashes (cream, opening like little smiles).
    for (x, y, ln, ang) in [(336, 246, 96, -0.55), (458, 198, 108, -0.45),
                            (578, 202, 96, -0.3), (684, 252, 76, -0.05)]:
        dx, dy = math.cos(ang) * ln / 2, math.sin(ang) * ln / 2
        pts = [(x - dx + 2 * dx * t / 6,
                y - dy + 2 * dy * t / 6 - 15 * math.sin(math.pi * t / 6))
               for t in range(7)]
        cv.polyline(pts, 11, (146, 82, 38))
        cv.polyline([(px, py - 3) for px, py in pts], 7, (255, 232, 190))
    # Flour dusting on the crust.
    for (x, y, rx, ry, a) in [(312, 306, 46, 20, 0.35), (520, 302, 58, 23, 0.3),
                              (648, 336, 42, 18, 0.32), (432, 352, 50, 19, 0.28)]:
        cv.ellipse(x, y, rx, ry, (255, 248, 232), alpha=a, rot=-0.15)
    cv.polyline(outline, 7, INK, closed=True)


def draw_robot(cv):
    # Wobbling legs + big shoes (the loaf outweighs the robot).
    for hip, knee, foot in [((468, 788), (428, 838), (414, 884)),
                            ((562, 788), (612, 834), (632, 880))]:
        cv.polyline([hip, knee, foot], 27, INK)
        cv.polyline([hip, knee, foot], 19, TEAL_DARK)
    for (x, y, rot) in [(402, 892, -0.1), (646, 888, 0.12)]:
        cv.ellipse(x, y, 58, 27, INK, rot=rot)
        cv.ellipse(x, y - 5, 52, 22, CORAL, rot=rot)
        cv.ellipse(x - 18, y - 14, 20, 8, (255, 160, 140), alpha=0.9, rot=rot)

    # Arms stretched overhead, gripping the loaf from below.
    for shoulder, elbow, hand in [((424, 648), (338, 532), (322, 404)),
                                  ((606, 648), (716, 548), (738, 438))]:
        cv.polyline([shoulder, elbow, hand], 31, INK)
        cv.polyline([shoulder, elbow, hand], 22, TEAL)
        cv.ellipse(elbow[0], elbow[1], 24, 24, TEAL_DARK)

    # Torso.
    cv.rounded_rect(398, 612, 632, 806, 78, INK)
    cv.rounded_rect(406, 620, 624, 798, 72, TEAL)
    cv.ellipse(458, 672, 42, 78, (110, 205, 190), alpha=0.55, rot=0.25)
    # Apron with straps, pocket and a floury handprint.
    cv.polygon([(452, 640), (578, 640), (606, 792), (424, 792)], INK)
    cv.polygon([(460, 648), (570, 648), (596, 784), (434, 784)], CREAM)
    cv.capsule(478, 648, 470, 618, 9, CREAM)
    cv.capsule(552, 648, 560, 618, 9, CREAM)
    cv.rounded_rect(478, 716, 552, 770, 12, (240, 220, 190))
    cv.ellipse(515, 742, 17, 15, (255, 255, 255), alpha=0.95)
    for dx in (-18, -6, 6, 18):
        cv.ellipse(515 + dx, 720, 6, 11, (255, 255, 255), alpha=0.95)
    # Chest light: a proud little heart-lamp.
    cv.ellipse(515, 682, 19, 19, INK)
    cv.ellipse(515, 682, 15, 15, GOLD)
    cv.capsule(515, 682, 524, 672, 4, INK)
    cv.ellipse(515, 682, 4, 4, CORAL)

    # Ears / side dials.
    for x in (382, 648):
        cv.ellipse(x, 566, 30, 38, INK)
        cv.ellipse(x, 566, 22, 30, GOLD)
        cv.ellipse(x, 566, 9, 12, CORAL)

    # Head: big, earnest, eyes up at the loaf.
    cv.rounded_rect(378, 458, 652, 648, 92, INK)
    cv.rounded_rect(387, 467, 643, 639, 85, (255, 238, 214))
    cv.ellipse(452, 512, 58, 34, (255, 252, 244), alpha=0.9, rot=-0.3)
    # Face screen tint.
    cv.rounded_rect(414, 500, 616, 618, 62, (255, 224, 196))
    for ex in (472, 558):
        cv.ellipse(ex, 552, 34, 42, (255, 255, 255))
        cv.ellipse(ex, 538, 19, 24, (46, 34, 40))          # pupils looking up
        cv.ellipse(ex - 6, 528, 7, 9, (255, 255, 255))
        cv.ellipse(ex + 8, 548, 4, 5, (255, 255, 255), alpha=0.9)
    # Raised proud brows.
    cv.polyline([(440, 498), (472, 487), (504, 496)], 6, INK)
    cv.polyline([(526, 496), (558, 487), (590, 498)], 6, INK)
    # Open delighted mouth with tongue.
    cv.ellipse(515, 600, 33, 28, (110, 44, 44))
    cv.ellipse(515, 616, 21, 12, (244, 120, 130))
    cv.fill_rect(480, 572, 550, 600, (255, 224, 196))      # flatten mouth top
    arc = [(515 + 33 * math.cos(math.pi * t / 12),
            600 + 28 * math.sin(math.pi * t / 12)) for t in range(13)]
    cv.polyline(arc, 6, INK)
    cv.capsule(482, 600, 548, 600, 5, INK)
    # Rosy cheeks + flour smudges.
    cv.ellipse(436, 594, 26, 16, PINK, alpha=0.85)
    cv.ellipse(594, 594, 26, 16, PINK, alpha=0.85)
    cv.ellipse(604, 512, 30, 17, (255, 255, 255), alpha=0.9, rot=0.4)
    cv.ellipse(430, 640, 34, 13, (255, 255, 255), alpha=0.8, rot=-0.2)

    for (x, y) in [(408, 492), (622, 492), (408, 622), (622, 622)]:
        cv.ellipse(x, y, 6, 6, (196, 150, 110))
    cv.fill_rect(488, 640, 542, 660, TEAL_DARK)   # neck post
    # Chef hat slipping sideways from the effort.
    cv.ellipse(452, 452, 74, 48, INK, rot=-0.22)
    cv.ellipse(452, 446, 68, 43, (255, 252, 246), rot=-0.22)
    cv.ellipse(408, 428, 42, 36, (255, 252, 246))
    cv.ellipse(486, 420, 46, 38, (255, 252, 246))
    cv.capsule(398, 478, 512, 452, 17, INK)
    cv.capsule(398, 478, 512, 452, 12, (255, 252, 246))
    cv.ellipse(452, 440, 26, 14, (255, 255, 255), alpha=0.95, rot=-0.3)

    # One sweat drop flying off from the effort.
    cv.polygon([(676, 470), (652, 516), (700, 516)], INK)
    cv.ellipse(676, 518, 25, 24, INK)
    cv.polygon([(676, 480), (659, 514), (693, 514)], (120, 200, 235))
    cv.ellipse(676, 517, 19, 18, (120, 200, 235))
    cv.ellipse(668, 510, 6, 9, (255, 255, 255), alpha=0.9, rot=0.3)
    # Hands gripping the loaf underside (drawn last, over the crust).
    for (x, y) in [(322, 394), (738, 434)]:
        cv.ellipse(x, y, 34, 30, INK)
        cv.ellipse(x, y - 3, 28, 24, (255, 238, 214))
        for dx in (-16, 0, 16):
            cv.capsule(x + dx, y - 18, x + dx, y - 34, 8, INK)
            cv.capsule(x + dx, y - 18, x + dx, y - 34, 5, (255, 238, 214))
        cv.ellipse(x - 8, y - 10, 14, 9, (255, 255, 255), alpha=0.9)


def draw_celebration(cv):
    # Flour confetti + sparkles, deterministic scatter.
    seed = 20261217
    def rnd():
        nonlocal seed
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        return seed / 2 ** 31
    for _ in range(90):
        x, y = 40 + rnd() * 944, 40 + rnd() * 760
        if 360 < x < 670 and 440 < y < 660:
            continue  # keep the face clear
        r = 3 + rnd() * 6
        col = (255, 255, 255) if rnd() < 0.7 else GOLD
        cv.ellipse(x, y, r, r * 0.75, col, alpha=0.9)
    for (x, y, r) in [(150, 170, 30), (884, 150, 34), (118, 430, 24),
                      (908, 452, 26), (196, 640, 20), (838, 648, 22),
                      (512, 66, 26)]:
        star(cv, x, y, r, GOLD)
        star(cv, x, y, r * 0.45, (255, 240, 200))
    # Flour puffs at the feet + wobble marks.
    for (x, y, rx, ry) in [(306, 896, 44, 16), (724, 894, 46, 17),
                           (512, 912, 56, 15)]:
        cv.ellipse(x, y, rx, ry, (255, 250, 238), alpha=0.55)
    # Tremble ticks beside the straining legs.
    for (x, y) in [(352, 792), (336, 824), (678, 792), (694, 824)]:
        cv.capsule(x, y - 16, x, y + 16, 6, (190, 96, 66), alpha=0.7)


def render():
    cv = Canvas()
    draw_background(cv)
    draw_loaf(cv)
    draw_robot(cv)
    draw_celebration(cv)
    # Box-downsample 2x2 -> 1024x1024.
    out = bytearray(SIZE * SIZE * 3)
    for y in range(SIZE):
        for x in range(SIZE):
            o = (y * SIZE + x) * 3
            for k in range(3):
                s = 0
                for dy in (0, 1):
                    base = ((2 * y + dy) * W + 2 * x) * 3 + k
                    s += cv.px[base] + cv.px[base + 3]
                out[o + k] = s // 4
    return bytes(out)


def write_png(path, rgb):
    raw = b"".join(b"\x00" + rgb[y * SIZE * 3:(y + 1) * SIZE * 3]
                   for y in range(SIZE))
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    rgb = render()
    if len(sys.argv) > 1:
        target = sys.argv[1]
    elif os.path.isdir("/output") or os.access("/", os.W_OK):
        target = "/output/entry.png"
    else:
        target = "entry.png"
    try:
        os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
        size = write_png(target, rgb)
    except OSError:
        target = "entry.png"
        size = write_png(target, rgb)
    print(f"wrote {target}: {SIZE}x{SIZE} PNG, {size} bytes")


if __name__ == "__main__":
    main()
