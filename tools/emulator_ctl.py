#!/usr/bin/env python3
"""Start the Android emulator detached, wait for boot and dismiss the lock screen.

Configured for low-memory hosts: 1536 MB RAM, 720x1560 @ 320 dpi (360x780 dp),
angle_indirect (D3D11) rendering.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

SDK = Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk"
EMU = SDK / "emulator" / "emulator.exe"
ADB = SDK / "platform-tools" / "adb.exe"
AVD_HOME = Path(os.environ.get("USERPROFILE", "")) / ".android" / "avd"
AVD_NAME = "Medium_Phone_API_36.1"
TEMP = Path(os.environ.get("TEMP", "."))


def run_adb(*args: str, timeout: float = 30.0) -> tuple[int, str]:
    try:
        res = subprocess.run([str(ADB), *args], capture_output=True, timeout=timeout)
        return res.returncode, res.stdout.decode("utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return 1, ""


def kill_emulators() -> None:
    for image in ("qemu-system-x86_64-headless.exe", "qemu-system-x86_64.exe", "emulator.exe", "crashpad_handler.exe"):
        subprocess.run(["taskkill", "/F", "/IM", image], capture_output=True)
    time.sleep(1.5)


def clean_locks() -> None:
    for lock in ("hardware-qemu.ini.lock", "multiinstance.lock"):
        p = AVD_HOME / "Medium_Phone.avd" / lock
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        elif p.exists():
            try:
                p.unlink()
            except OSError:
                pass
    running = TEMP / "avd" / "running"
    if running.exists():
        for child in running.iterdir():
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                try:
                    child.unlink()
                except OSError:
                    pass


def unlock() -> bool:
    for attempt in range(6):
        run_adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
        time.sleep(0.4)
        if attempt >= 2:
            # Power-cycle the display to clear a stuck lock-screen/dream state.
            run_adb("shell", "input", "keyevent", "26")
            time.sleep(1.8)
            run_adb("shell", "input", "keyevent", "26")
            time.sleep(1.0)
        run_adb("shell", "input", "keyevent", "82")
        time.sleep(0.4)
        run_adb("shell", "wm", "dismiss-keyguard")
        time.sleep(0.3)
        run_adb("shell", "input", "swipe", "360", "1350", "360", "300", "180")
        time.sleep(0.9)
        _, out = run_adb("shell", "dumpsys", "window")
        dreaming_false = any("mDreamingLockscreen=false" in line for line in out.splitlines())
        focus_line = next((l.strip() for l in out.splitlines() if "mCurrentFocus" in l), "")
        if dreaming_false and "Launcher" in focus_line or (dreaming_false and "byebyedima" in focus_line):
            return True
        if dreaming_false:
            return True
    return False


def launch_and_wait() -> bool:
    clean_locks()
    log = open(TEMP / "bbd_emu_ctl.log", "wb")
    err = open(TEMP / "bbd_emu_ctl.err.log", "wb")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(
        [
            str(EMU), "-avd", AVD_NAME, "-no-window", "-no-audio", "-no-boot-anim",
            "-gpu", "angle_indirect", "-no-snapshot", "-memory", "1536", "-cores", "4",
            "-skin", "720x1560", "-prop", "qemu.sf.lcd_density=320",
        ],
        stdout=log,	stderr=err, creationflags=flags, close_fds=True, cwd=str(SDK / "emulator"),
    )
    deadline = time.monotonic() + 240
    booted = False
    while time.monotonic() < deadline:
        time.sleep(3)
        rc, out = run_adb("shell", "getprop", "sys.boot_completed", timeout=15)
        if out.strip() == "1":
            booted = True
            break
    return booted


def main() -> int:
    if "--keep-running" not in sys.argv:
        kill_emulators()
    if not launch_and_wait():
        print("emulator boot failed")
        return 1
    time.sleep(2)
    run_adb("shell", "svc", "power", "stayon", "true")
    run_adb("shell", "settings", "put", "system", "screen_off_timeout", "2147483647")
    run_adb("shell", "settings", "put", "secure", "lockscreen.disabled", "1")
    run_adb("shell", "locksettings", "set-disabled", "true")
    ok = unlock()
    print("booted=True unlocked=", ok)
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
