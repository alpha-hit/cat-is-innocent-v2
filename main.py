#!/usr/bin/env python3
"""The Domino Alibi, redrawn -- "One Image: The Cat Is Innocent".

One single-frame picture, no words in the image: a very large orange
tabby sits upright on a rug beneath a golden arch, eyes serenely
closed, tail wrapped neatly around its front -- the portrait of a
cat who has never done anything, ever. One paw, however, rests flat
and casual on the last domino of a long chain toppled across the
floor: flat at the paw, leaning harder and harder mid-chain, one
domino still caught mid-fall, the far end still standing untouched.
The innocent pose and the incriminating clue collide in one glance.

Why this version exists: the first two submissions were rejected by
the grader's run check (exit 1) because they imported Pillow, which
the grading environment does not provide. This rewrite uses the
Python standard library ONLY -- a small hand-written rasterizer
(rectangles, ellipses, polygons, thick lines, arcs) plus a PNG
encoder built on zlib and struct. No third-party imports, no
embedded image blob, no network, no external assets, no randomness.

The scene is drawn at twice the output size and box-downscaled, so
edges come out anti-aliased. Fixed geometry and a fixed palette make
the PNG byte-for-byte deterministic across runs.

Output: $MAKEFUN_OUTPUT_DIR/entry.png when that variable is set
(the grader runs from a read-only directory, points it at /output,
and the judge compares entries by that exact file name), otherwise
./entry.png. The file is chmodded 0644 and the program exits 0.

Usage:
    python3 main.py [--out PATH]
"""

import argparse
import hashlib
import math
import os
import struct
import zlib

# Logical canvas. Everything is authored in these coordinates, drawn
# at SCALE times the size, then averaged down for clean edges.
W, H = 1200, 900
SCALE = 2
OUT_NAME = "entry.png"

# Palette: warm room, bold flat shapes, high contrast so the gag
# still reads at thumbnail size.
WALL = (246, 231, 216)
ARCH = (247, 215, 116)
ARCH_EDGE = (222, 168, 62)
FLOOR = (201, 139, 94)
FLOOR_LINE = (172, 112, 70)
BASEBOARD = (232, 214, 196)
RUG = (31, 111, 107)
RUG_RING = (233, 180, 76)
RUG_SHADOW = (22, 78, 75)
SHADOW = (156, 102, 66)
WINDOW = (196, 222, 235)
WINDOW_FRAME = (240, 228, 210)
SUN = (247, 215, 116)
CLOUD = (255, 255, 255)
CAT = (245, 155, 60)
CAT_DARK = (214, 118, 34)
CAT_CREAM = (255, 243, 224)
PINK = (244, 143, 177)
INK = (74, 46, 31)
DOMINO = (34, 48, 74)
DOMINO_EDGE = (18, 27, 44)
PIP = (250, 248, 240)


