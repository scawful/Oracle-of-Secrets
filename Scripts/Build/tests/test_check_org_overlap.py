#!/usr/bin/env python3
"""Unit and regression tests for Scripts/Build/check_org_overlap.py and jump_feather Bank $5F guard."""
from __future__ import annotations

import hashlib
import json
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
    relative_entry: bool = False,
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
        entry if relative_entry else str(workdir / entry),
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

    @staticmethod
    def _write_receipt(
        receipt_path: Path,
        *,
        root: Path,
        rom_path: Path,
        sym_path: Path,
        snapshot_rels: list[str],
        initial_profile_files: dict[str, dict] | None = None,
        sym_sha_override: str | None = None,
        rom_sha_override: str | None = None,
        checks: list[dict] | None = None,
        extra_artifacts: dict[str, dict] | None = None,
    ) -> Path:
        def file_meta(p: Path) -> dict[str, object]:
            raw = p.read_bytes()
            return {"sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw)}

        snap_files = {rel: file_meta(root / rel) for rel in snapshot_rels}
        rom_meta = file_meta(rom_path)
        sym_meta = file_meta(sym_path)
        if rom_sha_override is not None:
            rom_meta["sha256"] = rom_sha_override
        if sym_sha_override is not None:
            sym_meta["sha256"] = sym_sha_override
        artifacts: dict[str, dict] = {
            "output_rom": {"path": str(rom_path), **rom_meta},
            "symbols": {"path": str(sym_path), **sym_meta},
        }
        if extra_artifacts:
            artifacts.update(extra_artifacts)
        doc: dict[str, object] = {
            "schema_version": 1,
            "root": str(root.resolve()),
            "git": {"commit": "deadbeef1234", "branch": "test", "dirty": False},
            "artifacts": artifacts,
            "initial_profile": {"files": initial_profile_files or {}},
            "snapshots": {
                "pre_assembly": {
                    "file_count": len(snap_files),
                    "files": snap_files,
                }
            },
        }
        if checks is not None:
            doc["checks"] = checks
        receipt_path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        return receipt_path

    def test_source_match_guard_accepts_matched_rom_sym_and_receipt(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-org-matched-") as td:
            wd = Path(td)
            rom, sym = _assemble_fixture(
                wd,
                {
                    "main.asm": (
                        "lorom\n"
                        'incsrc "Config/feature_flags.asm"\n'
                        'incsrc "alpha.asm"\n'
                        'incsrc "beta.asm"\n'
                    ),
                    "alpha.asm": (
                        "org $34B800\n"
                        '  incbin "blob.bin":$00..$10\n'
                    ),
                    "beta.asm": (
                        "org $34B820\n"
                        "  LDA.b #$01\n"
                        "  RTS\n"
                    ),
                    "blob.bin": bytes(range(32)),
                    "Config/feature_flags.asm": "!ENABLE_DEBUG_TOOLS = 1\n",
                    "Tests/dummy_test.py": "# original test\n",
                },
                relative_entry=True,
            )
            initial_flag_bytes = b"!ENABLE_DEBUG_TOOLS = 0\n"
            receipt = self._write_receipt(
                sym.with_suffix(".build.json"),
                root=wd,
                rom_path=rom,
                sym_path=sym,
                snapshot_rels=[
                    "main.asm",
                    "alpha.asm",
                    "beta.asm",
                    "blob.bin",
                    "Config/feature_flags.asm",
                    "Tests/dummy_test.py",
                ],
                initial_profile_files={
                    "Config/feature_flags.asm": {
                        "sha256": hashlib.sha256(initial_flag_bytes).hexdigest(),
                        "size": len(initial_flag_bytes),
                    }
                },
            )
            # Simulate build_rom.sh restoring Config/feature_flags.asm after assembly
            # and editing an unrelated Tests/*.py file; both remain valid matches.
            (wd / "Config/feature_flags.asm").write_bytes(initial_flag_bytes)
            (wd / "Tests/dummy_test.py").write_text("# edited test\n", encoding="utf-8")

            slices, violations = check_org_overlap.check_org_overlaps(
                sym, root=wd, rom_path=rom, receipt_path=receipt
            )
            self.assertEqual(violations, [], [v.format_diagnostic() for v in violations])
            self.assertEqual(len(slices), 2)

            for extra_args in (
                ["--rom", str(rom), "--receipt", str(receipt)],
                ["--rom", str(rom)],
                [],
            ):
                cli = subprocess.run(
                    [
                        sys.executable,
                        str(SCRIPTS_BUILD / "check_org_overlap.py"),
                        "--symbols",
                        str(sym),
                        "--root",
                        str(wd),
                        *extra_args,
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(cli.returncode, 0, cli.stdout + cli.stderr)
                self.assertIn("No unexpected org byte-span overlaps", cli.stdout)

    def test_cli_refuses_mismatched_tree_with_exit_2_without_false_overlaps(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-org-cli-a-") as td_a, tempfile.TemporaryDirectory(prefix="oos-org-cli-b-") as td_b:
            tree_a = Path(td_a)
            tree_b = Path(td_b)
            _, sym_a = _assemble_fixture(
                tree_a,
                {
                    "main.asm": (
                        "lorom\n"
                        'incsrc "alpha.asm"\n'
                        'incsrc "beta.asm"\n'
                    ),
                    "alpha.asm": (
                        "org $34B800\n"
                        "  LDA.b #$01\n"
                        "  RTS\n"
                    ),
                    "beta.asm": (
                        "org $34B810\n"
                        "  RTS\n"
                    ),
                },
                relative_entry=True,
            )
            (tree_b / "main.asm").write_text(
                (tree_a / "main.asm").read_text(encoding="utf-8"), encoding="utf-8"
            )
            (tree_b / "alpha.asm").write_text(
                "org $34B800\n"
                "  LDA.b #$01\n"
                "  fill 64\n",
                encoding="utf-8",
            )
            (tree_b / "beta.asm").write_text(
                (tree_a / "beta.asm").read_text(encoding="utf-8"), encoding="utf-8"
            )
            cli = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_BUILD / "check_org_overlap.py"),
                    "--symbols",
                    str(sym_a),
                    "--root",
                    str(tree_b),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(cli.returncode, 2, cli.stdout + cli.stderr)
            self.assertIn("Refusing org_overlap check", cli.stderr)
            self.assertIn("alpha.asm", cli.stderr)
            self.assertNotIn("Detected", cli.stderr)

    def test_source_match_guard_refuses_mismatched_tree_before_false_overlaps(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-org-tree-a-") as td_a, tempfile.TemporaryDirectory(prefix="oos-org-tree-b-") as td_b:
            tree_a = Path(td_a)
            tree_b = Path(td_b)
            rom_a, sym_a = _assemble_fixture(
                tree_a,
                {
                    "main.asm": (
                        "lorom\n"
                        'incsrc "alpha.asm"\n'
                        'incsrc "beta.asm"\n'
                    ),
                    "alpha.asm": (
                        "org $34B800\n"
                        "  LDA.b #$01\n"
                        "  RTS\n"
                    ),
                    "beta.asm": (
                        "org $34B810\n"
                        "  RTS\n"
                    ),
                },
                relative_entry=True,
            )
            # Matched tree_a passes cleanly.
            slices_a, violations_a = check_org_overlap.check_org_overlaps(
                sym_a, root=tree_a, rom_path=rom_a
            )
            self.assertEqual(len(slices_a), 2)
            self.assertEqual(violations_a, [])

            # Mismatched tree_b shifts alpha.asm line 3 to `fill 64`, which would
            # fabricate a false overlap against beta.asm ($34B810) without the guard.
            (tree_b / "main.asm").write_text(
                (tree_a / "main.asm").read_text(encoding="utf-8"), encoding="utf-8"
            )
            (tree_b / "alpha.asm").write_text(
                "org $34B800\n"
                "  LDA.b #$01\n"
                "  fill 64\n",
                encoding="utf-8",
            )
            (tree_b / "beta.asm").write_text(
                (tree_a / "beta.asm").read_text(encoding="utf-8"), encoding="utf-8"
            )

            _, bogus_violations = check_org_overlap.check_org_overlaps(
                sym_a, root=tree_b, verify_sources=False
            )
            self.assertEqual(len(bogus_violations), 1)

            with self.assertRaises(check_org_overlap.SourceMismatchError) as ctx:
                check_org_overlap.check_org_overlaps(sym_a, root=tree_b)
            self.assertTrue(
                any(
                    m.kind == "sym_crc_mismatch" and m.path == "alpha.asm"
                    for m in ctx.exception.mismatches
                ),
                ctx.exception.mismatches,
            )

            cli = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_BUILD / "check_org_overlap.py"),
                    "--symbols",
                    str(sym_a),
                    "--root",
                    str(tree_b),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(cli.returncode, check_org_overlap.EXIT_SOURCE_MISMATCH)
            self.assertIn("Refusing org_overlap check", cli.stderr)
            self.assertIn("alpha.asm", cli.stderr)
            self.assertNotIn("Detected", cli.stderr)

    def test_source_match_guard_refuses_mismatched_rom_receipt_and_missing_sources(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-org-guard-a-") as td_a, tempfile.TemporaryDirectory(prefix="oos-org-guard-b-") as td_b:
            tree_a = Path(td_a)
            tree_b = Path(td_b)
            rom_a, sym_a = _assemble_fixture(
                tree_a,
                {
                    "main.asm": (
                        "lorom\n"
                        'incsrc "alpha.asm"\n'
                        'incsrc "beta.asm"\n'
                    ),
                    "alpha.asm": (
                        "org $34B800\n"
                        '  incbin "blob.bin":$00..$10\n'
                    ),
                    "beta.asm": (
                        "org $34B820\n"
                        "  RTS\n"
                    ),
                    "blob.bin": bytes(range(32)),
                },
                relative_entry=True,
            )
            receipt_a = self._write_receipt(
                sym_a.with_suffix(".build.json"),
                root=tree_a,
                rom_path=rom_a,
                sym_path=sym_a,
                snapshot_rels=["main.asm", "alpha.asm", "beta.asm", "blob.bin"],
            )

            # 1. Mismatched --rom fails [rom checksum] and receipt output_rom sha256.
            other_rom = tree_a / "other.sfc"
            mut = bytearray(rom_a.read_bytes())
            mut[0x000100] ^= 0xFF
            other_rom.write_bytes(bytes(mut))
            with self.assertRaises(check_org_overlap.SourceMismatchError) as ctx_rom:
                check_org_overlap.check_org_overlaps(
                    sym_a, root=tree_a, rom_path=other_rom, receipt_path=receipt_a
                )
            kinds_rom = {m.kind for m in ctx_rom.exception.mismatches}
            self.assertIn("rom_crc_mismatch", kinds_rom)
            self.assertIn("receipt_rom_mismatch", kinds_rom)

            # 2. Explicit --receipt with mismatched artifacts.symbols.sha256 is refused.
            bad_receipt = self._write_receipt(
                tree_a / "wrong.build.json",
                root=tree_a,
                rom_path=rom_a,
                sym_path=sym_a,
                snapshot_rels=["main.asm", "alpha.asm", "beta.asm", "blob.bin"],
                sym_sha_override="0" * 64,
            )
            with self.assertRaises(check_org_overlap.SourceMismatchError) as ctx_rec:
                check_org_overlap.check_org_overlaps(
                    sym_a, root=tree_a, receipt_path=bad_receipt
                )
            self.assertIn("receipt_sym_mismatch", {m.kind for m in ctx_rec.exception.mismatches})

            # 3. Auto-discovered sibling receipt catches modified incbin asset not in [source files].
            (tree_a / "blob.bin").write_bytes(bytes([0xAA] * 32))
            with self.assertRaises(check_org_overlap.SourceMismatchError) as ctx_bin:
                check_org_overlap.check_org_overlaps(sym_a, root=tree_a)
            self.assertTrue(
                any(
                    m.kind == "receipt_source_mismatch" and m.path == "blob.bin"
                    for m in ctx_bin.exception.mismatches
                ),
                ctx_bin.exception.mismatches,
            )

            # 4. Missing source file in tree_b is refused.
            (tree_b / "main.asm").write_text(
                (tree_a / "main.asm").read_text(encoding="utf-8"), encoding="utf-8"
            )
            (tree_b / "alpha.asm").write_text(
                (tree_a / "alpha.asm").read_text(encoding="utf-8"), encoding="utf-8"
            )
            with self.assertRaises(check_org_overlap.SourceMismatchError) as ctx_missing:
                check_org_overlap.check_org_overlaps(sym_a, root=tree_b)
            self.assertTrue(
                any(
                    m.kind == "missing_source" and m.path == "beta.asm"
                    for m in ctx_missing.exception.mismatches
                ),
                ctx_missing.exception.mismatches,
            )

            # 5. Absolute source path outside --root is refused even if that file still exists.
            _, sym_abs = _assemble_fixture(
                tree_a,
                {"direct.asm": "lorom\norg $34B800\n  RTS\n"},
                entry="direct.asm",
                relative_entry=False,
            )
            with self.assertRaises(check_org_overlap.SourceMismatchError) as ctx_out:
                check_org_overlap.check_org_overlaps(sym_abs, root=tree_b)
            self.assertIn("outside_root", {m.kind for m in ctx_out.exception.mismatches})

    def test_derived_includes_restored_after_assembly_and_missing_cache_pass(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-org-derived-") as td, tempfile.TemporaryDirectory(prefix="oos-org-symonly-") as sym_td:
            wd = Path(td)
            assembled_wgr = (
                "; Generated water gate runtime tables\n"
                "; Source ROM: live-edit.sfc\n"
                "WaterOverlayData_Empty:\n"
                "  db $00, $00\n"
                "WaterOverlayRoomTable:\n"
                "  dw WaterOverlayData_Room06\n"
                "  dw WaterOverlayData_Room25\n"
                "  dw $0000\n"
                "WaterOverlayData_Room06:\n"
                "  db $10, $11, $12, $13\n"
                "WaterOverlayData_Room25:\n"
                "  db $20, $21, $22, $23, $24, $25\n"
                "D4HubContacts:\n"
                "  db $01, $02\n"
                "D4HubContactsBound = 1\n"
            )
            restored_wgr = (
                "; Generated water gate runtime tables\n"
                "; Source ROM: oos168.sfc\n"
                "WaterOverlayData_Empty:\n"
                "  db $00, $00\n"
                "WaterOverlayRoomTable:\n"
                "  dw WaterOverlayData_Room06\n"
                "  dw $0000\n"
                "WaterOverlayData_Room06:\n"
                "  db $10, $11\n"
                "D4HubContacts:\n"
                "  db $01\n"
                "D4HubContactsBound = 1\n"
            )
            assembled_wf = (
                "; Generated water fill table\n"
                "; Source ROM: live-edit.sfc\n"
                "pushpc\n"
                "org $25F000\n"
                "WaterFillTable_Generated:\n"
                "  dw WaterFillData_Room25\n"
                "  dw WaterFillData_Room27\n"
                "  dw $0000\n"
                "WaterFillData_Room25:\n"
                "  db $01, $02, $03, $04\n"
                "WaterFillData_Room27:\n"
                "  db $05, $06, $07, $08\n"
                "pullpc\n"
            )
            # Shift line numbers (extra comment + fewer room rows) while keeping contract.
            restored_wf = (
                "; Generated water fill table\n"
                "; Source ROM: oos168.sfc\n"
                "; Restored tracked header comment shift\n"
                "pushpc\n"
                "org $25F000\n"
                "WaterFillTable_Generated:\n"
                "  dw WaterFillData_Room25\n"
                "  dw $0000\n"
                "WaterFillData_Room25:\n"
                "  db $09, $0A\n"
                "pullpc\n"
            )
            cache_asm = (
                "; Generated special-overworld resident ABI\n"
                "pushpc\n"
                "org $3B8000\n"
                "LyraResidentArea_91_Static:\n"
                "  db $AA, $BB, $CC, $DD\n"
                "pullpc\n"
            )
            rom, sym = _assemble_fixture(
                wd,
                {
                    "main.asm": (
                        "lorom\n"
                        "namespace Oracle\n"
                        "org $2C8000\n"
                        "  LDA.b #$01\n"
                        'incsrc "Dungeons/generated/water_gate_runtime_tables.asm"\n'
                        'incsrc "Dungeons/generated/water_fill_table.asm"\n'
                        'incsrc ".cache/special_overworld_native_data.asm"\n'
                        "AfterWater:\n"
                        "  RTS\n"
                        "org $25F400\n"
                        "AdjacentBank25:\n"
                        "  RTS\n"
                    ),
                    "Dungeons/generated/water_gate_runtime_tables.asm": assembled_wgr,
                    "Dungeons/generated/water_fill_table.asm": assembled_wf,
                    ".cache/special_overworld_native_data.asm": cache_asm,
                },
                relative_entry=True,
            )
            receipt = self._write_receipt(
                sym.with_suffix(".build.json"),
                root=wd,
                rom_path=rom,
                sym_path=sym,
                snapshot_rels=[
                    "main.asm",
                    "Dungeons/generated/water_gate_runtime_tables.asm",
                    "Dungeons/generated/water_fill_table.asm",
                    ".cache/special_overworld_native_data.asm",
                ],
                checks=[{"name": "generated_contract", "status": "passed", "required": True}],
                extra_artifacts={
                    "assembled_water_gate_runtime_tables": {
                        "path": str(wd / "Dungeons/generated/water_gate_runtime_tables.asm"),
                        "sha256": hashlib.sha256(assembled_wgr.encode("utf-8")).hexdigest(),
                        "size": len(assembled_wgr.encode("utf-8")),
                    },
                    "assembled_water_fill_table": {
                        "path": str(wd / "Dungeons/generated/water_fill_table.asm"),
                        "sha256": hashlib.sha256(assembled_wf.encode("utf-8")).hexdigest(),
                        "size": len(assembled_wf.encode("utf-8")),
                    },
                },
            )

            # Simulate finish_build restoring tracked water includes and a clean checkout
            # lacking .cache/ outputs.
            (wd / "Dungeons/generated/water_gate_runtime_tables.asm").write_text(
                restored_wgr, encoding="utf-8"
            )
            (wd / "Dungeons/generated/water_fill_table.asm").write_text(
                restored_wf, encoding="utf-8"
            )
            (wd / ".cache/special_overworld_native_data.asm").unlink()

            notes: list[str] = []
            slices, violations = check_org_overlap.check_org_overlaps(
                sym, root=wd, rom_path=rom, receipt_path=receipt, notes_out=notes
            )
            self.assertEqual(violations, [], [v.format_diagnostic() for v in violations])
            self.assertGreaterEqual(len(slices), 2)
            self.assertTrue(
                any("water_gate_runtime_tables.asm" in n for n in notes), notes
            )
            self.assertTrue(any("water_fill_table.asm" in n for n in notes), notes)
            self.assertTrue(
                any(".cache/special_overworld_native_data.asm" in n for n in notes), notes
            )

            # Also verify receipt-less CLI mode (as in test_abyss_fastrom_perf test_02).
            standalone_sym = Path(sym_td) / "norm.sym"
            shutil.copy2(sym, standalone_sym)
            cli = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_BUILD / "check_org_overlap.py"),
                    "--symbols",
                    str(standalone_sym),
                    "--root",
                    str(wd),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(cli.returncode, 0, cli.stdout + cli.stderr)
            self.assertIn("Note:", cli.stdout)
            self.assertIn("No unexpected org byte-span overlaps", cli.stdout)

            # Stale .cache/ file with different bytes/org is also accepted with note + skipped.
            (wd / ".cache/special_overworld_native_data.asm").write_text(
                "pushpc\norg $3C8000\n  fill 256\npullpc\n", encoding="utf-8"
            )
            _, stale_violations = check_org_overlap.check_org_overlaps(
                standalone_sym, root=wd
            )
            self.assertEqual(stale_violations, [])

    def test_derived_include_contract_changes_refuse_with_derived_contract_mismatch(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-org-derived-bad-") as td:
            wd = Path(td)
            assembled_wgr = (
                "; Generated water gate runtime tables\n"
                "WaterOverlayData_Empty:\n"
                "  db $00, $00\n"
                "WaterOverlayRoomTable:\n"
                "  dw WaterOverlayData_Room06\n"
                "  dw $0000\n"
                "WaterOverlayData_Room06:\n"
                "  db $10, $11\n"
                "D4HubContacts:\n"
                "  db $01\n"
                "D4HubContactsBound = 1\n"
            )
            assembled_wf = (
                "; Generated water fill table\n"
                "pushpc\n"
                "org $25F000\n"
                "WaterFillTable_Generated:\n"
                "  dw WaterFillData_Room25\n"
                "  dw $0000\n"
                "WaterFillData_Room25:\n"
                "  db $01, $02\n"
                "pullpc\n"
            )
            rom, sym = _assemble_fixture(
                wd,
                {
                    "main.asm": (
                        "lorom\n"
                        "namespace Oracle\n"
                        "org $2C8000\n"
                        "  LDA.b #$01\n"
                        'incsrc "Dungeons/generated/water_gate_runtime_tables.asm"\n'
                        'incsrc "Dungeons/generated/water_fill_table.asm"\n'
                        "  RTS\n"
                    ),
                    "Dungeons/generated/water_gate_runtime_tables.asm": assembled_wgr,
                    "Dungeons/generated/water_fill_table.asm": assembled_wf,
                },
                relative_entry=True,
            )

            wgr_path = wd / "Dungeons/generated/water_gate_runtime_tables.asm"
            wf_path = wd / "Dungeons/generated/water_fill_table.asm"

            # 1. Changed org directive in water_fill_table.asm -> refused.
            wf_path.write_text(
                assembled_wf.replace("org $25F000", "org $25F800"), encoding="utf-8"
            )
            with self.assertRaises(check_org_overlap.SourceMismatchError) as ctx_org:
                check_org_overlap.check_org_overlaps(sym, root=wd)
            self.assertTrue(
                any(
                    m.kind == "derived_contract_mismatch"
                    and m.path == "Dungeons/generated/water_fill_table.asm"
                    for m in ctx_org.exception.mismatches
                ),
                ctx_org.exception.mismatches,
            )
            cli_org = subprocess.run(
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
            self.assertEqual(cli_org.returncode, 2, cli_org.stdout + cli_org.stderr)
            self.assertIn("derived_contract_mismatch", cli_org.stderr)
            wf_path.write_text(assembled_wf, encoding="utf-8")

            # 2. Renamed non-room label in water_gate_runtime_tables.asm -> refused.
            wgr_path.write_text(
                assembled_wgr.replace("WaterOverlayRoomTable:", "WaterOverlayRoomTableV2:"),
                encoding="utf-8",
            )
            with self.assertRaises(check_org_overlap.SourceMismatchError) as ctx_lbl:
                check_org_overlap.check_org_overlaps(sym, root=wd)
            self.assertTrue(
                any(
                    m.kind == "derived_contract_mismatch"
                    and m.path == "Dungeons/generated/water_gate_runtime_tables.asm"
                    for m in ctx_lbl.exception.mismatches
                ),
                ctx_lbl.exception.mismatches,
            )

            # 3. Changed non-'!' label define value -> refused.
            wgr_path.write_text(
                assembled_wgr.replace("D4HubContactsBound = 1", "D4HubContactsBound = 2"),
                encoding="utf-8",
            )
            with self.assertRaises(check_org_overlap.SourceMismatchError) as ctx_def:
                check_org_overlap.check_org_overlaps(sym, root=wd)
            self.assertTrue(
                any(
                    m.kind == "derived_contract_mismatch"
                    and m.path == "Dungeons/generated/water_gate_runtime_tables.asm"
                    for m in ctx_def.exception.mismatches
                ),
                ctx_def.exception.mismatches,
            )

            # 4. Failed generated_contract check in bound receipt -> refused even with data-only diff.
            wgr_path.write_text(
                assembled_wgr.replace("db $10, $11", "db $10, $12"), encoding="utf-8"
            )
            bad_gc_receipt = self._write_receipt(
                wd / "failed_gc.build.json",
                root=wd,
                rom_path=rom,
                sym_path=sym,
                snapshot_rels=[
                    "main.asm",
                    "Dungeons/generated/water_gate_runtime_tables.asm",
                    "Dungeons/generated/water_fill_table.asm",
                ],
                checks=[{"name": "generated_contract", "status": "failed", "required": True}],
            )
            with self.assertRaises(check_org_overlap.SourceMismatchError) as ctx_gc:
                check_org_overlap.check_org_overlaps(
                    sym, root=wd, rom_path=rom, receipt_path=bad_gc_receipt
                )
            self.assertIn(
                "derived_contract_mismatch",
                {m.kind for m in ctx_gc.exception.mismatches},
            )

        # 5. Extra non-room label or unexpected org in assembled include vs restored tracked -> refused.
        with tempfile.TemporaryDirectory(prefix="oos-org-derived-extra-") as td2:
            wd2 = Path(td2)
            assembled_extra = (
                "; Generated water gate runtime tables\n"
                "WaterOverlayData_Empty:\n"
                "  db $00, $00\n"
                "WaterOverlayRoomTable:\n"
                "  dw WaterOverlayData_Room06\n"
                "  dw $0000\n"
                "WaterOverlayData_Room06:\n"
                "  db $10, $11\n"
                "D4HubContacts:\n"
                "  db $01\n"
                "UnexpectedExtraTable:\n"
                "  db $99, $AA\n"
                "D4HubContactsBound = 1\n"
            )
            tracked_without_extra = assembled_extra.replace(
                "UnexpectedExtraTable:\n  db $99, $AA\n", ""
            )
            _, sym2 = _assemble_fixture(
                wd2,
                {
                    "main.asm": (
                        "lorom\n"
                        "org $2C8000\n"
                        "  LDA.b #$01\n"
                        'incsrc "Dungeons/generated/water_gate_runtime_tables.asm"\n'
                        "  RTS\n"
                    ),
                    "Dungeons/generated/water_gate_runtime_tables.asm": assembled_extra,
                },
                relative_entry=True,
            )
            (wd2 / "Dungeons/generated/water_gate_runtime_tables.asm").write_text(
                tracked_without_extra, encoding="utf-8"
            )
            with self.assertRaises(check_org_overlap.SourceMismatchError) as ctx_extra:
                check_org_overlap.check_org_overlaps(sym2, root=wd2)
            self.assertTrue(
                any(
                    m.kind == "derived_contract_mismatch"
                    and "UnexpectedExtraTable" in m.detail
                    for m in ctx_extra.exception.mismatches
                ),
                ctx_extra.exception.mismatches,
            )

    def test_generated_contract_list_matches_shared_derived_includes(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS_BUILD / "generated_contract.py"), "list"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        listed = tuple(line.strip() for line in proc.stdout.splitlines() if line.strip())
        self.assertEqual(listed, check_org_overlap.generated_contract.ROM_DERIVED_INCLUDES)
        for rel in listed:
            self.assertTrue(check_org_overlap.generated_contract.is_rom_derived_include(rel))
            self.assertTrue(check_org_overlap.generated_contract.is_build_derived_path(rel))
        self.assertTrue(
            check_org_overlap.generated_contract.is_build_derived_path(
                ".cache/special_overworld_native_data.asm"
            )
        )
        self.assertFalse(
            check_org_overlap.generated_contract.is_build_derived_path("Oracle_main.asm")
        )
        # The ROM-bound night snapshot is rebound in the compiler copy, never
        # restored by build_checks.sh, so it must stay out of `list`.
        night = "Data/overworld/sprite_sets_night_p2_vram.asm"
        self.assertNotIn(night, listed)
        self.assertTrue(check_org_overlap.generated_contract.is_rom_bound_snapshot(night))
        self.assertTrue(check_org_overlap.generated_contract.is_build_derived_path(night))
        self.assertTrue(
            check_org_overlap.generated_contract.is_build_output_path(
                "Dungeons/generated/d4_water/25-low.bin"
            )
        )
        self.assertFalse(
            check_org_overlap.generated_contract.is_build_output_path(
                "Data/Rooms/d4_water/25-low.bin"
            )
        )

    NIGHT_REL = "Data/overworld/sprite_sets_night_p2_vram.asm"

    @staticmethod
    def _night_snapshot(map_1a: int, map_1b: int, rows_1b: list[str] | None = None) -> str:
        """Bound night p2 snapshot shape (asserts omitted: the fixture ROM is blank)."""
        rows_1a = ["$11, $06, $CD", "$14, $11, $CC"]
        rows_1b = rows_1b or ["$19, $1A, $CC"]

        def block(map_id: str, snes: int, rows: list[str]) -> list[str]:
            return [
                f"  ; Map ${map_id} p2 ($09:{snes & 0xFFFF:04X} / PC $04{snes & 0xFFFF:04X})",
                f"  org ${snes:06X}",
                *[f"    db {r}" for r in rows],
                "    db $FF",
                "",
            ]

        lines = [
            "; Generated for this isolated project build.",
            "pushpc",
            *block("1A", map_1a, rows_1a),
            *block("1B", map_1b, rows_1b),
            "  ; Map $2F p0 spr_pal parity ($01->$13) @ PC $007B70 / SNES $00FB70",
            "  org $00FB70",
            "    db $13",
            "pullpc",
            "",
        ]
        return "\n".join(lines)

    def _assemble_night_fixture(self, wd: Path) -> tuple[Path, Path, str]:
        bound = self._night_snapshot(0x09CF2F, 0x09CF3C)
        rom, sym = _assemble_fixture(
            wd,
            {
                "main.asm": (
                    "lorom\n"
                    "org $2C8000\n"
                    "  LDA.b #$01\n"
                    f'incsrc "{self.NIGHT_REL}"\n'
                    "  RTS\n"
                ),
                self.NIGHT_REL: bound,
            },
            relative_entry=True,
        )
        return rom, sym, bound

    def test_rom_bound_night_snapshot_accepts_moved_lists_and_refuses_roster_changes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-org-night-") as td, tempfile.TemporaryDirectory(prefix="oos-org-night-sym-") as sym_td:
            wd = Path(td)
            rom, built_sym, _ = self._assemble_night_fixture(wd)
            sym = Path(sym_td) / "norm.sym"  # no sibling receipt, as in test_02
            shutil.copy2(built_sym, sym)
            night = wd / self.NIGHT_REL

            # Example: the tracked snapshot binds the same rosters to the older
            # Bank $09 layout ($09:CF3F vs the Build's $09:CF2F).
            night.write_text(self._night_snapshot(0x09CF3F, 0x09CF4C), encoding="utf-8")
            for rom_arg in (None, rom):
                notes: list[str] = []
                _, violations = check_org_overlap.check_org_overlaps(
                    sym, root=wd, rom_path=rom_arg, notes_out=notes
                )
                self.assertEqual(violations, [])
                self.assertTrue(any(self.NIGHT_REL in n for n in notes), notes)
            cli = subprocess.run(
                [sys.executable, str(SCRIPTS_BUILD / "check_org_overlap.py"),
                 "--symbols", str(sym), "--root", str(wd)],
                capture_output=True, text=True,
            )
            self.assertEqual(cli.returncode, 0, cli.stdout + cli.stderr)
            self.assertIn("ROM-bound snapshot", cli.stdout)

            def refused(text: str | None, rom_arg: Path | None) -> list:
                if text is None:
                    night.unlink()
                else:
                    night.write_text(text, encoding="utf-8")
                with self.assertRaises(check_org_overlap.SourceMismatchError) as ctx:
                    check_org_overlap.check_org_overlaps(sym, root=wd, rom_path=rom_arg)
                return [(m.kind, m.path, m.detail) for m in ctx.exception.mismatches]

            # Control: one roster byte changed, checked against the Build ROM.
            changed = self._night_snapshot(0x09CF3F, 0x09CF4C).replace(
                "db $14, $11, $CC", "db $14, $11, $CD"
            )
            got = refused(changed, rom)
            self.assertEqual([(k, p) for k, p, _ in got],
                             [("derived_contract_mismatch", self.NIGHT_REL)], got)
            self.assertIn("roster changed", got[0][2])

            # Control: a roster entry added changes the list layout, even without a ROM.
            grown = self._night_snapshot(0x09CF3F, 0x09CF4F, ["$19, $1A, $CC", "$12, $0F, $A9"])
            got = refused(grown, None)
            self.assertEqual([(k, p) for k, p, _ in got],
                             [("derived_contract_mismatch", self.NIGHT_REL)], got)
            self.assertIn("layout changed", got[0][2])

            # Control: only Bank $09 lists may move; another org is source.
            got = refused(
                self._night_snapshot(0x09CF3F, 0x09CF4C).replace("org $00FB70", "org $00FB71"),
                None,
            )
            self.assertEqual([(k, p) for k, p, _ in got],
                             [("derived_contract_mismatch", self.NIGHT_REL)], got)
            self.assertIn("only Bank $09 lists may move", got[0][2])

            # Control: with ROM bytes, a pointer-table assert must point at its list.
            meta = check_org_overlap.parse_wla_sym_metadata(sym, root=wd)
            entry = next(e for e in meta.source_entries if e.rel_path == self.NIGHT_REL)
            contract = check_org_overlap._parse_sym_contract_data(sym)
            rom_bytes = bytearray(rom.read_bytes())
            ptr_pc = check_org_overlap.snes_to_lorom_pc(0x28, 0x96EC)
            rom_bytes[ptr_pc:ptr_pc + 4] = bytes([0x2F, 0xCF, 0x3C, 0xCF])
            for ptr, want_ok in (("$2896EC", True), ("$2896EE", False)):
                night.write_text(
                    self._night_snapshot(0x09CF3F, 0x09CF4C).replace(
                        "  ; Map $1A p2 ($09:CF3F / PC $04CF3F)",
                        f"  assert read2({ptr}) == $CF3F",
                    ),
                    encoding="utf-8",
                )
                err, _ = check_org_overlap._verify_rom_bound_snapshot(
                    night, sym_entry=entry, sym_contract=contract,
                    bound_text=None, rom_bytes=bytes(rom_bytes),
                )
                if want_ok:
                    self.assertIsNone(err)
                else:
                    self.assertIn("map binding changed", err or "")

            # Control: the tracked snapshot is source; a missing copy refuses.
            got = refused(None, None)
            self.assertEqual([(k, p) for k, p, _ in got],
                             [("missing_source", self.NIGHT_REL)], got)

    def test_rom_bound_night_snapshot_compares_receipt_bound_copy_text(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-org-night-build-") as build_td, tempfile.TemporaryDirectory(prefix="oos-org-night-tree-") as tree_td:
            build_root, tree = Path(build_td), Path(tree_td)
            rom, sym, _ = self._assemble_night_fixture(build_root)
            receipt = self._write_receipt(
                sym.with_suffix(".build.json"),
                root=build_root,
                rom_path=rom,
                sym_path=sym,
                snapshot_rels=["main.asm", self.NIGHT_REL],
            )
            shutil.copy2(build_root / "main.asm", tree / "main.asm")
            night = tree / self.NIGHT_REL
            night.parent.mkdir(parents=True)

            night.write_text(self._night_snapshot(0x09CF3F, 0x09CF4C), encoding="utf-8")
            notes: list[str] = []
            check_org_overlap.check_org_overlaps(
                sym, root=tree, rom_path=rom, receipt_path=receipt, notes_out=notes
            )
            self.assertTrue(
                any("bound snapshot text matches" in n for n in notes), notes
            )

            # Control: a map id change keeps every byte and length but not the text.
            night.write_text(
                self._night_snapshot(0x09CF3F, 0x09CF4C).replace("Map $1B", "Map $1C"),
                encoding="utf-8",
            )
            with self.assertRaises(check_org_overlap.SourceMismatchError) as ctx:
                check_org_overlap.check_org_overlaps(
                    sym, root=tree, rom_path=rom, receipt_path=receipt
                )
            kinds = {(m.kind, m.path) for m in ctx.exception.mismatches}
            self.assertEqual(kinds, {("derived_contract_mismatch", self.NIGHT_REL)})
            self.assertIn("vs bound snapshot", ctx.exception.mismatches[0].detail)

    def test_rom_bound_signature_masks_only_bank09_list_addresses(self) -> None:
        gc = check_org_overlap.generated_contract
        tracked = (ROOT / self.NIGHT_REL).read_text(encoding="utf-8")
        import re

        def shift(m: re.Match) -> str:
            return m.group(0)[:-4] + f"{(int(m.group(0)[-4:], 16) + 0x10) & 0xFFFF:04X}"

        moved = re.sub(r"(?<=\$09:)[0-9A-F]{4}|(?<=\$09)[0-9A-F]{4}|(?<=PC \$04)[0-9A-F]{4}"
                       r"|(?<=\) == \$)[0-9A-F]{4}", shift, tracked)
        self.assertNotEqual(moved, tracked)
        self.assertEqual(gc.rom_bound_diff(tracked, moved), [])
        self.assertNotEqual(
            gc.rom_bound_diff(tracked, moved.replace("db $11, $06, $CD", "db $11, $06, $CC", 1)),
            [],
        )
        self.assertNotEqual(
            gc.rom_bound_diff(tracked, tracked.replace("read2($2896EC)", "read2($2896EE)", 1)),
            [],
        )

    def test_receipt_with_missing_d4_water_bin_passes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-org-d4water-") as td:
            wd = Path(td)
            out_bin = "Dungeons/generated/d4_water/25-low.bin"
            src_bin = "Data/Rooms/d4_water/25-high.bin"
            rom, sym = _assemble_fixture(
                wd,
                {
                    "main.asm": (
                        "lorom\n"
                        "org $25E000\n"
                        f'D4WaterLow: incbin "{out_bin}"\n'
                        f'D4WaterHigh: incbin "{src_bin}"\n'
                    ),
                    out_bin: bytes(range(16)),
                    src_bin: bytes(range(16, 40)),
                },
                relative_entry=True,
            )
            receipt = self._write_receipt(
                sym.with_suffix(".build.json"),
                root=wd,
                rom_path=rom,
                sym_path=sym,
                snapshot_rels=["main.asm", out_bin, src_bin],
            )

            # Example: a clean checkout has no gitignored d4_water outputs.
            (wd / out_bin).unlink()
            notes: list[str] = []
            _, violations = check_org_overlap.check_org_overlaps(
                sym, root=wd, rom_path=rom, receipt_path=receipt, notes_out=notes
            )
            self.assertEqual(violations, [])
            self.assertTrue(any(out_bin in n for n in notes), notes)

            # A stale output with other bytes is also build output.
            (wd / out_bin).write_bytes(bytes(8))
            check_org_overlap.check_org_overlaps(
                sym, root=wd, rom_path=rom, receipt_path=receipt
            )

            # Control: a missing tracked state input is still refused.
            (wd / src_bin).unlink()
            with self.assertRaises(check_org_overlap.SourceMismatchError) as ctx:
                check_org_overlap.check_org_overlaps(
                    sym, root=wd, rom_path=rom, receipt_path=receipt
                )
            self.assertEqual(
                [(m.kind, m.path) for m in ctx.exception.mismatches],
                [("receipt_missing_source", src_bin)],
            )


if __name__ == "__main__":
    unittest.main()
