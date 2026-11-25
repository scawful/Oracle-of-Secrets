#!/usr/bin/env python3
"""Compiled LakeSNES CPU tests for Minish Cap 16x24 Ice Block art + multi-block physics."""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_post_b1_progression_and_fixes as pb1  # noqa: E402
from test_bosses_sfx_polish import get_lakesnes_lib  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ART_4BPP = ROOT / "Data" / "graphics" / "sprites" / "mc_ice_block.4bpp"
BUILT_ROM = Path("/tmp/mc_ice_block_built.sfc")
BUILT_SYM = Path("/tmp/mc_ice_block_built.sym")

# WRAM & OAM addresses matching Core/symbols.asm & Core/ram.asm
SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_YSPD, SPR_XSPD = 0x0D40, 0x0D50
SPR_YROUND, SPR_XROUND = 0x0D60, 0x0D70
SPR_ACTION, SPR_MISCA, SPR_MISCB, SPR_MISCC = 0x0D80, 0x0DA0, 0x0DB0, 0x0DE0
SPR_STATE, SPR_TIMERA = 0x0DD0, 0x0DF0
SPR_FRAME, SPR_TYPE, SPR_NBROAM = 0x0DC0, 0x0E20, 0x0E40
SPR_MISCD, SPR_MISCE, SPR_MISCF, SPR_MISCG = 0x0E90, 0x0EB0, 0x0EC0, 0x0ED0
SPR_FLOOR = 0x0F20
SPR_CACHED_X, SPR_CACHED_Y, SPR_SLOT = 0x0FD8, 0x0FDA, 0x0FA0
LINK_FACING, PUSH_ACTIONS, LINK_SPEED_TBL = 0x0026, 0x0048, 0x005E
OAM_BUF, OAM_HI_BUF = 0x0800, 0x0A20

DIRS = {
    "right": (0x01, 16, 0, +16, 0),
    "left":  (0x02, 0xF0, 0, -16, 0),
    "down":  (0x04, 0, 16, 0, +16),
    "up":    (0x08, 0, 0xF0, 0, -16),
}


