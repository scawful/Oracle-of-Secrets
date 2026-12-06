#!/usr/bin/env python3
"""Unit and LakeSNES compiled 65816 CPU tests for Eon Abyss indoor enemies.

Covers:
  1. Layer B generator parity (`gen_abyss_gbc_sprites.py --check`), LZ2 bounds,
     and strict `$69:9000..$69:BFFF` / `$6B:F000..$6B:FFFF` bank placement.
  2. Layer A stager (`stage_abyss_indoor_enemies_20261122.py`) dry-run, write,
     cold readback, idempotency, shared-stream guard, and protected-path refusal.
  3. Real `asar` assembly + LakeSNES 65816 execution of `Core/gfx_sheet_table.asm`
     (`GfxSheet_GetPtr_Spr`, `GfxSheet_GetPtr_SprCA`) and `Dungeons/abyss_gbc_sprites.asm`
     (`Oracle_AbyssGbc_RemapSpr`, `Oracle_AbyssGbc_SprTail`), verifying:
       - Strict `$1B != 0 && $7EF3CA == $40` indoor Eon Abyss gate
       - Passthrough on LW (`$00`), SW (`$80`), outdoors (`$1B == 0`), and non-target sheets
       - `Eon Owl` `DB=$00` and `Y`-rewrite preservation on `GfxSheet_GetPtr_SprCA`
       - `Y=$FF` empty sentinel on `GfxSheet_GetPtr_SprCA`
       - Zero emission in reserved `$6B:8000..$6B:EFFF` and Bank `$2C`
"""
from __future__ import annotations

