#!/usr/bin/env python3
"""Compiled 65816 LakeSNES verification suite for the Unified Multi-Dir Minish Portal Engine.

Exercises real Asar-assembled ROM bytes from minish_proto.sfc / Roms/oos168x.sfc:
  1. WRAM allocation ($7ECFBE..$7ECFC9), allocation_ownership.json claim, Bank $62/$5F/$07
     bounds, and zeroing on StartupMasks & FormAbilities_ClearAll.
  2. FeatherFlip_StartExternal / FeatherFlip_ClearExternal ($02C6 bypass for MinishHop),
     Human + Fierce Deity eligibility, and GBC/Minish Pose $1B tumble flip across
     FormAbilities_FrameTick and FormAnim_PoseOamHook (even when $02E0 == 1 pre-Pearl).
  3. Backward compatibility with Shrine of Origins pots ($05, GBC $5D == $17 pre-Pearl),
     retired $00F7 hop frame, $014C-only Pearl receipt, AreaStamp / module cancellation).
  4. Universal Underworld 0x011C & custom $64 detection across rooms (Mushroom Grotto
     0x09/0x0A/0x2A/0x2B, adjacent pots Rm 0x06A separation, Rm 0x065 COLMAPB layer 2,
     Rm 0x054 custom 2x2 $64, and unrelated $27 hookshot block staying solid).
  5. Overworld stump multi-directional N/S/E/W probing (LW 0x78C/0x78D, DW 0x141..0x144),
     grass non-premature trigger guard, LinkState_CheckOWStumpHopRim ($01/$02/$03 passable
     ONLY during Kind==0 && State==2), direct $07DAF2 -> MinishHop_State==1 routing, and
     $8A == $90 / $AD Tile8 0x01D false-positive guards.
  6. 24-frame clockwise spin-charge sparkle windup ($2F = 0->6->2->4, 4f then 2f, $24 bob,
     $0993C2 sparkles, $012F=#$2B chime, input freeze), Minish->Link ResetToLinkGraphics
     target preservation, <22x<24 distance rearm ($80->$84->$00), and MinishScurry lockout.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "Tests"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib  # noqa: E402
from test_shrine_origins import OriginsCpu, _parse_wla_symbols  # noqa: E402

IN_GAME_STATE = 0x7E0010
IN_SUBMODULE = 0x7E0011
FRAME_COUNTER = 0x7E001A
INDOORS = 0x7E001B
LINK_Y = 0x7E0020
LINK_X = 0x7E0022
LINK_Z_LO = 0x7E0024
LINK_Z_HI = 0x7E0025
LINK_VEL_Y = 0x7E0027
LINK_VEL_X = 0x7E0028
LINK_Z_VEL = 0x7E0029
LINK_DIR = 0x7E002F
LINK_TIMER_46 = 0x7E0046
LINK_SUBSTATE_4D = 0x7E004D
LINK_FALL_5B = 0x7E005B
LINK_STATE = 0x7E005D
OW_AREA = 0x7E008A
ROOM_INDEX = 0x7E00A0
LINK_GFX = 0x7E00BC
TILE_PROBE_BD = 0x7E00BD
LINK_LAYER_EE = 0x7E00EE
JOY1_HELD = 0x7E00F0
JOY2_HELD = 0x7E00F2
JOY1_NEW = 0x7E00F4
JOY2_NEW = 0x7E00F6

SFX2 = 0x7E012E
SFX3 = 0x7E012F
CURRENT_MASK = 0x7E02B2
BOUNCE_02C6 = 0x7E02C6
AIR_MAX_Z_02C7 = 0x7E02C7
BUNNY_02E0 = 0x7E02E0
MINISH_PORTAL_TMR = 0x7E07EC
SRAM_GAME_STATE = 0x7EF3C5
FD_OWNED = 0x7EF468

FORM_ANIM_POSE = 0x7ECF60
FORM_ANIM_FRAME = 0x7ECF61
FORM_ANIM_TIMER = 0x7ECF62
MINISH_SCURRY_TMR = 0x7ECF85

MINISH_HOP_STATE = 0x7ECFBE
MINISH_HOP_TIMER = 0x7ECFBF
MINISH_HOP_TARGET_X = 0x7ECFC0
MINISH_HOP_TARGET_Y = 0x7ECFC2
MINISH_HOP_KIND = 0x7ECFC4
MINISH_HOP_STAMP = 0x7ECFC5
MINISH_HOP_ORIG_DIR = 0x7ECFC7
MINISH_HOP_SPIN_PHASE = 0x7ECFC8
MINISH_HOP_FLIP_ACTIVE = 0x7ECFC9

FEATHER_FLIP_MARKER = 0x7FF3F4
FEATHER_FLIP_TIMER = 0x7FF3F6
FEATHER_FLIP_FRAME = 0x7FF3F7
FEATHER_FLIP_ACTIVE = 0x7FF3F9

COLMAP_BASE = 0x7F2000


def _resolve_rom_and_sym() -> tuple[Path, Path]:
    env_rom = os.environ.get("OOS_TEST_ROM")
    env_sym = os.environ.get("OOS_TEST_SYM")
    if env_rom and env_sym:
        return Path(env_rom), Path(env_sym)
    repo_rom = ROOT / "Roms" / "oos168x.sfc"
    repo_sym = ROOT / "Roms" / "oos168x.sym"
    if repo_rom.is_file() and repo_sym.is_file():
        return repo_rom, repo_sym
    raise FileNotFoundError(
        "Expected OOS_TEST_ROM/OOS_TEST_SYM or Roms/oos168x.sfc + .sym"
    )


def _stamp_011c_pot(cpu: OriginsCpu, col0: int, row0: int, *, layer: int = 0) -> None:
    """Write a real 4x4 0x011C pot collision footprint ($27 rim + 2x3 $64) to COLMAP."""
    base = COLMAP_BASE + (0x1000 if layer else 0)
    for dr in range(4):
        for dc in range(4):
            val = 0x64 if (dc in (1, 2) and dr in (0, 1, 2)) else 0x27
            cpu.put(base + ((row0 + dr) * 64 + (col0 + dc)), val)


def _stamp_rect_64(cpu: OriginsCpu, col0: int, row0: int, w: int = 2, h: int = 2, *, layer: int = 0) -> None:
    base = COLMAP_BASE + (0x1000 if layer else 0)
    for dr in range(h):
        for dc in range(w):
            cpu.put(base + ((row0 + dr) * 64 + (col0 + dc)), 0x64)


def _room_org(room_id: int) -> tuple[int, int]:
    return (room_id & 0x0F) * 512, ((room_id >> 4) & 0xFF) * 512


class MinishPortalEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        lib = load_lakesnes_lib()
        if lib is None or find_lakesnes() is None:
            raise unittest.SkipTest("LakeSnes unavailable")
        rom_path, sym_path = _resolve_rom_and_sym()
        cls.lib = lib
        cls.rom = rom_path.read_bytes()
        cls.labels = _parse_wla_symbols(sym_path)

    def _cpu(self) -> OriginsCpu:
        cpu = OriginsCpu(self.lib, self.rom, self.labels)
        cpu.clear_state()
        return cpu

    def _install_ow_grid_stub(self, cpu: OriginsCpu, grid: dict[tuple[int, int], int]):
        """Stub Overworld_GetTileTypeAtLocation ($00882E) using Tile8 (x>>3, y>>3) grid."""
        def _tile_lookup(c: OriginsCpu) -> None:
            py = c.get16(0x7E0000)
            qx8 = c.get16(0x7E0002)
            tile_t = grid.get((qx8, py >> 3), 0x00)
            c.cpu.mf = True
            c.cpu.xf = True
            c.cpu.a = (c.cpu.a & 0xFF00) | (tile_t & 0xFF)
            c.put(0x7E0006, tile_t & 0xFF)  # matches native DP $06 clobber
        cpu.add_stub(0x00882E, "Overworld_GetTileTypeAtLocation", handler=_tile_lookup)

    def _install_transform_stubs(self, cpu: OriginsCpu, *, pre_pearl: bool = False) -> None:
        def _pt(c: OriginsCpu) -> None:
            c.put(0x7E02E1, 0x00)  # CapePoof instant in unit harness
        cpu.add_stub(cpu.sym("PlayerTransform"), "PlayerTransform", handler=_pt)
        cpu.add_stub(cpu.sym("Palette_ArmorAndGloves"), "Palette_ArmorAndGloves")
        cpu.add_stub(0x0993C2, "SparkleAncilla")
        if pre_pearl:
            cpu.put(0x7E0FFF, 0x01)
            cpu.put(SRAM_GAME_STATE, 0x01)

    def test_1_wram_allocation_ownership_and_clears(self) -> None:
        ownership = json.loads((ROOT / "Config" / "allocation_ownership.json").read_text(encoding="utf-8"))
        claims = {c["id"]: c for c in ownership["claims"]}
        self.assertIn("minish_portal_hop_wram_7ecfbe", claims)
        claim = claims["minish_portal_hop_wram_7ecfbe"]
        self.assertEqual((claim["base"], claim["size"]), (0x7ECFBE, 12))

        for name in (
            "MinishPot_Contact", "MinishPot_AdvanceHop", "MinishPot_StillOnPot",
            "MinishPot_Speed", "MinishHop_Launch", "MinishHop_Maintain",
            "MinishHop_ProbePreCollision", "MinishHop_QueueOWFromTick",
            "Origins_PlatformFrame", "ShrinePearl_Receipt",
        ):
            addr = self.labels.get(f"Oracle_{name}") or self.labels.get(name)
            self.assertIsNotNone(addr, f"Missing symbol {name}")
            self.assertTrue(0x628000 <= addr < 0x62C000, f"{name}=${addr:06X} outside Bank $62 low half")

        cpu = self._cpu()
        try:
            # StartupMasks clears all 12 bytes $7ECFBE..$7ECFC9
            for off in range(12):
                cpu.put(MINISH_HOP_STATE + off, 0xA5)
            cpu.call("StartupMasks", db=0x3A, long_call=True, m8=True, x8=True)
            self.assertEqual([cpu.get(MINISH_HOP_STATE + i) for i in range(12)], [0] * 12)

            # FormAbilities_ClearAll clears all 12 bytes $7ECFBE..$7ECFC9
            for off in range(12):
                cpu.put(MINISH_HOP_STATE + off, 0x5A)
            cpu.call("FormAbilities_ClearAll", db=0x6E, long_call=True, m8=True, x8=True)
            self.assertEqual([cpu.get(MINISH_HOP_STATE + i) for i in range(12)], [0] * 12)
        finally:
            cpu.close()

    def test_2_feather_flip_external_and_gbc_minish_pose1b(self) -> None:
        cpu = self._cpu()
        try:
            # Human Link ($00 / $BC=$10) jumping with $02C6==$03:
            cpu.put(SRAM_GAME_STATE, 0x01)
            cpu.put(IN_GAME_STATE, 0x07)
            cpu.put(CURRENT_MASK, 0x00)
            cpu.put(LINK_GFX, 0x10)
            cpu.put(LINK_STATE, 0x02)
            cpu.put(LINK_SUBSTATE_4D, 0x02)
            cpu.put(BOUNCE_02C6, 0x03)
            cpu.put(LINK_DIR, 0x06)

            # Internal FeatherFlip_Start rejects when $02C6 != 0 and MinishHop_FlipActive == 0
            cpu.call("FeatherFlip_Start", db=0x5F, long_call=False, m8=True, x8=True)
            self.assertEqual(cpu.get(FEATHER_FLIP_ACTIVE), 0x00)

            # External FeatherFlip_StartExternal sets MinishHop_FlipActive=1 and arms flip!
            cpu.call("FeatherFlip_StartExternal", db=0x00, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_HOP_FLIP_ACTIVE), 0x01)
            self.assertEqual(cpu.get(FEATHER_FLIP_ACTIVE), 0x01)
            self.assertEqual(cpu.get(FEATHER_FLIP_TIMER), 29)
            cpu.call("FeatherFlip_IsActive", db=0x00, long_call=True, m8=True, x8=True)
            self.assertTrue(cpu.cpu.c)

            # Fierce Deity ($0D / $7EF468=1 / $BC=$7D) also eligible via StartExternal
            cpu.put(CURRENT_MASK, 0x0D)
            cpu.put(FD_OWNED, 0x01)
            cpu.put(LINK_GFX, 0x7D)
            cpu.call("FeatherFlip_StartExternal", db=0x00, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(FEATHER_FLIP_ACTIVE), 0x01)

            # ClearExternal resets everything cleanly
            cpu.call("FeatherFlip_ClearExternal", db=0x00, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(FEATHER_FLIP_ACTIVE), 0x00)
            self.assertEqual(cpu.get(FEATHER_FLIP_TIMER), 0x00)
            self.assertEqual(cpu.get(MINISH_HOP_FLIP_ACTIVE), 0x00)
            cpu.call("FeatherFlip_IsActive", db=0x00, long_call=True, m8=True, x8=True)
            self.assertFalse(cpu.cpu.c)

            # GBC pre-Pearl ($06, $02E0=1) uses Pose $1B + advancing Frame across FrameTick & PoseOamHook!
            cpu.clear_state()
            cpu.put(SRAM_GAME_STATE, 0x01)
            cpu.put(IN_GAME_STATE, 0x07)
            cpu.put(INDOORS, 0x01)
            cpu.word(ROOM_INDEX, 0x0005)
            cpu.put(0x7ECF65, 0x01 ^ 0x05)  # FormAction_AreaKey matching ($1B ^ $8A ^ $A0)
            cpu.put(CURRENT_MASK, 0x06)
            cpu.put(LINK_GFX, 0x3B)
            cpu.put(BUNNY_02E0, 0x01)
            cpu.put(LINK_STATE, 0x17)
            cpu.word(LINK_X, 2610)
            cpu.word(LINK_Y, 156)
            cpu.word(MINISH_HOP_TARGET_X, 2632)
            cpu.word(MINISH_HOP_TARGET_Y, 156)
            cpu.word(MINISH_HOP_STAMP, 0x8005)
            cpu.put(MINISH_HOP_KIND, 0x01)
            cpu.put(MINISH_HOP_STATE, 0x01)

            cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x02)
            self.assertEqual(cpu.get(MINISH_HOP_FLIP_ACTIVE), 0x00)
            self.assertEqual(cpu.get(FORM_ANIM_POSE), 0x1B)
            self.assertEqual(cpu.get(FORM_ANIM_TIMER), 0x02)

            frames_seen = []
            for _ in range(9):
                cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
                cpu.call("FormAbilities_FrameTick", db=0x6E, long_call=True, m8=True, x8=True)
                self.assertEqual(cpu.get(FORM_ANIM_POSE), 0x1B)
                self.assertGreaterEqual(cpu.get(FORM_ANIM_TIMER), 0x01)
                frames_seen.append(cpu.get(FORM_ANIM_FRAME))
            self.assertTrue(len(set(frames_seen)) >= 3, f"Expected advancing Pose $1B frames, got {frames_seen}")

            # FormAnim_PoseOamHook applies Pose $1B even with $02E0 == 1 while MinishHop_State == 2
            cpu.cpu.y = 0x00
            cpu.call("FormAnim_PoseOamHook", db=0x0D, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.cpu.y, 0x1B)

            # Landing clears Pose $1B -> #$FF and Timer -> 0
            cpu.put(LINK_SUBSTATE_4D, 0x00)
            cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x03)
            self.assertEqual(cpu.get(FORM_ANIM_POSE), 0xFF)
            self.assertEqual(cpu.get(FORM_ANIM_TIMER), 0x00)
        finally:
            cpu.close()

    def test_3_shrine_of_origins_compat_pre_pearl_and_cancel(self) -> None:
        cpu = self._cpu()
        try:
            self._install_transform_stubs(cpu, pre_pearl=True)
            cpu.put(SRAM_GAME_STATE, 0x01)
            cpu.put(IN_GAME_STATE, 0x07)
            cpu.put(INDOORS, 0x01)
            cpu.word(ROOM_INDEX, 0x0005)
            # Shrine $05 pot footprints
            _stamp_011c_pot(cpu, 46, 15)  # center (2936, 116)
            _stamp_011c_pot(cpu, 8, 20)   # center (2632, 156)
            _stamp_011c_pot(cpu, 20, 20)  # center (2728, 156)

            cpu.put(CURRENT_MASK, 0x06)  # Pre-Pearl GBC Link ($5D == $17)
            cpu.put(LINK_GFX, 0x3B)
            cpu.put(LINK_STATE, 0x17)
            cpu.put(JOY1_HELD, 0x01)
            for pot_cell, exp_x, exp_y in (
                (15 * 64 + 46, 2936, 116),
                (20 * 64 + 8, 2632, 156),
                (20 * 64 + 20, 2728, 156),
            ):
                cpu.put(MINISH_HOP_STATE, 0x00)
                cpu.put(MINISH_PORTAL_TMR, 0x00)
                cpu.put(LINK_SUBSTATE_4D, 0x00)
                cpu.put(LINK_STATE, 0x17)
                cpu.word(TILE_PROBE_BD, pot_cell)
                cpu.call("MinishPot_Contact", db=0x62, long_call=True, m8=False, x8=False)
                self.assertTrue(cpu.cpu.c)
                self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x01)
                self.assertEqual((cpu.get16(MINISH_HOP_TARGET_X), cpu.get16(MINISH_HOP_TARGET_Y)), (exp_x, exp_y))

            # Origins_PlatformFrame is a retired no-op ($00F7 returned to Wind Tribe Temple):
            # no $60..$66 hop timer is armed in $00F7.
            for name in ("Origins_HopBand", "Origins_HopEnd"):
                self.assertNotIn(f"Oracle_{name}", self.labels)
                self.assertNotIn(name, self.labels)
            cpu.put(MINISH_HOP_STATE, 0x00)
            cpu.put(MINISH_PORTAL_TMR, 0x00)
            cpu.word(ROOM_INDEX, 0x00F7)
            cpu.put(CURRENT_MASK, 0x05)
            cpu.put(LINK_STATE, 0x00)
            cpu.put(JOY1_HELD, 0x01)
            cpu.word(LINK_Y, 0x1F78)
            cpu.word(LINK_X, 0x0F48)
            cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
            cpu.call("Origins_PlatformFrame", db=0x62, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_PORTAL_TMR), 0x00)

            # ShrinePearl_Receipt clears bunny/Minish graphics ONLY in OOSR $014C (not $00F7).
            cpu.add_stub(cpu.sym("ResetToLinkGraphics"), "ResetToLinkGraphics")
            for room_id, want_reset in ((0x00F7, False), (0x014C, True)):
                cpu.stub_hits.clear()
                cpu.put(0x7E0056, 0x01)
                cpu.put(INDOORS, 0x01)
                cpu.word(ROOM_INDEX, room_id)
                cpu.put(CURRENT_MASK, 0x05)
                cpu.put(0x7EF357, 0x01)  # MoonPearl
                cpu.put(0x7EF3CA, 0x40)  # SavedWorld
                cpu.put(BUNNY_02E0, 0x01)
                cpu.call("ShrinePearl_Receipt", db=0x09, y=0x1F, long_call=True, m8=True, x8=True)
                self.assertEqual(cpu.get(0x7E0056), 0x00)
                if want_reset:
                    self.assertEqual(cpu.get(BUNNY_02E0), 0x00)
                    self.assertIn("ResetToLinkGraphics", cpu.stub_hits)
                else:
                    self.assertEqual(cpu.get(BUNNY_02E0), 0x01)
                    self.assertNotIn("ResetToLinkGraphics", cpu.stub_hits)

            # AreaStamp mismatch mid-hop cancels cleanly & disarms flip/pose
            cpu.word(ROOM_INDEX, 0x0005)
            cpu.put(MINISH_HOP_STATE, 0x02)
            cpu.put(MINISH_HOP_KIND, 0x01)
            cpu.word(MINISH_HOP_STAMP, 0x8005)
            cpu.put(MINISH_HOP_FLIP_ACTIVE, 0x01)
            cpu.put(FORM_ANIM_POSE, 0x1B)
            cpu.put(MINISH_PORTAL_TMR, 0x40)
            cpu.word(ROOM_INDEX, 0x00F7)  # room changed!
            cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
            self.assertEqual([cpu.get(MINISH_HOP_STATE + i) for i in range(12)], [0] * 12)
            self.assertEqual(cpu.get(MINISH_PORTAL_TMR), 0x00)
            self.assertEqual(cpu.get(FORM_ANIM_POSE), 0xFF)
        finally:
            cpu.close()

    def test_4_universal_underworld_pots_grotto_6a_l2_and_unrelated_27(self) -> None:
        cpu = self._cpu()
        try:
            self._install_transform_stubs(cpu)
            cpu.add_stub(0x07DDE1, "HookshotSolid", rts=True)
            cpu.add_stub(0x07DDE5, "HookshotAllow", rts=True)

            # Mushroom Grotto rooms 0x09, 0x0A, 0x2A, 0x2B: N/S/E/W pre-collision & collision
            for room in (0x0009, 0x000A, 0x002A, 0x002B):
                rx, ry = _room_org(room)
                _stamp_011c_pot(cpu, 16, 16)
                exp_x = rx + 16 * 8 + 8   # pot col=16..19 -> $64 17..18 -> mid=18*8-8 = 16*8+8
                exp_y = ry + 16 * 8 + 4   # pot row=16..19 -> $64 16..18 -> mid=17.5*8-16 = 16*8-4? Wait:
                # ((16+18+1)*4)-16 = 35*4-16 = 140-16 = 124 = 16*8 - 4
                exp_y = ry + 16 * 8 - 4
                pot_left = rx + 16 * 8
                pot_top = ry + 16 * 8

                approaches = (
                    ("N", pot_left + 8, pot_top - 24, 0x04),      # above mouth (Y+24=pot_top), hold Down
                    ("S", pot_left + 8, pot_top + 24, 0x08),      # flush below south rim (Y+7=pot_top+31), hold Up
                    ("W", pot_left - 16, pot_top + 4, 0x01),      # left of west rim (X+16=pot_left), hold Right
                    ("E", pot_left + 32, pot_top + 4, 0x02),      # right of east rim (X-1=pot_left+31), hold Left
                )
                for label, lx, ly, dpad in approaches:
                    with self.subTest(room=f"0x{room:02X}", dir=label):
                        cpu.clear_state()
                        _stamp_011c_pot(cpu, 16, 16)
                        cpu.put(SRAM_GAME_STATE, 0x01)
                        cpu.put(IN_GAME_STATE, 0x07)
                        cpu.put(INDOORS, 0x01)
                        cpu.word(ROOM_INDEX, room)
                        cpu.put(CURRENT_MASK, 0x00)
                        cpu.put(LINK_GFX, 0x10)
                        cpu.word(LINK_X, lx)
                        cpu.word(LINK_Y, ly)
                        cpu.put(JOY1_HELD, dpad)
                        cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
                        self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x01)
                        self.assertEqual(
                            (cpu.get16(MINISH_HOP_TARGET_X), cpu.get16(MINISH_HOP_TARGET_Y)),
                            (exp_x, exp_y),
                        )

            # Rm 0x06A adjacent pots at c=24,r=10 and c=30,r=10 must stay completely distinct!
            cpu.clear_state()
            rx, ry = _room_org(0x006A)
            _stamp_011c_pot(cpu, 24, 10)
            _stamp_011c_pot(cpu, 30, 10)
            cpu.put(SRAM_GAME_STATE, 0x01)
            cpu.put(IN_GAME_STATE, 0x07)
            cpu.put(INDOORS, 0x01)
            cpu.word(ROOM_INDEX, 0x006A)
            cpu.put(JOY1_HELD, 0x01)
            cpu.word(TILE_PROBE_BD, 10 * 64 + 27)  # Pot A right rim
            cpu.call("MinishPot_Contact", db=0x62, long_call=True, m8=False, x8=False)
            self.assertTrue(cpu.cpu.c)
            self.assertEqual(cpu.get16(MINISH_HOP_TARGET_X), rx + 24 * 8 + 8)

            cpu.put(MINISH_HOP_STATE, 0x00)
            cpu.put(MINISH_PORTAL_TMR, 0x00)
            cpu.word(TILE_PROBE_BD, 10 * 64 + 30)  # Pot B left rim
            cpu.call("MinishPot_Contact", db=0x62, long_call=True, m8=False, x8=False)
            self.assertTrue(cpu.cpu.c)
            self.assertEqual(cpu.get16(MINISH_HOP_TARGET_X), rx + 30 * 8 + 8)

            # Rm 0x065 Layer 2 (COLMAPB $7F3000 -> $BD bit $1000) & Rm 0x054 custom 2x2 $64
            cpu.clear_state()
            rx65, ry65 = _room_org(0x0065)
            _stamp_011c_pot(cpu, 20, 20, layer=1)
            cpu.put(SRAM_GAME_STATE, 0x01)
            cpu.put(IN_GAME_STATE, 0x07)
            cpu.put(INDOORS, 0x01)
            cpu.word(ROOM_INDEX, 0x0065)
            cpu.put(LINK_LAYER_EE, 0x01)
            cpu.put(JOY1_HELD, 0x08)
            cpu.word(TILE_PROBE_BD, 0x1000 | (23 * 64 + 21))
            cpu.call("MinishPot_Contact", db=0x62, long_call=True, m8=False, x8=False)
            self.assertTrue(cpu.cpu.c)
            self.assertEqual(
                (cpu.get16(MINISH_HOP_TARGET_X), cpu.get16(MINISH_HOP_TARGET_Y)),
                (rx65 + 20 * 8 + 8, ry65 + 20 * 8 - 4),
            )

            cpu.clear_state()
            rx54, ry54 = _room_org(0x0054)
            _stamp_rect_64(cpu, 15, 48, 2, 2)
            cpu.put(SRAM_GAME_STATE, 0x01)
            cpu.put(IN_GAME_STATE, 0x07)
            cpu.put(INDOORS, 0x01)
            cpu.word(ROOM_INDEX, 0x0054)
            cpu.put(JOY1_HELD, 0x04)
            cpu.word(TILE_PROBE_BD, 48 * 64 + 15)
            cpu.call("MinishPot_Contact", db=0x62, long_call=True, m8=False, x8=False)
            self.assertTrue(cpu.cpu.c)
            self.assertEqual(
                (cpu.get16(MINISH_HOP_TARGET_X), cpu.get16(MINISH_HOP_TARGET_Y)),
                (rx54 + 15 * 8, ry54 + 48 * 8 - 8),
            )

            # Unrelated $27 block with NO nearby $64 stays solid ($DDE1)!
            cpu.clear_state()
            cpu.put(COLMAP_BASE + 12 * 64 + 12, 0x27)
            cpu.put(SRAM_GAME_STATE, 0x01)
            cpu.put(IN_GAME_STATE, 0x07)
            cpu.put(INDOORS, 0x01)
            cpu.word(ROOM_INDEX, 0x0012)
            cpu.put(JOY1_HELD, 0x01)
            cpu.word(TILE_PROBE_BD, 12 * 64 + 12)
            cpu.call("LinkState_CheckForMinishPotRim", db=0x07, long_call=False, m8=False, x8=False)
            self.assertEqual(cpu.stub_hits, ["HookshotSolid"])
            self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x00)
        finally:
            cpu.close()

    def test_5_overworld_stumps_nsew_rim_passability_and_false_positive_guards(self) -> None:
        cpu = self._cpu()
        try:
            self._install_transform_stubs(cpu)
            cpu.add_stub(0x07DC50, "OWStandardSolid", rts=True)

            # Light World 0x78C + 0x78D stump at Map16 origin (X0=256, Y0=256 -> tile8 col 32, row 32):
            # 0x78C (col 30..31, row 32..33): TL=$01, TR=$01, BL=$01, BR=$00
            # 0x78D (col 32..33, row 32..33): TL=$01, TR=$01, BL=$64 (qx=256, qy=264 -> c=32,r=33), BR=$00
            lw_grid = {
                (30, 32): 0x01, (31, 32): 0x01, (32, 32): 0x01, (33, 32): 0x01,
                (30, 33): 0x01, (31, 33): 0x00, (32, 33): 0x64, (33, 33): 0x00,
            }
            lw_qx, lw_qy = 256, 264  # target = (252, 256)

            for label, lx, ly, dpad in (
                ("LW_N", 252, 256 - 25, 0x04),      # feet Y+24=255 -> row 31 open? wait: row 32 is Y=256..263 -> Y+24=256 => ly=232
                ("LW_N_edge", 244, 232, 0x04),      # pushing Down into LW 0x78C/0x78D north $01 rim
                ("LW_S", 252, 265, 0x08),           # Y+7 = 272? Wait: row 33 is Y=264..271 -> Y+7=264 => ly=257
                ("LW_W_78C", 240 - 16, 252, 0x01),  # X+16=240 -> col 30 row 33 ($01 on 0x78C!)
                ("LW_E", 264, 252, 0x02),           # X-1=263 -> col 32 row 33 ($64!)
            ):
                if label == "LW_N":
                    lx, ly = 252, 232  # Y+24 = 256 (row 32 = $01!)
                if label == "LW_S":
                    lx, ly = 252, 257  # Y+7 = 264 (row 33 = $64!)
                with self.subTest(case=label):
                    cpu.clear_state()
                    self._install_ow_grid_stub(cpu, lw_grid)
                    cpu.put(SRAM_GAME_STATE, 0x01)
                    cpu.put(IN_GAME_STATE, 0x09)
                    cpu.put(INDOORS, 0x00)
                    cpu.put(OW_AREA, 0x28)
                    cpu.put(CURRENT_MASK, 0x00)
                    cpu.put(LINK_GFX, 0x10)
                    cpu.word(LINK_X, lx)
                    cpu.word(LINK_Y, ly)
                    cpu.put(JOY1_HELD, dpad)
                    cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
                    self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x01)
                    self.assertEqual(cpu.get(MINISH_HOP_KIND), 0x00)
                    self.assertEqual(
                        (cpu.get16(MINISH_HOP_TARGET_X), cpu.get16(MINISH_HOP_TARGET_Y)),
                        (lw_qx - 4, lw_qy - 8),
                    )

            # Must NOT jump prematurely from 16px away across open $00 grass!
            cpu.clear_state()
            self._install_ow_grid_stub(cpu, lw_grid)
            cpu.put(SRAM_GAME_STATE, 0x01)
            cpu.put(IN_GAME_STATE, 0x09)
            cpu.put(OW_AREA, 0x28)
            cpu.word(LINK_X, 200)  # X+16=216 -> pure $00 grass
            cpu.word(LINK_Y, 252)
            cpu.put(JOY1_HELD, 0x01)
            cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x00)

            # Dark World 0x141..0x144 stump: $64 at (32,32) = (256,256), north rim (32,31)=$01, east (34,32)=$01
            dw_grid = {
                (31, 31): 0x01, (32, 31): 0x01, (33, 31): 0x01,
                (31, 32): 0x00, (32, 32): 0x64, (33, 32): 0x00, (34, 32): 0x01,
            }
            for label, lx, ly, dpad in (
                ("DW_N", 252, 224, 0x04),  # Y+24=248 (row 31 = $01)
                ("DW_S", 252, 249, 0x08),  # Y+7=256 (row 32 = $64)
                ("DW_E", 273, 240, 0x02),  # X-1=272 (col 34 row 32 = $01 on 0x143)
                ("DW_W", 240, 240, 0x01),  # X+16=256 (col 32 row 32 = $64)
            ):
                with self.subTest(case=label):
                    cpu.clear_state()
                    self._install_ow_grid_stub(cpu, dw_grid)
                    cpu.put(SRAM_GAME_STATE, 0x01)
                    cpu.put(IN_GAME_STATE, 0x09)
                    cpu.put(OW_AREA, 0x50)
                    cpu.word(LINK_X, lx)
                    cpu.word(LINK_Y, ly)
                    cpu.put(JOY1_HELD, dpad)
                    cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
                    self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x01)
                    self.assertEqual(
                        (cpu.get16(MINISH_HOP_TARGET_X), cpu.get16(MINISH_HOP_TARGET_Y)),
                        (256 - 4, 256 - 8),
                    )

            # LinkState_CheckOWStumpHopRim ($07DA2C): passable ONLY in Kind==0 && State==2
            for kind, state, expect_solid in (
                (0, 0, True),
                (0, 1, True),
                (0, 2, False),
                (0, 3, True),
                (0, 4, True),
                (1, 2, True),
            ):
                cpu.stub_hits.clear()
                cpu.put(MINISH_HOP_KIND, kind)
                cpu.put(MINISH_HOP_STATE, state)
                cpu.call("LinkState_CheckOWStumpHopRim", db=0x07, long_call=False, m8=False, x8=False)
                if expect_solid:
                    self.assertEqual(cpu.stub_hits, ["OWStandardSolid"], f"({kind},{state}) should be solid")
                else:
                    self.assertEqual(cpu.stub_hits, [], f"({kind},{state}) should pass")

            # Direct OW $64 via $07DAF2 -> MinishPortal_Tick queues State=1 (no instant snap!)
            cpu.clear_state()
            self._install_transform_stubs(cpu)
            self._install_ow_grid_stub(cpu, lw_grid)
            cpu.put(SRAM_GAME_STATE, 0x01)
            cpu.put(IN_GAME_STATE, 0x09)
            cpu.put(OW_AREA, 0x28)
            cpu.put(FRAME_COUNTER, 0x07)
            cpu.word(LINK_X, 252)
            cpu.word(LINK_Y, 248)  # center (260, 264) -> col 32, row 33 ($64)
            cpu.call("LinkState_CheckForMinishForm", db=0x07, long_call=False, m8=False, x8=False)
            self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x01)
            self.assertNotIn("PlayerTransform", cpu.stub_hits)

            # CRITICAL FALSE-POSITIVE GUARDS: $8A == $90 (Zora arch) & $AD (Kydrog ship)
            for bad_area in (0x90, 0xAD):
                with self.subTest(bad_area=f"0x{bad_area:02X}"):
                    cpu.clear_state()
                    self._install_transform_stubs(cpu)
                    self._install_ow_grid_stub(cpu, lw_grid)
                    cpu.put(SRAM_GAME_STATE, 0x01)
                    cpu.put(IN_GAME_STATE, 0x0B)
                    cpu.put(OW_AREA, bad_area)
                    cpu.put(FRAME_COUNTER, 0x09)
                    cpu.word(LINK_X, 252)
                    cpu.word(LINK_Y, 257)
                    cpu.put(JOY1_HELD, 0x08)
                    cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
                    self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x00)
                    cpu.word(LINK_Y, 248)
                    cpu.call("LinkState_CheckForMinishForm", db=0x07, long_call=False, m8=False, x8=False)
                    self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x00)
                    self.assertNotIn("PlayerTransform", cpu.stub_hits)
        finally:
            cpu.close()

    def test_6_full_lifecycle_spin_charge_sparkle_grow_preserve_rearm_and_scurry_lock(self) -> None:
        cpu = self._cpu()
        try:
            self._install_transform_stubs(cpu)
            lw_grid = {
                (30, 32): 0x01, (31, 32): 0x01, (32, 32): 0x01, (33, 32): 0x01,
                (30, 33): 0x01, (31, 33): 0x00, (32, 33): 0x64, (33, 33): 0x00,
            }
            self._install_ow_grid_stub(cpu, lw_grid)

            # Start as Minish ($05) growing back on LW 0x78D so ResetToLinkGraphics + FormAbilities_ClearAll runs!
            cpu.put(SRAM_GAME_STATE, 0x01)
            cpu.put(IN_GAME_STATE, 0x09)
            cpu.put(OW_AREA, 0x28)
            cpu.put(CURRENT_MASK, 0x05)
            cpu.put(LINK_GFX, 0x39)
            cpu.put(LINK_DIR, 0x04)  # facing Left originally
            cpu.word(LINK_X, 252)
            cpu.word(LINK_Y, 232)
            cpu.put(JOY1_HELD, 0x04)

            # 1) Probe -> State 1
            cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x01)

            # MinishScurry B-press must be blocked while MinishHop_State != 0!
            cpu.put(JOY1_NEW, 0x80)
            cpu.call("FormAbilities_HandleBButton", db=0x6E, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_SCURRY_TMR), 0x00)

            # 2) Launch -> State 2 (Pose $1B for Minish, SFX $012E=$01, steered toward (252,256))
            cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x02)
            self.assertEqual(cpu.get(SFX2), 0x01)
            self.assertEqual(cpu.get(FORM_ANIM_POSE), 0x1B)

            # Land -> State 3 (24f spin windup, SFX3=#$2B chime, centered at (252,256))
            cpu.put(LINK_SUBSTATE_4D, 0x00)
            cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x03)
            self.assertEqual(cpu.get(MINISH_HOP_TIMER), 24)
            self.assertEqual(cpu.get(SFX3), 0x2B)
            self.assertEqual((cpu.get16(LINK_X), cpu.get16(LINK_Y)), (252, 256))

            # 3) Run all 24 frames of State 3: verify clockwise $2F rotation, input lock, $24 bob, sparkles, and ResetToLinkGraphics preservation!
            dirs = []
            bobs = set()
            for tick in range(24):
                cpu.put(JOY1_HELD, 0xFF)  # Start+Select+Dpad+Y+B held; Dpad/Y/B must be masked off, Start/Select kept!
                cpu.put(JOY2_HELD, 0xC0)
                cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
                dirs.append(cpu.get(LINK_DIR))
                if tick < 23:
                    self.assertEqual(cpu.get(JOY1_HELD), 0x30)  # Start/Select preserved, walk+B/Y masked!
                    self.assertEqual(cpu.get(JOY2_HELD), 0x00)
                    bobs.add(cpu.get(LINK_Z_LO))
            expected_dirs = [
                0, 0, 0, 0,
                6, 6, 6, 6,
                2, 2, 2, 2,
                4, 4, 0, 0, 6, 6, 2, 2, 4, 4, 0,
                4,  # tick 23 finishes transform & restores MinishHop_OrigDir ($04)
            ]
            self.assertEqual(dirs, expected_dirs)
            self.assertEqual(bobs, {0x00, 0x02})
            self.assertEqual(cpu.stub_hits.count("SparkleAncilla"), 6)
            self.assertIn("PlayerTransform", cpu.stub_hits)

            # Even though Minish -> Link called ResetToLinkGraphics -> FormAbilities_ClearAll,
            # State 3->4 preserved Target=(252,256), LinkX/Y=(252,256), MinishPortalTimer=$80, OrigDir=4!
            self.assertEqual(cpu.get(CURRENT_MASK), 0x00)
            self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x04)
            self.assertEqual(cpu.get(MINISH_HOP_TIMER), 0x06)
            self.assertEqual(cpu.get(MINISH_PORTAL_TMR), 0x80)
            self.assertEqual((cpu.get16(MINISH_HOP_TARGET_X), cpu.get16(MINISH_HOP_TARGET_Y)), (252, 256))
            self.assertEqual((cpu.get16(LINK_X), cpu.get16(LINK_Y)), (252, 256))
            self.assertEqual(cpu.get(LINK_DIR), 0x04)

            # 4) 6 settle frames -> State 0, Timer stays $80 while within <22x<24 of (252,256)
            for _ in range(6):
                cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x00)
            self.assertEqual(cpu.get(MINISH_PORTAL_TMR), 0x80)

            # Standing inside reach (<22 x <24) at LW 0x78D keeps Timer == $80 forever
            cpu.word(LINK_X, 252 + 18)
            cpu.word(LINK_Y, 256)
            for _ in range(6):
                cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
                self.assertEqual(cpu.get(MINISH_PORTAL_TMR), 0x80)

            # Walking past reach (dx=24) rearms cleanly after 4 eligible frames ($80->$81->$82->$83->$00)
            cpu.word(LINK_X, 252 + 24)
            for expected in (0x81, 0x82, 0x83, 0x00):
                cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
                self.assertEqual(cpu.get(MINISH_PORTAL_TMR), expected)
            self.assertEqual(cpu.get16(MINISH_HOP_TARGET_X), 0x0000)
            self.assertEqual(cpu.get16(MINISH_HOP_TARGET_Y), 0x0000)
        finally:
            cpu.close()


if __name__ == "__main__":
    unittest.main()
