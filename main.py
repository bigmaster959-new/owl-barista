"""Brewed to Perfection: a sleepy owl barista's first latte art.

One cozy storybook picture, drawn with the standard library only:
a tiny owl in a cafe apron, one eye half-shut and feathers ruffled,
carefully pouring steamed milk into a big ceramic mug -- where the
foam heart lands hilariously crooked, one lobe grand and the other
barely there, its tip bent sideways like it gave up halfway.

The canvas is painted at twice the final size and box-downsampled,
which gives soft storybook edges without any image library.
"""

import math
import struct
import sys
import zlib
from pathlib import Path

SIZE = 1024          # final picture, square
SS = 2               # supersampling factor while painting
W = SIZE * SS
H = SIZE * SS

# Palette: warm morning cafe, cocoa ink outlines.
INK = (74, 44, 32)
CREAM = (255, 243, 222)
PAPER = (255, 250, 238)
OWL = (154, 102, 66)
OWL_DARK = (116, 72, 44)
OWL_LIGHT = (196, 142, 96)
FACE = (250, 226, 188)
BELLY = (252, 236, 205)
APRON = (116, 154, 128)
APRON_DARK = (84, 120, 98)
TEAL = (62, 140, 140)
TEAL_DARK = (42, 104, 108)
COFFEE = (92, 52, 32)
COFFEE_LIGHT = (128, 78, 46)
FOAM = (255, 246, 226)
MILK = (255, 252, 244)
STEEL = (196, 206, 212)
STEEL_DARK = (138, 152, 160)
ORANGE = (238, 142, 52)
PINK = (244, 164, 150)
GOLD = (246, 196, 92)
WOOD = (150, 96, 58)
WOOD_DARK = (112, 68, 40)
LEAF = (96, 148, 96)

pixels = bytearray(W * H * 3)


def blend_at(x, y, color, alpha):
    """Alpha-blend one supersampled pixel."""
    i = (y * W + x) * 3
    if alpha >= 255:
        pixels[i:i + 3] = bytes(color)
    else:
        a = alpha / 255.0
        pixels[i] = int(pixels[i] * (1 - a) + color[0] * a)
        pixels[i + 1] = int(pixels[i + 1] * (1 - a) + color[1] * a)
        pixels[i + 2] = int(pixels[i + 2] * (1 - a) + color[2] * a)


_blend_tables = {}


def span(y, x0, x1, color, alpha=255):
    """Fill a horizontal run on supersampled row y (final-image coords).

    Translucent runs blend through per-channel translation tables so
    the big soft glows and shadows stay at C speed; a per-pixel Python
    loop over them would blow the grader's per-run time budget.
    """
    yy = int(round(y * SS))
    if yy < 0 or yy >= H:
        return
    xa = max(0, int(round(x0 * SS)))
    xb = min(W - 1, int(round(x1 * SS)))
    if xb < xa:
        return
    start = (yy * W + xa) * 3
    end = (yy * W + xb) * 3 + 3
    if alpha >= 255:
        pixels[start:end] = bytes(color) * (xb - xa + 1)
    else:
        key = (color, alpha)
        tables = _blend_tables.get(key)
        if tables is None:
            a = alpha / 255.0
            tables = tuple(
                bytes(int(v * (1 - a) + color[c] * a) for v in range(256))
                for c in range(3))
            _blend_tables[key] = tables
        for c in range(3):
            pixels[start + c:end:3] = bytes(pixels[start + c:end:3]).translate(
                tables[c])


def rect(x0, y0, x1, y1, color, alpha=255):
    y = y0
    while y <= y1:
        span(y, x0, x1, color, alpha)
        y += 1.0 / SS


def ellipse(cx, cy, rx, ry, color, alpha=255):
    """Filled axis-aligned ellipse, scanline by scanline."""
    y = cy - ry
    while y <= cy + ry:
        t = (y - cy) / ry
        half = rx * math.sqrt(max(0.0, 1.0 - t * t))
        span(y, cx - half, cx + half, color, alpha)
        y += 1.0 / SS


