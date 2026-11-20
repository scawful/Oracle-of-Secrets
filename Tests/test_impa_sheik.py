#!/usr/bin/env python3
"""Compiled 65816 LakeSnes tests for Impa Follower V4 + Classic Sheik Blue (OBJ3B).

Verifies:
  1. Data/graphics/spr64.png (128x32 indexed 3bpp) packs cleanly via sheet_codec + lz2,
     stays <= 629 B LZ2, matches both Core/Generated/*/sheets/spr64.bin byte-for-byte,
     keeps c5/c6 upper torso 100% H-flip symmetric (0% flicker), preserves Scawful's
     exact original c3/c4 side outer silhouette with lengthened sleeves, and keeps c7
     plus rows 2-3 ($20..$3F) blank.
  2. Real 65816 LakeSnes execution of LoadFollowerGraphics ($00:D45F -> Impa_ConvertFollowerGfx):
     - $7EF3CC == #$01 (Impa Follower & Beach/Hall NPC $76 prep at $05:EBF2): converts all
       32 contiguous 3bpp tiles linearly into 4bpp RightPal (0->0, 1..7->9..15, bp3=bp0|bp1|bp2)
       at $7E:B940..$7E:BD3F with zero row-skip bug on tiles 16..31 and preserves DP $08/$0A.
     - $7EF3CC != #$01 (e.g. $04 Old Man, $09 Zora Baby): delegates unchanged to vanilla
       linear Do3To4LeftPal ($00:D5CE) (0->0, 1..7->1..7, bp3=0).
  3. Compiled ROM palette & OAM table hooks:
     - Follower_Draw.palette[$01] ($09:A8FA) == $03 (OBJ3)
     - SpriteProperties_oam[$76] ($0D:B359+$76) == $47 (OBJ3; Crystal Maiden $B6 stays $58)
     - SpriteMain LW OBJ3B ($1B:D264) & DW OBJ3B ($1B:D2DC) hold the exact 7 Classic Sheik
       Blue BGR555 words ($7FFF, $20FC, $19B7, $471F, $14A5, $7AD1, $5525) while adjacent
       OBJ4A ($1B:D272) stays untouched.
  4. Real 65816 LakeSnes execution of Horse_RestoreSp3Palette and KORL_RestoreSp3Palette:
     - Both restore SP-3[9..15] ($7EC472..$7EC47E & $7EC672..$7EC67E) to the exact 7 Classic
       Sheik Blue words from $1B:D264, never wiping Impa's row back to $14A5.
"""
from __future__ import annotations

