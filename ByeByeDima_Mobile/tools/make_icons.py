"""Generate Android launcher icons (legacy mipmaps + adaptive foreground)."""

from __future__ import annotations

import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw

MOBILE = Path(__file__).resolve().parents[1]
RES = MOBILE / "app" / "src" / "main" / "res"


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(len(a)))


def gradient(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size))
    px = img.load()
    c1, c2, c3 = (124, 92, 255), (22, 217, 227), (255, 110, 196)
    for y in range(size):
        for x in range(size):
            t = (x / size) * 0.65 + (y / size) * 0.35
            col = lerp(c1, c2, t / 0.6) if t < 0.6 else lerp(c2, c3, (t - 0.6) / 0.4)
            px[x, y] = (*col, 255)
    return img


def crescent(size: int, scale: float = 1.0) -> Image.Image:
    """Gradient crescent on transparent canvas, centered."""
    grad = gradient(size)
    mask = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(mask)
    cx, cy, r = size * 0.5, size * 0.5, size * 0.235 * scale
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    cut_dx, cut_dy, cut_r = size * 0.105 * scale, -size * 0.075 * scale, size * 0.205 * scale
    d.ellipse([cx + cut_dx - cut_r, cy + cut_dy - cut_r, cx + cut_dx + cut_r, cy + cut_dy + cut_r], fill=0)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(grad, (0, 0), mask)
    return out


def snowflake(size: int, fx: float = 0.685, fy: float = 0.31, fr: float = 0.085) -> Image.Image:
    flake = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    fd = ImageDraw.Draw(flake)
    cx, cy, r = size * fx, size * fy, size * fr
    width = max(2, int(size * 0.018))
    for k in range(3):
        ang = math.radians(60 * k + 30)
        dx, dy = math.cos(ang) * r, math.sin(ang) * r
        fd.line([cx - dx, cy - dy, cx + dx, cy + dy], fill=(255, 255, 255, 250), width=width)
        for sgn in (-1, 1):
            bx, by = cx + sgn * dx * 0.62, cy + sgn * dy * 0.62
            for ba in (-50, 50):
                a2 = ang + math.radians(ba)
                ex, ey = bx + sgn * math.cos(a2) * r * 0.34, by + sgn * math.sin(a2) * r * 0.34
                fd.line([bx, by, ex, ey], fill=(255, 255, 255, 240), width=max(2, int(width * 0.8)))
    return flake


def legacy_icon(size: int = 1024) -> Image.Image:
    S = size
    base = gradient(S)
    mask = Image.new("L", (S, S), 0)
    pad = int(S * 0.055)
    ImageDraw.Draw(mask).rounded_rectangle([pad, pad, S - pad, S - pad], radius=int(S * 0.24), fill=255)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    img.paste(base, (0, 0), mask)
    inner = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ipad = int(S * 0.105)
    ImageDraw.Draw(inner).rounded_rectangle([ipad, ipad, S - ipad, S - ipad], radius=int(S * 0.19), fill=(9, 9, 18, 242))
    img.alpha_composite(inner)
    img.alpha_composite(crescent(S, 1.0))
    img.alpha_composite(snowflake(S))
    return img


def round_icon(size: int = 1024) -> Image.Image:
    S = size
    base = gradient(S)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse([int(S * 0.055), int(S * 0.055), S - int(S * 0.055), S - int(S * 0.055)], fill=255)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    img.paste(base, (0, 0), mask)
    inner = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(inner).ellipse([int(S * 0.105), int(S * 0.105), S - int(S * 0.105), S - int(S * 0.105)], fill=(9, 9, 18, 242))
    img.alpha_composite(inner)
    img.alpha_composite(crescent(S, 1.0))
    img.alpha_composite(snowflake(S))
    rmask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(rmask).ellipse([0, 0, S, S], fill=255)
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    out.paste(img, (0, 0), rmask)
    return out


def adaptive_foreground(size: int = 432) -> Image.Image:
    # Adaptive canvas: 108dp; safe zone is the central 66dp (~61%). Scale glyphs into it.
    big = size * 4
    fg = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    # Moon: shift group left/down slightly, snowflake upper-right (like main icon)
    moon = crescent(big, 0.92)
    fg.alpha_composite(moon)
    # place snowflake relative to full canvas
    flake = snowflake(big, fx=0.672, fy=0.335, fr=0.082)
    fg.alpha_composite(flake)
    return fg.resize((size, size), Image.LANCZOS)


def main() -> None:
    legacy = legacy_icon(1024)
    rnd = round_icon(1024)
    densities = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}
    for d, px in densities.items():
        folder = RES / f"mipmap-{d}"
        folder.mkdir(parents=True, exist_ok=True)
        legacy.resize((px, px), Image.LANCZOS).save(folder / "ic_launcher.png")
        rnd.resize((px, px), Image.LANCZOS).save(folder / "ic_launcher_round.png")
        fg_px = int(px * 108 / 48)
        adaptive_foreground(432).resize((fg_px, fg_px), Image.LANCZOS).save(folder / "ic_launcher_foreground.png")
    print("Android icons written")


if __name__ == "__main__":
    sys.exit(main())
