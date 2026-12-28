import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
PC = TESTS.parent
ROOT = PC.parent
for p in (str(TESTS), str(PC / "src"), str(ROOT / "tools")):
    if p not in sys.path:
        sys.path.insert(0, p)
