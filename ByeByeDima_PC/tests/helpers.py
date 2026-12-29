"""Shared helpers for System32_cmd automated tests (source and built exe)."""

from __future__ import annotations

import ctypes
import hashlib
import http.client
import json
import os
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from pathlib import Path

from system32_cmd.security import compute_pair_proof, compute_ping_proof

ROOT = Path(__file__).resolve().parents[2]
PC_DIR = ROOT / "ByeByeDima_PC"
VENV_PY = PC_DIR / ".venv" / "Scripts" / "python.exe"
SRC = PC_DIR / "src"
DIALOG_TITLE = "System32_cmd — Подтверждение сопряжения"


def free_port(kind: str = "tcp") -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM if kind == "tcp" else socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class PcServer:
    def __init__(
        self,
        exe: Path | None = None,
        data_dir: Path | None = None,
        port: int | None = None,
        discovery_port: int | None = None,
        test_mode: bool = True,
        extra_env: dict | None = None,
        start: bool = True,
    ):
        self.exe = exe
        self.port = port or free_port()
        self.discovery_port = discovery_port or free_port("udp")
        self.data_dir = Path(data_dir) if data_dir else Path(tempfile.mkdtemp(prefix="bbd_pc_test_"))
        self.test_mode = test_mode
        self.extra_env = dict(extra_env or {})
        self.proc: subprocess.Popen | None = None
        self.log_path = self.data_dir / "server-test.log"
        self.runtime: dict | None = None
        if start:
            self.start()

    def env(self) -> dict:
        env = os.environ.copy()
        env.update(
            {
                "PYTHONPATH": str(SRC),
                "PYTHONIOENCODING": "utf-8",
                "BYEBYEDIMA_DATA_DIR": str(self.data_dir),
                "BYEBYEDIMA_PORT": str(self.port),
                "BYEBYEDIMA_DISCOVERY_PORT": str(self.discovery_port),
                "BYEBYEDIMA_TEST_MODE": "1" if self.test_mode else "0",
                "BYEBYEDIMA_CONSOLE_LOG": "1",
                # Loopback-only listeners in automated tests: avoids Windows Firewall
                # prompts on the interactive desktop that would cover the Lock UI.
                "BYEBYEDIMA_BIND_HOST": "127.0.0.1",
                "BYEBYEDIMA_DISCOVERY_HOST": "127.0.0.1",
            }
        )
        env.update(self.extra_env)
        return env

    def start(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        logf = open(self.log_path, "ab")
        if self.exe is not None:
            cmd = [str(self.exe), "--autostart"]
        else:
            cmd = [str(VENV_PY), "-X", "utf8", "-m", "system32_cmd"]
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if self.exe is not None else 0
        self.proc = subprocess.Popen(
            cmd,
            env=self.env(),
            stdout=logf if self.exe is None else subprocess.DEVNULL,
            stderr=logf if self.exe is None else subprocess.DEVNULL,
            creationflags=creationflags,
            cwd=str(self.data_dir),
        )
        self.wait_ready()

    def wait_ready(self, timeout: float = 25.0) -> None:
        deadline = time.monotonic() + timeout
        rt = self.data_dir / "runtime.json"
        last_err = ""
        while time.monotonic() < deadline:
            if self.proc is not None and self.proc.poll() is not None:
                raise RuntimeError(f"PC server exited early with code {self.proc.returncode}; log:\n{self.read_log()[-3000:]}")
            if rt.exists():
                try:
                    rt_data = json.loads(rt.read_text(encoding="utf-8"))
                    if time.time() - float(rt_data.get("started_at", 0)) < 120:
                        status, data, _ = self.request("GET", "/api/v1/ping", timeout=2.0)
                        if status == 200 and data.get("ok"):
                            self.runtime = rt_data
                            return
                except Exception as exc:
                    last_err = str(exc)
            time.sleep(0.2)
        raise RuntimeError(f"PC server did not become ready: {last_err}\n{self.read_log()[-3000:]}")

    def read_log(self) -> str:
        try:
            return self.log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    def pid(self) -> int:
        rt = self._read_runtime_file()
        if rt:
            return int(rt["pid"])
        if self.runtime:
            return int(self.runtime["pid"])
        return int(self.proc.pid) if self.proc else 0

    def _read_runtime_file(self) -> dict | None:
        try:
            data = json.loads((self.data_dir / "runtime.json").read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def stop(self, timeout: float = 15.0) -> None:
        try:
            rt = self._read_runtime_file()
            if rt and _pid_alive(int(rt.get("pid", 0))):
                self.control("POST", "/stop", timeout=3.0)
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline and _pid_alive(int(rt.get("pid", 0))):
                    time.sleep(0.15)
        except Exception:
            pass
        try:
            rt = self._read_runtime_file()
            if rt and _pid_alive(int(rt.get("pid", 0))):
                kill_pid(int(rt["pid"]))
        except Exception:
            pass
        try:
            if self.proc is not None and self.proc.poll() is None:
                self.proc.kill()
                self.proc.wait(timeout=5)
        except Exception:
            pass

    def is_alive(self) -> bool:
        try:
            rt = self._read_runtime_file()
            if rt:
                return _pid_alive(int(rt.get("pid", 0)))
            if self.proc is not None and self.proc.poll() is not None:
                return False
            return _pid_alive(self.pid())
        except Exception:
            return False

    def control(self, method: str, path: str, body: dict | None = None, timeout: float = 5.0) -> dict:
        rt = json.loads((self.data_dir / "runtime.json").read_text(encoding="utf-8"))
        conn = http.client.HTTPConnection("127.0.0.1", int(rt["port"]), timeout=timeout)
        try:
            conn.request(method, path, body=json.dumps(body or {}), headers={"X-Control-Token": rt["token"], "Content-Type": "application/json"})
            resp = conn.getresponse()
            return json.loads(resp.read().decode("utf-8"))
        finally:
            conn.close()

    def request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        token: str | None = None,
        req_id: str | None = None,
        timeout: float = 20.0,
        host: str = "127.0.0.1",
    ) -> tuple[int, dict, dict]:
        """Returns (status, json_body, meta) where meta has tls_fp."""
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        conn = http.client.HTTPSConnection(host, self.port, context=ctx, timeout=timeout)
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if req_id:
            headers["X-Request-Id"] = req_id
        data = json.dumps(body).encode("utf-8") if body is not None else b""
        try:
            conn.request(method, path, body=data, headers=headers)
            resp = conn.getresponse()
            raw = resp.read()
            meta: dict = {}
            try:
                der = conn.sock.getpeercert(binary_form=True)
                if der:
                    meta["tls_fp"] = hashlib.sha256(der).hexdigest()
            except Exception:
                pass
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except Exception:
                parsed = {"raw": raw.decode("utf-8", errors="replace")}
            return resp.status, parsed, meta
        finally:
            conn.close()

    def ping(self) -> tuple[int, dict, dict]:
        return self.request("GET", "/api/v1/ping")


def kill_pid(pid: int) -> None:
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        h = kernel32.OpenProcess(0x0001, False, int(pid))
        if h:
            kernel32.TerminateProcess(h, 1)
            kernel32.CloseHandle(h)
    except Exception:
        pass


def _pid_alive(pid: int) -> bool:
    if not pid:
        return False
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        h = kernel32.OpenProcess(0x1000, False, int(pid))
        if not h:
            return False
        try:
            code = wintypes.DWORD(0)
            kernel32.GetExitCodeProcess(h, ctypes.byref(code))
            return code.value == 259
        finally:
            kernel32.CloseHandle(h)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Automatic pairing (v2 protocol) - mirrors what the Android client does
# ---------------------------------------------------------------------------


def auto_pair(srv: "PcServer", device_id: str | None = None, name: str = "Test Phone") -> dict:
    """Runs the full auto-pair protocol: ping+proof -> verify cert -> pair/auto.

    Returns {'token', 'tls_fp', 'pc_id', 'pc_name', 'device_id', 'raw'}.
    """
    device_id = device_id or ("android-" + secrets.token_hex(8))
    nonce1 = "n" + secrets.token_hex(12)
    st, ping, meta = srv.request("GET", f"/api/v1/ping?nonce={nonce1}")
    assert st == 200 and ping.get("ok"), ping
    res = ping["result"]
    fp = meta["tls_fp"]
    assert res["api"] >= 2 and res["auto_pair"] is True, res
    assert res["nonce"] == nonce1
    expected_ping = compute_ping_proof(nonce1, fp, res["pc_id"])
    assert secrets.compare_digest(expected_ping, res["proof"]), "PC ping proof did not verify"
    nonce2 = "p" + secrets.token_hex(12)
    proof = compute_pair_proof(device_id, res["pc_id"], fp, nonce2)
    st, data, meta2 = srv.request(
        "POST",
        "/api/v1/pair/auto",
        {"device_id": device_id, "device_name": name, "nonce": nonce2, "proof": proof},
        timeout=20,
    )
    assert st == 200 and data.get("ok"), data
    out = data["result"]
    assert out["tls_fp"] == fp and out["pc_id"] == res["pc_id"] and out["api"] >= 2
    assert len(out["token"]) > 20
    return {
        "token": out["token"],
        "tls_fp": fp,
        "pc_id": out["pc_id"],
        "pc_name": out["pc_name"],
        "device_id": device_id,
        "raw": out,
    }


def wait_until(predicate, timeout: float = 10.0, interval: float = 0.2, message: str = "condition") -> object:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval)
    raise AssertionError(f"Timed out waiting for {message}; last={last!r}")


