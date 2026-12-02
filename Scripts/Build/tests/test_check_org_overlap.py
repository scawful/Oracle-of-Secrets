#!/usr/bin/env python3
"""Unit and regression tests for Scripts/Build/check_org_overlap.py and jump_feather Bank $5F guard."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_BUILD = ROOT / "Scripts/Build"
if str(SCRIPTS_BUILD) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_BUILD))

import check_org_overlap  # noqa: E402


def _assemble_fixture(
    workdir: Path,
    files: dict[str, str | bytes],
    entry: str = "main.asm",
) -> tuple[Path, Path]:
    """Write fixture ASM/binary files, assemble a 4 MiB LoROM image with asar, return (rom, sym)."""
    for rel, content in files.items():
        dest = workdir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            dest.write_bytes(content)
        else:
            dest.write_text(content, encoding="utf-8")

    rom_path = workdir / "test.sfc"
    sym_path = workdir / "test.sym"
    # 4 MiB LoROM image covering Banks $00-$7F
    rom_path.write_bytes(bytes(0x400000))
    cmd = [
        "asar",
        "--no-title-check",
        "--fix-checksum=off",
        "--symbols=wla",
        f"--symbols-path={sym_path}",
        str(workdir / entry),
        str(rom_path),
    ]
    res = subprocess.run(cmd, cwd=workdir, capture_output=True, text=True)
    if res.returncode != 0:
        raise AssertionError(
            f"asar failed unexpectedly (rc={res.returncode}):\n{res.stdout}\n{res.stderr}"
        )
    return rom_path, sym_path


class TestCheckOrgOverlap(unittest.TestCase):
    def test_clean_disjoint_org_slices_pass(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-org-clean-") as td:
            wd = Path(td)
            _, sym = _assemble_fixture(
                wd,
                {
                    "main.asm": (
                        "lorom\n"
                        "incsrc \"overworld_a.asm\"\n"
                        "incsrc \"wayward_b.asm\"\n"
                        "incsrc \"bank69.asm\"\n"
                    ),
                    "overworld_a.asm": (
                        "org $34B7FC\n"
                        "JSL $008000 ; 4 B -> $34B7FC..$34B7FF\n"
                    ),
                    "wayward_b.asm": (
                        "org $34B800\n"
                        "WaywardStart:\n"
                        "  LDA.b #$01\n"
                        "  RTS\n"
                    ),
                    "bank69.asm": (
                        "org $698000\n"
                        "  incbin \"blob.bin\":$10..$50 ; 64 B -> $698000..$69803F\n"
                        "org $698040\n"
                        "  RTS\n"
                    ),
                    "blob.bin": bytes(range(128)),
                },
            )
            slices, violations = check_org_overlap.check_org_overlaps(sym, root=wd)
            self.assertEqual(violations, [], [v.format_diagnostic() for v in violations])
            self.assertEqual(len(slices), 4)

            cli = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_BUILD / "check_org_overlap.py"),
                    "--symbols",
                    str(sym),
                    "--root",
                    str(wd),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(cli.returncode, 0, cli.stderr)
            self.assertIn("No unexpected org byte-span overlaps", cli.stdout)

    def test_pushpc_bank0d_hop_and_symbolic_hook_allowed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-org-hook-") as td:
            wd = Path(td)
            _, sym = _assemble_fixture(
                wd,
                {
                    "main.asm": (
                        "lorom\n"
                        "incsrc \"sprite.asm\"\n"
                        "incsrc \"hook.asm\"\n"
                    ),
                    "sprite.asm": (
                        "org $308000\n"
                        "BaseFunc:\n"
                        "  LDA.b #$00\n"
                        "  STA.w $0100\n"
                        "  RTS\n"
                        "pushpc\n"
                        "org $0DB080\n"
                        "  db $84\n"
                        "pullpc\n"
                        "  NOP\n"
                        "  RTL\n"
                    ),
                    "hook.asm": (
                        "pushpc\n"
                        "org BaseFunc\n"
                        "  JML Target\n"
                        "pullpc\n"
                        "org $308200\n"
                        "Target:\n"
                        "  RTL\n"
                    ),
                },
            )
            _, violations = check_org_overlap.check_org_overlaps(sym, root=wd)
            self.assertEqual(violations, [], [v.format_diagnostic() for v in violations])

    def test_injected_34b800_overrun_fails_with_exact_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-org-34b800-") as td:
            wd = Path(td)
            _, sym = _assemble_fixture(
                wd,
                {
                    "main.asm": (
                        "lorom\n"
                        "incsrc \"overworld_overrun.asm\"\n"
                        "incsrc \"wayward_slice.asm\"\n"
                    ),
                    "overworld_overrun.asm": (
                        "org $34B700\n"
                        "  fillbyte $EA\n"
                        "  fill $200 ; $34B700..$34B8FF (overruns $34B800!)\n"
                    ),
                    "wayward_slice.asm": (
                        "; Comment header\n"
                        "org $34B800\n"
                        "WaywardEntry:\n"
                        "  LDA.b #$42\n"
                        "  RTS\n"
                    ),
                },
            )
            _, violations = check_org_overlap.check_org_overlaps(sym, root=wd)
            self.assertEqual(len(violations), 1)
            diag = violations[0].format_diagnostic()
            self.assertIn("Bank $34", diag)
            self.assertIn("$34B800..$34B802", diag)
            self.assertIn("3 B", diag)
            self.assertIn("overworld_overrun.asm:3", diag)
            self.assertIn("wayward_slice.asm:4", diag)

            cli = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_BUILD / "check_org_overlap.py"),
                    "--symbols",
                    str(sym),
                    "--root",
                    str(wd),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(cli.returncode, 1)
            self.assertIn("$34B800", cli.stderr)
            self.assertIn("wayward_slice.asm:4", cli.stderr)

    def test_injected_incbin_and_bank5f_overlaps_fail(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-org-incbin-") as td:
            wd = Path(td)
            _, sym = _assemble_fixture(
                wd,
                {
                    "main.asm": (
                        "lorom\n"
                        "incsrc \"soaring_stub.asm\"\n"
                        "incsrc \"feather_stub.asm\"\n"
                        "incsrc \"bank69_incbin.asm\"\n"
                    ),
                    "soaring_stub.asm": (
                        "org $5FE7F0\n"
                        "  fill $20 ; reaches $5FE80F past $5FE800\n"
                    ),
                    "feather_stub.asm": (
                        "org $5FE800\n"
                        "  RTL\n"
                    ),
                    "bank69_incbin.asm": (
                        "org $698000\n"
                        "  incbin \"art.4bpp\" ; 4096 B -> $698000..$698FFF\n"
                        "org $698800\n"
                        "  db $11, $22\n"
                    ),
                    "art.4bpp": bytes(4096),
                },
            )
            _, violations = check_org_overlap.check_org_overlaps(sym, root=wd)
            self.assertEqual(len(violations), 2, [v.format_diagnostic() for v in violations])
            diags = "\n".join(v.format_diagnostic() for v in violations)
            self.assertIn("Bank $5F", diags)
            self.assertIn("$5FE800", diags)
            self.assertIn("Bank $69", diags)
            self.assertIn("$698800", diags)

    def test_injected_fastrom_mirror_and_exact_byte_collisions_fail(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-org-fastrom-") as td:
            wd = Path(td)
            _, sym = _assemble_fixture(
                wd,
                {
                    "main.asm": (
                        "lorom\n"
                        "org $2E8000\n"
                        "  fill $100\n"
                        "org $AE8080 ; FastROM mirror of $2E8080!\n"
                        "  RTS\n"
                        "org $319000\n"
                        "  db $AA\n"
                        "org $319000 ; Same-PC zero-jump re-org!\n"
                        "  db $BB\n"
                    ),
                },
            )
            _, violations = check_org_overlap.check_org_overlaps(sym, root=wd)
            self.assertEqual(len(violations), 2, [v.format_diagnostic() for v in violations])
            diags = "\n".join(v.format_diagnostic() for v in violations)
            self.assertIn("$2E8080", diags)
            self.assertIn("$319000", diags)

    def test_double_override_in_gfx_sheet_table_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-org-table-") as td:
            wd = Path(td)
            _, sym = _assemble_fixture(
                wd,
                {
                    "Core/gfx_sheet_table.asm": (
                        "org $23FC00\n"
                        "  fill $100\n"
                        "  fill $300 ; $23FD00..$23FFFF\n"
                    ),
                    "override_a.asm": (
                        "org $23FD82\n"
                        "  db $44\n"
                    ),
                    "override_b.asm": (
                        "org $23FD82 ; second override collides with override_a!\n"
                        "  db $55\n"
                    ),
                    "main.asm": (
                        "lorom\n"
                        "incsrc \"Core/gfx_sheet_table.asm\"\n"
                        "incsrc \"override_a.asm\"\n"
                        "incsrc \"override_b.asm\"\n"
                    ),
                },
            )
            _, violations = check_org_overlap.check_org_overlaps(sym, root=wd)
            # override_a/override_b vs Core/gfx_sheet_table.asm are permitted,
            # but override_a vs override_b MUST fail!
            self.assertEqual(len(violations), 1, [v.format_diagnostic() for v in violations])
            self.assertIn("override_a.asm", violations[0].format_diagnostic())
            self.assertIn("override_b.asm", violations[0].format_diagnostic())

    def test_consecutive_same_line_macro_symbolic_orgs_do_not_coalesce(self) -> None:
        """Back-to-back single-org macro calls (like %Hook_Vanilla_Main) must not merge into one span."""
        with tempfile.TemporaryDirectory(prefix="oos-org-macro-repeat-") as td:
            wd = Path(td)
            _, sym = _assemble_fixture(
                wd,
                {
                    "macros.asm": (
                        "macro HookSlot(id, target)\n"
                        "{\n"
                        "  pushpc\n"
                        "  org $069283+(<id>*2)\n"
                        "  dw $FFF8\n"
                        "  org TableBase+(<id>*3)\n"
                        "  dl <target>\n"
                        "  pullpc\n"
                        "}\n"
                        "endmacro\n"
                    ),
                    "main.asm": (
                        "lorom\n"
                        'incsrc "macros.asm"\n'
                        "org $308000\n"
                        "TableBase:\n"
                        "  fill $300\n"
                        "HandlerA: RTL\n"
                        "HandlerB: RTL\n"
                        "HandlerC: RTL\n"
                        "%HookSlot($51, HandlerA)\n"
                        "%HookSlot($55, HandlerB)\n"
                        "%HookSlot($56, HandlerC)\n"
                    ),
                },
            )
            _, violations = check_org_overlap.check_org_overlaps(sym, root=wd)
            self.assertEqual(violations, [], [v.format_diagnostic() for v in violations])

    def test_jump_feather_real_bank5f_guard_rejects_special_soaring_overrun(self) -> None:
        """Verify Items/jump_feather.asm:88 assertion actually fires on overflow (no longer dead)."""
        with tempfile.TemporaryDirectory(prefix="oos-feather-guard-") as td:
            wd = Path(td)
            rom_path = wd / "test.sfc"
            rom_bytes = bytearray(0x400000)
            # Install exact preimages asserted by Items/jump_feather.asm
            def pc(addr: int) -> int:
                return ((addr >> 16) << 15) | (addr & 0x7FFF)

            rom_bytes[pc(0x0DA94B) : pc(0x0DA94F)] = bytes.fromhex("C230A672")
            rom_bytes[pc(0x008A5C) : pc(0x008A61)] = bytes.fromhex("A97E8D0443")
            rom_path.write_bytes(rom_bytes)

            asm = wd / "overflow.asm"
            asm.write_text(
                f"lorom\n"
                f"!SpecialSoaring_Count = 8\n"
                f"org $5FE801\n"
                f"SpecialSoaring_CodeEnd:\n"
                f"  NOP\n"
                f"org $2B8000\n"
                f"pushpc\n"
                f'incsrc "{(ROOT / "Items/jump_feather.asm").as_posix()}"\n',
                encoding="utf-8",
            )
            res = subprocess.run(
                ["asar", "--no-title-check", "--fix-checksum=off", str(asm), str(rom_path)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(res.returncode, 0, "Expected asar assertion failure on SpecialSoaring overrun")
            combined = res.stdout + res.stderr
            self.assertIn("SpecialSoaring_CodeEnd overruns FeatherFlip Bank $5F slot ($5FE800)", combined)

    def test_asar_bare_hex_incbin_slice_and_debt_cap_growth_guard(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-org-incbin-hex-") as td:
            wd = Path(td)
            _, sym = _assemble_fixture(
                wd,
                {
                    "main.asm": (
                        "lorom\n"
                        "org $73DC00\n"
                        "  incbin \"lava.pal\":2-0E ; 12 B ($02..$0E) -> $73DC00..$73DC0B\n"
                        "  dw $5F9F\n"
                    ),
                    "lava.pal": bytes(32),
                },
            )
            _, violations = check_org_overlap.check_org_overlaps(sym, root=wd)
            self.assertEqual(violations, [], [v.format_diagnostic() for v in violations])

            # Verify PENDING_LIVE_OVERLAP_DEBT fails if overlap grows by even 1 byte past cap
            _, sym_debt = _assemble_fixture(
                wd,
                {
                    "debt_main.asm": (
                        "lorom\n"
                        'incsrc "Sprites/NPCs/maple_event.asm"\n'
                        'incsrc "Sprites/Objects/minecart_4bpp.asm"\n'
                    ),
                    "Sprites/NPCs/maple_event.asm": (
                        "org $74D1F0\n"
                        "  fill 39 ; 39 B -> $74D1F0..$74D216 (23 B overlap > 22 B cap!)\n"
                    ),
                    "Sprites/Objects/minecart_4bpp.asm": (
                        "org $74D200\n"
                        "  fill 32\n"
                    ),
                },
                entry="debt_main.asm",
            )
            _, debt_violations = check_org_overlap.check_org_overlaps(sym_debt, root=wd)
            self.assertEqual(len(debt_violations), 1)
            self.assertIn("23 B", debt_violations[0].format_diagnostic())

    def test_clean_full_rom_symbols_pass_when_base_rom_available(self) -> None:
        env_sym = os.environ.get("OOS_BUILT_SYM", "").strip()
        if env_sym and Path(env_sym).is_file():
            slices, violations = check_org_overlap.check_org_overlaps(Path(env_sym), root=ROOT)
            self.assertGreater(len(slices), 300)
            self.assertEqual(violations, [], [v.format_diagnostic() for v in violations])
            return

        base_rom = ROOT / "Roms/oos168.sfc"
        if not base_rom.is_file():
            env_rom = os.environ.get("OOS_BASE_ROM", "").strip()
            if env_rom and Path(env_rom).is_file():
                base_rom = Path(env_rom)
            else:
                self.skipTest("Base ROM not present in worktree Roms/ (set OOS_BASE_ROM or OOS_BUILT_SYM)")

        if not (ROOT / ".cache/special_overworld_reader_constants.asm").is_file() or not (
            ROOT / "Dungeons/generated/d4_water/25-low.bin"
        ).is_file():
            self.skipTest("Pre-build generated assets (.cache / d4_water) not staged; set OOS_BUILT_SYM to test full .sym")

        with tempfile.TemporaryDirectory(prefix="oos-full-org-guard-") as td:
            wd = Path(td)
            rom = wd / "out.sfc"
            sym = wd / "out.sym"
            shutil.copy2(base_rom, rom)
            res = subprocess.run(
                [
                    "asar",
                    "--no-title-check",
                    "--fix-checksum=off",
                    "--symbols=wla",
                    f"--symbols-path={sym}",
                    str(ROOT / "Oracle_main.asm"),
                    str(rom),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            slices, violations = check_org_overlap.check_org_overlaps(sym, root=ROOT)
            self.assertGreater(len(slices), 300)
            self.assertEqual(violations, [], [v.format_diagnostic() for v in violations])


if __name__ == "__main__":
    unittest.main()
