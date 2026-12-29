"""End-to-end integration tests against a real System32_cmd (v2) process."""

from __future__ import annotations

import concurrent.futures
import json
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import pytest

import helpers
from system32_cmd.version import APP_VERSION
from system32_cmd.win32 import native

PYW = r"C:\Users\JONDI\AppData\Local\Programs\Python\Python312\pythonw.exe"
FAKE_APP = str(Path(__file__).resolve().parent / "fake_app.py")
FAKE_STEAM_CS = helpers.ROOT / "tools" / "FakeSteamMock.cs"
CSC = r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
NO_OVERLAY = {"BYEBYEDIMA_NO_OVERLAY": "1"}


def start_server(**extra_env) -> helpers.PcServer:
    env = dict(NO_OVERLAY)
    # Release builds bake the real repository into embedded_keys.py; keep generic
    # integration tests network-independent unless a test explicitly points the
    # updater at a mock server.
    env.setdefault("BYEBYEDIMA_UPDATE_REPO", "OWNER/ByeByeDima")
    env.update(extra_env)
    return helpers.PcServer(extra_env=env)


def launch_fake_app(title: str) -> subprocess.Popen:
    proc = subprocess.Popen([PYW, FAKE_APP, title])
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if any(w.visible for w in native.windows_for_pid(proc.pid)):
            return proc
        time.sleep(0.15)
    return proc


def kill_proc(proc: subprocess.Popen | None) -> None:
    if proc is not None and proc.poll() is None:
        try:
            proc.kill()
            proc.wait(timeout=5)
        except Exception:
            pass


def find_app_by_pid(srv: helpers.PcServer, token: str, pid: int, timeout: float = 8.0) -> dict:
    deadline = time.monotonic() + timeout
    last = []
    while time.monotonic() < deadline:
        st, data, _ = srv.request("GET", "/api/v1/apps?include_icons=1", token=token, timeout=20)
        assert st == 200, data
        last = data["result"]["apps"]
        for app in last:
            if pid in app["pids"]:
                return app
        time.sleep(0.3)
    raise AssertionError(f"App for pid {pid} not found; apps={[a['name'] for a in last]}")


def fake_roblox_exe() -> Path:
    folder = Path(tempfile.gettempdir()) / "bbd_fake_roblox"
    folder.mkdir(parents=True, exist_ok=True)
    exe = folder / "RobloxPlayerBeta.exe"
    if not exe.exists():
        subprocess.check_call(
            [
                CSC, "/nologo", "/target:winexe", f"/out:{exe}",
                "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", str(FAKE_STEAM_CS),
            ]
        )
    assert exe.exists()
    return exe


def kill_by_exe(exe_path: Path) -> None:
    target = str(exe_path.resolve()).lower()
    for p in native.list_processes():
        try:
            if p.exe_path and str(Path(p.exe_path).resolve()).lower() == target:
                native.terminate_process(p.pid)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Auto-pairing, TLS and auth (v2: no PC confirmation)
# ---------------------------------------------------------------------------


def test_auto_pair_protocol_no_dialog_and_auth():
    srv = start_server()  # test mode, no special pairing env; v2 never shows a dialog
    try:
        assert helpers.wait_no_dialog(seconds=0.6) is False
        # Ping without nonce exposes no proof; with nonce the PC proves knowledge of the link secret.
        st, ping0, meta0 = srv.ping()
        assert st == 200 and ping0["result"]["api"] == 2 and ping0["result"]["auto_pair"] is True
        assert "proof" not in ping0["result"]
        assert ping0["result"]["version"] == APP_VERSION
        nonce = "nonce-" + uuid.uuid4().hex[:12]
        st, ping, meta = srv.request("GET", f"/api/v1/ping?nonce={nonce}")
        r = ping["result"]
        assert r["nonce"] == nonce and r["pc_id"] == ping0["result"]["pc_id"] and len(r["proof"]) == 64
        assert meta["tls_fp"] == srv.runtime["tls_fp"]
        from system32_cmd.security import compute_ping_proof
        assert r["proof"] == compute_ping_proof(nonce, meta["tls_fp"], r["pc_id"])
        assert srv.request("GET", "/api/v1/ping?nonce=bad")[0] == 400

        # Wrong device-link proof is rejected without any PC-side dialog.
        st, bad, _ = srv.request(
            "POST", "/api/v1/pair/auto",
            {"device_id": "evil-device-001", "device_name": "Evil", "nonce": "p" + uuid.uuid4().hex[:12], "proof": "0" * 64},
        )
        assert st == 403 and bad["error"]["code"] == "pairing_denied", bad
        assert helpers.wait_no_dialog() is False

        pair = helpers.auto_pair(srv, device_id="pixel-v2-0001", name="Pixel 9")
        token = pair["token"]
        assert pair["raw"]["api"] == 2 and pair["raw"]["pc_version"] == APP_VERSION
        assert pair["raw"]["tls_fp"] == meta["tls_fp"] == srv.runtime["tls_fp"]
        assert not helpers.wait_no_dialog(seconds=0.4)

        # Token is stored hashed only.
        devices = json.loads((srv.data_dir / "devices.json").read_text(encoding="utf-8"))
        stored = devices["devices"][0]
        assert stored["name"] == "Pixel 9" and stored["device_id"] == "pixel-v2-0001"
        assert stored["token_hash"] != token and len(stored["token_hash"]) == 64
        assert token not in json.dumps(devices)

        # Old v1 pairing endpoint is gone.
        st, gone, _ = srv.request(
            "POST", "/api/v1/pair/request",
            {"device_id": "pixel-v2-0002", "device_name": "Old", "code": "123456", "fingerprint_view": "ABCD-1234"},
        )
        assert st == 410 and gone["error"]["code"] == "pairing_removed", gone
        assert helpers.wait_no_dialog() is False

        # Auth enforcement.
        assert srv.request("GET", "/api/v1/info")[0] == 401
        assert srv.request("GET", "/api/v1/info", token="wrong-token")[0] == 401
        st, info, _ = srv.request("GET", "/api/v1/info", token=token)
        assert st == 200 and info["result"]["api_version"] == 2 and info["result"]["pc_version"] == APP_VERSION
        assert info["result"]["pc_id"] == pair["pc_id"] and info["result"]["locked"] is False
        assert srv.request("GET", "/api/v1/apps", token=token)[0] == 200
    finally:
        srv.stop()


