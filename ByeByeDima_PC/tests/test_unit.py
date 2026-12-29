"""Pure unit tests for versioning, signatures, manifests and URL allowlisting."""

from __future__ import annotations

import base64
import json
import re
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from system32_cmd import embedded_keys
from system32_cmd.lock_manager import LockManager
from system32_cmd.protocol import ApiError
from system32_cmd.screentime import ScreenTimeTracker, build_report, resolve_period
from system32_cmd.security import (
    compute_pair_proof,
    compute_ping_proof,
    generate_recovery_code,
    hash_secret,
    is_newer,
    link_secret_bytes,
    load_update_private_key,
    normalize_recovery_code,
    parse_version,
    pem_to_spki_b64,
    sha256_file_hex,
    short_fingerprint,
    sign_file,
    verify_file_signature,
    verify_pair_proof,
    verify_secret,
)
from system32_cmd.storage import Database
from system32_cmd.updater import (
    UpdateError,
    UpdateSettings,
    asset_manifest,
    repo_is_configured,
    url_allowed,
)
from system32_cmd.win32 import native as native_mod

ROOT = Path(__file__).resolve().parents[2]


def test_version_comparison():
    assert parse_version("1.2.3") > parse_version("1.2.2")
    assert parse_version("1.10.0") > parse_version("1.9.9")
    assert parse_version("2.0.0") > parse_version("1.99.99")
    assert parse_version("1.0.0") > parse_version("1.0.0-beta.1")
    assert is_newer("1.0.1", "1.0.0")
    assert not is_newer("1.0.0", "1.0.0")
    assert not is_newer("0.9.9", "1.0.0")
    assert not is_newer("garbage", "1.0.0")


def test_short_fingerprint():
    assert short_fingerprint("a1b2c3d4e5f6") == "A1B2-C3D4"
    assert short_fingerprint("A1:B2:C3:D4") == "A1B2-C3D4"


def test_repo_configured():
    assert repo_is_configured("octocat/ByeByeDima")
    assert not repo_is_configured("OWNER/ByeByeDima")
    assert not repo_is_configured("bad repo")
    assert not repo_is_configured("")


def test_url_allowlist():
    prod = "https://api.github.com"
    assert url_allowed("https://github.com/o/r/releases/download/pc-v1.0.0/x.zip", prod)
    assert url_allowed("https://objects.githubusercontent.com/abc", prod)
    assert not url_allowed("https://evil.example.com/x.zip", prod)
    assert not url_allowed("http://github.com/o/r/x.zip", prod)
    assert not url_allowed("https://github.com.evil.com/x.zip", prod)
    assert not url_allowed("https://user:pass@github.com/x.zip", prod)
    # local mock server only allowed when configured api_base is local
    local = "http://127.0.0.1:8080"
    assert url_allowed("http://127.0.0.1:8080/asset.zip", local)
    assert not url_allowed("http://127.0.0.1:8080/asset.zip", prod)
    assert not url_allowed("http://10.0.0.5/asset.zip", local)


def test_sign_and_verify_file(tmp_path):
    priv = load_update_private_key(ROOT / "keys" / "update_signing_key.pem")
    data = tmp_path / "payload.bin"
    data.write_bytes(b"hello update payload " * 1000)
    sig = sign_file(priv, data)
    pub_pem = (ROOT / "keys" / "update_signing_public.pem").read_text(encoding="ascii")
    assert verify_file_signature(pub_pem, data, sig)
    # Embedded key must match the release public key.
    assert pem_to_spki_b64(embedded_keys.UPDATE_PUBLIC_KEY_PEM) == pem_to_spki_b64(pub_pem)
    # Tampered content fails
    data.write_bytes(b"tampered")
    assert not verify_file_signature(pub_pem, data, sig)
    # Garbage signature fails without raising
    assert not verify_file_signature(pub_pem, data, "!!!notbase64!!!")
    assert not verify_file_signature(pub_pem, data, base64.b64encode(b"x" * 70).decode())


def _valid_manifest(tmp_path):
    priv = load_update_private_key(ROOT / "keys" / "update_signing_key.pem")
    payload = tmp_path / "pkg.zip"
    payload.write_bytes(b"PK fake zip content")
    sig = sign_file(priv, payload)
    return {
        "schema": 1,
        "channel": "pc",
        "version": "1.1.0",
        "assets": {
            "pc": {
                "name": payload.name,
                "url": "https://github.com/o/r/releases/download/pc-v1.1.0/pkg.zip",
                "size": payload.stat().st_size,
                "sha256": sha256_file_hex(payload),
                "sig": sig,
            }
        },
    }