def ellipse_ring(cx, cy, rx, ry, width, color, alpha=255,
                 start_deg=0.0, end_deg=360.0):
    """Elliptical stroke, optionally only an arc of it."""
    pad = width + 2
    x_lo, x_hi = int((cx - rx - pad) * SS), int((cx + rx + pad) * SS)
    y_lo, y_hi = int((cy - ry - pad) * SS), int((cy + ry + pad) * SS)
    lo, hi = start_deg % 360.0, end_deg % 360.0
    full = end_deg - start_deg >= 360.0
    half_w = width / 2 / min(rx, ry)
    solid = bytes(color)
    for yy in range(max(0, y_lo), min(H, y_hi + 1)):
        fy = yy / SS
        row = yy * W * 3
        for xx in range(max(0, x_lo), min(W, x_hi + 1)):
            fx = xx / SS
            d = math.sqrt(((fx - cx) / rx) ** 2 + ((fy - cy) / ry) ** 2)
            if abs(d - 1.0) > half_w:
                continue
            if not full:
                ang = math.degrees(math.atan2(fy - cy, fx - cx)) % 360.0
                inside = (lo <= ang <= hi if lo <= hi
                          else (ang >= lo or ang <= hi))
                if not inside:
                    continue
            if alpha >= 255:
                i = row + xx * 3
                pixels[i:i + 3] = solid
            else:
                blend_at(xx, yy, color, alpha)


def polygon(points, color, alpha=255):
    """Filled polygon via scanline intersections."""
    ys = [p[1] for p in points]
    y = min(ys)
    n = len(points)
    while y <= max(ys):
        nodes = []
        for i in range(n):
            x1, y1 = points[i]
            x2, y2 = points[(i + 1) % n]
            if (y1 <= y < y2) or (y2 <= y < y1):
                nodes.append(x1 + (y - y1) / (y2 - y1) * (x2 - x1))
        nodes.sort()
        for i in range(0, len(nodes) - 1, 2):
            span(y, nodes[i], nodes[i + 1], color, alpha)
        y += 1.0 / SS


def capsule(x1, y1, x2, y2, width, color, alpha=255):
    """Thick round-ended line segment."""
    pad = width / 2 + 2
    x_lo = int((min(x1, x2) - pad) * SS)
    x_hi = int((max(x1, x2) + pad) * SS)
    y_lo = int((min(y1, y2) - pad) * SS)
    y_hi = int((max(y1, y2) + pad) * SS)
    dx, dy = x2 - x1, y2 - y1
    length2 = dx * dx + dy * dy or 1.0
    radius2 = (width / 2) ** 2
    solid = bytes(color)
    for yy in range(max(0, y_lo), min(H, y_hi + 1)):
        fy = yy / SS
        row = yy * W * 3
        for xx in range(max(0, x_lo), min(W, x_hi + 1)):
            fx = xx / SS
            t = max(0.0, min(1.0, ((fx - x1) * dx + (fy - y1) * dy) / length2))
            px, py = x1 + t * dx, y1 + t * dy
            if (fx - px) ** 2 + (fy - py) ** 2 <= radius2:
                if alpha >= 255:
                    i = row + xx * 3
                    pixels[i:i + 3] = solid
                else:
                    blend_at(xx, yy, color, alpha)


def polyline(points, width, color, alpha=255):
    for a, b in zip(points, points[1:]):
        capsule(a[0], a[1], b[0], b[1], width, color, alpha)


def outline_polygon(points, width, color=INK, alpha=255):
    polyline(points + [points[0]], width, color, alpha)


