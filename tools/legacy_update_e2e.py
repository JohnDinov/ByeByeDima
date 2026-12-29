#!/usr/bin/env python3
"""Simulated 2.2.0 -> 2.3.0 in-app update using the real 2.2.0 updater/binary.

Requires old 2.2.0 exes in build_out/dist/System32_cmd*.exe (from the 2.2.0
build) and the new 2.3.0 exes/ZIP. Uses a temporary LOCALAPPDATA so the real
user profile is not touched. Verifies binary/data migration, old dirs removal
and preservation of pairing.
"""

from __future__ import annotations

import json
import os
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
sys.path.insert(0, str(ROOT / "tools"))
import helpers  # noqa: E402
from mock_release_server import MockReleaseServer  # noqa: E402

DIST = ROOT / "ByeByeDima_PC" / "build_out" / "dist"
OLD_NAMES = ("System32_cmd.exe", "System32_cmd_updater.exe", "System32_cmd_lock.exe")
NEW_NAMES = ("WinSysHost.exe", "WinSysHostUpd.exe", "WinSysHostUI.exe")


def main() -> int:
    for n in OLD_NAMES + NEW_NAMES:
        assert (DIST / n).exists(), f"missing {n}"
    tmp = Path(tempfile.mkdtemp(prefix="bbd_legacy_e2e_"))
    fake_local = tmp / "LocalAppData"
    old_install = fake_local / "Programs" / "System32_cmd"
    old_data = fake_local / "System32_cmd"
    new_install = fake_local / "Programs" / "WinSysHost"
    new_data = fake_local / "WinSysHost"
    old_install.mkdir(parents=True)
    old_data.mkdir(parents=True)
    for n in OLD_NAMES:
        shutil.copy2(DIST / n, old_install / n)
    reg_sub = f"Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\WinSysHostLegacyE2E_{os.getpid()}"
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, reg_sub, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, "ByeByeDima PC (System32_cmd)")
        winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, f'"{old_install / "unins000.exe"}"')
        winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, f"{old_install / 'System32_cmd.exe'},0")
        winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, str(old_install) + "\\")

    port, disc = helpers.free_port(), helpers.free_port("udp")
    env = os.environ.copy()
    env.pop("BYEBYEDIMA_DATA_DIR", None)
    env.update({
        "LOCALAPPDATA": str(fake_local),
        "BYEBYEDIMA_PORT": str(port),
        "BYEBYEDIMA_DISCOVERY_PORT": str(disc),
        "BYEBYEDIMA_TEST_MODE": "1",
        "BYEBYEDIMA_NO_OVERLAY": "1",
        "BYEBYEDIMA_CONSOLE_LOG": "1",
        "BYEBYEDIMA_LOCK_EXE": str(old_install / "System32_cmd_lock.exe"),
        "BYEBYEDIMA_UNINSTALL_REG_KEY": reg_sub,
        "BYEBYEDIMA_MIGRATION_CLEANUP_DELAY": "7",
        "BYEBYEDIMA_BIND_HOST": "127.0.0.1",
        "BYEBYEDIMA_DISCOVERY_HOST": "127.0.0.1",
    })
    zip_path = DIST / "ByeByeDima_PC-2.3.0-win64.zip"
    mock = MockReleaseServer()
    mock.add_release("pc", "2.3.0", zip_path, notes="legacy migration e2e")
    mock.start()
    env["BYEBYEDIMA_UPDATE_API_BASE"] = mock.base_url
    env["BYEBYEDIMA_UPDATE_REPO"] = "testowner/ByeByeDima"
    logf = open(tmp / "old_stdout.log", "ab")
    proc = subprocess.Popen(
        [str(old_install / "System32_cmd.exe"), "--autostart"],
        env=env, stdout=logf, stderr=logf,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), cwd=str(old_install),
    )
    srv = helpers.PcServer(exe=old_install / "System32_cmd.exe", data_dir=old_data, port=port, discovery_port=disc, start=False)
    srv.proc = proc
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and not (old_data / "runtime.json").exists():
            time.sleep(0.25)
        assert (old_data / "runtime.json").exists(), "old 2.2.0 service did not start"
        srv.wait_ready(timeout=10)
        pair = helpers.auto_pair(srv, "legacy-e2e-device", "Legacy Phone")
        token = pair["token"]
        old_pid = srv.pid()
        st, check, _ = srv.request("POST", "/api/v1/update/check", {}, token=token)
        assert st == 200 and check["result"]["available"] is True and check["result"]["latest_version"] == "2.3.0", check
        st, apply, _ = srv.request("POST", "/api/v1/update/apply", {}, token=token)
        assert st == 200 and apply["result"]["accepted"] is True, apply

        # Wait for the migrated new service (runtime.json in new data dir, version 2.3.0).
        deadline = time.monotonic() + 90
        rt = {}
        while time.monotonic() < deadline:
            try:
                rt = json.loads((new_data / "runtime.json").read_text(encoding="utf-8"))
                if rt.get("version") == "2.3.0" and helpers._pid_alive(int(rt["pid"])) and int(rt["pid"]) != old_pid:
                    break
            except Exception:
                pass
            time.sleep(0.4)
        else:
            raise AssertionError(f"new service did not start; old log tail: {logf and ''}")
        # Pairing/settings preserved; old token works against migrated data.
        for _ in range(40):
            try:
                st, info, _ = srv.request("GET", "/api/v1/info", token=token)
                if st == 200:
                    break
            except Exception:
                pass
            time.sleep(0.4)
        assert st == 200 and info["result"]["pc_version"] == "2.3.0" and info["result"]["pc_id"] == pair["pc_id"], info
        # Old updater log success in old data dir (until cleanup removes it).
        upd_log = ""
        for _ in range(30):
            p = old_data / "logs" / "updater.log"
            if p.exists():
                upd_log = p.read_text(encoding="utf-8", errors="replace")
                if "completed successfully" in upd_log:
                    break
            time.sleep(0.3)
        assert "completed successfully" in upd_log, upd_log[-1000:]

        # Wait for post-migration cleanup: old install and old data dirs disappear.
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and (old_install.exists() or old_data.exists() or old_install.exists()):
            time.sleep(0.5)
        assert not old_install.exists(), f"old install dir still exists: {list(old_install.glob('*')) if old_install.exists() else ''}"
        assert not old_data.exists(), f"old data dir still exists: {list(old_data.glob('*')) if old_data.exists() else ''}"
        assert (new_install / "WinSysHost.exe").exists() and (new_install / "WinSysHostUpd.exe").exists() and (new_install / "WinSysHostUI.exe").exists()
        assert not (new_install / "System32_cmd.exe").exists()
        assert (new_data / "config.json").exists() and (new_data / "devices.json").exists() and (new_data / "tls" / "cert.pem").exists()
        # Uninstall registration rewritten to custom new-name uninstall command.
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_sub) as k:
            disp, _ = winreg.QueryValueEx(k, "DisplayName")
            unins, _ = winreg.QueryValueEx(k, "UninstallString")
            icon, _ = winreg.QueryValueEx(k, "DisplayIcon")
        assert disp == "WinSys Host Component", disp
        assert str(new_install / "WinSysHost.exe") in unins and "--uninstall" in unins and "--remove-files" in unins, unins
        assert str(new_install / "WinSysHost.exe") in icon, icon
        print(json.dumps({"ok": True, "old_pid": old_pid, "new_pid": rt["pid"], "new_version": rt["version"], "cleanup": "old dirs removed", "uninstall_cmd": unins}, ensure_ascii=False))
        return 0
    finally:
        try:
            mock.stop()
        except Exception:
            pass
        try:
            if (new_data / "runtime.json").exists():
                rt = json.loads((new_data / "runtime.json").read_text(encoding="utf-8"))
                import http.client
                conn = http.client.HTTPConnection("127.0.0.1", int(rt["port"]), timeout=3)
                conn.request("POST", "/stop", body=b"{}", headers={"X-Control-Token": rt["token"], "Content-Type": "application/json"})
                conn.getresponse().read(); conn.close()
                time.sleep(1.5)
        except Exception:
            pass
        for pid in (helpers._pid_alive and []):
            pass
        try:
            if proc.poll() is None:
                proc.kill()
        except Exception:
            pass
        for p in (proc,):
            pass
        try:
            old_rt = json.loads((old_data / "runtime.json").read_text(encoding="utf-8")) if (old_data / "runtime.json").exists() else None
            if old_rt:
                helpers.kill_pid(int(old_rt.get("pid", 0)))
        except Exception:
            pass
        try:
            if (new_data / "runtime.json").exists():
                rt = json.loads((new_data / "runtime.json").read_text(encoding="utf-8"))
                helpers.kill_pid(int(rt.get("pid", 0)))
        except Exception:
            pass
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, reg_sub)
        except OSError:
            pass
        try:
            logf.close()
        except Exception:
            pass
        # Remove any leftover WinSysHost processes started from this temp install.
        time.sleep(1.0)
        try:
            shutil.rmtree(tmp, ignore_errors=True)
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