def test_asset_manifest_validation(tmp_path):
    manifest = _valid_manifest(tmp_path)
    asset = asset_manifest(manifest, "pc", "1.1.0")
    assert asset["name"] == "pkg.zip"
    bad = json.loads(json.dumps(manifest))
    bad["channel"] = "mobile"
    with pytest.raises(UpdateError):
        asset_manifest(bad, "pc", "1.1.0")
    bad = json.loads(json.dumps(manifest))
    bad["version"] = "9.9.9"
    with pytest.raises(UpdateError):
        asset_manifest(bad, "pc", "1.1.0")
    bad = json.loads(json.dumps(manifest))
    bad["assets"]["pc"]["sha256"] = "zzz"
    with pytest.raises(UpdateError):
        asset_manifest(bad, "pc", "1.1.0")
    bad = json.loads(json.dumps(manifest))
    bad["assets"]["pc"]["size"] = -5
    with pytest.raises(UpdateError):
        asset_manifest(bad, "pc", "1.1.0")
    bad = json.loads(json.dumps(manifest))
    bad["assets"]["pc"]["sig"] = base64.b64encode(b"short").decode()
    with pytest.raises(UpdateError):
        asset_manifest(bad, "pc", "1.1.0")
    bad = json.loads(json.dumps(manifest))
    bad["schema"] = 2
    with pytest.raises(UpdateError):
        asset_manifest(bad, "pc", "1.1.0")


# ---------------------------------------------------------------------------
# v2: device-link secret, parent PIN / recovery hashing
# ---------------------------------------------------------------------------


def test_link_secret_and_hmac_proofs():
    secret = link_secret_bytes()
    assert len(secret) == 32
    fp = "ab" * 32
    ping = compute_ping_proof("nonce12345", fp, "pc-1")
    assert re.fullmatch(r"[0-9a-f]{64}", ping)
    assert ping == compute_ping_proof("nonce12345", fp.upper(), "pc-1")
    assert ping != compute_ping_proof("nonce54321", fp, "pc-1")
    assert ping != compute_ping_proof("nonce12345", fp, "pc-2")
    pair = compute_pair_proof("device-1", "pc-1", fp, "pnonce12345")
    assert verify_pair_proof("device-1", "pc-1", fp, "pnonce12345", pair)
    assert verify_pair_proof("device-1", "pc-1", fp, "pnonce12345", pair.upper())
    assert not verify_pair_proof("device-2", "pc-1", fp, "pnonce12345", pair)
    assert not verify_pair_proof("device-1", "pc-1", fp, "pnonce12345", "0" * 64)
    assert not verify_pair_proof("device-1", "pc-1", fp, "pnonce12345", "")


def test_pin_hash_and_recovery_code():
    salt, digest = hash_secret("1234")
    assert len(bytes.fromhex(salt)) == 16 and len(bytes.fromhex(digest)) == 32
    assert verify_secret("1234", salt, digest)
    assert not verify_secret("4321", salt, digest)
    salt2, digest2 = hash_secret("1234")
    assert salt2 != salt and digest2 != digest
    code = generate_recovery_code()
    assert re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}", code)
    assert normalize_recovery_code(code.lower().replace("-", " ")) == code.replace("-", "")


# ---------------------------------------------------------------------------
# v2: freezer single-flight guard
# ---------------------------------------------------------------------------


def test_freezer_single_flight_guard():
    from system32_cmd.win32.freezer import FreezeManager, FrozenRecord

    fm = FreezeManager()
    rec = FrozenRecord(
        app_id="demoapp", name="Demo", exe="demo.exe", exe_path="c:\\demo.exe",
        exe_paths={"c:\\demo.exe"}, exe_names={"demo.exe"}, icon_b64=None,
        title="Demo", company="", memory_mb=1, frozen_at="", frozen_epoch=time.time(),
    )
    fm._frozen["demoapp"] = rec
    fm._busy.add("demoapp")
    with pytest.raises(ApiError) as e1:
        fm.unfreeze("demoapp")
    assert e1.value.code == "operation_in_progress" and e1.value.status == 409
    # Freeze of a different app that is already being processed is rejected as well.
    fm._busy.add("otherapp")
    with pytest.raises(ApiError) as e2:
        fm.freeze("otherapp")
    assert e2.value.code == "operation_in_progress" and e2.value.status == 409
    fm._busy.discard("otherapp")
    fm._busy.discard("demoapp")
    rec.suspended.clear()
    changed, released = fm.unfreeze("demoapp")
    assert changed is True and released is rec
    assert "demoapp" not in fm._frozen


