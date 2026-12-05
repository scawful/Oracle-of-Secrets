#!/usr/bin/env python3
"""Compiled 65816 CPU & ROM-patch verification for MECH-06 (Greatblade, Byrna, Shields).

Covers:
1. Items/heavy_sword.asm:
   - Bank $2B trampolines to Bank $6A ($6A8000..$6A9000), saving Bank $2B headroom.
   - HeavySword_GrantBroken ABI/DP/DBR/16-bit A/X/Y preservation & SwordSlots_Sync.
   - HeavySword_Reforge ABI/DP/DBR/16-bit A/X/Y + DP $00-$07/$C8-$CD preservation across
     SwordSlots_ExitReload (DecompressSwordGraphics / Palettes_Load_Sword).
   - HeavySword_LupoGoronTalk OW $5E north-peak (SprYH < 7) rescue gate + non-downgrade
     even under non-WRAM DBR / non-zero DP.
   - HeavySword_SmithState0Hook ($06:B404) double gate: beach rescue ($7EF3C9 & $20) AND
     D6 Goron Mines clear (Crystals $7EF37A & $01).
2. Items/byrna.asm:
   - Bank $09/$08 Item $18 receipt assertions ($09:8518 -> ByrnaOwned $F3AC, $08:C30D ->
     !BYRNA_RECEIPT_MSG $0079, GFX/pal/val preimages).
   - Compiled 65816 execution of Byrna_IsSelected (DBR-independent) & LinkItem_RestoredByrna.
3. Static contract for Hylian Shield + DW GBC Shield Trilogy runtime wiring.
"""

from __future__ import annotations

import ctypes as C
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))
from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SRAM_ASM = ROOT / "Core" / "sram.asm"
SYMBOLS_ASM = ROOT / "Core" / "symbols.asm"
SWORD_SLOTS_ASM = ROOT / "Menu" / "menu_sword_slots.asm"
HEAVY_SWORD_ASM = ROOT / "Items" / "heavy_sword.asm"
BYRNA_ASM = ROOT / "Items" / "byrna.asm"
MIRROR_SHIELD_ASM = ROOT / "Items" / "mirror_shield_palette.asm"

# Vanilla LoROM preimages required by Items/heavy_sword.asm
HEAVY_PREIMAGES = {
    0x079C7D: bytes([0xAF, 0x59, 0xF3, 0x7E]),
    0x079D21: bytes([0xBD, 0xBF, 0x9C, 0x85, 0x3D]),
    0x06F18B: bytes([0xAF, 0x5A, 0xF3, 0x7E]),
    0x0596CB: bytes([0xAF, 0x5A, 0xF3, 0x7E]),
    0x078020: bytes([0x6B]),
    0x078102: bytes([0xA5, 0x5D, 0x0A, 0xAA]),
    0x07A879: bytes([0x64, 0x67, 0x22, 0x45, 0xE2, 0x07]),
    0x07A882: bytes([0xA9, 0x03, 0x85, 0x5D]),
    0x07A8CA: bytes([0xA9, 0x00, 0x85, 0x5D]),
    0x06B404: bytes([0xAF, 0xC9, 0xF3, 0x7E, 0x29, 0x20, 0xF0, 0x11]),
}

# Preimages required by Items/byrna.asm
BYRNA_PREIMAGES = {
    0x09841C: bytes([0x07]),
    0x0984B4: bytes([0x02]),
    0x098518: bytes([0x51, 0xF3]),
    0x098598: bytes([0x01]),
    0x08C30D: bytes([0x79, 0x00]),
}

SRAM_SWORD = 0x7EF359
SRAM_CRYSTALS = 0x7EF37A
SRAM_BYRNA_OWNED = 0x7EF3AC
SRAM_CUSTOM_RODS = 0x7EF351
SRAM_SWORD_STORY = 0x7EF3BC
SRAM_SWORD_FLAGS = 0x7EF3BD
SRAM_ABYSS_FLAGS = 0x7EF3C9
SRAM_REDROCK_FLAGS = 0x7EF449  # bit1 = Biggoron's Summit Ore (decisions.org 2026-12-05)


def snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + ((addr & 0xFFFF) - 0x8000)


