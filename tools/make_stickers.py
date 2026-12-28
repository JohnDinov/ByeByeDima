#!/usr/bin/env python3
"""Generate the ByeByeDima sticker pack once and share it between PC and Android.

Each sticker is a 512x512 transparent PNG with an ivory die-cut border so it reads
as a real chat sticker on both the Windows overlay and the phone chat.
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
PC_OUT = ROOT / "ByeByeDima_PC" / "assets" / "stickers"
ANDROID_OUT = ROOT / "ByeByeDima_Mobile" / "app" / "src" / "main" / "res" / "drawable-nodpi"

INK = (11, 17, 28)
PANEL = (22, 33, 49)
IVORY = (244, 239, 227)
AMBER = (242, 179, 92)
GOLD = (233, 196, 106)
MINT = (124, 216, 178)
CORAL = (240, 127, 116)
SKY = (119, 183, 217)

S = 1024


def canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img)


def poly(d: ImageDraw.ImageDraw, pts, fill, outline=None, width=0):
    d.polygon(pts, fill=fill)
    if outline:
        d.line(pts + [pts[0]], fill=outline, width=width, joint="curve")


def rrect(d, box, radius, fill, outline=None, width=0):
    d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def arc_band(d, cx, cy, r_out, r_in, start_deg, end_deg, fill):
    """Crescent / ring segment filled between two radii."""
    steps = max(8, int(abs(end_deg - start_deg) / 2))
    outer = []
    inner = []
    for i in range(steps + 1):
        a = math.radians(start_deg + (end_deg - start_deg) * i / steps)
        outer.append((cx + math.cos(a) * r_out, cy + math.sin(a) * r_out))
        inner.append((cx + math.cos(a) * r_in, cy + math.sin(a) * r_in))
    d.polygon(outer + inner[::-1], fill=fill)


def star4(d, cx, cy, r, fill, inner=0.36, rot=0.0):
    pts = []
    for i in range(8):
        a = math.radians(rot + i * 45)
        rr = r if i % 2 == 0 else r * inner
        pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr))
    d.polygon(pts, fill=fill)


def s_moon():
    img, d = canvas()
    # Outer crescent: big amber disc with an offset ink disc cut out via an alpha mask.
    layer, ld = canvas()
    ld.ellipse([210, 190, 810, 790], fill=AMBER)
    cut, cd = canvas()
    cd.ellipse([410, 92, 980, 662], fill=(255, 255, 255, 255))
    mask = Image.composite(Image.new("L", (S, S), 0), layer.split()[3], cut.split()[3])
    # Crescent = outer AND NOT cut.
    outer = layer.split()[3]
    cr = Image.new("L", (S, S), 0)
    px_o = outer.load(); px_c = cut.split()[3].load(); px = cr.load()
    for y in range(0, S, 2):
        for x in range(0, S, 2):
            if px_o[x, y] and not px_c[x, y]:
                px[x, y] = 255; px[x + 1, y] = 255; px[x, y + 1] = 255; px[x + 1, y + 1] = 255
    img.paste(Image.new("RGBA", (S, S), AMBER + (255,)), (0, 0), cr)
    d = ImageDraw.Draw(img)
    star4(d, 690, 305, 86, IVORY, 0.3, 8)
    star4(d, 815, 450, 42, MINT, 0.34, 12)
    star4(d, 606, 168, 34, CORAL, 0.36, 0)
    return img


def s_zzz():
    img, d = canvas()
    # Three rising Z letters with staggered scale and color.
    def z(cx, cy, w, h, thick, fill):
        pts = [(cx - w, cy - h), (cx + w, cy - h), (cx - w, cy + h), (cx + w, cy + h)]
        d.line(pts, fill=INK, width=thick + 34, joint="curve")
        d.line(pts, fill=fill, width=thick, joint="curve")

    z(326, 662, 164, 142, 72, IVORY)
    z(540, 500, 132, 116, 62, AMBER)
    z(706, 334, 104, 92, 52, MINT)
    z(832, 206, 76, 66, 40, CORAL)
    return img


def s_no_phone():
    img, d = canvas()
    # Phone body + crossed slash.
    rrect(d, [352, 180, 672, 862], 92, PANEL, outline=IVORY, width=34)
    rrect(d, [394, 250, 630, 762], 44, (17, 26, 41, 255))
    rrect(d, [482, 206, 542, 222], 8, (62, 78, 102, 255))
    d.ellipse([486, 790, 538, 842], fill=CORAL)
    # small screen moon
    arc_band(d, 512, 476, 102, 64, 40, 310, AMBER)
    # slash
    d.line([(248, 822), (776, 190)], fill=INK, width=126)
    d.line([(248, 822), (776, 190)], fill=CORAL, width=86)
    return img


def s_alarm():
    img, d = canvas()
    # Bells
    for cx, ang in ((282, -26), (742, 26)):
        bell = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        bd = ImageDraw.Draw(bell)
        bd.pieslice([cx - 130, 170, cx + 130, 430], 180, 360, fill=AMBER)
        bell = bell.rotate(ang, center=(cx, 300), resample=Image.BICUBIC)
        img.alpha_composite(bell)
    d = ImageDraw.Draw(img)
    # Feet
    d.line([(304, 800), (214, 900)], fill=IVORY, width=70)
    d.line([(720, 800), (810, 900)], fill=IVORY, width=70)
    # Body
    d.ellipse([192, 246, 832, 886], fill=PANEL, outline=IVORY, width=34)
    d.ellipse([262, 316, 762, 816], fill=(24, 37, 56, 255))
    # Ticks
    for i in range(12):
        a = math.radians(i * 30)
        r1, r2 = 196, 218
        w = 16 if i % 3 == 0 else 10
        col = IVORY if i % 3 == 0 else (99, 114, 138)
        d.line([(512 + math.cos(a) * r1, 566 + math.sin(a) * r1), (512 + math.cos(a) * r2, 566 + math.sin(a) * r2)], fill=col, width=w)
    # Hands
    d.line([(512, 566), (512, 392)], fill=IVORY, width=26)
    d.line([(512, 566), (654, 628)], fill=AMBER, width=26)
    d.ellipse([486, 540, 538, 592], fill=CORAL)
    return img


def s_heart():
    img, d = canvas()
    # Layered heart silhouette.
    pts = []
    for i in range(240):
        t = math.radians(i / 240 * 360)
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((512 + x * 23, 470 - y * 23))
    d.polygon(pts, fill=CORAL)
    # Inner highlight curve and sparkle
    d.arc([330, 310, 600, 580], 200, 288, fill=(255, 190, 180), width=42)
    star4(d, 724, 286, 64, GOLD, 0.34, 14)
    star4(d, 286, 742, 38, IVORY, 0.36, 8)
    return img


def s_star():
    img, d = canvas()
    # Big eight-point sparkle with soft companion stars.
    star4(d, 512, 500, 330, AMBER, 0.30, 0)
    d.ellipse([462, 450, 562, 550], fill=IVORY)
    star4(d, 766, 270, 86, MINT, 0.34, 18)
    star4(d, 274, 742, 62, CORAL, 0.36, 8)
    star4(d, 300, 300, 40, IVORY, 0.36, 22)
    return img


def s_cloud():
    img, d = canvas()
    # Night cloud carrying a crescent.
    for box in ([202, 470, 520, 740], [360, 360, 760, 760], [590, 450, 840, 740]):
        d.ellipse(box, fill=PANEL)
    rrect(d, [212, 560, 822, 760], 100, PANEL)
    # cover seams with panel
    d.rectangle([230, 560, 800, 740], fill=PANEL)
    # moon peeking above
    arc_band(d, 512, 360, 150, 86, 160, 380, AMBER)
    # zzz tiny
    for cx, cy, w, h, th, col in ((300, 660, 54, 46, 26, IVORY), (420, 610, 40, 34, 22, MINT), (520, 670, 30, 26, 18, SKY)):
        d.line([(cx - w, cy - h), (cx + w, cy - h), (cx - w, cy + h), (cx + w, cy + h)], fill=col, width=th, joint="curve")
    return img


def s_lamp():
    img, d = canvas()
    # Warm bedside lamp: glow rings, shade, stem and base.
    for r, a in ((300, 34), (236, 46)):
        glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        gd.ellipse([512 - r, 400 - r, 512 + r, 400 + r], fill=AMBER + (a,))
        img.alpha_composite(glow)
    d = ImageDraw.Draw(img)
    # Shade
    shade = [(368, 248), (656, 248), (764, 548), (260, 548)]
    poly(d, shade, AMBER)
    # Light underside
    d.ellipse([262, 500, 762, 598], fill=GOLD)
    d.ellipse([360, 524, 664, 574], fill=IVORY)
    # Stem
    rrect(d, [476, 590, 548, 790], 26, PANEL)
    # Base
    d.ellipse([330, 762, 694, 872], fill=PANEL)
    d.arc([350, 782, 674, 852], 10, 170, fill=SKY, width=20)
    return img


STICKERS = {
    "moon": s_moon,
    "zzz": s_zzz,
    "no_phone": s_no_phone,
    "alarm": s_alarm,
    "heart": s_heart,
    "star": s_star,
    "cloud": s_cloud,
    "lamp": s_lamp,
}


def diecut(img: Image.Image, border: int = 34) -> Image.Image:
    alpha = img.split()[3]
    grown = alpha.filter(ImageFilter.MaxFilter(border * 2 + 1))
    # Slight smoothing of the die-cut edge.
    grown = grown.filter(ImageFilter.GaussianBlur(1.2))
    base = Image.new("RGBA", img.size, IVORY + (0,))
    base.putalpha(grown)
    base.alpha_composite(img)
    return base


def main() -> None:
    PC_OUT.mkdir(parents=True, exist_ok=True)
    ANDROID_OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in STICKERS.items():
        art = fn()
        sticker = diecut(art)
        sticker = sticker.resize((512, 512), Image.LANCZOS)
        pc_path = PC_OUT / f"{name}.png"
        sticker.save(pc_path, "PNG", optimize=True)
        # Android resource names: sticker_<name>.png in drawable-nodpi.
        sticker.save(ANDROID_OUT / f"sticker_{name}.png", "PNG", optimize=True)
        print("sticker", name, pc_path.stat().st_size)


if __name__ == "__main__":
    main()
