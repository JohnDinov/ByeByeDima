"""ByeByeDima screamer pack: 24 scary variants (12 generated + 12 internet CC0/PD), PC volume to max, fullscreen flash.

Service side (no GUI imports here):
  * SCREAMERS          — shared metadata (id, name, duration)
  * ScreamerManager    — spawns WinSysHostUI.exe --mode screamer --id <id>,
                         stops a previous screamer before starting a new one.

UI side (executed by WinSysHostUI.exe in a separate process):
  * run_screamer_ui()  — turns the default audio endpoint to 100% / unmuted, plays
                         the synthesized WAV scream and shows a flashing, shaking,
                         zooming fullscreen image, then restores the volume and exits
                         automatically. Esc or a click closes it early.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

from .logging_setup import get_logger

log = get_logger("screamer")

SCREAMERS: tuple[dict[str, Any], ...] = (
    # 12 procedurally generated variants (tools/make_screamers.py + tools/scream_synth.py)
    {"id": "red_eyes", "name": "Красные глаза", "duration_sec": 3.4, "source": "generated"},
    {"id": "grin", "name": "Улыбка", "duration_sec": 3.6, "source": "generated"},
    {"id": "skull", "name": "Череп", "duration_sec": 3.2, "source": "generated"},
    {"id": "ghost", "name": "Призрак", "duration_sec": 3.8, "source": "generated"},
    {"id": "doll", "name": "Кукла", "duration_sec": 3.5, "source": "generated"},
    {"id": "clown", "name": "Клоун", "duration_sec": 3.3, "source": "generated"},
    {"id": "static", "name": "Помехи", "duration_sec": 2.9, "source": "generated"},
    {"id": "maw", "name": "Пасть", "duration_sec": 3.7, "source": "generated"},
    {"id": "shadow", "name": "Тень", "duration_sec": 4.0, "source": "generated"},
    {"id": "glitch", "name": "Глитч", "duration_sec": 2.8, "source": "generated"},
    {"id": "banshee", "name": "Банши", "duration_sec": 4.1, "source": "generated"},
    {"id": "abyss", "name": "Бездна", "duration_sec": 3.9, "source": "generated"},
    # 12 downloaded public-domain / CC0 variants (tools/fetch_internet_screamers.py)
    {"id": "net_orlok", "name": "Носферату", "duration_sec": 3.9, "source": "internet"},
    {"id": "net_phantom", "name": "Призрак оперы", "duration_sec": 3.8, "source": "internet"},
    {"id": "net_caligari", "name": "Чезаре", "duration_sec": 3.8, "source": "internet"},
    {"id": "net_haxan", "name": "Ведьма", "duration_sec": 3.9, "source": "internet"},
    {"id": "net_scream", "name": "Крик", "duration_sec": 4.0, "source": "internet"},
    {"id": "net_ghost_photo", "name": "Призрак на фото", "duration_sec": 3.4, "source": "internet"},
    {"id": "net_goya", "name": "Сон разума", "duration_sec": 3.8, "source": "internet"},
    {"id": "net_nightmare", "name": "Кошмар", "duration_sec": 4.2, "source": "internet"},
    {"id": "net_demon", "name": "Демон", "duration_sec": 4.0, "source": "internet"},
    {"id": "net_skull", "name": "Проклятый череп", "duration_sec": 3.9, "source": "internet"},
    {"id": "net_clown", "name": "Клоун с сигарой", "duration_sec": 4.1, "source": "internet"},
    {"id": "net_zombies", "name": "Мертвецы", "duration_sec": 4.0, "source": "internet"},
)
SCREAMER_BY_ID = {s["id"]: s for s in SCREAMERS}


def screamer_list() -> list[dict[str, Any]]:
    return [dict(s) for s in SCREAMERS]


def screamer_by_id(screamer_id: Any) -> Optional[dict[str, Any]]:
    key = str(screamer_id or "").strip().lower()
    return SCREAMER_BY_ID.get(key)


def _detached_flags() -> int:
    return (
        getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    )


class ScreamerManager:
    """Service-side controller: one active screamer process at a time."""

    def __init__(
        self,
        exe_resolver: Callable[[], Optional[Path]],
        data_dir: Path,
        test_mode: bool = False,
    ):
        self._exe_resolver = exe_resolver
        self._data_dir = Path(data_dir)
        self._test_mode = test_mode
        self._lock = threading.RLock()
        self._proc: Optional[subprocess.Popen] = None
        self._last: Optional[dict[str, Any]] = None

    def _alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def status(self) -> dict[str, Any]:
        with self._lock:
            active = self._alive()
            return {
                "active": active,
                "last": dict(self._last) if self._last else None,
            }

    def stop(self) -> None:
        with self._lock:
            proc = self._proc
            self._proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2.0)
                except Exception:
                    if proc.poll() is None:
                        proc.kill()
        except Exception:
            pass

    def trigger(self, screamer_id: Any) -> dict[str, Any]:
        item = screamer_by_id(screamer_id)
        if item is None:
            from .protocol import ApiError

            raise ApiError("screamer_not_found", "Неизвестный скример", 404)
        exe = self._exe_resolver()
        if exe is None or not Path(exe).exists():
            from .protocol import ApiError

            raise ApiError("screamer_unavailable", "Экран скримера недоступен на этом ПК", 503)
        with self._lock:
            # A new tap replaces the current screamer instead of stacking them.
            if self._proc is not None:
                old = self._proc
                self._proc = None
                try:
                    if old.poll() is None:
                        old.terminate()
                except Exception:
                    pass
            env = os.environ.copy()
            env["BYEBYEDIMA_DATA_DIR"] = str(self._data_dir)
            if self._test_mode:
                env["BYEBYEDIMA_SCREAMER_TEST"] = "1"
            try:
                proc = subprocess.Popen(
                    [
                        str(exe), "--mode", "screamer", "--id", item["id"],
                        "--data-dir", str(self._data_dir),
                    ],
                    env=env,
                    cwd=str(self._data_dir),
                    creationflags=_detached_flags(),
                    close_fds=True,
                )
            except Exception as exc:
                log.error("Could not start screamer process: %s", exc)
                from .protocol import ApiError

                raise ApiError("screamer_failed", "Не удалось запустить скример", 502)
            self._proc = proc
            now = time.time()
            self._last = {
                "id": item["id"],
                "name": item["name"],
                "duration_sec": item["duration_sec"],
                "source": item.get("source", "generated"),
                "started_at": now,
                "pid": proc.pid,
            }
            log.info("Screamer started: %s (%s), pid=%s", item["id"], item["name"], proc.pid)
            return {
                "id": item["id"],
                "name": item["name"],
                "duration_sec": item["duration_sec"],
                "source": item.get("source", "generated"),
                "started_at": now,
                "volume_max": True,
                "fullscreen": True,
                "pid": proc.pid,
            }


# ---------------------------------------------------------------------------
# GUI process (WinSysHostUI.exe --mode screamer --id <id>)
# ---------------------------------------------------------------------------

def _resource_dir() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        p = Path(base) / "assets"
        if p.exists():
            return p
    return Path(__file__).resolve().parents[2] / "assets"


def _asset(name: str) -> Optional[Path]:
    for base in (_resource_dir() / "screamers", Path(__file__).resolve().parents[2] / "assets" / "screamers"):
        p = base / name
        if p.exists():
            return p
    return None


def _marker_path(data_dir: Path) -> Path:
    return data_dir / "screamer_active.json"


def run_screamer_ui(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", default="screamer")
    parser.add_argument("--id", dest="screamer_id", default="red_eyes")
    parser.add_argument("--data-dir", default=None)
    args, _unknown = parser.parse_known_args(argv)
    item = screamer_by_id(args.screamer_id) or SCREAMERS[0]
    data_dir = Path(args.data_dir).expanduser().resolve() if args.data_dir else Path.cwd()
    test_mode = os.environ.get("BYEBYEDIMA_SCREAMER_TEST", "").strip() == "1"

    # DPI awareness must be set before Tk loads (lock_ui already does this at import,
    # but the screamer entry point can also be reached directly).
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            import ctypes

            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

    import random

    import tkinter as tk
    from PIL import Image, ImageDraw, ImageEnhance, ImageOps, ImageTk

    duration = float(item["duration_sec"])
    if test_mode:
        duration = min(duration, 1.5)

    src_path = _asset(f"{item['id']}.jpg") or _asset(f"{item['id']}.png")
    wav_path = _asset(f"{item['id']}.wav")
    marker = _marker_path(data_dir)
    started = time.time()
    marker_data = {
        "pid": os.getpid(),
        "id": item["id"],
        "mode": "screamer",
        "started_at": started,
        "duration_sec": duration,
        "expires_at": started + duration + 1.5,
        "test_mode": test_mode,
    }
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(json.dumps(marker_data, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass

    volume = None
    sound_started = False
    log.info("Screamer UI %s (%s) duration=%.1fs test=%s", item["id"], item["name"], duration, test_mode)

    # ---- screen geometry ----------------------------------------------------
    root = tk.Tk()
    root.withdraw()
    try:
        user32 = ctypes.windll.user32
        vx, vy = int(user32.GetSystemMetrics(76)), int(user32.GetSystemMetrics(77))
        vw, vh = max(640, int(user32.GetSystemMetrics(78))), max(480, int(user32.GetSystemMetrics(79)))
    except Exception:
        vx = vy = 0
        vw, vh = 1280, 720

    root.overrideredirect(True)
    root.geometry(f"{vw}x{vh}+{vx}+{vy}")
    root.configure(bg="#000000")
    root.attributes("-topmost", True)
    try:
        root.attributes("-toolwindow", True)
    except Exception:
        pass

    canvas = tk.Canvas(root, width=vw, height=vh, highlightthickness=0, bd=0, bg="#000000", cursor="none")
    canvas.pack(fill="both", expand=True)

    # ---- pre-render frames (cover -> zoom -> inverted -> red flash) ---------
    frames: list[ImageTk.PhotoImage] = []
    try:
        img = Image.open(src_path).convert("RGB") if src_path else Image.new("RGB", (1024, 1024), (12, 2, 4))
        # Make square-ish cover source larger so zoom/shake never reveals edges.
        side = max(img.width, img.height)
        square = Image.new("RGB", (side, side), (0, 0, 0))
        square.paste(img, ((side - img.width) // 2, (side - img.height) // 2))

        def make_frame(zoom: float, invert: bool = False, red: float = 0.0) -> ImageTk.PhotoImage:
            crop_side = max(16, int(side / zoom))
            left = (side - crop_side) // 2
            crop = square.crop((left, left, left + crop_side, left + crop_side))
            frame = crop.resize((vw, vh), Image.BILINEAR)
            if invert:
                frame = ImageOps.invert(frame)
            if red > 0:
                tint = Image.new("RGB", frame.size, (190, 0, 0))
                frame = Image.blend(frame, tint, red)
            # Slight contrast + brightness push for a harsh flash look.
            frame = ImageEnhance.Contrast(frame).enhance(1.12)
            return ImageTk.PhotoImage(frame)

        frames = [
            make_frame(1.20),            # 0 calm-ish face (still big)
            make_frame(1.55),            # 1 zoom in
            make_frame(1.95),            # 2 extreme zoom / jaws
            make_frame(1.55, invert=True),  # 3 negative flash
            make_frame(1.78, red=0.42),  # 4 blood-red flash
            make_frame(1.38, invert=True, red=0.25),  # 5 glitch flash
        ]
    except Exception as exc:
        log.warning("Screamer frame generation failed: %s", exc)
        frames = []

    img_item = None
    if frames:
        img_item = canvas.create_image(vw // 2, vh // 2, image=frames[0], anchor="center")
        canvas.itemconfigure(img_item, state="hidden")

    rnd = random.Random(500 + sum(ord(c) for c in item["id"]))
    t0 = time.monotonic()
    closed = {"done": False}
    after_id: dict[str, Any] = {"id": None, "safety": None}

    def cleanup() -> None:
        if closed["done"]:
            return
        closed["done"] = True
        for key in ("id", "safety"):
            if after_id[key] is not None:
                try:
                    root.after_cancel(after_id[key])
                except Exception:
                    pass
                after_id[key] = None
        if sound_started:
            try:
                import winsound

                winsound.PlaySound(None, 0)
            except Exception:
                pass
        if volume is not None:
            try:
                volume.restore()
                volume.close()
            except Exception:
                pass
        try:
            marker.unlink(missing_ok=True)
        except Exception:
            pass
        try:
            root.destroy()
        except Exception:
            pass

    def finish(*_a) -> None:
        cleanup()

    def tick() -> None:
        if closed["done"]:
            return
        elapsed = time.monotonic() - t0
        if elapsed >= duration:
            cleanup()
            return
        progress = elapsed / max(0.05, duration)
        # Phase 1: short blackout, then strobe/zoom/shake escalation.
        if elapsed < 0.10:
            canvas.configure(bg="#000000")
            if img_item is not None:
                canvas.itemconfigure(img_item, state="hidden")
        else:
            if img_item is not None:
                canvas.itemconfigure(img_item, state="normal")
                step = int(elapsed / 0.065)
                if progress < 0.22:
                    pattern = [1, 1, 0, 2, 1]
                elif progress < 0.55:
                    pattern = [2, 3, 1, 4, 2, 5, 1]
                elif progress < 0.86:
                    pattern = [3, 4, 2, 5, 2, 3, 1, 4]
                else:
                    pattern = [1, 0, 2, 5, 0]
                idx = pattern[(step + rnd.randrange(0, 2)) % len(pattern)] % len(frames)
                canvas.itemconfigure(img_item, image=frames[idx])
                amp = int(8 + 22 * min(1.0, progress * 2.2))
                dx = rnd.randint(-amp, amp)
                dy = rnd.randint(-amp, amp)
                # occasional full-screen color strobe behind/around the shaking frame
                roll = rnd.random()
                if progress > 0.12 and roll < 0.16:
                    canvas.configure(bg=rnd.choice(["#ffffff", "#b40000", "#e8e8e8"]))
                elif roll < 0.24:
                    canvas.configure(bg="#000000")
                else:
                    canvas.configure(bg=rnd.choice(["#140000", "#000000", "#2a0000"]))
                canvas.coords(img_item, vw // 2 + dx, vh // 2 + dy)
            else:
                # Fallback if assets are missing: flashing black/red screen.
                canvas.configure(bg=rnd.choice(["#000000", "#8f0000", "#ffffff"]))
        after_id["id"] = root.after(55, tick)

    # ---- audio: master volume to max + synthesized scream -------------------
    # Started only after frames are rendered so the window and the scream hit together.
    if not test_mode:
        try:
            from .win32.audio import MasterVolume

            volume = MasterVolume()
            if volume.available:
                volume.to_max()
        except Exception as exc:
            log.debug("Screamer volume max failed: %s", exc)
        if wav_path is not None:
            try:
                import winsound

                winsound.PlaySound(
                    str(wav_path),
                    winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
                )
                sound_started = True
            except Exception as exc:
                log.debug("Screamer sound failed: %s", exc)

    root.bind("<Escape>", finish)
    root.bind("<Button-1>", finish)
    root.protocol("WM_DELETE_WINDOW", finish)
    root.deiconify()
    try:
        # Re-apply topmost after mapping (Tk may reset wm attributes on deiconify).
        root.attributes("-topmost", True)
        root.lift()
        root.focus_force()
    except Exception:
        pass
    # Hard fail-safe: never stay on screen longer than duration + 0.6 s.
    after_id["safety"] = root.after(int((duration + 0.6) * 1000), finish)
    after_id["id"] = root.after(20, tick)
    try:
        root.mainloop()
    finally:
        cleanup()
        try:
            if marker.exists():
                marker.unlink(missing_ok=True)
        except Exception:
            pass
    return 0
