#!/usr/bin/env python3
"""Compiled 65816 (LakeSnes) end-to-end tests for Twin Cloud Mantas ($C3, Room $0096)
and the 8th Essence -> Lyra Sea OW $A4 King of Red Lions catch finale.

Tests real assembled ASM across:
  - Scripts/Generate/build_d8_gyorg_manta_hybrid_4bpp.py + build_twin_cloud_mantas_art.py
  - Sprites/Bosses/d8_boss.asm + d8_boss_draw.asm + d8_boss_ground.asm + d8_boss_bank73.asm + d8_boss_storm.asm + boss_fx.asm
  - Dungeons/sky_d8_award.asm + Dungeons/sky_d8_eighth_essence.asm
  - Masks/korl_mount.asm (SkyD8_LyraDropPending -> KORL_Mount)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "Tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "Tests"))

from test_midframe_nmi_uploads import (  # noqa: E402
    MidframeDmaHarness,
    find_asar,
    lorom_pc,
)

# WRAM addresses matching Core/symbols.asm & Sprites/Bosses/d8_boss.asm
MANTA_ORIGIN_X = 0x7ED400
MANTA_ORIGIN_Y = 0x7ED402
MANTA_BLOW_TIMER = 0x7ED404
MANTA_PHASE2 = 0x7ED405
MANTA_SANCTUARY = 0x7ED406
MANTA_X = 0x7ED408
MANTA_Y = 0x7ED40C
MANTA_STATE = 0x7ED410
MANTA_HP = 0x7ED412
MANTA_PUFF_MASK = 0x7ED414
MANTA_TIMER = 0x7ED416
MANTA_TARGET_DECK = 0x7ED41C
MANTA_PUFF_MODE = 0x7ED420
MANTA_PUFF_X = 0x7ED426
MANTA_PUFF_Y = 0x7ED432
MANTA_ORB_STATE = 0x7ED43E
MANTA_ORB_OWNER = 0x7ED441
MANTA_ORB_X = 0x7ED444
MANTA_ORB_Y = 0x7ED44A
MANTA_ORB_VX = 0x7ED450
MANTA_ORB_VY = 0x7ED453
MANTA_DRAFT_TMR = 0x7ED456
MANTA_DRAFT_X = 0x7ED458
MANTA_DRAFT_Y = 0x7ED45C
MANTA_DEBRIS_X = 0x7ED460
MANTA_DEBRIS_Y = 0x7ED468
MANTA_RIDE_STATE = 0x7ED489
MANTA_CLOUD_PAD_X = 0x7ED48C
MANTA_CLOUD_PAD_Y = 0x7ED48E
MANTA_GROUND_BLK = 0x7ED4A6
MANTA_FELL_FLAG = 0x7ED4A8
MANTA_BOLT_TMR = 0x7ED4AE
MANTA_BOLT_COOL = 0x7ED4AF
MANTA_VORTEX_TMR = 0x7ED4B5
MANTA_VORTEX_COOL = 0x7ED4B6
MANTA_VORTEX_DIR = 0x7ED4B7
MANTA_ECL_TMR = 0x7ED4B8
MANTA_ECL_COOL = 0x7ED4B9
MANTA_MPAT = 0x7ED4C3
MANTA_PAD_STATE = 0x7ED4D1
MANTA_AIR_FROM = 0x7ED4D5
MANTA_INTRO_STEP = 0x7ED4D6
MANTA_SHIELD_CHG = 0x7ED4EC
MANTA_PAD_TIME = 0x7ED4F0
MANTA_GALE_FLIP = 0x7ED4F2
MANTA_WITHDRAW = 0x7ED4F5
MANTA_STANCE = 0x7ED4F6
MANTA_LIGHT_CASTER = 0x7ED4EA
MANTA_ECL_MODE = 0x7ED4E4
MANTA_STANCE_TMR = 0x7ED4F7
MANTA_STANCE_PAL = 0x7ED4F9
MANTA_PAD_PHASE = 0x7ED4FA
MANTA_BREATHER = 0x7ED4FC
MANTA_BANK_SLIDE = 0x7ED4FD
MANTA_BANK_THROW = 0x7ED4FE
MANTA_AGGRO_SEP = 0x7ED4FF
MANTA_MINI_STATE = 0x7ED490
MANTA_MINI_TMR = 0x7ED492
MANTA_MINI_X = 0x7ED49E
MANTA_MINI_Y = 0x7ED4A2
BOSSFX_HOST_STAGE = 0x7FA3EF

SKYD8_LYRA_DROP_PENDING = 0x7F5F36
BOSSKIT_QUAKE = 0x7FF384
SKY_QUEST_FLAGS = 0x7EF484
CRYSTALS = 0x7EF37A
CRYSTAL_D8_SKY = 0x80
MIRROR_SHIELD = 0x7EF35A
KORL_UNLOCKED = 0x7EF439
KORL_MOUNTED = 0x7FF3D4
GUST_JAR_STATE = 0x0273
GUST_JAR_DIR = 0x0277

LINK_STATE = 0x005D
LINK_SUBSTATE = 0x0345
LINK_FACING = 0x002F
LINK_Y = 0x0020
LINK_X = 0x0022
LINK_SWORD_TMR = 0x003C
GAMEMODE = 0x0010
SUBMODULE = 0x0011
FRAME_CTR = 0x001A
INDOORS = 0x001B
OW_AREA = 0x008A
ROOM_LO = 0x00A0
ROOM_HI = 0x00A1
SUBSUBMODULE = 0x00B0
CURRENT_HP = 0x7EF36D
OAM_PTR_LO = 0x0090
OAM_EXT_LO = 0x0092

SPR_STATE = 0x0DD0
SPR_ACTION = 0x0D80
SPR_XH = 0x0D30
SPR_XL = 0x0D10
SPR_TYPE = 0x0E20
SPR_YH = 0x0D20
SPR_YL = 0x0D00
SPR_DEFL = 0x0E60


def _build_mantas_test_rom() -> tuple[bytes, dict[str, int]]:
    asar = find_asar()
    asm_source = """
lorom
!DISABLE_DUNGEON = 0
!DISABLE_ITEMS   = 0
!DISABLE_SPRITES = 0
!ROCS_CAPE_MANTLE_TAG_DEFINED = 1
incsrc "Config/feature_flags.asm"
incsrc "Core/sram.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

!ENABLE_HORSE_FORM = 0

; Vanilla exit & hook preimages are seeded into the blank image before assembly
org JumpTableLocal
  REP #$30
  AND.w #$00FF : ASL A : TAY
  PLA : INC A : STA.b $00
  SEP #$20
  PLA : STA.b $02 : PHA
  REP #$20
  LDA.b [$00], Y : DEC A : PHA
  SEP #$30
  RTL

; Minimal engine stubs in Bank $30 + vanilla ROM vectors
InCutScene                                = $7EF303
LASTSPRSET3                               = $7EC2F9
FeatherFlip_LinkDmaPrefix                 = $5FA000
HorseItemRestore                          = $539000
Sprite_CheckActive                        = $30FE00
RocsCape_ApplyUpdraftBoost                = $30FE40
Test_RocsCapeBoostCount                   = $7F5F40
Test_HeartSpawnCount                      = $7F5F41
NewMainSprFunction                        = $308000
NewSprPrepFunction                        = $308010
NewSprRoutinesLong                        = $309000
NewSprPrepRoutinesLong                    = $309400
LoadDayNightPaletteEffect                 = $30FE50
Palette_ArmorAndGloves                    = $30FE60
Link_HandleMovingAnimation_FullLongEntry  = $30FE70
GetMap16Tile_long                         = $30FE80
!ZoraDiving                               = $0AAB
!CurrentMask                              = $02B2
Horse_IsSafeOverlay                       = $30FE90
AbyssGbc_CopyBgRows_Long                  = $30FEA0
BossKit_Reset                             = $30FEB0
BossKit_CanSpend                          = $30FEC0
BossKit_FrameEnd                          = $30FED0
D7Cove_ArriveInit                         = $30FEE0
D7Cove_Tick                               = $30FEF0

org $30FE00 : SEC : RTL
org Sprite_PrepOamCoord : REP #$20 : LDA.w #$0800 : STA.b $90 : LDA.w #$0A00 : STA.b $92 : SEP #$20 : RTL
org $0DBA84 : REP #$20 : LDA.w #$09D0 : STA.b $90 : LDA.w #$0A74 : STA.b $92 : SEP #$20 : RTL
org Sprite_AttemptDamageToPlayerPlusRecoil : RTL
org SpriteSFX_QueueSFX3WithPan : RTL
org Sprite_SpawnDynamically_slot_limited : PHP : SEP #$20 : LDA.l Test_HeartSpawnCount : INC : STA.l Test_HeartSpawnCount : PLP : LDY.b #$09 : TYA : RTL
org Sprite_SetSpawnedCoordinates : RTL
org $07983A : RTL
org $079520 : RTL
org $0091D3 : RTL
org $00913F : RTL
org $02B8CB : PHP : SEP #$20 : PHA : LDA.l $7F5FFA : INC A : STA.l $7F5FFA : PLA : PLP : RTL
org $0DBB67 : RTL
org $0DA18E : RTL
org $30FE40 : PHP : SEP #$20 : PHA : LDA.l Test_RocsCapeBoostCount : INC : STA.l Test_RocsCapeBoostCount : PLA : PLP : RTL
org $30FE50 : RTL
org $30FE60 : RTL
org $30FE70 : RTL
org $30FE80 : RTL
org $30FE90 : CLC : RTL
org $30FEA0 : RTL
org $30FEB0 : RTL
org $30FEC0 : SEC : RTL
org $30FED0 : RTL
org $30FEE0 : RTL
org $30FEF0 : RTL
org FeatherFlip_LinkDmaPrefix : RTL
org HorseItemRestore : fillbyte $00 : fill 512

; Real Dungeons Sky 8th Essence & Award (Bank $2C / $6A)
org $2C8000
incsrc "Dungeons/sky_d8_award.asm"
org $2CE000
incsrc "Dungeons/sky_d8_eighth_essence.asm"

; Real Twin Cloud Mantas (Bank $2E) + wardrobe-tail helpers (Banks $75/$76/$77/$79/$7A, matching Oracle_main.asm)
org $2CF000
incsrc "Sprites/Bosses/d8_boss.asm"
incsrc "Sprites/Bosses/boss_bank_tails.asm"

; Real KORL Mount (Bank $60)
org $608000
!KORL_MOUNT_DEFINED = 1
KORL_Graphics:
  incbin "Data/graphics/mounts/korl_sparse.4bpp"
KORL_Graphics_End:
KORL_Palette:
  incbin "Data/graphics/mounts/korl_palette.bin"
  incsrc "Data/graphics/mounts/korl_sparse_tables.asm"
  incsrc "Masks/korl_mount.asm"

org $2CF600
Test_BossExitDispatch:
  JSL SkyD8_BossExit_Tramp
  RTL
SkyD8_BossExit_Tramp:
  JML SkyD8_BossExit
