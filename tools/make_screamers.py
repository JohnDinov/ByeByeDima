#!/usr/bin/env python3
"""Generate the ByeByeDima screamer pack (12 images + 12 synthesized WAV screams).

Outputs:
  ByeByeDima_PC/assets/screamers/<id>.png   (1024x1024 RGB)
  ByeByeDima_PC/assets/screamers/<id>.wav   (44.1 kHz mono 16-bit)
  ByeByeDima_Mobile/app/src/main/res/drawable-nodpi/screamer_<id>.png  (360x360 thumbs)

Everything is generated procedurally (PIL + stdlib wave/math/random): no external
images, sounds or copyrighted assets.
"""

from __future__ import annotations

import math
import random
import struct
import wave
from array import array
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
PC_OUT = ROOT / "ByeByeDima_PC" / "assets" / "screamers"
ANDROID_OUT = ROOT / "ByeByeDima_Mobile" / "app" / "src" / "main" / "res" / "drawable-nodpi"
S = 1024

SCREAMERS = [
    ("red_eyes", "Красные глаза", 3.4),
    ("grin", "Улыбка", 3.6),
    ("skull", "Череп", 3.2),
    ("ghost", "Призрак", 3.8),
    ("doll", "Кукла", 3.5),
    ("clown", "Клоун", 3.3),
    ("static", "Помехи", 2.9),
    ("maw", "Пасть", 3.7),
    ("shadow", "Тень", 4.0),
    ("glitch", "Глитч", 2.8),
    ("banshee", "Банши", 4.1),
    ("abyss", "Бездна", 3.9),
]

IVORY = (236, 228, 208)
BONE = (212, 202, 178)
INK = (5, 6, 10)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def canvas(bg=INK) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGBA", (S, S), bg + (255,))
    return img, ImageDraw.Draw(img, "RGBA")


def radial_bg(inner, outer=(3, 4, 7), center=(0.5, 0.46), radius=0.78, power=1.6) -> Image.Image:
    small = Image.new("RGB", (96, 96))
    px = small.load()
    cx, cy, r = center[0] * 95, center[1] * 95, radius * 95
    for y in range(96):
        for x in range(96):
            d = min(1.0, math.hypot(x - cx, y - cy) / r)
            t = d ** power
            px[x, y] = tuple(int(inner[i] + (outer[i] - inner[i]) * t) for i in range(3))
    return small.resize((S, S), Image.BICUBIC).convert("RGBA")


def add_glow(img: Image.Image, draw_fn, blur: float, alpha: float = 1.0) -> None:
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(layer, "RGBA"))
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    if alpha < 1.0:
        a = layer.getchannel("A").point(lambda v: int(v * alpha))
        layer.putalpha(a)
    img.alpha_composite(layer)


def grain(img: Image.Image, sigma: float = 34, alpha: float = 0.11, seed: int = 1) -> None:
    rnd = random.Random(seed)
    noise = Image.effect_noise((S, S), sigma).convert("RGB")
    noise = ImageEnhance.Contrast(noise).enhance(1.4)
    noise_rgba = noise.convert("RGBA")
    noise_rgba.putalpha(int(255 * alpha))
    img.alpha_composite(noise_rgba)


def vignette(img: Image.Image, strength: int = 190) -> None:
    small = Image.new("L", (64, 64), 0)
    px = small.load()
    for y in range(64):
        for x in range(64):
            dx = (x / 63.0 - 0.5) * 2.0
            dy = (y / 63.0 - 0.5) * 2.0
            d = math.hypot(dx, dy)
            px[x, y] = int(max(0.0, min(1.0, (d - 0.45) * 1.9)) * strength)
    mask = small.resize((S, S), Image.BICUBIC)
    dark = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    dark.putalpha(mask)
    img.alpha_composite(dark)


def scanlines(img: Image.Image, step: int = 4, alpha: int = 46) -> None:
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for y in range(0, S, step):
        d.line([(0, y), (S, y)], fill=(0, 0, 0, alpha), width=1)
    img.alpha_composite(layer)


def glow_ellipse(img: Image.Image, box, color, blur: float = 32, alpha: float = 0.8) -> None:
    add_glow(img, lambda d: d.ellipse(box, fill=color + (255,)), blur, alpha)


def eye(img: Image.Image, cx: float, cy: float, w: float, h: float, iris, pupil=(8, 4, 4),
        glow=None, slit: bool = False, socket_dark: bool = True) -> None:
    """Almond-ish creepy eye with glow + iris."""
    if glow:
        glow_ellipse(img, [cx - w * 0.85, cy - h * 1.5, cx + w * 0.85, cy + h * 1.5], glow, blur=max(12, int(w * 0.28)), alpha=0.85)
    d = ImageDraw.Draw(img, "RGBA")
    if socket_dark:
        d.ellipse([cx - w * 0.62, cy - h * 0.85, cx + w * 0.62, cy + h * 0.85], fill=(4, 4, 6, 235))
    d.ellipse([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], fill=(12, 8, 9, 255), outline=(44, 22, 22, 255), width=max(2, int(w * 0.02)))
    ir = h * 0.46
    d.ellipse([cx - ir, cy - ir, cx + ir, cy + ir], fill=iris + (255,))
    d.ellipse([cx - ir * 0.68, cy - ir * 0.68, cx + ir * 0.68, cy + ir * 0.68], fill=tuple(min(255, c + 55) for c in iris) + (255,))
    if slit:
        d.ellipse([cx - ir * 0.14, cy - ir * 0.78, cx + ir * 0.14, cy + ir * 0.78], fill=pupil + (255,))
    else:
        d.ellipse([cx - ir * 0.42, cy - ir * 0.42, cx + ir * 0.42, cy + ir * 0.42], fill=pupil + (255,))
    # glint
    d.ellipse([cx - ir * 0.36, cy - ir * 0.48, cx - ir * 0.06, cy - ir * 0.18], fill=(255, 250, 240, 235))
    # blood vessels
    rnd = random.Random(int(cx * 13 + cy * 7))
    for _ in range(6):
        a = rnd.uniform(-0.9, 0.9)
        p0 = (cx + math.cos(a) * w * 0.48, cy + math.sin(a) * h * 0.42)
        p1 = (cx + math.cos(a) * w * 0.25, cy + math.sin(a) * h * 0.22)
        d.line([p0, ((p0[0] + p1[0]) / 2 + rnd.uniform(-10, 10), (p0[1] + p1[1]) / 2 + rnd.uniform(-8, 8)), p1],
               fill=(150, 22, 22, 190), width=2)


