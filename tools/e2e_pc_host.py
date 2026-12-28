#!/usr/bin/env python3
"""E2E host for Android <-> PC integration checks (v2).

* mock GitHub Releases on :8765 (PC 2.1.0 zip, optional mobile 2.0.1 APK);
* real installed copy of System32_cmd.exe 2.0.0 + System32_cmd_lock.exe on default
  ports 47822/47821 with test-mode enabled (LockWorkStation is not used by Lock v2;
  the lock screen is the real full-screen ByeByeDima Lock UI);
* automatic pairing via the shared device-link secret (no dialog on the PC);
* optional fake Roblox test client via BYEBYEDIMA_ROBLOX_EXE.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from mock_release_server import MockReleaseServer  # noqa: E402

TEMP = Path(tempfile.gettempdir()) / "opencode"
TEMP.mkdir(parents=True, exist_ok=True)
install = TEMP / "bbd_e2e_install_v2"
data = TEMP / "bbd_e2e_installdata_v2"
ready_file = TEMP / "e2e_host_ready.json"
DIST = ROOT / "ByeByeDima_PC" / "build_out" / "dist"
TESTV = ROOT / "ByeByeDima_PC" / "build_out" / "test_versions"
ART = ROOT / "dist" / "test_artifacts"


def wait_port_free(port: int, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", port))
            s.close()
            return
        except OSError:
            s.close()
            time.sleep(0.3)


def make_pc_zip() -> Path:
    out = ART / "mock_pc" / "ByeByeDima_PC-2.1.0-win64.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    next_exe = TESTV / "2.1.0" / "dist" / "System32_cmd.exe"
    if not next_exe.exists():
        raise SystemExit(f"Missing next PC version: {next_exe}")
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
        zf.write(next_exe, "System32_cmd.exe")
        zf.write(DIST / "System32_cmd_updater.exe", "System32_cmd_updater.exe")
        zf.write(DIST / "System32_cmd_lock.exe", "System32_cmd_lock.exe")
    return out


def main() -> int:
    # Stop a previous instance if any.
    data.mkdir(parents=True, exist_ok=True)
    rt_path = data / "runtime.json"
    if rt_path.exists():
        try:
            import http.client

            rt = json.loads(rt_path.read_text(encoding="utf-8"))
            conn = http.client.HTTPConnection("127.0.0.1", int(rt["port"]), timeout=3)
            conn.request("POST", "/stop", body=b"{}", headers={"X-Control-Token": rt["token"], "Content-Type": "application/json"})
            conn.getresponse().read()
            conn.close()
        except Exception:
            pass
        time.sleep(2.0)
    for d in (install, data):
        shutil.rmtree(d, ignore_errors=True)
    install.mkdir(parents=True)
    data.mkdir(parents=True)
    for name in ("System32_cmd.exe", "System32_cmd_updater.exe", "System32_cmd_lock.exe"):
        shutil.copy2(DIST / name, install / name)

    pc_zip = make_pc_zip()
    wait_port_free(8765)
    srv = MockReleaseServer(host="0.0.0.0", port=8765)
    srv.add_release("pc", "2.1.0", pc_zip, notes="Тестовое обновление 2.1.0: стабильность и исправления", public_host="127.0.0.1")
    mobile_apk = ART / "mock_mobile" / "ByeByeDima_Mobile-2.0.1.apk"
    if mobile_apk.exists():
        srv.add_release("mobile", "2.0.1", mobile_apk, notes="Тестовое обновление Android 2.0.1", asset_name="ByeByeDima_Mobile_2.0.1.apk", public_host="10.0.2.2")
    srv.start()

    env = os.environ.copy()
    env.update(
        {
            "BYEBYEDIMA_DATA_DIR": str(data),
            "BYEBYEDIMA_UPDATE_API_BASE": "http://127.0.0.1:8765",
            "BYEBYEDIMA_UPDATE_REPO": "testowner/ByeByeDima",
            "BYEBYEDIMA_TEST_MODE": "1",
            "BYEBYEDIMA_LOCK_EXE": str(install / "System32_cmd_lock.exe"),
            "BYEBYEDIMA_MESSAGE_TTL_SEC": "15",
            "BYEBYEDIMA_IDLE_THRESHOLD_SEC": "60",
        }
    )
    fake_roblox = Path(tempfile.gettempdir()) / "bbd_fake_roblox" / "RobloxPlayerBeta.exe"
    if fake_roblox.exists():
        env["BYEBYEDIMA_ROBLOX_EXE"] = str(fake_roblox)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    log = open(data / "e2e_server_stdout.log", "ab")
    proc = subprocess.Popen([str(install / "System32_cmd.exe"), "--autostart"], env=env, stdout=log, stderr=log, creationflags=flags, close_fds=True)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if rt_path.exists():
            try:
                rt = json.loads(rt_path.read_text(encoding="utf-8"))
                # PyInstaller onefile: proc.pid is the bootloader parent, runtime.json holds the child PID.
                if int(rt.get("pid", 0)) and time.time() - rt_path.stat().st_mtime < 20:
                    break
            except Exception:
                pass
        time.sleep(0.3)
    ready = {
        "mock_base": srv.base_url,
        "install_dir": str(install),
        "data_dir": str(data),
        "service_pid": proc.pid,
        "pc_version": "2.0.0",
        "fake_roblox": str(fake_roblox) if fake_roblox.exists() else None,
        "mobile_update_available": mobile_apk.exists(),
        "pair_secret_configured": True,
    }
    ready_file.write_text(json.dumps(ready, ensure_ascii=False, indent=2), encoding="utf-8")
    print("E2E host ready:", json.dumps(ready, ensure_ascii=False), flush=True)
    while True:
        time.sleep(3)


if __name__ == "__main__":
    sys.exit(main())
