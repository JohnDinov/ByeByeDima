#!/usr/bin/env python3
"""Tiny adb/uiautomator helper used during manual & automated emulator checks."""

from __future__ import annotations

import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ADB = str(Path.home() / "AppData/Local/Android/Sdk/platform-tools/adb.exe")
if not Path(ADB).exists():
    ADB = "adb"
SHOT_DIR = Path(__file__).resolve().parents[1] / "dist" / "screenshots"
PACKAGE = "com.byebyedima.mobile"


def adb(*args: str, binary: bool = False, timeout: float = 30.0):
    res = subprocess.run([ADB, *args], capture_output=True, timeout=timeout)
    if binary:
        return res.returncode, res.stdout, res.stderr
    out = res.stdout.decode("utf-8", errors="replace")
    err = res.stderr.decode("utf-8", errors="replace")
    return res.returncode, out, err


def dump() -> list[dict]:
    for _ in range(4):
        code, out, err = adb("shell", "uiautomator", "dump", "/sdcard/ui.xml")
        if "dumped" in out.lower():
            break
        time.sleep(0.5)
    tmp = Path(__file__).resolve().parents[1] / "dist" / "_ui.xml"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    rc, data, _ = adb("exec-out", "cat", "/sdcard/ui.xml", binary=True)
    if rc != 0 or not data:
        return []
    tmp.write_bytes(data)
    nodes: list[dict] = []
    try:
        root = ET.fromstring(data.decode("utf-8", errors="replace"))
    except Exception:
        return []
    for el in root.iter("node"):
        bounds = el.attrib.get("bounds", "")
        m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds)
        if not m:
            continue
        x1, y1, x2, y2 = map(int, m.groups())
        nodes.append(
            {
                "text": el.attrib.get("text", ""),
                "desc": el.attrib.get("content-desc", ""),
                "cls": el.attrib.get("class", ""),
                "clickable": el.attrib.get("clickable") == "true",
                "bounds": (x1, y1, x2, y2),
                "center": ((x1 + x2) // 2, (y1 + y2) // 2),
            }
        )
    return nodes


def find(text: str | None = None, desc: str | None = None, contains: bool = False, index: int = 0) -> dict | None:
    matches = []
    for n in dump():
        if text is not None:
            if (text in n["text"]) if contains else (n["text"] == text):
                matches.append(n)
        elif desc is not None:
            if (desc in n["desc"]) if contains else (n["desc"] == desc):
                matches.append(n)
    matches.sort(key=lambda n: (n["bounds"][1], n["bounds"][0]))
    if len(matches) > index:
        return matches[index]
    return None


def wait_for(text: str | None = None, desc: str | None = None, contains: bool = False, timeout: float = 15.0, index: int = 0) -> dict | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        n = find(text, desc, contains, index)
        if n:
            return n
        time.sleep(0.35)
    return None


def tap(text: str | None = None, desc: str | None = None, contains: bool = False, index: int = 0, x: int | None = None, y: int | None = None) -> bool:
    if x is not None and y is not None:
        adb("shell", "input", "tap", str(x), str(y))
        return True
    n = wait_for(text, desc, contains, timeout=8.0, index=index)
    if not n:
        print(f"[ui_auto] NOT FOUND: text={text!r} desc={desc!r} contains={contains}")
        return False
    cx, cy = n["center"]
    adb("shell", "input", "tap", str(cx), str(cy))
    time.sleep(0.4)
    return True


def screenshot(name: str) -> Path:
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    path = SHOT_DIR / name
    rc, data, err = adb("exec-out", "screencap", "-p", binary=True)
    if rc == 0 and data:
        path.write_bytes(data)
        print(f"[ui_auto] screenshot: {path}")
    else:
        print("[ui_auto] screenshot failed", err[:300])
    return path


def texts() -> list[str]:
    return [n["text"] for n in dump() if n["text"]]


def launch_app(activity: str = ".MainActivity", wait: float = 2.0) -> None:
    adb("shell", "am", "start", "-n", f"{PACKAGE}/{activity}")
    time.sleep(wait)


def stop_app() -> None:
    adb("shell", "am", "force-stop", PACKAGE)


def swipe(x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> None:
    adb("shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), str(duration_ms))
    time.sleep(0.5)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "texts"
    if cmd == "texts":
        for n in dump():
            if n["text"] or n["desc"]:
                print(n["bounds"], repr(n["text"]), repr(n["desc"]))
    elif cmd == "shot":
        screenshot(sys.argv[2] if len(sys.argv) > 2 else "screen.png")
    elif cmd == "tap":
        print(tap(text=sys.argv[2], contains=len(sys.argv) > 3))
