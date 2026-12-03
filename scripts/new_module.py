#!/usr/bin/env python3
"""Convenience wrapper around ``python -m discord_bot.scaffold``."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from discord_bot.scaffold import main

if __name__ == "__main__":
    raise SystemExit(main())
