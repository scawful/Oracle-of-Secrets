#!/usr/bin/env python3
"""LakeSNES 65816 regression tests for TimeSystem & Sprite_LoadGfxProperties VRAM stability.

Assembles the real repository routines directly from:
  - Overworld/time_system.asm            (TimeSystem_CheckCanRun)
  - Items/ocarina.asm                    (TimeSystem_GfxGate)
  - Overworld/ZSCustomOverworld.asm      (Sprite_LoadGfxProperties_Interupt)
  - Sprites/Objects/minecart_4bpp.asm    (Minecart_CleanupOnRoomOrAreaChange)

Verifies:
  1. NPC/sign dialogue ($10=$0E, $11=$02) keeps TimeState.GfxLastMode=$09 and returns C=1,
     so closing dialogue back to $10=$09, $11=$00 does NOT trigger $00FC62 and does NOT
     clear WaywardNpc_VramState / Cucco_VramState / Cat_VramState.
  2. Menu/world-map ($10=$0E, $11=$07) DOES write TimeState.GfxLastMode=$0E and returns C=0,
     so returning to $10=$09, $11=$00 triggers $00FC62 and resets dynamic VRAM caches.
  3. Sprite_LoadGfxProperties_Interupt preserves live WaywardNpc_VramState / Cucco_VramState /
     Cat_VramState on an in-place OW refresh ($10=$09, $11=$00, GfxLastMode=$09,
     $8A==GfxLastArea), and DOES reset them to 0 on house exit (GfxLastMode=$07),
     area scroll ($8A != GfxLastArea), or active transition ($11 != 0).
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

# TimeState struct ($7EE000, Core/structs.asm)
TIMESTATE_HOURS = 0x7EE000
TIMESTATE_MINUTES = 0x7EE001
TIMESTATE_SPEED = 0x7EE002
TIMESTATE_GFX_LAST_AREA = 0x7EE003
TIMESTATE_GFX_LAST_MODE = 0x7EE004
TIMESTATE_GFX_LAST_PHASE = 0x7EE005
TIMESTATE_GFX_LAST_TINT = 0x7EE006
TIMESTATE_GFX_DIRTY = 0x7EE007


def find_asar() -> str | None:
    return shutil.which("z3asm") or shutil.which("asar")


def parse_sym(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m and ":" not in m.group(3):
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


def lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def extract_brace_routine(rel_path: str, label: str) -> str:
    """Extract an exact Asar `{ ... }` routine block from a repository ASM file."""
    lines = (ROOT / rel_path).read_text(encoding="utf-8").splitlines()
    start = None
    for i, ln in enumerate(lines):
        if ln.strip() == f"{label}:":
            start = i
            break
    if start is None:
        raise AssertionError(f"Label {label!r} not found in {rel_path}")
    out: list[str] = []
    depth = 0
    seen_open = False
    for ln in lines[start:]:
        out.append(ln)
        code = ln.split(";", 1)[0]
        depth += code.count("{") - code.count("}")
        if "{" in code:
            seen_open = True
        if seen_open and depth == 0:
            return "\n".join(out) + "\n"
    raise AssertionError(f"Unclosed routine block for {label!r} in {rel_path}")


def build_harness_rom() -> tuple[bytes, dict[str, int]]:
    asar = find_asar()
    if not asar:
        raise AssertionError("z3asm or asar binary required")

    check_can_run_asm = extract_brace_routine("Overworld/time_system.asm", "TimeSystem_CheckCanRun")
    gfx_gate_asm = extract_brace_routine("Items/ocarina.asm", "TimeSystem_GfxGate")
    load_gfx_interupt_asm = extract_brace_routine(
        "Overworld/ZSCustomOverworld.asm", "Sprite_LoadGfxProperties_Interupt"
    )
    minecart_cleanup_asm = extract_brace_routine(
        "Sprites/Objects/minecart_4bpp.asm", "Minecart_CleanupOnRoomOrAreaChange"
    )

    asm_source = f"""
