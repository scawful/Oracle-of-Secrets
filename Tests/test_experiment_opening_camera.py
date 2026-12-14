#!/usr/bin/env python3
"""Compiled 65816 CPU tests for the Tail Pond opening cutscene camera ($2D/$6D).

Assembles real Core/Cutscene/experiment.asm with Asar and runs Exp_StartLoad,
Exp_LoadStep, and Exp_LoadStagedArea on LakeSnes's 65816 CPU core.

Verifies:
  1. Patched opening sequence ($2D -> $6D -> $2D) frames (2560, 2616) and VRAM
     origin $0180 ($86=$0018, $88=$001B) on both Kalyxo $2D and Abyss $6D even
     when gameplay exit row $12 (room $00E6 -> OW $2D) is moved to (2816, 2584).
  2. Failing-example control: unpatched Exp_LoadStep (direct JSL
     Experiment_OverworldLoad) shifts both $2D and $6D by (+256, -32) to
     (2816, 2584) / VRAM $00A0 when exit row $12 is moved.
  3. Unchanged gameplay control: direct Module08_OverworldLoad ($0283BF) for
     exit row $12 keeps the moved waterfall exit camera (2816, 2584) and player
     (2952, 2664) intact.
  4. Guard and ABI negative controls on Exp_LoadStagedArea (non-Kalyxo Exp_Area,
     non-$00E6 room, non-$2D area, non-step-0 $11, M8/X8 exit, balanced SP).
  5. Base invariance: patched opening keeps (2560, 2616) / $0180 on an unmoved
     exit row $12 base as well.

Bounded 65816 CPU proof only; does not substitute for full ROM build or earned
emulator visual play.
"""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))

from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Fixture  # noqa: E402

EXP_OVERWORLD_LOAD = 0x0283BF
EXP_AREA_ROOM = 0x00E6
EXP_CACHE_ROOM = 0x0124
EXP_KALYXO_AREA = 0x2D
EXP_ABYSS_AREA = 0x6D

EXP_WRAM_BLOCK = 0x7FF324
EXP_WRAM_AREA = 0x7FF32A
EXP_WRAM_PEARL = 0x7FF32E
EXP_WRAM_TRIES = 0x7FF330

# Pre-move B101 exit row $12 (room $00E6 -> OW $2D): original island framing.
ORIGINAL_EXIT_12 = {
    "area": EXP_KALYXO_AREA,
    "scroll_x": 0x0A00,   # 2560
    "scroll_y": 0x0A38,   # 2616
    "player_x": 0x0A78,   # 2680
    "player_y": 0x0A88,   # 2696
    "vram": 0x0180,
    "trigger_x": 0x0A7F,  # 2687
    "trigger_y": 0x0AA7,  # 2727
}

# Saved Dec 11 waterfall cave exit row $12 (cdc3fe9a / 7cd88cce): +256, -32 shift.
MOVED_EXIT_12 = {
    "area": EXP_KALYXO_AREA,
    "scroll_x": 0x0B00,   # 2816
    "scroll_y": 0x0A18,   # 2584
    "player_x": 0x0B88,   # 2952
    "player_y": 0x0A68,   # 2664
    "vram": 0x00A0,
    "trigger_x": 0x0B7F,  # 2943
    "trigger_y": 0x0A87,  # 2695
}


def _derive_vram_indices(vram_origin: int) -> tuple[int, int]:
    """Vanilla LoadCachedEntranceProperties / OOSX_CheckExpandedExit formula."""
    vram_y = ((((vram_origin - 0x0400) & 0xFFFF) & 0x0F80) << 1) >> 8
    vram_x = (((vram_origin - 0x0010) & 0xFFFF) & 0x003E) >> 1
    return vram_x, vram_y


