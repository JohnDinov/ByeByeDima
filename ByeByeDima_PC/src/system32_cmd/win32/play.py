"""Play mode (v2): launch the installed Roblox client — never a browser or website.

Detection order:
  1. (test mode only) BYEBYEDIMA_ROBLOX_EXE override pointing to a test executable.
  2. Registered Roblox URI handlers in HKCU/HKCR (roblox-player / roblox) whose
     command points to a local Roblox executable.
  3. Standard installation folders (%LOCALAPPDATA%\\Roblox\\Versions\\*,
     Program Files Roblox\\Versions\\*) — newest RobloxPlayerBeta.exe wins.
If Roblox is not installed the command fails with `roblox_not_installed`; nothing
is downloaded or opened in a browser.

After launch, other ordinary user windows are minimized (not closed) and the
Roblox window is brought to the foreground. `restore()` brings the minimized
windows back.
"""

from __future__ import annotations

import glob
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional

from ..logging_setup import get_logger
from ..protocol import ApiError
from . import apps as app_discovery
from . import native

log = get_logger("play")

ROBLOX_PROTOCOLS = ("roblox-player", "roblox")
ROBLOX_EXE_NAMES = ("robloxplayerbeta.exe", "robloxplayerlauncher.exe", "robloxplayer.exe")
BROWSER_EXE_NAMES = {
    "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe",
    "browser.exe", "yandex.exe", "chromium.exe", "comet.exe", "iexplore.exe", "launcher.exe",
}


def _expand_env(path: str) -> str:
    return os.path.expandvars(path.strip().strip('"'))


def _parse_command_exe(command: str) -> Optional[str]:
    command = (command or "").strip()
    if not command:
        return None
    if command.startswith('"'):
        end = command.find('"', 1)
        if end > 1:
            return _expand_env(command[1:end])
        return None
    lower = command.lower()
    idx = lower.find(".exe")
    if idx != -1:
        return _expand_env(command[: idx + 4])
    return None


def _reg_protocol_commands() -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    try:
        import winreg
    except ImportError:
        return out
    for proto in ROBLOX_PROTOCOLS:
        command = ""
        for root, prefix in (
            (winreg.HKEY_CURRENT_USER, rf"Software\Classes\{proto}\shell\open\command"),
            (winreg.HKEY_CLASSES_ROOT, rf"{proto}\shell\open\command"),
        ):
            try:
                with winreg.OpenKey(root, prefix) as key:
                    command = str(winreg.QueryValueEx(key, "")[0] or "")
                    if command:
                        break
            except OSError:
                continue
        if command:
            out.append((proto, command))
    return out


def _is_roblox_path(path: str) -> bool:
    if not path:
        return False
    name = os.path.basename(path).lower()
    base = os.path.splitext(name)[0]
    if name in BROWSER_EXE_NAMES:
        return False
    return ("roblox" in name or "roblox" in base) and name not in BROWSER_EXE_NAMES


def _candidate_exe_paths() -> list[str]:
    candidates: list[str] = []
    local = os.environ.get("LOCALAPPDATA", "")
    patterns: list[str] = []
    if local:
        patterns += [
            os.path.join(local, "Roblox", "Versions", "*", "RobloxPlayerBeta.exe"),
            os.path.join(local, "Roblox", "Versions", "*", "RobloxPlayerLauncher.exe"),
            os.path.join(local, "Roblox", "Player", "RobloxPlayerBeta.exe"),
        ]
    for env_name in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
        pf = os.environ.get(env_name, "")
        if pf:
            patterns += [
                os.path.join(pf, "Roblox", "Versions", "*", "RobloxPlayerBeta.exe"),
                os.path.join(pf, "Roblox", "Player", "RobloxPlayerBeta.exe"),
            ]
    found: list[str] = []
    seen: set[str] = set()
    for pat in patterns:
        for p in glob.glob(pat):
            low = os.path.normcase(p)
            if low not in seen and os.path.isfile(p):
                seen.add(low)
                found.append(p)
    # Prefer the newest installed version, but RobloxPlayerBeta over Launcher.
    def rank(p: str) -> tuple[int, float]:
        bonus = 2 if os.path.basename(p).lower() == "robloxplayerbeta.exe" else 0
        try:
            mt = os.path.getmtime(p)
            # Prefer the version directory with the newest file mtime.
            parent = os.path.dirname(p)
            for sib in glob.glob(os.path.join(parent, "*")):
                try:
                    mt = max(mt, os.path.getmtime(sib))
                except OSError:
                    pass
        except OSError:
            mt = 0.0
        return (bonus, mt)

    found.sort(key=rank, reverse=True)
    candidates.extend(found)
    return candidates


