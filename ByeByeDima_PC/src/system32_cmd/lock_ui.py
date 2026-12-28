"""ByeByeDima Lock UI and chat overlay process (System32_cmd_lock.exe).

Modes:
  --mode lock      full-screen parental lock screen (ByeByeDima Lock) with
                   parent PIN keypad, emergency recovery code input, countdown and
                   animated chat messages (120 s each, random non-overlapping positions);
  --mode messages  lightweight topmost overlay used outside lock mode to show chat
                   messages on the desktop (also 120 s each).

The UI process never decides the schedule by itself: it polls the local control
channel of System32_cmd (127.0.0.1 + token from runtime.json) and exits as soon as
the service reports that the lock is no longer active. If the service becomes
unreachable for a long time the lock fails open (never permanently locks the PC).
"""

from __future__ import annotations

import argparse
import ctypes
import http.client
import json
import os
import queue
import random
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional

# DPI awareness MUST be configured before tkinter/PIL load Tk libraries, otherwise
# Tk caches logical screen metrics (e.g. 1536x864) while Win32 uses physical pixels
# (1920x1080 on 125% scaling) and the lock window would cover only part of the screen.
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import tkinter as tk  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageTk  # noqa: E402

from .config import default_data_dir
from .logging_setup import get_logger, setup_logging
from .security import utc_now_iso
from .win32 import native

log = get_logger("lock_ui")

TRANSPARENT_KEY = "#010203"
PALETTES = [
    [(0xFFE4E6), (0xC4B5FD), (0x7DD3FC), (0x99F6E4)],
    [(0xFDE68A), (0xFCA5A5), (0xF0ABFC), (0xA5B4FC)],
    [(0xBEF264), (0x6EE7B7), (0x67E8F9), (0xA5B4FC)],
    [(0xFBCFE8), (0xF9A8D4), (0xC4B5FD), (0x93C5FD)],
    [(0xFED7AA), (0xFDBA74), (0xFCA5A5), (0xF0ABFC)],
]
TITLE_COLORS = [(0xE9D5FF), (0xA5B4FD), (0x7DD3FC), (0xA5F3FC)]

# Virtual screen metrics indexes
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 76, 77, 78, 79
SM_CXSCREEN, SM_CYSCREEN = 0, 1


# ---------------------------------------------------------------------------
# Resource / font helpers
# ---------------------------------------------------------------------------


def _resource_dir() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        p = Path(base) / "assets"
        if p.exists():
            return p
    return Path(__file__).resolve().parents[2] / "assets"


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


def _hex(c: int) -> tuple[int, int, int]:
    return ((c >> 16) & 0xFF, (c >> 8) & 0xFF, c & 0xFF)


