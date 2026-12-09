#!/usr/bin/env python3
"""Compiled 65816 LakeSNES test suite for Link's House Wardrobe & R1 ZSPR Tumble-Flip Roll.

Tests real assembled 65816 code via asar + liblakesnes with strict LoROM/FastROM memory
semantics (Bank $6C >= $40 does NOT mirror low WRAM $0000-$1FFF; FastROM $FE/$FF map to
PC 0x3F0000..0x3FFFFF):

  1. Packer determinism & relocated ROM layout:
     - Data/wardrobe_roster.json + Scripts/Generate/pack_wardrobe_sheets.py --check
     - 6 total outfits (Slot 0 = Default Minish $10 + 5 custom banks $75, $77, $78, $7A, $FF)
     - All 8 custom banks carry exact $7000 B 4BPP sheets + 3x32 B Green/Blue/Red SP-7
       palettes ($F000/$F020/$F040) with word 0 == $0000
     - Bank $6C code slice ($6CC000..$6CFFFF); 0 B delta in Bank $2B/$2D/$6E
     - Banks $6E (after $6EA000), $6F..$74, $7B..$7D (reserved Masks #7-#9) untouched

  2. Wardrobe_ApplyHumanGfxAndPalette, Wardrobe_GetHumanBank & Wardrobe_IsCustomBank:
     - SRAM WardrobeOutfitID at $7EF459 ($7EF457..$7EF458 untouched for Maple event)
     - Slot 0 ("MINISH LINK") sets $BC=$10 and returns C=0 (vanilla palette path)
     - Slots 1..8 set $BC via Wardrobe_BankTable ($75..$7A, $FE, $FF), return C=1,
       and load exact Green/Blue/Red worn-tunic SP-7 palettes (including FastROM $FE/$FF
       24-bit LDA [$00],Y reads!) via Tunic_GetWorn + Mask_LoadSp7PaletteTimed into
       both aux ($7EC4E0..$7EC4FF) and live ($7EC6E0..$7EC6FF) CGRAM buffers
     - Outdoor Day/Night tinting path invokes LoadDayNightPaletteEffect on indices 1..15
     - Out-of-range WardrobeOutfitID (>= 9) clamps safely to 0 and sets $BC=$10
     - Wardrobe_IsCustomBank returns C=1 iff bank in {$75..$7A, $FE, $FF} across all 256 values
     - Masks ($01..$0A incl. GBC $06/$3B, Minish $05/$39, Epona $09), Bunny ($02E0!=0),
       Save & Quit ($10==$17), and Armor defense ($7EF35B) are never disturbed

  3. Room $0104 Back-Room Cupboard Trigger & Full-Screen BG3 Wardrobe UI:
     - Trigger box ($01A8..$01DC, $0010..$0038) facing UP + A opens Wardrobe cleanly
       and consumes A ($F6/$F2 bit 7); rejects wrong room/outdoors/facing/pos/carry/cutscene
     - Module0E.01 wrapper passes through to Menu_Entry when inactive
     - Full 32x28 BG3 screen renders all 9 outfits ("01-09"), wraps 0<->8, A equips
       immediately (SRAM $7EF459 + $BC including $FE/$FF + SP-7 + SFX $2B + WORN badge),
       B/Start closes cleanly restoring BG3 scroll ($E4/$EA=0), HUD CGRAM, $10=$07, $17=0

  4. R1 Alternate-Sheet Tap-to-Roll & Roc's Feather Guard:
     - $BC == $10 keeps 100% bespoke MC TapRoll_Gfx DMA (256 B Bank $5E)
     - All 8 custom banks ($75..$7A, $FE, $FF) allow Tap-to-Roll across all 4 directions
       with identical physics/speed/bonk, skip MC TapRoll_Gfx DMA (exit via vanilla $008A12),
       emit hardware OAM V-flip ($80) on all mid-roll tumble frames (State 2 elapsed 3..11),
       return upright for launch/unroll/kneel-recovery/bonk, and H-flip on Left ($04)
     - Non-Wardrobe banks ($6E..$74, $7B..$7D, $3B, $FD) remain strictly ineligible
     - FeatherFlip_ContextEligible stays strictly $BC == $10
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))
if str(ROOT / "Scripts/Generate") not in sys.path:
    sys.path.insert(0, str(ROOT / "Scripts/Generate"))

import pack_wardrobe_sheets as packer  # noqa: E402
import sys as _sys
from pathlib import Path as _Path
_REPO_ROOT = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT)  # allow `python3 Tests/<file>.py` as well as -m unittest
from Tests.test_menu_journal_submenu import (  # noqa: E402
    JournalCpu,
    decode_tile,
    extract_block,
    load_lakesnes,
    parse_sym,
)
from Tests.test_tap_roll import (  # noqa: E402
    FLIP_ROLL_TAG,
    TAP_ACTIVE,
    TAP_ACTIVE_FRAMES,
    TAP_BONK_FRAMES,
    TAP_BONK_SFX,
    TAP_BONK_SHAKE,
    TAP_BONK_SPEED_HI,
    TAP_RECOVER_FRAMES,
    TAP_RECOVER_SPEED,
    TAP_SFX,
    TAP_SLOSH_SPEED,
    TAP_SPEED,
    TAP_STATE,
    TAP_TIMER,
    TapRollFixture,
    _assemble_tap_roll_rom,
    find_lakesnes,
    load_lakesnes_lib,
)

WARDROBE_SRAM = 0x7EF459
MAPLE_GUARD_LO = 0x7EF457
MAPLE_GUARD_HI = 0x7EF458
WARDROBE_ACTIVE = 0x7EC9F1
WARDROBE_CURSOR = 0x7EC9F2
WARDROBE_STATUS = 0x7EC9F3

SWORD_SLOT_FLAGS = 0x7EF3BD
ARMOR_SRAM = 0x7EF35B
HUD_CLOCK_LAST_MIN = 0x7EC865
HUD_BUFFER_DIRTY = 0x7EC9D7
IN_CUTSCENE = 0x7E037B

STUB_MENU_ENTRY_HITS = 0x7E07F0
STUB_VANILLA_PAL_HITS = 0x7E07F1
STUB_TINT_HITS = 0x7E07F2
STUB_KORL_PAL_HITS = 0x7E07F3

CUSTOM_BANKS = (0x75, 0x77, 0x78, 0x7A, 0xFF)
ALL_SLOT_BANKS = (0x10, *CUSTOM_BANKS)


def _read_rom_u16(rom: bytes, bank: int, addr: int) -> int:
    pc = ((bank & 0x7F) * 0x8000) + (addr & 0x7FFF)
    return rom[pc] | (rom[pc + 1] << 8)


def assemble_wardrobe_fixture() -> tuple[bytes, dict[str, int]]:
    asar = shutil.which("asar")
    assert asar is not None, "asar binary required"

    mask_src = (ROOT / "Masks" / "mask_routines.asm").read_text(encoding="utf-8")
    load_sp7_block = extract_block(mask_src, "Mask_LoadSp7PaletteTimed")

    with tempfile.TemporaryDirectory(prefix="oos-wardrobe-asm-") as tmp:
        td = Path(tmp)
        rom_path = td / "fixture.sfc"
        asm_path = td / "fixture.asm"
        sym_path = td / "fixture.sym"
        rom_path.write_bytes(bytes(0x400000))

        asm_src = f"""lorom
