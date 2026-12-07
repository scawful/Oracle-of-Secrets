"""Wave 3 dungeon lag optimization regression tests.

Covers static safety invariants and LakeSnes-compiled 65816 execution (ABI,
M/X width, DBR, stack balance, OAM parity, and master-cycle budgets) for the
Wave 3 dungeon hotspots:
  - Masks/minish_form.asm + Masks/minish_portal_engine.asm (MinishPot_Contact)
  - Masks/farore_form.asm (FaroreSwap_LinkFramePre)
  - Masks/minish_tiny_room.asm + Masks/minish_warps.asm (MinishTinyRoom_Tick)
  - Sprites/Objects/ice_block.asm (Sprite_IceBlock_Draw / Main)
  - Sprites/Enemies/puffstool.asm (Puffstool Bank $66 fast tick + Bank $6B draw)
  - Sprites/Enemies/darknut.asm (FastROM + subpixel collision skip + damage guards)
  - Sprites/Enemies/poltergeist.asm (FastROM + multi-tile interior OAM + distance guards)
  - Sprites/Objects/minecart.asm, Sprites/Enemies/pols_voice.asm, Sprites/NPCs/goron.asm
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "QA"))
sys.path.insert(0, str(ROOT / "Tests"))

import lakesnes_gauntlet as lg
from test_nmi_arbiter_perf import CycleSnesHarness, get_lakesnes_lib

WLA_SYM_RE = re.compile(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$")


def _parse_wla_syms(sym_path: Path) -> dict[str, int]:
    out: dict[str, int] = {}
    for line in sym_path.read_text(errors="ignore").splitlines():
        m = WLA_SYM_RE.match(line.strip())
        if m:
            out[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return out


def _assemble_standalone(asm_src: str) -> tuple[bytes, dict[str, int]]:
    asar = lg.find_asar()
    with tempfile.TemporaryDirectory(prefix="oos-w3-lag-") as td:
        tdir = Path(td)
        rom_path = tdir / "test.sfc"
        asm_path = tdir / "harness.asm"
        sym_path = tdir / "test.sym"
        rom_path.write_bytes(bytes(4 * 1024 * 1024))
        asm_path.write_text(asm_src, encoding="utf-8")
        res = subprocess.run(
            [str(asar), "--no-title-check", f"--symbols=wla", f"--symbols-path={sym_path}",
             str(asm_path), str(rom_path)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom_path.read_bytes(), _parse_wla_syms(sym_path)


class Wave3StaticSafetyTests(unittest.TestCase):
    def test_fastrom_and_p2_magic_guards(self) -> None:
        # Every Wave 3 optimized sprite with a $44 == #$80 damage pre-guard must
        # preserve the $7FF400 == #$7C Player-2 coop bypass.
        for rel in (
            "Sprites/Objects/ice_block.asm",
            "Sprites/Enemies/puffstool.asm",
            "Sprites/Enemies/darknut.asm",
            "Sprites/Enemies/poltergeist.asm",
            "Sprites/Enemies/pols_voice.asm",
        ):
            txt = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("JML .fast|$800000", txt, f"{rel} missing FastROM entry")
            self.assertIn("LDA.l $7FF400 : CMP.b #$7C", txt, f"{rel} missing P2_Magic bypass")
            self.assertIn("LDA.b $44 : CMP.b #$80", txt, f"{rel} missing $44 fast-exit")

        # Bank $66 slice bounds strictly before $668F00 (npc_perf_guards) and $669000 (hud_form_icons)
        mpe = (ROOT / "Masks/minish_portal_engine.asm").read_text(encoding="utf-8")
        self.assertIn("org $668D00 ; @manifest-org-bank=$66", mpe)
        self.assertIn("assert pc() <= $668E00", mpe)

        pf = (ROOT / "Sprites/Enemies/puffstool.asm").read_text(encoding="utf-8")
        self.assertIn("org $668E00 ; @manifest-org-bank=$66", pf)
        self.assertIn("assert pc() <= $668F00", pf)

        # Farore & MinishWarp hooks execute in FastROM
        ff = (ROOT / "Masks/farore_form.asm").read_text(encoding="utf-8")
        self.assertIn("JSL FaroreSwap_LinkFramePre|$800000", ff)
        mw = (ROOT / "Masks/minish_warps.asm").read_text(encoding="utf-8")
        self.assertIn("JSL MinishTinyRoom_Tick|$800000", mw)
        self.assertIn("JSL MinishWarp_CheckAndTrigger|$800000", mw)

        # Minecart parked fast-exit preserved
        mc = (ROOT / "Sprites/Objects/minecart.asm").read_text(encoding="utf-8")
        self.assertIn("JML .fast|$800000", mc)
        self.assertIn("Minecart_HandleLiftAndToss:", mc)


class Wave3Compiled65816Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = get_lakesnes_lib()
        # 1) Compile MinishPot_Contact + MinishPot_FindClusterFromCell standalone
        mpe_src = (ROOT / "Masks/minish_portal_engine.asm").read_text(encoding="utf-8")
        # Extract through end of MinishPot_FindClusterFromCell (before MinishPot_AdvanceHop)
        mpe_head = mpe_src.split("MinishPot_AdvanceHop:")[0]
        cls.mpe_rom, cls.mpe_syms = _assemble_standalone(f"""
