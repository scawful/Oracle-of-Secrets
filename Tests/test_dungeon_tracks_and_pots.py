#!/usr/bin/env python3
"""Unit and compiled-65816 tests for Post-Beta-1 dungeon tracks, pots, and Q-OOS-08."""
from __future__ import annotations

import ctypes as C
from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]


def _load_module(name: str, rel_path: str):
    path = ROOT / rel_path
    dir_str = str(path.parent)
    if dir_str not in sys.path:
        sys.path.insert(0, dir_str)
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


TRACKS = _load_module("compact_minecart_tracks", "Scripts/Rooms/compact_minecart_tracks.py")
POTS = _load_module("pot_item_bank_migration", "Scripts/Rooms/pot_item_bank_migration.py")
WALL_GEN = _load_module("gen_wall_profiles", "Scripts/Generate/gen_wall_profiles.py")
WALL_AUDIT = _load_module("audit_wall_kit_combos", "Scripts/Generate/audit_wall_kit_combos.py")
MANIFEST = _load_module("generate_hack_manifest", "Scripts/Generate/generate_hack_manifest.py")
LYRA = _load_module("lyra_native_loaders", "Scripts/Build/lyra_native_loaders.py")


def _find_asar() -> str:
    env_bin = os.environ.get("ASAR_BIN")
    candidates = [
        env_bin,
        shutil.which("asar"),
        "/Users/scawful/src/third_party/asar-repo/build/asar/bin/asar",
    ]
    for cand in candidates:
        if cand and Path(cand).is_file():
            return cand
    raise RuntimeError("asar binary not found")


def _find_lakesnes() -> Path:
    env_dir = os.environ.get("OOS_LAKESNES_DIR")
    candidates = [
        Path(env_dir) if env_dir else None,
        ROOT.parent / "lakesnes",
        ROOT.parent.parent / "lakesnes",
    ]
    for cand in candidates:
        if cand is not None and (cand / "snes" / "cpu.c").is_file():
            return cand
    raise RuntimeError("lakesnes source tree not found")


class Cpu(C.Structure):
    _fields_ = (
        [(n, C.c_void_p) for n in ("mem", "read", "write", "idle")]
        + [(n, C.c_uint16) for n in ("a", "x", "y", "sp", "pc", "dp")]
        + [(n, C.c_uint8) for n in ("k", "db")]
        + [
            (n, C.c_bool)
            for n in (
                "c",
                "z",
                "v",
                "n",
                "i",
                "d",
                "xf",
                "mf",
                "e",
                "waiting",
                "stopped",
                "irqWanted",
                "nmiWanted",
                "intWanted",
                "resetWanted",
            )
        ]
    )


class MiniSnesHarness:
    """Minimal compiled-65816 runner for Type-1 object draw and Bank $6C track handlers."""

    def __init__(self, lib: C.CDLL, rom: bytearray) -> None:
        self.lib = lib
        self.rom = rom
        self.ram = bytearray(0x20000)
        self.bad_writes: list[tuple[int, int]] = []
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(
            lambda _, addr: self._mem_read(addr)
        )
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(
            lambda _, addr, val: self._mem_write(addr, val)
        )
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        for flag in (
            "c",
            "z",
            "v",
            "n",
            "i",
            "d",
            "e",
            "waiting",
            "stopped",
            "irqWanted",
            "nmiWanted",
            "intWanted",
            "resetWanted",
        ):
            setattr(self.cpu, flag, False)
        self.cpu.mf = False
        self.cpu.xf = False
        self.cpu.dp = 0x0000
        self.cpu.sp = 0x01FF
        self.cpu.db = 0x00

    def close(self) -> None:
        self.lib.cpu_free(self.p)

    @staticmethod
    def _ram_offset(addr: int) -> int | None:
        bank = addr >> 16
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def _mem_read(self, addr: int) -> int:
        offset = self._ram_offset(addr)
        if offset is not None:
            return self.ram[offset]
        if addr & 0x8000:
            pc = ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def _mem_write(self, addr: int, val: int) -> None:
        offset = self._ram_offset(addr)
        if offset is None:
            self.bad_writes.append((addr, val))
            return
        self.ram[offset] = val & 0xFF

    def put8(self, addr: int, val: int) -> None:
        self._mem_write(addr, val & 0xFF)

    def put16(self, addr: int, val: int) -> None:
        self.put8(addr, val & 0xFF)
        self.put8(addr + 1, (val >> 8) & 0xFF)

    def get8(self, addr: int) -> int:
        return self._mem_read(addr)

    def get16(self, addr: int) -> int:
        return self.get8(addr) | (self.get8(addr + 1) << 8)

    def run_rts(self, bank: int, pc16: int, limit: int = 50000) -> None:
        sp = self.cpu.sp
        self.put8(sp, 0x6F)
        self.put8(sp - 1, 0xFF)
        self.cpu.sp -= 2
        self.cpu.k = bank
        self.cpu.pc = pc16
        sentinel = (bank << 16) | 0x7000
        for _ in range(limit):
            if ((self.cpu.k << 16) | self.cpu.pc) == sentinel:
                assert not self.bad_writes, f"unexpected non-WRAM writes: {self.bad_writes}"
                assert self.cpu.sp == sp, f"stack imbalance {self.cpu.sp:#x} != {sp:#x}"
                return
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"instruction limit at {self.cpu.k:02X}:{self.cpu.pc:04X}")

    def run_until(self, targets: tuple[int, ...], limit: int = 200000) -> int:
        for _ in range(limit):
            cur = (self.cpu.k << 16) | self.cpu.pc
            if cur in targets:
                assert not self.bad_writes, f"unexpected non-WRAM writes: {self.bad_writes}"
                return cur
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(
            f"instruction limit before {targets}; at {self.cpu.k:02X}:{self.cpu.pc:04X}"
        )


