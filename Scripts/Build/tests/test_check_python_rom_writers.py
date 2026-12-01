"""Tests for Scripts/Build/check_python_rom_writers.py (shrink-only ROM writer gate)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_python_rom_writers as gate  # noqa: E402

ROM_STAGER = textwrap.dedent(
    """
    import argparse
    from pathlib import Path

    def main():
        ap = argparse.ArgumentParser()
        ap.add_argument("--rom", type=Path)
        ap.add_argument("--out", type=Path, help="Output private ROM path")
        args = ap.parse_args()
        buf = bytearray(args.rom.read_bytes())
        buf[0x1234] = 0x42
        args.out.write_bytes(buf)
    """
)

PNG_WRITER = textwrap.dedent(
    """
    from pathlib import Path

    def save(rom_path: Path, png: bytes) -> None:
        (Path("out") / "preview.png").write_bytes(png)
    """
)


class ScanSourceTests(unittest.TestCase):
    def test_detects_stager_writing_rom_via_cli_output(self):
        kinds = [s.kind for s in gate.scan_source(ROM_STAGER)]
        self.assertEqual(kinds, ["write_bytes"])

    def test_detects_open_wb_on_sfc_literal(self):
        src = 'with open("Roms/oos168.sfc", "r+b") as f:\n    f.write(b"x")\n'
        self.assertEqual([s.kind for s in gate.scan_source(src)], ["open"])

    def test_detects_shutil_copy_onto_yazeproj_rom(self):
        src = 'import shutil\nshutil.copy2(src, "Oracle-of-Secrets.yazeproj/rom")\n'
        self.assertEqual([s.kind for s in gate.scan_source(src)], ["copy"])

    def test_detects_room_bin_writer(self):
        src = 'from pathlib import Path\nPath("Dungeons/rooms/room_035-remix.bin").write_bytes(data)\n'
        self.assertEqual([s.kind for s in gate.scan_source(src)], ["write_bytes"])

    def test_ignores_png_and_text_writes(self):
        self.assertEqual(gate.scan_source(PNG_WRITER), [])
        self.assertEqual(gate.scan_source('open("rom_notes.txt", "w").write("hi")\n'), [])

    def test_ignores_read_only_rom_access(self):
        src = 'import mmap\nwith open("a.sfc", "rb") as f:\n    m = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)\n'
        self.assertEqual(gate.scan_source(src), [])

    def test_ignores_helper_function_name_containing_rom(self):
        src = 'from pathlib import Path\nOUT = Path("Data/graphics/x.4bpp")\nOUT.write_bytes(encode_rom_blocks(grid))\n'
        self.assertEqual(gate.scan_source(src), [])


class RepoCheckTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.write("Scripts/Build/legacy_stamp.py", ROM_STAGER)
        self.write("Scripts/Graphics/preview.py", PNG_WRITER)
        self.write("Scripts/Build/tests/test_fixture.py", ROM_STAGER)  # tests are exempt
        self.set_allowlist(["Scripts/Build/legacy_stamp.py"])

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        subprocess.run(["git", "-C", str(self.root), "add", rel], check=True)

    def set_allowlist(self, paths: list[str], **overrides) -> None:
        entries = [{"path": p, "reason": "legacy build step", "port_target": "z3ed rom stamp"} for p in paths]
        for entry in entries:
            entry.update(overrides)
        self.write(gate.ALLOWLIST_REL, json.dumps({"entries": entries}))

    def test_allowlisted_writer_passes(self):
        errors, writers = gate.check(self.root)
        self.assertEqual(errors, [])
        self.assertEqual(sorted(writers), ["Scripts/Build/legacy_stamp.py"])

    def test_new_writer_fails(self):
        self.write("Scripts/Proposals/stage_sea_zora_v3.py", ROM_STAGER)
        errors, _ = gate.check(self.root)
        self.assertEqual(len(errors), 1)
        self.assertIn("NEW Python ROM/map/room writer: Scripts/Proposals/stage_sea_zora_v3.py", errors[0])

    def test_new_writer_fails_in_paths_mode(self):
        self.write("Scripts/Generate/stage_new.py", ROM_STAGER)
        errors, _ = gate.check(self.root, ["Scripts/Generate/stage_new.py"])
        self.assertTrue(any("stage_new.py" in e for e in errors))

    def test_stale_entry_for_deleted_file_fails(self):
        (self.root / "Scripts/Build/legacy_stamp.py").unlink()
        subprocess.run(["git", "-C", str(self.root), "rm", "-q", "--cached", "Scripts/Build/legacy_stamp.py"], check=True)
        errors, _ = gate.check(self.root)
        self.assertEqual(len(errors), 1)
        self.assertIn("STALE allowlist entry: Scripts/Build/legacy_stamp.py no longer exists", errors[0])

    def test_stale_entry_for_deleted_file_fails_in_paths_mode(self):
        (self.root / "Scripts/Build/legacy_stamp.py").unlink()
        errors, _ = gate.check(self.root, ["Scripts/Build/legacy_stamp.py"])
        self.assertTrue(any("no longer exists" in e for e in errors))

    def test_stale_entry_for_file_that_stopped_writing_fails(self):
        self.write("Scripts/Build/legacy_stamp.py", "print('ported to z3ed')\n")
        errors, _ = gate.check(self.root)
        self.assertEqual(len(errors), 1)
        self.assertIn("no longer writes ROM/map data", errors[0])

    def test_entry_without_reason_or_port_target_fails(self):
        self.set_allowlist(["Scripts/Build/legacy_stamp.py"], reason="", port_target="")
        errors, _ = gate.check(self.root)
        self.assertTrue(any("non-empty 'reason'" in e for e in errors))
        self.assertTrue(any("non-empty 'port_target'" in e for e in errors))

    def test_missing_allowlist_treats_every_writer_as_new(self):
        (self.root / gate.ALLOWLIST_REL).unlink()
        errors, _ = gate.check(self.root)
        self.assertEqual(len(errors), 1)
        self.assertIn("NEW Python ROM/map/room writer: Scripts/Build/legacy_stamp.py", errors[0])

    def test_plain_folder_snapshot_is_scanned_without_git(self):
        # pre_commit_gate runs the check on a `git checkout-index` snapshot (no .git).
        import shutil

        with tempfile.TemporaryDirectory() as snap:
            snap_root = Path(snap)
            for rel in ("Scripts/Build/legacy_stamp.py", gate.ALLOWLIST_REL):
                (snap_root / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(self.root / rel, snap_root / rel)
            (snap_root / "Scripts/Generate").mkdir(parents=True)
            (snap_root / "Scripts/Generate/stage_x.py").write_text(ROM_STAGER, encoding="utf-8")
            errors, writers = gate.check(snap_root)
            self.assertEqual(sorted(writers), ["Scripts/Build/legacy_stamp.py", "Scripts/Generate/stage_x.py"])
            self.assertEqual(len(errors), 1)
            self.assertIn("stage_x.py", errors[0])

    def test_cli_exit_codes(self):
        self.assertEqual(gate.main(["--root", str(self.root)]), 0)
        self.write("Scripts/Rooms/stage_rooms.py", ROM_STAGER)
        self.assertEqual(gate.main(["--root", str(self.root)]), 1)
        # Paths mode with an unrelated file still passes.
        self.assertEqual(gate.main(["--root", str(self.root), "--paths", "Scripts/Graphics/preview.py"]), 0)


if __name__ == "__main__":
    unittest.main()
