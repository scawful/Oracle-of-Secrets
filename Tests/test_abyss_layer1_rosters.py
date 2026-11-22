#!/usr/bin/env python3
"""Unit tests for Scripts/Proposals/stage_abyss_layer1_rosters_20261122.py.

All tests operate on temporary synthetic ROM buffers in TemporaryDirectory() so
they are deterministic, side-effect-free, and safe in CI without scratch ROMs.
"""

from __future__ import annotations

import hashlib
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))

import stage_abyss_layer1_rosters_20261122 as stage  # noqa: E402


def _write_u16_le(buf: bytearray, offset: int, val: int) -> None:
    buf[offset] = val & 0xFF
    buf[offset + 1] = (val >> 8) & 0xFF


def _build_synthetic_base_rom() -> bytearray:
    """Construct a minimal 2 MB synthetic ROM containing required tables & pointers."""
    rom = bytearray(0x200000)

    # Seed existing referenced OW SpriteBlockset entries
    rom[stage.SPRITE_BLOCKSET_PC + 0x16 * 4:stage.SPRITE_BLOCKSET_PC + 0x16 * 4 + 4] = bytes([0x16, 0x57, 0x18, 0x19])

    # Set expected base sprGfx bytes for DW $40-$7F
    for area_id, (pre_gfx, _) in stage.AREA_SPR_GFX_EDITS.items():
        rom[stage.OW_SPR_GFX_DW_PC + (area_id - 0x40)] = pre_gfx
    for area_id, expected_gfx in stage.PRESERVED_AREA_SPR_GFX.items():
        rom[stage.OW_SPR_GFX_DW_PC + (area_id - 0x40)] = expected_gfx

    # Populate Bank $09 OW sprite lists starting at PC 0x048000 (SNES $09:8000)
    cursor_pc = 0x048000
    empty_pc = cursor_pc
    rom[cursor_pc] = 0xFF
    cursor_pc += 1
    empty_ptr16 = 0x8000 + (empty_pc - 0x048000)

    for ph_ptr_table in stage.OW_SPR_PTRS_EXPANDED:
        for area in range(0xC0):
            _write_u16_le(rom, ph_ptr_table + area * 2, empty_ptr16)

    def set_list(area: int, phase: int, items: list[tuple[int, int, int]]) -> None:
        nonlocal cursor_pc
        ptr16 = 0x8000 + (cursor_pc - 0x048000)
        for sid, x, y in items:
            rom[cursor_pc] = y
            rom[cursor_pc + 1] = x
            rom[cursor_pc + 2] = sid
            cursor_pc += 3
        rom[cursor_pc] = 0xFF
        cursor_pc += 1
        _write_u16_le(rom, stage.OW_SPR_PTRS_EXPANDED[phase] + area * 2, ptr16)

    # Seed realistic preimages incl. protected areas and §4.4 OOB sprites
    set_list(0x4B, 1, [(0x12, 39, 22), (0x1D, 14, 22)])
    set_list(0x63, 1, [(0x55, 22, 34), (0xAE, 19, 49)])
    set_list(0x50, 1, [(0x0A, 17, 18), (0xE3, 16, 6)])
    set_list(0x5A, 1, [(0x0D, 24, 25), (0x08, 7, 17)])
    set_list(0x5A, 2, [(0x08, 18, 12)])
    set_list(0x51, 1, [(0xB9, 4, 9), (0x0B, 4, 19)])
    set_list(0x51, 2, [(0xB9, 4, 9)])
    set_list(0x5B, 1, [(0x52, 2, 46), (0x55, 12, 23), (0x0D, 17, 12), (0x25, 20, 26), (0x14, 7, 5), (0x17, 10, 13), (0xB8, 28, 23), (0xB8, 26, 41)])
    set_list(0x5D, 2, [(0x71, 12, 19), (0xB3, 53, 24), (0xB3, 53, 24)])
    set_list(0x65, 1, [(0x52, 6, 44), (0x1D, 5, 23)])
    set_list(0x65, 2, [(0x1D, 7, 8), (0x1D, 6, 40)])
    set_list(0x75, 1, [(0xA2, 13, 18), (0x58, 56, 27), (0x58, 56, 27)])
    set_list(0x75, 2, [(0xA2, 13, 18)])
    set_list(0x76, 1, [(0x55, 5, 58), (0x58, 48, 32), (0x08, 10, 35)])
    return rom


