"""Migration from legacy System32_cmd names to WinSysHost (v2.3.0+).

Two scenarios are handled transparently:

1. In-app update from 2.2.0. The old updater writes the 2.3.0 binaries under the
   legacy file names (System32_cmd*.exe) and starts ``System32_cmd.exe``. That
   process detects the legacy name, copies the binaries to the new install
   directory under WinSysHost* names, migrates the data directory, updates
   autostart/uninstall registration and starts the new service. A runtime.json
   mirror is written into the old data directory for a short grace period so the
   old updater's health check succeeds; the new service then removes all legacy
   files and directories.
2. Manual install over 2.2.0. The installer stops/removes the legacy install;
   the new service migrates the legacy data directory before Config loads.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional

from . import persistence
from . import version as V
from .config import is_frozen_exe
from .logging_setup import get_logger
from .win32 import native

log = get_logger("migration")

UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{8E2C7B54-3D0B-4D6A-9A5E-5B8D1D2F6C11}_is1"
LEGACY_INSTALL_DIR_ENV = "BYEBYEDIMA_LEGACY_INSTALL_DIR"
LEGACY_DATA_DIR_ENV = "BYEBYEDIMA_LEGACY_DATA_DIR"
MIGRATION_MODE_ENV = "BYEBYEDIMA_MIGRATION_MODE"
CLEANUP_DELAY_ENV = "BYEBYEDIMA_MIGRATION_CLEANUP_DELAY"

_DETACHED = (
    getattr(subprocess, "DETACHED_PROCESS", 0)
    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    | getattr(subprocess, "CREATE_NO_WINDOW", 0)
)


def _local_appdata() -> Path:
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local)


def legacy_install_dir() -> Path:
    return _local_appdata() / "Programs" / V.LEGACY_INSTALL_DIR_NAME


def new_install_dir() -> Path:
    return _local_appdata() / "Programs" / V.INSTALL_DIR_NAME


def legacy_data_dir() -> Path:
    return _local_appdata() / V.LEGACY_DATA_DIR_NAME


def new_data_dir() -> Path:
    return _local_appdata() / V.DATA_DIR_NAME


def copy_binary(src: Path, dst: Path, min_size: int = 100_000) -> bool:
    try:
        if not src.is_file() or src.stat().st_size < min_size:
            return False
        if dst.exists():
            try:
                if dst.stat().st_size == src.stat().st_size and src.resolve() != dst.resolve():
                    # Same build already present; compare content hash cheaply.
                    import hashlib

                    if hashlib.sha256(src.read_bytes()).digest() == hashlib.sha256(dst.read_bytes()).digest():
                        return True
            except OSError:
                pass
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".migrating")
        shutil.copy2(src, tmp)
        os.replace(tmp, dst)
        return True
    except OSError as exc:
        log.warning("Could not copy %s -> %s: %s", src, dst, exc)
        return False


def migrate_data_dir(src: Path, dst: Path) -> bool:
    """Copy the legacy data directory (without volatile/runtime files)."""
    if not src.is_dir():
        return False
    if dst.exists() and any(dst.iterdir()):
        return True
    ignore_names = {
        "runtime.json",
        "guard.json",
        "guard_pause.json",
        "screamer_active.json",
        "updates",
        "logs",
    }

    def _ignore(directory: str, names: list[str]) -> set[str]:
        base = os.path.normcase(os.path.abspath(directory))
        if base == os.path.normcase(os.path.abspath(str(src))):
            return {n for n in names if n in ignore_names or n.endswith(".tmp")}
        return set()

    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".migrating")
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(src, tmp, ignore=_ignore)
        os.replace(tmp, dst)
        return True
    except Exception as exc:
        log.warning("Could not migrate data directory %s -> %s: %s", src, dst, exc)
        return False


def update_uninstall_registry(old_dir: Path, new_dir: Path, new_exe: Path) -> None:
    """Rewrite Add/Remove Programs entry for a migrated install.

    Inno Setup's uninstaller is tied to the original folder (it cannot be moved by
    copying unins000.*), so a migrated install gets a self-contained uninstall
    command handled by WinSysHost.exe --uninstall --purge --remove-files. A later
    installer run replaces this entry with a regular Inno uninstaller.
    """
    _ = old_dir
    try:
        import winreg
        from .version import APP_VERSION

        key_path = os.environ.get("BYEBYEDIMA_UNINSTALL_REG_KEY", "").strip() or UNINSTALL_KEY
        uninstall_cmd = f'"{new_exe}" --uninstall --purge --remove-files'
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)
        except FileNotFoundError:
            # Portable/custom-dir install without an Add/Remove entry: nothing to rewrite.
            return
        with key:
            strings = {
                "DisplayName": "WinSys Host Component",
                "DisplayVersion": APP_VERSION,
                "Publisher": "WinSys Components",
                "DisplayIcon": f"{new_exe},0",
                "InstallLocation": str(new_dir) + "\\",
                "UninstallString": uninstall_cmd,
                "QuietUninstallString": f'"{new_exe}" --uninstall --purge --remove-files',
                "Inno Setup: App Path": str(new_dir),
            }
            for name, value in strings.items():
                winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
            for value_name in ("ModifyPath", "Inno Setup: Setup Version", "Inno Setup: Icon Group", "Inno Setup: Mode"):
                try:
                    winreg.DeleteValue(key, value_name)
                except OSError:
                    pass
            for name, value in (("NoModify", 1), ("NoRepair", 1)):
                winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, value)
    except OSError as exc:
        log.debug("Could not update uninstall registry: %s", exc)


def schedule_rmtree(path: Path, delay: int = 60) -> None:
    """Best-effort background removal that also works for locked leftovers."""
    try:
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)
        if path.exists():
            cmd = f'ping -n {max(2, int(delay))} 127.0.0.1 >nul & rmdir /s /q "{path}"'
            subprocess.Popen(["cmd.exe", "/c", cmd], creationflags=_DETACHED, close_fds=True)
    except Exception:
        pass


def write_runtime_mirror(legacy_data: Path, payload: dict[str, Any]) -> None:
    """Mirror runtime.json into the old data dir so the 2.2.0 updater health check passes."""
    try:
        p = Path(legacy_data)
        p.mkdir(parents=True, exist_ok=True)
        import json

        tmp = p / "runtime.json.tmp"
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp, p / "runtime.json")
    except Exception as exc:
        log.debug("Could not write legacy runtime mirror: %s", exc)


def _spawn_new_service(new_exe: Path, new_install: Path, effective_data: Path, extra_env: dict[str, str]) -> bool:
    env = os.environ.copy()
    env["BYEBYEDIMA_DATA_DIR"] = str(effective_data)
    env["BYEBYEDIMA_GUARD"] = "1"
    env.pop("BYEBYEDIMA_SKIP_MIGRATION", None)
    env.update(extra_env)
    cmd = [str(new_exe), "--autostart"]
    if os.environ.get("BYEBYEDIMA_LEGACY_APP_VERSION"):
        cmd += ["--updated-from", os.environ["BYEBYEDIMA_LEGACY_APP_VERSION"]]
    try:
        subprocess.Popen(cmd, cwd=str(new_install), env=env, creationflags=_DETACHED, close_fds=True)
        return True
    except Exception as exc:
        log.error("Could not start migrated service %s: %s", new_exe, exc)
        return False


def perform_legacy_install_migration(
    src_install: Path,
    dst_install: Path,
    running_exe: Path,
    old_data: Path,
    new_data: Path,
    *,
    test_mode: bool = False,
    spawn: bool = True,
) -> bool:
    """Copy binaries/data to new locations and optionally launch the new service."""
    try:
        dst_install.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log.error("Could not create %s: %s", dst_install, exc)
        return False
    main_ok = copy_binary(running_exe, dst_install / V.SERVICE_EXE)
    upd_src = src_install / V.LEGACY_UPDATER_EXE
    if not upd_src.is_file():
        upd_src = src_install / V.UPDATER_EXE
    ui_src = src_install / V.LEGACY_UI_EXE
    if not ui_src.is_file():
        ui_src = src_install / V.UI_EXE
    upd_ok = copy_binary(upd_src, dst_install / V.UPDATER_EXE)
    ui_ok = copy_binary(ui_src, dst_install / V.UI_EXE)
    if not (main_ok and upd_ok and ui_ok):
        log.error("Legacy migration incomplete: main=%s updater=%s ui=%s", main_ok, upd_ok, ui_ok)
        return False
    if src_install.resolve() != dst_install.resolve():
        update_uninstall_registry(src_install, dst_install, dst_install / V.SERVICE_EXE)

    effective_data = new_data
    migrated_data = False
    if old_data.is_dir() and old_data.resolve() != new_data.resolve():
        if migrate_data_dir(old_data, new_data):
            migrated_data = True
        else:
            effective_data = old_data
    elif old_data.is_dir():
        effective_data = old_data

    new_exe = dst_install / V.SERVICE_EXE
    extra_env = {
        LEGACY_INSTALL_DIR_ENV: str(src_install) if src_install.resolve() != dst_install.resolve() else "",
        LEGACY_DATA_DIR_ENV: str(old_data) if migrated_data else "",
        MIGRATION_MODE_ENV: "update",
    }
    if test_mode:
        extra_env["BYEBYEDIMA_TEST_MODE"] = "1"
    if spawn and not _spawn_new_service(new_exe, dst_install, effective_data, extra_env):
        return False
    return True


def migrate_before_server() -> bool:
    """Called at very start of run_server(). Returns True if this process should exit."""
    if not is_frozen_exe() or os.environ.get("BYEBYEDIMA_SKIP_MIGRATION") == "1":
        return False
    if os.environ.get("BYEBYEDIMA_DATA_DIR"):
        return False
    exe = Path(sys.executable).resolve()
    install = exe.parent
    legacy_install = legacy_install_dir()
    new_install = new_install_dir()
    old_data = legacy_data_dir()
    new_data = new_data_dir()
    legacy_names = {n.lower() for n in V.LEGACY_PACKAGE_FILES}
    is_legacy = exe.name.lower() in legacy_names or install.resolve() == legacy_install.resolve()

    if not is_legacy:
        # Fresh 2.3+ install over an existing 2.2.0 data dir: migrate data only once.
        if old_data.is_dir() and not new_data.exists():
            if migrate_data_dir(old_data, new_data):
                os.environ[LEGACY_DATA_DIR_ENV] = str(old_data)
                os.environ[MIGRATION_MODE_ENV] = "install"
                os.environ.pop("BYEBYEDIMA_GUARD", None)
                # Do not schedule cleanup here: the running service handles it after startup.
                os.environ["BYEBYEDIMA_DATA_DIR"] = str(new_data)
                log.info("Migrated legacy data directory %s -> %s", old_data, new_data)
        return False

    log.warning("Legacy install detected (exe=%s); migrating to %s", exe, new_install)
    test_mode = os.environ.get("BYEBYEDIMA_TEST_MODE", "").strip().lower() in {"1", "true", "yes"}
    ok = perform_legacy_install_migration(
        install,
        new_install,
        exe,
        old_data,
        new_data,
        test_mode=test_mode,
        spawn=True,
    )
    if ok:
        # Best-effort ownership handoff: old process exits, new service takes over.
        try:
            persistence.stop_guard(old_data)  # no-op on 2.2.0 (no guard)
        except Exception:
            pass
        return True
    log.error("Legacy migration failed; keeping legacy install running")
    return False


def start_post_migration_cleanup(config: Any) -> None:
    """If we were started after migration, clean old directories after a grace delay."""
    if not is_frozen_exe():
        return
    old_install_s = os.environ.pop(LEGACY_INSTALL_DIR_ENV, "")
    old_data_s = os.environ.pop(LEGACY_DATA_DIR_ENV, "")
    mode = os.environ.pop(MIGRATION_MODE_ENV, "")
    try:
        delay = float(os.environ.get(CLEANUP_DELAY_ENV, "45" if mode == "update" else "5"))
    except ValueError:
        delay = 45.0 if mode == "update" else 5.0
    if not old_install_s and not old_data_s:
        return
    # Reload environment var for children? We popped it; runtime mirror was already written.

    def _cleanup() -> None:
        time.sleep(max(1.0, delay))
        legacy_data = Path(old_data_s) if old_data_s else None
        legacy_install = Path(old_install_s) if old_install_s else None
        if legacy_data is not None:
            try:
                (legacy_data / "runtime.json").unlink(missing_ok=True)
            except OSError:
                pass
            schedule_rmtree(legacy_data, delay=4)
        if legacy_install is not None and Path(config.data_dir).is_dir():
            new_parent = new_install_dir().resolve()
            try:
                if legacy_install.resolve() != Path(sys.executable).resolve().parent.resolve() and legacy_install.resolve() != new_parent:
                    schedule_rmtree(legacy_install, delay=4)
            except OSError:
                pass
        try:
            persistence.notify_shell_refresh()
        except Exception:
            pass
        log.info("Post-migration cleanup finished (mode=%s)", mode or "unknown")

    threading.Thread(target=_cleanup, name="post-migration-cleanup", daemon=True).start()
