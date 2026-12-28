"""End-to-end Windows self-update tests (v2) using built executables and a mock GitHub Releases API."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

import helpers
from mock_release_server import MockReleaseServer
from system32_cmd.version import APP_VERSION

PC_DIR = helpers.PC_DIR
DIST = PC_DIR / "build_out" / "dist"
BUILT_MAIN = DIST / "System32_cmd.exe"
BUILT_UPDATER = DIST / "System32_cmd_updater.exe"
BUILT_LOCK = DIST / "System32_cmd_lock.exe"
_APP_PARTS = APP_VERSION.split(".")
NEXT_VERSION = f"{_APP_PARTS[0]}.{int(_APP_PARTS[1]) + 1}.0"
BROKEN_VERSION = f"{_APP_PARTS[0]}.{int(_APP_PARTS[1]) + 2}.0"
NEXT_DIR = PC_DIR / "build_out" / "test_versions" / NEXT_VERSION
NEXT_MAIN = NEXT_DIR / "dist" / "System32_cmd.exe"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _ensure_built() -> None:
    if not (BUILT_MAIN.exists() and BUILT_UPDATER.exists() and BUILT_LOCK.exists()):
        subprocess.check_call([str(helpers.VENV_PY), str(PC_DIR / "tools" / "build.py"), "--skip-installer"], cwd=str(PC_DIR))


def _ensure_next_version() -> Path:
    _ensure_built()
    if not NEXT_MAIN.exists():
        subprocess.check_call(
            [
                str(helpers.VENV_PY),
                str(PC_DIR / "tools" / "build.py"),
                "--version", NEXT_VERSION,
                "--main-only",
                "--out-dir", str(NEXT_DIR),
            ],
            cwd=str(PC_DIR),
        )
    assert NEXT_MAIN.exists(), f"failed to build test version {NEXT_VERSION}"
    return NEXT_MAIN


def _make_zip(dest: Path, main_exe: Path, updater_exe: Path | None = None, lock_exe: Path | None = None) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
        zf.write(main_exe, "System32_cmd.exe")
        zf.write(updater_exe or BUILT_UPDATER, "System32_cmd_updater.exe")
        zf.write(lock_exe or BUILT_LOCK, "System32_cmd_lock.exe")
    return dest


def _prepare_install(tmp_path: Path) -> tuple[Path, Path]:
    install = tmp_path / "install"
    install.mkdir()
    shutil.copy2(BUILT_MAIN, install / "System32_cmd.exe")
    shutil.copy2(BUILT_UPDATER, install / "System32_cmd_updater.exe")
    shutil.copy2(BUILT_LOCK, install / "System32_cmd_lock.exe")
    data = tmp_path / "data"
    return install, data


def _start_installed(install: Path, data: Path, mock_url: str) -> helpers.PcServer:
    return helpers.PcServer(
        exe=install / "System32_cmd.exe",
        data_dir=data,
        test_mode=True,
        extra_env={
            "BYEBYEDIMA_UPDATE_API_BASE": mock_url,
            "BYEBYEDIMA_UPDATE_REPO": "testowner/ByeByeDima",
            "BYEBYEDIMA_NO_OVERLAY": "1",
        },
    )


def _wait_updater_log(data_dir: Path, needles: list[str], timeout: float = 20.0) -> str:
    deadline = time.monotonic() + timeout
    text = ""
    while time.monotonic() < deadline:
        p = data_dir / "logs" / "updater.log"
        if p.exists():
            text = p.read_text(encoding="utf-8", errors="replace")
            if all(n in text for n in needles):
                return text
        time.sleep(0.25)
    raise AssertionError(f"updater.log missing {needles}; tail:\n{text[-1500:]}")


def _wait_no_backups(install_dir: Path, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        leftovers = list(install_dir.glob("*.bak")) + list(install_dir.glob("*.new"))
        if not leftovers:
            return
        time.sleep(0.2)
    raise AssertionError(f"backup/temp files left behind: {[p.name for p in install_dir.glob('*')]}")


def _wait_for_version(srv: helpers.PcServer, data_dir: Path, version: str, old_pid: int, timeout: float = 100.0) -> dict:
    deadline = time.monotonic() + timeout
    last = ""
    while time.monotonic() < deadline:
        try:
            rt = json.loads((data_dir / "runtime.json").read_text(encoding="utf-8"))
            if int(rt["pid"]) != old_pid and rt.get("version") == version and helpers._pid_alive(int(rt["pid"])):
                st, ping, _ = srv.ping()
                if st == 200 and ping["result"]["version"] == version:
                    srv.runtime = rt
                    return rt
                last = f"ping={st} {ping}"
            else:
                last = f"runtime pid={rt.get('pid')} version={rt.get('version')}"
        except Exception as exc:
            last = str(exc)
        time.sleep(0.4)
    raise AssertionError(f"version {version} did not become active (old pid {old_pid}): {last}\nlog:\n{srv.read_log()[-2500:]}")


def test_update_download_verify_install_three_exes_and_preserve_settings(tmp_path):
    next_main = _ensure_next_version()
    _ensure_built()
    install, data = _prepare_install(tmp_path)
    new_zip = _make_zip(tmp_path / f"pkg-{NEXT_VERSION}.zip", next_main)
    with MockReleaseServer() as mock:
        mock.add_release("pc", NEXT_VERSION, new_zip, notes=f"Тестовое обновление {NEXT_VERSION}")
        srv = _start_installed(install, data, mock.base_url)
        try:
            pair = helpers.auto_pair(srv, "updater-test-01", "Updater Phone")
            token = pair["token"]
            fp_before = srv.runtime["tls_fp"]
            pc_id_before = pair["pc_id"]

            st, check, _ = srv.request("POST", "/api/v1/update/check", {}, token=token)
            assert st == 200 and check["result"]["configured"] is True and check["result"]["available"] is True, check
            assert check["result"]["latest_version"] == NEXT_VERSION and check["result"]["current_version"] == APP_VERSION
            assert NEXT_VERSION in check["result"]["notes"]

            old_pid = srv.pid()
            st, apply, _ = srv.request("POST", "/api/v1/update/apply", {}, token=token)
            assert st == 200 and apply["result"]["accepted"] is True, apply

            rt = _wait_for_version(srv, data, NEXT_VERSION, old_pid, timeout=110)
            _wait_updater_log(data, ["completed successfully"])
            assert not helpers._pid_alive(old_pid)
            assert _sha(install / "System32_cmd.exe") == _sha(next_main)
            assert (install / "System32_cmd_updater.exe").exists() and (install / "System32_cmd_lock.exe").exists()
            assert _sha(install / "System32_cmd_lock.exe") == _sha(BUILT_LOCK)
            _wait_no_backups(install)

            # Settings, pairing, TLS identity survive the update.
            assert (data / "config.json").exists() and (data / "devices.json").exists()
            assert (data / "tls" / "cert.pem").exists()
            assert rt["tls_fp"] == fp_before
            st, info, _ = srv.request("GET", "/api/v1/info", token=token)
            assert st == 200, info
            assert info["result"]["pc_version"] == NEXT_VERSION and info["result"]["api_version"] == 2
            assert info["result"]["pc_id"] == pc_id_before
            assert srv.ping()[1]["result"]["version"] == NEXT_VERSION
            # The old device token still works after the update; lock/chat APIs are available.
            assert srv.request("GET", "/api/v1/lock/state", token=token)[0] == 200
            assert srv.request("GET", "/api/v1/screentime/report?period=today", token=token)[0] == 200
        finally:
            srv.stop()


def test_update_rejects_bad_signature_and_keeps_old_version(tmp_path):
    _ensure_built()
    install, data = _prepare_install(tmp_path)
    pkg = _make_zip(tmp_path / f"pkg-{NEXT_VERSION}-badsig.zip", BUILT_MAIN)
    with MockReleaseServer() as mock:
        mock.add_release("pc", NEXT_VERSION, pkg, bad_signature=True)
        srv = _start_installed(install, data, mock.base_url)
        try:
            token = helpers.auto_pair(srv, "updater-test-02")["token"]
            old_pid = srv.pid()
            st, apply, _ = srv.request("POST", "/api/v1/update/apply", {}, token=token)
            assert st == 200 and apply["result"]["accepted"] is True, apply
            deadline = time.monotonic() + 30
            status = None
            while time.monotonic() < deadline:
                st, data_job, _ = srv.request("GET", "/api/v1/update/status", token=token)
                status = data_job["result"]
                if status["state"] == "failed":
                    break
                time.sleep(0.3)
            assert status and status["state"] == "failed", status
            assert status["code"] == "update_verification_failed", status
            assert "подпись" in (status["error"] or "").lower()
            # Old process is still running untouched.
            assert srv.pid() == old_pid and helpers._pid_alive(old_pid)
            assert srv.ping()[1]["result"]["version"] == APP_VERSION
            assert _sha(install / "System32_cmd.exe") == _sha(BUILT_MAIN)
            st, info, _ = srv.request("GET", "/api/v1/info", token=token)
            assert st == 200 and info["result"]["pc_version"] == APP_VERSION
        finally:
            srv.stop()


def test_update_rejects_incomplete_package_and_rolls_back_broken_version(tmp_path):
    next_main = _ensure_next_version()
    _ensure_built()
    install, data = _prepare_install(tmp_path)

    # 1) Package missing System32_cmd_lock.exe (v2 requires all three executables).
    incomplete = tmp_path / "pkg-incomplete.zip"
    with zipfile.ZipFile(incomplete, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
        zf.write(BUILT_MAIN, "System32_cmd.exe")
        zf.write(BUILT_UPDATER, "System32_cmd_updater.exe")

    # 2) Healthy next-version package.
    zip_210 = _make_zip(tmp_path / f"pkg-{NEXT_VERSION}.zip", next_main)
    # 3) Next-next package whose System32_cmd.exe is not a runnable PE.
    bad_exe = tmp_path / "broken" / "System32_cmd.exe"
    bad_exe.parent.mkdir(parents=True, exist_ok=True)
    bad_exe.write_bytes(b"MZ" + b"\x00" * 250_000)
    zip_220 = _make_zip(tmp_path / f"pkg-{BROKEN_VERSION}-broken.zip", bad_exe)

    with MockReleaseServer() as mock:
        mock.add_release("pc", NEXT_VERSION, incomplete, notes="incomplete")
        srv = _start_installed(install, data, mock.base_url)
        try:
            token = helpers.auto_pair(srv, "updater-test-03")["token"]
            old_pid = srv.pid()
            st, check, _ = srv.request("POST", "/api/v1/update/check", {}, token=token)
            assert st == 200 and check["result"]["latest_version"] == NEXT_VERSION, check
            st, apply, _ = srv.request("POST", "/api/v1/update/apply", {}, token=token)
            assert st == 200 and apply["result"]["accepted"] is True, apply
            deadline = time.monotonic() + 30
            status = None
            while time.monotonic() < deadline:
                status = srv.request("GET", "/api/v1/update/status", token=token)[1]["result"]
                if status["state"] == "failed":
                    break
                time.sleep(0.3)
            assert status and status["state"] == "failed" and status["code"] == "update_verification_failed", status
            assert srv.pid() == old_pid and srv.ping()[1]["result"]["version"] == APP_VERSION
            assert _sha(install / "System32_cmd.exe") == _sha(BUILT_MAIN)

            # Replace with the healthy next-version release and update.
            mock.releases["pc"].clear()
            mock.add_release("pc", NEXT_VERSION, zip_210)
            st, check, _ = srv.request("POST", "/api/v1/update/check", {}, token=token)
            assert st == 200 and check["result"]["available"] is True and check["result"]["latest_version"] == NEXT_VERSION, check
            st, apply, _ = srv.request("POST", "/api/v1/update/apply", {}, token=token)
            assert st == 200 and apply["result"]["accepted"] is True, apply
            rt = _wait_for_version(srv, data, NEXT_VERSION, old_pid, timeout=110)
            pid_210 = int(rt["pid"])
            assert _sha(install / "System32_cmd.exe") == _sha(next_main)
            _wait_updater_log(data, ["completed successfully"])
            _wait_no_backups(install)

            # Publish broken next-next version.
            mock.add_release("pc", BROKEN_VERSION, zip_220)
            st, check, _ = srv.request("POST", "/api/v1/update/check", {}, token=token)
            assert st == 200 and check["result"]["latest_version"] == BROKEN_VERSION and check["result"]["available"] is True, check
            st, apply, _ = srv.request("POST", "/api/v1/update/apply", {}, token=token)
            assert st == 200 and apply["result"]["accepted"] is True, apply

            # The updater must detect the broken executable, roll back and restart the healthy version.
            rt2 = _wait_for_version(srv, data, NEXT_VERSION, pid_210, timeout=110)
            assert int(rt2["pid"]) != pid_210
            _wait_updater_log(data, ["rolling back", "Rolled back System32_cmd.exe"])
            _wait_no_backups(install)
            assert _sha(install / "System32_cmd.exe") == _sha(next_main)
            st, info, _ = srv.request("GET", "/api/v1/info", token=token)
            assert st == 200 and info["result"]["pc_version"] == NEXT_VERSION
        finally:
            srv.stop()
