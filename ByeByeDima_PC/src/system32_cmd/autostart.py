"""Per-user Windows autostart (HKCU Run) management.

Kept in HKCU so the app installs and runs without administrator rights and the
user can always audit or disable it. System32_cmd.exe --disable-autostart
removes the entry and persists the choice in config.json.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

from .logging_setup import get_logger

log = get_logger("autostart")

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "System32_cmd"


def autostart_command(exe_path: Optional[Path] = None) -> str:
    if exe_path is None:
        exe_path = Path(sys.executable if getattr(sys, "frozen", False) else sys.argv[0]).resolve()
    return f'"{exe_path}" --autostart'


def set_autostart(enabled: bool, exe_path: Optional[Path] = None) -> bool:
    try:
        import winreg

        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, autostart_command(exe_path))
                log.info("Autostart enabled: %s", autostart_command(exe_path))
            else:
                try:
                    winreg.DeleteValue(key, VALUE_NAME)
                    log.info("Autostart disabled")
                except FileNotFoundError:
                    pass
        return True
    except OSError as exc:
        log.error("Could not update autostart registry value: %s", exc)
        return False


def is_autostart_enabled() -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return bool(value)
    except OSError:
        return False
