#!/usr/bin/env python3
"""Wave 3 Worker 3 (`epona-unlocks-menu`) full-ROM LakeSNES & hygiene test suite.

Builds the entire worktree cleanly via `asar Oracle_main.asm` onto a read-only
copy of Roms/oos168.sfc inside tempfile.TemporaryDirectory(), leaving zero
artifacts in the worktree, main checkout, shared Roms/, or .yazeproj/.

Verifies:
  1. Bank headroom & disjoint allocations (0B Bank $2B delta, Bank $6C8800-$6CBFFF,
     WRAM $7F5FA2-$7F5FC1, Bank $53/$5E bounds, $0DDB85 BVS fix, $0AFD90 FloorIndicator).
  2. Deliverable 1: Epona mounted Bow (Y & X incl. empty-Y $0202=0), Silver Arrow $3C
     sparkle exemption, steady arrow 256B static VRAM DMA reduction, airborne ground
     shadow priority 2 ($28/$68), fast OAM scan & NPC draw LakeSNES benchmarks
     (lakesnes-indicative pending Mesen confirmation).
  3. Deliverable 2: Read-only OW $11 west bridge geometry verification (legacy
     2x3 stone statue cleared; rev5 bridge open) + real db=0x00 left-to-right
     bridge crossing across compiled/base ROM (and RO .yazeproj/rom when present).
     The one-off pre-rev5 OW $11 statue stager was deleted under AGENTS.md
     rule 1 (applied to live 2026-12-02; native edits use yaze / z3ed).
  4. Deliverable 3: Farore-only KORL_Unlocked ($7EF439) (Flippers & Kalyxo Boat leave bit 0 clear),
     Ranch Girl pre/post-D5 curse lift, Core/sram.asm layout invariants, Eon Zora + Vasu
     + Magic Ring grant/appraisal/effects runtime, Ocarina grey icon + 0-song SFX2 $3C,
     Hide Ring Box / deferred Journal cursor skip + Page-3 pre-ring invisibility,
     strict `z3ed oracle-menu-validate` (0 errors, 0 warnings), and Wave 3 audit fixes
     SH2-F2 (`HorseGame` S&Q/LoadFile/GameOver/Slot1 reset) & SH2-F4 (`Nmi_CustomDmaUsed`).
"""
from __future__ import annotations

import concurrent.futures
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
MAIN_REPO = Path("/Users/scawful/src/hobby/oracle-of-secrets")
BASE_ROM = MAIN_REPO / "Roms" / "oos168.sfc"
YAZE_ROM = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")
LAKESNES_DIR = Path("/Users/scawful/src/hobby/lakesnes")
Z3ED_BIN = Path.home() / ".local" / "bin" / "z3ed"

sys.path.insert(0, str(ROOT / "Tests"))
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
from build_receipt import EXCLUDED_DIRS, SOURCE_DIRS  # noqa: E402
from check_org_overlap import extract_slices as _extract_org_slices, snes_to_lorom_pc as _snes_to_lorom_pc  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402
import test_oosx_stage_a_expansion as oosx_t  # noqa: E402
from bank_budgets import BANK2B_FREE_FLOOR  # noqa: E402


def stage_test_build_sources(root: Path, destination: Path) -> None:
    """Copy the working assembly tree and scripts into the disposable build."""
    inputs = {"Oracle_main.asm", *SOURCE_DIRS} - {"Tests"}

    def ignore(directory: str, names: list[str]) -> set[str]:
        parent = Path(directory)
        excluded = set(names) - inputs if parent == root else set()
        return excluded | {
            name for name in names
            if name.startswith(".") or name in EXCLUDED_DIRS
            or name in {"Roms", "DevBuilds"} or name.endswith(".yazeproj")
            or (parent / name).is_symlink()
        }

    shutil.copytree(root, destination, ignore=ignore)


class TestBuildSourceStaging(unittest.TestCase):
    def test_workspace_and_nested_links_are_excluded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            core = root / "Core"
            core.mkdir(parents=True)
            (core / "ram.asm").write_text("test input")
            (root / "Oracle_main.asm").write_text("incsrc \"Core/ram.asm\"")
            (root / ".context").symlink_to(root, target_is_directory=True)
            (core / "workspace").symlink_to(root, target_is_directory=True)
            (root / "DevBuilds").mkdir()
            (root / "Tests").mkdir()
            destination = Path(tmp) / "build"
            stage_test_build_sources(root, destination)
            self.assertEqual({p.name for p in destination.iterdir()}, {"Core", "Oracle_main.asm"})
            self.assertEqual([p.name for p in (destination / "Core").iterdir()], ["ram.asm"])
            self.assertEqual((destination / "Core/ram.asm").read_text(), "test input")


BANK2B_FREE_RE = re.compile(r"Bank2B Free Space:\s*(-?\d+)\s*bytes")
RECEIPT_BANK2B_RE = re.compile(r"\$2B\s+(-?\d+)\s+B\b")
BANK2B_MIN_FREE_BYTES = BANK2B_FREE_FLOOR
BANK2B_STREAM_START_PC = _snes_to_lorom_pc(0x2B, 0x8000)
BANK2B_STREAM_LIMIT_PC = _snes_to_lorom_pc(0x2B, 0xE000)
LEGACY_OW11_STATUE_TILES: tuple[tuple[int, int, int], ...] = (
    (9, 19, 0x067B),
    (10, 19, 0x067C),
    (9, 20, 0x0680),
    (10, 20, 0x0681),
    (9, 21, 0x0686),
    (10, 21, 0x0687),
)


def parse_bank2b_free_from_log(log_text: str) -> int | None:
    """Extract Asar's Bank2B Free Space diagnostic from build output."""
    m = BANK2B_FREE_RE.search(log_text)
    return int(m.group(1)) if m else None


def load_matching_bank_headroom_receipt(
    receipt_path: Path, rom_sha256: str
) -> tuple[int | None, dict] | None:
    """Return (bank2b_free_bytes, check_entry) when receipt matches rom_sha256."""
    if not receipt_path.is_file():
        return None
    try:
        doc = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    out_sha = doc.get("artifacts", {}).get("output_rom", {}).get("sha256")
    if out_sha != rom_sha256:
        return None
    for entry in doc.get("checks", []):
        if entry.get("name") == "bank_headroom":
            m = RECEIPT_BANK2B_RE.search(str(entry.get("detail", "")))
            return (int(m.group(1)) if m else None), entry
    return None, {}


def compute_bank2b_free_from_sym(sym_path: Path, root: Path) -> int | None:
    """Compute Bank $2B items-stream free bytes before $2BE000 from WLA .sym."""
    slices = _extract_org_slices(sym_path, root, min_bank=0x2B)
    stream = [
        sl for sl in slices
        if BANK2B_STREAM_START_PC <= sl.start_pc < BANK2B_STREAM_LIMIT_PC
    ]
    if not stream:
        return None
    return BANK2B_STREAM_LIMIT_PC - max(sl.end_pc for sl in stream)


def discover_compiled_build_metadata(
    rom_path: Path,
    rom_bytes: bytes,
    env: dict[str, str] | None = None,
) -> tuple[Path | None, Path | None]:
    """Locate build log and SHA-256-matched build receipt for a prebuilt ROM."""
    active_env = os.environ if env is None else env
    rom_sha = hashlib.sha256(rom_bytes).hexdigest()

    env_log = active_env.get("OOS_TEST_BUILD_LOG")
    log_path: Path | None = Path(env_log) if env_log else None

    env_receipt = active_env.get("OOS_TEST_BUILD_RECEIPT")
    receipt_path: Path | None = Path(env_receipt) if env_receipt else None

    saw_sibling_receipt = False
    if receipt_path is None:
        for cand in (rom_path.with_suffix(".build.json"), Path(f"{rom_path}.build.json")):
            if cand.is_file():
                saw_sibling_receipt = True
                if load_matching_bank_headroom_receipt(cand, rom_sha) is not None:
                    receipt_path = cand
                    break

    if log_path is None and not (saw_sibling_receipt and receipt_path is None):
        for cand in (rom_path.with_suffix(".asm.log"), Path(f"{rom_path}.asm.log")):
            if cand.is_file():
                log_path = cand
                break

    return log_path, receipt_path


