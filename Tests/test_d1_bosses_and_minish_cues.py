#!/usr/bin/env python3
"""Focused verification tests for Root Nexus + D1 bosses, Helmet ChuChu miniboss,
and Minish pass-through ($65) vs transporting (MinishDoor_WarpTable) wall cues.
"""
from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts/Generate"))
sys.path.insert(0, str(ROOT / "Scripts/Proposals"))
sys.path.insert(0, str(ROOT / "Tests"))

import _test_rom  # noqa: E402
import stage_d1_enemies_and_miniboss as d1_stager  # noqa: E402
import stage_dungeon_overhaul_20261123 as p2  # noqa: E402
import test_bosses_sfx_polish as bsp  # noqa: E402

BASE_ROM = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")


class TestD1EnemiesAndMinibossStager(unittest.TestCase):
    def test_protected_paths_refused(self) -> None:
        for target in (
            BASE_ROM,
            Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc"),
            Path("/Users/scawful/Zelda/DevBuilds/Latest/Oracle - Latest.sfc"),
        ):
            with self.assertRaises(PermissionError):
                d1_stager.check_protected_write_path(target)

    @staticmethod
    def _synthetic_sprite_rom(
        spr5b: list[tuple[int, int, int, int, int]],
        spr3b: list[tuple[int, int, int, int, int]],
    ) -> bytes:
        buf = bytearray(0x04E000)
        for rid, ptr16, sprites in (
            (0x005B, 0xD600, spr5b),
            (0x003B, 0xD680, spr3b),
        ):
            struct.pack_into("<H", buf, p2.SPRITE_PTR_TABLE_PC + rid * 2, ptr16)
            pc = p2.snes_to_pc(0x090000 | ptr16)
            buf[pc] = 0x00
            pos = pc + 1
            for sid, x, y, sub, layer in sprites:
                buf[pos] = ((layer & 1) << 7) | (((sub >> 2) & 0x03) << 5) | (y & 0x1F)
                buf[pos + 1] = ((sub & 0x03) << 5) | (x & 0x1F)
                buf[pos + 2] = sid & 0xFF
                pos += 3
            buf[pos] = 0xFF
        return bytes(buf)

    def _assert_d1_miniboss_room_contract(self, rom: bytes, label: str) -> None:
        _, spr5b = d1_stager._read_room_sprites(rom, 0x005B)
        self.assertIn(
            d1_stager.GIANT_CHUCHU_5B,
            spr5b,
            f"{label}: room $005B missing Giant Helmet ChuChu {d1_stager.GIANT_CHUCHU_5B}",
        )
        _, spr3b = d1_stager._read_room_sprites(rom, 0x003B)
        self.assertFalse(
            any(sid == 0x05 and sub == 1 for sid, _, _, sub, _ in spr3b),
            f"{label}: legacy Giant Helmet ChuChu ($05 sub 1) still in room $003B",
        )

    def test_stage_005b_giant_chuchu_and_puffshroom_rooms(self) -> None:
        """Read-only D1 miniboss placement contract on the selected ROM.

        GIANT_CHUCHU_5B was promoted to live room $005B on 2026-12-01 (D1 v4),
        so asserting that the frozen legacy stager still adds it fails on
        current ROMs. Verify the promoted Bank $09 sprite-table contract
        read-only instead (with synthetic failing examples and a control).
        """
        # Failing examples: missing $5B miniboss or legacy $3B SE miniboss.
        with self.assertRaises(AssertionError):
            self._assert_d1_miniboss_room_contract(
                self._synthetic_sprite_rom([], []),
                "synthetic-missing-5b",
            )
        with self.assertRaises(AssertionError):
            self._assert_d1_miniboss_room_contract(
                self._synthetic_sprite_rom([d1_stager.GIANT_CHUCHU_5B], [(0x05, 22, 24, 1, 0)]),
                "synthetic-legacy-3b",
            )
        # Unchanged control: $5B holds Giant Helmet ChuChu and $3B has none.
        self._assert_d1_miniboss_room_contract(
            self._synthetic_sprite_rom([d1_stager.GIANT_CHUCHU_5B], [(0xB1, 10, 10, 0, 0)]),
            "synthetic-control",
        )

        # Read-only check against OOS_TEST_ROM (or local fallback ROM).
        rom_path = _test_rom.selected_rom(BASE_ROM, ROOT / "Roms/oos168.sfc")
        if rom_path is not None:
            self._assert_d1_miniboss_room_contract(rom_path.read_bytes(), str(rom_path))


