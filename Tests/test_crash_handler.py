#!/usr/bin/env python3
"""Crash handler (Core/crash_handler.asm) and crash record decoder tests.

1. Source contract: record constants in the ASM match Scripts/QA/crash_record.py,
   the record stays inside FREESRAM and clear of every save slot and mirror,
   and the feature flag is registered.
2. Compiled bytes: the real handler assembled with asar into a synthetic LoROM
   image; native COP/BRK vectors point at the bank $00 stubs, which JML to the
   handler; with the flag off no byte changes.
3. Compiled execution (LakeSnes C CPU): BRK and COP from hostile CPU states
   (8-bit M/X, odd D, foreign DBR, SP outside page 1) write a valid record
   that the decoder reads back, and the CPU halts in WAI.
4. Decoder fixtures: no record, valid record, corrupt checksum, short file.
Zero writes to shared Roms/ or .yazeproj.
"""
from __future__ import annotations

import ctypes as C
import io
import json
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "Scripts" / "QA"))
from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402
import crash_record  # noqa: E402

ASM = ROOT / "Core" / "crash_handler.asm"
VANILLA_COP = 0x822C
VANILLA_BRK = 0xFFFF


def lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def asm_constants() -> dict[str, int]:
    out = {}
    for m in re.finditer(r"^(CrashRecord\w*)\s*=\s*\$([0-9A-Fa-f]{6})", ASM.read_text(), re.M):
        out[m.group(1)] = int(m.group(2), 16)
    return out


def find_asar() -> str | None:
    return shutil.which("asar") or shutil.which("z3asm")