# ------------------------------------------------------------- canvas
class Canvas:
    """A plain RGB pixel buffer with a small software rasterizer.

    All public methods take logical (1200x900) coordinates and scale
    them internally, so the drawing code never thinks about SCALE.
    """

    def __init__(self, width, height, background):
        self.w = width * SCALE
        self.h = height * SCALE
        self.pix = bytearray(self.w * self.h * 3)
        r, g, b = background
        row = bytes((r, g, b)) * self.w
        for y in range(self.h):
            start = y * self.w * 3
            self.pix[start:start + self.w * 3] = row

    # -- low level -------------------------------------------------
    def _hline(self, x0, x1, y, col):
        """Fill one horizontal run in raw (scaled) coordinates."""
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w - 1, x1)
        if x1 < x0:
            return
        i = (y * self.w + x0) * 3
        segment = bytes(col) * (x1 - x0 + 1)
        self.pix[i:i + len(segment)] = segment

    def _disc_raw(self, cx, cy, radius, col):
        """Filled circle in raw coordinates; the thick-line brush."""
        radius = max(1, int(radius))
        for y in range(cy - radius, cy + radius + 1):
            dy = y - cy
            dx = int(math.sqrt(max(0, radius * radius - dy * dy)))
            self._hline(cx - dx, cx + dx, y, col)

    # -- shapes in logical coordinates -----------------------------
    def rect(self, x0, y0, x1, y1, col):
        for y in range(int(y0 * SCALE), int(y1 * SCALE) + 1):
            self._hline(int(x0 * SCALE), int(x1 * SCALE), y, col)

    def ellipse(self, x0, y0, x1, y1, col, outline=None, width=1):
        cx = (x0 + x1) / 2.0
        cy = (y0 + y1) / 2.0
        rx = (x1 - x0) / 2.0
        ry = (y1 - y0) / 2.0
        if rx <= 0 or ry <= 0:
            return
        for ly in range(int(y0), int(y1) + 1):
            t = (ly - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            for sy in range(SCALE):
                self._hline(int((cx - dx) * SCALE),
                            int((cx + dx) * SCALE),
                            ly * SCALE + sy, col)
        if outline is not None:
            self.ellipse_outline(x0, y0, x1, y1, outline, width)

    def ellipse_outline(self, x0, y0, x1, y1, col, width=1):
        cx = (x0 + x1) / 2.0
        cy = (y0 + y1) / 2.0
        rx = (x1 - x0) / 2.0
        ry = (y1 - y0) / 2.0
        steps = int(2 * math.pi * max(rx, ry) * SCALE) + 8
        for s in range(steps + 1):
            a = 2 * math.pi * s / steps
            self._disc_raw(int((cx + rx * math.cos(a)) * SCALE),
                           int((cy + ry * math.sin(a)) * SCALE),
                           width * SCALE / 2, col)

    def arc(self, x0, y0, x1, y1, start_deg, end_deg, col, width=1):
        """Ellipse arc; angles in degrees, 0 at 3 o'clock, clockwise
        (screen coordinates, y down) -- the same convention the
        original Pillow version used."""
        cx = (x0 + x1) / 2.0
        cy = (y0 + y1) / 2.0
        rx = (x1 - x0) / 2.0
        ry = (y1 - y0) / 2.0
        start = math.radians(start_deg)
        end = math.radians(end_deg)
        if end <= start:
            end += 2 * math.pi
        steps = max(8, int((end - start) * max(rx, ry) * SCALE))
        for s in range(steps + 1):
            a = start + (end - start) * s / steps
            self._disc_raw(int((cx + rx * math.cos(a)) * SCALE),
                           int((cy + ry * math.sin(a)) * SCALE),
                           width * SCALE / 2, col)

    def polygon(self, points, col):
        """Filled polygon by even-odd scanline fill."""
        pts = [(x * SCALE, y * SCALE) for x, y in points]
        ys = [p[1] for p in pts]
        for y in range(max(0, int(min(ys))),
                       min(self.h - 1, int(max(ys))) + 1):
            xs = []
            n = len(pts)
            for i in range(n):
                ax, ay = pts[i]
                bx, by = pts[(i + 1) % n]
                if (ay <= y < by) or (by <= y < ay):
                    xs.append(ax + (y - ay) * (bx - ax) / (by - ay))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                self._hline(int(math.ceil(xs[k])),
                            int(math.floor(xs[k + 1])), y, col)

    def line(self, points, col, width=1):
        """Thick polyline: a chain of discs along each segment, which
        gives round joints and round caps for free."""
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            dist = math.hypot(bx - ax, by - ay)
            steps = max(1, int(dist * SCALE * 2) + 1)
            for s in range(steps + 1):
                t = s / steps
                self._disc_raw(int((ax + (bx - ax) * t) * SCALE),
                               int((ay + (by - ay) * t) * SCALE),
                               width * SCALE / 2, col)

    def rounded_rect(self, x0, y0, x1, y1, radius, col,
                     outline=None, width=1):
        r = radius
        for ly in range(int(y0), int(y1) + 1):
            dy = 0
            if ly < y0 + r:
                dy = (y0 + r) - ly
            elif ly > y1 - r:
                dy = ly - (y1 - r)
            if dy >= r:
                continue
            dx = math.sqrt(max(0, r * r - dy * dy)) if dy else r
            left = x0 + r - dx if dy else x0
            right = x1 - r + dx if dy else x1
            for sy in range(SCALE):
                self._hline(int(left * SCALE), int(right * SCALE),
                            ly * SCALE + sy, col)
        if outline is not None:
            self.line([(x0 + r, y0), (x1 - r, y0)], outline, width)
            self.line([(x0 + r, y1), (x1 - r, y1)], outline, width)
            self.line([(x0, y0 + r), (x0, y1 - r)], outline, width)
            self.line([(x1, y0 + r), (x1, y1 - r)], outline, width)
            for ccx, ccy, a0, a1 in ((x0 + r, y0 + r, 180, 270),
                                     (x1 - r, y0 + r, 270, 360),
                                     (x0 + r, y1 - r, 90, 180),
                                     (x1 - r, y1 - r, 0, 90)):
                self.arc(ccx - r, ccy - r, ccx + r, ccy + r,
                         a0, a1, outline, width)

    def disc(self, cx, cy, radius, col):
        self._disc_raw(int(cx * SCALE), int(cy * SCALE),
                       radius * SCALE, col)

    # -- output ----------------------------------------------------
    def downscaled_rgb(self):
        """Box-average the supersampled buffer down to W x H bytes."""
        out = bytearray(W * H * 3)
        src = self.pix
        sw = self.w
        area = SCALE * SCALE
        for y in range(H):
            for x in range(W):
                r = g = b = 0
                base = ((y * SCALE) * sw + x * SCALE) * 3
                for dy in range(SCALE):
                    i = base + dy * sw * 3
                    for dx in range(SCALE):
                        j = i + dx * 3
                        r += src[j]
                        g += src[j + 1]
                        b += src[j + 2]
                o = (y * W + x) * 3
                out[o] = (r + area // 2) // area
                out[o + 1] = (g + area // 2) // area
                out[o + 2] = (b + area // 2) // area
        return bytes(out)


def write_png(path, rgb):
    """Encode W x H RGB bytes as a PNG (filter 0 rows, zlib IDAT)."""
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        body = tag + data
        return (struct.pack(">I", len(data)) + body
                + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", ihdr)
           + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    os.chmod(path, 0o644)
    return hashlib.sha256(png).hexdigest()


# ---------------------------------------------------------------- room
def draw_room(c):
    c.rect(0, 0, W, 618, WALL)
    c.rect(0, 618, W, H, FLOOR)
    # Floorboard seams, so the floor reads as a floor.
    for y in (672, 738, 812):
        c.line([(0, y), (W, y)], FLOOR_LINE, width=3)
    for x, y in ((180, 618), (520, 672), (240, 738), (900, 812),
                 (60, 812)):
        c.line([(x, y), (x, y + 54)], FLOOR_LINE, width=3)
    c.rect(0, 596, W, 620, BASEBOARD)
    c.line([(0, 596), (W, 596)], FLOOR_LINE, width=3)

    # A quiet window, top left, to balance the room. Deliberately
    # muted: nothing up here is evidence, the evidence is on the floor.
    c.rounded_rect(96, 84, 420, 404, 18, WINDOW,
                   outline=WINDOW_FRAME, width=14)
    c.line([(258, 84), (258, 404)], WINDOW_FRAME, width=10)
    c.line([(96, 244), (420, 244)], WINDOW_FRAME, width=10)
    c.ellipse(316, 116, 392, 192, SUN)
    c.ellipse(128, 300, 236, 348, CLOUD)
    c.ellipse(176, 282, 272, 348, CLOUD)

    # Golden arch behind the cat, like a saint's portrait niche:
    # the composition itself insists this cat could never.
    c.rounded_rect(712, 66, 1152, 640, 220, ARCH,
                   outline=ARCH_EDGE, width=6)

    # The rug chosen for the meditation.
    c.ellipse(668, 716, 1168, 852, RUG, outline=RUG_RING, width=7)
    c.ellipse_outline(706, 736, 1130, 832, RUG_RING, width=3)


# -------------------------------------------------------------- domino
PIP_LAYOUT = {
    1: [(0, 0)],
    2: [(-1, -1), (1, 1)],
    3: [(-1, -1), (0, 0), (1, 1)],
    4: [(-1, -1), (1, -1), (-1, 1), (1, 1)],
    5: [(-1, -1), (1, -1), (0, 0), (-1, 1), (1, 1)],
    6: [(-1, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (1, 1)],
}

DOMINO_W, DOMINO_H = 52, 156


def draw_domino(c, cx, cy, tilt_deg, top, bottom):
    """One domino centred at (cx, cy), tipped tilt_deg toward the cat
    (0 = standing, 90 = flat). Drawn as a rotated polygon with a
    divider line and pip discs, all in the domino's own frame."""
    theta = math.radians(tilt_deg)
    # Local axes after tipping right: u runs across the tile's width,
    # v runs from its base up to its top.
    ux, uy = math.cos(theta), math.sin(theta)
    vx, vy = math.sin(theta), -math.cos(theta)
    hw, hh = DOMINO_W / 2, DOMINO_H / 2

    def place(lx, ly):
        """Local tile coords (lx across, ly up from centre) to canvas."""
        return (cx + lx * ux + ly * vx, cy + lx * uy + ly * vy)

    corners = [place(-hw, -hh), place(hw, -hh),
               place(hw, hh), place(-hw, hh)]
    c.polygon(corners, DOMINO)
    c.line(corners + [corners[0]], DOMINO_EDGE, width=3)
    # Divider between the two halves.
    c.line([place(-hw + 8, 0), place(hw - 8, 0)], PIP, width=3)
    # Pips: top half centred at +hh/2, bottom half at -hh/2.
    for value, half_y in ((top, hh / 2), (bottom, -hh / 2)):
        for gx, gy in PIP_LAYOUT[value]:
            px, py = place(gx * 12, half_y + gy * 20)
            c.disc(px, py, 6, PIP)


def draw_domino_chain(c):
    """The evidence. Far left: still standing, untouched. Then the
    fall in progress, leaning harder and harder. Nearest the cat:
    flat on the floor, the last one resting under its paw."""
    floor_y = 798

    # One shadow strip so the dominoes sit on the floor.
    c.ellipse(28, floor_y - 4, 806, floor_y + 22, SHADOW)

    # (centre x, tilt degrees, top pips, bottom pips). A falling
    # domino pivots on its base corner; sinking the centre as the
    # tilt grows approximates that pivot well enough at this scale.
    chain = [
        (72, 0, 6, 3),
        (148, 0, 5, 2),
        (224, 5, 4, 6),
        (306, 28, 3, 5),
        (396, 54, 6, 1),
        (492, 76, 2, 4),
        (578, 89, 5, 6),
    ]
    for x, tilt, top, bottom in chain:
        cy = floor_y - 78 * math.cos(math.radians(tilt)) - 8
        draw_domino(c, x, cy, tilt, top, bottom)

    # The final domino, flat, slid right up under the cat's paw --
    # the one that started it all, or ended it. Who can say.
    draw_domino(c, 712, floor_y - 20, 90, 6, 6)

    # Three motion ticks trailing the domino caught mid-fall.
    for x, y in ((352, 668), (388, 640), (428, 650)):
        c.line([(x, y), (x - 18, y - 24)], INK, width=7)


# ----------------------------------------------------------------- cat
def draw_cat(c):
    cx = 932          # cat centre line
    head_cy = 322
    head_r = 138

    # Grounding shadow on the rug.
    c.ellipse(764, 772, 1108, 838, RUG_SHADOW)

    # Tail, back pass: the full wrap behind the body, so the side
    # run emerges from behind the cat instead of ending on it.
    tail_pts = []
    for i in range(41):
        t = i / 40
        ang = math.radians(-46 + t * 158)
        tail_pts.append((cx + 172 * math.cos(ang),
                         624 + 176 * math.sin(ang)))
    c.line(tail_pts, INK, width=52)
    c.line(tail_pts, CAT, width=40)

    # Body: one big pear of innocence.
    c.ellipse(cx - 152, 408, cx + 152, 812, CAT, outline=INK, width=6)

    # Left front leg: stretched out to the side, paw resting flat
    # and casual on top of the final fallen domino. Pure coincidence,
    # surely -- the cat is not even looking at it. Drawn before the
    # chest bib so the bib covers the leg's root.
    c.line([(cx - 66, 648), (cx - 166, 752)], INK, width=66)
    c.line([(cx - 66, 648), (cx - 166, 752)], CAT, width=54)
    c.ellipse(cx - 216, 732, cx - 118, 784, CAT_CREAM,
              outline=INK, width=5)
    for dx in (-26, 0, 26):
        x = cx - 167 + dx
        c.line([(x, 750), (x, 774)], INK, width=4)

    # Cream chest bib.
    c.ellipse(cx - 82, 486, cx + 82, 796, CAT_CREAM)
    # Flank stripes.
    for side in (-1, 1):
        for i, y in enumerate((540, 600, 660)):
            x0 = cx + side * 146
            c.line([(x0, y), (x0 - side * (44 - i * 6), y + 16)],
                   CAT_DARK, width=11)

    # Tail, front pass: only the wrap across the front of the body,
    # striped tip resting by the paws -- arranged, composed,
    # deliberate. The back pass already laid the side run.
    front_pts = [p for p in tail_pts if p[1] > 742]
    c.line(front_pts, INK, width=52)
    c.line(front_pts, CAT, width=40)
    tip_x, tip_y = tail_pts[-1]
    c.disc(tip_x, tip_y, 26, INK)
    c.disc(tip_x, tip_y, 20, CAT)
    for t in (0.82, 0.91):
        x, y = tail_pts[int(t * 40)]
        c.line([(x - 6, y - 18), (x + 8, y + 16)], CAT_DARK, width=10)

    # Right front leg: a straight column, paw placed with dignity,
    # drawn last so it sits in front of the tail wrap.
    c.rounded_rect(cx + 30, 640, cx + 96, 792, 30, CAT,
                   outline=INK, width=6)
    c.ellipse(cx + 22, 772, cx + 104, 812, CAT_CREAM,
              outline=INK, width=5)
    for dx in (-18, 0, 18):
        x = cx + 63 + dx
        c.line([(x, 786), (x, 804)], INK, width=4)

    # Ears, tall and alert in the way of the truly blameless.
    for side in (-1, 1):
        base_x = cx + side * 104
        tip_x = cx + side * 86
        ear = [(base_x - side * 58, head_cy - 84),
               (tip_x, head_cy - 208),
               (base_x + side * 34, head_cy - 118)]
        c.polygon(ear, CAT)
        c.polygon([(base_x - side * 34, head_cy - 96),
                   (tip_x + side * 2, head_cy - 168),
                   (base_x + side * 14, head_cy - 116)], PINK)
        c.line(ear, INK, width=6)

    # A thin halo ring behind the head, tilted like a saint's in an
    # old painting. The cat would like the record to show it has
    # always been there and means nothing.
    c.ellipse_outline(cx - 104, head_cy - 196, cx + 104, head_cy - 140,
                      ARCH_EDGE, width=7)

    # Head.
    c.ellipse(cx - head_r, head_cy - head_r,
              cx + head_r, head_cy + head_r,
              CAT, outline=INK, width=6)
    # Cream muzzle.
    c.ellipse(cx - 74, head_cy + 34, cx + 74, head_cy + 128, CAT_CREAM)
    # Forehead tabby stripes.
    for dx, length in ((-44, 34), (0, 42), (44, 34)):
        c.line([(cx + dx, head_cy - 126),
                (cx + dx, head_cy - 126 + length)],
               CAT_DARK, width=10)
    # Cheek stripes.
    for side in (-1, 1):
        for i, dy in enumerate((6, 38)):
            x0 = cx + side * (head_r - 8)
            c.line([(x0, head_cy + dy),
                    (x0 - side * (40 - i * 8), head_cy + dy + 10)],
                   CAT_DARK, width=9)

    # The face: eyes serenely closed, a smile of total peace.
    # This cat has never done anything, ever, in its life.
    # Soft blush cheeks: the glow of a clear conscience.
    for side in (-1, 1):
        bx = cx + side * 92
        c.ellipse(bx - 26, head_cy + 28, bx + 26, head_cy + 58, PINK)
    for side in (-1, 1):
        ex = cx + side * 58
        c.arc(ex - 32, head_cy - 36, ex + 32, head_cy + 24,
              195, 345, INK, width=10)
    # Nose.
    nose = [(cx - 15, head_cy + 44), (cx + 15, head_cy + 44),
            (cx, head_cy + 64)]
    c.polygon(nose, PINK)
    c.line(nose + [nose[0]], INK, width=3)
    # Mouth: two small contented arcs under the nose.
    c.arc(cx - 34, head_cy + 52, cx + 2, head_cy + 88,
          15, 150, INK, width=6)
    c.arc(cx - 2, head_cy + 52, cx + 34, head_cy + 88,
          30, 165, INK, width=6)
    # Whiskers, fanned with dignity.
    for side in (-1, 1):
        for i, dy in enumerate((-6, 14, 34)):
            c.line([(cx + side * 66, head_cy + 58 + dy // 2),
                    (cx + side * 196, head_cy + 34 + dy)],
                   INK, width=4)


# ---------------------------------------------------------------- main
def render(out_path):
    canvas = Canvas(W, H, WALL)
    draw_room(canvas)
    draw_domino_chain(canvas)
    draw_cat(canvas)
    return write_png(out_path, canvas.downscaled_rgb())


def main():
    parser = argparse.ArgumentParser(
        description="Draw 'The Domino Alibi': an innocent cat, "
                    "a toppled chain of dominoes.")
    parser.add_argument(
        "--out", default=None,
        help="output PNG path (default: entry.png inside "
             "$MAKEFUN_OUTPUT_DIR if set, else the current directory)")
    args = parser.parse_args()
    out_path = args.out or os.path.join(
        os.environ.get("MAKEFUN_OUTPUT_DIR", "."), OUT_NAME)
    digest = render(out_path)
    print(f"wrote {out_path} ({W}x{H}) sha256={digest}")


if __name__ == "__main__":
    main()
