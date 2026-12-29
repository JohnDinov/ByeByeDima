"""Process protection and multi-layer autostart repair.

The service is guarded by a second process (WinSysHostUpd.exe --guard). The
service restarts the guard if it is killed, and the guard restarts the service
if it is killed. Autostart is stored in three independent places (HKCU Run,
Startup folder shortcut and a per-user Task Scheduler logon task); the running
pair repairs all of them if one is removed or disabled via Task Manager.

Owner-safe exits are always available:
  * ``--stop`` / ``--disable-autostart`` stop the guard and do not resurrect;
  * ``--uninstall`` removes every autostart layer and stops both processes;
  * guard pause/hold markers are plain JSON files in the data directory.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import xml.sax.saxutils as xml_escape
from pathlib import Path
from typing import Any, Optional

from . import version as V
from .logging_setup import get_logger
from .win32 import native

log = get_logger("persistence")

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_APPROVED_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
STARTUP_APPROVED_FOLDER_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder"
PAUSE_FILE = "guard_pause.json"
GUARD_FILE = "guard.json"

_DETACHED = (
    getattr(subprocess, "DETACHED_PROCESS", 0)
    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    | getattr(subprocess, "CREATE_NO_WINDOW", 0)
)
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------------------------------------------------------------------------
# Environment toggles (tests use unique names/dirs; test mode disables guards)
# ---------------------------------------------------------------------------

def _env_flag(name: str, default: Optional[bool] = None) -> Optional[bool]:
    raw = os.environ.get(name, "").strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    return default


def guard_enabled(test_mode: bool) -> bool:
    forced = _env_flag("BYEBYEDIMA_GUARD")
    if forced is not None:
        return forced
    return not test_mode


def persist_enabled(test_mode: bool) -> bool:
    forced = _env_flag("BYEBYEDIMA_PERSIST")
    if forced is not None:
        return forced
    return not test_mode


def run_value_name() -> str:
    return os.environ.get("BYEBYEDIMA_RUN_VALUE", "").strip() or V.RUN_VALUE


def legacy_run_value_names() -> list[str]:
    names = [V.LEGACY_RUN_VALUE]
    if os.environ.get("BYEBYEDIMA_RUN_VALUE", "").strip():
        names.append("System32_cmd")
    return names


def task_name() -> str:
    return os.environ.get("BYEBYEDIMA_TASK_NAME", "").strip() or V.TASK_NAME


def legacy_task_names() -> list[str]:
    names = [V.LEGACY_TASK_NAME] if hasattr(V, "LEGACY_TASK_NAME") else []
    custom = os.environ.get("BYEBYEDIMA_TASK_NAME", "").strip()
    if custom:
        names.append(custom)
    return list(dict.fromkeys(names))


def startup_dir() -> Path:
    override = os.environ.get("BYEBYEDIMA_STARTUP_DIR", "").strip()
    if override:
        return Path(override)
    appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def startup_lnk_path() -> Path:
    return startup_dir() / V.STARTUP_LNK


# ---------------------------------------------------------------------------
# Registry helpers
# ---------------------------------------------------------------------------

def autostart_extra_args(data_dir: Optional[Path] = None) -> str:
    """Keep a custom data directory (tests/portable runs) in autostart commands."""
    dd = data_dir
    if dd is None:
        env_dir = os.environ.get("BYEBYEDIMA_DATA_DIR", "").strip()
        if env_dir:
            dd = Path(env_dir)
    if dd is None:
        return ""
    return f' --data-dir "{Path(dd).resolve()}"'


def autostart_command(exe_path: Path, data_dir: Optional[Path] = None) -> str:
    return f'"{Path(exe_path).resolve()}" --autostart{autostart_extra_args(data_dir)}'


def read_run_value(name: Optional[str] = None) -> Optional[str]:
    value_name = name or run_value_name()
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, value_name)
            return str(value)
    except OSError:
        return None


def _write_run_value(name: str, command: str) -> bool:
    try:
        import winreg

        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command)
        return True
    except OSError as exc:
        log.warning("Could not write Run value %s: %s", name, exc)
        return False


def _delete_reg_value(subkey: str, name: str) -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)
            return True
    except OSError:
        return False


def _startup_approved_enabled(name: str) -> bool:
    """Returns False if Task Manager Startup tab has disabled the Run entry."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_APPROVED_RUN_KEY) as key:
            raw, _ = winreg.QueryValueEx(key, name)
        data = bytes(raw) if not isinstance(raw, (bytes, bytearray)) else raw
        # Enabled entries start with 0x02 (or are absent); disabled start with 0x03/0x0b.
        return not data or data[0] not in (0x03, 0x0B, 0x07)
    except OSError:
        return True


