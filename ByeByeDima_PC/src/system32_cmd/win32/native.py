"""Low-level Win32 helpers: processes, windows, suspension, icons, session APIs.

Everything here is intentionally defensive: every call checks errors and callers
are expected to handle Win32Error. Only documented, supported mechanisms are used.
"""

from __future__ import annotations

import base64
import ctypes
import io
import os
import struct
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass
from typing import Iterable, Optional

from ..logging_setup import get_logger

log = get_logger("native")

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll")
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
version_dll = ctypes.WinDLL("version", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
TH32CS_SNAPPROCESS = 0x00000002
TH32CS_SNAPTHREAD = 0x00000004
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
MAX_PATH = 260
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_SUSPEND_RESUME = 0x0800
THREAD_SUSPEND_RESUME = 0x0002
THREAD_QUERY_INFORMATION = 0x0040
STILL_ACTIVE = 259

SW_HIDE = 0
SW_SHOWNORMAL = 1
SW_SHOWMINIMIZED = 2
SW_SHOW = 5
SW_MINIMIZE = 6
SW_SHOWMINNOACTIVE = 7
SW_SHOWNA = 8
SW_RESTORE = 9

GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_APPWINDOW = 0x00040000
GW_OWNER = 4
DWMWA_CLOAKED = 14

DIB_RGB_COLORS = 0
DI_NORMAL = 0x0003
BI_RGB = 0
DESKTOP_SWITCHDESKTOP = 0x0100
MB_YESNO = 0x00000004
MB_ICONQUESTION = 0x00000020
MB_TOPMOST = 0x00040000
MB_SETFOREGROUND = 0x00010000
MB_TASKMODAL = 0x00002000
IDYES = 6
IDNO = 7
ERROR_ALREADY_EXISTS = 183
KEYEVENTF_KEYUP = 0x0002
VK_MENU = 0x12

IMAGE_SUBSYSTEM_WINDOWS_GUI = 2
IMAGE_SUBSYSTEM_WINDOWS_CUI = 3

# ---------------------------------------------------------------------------
# Structures
# ---------------------------------------------------------------------------


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * MAX_PATH),
    ]


class THREADENTRY32(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ThreadID", wintypes.DWORD),
        ("th32OwnerProcessID", wintypes.DWORD),
        ("tpBasePri", wintypes.LONG),
        ("tpDeltaPri", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
    ]


class FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]


class ICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", wintypes.BOOL),
        ("xHotspot", wintypes.DWORD),
        ("yHotspot", wintypes.DWORD),
        ("hbmMask", wintypes.HBITMAP),
        ("hbmColor", wintypes.HBITMAP),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


# ---------------------------------------------------------------------------
# Function signatures
# ---------------------------------------------------------------------------
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.GetCurrentProcessId.restype = wintypes.DWORD
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.GetProcessTimes.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(FILETIME),
    ctypes.POINTER(FILETIME),
    ctypes.POINTER(FILETIME),
    ctypes.POINTER(FILETIME),
]
kernel32.GetProcessTimes.restype = wintypes.BOOL
kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
kernel32.GetExitCodeProcess.restype = wintypes.BOOL
kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
kernel32.TerminateProcess.restype = wintypes.BOOL
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD
kernel32.SetConsoleCtrlHandler.argtypes = [ctypes.c_void_p, wintypes.BOOL]
kernel32.SetConsoleCtrlHandler.restype = wintypes.BOOL
kernel32.AttachConsole.argtypes = [wintypes.DWORD]
kernel32.AttachConsole.restype = wintypes.BOOL
kernel32.ProcessIdToSessionId.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
kernel32.ProcessIdToSessionId.restype = wintypes.BOOL
kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32FirstW.restype = wintypes.BOOL
kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.restype = wintypes.BOOL
kernel32.Thread32First.argtypes = [wintypes.HANDLE, ctypes.POINTER(THREADENTRY32)]
kernel32.Thread32First.restype = wintypes.BOOL
kernel32.Thread32Next.argtypes = [wintypes.HANDLE, ctypes.POINTER(THREADENTRY32)]
kernel32.Thread32Next.restype = wintypes.BOOL
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
kernel32.GetSystemDirectoryW.argtypes = [wintypes.LPWSTR, wintypes.UINT]
kernel32.GetSystemDirectoryW.restype = wintypes.UINT
kernel32.GetWindowsDirectoryW.argtypes = [wintypes.LPWSTR, wintypes.UINT]
kernel32.GetWindowsDirectoryW.restype = wintypes.UINT
kernel32.LocalFree.argtypes = [ctypes.c_void_p]
kernel32.LocalFree.restype = ctypes.c_void_p