def test_auto_pair_validation_and_rate_limit():
    srv = start_server()
    try:
        # Validation
        for body in [
            {"device_id": "short", "device_name": "x", "nonce": "p" + uuid.uuid4().hex[:10], "proof": "a" * 64},
            {"device_id": "valid-device-01", "device_name": "x", "nonce": "bad", "proof": "a" * 64},
            {"device_id": "valid-device-01", "device_name": "x", "nonce": "p" + uuid.uuid4().hex[:10], "proof": "xyz"},
            {"device_id": "valid-device-01", "device_name": "x" * 100, "nonce": "p" + uuid.uuid4().hex[:10], "proof": "a" * 64},
        ]:
            st, data, _ = srv.request("POST", "/api/v1/pair/auto", body)
            assert st == 400 and data["error"]["code"] == "invalid_request", (body, st, data)
        # 8 wrong proofs -> 9th attempt is rate limited (even with a valid proof).
        for attempt in range(8):
            st, data, _ = srv.request(
                "POST", "/api/v1/pair/auto",
                {"device_id": "evil-device-01", "device_name": "Evil", "nonce": "p" + uuid.uuid4().hex[:12], "proof": "f" * 64},
            )
            assert st == 403 and data["error"]["code"] == "pairing_denied", (attempt, st, data)
        st, data, _ = srv.request(
            "POST", "/api/v1/pair/auto",
            {"device_id": "evil-device-01", "device_name": "Evil", "nonce": "p" + uuid.uuid4().hex[:12], "proof": "f" * 64},
        )
        assert st == 429 and data["error"]["code"] == "pairing_rate_limited", data
    finally:
        srv.stop()


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


def test_udp_discovery_offer_v2():
    srv = start_server()
    try:
        offers = helpers.udp_discover(srv.discovery_port, "127.0.0.1", nonce="nonce123")
        assert offers, "no discovery offer received"
        offer = offers[0]
        assert offer["app"] == "bye_bye_dima" and offer["type"] == "offer"
        assert offer["nonce"] == "nonce123" and offer["port"] == srv.port
        assert offer["tls_fp"] == srv.runtime["tls_fp"]
        assert offer["version"] == APP_VERSION
        if "auto_pair" in offer:
            assert offer["auto_pair"] is True
        # Broadcast to 255.255.255.255 should also reach the responder on this host.
        offers_b = helpers.udp_discover(srv.discovery_port, "255.255.255.255", nonce="bcast1", timeout=1.2)
        if offers_b:
            assert any(o["nonce"] == "bcast1" for o in offers_b)
    finally:
        srv.stop()


# ---------------------------------------------------------------------------
# ByeByeDima Lock API (state machine without UI)
# ---------------------------------------------------------------------------


def test_lock_api_validation_cancel_and_legacy_gone():
    srv = start_server()
    try:
        pair = helpers.auto_pair(srv, "device-lock-api-01")
        token = pair["token"]
        st, state, _ = srv.request("GET", "/api/v1/lock/state", token=token)
        assert st == 200 and state["result"]["state"] == "idle" and state["result"]["locked"] is False

        # Legacy v1 sleep endpoint is retired.
        st, data, _ = srv.request("POST", "/api/v1/sleep", {"duration_sec": 7}, token=token)
        assert st == 410 and data["error"]["code"] == "gone", data

        # Validation
        bad_cases = [
            ({"duration_sec": 60, "pin": "1234"}, "invalid_request"),
            ({"start_delay_sec": 0, "pin": "1234"}, "invalid_request"),
            ({"start_delay_sec": -1, "duration_sec": 60, "pin": "1234"}, "invalid_schedule"),
            ({"start_delay_sec": 0, "duration_sec": 4, "pin": "1234"}, "invalid_schedule"),
            ({"start_delay_sec": 0, "duration_sec": 86401, "pin": "1234"}, "invalid_schedule"),
            ({"start_delay_sec": 0, "duration_sec": 60, "pin": "12"}, "invalid_pin"),
            ({"start_delay_sec": 0, "duration_sec": 60, "pin": "12ab"}, "invalid_pin"),
            ({"start_delay_sec": 0, "duration_sec": 60, "pin": "1234567"}, "invalid_pin"),
        ]
        for body, code in bad_cases:
            st, err, _ = srv.request("POST", "/api/v1/lock/schedule", body, token=token)
            assert st == 400 and err["error"]["code"] == code, (body, st, err)

        # Future schedule.
        rid = str(uuid.uuid4())
        body = {"start_delay_sec": 600, "duration_sec": 3600, "pin": "1234"}
        st, data, _ = srv.request("POST", "/api/v1/lock/schedule", body, token=token, req_id=rid)
        assert st == 200 and data["ok"], data
        res = data["result"]
        assert res["state"] == "scheduled" and res["locked"] is False and res["pin_len"] == 4
        assert abs(res["until_start_sec"] - 600) < 4 and abs((res["end_at"] - res["start_at"]) - 3600) < 1
        # Idempotent replay.
        st2, data2, _ = srv.request("POST", "/api/v1/lock/schedule", body, token=token, req_id=rid)
        assert st2 == 200 and data2 == data
        # No secrets are exposed in public lock state.
        assert "pin_hash" not in json.dumps(res) and "pin_salt" not in json.dumps(res)
        # Info/state reflect scheduled (not locked).
        info = srv.request("GET", "/api/v1/info", token=token)[1]["result"]
        assert info["locked"] is False and info["lock_state"] == "scheduled"
        state = srv.request("GET", "/api/v1/state", token=token)[1]["result"]
        assert state["lock"]["state"] == "scheduled" and state["locked"] is False
        # Replace schedule.
        st, data, _ = srv.request(
            "POST", "/api/v1/lock/schedule",
            {"start_delay_sec": 900, "duration_sec": 120, "pin": "5678"}, token=token,
        )
        assert st == 200 and data["result"]["state"] == "scheduled" and data["result"]["schedule_id"] != res["schedule_id"]
        # Cancel.
        st, data, _ = srv.request("POST", "/api/v1/lock/cancel", {}, token=token)
        assert st == 200 and data["result"]["state"] == "cancelled" and data["result"]["locked"] is False
        assert data["result"]["reason"] == "cancelled_by_phone"
        # Cancel again is harmless.
        st, data, _ = srv.request("POST", "/api/v1/lock/cancel", {}, token=token)
        assert st == 200 and data["result"]["state"] == "cancelled"
    finally:
        srv.stop()


