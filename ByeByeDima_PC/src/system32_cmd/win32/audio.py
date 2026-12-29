"""Minimal Win32 Core Audio helper: read/set the default playback master volume.

Used by the screamer overlay to turn the PC volume to 100% (unmuted) for a few
seconds and restore the owner's previous level afterwards. Pure ctypes COM — no
third-party dependency; every failure is non-fatal for callers.
"""

from __future__ import annotations

import ctypes
import threading
import uuid
from typing import Optional

_ole32 = None
_tried = False


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _guid(text: str) -> _GUID:
    return _GUID.from_buffer_copy(uuid.UUID(text).bytes_le)


_CLSID_MMDEVICE_ENUMERATOR = _guid("BCDE0395-E52F-467C-8E3D-C4579291692E")
_IID_IMMDEVICE_ENUMERATOR = _guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
_IID_IAUDIO_ENDPOINT_VOLUME = _guid("5CDF2C82-841E-4546-9722-0CF74078229A")
_CLSCTX_ALL = 23


def _ole():
    global _ole32, _tried
    if not _tried:
        _tried = True
        try:
            lib = ctypes.OleDLL("ole32")
            lib.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            lib.CoInitializeEx.restype = ctypes.c_long
            lib.CoCreateInstance.argtypes = [
                ctypes.POINTER(_GUID), ctypes.c_void_p, ctypes.c_uint32,
                ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p),
            ]
            lib.CoCreateInstance.restype = ctypes.c_long
            _ole32 = lib
        except Exception:
            _ole32 = None
    return _ole32


def _call(ptr: ctypes.c_void_p, index: int, restype, argtypes, *args):
    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    fn = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtbl[index])
    return fn(ptr, *args)


def _release(ptr: ctypes.c_void_p) -> None:
    try:
        _call(ptr, 2, ctypes.c_uint32, [])
    except Exception:
        pass


class MasterVolume:
    """Context manager / helper for the default playback endpoint volume.

    COM is initialized and used on the calling thread; create/use/restore it on
    the same thread (the screamer UI does this on the Tk main thread).
    """

    def __init__(self) -> None:
        self._endpoint: Optional[ctypes.c_void_p] = None
        self._saved_scalar: Optional[float] = None
        self._saved_mute: Optional[bool] = None
        self._lock = threading.Lock()
        self._open()

    def _open(self) -> None:
        ole = _ole()
        if ole is None:
            return
        enum = ctypes.c_void_p()
        device = ctypes.c_void_p()
        endpoint = ctypes.c_void_p()
        try:
            hr = ole.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED; RPC_E_CHANGED_MODE is fine too
            if hr not in (0, 1, -2147417850):
                return
            hr = ole.CoCreateInstance(
                ctypes.byref(_CLSID_MMDEVICE_ENUMERATOR), None, _CLSCTX_ALL,
                ctypes.byref(_IID_IMMDEVICE_ENUMERATOR), ctypes.byref(enum),
            )
            if hr != 0 or not enum:
                return
            hr = _call(enum, 4, ctypes.c_long, [ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)], 0, 0, ctypes.byref(device))
            if hr != 0 or not device:
                return
            hr = _call(
                device, 3, ctypes.c_long,
                [ctypes.POINTER(_GUID), ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)],
                ctypes.byref(_IID_IAUDIO_ENDPOINT_VOLUME), _CLSCTX_ALL, None, ctypes.byref(endpoint),
            )
            if hr != 0 or not endpoint:
                return
            self._endpoint = endpoint
            endpoint = ctypes.c_void_p()
        except Exception:
            self._endpoint = None
        finally:
            if device:
                _release(device)
            if enum:
                _release(enum)
            if endpoint:
                _release(endpoint)

    @property
    def available(self) -> bool:
        return self._endpoint is not None

    def read(self) -> tuple[Optional[float], Optional[bool]]:
        ep = self._endpoint
        if ep is None:
            return None, None
        try:
            scalar = ctypes.c_float(0.0)
            hr = _call(ep, 9, ctypes.c_long, [ctypes.POINTER(ctypes.c_float)], ctypes.byref(scalar))
            if hr != 0:
                return None, None
            mute = ctypes.c_int(0)
            hr2 = _call(ep, 15, ctypes.c_long, [ctypes.POINTER(ctypes.c_int)], ctypes.byref(mute))
            return float(scalar.value), (bool(mute.value) if hr2 == 0 else None)
        except Exception:
            return None, None

    def set_scalar(self, value: float) -> bool:
        ep = self._endpoint
        if ep is None:
            return False
        try:
            v = ctypes.c_float(max(0.0, min(1.0, float(value))))
            hr = _call(ep, 7, ctypes.c_long, [ctypes.c_float, ctypes.c_void_p], v, None)
            return hr == 0
        except Exception:
            return False

    def set_mute(self, muted: bool) -> bool:
        ep = self._endpoint
        if ep is None:
            return False
        try:
            hr = _call(ep, 14, ctypes.c_long, [ctypes.c_int, ctypes.c_void_p], 1 if muted else 0, None)
            return hr == 0
        except Exception:
            return False

    def to_max(self) -> bool:
        """Save the current level once, then unmute and set master volume to 100%."""
        with self._lock:
            if self._endpoint is None:
                return False
            if self._saved_scalar is None:
                scalar, mute = self.read()
                if scalar is None:
                    return False
                self._saved_scalar = scalar
                self._saved_mute = bool(mute) if mute is not None else False
            ok1 = self.set_mute(False)
            ok2 = self.set_scalar(1.0)
            return ok1 or ok2

    def restore(self) -> bool:
        with self._lock:
            if self._endpoint is None or self._saved_scalar is None:
                return False
            ok1 = self.set_scalar(self._saved_scalar)
            if self._saved_mute is not None:
                self.set_mute(self._saved_mute)
            self._saved_scalar = None
            self._saved_mute = None
            return ok1

    def close(self) -> None:
        if self._endpoint is not None:
            try:
                self.restore()
            except Exception:
                pass
            _release(self._endpoint)
            self._endpoint = None
