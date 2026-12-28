"""PyInstaller entry point for System32_cmd_updater.exe."""

import os
import sys

if not getattr(sys, "frozen", False):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from system32_cmd.updater_main import run_updater

if __name__ == "__main__":
    sys.exit(run_updater(sys.argv[1:]))
