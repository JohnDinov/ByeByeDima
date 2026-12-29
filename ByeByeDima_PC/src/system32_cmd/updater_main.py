"""System32_cmd_updater.exe — separate updater process for the PC app.

Invoked by WinSysHost after a GitHub update was downloaded, verified
(SHA-256 + ECDSA signature) and staged. It waits for the old process to exit,
replaces the executables with rollback on failure, starts the new version and
performs a health check using runtime.json. If the new version does not become
healthy, the previous executables are restored and restarted.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from . import guardian, persistence
from .config import default_data_dir
from .logging_setup import get_logger
from .updater import PC_PACKAGE_FILES, wait_for_process_exit
from .version import LEGACY_PACKAGE_FILES, SERVICE_EXE
from .win32 import native

log = get_logger("updater-proc")


def _setup_file_logging(data_dir: Path) -> None:
    log_dir = data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    handler = RotatingFileHandler(log_dir / "updater.log", maxBytes=500_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S"))
    root.addHandler(handler)


def _parse(argv: list[str]) -> dict[str, str]:
    args: dict[str, str] = {}
    i = 0
    while i < len(argv):
        key = argv[i]
        if key.startswith("--") and i + 1 < len(argv):
            args[key[2:]] = argv[i + 1]
            i += 2
        else:
            i += 1
    return args


def _copy_with_retry(src: Path, dst: Path, timeout: float = 20.0) -> None:
    """Copy src to dst, retrying os.replace while the old image is still mapped."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".new")
    shutil.copy2(src, tmp)
    deadline = time.monotonic() + timeout
    last_exc: Optional[Exception] = None
    while time.monotonic() < deadline:
        try:
            os.replace(tmp, dst)
            return
        except PermissionError as exc:
            last_exc = exc
            time.sleep(0.25)
        except OSError as exc:
            last_exc = exc
            time.sleep(0.25)
    try:
        tmp.unlink(missing_ok=True)
    except OSError:
        pass
    raise RuntimeError(f"could not replace {dst}: {last_exc}")


def _start_exe(exe: Path, install_dir: Path, updated_from: str = "") -> Optional[subprocess.Popen]:
    try:
        cmd = [str(exe), "--autostart"]
        if updated_from:
            cmd += ["--updated-from", updated_from]
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(cmd, cwd=str(install_dir), creationflags=flags, close_fds=True)
        return proc
    except Exception as exc:
        log.error("Could not start %s: %s", exe, exc)
        return None


def _wait_healthy(runtime_path: Path, version: str, since_epoch: float, timeout: float = 30.0) -> bool:
    deadline = time.monotonic() + timeout
    healthy_since: Optional[float] = None
    while time.monotonic() < deadline:
        time.sleep(0.3)
        try:
            raw = runtime_path.read_text(encoding="utf-8")
            data = json.loads(raw)
            pid = int(data.get("pid", 0))
            ok = (
                str(data.get("version")) == version
                and float(data.get("started_at", 0)) >= since_epoch - 3.0
                and pid > 0
                and native.is_process_alive(pid)
            )
            if ok:
                if healthy_since is None:
                    healthy_since = time.monotonic()
                elif time.monotonic() - healthy_since >= 1.2:
                    return True
            else:
                healthy_since = None
        except Exception:
            healthy_since = None
    return False


def _kill_new_processes(target_exe: Path, since_epoch: float) -> None:
    """Terminate only processes of target_exe created at/after since_epoch."""
    try:
        ft_since = int((since_epoch + 11644473600) * 10_000_000) - 10_000_000
        target = os.path.normcase(os.path.abspath(str(target_exe)))
        PROCESS_TERMINATE = 0x0001
        for p in native.list_processes():
            if not p.exe_path or os.path.normcase(os.path.abspath(p.exe_path)) != target:
                continue
            created = native.process_creation_time(p.pid)
            if created and created < ft_since:
                continue
            h = native.kernel32.OpenProcess(PROCESS_TERMINATE, False, p.pid)
            if h:
                try:
                    native.kernel32.TerminateProcess(h, 1)
                finally:
                    native.kernel32.CloseHandle(h)
    except Exception as exc:
        log.warning("Could not terminate unhealthy new process: %s", exc)


def _cleanup_backups(backups: dict[str, Optional[Path]]) -> None:
    for bak in backups.values():
        if bak is None:
            continue
        for _ in range(10):
            try:
                bak.unlink(missing_ok=True)
                break
            except OSError:
                time.sleep(0.2)


def _rollback(install_dir: Path, backups: dict[str, Optional[Path]], installed: list[str]) -> None:
    for name in installed:
        target = install_dir / name
        bak = backups.get(name)
        try:
            if bak is not None and bak.exists():
                _copy_with_retry(bak, target, timeout=15.0)
                log.info("Rolled back %s", name)
            elif bak is None:
                target.unlink(missing_ok=True)
                log.info("Removed newly installed %s", name)
        except Exception as exc:
            log.error("Rollback failed for %s: %s", name, exc)
        try:
            target.with_name(target.name + ".new").unlink(missing_ok=True)
        except OSError:
            pass


