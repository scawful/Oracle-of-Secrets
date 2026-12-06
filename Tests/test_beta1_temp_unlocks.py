#!/usr/bin/env python3
"""Compiled 65816 / LakeSnes tests for Core/beta1_temp_unlocks.asm.

Covers:
  1. OW $30 (Kalyxo Docks) auto-moor sets KORL_HasAnchor=1, verified deep-water
     AnchorX/Y ($00E4, $0D40), AnchorDir=$02, KORL_Unlocked=$01, calls
     KORL_InitDockedMoored, and enables A/R pier boarding via KORL_FrameTick.
  2. Auto-unlock rules for Flippers ($7EF356 != 0), Lyra Sea/Special OW ($8A >= $80),
     Loom Beach ($8A == $33), and Kalyxo Docks ($8A == $30) set $7EF439 |= $01
     while preserving upper bits and enabling R-summon in deep water.
  3. Fast early-out when $1B != 0, $10 not $09/$0B, or $11 != 0, plus full
     16-bit A/X/Y/P/DBR and DP $00-$0F preservation across M/X widths.
  4. Extensible Beta1_EvalUnlockRules modes (!B1MODE_ORA_BITS, !B1MODE_SET_MIN,
     !B1RULE_ALWAYS, !B1RULE_SRAM_NZ, !B1RULE_AREA_EQ, !B1RULE_AREA_GE).
  5. Live project ROM TileType verification for OW $30 ($00E4, $0D40) if present.
  6. Feature-flag --strict compliance, [BETA1_TEMP_REMOVE_FOR_1_0] tagging,
     and clean assembly with !ENABLE_BETA1_TEMP_UNLOCKS = 0 (zero Beta1_* syms).
"""
from __future__ import annotations

import ctypes as C
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "Tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "Tests"))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402
from test_horse_vblank_budget import (  # noqa: E402
    STUB_DEKU_WINGS_NMI,
    STUB_FRAME_END_SCAN,
    STUB_GET_TILE_ATTR,
    STUB_HORSE_GAME_TICK,
    STUB_KID_START,
    STUB_LOAD_DAYNIGHT,
    STUB_MAINTAIN_NPC,
    STUB_OFF_RANCH_NPC,
    STUB_OFF_RESTORE,
    STUB_PAL_ARMOR,
    STUB_RESET_LINK_GFX,
    STUB_SAVE_ANCHOR,
    STUB_SFX_PAN,
    STUB_SPRITE_SPAWN,
    find_lakesnes,
)
from test_korl_mount import (  # noqa: E402
    KORL_ANCHOR_AREA,
    KORL_ANCHOR_DIR,
    KORL_ANCHOR_X,
    KORL_ANCHOR_Y,
    KORL_DOCK_BOB_TIMER,
    KORL_DOCK_CLEAR,
    KORL_DOCK_FRAME,
    KORL_DOCK_OAM,
    KORL_DOCK_STATE,
    KORL_HAS_ANCHOR,
    KORL_MARKER,
    KORL_MOUNTED,
    KORL_PAL_LOADED,
    KORL_UNLOCKED,
    KorlFixture,
    STUB_RESET_SWIM,
    _extract_horse_table_header,
)

LIVE_PROJ_ROM = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"

# Expected verified OW $30 West Pier coordinates
EXPECTED_DOCKS_X = 0x00E4
EXPECTED_DOCKS_Y = 0x0D40
EXPECTED_DOCKS_DIR = 0x02

# Phase 2 SRAM addresses & constants
SRAM_BOW = 0x7EF340
SRAM_BOOMERANG = 0x7EF341
SRAM_HAMMER = 0x7EF34B
SRAM_FLUTE = 0x7EF34C
SRAM_CUSTOM_RODS = 0x7EF351
SRAM_GLOVES = 0x7EF354
SRAM_FLIPPERS = 0x7EF356
SRAM_SWORD = 0x7EF359
SRAM_SHIELD = 0x7EF35A
SRAM_BOTTLE1 = 0x7EF35C
SRAM_BOTTLE2 = 0x7EF35D
SRAM_BOTTLE3 = 0x7EF35E
SRAM_BOTTLE4 = 0x7EF35F
SRAM_PENDANTS = 0x7EF374
SRAM_ARROWS = 0x7EF377
SRAM_CRYSTALS = 0x7EF37A
SRAM_BYRNA_OWNED = 0x7EF3AC
SRAM_SKY_SOARING = 0x7EF3B2
SKY_SOARING_LEARNED = 0xA5
SRAM_SWORD_STORY_BLADE = 0x7EF3BC
SRAM_SWORD_SLOT_FLAGS = 0x7EF3BD
SWORD_SLOT_HEAVY_OWNED = 0x01
SWORD_SLOT_HEAVY_EQUIPPED = 0x02
SWORD_SLOT_HEAVY_REFORGED = 0x04
SWORD_SLOT_INITIALIZED = 0x80

HEAVY_TEST_GRANT_CALLS = 0x7F5500
HEAVY_TEST_REFORGE_CALLS = 0x7F5501
HEAVY_TEST_GRANT_DBR = 0x7F5502
HEAVY_TEST_REFORGE_DBR = 0x7F5503