ntdll.NtSuspendProcess.argtypes = [wintypes.HANDLE]
ntdll.NtSuspendProcess.restype = wintypes.LONG
ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
ntdll.NtResumeProcess.restype = wintypes.LONG

user32.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindow.restype = wintypes.HWND
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.BringWindowToTop.restype = wintypes.BOOL
user32.GetForegroundWindow.restype = wintypes.HWND
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.AttachThreadInput.restype = wintypes.BOOL
user32.SetFocus.argtypes = [wintypes.HWND]
user32.SetFocus.restype = wintypes.HWND
user32.SwitchToThisWindow.argtypes = [wintypes.HWND, wintypes.BOOL]
user32.SwitchToThisWindow.restype = None
user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_void_p]
user32.keybd_event.restype = None
user32.LockWorkStation.restype = wintypes.BOOL
user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
user32.OpenInputDesktop.restype = wintypes.HANDLE
user32.CloseDesktop.argtypes = [wintypes.HANDLE]
user32.CloseDesktop.restype = wintypes.BOOL
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.MessageBoxW.argtypes = [
    wintypes.HWND,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.UINT,
]
user32.MessageBoxW.restype = ctypes.c_int
user32.PrivateExtractIconsW.argtypes = [
    wintypes.LPCWSTR,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.POINTER(wintypes.HICON),
    ctypes.POINTER(wintypes.UINT),
    wintypes.UINT,
    wintypes.UINT,
]
user32.PrivateExtractIconsW.restype = wintypes.UINT
shell32.ExtractIconExW.argtypes = [
    wintypes.LPCWSTR,
    ctypes.c_int,
    ctypes.POINTER(wintypes.HICON),
    ctypes.POINTER(wintypes.HICON),
    wintypes.UINT,
]
shell32.ExtractIconExW.restype = wintypes.UINT
user32.DestroyIcon.argtypes = [wintypes.HICON]
user32.DestroyIcon.restype = wintypes.BOOL
user32.GetIconInfo.argtypes = [wintypes.HICON, ctypes.POINTER(ICONINFO)]
user32.GetIconInfo.restype = wintypes.BOOL
user32.DrawIconEx.argtypes = [
    wintypes.HDC,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HICON,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
    wintypes.HBRUSH,
    wintypes.UINT,
]
user32.DrawIconEx.restype = wintypes.BOOL
user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.ReleaseDC.restype = ctypes.c_int
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
user32.RegisterClassW.argtypes = [ctypes.c_void_p]
user32.RegisterClassW.restype = wintypes.ATOM
user32.CreateWindowExW.argtypes = [
    wintypes.DWORD,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HWND,
    wintypes.HMENU,
    wintypes.HINSTANCE,
    ctypes.c_void_p,
]
user32.CreateWindowExW.restype = wintypes.HWND
user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.GetMessageW.argtypes = [
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
]
user32.GetMessageW.restype = wintypes.BOOL
user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.restype = ctypes.c_ssize_t
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
user32.PostQuitMessage.argtypes = [ctypes.c_int]

gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.DeleteDC.restype = wintypes.BOOL
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteObject.restype = wintypes.BOOL
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.CreateDIBSection.argtypes = [
    wintypes.HDC,
    ctypes.POINTER(BITMAPINFO),
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_void_p),
    wintypes.HANDLE,
    wintypes.DWORD,
]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP

shell32.IsUserAnAdmin.restype = wintypes.BOOL

dwmapi.DwmGetWindowAttribute.argtypes = [
    wintypes.HWND,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
]
dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

version_dll.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
version_dll.GetFileVersionInfoSizeW.restype = wintypes.DWORD
version_dll.GetFileVersionInfoW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_void_p,
]
version_dll.GetFileVersionInfoW.restype = wintypes.BOOL
version_dll.VerQueryValueW.argtypes = [
    ctypes.c_void_p,
    wintypes.LPCWSTR,
    ctypes.POINTER(ctypes.c_void_p),
    ctypes.POINTER(wintypes.UINT),
]
version_dll.VerQueryValueW.restype = wintypes.BOOL


