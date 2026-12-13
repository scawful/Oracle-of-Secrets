"""Unit tests for Scripts/Generate/sync_sprite_sets_night_p2_vram.py snapshot checks.

Runs entirely on synthetic temp ROMs and temp snapshot files; never touches Roms/
or any live .yazeproj bundle.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "Scripts" / "Generate" / "sync_sprite_sets_night_p2_vram.py"
MANIFEST = ROOT / "Data" / "overworld" / "sprite_sets_night_p2_vram.json"

sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
import sync_sprite_sets_night_p2_vram as sync  # noqa: E402


def _build_synthetic_rom(profile: dict, *, ptr_base: int | None = None) -> bytes:
    st = sync.st
    data = bytearray(0x400000)
    for table in st.OW_SPR_PTRS_EXPANDED:
        data[table:table + 0x140] = (0x8100).to_bytes(2, "little") * 0xA0
    data[st.snes_to_pc(0x098100)] = 0xFF
    data[st.MAP_2F_P0_PAL_PC] = st.MAP_2F_TARGET_PAL
    for idx, row in enumerate(profile["maps"]):
        area = int(row["map_id"], 16)
        ptr = (
            int(row["ptr_snes"].split(":")[1], 16)
            if ptr_base is None
            else ptr_base + idx * 0x20
        )
        pc = st.snes_to_pc(0x090000 | ptr)
        slot = st.OW_SPR_PTRS_EXPANDED[2] + area * 2
        data[slot:slot + 2] = ptr.to_bytes(2, "little")
        for entry, sid in zip(row["entries"], row["before_sprite_ids"]):
            data[pc:pc + 3] = bytes([entry["y"], entry["x"], int(sid, 16)])
            pc += 3
        data[pc] = 0xFF
    return bytes(data)


class TestSyncSpriteSetsNightP2Vram(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest_data = json.loads(MANIFEST.read_text(encoding="utf-8"))
        cls.profiles = cls.manifest_data["profiles"]

    def _make_temp_repo(self, scratch: str) -> tuple[Path, Path, Path]:
        tmp_root = Path(scratch) / "repo"
        ow_dir = tmp_root / "Data" / "overworld"
        ow_dir.mkdir(parents=True)
        manifest_copy = ow_dir / "sprite_sets_night_p2_vram.json"
        shutil.copy2(MANIFEST, manifest_copy)
        asm_path = ow_dir / "sprite_sets_night_p2_vram.asm"
        return tmp_root, manifest_copy, asm_path

    def test_check_passes_for_matching_bound_snapshot_without_modifying_rom(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            tmp_root, manifest_copy, asm_path = self._make_temp_repo(scratch)
            rom = Path(scratch) / "rev5_repacked.sfc"
            rom_bytes = _build_synthetic_rom(self.profiles["yazeproj_b83"], ptr_base=0xD300)
            rom.write_bytes(rom_bytes)

            sync.bind_project_rosters(rom, manifest_copy, asm_path)
            ok, msg = sync.check_rom_snapshot(rom, manifest_copy, asm_path)
            self.assertTrue(ok, msg)
            self.assertIn("snapshot matches", msg)

            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(tmp_root), "--rom", str(rom), "--check"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("snapshot matches", proc.stdout)
            self.assertEqual(rom.read_bytes(), rom_bytes)

    def test_check_fails_clearly_when_base_rom_pointers_mismatch_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            tmp_root, manifest_copy, asm_path = self._make_temp_repo(scratch)
            rev5_rom = Path(scratch) / "rev5_live.sfc"
            oos168_rom = Path(scratch) / "oos168.sfc"
            rev5_rom.write_bytes(_build_synthetic_rom(self.profiles["yazeproj_b83"], ptr_base=0xD300))
            oos168_bytes = _build_synthetic_rom(self.profiles["base_oos168"], ptr_base=None)
            oos168_rom.write_bytes(oos168_bytes)

            sync.bind_project_rosters(rev5_rom, manifest_copy, asm_path)

            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(tmp_root), "--rom", str(oos168_rom), "--check"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertIn("Map $1A p2", proc.stderr)
            self.assertIn("$09:CFC0", proc.stderr)
            self.assertIn("$09:D300", proc.stderr)
            self.assertIn("--bind-project-rosters", proc.stderr)
            self.assertIn("dev_project_build.py", proc.stderr)
            self.assertEqual(oos168_rom.read_bytes(), oos168_bytes)

    def test_check_accepts_dual_profile_branches_and_rejects_drifted_anchor(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            _, manifest_copy, asm_path = self._make_temp_repo(scratch)
            rev5_rom = Path(scratch) / "rev5.sfc"
            oos168_rom = Path(scratch) / "oos168.sfc"
            drifted_rom = Path(scratch) / "drifted.sfc"
            rev5_rom.write_bytes(_build_synthetic_rom(self.profiles["yazeproj_b83"], ptr_base=0xD300))
            oos168_rom.write_bytes(_build_synthetic_rom(self.profiles["base_oos168"], ptr_base=None))
            drifted_rom.write_bytes(_build_synthetic_rom(self.profiles["yazeproj_b83"], ptr_base=0xD500))

            _, dual_asm = sync.emit_dual(rev5_rom, oos168_rom)
            asm_path.write_text(dual_asm, encoding="utf-8")

            ok_rev5, msg_rev5 = sync.check_rom_snapshot(rev5_rom, manifest_copy, asm_path)
            self.assertTrue(ok_rev5, msg_rev5)
            self.assertIn("branch matches", msg_rev5)

            ok_base, msg_base = sync.check_rom_snapshot(oos168_rom, manifest_copy, asm_path)
            self.assertTrue(ok_base, msg_base)
            self.assertIn("branch matches", msg_base)

            ok_drift, msg_drift = sync.check_rom_snapshot(drifted_rom, manifest_copy, asm_path)
            self.assertFalse(ok_drift)
            self.assertIn("$09:D500", msg_drift)

    def test_check_rejects_corrupted_snapshot_body_when_pointers_match(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            _, manifest_copy, asm_path = self._make_temp_repo(scratch)
            rom = Path(scratch) / "rev5.sfc"
            rom.write_bytes(_build_synthetic_rom(self.profiles["yazeproj_b83"], ptr_base=0xD300))
            sync.bind_project_rosters(rom, manifest_copy, asm_path)

            asm_path.write_text(
                asm_path.read_text(encoding="utf-8").replace("db $13", "db $01"),
                encoding="utf-8",
            )
            ok, msg = sync.check_rom_snapshot(rom, manifest_copy, asm_path)
            self.assertFalse(ok)
            self.assertIn("body does not match", msg)

    def test_check_rejects_unrecognized_roster_overlap_and_missing_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            tmp_root, manifest_copy, asm_path = self._make_temp_repo(scratch)
            rom = Path(scratch) / "rev5.sfc"
            rev5_bytes = _build_synthetic_rom(self.profiles["yazeproj_b83"], ptr_base=0xD300)
            rom.write_bytes(rev5_bytes)

            ok_missing, msg_missing = sync.check_rom_snapshot(rom, manifest_copy, asm_path)
            self.assertFalse(ok_missing)
            self.assertIn("missing night sprite snapshot", msg_missing)

            sync.bind_project_rosters(rom, manifest_copy, asm_path)

            bad_roster = bytearray(rev5_bytes)
            bad_roster[sync.st.snes_to_pc(0x09D300) + 2] = 0x99
            rom.write_bytes(bad_roster)
            ok_bad, msg_bad = sync.check_rom_snapshot(rom, manifest_copy, asm_path)
            self.assertFalse(ok_bad)
            self.assertIn("Unrecognized night sprite roster", msg_bad)

            overlap = bytearray(rev5_bytes)
            p0_slot = sync.st.OW_SPR_PTRS_EXPANDED[0]
            overlap[p0_slot:p0_slot + 2] = (0xD300).to_bytes(2, "little")
            rom.write_bytes(overlap)
            ok_ov, msg_ov = sync.check_rom_snapshot(rom, manifest_copy, asm_path)
            self.assertFalse(ok_ov)
            self.assertIn("overlaps", msg_ov)

            missing_rom = Path(scratch) / "absent.sfc"
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(tmp_root), "--rom", str(missing_rom), "--check"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertIn("missing ROM", proc.stderr)


if __name__ == "__main__":
    unittest.main()