def rrect(x0, y0, x1, y1, radius, color, alpha=255):
    """Rounded rectangle: body spans plus corner circles."""
    rect(x0 + radius, y0, x1 - radius, y1, color, alpha)
    rect(x0, y0 + radius, x1, y1 - radius, color, alpha)
    for cx, cy in ((x0 + radius, y0 + radius), (x1 - radius, y0 + radius),
                   (x0 + radius, y1 - radius), (x1 - radius, y1 - radius)):
        ellipse(cx, cy, radius, radius, color, alpha)


def heart_points(cx, cy, scale_x, scale_y, crooked=0.0):
    """Parametric heart; crooked>0 swells the left lobe, shrinks the
    right one and bends the tip sideways -- the whole joke."""
    pts = []
    for i in range(72):
        t = i / 72.0 * 2 * math.pi
        hx = 16 * math.sin(t) ** 3
        hy = (13 * math.cos(t) - 5 * math.cos(2 * t)
              - 2 * math.cos(3 * t) - math.cos(4 * t))
        side = 1.0 + crooked if hx < 0 else 1.0 - crooked * 0.85
        bend = crooked * 26.0 * max(0.0, -hy / 17.0) ** 2
        lift = crooked * 10.0 if hx > 0 and hy > 0 else 0.0
        pts.append((cx + hx * scale_x * side + bend,
                    cy - hy * scale_y + lift))
    return pts


def sparkle(cx, cy, size, color=GOLD):
    polygon([(cx, cy - size), (cx + size * 0.28, cy - size * 0.28),
             (cx + size, cy), (cx + size * 0.28, cy + size * 0.28),
             (cx, cy + size), (cx - size * 0.28, cy + size * 0.28),
             (cx - size, cy), (cx - size * 0.28, cy - size * 0.28)], color)


def draw_background():
    # Warm wall gradient, pale morning at the top.
    top, bottom = (255, 238, 205), (250, 205, 160)
    for row in range(H):
        t = row / H
        color = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        start = row * W * 3
        pixels[start:start + W * 3] = bytes(color) * W
    # Big arched cafe window behind the owl.
    ellipse(512, 430, 400, 400, (255, 246, 220))
    rect(112, 430, 912, 790, (255, 246, 220))
    ellipse_ring(512, 430, 400, 400, 10, (222, 178, 128), 160, 180, 360)
    # Sunrise glow and soft hills through the window.
    ellipse(790, 250, 86, 86, GOLD, 150)
    ellipse(790, 250, 58, 58, (255, 220, 140), 200)
    ellipse(250, 760, 330, 150, (214, 226, 182), 170)
    ellipse(800, 780, 340, 140, (196, 218, 170), 170)
    # Bunting across the top, alternating pennants.
    rope = [(60 + i * 56, 66 + 34 * math.sin(i / 16.0 * math.pi))
            for i in range(17)]
    polyline(rope, 5, WOOD_DARK, 200)
    flag_colors = [TEAL, PINK, GOLD, APRON, ORANGE]
    for i in range(9):
        x = 110 + i * 100
        y = 74 + 30 * math.sin((x - 60) / 896.0 * math.pi)
        polygon([(x, y), (x + 54, y + 4), (x + 27, y + 62)],
                flag_colors[i % len(flag_colors)])
    # Two hanging lamps with warm pools of light.
    for lx in (150, 880):
        capsule(lx, 0, lx, 150, 6, INK, 180)
        polygon([(lx - 52, 205), (lx + 52, 205), (lx + 26, 148),
                 (lx - 26, 148)], TEAL_DARK)
        ellipse(lx, 214, 30, 16, (255, 224, 150))
        ellipse(lx, 300, 95, 95, GOLD, 42)
    # Shelf with jars on the right wall.
    rect(806, 386, 986, 400, WOOD)
    for jx, jc in ((838, PINK), (896, TEAL), (950, GOLD)):
        rrect(jx - 24, 322, jx + 24, 388, 10, jc)
        rect(jx - 26, 312, jx + 26, 326, WOOD_DARK)
        ellipse(jx, 356, 12, 16, CREAM, 170)


