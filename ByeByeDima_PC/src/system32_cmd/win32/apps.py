"""Discovery of running user-facing Windows applications.

The enumerator intentionally protects Windows itself: anything running from the
Windows directory, packaged Store apps (WindowsApps), antivirus products, shell
components and WinSysHost itself are never offered for freezing.
"""

from __future__ import annotations

import hashlib
import os
import threading
from dataclasses import dataclass, field
from typing import Iterable, Optional

from ..logging_setup import get_logger
from . import native

log = get_logger("apps")

# Executables that must never be listed or frozen. Most system binaries are
# already excluded by living under %SystemRoot%; this list adds extra defence
# in depth for AV, shell and our own processes.
PROTECTED_EXE_NAMES = {
    "winsyshost.exe",
    "winsyshostupd.exe",
    "winsyshostui.exe",
    "system32_cmd.exe",
    "system32_cmd_updater.exe",
    "system32_cmd_lock.exe",
    "explorer.exe",
    "dwm.exe",
    "csrss.exe",
    "winlogon.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "smss.exe",
    "svchost.exe",
    "taskhostw.exe",
    "taskmgr.exe",
    "sihost.exe",
    "ctfmon.exe",
    "consent.exe",
    "logonui.exe",
    "userinit.exe",
    "fontdrvhost.exe",
    "wudfhost.exe",
    "runtimebroker.exe",
    "searchhost.exe",
    "searchapp.exe",
    "startmenuexperiencehost.exe",
    "shellexperiencehost.exe",
    "applicationframehost.exe",
    "textinputhost.exe",
    "lockapp.exe",
    "securityhealthservice.exe",
    "securityhealthsystray.exe",
    "msmpeng.exe",
    "nissrv.exe",
    "smartscreen.exe",
    "registry",
    "memcompression",
    "system",
    "idle",
    "msedgewebview2.exe",
    # Antivirus / security suites (also excluded by install path below).
    "avastui.exe",
    "avastsvc.exe",
    "avastbrowser.exe",
    "avgui.exe",
    "avgsvc.exe",
    "avp.exe",
    "avpui.exe",
    "kavfs.exe",
    "ekrn.exe",
    "egui.exe",
    "bdagent.exe",
    "bdservicehost.exe",
    "mcshield.exe",
    "mcuicnt.exe",
    "nortonsecurity.exe",
    "nswsc.exe",
    "drweb32w.exe",
    "dwengine.exe",
    "mbam.exe",
    "mbamservice.exe",
    "hitmanpro.exe",
    "sophosui.exe",
    "ekrn.exe",
}

PROTECTED_DIR_MARKERS = (
    "\\windows defender\\",
    "\\windows defender advanced threat protection\\",
    "\\microsoft\\windows defender",
    "\\avast software\\",
    "\\avg\\",
    "\\kaspersky lab\\",
    "\\eset\\",
    "\\bitdefender\\",
    "\\dr.web\\",
    "\\mcafee\\",
    "\\norton\\",
    "\\nortonlifelock\\",
    "\\malwarebytes\\",
    "\\trend micro\\",
    "\\sophos\\",
    "\\comodo\\",
)

# Helpers that are only shown when they own a real top-level window.
IGNORED_HELPERS = {
    "msedgewebview2.exe",
    "chrome_proxy.exe",
    "elevation_service.exe",
    "notification_helper.exe",
    "crashpad_handler.exe",
    "crashreporter.exe",
    "werfault.exe",
    "conhost.exe",
}

SHELL_WINDOW_CLASSES = {
    "Progman",
    "WorkerW",
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "Windows.UI.Core.CoreWindow",
    "ApplicationManager_DesktopShellWindow",
    "MultitaskingViewFrame",
    "ForegroundStaging",
    "XamlExplorerHostIslandWindow",
    "TopLevelWindowForOverflowXamlIsland",
}