def parse_sym(path: Path) -> dict[str, int]:
    labels = {}
    for line in path.read_text(errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m and ":" not in m.group(3):
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


def base_image() -> bytearray:
    image = bytearray(0x400000)
    image[lorom_pc(0x0089C2):lorom_pc(0x0089E0)] = b"\xFF" * 0x1E
    struct.pack_into("<HH", image, lorom_pc(0x00FFE4), VANILLA_COP, VANILLA_BRK)
    return image


def assemble(enabled: int = 1) -> tuple[bytes, dict[str, int]]:
    asar = find_asar()
    if not asar:
        raise unittest.SkipTest("asar not installed")
    with tempfile.TemporaryDirectory(prefix="oos-crash-handler-") as td:
        tmp = Path(td)
        rom, src, sym = tmp / "t.sfc", tmp / "main.asm", tmp / "t.sym"
        rom.write_bytes(base_image())
        src.write_text(f'lorom\n!ENABLE_CRASH_HANDLER = {enabled}\n!DISABLE_MENU = 1\n'
                       f'incsrc "Core/crash_handler.asm"\n')
        res = subprocess.run([asar, "--no-title-check", "-I" + str(ROOT), "--symbols=wla",
                              f"--symbols-path={sym}", str(src), str(rom)],
                             cwd=ROOT, capture_output=True, text=True, errors="replace")
        if res.returncode:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom.read_bytes(), (parse_sym(sym) if sym.exists() else {})


def make_record(**over) -> bytes:
    rec = bytearray(0x40)
    rec[0:4] = b"OOCR"
    rec[4], rec[5] = 1, over.get("cause", 1)
    struct.pack_into("<HHHHHH", rec, 6, over.get("count", 3), 0x1234, 0x5678, 0x9ABC, 0x01ED, 0)
    rec[0x12], rec[0x13] = 0x7E, 0x30
    struct.pack_into("<H", rec, 0x14, over.get("pc", 0x801D))
    rec[0x16] = over.get("pb", 0x2B)
    rec[0x17:0x1A] = bytes([0x07, 0x00, 0x01])
    struct.pack_into("<H", rec, 0x1A, 0x0104)
    rec[0x1C], rec[0x1D] = 0x40, 0x99
    rec[0x1E:0x2E] = bytes(range(16))
    struct.pack_into("<H", rec, 0x3E, crash_record.checksum(bytes(rec)))
    return bytes(rec)


def srm_with(record: bytes | None) -> bytes:
    srm = bytearray(0x2000)
    srm[0x3E5:0x3E7] = b"\xAA\x55"
    if record is not None:
        srm[0x1E00:0x1E40] = record
    return bytes(srm)


class SourceContract(unittest.TestCase):
    def test_constants_match_decoder(self):
        consts = asm_constants()
        self.assertEqual(consts["CrashRecord"], crash_record.RECORD_ADDR)
        self.assertEqual(consts["CrashRecord_End"] - consts["CrashRecord"], crash_record.RECORD_SIZE)
        for name, (offset, _size) in crash_record.FIELDS.items():
            if name == "magic":
                continue
            label = "CrashRecord_" + {"a": "A", "x": "X", "y": "Y", "sp": "SP", "d": "D", "dbr": "DBR",
                                      "p": "P", "pc": "PC", "pb": "PB"}.get(name, name.capitalize())
            self.assertEqual(consts[label] - consts["CrashRecord"], offset, label)
        version = re.search(r"!CrashRecordVersion\s*=\s*\$([0-9A-Fa-f]+)", ASM.read_text())
        self.assertEqual(int(version.group(1), 16), crash_record.VERSION)

    def test_record_inside_freesram_and_clear_of_slots(self):
        ram = (ROOT / "Core" / "ram.asm").read_text()
        free = int(re.search(r"^FREESRAM\s*=\s*\$([0-9A-F]{6})", ram, re.M).group(1), 16)
        sramoff = int(re.search(r"^SRAMOFF\s*=\s*\$([0-9A-F]{6})", ram, re.M).group(1), 16)
        lo, hi = crash_record.RECORD_ADDR, crash_record.RECORD_ADDR + crash_record.RECORD_SIZE
        self.assertGreaterEqual(lo, free)
        self.assertLessEqual(hi, sramoff)
        for base in (0x700000, 0x700500, 0x700A00):
            for slot in (base, base + 0xF00):  # main and mirror, $500 bytes each
                self.assertTrue(hi <= slot or lo >= slot + 0x500, hex(slot))

    def test_flag_registered_default_on(self):
        for path in ("Util/macros.asm", "Config/feature_flags.asm"):
            self.assertRegex((ROOT / path).read_text(), r"(?m)^!ENABLE_CRASH_HANDLER\s*=\s*1\b", path)
        self.assertIn('incsrc "Core/crash_handler.asm"', (ROOT / "Oracle_main.asm").read_text())


class CompiledBytes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rom, cls.labels = assemble(1)

    def word(self, addr):
        return struct.unpack_from("<H", self.rom, lorom_pc(addr))[0]

    def test_vectors_point_at_stubs(self):
        self.assertEqual(self.word(0x00FFE4), 0x89C6)  # native COP
        self.assertEqual(self.word(0x00FFE6), 0x89C2)  # native BRK
        # Emulation vectors untouched.
        self.assertEqual(self.word(0x00FFF4), 0)
        self.assertEqual(self.word(0x00FFFE), 0)

    def test_stubs_jml_to_handler(self):
        for stub, entry in ((0x0089C2, "CrashHandler_BrkEntry"), (0x0089C6, "CrashHandler_CopEntry")):
            raw = self.rom[lorom_pc(stub):lorom_pc(stub) + 4]
            self.assertEqual(raw[0], 0x5C, hex(stub))
            target = raw[1] | raw[2] << 8 | raw[3] << 16
            self.assertEqual(target, self.labels[entry] | 0x800000)
        self.assertEqual(self.labels["CrashHandler_BrkEntry"], 0x6E9C00)
        self.assertTrue(all(b == 0xFF for b in self.rom[lorom_pc(0x0089CA):lorom_pc(0x0089E0)]))

    def test_handler_inside_slice(self):
        self.assertEqual(self.labels["CrashHandler_Bank6EStart"], 0x6E9C00)
        self.assertLessEqual(self.labels["CrashHandler_Bank6EEnd"], 0x6EA000)

    def test_flag_off_changes_nothing(self):
        rom, _ = assemble(0)
        base = bytes(base_image())
        diff = [i for i in range(len(base)) if rom[i] != base[i]]
        # asar refreshes the header checksum ($00FFDC-$00FFDF) on every patch.
        self.assertEqual([i for i in diff if not lorom_pc(0x00FFDC) <= i < lorom_pc(0x00FFE0)], [])

    def test_built_rom_matches_when_present(self):
        rom_path, sym_path = ROOT / "Roms" / "oos168x.sfc", ROOT / "Roms" / "oos168x.sym"
        if not rom_path.exists() or not sym_path.exists():
            self.skipTest("no built Roms/oos168x.sfc")
        labels = parse_sym(sym_path)
        entry = labels.get("Oracle_CrashHandler_BrkEntry")
        if entry is None:
            self.skipTest("built ROM predates the crash handler or has it disabled")
        rom = rom_path.read_bytes()
        self.assertEqual(struct.unpack_from("<HH", rom, lorom_pc(0x00FFE4)), (0x89C6, 0x89C2))
        self.assertEqual(rom[lorom_pc(0x0089C2):lorom_pc(0x0089C6)],
                         bytes([0x5C]) + (entry | 0x800000).to_bytes(3, "little"))


class Harness:
    """LakeSnes CPU over a LoROM image with WRAM, 8 KiB SRAM and logged PPU writes."""

    def __init__(self, lib, rom: bytes):
        self.lib, self.rom = lib, rom
        self.wram, self.sram = bytearray(0x20000), bytearray(0x2000)
        self.io: list[tuple[int, int]] = []
        self._r = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._w = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._i = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._r, self._w, self._i)
        self.cpu = self.p.contents

    def _map(self, a):
        bank, lo = (a >> 16) & 0xFF, a & 0xFFFF
        if bank in (0x7E, 0x7F):
            return self.wram, a - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return self.wram, lo
        if 0x70 <= bank <= 0x7D and lo < 0x8000:
            return self.sram, lo & 0x1FFF
        return None, None

    def read(self, a):
        mem, off = self._map(a)
        if mem is not None:
            return mem[off]
        if a & 0x8000:
            pc = lorom_pc(a)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, a, v):
        mem, off = self._map(a)
        if mem is not None:
            mem[off] = v & 0xFF
        elif 0x2100 <= (a & 0xFFFF) <= 0x43FF and (a >> 16) & 0x7F < 0x40:
            self.io.append((a & 0xFFFF, v & 0xFF))

    def crash(self, code: bytes, *, mf, xf, dp, db, sp, a=0, x=0, y=0, steps=40000):
        self.wram[0x18000:0x18000 + len(code)] = code
        c = self.cpu
        c.a, c.x, c.y, c.sp, c.dp, c.db = a, x, y, sp, dp, db
        c.mf, c.xf, c.e = mf, xf, False
        for flag in ("c", "z", "v", "n", "i", "d", "waiting", "stopped"):
            setattr(c, flag, False)
        c.k, c.pc = 0x7F, 0x8000
        for _ in range(steps):
            if c.waiting:
                return
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"handler did not reach WAI; at {c.k:02X}:{c.pc:04X}")


