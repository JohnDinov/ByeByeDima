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
import json
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Optional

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


USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,20}$")
PLACE_ID_RE = re.compile(r"^\d{4,20}$")


def normalize_username(raw: Any) -> Optional[str]:
    """Roblox username: 3-20 Latin letters, digits or underscore (leading @ ignored)."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    if text.startswith("@"):
        text = text[1:].strip()
    return text


def validate_username(username: str) -> str:
    if not USERNAME_RE.match(username):
        raise ApiError("invalid_username", "Ник Roblox: 3–20 латинских букв, цифр или _", 400)
    return username


def parse_place_id(raw: Any) -> Optional[int]:
    """Extract a Roblox place id from a plain number, a game URL or a deep link.

    Supported examples:
      4483381587
      https://www.roblox.com/games/4483381587/Game-Name
      https://www.roblox.com/games/start?placeId=4483381587
      roblox://experiences/start?placeId=4483381587
      roblox://placeId=4483381587
    """
    if raw is None:
        return None
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw >= 1000 else None
    text = str(raw).strip().strip('"').strip("'")
    if not text:
        return None
    if PLACE_ID_RE.match(text):
        return int(text)
    try:
        decoded = urllib.parse.unquote(text)
    except Exception:
        decoded = text
    # Query parameter placeId=... (URLs, roblox:// deep links, roblox-player strings)
    m = re.search(r"[?&+]placeId[=:]([0-9]{4,20})", decoded, re.IGNORECASE)
    if m:
        return int(m.group(1))
    # /games/<id>/..., /places/<id>, /place/<id>
    m = re.search(r"/(?:games|places|place)/([0-9]{4,20})(?:[/?#&]|$)", decoded, re.IGNORECASE)
    if m:
        return int(m.group(1))
    # Any leftover 4-20 digit token in a roblox URL
    if "roblox" in decoded.lower():
        m = re.search(r"(?<![0-9])([0-9]{4,20})(?![0-9])", decoded)
        if m:
            return int(m.group(1))
    return None


def place_deeplink(place_id: int) -> str:
    return f"roblox://experiences/start?placeId={int(place_id)}"


def _http_json(url: str, payload: Optional[dict] = None, timeout: float = 12.0) -> Any:
    data = None
    headers = {"Accept": "application/json", "User-Agent": "ByeByeDima/2.2 (parental-control)"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return json.loads(raw.decode("utf-8"))


def resolve_roblox_account(username: str) -> dict:
    """Resolve a Roblox nickname via the public username API."""
    users_base = os.environ.get("BYEBYEDIMA_ROBLOX_USERS_API", "https://users.roblox.com").rstrip("/")
    try:
        data = _http_json(f"{users_base}/v1/usernames/users", {"usernames": [username], "excludeBannedUsers": False})
    except Exception as exc:
        log.warning("Roblox username lookup failed for %s: %s", username, exc)
        raise ApiError("roblox_lookup_failed", "Не удалось проверить ник в Roblox", 502)
    rows = data.get("data") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ApiError("roblox_user_not_found", f"Аккаунт Roblox «{username}» не найден", 404)
    row = rows[0] if isinstance(rows[0], dict) else {}
    try:
        uid = int(row.get("id"))
    except Exception:
        raise ApiError("roblox_user_not_found", f"Аккаунт Roblox «{username}» не найден", 404)
    return {
        "id": uid,
        "name": str(row.get("name") or username),
        "display_name": str(row.get("displayName") or row.get("name") or username),
    }


def find_account_place(user_id: int) -> dict:
    """Pick the account's most recent public experience (start place)."""
    games_base = os.environ.get("BYEBYEDIMA_ROBLOX_GAMES_API", "https://games.roblox.com").rstrip("/")
    url = f"{games_base}/v2/users/{int(user_id)}/games?accessFilter=Public&limit=10&sortOrder=Desc"
    try:
        data = _http_json(url)
    except Exception as exc:
        log.warning("Roblox games lookup failed for user %s: %s", user_id, exc)
        raise ApiError("roblox_lookup_failed", "Не удалось получить плейсы аккаунта Roblox", 502)
    rows = data.get("data") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        rows = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        root = row.get("rootPlace") if isinstance(row.get("rootPlace"), dict) else {}
        try:
            # Only rootPlace.id is a playable start place; the universe/experience id is not.
            place_id = int(root.get("id"))
        except Exception:
            continue
        if place_id >= 1000:
            return {
                "place_id": place_id,
                "place_name": str(row.get("name") or f"Place {place_id}"),
                "universe_id": row.get("id"),
            }
    raise ApiError(
        "roblox_no_places",
        "У этого аккаунта нет публичных плейсов — укажите ссылку или ID плейса вручную",
        404,
    )


