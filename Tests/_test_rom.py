"""Selected-ROM contract for ROM-dependent tests.

Scripts/QA/run_fast_tests.sh exports the ROM it selected, so every check in one
run reads the same cartridge:

  OOS_TEST_ROM=<path>        the exact ROM under test; used before any fallback.
  OOS_TEST_ROM_REQUIRED=1    release mode: a missing ROM is an error, never a
                             skip and never a workstation fallback.

Without OOS_TEST_ROM, tests keep their old fallbacks (live project ROM, then
Roms/oos168.sfc) for ad-hoc local runs.
"""
from __future__ import annotations

import os
from pathlib import Path

LIVE_PROJECT_ROM = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"


def rom_required() -> bool:
    return os.environ.get("OOS_TEST_ROM_REQUIRED", "").strip() == "1"


def selected_rom(*fallbacks: Path) -> Path | None:
    """Return OOS_TEST_ROM, else the first existing fallback, else None.

    Raises FileNotFoundError when OOS_TEST_ROM names a missing file, or when
    OOS_TEST_ROM_REQUIRED=1 and OOS_TEST_ROM is unset.
    """
    env = os.environ.get("OOS_TEST_ROM", "").strip()
    if env:
        path = Path(env).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"OOS_TEST_ROM does not exist: {path}")
        return path
    if rom_required():
        raise FileNotFoundError("OOS_TEST_ROM_REQUIRED=1 but OOS_TEST_ROM is not set")
    for candidate in fallbacks:
        if candidate.is_file():
            return candidate
    return None