"""
    with tempfile.TemporaryDirectory(prefix="oos-mantas-unit-") as td:
        tmp = Path(td)
        rom_path = tmp / "mantas_test.sfc"
        rom = bytearray(0x400000)

        def seed(addr: int, data: bytes) -> None:
            pc = lorom_pc(addr)
            rom[pc : pc + len(data)] = data

        # Seed vanilla ROM preimages asserted by sky_d8_award.asm / eighth_essence.asm / d8_boss*.asm / korl_mount.asm
        seed(0x00F870, bytes.fromhex("8D2401E2206B"))
        seed(0x028852, bytes.fromhex("228EA10D"))
        seed(0x028EE0, bytes.fromhex("22209507"))
        seed(0x029633, bytes.fromhex("20C98E9C7B03"))
        seed(0x00E33A, bytes.fromhex("6B"))
        seed(0x00E772, bytes.fromhex("B90000"))
        seed(0x00DFB8, bytes.fromhex("840C"))
        seed(0x00DEFF, bytes.fromhex("AE1204"))
        seed(0x1BECC5, bytes.fromhex("C231"))
        seed(0x0DBA80, bytes.fromhex("A0"))
        seed(0x05E219, bytes.fromhex("8D"))
        seed(0x00F959, bytes.fromhex("A20CA5A0CA"))
        seed(0x00F96A, bytes.fromhex("C920"))
        seed(0x01C508, bytes.fromhex("AD0C044AAAAFCAF37E"))
        seed(0x01C529, bytes.fromhex("C230"))
        seed(0x01C53E, bytes.fromhex("E23060"))
        seed(0x01C709, bytes.fromhex("AD03042980F03D"))
        seed(0x01C742, bytes.fromhex("22"))
        seed(0x01C749, bytes.fromhex("A60E74AE60"))
        seed(0x029895, bytes.fromhex("C220A20EA5A0CACA"))
        seed(0x0298A7, bytes.fromhex("8508"))
        seed(0x08CC3A, bytes.fromhex("DAAD0C044AAAAF7AF37E1FA4A1028F"))
        seed(0x08C453, bytes.fromhex("9E4A0C9CC10F60"))
        seed(0x1ECD8B, bytes.fromhex("AD0C04C918D009"))
        seed(0x1ECDAD, bytes.fromhex("9C28"))
        seed(0x1ECE1B, bytes.fromhex("BD800DC903"))
        seed(0x1ECE20, bytes.fromhex("9004"))
        seed(0x1ECE26, bytes.fromhex("A901"))
        seed(0x1ECECE, bytes.fromhex("AD0C0438"))
        seed(0x1ECED2, bytes.fromhex("E90A"))
        seed(0x1ECF17, bytes.fromhex("60"))
        seed(0x02DD8A + 0x84, bytes.fromhex("9000"))
        seed(0x02DE28 + 0x42, bytes.fromhex("7A"))
        # KORL bank $07 preimages
        seed(0x079665, bytes.fromhex("AF56F37E"))
        seed(0x07E42A, bytes.fromhex("64276428"))
        seed(0x0796AC, bytes.fromhex("64459C45"))
        seed(0x07A70D, bytes.fromhex("AF327E7E"))
        seed(0x07ECAD, bytes.fromhex("AF5BF47E"))
        seed(0x0789EE, bytes.fromhex("A9048D00"))

        rom_path.write_bytes(rom)
        src_path = tmp / "main.asm"
        src_path.write_text(asm_source, encoding="utf-8")
        sym_path = tmp / "mantas_test.sym"

        res = subprocess.run(
            [
                asar,
                "--no-title-check",
                "-I" + str(ROOT),
                "--symbols=wla",
                f"--symbols-path={sym_path}",
                str(src_path),
                str(rom_path),
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            errors="replace",
        )
        if res.returncode != 0:
            raise AssertionError(f"Asar compile failed:\n{res.stdout}\n{res.stderr}")

        labels: dict[str, int] = {}
        for line in sym_path.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
            if m:
                bank = int(m.group(1), 16)
                addr = int(m.group(2), 16)
                labels[m.group(3).lstrip(":")] = (bank << 16) | addr
        return rom_path.read_bytes(), labels


class TestTwinCloudMantas(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels = _build_mantas_test_rom()

    def make(self) -> MidframeDmaHarness:
        h = MidframeDmaHarness(self.rom, self.labels)
        for sym in (
            "Sprite_PrepOamCoord",
            "Sprite_CheckActive",
            "Sprite_SetSpawnedCoordinates",
        ):
            if sym in self.labels:
                h.stubs.pop(self.labels[sym], None)
        self.addCleanup(h.close)
        return h

    def _put16(self, h: MidframeDmaHarness, addr: int, val: int) -> None:
        h.put(addr, val & 0xFF)
        h.put(addr + 1, (val >> 8) & 0xFF)

    def _get16(self, h: MidframeDmaHarness, addr: int) -> int:
        return h.get(addr) | (h.get(addr + 1) << 8)

    def _tick_boss(self, h: MidframeDmaHarness, steps: int = 1) -> None:
        for _ in range(steps):
            h.put(FRAME_CTR, (h.get(FRAME_CTR) + 1) & 0xFF)
            h.call_jsl("Sprite_D8Boss_Long", x=0)

    def test_art_binaries_and_registry_catalog_consistent(self) -> None:
        for script in (
            "Scripts/Generate/build_twin_cloud_mantas_art.py",
            "Scripts/Generate/build_d8_gyorg_manta_hybrid_4bpp.py",
        ):
            res = subprocess.run(
                [sys.executable, script, "--check"],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual((ROOT / "Sprites/Bosses/d8_gyorg_obj.4bpp").stat().st_size, 8192)
        self.assertEqual((ROOT / "Sprites/Bosses/d8_gyorg_obj_solar_sp6.pal").stat().st_size, 32)
        self.assertEqual((ROOT / "Sprites/Bosses/d8_gyorg_obj_gale_sp3.pal").stat().st_size, 32)
        self.assertEqual((ROOT / "Sprites/Bosses/d8_gyorg_obj_mini_violet_sp4.pal").stat().st_size, 32)
        self.assertEqual((ROOT / "Sprites/Bosses/d8_solar_mother_bg2.4bpp").stat().st_size, 3840)
        self.assertEqual((ROOT / "Sprites/Bosses/d8_solar_mother_bg2.pal").stat().st_size, 32)
        cat = json.loads((ROOT / "Data/sprite_catalog.json").read_text(encoding="utf-8"))
        self.assertIn("Twin Cloud Mantas", cat["sprites"]["$C3"]["yaze_label"])

    def test_prep_palettes_and_fairy_revival_restore_both_rows(self) -> None:
        h = self.make()
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x00)
        h.put(ROOM_LO, 0x96)
        h.put(ROOM_HI, 0x00)
        h.put(SPR_STATE + 0, 0x09)
        h.put(SPR_XL + 0, 0x00)
        h.put(SPR_XH + 0, 0x0D)  # Room origin $0C00
        h.put(SPR_YL + 0, 0x00)
        h.put(SPR_YH + 0, 0x13)  # Room origin $1200
        h.put(CURRENT_HP, 0x20)
        # Seed vanilla SP-4 ($7EC480/$7EC680: Link shadow + Gust Jar) with known sentinel bytes
        sp4_sentinel = bytes((0x30 + i) & 0xFF for i in range(30))
        h.ram[0xC482:0xC4A0] = sp4_sentinel
        h.ram[0xC682:0xC6A0] = sp4_sentinel

        h.call_jsl("Sprite_D8Boss_Prep", x=0)

        self.assertEqual(self._get16(h, MANTA_ORIGIN_X), 0x0C00)
        self.assertEqual(self._get16(h, MANTA_ORIGIN_Y), 0x1200)
        self.assertEqual(h.get(MANTA_HP + 0), 5)
        self.assertEqual(h.get(MANTA_HP + 1), 5)
        self.assertEqual(h.get(MANTA_PUFF_MASK + 0), 0x07)
        self.assertEqual(h.get(MANTA_PUFF_MASK + 1), 0x07)
        # Prep loads target CGRAM rows for SP-6 Solar, SP-3 Gale, SP-0 Mini Violet, BG2 Row 5 Mother
        # and MUST leave SP-4 ($7EC480/$7EC680, Link shadow & Gust Jar) completely untouched!
        solar_pal = (ROOT / "Sprites/Bosses/d8_gyorg_obj_solar_sp6.pal").read_bytes()
        gale_pal = (ROOT / "Sprites/Bosses/d8_gyorg_obj_gale_sp3.pal").read_bytes()
        violet_pal = (ROOT / "Sprites/Bosses/d8_gyorg_obj_mini_violet_sp4.pal").read_bytes()
        bg2_pal = (ROOT / "Sprites/Bosses/d8_solar_mother_bg2.pal").read_bytes()
        self.assertEqual(bytes(h.ram[0xC4C2:0xC4E0]), solar_pal[2:32])
        self.assertEqual(bytes(h.ram[0xC462:0xC480]), gale_pal[2:32])
        self.assertEqual(bytes(h.ram[0xC402:0xC420]), violet_pal[2:32])
        self.assertEqual(bytes(h.ram[0xC3A2:0xC3C0]), bg2_pal[2:32])
        self.assertEqual(bytes(h.ram[0xC482:0xC4A0]), sp4_sentinel, "Prep must NOT clobber target SP-4 (Link shadow / Gust Jar)")
        self.assertEqual(bytes(h.ram[0xC682:0xC6A0]), sp4_sentinel, "Prep must NOT clobber live SP-4 (Link shadow / Gust Jar)")

        # Fairy revival in combat overwrites SP-6/SP-3/SP-0 while HP==0, then boss restores buffer & live rows without touching SP-4
        h.put(SPR_ACTION + 0, 2)  # !MACT_Combat
        h.put(MANTA_INTRO_STEP, 5)
        h.put(CURRENT_HP, 0x00)
        self._tick_boss(h)
        h.put(0x7EC4C2, 0x00)
        h.put(0x7EC6C2, 0x00)
        h.put(0x7EC462, 0x00)
        h.put(0x7EC662, 0x00)
        h.put(0x7EC418, 0x00)
        h.put(0x7EC618, 0x00)
        h.put(CURRENT_HP, 0x18)
        self._tick_boss(h)
        self.assertEqual(h.get(0x7EC4C2), solar_pal[2])
        self.assertEqual(h.get(0x7EC6C2), solar_pal[2])
        self.assertEqual(h.get(0x7EC462), gale_pal[2])
        self.assertEqual(h.get(0x7EC662), gale_pal[2])
        self.assertEqual(h.get(0x7EC418), violet_pal[0x18])
        self.assertEqual(h.get(0x7EC618), violet_pal[0x18])
        self.assertEqual(bytes(h.ram[0xC482:0xC4A0]), sp4_sentinel, "D8Boss_LoadPalettes must preserve target SP-4")
        self.assertEqual(bytes(h.ram[0xC682:0xC6A0]), sp4_sentinel, "D8Boss_LoadPalettes must preserve live SP-4")

    def test_intro_blowout_three_item_combat_loop_and_sanctuary_victory(self) -> None:
        h = self.make()
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x07)
        h.put(SUBSUBMODULE, 0x10)  # Hole drop fade-in complete, landing gated
        h.put(ROOM_LO, 0x96)
        h.put(ROOM_HI, 0x00)
        h.put(SPR_STATE + 0, 0x09)
        h.put(SPR_XL + 0, 0x00)
        h.put(SPR_XH + 0, 0x0D)  # Origin X = $0C00
        h.put(SPR_YL + 0, 0x00)
        h.put(SPR_YH + 0, 0x13)  # Origin Y = $1200
        h.put(CURRENT_HP, 0x20)
        h.put(MIRROR_SHIELD, 0x03)
        h.call_jsl("Sprite_D8Boss_Prep", x=0)
        self.assertEqual(h.get(MANTA_INTRO_STEP), 1)

        # 1. Step through pit-fall entry cinematic (wait -> fly 112f -> drop -> done -> BlowTimer 36f -> Combat)
        self._tick_boss(h, 1)
        self.assertEqual(h.get(MANTA_INTRO_STEP), 3, "Hole drop must trigger fly-in cinematic")
        self._tick_boss(h, 112)
        self.assertEqual(h.get(MANTA_INTRO_STEP), 4, "Fly-in must hand off to Link drop")
        h.put(SUBMODULE, 0x00)  # Pit landing finished
        self._tick_boss(h, 1)
        self.assertEqual(h.get(MANTA_INTRO_STEP), 5)
        self._tick_boss(h, 38)
        self.assertEqual(h.get(SPR_ACTION + 0), 2, "Intro beat must enter combat")
        self.assertEqual(h.get(SKY_QUEST_FLAGS) & 0x08, 0x08)

        # 2. (a) Gust Jar suction strips all 3 Cloud Armor puffs off Solar Manta (0)
        h.put(GUST_JAR_STATE, 1)  # Inhale
        h.put(GUST_JAR_DIR, 0)    # Up
        for _ in range(90):
            mx0 = self._get16(h, MANTA_X + 0)
            my0 = self._get16(h, MANTA_Y + 0)
            self._put16(h, LINK_X, mx0 - 8)
            self._put16(h, LINK_Y, my0 + 28)
            self._tick_boss(h)
            if h.get(MANTA_PUFF_MASK + 0) == 0:
                break
        self.assertEqual(h.get(MANTA_PUFF_MASK + 0), 0, "Gust Jar inhale must strip Solar Manta puffs")
        h.put(GUST_JAR_STATE, 0)

        # 3. (b) Mirror Shield ($7EF35A=3) reflects incoming Orb -> staggers unarmored Manta onto deck
        self._put16(h, LINK_X, 0x0C80)
        self._put16(h, LINK_Y, 0x1294)
        h.put(LINK_FACING, 0)  # Up
        h.put(LINK_SWORD_TMR, 0)
        h.put(MANTA_ORB_STATE + 0, 1)
        h.put(MANTA_ORB_OWNER + 0, 0)
        self._put16(h, MANTA_ORB_X + 0, 0x0C88)
        self._put16(h, MANTA_ORB_Y + 0, 0x129A)
        h.put(MANTA_ORB_VX + 0, 0)
        h.put(MANTA_ORB_VY + 0, 2)
        self._tick_boss(h)
        self.assertEqual(h.get(MANTA_ORB_STATE + 0), 2, "Mirror Shield facing orb must reflect it")

        for _ in range(80):
            self._tick_boss(h)
            if h.get(MANTA_STATE + 0) == 2:
                break
        self.assertEqual(h.get(MANTA_STATE + 0), 2, "Reflected orb must stagger unarmored Manta")
        self.assertIn(h.get(MANTA_TARGET_DECK + 0), (0, 1, 2))

        # 4. (c) Wing-Draft calls RocsCape_ApplyUpdraftBoost
        h.put(MANTA_DRAFT_TMR + 0, 30)
        self._put16(h, MANTA_DRAFT_X + 0, self._get16(h, LINK_X) + 8)
        self._put16(h, MANTA_DRAFT_Y + 0, self._get16(h, LINK_Y) + 12)
        h.put(self.labels["Test_RocsCapeBoostCount"], 0)
        self._tick_boss(h)
        self.assertGreater(h.get(self.labels["Test_RocsCapeBoostCount"]), 0)

        # 5. Mother HP floor: dropping Mother to 2 HP while Gale lives triggers Manta_Withdraw
        h.put(MANTA_HP + 0, 3)
        h.put(MANTA_STATE + 0, 2)
        h.put(0x7ED41A, 0)  # flash=0
        mx0 = self._get16(h, MANTA_X + 0)
        my0 = self._get16(h, MANTA_Y + 0)
        self._put16(h, LINK_X, mx0 - 8)
        self._put16(h, LINK_Y, my0 + 8)
        h.put(LINK_FACING, 0)
        h.put(LINK_SWORD_TMR, 2)
        self._tick_boss(h)
        self.assertEqual(h.get(MANTA_HP + 0), 2)
        self._tick_boss(h)
        self.assertEqual(h.get(MANTA_WITHDRAW), 1, "Mother at HP floor while Gale lives must withdraw")

        # 6. Slaying Gale triggers Phase 2 (storm turn) and calls Mother back
        h.put(MANTA_HP + 1, 1)
        h.put(MANTA_STATE + 1, 2)
        h.put(0x7ED41B, 0)
        mx1 = self._get16(h, MANTA_X + 2)
        my1 = self._get16(h, MANTA_Y + 2)
        self._put16(h, LINK_X, mx1 - 8)
        self._put16(h, LINK_Y, my1 + 8)
        h.put(LINK_FACING, 0)
        h.put(LINK_SWORD_TMR, 2)
        self._tick_boss(h)
        self.assertEqual(h.get(MANTA_HP + 1), 0)
        self.assertEqual(h.get(MANTA_PHASE2), 1)

        # 7. Finish Solar Mother -> Sanctuary Cloud -> Finale Explode -> Heart Container -> Hold -> 8th Essence clears sprite
        h.put(MANTA_HP + 0, 1)
        h.put(MANTA_STATE + 0, 2)
        h.put(0x7ED41A, 0)
        mx0 = self._get16(h, MANTA_X + 0)
        my0 = self._get16(h, MANTA_Y + 0)
        self._put16(h, LINK_X, mx0 - 8)
        self._put16(h, LINK_Y, my0 + 8)
        h.put(LINK_SWORD_TMR, 2)
        self._tick_boss(h)
        self.assertEqual(h.get(MANTA_HP + 0), 0)
        self.assertEqual(h.get(MANTA_SANCTUARY), 1)
        self.assertEqual(h.get(SPR_ACTION + 0), 3)

        self._tick_boss(h, 55)
        self.assertEqual(h.get(SPR_ACTION + 0), 4, "Sanctuary must enter Mother sink finale (!MACT_Explode)")

        h.put(self.labels["Test_HeartSpawnCount"], 0)
        self._tick_boss(h, 165)
        self.assertEqual(h.get(self.labels["Test_HeartSpawnCount"]), 1, "Finale must spawn Heart Container on Link")
        self.assertEqual(h.get(SPR_ACTION + 0), 5, "After Heart Container, boss must hold Link on Sanctuary Cloud")

        h.put(CRYSTALS, CRYSTAL_D8_SKY)
        self._tick_boss(h, 1)
        self.assertEqual(h.get(SPR_STATE + 0), 0, "Once 8th Essence is owned, boss sprite must retire cleanly")

    def test_lyra_sea_drop_and_korl_catch_finale(self) -> None:
        h_rom = bytearray(self.rom)
        h_rom[lorom_pc(0x00F96A)] = 0x6B  # SkyD8_BossExit vanilla continuation -> RTL
        h_rom[lorom_pc(0x00E772)] = 0x60  # Decompress_sprite_arbitrary -> RTS (via SkyD8_Bank00RTL)
        h_rom[lorom_pc(0x00DFB8)] = 0x60  # Do3To4Low16Bit -> RTS (via SkyD8_Bank00RTL)
        h_rom[lorom_pc(0x1BECC5)] = 0x6B  # Palettes_Load_SpriteAux1 -> RTL
        h_rom[lorom_pc(0x00DEFF)] = 0x6B  # Graphics_IncrementalVRAMUpload -> RTL
        h = MidframeDmaHarness(bytes(h_rom), self.labels)
        self.addCleanup(h.close)
        h.put(ROOM_LO, 0x96)
        h.put(ROOM_HI, 0x00)
        h.call_jsl("Test_BossExitDispatch")

        self.assertEqual(h.get(SKYD8_LYRA_DROP_PENDING), 0xA4)
        self.assertEqual(self._get16(h, ROOM_LO), 0x017F)
        self.assertEqual(self._get16(h, 0x7EC140), 0x00A4)
        self.assertEqual(self._get16(h, 0x7EC148), 0x0990)
        self.assertEqual(self._get16(h, 0x7EC14A), 0x08E0)

        # Arrive outdoors in Lyra Sea OW $A4 -> KORL_FrameTick catches Link aboard King of Red Lions!
        h.put(INDOORS, 0x00)
        h.put(OW_AREA, 0xA4)
        h.put(GAMEMODE, 0x09)
        self._put16(h, LINK_X, 0x08E0)
        self._put16(h, LINK_Y, 0x0990)
        h.call_jsl("KORL_FrameTick")

        self.assertEqual(h.get(SKYD8_LYRA_DROP_PENDING), 0x00)
        self.assertEqual(h.get(KORL_MOUNTED), 1)
        self.assertEqual(h.get(KORL_UNLOCKED) & 0x01, 0x01)
        self.assertEqual(h.get(LINK_STATE), 0x04)
        self.assertEqual(h.get(LINK_SUBSTATE), 0x01)

    def test_aggro_mother_high_low_stances_and_stagger_crash(self) -> None:
        h = self.make()
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x00)
        h.put(ROOM_LO, 0x96)
        h.put(ROOM_HI, 0x00)
        h.put(SPR_STATE + 0, 0x09)
        h.put(SPR_XL + 0, 0x00)
        h.put(SPR_XH + 0, 0x0D)  # Origin X = $0C00
        h.put(SPR_YL + 0, 0x00)
        h.put(SPR_YH + 0, 0x13)  # Origin Y = $1200
        h.put(CURRENT_HP, 0x20)
        h.call_jsl("Sprite_D8Boss_Prep", x=0)

        # Enter aggro Mother solo storm phase cleanly
        h.put(MANTA_INTRO_STEP, 5)
        h.put(SPR_ACTION + 0, 2)  # !MACT_Combat
        self._tick_boss(h, 1)  # initialize BossFx & director
        h.put(MANTA_PHASE2, 1)
        h.put(MANTA_HP + 1, 0)
        h.put(MANTA_STATE + 1, 5)  # Gale dead
        h.put(MANTA_HP + 0, 3)
        h.put(MANTA_STATE + 0, 0)  # Mother orbiting
        h.put(MANTA_WITHDRAW, 3)
        h.put(MANTA_MPAT, 0)  # !MPat_Glide
        # Keep Link safely on the cloud pad, quiet other attacks so stance timer ticks cleanly
        h.put(MANTA_ECL_TMR, 0)
        h.put(0x7ED4B9, 250)  # Manta_EclCool
        h.put(0x7ED4AF, 250)  # Manta_BoltCool
        h.put(0x7ED4B6, 250)  # Manta_VortexCool
        h.put(MANTA_TIMER + 0, 250)
        self._put16(h, LINK_X, self._get16(h, MANTA_CLOUD_PAD_X) - 8)
        self._put16(h, LINK_Y, self._get16(h, MANTA_CLOUD_PAD_Y) - 22)

        # 1. Starts in LOW stance (warm gold, Y ~ OriginY + $98)
        self._tick_boss(h, 40)
        self.assertEqual(h.get(MANTA_STANCE), 0, "Aggro Mother must start in LOW stance")
        self.assertEqual(h.get(MANTA_STANCE_PAL), 0)
        self.assertEqual(self._get16(h, 0x7EC5A8), 0x1097, "LOW stance must show warm gold BG2 Row 5")
        low_y = self._get16(h, MANTA_Y + 0) - 0x1200
        self.assertTrue(142 <= low_y <= 162, f"LOW stance local Y={low_y} out of [142..162]")

        # 2. Timed cycle transitions LOW -> HIGH (crimson flare, Y ~ OriginY + $5E)
        for _ in range(230):
            h.put(0x7ED4B9, 250)
            h.put(0x7ED4AF, 250)
            h.put(0x7ED4B6, 250)
            h.put(MANTA_TIMER + 0, 250)
            self._tick_boss(h, 1)
            if h.get(MANTA_STANCE) == 1:
                break
        self.assertEqual(h.get(MANTA_STANCE), 1, "Aggro Mother must rise to HIGH stance after LOW cycle")
        self.assertEqual(h.get(MANTA_STANCE_PAL), 1)
        self.assertEqual(self._get16(h, 0x7EC5A8), 0x0C55, "HIGH stance must load crimson-ember wing color")
        self.assertEqual(self._get16(h, 0x7EC5B8), 0x1BBF, "HIGH stance must load blazing molten-gold eye iris")
        self.assertEqual(self._get16(h, 0x7EC5BE), 0x7FFF, "HIGH stance must keep crisp white cloud highlight")

        # Let her finish climbing to HIGH altitude (Y=$5F, bob -3..+2 -> $5C..$61 = 92..97 px, clear below HUD)
        for _ in range(45):
            h.put(0x7ED4B9, 250)
            h.put(0x7ED4AF, 250)
            h.put(0x7ED4B6, 250)
            h.put(MANTA_TIMER + 0, 250)
            self._tick_boss(h, 1)
        high_y = self._get16(h, MANTA_Y + 0) - 0x1200
        self.assertTrue(91 <= high_y <= 98, f"HIGH stance local Y={high_y} out of [91..98] ($5B..$62, clear below HUD)")

        # Verify HIGH stance glides across Left/Center/Right upper-sky perches strictly inside [80..176]
        seen_xs = []
        for _ in range(300):
            h.put(0x7ED4B9, 250)
            h.put(0x7ED4AF, 250)
            h.put(0x7ED4B6, 250)
            h.put(MANTA_TIMER + 0, 250)
            self._tick_boss(h, 1)
            lx = self._get16(h, MANTA_X + 0) - 0x0C00
            self.assertTrue(80 <= lx <= 176, f"HIGH perch glide X={lx} clipped outside [80..176]")
            seen_xs.append(lx)
        self.assertLessEqual(min(seen_xs), 90, f"HIGH perch cycle must visit Left ($50=80), min={min(seen_xs)}")
        self.assertGreaterEqual(max(seen_xs), 166, f"HIGH perch cycle must visit Right ($B0=176), max={max(seen_xs)}")
        self.assertTrue(any(118 <= x <= 138 for x in seen_xs), "HIGH perch cycle must traverse Center ($80=128)")

        # 3. Stance countdown pauses while Mirror Light is active, and CastBias keeps
        # Mother's 160 px wings strictly inside [80..176] even when Link stands near center.
        tmr_before = self._get16(h, MANTA_STANCE_TMR)
        self._put16(h, LINK_X, 0x0C00 + 133)  # Link centre = 141
        self._put16(h, LINK_Y, 0x1200 + 147)
        h.put(MANTA_ECL_TMR, 40)
        h.put(0x7ED4E4, 1)  # vertical sweep column
        h.put(0x7ED4EA, 0)  # LightCaster = Mother
        self._tick_boss(h, 12)
        self.assertEqual(self._get16(h, MANTA_STANCE_TMR), tmr_before, "Stance timer must pause during Mirror Light")
        bias_x = self._get16(h, MANTA_X + 0) - 0x0C00
        self.assertTrue(80 <= bias_x <= 176, f"HIGH Mirror Light CastBias X={bias_x} must keep 160 px wings inside [80..176]")
        # Mirror Shield left/right shot from center X=128 at HIGH Mother (X=80, Y~88) must home cleanly
        self._put16(h, LINK_X, 0x0C00 + 120)  # Link centre = 128
        self._put16(h, MANTA_X + 0, 0x0C00 + 80)
        self._put16(h, 0x7ED4C6, 0x0C00 + 80)  # Manta_MPosX synced with Manta_X+0
        h.put(0x7ED4EC, 60)   # Manta_ShieldChg > 0
        h.put(0x7ED4ED, 0)    # Manta_ShieldDir = Up (absorbed column)
        h.put(0x7ED4EE, 0)    # Manta_ShieldTgt = Mother
        h.put(0x7E002F, 4)    # Turn Left toward HIGH Mother
        h.put(0x00F6, 0x80)    # Tap A to fire
        h.put(0x7ED43E, 0)    # Orb slot 0 free
        self._tick_boss(h, 1)
        h.put(0x00F6, 0x00)
        self.assertEqual(h.get(0x7ED43E), 3, "Tapping A while facing Left with charged shield must fire light bolt")
        self.assertEqual(h.get(0x7ED441), 0, "Fired light bolt from X=128 toward HIGH Mother at X=80 must home on Mother")
        h.put(0x7ED43E, 0)
        h.put(MANTA_ECL_TMR, 0)

        # 4. Stagger from HIGH crashes straight down to LOW (warm gold, Y ~ 152)
        h.put(MANTA_PUFF_MASK + 0, 0)
        h.put(MANTA_STATE + 0, 2)  # !MState_Staggered
        h.put(MANTA_TIMER + 0, 200)
        self._tick_boss(h, 25)
        self.assertEqual(h.get(MANTA_STANCE), 0, "Stagger from HIGH must crash Mother to LOW stance")
        self.assertEqual(h.get(MANTA_STANCE_PAL), 0)
        self.assertEqual(self._get16(h, 0x7EC5A8), 0x1097, "Crash to LOW must restore warm gold BG2 Row 5")
        crash_y = self._get16(h, MANTA_Y + 0) - 0x1200
        self.assertTrue(146 <= crash_y <= 158, f"Stagger crash local Y={crash_y} must settle at LOW deck ~152")

    def test_cloud_pad_continuous_wave_drift_carry_and_light_stall(self) -> None:
        h = self.make()
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x00)
        h.put(ROOM_LO, 0x96)
        h.put(ROOM_HI, 0x00)
        h.put(SPR_STATE + 0, 0x09)
        h.put(SPR_XL + 0, 0x00)
        h.put(SPR_XH + 0, 0x0D)  # Origin X = $0C00
        h.put(SPR_YL + 0, 0x00)
        h.put(SPR_YH + 0, 0x13)  # Origin Y = $1200
        h.put(CURRENT_HP, 0x20)
        h.call_jsl("Sprite_D8Boss_Prep", x=0)

        h.put(MANTA_INTRO_STEP, 5)
        h.put(SPR_ACTION + 0, 2)
        self._tick_boss(h, 1)  # HostStage = 1 (calm)
        self.assertEqual(h.get(BOSSFX_HOST_STAGE), 1)
        # Put Link squarely on the cloud pad
        px0 = self._get16(h, MANTA_CLOUD_PAD_X)
        py0 = self._get16(h, MANTA_CLOUD_PAD_Y)
        self._put16(h, LINK_X, px0 - 8)
        self._put16(h, LINK_Y, py0 - 22)
        self._tick_boss(h, 1)
        self.assertEqual(h.get(MANTA_RIDE_STATE), 3, "Link must stand on the cloud pad")

        # 1. Calm continuous drift (520 frames): never vanishes, <= 1 px/f step, carries Link every frame
        xs, ys = [], []
        prev_x = self._get16(h, MANTA_CLOUD_PAD_X)
        prev_y = self._get16(h, MANTA_CLOUD_PAD_Y)
        for _ in range(520):
            h.put(MANTA_ECL_TMR, 0)
            h.put(0x7ED4B9, 250)  # keep Mirror Light off during drift sweep
            h.put(MANTA_TIMER + 0, 250)
            h.put(MANTA_TIMER + 1, 250)
            self._tick_boss(h, 1)
            self.assertEqual(h.get(MANTA_PAD_STATE), 0, "Drifting cloud pad must never fade or vanish")
            self.assertEqual(h.get(MANTA_RIDE_STATE), 3, "Drifting cloud pad must carry Link without dropping him")
            nx = self._get16(h, MANTA_CLOUD_PAD_X)
            ny = self._get16(h, MANTA_CLOUD_PAD_Y)
            self.assertLessEqual(abs(nx - prev_x), 1, f"Pad X stepped >1 px/f ({prev_x}->{nx})")
            self.assertLessEqual(abs(ny - prev_y), 1, f"Pad Y stepped >1 px/f ({prev_y}->{ny})")
            xs.append(nx - 0x0C00)
            ys.append(ny - 0x1200)
            prev_x, prev_y = nx, ny
        self.assertLessEqual(min(xs), 68, f"Pad must sweep left side (min X={min(xs)})")
        self.assertGreaterEqual(max(xs), 188, f"Pad must sweep right side (max X={max(xs)})")
        self.assertTrue(160 <= min(ys) and max(ys) <= 172, f"Pad wave Y={min(ys)}..{max(ys)} out of [160..172]")

        # 2. Mirror Light active: pad stalls dead-still so shield holds steady
        h.put(MANTA_ECL_TMR, 40)
        stall_x = self._get16(h, MANTA_CLOUD_PAD_X)
        stall_y = self._get16(h, MANTA_CLOUD_PAD_Y)
        self._tick_boss(h, 15)
        self.assertEqual(self._get16(h, MANTA_CLOUD_PAD_X), stall_x, "Pad X must stall during Mirror Light")
        self.assertEqual(self._get16(h, MANTA_CLOUD_PAD_Y), stall_y, "Pad Y must stall during Mirror Light")
        self.assertEqual(h.get(MANTA_RIDE_STATE), 3)

    def test_door_intro_to_fall_reloads_cloud_vram_and_snaps_nw_camera(self) -> None:
        h = self.make()
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x00)
        h.put(ROOM_LO, 0x96)
        h.put(ROOM_HI, 0x00)
        h.put(SPR_STATE + 0, 0x09)
        h.put(SPR_XL + 0, 0x00)
        h.put(SPR_XH + 0, 0x0D)  # Origin X = $0C00
        h.put(SPR_YL + 0, 0x00)
        h.put(SPR_YH + 0, 0x13)  # Origin Y = $1200
        h.put(CURRENT_HP, 0x20)
        h.call_jsl("Sprite_D8Boss_Prep", x=0)

        # Capture authoritative Cloud Pad / Sanctuary Cloud VRAM bytes ($5C00-$5DFF = byte $B800-$BC00)
        expected_cloud_vram = bytes(h.vram[0xB800:0xBC00])
        self.assertTrue(any(expected_cloud_vram), "Cloud Pad VRAM must be non-empty after prep")

        # Simulate $A6 -> $96 North Boss Door entry:
        # 1) Module07_02 Slot-3 incremental upload & stale Puffstool NMI streamer clobbered VRAM $5C00-$5DFF
        h.vram[0xB800:0xBC00] = b"\xEE" * 0x400
        h.put(0x7F5ABA, 0x82)    # Puffstool_VramState armed mid-stream
        h.put(0x7E0412, 0x0D)    # $0412 still mid-upload
        # 2) Camera bounds & quadrant landed in South quadrant ($1300)
        for addr in (0x0600, 0x0602, 0x00E6, 0x00E8):
            self._put16(h, addr, 0x1300)
        for addr in (0x0604, 0x0606):
            self._put16(h, addr, 0x1310)
        for addr in (0x0608, 0x060A, 0x060C, 0x060E, 0x00E0, 0x00E2):
            self._put16(h, addr, 0x0D00)
        h.put(0x00A9, 1)
        h.put(0x00AA, 1)
        h.put(0x0013, 0)         # screen still black during .upload -> .to_fall
        h.put(MANTA_INTRO_STEP, 2)  # !Intro_Upload
        h.put(0x7ED4D7, 8)          # Manta_IntroT == 8 -> takes .to_fall

        self._tick_boss(h, 1)

        # 1) VRAM $5C00-$5DFF (Cloud Pad & Sanctuary Cloud) must be cleanly restored & streamers closed
        self.assertEqual(h.get(0x7F5ABA), 0, ".to_fall must abort stale Puffstool_VramState streamer")
        self.assertEqual(h.get(0x7E0412), 0x10, ".to_fall must close vanilla $0412 incremental upload")
        self.assertEqual(bytes(h.vram[0xB800:0xBC00]), expected_cloud_vram,
                         ".to_fall must restore Cloud Pad / Sanctuary Cloud VRAM after $0412 clobber")
        # 2) Camera bounds & scroll must be snapped to NW arena quadrant ($0C00, $1200)
        for addr in (0x0600, 0x0602, 0x00E6, 0x00E8):
            self.assertEqual(self._get16(h, addr), 0x1200, f"${addr:04X} must snap to Manta_OriginY ($1200)")
        for addr in (0x0604, 0x0606):
            self.assertEqual(self._get16(h, addr), 0x1210, f"${addr:04X} must snap to Manta_OriginY+$10")
        for addr in (0x0608, 0x060A, 0x060C, 0x060E, 0x00E0, 0x00E2):
            self.assertEqual(self._get16(h, addr), 0x0C00, f"${addr:04X} must snap to Manta_OriginX ($0C00)")
        self.assertEqual(h.get(0x00A9), 0, "$A9 quadrant X must reset to 0")
        self.assertEqual(h.get(0x00AA), 0, "$AA quadrant Y must reset to 0")
        self.assertEqual(h.get(MANTA_INTRO_STEP), 3, ".to_fall must advance into !Intro_Fly")

        # 3) Manta_PreLinkOam_Long ($02:8852, after $02:884B restores $E8) must re-lock $E8/$0600 to NW
        self._put16(h, 0x00E8, 0x1300)
        self._put16(h, 0x00E6, 0x1300)
        self._put16(h, 0x0600, 0x1300)
        h.put(0x00AA, 1)
        h.put(INDOORS, 1)
        h.put(SPR_TYPE + 0, 0xC3)   # the live Twin Mantas sprite the camera lock requires
        h.call_jsl("Manta_PreLinkOam_Long", db=0x02)
        self.assertEqual(self._get16(h, 0x00E8), 0x1200, "Manta_PreLinkOam_Long must pin $E8 to $1200")
        self.assertEqual(self._get16(h, 0x0600), 0x1200, "Manta_PreLinkOam_Long must pin $0600 to $1200")
        self.assertEqual(h.get(0x00AA), 0, "Manta_PreLinkOam_Long must keep $AA = 0")

        # 4) D3: a later visit to a beaten $96 keeps IntroStep=5 (prep exits early), but
        #    with no live $C3 sprite the hook must leave the camera alone.
        for slot in range(16):
            h.put(SPR_STATE + slot, 0x00)
        self._put16(h, 0x00E8, 0x1300)
        self._put16(h, 0x0600, 0x1300)
        h.put(0x00AA, 1)
        h.put(MANTA_INTRO_STEP, 5)
        h.call_jsl("Manta_PreLinkOam_Long", db=0x02)
        self.assertEqual(self._get16(h, 0x00E8), 0x1300, "Beaten $96: hook must not pin $E8")
        self.assertEqual(self._get16(h, 0x0600), 0x1300, "Beaten $96: hook must not pin $0600")
        self.assertEqual(h.get(0x00AA), 1, "Beaten $96: hook must not touch $AA")

    def test_cast_bias_cap_only_for_high_stance_mother(self) -> None:
        # Sky Beam overhaul: vertical columns preserve overhead targets (Mother [80..176], Gale [34..222])
        # so overhead UP+A shots remain centered, while out-of-bounds targets clamp and band pushes sideways.
        cases = (
            ("Gale, overhead column", 4, 1, 0, 0, 0x0C80, 0x0C80 + 10, 0x0C80 + 10),
            ("Mother LOW, overhead column", 0, 0, 0, 0, 0x0C80, 0x0C80 + 10, 0x0C80 + 10),
            ("Mother HIGH, overhead column", 0, 0, 1, 0, 0x0C80, 0x0C80 + 10, 0x0C80 + 10),
            ("Mother HIGH, off-left clamp", 0, 0, 1, 0, 0x0C80, 0x0C10, 0x0C50),
            ("Mother HIGH, horizontal band pushes >=64 px right", 0, 0, 1, 2, 0x0C50, 0x0C50 + 10, 0x0C58 + 64),
            ("Mother HIGH, horizontal band clamps at $B0", 0, 0, 1, 2, 0x0C80, 0x0C80 + 10, 0x0CB0),
        )
        for name, x_index, caster, stance, ecl_mode, link_x, in_x, want_x in cases:
            with self.subTest(name):
                h = self.make()
                self._put16(h, MANTA_ORIGIN_X, 0x0C00)
                self._put16(h, LINK_X, link_x)
                self._put16(h, LINK_Y, 0x1298)          # Link row (+12) = $12A4
                h.put(MANTA_ECL_TMR, 40)
                h.put(MANTA_LIGHT_CASTER, caster)
                h.put(MANTA_ECL_MODE, ecl_mode)
                h.put(MANTA_RIDE_STATE, 0)
                h.put(MANTA_STANCE, stance)
                self._put16(h, 0x0000, in_x)
                self._put16(h, 0x0002, 0x125F)
                h.call_jsl("Manta_CastBias_Long", x=x_index, db=0x7E)
                self.assertEqual(self._get16(h, 0x0000), want_x, f"{name}: got X={self._get16(h, 0x0000):#06x}")

    def test_sanctuary_hold_disables_bg2_and_locks_0122_to_origin_y(self) -> None:
        h = self.make()
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x00)
        h.put(ROOM_LO, 0x96)
        h.put(ROOM_HI, 0x00)
        h.put(SPR_STATE + 0, 0x09)
        h.put(SPR_XL + 0, 0x00)
        h.put(SPR_XH + 0, 0x0D)  # Origin X = $0C00
        h.put(SPR_YL + 0, 0x00)
        h.put(SPR_YH + 0, 0x13)  # Origin Y = $1200
        h.put(CURRENT_HP, 0x20)
        h.put(CRYSTALS, 0x7F)
        h.call_jsl("Sprite_D8Boss_Prep", x=0)

        # Enter end of Manta_RunFinale_Long (.heart transition) with BG2 currently enabled
        h.put(MANTA_INTRO_STEP, 5)
        h.put(MANTA_SANCTUARY, 1)
        h.put(MANTA_BLOW_TIMER, 0)
        h.put(SPR_ACTION + 0, 4)  # !MACT_Explode
        h.put(0x001C, 0x17)       # TM: BG1+BG2+BG3+OBJ
        h.put(0x001D, 0x17)       # TS: BG1+BG2+BG3+OBJ
        self._put16(h, 0x7ED4AA, 0x0C80)  # Manta_IslandX
        self._put16(h, 0x7ED4AC, 0x1290)  # Manta_IslandY

        self._tick_boss(h, 1)
        self.assertEqual(h.get(SPR_ACTION + 0), 5, "Finale .heart must advance into !MACT_Hold")
        self.assertEqual(h.get(0x001C) & 0x02, 0, "Finale .heart must switch off BG2 on TM ($1C)")
        self.assertEqual(h.get(0x001D) & 0x02, 0, "Finale .heart must switch off BG2 on TS ($1D)")

        # Tick Manta_RunHold_Long while waiting for 8th Essence receipt + Ancilla3E rise
        self._tick_boss(h, 3)
        self.assertEqual(h.get(0x001C) & 0x02, 0, "Sanctuary hold must keep BG2 off on TM ($1C)")
        self.assertEqual(h.get(0x001D) & 0x02, 0, "Sanctuary hold must keep BG2 off on TS ($1D)")
        self.assertEqual(self._get16(h, 0x7ED486), 0x1200, "Manta_Bg2Vofs must equal Manta_OriginY ($1200)")
        self.assertEqual(self._get16(h, 0x0122), 0x1200,
                         "$0122 must equal Manta_OriginY ($1200) so Ancilla3E_RisingCrystal finishes on-screen")
        # Once 8th Essence crystal bit is set, hold retires boss sprite & parks BG2 offscreen ($0180)
        h.put(CRYSTALS, 0xFF)
        self._tick_boss(h, 1)
        self.assertEqual(h.get(SPR_STATE + 0), 0, "Sanctuary hold must retire boss sprite once Crystals bit 7 is set")
        self.assertEqual(self._get16(h, 0x7ED486), 0x0180, "Hold .done must park Manta_Bg2Vofs at blank row $0180")
        self.assertEqual(self._get16(h, 0x0122), 0x0180, "Hold .done must park $0122 at blank row $0180 before Module07_18")

    def test_sp4_untouched_during_intro_guard_and_odd_mini_uses_sp0(self) -> None:
        h = self.make()
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x00)
        h.put(ROOM_LO, 0x96)
        h.put(ROOM_HI, 0x00)
        h.put(SPR_STATE + 0, 0x09)
        h.put(SPR_XL + 0, 0x00)
        h.put(SPR_XH + 0, 0x0D)  # Origin X = $0C00
        h.put(SPR_YL + 0, 0x00)
        h.put(SPR_YH + 0, 0x13)  # Origin Y = $1200
        h.put(CURRENT_HP, 0x20)

        # Seed SP-4 ($7EC480/$7EC680) with vanilla emerald/gold/black shadow sentinel
        sp4_vanilla = bytes((0x11 + i * 3) & 0xFF for i in range(30))
        h.ram[0xC482:0xC4A0] = sp4_vanilla
        h.ram[0xC682:0xC6A0] = sp4_vanilla
        h.call_jsl("Sprite_D8Boss_Prep", x=0)

        # Trigger D8Boss_GuardIntroPalettes_Long during intro (SprAction == 0) after live fade-in
        h.put(MANTA_INTRO_STEP, 5)
        h.put(MANTA_BLOW_TIMER, 12)
        h.put(0x7EC6C4, 0x11)  # nonzero live row so guard requests live reload
        h.put(0x7EC618, 0x00)  # stale live SP-0 violet entry
        self._tick_boss(h, 2)

        violet_pal = (ROOT / "Sprites/Bosses/d8_gyorg_obj_mini_violet_sp4.pal").read_bytes()
        self.assertEqual(bytes(h.ram[0xC402:0xC420]), violet_pal[2:32], "Intro guard must sync violet Mini row into target SP-0")
        self.assertEqual(bytes(h.ram[0xC602:0xC620]), violet_pal[2:32], "Intro guard must sync violet Mini row into live SP-0")
        self.assertEqual(bytes(h.ram[0xC482:0xC4A0]), sp4_vanilla, "Intro guard must never overwrite target SP-4")
        self.assertEqual(bytes(h.ram[0xC682:0xC6A0]), sp4_vanilla, "Intro guard must never overwrite live SP-4")

        # Verify Mini Gyorg OAM props: even mini (0) uses SP-3 ($27), odd mini (1) uses SP-0 ($21, NOT SP-4 $29)
        h.put(SPR_ACTION + 0, 2)  # !MACT_Combat
        h.put(0x7ED490, 1)  # Manta_MiniState[0] = Circle
        h.put(0x7ED491, 1)  # Manta_MiniState[1] = Circle
        h.put(0x7ED492, 60)  # Manta_MiniTimer[0] >= 30 (no blink)
        h.put(0x7ED493, 60)  # Manta_MiniTimer[1] >= 30 (no blink)
        self._put16(h, 0x7ED49E, 0x0C60)  # Manta_MiniX[0]
        self._put16(h, 0x7ED4A0, 0x0CA0)  # Manta_MiniX[1]
        self._put16(h, 0x7ED4A2, 0x1270)  # Manta_MiniY[0]
        self._put16(h, 0x7ED4A4, 0x1270)  # Manta_MiniY[1]
        h.put(0x7ED410, 0)  # Mother alive
        h.put(0x7ED406, 0)  # Sanctuary=0
        self._tick_boss(h, 1)
        # First 6 OAM slots in boss block ($0800..) are mini 0 (slots 0..2) and mini 1 (slots 3..5)
        mini0_props = [h.get(0x0800 + s * 4 + 3) for s in range(3)]
        mini1_props = [h.get(0x0800 + s * 4 + 3) for s in range(3, 6)]
        self.assertEqual(mini0_props, [0x27, 0x27, 0x27], "Even Mini Gyorg OAM must draw with SP-3 ($27)")
        self.assertEqual(mini1_props, [0x21, 0x21, 0x21], "Odd Mini Gyorg OAM must draw with SP-0 ($21), keeping SP-4 for Link shadow & Gust Jar")

        # Verify Mini Gyorg pop puff & active armor puffs emit OBJ priority 2 ($27/$67, NEVER prio-1 $17/$57)
        # so Region-A boss slots never punch an invisible BG2 hole through Link.
        h.put(0x7ED490, 3)  # Manta_MiniState[0] = !MiniSt_Pop
        h.put(0x7ED491, 0)  # Manta_MiniState[1] = rest
        h.put(0x7ED492, 10)  # Pop timer > 0
        h.put(MANTA_PUFF_MASK + 0, 0x07)  # 3 active armor puffs on Mother
        h.put(MANTA_PUFF_MASK + 1, 0x00)
        self._put16(h, LINK_X, 0x0C20)  # far from Mother puffs so they emit in Region A
        self._put16(h, LINK_Y, 0x1220)
        h.ram[0x0800:0x0880] = b"\xF0" * 0x80
        self._tick_boss(h, 1)
        pop_tile = h.get(0x0800 + 2)
        pop_prop = h.get(0x0800 + 3)
        self.assertEqual(pop_tile, 0xA2, "Popping Mini Gyorg must draw !MTile_PuffB ($A2)")
        self.assertEqual(pop_prop, 0x27, "Mini Gyorg pop puff in Region A must use prio 2 ($27), never prio 1 ($17)")
        # Scan all active Region-A OAM entries emitted by boss ($0800..$087F) for prio < 2
        region_a_low_prio = []
        for slot in range(32):
            base = 0x0800 + slot * 4
            if h.get(base + 1) != 0xF0:
                attr = h.get(base + 3)
                prio = (attr >> 4) & 0x03
                if prio < 2:
                    region_a_low_prio.append((slot, h.get(base + 2), attr))
        self.assertEqual(region_a_low_prio, [], f"Region-A D8 boss OAM must never emit prio < 2 (OAM hole over Link): {region_a_low_prio}")

    def test_no_midair_floor_after_carrier_death_or_past_wingtip(self) -> None:
        h = self.make()
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x00)
        h.put(ROOM_LO, 0x96)
        h.put(ROOM_HI, 0x00)
        h.put(SPR_STATE + 0, 0x09)
        h.put(SPR_XL + 0, 0x00)
        h.put(SPR_XH + 0, 0x0D)  # Origin X = $0C00
        h.put(SPR_YL + 0, 0x00)
        h.put(SPR_YH + 0, 0x13)  # Origin Y = $1200
        h.put(CURRENT_HP, 0x20)
        h.call_jsl("Sprite_D8Boss_Prep", x=0)

        # Enter combat cleanly so $7F2000/$7F3000 is pit-filled ($20) and BossFx initialized
        h.put(MANTA_INTRO_STEP, 5)
        h.put(SPR_ACTION + 0, 2)  # !MACT_Combat
        self._tick_boss(h, 1)

        def _tile_at_feet(lx: int, ly: int) -> tuple[int, int]:
            tx = ((lx + 8) & 0x1FF) >> 3
            ty = ((ly + 18) & 0x1FF) >> 3
            off = (ty << 6) + tx
            return h.get(0x7F2000 + off), h.get(0x7F3000 + off)

        # 1. Link standing on Mother's back gets solid floor ($00); walking 40px past Mother's right wingtip
        #    MUST clear Manta_GroundBlk to $FFFF and restore BOTH old & new tiles in $7F2000/$7F3000 to pit ($20).
        h.put(MANTA_PHASE2, 1)
        h.put(MANTA_HP + 1, 0)
        h.put(MANTA_STATE + 1, 5)  # Gale dead
        h.put(MANTA_HP + 0, 2)
        h.put(MANTA_STATE + 0, 0)
        h.put(MANTA_WITHDRAW, 3)
        h.put(MANTA_MPAT, 0)       # !MPat_Glide
        h.put(0x7ED4B9, 250)       # Manta_EclCool
        h.put(0x7ED4AF, 250)       # Manta_BoltCool
        h.put(0x7ED4B6, 250)       # Manta_VortexCool
        h.put(MANTA_TIMER + 0, 250)
        self._put16(h, MANTA_CLOUD_PAD_X, 0x0C40)
        self._put16(h, MANTA_CLOUD_PAD_Y, 0x12A6)

        # Sync Mother & Prev to center (0x0C80, 0x1298) and place Link on her back
        self._put16(h, 0x7ED4C6, 0x0C80)  # Manta_MPosX
        self._put16(h, 0x7ED4C8, 0x1298)  # Manta_MPosY
        self._put16(h, MANTA_X + 0, 0x0C80)
        self._put16(h, MANTA_Y + 0, 0x1298)
        self._put16(h, 0x7ED478, 0x0C80)  # Manta_MotherPrevX
        self._put16(h, 0x7ED47A, 0x1298)  # Manta_MotherPrevY
        self._put16(h, LINK_X, 0x0C78)
        self._put16(h, LINK_Y, 0x1288)
        h.put(0x0024, 0)  # Z=0 (grounded)
        h.put(0x005B, 0)  # not falling
        self._tick_boss(h, 1)
        self.assertEqual(h.get(MANTA_RIDE_STATE), 1, "Link centered on Mother must ride Mother")
        old_blk = self._get16(h, MANTA_GROUND_BLK)
        self.assertNotEqual(old_blk, 0xFFFF, "Riding Mother must stamp a floor block")
        self.assertEqual(_tile_at_feet(self._get16(h, LINK_X), self._get16(h, LINK_Y)), (0x00, 0x00))

        # Now place Link at screen X=228, Y=129 (40+ px past Mother's right wingtip, exact 1:24 repro coordinates!)
        self._put16(h, LINK_X, 0x0C00 + 228)
        self._put16(h, LINK_Y, 0x1200 + 129)
        self._tick_boss(h, 1)
        self.assertEqual(h.get(MANTA_RIDE_STATE), 0, "Link 40px past Mother wingtip must not ride Mother")
        self.assertEqual(self._get16(h, MANTA_GROUND_BLK), 0xFFFF, "Off-carrier Link must leave no active floor block")
        self.assertEqual(h.get(0x7F2000 + old_blk), 0x20, "Previous floor patch in Map A must be restored to pit ($20)")
        self.assertEqual(h.get(0x7F3000 + old_blk), 0x20, "Previous floor patch in Map B must be restored to pit ($20)")
        self.assertEqual(_tile_at_feet(0x0C00 + 228, 0x1200 + 129), (0x20, 0x20), "Empty sky under Link's feet must be pit ($20)")

        # 2. Exact 1:24 transition repro: Link was riding Gale (AirFrom=2) when Gale died (HP[1]=0) while
        #    Mother is returning off-screen AND a Storm Vortex is surging right (+1). Link MUST NOT get
        #    invisible midair floor and MUST NOT be shoved across empty sky by the vortex!
        h.put(MANTA_AIR_FROM, 2)
        h.put(MANTA_RIDE_STATE, 0)
        h.put(MANTA_HP + 1, 0)
        h.put(MANTA_HP + 0, 2)
        h.put(MANTA_MPAT, 5)  # !MPat_Return (flying in from offscreen)
        self._put16(h, 0x7ED4C6, 0x0C00 + 0x140)  # Manta_MPosX
        self._put16(h, MANTA_X + 0, 0x0C00 + 0x140)
        self._put16(h, 0x7ED478, 0x0C00 + 0x140)
        h.put(MANTA_VORTEX_TMR, 100)  # active surge (< 140)
        h.put(MANTA_VORTEX_DIR, 1)    # pushing right
        self._put16(h, LINK_X, 0x0C00 + 151)
        self._put16(h, LINK_Y, 0x1200 + 133)
        h.put(0x0024, 0xFF)  # grounded Z=-1
        h.put(0x005B, 0)
        self._tick_boss(h, 4)
        self.assertEqual(h.get(MANTA_RIDE_STATE), 0, "Dead Gale under Link must not hold Link riding")
        self.assertEqual(h.get(MANTA_AIR_FROM), 0, "Stale dead-carrier Manta_AirFrom must be cleared")
        self.assertEqual(self._get16(h, MANTA_GROUND_BLK), 0xFFFF, "Dead Gale over empty sky must NEVER stamp midair floor")
        self.assertEqual(
            _tile_at_feet(self._get16(h, LINK_X), self._get16(h, LINK_Y)),
            (0x20, 0x20),
            "Sky beneath Link after Gale death must remain pit ($20)",
        )
        self.assertEqual(self._get16(h, LINK_X), 0x0C00 + 151, "Storm vortex must not push Link while off a Manta (ride==0)")

        # 3. Pit fall recovery while Mother is returning (MPat==5) respawns Link onto Cloud Pad cleanly,
        #    and if Gale is alive but rolled belly-up (Manta_GaleFlip != 0), respawn also picks Cloud Pad.
        h.put(MANTA_VORTEX_TMR, 0)
        h.put(MANTA_FELL_FLAG, 1)
        h.put(0x005B, 0)
        self._tick_boss(h, 1)
        self.assertEqual(h.get(MANTA_RIDE_STATE), 3, "Pit respawn while Mother returns must land squarely on Cloud Pad")

        h.put(MANTA_HP + 1, 2)
        h.put(MANTA_STATE + 1, 0)
        h.put(MANTA_GALE_FLIP, 0x80)  # belly-up Gale has no footing
        h.put(MANTA_FELL_FLAG, 1)
        self._tick_boss(h, 1)
        self.assertEqual(h.get(MANTA_RIDE_STATE), 3, "Pit respawn while Gale is belly-up must land on Cloud Pad, not fall twice")

    def test_option_a_single_spotlight_breather_stagger_and_mini_gating(self) -> None:
        h = self.make()
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x00)
        h.put(ROOM_LO, 0x96)
        h.put(ROOM_HI, 0x00)
        h.put(SPR_STATE + 0, 0x09)
        h.put(SPR_XL + 0, 0x00)
        h.put(SPR_XH + 0, 0x0D)  # Origin X = $0C00
        h.put(SPR_YL + 0, 0x00)
        h.put(SPR_YH + 0, 0x13)  # Origin Y = $1200
        h.put(CURRENT_HP, 0x20)
        h.put(MANTA_BREATHER, 0x55)  # stale breather from a prior fight must clear on combat init
        h.call_jsl("Sprite_D8Boss_Prep", x=0)

        def call_jsl_xy(sym: str, x: int = 0, y: int = 0, a: int = 0, db: int = 0x7E, mf: bool = True) -> None:
            entry = h.addr(sym)
            sp = h.cpu.sp
            h.ram[sp] = 0x00
            h.ram[sp - 1] = 0x6F
            h.ram[sp - 2] = 0xFF
            h.cpu.sp = sp - 3
            h.cpu.k = (entry >> 16) & 0xFF
            h.cpu.pc = entry & 0xFFFF
            h.cpu.db = db
            h.cpu.dp = 0
            h.cpu.mf = mf
            h.cpu.xf = True
            h.cpu.a = a & 0xFFFF
            h.cpu.x = x & 0xFFFF
            h.cpu.y = y & 0xFFFF
            for _ in range(120000):
                pc = (h.cpu.k << 16) | h.cpu.pc
                if pc == 0x007000:
                    return
                if pc in h.stubs:
                    h.stubs[pc](h)
                h.lib.cpu_runOpcode(h.p)
            raise AssertionError(f"Instruction ceiling in {sym}")

        # 1. Combat init clears stale breather and seeds Calm EclCool = 180
        h.put(MANTA_INTRO_STEP, 5)
        h.put(SPR_ACTION + 0, 2)  # !MACT_Combat
        h.put(FRAME_CTR, 0x00)    # next tick sets FRAME_CTR = 1 (odd -> EclCool skips dec)
        self._tick_boss(h, 1)
        self.assertEqual(h.get(MANTA_BREATHER), 0, "Combat init must clear stale Manta_Breather")
        self.assertEqual(h.get(MANTA_ECL_COOL), 180, "Calm combat init must seed EclCool = 180")

        # 2. Storm turn resets BoltCool = 150 (never frame 1!) and VortexCool = 210,
        #    and aborting an active Eclipse on storm turn arms the 60f Storm breather.
        h.put(MANTA_ECL_TMR, 40)
        h.put(MANTA_PHASE2, 1)
        self._tick_boss(h, 1)
        self.assertEqual(h.get(BOSSFX_HOST_STAGE), 2, "Phase 2 must enter Storm host stage")
        self.assertEqual(h.get(MANTA_BOLT_COOL), 150, "Storm turn must reset BoltCool = 150")
        self.assertEqual(h.get(MANTA_VORTEX_COOL), 210, "Storm turn must reset VortexCool = 210")
        self.assertEqual(h.get(MANTA_ECL_TMR), 0, "Storm turn must abort Calm Eclipse")
        self.assertEqual(h.get(MANTA_BREATHER), 59, "Aborted Eclipse sets 60f Storm breather, decremented once by PaceTick")

        # 3. Idle countdown: Manta_Breather AND Manta_BoltCool both decrement 1/frame cleanly (no A-clobber!)
        #    and while Manta_Breather > 0, ZERO spotlights (Bolt/Vortex/Eclipse/Dive) may arm even with cooldown == 0.
        h.put(MANTA_HP + 0, 3)
        h.put(MANTA_HP + 1, 2)
        h.put(MANTA_STATE + 0, 0)
        h.put(MANTA_STATE + 1, 0)
        h.put(MANTA_WITHDRAW, 3)
        h.put(MANTA_MPAT, 0)
        h.put(MANTA_TIMER + 0, 200)
        h.put(MANTA_TIMER + 1, 200)
        h.put(0x7FA3F5, 0)  # BossFx_PalCount = 0 so Vortex is otherwise eligible
        # Put Link squarely on Mother so Bolt & Vortex would arm if not gated
        mx0 = self._get16(h, MANTA_X + 0)
        my0 = self._get16(h, MANTA_Y + 0)
        self._put16(h, LINK_X, mx0 - 8)
        self._put16(h, LINK_Y, my0 - 16)
        h.put(MANTA_BREATHER, 10)
        h.put(MANTA_BOLT_COOL, 12)
        h.put(MANTA_VORTEX_COOL, 0)
        h.put(MANTA_ECL_COOL, 0)
        self._tick_boss(h, 3)
        self.assertEqual(h.get(MANTA_BREATHER), 7, "Idle Manta_Breather must count down 1/f")
        self.assertEqual(h.get(MANTA_BOLT_COOL), 9, "Idle Manta_BoltCool must count down 1/f cleanly")
        self.assertEqual(h.get(MANTA_VORTEX_TMR), 0, "Breather gate must block Storm Vortex arming")
        self.assertEqual(h.get(MANTA_ECL_TMR), 0, "Breather gate must block Mirror Light arming")

        # Even with BoltCool == 0 and Gale ready to dive, breather > 0 blocks Bolt and Dive
        h.put(MANTA_BOLT_COOL, 0)
        h.put(MANTA_BREATHER, 5)
        self._tick_boss(h, 1)
        self.assertEqual(h.get(MANTA_BOLT_TMR), 0, "Breather gate must block Storm Bolt arming")
        call_jsl_xy("Manta_CanArmSpotlight_Long")
        self.assertFalse(h.cpu.c, "Manta_CanArmSpotlight_Long must return carry clear while Manta_Breather > 0")

        # 4. Frozen parallel cooldowns: while any spotlight (EclTmr/BoltTmr/VortexTmr), ShieldChg, or Staggered
        #    is active, BoltCool, VortexCool, EclCool, and Breather stay 100% frozen!
        h.put(MANTA_ECL_TMR, 30)
        h.put(MANTA_BOLT_COOL, 40)
        h.put(MANTA_VORTEX_COOL, 40)
        h.put(MANTA_ECL_COOL, 40)
        h.put(MANTA_BREATHER, 20)
        self._tick_boss(h, 6)
        self.assertEqual(h.get(MANTA_BOLT_COOL), 40, "BoltCool must freeze while Eclipse is live")
        self.assertEqual(h.get(MANTA_VORTEX_COOL), 40, "VortexCool must freeze while Eclipse is live")
        self.assertEqual(h.get(MANTA_BREATHER), 20, "Manta_Breather must freeze while Eclipse is live")

        # Finishing Storm Bolt with FRAME_CTR & $3F == $3F must clamp BoltCool to $FF (no 8-bit wrap!) and set 60f breather
        h.put(MANTA_ECL_TMR, 0)
        h.put(MANTA_BREATHER, 0)
        h.put(MANTA_BOLT_TMR, 1)
        h.put(FRAME_CTR, 0x3F)
        call_jsl_xy("Manta_BoltStep_Long", x=0)
        self.assertEqual(h.get(MANTA_BOLT_TMR), 0)
        self.assertEqual(h.get(MANTA_BOLT_COOL), 0xFF, "Post-strike BoltCool must saturate at $FF, never wrap")
        self.assertEqual(h.get(MANTA_BREATHER), 60, "Finishing Storm Bolt must arm 60f Storm breather")

        # 5. Stagger & Charged-Shield protection + Recovery puffs:
        #    (a) Staggered Mother CANNOT cast Mirror Light even on solo Cloud Pad with EclCool==0 & Breather==0
        h.put(MANTA_HP + 1, 0)
        h.put(MANTA_STATE + 1, 5)
        h.put(MANTA_STATE + 0, 2)  # !MState_Staggered
        h.put(MANTA_TIMER + 0, 120)
        h.put(MANTA_BREATHER, 0)
        h.put(MANTA_ECL_COOL, 0)
        h.put(MANTA_ECL_TMR, 0)
        h.put(MANTA_BOLT_COOL, 50)
        h.put(MANTA_VORTEX_COOL, 50)
        h.put(MANTA_PAD_TIME, 80)
        px0 = self._get16(h, MANTA_CLOUD_PAD_X)
        py0 = self._get16(h, MANTA_CLOUD_PAD_Y)
        self._put16(h, LINK_X, px0 - 8)
        self._put16(h, LINK_Y, py0 - 22)
        self._tick_boss(h, 6)
        self.assertEqual(h.get(MANTA_ECL_TMR), 0, "Staggered Mother must NEVER cast Mirror Light")
        self.assertEqual(h.get(MANTA_BOLT_COOL), 50, "BoltCool must freeze while Mother is staggered")
        self.assertEqual(h.get(MANTA_VORTEX_COOL), 50, "VortexCool must freeze while Mother is staggered")
        self.assertEqual(self._get16(h, MANTA_CLOUD_PAD_X), px0, "Cloud Pad X must stall while a Manta is staggered")
        self.assertEqual(self._get16(h, MANTA_CLOUD_PAD_Y), py0, "Cloud Pad Y must stall while a Manta is staggered")

        #    (b) Orb charge blocked during Staggered and during ShieldChg > 0 (defers timer to 50)
        h.put(MANTA_TIMER + 0, 0)
        call_jsl_xy("Manta_MayCharge_Long", x=0)
        self.assertFalse(h.cpu.c, "Manta_MayCharge_Long must block orb charge while staggered")
        self.assertEqual(h.get(MANTA_TIMER + 0), 50, "Blocked orb charge must defer timer to 50f")

        h.put(MANTA_STATE + 0, 0)
        h.put(MANTA_SHIELD_CHG, 45)
        h.put(MANTA_TIMER + 0, 0)
        call_jsl_xy("Manta_MayCharge_Long", x=0)
        self.assertFalse(h.cpu.c, "Manta_MayCharge_Long must block orb charge while ShieldChg > 0")
        self.assertEqual(h.get(MANTA_TIMER + 0), 50)
        h.put(MANTA_SHIELD_CHG, 0)

        #    (c) Stagger recovery helper sets 90f breather and $03 puffs at Storm HP>=2, $07 only at Storm HP<=1
        h.put(MANTA_BREATHER, 0)
        h.put(MANTA_PHASE2, 1)
        h.put(MANTA_HP + 0, 2)
        call_jsl_xy("Manta_RecoverPuffsAndGap_Long", x=0)
        self.assertEqual(h.cpu.a & 0xFF, 0x03, "Storm recovery at HP>=2 must respawn 2 puffs ($03)")
        self.assertEqual(h.get(MANTA_BREATHER), 90, "Stagger recovery must arm 90f breather")

        h.put(MANTA_HP + 0, 1)
        call_jsl_xy("Manta_RecoverPuffsAndGap_Long", x=0)
        self.assertEqual(h.cpu.a & 0xFF, 0x07, "Storm recovery at final HP<=1 must respawn 3 puffs ($07)")

        # 6. 1-mini Storm cap & wide-orbit / harmless / immediate swoop-cancel gating
        h.put(MANTA_BREATHER, 0)
        h.put(MANTA_ECL_TMR, 0)
        h.put(MANTA_BOLT_TMR, 0)
        h.put(MANTA_VORTEX_TMR, 0)
        h.put(MANTA_STATE + 0, 0)
        h.put(MANTA_STATE + 1, 5)
        h.put(MANTA_RIDE_STATE, 1)  # riding Mother
        h.put(MANTA_HP + 0, 2)
        call_jsl_xy("Manta_MiniMaySpawn_Long", y=0)
        self.assertTrue(h.cpu.c, "Storm riding Mother at HP=2 must allow mini 0")
        call_jsl_xy("Manta_MiniMaySpawn_Long", y=1)
        self.assertFalse(h.cpu.c, "Storm riding Mother at HP>=2 must cap at 1 mini (block mini 1)")

        h.put(MANTA_HP + 0, 1)
        call_jsl_xy("Manta_MiniMaySpawn_Long", y=1)
        self.assertTrue(h.cpu.c, "Storm at final HP<=1 with no spotlight must allow 2nd mini")

        h.put(MANTA_BOLT_TMR, 20)
        call_jsl_xy("Manta_MiniMaySpawn_Long", y=0)
        self.assertFalse(h.cpu.c, "Active Storm Bolt must block Mini-Gyorg spawns")

        # Harmless contact & immediate swoop cancel during spotlight / Cloud Pad
        self._put16(h, LINK_X, 0x0C80)
        self._put16(h, LINK_Y, 0x1280)
        self._put16(h, 0x0000, 0x0C88)  # mini center == Link center
        self._put16(h, 0x0002, 0x128C)
        h.put(MANTA_MINI_STATE + 0, 2)  # !MiniSt_Swoop
        h.put(MANTA_MINI_TMR + 0, 15)
        call_jsl_xy("Manta_MiniContact_Long", y=0, mf=False)  # M=16 entry
        self.assertFalse(h.cpu.c, "Mini-Gyorg must be harmless while BoltTmr > 0")

        # Active swoop must cancel immediately to Circle (1) with Storm re-swoop timer = 95 when Cloud Pad or Bolt is live
        h.put(MANTA_BOLT_TMR, 0)
        h.put(MANTA_RIDE_STATE, 3)  # on Cloud Pad
        call_jsl_xy("Manta_MiniContact_Long", y=0, mf=False)
        self.assertFalse(h.cpu.c, "Mini-Gyorg must be harmless while Link stands on Cloud Pad")
        self._put16(h, MANTA_MINI_X + 0, 0x0C80)
        self._put16(h, MANTA_MINI_Y + 0, 0x1280)
        self._put16(h, LINK_X, self._get16(h, MANTA_CLOUD_PAD_X) - 8)
        self._put16(h, LINK_Y, self._get16(h, MANTA_CLOUD_PAD_Y) - 22)
        h.put(MANTA_BOLT_COOL, 200)
        h.put(MANTA_VORTEX_COOL, 200)
        h.put(MANTA_ECL_COOL, 200)
        self._tick_boss(h, 1)
        self.assertEqual(h.get(MANTA_MINI_STATE + 0), 1, "Active Mini swoop must cancel immediately to Circle on Cloud Pad")
        self.assertEqual(h.get(MANTA_MINI_TMR + 0), 95, "Cancelled Storm Mini swoop must reset re-swoop timer to 95f")

    def test_07_pit_floor_banner_suppression_and_door_transition_guards(self) -> None:
        """Room $0096 pit falls leave $04A0=0 (no 1F spam), other rooms keep vanilla $04A0=1, and $A6->$96 sub=2 guards block premature VRAM/scroll corruption."""
        h = self.make()
        QUAD_CALL_CTR = 0x7F5FFA

        def call_jsl(addr: int, *, db: int = 0x02, mf: bool = True, xf: bool = True, a: int = 0, x: int = 0) -> None:
            ret = 0x30FEFF
            h.put(0x0001FF, (ret >> 16) & 0xFF)
            h.put(0x0001FE, (ret >> 8) & 0xFF)
            h.put(0x0001FD, ret & 0xFF)
            h.cpu.sp = 0x01FC
            h.cpu.k = (addr >> 16) & 0xFF
            h.cpu.pc = addr & 0xFFFF
            h.cpu.a = a
            h.cpu.x = x
            h.cpu.y = 0
            h.cpu.mf = mf
            h.cpu.xf = xf
            h.cpu.db = db
            h.cpu.dp = 0
            for _ in range(5000):
                if (((h.cpu.k & 0xFF) << 16) | (h.cpu.pc & 0xFFFF)) == 0x30FF00:
                    return
                h.lib.cpu_runOpcode(h.p)
            raise AssertionError(f"JSL ${addr:06X} did not return")

        # 1. D8Boss_PitRecoverFloorBanner ($02:9633): Room $0096 suppresses $04A0 & $012F, still calls $02:B8CB & clears $037B!
        banner_fn = self.labels["D8Boss_PitRecoverFloorBanner"]
        h.put(INDOORS, 1)
        self._put16(h, ROOM_LO, 0x0096)
        h.put(0x04A0, 0x05)  # pre-seeded stale value must be cleared to 0
        h.put(0x012F, 0x00)
        h.put(0x037B, 0x01)
        h.put(QUAD_CALL_CTR, 0)
        call_jsl(banner_fn, db=0x02)
        self.assertEqual(h.get(0x04A0), 0x00, "Room $0096 pit recovery must keep floor-banner timer $04A0 == 0")
        self.assertEqual(h.get(0x012F), 0x00, "Room $0096 pit recovery must suppress floor-change SFX3.24 blip")
        self.assertEqual(h.get(0x037B), 0x00, "Room $0096 pit recovery must still clear $037B")
        self.assertEqual(h.get(QUAD_CALL_CTR), 1, "Room $0096 pit recovery must still call SetAndSaveVisitedQuadrantFlags ($02:B8CB)")

        # 2. Other dungeon rooms ($0091, $00A6) and Overworld ($1B=0) keep exact vanilla $04A0=1 & $012F=$24!
        for indoors, room_id in ((1, 0x0091), (1, 0x00A6), (1, 0x0196), (0, 0x0096)):
            h.put(INDOORS, indoors)
            self._put16(h, ROOM_LO, room_id)
            h.put(0x04A0, 0x00)
            h.put(0x012F, 0x00)
            h.put(0x037B, 0x01)
            prev_q = h.get(QUAD_CALL_CTR)
            call_jsl(banner_fn, db=0x02)
            self.assertEqual(h.get(0x04A0), 0x01, f"Non-$0096 indoors={indoors} room=${room_id:04X} must keep vanilla $04A0=1")
            self.assertEqual(h.get(0x012F), 0x24, f"Non-$0096 indoors={indoors} room=${room_id:04X} must keep vanilla SFX3.24")
            self.assertEqual(h.get(0x037B), 0x00)
            self.assertEqual(h.get(QUAD_CALL_CTR), prev_q + 1)

        # 3. Manta_RespawnOnCarrier defense-in-depth clears stale $7E04A0 == 0
        self._put16(h, ROOM_LO, 0x0096)
        h.put(INDOORS, 1)
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x00)
        h.put(SPR_STATE + 0, 0x09)
        h.put(SPR_TYPE + 0, 0xC3)
        h.put(SPR_XH + 0, 0x0C)
        h.put(SPR_YH + 0, 0x12)
        h.call_jsl("Sprite_D8Boss_Prep", x=0)
        h.put(0x04A0, 0x01)
        call_jsl(self.labels["Manta_RespawnOnCarrier"], db=0x2E)
        self.assertEqual(h.get(0x04A0), 0x00, "Manta_RespawnOnCarrier must clear $7E04A0")

        # 4. D8Boss_LoadGfx skips mid-frame forced blank ($2100=$80) / DMA during sub=2 while $13 != 0,
        #    and executes cleanly once $13 == 0 (or on hole drop sub=7).
        load_gfx = self.labels["D8Boss_LoadGfx"]
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x02)
        h.put(0x0013, 0x0F)
        self._put16(h, ROOM_LO, 0x0096)
        h.put(0x7F5F25, 0x77)  # D8Boss_NmiState sentinel (cleared to 0 iff LoadGfx actually runs)
        call_jsl(load_gfx, db=0x2E)
        self.assertEqual(h.get(0x7F5F25), 0x77, "D8Boss_LoadGfx must skip while sub=2 has $13 != 0 ($A6 still visible)")

        h.put(0x0013, 0x00)
        call_jsl(load_gfx, db=0x2E)
        self.assertEqual(h.get(0x7F5F25), 0x00, "D8Boss_LoadGfx must run once $13 == 0")

        h.put(SUBMODULE, 0x07)
        h.put(0x0013, 0x0F)
        h.put(0x7F5F25, 0x77)
        call_jsl(load_gfx, db=0x2E)
        self.assertEqual(h.get(0x7F5F25), 0x00, "D8Boss_LoadGfx must run normally on hole-drop sub=7")

        # 5. Manta_FinishNmiScroll does NOT hijack $011E/$0122/$0120/$0124 during sub=2 door fade,
        #    and DOES lock scroll during sub=0 / sub=7.
        finish_scroll = self.labels["Manta_FinishNmiScroll"]
        h.put(self.labels["Manta_Bg2ScrollActive"], 1)
        h.put(INDOORS, 1)
        self._put16(h, ROOM_LO, 0x0096)
        self._put16(h, self.labels["Manta_Bg2Hofs"], 0x0088)
        self._put16(h, self.labels["Manta_Bg2Vofs"], 0x0180)
        self._put16(h, self.labels["Manta_SkyScrollX"], 0x0012)
        self._put16(h, self.labels["Manta_SkyScrollY"], 0x0034)
        self._put16(h, 0x011A, 0x0000)
        self._put16(h, 0x011C, 0x0000)
        self._put16(h, 0x011E, 0x0C00)
        self._put16(h, 0x0122, 0x1500)
        self._put16(h, 0x0120, 0x0C00)
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x02)
        call_jsl(finish_scroll, db=0x00, mf=False, xf=True, a=0x1500)
        self.assertEqual(self._get16(h, 0x011E), 0x0C00, "Manta_FinishNmiScroll must not hijack $011E during sub=2")
        self.assertEqual(self._get16(h, 0x0122), 0x1500, "Manta_FinishNmiScroll must not hijack $0122 during sub=2")
        self.assertEqual(self._get16(h, 0x0124), 0x1500, "Manta_FinishNmiScroll must store caller A to $0124 during sub=2")

        h.put(SUBMODULE, 0x00)
        call_jsl(finish_scroll, db=0x00, mf=False, xf=True, a=0x1500)
        self.assertEqual(self._get16(h, 0x011E), 0x0088, "Manta_FinishNmiScroll must lock $011E during sub=0")
        self.assertEqual(self._get16(h, 0x0122), 0x0180, "Manta_FinishNmiScroll must lock $0122 during sub=0")
        self.assertEqual(self._get16(h, 0x0124), 0x0034, "Manta_FinishNmiScroll must lock $0124 during sub=0")

        # 6. Manta_IntroCine_Long .wait fades $13 from $0F -> $00 in 8 frames (2/f) during sub=2
        #    and leaves $011E/$0122 untouched during sub=2 door fade.
        h.put(MANTA_INTRO_STEP, 1)
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x02)
        h.put(0x0013, 0x0F)
        self._put16(h, 0x011E, 0x0C00)
        self._put16(h, 0x0122, 0x1500)
        for _ in range(8):
            call_jsl(self.labels["Manta_IntroCine_Long"], db=0x2E, x=0)
        self.assertEqual(h.get(0x0013), 0x00, "Door fade-out must reach $13==0 within 8 frames (before $B0=$08 scroll)")
        self.assertEqual(self._get16(h, 0x011E), 0x0C00, "Manta_IntroPark must not touch $011E during sub=2")
        self.assertEqual(self._get16(h, 0x0122), 0x1500, "Manta_IntroPark must not touch $0122 during sub=2")

        # 7. Manta_IntroCine_Long .wait during Module07_07 holewarp ($10=$07, $11=$07, $B0 < $10)
        #    commits $7E011E=$0000 / $7E0122=$0180 AND clears $1C bit 1 (BG2 off) so Palette_FadeIn
        #    lag frames cannot expose Mother's BG2 curl; .start_fly ($B0=$10) re-enables $1C bit 1.
        h.put(MANTA_INTRO_STEP, 1)
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x07)
        h.put(0x00B0, 0x04)
        h.put(0x001C, 0x16)
        self._put16(h, 0x011E, 0x0000)
        self._put16(h, 0x0122, 0x0000)
        call_jsl(self.labels["Manta_IntroCine_Long"], db=0x2E, x=0)
        self.assertEqual(self._get16(h, 0x011E), 0x0000, "Manta_IntroPark must commit $7E011E=$0000 on sub=7 holewarp")
        self.assertEqual(self._get16(h, 0x0122), 0x0180, "Manta_IntroPark must commit $7E0122=$0180 on sub=7 holewarp")
        self.assertEqual(h.get(0x001C), 0x14, "Holewarp fade-in ($B0 < $10) must mask BG2 bit 1 in $1C")

        h.put(0x00B0, 0x10)
        call_jsl(self.labels["Manta_IntroCine_Long"], db=0x2E, x=0)
        self.assertEqual(h.get(0x001C), 0x16, ".start_fly ($B0=$10) must re-enable BG2 bit 1 in $1C")
        self.assertEqual(h.get(MANTA_INTRO_STEP), 3, ".start_fly must advance Manta_IntroStep to !Intro_Fly (3)")

        # 8. D8Boss_GuardIntroPalettes_Long during Module07_07 fade-in ($B0 < $10) writes ONLY
        #    target rows ($7EC3A0/$7EC4xx) and returns C=0 without blasting live $7EC5A0/$7EC6xx;
        #    once $B0 == $10 (fade-in complete), returns C=1 when live rows lag target.
        guard_pal = self.labels["D8Boss_GuardIntroPalettes_Long"]
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x07)
        h.put(0x00B0, 0x04)
        self._put16(h, 0x7EC3A4, 0x0000)  # stale target BG2 row 5
        self._put16(h, 0x7EC5A4, 0x0123)  # mid-fade live BG2 row 5 (nonzero!)
        self._put16(h, 0x7EC6C4, 0x0123)
        call_jsl(guard_pal, db=0x2E, x=0)
        self.assertFalse(h.cpu.c, "GuardIntroPalettes must return C=0 during sub=7 fade-in ($B0 < $10)")
        self.assertNotEqual(self._get16(h, 0x7EC3A4), 0x0000, "GuardIntroPalettes must populate target BG2 row 5")
        self.assertEqual(self._get16(h, 0x7EC5A4), 0x0123, "GuardIntroPalettes must not overwrite live $7EC5A4 during sub=7 fade-in")

        # Target rows now match, live still mid-fade at $B0=$08 -> still C=0!
        h.put(0x00B0, 0x08)
        call_jsl(guard_pal, db=0x2E, x=0)
        self.assertFalse(h.cpu.c, "GuardIntroPalettes must skip live compare while sub=7 $B0 < $10")

        # Once $B0 == $10 (fade-in complete, .start_fly), mismatched live row triggers C=1 reload!
        h.put(0x00B0, 0x10)
        call_jsl(guard_pal, db=0x2E, x=0)
        self.assertTrue(h.cpu.c, "GuardIntroPalettes must return C=1 once sub=7 reaches $B0=$10")

    def test_armored_vs_bare_core_tink_and_open_signifiers(self) -> None:
        h = self.make()
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x00)
        h.put(ROOM_LO, 0x96)
        h.put(ROOM_HI, 0x00)
        h.put(SPR_STATE + 0, 0x09)
        h.put(SPR_XL + 0, 0x00)
        h.put(SPR_XH + 0, 0x0D)
        h.put(SPR_YL + 0, 0x00)
        h.put(SPR_YH + 0, 0x13)
        h.put(CURRENT_HP, 0x20)
        h.call_jsl("Sprite_D8Boss_Prep", x=0)
        h.put(MANTA_INTRO_STEP, 5)
        h.put(SPR_ACTION + 0, 2)
        self._tick_boss(h, 1)

        # Armored Mother (PuffMask+0 == $07) deflects sword with cloud-bounce TinkKind == 1 & Flash == 0
        h.put(MANTA_PUFF_MASK + 0, 0x07)
        h.put(0x7ED41A, 0)  # Manta_Flash+0
        h.put(0x7ED4DF, 0)  # Manta_TinkTmr
        mx0, my0 = self._get16(h, MANTA_X + 0), self._get16(h, MANTA_Y + 0)
        self._put16(h, LINK_X, mx0 - 8)
        self._put16(h, LINK_Y, my0 + 8)
        h.put(LINK_FACING, 0)
        h.put(LINK_SWORD_TMR, 2)
        self._tick_boss(h, 1)
        h.put(LINK_SWORD_TMR, 0)
        self.assertEqual(h.get(0x7FA1C0), 1, "Sword vs armored Manta must set D8Fx_TinkKind = 1")
        self.assertEqual(h.get(0x7ED41A), 0, "Armored bounce must keep Manta_Flash+0 == 0")

        # Stripping armor bare (PuffMask == 0) in Orbit shows bare-core diagonal glints ($9F) & Gale core ($A8)
        h.put(0x7ED4DF, 0)
        h.put(MANTA_PUFF_MASK + 0, 0x00)
        h.put(MANTA_PUFF_MASK + 1, 0x00)
        h.put(MANTA_STATE + 0, 0)
        h.put(MANTA_STATE + 1, 0)
        self._put16(h, LINK_X, 0x0C20)
        self._put16(h, LINK_Y, 0x1220)
        h.put(FRAME_CTR, 0x07)
        self._tick_boss(h, 1)
        tiles = [h.get(0x0800 + s * 4 + 2) for s in range(32) if h.get(0x0800 + s * 4 + 1) != 0xF0]
        self.assertIn(0xA8, tiles, "Bare orbiting Gale must emit $A8 core cue")
        self.assertGreaterEqual(tiles.count(0x9F), 4, "Both bare orbiting Mantas must emit 2+2 $9F glints")

        # Bare non-staggered Manta ward clink (Mirror-stagger-only sword rule): Manta_Tink_Long sets TinkKind=0 + SFX2.$05
        h.put(0x7ED4DF, 0)  # Manta_TinkTmr
        h.put(0x7E012E, 0)
        h.call_jsl("Manta_Tink_Long", x=0)
        self.assertEqual(h.get(0x7FA1C0), 0, "Bare/ward Manta_Tink_Long must record metal ward TinkKind = 0")
        self.assertEqual(h.get(0x7E012E), 0x05, "Bare/ward Manta_Tink_Long must play metal clink SFX2.$05")

        # Bank $79 Manta_InitArenaAndTwins_Long cold init contract (preserves X, sets HP/Puffs/Origin/Pad/Cache)
        h.put(self.labels["D8Fx_BehindCache"], 0x02)
        h.put(SPR_XH + 1, 0x0D)
        h.put(SPR_YH + 1, 0x13)
        h.call_jsl("Manta_InitArenaAndTwins_Long", x=1, db=0x2E)
        self.assertEqual(h.cpu.x & 0xFF, 1, "Manta_InitArenaAndTwins_Long must preserve boss slot X")
        self.assertEqual((h.get(MANTA_HP + 0), h.get(MANTA_HP + 1)), (5, 5))
        self.assertEqual((h.get(MANTA_PUFF_MASK + 0), h.get(MANTA_PUFF_MASK + 1)), (7, 7))
        self.assertEqual(h.get(MANTA_INTRO_STEP), 1)
        self.assertEqual(h.get(self.labels["D8Fx_BehindCache"]), 0)
        self.assertEqual(self._get16(h, MANTA_CLOUD_PAD_X), 0x0C40)
        self.assertEqual(self._get16(h, MANTA_CLOUD_PAD_Y), 0x12A4)

    def test_sky_beam_tap_a_release_overhead_and_ray_fade(self) -> None:
        h = self.make()
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x00)
        h.put(ROOM_LO, 0x96)
        h.put(ROOM_HI, 0x00)
        h.put(SPR_STATE + 0, 0x09)
        h.put(SPR_XL + 0, 0x00)
        h.put(SPR_XH + 0, 0x0D)
        h.put(SPR_YL + 0, 0x00)
        h.put(SPR_YH + 0, 0x13)
        h.put(CURRENT_HP, 0x20)
        h.put(MIRROR_SHIELD, 0x03)
        h.call_jsl("Sprite_D8Boss_Prep", x=0)
        h.put(MANTA_INTRO_STEP, 5)
        h.put(SPR_ACTION + 0, 2)
        self._tick_boss(h, 1)

        # Position HIGH Mother directly above Link on Cloud Pad (Y=$5F), shield held charged
        h.put(MANTA_PHASE2, 1)
        h.put(MANTA_HP + 1, 0)
        h.put(MANTA_STATE + 1, 5)
        h.put(MANTA_HP + 0, 4)
        h.put(MANTA_STATE + 0, 0)
        h.put(MANTA_WITHDRAW, 3)
        h.put(MANTA_STANCE, 1)
        h.put(MANTA_RIDE_STATE, 3)
        self._put16(h, MANTA_X + 0, 0x0C88)
        self._put16(h, MANTA_Y + 0, 0x125F)
        self._put16(h, LINK_X, 0x0C80)       # center 0x0C88 directly below Mother
        self._put16(h, LINK_Y, 0x1298)
        for s in range(3):
            h.put(MANTA_ORB_STATE + s, 0)
        h.put(MANTA_ECL_TMR, 60)
        h.put(MANTA_ECL_MODE, 0)
        h.put(MANTA_LIGHT_CASTER, 0)
        h.put(0x7ED4ED, 0)                   # Manta_ShieldDir = Up
        h.put(0x7ED4EE, 0)                   # Manta_ShieldTgt = Mother
        h.put(MANTA_SHIELD_CHG, 120)

        # 1. Turning away WITHOUT tapping A must NOT fire the held beam
        h.put(LINK_FACING, 4)  # Left
        h.put(0x00F6, 0x00)    # Joy1New A=0
        h.call_jsl("Manta_EclipseStep_Long", x=0)
        self.assertGreater(h.get(MANTA_SHIELD_CHG), 0, "Turning away without pressing A must hold shield charge")
        self.assertEqual([h.get(MANTA_ORB_STATE + s) for s in range(3)], [0, 0, 0], "Turn without A must not fire orb")

        # 2. Stay facing UP overhead + tap A: fires OrbState==3, clears Boots, quick-fades beam (<=10f)
        h.put(LINK_FACING, 0)  # Up (overhead Mother!)
        h.put(0x0372, 0x01)
        h.put(0x0374, 0x01)
        h.put(LINK_STATE, 0x11)
        h.put(0x00F6, 0x80)    # tap A!
        h.call_jsl("Manta_EclipseStep_Long", x=0)
        h.put(0x00F6, 0x00)

        fired_slot = next((s for s in range(3) if h.get(MANTA_ORB_STATE + s) == 3), None)
        self.assertIsNotNone(fired_slot, "Tapping A while facing overhead UP cone must fire OrbState==3")
        self.assertEqual(h.get(MANTA_ORB_OWNER + fired_slot), 0, "Fired overhead ray must lock onto Mother (owner 0)")
        self.assertEqual(h.get(MANTA_SHIELD_CHG), 0, "Firing ray must consume Manta_ShieldChg")
        self.assertEqual((h.get(0x0372), h.get(0x0374), h.get(LINK_STATE)), (0, 0, 0), "A tap must suppress Boots dash")
        self.assertLessEqual(h.get(MANTA_ECL_TMR), 10, "Firing ray must quickly clamp incoming Sky Beam to <=10f fade")

        # Held A past frame 1 still keeps Boots suppressed while Manta_ShieldImm > 0
        h.put(0x0372, 0x01)
        h.put(0x0374, 0x01)
        h.put(LINK_STATE, 0x11)
        h.call_jsl("Manta_EclipseStep_Long", x=0)
        self.assertEqual((h.get(0x0372), h.get(0x0374), h.get(LINK_STATE)), (0, 0, 0),
                         "Manta_ShieldImm must keep Boots dash suppressed across multi-frame A holds")

        # 3. Light bolt steps upward toward Mother face weakspot (Manta_Y - 22 = $1249)
        h.put(MANTA_TIMER + 0, 200)
        h.put(MANTA_TIMER + 1, 200)
        self._tick_boss(h, 1)
        vy = h.get(MANTA_ORB_VY + fired_slot)
        self.assertGreaterEqual(vy, 0x80, f"Overhead UP+A ray must acquire negative OrbVY toward face, got {vy:#04x}")

        # 4. HIGH solo Mother always picks vertical overhead Sky Beam (Manta_EclMode == 0)
        h.put(MANTA_PHASE2, 1)
        h.put(MANTA_HP + 1, 0)
        h.put(MANTA_STANCE, 1)
        h.put(MANTA_ECL_MODE, 2)
        h.call_jsl("Manta_EclPickMode_Long", x=0)
        self.assertEqual(h.get(MANTA_ECL_MODE), 0, "HIGH solo Mother must select vertical mode 0 overhead Sky Beam")

    def test_r6c_tap_a_restores_sky_palette_and_gates_beam_reach(self) -> None:
        h = self.make()
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x00)
        h.put(ROOM_LO, 0x96)
        h.put(ROOM_HI, 0x00)
        h.put(SPR_STATE + 0, 0x09)
        h.put(SPR_XL + 0, 0x00)
        h.put(SPR_XH + 0, 0x0D)
        h.put(SPR_YL + 0, 0x00)
        h.put(SPR_YH + 0, 0x13)
        h.put(CURRENT_HP, 0x20)
        h.put(MIRROR_SHIELD, 0x03)
        h.call_jsl("Sprite_D8Boss_Prep", x=0)
        h.put(MANTA_INTRO_STEP, 5)
        h.put(SPR_ACTION + 0, 2)
        self._tick_boss(h, 1)

        pal_cnt = self.labels["BossFx_PalCount"]
        pal_tgt = self.labels["BossFx_PalTarget"]
        ecl_sky = self.labels["Manta_EclSky"]
        col_bot = self.labels["BossFx_ColBot"]
        shield_abs = self.labels["Manta_ShieldAbs"]
        shield_cue = self.labels["Manta_ShieldCue"]
        shield_dir = self.labels["Manta_ShieldDir"]
        shield_tgt = self.labels["Manta_ShieldTgt"]
        ecl_flags = self.labels["Manta_EclFlags"]
        shield_imm = self.labels["Manta_ShieldImm"]
        ecl_x = self.labels["Manta_EclX"]
        ecl_start = self.labels["Manta_EclStart"]

        self.assertEqual(ecl_flags, 0x7ED4BC)
        self.assertEqual(shield_imm, 0x7ED4EF)
        self.assertEqual(shield_abs, 0x7ED4EB)
        self.assertEqual(ecl_start, 0x7ED4E8)

        # A. Tap-A release before fade boundary (EclTmr >= !Ecl_Fade+1) must queue saved sky palette restore
        saved_sky = [0x14, 0x7A, 0x10, 0x6F, 0x0B, 0x5E]
        for i, b in enumerate(saved_sky):
            h.put(ecl_sky + i, b)
            h.put(pal_tgt + i, 0x00)
        h.put(pal_cnt, 0)
        h.put(MANTA_HP + 1, 3)
        h.put(MANTA_STATE + 1, 0)
        h.put(MANTA_ECL_MODE, 0)
        h.put(MANTA_LIGHT_CASTER, 1)
        h.put(MANTA_ECL_TMR, 60)
        h.put(MANTA_SHIELD_CHG, 120)
        h.put(shield_dir, 0)  # Up
        h.put(shield_tgt, 1)  # Gale
        h.put(LINK_FACING, 0)
        h.put(0x00F6, 0x80)
        h.call_jsl("Manta_EclipseStep_Long", x=0)
        h.put(0x00F6, 0x00)
        self.assertLessEqual(h.get(MANTA_ECL_TMR), 10, "Tap-A release must enter shortened fade (<= 10f)")
        self.assertEqual(h.get(pal_cnt), 3, "Shortened fade from active beam must queue 3-color sky restore")
        self.assertEqual([h.get(pal_tgt + i) for i in range(6)], saved_sky,
                         "BossFx_PalTarget must load all 6 saved Manta_EclSky bytes on Tap-A release")

        # Already inside normal fade (EclTmr < !Ecl_Fade+1) does not re-queue palette seek
        for i in range(6):
            h.put(pal_tgt + i, 0x00)
        h.put(pal_cnt, 0)
        h.put(MANTA_ECL_TMR, 20)
        h.put(MANTA_SHIELD_CHG, 120)
        h.put(0x00F6, 0x80)
        h.call_jsl("Manta_EclipseStep_Long", x=0)
        h.put(0x00F6, 0x00)
        self.assertEqual(h.get(pal_cnt), 0, "Firing during existing fade must not restart palette seek")

        # B. Vertical descending beam must NOT arm/absorb until BossFx_ColBot reaches shield screen Y (168)
        h.put(0x0024, 0x00)  # grounded
        h.put(0x005B, 0x00)
        h.put(LINK_SWORD_TMR, 0)
        h.put(0x004B, 0)
        h.put(0x004D, 0)
        h.put(GUST_JAR_STATE, 0)
        h.put(LINK_FACING, 0)  # Up
        cam_y = self._get16(h, 0x00E8)
        self._put16(h, LINK_Y, cam_y + 164)  # shield_y = 164 + 4 = 168
        self._put16(h, LINK_X, self._get16(h, 0x00E2) + 120)
        self._put16(h, ecl_x, self._get16(h, LINK_X) + 8)
        h.put(MANTA_ECL_MODE, 0)
        h.put(MANTA_SHIELD_CHG, 0)
        h.put(shield_abs, 0)
        h.put(shield_cue, 0)
        h.put(ecl_flags, 0)
        h.put(shield_imm, 0)
        h.put(MANTA_ECL_TMR, 81)  # ticks 80..76 -> ColBot = 32, 64, 96, 128, 160 (< 168)
        for step in range(5):
            h.call_jsl("Manta_EclipseStep_Long", x=0)
            self.assertEqual(h.get(col_bot), (step + 1) * 32)
            self.assertEqual(h.get(shield_abs), 0,
                             f"Descending beam at ColBot={h.get(col_bot)} (<168) must not absorb early")
            self.assertEqual(h.get(shield_cue) & 0x06, 0,
                             f"Descending beam at ColBot={h.get(col_bot)} (<168) must not arm/absorb cue early")
        # Tick 6: sweep reaches 192 (>= 168) -> absorbs 1st frame and cuts ColBot cleanly to shield Y 168
        h.call_jsl("Manta_EclipseStep_Long", x=0)
        self.assertEqual(h.get(shield_abs), 1, "Beam reaching shield Y 168 must begin absorption")
        self.assertNotEqual(h.get(shield_cue) & 0x02, 0, "Beam contact must set !Cue_Absorb")
        self.assertEqual(h.get(col_bot), 168, "Beam bottom must clamp to shield Y 168 upon contact")

    def test_r6d_sideways_sky_beam_gates_horizontal_reach_both_directions(self) -> None:
        h = self.make()
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x00)
        h.put(ROOM_LO, 0x96)
        h.put(ROOM_HI, 0x00)
        h.put(SPR_STATE + 0, 0x09)
        h.put(SPR_XL + 0, 0x00)
        h.put(SPR_XH + 0, 0x0D)
        h.put(SPR_YL + 0, 0x00)
        h.put(SPR_YH + 0, 0x13)
        h.put(CURRENT_HP, 0x20)
        h.put(MIRROR_SHIELD, 0x03)
        h.call_jsl("Sprite_D8Boss_Prep", x=0)
        h.put(MANTA_INTRO_STEP, 5)
        h.put(SPR_ACTION + 0, 2)
        self._tick_boss(h, 1)

        pal_cnt = self.labels["BossFx_PalCount"]
        shield_abs = self.labels["Manta_ShieldAbs"]
        shield_cue = self.labels["Manta_ShieldCue"]
        ecl_flags = self.labels["Manta_EclFlags"]
        shield_imm = self.labels["Manta_ShieldImm"]
        ecl_x = self.labels["Manta_EclX"]
        ecl_start = self.labels["Manta_EclStart"]

        cam_x = self._get16(h, 0x00E2)
        cam_y = self._get16(h, 0x00E8)
        h.put(0x0024, 0x00)  # grounded
        h.put(0x005B, 0x00)
        h.put(LINK_SWORD_TMR, 0)
        h.put(0x004B, 0)
        h.put(0x004D, 0)
        h.put(GUST_JAR_STATE, 0)
        h.put(MANTA_PHASE2, 1)
        h.put(MANTA_HP + 1, 3)
        h.put(MANTA_STATE + 1, 0)
        h.put(MANTA_LIGHT_CASTER, 1)
        self._put16(h, LINK_Y, cam_y + 120)

        # A. Left band (mode 2): Link screen X=180 -> shield_x=183; beam enters from X=0 at 40 px/f
        self._put16(h, LINK_X, cam_x + 180)
        self._put16(h, ecl_x, self._get16(h, LINK_Y) + 12)
        h.put(LINK_FACING, 4)  # Left
        h.put(MANTA_ECL_MODE, 2)
        h.put(pal_cnt, 0)
        h.put(MANTA_SHIELD_CHG, 0)
        h.put(shield_abs, 0)
        h.put(shield_cue, 0)
        h.put(ecl_flags, 0)
        h.put(shield_imm, 0)
        # Tell tick still sets !Cue_Armed (warning glint along full-screen tell line)
        h.put(MANTA_ECL_TMR, 90)
        h.call_jsl("Manta_EclipseStep_Long", x=0)
        self.assertNotEqual(h.get(shield_cue) & 0x04, 0, "Left-band tell tick must arm warning glint")

        # Beam phase: ticks 1..4 reach 40, 80, 120, 160 (< 183) -> zero absorption/armed cue
        h.put(shield_cue, 0)
        h.put(shield_abs, 0)
        h.put(MANTA_ECL_TMR, 81)
        for step in range(4):
            h.call_jsl("Manta_EclipseStep_Long", x=0)
            self.assertEqual(h.get(ecl_start + 0), 0)
            self.assertEqual(h.get(ecl_start + 1), (step + 1) * 40)
            self.assertEqual(h.get(shield_abs), 0,
                             f"Left band at X=0..{h.get(ecl_start + 1)} (< shield 183) must not absorb early")
            self.assertEqual(h.get(shield_cue) & 0x06, 0,
                             f"Left band at X=0..{h.get(ecl_start + 1)} (< shield 183) must not arm/absorb cue early")
        # Tick 5: incoming reach 200 >= 183 -> absorbs frame 1 and clamps right edge to shield_x=183
        h.call_jsl("Manta_EclipseStep_Long", x=0)
        self.assertEqual(h.get(shield_abs), 1, "Left band reaching shield_x=183 must begin absorption")
        self.assertNotEqual(h.get(shield_cue) & 0x02, 0, "Left band contact must set !Cue_Absorb")
        self.assertEqual(h.get(ecl_start + 1), 183, "Left band right edge must clamp to shield_x=183 on contact")

        # B. Right band (mode 3): Link screen X=52 -> shield_x=64; beam enters from X=255 at 40 px/f
        self._put16(h, LINK_X, cam_x + 52)
        self._put16(h, ecl_x, self._get16(h, LINK_Y) + 12)
        h.put(LINK_FACING, 6)  # Right
        h.put(MANTA_ECL_MODE, 3)
        h.put(pal_cnt, 0)
        h.put(MANTA_SHIELD_CHG, 0)
        h.put(shield_abs, 0)
        h.put(shield_cue, 0)
        h.put(ecl_flags, 0)
        h.put(shield_imm, 0)
        # Tell tick still sets !Cue_Armed
        h.put(MANTA_ECL_TMR, 90)
        h.call_jsl("Manta_EclipseStep_Long", x=0)
        self.assertNotEqual(h.get(shield_cue) & 0x04, 0, "Right-band tell tick must arm warning glint")

        # Beam phase: ticks 1..4 reach 215, 175, 135, 95 (> 64) -> zero absorption/armed cue
        h.put(shield_cue, 0)
        h.put(shield_abs, 0)
        h.put(MANTA_ECL_TMR, 81)
        for step in range(4):
            h.call_jsl("Manta_EclipseStep_Long", x=0)
            self.assertEqual(h.get(ecl_start + 1), 0xFF)
            self.assertEqual(h.get(ecl_start + 0), 255 - (step + 1) * 40)
            self.assertEqual(h.get(shield_abs), 0,
                             f"Right band at X={h.get(ecl_start + 0)}..255 (> shield 64) must not absorb early")
            self.assertEqual(h.get(shield_cue) & 0x06, 0,
                             f"Right band at X={h.get(ecl_start + 0)}..255 (> shield 64) must not arm/absorb cue early")
        # Tick 5: incoming reach 55 <= 64 -> absorbs frame 1 and clamps left edge to shield_x=64
        h.call_jsl("Manta_EclipseStep_Long", x=0)
        self.assertEqual(h.get(shield_abs), 1, "Right band reaching shield_x=64 must begin absorption")
        self.assertNotEqual(h.get(shield_cue) & 0x02, 0, "Right band contact must set !Cue_Absorb")
        self.assertEqual(h.get(ecl_start + 0), 64, "Right band left edge must clamp to shield_x=64 on contact")

    def test_gale_dive_full_armor_scanline_slivers_within_snes_limit(self) -> None:
        """Reproduce the 9-frame Storm Gale Dive overflow pose (vf=4678: gale_state=6,
        armor=7, dive_tmr=12, belly-up flip=$80, Link on Cloud Pad ride=3) and prove
        every scanline stays well below the 34-sliver SNES OAM limit while keeping all
        3 wing-draft dive cues and 5-puff Orbit dome intact."""
        h = self.make()
        for sym in ("Sprite_PrepOamCoord", "Sprite_CheckActive", "Sprite_SetSpawnedCoordinates"):
            if sym in self.labels:
                h.stubs.pop(self.labels[sym], None)
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x00)
        h.put(INDOORS, 0x01)
        h.put(ROOM_LO, 0x96)
        h.put(ROOM_HI, 0x00)
        h.put(SPR_STATE + 0, 0x09)
        h.put(SPR_XL + 0, 0x00)
        h.put(SPR_XH + 0, 0x0D)  # Origin X = $0C00
        h.put(SPR_YL + 0, 0x00)
        h.put(SPR_YH + 0, 0x13)  # Origin Y = $1200
        h.put(CURRENT_HP, 0x20)
        h.put(MIRROR_SHIELD, 0x03)
        h.call_jsl("Sprite_D8Boss_Prep", x=0)
        h.put(MANTA_INTRO_STEP, 5)
        h.put(SPR_ACTION + 0, 2)  # !MACT_Combat
        self._tick_boss(h, 1)     # complete first-combat-frame pattern init
        cam_x = 0x0C00
        cam_y = 0x1200
        self._put16(h, 0x00E2, cam_x)
        self._put16(h, 0x00E8, cam_y)
        self._put16(h, MANTA_ORIGIN_X, cam_x)
        self._put16(h, MANTA_ORIGIN_Y, cam_y)

        dive_t = self.labels["Manta_DiveT"]
        dive_dir = self.labels["Manta_DiveDir"]
        dive_y = self.labels["Manta_DiveY"]
        gpos_x = self.labels["Manta_GPosX"]
        gpos_y = self.labels["Manta_GPosY"]

        # Storm phase: Mother dead/out of row, Gale full armor (7) belly-up in Dive tell
        h.put(MANTA_PHASE2, 1)
        h.put(MANTA_HP + 0, 0)
        h.put(MANTA_STATE + 0, 4)   # !MState_Dead
        h.put(MANTA_PUFF_MASK + 0, 0)
        h.put(MANTA_HP + 1, 6)
        h.put(MANTA_STATE + 1, 6)   # !MState_Dive
        h.put(MANTA_PUFF_MASK + 1, 0x07)
        for p in range(6):
            h.put(MANTA_PUFF_MODE + p, 0)
        h.put(dive_t, 12)           # coiled solid anticipation (< 18 -> 3 wing-draft cues drawn)
        h.put(dive_dir, 1)          # diving right from left edge X=$24
        self._put16(h, dive_y, cam_y + 158)
        self._put16(h, MANTA_X + 2, cam_x + 0x24)
        self._put16(h, MANTA_Y + 2, cam_y + 158)
        h.put(MANTA_GALE_FLIP, 0x80)  # belly-up !MPose_Under V-flipped

        # Link standing on Cloud Pad (ride=3) at the exact vf=4678 row (y=149..153)
        h.put(MANTA_RIDE_STATE, 3)
        h.put(MANTA_PAD_STATE, 0)
        self._put16(h, MANTA_CLOUD_PAD_X, cam_x + 185)
        self._put16(h, MANTA_CLOUD_PAD_Y, cam_y + 165)
        self._put16(h, LINK_X, cam_x + 186)
        self._put16(h, LINK_Y, cam_y + 144)
        h.put(0x0024, 0)            # Link Z = 0
        h.put(MANTA_ECL_TMR, 0)
        h.put(MANTA_BOLT_TMR, 0)
        h.put(MANTA_VORTEX_TMR, 0)

        def collect_oam_and_peak_slivers(frame_ctr: int) -> tuple[list[tuple[int, int, int, int, int]], int, int]:
            h.put(FRAME_CTR, frame_ctr)
            h.put(0x0FE2, 0xD0)
            h.put(0x0FE3, 0x01)
            # Clear Region A ($0800..$087F) and Region B ($09D0..$09FF)
            for off in range(0x0800, 0x0880, 4):
                h.put(off + 1, 0xF0)
            for off in range(0x09D0, 0x0A00, 4):
                h.put(off + 1, 0xF0)
            # Sprite_D8Boss_Long draws first then updates puffs; tick once to enter steady-state
            # Dive puff positions before sampling OAM (matching multi-frame Dive tells vf=4674..4761).
            h.call_jsl("Manta_PreLinkOam_Long", x=0)
            h.call_jsl("Sprite_D8Boss_Long", x=0)
            h.put(FRAME_CTR, frame_ctr)
            h.put(0x0FE2, 0xD0)
            h.put(0x0FE3, 0x01)
            for off in range(0x0800, 0x0880, 4):
                h.put(off + 1, 0xF0)
            for off in range(0x09D0, 0x0A00, 4):
                h.put(off + 1, 0xF0)
            h.call_jsl("Manta_PreLinkOam_Long", x=0)
            h.call_jsl("Sprite_D8Boss_Long", x=0)

            sprites: list[tuple[int, int, int, int, int]] = []
            for base, ext_base, count in ((0x0800, 0x0A00, 32), (0x09D0, 0x0A74, 12)):
                for slot in range(count):
                    y = h.get(base + slot * 4 + 1)
                    if y == 0xF0:
                        continue
                    x = h.get(base + slot * 4 + 0)
                    tile = h.get(base + slot * 4 + 2)
                    attr = h.get(base + slot * 4 + 3)
                    ext = h.get(ext_base + slot)
                    size = 16 if (ext & 0x02) else 8
                    sprites.append((x, y, tile, attr, size))

            # Include Link's 3 worst-case 16x16 OAM pieces from vf=4678 (head y=144, body y=153, shield y=147)
            link_oams = [(186, 144, 0x00, 0x2E, 16), (186, 153, 0x02, 0x2E, 16), (194, 147, 0x07, 0x2A, 16)]
            all_spr = sprites + link_oams
            peak_slivers = 0
            peak_line = 0
            for line in range(224):
                sl = 0
                for _x, y, _t, _a, sz in all_spr:
                    if y <= line < y + sz:
                        sl += sz // 8
                if sl > peak_slivers:
                    peak_slivers = sl
                    peak_line = line
            return sprites, peak_slivers, peak_line

        # Test across all 4 puff bob phases ($1A = 0, 8, 16, 24) while Gale is in Dive tell
        for f in (0x00, 0x08, 0x10, 0x18):
            h.put(MANTA_STATE + 1, 6)
            h.put(dive_t, 12)
            h.put(MANTA_PUFF_MASK + 1, 0x07)
            h.put(MANTA_GALE_FLIP, 0x80)
            self._put16(h, dive_y, cam_y + 158)
            self._put16(h, MANTA_X + 2, cam_x + 0x24)
            self._put16(h, MANTA_Y + 2, cam_y + 158)
            self._put16(h, gpos_x, cam_x + 0x24)
            self._put16(h, gpos_y, cam_y + 158)
            self._put16(h, MANTA_CLOUD_PAD_X, cam_x + 185)
            self._put16(h, MANTA_CLOUD_PAD_Y, cam_y + 165)
            self._put16(h, LINK_X, cam_x + 186)
            self._put16(h, LINK_Y, cam_y + 144)
            sprites, peak_slivers, peak_line = collect_oam_and_peak_slivers(f)
            drafts = [s for s in sprites if s[2] == 0xAA]
            puffs = [s for s in sprites if s[2] in (0xA0, 0xA2)]
            self.assertEqual(len(drafts), 3, f"frame {f}: all 3 dive-row wing-draft cues must remain visible")
            self.assertEqual(len(puffs), 3, f"frame {f}: dive skips 2 extra dome puffs, keeping 3 tracked puffs")
            self.assertLessEqual(
                peak_slivers, 32,
                f"frame {f}: line {peak_line} reached {peak_slivers} slivers (must stay <= 32, SNES cap 34)",
            )

        # Verify Orbit with full armor still draws all 5 Gale canopy puffs (3 tracked + 2 heavy dome)
        h.put(MANTA_STATE + 1, 0)  # !MState_Orbit
        h.put(dive_t, 0)
        h.put(MANTA_PUFF_MASK + 1, 0x07)
        h.put(MANTA_GALE_FLIP, 0x00)
        self._put16(h, MANTA_X + 2, cam_x + 0x80)
        self._put16(h, MANTA_Y + 2, cam_y + 0x60)
        self._put16(h, gpos_x, cam_x + 0x80)
        self._put16(h, gpos_y, cam_y + 0x60)
        sprites_orbit, _peak, _line = collect_oam_and_peak_slivers(0x04)
        puffs_orbit = [s for s in sprites_orbit if s[2] in (0xA0, 0xA2)]
        self.assertEqual(len(puffs_orbit), 5, "Orbit full-armor Gale must still emit all 5 canopy puffs")

if __name__ == "__main__":
    unittest.main()