def detect_roblox(test_mode: bool = False) -> dict:
    """Return {'installed': bool, 'exe': path|None, 'method': 'exe'|'protocol'|None}."""
    if test_mode:
        if os.environ.get("BYEBYEDIMA_ROBLOX_FORCE_MISSING", "").strip() == "1":
            return {"installed": False, "exe": None, "method": None}
        override = os.environ.get("BYEBYEDIMA_ROBLOX_EXE", "").strip()
        if override and os.path.isfile(override):
            return {"installed": True, "exe": os.path.abspath(override), "method": "exe", "test": True}

    for proto, command in _reg_protocol_commands():
        exe = _parse_command_exe(command)
        if exe and os.path.isfile(exe) and _is_roblox_path(exe):
            return {"installed": True, "exe": exe, "method": "exe", "protocol": proto, "command": command}

    for p in _candidate_exe_paths():
        if os.path.isfile(p) and _is_roblox_path(p):
            return {"installed": True, "exe": p, "method": "exe"}

    # Store/UWP install or handler that cannot be resolved to a file path:
    # only fall back to the official protocol if its registered command is Roblox itself.
    for proto, command in _reg_protocol_commands():
        low = command.lower()
        if "roblox" in low and "http" not in low and not any(b in low for b in BROWSER_EXE_NAMES):
            return {"installed": True, "exe": None, "method": "protocol", "protocol": proto, "command": command}

    return {"installed": False, "exe": None, "method": None}


def _is_roblox_process(exe_path: str, exe_name: str, roblox_exe: Optional[str]) -> bool:
    low_name = (exe_name or "").lower()
    low_path = (exe_path or "").lower()
    if roblox_exe:
        target = os.path.normcase(os.path.abspath(roblox_exe))
        if os.path.normcase(os.path.abspath(exe_path)) == target:
            return True
        # Launcher/helper processes of the same fake/real Roblox installation.
        if os.path.dirname(target) == os.path.dirname(os.path.normcase(os.path.abspath(exe_path))) and "roblox" in low_name:
            return True
    return ("roblox" in low_name or "roblox" in os.path.basename(low_path)) and low_name not in BROWSER_EXE_NAMES