def _color_at(stops: list[tuple[int, int, int]], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    if len(stops) == 1:
        return stops[0]
    pos = t * (len(stops) - 1)
    i = min(int(pos), len(stops) - 2)
    f = pos - i
    a, b = stops[i], stops[i + 1]
    return (
        int(a[0] + (b[0] - a[0]) * f),
        int(a[1] + (b[1] - a[1]) * f),
        int(a[2] + (b[2] - a[2]) * f),
    )


def _gradient(size: tuple[int, int], colors: list[int], offset: float = 0.0, vertical_bias: float = 0.32) -> Image.Image:
    w, h = max(1, size[0]), max(1, size[1])
    sw, sh = 96, 24
    stops = [_hex(c) for c in colors]
    small = Image.new("RGB", (sw, sh))
    px = small.load()
    for y in range(sh):
        for x in range(sw):
            t = (x / (sw - 1)) * (1.0 - vertical_bias) + (y / (sh - 1)) * vertical_bias
            t = (t * 0.82 + offset) % 1.0
            px[x, y] = _color_at(stops, t)
    return small.resize((w, h), Image.BICUBIC).convert("RGBA")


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
            # Very long single word: hard-break by characters.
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


def render_gradient_text(
    text: str,
    px: int,
    colors: list[int],
    weight: int = 800,
    max_width: Optional[int] = None,
    align: str = "center",
    shadow: bool = True,
    offset: float = 0.0,
    line_factor: float = 1.14,
) -> Image.Image:
    """Render text filled with a diagonal gradient and a soft shadow on transparent RGBA."""
    font = _font(px, weight)
    lines = _wrap_lines(text, font, max_width)
    asc, desc = font.getmetrics()
    line_h = int((asc + desc) * line_factor)
    pad = max(10, int(px * 0.22))
    widths: list[float] = []
    for line in lines:
        try:
            widths.append(float(font.getlength(line)))
        except Exception:
            widths.append(float(max(1, len(line) * px * 0.55)))
    text_w = int(max(widths) if widths else 1)
    text_h = max(line_h, line_h * len(lines))
    canvas = Image.new("RGBA", (text_w + pad * 2, text_h + pad * 2 + 8), (0, 0, 0, 0))
    mask = Image.new("L", canvas.size, 0)
    draw = ImageDraw.Draw(mask)
    for i, line in enumerate(lines):
        if align == "center":
            x = pad + (text_w - widths[i]) / 2.0
        elif align == "right":
            x = pad + (text_w - widths[i])
        else:
            x = pad
        draw.text((x, pad + i * line_h), line, font=font, fill=255)
    if shadow:
        shadow_mask = mask.filter(ImageFilter.GaussianBlur(max(2.0, px * 0.06)))
        shadow_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        shadow_layer.putalpha(shadow_mask.point(lambda v: int(v * 0.62)))
        canvas.alpha_composite(shadow_layer, (0, max(2, int(px * 0.05))))
    grad = _gradient(canvas.size, colors, offset=offset)
    grad.putalpha(mask)
    canvas.alpha_composite(grad)
    bbox = canvas.getbbox()
    if bbox:
        canvas = canvas.crop((max(0, bbox[0] - 2), max(0, bbox[1] - 2), min(canvas.width, bbox[2] + 2), min(canvas.height, bbox[3] + 2)))
    return canvas


_BG_CACHE: dict[tuple[int, int], Image.Image] = {}


def make_background(vw: int, vh: int) -> Image.Image:
    key = (vw, vh)
    if key in _BG_CACHE:
        return _BG_CACHE[key]
    # Base deep purple/navy gradient
    base = _gradient((vw, vh), [0x0A0A18, 0x14102E, 0x0B1230, 0x06070F], offset=0.15, vertical_bias=0.55)

    def glow(cx: float, cy: float, radius: float, color: tuple[int, int, int], alpha: int) -> None:
        gw, gh = 128, 72
        small = Image.new("RGBA", (gw, gh), (0, 0, 0, 0))
        p = small.load()
        for y in range(gh):
            for x in range(gw):
                dx = (x / (gw - 1)) * vw - cx
                dy = (y / (gh - 1)) * vh - cy
                dist = ((dx / radius) ** 2 + (dy / radius) ** 2) ** 0.5
                a = max(0.0, 1.0 - dist) ** 2 * alpha
                p[x, y] = (color[0], color[1], color[2], int(a))
        big = small.resize((vw, vh), Image.BICUBIC)
        base.alpha_composite(big)

    glow(vw * 0.18, vh * 0.12, vw * 0.62, (0x4C, 0x1D, 0x95), 130)
    glow(vw * 0.86, vh * 0.30, vw * 0.55, (0x0E, 0x4A, 0x8A), 100)
    glow(vw * 0.55, vh * 0.98, vw * 0.62, (0x5B, 0x21, 0xB6), 95)
    glow(vw * 0.10, vh * 0.85, vw * 0.45, (0x0E, 0x74, 0x90), 70)

    # Vignette
    vig = Image.new("RGBA", (vw, vh), (0, 0, 0, 0))
    vg = Image.new("RGBA", (64, 36), (0, 0, 0, 0))
    vp = vg.load()
    for y in range(36):
        for x in range(64):
            dx = abs(x / 63 - 0.5) * 2
            dy = abs(y / 35 - 0.5) * 2
            d = min(1.0, (dx * dx + dy * dy) ** 0.5)
            vp[x, y] = (0, 0, 0, int(max(0.0, d - 0.55) * 320))
    vig = vg.resize((vw, vh), Image.BICUBIC)
    base.alpha_composite(vig)
    _BG_CACHE[key] = base
    return base


# ---------------------------------------------------------------------------
# Local control channel client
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
            # Keep the last runtime info (service may be restarting) but refresh next loop.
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
            # Execute queued commands (non-blocking for the UI thread).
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
# Chat message overlays
# ---------------------------------------------------------------------------


class ActiveMessage:
    __slots__ = ("msg_id", "text", "top", "image", "label", "x", "y", "w", "h", "shown_local", "expires_local", "ttl")

    def __init__(self, msg_id, text, top, image, label, x, y, w, h, shown_local, expires_local, ttl):
        self.msg_id = msg_id
        self.text = text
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


class MessageManager:
    def __init__(
        self,
        root: tk.Tk,
        vx: int,
        vy: int,
        vw: int,
        vh: int,
        primary_local: tuple[int, int, int, int],
        on_shown,
        avoid_rects_fn=None,
    ):
        self.root = root
        self.vx, self.vy, self.vw, self.vh = vx, vy, vw, vh
        self.primary_local = primary_local
        self.on_shown = on_shown
        self.avoid_rects_fn = avoid_rects_fn
        self.active: dict[str, ActiveMessage] = {}
        self.shown_ids: set[str] = set()
        self.palette_idx = 0
        self._pad = max(18, int(min(vw, vh) * 0.028))

    def alive_count(self) -> int:
        return len(self.active)

    def active_public(self) -> list[dict]:
        out = []
        for m in self.active.values():
            out.append(
                {
                    "id": m.msg_id,
                    "text": m.text,
                    "x": m.x + self.vx,
                    "y": m.y + self.vy,
                    "w": m.w,
                    "h": m.h,
                    "shown_local": m.shown_local,
                    "expires_local": m.expires_local,
                    "ttl": m.ttl,
                }
            )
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
        """Pick a free position for a message of size w x h.

        Messages are stacked in two anchored columns (left-aligned and right-aligned)
        so that existing messages can never fragment the free space. Within each
        column the topmost fitting vertical gap is used (with a small random offset
        for the top gap), and the column itself is chosen randomly. If the columns
        are full, a grid scan looks for any other free spot. If the screen is really
        full, None is returned and the message is retried later (never overlapped).
        """
        avoid: list[tuple[int, int, int, int]] = []
        if self.avoid_rects_fn:
            try:
                avoid.extend(self.avoid_rects_fn() or [])
            except Exception:
                pass
        for m in self.active.values():
            avoid.append((m.x, m.y, m.w, m.h))
        margin = self._pad
        gap = 16
        max_y = max(margin, self.vh - h - margin)

        def column_candidate(x: int) -> Optional[tuple[int, int]]:
            # Vertical intervals blocked by existing messages / protected regions
            # that intersect this column horizontally.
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
                        top += random.randint(0, min(24, slack))
                    return int(x), int(min(top, max_y))
                cursor = max(cursor, b)
            if limit - cursor >= h:
                top = cursor
                slack = max(0, int(limit - cursor - h))
                if int(cursor) == margin:
                    top += random.randint(0, min(24, slack))
                return int(x), int(min(top, max_y))
            return None

        # 1) Two anchored columns: random choice among those that still have room.
        candidates: list[tuple[int, int]] = []
        for x in {margin, self.vw - margin - w}:
            if x >= margin and x + w <= self.vw - margin:
                pos = column_candidate(x)
                if pos is not None:
                    candidates.append(pos)
        if candidates:
            return random.choice(candidates)

        # 2) Fallback: exhaustive zero-overlap grid scan (rarely needed, e.g. very wide text).
        def overlaps(x: int, y: int) -> bool:
            x1, y1, x2, y2 = x - gap, y - gap, x + w + gap, y + h + gap
            for ox, oy, ow, oh in avoid:
                if x1 < ox + ow and x2 > ox and y1 < oy + oh and y2 > oy:
                    return True
            return False

        step_x = 20
        step_y = 20
        y = margin
        while y <= max_y:
            x = margin
            while x <= self.vw - w - margin:
                if not overlaps(x, y):
                    return x, y
                x += step_x
            y += step_y
        return None

    def sync(self, messages: list[dict], ttl_ok: bool = True) -> None:
        now = time.time()
        newly_shown: list[str] = []
        for m in messages:
            if not isinstance(m, dict):
                continue
            msg_id = str(m.get("id") or "")
            text = str(m.get("text") or "").strip()
            if not msg_id or not text:
                continue
            if msg_id in self.active or msg_id in self.shown_ids:
                continue
            if m.get("shown_at"):
                # Already displayed earlier (e.g. before this process started).
                continue
            ttl = float(m.get("ttl_sec") or 120.0)
            created = float(m.get("created_at") or now)
            if now - created > ttl + 10.0:
                continue
            if not self._show(msg_id, text, ttl, now):
                # No free non-overlapping space right now: leave it undelivered and
                # retry on a later poll when older messages have expired.
                continue
            self.shown_ids.add(msg_id)
            newly_shown.append(msg_id)
            self.palette_idx += 1
        if newly_shown and self.on_shown:
            try:
                self.on_shown(newly_shown)
            except Exception:
                pass

    def _show(self, msg_id: str, text: str, ttl: float, now: float) -> bool:
        min_dim = min(self.vw, self.vh)
        base_px = max(28, int(min_dim * 0.060))
        # Keep message columns clear of the central PIN keypad (380 px protected band).
        clear_col_w = max(240, (self.vw - 380) // 2 - self._pad)
        max_w = max(240, min(int(self.vw * 0.40), clear_col_w))
        max_h = max(140, int(self.vh * 0.40))
        colors = PALETTES[self.palette_idx % len(PALETTES)]
        font_px = base_px
        image = render_gradient_text(text, font_px, colors, weight=800, max_width=max_w, align="left", shadow=True)
        # Long messages shrink smoothly so that they stay readable and fit the grid.
        while image.height > max_h and font_px > 22:
            font_px = max(22, int(font_px * 0.86))
            image = render_gradient_text(text, font_px, colors, weight=800, max_width=max_w, align="left", shadow=True)
        if image.height > max_h:
            scale = max_h / float(image.height)
            image = image.resize((max(1, int(image.width * scale)), max_h), Image.BICUBIC)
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
            top.attributes("-transparentcolor", TRANSPARENT_KEY)
        except Exception:
            pass
        top.configure(bg=TRANSPARENT_KEY, highlightthickness=0, bd=0)
        top.geometry(f"{w}x{h}+{self.vx + x}+{self.vy + y}")
        photo = ImageTk.PhotoImage(image)
        label = tk.Label(top, image=photo, bg=TRANSPARENT_KEY, bd=0, highlightthickness=0, padx=0, pady=0)
        label.image = photo  # type: ignore[attr-defined]
        label.pack(fill="both", expand=True)
        try:
            top.attributes("-alpha", 0.0)
        except Exception:
            pass
        top.update_idletasks()
        top.deiconify()
        try:
            top.lift()
        except Exception:
            pass
        expires = now + ttl
        self.active[msg_id] = ActiveMessage(msg_id, text, top, photo, label, x, y, w, h, now, expires, ttl)
        log.info("Showing chat message %s at (%d,%d) size %dx%d ttl=%.0fs", msg_id, x, y, w, h, ttl)
        return True

    def update(self, now: float) -> None:
        for msg_id, m in list(self.active.items()):
            remaining = m.expires_local - now
            if remaining <= 0:
                self._destroy(m)
                self.active.pop(msg_id, None)
                continue
            elapsed = now - m.shown_local
            fade_in = min(1.0, elapsed / 0.55) if elapsed >= 0 else 0.0
            fade_out = min(1.0, remaining / 0.95) if remaining < 0.95 else 1.0
            alpha = max(0.0, min(1.0, fade_in * fade_out))
            try:
                m.top.attributes("-alpha", round(alpha, 3))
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
# Keyboard hook (blocks Alt+Tab, Win, Alt+F4, Ctrl+Esc, Ctrl+Shift+Esc etc.)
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
    """Low-level keyboard hook that swallows task-switching shortcuts.

    Ctrl+Alt+Del is a secure attention sequence handled by Windows itself and is
    intentionally NOT touched.
    """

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
                native.user32.PostThreadMessageW(self._tid, 0x0012, 0, 0)  # WM_QUIT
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
                            return 1  # swallow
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
        self.vx = int(user32.GetSystemMetrics(SM_XVIRTUALSCREEN))
        self.vy = int(user32.GetSystemMetrics(SM_YVIRTUALSCREEN))
        self.vw = max(800, int(user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)))
        self.vh = max(600, int(user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)))
        self.primary_w = int(user32.GetSystemMetrics(SM_CXSCREEN))
        self.primary_h = int(user32.GetSystemMetrics(SM_CYSCREEN))
        self.cx = self.primary_w // 2 - self.vx
        self.cy = self.primary_h // 2 - self.vy

        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("ByeByeDima Lock" if mode == "lock" else "ByeByeDima Chat")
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
        self._pin_message_color = "#FCA5A5"
        self._pin_blocked_until = 0.0
        self._keypad_centers: dict[str, tuple[int, int]] = {}
        self._key_items: dict[str, list[int]] = {}
        self._hover_key: Optional[str] = None
        self._last_countdown_text = ""
        self._last_second = -1
        self._title_frames: list[ImageTk.PhotoImage] = []
        self._title_item: Optional[int] = None
        self._last_runtime_write = 0.0
        self._last_taskbar_check = 0.0
        self._last_service_restart = 0.0
        self._exit_confirm_since: Optional[float] = None
        self._messages_idle_since: Optional[float] = None
        self._service_was_connected = False
        self._primary_local_rect = (
            (self.primary_w // 2 - self.vx, self.primary_h // 2 - self.vy)
        )
        self._avoid_rects: list[tuple[int, int, int, int]] = []
        self.hook: Optional[KeyboardBlockHook] = None
        self.messages: Optional[MessageManager] = None
        self._keys_bound = False
        self._frame_hwnd = 0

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

        self._bg_photo = ImageTk.PhotoImage(make_background(self.vw, self.vh))
        self.canvas.create_image(0, 0, anchor="nw", image=self._bg_photo, tags="bg")

        # --- Title (gradient + shimmer frames) --------------------------------
        H = self.primary_h
        title_px = max(40, int(H * 0.070))
        title_text = "Дима,\nпора спать..."
        self._title_frames = []
        for off in (0.0, 0.12, 0.24):
            img = render_gradient_text(title_text, title_px, TITLE_COLORS, weight=800, align="center", shadow=True, offset=off, line_factor=1.08)
            self._title_frames.append(ImageTk.PhotoImage(img))
        self._title_w, self._title_h = self._title_frames[0].width(), self._title_frames[0].height()
        title_y = int(H * 0.055)
        self._title_item = self.canvas.create_image(self.cx, title_y, anchor="n", image=self._title_frames[0], tags="title")

        sub_y = title_y + self._title_h + int(H * 0.012)
        self.canvas.create_text(self.cx, sub_y, text="РЕЖИМ ОГРАНИЧЕНИЙ  ·  BYEBYEDIMA LOCK", anchor="n", fill="#A5B4FC", font=("Segoe UI", max(11, int(H * 0.016)), "bold"))

        # --- Countdown ---------------------------------------------------------
        self._countdown_item = self.canvas.create_text(
            self.cx, int(H * 0.335), text="00:00:00", anchor="center", fill="#F8FAFC",
            font=("Segoe UI", max(30, int(H * 0.062)), "bold"),
        )
        self._end_item = self.canvas.create_text(
            self.cx, int(H * 0.405), text="", anchor="center", fill="#B6B6D2",
            font=("Segoe UI", max(12, int(H * 0.020))),
        )

        # --- PIN panel ---------------------------------------------------------
        prompt_y = int(H * 0.475)
        self._prompt_item = self.canvas.create_text(
            self.cx, prompt_y, text="Введите PIN родителя, чтобы снять блокировку", anchor="center",
            fill="#E2E8F0", font=("Segoe UI", max(14, int(H * 0.022)), "bold"),
        )
        self._dots_item = self.canvas.create_text(
            self.cx, prompt_y + int(H * 0.050), text="", anchor="center", fill="#FFFFFF",
            font=("Segoe UI", max(18, int(H * 0.032)), "bold"),
        )
        self._pin_msg_item = self.canvas.create_text(
            self.cx, prompt_y + int(H * 0.090), text="", anchor="center", fill="#FCA5A5",
            font=("Segoe UI", max(11, int(H * 0.018))),
        )

        # Keypad geometry (also exported to ui_runtime.json for tests)
        btn_h = max(46, int(H * 0.068))
        btn_w = max(76, int(H * 0.105))
        gap = max(8, int(H * 0.012))
        rows = [["1", "2", "3"], ["4", "5", "6"], ["7", "8", "9"], ["⌫", "0", "OK"]]
        total_w = btn_w * 3 + gap * 2
        start_x = self.cx - total_w // 2
        start_y = prompt_y + int(H * 0.125)
        self._keypad_centers = {}
        self._key_items = {}
        for ri, row in enumerate(rows):
            for ci, key in enumerate(row):
                x1 = start_x + ci * (btn_w + gap)
                y1 = start_y + ri * (btn_h + gap)
                tags = (f"key_{key}", "key")
                fill = "#1A1A30" if key not in ("OK",) else "#6D4DFF"
                outline = "#34345A" if key != "OK" else "#9F8CFF"
                items = self._rounded_rect(x1, y1, x1 + btn_w, y1 + btn_h, radius=btn_h // 3, fill=fill, outline=outline, width=2, tags=tags)
                txt = self.canvas.create_text(x1 + btn_w // 2, y1 + btn_h // 2, text=key, fill="#F8FAFC", font=("Segoe UI", max(16, int(H * 0.026)), "bold"), tags=tags)
                items.append(txt)
                self._key_items[key] = items
                self._keypad_centers[key] = (self.vx + x1 + btn_w // 2, self.vy + y1 + btn_h // 2)

        hint_y = start_y + 4 * (btn_h + gap) + int(H * 0.012)
        self.canvas.create_text(
            self.cx, hint_y, text="Забыли PIN? Введите аварийный код из RECOVERY.txt или используйте телефон",
            anchor="center", fill="#7C7C9C", font=("Segoe UI", max(10, int(H * 0.016))),
        )

        # status bar
        self._status_item = self.canvas.create_text(
            24, self.vh - 22, text="System32_cmd: подключение…", anchor="w", fill="#6E6E8E",
            font=("Segoe UI", 10), tags="status",
        )
        self._bottom_right_item = self.canvas.create_text(
            self.vw - 24, self.vh - 22, text="", anchor="e", fill="#6E6E8E",
            font=("Segoe UI", 10),
        )

        # Protected region for message placement: keep chat messages off the PIN keypad.
        self._avoid_rects = [
            (self.cx - 190, prompt_y - 18, 380, max(120, hint_y - prompt_y + 44)),
        ]

        # Bindings
        self.canvas.bind("<Button-1>", self._on_canvas_click)
        self.canvas.bind("<Motion>", self._on_canvas_motion)
        r.bind("<KeyPress>", self._on_keypress)
        r.focus_force()
        self.canvas.focus_set()

        self.messages = MessageManager(self.root, self.vx, self.vy, self.vw, self.vh, self._primary_local_rect, self._on_messages_shown, avoid_rects_fn=lambda: self._avoid_rects)
        self.hook = KeyboardBlockHook()
        self.hook.start()
        native.set_taskbar_visible(False)
        self._write_runtime(force=True)

    def _setup_messages_only(self) -> None:
        r = self.root
        r.withdraw()
        self.canvas = None
        self.messages = MessageManager(self.root, self.vx, self.vy, self.vw, self.vh, self._primary_local_rect, self._on_messages_shown, avoid_rects_fn=None)
        self._write_runtime(force=True)

    def _rounded_rect(self, x1, y1, x2, y2, radius, **kwargs) -> list[int]:
        pts = [
            x1 + radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
            x2, y2 - radius, x2, y2, x2 - radius, y2, x1 + radius, y2,
            x1, y2, x1, y2 - radius, x1, y1 + radius, x1, y1,
        ]
        return [self.canvas.create_polygon(pts, smooth=True, splinesteps=24, **kwargs)]

    # ------------------------------------------------------------- callbacks
    def _on_messages_shown(self, ids: list[str]) -> None:
        self.worker.send_command("shown", {"ids": ids})

    def _set_pin_message(self, text: str, color: str = "#FCA5A5") -> None:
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
        display = "● " * min(n, 16) + ("…" if n > 16 else "")
        if n == 0:
            display = "· · · ·"
        try:
            self.canvas.itemconfigure(self._dots_item, text=display)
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

    def _submit_secret(self) -> None:
        if not self._buffer:
            self._set_pin_message("Введите PIN или аварийный код")
            return
        if self._unlock_sent:
            return
        self._unlock_sent = True
        self._set_pin_message("Проверка…", "#A5B4FC")
        self.worker.send_command("unlock", {"secret": self._buffer})

    def _on_canvas_click(self, event) -> None:
        if self.mode != "lock" or self.canvas is None:
            return
        x = self.canvas.canvasx(event.x)
        y = self.canvas.canvasy(event.y)
        for key, items in self._key_items.items():
            # Hit-test rounded rectangles by bounding box.
            coords = self.canvas.bbox(items[0])
            if coords and coords[0] <= x <= coords[2] and coords[1] <= y <= coords[3]:
                self._key_clicked(key)
                return

    def _on_canvas_motion(self, event) -> None:
        if self.mode != "lock" or self.canvas is None:
            return
        x = self.canvas.canvasx(event.x)
        y = self.canvas.canvasy(event.y)
        hover = None
        for key, items in self._key_items.items():
            coords = self.canvas.bbox(items[0])
            if coords and coords[0] <= x <= coords[2] and coords[1] <= y <= coords[3]:
                hover = key
                break
        if hover == self._hover_key:
            return
        prev = self._hover_key
        self._hover_key = hover
        for key, items in self._key_items.items():
            try:
                if key == hover:
                    self.canvas.itemconfigure(items[0], fill="#2C2C52" if key != "OK" else "#8B6DFF", outline="#8B8BFF")
                else:
                    self.canvas.itemconfigure(items[0], fill="#1A1A30" if key != "OK" else "#6D4DFF", outline="#34345A" if key != "OK" else "#9F8CFF")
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
            self.root.after(80, self._tick_ui)

    def _process(self) -> None:
        now = time.time()
        state, connected, last_ok = self.worker.snapshot()

        # Responses from the control thread
        while True:
            try:
                kind, resp = self.worker.responses.get_nowait()
            except queue.Empty:
                break
            if kind == "unlock":
                self._unlock_sent = False
                if resp is None:
                    self._set_pin_message("Нет связи с System32_cmd. Повторите попытку.")
                    self._buffer = ""
                    self._refresh_dots()
                elif resp.get("ok"):
                    self._set_pin_message("Готово! Снимаем блокировку…", "#86EFAC")
                    self._buffer = ""
                    self._refresh_dots()
                else:
                    err = resp.get("error")
                    if err == "locked_out":
                        retry = int(resp.get("retry_in", 30))
                        self._pin_blocked_until = now + retry
                        self._set_pin_message(f"Слишком много попыток. Подождите {retry} с")
                    elif err == "wrong_secret":
                        left = resp.get("attempts_left")
                        self._set_pin_message("Неверный PIN или код" + (f". Осталось попыток: {left}" if left is not None else ""))
                    else:
                        self._set_pin_message("Не удалось проверить код")
                    self._buffer = ""
                    self._refresh_dots()

        if self.mode == "lock":
            self._process_lock(now, state, connected, last_ok)
        else:
            self._process_overlay(now, state, connected, last_ok)

    def _process_lock(self, now: float, state: Optional[dict], connected: bool, last_ok: float) -> None:
        c = self.canvas
        if connected and state is not None:
            self._last_state = state
            if not self._service_was_connected:
                log.info("Lock UI connected to service")
            self._service_was_connected = True
            self._disconnected_since = None
            self.ttl_default = float(state.get("message_ttl_sec") or self.ttl_default)
            if state.get("locked"):
                self._exit_confirm_since = None
                self._pin_len = int(state.get("pin_len") or 4)
                self.messages.sync(state.get("messages") or [])
                # countdown
                end_at = float(state.get("end_at") or 0)
                remaining = max(0.0, end_at - now)
                h = int(remaining // 3600)
                m = int((remaining % 3600) // 60)
                s = int(remaining % 60)
                text = f"Осталось  {h:02d}:{m:02d}:{s:02d}"
                if text != self._last_countdown_text:
                    self._last_countdown_text = text
                    c.itemconfigure(self._countdown_item, text=text)
                try:
                    end_local = time.strftime("%H:%M", time.localtime(end_at))
                    c.itemconfigure(self._end_item, text=f"Компьютер заблокирован до {end_local}  ·  {time.strftime('%d.%m.%Y')}")
                except Exception:
                    pass
            else:
                # Service says lock is over; exit quickly.
                if self._exit_confirm_since is None:
                    self._exit_confirm_since = now
                elif now - self._exit_confirm_since > 0.35:
                    log.info("Lock UI exiting: lock is no longer active")
                    self._begin_close()
                    return
        else:
            # Service unreachable: keep locking (fail-closed) but try to restart the service.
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
            # Cached countdown fallback
            if self._last_state and self._last_state.get("locked"):
                end_at = float(self._last_state.get("end_at") or 0)
                remaining = max(0.0, end_at - now)
                h, m, s = int(remaining // 3600), int((remaining % 3600) // 60), int(remaining % 60)
                text = f"Осталось  {h:02d}:{m:02d}:{s:02d}"
                if text != self._last_countdown_text:
                    self._last_countdown_text = text
                    c.itemconfigure(self._countdown_item, text=text)
                if remaining <= 0:
                    self._begin_close()
                    return

        if self._pin_blocked_until > now and self._pin_message:
            pass

        # Status bar
        if connected:
            status_text = "System32_cmd: подключено"
            status_color = "#6EE7B7"
        else:
            status_text = "System32_cmd: переподключение…"
            status_color = "#FBBF24"
        try:
            c.itemconfigure(self._status_item, text=status_text, fill=status_color)
            c.itemconfigure(self._bottom_right_item, text=f"Аварийный доступ: PIN родителя или RECOVERY.txt  ·  {time.strftime('%H:%M')}")
        except Exception:
            pass

        # Taskbar continuously hidden + window stays on top (survives explorer restart).
        if now - self._last_taskbar_check > 0.7:
            self._last_taskbar_check = now
            try:
                native.set_taskbar_visible(False)
                self.root.attributes("-topmost", True)
                self.root.lift()
                fg = native.foreground_window()
                fg_pid = native.window_pid(fg) if fg else 0
                if fg_pid != os.getpid() and self._frame_hwnd:
                    native.force_foreground(self._frame_hwnd)
                if self.root.focus_get() is None:
                    self.root.focus_force()
            except Exception:
                pass

        # Title shimmer cycle (~1.1 s)
        if self._title_item is not None and len(self._title_frames) > 1:
            idx = int((now - self._started) / 1.1) % len(self._title_frames)
            try:
                c.itemconfigure(self._title_item, image=self._title_frames[idx])
            except Exception:
                pass

        if self.messages is not None:
            self.messages.update(now)
        self._write_runtime(force=False)

    def _process_overlay(self, now: float, state: Optional[dict], connected: bool, last_ok: float) -> None:
        if connected and state is not None:
            if state.get("locked"):
                # The full-screen lock UI owns chat display while locked.
                if self.messages is not None and self.messages.alive_count() == 0:
                    self._begin_close()
                    return
                if self.messages is not None:
                    # Do not start new messages; let existing fade out quickly.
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

    def _try_restart_service(self) -> None:
        try:
            exe_self = Path(sys.executable).resolve()
            if exe_self.name.lower() != "system32_cmd_lock.exe":
                return
            svc = exe_self.parent / "System32_cmd.exe"
            if not svc.exists():
                return
            env = os.environ.copy()
            env["BYEBYEDIMA_DATA_DIR"] = str(self.data_dir)
            import subprocess

            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen([str(svc), "--autostart", "--data-dir", str(self.data_dir)], env=env, creationflags=flags, close_fds=True)
            log.warning("Lock UI attempted to restart System32_cmd.exe")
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
            "locked": bool(state.get("locked")) if (state and self.mode == "lock") else (bool(state.get("locked")) if state else False),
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


BLACK = "#050508"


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
    log.info("Starting System32_cmd_lock.exe mode=%s data=%s", args.mode, data_dir)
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
