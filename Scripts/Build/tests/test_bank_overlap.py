"""Unit tests for Scripts/Build/check_bank_overlap.py."""
from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
CHECKER_PATH = ROOT / "Scripts/Build/check_bank_overlap.py"

_SPEC = importlib.util.spec_from_file_location("check_bank_overlap", CHECKER_PATH)
bank_overlap = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(bank_overlap)

_PBPS_SPEC = importlib.util.spec_from_file_location(
    "package_beta_bps", ROOT / "Scripts/Build/package_beta_bps.py"
)
package_beta_bps = importlib.util.module_from_spec(_PBPS_SPEC)
_PBPS_SPEC.loader.exec_module(package_beta_bps)


class BankOverlapCheckTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "fixture.sym"

    def write_sym(
        self,
        sources: list[str],
        mappings: list[tuple[str, int, int]],
        labels: list[tuple[str, str]] | None = None,
    ) -> Path:
        lines = ["; wla symbolic information file", ""]
        if labels is not None:
            lines.append("[labels]")
            lines.extend(f"{addr} {name}" for addr, name in labels)
            lines.append("")
        lines.append("[source files]")
        lines.extend(f"{idx:04X} 01234567 {src}" for idx, src in enumerate(sources))
        lines.append("")
        lines.append("[addr-to-line mapping]")
        lines.extend(f"{addr} {sid:04X}:{lineno:08X}" for addr, sid, lineno in mappings)
        self.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return self.path

    def test_lorom_and_fastrom_mapping(self):
        self.assertEqual(bank_overlap.snes_to_pc(0x208000), 0x100000)
        self.assertEqual(bank_overlap.snes_to_pc(0xA08000), 0x100000)
        self.assertEqual(bank_overlap.snes_to_pc(0x34B800), 0x1A3800)
        self.assertEqual(bank_overlap.snes_to_pc(0xB4B800), 0x1A3800)
        self.assertEqual(bank_overlap.snes_to_pc(0x400000), 0x200000)
        self.assertIsNone(bank_overlap.snes_to_pc(0x7E8000))
        self.assertIsNone(bank_overlap.snes_to_pc(0x7FFFFF))
        self.assertIsNone(bank_overlap.snes_to_pc(0x002100))
        self.assertIsNone(bank_overlap.snes_to_pc(0x700000))

    def test_non_expanded_banks_below_20_are_ignored_by_default(self):
        sym = self.write_sym(
            ["Core/first.asm", "Core/second.asm"],
            [
                ("1F:8000", 0, 10),
                ("1F:8004", 0, 11),
                ("1F:8000", 1, 20),
                ("1F:8004", 1, 21),
            ],
        )
        self.assertEqual(bank_overlap.check_bank_overlaps(sym), [])
        hits = bank_overlap.check_bank_overlaps(sym, min_bank=0x1F)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["snes_range"], "$1F:8000-$8004")

    def test_single_pc_boundary_touch_len_1_is_ignored(self):
        sym = self.write_sym(
            ["Overworld/time_system.asm", "Overworld/lyra_native_loaders.asm"],
            [
                ("34:86F7", 0, 794),
                ("34:86F8", 0, 802),
                ("34:86FA", 0, 802),
                ("34:86F8", 1, 485),
                ("34:86FC", 1, 485),
            ],
        )
        self.assertEqual(bank_overlap.check_bank_overlaps(sym), [])

    def test_multi_pc_shared_span_fails_without_labels_section(self):
        sym = self.write_sym(
            ["Overworld/liftables_palette_fix.asm", "Sprites/NPCs/wayward_villager.asm"],
            [
                ("34:B800", 0, 316),
                ("34:B8DB", 0, 400),
                ("34:B96B", 0, 491),
                ("34:B800", 1, 176),
                ("34:B8DB", 1, 320),
                ("34:B96B", 1, 387),
            ],
            labels=None,
        )
        hits = bank_overlap.check_bank_overlaps(sym)
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertEqual(hit["bank"], "$34")
        self.assertEqual(hit["snes_range"], "$34:B800-$B96B")
        self.assertEqual(hit["start_pc"], "0x1A3800")
        self.assertEqual(hit["end_pc"], "0x1A396B")
        self.assertEqual(hit["shared_pcs"], 3)
        self.assertEqual(hit["span_bytes"], 0x16C)
        self.assertEqual(hit["source_a"], "Overworld/liftables_palette_fix.asm")
        self.assertEqual(hit["source_b"], "Sprites/NPCs/wayward_villager.asm")
        self.assertEqual(hit["labels"], [])

    def test_fastrom_mirror_and_same_file_dotdot_normalization(self):
        # FastROM ($B4) vs LoROM ($34) colliding at the same physical PCs must fail.
        sym = self.write_sym(
            ["Overworld/a.asm", "Sprites/b.asm"],
            [
                ("34:C000", 0, 10),
                ("34:C003", 0, 11),
                ("B4:C000", 1, 20),
                ("B4:C003", 1, 21),
            ],
            labels=[("34:C000", "CollidingFunc")],
        )
        hits = bank_overlap.check_bank_overlaps(sym)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["snes_range"], "$34:C000-$C003")
        self.assertEqual(hits[0]["labels"], ["CollidingFunc"])

        # Same file referenced via different unnormalized paths is not a multi-file conflict.
        same = self.write_sym(
            ["Core/finale_seed_raise.asm", "Sprites/../Core/finale_seed_raise.asm"],
            [
                ("2A:997B", 0, 10),
                ("2A:997E", 0, 11),
                ("2A:997B", 1, 10),
                ("2A:997E", 1, 11),
            ],
        )
        self.assertEqual(bank_overlap.check_bank_overlaps(same), [])

    def test_absolute_path_and_dot_slash_normalization(self):
        abs_src = (ROOT / "Music/song_banks.asm").as_posix()
        sym = self.write_sym(
            [abs_src, "./Music/lost_woods_v2.asm"],
            [
                ("20:BEE9", 0, 74),
                ("20:BEEA", 0, 74),
                ("20:BEE9", 1, 12),
                ("20:BEEA", 1, 13),
            ],
        )
        self.assertEqual(bank_overlap.check_bank_overlaps(sym), [])

    def test_bank20_intentional_table_overlay_allowlist(self):
        allowed_partners = [
            "Music/lost_woods_v2.asm",
            "Core/music_macros.asm",
            "Music/all_music.asm",
        ]
        for partner in allowed_partners:
            with self.subTest(partner=partner):
                sym = self.write_sym(
                    ["Music/song_banks.asm", partner],
                    [
                        ("20:B022", 0, 74),
                        ("20:B024", 0, 74),
                        ("20:B022", 1, 10),
                        ("20:B024", 1, 11),
                    ],
                )
                self.assertEqual(bank_overlap.check_bank_overlaps(sym), [])

        disallowed_pairs = [
            ("20", "Music/song_banks.asm", "Music/lost_woods_v2_aux.asm"),
            ("20", "Music/song_banks.asm", "Music/great_sea.asm"),
            ("20", "Music/lost_woods_v2.asm", "Music/all_music.asm"),
            ("21", "Music/song_banks.asm", "Music/lost_woods_v2.asm"),
        ]
        for bank, src_a, src_b in disallowed_pairs:
            with self.subTest(bank=bank, src_a=src_a, src_b=src_b):
                sym = self.write_sym(
                    [src_a, src_b],
                    [
                        (f"{bank}:B000", 0, 10),
                        (f"{bank}:B002", 0, 11),
                        (f"{bank}:B000", 1, 20),
                        (f"{bank}:B002", 1, 21),
                    ],
                )
                self.assertEqual(len(bank_overlap.check_bank_overlaps(sym)), 1)

    def test_bank23_intentional_table_overlay_allowlist(self):
        allowed_partners = [
            "Core/Generated/source_sprite_sheets/sheet_overrides.asm",
            "Core/Generated/menu_icons/menu_icon_overrides.asm",
            "Core/Generated/dungeon_bg_sheets/bg_sheet_overrides.asm",
            "Dungeons/Data/kits/kits.asm",
        ]
        for partner in allowed_partners:
            with self.subTest(partner=partner):
                sym = self.write_sym(
                    ["Core/gfx_sheet_table.asm", partner],
                    [
                        ("23:FD07", 0, 10),
                        ("23:FD08", 0, 11),
                        ("23:FD07", 1, 20),
                        ("23:FD08", 1, 21),
                    ],
                )
                self.assertEqual(bank_overlap.check_bank_overlaps(sym), [])

        for partner in ("Core/Generated/source_sprite_sheets/sheet_overrides.asm", "Dungeons/Data/kits/kits.asm"):
            with self.subTest(bank="5D", partner=partner):
                sym = self.write_sym(
                    ["Core/gfx_sheet_table.asm", partner],
                    [
                        ("5D:FC04", 0, 10),
                        ("5D:FC05", 0, 11),
                        ("5D:FC04", 1, 20),
                        ("5D:FC05", 1, 21),
                    ],
                )
                self.assertEqual(bank_overlap.check_bank_overlaps(sym), [])

        disallowed_pairs = [
            ("23", "FD00", "Core/Generated/source_sprite_sheets/sheet_overrides.asm", "Dungeons/Data/kits/kits.asm"),
            ("23", "FD00", "Core/gfx_sheet_table.asm", "Overworld/accidental.asm"),
            ("24", "FD00", "Core/gfx_sheet_table.asm", "Dungeons/Data/kits/kits.asm"),
            ("5D", "8000", "Core/gfx_sheet_table.asm", "Core/Generated/dungeon_bg_sheets/bg_sheet_overrides.asm"),
        ]
        for bank, off, src_a, src_b in disallowed_pairs:
            with self.subTest(bank=bank, off=off, src_a=src_a, src_b=src_b):
                addr0 = f"{bank}:{off}"
                addr1 = f"{bank}:{int(off, 16) + 1:04X}"
                sym = self.write_sym(
                    [src_a, src_b],
                    [
                        (addr0, 0, 10),
                        (addr1, 0, 11),
                        (addr0, 1, 20),
                        (addr1, 1, 21),
                    ],
                )
                self.assertEqual(len(bank_overlap.check_bank_overlaps(sym)), 1)

    def test_missing_or_malformed_symbols_fail(self):
        with self.assertRaises(FileNotFoundError):
            bank_overlap.check_bank_overlaps(self.path)

        bad_inputs = [
            "",
            "[labels]\n20:8000 Label\n",
            "[source files]\n0000 01234567 Core/a.asm\n",
            "[source files]\nbad\n[addr-to-line mapping]\n20:8000 0000:00000001\n",
            "[source files]\n0000 01234567 Core/a.asm\n[addr-to-line mapping]\n20:8000 bad\n",
            "[source files]\n0000 01234567 Core/a.asm\n[addr-to-line mapping]\n20:8000 0001:00000001\n",
        ]
        for content in bad_inputs:
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")
                with self.assertRaises(ValueError):
                    bank_overlap.check_bank_overlaps(self.path)

    def test_cli_pass_fail_and_missing_file(self):
        missing = subprocess.run(
            [sys.executable, str(CHECKER_PATH), "--symbols", str(self.path)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(missing.returncode, 1)
        self.assertIn("Error:", missing.stdout)
        self.assertNotIn("[+]", missing.stdout)

        clean_sym = self.write_sym(
            ["Overworld/a.asm", "Overworld/b.asm"],
            [("34:B700", 0, 10), ("34:BC00", 1, 20)],
        )
        passed = subprocess.run(
            [sys.executable, str(CHECKER_PATH), "--symbols", str(clean_sym)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(passed.returncode, 0, passed.stderr)
        self.assertIn("[+]", passed.stdout)

        bad_sym = self.write_sym(
            ["Overworld/liftables_palette_fix.asm", "Sprites/NPCs/wayward_villager.asm"],
            [
                ("34:B800", 0, 316),
                ("34:B96B", 0, 491),
                ("34:B800", 1, 176),
                ("34:B96B", 1, 387),
            ],
        )
        failed = subprocess.run(
            [sys.executable, str(CHECKER_PATH), "--symbols", str(bad_sym)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(failed.returncode, 1)
        self.assertIn("$34:B800-$B96B", failed.stdout)
        self.assertIn("Overworld/liftables_palette_fix.asm", failed.stdout)
        self.assertIn("Sprites/NPCs/wayward_villager.asm", failed.stdout)

    def test_package_beta_bps_wires_bank_overlap_companion_gate(self):
        rom = Path(self.temp.name) / "oos168x.sfc"
        rom.write_bytes(b"\x00" * 16)
        sym = self.write_sym(
            ["Overworld/a.asm"],
            [("34:B800", 0, 10)],
        )

        def fake_run(cmd, cwd=None, capture_output=True, text=True):
            rc = 1 if Path(cmd[1]).name == "check_bank_overlap.py" else 0
            return subprocess.CompletedProcess(cmd, rc, stdout="overlap fail" if rc else "ok", stderr="")

        with mock.patch.object(package_beta_bps.subprocess, "run", side_effect=fake_run):
            ok, results = package_beta_bps.run_static_gates(
                rom, symbols_path=sym, require_symbols=True, repo_root=ROOT
            )
        self.assertFalse(ok)
        by_name = {item["name"]: item for item in results}
        self.assertIn("zscream_overlap", by_name)
        self.assertIn("bank_overlap", by_name)
        self.assertEqual(by_name["zscream_overlap"]["status"], "passed")
        self.assertEqual(by_name["bank_overlap"]["status"], "failed")
        self.assertEqual(by_name["bank_overlap"]["exit_code"], 1)


if __name__ == "__main__":
    unittest.main()
