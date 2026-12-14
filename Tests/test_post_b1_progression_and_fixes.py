#!/usr/bin/env python3
"""Comprehensive verification suite for Post-Beta-1 progression items & Beta 2 fixes.

Tests all five deliverables:
  1. Cane of Byrna (Item $18 -> ByrnaOwned $7EF3AC) decoupled from CustomRods ($7EF351).
  2. HeavySword_GrantBroken (Lupo OW $5E Goron, Abyss smith rescue gated) &
     HeavySword_Reforge (Smiths Hut Rm $0121 state 0 hook).
  3. Garrison $8B / $83 Owl (eon_owl.asm + sky_watch_log.asm) -> SkySoaringLearned=$A5
     when Song of Soaring (Flute >= 4) owned, without Sword Lv4 guard.
  4. Staged proposal script Scripts/Proposals/apply_post_b1_missing_items.py
     (--dry-run zero-write, --stage-dir staging, idempotency, safety guards).
  5. Beta 2 bugfixes:
     (5a) Retire harmful WallSel_RefreshSub0EPalette ($0E:942A); verify no mid-fade
          SUB=$0E flash and real transitions ($DB->$DC, $DB->$BF, $CC->$DC, $BE->$BF)
          refresh palettes via Palettes_Load_UnderworldSet ($1B:EE74).
     (5b) Ranch exit $2E / Entry 46 camera triggers ($02E1E9/$02E287) +
          OW $00 Epona spur-boost BG1H camera sync ($02:FF6E / $02:BD07) +
          OW $11 west-bridge statue ground clearance (HorseForm_ConstrainGroundInput).

All ROM builds and tests run exclusively inside TemporaryDirectory / memory with zero
writes to live .yazeproj/rom or shared Roms/oos*.sfc files.
"""
from __future__ import annotations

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
sys.path.insert(0, str(TESTS_DIR))
sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))

from d4_compiled_fight_check import Cpu  # noqa: E402
import apply_post_b1_missing_items as proposal  # noqa: E402


# Shared WRAM / SRAM constants (from Core/ram.asm & Core/sram.asm)
BG1H            = 0x00E0
BG2H            = 0x00E2
BG1V            = 0x00E6
BG2V            = 0x00E8
GAME_MODE       = 0x0010
SUBMODULE       = 0x0011
CGRAM_UPD       = 0x0015
INDOORS         = 0x001B
LINK_Y          = 0x0020
LINK_X          = 0x0022
LINK_DIR        = 0x002F
LINK_LAYER_MODE = 0x004D
OW_AREA         = 0x008A
OVERLAY_ID      = 0x008C
ROOM_ID         = 0x00A0
ROOM_ID_LO      = 0x00A0
JOY1_PRESS      = 0x00F6
SUBSCREEN_AREA  = 0x040A

CUR_GFX_SET     = 0x0AA2
CUR_PAL_OVERRIDE = 0x0AB6

MSG_ID_LO       = 0x1CF0
MSG_ID_HI       = 0x1CF1

# Sprite tables (Bank 7E indexed by X)
SPR_Y           = 0x0D00
SPR_X           = 0x0D10
SPR_YH          = 0x0D20
SPR_XH          = 0x0D30
SPR_ACTION      = 0x0D80
SPR_SUBTYPE     = 0x0E30
SPR_TYPE        = 0x0E20
SPR_STATE       = 0x0DD0
SPR_HITBOX      = 0x0F60
SPR_TIMER_E     = 0x0F10

# Palette WRAM
PAL_FADE_TARGET = 0x7EC007
PAL_MAIN_BUF    = 0x7EC300
PAL_ACTIVE_BUF  = 0x7EC500

# SRAM ($7EF000..$7EF4FF)
SRAM_BOW        = 0x7EF340
SRAM_FLUTE      = 0x7EF34C
SRAM_CUSTOM_RODS = 0x7EF351
SRAM_SWORD      = 0x7EF359
SRAM_CRYSTALS   = 0x7EF37A
CRYSTAL_D6_GORON_MINES = 0x01
SRAM_BYRNA_OWNED = 0x7EF3AC
SRAM_SKY_SOAR   = 0x7EF3B2
SRAM_SWORD_FLAGS = 0x7EF3BD
SRAM_ABYSS_FLAGS = 0x7EF3C9

# Epona WRAM / Mask state
CURRENT_MASK        = 0x02B2
HORSE_MASK_ID       = 0x09
HORSE_GROUND_ACTIVE = 0x7F5741
HORSE_INPUT_LOCK    = 0x7F574A

LIVE_YAZE_ROM = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")


def find_lakesnes() -> Path | None:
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


def find_asar() -> str | None:
    return os.environ.get("ASAR_BIN") or shutil.which("asar") or shutil.which("z3asm")


def find_z3ed() -> str | None:
    cand = shutil.which("z3ed")
    if cand:
        return cand
    home_cand = Path.home() / ".local" / "bin" / "z3ed"
    if home_cand.is_file():
        return str(home_cand)
    return None


def find_base_rom_readonly() -> Path | None:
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
_LAKESNES_TMP = None


def get_lakesnes_lib():
    global _LAKESNES_LIB, _LAKESNES_TMP
    if _LAKESNES_LIB is not None:
        return _LAKESNES_LIB
    src = find_lakesnes()
    if src is None:
        return None
    _LAKESNES_TMP = tempfile.TemporaryDirectory(prefix="oos-post-b1-lakesnes-")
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


def parse_wla_symbols(sym_path: Path) -> dict[str, int]:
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


# Items/all_items.asm "Bank2B Free Space" must not drop below this.
BANK2B_FREE_FLOOR = 1388