class Win32Error(OSError):
    def __init__(self, action: str, code: Optional[int] = None):
        self.action = action
        self.winerror = ctypes.get_last_error() if code is None else code
        super().__init__(self.winerror, f"{action} failed: {ctypes.FormatError(self.winerror).strip()}")


# ---------------------------------------------------------------------------
# Processes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ProcessInfo:
    pid: int
    ppid: int
    exe_name: str
    exe_path: str
    session_id: int
    threads: int


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    pid: int
    title: str
    class_name: str
    visible: bool
    cloaked: bool
    minimized: bool
    tool_window: bool
    has_owner: bool
    ex_style: int
    style: int
    rect: tuple[int, int, int, int]


def current_session_id() -> int:
    sid = wintypes.DWORD(0)
    if kernel32.ProcessIdToSessionId(kernel32.GetCurrentProcessId(), ctypes.byref(sid)):
        return int(sid.value)
    return -1


def session_id_for_pid(pid: int) -> int:
    sid = wintypes.DWORD(0)
    if kernel32.ProcessIdToSessionId(pid, ctypes.byref(sid)):
        return int(sid.value)
    return -1


def process_image_path(pid: int) -> Optional[str]:
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return None
    try:
        size = wintypes.DWORD(32768)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value
        return None
    finally:
        kernel32.CloseHandle(h)


def process_creation_time_handle(h) -> int:
    c = FILETIME()
    e = FILETIME()
    k = FILETIME()
    u = FILETIME()
    if not kernel32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(k), ctypes.byref(u)):
        return 0
    return (c.dwHighDateTime << 32) | c.dwLowDateTime


def process_creation_time(pid: int) -> int:
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return 0
    try:
        return process_creation_time_handle(h)
    finally:
        kernel32.CloseHandle(h)


def is_process_alive(pid: int) -> bool:
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return False
    try:
        code = wintypes.DWORD(0)
        if kernel32.GetExitCodeProcess(h, ctypes.byref(code)):
            return code.value == STILL_ACTIVE
        return True
    finally:
        kernel32.CloseHandle(h)


def list_processes() -> list[ProcessInfo]:
    """Snapshot of all processes (Toolhelp32). Never raises, returns [] on failure."""
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return []
    result: list[ProcessInfo] = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if not kernel32.Process32FirstW(snap, ctypes.byref(entry)):
            return result
        while True:
            pid = int(entry.th32ProcessID)
            if pid:
                path = process_image_path(pid) or ""
                result.append(
                    ProcessInfo(
                        pid=pid,
                        ppid=int(entry.th32ParentProcessID),
                        exe_name=entry.szExeFile,
                        exe_path=path,
                        session_id=session_id_for_pid(pid),
                        threads=int(entry.cntThreads),
                    )
                )
            if not kernel32.Process32NextW(snap, ctypes.byref(entry)):
                break
    finally:
        kernel32.CloseHandle(snap)
    return result


def get_pe_subsystem(path: str) -> Optional[int]:
    """Return PE optional header Subsystem (2 = GUI, 3 = console) or None."""
    try:
        with open(path, "rb") as f:
            dos = f.read(64)
            if len(dos) < 64 or dos[:2] != b"MZ":
                return None
            (pe_off,) = struct.unpack_from("<I", dos, 0x3C)
            f.seek(pe_off)
            if f.read(4) != b"PE\x00\x00":
                return None
            f.seek(pe_off + 24 + 68)
            data = f.read(2)
            if len(data) != 2:
                return None
            return struct.unpack("<H", data)[0]
    except OSError:
        return None


def get_file_version_strings(path: str) -> dict[str, str]:
    """Read FileDescription / ProductName / CompanyName from version resources."""
    out: dict[str, str] = {}
    try:
        handle = wintypes.DWORD(0)
        size = version_dll.GetFileVersionInfoSizeW(path, ctypes.byref(handle))
        if not size:
            return out
        buf = ctypes.create_string_buffer(size)
        if not version_dll.GetFileVersionInfoW(path, 0, size, buf):
            return out
        ptr = ctypes.c_void_p()
        length = wintypes.UINT(0)
        if not version_dll.VerQueryValueW(buf, "\\VarFileInfo\\Translation", ctypes.byref(ptr), ctypes.byref(length)):
            return out
        if length.value < 4 or not ptr.value:
            return out
        lang, codepage = struct.unpack("<HH", ctypes.string_at(ptr.value, 4))
        for key in ("FileDescription", "ProductName", "CompanyName"):
            sub = f"\\StringFileInfo\\{lang:04x}{codepage:04x}\\{key}"
            p2 = ctypes.c_void_p()
            l2 = wintypes.UINT(0)
            if version_dll.VerQueryValueW(buf, sub, ctypes.byref(p2), ctypes.byref(l2)) and p2.value and l2.value:
                out[key] = ctypes.wstring_at(p2.value).strip()
        return out
    except Exception:
        return out