lorom
incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
!DISABLE_SPRITES = 0
!SPECIAL_OVERWORLD_NATIVE = 0
!NMI_ARBITER_DEFINED = 1
incsrc "Core/structs.asm"
incsrc "Core/ram.asm"

namespace Oracle
  incsrc "Core/sram.asm"
  incsrc "Core/symbols.asm"
namespace off

; ZSCustomOverworld equates used by Sprite_LoadGfxProperties_Interupt
ExpandedSpritePalArray                   = $7EFDC0
Pool_LoadSpecialOverworld_palette_prop_b = $02E701

; Harness-intercepted JSL stubs (Bank $3F)
Oracle_CheckIfNight            = $3FFE00
Oracle_Slot1_InvalidateAll     = $3FFE10
Oracle_Kydrog4bpp_RestorePalette = $3FFE20
Test_RecordFc62Call            = $3FFE30

; Bank $00 Sprite_LoadGraphicsProperties ($00FC62) matching vanilla entry + ZSOW hook
org $00FC62
Sprite_LoadGraphicsProperties:
  PHB : PHK : PLB
  REP #$30
  JSL Test_RecordFc62Call
  JSL Sprite_LoadGfxProperties_Interupt|$800000
  PLB
  RTL

; Bank $2B: TimeSystem_GfxGate (real routine from Items/ocarina.asm)
org $2B8000
namespace Oracle
{gfx_gate_asm}
namespace off

; Bank $34: TimeSystem_CheckCanRun (real routine from Overworld/time_system.asm)
org $348000
namespace Oracle
Test_TimeSystem_CheckCanRun_Long:
  JSR TimeSystem_CheckCanRun
  RTL

{check_can_run_asm}
namespace off

; Bank $38: Sprite_LoadGfxProperties_Interupt (real routine from Overworld/ZSCustomOverworld.asm)
org $388000
{load_gfx_interupt_asm}