def cracks(d: ImageDraw.ImageDraw, points_list, fill=(16, 12, 12, 230), width=4) -> None:
    for pts in points_list:
        d.line(pts, fill=fill, width=width, joint="curve")
        for (x, y) in pts[1:-1:2]:
            d.line([(x, y), (x + random.randint(-22, 22), y + random.randint(10, 28))], fill=fill, width=max(2, width - 2))


# ---------------------------------------------------------------------------
# 12 screamers
# ---------------------------------------------------------------------------

def s_red_eyes() -> Image.Image:
    img = radial_bg((22, 26, 36), (2, 3, 6), center=(0.5, 0.45), radius=0.72, power=1.4)
    d = ImageDraw.Draw(img, "RGBA")
    # shoulders / head silhouette
    d.rounded_rectangle([180, 690, 844, 1120], radius=190, fill=(7, 9, 15, 255))
    d.ellipse([300, 170, 724, 710], fill=(8, 10, 16, 255), outline=(27, 31, 42, 255), width=7)
    # subtle face shading
    add_glow(img, lambda g: g.ellipse([362, 350, 662, 600], fill=(34, 38, 52, 120)), 55, 0.8)
    # eyes
    for cx in (424, 600):
        glow_ellipse(img, [cx - 115, 340, cx + 115, 565], (255, 34, 24), blur=46, alpha=0.9)
        d = ImageDraw.Draw(img, "RGBA")
        d.ellipse([cx - 76, 380, cx + 76, 490], fill=(2, 2, 4, 255), outline=(50, 14, 14, 255), width=4)
        eye(img, cx, 436, 118, 78, (255, 42, 28), pupil=(6, 2, 2), glow=(255, 30, 22))
        # red veins radiating from socket
        rnd = random.Random(cx)
        for _ in range(9):
            a = rnd.uniform(0, math.tau)
            r0 = rnd.uniform(66, 86)
            r1 = r0 + rnd.uniform(28, 85)
            d = ImageDraw.Draw(img, "RGBA")
            d.line([(cx + math.cos(a) * r0, 436 + math.sin(a) * r0 * 0.8),
                    (cx + math.cos(a) * r1, 436 + math.sin(a) * r1 * 0.8)], fill=(160, 24, 24, 150), width=2)
    # jagged red smile
    d = ImageDraw.Draw(img, "RGBA")
    d.arc([374, 520, 650, 690], 28, 152, fill=(120, 14, 14, 230), width=10)
    for i in range(11):
        x = 398 + i * 22
        yy = 604 + int(30 * math.sin((i / 10) * math.pi))
        d.polygon([(x - 8, yy - 6), (x + 8, yy - 6), (x + random.randint(-2, 2), yy + 26 + (i % 2) * 12)], fill=(230, 214, 190, 225))
    grain(img, 30, 0.12, 11)
    vignette(img, 205)
    return img


def s_grin() -> Image.Image:
    img = radial_bg((46, 52, 62), (4, 5, 8), center=(0.5, 0.42), radius=0.75, power=1.3)
    d = ImageDraw.Draw(img, "RGBA")
    # giant close-up lower face
    d.ellipse([90, -80, 934, 1050], fill=(88, 92, 98, 255))
    add_glow(img, lambda g: g.ellipse([170, 250, 854, 1000], fill=(18, 20, 24, 210)), 90, 0.9)
    d = ImageDraw.Draw(img, "RGBA")
    # nose shadow + nostrils
    d.polygon([(512, 470), (430, 690), (512, 720), (594, 690)], fill=(30, 32, 36, 170))
    d.ellipse([446, 668, 492, 702], fill=(5, 5, 7, 230))
    d.ellipse([532, 668, 578, 702], fill=(5, 5, 7, 230))
    # tiny glowing eyes at top
    for cx in (300, 724):
        glow_ellipse(img, [cx - 60, 130, cx + 60, 270], (255, 240, 220), blur=28, alpha=0.75)
        eye(img, cx, 210, 96, 52, (250, 242, 230), pupil=(8, 6, 6), glow=None)
    # huge grin
    d = ImageDraw.Draw(img, "RGBA")
    def up_y(x):
        t = max(-1.0, min(1.0, (x - 512) / 382.0))
        return 560 + 130 * (1 - t * t)
    def low_y(x):
        t = max(-1.0, min(1.0, (x - 512) / 382.0))
        return 560 + 345 * ((1 - t * t) ** 0.72)
    add_glow(img, lambda g: g.polygon([(120, 560), (180, 900), (512, 990), (844, 900), (904, 560)], fill=(180, 18, 22, 130)), 36, 0.8)
    # mouth interior
    pts_up = [(x, up_y(x)) for x in range(130, 895, 12)]
    pts_low = [(x, low_y(x)) for x in range(890, 130, -12)]
    d.polygon(pts_up + pts_low, fill=(12, 3, 5, 255))
    # dark red lips
    d.line(pts_up, fill=(92, 14, 18, 255), width=18, joint="curve")
    d.line(pts_low, fill=(78, 10, 14, 255), width=22, joint="curve")
    # upper teeth
    n = 18
    for i in range(n):
        x0 = 150 + i * (724 / n)
        x1 = x0 + 724 / n
        xm = (x0 + x1) / 2
        yb = up_y(xm) - 6
        length = 58 + random.Random(100 + i).randint(0, 52)
        d.polygon([(x0 + 3, up_y(x0) - 8), (x1 - 3, up_y(x1) - 8), (xm, yb + length)], fill=BONE + (255,), outline=(60, 50, 40, 255))
    # lower teeth
    for i in range(16):
        x0 = 172 + i * (680 / 16)
        x1 = x0 + 680 / 16
        xm = (x0 + x1) / 2
        yb = low_y(xm) + 10
        length = 46 + random.Random(200 + i).randint(0, 46)
        d.polygon([(x0 + 4, low_y(x0) + 8), (x1 - 4, low_y(x1) + 8), (xm + random.randint(-6, 6), yb - length)], fill=(198, 186, 160, 255), outline=(60, 50, 40, 255))
    # vertical crack in teeth + dark gap
    d.line([(512, up_y(512) + 26), (512, up_y(512) + 108)], fill=(18, 8, 8, 255), width=10)
    grain(img, 38, 0.13, 22)
    vignette(img, 200)
    return img