class PlayManager:
    def __init__(self, test_mode: bool = False, db: Any = None):
        self._lock = threading.RLock()
        self._play_lock = threading.Lock()
        self._minimized: dict[int, int] = {}  # hwnd -> pid
        self._play_active = False
        self._app_exe: Optional[str] = None
        self._app_method: str = "exe"
        self._app_hwnd: int = 0
        self._previous_foreground: int = 0
        self._test_mode = test_mode
        self._db = db
        self._last_request: dict[str, Any] = {"mode": "launch", "username": None, "place_id": None, "place_name": None}

    @property
    def active(self) -> bool:
        with self._lock:
            return self._play_active

    def profile(self) -> dict:
        data = self._db.kv_get("roblox_profile") if self._db is not None else None
        if not isinstance(data, dict):
            data = {}
        return {
            "username": str(data.get("username") or ""),
            "place": str(data.get("place") or ""),
        }

    def _save_profile(self, username: Optional[str] = None, place: Optional[str] = None) -> dict:
        current = self.profile()
        if username is not None:
            current["username"] = str(username).strip()
        if place is not None:
            current["place"] = str(place).strip()[:200]
        if self._db is not None:
            self._db.kv_set("roblox_profile", current)
        return current

    def status(self) -> dict:
        with self._lock:
            return {
                "playing": self._play_active,
                "app": "Roblox" if self._play_active else None,
                "exe": self._app_exe,
                "minimized": len(self._minimized),
                "mode": self._last_request.get("mode"),
                "username": self._last_request.get("username"),
                "place_id": self._last_request.get("place_id"),
                "place_name": self._last_request.get("place_name"),
            }

    # ------------------------------------------------------------------
    def play(self, mode: str = "launch", username: Optional[str] = None, place: Optional[str] = None) -> dict:
        """Launch Roblox.

        mode:
          * launch        — open Roblox Player normally (saved login on the PC);
          * place         — join a place from a link / numeric id (or the saved one);
          * account_place — resolve the Roblox nickname via public API, take the
                            account's most recent public place and join it directly.

        Repeated launch taps while Roblox is already active stay idempotent; joining
        a place always sends a fresh deep link.
        """
        mode = str(mode or "launch").strip().lower()
        if mode not in ("launch", "place", "account_place"):
            raise ApiError("invalid_request", "Неизвестный режим запуска Roblox", 400)
        with self._play_lock:
            if mode == "launch":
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
                            "mode": "launch",
                            "username": self.profile().get("username") or None,
                            "place_id": None,
                            "place_name": None,
                        }
            return self._play_impl(mode=mode, username=username, place=place)

    def _play_impl(self, mode: str = "launch", username: Optional[str] = None, place: Optional[str] = None) -> dict:
        # ---- profile + target place (network lookup happens before launch) ----
        clean_username = normalize_username(username)
        if clean_username is not None:
            validate_username(clean_username)
        current_profile = self.profile()
        place_id: Optional[int] = None
        place_name: Optional[str] = None
        deep_link: Optional[str] = None
        resolved_username: Optional[str] = clean_username or current_profile.get("username") or None

        if mode == "place":
            raw_place = (str(place).strip() if place is not None else "") or current_profile.get("place") or ""
            place_id = parse_place_id(raw_place)
            if place_id is None:
                raise ApiError(
                    "place_required",
                    "Укажите ссылку или ID плейса (например https://www.roblox.com/games/4483381587)",
                    400,
                )
            deep_link = place_deeplink(place_id)
            self._save_profile(username=clean_username, place=str(place).strip() if place and str(place).strip() else str(place_id))
        elif mode == "account_place":
            if not resolved_username:
                raise ApiError("username_required", "Введите ник Roblox", 400)
            validate_username(resolved_username)
            account = resolve_roblox_account(resolved_username)
            found = find_account_place(account["id"])
            place_id = int(found["place_id"])
            place_name = str(found["place_name"])
            resolved_username = account["name"]
            deep_link = place_deeplink(place_id)
            # Remember the nickname; the place is resolved fresh each time from the account,
            # so it stays empty in the profile (the direct "place" field remains optional/explicit).
            self._save_profile(username=resolved_username)
        else:
            self._save_profile(username=clean_username)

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
            if deep_link:
                if method == "protocol" and not roblox_exe:
                    os.startfile(deep_link)  # type: ignore[attr-defined]
                else:
                    assert roblox_exe
                    subprocess.Popen(
                        [roblox_exe, deep_link],
                        cwd=os.path.dirname(roblox_exe) or None,
                        close_fds=True,
                    )
            elif method == "protocol" and not roblox_exe:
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
            self._last_request = {
                "mode": mode,
                "username": resolved_username,
                "place_id": place_id,
                "place_name": place_name,
            }
            total_minimized = len(self._minimized)

        foreground = False
        for _ in range(10):
            if native.force_foreground(roblox_hwnd):
                foreground = True
                break
            time.sleep(0.15)

        log.info(
            "Play mode: Roblox client %s (hwnd=%s, method=%s, mode=%s, place=%s) foreground=%s minimized=%d total=%d",
            app_exe,
            roblox_hwnd,
            method,
            mode,
            place_id,
            foreground,
            newly_minimized,
            total_minimized,
        )
        result: dict[str, Any] = {
            "playing": True,
            "app": "Roblox",
            "exe": app_exe,
            "method": method,
            "foreground": foreground,
            "minimized": newly_minimized,
            "total_minimized": total_minimized,
            "mode": mode,
            "username": resolved_username,
            "place_id": place_id,
            "place_name": place_name,
        }
        if deep_link:
            result["launch_url"] = deep_link
        return result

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
