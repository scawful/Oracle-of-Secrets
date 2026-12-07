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


class _FakeBridge:
    def __init__(self, info: dict | None) -> None:
        self._info = info

    def get_rom_info(self) -> dict | None:
        return self._info


class TestSavestateGuard(unittest.TestCase):
    def _assert_cold_boot_msg(self, exc: Exception) -> None:
        msg = str(exc)
        self.assertIn("Cold-boot from a .srm battery save", msg)

    def test_refuses_unprovenanced_savestate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "game.sfc"
            state = p / "old.mss"
            rom.write_bytes(b"ROM-A")
            state.write_bytes(b"STATE-BYTES")
            with self.assertRaises(sg.SavestateMismatchError) as ctx:
                sg.require_matching_savestate(state, rom_path=rom)
            self._assert_cold_boot_msg(ctx.exception)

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
            with self.assertRaises(sg.SavestateMismatchError) as ctx:
                sg.require_matching_savestate(state, rom_path=rom_b)
            self._assert_cold_boot_msg(ctx.exception)

    def test_refuses_tampered_state_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "a.sfc"
            state = p / "a.mss"
            rom.write_bytes(b"ROM-A")
            state.write_bytes(b"STATE-BYTES")
            sg.stamp_savestate_sidecar(state, rom_path=rom)
            state.write_bytes(b"MUTATED-BYTES")
            with self.assertRaises(sg.SavestateMismatchError) as ctx:
                sg.require_matching_savestate(state, rom_path=rom)
            self._assert_cold_boot_msg(ctx.exception)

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

    def test_extract_hashes_playable_sha256_without_rom_dict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "a.sfc"
            state = p / "p.mss"
            rom.write_bytes(b"ROM-PLAYABLE")
            state.write_bytes(b"STATE-PLAYABLE")
            sha256, _ = sg._file_hashes(rom)
            (p / "p.json").write_text(json.dumps({"playable_sha256": sha256}))
            meta = sg.require_matching_savestate(state, rom_path=rom)
            self.assertEqual(meta["playable_sha256"], sha256)

    def test_refuses_missing_target_rom_identity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            state = p / "s.mss"
            state.write_bytes(b"STATE")
            with self.assertRaises(sg.SavestateMismatchError) as ctx:
                sg.require_matching_savestate(state)
            self._assert_cold_boot_msg(ctx.exception)

    def test_inline_metadata_requires_state_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "a.sfc"
            state = p / "s.lssf"
            rom.write_bytes(b"ROM-A")
            state.write_bytes(b"STATE-A")
            sha256, _ = sg._file_hashes(rom)
            with self.assertRaises(sg.SavestateMismatchError) as ctx:
                sg.require_matching_savestate(
                    state,
                    rom_path=rom,
                    metadata={"rom_sha256": sha256},
                )
            self._assert_cold_boot_msg(ctx.exception)

            state_sha256, _ = sg._file_hashes(state)
            meta = sg.require_matching_savestate(
                state,
                rom_path=rom,
                metadata={"rom_sha256": sha256, "state_sha256": state_sha256},
            )
            self.assertEqual(meta["state_sha256"], state_sha256)

    def test_live_snapshot_bytes_guard(self) -> None:
        blob = b"LIVE-SNAPSHOT-BYTES-UNIQUE-1"
        rom_a = "a" * 64
        rom_b = "b" * 64
        with self.assertRaises(sg.SavestateMismatchError) as ctx:
            sg.require_matching_savestate_bytes(blob, rom_sha256=rom_a)
        self._assert_cold_boot_msg(ctx.exception)

        sg.register_live_snapshot(blob, rom_sha256=rom_a)
        meta = sg.require_matching_savestate_bytes(blob, rom_sha256=rom_a)
        self.assertEqual(meta["source"], "live_snapshot")

        with self.assertRaises(sg.SavestateMismatchError) as ctx2:
            sg.require_matching_savestate_bytes(blob, rom_sha256=rom_b)
        self._assert_cold_boot_msg(ctx2.exception)

    def test_bytes_guard_rejects_mismatched_state_path_contents(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "r.sfc"
            state = p / "s.lssf"
            rom.write_bytes(b"ROM-1")
            state.write_bytes(b"ON-DISK")
            sg.stamp_savestate_sidecar(state, rom_path=rom)
            with self.assertRaises(sg.SavestateMismatchError) as ctx:
                sg.require_matching_savestate_bytes(
                    b"DIFFERENT-IN-MEMORY",
                    rom_path=rom,
                    state_path=state,
                )
            self._assert_cold_boot_msg(ctx.exception)

    def test_bridge_helper_uses_rom_info_and_ignores_zero_sha1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "r.sfc"
            state = p / "s.mss"
            rom.write_bytes(b"ROM-BRIDGE")
            state.write_bytes(b"STATE-BRIDGE")
            sha256, sha1 = sg._file_hashes(rom)
            sg.stamp_savestate_sidecar(state, rom_path=rom)

            # All-zero sha1 fails closed
            with self.assertRaises(sg.SavestateMismatchError) as ctx:
                sg.require_matching_savestate_for_bridge(state, _FakeBridge({"sha1": "0" * 40}))
            self._assert_cold_boot_msg(ctx.exception)

            # Valid sha1 passes
            meta = sg.require_matching_savestate_for_bridge(state, _FakeBridge({"sha1": sha1}))
            self.assertEqual(meta["rom_sha256"], sha256)

    def test_slot_helper_fails_closed_unless_stamped(self) -> None:
        with self.assertRaises(sg.SavestateMismatchError) as ctx:
            sg.require_matching_slot_savestate(1)
        self._assert_cold_boot_msg(ctx.exception)

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "oos168x.sfc"
            rom.write_bytes(b"ROM-SLOT")
            slot_file = p / "oos168x_2.mss"
            slot_file.write_bytes(b"SLOT-2")
            with self.assertRaises(sg.SavestateMismatchError) as ctx2:
                sg.require_matching_slot_savestate(2, rom_path=rom, save_states_dir=p)
            self._assert_cold_boot_msg(ctx2.exception)

            sg.stamp_savestate_sidecar(slot_file, rom_path=rom)
            meta = sg.require_matching_slot_savestate(2, rom_path=rom, save_states_dir=p)
            self.assertEqual(meta["state_file"], "oos168x_2.mss")

    def test_library_helper_enforces_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lib_dir = root / "Roms" / "SaveStates" / "library"
            lib_dir.mkdir(parents=True)
            rom = root / "game.sfc"
            rom.write_bytes(b"ROM-LIB")
            state = lib_dir / "sample.mss"
            state.write_bytes(b"LIB-STATE")
            manifest = root / "Data" / "debug" / "save_state_library.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({
                "library_root": "Roms/SaveStates/library",
                "entries": [{"id": "sample_id", "path": "sample.mss", "label": "Sample"}],
            }))

            with self.assertRaises(sg.SavestateMismatchError) as ctx:
                sg.require_matching_library_savestate(
                    "sample_id", rom_path=rom, manifest_path=manifest, repo_root=root
                )
            self._assert_cold_boot_msg(ctx.exception)

            sg.stamp_savestate_sidecar(state, rom_path=rom)
            meta = sg.require_matching_library_savestate(
                "sample_id", rom_path=rom, manifest_path=manifest, repo_root=root
            )
            self.assertEqual(meta["state_file"], "sample.mss")


if __name__ == "__main__":
    unittest.main()
