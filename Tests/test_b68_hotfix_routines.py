#!/usr/bin/env python3
"""Compiled 65816 (LakeSnes C CPU) unit tests for v0.9.0-b68.1 hotfix routines:
  1. FixShockPalette (Overworld/time_system.asm) & MirrorShield_RefreshColor8 (Items/mirror_shield_palette.asm)
  2. Octorock_ShootEmUp 4-way barrage exit + SprNbrOAM clamp (Sprites/Enemies/octorok.asm)
  3. BossKit_GarnishDamage Vampire Bat ($08 green / $04 blue) & Fire Keese ($04) (#126, Sprites/Bosses/boss_kit.asm)
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_wolfos_combat import (  # noqa: E402
    Cpu,
    JUMP_TABLE_LOCAL_ASM,
    WolfosHarness,
    find_asar,
    find_lakesnes,
    get_lakesnes_lib,
    lorom_pc,
    parse_sym,
)

ROOT = Path(__file__).resolve().parents[1]


def _build_hotfix_rom() -> tuple[bytes, dict[str, int]]:
    asar = find_asar()
    assert asar, "asar binary required"
    asm_source = f"""
lorom
incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
incsrc "Core/structs.asm"
incsrc "Core/sram.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

!SPECIAL_OVERWORLD_NATIVE = 0
!SPECIAL_OVERWORLD_PALETTE_ENABLED = 0

; Minimal WRAM aliases from Core/ram.asm
POSY            = $0020
POSYH           = $0021
POSX            = $0022
POSXH           = $0023
BRANDISH        = $02DA
GAMEOVER_LOCK   = $02B2
INDOORS         = $001B
FRAME_CTR       = $001A
WORLDFLAG       = $7EF3CA
PAL_SPR5B       = $7EC6B0
PALB_SPR5B      = $7EC4B0
SongTint_Start  = $2BFF00
SpecialOverworld_VortexWorld = $7EC138
SongTintTick    = $34FE00
DreamWisdom_HUDHidden = $34FE04
RichardQuest_Tick = $34FE08
WaywardTravel_Tick = $34FE0C
TimeSystem_GfxGate = $34FE10
LinkGraphics_ApplyD8Base = $34FE14
UpdateGbcPalette = $34FE18
Oracle_SpecialOverworldPaletteReset = $34FE1C
Oracle_SpecialOverworldPaletteBegin = $34FE20
Oracle_SpecialOverworldPaletteCompleteBuffer = $34FE24
MagicBean_AdvanceDailyGrowth_Long = $34FE28
KydrogLanding_Tick = $34FE30
Palette_ArmorAndGloves = $0ED600

; Engine sprite stubs (bank $30)
Sprite_CheckActive             = $30FE00
Sprite_DamageFlash_Long        = $30FE10
Sprite_CheckIfRecoiling        = $30FE20
Sprite_InvertSpeed_XY          = $30FE30
Sprite_Move                    = $30FE60
Sprite_BounceFromTileCollision = $30FE70
GetDistance8bit_Long           = $30FE80
Sprite_FloatTowardPlayer       = $30FE90
Link_ReceiveItem               = $0799AD
NewMainSprFunction             = $308000
NewSprPrepFunction             = $308010
NewSprRoutinesLong             = $309000
NewSprPrepRoutinesLong         = $309400

{JUMP_TABLE_LOCAL_ASM}

; Default RTL stubs for unused TimeSystem cross-calls
org $34FE00 : RTL
org $34FE04 : CLC : RTL
org $34FE08 : RTL
org $34FE0C : RTL
org $34FE10 : RTL
org $34FE14 : SEC : RTL
org $34FE18 : RTL
org $34FE1C : RTL
org $34FE20 : RTL
org $34FE24 : RTL
org $34FE28 : RTL
org $34FE30 : RTL
org $0ED600 : RTL

; Wrap RefreshLinkEquipmentPalettes.next_color snippet at $0ED743..$0ED74D
org $0ED743
Test_ShockCopyColor:
  LDA.b [$00]
  JSL FixShockPalette
  STA.l $7EC500, X
  RTL

; Wrap RefreshLinkEquipmentPalettes exit hook at $0ED73C..$0ED740
org $0ED73C
  JML MirrorShield_RefreshColor8

