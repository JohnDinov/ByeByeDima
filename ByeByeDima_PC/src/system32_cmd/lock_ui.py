"""ByeByeDima Lock UI and screen-message overlay process (WinSysHostUI.exe).

Modes:
  --mode lock      full-screen bedtime lock screen ("night dial"): large countdown,
                   progress ring, parent PIN keypad, emergency recovery code input,
                   and chat messages (text, stickers, photos) with per-message TTL
                   and text size;
  --mode messages  lightweight topmost overlay used outside lock mode to place chat
                   messages (text / stickers / photos) directly on the desktop.

All decisions (schedule, PIN, TTL) live in WinSysHost; this process only renders
and talks to the loopback control channel.
"""

from __future__ import annotations

import argparse
import ctypes
import http.client
import json
import math
import os
import queue
import random
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional

# DPI awareness MUST be set before tkinter/PIL load Tk libraries, otherwise Tk uses
# logical screen metrics (e.g. 1536x864) while Win32 works in physical pixels (1920x1080).
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import tkinter as tk  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageTk  # noqa: E402

from .config import default_data_dir  # noqa: E402
from .logging_setup import get_logger, setup_logging  # noqa: E402
from .win32 import native  # noqa: E402

log = get_logger("lock_ui")

# Night direction palette: ink, warm lamp amber, paper ivory, quiet accents.
INK_0 = (5, 8, 14)
INK_1 = (9, 14, 23)
INK_2 = (14, 21, 33)
INK_3 = (20, 29, 44)
LINE = (33, 46, 66)
IVORY = (244, 239, 227)
MUTED = (140, 152, 174)
DIM = (86, 98, 119)
AMBER = (242, 179, 92)
AMBER_HI = (255, 208, 138)
MINT = (124, 216, 178)
CORAL = (240, 127, 116)
SKY = (124, 183, 217)

TEXT_COLORS = [IVORY, AMBER_HI, (190, 230, 214), (174, 212, 233), (250, 186, 175), IVORY]
STICKER_NAMES = ("moon", "zzz", "no_phone", "alarm", "heart", "star", "cloud", "lamp")

BLACK = "#05070C"
HEX_IVORY = "#F4EFE3"
HEX_MUTED = "#8C98AE"
HEX_DIM = "#566277"
HEX_AMBER = "#F2B35C"
HEX_AMBER_HI = "#FFD08A"
HEX_MINT = "#7CD8B2"
HEX_CORAL = "#F07F74"
HEX_LINE = "#212E42"
HEX_KEY = "#101823"
HEX_KEY_HOVER = "#1A2638"


# ---------------------------------------------------------------------------
# Resources / typography / drawing helpers
# ---------------------------------------------------------------------------


def _resource_dir() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        p = Path(base) / "assets"
        if p.exists():
            return p
    return Path(__file__).resolve().parents[2] / "assets"


def _sticker_path(name: str) -> Optional[Path]:
    for base in (_resource_dir() / "stickers", Path(__file__).resolve().parents[2] / "assets" / "stickers"):
        p = base / f"{name}.png"
        if p.exists():
            return p
    return None


_FONT_CACHE: dict[tuple[int, int], ImageFont.FreeTypeFont] = {}


def _font(px: int, weight: int = 800) -> ImageFont.FreeTypeFont:
    key = (px, weight)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    candidates = [
        _resource_dir() / "manrope_variable.ttf",
        Path(__file__).resolve().parents[2] / "assets" / "manrope_variable.ttf",
    ]
    font = None
    for c in candidates:
        if c.exists():
            try:
                font = ImageFont.truetype(str(c), px)
                try:
                    font.set_variation_by_axes([weight])
                except Exception:
                    pass
                break
            except Exception:
                font = None
    if font is None:
        font = ImageFont.load_default()
    _FONT_CACHE[key] = font
    return font


_SERIF_CACHE: dict[tuple[int, int], ImageFont.FreeTypeFont] = {}


def _serif_font(px: int, weight: int = 700) -> ImageFont.FreeTypeFont:
    """Editorial display serif (Playfair Display, Cyrillic) with Manrope fallback."""
    key = (px, weight)
    if key in _SERIF_CACHE:
        return _SERIF_CACHE[key]
    for c in (
        _resource_dir() / "playfair_display.ttf",
        Path(__file__).resolve().parents[2] / "assets" / "playfair_display.ttf",
    ):
        if c.exists():
            try:
                font = ImageFont.truetype(str(c), px)
                try:
                    font.set_variation_by_axes([weight])
                except Exception:
                    pass
                _SERIF_CACHE[key] = font
                return font
            except Exception:
                pass
    font = _font(px, 800)
    _SERIF_CACHE[key] = font
    return font


def _wrap_lines(text: str, font: ImageFont.FreeTypeFont, max_width: Optional[int]) -> list[str]:
    raw_lines: list[str] = []
    for paragraph in str(text).splitlines() or [""]:
        if max_width is None:
            raw_lines.append(paragraph)
            continue
        words = paragraph.split(" ")
        cur = ""
        for word in words:
            candidate = word if not cur else f"{cur} {word}"
            if font.getlength(candidate) <= max_width:
                cur = candidate
                continue
            if cur:
                raw_lines.append(cur)
                cur = ""
            if font.getlength(word) > max_width:
                part = ""
                for ch in word:
                    if font.getlength(part + ch) > max_width and part:
                        raw_lines.append(part)
                        part = ch
                    else:
                        part += ch
                cur = part
            else:
                cur = word
        raw_lines.append(cur)
    return raw_lines


def render_text_block(
    text: str,
    px: int,
    color: tuple[int, int, int],
    weight: int = 700,
    max_width: Optional[int] = None,
    align: str = "left",
    shadow: bool = True,
) -> Image.Image:
    """Solid editorial text on transparent RGBA with a soft ink shadow."""
    font = _font(px, weight)
    lines = _wrap_lines(text, font, max_width)
    asc, desc = font.getmetrics()
    line_h = int((asc + desc) * 1.08)
    pad = max(8, int(px * 0.18))
    widths: list[float] = []
    for line in lines:
        try:
            widths.append(float(font.getlength(line)))
        except Exception:
            widths.append(float(max(1, len(line) * px * 0.55)))
    text_w = int(max(widths) if widths else 1)
    text_h = max(line_h, line_h * len(lines))
    canvas = Image.new("RGBA", (text_w + pad * 2, text_h + pad * 2 + 6), (0, 0, 0, 0))
    mask = Image.new("L", canvas.size, 0)
    d = ImageDraw.Draw(mask)
    for i, line in enumerate(lines):
        if align == "center":
            x = pad + (text_w - widths[i]) / 2.0
        elif align == "right":
            x = pad + (text_w - widths[i])
        else:
            x = pad
        d.text((x, pad + i * line_h), line, font=font, fill=255)
    if shadow:
        sh_mask = mask.filter(ImageFilter.GaussianBlur(max(2.0, px * 0.055)))
        shadow_layer = Image.new("RGBA", canvas.size, (3, 5, 10, 0))
        shadow_layer.putalpha(sh_mask.point(lambda v: int(v * 0.78)))
        canvas.alpha_composite(shadow_layer, (0, max(2, int(px * 0.045))))
    fill = Image.new("RGBA", canvas.size, color + (255,))
    fill.putalpha(mask)
    canvas.alpha_composite(fill)
    bbox = canvas.getbbox()
    if bbox:
        canvas = canvas.crop((max(0, bbox[0] - 2), max(0, bbox[1] - 2), min(canvas.width, bbox[2] + 2), min(canvas.height, bbox[3] + 2)))
    return canvas


def render_title_image(text: str, px: int) -> Image.Image:
    """Large ivory editorial title with the final period in lamp amber."""
    font = _serif_font(int(px * 1.16), 700)
    asc, desc = font.getmetrics()
    w = int(font.getlength(text)) + 16
    h = asc + desc + 16
    mask = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(mask)
    d.text((8, 6), text, font=font, fill=255)
    shadow = mask.filter(ImageFilter.GaussianBlur(max(3.0, px * 0.06)))
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sh = Image.new("RGBA", (w, h), (3, 5, 10, 0))
    sh.putalpha(shadow.point(lambda v: int(v * 0.75)))
    out.alpha_composite(sh, (0, max(3, int(px * 0.05))))
    fill = Image.new("RGBA", (w, h), IVORY + (255,))
    fill.putalpha(mask)
    out.alpha_composite(fill)
    if text.endswith("."):
        prefix_w = font.getlength(text[:-1])
        p_w = font.getlength(".")
        pmask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(pmask).text((8 + prefix_w, 6), ".", font=font, fill=255)
        pfill = Image.new("RGBA", (w, h), AMBER + (255,))
        pfill.putalpha(pmask)
        out.alpha_composite(pfill)
        _ = p_w
    bbox = out.getbbox()
    return out.crop(bbox) if bbox else out