class Mech06Cpu:
    def __init__(self, lib: C.CDLL, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, tuple[str, int]] = {}
        self.bad_writes: list[tuple[int, int]] = []
        self.calls: list[str] = []

        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(
            lambda _, a: self._read(a)
        )
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(
            lambda _, a, v: self._write(a, v)
        )
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self._ptr = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self._ptr.contents
        self.clear_ram()

    def close(self) -> None:
        if self._ptr:
            self.lib.cpu_free(self._ptr)
            self._ptr = None

    def clear_ram(self) -> None:
        self.ram[:] = b"\x00" * len(self.ram)
        self.bad_writes.clear()
        self.calls.clear()

    def sym(self, name: str) -> int:
        if f"Oracle_{name}" in self.labels:
            return self.labels[f"Oracle_{name}"]
        return self.labels[name]

    def _ram_offset(self, addr: int) -> int | None:
        bank = (addr >> 16) & 0xFF
        off = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return ((bank - 0x7E) << 16) | off
        if (bank & 0x7F) < 0x40 and off < 0x2000:
            return off
        return None

    def _read(self, addr: int) -> int:
        if addr in self.stubs:
            name, opcode = self.stubs[addr]
            self.calls.append(name)
            return opcode
        off = self._ram_offset(addr)
        if off is not None:
            return self.ram[off]
        if addr & 0x8000:
            pc = snes_to_pc(addr)
            return self.rom[pc] if pc < len(self.rom) else 0xFF
        return 0x00

    def _write(self, addr: int, val: int) -> None:
        off = self._ram_offset(addr)
        if off is None:
            self.bad_writes.append((addr, val))
            return
        self.ram[off] = val & 0xFF

    def get(self, addr: int) -> int:
        off = self._ram_offset(addr)
        assert off is not None, f"Non-WRAM read ${addr:06X}"
        return self.ram[off]

    def get16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def put(self, addr: int, val: int) -> None:
        off = self._ram_offset(addr)
        assert off is not None, f"Non-WRAM write ${addr:06X}"
        self.ram[off] = val & 0xFF

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def add_stub(self, addr: int, name: str, opcode: int = 0x6B) -> None:
        self.stubs[addr] = (name, opcode)

    def run_call(
        self,
        addr: int,
        *,
        long_call: bool = True,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int = 0x00,
        dp: int = 0x0000,
        m8: bool = True,
        x8: bool = True,
        carry: bool = False,
        sentinel_pc: int = 0x7F00,
        stop_at: set[int] | None = None,
        limit: int = 20000,
    ) -> int:
        c = self.cpu
        for flag in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped",
                     "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(c, flag, False)
        c.c = carry
        c.mf = m8
        c.xf = x8
        c.db = db & 0xFF
        c.dp = dp & 0xFFFF
        c.a = a & 0xFFFF
        c.x = (x & 0xFF) if x8 else (x & 0xFFFF)
        c.y = (y & 0xFF) if x8 else (y & 0xFFFF)
        c.sp = 0x01FF
        c.k = (addr >> 16) & 0xFF
        c.pc = addr & 0xFFFF
        if long_call:
            self.put(0x01FF, (addr >> 16) & 0xFF)
            self.put(0x01FE, ((sentinel_pc - 1) >> 8) & 0xFF)
            self.put(0x01FD, (sentinel_pc - 1) & 0xFF)
            c.sp = 0x01FC
        else:
            self.put(0x01FF, ((sentinel_pc - 1) >> 8) & 0xFF)
            self.put(0x01FE, (sentinel_pc - 1) & 0xFF)
            c.sp = 0x01FD

        ret_target = (addr & 0xFF0000) | sentinel_pc
        stop_addrs = set(stop_at or ())
        for _ in range(limit):
            pc24 = (c.k << 16) | c.pc
            if pc24 == ret_target or pc24 in stop_addrs:
                assert not self.bad_writes, f"Unexpected non-WRAM writes: {self.bad_writes}"
                return pc24
            self.lib.cpu_runOpcode(self.p if hasattr(self, "p") else self._ptr)
        raise AssertionError(f"Execution exceeded {limit} cycles at ${(c.k << 16) | c.pc:06X}")


