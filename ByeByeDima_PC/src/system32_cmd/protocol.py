"""Shared protocol constants, error type and idempotency cache."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Any, Optional

APP_ID = "ByeByeDima"
DISCOVERY_MAGIC = "bye_bye_dima"
PROTOCOL_VERSION = 1

DISCOVERY_REQUEST = "discover"
DISCOVERY_OFFER = "offer"


class ApiError(Exception):
    """Domain error mapped to a JSON API error response."""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status

    def to_dict(self) -> dict[str, Any]:
        return {"ok": False, "error": {"code": self.code, "message": self.message}}


class IdempotencyCache:
    """Caches responses for X-Request-Id so retries never re-execute a command."""

    def __init__(self, ttl_sec: float = 1800.0, max_items: int = 512):
        self._ttl = ttl_sec
        self._max = max_items
        self._lock = threading.Lock()
        self._items: "OrderedDict[str, tuple[float, int, bytes]]" = OrderedDict()

    def get(self, key: str) -> Optional[tuple[int, bytes]]:
        if not key:
            return None
        now = time.monotonic()
        with self._lock:
            item = self._items.get(key)
            if not item:
                return None
            ts, status, body = item
            if now - ts > self._ttl:
                self._items.pop(key, None)
                return None
            self._items.move_to_end(key)
            return status, body

    def put(self, key: str, status: int, body: bytes) -> None:
        if not key:
            return
        with self._lock:
            self._items[key] = (time.monotonic(), status, body)
            self._items.move_to_end(key)
            while len(self._items) > self._max:
                self._items.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
