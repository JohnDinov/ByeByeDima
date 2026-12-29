"""HTTPS API server and local loopback control server."""

from __future__ import annotations

import hmac
import json
import re
import socket
import ssl
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Optional

from .logging_setup import get_logger
from .protocol import ApiError, IdempotencyCache
from .version import API_VERSION, APP_NAME, APP_VERSION

log = get_logger("api")

REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_.:\-]{1,128}$")
DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9_.:\-]{8,64}$")
APP_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")
MAX_BODY_BYTES = 4 * 1024 * 1024  # chat photos are sent as base64 (<= ~2.4 MB binary)


class SecureThreadingHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer doing the TLS handshake inside each worker thread.

    This prevents a slow or broken client from blocking the accept loop.
    """

    daemon_threads = True
    allow_reuse_address = False
    request_queue_size = 32

    def __init__(self, server_address, handler_class, app, ssl_context: ssl.SSLContext):
        self.app = app
        self.ssl_context = ssl_context
        self.idempotency = IdempotencyCache()
        super().__init__(server_address, handler_class)

    def server_bind(self) -> None:
        # On Windows SO_REUSEADDR allows multiple binds to the same port; use
        # SO_EXCLUSIVEADDRUSE instead so a second instance fails loudly.
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            try:
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            except OSError:
                pass
        super().server_bind()

    def finish_request(self, request, client_address) -> None:
        tls_sock = None
        try:
            request.settimeout(15.0)
            tls_sock = self.ssl_context.wrap_socket(request, server_side=True)
            tls_sock.settimeout(30.0)
        except Exception as exc:
            log.debug("TLS handshake failed from %s: %s", client_address[0] if client_address else "?", exc)
            try:
                request.close()
            except Exception:
                pass
            return
        try:
            self.RequestHandlerClass(tls_sock, client_address, self)
        except Exception:
            log.debug("Connection error from %s", client_address[0] if client_address else "?", exc_info=True)
        finally:
            try:
                tls_sock.close()
            except Exception:
                pass

    def handle_error(self, request, client_address) -> None:
        log.debug("Unhandled connection error from %s", client_address[0] if client_address else "?", exc_info=True)


class ApiHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "System32_cmd"
    sys_version = ""
    server: SecureThreadingHTTPServer

    # -- low-level helpers ---------------------------------------------------
    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        log.debug("%s %s", self.address_string(), fmt % args)

    def log_request(self, code="-", size="-") -> None:
        log.debug("%s %s -> %s", self.address_string(), getattr(self, "path", ""), code)

    def _send_bytes(self, status: int, body: bytes, content_type: str = "application/json; charset=utf-8") -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, socket.timeout, OSError):
            self.close_connection = True

    def _send_result(self, result: Any, status: int = 200) -> None:
        body = json.dumps({"ok": True, "result": result}, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, body)

    def _send_error(self, err: ApiError) -> None:
        body = json.dumps(err.to_dict(), ensure_ascii=False).encode("utf-8")
        self._send_bytes(err.status, body)

    def _read_json(self) -> dict[str, Any]:
        length_header = self.headers.get("Content-Length")
        if length_header is None:
            return {}
        try:
            length = int(length_header)
        except ValueError:
            raise ApiError("invalid_request", "Некорректный Content-Length", 400)
        if length < 0 or length > MAX_BODY_BYTES:
            raise ApiError("payload_too_large", "Слишком большой запрос", 413)
        if length == 0:
            return {}
        data = self.rfile.read(length)
        if not data:
            return {}
        try:
            parsed = json.loads(data.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ApiError("invalid_json", "Тело запроса не является корректным JSON", 400)
        if not isinstance(parsed, dict):
            raise ApiError("invalid_json", "Ожидался JSON-объект", 400)
        return parsed

    # -- HTTP verbs ------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        self._dispatch("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch("POST")

    def do_PUT(self) -> None:  # noqa: N802
        self._send_error(ApiError("method_not_allowed", "Метод не поддерживается", 405))

    def do_DELETE(self) -> None:  # noqa: N802
        self._send_error(ApiError("method_not_allowed", "Метод не поддерживается", 405))

    # -- routing ---------------------------------------------------------------
    def _dispatch(self, method: str) -> None:
        app = self.server.app
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        query = urllib.parse.parse_qs(parsed.query)
        req_id = ""
        cache_key = ""
        try:
            # ---------------- public endpoints (no device token) -------------
            if path == "/api/v1/ping" and method == "GET":
                nonce = query.get("nonce", [None])[0]
                self._send_result(app.ping_payload(nonce))
                return

            if path == "/api/v1/pair/auto" and method == "POST":
                body = self._read_json()
                client_ip = self.client_address[0] if self.client_address else ""
                result = app.pair_auto(body, client_ip)
                self._send_result(result)
                return

            if path == "/api/v1/pair/request" and method == "POST":
                # v1 interactive pairing (confirmation dialog on the PC) was removed in v2.
                raise ApiError("pairing_removed", "Ручное подтверждение на ПК удалено. Используйте автоматическое подключение.", 410)

            # ---------------- authenticated endpoints ------------------------
            auth = self.headers.get("Authorization") or ""
            parts = auth.split(" ", 1)
            token = parts[1].strip() if len(parts) == 2 and parts[0].lower() == "bearer" else ""
            client_ip = self.client_address[0] if self.client_address else ""
            device = app.devices.authenticate(token, client_ip)
            if device is None:
                raise ApiError("unauthorized", "Требуется авторизация сопряжённого устройства", 401)

            req_id = (self.headers.get("X-Request-Id") or "").strip()
            if req_id:
                if not REQUEST_ID_RE.match(req_id):
                    raise ApiError("invalid_request", "Некорректный X-Request-Id", 400)
                cache_key = f"{device.device_id}:{req_id}"
                cached = self.server.idempotency.get(cache_key)
                if cached is not None:
                    status, body = cached
                    log.debug("Idempotent replay for request %s", req_id)
                    self._send_bytes(status, body)
                    return

            # Binary chat media is authenticated like every other endpoint but not wrapped in JSON.
            media_match = re.match(r"^/api/v1/chat/media/([a-f0-9]{32})$", path)
            if media_match and method == "GET":
                media = app.chat_media(media_match.group(1))
                if media is None:
                    raise ApiError("not_found", "Фото не найдено", 404)
                raw, mime = media
                self._send_bytes(200, raw, content_type=mime)
                return

            status, payload = self._route(method, path, query, app)
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            if cache_key and method == "POST":
                self.server.idempotency.put(cache_key, status, body)
            self._send_bytes(status, body)
        except ApiError as err:
            payload = err.to_dict()
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            if cache_key and method == "POST" and err.status < 500:
                self.server.idempotency.put(cache_key, err.status, body)
            self._send_bytes(err.status, body)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception:
            log.exception("Unhandled API error on %s %s", method, path)
            err = ApiError("internal_error", "Внутренняя ошибка сервера", 500)
            self._send_bytes(500, json.dumps(err.to_dict(), ensure_ascii=False).encode("utf-8"))

    def _route(self, method: str, path: str, query: dict[str, list[str]], app) -> tuple[int, dict[str, Any]]:
        if path == "/api/v1/info" and method == "GET":
            return 200, {"ok": True, "result": app.info()}
        if path == "/api/v1/state" and method == "GET":
            return 200, {"ok": True, "result": app.state()}
        if path == "/api/v1/apps" and method == "GET":
            include_icons = query.get("include_icons", ["1"])[0] not in {"0", "false", "no"}
            return 200, {"ok": True, "result": app.list_apps(include_icons=include_icons)}
        if path == "/api/v1/play" and method == "POST":
            body = self._read_json()
            return 200, {"ok": True, "result": app.play(body)}
        if path == "/api/v1/play/profile" and method == "GET":
            return 200, {"ok": True, "result": app.play_profile()}
        if path == "/api/v1/play/restore" and method == "POST":
            self._read_json()
            return 200, {"ok": True, "result": app.play_restore()}
        # ---- Screamers ---------------------------------------------------------
        if path == "/api/v1/screamers" and method == "GET":
            return 200, {"ok": True, "result": app.screamers()}
        if path == "/api/v1/screamers/trigger" and method == "POST":
            body = self._read_json()
            return 200, {"ok": True, "result": app.trigger_screamer(body)}
        if path == "/api/v1/sleep" and method == "POST":
            raise ApiError("gone", "Команда /sleep версии 1.0 удалена. Используйте /api/v1/lock/schedule (ByeByeDima Lock).", 410)
        # ---- ByeByeDima Lock (parental control) -----------------------------
        if path == "/api/v1/lock/state" and method == "GET":
            return 200, {"ok": True, "result": app.lock_state()}
        if path == "/api/v1/lock/schedule" and method == "POST":
            body = self._read_json()
            return 200, {"ok": True, "result": app.lock_schedule(body)}
        if path == "/api/v1/lock/cancel" and method == "POST":
            self._read_json()
            return 200, {"ok": True, "result": app.lock_cancel()}
        # ---- Chat -------------------------------------------------------------
        if path == "/api/v1/chat/messages" and method == "GET":
            try:
                limit = int(query.get("limit", ["200"])[0])
            except ValueError:
                limit = 200
            since_raw = query.get("since", [None])[0]
            since = None
            if since_raw:
                try:
                    since = float(since_raw)
                except ValueError:
                    since = None
            return 200, {"ok": True, "result": app.chat_list(limit=limit, since=since)}
        if path == "/api/v1/chat/messages" and method == "POST":
            body = self._read_json()
            return 200, {"ok": True, "result": app.chat_send(body)}
        if path == "/api/v1/chat/settings" and method == "GET":
            return 200, {"ok": True, "result": app.chat_settings()}
        if path == "/api/v1/chat/settings" and method == "POST":
            body = self._read_json()
            return 200, {"ok": True, "result": app.chat_set_settings(body)}
        # ---- Screen time --------------------------------------------------------
        if path == "/api/v1/screentime/report" and method == "GET":
            period = query.get("period", ["today"])[0]
            from_ts = to_ts = None
            for key in ("from", "to"):
                raw = query.get(key, [None])[0]
                if raw is not None:
                    try:
                        val = float(raw)
                    except ValueError:
                        raise ApiError("invalid_request", "Некорректный период", 400)
                    if key == "from":
                        from_ts = val
                    else:
                        to_ts = val
            if period not in {"today", "yesterday", "7d", "30d", "this_month", "last_month", "this_year", "last_year", "all", "custom"}:
                raise ApiError("invalid_period", "Неизвестный период статистики", 400)
            return 200, {"ok": True, "result": app.screentime_report(period, from_ts, to_ts)}
        if path == "/api/v1/update/check" and method == "POST":
            self._read_json()
            return 200, {"ok": True, "result": app.update_check()}
        if path == "/api/v1/update/apply" and method == "POST":
            self._read_json()
            return 200, {"ok": True, "result": app.start_update_apply()}
        if path == "/api/v1/update/status" and method == "GET":
            return 200, {"ok": True, "result": app.update_status()}
        m = re.match(r"^/api/v1/apps/([A-Za-z0-9_\-]{1,64})/freeze$", path)
        if m and method == "POST":
            body = self._read_json()
            if "frozen" not in body:
                raise ApiError("invalid_request", "Не указано поле frozen", 400)
            return 200, {"ok": True, "result": app.set_app_frozen(m.group(1), body.get("frozen"))}
        if path.startswith("/api/v1/"):
            raise ApiError("not_found", "Метод API не найден", 404)
        raise ApiError("not_found", "Не найдено", 404)


class ApiServer:
    def __init__(self, app, host: str, port: int):
        self.app = app
        self.host = host
        self.port = port
        self._httpd: Optional[SecureThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        try:
            ctx.options |= ssl.OP_NO_COMPRESSION
        except Exception:
            pass
        ctx.load_cert_chain(certfile=str(self.app.config.cert_path), keyfile=str(self.app.config.key_path))
        httpd = SecureThreadingHTTPServer((self.host, self.port), ApiHandler, self.app, ctx)
        self._httpd = httpd
        self._thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.25}, name="api-server", daemon=True)
        self._thread.start()
        log.info("HTTPS API listening on %s:%d (TLS fingerprint %s...)", self.host, self.port, self.app.tls_fp[:16])

    def stop(self) -> None:
        httpd = self._httpd
        if httpd is not None:
            try:
                httpd.shutdown()
            except Exception:
                pass
            try:
                httpd.server_close()
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)


# ---------------------------------------------------------------------------
# Loopback control server for CLI commands (--stop / --status / --uninstall)
# ---------------------------------------------------------------------------


class ControlHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "System32_cmd-control"
    sys_version = ""

    def log_message(self, fmt: str, *args: Any) -> None:
        log.debug("control: " + fmt, *args)

    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def _authorized(self) -> bool:
        token = self.headers.get("X-Control-Token") or ""
        expected = self.server.control_token  # type: ignore[attr-defined]
        return bool(token) and hmac.compare_digest(token, expected)

    def _read_body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            return {}
        raw = self.rfile.read(min(length, 64 * 1024))
        try:
            parsed = json.loads(raw.decode("utf-8"))
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}

    def do_GET(self) -> None:  # noqa: N802
        if not self._authorized():
            self._json(403, {"ok": False, "error": "forbidden"})
            return
        path = self.path.split("?", 1)[0].rstrip("/")
        app = self.server.app  # type: ignore[attr-defined]
        try:
            if path == "/status":
                info = app.info()
                state = app.state()
                self._json(200, {"ok": True, "pid": app_pid(), "version": APP_VERSION, "info": info, "state": state})
                return
            if path == "/lock/ui-state":
                self._json(200, app.lock_manager.ui_state())
                return
            if path == "/lock/state":
                self._json(200, {"ok": True, "state": app.lock_manager.get_state()})
                return
        except Exception as exc:
            self._json(500, {"ok": False, "error": str(exc)})
            return
        self._json(404, {"ok": False, "error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        if not self._authorized():
            self._json(403, {"ok": False, "error": "forbidden"})
            return
        path = self.path.split("?", 1)[0].rstrip("/")
        app = self.server.app  # type: ignore[attr-defined]
        body = self._read_body()
        try:
            if path in {"/stop", "/uninstall"}:
                reason = "uninstall" if path == "/uninstall" else "cli"
                self._json(200, {"ok": True, "stopping": True, "reason": reason})
                threading.Timer(0.15, lambda: app.request_stop(reason)).start()
                return
            if path == "/lock/ui-unlock":
                result = app.lock_manager.unlock_with_secret(str(body.get("secret") or ""))
                self._json(200, result)
                return
            if path == "/lock/ui-shown":
                ids = body.get("ids") or []
                if not isinstance(ids, list):
                    ids = []
                marked = app.lock_manager.mark_shown([str(i) for i in ids[:100]])
                self._json(200, {"ok": True, "marked": marked})
                return
            if path == "/lock/emergency-unlock":
                self._json(200, {"ok": True, "state": app.lock_manager.emergency_unlock()})
                return
            if path == "/lock/cancel":
                self._json(200, {"ok": True, "state": app.lock_manager.cancel("cancelled_by_control")})
                return
        except Exception as exc:
            log.exception("Control command %s failed", path)
            self._json(500, {"ok": False, "error": str(exc)})
            return
        self._json(404, {"ok": False, "error": "not_found"})


def app_pid() -> int:
    import os

    return os.getpid()


class ControlServer:
    def __init__(self, app, token: str):
        self.app = app
        self.token = token
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self.port = 0

    def start(self) -> None:
        class _Server(ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        httpd = _Server(("127.0.0.1", 0), ControlHandler)
        httpd.app = self.app  # type: ignore[attr-defined]
        httpd.control_token = self.token  # type: ignore[attr-defined]
        self.port = int(httpd.server_address[1])
        self._httpd = httpd
        self._thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.2}, name="control-server", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