def test_scheduled_lock_survives_abrupt_restart(tmp_path):
    """Simulates a PC reboot/crash: schedule persisted in SQLite is restored by a new service process."""
    data_dir = tmp_path / "data"
    port = helpers.free_port()
    disc = helpers.free_port("udp")
    extra = dict(NO_OVERLAY)
    srv = helpers.PcServer(data_dir=data_dir, port=port, discovery_port=disc, extra_env=extra)
    srv2 = None
    try:
        token = helpers.auto_pair(srv, "device-reboot-001")["token"]
        st, data, _ = srv.request(
            "POST", "/api/v1/lock/schedule",
            {"start_delay_sec": 600, "duration_sec": 1800, "pin": "4321"}, token=token,
        )
        assert st == 200 and data["result"]["state"] == "scheduled"
        schedule_id = data["result"]["schedule_id"]
        old_pid = srv.pid()
        helpers.kill_pid(old_pid)
        try:
            if srv.proc is not None:
                srv.proc.wait(timeout=5)
        except Exception:
            pass
        helpers.wait_until(lambda: not helpers._pid_alive(old_pid), timeout=8, message="old service exit")

        srv2 = helpers.PcServer(data_dir=data_dir, port=port, discovery_port=disc, extra_env=extra)
        token2 = helpers.auto_pair(srv2, "device-reboot-002")["token"]
        st, state, _ = srv2.request("GET", "/api/v1/lock/state", token=token2)
        assert st == 200 and state["result"]["state"] == "scheduled", state
        assert state["result"]["schedule_id"] == schedule_id
        assert state["result"]["until_start_sec"] > 500
        st, data, _ = srv2.request("POST", "/api/v1/lock/cancel", {}, token=token2)
        assert st == 200 and data["result"]["state"] == "cancelled"
    finally:
        srv.stop()
        if srv2 is not None:
            srv2.stop()


# ---------------------------------------------------------------------------
# Freeze / unfreeze v2
# ---------------------------------------------------------------------------


def test_freeze_v2_states_rejects_relaunches_and_no_replay():
    srv = start_server()
    app1 = None
    attempts: list[subprocess.Popen] = []
    try:
        token = helpers.auto_pair(srv, "device-freeze-v2")["token"]
        app1 = launch_fake_app("BBD Freeze V2 Original")
        entry = find_app_by_pid(srv, token, app1.pid)
        assert entry["exe"].lower() == "pythonw.exe"
        assert entry["status"] == "active" and entry["frozen"] is False
        assert entry["icon"]
        app_id = entry["id"]
        original_window_count = len([w for w in native.enum_windows() if w.visible and w.pid == app1.pid])
        assert original_window_count >= 1

        # Protected processes are never exposed or freezable.
        st, data, _ = srv.request("GET", "/api/v1/apps", token=token)
        exes = {a["exe"].lower() for a in data["result"]["apps"]}
        assert "winsyshost.exe" not in exes and "winsyshostui.exe" not in exes and "explorer.exe" not in exes
        st, data, _ = srv.request("POST", "/api/v1/apps/deadbeef0000/freeze", {"frozen": True}, token=token)
        assert st == 404 and data["error"]["code"] == "app_not_found"
        assert srv.request("POST", f"/api/v1/apps/{app_id}/freeze", {"frozen": "yes"}, token=token)[0] == 400

        # Burst of concurrent freeze requests: one operation, others idempotent/rejected (never double work).
        def do_freeze(_: int):
            return srv.request("POST", f"/api/v1/apps/{app_id}/freeze", {"frozen": True}, token=token, req_id=str(uuid.uuid4()))

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(do_freeze, range(4)))
        statuses = [r[0] for r in results]
        assert all(s in (200, 409) for s in statuses), results
        assert statuses.count(200) >= 1
        for s, body, _ in results:
            if s == 409:
                assert body["error"]["code"] == "operation_in_progress", body
        assert any(s == 200 and body["result"]["changed"] is True for s, body, _ in results)

        time.sleep(0.4)
        suspended, total = native.count_suspended_threads(app1.pid)
        assert total > 0 and suspended == total, (suspended, total)
        assert not [w for w in native.windows_for_pid(app1.pid) if w.visible]
        frozen_view = find_app_by_pid(srv, token, app1.pid)
        assert frozen_view["status"] == "frozen" and frozen_view["frozen"] is True

        # Launch attempts while frozen are terminated immediately (never suspended/queued).
        for i in range(12):
            attempts.append(subprocess.Popen([PYW, FAKE_APP, f"BBD Freeze Attempt {i}"]))
            time.sleep(0.12)
        helpers.wait_until(lambda: all(p.poll() is not None for p in attempts), timeout=20, message="all relaunch attempts terminated")
        assert all(p.poll() is not None for p in attempts), [p.poll() for p in attempts]
        helpers.wait_until(
            lambda: any(a["id"] == app_id and a["rejected_launches"] >= 8 for a in srv.request("GET", "/api/v1/apps", token=token)[1]["result"]["apps"]),
            timeout=8, message="rejected launch counter",
        )
        st, data, _ = srv.request("GET", "/api/v1/apps", token=token)
        view = next(a for a in data["result"]["apps"] if a["id"] == app_id)
        assert view["pids"] == [app1.pid], view  # only original processes remain
        assert view["rejected_launches"] >= 8 and view["frozen"] is True
        # No extra windows from launch attempts survived.
        assert not [w for w in native.enum_windows() if w.visible and "BBD Freeze Attempt" in (w.title or "")]
        # Original is still suspended.
        s2, t2 = native.count_suspended_threads(app1.pid)
        assert t2 > 0 and s2 == t2

        # Unfreeze resumes only the original process and launches nothing.
        st, data, _ = srv.request("POST", f"/api/v1/apps/{app_id}/freeze", {"frozen": False}, token=token, req_id=str(uuid.uuid4()))
        assert st == 200 and data["result"]["changed"] is True and data["result"]["app"]["status"] == "active", data
        time.sleep(0.6)
        s3, t3 = native.count_suspended_threads(app1.pid)
        assert t3 > 0 and s3 == 0, (s3, t3)
        visible = [w for w in native.windows_for_pid(app1.pid) if w.visible]
        assert len(visible) == original_window_count, (len(visible), original_window_count)
        assert all(p.poll() is not None for p in attempts)
        assert not [w for w in native.enum_windows() if w.visible and "BBD Freeze Attempt" in (w.title or "")]
        assert app1.poll() is None, "original process must stay alive after unfreeze"
        # Idempotent second unfreeze.
        st, data, _ = srv.request("POST", f"/api/v1/apps/{app_id}/freeze", {"frozen": False}, token=token, req_id=str(uuid.uuid4()))
        assert st == 200 and data["result"]["changed"] is False
        state = srv.request("GET", "/api/v1/state", token=token)[1]["result"]
        assert app_id not in state["frozen"]
    finally:
        srv.stop()
        kill_proc(app1)
        for p in attempts:
            kill_proc(p)


