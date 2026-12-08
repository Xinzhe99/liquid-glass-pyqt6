"""Run the gallery from the repo root: ``python demo.py [--page b] [--shot out.png 2]``."""
from __future__ import annotations

import sys

from liquid_glass.gallery import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
