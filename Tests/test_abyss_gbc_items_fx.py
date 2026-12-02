#!/usr/bin/env python3
"""Unit and compiled 65816 CPU tests for Lane 6 (Eon Abyss GBC Items, Swords, Pickups & FX).

Verifies:
1. Generated binary assets & manifest contracts (`build_abyss_gbc_items_fx.py --check`),
   4x768B sword sheets, 5x1536B raw 3BPP sheets ($73/$79/$7A/$7D/$7E), and 3 LZ2 sheets ($D1/$D2/$D3).
2. Isolation invariants: `Items/abyss_gbc_items_fx.asm` stays strictly in Bank $6E
   ($6EA000..$6EFFFF) with zero edits to Core/gfx_sheet_table.asm, Dungeons/abyss_gbc_sprites.asm,
   Items/mirror_shield_palette.asm, or Banks $23/$2B/$2C/$34.
3. Compiled 65816 CPU execution (Asar + LakeSnes CPU) of all 9 hooks and helpers:
   - QueryWorld gate: active only when SavedWorld ($7EF3CA)==#$40 (indoors & outdoors) and
     gameplay module ($10 >= $05, != $14 Attract, != $1A Credits).
   - Bank $00 raw-sheet hooks ($00D543, $00E2DC, $00E46A, $00E6BE, $00E732) and LZ2 hook ($00E776).
   - DecompressSwordGraphics exit ($00D2FC) for L1..L4, Sword=0 -> L1, Sword=$FF smith custody,
     Light World ($00), Special OW ($80), and stack/DBR preservation.
   - RemapCommonA ($00E6BE) forced-blank Do3To4High streaming of sheet $73 -> VRAM $4000..$43FF,
     restoring VRAM $2116=$4400 and preserving DP $00..$05 and registers.
   - Palettes_Load_Sword exit ($1BED24) WRAM sync preserving DP $00..$0F/$C8..$CB and
     Slingshot hand WRAM ($7E9800..$7E98BF) when Slingshot_IsActiveLong is active.
   - MirrorWarp_Initialize ($02B256) + 32-stage AbyssGbc_ItemsFx_NmiUpload NMI DMA streamer
     (sheet $73 Do3To4High -> VRAM $4000..$43FF, sheet $79 Do3To4Low -> VRAM $4800..$4BFF,
     NmiArbiter_TrySpend yield compliance).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402

ITEMS_ASM = ROOT / "Items" / "abyss_gbc_items_fx.asm"
ORACLE_MAIN = ROOT / "Oracle_main.asm"
DATA_DIR = ROOT / "Data" / "graphics" / "editable" / "abyss_gbc_items_fx"
MANIFEST_PATH = DATA_DIR / "manifest.json"

RAW_SHEETS = (
    (0x00, 0x73, "AbyssGbc_Spr00_Default", "abyss_spr00_default.3bpp"),
    (0x06, 0x79, "AbyssGbc_Spr06_Fx", "abyss_spr06_fx.3bpp"),
    (0x07, 0x7A, "AbyssGbc_Spr07_Fx2", "abyss_spr07_fx2.3bpp"),
    (0x0A, 0x7D, "AbyssGbc_Spr0A_DungeonPickups", "abyss_spr0a_dungeon_pickups.3bpp"),
    (0x0B, 0x7E, "AbyssGbc_Spr0B_AbyssPickups", "abyss_spr0b_abyss_pickups.3bpp"),
)
LZ2_SHEETS = (
    (0x5E, 0xD1, "AbyssGbc_Spr5E_SwordSlash"),
    (0x5F, 0xD2, "AbyssGbc_Spr5F_Items2"),
    (0x60, 0xD3, "AbyssGbc_Spr60_Items3"),
)


def _snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _do_3bpp_to_4bpp(raw: bytes, *, high: bool) -> bytes:
    """Reference 3BPP -> 4BPP SNES planar tile conversion matching vanilla Do3To4High/Low."""
    out = bytearray()
    for off in range(0, len(raw), 24):
        tile = raw[off:off + 24]
        out.extend(tile[:16])
        for y in range(8):
            bp0 = tile[2 * y]
            bp1 = tile[2 * y + 1]
            bp2 = tile[16 + y]
            bp3 = (bp0 | bp1 | bp2) if high else 0
            out.append(bp2)
            out.append(bp3)
    return bytes(out)


def _assemble_items_fx_harness(folder: Path) -> tuple[bytes, dict[str, int]]:
    """Compile real Items/abyss_gbc_items_fx.asm into a 4MB LoROM test harness."""
    folder.mkdir(parents=True, exist_ok=True)
    image = bytearray(b"\xFF" * 0x400000)

    # Seed exact vanilla hook bytes expected by Items/abyss_gbc_items_fx.asm assertions
    struct.pack_into("<I", image, _snes_to_pc(0x00D2FC), 0x6BAB30E2)
    struct.pack_into("<I", image, _snes_to_pc(0x1BED24), 0x15E630E2)
    image[_snes_to_pc(0x1BED28)] = 0x6B
    struct.pack_into("<I", image, _snes_to_pc(0x02B256), 0x00EE7822)

    # Seed vanilla GfxSheet table entries for $73 and $79 pointing to Bank $1E dummy 3BPP sheets
    image[_snes_to_pc(0x23FD73)] = 0x1E
    image[_snes_to_pc(0x23FE73)] = 0x80
    image[_snes_to_pc(0x23FF73)] = 0x00
    image[_snes_to_pc(0x23FD79)] = 0x1E
    image[_snes_to_pc(0x23FE79)] = 0x86
    image[_snes_to_pc(0x23FF79)] = 0x00
    vanilla73 = bytes(((i * 7 + 3) & 0xFF) for i in range(1536))
    vanilla79 = bytes(((i * 11 + 5) & 0xFF) for i in range(1536))
    image[_snes_to_pc(0x1E8000):_snes_to_pc(0x1E8000) + 1536] = vanilla73
    image[_snes_to_pc(0x1E8600):_snes_to_pc(0x1E8600) + 1536] = vanilla79

    rom_path = folder / "items_fx_fixture.sfc"
    rom_path.write_bytes(image)

    asm_path = folder / "harness.asm"
    asm_path.write_text(
        "lorom\n"
        "!GfxSheet_TableDone = 1\n"
        "SavedWorld = $7EF3CA\n"
        "Sword = $7EF359\n"
        "Slingshot_NmiPending = $7F50A0\n"
        "org $00EE78\n"
        "Stub_MirrorInitHdma:\n"
        "  LDA.l $7E0480 : INC A : STA.l $7E0480\n"
        "  RTL\n"
        "org $00D2C8\n"
        "Stub_DecompressSwordGraphics:\n"
        "  PHB : PHK : PLB\n"
        "  LDA.l $7E0481 : INC A : STA.l $7E0481\n"
        "  REP #$30\n"
        "  LDX.w #$007E : LDA.w #$5AA5\n"
        ".clob_sw:\n"
        "  STA.l $7F4000, X : DEX : DEX : BPL .clob_sw\n"
        "  JML $00D2FC\n"
        "org $00D231\n"
        "Stub_LoadItemGFX:\n"
        "  LDA.l $7E0482 : INC A : STA.l $7E0482\n"
        "  LDY.b #$00\n"
        "  LDA.b #$22 : STA.b $00 : LDA.b #$11 : STA.b $01 : LDA.b #$0C : STA.b $02 : STA.b $05\n"
        "  JSL $00D543\n"
        "  LDA.b $00 : STA.l $7E0490 : LDA.b $01 : STA.l $7E0491\n"
        "  LDA.b $02 : STA.l $7E0492 : LDA.b $05 : STA.l $7E0493\n"
        "  LDA.b #$33 : STA.l $7E9800 : LDA.b #$44 : STA.l $7E98BE\n"
        "  REP #$30\n"
        "  LDX.w #$007E : LDA.w #$A55A\n"
        ".clob_item:\n"
        "  STA.l $7F4000, X : DEX : DEX : BPL .clob_item\n"
        "  SEP #$30\n"
        "  RTL\n"
        "org $00D54C\n"
        "  RTL\n"
        "org $02B25A\n"
        "  RTL\n"
        "org $688000\n"
        "NmiArbiter_TrySpend:\n"
        "  LDA.l $7E0483 : AND.w #$00FF : BEQ .grant\n"
        "  SEC : RTL\n"
        ".grant:\n"
        "  CLC : RTL\n"
        "org $6C8000\n"
        "Slingshot_IsActiveLong:\n"
        "  PHP : SEP #$20\n"
        "  LDA.l $7E0484 : BNE .active\n"
        "  PLP : CLC : RTL\n"
        ".active:\n"
        "  PLP : SEC : RTL\n"
        "org $1BED03\n"
        "Test_Palettes_Load_Sword:\n"
        "  REP #$30\n"
        "  JML $1BED24\n"
        f'incsrc "{ITEMS_ASM.as_posix()}"\n',
        encoding="utf-8",
    )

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
    labels = {
        m[3]: int(m[1] + m[2], 16)
        for m in re.finditer(
            r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$",
            rom_path.with_suffix(".sym").read_text(encoding="utf-8"),
        )
    }
    return rom_path.read_bytes(), labels


class ItemsFxFixture(Fixture):
    """LakeSnes 65816 fixture with PPU VRAM port ($2115..$2119) tracking."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.vram = bytearray(0x20000)
        self.ppu_regs: dict[int, int] = {0x2115: 0x80}
        self.vmain = 0x80
        self.vmadd = 0x0000

    def write(self, a: int, v: int) -> None:
        lo = a & 0xFFFF
        bank = a >> 16
        if (bank & 0x7F) < 0x40 and 0x2100 <= lo <= 0x43FF:
            self.ppu_regs[lo] = v
            if lo == 0x2115:
                self.vmain = v
            elif lo == 0x2116:
                self.vmadd = (self.vmadd & 0xFF00) | v
            elif lo == 0x2117:
                self.vmadd = (self.vmadd & 0x00FF) | (v << 8)
            elif lo == 0x2118:
                self.vram[(self.vmadd * 2) & 0x1FFFF] = v
                if not (self.vmain & 0x80):
                    self.vmadd = (self.vmadd + 1) & 0x7FFF
            elif lo == 0x2119:
                self.vram[(self.vmadd * 2 + 1) & 0x1FFFF] = v
                if self.vmain & 0x80:
                    self.vmadd = (self.vmadd + 1) & 0x7FFF
            self.writes.append((a, v))
            return
        super().write(a, v)

    def read(self, a: int) -> int:
        bank, lo = a >> 16, a & 0xFFFF
        if bank not in (0x7E, 0x7F) and lo >= 0x8000 and a not in self.stubs:
            pc = (bank & 0x7F) * 0x8000 + (lo & 0x7FFF)
            return self.rom[pc] if pc < len(self.rom) else 0
        return super().read(a)

    def reset_cpu_flags(self, *, m8: bool = True, x8: bool = True, db: int = 0x00, d: int = 0x0000) -> None:
        self.cpu.mf = m8
        self.cpu.xf = x8
        self.cpu.db = db
        self.cpu.dp = d
        self.cpu.sp = 0x01FF
        self.cpu.c = self.cpu.z = self.cpu.v = self.cpu.n = False
        self.bad_writes.clear()

    def run_addr(
        self,
        addr: int,
        *,
        long_return: bool = True,
        m8: bool = True,
        x8: bool = True,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int = 0x00,
        d: int = 0x0000,
        pre_push: tuple[int, ...] = (),
        limit: int = 200000,
    ) -> None:
        c = self.cpu
        self.reset_cpu_flags(m8=m8, x8=x8, db=db, d=d)
        sp = c.sp
        c.k = addr >> 16
        c.pc = addr & 0xFFFF
        c.a = a & (0xFF if m8 else 0xFFFF)
        c.x = x & (0xFF if x8 else 0xFFFF)
        c.y = y & (0xFF if x8 else 0xFFFF)
        ret_addr = (addr & 0xFF0000) | 0x7000
        if long_return:
            self.put(sp, addr >> 16)
            self.put(sp - 1, 0x6F)
            self.put(sp - 2, 0xFF)
            c.sp -= 3
        else:
            self.put(sp, 0x6F)
            self.put(sp - 1, 0xFF)
            c.sp -= 2
        for byte_val in pre_push:
            self.put(c.sp, byte_val)
            c.sp -= 1
        for _ in range(limit):
            pc = (c.k << 16) | c.pc
            if pc == ret_addr:
                assert c.sp == sp, f"Unbalanced stack at ${addr:06X}: ${c.sp:04X} != ${sp:04X}"
                return
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Instruction ceiling reached calling ${addr:06X}")


class AbyssGbcItemsFxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.tmp_path = Path(cls._tmp.name)
        cls.lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu)
        cls.rom, cls.labels = _assemble_items_fx_harness(cls.tmp_path)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _fx(self) -> ItemsFxFixture:
        return ItemsFxFixture(self.lib, self.rom, self.labels)

    def test_generator_check_and_manifest_budget(self) -> None:
        proc = subprocess.run(
            ["python3", str(ROOT / "Scripts/Generate/build_abyss_gbc_items_fx.py"), "--check"],
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(manifest["gate"], "SavedWorld ($7EF3CA) == #$40 (outdoors AND indoors)")
        self.assertEqual(manifest["bank_claim"], "$6EA000..$6EFFFF")
        self.assertLessEqual(manifest["payload_bytes_total"], 18000)
        for lvl in range(1, 5):
            self.assertEqual(manifest["swords"][f"L{lvl}"]["bytes"], 768)
        for _, gid, _, fname in RAW_SHEETS:
            entry = manifest["sheets"][f"0x{gid:02X}"]
            self.assertEqual(entry["encoding"], "raw_3bpp")
            self.assertEqual(entry["bytes"], 1536)
            self.assertEqual((DATA_DIR / fname).stat().st_size, 1536)
        for _, gid, _ in LZ2_SHEETS:
            entry = manifest["sheets"][f"0x{gid:02X}"]
            self.assertEqual(entry["encoding"], "lc_lz2")
            self.assertLess(entry["bytes"], 1536)

    def test_isolation_and_bank6e_bounds(self) -> None:
        src = ITEMS_ASM.read_text(encoding="utf-8")
        self.assertEqual(self.labels["AbyssGbc_ItemsFx_Bank6EStart"], 0x6EA000)
        self.assertLessEqual(self.labels["AbyssGbc_ItemsFx_Bank6EEnd"], 0x6F0000)
        self.assertEqual(self.labels["AbyssGbc_Spr07_Fx2"], self.labels["AbyssGbc_Spr06_Fx"] + 0x600)
        spr07 = (DATA_DIR / "abyss_spr07_fx2.3bpp").read_bytes()
        spr06 = (DATA_DIR / "abyss_spr06_fx.3bpp").read_bytes()
        spr0a = (DATA_DIR / "abyss_spr0a_dungeon_pickups.3bpp").read_bytes()
        self.assertNotEqual(spr07[23 * 24 : 24 * 24], spr0a[23 * 24 : 24 * 24])
        self.assertNotEqual(spr07[23 * 24 : 24 * 24], spr06[1 * 24 : 2 * 24])
        self.assertTrue(any(spr07[23 * 24 : 24 * 24]))
        for forbidden in ("$23", "$2B", "$2C", "$34"):
            self.assertNotIn(f"org {forbidden}", src)
        oracle_src = ORACLE_MAIN.read_text(encoding="utf-8")
        self.assertIn('incsrc "Items/abyss_gbc_items_fx.asm"', oracle_src)
        self.assertIn('incsrc "Core/nmi_uploads.asm"', oracle_src)
        uploads = (ROOT / "Core/nmi_uploads.asm").read_text(encoding="utf-8")
        self.assertIn("AbyssGbc_ItemsFx_NmiUpload", uploads)

    def test_raw_and_lz2_sheet_remapping_with_world_and_module_gates(self) -> None:
        fx = self._fx()
        for module_val in (0x07, 0x09):
            fx.put(0x7E0010, module_val)
            fx.put(0x7EF3CA, 0x40)
            for spr_id, _, sym_name, _ in RAW_SHEETS:
                expected_ptr = self.labels[sym_name]
                # RemapSprOnly
                fx.put(0x7E0000, 0x11)
                fx.put(0x7E0001, 0x22)
                fx.put(0x7E0002, 0x0C)
                fx.put(0x7E0005, 0x0C)
                fx.run_addr(self.labels["AbyssGbc_ItemsFx_RemapSprOnly"], a=0x5A, x=0x33, y=spr_id)
                got_ptr = fx.get(0x7E0000) | (fx.get(0x7E0001) << 8) | (fx.get(0x7E0002) << 16)
                self.assertEqual(got_ptr, expected_ptr)
                self.assertEqual(fx.get(0x7E0005), 0x0C)
                self.assertEqual((fx.cpu.a & 0xFF, fx.cpu.x & 0xFF, fx.cpu.y & 0xFF), (0x5A, 0x33, spr_id))
                # RemapSprAnd05 updates both $00..$02 and $05
                fx.run_addr(self.labels["AbyssGbc_ItemsFx_RemapSprAnd05"], y=spr_id)
                self.assertEqual(fx.get(0x7E0005), 0x6E)

            # Unmapped spr ID stays untouched
            fx.put(0x7E0000, 0xAA)
            fx.put(0x7E0001, 0xBB)
            fx.put(0x7E0002, 0x0C)
            fx.put(0x7E0005, 0x0C)
            fx.run_addr(self.labels["AbyssGbc_ItemsFx_RemapSprAnd05"], y=0x05)
            self.assertEqual((fx.get(0x7E0000), fx.get(0x7E0001), fx.get(0x7E0002), fx.get(0x7E0005)), (0xAA, 0xBB, 0x0C, 0x0C))

            # LZ2 RemapDecompCA
            for spr_id, _, sym_name in LZ2_SHEETS:
                expected_ptr = self.labels[sym_name]
                fx.put(0x7E00C8, 0x01)
                fx.put(0x7E00C9, 0x02)
                fx.put(0x7E00CA, 0x0D)
                fx.run_addr(self.labels["AbyssGbc_ItemsFx_RemapDecompCA"], y=spr_id)
                got_ptr = fx.get(0x7E00C8) | (fx.get(0x7E00C9) << 8) | (fx.get(0x7E00CA) << 16)
                self.assertEqual(got_ptr, expected_ptr)
            fx.put(0x7E00C8, 0x77)
            fx.run_addr(self.labels["AbyssGbc_ItemsFx_RemapDecompCA"], y=0x8F)
            self.assertEqual(fx.get(0x7E00C8), 0x77)

        # Light World ($00), Special OW ($80), and non-gameplay ($04, $14 Attract, $1A Credits) leave vanilla pointers
        for world, mod in ((0x00, 0x09), (0x80, 0x09), (0x40, 0x04), (0x40, 0x14), (0x40, 0x1A)):
            fx.put(0x7EF3CA, world)
            fx.put(0x7E0010, mod)
            fx.put(0x7E0000, 0xDE)
            fx.put(0x7E0001, 0xAD)
            fx.put(0x7E0002, 0x0C)
            fx.put(0x7E0005, 0x0C)
            fx.put(0x7E00C8, 0xBE)
            fx.run_addr(self.labels["AbyssGbc_ItemsFx_RemapSpr00And05"])
            fx.run_addr(self.labels["AbyssGbc_ItemsFx_RemapDecompCA"], y=0x5E)
            self.assertEqual((fx.get(0x7E0000), fx.get(0x7E0002), fx.get(0x7E0005), fx.get(0x7E00C8)), (0xDE, 0x0C, 0x0C, 0xBE))

    def test_sword_decompress_hook_all_levels_and_smith_custody(self) -> None:
        fx = self._fx()
        fx.put(0x7E0010, 0x09)
        fx.put(0x7EF3CA, 0x40)

        for lvl, expected_file_lvl in ((0, 1), (1, 1), (2, 2), (3, 3), (4, 4)):
            for i in range(0x300):
                fx.put(0x7E9000 + i, 0xEE)
            fx.put(0x7EF359, lvl)
            # Entry from $00D2C8: M=16, X=16, caller DBR=$07 pushed on stack
            fx.run_addr(
                self.labels["AbyssGbc_ItemsFx_OnDecompressSwordExit"],
                m8=False,
                x8=False,
                pre_push=(0x07,),
            )
            self.assertEqual(fx.cpu.db, 0x07)
            actual = bytes(fx.get(0x7E9000 + i) for i in range(0x300))
            expected = (DATA_DIR / f"abyss_sword_l{expected_file_lvl}.4bpp").read_bytes()
            self.assertEqual(actual, expected, f"Mismatch for Sword={lvl}")

        # Smith custody ($FF) and Light World ($00) preserve existing GFX_SWORD buffer
        for world, sword in ((0x40, 0xFF), (0x00, 0x02), (0x80, 0x03)):
            fx.put(0x7EF3CA, world)
            fx.put(0x7EF359, sword)
            for i in range(0x300):
                fx.put(0x7E9000 + i, 0x5A)
            fx.run_addr(
                self.labels["AbyssGbc_ItemsFx_OnDecompressSwordExit"],
                m8=False,
                x8=False,
                pre_push=(0x05,),
            )
            self.assertEqual(fx.cpu.db, 0x05)
            self.assertTrue(all(fx.get(0x7E9000 + i) == 0x5A for i in range(0x300)))

    def test_remap_common_a_streams_vram_and_preserves_dp(self) -> None:
        fx = self._fx()
        fx.put(0x7E0010, 0x07)
        fx.put(0x7EF3CA, 0x40)
        for idx, val in enumerate((0x11, 0x22, 0x33, 0x44, 0x55, 0x66)):
            fx.put(0x7E0000 + idx, val)
        # VramTag stale -> streams GBC sheet $73 -> VRAM $4000..$43FF via Do3To4High, then restores $2116=$4400
        fx.run_addr(self.labels["AbyssGbc_ItemsFx_RemapCommonA"], a=0x19, x=0x28, y=0x00, db=0x00, d=0x0000)
        self.assertEqual((fx.cpu.a & 0xFF, fx.cpu.x & 0xFF, fx.cpu.y & 0xFF), (0x19, 0x28, 0x00))
        self.assertEqual(fx.vmadd, 0x4400)
        self.assertEqual(fx.get(self.labels["AbyssGbc_ItemsFx_VramTag"]), 0xA6)
        self.assertEqual(fx.get(self.labels["AbyssGbc_ItemsFx_VramWorld"]), 0x40)
        self.assertEqual(fx.get(0x7E0003), 0x44)
        self.assertEqual(fx.get(0x7E0004), 0x55)
        self.assertEqual(fx.get(0x7E0005), 0x66)
        got_ptr = fx.get(0x7E0000) | (fx.get(0x7E0001) << 8) | (fx.get(0x7E0002) << 16)
        self.assertEqual(got_ptr, self.labels["AbyssGbc_Spr00_Default"])
        expected_vram = _do_3bpp_to_4bpp((DATA_DIR / "abyss_spr00_default.3bpp").read_bytes(), high=True)
        self.assertEqual(bytes(fx.vram[0x8000:0x8800]), expected_vram)

        # Returning to Light World ($00) with Y=$0B updates VRAM $4000..$43FF back to vanilla $73 & keeps DP $00..$02
        fx.put(0x7EF3CA, 0x00)
        fx.put(0x7E0000, 0x91)
        fx.put(0x7E0001, 0x92)
        fx.put(0x7E0002, 0x0F)
        fx.run_addr(self.labels["AbyssGbc_ItemsFx_RemapCommonA"], y=0x0B)
        self.assertEqual((fx.get(0x7E0000), fx.get(0x7E0001), fx.get(0x7E0002)), (0x91, 0x92, 0x0F))
        self.assertEqual(fx.get(self.labels["AbyssGbc_ItemsFx_VramWorld"]), 0x00)
        vanilla73 = bytes(((i * 7 + 3) & 0xFF) for i in range(1536))
        self.assertEqual(bytes(fx.vram[0x8000:0x8800]), _do_3bpp_to_4bpp(vanilla73, high=True))

    def test_palettes_load_sword_sync_slingshot_and_mirror_warp_nmi(self) -> None:
        fx = self._fx()
        fx.put(0x7E0010, 0x09)
        fx.put(0x7EF3CA, 0x40)
        fx.put(0x7EF359, 0x02)
        fx.put(0x7E0015, 0x00)
        fx.put(0x7E0484, 0x01)  # Slingshot active
        for i in range(0xC0):
            fx.put(0x7E9800 + i, (i ^ 0x5A) & 0xFF)
        for i in range(16):
            fx.put(0x7E0000 + i, 0xD0 + i)
        for i, a in enumerate((0x7E00C8, 0x7E00C9, 0x7E00CA, 0x7E00CB)):
            fx.put(a, 0xE0 + i)

        # Call Test_Palettes_Load_Sword (which runs JML $1BED24)
        fx.run_addr(self.labels["Test_Palettes_Load_Sword"], m8=False, x8=False)
        self.assertEqual(fx.get(0x7E0015), 0x01)
        self.assertEqual(fx.get(0x7E0481), 1)
        self.assertEqual(fx.get(0x7E0482), 1)
        self.assertEqual(fx.get(self.labels["AbyssGbc_ItemsFx_WramTag"]), 0xA6)
        self.assertEqual(fx.get(self.labels["AbyssGbc_ItemsFx_WramWorld"]), 0x40)
        # LoadItemGFX saw GBC Spr00 pointer via Hook 1 ($00D543)
        got_loaditem_ptr = fx.get(0x7E0490) | (fx.get(0x7E0491) << 8) | (fx.get(0x7E0492) << 16)
        self.assertEqual(got_loaditem_ptr, self.labels["AbyssGbc_Spr00_Default"])
        self.assertEqual(fx.get(0x7E0493), 0x6E)
        # GFX_SWORD holds L2 sword
        self.assertEqual(
            bytes(fx.get(0x7E9000 + i) for i in range(0x300)),
            (DATA_DIR / "abyss_sword_l2.4bpp").read_bytes(),
        )
        # Slingshot WRAM & DP preserved
        self.assertEqual([fx.get(0x7E9800 + i) for i in range(0xC0)], [(i ^ 0x5A) & 0xFF for i in range(0xC0)])
        self.assertEqual([fx.get(0x7E0000 + i) for i in range(16)], [0xD0 + i for i in range(16)])
        self.assertEqual([fx.get(a) for a in (0x7E00C8, 0x7E00C9, 0x7E00CA, 0x7E00CB)], [0xE0, 0xE1, 0xE2, 0xE3])

        # Second call in same world & same Sword hits fast path (does NOT re-run DecompressSword or LoadItemGFX)
        fx.run_addr(self.labels["Test_Palettes_Load_Sword"], m8=False, x8=False)
        self.assertEqual(fx.get(0x7E0481), 1)
        self.assertEqual(fx.get(0x7E0482), 1)

        # Same-world Sword upgrade (L2 -> L3) reloads GFX_SWORD via SyncSwordOnly without re-running LoadItemGFX
        fx.put(0x7EF359, 0x03)
        fx.run_addr(self.labels["Test_Palettes_Load_Sword"], m8=False, x8=False)
        self.assertEqual(fx.get(0x7E0481), 2)
        self.assertEqual(fx.get(0x7E0482), 1)
        self.assertEqual(
            bytes(fx.get(0x7E9000 + i) for i in range(0x300)),
            (DATA_DIR / "abyss_sword_l3.4bpp").read_bytes(),
        )
        # Repeat L3 in same world -> fast-path skips DecompressSword again
        fx.run_addr(self.labels["Test_Palettes_Load_Sword"], m8=False, x8=False)
        self.assertEqual(fx.get(0x7E0481), 2)

        # MirrorWarp_Initialize arms NmiPending=$80; first deny NmiArbiter, then drain 32 stages
        fx.put(0x7EF3CA, 0x40)
        fx.put(0x7EF359, 0x03)
        fx.put(self.labels["AbyssGbc_ItemsFx_WramWorld"], 0x00)
        fx.run_addr(0x02B256, m8=True, x8=True, db=0x02)
        self.assertEqual(fx.get(0x7E0480), 1)
        self.assertEqual(fx.get(self.labels["AbyssGbc_ItemsFx_NmiPending"]), 0x80)
        self.assertEqual(fx.get(self.labels["AbyssGbc_ItemsFx_WramWorld"]), 0x40)

        # NMI budget denied -> Carry=0 return without advancing stage
        fx.put(0x7E0483, 1)
        fx.run_addr(self.labels["AbyssGbc_ItemsFx_NmiUpload"], m8=True, x8=False, x=0x0040)
        self.assertFalse(fx.cpu.c)
        self.assertEqual(fx.get(self.labels["AbyssGbc_ItemsFx_NmiPending"]), 0x80)

        # Grant NMI budget for 32 stages -> VRAM $4000..$43FF ($73 High) and $4800..$4BFF ($79 Low)
        fx.put(0x7E0483, 0)
        fx.put(self.labels["Slingshot_NmiPending"], 0)
        for stage in range(32):
            fx.run_addr(self.labels["AbyssGbc_ItemsFx_NmiUpload"], m8=True, x8=False, x=0x0040)
            self.assertTrue(fx.cpu.c, f"Stage {stage} should report Carry=1")
            self.assertEqual((fx.ppu_regs[0x2115], fx.ppu_regs[0x4304]), (0x80, 0x7E))
            self.assertEqual(fx.cpu.x & 0xFFFF, 0x0040)
        self.assertEqual(fx.get(self.labels["AbyssGbc_ItemsFx_NmiPending"]), 0x00)
        self.assertEqual(fx.get(self.labels["AbyssGbc_ItemsFx_VramWorld"]), 0x40)
        self.assertEqual(fx.get(self.labels["Slingshot_NmiPending"]), 0x01)
        self.assertEqual(
            bytes(fx.vram[0x8000:0x8800]),
            _do_3bpp_to_4bpp((DATA_DIR / "abyss_spr00_default.3bpp").read_bytes(), high=True),
        )
        self.assertEqual(
            bytes(fx.vram[0x9000:0x9800]),
            _do_3bpp_to_4bpp((DATA_DIR / "abyss_spr06_fx.3bpp").read_bytes(), high=False),
        )

    def test_module15_sync_preserves_arbitrary_tilemap_vram_table_and_arms_nmi(self) -> None:
        fx = self._fx()
        # Module $15 builds the BG2 destination VRAM target table in $7F4000..$7F407F during
        # step 7 (DrawDestinationScreen), then step 8 calls Palettes_Load_Sword -> Hook 8.
        # DecompressSwordGraphics / LoadItemGFX decompress into DECOMPB ($7F4000..$7F4BFF);
        # Hook 8 must restore the exact 128-byte table before $17=#$0C/#$0D and arm NmiPending.
        expected_tbl = [((0x0900 - (i // 2) * 0x40) if (i & 1) == 0 else (0x0D00 - (i // 2) * 0x40)) & 0xFFFF for i in range(64)]
        raw_tbl = b"".join(struct.pack("<H", w) for w in expected_tbl)
        for i, b in enumerate(raw_tbl):
            fx.put(0x7F4000 + i, b)

        fx.put(0x7E0010, 0x15)
        fx.put(0x7EF3CA, 0x40)
        fx.put(0x7EF359, 0x00)
        fx.put(self.labels["AbyssGbc_ItemsFx_NmiPending"], 0x00)
        fx.run_addr(self.labels["Test_Palettes_Load_Sword"], m8=False, x8=False)

        got_tbl = bytes(fx.get(0x7F4000 + i) for i in range(0x80))
        self.assertEqual(got_tbl, raw_tbl)
        self.assertEqual(fx.get(self.labels["AbyssGbc_ItemsFx_NmiPending"]), 0x80)
        self.assertEqual(fx.get(self.labels["AbyssGbc_ItemsFx_WramTag"]), 0xA6)
        self.assertEqual(fx.get(self.labels["AbyssGbc_ItemsFx_WramWorld"]), 0x40)

        # Outside Module $15 (e.g. Module $09 full sync), OnPalettesLoadSwordExit must NOT arm NmiPending
        fx.put(self.labels["AbyssGbc_ItemsFx_WramTag"], 0x00)
        fx.put(self.labels["AbyssGbc_ItemsFx_NmiPending"], 0x00)
        fx.put(0x7E0010, 0x09)
        fx.run_addr(self.labels["Test_Palettes_Load_Sword"], m8=False, x8=False)
        self.assertEqual(bytes(fx.get(0x7F4000 + i) for i in range(0x80)), raw_tbl)
        self.assertEqual(fx.get(self.labels["AbyssGbc_ItemsFx_NmiPending"]), 0x00)


if __name__ == "__main__":
    unittest.main()
