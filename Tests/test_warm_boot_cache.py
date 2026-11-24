#!/usr/bin/env python3
"""Unit tests for Scripts/Mesen2/warm_boot_cache.py."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

MESEN_SCRIPTS = Path(__file__).resolve().parents[1] / "Scripts" / "Mesen2"
if str(MESEN_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(MESEN_SCRIPTS))

import warm_boot_cache as wbc  # noqa: E402


class _FakeBridge:
    def __init__(self) -> None:
        self.frames = 0
        self.mem: dict[int, int] = {wbc.MOD: 0x09, wbc.SUB: 0x00}
        self.loaded: list[str] = []
        self.saved: list[str] = []

    def send_command(self, cmd: str, args: dict | None = None) -> dict:
        if cmd == "STATE":
            return {"success": True, "data": {"paused": True}}
        if cmd == "INPUT":
            return {"success": True}
        if cmd == "FRAME":
            self.frames += int((args or {}).get("count", 1))
            return {"success": True}
        return {"success": False}

    def get_rom_info(self) -> dict:
        return {"frameCount": self.frames}

    def read_memory(self, address: int) -> int:
        return self.mem.get(address, 0)

    def save_state(self, slot=None, path: str | None = None, allow_external: bool = True) -> bool:
        assert path
        self.saved.append(path)
        Path(path).write_bytes(b"WARM-MSS-DATA")
        return True

    def load_state(self, slot=None, path: str | None = None, allow_external: bool = True) -> bool:
        assert path
        self.loaded.append(path)
        return True


class WarmBootCacheTests(unittest.TestCase):
    def test_miss_builds_atomic_and_hit_reuses(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rom = root / "cand.sfc"
            rom.write_bytes(b"CAND-ROM-1")
            cache_dir = root / "cache"

            b1 = _FakeBridge()
            p1 = wbc.ensure_warm_boot_state(b1, rom, cache_dir=cache_dir)
            self.assertTrue(p1.is_file())
            self.assertEqual(p1.read_bytes(), b"WARM-MSS-DATA")
            self.assertEqual(len(b1.saved), 1)
            self.assertEqual(len(b1.loaded), 0)

            b2 = _FakeBridge()
            p2 = wbc.ensure_warm_boot_state(b2, rom, cache_dir=cache_dir)
            self.assertEqual(p2, p1)
            self.assertEqual(len(b2.saved), 0)
            self.assertEqual(b2.loaded, [str(p1)])


if __name__ == "__main__":
    unittest.main()