def draw_counter():
    rect(0, 788, 1024, 1024, WOOD)
    rect(0, 788, 1024, 824, (176, 118, 72))
    rect(0, 824, 1024, 834, WOOD_DARK)
    for x in range(70, 1024, 150):
        rect(x, 856, x + 8, 1024, WOOD_DARK, 110)
    ellipse(370, 812, 235, 26, INK, 55)      # owl's soft shadow
    ellipse(768, 936, 215, 30, INK, 60)      # mug's soft shadow


def draw_owl():
    cx = 362
    # Body first, so the ear tufts and crown feathers root into it
    # instead of floating above the head like a paper crown.
    ellipse(cx, 548, 218, 272, OWL)
    # Ear tufts, slightly uneven because somebody just woke up.
    polygon([(cx - 176, 352), (cx - 214, 216), (cx - 84, 272)], OWL_DARK)
    polygon([(cx + 176, 352), (cx + 204, 232), (cx + 84, 272)], OWL_DARK)
    polygon([(cx - 162, 334), (cx - 192, 244), (cx - 100, 282)], OWL_LIGHT)
    polygon([(cx + 162, 334), (cx + 184, 258), (cx + 100, 282)], OWL_LIGHT)
    # Ruffled crown feathers: three crooked spikes, bases buried.
    for dx, lean, tall in ((-62, -30, 66), (-6, 8, 84), (54, 38, 58)):
        polygon([(cx + dx - 30, 292), (cx + dx + lean, 292 - tall),
                 (cx + dx + 32, 292)], OWL_DARK)
    # Pale face disc over the body.
    ellipse(cx, 418, 184, 168, FACE)
    ellipse_ring(cx, 418, 184, 168, 7, OWL_DARK, 120)
    # Cheek feather scallops.
    for sx in (-1, 1):
        for k in range(3):
            ellipse(cx + sx * (150 - k * 16), 470 + k * 34, 26, 18,
                    OWL_LIGHT, 150)
    # Sleepy brows, drooping at the outer ends (not angry: the inner
    # ends stay high, the way a just-woken face actually sags).
    capsule(cx - 132, 354, cx - 42, 334, 13, OWL_DARK)
    capsule(cx + 132, 354, cx + 42, 334, 13, OWL_DARK)
    # Left eye: half-shut under a heavy lid, pupil peeking out below
    # the lid line, lashes drooping over it.
    ellipse(cx - 84, 408, 52, 56, PAPER)
    ellipse(cx - 74, 428, 23, 27, INK)
    ellipse(cx - 82, 418, 8, 10, PAPER)
    lid = [(cx - 84 + 54 * math.cos(math.radians(a)),
            408 + 58 * math.sin(math.radians(a)))
           for a in range(180, 361, 10)]
    polygon(lid + [(cx - 30, 414), (cx - 138, 414)], OWL_LIGHT)
    capsule(cx - 136, 414, cx - 32, 414, 9, INK)      # the lid line
    for lx in (-122, -96, -68):
        capsule(cx + lx, 418, cx + lx - 6, 436, 7, INK)
    # Right eye: wide open, staring at the mug in concentration.
    ellipse(cx + 84, 404, 54, 60, PAPER)
    ellipse(cx + 102, 420, 25, 30, INK)
    ellipse(cx + 94, 408, 9, 11, PAPER)
    ellipse(cx + 112, 432, 5, 6, PAPER)
    ellipse_ring(cx + 84, 404, 54, 60, 7, INK, 200)
    # Tiny orange beak, open a crack with effort.
    polygon([(cx - 30, 472), (cx + 30, 472), (cx, 516)], ORANGE)
    polygon([(cx - 18, 488), (cx + 18, 488), (cx, 516)], (206, 104, 38))
    # Blush and a stray feather stuck to one cheek.
    ellipse(cx - 142, 478, 34, 20, PINK, 170)
    ellipse(cx + 142, 478, 34, 20, PINK, 170)
    # Apron: sage bib, straps, pocket, crescent-moon pin.
    polygon([(cx - 128, 586), (cx + 128, 586), (cx + 168, 806),
             (cx - 168, 806)], APRON)
    outline_polygon([(cx - 128, 586), (cx + 128, 586), (cx + 168, 806),
                     (cx - 168, 806)], 7, APRON_DARK)
    capsule(cx - 104, 592, cx - 126, 530, 17, APRON_DARK)
    capsule(cx + 104, 592, cx + 126, 530, 17, APRON_DARK)
    rect(cx - 150, 676, cx + 150, 692, APRON_DARK, 160)
    rrect(cx - 62, 716, cx + 62, 792, 14, APRON_DARK)
    rrect(cx - 52, 726, cx + 52, 782, 10, APRON)
    ellipse(cx + 92, 632, 22, 22, GOLD)
    ellipse(cx + 102, 626, 19, 19, APRON)
    # Lace trim scallops along the apron bib's top edge.
    for k in range(5):
        ellipse(cx - 88 + k * 44, 592, 18, 12, BELLY, 220)
    # Left wing resting on the counter, right wing reaches out.
    polygon([(cx - 196, 560), (cx - 252, 706), (cx - 206, 792),
             (cx - 140, 716), (cx - 130, 580)], OWL_DARK)
    for k in range(3):
        capsule(cx - 210 + k * 22, 640 + k * 8, cx - 194 + k * 20,
                746, 8, OWL, 170)
    polygon([(cx + 150, 586), (cx + 286, 520), (cx + 312, 580),
             (cx + 200, 682), (cx + 132, 660)], OWL_DARK)
    # Sleepy Zzz drifting up from the ruffled crown, clear of the lamps.
    for zx, zy, zs, za in ((592, 308, 30, 210), (638, 248, 40, 170),
                           (690, 176, 52, 130)):
        polyline([(zx - zs / 2, zy - zs / 2), (zx + zs / 2, zy - zs / 2),
                  (zx - zs / 2, zy + zs / 2), (zx + zs / 2, zy + zs / 2)],
                 10, TEAL_DARK, za)