@dataclass
class AppGroup:
    id: str
    name: str
    exe: str
    exe_path: str
    exe_paths: set[str] = field(default_factory=set)
    pids: set[int] = field(default_factory=set)
    title: str = ""
    icon_b64: Optional[str] = None
    has_window: bool = False
    memory_mb: int = 0
    company: str = ""

    def to_public(self, frozen: bool) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "exe": self.exe,
            "icon": self.icon_b64,
            "icon_mime": "image/png" if self.icon_b64 else None,
            "pids": sorted(self.pids),
            "frozen": frozen,
            "status": "frozen" if frozen else "running",
            "title": self.title,
            "memory_mb": self.memory_mb,
            "company": self.company,
        }


_name_cache: dict[str, tuple[float, str, str, int]] = {}
_name_lock = threading.Lock()


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path)) if path else ""


def _win_dir() -> str:
    return os.path.normcase(os.path.abspath(native.windows_directory()))


def is_protected(exe_path: str, exe_name: str = "") -> bool:
    """True if the executable belongs to Windows, AV or our own program."""
    if not exe_path:
        return True
    low = exe_path.lower().replace("/", "\\")
    name = (exe_name or os.path.basename(low)).lower()
    if name in PROTECTED_EXE_NAMES:
        return True
    win = _win_dir()
    norm = os.path.normcase(os.path.abspath(exe_path))
    if norm == win or norm.startswith(win + os.sep):
        return True
    if "\\program files\\windowsapps\\" in low or "\\program files (x86)\\windowsapps\\" in low:
        return True
    for marker in PROTECTED_DIR_MARKERS:
        if marker in low:
            return True
    return False


def _app_id(exe_path: str) -> str:
    return hashlib.sha1(_norm(exe_path).encode("utf-8")).hexdigest()[:12]


def _display_name(exe_path: str, fallback_exe: str) -> tuple[str, str, int]:
    """Return (display_name, company, subsystem) with a small mtime cache."""
    try:
        st = os.stat(exe_path)
        key = _norm(exe_path)
        with _name_lock:
            cached = _name_cache.get(key)
            if cached and cached[0] == st.st_mtime:
                return cached[1], cached[2], cached[3]
    except OSError:
        key = ""
        st = None
    strings = native.get_file_version_strings(exe_path)
    name = (strings.get("FileDescription") or strings.get("ProductName") or "").strip()
    company = (strings.get("CompanyName") or "").strip()
    stem = os.path.splitext(fallback_exe)[0]
    if not name or name.lower() in {fallback_exe.lower(), stem.lower() + ".exe", stem.lower()}:
        name = stem[:1].upper() + stem[1:]
    name = " ".join(name.split())[:64]
    company = company[:64]
    subsystem = native.get_pe_subsystem(exe_path)
    if subsystem is None:
        subsystem = native.IMAGE_SUBSYSTEM_WINDOWS_GUI
    if key and st is not None:
        with _name_lock:
            _name_cache[key] = (st.st_mtime, name, company, subsystem)
            if len(_name_cache) > 512:
                _name_cache.clear()
    return name, company, subsystem


def _primary_windows_by_pid(windows: Iterable[native.WindowInfo]) -> dict[int, list[native.WindowInfo]]:
    out: dict[int, list[native.WindowInfo]] = {}
    for w in windows:
        if not w.visible or w.cloaked or not w.title.strip():
            continue
        left, top, right, bottom = w.rect
        if right - left < 8 or bottom - top < 8:
            continue
        if w.tool_window and not (w.ex_style & native.WS_EX_APPWINDOW):
            continue
        if w.class_name in SHELL_WINDOW_CLASSES:
            continue
        out.setdefault(w.pid, []).append(w)
    return out


