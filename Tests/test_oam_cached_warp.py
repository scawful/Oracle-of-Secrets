#!/usr/bin/env python3
"""F-OAM-B1: ExecuteCachedSprites ($1DE9DA) must not re-run the old room's sprites on the warp landing.

Underworld_CacheTransSprites ($09C176) stores the old room's sprites in $1D00.. and sets $0FFA so
Sprite_Main can keep drawing them while a scroll/stair transition still shows the old room. On the
warp landing (module 7, submodule $15, Module07_15_WarpPad) the old room is not on screen, but vanilla
still ran the cache: each cached sprite allocated a Sprite_TimersAndOAM region A window ($068416)
after the live room's sprites. Oracle's bigger windows (Puffstool/spores $0E40=7, 32 B) fill region A
($0030-$0170), so the vanilla backup offsets ($0DBAAA) land on live windows: tripwire
`oam_alloc_overlap` (tester 140ebd6d, cart b3, tape p6 frame 134961, D1 $3A -> $09).

Core/oam_alloc_guard.asm skips the cached run for submodule $15 and clears $0FFA.

The test calls ExecuteCachedSprites in the LakeSnes shim (`gauntlet_debug_call_long`, synthetic WRAM,
as in test_oam_kill_frame_tripwire.py); no savestate, battery or ROM write. Set
  OOS_OAM_CACHED_BASE_ROM  a build without the hook (master cart b3, 15382a54...)
  OOS_OAM_CACHED_FIX_ROM   a build with the hook
Either may be unset; its class is skipped.
"""
from __future__ import annotations

import ctypes as C
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "QA"))

import lakesnes_gauntlet as lg  # noqa: E402

EXECUTE_CACHED_SPRITES = 0x1DE9DA
REGION_BASES = 0x0683C7  # OAM_ResetRegionBases .addresses (A, B, C, D, E, F)
NBR_TILES_TABLE = 0x0DB080
PUFFSTOOL = 0xB1
WARP_LANDING = 0x15
SCROLL_TRANSITION = 0x02  # Module07_02 interroom scroll: old room still on screen
LIVE_SLOT = 0


def lorom(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def env_rom(name: str) -> Path | None:
    p = os.environ.get(name)
    return Path(p) if p and Path(p).exists() else None


class CachedSpriteCase:
    ROM: Path | None = None
    HOOKED = False

    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = lg.compile_shim()
        cls.rom = cls.ROM.read_bytes()
        cls.ctx = cls.lib.gauntlet_create()
        buf = (C.c_uint8 * len(cls.rom)).from_buffer_copy(cls.rom)
        assert cls.lib.gauntlet_load_rom(cls.ctx, buf, len(cls.rom))
        cls.lib.gauntlet_reset(cls.ctx, 1)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.lib.gauntlet_destroy(cls.ctx)

    def w(self, addr: int, val: int) -> None:
        self.lib.gauntlet_write_wram8(self.ctx, addr, val & 0xFF)

    def r(self, addr: int) -> int:
        return self.lib.gauntlet_read_wram8(self.ctx, addr)

    def run_cached(self, submodule: int, *, slots=range(16), e40: int = 7) -> lg.GauntletFrameStats:
        """D1 $3A as cached by Underworld_CacheTransSprites: Puffstools in `slots`, live sprites not run here."""
        C.memset(self.lib.gauntlet_wram_ptr(self.ctx), 0, 0x20000)
        bases = self.rom[lorom(REGION_BASES):lorom(REGION_BASES) + 12]
        for i, b in enumerate(bases):
            self.w(0x0FE0 + i, b)  # region bases as at the start of Sprite_Main
        self.w(0x1B, 1)  # indoors
        self.w(0x11, submodule)
        self.w(0x0FFA, 1)  # cache valid
        for s in slots:
            self.w(0x1D00 + s, 9)  # cached $0DD0: live
            self.w(0x1D10 + s, PUFFSTOOL)
            self.w(0x1D20 + s, 0x80)  # $0D10
            self.w(0x1D40 + s, 0x80)  # $0D00
            self.w(0x1DC0 + s, e40)  # $0E40
        st = lg.GauntletFrameStats()
        ops = self.lib.gauntlet_debug_call_long(self.ctx, EXECUTE_CACHED_SPRITES, 0, 0x00, 4_000_000, C.byref(st))
        self.assertGreater(ops, 0, "ExecuteCachedSprites did not return")
        return st

    # Failing example (base cart) / fix (hooked cart).
    def test_warp_landing_does_not_run_cached_sprites(self) -> None:
        st = self.run_cached(WARP_LANDING)
        if self.HOOKED:
            self.assertEqual(st.oam_alloc_count, 0, "cached sprites must not allocate OAM on the warp landing")
            self.assertEqual(st.oam_alloc_overlap_size, 0)
            self.assertEqual(self.r(0x0FFA), 0, "cache flag cleared like the $0E case")
            self.assertEqual(self.r(0x0FE0), self.rom[lorom(REGION_BASES)], "region A pointer untouched")
        else:
            self.assertGreater(st.oam_alloc_count, 0, "vanilla runs the cache here")
            self.assertGreater(st.oam_alloc_overlap_size, 0, "F-OAM-B1: backup offsets overlap a window")
            self.assertEqual(st.oam_alloc_overlap_caller & 0x7FFFFF, 0x068416)

    # Unaffected controls: every other submodule keeps vanilla behaviour on both carts.
    def test_control_scroll_transition_still_runs_cached_sprites(self) -> None:
        st = self.run_cached(SCROLL_TRANSITION, slots=(0, 1))
        self.assertEqual(st.oam_alloc_count, 2, "both cached Puffstools draw while the old room scrolls out")
        self.assertEqual(st.oam_alloc_overlap_size, 0)
        self.assertEqual(self.r(0x0FFA), 1)

    def test_control_submodule_0e_and_00_skip_cache(self) -> None:
        for sub in (0x00, 0x0E):
            st = self.run_cached(sub)
            self.assertEqual(st.oam_alloc_count, 0, f"submodule ${sub:02X}")

    def test_control_other_submodules_run_cache(self) -> None:
        for sub in (0x0F, 0x14, 0x16):
            st = self.run_cached(sub, slots=(0,))
            self.assertEqual(st.oam_alloc_count, 1, f"submodule ${sub:02X} unchanged")


@unittest.skipUnless(env_rom("OOS_OAM_CACHED_BASE_ROM"), "set OOS_OAM_CACHED_BASE_ROM (no-hook cart)")
class BaseCartCachedSpriteTests(CachedSpriteCase, unittest.TestCase):
    ROM = env_rom("OOS_OAM_CACHED_BASE_ROM")
    HOOKED = False


@unittest.skipUnless(env_rom("OOS_OAM_CACHED_FIX_ROM"), "set OOS_OAM_CACHED_FIX_ROM (hooked cart)")
class FixedCartCachedSpriteTests(CachedSpriteCase, unittest.TestCase):
    ROM = env_rom("OOS_OAM_CACHED_FIX_ROM")
    HOOKED = True


if __name__ == "__main__":
    unittest.main(verbosity=2)
