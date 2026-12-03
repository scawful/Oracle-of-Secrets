from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

BUILD_DIR = Path(__file__).resolve().parents[1]
GEN_DIR = BUILD_DIR.parent / "Generate"
REPO_ROOT = BUILD_DIR.parents[1]
for _d in (BUILD_DIR, GEN_DIR):
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

import check_rom_pack_overlap as crpo  # noqa: E402
import sheet_table  # noqa: E402


# Valid 1536-byte (0x600) LC-LZ2 empty 3bpp sheet stream (`E7 FF 00 E5 FF 00 FF`).
EMPTY_3BPP_LZ2 = bytes.fromhex("e7ff00e5ff00ff")
# Valid 2048-byte (0x800) LC-LZ2 empty 2bpp sheet stream (`E7 FF 00 E7 FF 00 FF`).
EMPTY_2BPP_LZ2 = bytes.fromhex("e7ff00e7ff00ff")


def _make_synthetic_rom(size: int = 0x400000) -> bytearray:
    """Create a synthetic 4 MiB LoROM with valid base sheet pointers in Bank $0A."""
    rom = bytearray(size)
    # Place valid 3bpp and 2bpp empty LZ2 streams in vanilla Bank $0A (PC 0x050000).
    snes_3bpp = 0x0A8000
    pc_3bpp = sheet_table.pc(snes_3bpp)
    rom[pc_3bpp:pc_3bpp + len(EMPTY_3BPP_LZ2)] = EMPTY_3BPP_LZ2

    snes_2bpp = 0x0A8020
    pc_2bpp = sheet_table.pc(snes_2bpp)
    rom[pc_2bpp:pc_2bpp + len(EMPTY_2BPP_LZ2)] = EMPTY_2BPP_LZ2

    # Uncompressed raw sheets 0x73..0x7E point to Bank $0A PC 0x050100 (0x600 zero bytes).
    snes_raw = 0x0A8100

    bank_pc = sheet_table.pc(sheet_table.TBL_BANK)
    high_pc = sheet_table.pc(sheet_table.TBL_HIGH)
    low_pc = sheet_table.pc(sheet_table.TBL_LOW)
    for g in range(sheet_table.N):
        if 0x73 <= g <= 0x7E:
            ptr = snes_raw
        elif g in (0x71, 0x72, 0xDA, 0xDB, 0xDC, 0xDD, 0xDE):
            ptr = snes_2bpp
        else:
            ptr = snes_3bpp
        rom[bank_pc + g] = (ptr >> 16) & 0xFF
        rom[high_pc + g] = (ptr >> 8) & 0xFF
        rom[low_pc + g] = ptr & 0xFF
    return rom


