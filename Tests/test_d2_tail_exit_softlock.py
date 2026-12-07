#!/usr/bin/env python3
"""Compiled 65816 regression test for D2 Tail Palace exit softlock fix.

Assembles Overworld/village_bar_exit.asm directly via asar and executes
VillageBar_ExitPrecheck in LakeSnes's 65816 CPU core to verify that exiting
Room $005F (D2 Tail Palace entrance) sets OW $2F overlay bit 5 ($20) in
$7EF2AF before Overworld_LoadOverlay runs, while leaving unrelated rooms
untouched and preserving the $02E4BD hook ABI (M=16, X=8, DB=$02, N/Z/C).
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

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))
from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402


def _find_lakesnes() -> Path:
    for cand in (
        ROOT.parent / "LakeSnes",
        Path("/Users/scawful/src/hobby/LakeSnes"),
    ):
        if (cand / "snes" / "cpu.c").is_file():
            return cand
    raise FileNotFoundError("LakeSnes checkout not found")


def _find_asar() -> Path:
    for cand in (
        shutil.which("asar"),
        "/opt/homebrew/bin/asar",
        "/usr/local/bin/asar",
    ):
        if cand and Path(cand).is_file():
            return Path(cand)
    raise FileNotFoundError("asar binary not found")


class _ExitPrecheckFixture:
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.bad_writes: list[tuple[int, int]] = []
        self._r_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._w_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._i_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._r_cb, self._w_cb, self._i_cb)
        self.cpu = self.p.contents

    def close(self) -> None:
        self.lib.cpu_free(self.p)

    @staticmethod
    def _ram_off(addr: int) -> int | None:
        bank = addr >> 16
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, addr: int) -> int:
        off = self._ram_off(addr)
        if off is not None:
            return self.ram[off]
        if addr & 0x8000:
            pc = ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, addr: int, val: int) -> None:
        off = self._ram_off(addr)
        if off is None:
            self.bad_writes.append((addr, val))
            return
        self.ram[off] = val & 0xFF

    def get(self, addr: int) -> int:
        return self.read(addr)

    def put(self, addr: int, val: int) -> None:
        self.write(addr, val & 0xFF)

    def word(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def call_precheck(self, room: int) -> None:
        self.word(0x00A0, room)
        cpu = self.cpu
        for flag in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped",
                     "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(cpu, flag, False)
        cpu.mf = False  # M=16
        cpu.xf = True   # X=8
        cpu.dp = 0
        cpu.sp = 0x1FF
        cpu.a = cpu.x = cpu.y = 0
        cpu.db = 0x02
        target = self.labels["VillageBar_ExitPrecheck"]
        cpu.k = target >> 16
        cpu.pc = target & 0xFFFF
        sp = cpu.sp
        # Push synthetic return address $02:7000 (RTL adds +1 to pushed PC $6FFF)
        self.put(sp, 0x02)
        self.put(sp - 1, 0x6F)
        self.put(sp - 2, 0xFF)
        cpu.sp -= 3
        for _ in range(5000):
            if ((cpu.k << 16) | cpu.pc) == 0x027000:
                if self.bad_writes:
                    raise AssertionError(f"unexpected non-WRAM writes: {self.bad_writes}")
                if cpu.sp != sp:
                    raise AssertionError(f"stack imbalance: {cpu.sp:#x} != {sp:#x}")
                return
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError("VillageBar_ExitPrecheck did not RTL within 5000 opcodes")


class TestD2TailExitSoftlock(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="d2-tail-exit-cpu-")
        tmp = Path(cls._tmp.name)
        rom_path = tmp / "test.sfc"
        sym_path = tmp / "test.sym"
        main_asm = tmp / "main.asm"
        rom_path.write_bytes(bytearray(0x400000))
        main_asm.write_text(
            "lorom\n"
            "org $348000\n"
            f'incsrc "{ROOT / "Overworld" / "village_bar_exit.asm"}"\n',
            encoding="utf-8",
        )
        res = subprocess.run(
            [str(_find_asar()), "--no-title-check", "--symbols=wla", f"--symbols-path={sym_path}", str(main_asm), str(rom_path)],
            capture_output=True,
            text=True,
            errors="replace",
        )
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        cls.rom = rom_path.read_bytes()
        cls.labels = {
            m[3]: int(m[1] + m[2], 16)
            for m in re.finditer(r"(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4}) (\S+)$", sym_path.read_text())
        }
        cls.lib = load_lakesnes_lib(lakesnes=_find_lakesnes(), cpu_cls=Cpu)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_room_005f_sets_ow2f_overlay_bit_and_preserves_abi(self) -> None:
        f = _ExitPrecheckFixture(self.lib, self.rom, self.labels)
        try:
            f.put(0x7EF2AF, 0x00)
            f.call_precheck(0x005F)
            self.assertEqual(f.get(0x7EF2AF), 0x20)
            self.assertEqual(f.cpu.db, 0x02)
            self.assertFalse(f.cpu.mf)
            self.assertTrue(f.cpu.xf)
            self.assertFalse(f.cpu.z)
            self.assertFalse(f.cpu.c)  # $005F < $0104

            # Preserves pre-existing bits in $7EF2AF
            f.put(0x7EF2AF, 0x45)
            f.call_precheck(0x005F)
            self.assertEqual(f.get(0x7EF2AF), 0x65)
        finally:
            f.close()

    def test_unrelated_rooms_do_not_mutate_ow2f_overlay_bit(self) -> None:
        f = _ExitPrecheckFixture(self.lib, self.rom, self.labels)
        try:
            for room, exp_z, exp_c in ((0x0028, False, False), (0x0104, True, True), (0x0106, False, True)):
                f.put(0x7EF2AF, 0x00)
                f.call_precheck(room)
                self.assertEqual(f.get(0x7EF2AF), 0x00, f"room=0x{room:04X}")
                self.assertEqual(f.cpu.db, 0x02)
                self.assertFalse(f.cpu.mf)
                self.assertTrue(f.cpu.xf)
                self.assertEqual(f.cpu.z, exp_z)
                self.assertEqual(f.cpu.c, exp_c)
        finally:
            f.close()


if __name__ == "__main__":
    unittest.main()