def _bin_quad(name: str) -> tuple[int, int, int, int]:
    raw = (ROOT / "Dungeons" / "Objects" / "Data" / name).read_bytes()
    words = [int.from_bytes(raw[i : i + 2], "little") for i in range(0, len(raw), 2)]
    assert words == [0x8002, words[1], words[2], 0x8002, words[4], words[5], 0x0000], (
        name,
        words,
    )
    return words[1], words[2], words[4], words[5]


def _seed_vanilla_for_track_asm(rom: bytearray) -> None:
    """Seed only the exact ROM assertions expected by MinecartTrack and ExpandedObj assembly."""
    # $01:82AE..$01:82B5 -> four vanilla $01:971A RTS pointers
    rom[0x0082AE:0x0082B6] = bytes.fromhex("1A971A971A971A97")
    # $01:83EE..$01:83EF -> vanilla $8AA3 (RoomDraw_Nothing_B)
    rom[0x0083EE:0x0083F0] = bytes.fromhex("A38A")
    # $01:B19E..$01:B1A3 -> dead UNREACHABLE_01B19E preimage
    rom[0x00B19E:0x00B1A4] = bytes.fromhex("AAA907008004")
    # $01:B1E1..$01:B1E6 -> dead UNREACHABLE_01B1E1 preimage (ExpandedObj_DrawAllObjectsBridge)
    rom[0x00B1E1:0x00B1E7] = bytes.fromhex("AAA907008004")
    # $01:8874..$01:8878 -> JSR RoomDraw_DrawAllObjects : STZ.b $BA (ExpandedObjPlacement hook)
    rom[0x008874:0x008879] = bytes.fromhex("20E48864BA")
    # $01:B955..$01:B95A -> STA $B2 : DEC $00 : BNE $B8FA
    rom[0x00B955:0x00B95B] = bytes.fromhex("85B2C600D09F")
    # $01:874B -> LDA.l $298000 (fallback room object table pointer)
    load_pc = TRACKS.snes_to_pc(TRACKS.OBJ_PTR_LOAD_SNES)
    rom[load_pc] = 0xBF
    rom[load_pc + 1 : load_pc + 4] = bytes.fromhex("008029")


def _write_room_stream_in_synthetic_rom(
    rom: bytearray, room_id: int, stream: bytes, stream_snes: int = 0x2A8000
) -> None:
    """Place a room object stream into synthetic ROM and wire its $29:8000 table entry."""
    pc = TRACKS.snes_to_pc(stream_snes)
    rom[pc : pc + len(stream)] = stream
    ptr_pc = TRACKS.snes_to_pc(0x298000) + room_id * 3
    rom[ptr_pc : ptr_pc + 3] = stream_snes.to_bytes(3, "little")


class CompiledMinecartTrackAsmTests(unittest.TestCase):
    """Assemble and execute the real 65816 Type-1 handlers ($57-$5A) in lakesnes."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory(prefix="oos-track-cpu-")
        tmp = Path(cls._tmpdir.name)
        asar_bin = _find_asar()
        lakesnes = _find_lakesnes()

        cpu_c = lakesnes / "snes" / "cpu.c"
        state_c = lakesnes / "snes" / "statehandler.c"
        dylib = tmp / "cpu.dylib"
        subprocess.run(
            ["cc", "-shared", "-fPIC", "-O2", str(cpu_c), str(state_c), "-o", str(dylib)],
            check=True,
        )
        cls.lib = C.CDLL(str(dylib))
        cls.lib.cpu_init.restype = C.POINTER(Cpu)
        cls.lib.cpu_runOpcode.argtypes = [C.POINTER(Cpu)]
        cls.lib.cpu_free.argtypes = [C.POINTER(Cpu)]

        base_rom = bytearray(0x400000)
        _seed_vanilla_for_track_asm(base_rom)
        rom_path = tmp / "track_test.sfc"
        rom_path.write_bytes(base_rom)
        sym_path = tmp / "track_test.sym"
        asm_path = tmp / "harness.asm"
        asm_path.write_text(
            f"""lorom
incsrc "{(ROOT / 'Util' / 'macros.asm').as_posix()}"
incsrc "{(ROOT / 'Core' / 'symbols.asm').as_posix()}"

!OOSR_ROOM_COUNT = $0150

org $0182AE
  dw TrackObject_Dispatch
org $0182B0
  dw TrackObject_Dispatch
org $0182B2
  dw TrackObject_Dispatch
org $0182B4
  dw TrackObject_Dispatch

org $01B551
TrackObject_Dispatch:
  JSL MinecartTrack_Draw
  RTS