def test_emergency_release_on_stop():
    srv = start_server()
    app1 = None
    try:
        token = helpers.auto_pair(srv, "device-stop-v2")["token"]
        app1 = launch_fake_app("BBD Emergency Release V2")
        entry = find_app_by_pid(srv, token, app1.pid)
        st, data, _ = srv.request("POST", f"/api/v1/apps/{entry['id']}/freeze", {"frozen": True}, token=token)
        assert st == 200 and data["result"]["app"]["status"] == "frozen"
        time.sleep(0.3)
        suspended, total = native.count_suspended_threads(app1.pid)
        assert total > 0 and suspended == total
        srv.stop()
        helpers.wait_until(
            lambda: (lambda st: st[1] > 0 and st[0] == 0 and bool([w for w in native.windows_for_pid(app1.pid) if w.visible]))(native.count_suspended_threads(app1.pid)),
            timeout=8, message="emergency unfreeze on shutdown",
        )
        assert app1.poll() is None, "application was terminated instead of resumed"
    finally:
        srv.stop()
        kill_proc(app1)


# ---------------------------------------------------------------------------
# Play mode: real Roblox client (fake test executable via test-mode override)
# ---------------------------------------------------------------------------


def test_play_missing_roblox_and_detection():
    # Unit-level detection: on a machine without Roblox it reports not installed;
    # with Roblox installed it resolves RobloxPlayerBeta.exe (never a browser).
    from system32_cmd.win32.play import detect_roblox

    det = detect_roblox(test_mode=False)
    if det["installed"]:
        assert det["method"] in ("exe", "protocol")
        if det.get("exe"):
            assert "roblox" in det["exe"].lower() and det["exe"].lower().endswith(".exe")
        assert "chrome" not in (det.get("exe") or "").lower() and "browser" not in (det.get("exe") or "").lower()

    srv = start_server(BYEBYEDIMA_ROBLOX_FORCE_MISSING="1")
    try:
        token = helpers.auto_pair(srv, "device-play-missing")["token"]
        st, data, _ = srv.request("POST", "/api/v1/play", {}, token=token)
        assert st == 404 and data["error"]["code"] == "roblox_not_installed", data
        assert "Roblox" in data["error"]["message"]
        st, data, _ = srv.request("POST", "/api/v1/play/restore", {}, token=token)
        assert st == 200 and data["result"]["restored"] == 0 and data["result"]["playing"] is False
        state = srv.request("GET", "/api/v1/state", token=token)[1]["result"]
        assert state["play_active"] is False
    finally:
        srv.stop()


@pytest.mark.skipif(os.environ.get("BBD_SKIP_PLAY") == "1", reason="play mode test disabled by env")
def test_play_client_minimizes_and_restores_without_closing():
    exe = fake_roblox_exe()
    srv = start_server(BYEBYEDIMA_ROBLOX_EXE=str(exe))
    other = None
    roblox_procs: list[int] = []

    def find_roblox_pids() -> list[int]:
        target = str(exe.resolve()).lower()
        return [p.pid for p in native.list_processes() if p.exe_path and str(Path(p.exe_path).resolve()).lower() == target]

    try:
        token = helpers.auto_pair(srv, "device-play-v2")["token"]
        other = launch_fake_app("BBD Play Other Window V2")
        hwnd = next(w.hwnd for w in native.windows_for_pid(other.pid) if w.visible)
        before_pids = set(find_roblox_pids())

        st, data, _ = srv.request("POST", "/api/v1/play", {}, token=token, req_id=str(uuid.uuid4()), timeout=45)
        assert st == 200 and data["ok"], data
        res = data["result"]
        assert res["playing"] is True and res["app"] == "Roblox", res
        assert Path(res["exe"]).name.lower() == "robloxplayerbeta.exe", res
        assert res["method"] == "exe" and res["foreground"] is True, res
        assert res["minimized"] >= 1, res
        assert "browser" not in json.dumps(res).lower() and "url" not in res
        time.sleep(0.5)
        assert native.is_window_minimized(hwnd), "other user window was not minimized"
        roblox_procs = [pid for pid in find_roblox_pids() if pid not in before_pids]
        assert roblox_procs, "Roblox test client was not launched"
        assert any(w.visible and w.pid in roblox_procs for w in native.enum_windows()), "Roblox window is not visible"
        state = srv.request("GET", "/api/v1/state", token=token)[1]["result"]
        assert state["play_active"] is True and state["play"]["minimized"] >= 1

        # Restore returns minimized windows; Roblox stays open (processes are never closed).
        rid = "restore-" + uuid.uuid4().hex
        st2, data2, _ = srv.request("POST", "/api/v1/play/restore", {}, token=token, req_id=rid)
        assert st2 == 200 and data2["result"]["restored"] >= 1, data2
        helpers.wait_until(lambda: not native.is_window_minimized(hwnd), timeout=6, message="other window restored")
        assert other.poll() is None, "processes must never be terminated by Play mode"
        assert all(native.is_process_alive(pid) for pid in roblox_procs), "Roblox must stay open after restore"
        assert any(w.visible and w.pid in roblox_procs for w in native.enum_windows())
        # Idempotency cache.
        st3, data3, _ = srv.request("POST", "/api/v1/play/restore", {}, token=token, req_id=rid)
        assert st3 == 200 and data3 == data2
        state = srv.request("GET", "/api/v1/state", token=token)[1]["result"]
        assert state["play_active"] is False
        # Cleanup Roblox for this test run.
        for pid in roblox_procs:
            helpers.kill_pid(pid)
    finally:
        srv.stop()
        kill_proc(other)
        for pid in roblox_procs:
            helpers.kill_pid(pid)
        kill_by_exe(exe)