def _install_mock_z3ed(bin_dir: Path) -> Path:
    """Create an executable mock z3ed script supporting remove/add sprite mutations in Bank $09."""
    mock = bin_dir / "z3ed"
    mock.write_text(
        f"""#!/usr/bin/env python3
import sys
from pathlib import Path
sys.path.insert(0, {str(ROOT / "Scripts" / "Proposals")!r})
import stage_abyss_layer1_rosters_20261122 as st

cmd = sys.argv[1]
opts = {{}}
for a in sys.argv[2:]:
    if a.startswith("--") and "=" in a:
        k, v = a[2:].split("=", 1)
        opts[k] = v

rom_path = Path(opts["rom"])
screen = int(opts["screen"], 16)
phase = int(opts["phase"])
buf = bytearray(rom_path.read_bytes())

# Read current sprite list
cur = st.read_ow_sprites_rom(buf, screen, phase)
if cmd == "overworld-remove-sprite":
    idx = int(opts["index"])
    exp = int(opts["expect-id"], 16)
    assert cur[idx][0] == exp, f"expect-id mismatch: {{cur[idx][0]:02X}} != {{exp:02X}}"
    del cur[idx]
elif cmd == "overworld-add-sprite":
    sid = int(opts["id"], 16)
    x = int(opts["x"])
    y = int(opts["y"])
    cur.append((sid, x, y))
else:
    raise SystemExit(f"unsupported mock cmd: {{cmd}}")

# Allocate new list at free Bank $09 space (>= 0x04A000, ptr16 >= 0xA000) and update pointer
ptr_off = st.OW_SPR_PTRS_EXPANDED[phase] + screen * 2
meta_off = 0x1FF000
used_end = int.from_bytes(buf[meta_off:meta_off+2], "little") or 0x2000
pc = 0x048000 + used_end
ptr16 = 0x8000 + used_end
for sid, x, y in cur:
    buf[pc] = y
    buf[pc + 1] = x
    buf[pc + 2] = sid
    pc += 3
buf[pc] = 0xFF
pc += 1
new_end = pc - 0x048000
buf[meta_off:meta_off+2] = new_end.to_bytes(2, "little")
buf[ptr_off:ptr_off+2] = ptr16.to_bytes(2, "little")

# Create a .bak file like real z3ed so cleanup logic is exercised
(rom_path.parent / (rom_path.name + ".bak")).write_bytes(b"bak")
rom_path.write_bytes(buf)
print('{{"save_status":"saved"}}')
""",
        encoding="utf-8",
    )
    mock.chmod(mock.stat().st_mode | stat.S_IEXEC)
    return mock