def suspend_process(pid: int, expected_creation_time: Optional[int] = None) -> None:
    """Suspend every thread of a process via ntdll!NtSuspendProcess.

    Raises Win32Error on failure (e.g. access denied for elevated processes).
    """
    h = kernel32.OpenProcess(PROCESS_SUSPEND_RESUME | PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        raise Win32Error(f"OpenProcess({pid})")
    try:
        if expected_creation_time:
            actual = process_creation_time_handle(h)
            if actual and actual != expected_creation_time:
                raise Win32Error(f"OpenProcess({pid}) creation time mismatch", 5)
        status = ntdll.NtSuspendProcess(h)
        if status != 0:
            # NTSTATUS -> convert to a Win32-ish error code for diagnostics.
            raise Win32Error(f"NtSuspendProcess({pid})", status & 0xFFFF or 1)
    finally:
        kernel32.CloseHandle(h)


def resume_process(pid: int, expected_creation_time: Optional[int] = None) -> None:
    h = kernel32.OpenProcess(PROCESS_SUSPEND_RESUME | PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        raise Win32Error(f"OpenProcess({pid})")
    try:
        if expected_creation_time:
            actual = process_creation_time_handle(h)
            if actual and actual != expected_creation_time:
                raise Win32Error(f"OpenProcess({pid}) creation time mismatch", 5)
        status = ntdll.NtResumeProcess(h)
        if status != 0:
            raise Win32Error(f"NtResumeProcess({pid})", status & 0xFFFF or 1)
    finally:
        kernel32.CloseHandle(h)


PROCESS_TERMINATE = 0x0001


def terminate_process(pid: int, expected_creation_time: Optional[int] = None) -> None:
    """Terminate a single process (used only to reject launch attempts of frozen apps)."""
    h = kernel32.OpenProcess(PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        raise Win32Error(f"OpenProcess(terminate {pid})")
    try:
        if expected_creation_time:
            actual = process_creation_time_handle(h)
            if actual and actual != expected_creation_time:
                raise Win32Error(f"OpenProcess(terminate {pid}) creation time mismatch", 5)
        if not kernel32.TerminateProcess(h, 1):
            raise Win32Error(f"TerminateProcess({pid})")
    finally:
        kernel32.CloseHandle(h)


def count_suspended_threads(pid: int) -> tuple[int, int]:
    """Diagnostics helper: returns (suspended, total). Increments then decrements
    the suspend count of each thread, so the net state does not change."""
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return (0, 0)
    suspended = 0
    total = 0
    try:
        te = THREADENTRY32()
        te.dwSize = ctypes.sizeof(THREADENTRY32)
        if not kernel32.Thread32First(snap, ctypes.byref(te)):
            return (0, 0)
        while True:
            if te.th32OwnerProcessID == pid:
                total += 1
                th = kernel32.OpenThread(THREAD_SUSPEND_RESUME | THREAD_QUERY_INFORMATION, False, te.th32ThreadID)
                if th:
                    prev = kernel32.SuspendThread(th)
                    if prev is not None and prev != 0xFFFFFFFF and prev >= 1:
                        suspended += 1
                    if prev is not None and prev != 0xFFFFFFFF:
                        kernel32.ResumeThread(th)
                    kernel32.CloseHandle(th)
            if not kernel32.Thread32Next(snap, ctypes.byref(te)):
                break
    finally:
        kernel32.CloseHandle(snap)
    return (suspended, total)


kernel32.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenThread.restype = wintypes.HANDLE
kernel32.SuspendThread.argtypes = [wintypes.HANDLE]
kernel32.SuspendThread.restype = wintypes.DWORD
kernel32.ResumeThread.argtypes = [wintypes.HANDLE]
kernel32.ResumeThread.restype = wintypes.DWORD


def is_admin() -> bool:
    try:
        return bool(shell32.IsUserAnAdmin())
    except Exception:
        return False


def acquire_single_instance_mutex(name: str = "Local\\System32_cmd_SingleInstance") -> Optional[int]:
    """Returns a mutex handle, or None if another instance already holds it."""
    h = kernel32.CreateMutexW(None, False, name)
    if not h:
        raise Win32Error("CreateMutexW")
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(h)
        return None
    return int(h)


# ---------------------------------------------------------------------------
# Windows
# ---------------------------------------------------------------------------


def enum_windows() -> list[WindowInfo]:
    result: list[WindowInfo] = []
    EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _lparam):
        try:
            pid = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            visible = bool(user32.IsWindowVisible(hwnd))
            length = user32.GetWindowTextLengthW(hwnd)
            title = ""
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 2)
                user32.GetWindowTextW(hwnd, buf, length + 2)
                title = buf.value
            cls_buf = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cls_buf, 256)
            style = int(user32.GetWindowLongPtrW(hwnd, GWL_STYLE))
            ex_style = int(user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE))
            cloaked = False
            try:
                cloaked_flag = wintypes.DWORD(0)
                hr = dwmapi.DwmGetWindowAttribute(
                    hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked_flag), ctypes.sizeof(cloaked_flag)
                )
                cloaked = hr == 0 and cloaked_flag.value != 0
            except Exception:
                pass
            rect = RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            owner = user32.GetWindow(hwnd, GW_OWNER)
            result.append(
                WindowInfo(
                    hwnd=int(hwnd) if not isinstance(hwnd, int) else hwnd,
                    pid=int(pid.value),
                    title=title,
                    class_name=cls_buf.value,
                    visible=visible,
                    cloaked=cloaked,
                    minimized=bool(user32.IsIconic(hwnd)),
                    tool_window=bool(ex_style & WS_EX_TOOLWINDOW),
                    has_owner=bool(owner),
                    ex_style=ex_style,
                    style=style,
                    rect=(rect.left, rect.top, rect.right, rect.bottom),
                )
            )
        except Exception:
            pass
        return True

    user32.EnumWindows(EnumProc(callback), 0)
    return result


