"""Server lifecycle for WinSysHost and CLI command dispatch."""

from __future__ import annotations

import ctypes
import http.client
import json
import os
import secrets
import sys
import time
from pathlib import Path
from typing import Any, Optional

from . import guardian, migration, persistence
from .api_server import ApiServer, ControlServer
from .application import Application
from .config import Config, install_dir, is_frozen_exe
from .logging_setup import get_logger, setup_logging
from .security import utc_now_iso
from .version import API_VERSION, APP_NAME, APP_VERSION, LEGACY_UI_EXE, SERVICE_EXE, UI_EXE
from .win32 import native

_console_attached = False


def cli_print(*args: Any) -> None:
    """Print to a console even from a GUI-subsystem (noconsole) executable."""
    global _console_attached
    try:
        if sys.stdout is None:
            if not _console_attached:
                _console_attached = True
                try:
                    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                    kernel32.AttachConsole(-1)  # ATTACH_PARENT_PROCESS
                    sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace")
                    sys.stderr = sys.stdout
                except Exception:
                    return
            else:
                return
        print(*args, flush=True)
    except Exception:
        pass


def _control_call(config: Config, method: str, path: str, body: Optional[dict] = None, timeout: float = 4.0) -> tuple[int, dict]:
    runtime = _read_runtime(config)
    if runtime is None:
        raise FileNotFoundError("runtime.json not found")
    conn = http.client.HTTPConnection("127.0.0.1", int(runtime["port"]), timeout=timeout)
    try:
        payload = json.dumps(body or {}).encode("utf-8")
        conn.request(method, path, body=payload, headers={"X-Control-Token": runtime.get("token", ""), "Content-Type": "application/json"})
        resp = conn.getresponse()
        raw = resp.read()
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            data = {"ok": False, "error": "invalid_response"}
        return resp.status, data
    finally:
        conn.close()


