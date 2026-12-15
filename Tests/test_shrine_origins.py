#!/usr/bin/env python3
"""Verification suite for Shrine of Origins ($05 <-> $F7) runtime & staging.

Covers:
  1. Isolated Asar build, Bank $2B byte budget (delta <= 0), Bank $62 low-half
     bounds ($628000..$6297FF), ZScream/org/feature-flag/headroom contracts.
  2. Core/patches.asm dynamic room-ID Shrine big-chest lookup robustness
     (both uncompacted base and compacted room-$05-removed tables, plus fail-
     closed checks for missing or duplicate room records).
  3. 8-directional Minish shrine pot next-frame takeoff, mouth transform, and
     rim-based rearming via LakeSNES executing Bank $07 / $3A / $62 code.
  4. Room $05 <-> $F7 warps, $6C water-gap hops, Caretaker Elder item $1F grant,
     and Moon Pearl bunny-clear + graphics reset/transform hooks.
  5. Scripts/Proposals/stage_shrine_origins.py (--dry-run, --stage-dir, both
     room variants, side-door art compression, collision contract, safety).
"""

from __future__ import annotations

import atexit
import ctypes as C
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
PROPOSALS_DIR = ROOT / "Scripts" / "Proposals"
GENERATE_DIR = ROOT / "Scripts" / "Generate"

for _p in (TESTS_DIR, PROPOSALS_DIR, GENERATE_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from d4_compiled_fight_check import Cpu  # noqa: E402
import stage_shrine_origins as staging  # noqa: E402
import validate_custom_collision_source as vcc  # noqa: E402
import test_oosx_stage_a_expansion as oosx_t  # noqa: E402
from bank_budgets import BANK2B_FREE_FLOOR  # noqa: E402


# Shared WRAM / SRAM addresses (verified in Core/symbols.asm, Core/sram.asm, Core/ram.asm, Masks/all_masks.asm)
GAME_MODE          = 0x0010
SUBMODULE          = 0x0011
INDOORS            = 0x001B
LINK_Y             = 0x0020
LINK_X             = 0x0022
LINK_VEL_Y         = 0x0027
LINK_VEL_X         = 0x0028
LINK_Z             = 0x0029
LINK_DIR           = 0x002F
LINK_LAYER_MODE    = 0x004D
LINK_TIMER_46      = 0x0046
UNK_56             = 0x0056
LINK_STATE         = 0x005D
ROOM_ID_LO         = 0x00A0
ROOM_ID_HI         = 0x00A1
PREV_ROOM_LO       = 0x00A2
QUAD_X_SIDE        = 0x00A9
QUAD_Y_SIDE        = 0x00AA
TILE_PROBE_INDEX   = 0x00BD
ROOM_QUAD_H_STATE  = 0x00E3
ROOM_QUAD_V_STATE  = 0x00E9
JOY1_HELD_DIR      = 0x00F0
JOY1_NEW           = 0x00F6
SFX1_REG           = 0x012E
CURRENT_MASK       = 0x02B2
BUNNY_STATE        = 0x02E0
ITEM_RECEIPT_POS   = 0x02E9
MINISH_PORTAL_TMR  = 0x07EC
MINISH_PORTAL_FRM  = 0x07ED

SRAM_MOON_PEARL    = 0x7EF357
SRAM_GAME_STATE    = 0x7EF3C5
SRAM_SAVED_WORLD   = 0x7EF3CA


def _find_lakesnes() -> Path | None:
    env = os.environ.get("OOS_LAKESNES")
    cands = [Path(env)] if env else []
    cands.extend([
        ROOT.parent / "lakesnes",
        ROOT.parent.parent / "lakesnes",
        Path("/Users/scawful/src/hobby/lakesnes"),
    ])
    for cand in cands:
        if (cand / "snes" / "cpu.c").is_file():
            return cand
    return None


def _find_asar() -> str | None:
    return os.environ.get("ASAR_BIN") or shutil.which("asar") or shutil.which("z3asm")


def _find_z3ed() -> str | None:
    cand = shutil.which("z3ed")
    if cand:
        return cand
    home_cand = Path.home() / ".local" / "bin" / "z3ed"
    return str(home_cand) if home_cand.is_file() else None


def _find_base_rom_readonly() -> Path | None:
    env = os.environ.get("OOS_BASE_ROM")
    cands = [Path(env)] if env else []
    cands.extend([
        ROOT / "Roms" / "oos168.sfc",
        ROOT.parent / "oracle-of-secrets" / "Roms" / "oos168.sfc",
        Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc"),
    ])
    for cand in cands:
        if cand.is_file():
            return cand
    return None


_LAKESNES_LIB = None
_LAKESNES_TMP: tempfile.TemporaryDirectory[str] | None = None


def _cleanup_lakesnes() -> None:
    global _LAKESNES_TMP
    if _LAKESNES_TMP is not None:
        _LAKESNES_TMP.cleanup()
        _LAKESNES_TMP = None


atexit.register(_cleanup_lakesnes)


def _get_lakesnes_lib():
    global _LAKESNES_LIB, _LAKESNES_TMP
    if _LAKESNES_LIB is not None:
        return _LAKESNES_LIB
    src = _find_lakesnes()
    if src is None:
        return None
    _LAKESNES_TMP = tempfile.TemporaryDirectory(prefix="oos-origins-lakesnes-")
    so_path = Path(_LAKESNES_TMP.name) / "libcpu.dylib"
    subprocess.run(
        [
            "cc",
            "-shared",
            "-fPIC",
            "-O2",
            str(src / "snes" / "cpu.c"),
            str(src / "snes" / "statehandler.c"),
            "-o",
            str(so_path),
        ],
        check=True,
    )
    lib = C.CDLL(str(so_path))
    lib.cpu_init.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p, C.c_void_p]
    lib.cpu_init.restype = C.POINTER(Cpu)
    lib.cpu_runOpcode.argtypes = [C.POINTER(Cpu)]
    _LAKESNES_LIB = lib
    return lib


