#!/usr/bin/env python3
"""Compiled 65816 + contract tests for Tier-1 perf & black-bar elimination fixes:
  1. Horse_AnimBgShouldSkip (AnimBG change-cache & crowded-frame yield)
  2. Refill_MaybeSetHudDirty + HUD_NMIUpload + Menu/menu_hud_cache.asm dirty gate
  3. LyraResidentWord LW (<$80) early-out parity, flags & speedup
  4. WaywardTravel_Tick non-Wayward early-out & DrawMilkCartLocal OAM fast-path parity
  5. ApplyKorokSpriteSheets / Korok_NmiUpload 24-stage VRAM streaming & zero $2100 blanking
  6. Zero hardcoded $2100 = #$0F restores and retired legacy Overworld/gfx/korok.bin
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
BUILD_TESTS_DIR = ROOT / "Scripts" / "Build" / "tests"
for p in (TESTS_DIR, BUILD_TESTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from test_bosses_sfx_polish import CpuHarness, find_asar, get_lakesnes_lib, lorom_pc, parse_sym  # noqa: E402
from test_hud_clock_12h import DmaCapturingHarness, extract_block  # noqa: E402
from test_wayward_travelers import (  # noqa: E402
    Harness as WaywardHarness,
    build_rom as build_wayward_rom,
    lakesnes_lib as wayward_lakesnes_lib,
)
from test_special_overworld_resident_kernel import (  # noqa: E402
    assemble as assemble_resident,
    constants as resident_constants,
    source_fixture as resident_fixture,
)


def _assemble_snippet(harness_asm: str, work: Path, extra_incdirs: tuple[Path, ...] = ()) -> tuple[bytes, dict[str, int]]:
    asar = find_asar()
    assert asar is not None, "asar not found on PATH"
    work.mkdir(parents=True, exist_ok=True)
    asm_path = work / "fixture.asm"
    rom_path = work / "fixture.sfc"
    sym_path = work / "fixture.sym"
    rom_path.write_bytes(b"\x00" * (0x80 * 0x8000))
    asm_path.write_text(harness_asm, encoding="utf-8")
    cmd = [asar, "--no-title-check", "--fix-checksum=off", "--symbols=wla", f"--symbols-path={sym_path}", f"-I{ROOT}"]
    for d in extra_incdirs:
        cmd.append(f"-I{d}")
    cmd.extend([str(asm_path), str(rom_path)])
    res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    if res.returncode != 0:
        raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
    return rom_path.read_bytes(), parse_sym(sym_path)


def _count_jsl_steps(harness: CpuHarness, target: int, *, db: int = 0x00, mf: bool = True, xf: bool = False,
                      a: int = 0, x: int = 0, y: int = 0, limit: int = 50000) -> int:
    cpu = harness.cpu
    cpu.e = False
    cpu.mf = mf
    cpu.xf = xf
    cpu.i = True
    cpu.d = False
    cpu.db = db
    cpu.a = a
    cpu.x = x
    cpu.y = y
    sp0 = cpu.sp
    sentinel_bank = 0x00
    sentinel_pc = 0x1F80
    harness.put(0x001F80, 0xDB)  # STP
    harness.put(sp0, sentinel_bank)
    harness.put(sp0 - 1, (sentinel_pc - 1) >> 8)
    harness.put(sp0 - 2, (sentinel_pc - 1) & 0xFF)
    cpu.sp = sp0 - 3
    cpu.k = target >> 16
    cpu.pc = target & 0xFFFF
    cpu.stopped = False
    steps = 0
    while (cpu.k << 16 | cpu.pc) != ((sentinel_bank << 16) | sentinel_pc):
        if steps >= limit:
            raise AssertionError(f"Step limit exceeded at {cpu.k:02X}:{cpu.pc:04X}")
        harness.lib.cpu_runOpcode(harness.p)
        steps += 1
    cpu.sp = sp0
    return steps


class PerfTier1BlackbarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = get_lakesnes_lib()
        cls.w_lib = wayward_lakesnes_lib()
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-tier1-perf-")
        cls.tmp = Path(cls._tmp.name)

        # 1. Assemble Horse_AnimBgShouldSkip
        helpers_src = (ROOT / "Masks" / "horse_mounted_helpers.asm").read_text(encoding="utf-8")
        anim_block = extract_block(helpers_src, "; Bank $5E AnimBG", "Horse_EmitEponaBodyFast5E:")
        anim_asm = f"""lorom
