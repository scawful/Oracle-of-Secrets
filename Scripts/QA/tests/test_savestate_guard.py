"""Unit tests for Scripts/QA/savestate_guard.py."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

QA_DIR = Path(__file__).resolve().parents[1]
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

import savestate_guard as sg


class TestSavestateGuard(unittest.TestCase):
    def test_refuses_unprovenanced_savestate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "game.sfc"
            state = p / "old.mss"
            rom.write_bytes(b"ROM-A")
            state.write_bytes(b"STATE-BYTES")
            with self.assertRaises(sg.SavestateMismatchError):
                sg.require_matching_savestate(state, rom_path=rom)

    def test_stamp_and_accept_matching_rom(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "game.sfc"
            state = p / "fresh.mss"
            rom.write_bytes(b"ROM-A")
            state.write_bytes(b"STATE-BYTES")
            sidecar = sg.stamp_savestate_sidecar(state, rom_path=rom)
            self.assertTrue(sidecar.is_file())
            meta = sg.require_matching_savestate(state, rom_path=rom)
            self.assertEqual(meta["state_file"], "fresh.mss")

    def test_refuses_cross_build_rom(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom_a = p / "a.sfc"
            rom_b = p / "b.sfc"
            state = p / "a.mss"
            rom_a.write_bytes(b"ROM-A")
            rom_b.write_bytes(b"ROM-B")
            state.write_bytes(b"STATE-BYTES")
            sg.stamp_savestate_sidecar(state, rom_path=rom_a)
            with self.assertRaises(sg.SavestateMismatchError):
                sg.require_matching_savestate(state, rom_path=rom_b)

    def test_refuses_tampered_state_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "a.sfc"
            state = p / "a.mss"
            rom.write_bytes(b"ROM-A")
            state.write_bytes(b"STATE-BYTES")
            sg.stamp_savestate_sidecar(state, rom_path=rom)
            state.write_bytes(b"MUTATED-BYTES")
            with self.assertRaises(sg.SavestateMismatchError):
                sg.require_matching_savestate(state, rom_path=rom)

    def test_accepts_existing_bookmark_json_sidecar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "a.sfc"
            state = p / "ckpt.mss"
            rom.write_bytes(b"ROM-A")
            state.write_bytes(b"STATE-BYTES")
            sha256, sha1 = sg._file_hashes(rom)
            (p / "ckpt.json").write_text(json.dumps({"rom_sha256": sha256, "rom_sha1": sha1}))
            meta = sg.require_matching_savestate(state, rom_path=rom)
            self.assertEqual(meta["rom_sha256"], sha256)


if __name__ == "__main__":
    unittest.main()