class PlayManager:
    def __init__(self, test_mode: bool = False):
        self._lock = threading.RLock()
        self._play_lock = threading.Lock()
        self._minimized: dict[int, int] = {}  # hwnd -> pid
        self._play_active = False
        self._app_exe: Optional[str] = None
        self._app_method: str = "exe"
        self._app_hwnd: int = 0
        self._previous_foreground: int = 0
        self._test_mode = test_mode

    @property
    def active(self) -> bool:
        with self._lock:
            return self._play_active

    def status(self) -> dict:
        with self._lock:
            return {
                "playing": self._play_active,
                "app": "Roblox" if self._play_active else None,
                "exe": self._app_exe,
                "minimized": len(self._minimized),
            }

    # ------------------------------------------------------------------
    def play(self) -> dict:
        """Start Roblox once; repeated/concurrent taps while it is active are idempotent."""
        with self._play_lock:
            with self._lock:
                if self._play_active and self._app_hwnd and self._app_exe and native.is_window(self._app_hwnd):
                    return {
                        "playing": True,
                        "app": "Roblox",
                        "exe": self._app_exe,
                        "method": self._app_method,
                        "foreground": native.foreground_window() == self._app_hwnd,
                        "minimized": 0,
                        "total_minimized": len(self._minimized),
                    }
            return self._play_impl()

    def _play_impl(self) -> dict:
        detection = detect_roblox(test_mode=self._test_mode)
        if not detection.get("installed"):
            raise ApiError(
                "roblox_not_installed",
                "Roblox не установлен на этом компьютере. Установите клиент Roblox вручную и повторите.",
                404,
            )
        roblox_exe: Optional[str] = detection.get("exe")
        method = detection.get("method") or "exe"

        with self._lock:
            before_windows = {w.hwnd for w in native.enum_windows() if w.visible}
            before_pids = {p.pid for p in native.list_processes()}
            previous_fg = native.foreground_window()

        # ---- Launch the installed client (never a URL / browser) -----------
        try:
            if method == "protocol" and not roblox_exe:
                proto = detection.get("protocol") or "roblox"
                os.startfile(f"{proto}://")  # type: ignore[attr-defined]
            else:
                assert roblox_exe
                subprocess.Popen(
                    [roblox_exe],
                    cwd=os.path.dirname(roblox_exe) or None,
                    close_fds=True,
                )
        except Exception as exc:
            log.error("Could not launch Roblox client (%s): %s", roblox_exe or method, exc)
            raise ApiError("roblox_launch_failed", "Не удалось запустить клиент Roblox", 502)

        # ---- Wait for the Roblox window -------------------------------------
        deadline = time.monotonic() + 25.0
        roblox_hwnd = 0
        chosen_exe: Optional[str] = roblox_exe
        new_seen_at: Optional[float] = None
        while time.monotonic() < deadline:
            procs = {p.pid: p for p in native.list_processes()}
            wins = native.enum_windows()
            eligible: list[tuple[int, native.WindowInfo, str]] = []
            fg = native.foreground_window()
            for w in wins:
                if not w.visible or w.cloaked:
                    continue
                if w.tool_window and not (w.ex_style & native.WS_EX_APPWINDOW):
                    continue
                if w.class_name in app_discovery.SHELL_WINDOW_CLASSES:
                    continue
                left, top, right, bottom = w.rect
                if right - left < 100 or bottom - top < 80:
                    continue
                proc = procs.get(w.pid)
                if proc is None or not proc.exe_path:
                    continue
                if not _is_roblox_process(proc.exe_path, proc.exe_name, roblox_exe):
                    continue
                score = 0
                if w.hwnd not in before_windows:
                    score += 6
                if w.pid not in before_pids:
                    score += 3
                if w.hwnd == fg:
                    score += 4
                if w.title.strip():
                    score += 2
                eligible.append((score, w, proc.exe_path))
            if eligible:
                new_candidates = [c for c in eligible if c[1].hwnd not in before_windows]
                if new_candidates:
                    new_candidates.sort(key=lambda c: c[0], reverse=True)
                    score, best_w, best_exe = new_candidates[0]
                    if new_seen_at is None:
                        new_seen_at = time.monotonic()
                    if best_w.title.strip() or (time.monotonic() - new_seen_at) > 3.0:
                        roblox_hwnd, chosen_exe = best_w.hwnd, best_exe
                        time.sleep(0.4)
                        break
                else:
                    eligible.sort(key=lambda c: c[0], reverse=True)
                    # An existing Roblox window may be activated by a single-instance client.
                    fg_match = next((c for c in eligible if c[1].hwnd == fg), None)
                    if fg_match is not None:
                        roblox_hwnd, chosen_exe = fg_match[1].hwnd, fg_match[2]
                        break
                    if new_seen_at is None:
                        new_seen_at = time.monotonic()
                    if time.monotonic() - new_seen_at > 2.0:
                        roblox_hwnd, chosen_exe = eligible[0][1].hwnd, eligible[0][2]
                        break
            time.sleep(0.2)

        if not roblox_hwnd:
            raise ApiError(
                "roblox_window_not_found",
                "Клиент Roblox запущен, но его окно не появилось за 25 секунд",
                504,
            )

        roblox_pid = native.window_pid(roblox_hwnd)
        app_exe = os.path.basename(chosen_exe or roblox_exe or "RobloxPlayerBeta.exe")

        # ---- Minimize other ordinary user windows ---------------------------
        newly_minimized = 0
        with self._lock:
            if previous_fg and previous_fg != roblox_hwnd:
                self._previous_foreground = previous_fg
            self._app_hwnd = roblox_hwnd
            self._app_exe = app_exe
            proc_map = {p.pid: p for p in native.list_processes()}
            for w in native.enum_windows():
                if not w.visible or w.cloaked or w.minimized:
                    continue
                if w.class_name in app_discovery.SHELL_WINDOW_CLASSES:
                    continue
                if w.tool_window and not (w.ex_style & native.WS_EX_APPWINDOW):
                    continue
                if w.pid == roblox_pid or w.hwnd == roblox_hwnd:
                    continue
                left, top, right, bottom = w.rect
                if right - left < 60 or bottom - top < 40:
                    continue
                proc = proc_map.get(w.pid)
                if proc is None or not proc.exe_path:
                    continue
                if _is_roblox_process(proc.exe_path, proc.exe_name, roblox_exe):
                    continue
                if app_discovery.is_protected(proc.exe_path, proc.exe_name):
                    continue
                if w.hwnd in self._minimized:
                    continue
                if native.minimize_window(w.hwnd):
                    self._minimized[w.hwnd] = w.pid
                    newly_minimized += 1
            self._play_active = True
            self._app_method = method
            total_minimized = len(self._minimized)

        foreground = False
        for _ in range(10):
            if native.force_foreground(roblox_hwnd):
                foreground = True
                break
            time.sleep(0.15)

        log.info(
            "Play mode: Roblox client %s (hwnd=%s, method=%s) foreground=%s minimized=%d total=%d",
            app_exe,
            roblox_hwnd,
            method,
            foreground,
            newly_minimized,
            total_minimized,
        )
        return {
            "playing": True,
            "app": "Roblox",
            "exe": app_exe,
            "method": method,
            "foreground": foreground,
            "minimized": newly_minimized,
            "total_minimized": total_minimized,
        }

    def restore(self) -> dict:
        with self._lock:
            items = list(self._minimized.items())
            self._minimized.clear()
            self._play_active = False
            self._app_hwnd = 0
            prev_fg = self._previous_foreground
        restored = 0
        for hwnd, pid in items:
            try:
                if native.is_window(hwnd) and native.window_pid(hwnd) == pid:
                    if native.is_window_minimized(hwnd):
                        native.restore_window(hwnd)
                    restored += 1
            except Exception as exc:
                log.debug("restore hwnd %s failed: %s", hwnd, exc)
        try:
            if prev_fg and native.is_window(prev_fg):
                native.force_foreground(prev_fg)
        except Exception:
            pass
        log.info("Play mode restored: %d window(s); Roblox stays open", restored)
        return {"restored": restored, "playing": False}