class AbyssLayer1RostersTest(unittest.TestCase):
    def test_01_validate_safe_write_target_blocks_protected_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            valid_sfc = tmp_path / "scratch.sfc"
            valid_sfc.write_bytes(b"\x00" * 16)
            self.assertEqual(stage.validate_safe_write_target(valid_sfc), valid_sfc.resolve())

            yaze_bundle = tmp_path / "OracleOfSecrets.yazeproj" / "rom"
            yaze_bundle.mkdir(parents=True)
            bad_yaze = yaze_bundle / "test.sfc"
            bad_yaze.write_bytes(b"\x00" * 16)
            with self.assertRaises(PermissionError):
                stage.validate_safe_write_target(bad_yaze)

            roms_dir = tmp_path / "Roms"
            roms_dir.mkdir()
            bad_roms = roms_dir / "oos168.sfc"
            bad_roms.write_bytes(b"\x00" * 16)
            with self.assertRaises(PermissionError):
                stage.validate_safe_write_target(bad_roms)

            devbuilds = tmp_path / "DevBuilds"
            devbuilds.mkdir()
            bad_dev = devbuilds / "beta.sfc"
            bad_dev.write_bytes(b"\x00" * 16)
            with self.assertRaises(PermissionError):
                stage.validate_safe_write_target(bad_dev)

            worktree_file = ROOT / "Scripts" / "Proposals" / "stage_abyss_layer1_rosters_20261122.py"
            with self.assertRaises(PermissionError):
                stage.validate_safe_write_target(worktree_file)

            non_sfc = tmp_path / "notes.txt"
            non_sfc.write_text("hi", encoding="utf-8")
            with self.assertRaises(ValueError):
                stage.validate_safe_write_target(non_sfc)

    def test_02_protected_large_areas_never_in_edit_plan(self) -> None:
        self.assertEqual(stage.PROTECTED_LARGE_AREAS[0x4B], (0x4B, 0x4C, 0x53, 0x54))
        self.assertEqual(stage.PROTECTED_LARGE_AREAS[0x63], (0x63, 0x64, 0x6B, 0x6C))
        self.assertTrue(stage.PROTECTED_AREA_IDS.isdisjoint(stage.AREA_SPR_GFX_EDITS))
        for area_id, _phase in stage.TARGET_SPRITE_LISTS:
            self.assertNotIn(area_id, stage.PROTECTED_AREA_IDS)
        self.assertEqual(stage.PRESERVED_AREA_SPR_GFX[0x50], 0x0C)
        self.assertEqual(stage.PRESERVED_AREA_SPR_GFX[0x5A], 0x16)
        self.assertEqual(stage.PRESERVED_AREA_SPR_GFX[0x5B], 0x16)
        self.assertEqual(stage.PRESERVED_AREA_SPR_GFX[0x76], 0x16)
        self.assertNotIn(0x5A, stage.AREA_SPR_GFX_EDITS)
        self.assertNotIn((0x5A, 1), stage.TARGET_SPRITE_LISTS)
        self.assertNotIn((0x5A, 2), stage.TARGET_SPRITE_LISTS)

    def test_03_spriteset_allocations_and_slot_rules(self) -> None:
        for bs_id, (pre, tgt) in stage.SPRITE_BLOCKSET_EDITS.items():
            self.assertLess(bs_id, 0x40)
            self.assertEqual(pre, (0, 0, 0, 0))
            self.assertEqual(len(tgt), 4)
        self.assertEqual(stage.decode_blockset_global(stage.SPRITE_BLOCKSET_EDITS[0x34][1]), [0x89, 0x82, 0x8B, 0xAE])
        self.assertEqual(stage.decode_blockset_global(stage.SPRITE_BLOCKSET_EDITS[0x35][1]), [0xB0, 0x82, 0x8B, 0x88])
        self.assertEqual(stage.decode_blockset_global(stage.SPRITE_BLOCKSET_EDITS[0x36][1]), [0x89, 0x82, 0x8B, 0x8E])

        # Verify NightPoe never overlaps Sword&Shield on 0x58 or SeaUrchin/Cucco anywhere
        for (area, phase), entries in stage.TARGET_SPRITE_LISTS.items():
            sids = {sid for sid, _, _ in entries}
            if 0xB4 in sids:
                self.assertFalse(sids & {0xAE, 0x0B}, f"0x{area:02X} p{phase} NightPoe + AE/0B")
                if area == 0x58:
                    self.fail("NightPoe must not be staged on 0x58 with Sword&Shield 0x52")
            if 0x77 in sids:
                self.assertNotIn(0x08, sids)

    def test_04_preimage_guard_catches_unexpected_bytes(self) -> None:
        rom = _build_synthetic_base_rom()
        self.assertEqual(stage.check_preimages(rom), [])

        bad = bytearray(rom)
        bad[stage.SPRITE_BLOCKSET_PC + 0x34 * 4] = 0x99
        errs = stage.check_preimages(bad)
        self.assertEqual(len(errs), 1)
        self.assertIn("SpriteBlockset 0x34", errs[0])

        bad2 = bytearray(rom)
        bad2[stage.OW_SPR_GFX_DW_PC + (0x50 - 0x40)] = 0x34
        errs2 = stage.check_preimages(bad2)
        self.assertEqual(len(errs2), 1)
        self.assertIn("Preserved area 0x50", errs2[0])

    def test_05_dry_run_write_verify_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            rom_path = tmp_path / "scratch_abyss.sfc"
            rom_path.write_bytes(_build_synthetic_base_rom())
            mock_z3ed = _install_mock_z3ed(tmp_path)

            base_sha = hashlib.sha256(rom_path.read_bytes()).hexdigest()

            # 1. Dry-run makes zero mutations
            dry = stage.stage_layer1_rosters(rom_path, write=False, z3ed_bin=mock_z3ed)
            self.assertEqual(dry["mode"], "dry-run")
            self.assertEqual(hashlib.sha256(rom_path.read_bytes()).hexdigest(), base_sha)
            self.assertEqual(len(dry["blockset_changes"]), 3)
            self.assertEqual(len(dry["area_gfx_changes"]), len(stage.AREA_SPR_GFX_EDITS))
            self.assertGreater(len(dry["sprite_list_changes"]), 0)

            # 2. First write mutates scratch copy, cleans .bak, preserves L$4B/L$63, passes verify
            res1 = stage.stage_layer1_rosters(rom_path, write=True, z3ed_bin=mock_z3ed)
            self.assertEqual(res1["mode"], "write")
            self.assertFalse(res1["idempotent_noop"])
            self.assertNotEqual(res1["after_sha256"], base_sha)
            self.assertEqual(list(tmp_path.glob("*.bak*")), [])
            self.assertEqual(stage.verify_staged_rom(rom_path.read_bytes()), [])

            # Protected and reserved areas untouched
            staged_bytes = rom_path.read_bytes()
            self.assertEqual(stage.read_ow_sprites_rom(staged_bytes, 0x4B, 1), [(0x12, 39, 22), (0x1D, 14, 22)])
            self.assertEqual(stage.read_ow_sprites_rom(staged_bytes, 0x63, 1), [(0x55, 22, 34), (0xAE, 19, 49)])
            self.assertEqual(stage.read_ow_sprites_rom(staged_bytes, 0x50, 1), [(0x0A, 17, 18), (0xE3, 16, 6)])
            self.assertEqual(stage.read_ow_sprites_rom(staged_bytes, 0x5A, 1), [(0x0D, 24, 25), (0x08, 7, 17)])
            self.assertEqual(stage.read_ow_sprites_rom(staged_bytes, 0x5A, 2), [(0x08, 18, 12)])

            # 3. Second write is an exact SHA-256 idempotent no-op
            res2 = stage.stage_layer1_rosters(rom_path, write=True, z3ed_bin=mock_z3ed)
            self.assertTrue(res2["idempotent_noop"])
            self.assertEqual(res2["before_sha256"], res1["after_sha256"])
            self.assertEqual(res2["after_sha256"], res1["after_sha256"])
            self.assertEqual(res2["blockset_changes"], [])
            self.assertEqual(res2["area_gfx_changes"], [])
            self.assertEqual(res2["sprite_list_changes"], [])


if __name__ == "__main__":
    unittest.main()
