"""Mutual watchdog + autostart repair (service <-> guard process)."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import subprocess
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Optional

from . import persistence
from . import version as V
from .logging_setup import get_logger
from .win32 import native

log = get_logger("guardian")

_GUARD_LOG_CONFIGURED = False


def _scope(data_dir: Path) -> str:
    return hashlib.sha1(str(Path(data_dir).resolve()).lower().encode("utf-8")).hexdigest()[:16]


def _detached_flags() -> int:
    return (
        getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    )


# ---------------------------------------------------------------------------
# Guard process (WinSysHostUpd.exe --guard / WinSysHost.exe --guard)
# ---------------------------------------------------------------------------

def _setup_guard_logging(data_dir: Path) -> None:
    global _GUARD_LOG_CONFIGURED
    if _GUARD_LOG_CONFIGURED:
        return
    try:
        log_dir = Path(data_dir) / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(log_dir / "guard.log", maxBytes=500_000, backupCount=2, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S"))
        logging.getLogger().addHandler(handler)
        logging.getLogger().setLevel(logging.INFO)
        _GUARD_LOG_CONFIGURED = True
    except Exception:
        pass


def _config_autostart(data_dir: Path) -> bool:
    try:
        raw = json.loads((Path(data_dir) / "config.json").read_text(encoding="utf-8"))
        return bool(raw.get("autostart", True))
    except Exception:
        return True


def _runtime_pid(data_dir: Path) -> Optional[int]:
    try:
        raw = json.loads((Path(data_dir) / "runtime.json").read_text(encoding="utf-8"))
        pid = int(raw.get("pid", 0))
    except Exception:
        return None
    if pid <= 0 or not native.is_process_alive(pid):
        return None
    try:
        path = native.process_image_path(pid) or ""
        name = Path(path).name.lower()
        if name and name not in persistence.service_process_names():
            return None
    except Exception:
        pass
    return pid


def _service_cmd(service_exe: Path) -> list[str]:
    exe = Path(service_exe)
    if exe.name.lower() in persistence.service_process_names():
        return [str(exe), "--autostart"]
    if getattr(sys, "frozen", False):
        return [str(exe), "--autostart"]
    return [sys.executable, "-X", "utf8", "-m", "system32_cmd", "--autostart"]


def _spawn_service(service_exe: Path, data_dir: Path, install_dir: Path, test_mode: bool) -> Optional[subprocess.Popen]:
    cmd = _service_cmd(service_exe)
    cmd += ["--data-dir", str(Path(data_dir).resolve())]
    env = os.environ.copy()
    env["BYEBYEDIMA_DATA_DIR"] = str(Path(data_dir).resolve())
    env["BYEBYEDIMA_GUARD"] = "1"
    if test_mode:
        env["BYEBYEDIMA_TEST_MODE"] = "1"
    try:
        proc = subprocess.Popen(
            cmd,
            env=env,
            cwd=str(install_dir if Path(install_dir).is_dir() else Path(data_dir)),
            creationflags=_detached_flags(),
            close_fds=True,
        )
        log.warning("Service process was missing; restarted (pid=%s)", proc.pid)
        return proc
    except Exception as exc:
        log.error("Could not restart service: %s", exc)
        return None


def run_guard(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--guard", action="store_true")
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--install-dir", default=None)
    parser.add_argument("--service-exe", default=None)
    args, _unknown = parser.parse_known_args(argv)
    from .config import default_data_dir

    data_dir = Path(args.data_dir).expanduser().resolve() if args.data_dir else default_data_dir()
    _setup_guard_logging(data_dir)
    test_mode = os.environ.get("BYEBYEDIMA_TEST_MODE", "").strip().lower() in {"1", "true", "yes"}
    muted = os.environ.get("BYEBYEDIMA_GUARD_MUTED", "").strip() == "1"
    install_dir = Path(args.install_dir).expanduser().resolve() if args.install_dir else Path(sys.executable).resolve().parent
    if args.service_exe:
        service_exe = Path(args.service_exe).expanduser().resolve()
    else:
        service_exe = install_dir / V.SERVICE_EXE
        if not service_exe.exists():
            service_exe = install_dir / V.LEGACY_SERVICE_EXE

    mutex = None
    try:
        mutex = native.acquire_single_instance_mutex(f"Local\\WinSysHostGuard_{_scope(data_dir)}")
    except Exception as exc:
        log.error("Guard mutex error: %s", exc)
        return 1
    if mutex is None:
        return 0
    marker = persistence.read_pause_marker(data_dir)
    if marker and marker.get("hold"):
        log.info("Guard exiting before start: hold marker (%s)", marker.get("reason"))
        if mutex:
            try:
                native.kernel32.CloseHandle(mutex)
            except Exception:
                pass
        return 0

    started = time.time()
    persistence.write_guard_info(
        data_dir,
        {
            "pid": os.getpid(),
            "started_at": started,
            "executable": str(Path(sys.executable).resolve()),
            "service_exe": str(service_exe),
            "install_dir": str(install_dir),
            "data_dir": str(data_dir),
        },
    )
    log.info("Guard started (pid=%d, service=%s, data=%s)", os.getpid(), service_exe.name, data_dir)
    repair_interval = 4.0
    try:
        repair_interval = max(1.0, float(os.environ.get("BYEBYEDIMA_REPAIR_INTERVAL", "4")))
    except ValueError:
        pass
    last_repair = 0.0
    last_spawn = 0.0
    seen_process_since: Optional[float] = None
    try:
        while True:
            now = time.monotonic()
            marker = persistence.read_pause_marker(data_dir)
            if marker:
                if marker.get("hold"):
                    log.info("Guard exiting: hold marker (%s)", marker.get("reason"))
                    break
                # A new service clears the pause marker on startup; also detect a fresh runtime.
                expires = marker.get("expires_at")
                fresh_runtime = False
                try:
                    rt_path = Path(data_dir) / "runtime.json"
                    created = float(marker.get("created_at", 0))
                    if rt_path.exists() and rt_path.stat().st_mtime >= created and _runtime_pid(data_dir):
                        fresh_runtime = True
                except Exception:
                    pass
                if fresh_runtime:
                    persistence.clear_pause_marker(data_dir)
                    continue
                if expires is not None:
                    try:
                        if float(expires) <= time.time():
                            persistence.clear_pause_marker(data_dir)
                            continue
                    except (TypeError, ValueError):
                        pass
                time.sleep(0.4)
                continue

            if not muted:
                pid = _runtime_pid(data_dir)
                if pid is None:
                    # The service mutex guarantees only one live instance; a stale
                    # PyInstaller bootloader parent must not block recovery.
                    if now - last_spawn >= 2.0:
                        last_spawn = now
                        _spawn_service(service_exe, data_dir, install_dir, test_mode)
                else:
                    seen_process_since = None

                if persistence.persist_enabled(test_mode) and now - last_repair >= repair_interval:
                    last_repair = now
                    try:
                        if _config_autostart(data_dir):
                            persistence.ensure_autostart(service_exe, data_dir=data_dir)
                    except Exception as exc:
                        log.debug("Guard autostart repair failed: %s", exc)
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        info = persistence.read_guard_info(data_dir)
        if info and int(info.get("pid", 0) or 0) == os.getpid():
            try:
                persistence.guard_file(data_dir).unlink(missing_ok=True)
            except OSError:
                pass
        if mutex:
            try:
                native.kernel32.CloseHandle(mutex)
            except Exception:
                pass
        log.info("Guard stopped (pid=%d)", os.getpid())
    return 0


# ---------------------------------------------------------------------------
# Service-side supervisor
# ---------------------------------------------------------------------------

class GuardSupervisor:
    """Runs inside the service: keeps the guard alive and repairs autostart."""

    def __init__(
        self,
        config: Any,
        service_exe: Path,
        install_dir: Path,
        test_mode: bool,
    ):
        self.config = config
        self.data_dir = Path(config.data_dir)
        self.service_exe = Path(service_exe).resolve()
        self.install_dir = Path(install_dir).resolve()
        self.test_mode = bool(test_mode)
        self.guard_on = persistence.guard_enabled(self.test_mode)
        self.persist_on = persistence.persist_enabled(self.test_mode)
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_repair = 0.0
        self._repair_interval = 4.0
        try:
            self._repair_interval = max(1.0, float(os.environ.get("BYEBYEDIMA_REPAIR_INTERVAL", "4")))
        except ValueError:
            pass
        self._spawned_pid: Optional[int] = None
        self._last_guard_spawn = 0.0

    @property
    def enabled(self) -> bool:
        return self.guard_on or self.persist_on

    def start(self) -> None:
        if not self.enabled:
            return
        # A real service start supersedes any pause/hold marker from a previous stop/update.
        persistence.clear_pause_marker(self.data_dir)
        try:
            if self.persist_on and bool(self.config.get("autostart", default=True)):
                persistence.ensure_autostart(self.service_exe, data_dir=self.data_dir)
            if self.guard_on and persistence.guard_pid_alive(self.data_dir) is None:
                persistence.spawn_guard(self.service_exe, self.data_dir, self.install_dir, self.test_mode)
                self._last_guard_spawn = time.monotonic()
        except Exception as exc:
            log.warning("Guard supervisor initial start failed: %s", exc)
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="guard-supervisor", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.wait(1.2):
            try:
                if persistence.pause_active(self.data_dir):
                    continue
                if (
                    self.guard_on
                    and persistence.guard_pid_alive(self.data_dir) is None
                    and time.monotonic() - self._last_guard_spawn >= 5.0
                ):
                    self._last_guard_spawn = time.monotonic()
                    proc = persistence.spawn_guard(self.service_exe, self.data_dir, self.install_dir, self.test_mode)
                    if proc is not None:
                        self._spawned_pid = proc.pid
                now = time.monotonic()
                if self.persist_on and bool(self.config.get("autostart", default=True)) and now - self._last_repair >= self._repair_interval:
                    self._last_repair = now
                    persistence.ensure_autostart(self.service_exe, data_dir=self.data_dir)
            except Exception as exc:
                log.debug("Guard supervisor tick failed: %s", exc)

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def prepare_service_stop(self, reason: str) -> None:
        """Called from the service shutdown path (graceful stops only).

        * update  -> pause guard for 4 min, stop guard so the updater can replace exes;
        * uninstall -> hold marker + stop guard + remove every autostart layer;
        * stop/cli -> hold marker + stop guard + remove repeating task (Run stays for next logon);
        * console/session-end -> hold marker + stop guard.
        """
        if not self.enabled:
            return
        # Stop the supervisor loop first so it cannot respawn the guard during shutdown.
        self.stop()
        try:
            log.info("prepare_service_stop reason=%s guard_on=%s persist_on=%s", reason, self.guard_on, self.persist_on)
            if reason == "update":
                persistence.write_pause_marker(self.data_dir, hold=False, reason="update", ttl=240.0)
                if self.guard_on:
                    persistence.stop_guard(self.data_dir)
            elif reason == "uninstall":
                persistence.write_pause_marker(self.data_dir, hold=True, reason="uninstall")
                if self.guard_on:
                    persistence.stop_guard(self.data_dir)
                persistence.remove_autostart()
            elif reason in {"cli", "stop"}:
                persistence.write_pause_marker(self.data_dir, hold=True, reason="stop")
                if self.guard_on:
                    persistence.stop_guard(self.data_dir)
                persistence.remove_scheduled_and_guard_entries()
            else:
                persistence.write_pause_marker(self.data_dir, hold=True, reason=reason or "stop")
                if self.guard_on:
                    persistence.stop_guard(self.data_dir)
        except Exception as exc:
            log.debug("prepare_service_stop failed: %s", exc)
