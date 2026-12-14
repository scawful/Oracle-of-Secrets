#!/usr/bin/env python3
"""LakeSnes compiled 65816 CPU suite for the D3 Kalyxo Castle prison sequence."""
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
from dataclasses import dataclass, field, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
GEN_DIR = ROOT / "Scripts" / "Generate"
for p in (TESTS_DIR, GEN_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402
import lz2  # noqa: E402
import sheet_codec  # noqa: E402


def _find_base_rom() -> Path | None:
    candidates = [
        os.environ.get("OOS_D3_BASE_ROM"),
        os.environ.get("OOS_BASE_ROM"),
        os.environ.get("YAZE_PROJECT_ROM"),
        str(Path.home() / "Zelda" / "Projects" / "Oracle-of-Secrets" / "Oracle-of-Secrets.yazeproj" / "rom"),
        str(ROOT / "Roms" / "oos168.sfc"),
        "/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc",
    ]
    for raw in candidates:
        if raw:
            p = Path(raw).expanduser()
            if p.is_file():
                return p
    return None

WRAM = 0x7E0000
SAVE = 0x7EF300
FLAGS = 0x7EF306
SWORD = 0x7EF359
EXIT_MESSAGE_PENDING = 0x7FF368
EXIT_MESSAGE_MARKER = 0xD355
SP = 0x1FFF

# Reviewed room-$65 cell profile (independent of compiled ASM instructions)
CELL_BYTES = {
    0x7E002F: 0x00, 0x7E0AA1: 0x02, 0x7E0132: 0x10, 0x7E00A4: 0x00,
    0x7E040C: 0x10, 0x7E006C: 0x00, 0x7E00EE: 0x00, 0x7E0476: 0x00,
    0x7E00A6: 0x02, 0x7E00A7: 0x02, 0x7E00A9: 0x00, 0x7E00AA: 0x02,
}
CELL_WORDS = {
    0x7E010E: 0x0032, 0x7E00A0: 0x0065, 0x7E048E: 0x0065,
    0x7E00E8: 0x0CD0, 0x7E00E6: 0x0CD0, 0x7E0122: 0x0CD0, 0x7E0124: 0x0CD0,
    0x7E00E2: 0x0A58, 0x7E00E0: 0x0A58, 0x7E011E: 0x0A58, 0x7E0120: 0x0A58,
    0x7E0020: 0x0D18, 0x7E0022: 0x0AD0,
    0x7E0618: 0x0147, 0x7E061A: 0x0149, 0x7E061C: 0x00D7, 0x7E061E: 0x00D9,
    0x7E00EC: 0x01F8, 0x7E0696: 0x1DEE, 0x7E0698: 0x0000,
    0x7E0610: 0x0000, 0x7E0612: 0x0110, 0x7E0614: 0x0000, 0x7E0616: 0x0100,
    0x7E0600: 0x0D00, 0x7E0602: 0x0C00, 0x7E0604: 0x0D10, 0x7E0606: 0x0D10,
    0x7E0608: 0x0A00, 0x7E060A: 0x0A00, 0x7E060C: 0x0A00, 0x7E060E: 0x0B00,
    0x7E04AA: 0x0000,
}

# Sentinel return PC ($7F:8000 -> push $7F, $7F, $FF for RTL; bank:7000 -> push $6F, $FF for RTS)
SENTINEL_RTL = 0x7F8000


def snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def parse_symbols(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m and ":" not in m.group(3):
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


def resolve_sym(labels: dict[str, int], name: str) -> int:
    for cand in (name, f"Oracle_{name}", f"Oracle_Oracle_{name.removeprefix('Oracle_')}"):
        if cand in labels:
            return labels[cand]
    raise KeyError(f"Missing compiled symbol: {name}")


def set_p(cpu: Cpu, p: int) -> None:
    cpu.c = bool(p & 0x01)
    cpu.z = bool(p & 0x02)
    cpu.i = bool(p & 0x04)
    cpu.d = bool(p & 0x08)
    cpu.xf = bool(p & 0x10)
    cpu.mf = bool(p & 0x20)
    cpu.v = bool(p & 0x40)
    cpu.n = bool(p & 0x80)
    if cpu.xf:
        cpu.x &= 0xFF
        cpu.y &= 0xFF


def get_p(cpu: Cpu) -> int:
    return (
        (0x01 if cpu.c else 0)
        | (0x02 if cpu.z else 0)
        | (0x04 if cpu.i else 0)
        | (0x08 if cpu.d else 0)
        | (0x10 if cpu.xf else 0)
        | (0x20 if cpu.mf else 0)
        | (0x40 if cpu.v else 0)
        | (0x80 if cpu.n else 0)
    )


class CpuMachine:
    """Self-contained LakeSnes 65816 execution environment over the compiled ROM."""

    def __init__(self, lib: C.CDLL, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.ram_patches: dict[int, int] = {}
        self.rom_patches: dict[int, int] = {}
        self.stubs: dict[int, tuple[str, int]] = {}  # addr -> (name, 0x6B RTL or 0x60 RTS)
        self.stub_hooks: dict[int, callable] = {}
        self.stub_calls: list[str] = []
        self.writes: list[tuple[int, int]] = []
        self.bad_writes: list[tuple[int, int]] = []
        self.mmio_writes: list[tuple[int, int]] = []

        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self._read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self._write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        for flag in (
            "c", "z", "v", "n", "i", "d", "e", "waiting", "stopped",
            "irqWanted", "nmiWanted", "intWanted", "resetWanted",
        ):
            setattr(self.cpu, flag, False)
        self.cpu.mf = True
        self.cpu.xf = True
        self.cpu.dp = 0
        self.cpu.sp = SP

    def close(self) -> None:
        self.lib.cpu_free(self.p)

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
    def canonical_wram(addr: int) -> int:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return WRAM + lo
        return addr

    def _read(self, addr: int) -> int:
        if addr in self.stubs:
            name, op = self.stubs[addr]
            self.stub_calls.append(name)
            hook = self.stub_hooks.get(addr)
            if hook is not None:
                hook(self)
            return op
        if addr in self.rom_patches:
            return self.rom_patches[addr]
        off = self.ram_offset(addr)
        if off is not None:
            return self.ram[off]
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if lo >= 0x8000 or 0x40 <= (bank & 0x7F) <= 0x6F:
            pc = ((bank & 0x7F) << 15) | (lo & 0x7FFF)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def _write(self, addr: int, val: int) -> None:
        val &= 0xFF
        off = self.ram_offset(addr)
        if off is not None:
            self.ram[off] = val
            self.writes.append((self.canonical_wram(addr), val))
            return
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if (bank & 0x7F) < 0x40 and 0x2100 <= lo <= 0x43FF:
            self.mmio_writes.append((addr, val))
            return
        self.bad_writes.append((addr, val))

    def get(self, addr: int) -> int:
        return self._read(addr)

    def get16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def put(self, addr: int, val: int) -> None:
        off = self.ram_offset(addr)
        if off is None:
            raise AssertionError(f"Attempted non-WRAM seed at ${addr:06X}")
        self.ram[off] = val & 0xFF

    def word(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def seed_pattern(self, regions: tuple[tuple[int, int], ...]) -> dict[int, bytearray]:
        out: dict[int, bytearray] = {}
        for base, size in regions:
            data = bytearray((i * 37 + (base >> 8) + 11) & 0xFF for i in range(size))
            off = self.ram_offset(base)
            assert off is not None
            self.ram[off : off + size] = data
            out[base] = bytearray(data)
        return out

    def snapshot(self, regions: tuple[tuple[int, int], ...]) -> dict[int, bytes]:
        out: dict[int, bytes] = {}
        for base, size in regions:
            off = self.ram_offset(base)
            assert off is not None
            out[base] = bytes(self.ram[off : off + size])
        return out

    def add_stub(self, addr: int, name: str, *, rts: bool = False, hook=None) -> None:
        self.stubs[addr] = (name, 0x60 if rts else 0x6B)
        if hook is not None:
            self.stub_hooks[addr] = hook

    def run(
        self,
        entry: int,
        *,
        a: int = 0xBE11,
        x: int = 0,
        y: int = 0,
        p: int = 0xF5,
        db: int = 0x35,
        dp: int = 0,
        sp: int = SP,
        long_return: bool = True,
        stop_addrs: set[int] | None = None,
        max_steps: int = 3000,
    ) -> tuple[int, int]:
        cpu = self.cpu
        cpu.a = a & 0xFFFF
        cpu.x = x & 0xFFFF
        cpu.y = y & 0xFFFF
        set_p(cpu, p)
        cpu.db = db & 0xFF
        cpu.dp = dp & 0xFFFF
        cpu.sp = sp
        cpu.e = False
        cpu.k = (entry >> 16) & 0xFF
        cpu.pc = entry & 0xFFFF

        if long_return:
            self.ram[sp] = 0x7F
            self.ram[sp - 1] = 0x7F
            self.ram[sp - 2] = 0xFF
            cpu.sp = sp - 3
            stops = stop_addrs or {SENTINEL_RTL}
        else:
            self.ram[sp] = 0x6F
            self.ram[sp - 1] = 0xFF
            cpu.sp = sp - 2
            stops = stop_addrs or {(entry & 0xFF0000) | 0x7000}

        self.writes.clear()
        self.bad_writes.clear()
        self.mmio_writes.clear()
        self.stub_calls.clear()

        for steps in range(max_steps):
            pc = (cpu.k << 16) | cpu.pc
            if pc in stops:
                return pc, steps
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Step cap {max_steps} exceeded at ${cpu.k:02X}:{cpu.pc:04X}")


def run_region_check(
    test: unittest.TestCase,
    machine: CpuMachine,
    regions: tuple[tuple[int, int], ...],
    before: dict[int, bytearray],
    expected: dict[int, bytearray],
    allowed_writes: set[int],
    stack_lo: int = WRAM + SP - 0x40,
    stack_hi: int = WRAM + SP,
    label: str = "",
) -> None:
    test.assertEqual(machine.bad_writes, [], f"{label}: bad writes {machine.bad_writes}")
    test.assertEqual(machine.mmio_writes, [], f"{label}: mmio writes {machine.mmio_writes}")
    stack = set(range(stack_lo, stack_hi + 1))
    trampoline = set(range(0x7F8000, 0x7F8004))
    after = machine.snapshot(regions)
    for base, _ in regions:
        for i, (got, want) in enumerate(zip(after[base], expected[base])):
            addr = base + i
            if addr not in stack:
                test.assertEqual(got, want, f"{label}: ${addr:06X}=${got:02X} != expected ${want:02X}")
    writes = {addr for addr, _ in machine.writes}
    test.assertTrue(
        writes <= (allowed_writes | stack | trampoline),
        f"{label}: undeclared writes {[hex(a) for a in sorted(writes - allowed_writes - stack - trampoline)]}",
    )
    changed = {
        base + i
        for base, _ in regions
        for i, want in enumerate(expected[base])
        if (base + i) not in stack and want != before[base][i]
    }
    test.assertTrue(
        changed <= writes,
        f"{label}: missing traced writes {[hex(a) for a in sorted(changed - writes)]}",
    )


class TestD3PrisonCpu(unittest.TestCase):
    default_rom: bytes | None = None
    default_labels: dict[str, int] | None = None

    @classmethod
    def _build_temp_roms(cls) -> tuple[Path, Path, Path | None]:
        build_sh = ROOT / "Scripts" / "Build" / "build_rom.sh"
        asar_bin = shutil.which("asar") or shutil.which("z3asm")
        base_src = _find_base_rom()
        if not (build_sh.is_file() and asar_bin and base_src is not None):
            raise unittest.SkipTest(
                "Set OOS_D3_CANDIDATE_ROM/OOS_D3_CANDIDATE_SYM or provide build_rom.sh, asar, and an editable base ROM"
            )
        tmp = tempfile.TemporaryDirectory(prefix="oos-d3-cpu-")
        cls.addClassCleanup(tmp.cleanup)
        td = Path(tmp.name)
        base_copy = td / "base_168.sfc"
        shutil.copy2(base_src, base_copy)
        os.chmod(base_copy, 0o644)

        base_bytes = base_copy.read_bytes()
        is_rev5 = (
            len(base_bytes) >= 0x14700A
            and base_bytes[0x147000:0x147008] == b"OOSOW192"
            and int.from_bytes(base_bytes[0x147008:0x14700A], "little") == 5
        )
        env = os.environ.copy()
        d4_water_dir = ROOT / "Dungeons" / "generated" / "d4_water"
        required_water_outputs = (
            ROOT / "Dungeons" / "generated" / "water_gate_runtime_tables.asm",
            d4_water_dir / "25-low.bin",
            d4_water_dir / "25-high.bin",
            d4_water_dir / "25-low-collision.bin",
            d4_water_dir / "25-high-collision.bin",
        )
        if all(p.is_file() for p in required_water_outputs):
            env["OOS_SKIP_WATER_TABLE_GEN"] = "1"
        if (ROOT / "Dungeons" / "generated" / "water_fill_table.asm").is_file():
            env["OOS_SKIP_WATER_FILL_TABLE_GEN"] = "1"
        env["OOS_SKIP_MENU_VALIDATE"] = "1"

        extra_flags: list[str] = []
        if is_rev5:
            spec_sha1 = hashlib.sha1(
                (ROOT / "Data" / "graphics" / "source_sprite_sheets.json").read_bytes()
            ).hexdigest()
            yaze_proj = td / "disposable.yaze"
            yaze_proj.write_text(
                "\n".join([
                    "[files]",
                    f"rom_filename={base_copy}",
                    f"code_folder={ROOT}",
                    "[graphics_sheets]",
                    "source_spec=Data/graphics/source_sprite_sheets.json",
                    f"source_spec_sha1={spec_sha1}",
                    "[feature_flags]",
                    "experimental_page_tile16=true",
                    "[rom_addresses]",
                    "overworld_anim_palette_extension_pc=0x22FE40",
                    "overworld_main_palette_extension_pc=0x22F400",
                    "overworld_anim_palette_extension_abi=0x000001",
                    "overworld_main_palette_extension_count=0x000010",
                    "overworld_main_palette_extension_abi=0x000001",
                    "overworld_aux_palette_extension_pc=0x22F900",
                    "overworld_aux_palette_extension_count=0x000020",
                    "overworld_anim_palette_extension_count=0x000010",
                    "overworld_aux_palette_extension_abi=0x000001",
                    "",
                ]),
                encoding="utf-8",
            )
            env["YAZE_PROJECT_FILE"] = str(yaze_proj)
            extra_flags.append("--experimental-page-tile16")

        cand_rom = td / "d3_candidate_assembled.sfc"
        cand_sym = td / "d3_candidate_assembled.sym"
        # The prison is always built: the default build is the candidate.
        def_rom = cand_rom
        for out_rom, flags in ((cand_rom, []),):
            proc = subprocess.run(
                [
                    "bash", str(build_sh), "168",
                    "--private-rom", str(base_copy),
                    "--out", str(out_rom),
                    *extra_flags, *flags,
                ],
                cwd=str(ROOT), env=env, capture_output=True, text=True, errors="replace",
            )
            if proc.returncode != 0:
                raise AssertionError(
                    f"Isolated build_rom.sh failed ({proc.returncode}):\n{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}"
                )
        return cand_rom, cand_sym, def_rom

    @classmethod
    def setUpClass(cls) -> None:
        env_cand = os.environ.get("OOS_D3_CANDIDATE_ROM")
        env_sym = os.environ.get("OOS_D3_CANDIDATE_SYM")
        env_def = os.environ.get("OOS_D3_DEFAULT_ROM")
        if env_cand or env_sym:
            cand_rom = Path(env_cand) if env_cand else Path(env_sym).with_suffix(".sfc")
            cand_sym = Path(env_sym) if env_sym else cand_rom.with_suffix(".sym")
            def_rom = Path(env_def) if env_def else None
        else:
            cand_rom, cand_sym, def_rom = cls._build_temp_roms()

        if not (cand_rom.is_file() and cand_sym.is_file()):
            raise unittest.SkipTest(
                f"Candidate ROM/sym not found ({cand_rom} / {cand_sym})"
            )
        cls.rom = cand_rom.read_bytes()
        cls.labels = parse_symbols(cand_sym)
        if def_rom is not None and def_rom.is_file() and def_rom.with_suffix(".sym").is_file():
            cls.default_rom = def_rom.read_bytes()
            cls.default_labels = parse_symbols(def_rom.with_suffix(".sym"))
        cls.lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=False)

    def _sym(self, name: str) -> int:
        return resolve_sym(self.labels, name)

    def _new(self) -> CpuMachine:
        m = CpuMachine(self.lib, self.rom, self.labels)
        self.addCleanup(m.close)
        return m

    def test_01_hooks_and_bank73_residency(self) -> None:
        # All ported D3 prison code lives in Bank $73 tail ($73:E000..$73:FFFF).
        # CustomObjectHandler3 moved into the Bank $73 OOSO slice ($73:9000..$73:CFFF)
        # alongside D6 loose_rubble.asm in d1bc28c88 / dc9a44b1f.
        bank73_syms = (
            "Oracle_PrisonSequence_PostMeadowBlade", "D3Prison_TryArmPendingAmbush",
            "D3Prison_PickupMeadowBlade",
            "D3Prison_Capture", "D3Prison_Reclaim", "D3Prison_CompleteEscape",
            "D3Prison_ShouldResumeCell", "D3Prison_CellKeyBlockGate",
            "D3Prison_RestartEscape", "D3Prison_RestartBeforeSave", "D3Prison_ApplyCellProfile",
            "D3Prison_PatrolDispatch", "D3Prison_PatrolContext", "D3Prison_PatrolInit",
            "D3Prison_PatrolStep", "D3Prison_PatrolCanSee", "D3Prison_PatrolCaught", "D3Prison_GuardMain",
            "D3Prison_ThiefStage", "D3Prison_ThiefStageEligible", "D3Prison_ThiefEligible",
            "D3Prison_ThiefCanTalk", "D3Prison_ThiefDispatch", "D3Prison_ThiefMain",
            "D3Prison_BladeStage", "D3Prison_BladeStageEligible", "D3Prison_BladeDispatch",
            "D3Prison_BladeMain", "D3Prison_BladeSheet",
            "D3Prison_ShouldResumeHall", "D3Prison_PlayerControl", "D3Prison_StageGuards",
            "D3Prison_InitGuard", "D3Prison_MoveGuard",
            "D3Prison_ReleaseGuards", "D3Prison_SelectGate", "D3Prison_MirrorGate",
            "D3Prison_RecordExit", "D3Prison_IsTinyPrisonGap", "D3Prison_AllowMinishOrMooshTile",
            "D3Prison_PendingExitGate",
            "D3Prison_WingIsOpen", "D3Prison_WingEntranceAllowed", "D3Prison_WingWarpAllowed",
            "D3Prison_WingWarpGate",
            "D3Prison_BossGateIsOpen", "D3Prison_BossGateDispatch", "D3Prison_BossGateStopCrossing",
            "D3Prison_ShowCaptureTaunt", "D3Prison_TryExitMessage",
        )
        for name in bank73_syms:
            addr = self._sym(name)
            self.assertEqual(addr >> 16, 0x73, f"{name} expected in Bank $73, got ${addr:06X}")
            self.assertTrue(0x73E000 <= addr <= 0x73FFFF, f"{name} outside $73E000..$73FFFF: ${addr:06X}")
        obj6e_addr = self._sym("CustomObjectHandler3")
        self.assertTrue(
            0x739000 <= obj6e_addr <= 0x73CFFF,
            f"CustomObjectHandler3 outside Bank $73 OOSO slice ($739000..$73CFFF): ${obj6e_addr:06X}",
        )

        # Verify all vanilla hook targets
        jsl_hooks = (
            (0x08C43B, "Oracle_PrisonSequence_PostMeadowBlade", b"\xEA\xEA"),
            (0x09F540, "D3Prison_RestartBeforeSave", b""),
            (0x02DADB, "D3Prison_ApplyCellProfile", b""),
            (0x02891B, "D3Prison_SelectGate", b""),
            (0x07A965, "D3Prison_MirrorGate", b""),
            (0x02E4A6, "D3Prison_RecordExit", b"\xEA"),
            (0x0283CE, "D3Prison_PendingExitGate", b""),
            (0x00E1ED, "D3Prison_BladeSheet", b""),
            (0x00D775, "D3Prison_BladeSheet", b""),
            (0x05D543, "D3Prison_BossGateDispatch", b""),
        )
        for hook_addr, target_name, tail in jsl_hooks:
            want = b"\x22" + self._sym(target_name).to_bytes(3, "little") + tail
            off = snes_to_pc(hook_addr)
            self.assertEqual(self.rom[off : off + len(want)], want, f"JSL hook ${hook_addr:06X} -> {target_name}")

        jml_hooks = (
            (0x0588D6, "D3Prison_BladeDispatch"),
            (0x05C227, "D3Prison_PatrolDispatch"),
            (0x1DC8D8, "D3Prison_ThiefDispatch"),
            (0x07D133, "D3Prison_WingWarpGate"),
            (0x01EB8C, "D3Prison_CellKeyBlockGate"),
        )
        for hook_addr, target_name in jml_hooks:
            want = b"\x5C" + self._sym(target_name).to_bytes(3, "little")
            off = snes_to_pc(hook_addr)
            self.assertEqual(self.rom[off : off + 4], want, f"JML hook ${hook_addr:06X} -> {target_name}")

        # Verify post-decomp Slot-3 sites remain native (no inline 3bpp RAM patch hooks) and OOSG W3 $E5 stays free
        # ($E3/$E4 W3 now hold Wind Tribe Temple stairs, 3c1a40620; $E6 W3 holds Abyss Minish dungeon props, a9d14dd9c;
        # the prison never used them).
        self.assertEqual(self.rom[snes_to_pc(0x00E58B) : snes_to_pc(0x00E58F)], b"\xC2\x20\xA0\x3F")
        self.assertEqual(self.rom[snes_to_pc(0x00D783) : snes_to_pc(0x00D788)], b"\x9C\x12\x04\xAB\x6B")
        fc_stream = self._sym("SourceGlobalSheet_FC")
        w3_fc_idx = 3 * 0x20 + (0xFC - 0xDF)
        fc_ptr = (
            (self.rom[snes_to_pc(0x5DFC00 + w3_fc_idx)] << 16)
            | (self.rom[snes_to_pc(0x5DFC80 + w3_fc_idx)] << 8)
            | self.rom[snes_to_pc(0x5DFD00 + w3_fc_idx)]
        )
        self.assertEqual(fc_ptr & 0x7FFFFF, fc_stream & 0x7FFFFF)
        for reserved_g in (0xE5,):
            idx = 3 * 0x20 + (reserved_g - 0xDF)
            self.assertEqual(self.rom[snes_to_pc(0x5DFC00 + idx)], 0, f"OOSG W3 ${reserved_g:02X} must remain untouched")

        # Object 0x6E pointer at $0182DC -> ExpandedObject3 ($01B30B..$01B30F, orphaned WeirdUglyPot slot)
        exp3 = self._sym("ExpandedObject3")
        self.assertEqual(exp3, 0x01B30B, f"ExpandedObject3 moved to $01B30B per Bank $01 lock, got ${exp3:06X}")
        self.assertEqual(
            self.rom[snes_to_pc(0x0182DC) : snes_to_pc(0x0182DC) + 2],
            (exp3 & 0xFFFF).to_bytes(2, "little"),
        )
        self.assertEqual(
            self.rom[snes_to_pc(exp3) : snes_to_pc(exp3) + 5],
            b"\x22" + self._sym("CustomObjectHandler3").to_bytes(3, "little") + b"\x60",
        )

    def test_02_state_machine_and_receipt_cleanup(self) -> None:
        ARM = "Oracle_PrisonSequence_PostMeadowBlade"
        CAPTURE = "D3Prison_Capture"
        RECLAIM = "D3Prison_Reclaim"
        ESCAPE = "D3Prison_CompleteEscape"
        REGIONS = ((WRAM, 0x2000), (SAVE, 0x100))

        @dataclass(frozen=True)
        class Case:
            name: str
            helper: str
            flags: int
            sword: int
            expected_flags: int
            expected_sword: int
            carry: int | None
            room: int = 0x56
            dungeon: int = 0x10
            indoors: int = 1
            module: int = 7
            submodule: int = 0
            item: int = 1
            p: int = 0xF5
            db: int = 0x35
            y: int = 4

        arm = Case("receipt-arms-preserves-reserved", ARM, 0x80, 2, 0x84, 2, None)
        capture = Case("capture-stores-blade", CAPTURE, 0x84, 2, 0xA1, 0, 1)
        reclaim = Case("reclaim-restores-blade", RECLAIM, 0xA1, 0, 0xA9, 2, 1, room=0x54)
        escape = Case("exit-commits-escape", ESCAPE, 0xA9, 2, 0xAB, 2, 1, room=0x55, module=8)
        cases = [arm, capture, reclaim, escape]

        def reject(base: Case, name: str, **changes) -> None:
            c = replace(base, name=name, **changes)
            cases.append(replace(c, expected_flags=c.flags, expected_sword=c.sword, carry=None if c.helper == ARM else 0))

        for name, ch in (
            ("receipt-other-item", dict(item=0)),
            ("receipt-room-alias", dict(room=0x158)),
            ("receipt-room58", dict(room=0x58)),
            ("receipt-other-room", dict(room=0x54)),
            ("receipt-old-wrong-dungeon", dict(dungeon=0x0A)),
            ("receipt-outdoors", dict(indoors=0)),
            ("receipt-other-sword", dict(sword=3)),
            ("receipt-already-captured", dict(flags=0xA1)),
            ("receipt-already-escaped", dict(flags=0x82)),
            ("receipt-partial-reclaimed", dict(flags=0x88)),
            ("receipt-repeat-is-idempotent", dict(flags=0x84)),
        ):
            reject(arm, name, **ch)
        cases.append(replace(arm, name="receipt-native-standing", flags=0, expected_flags=4, y=0, p=0x34))

        for name, ch in (
            ("capture-not-armed", dict(flags=0x80)),
            ("capture-repeat-keeps-backup", dict(flags=0xA1, sword=0)),
            ("capture-escaped", dict(flags=0xAB)),
            ("capture-partial-state", dict(flags=0x85)),
            ("capture-no-sword", dict(sword=0)),
            ("capture-smith-sentinel", dict(sword=0xFF)),
            ("capture-invalid-sword-5", dict(sword=5)),
            ("capture-room58", dict(room=0x58)),
            ("capture-full-room-id", dict(room=0x158)),
            ("capture-other-room", dict(room=0x55)),
            ("capture-other-dungeon", dict(dungeon=0x0A)),
            ("capture-outdoors", dict(indoors=0)),
            ("capture-menu", dict(module=0x0E)),
            ("capture-room-transition", dict(submodule=2)),
        ):
            reject(capture, name, **ch)
        # Heavy Sword (broken=1 / reforged=3) and Master Sword (4) are captured without bypass
        cases.extend((
            replace(capture, name="capture-broken-heavy-1", sword=1, expected_flags=0x91, expected_sword=0),
            replace(capture, name="capture-reforged-heavy-3", sword=3, expected_flags=0xB1, expected_sword=0),
            replace(capture, name="capture-master-4", sword=4, expected_flags=0xC1, expected_sword=0),
        ))

        for name, ch in (
            ("reclaim-repeat", dict(flags=0xA9, sword=2)),
            ("reclaim-before-capture", dict(flags=0x84)),
            ("reclaim-mixed-pending", dict(flags=0xA5)),
            ("reclaim-no-backup", dict(flags=0x81)),
            ("reclaim-invalid-backup-5", dict(flags=0xD1)),
            ("reclaim-invalid-backup-7", dict(flags=0xF1)),
            ("reclaim-smith-sentinel", dict(sword=0xFF)),
            ("reclaim-invalid-current-5", dict(sword=5)),
            ("reclaim-full-room-id", dict(room=0x154)),
            ("reclaim-wrong-table-room", dict(room=0x55)),
            ("reclaim-other-dungeon", dict(dungeon=0x0A)),
            ("reclaim-not-player-control", dict(submodule=0x15)),
        ):
            reject(reclaim, name, **ch)
        cases.extend((
            replace(reclaim, name="reclaim-keeps-better-sword", sword=4, expected_sword=4),
            replace(reclaim, name="reclaim-valid-backup-1", flags=0x91, expected_flags=0x99, expected_sword=1),
            replace(reclaim, name="reclaim-valid-backup-4", flags=0x41, expected_flags=0x49, expected_sword=4),
        ))

        for name, ch in (
            ("exit-repeat", dict(flags=0xAB)),
            ("exit-before-reclaim", dict(flags=0xA1, sword=0)),
            ("exit-partial-reclaimed-only", dict(flags=0xA8)),
            ("exit-still-pending", dict(flags=0xAD)),
            ("exit-no-backup", dict(flags=0x89)),
            ("exit-invalid-backup", dict(flags=0xD9)),
            ("exit-sword-not-restored", dict(sword=1)),
            ("exit-smith-sentinel", dict(sword=0xFF)),
            ("exit-full-room-id", dict(room=0x155)),
            ("exit-other-room", dict(room=0x54)),
            ("exit-merely-entered-room55", dict(module=7)),
            ("exit-outdoor-context-erased", dict(indoors=0, dungeon=0xFF)),
            ("exit-other-dungeon", dict(dungeon=0x0A)),
        ):
            reject(escape, name, **ch)
        cases.append(replace(escape, name="exit-keeps-later-sword", sword=4, expected_sword=4))

        for base in (capture, reclaim, escape):
            for p in (0x04, 0x14, 0x24):
                cases.append(replace(base, name=f"{base.name}-p{p:02X}", p=p, db=0x7E, y=0xA65A if not (p & 0x10) else 0x5A))

        for c in cases:
            with self.subTest(case=c.name):
                m = self._new()
                m.seed_pattern(REGIONS)
                m.put(0x7E0010, c.module)
                m.put(0x7E0011, c.submodule)
                m.put(0x7E001B, c.indoors)
                m.word(0x7E00A0, c.room)
                m.put(0x7E040C, c.dungeon)
                for off, val in ((0x5D, 0xA6), (0x2D8, 0xC7), (0x2D9, 0x59)):
                    m.put(WRAM + off, val)
                for i in range(10):
                    m.put(WRAM + 0xC5E + i, 1)
                x = 7 if (c.p & 0x10) else 0xA517
                if c.helper == ARM:
                    m.put(WRAM + 0xC5E + (x & 0xFF), c.item)
                m.put(FLAGS, c.flags)
                m.put(SWORD, c.sword)
                before = m.snapshot(REGIONS)

                m.run(self._sym(c.helper), a=0xBE11, x=x, y=c.y, p=c.p, db=c.db)
                self.assertEqual(m.stub_calls, [])
                self.assertEqual((m.cpu.x, m.cpu.y, m.cpu.db, m.cpu.dp, m.cpu.sp, m.cpu.e),
                                 (x, c.y, c.db, 0, SP, False))
                got_p = get_p(m.cpu)
                exp_p = c.p
                if c.helper == ARM:
                    exp_p = (c.p & ~0x82) | (0x02 if c.item == 0 else (c.item & 0x80))
                    self.assertEqual(m.cpu.a, 0xBE00 | c.item)
                mask = 0xFF if c.carry is None else 0xFE
                self.assertEqual(got_p & mask, exp_p & mask)
                if c.carry is not None:
                    self.assertEqual(got_p & 1, c.carry)

                expected = {b: bytearray(v) for b, v in before.items()}
                expected[SAVE][FLAGS - SAVE] = c.expected_flags
                expected[SAVE][SWORD - SAVE] = c.expected_sword
                allowed = set()
                if c.helper == ARM:
                    expected[WRAM][0x2E9] = 0
                    allowed.add(WRAM + 0x2E9)
                    if (c.expected_flags & 4) and not (c.flags & 0x0B) and c.item == 1:
                        allowed.add(FLAGS)
                elif c.carry:
                    allowed.add(FLAGS)
                    if c.helper in (CAPTURE, RECLAIM):
                        allowed.add(SWORD)
                run_region_check(self, m, REGIONS, before, expected, allowed, label=c.name)

        # Native receipt completion ($08C515 -> $08C43B hook) and Ancilla22_ItemReceipt
        # draw-only (module 0E/02) + post-message arming in room $56 ($80 -> $84, no direct warp!)
        m = self._new()
        x = 2
        m.add_stub(0x08C5F7, "ItemReceipt_Animate", rts=True)
        for addr, val in (
            (0x7E0010, 0x0E), (0x7E0011, 2), (0x7E001B, 1), (0x7E040C, 0x10),
            (0x7E00A0, 0x56), (0x7E00A1, 0), (FLAGS, 0x80), (SWORD, 2), (0x7EF3C8, 0),
            (0x7E03B1 + x, 0xFF), (0x7E0C54 + x, 1), (0x7E0C4A + x, 0x22),
            (0x7E0C5E + x, 1), (0x7E02E9, 0x5A),
        ):
            m.put(addr, val)
        m.run(0x08C38A, a=0xFF, x=x, y=0x42, p=0x34, db=8, long_return=False)
        self.assertEqual(m.get(0x7E0010), 0x0E)
        self.assertEqual(m.get(0x7E0C68 + x), 0x10, "Message draw-only path not taken")
        self.assertEqual(m.get(FLAGS), 0x80, "Must not arm while message is still open")
        # Close message -> 07/00, expiry runs common cleanup and arms AmbushPending ($84)
        m.put(0x7E0010, 7)
        m.put(0x7E0011, 0)
        m.run(0x08C38A, a=0xFF, x=x, y=0x42, p=0x34, db=8, long_return=False)
        self.assertEqual(m.get(0x7E0010), 7, "Receipt must stay in gameplay until the $56 SW hall arrest")
        self.assertEqual(m.get(FLAGS), 0x84)
        self.assertEqual(m.get(0x7E0C4A + x), 0)
        self.assertEqual(m.get(0x7E02E9), 0)

        m = self._new()
        before = m.seed_pattern(REGIONS)
        for addr, val in (
            (0x7E0010, 7), (0x7E0011, 0), (0x7E001B, 1), (0x7E040C, 0x10),
            (0x7E00A0, 0x56), (0x7E00A1, 0), (FLAGS, 0x80), (SWORD, 2),
            (0x7E03B1 + x, 0), (0x7E0C54 + x, 1), (0x7E0C4A + x, 0x22),
            (0x7E0C5E + x, 1), (0x7E02E9, 1), (0x7E02E4, 1), (0x7E0FC1, 1),
        ):
            m.put(addr, val)
        # Same-bank JSR $C515; RTL wrapper at $08:0E00
        m.ram[0x0E00:0x0E04] = bytes.fromhex("20 15 C5 6B")
        m.run(0x080E00, a=0xBE00, x=x, y=0x5A, p=0x34, db=8)
        self.assertEqual(m.get(FLAGS), 0x84)
        self.assertEqual((m.get(0x7E02E9), m.get(0x7E0C4A + x), m.get(0x7E02E4), m.get(0x7E0FC1)), (0, 0, 0, 0))

        # Direct $56 pickup helper (D3Prison_PickupMeadowBlade; unused while the blade is the $56 chest)
        STORY_BLADE = self._sym("SwordStoryBlade")
        SLOT_FLAGS = self._sym("SwordSlotFlags")
        pickup_cases = (
            ("unarmed-grants-lv2", 0x56, 0x80, 0, 0, 0x80, 1, 0x84, 2, 2, 0x80),
            ("fighter-upgrades-lv2", 0x56, 0x00, 1, 1, 0x80, 1, 0x04, 2, 2, 0x80),
            ("heavy-broken-switches-to-meadow", 0x56, 0x80, 1, 1, 0x83, 1, 0x84, 2, 2, 0x81),
            ("heavy-reforged-switches-to-meadow", 0x56, 0x80, 3, 1, 0x87, 1, 0x84, 2, 2, 0x85),
            ("higher-story-preserved", 0x56, 0x80, 4, 4, 0x80, 1, 0x84, 4, 4, 0x80),
            ("smith-sentinel-rejected", 0x56, 0x80, 0xFF, 2, 0x80, 0, 0x80, 0xFF, 2, 0x80),
            ("wrong-room58-rejected", 0x58, 0x80, 0, 0, 0x80, 0, 0x80, 0, 0, 0x80),
            ("already-pending-rejected", 0x56, 0x84, 2, 2, 0x80, 0, 0x84, 2, 2, 0x80),
            ("already-captured-rejected", 0x56, 0xA1, 0, 2, 0x80, 0, 0xA1, 0, 2, 0x80),
        )
        for name, rm, fl, sw, sb, sf, want_c, exp_fl, exp_sw, exp_sb, exp_sf in pickup_cases:
            with self.subTest(pickup=name):
                m = self._new()
                for addr, val in (
                    (0x7E0010, 7), (0x7E0011, 0), (0x7E001B, 1), (0x7E040C, 0x10),
                    (FLAGS, fl), (SWORD, sw), (STORY_BLADE, sb), (SLOT_FLAGS, sf),
                ):
                    m.put(addr, val)
                m.word(0x7E00A0, rm)
                m.run(self._sym("D3Prison_PickupMeadowBlade"), x=0x13, y=0x29, p=0xF5, db=0x35)
                self.assertEqual(get_p(m.cpu) & 1, want_c)
                self.assertEqual(m.get(FLAGS), exp_fl)
                self.assertEqual(m.get(SWORD), exp_sw)
                self.assertEqual(m.get(STORY_BLADE), exp_sb)
                self.assertEqual(m.get(SLOT_FLAGS), exp_sf)
                self.assertEqual((m.cpu.x & 0xFF, m.cpu.y & 0xFF, m.cpu.db), (0x13, 0x29, 0x35))

    def test_03_checkpoint_keyblock_and_presave(self) -> None:
        # Static camera projection invariants for CELL_WORDS
        wake, scroll = CELL_WORDS[0x7E0022], CELL_WORDS[0x7E00E2]
        self.assertEqual(wake - scroll, 120)
        self.assertEqual((CELL_WORDS[0x7E061C] - (scroll & 0x1FF), CELL_WORDS[0x7E061E] - (scroll & 0x1FF)), (0x7F, 0x81))
        wake_y, scroll_y = CELL_WORDS[0x7E0020], CELL_WORDS[0x7E00E8]
        self.assertEqual(wake_y - scroll_y, 72)
        self.assertEqual((CELL_WORDS[0x7E0618] - (scroll_y & 0x1FF), CELL_WORDS[0x7E061A] - (scroll_y & 0x1FF)), (0x77, 0x79))

        PRED = "D3Prison_ShouldResumeCell"
        PROF = "D3Prison_ApplyCellProfile"
        REST = "D3Prison_RestartEscape"
        REGIONS = ((WRAM, 0x2000), (0x7EC000, 0x200), (SAVE, 0x100))

        cp_cases = (
            ("cold-captured", PRED, 0xA1, 0, True, 0, 0xF5, 0x35, None),
            ("reclaimed-better-sword", PRED, 0xA9, 4, True, 9, 0x04, 0x35, None),
            ("backup-1-sword-0", PRED, 0x11, 0, True, 0, 0x14, 0x35, None),
            ("backup-4-sword-1", PRED, 0x41, 1, True, 0, 0x24, 0x35, None),
            ("pending-only", PRED, 0xA4, 2, False, 0, 0xF5, 0x35, None),
            ("captured-still-pending", PRED, 0xA5, 0, False, 0, 0xF5, 0x35, None),
            ("already-escaped", PRED, 0xAB, 2, False, 0, 0xF5, 0x35, None),
            ("reclaimed-without-capture", PRED, 0xA8, 2, False, 0, 0xF5, 0x35, None),
            ("missing-backup", PRED, 0x81, 0, False, 0, 0xF5, 0x35, None),
            ("backup-out-of-range", PRED, 0xD1, 0, False, 0, 0xF5, 0x35, None),
            ("current-sword-out-of-range", PRED, 0xA1, 5, False, 0, 0xF5, 0x35, None),
            ("smith-sentinel", PRED, 0xA9, 0xFF, False, 0, 0xF5, 0x35, None),
            ("file-load-cell-profile", PROF, 0xA1, 0, True, 5, 0xE5, 2, None),
            ("file-load-reclaimed-restarts-unarmed", PROF, 0xA9, 4, True, 5, 0x24, 2, (0xA1, 0)),
            ("ordinary-module06", PROF, 0xA1, 0, False, 6, 0xE5, 2, None),
            ("ordinary-module07", PROF, 0xA1, 0, False, 7, 0x24, 2, None),
            ("file-load-escaped-unchanged", PROF, 0xAB, 2, False, 5, 0xE5, 2, None),
            ("restart-reclaimed-m16-x16", REST, 0xA9, 2, True, 0, 0xC5, 0x35, (0xA1, 0)),
            ("restart-reclaimed-m16-x8", REST, 0x19, 1, True, 0, 0xD4, 0x35, (0x11, 0)),
            ("restart-reclaimed-m8-x16", REST, 0xB9, 3, True, 0, 0xE5, 0x35, (0xB1, 0)),
            ("restart-reclaimed-m8-x8", REST, 0x49, 4, True, 0, 0xF4, 0x35, (0x41, 0)),
            ("restart-unreclaimed-idempotent", REST, 0x21, 0, True, 0, 0x04, 0x35, (0x21, 0)),
            ("restart-ordinary", REST, 0x80, 2, False, 0, 0x05, 0x35, None),
            ("restart-escaped", REST, 0xAB, 2, False, 0, 0x15, 0x35, None),
        )
        for name, helper, flags, sword, applies, mod, p, db, saved_after in cp_cases:
            with self.subTest(case=name):
                m = self._new()
                m.seed_pattern(REGIONS)
                for addr, val, w in (
                    (0x7E0010, mod, 1), (0x7E0011, 0x17, 1), (0x7E001B, 1 if helper == PROF else 0, 1),
                    (0x7E00A0, 0x0154, 2), (0x7E040C, 0x10 if helper == PROF else 0xFF, 1),
                    (FLAGS, flags, 1), (SWORD, sword, 1),
                ):
                    m.put(addr, val) if w == 1 else m.word(addr, val)
                if helper == PROF:
                    # Post-Underworld_LoadEntrance Castle prison entrance $32 in Light World (#043 guard).
                    m.put(0x7EF3CA, 0)
                    m.word(0x7E010E, 0x0032)
                before = m.snapshot(REGIONS)
                x, y = (0x47, 0x5A) if (p & 0x10) else (0x0154, 0xA65A)
                m.run(self._sym(helper), a=0xBE11, x=x, y=y, p=p, db=db)
                self.assertEqual((m.cpu.x, m.cpu.y, m.cpu.db, m.cpu.dp, m.cpu.sp, m.cpu.e), (x, y, db, 0, SP, False))
                got_p = get_p(m.cpu)
                expected = {b: bytearray(v) for b, v in before.items()}
                allowed = set()
                if helper in (PRED, REST):
                    self.assertEqual(got_p & 0xFE, p & 0xFE)
                    self.assertEqual(got_p & 1, int(applies))
                else:
                    self.assertEqual(m.cpu.a & 0xFF, 0x80)
                    self.assertEqual(got_p, (p & ~0x82) | 0x80)
                    expected[WRAM][0x45] = 0x80
                    allowed.add(WRAM + 0x45)
                    if applies:
                        for addr, val in CELL_BYTES.items():
                            base = 0x7EC000 if addr >= 0x7EC000 else (SAVE if addr >= SAVE else WRAM)
                            expected[base][addr - base] = val
                            allowed.add(addr)
                        for addr, val in CELL_WORDS.items():
                            base = 0x7EC000 if addr >= 0x7EC000 else WRAM
                            expected[base][addr - base : addr - base + 2] = val.to_bytes(2, "little")
                            allowed.update((addr, addr + 1))
                if saved_after is not None:
                    expected[SAVE][FLAGS - SAVE] = saved_after[0]
                    expected[SAVE][SWORD - SAVE] = saved_after[1]
                if applies and helper in (REST, PROF):
                    allowed.update((FLAGS, SWORD))
                run_region_check(self, m, REGIONS, before, expected, allowed, label=name)

        # $65 keyblock seal via native $01EB66 (OpenItemChest -> Object_KeyBlock -> D3Prison_CellKeyBlockGate)
        KB_REGIONS = ((WRAM, 0x2000), (0x7E2000, 0x2000), (0x7EF000, 0x400), (0x7F2000, 0x1000))
        tile = 46 * 64 + 35
        kb_rows = (
            ("captured-cell-keeps-keys", 0x65, 0xA1, 0, 3, False),
            ("reclaimed-unfinished-cell-locked", 0x65, 0xA9, 2, 3, False),
            ("other-room-opens", 0x64, 0xA1, 0, 3, True),
            ("reported-room48-no-key", 0x48, 0x2B, 2, 0, False),
            ("reported-room48-one-key", 0x48, 0x2B, 2, 1, True),
            ("escaped-cell-opens", 0x65, 0xAB, 2, 3, True),
            ("captured-no-keys-locked", 0x65, 0xA1, 0, 0, False),
        )
        for name, room, flags, sword, keys, opens in kb_rows:
            with self.subTest(keyblock=name):
                m = self._new()
                m.seed_pattern(KB_REGIONS)
                for addr, val, w in (
                    (0x7E001B, 1, 1), (0x7E00A0, room, 2), (0x7E040C, 0x10, 2),
                    (FLAGS, flags, 1), (SWORD, sword, 1), (0x7EF36F, keys, 1),
                    (0x7EF366, 0xFFFF, 2), (0x7E0400, 0, 2), (0x7E0402, 0, 2),
                    (0x7E0408, 0, 2), (0x7E1000, 0, 2), (0x7E046A, 0x52, 2),
                    (0x7E06E0, 0x8000 | (tile * 2), 2),
                ):
                    m.put(addr, val) if w == 1 else m.word(addr, val)
                for a in (0x7E00A6, 0x7E00A7, 0x7E00A9, 0x7E00AA):
                    m.put(a, 0)
                for d in (0, 1, 64, 65):
                    m.put(0x7F2000 + tile + d, 0x58)
                m.run(0x01EB66, a=0x58, x=0x47, y=0x5A, p=0x34, db=0x35)
                self.assertEqual(get_p(m.cpu) & 0x31, 0x30 | int(opens))
                self.assertEqual(m.get(0x7EF36F), keys - int(opens))
                self.assertEqual(m.get16(0x7E0402), 0x100 if opens else 0)
                for d in (0, 1, 64, 65):
                    self.assertEqual(m.get(0x7F2000 + tile + d), 0 if opens else 0x58)

        # Pre-save wrapper ($09F540 -> D3Prison_RestartBeforeSave vs native $0BFFBF ResetSomeThingsAfterDeath)
        for name, flags, sword, applies, mod, p, saved_after in (
            ("captured-already-unarmed", 0x21, 0, True, 0x12, 0x35, (0x21, 0)),
            ("reclaimed-resets-before-save", 0xA9, 2, True, 0x17, 0xF4, (0xA1, 0)),
            ("escaped-keeps-blade", 0xAB, 2, False, 0x17, 0x35, None),
            ("pending-keeps-blade", 0xA4, 2, False, 0x12, 0xF4, None),
            ("smith-sentinel-unchanged", 0xA9, 0xFF, False, 0x17, 0x35, None),
        ):
            with self.subTest(presave=name):
                direct = self._new()
                wrapped = self._new()
                for m in (direct, wrapped):
                    m.seed_pattern(REGIONS)
                    for addr, val, w in (
                        (0x7E0010, mod, 1), (0x7E0011, 0x17, 1), (0x7E001B, 0, 1),
                        (0x7E00A0, 0x0154, 2), (0x7E040C, 0xFF, 1),
                        (FLAGS, flags, 1), (SWORD, sword, 1),
                        (0x7E0308, 0, 1), (0x7E02EC, 0, 1),
                    ):
                        m.put(addr, val) if w == 1 else m.word(addr, val)
                    for slot in range(6):
                        m.put(0x7E0C4A + slot, 0)
                x, y = (0x47, 0x5A) if (p & 0x10) else (0x0154, 0xA65A)
                direct.run(0x0BFFBF, a=0xBE11, x=x, y=y, p=p, db=0)
                wrapped.run(self._sym("D3Prison_RestartBeforeSave"), a=0xBE11, x=x, y=y, p=p, db=0)
                for attr in ("a", "x", "y", "db", "dp", "sp", "e"):
                    self.assertEqual(getattr(wrapped.cpu, attr), getattr(direct.cpu, attr))
                self.assertEqual(get_p(wrapped.cpu), get_p(direct.cpu))
                exp_f, exp_s = saved_after if saved_after else (flags, sword)
                self.assertEqual(wrapped.get(FLAGS), exp_f)
                self.assertEqual(wrapped.get(SWORD), exp_s)

    def test_04_patrol_init_step_sight_and_caught(self) -> None:
        CONTEXT = "D3Prison_PatrolContext"
        INIT = "D3Prison_PatrolInit"
        STEP = "D3Prison_PatrolStep"
        SIGHT = "D3Prison_PatrolCanSee"
        CAUGHT = "D3Prison_PatrolCaught"
        SLOT = 7
        REGIONS = ((WRAM, 0x2000), (SAVE, 0x100))

        def setup_patrol(changes: dict[int, int]):
            m = self._new()
            before = m.seed_pattern(REGIONS)
            defaults = {
                0x10: 7, 0x11: 0, 0x1B: 1, 0x40C: 0x10, 0xA0: 0x64, 0xA1: 0,
                0x2E4: 0, 0xFFC: 0, 0xFC1: 0, 0xEE: 0, 0x2B2: 0, 0x55: 0,
                FLAGS: 0x21, SWORD: 0, 0xE20 + SLOT: 0x41, 0xDD0 + SLOT: 9,
                0xE30 + SLOT: 0xE3, 0xF20 + SLOT: 0, 0xDE0 + SLOT: 0,
                0xEB0 + SLOT: 0, 0xE90 + SLOT: 0, 0xDC0 + SLOT: 0x0B,
                0xD10 + SLOT: 0xF0, 0xD30 + SLOT: 0x08,
                0xD00 + SLOT: 0x80, 0xD20 + SLOT: 0x0C,
                0x22: 0x30, 0x23: 0x09, 0x20: 0x80, 0x21: 0x0C,
            }
            for addr, val in (defaults | changes).items():
                m.put(addr if addr >= WRAM else WRAM + addr, val)
            return m, before

        # Context + Sight checks
        sight_cases = (
            ("front-limit64", {0x22: 0x30, 0x23: 0x09, 0x20: 0x80, 0x21: 0x0C}, 1),
            ("front65-rejected", {0x22: 0x31, 0x23: 0x09, 0x20: 0x80, 0x21: 0x0C}, 0),
            ("behind13-rejected", {0x22: 0xE3, 0x23: 0x08, 0x20: 0x80, 0x21: 0x0C}, 0),
            ("behind12-contact", {0x22: 0xE4, 0x23: 0x08, 0x20: 0x80, 0x21: 0x0C}, 1),
            ("minish-still-visible", {0x2B2: 5}, 1),
            ("cape-does-not-hide", {0x55: 1}, 1),
            ("different-floor-rejected", {0xEE: 1}, 0),
            ("partition-blocks-sight", {0x22: 0x20, 0x23: 0x09, 0x20: 0x80, 0x21: 0x0D}, 0),
            ("reclaimed-not-detecting", {FLAGS: 0x29}, 0),
        )
        for name, ch, want_c in sight_cases:
            with self.subTest(sight=name):
                m, _ = setup_patrol(ch)
                m.run(self._sym(SIGHT), a=0xBE9A, x=SLOT, y=0x5A, p=0x34 if want_c else 0xF5, db=0x35)
                self.assertEqual(get_p(m.cpu) & 1, want_c)

        # Init upper + lower
        for name, sx, sy, ex, ey, sub in (
            ("upper", 0x8F0, 0xC60, 0x8F0, 0xC80, 0xE3),
            ("lower", 0x880, 0xD60, 0x880, 0xD78, 0xE4),
        ):
            with self.subTest(init=name):
                m, _ = setup_patrol({
                    0xD10 + SLOT: sx & 255, 0xD30 + SLOT: sx >> 8,
                    0xD00 + SLOT: sy & 255, 0xD20 + SLOT: sy >> 8,
                    0xE30 + SLOT: 0,
                })
                m.run(self._sym(INIT), x=SLOT, p=0x34, db=0x35)
                self.assertEqual(get_p(m.cpu) & 1, 1)
                self.assertEqual(m.get(WRAM + 0xE30 + SLOT), sub)
                self.assertEqual(m.get(WRAM + 0xD10 + SLOT) | (m.get(WRAM + 0xD30 + SLOT) << 8), ex)
                self.assertEqual(m.get(WRAM + 0xD00 + SLOT) | (m.get(WRAM + 0xD20 + SLOT) << 8), ey)

        # Step right endpoint turn (+ active stride speed)
        m, _ = setup_patrol({0xD10 + SLOT: 0x7F, 0xD30 + SLOT: 0x09, 0xDE0 + SLOT: 0, 0xD50 + SLOT: 0})
        m.run(self._sym(STEP), x=SLOT, p=0xF5, db=0x35)
        self.assertEqual(m.get(WRAM + 0xD10 + SLOT) | (m.get(WRAM + 0xD30 + SLOT) << 8), 0x980)
        self.assertEqual(m.get(WRAM + 0xDE0 + SLOT), 1)
        self.assertEqual(m.get(WRAM + 0xD50 + SLOT), 1)

        # Caught sequence: resets Link, clears Minish portal timer, initiates $02A1B1 mirror fade to Ent $32
        m, _ = setup_patrol({0x2B2: 5, 0x5D: 4, 0xAE: 1, 0xAF: 2})
        m.add_stub(self._sym("ResetToLinkGraphics"), "ResetToLinkGraphics")
        m.add_stub(0x02A1B1, "Mirror_SaveRoomData")
        m.run(self._sym(CAUGHT), x=SLOT, p=0xF5, db=0x35)
        self.assertEqual(get_p(m.cpu) & 1, 1)
        self.assertEqual(m.stub_calls, ["ResetToLinkGraphics", "Mirror_SaveRoomData"])
        self.assertEqual(m.get(FLAGS), 0x21)
        self.assertEqual(m.get(SWORD), 0)
        self.assertEqual(m.get(0x7E010E), 0x32)
        self.assertEqual(m.get(0x7E010A), 1)
        self.assertEqual(m.get(0x7E005D), 0)

        # GuardMain 4-state arrest (HylianGuard SprAction 0 -> 3 -> 4 -> 5):
        # Patrol -> Alert (12f + SFX3=$04, SprXSpeed=0) -> Chase (2 px/f, SprXSpeed=2) -> $01CC -> Commit
        GUARD_MAIN = "D3Prison_GuardMain"
        m, _ = setup_patrol({
            0xD10 + SLOT: 0xF0, 0xD30 + SLOT: 0x08,  # Guard_X = $08F0
            0xD00 + SLOT: 0x80, 0xD20 + SLOT: 0x0C,  # Guard_Y = $0C80
            0x22: 0x24, 0x23: 0x09,                  # Link_X  = $0924 (+52 px east -> page cross!)
            0x20: 0x86, 0x21: 0x0C,                  # Link_Y  = $0C86 (+6 px south)
            0x12F: 0,
        })
        m.add_stub(0x05C676, "Guard_HandleAllAnimation_long")
        m.add_stub(0x05FA8E, "Sprite_ShowMessageMinimal")
        m.add_stub(self._sym("ResetToLinkGraphics"), "ResetToLinkGraphics")
        m.add_stub(0x02A1B1, "Mirror_SaveRoomData")

        # Tick 1 (Patrol sees Link -> Alert state 3)
        m.run(self._sym(GUARD_MAIN), x=SLOT, p=0xF5, db=0x35)
        self.assertEqual(m.get(WRAM + 0xD80 + SLOT), 3)
        self.assertEqual(m.get(WRAM + 0xD50 + SLOT), 0)
        self.assertEqual(m.get(WRAM + 0xDF0 + SLOT), 12)
        self.assertEqual(m.get(0x7E012F), 4)
        self.assertEqual((m.get(0x7E02E4), m.get(0x7E0FFC), m.get(0x7E0FC1)), (1, 1, 1))

        # 12 alert ticks -> Chase (Action=4, SprXSpeed=2, TimerA=60)
        for _ in range(12):
            m.run(self._sym(GUARD_MAIN), x=SLOT, p=0xF5, db=0x35)
        self.assertEqual(m.get(WRAM + 0xD80 + SLOT), 4)
        self.assertEqual(m.get(WRAM + 0xD50 + SLOT), 2)
        self.assertEqual(m.get(WRAM + 0xDF0 + SLOT), 60)

        # Chase until arrival (dx goes 52 -> <= 14 across $08FF -> $0900 boundary)
        chase_frames = 0
        seen_gfx = set()
        while m.get(WRAM + 0xD80 + SLOT) == 4 and chase_frames < 40:
            m.run(self._sym(GUARD_MAIN), x=SLOT, p=0xF5, db=0x35)
            chase_frames += 1
            seen_gfx.add(m.get(WRAM + 0xDC0 + SLOT))
        gx = m.get(WRAM + 0xD10 + SLOT) | (m.get(WRAM + 0xD30 + SLOT) << 8)
        self.assertGreaterEqual(gx, 0x0916)
        self.assertLessEqual(abs(0x0924 - gx), 14)
        self.assertEqual(m.get(WRAM + 0xD80 + SLOT), 5)
        self.assertEqual(m.get(WRAM + 0xD50 + SLOT), 0)
        self.assertEqual(m.get16(0x7E1CF0), 0x01CC)
        self.assertIn("Sprite_ShowMessageMinimal", m.stub_calls)
        self.assertTrue(seen_gfx & {0x0B, 0x0C, 0x0D})

        # Post-dialogue tick in State 5 -> clears locks, resets action, commits PatrolCaught
        m.run(self._sym(GUARD_MAIN), x=SLOT, p=0xF5, db=0x35)
        self.assertEqual(m.get(WRAM + 0xD80 + SLOT), 0)
        self.assertEqual((m.get(0x7E02E4), m.get(0x7E0FFC), m.get(0x7E0FC1)), (0, 0, 0))
        self.assertIn("ResetToLinkGraphics", m.stub_calls)
        self.assertIn("Mirror_SaveRoomData", m.stub_calls)
        self.assertEqual(m.get(0x7E010E), 0x32)

        # Failsafe cap: 60 chase ticks while far triggers $01CC without hanging
        m, _ = setup_patrol({
            0xD10 + SLOT: 0x40, 0xD30 + SLOT: 0x08,
            0xD00 + SLOT: 0x80, 0xD20 + SLOT: 0x0C,
            0xD80 + SLOT: 4, 0xDF0 + SLOT: 60,
            0x22: 0xC0, 0x23: 0x09, 0x20: 0x80, 0x21: 0x0C,
        })
        m.add_stub(0x05C676, "Guard_HandleAllAnimation_long")
        m.add_stub(0x05FA8E, "Sprite_ShowMessageMinimal")
        for _ in range(60):
            m.run(self._sym(GUARD_MAIN), x=SLOT, p=0xF5, db=0x35)
        self.assertEqual(m.get(WRAM + 0xD80 + SLOT), 5)
        self.assertEqual(m.get16(0x7E1CF0), 0x01CC)
        self.assertIn("Sprite_ShowMessageMinimal", m.stub_calls)

    def test_05_thief_staging_talk_and_departure(self) -> None:
        ELIGIBLE = "D3Prison_ThiefEligible"
        TALK = "D3Prison_ThiefCanTalk"
        STAGE = "D3Prison_ThiefStage"
        MAIN = "D3Prison_ThiefMain"
        REGIONS = ((WRAM, 0x2000), (SAVE, 0x100))

        def setup_thief(changes: dict[int, int]):
            m = self._new()
            m.seed_pattern(REGIONS)
            defaults = {
                0x10: 7, 0x11: 0, 0x1B: 1, 0x40C: 0x10,
                0xA0: 0x65, 0xA1: 0, 0x48E: 0x65, 0x48F: 0,
                0x22: 0x60, 0x23: 0x0B, 0x20: 0xF4, 0x21: 0x0C,
                0xEE: 0, 0x2F: 0, 0x2B2: 0, 0x5D: 0, 0xF6: 0x80,
                0x2E4: 0, 0xFFC: 0, 0xFC1: 0, 0x4D: 0, 0x2DA: 0, 0x308: 0,
                FLAGS: 0x21, SWORD: 0,
            }
            for i in range(5):
                defaults[0xC4A + i] = 0
            for slot in range(16):
                defaults.update({0xDD0 + slot: 9, 0xE20 + slot: 0x41, 0xE30 + slot: 0, 0xDA0 + slot: 0})
            for addr, val in (defaults | changes).items():
                m.put(addr if addr >= WRAM else WRAM + addr, val)
            return m

        for name, ch, want in (
            ("talk-south-center", {}, 1),
            ("talk-south-left-bound", {0x22: 0x4E, 0x23: 0x0B}, 1),
            ("talk-south-left-out", {0x22: 0x4D, 0x23: 0x0B}, 0),
            ("talk-south-right-bound", {0x22: 0x72, 0x23: 0x0B}, 1),
            ("talk-south-right-out", {0x22: 0x73, 0x23: 0x0B}, 0),
            ("talk-south-y-top-bound", {0x20: 0xE4, 0x21: 0x0C}, 1),
            ("talk-south-y-bot-out", {0x20: 0x05, 0x21: 0x0D}, 0),
            ("talk-north-face-down", {0x2F: 2, 0x20: 0xD0, 0x21: 0x0C}, 1),
            ("talk-north-face-down-out", {0x2F: 2, 0x20: 0xBF, 0x21: 0x0C}, 0),
            ("talk-east-face-left", {0x2F: 4, 0x22: 0x74, 0x23: 0x0B, 0x20: 0xE0, 0x21: 0x0C}, 1),
            ("talk-east-face-left-out", {0x2F: 4, 0x22: 0x85, 0x23: 0x0B, 0x20: 0xE0, 0x21: 0x0C}, 0),
            ("talk-west-face-right", {0x2F: 6, 0x22: 0x4C, 0x23: 0x0B, 0x20: 0xE0, 0x21: 0x0C}, 1),
            ("talk-west-face-right-out", {0x2F: 6, 0x22: 0x3B, 0x23: 0x0B, 0x20: 0xE0, 0x21: 0x0C}, 0),
            ("talk-facing-away-rejected", {0x2F: 4}, 0),
            ("talk-minish-allowed", {0x2B2: 5, 0x2F: 6, 0x22: 0x4E, 0x23: 0x0B, 0x20: 0xE0, 0x21: 0x0C}, 1),
            ("talk-no-new-A", {0xF6: 0}, 0),
            ("talk-unarmed-grab-5d-11", {0x5D: 0x11}, 1),
            ("talk-reclaimed-blocked", {FLAGS: 0x29}, 0),
        ):
            with self.subTest(thief=name):
                m = setup_thief(ch)
                m.run(self._sym(TALK), x=7, p=0x34 if want else 0xF5)
                self.assertEqual(get_p(m.cpu) & 1, want)
                self.assertEqual(m.cpu.x & 0xFF, 7, f"{name}: must preserve sprite slot X")

        # Stage into highest free slot (slot 15)
        m = setup_thief({0xDD0 + 5: 0, 0xDD0 + 15: 0})
        m.run(self._sym(STAGE), x=7, p=0xF5)
        self.assertEqual(m.get(WRAM + 0xDD0 + 15), 9)
        self.assertEqual(m.get(WRAM + 0xE20 + 15), 0xC4)
        self.assertEqual(m.get(WRAM + 0xE30 + 15), 0xD3)
        self.assertEqual(m.get(WRAM + 0xDA0 + 15), 0x65)
        self.assertEqual(m.get(WRAM + 0xE40 + 15), 0x82)
        self.assertEqual(m.get(WRAM + 0xCD2 + 15), 0x00)
        self.assertEqual(m.get(WRAM + 0xCAA + 15), 0x80)
        self.assertEqual(m.get(WRAM + 0xE60 + 15) & 0x40, 0x40)

        # Departure: once BladeReclaimed ($29) or Sword != 0, ThiefMain clears its own SprState
        m = setup_thief({FLAGS: 0x29, SWORD: 2, 0xDD0 + 15: 9, 0xE20 + 15: 0xC4, 0xE30 + 15: 0xD3})
        m.run(self._sym(MAIN), x=15, p=0x34)
        self.assertEqual(m.get(WRAM + 0xDD0 + 15), 0)

    def test_06_blade_reclaim_and_sheet_swap(self) -> None:
        # Sheet swap ($00E1ED / $00D775 -> D3Prison_BladeSheet):
        # Room $54 routes Armos Slot 3 ($1D) -> spr $89 (OOSG W3 $FC) and legacy SprSet $61 $52 -> $36.
        for name, room, sprset, ind, dungeon, sheet_in, want in (
            ("room54-swaps-1d-to-89", 0x54, 0x49, 1, 0x10, 0x1D, 0x89),
            ("room54-swaps-52-to-36", 0x54, 0x61, 1, 0x10, 0x52, 0x36),
            ("room55-keeps-1d", 0x55, 0x49, 1, 0x10, 0x1D, 0x1D),
            ("room55-keeps-52", 0x55, 0x61, 1, 0x10, 0x52, 0x52),
            ("room64-keeps-1d", 0x64, 0x49, 1, 0x10, 0x1D, 0x1D),
            ("room54-other-sprset-keeps-52", 0x54, 0x41, 1, 0x10, 0x52, 0x52),
            ("room54-other-sheet-keeps-46", 0x54, 0x61, 1, 0x10, 0x46, 0x46),
            ("outdoors-keeps-1d", 0x54, 0x49, 0, 0x10, 0x1D, 0x1D),
            ("other-dungeon-keeps-1d", 0x54, 0x49, 1, 0x0A, 0x1D, 0x1D),
        ):
            with self.subTest(sheet=name):
                m = self._new()
                m.put(0x7E001B, ind)
                m.word(0x7E00A0, room)
                m.put(0x7E040C, dungeon)
                m.put(0x7E0AA3, sprset)
                m.run(self._sym("D3Prison_BladeSheet"), a=sheet_in, x=0x1234, y=0x5678, p=0x24, db=0)
                self.assertEqual(m.cpu.a & 0xFF, want)
                self.assertEqual(m.get(0x7EC2FF), want)

        # Source-backed OOSG W3 $FC (spr $89 -> SourceGlobalSheet_FC):
        # verify GfxSheet_GetPtr_Spr / SprCA resolve Y=$89 in Dungeon ($1B=1) to the compiled LZ2 stream,
        # whose decompressed 3bpp data preserves all 58 Armos ($1D) tiles and places Blade ($36) tiles in $CE-$EF.
        fc_addr = self._sym("SourceGlobalSheet_FC")
        for helper, dp_base in (("GfxSheet_GetPtr_Spr", 0x00), ("GfxSheet_GetPtr_SprCA", 0xC8)):
            m = self._new()
            m.put(0x7E001B, 1)
            m.word(0x7E00A0, 0x0054)
            m.put(0x7E040C, 0x10)
            m.run(self._sym(helper), a=0, x=0x12, y=0x89, p=0x34, db=0)
            got_ptr = m.get(0x7E0000 + dp_base) | (m.get(0x7E0001 + dp_base) << 8) | (m.get(0x7E0002 + dp_base) << 16)
            self.assertEqual(got_ptr & 0x7FFFFF, fc_addr & 0x7FFFFF, f"{helper} Y=$89 must resolve W3 $FC")

        raw_fc, _ = lz2.decompress(self.rom, snes_to_pc(fc_addr), max_output=0x600)
        self.assertEqual(len(raw_fc), 0x600)
        src_grid = sheet_codec.text_to_grid(
            (ROOT / "Data" / "graphics" / "sprites" / "gFC_d3_blade_armos.txt").read_text(encoding="utf-8")
        )
        self.assertEqual(raw_fc, sheet_codec.grid_to_sheet(src_grid))

        def sheet_ptr(gid: int) -> int:
            b = self.rom[snes_to_pc(self._sym("GfxSheet_Bank") + gid)]
            h = self.rom[snes_to_pc(self._sym("GfxSheet_High") + gid)]
            l = self.rom[snes_to_pc(self._sym("GfxSheet_Low") + gid)]
            return (b << 16) | (h << 8) | l

        raw_1d, _ = lz2.decompress(self.rom, snes_to_pc(sheet_ptr(0x90)), max_output=0x600)
        raw_36, _ = lz2.decompress(self.rom, snes_to_pc(sheet_ptr(0xA9)), max_output=0x600)
        blade_src = (3, 4, 19, 20, 32, 48)
        blade_dst = (14, 15, 30, 31, 46, 47)
        for st, dt in zip(blade_src, blade_dst):
            self.assertEqual(raw_fc[dt * 24 : (dt + 1) * 24], raw_36[st * 24 : (st + 1) * 24])
        for t in range(64):
            if t not in blade_dst:
                self.assertEqual(raw_fc[t * 24 : (t + 1) * 24], raw_1d[t * 24 : (t + 1) * 24])

        # BladeStage + BladeMain silent reclaim at $54 BL plinth ($0880, $0B80)
        m = self._new()
        for addr, val in (
            (0x7E0010, 7), (0x7E0011, 0), (0x7E001B, 1), (0x7E040C, 0x10),
            (0x7E00A0, 0x54), (0x7E00A1, 0), (0x7E048E, 0x54), (0x7E048F, 0),
            (FLAGS, 0x21), (SWORD, 0),
        ):
            m.put(addr, val)
        for slot in range(16):
            m.put(0x7E0DD0 + slot, 9 if slot != 15 else 0)
        m.run(self._sym("D3Prison_BladeStage"), p=0xF5, db=0)
        self.assertEqual(m.get(0x7E0DD0 + 15), 9)
        self.assertEqual(m.get(0x7E0E20 + 15), 0x62)
        self.assertEqual(m.get(0x7E0E30 + 15), 0xD3)
        self.assertEqual(m.get(0x7E0DA0 + 15), 0x54)
        self.assertEqual(m.get(0x7E0D10 + 15) | (m.get(0x7E0D30 + 15) << 8), 0x0880)
        self.assertEqual(m.get(0x7E0D00 + 15) | (m.get(0x7E0D20 + 15) << 8), 0x0B80)

        # Verify BladeDraw selects $C3..$F0 for Sheet $36 and $CE..$EF for Sheet $1D
        drawn_chrs: list[list[int]] = []
        def capture_oam_table(mach: CpuMachine) -> None:
            ptr = mach.get16(0x7E0008)
            drawn_chrs.append([mach.get(0x7E0000 + ptr + i * 8 + 4) for i in range(6)])

        m.add_stub(0x05DF75, "SpriteDraw", hook=capture_oam_table)
        m.add_stub(self._sym("Sprite_CheckActive"), "Sprite_CheckActive", hook=lambda mach: setattr(mach.cpu, "c", True))
        m.add_stub(0x07F4D0, "CheckIfLinkIsBusy", hook=lambda mach: setattr(mach.cpu, "c", False))
        m.add_stub(0x00D2C8, "DecompressSwordGraphics")
        m.add_stub(0x1BED03, "Palettes_Load_Sword")

        # Old TL position (0x0878, 0x0A90) must now be rejected as far; Minish at $54 BL rejected
        m.word(0x7E0022, 0x0878)
        m.word(0x7E0020, 0x0A90)
        m.put(0x7E002F, 0)
        m.put(0x7E00EE, 0)
        m.put(0x7E005D, 0)
        m.put(0x7E00F6, 0x80)
        m.put(0x7E02B2, 0)
        m.word(0x7E1CF0, 0xBEEF)
        m.put(0x7EC2FF, 0x36)
        m.run(self._sym("D3Prison_BladeMain"), x=15, p=0x34)
        self.assertEqual(m.get(SWORD), 0)
        self.assertEqual(m.get(FLAGS), 0x21)
        self.assertEqual(drawn_chrs[-1], [0xC3, 0xC4, 0xD3, 0xD4, 0xE0, 0xF0])

        # Minish Link at $54 BL (0x0878, 0x0B90) fails to reclaim; spr $89 (OOSG W3 $FC) selects $CE..$EF
        m.word(0x7E0020, 0x0B90)
        m.put(0x7E02B2, 5)
        m.put(0x7EC2FF, 0x89)
        m.run(self._sym("D3Prison_BladeMain"), x=15, p=0x34)
        self.assertEqual(m.get(SWORD), 0)
        self.assertEqual(m.get(FLAGS), 0x21)
        self.assertEqual(drawn_chrs[-1], [0xCE, 0xCF, 0xDE, 0xDF, 0xEE, 0xEF])

        # Human Link at $54 BL (0x0878, 0x0B90) facing up presses A -> Sword 0->2, flags $29, no message!
        m.put(0x7E02B2, 0)
        m.run(self._sym("D3Prison_BladeMain"), x=15, p=0x34)
        self.assertEqual(m.get(SWORD), 2)
        self.assertEqual(m.get(FLAGS), 0x29)
        self.assertEqual(m.get(0x7E0DD0 + 15), 0)
        self.assertEqual(m.get16(0x7E1CF0), 0xBEEF, "Blade reclaim must be silent (no message!)")
        self.assertIn("DecompressSwordGraphics", m.stub_calls)
        self.assertIn("Palettes_Load_Sword", m.stub_calls)

    def test_06b_blade_reachable_approaches(self) -> None:
        """b95 grow-pad overlap and side approaches must accept one A press."""
        cases = [
            ("grow-pad", 0x878, 0xB78, 2, {}, True),
            ("south", 0x878, 0xB93, 0, {}, True),
            ("west", 0x860, 0xB80, 6, {}, True),
            ("east", 0x890, 0xB80, 4, {}, True),
            ("north", 0x878, 0xB70, 2, {}, True),
            ("far-west", 0x85F, 0xB80, 6, {}, False),
            ("far-east", 0x891, 0xB80, 4, {}, False),
            ("far-north", 0x878, 0xB6F, 2, {}, False),
            ("far-south", 0x878, 0xBA1, 0, {}, False),
            ("minish", 0x878, 0xB78, 2, {0x7E02B2: 5}, False),
            ("other-floor", 0x878, 0xB78, 2, {0x7E00EE: 1}, False),
            ("no-A", 0x878, 0xB78, 2, {0x7E00F6: 0}, False),
            ("other-room", 0x878, 0xB78, 2, {0x7E00A0: 0x55}, False),
            ("not-captured", 0x878, 0xB78, 2, {FLAGS: 0}, False),
        ]
        for name, x, y, facing, changes, allowed in cases:
            with self.subTest(name=name):
                m = self._new()
                values = {0x7E0010: 7, 0x7E0011: 0, 0x7E001B: 1,
                          0x7E040C: 0x10, 0x7E00A0: 0x54, 0x7E00A1: 0,
                          FLAGS: 0x21, SWORD: 0, 0x7E00F6: 0x80,
                          0x7E002F: facing, 0x7E0DDF: 9}
                for addr, value in (values | changes).items():
                    m.put(addr, value)
                m.word(0x7E0022, x)
                m.word(0x7E0020, y)
                m.word(0x7E1CF0, 0xBEEF)
                m.add_stub(0x05DF75, "SpriteDraw")
                m.add_stub(self._sym("Sprite_CheckActive"), "Sprite_CheckActive",
                           hook=lambda mach: setattr(mach.cpu, "c", True))
                m.add_stub(0x07F4D0, "CheckIfLinkIsBusy",
                           hook=lambda mach: setattr(mach.cpu, "c", False))
                m.add_stub(0x00D2C8, "DecompressSwordGraphics")
                m.add_stub(0x1BED03, "Palettes_Load_Sword")
                m.run(self._sym("D3Prison_BladeMain"), x=15, p=0x34)
                self.assertEqual(m.get(SWORD), 2 if allowed else 0)
                self.assertEqual(m.get(FLAGS), 0x29 if allowed else changes.get(FLAGS, 0x21))
                self.assertEqual(m.get16(0x7E1CF0), 0xBEEF)
                self.assertEqual(m.cpu.sp, SP)

    def test_07_hall_arrest_and_gates(self) -> None:
        # Select, Minish tiny gap (blocks Moosh!), MirrorGate, RecordExit, PendingExitGate
        for helper, ch, exp_c, exp_a in (
            ("D3Prison_ShouldResumeHall", {FLAGS: 0x84, SWORD: 1}, 1, None),
            ("D3Prison_ShouldResumeHall", {FLAGS: 0x84, SWORD: 2}, 1, None),
            ("D3Prison_ShouldResumeHall", {FLAGS: 0x84, SWORD: 3}, 1, None),
            ("D3Prison_ShouldResumeHall", {FLAGS: 0x84, SWORD: 4}, 1, None),
            ("D3Prison_ShouldResumeHall", {FLAGS: 0x84, SWORD: 0}, 0, None),
            ("D3Prison_ShouldResumeHall", {FLAGS: 0x84, SWORD: 5}, 0, None),
            ("D3Prison_ShouldResumeHall", {FLAGS: 0x84, SWORD: 0xFF}, 0, None),
            ("D3Prison_SelectGate", {0x1B: 1, 0x40C: 0x10, 0xA1: 0, FLAGS: 0x84, SWORD: 2, 0xF0: 0x20}, None, 0x00),
            ("D3Prison_SelectGate", {0x1B: 1, 0x40C: 0x10, 0xA1: 0, FLAGS: 0xA1, SWORD: 0, 0xF0: 0x20}, None, 0x20),
            ("D3Prison_IsTinyPrisonGap", {0x1B: 1, 0x40C: 0x10, 0xA0: 0x65, 0xA1: 0, FLAGS: 0xA1, SWORD: 0}, 1, None),
            ("D3Prison_IsTinyPrisonGap", {0x1B: 1, 0x40C: 0x10, 0xA0: 0x64, 0xA1: 0, FLAGS: 0xA9, SWORD: 2}, 1, None),
            ("D3Prison_IsTinyPrisonGap", {0x1B: 1, 0x40C: 0x10, 0xA0: 0x66, 0xA1: 0, FLAGS: 0xA1, SWORD: 0}, 0, None),
            ("D3Prison_IsTinyPrisonGap", {0x1B: 1, 0x40C: 0x10, 0xA0: 0x65, 0xA1: 0, FLAGS: 0xAB, SWORD: 2}, 0, None),
        ):
            with self.subTest(hall_gate=helper, ch=ch):
                m = self._new()
                for k, v in ch.items():
                    m.put(k if k >= WRAM else WRAM + k, v)
                m.run(self._sym(helper), a=0xBE11, p=0x75)
                if exp_c is not None:
                    self.assertEqual(get_p(m.cpu) & 1, exp_c)
                if exp_a is not None:
                    self.assertEqual(m.cpu.a & 0xFF, exp_a)

        # MirrorGate blocks captured cell & pending hall ($012E=$3C), passes elsewhere
        m = self._new()
        m.add_stub(0x02A1B1, "NativeMirror")
        m.put(0x7E001B, 1)
        m.put(0x7E040C, 0x10)
        m.word(0x7E00A0, 0x65)
        m.put(FLAGS, 0xA1)
        m.put(SWORD, 0)
        m.run(self._sym("D3Prison_MirrorGate"), p=0x34)
        self.assertEqual(m.stub_calls, [])
        self.assertEqual(m.get(0x7E012E), 0x3C)

        # PendingExitGate ($0283CE) saves & reloads room $56 (Ent $28) on exit attempt during pending arrest; room $58 is native
        for room_id, should_intercept in ((0x56, True), (0x58, False)):
            with self.subTest(pending_exit_room=hex(room_id)):
                m = self._new()
                m.add_stub(0x02856A, "AdjustLinkBunnyStatus")
                for addr, val, w in (
                    (0x7E0010, 8, 1), (0x7E0011, 0, 1), (0x7E001B, 1, 1), (0x7E00A0, room_id, 2),
                    (0x7E040C, 0x10, 1), (FLAGS, 0x84, 1), (SWORD, 2, 1),
                    (0x7E00A6, 0, 2), (0x7E00A9, 0, 2), (0x7E0400, 0xA000, 2),
                    (0x7E0402, 0x00B0, 2), (0x7E0408, 0x0100, 2), (0x7EF36F, 3, 1),
                ):
                    m.put(addr, val) if w == 1 else m.word(addr, val)
                m.run(self._sym("D3Prison_PendingExitGate"), p=0x75)
                if should_intercept:
                    self.assertEqual(get_p(m.cpu) & 1, 1)
                    self.assertEqual(m.get(0x7E0010), 5)
                    self.assertEqual(m.get16(0x7E010E), 0x0028)
                    self.assertEqual(m.get(0x7EF384), 3)
                else:
                    self.assertEqual(get_p(m.cpu) & 1, 0)
                    self.assertEqual(m.get(0x7E0010), 8)
                    self.assertIn("AdjustLinkBunnyStatus", m.stub_calls)

        # RecordExit commits escape ($A9 -> $AB) & arms EXIT_MESSAGE_MARKER ($D355)
        m = self._new()
        for addr, val in ((0x7E0010, 8), (0x7E001B, 1), (0x7E040C, 0x10), (FLAGS, 0xA9), (SWORD, 2)):
            m.put(addr, val)
        m.word(0x7E00A0, 0x55)
        m.run(self._sym("D3Prison_RecordExit"), a=0xBE11, p=0x75)
        self.assertEqual(m.get(FLAGS), 0xAB)
        self.assertEqual(m.get16(EXIT_MESSAGE_PENDING), EXIT_MESSAGE_MARKER)

        # Room $58 and $56 outside the SW hall (NW blade room, NE) do NOT trigger the arrest staging
        for name, rm, px, py in (
            ("room58-ignored", 0x0058, 0x1078, 0x0A68),
            ("room56-nw-blade-room", 0x0056, 0x0C80, 0x0A80),
            ("room56-ne-outside-hall", 0x0056, 0x0D40, 0x0B80),
        ):
            with self.subTest(hall_ignore=name):
                m = self._new()
                for addr, val, w in (
                    (0x7E0010, 7, 1), (0x7E0011, 0, 1), (0x7E001B, 1, 1), (0x7E040C, 0x10, 1),
                    (0x7E00A0, rm, 2), (0x7E0022, px, 2), (0x7E0020, py, 2),
                    (0x7E00EE, 0, 1), (0x7E005D, 0, 1), (0x7E02E4, 0, 1), (0x7E0FFC, 0, 1),
                    (FLAGS, 0x84, 1), (SWORD, 2, 1),
                ):
                    m.put(addr, val) if w == 1 else m.word(addr, val)
                for s in range(16):
                    m.put(0x7E0DD0 + s, 0)
                m.run(self._sym("D3Prison_PlayerControl"), p=0x75)
                self.assertEqual(m.get(0x7E02E4), 0)
                self.assertEqual(m.get(0x7E0DD0 + 15), 0)

        # Hall arrest PlayerControl: stage 2 guards in the $56 SW hall ($0C20..$0CE0, $0B20..$0BE0),
        # walk west from the east door then north with non-zero speed, hold with 0 speed,
        # then tick to $BF taunt ($1CC) -> $C1 capture ($32 cell fade)
        m = self._new()
        for addr, val, w in (
            (0x7E0010, 7, 1), (0x7E0011, 0, 1), (0x7E001B, 1, 1), (0x7E040C, 0x10, 1),
            (0x7E00A0, 0x56, 2), (0x7E0022, 0x0C78, 2), (0x7E0020, 0x0B50, 2),
            (0x7E00EE, 0, 1), (0x7E005D, 0, 1), (0x7E02E4, 0, 1), (0x7E0FFC, 0, 1),
            (FLAGS, 0x84, 1), (SWORD, 2, 1),
        ):
            m.put(addr, val) if w == 1 else m.word(addr, val)
        for s in range(16):
            m.put(0x7E0DD0 + s, 0)
        m.add_stub(0x02A1B1, "Mirror_SaveRoomData")
        m.run(self._sym("D3Prison_PlayerControl"), p=0x75)
        self.assertEqual(m.get(0x7E02E4), 1)
        self.assertEqual(m.get(0x7E0FFC), 1)
        self.assertEqual(m.get(0x7E0FC1), 1)
        self.assertEqual(m.get(0x7E0DD0 + 15), 9)
        self.assertEqual(m.get(0x7E0E30 + 15), 0xD3)
        self.assertEqual(m.get(0x7E0DD0 + 14), 9)
        self.assertEqual(m.get(0x7E0E30 + 14), 0xD4)
        self.assertLessEqual((m.get(0x7E0F50 + 15) >> 4) & 0x03, 2, "Guard OAM priority must stay <= 2")
        self.assertLessEqual((m.get(0x7E0F50 + 14) >> 4) & 0x03, 2, "Guard OAM priority must stay <= 2")
        # Staged at the east door: X $0CEF / $0CF7 (Y $0B88 / $0B98) after tick 1; non-zero SprXSpeed drives the stride
        self.assertEqual(m.get(0x7E0D10 + 15) | (m.get(0x7E0D30 + 15) << 8), 0x0CEF)
        self.assertEqual(m.get(0x7E0D10 + 14) | (m.get(0x7E0D30 + 14) << 8), 0x0CF7)
        self.assertEqual(m.get(0x7E0D00 + 15) | (m.get(0x7E0D20 + 15) << 8), 0x0B88)
        self.assertNotEqual(m.get(0x7E0D50 + 15), 0, "SprXSpeed must be non-zero while walking west")
        # 96 steps west then 32 north through frame $80 -> stops at ($0C90,$0B68) / ($0C98,$0B78)
        for _ in range(128):
            m.run(self._sym("D3Prison_PlayerControl"), p=0x75)
        self.assertEqual(m.get(0x7E0F80 + 15), 0x81)
        self.assertEqual(m.get(0x7E0D00 + 15) | (m.get(0x7E0D20 + 15) << 8), 0x0B68)
        self.assertEqual(m.get(0x7E0D00 + 14) | (m.get(0x7E0D20 + 14) << 8), 0x0B78)
        self.assertEqual(m.get(0x7E0D10 + 15) | (m.get(0x7E0D30 + 15) << 8), 0x0C90)
        self.assertEqual(m.get(0x7E0D10 + 14) | (m.get(0x7E0D30 + 14) << 8), 0x0C98)
        # Hold phase zeroes speeds so HylianGuard stops stepping and stays parked
        self.assertEqual(m.get(0x7E0D50 + 15), 0)
        self.assertEqual(m.get(0x7E0D40 + 15), 0)
        self.assertEqual(m.get(0x7E0D40 + 14), 0)
        m.run(self._sym("D3Prison_PlayerControl"), p=0x75)
        self.assertEqual(m.get(0x7E0D00 + 15) | (m.get(0x7E0D20 + 15) << 8), 0x0B68)
        self.assertEqual(m.get(0x7E0D00 + 14) | (m.get(0x7E0D20 + 14) << 8), 0x0B78)
        self.assertEqual(m.get(0x7E0D10 + 15) | (m.get(0x7E0D30 + 15) << 8), 0x0C90)
        self.assertEqual(m.get(0x7E0D10 + 14) | (m.get(0x7E0D30 + 14) << 8), 0x0C98)
        self.assertEqual(m.get(0x7E0D50 + 15), 0)
        self.assertEqual(m.get(0x7E0D40 + 15), 0)
        self.assertEqual(m.get(0x7E0D40 + 14), 0)
        # Advance SprTimerF to $BF -> triggers $1CC taunt
        m.put(0x7E0F80 + 15, 0xBF)
        m.run(self._sym("D3Prison_PlayerControl"), p=0x75)
        self.assertEqual(m.get16(0x7E1CF0), 0x01CC)
        self.assertEqual(m.get(0x7E0010), 0x0E)
        # Close message (restore 07/00) -> next tick hits $C1 -> capture & fade
        m.put(0x7E0010, 7)
        m.put(0x7E0011, 0)
        m.run(self._sym("D3Prison_PlayerControl"), p=0x75)
        self.assertEqual(m.get(FLAGS), 0xA1)
        self.assertEqual(m.get(SWORD), 0)
        self.assertEqual(m.get16(0x7E010E), 0x0032)
        self.assertIn("Mirror_SaveRoomData", m.stub_calls)

    def test_08_wing_boss_dialogue_and_obj6e(self) -> None:
        # Wing gates ($32 entrance stays !HasEscaped, $80<->$55 Vault warps unlock once !HasBeenCaptured)
        wing_cases = (
            ("D3Prison_WingEntranceAllowed", dict(a=0xBE32, indoors=0, flags=0x21), 0),
            ("D3Prison_WingEntranceAllowed", dict(a=0xBE32, indoors=0, flags=0x29), 0),
            ("D3Prison_WingEntranceAllowed", dict(a=0xBE32, indoors=0, flags=0xAB), 1),
            ("D3Prison_WingEntranceAllowed", dict(a=0xBE11, indoors=0, flags=0x29), 1),
            ("D3Prison_WingWarpAllowed", dict(room=0x80, target=0x55, flags=0x00), 0),
            ("D3Prison_WingWarpAllowed", dict(room=0x55, target=0x80, flags=0x00), 0),
            ("D3Prison_WingWarpAllowed", dict(room=0x80, target=0x55, flags=0x04), 0),
            ("D3Prison_WingWarpAllowed", dict(room=0x80, target=0x55, flags=0x21), 1),
            ("D3Prison_WingWarpAllowed", dict(room=0x55, target=0x80, flags=0x21), 1),
            ("D3Prison_WingWarpAllowed", dict(room=0x80, target=0x55, flags=0x29), 1),
            ("D3Prison_WingWarpAllowed", dict(room=0x55, target=0x80, flags=0x29), 1),
            ("D3Prison_WingWarpAllowed", dict(room=0x80, target=0x55, flags=0xAB), 1),
            ("D3Prison_WingWarpAllowed", dict(room=0x55, target=0x80, flags=0x02), 1),
            ("D3Prison_WingWarpAllowed", dict(room=0x80, target=0x70, flags=0x00), 1),
        )
        for helper, ch, want in wing_cases:
            with self.subTest(wing=helper, ch=ch):
                m = self._new()
                m.put(0x7E001B, ch.get("indoors", 1))
                m.put(0x7E040C, 0x10)
                m.word(0x7E00A0, ch.get("room", 0x80))
                m.put(0x7EC000, ch.get("target", 0x55))
                m.put(FLAGS, ch["flags"])
                m.run(self._sym(helper), a=ch.get("a", 0xBE32), p=0xE5, db=0x34)
                self.assertEqual(get_p(m.cpu) & 1, want)

        # Boss gate ($39 lightning gate + Stone Mask + invuln + fast crossing stop)
        boss_cases = (
            ("closed-normal", 0x29, 2, 0, 0, 0x076B, 0xFF, True),
            ("closed-stone-mask", 0x29, 2, 1, 1, 0x076B, 0xFF, True),
            ("closed-fast-crossing", 0x29, 2, 0, 0, 0x0744, 0xCB, True),
            ("escaped-smith-sentinel", 0x2B, 0xFF, 0, 0, 0x076B, 0xFF, True),
            ("escaped-valid-blade", 0x2B, 2, 0, 0, 0x076B, 0xFF, False),
            ("safe-south-row", 0x29, 2, 0, 0, 0x076C, 0xFF, False),
        )
        for name, flags, sword, cloak, imm, y, delta, stopped in boss_cases:
            with self.subTest(boss=name):
                m = self._new()
                slot = 7
                for addr, val in (
                    (0x10, 7), (0x11, 0), (0x1B, 1), (0x40C, 0x10), (0x30, delta),
                    (0x55, cloak), (0x37B, imm), (0xFC1, 0), (0xEE, 0),
                    (0xE20 + slot, 0x40), (0xDD0 + slot, 9), (0xF20 + slot, 0),
                    (0xF00 + slot, 0), (0xCAA + slot, 0),
                    (0xD10 + slot, 0x78), (0xD30 + slot, 0x13),
                    (0xD00 + slot, 0x5C), (0xD20 + slot, 0x07),
                ):
                    m.put(WRAM + addr, val)
                m.word(0x7E0022, 0x1378)
                m.word(0x7E0020, y)
                m.word(0x7E00A0, 0x0039)
                m.put(FLAGS, flags)
                m.put(SWORD, sword)
                m.run(self._sym("D3Prison_BossGateStopCrossing"), x=slot, p=0xF5, db=5)
                self.assertEqual(m.get16(0x7E0020), 0x076C if stopped else y)

        # $1D1 post-escape notice once-only & repeat check
        m = self._new()
        for addr, val in ((0x7E0010, 9), (0x7E0011, 0), (0x7E001B, 0), (FLAGS, 0xAB), (SWORD, 2)):
            m.put(addr, val)
        m.word(0x7E00A0, 0x55)
        m.word(EXIT_MESSAGE_PENDING, EXIT_MESSAGE_MARKER)
        m.run(self._sym("D3Prison_TryExitMessage"), p=0xF5)
        self.assertEqual(get_p(m.cpu) & 1, 1)
        self.assertEqual(m.get16(0x7E1CF0), 0x01D1)
        self.assertEqual(m.get16(EXIT_MESSAGE_PENDING), 0)
        # Repeat after close -> C=0 and does not reopen
        m.put(0x7E0010, 9)
        m.put(0x7E0011, 0)
        m.word(0x7E1CF0, 0xBEEF)
        m.run(self._sym("D3Prison_TryExitMessage"), p=0xF5)
        self.assertEqual(get_p(m.cpu) & 1, 0)
        self.assertEqual(m.get16(0x7E1CF0), 0xBEEF)

        # Verify $1CC, $1CF, $1D1 texts exist in Data/dialogue/expanded_messages.json
        # $1CF = scawful pick C (27e0f64f5 / 0f80971f2): Lens-only crawl lore hint, not a crack.
        msgs_raw = json.loads((ROOT / "Data" / "dialogue" / "expanded_messages.json").read_text(encoding="utf-8"))
        msgs = {e["id"]: e["text"] for e in (msgs_raw["messages"] if isinstance(msgs_raw, dict) else msgs_raw)}
        self.assertIn("Another thief in the castle?", msgs[63])
        self.assertIn("Little folk made a", msgs[66])
        self.assertIn("eyes can't catch", msgs[66])
        self.assertIn("lightning gate upstairs", msgs[68])

        # Object 0x6E (CustomObjectHandler3): subtype 0 (table), subtype 1 (wall hole),
        # subtypes 2..3 (D6 mine rubble, d1bc28c88), >=4 (noop bounds)
        for sub, exp_first in ((0, 0x1987), (1, 0x6890), (4, 0xA5A5), (15, 0xA5A5)):
            with self.subTest(obj6e_sub=sub):
                m = self._new()
                m.ram[0x2000:0x2800] = b"\xA5" * 0x800
                m.put(0x7E00BF, 0x00)
                m.put(0x7E00C0, 0x20)
                m.put(0x7E00C1, 0x7E)
                m.word(0x7E00B2, sub >> 2)
                m.word(0x7E00B4, sub & 3)
                m.run(self._sym("CustomObjectHandler3"), a=0, x=0x10, y=0x0100, p=0x04, db=0)
                if sub == 0:
                    self.assertEqual(m.get16(0x7E2100), exp_first)
                elif sub == 1:
                    # Top half (y=26..27) has prio=1 ($6890/$2890, $2897/$2980/$2981);
                    # bottom half (y=28..29) has prio=0 ($0982..$0984, $0985..$0986).
                    self.assertEqual([m.get16(0x7E2100 + c * 2) for c in range(3)], [0x6890, 0x2890, 0x6890])
                    self.assertEqual([m.get16(0x7E2180 + c * 2) for c in range(3)], [0x2897, 0x2980, 0x2981])
                    self.assertEqual([m.get16(0x7E2200 + c * 2) for c in range(3)], [0x0982, 0x0983, 0x0984])
                    self.assertEqual([m.get16(0x7E2280 + c * 2) for c in range(3)], [0xA5A5, 0x0985, 0x0986])
                else:
                    self.assertEqual(m.ram[0x2000:0x2800], b"\xA5" * 0x800)

    def test_09_spawn_loader_and_migration(self) -> None:
        """LoadCheckpointOrWorld routes captured/pending files and migrates stale prison selectors."""
        load_cp = self._sym("LoadCheckpointOrWorld")
        abyss_chk = self._sym("AbyssSpawnMenu_Check")
        stops = {0x028208, abyss_chk, SENTINEL_RTL}

        def run_loader(selector: int, flags: int, sword: int, world: int = 0) -> tuple[int, CpuMachine]:
            m = self._new()
            for addr, val in (
                (0x7EF3C8, selector), (FLAGS, flags), (SWORD, sword),
                (0x7EF3C5, 2), (0x7EF3CA, world), (0x7EF3CC, 0),
                (0x7E001B, 1), (0x7EF4E0, 0xA1),
            ):
                m.put(addr, val)
            m.word(0x7E010E, 0x9876)
            m.word(0x7E04AA, 0xBEEF)
            for addr, name in (
                (0x0DE395, "SearchForEquippedItem_long"),
                (0x0DFA6C, "RebuildHUD_long2"),
                (0x0DDD32, "UpdateEquippedItem_long"),
            ):
                m.add_stub(addr, name)
            end_pc, _ = m.run(load_cp, a=0xAB00, x=5, y=0x42, p=0xF5, db=2, stop_addrs=stops, max_steps=5000)
            return end_pc, m

        # Active captured/reclaimed file -> Ent $32 via $028208
        for flags, sword in ((0x21, 0), (0x29, 2), (0xA1, 0)):
            end_pc, m = run_loader(2, flags, sword)
            self.assertEqual(end_pc, 0x028208)
            self.assertEqual(m.get16(0x7E010E), 0x0032)
            self.assertEqual(m.get(0x7E010A), 1)
            self.assertEqual(m.get16(0x7E04AA), 0)

        # Pending hall arrest -> Ent $28 (room $56) via $028208 (both selector=1 and 0xA4 w/ Sword=1..4)
        for sel, fl, sw in ((1, 0x84, 2), (2, 0xA4, 2), (2, 0xA4, 3), (2, 0x84, 1)):
            end_pc, m = run_loader(sel, fl, sw)
            self.assertEqual(end_pc, 0x028208)
            self.assertEqual(m.get16(0x7E010E), 0x0028)
            self.assertEqual(m.get(0x7E010A), 1)

        # Stale Spawn_Prison (2) on non-captured/non-resumable/escaped files migrates -> Spawn_Sanctuary (1)
        for flags, sword in (
            (0, 2), (2, 2), (3, 2), (0xA2, 2), (0xA3, 2), (0xA6, 2), (0xA7, 2), (0xAB, 2), (0xA4, 0),
        ):
            end_pc, m = run_loader(2, flags, sword)
            self.assertEqual(end_pc, abyss_chk)
            self.assertEqual(m.get(0x7EF3C8), 1)

    def test_10_lens_reveals_room65_crawl_mouth_and_default_guard(self) -> None:
        """Room $0065 crawl mouth is hidden until the Lens circle covers it (scawful: "Hidden, Lens reveals").

        The room uses Lens mode 0 (its walls are BG1, so PEEL/REVEAL would break them). The room draw
        leaves the mouth out of the BG1 buffer; Lens_SyncHiddenHole stripes it into VRAM and back.
        """
        if self.default_rom is not None and self.default_labels is not None:
            tbl_pc = snes_to_pc(resolve_sym(self.default_labels, "Lens_IndoorRoomTable"))
            self.assertEqual(
                self.default_rom[tbl_pc : tbl_pc + 2],
                b"\xff\xff",
                "Room $0065 must not use a BG1 Lens mode",
            )
            w3_fc_idx = 3 * 0x20 + (0xFC - 0xDF)
            self.assertNotEqual(
                self.default_rom[snes_to_pc(0x5DFC00 + w3_fc_idx)],
                0,
                "Default build must bind OOSG W3 $FC",
            )

        m = self._new()
        lens_active = resolve_sym(self.labels, "Lens_Active")
        lens_mode = resolve_sym(self.labels, "Lens_RoomMode")
        hole_shown = resolve_sym(self.labels, "Lens_HoleShown")
        item_btn = resolve_sym(self.labels, "ItemBindingButton")
        tempest_state = resolve_sym(self.labels, "Tempest_State")
        m.put(resolve_sym(self.labels, "LensOfTruthOwned"), 1)
        m.put(0x7EF36E, 0x10)
        m.put(item_btn, 0)
        m.put(tempest_state, 0)
        for addr, val, w in (
            (0x7E0010, 0x07, 1), (0x7E0011, 0x00, 1), (0x7E001B, 0x01, 1),
            (0x7E00A0, 0x0065, 2), (0x7E003A, 0x00, 1), (0x7E0046, 0x00, 1),
            (0x7E006C, 0x00, 1), (0x7E0458, 0x00, 1), (0x7E001C, 0x17, 1),
            (0x7E001D, 0x00, 1), (0x7E001E, 0x00, 1), (0x7E001F, 0x00, 1),
            (0x7E0096, 0x33, 1), (0x7E0098, 0x00, 1), (0x7E0099, 0x02, 1),
            (0x7E009A, 0x20, 1), (0x7E009B, 0x80, 1), (0x7E00F4, 0x40, 1),
            (0x7E0022, 0x0AE0, 2), (0x7E0020, 0x0CD0, 2),
            (0x7E00E2, 0x0A00, 2), (0x7E00E8, 0x0C00, 2),
            (0x7E0014, 0x00, 1), (0x7E1000, 0x0000, 2),
        ):
            m.put(addr, val) if w == 1 else m.word(addr, val)
        # BG1 buffer under the mouth (27..29, 27..30) is the blank $01EB cover.
        for row in range(4):
            for col in range(3):
                m.word(0x7E4000 + ((27 + row) * 64 + 27 + col) * 2, 0x01EB)

        def stripe(words: list[int]) -> bytes:
            out = bytearray()
            for row in range(4):
                vram = 0x1000 + (27 + row) * 32 + 27
                out += bytes([vram >> 8, vram & 0xFF, 0x00, 0x05])
                for word in words[row * 3 : row * 3 + 3]:
                    out += word.to_bytes(2, "little")
            return bytes(out) + b"\xff"

        mouth = [0x6890, 0x2890, 0x6890, 0x2897, 0x2980, 0x2981, 0x0982, 0x0983, 0x0984, 0x01EB, 0x0985, 0x0986]
        dispatch = resolve_sym(self.labels, "Col21Items_Dispatch")
        tick = resolve_sym(self.labels, "Col21Items_FrameTick")
        m.run(dispatch, a=0x21, p=0x34, db=0x07, max_steps=6000)
        self.assertEqual(m.get(lens_active), 1)
        self.assertEqual(m.get(lens_mode), 0, "Room $0065 keeps Lens mode 0 (BG1 walls stay)")
        self.assertEqual(m.get(0x7E0096), 0x33, "Mode 0 leaves W12SEL alone")

        m.run(tick, p=0x34, db=0x07, max_steps=8000)
        self.assertEqual(m.get(hole_shown), 1, "Lens circle over the mouth must show it")
        self.assertEqual(m.get(0x7E0014), 1)
        self.assertEqual(m.get16(0x7E1000), 40)
        self.assertEqual(bytes(m.get(0x7E1002 + i) for i in range(41)), stripe(mouth))

        m.put(0x7E00F4, 0x40)
        m.run(dispatch, a=0x21, p=0x34, db=0x07, max_steps=6000)
        self.assertEqual(m.get(lens_active), 0)
        self.assertEqual(m.get(0x7E0096), 0x33)
        m.put(0x7E0014, 0)
        m.word(0x7E1000, 0)
        m.run(tick, p=0x34, db=0x07, max_steps=8000)
        self.assertEqual(m.get(hole_shown), 0, "Lens off must put the wall cover back")
        self.assertEqual(bytes(m.get(0x7E1002 + i) for i in range(41)), stripe([0x01EB] * 12))

    def test_11_d3_prison_only_wall_profile(self) -> None:
        """Prison rooms use the prison wall kits from wall_profiles.json (MC 4-tile pass), not castle_beam."""
        import json as _json
        src = _json.loads((ROOT / "Dungeons/Data/wall_profiles/wall_profiles.json").read_text(encoding="utf-8"))
        names = [p["name"] for p in src["profiles"]]
        want = {}
        for group in src["groups"]:
            if group.get("profile", "").startswith("d3_kalyxo"):
                for r in group["rooms"]:
                    want[int(r, 16)] = names.index(group["profile"]) + 1
        tbl_pc = snes_to_pc(resolve_sym(self.labels, "WallSel_RoomProfile"))
        prison = {0x54: "d3_kalyxo_prison", 0x64: "d3_kalyxo_prison_4f", 0x65: "d3_kalyxo_prison_4f"}
        for room, prof in prison.items():
            with self.subTest(room=hex(room)):
                self.assertEqual(want.get(room), names.index(prof) + 1)
        for room, pid in sorted(want.items()):
            with self.subTest(room=hex(room)):
                self.assertEqual(self.rom[tbl_pc + room], pid)

    def test_12_sword_tier_names_and_capture_equip_lock(self) -> None:
        """Meadow Blade = Lv2 naming, and captured Sword=0 / HasBeenCaptured locks BOTH sword slots."""
        story_blade = self._sym("SwordStoryBlade")
        slot_flags = self._sym("SwordSlotFlags")
        armor = self._sym("Armor")
        var_fn = self._sym("SwordSlots_Variant")
        sel_fn = self._sym("SwordSlots_Select")
        name_fn = self._sym("SwordSlots_Name")
        mk_fn = self._sym("SwordSlots_MarkerSlot")

        tile_to_char = {
            0x2550: "A", 0x2551: "B", 0x2552: "C", 0x2553: "D", 0x2554: "E",
            0x2555: "F", 0x2556: "G", 0x2557: "H", 0x2558: "I", 0x255A: "K", 0x255B: "L",
            0x255C: "M", 0x255D: "N", 0x255E: "O", 0x2561: "R", 0x2562: "S",
            0x2563: "T", 0x2564: "U", 0x2566: "W", 0x20F5: "_",
        }

        # 1. SwordSlots_Name: Lv1 Fighter, Lv2-3 Meadow, Lv4 Master; Heavy Broken vs Goronblade
        for x_slot, sb, sf, want in (
            (0x30, 1, 0x80, "FIGHTER_SWORD_"),
            (0x30, 2, 0x80, "MEADOW_BLADE__"),
            (0x30, 3, 0x80, "MEADOW_BLADE__"),
            (0x30, 4, 0x80, "MASTER_SWORD__"),
            (0x32, 2, 0x81, "_BROKEN_BLADE_"),
            (0x32, 2, 0x85, "__GORONBLADE__"),
        ):
            with self.subTest(sword_name=(hex(x_slot), sb, hex(sf))):
                m = self._new()
                m.put(story_blade, sb)
                m.put(slot_flags, sf)
                m.run(name_fn, x=x_slot, p=0x34, db=0x2D)
                got = "".join(tile_to_char[m.get16(0x7E1692 + i * 2)] for i in range(14))
                self.assertEqual(got, want)

        # 2. SwordSlots_Variant blocks BOTH story (24) and heavy (25) when Sword==0, $FF, or captured-unreclaimed
        #    while tunics (26..28) stay unaffected, and unlocks once BladeReclaimed ($29) or Escaped ($AB).
        for label, sw, fl, sb, sf, slot, want in (
            ("unarmed-story-blocked", 0, 0x00, 2, 0x81, 24, 0),
            ("unarmed-heavy-blocked", 0, 0x00, 2, 0x81, 25, 0),
            ("captured-zero-story-blocked", 0, 0x21, 2, 0x83, 24, 0),
            ("captured-zero-heavy-blocked", 0, 0x21, 2, 0x83, 25, 0),
            ("captured-stale-nonzero-story-blocked", 2, 0xA1, 2, 0x81, 24, 0),
            ("captured-stale-nonzero-heavy-blocked", 3, 0xA1, 2, 0x87, 25, 0),
            ("captured-tunic-still-allowed", 0, 0x21, 2, 0x81, 26, 1),
            ("smith-held-story-blocked", 0xFF, 0x00, 2, 0x81, 24, 0),
            ("smith-held-heavy-blocked", 0xFF, 0x00, 2, 0x81, 25, 0),
            ("reclaimed-story-unlocked", 2, 0x29, 2, 0x81, 24, 2),
            ("reclaimed-heavy-unlocked", 2, 0x29, 2, 0x81, 25, 3),
            ("escaped-heavy-unlocked", 3, 0xAB, 2, 0x87, 25, 3),
        ):
            with self.subTest(variant=label):
                m = self._new()
                m.put(SWORD, sw)
                m.put(FLAGS, fl)
                m.put(story_blade, sb)
                m.put(slot_flags, sf)
                m.put(armor, 1)
                m.run(var_fn, a=slot, p=0x34, db=0x2D)
                self.assertEqual(m.cpu.a & 0xFF, want)

        # 3. SwordSlots_Select refuses equip switches while unarmed/smith-held/captured; works when reclaimed
        for label, sw, fl, sb, sf, slot, exp_sw, exp_sf in (
            ("select-blocked-when-captured-0", 0, 0x21, 2, 0x81, 24, 0, 0x81),
            ("select-heavy-blocked-when-captured-0", 0, 0x21, 2, 0x81, 25, 0, 0x81),
            ("select-heavy-blocked-when-stale-captured", 2, 0xA1, 2, 0x85, 25, 2, 0x85),
            ("select-story-blocked-when-unarmed", 0, 0x00, 2, 0x81, 24, 0, 0x81),
            ("select-heavy-allowed-once-reclaimed", 2, 0x29, 2, 0x85, 25, 3, 0x87),
            ("select-story-allowed-once-reclaimed", 3, 0x29, 2, 0x87, 24, 2, 0x85),
        ):
            with self.subTest(select=label):
                m = self._new()
                m.put(SWORD, sw)
                m.put(FLAGS, fl)
                m.put(story_blade, sb)
                m.put(slot_flags, sf)
                m.run(sel_fn, a=slot, p=0x34, db=0x2D)
                self.assertEqual(m.get(SWORD), exp_sw)
                self.assertEqual(m.get(slot_flags), exp_sf)

        # 4. SwordSlots_MarkerSlot must NOT draw orange/grey heavy tiles onto empty frame when captured
        m = self._new()
        heavy_tl = 0x7E1108 + 0x018E
        m.word(heavy_tl, 0x1234)
        m.put(SWORD, 0)
        m.put(FLAGS, 0x21)
        m.put(slot_flags, 0x85)
        m.run(mk_fn, p=0x34, db=0x2D)
        self.assertEqual(m.get16(heavy_tl), 0x1234, "Captured unarmed must not paint heavy blade over empty frame")


if __name__ == "__main__":
    unittest.main()
