"""UDP broadcast discovery responder.

Android broadcasts {"app":"ByeByeDima","type":"discover","v":1,"nonce":...}
to UDP 47821. WinSysHost answers unicast with its TCP API port, name,
version and TLS fingerprint.
"""

from __future__ import annotations

import json
import socket
import threading
from typing import Callable, Optional

from .logging_setup import get_logger
from .protocol import APP_ID, DISCOVERY_MAGIC, DISCOVERY_OFFER, DISCOVERY_REQUEST
from .version import API_VERSION, APP_VERSION

log = get_logger("discovery")


class DiscoveryResponder:
    def __init__(
        self,
        port: int,
        api_port: int,
        pc_id: str,
        tls_fp: str,
        name: Optional[str] = None,
        version: str = APP_VERSION,
        host: str = "0.0.0.0",
    ):
        self.host = host
        self.port = port
        self.api_port = api_port
        self.pc_id = pc_id
        self.tls_fp = tls_fp
        self.name = name or socket.gethostname()
        self.version = version
        self._sock: Optional[socket.socket] = None
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.requests_received = 0
        self.offers_sent = 0

    def start(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except OSError:
            pass
        sock.bind((self.host, self.port))
        sock.settimeout(0.5)
        self._sock = sock
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="discovery-udp", daemon=True)
        self._thread.start()
        log.info("Discovery responder listening on UDP %d", self.port)

    def stop(self) -> None:
        self._stop.set()
        try:
            if self._sock:
                self._sock.close()
        except OSError:
            pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _loop(self) -> None:
        while not self._stop.is_set():
            sock = self._sock
            if sock is None:
                break
            try:
                data, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                if self._stop.is_set():
                    break
                continue
            try:
                msg = json.loads(data.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue
            if not isinstance(msg, dict):
                continue
            if msg.get("app") != DISCOVERY_MAGIC or msg.get("type") != DISCOVERY_REQUEST:
                continue
            if msg.get("v") != 1:
                continue
            nonce = msg.get("nonce")
            if not isinstance(nonce, str) or len(nonce) > 128:
                continue
            self.requests_received += 1
            offer = {
                "app": DISCOVERY_MAGIC,
                "type": DISCOVERY_OFFER,
                "v": 1,
                "nonce": nonce,
                "pc_id": self.pc_id,
                "name": self.name,
                "port": self.api_port,
                "tls_fp": self.tls_fp,
                "version": self.version,
                "api": API_VERSION,
                "product": APP_ID,
            }
            try:
                sock.sendto(json.dumps(offer, ensure_ascii=False).encode("utf-8"), addr)
                self.offers_sent += 1
                log.debug("Discovery offer sent to %s:%s", addr[0], addr[1])
            except OSError as exc:
                log.debug("Discovery reply failed: %s", exc)