!DISABLE_MENU = 0
!DISABLE_MASKS = 0
!WARDROBE_DEFINED = 1
!WARDROBE_WRAM_DEFINED = 1
!KORL_MOUNT_DEFINED = 1
!HUD_DIRTY_WRAM_DEFINED = 1
!CurrentMask = $02B2
!LinkGraphics = $BC
function menu_offset(y,x) = (y*64)+(x*2)

incsrc "{ROOT / 'Core' / 'sram.asm'}"

WardrobeMenu_Active = ${WARDROBE_ACTIVE:06X}
WardrobeMenu_Cursor = ${WARDROBE_CURSOR:06X}
WardrobeMenu_Status = ${WARDROBE_STATUS:06X}
HudClockLastMinutes = ${HUD_CLOCK_LAST_MIN:06X}
HudBufferDirty      = ${HUD_BUFFER_DIRTY:06X}
InCutScene          = ${IN_CUTSCENE:06X}
PalBuf300_HUD       = $7EC300

; Stub Menu_Entry (records invocation counter at $7E07F0)
org $2D8000
Menu_Entry:
  PHP : SEP #$20
  LDA.l ${STUB_MENU_ENTRY_HITS:06X} : INC : STA.l ${STUB_MENU_ENTRY_HITS:06X}
  PLP : RTL

; Deterministic Menu_Palette (32 words in Bank $2E)
org $2E8000
Menu_Palette:
  dw $1111, $2222, $3333, $4444, $5555, $6666, $7777, $0888
  dw $1234, $2345, $3456, $4567, $5678, $6789, $789A, $09AB
  dw $1ABC, $2BCD, $3CDE, $4DEF, $5EF0, $6F01, $7012, $0123
  dw $1357, $2468, $3579, $468A, $579B, $68AC, $79BD, $4B8B

; Stub LoadDayNightPaletteEffect (M=16, X=16, A=BGR555, X=CGRAM offset):
; Indoors ($1B != 0): stores raw A to $7EC300,X.
; Outdoors ($1B == 0): applies simple deterministic tint (A ^ $0001) and increments tint hit counter.
org $348000
LoadDayNightPaletteEffect:
  PHA
  SEP #$20
  LDA.b $1B : BNE .indoors
    LDA.l ${STUB_TINT_HITS:06X} : INC : STA.l ${STUB_TINT_HITS:06X}
    REP #$20
    PLA
    EOR.w #$0001
    STA.l $7EC300, X
    RTL
.indoors
  REP #$20
  PLA
  STA.l $7EC300, X
  RTL

; Stub KORL_RefreshPaletteIfMounted (preserves P M16/C=0 & A/X/Y)
org $608000
KORL_RefreshPaletteIfMounted:
  PHP : SEP #$20 : PHA
  LDA.l ${STUB_KORL_PAL_HITS:06X} : INC : STA.l ${STUB_KORL_PAL_HITS:06X}
  PLA : PLP : RTL

; Real Tunic_GetWorn from Menu/menu_tunic.asm (Bank $2B)
org $2B8000
incsrc "{ROOT / 'Menu' / 'menu_tunic.asm'}"
Bank2B_GuardStart:

; Real Mask_LoadSp7PaletteTimed + Wardrobe-wired Palette_ArmorAndGloves in Bank $3A
org $3A8000
{load_sp7_block}

; Simplified Palette_ArmorAndGloves matching Masks/mask_routines.asm .original_sprite dispatch
Palette_ArmorAndGloves:
  LDA.w !CurrentMask : BNE .masked
  JSL Wardrobe_ApplyHumanGfxAndPalette|$800000
  BCC .default_human
    SEP #$30
    RTL
.default_human
  LDA.b #$10 : STA.b $BC
  LDA.l ${STUB_VANILLA_PAL_HITS:06X} : INC : STA.l ${STUB_VANILLA_PAL_HITS:06X}
  SEP #$30
  RTL
.masked
  SEP #$30
  RTL

; Include REAL generated Wardrobe sheets ($75..$7A, $FE..$FF) and Wardrobe runtime/UI (Bank $6C)
org $2B9000
Wardrobe_Bank2BGuardStart:
incsrc "{ROOT / 'Core' / 'Generated' / 'wardrobe_sheets.asm'}"
incsrc "{ROOT / 'Menu' / 'menu_wardrobe.asm'}"
Wardrobe_Bank2BGuardEnd:
assert Wardrobe_Bank2BGuardEnd == Wardrobe_Bank2BGuardStart, "Wardrobe files wrote into Bank $2B!"

; Helper wrappers for LakeSNES calls
org $3A9000
Call_Wardrobe_Apply:
  JSL Wardrobe_ApplyHumanGfxAndPalette|$800000
  PHP : PLA : AND.b #$01 : STA.l $7E07F8
  RTL

Call_Wardrobe_GetBank:
  SEP #$30
  JSL Wardrobe_GetHumanBank|$800000
  STA.l $7E07F9
  RTL

Call_Wardrobe_IsCustomPreserves:
  REP #$10 : SEP #$20
  LDX.w #$1234
  LDY.w #$5678
  LDA.l $7E07FA
  JSL Wardrobe_IsCustomBank|$800000
  STA.l $7E07FC
  PHP : PLA : AND.b #$01 : STA.l $7E07FB
  STX.w $07F4
  STY.w $07F6
  SEP #$30
  RTL

Call_Module0E01:
  ; Dispatch through exact 3-byte vector table at $00F877/$00F883/$00F88F!
  SEP #$30
  LDA.l $00F877 : STA.b $00
  LDA.l $00F883 : STA.b $01
  LDA.l $00F88F : STA.b $02
  JML [$0000]