def windows_for_pid(pid: int) -> list[WindowInfo]:
    return [w for w in enum_windows() if w.pid == pid]


def hide_window(hwnd: int) -> bool:
    return bool(user32.ShowWindow(hwnd, SW_HIDE))


def show_window(hwnd: int, minimized: bool = False) -> bool:
    return bool(user32.ShowWindow(hwnd, SW_SHOWMINNOACTIVE if minimized else SW_SHOW))


def minimize_window(hwnd: int) -> bool:
    return bool(user32.ShowWindow(hwnd, SW_MINIMIZE))


def restore_window(hwnd: int) -> bool:
    return bool(user32.ShowWindow(hwnd, SW_RESTORE))


def is_window(hwnd: int) -> bool:
    return bool(user32.IsWindow(hwnd))


def is_window_visible(hwnd: int) -> bool:
    return bool(user32.IsWindowVisible(hwnd))


def is_window_minimized(hwnd: int) -> bool:
    return bool(user32.IsIconic(hwnd))


def window_pid(hwnd: int) -> int:
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def window_rect(hwnd: int) -> tuple[int, int, int, int]:
    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


def window_title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 2)
    user32.GetWindowTextW(hwnd, buf, length + 2)
    return buf.value


def _nudge_foreground() -> None:
    """Synthesize a harmless ALT tap so the shell grants us foreground rights."""
    try:
        user32.keybd_event(VK_MENU, 0, 0, None)
        user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, None)
    except Exception:
        pass