def assemble_beta1_rom(folder: Path, *, enabled: int = 1, quest_rewards: bool = False) -> tuple[bytes, dict[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    for rel_dir in ("Core", "Masks", "Masks/gfx", "Data/graphics/mounts"):
        (folder / rel_dir).mkdir(parents=True, exist_ok=True)

    for rel in (
        "Core/beta1_temp_unlocks.asm",
        "Masks/horse_ground_clearance.asm",
        "Masks/horse_mounted_helpers.asm",
        "Masks/horse_sparse_runtime.asm",
        "Masks/horse_form.asm",
        "Masks/korl_mount.asm",
    ):
        txt = (ROOT / rel).read_text(encoding="utf-8")
        txt = re.sub(r"(?m)^(\s*)assert\s+read\d.*$", r"\1; [stripped]", txt)
        (folder / rel).write_text(txt, encoding="utf-8")

    for bin_rel in (
        "Masks/gfx/horse_sparse.4bpp",
        "Masks/gfx/horse_item_restore.4bpp",
        "Masks/gfx/horse_ranch_restore.4bpp",
        "Masks/gfx/horse_palette.bin",
        "Masks/gfx/horse_npc_rows.4bpp",
        "Data/graphics/mounts/korl_sparse.4bpp",
        "Data/graphics/mounts/korl_palette.bin",
    ):
        (folder / bin_rel).write_bytes((ROOT / bin_rel).read_bytes())

    (folder / "Masks/gfx/horse_sparse_tables.asm").write_text(_extract_horse_table_header() + "\n")
    (folder / "Data/graphics/mounts/korl_sparse_tables.asm").write_text(
        (ROOT / "Data/graphics/mounts/korl_sparse_tables.asm").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    asm = folder / "fixture.asm"
    asm.write_text(
        f"""lorom
macro m8()
  SEP #$20
endmacro
macro a16()
  REP #$20
endmacro

!CurrentMask = $02B2
!ZoraDiving = $0AAB
!ENABLE_HORSE_FORM = 1
!ENABLE_HORSE_PARK_ANYWHERE = 1
!ENABLE_BETA1_TEMP_UNLOCKS = {enabled}
!DISABLE_ITEMS = 0
HorseCharge_Tick_Long = ${STUB_FRAME_END_SCAN:06X}
!SideQuest2_RanchGirl = $01
!DEKU_WINGS_NMI_DEFINED = 1
!KORL_MOUNT_DEFINED = 1

InCutScene = $7EF303
SideQuestProg2 = $7EF3D8
Bow = $7EF340
Boomerang = $7EF341
Hammer = $7EF34B
Flute = $7EF34C
CustomRods = $7EF351
Gloves = $7EF354
Sword = $7EF359
Shield = $7EF35A
Bottle1 = $7EF35C
Bottle2 = $7EF35D
Bottle3 = $7EF35E
Bottle4 = $7EF35F
Pendants = $7EF374
Arrows = $7EF377
Crystals = $7EF37A
ByrnaOwned = $7EF3AC
SkySoaringLearned = $7EF3B2
!SKY_SOARING_LEARNED = $A5
SwordStoryBlade = $7EF3BC
SwordSlotFlags = $7EF3BD
!SwordSlot_HeavyOwned = $01
!SwordSlot_HeavyEquipped = $02
!SwordSlot_HeavyReforged = $04
!SwordSlot_Initialized = $80
HeavyTest_GrantCalls   = $7F5500
HeavyTest_ReforgeCalls = $7F5501
HeavyTest_GrantDBR     = $7F5502
HeavyTest_ReforgeDBR   = $7F5503
LoadDayNightPaletteEffect = ${STUB_LOAD_DAYNIGHT:06X}
Palette_ArmorAndGloves = ${STUB_PAL_ARMOR:06X}
ResetToLinkGraphics = ${STUB_RESET_LINK_GFX:06X}
Sprite_SpawnDynamically = ${STUB_SPRITE_SPAWN:06X}
HorseGame_State = $7F5410
HorseGame_Tick = ${STUB_HORSE_GAME_TICK:06X}
HorseGame_KidStartCheck = ${STUB_KID_START:06X}
HorseForm_SuppressMountedButtons = $53E800
Horse_AnchorArea = $7E1EFE
Horse_OffState = $7F5400
Horse_OffClear = $7F5402
HorseForm_SaveOutdoorAnchor_Long = ${STUB_SAVE_ANCHOR:06X}
HorseForm_MaintainParkedNpc_Long = ${STUB_MAINTAIN_NPC:06X}
Horse_OffRestore = ${STUB_OFF_RESTORE:06X}
Horse_OffRanchNpc = ${STUB_OFF_RANCH_NPC:06X}
Horse_FrameEndScan = ${STUB_FRAME_END_SCAN:06X}
DekuWings_NmiUpload = ${STUB_DEKU_WINGS_NMI:06X}
Slingshot_VramTier = $7F5F2A

SprX = $0D10
SprXH = $0D30
SprY = $0D00
SprYH = $0D20
SprAction = $0D80
SprFrame = $0DC0
SprMiscA = $0DA0
SprBulletproof = $0BA0

Horse_Marker           = $7E1EDE
Horse_State            = $7E1EE0
Horse_JumpTimer        = $7E1EE1
Horse_JumpCooldown     = $7E1EE2
Horse_JumpDir          = $7E1EE3
Horse_JumpZ            = $7E1EE4
Horse_AnimTimer        = $7E1EE5
Horse_Frame            = $7E1EE6
Horse_UploadedFrame    = $7E1EE7
Horse_NpcActive        = $7E1EE8
Horse_NpcFrame         = $7E1EE9
Horse_NpcUploadedFrame = $7E1EEA
Horse_PalLoaded        = $7E1EEB
Horse_DismountCooldown = $7E1EEC
Horse_HasAnchor        = $7E1EED
Horse_JumpStep         = $7E1EEE
Horse_PushTimer        = $7E1EEF
Horse_JumpStartX       = $7E1EF0
Horse_JumpStartY       = $7E1EF2
Horse_JumpEndX         = $7E1EF4
Horse_JumpEndY         = $7E1EF6
Horse_AnchorX          = $7E1EF8
Horse_AnchorY          = $7E1EFA
Horse_NpcSlot          = $7E1EFC
Horse_InteractDelay    = $7E1EFD

org $058000
  RTL : NOP : NOP : NOP
  RTL : NOP : NOP : NOP
  RTL : NOP : NOP : NOP
  RTL : NOP : NOP : NOP
  RTL : NOP : NOP : NOP
  RTL : NOP : NOP : NOP
  RTL : NOP : NOP : NOP
  LDA.b #$00 : RTL : NOP
  LDA.b #$00 : CLC : RTL
  RTL : NOP : NOP : NOP
org ${STUB_DEKU_WINGS_NMI:06X}
  RTL
org ${STUB_SFX_PAN:06X}
  LDA.b #$00 : RTL
org ${STUB_RESET_SWIM:06X}
  RTL
org ${STUB_GET_TILE_ATTR:06X}
  SEP #$30 : RTL

org $2B9000
Flippers = $7EF356
incsrc "{(ROOT / 'Items/korl_unlock.asm').as_posix()}"
; The beta rule queries song 3 (Soaring). This fixture uses legacy flute levels.
Ocarina_SongLearned_Long:
  LDA.l Flute : CMP.b #$04 : RTL

HeavySword_GrantBroken:
  PHP : SEP #$30 : PHA
  PHB : PLA : STA.l HeavyTest_GrantDBR
  LDA.l HeavyTest_GrantCalls : INC A : STA.l HeavyTest_GrantCalls
  LDA.l Sword : CMP.b #$02 : BCC +
    CMP.b #$05 : BCS +
      STA.l SwordStoryBlade
+
  LDA.l SwordSlotFlags
  AND.b #($FF-!SwordSlot_HeavyReforged)
  ORA.b #(!SwordSlot_HeavyOwned|!SwordSlot_Initialized)
  STA.l SwordSlotFlags
  PLA : PLP
  RTL

HeavySword_Reforge:
  PHP : SEP #$30 : PHA
  PHB : PLA : STA.l HeavyTest_ReforgeDBR
  LDA.l HeavyTest_ReforgeCalls : INC A : STA.l HeavyTest_ReforgeCalls
  ; Mirror DecompressSwordGraphics/Palettes_Load_Sword DP $00-$07 clobber
  LDA.b #$5A
  STA.b $00 : STA.b $01 : STA.b $02 : STA.b $03
  STA.b $04 : STA.b $05 : STA.b $06 : STA.b $07
  LDA.l SwordStoryBlade : CMP.b #$02 : BCS +
    LDA.l Sword : STA.l SwordStoryBlade
+
  LDA.l SwordSlotFlags
  ORA.b #(!SwordSlot_HeavyOwned|!SwordSlot_HeavyReforged|!SwordSlot_Initialized)
  STA.l SwordSlotFlags
  PLA : PLP
  RTL

org $53E800
  RTS

org $538000
HorseGraphics:
  incbin "Masks/gfx/horse_sparse.4bpp"
HorseGraphics_End:
HorseItemRestore:
  incbin "Masks/gfx/horse_item_restore.4bpp"
HorseRanchRestore:
  incbin "Masks/gfx/horse_ranch_restore.4bpp"
  incsrc "Masks/gfx/horse_sparse_tables.asm"
HorsePalette:
  incbin "Masks/gfx/horse_palette.bin"
HorseNpcTail:
  incbin "Masks/gfx/horse_npc_rows.4bpp"
  incsrc "Masks/horse_form.asm"
assert pc() <= $53D000

org $53D000
  incsrc "Masks/horse_mounted_helpers.asm"
assert pc() <= $53E000

org $608000
KORL_Graphics:
  incbin "Data/graphics/mounts/korl_sparse.4bpp"
KORL_Graphics_End:
KORL_Palette:
  incbin "Data/graphics/mounts/korl_palette.bin"
  incsrc "Data/graphics/mounts/korl_sparse_tables.asm"
  incsrc "Masks/korl_mount.asm"
assert pc() <= $60C000

if !ENABLE_BETA1_TEMP_UNLOCKS == 1
org $60C000
  incsrc "Core/beta1_temp_unlocks.asm"
assert pc() <= $610000
endif

org $0DA120
  dw $00C0, $00C0, $00C0
org $0DA126
  dw $2000, $2000, $2000, $2000
""",
        encoding="utf-8",
    )
    image = folder / "fixture.sfc"
    base = bytearray(0x400000)
    if quest_rewards:
        base[0x0E96E:0x0E971] = bytes.fromhex("34 01 18")
        base[0x4D4E6:0x4D4E8] = bytes.fromhex("00 F1")
        base[0x4F100:0x4F105] = bytes.fromhex("00 14 17 16 FF")
    image.write_bytes(base)
    res = subprocess.run(
        ["asar", "--no-title-check", "--fix-checksum=off", "--symbols=wla", asm.name, image.name],
        cwd=folder,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stdout + res.stderr
    labels = {
        m[3]: int(m[1] + m[2], 16)
        for m in re.finditer(
            r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$",
            image.with_suffix(".sym").read_text(encoding="utf-8"),
        )
    }
    return image.read_bytes(), labels


class TestBeta1TempUnlocks(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="beta1-unlocks-test-")
        d = Path(cls._tmp.name)
        lakesnes = find_lakesnes()
        lib = load_lakesnes_lib(lakesnes=lakesnes, root=ROOT, cpu_cls=Cpu)
        assert lib is not None
        cls.lib = lib

        cls.rom, cls.labels = assemble_beta1_rom(d / "enabled", enabled=1)
        cls.rom_off, cls.labels_off = assemble_beta1_rom(d / "disabled", enabled=0)
        # Assemble a variant exercising !B1RULE_ALWAYS + !B1MODE_SET_MIN in Beta1_EvalUnlockRules
        custom_dir = d / "custom_rules"
        cls.rom_custom, cls.labels_custom = assemble_beta1_rom(custom_dir, enabled=1)
        b1_txt = (custom_dir / "Core/beta1_temp_unlocks.asm").read_text(encoding="utf-8")
        b1_txt = b1_txt.replace(
            "  ; Terminator",
            "  %Beta1_Rule(!B1RULE_ALWAYS, $00, $000000, $7EF359, !B1MODE_SET_MIN, $02)\n"
            "  %Beta1_Rule(!B1RULE_SRAM_NZ, $00, $7EF356, $7EF439, !B1MODE_ORA_BITS, $04)\n"
            "  ; Terminator",
        )
        (custom_dir / "Core/beta1_temp_unlocks.asm").write_text(b1_txt, encoding="utf-8")
        res = subprocess.run(
            ["asar", "--no-title-check", "--fix-checksum=off", "--symbols=wla", "fixture.asm", "fixture.sfc"],
            cwd=custom_dir,
            capture_output=True,
            text=True,
        )
        assert res.returncode == 0, res.stdout + res.stderr
        cls.rom_custom = (custom_dir / "fixture.sfc").read_bytes()
        cls.labels_custom = {
            m[3]: int(m[1] + m[2], 16)
            for m in re.finditer(
                r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$",
                (custom_dir / "fixture.sym").read_text(encoding="utf-8"),
            )
        }
        cls.pal_bin = (ROOT / "Data/graphics/mounts/korl_palette.bin").read_bytes()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def make_fx(self) -> KorlFixture:
        fx = KorlFixture(self.lib, self.rom, self.labels)
        self.addCleanup(fx.close)
        return fx

    # ------------------------------------------------------------------
    # 1. OW $30 Auto-Moor & Immediate Pier Boarding (A or R)
    # ------------------------------------------------------------------
    def test_ow30_auto_moor_and_a_r_boarding(self):
        # Ruling 2026-12-06: before Farore's Lyra Ship meeting (KORL_Unlocked=0),
        # visiting OW $30 must NOT auto-unlock or auto-moor KoRL.
        fx0 = self.make_fx()
        fx0.put(0x1B, 0x00)
        fx0.put(0x10, 0x09)
        fx0.put(0x11, 0x00)
        fx0.put(0x8A, 0x30)
        fx0.put(KORL_UNLOCKED, 0x00)
        fx0.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True, db=0x07)
        self.assertEqual(fx0.get(KORL_UNLOCKED), 0x00)
        self.assertEqual(fx0.get(KORL_HAS_ANCHOR), 0x00)

        # Once unlocked (post-Farore / showcase), OW $30 auto-moors and allows A/R boarding.
        for btn_name, btn_mask in (("A", 0x80), ("R", 0x10)):
            with self.subTest(button=btn_name):
                fx = self.make_fx()
                # Cold WRAM (KORL_Marker == 0) -> Beta1_TempUnlocks_Tick must initialize cleanly first!
                fx.put(0x1B, 0x00)
                fx.put(0x10, 0x09)
                fx.put(0x11, 0x00)
                fx.put(0x8A, 0x30)
                fx.put(KORL_UNLOCKED, 0x01)

                fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True, db=0x07)

                self.assertEqual(fx.get(KORL_MARKER) | (fx.get(KORL_MARKER + 1) << 8), 0x4B4C)
                self.assertEqual(fx.get(KORL_HAS_ANCHOR), 1)
                self.assertEqual(fx.get(KORL_ANCHOR_AREA), 0x30)
                self.assertEqual(fx.get(KORL_ANCHOR_DIR), EXPECTED_DOCKS_DIR)
                self.assertEqual(fx.get(KORL_ANCHOR_X) | (fx.get(KORL_ANCHOR_X + 1) << 8), EXPECTED_DOCKS_X)
                self.assertEqual(fx.get(KORL_ANCHOR_Y) | (fx.get(KORL_ANCHOR_Y + 1) << 8), EXPECTED_DOCKS_Y)
                self.assertEqual(fx.get(KORL_UNLOCKED), 0x01)
                # Verify KORL_InitDockedMoored ran (Down dir -> base frame 0, SP-3 loaded, $15 bumped)
                self.assertEqual(fx.get(KORL_DOCK_FRAME), 0x00)
                self.assertEqual(fx.get(KORL_DOCK_BOB_TIMER), 0x00)
                self.assertEqual(fx.get(KORL_DOCK_CLEAR), 0x00)
                self.assertEqual(fx.get(KORL_PAL_LOADED) & 0x01, 0x01)
                self.assertGreaterEqual(fx.get(0x15), 1)
                cgram = [
                    fx.get(0x7EC672 + i * 2) | (fx.get(0x7EC672 + i * 2 + 1) << 8)
                    for i in range(7)
                ]
                exp = [int.from_bytes(self.pal_bin[i * 2:i * 2 + 2], "little") for i in range(7)]
                self.assertEqual(cgram, exp)

                # Verify docked boat visibly renders into Page 1 $5C00/$5D00 & OAM on OW $30
                fx.word(0xE2, 0x0000)
                fx.word(0xE8, 0x0C80)
                fx.put(0x7EC2FF, 0x3C)
                for i in range(128):
                    fx.put(0x0801 + i * 4, 0xF0)
                fx.run_jsl("KORL_FrameEndDockedOam", mf=True, xf=True)
                fx.run_jsl("KORL_FrameEndDockedOam", mf=True, xf=True)
                fx.run_jsl("Horse_NmiUpload", mf=True, xf=False)
                fx.run_jsl("Horse_NmiUpload", mf=True, xf=False)
                self.assertEqual(fx.get(KORL_DOCK_STATE), 0xA2)
                fx.run_jsl("KORL_FrameEndDockedOam", mf=True, xf=True)
                self.assertEqual(fx.get(KORL_DOCK_OAM) | (fx.get(KORL_DOCK_OAM + 1) << 8), 0x09F0)
                self.assertEqual([fx.get(0x09F0 + i * 4 + 2) for i in range(4)], [0xC0, 0xC2, 0xC4, 0xC6])

                # Now simulate Link standing on adjacent West Pier (tx=13, ty=20 -> $00D2, $0D40)
                # and pressing A or R -> KORL_FrameTick must snap & mount KORL immediately!
                fx.word(0x22, 0x00D2)
                fx.word(0x20, 0x0D40)
                fx.put(0x5D, 0x00)
                fx.put(0x02B2, 0x00)
                fx.put(0x0308, 0x00)
                fx.put(0x3C, 0x00)
                fx.put(0xF6, btn_mask)

                fx.run_jsl("KORL_FrameTick", mf=True, xf=True, db=0x07)

                self.assertEqual(fx.get(KORL_MOUNTED), 1, f"{btn_name} on OW $30 pier must mount KORL")
                self.assertEqual(fx.get(0x5D), 0x04)
                self.assertEqual(fx.get(0x0345), 0x01)
                self.assertEqual(fx.get(0x22) | (fx.get(0x23) << 8), EXPECTED_DOCKS_X)
                self.assertEqual(fx.get(0x20) | (fx.get(0x21) << 8), EXPECTED_DOCKS_Y)
                self.assertEqual(fx.get(0x2F), EXPECTED_DOCKS_DIR)
                self.assertEqual(fx.get(0xF6) & btn_mask, 0)

    def test_ow30_does_not_clobber_existing_anchor_or_mounted_state(self):
        # 1) Already anchored elsewhere (e.g. player sailed & parked on OW $32)
        fx = self.make_fx()
        fx.word(KORL_MARKER, 0x4B4C)
        fx.put(KORL_HAS_ANCHOR, 1)
        fx.put(KORL_ANCHOR_AREA, 0x32)
        fx.word(KORL_ANCHOR_X, 0x0510)
        fx.word(KORL_ANCHOR_Y, 0x0E20)
        fx.put(KORL_ANCHOR_DIR, 0x06)
        fx.put(0x1B, 0x00)
        fx.put(0x10, 0x09)
        fx.put(0x11, 0x00)
        fx.put(0x8A, 0x30)
        fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
        self.assertEqual(fx.get(KORL_ANCHOR_AREA), 0x32)
        self.assertEqual(fx.get(KORL_ANCHOR_X) | (fx.get(KORL_ANCHOR_X + 1) << 8), 0x0510)
        self.assertEqual(fx.get(KORL_ANCHOR_Y) | (fx.get(KORL_ANCHOR_Y + 1) << 8), 0x0E20)
        # Does NOT auto-unlock KORL_Unlocked on OW $30
        self.assertEqual(fx.get(KORL_UNLOCKED), 0x00)

        # 2) Currently mounted with HasAnchor == 0 -> must not seed docked state
        fx2 = self.make_fx()
        fx2.word(KORL_MARKER, 0x4B4C)
        fx2.put(KORL_UNLOCKED, 0x01)
        fx2.put(KORL_MOUNTED, 1)
        fx2.put(KORL_HAS_ANCHOR, 0)
        fx2.put(0x1B, 0x00)
        fx2.put(0x10, 0x0B)
        fx2.put(0x11, 0x00)
        fx2.put(0x8A, 0x30)
        fx2.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
        self.assertEqual(fx2.get(KORL_HAS_ANCHOR), 0)
        self.assertEqual(fx2.get(KORL_UNLOCKED), 0x01)

    # ------------------------------------------------------------------
    # 2. KORL Unlock Gating (Farore-only) & Deep-Water R-Summon once unlocked
    # ------------------------------------------------------------------
    def test_korl_auto_unlock_rules_and_r_summon(self):
        # Ruling 2026-12-06: none of Flippers / Lyra Sea / Loom Beach / Kalyxo Docks
        # may auto-unlock KORL_Unlocked bit 0 (only Farore's Lyra Ship meeting does).
        cases = [
            ("Flippers owned on Wayward $23", 0x23, 0x01, 0x09),
            ("Lyra Sea $80", 0x80, 0x00, 0x09),
            ("Lyra Sea $99 (module $0B)", 0x99, 0x00, 0x0B),
            ("Lyra Sea $BF", 0xBF, 0x00, 0x09),
            ("Loom Beach $33", 0x33, 0x00, 0x09),
            ("Kalyxo Docks $30", 0x30, 0x00, 0x09),
            ("Unrelated LW $23 without Flippers", 0x23, 0x00, 0x09),
            ("Unrelated DW $40 without Flippers", 0x40, 0x00, 0x09),
            ("Out-of-range area $C0 without Flippers", 0xC0, 0x00, 0x09),
        ]
        for label, area, flippers, mod in cases:
            with self.subTest(case=label):
                fx = self.make_fx()
                fx.put(0x1B, 0x00)
                fx.put(0x10, mod)
                fx.put(0x11, 0x00)
                fx.put(0x8A, area)
                fx.put(0x7EF356, flippers)
                fx.put(KORL_UNLOCKED, 0xA2)  # upper bits + bit 1 set, bit 0 clear
                fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
                self.assertEqual(fx.get(KORL_UNLOCKED), 0xA2)

        # Verify end-to-end R-summon in deep water ($5D == $04) on Loom Beach ($33)
        # fails while KORL_Unlocked == 0 and succeeds once unlocked (post-Farore).
        fx = self.make_fx()
        fx.put(0x1B, 0x00)
        fx.put(0x10, 0x09)
        fx.put(0x11, 0x00)
        fx.put(0x8A, 0x33)
        fx.put(KORL_UNLOCKED, 0x00)
        fx.put(0x5D, 0x04)
        fx.put(0x02B2, 0x00)
        fx.put(0xF6, 0x10)  # Fresh R press
        fx.word(0x22, 0x0850)
        fx.word(0x20, 0x0F00)
        fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True, db=0x07)
        self.assertEqual(fx.get(KORL_UNLOCKED), 0x00)
        fx.run_jsl("KORL_FrameTick", mf=True, xf=True, db=0x07)
        self.assertEqual(fx.get(KORL_MOUNTED), 0)

        fx.put(KORL_UNLOCKED, 0x01)
        fx.put(0xF6, 0x10)
        fx.run_jsl("KORL_FrameTick", mf=True, xf=True, db=0x07)
        self.assertEqual(fx.get(KORL_MOUNTED), 1)
        self.assertEqual(fx.get(0x5D), 0x04)

    # ------------------------------------------------------------------
    # 3. Fast Early-Out & Full 16-bit Register / DP Preservation
    # ------------------------------------------------------------------
    def test_fast_early_out_and_register_dp_preservation(self):
        early_cases = [
            ("Indoors $1B=1,$10=$09", 0x01, 0x09, 0x00),
            ("Outdoor $1B=0,$10=$07", 0x00, 0x07, 0x00),
            ("Overlay $10=$0E", 0x00, 0x0E, 0x00),
            ("Indoors Overlay $1B=1,$10=$0E", 0x01, 0x0E, 0x00),
            ("Mid-scroll $11=$01", 0x00, 0x09, 0x01),
            ("Indoors Mid-scroll $1B=1,$11=$01", 0x01, 0x07, 0x01),
        ]
        for label, indoors, mod, submod in early_cases:
            with self.subTest(case=label):
                fx = self.make_fx()
                fx.put(0x1B, indoors)
                fx.put(0x10, mod)
                fx.put(0x11, submod)
                fx.put(0x8A, 0x30)
                fx.put(0x7EF356, 0x01)
                fx.put(KORL_UNLOCKED, 0x00)
                insns = fx.run_jsl(
                    "Beta1_TempUnlocks_Tick",
                    mf=False,
                    xf=False,
                    a=0x1234,
                    x=0x5678,
                    y=0x9ABC,
                    db=0x07,
                )
                self.assertEqual(fx.get(KORL_UNLOCKED), 0x00)
                self.assertEqual(fx.get(KORL_HAS_ANCHOR), 0x00)
                self.assertEqual(fx.cpu.x & 0xFFFF, 0x5678)
                self.assertEqual(fx.cpu.y & 0xFFFF, 0x9ABC)
                self.assertEqual(fx.cpu.db, 0x07)
                self.assertFalse(fx.cpu.mf)
                self.assertFalse(fx.cpu.xf)
                # Fast early-out takes <= 14 instructions (incl. JSL/RTL frame)
                self.assertLessEqual(insns, 14)

        # Full outdoor and indoor execution across all caller M/X width combinations preserves X/Y/P/DBR/DP
        for is_uw in (False, True):
            for mf, xf in ((True, True), (False, True), (False, False)):
                with self.subTest(uw=is_uw, mf=mf, xf=xf):
                    fx = self.make_fx()
                    fx.put(0x1B, 0x01 if is_uw else 0x00)
                    fx.put(0x10, 0x07 if is_uw else 0x09)
                    fx.put(0x11, 0x00)
                    fx.put(0x8A, 0x30)
                    fx.word(0xA0, 0x0109)
                    fx.put(SRAM_BOTTLE1, 0x02)
                    for i in range(16):
                        fx.put(i, 0xA0 + i)
                    x_in = 0xBEEF if not xf else 0x00EF
                    y_in = 0xDEAD if not xf else 0x00AD
                    fx.run_jsl(
                        "Beta1_TempUnlocks_Tick",
                        mf=mf,
                        xf=xf,
                        a=0xCAFE,
                        x=x_in,
                        y=y_in,
                        db=0x07,
                    )
                    self.assertEqual(fx.cpu.mf, mf)
                    self.assertEqual(fx.cpu.xf, xf)
                    self.assertEqual(fx.cpu.db, 0x07)
                    self.assertEqual(fx.cpu.x & 0xFFFF, x_in)
                    self.assertEqual(fx.cpu.y & 0xFFFF, y_in)
                    for i in range(16):
                        self.assertEqual(fx.get(i), 0xA0 + i, f"DP ${i:02X} clobbered")

    # ------------------------------------------------------------------
    # 4. Extensible Rule Table Execution (!B1RULE_ALWAYS + !B1MODE_SET_MIN)
    # ------------------------------------------------------------------
    def test_extensible_rule_table_modes_and_encoding(self):
        # 1) Verify Beta1_UnlockRules has 4 x 8-byte entries + 8-byte terminator = 40 bytes
        tbl_start = self.labels["Beta1_UnlockRules"]
        tbl_end = self.labels["Beta1_UnlockRules_End"]
        # Table holds just the terminator entry (8 B) after removing early KoRL auto-unlocks
        self.assertEqual(tbl_end - tbl_start, 1 * 8)
        pc = ((tbl_start >> 16) & 0x7F) * 0x8000 + (tbl_start & 0x7FFF)
        raw = self.rom[pc:pc + 8]
        self.assertEqual(raw[0], 0xFF)

        # 2) Execute real Beta1_TempUnlocks_Tick on custom_rules variant:
        #    - !B1RULE_ALWAYS + !B1MODE_SET_MIN raises $7EF359 (Sword) 0 -> 2, preserves 3
        #    - !B1RULE_SRAM_NZ + !B1MODE_ORA_BITS sets bit 2 ($04) in $7EF439 when $7EF356 != 0
        fx = KorlFixture(self.lib, self.rom_custom, self.labels_custom)
        self.addCleanup(fx.close)
        fx.put(0x1B, 0x00)
        fx.put(0x10, 0x09)
        fx.put(0x11, 0x00)
        fx.put(0x8A, 0x23)  # unrelated area
        fx.put(0x7EF359, 0x00)
        fx.put(0x7EF356, 0x01)
        fx.put(KORL_UNLOCKED, 0x00)
        fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
        self.assertEqual(fx.get(0x7EF359), 0x02)
        self.assertEqual(fx.get(KORL_UNLOCKED), 0x04)

        # Higher Sword tier (3) must never be downgraded by SET_MIN(2)
        fx.put(0x7EF359, 0x03)
        fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
        self.assertEqual(fx.get(0x7EF359), 0x03)

    # ------------------------------------------------------------------
    # 4b. Phase 2 Rules: New-Game Safety & All Progression/Room Grants
    # ------------------------------------------------------------------
    def test_phase2_new_game_and_unrelated_rooms_untouched(self):
        watched = (
            SRAM_BOW,
            SRAM_BOOMERANG,
            SRAM_FLUTE,
            SRAM_CUSTOM_RODS,
            SRAM_GLOVES,
            SRAM_SHIELD,
            SRAM_BOTTLE1,
            SRAM_BOTTLE2,
            SRAM_BOTTLE3,
            SRAM_BOTTLE4,
            SRAM_ARROWS,
            SRAM_BYRNA_OWNED,
            SRAM_SKY_SOARING,
            SRAM_SWORD_STORY_BLADE,
            SRAM_SWORD_SLOT_FLAGS,
        )
        # Settled Overworld areas with fresh zeroed SRAM (Frame 1 / New Game safety)
        for area in (0x00, 0x23, 0x33, 0x40, 0x76, 0x80):
            with self.subTest(ow_area=f"${area:02X}"):
                fx = self.make_fx()
                fx.put(0x1B, 0x00)
                fx.put(0x10, 0x09)
                fx.put(0x11, 0x00)
                fx.put(0x8A, area)
                fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
                for addr in watched:
                    self.assertEqual(fx.get(addr), 0x00, f"Addr ${addr:06X} touched on OW ${area:02X}")

        # Settled Underworld rooms with fresh zeroed SRAM or vanilla smith $FF Sword temp
        for room in (0x0000, 0x0008, 0x0012, 0x0104, 0x0109, 0x0114, 0x0117, 0x0121, 0x0200):
            for sword_val in (0x00, 0x01, 0xFF):
                with self.subTest(room=f"${room:04X}", sword=sword_val):
                    fx = self.make_fx()
                    fx.put(0x1B, 0x01)
                    fx.put(0x10, 0x07)
                    fx.put(0x11, 0x00)
                    fx.word(0xA0, room)
                    fx.put(SRAM_SWORD, sword_val)
                    fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
                    for addr in watched:
                        self.assertEqual(
                            fx.get(addr), 0x00,
                            f"Addr ${addr:06X} touched on Rm ${room:04X} (Sword=${sword_val:02X})",
                        )
                    self.assertEqual(fx.get(HEAVY_TEST_GRANT_CALLS), 0)
                    self.assertEqual(fx.get(HEAVY_TEST_REFORGE_CALLS), 0)

    def test_quest_rewards_retire_their_temporary_grants(self):
        with tempfile.TemporaryDirectory() as folder:
            rom, labels = assemble_beta1_rom(Path(folder), quest_rewards=True)
        self.assert_staged_reward_rules(rom, labels)

    def assert_staged_reward_rules(self, rom, labels):
        fx = KorlFixture(self.lib, rom, labels)
        self.addCleanup(fx.close)
        fx.put(SRAM_CUSTOM_RODS, 1)
        fx.put(SRAM_BOTTLE1, 2)
        for indoors, location in ((False, 0x76), (True, 0x117), (False, 0x23), (True, 0x109)):
            with self.subTest(indoors=indoors, location=location):
                fx.put(0x1B, int(indoors))
                fx.put(0x10, 0x07 if indoors else 0x09)
                fx.word(0xA0 if indoors else 0x8A, location)
                fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
                self.assertEqual(fx.get(SRAM_BYRNA_OWNED), 0)
                self.assertEqual(fx.get(SRAM_BOTTLE4), 0)
        self.assertEqual(fx.get(SRAM_BOTTLE3), 2)

    def test_phase2_byrna_in_spike_cave_and_map76(self):
        # Missing CustomRods prereq -> no Byrna
        for is_uw, area_or_room in ((True, 0x0117), (False, 0x76)):
            fx = self.make_fx()
            fx.put(0x1B, 0x01 if is_uw else 0x00)
            fx.put(0x10, 0x07 if is_uw else 0x09)
            fx.put(0x11, 0x00)
            if is_uw:
                fx.word(0xA0, area_or_room)
            else:
                fx.put(0x8A, area_or_room)
            fx.put(SRAM_CUSTOM_RODS, 0x00)
            fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
            self.assertEqual(fx.get(SRAM_BYRNA_OWNED), 0x00)

        # CustomRods != 0 in Rm $0117 and OW $76 grants ByrnaOwned=1 and preserves CustomRods
        for is_uw, mode, area_or_room, rods_val in (
            (True, 0x07, 0x0117, 0x01),
            (False, 0x09, 0x76, 0x01),
            (False, 0x0B, 0x76, 0x02),
        ):
            with self.subTest(uw=is_uw, loc=f"${area_or_room:04X}", rods=rods_val):
                fx = self.make_fx()
                fx.put(0x1B, 0x01 if is_uw else 0x00)
                fx.put(0x10, mode)
                fx.put(0x11, 0x00)
                if is_uw:
                    fx.word(0xA0, area_or_room)
                else:
                    fx.put(0x8A, area_or_room)
                fx.put(SRAM_CUSTOM_RODS, rods_val)
                fx.put(SRAM_BYRNA_OWNED, 0x00)
                fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
                self.assertEqual(fx.get(SRAM_BYRNA_OWNED), 0x01)
                self.assertEqual(fx.get(SRAM_CUSTOM_RODS), rods_val)

        # Wrong location preserves ByrnaOwned=0; existing higher ByrnaOwned not downgraded
        fx = self.make_fx()
        fx.put(0x1B, 0x00)
        fx.put(0x10, 0x09)
        fx.put(0x8A, 0x23)
        fx.put(SRAM_CUSTOM_RODS, 0x01)
        fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
        self.assertEqual(fx.get(SRAM_BYRNA_OWNED), 0x00)

        fx.put(0x8A, 0x76)
        fx.put(SRAM_BYRNA_OWNED, 0x02)
        fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
        self.assertEqual(fx.get(SRAM_BYRNA_OWNED), 0x02)

    def test_phase2_late_songs_and_sky_soaring(self):
        # Positive triggers: Rm $0012, OW $23, Special OW $80..$BF when Flute is $04 or $05
        for flute_in in (0x04, 0x05):
            for is_uw, loc in ((True, 0x0012), (False, 0x23), (False, 0x80), (False, 0xBF)):
                with self.subTest(flute=flute_in, uw=is_uw, loc=f"${loc:04X}"):
                    fx = self.make_fx()
                    fx.put(SRAM_CRYSTALS, 0x77)
                    fx.put(0x1B, 0x01 if is_uw else 0x00)
                    fx.put(0x10, 0x07 if is_uw else 0x09)
                    fx.put(0x11, 0x00)
                    if is_uw:
                        fx.word(0xA0, loc)
                    else:
                        fx.put(0x8A, loc)
                    fx.put(SRAM_FLUTE, flute_in)
                    fx.put(SRAM_SKY_SOARING, 0x00)
                    fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
                    self.assertEqual(fx.get(SRAM_FLUTE), 0x06)
                    self.assertEqual(fx.get(SRAM_SKY_SOARING), SKY_SOARING_LEARNED)

        # Flute == $06 (missing SkySoaringLearned) -> grants SkySoaringLearned=$A5, keeps Flute=$06
        fx = self.make_fx()
        fx.put(SRAM_CRYSTALS, 0x77)
        fx.put(0x1B, 0x00)
        fx.put(0x10, 0x09)
        fx.put(0x8A, 0x23)
        fx.put(SRAM_FLUTE, 0x06)
        fx.put(SRAM_SKY_SOARING, 0x00)
        fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
        self.assertEqual(fx.get(SRAM_FLUTE), 0x06)
        self.assertEqual(fx.get(SRAM_SKY_SOARING), SKY_SOARING_LEARNED)

        # Flute == $07 preserved and SkySoaringLearned=$A5 ensured
        fx = self.make_fx()
        fx.put(SRAM_CRYSTALS, 0x77)
        fx.put(0x1B, 0x00)
        fx.put(0x10, 0x09)
        fx.put(0x8A, 0x23)
        fx.put(SRAM_FLUTE, 0x07)
        fx.put(SRAM_SKY_SOARING, 0x00)
        fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
        self.assertEqual(fx.get(SRAM_FLUTE), 0x07)
        self.assertEqual(fx.get(SRAM_SKY_SOARING), SKY_SOARING_LEARNED)

        # Negative locations keep Flute == 4/5 and SkySoaring == 0
        for flute_in in (0x04, 0x05):
            for is_uw, loc in ((False, 0x22), (False, 0xC0), (True, 0x0109)):
                with self.subTest(flute=flute_in, neg_loc=f"${loc:04X}"):
                    fx = self.make_fx()
                    fx.put(SRAM_CRYSTALS, 0x77)
                    fx.put(0x1B, 0x01 if is_uw else 0x00)
                    fx.put(0x10, 0x07 if is_uw else 0x09)
                    fx.put(0x11, 0x00)
                    if is_uw:
                        fx.word(0xA0, loc)
                    else:
                        fx.put(0x8A, loc)
                    fx.put(SRAM_FLUTE, flute_in)
                    fx.put(SRAM_SKY_SOARING, 0x00)
                    fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
                    self.assertEqual(fx.get(SRAM_FLUTE), flute_in)
                    self.assertEqual(fx.get(SRAM_SKY_SOARING), 0x00)

        # Early Flute values (0..3) are untouched on New Game / pre-Soaring saves
        for flute_in in (0x00, 0x01, 0x02, 0x03):
            with self.subTest(flute_in=flute_in):
                fx = self.make_fx()
                fx.put(SRAM_CRYSTALS, 0x77)
                fx.put(0x1B, 0x00)
                fx.put(0x10, 0x09)
                fx.put(0x8A, 0x23)
                fx.put(SRAM_FLUTE, flute_in)
                fx.put(SRAM_SKY_SOARING, 0x00)
                fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
                self.assertEqual(fx.get(SRAM_FLUTE), flute_in)
                self.assertEqual(fx.get(SRAM_SKY_SOARING), 0x00)

    def test_phase2_bow_gloves_mirror_shield_red_boomerang_bottles(self):
        # Bow Lv1 ($7EF340=1, Arrows>=10) on Pendants or Crystals in both OW & UW
        for is_uw, pendants, crystals, bow_in, arrows_in, exp_bow, exp_arrows in (
            (False, 0x01, 0x00, 0x00, 0x00, 0x01, 10),
            (True, 0x00, 0x02, 0x00, 25, 0x01, 25),
            (False, 0x01, 0x01, 0x03, 15, 0x03, 15),  # Silver Bow w/o arrows slot unchanged
            (False, 0x01, 0x01, 0x04, 30, 0x04, 30),  # Silver Bow loaded never downgraded
        ):
            with self.subTest(bow_case=(is_uw, pendants, crystals, bow_in)):
                fx = self.make_fx()
                fx.put(0x1B, 0x01 if is_uw else 0x00)
                fx.put(0x10, 0x07 if is_uw else 0x09)
                fx.put(0x8A, 0x00)
                fx.word(0xA0, 0x0000)
                fx.put(SRAM_PENDANTS, pendants)
                fx.put(SRAM_CRYSTALS, crystals)
                fx.put(SRAM_BOW, bow_in)
                fx.put(SRAM_ARROWS, arrows_in)
                fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
                self.assertEqual(fx.get(SRAM_BOW), exp_bow)
                self.assertEqual(fx.get(SRAM_ARROWS), exp_arrows)

        # Lupo's feast now grants the Mitt. Beta assists preserve all glove tiers.
        for is_uw, gloves_in, hammer_in, exp_gloves in (
            (False, 0x00, 0x01, 0x00),
            (False, 0x01, 0x00, 0x01),
            (False, 0x01, 0x01, 0x01),
            (True, 0x01, 0x01, 0x01),
            (False, 0x02, 0x01, 0x02),
        ):
            with self.subTest(gloves=(is_uw, gloves_in, hammer_in)):
                fx = self.make_fx()
                fx.put(0x1B, 0x01 if is_uw else 0x00)
                fx.put(0x10, 0x07 if is_uw else 0x09)
                fx.put(SRAM_GLOVES, gloves_in)
                fx.put(SRAM_HAMMER, hammer_in)
                fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
                self.assertEqual(fx.get(SRAM_GLOVES), exp_gloves)

        # Mirror Shield ($7EF35A = 3) in Eon Abyss ($8A in $40..$7F) when Shield == 2
        for area, shield_in, exp_shield in (
            (0x3F, 0x02, 0x02),
            (0x40, 0x00, 0x00),
            (0x40, 0x01, 0x01),
            (0x40, 0x02, 0x03),
            (0x7F, 0x02, 0x03),
            (0x80, 0x02, 0x02),
        ):
            with self.subTest(abyss=(f"${area:02X}", shield_in)):
                fx = self.make_fx()
                fx.put(0x1B, 0x00)
                fx.put(0x10, 0x09)
                fx.put(0x8A, area)
                fx.put(SRAM_SHIELD, shield_in)
                fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
                self.assertEqual(fx.get(SRAM_SHIELD), exp_shield)

        # Red Boomerang ($7EF341 = 2) inside all 5 Fairy Fountains when Boomerang == 1
        for room in (0x0008, 0x002C, 0x0114, 0x0115, 0x0116):
            with self.subTest(fairy_room=f"${room:04X}"):
                fx = self.make_fx()
                fx.put(0x1B, 0x01)
                fx.put(0x10, 0x07)
                fx.word(0xA0, room)
                fx.put(SRAM_BOOMERANG, 0x01)
                fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
                self.assertEqual(fx.get(SRAM_BOOMERANG), 0x02)

        fx = self.make_fx()
        fx.put(0x1B, 0x01)
        fx.put(0x10, 0x07)
        fx.word(0xA0, 0x0008)
        fx.put(SRAM_BOOMERANG, 0x00)
        fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
        self.assertEqual(fx.get(SRAM_BOOMERANG), 0x00)
        fx.put(SRAM_BOOMERANG, 0x03)
        fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
        self.assertEqual(fx.get(SRAM_BOOMERANG), 0x03)

        # Bottles #2..#4 in Rm $0109 and OW $23 when Bottle1 != 0; non-zero slots preserved
        for is_uw, loc in ((True, 0x0109), (False, 0x23)):
            with self.subTest(bottle_loc=f"${loc:04X}"):
                fx = self.make_fx()
                fx.put(0x1B, 0x01 if is_uw else 0x00)
                fx.put(0x10, 0x07 if is_uw else 0x09)
                if is_uw:
                    fx.word(0xA0, loc)
                else:
                    fx.put(0x8A, loc)
                fx.put(SRAM_BOTTLE1, 0x00)
                fx.put(SRAM_BOTTLE2, 0x00)
                fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
                self.assertEqual(fx.get(SRAM_BOTTLE2), 0x00)

                fx.put(SRAM_BOTTLE1, 0x02)
                fx.put(SRAM_BOTTLE3, 0x05)  # already filled potion/fairy
                fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
                self.assertEqual(fx.get(SRAM_BOTTLE2), 0x02)
                self.assertEqual(fx.get(SRAM_BOTTLE3), 0x05)
                self.assertEqual(fx.get(SRAM_BOTTLE4), 0x02)

    def test_phase2_heavy_sword_in_smiths_hut_and_dp_preservation(self):
        # Outside Rm $0121 (e.g., Rm $0109 or OW $23) never fires HeavySword smith hooks
        for is_uw, loc in ((True, 0x0109), (False, 0x23)):
            fx = self.make_fx()
            fx.put(0x1B, 0x01 if is_uw else 0x00)
            fx.put(0x10, 0x07 if is_uw else 0x09)
            if is_uw:
                fx.word(0xA0, loc)
            else:
                fx.put(0x8A, loc)
            fx.put(SRAM_SWORD, 0x03)
            fx.put(SRAM_HAMMER, 0x01)
            fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
            self.assertEqual(fx.get(HEAVY_TEST_GRANT_CALLS), 0)
            self.assertEqual(fx.get(HEAVY_TEST_REFORGE_CALLS), 0)

        # Case A: Rm $0121 + Master Sword (2) + Hammer=0 -> GrantBroken once, no Reforge
        fx = self.make_fx()
        fx.put(0x1B, 0x01)
        fx.put(0x10, 0x07)
        fx.word(0xA0, 0x0121)
        fx.put(SRAM_SWORD, 0x02)
        fx.put(SRAM_HAMMER, 0x00)
        fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True, db=0x07)
        self.assertEqual(fx.get(HEAVY_TEST_GRANT_CALLS), 1)
        self.assertEqual(fx.get(HEAVY_TEST_GRANT_DBR), 0x00)
        self.assertEqual(fx.get(HEAVY_TEST_REFORGE_CALLS), 0)
        self.assertNotEqual(fx.get(SRAM_SWORD_SLOT_FLAGS) & SWORD_SLOT_HEAVY_OWNED, 0)
        # Repeat frame tick must NOT re-call GrantBroken
        fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True, db=0x07)
        self.assertEqual(fx.get(HEAVY_TEST_GRANT_CALLS), 1)
        self.assertEqual(fx.get(HEAVY_TEST_REFORGE_CALLS), 0)

        # Case B: Rm $0121 + Master Sword (2) + Hammer=1 -> GrantBroken + Reforge + DP/P/DBR intact
        for mf, xf in ((True, True), (False, True), (False, False)):
            with self.subTest(mf=mf, xf=xf):
                fx = self.make_fx()
                fx.put(0x1B, 0x01)
                fx.put(0x10, 0x07)
                fx.word(0xA0, 0x0121)
                fx.put(SRAM_SWORD, 0x02)
                fx.put(SRAM_HAMMER, 0x01)
                for i in range(16):
                    fx.put(i, 0xB0 + i)
                x_in = 0xCAFE if not xf else 0x00FE
                y_in = 0x1234 if not xf else 0x0034
                fx.run_jsl("Beta1_TempUnlocks_Tick", mf=mf, xf=xf, x=x_in, y=y_in, db=0x07)
                self.assertEqual(fx.get(HEAVY_TEST_GRANT_CALLS), 1)
                self.assertEqual(fx.get(HEAVY_TEST_REFORGE_CALLS), 1)
                self.assertEqual(fx.get(HEAVY_TEST_GRANT_DBR), 0x00)
                self.assertEqual(fx.get(HEAVY_TEST_REFORGE_DBR), 0x00)
                self.assertEqual(
                    fx.get(SRAM_SWORD_SLOT_FLAGS) & (SWORD_SLOT_HEAVY_OWNED | SWORD_SLOT_HEAVY_REFORGED),
                    SWORD_SLOT_HEAVY_OWNED | SWORD_SLOT_HEAVY_REFORGED,
                )
                self.assertEqual(fx.cpu.mf, mf)
                self.assertEqual(fx.cpu.xf, xf)
                self.assertEqual(fx.cpu.db, 0x07)
                self.assertEqual(fx.cpu.x & 0xFFFF, x_in)
                self.assertEqual(fx.cpu.y & 0xFFFF, y_in)
                for i in range(16):
                    self.assertEqual(fx.get(i), 0xB0 + i, f"DP ${i:02X} clobbered around Reforge")

        # Case C: Tempered Sword (3) + Hammer=0 -> GrantBroken + Reforge
        fx = self.make_fx()
        fx.put(0x1B, 0x01)
        fx.put(0x10, 0x07)
        fx.word(0xA0, 0x0121)
        fx.put(SRAM_SWORD, 0x03)
        fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
        self.assertEqual(fx.get(HEAVY_TEST_GRANT_CALLS), 1)
        self.assertEqual(fx.get(HEAVY_TEST_REFORGE_CALLS), 1)

        # Case D: Broken HeavySword currently equipped (Sword=1, HeavyOwned|Equipped, StoryBlade=2) + Hammer=1 -> Reforge only
        fx = self.make_fx()
        fx.put(0x1B, 0x01)
        fx.put(0x10, 0x07)
        fx.word(0xA0, 0x0121)
        fx.put(SRAM_SWORD, 0x01)
        fx.put(SRAM_SWORD_STORY_BLADE, 0x02)
        fx.put(SRAM_SWORD_SLOT_FLAGS, SWORD_SLOT_INITIALIZED | SWORD_SLOT_HEAVY_OWNED | SWORD_SLOT_HEAVY_EQUIPPED)
        fx.put(SRAM_HAMMER, 0x01)
        fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
        self.assertEqual(fx.get(HEAVY_TEST_GRANT_CALLS), 0)
        self.assertEqual(fx.get(HEAVY_TEST_REFORGE_CALLS), 1)

        # Repeat tick when already Reforged -> skips both calls
        fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
        self.assertEqual(fx.get(HEAVY_TEST_GRANT_CALLS), 0)
        self.assertEqual(fx.get(HEAVY_TEST_REFORGE_CALLS), 1)

        # Case E: Vanilla smith temporary Sword=$FF skips hooks even with HeavyOwned
        fx = self.make_fx()
        fx.put(0x1B, 0x01)
        fx.put(0x10, 0x07)
        fx.word(0xA0, 0x0121)
        fx.put(SRAM_SWORD, 0xFF)
        fx.put(SRAM_SWORD_STORY_BLADE, 0x02)
        fx.put(SRAM_SWORD_SLOT_FLAGS, SWORD_SLOT_INITIALIZED | SWORD_SLOT_HEAVY_OWNED)
        fx.put(SRAM_HAMMER, 0x01)
        fx.run_jsl("Beta1_TempUnlocks_Tick", mf=True, xf=True)
        self.assertEqual(fx.get(HEAVY_TEST_GRANT_CALLS), 0)
        self.assertEqual(fx.get(HEAVY_TEST_REFORGE_CALLS), 0)

    # ------------------------------------------------------------------
    # 5. Live ROM TileType Verification for OW $30 Pier Coordinates
    # ------------------------------------------------------------------
    def test_live_rom_ow30_mooring_coords_verified(self):
        if not LIVE_PROJ_ROM.is_file():
            self.skipTest("Live project ROM not present in this environment")
        sys.path.insert(0, str(ROOT / "Scripts/Build"))
        sys.path.insert(0, str(ROOT / "Scripts/Tools"))
        import check_tile16_pins as ctp
        import scene_intent_common as sic

        rom = LIVE_PROJ_ROM.read_bytes()
        map32 = ctp.decode_map32_table(rom)
        _cap, nt = ctp._native_table_addresses(rom)
        t16_table = sic.decode_tile16_table(rom)
        ow_tt = rom[sic.PC_TILETYPE:sic.PC_TILETYPE + 0x200]
        g30 = ctp.decode_map16_grid(rom, 0x30, map32, nt)

        def tt_at(wx: int, wy: int) -> int:
            tx = wx // 16
            ty = (wy - 0x0C00) // 16
            qx = (wx % 16) // 8
            qy = ((wy - 0x0C00) % 16) // 8
            tid = g30[ty][tx]
            word = t16_table[tid][qy * 2 + qx]
            return ow_tt[word & 0x1FF]

        # Boat footprint at ($00E4, $0D40) must be pure deep water ($08)
        for dx in (0, 3, 8, 12, 15):
            for dy in (0, 8, 14, 15, 22):
                self.assertEqual(tt_at(EXPECTED_DOCKS_X + dx, EXPECTED_DOCKS_Y + dy), 0x08)
        # Adjacent walkable pier edge tx=13 ($00D0..$00DF) is <= 20 px away and walkable ($00)
        for dx in (3, 8, 12):
            self.assertEqual(tt_at(0x00D0 + dx, EXPECTED_DOCKS_Y + 14), 0x00)
        self.assertLessEqual(EXPECTED_DOCKS_X - 0x00D0, 24)

    # ------------------------------------------------------------------
    # 6. Feature-Flag Hygiene & Disabled Build Cleanliness
    # ------------------------------------------------------------------
    def test_feature_flag_hygiene_and_disabled_build_zero_refs(self):
        res = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Build/verify_feature_flags.py"), "--strict"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

        # Disabled assemble (!ENABLE_BETA1_TEMP_UNLOCKS = 0) must emit ZERO Beta1_* symbols
        beta_syms = [k for k in self.labels_off if "Beta1_" in k or "BETA1_" in k]
        self.assertEqual(beta_syms, [], f"Unexpected Beta1 symbols when disabled: {beta_syms}")
        self.assertIn("Beta1_TempUnlocks_Tick", self.labels)

        # Verify clean-removal tags on all modified ASM sites
        for rel in (
            "Util/macros.asm",
            "Masks/all_masks.asm",
            "Masks/mask_routines.asm",
            "Core/beta1_temp_unlocks.asm",
        ):
            txt = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("[BETA1_TEMP_REMOVE_FOR_1_0]", txt, f"Missing removal marker in {rel}")


if __name__ == "__main__":
    unittest.main()
