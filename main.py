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
    # drifting spoon, left
    stroke(bezier((96, 560), (120, 620), (104, 680), (132, 730)), 13, (176, 190, 198))
    rot_ellipse(92, 536, 30, 42, -18, (205, 218, 226))
    rot_ellipse(92, 536, 19, 30, -18, (160, 178, 190))
    # sauce packet drifting top centre
    polygon([(428, 66), (504, 48), (520, 122), (444, 140)], RED)
    polygon([(428, 66), (504, 48), (510, 78), (436, 96)], (255, 120, 92))
    circle(474, 104, 17, GOLD)
    circle(474, 104, 9, (255, 226, 140))


def draw_window():
    global clip
    cx, cy, r_out, r_in = 712, 330, 248, 212
    circle(cx, cy, r_out + 14, TEAL_D, 0.35)          # soft halo shadow
    circle(cx, cy, r_out, (240, 244, 244))            # rim
    circle(cx, cy, r_out - 16, TEAL)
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
    # continents: clustered blobs so the landmasses read irregular, not oval
    for (gx, gy, grx, gry, rot) in [
            (656, 316, 62, 38, -24), (700, 344, 40, 30, 10), (688, 404, 38, 58, 18),
            (716, 452, 30, 34, -8), (812, 298, 52, 34, 14), (852, 336, 34, 28, -20),
            (838, 410, 44, 54, -12), (800, 462, 36, 30, 16), (742, 498, 58, 28, 6),
            (622, 446, 34, 26, 30), (640, 486, 26, 20, -14)]:
        rot_ellipse(gx, gy, grx, gry, rot, (74, 184, 96))
        rot_ellipse(gx - 7, gy - 7, grx * 0.6, gry * 0.58, rot, (112, 210, 118))
    # cloud swirls: slim curved streaks, translucent
    for (gx, gy, grx, gry, rot) in [
            (676, 362, 74, 12, -16), (788, 356, 66, 11, 10),
            (716, 452, 78, 12, -6), (820, 474, 50, 10, 18),
            (654, 288, 46, 9, -22), (756, 306, 52, 10, 4)]:
        rot_ellipse(gx, gy, grx, gry, rot, WHITE, 0.72)
    ellipse(ex - 62, ey - 74, 66, 34, WHITE, 0.35)    # specular sheen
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
    # soft shadow blob on the wall/floor behind
    ellipse(360, 872, 250, 46, TEAL_D, 0.28)
    # backpack hint
    rounded_rect(478, 520, 118, 220, 34, (196, 210, 218))
    rounded_rect(496, 546, 82, 70, 16, TEAL)
    circle(537, 660, 17, RED)
    circle(537, 706, 12, GOLD)
    # tail stub
    rot_ellipse(168, 690, 52, 36, -30, ORANGE)
    rot_ellipse(150, 676, 30, 20, -30, FUR_CREAM)
    # hind legs kicking (suit legs + boots)
    stroke(bezier((300, 740), (250, 800), (214, 822), (178, 858)), 62, SUIT)
    stroke(bezier((300, 740), (250, 800), (214, 822), (178, 858)), 62, SUIT_SH, 0.0)
    rot_ellipse(162, 872, 52, 34, 28, ORANGE)          # boot
    rot_ellipse(146, 884, 40, 20, 28, ORANGE_D)
    stroke(bezier((452, 752), (492, 812), (488, 850), (520, 892)), 62, SUIT)
    rot_ellipse(538, 900, 52, 34, -24, ORANGE)
    rot_ellipse(556, 912, 40, 20, -24, ORANGE_D)
    # body in the tiny suit, tilted as it floats
    rot_ellipse(368, 640, 196, 158, -14, SUIT_SH)
    rot_ellipse(360, 628, 196, 158, -14, SUIT)
    rot_ellipse(338, 676, 128, 100, -14, FUR_CREAM)    # belly panel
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
    # left arm paddling
    stroke(bezier((238, 580), (168, 560), (128, 512), (112, 452)), 56, SUIT)
    circle(108, 438, 38, ORANGE)                       # paw
    circle(108, 438, 24, FUR_CREAM)
    for (tx, ty) in [(88, 420), (108, 412), (128, 420)]:
        circle(tx, ty, 9, PINK)
    # ears (inside the helmet)
    polygon([(238, 300), (258, 192), (338, 238)], ORANGE)
    polygon([(262, 282), (276, 220), (322, 246)], PINK)
    polygon([(492, 300), (472, 192), (392, 238)], ORANGE)
    polygon([(468, 282), (454, 220), (408, 246)], PINK)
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
    # helmet bubble over the head
    circle(365, 360, 196, (170, 225, 245), 0.16)
    ring(365, 360, 196, 13, (240, 248, 250), 0.95)
    ring(365, 360, 184, 5, TEAL_L, 0.8)
    arc(365, 360, 168, math.radians(128), math.radians(196), 22, WHITE, 0.5)
    arc(365, 360, 168, math.radians(300), math.radians(338), 13, WHITE, 0.35)
    # helmet collar: a slim ring tucked under the chin, clear of the mouth
    rot_ellipse(365, 552, 88, 20, 0, TEAL)
    rot_ellipse(365, 547, 88, 16, 0, TEAL_L)