org $348000
pushpc
incsrc "Overworld/time_system.asm"
pullpc
incsrc "Items/mirror_shield_palette.asm"

org $2C8000
incsrc "Sprites/Enemies/octorok.asm"

org $328000
incsrc "Sprites/Bosses/boss_kit.asm"

org $318000
incsrc "Sprites/NPCs/deku_scrub.asm"
"""
    with tempfile.TemporaryDirectory(prefix="oos-b68-hotfix-asm-") as td:
        tmp = Path(td)
        rom_path = tmp / "hotfix_test.sfc"
        image = bytearray(b"\x00" * 0x200000)

        def pc(addr: int) -> int:
            return lorom_pc(addr)

        # Preimages checked by Overworld/time_system.asm & Sprites/Bosses/boss_kit.asm
        image[pc(0x009038):pc(0x00903C)] = bytes([0xC2, 0x20, 0xA9, 0x00, 0x78][:4])
        image[pc(0x009038):pc(0x00903D)] = bytes([0xC2, 0x20, 0xA9, 0x00, 0x78])
        image[pc(0x0DDD24):pc(0x0DDD2A)] = bytes([0xE2, 0x30, 0xE6, 0x16, 0xAB, 0x6B])
        image[pc(0x09B482):pc(0x09B489)] = bytes([0xA9, 0x10, 0x85, 0x46, 0x8D, 0x73, 0x03])

        rom_path.write_bytes(image)
        src_path = tmp / "main.asm"
        src_path.write_text(asm_source, encoding="utf-8")
        sym_path = tmp / "hotfix_test.sym"
        res = subprocess.run(
            [asar, "--no-title-check", "-I" + str(ROOT), "--symbols=wla",
             f"--symbols-path={sym_path}", str(src_path), str(rom_path)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            errors="replace",
        )
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
        # Patch RTS after $09B482 NOPs so test can JSR-return from $09B482 cleanly
        rom_bytes = bytearray(rom_path.read_bytes())
        rom_bytes[pc(0x09B489)] = 0x60  # RTS
        return bytes(rom_bytes), parse_sym(sym_path)


class TestB68HotfixRoutines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = get_lakesnes_lib()
        if cls.lib is None:
            raise unittest.SkipTest("LakeSnes C CPU source not found")
        if find_asar() is None:
            raise unittest.SkipTest("asar binary not found")
        cls.rom, cls.labels = _build_hotfix_rom()

    def make(self) -> WolfosHarness:
        return WolfosHarness(self.lib, self.rom, self.labels)

    def _call_m16_x16_jsl(self, h: WolfosHarness, addr: int, *, a16: int, x16: int) -> int:
        sentinel_bank, sentinel_pc = 0x00, 0x1FFE
        h.cpu.db = 0x7E
        h.cpu.mf = False
        h.cpu.xf = False
        h.cpu.dp = 0
        h.cpu.a = a16 & 0xFFFF
        h.cpu.x = x16 & 0xFFFF
        h.cpu.y = 0
        ret = sentinel_pc - 1
        h.ram[0x01FF] = sentinel_bank
        h.ram[0x01FE] = (ret >> 8) & 0xFF
        h.ram[0x01FD] = ret & 0xFF
        h.cpu.sp = 0x01FC
        h.cpu.k = (addr >> 16) & 0xFF
        h.cpu.pc = addr & 0xFFFF
        for _ in range(4000):
            if h.cpu.k == sentinel_bank and h.cpu.pc == sentinel_pc:
                assert h.cpu.sp == 0x01FF
                assert not h.cpu.mf and not h.cpu.xf
                return h.cpu.a & 0xFFFF
            h.lib.cpu_runOpcode(h.p)
        raise AssertionError("M16 JSL hung")

    def test_fix_shock_palette_tints_outdoors_and_preserves_indoors_with_nonzero_dp1c(self):
        h = self.make()
        # TimeState.Hours = 22 (night tint!), TimeState.GfxDirty sentinel = 0
        h.put(self.labels["TimeState.Hours"], 22)
        h.put(self.labels["TimeState.GfxDirty"], 0)
        h.put(0x0010, 0x09)  # Overworld gameplay
        h.put(0x001B, 0x00)  # Outdoors
        h.put(0x001C, 0x77)  # Nonzero adjacent DP byte ($1C) — old 16-bit LDA $1B wrongly treated as indoors!

        base_color = 0x7FFF  # Pure white BGR555 -> night ColorSubEffect must dim below $7FFF
        tinted = self._call_m16_x16_jsl(h, self.labels["FixShockPalette"], a16=base_color, x16=0x01E2)
        self.assertLess(tinted, 0x7FFF, "Outdoors nighttime FixShockPalette must apply ColorSubEffect even when $1C != 0")
        self.assertEqual(h.get16(0x7EC300 + 0x01E2), tinted, "FixShockPalette MUST update PalBuf300_HUD ($7EC300,X)!")
        self.assertEqual(h.get(self.labels["TimeState.GfxDirty"]), 0, "Must NOT trigger GfxDirty per color inside palette loop!")

        # Indoors ($1B = 1): stores untinted color in $7EC300,X and returns untinted A
        h.put(0x001B, 0x01)
        h.put(0x001C, 0x00)
        untinted = self._call_m16_x16_jsl(h, self.labels["FixShockPalette"], a16=0x5294, x16=0x01E4)
        self.assertEqual(untinted, 0x5294)
        self.assertEqual(h.get16(0x7EC300 + 0x01E4), 0x5294, "Indoors must still write $7EC300,X!")

    def test_mirror_shield_refresh_skips_zap_flash_frames(self):
        h = self.make()
        h.put(0x7EF35A, 0x02)  # Shield L2 (Hylian)
        h.put(0x0010, 0x09)
        h.put(0x001B, 0x00)
        h.put(self.labels["TimeState.Hours"], 12)  # Daytime
        h.put16(0x7EC4B0, 0x1111)
        h.put16(0x7EC6B0, 0x2222)

        # Zap flash frame ($0E = $04 from RefreshLinkEquipmentPalettes_zap): MUST NOT clobber zap colors!
        h.put(0x000D, 0x02)
        h.put(0x000E, 0x04)
        h.call_jsl("MirrorShield_RefreshColor8")
        self.assertEqual(h.get16(0x7EC6B0), 0x2222, "Zap frame ($0E=$04) must skip MirrorShield overwrite!")

        # Normal recovery frame ($0E = $00, Shield = $02): restores Hylian gold ($275E)!
        h.put(0x000D, 0x02)
        h.put(0x000E, 0x00)
        h.call_jsl("MirrorShield_RefreshColor8")
        self.assertEqual(h.get16(0x7EC6B0), 0x275E, "Normal recovery must restore Hylian shield C8!")

    def test_octorok_four_way_barrage_exits_after_timer_instead_of_looping(self):
        h = self.make()
        h.put(0x0DD0 + 0, 0x09)
        h.put(0x0E90 + 0, 0x00)  # SprMiscD = 0 (single-shot state)
        h.put(0x0EE0 + 0, 0x00)  # SprTimerD = 0
        h.rng_seq = [0x00]       # Roll AND #$1F == 0 -> enter 4-way mode

        shoot_em_up = self.labels["Octorock_ShootEmUp"]
        def call_shoot():
            h.ram[0x1FFF] = 0x60
            h.cpu.db = 0x7E
            h.cpu.mf = True
            h.cpu.xf = True
            h.cpu.x = 0
            ret = 0x1FFF - 1
            h.ram[0x01FF] = (ret >> 8) & 0xFF
            h.ram[0x01FE] = ret & 0xFF
            h.cpu.sp = 0x01FD
            h.cpu.k = 0x2C
            h.cpu.pc = shoot_em_up & 0xFFFF
            for _ in range(4000):
                if h.cpu.k == 0x2C and h.cpu.pc == 0x1FFF:
                    assert h.cpu.sp == 0x01FF
                    return
                cur = (h.cpu.k << 16) | h.cpu.pc
                if cur in h.stubs:
                    sname = h.stubs[cur]
                    if sname in h.stub_handlers:
                        h.stub_handlers[sname](h)
                h.lib.cpu_runOpcode(h.p)
            raise AssertionError("Octorock_ShootEmUp hung")

        call_shoot()
        self.assertEqual(h.get(0x0E90 + 0), 0x01, "Must enter 4-way mode on RNG==0")
        self.assertEqual(h.get(0x0EE0 + 0), 0x20, "Must arm SprTimerD = #$20 on entry")

        # Next call while SprTimerD has ticked down to $0A: MUST stay $0A (NOT reset to $20)!
        h.put(0x0EE0 + 0, 0x0A)
        call_shoot()
        self.assertEqual(h.get(0x0EE0 + 0), 0x0A, "Active 4-way barrage MUST NOT reset SprTimerD back to #$20!")

        # Once SprTimerD expires (0) and RNG != 0: clears SprMiscD and drops back to single shot!
        h.put(0x0EE0 + 0, 0x00)
        h.rng_seq = [0x01]
        call_shoot()
        self.assertEqual(h.get(0x0E90 + 0), 0x00, "Must clear SprMiscD and exit 4-way barrage cleanly!")

    def test_bosskit_garnish_damage_vampire_bat_and_fire_keese_and_endgame_default(self):
        def run_garnish_dmg(h: WolfosHarness, garnish_x: int) -> None:
            h.cpu.db = 0x09
            h.cpu.mf = True
            h.cpu.xf = True
            h.cpu.x = garnish_x
            h.cpu.y = 0x55
            ret = 0x1FFF - 1
            h.ram[0x01FF] = (ret >> 8) & 0xFF
            h.ram[0x01FE] = ret & 0xFF
            h.cpu.sp = 0x01FD
            h.cpu.k = 0x09
            h.cpu.pc = 0xB482
            for _ in range(1000):
                if h.cpu.k == 0x09 and h.cpu.pc == 0x1FFF:
                    # Also execute RTS at $09B489 cleanly! Wait: $09B489 is in ROM (patched to RTS -> pops $1FFF-1!)
                    assert h.cpu.sp == 0x01FF
                    assert h.cpu.x == garnish_x
                    assert h.cpu.y == 0x55
                    return
                h.lib.cpu_runOpcode(h.p)
            raise AssertionError("BossKit_GarnishDamage hung")

        h = self.make()
        # Garnish 2 owned by sprite 3 = Vampire Bat ($11 sub $02), alive
        h.put(0x7FF92C + 2, 3)
        h.put(0x7E0DD0 + 3, 0x09)
        h.put(0x7E0E20 + 3, 0x11)
        h.put(0x7E0E30 + 3, 0x02)

        # Green Mail ($00): 1 heart (8 HP) instead of 16 HP
        h.put(0x7EF35B, 0x00)
        run_garnish_dmg(h, 2)
        self.assertEqual(h.get(0x0046), 0x10)
        self.assertEqual(h.get(0x0373), 0x08, "Vampire Bat flame must hit Green Mail for 8 HP (1 heart)!")

        # Blue Mail ($01): 1/2 heart (4 HP)
        h.put(0x7EF35B, 0x01)
        run_garnish_dmg(h, 2)
        self.assertEqual(h.get(0x0373), 0x04, "Vampire Bat flame must hit Blue Mail for 4 HP (1/2 heart)!")

        # Fire Keese ($11 sub $01): 1/2 heart (4 HP) even in Green Mail
        h.put(0x7EF35B, 0x00)
        h.put(0x7E0E30 + 3, 0x01)
        run_garnish_dmg(h, 2)
        self.assertEqual(h.get(0x0373), 0x04, "Fire Keese flame must deal 4 HP (1/2 heart)!")

        # Endgame Twinrova/Trinexx/Ganon/other sprite ($D6): stays vanilla 16 HP (2 hearts)
        h.put(0x7E0E20 + 3, 0xD6)
        run_garnish_dmg(h, 2)
        self.assertEqual(h.get(0x0373), 0x10, "Non-Keese callers must retain 16 HP flame damage!")

        # Dead parent or invalid garnish owner ($FF >= $10): defaults safely to 16 HP
        h.put(0x7E0E20 + 3, 0x11)
        h.put(0x7E0DD0 + 3, 0x00)
        run_garnish_dmg(h, 2)
        self.assertEqual(h.get(0x0373), 0x10)
        h.put(0x7FF92C + 2, 0xFF)
        run_garnish_dmg(h, 2)
        self.assertEqual(h.get(0x0373), 0x10)

    def test_deku_scrub_prep_peacetime_gate(self):
        # 1. Part 0 (GameState=0, Crystals=$00) outdoors on OW $2E and OW $2F: despawns cleanly!
        for area in (0x2E, 0x2F):
            with self.subTest(case=f"part0_ow_{area:02x}"):
                h = self.make()
                h.put(0x001B, 0x00)
                h.put(0x008A, area)
                h.put(0x7EF3C5, 0x00)  # GameState = 0
                h.put(0x7EF37A, 0x00)  # Crystals = 0
                h.put(0x0DD0 + 2, 0x09)
                h.put(0x0E30 + 2, 0x00)
                h.call_jsl("Sprite_DekuScrub_Prep", x=2)
                self.assertEqual(h.get(0x0DD0 + 2), 0x00, f"OW ${area:02X} Part 0 must despawn peacetime scrub")

        # 2. Pre-D2 (GameState=2, Crystals=$00) outdoors on OW $2E and OW $2F: despawns cleanly!
        for area in (0x2E, 0x2F):
            with self.subTest(case=f"pred2_ow_{area:02x}"):
                h = self.make()
                h.put(0x001B, 0x00)
                h.put(0x008A, area)
                h.put(0x7EF3C5, 0x02)  # GameState = 2
                h.put(0x7EF37A, 0x0F)  # Tail Palace bit $10 NOT set
                h.put(0x0DD0 + 2, 0x09)
                h.put(0x0E30 + 2, 0x00)
                h.call_jsl("Sprite_DekuScrub_Prep", x=2)
                self.assertEqual(h.get(0x0DD0 + 2), 0x00, f"OW ${area:02X} pre-D2 must despawn peacetime scrub")

        # 3. Post-D2 (GameState=2, Crystals=$10) outdoors on OW $2E: Butler alive Act 7 Frame 3
        h = self.make()
        h.put(0x001B, 0x00)
        h.put(0x008A, 0x2E)
        h.put(0x7EF3C5, 0x02)
        h.put(0x7EF37A, 0x10)
        h.put(0x0DD0 + 2, 0x09)
        h.put(0x0E30 + 2, 0x00)
        h.call_jsl("Sprite_DekuScrub_Prep", x=2)
        self.assertEqual(h.get(0x0DD0 + 2), 0x09)
        self.assertEqual(h.get(0x0D80 + 2), 0x07)
        self.assertEqual(h.get(0x0D90 + 2), 0x03)

        # 4. Post-D2 (GameState=2, Crystals=$10) outdoors on OW $2F: Princess alive Act 8 Frame 4
        h = self.make()
        h.put(0x001B, 0x00)
        h.put(0x008A, 0x2F)
        h.put(0x7EF3C5, 0x02)
        h.put(0x7EF37A, 0x10)
        h.put(0x0DD0 + 3, 0x09)
        h.put(0x0E30 + 3, 0x00)
        h.call_jsl("Sprite_DekuScrub_Prep", x=3)
        self.assertEqual(h.get(0x0DD0 + 3), 0x09)
        self.assertEqual(h.get(0x0D80 + 3), 0x08)
        self.assertEqual(h.get(0x0D90 + 3), 0x04)

        # 5. Indoor ($1B=1) with AreaIndex=$2E, Subtype=1, Crystals=$00 -> Tail Palace Butler Act 5 alive!
        h = self.make()
        h.put(0x001B, 0x01)
        h.put(0x008A, 0x2E)
        h.put(0x7EF3C5, 0x02)
        h.put(0x7EF37A, 0x00)
        h.put(0x0DD0 + 1, 0x09)
        h.put(0x0E30 + 1, 0x01)
        h.call_jsl("Sprite_DekuScrub_Prep", x=1)
        self.assertEqual(h.get(0x0DD0 + 1), 0x09)
        self.assertEqual(h.get(0x0D80 + 1), 0x05)
        self.assertEqual(h.get(0x0D90 + 1), 0x03)

        # 6. Outdoor OW $2D (Tail Pond), Subtype=0, $7EF301=0 -> Withering Scrub Act 0 alive!
        h = self.make()
        h.put(0x001B, 0x00)
        h.put(0x008A, 0x2D)
        h.put(0x7EF3C5, 0x02)
        h.put(0x7EF37A, 0x00)
        h.put(0x7EF301, 0x00)
        h.put(0x0DD0 + 0, 0x09)
        h.put(0x0E30 + 0, 0x00)
        h.put(0x0D80 + 0, 0x00)
        h.call_jsl("Sprite_DekuScrub_Prep", x=0)
        self.assertEqual(h.get(0x0DD0 + 0), 0x09)
        self.assertEqual(h.get(0x0D80 + 0), 0x00)


class TestApplyB681StudyRomFixes(unittest.TestCase):
    def test_refuses_protected_output_paths(self):
        sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))
        import apply_b68_1_study_rom_fixes as mod  # noqa: E402

        for bad in (
            mod.DEFAULT_INPUT,
            Path("/Users/scawful/src/hobby/oracle-of-secrets/test.sfc"),
            Path("/Users/scawful/src/hobby/oracle-of-secrets-worktrees/beta1-b68-integration-20261121/out.sfc"),
            ROOT / "Roms" / "oos168.sfc",
            ROOT / "DevBuilds" / "x.sfc",
        ):
            with self.subTest(bad=str(bad)):
                with self.assertRaises(ValueError):
                    mod.validate_safe_output(bad)

    def test_byte_hunks_and_sprite_removal_planner_are_idempotent(self):
        sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))
        import apply_b68_1_study_rom_fixes as mod  # noqa: E402

        img = bytearray(b"\xFF" * 0x200000)
        img[0x007AAB] = 0x0A
        img[0x007AEB] = 0x0E
        # Seed pointers + sprite lists for 0x1B p2 (0xCF1F), 0x68 p2 (0xD18E), 0x76 p1 (0xCDA9)
        img[mod.cssc.OW_SPR_PTRS_EXPANDED[2] + 0x1B * 2 : mod.cssc.OW_SPR_PTRS_EXPANDED[2] + 0x1B * 2 + 2] = (0xCF1F).to_bytes(2, "little")
        img[0x04CF1F:0x04CF29] = bytes.fromhex("19 1a 41 12 0f a9 16 13 a9 ff")
        img[mod.cssc.OW_SPR_PTRS_EXPANDED[2] + 0x68 * 2 : mod.cssc.OW_SPR_PTRS_EXPANDED[2] + 0x68 * 2 + 2] = (0xD18E).to_bytes(2, "little")
        img[0x04D18E:0x04D1A1] = bytes.fromhex("0c 17 a8 19 04 1d 20 00 08 20 00 08 0e 0b 08 0e 0b 08 ff")
        img[mod.cssc.OW_SPR_PTRS_EXPANDED[1] + 0x76 * 2 : mod.cssc.OW_SPR_PTRS_EXPANDED[1] + 0x76 * 2 + 2] = (0xCDA9).to_bytes(2, "little")
        img[0x04CDA9:0x04CDC0] = bytes.fromhex("23 0a 08 23 0a 08 2b 07 0b 2b 07 0b ff") + b"\xFF" * 10

        summary1 = mod.apply_byte_hunks(img, require_base_sha256=False)
        self.assertEqual(summary1["applied"], ["ow2a_ph1_spr_gfx", "ow2a_ph2_spr_gfx"])
        summary2 = mod.apply_byte_hunks(img, require_base_sha256=False)
        self.assertEqual(summary2["already_applied"], ["ow2a_ph1_spr_gfx", "ow2a_ph2_spr_gfx"])

        ops, notes = mod.plan_sprite_removals(bytes(img))
        self.assertEqual(len(ops), 5)  # 1 on 1B p2, 2 on 68 p2, 2 on 76 p1
        self.assertIn("ow1b_ph2_solo_wolfos:remove_1", notes)
        self.assertIn("ow68_ph2_dedup_spawns:remove_2", notes)
        self.assertIn("ow76_ph1_dedup_spawns:remove_2", notes)

    def test_bank5d_relocation_ow17_palette_and_sheet_audit(self):
        sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))
        sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
        import apply_b68_1_study_rom_fixes as mod  # noqa: E402
        import lz2  # noqa: E402
        import sheet_table  # noqa: E402

        img = bytearray(0x400000)
        img[sheet_table.pc(0x00E772)] = 0x22  # Mark sheet table as relocated to Bank $23
        # Seed minimal valid compressed empty $FF stream everywhere for synthetic audit, then
        # place real 1536-B compressed streams at $E3:8000 / $E3:84A0 / $E3:89D0 in Bank $63.
        empty_snes = 0x848000
        img[sheet_table.pc(empty_snes)] = 0xFF
        for g in range(0xFF):
            mod._write_ptr_pair(img, g, empty_snes)

        src_payloads = {}
        cursor = 0x318000
        for sid, src_snes, _ in mod.GRAVEYARD_SHEET_SPECS:
            raw = bytes([(sid + i) & 0xFF for i in range(0x600)])
            comp = lz2.compress(raw)
            src_pc = sheet_table.pc(src_snes)
            img[src_pc : src_pc + len(comp)] = comp
            mod._write_ptr_pair(img, sid, src_snes)
            src_payloads[sid] = raw
            cursor += len(comp)

        # Synthetic audit fails while Bank $63 sheets are present
        with self.assertRaises(ValueError):
            mod.audit_compiled_sheets(bytes(img))

        res1 = mod.relocate_graveyard_sheets_to_bank5d(img, require_exact_src=False)
        self.assertEqual(res1["status"], "applied")
        self.assertTrue(all(b == 0 for b in img[0x318000:0x319000]))
        for sid, raw in src_payloads.items():
            p = sheet_table.ptr(img, sid)
            self.assertGreaterEqual(sheet_table.pc(p), 0x2EC000)
            self.assertLess(sheet_table.pc(p), 0x2EE000)
            dec, _ = sheet_table.decomp(img, p)
            self.assertEqual(dec, raw)

        # Idempotent 2nd run and clean compiled-sheet audit
        res2 = mod.relocate_graveyard_sheets_to_bank5d(img, require_exact_src=False)
        self.assertEqual(res2["status"], "already_applied")
        audit = mod.audit_compiled_sheets(bytes(img))
        self.assertEqual(audit["compressed_ok"], 3)

        # OW $16 and OW $17 legacy palette unification (Option 1a) + idempotency
        for area, before_ap in ((0x16, 0x01), (0x17, 0x12)):
            img[mod.sic.PC_ZS_CUSTOM_BG_PAL + area * 2 : mod.sic.PC_ZS_CUSTOM_BG_PAL + area * 2 + 2] = (0x2669).to_bytes(2, "little")
            img[mod.sic.PC_ZS_MAIN_PAL_ARR + area] = 0x00
            img[mod.sic.PC_AREA_PAL + area] = before_ap
            img[mod.PC_AREA_PAL_NEW + area] = before_ap
        p1 = mod.unify_graveyard_gothic_palettes(img, require_native_dir=False)
        self.assertEqual(p1["status"], "applied")
        self.assertEqual(p1["applied"], ["0x16", "0x17"])
        for area in (0x16, 0x17):
            self.assertEqual(int.from_bytes(img[mod.sic.PC_ZS_CUSTOM_BG_PAL + area * 2 : mod.sic.PC_ZS_CUSTOM_BG_PAL + area * 2 + 2], "little"), 0x25A6)
            self.assertEqual(img[mod.sic.PC_ZS_MAIN_PAL_ARR + area], 0x05)
            self.assertEqual(img[mod.PC_AREA_PAL_NEW + area], 0x0C)
        p2 = mod.unify_graveyard_gothic_palettes(img, require_native_dir=False)
        self.assertEqual(p2["status"], "already_applied")
        self.assertEqual(p2["already_applied"], ["0x16", "0x17"])

    def test_compiled_rom_sheets_integrity_when_present(self):
        compiled = ROOT / "Roms" / "oos168x.sfc"
        if not compiled.is_file():
            return
        sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))
        import apply_b68_1_study_rom_fixes as mod  # noqa: E402

        audit = mod.audit_compiled_sheets(compiled.read_bytes())
        self.assertGreaterEqual(audit["compressed_ok"], 240)
        self.assertEqual(audit["empty"], 0)


if __name__ == "__main__":
    unittest.main()
