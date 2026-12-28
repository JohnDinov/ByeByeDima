"""PyInstaller entry point for System32_cmd.exe."""

import os
import sys

if not getattr(sys, "frozen", False):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from system32_cmd.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