# ---------------------------------------------------------------------------
# v2: screen-time classification and aggregation (deterministic)
# ---------------------------------------------------------------------------


def test_screentime_tracker_classification_and_report(tmp_path, monkeypatch):
    db = Database(tmp_path / "data.db")
    db.upsert_app("demoapp", "Demo App", "demo.exe", "C:\\demo.exe", None)
    idle = {"value": 0.0}
    locked = {"value": False}
    fg = {"hwnd": 100}
    monkeypatch.setattr(native_mod, "is_workstation_locked", lambda: locked["value"])
    monkeypatch.setattr(native_mod, "get_idle_seconds", lambda: idle["value"])
    monkeypatch.setattr(native_mod, "foreground_window", lambda: fg["hwnd"])
    monkeypatch.setattr(native_mod, "window_pid", lambda hwnd: 123 if hwnd == 100 else 999)
    monkeypatch.setattr(native_mod, "list_processes", lambda: [])

    tracker = ScreenTimeTracker(db, is_locked=lambda: locked["value"], idle_threshold_sec=60.0)
    tracker._pid_group = {123: "demoapp"}
    tracker._last_scan = 10**12  # skip real app enumeration
    base = 1_700_000_000.0

    tracker._tick(base)            # app
    tracker._tick(base + 10.0)     # app -> flushed 10 s, new start
    idle["value"] = 100.0
    tracker._tick(base + 12.0)     # app 2 s more, switch to idle
    tracker._tick(base + 17.0)     # idle (not flushed yet)
    locked["value"] = True
    tracker._tick(base + 22.0)     # idle 10 s persisted, switch to locked
    locked["value"] = False
    idle["value"] = 0.0
    fg["hwnd"] = 200                # an untracked foreground window -> shell
    tracker._tick(base + 28.0)     # locked 6 s (excluded), switch to shell
    tracker._tick(base + 33.0)     # shell (not flushed yet)
    tracker._tick(base + 41.0)     # shell 13 s flushed
    tracker._seg_kind = None       # prevent stop() from writing a real-time segment
    db.close()

    db = Database(tmp_path / "data.db")
    rep = build_report(db, "custom", from_ts=base, to_ts=base + 41.0, now=base + 1000.0)
    s = rep["summary"]
    assert s["app_seconds"] == 12, s
    assert s["idle_seconds"] == 10, s
    assert s["active_seconds"] == 25, s
    assert s["total_seconds"] == 35, s
    assert s["locked_seconds"] == 6, s
    assert s["top_app"]["id"] == "demoapp" and s["top_app"]["name"] == "Demo App"
    assert rep["apps"][0]["seconds"] == 12 and rep["apps"][0]["percent"] == 100.0
    assert rep["charts"]["weekly"] and len(rep["charts"]["weekly"]) == 8
    assert len(rep["charts"]["monthly"]) == 6
    assert len(rep["charts"]["yearly"]) == 5
    assert isinstance(rep["charts"]["series"], list) and len(rep["charts"]["series"]) >= 1

    # All named periods resolve to sane ranges and reports build.
    now = time.time()
    for period in ("today", "yesterday", "7d", "30d", "this_month", "last_month", "this_year", "last_year"):
        start, end, has_prev = resolve_period(period, now)
        assert end > start >= 0 and has_prev, period
        r = build_report(db, period, now=now)
        assert r["period"] == period and "summary" in r and "apps" in r and "charts" in r
    r_all = build_report(db, "all", now=now)
    assert r_all["summary"]["total_seconds"] >= 0
    db.close()


# ---------------------------------------------------------------------------
# v2: ByeByeDima Lock state machine (without UI process)
# ---------------------------------------------------------------------------