def _schedule_self_delete() -> None:
    try:
        self_exe = Path(sys.executable).resolve()
        if "updates" not in str(self_exe).lower():
            return
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        cmd = f'ping -n 3 127.0.0.1 >nul & del /f /q "{self_exe}"'
        subprocess.Popen(["cmd.exe", "/c", cmd], creationflags=flags, close_fds=True)
    except Exception:
        pass


def _remove_legacy_files(install_dir: Path) -> None:
    """After a successful update delete obsolete files from older layouts."""
    for name in LEGACY_PACKAGE_FILES:
        if name in PC_PACKAGE_FILES:
            continue
        for leftover in (install_dir / name, install_dir / (name + ".bak"), install_dir / (name + ".new")):
            for _ in range(8):
                try:
                    leftover.unlink(missing_ok=True)
                    break
                except OSError:
                    time.sleep(0.2)
    for pattern in ("*.bak", "*.new", "*.migrating"):
        for leftover in install_dir.glob(pattern):
            try:
                leftover.unlink(missing_ok=True)
            except OSError:
                pass


def run_updater(argv: list[str]) -> int:
    if "--guard" in argv:
        return guardian.run_guard(argv)
    args = _parse(argv)
    data_dir = Path(args.get("data-dir") or default_data_dir())
    _setup_file_logging(data_dir)
    pid = int(args.get("pid", "0") or 0)
    staging = Path(args.get("staging", ""))
    install_dir = Path(args.get("install-dir", ""))
    new_version = args.get("version", "")
    old_version = args.get("old-version", "")
    log.info("Updater started: pid=%s staging=%s install=%s %s -> %s", pid, staging, install_dir, old_version, new_version)

    if not install_dir.is_dir() or not new_version:
        log.error("Invalid updater arguments")
        return 2
    staged: dict[str, Path] = {}
    for name in PC_PACKAGE_FILES:
        p = staging / name
        if not p.is_file() or p.stat().st_size < 100_000:
            log.error("Staged file missing or too small: %s", p)
            return 2
        staged[name] = p

    if not wait_for_process_exit(pid, 30.0):
        log.error("Old process %d did not exit in time; aborting update", pid)
        return 2
    time.sleep(0.4)

    backups: dict[str, Optional[Path]] = {}
    installed: list[str] = []
    try:
        for name, src in staged.items():
            target = install_dir / name
            bak: Optional[Path] = None
            if target.exists():
                bak_path = install_dir / (name + ".bak")
                if bak_path.exists():
                    bak_path.unlink()
                shutil.copy2(target, bak_path)
                bak = bak_path
            backups[name] = bak
            _copy_with_retry(src, target)
            installed.append(name)
            log.info("Installed %s -> %s", name, target)
    except Exception as exc:
        log.exception("Installation failed: %s", exc)
        _rollback(install_dir, backups, installed)
        _cleanup_backups(backups)
        main_exe = install_dir / SERVICE_EXE
        if not main_exe.exists():
            main_exe = install_dir / "System32_cmd.exe"
        if main_exe.exists():
            _start_exe(main_exe, install_dir)
        return 3

    launch_epoch = time.time()
    main_exe = install_dir / SERVICE_EXE
    if not main_exe.exists():
        main_exe = install_dir / "System32_cmd.exe"
    proc = _start_exe(main_exe, install_dir, updated_from=old_version)
    runtime_path = data_dir / "runtime.json"
    if proc is None or not _wait_healthy(runtime_path, new_version, launch_epoch):
        log.error("New version %s failed health check; rolling back", new_version)
        _kill_new_processes(main_exe, launch_epoch)
        if proc is not None:
            try:
                proc.kill()
            except Exception:
                pass
        _rollback(install_dir, backups, installed)
        _cleanup_backups(backups)
        if main_exe.exists():
            _start_exe(main_exe, install_dir)
        return 4

    # Success: drop backups and staging, remove obsolete legacy-named binaries,
    # refresh Explorer icon cache and ensure autostart points at the new exe.
    _cleanup_backups(backups)
    _remove_legacy_files(install_dir)
    try:
        shutil.rmtree(staging, ignore_errors=True)
    except Exception:
        pass
    try:
        persistence.notify_shell_refresh()
    except Exception:
        pass
    try:
        if persistence.persist_enabled(os.environ.get("BYEBYEDIMA_TEST_MODE", "").strip() in {"1", "true", "yes"}):
            persistence.ensure_autostart(main_exe)
    except Exception:
        pass
    log.info("Update to %s completed successfully", new_version)
    _schedule_self_delete()
    return 0


if __name__ == "__main__":
    sys.exit(run_updater(sys.argv[1:]))