def draw_pitcher():
    # Steel milk pitcher, tilted hard toward the mug.
    body = [(618, 452), (742, 512), (700, 646), (586, 592)]
    polygon(body, STEEL)
    outline_polygon(body, 8, STEEL_DARK)
    polygon([(618, 452), (742, 512), (726, 552), (606, 498)], STEEL_DARK, 120)
    ellipse(674, 490, 50, 17, MILK)                    # milk at the lip
    polygon([(736, 504), (792, 532), (740, 548)], STEEL)   # spout
    ellipse_ring(596, 520, 44, 58, 15, STEEL_DARK, 255, 90, 270)  # handle
    capsule(648, 552, 686, 612, 10, PAPER, 110)        # shine
    # Wing-tip feathers curled over the handle's near edge.
    for k in range(3):
        capsule(600 + k * 6, 552 + k * 22, 626 + k * 6, 566 + k * 22,
                14, OWL_DARK)


def draw_mug():
    # Saucer first, then the big teal mug in the foreground.
    ellipse(768, 932, 222, 42, CREAM)
    ellipse_ring(768, 932, 222, 42, 7, (214, 188, 152))
    ellipse_ring(882, 796, 70, 96, 30, TEAL_DARK, 255, 300, 60)
    body = [(612, 676), (924, 676), (896, 918), (640, 918)]
    polygon(body, TEAL)
    outline_polygon(body, 8, TEAL_DARK)
    polygon([(612, 676), (700, 676), (686, 918), (640, 918)], PAPER, 70)
    rect(626, 842, 910, 872, GOLD, 200)                # painted stripe
    # A tiny painted owl face on the mug, wide awake, unlike its maker.
    ellipse(768, 776, 44, 40, CREAM)
    ellipse(752, 770, 7, 9, INK)
    ellipse(784, 770, 7, 9, INK)
    polygon([(760, 786), (776, 786), (768, 798)], ORANGE)
    # Coffee surface and the famous crooked heart.
    ellipse(768, 676, 156, 50, COFFEE)
    ellipse(768, 668, 138, 40, COFFEE_LIGHT, 130)
    heart = heart_points(750, 666, 5.0, 2.3, crooked=0.58)
    polygon(heart, FOAM)
    # A brave little foam dot that escaped to the rim.
    ellipse(884, 652, 13, 8, FOAM)
    ellipse(648, 694, 9, 6, FOAM, 200)