def _parse_wla_symbols(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    in_labels = False
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if s == "[labels]":
            in_labels = True
            continue
        if s.startswith("["):
            in_labels = False
            continue
        if in_labels and ":" in s and " " in s:
            addr_part, name = s.split(None, 1)
            bank_s, off_s = addr_part.split(":", 1)
            labels[name] = (int(bank_s, 16) << 16) | int(off_s, 16)
    return labels


class _ShadowBuildDirs:
    """Cleanup handle for a revision5 shadow build (own tmp + oosx shadow tree)."""

    def __init__(self, own: tempfile.TemporaryDirectory, shadow_td) -> None:
        self._own = own
        self._shadow_td = shadow_td

    def cleanup(self) -> None:
        try:
            self._shadow_td.cleanup()
        finally:
            self._own.cleanup()


def _build_shadow_rom_rev5(base_rom: Path, asar: str, z3ed: str, rom_prepatch=None):
    """Revision5 base ROM: build through the shared oosx shadow harness.

    The ordinary native-overworld stage refuses revision5 sources
    (lyra_native_loaders.py "Ordinary Build requires the installed revision3 or
    revision4 special-overworld format"); build_rom.sh passes
    --experimental-page-tile16 with a project context for them.
    oosx_t._shadow_assemble (row 573, d5fa38ade) binds a copy of the .yazeproj
    bundle to the base ROM and runs the same constants/seal/verify stages.
    """
    tmp = tempfile.TemporaryDirectory(prefix="oos-origins-rom-")
    tdir = Path(tmp.name)
    rom_path = tdir / "oos168_test.sfc"
    sym_path = tdir / "oos168_test.sym"
    log_path = tdir / "oos168_test.log"
    try:
        source = base_rom
        if rom_prepatch is not None:
            source = tdir / "base_prepatched.sfc"
            source.write_bytes(rom_prepatch(base_rom.read_bytes()))
        stdout, _shadow, shadow_td = oosx_t._shadow_assemble(
            source, rom_path, sym_path, asar, z3ed
        )
    except BaseException:
        tmp.cleanup()
        raise
    log_path.write_text(stdout, encoding="utf-8")
    return _ShadowBuildDirs(tmp, shadow_td), rom_path, sym_path, log_path, stdout


def _build_shadow_rom(base_rom: Path, asar: str, z3ed: str, rom_prepatch=None):
    """Build Oracle_main.asm cleanly inside a TemporaryDirectory (caller owns cleanup)."""
    if oosx_t._detect_native_ow_revision(base_rom) == 5:
        return _build_shadow_rom_rev5(base_rom, asar, z3ed, rom_prepatch)
    tmp = tempfile.TemporaryDirectory(prefix="oos-origins-rom-")
    tdir = Path(tmp.name)
    shadow = tdir / "src"
    shadow.mkdir()

    for p in ROOT.iterdir():
        if p.name in (".git", ".cache", "Dungeons", "Roms"):
            continue
        (shadow / p.name).symlink_to(p)
    (shadow / "Roms").mkdir()
    (shadow / "Oracle_main.asm").unlink()
    shutil.copy2(ROOT / "Oracle_main.asm", shadow / "Oracle_main.asm")

    (shadow / "Dungeons").mkdir()
    for p in (ROOT / "Dungeons").iterdir():
        if p.name == "generated":
            continue
        (shadow / "Dungeons" / p.name).symlink_to(p)
    (shadow / "Dungeons" / "d4_water_control.asm").unlink()
    shutil.copy2(ROOT / "Dungeons" / "d4_water_control.asm", shadow / "Dungeons" / "d4_water_control.asm")
    (shadow / "Dungeons" / "generated").mkdir()
    for p in (ROOT / "Dungeons" / "generated").iterdir():
        if p.name in ("d4_water", "water_gate_runtime_tables.asm"):
            continue
        (shadow / "Dungeons" / "generated" / p.name).symlink_to(p)
    wgr = ROOT / "Dungeons" / "generated" / "water_gate_runtime_tables.asm"
    if wgr.is_file():
        shutil.copy2(wgr, shadow / "Dungeons" / "generated" / "water_gate_runtime_tables.asm")
    (shadow / ".cache").mkdir()

    rom_path = tdir / "oos168_test.sfc"
    sym_path = tdir / "oos168_test.sym"
    log_path = tdir / "oos168_test.log"
    shutil.copyfile(base_rom, rom_path)
    if rom_prepatch is not None:
        rom_path.write_bytes(rom_prepatch(rom_path.read_bytes()))

    subprocess.run(
        [
            sys.executable,
            str(ROOT / "Scripts" / "Build" / "lyra_native_loaders.py"),
            "--rom",
            str(rom_path),
            "--constants",
            str(shadow / ".cache" / "special_overworld_reader_constants.asm"),
            "--build-cache",
            str(shadow / ".cache"),
            "--z3ed",
            z3ed,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "Scripts" / "Rooms" / "d4_water_rooms.py"),
            "--derive-saved",
            "--root",
            str(shadow),
            "--source",
            str(rom_path),
            "--output",
            str(shadow / "Dungeons" / "generated"),
            "--z3ed",
            z3ed,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    res = subprocess.run(
        [
            asar,
            "--no-title-check",
            "-I" + str(shadow),
            "--symbols=wla",
            f"--symbols-path={sym_path}",
            str(shadow / "Oracle_main.asm"),
            str(rom_path),
        ],
        cwd=str(shadow),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"asar build failed:\n{res.stdout}\n{res.stderr}"
    log_path.write_text(res.stdout + res.stderr, encoding="utf-8")
    return tmp, rom_path, sym_path, log_path, res.stdout


class OriginsCpu:
    """Isolated 65816 CPU harness backed by compiled ROM bytes + 128KB WRAM."""

    def __init__(self, lib, rom_bytes: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom_bytes
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, tuple[str, int, object]] = {}
        self.stub_hits: list[str] = []
        self.bad_writes: list[tuple[int, int]] = []
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self._read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self._write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.ptr = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.ptr.contents
        for name in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped",
                     "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(self.cpu, name, False)
        self.cpu.mf = True
        self.cpu.xf = True
        self.cpu.dp = 0x0000
        self.cpu.sp = 0x01FF
        self.cpu.db = 0x00

    def close(self) -> None:
        if getattr(self, "ptr", None):
            self.lib.cpu_free(self.ptr)
            self.ptr = None

    def sym(self, name: str) -> int:
        for candidate in (f"Oracle_{name}", name):
            if candidate in self.labels:
                return self.labels[candidate]
        raise KeyError(name)

    def add_stub(self, addr: int, name: str, *, rts: bool = False, handler=None) -> None:
        opcode = 0x60 if rts else 0x6B
        self.stubs[addr] = (name, opcode, handler)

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
        if addr in self.stubs:
            name, opcode, fn = self.stubs[addr]
            self.stub_hits.append(name)
            if fn is not None:
                fn(self)
            return opcode
        off = self._ram_offset(addr)
        if off is not None:
            return self.ram[off]
        if addr & 0x8000:
            pc = ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def _write(self, addr: int, val: int) -> None:
        off = self._ram_offset(addr)
        if off is not None:
            self.ram[off] = val & 0xFF
            return
        self.bad_writes.append((addr, val & 0xFF))

    def get(self, addr: int) -> int:
        return self._read(addr)

    def get16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def put(self, addr: int, val: int) -> None:
        off = self._ram_offset(addr)
        assert off is not None, f"Non-RAM put at ${addr:06X}"
        self.ram[off] = val & 0xFF

    def word(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def clear_state(self) -> None:
        self.ram[:] = b"\x00" * len(self.ram)
        self.bad_writes.clear()
        self.stub_hits.clear()

    def call(
        self,
        target: int | str,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int | None = None,
        long_call: bool = True,
        m8: bool = True,
        x8: bool = True,
        c: bool = False,
        limit: int = 40000,
    ) -> int:
        addr = self.sym(target) if isinstance(target, str) else target
        bank = (addr >> 16) & 0xFF
        cpu = self.cpu
        cpu.a = a & 0xFFFF
        cpu.x = x & 0xFFFF
        cpu.y = y & 0xFFFF
        cpu.mf = m8
        cpu.xf = x8
        cpu.c = c
        cpu.dp = 0x0000
        cpu.db = (bank if db is None else db) & 0xFF
        cpu.sp = 0x01FF
        cpu.k = bank
        cpu.pc = addr & 0xFFFF
        sentinel = (bank << 16) | 0x7000
        sp = cpu.sp
        if long_call:
            self.put(sp, bank)
            self.put(sp - 1, 0x6F)
            self.put(sp - 2, 0xFF)
            cpu.sp = sp - 3
        else:
            self.put(sp, 0x6F)
            self.put(sp - 1, 0xFF)
            cpu.sp = sp - 2

        steps = 0
        while steps < limit:
            cur = ((cpu.k & 0xFF) << 16) | (cpu.pc & 0xFFFF)
            if cur == sentinel:
                return steps
            self.lib.cpu_runOpcode(self.ptr)
            steps += 1
        raise AssertionError(
            f"Execution timed out at ${(cpu.k << 16) | cpu.pc:06X} (target=${addr:06X})"
        )


class ShrineOriginsCompiledTests(unittest.TestCase):
    """Compiled 65816 + ROM contract tests for Shrine of Origins ($05 <-> $F7)."""

    @classmethod
    def setUpClass(cls):
        cls.asar = _find_asar()
        cls.base_rom = _find_base_rom_readonly()
        cls.lib = _get_lakesnes_lib()
        cls.z3ed = _find_z3ed()
        if not cls.asar or not cls.base_rom or not cls.lib or not cls.z3ed:
            raise unittest.SkipTest("asar, read-only oos168.sfc, z3ed, or lakesnes missing")

        cls._tmp, cls.rom_path, cls.sym_path, cls.log_path, cls.build_stdout = _build_shadow_rom(
            cls.base_rom, cls.asar, cls.z3ed
        )
        cls.rom_bytes = cls.rom_path.read_bytes()
        cls.labels = _parse_wla_symbols(cls.sym_path)

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "_tmp", None) is not None:
            cls._tmp.cleanup()

    def _make_cpu(self) -> OriginsCpu:
        return OriginsCpu(self.lib, self.rom_bytes, self.labels)

    def _snes_read(self, snes_addr: int, n: int) -> int:
        pc = ((snes_addr >> 16) & 0x7F) * 0x8000 + (snes_addr & 0x7FFF)
        return int.from_bytes(self.rom_bytes[pc : pc + n], "little")

    def test_bank2b_frozen_bank62_low_half_and_build_guards(self):
        # 1. Bank $2B delta <= 0 (shared BANK2B_FREE_FLOOR).
        m = re.search(r"Bank2B Free Space:\s*(\d+)\s+bytes", self.build_stdout)
        self.assertIsNotNone(m, f"Missing Bank2B Free Space print:\n{self.build_stdout}")
        self.assertGreaterEqual(int(m.group(1)), BANK2B_FREE_FLOOR, "Bank $2B free space shrank!")

        # 2. All Shrine of Origins runtime symbols stay inside $628000..$6297FF.
        origins_syms = (
            "MinishPot_LegacyCenterX", "MinishPot_LegacyCenterY",
            "MinishPot_SeedOffsets", "MinishPot_Contact", "MinishPot_FindClusterFromCell",
            "MinishPot_AdvanceHop", "MinishHop_Maintain", "MinishHop_Launch",
            "MinishHop_SteerToTarget", "MinishPot_Speed", "MinishHop_ProbePreCollision",
            "MinishHop_ProbeUW", "MinishHop_ProbeOW", "MinishHop_CheckNearTargetLocal",
            "MinishPot_StillOnPot",
            "ShrinePearl_Receipt", "Origins_PlatformFrame",
            "ShrineCaretaker_Elder", "ShrineCaretaker_Facing",
        )
        for name in origins_syms:
            addr = self.labels.get(f"Oracle_{name}") or self.labels.get(name)
            self.assertIsNotNone(addr, f"Missing symbol {name}")
            self.assertTrue(
                0x628000 <= addr < 0x629800,
                f"{name} at ${addr:06X} outside Bank $62 low half ($628000..$6297FF)",
            )

        # Verify zero Shrine labels landed in Bank $2B.
        for sym_name, addr in self.labels.items():
            if any(k in sym_name for k in ("MinishPot_", "MinishHop_", "Origins_", "ShrinePearl", "ShrineCaretaker")):
                self.assertNotEqual((addr >> 16) & 0xFF, 0x2B, f"{sym_name} leaked into Bank $2B")

        # 3. Verify patched hooks point cleanly at our handlers and $00F7 hooks are restored to vanilla.
        self.assertEqual(self._snes_read(0x0287C5, 1), 0x22)
        self.assertEqual(self._snes_read(0x0287C6, 3), 0x01C2FD)
        self.assertEqual(self._snes_read(0x07D8B0, 2), 0xDC50)
        self.assertEqual(self._snes_read(0x098642, 1), 0x22)
        self.assertEqual(self._snes_read(0x098643, 3), self.labels["Oracle_ShrinePearl_Receipt"])
        self.assertEqual(self._snes_read(0x098646, 2), 0xEAEA)  # NOP #2
        self.assertEqual(self._snes_read(0x05F0DB, 1), 0x5C)    # JML
        self.assertEqual(self._snes_read(0x05F0DC, 3), self.labels["Oracle_ShrineCaretaker_Elder"])
        self.assertEqual(self._snes_read(0x07D826, 2), self.labels["Oracle_LinkState_CheckForMinishPotRim"] & 0xFFFF)

        # 4. Run build-safety scripts against our isolated artifacts. Shadow
        # builds record sources under a scratch prefix; normalize them to
        # repo-relative paths so the source-keyed allowlists match, as
        # test_oosx_stage_a_expansion does (row 573).
        norm_sym = self.sym_path.with_name("oos168_test.norm.sym")
        norm_sym.write_text(
            oosx_t._normalize_sym_source_files(
                self.sym_path.read_text(encoding="utf-8", errors="replace"), ROOT
            ),
            encoding="utf-8",
        )
        for cmd in (
            [sys.executable, str(ROOT / "Scripts" / "Build" / "bank_headroom.py"), "--log", str(self.log_path)],
            [sys.executable, str(ROOT / "Scripts" / "Build" / "check_zscream_overlap.py"), "--symbols", str(norm_sym)],
            [sys.executable, str(ROOT / "Scripts" / "Build" / "check_org_overlap.py"), "--symbols", str(norm_sym)],
            [sys.executable, str(ROOT / "Scripts" / "Build" / "verify_feature_flags.py"), "--strict"],
        ):
            res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"{cmd[1]} failed:\n{res.stdout}\n{res.stderr}")

    def test_room_id_chest_lookup_survives_compaction_and_fails_closed(self):
        # Extract the exact dynamic lookup block from Core/patches.asm to test variants cleanly.
        patches_lines = (ROOT / "Core" / "patches.asm").read_text(encoding="utf-8").splitlines()
        block = "\n".join(patches_lines[20:57])

        def assemble_snippet(rom_data: bytes):
            with tempfile.TemporaryDirectory(prefix="oos-chest-test-") as td:
                tp = Path(td)
                rpath = tp / "test.sfc"
                apath = tp / "chest.asm"
                rpath.write_bytes(rom_data)
                apath.write_text("lorom\n" + block + "\n", encoding="ascii")
                res = subprocess.run([self.asar, "--no-title-check", str(apath), str(rpath)],
                                     capture_output=True, text=True)
                return res.returncode, res.stderr + res.stdout, rpath.read_bytes()

        # 1. Full build against compacted ROM (stage_shrine_origins applied BEFORE asar).
        compacted_tmp, c_rom_path, c_sym_path, _, _ = _build_shadow_rom(
            self.base_rom,
            self.asar,
            self.z3ed,
            rom_prepatch=lambda raw: staging.apply_shrine_origins_edits(raw, variant="two-room")[0],
        )
        try:
            c_bytes = c_rom_path.read_bytes()
            c_labels = _parse_wla_symbols(c_sym_path)
            self.assertEqual(c_bytes[0x00EBF5], 0xE0)
            self.assertEqual(int.from_bytes(c_bytes[0x00EBF6:0x00EBF8], "little"), 0x01F5)
            ship_addr = c_labels.get("Oracle_ShipC3_ChestLookup") or c_labels.get("ShipC3_ChestLookup")
            if ship_addr is not None:
                self.assertEqual(c_bytes[0x00EC3E], 0x5C)
                self.assertEqual(int.from_bytes(c_bytes[0x00EC3F:0x00EC42], "little"), ship_addr)
            # Every compacted shrine pendant chest shifted by -3 bytes and kept its rewritten item!
            self.assertEqual(c_bytes[0x00E9E6 - 3 : 0x00E9E6], b"\x73\x80\x39")
            self.assertEqual(c_bytes[0x00EA1C - 3 : 0x00EA1C], b"\x9a\x80\x17")
            self.assertEqual(c_bytes[0x00E9F5 - 3 : 0x00E9F5], b"\x7a\x80\x38")

            # Staged custom-collision JSON validates canonically and matches Room $F7 in compiled ROM.
            with tempfile.TemporaryDirectory() as vd:
                cc_path = Path(vd) / "custom_collision.json"
                cc_path.write_bytes(staging.build_staged_collision_json_bytes())
                src_rooms, _, _ = vcc._load_source(cc_path)
                self.assertIn(0xF7, src_rooms)
                self.assertEqual(len(src_rooms[0xF7]), 700)
                rom_rooms, _ = vcc._decode_rom(c_rom_path)
                self.assertEqual(rom_rooms[0xF7], src_rooms[0xF7])

            # Side-door art also compresses cleanly onto a compiled (relocated sheet table) ROM
            # after Masks/all_masks.asm ($62:8000..$62:9703) without clobbering Bank $FF Wardrobe.
            staged_with_art, art_rep = staging.apply_shrine_origins_edits(
                self.rom_bytes, variant="two-room", include_side_door_art=True
            )
            art_patch = next(p for p in art_rep["patches"] if p["name"] == "palace_side_door_art")
            self.assertEqual(art_patch["table_mode"], "relocated_bank23")
            self.assertEqual(staged_with_art[0x3F8000:0x3F9400], self.rom_bytes[0x3F8000:0x3F9400])
            self.assertEqual(staged_with_art[0x310000:0x311800], self.rom_bytes[0x310000:0x311800])
            self.assertEqual(staged_with_art[0x312800:0x318000], self.rom_bytes[0x312800:0x318000])

            # And check_org_overlap still passes cleanly with the relocated org addresses!
            ores = subprocess.run(
                [sys.executable, str(ROOT / "Scripts" / "Build" / "check_org_overlap.py"), "--symbols", str(c_sym_path)],
                cwd=str(ROOT), capture_output=True, text=True,
            )
            self.assertEqual(ores.returncode, 0, ores.stdout + ores.stderr)
        finally:
            compacted_tmp.cleanup()

        # 2. Fail-closed checks on malformed chest tables.
        base_bytes = self.base_rom.read_bytes()
        # Missing Room $73
        missing = bytearray(base_bytes)
        idx_73 = missing.index(b"\x73\x80", 0x00E96E, 0x00E96E + 0x01F8)
        missing[idx_73 : idx_73 + 2] = b"\xff\x7f"
        rc, err, _ = assemble_snippet(bytes(missing))
        self.assertNotEqual(rc, 0)
        self.assertIn("Missing Shrine big-chest record", err)

        # Duplicate Room $73
        dup = bytearray(base_bytes)
        dup[0x00E96E : 0x00E96E + 3] = b"\x73\x80\x39"
        rc, err, _ = assemble_snippet(bytes(dup))
        self.assertNotEqual(rc, 0)
        self.assertIn("Duplicate room $73 big-chest record", err)

        # Mid-record / misaligned table size
        bad_size = bytearray(base_bytes)
        bad_size[0x00EBF6 : 0x00EBF8] = (0x01F7).to_bytes(2, "little")
        rc, err, _ = assemble_snippet(bytes(bad_size))
        self.assertNotEqual(rc, 0)
        self.assertIn("ends mid-record", err)

    def test_8dir_minish_pot_next_frame_takeoff_transform_and_rearm(self):
        def stamp_pot(c: OriginsCpu, col0: int, row0: int) -> None:
            for dr in range(4):
                for dc in range(4):
                    val = 0x64 if (dc in (1, 2) and dr in (0, 1, 2)) else 0x27
                    c.put(0x7F2000 + (row0 + dr) * 64 + (col0 + dc), val)

        cpu = self._make_cpu()
        try:
            pot_origins = ((46, 15), (8, 20), (20, 20))
            pot_starts = tuple(row * 64 + col for col, row in pot_origins)
            centers = ((2936, 116), (2632, 156), (2728, 156))
            dirs_8 = (0x01, 0x02, 0x04, 0x08, 0x05, 0x06, 0x09, 0x0A)
            MINISH_HOP_STATE = 0x7ECFBE
            MINISH_HOP_TARGET_X = 0x7ECFC0
            MINISH_HOP_TARGET_Y = 0x7ECFC2

            # A. Unmatched tile returns C=0 and leaves timer untouched (even with DBR=$62!).
            cpu.clear_state()
            cpu.put(SRAM_GAME_STATE, 0x01)
            cpu.put(GAME_MODE, 0x07)
            cpu.put(ROOM_ID_LO, 0x05)
            cpu.word(TILE_PROBE_INDEX, 0x0100)
            cpu.put(JOY1_HELD_DIR, 0x01)
            cpu.call("MinishPot_Contact", db=0x62, long_call=True, m8=False, x8=False)
            self.assertFalse(cpu.cpu.c)
            self.assertEqual(cpu.get(MINISH_PORTAL_TMR), 0x00)
            self.assertEqual(cpu.bad_writes, [])
            self.assertEqual(cpu.cpu.db, 0x62)

            # B. Zero D-pad or ineligible form (e.g. Wolf $08) does NOT queue a hop.
            for dir_val, mask_val in ((0x00, 0x00), (0x01, 0x08)):
                cpu.clear_state()
                stamp_pot(cpu, *pot_origins[0])
                cpu.put(SRAM_GAME_STATE, 0x01)
                cpu.put(GAME_MODE, 0x07)
                cpu.put(ROOM_ID_LO, 0x05)
                cpu.word(TILE_PROBE_INDEX, pot_starts[0])
                cpu.put(JOY1_HELD_DIR, dir_val)
                cpu.put(CURRENT_MASK, mask_val)
                cpu.call("MinishPot_Contact", db=0x62, long_call=True, m8=False, x8=False)
                self.assertFalse(cpu.cpu.c)
                self.assertEqual(cpu.get(MINISH_PORTAL_TMR), 0x00)

            # C. All 8 directions across all 3 pots queue $40 + MinishHop_State=1 + Target for next-frame launch.
            for pot_idx, base_off in enumerate(pot_starts):
                for dpad in dirs_8:
                    cpu.clear_state()
                    stamp_pot(cpu, *pot_origins[pot_idx])
                    cpu.put(SRAM_GAME_STATE, 0x01)
                    cpu.put(GAME_MODE, 0x07)
                    cpu.put(ROOM_ID_LO, 0x05)
                    cpu.word(TILE_PROBE_INDEX, base_off + 0x40)  # inner row of 4x4 Tile8 pot
                    cpu.put(JOY1_HELD_DIR, dpad)
                    cpu.put(CURRENT_MASK, 0x00)
                    cpu.call("MinishPot_Contact", db=0x62, long_call=True, m8=False, x8=False)
                    self.assertTrue(cpu.cpu.c, f"Pot {pot_idx} dir ${dpad:02X} should allow rim")
                    self.assertEqual(cpu.get(MINISH_PORTAL_TMR), 0x40)
                    self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x01)
                    self.assertEqual((cpu.get16(MINISH_HOP_TARGET_X), cpu.get16(MINISH_HOP_TARGET_Y)), centers[pot_idx])
                    # Contact alone must defer recoil/state changes until next frame's Maintain tick.
                    self.assertEqual(cpu.get(LINK_STATE), 0x00)
                    self.assertEqual(cpu.get(LINK_LAYER_MODE), 0x00)
                    self.assertEqual(cpu.bad_writes, [])

            # D. Full next-frame hop launch -> air steer -> landing -> 24f spin windup -> toggle -> rim latch -> rearm.
            cpu.add_stub(cpu.sym("PlayerTransform"), "PlayerTransform")
            cpu.add_stub(cpu.sym("Palette_ArmorAndGloves"), "Palette_ArmorAndGloves")
            cpu.add_stub(cpu.sym("ResetToLinkGraphics"), "ResetToLinkGraphics")
            cpu.add_stub(0x0993C2, "SparkleAncilla")
            cpu.clear_state()
            cpu.put(SRAM_GAME_STATE, 0x01)
            cpu.put(GAME_MODE, 0x07)
            cpu.put(INDOORS, 0x01)
            cpu.put(ROOM_ID_LO, 0x05)
            cpu.word(LINK_X, centers[1][0] - 10)
            cpu.word(LINK_Y, centers[1][1] + 8)
            cpu.put(MINISH_PORTAL_TMR, 0x42)  # legacy pot 1 direct-queue compat
            cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_PORTAL_TMR), 0x40)
            self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x02)
            self.assertEqual(cpu.get(LINK_STATE), 0x02)
            self.assertEqual(cpu.get(LINK_LAYER_MODE), 0x02)
            self.assertEqual(cpu.get(LINK_Z), 0x1C)
            self.assertEqual(cpu.get(LINK_VEL_X), 0x30)   # capped +3 px/frame east
            self.assertEqual(cpu.get(LINK_VEL_Y), 0xD0)   # capped -3 px/frame north

            # Frame 2 (mid-air): steers proportionally toward center
            cpu.word(LINK_X, centers[1][0] - 2)
            cpu.word(LINK_Y, centers[1][1] + 1)
            cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_PORTAL_TMR), 0x40)
            self.assertEqual(cpu.get(LINK_VEL_X), 0x20)
            self.assertEqual(cpu.get(LINK_VEL_Y), 0xF0)

            # Frame 3 (landed above pot 1 mouth): enters 24f spin windup (State 3)
            cpu.word(LINK_X, centers[1][0])
            cpu.word(LINK_Y, centers[1][1])
            cpu.put(LINK_LAYER_MODE, 0x00)
            cpu.put(LINK_STATE, 0x00)
            cpu.put(LINK_TIMER_46, 0x00)
            cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x03)
            # Complete 24f windup -> transforms to Minish ($05) and latches $80
            for _ in range(24):
                cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_PORTAL_TMR), 0x80)
            self.assertEqual(cpu.get(CURRENT_MASK), 0x05)
            self.assertIn("PlayerTransform", cpu.stub_hits)
            for _ in range(6):  # State 4 -> State 0 settle
                cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x00)

            # Stepping onto the rim keeps latch at $80 via MinishPot_StillOnPot
            cpu.word(LINK_X, centers[1][0] + 18)
            cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
            self.assertEqual(cpu.get(MINISH_PORTAL_TMR), 0x80)

            # Walking away clears latch after 4 eligible frames ($80->$81->$82->$83->$00)
            cpu.word(LINK_X, centers[1][0] + 40)
            for expected in (0x81, 0x82, 0x83, 0x00):
                cpu.call("MinishPortal_Maintain", db=0x3A, long_call=True, m8=True, x8=True)
                self.assertEqual(cpu.get(MINISH_PORTAL_TMR), expected)

            # Bank $07 rim table handler ($07D826 -> LinkState_CheckForMinishPotRim)
            cpu.add_stub(0x07DDE1, "HookshotSolid", rts=True)
            cpu.add_stub(0x07DDE5, "HookshotAllow", rts=True)
            cpu.clear_state()
            stamp_pot(cpu, *pot_origins[2])
            cpu.put(SRAM_GAME_STATE, 0x01)
            cpu.put(GAME_MODE, 0x07)
            cpu.put(ROOM_ID_LO, 0x05)
            cpu.word(TILE_PROBE_INDEX, pot_starts[2])
            cpu.put(JOY1_HELD_DIR, 0x04)
            cpu.call("LinkState_CheckForMinishPotRim", db=0x07, long_call=False, m8=False, x8=False)
            self.assertEqual(cpu.stub_hits, ["HookshotAllow"])
            self.assertEqual(cpu.get(MINISH_PORTAL_TMR), 0x40)
            self.assertEqual(cpu.get(MINISH_HOP_STATE), 0x01)
        finally:
            cpu.close()

    def test_room_05_to_f7_warps_hop_gaps_caretaker_and_pearl_receipt(self):
        cpu = self._make_cpu()
        try:
            cpu.add_stub(0x01C2FD, "Underworld_HandleRoomTags")
            cpu.add_stub(0x0287C9, "AfterRoomTagsHook")
            cpu.add_stub(cpu.sym("ResetToLinkGraphics"), "ResetToLinkGraphics")
            cpu.add_stub(cpu.sym("PlayerTransform"), "PlayerTransform")

            # 1. Retired $0005 <-> $00F7 room tags: $0287C5 calls vanilla Underworld_HandleRoomTags ($01C2FD) directly.
            for room_id, qx, qy, dpad, px, py in (
                (0x05, 1, 0, 0x01, 0x0BC8, 0x0078),  # former TinyHole ($0005 -> $00F7)
                (0xF7, 0, 2, 0x02, 0x0F18, 0x1F7C),  # former TinyReturn ($00F7 -> $0005)
                (0xF7, 1, 2, 0x08, 0x0FC0, 0x1F1A),  # former NorthReturn ($00F7 -> $0005)
            ):
                cpu.clear_state()
                cpu.put(SRAM_GAME_STATE, 0x01)
                cpu.put(GAME_MODE, 0x07)
                cpu.put(ROOM_ID_LO, room_id)
                cpu.put(QUAD_X_SIDE, qx)
                cpu.put(QUAD_Y_SIDE, qy)
                cpu.put(CURRENT_MASK, 0x05)
                cpu.put(JOY1_HELD_DIR, dpad)
                cpu.word(LINK_X, px)
                cpu.word(LINK_Y, py)
                cpu.call(0x0287C5, db=0x02, long_call=True, m8=True, x8=True)
                self.assertEqual(cpu.bad_writes, [])
                self.assertEqual(cpu.get(ROOM_ID_LO), room_id)
                self.assertEqual(cpu.get(SUBMODULE), 0x00)
                self.assertIn("Underworld_HandleRoomTags", cpu.stub_hits)

            # 2. Retired $00F7 hop gaps: Origins_PlatformFrame is a bare RTL, the HopBand/HopEnd
            #    tables are gone, and $07D8B0 points at vanilla SolidTile6C ($DC50).
            self.assertEqual(self._snes_read(cpu.sym("Origins_PlatformFrame"), 1), 0x6B)
            for name in ("Origins_HopBand", "Origins_HopEnd"):
                self.assertNotIn(f"Oracle_{name}", self.labels)
                self.assertNotIn(name, self.labels)
            self.assertEqual(self._snes_read(0x07D8B0, 2), 0xDC50)

            # 3. Caretaker Elder ($05F0DB): $00F7 (Wind Tribe Temple) and $0005 fall through to vanilla;
            #    only $011A (Graveyard Church Secrets Seal -> Bottle $16) runs custom handler.
            received_items: list[tuple[int, int]] = []
            cpu.add_stub(0x1EF4F3, "Sprite_BehaveAsBarrier")
            cpu.add_stub(0x05F0DF, "Elder_VanillaDialogue")
            cpu.add_stub(0x05F1DC, "Elder_Animate")
            cpu.add_stub(0x06F129, "CheckDamageSameLayer", handler=lambda c: setattr(c.cpu, "c", True))
            cpu.add_stub(0x07F4D0, "CheckIfLinkIsBusy", handler=lambda c: setattr(c.cpu, "c", False))
            cpu.add_stub(0x06EAA0, "DirToFacePlayer", handler=lambda c: setattr(c.cpu, "y", 2))  # facing Up ($00)
            cpu.add_stub(0x0799AD, "Link_ReceiveItem",
                         handler=lambda c: received_items.append((c.cpu.y & 0xFF, c.get(ITEM_RECEIPT_POS))))

            for room_id in (0xF7, 0x05):
                received_items.clear()
                cpu.clear_state()
                cpu.put(INDOORS, 0x01)
                cpu.put(ROOM_ID_LO, room_id)
                cpu.put(JOY1_NEW, 0x80)
                cpu.put(LINK_DIR, 0x00)
                cpu.put(ITEM_RECEIPT_POS, 0x01)
                cpu.call(0x05F0DB, db=0x05, x=3, long_call=True, m8=True, x8=True)
                self.assertEqual(received_items, [])
                self.assertIn("Elder_VanillaDialogue", cpu.stub_hits)

            # Church uses an expanded room ID ($011A) and the native chest-1 save mapping.
            cpu.put(ROOM_ID_LO, 0x1A)
            for high, step, occupied, event, local, item in (
                (0, 10, 3, 0, 0, False),  # same low byte, different room
                (1, 9, 3, 0, 0, False),
                (1, 255, 3, 0, 0, False),
                (1, 10, 4, 0, 0, False),
                (1, 10, 3, 0x10, 0, False),  # loaded save
                (1, 10, 3, 0, 1, False),     # still in the room
                (1, 10, 3, 0x02, 0x80, True),
            ):
                with self.subTest(high=high, step=step, occupied=occupied, event=event, local=local):
                    received_items.clear()
                    cpu.put(ROOM_ID_LO + 1, high)
                    cpu.put(0x7EF43D, step)
                    cpu.put(0x7EF234, event)
                    cpu.put(0x0403, local)
                    for slot in range(4):
                        cpu.put(0x7EF35C + slot, 2 if slot < occupied else 0)
                    cpu.call(0x05F0DB, db=0x05, x=3, long_call=True, m8=True, x8=True)
                    self.assertEqual(received_items, [(0x16, 0)] if item else [])
                    self.assertEqual(cpu.get(0x7EF234), event | (0x10 if item else 0))
                    self.assertEqual(cpu.get(0x0403), local | (1 if item else 0))
                    self.assertEqual(cpu.get(0x7EF43D), step)

            # 4. ShrinePearl_Receipt ($098642) clears bunny state, resets GBC/Minish graphics,
            #    and opens the $014C north Forest tree-mouth live ($7E2000, $7F2000, $7E1000 VRAM queue,
            #    $14=1, SFX3=$1B) ONLY in OOSR $014C, leaving $00F7, $0005, and $014B untouched.
            expected_open_rows = (
                (0x1338, (0x0968, 0x0969, 0x4969, 0x4968), 0xDC08),
                (0x13B8, (0x0958, 0x0959, 0x4959, 0x4958), 0xFC08),
                (0x1438, (0x08A3, 0x1577, 0x1576, 0x08A2), 0x1C09),
                (0x14B8, (0x4CAC, 0x1579, 0x1578, 0x0CAC), 0x3C09),
            )
            cpu.add_stub(0x098648, "AfterPearlReceiptHook")
            for room_id, mask, should_transform in (
                (0x014C, 0x06, True),
                (0x014C, 0x05, True),
                (0x014C, 0x00, False),
                (0x00F7, 0x05, False),
                (0x0005, 0x06, False),
                (0x014B, 0x06, False),
            ):
                with self.subTest(pearl_room=hex(room_id), mask=hex(mask)):
                    cpu.clear_state()
                    cpu.put(UNK_56, 0x01)
                    cpu.put(INDOORS, 0x01)
                    cpu.word(ROOM_ID_LO, room_id)
                    cpu.put(CURRENT_MASK, mask)
                    cpu.put(SRAM_MOON_PEARL, 0x01)
                    cpu.put(SRAM_SAVED_WORLD, 0x40)
                    cpu.put(BUNNY_STATE, 0x01)
                    cpu.word(0x0000, 0xBEEF)
                    cpu.call(0x098642, db=0x09, y=0x1F, long_call=True, m8=True, x8=True)
                    self.assertEqual(cpu.get(UNK_56), 0x00)
                    self.assertEqual(cpu.get16(0x0000), 0xBEEF)
                    self.assertEqual(cpu.bad_writes, [])
                    if should_transform:
                        self.assertEqual(cpu.get(BUNNY_STATE), 0x00)
                        self.assertIn("ResetToLinkGraphics", cpu.stub_hits)
                        self.assertIn("PlayerTransform", cpu.stub_hits)
                        for idx, (off, words, vram_be) in enumerate(expected_open_rows):
                            got = tuple(cpu.get16(0x7E2000 + off + i * 2) for i in range(4))
                            self.assertEqual(got, words)
                            stripe_base = 0x7E1002 + idx * 12
                            self.assertEqual(cpu.get16(stripe_base), vram_be)
                            self.assertEqual(cpu.get16(stripe_base + 2), 0x0700)
                            self.assertEqual(
                                tuple(cpu.get16(stripe_base + 4 + i * 2) for i in range(4)),
                                words,
                            )
                        self.assertEqual(cpu.get16(0x7E1000), 0x0030)
                        self.assertEqual(cpu.get16(0x7E1032), 0xFFFF)
                        self.assertEqual(cpu.get(0x7E0014), 0x01)
                        self.assertEqual(cpu.get(0x7E012F), 0x1B)
                        self.assertEqual(bytes(cpu.get(0x7F2000 + 0x09DC + i) for i in range(4)), b"\x02\x02\x02\x02")
                        self.assertEqual(bytes(cpu.get(0x7F2000 + 0x0A1C + i) for i in range(4)), b"\x04\x00\x00\x04")
                        self.assertEqual(bytes(cpu.get(0x7F2000 + 0x0A5C + i) for i in range(4)), b"\x00\x00\x00\x00")
                    else:
                        self.assertEqual(cpu.get(BUNNY_STATE), 0x01)
                        self.assertNotIn("ResetToLinkGraphics", cpu.stub_hits)
                        self.assertNotIn("PlayerTransform", cpu.stub_hits)
                        self.assertEqual(cpu.get16(0x7E1000), 0x0000)
                        self.assertEqual(cpu.get(0x7E0014), 0x00)
                        self.assertEqual(cpu.get16(0x7E2000 + 0x143A), 0x0000)

            # 5. ShrinePearl_OnRoomLoad (invoked from RoomState_RestoreStarFloor before
            #    Underworld_BuildAttributes): leaves $014C shut pre-Pearl, opens it post-Pearl,
            #    and leaves all other rooms untouched.
            for room_id, pearl, expect_open in (
                (0x014C, 0x00, False),
                (0x014C, 0x01, True),
                (0x014D, 0x01, False),
            ):
                with self.subTest(on_room_load=hex(room_id), pearl=pearl):
                    cpu.clear_state()
                    cpu.word(ROOM_ID_LO, room_id)
                    cpu.put(SRAM_MOON_PEARL, pearl)
                    cpu.word(0x7E2000 + 0x143A, 0x096B)
                    cpu.call("RoomState_RestoreStarFloor", a=0x1234, x=0x5678, y=0x9ABC,
                             db=0x01, long_call=True, m8=False, x8=False)
                    self.assertEqual(cpu.cpu.sp, 0x01FF)
                    self.assertEqual(cpu.cpu.mf, False)
                    self.assertEqual(cpu.cpu.xf, False)
                    if expect_open:
                        for off, words, _ in expected_open_rows:
                            got = tuple(cpu.get16(0x7E2000 + off + i * 2) for i in range(4))
                            self.assertEqual(got, words)
                    else:
                        self.assertEqual(cpu.get16(0x7E2000 + 0x143A), 0x096B)
        finally:
            cpu.close()