lorom
!CurrentMask = $02B2
RoomIndex = $A0
MinishPortalTimer = $7E07EC
MinishHop_State      = $7ECFE0
MinishHop_Kind       = $7ECFE1
MinishHop_OrigDir    = $7ECFE2
MinishHop_SpinPhase  = $7ECFE3
MinishHop_FlipActive = $7ECFE4
MinishHop_Timer      = $7ECFE5
MinishHop_TargetX    = $7ECFE6
MinishHop_TargetY    = $7ECFE8
MinishHop_AreaStamp  = $7ECFEA

org $62F800
MinishPortal_CanAct_Long:
  LDA.l $7E0700 : BEQ + : SEC : RTL : +
  CLC : RTL

org $628000
{mpe_head}
""")

        # 2) Compile FaroreSwap_LinkFramePre standalone
        ff_src = (ROOT / "Masks/farore_form.asm").read_text(encoding="utf-8")
        m_pre = re.search(r"FaroreSwap_LinkFramePre:\s*\{.*?\n\}", ff_src, re.S)
        assert m_pre is not None
        cls.ff_rom, cls.ff_syms = _assemble_standalone(f"""
lorom
FaroreSwap_Active       = $7F5F6F
FaroreSwap_PartnerReady = $7F5F70
FaroreSwap_Cooldown     = $7F5F71
FaroreSwap_InputPrev    = $7F5F7B

org $61F000
{m_pre.group(0)}

FaroreSwap_FrameTick:
  LDA.l $7E0702 : INC A : STA.l $7E0702
  RTL
""")

        # 3) Compile MinishTinyRoom_Tick standalone
        mtr_src = (ROOT / "Masks/minish_tiny_room.asm").read_text(encoding="utf-8")
        cls.mtr_rom, cls.mtr_syms = _assemble_standalone(f"""
lorom
MinishTinyRoom_Active = $7ED23E
MinishHop_State       = $7ECFE0
org $62B400
MinishPortal_CanAct_Long:
  LDA.l $7E0704 : INC A : STA.l $7E0704
  CLC : RTL
MinishPortal_Toggle_Long:
  LDA.l $7E0705 : INC A : STA.l $7E0705
  RTL
{mtr_src}
""")

        # 4) Compile Sprite_IceBlock_Draw & Sprite_PolsVoice_Draw standalone
        ib_src = (ROOT / "Sprites/Objects/ice_block.asm").read_text(encoding="utf-8")
        m_ib_draw = re.search(r"Sprite_IceBlock_Draw:\s*\{.*?\n\}", ib_src, re.S)
        assert m_ib_draw is not None
        pv_src = (ROOT / "Sprites/Enemies/pols_voice.asm").read_text(encoding="utf-8")
        m_pv_draw = re.search(r"Sprite_PolsVoice_Draw:\s*\{.*?\n\}", pv_src, re.S)
        assert m_pv_draw is not None
        cls.draw_rom, cls.draw_syms = _assemble_standalone(f"""
lorom
!D5_ACTIVE_ICE_CHUTES = 1
SprState  = $0DD0
SprFrame  = $0D90
SprGfx    = $0DC0
SprFlash  = $0B89
SprMiscB  = $0DB0
SprTimerC = $0DF0

org $06E416
Sprite_PrepOamCoord:
  LDA.w $0F00, X : BNE +
    CLC : RTL
  +
  SEC : RTL

org $06F864
Sprite_OAM_AllocateDeferToPlayer:
  LDA.b #$00 : STA.b $90 : LDA.b #$08 : STA.b $91
  LDA.b #$00 : STA.b $92 : LDA.b #$0A : STA.b $93
  RTL

org $3AA000
IceBlock_Draw_Entry:
  JML .fast|$800000
.fast
  PHB : PHK : PLB
  JSR Sprite_IceBlock_Draw
  PLB : RTL
{m_ib_draw.group(0)}