import ctypes as C
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
for p in (TESTS_DIR, ROOT / "Scripts/Generate"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
import lz2  # noqa: E402
import sheet_codec  # noqa: E402

SHEIK_BLUE_WORDS = (0x7FFF, 0x20FC, 0x19B7, 0x471F, 0x14A5, 0x7AD1, 0x5525)
ORIG_SPR64_MAX_LZ2 = 629

LAKESNES_CANDIDATES = [
    Path(os.environ.get("OOS_LAKESNES", "")) if os.environ.get("OOS_LAKESNES") else None,
    ROOT.parent / "lakesnes",
    Path("/Users/scawful/src/hobby/lakesnes"),
]


def find_lakesnes() -> Path:
    for p in LAKESNES_CANDIDATES:
        if p and (p / "snes/cpu.c").is_file():
            return p
    raise RuntimeError("Could not locate lakesnes (set OOS_LAKESNES)")


def lorom_to_pc(addr: int) -> int:
    return (((addr >> 16) & 0x7F) << 15) | (addr & 0x7FFF)


def parse_wla_symbols(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    in_labels = False
    for line in sym_path.read_text().splitlines():
        s = line.strip()
        if s == "[labels]":
            in_labels = True
            continue
        if s.startswith("["):
            in_labels = False
            continue
        if not in_labels or not s:
            continue
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", s)
        if m:
            bank, off, name = int(m.group(1), 16), int(m.group(2), 16), m.group(3)
            labels[name] = (bank << 16) | off
    return labels


def decode_4bpp_tile(buf: bytes | bytearray, off: int) -> list[list[int]]:
    px = [[0] * 8 for _ in range(8)]
    for y in range(8):
        b0 = buf[off + y * 2]
        b1 = buf[off + y * 2 + 1]
        b2 = buf[off + 16 + y * 2]
        b3 = buf[off + 16 + y * 2 + 1]
        for x in range(8):
            bit = 7 - x
            px[y][x] = ((b0 >> bit) & 1) | (((b1 >> bit) & 1) << 1) | (((b2 >> bit) & 1) << 2) | (((b3 >> bit) & 1) << 3)
    return px


def decode_3bpp_tile(buf: bytes, off: int) -> list[list[int]]:
    px = [[0] * 8 for _ in range(8)]
    for y in range(8):
        b0 = buf[off + y * 2]
        b1 = buf[off + y * 2 + 1]
        b2 = buf[off + 16 + y]
        for x in range(8):
            bit = 7 - x
            px[y][x] = ((b0 >> bit) & 1) | (((b1 >> bit) & 1) << 1) | (((b2 >> bit) & 1) << 2)
    return px


def assemble_impa_test_rom(work_dir: Path) -> tuple[bytes, dict[str, int]]:
    """Assemble real Sprites/NPCs/impa.asm + Horse/KORL SP-3 restore routines onto a temp copy of oos168.sfc."""
    work_dir.mkdir(parents=True, exist_ok=True)
    rom_path = work_dir / "impa_test.sfc"
    sym_path = work_dir / "impa_test.sym"
    asm_path = work_dir / "impa_harness.asm"

    base_rom = (ROOT / "Roms/oos168.sfc").read_bytes()
    rom_path.write_bytes(base_rom)

    # Extract real Horse_RestoreSp3Palette and KORL_RestoreSp3Palette verbatim from source files
    horse_src = (ROOT / "Masks/horse_mounted_helpers.asm").read_text()
    m_horse = re.search(r"(Horse_RestoreSp3Palette:\s*\{.*?\n\})", horse_src, re.S)
    assert m_horse, "Could not locate Horse_RestoreSp3Palette in Masks/horse_mounted_helpers.asm"

    korl_src = (ROOT / "Masks/korl_mount.asm").read_text()
    m_korl = re.search(r"(KORL_RestoreSp3Palette:\s*\{.*?\n\})", korl_src, re.S)
    assert m_korl, "Could not locate KORL_RestoreSp3Palette in Masks/korl_mount.asm"

    asm_text = f"""lorom
!ENABLE_IMPA_FOLLOWER_HINTS = 0
!ENABLE_HORSE_FORM = 1
Horse_NpcActive = $7FF3E8

; Minimal midday identity LoadDayNightPaletteEffect stub at $28:8000 (writes $7EC300,X & keeps A)
org $288000
LoadDayNightPaletteEffect:
  STA.l $7EC300, X
  RTL

UpdateHorsePalette:
  RTL

; Real Impa ASM (assembled into Bank $31 slice, exact same bank as Oracle_main.asm)
org $31D500
incsrc "{(ROOT / 'Sprites/NPCs/impa.asm').as_posix()}"

; Real Horse & KORL SP-3 restore helpers (verbatim from Masks/)
org $5EF800
{m_horse.group(1)}

org $60B800
{m_korl.group(1)}
"""
    asm_path.write_text(asm_text)
    res = subprocess.run(
        ["asar", "--symbols=wla", f"--symbols-path={sym_path}", str(asm_path), str(rom_path)],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    if res.returncode != 0:
        raise RuntimeError(f"asar failed:\n{res.stdout}\n{res.stderr}")
    return rom_path.read_bytes(), parse_wla_symbols(sym_path)


class ImpaFixture(Fixture):
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.stubs = {}

    def call_jsl(self, addr: int, *, a=0, x=0, y=0, db=0x00, m8=True, x8=True, limit=200000):
        cpu = self.cpu
        cpu.a = a & 0xFFFF
        cpu.x = x & 0xFFFF
        cpu.y = y & 0xFFFF
        cpu.db = db & 0xFF
        cpu.mf = m8
        cpu.xf = x8
        cpu.k = (addr >> 16) & 0xFF
        cpu.pc = addr & 0xFFFF
        sp = cpu.sp
        # Push return address $00:7000 - 1 = $00:6FFF (RTL pops 3 bytes and adds 1)
        self.put(sp, 0x00)
        self.put(sp - 1, 0x6F)
        self.put(sp - 2, 0xFF)
        cpu.sp -= 3
        for _ in range(limit):
            cur = (cpu.k << 16) | cpu.pc
            if cur == 0x007000:
                assert not self.bad_writes, ("unexpected non-WRAM writes", self.bad_writes)
                assert cpu.sp == sp, f"stack mismatch: got {cpu.sp:#x}, expected {sp:#x}"
                return
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"instruction limit hit at {cpu.k:02X}:{cpu.pc:04X} (sp={cpu.sp:#x})")


class TestImpaSheik(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="impa-sheik-test-")
        d = Path(cls._tmp.name)
        lakesnes = find_lakesnes()
        lib_path = d / "cpu.dylib"
        subprocess.run(
            [
                "cc", "-shared", "-fPIC", "-O2",
                str(lakesnes / "snes/cpu.c"),
                str(lakesnes / "snes/statehandler.c"),
                "-o", str(lib_path),
            ],
            check=True,
        )
        cls.lib = C.CDLL(str(lib_path))
        cls.lib.cpu_init.restype = C.POINTER(Cpu)
        cls.lib.cpu_runOpcode.argtypes = [C.POINTER(Cpu)]
        cls.lib.cpu_free.argtypes = [C.POINTER(Cpu)]
        cls.rom, cls.labels = assemble_impa_test_rom(d / "build")
        cls.base_rom = (ROOT / "Roms/oos168.sfc").read_bytes()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def make_fx(self) -> ImpaFixture:
        fx = ImpaFixture(self.lib, self.rom, self.labels)
        self.addCleanup(fx.close)
        return fx

    def test_spr64_packs_cleanly_and_obeys_v4_invariants(self) -> None:
        png_path = ROOT / "Data/graphics/spr64.png"
        grid = sheet_codec.png_to_grid(png_path)
        self.assertEqual((len(grid), len(grid[0])), (32, 128))
        raw = sheet_codec.grid_to_sheet(grid)
        self.assertEqual(len(raw), 1536)
        stream = lz2.compress(raw)
        self.assertLessEqual(len(stream), ORIG_SPR64_MAX_LZ2)

        # Verify bit-exact match with both generated spr64.bin streams
        for gen_dir in ("Core/Generated/source_sprite_sheets", "Core/Generated/d4_zora_sprite_sheets"):
            gen_bin = (ROOT / gen_dir / "sheets/spr64.bin").read_bytes()
            self.assertEqual(gen_bin, stream, f"Stale {gen_dir}/sheets/spr64.bin")

        # Verify c5 (DownBody) & c6 (UpBody) upper torso (rows 3..11) have 0% H-flip flicker
        for k in (5, 6):
            for y in range(3, 12):
                for x in range(16):
                    self.assertEqual(grid[y][k * 16 + x], grid[y][k * 16 + (15 - x)], f"c{k} asymmetric at ({x},{y})")

        # Verify c7 (swim blank) and rows 2-3 ($20..$3F) remain blank
        for y in range(16):
            for x in range(112, 128):
                self.assertEqual(grid[y][x], 0, f"c7 non-zero at ({x},{y})")
        for y in range(16, 32):
            self.assertTrue(all(v == 0 for v in grid[y]), f"Bottom row {y} non-zero")

        # Verify c3 & c4 outer silhouettes stay 100% identical to base ROM Scawful original c3/c4
        bk = self.base_rom[lorom_to_pc(0x00CF80) + 0xD7]
        hi = self.base_rom[lorom_to_pc(0x00D05F) + 0xD7]
        lo = self.base_rom[lorom_to_pc(0x00D13E) + 0xD7]
        orig_raw = lz2.decompress(self.base_rom, lorom_to_pc((bk << 16) | (hi << 8) | lo))
        if isinstance(orig_raw, tuple):
            orig_raw = orig_raw[0]
        orig_grid = sheet_codec.sheet_to_grid(orig_raw[:1536])
        for k in (3, 4):
            for y in range(16):
                for x in range(16):
                    self.assertEqual(
                        grid[y][k * 16 + x] != 0,
                        orig_grid[y][k * 16 + x] != 0,
                        f"c{k} silhouette drifted from Scawful orig at ({x},{y})",
                    )

    def test_rom_palette_and_oam_tables(self) -> None:
        # Follower $01 -> OBJ3
        self.assertEqual(self.rom[lorom_to_pc(0x09A8FA)], 0x03)
        # Sprite $76 (Impa NPC) -> $47 (OBJ3); Crystal Maiden $B6 untouched ($58)
        self.assertEqual(self.rom[lorom_to_pc(0x0DB359 + 0x76)], 0x47)
        self.assertEqual(self.rom[lorom_to_pc(0x0DB359 + 0xB6)], 0x58)

        # SpriteMain LW OBJ3B ($1B:D264) & DW OBJ3B ($1B:D2DC) hold exact Classic Sheik Blue
        for addr in (0x1BD264, 0x1BD2DC):
            pc = lorom_to_pc(addr)
            words = struct.unpack_from("<7H", self.rom, pc)
            self.assertEqual(words, SHEIK_BLUE_WORDS, f"OBJ3B mismatch at ${addr:06X}")

        # Adjacent SpriteMain LW OBJ4A ($1B:D272) untouched vs base ROM
        pc4 = lorom_to_pc(0x1BD272)
        self.assertEqual(self.rom[pc4 : pc4 + 14], self.base_rom[pc4 : pc4 + 14])

    def _run_converter_case(self, follower_id: int) -> tuple[ImpaFixture, bytes]:
        fx = self.make_fx()
        grid = sheet_codec.png_to_grid(ROOT / "Data/graphics/spr64.png")
        raw3 = sheet_codec.grid_to_sheet(grid)
        # Load first 32 tiles (768 B = $0300 B) into $7F:4600 (exact Impa follower buffer offset $0600)
        src_tiles = raw3[: 32 * 24]
        for i, b in enumerate(src_tiles):
            fx.put(0x7F4600 + i, b)

        fx.put(0x7EF3CC, follower_id)
        # Set DP $02/$05 = $7F (Decompress bank), DP $08/$0A = canaries
        fx.put(0x02, 0x7F)
        fx.put(0x05, 0x7F)
        fx.word(0x08, 0xCAFE)
        fx.word(0x0A, 0xBEEF)

        # Push DB=$00 onto stack because $00:D465 executes SEP #$30 : PLB : RTL
        fx.put(fx.cpu.sp, 0x00)
        fx.cpu.sp -= 1
        # Push RTL return address ($00:7000) above the saved DB!
        # Wait: $00:D467 pops DB FIRST, then $00:D468 RTL pops 3-byte return address!
        # So stack from bottom (higher addr) to top (lower addr) must be: [ret_bk, ret_hi, ret_lo, saved_db]
        fx.cpu.sp = 0x1FF
        fx.put(0x1FF, 0x00)  # ret bank
        fx.put(0x1FE, 0x6F)  # ret hi
        fx.put(0x1FD, 0xFF)  # ret lo ($6FFF + 1 = $7000)
        fx.put(0x1FC, 0x2C)  # saved DB restored by PLB at $00:D467
        fx.cpu.sp = 0x1FB

        fx.cpu.a = 0x4600
        fx.cpu.y = 0x0020
        fx.cpu.db = 0x00
        fx.cpu.mf = False  # M=16
        fx.cpu.xf = False  # X=16
        fx.cpu.k = 0x00
        fx.cpu.pc = 0xD45F

        for _ in range(200000):
            if ((fx.cpu.k << 16) | fx.cpu.pc) == 0x007000:
                break
            fx.lib.cpu_runOpcode(fx.p)
        else:
            self.fail(f"LoadFollowerGraphics hook did not return (stuck at {fx.cpu.k:02X}:{fx.cpu.pc:04X})")

        self.assertEqual(fx.bad_writes, [])
        self.assertEqual(fx.cpu.sp, 0x1FF)
        self.assertTrue(fx.cpu.mf and fx.cpu.xf, "Must exit M=8, X=8 via $00:D465 SEP #$30")
        self.assertEqual(fx.cpu.db, 0x2C, "PLB at $00:D467 must restore caller DB")
        self.assertEqual(fx.get(0x08) | (fx.get(0x09) << 8), 0xCAFE, "DP $08 clobbered")
        self.assertEqual(fx.get(0x0A) | (fx.get(0x0B) << 8), 0xBEEF, "DP $0A clobbered")
        return fx, src_tiles

    def test_load_follower_gfx_impa_uses_linear_right_pal(self) -> None:
        fx, src_tiles = self._run_converter_case(0x01)
        out_4bpp = bytes(fx.ram[0xB940 : 0xB940 + 32 * 32])
        top_nonzero = 0
        bot_nonzero = 0
        for tidx in range(32):
            src_px = decode_3bpp_tile(src_tiles, tidx * 24)
            dst_px = decode_4bpp_tile(out_4bpp, tidx * 32)
            for y in range(8):
                for x in range(8):
                    sv = src_px[y][x]
                    expected = 0 if sv == 0 else (sv + 8)
                    self.assertEqual(
                        dst_px[y][x],
                        expected,
                        f"Impa RightPal mismatch at tile {tidx} ({x},{y}): src={sv} got={dst_px[y][x]} exp={expected}",
                    )
                    if sv:
                        if tidx < 16:
                            top_nonzero += 1
                        else:
                            bot_nonzero += 1
        self.assertGreater(top_nonzero, 400, "Expected top-row Impa tiles 0..13 in $7E:B940")
        self.assertGreater(bot_nonzero, 400, "Expected bottom-row Impa tiles 16..29 (no $0180 row-skip bug)")

    def test_load_follower_gfx_other_followers_stay_left_pal(self) -> None:
        for fid in (0x04, 0x09):
            fx, src_tiles = self._run_converter_case(fid)
            out_4bpp = bytes(fx.ram[0xB940 : 0xB940 + 32 * 32])
            for tidx in range(32):
                src_px = decode_3bpp_tile(src_tiles, tidx * 24)
                dst_px = decode_4bpp_tile(out_4bpp, tidx * 32)
                for y in range(8):
                    for x in range(8):
                        self.assertEqual(
                            dst_px[y][x],
                            src_px[y][x],
                            f"Follower ${fid:02X} LeftPal mismatch at tile {tidx} ({x},{y})",
                        )

    def test_horse_and_korl_restore_sp3_preserves_classic_sheik_blue(self) -> None:
        for fn_name in ("Horse_RestoreSp3Palette", "KORL_RestoreSp3Palette"):
            fx = self.make_fx()
            fx.put(0x7FF3E8, 0x00)  # Horse_NpcActive = 0
            fx.put(0x15, 0x00)
            # Pre-pollute SP-3[9..15] with Epona brown ($239F)
            for i in range(7):
                fx.word(0x7EC472 + i * 2, 0x239F)
                fx.word(0x7EC672 + i * 2, 0x239F)

            fx.call_jsl(self.labels[fn_name], m8=True, x8=True)
            self.assertEqual(fx.get(0x15), 0x01, f"{fn_name} must increment $15 NMI CGRAM flag")
            for i, exp in enumerate(SHEIK_BLUE_WORDS):
                aux_w = fx.get(0x7EC472 + i * 2) | (fx.get(0x7EC473 + i * 2) << 8)
                live_w = fx.get(0x7EC672 + i * 2) | (fx.get(0x7EC673 + i * 2) << 8)
                self.assertEqual(aux_w, exp, f"{fn_name} aux SP-3[{9+i}] got ${aux_w:04X}, exp ${exp:04X}")
                self.assertEqual(live_w, exp, f"{fn_name} live SP-3[{9+i}] got ${live_w:04X}, exp ${exp:04X}")


if __name__ == "__main__":
    unittest.main()