def s_skull() -> Image.Image:
    img = radial_bg((18, 26, 30), (2, 3, 5), center=(0.5, 0.44), radius=0.72, power=1.5)
    d = ImageDraw.Draw(img, "RGBA")
    # cold rim glow behind skull
    glow_ellipse(img, [230, 90, 794, 760], (70, 120, 130), blur=70, alpha=0.32)
    d = ImageDraw.Draw(img, "RGBA")
    # cranium + jaw
    d.ellipse([210, 100, 814, 720], fill=(196, 188, 168, 255))
    d.rounded_rectangle([330, 560, 694, 880], radius=70, fill=(176, 168, 150, 255))
    # shading
    add_glow(img, lambda g: g.ellipse([270, 540, 754, 920], fill=(28, 24, 22, 150)), 60, 0.75)
    d = ImageDraw.Draw(img, "RGBA")
    for cx in (-1, 1):
        d.ellipse([512 + cx * 110 - 135, 300, 512 + cx * 110 + 135, 640], fill=(20, 22, 24, 90))
    # cheekbones
    d.polygon([(242, 540), (338, 620), (336, 760), (255, 690)], fill=(186, 178, 158, 255))
    d.polygon([(782, 540), (686, 620), (688, 760), (769, 690)], fill=(176, 168, 150, 255))
    # eye sockets
    for cx in (386, 638):
        d.ellipse([cx - 122, 352, cx + 122, 590], fill=(4, 5, 7, 255), outline=(92, 84, 72, 255), width=8)
        glow_ellipse(img, [cx - 36, 450, cx + 36, 522], (255, 46, 30), blur=26, alpha=0.9)
        eye(img, cx, 486, 60, 44, (255, 50, 32), pupil=(5, 2, 2), glow=(255, 40, 28))
    # nose cavity
    d = ImageDraw.Draw(img, "RGBA")
    d.polygon([(512, 540), (458, 668), (498, 660), (512, 700), (526, 660), (566, 668)], fill=(6, 7, 9, 255))
    # upper jaw & teeth
    d.rounded_rectangle([350, 730, 674, 880], radius=34, fill=(30, 26, 22, 255))
    for i in range(9):
        x0 = 360 + i * 34
        length = 92 if i != 6 else 44
        d.rounded_rectangle([x0, 716, x0 + 28, 716 + length], radius=10, fill=(208, 198, 172, 255), outline=(70, 60, 50, 255), width=3)
    # cracks on forehead
    cracks(d, [
        [(470, 128), (486, 210), (458, 270), (476, 316)],
        [(540, 136), (560, 190), (592, 224)],
        [(280, 330), (340, 370), (358, 420)],
    ], fill=(38, 34, 30, 230), width=5)
    grain(img, 36, 0.14, 33)
    vignette(img, 200)
    return img


