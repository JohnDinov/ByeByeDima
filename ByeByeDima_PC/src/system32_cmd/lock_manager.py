"""ByeByeDima Lock — scheduled parental-control lock (v2).

The service owns the schedule and state (persisted in SQLite kv + RECOVERY.txt).
The actual full-screen lock UI runs in a separate process (WinSysHostUI.exe),
which can be restarted if it crashes; the lock survives reboots because an active
schedule inside [start_at, end_at) is detected on service startup.

Exit paths:
  * parent PIN (set by the phone when scheduling) or emergency recovery code
    entered on the lock screen;
  * phone command (paired parent device);
  * schedule end time (always finite);
  * local owner commands: `WinSysHost.exe --emergency-unlock` / `--stop`;
  * fail-safe: if the lock UI crash-loops, the lock is released automatically
    instead of leaving the PC unusable.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Any, Optional

from .config import Config, install_dir
from .logging_setup import get_logger
from .protocol import ApiError
from .security import (
    generate_recovery_code,
    hash_secret,
    normalize_recovery_code,
    utc_now_iso,
    verify_secret,
)
from .storage import Database
from .version import LEGACY_SERVICE_EXE, LEGACY_UI_EXE, SERVICE_EXE, UI_EXE
from .win32 import native

log = get_logger("lock")

MESSAGE_TTL_SEC = 120.0
PIN_RE = re.compile(r"^\d{4,6}$")


def _env_int(name: str, default: int) -> int:
    try:
        v = int(os.environ.get(name, "").strip())
        return v if v > 0 else default
    except ValueError:
        return default


class LockManager:
    def __init__(self, config: Config, db: Database, test_mode: bool = False):
        self.config = config
        self.db = db
        self.test_mode = test_mode
        self.data_dir = config.data_dir
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._state: Optional[dict[str, Any]] = None
        self._lock_proc: Optional[subprocess.Popen] = None
        self._overlay_proc: Optional[subprocess.Popen] = None
        self._reap_thread: Optional[threading.Thread] = None
        self._spawn_times: deque[float] = deque()
        self._fail_count = 0
        self._pin_failures: deque[float] = deque()
        self._pin_blocked_until = 0.0
        stored_ttl = self.db.kv_get("chat_ttl_sec") or MESSAGE_TTL_SEC
        try:
            stored_ttl = float(stored_ttl)
        except (TypeError, ValueError):
            stored_ttl = MESSAGE_TTL_SEC
        self._chat_ttl = max(5.0, min(86400.0, stored_ttl))
        env_ttl = os.environ.get("BYEBYEDIMA_MESSAGE_TTL_SEC", "").strip() if test_mode else ""
        self._test_message_ttl = float(_env_int("BYEBYEDIMA_MESSAGE_TTL_SEC", int(MESSAGE_TTL_SEC))) if env_ttl else self._chat_ttl
        self._failsafe_restarts = _env_int("BYEBYEDIMA_LOCK_FAILSAFE_RESTARTS", 8) if test_mode else 8
        self._ensure_recovery()
        self._load_state()

    # ------------------------------------------------------------------ setup
    def _ensure_recovery(self) -> None:
        rec = self.db.kv_get("recovery")
        if not isinstance(rec, dict) or not rec.get("hash"):
            code = generate_recovery_code()
            salt, digest = hash_secret(normalize_recovery_code(code))
            rec = {"salt": salt, "hash": digest, "iter": 120000, "plain": code, "created_at": time.time()}
            self.db.kv_set("recovery", rec)
        self.recovery_code: str = rec.get("plain") or ""
        self._write_recovery_file()

    def _write_recovery_file(self) -> None:
        try:
            path = self.data_dir / "RECOVERY.txt"
            text = (
                "ByeByeDima — аварийный доступ владельца ПК\n"
                "==========================================\n\n"
                f"Аварийный код: {self.recovery_code}\n\n"
                "Этот код можно ввести на экране блокировки ByeByeDima Lock (клавиатурой)\n"
                "или выполнить в командной строке (в т.ч. из безопасного режима / другой учётной записи):\n"
                f'  "{install_dir() / SERVICE_EXE}" --emergency-unlock\n\n'
                "Также снять блокировку можно PIN-кодом родителя с экрана блокировки\n"
                "или командой с сопряжённого телефона. Блокировка всегда заканчивается\n"
                "автоматически в заданное время. Храните этот файл в недоступном для ребёнка месте.\n"
            )
            path.write_text(text, encoding="utf-8")
        except Exception as exc:
            log.warning("Could not write RECOVERY.txt: %s", exc)

    def load(self) -> None:
        self._load_state()

    def _load_state(self) -> None:
        st = self.db.kv_get("lock_state")
        now = time.time()
        if not isinstance(st, dict) or not st.get("state"):
            self._state = None
            return
        state = st.get("state")
        if state == "scheduled" and now >= float(st.get("end_at", 0)):
            st["state"] = "finished"
            st["reason"] = "finished"
            st["updated_at"] = now
            self.db.kv_set("lock_state", st)
        elif state == "scheduled" and now >= float(st.get("start_at", 0)):
            # The PC was off/restarting when the schedule started: enter lock now.
            st["state"] = "locked"
            st["updated_at"] = now
            self.db.kv_set("lock_state", st)
        elif state == "locked" and now >= float(st.get("end_at", 0)):
            st["state"] = "finished"
            st["reason"] = "finished"
            st["updated_at"] = now
            self.db.kv_set("lock_state", st)
        self._state = st

    # -------------------------------------------------------------- lifecycle
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="lock-scheduler", daemon=True)
        self._thread.start()

    def shutdown(self) -> None:
        """Normal service shutdown: owner-level stop releases any active lock."""
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        with self._lock:
            st = self._state
            if st and st.get("state") in ("scheduled", "locked"):
                log.info("Service shutdown: releasing lock state (%s)", st.get("state"))
                self._finish("service_stop", "finished")
            reaper = self._reap_thread
            overlay = self._overlay_proc
            self._overlay_proc = None
        # Wait for the lock UI outside the state lock so its control-channel polls
        # still get an immediate answer while it exits.
        if reaper is not None and reaper.is_alive():
            reaper.join(timeout=6.0)
        with self._lock:
            if self._reap_thread is reaper:
                self._reap_thread = None
        self._stop_proc(overlay)
        native.set_taskbar_visible(True)

    # ---------------------------------------------------------------- helpers
    def _lock_exe(self) -> Optional[Path]:
        override = os.environ.get("BYEBYEDIMA_LOCK_EXE", "").strip()
        if override and Path(override).exists():
            return Path(override).resolve()
        for name in (UI_EXE, LEGACY_UI_EXE):
            cand = install_dir() / name
            if cand.exists():
                return cand
            dev = install_dir() / "build_out" / "dist" / name
            if dev.exists():
                return dev
        return None

    def _service_exe(self) -> Optional[Path]:
        if getattr(sys, "frozen", False):
            exe = Path(sys.executable).resolve()
            if exe.name.lower() in {SERVICE_EXE.lower(), LEGACY_SERVICE_EXE.lower()}:
                return exe
        for name in (SERVICE_EXE, LEGACY_SERVICE_EXE):
            cand = install_dir() / name
            if cand.exists():
                return cand
            dev = install_dir() / "build_out" / "dist" / name
            if dev.exists():
                return dev
        return None

    def _detached_flags(self) -> int:
        return (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )

    def _spawn(self, exe: Path, mode: str) -> Optional[subprocess.Popen]:
        try:
            env = os.environ.copy()
            if self.test_mode:
                env["BYEBYEDIMA_TEST_MODE"] = "1"
                env["BYEBYEDIMA_MESSAGE_TTL_SEC"] = str(int(self._test_message_ttl))
                env["BYEBYEDIMA_DATA_DIR"] = str(self.data_dir)
            proc = subprocess.Popen(
                [str(exe), "--mode", mode, "--data-dir", str(self.data_dir)],
                env=env,
                cwd=str(self.data_dir),
                creationflags=self._detached_flags(),
                close_fds=True,
            )
            log.info("Started %s (mode=%s, pid=%s)", exe.name, mode, proc.pid)
            return proc
        except Exception as exc:
            log.error("Failed to start %s (%s): %s", exe, mode, exc)
            return None

    @staticmethod
    def _proc_alive(proc: Optional[subprocess.Popen]) -> bool:
        return proc is not None and proc.poll() is None

    @staticmethod
    def _stop_proc(proc: Optional[subprocess.Popen], wait_sec: float = 2.5) -> None:
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.wait(timeout=wait_sec)
        except Exception:
            try:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    # ------------------------------------------------------------------- loop
    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception:
                log.exception("Lock scheduler tick failed")
            self._stop.wait(0.2)

    def _tick(self) -> None:
        now = time.time()
        with self._lock:
            st = self._state
            if st is None:
                state = None
            else:
                state = st.get("state")

            if state == "scheduled":
                if now >= float(st["start_at"]):
                    if now >= float(st["end_at"]):
                        self._finish("finished", "finished")
                    else:
                        st["state"] = "locked"
                        st["updated_at"] = now
                        self.db.kv_set("lock_state", st)
                        log.info("ByeByeDima Lock started (schedule %s, end_at=%s)", st.get("schedule_id"), st.get("end_at"))
                        self._spawn_times.clear()
                        self._ensure_lock_ui_locked(now)
                return

            if state == "locked":
                if now >= float(st["end_at"]):
                    log.info("ByeByeDima Lock schedule ended; unlocking")
                    self._finish("finished", "finished")
                    return
                self._ensure_lock_ui_locked(now)
                return

            # Not scheduled/locked: make sure no lock UI or overlay lingers unexpectedly.
            if self._lock_proc is not None and not self._proc_alive(self._lock_proc):
                self._lock_proc = None
            if self._overlay_proc is not None and not self._proc_alive(self._overlay_proc):
                self._overlay_proc = None

    def _ensure_lock_ui_locked(self, now: float) -> None:
        if self._proc_alive(self._lock_proc):
            return
        if self._lock_proc is not None and not self._proc_alive(self._lock_proc):
            # Lock UI exited unexpectedly while the schedule is still active.
            self._lock_proc = None
            self._fail_count += 1
            self._spawn_times.append(now)
            while self._spawn_times and now - self._spawn_times[0] > 60.0:
                self._spawn_times.popleft()
            if len(self._spawn_times) > self._failsafe_restarts:
                log.critical(
                    "Lock UI restart limit exceeded (%d in 60s): fail-safe unlock to prevent lockout",
                    len(self._spawn_times),
                )
                self._finish("failsafe_unlock", "finished")
                return
            log.warning("Lock UI exited unexpectedly; restarting (%d in window)", len(self._spawn_times))
        exe = self._lock_exe()
        if exe is None:
            log.error("%s not found; cannot start lock UI", UI_EXE)
            return
        # While locked, the messages-only overlay must not run; the lock UI displays chat.
        if self._overlay_proc is not None:
            self._stop_proc(self._overlay_proc, wait_sec=1.0)
            self._overlay_proc = None
        self._lock_proc = self._spawn(exe, "lock")

    # --------------------------------------------------------------- commands
    def _finish(self, reason: str, state: str = "finished") -> None:
        if self._state is not None:
            self._state["state"] = state
            self._state["reason"] = reason
            self._state["updated_at"] = time.time()
            self.db.kv_set("lock_state", self._state)
        proc = self._lock_proc
        self._lock_proc = None
        native.set_taskbar_visible(True)
        log.info("Lock finished: state=%s reason=%s", state, reason)
        if proc is not None:
            # IMPORTANT: never wait for the UI while holding self._lock. The lock UI
            # polls /lock/ui-state to learn that the lock ended; blocking that channel
            # would make it think the service crashed and try to restart it.
            reaper = threading.Thread(target=self._reap_ui, args=(proc,), name="lock-ui-reap", daemon=True)
            self._reap_thread = reaper
            reaper.start()

    def _reap_ui(self, proc: subprocess.Popen) -> None:
        """Give the UI time to exit by itself after seeing the unlocked state, then reap it."""
        try:
            if proc.poll() is None:
                proc.wait(timeout=4.0)
        except Exception:
            try:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=2.0)
            except Exception:
                try:
                    if proc.poll() is None:
                        proc.kill()
                except Exception:
                    pass
        try:
            native.set_taskbar_visible(True)
        except Exception:
            pass

    def schedule(self, start_delay_sec: Any, duration_sec: Any, pin: Any) -> dict:
        try:
            delay = int(start_delay_sec)
            duration = int(duration_sec)
        except Exception:
            raise ApiError("invalid_request", "Некорректные параметры расписания", 400)
        if isinstance(start_delay_sec, bool) or isinstance(duration_sec, bool):
            raise ApiError("invalid_request", "Некорректные параметры расписания", 400)
        if delay < 0 or delay > 7 * 86400:
            raise ApiError("invalid_schedule", "Начало блокировки: от 0 до 7 суток", 400)
        if duration < 5 or duration > 86400:
            raise ApiError("invalid_schedule", "Длительность блокировки: от 5 секунд до 24 часов", 400)
        pin_str = str(pin or "").strip()
        if not PIN_RE.match(pin_str):
            raise ApiError("invalid_pin", "PIN родителя должен состоять из 4–6 цифр", 400)
        now = time.time()
        with self._lock:
            cur = self._state
            if cur and cur.get("state") == "locked":
                raise ApiError("lock_active", "Режим ограничений уже активен — сначала снимите блокировку", 409)
            if cur and cur.get("state") == "scheduled":
                # Replacing a schedule is allowed; stop any obsolete artifacts first.
                pass
            salt, digest = hash_secret(pin_str)
            start_at = now + delay
            end_at = start_at + duration
            rec = {
                "schedule_id": str(uuid.uuid4()),
                "state": "locked" if delay == 0 else "scheduled",
                "start_at": start_at,
                "end_at": end_at,
                "created_at": now,
                "updated_at": now,
                "pin_salt": salt,
                "pin_hash": digest,
                "pin_iter": 120000,
                "pin_len": len(pin_str),
                "reason": None,
            }
            self._state = rec
            self.db.kv_set("lock_state", rec)
            self._spawn_times.clear()
            self._pin_failures.clear()
            self._pin_blocked_until = 0.0
            self._write_recovery_file()
            log.info(
                "Lock scheduled %s: start in %ss, duration %ss (end_at=%s)",
                rec["schedule_id"],
                delay,
                duration,
                int(end_at),
            )
            return self.get_state()

    def cancel(self, reason: str = "cancelled_by_phone") -> dict:
        with self._lock:
            st = self._state
            if not st or st.get("state") not in ("scheduled", "locked"):
                return self.get_state()
            if st.get("state") == "locked":
                self._finish(reason, "finished")
            else:
                st["state"] = "cancelled"
                st["reason"] = reason
                st["updated_at"] = time.time()
                self.db.kv_set("lock_state", st)
                log.info("Scheduled lock cancelled (%s)", reason)
            return self.get_state()

    def emergency_unlock(self) -> dict:
        with self._lock:
            st = self._state
            if st and st.get("state") in ("scheduled", "locked"):
                if st.get("state") == "locked":
                    self._finish("emergency_owner", "finished")
                else:
                    st["state"] = "cancelled"
                    st["reason"] = "emergency_owner"
                    st["updated_at"] = time.time()
                    self.db.kv_set("lock_state", st)
                log.warning("Emergency owner unlock executed")
            return self.get_state()

    def unlock_with_secret(self, secret: str) -> dict:
        """Verify parent PIN or emergency recovery code (used by the lock UI)."""
        now = time.time()
        cleaned = (secret or "").strip()
        with self._lock:
            if self._pin_blocked_until > now:
                wait = int(self._pin_blocked_until - now) + 1
                return {"ok": False, "error": "locked_out", "retry_in": wait}
            st = self._state
            if not st or st.get("state") != "locked":
                return {"ok": True, "unlocked": True}
            ok = False
            matched = ""
            rec = self.db.kv_get("recovery") or {}
            norm = normalize_recovery_code(cleaned)
            if norm and len(norm) >= 8 and rec.get("salt") and rec.get("hash"):
                if verify_secret(norm, rec["salt"], rec["hash"], int(rec.get("iter", 120000))):
                    ok = True
                    matched = "recovery"
            if not ok and PIN_RE.match(cleaned):
                if verify_secret(cleaned, st.get("pin_salt", ""), st.get("pin_hash", ""), int(st.get("pin_iter", 120000))):
                    ok = True
                    matched = "pin"
            if ok:
                self._pin_failures.clear()
                self._pin_blocked_until = 0.0
                log.info("Lock unlocked from lock screen (%s)", matched)
                self._finish(f"unlocked_{matched}", "finished")
                return {"ok": True, "unlocked": True, "method": matched}
            self._pin_failures.append(now)
            while self._pin_failures and now - self._pin_failures[0] > 120.0:
                self._pin_failures.popleft()
            attempts_left = max(0, 5 - len(self._pin_failures))
            if len(self._pin_failures) >= 5:
                self._pin_blocked_until = now + 30.0
                self._pin_failures.clear()
                return {"ok": False, "error": "locked_out", "retry_in": 30}
            return {"ok": False, "error": "wrong_secret", "attempts_left": attempts_left}

    # ------------------------------------------------------------------ chat
    def chat_ttl(self) -> float:
        return float(self._test_message_ttl)

    def set_chat_ttl(self, ttl_sec: float) -> float:
        """Change the default lifetime of chat messages (persisted on the PC)."""
        ttl = float(ttl_sec)
        if not (5.0 <= ttl <= 86400.0):
            raise ApiError("invalid_ttl", "Время исчезновения: от 5 секунд до 24 часов", 400)
        self._chat_ttl = ttl
        self._test_message_ttl = ttl
        self.db.kv_set("chat_ttl_sec", ttl)
        return ttl

    def notify_chat_message(self) -> None:
        """Start the desktop overlay process if not locked; the lock UI picks messages itself."""
        if self.test_mode and os.environ.get("BYEBYEDIMA_NO_OVERLAY", "").strip() == "1":
            return
        with self._lock:
            st = self._state
            if st and st.get("state") == "locked":
                return  # lock UI polls messages
            if self._proc_alive(self._overlay_proc):
                return
            exe = self._lock_exe()
            if exe is None:
                log.debug("Overlay executable not available")
                return
            self._overlay_proc = self._spawn(exe, "messages")

    # ----------------------------------------------------------------- state
    def is_locked(self) -> bool:
        with self._lock:
            return bool(self._state and self._state.get("state") == "locked")

    def get_state(self) -> dict[str, Any]:
        now = time.time()
        with self._lock:
            st = self._state
            if not st:
                return {
                    "state": "idle",
                    "schedule_id": None,
                    "start_at": None,
                    "end_at": None,
                    "until_start_sec": None,
                    "remaining_sec": None,
                    "locked": False,
                    "pin_len": None,
                    "reason": None,
                    "server_time": now,
                    "recovery_available": True,
                    "message_ttl_sec": self.chat_ttl(),
                }
            state = st.get("state", "idle")
            start_at = float(st.get("start_at", 0))
            end_at = float(st.get("end_at", 0))
            return {
                "state": state,
                "schedule_id": st.get("schedule_id"),
                "start_at": start_at,
                "end_at": end_at,
                "created_at": st.get("created_at"),
                "until_start_sec": max(0.0, start_at - now) if state == "scheduled" else 0.0,
                "remaining_sec": max(0.0, end_at - now) if state == "locked" else (max(0.0, end_at - now) if state == "scheduled" else 0.0),
                "locked": state == "locked",
                "pin_len": st.get("pin_len"),
                "reason": st.get("reason"),
                "server_time": now,
                "recovery_available": True,
                "message_ttl_sec": self.chat_ttl(),
            }

    def ui_state(self) -> dict[str, Any]:
        """State for WinSysHostUI.exe (lock UI and messages-only overlay)."""
        now = time.time()
        with self._lock:
            st = self._state
            locked = bool(st and st.get("state") == "locked")
            schedule_id = st.get("schedule_id") if locked else None
            start_at = float(st.get("start_at", 0)) if locked else None
            end_at = float(st.get("end_at", 0)) if locked else None
            pin_len = st.get("pin_len") if locked else None
        candidates = self.db.chat_undisplayed_or_recent(now, ttl=self.chat_ttl())
        media_dir = (self.data_dir / "chat_media").resolve()
        messages = []
        for m in candidates:
            ttl = float(m.get("ttl_sec") or self.chat_ttl())
            media_file = m.get("media_file")
            image_path = None
            if media_file and "/" not in media_file and "\\" not in media_file and ".." not in media_file:
                image_path = str(media_dir / media_file)
            messages.append(
                {
                    "id": m["id"],
                    "text": m.get("text") or "",
                    "kind": m.get("kind") or "text",
                    "sticker": m.get("sticker"),
                    "text_scale": float(m.get("text_scale") or 1.0),
                    "media_file": media_file,
                    "image_path": image_path,
                    "created_at": m["created_at"],
                    "shown_at": m["shown_at"],
                    "ttl_sec": ttl,
                }
            )
        return {
            "locked": locked,
            "schedule_id": schedule_id,
            "start_at": start_at,
            "end_at": end_at,
            "pin_len": pin_len,
            "server_time": now,
            "messages": messages,
            "message_ttl_sec": self.chat_ttl(),
            "state": (st or {}).get("state", "idle") if st else "idle",
        }

    def mark_shown(self, ids: list[str]) -> list[str]:
        marked = self.db.chat_mark_shown([str(i) for i in ids], time.time())
        if marked:
            log.debug("Chat messages shown: %s", marked)
        return marked

    def overlay_alive(self) -> bool:
        return self._proc_alive(self._overlay_proc)

    def lock_alive(self) -> bool:
        return self._proc_alive(self._lock_proc)