def draw_pour_and_finish():
    # The milk stream: a wobbly white ribbon from spout to heart.
    stream = [(786, 536), (796, 584), (782, 624), (772, 656)]
    polyline(stream, 13, MILK)
    polyline(stream, 5, PAPER)
    ellipse(772, 660, 17, 9, MILK)
    # One steam curl rising beside the mug, grey-blue so it reads
    # against the cream wall instead of vanishing into it.
    curl = [(952 + 16 * math.sin(i / 5.0 * math.pi), 648 - i * 28)
            for i in range(6)]
    polyline(curl, 11, (168, 186, 192), 150)
    # Sparkles celebrating the masterpiece, plus one tilted mini heart.
    sparkle(902, 560, 30)
    sparkle(958, 646, 20)
    sparkle(606, 386, 18)
    polygon(heart_points(884, 452, 1.5, 1.5, crooked=0.35), PINK)
    # Croissant on a plate on the counter top, and scattered beans.
    ellipse(178, 838, 122, 26, CREAM)
    ellipse_ring(178, 838, 122, 26, 6, (214, 188, 152))
    for dx, dy, rx, ry in ((-62, 0, 40, 28), (-21, -15, 44, 34),
                           (23, -15, 44, 34), (64, 0, 40, 28)):
        ellipse(178 + dx, 814 + dy, rx, ry, (222, 160, 84))
        ellipse_ring(178 + dx, 814 + dy, rx, ry, 5, (178, 116, 56), 150)
    for bx, by in ((452, 812), (512, 820), (958, 816), (66, 824)):
        ellipse(bx, by, 17, 12, COFFEE)
        capsule(bx - 10, by, bx + 10, by, 4, COFFEE_LIGHT)
    # A potted herb for cafe coziness, far left.
    polygon([(36, 742), (118, 742), (104, 820), (50, 820)], (198, 110, 76))
    for lx, ly, lean in ((58, 690, -30), (78, 664, 0), (98, 690, 30)):
        capsule(77, 744, lx, ly + 30, 8, LEAF)
        ellipse(lx + lean // 3, ly, 20, 30, LEAF)


def downsample():
    """Box-downsample the supersampled canvas to the final size."""
    # SS is 2: average each 2x2 block, one output row at a time.
    out = bytearray(SIZE * SIZE * 3)
    stride = W * 3
    for y in range(SIZE):
        a = pixels[y * 2 * stride:(y * 2 + 1) * stride]
        b = pixels[(y * 2 + 1) * stride:(y * 2 + 2) * stride]
        row = bytes((a[i] + a[i + 3] + b[i] + b[i + 3]) >> 2
                    for i in range(0, stride, 6)
                    for i in (i, i + 1, i + 2))
        out[y * SIZE * 3:(y + 1) * SIZE * 3] = row
    return bytes(out)


def write_png(path, rgb):
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + rgb[y * SIZE * 3:(y + 1) * SIZE * 3]
                   for y in range(SIZE))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)
    return len(png)


def main(argv):
    draw_background()
    draw_counter()
    draw_owl()
    draw_pitcher()
    draw_mug()
    draw_pour_and_finish()
    destination = Path(argv[1]) if len(argv) > 1 else Path("/output/entry.png")
    size = write_png(destination, downsample())
    if size > 1024 * 1024:
        raise SystemExit(f"entry.png is {size} bytes, over the 1 MiB gate")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