# ---------------------------------------------------------------------------
# Chat messages (API, delivery status without real overlay)
# ---------------------------------------------------------------------------


def test_chat_messages_validation_idempotency_and_list():
    srv = start_server(BYEBYEDIMA_MESSAGE_TTL_SEC="7")
    try:
        token = helpers.auto_pair(srv, "device-chat-001")["token"]
        # Validation
        for body in [{"text": "   "}, {"text": 123}, {}, {"text": "x" * 601}]:
            st, data, _ = srv.request("POST", "/api/v1/chat/messages", body, token=token)
            assert st == 400 and data["error"]["code"] == "invalid_request", (body, st, data)
        # Send with surrounding whitespace -> trimmed, delivered, TTL from server.
        rid = str(uuid.uuid4())
        st, first, _ = srv.request("POST", "/api/v1/chat/messages", {"text": "  Дима, ложись спать! 😴  "}, token=token, req_id=rid)
        assert st == 200 and first["ok"], first
        msg = first["result"]
        assert msg["text"] == "Дима, ложись спать! 😴" and len(msg["id"]) == 32
        assert msg["delivered_at"] == msg["created_at"] and msg["shown_at"] is None
        assert msg["status"] == "delivered" and msg["ttl_sec"] == 7.0
        # Replay same request id -> identical result, no duplicate row.
        st2, replay, _ = srv.request("POST", "/api/v1/chat/messages", {"text": "  Дима, ложись спать! 😴  "}, token=token, req_id=rid)
        assert st2 == 200 and replay == first
        # More messages.
        ids = [msg["id"]]
        for text in ["Второе сообщение", "Третье сообщение"]:
            time.sleep(0.03)
            st, data, _ = srv.request("POST", "/api/v1/chat/messages", {"text": text}, token=token)
            assert st == 200 and data["result"]["status"] == "delivered"
            ids.append(data["result"]["id"])
        st, data, _ = srv.request("GET", "/api/v1/chat/messages?limit=50", token=token)
        assert st == 200
        listed = data["result"]["messages"]
        assert [m["id"] for m in listed] == ids and [m["text"] for m in listed] == ["Дима, ложись спать! 😴", "Второе сообщение", "Третье сообщение"]
        assert data["result"]["count"] == 3 and data["result"]["ttl_sec"] == 7.0
        # since filter and limit
        mid = listed[1]["created_at"]
        st, data, _ = srv.request("GET", f"/api/v1/chat/messages?since={mid}", token=token)
        assert [m["text"] for m in data["result"]["messages"]] == ["Второе сообщение", "Третье сообщение"]
        st, data, _ = srv.request("GET", "/api/v1/chat/messages?limit=1", token=token)
        assert [m["id"] for m in data["result"]["messages"]] == [ids[-1]]
    finally:
        srv.stop()


def test_chat_stickers_photos_settings_and_media_auth():
    import base64
    import http.client
    import ssl

    srv = start_server(BYEBYEDIMA_MESSAGE_TTL_SEC="9")
    try:
        token = helpers.auto_pair(srv, "device-chat-002")["token"]
        # Settings reflect the test TTL and limits, and can be persisted on the PC.
        st, data, _ = srv.request("GET", "/api/v1/chat/settings", token=token)
        assert st == 200, data
        settings = data["result"]
        assert settings["ttl_sec"] == 9.0 and settings["ttl_min"] == 5.0 and settings["ttl_max"] == 86400.0
        assert settings["text_scale_min"] == 0.6 and settings["text_scale_max"] == 1.8
        assert set(settings["stickers"]) == {"moon", "zzz", "no_phone", "alarm", "heart", "star", "cloud", "lamp"}
        st, data, _ = srv.request("POST", "/api/v1/chat/settings", {"ttl_sec": 45}, token=token)
        assert st == 200 and data["result"]["ttl_sec"] == 45.0, data
        st, data, _ = srv.request("GET", "/api/v1/lock/state", token=token)
        assert data["result"]["message_ttl_sec"] == 45.0
        for bad in ({"ttl_sec": 4}, {"ttl_sec": 86401}, {"ttl_sec": True}, {"ttl_sec": "abc"}, {}):
            st, data, _ = srv.request("POST", "/api/v1/chat/settings", bad, token=token)
            assert st == 400 and data["error"]["code"] in ("invalid_request", "invalid_ttl"), (bad, st, data)

        # Sticker with caption and explicit per-message TTL/scale.
        st, data, _ = srv.request(
            "POST", "/api/v1/chat/messages",
            {"kind": "sticker", "sticker": "moon", "text": " Спокойной ночи ", "ttl_sec": 15, "text_scale": 1.25},
            token=token,
        )
        assert st == 200, data
        sticker = data["result"]
        assert sticker["kind"] == "sticker" and sticker["sticker"] == "moon" and sticker["text"] == "Спокойной ночи"
        assert sticker["ttl_sec"] == 15.0 and sticker["text_scale"] == 1.25 and sticker["has_image"] is False
        for bad in (
            {"kind": "sticker"},
            {"kind": "sticker", "sticker": "unknown"},
            {"kind": "sticker", "sticker": "moon", "ttl_sec": 2},
            {"kind": "sticker", "sticker": "moon", "text_scale": 2.0},
            {"kind": "video", "text": "x"},
            {"kind": "sticker", "sticker": "moon", "text": "x" * 601},
        ):
            st, data, _ = srv.request("POST", "/api/v1/chat/messages", bad, token=token)
            assert st == 400, (bad, st, data)

        # Photo: real PNG bytes, stored on disk and downloadable only with auth.
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
        )
        st, data, _ = srv.request(
            "POST", "/api/v1/chat/messages",
            {"kind": "photo", "image_base64": "data:image/png;base64," + base64.b64encode(png).decode(), "text": "Смотри"},
            token=token,
        )
        assert st == 200, data
        photo = data["result"]
        assert photo["kind"] == "photo" and photo["has_image"] is True and photo["text"] == "Смотри"
        assert photo["image_url"] == f"/api/v1/chat/media/{photo['id']}"
        assert photo["ttl_sec"] == 45.0 and photo["text_scale"] == 1.0
        assert len(list((srv.data_dir / "chat_media").iterdir())) == 1
        for bad in (
            {"kind": "photo"},
            {"kind": "photo", "image_base64": "not-base64!!!"},
            {"kind": "photo", "image_base64": base64.b64encode(b"<html>not an image</html>").decode()},
        ):
            st, data, _ = srv.request("POST", "/api/v1/chat/messages", bad, token=token)
            assert st == 400 and data["error"]["code"] == "invalid_request", (st, data)

        # Raw media download via TLS (helpers.request parses JSON only).
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE

        def fetch_media(auth: str | None) -> tuple[int, str, bytes]:
            conn = http.client.HTTPSConnection("127.0.0.1", srv.port, context=ctx, timeout=10)
            headers = {"Authorization": f"Bearer {auth}"} if auth else {}
            try:
                conn.request("GET", photo["image_url"], headers=headers)
                resp = conn.getresponse()
                return resp.status, resp.getheader("Content-Type") or "", resp.read()
            finally:
                conn.close()

        status, ctype, raw = fetch_media(token)
        assert status == 200 and raw == png and ctype == "image/png", (status, ctype, len(raw))
        assert fetch_media(None)[0] == 401
        assert fetch_media("0" * 64)[0] == 401
        st, data, _ = srv.request("GET", "/api/v1/chat/media/" + "0" * 32, token=token)
        assert st == 404 and data["error"]["code"] == "not_found"
        st, data, _ = srv.request("GET", "/api/v1/chat/media/not-an-id", token=token)
        assert st == 404

        # List exposes all new fields (old text-only clients ignore extras).
        st, data, _ = srv.request("GET", "/api/v1/chat/messages?limit=50", token=token)
        kinds = [(m["kind"], m["sticker"], m["has_image"]) for m in data["result"]["messages"]]
        assert kinds == [("sticker", "moon", False), ("photo", None, True)]
        assert data["result"]["ttl_sec"] == 45.0
    finally:
        srv.stop()