def test_lock_manager_state_machine_unit(tmp_path):
    db = Database(tmp_path / "data.db")
    cfg = SimpleNamespace(data_dir=tmp_path)
    lm = LockManager(cfg, db, test_mode=True)
    try:
        code = lm.recovery_code
        assert re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}", code)
        assert (tmp_path / "RECOVERY.txt").exists()
        assert lm.get_state()["state"] == "idle" and lm.get_state()["locked"] is False

        # Validation
        for args, code_name in [
            ((0, 1, "1234"), "invalid_schedule"),
            ((0, 90000, "1234"), "invalid_schedule"),
            ((-1, 60, "1234"), "invalid_schedule"),
            ((0, 60, "12"), "invalid_pin"),
            ((0, 60, "12ab"), "invalid_pin"),
            (("x", 60, "1234"), "invalid_request"),
        ]:
            with pytest.raises(ApiError) as ei:
                lm.schedule(*args)
            assert ei.value.code == code_name, (args, ei.value.code)

        # Immediate lock, wrong PIN, correct PIN.
        st = lm.schedule(0, 60, "1234")
        assert st["state"] == "locked" and st["locked"] is True and st["pin_len"] == 4
        assert 0 < st["remaining_sec"] <= 60
        wrong = lm.unlock_with_secret("9999")
        assert wrong == {"ok": False, "error": "wrong_secret", "attempts_left": 4}
        empty = lm.unlock_with_secret("")
        assert empty["error"] == "wrong_secret"
        ok = lm.unlock_with_secret("1234")
        assert ok["ok"] is True and ok["method"] == "pin"
        assert lm.get_state()["state"] == "finished" and lm.get_state()["reason"] == "unlocked_pin"
        # Scheduling again works because the lock is finished.

        # Recovery code unlock (normalized input).
        lm.schedule(0, 60, "246810")
        rec = lm.unlock_with_secret(" " + code.lower().replace("-", " ") + " ")
        assert rec["ok"] is True and rec["method"] == "recovery"
        assert lm.get_state()["reason"] == "unlocked_recovery"

        # Five wrong attempts -> temporary lockout.
        lm.schedule(0, 60, "1234")
        for _ in range(4):
            assert lm.unlock_with_secret("0000")["error"] == "wrong_secret"
        blocked = lm.unlock_with_secret("0000")
        assert blocked["error"] == "locked_out" and blocked["retry_in"] >= 1
        assert lm.unlock_with_secret("1234")["error"] == "locked_out"  # even correct PIN is refused
        lm._pin_blocked_until = 0.0
        assert lm.unlock_with_secret("1234")["ok"] is True

        # Scheduled (future) lock + cancel.
        st = lm.schedule(600, 120, "4321")
        assert st["state"] == "scheduled" and abs(st["until_start_sec"] - 600) < 3
        cancelled = lm.cancel("cancelled_by_phone")
        assert cancelled["state"] == "cancelled" and cancelled["locked"] is False
        # Replacing an existing schedule is allowed.
        lm.schedule(600, 120, "4321")
        st2 = lm.schedule(0, 300, "5555")
        assert st2["state"] == "locked" and st2["pin_len"] == 4
        # Emergency unlock.
        em = lm.emergency_unlock()
        assert em["state"] == "finished" and em["reason"] == "emergency_owner"
        assert lm.chat_ttl() == 120.0
    finally:
        db.close()