def _compile_or_load_rom(tmpdir: Path) -> tuple[bytes, dict[str, int]]:
    ice_src = ROOT / "Sprites" / "Objects" / "ice_block.asm"
    gfx_src = ROOT / "Sprites" / "Objects" / "ice_block_gfx.asm"
    if (
        BUILT_ROM.is_file()
        and BUILT_SYM.is_file()
        and BUILT_ROM.stat().st_mtime >= max(ice_src.stat().st_mtime, gfx_src.stat().st_mtime)
    ):
        return BUILT_ROM.read_bytes(), pb1.parse_wla_symbols(BUILT_SYM)

    base_rom = pb1.LIVE_YAZE_ROM if pb1.LIVE_YAZE_ROM.is_file() else pb1.find_base_rom_readonly()
    asar = pb1.find_asar()
    if not base_rom or not asar:
        raise unittest.SkipTest("No built ROM, Yaze base ROM, or Asar available")

    out_sfc = tmpdir / "mc_ice_test.sfc"
    out_sym = tmpdir / "mc_ice_test.sym"
    shadow = tmpdir / "src"
    shadow.mkdir()
    for p in ROOT.iterdir():
        if p.name in (".git", ".cache", "Roms"):
            continue
        (shadow / p.name).symlink_to(p)
    (shadow / "Roms").mkdir()
    shutil.copyfile(base_rom, out_sfc)
    res = subprocess.run(
        [
            asar,
            "--no-title-check",
            "-I" + str(shadow),
            "--symbols=wla",
            f"--symbols-path={out_sym}",
            str(shadow / "Oracle_main.asm"),
            str(out_sfc),
        ],
        cwd=str(shadow),
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise AssertionError(f"Asar compile failed:\n{res.stdout}\n{res.stderr}")
    return out_sfc.read_bytes(), pb1.parse_wla_symbols(out_sym)


class IceBlockMultiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        lib = get_lakesnes_lib()
        if not lib:
            raise unittest.SkipTest("LakeSNES shared library unavailable")
        cls.lib = lib
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-ice-multi-")
        cls.rom_bytes, cls.labels = _compile_or_load_rom(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _new_cpu(self) -> tuple[pb1.FullRomCpu, list[int], list[int]]:
        cpu = pb1.FullRomCpu(self.lib, self.rom_bytes, self.labels)
        sfx2: list[int] = []
        sfx3: list[int] = []
        poofs: list[int] = []

        def stub_get16(c: pb1.FullRomCpu) -> None:
            s = c.cpu.x & 0x0F
            c.word(SPR_CACHED_X, c.get(SPR_X + s) | (c.get(SPR_XH + s) << 8))
            c.word(SPR_CACHED_Y, c.get(SPR_Y + s) | (c.get(SPR_YH + s) << 8))

        cpu.add_rtl_stub(0x0684BD, "Sprite_Get_16_bit_Coords", stub_get16)
        cpu.add_rtl_stub(0x0DBB7C, "SpriteSFX_QueueSFX2WithPan", lambda c: sfx2.append(c.cpu.a & 0xFF))
        cpu.add_rtl_stub(0x0DBB8A, "SpriteSFX_QueueSFX3WithPan", lambda c: sfx3.append(c.cpu.a & 0xFF))
        cpu.add_rtl_stub(0x05AB9C, "Sprite_SpawnPoofGarnish", lambda c: poofs.append(c.cpu.x & 0xFF))
        cpu._poofs = poofs  # type: ignore[attr-defined]
        return cpu, sfx2, sfx3

    @staticmethod
    def _set_sprite(
        cpu: pb1.FullRomCpu,
        slot: int,
        *,
        spr_type: int = 0xD5,
        state: int = 0x09,
        x: int = 0x0100,
        y: int = 0x0100,
        floor: int = 0,
        misc_b: int = 0,
        xspd: int = 0,
        yspd: int = 0,
    ) -> None:
        cpu.put(SPR_TYPE + slot, spr_type)
        cpu.put(SPR_STATE + slot, state)
        cpu.put(SPR_X + slot, x & 0xFF)
        cpu.put(SPR_XH + slot, (x >> 8) & 0xFF)
        cpu.put(SPR_Y + slot, y & 0xFF)
        cpu.put(SPR_YH + slot, (y >> 8) & 0xFF)
        cpu.put(SPR_FLOOR + slot, floor)
        cpu.put(SPR_MISCB + slot, misc_b)
        cpu.put(SPR_XSPD + slot, xspd & 0xFF)
        cpu.put(SPR_YSPD + slot, yspd & 0xFF)
        cpu.put(SPR_NBROAM + slot, 0x05)

    @staticmethod
    def _pos(cpu: pb1.FullRomCpu, slot: int) -> tuple[int, int]:
        return (
            cpu.get(SPR_X + slot) | (cpu.get(SPR_XH + slot) << 8),
            cpu.get(SPR_Y + slot) | (cpu.get(SPR_YH + slot) << 8),
        )

    def test_1_sliding_collision_all_cardinal_directions(self) -> None:
        cpu, sfx2, _ = self._new_cpu()
        try:
            for name, (_facing, xspd, yspd, dx, dy) in DIRS.items():
                cpu.clear_ram()
                sfx2.clear()
                # Sibling stationary at (0x0140, 0x0120)
                ox, oy = 0x0140, 0x0120
                self._set_sprite(cpu, 2, x=ox, y=oy)
                # Mover overlapped 5px into obstacle along push axis -> must snap +/-16px flush
                mx = ox - dx + (5 if dx > 0 else (-5 if dx < 0 else 0))
                my = oy - dy + (5 if dy > 0 else (-5 if dy < 0 else 0))
                self._set_sprite(cpu, 0, x=mx, y=my, xspd=xspd, yspd=yspd)
                cpu.put(SPR_MISCA + 0, 0x0F)
                cpu.put(SPR_TIMERA + 0, 0x07)
                cpu.put(SPR_XROUND + 0, 0x44)
                cpu.put(SPR_YROUND + 0, 0x55)
                cpu.put(SPR_SLOT, 0)

                cpu.call("IceBlock_CheckSiblingCollision_Long", x=0)

                exp_x = ox - dx
                exp_y = oy - dy
                self.assertEqual(self._pos(cpu, 0), (exp_x, exp_y), f"{name} snap wrong")
                self.assertEqual(cpu.get(SPR_XSPD + 0), 0, name)
                self.assertEqual(cpu.get(SPR_YSPD + 0), 0, name)
                self.assertEqual(cpu.get(SPR_XROUND + 0), 0, name)
                self.assertEqual(cpu.get(SPR_YROUND + 0), 0, name)
                self.assertEqual(cpu.get(SPR_MISCA + 0), 0, name)
                self.assertEqual(cpu.get(SPR_TIMERA + 0), 0, name)
                self.assertEqual(cpu.get16(SPR_CACHED_X), exp_x, name)
                self.assertEqual(cpu.get16(SPR_CACHED_Y), exp_y, name)
                self.assertEqual(sfx2, [0x0B], name)
        finally:
            cpu.close()

    def test_2_statue_collision_and_falling_or_floor_filtering(self) -> None:
        cpu, sfx2, _ = self._new_cpu()
        try:
            # Statue ($1C) stops sliding IceBlock (even with arbitrary SprMiscB != 0)
            cpu.clear_ram()
            self._set_sprite(cpu, 4, spr_type=0x1C, x=0x0180, y=0x0100, misc_b=0x77)
            self._set_sprite(cpu, 1, x=0x0174, y=0x0100, xspd=16)
            cpu.put(SPR_SLOT, 1)
            cpu.call("IceBlock_CheckSiblingCollision_Long", x=1)
            self.assertEqual(self._pos(cpu, 1), (0x0170, 0x0100))
            self.assertEqual(sfx2, [0x0B])

            # Falling sibling $D5 (SprMiscB=1) and different-floor sibling are ignored
            cpu.clear_ram()
            sfx2.clear()
            self._set_sprite(cpu, 3, spr_type=0xD5, x=0x0180, y=0x0100, misc_b=1)
            self._set_sprite(cpu, 5, spr_type=0xD5, x=0x0180, y=0x0100, floor=1)
            self._set_sprite(cpu, 1, x=0x0174, y=0x0100, floor=0, xspd=16)
            cpu.put(SPR_SLOT, 1)
            cpu.call("IceBlock_CheckSiblingCollision_Long", x=1)
            self.assertEqual(self._pos(cpu, 1), (0x0174, 0x0100))
            self.assertEqual(cpu.get(SPR_XSPD + 1), 16)
            self.assertEqual(sfx2, [])
        finally:
            cpu.close()

    def test_3_blocked_push_refusal_vs_perpendicular_slide(self) -> None:
        cpu, _, _ = self._new_cpu()
        try:
            cpu.clear_ram()
            # Block 0 at (0x0100, 0x0100), Block 1 flush on its right at (0x0110, 0x0100)
            self._set_sprite(cpu, 0, x=0x0100, y=0x0100)
            self._set_sprite(cpu, 1, x=0x0110, y=0x0100)
            cpu.put(SPR_SLOT, 0)

            # Pushing RIGHT ($01) into flush sibling must return C=True (blocked)
            cpu.put(LINK_FACING, 0x01)
            cpu.call("IceBlock_IsBlockedAhead_Long", x=0)
            self.assertTrue(cpu.cpu.c)

            # Pushing UP ($08), DOWN ($04), LEFT ($02) past flush right sibling must be free (C=False)
            for facing in (0x08, 0x04, 0x02):
                cpu.put(LINK_FACING, facing)
                cpu.call("IceBlock_IsBlockedAhead_Long", x=0)
                self.assertFalse(cpu.cpu.c, f"perpendicular/away facing ${facing:02X} snagged")
        finally:
            cpu.close()

    def test_4_multiblock_push_state_preservation(self) -> None:
        cpu, _, _ = self._new_cpu()
        try:
            link_speed = self.labels.get("LinkSpeedTbl", LINK_SPEED_TBL) & 0xFFFF
            cpu.clear_ram()
            # Slot 5 still actively pushed (SprTimerA=5); Slot 3's push just expired (SprMiscC=1, SprTimerA=0)
            self._set_sprite(cpu, 5, x=0x0140, y=0x0100)
            cpu.put(SPR_TIMERA + 5, 5)
            self._set_sprite(cpu, 3, x=0x0100, y=0x0100)
            cpu.put(SPR_MISCC + 3, 1)
            cpu.put(SPR_TIMERA + 3, 0)
            cpu.put(PUSH_ACTIONS, 0x84)
            cpu.put(link_speed, 0x04)
            cpu.put(SPR_SLOT, 3)

            # Stub draw/check-active so Sprite_IceBlock_Long executes push header only
            check_active = self.labels.get("Oracle_Sprite_CheckActive", 0x318000)
            cpu.add_rtl_stub(check_active, "Sprite_CheckActive", lambda c: setattr(c.cpu, "c", False))
            cpu.add_rtl_stub(0x06E416, "Sprite_PrepOamCoord", lambda c: None)
            cpu.add_rtl_stub(0x06F864, "Sprite_OAM_AllocateDeferToPlayer", lambda c: (c.word(0x90, 0x0800), c.word(0x92, 0x0A20)))

            cpu.call("Sprite_IceBlock_Long", x=3, db=0x3A)
            # Slot 3 cleared its own SprMiscC but preserved Link's push state because slot 5 is pushed!
            self.assertEqual(cpu.get(SPR_MISCC + 3), 0)
            self.assertEqual(cpu.get(PUSH_ACTIONS), 0x84)
            self.assertEqual(cpu.get(link_speed), 0x04)

            # Once slot 5 stops (SprTimerA=0), clearing slot 3 clears $48 and LinkSpeedTbl
            cpu.put(SPR_TIMERA + 5, 0)
            cpu.put(SPR_MISCC + 3, 1)
            cpu.call("Sprite_IceBlock_Long", x=3, db=0x3A)
            self.assertEqual(cpu.get(PUSH_ACTIONS), 0x00)
            self.assertEqual(cpu.get(link_speed), 0x00)
        finally:
            cpu.close()

    def test_5_sword_reset_and_spawn_occupancy_guard(self) -> None:
        cpu, _, sfx3 = self._new_cpu()
        try:
            cpu.clear_ram()
            # Sibling block 2 parked right at block 0's cached spawn (0x0120, 0x0140)
            self._set_sprite(cpu, 2, x=0x0120, y=0x0140)
            self._set_sprite(cpu, 0, x=0x0160, y=0x0140)
            cpu.put(SPR_MISCD + 0, 0x20)
            cpu.put(SPR_MISCF + 0, 0x01)
            cpu.put(SPR_MISCE + 0, 0x40)
            cpu.put(SPR_MISCG + 0, 0x01)
            cpu.put(SPR_SLOT, 0)

            # Check direct occupancy helper first (same helper used by PitStep)
            cpu.word(0x00, 0x0120)
            cpu.word(0x02, 0x0140)
            cpu.call("IceBlock_FindOverlappingSibling_Long", x=0)
            self.assertTrue(cpu.cpu.c)

            # Stub all callees inside Sprite_IceBlock_Main and hit block 0 with sword damage
            cpu.add_rtl_stub(0x06EA22, "Sprite_ProjectSpeedTowardsEntityLong", lambda c: None)
            cpu.add_rtl_stub(0x06F2AA, "Sprite_CheckDamageFromPlayer", lambda c: setattr(c.cpu, "c", True))
            cpu.add_rtl_stub(self.labels.get("Oracle_Sprite_GetTileAttr", 0x06E87B), "Sprite_GetTileAttr", lambda c: None)
            cpu.add_rtl_stub(self.labels.get("Oracle_Sprite_CheckTileCollision", 0x06E496), "Sprite_CheckTileCollision", lambda c: None)
            cpu.add_rtl_stub(self.labels.get("Oracle_Sprite_Move", 0x06865A), "Sprite_Move", lambda c: None)
            cpu.add_rtl_stub(0x06F129, "Sprite_CheckDamageToPlayerSameLayer", lambda c: setattr(c.cpu, "c", False))
            cpu.call("Sprite_IceBlock_Main", x=0, long_call=False, db=0x3A)
            # Must NOT teleport onto sibling at (0x0120, 0x0140)
            self.assertEqual(self._pos(cpu, 0), (0x0160, 0x0140))

            # Move sibling 2 clear; sword reset now restores cached spawn cleanly
            self._set_sprite(cpu, 2, x=0x0180, y=0x0140)
            cpu.call("Sprite_IceBlock_Main", x=0, long_call=False, db=0x3A)
            self.assertEqual(self._pos(cpu, 0), (0x0120, 0x0140))
        finally:
            cpu.close()

    def test_6_ysorted_oam_draw_order_and_tiles(self) -> None:
        cpu, _, _ = self._new_cpu()
        try:
            cpu.clear_ram()
            # Two active blocks: slot 5 is NORTH (Y=0x0080), slot 1 is SOUTH (Y=0x0090)
            self._set_sprite(cpu, 5, x=0x0050, y=0x0080)
            self._set_sprite(cpu, 1, x=0x0050, y=0x0090)

            # Initialize Region A cursor ($0FE0) after caller's 6-tile slice at $0830,
            # camera ($E2/$E8) = (0,0), and cached coords for calling slot 5.
            cpu.word(0x0FE0, 0x0048)
            cpu.word(0x0090, OAM_BUF + 0x0030)
            cpu.word(0x0092, OAM_HI_BUF + (0x0030 // 4))
            cpu.put(0x0FB3, 0x00)
            cpu.word(0x00E2, 0x0000)
            cpu.word(0x00E8, 0x0000)
            cpu.word(SPR_CACHED_X, 0x0050)
            cpu.word(SPR_CACHED_Y, 0x0080)

            r16 = lambda a: cpu.get(a) | (cpu.get(a + 1) << 8)

            def stub_prep_from_cached(c: pb1.FullRomCpu) -> None:
                c.word(0x00, r16(SPR_CACHED_X) - r16(0x00E2))
                c.word(0x02, r16(SPR_CACHED_Y) - r16(0x00E8))

            cpu.add_rtl_stub(0x06E416, "Sprite_PrepOamCoord", stub_prep_from_cached)
            cpu.add_rtl_stub(0x06F864, "Sprite_OAM_AllocateDeferToPlayer", lambda c: None)

            # Call starting at lower slot 1 -> must defer because higher active slot 5 exists
            cpu.put(SPR_SLOT, 1)
            cpu.call("IceBlock_DrawAllSorted", x=1, long_call=False, db=0x3A)
            self.assertEqual(r16(0x0FE0), 0x0048)

            # Call from highest active slot 5 -> draws south block (slot 1) at $0830..$0847,
            # allocates fresh Region A slice via $0DBA80, draws north block (slot 5) at $0848..$085F,
            # and restores $0FD8/$0FDA to calling slot 5.
            cpu.put(SPR_SLOT, 5)
            cpu.call("IceBlock_DrawAllSorted", x=5, long_call=False, db=0x3A)
            self.assertEqual(r16(0x0FE0), 0x0060)
            self.assertEqual(r16(SPR_CACHED_X), 0x0050)
            self.assertEqual(r16(SPR_CACHED_Y), 0x0080)

            def read_slice(base_off: int) -> set[tuple[int, int, int, int]]:
                return {
                    (
                        cpu.get(OAM_BUF + base_off + i * 4 + 0),
                        cpu.get(OAM_BUF + base_off + i * 4 + 1),
                        cpu.get(OAM_BUF + base_off + i * 4 + 2),
                        cpu.get(OAM_BUF + base_off + i * 4 + 3),
                    )
                    for i in range(6)
                }

            south_tiles = read_slice(0x0030)
            north_tiles = read_slice(0x0048)
            self.assertEqual(
                south_tiles,
                {
                    (0x50, 0x88, 0xE8, 0x25),
                    (0x58, 0x88, 0xE9, 0x25),
                    (0x50, 0x90, 0xF8, 0x25),
                    (0x58, 0x90, 0xF9, 0x25),
                    (0x50, 0x98, 0xE0, 0x25),
                    (0x58, 0x98, 0xF0, 0x25),
                },
            )
            self.assertEqual(
                north_tiles,
                {
                    (0x50, 0x78, 0xE8, 0x25),
                    (0x58, 0x78, 0xE9, 0x25),
                    (0x50, 0x80, 0xF8, 0x25),
                    (0x58, 0x80, 0xF9, 0x25),
                    (0x50, 0x88, 0xE0, 0x25),
                    (0x58, 0x88, 0xF0, 0x25),
                },
            )
        finally:
            cpu.close()

    def test_7_gfx_c6_overlay_buffer_gating_and_bytes(self) -> None:
        cpu, _, _ = self._new_cpu()
        art = ART_4BPP.read_bytes()
        self.assertEqual(len(art), 192)
        try:
            # 1) Outdoors ($1B=0): must write ZERO bytes
            cpu.clear_ram()
            cpu.put(0x7E001B, 0x00)
            cpu.put(0x7E0AA3, 0x69)
            cpu.call("IceBlock_OverlayBuffer", db=0x6B)
            self.assertEqual(cpu.ram[0x11C00:0x12000], bytearray(0x400))

            # 2) Indoors non-$53 spriteset ($0AA3=$5C = uw_28): must write ZERO bytes
            cpu.clear_ram()
            cpu.put(0x7E001B, 0x01)
            cpu.put(0x7E0AA3, 0x5C)
            cpu.call("IceBlock_OverlayBuffer", db=0x6B)
            self.assertEqual(cpu.ram[0x11C00:0x12000], bytearray(0x400))

            # 3) Indoors $0AA3=$69 (uw_41, raw Slot 3=$53): writes exact 192 B
            cpu.clear_ram()
            cpu.put(0x7E001B, 0x01)
            cpu.put(0x7E0AA3, 0x69)
            cpu.call("IceBlock_OverlayBuffer", db=0x6B)
            self.assertEqual(bytes(cpu.ram[0x11D00:0x11D40]), art[0x00:0x40])  # $E8/$E9
            self.assertEqual(bytes(cpu.ram[0x11F00:0x11F40]), art[0x40:0x80])  # $F8/$F9
            self.assertEqual(bytes(cpu.ram[0x11C00:0x11C20]), art[0x80:0xA0])  # $E0
            self.assertEqual(bytes(cpu.ram[0x11E00:0x11E20]), art[0xA0:0xC0])  # $F0
        finally:
            cpu.close()


if __name__ == "__main__":
    unittest.main()
