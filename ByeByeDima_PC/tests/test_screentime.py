"""Real screen-time tracking integration test (foreground app, simulated input, idle)."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import helpers
from system32_cmd.win32 import native

PYW = r"C:\Users\JONDI\AppData\Local\Programs\Python\Python312\pythonw.exe"
FAKE_APP = str(Path(__file__).resolve().parent / "fake_app.py")


def _tap_input() -> None:
    # Relative mouse movement counts as user input (GetLastInputInfo) without clicking anything.
    native.user32.mouse_event(0x0001, 1, 0, 0, None)
    native.user32.mouse_event(0x0001, -1, 0, 0, None)


def test_screentime_realtime_foreground_idle_and_periods(tmp_path):
    # The test host may receive unrelated input from other processes; in test mode the
    # idle signal can be supplied deterministically through a file. Foreground app
    # detection, state transitions, SQLite persistence, aggregation and reports are real.
    idle_file = tmp_path / "idle_seconds.txt"
    idle_file.write_text("0", encoding="ascii")
    srv = helpers.PcServer(
        extra_env={
            "BYEBYEDIMA_NO_OVERLAY": "1",
            "BYEBYEDIMA_IDLE_THRESHOLD_SEC": "2",
            "BYEBYEDIMA_TEST_IDLE_FILE": str(idle_file),
        }
    )
    app = None
    try:
        token = helpers.auto_pair(srv, "device-screentime-01")["token"]
        app = subprocess.Popen([PYW, FAKE_APP, "BBD ScreenTime Tracked App"])
        deadline = time.monotonic() + 8
        hwnd = 0
        while time.monotonic() < deadline:
            wins = [w for w in native.windows_for_pid(app.pid) if w.visible]
            if wins:
                hwnd = wins[0].hwnd
                break
            time.sleep(0.15)
        assert hwnd, "fake app window did not appear"

        # Bring the fake app to the foreground and keep the user "active" for ~9 seconds.
        foreground_ok = False
        for _ in range(12):
            native.force_foreground(hwnd)
            time.sleep(0.25)
            if native.window_pid(native.foreground_window()) == app.pid:
                foreground_ok = True
                break
        assert foreground_ok, "could not make the fake app foreground for the tracking test"

        start = time.monotonic()
        while time.monotonic() - start < 9.2:
            _tap_input()
            # Keep the fake app in the foreground if some background window tried to steal focus.
            if native.window_pid(native.foreground_window()) != app.pid:
                native.force_foreground(hwnd)
            time.sleep(0.3)

        # Simulate the user being idle for > threshold: the app->idle transition flushes the active segment.
        idle_file.write_text("100", encoding="ascii")
        time.sleep(3.2)
        st, data, _ = srv.request("GET", "/api/v1/screentime/report?period=today", token=token)
        assert st == 200 and data["ok"], data
        rep = data["result"]
        summary = rep["summary"]
        assert summary["app_seconds"] >= 4, summary
        assert summary["active_seconds"] >= summary["app_seconds"] >= 4
        assert summary["total_seconds"] == summary["active_seconds"] + summary["idle_seconds"], summary
        entry = next((a for a in rep["apps"] if a["exe"].lower() == "pythonw.exe"), None)
        assert entry is not None, rep["apps"]
        assert entry["seconds"] >= 4 and entry["percent"] > 0 and entry["launches"] >= 1, entry
        assert summary["top_app"] and summary["top_app"]["id"], summary
        # Charts and comparisons are present.
        charts = rep["charts"]
        assert isinstance(charts["series"], list) and len(charts["series"]) >= 1
        assert len(charts["weekly"]) == 8 and len(charts["monthly"]) == 6 and len(charts["yearly"]) == 5
        assert any(p["total_seconds"] >= 4 for p in charts["series"])
        assert rep["from"] > 0 and rep["to"] > rep["from"]

        # Stop providing input: after the idle threshold (2 s) the tracker must switch to idle.
        idle_start = time.monotonic()
        idle_rep = None
        while time.monotonic() - idle_start < 22:
            time.sleep(1.0)
            st, data, _ = srv.request("GET", "/api/v1/screentime/report?period=today", token=token)
            assert st == 200
            idle_rep = data["result"]
            if idle_rep["summary"]["idle_seconds"] >= 2:
                break
        assert idle_rep is not None and idle_rep["summary"]["idle_seconds"] >= 2, idle_rep and idle_rep["summary"]
        assert idle_rep["summary"]["app_seconds"] >= 4
        # The app entry kept its accumulated foreground time.
        entry2 = next((a for a in idle_rep["apps"] if a["exe"].lower() == "pythonw.exe"), None)
        assert entry2 is not None and entry2["seconds"] >= 4

        # Other periods build from the same local database.
        for period in ("yesterday", "7d", "30d", "this_month", "last_month", "this_year", "last_year", "all"):
            st, data, _ = srv.request("GET", f"/api/v1/screentime/report?period={period}", token=token)
            assert st == 200 and data["result"]["period"] == period, (period, st, data)
            assert "summary" in data["result"] and "apps" in data["result"]
        # Custom period covering today's activity.
        now = time.time()
        st, data, _ = srv.request("GET", f"/api/v1/screentime/report?period=custom&from={now - 3600}&to={now}", token=token)
        assert st == 200 and data["result"]["summary"]["app_seconds"] >= 4
        st, data, _ = srv.request("GET", "/api/v1/screentime/report?period=custom&from=bad&to=1", token=token)
        assert st == 400 and data["error"]["code"] == "invalid_request"
    finally:
        srv.stop()
        if app is not None and app.poll() is None:
            try:
                app.kill()
                app.wait(timeout=5)
            except Exception:
                pass