def _assemble_fixture(asm_text: str, preimages: dict[int, bytes]) -> tuple[bytes, dict[str, int]]:
    with tempfile.TemporaryDirectory(prefix="oos-mech06-") as td:
        tmp = Path(td)
        rom_path = tmp / "fixture.sfc"
        asm_path = tmp / "fixture.asm"
        image = bytearray(b"\xFF" * 0x400000)
        for snes_addr, raw in preimages.items():
            pc = snes_to_pc(snes_addr)
            image[pc : pc + len(raw)] = raw
        rom_path.write_bytes(image)
        asm_path.write_text(asm_text, encoding="utf-8")

        proc = subprocess.run(
            [
                "asar",
                "--no-title-check",
                "--fix-checksum=off",
                "--symbols=wla",
                f"-I{ROOT.as_posix()}",
                str(asm_path),
                str(rom_path),
            ],
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        sym_text = rom_path.with_suffix(".sym").read_text(encoding="utf-8")
        labels = {
            m[3]: int(m[1] + m[2], 16)
            for m in re.finditer(r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$", sym_text)
        }
        return rom_path.read_bytes(), labels


class TestMech06GreatbladeCompiled(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = load_lakesnes_lib()
        asm = f"""
lorom
!DISABLE_ITEMS = 0
!ENABLE_HORSE_FORM = 1
!ENABLE_HORSE_PARK_ANYWHERE = 1
!HEAVY_SWORD_HURRICANE = 1
!SwordSlot_HeavyOwned    = $01
!SwordSlot_HeavyEquipped = $02
!SwordSlot_HeavyReforged = $04
!SwordSlot_Initialized   = $80
!SwordSlot_TunicMask     = $38

incsrc "{SRAM_ASM.as_posix()}"
incsrc "{SYMBOLS_ASM.as_posix()}"

Link_ReceiveItem = $0799AD

; Stub Tunic_SetWorn in Bank $2B inside namespace Oracle (reached via JMP from Menu/menu_sword_slots.asm)
org $2B8000
namespace Oracle
Tunic_SetWorn:
  RTL

; Record solicited message calls at $05E1A7 (Core/symbols.asm Sprite_ShowSolicitedMessage)
; into $7E0480 (id16) / $7E0482 (count) and return Carry from $7E0484 bit 0.
pushpc
org $05E1A7
  STA.l $7E0480
  TYA : STA.l $7E0481
  LDA.l $7E0482 : INC A : STA.l $7E0482
  LDA.l $7E0484 : LSR A
  RTL

; Sprite_PlayerCantPassThrough ($1EF4F3): count calls at $7E048A (Biggoron voice).
org $1EF4F3
  LDA.l $7E048A : INC A : STA.l $7E048A
  RTL

; Record the item receipt and apply the vanilla Titan's Mitt inventory value.
org $0799AD
  TYA : STA.l $7E0488
  LDA.l $7E0489 : INC A : STA.l $7E0489
  LDA.b #$02 : STA.l Gloves
  RTL

; Intentionally clobber DP $00-$07, $C8-$CD and DBR inside graphics/palette reload
; ($00D2C8 / $1BED03 from Menu/menu_sword_slots.asm) to prove preservation.
org $00D2C8
  PHB
  LDA.b #$22 : PHA : PLB
  REP #$20
  LDA.w #$DEAD : STA.b $00 : STA.b $02 : STA.b $04 : STA.b $06
  LDA.w #$BEEF : STA.b $C8 : STA.b $CA : STA.b $CC
  SEP #$30
  LDA.l $7E0486 : INC A : STA.l $7E0486
  PLB
  RTL

org $1BED03
  REP #$20
  LDA.w #$CAFE : STA.b $00 : STA.b $02
  SEP #$30
  LDA.l $7E0487 : INC A : STA.l $7E0487
  RTL
pullpc

incsrc "{SWORD_SLOTS_ASM.as_posix()}"
incsrc "{HEAVY_SWORD_ASM.as_posix()}"
namespace off
Bank2B_EndMarker:
"""
        cls.rom, cls.labels = _assemble_fixture(asm, HEAVY_PREIMAGES)

    def _sym(self, name: str) -> int:
        if f"Oracle_{name}" in self.labels:
            return self.labels[f"Oracle_{name}"]
        return self.labels[name]

    def _read1(self, snes_addr: int) -> int:
        return self.rom[snes_to_pc(snes_addr)]

    def _read2(self, snes_addr: int) -> int:
        pc = snes_to_pc(snes_addr)
        return self.rom[pc] | (self.rom[pc + 1] << 8)

    def test_bank2b_trampolines_and_bank6a_bounds(self) -> None:
        grant = self._sym("HeavySword_GrantBroken")
        grant_6a = self._sym("HeavySword_GrantBroken_Bank6A")
        reforge = self._sym("HeavySword_Reforge")
        reforge_6a = self._sym("HeavySword_Reforge_Bank6A")
        self.assertEqual((grant >> 16) & 0xFF, 0x2B)
        self.assertEqual((reforge >> 16) & 0xFF, 0x2B)
        self.assertEqual(self._read1(grant), 0x5C)
        self.assertEqual(self._read1(reforge), 0x5C)
        self.assertGreaterEqual(grant_6a, 0x6A8000)
        self.assertLess(grant_6a, 0x6A9000)
        self.assertGreaterEqual(reforge_6a, 0x6A8000)
        self.assertLess(reforge_6a, 0x6A9000)
        # Ensure Bank $2B trampolines + HeavySword stay far below $2BE000
        self.assertLess(self._sym("Bank2B_EndMarker"), 0x2B9000)

    def test_grant_broken_abi_preservation_and_flags(self) -> None:
        cpu = Mech06Cpu(self.lib, self.rom, self.labels)
        try:
            grant = self._sym("HeavySword_GrantBroken")
            for m8, x8, db, dp, init_flags, expect_flags in (
                (True, True, 0x06, 0x0000, 0x00, 0x81),    # uninitialized old save syncs via SwordSlots_Sync
                (False, False, 0x6A, 0x0200, 0x94, 0x91),  # initialized save preserves tunic bits ($10) & clears reforged ($04)
            ):
                with self.subTest(m8=m8, x8=x8, db=db, dp=dp, init_flags=hex(init_flags)):
                    cpu.clear_ram()
                    cpu.put(SRAM_SWORD, 0x02)              # Meadow Blade
                    cpu.put(SRAM_SWORD_STORY, 0x02 if (init_flags & 0x80) else 0x00)
                    cpu.put(SRAM_SWORD_FLAGS, init_flags)
                    cpu.run_call(
                        grant,
                        long_call=True,
                        a=0xABCD,
                        x=0x1357,
                        y=0x2468,
                        db=db,
                        dp=dp,
                        m8=m8,
                        x8=x8,
                    )
                    self.assertEqual(cpu.cpu.mf, m8)
                    self.assertEqual(cpu.cpu.xf, x8)
                    self.assertEqual(cpu.cpu.db, db)
                    self.assertEqual(cpu.cpu.dp, dp)
                    self.assertEqual(cpu.cpu.a, 0xABCD)
                    self.assertEqual(cpu.cpu.x, 0x57 if x8 else 0x1357)
                    self.assertEqual(cpu.cpu.y, 0x68 if x8 else 0x2468)
                    self.assertEqual(cpu.get(SRAM_SWORD_FLAGS) & 0xBD, expect_flags)
                    self.assertEqual(cpu.get(SRAM_SWORD_STORY), 0x02)
        finally:
            cpu.close()

    def test_reforge_preserves_16bit_regs_dbr_and_dp_scratch(self) -> None:
        cpu = Mech06Cpu(self.lib, self.rom, self.labels)
        try:
            reforge = self._sym("HeavySword_Reforge")
            # Case A: unequipped broken blade -> sets $04 without touching Sword or calling ExitReload
            cpu.clear_ram()
            cpu.put(SRAM_SWORD, 0x02)
            cpu.put(SRAM_SWORD_FLAGS, 0x99)  # Owned ($01) | Tunic ($18) | Init ($80)
            cpu.put16(0x0000, 0x1122)
            cpu.put16(0x00C8, 0x3344)
            cpu.run_call(reforge, a=0xF00D, x=0x1234, y=0x5678, db=0x6A, dp=0x0300, m8=False, x8=False)
            self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), 0x9D)
            self.assertEqual(cpu.get(SRAM_SWORD), 0x02)
            self.assertEqual(cpu.get(0x7E0486), 0)
            self.assertEqual(cpu.get(0x7E0487), 0)
            self.assertEqual(cpu.get(0x0015), 0)
            self.assertEqual(cpu.cpu.a, 0xF00D)
            self.assertEqual(cpu.cpu.x, 0x1234)
            self.assertEqual(cpu.cpu.y, 0x5678)
            self.assertEqual(cpu.cpu.db, 0x6A)
            self.assertEqual(cpu.cpu.dp, 0x0300)

            # Case B: equipped broken blade -> raises Sword=$03, reloads GFX/pal, preserves $00-$07 & $C8-$CD
            cpu.clear_ram()
            cpu.put(SRAM_SWORD, 0x01)
            cpu.put(SRAM_SWORD_FLAGS, 0x93)  # Owned ($01) | Equipped ($02) | Tunic ($10) | Init ($80)
            dp_canary = {0x00: 0x1111, 0x02: 0x2222, 0x04: 0x3333, 0x06: 0x4444,
                         0xC8: 0x5555, 0xCA: 0x6666, 0xCC: 0x7777}
            for addr, val in dp_canary.items():
                cpu.put16(addr, val)
            cpu.run_call(reforge, a=0xBEEF, x=0x9ABC, y=0xDEF0, db=0x06, dp=0x0400, m8=False, x8=False)
            self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), 0x97)
            self.assertEqual(cpu.get(SRAM_SWORD), 0x03)
            self.assertEqual(cpu.get(0x7E0486), 1)
            self.assertEqual(cpu.get(0x7E0487), 1)
            self.assertEqual(cpu.get(0x0015), 1)
            for addr, val in dp_canary.items():
                self.assertEqual(cpu.get16(addr), val, f"DP scratch ${addr:02X} clobbered")
            self.assertEqual(cpu.cpu.a, 0xBEEF)
            self.assertEqual(cpu.cpu.x, 0x9ABC)
            self.assertEqual(cpu.cpu.y, 0xDEF0)
            self.assertEqual(cpu.cpu.db, 0x06)
            self.assertEqual(cpu.cpu.dp, 0x0400)
        finally:
            cpu.close()

    def test_lupo_feast_and_chief_receipt(self) -> None:
        cpu = Mech06Cpu(self.lib, self.rom, self.labels)
        self.addCleanup(cpu.close)
        talk = self._sym("HeavySword_LupoGoronTalk")

        def visit(tile_x, tile_y, accept=True):
            x, y = 0x0C00 + 16 * tile_x, 0x0600 + 16 * tile_y
            for address, value in ((0x0D12, x), (0x0D32, x >> 8),
                                   (0x0D02, y), (0x0D22, y >> 8)):
                cpu.put(address, value)
            cpu.put(0x7E0484, int(accept))
            cpu.run_call(talk, x=2, db=0x6A, dp=0x0100)

        for meat, cleared, accepted, expected, held in (
            (5, False, True, 0x1B1, False),
            (0, True, True, 0x225, False),
            (4, True, True, 0x1E0, False),
            (5, True, False, 0x226, False),
            (5, True, True, 0x226, True),
            (7, True, True, 0x226, True),
        ):
            with self.subTest(meat=meat, cleared=cleared, accepted=accepted):
                cpu.clear_ram()
                cpu.put(0x8A, 0x5E)
                cpu.put(SRAM_CRYSTALS, int(cleared))
                cpu.put(0x7EF38F, meat)
                cpu.put(0x7EF3BE, 0x55)
                visit(12, 29, accepted)
                self.assertEqual(cpu.get16(0x7E0480), expected)
                self.assertEqual(cpu.get(0x7EF38F), 0 if held else meat)
                self.assertEqual(cpu.get(0x7EF3BE), 0xD5 if held else 0x55)
                self.assertEqual(cpu.get(0x7EF354), 0)

        # The saved feast flag protects later collections, including after reload.
        cpu.put(0x7EF38F, 5)
        visit(12, 29)
        self.assertEqual(cpu.get(0x7EF38F), 5)
        self.assertEqual(cpu.get16(0x7E0480), 0x1E1)

        # The chief cannot award the Mitt with any one prerequisite missing.
        for missing in (SRAM_ABYSS_FLAGS, SRAM_CRYSTALS, SRAM_SWORD_FLAGS, 0x7EF3BE):
            cpu.put(SRAM_ABYSS_FLAGS, 0x20)
            cpu.put(SRAM_CRYSTALS, 1)
            cpu.put(SRAM_SWORD_FLAGS, 0x85)
            cpu.put(0x7EF3BE, 0xD5)
            cpu.put(missing, 0)
            visit(21, 40)
            self.assertEqual(cpu.get(0x0EB2), 0)
            self.assertEqual(cpu.get(0x7E0489), 0)

        cpu.put(0x7EF3BE, 0xD5)
        visit(21, 40, False)
        self.assertEqual(cpu.get(0x0EB2), 0)
        visit(21, 40)
        self.assertEqual(cpu.get(0x0EB2), 1)
        self.assertEqual(cpu.get(0x7E0489), 0)
        visit(21, 40, False)  # next active frame, after closing the dialogue
        self.assertEqual(cpu.get(0x0EB2), 0)
        self.assertEqual(cpu.get(0x7E0488), 0x1C)
        self.assertEqual(cpu.get(0x7EF354), 2)
        visit(21, 40)
        visit(21, 40)
        self.assertEqual(cpu.get(0x7E0489), 1)
        self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), 0x85)

    def test_biggoron_voice_gates_and_summit_ore(self) -> None:
        """decisions.org 2026-12-05 Biggoron A: Goron Mask + Greatblade -> Summit Ore."""
        cpu = Mech06Cpu(self.lib, self.rom, self.labels)
        try:
            talk = self._sym("HeavySword_BiggoronTalk")
            link_form = 0x02B2

            def run(form: int, sword_flags: int, redrock: int, shown: int) -> None:
                cpu.clear_ram()
                cpu.put(link_form, form)
                cpu.put(SRAM_SWORD_FLAGS, sword_flags)
                cpu.put(SRAM_REDROCK_FLAGS, redrock)
                cpu.put(0x7E0484, shown)
                cpu.run_call(talk, x=4, db=0x6A, dp=0x0000)
                self.assertEqual(cpu.cpu.x & 0xFF, 4)
                self.assertEqual(cpu.cpu.db, 0x6A)
                self.assertEqual(cpu.get(0x7E048A), 1)  # solid talk point

            # 1. No Goron Mask -> rumble ($01B1), nothing set, even with the blade.
            for form in (0x00, 0x08, 0x0C):
                run(form, 0x81, 0x00, 1)
                self.assertEqual(cpu.get16(0x7E0480), 0x01B1)
                self.assertEqual(cpu.get(SRAM_REDROCK_FLAGS), 0x00)

            # 2. Goron Mask, no Greatblade -> greeting ($01B0) sets only MetBiggoron.
            run(0x0B, 0x80, 0x00, 1)
            self.assertEqual(cpu.get16(0x7E0480), 0x01B0)
            self.assertEqual(cpu.get(SRAM_REDROCK_FLAGS), 0x01)
            run(0x0B, 0x80, 0x00, 0)  # not talked yet -> no flag
            self.assertEqual(cpu.get(SRAM_REDROCK_FLAGS), 0x00)

            # 3. Goron Mask + Broken Greatblade, talked -> ore ($01B2), Met|Ore, jingle.
            run(0x0B, 0x81, 0x00, 1)
            self.assertEqual(cpu.get16(0x7E0480), 0x01B2)
            self.assertEqual(cpu.get(SRAM_REDROCK_FLAGS), 0x03)
            self.assertEqual(cpu.get(0x012F), 0x2D)
            self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), 0x81)  # takes nothing

            # 4. Same, not talked (Carry clear) -> no ore yet.
            run(0x0B, 0x81, 0x00, 0)
            self.assertEqual(cpu.get(SRAM_REDROCK_FLAGS), 0x00)

            # 5. Ore already given -> after line ($01E1), other bits preserved.
            run(0x00, 0x85, 0x22, 1)
            self.assertEqual(cpu.get16(0x7E0480), 0x01E1)
            self.assertEqual(cpu.get(SRAM_REDROCK_FLAGS), 0x22)
        finally:
            cpu.close()

    def test_lupo_goron_talk_gates_and_dbr_safety(self) -> None:
        cpu = Mech06Cpu(self.lib, self.rom, self.labels)
        try:
            talk = self._sym("HeavySword_LupoGoronTalk")
            spr_yh = 0x0D20

            # 1. Wrong area or SprYH >= 7 -> default talk $01B0, no grant
            for area, syh in ((0x55, 0x04), (0x5E, 0x07)):
                cpu.clear_ram()
                cpu.put(0x008A, area)
                cpu.put(spr_yh + 2, syh)
                cpu.put(SRAM_ABYSS_FLAGS, 0x20)
                cpu.put(0x7E0484, 0x01)
                cpu.run_call(talk, x=2, db=0x6A, dp=0x0100)
                self.assertEqual(cpu.get16(0x7E0480), 0x01B0)
                self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), 0x00)
                self.assertEqual(cpu.cpu.db, 0x6A)
                self.assertEqual(cpu.cpu.dp, 0x0100)

            # 2. OW $5E north peak, rescue flag missing -> gate msg $01B0, no grant
            cpu.clear_ram()
            cpu.put(0x008A, 0x5E)
            cpu.put(spr_yh + 2, 0x06)
            cpu.put(SRAM_ABYSS_FLAGS, 0x00)
            cpu.put(0x7E0484, 0x01)
            cpu.run_call(talk, x=2, db=0x6A)
            self.assertEqual(cpu.get16(0x7E0480), 0x01B0)
            self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), 0x00)

            # 3. OW $5E north peak, rescued, Carry=0 (player didn't talk) -> no grant
            cpu.clear_ram()
            cpu.put(0x008A, 0x5E)
            cpu.put(spr_yh + 2, 0x05)
            cpu.put(SRAM_ABYSS_FLAGS, 0x20)
            cpu.put(0x7E0484, 0x00)
            cpu.run_call(talk, x=2, db=0x6A)
            self.assertEqual(cpu.get16(0x7E0480), 0x01B2)
            self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), 0x00)

            # 4. OW $5E north peak, rescued, Carry=1, even with DBR=$6A & DP=$0100 -> grants broken blade
            cpu.clear_ram()
            cpu.put(0x008A, 0x5E)
            cpu.put(spr_yh + 2, 0x05)
            cpu.put(SRAM_ABYSS_FLAGS, 0x20)
            cpu.put(SRAM_SWORD_FLAGS, 0x00)
            cpu.put(0x7E0484, 0x01)
            cpu.run_call(talk, x=2, db=0x6A, dp=0x0100)
            self.assertEqual(cpu.get16(0x7E0480), 0x01B2)
            self.assertEqual(cpu.get(SRAM_SWORD_FLAGS) & 0x85, 0x81)

            # 5. Already reforged -> never downgrades reforged bit
            cpu.put(SRAM_SWORD_FLAGS, 0x87)
            cpu.put(0x7E0484, 0x01)
            cpu.run_call(talk, x=2, db=0x7E)
            self.assertEqual(cpu.get16(0x7E0480), 0x01B0)
            self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), 0x87)
        finally:
            cpu.close()

    def test_smith_state0_hook_enforces_rescue_and_d6_gate(self) -> None:
        cpu = Mech06Cpu(self.lib, self.rom, self.labels)
        try:
            smith_entry = 0x06B404
            stop = {0x06B40C, 0x06B41C, 0x06B41D}

            # 1. Partner NOT rescued ($7EF3C9 & $20 == 0), even with D6 crystal -> $06B41D
            cpu.clear_ram()
            cpu.put(SRAM_ABYSS_FLAGS, 0x00)
            cpu.put(SRAM_CRYSTALS, 0x01)
            cpu.put(SRAM_SWORD_FLAGS, 0x81)
            cpu.put(0x7E0484, 0x01)
            pc = cpu.run_call(smith_entry, long_call=False, x=3, db=0x06, stop_at=stop)
            self.assertEqual(pc, 0x06B41D)
            self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), 0x81)
            self.assertEqual(cpu.get(0x7E0482), 0)

            # 2. Rescued, broken blade owned, other crystals ($7E) set, D6 ($01) CLEAR -> $06B40C, NO reforge!
            cpu.clear_ram()
            cpu.put(SRAM_ABYSS_FLAGS, 0x20)
            cpu.put(SRAM_CRYSTALS, 0x7E)  # D1-D5, D7 set; D6 bit0 clear
            cpu.put(SRAM_SWORD_FLAGS, 0x81)
            cpu.put(0x7E0484, 0x01)
            pc = cpu.run_call(smith_entry, long_call=False, x=3, db=0x06, stop_at=stop)
            self.assertEqual(pc, 0x06B40C)
            self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), 0x81)
            self.assertEqual(cpu.get(0x7E0482), 0)

            # 3. Rescued + D6 cleared, unowned ($00) or already reforged ($85) -> $06B40C
            for flags in (0x00, 0x85, 0x87):
                cpu.clear_ram()
                cpu.put(SRAM_ABYSS_FLAGS, 0x20)
                cpu.put(SRAM_CRYSTALS, 0x01)
                cpu.put(SRAM_SWORD_FLAGS, flags)
                cpu.put(0x7E0484, 0x01)
                pc = cpu.run_call(smith_entry, long_call=False, x=3, db=0x06, stop_at=stop)
                self.assertEqual(pc, 0x06B40C)
                self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), flags)

            # 3b. Rescued + D6 cleared + broken blade, but NO Summit Ore -> need-ore hint
            #     (placeholder message $01B0), exit $06B41C, no reforge even on Carry=1
            for redrock in (0x00, 0x01, 0xFD):
                cpu.clear_ram()
                cpu.put(SRAM_ABYSS_FLAGS, 0x20)
                cpu.put(SRAM_CRYSTALS, 0x01)
                cpu.put(SRAM_SWORD_FLAGS, 0x83)
                cpu.put(SRAM_REDROCK_FLAGS, redrock)
                cpu.put(0x7E0484, 0x01)
                pc = cpu.run_call(smith_entry, long_call=False, x=3, db=0x06, stop_at=stop)
                self.assertEqual(pc, 0x06B41C)
                self.assertEqual(cpu.get16(0x7E0480), 0x01B0)
                self.assertEqual(cpu.get(0x7E0482), 1)  # exactly one message, no reforge line
                self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), 0x83)

            # 4. Rescued + D6 cleared + ore + broken blade, Carry=0 -> $06B41C without reforge
            cpu.clear_ram()
            cpu.put(SRAM_ABYSS_FLAGS, 0x20)
            cpu.put(SRAM_CRYSTALS, 0x01)
            cpu.put(SRAM_REDROCK_FLAGS, 0x02)
            cpu.put(SRAM_SWORD_FLAGS, 0x83)
            cpu.put(SRAM_SWORD, 0x01)
            cpu.put(0x7E0484, 0x00)
            pc = cpu.run_call(smith_entry, long_call=False, x=3, db=0x06, stop_at=stop)
            self.assertEqual(pc, 0x06B41C)
            self.assertEqual(cpu.get16(0x7E0480), 0x00DE)
            self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), 0x83)
            self.assertEqual(cpu.get(SRAM_SWORD), 0x01)

            # 5. Rescued + D6 cleared + ore + broken blade equipped ($83), Carry=1 -> reforges cleanly
            cpu.clear_ram()
            cpu.put(SRAM_ABYSS_FLAGS, 0x20)
            cpu.put(SRAM_CRYSTALS, 0x01)
            cpu.put(SRAM_REDROCK_FLAGS, 0x03)
            cpu.put(SRAM_SWORD_FLAGS, 0x83)
            cpu.put(SRAM_SWORD, 0x01)
            cpu.put16(0x0000, 0xABCD)
            cpu.put16(0x00C8, 0x1357)
            cpu.put(0x7E0484, 0x01)
            pc = cpu.run_call(smith_entry, long_call=False, x=3, db=0x06, stop_at=stop)
            self.assertEqual(pc, 0x06B41C)
            self.assertEqual(cpu.get16(0x7E0480), 0x00DE)
            self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), 0x87)
            self.assertEqual(cpu.get(SRAM_SWORD), 0x03)
            self.assertEqual(cpu.get(0x0015), 0x01)
            self.assertEqual(cpu.get16(0x0000), 0xABCD)
            self.assertEqual(cpu.get16(0x00C8), 0x1357)
            self.assertEqual(cpu.cpu.x, 3)
            self.assertEqual(cpu.cpu.db, 0x06)
        finally:
            cpu.close()