class FullRomCpu:
    """Minimal 65816 execution wrapper over a compiled ROM image and symbol map."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = bytearray(rom)
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, tuple[str, object | None]] = {}
        self.stub_hits: list[str] = []
        self.bad_writes: list[tuple[int, int]] = []
        self.read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self._read(a))
        self.write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self._write(a, v))
        self.idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.ptr = lib.cpu_init(None, self.read_cb, self.write_cb, self.idle_cb)
        self.cpu = self.ptr.contents
        self.reset_cpu()

    def reset_cpu(self) -> None:
        for flag in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped",
                     "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(self.cpu, flag, False)
        self.cpu.mf = True
        self.cpu.xf = True
        self.cpu.dp = 0x0000
        self.cpu.sp = 0x01FF
        self.cpu.a = 0
        self.cpu.x = 0
        self.cpu.y = 0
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

    def add_rtl_stub(self, addr: int, name: str, handler=None) -> None:
        self.stubs[addr] = (name, handler)

    @staticmethod
    def ram_offset(addr: int) -> int | None:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    @staticmethod
    def is_hw_reg(addr: int) -> bool:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if (bank & 0x7F) < 0x40 and ((0x2100 <= lo <= 0x21FF) or (0x4200 <= lo <= 0x43FF)):
            return True
        return False

    def _read(self, addr: int) -> int:
        if addr in self.stubs:
            name, fn = self.stubs[addr]
            self.stub_hits.append(name)
            if fn is not None:
                fn(self)
            return 0x6B  # RTL
        off = self.ram_offset(addr)
        if off is not None:
            return self.ram[off]
        if addr & 0x8000:
            pc = ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def _write(self, addr: int, val: int) -> None:
        off = self.ram_offset(addr)
        if off is not None:
            self.ram[off] = val & 0xFF
            return
        if self.is_hw_reg(addr):
            return
        self.bad_writes.append((addr, val & 0xFF))

    def get(self, addr: int) -> int:
        return self._read(addr)

    def get16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def put(self, addr: int, val: int) -> None:
        off = self.ram_offset(addr)
        assert off is not None, f"Non-RAM put at ${addr:06X}"
        self.ram[off] = val & 0xFF

    def word(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def clear_ram(self) -> None:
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
        limit: int = 60000,
    ) -> int:
        addr = self.sym(target) if isinstance(target, str) else target
        bank = (addr >> 16) & 0xFF
        cpu = self.cpu
        cpu.a = a & 0xFFFF
        cpu.x = x & 0xFFFF
        cpu.y = y & 0xFFFF
        cpu.mf = m8
        cpu.xf = x8
        cpu.c = False
        cpu.dp = 0x0000
        cpu.db = (bank if db is None else db) & 0xFF
        cpu.sp = 0x01FF
        cpu.k = bank
        cpu.pc = addr & 0xFFFF
        sentinel = (bank << 16) | 0x7000
        sp = cpu.sp
        if long_call:
            # RTL increments stacked 24-bit return address by +1 -> push $BB:6FFF
            self.put(sp, bank)
            self.put(sp - 1, 0x6F)
            self.put(sp - 2, 0xFF)
            cpu.sp = sp - 3
        else:
            # RTS increments stacked 16-bit return address by +1 -> push $6FFF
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
            f"Execution timed out after {limit} steps at ${(cpu.k<<16)|cpu.pc:06X} "
            f"(target=${addr:06X})"
        )


def build_mock_proj_rom() -> bytes:
    """Create minimal synthetic 2MB ROM matching PROJ_ROM offsets for standalone proposal tests."""
    rom = bytearray(0x200000)
    # Chest table at $01:E96E (PC 0x00E96E)
    for slot, room, item in (
        (37, 0x0066, 0x25),
        (47, 0x007C, 0x44),
        (57, 0x0099, 0x44),
        (75, 0x00D8, 0x41),
        (79, 0x00E8, 0x41),
        (93, 0x011C, 0x46),
        (95, 0x011E, 0x36),
    ):
        pc = proposal.CHEST_TABLE_PC + slot * 3
        rom[pc] = room & 0xFF
        rom[pc + 1] = (room >> 8) & 0x7F
        rom[pc + 2] = item

    # Rm $0109 header table pointer ($01:B5E7 = 0x22, $22:8000 + $0109*2 = $90FE)
    rom[proposal.ROOM_HDR_PTR_OPERAND_BANK_PC] = 0x22
    ptr_pc = proposal.ROOM_HDR_PTR_TABLE_PC + 0x0109 * 2
    rom[ptr_pc] = 0xFE
    rom[ptr_pc + 1] = 0x90
    hdr_pc = 0x1110FE
    rom[hdr_pc : hdr_pc + 4] = bytes([0x01, 0x05, 0x03, 0x05])

    # Exit 55 -> Rm $0102, parent $5C (Eon Abyss Vasu — must stay untouched)
    rm_pc = 0x015D8A + 55 * 2
    rom[rm_pc] = 0x02
    rom[rm_pc + 1] = 0x01
    rom[0x015E28 + 55] = 0x5C
    return bytes(rom)


class PostB1ProposalScriptTests(unittest.TestCase):
    """Tests for Deliverable 4 (Scripts/Proposals/apply_post_b1_missing_items.py)."""

    def test_protected_paths_refused_for_writes(self):
        for bad_target in (
            LIVE_YAZE_ROM,
            LIVE_YAZE_ROM.parent / "sub" / "test.sfc",
            Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168x.sfc"),
            ROOT / "Roms" / "oos168.sfc",
        ):
            self.assertIsNotNone(proposal.is_protected_write_target(bad_target), str(bad_target))

        with tempfile.TemporaryDirectory(prefix="oos-prop-guard-") as td:
            src = Path(td) / "mock_proj.sfc"
            src.write_bytes(build_mock_proj_rom())
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "Scripts/Proposals/apply_post_b1_missing_items.py"),
                    "--rom",
                    str(src),
                    "--stage-dir",
                    str(ROOT / "Roms"),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 3, proc.stderr)

    def test_dry_run_and_staged_application_and_idempotency(self):
        with tempfile.TemporaryDirectory(prefix="oos-prop-stage-") as td:
            tdir = Path(td)
            src = tdir / "readonly_proj.sfc"
            raw = build_mock_proj_rom()
            src.write_bytes(raw)
            src.chmod(0o444)
            stage_dir = tdir / "staged"

            # 1. --dry-run creates zero outputs and returns valid JSON
            r_dry = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "Scripts/Proposals/apply_post_b1_missing_items.py"),
                    "--rom",
                    str(src),
                    "--dry-run",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            doc_dry = json.loads(r_dry.stdout)
            self.assertEqual(doc_dry["mode"], "dry-run")
            self.assertIsNone(doc_dry["staged_rom"])
            self.assertEqual(doc_dry["patch_count"], 8)
            self.assertFalse(stage_dir.exists())
            self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(), hashlib.sha256(raw).hexdigest())

            # 2. --stage-dir writes only staged output, never mutates src
            r_stg = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "Scripts/Proposals/apply_post_b1_missing_items.py"),
                    "--rom",
                    str(src),
                    "--stage-dir",
                    str(stage_dir),
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            doc_stg = json.loads(r_stg.stdout)
            staged = Path(doc_stg["staged_rom"])
            self.assertTrue(staged.is_file())
            self.assertEqual(src.read_bytes(), raw)

            out = staged.read_bytes()
            self.assertEqual(out[proposal.CHEST_TABLE_PC + 37 * 3 + 2], 0x0B)  # Bow Lv1
            self.assertEqual(out[proposal.CHEST_TABLE_PC + 57 * 3 + 2], 0x1C)  # Titan's Mitt
            self.assertEqual(out[proposal.CHEST_TABLE_PC + 47 * 3 + 2], 0x06)  # Mirror Shield
            self.assertEqual(out[proposal.CHEST_TABLE_PC + 75 * 3 + 2], 0x2A)  # Red Boomerang
            self.assertEqual(out[proposal.CHEST_TABLE_PC + 79 * 3 + 2], 0x16)  # Bottle #2
            self.assertEqual(out[proposal.CHEST_TABLE_PC + 95 * 3 + 2], 0x16)  # Bottle #3
            self.assertEqual(out[proposal.CHEST_TABLE_PC + 93 * 3 + 2], 0x16)  # Bottle #4
            self.assertEqual(out[0x1110FE], 0x00)                             # Rm $0109 is_dark=false
            self.assertEqual(out[0x015E28 + 55], 0x5C)                        # Exit 55 remains Eon Abyss $5C

            # 3. Idempotent re-run leaves hash identical
            r_re = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "Scripts/Proposals/apply_post_b1_missing_items.py"),
                    "--rom",
                    str(staged),
                    "--dry-run",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            doc_re = json.loads(r_re.stdout)
            self.assertEqual(doc_re["input_sha256"], doc_re["output_sha256"])
            self.assertTrue(all(a["status"] == "already_applied" for a in doc_re["actions"]))

    def test_dry_run_against_readonly_copy_of_live_yaze_rom_if_present(self):
        if not LIVE_YAZE_ROM.is_file():
            self.skipTest("Live yazeproj ROM not present on this host")
        before_stat = LIVE_YAZE_ROM.stat()
        with tempfile.TemporaryDirectory(prefix="oos-yaze-ro-") as td:
            ro_copy = Path(td) / "yaze_ro_copy.sfc"
            shutil.copyfile(LIVE_YAZE_ROM, ro_copy)
            ro_copy.chmod(0o444)
            res = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "Scripts/Proposals/apply_post_b1_missing_items.py"),
                    "--rom",
                    str(ro_copy),
                    "--dry-run",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            doc = json.loads(res.stdout)
            self.assertEqual(doc["mode"], "dry-run")
            self.assertEqual(doc["patch_count"], 8)
        after_stat = LIVE_YAZE_ROM.stat()
        self.assertEqual((before_stat.st_mtime_ns, before_stat.st_size),
                         (after_stat.st_mtime_ns, after_stat.st_size))


class PostB1CompiledFullRomTests(unittest.TestCase):
    """Compiled 65816 LakeSnes + build checks on disposable Oracle_main.asm build."""

    @classmethod
    def setUpClass(cls):
        cls.asar = find_asar()
        cls.base_rom = find_base_rom_readonly()
        cls.lib = get_lakesnes_lib()
        cls.z3ed = find_z3ed()
        if not cls.asar or not cls.base_rom or not cls.lib or not cls.z3ed:
            raise unittest.SkipTest("asar, read-only base oos168.sfc, z3ed, or lakesnes missing")

        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-post-b1-rom-")
        tdir = Path(cls._tmp.name)
        cls.rom_path = tdir / "oos168_test.sfc"
        cls.sym_path = tdir / "oos168_test.sym"
        cls.build_log_path = tdir / "oos168_test.asm.log"
        # Lazy import: test_oosx_stage_a_expansion imports this module as pb1.
        import test_oosx_stage_a_expansion as oosx_t

        if oosx_t._detect_native_ow_revision(cls.base_rom) == 5:
            # Revision5 base (Roms/oos168.sfc since 2026-12-06): the ordinary
            # native-overworld stage below refuses it (lyra_native_loaders.py
            # "Ordinary Build requires the installed revision3 or revision4
            # special-overworld format"). Build through the shared harness,
            # which binds a .yazeproj copy and passes --experimental-page-tile16
            # like a Yaze Build (row 573, d5fa38ade; as 2b98c09d6/9bcbb406d).
            cls.build_stdout, _shadow, shadow_td = oosx_t._shadow_assemble(
                cls.base_rom, cls.rom_path, cls.sym_path, cls.asar, cls.z3ed
            )
            cls.addClassCleanup(shadow_td.cleanup)
            cls.build_log_path.write_text(cls.build_stdout, encoding="utf-8")
        else:
            shadow = tdir / "src"
            shadow.mkdir()

            # Build isolated shadow source tree inside TemporaryDirectory so generated
            # .cache/ and Dungeons/generated/d4_water/ never pollute the worktree.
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
            if (ROOT / "Dungeons" / "generated" / "water_gate_runtime_tables.asm").is_file():
                shutil.copy2(
                    ROOT / "Dungeons" / "generated" / "water_gate_runtime_tables.asm",
                    shadow / "Dungeons" / "generated" / "water_gate_runtime_tables.asm",
                )
            (shadow / ".cache").mkdir()

            cls.rom_path = tdir / "oos168_test.sfc"
            cls.sym_path = tdir / "oos168_test.sym"
            shutil.copyfile(cls.base_rom, cls.rom_path)

            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "Scripts" / "Build" / "lyra_native_loaders.py"),
                    "--rom",
                    str(cls.rom_path),
                    "--constants",
                    str(shadow / ".cache" / "special_overworld_reader_constants.asm"),
                    "--build-cache",
                    str(shadow / ".cache"),
                    "--z3ed",
                    cls.z3ed,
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
                    str(cls.rom_path),
                    "--output",
                    str(shadow / "Dungeons" / "generated"),
                    "--z3ed",
                    cls.z3ed,
                ],
                check=True,
                capture_output=True,
                text=True,
            )

            res = subprocess.run(
                [
                    cls.asar,
                    "--no-title-check",
                    "-I" + str(shadow),
                    "--symbols=wla",
                    f"--symbols-path={cls.sym_path}",
                    str(shadow / "Oracle_main.asm"),
                    str(cls.rom_path),
                ],
                cwd=str(shadow),
                capture_output=True,
                text=True,
            )
            assert res.returncode == 0, f"asar build failed:\n{res.stdout}\n{res.stderr}"
            cls.build_stdout = res.stdout
            cls.build_log_path = tdir / "oos168_test.asm.log"
            cls.build_log_path.write_text(res.stdout + res.stderr, encoding="utf-8")
        cls.rom_bytes = cls.rom_path.read_bytes()
        cls.labels = parse_wla_symbols(cls.sym_path)

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "_tmp") and cls._tmp is not None:
            cls._tmp.cleanup()

    def _make_cpu(self) -> FullRomCpu:
        return FullRomCpu(self.lib, self.rom_bytes, self.labels)

    def _snes_read2(self, snes_addr: int) -> int:
        pc = ((snes_addr >> 16) & 0x7F) * 0x8000 + (snes_addr & 0x7FFF)
        return self.rom_bytes[pc] | (self.rom_bytes[pc + 1] << 8)

    def _snes_read1(self, snes_addr: int) -> int:
        pc = ((snes_addr >> 16) & 0x7F) * 0x8000 + (snes_addr & 0x7FFF)
        return self.rom_bytes[pc]

    # --- Build & Bank Allocation Verification ---

    def test_bank2b_frozen_and_new_routines_in_bank6a_and_no_zscream_overlap(self):
        # 1. All new routines must reside in exclusive Bank $6A
        for name in (
            "HeavySword_LupoGoronTalk",
            "HeavySword_SmithState0Hook",
            "SkyWatchLog_GrantFromGarrisonOwl",
            "EonOwl_Garrison_Prep",
            "EonOwl_Garrison_Main",
            "OverworldCam_OverlayDriftAndSyncBG1",
        ):
            addr = self.labels.get(f"Oracle_{name}") or self.labels.get(name)
            self.assertIsNotNone(addr, f"Missing symbol {name}")
            self.assertEqual((addr >> 16) & 0xFF, 0x6A, f"{name} expected in Bank $6A, got ${addr:06X}")
        self.assertNotIn("WallSel_RefreshSub0EPalette", self.labels)
        self.assertNotIn("Oracle_WallSel_RefreshSub0EPalette", self.labels)

        # 2. Zero Bank $2B regressions vs b7634cb6 (392 B free -> 516 B free after midframe/guards savings)
        m = re.search(r"Bank2B Free Space:\s*(\d+)\s+bytes", self.build_stdout)
        self.assertIsNotNone(m, f"Bank2B Free Space line missing:\n{self.build_stdout}")
        # Regression floor: master beefc496 measures 1388 B free.
        self.assertGreaterEqual(int(m.group(1)), BANK2B_FREE_FLOOR, "Bank $2B free space shrank")

        # 3. ZScream overlap check passes against this temporary .sym. Shadow
        # builds record sources under a scratch prefix; normalize them to
        # repo-relative paths so the source-keyed allowlists match, as
        # test_oosx_stage_a_expansion does (row 573).
        import test_oosx_stage_a_expansion as oosx_t

        norm_sym = self.sym_path.with_name("oos168_test.norm.sym")
        norm_sym.write_text(
            oosx_t._normalize_sym_source_files(
                self.sym_path.read_text(encoding="utf-8", errors="replace"), ROOT
            ),
            encoding="utf-8",
        )
        z_res = subprocess.run(
            [
                sys.executable,
                str(ROOT / "Scripts" / "Build" / "check_zscream_overlap.py"),
                "--symbols",
                str(norm_sym),
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(z_res.returncode, 0, z_res.stdout + z_res.stderr)

        # 4. Bank headroom check passes against this temporary build log
        b_res = subprocess.run(
            [
                sys.executable,
                str(ROOT / "Scripts" / "Build" / "bank_headroom.py"),
                "--log",
                str(self.build_log_path),
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(b_res.returncode, 0, b_res.stdout + b_res.stderr)

    # --- Deliverable 1: Byrna Item $18 Decoupled from CustomRods ---

    def test_byrna_item_18_writes_byrna_owned_without_touching_custom_rods(self):
        # Verify ROM table & spike cave chest bytes
        self.assertEqual(self._snes_read2(0x098518), 0xF3AC)  # ByrnaOwned & $FFFF
        self.assertEqual(self._snes_read1(0x098598), 0x01)    # Value = $01
        self.assertEqual(self._snes_read1(0x01EA82), 0x17)    # Rm $0117 lo
        self.assertEqual(self._snes_read1(0x01EA83), 0x01)    # Rm $0117 hi
        self.assertEqual(self._snes_read1(0x01EA84), 0x18)    # Item $18

        cpu = self._make_cpu()
        try:
            # Stub UI message queue ($0FF540), item graphic/HUD refresh ($02.. / $07..) if needed,
            # or run real Link_ReceiveItem worker ($09:85E8) -> calls Bank $2B receipt write!
            # Stub ShowItemMessage if triggered after SRAM write.
            # Test both CustomRods=0 (unowned) and CustomRods=1 (Fishing Rod owned).
            for initial_rods in (0x00, 0x01):
                cpu.clear_ram()
                cpu.put(SRAM_CUSTOM_RODS, initial_rods)
                cpu.put(SRAM_BYRNA_OWNED, 0x00)
                cpu.put(LINK_LAYER_MODE, 0x00)
                cpu.put(0x02E9, 0x01)  # from chest / script flag avoiding Link hand pose hang
                # Stub UI dialogue ($0FF540) and item graphics upload/decomp ($0DDB7F, $00D4ED)
                # so Link_ReceiveItem ($07:99AD -> $09:85E8 -> $2B:90E9) completes without NMI.
                cpu.add_rtl_stub(0x0FF540, "ShowMessage_RTL")
                cpu.add_rtl_stub(0x0DDB7F, "LoadItemGfx_RTL")
                cpu.add_rtl_stub(0x00D4ED, "ItemGfxDecomp_RTL")
                cpu.call(0x0799AD, y=0x18, a=0, db=0x07, m8=True, x8=True, limit=40000)
                self.assertEqual(cpu.get(SRAM_BYRNA_OWNED), 0x01,
                                 f"Item $18 must set ByrnaOwned=1 (initial_rods={initial_rods})")
                self.assertEqual(cpu.get(SRAM_CUSTOM_RODS), initial_rods,
                                 f"Item $18 must NOT mutate CustomRods (initial_rods={initial_rods})")
        finally:
            cpu.close()

    # --- Deliverable 2: HeavySword_GrantBroken & HeavySword_Reforge ---

    def _setup_talk(
        self,
        cpu: FullRomCpu,
        *,
        x: int = 2,
        sy: int = 0x50,
        sx: int = 0x80,
        syh: int = 0x06,
        spr_type: int = 0xF2,
        spr_nbroam: int = 0x85,
        spr_bump: int = 0x02,
    ):
        spr_y16 = (syh << 8) + sy
        cpu.put(SPR_Y + x, sy)
        cpu.put(SPR_YH + x, syh)
        cpu.put(SPR_X + x, sx)
        cpu.put(SPR_XH + x, 0x00)
        cpu.put(SPR_TYPE + x, spr_type)
        cpu.put(0x0E40 + x, spr_nbroam)  # bit 7 = harmless NPC ($0DB080 table)
        cpu.put(0x0CD2 + x, spr_bump)
        cpu.word(0x0FD8, sx)
        cpu.word(0x0FDA, spr_y16)
        cpu.put(SPR_TIMER_E + x, 0x00)
        cpu.put(SPR_HITBOX + x, 0x00)
        # Position Link 6px south of sprite center facing UP ($2F = 0) and pressing A ($F6 = $80)
        cpu.word(LINK_Y, spr_y16 + 6)
        cpu.word(LINK_X, sx)
        cpu.put(LINK_DIR, 0x00)
        cpu.put(LINK_LAYER_MODE, 0x00)
        cpu.put(JOY1_PRESS, 0x80)
        cpu.add_rtl_stub(0x0FF540, "DialogueStub")

    def test_heavy_sword_lupo_goron_and_smith_reforge(self):
        cpu = self._make_cpu()
        try:
            talk = cpu.sym("HeavySword_LupoGoronTalk")
            smith_hook = cpu.sym("HeavySword_SmithState0Hook")

            # 1. Southern Lupo Goron (SprYH >= 7) on OW $5E: standard msg $01B0, no broken blade
            cpu.clear_ram()
            cpu.put(OW_AREA, 0x5E)
            self._setup_talk(cpu, syh=0x07)
            cpu.call(talk, x=2, db=0x7E, long_call=True)
            self.assertEqual(cpu.get16(MSG_ID_LO), 0x01B0)
            self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), 0x00)

            # 2. North Lupo Goron (SprYH = 6), Abyss rescue flag NOT set -> refuses grant ($01B0)
            cpu.clear_ram()
            cpu.put(OW_AREA, 0x5E)
            cpu.put(SRAM_ABYSS_FLAGS, 0x00)
            self._setup_talk(cpu, syh=0x06)
            cpu.call(talk, x=2, db=0x7E, long_call=True)
            self.assertEqual(cpu.get16(MSG_ID_LO), 0x01B0)
            self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), 0x00)

            # 3. North Lupo Goron (SprYH = 6), Abyss rescue ($7EF3C9 & $20) set -> grants broken blade!
            cpu.clear_ram()
            cpu.put(OW_AREA, 0x5E)
            cpu.put(SRAM_ABYSS_FLAGS, 0x20)
            self._setup_talk(cpu, syh=0x06)
            cpu.call(talk, x=2, db=0x7E, long_call=True)
            self.assertEqual(cpu.get16(MSG_ID_LO), 0x01B2)
            flags_after_grant = cpu.get(SRAM_SWORD_FLAGS)
            self.assertEqual(flags_after_grant & 0x85, 0x81,
                             f"Expected owned+broken+equipped ($81), got ${flags_after_grant:02X}")

            # 4. Talking again preserves flags and does not downgrade or lose blade
            cpu.put(JOY1_PRESS, 0x80)
            cpu.call(talk, x=2, db=0x7E, long_call=True)
            self.assertEqual(cpu.get(SRAM_SWORD_FLAGS) & 0x85, 0x81)

            # 5. Smith State 0 hook ($06:B404 -> JML $6A8047): without rescue flag ($7EF3C9 & $20 == 0),
            #    routes to wait msg $00DF
            smith_entry = 0x06B404
            self.assertEqual(self._snes_read1(smith_entry), 0x5C)  # JML opcode
            self.assertEqual((self._snes_read2(smith_entry + 1) | (self._snes_read1(smith_entry + 3) << 16)), smith_hook)
            cpu.clear_ram()
            cpu.put(SRAM_ABYSS_FLAGS, 0x00)
            cpu.put(SRAM_SWORD_FLAGS, 0x81)
            self._setup_talk(cpu, syh=0x00, spr_type=0x1A, spr_nbroam=0x82, spr_bump=0x07)
            cpu.call(smith_entry, x=2, db=0x06, long_call=False)
            self.assertEqual(cpu.get16(MSG_ID_LO), 0x00DF)
            self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), 0x81)

            # 6. Smith State 0 hook: rescued + NO broken blade -> vanilla dialog ($00D8), no reforge
            cpu.clear_ram()
            cpu.put(SRAM_ABYSS_FLAGS, 0x20)
            cpu.put(SRAM_SWORD_FLAGS, 0x00)
            self._setup_talk(cpu, syh=0x00, spr_type=0x1A, spr_nbroam=0x82, spr_bump=0x07)
            cpu.call(smith_entry, x=2, db=0x06, long_call=False)
            self.assertEqual(cpu.get16(MSG_ID_LO), 0x00D8)
            self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), 0x00)

            # 6b. Smith State 0 hook: rescued + Broken Greatblade ($81) WITHOUT D6 ($7EF37A & $01 == 0)
            #     -> vanilla rescued dialog ($00D8) and preserves SRAM_SWORD_FLAGS == $81
            cpu.clear_ram()
            cpu.put(SRAM_ABYSS_FLAGS, 0x20)
            cpu.put(SRAM_CRYSTALS, 0x00)
            cpu.put(SRAM_SWORD_FLAGS, 0x81)
            self._setup_talk(cpu, syh=0x00, spr_type=0x1A, spr_nbroam=0x82, spr_bump=0x07)
            cpu.call(smith_entry, x=2, db=0x06, long_call=False)
            self.assertEqual(cpu.get16(MSG_ID_LO), 0x00D8)
            self.assertEqual(cpu.get(SRAM_SWORD_FLAGS), 0x81)

            # 7a. Smith State 0 hook: rescued + D6 + Broken Greatblade unequipped ($81) -> reforges ($85) without clobbering equipped sword
            cpu.clear_ram()
            cpu.put(SRAM_ABYSS_FLAGS, 0x20)
            cpu.put(SRAM_CRYSTALS, cpu.get(SRAM_CRYSTALS) | CRYSTAL_D6_GORON_MINES)
            cpu.put(SRAM_SWORD_FLAGS, 0x81)
            cpu.put(SRAM_SWORD, 0x01)
            self._setup_talk(cpu, syh=0x00, spr_type=0x1A, spr_nbroam=0x82, spr_bump=0x07)
            cpu.call(smith_entry, x=2, db=0x06, long_call=False)
            self.assertEqual(cpu.get16(MSG_ID_LO), 0x00DE)
            reforged = cpu.get(SRAM_SWORD_FLAGS)
            self.assertEqual(reforged & 0x87, 0x85, f"Expected reforged unequipped ($85), got ${reforged:02X}")
            self.assertEqual(cpu.get(SRAM_SWORD), 0x01)

            # 7b. Smith State 0 hook: rescued + D6 + Broken Greatblade equipped ($83) -> sets $87 AND upgrades $7EF359=3
            #     Allow ~285k cycles for DecompressSwordGraphics_Long + Palettes_Load_Sword + AbyssGbc_ItemsFx sync.
            cpu.clear_ram()
            cpu.put(SRAM_ABYSS_FLAGS, 0x20)
            cpu.put(SRAM_CRYSTALS, cpu.get(SRAM_CRYSTALS) | CRYSTAL_D6_GORON_MINES)
            cpu.put(SRAM_SWORD_FLAGS, 0x83)
            cpu.put(SRAM_SWORD, 0x01)
            self._setup_talk(cpu, syh=0x00, spr_type=0x1A, spr_nbroam=0x82, spr_bump=0x07)
            cpu.call(smith_entry, x=2, db=0x06, long_call=False, limit=400000)
            self.assertEqual(cpu.bad_writes, [])
            self.assertEqual(cpu.get16(MSG_ID_LO), 0x00DE)
            self.assertEqual(cpu.get(SRAM_SWORD_FLAGS) & 0x87, 0x87)
            self.assertEqual(cpu.get(SRAM_SWORD), 0x03, "Equipped HeavySword_Reforge must upgrade active sword to Lv3")
        finally:
            cpu.close()

    # --- Deliverable 3: Garrison Owl SkySoaringLearned ---

    def test_garrison_owl_grants_sky_soaring_without_sword_lv4(self):
        cpu = self._make_cpu()
        try:
            prep = cpu.sym("EonOwl_Garrison_Prep")
            main = cpu.sym("EonOwl_Garrison_Main")

            # 1. Prep routes OW $8B and parent $83 -> SprAction 6, leaves $0E untouched
            for area, expected in ((0x8B, 0x06), (0x83, 0x06), (0x0E, 0x00)):
                cpu.clear_ram()
                cpu.put(OW_AREA, area)
                cpu.put(SPR_ACTION + 3, 0x00)
                cpu.call(prep, x=3, db=0x7E, long_call=True)
                self.assertEqual(cpu.get(SPR_ACTION + 3), expected, f"area=${area:02X}")

            # 2. On parent $83 top half ($040A=$83 != $8B), Garrison main does nothing
            cpu.clear_ram()
            cpu.put(OW_AREA, 0x83)
            cpu.put(SUBSCREEN_AREA, 0x83)
            cpu.put(SRAM_FLUTE, 0x04)
            self._setup_talk(cpu, x=3, syh=0x00, spr_type=0x0A, spr_nbroam=0x83, spr_bump=0x00)
            cpu.call(main, x=3, db=0x7E, long_call=True)
            self.assertEqual(cpu.get(SRAM_SKY_SOAR), 0x00)

            # 3. On OW $8B (subscreen=$8B, area=$83): Flute=3 (< Soaring) -> $00E6, no unlock
            cpu.clear_ram()
            cpu.put(OW_AREA, 0x83)
            cpu.put(SUBSCREEN_AREA, 0x8B)
            cpu.put(SRAM_FLUTE, 0x03)
            self._setup_talk(cpu, x=3, syh=0x00, spr_type=0x0A, spr_nbroam=0x83, spr_bump=0x00)
            cpu.call(main, x=3, db=0x7E, long_call=True)
            self.assertEqual(cpu.get16(MSG_ID_LO), 0x00E6)
            self.assertEqual(cpu.get(SRAM_SKY_SOAR), 0x00)

            # 4. On OW $8B with Flute=4 (Song of Soaring) and NO Sword L4 (Sword=1) -> grants $A5!
            for sword_lv in (0x00, 0x01, 0x02, 0x03):
                cpu.clear_ram()
                cpu.put(OW_AREA, 0x8B)
                cpu.put(SUBSCREEN_AREA, 0x8B)
                cpu.put(SRAM_FLUTE, 0x04)
                cpu.put(SRAM_SWORD, sword_lv)
                self._setup_talk(cpu, x=3, syh=0x00, spr_type=0x0A, spr_nbroam=0x83, spr_bump=0x00)
                cpu.call(main, x=3, db=0x7E, long_call=True)
                self.assertEqual(cpu.get(SRAM_SKY_SOAR), 0xA5,
                                 f"Expected SkySoaringLearned=$A5 at SwordLv={sword_lv}")
                self.assertEqual(cpu.get16(MSG_ID_LO), 0x0287)
        finally:
            cpu.close()

    # --- Deliverable 5a: Retire WallSel_RefreshSub0EPalette & Verify Transitions ---

    def test_d5_sub0e_no_midfade_flash_and_real_transitions_refresh_palette(self):
        cpu = self._make_cpu()
        try:
            load_tile_attr = 0x0E942A
            load_underworld_pal = 0x1BEE74

            def load_room_header_and_attr(room_id: int, mode: int, submod: int, fade_target: int) -> None:
                cpu.word(ROOM_ID, room_id)
                cpu.put(INDOORS, 0x01)
                cpu.put(GAME_MODE, mode)
                cpu.put(SUBMODULE, submod)
                cpu.put(PAL_FADE_TARGET, fade_target)
                cpu.put(CGRAM_UPD, 0x00)
                cpu.call(cpu.sym("WallSel_HeaderGfx"), long_call=True)
                cpu.call(load_tile_attr, long_call=True)

            def full_room_pal_load(room_id: int, mode: int = 0x07, submod: int = 0x0E) -> tuple[int, bytes]:
                load_room_header_and_attr(room_id, mode=mode, submod=submod, fade_target=0x1F)
                cpu.call(load_underworld_pal, long_call=True)
                return (
                    cpu.get(CUR_PAL_OVERRIDE),
                    bytes(cpu.get(PAL_MAIN_BUF + 0x40 + i) for i in range(0x20)),
                )

            # 1. Start in Rm $00DB (WallSel profile palette $26).
            cpu.clear_ram()
            pal_id_db, pal_db_main = full_room_pal_load(0x00DB)
            self.assertEqual(pal_id_db, 0x26)

            # 2. Simulate SUB=$0E B0=$03 immediately after ApplyPaletteFilter .swap:
            #    $7EC007 was reset to $00 while $7EC500 is still faded black.
            #    WallSel_LoadTileAttr ($0E:942A) must NOT copy $7EC300->$7EC500 or set $15=1.
            sentinel_black = bytes(0x20)
            for i, b in enumerate(sentinel_black):
                cpu.put(PAL_ACTIVE_BUF + 0x40 + i, b)
            load_room_header_and_attr(0x00DC, mode=0x07, submod=0x0E, fade_target=0x00)
            self.assertEqual(cpu.get(CUR_PAL_OVERRIDE), 0x24)
            self.assertEqual(
                bytes(cpu.get(PAL_ACTIVE_BUF + 0x40 + i) for i in range(0x20)),
                sentinel_black,
                "WallSel_LoadTileAttr must not flash $7EC500 when SUB=$0E B0=$03 resets $7EC007=0",
            )
            self.assertEqual(cpu.get(CGRAM_UPD), 0x00)

            # 3. Completing the transition palette load via Palettes_Load_UnderworldSet ($1B:EE74)
            #    cleanly overwrites leaked $26 across $DB->$DC and $DB->$BF, and handles $CC->$DC / $BE->$BF.
            cpu.call(load_underworld_pal, long_call=True)
            pal_dc_main = bytes(cpu.get(PAL_MAIN_BUF + 0x40 + i) for i in range(0x20))
            self.assertNotEqual(pal_dc_main, pal_db_main)

            pal_id_bf, pal_bf_main = full_room_pal_load(0x00BF)
            self.assertEqual(pal_id_bf, 0x24)
            self.assertNotEqual(pal_bf_main, pal_db_main)

            full_room_pal_load(0x00CC, submod=0x02)
            pal_id_cc_dc, pal_cc_dc_main = full_room_pal_load(0x00DC, submod=0x02)
            self.assertEqual(pal_id_cc_dc, 0x24)
            self.assertEqual(pal_cc_dc_main, pal_dc_main)

            full_room_pal_load(0x00BE, submod=0x0E)
            pal_id_be_bf, pal_be_bf_main = full_room_pal_load(0x00BF, submod=0x0E)
            self.assertEqual(pal_id_be_bf, 0x24)
            self.assertEqual(pal_be_bf_main, pal_bf_main)
        finally:
            cpu.close()

    def test_ranch_exit_2e_camera_triggers_and_ow00_epona_sync(self):
        # Verify Claude 8b2f8e6a / Overworld/ranch_exit_2e_landing.asm entry $2E bytes.
        expected_words = {
            0x02DED3: 0x11AA,  # exit_vram_addr[$2E]
            0x02DF71: 0x0239,  # vertical_scroll[$2E]
            0x02E00F: 0x0150,  # horizontal_scroll[$2E]
            0x02E0AD: 0x0289,  # y_coordinate[$2E]
            0x02E14B: 0x01C8,  # x_coordinate[$2E]
            0x02E1E9: 0x02A8,  # camera_trigger_y[$2E] = vertical_scroll + $6F
            0x02E287: 0x01CF,  # camera_trigger_x[$2E] = horizontal_scroll + $7F
        }
        for snes_addr, expected in expected_words.items():
            self.assertEqual(
                self._snes_read2(snes_addr),
                expected,
                f"Ranch exit $2E mismatch at ${snes_addr:06X}",
            )

        # Confirm Ranch exit $2E landing scroll window + Epona ride on OW $00 preserves BG1=BG2 sync.
        cpu = self._make_cpu()
        try:
            cam_long = 0x02FF6E
            cpu.clear_ram()
            cpu.put(OW_AREA, 0x00)
            cpu.word(OVERLAY_ID, 0x00FF)
            cpu.put(CURRENT_MASK, HORSE_MASK_ID)
            cpu.put(HORSE_GROUND_ACTIVE, 0x01)
            cpu.word(LINK_Y, 0x0289)
            cpu.word(LINK_X, 0x01C8)
            cpu.word(BG1H, 0x0150)
            cpu.word(BG2H, 0x0150)
            cpu.word(BG1V, 0x0239)
            cpu.word(BG2V, 0x0239)
            # Scroll triggers seeded directly from exit $2E ($02A8 / $01CF)
            cpu.word(0x0618, 0x02A8)
            cpu.word(0x061A, 0x02A8)
            cpu.word(0x061C, 0x01CF)
            cpu.word(0x061E, 0x01CF)
            cpu.word(0x0602, 0x0700)
            cpu.word(0x0606, 0x0700)
            cpu.word(0x0612, 0x0700)
            cpu.word(0x0616, 0x0700)

            # Standing at Ranch exit $2E landing produces zero initial camera ratchet
            cpu.put(0x0031, 0x00)
            cpu.put(0x0030, 0x00)
            cpu.call(cam_long, db=0x02, long_call=True, m8=False, x8=True, limit=40000)
            self.assertEqual(cpu.get16(BG1H), 0x0150)
            self.assertEqual(cpu.get16(BG2H), 0x0150)
            self.assertEqual(cpu.get16(BG1V), 0x0239)
            self.assertEqual(cpu.get16(BG2V), 0x0239)

            for step_x in [2, 3] * 20 + [-3, -2] * 20:
                cpu.word(LINK_X, cpu.get16(LINK_X) + step_x)
                cpu.put(0x0031, step_x & 0xFF)
                cpu.put(0x0030, 0x00)
                cpu.call(cam_long, db=0x02, long_call=True, m8=False, x8=True, limit=40000)
                self.assertEqual(cpu.get16(BG1H), cpu.get16(BG2H))
                self.assertEqual(cpu.get16(BG1V), cpu.get16(BG2V))
        finally:
            cpu.close()

    # --- Deliverable 5b: OW $00 Epona BG1H Drift + OW $11 West Bridge Audit ---

    def test_ow00_epona_camera_scroll_keeps_bg1h_synced_and_preserves_overlays(self):
        cpu = self._make_cpu()
        try:
            cam_long = 0x02FF6E

            # Simulate Epona spur gallop east then west across x=512 on OW $00 ($8C=$FF no overlay)
            cpu.clear_ram()
            cpu.put(OW_AREA, 0x00)
            cpu.word(OVERLAY_ID, 0x00FF)
            cpu.put(CURRENT_MASK, HORSE_MASK_ID)
            cpu.put(HORSE_GROUND_ACTIVE, 0x01)
            cpu.word(LINK_Y, 0x0120)
            cpu.word(LINK_X, 0x01C0)  # x = 448, approaches and crosses x = 512
            cpu.word(BG1H, 0x0140)
            cpu.word(BG2H, 0x0140)
            cpu.word(BG1V, 0x0098)
            cpu.word(BG2V, 0x0098)
            # Scroll clamp bounds wide open (west/east/north/south)
            cpu.word(0x0600, 0x0000)  # min V
            cpu.word(0x0602, 0x0700)  # max V
            cpu.word(0x0604, 0x0000)  # min H
            cpu.word(0x0606, 0x0700)  # max H
            cpu.word(0x0610, 0x0000)
            cpu.word(0x0612, 0x0700)
            cpu.word(0x0614, 0x0000)
            cpu.word(0x0616, 0x0700)

            for step_x in ([3, 4] * 40) + ([-4, -3] * 25):
                lx = cpu.get16(LINK_X) + step_x
                cpu.word(LINK_X, lx)
                cpu.put(0x0031, step_x & 0xFF)  # horizontal Link movement delta
                cpu.put(0x0030, 0x00)
                cpu.call(cam_long, db=0x02, long_call=True, m8=False, x8=True, limit=40000)
                bg1h = cpu.get16(BG1H)
                bg2h = cpu.get16(BG2H)
                bg1v = cpu.get16(BG1V)
                bg2v = cpu.get16(BG2V)
                self.assertEqual(bg1h, bg2h, f"BG1H drifted from BG2H at lx={lx}: BG1H={bg1h}, BG2H={bg2h}")
                self.assertEqual(bg1v, bg2v, f"BG1V drifted from BG2V at lx={lx}: BG1V={bg1v}, BG2V={bg2v}")

            # Verify Sky Clouds ($8C=$94) STILL preserves 0.5x parallax (BG1H != BG2H)
            cpu.word(OVERLAY_ID, 0x0094)
            cpu.word(BG1H, 0x0100)
            cpu.word(BG2H, 0x0100)
            cpu.word(LINK_X, 0x0200)
            cpu.put(0x0031, 0x04)
            cpu.put(0x0030, 0x00)
            cpu.call(cam_long, db=0x02, long_call=True, m8=False, x8=True, limit=40000)
            self.assertNotEqual(cpu.get16(BG1H), cpu.get16(BG2H),
                                "Overlay $94 must still scroll BG1H at 0.5x relative to BG2H")

            # Verify Fog/Snow ($8C=$97) runs OverlayDrift_FogOrSnow cleanly and drifts $0620
            cpu.word(OVERLAY_ID, 0x0097)
            cpu.put(0x001A, 0x01)
            before_0620 = cpu.get16(0x0620)
            cpu.call(cam_long, db=0x02, long_call=True, m8=False, x8=True, limit=40000)
            self.assertNotEqual(cpu.get16(0x0620), before_0620)
        finally:
            cpu.close()

    def test_ow11_west_bridge_ground_clearance_passes_if_yaze_rom_present(self):
        # Also test HorseForm_ConstrainGroundInput directly on real OW $11 bridge geometry
        if not LIVE_YAZE_ROM.is_file():
            self.skipTest("Live yazeproj ROM not present for OW $11 Tile16 geometry read")
        constrain_addr = self.labels.get("Oracle_HorseForm_ConstrainGroundInput") or self.labels.get("HorseForm_ConstrainGroundInput")
        self.assertIsNotNone(constrain_addr)

        # Read OW $11 Map32/Tile16 layout purely read-only from a copy of LIVE_YAZE_ROM
        # using Scripts/Overworld/check_ow_grammar.py helpers (no write).
        sys.path.insert(0, str(ROOT / "Scripts" / "Overworld"))
        import check_ow_grammar as og  # noqa: E402
        ro_bytes = LIVE_YAZE_ROM.read_bytes()
        ctx = og.GrammarContext(ro_bytes, root=ROOT)
        grid = ctx.screen_grid(0x11)
        # Verify west bridge lane rows y=23..24 (tile x=12..19) and approach x=8..11 are bridge/walkable
        self.assertEqual(grid[23][12], 0x0510)
        self.assertEqual(grid[24][12], 0x0510)
        self.assertEqual(grid[23][13], 0x0511)
        # Verify Tile16 0x0366..0x0367 south statue base only blocks top halves ($01/$01/$00/$00)
        self.assertEqual(ctx.tile16_quadrant_types(0x11, 0x0366), (0x01, 0x01, 0x00, 0x00))
        self.assertEqual(ctx.tile16_quadrant_types(0x11, 0x0367), (0x01, 0x01, 0x00, 0x00))
        self.assertEqual(ctx.tile16_quadrant_types(0x11, 0x021F), (0x48, 0x48, 0x48, 0x00))
        self.assertEqual(ctx.tile16_quadrant_types(0x11, 0x01F8), (0x00, 0x00, 0x00, 0x00))

        cpu = self._make_cpu()
        try:
            map16_base = 0x7E2000
            blocked_on_lane = []
            # Map $11 in 8x8 world grid: col = 0x11 & 7 = 1, row = 0x11 >> 3 = 2 -> base X=512, Y=1024
            base_x = (0x11 & 7) * 512
            base_y = (0x11 >> 3) * 512
            for lx_local in range(96, 217, 4):
                for ly_local in (376, 380, 384, 388):
                    cpu.clear_ram()
                    for ty in range(32):
                        for tx in range(32):
                            cpu.word(map16_base + ((ty << 6) | tx) * 2, grid[ty][tx])
                    cpu.put(OW_AREA, 0x11)
                    cpu.put(SUBSCREEN_AREA, 0x11)
                    cpu.put(CURRENT_MASK, HORSE_MASK_ID)
                    cpu.put(HORSE_GROUND_ACTIVE, 0x01)
                    cpu.put(0x001B, 0x00)
                    cpu.put(LINK_DIR, 0x03)  # Right
                    cpu.word(LINK_Y, base_y + ly_local)
                    cpu.word(LINK_X, base_x + lx_local)
                    cpu.put(0x00F0, 0x01)    # D-pad Right
                    cpu.put(0x00F2, 0x01)
                    cpu.put(0x00FA, 0x01)
                    cpu.call(constrain_addr, db=0x53, long_call=True, m8=True, x8=True, limit=40000)
                    if (cpu.get(0x00F0) & 0x01) == 0:
                        blocked_on_lane.append((lx_local, ly_local))
            self.assertEqual(blocked_on_lane, [], f"OW $11 west bridge lane blocked at {blocked_on_lane}")
        finally:
            cpu.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
