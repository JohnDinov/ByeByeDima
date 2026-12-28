"""Real ByeByeDima Lock UI end-to-end tests (run on the interactive Windows desktop).

Safety: every test releases the lock (PIN / phone cancel / CLI / schedule end /
fail-safe) and the finally block force-restores the taskbar and removes any
leftover System32_cmd_lock.exe process.
"""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import pytest

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import helpers
from system32_cmd.storage import Database
from system32_cmd.win32 import native

MAIN_EXE = helpers.PC_DIR / "build_out" / "dist" / "System32_cmd.exe"
LOCK_EXE = helpers.PC_DIR / "build_out" / "dist" / "System32_cmd_lock.exe"

pytestmark = pytest.mark.skipif(
    os.environ.get("BBD_SKIP_LOCK_UI") == "1" or not MAIN_EXE.exists() or not LOCK_EXE.exists(),
    reason="Built System32_cmd.exe / System32_cmd_lock.exe required for lock UI tests",
)


def _lock_ui_processes() -> list[int]:
    return [p.pid for p in native.list_processes() if p.exe_name.lower() == "system32_cmd_lock.exe"]


def _cleanup_desktop() -> None:
    """Last-resort safety net: never leave the owner locked out of the desktop."""
    for _ in range(5):
        procs = _lock_ui_processes()
        if not procs:
            break
        for pid in procs:
            try:
                native.terminate_process(pid)
            except Exception:
                pass
        time.sleep(0.25)
    try:
        native.set_taskbar_visible(True)
    except Exception:
        pass


def _start_lock_server(extra_env: dict | None = None) -> helpers.PcServer:
    env = {
        "BYEBYEDIMA_LOCK_EXE": str(LOCK_EXE),
        "BYEBYEDIMA_MESSAGE_TTL_SEC": "12",
        "BYEBYEDIMA_NO_OVERLAY": "1",
    }
    if extra_env:
        env.update(extra_env)
    return helpers.PcServer(exe=MAIN_EXE, test_mode=True, extra_env=env)


def _read_ui(srv: helpers.PcServer) -> dict | None:
    try:
        return json.loads((srv.data_dir / "lock" / "ui_runtime.json").read_text(encoding="utf-8"))
    except Exception:
        return None


def _wait_lock_ui(srv: helpers.PcServer, since: float, timeout: float = 35.0) -> dict:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        ui = _read_ui(srv)
        if ui and ui.get("started_at", 0) >= since - 1.5 and ui.get("connected") and ui.get("locked") and ui.get("keypad"):
            if time.time() - float(ui.get("updated_at", 0)) < 2.5:
                return ui
        last = ui
        time.sleep(0.25)
    raise AssertionError(f"Lock UI did not become ready; runtime={last}; log:\n{srv.read_log()[-2500:]}")


