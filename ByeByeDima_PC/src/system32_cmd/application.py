"""Application orchestration for WinSysHost v2."""

from __future__ import annotations

import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Optional

from .config import Config, install_dir, is_frozen_exe
from .discovery import DiscoveryResponder
from . import embedded_keys as _embedded_keys
from .lock_manager import LockManager
from .logging_setup import get_logger, setup_logging
from .protocol import ApiError
from .screamer import ScreamerManager, screamer_by_id, screamer_list
from .screentime import build_report
from .security import (
    DeviceStore,
    compute_ping_proof,
    ensure_server_cert,
    short_fingerprint,
    utc_now_iso,
    verify_pair_proof,
)
from .storage import Database
from .updater import (
    CHANNEL_PC,
    UpdateError,
    UpdateSettings,
    check_for_update,
    download_pc_update,
    fetch_latest_release,
    repo_is_configured,
    stage_pc_update,
)
from .version import API_VERSION, APP_NAME, APP_VERSION, AUTO_PAIR_PROTOCOL, LEGACY_UPDATER_EXE, PRODUCT_NAME, UPDATER_EXE
from .win32 import apps as app_discovery
from .win32 import native
from .win32.freezer import FreezeManager
from .win32.play import PlayManager

log = get_logger("app")

UPDATE_PUBLIC_KEY_PEM = _embedded_keys.UPDATE_PUBLIC_KEY_PEM
# Repository baked in at build time via `tools/build.py --repo owner/name` (or BYEBYEDIMA_REPO).
# Existing installs whose config still has the placeholder automatically use this value.
DEFAULT_UPDATE_REPO = getattr(_embedded_keys, "DEFAULT_UPDATE_REPO", "OWNER/ByeByeDima")

DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9_.:\-]{8,64}$")
NONCE_RE = re.compile(r"^[A-Za-z0-9_.\-]{8,128}$")
CHAT_MAX_LEN = 600
CHAT_KINDS = ("text", "sticker", "photo")
CHAT_STICKERS = ("moon", "zzz", "no_phone", "alarm", "heart", "star", "cloud", "lamp")
CHAT_TTL_MIN = 5.0
CHAT_TTL_MAX = 86400.0
CHAT_SCALE_MIN = 0.6
CHAT_SCALE_MAX = 1.8
CHAT_IMAGE_MAX_BYTES = 2_400_000
CHAT_IMAGE_B64_MAX = 3_400_000
CHAT_MEDIA_MAGIC = (
    (b"\xff\xd8\xff", ".jpg", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", ".png", "image/png"),
    (b"RIFF", ".webp", "image/webp"),
)


class Application:
    def __init__(self, config: Config, test_mode: Optional[bool] = None):
        self.config = config
        self.data_dir = Path(config.data_dir)
        self.test_mode = config.test_mode if test_mode is None else test_mode
        self.log = get_logger("app")
        self.db = Database(config.data_path)
        self.devices = DeviceStore(config.devices_path)
        self.freezer = FreezeManager()
        self.lock_manager = LockManager(config, self.db, test_mode=self.test_mode)
        self.play_manager = PlayManager(test_mode=self.test_mode, db=self.db)
        self.screamer_manager = ScreamerManager(
            exe_resolver=self.lock_manager._lock_exe,
            data_dir=self.data_dir,
            test_mode=self.test_mode,
        )
        self.tracker = None  # ScreenTimeTracker, created in start() after logging is ready
        self.cert_der, self.tls_fp = ensure_server_cert(config.cert_path, config.key_path)
        self.pc_name = socket.gethostname() or "Windows PC"
        self.discovery = DiscoveryResponder(
            port=config.discovery_port,
            api_port=config.port,
            pc_id=config.pc_id,
            tls_fp=self.tls_fp,
            name=self.pc_name,
            version=APP_VERSION,
            host=config.discovery_host,
        )
        self._stop_event = threading.Event()
        self._stop_reason = ""
        self._on_stop = None
        self._update_lock = threading.Lock()
        self._update_job: dict[str, Any] = {"state": "idle"}
        self._update_in_progress = False
        self._started_at = time.time()
        self._pair_lock = threading.Lock()
        self._pair_failures: dict[str, deque[float]] = {}
        self._pair_blocked_until: dict[str, float] = {}
        self._shutdown_done = False

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------
    def start(self) -> None:
        from .screentime import ScreenTimeTracker

        self.log.info("Starting %s %s (test_mode=%s)", APP_NAME, APP_VERSION, self.test_mode)
        self.tracker = ScreenTimeTracker(self.db, is_locked=self.lock_manager.is_locked)
        self.tracker.start()
        self.lock_manager.start()
        self.freezer.start()
        self.discovery.start()
        self._cleanup_old_updates()

    def _cleanup_old_updates(self) -> None:
        try:
            cutoff = time.time() - 24 * 3600
            root = self.config.updates_dir
            if not root.exists():
                return
            for child in root.iterdir():
                try:
                    if child.stat().st_mtime < cutoff:
                        if child.is_dir():
                            shutil.rmtree(child, ignore_errors=True)
                        else:
                            child.unlink(missing_ok=True)
                except OSError:
                    pass
        except Exception:
            pass

    def request_stop(self, reason: str = "request") -> None:
        self._stop_reason = reason
        self._stop_event.set()
        cb = self._on_stop
        if cb:
            try:
                cb()
            except Exception:
                pass

    def wait_for_stop(self, timeout: Optional[float] = None) -> bool:
        return self._stop_event.wait(timeout)

    @property
    def stop_event(self) -> threading.Event:
        return self._stop_event

    def on_session_ending(self) -> None:
        """Windows logoff/shutdown: release app restrictions and flush statistics.

        An active ByeByeDima Lock schedule is intentionally NOT cancelled: the lock
        process exits with the session and the schedule is restored on next logon.
        """
        self.log.info("Session ending: releasing restrictions and flushing statistics")
        try:
            self.freezer.unfreeze_all()
        except Exception:
            self.log.exception("freezer release on session end failed")
        try:
            self.play_manager.restore()
        except Exception:
            pass
        try:
            if self.tracker is not None:
                self.tracker.flush()
        except Exception:
            pass

    def shutdown(self) -> None:
        """Release everything and stop worker threads. Safe to call twice."""
        if self._shutdown_done:
            return
        self._shutdown_done = True
        self.log.info("Shutting down (reason=%s)", self._stop_reason or "shutdown")
        try:
            self._stop_event.set()
        except Exception:
            pass
        try:
            self.discovery.stop()
        except Exception as exc:
            self.log.warning("discovery stop: %s", exc)
        try:
            self.lock_manager.shutdown()
        except Exception:
            self.log.exception("lock manager shutdown failed")
        try:
            if self.tracker is not None:
                self.tracker.stop()
        except Exception:
            self.log.exception("screentime tracker stop failed")
        try:
            self.freezer.stop()
            self.freezer.unfreeze_all()
            self.play_manager.restore()
            self.screamer_manager.stop()
        except Exception:
            self.log.exception("Error while releasing restrictions")
        try:
            self.db.close()
        except Exception:
            pass
        self.log.info("Stopped")

    # ------------------------------------------------------------------
    # state / info
    # ------------------------------------------------------------------
    def is_locked(self) -> bool:
        return self.lock_manager.is_locked()

    def info(self) -> dict[str, Any]:
        lock_state = self.lock_manager.get_state()
        return {
            "pc_name": self.pc_name,
            "pc_version": APP_VERSION,
            "pc_id": self.config.pc_id,
            "api_version": API_VERSION,
            "product": PRODUCT_NAME,
            "os": f"Windows {platform.release()}",
            "locked": lock_state.get("state") == "locked",
            "workstation_locked": native.is_workstation_locked(),
            "frozen_count": self.freezer.frozen_count(),
            "play_active": self.play_manager.active,
            "screamer_active": self.screamer_manager.status()["active"],
            "lock_state": lock_state.get("state"),
            "tls_fp": self.tls_fp,
            "tls_fp_short": short_fingerprint(self.tls_fp),
            "test_mode": self.test_mode,
            "started_at": self._started_at,
        }

    def state(self) -> dict[str, Any]:
        return {
            "pc_version": APP_VERSION,
            "api_version": API_VERSION,
            "locked": self.lock_manager.is_locked(),
            "workstation_locked": native.is_workstation_locked(),
            "frozen": sorted(self.freezer.frozen_ids()),
            "play_active": self.play_manager.active,
            "play": self.play_manager.status(),
            "screamer_active": self.screamer_manager.status()["active"],
            "lock": self.lock_manager.get_state(),
            "server_time": time.time(),
        }

    # ------------------------------------------------------------------
    # discovery / automatic pairing (no PC-side confirmation)
    # ------------------------------------------------------------------
    def ping_payload(self, nonce: Optional[str] = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "app": APP_NAME,
            "product": PRODUCT_NAME,
            "api": API_VERSION,
            "version": APP_VERSION,
            "pc_id": self.config.pc_id,
            "name": self.pc_name,
            "auto_pair": True,
            "pair_protocol": AUTO_PAIR_PROTOCOL,
        }
        if nonce is not None:
            if not NONCE_RE.match(nonce):
                raise ApiError("invalid_request", "Некорректный nonce", 400)
            payload["nonce"] = nonce
            payload["proof"] = compute_ping_proof(nonce, self.tls_fp, self.config.pc_id)
        return payload

    def _pair_rate_check(self, ip: str) -> None:
        now = time.monotonic()
        with self._pair_lock:
            until = self._pair_blocked_until.get(ip, 0.0)
            if until > now:
                raise ApiError("pairing_rate_limited", "Слишком много неудачных попыток подключения", 429)
            dq = self._pair_failures.setdefault(ip, deque())
            while dq and now - dq[0] > 600:
                dq.popleft()
            if len(dq) >= 8:
                self._pair_blocked_until[ip] = now + 300
                raise ApiError("pairing_rate_limited", "Слишком много неудачных попыток подключения", 429)

    def _pair_fail(self, ip: str) -> None:
        with self._pair_lock:
            self._pair_failures.setdefault(ip, deque()).append(time.monotonic())

    def _pair_ok(self, ip: str) -> None:
        with self._pair_lock:
            self._pair_failures.pop(ip, None)
            self._pair_blocked_until.pop(ip, None)

    def pair_auto(self, body: dict[str, Any], client_ip: str) -> dict[str, Any]:
        """Automatic pairing: the phone proves knowledge of the shared device-link secret.

        No window or notification is ever shown on the PC.
        """
        self._pair_rate_check(client_ip)
        device_id = str(body.get("device_id") or "")
        device_name = str(body.get("device_name") or "Android")
        nonce = str(body.get("nonce") or "")
        proof = str(body.get("proof") or "").strip().lower()
        if not DEVICE_ID_RE.match(device_id) or len(device_name) > 64 or not NONCE_RE.match(nonce) or len(proof) != 64:
            raise ApiError("invalid_request", "Некорректный запрос автоматического сопряжения", 400)
        if not verify_pair_proof(device_id, self.config.pc_id, self.tls_fp, nonce, proof):
            self._pair_fail(client_ip)
            log.warning("Auto-pair rejected for device %s from %s (invalid device-link proof)", device_id[:8], client_ip)
            raise ApiError("pairing_denied", "Неверный ключ устройства. Установите официальное приложение ByeByeDima", 403)
        self._pair_ok(client_ip)
        clean_name = "".join(ch for ch in device_name if ch.isprintable()).strip()[:64] or "Android"
        token = self.devices.register(device_id, clean_name, client_ip)
        log.info("Auto-paired device %s (%s) from %s", clean_name, device_id[:8], client_ip)
        return {
            "token": token,
            "device_id": device_id,
            "pc_name": self.pc_name,
            "pc_version": APP_VERSION,
            "pc_id": self.config.pc_id,
            "tls_fp": self.tls_fp,
            "api": API_VERSION,
        }

    # ------------------------------------------------------------------
    # applications / freeze
    # ------------------------------------------------------------------
    def list_apps(self, include_icons: bool = True) -> dict[str, Any]:
        try:
            groups = app_discovery.enumerate_app_groups(include_icons=include_icons)
        except Exception:
            self.log.exception("App enumeration failed")
            raise ApiError("enumeration_failed", "Не удалось получить список приложений", 500)
        frozen_records = self.freezer.snapshot()
        by_path: dict[str, Any] = {}
        for rec in frozen_records.values():
            for p in rec.exe_paths:
                by_path[p] = rec
        items: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for g in groups:
            primary = os.path.normcase(os.path.abspath(g.exe_path))
            rec = frozen_records.get(g.id) or by_path.get(primary)
            status, error = self.freezer.status_for(g.id, g.exe_path)
            public = g.to_public(status in ("frozen", "unfreezing"))
            public["status"] = status
            public["state"] = status
            public["error"] = error
            if rec is not None:
                public["frozen_app_id"] = rec.app_id
                public["pids"] = sorted(rec.suspended.keys()) if rec.suspended else []
                public["rejected_launches"] = rec.rejected_launches
                public["frozen"] = status in ("frozen", "unfreezing")
            seen_ids.add(g.id)
            items.append(public)
        # Frozen apps that are not running right now remain listed (launch control active).
        for rec in frozen_records.values():
            if rec.app_id in seen_ids:
                continue
            public = rec.to_public()
            err = self.freezer.get_error(rec.app_id)
            public["error"] = err
            items.append(public)
        items.sort(key=lambda a: (a.get("name") or "").casefold())
        return {"apps": items, "generated_at": utc_now_iso(), "count": len(items)}

    def set_app_frozen(self, app_id: str, frozen: bool) -> dict[str, Any]:
        if not isinstance(frozen, bool):
            raise ApiError("invalid_request", "Поле frozen должно быть true или false", 400)
        if not app_id or len(app_id) > 64:
            raise ApiError("invalid_request", "Некорректный идентификатор приложения", 400)
        if frozen:
            was_frozen = self.freezer.is_frozen(app_id)
            app = self.freezer.freeze(app_id)
            return {"app": app, "changed": not was_frozen}
        changed, rec = self.freezer.unfreeze(app_id)
        if rec is not None:
            public = rec.to_public(state="active")
            public["frozen"] = False
            public["status"] = "active"
            public["state"] = "active"
            public["error"] = None
            public["pids"] = [p for p in public["pids"] if native.is_process_alive(p)]
            return {"app": public, "changed": changed}
        # Idempotent unfreeze of an app that is not frozen (and not busy).
        status, error = self.freezer.status_for(app_id)
        if status == "active" and error is None:
            try:
                for g in app_discovery.enumerate_app_groups(include_icons=False):
                    if g.id == app_id:
                        public = g.to_public(False)
                        public["status"] = "active"
                        public["state"] = "active"
                        public["error"] = None
                        return {"app": public, "changed": False}
            except Exception:
                pass
        raise ApiError("app_not_found", "Приложение не найдено", 404)

    # ------------------------------------------------------------------
    # play (Roblox client)
    # ------------------------------------------------------------------
    def play(self, body: Any = None) -> dict[str, Any]:
        if body is None:
            body = {}
        if not isinstance(body, dict):
            raise ApiError("invalid_request", "Ожидался JSON-объект", 400)
        return self.play_manager.play(
            mode=body.get("mode") or "launch",
            username=body.get("username"),
            place=body.get("place"),
        )

    def play_profile(self) -> dict[str, Any]:
        return self.play_manager.profile()

    def play_restore(self) -> dict[str, Any]:
        return self.play_manager.restore()

    # ------------------------------------------------------------------
    # Screamers (fullscreen scare + max volume)
    # ------------------------------------------------------------------
    def screamers(self) -> dict[str, Any]:
        status = self.screamer_manager.status()
        return {"items": screamer_list(), "active": status["active"], "last": status["last"]}

    def trigger_screamer(self, body: Any) -> dict[str, Any]:
        if not isinstance(body, dict):
            raise ApiError("invalid_request", "Ожидался JSON-объект", 400)
        sid = body.get("id")
        item = screamer_by_id(sid)
        if item is None:
            raise ApiError("screamer_not_found", "Неизвестный скример", 404)
        return self.screamer_manager.trigger(item["id"])

    # ------------------------------------------------------------------
    # ByeByeDima Lock (parental-control sleep mode)
    # ------------------------------------------------------------------
    def lock_state(self) -> dict[str, Any]:
        return self.lock_manager.get_state()

    def lock_schedule(self, body: dict[str, Any]) -> dict[str, Any]:
        if "start_delay_sec" not in body:
            raise ApiError("invalid_request", "Не указано start_delay_sec", 400)
        if "duration_sec" not in body:
            raise ApiError("invalid_request", "Не указано duration_sec", 400)
        return self.lock_manager.schedule(body.get("start_delay_sec"), body.get("duration_sec"), body.get("pin"))

    def lock_cancel(self) -> dict[str, Any]:
        return self.lock_manager.cancel("cancelled_by_phone")

    # ------------------------------------------------------------------
    # Chat (text, stickers, photos, per-message TTL and text scale)
    # ------------------------------------------------------------------
    def _chat_media_dir(self) -> Path:
        d = self.data_dir / "chat_media"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _chat_public(self, row: dict[str, Any]) -> dict[str, Any]:
        shown = row.get("shown_at") is not None
        has_image = bool(row.get("media_file"))
        return {
            "id": row["id"],
            "text": row.get("text") or "",
            "kind": row.get("kind") or "text",
            "sticker": row.get("sticker"),
            "text_scale": float(row.get("text_scale") or 1.0),
            "ttl_sec": float(row.get("ttl_sec") or self.lock_manager.chat_ttl()),
            "has_image": has_image,
            "image_url": f"/api/v1/chat/media/{row['id']}" if has_image else None,
            "created_at": row["created_at"],
            "delivered_at": row.get("delivered_at"),
            "shown_at": row.get("shown_at"),
            "status": "shown" if shown else "delivered",
        }

    def chat_send(self, body: Any) -> dict[str, Any]:
        if not isinstance(body, dict):
            raise ApiError("invalid_request", "Ожидался JSON-объект сообщения", 400)
        kind = str(body.get("kind") or "text").strip().lower()
        if kind not in CHAT_KINDS:
            raise ApiError("invalid_request", "Неизвестный тип сообщения", 400)
        raw_text = body.get("text")
        if raw_text is None:
            text = ""
        elif isinstance(raw_text, str):
            text = raw_text.strip()
        else:
            raise ApiError("invalid_request", "Текст сообщения должен быть строкой", 400)
        if len(text) > CHAT_MAX_LEN:
            raise ApiError("invalid_request", f"Сообщение слишком длинное (максимум {CHAT_MAX_LEN} символов)", 400)
        sticker: Optional[str] = None
        image_bytes: Optional[bytes] = None
        media_ext = ""
        media_mime = ""
        if kind == "text":
            if not text:
                raise ApiError("invalid_request", "Сообщение не может быть пустым", 400)
        elif kind == "sticker":
            sticker = str(body.get("sticker") or "").strip().lower()
            if sticker not in CHAT_STICKERS:
                raise ApiError("invalid_request", "Неизвестный стикер", 400)
        elif kind == "photo":
            raw_b64 = body.get("image_base64")
            if not isinstance(raw_b64, str) or not raw_b64.strip():
                raise ApiError("invalid_request", "Не передано фото", 400)
            raw_b64 = raw_b64.strip()
            if len(raw_b64) > CHAT_IMAGE_B64_MAX:
                raise ApiError("invalid_request", "Фото слишком большое (максимум ~2,4 МБ)", 400)
            if raw_b64.startswith("data:") and "," in raw_b64:
                raw_b64 = raw_b64.split(",", 1)[1]
            import base64 as _b64
            import binascii as _binascii

            try:
                image_bytes = _b64.b64decode(raw_b64, validate=True)
            except (_binascii.Error, ValueError):
                raise ApiError("invalid_request", "Фото повреждено (некорректный base64)", 400)
            if len(image_bytes) < 16 or len(image_bytes) > CHAT_IMAGE_MAX_BYTES:
                raise ApiError("invalid_request", "Фото слишком большое (максимум 2,4 МБ)", 400)
            for magic, ext, mime in CHAT_MEDIA_MAGIC:
                if image_bytes.startswith(magic):
                    media_ext, media_mime = ext, mime
                    break
            if not media_ext:
                raise ApiError("invalid_request", "Поддерживаются фото JPEG, PNG и WebP", 400)

        raw_ttl = body.get("ttl_sec")
        if raw_ttl is None:
            ttl = float(self.lock_manager.chat_ttl())
        else:
            try:
                if isinstance(raw_ttl, bool):
                    raise ValueError
                ttl = float(raw_ttl)
            except (TypeError, ValueError):
                raise ApiError("invalid_request", "Некорректное время исчезновения", 400)
            if not (CHAT_TTL_MIN <= ttl <= CHAT_TTL_MAX):
                raise ApiError("invalid_ttl", "Время исчезновения: от 5 секунд до 24 часов", 400)
        raw_scale = body.get("text_scale", 1.0)
        try:
            if isinstance(raw_scale, bool):
                raise ValueError
            scale = float(raw_scale)
        except (TypeError, ValueError):
            raise ApiError("invalid_request", "Некорректный размер текста", 400)
        if not (CHAT_SCALE_MIN <= scale <= CHAT_SCALE_MAX):
            raise ApiError("invalid_request", "Размер текста: от 60% до 180%", 400)
        scale = round(scale, 2)
        import uuid

        msg_id = uuid.uuid4().hex
        now = time.time()
        media_file: Optional[str] = None
        if image_bytes is not None:
            media_file = f"{msg_id}{media_ext}"
            try:
                target = self._chat_media_dir() / media_file
                tmp = target.with_suffix(target.suffix + ".tmp")
                tmp.write_bytes(image_bytes)
                os.replace(tmp, target)
            except Exception as exc:
                self.log.exception("Could not store chat photo: %s", exc)
                raise ApiError("internal_error", "Не удалось сохранить фото", 500)
        try:
            self.db.chat_add(
                msg_id, text, now, delivered_at=now, device_id="",
                kind=kind, sticker=sticker, media_file=media_file, text_scale=scale, ttl_sec=ttl,
            )
        except Exception:
            if media_file:
                try:
                    (self._chat_media_dir() / media_file).unlink(missing_ok=True)
                except Exception:
                    pass
            raise
        try:
            self.lock_manager.notify_chat_message()
        except Exception:
            self.log.exception("Could not start chat overlay")
        row = self.db.chat_get(msg_id) or {
            "id": msg_id, "text": text, "kind": kind, "sticker": sticker, "media_file": media_file,
            "text_scale": scale, "ttl_sec": ttl, "created_at": now, "delivered_at": now, "shown_at": None,
        }
        return self._chat_public(row)

    def chat_media(self, msg_id: str) -> Optional[tuple[bytes, str]]:
        row = self.db.chat_get(msg_id)
        if not row or not row.get("media_file"):
            return None
        name = str(row["media_file"])
        if "/" in name or "\\" in name or ".." in name:
            return None
        path = self._chat_media_dir() / name
        try:
            data = path.read_bytes()
        except OSError:
            return None
        mime = "image/jpeg"
        lower = name.lower()
        if lower.endswith(".png"):
            mime = "image/png"
        elif lower.endswith(".webp"):
            mime = "image/webp"
        return data, mime

    def chat_list(self, limit: int = 200, since: Optional[float] = None) -> dict[str, Any]:
        rows = self.db.chat_list(limit=limit, since=since)
        messages = [self._chat_public(r) for r in rows]
        return {"messages": messages, "count": len(messages), "server_time": time.time(), "ttl_sec": self.lock_manager.chat_ttl()}

    def chat_settings(self) -> dict[str, Any]:
        return {
            "ttl_sec": self.lock_manager.chat_ttl(),
            "ttl_min": CHAT_TTL_MIN,
            "ttl_max": CHAT_TTL_MAX,
            "text_scale_min": CHAT_SCALE_MIN,
            "text_scale_max": CHAT_SCALE_MAX,
            "stickers": list(CHAT_STICKERS),
        }

    def chat_set_settings(self, body: Any) -> dict[str, Any]:
        if not isinstance(body, dict) or "ttl_sec" not in body:
            raise ApiError("invalid_request", "Не указано время исчезновения", 400)
        raw = body.get("ttl_sec")
        if isinstance(raw, bool):
            raise ApiError("invalid_request", "Некорректное время исчезновения", 400)
        try:
            ttl = float(raw)
        except (TypeError, ValueError):
            raise ApiError("invalid_request", "Некорректное время исчезновения", 400)
        self.lock_manager.set_chat_ttl(ttl)
        return self.chat_settings()

    # ------------------------------------------------------------------
    # Screen time
    # ------------------------------------------------------------------
    def screentime_report(self, period: str, from_ts: Optional[float] = None, to_ts: Optional[float] = None) -> dict[str, Any]:
        return build_report(self.db, period, from_ts, to_ts)

    # ------------------------------------------------------------------
    # updates (unchanged channel logic)
    # ------------------------------------------------------------------
    def update_settings(self) -> UpdateSettings:
        cfg_repo = str(self.config.get("update", "repo", default="OWNER/ByeByeDima")).strip()
        # Builds published from the release script bake in the real repository; keep it
        # as fallback while config.json still contains the placeholder.
        if not repo_is_configured(cfg_repo) and repo_is_configured(DEFAULT_UPDATE_REPO):
            cfg_repo = DEFAULT_UPDATE_REPO
        repo = os.environ.get("BYEBYEDIMA_UPDATE_REPO") or cfg_repo
        api_base = os.environ.get("BYEBYEDIMA_UPDATE_API_BASE") or str(self.config.get("update", "api_base", default="https://api.github.com"))
        return UpdateSettings(repo=repo.strip(), api_base=api_base.strip(), channel=CHANNEL_PC)

    def update_check(self) -> dict[str, Any]:
        settings = self.update_settings()
        try:
            return check_for_update(settings, APP_VERSION)
        except UpdateError as exc:
            raise ApiError(exc.code, exc.message, 502)

    def update_status(self) -> dict[str, Any]:
        with self._update_lock:
            return dict(self._update_job)

    def start_update_apply(self) -> dict[str, Any]:
        settings = self.update_settings()
        if not repo_is_configured(settings.repo):
            raise ApiError("update_not_configured", "Репозиторий обновлений не настроен", 400)
        if not is_frozen_exe():
            raise ApiError("update_not_supported", "Автообновление доступно только в установленной версии", 409)
        with self._update_lock:
            if self._update_in_progress:
                return {"accepted": True, "state": self._update_job.get("state", "downloading")}
            self._update_in_progress = True
            self._update_job = {"state": "checking", "progress": 0, "version": None, "error": None, "code": None, "updated_at": utc_now_iso()}
        threading.Thread(target=self._run_update_job, name="update-job", daemon=True).start()
        return {"accepted": True, "state": "checking"}

    def _set_update_job(self, **kwargs: Any) -> None:
        with self._update_lock:
            self._update_job.update(kwargs)
            self._update_job["updated_at"] = utc_now_iso()

    def _run_update_job(self) -> None:
        settings = self.update_settings()
        try:
            self._set_update_job(state="checking", progress=0)
            check = check_for_update(settings, APP_VERSION)
            if not check.get("configured", True):
                raise UpdateError("update_not_configured", "Репозиторий обновлений не настроен")
            if not check.get("available"):
                raise UpdateError("update_not_available", "Установлена последняя версия")
            release = fetch_latest_release(settings)
            if release is None or release.version != check.get("latest_version"):
                raise UpdateError("update_check_failed", "Не удалось получить данные релиза")
            self._set_update_job(state="downloading", version=release.version, progress=0, notes=release.notes)
            dest_dir = self.config.updates_dir / release.version
            staging = dest_dir / "staging"

            def on_progress(done: int, total: int) -> None:
                pct = int(min(99, done * 100 / max(total, 1)))
                if pct != self._update_job.get("progress"):
                    self._set_update_job(progress=pct)

            zip_path = download_pc_update(settings, release, dest_dir, UPDATE_PUBLIC_KEY_PEM, progress=on_progress)
            self._set_update_job(state="verifying", progress=99)
            stage_pc_update(zip_path, staging)

            install = install_dir()
            updater_src = install / UPDATER_EXE
            if not updater_src.exists():
                updater_src = install / LEGACY_UPDATER_EXE
            if not updater_src.exists():
                raise UpdateError("update_apply_failed", "Не найден компонент обновления WinSysHostUpd.exe")
            updater_copy = self.config.updates_dir / f"winsyshost-upd-{release.version}-{int(time.time())}.exe"
            shutil.copy2(updater_src, updater_copy)

            self._set_update_job(state="installing", progress=100)
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            cmd = [
                str(updater_copy),
                "--pid", str(os.getpid()),
                "--staging", str(staging),
                "--install-dir", str(install),
                "--version", release.version,
                "--old-version", APP_VERSION,
                "--data-dir", str(self.config.data_dir),
            ]
            self.log.info("Launching updater: %s", " ".join(cmd))
            subprocess.Popen(cmd, cwd=str(install), creationflags=flags, close_fds=True)
            threading.Timer(0.4, lambda: self.request_stop("update")).start()
        except UpdateError as exc:
            self.log.error("Update failed [%s]: %s", exc.code, exc.message)
            self._set_update_job(state="failed", error=exc.message, code=exc.code)
            with self._update_lock:
                self._update_in_progress = False
        except Exception as exc:
            self.log.exception("Unexpected update failure")
            self._set_update_job(state="failed", error=f"Внутренняя ошибка обновления: {exc}", code="update_apply_failed")
            with self._update_lock:
                self._update_in_progress = False
