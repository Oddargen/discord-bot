"""Entry point for single-file panel hosts such as SillyDev."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))


def _run() -> int:
    from discord_bot.__main__ import main

    return main()


if __name__ == "__main__":
    raise SystemExit(_run())
