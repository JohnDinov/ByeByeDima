"""Generate neutral system-style icons for System32_cmd executable files.

The icons deliberately avoid ByeByeDima branding so that Task Manager / Explorer show a
generic Windows command-service icon instead of the product logo.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ASSETS = Path(__file__).resolve().parents[1] / "assets"


def _lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _tile(size: int, c1: tuple[int, int, int], c2: tuple[int, int, int], c3: tuple[int, int, int]) -> Image.Image:
    S = size
    grad = Image.new("RGB", (S, S))
    gp = grad.load()
    for y in range(S):
        for x in range(S):
            t = (x / S) * 0.55 + (y / S) * 0.45
            col = _lerp(c1, c2, t / 0.6) if t < 0.6 else _lerp(c2, c3, (t - 0.6) / 0.4)
            gp[x, y] = col
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    mask = Image.new("L", (S, S), 0)
    md = ImageDraw.Draw(mask)
    pad = int(S * 0.045)
    radius = int(S * 0.16)
    md.rounded_rectangle([pad, pad, S - pad, S - pad], radius=radius, fill=255)
    img.paste(grad, (0, 0), mask)

    d = ImageDraw.Draw(img)
    # Subtle outer border
    d.rounded_rectangle([pad, pad, S - pad, S - pad], radius=radius, outline=(255, 255, 255, 55), width=max(2, int(S * 0.012)))
    # Generic console window inside the tile
    wx1, wy1, wx2, wy2 = int(S * 0.20), int(S * 0.24), int(S * 0.80), int(S * 0.76)
    d.rounded_rectangle([wx1, wy1, wx2, wy2], radius=int(S * 0.06), fill=(236, 244, 255, 245), outline=(25, 58, 102, 160), width=max(2, int(S * 0.010)))
    # Title bar
    bar_h = int((wy2 - wy1) * 0.20)
    d.rounded_rectangle([wx1, wy1, wx2, wy1 + bar_h + int(S * 0.035)], radius=int(S * 0.06), fill=(68, 110, 168, 255))
    d.rectangle([wx1 + 2, wy1 + bar_h, wx2 - 2, wy1 + bar_h + int(S * 0.035)], fill=(68, 110, 168, 255))
    for i in range(3):
        cx = wx1 + int((wx2 - wx1) * (0.085 + i * 0.065))
        cy = wy1 + bar_h // 2
        rr = max(2, int(S * 0.014))
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=(220, 236, 255, 235))
    # Prompt ">" glyph
    ink = (22, 62, 112, 255)
    lw = max(4, int(S * 0.045))
    cx1, cy1 = int(S * 0.315), int(S * 0.50)
    cx2, cy2 = int(S * 0.435), int(S * 0.59)
    cx3, cy3 = int(S * 0.315), int(S * 0.68)
    d.line([(cx1, cy1), (cx2, cy2), (cx3, cy3)], fill=ink, width=lw, joint="curve")
    # Cursor underscore
    ux1, ux2, uy = int(S * 0.49), int(S * 0.69), int(S * 0.69)
    d.rounded_rectangle([ux1, uy - lw // 2, ux2, uy + lw // 2], radius=max(2, lw // 2), fill=(44, 110, 184, 255))
    return img


def render(size: int = 1024, variant: str = "main") -> Image.Image:
    if variant == "updater":
        return _tile(size, (24, 62, 100), (36, 104, 158), (58, 142, 190))
    return _tile(size, (22, 56, 104), (38, 96, 170), (62, 136, 214))


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    base = render(1024, "main")
    base.resize((256, 256), Image.LANCZOS).save(ASSETS / "icon.png")
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    base.save(ASSETS / "icon.ico", format="ICO", sizes=[(s, s) for s in sizes])
    upd = render(1024, "updater")
    upd.resize((256, 256), Image.LANCZOS).save(ASSETS / "icon_updater.png")
    upd.save(ASSETS / "icon_updater.ico", format="ICO", sizes=[(s, s) for s in sizes])
    print("System-style icons written to", ASSETS)


if __name__ == "__main__":
    main()
