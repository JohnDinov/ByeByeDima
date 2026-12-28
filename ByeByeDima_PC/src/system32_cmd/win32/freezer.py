"""Application freeze manager (v2).

A "frozen" application is:
  1. Suspended at the OS level (ntdll!NtSuspendProcess) so it cannot run or
     accept input — only the processes that were running when the user froze it.
  2. Stripped of its top-level windows (hidden, removing it from ALT+TAB and
     the taskbar).
  3. Protected from re-launch: every *new* process of the frozen application
     (or its helper executables) is rejected immediately — its windows are
     hidden and the process is terminated. Launch attempts are NEVER suspended
     or queued, so unfreezing cannot replay a burst of clicks as dozens of
     windows.

Unfreezing resumes exactly the processes that were suspended at freeze time
and restores their windows. Nothing is launched automatically after unfreeze.
All restrictions are released on unfreeze, program exit, Windows logoff and
before an update.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from typing import Optional

from ..logging_setup import get_logger
from ..protocol import ApiError
from ..security import utc_now_iso
from . import apps as app_discovery
from . import native

log = get_logger("freezer")

# Windows FILETIME epoch offset in seconds between 1601-01-01 and 1970-01-01.
_FILETIME_EPOCH_OFFSET = 11644473600


def _epoch_to_filetime(epoch: float) -> int:
    return int((epoch + _FILETIME_EPOCH_OFFSET) * 10_000_000)


@dataclass
class SuspendedProcess:
    pid: int
    exe_path: str
    creation_time: int
    hidden_windows: dict[int, bool] = field(default_factory=dict)  # hwnd -> was_minimized


@dataclass
class FrozenRecord:
    app_id: str
    name: str
    exe: str
    exe_path: str
    exe_paths: set[str]
    exe_names: set[str]
    icon_b64: Optional[str]
    title: str
    company: str
    memory_mb: int
    frozen_at: str
    frozen_epoch: float
    state: str = "frozen"  # frozen | unfreezing
    suspended: dict[int, SuspendedProcess] = field(default_factory=dict)
    failed_pids: set[int] = field(default_factory=set)
    rejected_launches: int = 0

    def to_public(self, state: Optional[str] = None) -> dict:
        st = state or self.state
        return {
            "id": self.app_id,
            "name": self.name,
            "exe": self.exe,
            "icon": self.icon_b64,
            "icon_mime": "image/png" if self.icon_b64 else None,
            "pids": sorted(self.suspended.keys()),
            "frozen": st in ("frozen", "unfreezing"),
            "status": st,
            "state": st,
            "title": self.title,
            "memory_mb": self.memory_mb,
            "company": self.company,
            "rejected_launches": self.rejected_launches,
            "error": None,
        }


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path)) if path else ""


class FreezeManager:
    def __init__(self, scan_interval: float = 0.1):
        self._lock = threading.RLock()
        self._frozen: dict[str, FrozenRecord] = {}
        self._busy: set[str] = set()
        self._errors: dict[str, str] = {}
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._scan_interval = max(0.05, float(scan_interval))
        self._self_pid = os.getpid()
        self._last_reject_log = 0.0

    # -- lifecycle ----------------------------------------------------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._watcher_loop, name="freeze-watcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)

    # -- queries ------------------------------------------------------------
    def frozen_ids(self) -> set[str]:
        with self._lock:
            return {k for k, r in self._frozen.items() if r.state == "frozen"}

    def is_frozen(self, app_id: str) -> bool:
        with self._lock:
            rec = self._frozen.get(app_id)
            return rec is not None and rec.state == "frozen"

    def snapshot(self) -> dict[str, FrozenRecord]:
        with self._lock:
            return dict(self._frozen)

    def contains_exe_path(self, exe_path: str) -> bool:
        target = _norm(exe_path)
        with self._lock:
            return any(target in rec.exe_paths for rec in self._frozen.values())

    def frozen_count(self) -> int:
        with self._lock:
            return sum(1 for r in self._frozen.values() if r.state == "frozen")

    def busy_ids(self) -> set[str]:
        with self._lock:
            return set(self._busy)

    def get_error(self, app_id: str) -> Optional[str]:
        with self._lock:
            return self._errors.get(app_id)

    def status_for(self, app_id: str, exe_path: str = "") -> tuple[str, Optional[str]]:
        """Return (status, error) for an app id/exe path.

        status: active | frozen | unfreezing | error
        """
        target = _norm(exe_path) if exe_path else ""
        with self._lock:
            rec = self._frozen.get(app_id)
            if rec is None and target:
                for r in self._frozen.values():
                    if target in r.exe_paths:
                        rec = r
                        break
            if rec is not None:
                return rec.state, None
            if app_id in self._busy:
                return "unfreezing", None
            err = self._errors.get(app_id)
            if err:
                return "error", err
            return "active", None

    # -- commands -----------------------------------------------------------
    def freeze(self, app_id: str) -> dict:
        with self._lock:
            existing = self._frozen.get(app_id)
            if existing is not None:
                return existing.to_public()
            if app_id in self._busy:
                raise ApiError("operation_in_progress", "Операция с приложением уже выполняется", 409)
            self._busy.add(app_id)

        try:
            group = app_discovery.find_app(app_id, include_icons=True)
            if group is None:
                msg = "Приложение не найдено среди запущенных"
                with self._lock:
                    self._errors[app_id] = msg
                raise ApiError("app_not_found", msg, 404)
            if app_discovery.is_protected(group.exe_path, group.exe):
                raise ApiError("protected_app", "Системные и защищённые приложения замораживать нельзя", 403)

            with self._lock:
                existing = self._frozen.get(app_id)
                if existing is not None:
                    return existing.to_public()

                frozen_epoch = time.time()
                primary_path = _norm(group.exe_path)
                exe_paths = {_norm(p) for p in group.exe_paths} | {primary_path}
                exe_names = {os.path.basename(p).lower() for p in exe_paths} | {group.exe.lower()}
                record = FrozenRecord(
                    app_id=group.id,
                    name=group.name,
                    exe=group.exe,
                    exe_path=primary_path,
                    exe_paths=exe_paths,
                    exe_names=exe_names,
                    icon_b64=group.icon_b64 or native.extract_icon_base64(group.exe_path, 64),
                    title=group.title,
                    company=group.company,
                    memory_mb=group.memory_mb,
                    frozen_at=utc_now_iso(),
                    frozen_epoch=frozen_epoch,
                )

                errors: list[tuple[int, Exception]] = []
                for pid in sorted(group.pids):
                    try:
                        record.suspended[pid] = self._suspend_one(pid, primary_path)
                    except Exception as exc:
                        errors.append((pid, exc))
                        record.failed_pids.add(pid)

                if group.pids and not record.suspended:
                    self._release_record(record)
                    if any(getattr(e, "winerror", 0) == 5 for _, e in errors):
                        msg = "Не удалось заморозить: приложение запущено с повышенными правами"
                        self._errors[app_id] = msg
                        raise ApiError("access_denied", msg, 403)
                    msg = "Не удалось приостановить приложение"
                    self._errors[app_id] = msg
                    raise ApiError("freeze_failed", msg, 500)

                self._frozen[app_id] = record
                self._errors.pop(app_id, None)
                self._wake.set()
                log.info(
                    "Frozen app %s (%s): suspended %d original process(es), failed %d",
                    record.name,
                    record.exe,
                    len(record.suspended),
                    len(errors),
                )
                return record.to_public()
        finally:
            with self._lock:
                self._busy.discard(app_id)

    def unfreeze(self, app_id: str) -> tuple[bool, Optional[FrozenRecord]]:
        with self._lock:
            if app_id in self._busy:
                raise ApiError("operation_in_progress", "Операция с приложением уже выполняется", 409)
            record = self._frozen.get(app_id)
            if record is None:
                return False, None
            record.state = "unfreezing"
            self._busy.add(app_id)

        try:
            # Give observers a chance to see the "unfreezing" transition state.
            log.info("Unfreezing app %s (%s): resuming %d process(es)", record.name, record.exe, len(record.suspended))
            self._release_record(record)
            with self._lock:
                self._frozen.pop(app_id, None)
                self._errors.pop(app_id, None)
            log.info("Unfrozen app %s (%s): nothing was launched", record.name, record.exe)
            return True, record
        finally:
            with self._lock:
                self._busy.discard(app_id)

    def unfreeze_all(self) -> int:
        with self._lock:
            records = list(self._frozen.values())
            self._frozen.clear()
        for record in records:
            try:
                self._release_record(record)
            except Exception as exc:
                log.error("Failed to release %s: %s", record.name, exc)
        if records:
            log.info("Released %d frozen application(s) on shutdown", len(records))
        return len(records)

    # -- internals ----------------------------------------------------------
    def _suspend_one(self, pid: int, exe_path: str) -> SuspendedProcess:
        creation = native.process_creation_time(pid)
        sp = SuspendedProcess(pid=pid, exe_path=exe_path, creation_time=creation)
        # Hide windows BEFORE suspending: ShowWindow on a suspended UI thread can block.
        try:
            for w in native.windows_for_pid(pid):
                if w.visible and not w.cloaked:
                    sp.hidden_windows[w.hwnd] = w.minimized
                    native.hide_window(w.hwnd)
        except Exception as exc:
            log.debug("Window hiding issue for pid %d: %s", pid, exc)
        try:
            native.suspend_process(pid, creation or None)
        except Exception:
            for hwnd, was_minimized in sp.hidden_windows.items():
                try:
                    if native.is_window(hwnd):
                        native.show_window(hwnd, minimized=was_minimized)
                except Exception:
                    pass
            raise
        return sp

    def _release_record(self, record: FrozenRecord) -> None:
        with self._lock:
            suspended = list(record.suspended.items())
            record.suspended.clear()
        # Resume original processes first, then restore their hidden windows.
        for pid, sp in suspended:
            alive = False
            try:
                if sp.creation_time and native.process_creation_time(pid) == sp.creation_time:
                    alive = True
                    native.resume_process(pid, sp.creation_time)
                elif not sp.creation_time and native.is_process_alive(pid):
                    alive = True
                    native.resume_process(pid)
            except Exception as exc:
                log.warning("Could not resume pid %d (%s): %s", pid, sp.exe_path, exc)
                try:
                    if native.is_process_alive(pid):
                        native.resume_process(pid)
                        alive = True
                except Exception:
                    pass
            if not alive:
                continue
            for hwnd, was_minimized in sp.hidden_windows.items():
                try:
                    if native.is_window(hwnd) and native.window_pid(hwnd) == pid:
                        native.show_window(hwnd, minimized=was_minimized)
                except Exception:
                    pass

    def _watcher_loop(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                has_frozen = bool(self._frozen)
            if not has_frozen:
                self._wake.wait(0.5)
                self._wake.clear()
                continue
            try:
                self._scan()
            except Exception:
                log.exception("Freeze watcher scan failed")
            self._wake.wait(self._scan_interval)
            self._wake.clear()

    def _scan(self) -> None:
        with self._lock:
            if not self._frozen:
                return
            session = native.current_session_id()
            procs = native.list_processes()
            windows = native.enum_windows()
            win_pids = {w.pid for w in windows if w.visible}
            by_pid = {p.pid: p for p in procs}

            for record in self._frozen.values():
                if record.state != "frozen":
                    continue

                # Prune original suspended processes that exited on their own.
                for pid, sp in list(record.suspended.items()):
                    if not native.is_process_alive(pid):
                        record.suspended.pop(pid, None)
                        continue
                    if sp.creation_time:
                        cur = native.process_creation_time(pid)
                        if cur and cur != sp.creation_time:
                            record.suspended.pop(pid, None)

                frozen_filetime = _epoch_to_filetime(record.frozen_epoch)

                for proc in procs:
                    if proc.pid == self._self_pid or proc.session_id != session:
                        continue
                    if not proc.exe_path:
                        continue
                    path = _norm(proc.exe_path)
                    name = proc.exe_name.lower()
                    if path not in record.exe_paths and name not in record.exe_names:
                        continue
                    if app_discovery.is_protected(proc.exe_path, proc.exe_name):
                        continue
                    if proc.pid in record.suspended or proc.pid in record.failed_pids:
                        continue

                    creation = native.process_creation_time(proc.pid)
                    # A process that existed before the freeze was requested is part of the
                    # original application (e.g. failed earlier or a late helper): suspend it.
                    # 2 s margin protects helpers that started just before the freeze click.
                    if creation and creation < frozen_filetime - 20_000_000:
                        try:
                            record.suspended[proc.pid] = self._suspend_one(proc.pid, record.exe_path)
                            record.exe_paths.add(path)
                            record.exe_names.add(name)
                            log.info("Frozen late original process %s (pid %d) of %s", proc.exe_name, proc.pid, record.name)
                        except Exception as exc:
                            record.failed_pids.add(proc.pid)
                            log.warning("Could not suspend original process %s (pid %d): %s", proc.exe_name, proc.pid, exc)
                        continue

                    # Anything started after the freeze is a launch attempt: reject it.
                    # Never suspend or queue it, so unfreeze cannot replay clicks as windows.
                    try:
                        for w in native.windows_for_pid(proc.pid):
                            if w.visible:
                                native.hide_window(w.hwnd)
                        native.terminate_process(proc.pid, creation or None)
                        record.rejected_launches += 1
                        now = time.monotonic()
                        if record.rejected_launches == 1 or now - self._last_reject_log > 2.0:
                            self._last_reject_log = now
                            log.info(
                                "Rejected launch attempt of frozen %s (%s, pid %d); total rejected=%d",
                                record.name,
                                proc.exe_name,
                                proc.pid,
                                record.rejected_launches,
                            )
                    except Exception as exc:
                        # Process may have exited by itself or be elevated; nothing to queue.
                        log.debug("Launch rejection failed for %s (pid %d): %s", proc.exe_name, proc.pid, exc)

                # Safety: if a suspended original process somehow has a visible window, hide it.
                if record.suspended and win_pids:
                    for w in windows:
                        if w.visible and w.pid in record.suspended:
                            sp = record.suspended[w.pid]
                            if w.hwnd not in sp.hidden_windows:
                                sp.hidden_windows[w.hwnd] = w.minimized
                                native.hide_window(w.hwnd)
