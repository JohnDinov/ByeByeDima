"""PyInstaller entry point for System32_cmd_lock.exe (ByeByeDima Lock UI / chat overlay)."""

import os
import sys

if not getattr(sys, "frozen", False):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from system32_cmd.lock_ui import run_lock_ui
from system32_cmd.screamer import run_screamer_ui


def _requested_mode(argv: list[str]) -> str:
    for i, arg in enumerate(argv):
        if arg == "--mode" and i + 1 < len(argv):
            return argv[i + 1]
        if arg.startswith("--mode="):
            return arg.split("=", 1)[1]
    return "lock"


if __name__ == "__main__":
    if _requested_mode(sys.argv[1:]) == "screamer":
        sys.exit(run_screamer_ui(sys.argv[1:]))
    sys.exit(run_lock_ui(sys.argv[1:]))