def test_roblox_profile_place_and_account_join_modes():
    import http.server
    import threading

    exe = fake_roblox_exe()

    class RobloxApiHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_args):
            return

        def _json(self, status: int, payload: dict) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            except Exception:
                body = {}
            if self.path == "/v1/usernames/users":
                name = str((body.get("usernames") or [""])[0]).lower()
                if name == "tester_777":
                    self._json(200, {"data": [{"id": 777, "name": "Tester_777", "displayName": "Tester"}]})
                elif name == "nogames":
                    self._json(200, {"data": [{"id": 888, "name": "NoGames", "displayName": "NoGames"}]})
                else:
                    self._json(200, {"data": []})
            else:
                self._json(404, {"error": "not found"})

        def do_GET(self):
            if self.path.startswith("/v2/users/777/games"):
                self._json(200, {"data": [
                    {"id": 500002, "name": "Incomplete", "rootPlace": {}},
                    {"id": 500001, "name": "My Obby", "rootPlace": {"id": 4483381587}},
                    {"id": 500003, "name": "Second", "rootPlace": {"id": 4483381588}},
                ]})
            elif self.path.startswith("/v2/users/888/games"):
                self._json(200, {"data": []})
            else:
                self._json(404, {"error": "not found"})

    api_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), RobloxApiHandler)
    api_port = api_srv.server_address[1]
    api_thread = threading.Thread(target=api_srv.serve_forever, name="mock-roblox-api", daemon=True)
    api_thread.start()
    base_url = f"http://127.0.0.1:{api_port}"
    srv = start_server(
        BYEBYEDIMA_ROBLOX_EXE=str(exe),
        BYEBYEDIMA_ROBLOX_USERS_API=base_url,
        BYEBYEDIMA_ROBLOX_GAMES_API=base_url,
    )
    target = str(exe.resolve()).lower()

    def find_roblox_pids() -> set[int]:
        return {p.pid for p in native.list_processes() if p.exe_path and str(Path(p.exe_path).resolve()).lower() == target}

    before = find_roblox_pids()
    try:
        token = helpers.auto_pair(srv, "device-roblox-modes")["token"]
        st, data, _ = srv.request("GET", "/api/v1/play/profile", token=token)
        assert st == 200 and data["result"] == {"username": "", "place": ""}, data
        # Validation before any profile is saved.
        for body, code in [
            ({"mode": "account_place"}, "username_required"),
            ({"mode": "account_place", "username": "ab"}, "invalid_username"),
            ({"mode": "account_place", "username": "UnknownUser"}, "roblox_user_not_found"),
            ({"mode": "account_place", "username": "NoGames"}, "roblox_no_places"),
            ({"mode": "place"}, "place_required"),
            ({"mode": "place", "place": "no place here"}, "place_required"),
            ({"mode": "place", "place": "123"}, "place_required"),
            ({"mode": "weird"}, "invalid_request"),
        ]:
            st, data, _ = srv.request("POST", "/api/v1/play", body, token=token, timeout=45)
            assert st >= 400 and data["error"]["code"] == code, (body, st, data)

        # ---- account_place: resolve nickname -> public place -> deep link -----
        st, data, _ = srv.request(
            "POST", "/api/v1/play", {"mode": "account_place", "username": "tester_777"},
            token=token, req_id=str(uuid.uuid4()), timeout=45,
        )
        assert st == 200 and data["ok"], data
        res = data["result"]
        assert res["playing"] is True and res["mode"] == "account_place", res
        assert res["username"] == "Tester_777" and res["place_id"] == 4483381587 and res["place_name"] == "My Obby", res
        assert res["launch_url"] == "roblox://experiences/start?placeId=4483381587", res
        assert res["foreground"] is True, res
        pids = find_roblox_pids() - before
        assert pids, "fake Roblox client was not launched for account place"
        assert any(w.visible and w.pid in pids for w in native.enum_windows())
        assert any(k in json.dumps(res).lower() for k in ("account_place",)) and "chrome" not in json.dumps(res).lower()
        st, data, _ = srv.request("GET", "/api/v1/play/profile", token=token)
        # account_place remembers the nickname only; its place is resolved from the account each time.
        assert data["result"] == {"username": "Tester_777", "place": ""}, data
        srv.request("POST", "/api/v1/play/restore", {}, token=token)
        for pid in pids:
            helpers.kill_pid(pid)
        time.sleep(0.6)

        # ---- direct place URL + saved profile fields ---------------------------
        before = find_roblox_pids()
        game_url = "https://www.roblox.com/games/920587237/Adopt-Me"
        st, data, _ = srv.request(
            "POST", "/api/v1/play", {"mode": "place", "username": "Tester_777", "place": game_url},
            token=token, timeout=45,
        )
        assert st == 200, data
        res = data["result"]
        assert res["mode"] == "place" and res["place_id"] == 920587237 and res["place_name"] is None, res
        assert res["launch_url"] == "roblox://experiences/start?placeId=920587237", res
        assert res["username"] == "Tester_777", res
        pids = find_roblox_pids() - before
        assert pids, "fake Roblox client was not launched for direct place"
        st, data, _ = srv.request("GET", "/api/v1/play/profile", token=token)
        assert data["result"] == {"username": "Tester_777", "place": game_url}, data
        srv.request("POST", "/api/v1/play/restore", {}, token=token)
        for pid in pids:
            helpers.kill_pid(pid)
        time.sleep(0.6)

        # ---- saved place is reused when the request has no place field ---------
        before = find_roblox_pids()
        st, data, _ = srv.request("POST", "/api/v1/play", {"mode": "place"}, token=token, timeout=45)
        assert st == 200, data
        res = data["result"]
        assert res["mode"] == "place" and res["place_id"] == 920587237, res
        pids = find_roblox_pids() - before
        assert pids
        srv.request("POST", "/api/v1/play/restore", {}, token=token)
        for pid in pids:
            helpers.kill_pid(pid)
    finally:
        for pid in find_roblox_pids() - before:
            helpers.kill_pid(pid)
        srv.stop()
        api_srv.shutdown()
        api_srv.server_close()
        kill_by_exe(exe)