def _write_wla_sym(path: Path, source_rel: str, entries: list[tuple[int, int, int]]) -> None:
    """Write minimal WLA .sym with [source files], [labels], and [addr-to-line mapping]."""
    lines = [
        "[source files]",
        f"0000 00000000 {source_rel}",
        "",
        "[labels]",
        "63:8000 Kits_Bank63Start",
        "",
        "[addr-to-line mapping]",
    ]
    for bank, addr, lineno in entries:
        lines.append(f"{bank:02X}:{addr:04X} 0000:{lineno:04X}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class RomPackOverlapTest(unittest.TestCase):
    def test_prewrite_guard_rejects_bank_63_kits_overlap(self) -> None:
        with self.assertRaises(crpo.RomPackOverlapError) as ctx:
            crpo.assert_pack_range_safe(0x318000, 0x318EC3, root=REPO_ROOT, label="graveyard_packer")
        self.assertIn("Bank $63", str(ctx.exception))
        self.assertIn("kits.asm", str(ctx.exception))

    def test_prewrite_cli_rejects_fastrom_bank_e3_and_accepts_free_bank(self) -> None:
        rc_fail = crpo.main(["--root", str(REPO_ROOT), "--check-snes", "$E38000..$E384A0"])
        self.assertEqual(rc_fail, 1)

        # Bank $46 (PC 0x230000..0x230100) has no ASM org claims in repo.
        rc_ok = crpo.main(["--root", str(REPO_ROOT), "--check-range", "0x230000..0x230100"])
        self.assertEqual(rc_ok, 0)

    def test_build_audit_catches_bank_63_sheet_clobber_like_b68(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Create minimal ASM source that emits into Bank $63 ($63:8000+)
            kits_rel = "Dungeons/Data/kits/kits.asm"
            kits_path = root / kits_rel
            kits_path.parent.mkdir(parents=True)
            kits_path.write_text("org $638000\nfill $1000\n", encoding="utf-8")

            sym_path = root / "oos168x.sym"
            _write_wla_sym(sym_path, kits_rel, [(0x63, 0x8000, 1), (0x63, 0x8000, 2)])

            # Base ROM packs sheet 0x50 into Bank $63 (SNES $E3:8000, PC 0x318000)
            base_rom = _make_synthetic_rom()
            pc50 = 0x318000
            base_rom[pc50:pc50 + len(EMPTY_3BPP_LZ2)] = EMPTY_3BPP_LZ2
            base_rom[sheet_table.pc(sheet_table.TBL_BANK) + 0x50] = 0xE3
            base_rom[sheet_table.pc(sheet_table.TBL_HIGH) + 0x50] = 0x80
            base_rom[sheet_table.pc(sheet_table.TBL_LOW) + 0x50] = 0x00

            # Compiled ROM has ASM bytes clobbering PC 0x318000
            compiled_rom = bytearray(base_rom)
            compiled_rom[pc50:pc50 + 16] = b"\xAA" * 16

            base_path = root / "base.sfc"
            comp_path = root / "compiled.sfc"
            base_path.write_bytes(base_rom)
            comp_path.write_bytes(compiled_rom)

            rep = crpo.audit_rom_pack_overlaps(
                rom_path=comp_path,
                base_rom_path=base_path,
                symbols_path=sym_path,
                root=root,
            )
            self.assertGreaterEqual(rep["violation_count"], 1)
            reasons = " | ".join(v["reason"] for v in rep["violations"])
            self.assertIn("0x50", reasons)
            self.assertIn("0x63", {v["bank"] for v in rep["violations"]})

    def test_authorized_asm_sheet_override_does_not_false_positive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ov_rel = "Core/Generated/source_sprite_sheets/sheet_overrides.asm"
            ov_path = root / ov_rel
            ov_path.parent.mkdir(parents=True)
            ov_path.write_text("org $478000\ndb $E7,$FF,$00,$E5,$FF,$00,$FF\n", encoding="utf-8")

            sym_path = root / "oos168x.sym"
            _write_wla_sym(sym_path, ov_rel, [(0x47, 0x8000, 1), (0x47, 0x8000, 2)])

            rom = _make_synthetic_rom()
            pc47 = 0x238000
            rom[pc47:pc47 + len(EMPTY_3BPP_LZ2)] = EMPTY_3BPP_LZ2
            # Point sheet 0x81 at $47:8000 (emitted by authorized sheet_overrides.asm)
            rom[sheet_table.pc(sheet_table.TBL_BANK) + 0x81] = 0x47
            rom[sheet_table.pc(sheet_table.TBL_HIGH) + 0x81] = 0x80
            rom[sheet_table.pc(sheet_table.TBL_LOW) + 0x81] = 0x00

            rom_path = root / "compiled.sfc"
            rom_path.write_bytes(rom)

            rep = crpo.audit_rom_pack_overlaps(
                rom_path=rom_path,
                symbols_path=sym_path,
                root=root,
            )
            self.assertEqual(rep["violation_count"], 0, rep["violations"])

    def test_repointed_base_sheet_with_asm_override_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kits_rel = "Dungeons/Data/kits/kits.asm"
            kits_path = root / kits_rel
            kits_path.parent.mkdir(parents=True)
            kits_path.write_text("org $638000\nfill $100\n", encoding="utf-8")

            sym_path = root / "oos168x.sym"
            _write_wla_sym(sym_path, kits_rel, [(0x63, 0x8000, 1), (0x63, 0x8000, 2)])

            base_rom = _make_synthetic_rom()
            pc50 = 0x318000
            base_rom[pc50:pc50 + len(EMPTY_3BPP_LZ2)] = EMPTY_3BPP_LZ2
            base_rom[sheet_table.pc(sheet_table.TBL_BANK) + 0x50] = 0xE3
            base_rom[sheet_table.pc(sheet_table.TBL_HIGH) + 0x50] = 0x80
            base_rom[sheet_table.pc(sheet_table.TBL_LOW) + 0x50] = 0x00

            # Compiled ROM repoints sheet 0x50 safely back to Bank $0A (SNES $0A8000)
            compiled_rom = bytearray(base_rom)
            compiled_rom[sheet_table.pc(sheet_table.TBL_BANK) + 0x50] = 0x0A
            compiled_rom[sheet_table.pc(sheet_table.TBL_HIGH) + 0x50] = 0x80
            compiled_rom[sheet_table.pc(sheet_table.TBL_LOW) + 0x50] = 0x00

            base_path = root / "base.sfc"
            comp_path = root / "compiled.sfc"
            base_path.write_bytes(base_rom)
            comp_path.write_bytes(compiled_rom)

            rep = crpo.audit_rom_pack_overlaps(
                rom_path=comp_path,
                base_rom_path=base_path,
                symbols_path=sym_path,
                root=root,
            )
            self.assertEqual(rep["violation_count"], 0, rep["violations"])

    def test_native_dir_rec_300_allows_lyra_native_loaders_only(self) -> None:
        reg_code = crpo.PackRegion(
            name="native_dir_rec_300",
            kind="native_dir",
            start_pc=0x234000,
            end_pc=0x234C37,
            snes_addr=0x46C000,
            detail="record_id=300 len=3127",
        )
        reg_table = crpo.PackRegion(
            name="native_dir_rec_1",
            kind="native_dir",
            start_pc=0x230000,
            end_pc=0x2300C0,
            snes_addr=0x468000,
            detail="record_id=1 len=192",
        )
        span_loader = crpo.AsmOwnedSpan(
            start_pc=0x234000,
            end_pc=0x234C3A,
            source="Overworld/lyra_native_loaders.asm",
            start_line=104,
            last_line=348,
            kind="sym_slice",
        )
        span_rogue = crpo.AsmOwnedSpan(
            start_pc=0x234000,
            end_pc=0x234100,
            source="Overworld/rogue.asm",
            start_line=1,
            last_line=10,
            kind="sym_slice",
        )
        span_loader_bad = crpo.AsmOwnedSpan(
            start_pc=0x230000,
            end_pc=0x2300C0,
            source="Overworld/lyra_native_loaders.asm",
            start_line=1,
            last_line=10,
            kind="sym_slice",
        )
        self.assertEqual(crpo.check_regions_against_asm_spans([reg_code], [span_loader]), [])
        self.assertEqual(len(crpo.check_regions_against_asm_spans([reg_table], [span_loader_bad])), 1)
        self.assertEqual(len(crpo.check_regions_against_asm_spans([reg_code], [span_rogue])), 1)

    def test_parse_range_spec_and_list_owned_banks_cli(self) -> None:
        self.assertEqual(crpo.parse_range_spec("0x318000..0x31FFFF"), (0x318000, 0x320000))
        self.assertEqual(crpo.parse_range_spec("0x318000+0x400"), (0x318000, 0x318400))
        self.assertEqual(crpo.parse_range_spec("$E38000+0x200", is_snes=True), (0x318000, 0x318200))
        rc = crpo.main(["--root", str(REPO_ROOT), "--list-owned-banks", "--json"])
        self.assertEqual(rc, 0)

    def test_bank_5d_partition_allows_reloc_and_b68_sheets_while_guarding_asm(self) -> None:
        # ASM owns $5D:8000-$5D:9FFF (dungeon_bg_sheets) and $5D:FC00-$5D:FD7F (OOSG tables).
        self.assertEqual(crpo.main(["--root", str(REPO_ROOT), "--check-snes", "$5D8000..$5DA000"]), 1)
        self.assertEqual(crpo.main(["--root", str(REPO_ROOT), "--check-snes", "$5DFC00..$5DFD80"]), 1)
        # Yaze relocation ($5DA000-$5DC000, $5DE000-$5DFC00) and b68.1 base Graveyard slot ($5DC000-$5DE000) are ASM-free.
        self.assertEqual(crpo.main(["--root", str(REPO_ROOT), "--check-snes", "$5DA000..$5DC000"]), 0)
        self.assertEqual(crpo.main(["--root", str(REPO_ROOT), "--check-snes", "$5DE000..$5DFC00"]), 0)
        self.assertEqual(crpo.main(["--root", str(REPO_ROOT), "--check-snes", "$DDC000..$DDDFFF"]), 0)

    def test_colorsub_and_later_bank6d_owners(self) -> None:
        # The split LUT ends before the newer weather and finale code.
        for region, owner in [("$ED8000..$EDCA40", "Overworld/colorsub_lut.asm"),
                              ("$EDDF00..$EDE000", "Overworld/weather_dynamic.asm"),
                              ("$EDE000..$EDF800", "Core/finale_cutscenes.asm")]:
            with self.subTest(region=region):
                start, end = crpo.parse_range_spec(region, is_snes=True)
                with self.assertRaises(crpo.RomPackOverlapError) as blocked:
                    crpo.assert_pack_range_safe(start, end, root=REPO_ROOT)
                self.assertIn(owner, str(blocked.exception))

    def test_colorsub_only_reserves_its_compact_lut(self) -> None:
        # Later owners may use ColorSub's former regions. Verify the LUT's
        # own footprint separately from the whole-repository pre-write check.
        spans = [span for span in crpo.collect_asm_owned_spans(root=REPO_ROOT)
                 if span.source == "Overworld/colorsub_lut.asm"]
        self.assertTrue(spans)
        for start, end in [(0x36CB00, 0x370000), (0x370000, 0x3F0000),
                           (0x34C000, 0x350000), (0x364000, 0x368000)]:
            self.assertFalse(any(s.start_pc < end and start < s.end_pc for s in spans))

    def test_sky_and_mirror_reserved_padding_is_protected(self) -> None:
        for pc, owner in [(0x100900, "Dungeons/mirror_shield_light.asm"),
                          (0x1028FF, "Dungeons/mirror_shield_light.asm"),
                          (0x2C6000, "Dungeons/sky_elevation.asm"),
                          (0x2C6FFF, "Dungeons/sky_elevation.asm")]:
            with self.subTest(pc=hex(pc)):
                with self.assertRaises(crpo.RomPackOverlapError) as blocked:
                    crpo.assert_pack_range_safe(pc, pc + 1, root=REPO_ROOT)
                self.assertIn(owner, str(blocked.exception))


if __name__ == "__main__":
    unittest.main()