class TestMech06ByrnaCompiled(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = load_lakesnes_lib()
        asm = f"""
lorom
ByrnaOwned = $7EF3AC

macro SelectedItem()
  JSL ItemBindings_EffectiveItem
endmacro

; Minimal test double for ItemBindings_EffectiveItem: reads $7E0202
org $208000
ItemBindings_EffectiveItem:
  LDA.l $7E0202
  RTL

; Minimal vanilla Bank $07/$08 stubs used by LinkItem_RestoredByrna
org $07802F
PlaySFX_Set3:
  STA.l $7E012F
  RTS

org $07AE65
HaltLinkWhenUsingItems:
  RTS

org $07AF3B
ByrnaAnimationTimers:
  db 19, 7, 13

org $07AFB5
SearchForByrnaSpark:
  LDA.l $7E037A : AND.b #$08 : BNE .none
  LDX.b #$04
.loop
  LDA.l $7E0C4A, X : CMP.b #$31 : BEQ .found
  DEX : BPL .loop
.none
  CLC : RTS
.found
  SEC : RTS

org $07B073
CheckYButtonPress:
  LDA.l $7E00F4 : AND.b #$40 : BEQ .no
  LDA.b #$40 : TSB.b $3A
  SEC : RTS
.no
  CLC : RTS

org $07B0AB
LinkCheckMagicCost:
  LDA.l $7EF36E : CMP.b #$08 : RTS

org $099000
AncillaAdd_CaneOfByrnaInitSpark:
  STA.l $7E0490
  LDA.l $7E0491 : INC A : STA.l $7E0491
  RTL

org $07FDEA
namespace Oracle
incsrc "{BYRNA_ASM.as_posix()}"
namespace off
"""
        cls.rom, cls.labels = _assemble_fixture(asm, BYRNA_PREIMAGES)

    def _sym(self, name: str) -> int:
        if f"Oracle_{name}" in self.labels:
            return self.labels[f"Oracle_{name}"]
        return self.labels[name]

    def _read1(self, snes_addr: int) -> int:
        return self.rom[snes_to_pc(snes_addr)]

    def _read2(self, snes_addr: int) -> int:
        pc = snes_to_pc(snes_addr)
        return self.rom[pc] | (self.rom[pc + 1] << 8)

    def test_item_18_receipt_table_and_selected_hook_bytes(self) -> None:
        self.assertEqual(self._read2(0x098518), 0xF3AC)  # ByrnaOwned & $FFFF
        self.assertEqual(self._read2(0x08C30D), 0x0079)  # !BYRNA_RECEIPT_MSG
        self.assertEqual(self._read1(0x098598), 0x01)
        self.assertEqual(self._read1(0x09841C), 0x07)
        self.assertEqual(self._read1(0x0984B4), 0x02)
        self.assertEqual(self._read1(0x08DC7C), 0x22)    # JSL Byrna_IsSelected
        self.assertEqual(self._read1(0x08DC80), 0xEA)    # NOP

    def test_byrna_is_selected_is_dbr_safe_and_distinguishes_rods(self) -> None:
        cpu = Mech06Cpu(self.lib, self.rom, self.labels)
        try:
            is_sel = self._sym("Byrna_IsSelected")
            for db in (0x08, 0x40, 0x7E):
                for action, item, expect_z in (
                    (0x0D, 0x1B, True),   # Byrna equipped & active
                    (0x0D, 0x10, False),  # Fishing Rod shares action $0D
                    (0x0D, 0x19, False),  # Portal Rod shares action $0D
                    (0x00, 0x1B, False),  # Non-$0D action
                ):
                    with self.subTest(db=db, action=action, item=item):
                        cpu.clear_ram()
                        cpu.put(0x0303, action)
                        cpu.put(0x0202, item)
                        cpu.run_call(is_sel, long_call=True, x=4, db=db)
                        self.assertEqual(cpu.cpu.z, expect_z)
                        self.assertEqual(cpu.cpu.x, 4)
        finally:
            cpu.close()

    def test_restored_byrna_requires_exact_ownership_and_preserves_custom_rods(self) -> None:
        cpu = Mech06Cpu(self.lib, self.rom, self.labels)
        try:
            cast = self._sym("LinkItem_RestoredByrna")
            for owned in (0x00, 0x02):
                cpu.clear_ram()
                cpu.put(SRAM_BYRNA_OWNED, owned)
                cpu.put(SRAM_CUSTOM_RODS, 0x01)
                cpu.put(0x00F4, 0x40)
                cpu.put(0x7EF36E, 0x20)
                cpu.run_call(cast, long_call=False, db=0x07)
                self.assertEqual(cpu.get(0x7E0491), 0)
                self.assertEqual(cpu.get(SRAM_CUSTOM_RODS), 0x01)

            cpu.clear_ram()
            cpu.put(SRAM_BYRNA_OWNED, 0x01)
            cpu.put(SRAM_CUSTOM_RODS, 0x01)
            cpu.put(0x00F4, 0x40)
            cpu.put(0x7EF36E, 0x20)
            cpu.run_call(cast, long_call=False, db=0x07)
            self.assertEqual(cpu.get(0x7E0490), 0x30)
            self.assertEqual(cpu.get(0x7E0491), 1)
            self.assertEqual(cpu.get(SRAM_CUSTOM_RODS), 0x01)
        finally:
            cpu.close()


class TestMech06ShieldsStaticContract(unittest.TestCase):
    def test_runtime_lw_hylian_and_dw_gbc_shields_present(self) -> None:
        text = MIRROR_SHIELD_ASM.read_text(encoding="utf-8")
        self.assertIn("!HylianShield_Color8 = $275E", text)
        self.assertIn("org $1BD650", text)
        self.assertIn("GbcShields_4bpp:", text)
        self.assertIn("GbcShieldPal_Table:", text)
        self.assertIn("vanilla_shields_lw.4bpp", text)
        self.assertIn("gbc_shields_dw.4bpp", text)


if __name__ == "__main__":
    unittest.main()