def draw_ramen():
    # right arm reaching to the cup (drawn before cup so paw tucks behind rim)
    stroke(bezier((500, 620), (566, 648), (606, 676), (642, 716)), 56, SUIT)
    # cup body, big in the right foreground
    polygon([(618, 700), (918, 700), (878, 972), (658, 972)], (255, 250, 240))
    polygon([(618, 700), (918, 700), (906, 788), (630, 788)], RED)
    polygon([(630, 788), (906, 788), (898, 844), (638, 844)], (255, 170, 60))
    polygon([(638, 844), (898, 844), (878, 972), (658, 972)], (255, 246, 228))
    # label emblem (no words): noodle swirl in a badge
    circle(768, 906, 40, TEAL)
    circle(768, 906, 32, (255, 244, 214))
    arc(768, 906, 20, 0, math.radians(300), 8, GOLD_D)
    arc(768, 906, 10, math.radians(120), math.radians(460), 7, ORANGE)
    # cup shading + rim + broth surface
    polygon([(618, 700), (676, 700), (690, 972), (658, 972)], (0, 0, 0), 0.0)
    ellipse(768, 700, 156, 44, (255, 255, 255))
    ellipse(768, 700, 140, 36, (246, 176, 84))
    ellipse(768, 698, 124, 30, (252, 200, 106))
    # noodle squiggles on the surface + toppings
    for (sx, sy, ln) in [(676, 694, 70), (716, 712, 96), (780, 690, 78), (700, 682, 60)]:
        pts = [(sx + ln * i / 24, sy + 6 * math.sin(i * 1.4)) for i in range(25)]
        stroke(pts, 8, GOLD)
    circle(700, 706, 17, (255, 255, 255))              # egg
    circle(700, 706, 9, (255, 170, 40))
    circle(842, 700, 15, (120, 200, 110))              # greens
    circle(826, 714, 11, (92, 180, 92))
    rot_ellipse(792, 714, 26, 12, -14, PINK)           # narutomaki-ish slice
    circle(792, 714, 6, RED)
    # paw steadying the cup
    circle(640, 742, 40, ORANGE)
    circle(640, 742, 25, FUR_CREAM)
    for (tx, ty) in [(618, 722), (640, 714), (662, 722)]:
        circle(tx, ty, 9, PINK)
    # steam curls
    for (sx, ph) in [(700, 0.0), (768, 1.6), (836, 3.1)]:
        pts = [(sx + 22 * math.sin(ph + i * 0.32), 664 - i * 7.5) for i in range(22)]
        stroke(pts, 13, WHITE, 0.55)
    # chopsticks from a second paw grip to the cup
    stroke([(560, 560), (742, 676)], 13, (150, 96, 52))
    stroke([(584, 540), (772, 664)], 13, (176, 116, 64))
    circle(566, 552, 36, ORANGE)                       # gripping paw
    circle(566, 552, 22, FUR_CREAM)
    # the escaping noodle: spiral from cup up to the mouth
    pts = []
    for i in range(121):
        t = i / 120
        # spine from cup (742,676) to mouth (392,470), bulging upward
        x = 742 + (388 - 742) * t
        y = 676 + (476 - 676) * t - 150 * math.sin(math.pi * t)
        # zero-gravity spiral wobble, widest mid-flight
        amp = 42 * math.sin(math.pi * t)
        x += amp * math.cos(t * math.pi * 4.4)
        y += amp * 0.72 * math.sin(t * math.pi * 4.4)
        pts.append((x, y))
    stroke(pts, 21, GOLD_D)
    stroke(pts, 14, GOLD)
    stroke([(x - 2, y - 3) for (x, y) in pts], 5, (255, 232, 160))
    # stray noodle loop drifting away + droplets
    loop = [(140 + 44 * math.cos(a), 318 + 34 * math.sin(a) + 8 * math.sin(2 * a))
            for a in [i * math.pi / 28 for i in range(57)]]
    stroke(loop, 13, GOLD_D)
    stroke(loop, 8, GOLD)
    for (dx, dy, dr) in [(612, 430, 13), (660, 500, 10), (520, 392, 9),
                         (700, 590, 11), (470, 330, 8), (238, 430, 9)]:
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
    os.chmod(path, 0o644)


if __name__ == "__main__":
    render()
