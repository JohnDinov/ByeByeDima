"""PyInstaller entry point for System32_cmd_lock.exe (ByeByeDima Lock UI / chat overlay)."""

import os
import sys

if not getattr(sys, "frozen", False):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from system32_cmd.lock_ui import run_lock_ui

if __name__ == "__main__":
    sys.exit(run_lock_ui(sys.argv[1:]))