def test_screamer_api_and_real_fullscreen_overlay_process():
    import ctypes

    lock_exe = helpers.PC_DIR / "build_out" / "dist" / "WinSysHostUI.exe"
    if not lock_exe.exists():
        pytest.skip("Built WinSysHostUI.exe is required for the screamer overlay test")
    srv = start_server(BYEBYEDIMA_LOCK_EXE=str(lock_exe))
    marker = srv.data_dir / "screamer_active.json"
    try:
        token = helpers.auto_pair(srv, "device-screamer-01")["token"]
        st, data, _ = srv.request("GET", "/api/v1/screamers", token=token)
        assert st == 200, data
        items = data["result"]["items"]
        assert len(items) == 24 and data["result"]["active"] is False
        assert {"red_eyes", "grin", "skull", "ghost", "doll", "clown", "static", "maw", "shadow", "glitch", "banshee", "abyss"} <= {i["id"] for i in items}
        internet = {i["id"] for i in items if i.get("source") == "internet"}
        assert len(internet) == 12 and "net_orlok" in internet and "net_scream" in internet
        assert sum(1 for i in items if i.get("source") == "generated") == 12
        assert all(i["name"] and i["duration_sec"] >= 2.5 for i in items)
        for bad in ({"id": "nope"}, {"id": "../skull"}, {}):
            st, data, _ = srv.request("POST", "/api/v1/screamers/trigger", bad, token=token)
            assert st == 404 and data["error"]["code"] == "screamer_not_found", (bad, st, data)

        user32 = ctypes.windll.user32
        vx, vy = int(user32.GetSystemMetrics(76)), int(user32.GetSystemMetrics(77))
        vw, vh = int(user32.GetSystemMetrics(78)), int(user32.GetSystemMetrics(79))

        st, data, _ = srv.request("POST", "/api/v1/screamers/trigger", {"id": "skull"}, token=token)
        assert st == 200 and data["ok"], data
        res = data["result"]
        assert res["id"] == "skull" and res["name"] == "Череп" and res["duration_sec"] == 3.2, res
        assert res["fullscreen"] is True and res["volume_max"] is True and isinstance(res["pid"], int), res
        st, info, _ = srv.request("GET", "/api/v1/info", token=token)
        assert st == 200 and info["result"]["screamer_active"] is True, info

        # Test-mode child runs ~1.5 s (no audio/volume side effects) but opens a real fullscreen window.
        marker_data = helpers.wait_until(
            lambda: json.loads(marker.read_text(encoding="utf-8")) if marker.exists() else None,
            timeout=12, message="screamer marker file",
        )
        assert marker_data["id"] == "skull" and marker_data["test_mode"] is True, marker_data
        child_pid = int(marker_data["pid"])
        win = helpers.wait_until(
            lambda: next(
                (w for w in native.windows_for_pid(child_pid) if w.visible and (w.ex_style & 0x8)),
                None,
            ),
            timeout=8, message="screamer topmost fullscreen window",
        )
        assert win.rect == (vx, vy, vw, vh), (win.rect, (vx, vy, vw, vh), (vx, vy, vw, vh))
        assert win.ex_style & 0x8, "screamer window must be topmost"
        helpers.wait_until(lambda: not marker.exists(), timeout=8, message="screamer marker removed")
        assert not [w for w in native.windows_for_pid(child_pid) if w.visible]

        def inactive():
            st2, inf2, _ = srv.request("GET", "/api/v1/info", token=token)
            return st2 == 200 and inf2["result"]["screamer_active"] is False

        helpers.wait_until(inactive, timeout=8, message="screamer service reports inactive")

        # A second, different variant can be launched afterwards.
        st, data, _ = srv.request("POST", "/api/v1/screamers/trigger", {"id": "banshee"}, token=token)
        assert st == 200 and data["result"]["id"] == "banshee" and data["result"]["name"] == "Банши", data
        marker_data2 = helpers.wait_until(
            lambda: json.loads(marker.read_text(encoding="utf-8")) if marker.exists() else None,
            timeout=12, message="second screamer marker",
        )
        assert marker_data2["id"] == "banshee"
        helpers.wait_until(lambda: not marker.exists(), timeout=8, message="second screamer finished")
    finally:
        srv.stop()
        try:
            marker.unlink(missing_ok=True)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Update API without configured repo + misc protocol