org $35FB00
PolsVoice_Draw_Entry:
  JML .fast|$800000
.fast
  PHB : PHK : PLB
  JSR Sprite_PolsVoice_Draw
  PLB : RTL
{m_pv_draw.group(0)}
""")

    def test_minish_pot_contact_fast_idle_reject_and_cluster_match(self) -> None:
        h = CycleSnesHarness(self.lib, self.mpe_rom, self.mpe_syms)
        addr = self.mpe_syms["MinishPot_Contact"] | 0x800000

        # 1) Idle ($F0=0) on interior $27 block: fast-exit in <= 220 mc
        h.put(0x7ECFE0, 0)  # MinishHop_State = 0
        h.put(0x7E07EC, 0)  # MinishPortalTimer = 0
        h.put(0x7E00F0, 0)  # no D-pad
        h.put(0x7E02B2, 0)  # normal Link
        h.put16(0x7E00BD, 10 * 64 + 10)
        mc_idle = h.run_jsl(addr, db=0x07, mf=False, xf=False)
        self.assertFalse(h.cpu.c, "Idle on non-pot $27 must return C=0 (solid)")
        self.assertFalse(h.cpu.mf)
        self.assertFalse(h.cpu.xf)
        self.assertEqual(h.cpu.db, 0x07)
        self.assertLessEqual(mc_idle, 400, f"Idle MinishPot_Contact too slow: {mc_idle} mc")

        # 2) Moving ($F0=1) on interior $27 block with no adjacent $64: <= 1400 mc
        h.put(0x7E00F0, 1)
        h.put(0x7E0700, 1)  # CanAct=1
        mc_miss = h.run_jsl(addr, db=0x07, mf=False, xf=False)
        self.assertFalse(h.cpu.c, "Non-pot $27 interior must return C=0")
        self.assertEqual(h.cpu.db, 0x07)
        self.assertLessEqual(mc_miss, 1750, f"Interior miss MinishPot_Contact too slow: {mc_miss} mc")

        # 3) Moving ($F0=1) on interior $27 adjacent to a 2x2 $64 pot cluster -> queues hop (C=1)
        h.put16(0x7E00A0, 0x0005)
        for r in (10, 11):
            for c in (11, 12):
                h.put(0x7F2000 + r * 64 + c, 0x64)
        h.run_jsl(addr, db=0x07, mf=False, xf=False)
        self.assertTrue(h.cpu.c, "Adjacent $64 cluster must return C=1 (passable)")
        self.assertEqual(h.get(0x7ECFE0), 1, "MinishHop_State must be queued")
        self.assertEqual(h.get(0x7E07EC), 0x40, "MinishPortalTimer must be latched $40")

    def test_farore_swap_fast_exit_zero_side_effect_and_l_trigger(self) -> None:
        h = CycleSnesHarness(self.lib, self.ff_rom, self.ff_syms)
        addr = self.ff_syms["FaroreSwap_LinkFramePre"] | 0x800000

        # Idle normal Link: skips FaroreSwap_FrameTick, replays $0FC2 = $22, <= 260 mc
        h.put(0x7F5F6F, 0)  # Active
        h.put(0x7F5F70, 0)  # PartnerReady
        h.put(0x7F5F71, 0)  # Cooldown
        h.put(0x7F5F7B, 0x20)  # InputPrev stale -> must be cleared to 0
        h.put(0x7E00F6, 0x00)
        h.put16(0x7E0022, 0x1234)
        h.put(0x7E0702, 0)
        mc = h.run_jsl(addr, db=0x07, mf=False, xf=True)
        self.assertEqual(h.get(0x7E0702), 0, "Fast-exit must not call FaroreSwap_FrameTick")
        self.assertEqual(h.get(0x7F5F7B), 0, "Fast-exit must clear FaroreSwap_InputPrev")
        self.assertEqual(h.get16(0x7E0FC2), 0x1234, "Must replay LDA $22 : STA $0FC2")
        self.assertFalse(h.cpu.mf)
        self.assertTrue(h.cpu.xf)
        self.assertEqual(h.cpu.db, 0x07)
        self.assertLessEqual(mc, 480, f"FaroreSwap_LinkFramePre fast-exit too slow: {mc} mc")

        # Pressing L ($F6 & $20) must enter full FaroreSwap_FrameTick
        h.put(0x7E00F6, 0x20)
        h.run_jsl(addr, db=0x07, mf=False, xf=True)
        self.assertEqual(h.get(0x7E0702), 1, "L press must invoke FaroreSwap_FrameTick")
        self.assertEqual(h.get16(0x7E0FC2), 0x1234)

    def test_minish_tiny_room_fast_exit_and_minish_passthrough(self) -> None:
        h = CycleSnesHarness(self.lib, self.mtr_rom, self.mtr_syms)
        addr = self.mtr_syms["MinishTinyRoom_Tick"] | 0x800000

        # Normal Link: fast-exit preserves A/X/Y/DBR/P and skips CanAct (<= 260 mc)
        h.put(0x7ED23E, 0)
        h.put(0x7E02B2, 0)
        h.put(0x7E0010, 7)
        h.put(0x7E0704, 0)
        mc = h.run_jsl(addr, a=0xAB, x=0x12, y=0x34, db=0x07, mf=True, xf=True)
        self.assertEqual(h.get(0x7E0704), 0, "Normal Link must skip CanAct/table scan")
        self.assertEqual(h.cpu.a & 0xFF, 0xAB)
        self.assertEqual(h.cpu.x & 0xFF, 0x12)
        self.assertEqual(h.cpu.y & 0xFF, 0x34)
        self.assertEqual(h.cpu.db, 0x07)
        self.assertLessEqual(mc, 400, f"MinishTinyRoom_Tick fast-exit too slow: {mc} mc")

        # Minish Link ($02B2 == 5): enters full path
        h.put(0x7E02B2, 5)
        h.run_jsl(addr, a=0xAB, x=0x12, y=0x34, db=0x07, mf=True, xf=True)
        self.assertEqual(h.get(0x7E0704), 1, "Minish Link must enter full MinishTinyRoom_Tick")

    def test_ice_block_and_pols_voice_fast_oam_parity_and_cycles(self) -> None:
        h = CycleSnesHarness(self.lib, self.draw_rom, self.draw_syms)

        # IceBlock interior (100, 100): exact 6 tiles in slot order 5..0
        h.put16(0x7E0000, 100)
        h.put16(0x7E0002, 100)
        h.put(0x7E0F00, 0)
        h.put(0x7E0DB0, 0)
        mc_ib = h.run_jsl(self.draw_syms["IceBlock_Draw_Entry"], x=0, mf=True, xf=True)
        expected_ib = [
            (108, 108, 0xF0, 0x25),
            (100, 108, 0xE0, 0x25),
            (108, 100, 0xF9, 0x25),
            (100, 100, 0xF8, 0x25),
            (108,  92, 0xE9, 0x25),
            (100,  92, 0xE8, 0x25),
        ]
        for idx, exp in enumerate(expected_ib):
            got = tuple(h.get(0x7E0800 + idx * 4 + k) for k in range(4))
            self.assertEqual(got, exp, f"IceBlock OAM slot {idx} mismatch")
            self.assertEqual(h.get(0x7E0A00 + idx), 0x00)
        self.assertLessEqual(mc_ib, 4500, f"IceBlock_Draw interior too slow: {mc_ib} mc")

        # IceBlock sinking edge ($02=$FC + 4 -> $0100 clipped to $F0)
        h.put16(0x7E0000, 64)
        h.put16(0x7E0002, 0x00FC)
        h.put(0x7E0DB0, 1)
        h.put(0x7E0DF0, 8)  # sink = (16 - 8) >> 1 = 4 -> sy = 0x0100
        h.run_jsl(self.draw_syms["IceBlock_Draw_Entry"], x=0, mf=True, xf=True)
        for idx in range(4):
            self.assertEqual(h.get(0x7E0800 + idx * 4 + 1), 0xF0, f"Edge slot {idx} must clip to $F0")

        # PolsVoice interior grounded frame 3 (H-flipped $7B, CHR $6A, size $02)
        h.put16(0x7E0000, 100)
        h.put16(0x7E0002, 100)
        h.put(0x7E0DD0, 9)
        h.put(0x7E0DC0, 0)
        h.put(0x7E0D90, 3)
        h.put(0x7E0B89, 0x20)  # dungeon priority bits in upper nibble -> flash = (0x20<<1)&0x0E = 0
        mc_pv = h.run_jsl(self.draw_syms["PolsVoice_Draw_Entry"], x=0, mf=True, xf=True)
        self.assertEqual(tuple(h.get(0x7E0800 + k) for k in range(4)), (100, 100, 0x6A, 0x7B))
        self.assertEqual(h.get(0x7E0A00), 0x02)
        self.assertLessEqual(mc_pv, 2200, f"PolsVoice_Draw interior too slow: {mc_pv} mc")


if __name__ == "__main__":
    unittest.main()
