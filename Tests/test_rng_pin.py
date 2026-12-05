"""Test-only RNG seed pin (Core/rng_pin.asm, !ENABLE_RNG_PIN).

Assembles the real source into a synthetic LoROM carrying vanilla
GetRandomInt bytes and checks:
1. Flag off: zero byte change (tester/shipping builds unaffected).
2. Flag on: only LDA.w $213C at $0DBA74 becomes LDA.w $0FA1 (same size).
3. The preimage asserts refuse a moved routine.
4. Executing the pinned routine on the LakeSnes CPU is a pure function of
   (seed, frame counter, carry): the H-counter no longer matters.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VANILLA = bytes.fromhex("AD3721AD3C21651A6DA10F8DA10F6B")  # $0DBA71 GetRandomInt
ENTRY = 0x0DBA71


def lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def assemble(enabled: int, image: bytes | None = None) -> tuple[int, bytes, str]:
    asar = shutil.which("asar") or shutil.which("z3asm")
    if not asar:
        raise unittest.SkipTest("asar not installed")
    if image is None:
        buf = bytearray(0x100000)
        buf[lorom_pc(ENTRY):lorom_pc(ENTRY) + len(VANILLA)] = VANILLA
        image = bytes(buf)
    with tempfile.TemporaryDirectory(prefix="oos-rng-pin-") as td:
        tmp = Path(td)
        rom, src = tmp / "t.sfc", tmp / "main.asm"
        rom.write_bytes(image)
        src.write_text(f'lorom\n!ENABLE_RNG_PIN = {enabled}\nincsrc "Core/rng_pin.asm"\n')
        res = subprocess.run([asar, "--no-title-check", "-I" + str(ROOT), str(src), str(rom)],
                             cwd=ROOT, capture_output=True, text=True, errors="replace")
        return res.returncode, rom.read_bytes(), res.stdout + res.stderr


def normalized(rom: bytes) -> bytes:
    """Asar pads to a power of two and writes the header checksum; ignore both."""
    out = bytearray(rom[:0x100000])
    out[0x7FDC:0x7FE0] = b"\x00" * 4
    return bytes(out)


def base() -> bytes:
    buf = bytearray(0x100000)
    buf[lorom_pc(ENTRY):lorom_pc(ENTRY) + len(VANILLA)] = VANILLA
    return bytes(buf)


class RngPinBytes(unittest.TestCase):
    def test_flag_off_changes_nothing(self):
        rc, out, log = assemble(0)
        self.assertEqual(rc, 0, log)
        self.assertEqual(normalized(out), base())

    def test_flag_on_patches_only_the_h_counter_read(self):
        rc, out, log = assemble(1)
        self.assertEqual(rc, 0, log)
        diff = [i for i, (a, b) in enumerate(zip(base(), normalized(out))) if a != b]
        at = lorom_pc(0x0DBA74)
        self.assertEqual(diff, [at + 1, at + 2])  # opcode $AD stays
        self.assertEqual(out[at:at + 3], bytes.fromhex("ADA10F"))

    def test_moved_routine_is_refused(self):
        moved = bytearray(base())
        moved[lorom_pc(0x0DBA74):lorom_pc(0x0DBA74) + 3] = b"\xEA\xEA\xEA"
        rc, _, log = assemble(1, bytes(moved))
        self.assertNotEqual(rc, 0)
        self.assertIn("H-counter read", log)


def _simulate(code: bytes, seed: int, frame: int, carry: int, hcounter: int) -> int:
    """Minimal 8-bit 65816 model of the 15-byte routine (LDA abs/ADC dp/ADC abs/STA abs)."""
    mem = {0x2137: 0, 0x213C: hcounter, 0x0FA1: seed, 0x001A: frame}
    a, c, pc = 0, carry, 0
    while code[pc] != 0x6B:  # RTL
        op = code[pc]
        if op == 0xAD:
            a = mem[code[pc + 1] | code[pc + 2] << 8]; pc += 3
        elif op == 0x65:
            t = a + mem[code[pc + 1]] + c; a, c = t & 0xFF, t >> 8; pc += 2
        elif op == 0x6D:
            t = a + mem[code[pc + 1] | code[pc + 2] << 8] + c; a, c = t & 0xFF, t >> 8; pc += 3
        elif op == 0x8D:
            mem[code[pc + 1] | code[pc + 2] << 8] = a; pc += 3
        else:
            raise AssertionError(f"unexpected opcode {op:#04x}")
    return mem[0x0FA1]


class RngPinSemantics(unittest.TestCase):
    def test_vanilla_depends_on_h_counter(self):
        self.assertNotEqual(_simulate(VANILLA, 0x40, 7, 0, 0x10), _simulate(VANILLA, 0x40, 7, 0, 0x90))

    def test_pinned_ignores_h_counter(self):
        rc, out, log = assemble(1)
        self.assertEqual(rc, 0, log)
        code = out[lorom_pc(ENTRY):lorom_pc(ENTRY) + len(VANILLA)]
        for seed in (0, 0x40, 0xFF):
            for carry in (0, 1):
                vals = {_simulate(code, seed, 0x33, carry, h) for h in (0, 0x55, 0xAA, 0xFF)}
                self.assertEqual(len(vals), 1)
                first = seed + 0x33 + carry  # LDA seed : ADC $1A
                self.assertEqual(vals.pop(), ((first & 0xFF) + seed + (first >> 8)) & 0xFF)

    def test_pinned_sequence_still_varies(self):
        rc, out, _ = assemble(1)
        code = out[lorom_pc(ENTRY):lorom_pc(ENTRY) + len(VANILLA)]
        seed, seen = 0, set()
        for frame in range(256):
            seed = _simulate(code, seed, frame, 0, 0)
            seen.add(seed)
        self.assertGreater(len(seen), 100)


if __name__ == "__main__":
    unittest.main()
