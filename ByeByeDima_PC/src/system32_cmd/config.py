"""Persistent configuration and filesystem layout for WinSysHost."""

from __future__ import annotations

import copy
import json
import os
import sys
import threading
import uuid
from pathlib import Path
from typing import Any

from .version import DATA_DIR_NAME

DEFAULT_CONFIG: dict[str, Any] = {
    "port": 47822,
    "discovery_port": 47821,
    "bind_host": "0.0.0.0",
    "autostart": True,
    "pairing_timeout_sec": 60,
    "update": {
        "repo": "OWNER/ByeByeDima",
        "channel": "pc",
        "api_base": "https://api.github.com",
    },
}


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def is_frozen_exe() -> bool:
    return bool(getattr(sys, "frozen", False))


def install_dir() -> Path:
    if is_frozen_exe():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def default_data_dir() -> Path:
    override = os.environ.get("BYEBYEDIMA_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local) / DATA_DIR_NAME


class Config:
    """Thread-safe JSON config stored in the per-user data directory."""

    def __init__(self, data_dir: Path | None = None):
        self.data_dir = Path(data_dir) if data_dir else default_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.data_dir / "config.json"
        self._lock = threading.RLock()
        self._data: dict[str, Any] = copy.deepcopy(DEFAULT_CONFIG)
        self.load()

    def load(self) -> None:
        with self._lock:
            data = copy.deepcopy(DEFAULT_CONFIG)
            if self.path.exists():
                try:
                    raw = json.loads(self.path.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        data = _merge(DEFAULT_CONFIG, raw)
                except Exception:
                    # Keep a copy of the broken file for diagnostics, then fall back to defaults.
                    try:
                        self.path.replace(self.path.with_suffix(".json.corrupt"))
                    except OSError:
                        pass
            if not data.get("pc_id"):
                data["pc_id"] = str(uuid.uuid4())
            self._data = data
            self.save()

    def save(self) -> None:
        with self._lock:
            tmp = self.path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)

    def get(self, *keys: str, default: Any = None) -> Any:
        with self._lock:
            node: Any = self._data
            for key in keys:
                if not isinstance(node, dict) or key not in node:
                    return default
                node = node[key]
            return node

    def set(self, value: Any, *keys: str) -> None:
        if not keys:
            raise ValueError("at least one key is required")
        with self._lock:
            node = self._data
            for key in keys[:-1]:
                node = node.setdefault(key, {})
            node[keys[-1]] = value
            self.save()

    def as_dict(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._data)

    # Convenience properties -------------------------------------------------
    @property
    def pc_id(self) -> str:
        return str(self.get("pc_id"))

    @property
    def port(self) -> int:
        return int(os.environ.get("BYEBYEDIMA_PORT") or self.get("port", default=47822))

    @property
    def discovery_port(self) -> int:
        return int(
            os.environ.get("BYEBYEDIMA_DISCOVERY_PORT") or self.get("discovery_port", default=47821)
        )

    @property
    def bind_host(self) -> str:
        return (
            os.environ.get("BYEBYEDIMA_BIND_HOST", "").strip()
            or str(self.get("bind_host", default="0.0.0.0"))
        )

    @property
    def discovery_host(self) -> str:
        return os.environ.get("BYEBYEDIMA_DISCOVERY_HOST", "").strip() or "0.0.0.0"

    @property
    def test_mode(self) -> bool:
        return os.environ.get("BYEBYEDIMA_TEST_MODE", "").strip() in {"1", "true", "yes"}

    # Derived paths ----------------------------------------------------------
    @property
    def runtime_path(self) -> Path:
        return self.data_dir / "runtime.json"

    @property
    def devices_path(self) -> Path:
        return self.data_dir / "devices.json"

    @property
    def data_path(self) -> Path:
        return self.data_dir / "data.db"

    @property
    def tls_dir(self) -> Path:
        return self.data_dir / "tls"

    @property
    def cert_path(self) -> Path:
        return self.tls_dir / "cert.pem"

    @property
    def key_path(self) -> Path:
        return self.tls_dir / "key.pem"

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def updates_dir(self) -> Path:
        return self.data_dir / "updates"
