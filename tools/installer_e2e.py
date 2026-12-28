#!/usr/bin/env python3
"""Silent install / verify / uninstall check of the ByeByeDima Windows installer.

Usage:  PYTHONPATH=ByeByeDima_PC/tests;ByeByeDima_PC/src;tools python tools/installer_e2e.py
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
import winreg
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ByeByeDima_PC" / "tests"))
sys.path.insert(0, str(ROOT / "ByeByeDima_PC" / "src"))

import helpers  # noqa: E402
from system32_cmd.version import APP_VERSION  # noqa: E402

SETUP = ROOT / "dist" / f"ByeByeDima_PC_Setup_{APP_VERSION}.exe"
REQUIRED = {"System32_cmd.exe", "System32_cmd_updater.exe", "System32_cmd_lock.exe"}


def autostart_value() -> str | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
            val, _ = winreg.QueryValueEx(k, "System32_cmd")
            return str(val)
    except FileNotFoundError:
        return None


def main() -> int:
    assert SETUP.exists(), f"missing installer: {SETUP}"
    before_run = autostart_value()
    tmp = Path(tempfile.mkdtemp(prefix="bbd_installer_e2e_"))
    install = tmp / "install"
    data = tmp / "data"
    data.mkdir(parents=True, exist_ok=True)
    summary: dict = {"installer": str(SETUP), "before_autostart": before_run}
    try:
        subprocess.run(
            [str(SETUP), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/TASKS=\"\"", f"/DIR={install}", "/NOICONS"],
            check=True, timeout=180,
        )
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and not (install / "unins000.exe").exists():
            time.sleep(0.3)
        exes = sorted(p.name for p in install.glob("*.exe"))
        summary["installed_exes"] = exes
        assert REQUIRED.issubset(set(exes)), exes
        assert (install / "unins000.exe").exists()
        summary["autostart_after_install_no_task"] = autostart_value()
        if before_run is None:
            assert summary["autostart_after_install_no_task"] is None

        srv = helpers.PcServer(
            exe=install / "System32_cmd.exe", data_dir=data, test_mode=True,
            extra_env={"BYEBYEDIMA_NO_OVERLAY": "1", "BYEBYEDIMA_LOCK_EXE": str(install / "System32_cmd_lock.exe")},
        )
        try:
            pair = helpers.auto_pair(srv, "installer-e2e-01", "Installer Check")
            token = pair["token"]
            st, ping, _ = srv.ping()
            assert st == 200 and ping["result"]["version"] == APP_VERSION and ping["result"]["api"] == 2
            assert ping["result"]["auto_pair"] is True
            st, info, _ = srv.request("GET", "/api/v1/info", token=token)
            assert st == 200 and info["result"]["pc_version"] == APP_VERSION and info["result"]["api_version"] == 2
            st, sched, _ = srv.request("POST", "/api/v1/lock/schedule", {"start_delay_sec": 600, "duration_sec": 60, "pin": "1234"}, token=token)
            assert st == 200 and sched["result"]["state"] == "scheduled", sched
            st, cancel, _ = srv.request("POST", "/api/v1/lock/cancel", {}, token=token)
            assert st == 200 and cancel["result"]["state"] == "cancelled", cancel
            summary["ping"] = {k: ping["result"][k] for k in ("app", "version", "api", "auto_pair")}
            summary["service_ok"] = True
        finally:
            srv.stop()
        assert not srv.is_alive()

        unins = install / "unins000.exe"
        subprocess.run([str(unins), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], check=True, timeout=180)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and install.exists():
            time.sleep(0.3)
        summary["install_dir_removed"] = not install.exists()
        summary["autostart_after_uninstall"] = autostart_value()
        assert summary["install_dir_removed"], f"install dir still exists: {list(install.glob('*')) if install.exists() else []}"
        if before_run is None:
            assert summary["autostart_after_uninstall"] is None
        summary["ok"] = True
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