def force_foreground(hwnd: int) -> bool:
    """Best-effort bring a top-level window to the foreground from background."""
    if not hwnd or not is_window(hwnd):
        return False
    if is_window_minimized(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    else:
        user32.ShowWindow(hwnd, SW_SHOW)
    fg = user32.GetForegroundWindow()
    if fg == hwnd:
        return True
    cur_thread = kernel32.GetCurrentThreadId()
    fg_thread = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    target_thread = user32.GetWindowThreadProcessId(hwnd, None)
    attached: list[tuple[int, int]] = []
    try:
        for other in {fg_thread, target_thread}:
            if other and other != cur_thread:
                if user32.AttachThreadInput(cur_thread, other, True):
                    attached.append((cur_thread, other))
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        user32.SetFocus(hwnd)
        if user32.GetForegroundWindow() != hwnd:
            _nudge_foreground()
            user32.SetForegroundWindow(hwnd)
            user32.BringWindowToTop(hwnd)
        if user32.GetForegroundWindow() != hwnd:
            user32.SwitchToThisWindow(hwnd, True)
    finally:
        for a, b in attached:
            user32.AttachThreadInput(a, b, False)
    time.sleep(0.05)
    return user32.GetForegroundWindow() == hwnd


def foreground_window() -> int:
    return int(user32.GetForegroundWindow() or 0)


# ---------------------------------------------------------------------------
# Session / power
# ---------------------------------------------------------------------------


def lock_workstation() -> bool:
    """Standard Windows session lock (same as Win+L). Never attempts to unlock."""
    return bool(user32.LockWorkStation())


def is_workstation_locked() -> bool:
    """True when the input desktop is the secure/logon desktop."""
    h = user32.OpenInputDesktop(0, False, DESKTOP_SWITCHDESKTOP)
    if not h:
        return True
    user32.CloseDesktop(h)
    return False


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


user32.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
user32.GetLastInputInfo.restype = wintypes.BOOL
kernel32.GetTickCount.argtypes = []
kernel32.GetTickCount.restype = wintypes.DWORD


def get_idle_seconds() -> float:
    """Seconds since the last keyboard/mouse input in the current interactive session."""
    try:
        lii = LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not user32.GetLastInputInfo(ctypes.byref(lii)):
            return 0.0
        now = int(kernel32.GetTickCount()) & 0xFFFFFFFF
        elapsed_ms = (now - int(lii.dwTime)) & 0xFFFFFFFF
        return elapsed_ms / 1000.0
    except Exception:
        return 0.0


def message_box_yes_no(title: str, text: str) -> bool:
    """Blocking native confirmation dialog. Returns True only if the user pressed Yes."""
    flags = MB_YESNO | MB_ICONQUESTION | MB_TOPMOST | MB_SETFOREGROUND | MB_TASKMODAL
    res = user32.MessageBoxW(None, text, title, flags)
    return res == IDYES


# ---------------------------------------------------------------------------
# Icons
# ---------------------------------------------------------------------------

_icon_cache: dict[str, tuple[float, str]] = {}
_icon_lock = threading.Lock()
_icon_size = 64


def _hicon_to_png_base64(hicon: int, size: int = 64) -> Optional[str]:
    try:
        from PIL import Image
    except Exception:
        return None
    hdc = user32.GetDC(None)
    if not hdc:
        return None
    mem_dc = None
    hbmp = None
    old = None
    try:
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = size
        bmi.bmiHeader.biHeight = -size  # top-down
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB
        bits = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(hdc, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits), None, 0)
        if not hbmp or not bits.value:
            return None
        ctypes.memset(bits.value, 0, size * size * 4)
        mem_dc = gdi32.CreateCompatibleDC(hdc)
        if not mem_dc:
            return None
        old = gdi32.SelectObject(mem_dc, hbmp)
        if not user32.DrawIconEx(mem_dc, 0, 0, hicon, size, size, 0, None, DI_NORMAL):
            return None
        raw = ctypes.string_at(bits.value, size * size * 4)
        # Check whether the icon actually produced any non-transparent pixel.
        if not any(raw[3::4]):
            return None
        img = Image.frombuffer("RGBA", (size, size), raw, "raw", "BGRA", 0, 1)
        # Premultiplied-ish correction: DrawIconEx stores straight alpha in DIB.
        out = io.BytesIO()
        img.save(out, format="PNG", optimize=True)
        return base64.b64encode(out.getvalue()).decode("ascii")
    except Exception as exc:  # pragma: no cover - depends on icon quirks
        log.debug("icon conversion failed: %s", exc)
        return None
    finally:
        try:
            if old and mem_dc:
                gdi32.SelectObject(mem_dc, old)
            if mem_dc:
                gdi32.DeleteDC(mem_dc)
            if hbmp:
                gdi32.DeleteObject(hbmp)
        finally:
            user32.ReleaseDC(None, hdc)