def s_ghost() -> Image.Image:
    img = radial_bg((26, 44, 62), (2, 3, 6), center=(0.5, 0.42), radius=0.72, power=1.5)
    # wispy tail
    add_glow(img, lambda g: [
        g.polygon([(340, 620), (700, 620), (640, 980), (560, 900), (512, 1010), (460, 900), (380, 970)], fill=(176, 210, 228, 180)),
    ], 22, 0.8)
    d = ImageDraw.Draw(img, "RGBA")
    d.polygon([(352, 600), (694, 600), (634, 930), (550, 840), (512, 990), (470, 840), (392, 930)], fill=(188, 218, 232, 235))
    # face
    d.ellipse([300, 150, 734, 760], fill=(208, 230, 238, 255))
    add_glow(img, lambda g: [
        g.ellipse([392, 520, 632, 760], fill=(20, 36, 52, 150)),
        g.ellipse([330, 300, 704, 700], fill=(90, 118, 140, 90)),
    ], 36, 0.9)
    d = ImageDraw.Draw(img, "RGBA")
    # hollow eyes
    for cx in (420, 612):
        d.ellipse([cx - 84, 330, cx + 84, 520], fill=(3, 5, 9, 255))
        d.ellipse([cx - 68, 344, cx + 68, 506], outline=(88, 120, 140, 200), width=5)
        add_glow(img, lambda g, cx=cx: g.ellipse([cx - 10, 420, cx + 10, 440], fill=(230, 248, 255)), 8, 1.0)
        d = ImageDraw.Draw(img, "RGBA")
        d.ellipse([cx - 6, 422, cx + 6, 438], fill=(240, 252, 255, 255))
    # wailing mouth
    d.ellipse([438, 530, 592, 830], fill=(2, 4, 8, 255), outline=(112, 148, 168, 220), width=6)
    for i in range(7):
        x = 456 + i * 18
        d.polygon([(x, 548), (x + 13, 548), (x + 6, 590 + (i % 2) * 14)], fill=(206, 222, 230, 235))
    # face streaks / cracks
    for x, y0, y1 in ((372, 250, 330), (668, 250, 340), (512, 580, 790), (336, 430, 620), (700, 430, 600)):
        d.line([(x, y0), (x + random.randint(-14, 14), (y0 + y1) // 2), (x, y1)], fill=(60, 86, 104, 150), width=3)
    grain(img, 34, 0.13, 44)
    vignette(img, 195)
    return img


def s_doll() -> Image.Image:
    img = radial_bg((52, 22, 26), (4, 3, 5), center=(0.5, 0.45), radius=0.72, power=1.5)
    d = ImageDraw.Draw(img, "RGBA")
    # dark hair and pigtails
    d.ellipse([160, 40, 864, 880], fill=(20, 12, 12, 255))
    for cx in (150, 874):
        d.ellipse([cx - 118, 330, cx + 118, 640], fill=(24, 14, 14, 255), outline=(54, 32, 30, 255), width=5)
        d.ellipse([cx - 70, 390, cx + 70, 580], fill=(36, 20, 20, 255))
    # porcelain face
    d.ellipse([282, 150, 742, 830], fill=(228, 216, 198, 255))
    add_glow(img, lambda g: [
        g.ellipse([300, 660, 724, 870], fill=(36, 24, 24, 130)),
        g.ellipse([278, 180, 500, 800], fill=(255, 248, 236, 95)),
    ], 36, 0.9)
    d = ImageDraw.Draw(img, "RGBA")
    # rosy cheeks
    add_glow(img, lambda g: [g.ellipse([320, 540, 452, 660], fill=(176, 74, 82, 150)), g.ellipse([572, 540, 704, 660], fill=(176, 74, 82, 150))], 28, 0.8)
    d = ImageDraw.Draw(img, "RGBA")
    # black button eyes with red pinpoints
    for cx in (404, 620):
        d.ellipse([cx - 76, 360, cx + 76, 522], fill=(7, 6, 8, 255), outline=(66, 48, 44, 255), width=6)
        for ox, oy in ((-24, -24), (24, -24), (-24, 24), (24, 24)):
            d.ellipse([cx + ox - 9, 441 + oy - 9, cx + ox + 9, 441 + oy + 9], fill=(42, 32, 30, 255))
        glow_ellipse(img, [cx - 20, 421, cx + 20, 461], (255, 44, 34), blur=14, alpha=0.95)
        d = ImageDraw.Draw(img, "RGBA")
        d.ellipse([cx - 9, 432, cx + 9, 450], fill=(255, 60, 44, 255))
    # small nose
    d.arc([494, 500, 530, 560], 20, 160, fill=(112, 90, 84, 220), width=4)
    # stitched smile
    d.arc([380, 540, 644, 720], 22, 158, fill=(22, 14, 16, 255), width=9)
    for i in range(9):
        x = 402 + i * 28
        yy = 656 + int(26 * math.sin((i / 8) * math.pi))
        d.line([(x, yy - 20), (x + (6 if i % 2 else -6), yy + 20)], fill=(22, 14, 16, 255), width=6)
        d.ellipse([x - 6, yy - 26, x + 6, yy - 14], fill=(90, 22, 26, 255))
    # cracks
    cracks(d, [
        [(340, 200), (372, 300), (350, 380), (390, 430)],
        [(660, 470), (700, 560), (676, 640), (706, 700)],
        [(510, 160), (528, 230), (498, 290)],
        [(600, 720), (630, 780), (612, 828)],
    ], fill=(46, 34, 34, 235), width=5)
    grain(img, 34, 0.12, 55)
    vignette(img, 200)
    return img


def s_clown() -> Image.Image:
    img = radial_bg((48, 10, 14), (4, 2, 4), center=(0.5, 0.44), radius=0.72, power=1.4)
    d = ImageDraw.Draw(img, "RGBA")
    # hair tufts
    for cx in (174, 850):
        for dx, dy, r in ((-60, -30, 118), (20, -70, 126), (70, 20, 120), (-10, 70, 112), (40, 110, 96)):
            d.ellipse([cx + dx - r, 250 + dy - r, cx + dx + r, 250 + dy + r], fill=(98, 22, 18, 255), outline=(38, 8, 8, 255), width=5)
    # white face
    d.ellipse([240, 120, 784, 860], fill=(238, 232, 220, 255))
    add_glow(img, lambda g: [g.ellipse([260, 620, 764, 900], fill=(40, 28, 26, 140)), g.ellipse([500, 390, 560, 560], fill=(150, 140, 130, 90))], 38, 0.85)
    d = ImageDraw.Draw(img, "RGBA")
    # eye diamonds
    for cx in (398, 626):
        d.polygon([(cx, 330), (cx + 112, 448), (cx, 566), (cx - 112, 448)], fill=(16, 12, 16, 255), outline=(88, 20, 22, 255))
        glow_ellipse(img, [cx - 52, 398, cx + 52, 500], (255, 216, 70), blur=22, alpha=0.85)
        eye(img, cx, 448, 96, 62, (250, 196, 42), pupil=(8, 6, 4), glow=None)
    # red nose
    glow_ellipse(img, [454, 496, 570, 612], (255, 36, 30), blur=26, alpha=0.85)
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([462, 504, 562, 604], fill=(220, 32, 28, 255), outline=(88, 8, 10, 255), width=5)
    d.ellipse([482, 520, 508, 546], fill=(255, 150, 130, 230))
    # giant red smile
    d.polygon([(256, 626), (330, 760), (512, 818), (694, 760), (768, 626), (690, 704), (512, 746), (334, 704)], fill=(176, 20, 24, 255), outline=(72, 6, 8, 255))
    d.arc([256, 600, 768, 830], 18, 162, fill=(176, 20, 24, 255), width=34)
    d.arc([300, 650, 724, 800], 20, 160, fill=(12, 4, 6, 255), width=32)
    # yellow teeth
    for i in range(10):
        x = 332 + i * 37
        yy = 712 + int(22 * math.sin((i / 9) * math.pi))
        d.polygon([(x, yy), (x + 28, yy), (x + 14, yy + 56 + (i % 2) * 14)], fill=(220, 196, 126, 255), outline=(70, 52, 22, 255))
    # cheek crosses
    for cx in (330, 694):
        d.line([(cx - 26, 566), (cx + 26, 618)], fill=(190, 28, 32, 220), width=7)
        d.line([(cx + 26, 566), (cx - 26, 618)], fill=(190, 28, 32, 220), width=7)
    grain(img, 36, 0.12, 66)
    vignette(img, 200)
    return img


def s_static() -> Image.Image:
    noise = Image.effect_noise((S, S), 95).convert("L")
    noise = ImageEnhance.Contrast(noise).enhance(2.2)
    rnd = random.Random(77)
    arr = noise.load()
    # horizontal tear bands
    for band in range(0, S, 28):
        shift = rnd.choice([0, 0, 0, rnd.randint(-70, 70), rnd.randint(-160, 160)])
        if shift:
            row = noise.crop((0, band, S, min(S, band + 28)))
            noise.paste(ImageChops.offset(row, shift, 0), (0, band))
    img = Image.merge("RGB", (noise, noise, noise)).convert("RGBA")
    img = ImageEnhance.Brightness(img).enhance(0.72)
    d = ImageDraw.Draw(img, "RGBA")
    # dark face emerging from static
    d.ellipse([250, 130, 774, 820], fill=(4, 4, 6, 165))
    d.polygon([(330, 730), (694, 730), (770, 1024), (254, 1024)], fill=(4, 4, 6, 175))
    for cx in (416, 608):
        glow_ellipse(img, [cx - 78, 350, cx + 78, 560], (250, 250, 255), blur=30, alpha=0.85)
        d = ImageDraw.Draw(img, "RGBA")
        d.ellipse([cx - 44, 408, cx + 44, 486], fill=(248, 248, 250, 255))
        d.ellipse([cx - 13, 428, cx + 13, 468], fill=(6, 6, 8, 255))
    # wide white grin
    d.arc([364, 560, 660, 760], 22, 158, fill=(238, 238, 232, 255), width=22)
    for i in range(11):
        x = 392 + i * 22
        yy = 656 + int(34 * math.sin((i / 10) * math.pi))
        d.line([(x, yy - 16), (x, yy + 18)], fill=(10, 10, 12, 255), width=5)
    # colored glitch bars
    for _ in range(12):
        y = rnd.randint(0, S - 8)
        h = rnd.randint(3, 14)
        x0 = rnd.randint(0, 500)
        x1 = x0 + rnd.randint(160, 620)
        col = rnd.choice([(0, 220, 255, 150), (255, 24, 40, 150), (240, 240, 240, 130)])
        d.rectangle([x0, y, min(S, x1), y + h], fill=col)
    scanlines(img, 4, 60)
    grain(img, 50, 0.16, 77)
    vignette(img, 190)
    return img


def s_maw() -> Image.Image:
    img = radial_bg((92, 14, 16), (5, 2, 4), center=(0.5, 0.5), radius=0.68, power=1.5)
    d = ImageDraw.Draw(img, "RGBA")
    c = (512, 512)
    # fleshy outer ring
    for r, col in ((482, (92, 18, 22, 255)), (450, (58, 10, 14, 255)), (408, (20, 4, 7, 255)), (372, (4, 2, 4, 255))):
        d.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=col)
    # irregular outer teeth ring
    for i in range(30):
        a = math.tau * i / 30 + (0.04 if i % 2 else 0)
        r0 = 438 - (i % 3) * 12
        r1 = 190 + (i % 4) * 24
        half = 0.075
        p1 = (c[0] + math.cos(a - half) * r0, c[1] + math.sin(a - half) * r0)
        p2 = (c[0] + math.cos(a + half) * r0, c[1] + math.sin(a + half) * r0)
        tip = (c[0] + math.cos(a + 0.02) * r1, c[1] + math.sin(a + 0.02) * r1)
        col = (214, 202, 172, 255) if i % 2 == 0 else (188, 176, 148, 255)
        d.polygon([p1, p2, tip], fill=col, outline=(44, 30, 22, 255))
    # inner teeth ring (offset)
    for i in range(22):
        a = -math.tau * i / 22 - 0.1
        r0 = 372
        r1 = 292 + (i % 3) * 14
        half = 0.08
        p1 = (c[0] + math.cos(a - half) * r0, c[1] + math.sin(a - half) * r0)
        p2 = (c[0] + math.cos(a + half) * r0, c[1] + math.sin(a + half) * r0)
        tip = (c[0] + math.cos(a - 0.02) * r1, c[1] + math.sin(a - 0.02) * r1)
        d.polygon([p1, p2, tip], fill=(204, 190, 160, 255) if i % 2 else (226, 214, 186, 255), outline=(40, 26, 20, 255))
    # deep black throat
    add_glow(img, lambda g: g.ellipse([392, 392, 632, 632], fill=(0, 0, 0, 255)), 26, 0.95)
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([300, 300, 724, 724], fill=(2, 1, 3, 255))
    # wet highlights / saliva strands
    for _ in range(18):
        a = random.uniform(0, math.tau)
        r0 = random.uniform(210, 430)
        r1 = r0 - random.uniform(50, 140)
        d.line([(c[0] + math.cos(a) * r0, c[1] + math.sin(a) * r0), (c[0] + math.cos(a) * r1 + 8, c[1] + math.sin(a) * r1 + 14)],
               fill=(240, 238, 230, 85), width=2)
    grain(img, 40, 0.14, 88)
    vignette(img, 190)
    return img


def s_shadow() -> Image.Image:
    img = radial_bg((116, 134, 150), (6, 9, 14), center=(0.5, 0.42), radius=0.80, power=1.7)
    # fog
    add_glow(img, lambda g: [g.ellipse([80, 520, 720, 900], fill=(160, 176, 190, 80)), g.ellipse([340, 620, 980, 1000], fill=(130, 148, 164, 70))], 70, 0.9)
    d = ImageDraw.Draw(img, "RGBA")
    # tall silhouette
    d.ellipse([452, 110, 572, 250], fill=(2, 2, 4, 255))
    d.polygon([(446, 236), (578, 236), (668, 330), (706, 580), (600, 600), (570, 1010), (454, 1010), (424, 600), (318, 580), (356, 330)], fill=(2, 2, 4, 255))
    # elongated arms + fingers reaching out
    d.line([(342, 540), (210, 760), (160, 940)], fill=(2, 2, 4, 255), width=44, joint="curve")
    d.line([(682, 540), (814, 760), (864, 940)], fill=(2, 2, 4, 255), width=44, joint="curve")
    for bx, by, direction in ((160, 940, -1), (864, 940, 1)):
        for k in range(5):
            # fingers fan downwards/outwards like long claws
            fx = bx + (k - 2) * 34 + direction * (10 + abs(k - 2) * 12)
            fy = by + 150 + abs(k - 2) * 16
            d.line([(bx, by), (fx, fy)], fill=(2, 2, 4, 255), width=16)
            d.ellipse([fx - 10, fy - 10, fx + 10, fy + 10], fill=(2, 2, 4, 255))
    # glowing white slit eyes
    for cx in (488, 536):
        glow_ellipse(img, [cx - 24, 158, cx + 24, 205], (250, 250, 245), blur=12, alpha=0.95)
        d = ImageDraw.Draw(img, "RGBA")
        d.ellipse([cx - 16, 170, cx + 16, 190], fill=(250, 250, 245, 255))
        d.ellipse([cx - 4, 173, cx + 4, 187], fill=(4, 4, 6, 255))
    grain(img, 38, 0.14, 99)
    vignette(img, 190)
    return img


def s_glitch() -> Image.Image:
    img = radial_bg((64, 70, 78), (4, 5, 8), center=(0.5, 0.45), radius=0.72, power=1.4)
    d = ImageDraw.Draw(img, "RGBA")
    # pale face
    d.ellipse([278, 120, 746, 840], fill=(170, 172, 174, 255))
    add_glow(img, lambda g: g.ellipse([320, 560, 720, 900], fill=(22, 24, 28, 160)), 55, 0.85)
    d = ImageDraw.Draw(img, "RGBA")
    for cx in (404, 620):
        d.ellipse([cx - 90, 330, cx + 90, 530], fill=(6, 6, 9, 255), outline=(38, 40, 44, 255), width=6)
        glow_ellipse(img, [cx - 40, 400, cx + 40, 480], (250, 250, 255), blur=16, alpha=0.85)
        d = ImageDraw.Draw(img, "RGBA")
        d.ellipse([cx - 22, 416, cx + 22, 454], fill=(240, 240, 246, 255))
        d.ellipse([cx - 7, 424, cx + 7, 446], fill=(4, 4, 6, 255))
    # screaming mouth
    d.ellipse([430, 570, 594, 820], fill=(2, 3, 5, 255), outline=(48, 50, 56, 255), width=8)
    for i in range(6):
        x = 450 + i * 20
        d.polygon([(x, 586), (x + 12, 586), (x + 6, 630 + (i % 2) * 16)], fill=(198, 198, 194, 255))
    # chromatic split: split channels and offset
    r, g, b, a = img.split()
    r2 = ImageChops.offset(r, -12, 4)
    b2 = ImageChops.offset(b, 14, -5)
    img = Image.merge("RGBA", (r2, g, b2, a))
    # sliced strips shifted
    rnd = random.Random(123)
    strips = img.copy()
    for band in range(0, S, 22):
        if rnd.random() < 0.42:
            h = rnd.randint(8, 28)
            y = min(S - h, band)
            strip = strips.crop((0, y, S, y + h))
            dx = rnd.choice([-1, 1]) * rnd.randint(18, 130)
            img.paste(ImageChops.offset(strip, dx, 0), (0, y))
    d = ImageDraw.Draw(img, "RGBA")
    for _ in range(16):
        y = rnd.randint(0, S - 10)
        h = rnd.randint(2, 10)
        x0 = rnd.randint(0, 480)
        x1 = x0 + rnd.randint(240, 720)
        col = rnd.choice([(0, 230, 255, 170), (255, 28, 42, 170), (255, 255, 255, 150)])
        d.rectangle([x0, y, min(S, x1), y + h], fill=col)
    scanlines(img, 4, 70)
    grain(img, 52, 0.16, 111)
    vignette(img, 190)
    return img


def s_banshee() -> Image.Image:
    img = radial_bg((22, 42, 62), (2, 3, 6), center=(0.5, 0.42), radius=0.74, power=1.5)
    # radiating hair / wind streaks
    add_glow(img, lambda g: [
        g.line([(512, 300), (120, 80 + i * 34)], fill=(176, 214, 236, 140), width=10) for i in range(7)
    ] + [
        g.line([(512, 300), (904, 80 + i * 34)], fill=(176, 214, 236, 140), width=10) for i in range(7)
    ] + [
        g.line([(512, 700), (180, 990 - i * 16)], fill=(140, 186, 212, 110), width=8) for i in range(4)
    ] + [
        g.line([(512, 700), (844, 990 - i * 16)], fill=(140, 186, 212, 110), width=8) for i in range(4)
    ], 14, 0.75)
    d = ImageDraw.Draw(img, "RGBA")
    # elongated skull face
    d.ellipse([334, 110, 690, 690], fill=(194, 216, 226, 255))
    d.polygon([(404, 600), (620, 600), (582, 800), (512, 860), (442, 800)], fill=(162, 190, 204, 255))
    # hollow eyes
    for cx in (430, 594):
        d.ellipse([cx - 64, 320, cx + 64, 480], fill=(2, 4, 8, 255), outline=(78, 112, 132, 220), width=5)
        glow_ellipse(img, [cx - 26, 384, cx + 26, 436], (130, 226, 255), blur=16, alpha=0.95)
        eye(img, cx, 410, 46, 34, (120, 220, 255), pupil=(3, 8, 12), glow=None)
    # long screaming mouth
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([452, 486, 572, 820], fill=(2, 4, 8, 255), outline=(84, 120, 140, 220), width=5)
    for i in range(8):
        y = 500 + i * 38
        d.polygon([(458, y), (470, y), (462, y + 26)], fill=(198, 214, 222, 235))
        d.polygon([(566, y), (554, y), (562, y + 26)], fill=(198, 214, 222, 235))
    # frost cracks
    cracks(d, [[(512, 120), (500, 220), (526, 290)], [(330, 520), (390, 560), (408, 620)], [(690, 520), (640, 566), (618, 630)]],
           fill=(66, 96, 114, 200), width=4)
    grain(img, 42, 0.14, 131)
    vignette(img, 195)
    return img


def s_abyss() -> Image.Image:
    img = radial_bg((18, 42, 34), (2, 3, 5), center=(0.5, 0.5), radius=0.74, power=1.4)
    d = ImageDraw.Draw(img, "RGBA")
    c = (512, 512)
    # concentric abyss rings
    for i, r in enumerate(range(500, 60, -34)):
        col = (8, 24, 22, 255) if i % 2 == 0 else (4, 12, 14, 255)
        d.ellipse([c[0] - r, c[1] - r + (i % 3) * 8, c[0] + r, c[1] + r - (i % 3) * 8], fill=col, outline=(28, 70, 56, 180), width=4)
    # tendrils / veins
    rnd = random.Random(144)
    for _ in range(26):
        a = rnd.uniform(0, math.tau)
        r0 = rnd.uniform(90, 240)
        r1 = rnd.uniform(320, 520)
        pts = []
        for k in range(6):
            t = k / 5
            rr = r0 + (r1 - r0) * t
            aa = a + (t * 0.5) * rnd.choice((-1, 1)) * 0.4
            pts.append((c[0] + math.cos(aa) * rr, c[1] + math.sin(aa) * rr * 0.96))
        d.line(pts, fill=(56, 22, 20, 180), width=rnd.randint(3, 7), joint="curve")
    # central giant eye
    glow_ellipse(img, [260, 350, 764, 674], (210, 150, 40), blur=55, alpha=0.55)
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([250, 350, 774, 674], fill=(22, 12, 8, 255), outline=(42, 62, 40, 255), width=16)
    d.ellipse([286, 384, 738, 640], fill=(222, 198, 128, 255))
    d.ellipse([286, 384, 738, 640], outline=(130, 26, 22, 235), width=10)
    # veins on sclera
    for _ in range(20):
        side = rnd.choice((-1, 1))
        y = rnd.uniform(400, 624)
        x0 = 512 + side * 214
        d.line([(x0, y), (512 + side * rnd.uniform(120, 170), y + rnd.uniform(-22, 22)), (512 + side * rnd.uniform(80, 120), y + rnd.uniform(-30, 30))],
               fill=(150, 24, 20, 180), width=3)
    # iris + slit
    d.ellipse([416, 396, 608, 632], fill=(226, 128, 22, 255), outline=(82, 34, 10, 255), width=8)
    d.ellipse([444, 424, 580, 604], fill=(250, 190, 52, 255))
    d.ellipse([490, 404, 534, 624], fill=(4, 3, 3, 255))
    d.ellipse([472, 442, 496, 466], fill=(255, 250, 232, 230))
    # smaller surrounding eyes
    eyes = [(212, 250, 74), (806, 250, 78), (180, 760, 66), (838, 760, 70), (332, 154, 48), (700, 150, 50), (512, 100, 42), (340, 902, 46), (704, 902, 50), (512, 940, 38)]
    for ex, ey, r in eyes:
        d.ellipse([ex - r, ey - r * 0.62, ex + r, ey + r * 0.62], fill=(14, 9, 7, 255), outline=(48, 78, 56, 255), width=5)
        d.ellipse([ex - r * 0.78, ey - r * 0.44, ex + r * 0.78, ey + r * 0.44], fill=(214, 194, 136, 255))
        d.ellipse([ex - r * 0.34, ey - r * 0.34, ex + r * 0.34, ey + r * 0.34], fill=(190, 96, 24, 255))
        d.ellipse([ex - r * 0.1, ey - r * 0.33, ex + r * 0.1, ey + r * 0.33], fill=(4, 4, 4, 255))
    grain(img, 38, 0.13, 155)
    vignette(img, 200)
    return img


IMAGE_FUNCS = {
    "red_eyes": s_red_eyes,
    "grin": s_grin,
    "skull": s_skull,
    "ghost": s_ghost,
    "doll": s_doll,
    "clown": s_clown,
    "static": s_static,
    "maw": s_maw,
    "shadow": s_shadow,
    "glitch": s_glitch,
    "banshee": s_banshee,
    "abyss": s_abyss,
}


# ---------------------------------------------------------------------------
# Synthesized sound pack
# ---------------------------------------------------------------------------

SR = 44100


def _env(t: float, dur: float, attack: float = 0.02, release: float = 0.25) -> float:
    if t < attack:
        return t / attack
    if t > dur - release:
        return max(0.0, (dur - t) / release)
    return 1.0


def make_wav(kind: str, dur: float, seed: int, path: Path) -> None:
    rnd = random.Random(seed)
    n = int(SR * dur)
    out = array("h")
    phase1 = 0.0
    phase2 = 0.0
    phase3 = 0.0
    low_noise = 0.0
    for i in range(n):
        t = i / SR
        u = t / dur
        env = _env(t, dur, 0.015, 0.3)
        noise = rnd.uniform(-1.0, 1.0)
        f1 = f2 = f3 = 0.0
        low_noise = low_noise * 0.92 + noise * 0.08
        if kind == "red_eyes":
            # low demonic growl + rising shriek
            f1 = 92 + 46 * math.sin(t * 7.0) + 20 * u
            f2 = 420 + 980 * (u ** 1.8) + 90 * math.sin(t * 31)
            val = 0.55 * math.sin(phase1) + 0.32 * math.copysign(abs(math.sin(phase2)) ** 0.6, math.sin(phase2))
            val += 0.25 * low_noise * (1 + math.sin(t * 27))
            val = math.tanh(val * 2.2)
        elif kind == "grin":
            # two-voice detuned shriek with saw
            f1 = 640 + 520 * math.sin(min(1.0, u * 1.4) * math.pi) + 70 * math.sin(t * 22)
            f2 = f1 * 1.498
            s1 = 2 * ((phase1 / math.tau) % 1.0) - 1
            s2 = 2 * ((phase2 / math.tau) % 1.0) - 1
            val = 0.42 * s1 + 0.34 * s2 + 0.24 * noise * (0.5 + 0.5 * math.sin(t * 41))
            val = math.tanh(val * 1.9)
        elif kind == "skull":
            # hollow rattling scream: band-limited noise + metallic scrape
            f1 = 210 + 130 * math.sin(t * 11) + 60 * u
            f2 = 1450 + 320 * math.sin(t * 37)
            val = 0.5 * math.sin(phase1) + 0.25 * math.sin(phase2) + 0.35 * noise * (0.55 + 0.45 * math.sin(t * 33))
            val += 0.2 * math.copysign(abs(math.sin(phase3)) ** 0.4, math.sin(phase3))
            val = math.tanh(val * 2.4)
        elif kind == "ghost":
            # airy wailing glide
            f1 = 300 + 420 * math.sin(min(1.0, u * 1.2) * math.pi) ** 1.5 + 30 * math.sin(t * 5.2)
            val = 0.65 * math.sin(phase1) + 0.16 * math.sin(phase1 * 2.01) + 0.22 * noise * (0.6 + 0.4 * math.sin(t * 6))
            val = math.tanh(val * 1.5)
        elif kind == "doll":
            # music-box intervals turning into a shriek
            f1 = 880 if (i // 22050) % 2 == 0 else 1180
            f1 += 240 * u
            f2 = f1 * 1.99
            val = 0.55 * math.sin(phase1) + 0.3 * math.sin(phase2) + 0.2 * noise * (0.5 + 0.5 * math.sin(t * 24))
            val = math.tanh(val * 2.0)
        elif kind == "clown":
            # giggle pulses (AM 9 Hz) + rising squeal
            f1 = 760 + 380 * u + 50 * math.sin(t * 17)
            am = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 2 * math.pi * 8.5))
            val = am * (0.55 * math.sin(phase1) + 0.28 * math.sin(phase2)) + 0.18 * noise * am
            val = math.tanh(val * 2.2)
        elif kind == "static":
            # harsh static burst with garbled tone
            f1 = 150 + 60 * math.sin(t * 19)
            val = 0.7 * noise + 0.35 * math.sin(phase1) * (0.5 + 0.5 * math.sin(t * 52))
            val = math.tanh(val * 2.6)
        elif kind == "maw":
            # wet monstrous roar
            f1 = 58 + 24 * math.sin(t * 5.5) + 16 * u
            f2 = 150 + 70 * math.sin(t * 9.3)
            val = 0.62 * math.sin(phase1) + 0.34 * math.sin(phase2) + 0.38 * low_noise * (1 + 0.6 * math.sin(t * 13))
            val = math.tanh(val * 3.0)
        elif kind == "shadow":
            # sub drone + distant wail
            f1 = 48 + 10 * math.sin(t * 2.1)
            f2 = 520 + 160 * math.sin(t * 3.7) + 60 * u
            val = 0.5 * math.sin(phase1) + 0.3 * math.sin(phase2) + 0.22 * noise * (0.4 + 0.3 * math.sin(t * 2.2))
            val = math.tanh(val * 2.0)
        elif kind == "glitch":
            # stuttering bit-crush scream
            gate = 1.0 if ((i // 2600) % 2 == 0) else 0.2
            f1 = 980 - 560 * u + 120 * math.sin(t * 43)
            val = gate * (0.55 * math.sin(phase1) + 0.35 * noise + 0.25 * math.sin(phase2))
            val = math.tanh(val * 2.5)
        elif kind == "banshee":
            # long icy wail with vibrato
            f1 = 700 + 620 * math.sin(min(1.0, u * 1.25) * math.pi) + 60 * math.sin(t * 13)
            f2 = f1 * 1.26
            val = 0.5 * math.sin(phase1) + 0.28 * math.sin(phase2) + 0.3 * noise * (0.45 + 0.3 * math.sin(t * 9))
            val = math.tanh(val * 1.9)
        else:  # abyss
            # slow engulfing roar with high shimmer
            f1 = 40 + 18 * math.sin(t * 2.6)
            f2 = 180 + 60 * math.sin(t * 4.4) + 40 * u
            f3 = 1100 + 300 * math.sin(t * 7.1)
            val = 0.55 * math.sin(phase1) + 0.3 * math.sin(phase2) + 0.12 * math.sin(phase3) + 0.2 * low_noise
            val = math.tanh(val * 2.3)
        phase1 += math.tau * f1 / SR
        phase2 += math.tau * f2 / SR
        phase3 += math.tau * f3 / SR
        s = max(-1.0, min(1.0, val * 0.88 * env))
        out.append(int(s * 32767))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(out.tobytes())


def main() -> None:
    PC_OUT.mkdir(parents=True, exist_ok=True)
    ANDROID_OUT.mkdir(parents=True, exist_ok=True)
    for old in list(PC_OUT.glob("*")) + list(ANDROID_OUT.glob("screamer_*")):
        if old.is_file():
            old.unlink()
    for idx, (sid, name, dur) in enumerate(SCREAMERS):
        img = IMAGE_FUNCS[sid]().convert("RGB")
        # JPEG keeps the executable compact (high-frequency grain compresses poorly as PNG).
        img.save(PC_OUT / f"{sid}.jpg", "JPEG", quality=92, optimize=True)
        thumb = img.resize((384, 384), Image.LANCZOS)
        thumb.save(ANDROID_OUT / f"screamer_{sid}.jpg", "JPEG", quality=88, optimize=True)
        wav_path = PC_OUT / f"{sid}.wav"
        make_wav(sid, dur, 1000 + idx * 37, wav_path)
        print(f"{sid:9s} {name:14s} jpg={int((PC_OUT / f'{sid}.jpg').stat().st_size/1024)}KB wav={int(wav_path.stat().st_size/1024)}KB")


if __name__ == "__main__":
    main()