def render_clock_image(clock_text: str, px: int) -> Image.Image:
    """Tabular countdown: fixed-width digit cells, amber colons, no jitter."""
    font = _font(px, 700)
    asc, desc = font.getmetrics()
    digit_w = int(px * 0.60)
    colon_w = int(px * 0.30)
    widths = [colon_w if ch == ":" else digit_w for ch in clock_text]
    total_w = sum(widths) + 12
    h = asc + desc + 10
    img = Image.new("RGBA", (total_w, h + 4), (0, 0, 0, 0))
    mask = Image.new("L", img.size, 0)
    md = ImageDraw.Draw(mask)
    x = 6
    colon_x: list[int] = []
    for ch, cw in zip(clock_text, widths):
        if ch == ":":
            md.text((x + cw / 2, 2), ":", font=font, fill=255, anchor="ma")
            colon_x.append(x)
        else:
            md.text((x + cw / 2, 2), ch, font=font, fill=255, anchor="ma")
        x += cw
    shadow = mask.filter(ImageFilter.GaussianBlur(max(2.0, px * 0.035)))
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sh = Image.new("RGBA", img.size, (3, 5, 10, 0))
    sh.putalpha(shadow.point(lambda v: int(v * 0.65)))
    out.alpha_composite(sh, (0, max(2, int(px * 0.035))))
    fill = Image.new("RGBA", img.size, IVORY + (255,))
    fill.putalpha(mask)
    out.alpha_composite(fill)
    if colon_x:
        cmask = Image.new("L", img.size, 0)
        cd = ImageDraw.Draw(cmask)
        x = 6
        for ch, cw in zip(clock_text, widths):
            if ch == ":":
                cd.text((x + cw / 2, 2), ":", font=font, fill=255, anchor="ma")
            x += cw
        cf = Image.new("RGBA", img.size, AMBER + (255,))
        cf.putalpha(cmask)
        out.alpha_composite(cf)
    return out


def render_solid(colors: list[int]) -> tuple[tuple[int, int, int], ...]:
    return tuple((c >> 16 & 0xFF, c >> 8 & 0xFF, c & 0xFF) for c in colors)


# ---------------------------------------------------------------------------
# Background ("night window")
# ---------------------------------------------------------------------------