def test_chat_ttl_persistence_and_storage_migration_unit(tmp_path):
    import sqlite3

    # --- Old v2.0.0 chat_messages schema is migrated in place on open. ---
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE chat_messages (
            id TEXT PRIMARY KEY, text TEXT NOT NULL, created_at REAL NOT NULL,
            delivered_at REAL, shown_at REAL, device_id TEXT
        );
        INSERT INTO chat_messages(id, text, created_at, delivered_at, shown_at, device_id)
        VALUES ('legacy-1', 'Старое сообщение', 1000.0, 1000.0, NULL, '');
        """
    )
    conn.commit()
    conn.close()
    db = Database(db_path)
    try:
        cols = {r["name"] for r in db.query("PRAGMA table_info(chat_messages)")}
        assert {"kind", "sticker", "media_file", "text_scale", "ttl_sec"} <= cols, cols
        row = db.chat_get("legacy-1")
        assert row["text"] == "Старое сообщение" and row["kind"] == "text"
        assert row["text_scale"] == 1.0 and row["ttl_sec"] == 120.0
        # Fresh per-message fields round-trip.
        db.chat_add("m2", "Подпись", 1000.0, 1000.0, "", kind="photo", media_file="m2.jpg", text_scale=1.4, ttl_sec=17.0)
        row2 = db.chat_get("m2")
        assert (row2["kind"], row2["media_file"], row2["text_scale"], row2["ttl_sec"]) == ("photo", "m2.jpg", 1.4, 17.0)

        # Chat TTL default is persisted in kv and validated.
        cfg = SimpleNamespace(data_dir=tmp_path)
        lm = LockManager(cfg, db, test_mode=True)
        assert lm.chat_ttl() == 120.0
        for bad in (4.9, 86400.1, float("nan")):
            with pytest.raises(ApiError) as ei:
                lm.set_chat_ttl(bad)
            assert ei.value.code == "invalid_ttl"
        assert lm.set_chat_ttl(33.0) == 33.0
        assert db.kv_get("chat_ttl_sec") == 33.0
        lm2 = LockManager(cfg, db, test_mode=True)
        assert lm2.chat_ttl() == 33.0 and lm2.get_state()["message_ttl_sec"] == 33.0
        assert lm2.ui_state()["message_ttl_sec"] == 33.0

        # Per-message TTL is honored when selecting undisplayed messages.
        now = time.time()
        db.chat_add("fresh-short", "short", now, now, "", ttl_sec=5.0)
        db.chat_add("old-short", "old", now - 100.0, now - 100.0, "", ttl_sec=5.0)
        db.chat_add("old-long", "long", now - 100.0, now - 100.0, "", ttl_sec=600.0)
        ids = [m["id"] for m in lm2.ui_state()["messages"]]
        assert "fresh-short" in ids and "old-long" in ids and "old-short" not in ids
    finally:
        db.close()


def test_lock_persistence_across_restart_unit(tmp_path):
    db = Database(tmp_path / "data.db")
    cfg = SimpleNamespace(data_dir=tmp_path)
    now = time.time()
    # A scheduled lock whose start time passed while the PC was off must resume as LOCKED.
    db.kv_set("lock_state", {
        "schedule_id": "s1", "state": "scheduled", "start_at": now - 10, "end_at": now + 600,
        "created_at": now - 700, "updated_at": now - 700, "pin_salt": "00" * 16, "pin_hash": "00" * 32,
        "pin_iter": 120000, "pin_len": 4, "reason": None,
    })
    lm = LockManager(cfg, db, test_mode=True)
    st = lm.get_state()
    assert st["state"] == "locked" and st["locked"] is True and st["schedule_id"] == "s1"
    # Expired scheduled lock -> finished on load.
    db.kv_set("lock_state", {
        "schedule_id": "s2", "state": "scheduled", "start_at": now - 100, "end_at": now - 5,
        "created_at": now - 700, "updated_at": now - 700, "pin_salt": "00" * 16, "pin_hash": "00" * 32,
        "pin_iter": 120000, "pin_len": 4, "reason": None,
    })
    lm2 = LockManager(cfg, db, test_mode=True)
    assert lm2.get_state()["state"] == "finished" and lm2.get_state()["reason"] == "finished"
    # Expired active lock -> finished on load.
    db.kv_set("lock_state", {
        "schedule_id": "s3", "state": "locked", "start_at": now - 700, "end_at": now - 1,
        "created_at": now - 800, "updated_at": now - 700, "pin_salt": "00" * 16, "pin_hash": "00" * 32,
        "pin_iter": 120000, "pin_len": 4, "reason": None,
    })
    lm3 = LockManager(cfg, db, test_mode=True)
    assert lm3.get_state()["state"] == "finished"
    # Still-future scheduled lock stays scheduled across restart.
    db.kv_set("lock_state", {
        "schedule_id": "s4", "state": "scheduled", "start_at": now + 600, "end_at": now + 1200,
        "created_at": now, "updated_at": now, "pin_salt": "00" * 16, "pin_hash": "00" * 32,
        "pin_iter": 120000, "pin_len": 4, "reason": None,
    })
    lm4 = LockManager(cfg, db, test_mode=True)
    st4 = lm4.get_state()
    assert st4["state"] == "scheduled" and st4["until_start_sec"] > 500
    db.close()


def test_chat_message_placement_is_non_overlapping_and_avoids_keypad():
    from system32_cmd.lock_ui import MessageManager

    mm = object.__new__(MessageManager)
    mm.vw, mm.vh, mm._pad = 1920, 1080, 30
    mm.active = {}
    keypad_avoid = [(960 - 190, 480, 380, 400)]
    mm.avoid_rects_fn = lambda: keypad_avoid
    placed = []
    for i in range(10):
        w = 660 + (i % 3) * 5
        h = 172
        pos = mm._choose_position(w, h)
        assert pos is not None, f"message {i} deferred despite free screen space"
        x, y = pos
        assert 30 <= x and x + w <= 1890 and 30 <= y and y + h <= 1050, (x, y, w, h)
        # Avoids keypad region.
        assert not (x < 960 + 190 and x + w > 960 - 190 and y < 880 and y + h > 480), (x, y, w, h)
        for px, py, pw, ph in placed:
            assert not (x < px + pw and x + w > px and y < py + ph and y + h > py), ((x, y, w, h), (px, py, pw, ph))
        placed.append((x, y, w, h))
        mm.active[str(i)] = SimpleNamespace(x=x, y=y, w=w, h=h)
    # Anchored columns on both sides of the obstacle: left margin and right of it.
    # (The real lock avoids the PIN panel and title too; this synthetic obstacle checks packing.)
    sides = {("left" if x + w <= 770 - 16 else "right") for x, _, w, _ in placed}
    assert sides == {"left", "right"}, placed
    assert all(x == 30 or x >= 770 + 380 + 16 for x, _, _, _ in placed), placed
    assert len({x for x, _, _, _ in placed}) >= 2
    assert all(y >= 30 for _, y, _, _ in placed)


def test_roblox_place_parsing_profile_and_api_helpers_unit(tmp_path, monkeypatch):
    from system32_cmd.win32 import play as play_mod
    from system32_cmd.win32.play import (
        PlayManager,
        normalize_username,
        parse_place_id,
        place_deeplink,
        validate_username,
    )

    assert parse_place_id(4483381587) == 4483381587
    assert parse_place_id("920587237") == 920587237
    assert parse_place_id("https://www.roblox.com/games/920587237/Adopt-Me") == 920587237
    assert parse_place_id("https://www.roblox.com/games/start?placeId=4483381587") == 4483381587
    assert parse_place_id("roblox://experiences/start?placeId=4483381587") == 4483381587
    assert parse_place_id("roblox://placeId=1818") == 1818
    assert parse_place_id(
        "roblox-player:1+launchmode:play+placelauncherurl:https%3A%2F%2Fassetgame.roblox.com%2Fgame%2FPlaceLauncher.ashx%3Frequest%3DRequestGame%26placeId%3D4483381587%26x%3D1"
    ) == 4483381587
    for bad in (None, "", "nonsense", True, 12, "https://example.com/games/abc"):
        assert parse_place_id(bad) is None, bad
    assert place_deeplink(4483381587) == "roblox://experiences/start?placeId=4483381587"
    assert normalize_username("  @Tester_777 ") == "Tester_777"
    assert validate_username("Tester_777") == "Tester_777"
    for bad_name in ("ab", "x" * 21, "bad-name", "имя"):
        with pytest.raises(ApiError) as ei:
            validate_username(bad_name)
        assert ei.value.code == "invalid_username"

    db = Database(tmp_path / "roblox.db")
    try:
        pm = PlayManager(test_mode=True, db=db)
        assert pm.profile() == {"username": "", "place": ""}
        pm._save_profile(username="Tester_777")
        assert pm.profile() == {"username": "Tester_777", "place": ""}
        pm._save_profile(place="https://www.roblox.com/games/920587237/Adopt-Me")
        assert pm.profile()["username"] == "Tester_777"
        assert pm.profile()["place"].endswith("/Adopt-Me")
    finally:
        db.close()

    # Roblox public API parsing (HTTP layer mocked).
    calls = []

    def fake_http(url, payload=None, timeout=12.0):
        calls.append((url, payload))
        if "usernames/users" in url:
            name = payload["usernames"][0]
            if name == "Tester_777":
                return {"data": [{"id": 777, "name": "Tester_777", "displayName": "Tester"}]}
            if name == "NoGames":
                return {"data": [{"id": 888, "name": "NoGames", "displayName": "NoGames"}]}
            return {"data": []}
        if "/v2/users/777/games" in url:
            assert "accessFilter=Public" in url and "limit=10" in url
            return {"data": [{"id": 500002, "name": "", "rootPlace": {}}, {"id": 500001, "name": "My Obby", "rootPlace": {"id": 4483381587}}]}
        if "/v2/users/888/games" in url:
            return {"data": []}
        raise AssertionError(url)

    monkeypatch.setattr(play_mod, "_http_json", fake_http)
    monkeypatch.delenv("BYEBYEDIMA_ROBLOX_USERS_API", raising=False)
    monkeypatch.delenv("BYEBYEDIMA_ROBLOX_GAMES_API", raising=False)
    assert play_mod.resolve_roblox_account("Tester_777") == {"id": 777, "name": "Tester_777", "display_name": "Tester"}
    assert play_mod.find_account_place(777) == {"place_id": 4483381587, "place_name": "My Obby", "universe_id": 500001}
    with pytest.raises(ApiError) as ei:
        play_mod.resolve_roblox_account("Unknown")
    assert ei.value.code == "roblox_user_not_found"
    with pytest.raises(ApiError) as ei:
        play_mod.find_account_place(888)
    assert ei.value.code == "roblox_no_places"

    def failing_http(url, payload=None, timeout=12.0):
        raise OSError("network down")

    monkeypatch.setattr(play_mod, "_http_json", failing_http)
    with pytest.raises(ApiError) as ei:
        play_mod.resolve_roblox_account("Tester_777")
    assert ei.value.code == "roblox_lookup_failed"
    with pytest.raises(ApiError) as ei:
        play_mod.find_account_place(777)
    assert ei.value.code == "roblox_lookup_failed"


def test_screamer_pack_assets_and_audio_volume_unit():
    import wave

    from PIL import Image

    from system32_cmd.screamer import SCREAMERS, screamer_by_id, screamer_list

    assert len(SCREAMERS) == 24
    ids = [s["id"] for s in SCREAMERS]
    assert len(set(ids)) == 24
    assert sum(1 for s in SCREAMERS if s.get("source") == "generated") == 12
    assert sum(1 for s in SCREAMERS if s.get("source") == "internet") == 12
    assert all(s["id"].startswith("net_") == (s["source"] == "internet") for s in SCREAMERS)
    assert screamer_by_id("skull")["name"] == "Череп"
    assert screamer_by_id("net_orlok")["name"] == "Носферату"
    assert screamer_by_id("../etc") is None and screamer_by_id(None) is None
    assert len(screamer_list()) == 24
    assets = Path(__file__).resolve().parents[1] / "assets" / "screamers"
    res_dir = Path(__file__).resolve().parents[2] / "ByeByeDima_Mobile" / "app" / "src" / "main" / "res" / "drawable-nodpi"
    for s in SCREAMERS:
        img_path = assets / f"{s['id']}.jpg"
        wav_path = assets / f"{s['id']}.wav"
        assert img_path.exists() and wav_path.exists(), s["id"]
        with Image.open(img_path) as im:
            assert im.size == (1024, 1024) and im.mode == "RGB"
        assert (res_dir / f"screamer_{s['id']}.jpg").exists(), s["id"]
        with wave.open(str(wav_path), "rb") as wf:
            assert wf.getnchannels() == 1 and wf.getframerate() == 44100 and wf.getsampwidth() == 2
            assert wf.getnframes() >= 2.5 * 44100, s["id"]
            assert abs(wf.getnframes() / 44100 - float(s["duration_sec"])) <= 0.12, s["id"]
            import array

            raw = wf.readframes(wf.getnframes())
            arr = array.array("h")
            arr.frombytes(raw[: len(raw) // 2 * 2])
            peak = max((abs(v) for v in arr), default=0) / 32768.0
            assert peak >= 0.5, (s["id"], peak)

    # Real Windows master-volume helper: max -> 1.0 -> restore (no sound is played).
    from system32_cmd.win32.audio import MasterVolume

    vol = MasterVolume()
    try:
        if vol.available:
            before_scalar, before_mute = vol.read()
            assert before_scalar is not None
            assert vol.to_max() is True
            during_scalar, during_mute = vol.read()
            assert during_scalar == pytest.approx(1.0, abs=0.02) and during_mute is False
            assert vol.restore() is True
            after_scalar, after_mute = vol.read()
            assert after_scalar == pytest.approx(before_scalar, abs=0.02)
            assert after_mute == before_mute
    finally:
        vol.close()


def test_update_repo_embedded_fallback(monkeypatch):
    from types import SimpleNamespace
    from system32_cmd import application as appmod

    monkeypatch.delenv("BYEBYEDIMA_UPDATE_REPO", raising=False)
    monkeypatch.setattr(appmod, "DEFAULT_UPDATE_REPO", "octocat/ByeByeDima")

    def make_app(cfg_repo: str):
        cfg = SimpleNamespace(get=lambda *a, **k: cfg_repo)
        return SimpleNamespace(config=cfg)

    # Placeholder in config.json -> use repository baked in at build time.
    s = appmod.Application.update_settings(make_app("OWNER/ByeByeDima"))
    assert s.repo == "octocat/ByeByeDima"
    # Explicit real repository in config always wins.
    s2 = appmod.Application.update_settings(make_app("myuser/MyRepo"))
    assert s2.repo == "myuser/MyRepo"
    # Environment override still has the highest priority.
    monkeypatch.setenv("BYEBYEDIMA_UPDATE_REPO", "envuser/EnvRepo")
    s3 = appmod.Application.update_settings(make_app("myuser/MyRepo"))
    assert s3.repo == "envuser/EnvRepo"


def test_legacy_update_package_aliases_and_migration_helpers(tmp_path, monkeypatch):
    import zipfile
    from system32_cmd import migration
    from system32_cmd.updater import PC_PACKAGE_FILES, stage_pc_update
    from system32_cmd.version import LEGACY_PACKAGE_FILES, PACKAGE_FILES

    # Real 2.3.0 ZIPs keep legacy entry names so the 2.2.0 updater can install them;
    # current updaters map them straight to WinSysHost* staging names.
    zip_path = tmp_path / "legacy-names.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        for legacy, canon in zip(LEGACY_PACKAGE_FILES, PC_PACKAGE_FILES):
            zf.writestr(legacy, (canon + "-content").encode())
    staged = stage_pc_update(zip_path, tmp_path / "staging")
    assert set(staged) == set(PACKAGE_FILES)
    for canon in PC_PACKAGE_FILES:
        assert staged[canon].read_bytes() == (canon + "-content").encode()

    # Migration from legacy System32_cmd names/dirs to WinSysHost names/dirs.
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(migration, "update_uninstall_registry", lambda *a, **k: None)
    src_install = tmp_path / "Programs" / "System32_cmd"; src_install.mkdir(parents=True)
    old_data = tmp_path / "System32_cmd"; old_data.mkdir(parents=True)
    (old_data / "config.json").write_text('{"pc_id":"x"}', encoding="utf-8")
    (old_data / "devices.json").write_text("[]", encoding="utf-8")
    (old_data / "runtime.json").write_text('{"pid":1}', encoding="utf-8")
    (old_data / "updates").mkdir(); (old_data / "updates" / "old.bin").write_bytes(b"x")
    (old_data / "logs").mkdir(); (old_data / "logs" / "a.log").write_text("x", encoding="utf-8")
    for legacy, size in zip(LEGACY_PACKAGE_FILES, (120_000, 110_000, 130_000)):
        (src_install / legacy).write_bytes(b"MZ" + b"a" * (size - 2))
    ok = migration.perform_legacy_install_migration(
        src_install, tmp_path / "Programs" / "WinSysHost", src_install / LEGACY_PACKAGE_FILES[0],
        old_data, tmp_path / "WinSysHost", test_mode=True, spawn=False,
    )
    assert ok
    dst = tmp_path / "Programs" / "WinSysHost"
    for canon in PACKAGE_FILES:
        assert (dst / canon).stat().st_size >= 100_000, canon
    new_data = tmp_path / "WinSysHost"
    assert (new_data / "config.json").read_text(encoding="utf-8") == '{"pc_id":"x"}'
    assert (new_data / "devices.json").exists()
    assert not (new_data / "runtime.json").exists()
    assert not (new_data / "updates").exists() and not (new_data / "logs").exists()


def test_persistence_autostart_repair_and_cleanup_unit(tmp_path, monkeypatch):
    import os
    import sys
    import winreg

    from system32_cmd import persistence

    run_name = f"WinSysHostUnit_{os.getpid()}"
    task_name = f"WinSysHostUnitTask_{os.getpid()}"
    startup = tmp_path / "startup"
    monkeypatch.setenv("BYEBYEDIMA_RUN_VALUE", run_name)
    monkeypatch.setenv("BYEBYEDIMA_TASK_NAME", task_name)
    monkeypatch.setenv("BYEBYEDIMA_STARTUP_DIR", str(startup))
    exe = Path(sys.executable)
    try:
        res = persistence.ensure_autostart(exe, data_dir=tmp_path / "data")
        assert res["run"] and res["startup"] and res["task"], res
        cmd = persistence.read_run_value(run_name)
        assert cmd and str(exe.resolve()) in cmd and "--autostart" in cmd
        assert "--data-dir" in cmd and str(tmp_path / "data") in cmd
        assert persistence.task_exists(task_name)
        assert (startup / "WinSysHost.lnk").exists()
        # Simulate Task Manager Startup tab disabling the Run entry.
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, persistence.STARTUP_APPROVED_RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, run_name, 0, winreg.REG_BINARY, bytes([3] + [0] * 11))
        assert not persistence.status()["run_enabled"]
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, persistence.STARTUP_APPROVED_FOLDER_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "WinSysHost.lnk", 0, winreg.REG_BINARY, bytes([3] + [0] * 11))
        persistence.ensure_autostart(exe, data_dir=tmp_path / "data")
        assert persistence.status()["run_enabled"] is True
        assert persistence.status()["run_present"] and persistence.status()["scheduled_task"]
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, persistence.STARTUP_APPROVED_FOLDER_KEY) as k:
            with pytest.raises(FileNotFoundError):
                winreg.QueryValueEx(k, "WinSysHost.lnk")
        persistence.remove_autostart()
        st = persistence.status()
        assert not st["run_present"] and not st["scheduled_task"] and not st["startup_shortcut"]
    finally:
        persistence.remove_autostart()
