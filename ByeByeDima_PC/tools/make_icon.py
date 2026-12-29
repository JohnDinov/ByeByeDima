"""Generate neutral Windows system-component icons (WinSysHost family).

The old blue console tile was too recognisable, so v2.3.0 uses a muted silver
generic service window with a graphite gear — similar to built-in Windows
component icons, with no product branding. Icons are regenerated on every build.
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ASSETS = Path(__file__).resolve().parents[1] / "assets"


def _lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _gear(draw: ImageDraw.ImageDraw, cx: float, cy: float, r_out: float, r_in: float, teeth: int, fill, outline=None) -> None:
    pts: list[tuple[float, float]] = []
    steps = teeth * 4
    for i in range(steps):
        a = (i / steps) * math.tau
        # tooth profile: 2 points at outer radius, 2 at inner radius
        phase = i % 4
        r = r_out if phase in (0, 1) else r_in
        if phase == 1:
            a += (math.tau / steps) * 0.35
        elif phase == 3:
            a -= (math.tau / steps) * 0.15
        pts.append((cx + math.cos(a) * r, cy + math.sin(a) * r))
    draw.polygon(pts, fill=fill, outline=outline)
    # round hub hole
    hub = r_out * 0.42
    draw.ellipse([cx - hub, cy - hub, cx + hub, cy + hub], fill=(0, 0, 0, 0), outline=outline, width=max(2, int(r_out * 0.10)))


def render(size: int = 1024, variant: str = "main") -> Image.Image:
    S = size
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # ---- soft drop shadow ----------------------------------------------------
    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    pad = int(S * 0.06)
    radius = int(S * 0.15)
    sd.rounded_rectangle([pad + int(S * 0.025), pad + int(S * 0.04), S - pad, S - pad - int(S * 0.005)], radius=radius, fill=(12, 18, 26, 110))
    shadow = shadow.filter(ImageFilter.GaussianBlur(int(S * 0.035)))
    img.alpha_composite(shadow)

    # ---- generic component window -------------------------------------------
    wx1, wy1, wx2, wy2 = int(S * 0.13), int(S * 0.14), int(S * 0.87), int(S * 0.82)
    win_mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(win_mask).rounded_rectangle([wx1, wy1, wx2, wy2], radius=radius, fill=255)
    body = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gp = body.load()
    top = (247, 249, 252)
    bottom = (205, 213, 224)
    for y in range(wy1, wy2 + 1):
        t = (y - wy1) / max(1, wy2 - wy1)
        col = _lerp(top, bottom, t)
        for x in range(wx1, wx2 + 1):
            gp[x, y] = col + (255,)
    img.paste(body, (0, 0), win_mask)

    d = ImageDraw.Draw(img, "RGBA")
    d.rounded_rectangle([wx1, wy1, wx2, wy2], radius=radius, outline=(88, 101, 118, 255), width=max(4, int(S * 0.018)))
    # inner bevel highlight
    d.rounded_rectangle([wx1 + 6, wy1 + 6, wx2 - 6, wy2 - 6], radius=max(1, radius - 5), outline=(255, 255, 255, 190), width=max(2, int(S * 0.007)))

    # title bar
    bar_h = int(S * 0.115)
    d.rounded_rectangle([wx1 + 2, wy1 + 2, wx2 - 2, wy1 + bar_h], radius=radius, fill=(203, 213, 227, 255))
    d.rectangle([wx1 + 2, wy1 + bar_h - radius, wx2 - 2, wy1 + bar_h], fill=(203, 213, 227, 255))
    d.line([(wx1 + 2, wy1 + bar_h), (wx2 - 2, wy1 + bar_h)], fill=(140, 153, 170, 255), width=max(2, int(S * 0.008)))
    # window buttons (muted neutral dots)
    for i in range(3):
        cx = wx2 - int(S * 0.075) - i * int(S * 0.055)
        cy = wy1 + bar_h // 2
        rr = int(S * 0.018)
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=(128, 141, 158, 255))

    # content: subtle service list bars (no console prompt)
    line_x1 = wx1 + int(S * 0.075)
    line_x2 = wx2 - int(S * 0.075)
    y = wy1 + bar_h + int(S * 0.075)
    for i, frac in enumerate((0.62, 0.44, 0.70, 0.36)):
        lh = int(S * 0.032)
        d.rounded_rectangle([line_x1, y, line_x1 + int((line_x2 - line_x1) * frac), y + lh], radius=lh // 2, fill=(146, 160, 178, 210))
        # small status square
        sq = int(S * 0.034)
        d.rounded_rectangle([line_x1 - int(S * 0.05), y - 1, line_x1 - int(S * 0.05) + sq, y - 1 + sq], radius=max(2, sq // 5), fill=(164, 176, 191, 235))
        y += int(S * 0.088)

    # ---- gear badge (lower-right) --------------------------------------------
    gx, gy = int(S * 0.69), int(S * 0.69)
    r_out = int(S * 0.205)
    r_in = int(S * 0.150)
    # white halo behind gear for separation
    halo = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(halo).ellipse([gx - r_out * 1.12, gy - r_out * 1.12, gx + r_out * 1.12, gy + r_out * 1.12], fill=(248, 250, 252, 255))
    img.alpha_composite(halo)
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([gx - r_out * 1.14, gy - r_out * 1.14, gx + r_out * 1.14, gy + r_out * 1.14], outline=(96, 109, 126, 255), width=max(3, int(S * 0.012)))
    if variant == "updater":
        # updater variant: slightly darker gear with a tiny down arrow badge
        _gear(d, gx, gy, r_out, r_in, 10, (78, 92, 110, 255), outline=(48, 59, 74, 255))
        ax, ay = gx, gy
        arrow = [(ax, ay + r_in * 0.62), (ax - r_in * 0.42, ay + r_in * 0.10), (ax - r_in * 0.14, ay + r_in * 0.10),
                 (ax - r_in * 0.14, ay - r_in * 0.38), (ax + r_in * 0.14, ay - r_in * 0.38), (ax + r_in * 0.14, ay + r_in * 0.10),
                 (ax + r_in * 0.42, ay + r_in * 0.10)]
        d.polygon(arrow, fill=(238, 243, 249, 255))
    else:
        _gear(d, gx, gy, r_out, r_in, 10, (86, 99, 117, 255), outline=(48, 59, 74, 255))
        # small inner ring highlight
        hub = r_out * 0.42
        d.ellipse([gx - hub - 2, gy - hub - 2, gx + hub + 2, gy + hub + 2], outline=(198, 207, 219, 180), width=max(2, int(S * 0.008)))
    return img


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