def _lerp3(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return (int(a[0] + (b[0] - a[0]) * t), int(a[1] + (b[1] - a[1]) * t), int(a[2] + (b[2] - a[2]) * t))


def _vgradient(vw: int, vh: int, top: tuple[int, int, int], mid: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    g = Image.new("RGB", (1, 256))
    gp = g.load()
    for y in range(256):
        t = y / 255.0
        gp[0, y] = _lerp3(top, mid, t / 0.5) if t < 0.5 else _lerp3(mid, bottom, (t - 0.5) / 0.5)
    return g.resize((vw, vh), Image.BILINEAR).convert("RGBA")


def _radial_glow(vw: int, vh: int, cx: float, cy: float, rx: float, ry: float, color: tuple[int, int, int], alpha: int) -> Image.Image:
    gw, gh = 160, 90
    small = Image.new("RGBA", (gw, gh), (0, 0, 0, 0))
    p = small.load()
    for y in range(gh):
        for x in range(gw):
            dx = ((x / (gw - 1)) * vw - cx) / rx
            dy = ((y / (gh - 1)) * vh - cy) / ry
            d = math.hypot(dx, dy)
            a = max(0.0, 1.0 - d) ** 2.4 * alpha
            p[x, y] = (color[0], color[1], color[2], int(a))
    return small.resize((vw, vh), Image.BICUBIC)


def render_moon(size: int) -> Image.Image:
    """Warm paper crescent with a soft halo (RGBA)."""
    S = size * 3
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    halo = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    hd = ImageDraw.Draw(halo)
    for r, a in ((S * 0.48, 16), (S * 0.36, 26), (S * 0.27, 40)):
        hd.ellipse([S / 2 - r, S / 2 - r, S / 2 + r, S / 2 + r], fill=AMBER + (a,))
    halo = halo.filter(ImageFilter.GaussianBlur(S * 0.04))
    img.alpha_composite(halo)
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    rr = S * 0.26
    ld.ellipse([S / 2 - rr, S / 2 - rr, S / 2 + rr, S / 2 + rr], fill=IVORY + (255,))
    cut = Image.new("L", (S, S), 0)
    cd = ImageDraw.Draw(cut)
    cx2, cy2, cr = S * 0.58, S * 0.42, rr * 0.92
    cd.ellipse([cx2 - cr, cy2 - cr, cx2 + cr, cy2 + cr], fill=255)
    mask = layer.split()[3]
    cut_l = cut.load()
    lay_l = layer.load()
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    op = out.load()
    for y in range(S):
        for x in range(S):
            a = mask.getpixel((x, y))
            if a and not cut_l[x, y]:
                op[x, y] = lay_l[x, y]
    img.alpha_composite(out)
    return img.resize((size, size), Image.LANCZOS)


_BG_CACHE: dict[tuple[int, int], Image.Image] = {}


def make_background(vw: int, vh: int, layout: dict[str, Any]) -> Image.Image:
    key = (vw, vh)
    if key in _BG_CACHE:
        return _BG_CACHE[key]
    base = _vgradient(vw, vh, INK_0, INK_1, (4, 6, 11))
    # One warm lamp glow low-left and a faint cool lift upper-right.
    base.alpha_composite(_radial_glow(vw, vh, layout["ox"] + layout["pw"] * 0.20, layout["oy"] + layout["ph"] * 0.92,
                                     layout["pw"] * 0.55, layout["ph"] * 0.62, AMBER, 58))
    base.alpha_composite(_radial_glow(vw, vh, layout["ox"] + layout["pw"] * 0.86, layout["oy"] + layout["ph"] * 0.02,
                                     layout["pw"] * 0.55, layout["ph"] * 0.55, SKY, 24))
    # Vignette
    vg = Image.new("RGBA", (64, 36), (0, 0, 0, 0))
    vp = vg.load()
    for y in range(36):
        for x in range(64):
            dx = abs(x / 63.0 - 0.5) * 2
            dy = abs(y / 35.0 - 0.5) * 2
            d = math.hypot(dx, dy)
            vp[x, y] = (0, 0, 0, int(max(0.0, d - 0.58) * 300))
    base.alpha_composite(vg.resize((vw, vh), Image.BICUBIC))

    # Moon crescent
    moon_size = max(86, int(layout["ph"] * 0.105))
    moon = render_moon(moon_size)
    mx, my = int(layout["ox"] + layout["pw"] * 0.535), int(layout["oy"] + layout["ph"] * 0.055)
    base.alpha_composite(moon, (max(0, mx), max(0, my)))

    # PIN panel (baked into the background for crisp hairlines and a quiet tonal step)
    d = ImageDraw.Draw(base, "RGBA")
    px, py, pw, ph = layout["panel"]
    d.rounded_rectangle([px, py, px + pw, py + ph], radius=layout["panel_radius"], fill=INK_2 + (238,), outline=LINE + (255,), width=2)
    d.line([(px + 36, py + 2), (px + pw - 36, py + 2)], fill=(60, 78, 104, 255), width=2)
    # Soft top sheen inside panel
    sheen = Image.new("RGBA", (int(pw), int(ph * 0.42)), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sheen)
    for i in range(int(ph * 0.42)):
        a = int(16 * (1 - i / (ph * 0.42)) ** 2)
        sd.line([(0, i), (int(pw), i)], fill=(255, 255, 255, a))
    pmask = Image.new("L", (int(pw), int(ph)), 0)
    ImageDraw.Draw(pmask).rounded_rectangle([0, 0, int(pw) - 1, int(ph) - 1], radius=layout["panel_radius"] - 2, fill=255)
    base.paste(sheen, (int(px), int(py)), Image.composite(sheen.split()[3], Image.new("L", sheen.size, 0), pmask.crop((0, 0, sheen.width, sheen.height))))
    # Panel footer hairline
    d = ImageDraw.Draw(base, "RGBA")
    fy = py + ph - int(ph * 0.115)
    d.line([(px + 40, fy), (px + pw - 40, fy)], fill=LINE + (255,), width=1)
    _BG_CACHE[key] = base
    return base


def compute_layout(vx: int, vy: int, vw: int, vh: int, primary_w: int, primary_h: int) -> dict[str, Any]:
    ox = (primary_w // 2 - vx) - primary_w // 2  # local canvas x of primary screen left edge
    oy = (primary_h // 2 - vy) - primary_h // 2
    pw, ph = primary_w, primary_h
    fx = ox + pw * 0.335
    ring_cy = oy + ph * 0.575
    ring_r = int(ph * 0.225)
    panel_w = int(pw * 0.325)
    panel_h = int(ph * 0.68)
    panel_x = int(ox + pw * 0.605)
    panel_y = int(oy + (ph - panel_h) / 2)
    radius = max(30, int(ph * 0.0375))
    col_gap = int(ph * 0.098)
    row_gap = int(ph * 0.096)
    cx_panel = panel_x + panel_w // 2
    first_row = panel_y + int(panel_h * 0.335)
    keys = {}
    rows = [["1", "2", "3"], ["4", "5", "6"], ["7", "8", "9"], ["⌫", "0", "OK"]]
    keypad_local: dict[str, tuple[int, int]] = {}
    for ri, row in enumerate(rows):
        for ci, key in enumerate(row):
            lx = int(cx_panel + (ci - 1) * col_gap)
            ly = int(first_row + ri * row_gap)
            keys[key] = (int(vx + lx), int(vy + ly))
            keypad_local[key] = (lx, ly)
    kxs = [p[0] for p in keypad_local.values()]
    kys = [p[1] for p in keypad_local.values()]
    avoid_rect = (min(kxs) - radius - 26, min(kys) - radius - 26,
                  (max(kxs) - min(kxs)) + 2 * (radius + 26), (max(kys) - min(kys)) + 2 * (radius + 26))
    return {
        "vx": vx, "vy": vy, "vw": vw, "vh": vh, "ox": ox, "oy": oy, "pw": pw, "ph": ph,
        "focal_x": fx, "title_y": oy + ph * 0.175, "title_px": max(40, int(ph * 0.080)),
        "ring_x": fx, "ring_y": ring_cy, "ring_r": ring_r,
        "clock_px": max(42, int(ph * 0.090)), "sub_clock_px": max(16, int(ph * 0.021)),
        "panel": (panel_x, panel_y, panel_w, panel_h), "panel_radius": max(18, int(ph * 0.026)),
        "panel_cx": cx_panel, "panel_py": panel_y, "panel_ph": panel_h,
        "panel_title_y": panel_y + int(panel_h * 0.075),
        "dots_y": panel_y + int(panel_h * 0.155),
        "msg_y": panel_y + int(panel_h * 0.235),
        "hint_y": panel_y + panel_h - int(panel_h * 0.055),
        "key_radius": radius, "col_gap": col_gap, "row_gap": row_gap, "first_row": first_row,
        "keys": keys, "keypad_local": keypad_local, "avoid_rect": avoid_rect,
        "bulb_x": ring_cy, "bulb_y": ring_cy,
    }


# ---------------------------------------------------------------------------
# Local control channel client (unchanged protocol)
# ---------------------------------------------------------------------------


class ControlWorker(threading.Thread):
    """Background thread: polls /lock/ui-state and executes UI commands."""

    def __init__(self, data_dir: Path, mode: str):
        super().__init__(name="lock-ui-control", daemon=True)
        self.data_dir = data_dir
        self.mode = mode
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.latest: Optional[dict] = None
        self.connected = False
        self.last_ok = 0.0
        self.commands: "queue.Queue[tuple[str, dict]]" = queue.Queue()
        self.responses: "queue.Queue[tuple[str, Optional[dict]]]" = queue.Queue()
        self._runtime: Optional[dict] = None
        self._runtime_sig: Optional[tuple] = None
        self.tasks_done = 0

    def stop(self) -> None:
        self._stop.set()

    def snapshot(self) -> tuple[Optional[dict], bool, float]:
        with self._lock:
            return (self.latest, self.connected, self.last_ok)

    def send_command(self, kind: str, payload: dict) -> None:
        self.commands.put((kind, payload))

    def _reload_runtime(self) -> None:
        try:
            path = self.data_dir / "runtime.json"
            st = path.stat()
            sig = (st.st_mtime_ns, st.st_size)
            if sig != self._runtime_sig:
                data = json.loads(path.read_text(encoding="utf-8"))
                self._runtime = {"port": int(data["port"]), "token": str(data["token"]), "pid": data.get("pid")}
                self._runtime_sig = sig
        except Exception:
            pass

    def _http(self, method: str, path: str, body: Optional[dict] = None, timeout: float = 1.2) -> Optional[dict]:
        rt = self._runtime
        if not rt:
            return None
        conn = None
        try:
            conn = http.client.HTTPConnection("127.0.0.1", rt["port"], timeout=timeout)
            data = json.dumps(body or {}).encode("utf-8")
            conn.request(method, path, body=data, headers={"X-Control-Token": rt["token"], "Content-Type": "application/json"})
            resp = conn.getresponse()
            raw = resp.read()
            if resp.status != 200:
                return None
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return None
        finally:
            try:
                if conn:
                    conn.close()
            except Exception:
                pass

    def run(self) -> None:
        while not self._stop.is_set():
            self._reload_runtime()
            try:
                state = self._http("GET", "/lock/ui-state")
            except Exception:
                state = None
            now = time.time()
            with self._lock:
                if state is not None:
                    self.latest = state
                    self.connected = True
                    self.last_ok = now
                elif now - self.last_ok > 1.0:
                    self.connected = False
            for _ in range(8):
                try:
                    kind, payload = self.commands.get_nowait()
                except queue.Empty:
                    break
                if kind == "unlock":
                    resp = self._http("POST", "/lock/ui-unlock", {"secret": payload.get("secret", "")}, timeout=2.0)
                elif kind == "shown":
                    resp = self._http("POST", "/lock/ui-shown", {"ids": payload.get("ids", [])}, timeout=1.5)
                else:
                    resp = None
                self.tasks_done += 1
                self.responses.put((kind, resp))
            self._stop.wait(0.3)


# ---------------------------------------------------------------------------
# Chat message overlay manager (text / stickers / photos, per-message TTL)
# ---------------------------------------------------------------------------


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _win_raise_no_activate(top: "tk.Toplevel") -> None:
    """Put a topmost message card above the lock canvas without stealing keyboard focus."""
    try:
        hwnd = int(top.wm_frame(), 16)
        u32 = native.user32
        u32.SetWindowPos.argtypes = [
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, ctypes.c_uint,
        ]
        u32.SetWindowPos.restype = ctypes.c_int
        # HWND_TOPMOST = -1; SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE = 0x0013
        u32.SetWindowPos(ctypes.c_void_p(hwnd), ctypes.c_void_p(-1), 0, 0, 0, 0, 0x0013)
    except Exception:
        try:
            top.lift()
        except Exception:
            pass


class ActiveMessage:
    __slots__ = ("msg_id", "text", "kind", "sticker", "top", "image", "label", "x", "y", "w", "h",
                 "shown_local", "expires_local", "ttl", "anim_done")

    def __init__(self, msg_id, text, kind, sticker, top, image, label, x, y, w, h, shown_local, expires_local, ttl):
        self.msg_id = msg_id
        self.text = text
        self.kind = kind
        self.sticker = sticker
        self.top = top
        self.image = image
        self.label = label
        self.x = x
        self.y = y
        self.w = w
        self.h = h
        self.shown_local = shown_local
        self.expires_local = expires_local
        self.ttl = ttl
        self.anim_done = False


class MessageManager:
    def __init__(self, root: tk.Tk, vx: int, vy: int, vw: int, vh: int, primary_local: tuple[int, int, int, int],
                 on_shown, avoid_rects_fn=None):
        self.root = root
        self.vx, self.vy, self.vw, self.vh = vx, vy, vw, vh
        self.primary_local = primary_local
        self.on_shown = on_shown
        self.avoid_rects_fn = avoid_rects_fn
        self.active: dict[str, ActiveMessage] = {}
        self.shown_ids: set[str] = set()
        self.color_idx = 0
        self._pad = max(18, int(min(vw, vh) * 0.028))
        self._sticker_cache: dict[str, Image.Image] = {}
        # Over the desktop, soft RGBA shadows in a Toplevel with -transparentcolor can turn
        # into a faint rectangular box; disable baked shadows there (kept on the lock screen).
        self.soft_shadow = True

    def alive_count(self) -> int:
        return len(self.active)

    def active_public(self) -> list[dict]:
        out = []
        for m in self.active.values():
            out.append({
                "id": m.msg_id, "text": m.text, "kind": m.kind, "sticker": m.sticker,
                "x": m.x + self.vx, "y": m.y + self.vy, "w": m.w, "h": m.h,
                "shown_local": m.shown_local, "expires_local": m.expires_local, "ttl": m.ttl,
            })
        return out

    def _overlap_area(self, a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> int:
        x1 = max(a[0], b[0])
        y1 = max(a[1], b[1])
        x2 = min(a[0] + a[2], b[0] + b[2])
        y2 = min(a[1] + a[3], b[1] + b[3])
        if x2 <= x1 or y2 <= y1:
            return 0
        return (x2 - x1) * (y2 - y1)

    def _choose_position(self, w: int, h: int) -> Optional[tuple[int, int]]:
        """Stack messages in two anchored columns so existing cards never fragment free space."""
        fixed_avoid: list[tuple[int, int, int, int]] = []
        if self.avoid_rects_fn:
            try:
                fixed_avoid.extend(self.avoid_rects_fn() or [])
            except Exception:
                pass
        avoid: list[tuple[int, int, int, int]] = list(fixed_avoid)
        for m in self.active.values():
            avoid.append((m.x, m.y, m.w, m.h))
        margin = self._pad
        gap = 16
        max_y = max(margin, self.vh - h - margin)

        def column_candidate(x: int) -> Optional[tuple[int, int]]:
            blocked: list[tuple[float, float]] = []
            for ox, oy, ow, oh in avoid:
                if x < ox + ow + gap and x + w + gap > ox:
                    blocked.append((oy - gap, oy + oh + gap))
            blocked.sort()
            merged: list[tuple[float, float]] = []
            for a, b in blocked:
                if merged and a <= merged[-1][1]:
                    merged[-1] = (merged[-1][0], max(merged[-1][1], b))
                else:
                    merged.append((a, b))
            cursor = float(margin)
            limit = float(self.vh - margin)
            for a, b in merged:
                if a - cursor >= h:
                    top = cursor
                    slack = max(0, int(a - cursor - h))
                    if int(cursor) == margin:
                        top += random.randint(0, min(20, slack))
                    return int(x), int(min(top, max_y))
                cursor = max(cursor, b)
            if limit - cursor >= h:
                top = cursor
                slack = max(0, int(limit - cursor - h))
                if int(cursor) == margin:
                    top += random.randint(0, min(20, slack))
                return int(x), int(min(top, max_y))
            return None

        # Anchored columns: screen edges plus the free columns left/right of fixed obstacles
        # (PIN panel, keypad). Messages never cover the PIN panel and never stack on each other.
        xs: set[int] = {margin, self.vw - margin - w}
        for ox, _oy, ow, _oh in fixed_avoid[:2]:
            xs.add(int(ox - gap * 2 - w))
            xs.add(int(ox + ow + gap * 2))
        candidates: list[tuple[int, int]] = []
        for x in xs:
            if x >= margin and x + w <= self.vw - margin:
                pos = column_candidate(x)
                if pos is not None:
                    candidates.append(pos)
        if candidates:
            # Keep the right half (clock, PIN panel) clean: fill the leftmost column
            # top-to-bottom first, then the next free column.
            candidates.sort(key=lambda p: (p[0], p[1]))
            return candidates[0]

        def overlaps(x: int, y: int) -> bool:
            x1, y1, x2, y2 = x - gap, y - gap, x + w + gap, y + h + gap
            for ox, oy, ow, oh in avoid:
                if x1 < ox + ow and x2 > ox and y1 < oy + oh and y2 > oy:
                    return True
            return False

        y = margin
        while y <= max_y:
            x = margin
            while x <= self.vw - w - margin:
                if not overlaps(x, y):
                    return x, y
                x += 20
            y += 20
        return None

    def sync(self, messages: list[dict], ttl_ok: bool = True) -> bool:
        now = time.time()
        newly_shown: list[str] = []
        for m in messages:
            if not isinstance(m, dict):
                continue
            msg_id = str(m.get("id") or "")
            kind = str(m.get("kind") or "text")
            text = str(m.get("text") or "").strip()
            if not msg_id:
                continue
            if kind == "text" and not text:
                continue
            if kind == "sticker" and str(m.get("sticker") or "") not in STICKER_NAMES:
                continue
            if kind == "photo" and not m.get("image_path"):
                continue
            if msg_id in self.active or msg_id in self.shown_ids:
                continue
            if m.get("shown_at"):
                continue
            ttl = _clamp(float(m.get("ttl_sec") or 120.0), 5.0, 86400.0)
            created = float(m.get("created_at") or now)
            if now - created > ttl + 10.0:
                continue
            if not self._show(msg_id, m, ttl, now):
                continue
            self.shown_ids.add(msg_id)
            newly_shown.append(msg_id)
            self.color_idx += 1
        if newly_shown and self.on_shown:
            try:
                self.on_shown(newly_shown)
            except Exception:
                pass
        return bool(newly_shown)

    def _load_sticker(self, name: str) -> Optional[Image.Image]:
        if name in self._sticker_cache:
            return self._sticker_cache[name]
        p = _sticker_path(name)
        if p is None:
            return None
        try:
            im = Image.open(p).convert("RGBA")
            self._sticker_cache[name] = im
            return im
        except Exception:
            return None

    def _compose_message(self, m: dict) -> Optional[Image.Image]:
        kind = str(m.get("kind") or "text")
        text = str(m.get("text") or "").strip()
        scale = _clamp(float(m.get("text_scale") or 1.0), 0.6, 1.8)
        min_dim = min(self.vw, self.vh)
        base_px = max(22, int(min_dim * 0.042 * scale))
        # Two text columns fit left of the PIN panel (panel starts at 60.5% of width).
        max_w = max(240, int(self.vw * 0.27 * _clamp(scale, 0.85, 1.25)))
        max_h = max(120, int(self.vh * 0.44))
        max_w = min(max_w, self.vw - self._pad * 2)
        if kind == "text":
            px = base_px
            img = render_text_block(text, px, TEXT_COLORS[self.color_idx % len(TEXT_COLORS)], weight=700, max_width=max_w, shadow=self.soft_shadow)
            while img.height > max_h and px > 18:
                px = max(18, int(px * 0.86))
                img = render_text_block(text, px, TEXT_COLORS[self.color_idx % len(TEXT_COLORS)], weight=700, max_width=max_w, shadow=self.soft_shadow)
            if img.height > max_h:
                sc = max_h / float(img.height)
                img = img.resize((max(1, int(img.width * sc)), max_h), Image.BICUBIC)
            return img
        if kind == "sticker":
            sticker = self._load_sticker(str(m.get("sticker") or ""))
            if sticker is None:
                return None
            size = int(min_dim * 0.185 * _clamp(scale, 0.75, 1.35))
            st = sticker.resize((size, size), Image.LANCZOS)
            caption = None
            if text:
                cpx = max(20, int(min_dim * 0.034 * scale))
                cmax = max(200, min(max_w, int(size * 1.9)))
                caption = render_text_block(text, cpx, IVORY, weight=600, max_width=cmax, align="center", shadow=self.soft_shadow)
            total_w = max(st.width, caption.width if caption else 0) + 8
            total_h = st.height + (caption.height + 6 if caption else 0) + 8
            img = Image.new("RGBA", (total_w, total_h), (0, 0, 0, 0))
            img.alpha_composite(st, ((total_w - st.width) // 2, 0))
            if caption:
                img.alpha_composite(caption, ((total_w - caption.width) // 2, st.height + 6))
            return img
        # photo
        path = str(m.get("image_path") or "")
        try:
            with Image.open(path) as src:
                photo = src.convert("RGBA")
        except Exception as exc:
            log.debug("Could not open chat photo %s: %s", path, exc)
            return None
        # Keep the photo card left of the countdown digits (dial centre = 33.5% of width).
        pw_max = int(self.vw * 0.17)
        ph_max = int(self.vh * 0.24)
        photo.thumbnail((pw_max, ph_max), Image.LANCZOS)
        pad = 12
        cap = None
        if text:
            cpx = max(20, int(min_dim * 0.034 * scale))
            cap = render_text_block(text, cpx, IVORY, weight=600, max_width=max(200, photo.width), align="left", shadow=self.soft_shadow)
        card_w = max(photo.width, cap.width if cap else 0) + pad * 2
        card_h = photo.height + pad * 2 + (cap.height + 4 if cap else 0)
        card = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
        cd = ImageDraw.Draw(card)
        cd.rounded_rectangle([0, 0, card_w - 1, card_h - 1], radius=22, fill=INK_2 + (250,), outline=LINE + (255,), width=2)
        # Rounded photo mask
        pm = Image.new("L", photo.size, 0)
        ImageDraw.Draw(pm).rounded_rectangle([0, 0, photo.width - 1, photo.height - 1], radius=14, fill=255)
        card.paste(photo, ((card_w - photo.width) // 2, pad), pm)
        if cap:
            card.alpha_composite(cap, (pad - 2, pad + photo.height + 2))
        if not self.soft_shadow:
            return card
        # Soft neutral shadow behind the card
        shadow = Image.new("RGBA", (card_w + 28, card_h + 28), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle([14, 18, 14 + card_w, 18 + card_h], radius=24, fill=(0, 0, 0, 130))
        shadow = shadow.filter(ImageFilter.GaussianBlur(9))
        shadow.alpha_composite(card, (14, 14))
        return shadow

    def _show(self, msg_id: str, m: dict, ttl: float, now: float) -> bool:
        image = self._compose_message(m)
        if image is None:
            return False
        w, h = image.size
        if w > self.vw - self._pad * 2:
            w = self.vw - self._pad * 2
            image = image.resize((w, h), Image.BICUBIC)
        pos = self._choose_position(w, h)
        if pos is None:
            log.info("Chat message %s deferred: no free non-overlapping screen space", msg_id)
            return False
        x, y = pos
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        try:
            top.attributes("-transparentcolor", "#010203")
        except Exception:
            pass
        top.configure(bg="#010203", highlightthickness=0, bd=0)
        top.geometry(f"{w}x{h}+{self.vx + x}+{self.vy + y}")
        photo = ImageTk.PhotoImage(image)
        label = tk.Label(top, image=photo, bg="#010203", bd=0, highlightthickness=0, padx=0, pady=0)
        label.image = photo  # type: ignore[attr-defined]
        label.pack(fill="both", expand=True)
        try:
            top.attributes("-alpha", 0.0)
        except Exception:
            pass
        top.update_idletasks()
        top.deiconify()
        _win_raise_no_activate(top)
        # A freshly mapped Toplevel can become the active window and swallow the first
        # click on the lock keypad; give activation back to the lock root immediately.
        try:
            self.root.focus_force()
            self.root.after(20, self.root.focus_force)
        except Exception:
            pass
        expires = now + ttl
        text = str(m.get("text") or "").strip()
        self.active[msg_id] = ActiveMessage(msg_id, text, str(m.get("kind") or "text"), str(m.get("sticker") or "") or None,
                                            top, photo, label, x, y, w, h, now, expires, ttl)
        log.info("Showing chat message %s (%s) at (%d,%d) size %dx%d ttl=%.0fs", msg_id, m.get("kind") or "text", x, y, w, h, ttl)
        return True

    def update(self, now: float) -> None:
        for msg_id, m in list(self.active.items()):
            remaining = m.expires_local - now
            if remaining <= 0:
                self._destroy(m)
                self.active.pop(msg_id, None)
                continue
            elapsed = now - m.shown_local
            # Short scale/settle entrance (0.26s); positions in active_public stay final.
            if elapsed < 0.26:
                t = _clamp(elapsed / 0.26, 0.0, 1.0)
                e = 1.0 - (1.0 - t) ** 3
                frac = 0.94 + 0.06 * e
                dw = m.w * frac
                dh = m.h * frac
                dx = m.x + (m.w - dw) / 2
                dy = m.y + (m.h - dh) / 2
                try:
                    m.top.geometry(f"{int(dw)}x{int(dh)}+{int(self.vx + dx)}+{int(self.vy + dy)}")
                except Exception:
                    pass
            elif not m.anim_done:
                m.anim_done = True
                try:
                    m.top.geometry(f"{m.w}x{m.h}+{self.vx + m.x}+{self.vy + m.y}")
                except Exception:
                    pass
            fade_in = min(1.0, elapsed / 0.42) if elapsed >= 0 else 0.0
            fade_out = min(1.0, remaining / 0.90) if remaining < 0.90 else 1.0
            alpha = _clamp(fade_in * fade_out, 0.0, 1.0)
            try:
                m.top.attributes("-alpha", round(alpha, 3))
            except Exception:
                pass

    def raise_all(self) -> None:
        for m in list(self.active.values()):
            try:
                m.top.attributes("-topmost", True)
                _win_raise_no_activate(m.top)
            except Exception:
                pass

    @staticmethod
    def _destroy(m: ActiveMessage) -> None:
        try:
            m.top.destroy()
        except Exception:
            pass

    def destroy_all(self) -> None:
        for m in list(self.active.values()):
            self._destroy(m)
        self.active.clear()


# ---------------------------------------------------------------------------
# Keyboard hook (blocks task-switching shortcuts; never touches Ctrl+Alt+Del)
# ---------------------------------------------------------------------------

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
VK_TAB = 0x09
VK_ESCAPE = 0x1B
VK_F4 = 0x73
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_APPS = 0x5D
VK_MENU = 0x12
VK_CONTROL = 0x11
VK_SHIFT = 0x10

LRESULT = ctypes.c_ssize_t
HHOOK = ctypes.c_void_p
HOOKPROC = ctypes.CFUNCTYPE(LRESULT, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", ctypes.c_uint32),
        ("scanCode", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class KeyboardBlockHook:
    """Low-level keyboard hook that swallows Win/Alt+Tab/Alt+F4/Ctrl+Esc shortcuts."""

    def __init__(self):
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._hook = None
        self._proc_ref = None
        self._tid = 0
        self.blocked_count = 0

    @staticmethod
    def _down(vk: int) -> bool:
        try:
            return bool(native.user32.GetAsyncKeyState(vk) & 0x8000)
        except Exception:
            return False

    def _should_block(self, vk: int) -> bool:
        if vk in (VK_LWIN, VK_RWIN, VK_APPS):
            return True
        if vk == VK_TAB and self._down(VK_MENU):
            return True
        if vk == VK_ESCAPE and (self._down(VK_MENU) or self._down(VK_CONTROL)):
            return True
        if vk == VK_ESCAPE and self._down(VK_CONTROL) and self._down(VK_SHIFT):
            return True
        if vk == VK_F4 and self._down(VK_MENU):
            return True
        return False

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="lock-key-hook", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            if self._tid:
                native.user32.PostThreadMessageW(self._tid, 0x0012, 0, 0)
        except Exception:
            pass
        try:
            if self._hook:
                native.user32.UnhookWindowsHookEx(self._hook)
        except Exception:
            pass

    def _run(self) -> None:
        try:
            user32 = native.user32
            kernel32 = native.kernel32
            self._tid = int(kernel32.GetCurrentThreadId())
            user32.SetWindowsHookExW.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
            user32.SetWindowsHookExW.restype = ctypes.c_void_p
            user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t]
            user32.CallNextHookEx.restype = LRESULT
            user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
            user32.PostThreadMessageW.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t, ctypes.c_ssize_t]
            user32.GetMessageW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32]
            user32.GetMessageW.restype = ctypes.c_int

            def low_level_proc(nCode, wParam, lParam):
                try:
                    if nCode >= 0 and wParam in (WM_KEYDOWN, WM_SYSKEYDOWN) and lParam:
                        kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                        if self._should_block(int(kb.vkCode)):
                            self.blocked_count += 1
                            return 1
                except Exception:
                    pass
                return user32.CallNextHookEx(self._hook, nCode, wParam, lParam)

            self._proc_ref = HOOKPROC(low_level_proc)
            self._hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, ctypes.cast(self._proc_ref, ctypes.c_void_p), kernel32.GetModuleHandleW(None), 0)
            if not self._hook:
                log.warning("SetWindowsHookExW(WH_KEYBOARD_LL) failed: %s", ctypes.get_last_error())
                return
            msg = ctypes.create_string_buffer(96)
            while not self._stop.is_set():
                res = user32.GetMessageW(msg, None, 0, 0)
                if res <= 0:
                    break
        except Exception as exc:
            log.warning("Keyboard hook thread failed: %s", exc)


# ---------------------------------------------------------------------------
# Lock window
# ---------------------------------------------------------------------------


class LockApp:
    def __init__(self, mode: str, data_dir: Path):
        self.mode = mode
        self.data_dir = data_dir
        self.ttl_default = 120.0
        if os.environ.get("BYEBYEDIMA_TEST_MODE") == "1":
            try:
                self.ttl_default = float(os.environ.get("BYEBYEDIMA_MESSAGE_TTL_SEC", "120"))
            except ValueError:
                self.ttl_default = 120.0

        user32 = native.user32
        try:
            vx, vy = int(user32.GetSystemMetrics(76)), int(user32.GetSystemMetrics(77))
            vw, vh = max(800, int(user32.GetSystemMetrics(78))), max(600, int(user32.GetSystemMetrics(79)))
            primary_w, primary_h = int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))
        except Exception:
            vx = vy = 0
            vw, vh = 1920, 1080
            primary_w, primary_h = vw, vh
        self.vx, self.vy, self.vw, self.vh = vx, vy, vw, vh
        self.primary_w, self.primary_h = primary_w, primary_h
        self.layout = compute_layout(vx, vy, vw, vh, primary_w, primary_h)

        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("WinSysHost Lock" if mode == "lock" else "WinSysHost Chat")
        self.root.configure(bg=BLACK)
        self.root.protocol("WM_DELETE_WINDOW", lambda: None)

        self.worker = ControlWorker(data_dir, mode)
        self.worker.start()

        self._closing = False
        self._started = time.time()
        self._last_state: Optional[dict] = None
        self._disconnected_since: Optional[float] = None
        self._unlock_sent = False
        self._buffer = ""
        self._pin_len = 4
        self._pin_message = ""
        self._pin_message_color = HEX_CORAL
        self._pin_blocked_until = 0.0
        self._keypad_centers: dict[str, tuple[int, int]] = {}
        self._key_items: dict[str, dict[str, Any]] = {}
        self._key_radius = int(self.layout["key_radius"])
        self._hover_key: Optional[str] = None
        self._last_countdown_text = ""
        self._last_second = -1
        self._last_runtime_write = 0.0
        self._last_taskbar_check = 0.0
        self._last_service_restart = 0.0
        self._exit_confirm_since: Optional[float] = None
        self._messages_idle_since: Optional[float] = None
        self._service_was_connected = False
        self._avoid_rects: list[tuple[int, int, int, int]] = []
        self.hook: Optional[KeyboardBlockHook] = None
        self.messages: Optional[MessageManager] = None
        self._keys_bound = False
        self._frame_hwnd = 0
        self._title_photo: Optional[ImageTk.PhotoImage] = None
        self._clock_photo: Optional[ImageTk.PhotoImage] = None
        self._clock_img_id: Optional[int] = None
        self._clock_anim_start = 0.0
        self._stars: list[dict[str, Any]] = []
        self._dot_items: list[int] = []
        self._dots_extra_item: Optional[int] = None
        self._ring_progress = 0.0
        self._ring_ticks: list[int] = []
        self._ring_arc_id: Optional[int] = None
        self._ring_marker_id: Optional[int] = None
        self._ring_center_texts: list[int] = []
        self._ring_tick_total = 60
        self._last_hover_t = 0.0
        self._shade_cache: dict[str, str] = {}

    # ------------------------------------------------------------------ setup
    def _setup_lock_ui(self) -> None:
        r = self.root
        r.deiconify()
        r.overrideredirect(True)
        r.geometry(f"{self.vw}x{self.vh}+{self.vx}+{self.vy}")
        r.configure(bg=BLACK)
        r.attributes("-topmost", True)
        try:
            r.update_idletasks()
            self._frame_hwnd = int(r.wm_frame(), 16)
            native.force_foreground(self._frame_hwnd)
        except Exception:
            self._frame_hwnd = 0
        self.canvas = tk.Canvas(r, width=self.vw, height=self.vh, highlightthickness=0, bd=0, bg=BLACK)
        self.canvas.pack(fill="both", expand=True)

        lay = self.layout
        self._bg_photo = ImageTk.PhotoImage(make_background(self.vw, self.vh, lay))
        self.canvas.create_image(0, 0, anchor="nw", image=self._bg_photo, tags="bg")

        # ---- Animated starfield ------------------------------------------------
        rng = random.Random(23)
        for i in range(84):
            x = rng.uniform(0, max(1, self.vw))
            y = rng.uniform(0, max(1, self.vh))
            # keep the focal dial and panel calmer
            if abs(x - lay["ring_x"]) < lay["ring_r"] * 0.9 and abs(y - lay["ring_y"]) < lay["ring_r"] * 0.9:
                continue
            px = lay["panel"]
            if px[0] - 20 <= x <= px[0] + px[2] + 20 and px[1] - 20 <= y <= px[1] + px[3] + 20:
                continue
            rad = 1.5 if i % 9 else 2.4
            item = self.canvas.create_oval(x - rad, y - rad, x + rad, y + rad, fill="#253146", outline="", tags="star")
            self._stars.append({"id": item, "phase": rng.uniform(0, math.tau), "speed": rng.uniform(0.5, 1.35), "kind": "dot"})
        for i in range(7):
            x = rng.uniform(0.03, 0.58) * self.vw
            y = rng.uniform(0.06, 0.9) * self.vh
            if abs(x - lay["ring_x"]) < lay["ring_r"] + 40 and abs(y - lay["ring_y"]) < lay["ring_r"] + 40:
                continue
            ln = rng.uniform(4, 8)
            a = self.canvas.create_line(x - ln, y, x + ln, y, fill="#3B4B65", width=1, tags="star")
            b = self.canvas.create_line(x, y - ln, x, y + ln, fill="#3B4B65", width=1, tags="star")
            self._stars.append({"id": (a, b), "phase": rng.uniform(0, math.tau), "speed": rng.uniform(0.35, 0.8), "kind": "cross"})

        # ---- Title: "Пора спать." ------------------------------------------------
        title_img = render_title_image("Пора спать.", int(lay["title_px"]))
        self._title_photo = ImageTk.PhotoImage(title_img)
        self.canvas.create_image(int(lay["focal_x"]), int(lay["title_y"]), anchor="center", image=self._title_photo, tags="title")

        # ---- Night dial (progress ring + ticks) ----------------------------------
        cx, cy, rad = int(lay["ring_x"]), int(lay["ring_y"]), int(lay["ring_r"])
        self._dial_cx, self._dial_cy, self._dial_r = cx, cy, rad
        self.canvas.create_oval(cx - rad, cy - rad, cx + rad, cy + rad, outline="#1B2638", width=2, tags="dial")
        for i in range(self._ring_tick_total):
            ang = math.radians(-90 + i * 360.0 / self._ring_tick_total)
            major = (i % 5 == 0)
            r1 = rad - (24 if major else 15)
            r2 = rad - 4
            item = self.canvas.create_line(
                cx + math.cos(ang) * r1, cy + math.sin(ang) * r1,
                cx + math.cos(ang) * r2, cy + math.sin(ang) * r2,
                fill="#243248", width=3 if major else 2, capstyle="round", tags="dial",
            )
            self._ring_ticks.append(item)
        # Soft halo track and amber progress arc (Tk angles: 0 = 3 o'clock, counter-clockwise).
        self.canvas.create_arc(cx - rad - 18, cy - rad - 18, cx + rad + 18, cy + rad + 18, start=0, extent=359.9,
                               style="arc", outline="#131C2B", width=2, tags="dial")
        self._ring_arc_id = self.canvas.create_arc(cx - rad - 3, cy - rad - 3, cx + rad + 3, cy + rad + 3,
                                                   start=90.0, extent=0.1, style="arc", outline=HEX_AMBER, width=7, tags="dial")
        self._ring_marker_id = self.canvas.create_oval(cx - 9, cy - rad - 9, cx + 9, cy - rad + 9, fill=HEX_AMBER_HI, outline="", tags="dial")
        self._ring_glow_id = self.canvas.create_oval(cx - 19, cy - rad - 19, cx + 19, cy - rad + 19, fill="", outline="#6B4C25", width=2, tags="dial")

        # ---- Sub label under dial -------------------------------------------------
        self._end_label = self.canvas.create_text(
            cx, cy + int(lay["ring_r"] * 0.62), text="", anchor="center", fill=HEX_MUTED,
            font=("Consolas", max(14, int(lay["sub_clock_px"]))), tags="meta",
        )
        # Clock image created on first state update (placeholder text avoids an empty ring).
        self._set_clock_image("--:--:--", initial=True)

        # ---- PIN panel ------------------------------------------------------------
        px, py, pw, ph = lay["panel"]
        self.canvas.create_text(int(lay["panel_cx"]), int(lay["panel_title_y"]), text="PIN родителя", anchor="center",
                                fill=HEX_MUTED, font=("Segoe UI", max(14, int(ph * 0.031))), tags="panel")
        # Dots (up to 6 circles) + "+" for recovery code overflow.
        n_dots = 6
        spacing = max(26, int(ph * 0.058))
        dot_r = max(6, int(ph * 0.011))
        dots_cx = int(lay["panel_cx"]) - (n_dots - 1) * spacing // 2
        dots_y = int(lay["dots_y"])
        for i in range(n_dots):
            dx = dots_cx + i * spacing
            item = self.canvas.create_oval(dx - dot_r, dots_y - dot_r, dx + dot_r, dots_y + dot_r,
                                           fill="", outline="#3C4B64", width=2, tags="dots")
            self._dot_items.append(item)
        self._dots_extra_item = self.canvas.create_text(int(lay["panel_cx"]) + (n_dots - 1) * spacing // 2 + 34, dots_y,
                                                        text="", anchor="center", fill=HEX_AMBER, font=("Consolas", 20), tags="dots")
        self._pin_msg_item = self.canvas.create_text(int(lay["panel_cx"]), int(lay["msg_y"]), text="", anchor="center",
                                                     fill=HEX_CORAL, font=("Segoe UI", max(12, int(ph * 0.022))), width=int(pw * 0.86), tags="msg")

        # ---- Keypad -----------------------------------------------------------------
        rows = [["1", "2", "3"], ["4", "5", "6"], ["7", "8", "9"], ["⌫", "0", "OK"]]
        self._keypad_centers = dict(lay["keys"])
        self._key_items = {}
        for row in rows:
            for key in row:
                self._build_key(key, lay["keypad_local"][key])
        # Footer hint inside panel
        self.canvas.create_text(int(lay["panel_cx"]), int(lay["hint_y"]), text="код из RECOVERY.txt", anchor="center",
                                fill=HEX_DIM, font=("Segoe UI", max(11, int(ph * 0.017))), tags="panel")

        # ---- Minimal status bar -------------------------------------------------------
        sy = self.vh - 38
        self._status_dot = self.canvas.create_oval(40, sy - 5, 50, sy + 5, fill=HEX_MINT, outline="", tags="status")
        self._status_item = self.canvas.create_text(62, sy, text="WinSysHost", anchor="w", fill=HEX_DIM,
                                                    font=("Segoe UI", 13), tags="status")
        self._bottom_right_item = self.canvas.create_text(self.vw - 40, sy, text="", anchor="e", fill=HEX_DIM,
                                                          font=("Consolas", 13), tags="status")

        px, py, pw, ph = lay["panel"]
        panel_avoid = (int(px - 14), int(py - 14), int(pw + 28), int(ph + 28))
        tw, th = title_img.size
        title_avoid = (
            int(lay["focal_x"] - tw / 2 - 10),
            int(lay["title_y"] - th / 2 - 10),
            int(tw + 20),
            int(th + 20),
        )
        self._avoid_rects = [panel_avoid, tuple(int(v) for v in lay["avoid_rect"]), title_avoid]

        # Bindings
        self.canvas.bind("<Button-1>", self._on_canvas_click)
        self.canvas.bind("<Motion>", self._on_canvas_motion)
        r.bind("<KeyPress>", self._on_keypress)
        r.focus_force()
        self.canvas.focus_set()

        self.messages = MessageManager(self.root, self.vx, self.vy, self.vw, self.vh, self._primary_local_rect(),
                                       self._on_messages_shown, avoid_rects_fn=lambda: self._avoid_rects)
        self.hook = KeyboardBlockHook()
        self.hook.start()
        native.set_taskbar_visible(False)
        self._refresh_dots()
        self._write_runtime(force=True)

    def _primary_local_rect(self) -> tuple[int, int]:
        return (int(self.layout["ox"]), int(self.layout["oy"]))

    def _build_key(self, key: str, center: tuple[int, int]) -> None:
        cx, cy = int(center[0]), int(center[1])
        r = self._key_radius
        is_ok = key == "OK"
        fill = HEX_AMBER if is_ok else HEX_KEY
        outline = HEX_AMBER_HI if is_ok else "#2A374B"
        oval = self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r, fill=fill, outline=outline, width=2, tags=("key", f"key_{key}"))
        items: dict[str, Any] = {"oval": oval, "cx": cx, "cy": cy, "key": key}
        if key == "⌫":
            ink = HEX_IVORY
            pts = [(cx + r * 0.36, cy - r * 0.30), (cx - r * 0.16, cy - r * 0.30), (cx - r * 0.48, cy), (cx - r * 0.16, cy + r * 0.30), (cx + r * 0.36, cy + r * 0.30)]
            items["glyph"] = self.canvas.create_line(*[c for p in pts for c in p], fill=ink, width=3, capstyle="round", joinstyle="round", tags=("key", f"key_{key}"))
            items["x1"] = self.canvas.create_line(cx - r * 0.06, cy - r * 0.13, cx + r * 0.2, cy + r * 0.13, fill=ink, width=3, capstyle="round", tags=("key", f"key_{key}"))
            items["x2"] = self.canvas.create_line(cx + r * 0.2, cy - r * 0.13, cx - r * 0.06, cy + r * 0.13, fill=ink, width=3, capstyle="round", tags=("key", f"key_{key}"))
        else:
            tx = self.canvas.create_text(cx, cy - (2 if key.isdigit() else 0), text=key, fill=(BLACK if is_ok else HEX_IVORY),
                                         font=("Segoe UI", int(r * 0.86) if key.isdigit() else int(r * 0.62), "bold" if key.isdigit() else "normal"),
                                         tags=("key", f"key_{key}"))
            items["text"] = tx
        self._key_items[key] = items

    def _key_fill(self, key: str, hovered: bool, pressed: bool = False) -> None:
        it = self._key_items.get(key)
        if not it:
            return
        if key == "OK":
            fill = HEX_AMBER_HI if hovered else HEX_AMBER
            outline = HEX_AMBER_HI
        elif pressed:
            fill = HEX_AMBER
            outline = HEX_AMBER_HI
        elif hovered:
            fill = HEX_KEY_HOVER
            outline = "#4A5D7A"
        else:
            fill = HEX_KEY
            outline = "#2A374B"
        try:
            self.canvas.itemconfigure(it["oval"], fill=fill, outline=outline)
            if "text" in it:
                color = INK_0 if (key == "OK" or pressed) else HEX_IVORY
                self.canvas.itemconfigure(it["text"], fill=("#%02X%02X%02X" % color))
            for g in ("glyph", "x1", "x2"):
                if g in it:
                    color = INK_0 if pressed else HEX_IVORY
                    self.canvas.itemconfigure(it[g], fill=("#%02X%02X%02X" % color))
        except Exception:
            pass

    def _set_clock_image(self, text: str, initial: bool = False) -> None:
        try:
            img = render_clock_image(text, int(self.layout["clock_px"]))
        except Exception:
            return
        self._clock_photo = ImageTk.PhotoImage(img)
        cx = int(self.layout["ring_x"])
        cy = int(self.layout["ring_y"]) - 14
        if self._clock_img_id is None:
            self._clock_img_id = self.canvas.create_image(cx, cy, anchor="center", image=self._clock_photo, tags="clock")
        else:
            self.canvas.itemconfigure(self._clock_img_id, image=self._clock_photo)
        self._clock_base_y = cy
        self._clock_anim_start = 0.0 if initial else time.time()

    def _setup_messages_only(self) -> None:
        r = self.root
        r.withdraw()
        self.canvas = None
        self.messages = MessageManager(self.root, self.vx, self.vy, self.vw, self.vh, (0, 0), self._on_messages_shown, avoid_rects_fn=None)
        self.messages.soft_shadow = False
        self._write_runtime(force=True)

    # ------------------------------------------------------------- callbacks
    def _on_messages_shown(self, ids: list[str]) -> None:
        self.worker.send_command("shown", {"ids": ids})

    def _set_pin_message(self, text: str, color: str = HEX_CORAL) -> None:
        self._pin_message = text
        self._pin_message_color = color
        if self.mode == "lock" and self.canvas is not None:
            try:
                self.canvas.itemconfigure(self._pin_msg_item, text=text, fill=color)
            except Exception:
                pass

    def _refresh_dots(self) -> None:
        if self.mode != "lock" or self.canvas is None:
            return
        n = len(self._buffer)
        for i, item in enumerate(self._dot_items):
            try:
                if i < n:
                    self.canvas.itemconfigure(item, fill=HEX_AMBER, outline=HEX_AMBER)
                else:
                    self.canvas.itemconfigure(item, fill="", outline="#3C4B64")
            except Exception:
                pass
        try:
            self.canvas.itemconfigure(self._dots_extra_item, text=("+" if n > len(self._dot_items) else ""))
        except Exception:
            pass

    def _key_clicked(self, key: str) -> None:
        now = time.time()
        if key == "⌫":
            self._buffer = self._buffer[:-1]
            self._set_pin_message("")
        elif key == "OK":
            self._submit_secret()
        elif key.isdigit():
            if len(self._buffer) < 24:
                self._buffer += key
            self._set_pin_message("")
        self._refresh_dots()
        _ = now

    def _submit_secret(self) -> None:
        if not self._buffer:
            self._set_pin_message("Введите PIN", HEX_AMBER)
            return
        if self._unlock_sent:
            return
        self._unlock_sent = True
        self._set_pin_message("Проверка…", HEX_MUTED)
        self.worker.send_command("unlock", {"secret": self._buffer})

    def _hit_key(self, event) -> Optional[str]:
        if self.canvas is None:
            return None
        x = self.canvas.canvasx(event.x)
        y = self.canvas.canvasy(event.y)
        for key, center in self._keypad_centers.items():
            lx, ly = self.vx + 0, self.vy + 0
            cx, cy = center[0] - lx, center[1] - ly
            if (x - cx) ** 2 + (y - cy) ** 2 <= (self._key_radius + 8) ** 2:
                return key
        return None

    def _on_canvas_click(self, event) -> None:
        if self.mode != "lock" or self.canvas is None:
            return
        key = self._hit_key(event)
        if key is None:
            return
        self._key_fill(key, True, pressed=True)
        self._key_clicked(key)
        self.root.after(130, lambda k=key: self._key_fill(k, self._hover_key == k, pressed=False))

    def _on_canvas_motion(self, event) -> None:
        if self.mode != "lock" or self.canvas is None:
            return
        hover = self._hit_key(event)
        if hover == self._hover_key:
            return
        prev = self._hover_key
        self._hover_key = hover
        if prev:
            self._key_fill(prev, False)
        if hover:
            self._key_fill(hover, True)
        try:
            self.root.configure(cursor="hand2" if hover else "")
        except Exception:
            pass

    def _on_keypress(self, event) -> None:
        if self.mode != "lock":
            return
        keysym = getattr(event, "keysym", "")
        ch = getattr(event, "char", "")
        if keysym in ("Return", "KP_Enter"):
            self._submit_secret()
            return
        if keysym == "BackSpace":
            self._buffer = self._buffer[:-1]
            self._set_pin_message("")
            self._refresh_dots()
            return
        if ch and len(ch) == 1 and (ch.isdigit() or ch.isalpha()):
            if len(self._buffer) < 24:
                self._buffer += ch.upper()
            self._set_pin_message("")
            self._refresh_dots()

    # ------------------------------------------------------------- main loop
    def run(self) -> None:
        if self.mode == "lock":
            self._setup_lock_ui()
        else:
            self._setup_messages_only()
        self._tick_ui()
        try:
            self.root.mainloop()
        finally:
            self._cleanup()

    def _tick_ui(self) -> None:
        if self._closing:
            return
        try:
            self._process()
        except Exception as exc:
            log.exception("Lock UI tick failed: %s", exc)
        if not self._closing:
            self.root.after(60, self._tick_ui)

    def _process(self) -> None:
        now = time.time()
        state, connected, last_ok = self.worker.snapshot()

        while True:
            try:
                kind, resp = self.worker.responses.get_nowait()
            except queue.Empty:
                break
            if kind == "unlock":
                self._unlock_sent = False
                if resp is None:
                    self._set_pin_message("Нет связи с WinSysHost", HEX_AMBER)
                    self._buffer = ""
                    self._refresh_dots()
                elif resp.get("ok"):
                    self._set_pin_message("Готово", HEX_MINT)
                    self._buffer = ""
                    self._refresh_dots()
                else:
                    err = resp.get("error")
                    if err == "locked_out":
                        retry = int(resp.get("retry_in", 30))
                        self._pin_blocked_until = now + retry
                        self._set_pin_message(f"Подождите {retry} с", HEX_AMBER)
                    elif err == "wrong_secret":
                        left = resp.get("attempts_left")
                        self._set_pin_message("Неверный PIN" + (f" · осталось {left}" if left is not None else ""), HEX_CORAL)
                    else:
                        self._set_pin_message("Не удалось проверить", HEX_CORAL)
                    self._buffer = ""
                    self._refresh_dots()

        if self.mode == "lock":
            self._process_lock(now, state, connected, last_ok)
        else:
            self._process_overlay(now, state, connected, last_ok)

    def _update_dial(self, progress: float) -> None:
        p = _clamp(progress, 0.0, 1.0)
        self._ring_progress = p
        cx, cy, rad = self._dial_cx, self._dial_cy, self._dial_r
        try:
            # Tk mis-renders an arc reconfigured to a negative extent; draw the clockwise
            # sweep as a positive extent by moving the starting angle backwards instead.
            deg = max(0.5, 360.0 * p)
            self.canvas.itemconfigure(self._ring_arc_id, start=90.0 - deg, extent=deg)
            # Active ticks (60 ticks around the ring, filled clockwise from the top).
            active = int(round(self._ring_tick_total * p))
            for i, item in enumerate(self._ring_ticks):
                if i < active:
                    self.canvas.itemconfigure(item, fill=HEX_AMBER if i % 5 == 0 else "#B8864B")
                else:
                    self.canvas.itemconfigure(item, fill="#2B3B54" if i % 5 == 0 else "#202D42")
            ang = math.radians(-90.0 + 360.0 * p)
            mx, my = cx + math.cos(ang) * (rad + 3), cy + math.sin(ang) * (rad + 3)
            self.canvas.coords(self._ring_marker_id, mx - 8, my - 8, mx + 8, my + 8)
            self.canvas.coords(self._ring_glow_id, mx - 17, my - 17, mx + 17, my + 17)
        except Exception:
            pass

    def _animate_ambient(self, now: float) -> None:
        # Twinkle only a subset of stars each frame to keep the CPU cost tiny.
        if not self._stars:
            return
        frame = int(now * 12)
        shades = ("#1A2434", "#26354B", "#3B4D68", "#5A6C86", "#8A98AE", "#C9D0DA")
        for k in range(9):
            idx = (frame * 9 + k * 11) % len(self._stars)
            st = self._stars[idx]
            v = 0.5 + 0.5 * math.sin(now * st["speed"] + st["phase"])
            col = shades[min(len(shades) - 1, int(v * len(shades)))]
            try:
                if st["kind"] == "dot":
                    self.canvas.itemconfigure(st["id"], fill=col)
                else:
                    for item in st["id"]:
                        self.canvas.itemconfigure(item, fill=col)
            except Exception:
                pass
        # Countdown arrival settle animation (offset eases out over 0.2 s).
        if self._clock_img_id is not None:
            dt = now - (self._clock_anim_start or now)
            if 0.0 <= dt < 0.22:
                t = dt / 0.22
                e = 1.0 - (1.0 - t) ** 3
                try:
                    self.canvas.coords(self._clock_img_id, int(self.layout["ring_x"]), int(self._clock_base_y + (1.0 - e) * 7.0))
                except Exception:
                    pass
            elif dt >= 0.22:
                try:
                    self.canvas.coords(self._clock_img_id, int(self.layout["ring_x"]), int(self._clock_base_y))
                except Exception:
                    pass
                self._clock_anim_start = 0.0
        # Marker breathing (subtle lamp pulse).
        if self._ring_marker_id is not None:
            try:
                cur = self.canvas.coords(self._ring_marker_id)
                if len(cur) == 4:
                    mx, my = (cur[0] + cur[2]) / 2, (cur[1] + cur[3]) / 2
                    rr = 8.0 + 1.2 * math.sin(now * 2.6)
                    self.canvas.coords(self._ring_marker_id, mx - rr, my - rr, mx + rr, my + rr)
            except Exception:
                pass

    def _process_lock(self, now: float, state: Optional[dict], connected: bool, last_ok: float) -> None:
        c = self.canvas
        if connected and state is not None:
            self._last_state = state
            if not self._service_was_connected:
                log.info("Lock UI connected to service")
            self._service_was_connected = True
            self._disconnected_since = None
            if state.get("locked"):
                self._exit_confirm_since = None
                self._pin_len = int(state.get("pin_len") or 4)
                if self.messages.sync(state.get("messages") or []):
                    # A newly mapped message card may have taken Win32 activation; hand it
                    # back to the lock root so the very next keypad click is never swallowed,
                    # then re-raise the cards above the canvas without activating them.
                    try:
                        if self._frame_hwnd:
                            native.force_foreground(self._frame_hwnd)
                        self.root.focus_force()
                        self.messages.raise_all()
                    except Exception:
                        pass
                end_at = float(state.get("end_at") or 0)
                start_at = float(state.get("start_at") or 0)
                remaining = max(0.0, end_at - now)
                total = max(0.001, end_at - start_at) if end_at > start_at else 0.001
                progress = _clamp(1.0 - remaining / total, 0.0, 1.0)
                self._update_dial(progress)
                h, m, s = int(remaining // 3600), int((remaining % 3600) // 60), int(remaining % 60)
                text = f"{h:02d}:{m:02d}:{s:02d}"
                if text != self._last_countdown_text:
                    self._last_countdown_text = text
                    self._set_clock_image(text)
                try:
                    end_local = time.strftime("%H:%M", time.localtime(end_at))
                    c.itemconfigure(self._end_label, text=f"до {end_local}")
                except Exception:
                    pass
            else:
                if self._exit_confirm_since is None:
                    self._exit_confirm_since = now
                elif now - self._exit_confirm_since > 0.35:
                    log.info("Lock UI exiting: lock is no longer active")
                    self._begin_close()
                    return
        else:
            self._service_was_connected = False
            if self._disconnected_since is None:
                self._disconnected_since = now
            stalled = now - max(last_ok, self._started)
            if stalled > 4.0 and now - self._last_service_restart > 5.0:
                self._last_service_restart = now
                self._try_restart_service()
            if stalled > 45.0:
                log.error("Service unreachable for %.0fs: fail-safe unlock", stalled)
                self._begin_close()
                return
            if self._last_state and self._last_state.get("locked"):
                end_at = float(self._last_state.get("end_at") or 0)
                start_at = float(self._last_state.get("start_at") or 0)
                remaining = max(0.0, end_at - now)
                total = max(0.001, end_at - start_at) if end_at > start_at else 0.001
                self._update_dial(_clamp(1.0 - remaining / total, 0.0, 1.0))
                h, m, s = int(remaining // 3600), int((remaining % 3600) // 60), int(remaining % 60)
                text = f"{h:02d}:{m:02d}:{s:02d}"
                if text != self._last_countdown_text:
                    self._last_countdown_text = text
                    self._set_clock_image(text)
                if remaining <= 0:
                    self._begin_close()
                    return

        # Status dot + tiny current time
        try:
            if connected:
                c.itemconfigure(self._status_item, text="WinSysHost", fill=HEX_DIM)
                c.itemconfigure(self._status_dot, fill=HEX_MINT)
            else:
                c.itemconfigure(self._status_item, text="переподключение", fill=HEX_AMBER)
                c.itemconfigure(self._status_dot, fill=HEX_AMBER)
            c.itemconfigure(self._bottom_right_item, text=time.strftime("%H:%M"))
        except Exception:
            pass

        if now - self._last_taskbar_check > 0.7:
            self._last_taskbar_check = now
            try:
                native.set_taskbar_visible(False)
                # A screamer runs as its own topmost fullscreen window; do not fight it
                # for foreground while it is active. It disappears by itself in a few seconds.
                if not self._screamer_active(now):
                    fg = native.foreground_window()
                    fg_pid = native.window_pid(fg) if fg else 0
                    if fg_pid != os.getpid() and self._frame_hwnd:
                        native.force_foreground(self._frame_hwnd)
                        self.root.attributes("-topmost", True)
                        self.root.lift()
                    if self.root.focus_get() is None:
                        self.root.focus_force()
                    # Message cards are separate topmost windows; keep them above the lock canvas.
                    if self.messages is not None:
                        self.messages.raise_all()
            except Exception:
                pass

        self._animate_ambient(now)
        if self.messages is not None:
            self.messages.update(now)
        self._write_runtime(force=False)

    def _process_overlay(self, now: float, state: Optional[dict], connected: bool, last_ok: float) -> None:
        if connected and state is not None:
            if state.get("locked"):
                if self.messages is not None and self.messages.alive_count() == 0:
                    self._begin_close()
                    return
                if self.messages is not None:
                    for m in list(self.messages.active.values()):
                        m.expires_local = min(m.expires_local, now + 0.4)
            else:
                self.ttl_default = float(state.get("message_ttl_sec") or self.ttl_default)
                self.messages.sync(state.get("messages") or [])
        else:
            if now - max(last_ok, self._started) > 10.0:
                log.info("Chat overlay: service unreachable, exiting")
                self._begin_close()
                return
        if self.messages is not None:
            self.messages.update(now)
            if connected and state is not None and not state.get("locked"):
                if self.messages.alive_count() > 0:
                    self._messages_idle_since = None
                elif self._messages_idle_since is None:
                    self._messages_idle_since = now
                elif now - self._messages_idle_since > 2.5:
                    self._begin_close()
                    return
        self._write_runtime(force=False)

    def _screamer_active(self, now: float) -> bool:
        try:
            data = json.loads((self.data_dir / "screamer_active.json").read_text(encoding="utf-8"))
            return now < float(data.get("expires_at", 0))
        except Exception:
            return False

    def _try_restart_service(self) -> None:
        try:
            from .version import LEGACY_SERVICE_EXE, LEGACY_UI_EXE, SERVICE_EXE, UI_EXE

            exe_self = Path(sys.executable).resolve()
            if exe_self.name.lower() not in {UI_EXE.lower(), LEGACY_UI_EXE.lower()}:
                return
            svc = exe_self.parent / SERVICE_EXE
            if not svc.exists():
                svc = exe_self.parent / LEGACY_SERVICE_EXE
            if not svc.exists():
                return
            env = os.environ.copy()
            env["BYEBYEDIMA_DATA_DIR"] = str(self.data_dir)
            import subprocess

            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen([str(svc), "--autostart", "--data-dir", str(self.data_dir)], env=env, creationflags=flags, close_fds=True)
            log.warning("Lock UI attempted to restart WinSysHost")
        except Exception as exc:
            log.debug("restart service failed: %s", exc)

    def _write_runtime(self, force: bool = False) -> None:
        now = time.time()
        if not force and now - self._last_runtime_write < 0.5:
            return
        self._last_runtime_write = now
        state, connected, _ = self.worker.snapshot()
        data = {
            "pid": os.getpid(),
            "mode": self.mode,
            "started_at": self._started,
            "updated_at": now,
            "connected": connected,
            "locked": bool(state.get("locked")) if state else False,
            "end_at": (state or {}).get("end_at"),
            "remaining_sec": max(0.0, float(((state or {}).get("end_at") or 0)) - now) if (state or {}).get("end_at") else None,
            "active_messages": self.messages.active_public() if self.messages else [],
            "shown_ids": sorted(self.messages.shown_ids) if self.messages else [],
            "keypad": self._keypad_centers,
            "screen": {"vx": self.vx, "vy": self.vy, "vw": self.vw, "vh": self.vh},
            "pin_message": self._pin_message,
            "buffer_len": len(self._buffer),
            "hook_blocked": self.hook.blocked_count if self.hook else 0,
            "ttl_sec": self.ttl_default,
        }
        try:
            target = self.data_dir / "lock" / ("ui_runtime.json" if self.mode == "lock" else "overlay_runtime.json")
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, target)
        except Exception as exc:
            log.debug("Could not write ui runtime: %s", exc)

    def _begin_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        try:
            self.worker.stop()
        except Exception:
            pass
        try:
            if self.hook:
                self.hook.stop()
        except Exception:
            pass
        try:
            if self.messages:
                self.messages.destroy_all()
        except Exception:
            pass
        if self.mode == "lock":
            try:
                native.set_taskbar_visible(True)
            except Exception:
                pass
        try:
            self.root.quit()
            self.root.destroy()
        except Exception:
            pass

    def _cleanup(self) -> None:
        try:
            self.worker.stop()
        except Exception:
            pass
        try:
            if self.hook:
                self.hook.stop()
        except Exception:
            pass
        try:
            if self.mode == "lock":
                native.set_taskbar_visible(True)
        except Exception:
            pass
        try:
            target = self.data_dir / "lock" / ("ui_runtime.json" if self.mode == "lock" else "overlay_runtime.json")
            target.unlink(missing_ok=True)
        except Exception:
            pass
        log.info("Lock UI process (%s) finished", self.mode)


def run_lock_ui(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["lock", "messages"], default="lock")
    parser.add_argument("--data-dir", default=None)
    args, _unknown = parser.parse_known_args(argv)
    data_dir = Path(args.data_dir).expanduser().resolve() if args.data_dir else default_data_dir()
    try:
        setup_logging(data_dir / "logs", level=os.environ.get("BYEBYEDIMA_LOG_LEVEL", "INFO"), console=False)
    except Exception:
        pass
    log.info("Starting WinSysHostUI.exe mode=%s data=%s", args.mode, data_dir)
    try:
        app = LockApp(args.mode, data_dir)
        app.run()
    except Exception:
        log.exception("Lock UI crashed")
        if args.mode == "lock":
            try:
                native.set_taskbar_visible(True)
            except Exception:
                pass
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(run_lock_ui(sys.argv[1:]))