class TestHelmetChuchuAndMinishCuesCompiled(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = bsp.get_lakesnes_lib()
        if cls.lib is None or bsp.find_asar() is None:
            return
        src = (ROOT / "Sprites/Enemies/helmet_chuchu.asm").read_text(encoding="utf-8")
        src_giant = (ROOT / "Sprites/Enemies/giant_helmet_chuchu.asm").read_text(encoding="utf-8")
        # Strip base-ROM assertion for synthetic test ROM
        src = src.replace(
            'assert read1($00DD04) == $1E || read1($00DD04) == $3D, "Dungeon spriteset 43 Slot 1 moved"',
            '; synthetic ROM',
        )
        harness = f"""
lorom
!DISABLE_ITEMS = 0
incsrc "Util/macros.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"
{bsp.JUMP_TABLE_LOCAL_ASM}
org $06FFF8
  RTL
Sword = $7EF359
Sprite_CheckActive = $32F000
Sprite_Move = $32F004
Sprite_DamageFlash_Long = $32F008
Sprite_BounceFromTileCollision = $32F00C
Sprite_CheckIfRecoiling = $32F010
Sprite_MoveAltitude = $32F014
BigChuchu_CheckGustInhale_Long = $32F018
D1BossGfx_ResetOnPrep = $32F01C
D1BossGfx_EnsureLoaded = $32F020
NewMainSprFunction = $06FFF8
NewSprPrepFunction = $068EB9
org $308000
NewSprRoutinesLong:
  fill $300
NewSprPrepRoutinesLong:
  fill $300
org $318000
{src}
org $328000
{src_giant}
"""
        cls.rom, cls.labels = bsp.assemble_snippet(harness)

    def _make_harness(self) -> bsp.CpuHarness:
        if self.lib is None or bsp.find_asar() is None:
            self.skipTest("LakeSnes or asar unavailable")
        h = bsp.CpuHarness(self.lib, self.rom, self.labels, default_db=0x31)
        self.spawned: list[tuple[int, int]] = []
        self.next_slot = 15

        def stub_spawn(fx):
            slot = self.next_slot
            self.next_slot -= 1
            fx.put(0x0DD0 + slot, 9)
            fx.put(0x0E20 + slot, fx.cpu.a & 0xFF)
            fx.cpu.y = slot
            fx.cpu.n = False
            self.spawned.append((slot, fx.cpu.a & 0xFF))

        self.oam_region_a_bytes: list[int] = []
        self.defer_to_player_calls: int = 0

        def stub_region_a(fx):
            self.oam_region_a_bytes.append(fx.cpu.a & 0xFF)
            fx.put16(0x90, 0x0830)
            fx.put16(0x92, 0x0A2C)

        def stub_defer(fx):
            self.defer_to_player_calls += 1

        for name, fn in (
            ("Sprite_CheckActive", lambda fx: setattr(fx.cpu, "c", True)),
            ("Sprite_Move", None),
            ("Sprite_DamageFlash_Long", None),
            ("Sprite_CheckDamageFromPlayer", None),
            ("Sprite_CheckDamageToPlayer", None),
            ("Sprite_CheckDamageToPlayerSameLayer", None),
            ("Sprite_SpawnDynamically", stub_spawn),
            ("Sprite_PrepOamCoord", lambda fx: (setattr(fx.cpu, "c", False), fx.put16(0x00, 0x0080), fx.put16(0x02, 0x0080))),
            ("Sprite_OAM_AllocateDeferToPlayer", stub_defer),
            ("OAM_AllocateFromRegionA", stub_region_a),
            ("Sprite_DrawShadow", None),
            ("Sprite_CheckTileCollision", lambda fx: (setattr(fx.cpu, "a", 0), setattr(fx.cpu, "z", True))),
            ("Sprite_BounceFromTileCollision", None),
            ("Sprite_PlayerCantPassThrough", None),
            ("Sprite_CheckIfRecoiling", None),
            ("Sprite_CheckIfLifted", None),
            ("ThrownSprite_TileAndSpriteInteraction_long", None),
            ("Sprite_MoveAltitude", None),
            ("Sprite_ApplySpeedTowardsPlayer", None),
            ("Sprite_ProjectSpeedTowardsPlayer", lambda fx: (fx.put(0x00, 12), fx.put(0x01, 14))),
            ("Sprite_ProjectSpeedTowardsEntityLong", None),
            ("Sprite_SetSpawnedCoordinates", None),
            ("GetRandomInt", lambda fx: setattr(fx.cpu, "a", 0)),
            ("Sound_SetSfx2PanLong", lambda fx: fx.sfx2.append(fx.cpu.a & 0xFF)),
            ("Sound_SetSfx3PanLong", lambda fx: fx.sfx3.append(fx.cpu.a & 0xFF)),
            ("BigChuchu_CheckGustInhale_Long", lambda fx: setattr(fx.cpu, "c", False)),
            ("D1BossGfx_ResetOnPrep", None),
            ("D1BossGfx_EnsureLoaded", None),
        ):
            h.add_stub(h.addr(name), name, fn)
        h.add_stub(0x800000 | h.addr("BigChuchu_CheckGustInhale_Long"), "BigChuchu_CheckGustInhale_Long", lambda fx: setattr(fx.cpu, "c", False))
        h.add_stub(0x800000 | h.addr("D1BossGfx_ResetOnPrep"), "D1BossGfx_ResetOnPrep", None)
        h.add_stub(0x800000 | h.addr("D1BossGfx_EnsureLoaded"), "D1BossGfx_EnsureLoaded", None)
        return h

    def test_regular_helmet_chuchu_gust_jar_pops_helmet(self) -> None:
        h = self._make_harness()
        # Green Helmet ChuChu (Action 0) at (120, 100), Link facing Right ($06) at (80, 100)
        h.put(0x0DD0, 9)
        h.put(0x0E30, 0)  # Subtype 0
        h.put(0x0D80, 0)  # GreenChuchu_Helmet
        h.put(0x0D10, 120); h.put(0x0D30, 0)  # SprX/XH
        h.put(0x0D00, 100); h.put(0x0D20, 0)  # SprY/YH
        h.put16(0x22, 80); h.put16(0x20, 100)
        h.put(0x0273, 1)  # Gust Jar inhaling
        h.put(0x0276, 2)  # Tier 2 -> pops in 4 frames
        h.put(0x0277, 6)  # Facing Right

        for frame in range(4):
            h.put(0x1A, frame)
            h.call_jsr(h.addr("Sprite_HelmetChuchu_Main"), x=0)
        self.assertEqual(h.get(0x0D80), 1, "Gust Jar inhale must pop regular Helmet ChuChu into Action 1")
        self.assertIn(0x32, h.sfx3)

    def test_giant_helmet_chuchu_miniboss_armored_to_unarmored_pop(self) -> None:
        h = self._make_harness()
        h.put(0x0DD0, 9)
        h.put(0x0E30, 1)  # Subtype 1 = Giant Helmet ChuChu Miniboss
        h.call_jsl(h.addr("Sprite_HelmetChuchu_Prep"), x=0)
        self.assertEqual(h.get(0x0E50), 0x38, "Miniboss HP = $38")
        self.assertEqual(h.get(0x0E60) & 0x40, 0x40, "Helmet armor starts impervious ($40)")
        self.assertEqual(h.get(0x0E90), 0, "SprMiscD = 0 (armored Phase 1)")

        # Position in Link's right-facing Gust Jar Tier 2 inhale cone (10 frames pops giant dome!)
        h.put(0x0D10, 130); h.put(0x0D30, 0)
        h.put(0x0D00, 100); h.put(0x0D20, 0)
        h.put16(0x22, 80); h.put16(0x20, 100)
        h.put(0x0273, 1); h.put(0x0276, 2); h.put(0x0277, 6)
        h.put(0x0EE0, 0x30)  # Keep spore timer non-zero

        for frame in range(10):
            h.put(0x1A, frame)
            h.call_jsr(h.addr("Sprite_GiantChuchu_Main"), x=0, db=0x32)

        self.assertEqual(h.get(0x0E90), 1, "Giant helmet must pop off into Phase 2 (SprMiscD=1)")
        self.assertEqual(h.get(0x0E60) & 0x40, 0, "Armor bit $40 cleared on helmet pop")
        self.assertEqual(h.get(0x0EB0), 3, "Immediately enters stunned Punish Window (Beat 3)")
        self.assertIn(0x21, h.sfx2)
        self.assertIn(0x32, h.sfx3)
        self.assertTrue(any(sid == 0x05 for _, sid in self.spawned), "Detached flying helmet spawned")

    def test_slot_aware_chr_offset_for_d1_spr43(self) -> None:
        h = self._make_harness()
        # spr_uw 43 = index 107 ($6B), patched at $00DD04 = $3D (Sheet 0xB0 in Slot 1!)
        h.put(0x0AA3, 64 + 43)
        h.call_jsl(h.addr("HelmetChuchu_GetChrSlotOffset"), x=0, db=0x31)
        self.assertEqual(h.cpu.a & 0xFF, 0x40, "D1 spr=43 must resolve Sheet 0xB0 to Slot 1 (+$40)")

    def test_giant_chuchu_draw_uses_region_a_not_defer_to_player(self) -> None:
        h = self._make_harness()
        h.put(0x0DD0, 9)
        h.put(0x0E30, 1)  # Subtype 1 = Giant Helmet ChuChu
        h.call_jsl(h.addr("Sprite_HelmetChuchu_Prep"), x=0)
        # Seed sentinel values in $0AA0..$0AA9 (MAINGFX..PALBUFNH) to prove no OAM overflow
        for off in range(10):
            h.put(0x0AA0 + off, 0xA0 + off)
        h.call_jsr(h.addr("Sprite_GiantChuchu_Draw"), x=0, db=0x32)
        self.assertEqual(self.defer_to_player_calls, 0, "11-slot Giant ChuChu must not use Region B defer-to-player")
        self.assertEqual(self.oam_region_a_bytes, [0x30], "Must reserve ($0B+1)*4 = 48 bytes from Region A")
        for off in range(10):
            self.assertEqual(h.get(0x0AA0 + off), 0xA0 + off, f"$0AA{off:X} smashed by OAM draw")

    def test_giant_chuchu_despawns_when_reward_chest_opened(self) -> None:
        """Regression: D1 $5B Giant ChuChu must not respawn once chest 0 ($0403 bit 0) is opened."""
        for slot, room_flag in ((3, 0x01), (0, 0x81)):
            h = self._make_harness()
            h.put(0x0DD0 + slot, 9)      # SprState = alive
            h.put(0x0E30 + slot, 1)      # Subtype 1 = Giant Helmet ChuChu Miniboss
            h.put(0x0E50 + slot, 0x05)   # Sentinel HP; must not be overwritten to $38
            h.put(0x0403, room_flag)     # Chest 0 opened (loaded from SRAM $7EF0B6 bit 4)
            h.call_jsl(h.addr("Sprite_HelmetChuchu_Prep"), x=slot)
            self.assertEqual(h.get(0x0DD0 + slot), 0, f"slot {slot} must despawn when $0403=${room_flag:02X}")
            self.assertEqual(h.get(0x0E50 + slot), 0x05, "despawned miniboss must skip HP init")
            self.assertNotIn("D1BossGfx_ResetOnPrep", [c[0] for c in h.calls])
            self.assertEqual(h.cpu.sp, 0x01FF, "early-exit RTL must preserve stack balance")
            self.assertEqual(h.cpu.db, 0x31, "early-exit PLB must restore caller DBR")

    def test_giant_chuchu_respawn_guard_controls(self) -> None:
        """Controls: unopened chest (even with other $0403 bits set), regular ChuChu, and sub-props stay alive."""
        # Control 1: chest 0 unopened ($0403 bit 0 == 0, even with bit 7 and other bits set) -> spawns normally.
        h = self._make_harness()
        h.put(0x0DD0 + 2, 9)
        h.put(0x0E30 + 2, 1)
        h.put(0x0403, 0xFE)
        h.call_jsl(h.addr("Sprite_HelmetChuchu_Prep"), x=2)
        self.assertEqual(h.get(0x0DD0 + 2), 9, "Miniboss must still spawn while chest 0 is unopened")
        self.assertEqual(h.get(0x0E50 + 2), 0x38, "Miniboss must initialize 56 HP")
        self.assertEqual(h.get(0x0E60 + 2) & 0x40, 0x40, "Miniboss must arm dome armor ($40)")
        self.assertIn("D1BossGfx_ResetOnPrep", [c[0] for c in h.calls])

        # Control 2: regular Helmet ChuChu (subtype 0) in a room whose chest 0 is opened -> still spawns.
        h_reg = self._make_harness()
        h_reg.put(0x0DD0 + 1, 9)
        h_reg.put(0x0E30 + 1, 0)
        h_reg.put(0x0403, 0x01)
        h_reg.call_jsl(h_reg.addr("Sprite_HelmetChuchu_Prep"), x=1)
        self.assertEqual(h_reg.get(0x0DD0 + 1), 9, "Regular Helmet ChuChu must not despawn on chest 0")

        # Control 3: Giant ChuChu sub-props (subtypes 2/3) with chest 0 opened -> unaffected.
        for sub in (2, 3):
            h_sub = self._make_harness()
            h_sub.put(0x0DD0 + 4, 9)
            h_sub.put(0x0E30 + 4, sub)
            h_sub.put(0x0403, 0x01)
            h_sub.call_jsl(h_sub.addr("Sprite_HelmetChuchu_Prep"), x=4)
            self.assertEqual(h_sub.get(0x0DD0 + 4), 9, f"Subtype {sub} must not despawn on chest 0")
            self.assertEqual(h_sub.get(0x0E40 + 4), 3, f"Subtype {sub} must still set SprNbrOAM=3")

    def test_minish_wall_cue_contracts(self) -> None:
        mf = (ROOT / "Masks/minish_form.asm").read_text(encoding="utf-8")
        mr = (ROOT / "Masks/mask_routines.asm").read_text(encoding="utf-8")
        mw = (ROOT / "Masks/minish_warps.asm").read_text(encoding="utf-8")
        self.assertIn("JSL MinishTile_PassThroughCue", mf)
        self.assertIn("LDA.b #$1F : STA.l $7E012E", mr)  # $65 soft bush/leaf rustle
        self.assertIn("JSL $0993C2", mr)                 # $65 rustle particle
        self.assertIn("BRL .scan_loop", mw)              # branch-range safe scan loop
        self.assertIn("JSL $0993C2", mw)                 # transporting doorway proximity glint
        self.assertGreaterEqual(mw.count("LDA.b #$2B : STA.l $7E012F"), 2)  # OOSR + return warp chime


if __name__ == "__main__":
    unittest.main()