class CompiledExecution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=True)
        if cls.lib is None:
            raise unittest.SkipTest("LakeSnes CPU core unavailable")
        cls.rom, cls.labels = assemble(1)

    def test_brk_from_hostile_state_then_cop_counts(self):
        h = Harness(self.lib, self.rom)
        h.wram[0x10], h.wram[0x11], h.wram[0x1A], h.wram[0x1B] = 0x07, 0x02, 0x5D, 0x01
        h.wram[0xA0], h.wram[0xA1], h.wram[0x8A] = 0x04, 0x01, 0x43
        h.sram[0x1E00:0x1E40] = bytes(range(0x40))  # power-on garbage
        sp = 0x1F80  # outside page 1, below the WRAM mirror end
        h.wram[sp + 1:sp + 1 + 0x20] = bytes(range(0xA0, 0xC0))
        # 8-bit M/X, D=$1234, DBR=$55: LDA #$AB : BRK #$00
        h.crash(bytes([0xA9, 0xAB, 0x00, 0x00]), mf=True, xf=True, dp=0x1234, db=0x55, sp=sp,
                a=0x77AB, x=0x12, y=0x34)
        rec = crash_record.decode(bytes(h.sram))
        self.assertEqual(rec["status"], "valid", rec)
        self.assertEqual((rec["cause"], rec["count"]), ("BRK", 1))
        self.assertEqual(rec["crash_address"], "$7F:8002")
        self.assertEqual(rec["registers"], {"a": "$77AB", "x": "$0012", "y": "$0034",
                                            "sp": f"${sp - 4:04X}", "d": "$1234"})
        self.assertEqual((rec["dbr"], rec["p"]), ("$55", "$B0"))  # N M X
        self.assertEqual((rec["module"], rec["submodule"], rec["indoor"], rec["room"], rec["area"], rec["frame"]),
                         ("$07", "$02", 1, "$0104", "$43", 0x5D))
        # 16 bytes above the 4-byte frame: SP+5 = old SP+1
        self.assertEqual(rec["stack"], bytes(range(0xA0, 0xB0)).hex(" "))
        self.assertEqual(h.sram[:0x1E00], bytes(0x1E00), "handler wrote outside the record")
        self.assertEqual(h.sram[0x1E40:], bytes(0x1C0))
        regs = dict(h.io)
        self.assertEqual(h.io[0], (0x4200, 0x00))
        self.assertEqual(regs[0x2100], 0x0F)  # screen on at the end
        self.assertTrue(h.cpu.i)

        # Second crash: COP from 16-bit mode, SP in page 1; the counter increments.
        h2 = Harness(self.lib, self.rom)
        h2.sram[:] = h.sram
        h2.crash(bytes([0x02, 0x00]), mf=False, xf=False, dp=0, db=0x7E, sp=0x01F0, a=0xBEEF)
        rec2 = crash_record.decode(bytes(h2.sram))
        self.assertEqual((rec2["status"], rec2["cause"], rec2["count"]), ("valid", "COP", 2))
        self.assertEqual(rec2["registers"]["a"], "$BEEF")

    def test_counter_saturates(self):
        h = Harness(self.lib, self.rom)
        h.sram[0x1E00:0x1E40] = make_record(count=0xFFFF)
        h.crash(bytes([0x00, 0x00]), mf=True, xf=True, dp=0, db=0, sp=0x01FF)
        self.assertEqual(crash_record.decode(bytes(h.sram))["count"], 0xFFFF)