def _parse_wla_symbols(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for m in re.finditer(
        r"(?m)^([0-9a-fA-F]{2}):([0-9a-fA-F]{4})\s+(\S+)$",
        sym_path.read_text(encoding="utf-8"),
    ):
        addr = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
        name = m.group(3)
        labels[name] = addr
        if name.startswith("Oracle_"):
            labels.setdefault(name[len("Oracle_"):], addr)
    return labels


def _run_asar(asm_path: Path, rom_path: Path) -> tuple[bytes, dict[str, int]]:
    proc = subprocess.run(
        [
            "asar",
            "--no-title-check",
            "--fix-checksum=off",
            "--symbols=wla",
            f"-I{ROOT.as_posix()}",
            str(asm_path),
            str(rom_path),
        ],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    if proc.returncode != 0:
        raise AssertionError(f"Asar failed:\n{proc.stdout}\n{proc.stderr}")
    return rom_path.read_bytes(), _parse_wla_symbols(rom_path.with_suffix(".sym"))


def _assemble_experiment_module(
    folder: Path, *, unpatched_control: bool = False
) -> tuple[bytes, dict[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    rom_path = folder / "experiment.sfc"
    rom_path.write_bytes(b"\xFF" * 0x400000)

    if unpatched_control:
        src = (ROOT / "Core" / "Cutscene" / "experiment.asm").read_text(encoding="utf-8")
        if "JSL Exp_LoadStagedArea" not in src:
            raise AssertionError("Expected JSL Exp_LoadStagedArea in Core/Cutscene/experiment.asm")
        unpatched_path = folder / "experiment_unpatched.asm"
        unpatched_path.write_text(
            src.replace("JSL Exp_LoadStagedArea", "JSL Experiment_OverworldLoad", 1),
            encoding="utf-8",
        )
        inc_line = f'incsrc "{unpatched_path.as_posix()}"\n'
    else:
        inc_line = 'incsrc "Core/Cutscene/experiment.asm"\n'

    asm_path = folder / "experiment_harness.asm"
    asm_path.write_text(
        "lorom\n"
        'incsrc "Util/macros.asm"\n'
        'incsrc "Core/ram.asm"\n'
        "namespace Oracle\n"
        "{\n"
        "!ExpDoneMarker = $5A\n"
        "org $00E33A : RTL\n"
        "org $00E583 : RTS\n"
        "org $00E772 : RTS\n"
        "org $00D61C : RTS\n"
        "org $0EC440 : RTL\n"
        "org $3AC2BA\n"
        "Opening_HideHUD:\n"
        "  RTS\n"
        "org $3AC2BD\n"
        + inc_line
        + 'assert pc() <= $3AD000, "experiment.asm crossed Overworld/kalyxo_boat.asm ($3AD000)"\n'
        "org $3AE000\n"
        "Call_Exp_StartLoad:\n"
        "  PHB : PHK : PLB : JSR Exp_StartLoad : PLB : RTL\n"
        "Call_Exp_LoadStep:\n"
        "  PHB : PHK : PLB : JSR Exp_LoadStep : PLB : RTL\n"
        "}\n"
        "namespace off\n",
        encoding="utf-8",
    )
    return _run_asar(asm_path, rom_path)


class ExperimentFixture(Fixture):
    """Full 24-bit WRAM/LoROM 65816 fixture with JSL stub interception."""

    def __init__(self, lib: C.CDLL, rom: bytes, labels: dict[str, int], stubs=None):
        super().__init__(lib, rom, labels)
        self.stubs = dict(stubs or {})
        self.calls: list[tuple[str, int, int, int]] = []

    def read(self, adr: int) -> int:
        offset = self.ram_offset(adr)
        if offset is not None:
            return self.ram[offset]
        if adr & 0x8000:
            pc = ((adr >> 16) & 0x7F) * 0x8000 + (adr & 0x7FFF)
            if pc < len(self.rom):
                return self.rom[pc]
        return 0

    def write(self, adr: int, val: int) -> None:
        offset = self.ram_offset(adr)
        if offset is not None:
            self.ram[offset] = val & 0xFF

    def read_w(self, addr: int) -> int:
        return self.read(addr) | (self.read(addr + 1) << 8)

    def write_w(self, addr: int, val: int) -> None:
        self.write(addr, val & 0xFF)
        self.write(addr + 1, (val >> 8) & 0xFF)

    def call_jsl(
        self,
        target: int,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int = 0,
        m16: bool = False,
        x16: bool = False,
        c: bool = False,
        max_steps: int = 80_000,
    ) -> int:
        cpu = self.cpu
        cpu.a = a & 0xFFFF
        cpu.x = x & (0xFFFF if x16 else 0xFF)
        cpu.y = y & (0xFFFF if x16 else 0xFF)
        cpu.db = db & 0xFF
        cpu.dp = 0
        cpu.mf = not m16
        cpu.xf = not x16
        cpu.c = c
        cpu.d = False
        self.ram[0x1F00] = 0x00
        self.ram[0x1EFF] = 0xFF
        self.ram[0x1EFE] = 0xFE
        cpu.sp = 0x1EFD
        cpu.k = (target >> 16) & 0xFF
        cpu.pc = target & 0xFFFF

        for steps in range(1, max_steps + 1):
            cur = (cpu.k << 16) | cpu.pc
            if cur == 0x00FFFF:
                if cpu.sp != 0x1F00:
                    raise AssertionError(f"Unbalanced stack after JSL ${target:06X}: sp=${cpu.sp:04X}")
                return steps
            if cur in self.stubs:
                name, handler = self.stubs[cur]
                self.calls.append((name, cpu.a, cpu.x, cpu.y))
                handler(self)
                lo = self.ram[cpu.sp + 1]
                hi = self.ram[cpu.sp + 2]
                bk = self.ram[cpu.sp + 3]
                cpu.sp += 3
                ret = ((hi << 8) | lo) + 1
                cpu.k = bk
                cpu.pc = ret & 0xFFFF
                continue
            self.lib.cpu_runOpcode(self.p)
        raise RuntimeError(f"JSL ${target:06X} exceeded {max_steps} steps at ${cpu.k:02X}:{cpu.pc:04X}")


class OverworldLoadModel:
    """Models vanilla Module08_OverworldLoad ($0283BF) steps 0-2 + OOSX exit row $12."""

    def __init__(self, exit12: dict[str, int], *, area_override: int | None = None):
        self.exit12 = dict(exit12)
        self.area_override = area_override
        self.builds: list[dict[str, int]] = []

    def __call__(self, fx: ExperimentFixture) -> None:
        assert fx.cpu.db == 0, f"Module08_OverworldLoad expects DB=$00, got ${fx.cpu.db:02X}"
        assert fx.read(0x10) == 0x08, f"Expected module $08, got ${fx.read(0x10):02X}"
        step = fx.read(0x11)
        if step == 0:
            room = fx.read_w(0xA0)
            if room == EXP_AREA_ROOM:
                row = self.exit12
                area = row["area"] if self.area_override is None else self.area_override
                vram = row["vram"]
                vram_x, vram_y = _derive_vram_indices(vram)
                fx.write_w(0x8A, area)
                fx.write_w(0x040A, area)
                for addr in (0xE6, 0xE8, 0x0122, 0x0124):
                    fx.write_w(addr, row["scroll_y"])
                for addr in (0xE0, 0xE2, 0x011E, 0x0120):
                    fx.write_w(addr, row["scroll_x"])
                fx.write_w(0x20, row["player_y"])
                fx.write_w(0x7E0FC4, row["player_y"])
                fx.write_w(0x22, row["player_x"])
                fx.write_w(0x7E0FC2, row["player_x"])
                fx.write_w(0x84, vram)
                fx.write_w(0x88, vram_y)
                fx.write_w(0x86, vram_x)
                fx.write_w(0x0618, row["trigger_y"])
                fx.write_w(0x061A, (row["trigger_y"] - 2) & 0xFFFF)
                fx.write_w(0x061C, row["trigger_x"])
                fx.write_w(0x061E, (row["trigger_x"] - 2) & 0xFFFF)
            elif room == EXP_CACHE_ROOM:
                # Mirror vanilla LoadCachedEntranceProperties ($02:E5D4).
                fx.write_w(0x040A, fx.read_w(0x7EC140))
                scroll_y = fx.read_w(0x7EC144)
                scroll_x = fx.read_w(0x7EC146)
                player_y = fx.read_w(0x7EC148)
                player_x = fx.read_w(0x7EC14A)
                area = fx.read_w(0x7EC14C)
                vram = fx.read_w(0x7EC14E)
                trig_y = fx.read_w(0x7EC150)
                trig_x = fx.read_w(0x7EC152)
                vram_x, vram_y = _derive_vram_indices(vram)
                fx.write_w(0x8A, area)
                for addr in (0xE6, 0xE8, 0x0122, 0x0124):
                    fx.write_w(addr, scroll_y)
                for addr in (0xE0, 0xE2, 0x011E, 0x0120):
                    fx.write_w(addr, scroll_x)
                fx.write_w(0x20, player_y)
                fx.write_w(0x7E0FC4, player_y)
                fx.write_w(0x22, player_x)
                fx.write_w(0x7E0FC2, player_x)
                fx.write_w(0x84, vram)
                fx.write_w(0x88, vram_y)
                fx.write_w(0x86, vram_x)
                fx.write_w(0x0618, trig_y)
                fx.write_w(0x061A, (trig_y - 2) & 0xFFFF)
                fx.write_w(0x061C, trig_x)
                fx.write_w(0x061E, (trig_x - 2) & 0xFFFF)
            else:
                raise AssertionError(f"Unexpected room $A0=${room:04X} in step 0")
            fx.write(0x11, 1)
        elif step == 1:
            # Mirror Overworld_LoadSubscreenAndSilenceSFX1 ($02:AF19).
            fx.write(0x012D, 0x05)
            fx.write_w(0x7EC213, fx.read_w(0x8A))
            fx.write_w(0x7EC215, fx.read_w(0x84))
            fx.write_w(0x7EC217, fx.read_w(0x88))
            fx.write_w(0x7EC219, fx.read_w(0x86))
            fx.write(0x11, 2)
        elif step == 2:
            # Mirror Module08_02_LoadAndAdvance ($02:F6B0).
            self.builds.append(
                {
                    "area": fx.read(0x8A),
                    "world": fx.read(0x7EF3CA),
                    "scroll_x": fx.read_w(0xE2),
                    "scroll_y": fx.read_w(0xE8),
                    "vram": fx.read_w(0x84),
                    "vram_x": fx.read_w(0x86),
                    "vram_y": fx.read_w(0x88),
                    "snap_area": fx.read_w(0x7EC213),
                    "snap_vram": fx.read_w(0x7EC215),
                    "snap_vram_y": fx.read_w(0x7EC217),
                    "snap_vram_x": fx.read_w(0x7EC219),
                }
            )
            fx.write(0x13, 0)
            fx.write(0x10, 0x10)
            fx.write(0x11, 0)
        else:
            raise AssertionError(f"Unexpected Module08 step $11=${step:02X}")
        fx.cpu.mf = True
        fx.cpu.xf = True


def _snapshot_camera(fx: ExperimentFixture) -> dict[str, int]:
    return {
        "area": fx.read(0x8A),
        "world": fx.read(0x7EF3CA),
        "scroll_x": fx.read_w(0xE2),
        "scroll_y": fx.read_w(0xE8),
        "bg2_x": fx.read_w(0x011E),
        "bg2_y": fx.read_w(0x0122),
        "bg2_x_shadow": fx.read_w(0x0120),
        "bg2_y_shadow": fx.read_w(0x0124),
        "player_x": fx.read_w(0x22),
        "player_y": fx.read_w(0x20),
        "cache_x": fx.read_w(0x7E0FC2),
        "cache_y": fx.read_w(0x7E0FC4),
        "vram": fx.read_w(0x84),
        "vram_x": fx.read_w(0x86),
        "vram_y": fx.read_w(0x88),
        "trig_y": fx.read_w(0x0618),
        "trig_y2": fx.read_w(0x061A),
        "trig_x": fx.read_w(0x061C),
        "trig_x2": fx.read_w(0x061E),
    }


def _run_staged_area_load(
    fx: ExperimentFixture, labels: dict[str, int], area_flag: int
) -> tuple[dict[str, int], dict[str, int], dict[str, int]]:
    fx.call_jsl(labels["Call_Exp_StartLoad"], a=area_flag)
    fx.write(EXP_WRAM_BLOCK, 7)  # Exp_Step.area sets Exp_Block = 7
    fx.call_jsl(labels["Call_Exp_LoadStep"])
    step0 = _snapshot_camera(fx)
    fx.call_jsl(labels["Call_Exp_LoadStep"])
    step1 = {
        "snap_area": fx.read_w(0x7EC213),
        "snap_vram": fx.read_w(0x7EC215),
        "snap_vram_y": fx.read_w(0x7EC217),
        "snap_vram_x": fx.read_w(0x7EC219),
    }
    fx.call_jsl(labels["Call_Exp_LoadStep"])
    settled = _snapshot_camera(fx)
    return step0, step1, settled


class ExperimentOpeningCameraTests(unittest.TestCase):
    _temp_dir: tempfile.TemporaryDirectory[str]
    _lib: C.CDLL
    _patched_rom: bytes
    _patched_labels: dict[str, int]
    _unpatched_rom: bytes
    _unpatched_labels: dict[str, int]

    @classmethod
    def setUpClass(cls) -> None:
        cls._temp_dir = tempfile.TemporaryDirectory(prefix="oos-exp-camera-")
        base = Path(cls._temp_dir.name)
        lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu)
        assert lib is not None
        cls._lib = lib
        cls._patched_rom, cls._patched_labels = _assemble_experiment_module(base / "patched")
        cls._unpatched_rom, cls._unpatched_labels = _assemble_experiment_module(
            base / "unpatched", unpatched_control=True
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._temp_dir.cleanup()

    def test_patched_opening_frames_tail_pond_in_both_worlds_with_moved_exit12(self) -> None:
        model = OverworldLoadModel(MOVED_EXIT_12)
        fx = ExperimentFixture(
            self._lib,
            self._patched_rom,
            self._patched_labels,
            stubs={EXP_OVERWORLD_LOAD: ("Experiment_OverworldLoad", model)},
        )
        try:
            # Shot 1: Kalyxo $2D, Shot 2: Abyss $6D, Shot 3: return to Kalyxo $2D.
            expected_shots = (
                (0, EXP_KALYXO_AREA, 0x00),
                (1, EXP_ABYSS_AREA, 0x40),
                (0, EXP_KALYXO_AREA, 0x00),
            )
            for shot_idx, (area_flag, expected_area, expected_world) in enumerate(expected_shots):
                step0, step1, settled = _run_staged_area_load(fx, self._patched_labels, area_flag)
                self.assertEqual(step0["area"], expected_area, f"shot {shot_idx}")
                self.assertEqual(step0["world"], expected_world, f"shot {shot_idx}")
                self.assertEqual((step0["scroll_x"], step0["scroll_y"]), (2560, 2616), f"shot {shot_idx}")
                self.assertEqual((step0["bg2_x"], step0["bg2_y"]), (2560, 2616), f"shot {shot_idx}")
                self.assertEqual((step0["bg2_x_shadow"], step0["bg2_y_shadow"]), (2560, 2616), f"shot {shot_idx}")
                self.assertEqual((step0["player_x"], step0["player_y"]), (2680, 2696), f"shot {shot_idx}")
                self.assertEqual((step0["cache_x"], step0["cache_y"]), (2680, 2696), f"shot {shot_idx}")
                self.assertEqual(
                    (step0["vram"], step0["vram_x"], step0["vram_y"]),
                    (0x0180, 0x0018, 0x001B),
                    f"shot {shot_idx}",
                )
                self.assertEqual(
                    (step0["trig_y"], step0["trig_y2"], step0["trig_x"], step0["trig_x2"]),
                    (0x0AA7, 0x0AA5, 0x0A7F, 0x0A7D),
                    f"shot {shot_idx}",
                )
                self.assertEqual(
                    step1,
                    {
                        "snap_area": expected_area,
                        "snap_vram": 0x0180,
                        "snap_vram_y": 0x001B,
                        "snap_vram_x": 0x0018,
                    },
                    f"shot {shot_idx}",
                )
                self.assertEqual((settled["bg2_x"], settled["bg2_y"]), (2560, 2616), f"shot {shot_idx}")
                self.assertEqual(settled["player_y"], 2776, f"shot {shot_idx} text box anchor $20")
                self.assertEqual(fx.read(EXP_WRAM_BLOCK), 0, f"shot {shot_idx}")
                self.assertEqual(fx.read(0x10), 0x0D, f"shot {shot_idx}")
            self.assertEqual(fx.read(0x7EF357), 0, "Borrowed Moon Pearl must be restored after Abyss")
            self.assertEqual(fx.read(EXP_WRAM_PEARL), 0)
            self.assertEqual(len(model.builds), 3)
            for build, (_, expected_area, expected_world) in zip(model.builds, expected_shots):
                self.assertEqual(build["area"], expected_area)
                self.assertEqual(build["world"], expected_world)
                self.assertEqual((build["scroll_x"], build["scroll_y"]), (2560, 2616))
                self.assertEqual((build["vram"], build["vram_x"], build["vram_y"]), (0x0180, 0x0018, 0x001B))
        finally:
            fx.close()

    def test_unpatched_failing_example_shifts_both_worlds_with_moved_exit12(self) -> None:
        model = OverworldLoadModel(MOVED_EXIT_12)
        fx = ExperimentFixture(
            self._lib,
            self._unpatched_rom,
            self._unpatched_labels,
            stubs={EXP_OVERWORLD_LOAD: ("Experiment_OverworldLoad", model)},
        )
        try:
            # Without Exp_LoadStagedArea, both Kalyxo $2D and Abyss $6D inherit
            # the moved waterfall exit camera (+256, -32) and VRAM origin $00A0.
            kalyxo_step0, kalyxo_step1, kalyxo_settled = _run_staged_area_load(
                fx, self._unpatched_labels, 0
            )
            abyss_step0, abyss_step1, abyss_settled = _run_staged_area_load(
                fx, self._unpatched_labels, 1
            )
            for label, s0, s1, fin, expected_area in (
                ("Kalyxo $2D", kalyxo_step0, kalyxo_step1, kalyxo_settled, EXP_KALYXO_AREA),
                ("Abyss $6D", abyss_step0, abyss_step1, abyss_settled, EXP_ABYSS_AREA),
            ):
                self.assertEqual(s0["area"], expected_area, label)
                self.assertEqual((s0["scroll_x"], s0["scroll_y"]), (2816, 2584), label)
                self.assertEqual((s0["vram"], s0["vram_x"], s0["vram_y"]), (0x00A0, 0x0008, 0x0019), label)
                self.assertEqual(s1["snap_vram"], 0x00A0, label)
                self.assertEqual((fin["bg2_x"], fin["bg2_y"]), (2816, 2584), label)
        finally:
            fx.close()

    def test_gameplay_exit12_control_preserves_moved_waterfall_camera(self) -> None:
        model = OverworldLoadModel(MOVED_EXIT_12)
        fx = ExperimentFixture(
            self._lib,
            self._patched_rom,
            self._patched_labels,
            stubs={EXP_OVERWORLD_LOAD: ("Experiment_OverworldLoad", model)},
        )
        try:
            # Ordinary gameplay exit row $12 calls Module08_OverworldLoad directly.
            fx.write(0x10, 0x08)
            fx.write(0x11, 0x00)
            fx.write_w(0xA0, EXP_AREA_ROOM)
            fx.call_jsl(EXP_OVERWORLD_LOAD, db=0x00)
            step0 = _snapshot_camera(fx)
            self.assertEqual(step0["area"], EXP_KALYXO_AREA)
            self.assertEqual((step0["scroll_x"], step0["scroll_y"]), (2816, 2584))
            self.assertEqual((step0["player_x"], step0["player_y"]), (2952, 2664))
            self.assertEqual((step0["vram"], step0["vram_x"], step0["vram_y"]), (0x00A0, 0x0008, 0x0019))
            self.assertEqual((step0["trig_y"], step0["trig_x"]), (0x0A87, 0x0B7F))
            fx.call_jsl(EXP_OVERWORLD_LOAD, db=0x00)
            fx.call_jsl(EXP_OVERWORLD_LOAD, db=0x00)
            self.assertEqual(len(model.builds), 1)
            self.assertEqual((model.builds[0]["scroll_x"], model.builds[0]["scroll_y"]), (2816, 2584))
            self.assertEqual(model.builds[0]["vram"], 0x00A0)
        finally:
            fx.close()

    def test_load_staged_area_guards_non_kalyxo_and_non_step0_and_abi(self) -> None:
        target = self._patched_labels["Exp_LoadStagedArea"]

        # 1. Exp_Area == 1 (Abyss): must not override moved exit registers.
        fx = ExperimentFixture(
            self._lib,
            self._patched_rom,
            self._patched_labels,
            stubs={EXP_OVERWORLD_LOAD: ("Experiment_OverworldLoad", OverworldLoadModel(MOVED_EXIT_12))},
        )
        try:
            fx.write(0x10, 0x08)
            fx.write(0x11, 0x00)
            fx.write_w(0xA0, EXP_AREA_ROOM)
            fx.write(EXP_WRAM_AREA, 1)
            fx.call_jsl(target, db=0x00)
            self.assertTrue(fx.cpu.mf and fx.cpu.xf)
            self.assertEqual((fx.read_w(0xE2), fx.read_w(0xE8), fx.read_w(0x84)), (2816, 2584, 0x00A0))

            # 2. Room $A0 != $00E6 ($0124 cache room with $8A=$2D): exercises .restore M8 exit.
            fx.write(0x10, 0x08)
            fx.write(0x11, 0x00)
            fx.write_w(0xA0, EXP_CACHE_ROOM)
            fx.write(EXP_WRAM_AREA, 0)
            fx.write_w(0x7EC144, 2584)
            fx.write_w(0x7EC146, 2816)
            fx.write_w(0x7EC14C, EXP_KALYXO_AREA)
            fx.write_w(0x7EC14E, 0x00A0)
            fx.call_jsl(target, db=0x00)
            self.assertTrue(fx.cpu.mf and fx.cpu.xf)
            self.assertEqual((fx.read_w(0xE2), fx.read_w(0xE8), fx.read_w(0x84)), (2816, 2584, 0x00A0))

            # 3. Step 1 ($11 transitions 1 -> 2): must not touch scroll/VRAM sentinels.
            fx.write(0x10, 0x08)
            fx.write(0x11, 0x01)
            fx.write_w(0xA0, EXP_AREA_ROOM)
            fx.write(EXP_WRAM_AREA, 0)
            fx.write_w(0x8A, EXP_KALYXO_AREA)
            fx.write_w(0xE2, 2816)
            fx.write_w(0xE8, 2584)
            fx.write_w(0x84, 0x00A0)
            fx.call_jsl(target, db=0x00)
            self.assertTrue(fx.cpu.mf and fx.cpu.xf)
            self.assertEqual((fx.read_w(0xE2), fx.read_w(0xE8), fx.read_w(0x84)), (2816, 2584, 0x00A0))
        finally:
            fx.close()

        # 4. Step 0 returns area $8A != $2D ($6D): must not override.
        fx2 = ExperimentFixture(
            self._lib,
            self._patched_rom,
            self._patched_labels,
            stubs={
                EXP_OVERWORLD_LOAD: (
                    "Experiment_OverworldLoad",
                    OverworldLoadModel(MOVED_EXIT_12, area_override=EXP_ABYSS_AREA),
                )
            },
        )
        try:
            fx2.write(0x10, 0x08)
            fx2.write(0x11, 0x00)
            fx2.write_w(0xA0, EXP_AREA_ROOM)
            fx2.write(EXP_WRAM_AREA, 0)
            fx2.call_jsl(target, db=0x00)
            self.assertTrue(fx2.cpu.mf and fx2.cpu.xf)
            self.assertEqual((fx2.read_w(0xE2), fx2.read_w(0xE8), fx2.read_w(0x84)), (2816, 2584, 0x00A0))
        finally:
            fx2.close()

    def test_patched_opening_invariant_on_unmoved_exit12_base(self) -> None:
        model = OverworldLoadModel(ORIGINAL_EXIT_12)
        fx = ExperimentFixture(
            self._lib,
            self._patched_rom,
            self._patched_labels,
            stubs={EXP_OVERWORLD_LOAD: ("Experiment_OverworldLoad", model)},
        )
        try:
            for area_flag, expected_area in ((0, EXP_KALYXO_AREA), (1, EXP_ABYSS_AREA)):
                step0, step1, settled = _run_staged_area_load(fx, self._patched_labels, area_flag)
                self.assertEqual(step0["area"], expected_area)
                self.assertEqual((step0["scroll_x"], step0["scroll_y"]), (2560, 2616))
                self.assertEqual((step0["vram"], step0["vram_x"], step0["vram_y"]), (0x0180, 0x0018, 0x001B))
                self.assertEqual(step1["snap_vram"], 0x0180)
                self.assertEqual((settled["bg2_x"], settled["bg2_y"]), (2560, 2616))
        finally:
            fx.close()


class CompiledRomOpeningCameraTests(unittest.TestCase):
    """Same sequence on a project-built cartridge (real Module08 and exit table).

    Needs OOS_TEST_ROM and OOS_TEST_SYM from one Build. Failing example: a
    master cartridge whose exit row $12 is the saved waterfall cave frames
    both opening worlds at (2816, 2584). Control: ordinary Module08 for room
    $00E6 keeps that saved gameplay exit.
    """

    @classmethod
    def setUpClass(cls) -> None:
        import os

        rom = os.environ.get("OOS_TEST_ROM", "").strip()
        sym = os.environ.get("OOS_TEST_SYM", "").strip()
        if not (rom and sym and Path(rom).is_file() and Path(sym).is_file()):
            raise unittest.SkipTest("OOS_TEST_ROM and OOS_TEST_SYM not set")
        from test_post_b1_progression_and_fixes import (
            FullRomCpu,
            get_lakesnes_lib,
            parse_wla_symbols,
        )

        lib = get_lakesnes_lib()
        if lib is None:
            raise unittest.SkipTest("LakeSnes unavailable")
        cls._lib = lib
        cls._rom = Path(rom).read_bytes()
        cls._labels = parse_wla_symbols(Path(sym))
        cls._cpu_cls = FullRomCpu

    def _word(self, m, addr: int) -> int:
        return m.ram[addr] | (m.ram[addr + 1] << 8)

    def _run(self, m, target, *, a: int = 0, outer: bool = False) -> None:
        m.call(target, a=a, db=0 if outer else 0x3A, long_call=outer, limit=2_000_000)
        self.assertEqual(m.cpu.sp, 0x01FF)
        self.assertEqual(m.bad_writes, [])
        self.assertEqual(m.stub_hits, [])

    def test_opening_frames_pond_in_both_worlds(self) -> None:
        m = self._cpu_cls(self._lib, self._rom, self._labels)
        try:
            m.clear_ram()
            for shot, (area_flag, area) in enumerate(((0, 0x2D), (1, 0x6D), (0, 0x2D))):
                m.put(0x10, 0x0D)
                self._run(m, "Exp_StartLoad", a=area_flag)
                for want_sub in (1, 2, 0):
                    self._run(m, "Exp_LoadStep")
                    self.assertEqual(m.get(0x11), want_sub, f"shot {shot}")
                    self.assertEqual(m.get(0x8A), area, f"shot {shot}")
                    self.assertEqual(
                        (self._word(m, 0xE2), self._word(m, 0xE8), self._word(m, 0x011E),
                         self._word(m, 0x0122)),
                        (2560, 2616, 2560, 2616), f"shot {shot} sub {want_sub}")
                    self.assertEqual(
                        (self._word(m, 0x84), self._word(m, 0x86), self._word(m, 0x88)),
                        (0x0180, 0x0018, 0x001B), f"shot {shot} sub {want_sub}")
                self.assertEqual(self._word(m, 0x20), 2776, f"shot {shot} text Y")
        finally:
            m.close()

    def test_gameplay_exit12_keeps_saved_waterfall_camera(self) -> None:
        m = self._cpu_cls(self._lib, self._rom, self._labels)
        try:
            m.clear_ram()
            m.put(0x10, 0x08)
            m.word(0xA0, EXP_AREA_ROOM)
            self._run(m, EXP_OVERWORLD_LOAD, outer=True)
            self.assertEqual((m.get(0x11), m.get(0x8A)), (1, 0x2D))
            self.assertEqual(
                (self._word(m, 0xE2), self._word(m, 0xE8), self._word(m, 0x22),
                 self._word(m, 0x20), self._word(m, 0x84)),
                (2816, 2584, 2952, 2664, 0x00A0))
        finally:
            m.close()


if __name__ == "__main__":
    unittest.main()