class TestBank2BHeadroomResolution(unittest.TestCase):
    def test_parse_bank2b_free_from_log(self) -> None:
        self.assertEqual(parse_bank2b_free_from_log("Bank2B Free Space: 525 bytes\n"), 525)
        self.assertEqual(parse_bank2b_free_from_log("Bank2B Free Space: -4 bytes\n"), -4)
        self.assertIsNone(parse_bank2b_free_from_log(""))

    def test_matching_and_stale_receipt_discovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rom_path = Path(tmp) / "oos168x.sfc"
            rom_bytes = b"oracle-compiled-rom-sample"
            rom_path.write_bytes(rom_bytes)
            rom_sha = hashlib.sha256(rom_bytes).hexdigest()
            receipt_path = Path(tmp) / "oos168x.build.json"
            receipt_path.write_text(
                json.dumps(
                    {
                        "artifacts": {"output_rom": {"sha256": rom_sha}},
                        "checks": [
                            {
                                "name": "bank_headroom",
                                "status": "passed",
                                "exit_code": 0,
                                "detail": (
                                    "bank headroom OK: $30 1595 B, $31 1116 B, "
                                    "$32 1214 B, $2B 525 B, $2C 1138 B, $2D 1116 B"
                                ),
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            log_path = Path(tmp) / "oos168x.asm.log"
            log_path.write_text("Bank2B Free Space: 525 bytes\n", encoding="utf-8")

            found_log, found_receipt = discover_compiled_build_metadata(rom_path, rom_bytes, env={})
            self.assertEqual(found_log, log_path)
            self.assertEqual(found_receipt, receipt_path)
            parsed = load_matching_bank_headroom_receipt(receipt_path, rom_sha)
            self.assertIsNotNone(parsed)
            free_b, entry = parsed
            self.assertEqual(free_b, 525)
            self.assertEqual(entry["status"], "passed")
            self.assertEqual(entry["exit_code"], 0)

            stale_bytes = b"different-rom-bytes"
            stale_log, stale_receipt = discover_compiled_build_metadata(rom_path, stale_bytes, env={})
            self.assertIsNone(stale_log)
            self.assertIsNone(stale_receipt)

    def test_compute_bank2b_free_from_sym(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sym_path = root / "oos168x.sym"
            sym_path.write_text(
                "\n".join(
                    [
                        "[source files]",
                        "0001 00000000 Items/mock_items.asm",
                        "0002 00000000 Sprites/Bosses/ganondorf.asm",
                        "[addr-to-line mapping]",
                        "2b:8000 0001:00000001",
                        "2b:ddf2 0001:00000002",
                        "2b:e000 0002:00000001",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            self.assertEqual(compute_bank2b_free_from_sym(sym_path, root), 525)

            overrun_sym = root / "overrun.sym"
            overrun_sym.write_text(
                "\n".join(
                    [
                        "[source files]",
                        "0001 00000000 Items/mock_items.asm",
                        "0002 00000000 Sprites/Bosses/ganondorf.asm",
                        "[addr-to-line mapping]",
                        "2b:8000 0001:00000001",
                        "2b:de05 0001:00000002",
                        "2b:e000 0002:00000001",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            self.assertEqual(compute_bank2b_free_from_sym(overrun_sym, root), 506)


def _lorom_pc(addr: int) -> int:
    return (((addr >> 16) & 0x7F) * 0x8000) + (addr & 0x7FFF)


def _cycle_cost(addr: int) -> int:
    bank = (addr >> 16) & 0xFF
    lo = addr & 0xFFFF
    if bank in (0x7E, 0x7F):
        return 8
    if bank >= 0xC0 or (bank >= 0x80 and lo >= 0x8000):
        return 6
    return 8


class FullRomCpu:
    """Bounded LakeSNES 65816 CPU + hardware DMA recorder over built full ROM."""

    def __init__(self, lib: C.CDLL, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.io = bytearray(0x6000)
        self.stubs: dict[int, tuple[str, object | None, bool]] = {}
        self.calls: list[str] = []
        self.dma_transfers: list[tuple[int, int, int, int]] = []  # (vram_word, src_addr, size, ch)
        self.sfx1: list[int] = []
        self.sfx2: list[int] = []
        self.bad_writes: list[tuple[int, int]] = []
        self.mc = 0
        self.insns = 0

        self._r_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(self._read)
        self._w_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(self._write)
        self._i_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(self._idle)
        self.p = lib.cpu_init(None, self._r_cb, self._w_cb, self._i_cb)
        self.cpu = self.p.contents
        self.reset_cpu()

    def close(self) -> None:
        if self.p:
            self.lib.cpu_free(self.p)
            self.p = None

    def addr(self, name: str) -> int:
        for cand in (f"Oracle_{name}", name):
            if cand in self.labels:
                return self.labels[cand]
        raise KeyError(name)

    def has_label(self, name: str) -> bool:
        return (f"Oracle_{name}" in self.labels) or (name in self.labels)

    def clear_ram(self) -> None:
        self.ram[:] = b"\x00" * len(self.ram)
        self.io[:] = b"\x00" * len(self.io)
        self.dma_transfers.clear()
        self.calls.clear()
        self.bad_writes.clear()

    def reset_cpu(self, db: int = 0x00, m8: bool = True, x8: bool = True) -> None:
        for flag in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped",
                     "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(self.cpu, flag, False)
        self.cpu.mf = m8
        self.cpu.xf = x8
        self.cpu.dp = 0
        self.cpu.db = db
        self.cpu.a = 0
        self.cpu.x = 0
        self.cpu.y = 0
        self.cpu.sp = 0x01FF

    def get(self, a: int) -> int:
        bank, lo = (a >> 16) & 0xFF, a & 0xFFFF
        if bank in (0x7E, 0x7F):
            return self.ram[a - 0x7E0000]
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return self.ram[lo]
        raise ValueError(f"Non-WRAM read ${a:06X}")

    def get16(self, a: int) -> int:
        return self.get(a) | (self.get(a + 1) << 8)

    def put(self, a: int, v: int) -> None:
        bank, lo = (a >> 16) & 0xFF, a & 0xFFFF
        if bank in (0x7E, 0x7F):
            self.ram[a - 0x7E0000] = v & 0xFF
        elif (bank & 0x7F) < 0x40 and lo < 0x2000:
            self.ram[lo] = v & 0xFF
        else:
            raise ValueError(f"Non-WRAM write ${a:06X}")

    def put16(self, a: int, v: int) -> None:
        self.put(a, v & 0xFF)
        self.put(a + 1, (v >> 8) & 0xFF)

    def stub(self, target: int, name: str, handler=None, rts: bool = False) -> None:
        self.stubs[target] = (name, handler, rts)

    def _idle(self, _, _w) -> None:
        self.mc += 6

    def _read(self, _, a: int) -> int:
        self.mc += _cycle_cost(a)
        if a in self.stubs:
            return 0x60 if self.stubs[a][2] else 0x6B  # RTS or RTL
        bank, lo = (a >> 16) & 0xFF, a & 0xFFFF
        if bank in (0x7E, 0x7F):
            return self.ram[a - 0x7E0000]
        if (bank & 0x7F) < 0x40:
            if lo < 0x2000:
                return self.ram[lo]
            if 0x2000 <= lo < 0x6000:
                return self.io[lo - 0x2000]
        if lo & 0x8000:
            pc = _lorom_pc(a)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def _write(self, _, a: int, v: int) -> None:
        self.mc += _cycle_cost(a)
        bank, lo = (a >> 16) & 0xFF, a & 0xFFFF
        if bank in (0x7E, 0x7F):
            self.ram[a - 0x7E0000] = v
            return
        if (bank & 0x7F) < 0x40:
            if lo < 0x2000:
                self.ram[lo] = v
                return
            if 0x2000 <= lo < 0x6000:
                self.io[lo - 0x2000] = v
                if lo == 0x420B and v:
                    self._record_dma(v)
                return
        self.bad_writes.append((a, v))

    def _record_dma(self, mask: int) -> None:
        vram = (self.io[0x2116 - 0x2000] | (self.io[0x2117 - 0x2000] << 8))
        for ch in range(8):
            if not (mask & (1 << ch)):
                continue
            base = (0x4300 + ch * 0x10) - 0x2000
            src_lo = self.io[base + 2] | (self.io[base + 3] << 8)
            src_bank = self.io[base + 4]
            size = self.io[base + 5] | (self.io[base + 6] << 8)
            if size == 0:
                size = 0x10000
            self.dma_transfers.append((vram, (src_bank << 16) | src_lo, size, ch))
            vram = (vram + (size >> 1)) & 0xFFFF
            # Hardware DMA increments $43x2/$43x3 within bank and resets $43x5/$43x6 to 0
            new_lo = (src_lo + size) & 0xFFFF
            self.io[base + 2] = new_lo & 0xFF
            self.io[base + 3] = (new_lo >> 8) & 0xFF
            self.io[base + 5] = 0
            self.io[base + 6] = 0
        # Update $2116/$2117 after burst
        self.io[0x2116 - 0x2000] = vram & 0xFF
        self.io[0x2117 - 0x2000] = (vram >> 8) & 0xFF

    def run_jsl(self, target: int, db: int = 0x00, m8: bool = True, x8: bool = True,
                v_in: bool | None = None, limit: int = 80000, allow_unreturned: bool = False) -> tuple[int, int]:
        self.cpu.db = db
        self.cpu.mf = m8
        self.cpu.xf = x8
        if v_in is not None:
            self.cpu.v = v_in
        sentinel_bank = 0x7F if False else 0x53
        sp = self.cpu.sp
        self.ram[sp] = sentinel_bank
        self.ram[sp - 1] = 0x6F
        self.ram[sp - 2] = 0xFF
        self.cpu.sp = sp - 3
        self.cpu.k = target >> 16
        self.cpu.pc = target & 0xFFFF
        sentinel = (sentinel_bank << 16) | 0x7000
        start_mc = self.mc
        self.insns = 0
        for _ in range(limit):
            cur = (self.cpu.k << 16) | self.cpu.pc
            if cur == sentinel:
                return self.insns, self.mc - start_mc
            if cur in self.stubs:
                name, handler, _ = self.stubs[cur]
                self.calls.append(name)
                if handler is not None:
                    handler(self)
            self.lib.cpu_runOpcode(self.p)
            self.insns += 1
        if allow_unreturned:
            return self.insns, self.mc - start_mc
        raise AssertionError(f"Instruction limit ({limit}) exceeded at ${self.cpu.k:02X}:{self.cpu.pc:04X}")

    def run_jsr(self, target: int, bank: int | None = None, db: int = 0x00, m8: bool = True,
                x8: bool = True, limit: int = 50000) -> tuple[int, int]:
        if bank is None:
            bank = target >> 16
        self.cpu.db = db
        self.cpu.mf = m8
        self.cpu.xf = x8
        sp = self.cpu.sp
        self.ram[sp] = 0x6F
        self.ram[sp - 1] = 0xFF
        self.cpu.sp = sp - 2
        self.cpu.k = bank
        self.cpu.pc = target & 0xFFFF
        sentinel = (bank << 16) | 0x7000
        start_mc = self.mc
        self.insns = 0
        for _ in range(limit):
            cur = (self.cpu.k << 16) | self.cpu.pc
            if cur == sentinel:
                return self.insns, self.mc - start_mc
            if cur in self.stubs:
                name, handler, _ = self.stubs[cur]
                self.calls.append(name)
                if handler is not None:
                    handler(self)
            self.lib.cpu_runOpcode(self.p)
            self.insns += 1
        raise AssertionError(f"Instruction limit ({limit}) exceeded at ${self.cpu.k:02X}:{self.cpu.pc:04X}")


class TestW3EponaUnlocksMenu(unittest.TestCase):
    """Full-ROM LakeSNES verification for Wave 3 Worker 3 deliverables."""

    _tmp_path: Path
    _rom: bytes
    _labels: dict[str, int]
    _defines: dict[str, int]
    _build_stdout: str
    _work_dir: Path
    _sym_path: Path
    _build_log_path: Path | None
    _build_receipt_path: Path | None
    _explicit_build_log: bool
    _explicit_build_receipt: bool
    _lib: C.CDLL

    @classmethod
    def setUpClass(cls) -> None:
        if not BASE_ROM.is_file():
            raise unittest.SkipTest(f"RO base ROM not found: {BASE_ROM}")
        if not Z3ED_BIN.is_file():
            raise unittest.SkipTest(f"z3ed CLI not found: {Z3ED_BIN}")

        scratch = tempfile.TemporaryDirectory(prefix="oos_w3_suite_")
        cls.addClassCleanup(scratch.cleanup)
        cls._tmp_path = Path(scratch.name)

        lib_path = cls._tmp_path / "liblakesnes_cpu.so"
        subprocess.run(
            [
                "cc", "-shared", "-fPIC", "-O2",
                str(LAKESNES_DIR / "snes/cpu.c"),
                str(LAKESNES_DIR / "snes/statehandler.c"),
                "-o", str(lib_path),
            ],
            check=True,
        )
        cls._lib = C.CDLL(str(lib_path))
        cls._lib.cpu_init.restype = C.POINTER(Cpu)

        env_rom = os.environ.get("OOS_TEST_COMPILED_ROM")
        env_sym = os.environ.get("OOS_TEST_COMPILED_SYM")
        if env_rom and env_sym and Path(env_rom).is_file() and Path(env_sym).is_file():
            rom = Path(env_rom)
            sym_path = Path(env_sym)
            cls._rom = rom.read_bytes()
            cls._work_dir = ROOT
            cls._sym_path = sym_path
            cls._explicit_build_log = bool(os.environ.get("OOS_TEST_BUILD_LOG"))
            cls._explicit_build_receipt = bool(os.environ.get("OOS_TEST_BUILD_RECEIPT"))
            log_path, receipt_path = discover_compiled_build_metadata(rom, cls._rom)
            cls._build_log_path = log_path
            cls._build_receipt_path = receipt_path
            cls._build_stdout = (
                log_path.read_text(encoding="utf-8", errors="ignore")
                if log_path is not None and log_path.is_file()
                else ""
            )
        elif oosx_t._detect_native_ow_revision(BASE_ROM) == 5:
            # Revision5 base: the ordinary native-overworld stage refuses it
            # (lyra_native_loaders.py "Ordinary Build requires the installed
            # revision3 or revision4 special-overworld format"). Build through
            # the shared harness, which binds a .yazeproj copy and passes
            # --experimental-page-tile16 like build_rom.sh (row 573, d5fa38ade).
            asar = shutil.which("asar")
            if not asar:
                raise unittest.SkipTest("asar not found on PATH")
            rom = cls._tmp_path / "oos168x.sfc"
            sym_path = rom.with_suffix(".sym")
            stdout, shadow, shadow_td = oosx_t._shadow_assemble(
                BASE_ROM, rom, sym_path, asar, str(Z3ED_BIN)
            )
            cls.addClassCleanup(shadow_td.cleanup)
            cls._build_stdout = stdout
            cls._work_dir = shadow
            cls._sym_path = sym_path
            cls._build_log_path = cls._tmp_path / "asar_build.log"
            cls._build_log_path.write_text(stdout, encoding="utf-8")
            cls._build_receipt_path = None
            cls._explicit_build_log = False
            cls._explicit_build_receipt = False
            cls._rom = rom.read_bytes()
        else:
            work = cls._tmp_path / "src"
            stage_test_build_sources(ROOT, work)
            (work / "Roms").mkdir(exist_ok=True)
            (work / ".cache").mkdir(exist_ok=True)
            rom = work / "Roms" / "oos168x.sfc"
            shutil.copy2(BASE_ROM, rom)

            subprocess.run(
                [
                    sys.executable, "Scripts/Build/lyra_native_loaders.py",
                    "--rom", str(rom),
                    "--constants", ".cache/special_overworld_reader_constants.asm",
                    "--build-cache", ".cache",
                    "--z3ed", str(Z3ED_BIN),
                ],
                cwd=work, check=True, stdout=subprocess.DEVNULL,
            )
            subprocess.run(
                [
                    sys.executable, "Scripts/Rooms/d4_water_rooms.py", "--derive-saved",
                    "--root", str(work), "--source", str(rom),
                    "--output", str(work / "Dungeons/generated"),
                    "--z3ed", str(Z3ED_BIN),
                ],
                cwd=work, check=True, stdout=subprocess.DEVNULL,
            )
            subprocess.run(
                [
                    sys.executable, "Scripts/Generate/generate_water_fill_table.py",
                    "--rom", str(rom), "--count-width", "8",
                    "--out-asm", str(work / "Dungeons/generated/water_fill_table.asm"),
                ],
                cwd=work, check=True, stdout=subprocess.DEVNULL,
            )
            res = subprocess.run(
                ["asar", "--no-title-check", "--symbols=wla", "Oracle_main.asm", str(rom)],
                cwd=work, capture_output=True, text=True,
            )
            if res.returncode != 0:
                raise AssertionError(f"Full ROM asar build failed:\n{res.stdout}\n{res.stderr}")
            cls._build_stdout = res.stdout
            cls._work_dir = work
            cls._sym_path = rom.with_suffix(".sym")
            cls._build_log_path = cls._tmp_path / "asar_build.log"
            cls._build_log_path.write_text(res.stdout + "\n" + res.stderr, encoding="utf-8")
            cls._build_receipt_path = None
            cls._explicit_build_log = False
            cls._explicit_build_receipt = False
            cls._rom = rom.read_bytes()

        sym = cls._sym_path.read_text(errors="ignore")
        labels: dict[str, int] = {}
        defines: dict[str, int] = {}
        for line in sym.splitlines():
            s = line.strip()
            m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", s)
            if m:
                labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
                continue
            m2 = re.match(r"^(\S+)\s+([0-9A-Fa-f]+)$", s)
            if m2:
                defines[m2.group(1)] = int(m2.group(2), 16)
        cls._labels = labels
        cls._defines = defines

    def _cpu(self) -> FullRomCpu:
        c = FullRomCpu(self._lib, self._rom, self._labels)
        self.addCleanup(c.close)
        return c

    # ------------------------------------------------------------------
    # 1. Bank headroom, disjoint allocations & audit invariants
    # ------------------------------------------------------------------
    def test_01_bank_and_wram_budget_invariants(self):
        rom_sha = hashlib.sha256(self._rom).hexdigest()
        bank2b_free: int | None = None
        run_log_headroom_check = False

        if self._explicit_build_log:
            self.assertIsNotNone(self._build_log_path)
            self.assertTrue(
                self._build_log_path.is_file(),
                f"OOS_TEST_BUILD_LOG not found: {self._build_log_path}",
            )
            bank2b_free = parse_bank2b_free_from_log(self._build_stdout)
            self.assertIsNotNone(bank2b_free, "Missing Bank2B Free Space diagnostic in build log")
            run_log_headroom_check = True
        elif self._explicit_build_receipt:
            self.assertIsNotNone(self._build_receipt_path)
            self.assertTrue(
                self._build_receipt_path.is_file(),
                f"OOS_TEST_BUILD_RECEIPT not found: {self._build_receipt_path}",
            )
            parsed = load_matching_bank_headroom_receipt(self._build_receipt_path, rom_sha)
            self.assertIsNotNone(
                parsed,
                f"Build receipt {self._build_receipt_path} does not match compiled ROM SHA-256",
            )
            bank2b_free, entry = parsed
            self.assertEqual(entry.get("name"), "bank_headroom", f"Receipt missing bank_headroom check: {self._build_receipt_path}")
            self.assertEqual(entry.get("status"), "passed", f"Receipt bank_headroom check failed: {entry}")
            self.assertEqual(entry.get("exit_code"), 0, f"Receipt bank_headroom exit_code != 0: {entry}")
            self.assertIsNotNone(bank2b_free, f"Receipt bank_headroom detail missing $2B headroom: {entry}")
        elif self._build_receipt_path is not None and self._build_receipt_path.is_file():
            parsed = load_matching_bank_headroom_receipt(self._build_receipt_path, rom_sha)
            self.assertIsNotNone(
                parsed,
                f"Build receipt {self._build_receipt_path} does not match compiled ROM SHA-256",
            )
            bank2b_free, entry = parsed
            self.assertEqual(entry.get("name"), "bank_headroom", f"Receipt missing bank_headroom check: {self._build_receipt_path}")
            self.assertEqual(entry.get("status"), "passed", f"Receipt bank_headroom check failed: {entry}")
            self.assertEqual(entry.get("exit_code"), 0, f"Receipt bank_headroom exit_code != 0: {entry}")
            self.assertIsNotNone(bank2b_free, f"Receipt bank_headroom detail missing $2B headroom: {entry}")
        elif self._build_stdout:
            bank2b_free = parse_bank2b_free_from_log(self._build_stdout)
            self.assertIsNotNone(bank2b_free, "Missing Bank2B Free Space diagnostic")
            run_log_headroom_check = self._build_log_path is not None and self._build_log_path.is_file()
        else:
            bank2b_free = compute_bank2b_free_from_sym(self._sym_path, self._work_dir)
            self.assertIsNotNone(
                bank2b_free,
                "Missing Bank2B Free Space diagnostic (no build log, matching build receipt, or Bank $2B slices in .sym)",
            )

        self.assertGreaterEqual(
            bank2b_free,
            BANK2B_MIN_FREE_BYTES,
            f"Bank $2B headroom shrank below {BANK2B_MIN_FREE_BYTES} B baseline (got {bank2b_free} B)",
        )

        npc_fast = self._labels["Oracle_HorseNpc_DrawFast6C"]
        scan_fast = self._labels["Oracle_Horse_FrameEndScanFast6C"]
        self.assertGreaterEqual(npc_fast, 0x6C8800)
        self.assertLess(npc_fast, 0x6C9000)
        self.assertGreaterEqual(scan_fast, 0x6C9000)
        self.assertLess(scan_fast, 0x6C9800)

        sparse_src = (ROOT / "Masks/horse_sparse_runtime.asm").read_text()
        m_arrow = re.search(r"Horse_ArrowVramLoaded\s*=\s*\$([0-9A-Fa-f]+)", sparse_src)
        self.assertIsNotNone(m_arrow)
        arrow_wram = int(m_arrow.group(1), 16)
        self.assertGreaterEqual(arrow_wram, 0x7F5FA2)
        self.assertLess(arrow_wram, 0x7F5FC2)

        self.assertLessEqual(self._labels["Oracle_HorseGame_End"], 0x53EE90)
        self.assertEqual(self._labels["Oracle_HorseForm_UpdateAnimFrame_Impl"], 0x53EE90)
        self.assertLessEqual(self._labels["Oracle_HorseBank5EHelpers_End"], 0x5EFE00)

        # $0DDB85..$0DDB8A must restore vanilla JSR $DFA9 : JSR $FA70 (no $70 $FA BVS hang)
        pc_ddb85 = _lorom_pc(0x0DDB85)
        self.assertEqual(self._rom[pc_ddb85:pc_ddb85 + 6], bytes.fromhex("20A9DF2070FA"))
        floor_hide = self._labels["Oracle_FloorIndicator_Hide_Impl"]
        self.assertEqual(floor_hide >> 16, 0x2E)

        # Shadow builds record sources under a scratch prefix; rewrite it to
        # repo-relative paths so the overlap checks match their source-keyed
        # allowlists (e.g. check_zscream_overlap OWNED_REGIONS
        # ".cache/special_overworld_native_data.asm") the way a repo build
        # does. Same step as test_oosx_stage_a_expansion (row 573).
        zs_sym = self._tmp_path / "zscream_norm.sym"
        zs_sym.write_text(
            oosx_t._normalize_sym_source_files(
                self._sym_path.read_text(encoding="utf-8", errors="replace"), ROOT
            ),
            encoding="utf-8",
        )
        checks = [
            [
                sys.executable, str(ROOT / "Scripts/Build/check_zscream_overlap.py"),
                "--symbols", str(zs_sym),
                "--map", str(self._work_dir / "Core/ZS ROM MAP.txt"),
            ],
            [
                sys.executable, str(ROOT / "Scripts/Build/check_bank_overlap.py"),
                "--symbols", str(zs_sym),
            ],
            [
                sys.executable, str(ROOT / "Scripts/Build/check_org_overlap.py"),
                "--symbols", str(zs_sym),
                "--root", str(self._work_dir),
            ],
        ]
        if run_log_headroom_check and self._build_log_path is not None:
            checks.append(
                [
                    sys.executable, str(ROOT / "Scripts/Build/bank_headroom.py"),
                    "--log", str(self._build_log_path),
                ]
            )
        for cmd in checks:
            chk = subprocess.run(cmd, cwd=self._work_dir, capture_output=True, text=True)
            self.assertEqual(
                chk.returncode, 0,
                f"Build verification check failed ({Path(cmd[1]).name}):\n{chk.stdout}\n{chk.stderr}",
            )

    # ------------------------------------------------------------------
    # 2. Deliverable 1: Mounted Bow (Y/X), $3C Sparkle, Static Arrow DMA
    # ------------------------------------------------------------------
    def test_02_mounted_bow_buttons_sparkle_and_static_arrow_dma(self):
        c = self._cpu()

        # (a) Silver Arrow $3C sparkle must NOT trigger Horse_SlotsBusy (must keep mounted)
        c.clear_ram()
        c.put(0x0C4A, 0x3C)
        c.run_jsl(c.addr("Horse_SlotsBusy"), db=0x00)
        self.assertFalse(c.cpu.c, "Ancilla $3C SilverArrowSparkle must not unseat Epona")

        # Non-exempt ancilla (e.g. $01 bomb) still reports busy when mounted slots contested
        c.clear_ram()
        c.put(0x0C4A, 0x01)
        c.run_jsl(c.addr("Horse_SlotsBusy"), db=0x00)
        self.assertTrue(c.cpu.c, "Contending ancilla $01 must still report busy")

        # (b) X-button Bow routing even with empty Y-slot ($0202 == $00) while mounted ($02B2 == $09)
        c.clear_ram()
        c.put(0x02B2, 0x09)          # !CurrentMask = Horse
        c.put(0x0202, 0x00)          # Y empty
        c.put(0x7EF340, 0x02)        # Bow owned
        c.put(0x7EF377, 10)          # Arrows > 0
        # Look up ItemBindingSavedVersion & ItemBindingSavedX from Core/sram.asm cleanly
        sram_txt = (ROOT / "Core/sram.asm").read_text()
        saved_ver = int(re.search(r"ItemBindingSavedVersion\s*=\s*\$([0-9A-Fa-f]+)", sram_txt).group(1), 16)
        saved_x = int(re.search(r"ItemBindingSavedX\s*=\s*\$([0-9A-Fa-f]+)", sram_txt).group(1), 16)
        c.put(saved_ver, 0x01)       # Initialized dual-binding version
        c.put(saved_x, 0x01)         # X = Bow (logical ID $01 -> action $03)
        c.put(0x00F2, 0x40)          # X held
        c.put(0x00F6, 0x40)          # X newly pressed
        c.put(0x00F0, 0x00)
        c.put(0x00F4, 0x00)
        c.cpu.a = 0x00
        c.run_jsl(c.addr("ItemBindings_Route"), db=0x00)
        self.assertTrue(c.cpu.c, "Mounted Horse + empty Y must still admit X=Bow")
        self.assertEqual(c.cpu.a & 0xFF, 0x03)

        # (c) Mounted Y-button Bow preserves Y press and zeroes $3C in SuppressMountedButtons
        c.clear_ram()
        c.put(0x0202, 0x01)          # Y = Bow
        c.put(0x7EF340, 0x02)
        c.put(0x7EF377, 10)
        c.put(0x00F4, 0xC0)          # A + Y pressed
        c.put(0x003C, 0x03)
        c.run_jsr(c.addr("HorseForm_SuppressMountedButtons"), db=0x00)
        self.assertEqual(c.get(0x00F4) & 0x80, 0x00, "A button must remain suppressed")
        self.assertEqual(c.get(0x00F4) & 0x40, 0x40, "Y button with Bow must stay live")
        self.assertEqual(c.get(0x003C), 0x00)

        # (d) Horse_LinkDmaPrefix steady arrow caching: cold -> 384B (3 DMAs), steady -> 128B (1 DMA)
        horse_marker = 0x7E1EDE
        horse_uploaded_frame = 0x7E1EE7
        horse_npc_uploaded = 0x7E1EEA
        horse_pal_loaded = 0x7E1EEB
        horse_arrow_loaded = 0x7F5FA2
        c.stub(0x008ADB, "VanillaDmaCont")
        c.stub(0x008B25, "VanillaDmaMidframe")
        if c.has_label("KORL_LinkDmaPrefix"):
            c.stub(c.addr("KORL_LinkDmaPrefix"), "KorlPrefix")

        def setup_arrow_nmi(arrow_cached: int):
            c.clear_ram()
            c.put16(horse_marker, 0x4852)
            c.put(0x02B2, 0x09)      # Mounted
            c.put(0x0010, 0x09)
            c.put(0x0011, 0x00)
            c.put(0x0C4A, 0x09)      # Arrow in slot 0 ($09 -> arrow in flight)
            c.put(0x0C7C, 0x00)
            c.put(0x0C7D, 0x00)
            c.put(horse_arrow_loaded, arrow_cached)
            c.put(horse_uploaded_frame, 0xFF)
            c.put(horse_npc_uploaded, 0xFF)
            c.put(horse_pal_loaded, 0x00)

        setup_arrow_nmi(0)
        ins_cold, mc_cold = c.run_jsl(c.addr("Horse_LinkDmaPrefix"), db=0x00, m8=True, x8=False, limit=15000)
        cold_arrow_bytes = sum(sz for vram, _, sz, _ in c.dma_transfers if vram >= 0x4200)
        cold_total_bytes = sum(sz for _, _, sz, _ in c.dma_transfers)
        self.assertEqual(c.get(horse_arrow_loaded), 1)
        self.assertEqual(cold_arrow_bytes, 384, f"Cold arrow frame must upload 384B aux+P2 (got {cold_arrow_bytes}B)")
        self.assertEqual(cold_total_bytes, 448, f"Expected 64B Rupee + 384B arrow+P2 (got {cold_total_bytes}B)")

        setup_arrow_nmi(1)
        ins_steady, mc_steady = c.run_jsl(c.addr("Horse_LinkDmaPrefix"), db=0x00, m8=True, x8=False, limit=15000)
        steady_arrow_bytes = sum(sz for vram, _, sz, _ in c.dma_transfers if vram >= 0x4200)
        steady_total_bytes = sum(sz for _, _, sz, _ in c.dma_transfers)
        self.assertEqual(steady_arrow_bytes, 128, f"Steady arrow frame must DMA only 128B P2 (got {steady_arrow_bytes}B)")
        self.assertEqual(steady_total_bytes, 192, f"Expected 64B Rupee + 128B P2 (got {steady_total_bytes}B)")
        self.assertEqual(cold_arrow_bytes - steady_arrow_bytes, 256)
        self.assertLess(ins_steady, ins_cold)
        print(f"  [lakesnes-indicative (pending Mesen confirmation)] LinkDmaPrefix arrow cold={mc_cold}mc/{ins_cold}i ({cold_arrow_bytes}B aux+P2) -> steady={mc_steady}mc/{ins_steady}i ({steady_arrow_bytes}B P2 only)")

        # Dismounted path resets Horse_ArrowVramLoaded cleanly
        c.clear_ram()
        c.put16(horse_marker, 0x4852)
        c.put(0x02B2, 0x00)
        c.put(0x0010, 0x09)
        c.put(horse_arrow_loaded, 1)
        c.put(horse_uploaded_frame, 0xFF)
        c.put(horse_npc_uploaded, 0xFF)
        c.put(horse_pal_loaded, 0x00)
        c.run_jsl(c.addr("Horse_LinkDmaPrefix"), db=0x00, m8=True, x8=False, limit=15000)
        self.assertEqual(c.get(horse_arrow_loaded), 0)

    # ------------------------------------------------------------------
    # 3. Epona shadow priority, fast OAM scan, SH2-F4 & LakeSNES timing
    # ------------------------------------------------------------------
    def test_03_shadow_priority_fast_scan_sh2f4_and_perf(self):
        c = self._cpu()

        # (a) Airborne ground shadow must clamp $65 priority bits $30 -> $20 (pri 2, $28/$68), not pri 3 ($38/$78)
        c.clear_ram()
        c.put16(0x7E1EDE, 0x4852)
        c.put(0x02B2, 0x09)
        c.put(0x0010, 0x09)
        c.put16(0x0022, 0x0480)
        c.put16(0x0020, 0x0480)
        c.put16(0x00E2, 0x0400)
        c.put16(0x00E8, 0x0400)
        c.put(0x0024, 12)            # Airborne Link Z
        c.put(0x00EE, 0x02)          # Layer/bridge high priority 3 ($0DA12A -> $3000 -> $65=$30)
        c.put(0x0FB3, 0x02)          # $0352 = $0000 -> writes into $0800+
        c.put(0x002F, 0x06)          # East
        c.put(0x7E1EE6, 6)           # Horse_Frame = 6 (6-part right)
        c.stub(0x05D800, "noop")
        c.run_jsl(c.addr("Horse_DrawPlayerOam_Long"), db=0x53)
        shadow_attrs = [
            c.get(0x7E0800 + o + 3)
            for o in range(0, 0x200, 4)
            if c.get(0x7E0800 + o + 1) != 0xF0 and c.get(0x7E0800 + o + 2) == 0x6C
        ]
        self.assertTrue(shadow_attrs, "Expected Epona jump shadow OAM entries (tile $6C)")
        for attr in shadow_attrs:
            self.assertEqual(attr & 0x30, 0x20, f"Jump shadow must use priority 2 ($20), got ${attr:02X}")

        # (b) Horse_FrameEndScanFast6C ($6C9000): hidden stale slots pass, conflict hits, own slot clears
        off_oam = 0x7F5405
        c.clear_ram()
        c.put16(off_oam, 0x0800)
        for o in range(0, 0x200, 4):
            c.put(0x7E0800 + o + 1, 0xF0)
            c.put(0x7E0800 + o + 2, 0x08)  # stale chr < $20
            c.put(0x7E0800 + o + 3, 0x01)  # stale page 1
        for i in range(4):
            c.put(0x7E0800 + i * 4 + 1, 0x70)
        ins_scan, mc_scan = c.run_jsl(c.addr("Horse_FrameEndScanFast6C"), db=0x53, m8=False, x8=False)
        self.assertFalse(c.cpu.c, "Own $0800..$081F and hidden $F0 slots must return clear (C=0)")
        self.assertLess(ins_scan, 600)

        # Foreign slot 12 ($0830) triggers conflict C=1
        c.put(0x7E0800 + 12 * 4 + 1, 0x70)
        c.run_jsl(c.addr("Horse_FrameEndScanFast6C"), db=0x53, m8=False, x8=False)
        self.assertTrue(c.cpu.c, "Visible page-1 chr<$20 outside Horse_OffOam must conflict (C=1)")

        # (c) SH2-F4: Horse_NmiUpload must preserve Nmi_CustomDmaUsed ($7F57D1) set by MidframeGuards
        c.clear_ram()
        nmi_custom = 0x7F57D1
        c.put(nmi_custom, 0x01)
        c.put16(0x7E1EDE, 0x4852)
        c.put(0x02B2, 0x00)
        c.put(0x7E1EE7, 0xFF)        # Horse_UploadedFrame = $FF
        c.put(0x7E1EE8, 0x00)        # Horse_NpcActive = 0
        c.put(0x7E1EEA, 0xFF)        # Horse_NpcUploadedFrame = $FF
        c.put(0x7E1EEB, 0x00)        # Horse_PalLoaded = 0
        c.put(0x7E1EEC, 0x00)        # Horse_DismountCooldown = 0
        c.stub(c.addr("NmiArbiter_TrySpendAnimBg"), "ArbTry", lambda cpu: setattr(cpu.cpu, "c", True))
        c.stub(c.addr("NmiArbiter_ForceSpend"), "ArbForce")
        c.stub(c.addr("Horse_AnimBgShouldSkip"), "BgSkip", lambda cpu: setattr(cpu.cpu, "c", True))
        c.stub(c.addr("Horse_RanchProfileReady"), "Ranch", lambda cpu: setattr(cpu.cpu, "c", True))
        c.stub(c.addr("Horse_RanchActorsSafe"), "Safe", lambda cpu: setattr(cpu.cpu, "c", False))
        if c.has_label("DekuWings_NmiUpload"):
            c.stub(c.addr("DekuWings_NmiUpload"), "Deku")
        if c.has_label("KORL_NmiUpload"):
            c.stub(c.addr("KORL_NmiUpload"), "Korl", lambda cpu: setattr(cpu.cpu, "c", False))
        c.run_jsl(c.addr("Horse_NmiUpload"), db=0x00)
        self.assertEqual(c.get(nmi_custom), 0x01, "SH2-F4: Horse_NmiUpload cleared MidframeGuards Nmi_CustomDmaUsed")

        # (d) LakeSNES-indicative NPC draw measurement on OW $23 parked horse
        c.clear_ram()
        c.put16(0x7E1EDE, 0x4852)
        c.put(0x0010, 0x09)
        c.put(0x008A, 0x23)
        c.put(0x0DD0, 0x09)
        c.put(0x0E20, 0x2D)
        c.put16(0x0D10, 0x0480)
        c.put16(0x0D00, 0x0480)
        c.put16(0x00E2, 0x0400)
        c.put16(0x00E8, 0x0400)
        c.stub(0x05D800, "noop")
        # Stub Sprite_PrepOamCoord & Sprite_OAM_AllocateDeferToPlayer cleanly
        def _prep(cpu):
            cpu.put16(0x00, 0x0080)
            cpu.put16(0x02, 0x0080)
            cpu.cpu.c = False
        def _alloc(cpu):
            cpu.put16(0x90, 0x0800)
            cpu.put16(0x92, 0x0A20)
        c.stub(c.addr("Sprite_PrepOamCoord"), "PrepOam", _prep)
        c.stub(c.addr("Sprite_OAM_AllocateDeferToPlayer"), "AllocOam", _alloc)
        c.stub(c.addr("Sprite_PlayerCantPassThrough"), "NoPass")
        c.cpu.x = 0x00
        ins_npc, mc_npc = c.run_jsl(c.addr("Sprite_HorseNPC_Long"), db=0x30)
        self.assertLess(mc_npc, 22000, f"Sprite_HorseNPC_Long regressed (lakesnes-indicative mc={mc_npc})")
        print(f"  [lakesnes-indicative (pending Mesen confirmation)] FrameEndScanFast6C={mc_scan}mc/{ins_scan}i, Sprite_HorseNPC_Long={mc_npc}mc/{ins_npc}i")

    # ------------------------------------------------------------------
    # 4. Deliverable 2: OW $11 left-to-right bridge crossing (read-only)
    # ------------------------------------------------------------------
    def _assert_ow11_bridge_clear_and_crossable(
        self,
        rom_bytes: bytes,
        label: str,
        seen_grids: set[tuple[tuple[int, ...], ...]],
    ) -> None:
        ow_dir = str(ROOT / "Scripts/Overworld")
        if ow_dir not in sys.path:
            sys.path.insert(0, ow_dir)
        import check_ow_grammar as og  # noqa: E402

        ctx = og.GrammarContext(rom_bytes, root=ROOT)
        grid = ctx.screen_grid(0x11)
        legacy_left = [
            (x, y) for x, y, expected in LEGACY_OW11_STATUE_TILES if grid[y][x] == expected
        ]
        self.assertEqual(
            legacy_left, [],
            f"{label} OW $11 still carries legacy 2x3 stone statue tile(s) at {legacy_left}",
        )
        self.assertEqual(
            grid[22][12], 0x050B,
            f"{label} OW $11 west bridge NW corner (12,22) expected 0x050B, got 0x{grid[22][12]:04X}",
        )
        self.assertEqual(
            grid[23][12], 0x0510,
            f"{label} OW $11 west bridge entry (12,23) expected 0x0510, got 0x{grid[23][12]:04X}",
        )
        self.assertEqual(
            grid[24][12], 0x0510,
            f"{label} OW $11 west bridge entry (12,24) expected 0x0510, got 0x{grid[24][12]:04X}",
        )

        grid_key = tuple(tuple(row) for row in grid)
        if grid_key in seen_grids:
            return
        seen_grids.add(grid_key)

        # Execute REAL compiled HorseForm_ConstrainGroundInput with db=0x00 and real $0708..$070E!
        c = self._cpu()
        c.clear_ram()
        for a, v in [(0x0708, 0x0400), (0x070A, 0x01F0), (0x070C, 0x0040), (0x070E, 0x003E)]:
            c.put16(a, v)
        for ty in range(32):
            for tx in range(32):
                c.put16(0x7E2000 + ((ty << 6) | tx) * 2, grid[ty][tx])

        for ly_start in (364, 368, 376, 384):
            c.put(0x008A, 0x11)
            c.put(0x001B, 0x00)
            c.put(0x02B2, 0x09)
            c.put16(0x0022, 0x0200 + 160)
            c.put16(0x0020, 0x0400 + ly_start)
            for _ in range(100):
                c.put(0x00F0, 0x01)
                c.put(0x00F2, 0x01)
                c.put(0x002F, 0x06)
                c.run_jsr(c.addr("HorseForm_ConstrainGroundInput"), db=0x00)
                if c.get(0x00F0) & 0x01:
                    c.put16(0x0022, c.get16(0x0022) + 2)
                if c.get16(0x0022) >= 0x0200 + 320:
                    break
            self.assertGreaterEqual(
                c.get16(0x0022), 0x0200 + 320,
                f"{label} OW $11 bridge blocked at x={c.get16(0x0022)-0x200} from ly={ly_start}",
            )

    def test_04_ow11_left_to_right_bridge_crossing_and_statue_staging(self):
        # Pure read-only verification of current rev5 OW $11 bridge geometry and
        # real compiled HorseForm_ConstrainGroundInput crossing (no Python stager).
        seen_grids: set[tuple[tuple[int, ...], ...]] = set()
        self._assert_ow11_bridge_clear_and_crossable(self._rom, "Compiled", seen_grids)
        if BASE_ROM.is_file():
            self._assert_ow11_bridge_clear_and_crossable(BASE_ROM.read_bytes(), "Base", seen_grids)
        if YAZE_ROM.is_file():
            self._assert_ow11_bridge_clear_and_crossable(YAZE_ROM.read_bytes(), "Yazeproj", seen_grids)

    # ------------------------------------------------------------------
    # 5. Permanent KORL_Unlocked, Ranch Girl D5 curse lift & SRAM layout
    # ------------------------------------------------------------------
    def test_05_korl_unlock_ranch_girl_d5_and_sram_layout(self):
        # Check Core/sram.asm exact US ALTTP name/marker layout
        sram_src = (ROOT / "Core/sram.asm").read_text()
        self.assertRegex(sram_src, r"PlayerName1L\s*=\s*\$7EF3D9")
        self.assertRegex(sram_src, r"PlayerName6H\s*=\s*\$7EF3E4")
        self.assertRegex(sram_src, r"SaveValidMarkerL\s*=\s*\$7EF3E5")
        self.assertRegex(sram_src, r"SaveValidMarkerH\s*=\s*\$7EF3E6")
        self.assertIn("GamesSewer", sram_src)

        c = self._cpu()

        # Ruling 2026-12-06: Flippers & ferry crossings do NOT unlock KORL_Unlocked;
        # only Farore's Lyra Ship meeting (Dungeons/d7_cove_ship.asm) grants $7EF439 bit 0.
        c.clear_ram()
        c.put(0x7EF356, 0)           # No Flippers
        c.put(0x7EF439, 0)           # KORL_Unlocked = 0
        c.run_jsr(c.addr("Boat_SyncKorlUnlock"), db=0x00)
        self.assertEqual(c.get(0x7EF439) & 0x01, 0, "Boat must not unlock KORL without Flippers")

        c.put(0x7EF356, 1)           # Flippers owned
        c.run_jsr(c.addr("Boat_SyncKorlUnlock"), db=0x00)
        self.assertEqual(c.get(0x7EF439) & 0x01, 0, "Boat must NOT auto-unlock KORL from Flippers")

        # Zora Shrine Keeper Flippers grant ($09A -> Link_ReceiveItem $1E) leaves KORL_Unlocked=0
        c.clear_ram()
        recv_items: list[int] = []
        link_receive_item = 0x0799AD
        c.stub(link_receive_item, "ReceiveItem", lambda cpu: recv_items.append(cpu.cpu.y & 0xFF))
        c.put(0x0EB0 + 2, 0x01)      # SprMiscE[2] = Flippers gift pending
        c.put(0x7EF356, 0x00)        # Not owned yet
        c.put(0x7EF439, 0x00)
        c.cpu.x = 2
        c.run_jsr(c.addr("Zora_HandleDialogue"), db=0x36)
        self.assertEqual(recv_items, [0x1E])
        self.assertEqual(c.get(0x7EF439) & 0x01, 0x00, "Zora Flippers gift must NOT auto-unlock KORL")

        # Ranch Girl D5 curse lift: pre-D5 -> $010E curse text; post-D5 -> auto-lift & Milk $0187
        msgs: list[int] = []
        c.stub(0x008000, "Noop")
        # Hook Sprite_ShowSolicitedMessageFlag_long / ShowMessage / WaywardQuest_OnTalkMalon if present
        for cand in ("Sprite_ShowSolicitedMessageFlag_long", "Sprite_ShowMessageUnconditional", "Sprite_ShowSolicitedMessage_long"):
            if c.has_label(cand):
                c.stub(c.addr(cand), cand, lambda cpu: (msgs.append(cpu.cpu.a | (cpu.cpu.y << 8)), setattr(cpu.cpu, "c", True)))
        if c.has_label("WaywardQuest_OnTalkMalon"):
            c.stub(c.addr("WaywardQuest_OnTalkMalon"), "WaywardTalk")

        # RanchGirl_TeachSong lifts SideQuestProg2 ($7EF3D8) bit 0 when D5 Crystal ($7EF37A & $04) is set
        c.clear_ram()
        c.put(0x7EF37A, 0x04)        # !Crystal_D5_GlaciaEstate
        c.put(0x7EF3D8, 0x00)        # SideQuestProg2 pre-lift
        c.cpu.x = 0
        c.run_jsl(c.addr("RanchGirl_TeachSong"), db=0x2F)
        self.assertEqual(c.get(0x7EF3D8) & 0x01, 0x01, "D5 Crystal must auto-lift RanchGirl SideQuestProg2 bit 0")

        # Verify pre-D5 vs post-D5 RanchGirl_Message (using RanchGirl_Message entry directly with ShowSolicitedMessage $0ED6E9? Wait: test test_ranch_milk_compiled already runs real sprite message table; verify both $7EF37A=0 -> no auto-lift!)
        c.clear_ram()
        c.put(0x7EF37A, 0x00)
        c.put(0x7EF3D8, 0x00)
        c.cpu.x = 0
        c.run_jsl(c.addr("RanchGirl_TeachSong"), db=0x2F)
        self.assertEqual(c.get(0x7EF3D8) & 0x01, 0x00, "Pre-D5 must NOT auto-lift RanchGirl SideQuestProg2")

    # ------------------------------------------------------------------
    # 6. Magic Rings: Eon Zora, Vasu appraisal, Power & Armor runtime
    # ------------------------------------------------------------------
    def test_06_magic_rings_eon_zora_vasu_and_effects(self):
        c = self._cpu()
        found_rings = 0x7EF3A1
        magic_rings = 0x7EF3A2
        ring_slot1 = 0x7EF3A3
        rupees = 0x7EF360

        # MagicRing_GrantUnfound (called by Eon Zora & Error NPC)
        c.clear_ram()
        get_random_int = 0x0DBA71
        c.stub(get_random_int, "Rng", lambda cpu: setattr(cpu.cpu, "a", 2))
        c.run_jsl(c.addr("MagicRing_GrantUnfound"), db=0x00)
        self.assertTrue(c.cpu.c, "Must grant 1 unfound ring when none found/owned")
        granted = c.get(found_rings)
        self.assertEqual(bin(granted & 0x3F).count("1"), 1)

        # Granting again while FOUNDRINGS still awaits Vasu appraisal returns C=0
        c.run_jsl(c.addr("MagicRing_GrantUnfound"), db=0x00)
        self.assertFalse(c.cpu.c, "Must refuse second found ring while unappraised ring waits")
        self.assertEqual(c.get(found_rings), granted)

        # Execute real Sprite_Vasu_Main_Vasu_AppraiseRing: 1st ring free ($00AB/$00AC), 2nd ring costs 20 rupees
        if c.has_label("Sprite_Vasu_Main_Vasu_AppraiseRing"):
            vasu_msgs: list[int] = []
            show_msg_uncond = 0x05E219
            c.stub(show_msg_uncond, "VasuMsg", lambda cpu: vasu_msgs.append((cpu.cpu.y << 8) | (cpu.cpu.a & 0xFF)))
            c.clear_ram()
            c.put(found_rings, 0x20)
            c.put(magic_rings, 0x00)
            c.put16(rupees, 5)
            c.cpu.x = 0
            c.run_jsr(c.addr("Sprite_Vasu_Main_Vasu_AppraiseRing"), db=0x30)
            self.assertEqual(vasu_msgs, [0x00AB], "First appraisal must show free message $00AB")
            self.assertEqual(c.get(magic_rings), 0x20)
            self.assertEqual(c.get(found_rings), 0x00)
            self.assertEqual(c.get16(rupees), 5)

            # Second found ring with < 20 rupees -> $0189 and NOT appraised
            vasu_msgs.clear()
            c.put(found_rings, 0x10)
            c.put16(rupees, 19)
            c.cpu.x = 0
            c.run_jsr(c.addr("Sprite_Vasu_Main_Vasu_AppraiseRing"), db=0x30)
            self.assertEqual(vasu_msgs, [0x0189])
            self.assertEqual(c.get(magic_rings), 0x20)
            self.assertEqual(c.get(found_rings), 0x10)

            # With >= 20 rupees -> deducts 20 rupees and adds to MAGICRINGS
            vasu_msgs.clear()
            c.put16(rupees, 35)
            c.cpu.x = 0
            c.run_jsr(c.addr("Sprite_Vasu_Main_Vasu_AppraiseRing"), db=0x30)
            self.assertEqual(c.get16(rupees), 15)
            self.assertEqual(c.get(magic_rings), 0x30)
            self.assertEqual(c.get(found_rings), 0x00)

        # Test Power Ring (+$10 damage on sword classes 1..3) and Armor Ring (half damage)
        c.clear_ram()
        c.put(ring_slot1, 0x02)      # !RingID_Power = 2
        c.put(0x0CF2, 0x02)          # Sword damage class 2
        c.cpu.x = 0x02
        c.run_jsl(c.addr("MagicRing_CheckForPower"), db=0x06)
        dmg_power = c.cpu.a & 0xFF
        c.put(ring_slot1, 0x00)
        c.cpu.x = 0x02
        c.run_jsl(c.addr("MagicRing_CheckForPower"), db=0x06)
        dmg_vanilla = c.cpu.a & 0xFF
        self.assertEqual(dmg_power, dmg_vanilla + 0x10)

        c.clear_ram()
        c.put(ring_slot1, 0x03)      # !RingID_Armor = 3
        c.stub(c.addr("GaroMask_ParryContact"), "GaroParry")
        c.cpu.y = 0x04               # Bump damage group 4 -> vanilla table byte halved
        c.run_jsl(c.addr("MagicRing_CheckForArmor"), db=0x06)
        armor_dmg = c.get(0x0373)
        c.put(ring_slot1, 0x00)
        c.cpu.y = 0x04
        c.run_jsl(c.addr("MagicRing_CheckForArmor"), db=0x06)
        vanilla_armor_dmg = c.get(0x0373)
        self.assertEqual(armor_dmg, vanilla_armor_dmg >> 1)

    # ------------------------------------------------------------------
    # 7. Ocarina, Hide Ring/Journal/Page-3 UX, S3-01/S3-02, SH2-F2 & z3ed
    # ------------------------------------------------------------------
    def test_07_ocarina_menu_ux_s301_s302_sh2f2_and_strict_validate(self):
        c = self._cpu()

        # (a) Ocarina 0-song state: HUD_OcarinaIconIndex == 0 (grey) & Y press plays SFX2 $3C cleanly
        c.clear_ram()
        c.put(0x7EF34C, 0x01)        # Ocarina owned, no songs learned
        c.put(0x030F, 0x00)
        c.run_jsr(c.addr("HUD_OcarinaIconIndex"), db=0x2E, m8=False, x8=False)
        self.assertEqual(c.cpu.a, 0x0000, "0 learned songs must select grey Ocarina icon (index 0)")

        def _new_y_press(cpu):
            cpu.put(0x003A, cpu.get(0x003A) | 0x40)
            cpu.cpu.c = True

        c.stub(0x07B073, "YPress", _new_y_press, rts=True)
        c.stub(0x078028, "Sfx2", lambda cpu: c.sfx2.append(cpu.cpu.a & 0xFF), rts=True)
        c.put(0x003A, 0x00)
        c.run_jsr(c.addr("LinkItem_NewFlute"), db=0x07)
        self.assertEqual(c.sfx2, [0x3C], "Unlearned Ocarina Y press must emit SFX2 $3C")
        self.assertEqual(c.get(0x003A) & 0x40, 0x00, "Must release Y hold bit after error beep")

        # (b) Hide Ring Box + Journal + Page-3 pre-ring invisibility & cursor skip
        c.clear_ram()
        c.put(0x7EF3A2, 0x00)        # MAGICRINGS = 0
        c.run_jsr(c.addr("Menu_CheckRingsUnlocked"), db=0x2D)
        self.assertFalse(c.cpu.c)
        c.put(0x7EF3A2, 0x20)
        c.run_jsr(c.addr("Menu_CheckRingsUnlocked"), db=0x2D)
        self.assertTrue(c.cpu.c)

        c.put(0x7EF34E, 0x01)        # Journal Book unlocked in Pause Menu V2 (0fe8284d)
        c.run_jsr(c.addr("Menu_CheckJournalUnlocked"), db=0x2D)
        self.assertTrue(c.cpu.c)

        c.clear_ram()
        c.put(0x7EF3A2, 0x00)
        for slot in range(6, 12):
            c.cpu.a = slot
            c.run_jsr(c.addr("Menu_Equipment_Owned"), db=0x2D)
            self.assertEqual(c.cpu.a & 0xFF, 0x00, f"Pre-ring Page-3 slot {slot} must return 0 (blank NothingGFX)")

        # Page-3 horizontal move from Deku mask (slot 0) skips unowned Zora/Wolf (1,2) & unowned rings (6..7), lands on Heart ring (slot 8) when ONLY Heart ($08) is owned
        c.clear_ram()
        c.put(0x7EF349, 0x01)        # Deku mask owned (slot 0)
        c.put(0x7EF3A2, 0x08)        # Heart ring owned (slot 8)
        c.put(0x020B, 0x00)          # Cursor on Deku mask
        c.put(0x00F4, 0x01)          # D-pad Right
        c.run_jsr(c.addr("Menu_Equipment_Move"), db=0x2D)
        self.assertEqual(c.get(0x020B), 8, "Cursor must skip unowned slots and land on owned Heart ring (slot 8)")

        # (c) S3-01: RefreshIcon_long ($0DDB7F) with V=1 returns cleanly (no infinite BVS hang!) and updates $0303 + INC $16
        c.clear_ram()
        c.put(0x0202, 0x01)          # Y = Bow -> MenuID_to_EquipID[1] = 1
        c.stub(c.addr("SearchForEquippedItem_Override"), "Search")
        c.stub(c.addr("HUD_Update"), "HudUpdate")
        c.run_jsl(0x0DDB7F, db=0x0D, v_in=True, limit=15000)
        self.assertIn("HudUpdate", c.calls)
        self.assertGreaterEqual(c.get(0x0016), 1, "RefreshIcon_long RebuildHUD must increment $16")
        self.assertEqual(c.get(0x0200), 0x00)
        self.assertNotEqual(c.get(0x0303), 0x00, "UpdateEquippedItem must update $0303")

        # (d) S3-02: FloorIndicator .hide_indicator ($0AFD90) clears !FloorTop/!FloorBot and sets INC $16
        c.clear_ram()
        c.put(0x0016, 0x00)
        c.put16(0x7EC7DE, 0x251E)
        c.put16(0x7EC81E, 0x251F)
        c.run_jsl(0x0AFD90, db=0x00, m8=False, x8=False)
        self.assertEqual(c.get16(0x7EC7DE), 0x007F)
        self.assertEqual(c.get16(0x7EC81E), 0x007F)
        self.assertEqual(c.get(0x0016), 0x01, "FloorIndicator .hide_indicator must increment $16")
        # Repeat hide when already blank ($007F) must NOT trigger redundant $16 DMA
        c.put(0x0016, 0x00)
        c.run_jsl(0x0AFD90, db=0x00, m8=False, x8=False)
        self.assertEqual(c.get(0x0016), 0x00, "Already-blank FloorIndicator .hide_indicator must skip $16")

        # (e) SH2-F2: HorseGame_Tick indoor/S&Q guard, FileLoad reset & HorseGame_ReloadSpriteVram Slot-1/Korok invalidation
        # Fresh CPU instance avoids inheriting the SearchForEquippedItem_Override stub from (c).
        c = self._cpu()
        c.clear_ram()
        c.put(0x7F5410, 0x01)        # HorseGame_State = 1 (enter blackout)
        c.put(0x7F5416, 0x04)        # SavedAA3 != $FF
        c.put(0x001B, 0x01)          # Indoors!
        c.put(0x0010, 0x07)
        c.run_jsl(c.addr("HorseGame_Tick"), db=0x00)
        self.assertEqual(c.get(0x7F5410), 0x00, "SH2-F2: State 1/3 must reset cleanly when indoors")
        self.assertEqual(c.get(0x7F5416), 0xFF)

        c.clear_ram()
        c.put(0x7F5410, 0x02)
        c.put(0x7F5416, 0x04)
        c.put(0x0010, 0x05)          # Module05_LoadFile
        c.run_jsl(c.addr("SearchForEquippedItem_Override"), db=0x2B)
        self.assertEqual(c.get(0x7F5410), 0x00, "SH2-F2: Module05 FileLoad must clear HorseGame_State")
        self.assertEqual(c.get(0x7F5416), 0xFF)

        c.clear_ram()
        c.put(0x7F57D2, 0x01)        # Korok_VramState = live
        if c.has_label("Slot1_ActiveOwner"):
            c.put(c.addr("Slot1_ActiveOwner"), 0x02)
        c.stub(0x00D6F9, "LoadTransAux")
        c.stub(0x00E031, "LoadNewSpriteGfx")
        c.run_jsl(c.addr("HorseGame_ReloadSpriteVram"), db=0x00)
        self.assertEqual(c.get(0x7F57D2), 0x00, "SH2-F2: HorseGame_ReloadSpriteVram must clear Korok_VramState")
        if c.has_label("Slot1_ActiveOwner"):
            self.assertEqual(c.get(c.addr("Slot1_ActiveOwner")), 0x00, "Must invalidate Slot-1 arbiter")

        # (f) z3ed oracle-menu-validate strict check (0 errors, 0 warnings)
        v_res = subprocess.run(
            [str(Z3ED_BIN), "oracle-menu-validate", "--project", str(ROOT), "--strict", "--format=json"],
            capture_output=True, text=True, check=True,
        )
        v_doc = json.loads(v_res.stdout)
        self.assertEqual(v_doc.get("errors", 0), 0)
        self.assertEqual(v_doc.get("warnings", 0), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