class StageShrineOriginsScriptTests(unittest.TestCase):
    """Contract tests for Scripts/Proposals/stage_shrine_origins.py."""

    @classmethod
    def setUpClass(cls):
        cls.base_rom = _find_base_rom_readonly()
        if not cls.base_rom:
            raise unittest.SkipTest("read-only oos168.sfc missing")
        cls.base_bytes = cls.base_rom.read_bytes()
        cls.base_sha = hashlib.sha256(cls.base_bytes).hexdigest()

    def test_dry_run_and_variants_leave_source_untouched(self):
        for variant, side_art in (("two-room", False), ("west-vestibule", True)):
            cmd = [
                sys.executable,
                str(PROPOSALS_DIR / "stage_shrine_origins.py"),
                "--rom", str(self.base_rom),
                "--variant", variant,
                "--dry-run", "--json",
            ]
            if side_art:
                cmd.append("--include-side-door-art")
            res = subprocess.run(cmd, capture_output=True, text=True, check=True)
            doc = json.loads(res.stdout)
            self.assertEqual(doc["mode"], "dry-run")
            self.assertEqual(doc["source_sha256"], self.base_sha)
            self.assertEqual(doc["patch_count"], 6 if side_art else 5)
            self.assertEqual(doc["custom_collision_tiles"], 700)
            self.assertEqual(len(doc["room05_statues_followup"]), 2)
        self.assertEqual(hashlib.sha256(self.base_rom.read_bytes()).hexdigest(), self.base_sha)

    def test_stage_dir_outputs_statues_preserved_collision_and_side_door_art(self):
        with tempfile.TemporaryDirectory(prefix="oos-origins-stage-") as td:
            tdir = Path(td)
            res = subprocess.run(
                [
                    sys.executable,
                    str(PROPOSALS_DIR / "stage_shrine_origins.py"),
                    "--rom", str(self.base_rom),
                    "--variant", "two-room",
                    "--include-side-door-art",
                    "--stage-dir", str(tdir),
                    "--json",
                ],
                capture_output=True, text=True, check=True,
            )
            doc = json.loads(res.stdout)
            self.assertEqual(doc["mode"], "staged")
            staged_rom = tdir / "shrine-origins-two-room.sfc"
            staged_cc = tdir / "shrine-origins-custom-collision.json"
            self.assertTrue(staged_rom.is_file() and staged_cc.is_file())

            sbytes = staged_rom.read_bytes()
            # Two stock 0x038 Room $05 statues remain verbatim in Room $05 stream.
            r05 = sbytes[0x0522E6:0x052399]
            self.assertIn(bytes.fromhex("b01c38c81c38ec4035"), r05)
            # Side-door art fits between Shrine code and the Minish warp allocation.
            self.assertEqual(sbytes[0x3F8000:0x3F9400], bytes(0x1400))
            self.assertEqual(sbytes[0x314000:0x318000], bytes(0x4000))
            self.assertEqual(sbytes[0x310000:0x311800], self.base_bytes[0x310000:0x311800])
            self.assertNotEqual(sbytes[0x311800:0x311820], self.base_bytes[0x311800:0x311820])
            self.assertEqual(sbytes[0x312800:0x314000], self.base_bytes[0x312800:0x314000])
            # Custom collision ROM decode matches staged JSON for Room $F7.
            src_rooms, _, _ = vcc._load_source(staged_cc)
            rom_rooms, _ = vcc._decode_rom(staged_rom)
            self.assertEqual(src_rooms[0xF7], rom_rooms[0xF7])
            self.assertEqual(len(rom_rooms[0xF7]), 700)
            # Spot check $6C water-gap tiles in rows 47..51 cols 43,44,51,52.
            for r in range(47, 52):
                for c in (43, 44, 51, 52):
                    self.assertEqual(rom_rooms[0xF7][r * 64 + c], 0x6C)

            # Re-staging exact identical output succeeds idempotently.
            res2 = subprocess.run(
                [
                    sys.executable,
                    str(PROPOSALS_DIR / "stage_shrine_origins.py"),
                    "--rom", str(self.base_rom),
                    "--variant", "two-room",
                    "--include-side-door-art",
                    "--stage-dir", str(tdir),
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(res2.returncode, 0, res2.stderr)

    def test_side_door_art_respects_bank62_owners_before_assembly(self):
        for gfx_pc in (0x311000, 0x311F00, 0x312800, 0x313000):
            with self.subTest(gfx_pc=hex(gfx_pc)):
                with self.assertRaisesRegex(ValueError, "must fit in"):
                    staging.apply_shrine_origins_edits(
                        self.base_bytes, include_side_door_art=True, gfx_pc=gfx_pc
                    )

    def test_refuses_protected_paths_and_unrelated_existing_files(self):
        for bad_dir in (ROOT / "Roms", ROOT / "DevBuilds", ROOT / "Data", Path("/tmp/foo.yazeproj")):
            res = subprocess.run(
                [
                    sys.executable,
                    str(PROPOSALS_DIR / "stage_shrine_origins.py"),
                    "--rom", str(self.base_rom),
                    "--stage-dir", str(bad_dir),
                ],
                capture_output=True, text=True,
            )
            self.assertNotEqual(res.returncode, 0)

        with tempfile.TemporaryDirectory(prefix="oos-origins-clobber-") as td:
            tdir = Path(td)
            existing = tdir / "shrine-origins-two-room.sfc"
            existing.write_bytes(b"do-not-overwrite")
            res = subprocess.run(
                [
                    sys.executable,
                    str(PROPOSALS_DIR / "stage_shrine_origins.py"),
                    "--rom", str(self.base_rom),
                    "--stage-dir", str(tdir),
                ],
                capture_output=True, text=True,
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertEqual(existing.read_bytes(), b"do-not-overwrite")


if __name__ == "__main__":
    unittest.main()