; Bank $74: Minecart_CleanupOnRoomOrAreaChange (real routine from Sprites/Objects/minecart_4bpp.asm)
org $748000
namespace Oracle
{minecart_cleanup_asm}
namespace off
"""
    with tempfile.TemporaryDirectory(prefix="oos-time-vram-stability-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(asm_source, encoding="utf-8")
        buf = bytearray(0x400000)
        rom.write_bytes(buf)
        cmd = [asar]
        if Path(asar).name != "z3asm":
            cmd.append("--no-title-check")
        cmd.extend([f"-I{ROOT}", "--symbols=wla", f"--symbols-path={sym}", str(src), str(rom)])
        res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, errors="replace")
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom.read_bytes(), parse_sym(sym)


class Harness:
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, object] = {}
        self.night_phase = 1
        self.fc62_calls = 0
        self.slot1_invalidate_calls = 0
        self.kydrog_restore_calls = 0
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        self._install_stubs()

    def addr(self, name: str) -> int:
        if name in self.labels:
            return self.labels[name]
        return self.labels[f"Oracle_{name}"]

    @staticmethod
    def ram_offset(addr: int) -> int | None:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, addr: int) -> int:
        if (addr & 0x7FFFFF) in self.stubs:
            return 0x6B  # RTL
        off = self.ram_offset(addr)
        if off is not None:
            return self.ram[off]
        if addr & 0x8000:
            pc = lorom_pc(addr)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, addr: int, val: int) -> None:
        val &= 0xFF
        off = self.ram_offset(addr)
        if off is not None:
            self.ram[off] = val

    def get(self, addr: int) -> int:
        return self.read(addr)

    def put(self, addr: int, val: int) -> None:
        self.write(addr, val)

    def _install_stubs(self) -> None:
        def stub_check_if_night(h: "Harness") -> None:
            h.cpu.a = (h.cpu.a & 0xFF00) | (h.night_phase & 0xFF)
            h.cpu.mf = True
            h.cpu.xf = True

        def stub_slot1_invalidate(h: "Harness") -> None:
            h.slot1_invalidate_calls += 1

        def stub_kydrog_restore(h: "Harness") -> None:
            h.kydrog_restore_calls += 1

        def stub_record_fc62(h: "Harness") -> None:
            h.fc62_calls += 1

        for target, fn in (
            (self.addr("Oracle_CheckIfNight"), stub_check_if_night),
            (self.addr("Oracle_Slot1_InvalidateAll"), stub_slot1_invalidate),
            (self.addr("Oracle_Kydrog4bpp_RestorePalette"), stub_kydrog_restore),
            (self.addr("Test_RecordFc62Call"), stub_record_fc62),
        ):
            self.stubs[target & 0x7FFFFF] = fn

    def call_jsl(
        self,
        target: int,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        mf: bool = True,
        xf: bool = True,
        dbr: int = 0x00,
        limit: int = 20000,
    ) -> None:
        c = self.cpu
        c.a, c.x, c.y = a & 0xFFFF, x & 0xFFFF, y & 0xFFFF
        c.sp = 0x01F0
        c.dp = 0x0000
        c.db = dbr & 0xFF
        c.mf, c.xf, c.e, c.d, c.c = mf, xf, False, False, False
        c.k = (target >> 16) & 0xFF
        c.pc = target & 0xFFFF
        sentinel = 0x3F7000
        # Push 24-bit return address (sentinel - 1) for RTL
        self.put(c.sp, (sentinel >> 16) & 0xFF)
        c.sp -= 1
        self.put(c.sp, ((sentinel - 1) >> 8) & 0xFF)
        c.sp -= 1
        self.put(c.sp, (sentinel - 1) & 0xFF)
        c.sp -= 1

        for _ in range(limit):
            cur = ((c.k << 16) | c.pc) & 0x7FFFFF
            if cur == sentinel:
                if c.sp != 0x01F0:
                    raise AssertionError(f"Stack drift at 0x{target:06X}: sp=0x{c.sp:04X}")
                return
            fn = self.stubs.get(cur)
            if fn is not None:
                fn(self)
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Timeout calling 0x{target:06X} (stuck at 0x{c.k:02X}:{c.pc:04X})")


class TimeSystemVramStabilityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels = build_harness_rom()
        cls.lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=True)
        if cls.lib is None:
            raise unittest.SkipTest("lakesnes CPU library not found")

    def _new_ow_steady_harness(
        self,
        *,
        area: int = 0x23,
        phase: int = 1,
        vram_state: int = 0x01,
    ) -> Harness:
        h = Harness(self.lib, self.rom, self.labels)
        h.night_phase = phase
        h.put(0x10, 0x09)
        h.put(0x11, 0x00)
        h.put(0x8A, area)
        h.put(TIMESTATE_GFX_LAST_AREA, area)
        h.put(TIMESTATE_GFX_LAST_MODE, 0x09)
        h.put(TIMESTATE_GFX_LAST_PHASE, phase)
        h.put(TIMESTATE_GFX_LAST_TINT, 0x00)
        h.put(TIMESTATE_GFX_DIRTY, 0x00)
        h.put(h.addr("SongTintTimer"), 0x00)
        h.put(h.addr("SongTintColor"), 0x00)
        self._seed_live_vram_states(h, vram_state)
        return h

    def _seed_live_vram_states(self, h: Harness, val: int = 0x01) -> None:
        h.put(h.addr("WaywardNpc_VramState"), val)
        h.put(h.addr("Cucco_VramState"), val)
        h.put(h.addr("Cat_VramState"), val)
        h.put(h.addr("Minecart_VramState"), val)

    def _vram_states(self, h: Harness) -> tuple[int, int, int]:
        return (
            h.get(h.addr("WaywardNpc_VramState")),
            h.get(h.addr("Cucco_VramState")),
            h.get(h.addr("Cat_VramState")),
        )

    def test_01_npc_sign_dialogue_keeps_gfx_last_mode_and_avoids_reload(self) -> None:
        """NPC/sign dialogue ($10=$0E, $11=$02) preserves GfxLastMode=$09, returns C=1,
        and closing dialogue back to OW ($10=$09, $11=$00) never calls $00FC62 or wipes VRAM caches."""
        h = self._new_ow_steady_harness(area=0x23, phase=1, vram_state=0x01)
        check_can_run = h.addr("Test_TimeSystem_CheckCanRun_Long")

        # Baseline steady OW frame: no reload
        h.call_jsl(check_can_run, mf=True, xf=True, dbr=0x34)
        self.assertTrue(h.cpu.c)
        self.assertEqual(h.fc62_calls, 0)
        self.assertEqual(self._vram_states(h), (0x01, 0x01, 0x01))

        # Open NPC / sign dialogue ($10=$0E, $11=$02) for several frames
        h.put(0x10, 0x0E)
        h.put(0x11, 0x02)
        for _ in range(5):
            h.call_jsl(check_can_run, mf=True, xf=True, dbr=0x34)
            self.assertTrue(h.cpu.c, "NPC/sign dialogue ($10=$0E, $11=$02) must return C=1")
            self.assertEqual(
                h.get(TIMESTATE_GFX_LAST_MODE),
                0x09,
                "NPC/sign dialogue must keep TimeState.GfxLastMode=$09",
            )
            self.assertEqual(h.fc62_calls, 0)
            self.assertEqual(self._vram_states(h), (0x01, 0x01, 0x01))

        # Close dialogue back to OW ($10=$09, $11=$00)
        h.put(0x10, 0x09)
        h.put(0x11, 0x00)
        h.call_jsl(check_can_run, mf=True, xf=True, dbr=0x34)
        self.assertTrue(h.cpu.c)
        self.assertEqual(
            h.fc62_calls,
            0,
            "Closing NPC/sign dialogue back to OW must NOT trigger $00FC62",
        )
        self.assertEqual(
            self._vram_states(h),
            (0x01, 0x01, 0x01),
            "Closing NPC/sign dialogue must NOT clear WaywardNpc/Cucco/Cat VRAM states",
        )
        self.assertEqual(h.slot1_invalidate_calls, 0)

    def test_02_menu_and_world_map_record_gfx_last_mode_0e_and_return_c0(self) -> None:
        """Menu/world-map ($10=$0E, $11=$07 and other non-$02 submodules) writes GfxLastMode=$0E,
        returns C=0, and triggers $00FC62 + cache reset when returning to OW."""
        check_can_run = self.labels["Oracle_Test_TimeSystem_CheckCanRun_Long"]

        for submod in (0x07, 0x00, 0x01, 0x0A):
            with self.subTest(submodule=hex(submod)):
                h = self._new_ow_steady_harness(area=0x23, phase=1, vram_state=0x01)
                h.put(0x10, 0x0E)
                h.put(0x11, submod)

                h.call_jsl(check_can_run, mf=True, xf=True, dbr=0x34)
                self.assertFalse(h.cpu.c, f"$10=$0E, $11=0x{submod:02X} must return C=0")
                self.assertEqual(
                    h.get(TIMESTATE_GFX_LAST_MODE),
                    0x0E,
                    f"$10=$0E, $11=0x{submod:02X} must write TimeState.GfxLastMode=$0E",
                )
                self.assertEqual(h.fc62_calls, 0)

                # Returning from menu/world-map to OW MUST reload via $00FC62 and clear caches
                h.put(0x10, 0x09)
                h.put(0x11, 0x00)
                h.call_jsl(check_can_run, mf=True, xf=True, dbr=0x34)
                self.assertTrue(h.cpu.c)
                self.assertEqual(h.fc62_calls, 1)
                self.assertEqual(self._vram_states(h), (0x00, 0x00, 0x00))
                self.assertEqual(h.slot1_invalidate_calls, 1)
                self.assertEqual(h.get(TIMESTATE_GFX_LAST_MODE), 0x09)

    def test_03_load_gfx_properties_preserves_vram_on_inplace_ow_refresh(self) -> None:
        """In-place OW refresh ($10=$09, $11=$00, GfxLastMode=$09, $8A==GfxLastArea) preserves
        WaywardNpc_VramState, Cucco_VramState, and Cat_VramState (both loaded $01 and streaming $83)."""
        interupt = self.labels["Sprite_LoadGfxProperties_Interupt"]
        check_can_run = self.labels["Oracle_Test_TimeSystem_CheckCanRun_Long"]

        for state_val, phase, expected_ret in ((0x01, 1, 1), (0x83, 3, 4), (0x01, 2, 2)):
            with self.subTest(vram_state=hex(state_val), phase=phase):
                h = self._new_ow_steady_harness(area=0x23, phase=phase, vram_state=state_val)
                h.call_jsl(interupt, mf=False, xf=False, dbr=0x00)
                self.assertEqual(
                    self._vram_states(h),
                    (state_val, state_val, state_val),
                    "In-place OW refresh must preserve live WaywardNpc/Cucco/Cat VRAM states",
                )
                self.assertEqual(h.slot1_invalidate_calls, 0)
                self.assertEqual(h.cpu.a & 0xFFFF, expected_ret)
                self.assertEqual(h.cpu.y & 0xFFFF, 0x003E)

        # End-to-end: hourly palette rollover (GfxDirty=1) on same OW area runs $00FC62
        # without blanking live NMI-streamed NPCs/Cuccos/Cats.
        h = self._new_ow_steady_harness(area=0x00, phase=1, vram_state=0x01)
        h.put(TIMESTATE_GFX_DIRTY, 0x01)
        h.call_jsl(check_can_run, mf=True, xf=True, dbr=0x34)
        self.assertTrue(h.cpu.c)
        self.assertEqual(h.fc62_calls, 1)
        self.assertEqual(h.get(TIMESTATE_GFX_DIRTY), 0x00)
        self.assertEqual(self._vram_states(h), (0x01, 0x01, 0x01))
        self.assertEqual(h.slot1_invalidate_calls, 0)

        # End-to-end: song tint activation on same OW area runs $00FC62 without blanking caches.
        h.put(h.addr("SongTintTimer"), 0x20)
        h.put(h.addr("SongTintColor"), 0x03)
        h.call_jsl(check_can_run, mf=True, xf=True, dbr=0x34)
        self.assertEqual(h.fc62_calls, 2)
        self.assertEqual(h.get(TIMESTATE_GFX_LAST_TINT), 0x83)
        self.assertEqual(self._vram_states(h), (0x01, 0x01, 0x01))
        self.assertEqual(h.slot1_invalidate_calls, 0)

    def test_04_load_gfx_properties_resets_vram_on_house_exit(self) -> None:
        """Exiting a house/dungeon back onto the same OW $8A (GfxLastMode=$07) MUST clear
        WaywardNpc_VramState, Cucco_VramState, and Cat_VramState to 0."""
        interupt = self.labels["Sprite_LoadGfxProperties_Interupt"]
        check_can_run = self.labels["Oracle_Test_TimeSystem_CheckCanRun_Long"]

        # Direct Sprite_LoadGfxProperties_Interupt call with GfxLastMode=$07
        h = self._new_ow_steady_harness(area=0x23, phase=1, vram_state=0x01)
        h.put(TIMESTATE_GFX_LAST_MODE, 0x07)
        h.call_jsl(interupt, mf=False, xf=False, dbr=0x00)
        self.assertEqual(self._vram_states(h), (0x00, 0x00, 0x00))
        self.assertEqual(h.get(h.addr("Minecart_VramState")), 0x00)
        self.assertEqual(h.slot1_invalidate_calls, 1)

        # Also verify non-$09 active module ($10=$0B Special OW or $10=$07 UW) resets caches
        for mode in (0x07, 0x0B):
            with self.subTest(active_mode=hex(mode)):
                hm = self._new_ow_steady_harness(area=0x23, phase=1, vram_state=0x01)
                hm.put(0x10, mode)
                hm.call_jsl(interupt, mf=False, xf=False, dbr=0x00)
                self.assertEqual(self._vram_states(hm), (0x00, 0x00, 0x00))
                self.assertEqual(hm.slot1_invalidate_calls, 1)

        # End-to-end: indoors ($10=$07) -> TimeSystem_CheckCanRun -> exit to OW ($10=$09, same $8A)
        h2 = self._new_ow_steady_harness(area=0x23, phase=1, vram_state=0x01)
        h2.put(0x10, 0x07)
        h2.call_jsl(check_can_run, mf=True, xf=True, dbr=0x34)
        self.assertTrue(h2.cpu.c)
        self.assertEqual(h2.get(TIMESTATE_GFX_LAST_MODE), 0x07)

        h2.put(0x10, 0x09)
        h2.put(0x11, 0x00)
        h2.call_jsl(check_can_run, mf=True, xf=True, dbr=0x34)
        self.assertTrue(h2.cpu.c)
        self.assertEqual(h2.fc62_calls, 1)
        self.assertEqual(self._vram_states(h2), (0x00, 0x00, 0x00))
        self.assertEqual(h2.slot1_invalidate_calls, 1)
        self.assertEqual(h2.get(TIMESTATE_GFX_LAST_MODE), 0x09)

    def test_05_load_gfx_properties_resets_vram_on_area_scroll(self) -> None:
        """Scrolling onto a different OW area ($8A != GfxLastArea) MUST clear
        WaywardNpc_VramState, Cucco_VramState, and Cat_VramState to 0."""
        interupt = self.labels["Sprite_LoadGfxProperties_Interupt"]
        h = self._new_ow_steady_harness(area=0x00, phase=1, vram_state=0x01)
        h.put(TIMESTATE_GFX_LAST_AREA, 0x23)  # Scrolled $23 -> $00

        h.call_jsl(interupt, mf=False, xf=False, dbr=0x00)
        self.assertEqual(self._vram_states(h), (0x00, 0x00, 0x00))
        self.assertEqual(h.get(h.addr("Minecart_VramState")), 0x00)
        self.assertEqual(h.slot1_invalidate_calls, 1)

    def test_06_load_gfx_properties_resets_vram_on_active_transition(self) -> None:
        """Active OW transition ($11 != 0) MUST clear WaywardNpc_VramState, Cucco_VramState,
        and Cat_VramState to 0 in Sprite_LoadGfxProperties_Interupt, and TimeSystem_CheckCanRun
        must pause (C=0, no $00FC62) while $11 != 0."""
        interupt = self.labels["Sprite_LoadGfxProperties_Interupt"]
        check_can_run = self.labels["Oracle_Test_TimeSystem_CheckCanRun_Long"]

        for submod in (0x01, 0x07, 0x0D, 0x23):
            with self.subTest(transition_submod=hex(submod)):
                h = self._new_ow_steady_harness(area=0x23, phase=1, vram_state=0x01)
                h.put(0x11, submod)

                # TimeSystem_CheckCanRun pauses cleanly during active transition
                h.call_jsl(check_can_run, mf=True, xf=True, dbr=0x34)
                self.assertFalse(h.cpu.c)
                self.assertEqual(h.fc62_calls, 0)

                # Direct Sprite_LoadGfxProperties_Interupt call during transition resets caches
                h.call_jsl(interupt, mf=False, xf=False, dbr=0x00)
                self.assertEqual(self._vram_states(h), (0x00, 0x00, 0x00))
                self.assertEqual(h.get(h.addr("Minecart_VramState")), 0x00)
                self.assertEqual(h.slot1_invalidate_calls, 1)


if __name__ == "__main__":
    unittest.main()
