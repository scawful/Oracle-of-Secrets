#!/usr/bin/env python3
"""Compiled 65816 CPU unit tests for Overworld/courage_crossing.asm.

The Courage boardwalk (cols 32..33) crosses an east-west trail (rows 26..27).
Covers:
  1. Level from Link's foot centre: deck-only cells -> upper, trail-only -> lower,
     crossing cells keep the previous level.
  2. Collision filter: upper walls at cols 31/34 rows 25..28, lower caps at
     rows 25/28 cols 32..33; everything else passes the tile type through.
  3. Deck redraw: lower -> 6 deck cells re-queued with BG priority ($2000),
     upper -> re-queued plain; Map16 IDs unchanged; $14 = 1; DP preserved.
  4. No redraw while the drawn state matches, except the 64-frame refresh;
     no redraw and state forgotten while the crossing is off screen.
  5. CourageGate_FrameTick runs the crossing tick before its solved fast-exit.
"""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))
from _lakesnes_cache import Cpu, find_lakesnes, load_lakesnes_lib  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
GATE_ASM = ROOT / "Overworld" / "courage_island_gate.asm"

STUB_DRAW_MAP16_PERSIST = 0x1BC97C
STATE = 0x7FF3D3
DECK_OFFSETS = [0x0CC0, 0x0CC2, 0x0D40, 0x0D42, 0x0DC0, 0x0DC2]
# Live Map16 IDs on the crossing (F58 left column, F5A right column).
DECK_IDS = {off: (0x0F58 if off & 2 == 0 else 0x0F5A) for off in DECK_OFFSETS}
CAM_ON = (0x0D80, 0x0900)   # camera with the crossing in view
CAM_OFF = (0x0EC0, 0x0840)  # forecourt camera, crossing out of view


def snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def tile_word(tile_id: int, quad: int) -> int:
    """Fake Map16 quadrant word the stub queues (no priority bit)."""
    return ((tile_id * 4 + quad) & 0x03FF) | 0x0C00


def feet(col: int, row: int) -> tuple[int, int]:
    """Link $22/$20 that put the foot centre ($22+8, $20+16) mid-cell."""
    return 0x0C00 + col * 16 + 8 - 8, 0x0800 + row * 16 + 8 - 16