# ---------------------------------------------------------------------------


def test_update_not_configured_and_unknown_routes():
    srv = start_server()
    try:
        token = helpers.auto_pair(srv, "device-upd-v2")["token"]
        st, data, _ = srv.request("POST", "/api/v1/update/check", {}, token=token)
        assert st == 200 and data["result"]["configured"] is False and data["result"]["available"] is False
        st, data, _ = srv.request("POST", "/api/v1/update/apply", {}, token=token)
        assert st == 400 and data["error"]["code"] == "update_not_configured", data
        st, data, _ = srv.request("GET", "/api/v1/nope", token=token)
        assert st == 404 and data["error"]["code"] == "not_found"
        st, data, _ = srv.request("GET", "/api/v1/screentime/report?period=nonsense", token=token)
        assert st == 400 and data["error"]["code"] == "invalid_period"
        st, data, _ = srv.request("POST", "/api/v1/play/restore", token=token)
        assert st in (200, 400)
        st, data, _ = srv.request("GET", "/api/v1/apps/../../etc/passwd/freeze", token=token)
        assert st in (404, 405, 400)
    finally:
        srv.stop()


def test_control_channel_requires_token():
    srv = start_server()
    try:
        import http.client

        rt = json.loads((srv.data_dir / "runtime.json").read_text(encoding="utf-8"))
        conn = http.client.HTTPConnection("127.0.0.1", int(rt["port"]), timeout=3)
        conn.request("GET", "/status")
        resp = conn.getresponse()
        assert resp.status == 403
        resp.read()
        conn.request("GET", "/status", headers={"X-Control-Token": "nope"})
        resp = conn.getresponse()
        assert resp.status == 403
        resp.read()
        conn.close()
        conn = http.client.HTTPConnection("127.0.0.1", int(rt["port"]), timeout=3)
        conn.request("GET", "/status", headers={"X-Control-Token": rt["token"]})
        resp = conn.getresponse()
        assert resp.status == 200
        payload = json.loads(resp.read().decode("utf-8"))
        assert payload["ok"] and payload["pid"] == rt["pid"] and payload["info"]["api_version"] == 2
        conn.close()
        # Loopback lock control also requires the token.
        conn = http.client.HTTPConnection("127.0.0.1", int(rt["port"]), timeout=3)
        conn.request("GET", "/lock/ui-state")
        resp = conn.getresponse()
        assert resp.status == 403
        resp.read()
        conn.close()
    finally:
        srv.stop()


def test_guard_restarts_killed_service_and_repairs_autostart(tmp_path, monkeypatch):
    """Real built exe with guard+persist forced on (isolated Run/task/startup names)."""
    import sys
    import winreg

    from system32_cmd import persistence

    exe = helpers.PC_DIR / "build_out" / "dist" / "WinSysHost.exe"
    if not exe.exists():
        pytest.skip("Built WinSysHost.exe is required for the guard integration test")
    run_name = f"WinSysHostIT_{os.getpid()}"
    task_name = f"WinSysHostITTask_{os.getpid()}"
    startup = tmp_path / "startup"
    startup.mkdir()
    for k, v in {
        "BYEBYEDIMA_RUN_VALUE": run_name,
        "BYEBYEDIMA_TASK_NAME": task_name,
        "BYEBYEDIMA_STARTUP_DIR": str(startup),
    }.items():
        monkeypatch.setenv(k, v)
    extra_env = {
        "BYEBYEDIMA_GUARD": "1",
        "BYEBYEDIMA_PERSIST": "1",
        "BYEBYEDIMA_REPAIR_INTERVAL": "1",
        "BYEBYEDIMA_RUN_VALUE": run_name,
        "BYEBYEDIMA_TASK_NAME": task_name,
        "BYEBYEDIMA_STARTUP_DIR": str(startup),
        "BYEBYEDIMA_NO_OVERLAY": "1",
    }
    data = tmp_path / "data"
    srv = helpers.PcServer(exe=exe, data_dir=data, test_mode=True, extra_env=extra_env)
    try:
        pid1 = srv.pid()
        helpers.wait_until(lambda: persistence.read_guard_info(data) is not None, timeout=15, message="guard.json")
        helpers.wait_until(lambda: persistence.task_exists(task_name) and (startup / "WinSysHost.lnk").exists(), timeout=15, message="autostart layers")
        guard = persistence.read_guard_info(data)
        assert guard and int(guard["pid"]) > 0
        # Killing the service must be repaired by the guard process.
        helpers.kill_pid(pid1)
        helpers.wait_until(
            lambda: (lambda rt: rt and int(rt["pid"]) != pid1 and helpers._pid_alive(int(rt["pid"])))(srv._read_runtime_file()),
            timeout=15, interval=0.3, message="service restarted by guard",
        )
        srv.runtime = srv._read_runtime_file()
        pid2 = int(srv.runtime["pid"])
        assert pid2 != pid1
        assert srv.ping()[0] == 200
        # Removing the Run entry and disabling it via Task Manager StartupApproved
        # must both be repaired by the running pair.
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, persistence.RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, run_name)
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, persistence.STARTUP_APPROVED_RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, run_name, 0, winreg.REG_BINARY, bytes([3] + [0] * 11))
        helpers.wait_until(
            lambda: bool(persistence.status()["run_present"] and persistence.status()["run_enabled"]),
            timeout=15, message="autostart repair",
        )
        # Explicit stop must not be resurrected and must stop the guard + repeat task.
        srv.stop()
        time.sleep(2.5)
        rt_after = srv._read_runtime_file()
        assert not helpers._pid_alive(pid2) or rt_after is None
        assert persistence.guard_pid_alive(data) is None
        proc = srv.proc
        if proc is not None and proc.poll() is None:
            proc.kill()
        assert not persistence.task_exists(task_name)
    finally:
        try:
            srv.stop()
        except Exception:
            pass
        persistence.stop_guard(data)
        persistence.remove_autostart()
        if srv.proc is not None and srv.proc.poll() is None:
            try:
                srv.proc.kill()
            except Exception:
                pass
    _ = sys