def wait_no_dialog(title: str = DIALOG_TITLE, seconds: float = 0.0) -> bool:
    """Returns True if a native MessageBox with the pairing-dialog title exists."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    if seconds:
        time.sleep(seconds)
    return bool(user32.FindWindowW("#32770", title))


# ---------------------------------------------------------------------------
# Legacy dialog automation (kept only to assert no dialog is ever shown in v2)
# ---------------------------------------------------------------------------


def click_pair_dialog(decision: str = "yes", title: str = DIALOG_TITLE, timeout: float = 15.0) -> bool:
    """Find the System32_cmd pairing MessageBox and press Yes/No."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    WM_COMMAND = 0x0111
    wparam = 6 if decision == "yes" else 7  # IDYES / IDNO
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        hwnd = user32.FindWindowW("#32770", title)
        if hwnd:
            time.sleep(0.25)
            user32.PostMessageW(hwnd, WM_COMMAND, wparam, 0)
            return True
        time.sleep(0.08)
    return False


def auto_click_dialog(decision: str = "yes", delay: float = 0.0, title: str = DIALOG_TITLE) -> threading.Thread:
    def run():
        if delay:
            time.sleep(delay)
        click_pair_dialog(decision, title)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


def udp_discover(discovery_port: int, target: str = "127.0.0.1", timeout: float = 2.0, nonce: str = "testnonce") -> list[dict]:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.settimeout(0.4)
    msg = {"app": "bye_bye_dima", "type": "discover", "v": 1, "nonce": nonce}
    s.sendto(json.dumps(msg).encode("utf-8"), (target, discovery_port))
    offers = []
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            data, addr = s.recvfrom(4096)
            parsed = json.loads(data.decode("utf-8"))
            parsed["_from"] = addr[0]
            offers.append(parsed)
        except socket.timeout:
            continue
    s.close()
    return offers
