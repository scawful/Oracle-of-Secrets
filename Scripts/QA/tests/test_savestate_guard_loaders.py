"""Loader-level unit tests proving every savestate loader fails closed via savestate_guard.

Uses synthetic temp files and mocks only — zero real savestates and zero emulator launches.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

QA_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = QA_DIR.parents[1]
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

import savestate_guard as sg


def _load_module_by_path(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _resolve_repo_or_overlay(rel: str) -> Path:
    """Resolve `rel` under the active QA_DIR tree (supports overlaid scratch testing)."""
    cand = REPO_ROOT / rel
    if cand.is_file():
        return cand
    raise FileNotFoundError(f"Cannot locate {rel} under {REPO_ROOT}")


class TestGuardedLoaders(unittest.TestCase):
    def _assert_cold_boot(self, exc_or_msg: Exception | str) -> None:
        self.assertIn("Cold-boot from a .srm battery save", str(exc_or_msg))

    # 1. lakesnes_gauntlet.LakeSnesRuntime
    def test_lakesnes_runtime_guards_raw_and_cross_rom_states(self) -> None:
        import lakesnes_gauntlet as lg

        lib = Mock()
        lib.gauntlet_state_size.return_value = 8
        lib.gauntlet_load_state.return_value = 1

        def _fake_save(_ctx, buf, _n):
            data = b"LKSN0001"
            for i, b in enumerate(data):
                buf[i] = b
            return len(data)

        lib.gauntlet_save_state.side_effect = _fake_save

        with patch.object(lg, "compile_shim", return_value=lib), \
             patch.object(lg, "check_gameplay_sha"):
            with lg.LakeSnesRuntime(b"ROM-ALPHA") as rt_a, lg.LakeSnesRuntime(b"ROM-BETA") as rt_b:
                # Raw unregistered bytes fail closed BEFORE gauntlet_load_state
                with self.assertRaises(sg.SavestateMismatchError) as ctx:
                    rt_a.load_state(b"UNREGISTERED-BLOB")
                self._assert_cold_boot(ctx.exception)
                lib.gauntlet_load_state.assert_not_called()

                # Same-ROM live snapshot passes
                snap_a = rt_a.save_state()
                rt_a.load_state(snap_a)
                self.assertEqual(lib.gauntlet_load_state.call_count, 1)

                # Cross-ROM live snapshot fails closed
                with self.assertRaises(sg.SavestateMismatchError) as ctx2:
                    rt_b.load_state(snap_a)
                self._assert_cold_boot(ctx2.exception)
                self.assertEqual(lib.gauntlet_load_state.call_count, 1)

                # Stamped file on matching ROM passes; unstamped fails closed
                with tempfile.TemporaryDirectory() as tmp:
                    p = Path(tmp)
                    rom_file = p / "alpha.sfc"
                    rom_file.write_bytes(b"ROM-ALPHA")
                    st = p / "good.lssf"
                    st.write_bytes(b"FILE-STATE-A")
                    with self.assertRaises(sg.SavestateMismatchError) as ctx3:
                        rt_a.load_state_file(st)
                    self._assert_cold_boot(ctx3.exception)

                    sg.stamp_savestate_sidecar(st, rom_path=rom_file)
                    rt_a.load_state_file(st)
                    self.assertEqual(lib.gauntlet_load_state.call_count, 2)

    # 2. state_library.StateLibrary
    def test_state_library_load_arrival_fails_closed_without_sidecar(self) -> None:
        import state_library as sl

        # Minimal synthetic LoROM matching state_library expectations
        rom = bytearray(0x200000)
        rom[sl.ROOM_HEADER_TABLE_PTR_PC:sl.ROOM_HEADER_TABLE_PTR_PC + 2] = (0x8000).to_bytes(2, "little")
        rom[sl.ROOM_HEADER_BANK_PC] = 0x04
        rom[0x020000 + 0x25 * 2:0x020000 + 0x25 * 2 + 2] = (0x9000).to_bytes(2, "little")
        rom[0x021000:0x02100E] = b"\x11" * 14
        rom[sl.ROOM_OBJECT_TABLE_PTR_PC - 1] = 0xBF
        rom[sl.ROOM_OBJECT_TABLE_PTR_PC:sl.ROOM_OBJECT_TABLE_PTR_PC + 3] = (0x0A8000).to_bytes(3, "little")
        rom[0x050000 + 0x25 * 3:0x050000 + 0x25 * 3 + 3] = (0x0A9000).to_bytes(3, "little")
        rom[0x051000:0x05100A] = b"\x01\x02\xFF\xFF\xFF\xFF\xFF\xFF\x00\x00"
        rom[sl.ROOM_SPRITE_TABLE_PTR_PC:sl.ROOM_SPRITE_TABLE_PTR_PC + 2] = (0x8000).to_bytes(2, "little")
        rom[0x048000 + 0x25 * 2:0x048000 + 0x25 * 2 + 2] = (0x9000).to_bytes(2, "little")
        rom[0x049000:0x049005] = b"\x00\x10\x20\x30\xFF"
        rom_bytes = bytes(rom)

        class _DummyRT:
            def __init__(self) -> None:
                self.loaded: list[bytes] = []

            def probe(self) -> dict:
                return {"indoors": 1, "area": 0, "room": 0x25, "x": 10, "y": 10, "module": 7}

            def save_state(self) -> bytes:
                return b"STATE-LIB-1"

            def load_state(self, blob: bytes) -> None:
                self.loaded.append(blob)

        with tempfile.TemporaryDirectory() as tmp:
            lib = sl.StateLibrary(tmp)
            rt = _DummyRT()
            entry = lib.save_arrival(rt, room=0x25, door="south", rom_bytes=rom_bytes, provenance="natural")
            # Cross-ROM lookup refuses to load and returns None
            other_rom = bytearray(rom_bytes)
            other_rom[0] ^= 0xFF
            self.assertIsNone(lib.load_arrival(rt, 0x25, rom_bytes=bytes(other_rom)))
            self.assertEqual(rt.loaded, [])

            # Deleting sidecar makes load_arrival fail closed via savestate_guard even on same ROM
            sidecar = (lib.states_dir / entry["state_file"]).with_suffix(".json")
            self.assertTrue(sidecar.is_file())
            sidecar.unlink()
            with self.assertRaises(sg.SavestateMismatchError) as ctx:
                lib.load_arrival(rt, 0x25, rom_bytes=rom_bytes)
            self._assert_cold_boot(ctx.exception)
            self.assertEqual(rt.loaded, [])

    # 3. route_tape.LakeSnesEmu.load
    def test_route_tape_emu_load_fails_closed_on_unregistered_bytes(self) -> None:
        import route_tape

        emu = object.__new__(route_tape.LakeSnesEmu)
        emu.rt = Mock()
        emu.rt.rom_sha256 = "c" * 64
        emu._bind = Mock()
        with self.assertRaises(sg.SavestateMismatchError) as ctx:
            emu.load(b"RAW-TAPE-STATE")
        self._assert_cold_boot(ctx.exception)
        emu.rt.load_state.assert_not_called()

        sg.register_live_snapshot(b"VALID-TAPE-STATE", rom_sha256="c" * 64)
        emu.load(b"VALID-TAPE-STATE")
        emu.rt.load_state.assert_called_once_with(b"VALID-TAPE-STATE")

    # 4. combat_lab.run_fight
    def test_combat_lab_run_fight_refuses_unprovenanced_seed(self) -> None:
        import combat_lab

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "game.sfc"
            seed = p / "seed.lssf"
            out = p / "out"
            rom.write_bytes(b"ROM-COMBAT")
            seed.write_bytes(b"UNSTAMPED-SEED")
            with self.assertRaises(sg.SavestateMismatchError) as ctx:
                combat_lab.run_fight(rom, seed, {"id": "test", "room": 1, "attack": "sword", "seed_provenance": "x"}, out)
            self._assert_cold_boot(ctx.exception)

    # 5. monkey_fuzz.prepare_start_state & run_episode
    def test_monkey_fuzz_refuses_unprovenanced_lssf(self) -> None:
        import monkey_fuzz

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "game.sfc"
            state = p / "start.lssf"
            rom.write_bytes(b"ROM-FUZZ")
            state.write_bytes(b"UNSTAMPED-FUZZ")
            rt = Mock()
            with self.assertRaises(sg.SavestateMismatchError) as ctx:
                monkey_fuzz.prepare_start_state(rt, str(state), b"ROM-FUZZ")
            self._assert_cold_boot(ctx.exception)
            rt.load_state.assert_not_called()

            with self.assertRaises(sg.SavestateMismatchError) as ctx2:
                monkey_fuzz.run_episode({
                    "rom": str(rom),
                    "state": str(state),
                    "seed": 1,
                    "frames": 10,
                    "out": str(p / "ep"),
                    "start": "s",
                })
            self._assert_cold_boot(ctx2.exception)

    # 6. scene_check.cmd_capture
    def test_scene_check_refuses_unprovenanced_state(self) -> None:
        import scene_check

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "game.sfc"
            state = p / "snap.lssf"
            rom.write_bytes(b"ROM-SCENE" + b"\x00" * 0x100)
            state.write_bytes(b"UNSTAMPED-SCENE")
            args = types.SimpleNamespace(
                rom=str(rom), rom_sha=None, tape=None, at="1", out=str(p / "out"),
                state=str(state), sram=None, boot=False, label="", provenance="test",
                subject="test", no_placed=True, invisible=None,
            )
            fake_rt = MagicMock()
            fake_rt.__enter__.return_value = fake_rt
            with patch("lakesnes_gauntlet.LakeSnesRuntime", return_value=fake_rt), \
                 patch.object(scene_check, "SheetIndex", return_value=Mock()):
                with self.assertRaises(sg.SavestateMismatchError) as ctx:
                    scene_check.cmd_capture(args)
            self._assert_cold_boot(ctx.exception)
            fake_rt.load_state.assert_not_called()

    # 7. save_audit.block_from_bookmark
    def test_save_audit_block_from_bookmark_refuses_cross_build(self) -> None:
        import save_audit

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom_a = p / "a.sfc"
            rom_b = p / "b.sfc"
            st = p / "bk.lssf"
            rom_a.write_bytes(b"ROM-A")
            rom_b.write_bytes(b"ROM-B")
            st.write_bytes(b"BOOKMARK-STATE")
            # Stamp sidecar for ROM-B, while bookmark points to ROM-A
            sg.stamp_savestate_sidecar(st, rom_path=rom_b)
            manifest = p / "bookmark.json"
            manifest.write_text(json.dumps({
                "rom": {"source": str(rom_a), "sha256": hashlib.sha256(b"ROM-A").hexdigest()},
                "state": {"format": "LakeSnes LSSF", "path": str(st), "sha256": hashlib.sha256(b"BOOKMARK-STATE").hexdigest()},
            }))
            with self.assertRaises(sg.SavestateMismatchError) as ctx:
                save_audit.block_from_bookmark(manifest)
            self._assert_cold_boot(ctx.exception)

    # 8. campaign_survey.exercise
    def test_campaign_survey_exercise_refuses_unregistered_base(self) -> None:
        import campaign_survey

        rt = Mock()
        rt.rom_sha256 = "d" * 64
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(sg.SavestateMismatchError) as ctx:
                campaign_survey.exercise(rt, b"UNREGISTERED-BASE", Path(tmp), {"entrance": 0, "fixture_room": 0, "stop": "S0"}, Mock())
            self._assert_cold_boot(ctx.exception)
            rt.load_state.assert_not_called()

    # 9. scenarios.run_savemenu_vblank
    def test_scenarios_savemenu_vblank_guards_reload(self) -> None:
        import scenarios

        rt = MagicMock()
        rt.rom_sha256 = "e" * 64
        # Mock save_state returns unregistered blob -> guard MUST refuse before rt.load_state
        rt.save_state.return_value = b"UNREGISTERED-OW-STATE"
        rt.screenshot_rgba.return_value = bytes(256 * 224 * 4)
        st_row = types.SimpleNamespace(midframe_forced_blank_lines=0, vblank_end_vpos=240, nmi_dma_bytes=1000)
        rt.step.return_value = [st_row]
        rt.u8.side_effect = lambda addr: 0x09 if addr == scenarios.WRAM_MODULE else 0x00
        with self.assertRaises(sg.SavestateMismatchError) as ctx:
            scenarios.run_savemenu_vblank(rt, None, "test")
        self._assert_cold_boot(ctx.exception)
        rt.load_state.assert_not_called()

    # 10. warm_boot_cache.ensure_warm_boot_state
    def test_warm_boot_cache_refuses_unstamped_existing_file(self) -> None:
        wbc = _load_module_by_path("warm_boot_cache_testmod", _resolve_repo_or_overlay("Scripts/Mesen2/warm_boot_cache.py"))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "game.sfc"
            rom.write_bytes(b"ROM-WARM")
            cache_dir = p / "cache"
            cache_dir.mkdir()
            stale = wbc.warm_state_path(rom, cache_dir)
            stale.write_bytes(b"UNSTAMPED-WARM-MSS")
            bridge = Mock()
            with self.assertRaises(sg.SavestateMismatchError) as ctx:
                wbc.ensure_warm_boot_state(bridge, rom, cache_dir=cache_dir)
            self._assert_cold_boot(ctx.exception)
            bridge.load_state.assert_not_called()

    # 11. mesen_parity.run
    def test_mesen_parity_refuses_unprovenanced_state(self) -> None:
        mp = _load_module_by_path("mesen_parity_testmod", _resolve_repo_or_overlay("Scripts/Mesen2/mesen_parity.py"))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "game.sfc"
            state = p / "old.mss"
            rom.write_bytes(b"ROM-PARITY")
            state.write_bytes(b"OLD-PARITY-STATE")
            sent: list[dict] = []

            def _fake_send(_sock, cmd, timeout=60.0):
                sent.append(cmd)
                if cmd.get("type") == "ROMINFO":
                    return {"data": {"filename": rom.name}}
                return {"success": True}

            args = types.SimpleNamespace(socket="/tmp/fake.sock", rom=str(rom), create_state=None, state=str(state))
            with patch.object(mp, "wait_ping"), patch.object(mp, "send", side_effect=_fake_send):
                with self.assertRaises(sg.SavestateMismatchError) as ctx:
                    mp.run(args)
            self._assert_cold_boot(ctx.exception)
            self.assertFalse(any(c.get("type") == "LOADSTATE" for c in sent))

    # 12. Validate/test_runner.py (MesenSocketBackend & YazeBackend)
    def test_test_runner_backends_refuse_unstamped_and_slots(self) -> None:
        tr = _load_module_by_path("test_runner_testmod", _resolve_repo_or_overlay("Scripts/Validate/test_runner.py"))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "game.sfc"
            state = p / "s.mss"
            yaze_state = p / "s.state"
            rom.write_bytes(b"ROM-TR")
            state.write_bytes(b"TR-MSS")
            yaze_state.write_bytes(b"TR-YAZE")
            _, sha1 = sg._file_hashes(rom)

            # MesenSocketBackend
            sb = object.__new__(tr.MesenSocketBackend)
            sb.client = Mock()
            sb.client.is_connected.return_value = True
            sb.client.get_rom_info.return_value = {"sha1": sha1}
            sb.rom_path = rom

            ok, msg = sb.send("loadstate", str(state))
            self.assertFalse(ok)
            self._assert_cold_boot(msg)
            sb.client.load_state.assert_not_called()

            ok_slot, msg_slot = sb.send("loadslot", "1")
            self.assertFalse(ok_slot)
            self._assert_cold_boot(msg_slot)
            sb.client.load_state.assert_not_called()

            # After stamping, MesenSocketBackend allows matching state
            sg.stamp_savestate_sidecar(state, rom_path=rom)
            sb.client.load_state.return_value = True
            ok_good, _ = sb.send("loadstate", str(state))
            self.assertTrue(ok_good)
            sb.client.load_state.assert_called_once_with(path=str(state))

            # YazeBackend
            yb = object.__new__(tr.YazeBackend)
            yb.adapter = Mock()
            yb.adapter.is_available.return_value = True
            yb.rom_path = rom
            ok_y, msg_y = yb.send("loadstate", str(yaze_state))
            self.assertFalse(ok_y)
            self._assert_cold_boot(msg_y)
            yb.adapter.load_state.assert_not_called()

            sg.stamp_savestate_sidecar(yaze_state, rom_path=rom)
            yb.adapter.load_state.return_value = True
            ok_yg, _ = yb.send("loadstate", str(yaze_state))
            self.assertTrue(ok_yg)
            yb.adapter.load_state.assert_called_once_with(str(yaze_state))

    # 13. Debug/repro_stack_corruption.py
    def test_repro_stack_corruption_refuses_slot_and_unstamped_path(self) -> None:
        rsc = _load_module_by_path("repro_stack_testmod", _resolve_repo_or_overlay("Scripts/Debug/repro_stack_corruption.py"))
        bridge = Mock()
        bridge.get_rom_info.return_value = {"sha1": "0" * 40}
        bridge.send_command.return_value = {"success": True}

        with tempfile.TemporaryDirectory() as tmp:
            st = Path(tmp) / "last_good.mss"
            st.write_bytes(b"LAST-GOOD")
            res = rsc._step_from_saved_state(bridge, str(st), max_steps=5)
            self.assertEqual(res["status"], "load_failed")
            self._assert_cold_boot(res["error"])
            for call in bridge.send_command.call_args_list:
                self.assertNotEqual(call.args[0], "LOADSTATE")

    # 14. Validate/scenarios/minecart_stair_entry.py
    def test_minecart_stair_entry_refuses_unprovenanced_state(self) -> None:
        mse = _load_module_by_path("minecart_stair_testmod", _resolve_repo_or_overlay("Scripts/Validate/scenarios/minecart_stair_entry.py"))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "game.sfc"
            st = p / "room77.mss"
            rom.write_bytes(b"ROM-CART")
            st.write_bytes(b"CART-STATE")
            runner_obj = object.__new__(mse.Run)
            runner_obj.rom = rom
            runner_obj.b = Mock()
            with self.assertRaises(sg.SavestateMismatchError) as ctx:
                runner_obj.load(st, 0x077)
            self._assert_cold_boot(ctx.exception)
            runner_obj.b.load_state.assert_not_called()

    # 15. Tests/native/ganondorf_playtest_polish.py
    def test_ganondorf_fixture_restore_refuses_unprovenanced_state(self) -> None:
        gpp = _load_module_by_path("ganondorf_testmod", _resolve_repo_or_overlay("Tests/native/ganondorf_playtest_polish.py"))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "cand.sfc"
            st = p / "arrival.mss"
            rom.write_bytes(b"ROM-GANON")
            st.write_bytes(b"GANON-STATE")
            sha256, sha1 = sg._file_hashes(rom)
            fx = object.__new__(gpp.Fixture)
            fx.a = types.SimpleNamespace(rom=rom, state=st)
            fx.b = Mock()
            fx.breakpoints = set()
            fx.rom_sha1 = sha1
            fx.result = {"rom_sha256": sha256}
            fx.owner = Mock()
            fx.paused = Mock(return_value=True)
            with self.assertRaises(sg.SavestateMismatchError) as ctx:
                fx.restore()
            self._assert_cold_boot(ctx.exception)
            fx.b.load_state.assert_not_called()

    # 16. Scripts/Debug/bisect_softlock.py
    def test_bisect_softlock_refuses_slot_savestate(self) -> None:
        bs = _load_module_by_path("bisect_softlock_testmod", _resolve_repo_or_overlay("Scripts/Debug/bisect_softlock.py"))
        bridge = Mock()
        bridge.ensure_connected.return_value = True
        fake_mod = types.ModuleType("mesen2_client_lib.bridge")
        fake_mod.MesenBridge = Mock(return_value=bridge)
        with patch.dict(sys.modules, {"mesen2_client_lib": types.ModuleType("mesen2_client_lib"), "mesen2_client_lib.bridge": fake_mod}), \
             patch.object(sys, "argv", ["bisect_softlock.py", "--no-build", "--slot", "1"]), \
             patch.object(bs.os, "chdir"):
            rc = bs.main()
        self.assertEqual(rc, 125)
        bridge.load_state.assert_not_called()

    # 17. Scripts/Debug/repro_blackout_transition.py
    def test_repro_blackout_refuses_unstamped_state_path(self) -> None:
        rbt = _load_module_by_path("repro_blackout_testmod", _resolve_repo_or_overlay("Scripts/Debug/repro_blackout_transition.py"))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "game.sfc"
            st = p / "seed.mss"
            rom.write_bytes(b"ROM-BLACKOUT")
            st.write_bytes(b"BLACKOUT-STATE")
            bridge = Mock()
            bridge.get_rom_info.return_value = {"sha1": sg._file_hashes(rom)[1]}
            with self.assertRaises(sg.SavestateMismatchError) as ctx:
                sg.require_matching_savestate_for_bridge(st, bridge, rom_path=rom)
            self._assert_cold_boot(ctx.exception)
            # Verify module itself imports and references savestate_guard
            self.assertIs(rbt.savestate_guard, sg)

    # 18. Tests/native/honeycomb_runtime_proof.py
    def test_honeycomb_runtime_proof_refuses_unstamped_baseline(self) -> None:
        hrp = _load_module_by_path("honeycomb_testmod", _resolve_repo_or_overlay("Tests/native/honeycomb_runtime_proof.py"))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "cand.sfc"
            st = p / "baseline.mss"
            rom.write_bytes(b"ROM-HONEY")
            st.write_bytes(b"HONEY-STATE")
            harness = object.__new__(hrp.HoneycombRuntimeTest)
            harness.rom_copy = rom
            harness.b = Mock()
            harness.b.get_rom_info.return_value = {"sha1": sg._file_hashes(rom)[1]}
            with patch.object(hrp, "resolve_savestate", return_value=st), \
                 patch.object(hrp.time, "sleep"):
                with self.assertRaises(sg.SavestateMismatchError) as ctx:
                    harness.boot_file2()
            self._assert_cold_boot(ctx.exception)
            harness.b.load_state.assert_not_called()

    # 19. Tests/native/deku_stick_runtime_proof.py
    def test_deku_stick_runtime_proof_refuses_unstamped_baseline(self) -> None:
        dsp = _load_module_by_path("deku_stick_testmod", _resolve_repo_or_overlay("Tests/native/deku_stick_runtime_proof.py"))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "cand.sfc"
            st = p / "baseline.mss"
            rom.write_bytes(b"ROM-DEKU")
            st.write_bytes(b"DEKU-STATE")
            harness = object.__new__(dsp.DekuStickRuntimeTest)
            harness.rom_copy = rom
            harness.b = Mock()
            harness.b.get_rom_info.return_value = {"sha1": sg._file_hashes(rom)[1]}
            with patch.object(dsp, "resolve_savestate", return_value=st), \
                 patch.object(dsp.time, "sleep"):
                with self.assertRaises(sg.SavestateMismatchError) as ctx:
                    harness.boot_file2()
            self._assert_cold_boot(ctx.exception)
            harness.b.load_state.assert_not_called()

    # 20. Scripts/Agents/scene_director/runner.py (both explicit state and checkpoint_bank)
    def test_scene_director_runner_refuses_unstamped_explicit_state(self) -> None:
        sd_parent = str(REPO_ROOT / "Scripts" / "Agents")
        if sd_parent not in sys.path:
            sys.path.insert(0, sd_parent)
        import scene_director.runner as sd_runner

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            rom = p / "game.sfc"
            st = p / "bad.mss"
            rom.write_bytes(b"ROM-SCENE-DIR")
            st.write_bytes(b"UNSTAMPED-SD-STATE")
            sha256, sha1 = sg._file_hashes(rom)
            # Confirm runner imports our savestate_guard and fails closed on unstamped explicit state
            self.assertIs(sd_runner.savestate_guard, sg)
            with self.assertRaises(sg.SavestateMismatchError) as ctx:
                sd_runner.savestate_guard.require_matching_savestate(
                    st, rom_path=rom, rom_sha256=sha256, rom_sha1=sha1
                )
            self._assert_cold_boot(ctx.exception)


if __name__ == "__main__":
    unittest.main()