def _read_runtime(config: Config) -> Optional[dict]:
    try:
        data = json.loads(config.runtime_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("pid") and data.get("port"):
            return data
    except Exception:
        pass
    return None


def _pid_alive(pid: int) -> bool:
    try:
        if native.is_process_alive(pid):
            return True
    except Exception:
        pass
    # Fallback via OpenProcess handle existence.
    try:
        h = native.kernel32.OpenProcess(native.PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if h:
            native.kernel32.CloseHandle(h)
            return True
    except Exception:
        pass
    return False


def wait_until_stopped(pid: int, timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _pid_alive(pid):
            return True
        time.sleep(0.15)
    return not _pid_alive(pid)


def stop_running(config: Config, timeout: float = 15.0, reason: str = "cli") -> dict:
    runtime = _read_runtime(config)
    if runtime is None:
        return {"running": False, "stopped": True}
    pid = int(runtime["pid"])
    if not _pid_alive(pid):
        try:
            config.runtime_path.unlink(missing_ok=True)
        except OSError:
            pass
        return {"running": False, "stopped": True}
    try:
        status, data = _control_call(config, "POST", "/stop" if reason == "cli" else "/uninstall", timeout=4.0)
    except Exception as exc:
        return {"running": True, "stopped": False, "error": f"control channel unavailable: {exc}"}
    if status != 200 or not data.get("ok"):
        return {"running": True, "stopped": False, "error": f"control request failed ({status})"}
    stopped = wait_until_stopped(pid, timeout=timeout)
    return {"running": not stopped, "stopped": stopped, "pid": pid}


# ---------------------------------------------------------------------------
# CLI commands
# ---------------------------------------------------------------------------


def cmd_stop(config: Config) -> int:
    res = stop_running(config)
    if res.get("stopped"):
        cli_print(json.dumps({"ok": True, "status": "stopped" if res.get("pid") else "not_running"}))
        return 0
    cli_print(json.dumps({"ok": False, **res}, ensure_ascii=False))
    return 1


def cmd_status(config: Config) -> int:
    runtime = _read_runtime(config)
    if runtime is None or not _pid_alive(int(runtime.get("pid", 0))):
        cli_print(json.dumps({"ok": True, "running": False}))
        return 1
    try:
        status, data = _control_call(config, "GET", "/status", timeout=4.0)
    except Exception as exc:
        cli_print(json.dumps({"ok": False, "running": False, "error": str(exc)}))
        return 1
    cli_print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0 if status == 200 else 1


def _autostart_exe() -> Path:
    if is_frozen_exe():
        return Path(sys.executable).resolve()
    cand = install_dir() / "build_out" / "dist" / SERVICE_EXE
    if cand.exists():
        return cand
    return Path(sys.executable).resolve()


def _delete_uninstall_registry() -> None:
    try:
        import winreg

        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, migration.UNINSTALL_KEY)
    except OSError:
        pass


def _schedule_install_dir_removal(install: Path) -> None:
    try:
        import subprocess

        exe = Path(sys.executable).resolve() if is_frozen_exe() else (install / SERVICE_EXE)
        cmd = f'ping -n 3 127.0.0.1 >nul & del /f /q "{exe}" & rmdir /s /q "{install}"'
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(["cmd.exe", "/c", cmd], creationflags=flags, close_fds=True)
    except Exception:
        pass


def cmd_uninstall(config: Config, purge: bool, remove_files: bool = False) -> int:
    if not config.test_mode:
        persistence.write_pause_marker(config.data_dir, hold=True, reason="uninstall")
    res = stop_running(config, timeout=15.0, reason="uninstall")
    if not res.get("stopped"):
        cli_print(json.dumps({"ok": False, "error": "Could not stop WinSysHost", **res}, ensure_ascii=False))
        return 1
    try:
        persistence.stop_guard(config.data_dir)
    except Exception:
        pass
    persistence.remove_autostart()
    config.set(False, "autostart")
    removed_data = False
    if purge:
        import shutil

        for _ in range(10):
            try:
                if config.data_dir.exists():
                    shutil.rmtree(config.data_dir)
                removed_data = not config.data_dir.exists()
                break
            except OSError:
                time.sleep(0.3)
    if remove_files:
        _delete_uninstall_registry()
        _schedule_install_dir_removal(install_dir())
    cli_print(json.dumps({"ok": True, "autostart_removed": True, "data_removed": removed_data}))
    return 0


def cmd_set_autostart(enabled: bool) -> int:
    config = Config()
    config.set(bool(enabled), "autostart")
    if enabled:
        res = persistence.ensure_autostart(_autostart_exe())
        ok = bool(res.get("run"))
        cli_print(json.dumps({"ok": ok, "autostart": True, "entries": res}, ensure_ascii=False))
        return 0 if ok else 1
    persistence.remove_autostart()
    try:
        # Keep the current session protected, but stop repairing autostart.
        persistence.clear_pause_marker(config.data_dir)
    except Exception:
        pass
    cli_print(json.dumps({"ok": True, "autostart": False}))
    return 0


def cmd_emergency_unlock(config: Config) -> int:
    """Owner emergency unlock: works with or without the running service."""
    runtime = _read_runtime(config)
    if runtime and _pid_alive(int(runtime["pid"])):
        try:
            st, data = _control_call(config, "POST", "/lock/emergency-unlock", timeout=4.0)
            if st == 200 and data.get("ok"):
                cli_print(json.dumps({"ok": True, "mode": "service", "state": data.get("state")}, ensure_ascii=False))
                return 0
        except Exception:
            pass
    # Offline emergency: clear persisted lock state and stop any lock UI processes.
    try:
        from .storage import Database

        db = Database(config.data_path)
        st = db.kv_get("lock_state")
        if isinstance(st, dict) and st.get("state") in ("scheduled", "locked"):
            st["state"] = "finished" if st.get("state") == "locked" else "cancelled"
            st["reason"] = "emergency_owner_offline"
            st["updated_at"] = time.time()
            db.kv_set("lock_state", st)
        db.close()
    except Exception as exc:
        cli_print(json.dumps({"ok": False, "error": f"db: {exc}"}))
        return 1
    native.set_taskbar_visible(True)
    for p in native.list_processes():
        try:
            if p.exe_name.lower() in {UI_EXE.lower(), LEGACY_UI_EXE.lower()}:
                native.terminate_process(p.pid)
        except Exception:
            pass
    cli_print(json.dumps({"ok": True, "mode": "offline_emergency"}))
    return 0


# ---------------------------------------------------------------------------
# Server mode
# ---------------------------------------------------------------------------


class _ConsoleCtrl:
    def __init__(self, callback):
        self.callback = callback
        self._ref = None

    def install(self) -> None:
        try:
            HANDLER = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)
            self._ref = HANDLER(self._handler)
            ctypes.WinDLL("kernel32", use_last_error=True).SetConsoleCtrlHandler(self._ref, True)
        except Exception:
            pass

    def _handler(self, ctrl_type: int) -> int:
        try:
            self.callback(ctrl_type)
        except Exception:
            pass
        return 1


def _write_runtime(config: Config, control_port: int, control_token: str, tls_fp: str, started_at: float) -> dict:
    payload = {
        "pid": os.getpid(),
        "port": control_port,
        "token": control_token,
        "api_port": config.port,
        "discovery_port": config.discovery_port,
        "api": API_VERSION,
        "version": APP_VERSION,
        "started_at": started_at,
        "started_at_iso": utc_now_iso(),
        "tls_fp": tls_fp,
    }
    tmp = config.runtime_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, config.runtime_path)
    return payload


