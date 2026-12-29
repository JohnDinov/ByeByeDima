"""Logging configuration (rotating file + optional console in dev)."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

_CONFIGURED = False
LOG_FILE_NAME = "winsyshost.log"


def setup_logging(log_dir: Path, level: str = "INFO", console: bool = False) -> logging.Logger:
    global _CONFIGURED
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    if _CONFIGURED:
        return logging.getLogger("winsyshost")
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(threadName)s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = RotatingFileHandler(
        log_dir / LOG_FILE_NAME, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)
    if console and sys.stderr is not None:
        stream = logging.StreamHandler(sys.stderr)
        stream.setFormatter(fmt)
        root.addHandler(stream)
    # Keep noisy third-party loggers quiet.
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    _CONFIGURED = True
    return logging.getLogger("winsyshost")


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"winsyshost.{name}")
