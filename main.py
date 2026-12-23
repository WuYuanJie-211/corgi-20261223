#!/usr/bin/env python3
"""Corgi Astronaut Slurping Ramen in Zero Gravity.

Pure standard-library rasterizer: supersampled shapes, gradients and
strokes rendered into an RGB buffer, then encoded as a PNG by hand.
"""
import math
import os
import struct
import zlib

S = 2                      # supersample factor
W = H = 1024 * S
buf = bytearray(W * H * 3)
clip = None                # optional (cx, cy, r) circular clip, canvas units


def clamp255(v):
    return 0 if v < 0 else 255 if v > 255 else int(v)


def span(y, x0, x1, color, alpha=1.0):
    """Fill one supersampled scanline span, honouring the circular clip."""
    if y < 0 or y >= H or x1 < x0:
        return
    if x0 < 0:
        x0 = 0
    if x1 >= W:
        x1 = W - 1
    if clip is not None:
        cx, cy, r = clip
        dy = (y + 0.5) / S - cy
        if abs(dy) >= r:
            return
        dx = math.sqrt(r * r - dy * dy)
        lo = int((cx - dx) * S)
        hi = int((cx + dx) * S) - 1
        if x0 < lo:
            x0 = lo
        if x1 > hi:
            x1 = hi
        if x1 < x0:
            return
    base = y * W * 3
    if alpha >= 0.999:
        px = bytes(color)
        buf[base + x0 * 3: base + (x1 + 1) * 3] = px * (x1 - x0 + 1)
    else:
        r, g, b = color
        ia = 1.0 - alpha
        i = base + x0 * 3
        for _ in range(x0, x1 + 1):
            buf[i] = int(r * alpha + buf[i] * ia)
            buf[i + 1] = int(g * alpha + buf[i + 1] * ia)
            buf[i + 2] = int(b * alpha + buf[i + 2] * ia)
            i += 3


def rect(x, y, w, h, color, alpha=1.0):
    for yy in range(int(y * S), int((y + h) * S)):
        span(yy, int(x * S), int((x + w) * S) - 1, color, alpha)


def rounded_rect(x, y, w, h, rad, color, alpha=1.0):
    for yy in range(int(y * S), int((y + h) * S)):
        cy = (yy + 0.5) / S
        inset = 0.0
        if cy < y + rad:
            d = y + rad - cy
            inset = rad - math.sqrt(max(0.0, rad * rad - d * d))
        elif cy > y + h - rad:
            d = cy - (y + h - rad)
            inset = rad - math.sqrt(max(0.0, rad * rad - d * d))
        span(yy, int((x + inset) * S), int((x + w - inset) * S) - 1, color, alpha)


def ellipse(cx, cy, rx, ry, color, alpha=1.0):
    for yy in range(int((cy - ry) * S), int((cy + ry) * S)):
        dy = ((yy + 0.5) / S - cy) / ry
        if abs(dy) >= 1.0:
            continue
        dx = rx * math.sqrt(1.0 - dy * dy)
        span(yy, int((cx - dx) * S), int((cx + dx) * S) - 1, color, alpha)


def circle(cx, cy, r, color, alpha=1.0):
    ellipse(cx, cy, r, r, color, alpha)


def polygon(points, color, alpha=1.0):
    ys = [p[1] for p in points]
    n = len(points)
    for yy in range(int(min(ys) * S), int(max(ys) * S)):
        cy = (yy + 0.5) / S
        hits = []
        for i in range(n):
            x1, y1 = points[i]
            x2, y2 = points[(i + 1) % n]
            if (y1 <= cy < y2) or (y2 <= cy < y1):
                hits.append(x1 + (cy - y1) * (x2 - x1) / (y2 - y1))
        hits.sort()
        for i in range(0, len(hits) - 1, 2):
            span(yy, int(hits[i] * S), int(hits[i + 1] * S) - 1, color, alpha)


def rot_ellipse(cx, cy, rx, ry, deg, color, alpha=1.0):
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    pts = []
    for i in range(72):
        t = 2 * math.pi * i / 72
        ex, ey = rx * math.cos(t), ry * math.sin(t)
        pts.append((cx + ex * ca - ey * sa, cy + ex * sa + ey * ca))
    polygon(pts, color, alpha)