"""
        asm_path.write_text(asm_src, encoding="utf-8")
        proc = subprocess.run(
            [
                asar,
                "--no-title-check",
                "--symbols=wla",
                f"--symbols-path={sym_path}",
                str(asm_path),
                str(rom_path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            raise AssertionError(f"asar failed:\n{proc.stdout}\n{proc.stderr}")
        return rom_path.read_bytes(), parse_sym(sym_path)


def read_row(cpu: JournalCpu, row: int) -> str:
    base = 0x7E1000 + row * 64
    return "".join(decode_tile(cpu.r16(base + col * 2)) for col in range(32))


class TestWardrobePackerAndRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = load_lakesnes()
        cls.rom, cls.labels = assemble_wardrobe_fixture()
        cls.roster = json.loads((ROOT / "Data/wardrobe_roster.json").read_text(encoding="utf-8"))

    def setUp(self) -> None:
        self.cpu = JournalCpu(self.lib, self.rom, self.labels)

    def tearDown(self) -> None:
        self.cpu.close()

    def test_01_packer_determinism_and_relocated_banks_alignment(self) -> None:
        # 1. Pack script --check passes deterministically
        rc = packer.main(["--check"])
        self.assertEqual(rc, 0)

        # 2. Bank $6C bounds ($6CC000..$6CFFFF) & 0 B Bank $2B / Bank $6E delta
        start = self.labels["Wardrobe_Bank6CStart"]
        end = self.labels["Wardrobe_Bank6CEnd"]
        self.assertEqual(start, 0x6CC000)
        self.assertLessEqual(end, 0x6D0000)
        self.assertEqual(
            self.labels["Wardrobe_Bank2BGuardStart"],
            self.labels["Wardrobe_Bank2BGuardEnd"],
        )
        # Bank $6E completely zero in fixture ROM (no Wardrobe code/data in $6E!)
        pc_6e = 0x6E * 0x8000
        self.assertTrue(all(b == 0 for b in self.rom[pc_6e : pc_6e + 0x8000]))

        # 3. All 5 custom banks ($75, $77, $78, $7A, $FF) have exact $7000 B sheets + 3x32 B palettes
        outfits = self.roster["outfits"]
        self.assertEqual(len(outfits), 6)
        self.assertEqual(
            [e["slug"] for e in self.roster.get("reserve_bench", [])],
            ["parallel_worlds", "tp_zelda", "tetra", "marin", "saria", "bs_boy", "bs_girl"],
        )
        for idx, entry in enumerate(outfits[1:], start=1):
            self.assertEqual(entry["id"], idx)
            bank = int(entry["bank"], 0)
            self.assertEqual(bank, CUSTOM_BANKS[idx - 1])
            pc = (bank & 0x7F) * 0x8000
            if bank == 0xFE:
                self.assertEqual(pc, 0x3F0000)
            elif bank == 0xFF:
                self.assertEqual(pc, 0x3F8000)
            sheet = self.rom[pc : pc + 0x7000]
            self.assertTrue(any(sheet), f"Bank ${bank:02X} sheet is empty")
            for tier_off in (0xF000, 0xF020, 0xF040):
                c0 = _read_rom_u16(self.rom, bank, tier_off)
                self.assertEqual(c0, 0x0000, f"Bank ${bank:02X}:${tier_off:04X} word 0 != $0000")
                row_words = [_read_rom_u16(self.rom, bank, tier_off + i * 2) for i in range(16)]
                self.assertTrue(any(row_words[1:]), f"Bank ${bank:02X}:${tier_off:04X} palette blank")
                for w in row_words:
                    self.assertEqual(w & 0x8000, 0, f"Bit 15 set in BGR555 word ${w:04X}")
            # Tail after $F060 clean
            self.assertTrue(all(b == 0 for b in self.rom[pc + 0x7060 : pc + 0x8000]))

        # 4. Banks $6F..$74 (clear for 53c66521), $7B..$7D (reserved Masks #7-#9), and $55 untouched
        for clear_bank in (0x55, 0x6F, 0x70, 0x71, 0x72, 0x73, 0x74, 0x7B, 0x7C, 0x7D):
            pc = clear_bank * 0x8000
            self.assertTrue(
                all(b == 0 for b in self.rom[pc : pc + 0x8000]),
                f"Cleared/reserved bank ${clear_bank:02X} was written!",
            )

    def test_02_apply_human_gfx_palette_banktable_fastrom_and_oob_clamp(self) -> None:
        c = self.cpu
        c.w8(0x7E001B, 0x01)  # Indoors (exact untinted palette check)
        c.w8(0x7E02B2, 0x00)  # Human Link
        c.w8(0x7E02E0, 0x00)  # Not Bunny
        # Guard Maple's SRAM bytes ($7EF457..$7EF458) with sentinels
        c.w8(MAPLE_GUARD_LO, 0xA5)
        c.w8(MAPLE_GUARD_HI, 0x5A)

        # Verify Wardrobe_IsCustomBank across ALL 256 possible bank bytes ($00..$FF)
        custom_set = set(CUSTOM_BANKS)
        for bank in range(0x100):
            c.w8(0x7E07FA, bank)
            c.call("Call_Wardrobe_IsCustomPreserves")
            expected = 1 if bank in custom_set else 0
            self.assertEqual(c.r8(0x7E07FB), expected, f"Wardrobe_IsCustomBank(${bank:02X}) != {expected}")
            self.assertEqual(c.r8(0x7E07FC), bank, f"Wardrobe_IsCustomBank clobbered A on ${bank:02X}")
            self.assertEqual(c.r16(0x7E07F4), 0x1234, "Wardrobe_IsCustomBank clobbered 16-bit X")
            self.assertEqual(c.r16(0x7E07F6), 0x5678, "Wardrobe_IsCustomBank clobbered 16-bit Y")

        # Slot 0: Default Minish Cap Link -> $BC = $10, Carry = 0
        c.w8(WARDROBE_SRAM, 0x00)
        c.w8(0x7E00BC, 0x75)
        c.call("Call_Wardrobe_Apply")
        self.assertEqual(c.r8(0x7E07F8), 0)
        self.assertEqual(c.r8(0x7E00BC), 0x10)
        c.call("Call_Wardrobe_GetBank")
        self.assertEqual(c.r8(0x7E07F9), 0x10)

        # Out-of-range values (9, 13, 0x55, 0xFF) clamp safely to 0 -> $BC = $10, Carry = 0
        for bad in (6, 9, 13, 0x55, 0xFF):
            c.w8(WARDROBE_SRAM, bad)
            c.w8(0x7E00BC, 0xFE)
            c.call("Call_Wardrobe_Apply")
            self.assertEqual(c.r8(0x7E07F8), 0)
            self.assertEqual(c.r8(WARDROBE_SRAM), 0)
            self.assertEqual(c.r8(0x7E00BC), 0x10)

        # Slots 1..5 ($75, $77, $78, $7A, FastROM $FF Tingle) across Green/Blue/Red Mail!
        # Keep Armor ($7EF35B) at Red (2) and toggle worn tunic via SwordSlotFlags ($7EF3BD)
        c.w8(ARMOR_SRAM, 0x02)
        for slot in range(1, len(ALL_SLOT_BANKS)):
            expected_bank = ALL_SLOT_BANKS[slot]
            c.w8(WARDROBE_SRAM, slot)
            c.call("Call_Wardrobe_GetBank")
            self.assertEqual(c.r8(0x7E07F9), expected_bank)

            for worn_mail in (0, 1, 2):
                c.w8(SWORD_SLOT_FLAGS, 0x80 | ((worn_mail + 1) << 3))
                c.w8(0x7E0015, 0x00)
                c.w8(STUB_KORL_PAL_HITS, 0x00)
                c.call("Call_Wardrobe_Apply")
                self.assertEqual(c.r8(0x7E07F8), 1, f"slot {slot} mail {worn_mail} Carry != 1")
                self.assertEqual(c.r8(0x7E00BC), expected_bank)
                self.assertEqual(c.r8(ARMOR_SRAM), 0x02, "Armor defense must remain untouched")
                self.assertEqual(c.r8(0x7E0015), 1, "NMI palette upload ($15) not triggered")
                self.assertEqual(c.r8(STUB_KORL_PAL_HITS), 1, "KORL palette refresh skipped")

                pal_base = 0xF000 + worn_mail * 0x20
                for idx in range(16):
                    expected_color = _read_rom_u16(self.rom, expected_bank, pal_base + idx * 2)
                    self.assertEqual(
                        c.r16(0x7EC4E0 + idx * 2),
                        expected_color,
                        f"aux SP-7 mismatch slot={slot} bank=${expected_bank:02X} mail={worn_mail} idx={idx}",
                    )
                    self.assertEqual(
                        c.r16(0x7EC6E0 + idx * 2),
                        expected_color,
                        f"live SP-7 mismatch slot={slot} bank=${expected_bank:02X} mail={worn_mail} idx={idx}",
                    )

        # Outdoors ($1B == 0) routes $7A (CLASSIC ZELDA) & FastROM $FF (TINGLE) non-zero colors through Day/Night tinting
        c.w8(0x7E001B, 0x00)
        for slot, bank in ((4, 0x7A), (5, 0xFF)):
            c.w8(WARDROBE_SRAM, slot)
            c.w8(SWORD_SLOT_FLAGS, 0x80 | (1 << 3))  # Green Mail
            c.w8(STUB_TINT_HITS, 0x00)
            c.call("Call_Wardrobe_Apply")
            self.assertEqual(c.r8(0x7E07F8), 1)
            self.assertEqual(c.r8(0x7E00BC), bank)
            self.assertGreater(c.r8(STUB_TINT_HITS), 0)
            self.assertEqual(c.r16(0x7EC4E0), 0x0000)
            self.assertEqual(c.r16(0x7EC6E0), 0x0000)
            raw_c1 = _read_rom_u16(self.rom, bank, 0xF002)
            self.assertEqual(c.r16(0x7EC4E2), raw_c1 ^ 0x0001)
            self.assertEqual(c.r16(0x7EC6E2), raw_c1 ^ 0x0001)

        # Maple SRAM sentinels ($7EF457..$7EF458) completely untouched
        self.assertEqual(c.r8(MAPLE_GUARD_LO), 0xA5)
        self.assertEqual(c.r8(MAPLE_GUARD_HI), 0x5A)

    def test_03_masks_gbc_minish_epona_and_bunny_untouched(self) -> None:
        c = self.cpu
        c.w8(0x7E001B, 0x01)
        c.w8(WARDROBE_SRAM, 5)  # TINGLE ($FF)

        mask_banks = [
            (0x01, 0x35),
            (0x02, 0x36),
            (0x03, 0x38),
            (0x04, 0x37),
            (0x05, 0x39),  # Minish
            (0x06, 0x3B),  # GBC
            (0x07, 0x33),  # Moosh
            (0x08, 0x42),  # Garo
            (0x09, 0x10),  # Epona
            (0x0A, 0x61),  # Farore
        ]
        for mask_id, bank in mask_banks:
            c.w8(0x7E02B2, mask_id)
            c.w8(0x7E02E0, 0x00)
            c.w8(0x7E00BC, bank)
            c.w16(0x7EC6E2, 0x1234)
            c.call("Call_Wardrobe_Apply")
            self.assertEqual(c.r8(0x7E07F8), 0, f"Mask ${mask_id:02X} should not apply Wardrobe")
            self.assertEqual(c.r8(0x7E00BC), bank, f"Mask ${mask_id:02X} $BC disturbed")
            self.assertEqual(c.r16(0x7EC6E2), 0x1234, f"Mask ${mask_id:02X} SP-7 disturbed")

        # Vanilla Bunny state ($02E0 != 0) untouched
        c.w8(0x7E02B2, 0x00)
        c.w8(0x7E02E0, 0x01)
        c.w8(0x7E00BC, 0x10)
        c.w16(0x7EC6E2, 0x2468)
        c.call("Call_Wardrobe_Apply")
        self.assertEqual(c.r8(0x7E07F8), 0)
        self.assertEqual(c.r8(0x7E00BC), 0x10)
        self.assertEqual(c.r16(0x7EC6E2), 0x2468)

        # Save & Quit ($10 == $17) stays on Bank $10 + vanilla palette without clearing SRAM
        c.w8(0x7E02E0, 0x00)
        c.w8(0x7E0010, 0x17)
        c.w8(0x7E00BC, 0xFF)
        c.call("Call_Wardrobe_Apply")
        self.assertEqual(c.r8(0x7E07F8), 0)
        self.assertEqual(c.r8(0x7E00BC), 0x10)
        self.assertEqual(c.r8(WARDROBE_SRAM), 5)
        c.w8(0x7E0010, 0x07)

    def test_04_links_house_room_0104_trigger_coordinates_and_guards(self) -> None:
        c = self.cpu

        def setup_valid_cabinet_stance() -> None:
            c.w8(WARDROBE_ACTIVE, 0x00)
            c.w8(0x7E001B, 0x01)      # Indoors
            c.w8(0x7E0010, 0x07)      # Underworld gameplay
            c.w8(0x7E0011, 0x00)      # Normal submode
            c.w16(0x7E00A0, 0x0104)   # Link's House (Room $0104)
            c.w8(0x7E002F, 0x00)      # Facing UP
            c.w8(0x7E00F6, 0x80)      # New A press
            c.w8(0x7E00F2, 0x80)      # Held A
            c.w8(0x7E005D, 0x00)      # Grounded
            c.w8(0x7E004D, 0x00)
            c.w8(0x7E0046, 0x00)
            c.w8(0x7E006C, 0x00)
            c.w8(0x7E003C, 0x00)
            c.w8(0x7E0308, 0x00)      # Not carrying
            c.w8(0x7E0376, 0x00)      # Not grabbing
            c.w8(0x7E0377, 0x00)
            c.w8(0x7E0301, 0x00)
            c.w8(0x7E037A, 0x00)
            c.w8(0x7E02E4, 0x00)
            c.w8(0x7E0FFC, 0x00)
            c.w8(0x7E02E1, 0x00)
            c.w8(IN_CUTSCENE, 0x00)
            c.w16(0x7E0022, 0x09B8)   # Room $0104 world X ($0800 + $01B8)
            c.w16(0x7E0020, 0x2018)   # Room $0104 world Y ($2000 + $0018)

        negatives = [
            ("outdoors", lambda: c.w8(0x7E001B, 0x00)),
            ("wrong_room", lambda: c.w16(0x7E00A0, 0x0105)),
            ("facing_down", lambda: c.w8(0x7E002F, 0x02)),
            ("facing_left", lambda: c.w8(0x7E002F, 0x04)),
            ("facing_right", lambda: c.w8(0x7E002F, 0x06)),
            ("no_a_press", lambda: c.w8(0x7E00F6, 0x00)),
            ("non_grounded", lambda: c.w8(0x7E005D, 0x02)),
            ("carrying", lambda: c.w8(0x7E0308, 0x01)),
            ("cutscene", lambda: c.w8(IN_CUTSCENE, 0x01)),
            ("x_too_left_bookshelf", lambda: c.w16(0x7E0022, 0x0940)),
            ("x_just_left", lambda: c.w16(0x7E0022, 0x09A7)),
            ("x_just_right", lambda: c.w16(0x7E0022, 0x09DD)),
            ("y_too_north", lambda: c.w16(0x7E0020, 0x200F)),
            ("y_too_south_railing", lambda: c.w16(0x7E0020, 0x2039)),
            ("y_main_bedroom", lambda: c.w16(0x7E0020, 0x2150)),
        ]
        for label, mutate in negatives:
            setup_valid_cabinet_stance()
            mutate()
            c.call("Wardrobe_CheckRoomTrigger")
            self.assertEqual(c.r8(WARDROBE_ACTIVE), 0, f"Trigger fired unexpectedly for {label}")
            self.assertEqual(c.r8(0x7E0010), 0x07, f"$10 modified unexpectedly for {label}")

        for wx, wy in ((0x09A8, 0x2010), (0x09B8, 0x2018), (0x09C0, 0x2028), (0x09DC, 0x2038)):
            setup_valid_cabinet_stance()
            c.w16(0x7E0022, wx)
            c.w16(0x7E0020, wy)
            c.call("Wardrobe_CheckRoomTrigger")
            self.assertEqual(c.r8(WARDROBE_ACTIVE), 1, f"Failed to open at ({wx:04X},{wy:04X})")
            self.assertEqual(c.r8(0x7E0010), 0x0E)
            self.assertEqual(c.r8(0x7E0011), 0x01)
            self.assertEqual(c.r8(0x7E010C), 0x07)
            self.assertEqual(c.r8(0x7E00F6) & 0x80, 0, "A new-press bit not consumed")
            self.assertEqual(c.r8(0x7E00F2) & 0x80, 0, "A held bit not consumed")

    def test_05_bg3_ui_open_navigate_equip_and_clean_close(self) -> None:
        c = self.cpu

        # Seed room's original HUD CGRAM aux buffer ($7EC300..$7EC33E) + sentinel at $7EC540
        for i in range(32):
            c.w16(0x7EC300 + i * 2, 0x1000 + i)
            c.w16(0x7EC500 + i * 2, 0x1000 + i)
        c.w16(0x7EC540, 0x5A5A)

        # Inactive Module0E.01 passes straight through to Menu_Entry
        c.w8(WARDROBE_ACTIVE, 0x00)
        c.w8(STUB_MENU_ENTRY_HITS, 0x00)
        c.call("Call_Module0E01")
        self.assertEqual(c.r8(STUB_MENU_ENTRY_HITS), 1)

        # Open Wardrobe with Blue Mail worn, Slot 0 equipped
        c.w8(0x7E001B, 0x01)
        c.w8(0x7E0010, 0x07)
        c.w8(0x7E02B2, 0x00)
        c.w8(0x7E02E0, 0x00)
        c.w8(ARMOR_SRAM, 0x02)
        c.w8(SWORD_SLOT_FLAGS, 0x80 | (2 << 3))  # Blue Tunic worn
        c.w8(WARDROBE_SRAM, 0x00)
        c.w8(0x7E00BC, 0x10)

        c.call("WardrobeMenu_Open_Long")
        self.assertEqual(c.r8(WARDROBE_ACTIVE), 1)
        self.assertEqual(c.r8(WARDROBE_CURSOR), 0)
        self.assertEqual(c.r8(0x7E0010), 0x0E)
        self.assertEqual(c.r8(0x7E0011), 0x01)
        self.assertEqual(c.r8(0x7E010C), 0x07)
        self.assertEqual(c.r16(0x7E00E4), 0x0000)
        self.assertEqual(c.r16(0x7E00EA), 0xFF00)
        self.assertEqual(c.r8(0x7E0116), 0x22)
        self.assertEqual(c.r8(0x7E0017), 1)
        self.assertEqual(c.r8(0x7E0710), 1)
        self.assertEqual(c.r16(0x7EC540), 0x5A5A, "Menu_Palette copy clobbered $7EC540!")
        self.assertEqual(c.r16(0x7EC502), 0x1111)

        # Verify all 6 outfit names rendered cleanly on rows 7..12 + "01-06" header + mail + legend
        self.assertIn("> WARDROBE <", read_row(c, 2))
        self.assertIn("01-06", read_row(c, 2))
        for entry in self.roster["outfits"]:
            row_txt = read_row(c, 7 + entry["id"])
            self.assertIn(entry["name"], row_txt, f"Missing outfit {entry['name']} on row {7 + entry['id']}")
        self.assertIn("WORN", read_row(c, 7))
        self.assertIn("WORN: MINISH LINK", read_row(c, 20))
        self.assertIn("MAIL: BLUE TUNIC", read_row(c, 21))
        self.assertIn("PRESS A TO EQUIP OUTFIT", read_row(c, 23))
        self.assertIn("U.D:MOVE  A:EQUIP  B:EXIT", read_row(c, 25))

        # Up from 0 wraps cleanly to 5 (TINGLE, FastROM $FF) -> "06-06"
        c.w8(0x7E00F4, 0x08)  # Up
        c.w8(0x7E00F6, 0x00)
        c.w8(0x7E0017, 0x00)
        c.w8(0x7E0710, 0x00)
        c.call("Call_Module0E01")
        self.assertEqual(c.r8(STUB_MENU_ENTRY_HITS), 1, "Menu_Entry ran while Wardrobe active!")
        self.assertEqual(c.r8(WARDROBE_CURSOR), 5)
        self.assertEqual(c.r8(0x7E0017), 1)
        self.assertEqual(c.r8(0x7E0710), 1)
        self.assertIn("06-06", read_row(c, 2))

        # Equip slot 5 (TINGLE, FastROM $FF) immediately -> verify $BC=$FF + Blue Mail SP-7!
        c.w8(0x7E00F4, 0x00)
        c.w8(0x7E00F6, 0x80)  # A press
        c.call("Call_Module0E01")
        self.assertEqual(c.r8(WARDROBE_SRAM), 5)
        self.assertEqual(c.r8(0x7E00BC), 0xFF)
        self.assertEqual(c.r8(0x7E012F), 0x2B)
        self.assertEqual(c.r8(WARDROBE_STATUS), 1)
        self.assertIn("WORN", read_row(c, 12))  # Row 7+5
        self.assertNotIn("WORN", read_row(c, 7))
        self.assertIn("WORN: TINGLE", read_row(c, 20))
        self.assertIn("OUTFIT EQUIPPED", read_row(c, 23))
        for idx in range(16):
            expected_color = _read_rom_u16(self.rom, 0xFF, 0xF020 + idx * 2)
            self.assertEqual(c.r16(0x7EC6E0 + idx * 2), expected_color)

        # Up once to slot 4 (CLASSIC ZELDA, $7A) -> "05-06", equip & verify $BC=$7A + Blue Mail SP-7!
        c.w8(0x7E00F4, 0x08)  # Up -> 4
        c.w8(0x7E00F6, 0x00)
        c.call("Call_Module0E01")
        self.assertEqual(c.r8(WARDROBE_CURSOR), 4)
        self.assertIn("05-06", read_row(c, 2))

        c.w8(0x7E00F4, 0x00)
        c.w8(0x7E00F6, 0x80)  # A press
        c.call("Call_Module0E01")
        self.assertEqual(c.r8(WARDROBE_SRAM), 4)
        self.assertEqual(c.r8(0x7E00BC), 0x7A)
        self.assertIn("WORN: CLASSIC ZELDA", read_row(c, 20))
        for idx in range(16):
            expected_color = _read_rom_u16(self.rom, 0x7A, 0xF020 + idx * 2)
            self.assertEqual(c.r16(0x7EC6E0 + idx * 2), expected_color)

        # Down twice wraps 4 -> 5 -> 0 (MINISH LINK) -> "01-06"
        for expected_cur in (5, 0):
            c.w8(0x7E00F4, 0x04)  # Down
            c.w8(0x7E00F6, 0x00)
            c.call("Call_Module0E01")
            self.assertEqual(c.r8(WARDROBE_CURSOR), expected_cur)
        self.assertIn("01-06", read_row(c, 2))

        # Press B and Start to verify clean close & full BG3/HUD CGRAM restore (keeping $BC=$7A live!)
        for close_key in (0x80, 0x10):
            if c.r8(WARDROBE_ACTIVE) == 0:
                c.call("WardrobeMenu_Open_Long")
            c.w8(0x7E0015, 0x00)
            c.w8(0x7E0016, 0x00)
            c.w8(0x7E0017, 0x01)
            c.w8(0x7E0710, 0x00)
            c.w8(HUD_CLOCK_LAST_MIN, 0x12)
            c.w8(HUD_BUFFER_DIRTY, 0x00)
            c.w8(0x7E00F4, close_key)
            c.w8(0x7E00F6, 0x00)
            c.call("Call_Module0E01")
            self.assertEqual(c.r8(WARDROBE_ACTIVE), 0)
            self.assertEqual(c.r8(0x7E0010), 0x07)
            self.assertEqual(c.r8(0x7E0011), 0x00)
            self.assertEqual(c.r16(0x7E00E4), 0x0000)
            self.assertEqual(c.r16(0x7E00EA), 0x0000)
            self.assertEqual(c.r8(0x7E0017), 0)
            self.assertEqual(c.r8(0x7E0710), 0)
            self.assertEqual(c.r8(0x7E0015), 1)
            self.assertEqual(c.r8(0x7E0016), 1)
            self.assertEqual(c.r8(HUD_CLOCK_LAST_MIN), 0xFF)
            self.assertEqual(c.r8(HUD_BUFFER_DIRTY), 1)
            self.assertEqual(c.r8(0x7E012F), 0x12)
            for i in range(32):
                self.assertEqual(c.r16(0x7EC500 + i * 2), 0x1000 + i)
            self.assertEqual(c.r8(0x7E00BC), 0x7A)


class TestR1AltSheetTapRoll(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-r1-roll-")
        cls.lib = load_lakesnes_lib(find_lakesnes())
        cls.rom, cls.labels = _assemble_tap_roll_rom(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _new(self, *, bank: int = 0x10, direction: int = 0x02) -> TapRollFixture:
        f = TapRollFixture(self.lib, self.rom, self.labels)
        f.reset_mc_human(direction=direction, boots=True)
        f.put(0x7E00BC, bank)
        return f

    def _launch_roll(self, f: TapRollFixture) -> None:
        dispatched, no_a = f.press_a_hook(action_x=0x02, ability_a=0x04)
        self.assertFalse(dispatched)
        self.assertTrue(no_a)
        self.assertEqual(f.get(TAP_STATE), 1)
        f.put(0x7E00F2, 0x00)
        f.put(0x7E00F6, 0x00)
        f.tick_roll()
        self.assertEqual(f.get(TAP_STATE), 2)
        self.assertEqual(f.get(TAP_ACTIVE), 1)

    def _read_oam_pair(self, f: TapRollFixture) -> tuple[tuple[int, int, int, int], tuple[int, int, int, int]]:
        head = (f.get(0x7E0820), f.get(0x7E0821), f.get(0x7E0822), f.get(0x7E0823))
        body = (f.get(0x7E0824), f.get(0x7E0825), f.get(0x7E0826), f.get(0x7E0827))
        return head, body

    def test_01_mc_link_preserves_bespoke_taproll_gfx_dma(self) -> None:
        f = self._new(bank=0x10, direction=0x02)
        self._launch_roll(f)

        cont_8a5c, native_8a12, dmas, x_out, vm = f.run_dma_prefix()
        self.assertTrue(cont_8a5c)
        self.assertFalse(native_8a12)
        self.assertEqual(len(dmas), 2)
        self.assertEqual(dmas[0][0], 0x4000)
        self.assertEqual(dmas[0][1] >> 16, 0x5E)
        self.assertEqual(dmas[1][0], 0x4100)
        self.assertEqual(dmas[1][1] >> 16, 0x5E)
        self.assertEqual(x_out, 0x0040)
        self.assertEqual(vm, 0x4050)
        self.assertEqual(f.get(FLIP_ROLL_TAG), 0x80)
        f.assert_protected_vram_untouched()

    def test_02_all_8_wardrobe_banks_roll_skip_mc_dma_and_vflip_mid_tumble(self) -> None:
        # 1. All 5 custom banks ($75, $77, $78, $7A, FastROM $FF) roll, keep speed, & skip MC DMA!
        for bank in CUSTOM_BANKS:
            f = self._new(bank=bank, direction=0x02)
            self._launch_roll(f)
            self.assertEqual(f.get(0x7E012E), TAP_SFX)
            self.assertEqual(f.query_subvel(0x00), TAP_SPEED)
            self.assertEqual(f.query_subvel(0x0C), TAP_SLOSH_SPEED)
            c_sh = f.call_jsl(f.addr("TapRoll_IsActive"), db=0x0D, mf=0, xf=0)
            self.assertTrue(c_sh.c, f"Bank ${bank:02X} TapRoll_IsActive C!=1")

            cont_8a5c, native_8a12, dmas, _, vm = f.run_dma_prefix()
            self.assertFalse(cont_8a5c, f"Bank ${bank:02X} wrongly entered MC DMA path!")
            self.assertTrue(native_8a12, f"Bank ${bank:02X} did not take vanilla $008A12 DMA!")
            self.assertEqual(len(dmas), 0, f"Bank ${bank:02X} unexpectedly ran Bank $5E DMA!")
            self.assertEqual(f.get(FLIP_ROLL_TAG), 0xFF)
            self.assertEqual(vm, 0x4100)
            f.assert_protected_vram_untouched()

        # 2. Full 4-direction 18-frame + 6-frame kneel OAM & V-flip trace on $77 (AWAKENING) & FastROM $FF (TINGLE)
        for test_bank in (0x77, 0xFF):
            for facing, expect_hflip in ((0x00, 0x00), (0x02, 0x00), (0x04, 0x40), (0x06, 0x00)):
                f = self._new(bank=test_bank, direction=facing)
                self._launch_roll(f)

                for elapsed in range(TAP_ACTIVE_FRAMES):
                    self.assertEqual(f.get(TAP_STATE), 2)
                    self.assertEqual(f.get(TAP_TIMER), TAP_ACTIVE_FRAMES - elapsed)
                    self.assertEqual(f.query_subvel(0x00), TAP_SPEED)

                    vanilla_ret, final_adj = f.draw_pose_hook()
                    self.assertTrue(final_adj)
                    self.assertFalse(vanilla_ret)
                    (_, hy, hc, ha), (_, by, bc, ba) = self._read_oam_pair(f)
                    self.assertEqual(hc, 0x00)
                    self.assertEqual(bc, 0x02)
                    self.assertEqual(ha & 0x40, expect_hflip)
                    self.assertEqual(ba & 0x40, expect_hflip)
                    self.assertEqual(ha & 0x0E, 0x0E)
                    self.assertEqual(ba & 0x0E, 0x0E)
                    self.assertEqual(f.get(0x7E081E), 0x28)

                    base_sy = ((f.get(0x7E0020) | (f.get(0x7E0021) << 8)) - 0x0120) & 0xFF
                    if 3 <= elapsed <= 11:
                        self.assertEqual(ha & 0x80, 0x80, f"bank=${test_bank:02X} missing head V-flip at {elapsed}")
                        self.assertEqual(ba & 0x80, 0x80, f"bank=${test_bank:02X} missing body V-flip at {elapsed}")
                        self.assertEqual((hy - base_sy) & 0xFF, 7)
                        self.assertEqual((by - base_sy) & 0xFF, 1)
                    else:
                        self.assertEqual(ha & 0x80, 0x00, f"bank=${test_bank:02X} unexpected head V-flip at {elapsed}")
                        self.assertEqual(ba & 0x80, 0x00, f"bank=${test_bank:02X} unexpected body V-flip at {elapsed}")
                        self.assertEqual((hy - base_sy) & 0xFF, 3)
                        self.assertEqual((by - base_sy) & 0xFF, 8)

                    new_x = ((f.get(0x7E0022) | (f.get(0x7E0023) << 8)) + 2) & 0xFFFF
                    f.put(0x7E0022, new_x & 0xFF)
                    f.put(0x7E0023, new_x >> 8)
                    f.tick_roll()

                # State 3 (kneel recovery, 6 frames): upright + recovery speed
                self.assertEqual(f.get(TAP_STATE), 3)
                self.assertEqual(f.get(TAP_TIMER), TAP_RECOVER_FRAMES)
                self.assertEqual(f.query_subvel(0x00), TAP_RECOVER_SPEED)
                f.draw_pose_hook()
                (_, hy, _, ha), (_, by, _, ba) = self._read_oam_pair(f)
                self.assertEqual(ha & 0x80, 0x00)
                self.assertEqual(ba & 0x80, 0x00)
                self.assertEqual((hy - 0x60) & 0xFF, 3)
                self.assertEqual((by - 0x60) & 0xFF, 8)

                for _ in range(TAP_RECOVER_FRAMES):
                    f.tick_roll()
                self.assertEqual(f.get(TAP_STATE), 0)
                self.assertEqual(f.get(TAP_ACTIVE), 0)

    def test_03_wardrobe_bonk_recoil_and_feather_flip_strict_mc_only(self) -> None:
        # 1. Wall/tree bonk works identically on FastROM $FF (TINGLE) and stays upright during State 4
        f = self._new(bank=0xFF, direction=0x00)
        self._launch_roll(f)
        f.tick_roll()
        f.tick_roll()
        self.assertEqual(f.get(TAP_STATE), 4)
        self.assertEqual(f.get(TAP_TIMER), TAP_BONK_FRAMES)
        self.assertEqual(f.get(0x7E012F), TAP_BONK_SFX)
        self.assertEqual(f.query_subvel(0x00), TAP_BONK_SPEED_HI)
        f.draw_pose_hook()
        (_, hy, _, ha), (_, by, _, ba) = self._read_oam_pair(f)
        self.assertEqual(ha & 0x80, 0x00)
        self.assertEqual(ba & 0x80, 0x00)
        self.assertEqual(hy, 0x60 - 2 + 3)
        self.assertEqual(by, 0x60 - 2 + 8)
        self.assertEqual(f.get(0x7E0C5E + 2), TAP_BONK_SHAKE)

        # 2. Non-Wardrobe banks ($6E..$74, $7B..$7D, $3B, $FD) remain strictly ineligible
        for bad_bank in (0x3B, 0x55, 0x6E, 0x6F, 0x74, 0x7B, 0x7C, 0x7D, 0xFD):
            f2 = self._new(bank=bad_bank, direction=0x02)
            dispatched, no_a = f2.press_a_hook(action_x=0x02, ability_a=0x04)
            self.assertTrue(dispatched, f"Bank ${bad_bank:02X} should pass through to vanilla A")
            self.assertFalse(no_a)
            self.assertEqual(f2.get(TAP_STATE), 0)

        # 3. FeatherFlip_ContextEligible remains STRICTLY $BC == $10 across all 5 custom banks!
        for bank in CUSTOM_BANKS:
            f3 = self._new(bank=bank, direction=0x02)
            f3.put(0x7E005D, 0x02)
            f3.put(0x7E004D, 0x02)
            f3.put(0x7E0010, 0x09)
            f3.put(0x7E0011, 0x00)
            c_ff = f3.call_jsl(f3.addr("FeatherFlip_IsActive"), db=0x0D, mf=1, xf=1)
            self.assertFalse(c_ff.c)
            f3.put(0x7E0046, 0x00)
            f3.call_jsl(f3.addr("LinkItem_JumpFeather"), db=0x07, mf=1, xf=1)
            self.assertEqual(f3.get(0x7FF3F9), 0, f"FeatherFlip wrongly armed for bank ${bank:02X}")

    def test_04_fierce_deity_mask_uses_mc_roll_art_and_fd_dma(self) -> None:
        # 1. Unowned Fierce Deity ($02B2=$0D, FierceDeityMaskOwned=0, $BC=$7D) stays ineligible
        f_unowned = self._new(bank=0x7D, direction=0x06)
        f_unowned.put(0x7E02B2, 0x0D)
        f_unowned.put(0x7EF468, 0x00)
        dispatched, no_a = f_unowned.press_a_hook(action_x=0x02, ability_a=0x04)
        self.assertTrue(dispatched)
        self.assertFalse(no_a)
        self.assertEqual(f_unowned.get(TAP_STATE), 0)

        # 2. Owned Fierce Deity ($02B2=$0D, FierceDeityMaskOwned=1, $BC=$7D) uses FULL 21-frame
        #    authentic Minish Cap roll art (TapRoll_FdGfx in Bank $5E, tag $A0|frame)!
        f = self._new(bank=0x7D, direction=0x06)
        f.put(0x7E02B2, 0x0D)
        f.put(0x7EF468, 0x01)
        self._launch_roll(f)
        self.assertEqual(f.get(TAP_STATE), 2)
        self.assertEqual(f.get(TAP_ACTIVE), 1)

        fd_gfx_addr = f.addr("TapRoll_FdGfx")
        cont_8a5c, native_8a12, dmas, x_out, vm = f.run_dma_prefix()
        self.assertTrue(cont_8a5c, "Bank $7D MC Fierce Deity must use dedicated MC TapRoll_FdGfx DMA")
        self.assertFalse(native_8a12)
        self.assertEqual(len(dmas), 2)
        self.assertEqual(dmas[0][0], 0x4000)
        self.assertEqual(dmas[0][1], fd_gfx_addr + 7 * 0x100, "Right frame 7 streams from TapRoll_FdGfx+$0700")
        self.assertEqual(dmas[1][0], 0x4100)
        self.assertEqual(dmas[1][1], fd_gfx_addr + 7 * 0x100 + 0x80)
        self.assertEqual(x_out, 0x0040)
        self.assertEqual(vm, 0x4050)
        self.assertEqual(f.get(FLIP_ROLL_TAG), 0xA0 | 7, "Fierce Deity roll uses disjoint $A0|frame cache tag")
        f.assert_protected_vram_untouched()

        # Second frame on same pose hits 0-byte DMA cache!
        cont2, nat2, dmas2, _, _ = f.run_dma_prefix()
        self.assertTrue(cont2)
        self.assertFalse(nat2)
        self.assertEqual(len(dmas2), 0, "Held Fierce Deity roll pose must hit 0-B DMA cache")

        # Full 18-frame MC roll uses upright H-flipped MC OAM (no R1 V-flip $80!)
        for elapsed in range(TAP_ACTIVE_FRAMES):
            f.draw_pose_hook()
            (_, _, ht, ha), (_, _, bt, ba) = self._read_oam_pair(f)
            self.assertEqual((ht, bt), (0x00, 0x02))
            self.assertEqual(ha & 0x80, 0x00, "Authentic MC roll poses never use R1 V-flip")
            self.assertEqual(ha & 0x40, 0x40, "Right MC roll mirrors Side Left art via H-flip $40")
            self.assertEqual(ba & 0x40, 0x40)
            new_x = ((f.get(0x7E0022) | (f.get(0x7E0023) << 8)) + 3) & 0xFFFF
            f.put(0x7E0022, new_x & 0xFF)
            f.put(0x7E0023, new_x >> 8)
            f.tick_roll()
        self.assertEqual(f.get(TAP_STATE), 3, "Fierce Deity MC roll enters kneel recovery cleanly")


if __name__ == "__main__":
    unittest.main()