class CpuHarness:
    def __init__(self, lib: C.CDLL, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.persist_calls: list[tuple[int, int]] = []
        self.bad_writes: list[tuple[int, int]] = []
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self._read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self._write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self._ptr = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self._ptr.contents

    def close(self) -> None:
        if self._ptr:
            self.lib.cpu_free(self._ptr)
            self._ptr = None

    @staticmethod
    def _ram_offset(addr: int) -> int | None:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def _read(self, addr: int) -> int:
        off = self._ram_offset(addr)
        if off is not None:
            return self.ram[off]
        if addr & 0x8000:
            pc = snes_to_pc(addr)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def _write(self, addr: int, val: int) -> None:
        off = self._ram_offset(addr)
        if off is None:
            self.bad_writes.append((addr, val))
            return
        self.ram[off] = val & 0xFF

    def get(self, addr: int) -> int:
        return self._read(addr)

    def get16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def put(self, addr: int, val: int) -> None:
        self._write(addr, val)

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def _stub_persist(self) -> None:
        # Mirror $1BC97C: store the Map16 ID, queue one 16-byte stripe entry
        # with the tile's four quadrant words, clobber DP $00/$02/$0C.
        c = self.cpu
        tile_id = c.a & 0xFFFF
        off = c.x & 0xFFFF
        self.persist_calls.append((off, tile_id))
        self.put16(0x7E2000 + off, tile_id)
        y = self.get16(0x1000)
        for slot, quad in ((0x1006, 0), (0x1008, 1), (0x100E, 2), (0x1010, 3)):
            self.put16(slot + y, tile_word(tile_id, quad))
        self.put16(0x1012 + y, 0xFFFF)
        self.put16(0x1000, y + 0x10)
        self.put16(0x00, 0xDEAD)
        self.put16(0x02, 0xBEEF)
        self.put16(0x0C, 0xCAFE)

    def call(self, label: str, *, db: int, dp: int = 0, a: int = 0, x: int = 0, y: int = 0,
             mf: bool, xf: bool, keep_regs: bool = True, max_steps: int = 6000) -> None:
        c = self.cpu
        for f in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped", "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(c, f, False)
        c.mf, c.xf = mf, xf
        c.a, c.x, c.y = a, x, y
        c.db, c.dp, c.sp = db, dp, 0x01FF
        sp0 = c.sp
        sentinel_bank, sentinel_pc = 0x07, 0x7000
        self.put(sp0, sentinel_bank)
        self.put(sp0 - 1, (sentinel_pc - 1) >> 8)
        self.put(sp0 - 2, (sentinel_pc - 1) & 0xFF)
        c.sp = sp0 - 3
        target = self.labels[label] | 0x800000
        c.k = (target >> 16) & 0xFF
        c.pc = target & 0xFFFF
        for _ in range(max_steps):
            pc24 = ((c.k & 0x7F) << 16) | c.pc
            if pc24 == ((sentinel_bank << 16) | sentinel_pc):
                assert c.sp == sp0, f"SP drift: {c.sp:#x} != {sp0:#x}"
                assert not self.bad_writes, f"Unexpected non-WRAM writes: {self.bad_writes}"
                assert (c.db, c.dp) == (db, dp), "DBR/DP not preserved"
                assert (c.mf, c.xf) == (mf, xf), "M/X width flags not preserved"
                if keep_regs:
                    assert c.a == a, f"A clobbered: {c.a:#x} != {a:#x}"
                    m = 0xFF if xf else 0xFFFF
                    assert c.x == x & m and c.y == y & m, "X/Y clobbered"
                return
            if pc24 == STUB_DRAW_MAP16_PERSIST:
                self._stub_persist()
            self.lib.cpu_runOpcode(self._ptr)
        raise AssertionError(f"Instruction limit reached at ${c.k:02X}:{c.pc:04X}")


class CourageCrossingTests(unittest.TestCase):
    tmpdir: tempfile.TemporaryDirectory[str]
    lib: C.CDLL
    rom: bytes
    labels: dict[str, int]

    @classmethod
    def setUpClass(cls) -> None:
        asar = shutil.which("asar")
        lakesnes = find_lakesnes(root=ROOT)
        if not (asar and lakesnes):
            raise unittest.SkipTest("asar and lakesnes required")
        lib = load_lakesnes_lib(lakesnes=lakesnes, root=ROOT, cpu_cls=Cpu)
        assert lib is not None
        cls.lib = lib
        cls.tmpdir = tempfile.TemporaryDirectory(prefix="oos-courage-crossing-")
        tmp = Path(cls.tmpdir.name)
        rom_path, asm_path, sym_path = tmp / "fixture.sfc", tmp / "main.asm", tmp / "main.sym"
        rom_path.write_bytes(b"\x00" * 0x400000)
        asm_path.write_text(
            f"""lorom
LyraCurrentTailFlags = $7EF4C0
Goron_RollState = $7ECF03
Goron_RollDir = $7ECF05
Overworld_DrawMap16_Persist = ${STUB_DRAW_MAP16_PERSIST:06X}
org ${STUB_DRAW_MAP16_PERSIST:06X}
  RTL
incsrc "{GATE_ASM}"
""",
            encoding="utf-8",
        )
        proc = subprocess.run(
            [asar, "--no-title-check", "--fix-checksum=off", f"-I{ROOT}", "--symbols=wla",
             f"--symbols-path={sym_path}", str(asm_path), str(rom_path)],
            cwd=str(ROOT), capture_output=True, text=True,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        cls.rom = rom_path.read_bytes()
        cls.labels = {
            m.group(3): (int(m.group(1), 16) << 16) | int(m.group(2), 16)
            for m in re.finditer(r"(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", sym_path.read_text())
        }

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "tmpdir"):
            cls.tmpdir.cleanup()

    def setUp(self) -> None:
        self.h = CpuHarness(self.lib, self.rom, self.labels)
        for off, tile in DECK_IDS.items():
            self.h.put16(0x7E2000 + off, tile)
        self.h.put(0x1A, 0x01)
        self.set_camera(*CAM_ON)

    def tearDown(self) -> None:
        self.h.close()

    # -- helpers ---------------------------------------------------------
    def set_camera(self, x: int, y: int) -> None:
        self.h.put16(0xE2, x)
        self.h.put16(0xE8, y)

    def place(self, col: int, row: int) -> None:
        x, y = feet(col, row)
        self.h.put16(0x22, x)
        self.h.put16(0x20, y)

    def tick(self) -> None:
        self.h.put16(0x1000, 0)
        self.h.put(0x14, 0)
        self.h.call("CourageCrossing_Tick", db=0x00, mf=False, xf=False, keep_regs=False)

    def level(self) -> int:
        return self.h.get(STATE) & 1

    def probe(self, col: int, row: int, sub_x: int = 4, sub_y: int = 4, tile_type: int = 0x00) -> int:
        x = 0x0C00 + col * 16 + sub_x
        y = 0x0800 + row * 16 + sub_y
        self.h.put16(0x00, y)
        self.h.put16(0x02, x >> 3)
        self.h.put16(0x06, 0x1234)
        self.h.call("CourageCrossing_FilterTileType", db=0x07, a=tile_type, mf=True, xf=True,
                    keep_regs=False)
        self.assertEqual((self.h.get16(0x00), self.h.get16(0x02), self.h.get16(0x06)),
                         (y, x >> 3, 0x1234), "probe DP must be preserved")
        return self.h.cpu.a & 0xFF

    def queued_words(self) -> list[int]:
        words = []
        for i in range(len(self.h.persist_calls)):
            base = i * 0x10
            words += [self.h.get16(slot + base) for slot in (0x1006, 0x1008, 0x100E, 0x1010)]
        return words

    # -- 1. level --------------------------------------------------------
    def test_level_follows_deck_and_trail_and_keeps_on_crossing(self) -> None:
        self.place(32, 24)
        self.tick()
        self.assertEqual(self.level(), 0, "deck north of the crossing is upper")
        self.place(33, 26)
        self.tick()
        self.assertEqual(self.level(), 0, "crossing keeps upper")
        self.place(28, 26)
        self.tick()
        self.assertEqual(self.level(), 1, "west trail is lower")
        self.place(32, 27)
        self.tick()
        self.assertEqual(self.level(), 1, "crossing keeps lower")
        self.place(37, 27)
        self.tick()
        self.assertEqual(self.level(), 1, "east trail is lower")
        self.place(33, 29)
        self.tick()
        self.assertEqual(self.level(), 0, "deck south of the crossing is upper")
        self.place(20, 26)
        self.h.put(STATE, 0x01)
        self.tick()
        self.assertEqual(self.level(), 1, "outside the zone keeps the level")

    # -- 2. walls --------------------------------------------------------
    def test_upper_walls_beside_deck_only(self) -> None:
        self.h.put(STATE, 0x00)
        for row in (25, 26, 27, 28):
            for col in (31, 34):
                for sub_x in (2, 12):
                    self.assertEqual(self.probe(col, row, sub_x=sub_x), 0x02, f"upper wall ({col},{row})")
            for col in (32, 33):
                self.assertEqual(self.probe(col, row, tile_type=0x00), 0x00, f"deck open ({col},{row})")
        self.assertEqual(self.probe(30, 26, tile_type=0x00), 0x00)
        self.assertEqual(self.probe(35, 26, tile_type=0x00), 0x00)
        self.assertEqual(self.probe(31, 24, sub_x=12, tile_type=0x00), 0x00, "grass strip above stays")
        self.assertEqual(self.probe(31, 29, sub_x=12, tile_type=0x00), 0x00, "grass strip below stays")

    def test_lower_caps_above_and_below_crossing_only(self) -> None:
        self.h.put(STATE, 0x01)
        for col in (32, 33):
            for sub_y in (0, 15):
                self.assertEqual(self.probe(col, 25, sub_y=sub_y), 0x02, f"cap ({col},25)")
                self.assertEqual(self.probe(col, 28, sub_y=sub_y), 0x02, f"cap ({col},28)")
            self.assertEqual(self.probe(col, 26), 0x00, "crossing open under the deck")
            self.assertEqual(self.probe(col, 27), 0x00)
        for col in (31, 34):
            for row in (25, 26, 27, 28):
                self.assertEqual(self.probe(col, row, tile_type=0x00), 0x00, f"trail open ({col},{row})")

    def test_filter_passes_other_types_and_cells_through(self) -> None:
        self.h.put(STATE, 0x01)
        self.assertEqual(self.probe(31, 26, tile_type=0x09), 0x09)
        self.assertEqual(self.probe(32, 24, tile_type=0x0B), 0x0B)
        self.assertEqual(self.probe(32, 29, tile_type=0x0B), 0x0B)
        self.assertEqual(self.probe(30, 25, tile_type=0x02), 0x02)
        self.assertEqual(self.probe(35, 28, tile_type=0x00), 0x00)
        self.h.put(STATE, 0x00)
        self.assertEqual(self.probe(30, 26, tile_type=0x08), 0x08)
        self.assertEqual(self.probe(35, 27, tile_type=0x08), 0x08)

    # -- 3. drawing ------------------------------------------------------
    def test_lower_redraws_deck_above_link(self) -> None:
        self.place(28, 26)
        self.h.put16(0x00, 0x1111)
        self.h.put16(0x02, 0x2222)
        self.h.put16(0x0C, 0x3333)
        self.tick()
        self.assertEqual(self.h.persist_calls, [(off, DECK_IDS[off]) for off in reversed(DECK_OFFSETS)])
        for off, tile in DECK_IDS.items():
            self.assertEqual(self.h.get16(0x7E2000 + off), tile, "Map16 IDs never change")
        for word in self.queued_words():
            self.assertEqual(word & 0x2000, 0x2000, f"priority bit missing in {word:#06x}")
        self.assertEqual(self.h.get(0x14), 1)
        self.assertEqual(self.h.get(STATE), 0xC1)
        self.assertEqual((self.h.get16(0x00), self.h.get16(0x02), self.h.get16(0x0C)), (0x1111, 0x2222, 0x3333))

    def test_upper_redraws_deck_plain_after_lower(self) -> None:
        self.place(28, 26)
        self.tick()
        self.h.persist_calls.clear()
        self.place(32, 24)
        self.tick()
        self.assertEqual(len(self.h.persist_calls), 6)
        for word in self.queued_words():
            self.assertEqual(word & 0x2000, 0, f"plain deck expected, got {word:#06x}")
        self.assertEqual(self.h.get(STATE), 0x80)

    # -- 4. steady state, refresh, off screen -----------------------------
    def test_no_redraw_when_state_matches_except_refresh(self) -> None:
        self.place(28, 26)
        self.tick()
        self.h.persist_calls.clear()
        self.place(32, 26)
        self.tick()
        self.assertEqual(self.h.persist_calls, [])
        self.assertEqual(self.h.get(0x14), 0)
        self.h.put(0x1A, 0x40)
        self.tick()
        self.assertEqual(len(self.h.persist_calls), 6, "64-frame refresh")
        self.assertEqual(self.h.get(STATE), 0xC1)

    def test_offscreen_forgets_drawn_state_and_never_draws(self) -> None:
        self.place(28, 26)
        self.tick()
        self.h.persist_calls.clear()
        self.set_camera(*CAM_OFF)
        self.h.put(0x1A, 0x40)
        self.tick()
        self.assertEqual(self.h.persist_calls, [])
        self.assertEqual(self.h.get(0x14), 0)
        self.assertEqual(self.h.get(STATE), 0x01, "level kept, drawn state forgotten")
        self.set_camera(*CAM_ON)
        self.h.put(0x1A, 0x01)
        self.tick()
        self.assertEqual(len(self.h.persist_calls), 6, "redraw on coming back into view")

    # -- 5. gate wiring --------------------------------------------------
    def test_gate_tick_runs_crossing_even_after_gate_solved(self) -> None:
        h = self.h
        h.put(0x10, 0x09)
        h.put16(0x040A, 0x00A6)
        h.put(0x7EF4C6, 0x20)  # gate solved: gate itself fast-exits
        self.place(28, 26)
        h.put16(0x1000, 0)
        h.call("CourageGate_FrameTick", db=0x07, a=0x1234, x=0x5678, y=0x9ABC, mf=True, xf=True)
        self.assertEqual(len(h.persist_calls), 6)
        self.assertEqual(h.get(STATE), 0xC1)
        self.assertEqual(h.get(0x14), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