class DecoderFixtures(unittest.TestCase):
    def run_cli(self, srm: bytes, *args):
        with tempfile.NamedTemporaryFile(suffix=".srm") as f:
            f.write(srm)
            f.flush()
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                rc = crash_record.main([f.name, *args])
            return rc, out.getvalue(), err.getvalue()

    def test_no_record(self):
        rc, out, _ = self.run_cli(srm_with(None))
        self.assertEqual((rc, out.strip()), (0, "no crash record (no OOCR magic at $701E00)"))
        rc, out, _ = self.run_cli(srm_with(None), "--json")
        self.assertEqual((rc, json.loads(out)["status"]), (0, "none"))

    def test_valid_record_json(self):
        rc, out, _ = self.run_cli(srm_with(make_record(cause=2, pb=0x2B, pc=0x8123)), "--json")
        data = json.loads(out)
        self.assertEqual(rc, 0)
        self.assertEqual((data["status"], data["cause"], data["count"]), ("valid", "COP", 3))
        self.assertEqual((data["crash_address"], data["return_address"]), ("$2B:8121", "$2B:8123"))
        self.assertEqual((data["room"], data["area"], data["module"]), ("$0104", "$40", "$07"))
        rc, out, _ = self.run_cli(srm_with(make_record()))
        self.assertIn("BRK at $2B:801B", out)

    def test_corrupt_checksum(self):
        rec = bytearray(make_record())
        rec[0x08] ^= 0xFF
        rc, out, _ = self.run_cli(srm_with(bytes(rec)), "--json")
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out)["status"], "corrupt")

    def test_short_file(self):
        rc, _, err = self.run_cli(b"\x00" * 0x100)
        self.assertEqual(rc, 2)
        self.assertIn("record at file offset 0x1E00", err)


if __name__ == "__main__":
    unittest.main()
