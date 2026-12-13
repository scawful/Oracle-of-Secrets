"""Offline tests for load_sram() return-value checks in LakeSnes QA drivers."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

QA_DIR = Path(__file__).resolve().parents[1]
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

import lakesnes_gauntlet as lg  # noqa: E402
import library_previews as lp  # noqa: E402
import mesen_movie_route as mmr  # noqa: E402


class _FakeShimLib:
    """Minimal LakeSnes ctypes shim implementing the full boot_to_playable path."""

    def __init__(self, *, load_sram_rc: int) -> None:
        self.load_sram_rc = load_sram_rc
        self.sram_sizes: list[int] = []
        self.reset_calls: list[int] = []
        self.destroyed = 0

    def gauntlet_create(self) -> int:
        return 1

    def gauntlet_load_rom(self, _ctx: int, _buf: object, _length: int) -> int:
        return 1

    def gauntlet_destroy(self, _ctx: int) -> None:
        self.destroyed += 1

    def gauntlet_load_sram(self, _ctx: int, _buf: object, length: int) -> int:
        self.sram_sizes.append(int(length))
        return self.load_sram_rc

    def gauntlet_reset(self, _ctx: int, hard: int) -> None:
        self.reset_calls.append(int(hard))

    def gauntlet_read_wram8(self, _ctx: int, addr: int) -> int:
        if addr == lg.WRAM_MODULE:
            return 0x07
        if addr == lg.WRAM_BRIGHT:
            return 0x0F
        return 0

    def gauntlet_read_wram16(self, _ctx: int, addr: int) -> int:
        if addr == lg.WRAM_ROOM:
            return 0x004A
        return 0

    def gauntlet_get_ppu_snapshot(self, _ctx: int, _snap: object) -> None:
        return None


class BootToPlayableLoadSramTests(unittest.TestCase):
    def test_seed_sram_false_refuses_before_reset(self) -> None:
        lib = _FakeShimLib(load_sram_rc=0)
        with mock.patch.object(lg, "compile_shim", return_value=lib), \
             mock.patch.object(lg, "check_gameplay_sha"), \
             mock.patch.dict(lg.os.environ, {"OOS_LAKESNES_INPUT_LOG": ""}):
            with lg.LakeSnesRuntime(b"\x00" * 64) as rt:
                with self.assertRaises(RuntimeError) as ctx:
                    rt.boot_to_playable(slot=2, use_cache=False, seed_sram=True)
                self.assertIn("load_sram returned False", str(ctx.exception))
                self.assertIn("size=8192", str(ctx.exception))
                self.assertEqual(lib.sram_sizes, [8192])
                self.assertEqual(lib.reset_calls, [])
                self.assertNotIn("seed", rt.input_evidence)

    def test_seed_sram_true_resets_and_boots_control(self) -> None:
        lib = _FakeShimLib(load_sram_rc=1)
        with mock.patch.object(lg, "compile_shim", return_value=lib), \
             mock.patch.object(lg, "check_gameplay_sha"), \
             mock.patch.dict(lg.os.environ, {"OOS_LAKESNES_INPUT_LOG": ""}):
            with lg.LakeSnesRuntime(b"\x00" * 64) as rt:
                probe = rt.boot_to_playable(slot=2, use_cache=False, seed_sram=True)
                self.assertEqual(probe["module"], 0x07)
                self.assertEqual(probe["room"], 0x004A)
                self.assertEqual(lib.sram_sizes, [8192])
                self.assertEqual(lib.reset_calls, [1])
                self.assertEqual(rt.input_evidence["seed"]["kind"], "sram")
                self.assertEqual(rt.input_evidence["seed"]["bytes"], 8192)

    def test_seed_sram_disabled_skips_load_sram_control(self) -> None:
        lib = _FakeShimLib(load_sram_rc=0)
        with mock.patch.object(lg, "compile_shim", return_value=lib), \
             mock.patch.object(lg, "check_gameplay_sha"), \
             mock.patch.dict(lg.os.environ, {"OOS_LAKESNES_INPUT_LOG": ""}):
            with lg.LakeSnesRuntime(b"\x00" * 64) as rt:
                probe = rt.boot_to_playable(slot=1, use_cache=False, seed_sram=False)
                self.assertEqual(probe["module"], 0x07)
                self.assertEqual(lib.sram_sizes, [])
                self.assertEqual(lib.reset_calls, [1])


class _FakeMovieRuntime:
    def __init__(self, _rom: bytes, *, load_sram_ok: bool) -> None:
        self.load_sram_ok = load_sram_ok
        self.sram_sizes: list[int] = []
        self.resets: list[bool] = []
        self.steps: list[tuple[int, list[str]]] = []
        self.closed = False

    def load_sram(self, data: bytes) -> bool:
        self.sram_sizes.append(len(data))
        return self.load_sram_ok

    def reset(self, *, hard: bool = True) -> None:
        self.resets.append(hard)

    def step(self, frames: int, buttons: list[str]) -> None:
        self.steps.append((frames, list(buttons)))

    def u8(self, addr: int) -> int:
        if addr == lg.WRAM_MODULE:
            return 0x07
        if addr == lg.WRAM_INDOORS:
            return 1
        if addr == lg.WRAM_BRIGHT:
            return 0x0F
        return 0

    def u16(self, addr: int) -> int:
        if addr == lg.WRAM_ROOM:
            return 0x004A
        if addr == lg.WRAM_LINK_X:
            return 120
        if addr == lg.WRAM_LINK_Y:
            return 96
        return 0

    def save_state(self) -> bytes:
        return b"STATE"

    def save_screenshot(self, dest: Path) -> None:
        Path(dest).write_bytes(b"PNG")

    def close(self) -> None:
        self.closed = True


class MesenMovieRouteLoadSramTests(unittest.TestCase):
    def _run_replay(self, *, load_sram_ok: bool) -> tuple[dict | None, _FakeMovieRuntime, list[Path]]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rom_path = root / "rom.sfc"
            rom_path.write_bytes(b"\x00" * 64)
            out_dir = root / "out"
            movie = {
                "settings": {},
                "sram": b"\xAB" * 128,
                "runs": [(["RIGHT"], 2)],
            }
            holder: dict[str, _FakeMovieRuntime] = {}

            def _make_rt(rom: bytes) -> _FakeMovieRuntime:
                rt = _FakeMovieRuntime(rom, load_sram_ok=load_sram_ok)
                holder["rt"] = rt
                return rt

            fake_g = types.SimpleNamespace(
                LakeSnesRuntime=_make_rt,
                WRAM_MODULE=lg.WRAM_MODULE,
                WRAM_INDOORS=lg.WRAM_INDOORS,
                WRAM_ROOM=lg.WRAM_ROOM,
                WRAM_SUB=lg.WRAM_SUB,
                WRAM_BRIGHT=lg.WRAM_BRIGHT,
                WRAM_LINK_X=lg.WRAM_LINK_X,
                WRAM_LINK_Y=lg.WRAM_LINK_Y,
            )
            with mock.patch.dict(sys.modules, {"lakesnes_gauntlet": fake_g}):
                if not load_sram_ok:
                    with self.assertRaises(RuntimeError) as ctx:
                        mmr.replay(rom_path, movie, out_dir, every=0)
                    self.assertIn("load_sram returned False", str(ctx.exception))
                    self.assertIn("size=128", str(ctx.exception))
                    return None, holder["rt"], sorted((out_dir / "checkpoints").iterdir())
                rep = mmr.replay(rom_path, movie, out_dir, every=0)
                return rep, holder["rt"], sorted((out_dir / "checkpoints").iterdir())

    def test_movie_sram_false_refuses_before_reset(self) -> None:
        rep, rt, cps = self._run_replay(load_sram_ok=False)
        self.assertIsNone(rep)
        self.assertEqual(rt.sram_sizes, [128])
        self.assertEqual(rt.resets, [])
        self.assertEqual(rt.steps, [])
        self.assertEqual(cps, [])
        self.assertTrue(rt.closed)

    def test_movie_sram_true_replays_and_checkpoints_control(self) -> None:
        rep, rt, cps = self._run_replay(load_sram_ok=True)
        assert rep is not None
        self.assertEqual(rep["frames_replayed"], 2)
        self.assertEqual(len(rep["checkpoints"]), 1)
        self.assertEqual(rt.resets, [True])
        self.assertEqual(len(cps), 2)
        self.assertTrue(rt.closed)


class _FakePreviewRuntime:
    def __init__(self, _rom: bytes, *, load_sram_ok: bool) -> None:
        self.load_sram_ok = load_sram_ok
        self.sram_sizes: list[int] = []
        self.boot_calls = 0
        self.entrance_calls: list[tuple[int, int]] = []
        self.closed = False

    def load_sram(self, data: bytes) -> bool:
        self.sram_sizes.append(len(data))
        return self.load_sram_ok

    def boot_to_playable(self, **_kw: object) -> dict[str, int]:
        self.boot_calls += 1
        return {"module": 0x09}

    def enter_entrance(self, ent: int, room: int) -> None:
        self.entrance_calls.append((ent, room))

    def step(self, _frames: int, _buttons: list[str]) -> None:
        return None

    def u8(self, addr: int) -> int:
        return 0x09 if addr == lg.WRAM_MODULE else 0

    def save_screenshot(self, dest: Path) -> None:
        Path(dest).write_bytes(b"PNG")

    def close(self) -> None:
        self.closed = True


class LibraryPreviewsLoadSramTests(unittest.TestCase):
    def test_rom_previews_load_sram_false_errors_and_true_makes_png(self) -> None:
        for load_sram_ok in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                build_dir = root / "devbuilds" / "b100"
                build_dir.mkdir(parents=True)
                (build_dir / "oos168x.sfc").write_bytes(b"\x00" * 64)
                (build_dir / "b100_showcase.srm").write_bytes(b"\x11" * 96)
                out_dir = root / "previews"
                holder: dict[str, _FakePreviewRuntime] = {}

                def _make_rt(rom: bytes, ok: bool = load_sram_ok) -> _FakePreviewRuntime:
                    rt = _FakePreviewRuntime(rom, load_sram_ok=ok)
                    holder["rt"] = rt
                    return rt

                fake_g = types.SimpleNamespace(LakeSnesRuntime=_make_rt, WRAM_MODULE=lg.WRAM_MODULE)
                with mock.patch.dict(sys.modules, {"lakesnes_gauntlet": fake_g}), \
                     contextlib.redirect_stdout(io.StringIO()):
                    rows = lp.rom_previews(root / "devbuilds", out_dir, force=True)
                self.assertEqual(len(rows), 1)
                rt = holder["rt"]
                self.assertTrue(rt.closed)
                if not load_sram_ok:
                    self.assertTrue(rows[0]["status"].startswith("error: RuntimeError:"), rows[0])
                    self.assertIn("load_sram returned False", rows[0]["status"])
                    self.assertIn("size=96", rows[0]["status"])
                    self.assertEqual(rt.boot_calls, 0)
                    self.assertFalse(Path(rows[0]["preview"]).exists())
                else:
                    self.assertEqual(rows[0]["status"], "made")
                    self.assertEqual(rt.boot_calls, 1)
                    self.assertTrue(Path(rows[0]["preview"]).is_file())

    def test_stop_previews_load_sram_false_errors_and_true_makes_png(self) -> None:
        for load_sram_ok in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                stop_dir = root / "stops"
                stop_dir.mkdir()
                (stop_dir / "manifest.json").write_text(
                    json.dumps({"stops": [{"stop": "D1", "file": "stop_d1.srm"}]}),
                    encoding="utf-8",
                )
                (stop_dir / "stop_d1.srm").write_bytes(b"\x22" * 64)
                rom_path = root / "rom.sfc"
                rom_path.write_bytes(b"\x00" * 64)
                holder: dict[str, _FakePreviewRuntime] = {}

                def _make_rt(rom: bytes, ok: bool = load_sram_ok) -> _FakePreviewRuntime:
                    rt = _FakePreviewRuntime(rom, load_sram_ok=ok)
                    holder["rt"] = rt
                    return rt

                fake_g = types.SimpleNamespace(LakeSnesRuntime=_make_rt, WRAM_MODULE=lg.WRAM_MODULE)
                with mock.patch.dict(sys.modules, {"lakesnes_gauntlet": fake_g}), \
                     contextlib.redirect_stdout(io.StringIO()):
                    rows = lp.stop_previews(stop_dir, rom_path)
                self.assertEqual(len(rows), 1)
                rt = holder["rt"]
                self.assertTrue(rt.closed)
                if not load_sram_ok:
                    self.assertTrue(rows[0]["status"].startswith("error: RuntimeError:"), rows[0])
                    self.assertIn("load_sram returned False", rows[0]["status"])
                    self.assertIn("size=64", rows[0]["status"])
                    self.assertEqual(rt.boot_calls, 0)
                    self.assertEqual(rt.entrance_calls, [])
                    self.assertFalse(Path(rows[0]["preview"]).exists())
                else:
                    self.assertEqual(rows[0]["status"], "made")
                    self.assertEqual(rt.boot_calls, 1)
                    self.assertEqual(len(rt.entrance_calls), 1)
                    self.assertTrue(Path(rows[0]["preview"]).is_file())


if __name__ == "__main__":
    unittest.main()