def _wait_lock_exit(pid: int, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not helpers._pid_alive(pid):
            return
        time.sleep(0.2)
    raise AssertionError(f"Lock UI pid {pid} is still alive")


def _wait_state(srv: helpers.PcServer, token: str, predicate, timeout: float = 15.0) -> dict:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        st, data, _ = srv.request("GET", "/api/v1/lock/state", token=token)
        assert st == 200, data
        last = data["result"]
        if predicate(last):
            return last
        time.sleep(0.3)
    raise AssertionError(f"Lock state condition not met; last={last}")


def _click(x: float, y: float, pause: float = 0.45) -> None:
    native.user32.SetCursorPos(int(x), int(y))
    time.sleep(0.1)
    native.user32.mouse_event(0x0002, 0, 0, 0, None)
    time.sleep(0.07)
    native.user32.mouse_event(0x0004, 0, 0, 0, None)
    time.sleep(pause)


def _click_keys(keypad: dict, keys: list[str], pause: float = 0.35) -> None:
    for k in keys:
        _click(*keypad[k], pause=pause)


def _visible_lock_windows(pid: int) -> list:
    return [w for w in native.windows_for_pid(pid) if w.visible and (w.title or "")]


def _overlap(a: dict, b: dict) -> int:
    x1 = max(a["x"], b["x"])
    y1 = max(a["y"], b["y"])
    x2 = min(a["x"] + a["w"], b["x"] + b["w"])
    y2 = min(a["y"] + a["h"], b["y"] + b["h"])
    return max(0, x2 - x1) * max(0, y2 - y1)


def _send_key_alt_tab() -> None:
    u = ctypes.WinDLL("user32")
    u.keybd_event(0x12, 0, 0, None)  # Alt down
    u.keybd_event(0x09, 0, 0, None)  # Tab down
    u.keybd_event(0x09, 0, 2, None)  # Tab up
    u.keybd_event(0x12, 0, 2, None)  # Alt up


def test_lock_ui_schedule_chat_pin_and_clean_exit():
    srv = _start_lock_server()
    try:
        pair = helpers.auto_pair(srv, "device-lock-ui-01")
        token = pair["token"]
        assert native.is_taskbar_visible() is True
        since = time.time()
        st, data, _ = srv.request(
            "POST", "/api/v1/lock/schedule",
            {"start_delay_sec": 1, "duration_sec": 90, "pin": "1234"},
            token=token, req_id=str(uuid.uuid4()),
        )
        assert st == 200 and data["result"]["state"] == "scheduled", data
        st = _wait_state(srv, token, lambda s: s["state"] == "locked", timeout=8)
        assert st["locked"] is True
        ui = _wait_lock_ui(srv, since)
        pid = int(ui["pid"])
        try:
            screen = ui["screen"]
            vx, vy, vw, vh = screen["vx"], screen["vy"], screen["vw"], screen["vh"]
            windows = _visible_lock_windows(pid)
            assert windows, "no visible lock window"
            win = windows[0]
            left, top, right, bottom = win.rect
            assert (left, top, right - left, bottom - top) == (vx, vy, vw, vh), (win.rect, screen)
            assert win.ex_style & 0x8, "lock window is not topmost"
            assert win.ex_style & 0x80, "lock window should be a tool window (hidden from Alt+Tab/taskbar)"
            assert "ByeByeDima Lock" in (win.title or "")
            helpers.wait_until(lambda: not native.is_taskbar_visible(), timeout=4, message="taskbar hidden")
            helpers.wait_until(lambda: native.window_pid(native.foreground_window()) == pid, timeout=5, message="lock window foreground")

            # ---- Chat: 8 messages, all shown, no overlaps, keypad stays clear ----
            texts = [f"Сообщение {i}: Дима, ложись спать" for i in range(1, 9)]
            for text in texts:
                st, m, _ = srv.request("POST", "/api/v1/chat/messages", {"text": text}, token=token)
                assert st == 200 and m["result"]["status"] == "delivered", m
            expected_ids = set()
            deadline = time.monotonic() + 12
            ui_mid = None
            while time.monotonic() < deadline:
                ui_mid = _read_ui(srv)
                if ui_mid and len(ui_mid.get("active_messages", [])) >= 8:
                    break
                time.sleep(0.25)
            assert ui_mid and len(ui_mid.get("active_messages", [])) >= 8, ui_mid and ui_mid.get("active_messages")
            active_msgs = ui_mid["active_messages"]
            keypad = ui_mid["keypad"]
            assert all(k in keypad for k in ("0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "OK"))
            for a in active_msgs:
                assert a["w"] > 100 and a["h"] > 40 and a["ttl"] > 0, a
                assert a["x"] >= vx and a["y"] >= vy and a["x"] + a["w"] <= vx + vw and a["y"] + a["h"] <= vy + vh, a
                for key, center in keypad.items():
                    cx, cy = center
                    assert not (a["x"] <= cx <= a["x"] + a["w"] and a["y"] <= cy <= a["y"] + a["h"]), (key, center, a)
            for i in range(len(active_msgs)):
                for j in range(i + 1, len(active_msgs)):
                    assert _overlap(active_msgs[i], active_msgs[j]) == 0, (active_msgs[i], active_msgs[j])
            positions = {(m["x"], m["y"]) for m in active_msgs}
            assert len(positions) >= 5, f"positions are not scattered: {positions}"

            # Delivery statuses switch from delivered to shown.
            def all_shown():
                st2, chat, _ = srv.request("GET", "/api/v1/chat/messages?limit=50", token=token)
                msgs = chat["result"]["messages"] if st2 == 200 else []
                return msgs if len(msgs) >= 8 and all(m["status"] == "shown" and m["shown_at"] for m in msgs) else None

            listed = helpers.wait_until(all_shown, timeout=10, message="chat statuses shown")
            assert len(listed) == 8 and all(m["status"] == "shown" for m in listed)

            # ---- Keyboard hook: Alt+Tab is swallowed, focus stays on the lock ----
            before_blocked = int(ui_mid.get("hook_blocked") or 0)
            _send_key_alt_tab()
            time.sleep(0.9)
            ui_after_tab = _read_ui(srv)
            assert ui_after_tab and int(ui_after_tab.get("hook_blocked") or 0) > before_blocked, (before_blocked, ui_after_tab and ui_after_tab.get("hook_blocked"))
            assert native.window_pid(native.foreground_window()) == pid, "Alt+Tab moved focus away from the lock screen"

            # ---- Wrong PIN via on-screen keypad ----
            _click_keys(keypad, ["9", "9", "9", "9", "OK"])
            time.sleep(1.2)
            ui_wrong = _read_ui(srv)
            assert ui_wrong and ui_wrong.get("locked") is True
            assert int(ui_wrong.get("buffer_len") or 0) == 0
            assert "Неверный PIN" in (ui_wrong.get("pin_message") or ""), ui_wrong.get("pin_message")
            assert "4" in (ui_wrong.get("pin_message") or "")
            assert _wait_state(srv, token, lambda s: s["state"] == "locked", timeout=3)["locked"] is True

            # ---- Correct PIN via on-screen keypad unlocks and restores the desktop ----
            _click_keys(keypad, ["1", "2", "3", "4", "OK"])
            final = _wait_state(srv, token, lambda s: s["state"] == "finished", timeout=12)
            assert final["reason"] == "unlocked_pin", final
            _wait_lock_exit(pid, timeout=12)
            helpers.wait_until(lambda: native.is_taskbar_visible(), timeout=6, message="taskbar restored after PIN unlock")
            assert not [w for w in native.windows_for_pid(pid) if w.visible]
        finally:
            _cleanup_desktop()
        st, info, _ = srv.request("GET", "/api/v1/info", token=token)
        assert st == 200 and info["result"]["locked"] is False
    finally:
        srv.stop()
        _cleanup_desktop()


def test_lock_auto_end_phone_cancel_cli_emergency_and_conflict():
    srv = _start_lock_server()
    try:
        token = helpers.auto_pair(srv, "device-lock-ui-02")["token"]
        # ---- 1) Automatic unlock when the finite schedule ends ----
        since = time.time()
        st, data, _ = srv.request("POST", "/api/v1/lock/schedule", {"start_delay_sec": 0, "duration_sec": 8, "pin": "1234"}, token=token)
        assert st == 200 and data["result"]["state"] == "locked", data
        ui = _wait_lock_ui(srv, since, timeout=25)
        pid1 = int(ui["pid"])
        try:
            final = _wait_state(srv, token, lambda s: s["state"] == "finished", timeout=25)
            assert final["reason"] == "finished", final
            _wait_lock_exit(pid1, timeout=12)
            helpers.wait_until(lambda: native.is_taskbar_visible(), timeout=6, message="taskbar restored after schedule end")
        finally:
            _cleanup_desktop()

        # ---- 2) Phone cancel + active-lock conflict ----
        since = time.time()
        st, data, _ = srv.request("POST", "/api/v1/lock/schedule", {"start_delay_sec": 0, "duration_sec": 180, "pin": "4321"}, token=token)
        assert st == 200 and data["result"]["state"] == "locked"
        ui = _wait_lock_ui(srv, since, timeout=25)
        pid2 = int(ui["pid"])
        try:
            # Starting another schedule while locked is rejected.
            st, conflict, _ = srv.request("POST", "/api/v1/lock/schedule", {"start_delay_sec": 0, "duration_sec": 60, "pin": "1111"}, token=token)
            assert st == 409 and conflict["error"]["code"] == "lock_active", conflict
            assert native.is_taskbar_visible() is False
            st, data, _ = srv.request("POST", "/api/v1/lock/cancel", {}, token=token)
            assert st == 200 and data["result"]["state"] == "finished" and data["result"]["reason"] == "cancelled_by_phone", data
            _wait_lock_exit(pid2, timeout=12)
            helpers.wait_until(lambda: native.is_taskbar_visible(), timeout=6, message="taskbar restored after phone cancel")
        finally:
            _cleanup_desktop()

        # ---- 3) Owner CLI emergency unlock (online) ----
        since = time.time()
        st, data, _ = srv.request("POST", "/api/v1/lock/schedule", {"start_delay_sec": 0, "duration_sec": 180, "pin": "4321"}, token=token)
        assert st == 200 and data["result"]["state"] == "locked"
        ui = _wait_lock_ui(srv, since, timeout=25)
        pid3 = int(ui["pid"])
        try:
            env = srv.env()
            res = subprocess.run(
                [str(helpers.VENV_PY), "-X", "utf8", "-m", "system32_cmd", "--emergency-unlock"],
                env=env, capture_output=True, text=True, timeout=20, cwd=str(srv.data_dir),
            )
            assert res.returncode == 0, (res.returncode, res.stdout, res.stderr)
            out = json.loads(res.stdout.strip().splitlines()[-1])
            assert out["ok"] is True and out["mode"] == "service", out
            final = _wait_state(srv, token, lambda s: s["state"] == "finished", timeout=8)
            assert final["reason"] == "emergency_owner", final
            _wait_lock_exit(pid3, timeout=12)
            helpers.wait_until(lambda: native.is_taskbar_visible(), timeout=6, message="taskbar restored after CLI emergency unlock")
        finally:
            _cleanup_desktop()
    finally:
        srv.stop()
        _cleanup_desktop()


def test_lock_failsafe_crash_loop_and_offline_emergency_cli(tmp_path):
    # ---- 1) Crash-looping lock UI -> fail-safe unlock (never permanently locks the owner out) ----
    fake_ui = tmp_path / "fake_lock_ui.exe"
    shutil.copy2(r"C:\Windows\System32\where.exe", fake_ui)
    data_dir = tmp_path / "data"
    srv = helpers.PcServer(
        exe=MAIN_EXE, data_dir=data_dir, test_mode=True,
        extra_env={
            "BYEBYEDIMA_NO_OVERLAY": "1",
            "BYEBYEDIMA_LOCK_EXE": str(fake_ui),
            "BYEBYEDIMA_LOCK_FAILSAFE_RESTARTS": "2",
        },
    )
    try:
        token = helpers.auto_pair(srv, "device-lock-failsafe")["token"]
        st, data, _ = srv.request("POST", "/api/v1/lock/schedule", {"start_delay_sec": 0, "duration_sec": 180, "pin": "1234"}, token=token)
        assert st == 200 and data["result"]["state"] == "locked", data
        final = _wait_state(srv, token, lambda s: s["state"] == "finished", timeout=20)
        assert final["reason"] == "failsafe_unlock", final
        log = (data_dir / "logs" / "system32_cmd.log").read_text(encoding="utf-8", errors="replace")
        assert "restart limit exceeded" in log and "failsafe_unlock" in log
        assert native.is_taskbar_visible() is True
        assert _lock_ui_processes() == []
    finally:
        srv.stop()
        _cleanup_desktop()

    # ---- 2) Offline owner CLI emergency unlock (service not running) ----
    data2 = tmp_path / "offline_data"
    data2.mkdir()
    db = Database(data2 / "data.db")
    db.kv_set("lock_state", {
        "schedule_id": str(uuid.uuid4()),
        "state": "locked",
        "start_at": time.time() - 10,
        "end_at": time.time() + 600,
        "created_at": time.time() - 20,
        "updated_at": time.time() - 10,
        "pin_salt": "00" * 16,
        "pin_hash": "00" * 32,
        "pin_iter": 120000,
        "pin_len": 4,
        "reason": None,
    })
    db.close()
    env = os.environ.copy()
    env.update({"BYEBYEDIMA_DATA_DIR": str(data2), "PYTHONPATH": str(helpers.SRC), "PYTHONIOENCODING": "utf-8"})
    res = subprocess.run(
        [str(helpers.VENV_PY), "-X", "utf8", "-m", "system32_cmd", "--emergency-unlock"],
        env=env, capture_output=True, text=True, timeout=20, cwd=str(data2),
    )
    assert res.returncode == 0, (res.returncode, res.stdout, res.stderr)
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["ok"] is True and out["mode"] == "offline_emergency", out
    db = Database(data2 / "data.db")
    st = db.kv_get("lock_state")
    db.close()
    assert st["state"] == "finished" and st["reason"] == "emergency_owner_offline", st
    assert native.is_taskbar_visible() is True