def stamp(cx, cy, r, color, alpha=1.0):
    circle(cx, cy, r, color, alpha)


def stroke(points, width, color, alpha=1.0):
    """Thick polyline with round caps/joints, drawn by stamping discs."""
    r = width / 2.0
    step = max(1.0, r * 0.45)
    for i in range(len(points) - 1):
        x1, y1 = points[i]
        x2, y2 = points[i + 1]
        dist = math.hypot(x2 - x1, y2 - y1)
        n = max(1, int(dist / step))
        for j in range(n + 1):
            t = j / n
            stamp(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, color, alpha)


def bezier(p0, p1, p2, p3, n=60):
    pts = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        pts.append((
            u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
            u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1],
        ))
    return pts


def smooth_closed(points, per=10):
    """Closed Catmull-Rom spline through points: smooth rounded outline."""
    pts = []
    n = len(points)
    for i in range(n):
        p0, p1 = points[(i - 1) % n], points[i]
        p2, p3 = points[(i + 1) % n], points[(i + 2) % n]
        for j in range(per):
            t = j / per
            t2, t3 = t * t, t * t * t
            pts.append(tuple(
                0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t
                       + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
                       + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)
                for k in (0, 1)))
    return pts


def arc(cx, cy, r, a0, a1, width, color, alpha=1.0):
    n = max(8, int(abs(a1 - a0) * r / 3))
    pts = [(cx + r * math.cos(a0 + (a1 - a0) * i / n),
            cy + r * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]
    stroke(pts, width, color, alpha)


def ring(cx, cy, r, width, color, alpha=1.0):
    arc(cx, cy, r, 0, 2 * math.pi, width, color, alpha)


def gradient_bg(top, bottom):
    for yy in range(H):
        t = yy / (H - 1)
        c = tuple(clamp255(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        span(yy, 0, W - 1, c)


# ---------------------------------------------------------------- palette
CREAM = (255, 238, 205)
TEAL_D = (23, 94, 102)
TEAL = (38, 140, 148)
TEAL_L = (140, 216, 208)
ORANGE = (238, 138, 52)
ORANGE_D = (205, 102, 30)
FUR_CREAM = (255, 244, 224)
PINK = (250, 150, 160)
INK = (46, 34, 40)
WHITE = (255, 255, 255)
SUIT = (250, 250, 246)
SUIT_SH = (208, 220, 224)
GOLD = (252, 196, 84)
GOLD_D = (214, 148, 40)
RED = (224, 62, 52)


def draw_cabin():
    gradient_bg((255, 236, 196), (168, 222, 210))
    # wall panels
    for x in (24, 300, 576, 852):
        rounded_rect(x, 24, 252, 470, 26, (255, 246, 220), 0.55)
        stroke([(x + 8, 32), (x + 244, 32), (x + 244, 486), (x + 8, 486), (x + 8, 32)],
               4, TEAL, 0.35)
    for x in (24, 300, 576, 852):
        rounded_rect(x, 524, 252, 470, 26, (196, 232, 222), 0.5)
    # rivets
    for x in range(52, 1024, 92):
        for y in (52, 500, 972):
            circle(x, y, 6, TEAL_D, 0.55)
            circle(x - 2, y - 2, 2, WHITE, 0.7)
    # floor glow band
    rect(0, 950, 1024, 74, TEAL, 0.35)
    # sticky note, top-left
    polygon([(66, 92), (168, 78), (180, 182), (78, 196)], (255, 214, 92))
    polygon([(66, 92), (168, 78), (180, 182), (78, 196)], (255, 214, 92))
    stroke([(88, 118), (152, 108)], 6, ORANGE_D, 0.8)
    stroke([(90, 142), (146, 133)], 6, ORANGE_D, 0.8)
    stroke([(92, 166), (130, 159)], 6, ORANGE_D, 0.8)
    # sauce packet drifting top centre
    polygon([(428, 66), (504, 48), (520, 122), (444, 140)], RED)
    polygon([(428, 66), (504, 48), (510, 78), (436, 96)], (255, 120, 92))
    circle(474, 104, 17, GOLD)
    circle(474, 104, 9, (255, 226, 140))


def draw_window():
    global clip
    cx, cy, r_out, r_in = 712, 330, 248, 212
    circle(cx, cy, r_out + 10, (16, 72, 84))          # dark outer rim vs cream wall
    circle(cx, cy, r_out, (240, 244, 244))            # rim
    circle(cx, cy, r_out - 14, TEAL)
    circle(cx, cy, r_in + 6, TEAL_D)
    # space inside
    clip = (cx, cy, r_in)
    for yy in range(int((cy - r_in) * S), int((cy + r_in) * S)):
        t = (yy / S - (cy - r_in)) / (2 * r_in)
        c = (clamp255(16 + 30 * t), clamp255(30 + 55 * t), clamp255(78 + 70 * t))
        span(yy, int((cx - r_in) * S), int((cx + r_in) * S), c)
    # stars (deterministic scatter)
    seed = 12345
    for _ in range(90):
        seed = (seed * 1103515245 + 12345) % (2**31)
        sx = cx - r_in + (seed % 1000) / 1000 * 2 * r_in
        seed = (seed * 1103515245 + 12345) % (2**31)
        sy = cy - r_in + (seed % 1000) / 1000 * 2 * r_in
        if math.hypot(sx - cx, sy - cy) < r_in - 8:
            circle(sx, sy, 2.6, WHITE, 0.9)
    # Earth
    ex, ey, er = 736, 392, 168
    circle(ex, ey, er + 13, (120, 205, 255), 0.45)   # atmosphere glow
    circle(ex, ey, er, (52, 140, 235))
    circle(ex - 40, ey - 46, er - 34, (84, 168, 248), 0.8)
    clip = (ex, ey, er)
    # continents: three smooth solid landmasses, one flat green tone each,
    # clean rounded coasts (closed spline, no bumps, no inner patches)
    for pts, col in [
            # large continent, upper-left/centre
            ([(602, 338), (628, 284), (688, 258), (752, 274), (788, 318),
              (756, 356), (764, 392), (704, 406), (660, 386), (622, 396),
              (598, 370)], (62, 175, 95)),
            # medium continent, lower-right
            ([(762, 462), (802, 422), (862, 428), (896, 472), (870, 522),
              (810, 546), (766, 520), (746, 490)], (52, 162, 88)),
            # smaller continent, lower-left
            ([(606, 456), (642, 436), (678, 456), (666, 492), (622, 496),
              (600, 478)], (74, 186, 102))]:
        polygon(smooth_closed(pts), col)
    # polar caps, clipped by the planet disc
    ellipse(ex, ey - er + 12, 96, 34, WHITE, 0.95)
    ellipse(ex + 6, ey + er - 8, 82, 28, WHITE, 0.9)
    # clouds: soft translucent bands, layered, no hard shard edges
    for (gx, gy, grx, gry, rot) in [
            (680, 352, 92, 20, -10), (800, 340, 84, 18, 6),
            (720, 448, 96, 20, -4), (836, 472, 62, 16, 12),
            (660, 286, 58, 14, -16), (770, 300, 66, 15, 2)]:
        rot_ellipse(gx, gy, grx, gry, rot, WHITE, 0.30)
        rot_ellipse(gx - 8, gy - 5, grx * 0.72, gry * 0.7, rot, WHITE, 0.32)
    ellipse(ex - 62, ey - 74, 66, 34, WHITE, 0.16)    # specular sheen
    clip = (cx, cy, r_in)
    ring(ex, ey, er + 3, 7, (150, 222, 255), 0.8)
    # tiny satellite, top-right of the glass where nothing covers it
    stroke([(772, 196), (820, 176)], 7, (200, 214, 222))
    rounded_rect(744, 178, 44, 30, 6, (70, 130, 210))
    rounded_rect(822, 158, 44, 30, 6, (70, 130, 210))
    rounded_rect(784, 168, 40, 34, 8, (232, 238, 240))
    circle(804, 185, 7, RED)
    clip = None
    # rim bolts + glass highlight
    for i in range(12):
        a = 2 * math.pi * i / 12
        bx, by = cx + (r_out - 24) * math.cos(a), cy + (r_out - 24) * math.sin(a)
        circle(bx, by, 9, TEAL_D)
        circle(bx - 3, by - 3, 3, WHITE, 0.8)
    arc(cx, cy, r_in - 26, math.radians(140), math.radians(215), 20, WHITE, 0.28)


def draw_corgi():
    # no shadow under the feet at all: he is floating, nothing is grounded
    # life-support backpack tucked well behind the body, only an edge peeking
    # out on the right so it never piles up with the arm/paw/chopsticks
    rounded_rect(458, 408, 118, 224, 36, (80, 112, 126))
    rounded_rect(466, 416, 102, 208, 30, (176, 198, 208))
    rounded_rect(480, 434, 32, 132, 15, TEAL)
    rounded_rect(524, 434, 32, 132, 15, (120, 170, 182))
    circle(496, 596, 13, RED)
    circle(540, 596, 13, GOLD)
    # hind legs kicking in the air, splayed at different angles
    stroke(bezier((292, 748), (232, 792), (198, 786), (160, 830)), 72, (122, 152, 165))
    stroke(bezier((292, 748), (232, 792), (198, 786), (160, 830)), 60, SUIT)
    rot_ellipse(148, 844, 52, 34, 38, ORANGE)          # boot
    rot_ellipse(132, 858, 40, 20, 38, ORANGE_D)
    stroke(bezier((448, 758), (508, 798), (502, 852), (548, 884)), 72, (122, 152, 165))
    stroke(bezier((448, 758), (508, 798), (502, 852), (548, 884)), 60, SUIT)
    rot_ellipse(564, 892, 52, 34, -30, ORANGE)
    rot_ellipse(582, 904, 40, 20, -30, ORANGE_D)
    # body in the tiny suit, tilted diagonally as it floats
    rot_ellipse(362, 632, 202, 164, -22, (110, 142, 156))   # dark outline vs pale wall
    rot_ellipse(360, 628, 196, 158, -22, SUIT_SH)
    rot_ellipse(356, 622, 190, 152, -22, SUIT)
    rot_ellipse(332, 682, 128, 100, -22, FUR_CREAM)    # belly panel
    # suit trim + wrinkles
    arc(360, 628, 150, math.radians(18), math.radians(96), 15, ORANGE, 0.9)
    stroke(bezier((238, 596), (286, 622), (300, 660), (282, 706)), 7, SUIT_SH)
    stroke(bezier((492, 580), (462, 624), (458, 664), (480, 700)), 7, SUIT_SH)
    # chest control panel
    rounded_rect(300, 556, 132, 104, 20, TEAL_D)
    rounded_rect(312, 568, 108, 80, 14, (16, 66, 76))
    for (bx, by, c) in [(338, 592, RED), (372, 592, GOLD), (404, 592, (92, 210, 120)),
                        (338, 626, (96, 190, 255)), (372, 626, PINK)]:
        circle(bx, by, 13, c)
        circle(bx - 4, by - 4, 4, WHITE, 0.85)
    rounded_rect(392, 614, 24, 26, 5, (150, 230, 220))
    # mission patch
    circle(252, 656, 30, RED)
    circle(252, 656, 23, (255, 214, 92))
    circle(244, 650, 9, TEAL)
    arc(252, 660, 14, math.radians(200), math.radians(340), 5, ORANGE_D)
    # hose from the backpack's lower edge to the chest panel, routed low
    # under the right arm so it stays out of the paw/chopstick cluster
    hose = bezier((566, 614), (524, 644), (472, 624), (436, 600))
    stroke(hose, 24, ORANGE_D)
    stroke(hose, 15, (255, 176, 92))
    for i in range(4, len(hose) - 4, 7):
        circle(hose[i][0], hose[i][1], 8, ORANGE, 0.6)
    # left arm paddling
    stroke(bezier((238, 580), (168, 560), (128, 512), (112, 452)), 66, (122, 152, 165))
    stroke(bezier((238, 580), (168, 560), (128, 512), (112, 452)), 54, SUIT)
    circle(108, 438, 38, ORANGE)                       # paw
    circle(108, 438, 24, FUR_CREAM)
    for (tx, ty) in [(88, 420), (108, 412), (128, 420)]:
        circle(tx, ty, 9, PINK)
    # ears (inside the helmet)
    polygon([(242, 302), (266, 210), (338, 244)], ORANGE)
    polygon([(266, 284), (282, 234), (322, 252)], PINK)
    polygon([(488, 302), (464, 210), (392, 244)], ORANGE)
    polygon([(464, 284), (448, 234), (408, 252)], PINK)
    # head
    ellipse(365, 372, 152, 132, ORANGE)
    ellipse(365, 340, 152, 104, (244, 156, 70))
    # white blaze + muzzle
    ellipse(365, 430, 104, 82, FUR_CREAM)
    polygon([(338, 268), (392, 268), (380, 392), (350, 392)], FUR_CREAM)
    ellipse(365, 452, 76, 54, WHITE)
    # cheeks
    ellipse(262, 438, 34, 22, PINK, 0.75)
    ellipse(468, 438, 34, 22, PINK, 0.75)
    # delighted wide eyes
    for ex in (300, 430):
        ellipse(ex, 368, 27, 34, WHITE)
        circle(ex + 6, 374, 17, INK)
        circle(ex + 12, 364, 6, WHITE)
        circle(ex - 2, 384, 3.5, WHITE)
    arc(300, 330, 34, math.radians(205), math.radians(330), 9, ORANGE_D)
    arc(430, 330, 34, math.radians(210), math.radians(335), 9, ORANGE_D)
    # nose + open slurping mouth + tongue
    ellipse(365, 424, 30, 21, INK)
    ellipse(355, 417, 10, 6, WHITE, 0.55)
    ellipse(365, 478, 46, 34, (140, 44, 52))
    ellipse(365, 494, 32, 20, (250, 120, 140))
    stroke(bezier((365, 500), (360, 522), (344, 530), (330, 524)), 8, (240, 96, 124))
    # helmet with visor OPEN on the cup side: glass arcs wrap back/top/bottom,
    # the front sector (toward the ramen) is open so the noodle reaches the mouth
    pie = [(365, 360)] + [(365 + 196 * math.cos(math.radians(95 + 190 * i / 40)),
                           360 + 196 * math.sin(math.radians(95 + 190 * i / 40)))
                          for i in range(41)]
    polygon(pie, (170, 225, 245), 0.10)
    arc(365, 360, 204, math.radians(95), math.radians(285), 5, TEAL_D, 0.6)
    arc(365, 360, 196, math.radians(95), math.radians(285), 16, (240, 248, 250), 0.98)
    arc(365, 360, 184, math.radians(95), math.radians(285), 6, TEAL_L, 0.9)
    arc(365, 360, 166, math.radians(140), math.radians(205), 22, WHITE, 0.5)
    arc(365, 360, 166, math.radians(240), math.radians(272), 13, WHITE, 0.35)
    # hinge knobs at the two ends of the open visor
    for deg in (95, 285):
        hx = 365 + 196 * math.cos(math.radians(deg))
        hy = 360 + 196 * math.sin(math.radians(deg))
        circle(hx, hy, 17, TEAL_D)
        circle(hx, hy, 10, TEAL_L)
        circle(hx - 3, hy - 3, 3.5, WHITE, 0.9)
    # helmet collar: a slim ring tucked under the chin, clear of the mouth
    rot_ellipse(365, 552, 88, 20, 0, TEAL)
    rot_ellipse(365, 547, 88, 16, 0, TEAL_L)


def draw_ramen():
    # cup floats tipped 32 deg in zero-g, lifted well off the floor:
    # local cup coords (rim y=-135, base y=135) rotated about (780, 685)
    ca, sa = math.cos(math.radians(-32)), math.sin(math.radians(-32))

    def rp(x, y):
        dx, dy = x * 0.92, y * 0.92
        return (780 + dx * ca - dy * sa, 685 + dx * sa + dy * ca)

    def rpoly(pts, color, alpha=1.0):
        polygon([rp(x, y) for (x, y) in pts], color, alpha)

    # cup body, big in the right foreground, base corner ~y850, far above
    # the floor band: it is drifting, not standing on anything
    rpoly([(-155, -135), (155, -135), (108, 135), (-108, 135)], (255, 250, 240))
    rpoly([(-155, -135), (155, -135), (139, -45), (-139, -45)], RED)
    rpoly([(-139, -45), (139, -45), (127, 25), (-127, 25)], (255, 170, 60))
    rpoly([(-127, 25), (127, 25), (108, 135), (-108, 135)], (255, 246, 228))
    rpoly([(95, -135), (155, -135), (108, 135), (62, 135)], TEAL_D, 0.10)
    # label emblem (no words): noodle swirl in a badge
    exx, eyy = rp(0, 82)
    circle(exx, eyy, 38, TEAL)
    circle(exx, eyy, 30, (255, 244, 214))
    arc(exx, eyy, 19, 0, math.radians(300), 8, GOLD_D)
    arc(exx, eyy, 9, math.radians(120), math.radians(460), 7, ORANGE)
    # rim opening tilted with the cup; the soup surface stays near-level
    # (only -10 deg) and sits low on the tipped side, toppings near the rim,
    # so the broth reads as liquid about to slosh, not a solid disc
    bx, by = rp(0, -135)
    rot_ellipse(bx, by, 146, 42, -32, (255, 255, 255))
    rot_ellipse(bx, by, 132, 34, -32, (255, 226, 190))
    rot_ellipse(742, 622, 120, 31, -10, (246, 176, 84))
    rot_ellipse(742, 619, 104, 25, -10, (252, 200, 106))
    # noodle squiggles on the near-level surface + toppings near the rim
    for (sx, sy, ln) in [(672, 612, 120), (684, 630, 104), (700, 644, 76)]:
        pts = [(sx + ln * i / 24, sy + 5 * math.sin(i * 1.4)) for i in range(25)]
        stroke(pts, 8, GOLD)
    circle(688, 606, 16, (255, 255, 255))              # egg at the low rim
    circle(688, 606, 8.5, (255, 170, 40))
    circle(812, 612, 14, (120, 200, 110))              # greens
    circle(796, 626, 10, (92, 180, 92))
    rot_ellipse(770, 602, 24, 11, -14, PINK)           # narutomaki-ish slice
    circle(770, 602, 5.5, RED)
    # steam: thin curling wisps drifting sideways off the soup, never
    # stiff vertical straws
    for (p0, p1, p2, p3) in [
            ((762, 592), (828, 574), (792, 530), (858, 508)),
            ((706, 598), (764, 580), (730, 540), (794, 522)),
            ((812, 600), (870, 590), (846, 550), (900, 538))]:
        wisp = bezier(p0, p1, p2, p3)
        stroke([(x + 3, y + 3) for (x, y) in wisp], 8, TEAL, 0.18)
        stroke(wisp, 6.5, WHITE, 0.55)
        stroke(wisp, 3, WHITE, 0.7)
    # right front arm emerging from the SHOULDER (body's upper-right edge,
    # clear of the chest panel), reaching out to grip the chopsticks
    arm = bezier((495, 552), (545, 540), (575, 532), (600, 528))
    stroke(arm, 68, (122, 152, 165))
    stroke(arm, 56, SUIT)
    arc(548, 538, 30, math.radians(-70), math.radians(80), 10, ORANGE, 0.9)
    # paw palm first, then both chopsticks passing through the paw centre
    # (606, 525), fanning to two tips in the soup at clearly separate spots
    circle(606, 525, 37, ORANGE)
    circle(606, 536, 24, FUR_CREAM)
    stroke([(557, 432), (606, 525), (655, 618)], 14, (140, 88, 46))
    stroke([(512, 420), (606, 525), (700, 630)], 14, (176, 116, 64))
    # fingers/toes wrap OVER the sticks: elongated finger bumps drawn in
    # front of both sticks, pink pads on top
    for (fx, fy, rot) in [(586, 508, 28), (610, 500, 12), (634, 512, -6),
                          (592, 548, 30), (618, 552, 14)]:
        rot_ellipse(fx, fy, 14, 23, rot, ORANGE_D)
        rot_ellipse(fx, fy, 12, 21, rot, ORANGE)
        circle(fx, fy - 6, 6.5, PINK)
    # main noodle: soft strand, thicker at the cup and tapering toward the
    # mouth, one gentle wobble along its length and a sagging droop just
    # before it rises INSIDE the open mouth. Its soup entry (765, 638) is
    # well clear of both chopstick tips (655, 618) and (700, 630).
    rot_ellipse(765, 638, 25, 8, -10, GOLD_D)
    rot_ellipse(765, 638, 17, 5, -10, (252, 200, 106))
    strand = bezier((765, 638), (724, 508), (656, 452), (578, 460))
    strand += bezier((578, 460), (512, 466), (472, 492), (438, 514))[1:]
    strand += bezier((438, 514), (416, 526), (398, 506), (380, 488))[1:]
    strand = [(x, y + 6 * math.sin(i * 0.16) * (1 - i / len(strand)))
              for i, (x, y) in enumerate(strand)]
    for i in range(len(strand) - 1):
        t = i / (len(strand) - 2)
        stroke([strand[i], strand[i + 1]], 20 - 9 * t, GOLD_D)
    for i in range(len(strand) - 1):
        t = i / (len(strand) - 2)
        stroke([strand[i], strand[i + 1]], 13 - 6 * t, GOLD)
    for i in range(len(strand) - 1):
        t = i / (len(strand) - 2)
        stroke([(strand[i][0] - 2, strand[i][1] - 3),
                (strand[i + 1][0] - 2, strand[i + 1][1] - 3)],
               4.5 - 2 * t, (255, 232, 160))
    # lower lip + tongue redrawn over the strand end: the noodle visibly
    # enters the mouth and disappears behind the tongue, not beside it
    ellipse(365, 502, 38, 18, (140, 44, 52))
    ellipse(365, 498, 28, 15, (250, 120, 140))
    stroke(bezier((365, 506), (360, 526), (344, 534), (330, 528)), 8, (240, 96, 124))
    # escaping strand: thinner than the main strand, an OPEN wave with
    # loose bends up the right side, ending in a free tapered tip pointing
    # outward (north-east) — no closed hook or curl-back at the end
    esc = bezier((832, 602), (888, 562), (852, 512), (894, 472))
    esc += bezier((894, 472), (932, 436), (884, 402), (914, 362))[1:]
    esc += bezier((914, 362), (934, 336), (954, 326), (974, 320))[1:]
    for i in range(len(esc) - 1):
        t = i / (len(esc) - 2)
        stroke([esc[i], esc[i + 1]], 9 - 5.5 * t, GOLD_D)
    for i in range(len(esc) - 1):
        t = i / (len(esc) - 2)
        stroke([esc[i], esc[i + 1]], 5.5 - 3.5 * t, GOLD)
    # stray toppings drifting free + broth droplets
    rot_ellipse(652, 418, 22, 16, 24, WHITE)           # escaped egg half
    circle(656, 416, 9, (255, 170, 40))
    rot_ellipse(592, 338, 21, 12, -30, PINK)           # narutomaki slice
    arc(592, 338, 7, 0, math.radians(320), 5, RED)
    circle(950, 622, 12, (120, 200, 110))              # green onion ring
    circle(950, 622, 6, (214, 244, 200))
    for (dx, dy, dr) in [(468, 402, 9), (700, 430, 8), (884, 664, 10),
                         (238, 430, 9), (660, 700, 9)]:
        circle(dx, dy, dr, (255, 206, 110), 0.95)
        circle(dx - dr * 0.35, dy - dr * 0.35, dr * 0.32, WHITE, 0.9)


def render():
    draw_cabin()
    draw_window()
    draw_corgi()
    draw_ramen()
    # downsample 2x2 -> 1024x1024
    out = bytearray(1024 * 1024 * 3)
    src = buf
    for y in range(1024):
        r0 = (2 * y) * W * 3
        r1 = (2 * y + 1) * W * 3
        o = y * 1024 * 3
        for x in range(1024):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            out[o] = (src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3]) >> 2
            out[o + 1] = (src[i0 + 1] + src[i0 + 4] + src[i1 + 1] + src[i1 + 4]) >> 2
            out[o + 2] = (src[i0 + 2] + src[i0 + 5] + src[i1 + 2] + src[i1 + 5]) >> 2
            o += 3
    raw = bytearray()
    stride = 1024 * 3
    for y in range(1024):
        raw.append(0)
        raw += out[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", 1024, 1024, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
           + chunk(b"IEND", b""))
    if os.path.isdir("/output"):
        path = "/output/entry.png"
    else:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "entry.png")
    with open(path, "wb") as fh:
        fh.write(png)
    try:
        os.chmod(path, 0o644)
    except OSError:
        pass


if __name__ == "__main__":
    render()