; Lightweight D4Water_SelectObjects & OOSR2_SelectObjects stubs preserving X/Y/DBR
org $01F200
D4Water_SelectObjects:
  LDA.l $298000,X : STA.b $B7
  LDA.l $298001,X : STA.b $B8
  RTL
OOSR2_SelectObjects:
  RTL

incsrc "{(ROOT / 'Dungeons' / 'Objects' / 'minecart_track_objects.asm').as_posix()}"
incsrc "{(ROOT / 'Dungeons' / 'Objects' / 'expanded_objects.asm').as_posix()}"
""",
            encoding="utf-8",
        )
        proc = subprocess.run(
            [asar_bin, "--no-title-check", "--symbols=wla", f"--symbols-path={sym_path}", str(asm_path), str(rom_path)],
            capture_output=True,
        )
        if proc.returncode != 0:
            msg = (proc.stdout + proc.stderr).decode("utf-8", errors="replace")
            raise RuntimeError(f"asar failed ({proc.returncode}): {msg}")
        cls.base_rom_bytes = rom_path.read_bytes()
        cls.labels = {
            m[3]: int(m[1] + m[2], 16)
            for m in re.finditer(r"(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4}) (\S+)$", sym_path.read_text())
        }

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def _harness(self) -> MiniSnesHarness:
        return MiniSnesHarness(self.lib, bytearray(self.base_rom_bytes))

    def test_object_handler_and_symbols_wiring(self) -> None:
        obj_asm = (ROOT / "Dungeons" / "Objects" / "object_handler.asm").read_text(encoding="utf-8")
        sym_asm = (ROOT / "Core" / "symbols.asm").read_text(encoding="utf-8")
        self.assertIn("assert read4($0182AE) == $971A971A && read4($0182B2) == $971A971A", obj_asm)
        for slot_addr in ("$0182AE", "$0182B0", "$0182B2", "$0182B4"):
            self.assertIn(f"org {slot_addr}", obj_asm)
        self.assertIn("TrackObject_Dispatch:\n    JSL MinecartTrack_Draw\n    RTS", obj_asm)
        self.assertIn('incsrc "Dungeons/Objects/minecart_track_objects.asm"', obj_asm)
        self.assertIn("MinecartTrack_Magic   = $7F5F82", sym_asm)
        self.assertIn("MinecartTrack_RoomTag = $7F5F84", sym_asm)
        self.assertGreaterEqual(self.labels["MinecartTrack_Draw"], 0x6C8000)
        self.assertLess(self.labels["MinecartTrack_ApplyCollision"], 0x6D0000)
        for idx in range(4):
            ptr = int.from_bytes(self.base_rom_bytes[0x0082AE + idx * 2 : 0x0082B0 + idx * 2], "little")
            self.assertEqual(ptr, self.labels["TrackObject_Dispatch"] & 0xFFFF)

    def test_draw_handlers_match_track_bins_and_arm_wram(self) -> None:
        expected_quads = {
            0x57: (_bin_quad("track_LR.bin"), False),
            0x58: (_bin_quad("track_UD.bin"), True),
            0x59: (_bin_quad("track_floor_LR.bin"), False),
            0x5A: (_bin_quad("track_floor_UD.bin"), True),
        }
        cases = [
            (0x57, 0, 10, 12, 0x7E2000, 0x0077),
            (0x57, 15, 4, 20, 0x7E2000, 0x0089),
            (0x58, 2, 18, 6, 0x7E4000, 0x00D7),
            (0x59, 5, 8, 14, 0x7E2000, 0x0099),
            (0x5A, 15, 22, 4, 0x7E4000, 0x00DA),
            # Bottom-edge clipping: y=63 only writes row 63 inside $2000 buffer, never >$2000
            (0x57, 3, 20, 63, 0x7E2000, 0x0088),
            (0x58, 3, 12, 62, 0x7E2000, 0x00D8),
        ]
        for oid, size, x0, y0, buf_snes, room_id in cases:
            with self.subTest(oid=hex(oid), size=size, x=x0, y=y0, buf=hex(buf_snes)):
                h = self._harness()
                try:
                    buf_off = buf_snes - 0x7E0000
                    h.ram[0x2000:0x6000] = b"\xEE" * 0x4000

                    # Type-1 routine entry contract: M=16, X=16, DBR=$00, DP=$0000
                    h.put16(0x00, 0xCAFE)
                    h.put16(0x02, 0xBEEF)
                    h.put16(0x04, oid)
                    h.put16(0xA0, room_id)
                    h.put16(0xB2, (size >> 2) & 3)
                    h.put16(0xB4, size & 3)
                    h.put16(0xBF, buf_snes & 0xFFFF)
                    h.put8(0xC1, (buf_snes >> 16) & 0xFF)
                    before_other = bytearray(h.ram)
                    h.cpu.x = 0x1234
                    h.cpu.y = (y0 * 64 + x0) * 2

                    ptr = int.from_bytes(
                        self.base_rom_bytes[0x0082AE + (oid - 0x57) * 2 : 0x0082B0 + (oid - 0x57) * 2],
                        "little",
                    )
                    h.run_rts(0x01, ptr)

                    self.assertFalse(h.cpu.mf)
                    self.assertFalse(h.cpu.xf)
                    self.assertEqual(h.cpu.db, 0x00)
                    self.assertEqual(h.cpu.dp, 0x0000)
                    self.assertEqual(h.cpu.x, 0x1234)
                    self.assertEqual(h.get16(0x00), 0xCAFE)
                    self.assertEqual(h.get16(0x02), 0xBEEF)
                    self.assertEqual(h.get16(0x7F5F82), 0x5452)
                    self.assertEqual(h.get16(0x7F5F84), room_id)

                    (tl, tr, bl, br), is_vert = expected_quads[oid]
                    expected_writes: dict[int, int] = {}
                    count = size + 1
                    pos = (y0 * 64 + x0) * 2
                    if not is_vert:
                        for seg in range(count):
                            c0 = pos + seg * 4
                            if c0 < 0x2000:
                                expected_writes[c0] = tl
                            if c0 + 2 < 0x2000:
                                expected_writes[c0 + 2] = tr
                        pos2 = pos + 0x80
                        for seg in range(count):
                            c1 = pos2 + seg * 4
                            if c1 < 0x2000:
                                expected_writes[c1] = bl
                            if c1 + 2 < 0x2000:
                                expected_writes[c1 + 2] = br
                    else:
                        for seg in range(count):
                            r0 = pos + seg * 0x100
                            r1 = r0 + 0x80
                            if r0 < 0x2000:
                                expected_writes[r0] = tl
                            if r0 + 2 < 0x2000:
                                expected_writes[r0 + 2] = tr
                            if r1 < 0x2000:
                                expected_writes[r1] = bl
                            if r1 + 2 < 0x2000:
                                expected_writes[r1 + 2] = br

                    for cell_off, exp_word in expected_writes.items():
                        got_word = h.get16(buf_snes + cell_off)
                        self.assertEqual(got_word, exp_word, f"cell_off={cell_off:#x}")

                    # Verify zero stray writes outside target buffer + MinecartTrack WRAM
                    allowed_offsets = {buf_off + k for k in expected_writes}
                    allowed_offsets |= {buf_off + k + 1 for k in expected_writes}
                    allowed_offsets |= {0x15F82, 0x15F83, 0x15F84, 0x15F85}
                    for idx in range(0x20000):
                        if idx not in allowed_offsets and not (0x0100 <= idx < 0x0200):
                            self.assertEqual(h.ram[idx], before_other[idx], f"stray write at ram+{idx:#x}")
                finally:
                    h.close()

    def test_collision_hook_stamps_layers_skips_doors_and_preserves_custom_collision(self) -> None:
        # Build room 0x087 object stream with:
        # - Layer 0: Type-2 ($FC), Type-3 ($04,$04,$F8), $57 (x=10,y=12,size=2 -> 6x2), $FFF0 doors,
        # - Layer 1: $58 (x=20,y=8,size=1 -> 2x4), bottom-clipped $58 (x=30,y=62,size=1 -> 2x2),
        # - Layer 2: $59 (x=2,y=6,size=0 -> 2x2), right-clipped $5A (x=63,y=4,size=0 -> 1x2).
        stream = (
            b"\x01\x10"  # floor + layout
            + b"\xFC\x04\x12"  # Type-2 ignored
            + b"\x10\x10\xF8"  # Type-3 ignored
            + TRACKS.encode_type1(0x57, 10, 12, 2)
            + b"\xF0\xFF\x00\x00\xFF\xFF"  # $FFF0 door list end of Layer 0
            + TRACKS.encode_type1(0x58, 20, 8, 1)
            + TRACKS.encode_type1(0x58, 30, 62, 1)
            + b"\xFF\xFF"  # end of Layer 1
            + TRACKS.encode_type1(0x59, 2, 6, 0)
            + TRACKS.encode_type1(0x57, 62, 4, 2)  # right-edge clamped horiz (62..63 x 4..5)
            + b"\xFF\xFF"  # end of Layer 2
        )

        h = self._harness()
        try:
            _write_room_stream_in_synthetic_rom(h.rom, 0x087, stream)

            # First verify partial-pass / loop-continue branches on $01:B955
            h.cpu.db = 0x7E
            h.cpu.a = 0x1111
            h.put16(0x00, 0x0002)
            h.put16(0xA0, 0x0087)
            h.put16(0xB4, 0x2000)
            h.put16(0x7F5F82, 0x5452)
            h.put16(0x7F5F84, 0x0087)
            h.cpu.k, h.cpu.pc = 0x01, 0xB955
            exit_pc = h.run_until((0x01B8FA, 0x01B95B))
            self.assertEqual(exit_pc, 0x01B8FA)
            self.assertEqual(h.get16(0xB2), 0x1111)
            self.assertEqual(h.get16(0x00), 0x0001)

            # Verify partial pass ($B4 != #$2000) exits straight to $01B95B without touching COLMAP
            h.put16(0x00, 0x0001)
            h.put16(0xB4, 0x1000)
            h.cpu.k, h.cpu.pc = 0x01, 0xB955
            self.assertEqual(h.run_until((0x01B8FA, 0x01B95B)), 0x01B95B)
            self.assertEqual(h.ram[0x12000:0x14000], bytearray(0x2000))

            # Full collision pass ($00 drops to 0 and $B4 == #$2000)
            h.put16(0x00, 0x0001)
            h.put16(0xB4, 0x2000)
            h.put16(0xB7, 0xCAFE)
            h.put8(0xB9, 0x77)
            h.put16(0x0E, 0xDEAD)
            h.cpu.db = 0x7E
            h.cpu.sp = 0x01FF
            h.cpu.k, h.cpu.pc = 0x01, 0xB955
            exit_pc = h.run_until((0x01B8FA, 0x01B95B))
            self.assertEqual(exit_pc, 0x01B95B)
            self.assertFalse(h.cpu.mf)
            self.assertFalse(h.cpu.xf)
            self.assertEqual(h.cpu.db, 0x7E)
            self.assertEqual(h.cpu.sp, 0x01FF)
            self.assertEqual(h.get16(0xB4), 0x2000)
            self.assertEqual(h.get16(0xB7), 0xCAFE)
            self.assertEqual(h.get8(0xB9), 0x77)
            self.assertEqual(h.get16(0x0E), 0xDEAD)

            expected_a: dict[int, int] = {}
            for yy in (12, 13):
                for xx in range(10, 16):
                    expected_a[yy * 64 + xx] = 0xB0
            for yy in (6, 7):
                for xx in (2, 3):
                    expected_a[yy * 64 + xx] = 0xB0
            for yy in (4, 5):
                for xx in (62, 63):
                    expected_a[yy * 64 + xx] = 0xB0

            expected_b: dict[int, int] = {}
            for yy in range(8, 12):
                for xx in (20, 21):
                    expected_b[yy * 64 + xx] = 0xB1
            for yy in (62, 63):
                for xx in (30, 31):
                    expected_b[yy * 64 + xx] = 0xB1

            for off in range(0x1000):
                self.assertEqual(h.ram[0x12000 + off], expected_a.get(off, 0), f"COLMAPA+{off:#x}")
                self.assertEqual(h.ram[0x13000 + off], expected_b.get(off, 0), f"COLMAPB+{off:#x}")

            # Simulate CustomRoomCollision ($01B95B+) overlaying $B7 stop / $B6 switch on top
            stop_off = 12 * 64 + 10
            h.ram[0x12000 + stop_off] = 0xB7
            self.assertEqual(h.ram[0x12000 + stop_off], 0xB7)

            # Re-entering a different room without $57-$5A disarms Magic cleanly
            h.put16(0x00, 0x0001)
            h.put16(0xA0, 0x0076)
            h.ram[0x12000:0x14000] = bytearray(0x2000)
            h.cpu.k, h.cpu.pc = 0x01, 0xB955
            self.assertEqual(h.run_until((0x01B8FA, 0x01B95B)), 0x01B95B)
            self.assertEqual(h.get16(0x7F5F82), 0x0000)
            self.assertEqual(h.ram[0x12000:0x14000], bytearray(0x2000))
        finally:
            h.close()


class CompactMinecartTracksUnitTests(unittest.TestCase):
    """Tests for Scripts/Rooms/compact_minecart_tracks.py."""

    def test_merges_splits_overlaps_and_preserves_odd_steps(self) -> None:
        sub31, sub32 = TRACKS.load_custom_tile_tables(ROOT / "Dungeons" / "Objects" / "Data")

        # 20 consecutive horiz pit segments (should split into size=15 [16 segs] + size=3 [4 segs])
        long_run = [TRACKS.encode_type1(0x31, 4 + i * 2, 10, 0) for i in range(20)]
        # Vertical floor run (sub 6 = track_floor_UD) split by an overlapping non-0x31 object!
        split_run = [
            TRACKS.encode_type1(0x31, 20, 4, 6),
            TRACKS.encode_type1(0x31, 20, 6, 6),
            TRACKS.encode_type1(0x31, 20, 8, 6),
            TRACKS.encode_type1(0x00, 20, 6, 0),
            TRACKS.encode_type1(0x31, 20, 10, 6),
            TRACKS.encode_type1(0x31, 20, 12, 6),
        ]
        # Odd-step (dx=1) horizontal floor (sub 7 = track_floor_LR) should NOT merge
        odd_pair = [
            TRACKS.encode_type1(0x31, 8, 30, 7),
            TRACKS.encode_type1(0x31, 9, 30, 7),
        ]
        stream = b"\x01\x10" + b"".join(long_run + split_run + odd_pair) + b"\xFF\xFF\xFF\xFF\xFF\xFF"
        new_stream, info = TRACKS.compact_room(stream, sub31, sub32, z3ed_footprints=None)
        self.assertTrue(info["round_trip_match"])
        self.assertEqual(info["straight_0x31_before"], 27)
        self.assertEqual(info["track_0x57_5a_after"], 6)
        self.assertEqual(info["objects_saved"], 21)
        self.assertEqual(info["bytes_saved"], 63)

        _, parsed_layers, _ = TRACKS.parse_room_stream(new_stream)
        layer0_ids = [(e.oid, e.size) for e in parsed_layers[0]]
        self.assertIn((0x57, 15), layer0_ids)
        self.assertIn((0x57, 3), layer0_ids)
        self.assertIn((0x5A, 2), layer0_ids)
        self.assertIn((0x5A, 1), layer0_ids)
        self.assertIn((0x59, 0), layer0_ids)

    def test_cli_dry_run_and_stage_dir_on_synthetic_rom(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-compact-cli-") as tmpdir:
            tmp = Path(tmpdir)
            rom = bytearray(0x400000)
            # Standard $01:874B LDA.l $29:8000 pointer table across 296 rooms
            load_pc = TRACKS.snes_to_pc(TRACKS.OBJ_PTR_LOAD_SNES)
            rom[load_pc] = 0xBF
            rom[load_pc + 1 : load_pc + 4] = bytes.fromhex("008029")
            empty_stream = b"\x00\x00\xFF\xFF\xFF\xFF\xFF\xFF"
            for r in range(296):
                _write_room_stream_in_synthetic_rom(rom, r, empty_stream, 0x2A8000 + r * 8)

            # Give D6 room 0x077 10 horizontal segments + room 0x087 6 vertical floor segments
            s77 = (
                b"\x00\x00"
                + b"".join(TRACKS.encode_type1(0x31, 4 + i * 2, 8, 0) for i in range(10))
                + b"\xFF\xFF\xFF\xFF\xFF\xFF"
            )
            s87 = (
                b"\x00\x00\xFF\xFF"
                + b"".join(TRACKS.encode_type1(0x31, 10, 4 + i * 2, 6) for i in range(6))
                + b"\xFF\xFF\xFF\xFF"
            )
            _write_room_stream_in_synthetic_rom(rom, 0x077, s77, 0x2B8000)
            _write_room_stream_in_synthetic_rom(rom, 0x087, s87, 0x2B8200)

            rom_path = tmp / "syn.sfc"
            rom_bytes = bytes(rom)
            rom_path.write_bytes(rom_bytes)
            sha_before = hashlib.sha256(rom_bytes).hexdigest()

            out_buf = io.StringIO()
            with redirect_stdout(out_buf):
                rc = TRACKS.main(["--rom", str(rom_path), "--dry-run", "--no-z3ed", "--rooms", "0x77,0x87"])
            self.assertEqual(rc, 0)
            dry = json.loads(out_buf.getvalue())
            self.assertEqual(dry["totals"]["objects_saved"], 14)
            self.assertEqual(dry["totals"]["round_trip_failures"], 0)
            self.assertEqual(hashlib.sha256(rom_path.read_bytes()).hexdigest(), sha_before)

            stage_dir = tmp / "staged"
            out_buf = io.StringIO()
            with redirect_stdout(out_buf):
                rc = TRACKS.main(
                    ["--rom", str(rom_path), "--stage-dir", str(stage_dir), "--emit-staged-rom", "--no-z3ed", "--rooms", "0x77,0x87"]
                )
            self.assertEqual(rc, 0)
            staged = json.loads(out_buf.getvalue())
            staged_rom = Path(staged["staged_rom"])
            self.assertTrue(staged_rom.is_file())
            self.assertEqual(hashlib.sha256(rom_path.read_bytes()).hexdigest(), sha_before)
            self.assertGreater(staged["totals"]["bytes_saved"], 0)


class PotItemBankAuditTests(unittest.TestCase):
    """Hardened pre/post Bank $5C pot-item migration, patches, Rev-5, and manifest checks."""

    @staticmethod
    def _synthetic_unmigrated_with_rev5() -> bytearray:
        rom = bytearray(0x400000)
        rom[POTS.LOADER_PC : POTS.LOADER_PC + 3] = bytes.fromhex("a90100")
        at = POTS.OLD_START_PC
        rom[at : at + 2] = POTS.TERMINATOR
        empty_pc, at = at, at + 2
        sample = bytes.fromhex("1a0c08") + POTS.TERMINATOR
        rom[at : at + len(sample)] = sample
        sample_pc = at
        rom[POTS.OLD_END_PC - 2 : POTS.OLD_END_PC] = POTS.TERMINATOR
        for r in range(POTS.ROOM_COUNT):
            pc = sample_pc if r == 0 else empty_pc
            rom[POTS.TABLE_PC + r * 2 : POTS.TABLE_PC + r * 2 + 2] = POTS.lorom_address(pc).to_bytes(2, "little")
        for slot in range(POTS.PAD_COUNT):
            rom[POTS.PAD_PC + slot * 2 : POTS.PAD_PC + slot * 2 + 2] = POTS.lorom_address(POTS.OLD_END_PC - 2).to_bytes(2, "little")

        # Seed valid OOSOW192 Rev-3 native directory in non-$5C banks ($46/$48/$4C/$3D)
        for entry_id, addr, off in (
            tuple((400, a, o) for a, o in LYRA.TILE16_LONG_READERS) + LYRA.TILE32_LONG_READERS
        ):
            pc = LYRA.pc(addr)
            rom[pc - 1] = 0xBF
            rom[pc : pc + 3] = (LYRA.CURRENT_DICTIONARIES[entry_id] + off).to_bytes(3, "little")
        for addr in LYRA.TILE16_BANK_READERS:
            pc = LYRA.pc(addr)
            rom[pc - 1 : pc + 1] = bytes([0xA9, 0x3D])
        for addr, off in LYRA.TILE16_WORD_READERS:
            pc = LYRA.pc(addr)
            rom[pc - 1] = 0xB9
            rom[pc : pc + 2] = (0x8000 + off).to_bytes(2, "little")
        rom[0x140145] = 3
        rom[0x1423FF] = 0x00

        entries = [(f.id, f.snes, 192) for f in LYRA.current_table_layout(0x468000)]
        entries += [
            (100, 0x4C8000, 0x8000),
            (200, 0x0B8000, 0x7E70),
            (201, 0x0C8000, 0x411F),
            (202, 0x268000, 0x8000),
            (300, 0x46C000, 0x2000),
            (301, 0x46B180, 5),
            (400, 0x3D8000, 4096),
            (401, 0x038000, 4432),
            (402, 0x048000, 4432),
            (403, 0x3E8000, 4432),
            (404, 0x3F8000, 4432),
        ]
        entries += [(210 + i, ((0x48 + i) << 16) | 0x8000, 32768) for i in range(4)]
        directory = LYRA.encode_revision3_directory(bytes(rom), entries, tail_actor_bank=0x4C)
        rom[LYRA.DIRECTORY_PC : LYRA.DIRECTORY_PC + LYRA.DIRECTORY_SIZE] = directory
        return rom

    def test_build_plan_and_audit_preserve_oosow_and_match_patches_asm(self) -> None:
        raw = bytes(self._synthetic_unmigrated_with_rev5())
        patches_path = ROOT / "Core" / "patches.asm"
        out, plan = POTS.build_plan(raw, patches_path=patches_path)
        self.assertTrue(plan["checks"]["patches_invariants_ok"])
        self.assertTrue(plan["rev5_directory"]["present"])
        self.assertEqual(plan["rev5_directory"]["bank_5c_overlap"], 0)
        self.assertEqual(out[LYRA.DIRECTORY_PC : LYRA.DIRECTORY_PC + LYRA.DIRECTORY_SIZE],
                         raw[LYRA.DIRECTORY_PC : LYRA.DIRECTORY_PC + LYRA.DIRECTORY_SIZE])

        audit = POTS.audit_migrated_rom(out, patches_path=patches_path)
        self.assertEqual(audit["checks"]["migrated_bank"], "$5C")
        self.assertEqual(audit["checks"]["room_streams_valid"], POTS.ROOM_COUNT)
        self.assertEqual(audit["checks"]["pad_words_all_fffe"], POTS.PAD_COUNT)
        self.assertEqual(audit["checks"]["trailing_slack_stray_bytes"], 0)
        self.assertTrue(audit["rev5_directory"]["present"])

        with tempfile.TemporaryDirectory(prefix="oos-pot-audit-") as tmpdir:
            rom_file = Path(tmpdir) / "migrated.sfc"
            rom_file.write_bytes(out)
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = POTS.main(["--rom", str(rom_file), "--audit", "--patches", str(patches_path)])
            self.assertEqual(code, 0)
            rep = json.loads(buf.getvalue())
            self.assertEqual((rep["status"], rep["mode"]), ("ok", "audit"))

    def test_audit_fails_closed_on_corrupted_sentinel_slack_pad_or_oosow(self) -> None:
        raw = bytes(self._synthetic_unmigrated_with_rev5())
        migrated, _ = POTS.build_plan(raw)

        bad_sentinel = bytearray(migrated)
        bad_sentinel[POTS.PAD_SENTINEL_PC] = 0x00
        with self.assertRaisesRegex(POTS.PlanError, "pad sentinel"):
            POTS.audit_migrated_rom(bytes(bad_sentinel))

        bad_pad = bytearray(migrated)
        bad_pad[POTS.PAD_PC + 4 : POTS.PAD_PC + 6] = b"\x00\x80"
        with self.assertRaisesRegex(POTS.PlanError, "pad word 2"):
            POTS.audit_migrated_rom(bytes(bad_pad))

        bad_slack = bytearray(migrated)
        bad_slack[POTS.NEW_END_PC - 10] = 0x42
        with self.assertRaisesRegex(POTS.PlanError, "stray non-00/FF bytes"):
            POTS.audit_migrated_rom(bytes(bad_slack))

        bad_oosow = bytearray(migrated)
        bad_oosow[LYRA.DIRECTORY_PC + 0x1C] ^= 0xFF
        with self.assertRaisesRegex(POTS.PlanError, "OOSOW192 native directory check failed"):
            POTS.audit_migrated_rom(bytes(bad_oosow))

    def test_manifest_pot_constants_stay_aligned(self) -> None:
        self.assertEqual(MANIFEST.POT_POINTER_TABLE_PC, POTS.TABLE_PC)
        self.assertEqual(MANIFEST.POT_PAD_WORDS_PC, POTS.PAD_PC)
        self.assertEqual(MANIFEST.POT_PAD_WORD_COUNT, POTS.PAD_COUNT)
        self.assertEqual(MANIFEST.POT_BANK_LOADER_PC, POTS.LOADER_PC)
        self.assertEqual(MANIFEST.POT_BANK_OPERAND_PC, POTS.OPERAND_PC)
        self.assertEqual(MANIFEST.POT_EXPANDED_BANK, POTS.NEW_BANK)
        self.assertEqual(MANIFEST.POT_EXPANDED_PAD_SENTINEL_PC, POTS.PAD_SENTINEL_PC)
        self.assertEqual(
            MANIFEST.POT_DATA_REGIONS_BY_BANK[POTS.NEW_BANK], (POTS.NEW_START_PC, POTS.NEW_END_PC)
        )


class WallProfileParityTests(unittest.TestCase):
    """Q-OOS-08 + Beta-2 coverage across all 10 wall profiles, generated ASM, and kit audit."""

    def test_all_seven_profiles_valid_and_generated_asm_in_sync(self) -> None:
        profiles, groups, _, room_to_profile = WALL_GEN.load_config()
        kits = WALL_GEN.load_kits()
        bound = WALL_GEN.bind_kits(profiles, kits)

        baseline_names = {
            "d1_a3052e1d",
            "glacia_frozen_timber",
            "glacia_cave_art17",
            "glacia_cave_b2_red",
            "abyss_gbc_ee_p5",
            "abyss_gbc_ee_p3",
            "abyss_gbc_ec_p5",
            "abyss_gbc_ec_p3",
            "d6_goron_timber",
            "d6_goron_faceted",
            "d2_tail_palace",
            "d4_zora_dark",
            "d8_aether_sandstone",
            "d3_kalyxo_castle",
            "hos_timber_a",
            "d8_spire_marble",
            "d3_kalyxo_throne_059",
            "shrine_power_lava",
            "kalyxo_regional_caves",
            "kalyxo_regional_caves_p02",
            "kalyxo_regional_caves_p0e",
        }
        actual_names = [p["name"] for p in profiles]
        self.assertEqual(len(actual_names), len(set(actual_names)), "duplicate profile names")
        self.assertTrue(
            baseline_names <= set(actual_names),
            f"missing baseline profiles: {sorted(baseline_names - set(actual_names))}",
        )
        self.assertGreaterEqual(len(profiles), len(baseline_names))
        self.assertEqual([p["id"] for p in profiles], list(range(1, len(profiles) + 1)))

        for p in profiles:
            wpath = ROOT / "Dungeons" / "Data" / "wall_profiles" / p["words"]
            self.assertTrue(wpath.is_file(), wpath)
            doc = json.loads(wpath.read_text(encoding="utf-8"))
            self.assertIn(doc["profile"], {p["name"], p["words"].removesuffix(".words.json")})
            if doc["classes"]:
                for key, words in doc["classes"].items():
                    cid = int(key, 16)
                    self.assertIn(cid, WALL_GEN.CLASSES, f"{p['name']} unexpected class {key}")
                    self.assertEqual(len(words), WALL_GEN.span_words(cid), f"{p['name']}:{key}")
                    for raw_word in words:
                        val = WALL_GEN.hx(raw_word)
                        self.assertIsNotNone(val)
                        self.assertTrue(0 <= val <= 0xFFFF)
            else:
                # Non-kit profiles cannot be empty; empty classes are only valid when a kit is bound.
                self.assertIn(p["name"], bound, f"non-kit profile {p['name']} has empty classes")

        baseline_bound = {
            "d1_a3052e1d",
            "glacia_frozen_timber",
            "glacia_cave_art17",
            "glacia_cave_b2_red",
            "d6_goron_timber",
            "d6_goron_faceted",
            "d2_tail_palace",
            "d4_zora_dark",
            "d8_aether_sandstone",
            "hos_timber_a",
            "d8_spire_marble",
            "d3_kalyxo_throne_059",
            "shrine_power_lava",
            "kalyxo_regional_caves",
            "kalyxo_regional_caves_p02",
            "kalyxo_regional_caves_p0e",
        }
        expected_bound = {p["name"] for p in profiles if "kit" in p}
        self.assertEqual(set(bound.keys()), expected_bound)
        self.assertTrue(
            baseline_bound <= set(bound.keys()),
            f"missing baseline bound kits: {sorted(baseline_bound - set(bound.keys()))}",
        )
        # One Light World group plus one world='abyss' group per room (shared Kalyxo/Abyss rooms).
        seen_keys: set[tuple[int, str | None]] = set()
        seen_rooms: set[int] = set()
        for g in groups:
            for r in g["rooms"]:
                key = (int(r, 16), g.get("world"))
                self.assertNotIn(key, seen_keys)
                seen_keys.add(key)
                seen_rooms.add(key[0])
        self.assertEqual(seen_rooms, set(room_to_profile.keys()))
        abyss_pairs = WALL_GEN.load_abyss_only_rooms(profiles, groups)
        self.assertGreater(len(abyss_pairs), 0)

        # Generated ASM and kit streams must match repo files byte-for-byte (0 drift)
        self.assertEqual(
            WALL_GEN.render(),
            (ROOT / "Dungeons" / "Data" / "wall_profiles" / "wall_profiles.asm").read_text(encoding="utf-8"),
        )
        self.assertEqual(
            WALL_GEN.render_kits(),
            (ROOT / "Dungeons" / "Data" / "kits" / "kits.asm").read_text(encoding="utf-8"),
        )
        for path, data in WALL_GEN.kit_streams().items():
            self.assertEqual(path.read_bytes(), data, f"drifted kit stream: {path}")

    def test_audit_wall_kit_combos_zero_errors_and_documented_glacia_parity(self) -> None:
        result = WALL_AUDIT.audit_kits(rom_bytes=None)
        self.assertEqual(result["errors"], 0, result["findings"])
        warnings = [f for f in result["findings"] if f["severity"] == "warning"]
        self.assertEqual(warnings, [], warnings)


if __name__ == "__main__":
    unittest.main()