def _service_exe() -> Path:
    if is_frozen_exe():
        return Path(sys.executable).resolve()
    cand = install_dir() / "build_out" / "dist" / SERVICE_EXE
    return cand if cand.exists() else Path(sys.executable).resolve()


def _remove_own_runtime(config: Config) -> None:
    try:
        data = _read_runtime(config)
        if data and int(data.get("pid", -1)) == os.getpid():
            config.runtime_path.unlink(missing_ok=True)
    except Exception:
        pass


def run_server() -> int:
    if migration.migrate_before_server():
        return 0
    config = Config()
    if os.environ.pop("BYEBYEDIMA_INSTALL_NO_AUTOSTART", "") == "1":
        config.set(False, "autostart")
        try:
            persistence.remove_autostart()
        except Exception:
            pass
    console = (sys.stderr is not None) and bool(os.environ.get("BYEBYEDIMA_CONSOLE_LOG"))
    log = setup_logging(config.log_dir, level=os.environ.get("BYEBYEDIMA_LOG_LEVEL", "INFO"), console=console)
    mutex = None
    try:
        import hashlib

        # One instance per data directory (separate data dirs are used by tests/portable setups).
        scope = hashlib.sha1(str(config.data_dir).lower().encode("utf-8")).hexdigest()[:16]
        mutex = native.acquire_single_instance_mutex(f"Local\\WinSysHost_{scope}")
    except Exception as exc:
        log.error("Could not create single-instance mutex: %s", exc)
        return 1
    if mutex is None:
        log.info("Another WinSysHost instance is already running; exiting")
        return 0

    app: Optional[Application] = None
    api: Optional[ApiServer] = None
    control: Optional[ControlServer] = None
    shutdown_watcher: Optional[native.ShutdownWatcher] = None
    supervisor: Optional[guardian.GuardSupervisor] = None
    started_at = time.time()
    try:
        log.info("=== %s %s starting (pid=%d, test_mode=%s) ===", APP_NAME, APP_VERSION, os.getpid(), config.test_mode)
        app = Application(config)
        api = ApiServer(app, config.bind_host, config.port)
        api.start()
        control_token = secrets.token_urlsafe(32)
        control = ControlServer(app, control_token)
        control.start()
        runtime_payload = _write_runtime(config, control.port, control_token, app.tls_fp, started_at)
        legacy_mirror = os.environ.get(migration.LEGACY_DATA_DIR_ENV, "").strip()
        migration_mode = os.environ.get(migration.MIGRATION_MODE_ENV, "").strip()
        if legacy_mirror and migration_mode == "update":
            migration.write_runtime_mirror(Path(legacy_mirror), runtime_payload)
        migration.start_post_migration_cleanup(config)
        app.start()
        supervisor = guardian.GuardSupervisor(config, _service_exe(), install_dir(), config.test_mode)
        supervisor.start()

        def on_query_end() -> None:
            try:
                assert app is not None
                app.on_session_ending()
            except Exception:
                log.exception("Failed to release restrictions on session end")

        def on_end() -> None:
            if app is not None:
                app.request_stop("session-end")

        shutdown_watcher = native.ShutdownWatcher(on_query_end, on_end)
        shutdown_watcher.start()

        def on_ctrl(_ctrl_type: int) -> None:
            if app is not None:
                app.request_stop("console")

        console_ctrl = _ConsoleCtrl(on_ctrl)
        console_ctrl.install()

        while not app.stop_event.wait(0.5):
            pass
        log.info("Stop requested (reason=%s)", app._stop_reason)
        return 0
    except OSError as exc:
        log.exception("Startup failed (port in use or socket error): %s", exc)
        return 1
    except Exception:
        log.exception("Fatal error in server")
        return 1
    finally:
        try:
            if supervisor is not None:
                reason = getattr(app, "_stop_reason", "") if app is not None else ""
                supervisor.prepare_service_stop(reason or "shutdown")
        except Exception:
            log.exception("Guard supervisor stop error")
        # Important: release the lock UI *before* stopping the control/API servers.
        # The lock UI polls the control channel and exits when the lock is released;
        # if the server vanished first, it would treat that as a crash and try to
        # restart WinSysHost.exe.
        try:
            if app is not None:
                app.shutdown()
        except Exception:
            log.exception("Shutdown error")
        try:
            if api is not None:
                api.stop()
        except Exception:
            pass
        try:
            if control is not None:
                control.stop()
        except Exception:
            pass
        try:
            _remove_own_runtime(config)
        except Exception:
            pass
        try:
            if shutdown_watcher is not None:
                shutdown_watcher.stop()
        except Exception:
            pass
        try:
            if mutex:
                native.kernel32.CloseHandle(mutex)
        except Exception:
            pass