import ctypes as C
import json
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "Tests"
GEN_DIR = ROOT / "Scripts" / "Generate"
PROP_DIR = ROOT / "Scripts" / "Proposals"
TOOLS_DIR = ROOT / "Scripts" / "Tools"
for p in (TESTS_DIR, GEN_DIR, PROP_DIR, TOOLS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
import gen_abyss_gbc_sprites as gags  # noqa: E402
import lz2  # noqa: E402
import scene_intent_common as sic  # noqa: E402
import sheet_codec  # noqa: E402
import stage_abyss_indoor_enemies_20261122 as stager  # noqa: E402
from test_abyss_gbc_interiors import _build_cpu_lib  # noqa: E402

ABYSS_SPR_DATA = ROOT / "Dungeons" / "Data" / "abyss_gbc_sprites"
TARGET_SHEETS = (0x8F, 0x91, 0x92, 0x93, 0x98, 0x9A, 0x9C, 0x9F, 0xC5, 0xC6)
SPR_OFFSET = 0x73


def _snes_to_pc(addr: int) -> int:
    bank, offset = (addr >> 16) & 0x7F, addr & 0xFFFF
    assert offset >= 0x8000, f"Not LoROM upper bank: ${addr:06X}"
    return (bank << 15) | (offset & 0x7FFF)


def _assemble_sprite_remap_harness(folder: Path) -> tuple[bytes, dict[str, int]]:
    """Compile real Core/gfx_sheet_table.asm + Dungeons/abyss_gbc_sprites.asm."""
    folder.mkdir(parents=True, exist_ok=True)
    image = bytearray(b"\xFF" * 0x400000)

    # Seed distinct baseline pointers into vanilla $00:CF80 / $00:D05F / $00:D13E ($DF rows)
    for idx in range(0xDF):
        bank = 0x10 + (idx & 0x0F)
        hi = 0x80 + (idx >> 4)
        lo = idx & 0xFF
        image[_snes_to_pc(0x00CF80) + idx] = bank
        image[_snes_to_pc(0x00D05F) + idx] = hi
        image[_snes_to_pc(0x00D13E) + idx] = lo

    # Clear OOSG meta ($0F:FED0..$0F:FEEF)
    oosg_pc = _snes_to_pc(0x0FFED0)
    image[oosg_pc : oosg_pc + 32] = b"\xFF" * 32

    # Seed vanilla Bank $09 Sprite_KillSelf tail targets ($09:F1FF, $09:F203, $09:F24A)
    # $09:F1FF: A5 1B (LDA $1B) D0 47 (BNE $09F24A)
    # $09:F203: 9E D0 0D (STZ $0DD0,X) A9 FF (LDA #$FF) 9D C0 0B (STA $0BC0,X) 6B (RTL)
    # $09:F24A: 6B (RTL)
    f1ff_pc = _snes_to_pc(0x09F1FF)
    image[f1ff_pc : f1ff_pc + 13] = bytes.fromhex("A5 1B D0 47 9E D0 0D A9 FF 9D C0 0B 6B")
    image[_snes_to_pc(0x09F24A)] = 0x6B

    rom_path = folder / "spr_fixture.sfc"
    rom_path.write_bytes(image)

    asm_path = folder / "harness.asm"
    asm_path.write_text(
        "lorom\n"
        "!DISABLE_SPRITES = 0\n"
        "!DISABLE_DUNGEON = 0\n"
        "org $288000\n"
        "Oracle_AbyssGbc_RemapBg:\n"
        "  RTL\n"
        "org $6A9100\n"
        "Oracle_EonOwl_ArrivalSheet:\n"
        "  ; Assert DB=$00 and M=8, X=8 on entry by writing $7E0260 via absolute (DB-sensitive) + recording P/DB\n"
        "  PHP\n"
        "  PLA\n"
        "  STA.l $7E0262\n"       # P flags on entry (bit5=M, bit4=X)
        "  PHB : PLA\n"
        "  STA.l $7E0263\n"       # DB on entry (must be $00)
        "  LDA.b #$42 : STA.w $0260\n"  # writes $00:0260 only when DB==$00
        "  LDA.l $7E0261 : BEQ .no_owl_swap\n"
        "    LDY.b #$3F\n"       # Eon Owl selector swaps Y -> $3F
        ".no_owl_swap:\n"
        "  RTL\n"
        "\n"
        f'incsrc "{(ROOT / "Core" / "gfx_sheet_table.asm").as_posix()}"\n'
        "\n"
        "org $2C8000\n"
        "Test_Bank2C_Before:\n"
        "namespace Oracle\n"
        f'incsrc "{(ROOT / "Dungeons" / "abyss_gbc_sprites.asm").as_posix()}"\n'
        "namespace off\n"
        "assert pc() == Test_Bank2C_Before, \"abyss_gbc_sprites leaked Bank $2C\"\n",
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


def _make_synthetic_layer_a_rom() -> bytes:
    """Build a minimal 4MB LoROM image containing exact pre-stage headers, blocksets, and Bank $09 streams."""
    rom = bytearray(b"\xFF" * 0x400000)
    # Seed 3-byte room header ptr at PC 0x00B5DD ($22:8000 -> PC 0x110000) + bank at PC 0x00B5E7
    rom[sic.PC_ROOM_HEADER_PTR] = 0x00
    rom[sic.PC_ROOM_HEADER_PTR + 1] = 0x80
    rom[sic.PC_ROOM_HEADER_PTR + 2] = 0x22
    rom[sic.PC_ROOM_HEADER_BANK] = 0x22
    # Room header pointer table at PC 0x110000 (296 rooms * 2 bytes), headers at 0x110280 + rid*14
    for rid in range(296):
        hdr_pc = 0x110280 + rid * 14
        snes_off = 0x8000 + (hdr_pc - 0x110000)
        struct.pack_into("<H", rom, 0x110000 + rid * 2, snes_off)
        rom[hdr_pc + 3] = 0x05  # harmless default spriteset

        # Unique default empty sprite stream in Bank $09 starting at 0x04DC00 + rid*2
        stream_pc = 0x04DC00 + rid * 2
        struct.pack_into("<H", rom, stager.ROOMS_SPRITE_PTR_PC + rid * 2, 0x8000 + (stream_pc - 0x048000))
        rom[stream_pc] = 0x00
        rom[stream_pc + 1] = 0xFF

    # Seed unused blocksets 0x35..0x38 (eff 0x75..0x78) as zeros
    for ss, spec in stager.SPRITESET_PATCHES.items():
        pc = stager.SPRITE_BLOCKSET_PC + spec["eff"] * 4
        rom[pc : pc + 4] = b"\x00\x00\x00\x00"

    # Seed target rooms with exact before_ss and unshared Bank $09 before_streams
    cursor_pc = 0x04E400
    for rid, spec in stager.ROOM_PATCHES.items():
        hdr_pc = 0x110280 + rid * 14
        rom[hdr_pc + 3] = spec["before_ss"]
        if spec["before_stream"] is not None:
            b = spec["before_stream"]
            struct.pack_into(
                "<H",
                rom,
                stager.ROOMS_SPRITE_PTR_PC + rid * 2,
                0x8000 + (cursor_pc - 0x048000),
            )
            rom[cursor_pc : cursor_pc + len(b)] = b
            cursor_pc += len(b)

    return bytes(rom)


class AbyssIndoorEnemiesGeneratorTests(unittest.TestCase):
    def test_gen_check_passes_and_data_valid(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(GEN_DIR / "gen_abyss_gbc_sprites.py"), "--check"],
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        manifest = json.loads((ABYSS_SPR_DATA / "sprites.json").read_text(encoding="utf-8"))
        self.assertEqual(
            [int(e["sheet_id"], 16) for e in manifest["sheets"]],
            list(TARGET_SHEETS),
        )
        self.assertLessEqual(
            manifest["data_region"]["used_bytes"],
            gags.DATA_MAX_BYTES,
        )
        for e in manifest["sheets"]:
            lz2_bytes = (ROOT / e["lz2_path"]).read_bytes()
            raw, _ = lz2.decompress(lz2_bytes)
            self.assertEqual(len(raw), 1536)
            grid = sheet_codec.sheet_to_grid(raw)
            self.assertEqual((len(grid), len(grid[0])), (32, 128))

    def test_failed_build_preserves_previous_sheets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data_dir = root / "Dungeons/Data/abyss_gbc_sprites"
            data_dir.mkdir(parents=True)
            existing = data_dir / "sheet_93.txt"
            existing.write_bytes(b"previous output")
            rom = root / "fixture.sfc"
            rom.write_bytes(bytes(0x120000))
            # Sheet 93 is vanilla. An edit on the last sheet (9F) is illegal.
            def change_first_pixel(grid):
                grid[0][0] = 1

            with patch.multiple(gags, REPO_ROOT=root, DATA_DIR=data_dir,
                                ASM_DATA_PATH=data_dir / "sheets.asm", MANIFEST_PATH=data_dir / "sprites.json",
                                TARGET_SHEETS=(0x93, 0x9F),
                                BUILDERS={0x93: lambda grid: None, 0x9F: change_first_pixel}), \
                 patch.object(gags.sheet_table, "decomp", return_value=(bytes(1536), 0)):
                with self.assertRaisesRegex(ValueError, "0x9F.*vanilla"):
                    gags.cmd_build(rom, None)
            self.assertEqual(list(data_dir.iterdir()), [existing])
            self.assertEqual(existing.read_bytes(), b"previous output")

    def test_asm_strict_bank_boundaries_declared(self) -> None:
        asm = (ROOT / "Dungeons" / "abyss_gbc_sprites.asm").read_text(encoding="utf-8")
        self.assertIn("org $6BF000", asm)
        self.assertIn("assert pc() <= $6BF200", asm)
        self.assertIn("LDA.l $7E001B : BEQ", asm)
        self.assertIn("LDA.l $7EF3CA : CMP.b #$40 : BNE", asm)


class AbyssIndoorEnemiesStagerTests(unittest.TestCase):
    def test_dry_run_write_readback_idempotency_and_shared_guards(self) -> None:
        base_rom = _make_synthetic_layer_a_rom()
        with tempfile.TemporaryDirectory(prefix="oos-abyss-enm-stage-") as tmp:
            td = Path(tmp)
            in_path = td / "base.sfc"
            out_path = td / "staged.sfc"
            bak_path = td / "rollback.sfc"
            in_path.write_bytes(base_rom)

            # Dry-run leaves no output and reports changes
            dry_out, dry_rep = stager.stage_rom(base_rom, verify_only=True)
            self.assertEqual(dry_out, base_rom)
            self.assertFalse(dry_rep["idempotent_noop"])

            # CLI --write --verify-readback + rollback
            proc = subprocess.run(
                [
                    sys.executable,
                    str(PROP_DIR / "stage_abyss_indoor_enemies_20261122.py"),
                    "--rom",
                    str(in_path),
                    "--write",
                    "--output",
                    str(out_path),
                    "--rollback",
                    str(bak_path),
                    "--verify-readback",
                ],
                capture_output=True,
                text=True,
                cwd=ROOT,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(bak_path.read_bytes(), base_rom)
            rep = json.loads(proc.stdout)
            self.assertTrue(rep["readback"]["ok"])
            self.assertFalse(rep["idempotent_noop"])

            # Preserves shared LW rooms (all untouched except 0x11E ss fix, 0x11E stream untouched)
            staged_bytes = out_path.read_bytes()
            for lw_rid in stager.SHARED_LW_ROOMS:
                if lw_rid == 0x11E:
                    continue
                hdr_pc = 0x110280 + lw_rid * 14
                self.assertEqual(staged_bytes[hdr_pc + 3], 0x05)

            # Idempotent second write
            _, idem_rep = stager.stage_rom(staged_bytes, verify_only=False)
            self.assertTrue(idem_rep["idempotent_noop"])

    def test_refuses_protected_paths_and_shared_sprite_streams(self) -> None:
        for bad in (
            Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc"),
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"),
            Path("/Users/scawful/Zelda/DevBuilds/test.sfc"),
            Path("/tmp/codex-test-2026/rom.sfc"),
        ):
            with self.assertRaises(PermissionError):
                stager.ensure_writable_target_safe(bad)

        bad_rom = bytearray(_make_synthetic_layer_a_rom())
        # Point room 0x001 at 0x03D's sprite pointer to simulate sharing
        ptr_03d = struct.unpack_from("<H", bad_rom, stager.ROOMS_SPRITE_PTR_PC + 0x03D * 2)[0]
        struct.pack_into("<H", bad_rom, stager.ROOMS_SPRITE_PTR_PC + 0x001 * 2, ptr_03d)
        with self.assertRaisesRegex(ValueError, "shared"):
            stager.stage_rom(bytes(bad_rom))


class AbyssIndoorEnemiesCompiled65816Tests(unittest.TestCase):
    _tmpdir: tempfile.TemporaryDirectory[str]
    _lib: C.CDLL
    _rom: bytes
    _labels: dict[str, int]

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory(prefix="oos-abyss-spr-65816-")
        base = Path(cls._tmpdir.name)
        cls._lib = _build_cpu_lib(base)
        cls._rom, cls._labels = _assemble_sprite_remap_harness(base / "asm")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def _new_fixture(self) -> Fixture:
        return Fixture(self._lib, self._rom, self._labels)

    def test_bank69_and_bank6b_exact_bounds(self) -> None:
        self.assertGreaterEqual(self._labels["Oracle_AbyssGbcSpr_Bank6BStart"], 0x6BF000)
        self.assertLessEqual(self._labels["Oracle_AbyssGbcSpr_Bank6BEnd"], 0x6C0000)
        self.assertEqual(self._labels["Oracle_AbyssGbcSpr_DataStart"], 0x699000)
        self.assertLessEqual(self._labels["Oracle_AbyssGbcSpr_DataEnd"], 0x69B000)
        self.assertEqual(self._labels["Oracle_AbyssGbcSpr_Bank72Start"], 0x72F700)
        self.assertLessEqual(self._labels["Oracle_AbyssGbcSpr_Bank72End"], 0x730000)
        self.assertEqual(self._labels["Oracle_AbyssGbcSpr_Bank6AStart"], 0x6A8800)
        self.assertLessEqual(self._labels["Oracle_AbyssGbcSpr_Bank6AEnd"], 0x6A9000)
        for name, addr in self._labels.items():
            if "AbyssGbc" in name and (addr >> 16) == 0x6B:
                self.assertGreaterEqual(addr, 0x6BF000, f"{name} encroached below $6BF000: ${addr:06X}")

    def _call_get_ptr(
        self,
        f: Fixture,
        func: str,
        rel_sheet: int,
        indoors: int,
        world: int,
        *,
        owl_swap: int = 0,
    ) -> tuple[int, int, int]:
        f.write(0x7E001B, indoors)
        f.write(0x7EF3CA, world)
        f.write(0x7E0260, 0x00)
        f.write(0x7E0261, owl_swap)
        f.cpu.db = 0x00
        f.cpu.d = 0x0000
        f.cpu.x = 0x34
        f.cpu.y = rel_sheet & 0xFF
        f.cpu.mf = True
        f.cpu.xf = True
        f.cpu.sp = 0x01FF
        addr = self._labels[func]
        f.cpu.k = addr >> 16
        f.cpu.pc = addr & 0xFFFF
        # Push RTL target $23:7000
        f.put(0x01FF, addr >> 16)
        f.put(0x01FE, 0x6F)
        f.put(0x01FD, 0xFF)
        f.cpu.sp = 0x01FC
        for _ in range(5000):
            cur = (f.cpu.k << 16) | f.cpu.pc
            if cur == (addr & 0xFF0000) | 0x7000:
                self.assertEqual(f.cpu.sp, 0x01FF)
                self.assertTrue(f.cpu.mf and f.cpu.xf)
                self.assertEqual(f.cpu.x, 0x34)
                self.assertEqual(f.cpu.d, 0x0000)
                dp_base = 0x00C8 if func == "GfxSheet_GetPtr_SprCA" else 0x0000
                ptr = f.read(dp_base) | (f.read(dp_base + 1) << 8) | (f.read(dp_base + 2) << 16)
                return f.cpu.a & 0xFF, ptr, f.cpu.y & 0xFF
            f.lib.cpu_runOpcode(f.p)
        self.fail(f"{func} exceeded cycle cap")

    def _baseline_ptr(self, global_sheet: int) -> int:
        pc = _snes_to_pc(0x23FD00)
        b = self._rom[pc + global_sheet]
        h = self._rom[pc + 0x100 + global_sheet]
        l = self._rom[pc + 0x200 + global_sheet]
        return (b << 16) | (h << 8) | l

    def test_abyss_indoor_gate_and_remapping(self) -> None:
        f = self._new_fixture()
        for func in ("GfxSheet_GetPtr_Spr", "GfxSheet_GetPtr_SprCA"):
            for sid in TARGET_SHEETS:
                rel = sid - SPR_OFFSET
                expected_label = f"Oracle_AbyssGbcSpr_Sheet_{sid:02X}"
                expected_snes = self._labels[expected_label]
                # Active ONLY when $1B != 0 && $7EF3CA == $40
                a_bank, ptr, y_out = self._call_get_ptr(f, func, rel, indoors=1, world=0x40)
                self.assertEqual(ptr, expected_snes, f"{func} sid=0x{sid:02X}")
                self.assertEqual(a_bank, (expected_snes >> 16) & 0xFF)
                self.assertEqual(y_out, rel)

                # Untouched in LW indoors, SW indoors, Abyss outdoors, LW outdoors
                base_ptr = self._baseline_ptr(sid)
                for ind, wrl in ((1, 0x00), (1, 0x80), (0, 0x40), (0, 0x00)):
                    a_b, p_out, y_pass = self._call_get_ptr(f, func, rel, indoors=ind, world=wrl)
                    self.assertEqual(p_out, base_ptr, f"{func} gated off ind={ind} world=0x{wrl:02X}")
                    self.assertEqual(a_b, (base_ptr >> 16) & 0xFF)
                    self.assertEqual(y_pass, rel)

            # Non-remapped sprite sheets stay untouched even in Abyss indoors
            for non_target in (0x73, 0x82, 0xB0, 0xC7):
                rel = non_target - SPR_OFFSET
                base_ptr = self._baseline_ptr(non_target)
                a_b, p_out, y_pass = self._call_get_ptr(f, "GfxSheet_GetPtr_SprCA", rel, indoors=1, world=0x40)
                self.assertEqual(p_out, base_ptr)
                self.assertEqual(a_b, (base_ptr >> 16) & 0xFF)
                self.assertEqual(y_pass, rel)

    def test_sprca_eon_owl_db00_and_empty_sentinel_preserved(self) -> None:
        f = self._new_fixture()
        # With owl_swap=1 on Y=0, EonOwl sees DB=$00, M=8, X=8 and swaps Y -> $3F (global $B2)
        a_b, p_out, y_out = self._call_get_ptr(
            f, "GfxSheet_GetPtr_SprCA", 0x00, indoors=0, world=0x00, owl_swap=1
        )
        self.assertEqual(f.read(0x7E0260), 0x42, "EonOwl DB=$00 contract broken")
        self.assertEqual(f.read(0x7E0263), 0x00, "EonOwl DB != $00 on entry")
        self.assertEqual(f.read(0x7E0262) & 0x30, 0x30, "EonOwl M/X != 8-bit on entry")
        self.assertEqual(y_out, 0x3F)
        self.assertEqual(p_out, self._baseline_ptr(0x3F + SPR_OFFSET))
        self.assertEqual(a_b, (p_out >> 16) & 0xFF)

        # Y=$FF returns GfxSheet_EmptyStream in $C8-$CA
        a_empty, p_empty, _ = self._call_get_ptr(
            f, "GfxSheet_GetPtr_SprCA", 0xFF, indoors=1, world=0x40
        )
        self.assertEqual(p_empty, self._labels["GfxSheet_EmptyStream"])
        self.assertEqual(a_empty, 0x23)

    def _call_offscreen_guard(
        self,
        f: Fixture,
        *,
        slot: int,
        spr_type: int,
        subtype: int,
        room_idx: int,
        spr_caa: int,
        indoors: int,
        world: int,
    ) -> tuple[int, int]:
        f.write(0x7E001B, indoors)
        f.write(0x7EF3CA, world)
        f.write(0x7E0E20 + slot, spr_type)
        f.write(0x7E0E30 + slot, subtype)
        f.write(0x7E0BC0 + slot, room_idx)
        f.write(0x7E0CAA + slot, spr_caa)
        f.write(0x7E0DD0 + slot, 0x09)
        f.cpu.db = 0x06
        f.cpu.d = 0x0000
        f.cpu.x = slot & 0xFF
        f.cpu.y = 0x55
        f.cpu.mf = True
        f.cpu.xf = True
        f.cpu.k = 0x09
        f.cpu.pc = 0xF1F8
        f.put(0x01FF, 0x06)
        f.put(0x01FE, 0x70)
        f.put(0x01FD, 0x00)
        f.cpu.sp = 0x01FC
        for _ in range(2000):
            if (f.cpu.k << 16) | f.cpu.pc == 0x067001:
                self.assertEqual(f.cpu.sp, 0x01FF)
                self.assertTrue(f.cpu.mf and f.cpu.xf)
                self.assertEqual(f.cpu.x, slot & 0xFF)
                self.assertEqual(f.cpu.y, 0x55)
                return f.read(0x7E0DD0 + slot), f.read(0x7E0BC0 + slot)
            f.lib.cpu_runOpcode(f.p)
        self.fail("AbyssGbc_OffscreenGuard exceeded cycle cap")

    def test_offscreen_guard_abyss_indoor_only(self) -> None:
        f = self._new_fixture()
        # Room-placed target GBC custom enemies survive offscreen strictly indoors in Eon Abyss
        for idx, spr_id in enumerate((0x05, 0x08, 0x2C, 0xB4, 0xCC), start=1):
            st, bc0 = self._call_offscreen_guard(
                f, slot=idx, spr_type=spr_id, subtype=0x00, room_idx=idx,
                spr_caa=0x40, indoors=1, world=0x40,
            )
            self.assertEqual((st, bc0), (0x09, idx), f"Abyss indoor enemy 0x{spr_id:02X} despawned")

        # Goriya boomerang (subtype 1) and dynamically spawned children ($0BC0=$FF) stay vanilla
        st_boom, bc0_boom = self._call_offscreen_guard(
            f, slot=2, spr_type=0x2C, subtype=0x01, room_idx=0x02,
            spr_caa=0x40, indoors=1, world=0x40,
        )
        self.assertEqual((st_boom, bc0_boom), (0x00, 0xFF))
        st_dyn, bc0_dyn = self._call_offscreen_guard(
            f, slot=3, spr_type=0x08, subtype=0x00, room_idx=0xFF,
            spr_caa=0x40, indoors=1, world=0x40,
        )
        self.assertEqual((st_dyn, bc0_dyn), (0x00, 0xFF))

        # LW indoors, SW indoors, and Overworld keep exact vanilla behavior
        for ind, wrl in ((1, 0x00), (1, 0x80), (0, 0x40), (0, 0x00)):
            st_off, bc0_off = self._call_offscreen_guard(
                f, slot=4, spr_type=0x05, subtype=0x00, room_idx=0x04,
                spr_caa=0x40, indoors=ind, world=wrl,
            )
            self.assertEqual((st_off, bc0_off), (0x00, 0xFF), f"ind={ind} world=0x{wrl:02X}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