incsrc "Config/feature_flags.asm"
incsrc "Core/symbols.asm"
org $5EF000
{anim_block}
"""
        cls.anim_rom, cls.anim_syms = _assemble_snippet(anim_asm, cls.tmp / "anim")

        # 2. Assemble HUD_NMIUpload + Refill_MaybeSetHudDirty (real time_system.asm slices)
        ts_src = (ROOT / "Overworld" / "time_system.asm").read_text(encoding="utf-8")
        hud_block = extract_block(
            ts_src,
            "DrawClockToHudLong:",
            "; =========================================================\n\nOverworld_SetFixedColAndScroll",
        )
        refill_block = extract_block(ts_src, "Refill_MaybeSetHudDirty:", "pushpc")
        hud_asm = f"""lorom
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
incsrc "Core/symbols.asm"
struct TimeState $7EE000
  .Hours:   skip 1
  .Minutes: skip 1
  .Speed:   skip 1
endstruct
org $348000
RocsCape_HudIconNmiUpload:
  RTL
TradingQuest_NmiHudChr_Long:
  RTL
{hud_block}
{refill_block}
TestRefillEntry:
  PHB
  JML Refill_MaybeSetHudDirty
"""
        cls.hud_rom, cls.hud_syms = _assemble_snippet(hud_asm, cls.tmp / "hud")

        # 3. Assemble Overworld/custom_gfx.asm (Korok normal-load + 24-stage NMI)
        korok_asm = """lorom
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
; Isolate the Korok custom_gfx slice from the Sprites module (Kydrog4bpp + girl_maku_gfx).
!DISABLE_SPRITES = 1
!SPECIAL_OVERWORLD_RESOURCES_ENABLED = 0
incsrc "Core/symbols.asm"
org $348000
incsrc "Overworld/custom_gfx.asm"
"""
        (cls.tmp / "korok").mkdir(parents=True, exist_ok=True)
        cls.korok_rom, cls.korok_syms = _assemble_snippet(
            korok_asm, cls.tmp / "korok", extra_incdirs=(ROOT / "Overworld",)
        )

        # 4. Assemble Wayward Villager suite rom
        cls.wayward_rom, cls.wayward_syms, _ = build_wayward_rom()

        # 5. Assemble Special Overworld Resident kernel
        res_dir = cls.tmp / "resident"
        res_dir.mkdir(parents=True, exist_ok=True)
        res_img = resident_fixture()
        res_vals = resident_constants()
        res_out, cls.res_rom, cls.res_syms = assemble_resident(res_dir, res_img, res_vals)
        assert res_out.returncode == 0, res_out.stdout + res_out.stderr

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_01_anim_bg_cache_and_crowded_yield(self) -> None:
        h = CpuHarness(self.lib, self.anim_rom, self.anim_syms, default_db=0x00)
        try:
            fn = self.anim_syms["Horse_AnimBgShouldSkip"]
            # Cold steady frame ($11=0): must upload (C=0) & cache
            h.put(0x10, 0x09)
            h.put(0x11, 0x00)
            h.put(0x8A, 0x23)
            h.put16(0x0ADC, 0x9080)
            h.put16(0x0134, 0x3800)
            h.put16(0x0FC0, 0x0001)
            h.put(0x7F57C8, 0x00)
            h.put(0x7F57D1, 0x00)

            h.call_jsl(fn, db=0x00, mf=True, xf=False)
            self.assertFalse(h.cpu.c, "Cold frame must trigger AnimBG DMA (C=0)")
            self.assertEqual(h.get(0x7F57C8), 0x5A)

            # Steady repeat frame: must skip (C=1)
            h.call_jsl(fn, db=0x00, mf=True, xf=False)
            self.assertTrue(h.cpu.c, "Unchanged steady frame must skip AnimBG DMA (C=1)")

            # Rotating $0ADC, changing $8A, $0FC0, $0134, or $10 invalidates cleanly once
            for addr, val in ((0x0ADC, 0x9480), (0x0134, 0x3C00), (0x0FC0, 0x0002), (0x8A, 0x00), (0x10, 0x0B)):
                if addr in (0x0ADC, 0x0134, 0x0FC0):
                    h.put16(addr, val)
                else:
                    h.put(addr, val)
                h.call_jsl(fn, db=0x00, mf=True, xf=False)
                self.assertFalse(h.cpu.c, f"Change at ${addr:04X} must upload AnimBG once")
                h.call_jsl(fn, db=0x00, mf=True, xf=False)
                self.assertTrue(h.cpu.c, f"Frame after ${addr:04X} upload must cache-hit")

            # Crowded frame yield ($17, $15, $14, or Nmi_CustomDmaUsed): must skip (C=1)
            for crowd_addr in (0x17, 0x15, 0x14, 0x7F57D1):
                h.put(crowd_addr, 0x01)
                h.put(0x11, 0x06)  # transition
                h.call_jsl(fn, db=0x00, mf=True, xf=False)
                self.assertTrue(h.cpu.c, f"Crowded flag ${crowd_addr:X} must yield AnimBG")
                self.assertEqual(h.get(0x7F57C8), 0x00, "Crowded transition must leave cache clear")
                h.put(crowd_addr, 0x00)
        finally:
            self.lib.cpu_free(h.p)

    def test_02_hud_refill_dirty_gate_and_nmi_reset(self) -> None:
        h = DmaCapturingHarness(self.lib, self.hud_rom, self.hud_syms, default_db=0x00)
        try:
            refill_entry = self.hud_syms["TestRefillEntry"]
            nmi_upload = self.hud_syms["HUD_NMIUpload"]

            # Cold mode mismatch triggers $16 once
            h.put(0x10, 0x09)
            h.put(0x11, 0x00)
            h.put(0x7EC73A, 0x00)
            h.put(0x04B4, 0xFF)
            h.put(0x16, 0x00)
            h.call_jsl(refill_entry, db=0x0D, mf=False, xf=False)
            self.assertEqual(h.get(0x16), 0x01, "Cold Refill must request HUD NMI once")
            self.assertEqual(h.cpu.db, 0x0D, "PLB must preserve caller DBR")

            # Execute HUD_NMIUpload (both unmounted and mounted) -> must clear HudBufferDirty & sync last state
            for horse_state in (0x00, 0x85):
                h.put(0x7F5674, horse_state)
                h.put(0x7EC9D7, 0x01)
                h.put(0x7EC87A, 0x81 if horse_state else 0x01)
                h.put(0x7EE000, 0x0C)  # Sun
                h.vram_addr = 0x6040
                h.dma0_addr = 0xC700
                h.dma0_bank = 0x7E
                h.dma0_size = 0x014A
                h.dmas.clear()
                h.call_jsl(nmi_upload, db=0x00, mf=True, xf=False)
                self.assertEqual(h.get(0x7EC9D7), 0x00, f"HUD_NMIUpload must clear HudBufferDirty (Horse_HudState=${horse_state:02X})")
                self.assertEqual(h.get(0x7EC9D8), 0x09)
                self.assertEqual(h.get(0x7EC9D9), 0x00)
                self.assertEqual(h.get(0x7EC9DA), 0x00)

            # Steady frame with clean buffer skips $16 completely!
            h.put(0x16, 0x00)
            h.call_jsl(refill_entry, db=0x0D, mf=False, xf=False)
            self.assertEqual(h.get(0x16), 0x00, "Steady HUD frame must NOT increment $16")

            # Negative $04B4 sentinel ($FE written by vanilla $07AABB indoors) must also be treated as timer-off
            h.put(0x04B4, 0xFE)
            h.put(0x7EC9D7, 0x01)
            h.call_jsl(nmi_upload, db=0x00, mf=True, xf=False)
            self.assertEqual(h.get(0x7EC9D7), 0x00, "HUD_NMIUpload must clear HudBufferDirty when $04B4=$FE")
            h.put(0x16, 0x00)
            h.call_jsl(refill_entry, db=0x0D, mf=False, xf=False)
            self.assertEqual(h.get(0x16), 0x00, "Steady indoor frame with $04B4=$FE must NOT increment $16")
            h.put(0x04B4, 0xFF)

            # Any state or dirty flag triggers $16 cleanly
            for label, addr, val in (
                ("HudBufferDirty", 0x7EC9D7, 0x01),
                ("ModeChange", 0x10, 0x07),
                ("SubChange", 0x11, 0x06),
                ("HideHUD", 0x7EC73A, 0x7F),
                ("BigTimer", 0x04B4, 0x10),
            ):
                # Re-baseline clean state
                h.put(0x10, 0x09); h.put(0x11, 0x00); h.put(0x7EC73A, 0x00); h.put(0x04B4, 0xFF)
                h.put(0x7EC9D7, 0x00); h.put(0x7EC9D8, 0x09); h.put(0x7EC9D9, 0x00); h.put(0x7EC9DA, 0x00)
                h.put(0x16, 0x00)
                h.put(addr, val)
                h.call_jsl(refill_entry, db=0x0D, mf=False, xf=False)
                self.assertEqual(h.get(0x16), 0x01, f"{label} trigger must increment $16")

            # Contract: Menu/menu_hud_cache.asm updates HudBufferDirty on every draw path
            cache_src = (ROOT / "Menu" / "menu_hud_cache.asm").read_text(encoding="utf-8")
            self.assertGreaterEqual(cache_src.count("STA.l HudBufferDirty"), 7)
            self.assertIn("CMP.l $7EC7B8", cache_src)
        finally:
            self.lib.cpu_free(h.p)

    def test_03_lyra_resident_lw_bypass_parity_and_speedup(self) -> None:
        h = CpuHarness(self.lib, self.res_rom, self.res_syms, default_db=0x00)
        try:
            h_fn = self.res_syms["Lyra_ResidentHorizontal0"]
            full_fn = self.res_syms["Lyra_ResidentFull0"]
            # Place sentinel map16 bytes in WRAM mirror / Bank $0E-style table or $00/$7E
            # On probe.sfc, $7E008A = $23 (LW < $80) vs $83 (SW >= $80)
            h.put(0x7E008A, 0x23)
            h.cpu.c = True
            h.cpu.v = True
            lw_steps = _count_jsl_steps(h, h_fn, db=0x00, mf=False, xf=False, x=0x0000)
            self.assertTrue(h.cpu.c and h.cpu.v, "LW fast path must preserve C/V flags")
            self.assertLessEqual(lw_steps, 7, f"LW fast path should exit in <=7 opcodes (got {lw_steps})")

            # Full0 writes to $7F2000, X on LW fast path too
            h.put16(0x7E8004, 0x0ACE)
            h.put16(0x7F2010, 0x0000)
            full_steps = _count_jsl_steps(h, full_fn, db=0x7E, mf=False, xf=False, x=0x0010, y=0x0004)
            self.assertEqual(h.get(0x7F2010) | (h.get(0x7F2011) << 8), 0x0ACE)
            self.assertLessEqual(full_steps, 8)

            # SW >= $80 still runs full resident path (noticeably more opcodes than LW bypass)
            h.put(0x7E008A, 0x83)
            sw_steps = _count_jsl_steps(h, h_fn, db=0x00, mf=False, xf=False, x=0x0000)
            self.assertGreater(sw_steps, lw_steps * 4)
        finally:
            self.lib.cpu_free(h.p)

    def test_03b_lyra_resident_full_4quad_stash_parity_and_speedup(self) -> None:
        """Full0..3 on Large Special Overworld ($81 Korok Cove) stash all 4 quadrants.

        Failing example before fix: Full2/Full1/Full3 re-ran Lyra_ResidentFullWord
        (>70 opcodes each instead of <=20) across all 1,024 tiles in BuildOverworldMapFromMap16.
        Unaffected control: Light World $17 takes the <$80 bypass in <=8 opcodes.
        """
        vals = resident_constants()
        rom = bytearray(self.res_rom)

        def write_rom(snes: int, data: bytes) -> None:
            pc = lorom_pc(snes)
            rom[pc:pc + len(data)] = data

        def pack_words(words: tuple[int, int, int, int]) -> bytes:
            return b"".join(w.to_bytes(2, "little") for w in words)

        # Seed Large ($81, area_size=1) resident row for tid=0x0042 + distinct native tables.
        tid_res, tid_nat = 0x0042, 0x0000
        res_words = (0x1111, 0x2222, 0x3333, 0x4444)
        res_native = (0x5550, 0x6661, 0x7772, 0x8883)
        nat_words = (0xAAA0, 0xBBB1, 0xCCC2, 0xDDD3)
        idx_ptr, word_ptr = 0x4E9400, 0x4E9500
        write_rom(vals["LYRA_CURRENT_TABLE_parent"] + 0x81, bytes([0x81]))
        write_rom(vals["LYRA_CURRENT_TABLE_area_size"] + 0x81, bytes([0x01]))
        dir_rec = idx_ptr.to_bytes(3, "little") + word_ptr.to_bytes(3, "little") + bytes([0x00, 0x01])
        write_rom(vals["LYRA_CURRENT_RESIDENT_DIRECTORY"] + (0x81 - 0x80) * 8, dir_rec)
        idx_tbl = bytearray(0xA0)
        idx_tbl[tid_res >> 5] = 1
        idx_tbl[0x80 + (tid_res & 0x1F)] = 1
        write_rom(idx_ptr, bytes(idx_tbl))
        write_rom(word_ptr, bytes(8) + pack_words(res_words))
        write_rom(vals["LYRA_CURRENT_MAP16_DEFINITIONS"] + tid_res * 8, pack_words(res_native))
        write_rom(vals["LYRA_CURRENT_MAP16_DEFINITIONS"] + tid_nat * 8, pack_words(nat_words))

        h = CpuHarness(self.lib, bytes(rom), self.res_syms, default_db=0x3D)
        try:
            order = (
                ("Lyra_ResidentFull0", 0x7F2000, 0x0010, 0),
                ("Lyra_ResidentFull2", 0x7F2040, 0x0010, 2),
                ("Lyra_ResidentFull1", 0x7F2000, 0x0012, 1),
                ("Lyra_ResidentFull3", 0x7F2040, 0x0012, 3),
            )

            def prep_full_state(area: int) -> None:
                h.put16(0x7E008A, area)
                h.put16(0x7E0004, 0x2000)
                h.put(0x7E0006, 0x7E)
                h.put16(0x7E0002, 0x0002)
                h.put16(0x7E0084, 0x0410)
                h.put16(0x7E0086, 0x0000)

            # 1. Special Overworld $81 (Large): resident hit & native fallback both stash q1..q3.
            prep_full_state(0x0081)
            for label, tid, expected in (("resident-hit", tid_res, res_words), ("native-miss", tid_nat, nat_words)):
                y_off = tid * 8
                steps_by_q = {}
                for sym, dst_base, dst_off, q_idx in order:
                    h.put16(dst_base + dst_off, 0x0000)
                    h.cpu.c = True
                    h.cpu.v = False
                    steps = _count_jsl_steps(h, self.res_syms[sym], db=0x3D, mf=False, xf=False, x=dst_off, y=y_off)
                    self.assertEqual(h.get16(dst_base + dst_off), expected[q_idx], f"{label} {sym}")
                    self.assertEqual(h.cpu.a, expected[q_idx], f"{label} {sym} A")
                    self.assertEqual((h.cpu.x, h.cpu.y, h.cpu.db), (dst_off, y_off, 0x3D))
                    self.assertTrue(h.cpu.c and not h.cpu.v, f"{label} {sym} C/V")
                    steps_by_q[q_idx] = steps
                for q_idx in (1, 2, 3):
                    self.assertLessEqual(steps_by_q[q_idx], 20, f"{label} q{q_idx} missed stash ({steps_by_q})")
                self.assertLess(sum(steps_by_q.values()), steps_by_q[0] * 2, f"{label} 4-quad speedup too small")

            # 2. Zeroed WRAM ($7F80B4==0) must NOT false-hit Full1 on Y=0 (Tile16 0).
            for addr in range(0x7F80B4, 0x7F80C0):
                h.put(addr, 0x00)
            h.put16(0x7F2012, 0x0000)
            cold_steps = _count_jsl_steps(h, self.res_syms["Lyra_ResidentFull1"], db=0x3D, mf=False, xf=False, x=0x0012, y=0x0000)
            self.assertEqual(h.get16(0x7F2012), nat_words[1], "Zeroed stash key must not false-hit Tile16 0")
            self.assertGreater(cold_steps, 20, "Isolated Full1 after zeroed WRAM must take slow path")

            # 3. Unaffected control: Light World $17 bypasses resident & stash cleanly.
            prep_full_state(0x0017)
            for sym, dst_base, dst_off, q_idx in order:
                h.put16(dst_base + dst_off, 0x0000)
                h.cpu.c = False
                h.cpu.v = True
                lw_steps = _count_jsl_steps(h, self.res_syms[sym], db=0x3D, mf=False, xf=False, x=dst_off, y=tid_res * 8)
                self.assertEqual(h.get16(dst_base + dst_off), res_native[q_idx], f"LW control {sym}")
                self.assertLessEqual(lw_steps, 8, f"LW control {sym} steps={lw_steps}")
                self.assertTrue((not h.cpu.c) and h.cpu.v, f"LW control {sym} C/V")
        finally:
            self.lib.cpu_free(h.p)

    def test_04_wayward_milk_cart_oam_parity_and_tick_early_out(self) -> None:
        h = WaywardHarness(self.w_lib, self.wayward_rom, self.wayward_syms)
        slot = 0
        # 1. WaywardTravel_Tick non-Wayward LW ($30) early-out sets LastInd=1 cleanly
        h.put(0x10, 0x09); h.put(0x11, 0x00); h.put(0x1B, 0x00); h.put(0x7E0FFF, 0x00)
        h.put(0x8A, 0x30)
        h.put(0x7F57EE, 0x80)
        h.put(0x7F57ED, 0x23)
        h.call_jsl(self.wayward_syms["WaywardTravel_Tick"], dbr=0x00)
        self.assertEqual(h.get(0x7F57EE), 0x01, "Non-Wayward area must mark LastInd=1 for future resync")

        # 2. MilkCart interior fast path vs slow EmitOam exact OAM byte parity!
        def expected_cart_oam(sx: int, sy: int, frame: int, facing: int) -> list[tuple[int, int, int, int, int]]:
            dx_l = (-16, 0, 16, -16, 0, 16)
            dx_r = (16, 0, -16, 16, 0, -16)
            dy_t = (-16, -16, -16, 0, 0, 0)
            chrs = (0x40, 0x42, 0x44, 0x60, 0x62, 0x64) if frame == 0 else (0x46, 0x42, 0x44, 0x66, 0x68, 0x6A)
            attr = 0x69 if facing else 0x29
            dxs = dx_r if facing else dx_l
            out = [((sx + dxs[i]) & 0xFF, (sy + dy_t[i]) & 0xFF, chrs[i], attr, 0x02) for i in range(6)]
            sh_dxs = (-14, -6, -3, 5) if facing else (14, 22, 3, 11)
            for idx, dx in enumerate(sh_dxs):
                out.append(((sx + dx) & 0xFF, (sy + 10) & 0xFF, 0x6D if (idx & 1) else 0x6C, 0x28, 0x00))
            return out

        h.put(0x0DD0 + slot, 0x09)
        h.put(0x0E20 + slot, 0x30)
        h.put(0x0E30 + slot, 0x00)  # !Sub_Wayward_MilkCart
        h.put(0x10, 0x09)
        h.put(0x8A, 0x00)
        h.put16(0xE2, 0x0100)
        h.put16(0xE8, 0x0100)
        h.call_jsl(self.wayward_syms["Sprite_WaywardVillager_Prep"], x=slot, dbr=0x00)
        h.put(0x7F57EA, 0x01)  # VramState = 1
        h.put(0x7F57EB, 0x00)  # Pack = Wave1
        for sx, sy in ((16, 16), (120, 120), (233, 213)):
            for frame in (0, 1):
                for facing in (0, 1):
                    for k in range(40):
                        h.put(0x0800 + k, 0xEE)
                    for k in range(10):
                        h.put(0x0A20 + k, 0xEE)
                    h.set_spr_pos(0x0100 + sx, 0x0100 + sy, slot)
                    h.put(0x0D90 + slot, frame)
                    h.put(0x0DA0 + slot, facing)
                    h.call_jsl(self.wayward_syms["Sprite_WaywardVillager_Long"], x=slot, dbr=0x34)
                    self.assertEqual(
                        h.read_oam(10),
                        expected_cart_oam(sx, sy, frame, facing),
                        f"MilkCart OAM mismatch at ({sx},{sy}) frame={frame} facing={facing}",
                    )

        # Verify slow boundary paths (SX=15, SX=234, SX=240, SY=15, SY=214) clip/avoid wrap cleanly
        for sx, sy, hidden_idx in ((15, 120, 0), (240, 120, 2), (120, 214, 6)):
            h.set_spr_pos(0x0100 + sx, 0x0100 + sy, slot)
            h.put(0x0D90 + slot, 0)
            h.put(0x0DA0 + slot, 0)
            h.call_jsl(self.wayward_syms["Sprite_WaywardVillager_Long"], x=slot, dbr=0x34)
            oam = h.read_oam(10)
            if sy == 214:
                self.assertEqual(oam[hidden_idx][1], 0xF0, "Shadow Y+10=224 ($E0) must hide via slow path")
            elif sx == 15:
                self.assertEqual(oam[hidden_idx][4], 0x03, "Negative X=-1 must set OAM X8 bit in slow path")
            elif sx == 240:
                self.assertEqual(oam[hidden_idx][1], 0xF0, "X+16=256 out-of-range must hide via slow path")
                self.assertEqual(oam[7][1], 0xF0, "Left-facing shadow R SX+22=262 must hide via slow path")

    def test_05_korok_nmi_streamer_and_zero_midframe_2100(self) -> None:
        h = DmaCapturingHarness(self.lib, self.korok_rom, self.korok_syms, default_db=0x00)
        # Track ANY $2100 writes!
        writes_2100: list[int] = []
        orig_write = h.write

        def tracked_write(a: int, v: int) -> None:
            if (a & 0xFFFF) == 0x2100 and ((a >> 16) & 0x7F) < 0x40:
                writes_2100.append(v & 0xFF)
            orig_write(a, v)

        h.write = tracked_write  # type: ignore[method-assign]
        try:
            apply_fn = self.korok_syms["ApplyKorokSpriteSheets"]
            nmi_fn = self.korok_syms["Korok_NmiUpload"]
            normal_fn = self.korok_syms["CheckForChangeGraphicsNormalLoadBoat"]
            expected_art = (ROOT / "Data" / "graphics" / "npcs" / "korok_spirits.4bpp").read_bytes()
            self.assertEqual(len(expected_art), 6144)

            # 1. Live unblanked Ensure ($13 = $0F): NEVER writes $2100, arms $80, keeps $0AA5=0
            h.put(0x13, 0x0F)
            h.put(0x7E0AA5, 0x00)
            h.put(0x7F57D2, 0x00)
            h.call_jsl(apply_fn, db=0x30, mf=True, xf=True)
            self.assertEqual(writes_2100, [], "Live ApplyKorokSpriteSheets must NEVER write $2100")
            self.assertEqual(h.get(0x7F57D2), 0x80)
            self.assertEqual(h.get(0x7E0AA5), 0x00)

            # Repeated Ensure while mid-stream ($84) does NOT reset progress!
            h.put(0x7F57D2, 0x84)
            h.call_jsl(apply_fn, db=0x30, mf=True, xf=True)
            self.assertEqual(h.get(0x7F57D2), 0x84)

            # 2. Korok_NmiUpload yields if Nmi_CustomDmaUsed != 0
            h.put(0x7F57D2, 0x80)
            h.put(0x7F57D1, 0x01)
            h.dmas.clear()
            h.call_jsl(nmi_fn, db=0x00, mf=True, xf=False)
            self.assertEqual(h.dmas, [], "Korok_NmiUpload must yield if Slot 1 already DMA'd")
            self.assertEqual(h.get(0x7F57D2), 0x80)

            # 3. Stream all 24 x 256 B chunks into VRAM $5000..$5BFF bit-exact and restore DMA0 ($4304=$7E, $4302=$0ADC)!
            h.put16(0x0ADC, 0x9080)
            h.put(0x7F57F5, 0x01)
            vram = bytearray(0x10000)
            for stage in range(24):
                h.put(0x7F57D1, 0x00)
                h.dmas.clear()
                h.call_jsl(nmi_fn, db=0x00, mf=True, xf=False)
                self.assertEqual(len(h.dmas), 1, f"Stage {stage} must emit 1 DMA burst")
                dma = h.dmas[0]
                self.assertEqual(dma["size"], 256)
                self.assertEqual(dma["vram_word"], 0x5000 + stage * 0x80)
                self.assertEqual(h.get(0x7F57D1), 0x01)
                self.assertEqual(h.dma0_bank, 0x7E, f"Stage {stage} must restore $4304 = $7E for vanilla AnimBG")
                self.assertEqual(h.dma0_addr, 0x9080, f"Stage {stage} must restore $4302 = $0ADC for vanilla AnimBG")
                byte_off = (dma["vram_word"] - 0x5000) * 2
                vram[byte_off:byte_off + 256] = dma["data"]  # type: ignore[index]
                if stage < 23:
                    self.assertEqual(h.get(0x7F57D2), 0x80 + stage + 1)
                    self.assertEqual(h.get(0x7E0AA5), 0x00)
                else:
                    self.assertEqual(h.get(0x7F57D2), 0x01)
                    self.assertEqual(h.get(0x7E0AA5), 0x01)
                    self.assertEqual(h.get(0x7F57F5), 0x00, "Korok upload completion must invalidate DekuLeaf_VramState")
            self.assertEqual(bytes(vram[:6144]), expected_art, "24-stage VRAM payload must match korok_spirits.4bpp")
            self.assertEqual(writes_2100, [])

            # 4. Normal load on SW $81 under forced blank ($13 = #$80): immediate 6,144 B DMA, 0 $2100 writes!
            h.put(0x1B, 0x00); h.put(0x8A, 0x81); h.put(0x13, 0x80)
            h.put(0x7E0AA5, 0x00); h.put(0x7F57D2, 0x00); h.put(0x7F57F5, 0x01)
            h.dmas.clear()
            h.call_jsl(normal_fn, db=0x02, mf=True, xf=True)
            self.assertEqual(writes_2100, [], "Normal load must NOT touch $2100")
            self.assertEqual(len(h.dmas), 1)
            self.assertEqual(h.dmas[0]["size"], 6144)
            self.assertEqual(h.dmas[0]["vram_word"], 0x5000)
            self.assertEqual(h.dmas[0]["data"], expected_art)
            self.assertEqual(h.get(0x7E0AA5), 0x01)
            self.assertEqual(h.get(0x7F57D2), 0x01)
            self.assertEqual(h.get(0x7F57F5), 0x00, "Forced-blank Korok DMA must invalidate DekuLeaf_VramState")
        finally:
            self.lib.cpu_free(h.p)

    def test_06_no_hardcoded_2100_0F_or_legacy_korok_bin(self) -> None:
        self.assertFalse((ROOT / "Overworld" / "gfx" / "korok.bin").exists())
        manifest = json.loads((ROOT / "Data" / "graphics" / "yaze_editable_manifest.json").read_text(encoding="utf-8"))
        self.assertTrue(any(e["id"] == "korok_spirits" for e in manifest["assets"]))

        files = [ROOT / "Dungeons" / "dungeons.asm", ROOT / "Overworld" / "custom_gfx.asm"]
        files.extend(sorted((ROOT / "Sprites" / "Bosses").glob("*.asm")))
        bad_pat = re.compile(r"#\$0F\b[^\n]*2100")
        for path in files:
            for i, ln in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                code = ln.split(";")[0]
                if bad_pat.search(code):
                    self.fail(f"Hardcoded #$0F->$2100 found at {path.relative_to(ROOT)}:{i}: {ln.strip()}")


if __name__ == "__main__":
    unittest.main()
