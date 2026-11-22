#!/usr/bin/env python3
"""Unit tests for Mesen Turbo lanes, checkpoints, detectors, and persistent batch execution.

Strictly hermetic: no writes to host `/tmp`, `~/.config/oos/build_mode`, `Roms/`,
`DevBuilds/`, `.yazeproj/`, or `oos-rc-play`.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
AGENTS_DIR = REPO / "Scripts" / "Agents"
HEAVY_LOCK_SCRIPT = AGENTS_DIR / "heavy_lock.py"
NATIVE_SESSION_SCRIPT = AGENTS_DIR / "native_session.py"
SCENE_SCRIPT = AGENTS_DIR / "scene.py"

for p in (AGENTS_DIR, REPO / "Tests" / "native"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from scene_director import checkpoints, detectors, runner, scenefile  # noqa: E402


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


hl = _load_module("heavy_lock_turbo_test", HEAVY_LOCK_SCRIPT)
ns = _load_module("native_session_turbo_test", NATIVE_SESSION_SCRIPT)
# Ensure native_session shares the isolated heavy_lock module in unit tests.
hl_ns = ns.heavy_lock


def encode_png(width: int, height: int, rgb: bytes) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw = b"".join(b"\x00" + rgb[y * width * 3:(y + 1) * width * 3] for y in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def dead_pid() -> int:
    proc = subprocess.Popen(["/usr/bin/true"])
    proc.wait()
    return proc.pid


def make_valid_srm() -> bytes:
    from scene_director import srm
    data = bytearray(srm.SRM_SIZE)
    primary, backup = srm.block_offsets(1)
    block = bytearray(srm.BLOCK_SIZE)
    block[0x36D] = 0x50
    block[0x3E5] = 0xAA
    block[0x3E6] = 0x55
    block[srm.CHECKSUM:] = ((srm.VALID_SUM - srm.word_sum(block)) & 0xFFFF).to_bytes(2, "little")
    data[primary:primary + srm.BLOCK_SIZE] = block
    data[backup:backup + srm.BLOCK_SIZE] = block
    return bytes(data)


class HeavyLockLanesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="oos-turbo-lock-")
        self.root = Path(self.tmp.name)
        self.saved_hl = (hl.LOCK, hl.ARCHIVE, hl.MESEN_LOCK, hl.MESEN_ARCHIVE, hl.MODE_FILE)
        self.saved_ns = (
            hl_ns.LOCK, hl_ns.ARCHIVE, hl_ns.MESEN_LOCK, hl_ns.MESEN_ARCHIVE, hl_ns.MODE_FILE,
            os.environ.get(ns.REGISTRY_ENV),
        )
        for mod in (hl, hl_ns):
            mod.LOCK = self.root / "oos-heavy.lock"
            mod.ARCHIVE = self.root / "heavy-reclaimed"
            mod.MESEN_LOCK = self.root / "oos-mesen-headless.lock"
            mod.MESEN_ARCHIVE = self.root / "mesen-reclaimed"
            mod.MODE_FILE = self.root / "build_mode"
        self.env = dict(
            os.environ,
            OOS_HEAVY_LOCK=str(self.root / "oos-heavy.lock"),
            OOS_HEAVY_LOCK_ARCHIVE=str(self.root / "heavy-reclaimed"),
            OOS_MESEN_LOCK=str(self.root / "oos-mesen-headless.lock"),
            OOS_MESEN_LOCK_ARCHIVE=str(self.root / "mesen-reclaimed"),
            OOS_BUILD_MODE_FILE=str(self.root / "build_mode"),
        )
        self.env.pop(ns.REGISTRY_ENV, None)
        self.strays: list[int] = []

    def tearDown(self):
        for pid in self.strays:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        hl.LOCK, hl.ARCHIVE, hl.MESEN_LOCK, hl.MESEN_ARCHIVE, hl.MODE_FILE = self.saved_hl
        (
            hl_ns.LOCK, hl_ns.ARCHIVE, hl_ns.MESEN_LOCK, hl_ns.MESEN_ARCHIVE, hl_ns.MODE_FILE,
            old_reg,
        ) = self.saved_ns
        if old_reg is not None:
            os.environ[ns.REGISTRY_ENV] = old_reg
        self.tmp.cleanup()

    def _run_hl(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(HEAVY_LOCK_SCRIPT), *args],
            env=self.env,
            capture_output=True,
            text=True,
        )

    def test_heavy_and_mesen_lanes_are_independent_and_status_all(self):
        h_acq = self._run_hl("acquire", "--lane", "heavy", "--owner", "cpp-build", "--purpose", "yaze",
                             "--pid", str(os.getpid()))
        self.assertEqual(h_acq.returncode, 0, h_acq.stderr)
        h_tok = h_acq.stdout.strip()

        # Holding heavy must not block mesen!
        m_acq = self._run_hl("acquire", "--lane", "mesen", "--owner", "mesen-bot", "--purpose", "batch",
                             "--pid", str(os.getpid()))
        self.assertEqual(m_acq.returncode, 0, m_acq.stderr)
        m_tok = m_acq.stdout.strip()
        self.assertNotEqual(h_tok, m_tok)

        # Laptop mode: 1 slot each, 2nd acquire on mesen refuses (rc=3)
        m_busy = self._run_hl("acquire", "--lane", "mesen", "--owner", "mesen-2", "--purpose", "dup",
                              "--pid", str(os.getpid()), "--wait", "0")
        self.assertEqual(m_busy.returncode, 3)

        # status --lane all reports both cleanly
        st_res = self._run_hl("status", "--lane", "all")
        self.assertEqual(st_res.returncode, 0, st_res.stderr)
        st = json.loads(st_res.stdout)
        self.assertEqual(st["mode"], "laptop")
        self.assertEqual(st["lanes"]["heavy"]["state"], "held")
        self.assertEqual(st["lanes"]["heavy"]["owner"]["owner"], "cpp-build")
        self.assertEqual(st["lanes"]["heavy"]["capacity"], 1)
        self.assertEqual(st["lanes"]["mesen"]["state"], "held")
        self.assertEqual(st["lanes"]["mesen"]["owner"]["owner"], "mesen-bot")
        self.assertEqual(st["lanes"]["mesen"]["capacity"], 1)

        # Release heavy, mesen remains held
        self.assertEqual(self._run_hl("release", "--lane", "heavy", "--token", h_tok).returncode, 0)
        st_after = json.loads(self._run_hl("status", "--lane", "all").stdout)
        self.assertEqual(st_after["lanes"]["heavy"]["state"], "free")
        self.assertEqual(st_after["lanes"]["mesen"]["state"], "held")

        # Release mesen cleanly
        self.assertEqual(self._run_hl("release", "--lane", "mesen", "--token", m_tok).returncode, 0)
        st_end = json.loads(self._run_hl("status", "--lane", "all").stdout)
        self.assertEqual(st_end["lanes"]["mesen"]["state"], "free")

    def test_mesen_desk_slots_2_vs_heavy_3_and_stale_reclaim(self):
        (self.root / "build_mode").write_text("desk\n", encoding="utf-8")
        # mesen desk capacity = 2
        m1 = hl.acquire("m1", "test1", lane="mesen")
        m2 = hl.acquire("m2", "test2", lane="mesen")
        self.assertIsNotNone(m1)
        self.assertIsNotNone(m2)
        self.assertIsNone(hl.acquire("m3", "test3", lane="mesen"))
        st_m = hl.status(lane="mesen")
        self.assertEqual((st_m["mode"], st_m["capacity"], st_m["held"]), ("desk", 2, 2))

        # heavy desk capacity = 3 independently
        h_tokens = [hl.acquire(f"h{i}", "build", lane="heavy") for i in range(3)]
        self.assertTrue(all(h_tokens))
        self.assertIsNone(hl.acquire("h3", "build", lane="heavy"))
        st_h = hl.status(lane="heavy")
        self.assertEqual((st_h["mode"], st_h["capacity"], st_h["held"]), ("desk", 3, 3))

        for t in (m1, m2):
            self.assertTrue(hl.release(t, lane="mesen"))
        for t in h_tokens:
            self.assertTrue(hl.release(t, lane="heavy"))

        # Stale mesen lock with dead PID is reclaimed & archived under OOS_MESEN_LOCK_ARCHIVE
        hl.MESEN_LOCK.mkdir(parents=True)
        (hl.MESEN_LOCK / "owner").write_text(
            json.dumps({"owner": "crashed-mesen", "token": "dead", "pid": dead_pid()}),
            encoding="utf-8",
        )
        reclaimed = hl.reclaim_if_stale(lane="mesen")
        self.assertIsNotNone(reclaimed)
        self.assertEqual(len(list(hl.MESEN_ARCHIVE.glob("*-owner.json"))), 1)
        self.assertFalse(hl.ARCHIVE.exists())

    def test_native_session_defaults_to_mesen_lane(self):
        # Hold heavy lane; NativeSession default lane="mesen" must still acquire mesen lane.
        heavy_tok = hl_ns.acquire("build", "compile", lane="heavy")
        self.assertIsNotNone(heavy_tok)
        try:
            with mock.patch.dict(os.environ, {"OOS_MESEN_LOCK": str(self.root / "oos-mesen-headless.lock")}):
                with ns.NativeSession("Agent", "mesen test", self.root / "run", deadline=30) as session:
                    self.assertEqual(session.lane, "mesen")
                    self.assertEqual(hl_ns.status(lane="mesen")["state"], "held")
                    self.assertEqual(hl_ns.status(lane="heavy")["state"], "held")
            self.assertEqual(hl_ns.status(lane="mesen")["state"], "free")
            self.assertEqual(hl_ns.status(lane="heavy")["state"], "held")
        finally:
            hl_ns.release(heavy_tok, lane="heavy")

    def test_native_session_cli_runs_on_mesen_lane_while_heavy_held(self):
        heavy_tok = hl.acquire("build", "compile", lane="heavy")
        self.assertIsNotNone(heavy_tok)
        try:
            probe_py = self.root / "probe_lock.py"
            probe_py.write_text(
                "import json, subprocess, sys; "
                "out = subprocess.check_output([sys.executable, sys.argv[1], 'status', '--lane', 'all'], text=True); "
                "data = json.loads(out); "
                "assert data['lanes']['heavy']['state'] == 'held'; "
                "assert data['lanes']['mesen']['state'] == 'held'",
                encoding="utf-8",
            )
            res = subprocess.run(
                [
                    sys.executable, str(NATIVE_SESSION_SCRIPT), "run",
                    "--owner", "cli-test", "--purpose", "mesen lane",
                    "--run-dir", str(self.root / "cli_run"), "--deadline", "30",
                    "--", sys.executable, str(probe_py), str(HEAVY_LOCK_SCRIPT),
                ],
                env=self.env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(hl.status(lane="mesen")["state"], "free")
            self.assertEqual(hl.status(lane="heavy")["state"], "held")
            self.assertFalse((self.root / "build_mode").exists())
        finally:
            hl.release(heavy_tok, lane="heavy")


class CheckpointsTest(unittest.TestCase):
    def test_save_lookup_and_strict_rom_sha256_mismatch_rejection(self):
        sha_a = "a" * 64
        sha_b = "b" * 64
        wram_a = "1" * 64
        with tempfile.TemporaryDirectory(prefix="oos-ckpt-test-") as tmp:
            bank = checkpoints.CheckpointBank(Path(tmp) / "bank")
            entry = bank.save(
                sha_a,
                "d3_entrance",
                mss_bytes=b"MESEN_STATE_V1_A",
                area=0x29,
                room=0x058,
                game_state=2,
                wram_sha256=wram_a,
            )
            self.assertTrue(entry.mss_path.is_file())
            self.assertTrue(entry.meta_path.is_file())
            meta = json.loads(entry.meta_path.read_text(encoding="utf-8"))
            for key in checkpoints.REQUIRED_META_KEYS:
                self.assertIn(key, meta)
            self.assertEqual(meta["rom_sha256"], sha_a)
            self.assertEqual(meta["area"], 0x29)
            self.assertEqual(meta["room"], 0x058)
            self.assertEqual(meta["game_state"], 2)
            self.assertEqual(meta["wram_sha256"], wram_a)

            # Matching ROM hash hits
            hit = bank.lookup(sha_a, "d3_entrance")
            self.assertIsNotNone(hit)
            self.assertEqual(hit.mss_path.read_bytes(), b"MESEN_STATE_V1_A")

            # Mismatched ROM hash misses cleanly & raises in strict mode
            self.assertIsNone(bank.lookup(sha_b, "d3_entrance", strict=False))
            with self.assertRaises(checkpoints.CheckpointMismatchError):
                bank.lookup(sha_b, "d3_entrance", strict=True)

            # Tampered JSON inside sha_a slot is rejected cleanly (never silently loaded!)
            meta["rom_sha256"] = sha_b
            entry.meta_path.write_text(json.dumps(meta), encoding="utf-8")
            self.assertIsNone(bank.lookup(sha_a, "d3_entrance", strict=False))
            with self.assertRaises(checkpoints.CheckpointMismatchError):
                bank.lookup(sha_a, "d3_entrance", strict=True)

            # Flat directory entry with mismatched rom_sha256 is also rejected
            (Path(tmp) / "bank" / "flat_boot.mss").write_bytes(b"FLAT")
            (Path(tmp) / "bank" / "flat_boot.json").write_text(json.dumps({
                "rom_sha256": sha_a,
                "area": 0,
                "room": 0x104,
                "game_state": 1,
                "created_at_utc": "2026-11-22T00:00:00Z",
                "wram_sha256": wram_a,
            }), encoding="utf-8")
            self.assertIsNotNone(bank.lookup(sha_a, "flat_boot"))
            self.assertIsNone(bank.lookup(sha_b, "flat_boot"))
            with self.assertRaises(checkpoints.CheckpointMismatchError):
                bank.lookup(sha_b, "flat_boot", strict=True)


class DetectorsTest(unittest.TestCase):
    def test_black_bar_detector_and_suite_runner_parity(self):
        import suite_runner
        w, h = 8, 6
        dark_row = bytes(w * 3)
        lit_row = bytes([40, 120, 80]) * w
        clean_png = encode_png(w, h, lit_row * h)
        bar_png = encode_png(w, h, dark_row * 3 + lit_row * 3)
        all_black_png = encode_png(w, h, dark_row * h)

        self.assertTrue(detectors.black_bar_detector(clean_png)["passed"])
        bar_res = detectors.black_bar_detector(bar_png)
        self.assertTrue(bar_res["anomaly"])
        self.assertEqual(bar_res["details"]["leading_black_scanlines"], 3)
        self.assertEqual(
            detectors.leading_black_scanlines(bar_png),
            suite_runner.leading_black_scanlines(bar_png),
        )
        solid_res = detectors.black_bar_detector(all_black_png)
        self.assertTrue(solid_res["anomaly"])
        self.assertTrue(solid_res["details"]["all_black"])

    def test_stuck_movement_detector(self):
        self.assertTrue(detectors.stuck_movement_detector([(10, 10), (12, 10), (16, 10)], "Right")["passed"])
        self.assertTrue(detectors.stuck_movement_detector([(10, 10), (10, 10)], "A")["passed"])
        stuck = detectors.stuck_movement_detector([(10, 10), (11, 10), (10, 10)], "Right", min_delta_px=2)
        self.assertTrue(stuck["anomaly"])
        seq_stuck = detectors.stuck_movement_detector(
            [(10, 10), (14, 10), (14, 10), (14, 10)],
            ["", "Right", "Down", "Down"],
            min_delta_px=2,
        )
        self.assertTrue(seq_stuck["anomaly"])

    def test_camera_mosaic_invariants(self):
        good = {"module": 0x09, "submodule": 0, "011C": 0, "95": 0x0F, "4B": 0, "0FFC": 0}
        self.assertTrue(detectors.camera_mosaic_invariants(good)["passed"])
        for key, bad_val in (("011C", 2), ("95", 0x30), ("4B", 0x0C), ("0FFC", 1)):
            probe = dict(good, **{key: bad_val})
            res = detectors.camera_mosaic_invariants(probe)
            self.assertTrue(res["anomaly"], msg=f"{key}={bad_val} should fail")
        # Non-playable module (e.g. dialogue/menu $0E) skips cleanly
        self.assertTrue(detectors.camera_mosaic_invariants(dict(good, module=0x0E, **{"0FFC": 1}))["passed"])

    def test_sprite_palette_oob_detector(self):
        cgram = bytearray(512)
        # Initialize OBJ palette 2 color 1 to non-zero (word index 128 + 2*16 + 1 = 161)
        cgram[161 * 2:161 * 2 + 2] = (0x7FFF).to_bytes(2, "little")
        good_oam = [{"x": 80, "y": 90, "tile": 0x2E, "props": 0x04}]  # palette 2
        self.assertTrue(detectors.sprite_palette_oob_detector({"oam": good_oam, "cgram": bytes(cgram)})["passed"])

        # Visible sprite using unloaded OBJ palette 7 (all zero in CGRAM) fails
        blank_pal = [{"x": 80, "y": 90, "tile": 0x2E, "props": 0x0E}]
        self.assertTrue(detectors.sprite_palette_oob_detector({"oam": blank_pal, "cgram": bytes(cgram)})["anomaly"])

        # Hidden sprite (y=0xF0) is ignored
        hidden_pal = [{"x": 80, "y": 0xF0, "tile": 0x2E, "props": 0x0E}]
        self.assertTrue(detectors.sprite_palette_oob_detector({"oam": hidden_pal, "cgram": bytes(cgram)})["passed"])

        # Out-of-bounds palette index 8 fails
        self.assertTrue(detectors.sprite_palette_oob_detector({"oam": [{"x": 10, "y": 10, "palette": 8}]})["anomaly"])
        # Out-of-range CGRAM word (> 0x7FFF) fails
        bad_cgram = bytearray(512)
        bad_cgram[0:2] = (0x8000).to_bytes(2, "little")
        self.assertTrue(detectors.sprite_palette_oob_detector(bytes(bad_cgram))["anomaly"])

    def test_minish_form_retention_detector(self):
        self.assertTrue(detectors.minish_form_retention_detector(0x05, 0x05, expected_preserved=True)["passed"])
        self.assertTrue(detectors.minish_form_retention_detector(0x05, 0x00, expected_preserved=True)["anomaly"])
        self.assertTrue(detectors.minish_form_retention_detector(0x05, 0x00, expected_preserved=False)["passed"])
        self.assertTrue(detectors.minish_form_retention_detector(0x05, 0x05, expected_preserved=False)["anomaly"])
        self.assertTrue(detectors.minish_form_retention_detector(0x00, 0x00, expected_preserved=True)["passed"])
        self.assertTrue(detectors.minish_form_retention_detector(0x00, 0x05, expected_preserved=True)["anomaly"])

    def test_emit_scene_repro_validates_with_scene_check_cli(self):
        with tempfile.TemporaryDirectory(prefix="oos-repro-test-") as tmp:
            repro = Path(tmp) / "stuck.repro.json"
            detectors.emit_scene_repro(
                "stuck-test",
                {"srm": "seed.srm", "entrance": 0x2A},
                [{"hold": {"button": "Right", "frames": 8}}, {"check": {"expr": "room == 0x58"}}],
                "movement stalled",
                repro,
            )
            chk = subprocess.run(
                [sys.executable, str(SCENE_SCRIPT), "check", str(repro)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(chk.returncode, 0, chk.stderr)
            parsed = json.loads(chk.stdout)
            self.assertEqual(parsed["scene"], "stuck-test")
            self.assertEqual(parsed["steps"], ["load", "hold", "check"])


class _FakeBridge:
    """In-memory deterministic stand-in for MesenBridge in batch sequencing tests."""

    def __init__(self, sha1: str, *, inject_shake_bug: bool = False):
        self.sha1 = sha1
        self.inject_shake_bug = inject_shake_bug
        self.frame_count = 5
        self.paused = True
        self.buttons = ""
        self.boot_tick = 0
        self.reset_count = 0
        self.save_state_calls: list[str] = []
        self.load_state_calls: list[str] = []
        self.wram = bytearray(0x20000)
        self.sram = bytearray(8192)
        self.cgram = bytearray(512)
        self.cgram[128 * 2 + 2:128 * 2 + 4] = (0x7FFF).to_bytes(2, "little")
        self.oam = bytearray(544)
        for i in range(128):
            self.oam[i * 4 + 1] = 0xF0
        self.oam[0:4] = bytes((100, 100, 0x10, 0x00))  # visible sprite palette 0
        self._set_u8(0x7E0013, 0x0F)
        self._set_u16(0x7E0022, 120)
        self._set_u16(0x7E0020, 140)
        self._set_u16(0x7E00A0, 0x104)
        self._set_u8(0x7EF36D, 0x50)

    def _set_u8(self, addr: int, val: int) -> None:
        self.wram[addr - 0x7E0000] = val & 0xFF

    def _set_u16(self, addr: int, val: int) -> None:
        self.wram[addr - 0x7E0000] = val & 0xFF
        self.wram[addr - 0x7E0000 + 1] = (val >> 8) & 0xFF

    def _u16(self, addr: int) -> int:
        o = addr - 0x7E0000
        return self.wram[o] | (self.wram[o + 1] << 8)

    def get_rom_info(self):
        return {"sha1": self.sha1, "frameCount": str(self.frame_count)}

    def pause(self):
        self.paused = True
        return True

    def reset(self):
        self.reset_count += 1
        self.boot_tick = 0
        self._set_u8(0x7E0010, 0x00)
        self._set_u8(0x7E0011, 0x00)
        return True

    def send_command(self, cmd: str, params=None):
        params = params or {}
        if cmd == "STATE":
            return {"success": True, "data": {"paused": self.paused}}
        if cmd == "INPUT":
            self.buttons = params.get("buttons", "")
            return {"success": True}
        if cmd == "FRAME":
            count = int(params.get("count", "1"))
            self.frame_count += count
            self.boot_tick += count
            mod = self.wram[0x10]
            if mod in (0x00, 0x01) or self.frame_count < runner.BOOT_ALIGN_FRAME:
                if self.frame_count >= runner.BOOT_ALIGN_FRAME and mod == 0x00:
                    if self.wram[0x11] == 0 and self.boot_tick >= 10:
                        self._set_u8(0x7E0011, 0x08)
                if mod == 0x00 and self.wram[0x11] == 0x08 and "Start" in self.buttons:
                    self._set_u8(0x7E0010, 0x01)
                    self._set_u8(0x7E0011, 0x05)
                elif mod == 0x01 and self.wram[0x11] == 0x05 and "Start" in self.buttons:
                    self._set_u8(0x7E0010, 0x07)
                    self._set_u8(0x7E0011, 0x00)
                    self._set_u8(0x7E001B, 0x01)
                    self._set_u8(0x7E0013, 0x0F)
            if mod in (0x07, 0x09) and self.wram[0x11] == 0:
                if "Right" in self.buttons:
                    self._set_u16(0x7E0022, self._u16(0x7E0022) + count * 2)
                if "Left" in self.buttons:
                    self._set_u16(0x7E0022, self._u16(0x7E0022) - count * 2)
                if self.inject_shake_bug:
                    self._set_u8(0x7E011C, 0x03)
            return {"success": True}
        return {"success": False}

    def read_block(self, addr: int, size: int, memtype: str | None = None) -> bytes:
        if memtype == "SnesSpriteRam":
            return bytes(self.oam[addr:addr + size])
        if memtype == "SnesCgRam":
            return bytes(self.cgram[addr:addr + size])
        if memtype == "SnesSaveRam":
            return bytes(self.sram[addr:addr + size])
        off = addr - 0x7E0000
        return bytes(self.wram[off:off + size])

    def write_memory(self, addr: int, value: int) -> bool:
        self._set_u8(addr, value)
        return True

    def write_block(self, addr: int, data: bytes, memtype: str | None = None) -> bool:
        if memtype == "SnesSaveRam":
            self.sram[addr:addr + len(data)] = data
            return True
        off = addr - 0x7E0000
        self.wram[off:off + len(data)] = data
        return True

    def save_state(self, path: str | None = None, **_kwargs) -> bool:
        assert path is not None
        self.save_state_calls.append(path)
        payload = {
            "wram": self.wram.hex(),
            "frame_count": self.frame_count,
            "sha1": self.sha1,
        }
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(payload), encoding="utf-8")
        return True

    def load_state(self, path: str | None = None, **_kwargs) -> bool:
        assert path is not None
        self.load_state_calls.append(path)
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        self.wram = bytearray.fromhex(payload["wram"])
        self.frame_count = int(payload["frame_count"])
        return True

    def screenshot(self) -> bytes:
        lit_row = bytes([50, 90, 120]) * 8
        return encode_png(8, 6, lit_row * 6)


class BatchAndRunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="oos-batch-test-")
        self.root = Path(self.tmp.name)
        self.heavy_lock_mod = runner._load_heavy_lock()
        self.saved_locks = (
            self.heavy_lock_mod.LOCK,
            self.heavy_lock_mod.ARCHIVE,
            self.heavy_lock_mod.MESEN_LOCK,
            self.heavy_lock_mod.MESEN_ARCHIVE,
            self.heavy_lock_mod.MODE_FILE,
        )
        self.heavy_lock_mod.LOCK = self.root / "oos-heavy.lock"
        self.heavy_lock_mod.ARCHIVE = self.root / "heavy-reclaimed"
        self.heavy_lock_mod.MESEN_LOCK = self.root / "oos-mesen-headless.lock"
        self.heavy_lock_mod.MESEN_ARCHIVE = self.root / "mesen-reclaimed"
        self.heavy_lock_mod.MODE_FILE = self.root / "build_mode"

        self.rom = self.root / "test.sfc"
        self.rom.write_bytes(b"OOS_TEST_ROM_V1" + b"\x00" * 1024)
        self.srm = self.root / "seed.srm"
        self.srm.write_bytes(make_valid_srm())
        self.srm2 = self.root / "seed2.srm"
        self.srm2.write_bytes(make_valid_srm())

        self.settings_template = self.root / "settings_template.json"
        self.settings_template.write_text("{}", encoding="utf-8")

        self.s1_path = self.root / "s1.json"
        self.s2_path = self.root / "s2.json"
        self.s3_path = self.root / "s3.json"
        self.s1_path.write_text(json.dumps({
            "scene": "scene-one",
            "steps": [
                {"load": {"srm": str(self.srm)}},
                {"hold": {"button": "Right", "frames": 8}},
                {"check": {"expr": "x > 120", "label": "moved right"}},
            ],
        }), encoding="utf-8")
        self.s2_path.write_text(json.dumps({
            "scene": "scene-two",
            "steps": [
                {"load": {"srm": str(self.srm)}},
                {"hold": {"button": "Right", "frames": 8}},
                {"check": {"expr": "x > 120", "label": "moved right 2"}},
            ],
        }), encoding="utf-8")
        self.s3_path.write_text(json.dumps({
            "scene": "scene-three-other-srm",
            "steps": [
                {"load": {"srm": str(self.srm2)}},
                {"hold": {"button": "Right", "frames": 4}},
                {"check": {"expr": "x > 120", "label": "moved right 3"}},
            ],
        }), encoding="utf-8")

    def tearDown(self):
        (
            self.heavy_lock_mod.LOCK,
            self.heavy_lock_mod.ARCHIVE,
            self.heavy_lock_mod.MESEN_LOCK,
            self.heavy_lock_mod.MESEN_ARCHIVE,
            self.heavy_lock_mod.MODE_FILE,
        ) = self.saved_locks
        self.tmp.cleanup()

    def _patch_mesen(self, bridge_factory):
        launched = []
        stopped = []

        class MockPrivateMesen:
            def __init__(mock_self, rom, work, seed_srm, owner):
                mock_self.rom = work / "scene.sfc"
                mock_self.profile = work / "profile"
                (mock_self.profile / "Saves").mkdir(parents=True, exist_ok=True)
                mock_self.socket = str(work / "mock.sock")
                mock_self.status = work / "mock.status"
                mock_self.pid = os.getpid()
                shutil.copy2(rom, mock_self.rom)

            def launch(mock_self):
                launched.append(mock_self.socket)
                mock_self.status.write_text(
                    json.dumps({"pid": mock_self.pid, "socketPath": mock_self.socket}),
                    encoding="utf-8",
                )

            def stop(mock_self):
                stopped.append(mock_self.socket)

        def fake_connect(m):
            sha1 = hashlib.sha1(m.rom.read_bytes()).hexdigest()
            return bridge_factory(sha1), sha1

        return (
            launched,
            stopped,
            mock.patch.object(runner, "PrivateMesen", MockPrivateMesen),
            mock.patch.object(runner, "_connect", side_effect=fake_connect),
        )

    def test_batch_cli_help_and_bad_scene_exit_2(self):
        help_res = subprocess.run(
            [sys.executable, str(SCENE_SCRIPT), "batch", "--help"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(help_res.returncode, 0, help_res.stderr)
        for flag in ("--rom", "--checkpoints", "--detectors", "--out", "--json"):
            self.assertIn(flag, help_res.stdout)

        bad = self.root / "bad.json"
        bad.write_text(json.dumps({"scene": "bad", "steps": [{"hold": {}}]}), encoding="utf-8")
        bad_res = subprocess.run(
            [sys.executable, str(SCENE_SCRIPT), "batch", str(bad), "--rom", str(self.rom)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(bad_res.returncode, 2)

    def test_batch_single_session_checkpoints_hit_and_rom_rebuild_miss_reset(self):
        ckpts = self.root / "ckpts"
        bridges: list[_FakeBridge] = []

        def make_bridge(sha1):
            b = _FakeBridge(sha1)
            bridges.append(b)
            return b

        # Hold heavy lock to prove runner.py selects mesen lane and runs concurrently!
        heavy_tok = self.heavy_lock_mod.acquire("cpp", "compile", lane="heavy")
        self.assertIsNotNone(heavy_tok)
        try:
            launched, stopped, p_mesen, p_conn = self._patch_mesen(make_bridge)
            scenes = [scenefile.load_scene(self.s1_path), scenefile.load_scene(self.s2_path)]
            with p_mesen, p_conn:
                res1 = runner.run_batch(
                    scenes,
                    self.rom,
                    checkpoints_dir=ckpts,
                    detectors=True,
                    out=self.root / "batch1",
                )
            self.assertEqual(len(launched), 1)
            self.assertEqual(len(stopped), 1)
            self.assertTrue(res1["passed"])
            self.assertEqual(res1["lane"], "mesen")
            self.assertEqual(res1["passed_count"], 2)
            self.assertEqual(res1["results"][0]["boot_mode"], "cold_boot")
            self.assertEqual(res1["results"][1]["boot_mode"], "checkpoint")
            self.assertEqual(len(bridges[0].save_state_calls), 1)
            self.assertEqual(len(bridges[0].load_state_calls), 1)
            self.assertEqual(bridges[0].reset_count, 0)
            self.assertGreaterEqual(res1["results"][0]["duration_ms"], 0.0)
            self.assertEqual(self.heavy_lock_mod.status(lane="mesen")["state"], "free")
            self.assertEqual(self.heavy_lock_mod.status(lane="heavy")["state"], "held")

            # Rebuild ROM (new sha256) -> stale checkpoints from v1 MUST NOT be loaded!
            self.rom.write_bytes(b"OOS_TEST_ROM_V2" + b"\x00" * 1024)
            bridges.clear()
            launched.clear()
            stopped.clear()
            with p_mesen, p_conn:
                res2 = runner.run_batch(
                    scenes,
                    self.rom,
                    checkpoints_dir=ckpts,
                    detectors=True,
                    out=self.root / "batch2",
                )
            self.assertTrue(res2["passed"])
            self.assertEqual(res2["results"][0]["boot_mode"], "cold_boot")
            self.assertEqual(res2["results"][1]["boot_mode"], "checkpoint")
            self.assertEqual(len(bridges[0].save_state_calls), 1)
            self.assertEqual(len(bridges[0].load_state_calls), 1)
            # Load state on v2 must come from v2's sha256 directory, NOT v1's!
            v2_sha = hashlib.sha256(self.rom.read_bytes()).hexdigest()
            self.assertIn(v2_sha, bridges[0].load_state_calls[0])
        finally:
            self.heavy_lock_mod.release(heavy_tok, lane="heavy")

    def test_batch_reset_fallback_without_checkpoints_and_detector_repro(self):
        bridges: list[_FakeBridge] = []

        def make_clean(sha1):
            b = _FakeBridge(sha1)
            bridges.append(b)
            return b

        launched, stopped, p_mesen, p_conn = self._patch_mesen(make_clean)
        scenes = [scenefile.load_scene(self.s1_path), scenefile.load_scene(self.s3_path)]
        with p_mesen, p_conn:
            res = runner.run_batch(scenes, self.rom, checkpoints_dir=None, detectors=True, out=self.root / "batch_rst")
        self.assertTrue(res["passed"])
        self.assertEqual(len(launched), 1)
        self.assertEqual(len(stopped), 1)
        self.assertEqual(res["results"][0]["boot_mode"], "cold_boot")
        self.assertEqual(res["results"][1]["boot_mode"], "reset_cold_boot")
        self.assertEqual(bridges[0].reset_count, 1)

        # Injected camera shake bug triggers detector failure + valid repro JSON!
        def make_buggy(sha1):
            return _FakeBridge(sha1, inject_shake_bug=True)

        _, _, p_mesen2, p_conn2 = self._patch_mesen(make_buggy)
        with p_mesen2, p_conn2:
            bug_res = runner.run_batch(
                [scenefile.load_scene(self.s1_path)],
                self.rom,
                detectors=True,
                out=self.root / "batch_bug",
            )
        self.assertFalse(bug_res["passed"])
        self.assertEqual(bug_res["failed_count"], 1)
        repro_path = Path(bug_res["results"][0]["repro_path"])
        self.assertTrue(repro_path.is_file())
        chk = subprocess.run([sys.executable, str(SCENE_SCRIPT), "check", str(repro_path)],
                             capture_output=True, text=True)
        self.assertEqual(chk.returncode, 0, chk.stderr)

    def test_runner_lane_busy_returns_lock_busy_and_exit_3(self):
        mesen_tok = self.heavy_lock_mod.acquire("other-mesen", "busy", lane="mesen")
        self.assertIsNotNone(mesen_tok)
        try:
            with self.assertRaises(runner.LockBusyError):
                runner.run_batch([scenefile.load_scene(self.s1_path)], self.rom, out=self.root / "busy")
            env = dict(
                os.environ,
                OOS_HEAVY_LOCK=str(self.heavy_lock_mod.LOCK),
                OOS_HEAVY_LOCK_ARCHIVE=str(self.heavy_lock_mod.ARCHIVE),
                OOS_MESEN_LOCK=str(self.heavy_lock_mod.MESEN_LOCK),
                OOS_MESEN_LOCK_ARCHIVE=str(self.heavy_lock_mod.MESEN_ARCHIVE),
                OOS_BUILD_MODE_FILE=str(self.heavy_lock_mod.MODE_FILE),
            )
            cli_res = subprocess.run(
                [sys.executable, str(SCENE_SCRIPT), "batch", str(self.s1_path), "--rom", str(self.rom), "--json"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(cli_res.returncode, 3, cli_res.stderr)
        finally:
            self.heavy_lock_mod.release(mesen_tok, lane="mesen")

    def test_scene_batch_cli_json_text_and_run_scene_lane(self):
        scene_cli = _load_module("scene_cli_turbo_test", SCENE_SCRIPT)
        heavy_tok = self.heavy_lock_mod.acquire("cpp", "compile", lane="heavy")
        self.assertIsNotNone(heavy_tok)
        try:
            launched, stopped, p_mesen, p_conn = self._patch_mesen(lambda sha1: _FakeBridge(sha1))
            buf_json = io.StringIO()
            with p_mesen, p_conn, redirect_stdout(buf_json):
                rc = scene_cli.main([
                    "batch", str(self.s1_path), str(self.s2_path),
                    "--rom", str(self.rom),
                    "--checkpoints", str(self.root / "cli_ckpts"),
                    "--detectors",
                    "--out", str(self.root / "cli_out"),
                    "--json",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf_json.getvalue())
            self.assertTrue(payload["passed"])
            self.assertEqual(payload["lane"], "mesen")
            self.assertEqual(payload["total"], 2)
            self.assertEqual(len(launched), 1)
            self.assertEqual(len(stopped), 1)

            # Text mode (no --json) and checkpoint reuse on second run
            buf_text = io.StringIO()
            with p_mesen, p_conn, redirect_stdout(buf_text):
                rc2 = scene_cli.main([
                    "batch", str(self.s1_path),
                    "--rom", str(self.rom),
                    "--checkpoints", str(self.root / "cli_ckpts"),
                    "--out", str(self.root / "cli_out_text"),
                ])
            self.assertEqual(rc2, 0)
            self.assertIn("PASS scene-one", buf_text.getvalue())
            self.assertIn("boot=checkpoint", buf_text.getvalue())

            # run_scene also defaults to mesen lane while heavy lock is held
            with p_mesen, p_conn:
                single = runner.run_scene(
                    scenefile.load_scene(self.s1_path),
                    self.rom,
                    out=self.root / "single_out",
                    detectors=True,
                )
            self.assertTrue(single["passed"])
            self.assertEqual(self.heavy_lock_mod.status(lane="mesen")["state"], "free")
            self.assertEqual(self.heavy_lock_mod.status(lane="heavy")["state"], "held")
        finally:
            self.heavy_lock_mod.release(heavy_tok, lane="heavy")


if __name__ == "__main__":
    unittest.main()
