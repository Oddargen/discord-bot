#!/usr/bin/env python3
"""Convenience wrapper around ``python -m scaffold``."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scaffold import main

if __name__ == "__main__":
    raise SystemExit(main())