def extract_icon_base64(path: str, size: int = 64) -> Optional[str]:
    """Extract a PNG icon (base64) from an executable, cached by mtime."""
    if not path:
        return None
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        mtime = 0.0
    key = f"{path.lower()}|{size}"
    with _icon_lock:
        cached = _icon_cache.get(key)
        if cached and cached[0] == mtime:
            return cached[1]
    hicon = wintypes.HICON()
    icon_id = wintypes.UINT(0)
    b64: Optional[str] = None
    try:
        count = 0
        try:
            count = int(user32.PrivateExtractIconsW(path, 0, size, size, ctypes.byref(hicon), ctypes.byref(icon_id), 1, 0))
        except Exception:
            count = 0
        if (not count or not hicon.value) and path.lower().endswith(".exe"):
            large = wintypes.HICON()
            try:
                n = shell32.ExtractIconExW(path, 0, ctypes.byref(large), None, 1)
                if n and large.value:
                    hicon = large
                    count = 1
            except Exception:
                count = 0
        if count and hicon.value:
            b64 = _hicon_to_png_base64(int(hicon.value), size)
    finally:
        if hicon.value:
            try:
                user32.DestroyIcon(hicon)
            except Exception:
                pass
    with _icon_lock:
        _icon_cache[key] = (mtime, b64)
    return b64


def clear_icon_cache() -> None:
    with _icon_lock:
        _icon_cache.clear()


# ---------------------------------------------------------------------------
# Hidden message window (for WM_QUERYENDSESSION / logoff cleanup)
# ---------------------------------------------------------------------------

WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010


class ShutdownWatcher:
    """Hidden window that invokes callbacks when Windows is ending the session.

    Used to release all suspended processes before logoff/shutdown.
    """

    def __init__(self, on_query_end: callable, on_end: callable):
        self._on_query_end = on_query_end
        self._on_end = on_end
        self._hwnd = None
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._class_name = f"System32CmdHiddenWindow_{os.getpid()}"
        self._wndproc_ref = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="shutdown-watcher", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=3.0)

    def _run(self) -> None:
        try:
            WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

            class WNDCLASSW(ctypes.Structure):
                _fields_ = [
                    ("style", wintypes.UINT),
                    ("lpfnWndProc", WNDPROC),
                    ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int),
                    ("hInstance", wintypes.HINSTANCE),
                    ("hIcon", wintypes.HICON),
                    ("hCursor", wintypes.HANDLE),
                    ("hbrBackground", wintypes.HBRUSH),
                    ("lpszMenuName", wintypes.LPCWSTR),
                    ("lpszClassName", wintypes.LPCWSTR),
                ]

            def wndproc(hwnd, msg, wparam, lparam):
                try:
                    if msg == WM_QUERYENDSESSION:
                        try:
                            self._on_query_end()
                        except Exception as exc:
                            log.error("shutdown query handler failed: %s", exc)
                        return 1
                    if msg == WM_ENDSESSION:
                        if wparam:
                            try:
                                self._on_end()
                            except Exception:
                                pass
                        return 0
                    if msg == WM_CLOSE:
                        user32.PostQuitMessage(0)
                        return 0
                except Exception:
                    pass
                return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

            self._wndproc_ref = WNDPROC(wndproc)
            wc = WNDCLASSW()
            wc.lpfnWndProc = self._wndproc_ref
            wc.hInstance = kernel32.GetModuleHandleW(None)
            wc.lpszClassName = self._class_name
            user32.RegisterClassW(ctypes.byref(wc))
            hwnd = user32.CreateWindowExW(
                0, self._class_name, "System32_cmd", 0, 0, 0, 0, 0, None, None, wc.hInstance, None
            )
            self._hwnd = hwnd
            self._ready.set()
            if not hwnd:
                return
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as exc:
            log.error("shutdown watcher failed: %s", exc)
            self._ready.set()

    def stop(self) -> None:
        try:
            if self._hwnd:
                user32.PostMessageW(self._hwnd, WM_CLOSE, 0, 0)
        except Exception:
            pass


def set_taskbar_visible(visible: bool) -> None:
    """Hide or restore Windows taskbars (used exclusively by ByeByeDima Lock)."""
    try:
        for cls in ("Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            hwnd = user32.FindWindowW(cls, None)
            if hwnd:
                user32.ShowWindow(hwnd, SW_SHOW if visible else SW_HIDE)
    except Exception:
        pass


def is_taskbar_visible() -> bool:
    try:
        hwnd = user32.FindWindowW("Shell_TrayWnd", None)
        return bool(hwnd) and bool(user32.IsWindowVisible(hwnd))
    except Exception:
        return True


def windows_directory() -> str:
    buf = ctypes.create_unicode_buffer(520)
    n = kernel32.GetWindowsDirectoryW(buf, 520)
    return buf.value[:n] if n else os.environ.get("SystemRoot", r"C:\Windows")