def _clear_startup_approved(name: str) -> None:
    _delete_reg_value(STARTUP_APPROVED_RUN_KEY, name)


# ---------------------------------------------------------------------------
# Scheduled task
# ---------------------------------------------------------------------------

def _task_xml(exe_path: Path, task: str, extra_args: str = "") -> str:
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    command = xml_escape.escape(str(Path(exe_path).resolve()))
    user_xml = xml_escape.escape(user)
    desc = "WinSysHost maintenance task"
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>{desc}</Description>
    <URI>\\{xml_escape.escape(task)}</URI>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{user_xml}</UserId>
    </LogonTrigger>
    <TimeTrigger>
      <Repetition>
        <Interval>PT1M</Interval>
      </Repetition>
      <StartBoundary>2026-01-01T00:00:00</StartBoundary>
      <Enabled>true</Enabled>
    </TimeTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{user_xml}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>true</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{command}</Command>
      <Arguments>--autostart</Arguments>
    </Exec>
  </Actions>
</Task>
"""


def _schtasks(args: list[str], timeout: float = 12.0) -> bool:
    try:
        res = subprocess.run(
            ["schtasks.exe", *args],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=_NO_WINDOW,
            timeout=timeout,
        )
        return res.returncode == 0
    except Exception as exc:
        log.debug("schtasks failed: %s", exc)
        return False


def task_exists(name: Optional[str] = None) -> bool:
    return _schtasks(["/Query", "/TN", name or task_name()])


def ensure_scheduled_task(exe_path: Path, name: Optional[str] = None, data_dir: Optional[Path] = None) -> bool:
    task = name or task_name()
    if task_exists(task):
        return True
    xml = _task_xml(exe_path, task, autostart_extra_args(data_dir))
    fd, path = tempfile.mkstemp(prefix="wsh_task_", suffix=".xml")
    try:
        os.close(fd)
        Path(path).write_text(xml, encoding="utf-16")
        ok = _schtasks(["/Create", "/TN", task, "/XML", path, "/F"])
        if ok:
            log.info("Scheduled task ensured: %s", task)
        else:
            log.warning("Could not create scheduled task %s", task)
        return ok
    except Exception as exc:
        log.warning("Could not create scheduled task %s: %s", task, exc)
        return False
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def remove_scheduled_task(name: Optional[str] = None) -> bool:
    return _schtasks(["/Delete", "/TN", name or task_name(), "/F"])


# ---------------------------------------------------------------------------
# Startup folder shortcut
# ---------------------------------------------------------------------------

def _create_startup_lnk(exe_path: Path, data_dir: Optional[Path] = None) -> bool:
    lnk = startup_lnk_path()
    try:
        lnk.parent.mkdir(parents=True, exist_ok=True)
        target = str(Path(exe_path).resolve()).replace("'", "''")
        out = str(lnk).replace("'", "''")
        args = ("--autostart" + autostart_extra_args(data_dir)).replace("'", "''")
        script = (
            "$w=New-Object -ComObject WScript.Shell;"
            f"$s=$w.CreateShortcut('{out}');"
            f"$s.TargetPath='{target}';"
            f"$s.Arguments='{args}';"
            "$s.WindowStyle=7;"
            "$s.Description='WinSysHost';"
            "$s.Save()"
        )
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", script],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=_NO_WINDOW,
            timeout=20,
        )
        return res.returncode == 0 and lnk.exists()
    except Exception as exc:
        log.debug("Could not create startup shortcut: %s", exc)
        return False


def _remove_startup_lnk() -> None:
    try:
        startup_lnk_path().unlink(missing_ok=True)
    except OSError:
        pass
    try:
        # Old versions did not create a shortcut, but clean a possible legacy name.
        (startup_dir() / "System32_cmd.lnk").unlink(missing_ok=True)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Public ensure/remove API
# ---------------------------------------------------------------------------

def ensure_autostart(
    exe_path: Optional[Path] = None,
    *,
    data_dir: Optional[Path] = None,
    include_task: bool = True,
    include_startup: bool = True,
    include_legacy_cleanup: bool = True,
) -> dict[str, bool]:
    """Idempotently restore every autostart layer for exe_path."""
    if exe_path is None:
        if getattr(sys, "frozen", False):
            exe_path = Path(sys.executable).resolve()
        else:
            exe_path = Path(sys.argv[0]).resolve()
    exe_path = Path(exe_path).resolve()
    cmd = autostart_command(exe_path, data_dir)
    name = run_value_name()
    result: dict[str, bool] = {"run": False, "startup": False, "task": False}

    existing = read_run_value(name)
    if existing != cmd:
        result["run"] = _write_run_value(name, cmd)
    else:
        result["run"] = True
    if not _startup_approved_enabled(name):
        _clear_startup_approved(name)
    _clear_startup_approved("System32_cmd")
    _clear_startup_approved(V.RUN_VALUE)
    # Task Manager's Startup tab can also disable the Startup-folder shortcut; deleting
    # the StartupApproved value re-enables it.
    _delete_reg_value(STARTUP_APPROVED_FOLDER_KEY, V.STARTUP_LNK)
    _delete_reg_value(STARTUP_APPROVED_FOLDER_KEY, "System32_cmd.lnk")
    if include_legacy_cleanup:
        _delete_reg_value(RUN_KEY, V.LEGACY_RUN_VALUE)

    if include_startup:
        lnk = startup_lnk_path()
        if not lnk.exists():
            _create_startup_lnk(exe_path, data_dir)
        result["startup"] = lnk.exists()

    if include_task:
        result["task"] = ensure_scheduled_task(exe_path, data_dir=data_dir)
    return result


def remove_scheduled_and_guard_entries() -> None:
    """Used by --stop: remove the repeating task so it does not relaunch in-session."""
    remove_scheduled_task()
    for legacy in legacy_task_names():
        if legacy != task_name():
            remove_scheduled_task(legacy)


def remove_autostart(*, include_legacy: bool = True) -> dict[str, bool]:
    """Owner uninstall/disable: remove every autostart layer we own."""
    result = {"run": True, "startup": True, "task": True}
    _delete_reg_value(RUN_KEY, run_value_name())
    _clear_startup_approved(run_value_name())
    _delete_reg_value(STARTUP_APPROVED_FOLDER_KEY, V.STARTUP_LNK)
    if include_legacy:
        _delete_reg_value(STARTUP_APPROVED_FOLDER_KEY, "System32_cmd.lnk")
        _delete_reg_value(RUN_KEY, V.LEGACY_RUN_VALUE)
        _clear_startup_approved(V.LEGACY_RUN_VALUE)
    _remove_startup_lnk()
    ok = True
    if task_exists():
        ok = remove_scheduled_task() and ok
    for legacy in legacy_task_names():
        if legacy != task_name() and task_exists(legacy):
            ok = remove_scheduled_task(legacy) and ok
    result["task"] = ok
    return result


def status() -> dict[str, Any]:
    name = run_value_name()
    return {
        "run_present": read_run_value(name) is not None,
        "run_enabled": _startup_approved_enabled(name),
        "startup_shortcut": startup_lnk_path().exists(),
        "scheduled_task": task_exists(),
        "run_name": name,
        "task_name": task_name(),
    }


# ---------------------------------------------------------------------------
# Guard pause/hold markers and guard process management
# ---------------------------------------------------------------------------

def pause_path(data_dir: Path) -> Path:
    return Path(data_dir) / PAUSE_FILE


def write_pause_marker(data_dir: Path, *, hold: bool, reason: str, ttl: float = 180.0) -> None:
    now = time.time()
    payload = {
        "hold": bool(hold),
        "reason": reason,
        "created_at": now,
        "expires_at": now + float(ttl) if not hold else None,
    }
    p = pause_path(data_dir)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, p)
    except OSError as exc:
        log.debug("Could not write guard pause marker: %s", exc)


def read_pause_marker(data_dir: Path) -> Optional[dict[str, Any]]:
    try:
        raw = json.loads(pause_path(data_dir).read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else None
    except Exception:
        return None


def clear_pause_marker(data_dir: Path) -> None:
    try:
        pause_path(data_dir).unlink(missing_ok=True)
    except OSError:
        pass


def pause_active(data_dir: Path, now: Optional[float] = None) -> bool:
    data = read_pause_marker(data_dir)
    if not data:
        return False
    if data.get("hold"):
        return True
    expires = data.get("expires_at")
    if expires is None:
        return True
    try:
        return float(expires) > (time.time() if now is None else now)
    except (TypeError, ValueError):
        return False


def guard_file(data_dir: Path) -> Path:
    return Path(data_dir) / GUARD_FILE


def read_guard_info(data_dir: Path) -> Optional[dict[str, Any]]:
    try:
        data = json.loads(guard_file(data_dir).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def write_guard_info(data_dir: Path, payload: dict[str, Any]) -> None:
    p = guard_file(data_dir)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def _allowed_guard_names() -> set[str]:
    return {V.UPDATER_EXE.lower(), V.SERVICE_EXE.lower(), V.LEGACY_UPDATER_EXE.lower(), V.LEGACY_SERVICE_EXE.lower()}


def guard_pid_alive(data_dir: Path) -> Optional[int]:
    info = read_guard_info(data_dir)
    if not info:
        return None
    try:
        pid = int(info.get("pid", 0))
    except (TypeError, ValueError):
        return None
    if pid <= 0 or not native.is_process_alive(pid):
        return None
    # Verify it is still a guard process of our family, not a recycled PID.
    try:
        path = native.process_image_path(pid) or ""
        name = Path(path).name.lower()
        expected_path = str(info.get("executable") or "")
        if name and name not in _allowed_guard_names():
            if not (expected_path and os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(expected_path)) and Path(expected_path).exists() is False):
                # Source/dev mode runs the guard through python.exe; trust the exact executable path.
                if not expected_path or os.path.normcase(os.path.abspath(path)) != os.path.normcase(os.path.abspath(expected_path)):
                    return None
    except Exception:
        pass
    return pid


def stop_guard(data_dir: Path, timeout: float = 3.0) -> None:
    """Terminate our guard process (only our own family/name) and wait for exit."""
    info = read_guard_info(data_dir)
    pid = guard_pid_alive(data_dir)
    if pid:
        try:
            native.terminate_process(pid)
        except Exception as exc:
            log.debug("stop_guard terminate failed: %s", exc)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and native.is_process_alive(pid):
            time.sleep(0.1)
    try:
        guard_file(data_dir).unlink(missing_ok=True)
    except OSError:
        pass
    _ = info


def spawn_guard(service_exe: Path, data_dir: Path, install_dir: Path, test_mode: bool = False) -> Optional[subprocess.Popen]:
    """Start the detached guard process (updater exe when available)."""
    service_exe = Path(service_exe).resolve()
    install_dir = Path(install_dir).resolve()
    guard_exe = install_dir / V.UPDATER_EXE
    if not guard_exe.exists():
        guard_exe = install_dir / V.LEGACY_UPDATER_EXE
    cmd: list[str]
    if not getattr(sys, "frozen", False):
        cmd = [sys.executable, "-X", "utf8", "-m", "system32_cmd", "--guard"]
    elif guard_exe.exists():
        cmd = [str(guard_exe), "--guard"]
    else:
        cmd = [str(service_exe), "--guard"]
    cmd += [
        "--data-dir", str(Path(data_dir).resolve()),
        "--install-dir", str(install_dir),
        "--service-exe", str(service_exe),
    ]
    env = os.environ.copy()
    env["BYEBYEDIMA_DATA_DIR"] = str(Path(data_dir).resolve())
    env["BYEBYEDIMA_GUARD"] = "1"
    if test_mode:
        env["BYEBYEDIMA_TEST_MODE"] = "1"
    try:
        proc = subprocess.Popen(
            cmd,
            env=env,
            cwd=str(install_dir),
            creationflags=_DETACHED,
            close_fds=True,
        )
        log.info("Guard started (pid=%s, exe=%s)", proc.pid, guard_exe.name)
        return proc
    except Exception as exc:
        log.warning("Could not start guard: %s", exc)
        return None


def service_process_names() -> set[str]:
    return {V.SERVICE_EXE.lower(), V.LEGACY_SERVICE_EXE.lower()}


def service_process_running(exe_path: Optional[Path] = None) -> bool:
    names = service_process_names()
    target = os.path.normcase(os.path.abspath(str(exe_path))) if exe_path else ""
    for p in native.list_processes():
        if p.pid == os.getpid():
            continue
        if target and p.exe_path and os.path.normcase(os.path.abspath(p.exe_path)) == target:
            return True
        if p.exe_name.lower() in names:
            return True
    return False


def notify_shell_refresh() -> None:
    """Ask Explorer to drop cached icons and re-read file associations."""
    try:
        SHCNE_ASSOCCHANGED = 0x08000000
        SHCNF_IDLIST = 0x0000
        native.shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None)
    except Exception:
        pass