def enumerate_app_groups(include_icons: bool = True) -> list[AppGroup]:
    """Enumerate user applications currently running in this desktop session.

    Groups include helper child processes (e.g. Steam's web helpers) so freezing
    the card also covers the whole application rather than one process.
    """
    me = os.getpid()
    session = native.current_session_id()
    procs = [p for p in native.list_processes() if p.pid != me and p.session_id == session]
    by_pid = {p.pid: p for p in procs}
    windows = native.enum_windows()
    windows_by_pid = _primary_windows_by_pid(windows)

    valid: dict[int, str] = {}  # pid -> normcase path, only user apps
    for p in procs:
        path = p.exe_path
        if not path or not os.path.isfile(path):
            continue
        if is_protected(path, p.exe_name):
            continue
        valid[p.pid] = _norm(path)

    # Group primary apps (those owning a visible top-level window) by exe path.
    groups: dict[str, AppGroup] = {}
    pid_to_group: dict[int, str] = {}
    for pid, wins in windows_by_pid.items():
        if pid not in valid:
            continue
        path = valid[pid]
        pid_to_group[pid] = path
        group = groups.get(path)
        if group is None:
            p = by_pid[pid]
            group = AppGroup(
                id=_app_id(path),
                name="",
                exe=os.path.basename(path),
                exe_path=path,
                exe_paths={path},
                pids=set(),
                has_window=True,
            )
            groups[path] = group
        group.pids.add(pid)
        # Prefer a non-minimized, larger window as the app's representative title.
        wins_sorted = sorted(wins, key=lambda w: (not w.minimized, (w.rect[2] - w.rect[0]) * (w.rect[3] - w.rect[1])), reverse=True)
        if wins_sorted and (not group.title or len(wins_sorted[0].title) > len(group.title)):
            group.title = wins_sorted[0].title[:120]

    # Helper / background processes without primary windows. Parents normally
    # have lower PIDs than their children, so processing in PID order lets a
    # helper (e.g. steamwebhelper.exe) attach to its already-created root app.
    remaining = [p for p in procs if p.pid in valid and p.pid not in pid_to_group]
    remaining.sort(key=lambda p: p.pid)
    for p in remaining:
        path = valid[p.pid]
        name = p.exe_name.lower()
        if name in IGNORED_HELPERS:
            continue
        subsystem = native.get_pe_subsystem(path)
        # Console processes are only interesting when they own a window.
        if subsystem not in (None, native.IMAGE_SUBSYSTEM_WINDOWS_GUI):
            continue
        parent = by_pid.get(p.ppid)
        parent_group = None
        if parent is not None:
            parent_group = pid_to_group.get(parent.pid)
            if parent_group is None and parent.pid in valid and valid[parent.pid] in groups:
                parent_group = valid[parent.pid]
        if parent_group is not None:
            group = groups[parent_group]
            group.pids.add(p.pid)
            group.exe_paths.add(path)
            pid_to_group[p.pid] = parent_group
            continue
        # New root application without a visible window (tray / background).
        group = groups.get(path)
        if group is None:
            group = AppGroup(
                id=_app_id(path),
                name="",
                exe=os.path.basename(path),
                exe_path=path,
                exe_paths={path},
                pids=set(),
                has_window=False,
            )
            groups[path] = group
        group.pids.add(p.pid)
        pid_to_group[p.pid] = path

    result: list[AppGroup] = []
    for path, group in groups.items():
        if not group.pids:
            continue
        rep_pid = min(group.pids)
        rep = by_pid.get(rep_pid)
        fallback_exe = rep.exe_name if rep else group.exe
        try:
            display, company, _ = _display_name(group.exe_path, fallback_exe)
        except Exception:
            display, company = os.path.splitext(group.exe)[0].title(), ""
        group.name = display
        group.company = company
        if include_icons:
            try:
                group.icon_b64 = native.extract_icon_base64(group.exe_path, 64)
            except Exception:
                group.icon_b64 = None
        result.append(group)

    result.sort(key=lambda g: g.name.casefold())
    return result


def find_app(app_id: str, include_icons: bool = False) -> Optional[AppGroup]:
    for app in enumerate_app_groups(include_icons=include_icons):
        if app.id == app_id:
            return app
    return None
