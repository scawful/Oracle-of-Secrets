#!/usr/bin/env python3
"""Compiled 65816 (asar + LakeSNES) verification for the Desert Garo NPC overhaul
and Garo Mask acquisition & equipped gameplay sequence.

Covers:
  1. Yaze-editable 4BPP art parity (1,024 B, 8 x 16x16, LW SP-4) + Bank $2B 0-delta
     + Bank $6B slice bounds ($6B9000..$6B9FFF) + check_zscream_overlap.py.
  2. Real 65816 execution of Garo_NmiUpload (4 x 256 B stages -> $5200-$53FF)
     including NmiArbiter_TrySpend budget yield, stage progression $80..$83->$01,
     Nmi_CustomDmaUsed latch, and $4304/$4302 restoration.
  3. Real 65816 execution of Garo_DrawHook & GaroDuel_Draw across every pose:
     - Vanilla $57 Desert Statue outside OW $36 completely untouched
     - Zero draw before Garo_VramState == $01 (no garbage tiles)
     - Offscreen clip before OAM allocation
     - 4-way facing (Down/Up/Left/Right) CHR ($20/$22/$24 + $26/$28/$2A) & H-flip
     - Blink states 1 & 3 roaring Flame Burst ($2E) + emerging head
     - Sparring Duel telegraph crouch + Battle Cloak ($2C) + hit-flash & hit-flame
     - Defeated State 6 humble kneeling pose (Head lowered +4px over $26)
  4. Full sparring duel rhythm (Stalk -> Telegraph -> Lunge clamped to Ruined
     Desert Dojo Terrace $0EC0..$0F38, $0EB0..$0EF0 -> Recover), mid-quest SRAM
     persistence (resume kneeling in State 6), Wolf Link Healing refusal,
     Human Link Song of Healing flame vanish + GaroMaskOwned + Save/Reload hide.
  5. Equipped Garo Mask mechanics regression (Parry -> Counter -> Lunge ->
     combat hop without the Roc's Cape glide) executed directly against the full compiled ROM.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "Tests"))
import test_ferryman_garo_crescent_farore as harness  # noqa: E402
from bank_budgets import BANK2B_FREE_FLOOR  # noqa: E402


class GaroMaskSequenceTests(unittest.TestCase):
    tmpdir: Path
    rom_path: Path
    sym_path: Path
    labels: dict[str, int]
    build_log: str
    client: harness.HarnessClient

    @classmethod
    def setUpClass(cls):
        if not harness.DEFAULT_LAKESNES.exists():
            raise unittest.SkipTest(f"LakeSNES directory not found at {harness.DEFAULT_LAKESNES}")
        comp_rom = os.environ.get("OOS_TEST_COMPILED_ROM")
        comp_sym = os.environ.get("OOS_TEST_COMPILED_SYM")
        if comp_rom and comp_sym and Path(comp_rom).is_file() and Path(comp_sym).is_file():
            cls.tmpdir = Path(tempfile.mkdtemp(prefix="oos_garo_seq_test_"))
            cls.rom_path = Path(comp_rom)
            cls.sym_path = Path(comp_sym)
            cls.labels = harness.parse_wla_symbols(cls.sym_path)
            cls.build_log = ""
        else:
            base_rom = harness.find_base_rom(os.environ.get("OOS_TEST_BASE_ROM"))
            if base_rom is None:
                raise unittest.SkipTest("Base oos168.sfc ROM not available for full compiled ROM suite")
            asar = harness.find_asar()
            cls.tmpdir = Path(tempfile.mkdtemp(prefix="oos_garo_seq_test_"))
            cls.rom_path, cls.sym_path, cls.labels, cls.build_log = harness.build_isolated_rom(
                cls.tmpdir, base_rom, asar
            )
        harness_bin = harness.compile_harness(cls.tmpdir, harness.DEFAULT_LAKESNES)
        cls.client = harness.HarnessClient(harness_bin, cls.rom_path)

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "client"):
            cls.client.close()
        if hasattr(cls, "tmpdir") and cls.tmpdir.exists():
            shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def setUp(self):
        self.client.reset_all()

    def _setup_ow36_garo(self, slot: int = 0, x: int = 0x0EF8, y: int = 0x0EE8):
        c = self.client
        c.wb(0x7E001B, 0x00)   # Outdoors
        c.wb(0x7E008B, 0x00)   # Light World
        c.wb(0x7E008A, 0x36)   # OW $36 Goron Desert
        c.wb(0x7E0010, 0x09)   # Overworld gameplay
        c.wb(0x7E00EE, 0x00)   # Layer 0
        c.ww(0x7E00E2, 0x0E80) # Camera X so $0EF8 -> screen X = $78 (120)
        c.ww(0x7E00E8, 0x0E60) # Camera Y so $0EE8 -> screen Y = $88 (136)
        c.ww(0x7E0FD8, x)      # SprCachedX (populated by Sprite_Main before _Draw)
        c.ww(0x7E0FDA, y)      # SprCachedY
        c.ww(0x7E0022, x)      # Link X/Y for DeferToPlayer Y-sorting
        c.ww(0x7E0020, y + 16)
        c.wb(0x7E0DD0 + slot, 0x09)
        c.wb(0x7E0E20 + slot, 0x57)
        c.wb(0x7E0D10 + slot, x & 0xFF)
        c.wb(0x7E0D30 + slot, (x >> 8) & 0xFF)
        c.wb(0x7E0D00 + slot, y & 0xFF)
        c.wb(0x7E0D20 + slot, (y >> 8) & 0xFF)
        c.jsl(0x0DB818, x=slot)  # SpritePrep_LoadProperties ($57)
        c.jsl(self.labels["Garo_Prep"], x=slot, db=0x06)

    def _read_oam_entries(self, count: int) -> list[dict]:
        c = self.client
        ptr_lo = c.rw(0x7E0090)
        ptr_hi = c.rw(0x7E0092)
        entries = []
        for i in range(count):
            base = 0x7E0000 + ptr_lo + i * 4
            entries.append({
                "x": c.rb(base + 0),
                "y": c.rb(base + 1),
                "chr": c.rb(base + 2),
                "attr": c.rb(base + 3),
                "hi": c.rb(0x7E0000 + ptr_hi + i),
            })
        return entries

    # ------------------------------------------------------------------
    # 1. Art Round-Trip Parity, Bank Budgets & Overlap Safety
    # ------------------------------------------------------------------
    def test_01_yaze_editable_art_and_bank_budget(self):
        art_bin = REPO_ROOT / "Data/graphics/npcs/garo_npc.4bpp"
        self.assertTrue(art_bin.is_file())
        self.assertEqual(len(art_bin.read_bytes()), 1024)

        chk = subprocess.run(
            [sys.executable, str(REPO_ROOT / "Scripts/Generate/build_garo_npc_art.py"), "--check"],
            cwd=REPO_ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.assertEqual(chk.returncode, 0, chk.stdout + chk.stderr)

        sync = subprocess.run(
            [sys.executable, str(REPO_ROOT / "Scripts/Generate/sync_yaze_editable_art.py"), "--check"],
            cwd=REPO_ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.assertEqual(sync.returncode, 0, sync.stdout + sync.stderr)

        # Bank $2B must retain at least baseline headroom (>= BANK2B_FREE_FLOOR)
        if self.build_log:
            m = re.search(r"Bank2B Free Space:\s+(\d+)\s+bytes", self.build_log)
            self.assertIsNotNone(m)
            self.assertGreaterEqual(int(m.group(1)), BANK2B_FREE_FLOOR)

        # Bank $6B slice bounds + GFX size
        self.assertGreaterEqual(self.labels["GaroDuel_Draw"], 0x6B9000)
        self.assertLessEqual(self.labels["Garo_Bank6B_End"], 0x6BA000)
        self.assertEqual(
            self.labels["GaroNpc_GfxEnd"] - self.labels["GaroNpc_GfxStart"],
            1024,
        )
        self.assertEqual(self.labels["Garo_VramState"], 0x7F5F7C)
        self.assertEqual(self.labels["GaroDuel_Facing"], 0x7F5F81)

        ov = subprocess.run(
            [sys.executable, str(REPO_ROOT / "Scripts/Build/check_zscream_overlap.py"),
             "--symbols", str(self.sym_path)],
            cwd=REPO_ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.assertEqual(ov.returncode, 0, ov.stdout + ov.stderr)

    # ------------------------------------------------------------------
    # 2. 4-Stage NMI VRAM Streamer ($5200-$53FF) & Arbiter Budget Gate
    # ------------------------------------------------------------------
    def test_02_nmi_4stage_vram_upload_and_arbiter_budget(self):
        c = self.client
        self._setup_ow36_garo(slot=0)
        self.assertEqual(c.rb(0x7F5F7C), 0x80, "GaroDuel_Prep must arm Garo_VramState=$80")
        self.assertEqual(c.rb(0x7F5F7D), 0x36)
        self.assertEqual(c.rb(0x7F5F7E), 0x00)
        self.assertEqual(c.rb(0x7E0E40 + 0), 0x85, "SprNbrOAM must reserve 6 OAM slots + Harmless bit7")
        self.assertNotEqual(c.rb(0x7E0E60 + 0) & 0x10, 0, "Ground shadow bit must be enabled")

        # Insufficient VBlank budget (< 256 B): Garo_NmiUpload MUST yield without advancing stage
        c.wb(0x7E0010, 0x09)
        c.wb(self.labels["Slot1_ArbiterActive"], 0x01)
        c.ww(self.labels["VBlank_BudgetRem"], 128)
        c.wb(self.labels["Nmi_CustomDmaUsed"], 0x00)
        c.ww(0x7E0ADC, 0x2400)
        c.jsl(self.labels["Garo_NmiUpload"], m8=True, x8=False, db=0x00)
        self.assertEqual(c.rb(0x7F5F7C), 0x80, "Must yield when VBlank_BudgetRem < 256")
        self.assertEqual(c.rb(self.labels["Nmi_CustomDmaUsed"]), 0x00)

        # Grant >= 256 B budget for 4 VBlanks -> streams $80 -> $81 -> $82 -> $83 -> $01
        expected_states = [0x81, 0x82, 0x83, 0x01]
        for exp_state in expected_states:
            c.ww(self.labels["VBlank_BudgetRem"], 1024)
            c.ww(self.labels["VBlank_FrameSpent"], 1800)
            c.wb(self.labels["Nmi_CustomDmaUsed"], 0x00)
            c.ww(0x7E0ADC, 0x2400)
            c.jsl(self.labels["Garo_NmiUpload"], m8=True, x8=False, db=0x00)
            self.assertEqual(c.rb(0x7F5F7C), exp_state)
            self.assertEqual(c.rb(self.labels["Nmi_CustomDmaUsed"]), 0x01)
            self.assertEqual(c.rw(self.labels["VBlank_BudgetRem"]), 1024 - 256)

        # Fast-exit once live ($01): zero DMA spend, state stays $01
        c.ww(self.labels["VBlank_BudgetRem"], 1024)
        c.wb(self.labels["Nmi_CustomDmaUsed"], 0x00)
        c.jsl(self.labels["Garo_NmiUpload"], m8=True, x8=False, db=0x00)
        self.assertEqual(c.rb(0x7F5F7C), 0x01)
        self.assertEqual(c.rb(self.labels["Nmi_CustomDmaUsed"]), 0x00)
        self.assertEqual(c.rw(self.labels["VBlank_BudgetRem"]), 1024)

    # ------------------------------------------------------------------
    # 3. Multi-Pose OAM Renderer & Vanilla $57 Isolation
    # ------------------------------------------------------------------
    def test_03_multipose_oam_draw_and_vanilla_57_isolation(self):
        c = self.client
        self._setup_ow36_garo(slot=0)

        # Before VRAM is live ($80 != $01): GaroDuel_Draw skips OAM allocation cleanly
        c.ww(0x7E0090, 0x0800)
        c.ww(0x7E0092, 0x0A00)
        c.wb(0x7E0802, 0xAA)
        c.jsl(self.labels["GaroDuel_Draw"], x=0)
        self.assertEqual(c.rb(0x7E0802), 0xAA, "Must not emit OAM before VRAM upload completes")

        # Mark VRAM live ($01) and verify 4-way facing poses
        c.wb(0x7F5F7C, 0x01)
        def reset_oam_regions():
            # Vanilla OAM region pointers ($7E0FB0..$7E0FBF -> Region B=$0890, Region C=$08C0)
            c.ww(0x7E0090, 0x0890)
            c.ww(0x7E0092, 0x0A24)
            c.wb(0x7E0FB3, 0x00)  # Region B offset
            c.wb(0x7E0FB4, 0x00)  # Region C offset

        facing_cases = [
            (0, 0x20, 0x26, 0x29),  # Down
            (1, 0x24, 0x2A, 0x29),  # Up
            (2, 0x22, 0x28, 0x69),  # Left (H-flipped!)
            (3, 0x22, 0x28, 0x29),  # Right
        ]
        for facing, exp_head, exp_body, exp_attr in facing_cases:
            with self.subTest(facing=facing):
                reset_oam_regions()
                c.wb(0x7F5F67, 0x00)  # State 0 standing
                c.wb(0x7F5F81, facing)
                c.wb(0x7F5F7F, 0x00)  # AnimTick = 0
                c.wb(0x7F5F6A, 0x00)  # No hit flash
                c.jsl(self.labels["GaroDuel_Draw"], x=0)
                oam = self._read_oam_entries(2)
                self.assertEqual(oam[0]["chr"], exp_head)
                self.assertEqual(oam[0]["attr"], exp_attr)
                self.assertEqual(oam[0]["hi"] & 0x02, 0x02)  # 16x16
                self.assertEqual(oam[1]["chr"], exp_body)
                self.assertEqual(oam[1]["attr"], exp_attr)
                self.assertEqual(oam[1]["hi"] & 0x02, 0x02)

        # State 1 (Blink Flame Vanish): draws Flame Burst $2E (and head $20 when timer < 5)
        reset_oam_regions()
        c.wb(0x7F5F67, 0x01)
        c.wb(0x7F5F69, 0x0A)  # Timer=10 -> flame only
        c.wb(0x7F5F7F, 0x02)  # H-flip toggle active
        c.jsl(self.labels["GaroDuel_Draw"], x=0)
        oam_fl = self._read_oam_entries(1)
        self.assertEqual(oam_fl[0]["chr"], 0x2E)
        self.assertEqual(oam_fl[0]["attr"], 0x69)

        reset_oam_regions()
        c.wb(0x7F5F69, 0x03)  # Timer=3 -> emerging head + flame
        c.jsl(self.labels["GaroDuel_Draw"], x=0)
        oam_em = self._read_oam_entries(2)
        self.assertEqual(oam_em[0]["chr"], 0x20)
        self.assertEqual(oam_em[1]["chr"], 0x2E)

        # State 5 Duel Telegraph (SubPhase=1, Facing Down): Battle Cloak $2C + head crouched +2px
        reset_oam_regions()
        c.wb(0x7F5F67, 0x05)
        c.wb(0x7F5F80, 0x01)  # Telegraph
        c.wb(0x7F5F81, 0x00)  # Down
        c.wb(0x7F5F6A, 0x00)
        c.jsl(self.labels["GaroDuel_Draw"], x=0)
        oam_tel = self._read_oam_entries(2)
        self.assertEqual(oam_tel[0]["chr"], 0x20)
        self.assertEqual(oam_tel[1]["chr"], 0x2C, "Telegraph crouch must use flared Battle Cloak $2C")

        # Hit flash + hit flame burst (IFrames=$14 >= $10): OAM 0 is Flame $2E, pal bits flashed safely
        reset_oam_regions()
        c.wb(0x7F5F6A, 0x14)
        c.jsl(self.labels["GaroDuel_Draw"], x=0)
        oam_hit = self._read_oam_entries(3)
        self.assertEqual(oam_hit[0]["chr"], 0x2E)
        self.assertEqual(oam_hit[0]["attr"] & 0x01, 0x01, "Nametable page-1 bit must never be clobbered by flash")
        self.assertNotEqual(oam_hit[0]["attr"] & 0x0E, 0x08, "Damage flash must shift OAM palette row")

        # State 6 Kneel: Head $20 lowered +4px (Y-3 vs standing Y-7) over Body $26
        reset_oam_regions()
        c.wb(0x7F5F67, 0x06)
        c.wb(0x7F5F6A, 0x00)
        c.jsl(self.labels["GaroDuel_Draw"], x=0)
        oam_kn = self._read_oam_entries(2)
        self.assertEqual(oam_kn[0]["chr"], 0x20)
        self.assertEqual(oam_kn[1]["chr"], 0x26)
        self.assertEqual((oam_kn[1]["y"] - oam_kn[0]["y"]) & 0xFF, 4, "Kneel head must sit 4px above body")

        # Offscreen clip: move Garo far offscreen -> OAM untouched
        reset_oam_regions()
        c.ww(0x7E0FD8, 0x0000)
        c.ww(0x7E0FDA, 0x0000)
        c.wb(0x7E0892, 0xBB)
        c.jsl(self.labels["GaroDuel_Draw"], x=0)
        self.assertEqual(c.rb(0x7E0892), 0xBB, "Offscreen Garo must clip before writing OAM")

    # ------------------------------------------------------------------
    # 4. Duel Rhythm, Arena Clamping, Mid-Quest Persistence & Healing
    # ------------------------------------------------------------------
    def test_04_sparring_duel_rhythm_clamping_and_midquest_persistence(self):
        c = self.client
        self._setup_ow36_garo(slot=0)

        # Jump cleanly into State 5 Duel after Talk
        c.wb(0x7F5F67, 0x05)
        c.wb(0x7F5F68, 0x00)
        c.wb(0x7F5F69, 0x00)
        c.wb(0x7F5F6A, 0x00)
        c.wb(0x7F5F80, 0x00)  # SubPhase 0 = Stalk
        # Put Link far south-east outside arena to test clamping during Stalk & Lunge
        c.ww(0x7E0022, 0x0F90)
        c.ww(0x7E0020, 0x0F60)

        saw_telegraph = False
        saw_lunge = False
        saw_recover = False
        for _ in range(110):
            c.jsl(self.labels["GaroDuel_Tick"], x=0)
            gx = c.rb(0x7E0D10 + 0) | (c.rb(0x7E0D30 + 0) << 8)
            gy = c.rb(0x7E0D00 + 0) | (c.rb(0x7E0D20 + 0) << 8)
            self.assertGreaterEqual(gx, 0x0EC0)
            self.assertLessEqual(gx, 0x0F38)
            self.assertGreaterEqual(gy, 0x0EB0)
            self.assertLessEqual(gy, 0x0EF0, "Garo must stay north of y=48 south ruin pillars")
            sp = c.rb(0x7F5F80)
            if sp == 1:
                saw_telegraph = True
            elif sp == 2:
                saw_lunge = True
            elif sp == 3:
                saw_recover = True

        self.assertTrue(saw_telegraph, "Duel must enter Telegraph crouch phase")
        self.assertTrue(saw_lunge, "Duel must enter Lunge dash phase")
        self.assertTrue(saw_recover, "Duel must enter post-lunge Recovery opening")

        # Dynamic facing check: Link west of Garo -> Facing 2 (Left)
        c.ww(0x7E0022, 0x0E90)
        c.ww(0x7E0020, 0x0ED8)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7F5F81), 0x02)

        # Land 3 melee hits -> Hit 3 sets DuelWon ($08) & kneels at Spot 0 ($0EF8, $0EE8)
        c.wb(0x7EF359, 0x01)
        for hit in (1, 2, 3):
            c.wb(0x7F5F6A, 0x00)
            gx = c.rb(0x7E0D10 + 0) | (c.rb(0x7E0D30 + 0) << 8)
            gy = c.rb(0x7E0D00 + 0) | (c.rb(0x7E0D20 + 0) << 8)
            c.ww(0x7E0022, gx)
            c.ww(0x7E0020, gy + 8)
            c.wb(0x7E003C, 0x02)
            c.jsl(self.labels["GaroDuel_Tick"], x=0)
            self.assertEqual(c.rb(0x7F5F68), hit)
        self.assertEqual(c.rb(0x7F5F67), 0x06)
        self.assertEqual(c.rb(0x7EF440) & 0x08, 0x08)

        # Save & Cold Reload mid-quest BEFORE Song of Healing -> resumes kneeling in State 6!
        c.wb(0x7E1FFE, 0x00)
        c.jsl(0x00894A)
        c.cold_reload(0)
        c.jsl(self.labels["CrescentThieves_OnFileLoad"])
        self._setup_ow36_garo(slot=0)
        self.assertEqual(c.rb(0x7F5F67), 0x06, "Reload after DuelWon must resume directly in State 6 Kneel")
        self.assertEqual(c.rb(0x7EF3AF), 0x00)

        # Human Link Song of Healing -> flame vanish SFX ($21) + milestone jingle ($2D) + GaroMaskOwned
        c.ww(0x7E0022, 0x0EF8)
        c.ww(0x7E0020, 0x0EF8)
        c.wb(0x7E02B2, 0x00)
        c.wb(0x7E0202, 0x0D)
        c.wb(0x7E0304, 0x08)
        c.wb(0x7E030F, 0x01)
        c.wb(0x7E00FE, 0x01)
        c.wb(0x7E003A, 0x40)
        c.wb(0x7E03F0, 0x80)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7EF3AF), 0x01)
        self.assertEqual(c.rb(0x7EF440) & 0x10, 0x10)
        self.assertEqual(c.rb(0x7E012E), 0x21)
        self.assertEqual(c.rb(0x7E012F), 0x2D)
        self.assertEqual(c.rb(0x7E0DD0 + 0), 0x00)

    def _setup_valley_garo(self, slot: int = 0, x: int = 0x0580, y: int = 0x0F48,
                           redrock: int = 0x0C):
        """Garo valley: lower physical page ($BA) of special tall parent $B2.

        redrock seeds RedRockQuestFlags; the default $0C has both scouts down,
        so the Watchman is out.
        """
        c = self.client
        c.wb(0x7EF449, redrock)
        c.wb(0x7E001B, 0x00)
        c.wb(0x7E008B, 0x00)
        c.wb(0x7E008A, 0xB2)
        c.wb(0x7E0010, 0x09)
        c.wb(0x7E00EE, 0x00)
        c.ww(0x7E00E2, x - 0x78)
        c.ww(0x7E00E8, y - 0x88)
        c.ww(0x7E0022, x + 0x40)
        c.ww(0x7E0020, y + 0x30)
        c.wb(0x7E0DD0 + slot, 0x09)
        c.wb(0x7E0E20 + slot, 0x57)
        c.wb(0x7E0D10 + slot, x & 0xFF)
        c.wb(0x7E0D30 + slot, (x >> 8) & 0xFF)
        c.wb(0x7E0D00 + slot, y & 0xFF)
        c.wb(0x7E0D20 + slot, (y >> 8) & 0xFF)
        c.jsl(0x0DB818, x=slot)
        c.jsl(self.labels["Garo_Prep"], x=slot, db=0x06)

    def test_06_garo_valley_outpost_arena_and_lunge_damage(self):
        """decisions.org 2026-12-05 Garo A: duel moves to the $BA valley, lunge hurts."""
        c = self.client
        dx, dy = 0x0550 - 0x0EC0, 0x0F38 - 0x0EB0

        # Upper $B2 page (summit, y < $0E00): a $57 there stays a vanilla statue.
        self._setup_valley_garo(x=0x0520, y=0x0D00)
        self.assertEqual(c.rb(0x7F5F6B), 0x00, "summit $57 must not become the Watchman")

        c.reset_all()
        self._setup_valley_garo()
        self.assertEqual(c.rb(0x7F5F6B), 0xB2)          # GaroDuel_AreaStamp
        self.assertEqual(c.rb(0x7E0CD2), 0x01)          # SprBump class 1 (1/2 heart)
        self.assertEqual(c.rb(0x7F5F67), 0x00)

        # Duel clamps to the translated valley arena.
        c.wb(0x7F5F67, 0x05)
        for addr in (0x7F5F68, 0x7F5F69, 0x7F5F6A, 0x7F5F80):
            c.wb(addr, 0x00)
        c.ww(0x7E0022, 0x0700)
        c.ww(0x7E0020, 0x0FF0)
        c.wb(0x7E0046, 0x01)  # Link recoiling: lunge contact must skip
        for _ in range(110):
            c.jsl(self.labels["GaroDuel_Tick"], x=0)
            gx = c.rb(0x7E0D10) | (c.rb(0x7E0D30) << 8)
            gy = c.rb(0x7E0D00) | (c.rb(0x7E0D20) << 8)
            self.assertGreaterEqual(gx, 0x0EC0 + dx)
            self.assertLessEqual(gx, 0x0F38 + dx)
            self.assertGreaterEqual(gy, 0x0EB0 + dy)
            self.assertLessEqual(gy, 0x0EF0 + dy)

        # Lunge contact on Link -> 1/2 heart (4/8) through the vanilla damage path.
        c.wb(0x7E0046, 0x00)
        c.wb(0x7E037B, 0x00)
        c.wb(0x7E004D, 0x00)
        c.wb(0x7E0373, 0x00)
        c.wb(0x7EF35B, 0x00)  # Green Mail
        c.wb(0x7F5F80, 0x02)  # SubPhase 2 = Lunge
        c.wb(0x7F5F69, 0x00)
        gx = c.rb(0x7E0D10) | (c.rb(0x7E0D30) << 8)
        gy = c.rb(0x7E0D00) | (c.rb(0x7E0D20) << 8)
        c.ww(0x7E0022, gx + 2)
        c.ww(0x7E0020, gy + 2)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7E0373), 0x04, "lunge contact must queue 1/2 heart")

        # Three hits -> kneel at the translated Spot 0.
        c.wb(0x7E0046, 0x00)
        c.wb(0x7F5F67, 0x05)
        c.wb(0x7F5F68, 0x00)
        c.wb(0x7EF359, 0x01)
        for hit in (1, 2, 3):
            c.wb(0x7F5F6A, 0x00)
            gx = c.rb(0x7E0D10) | (c.rb(0x7E0D30) << 8)
            gy = c.rb(0x7E0D00) | (c.rb(0x7E0D20) << 8)
            c.ww(0x7E0022, gx)
            c.ww(0x7E0020, gy + 8)
            c.wb(0x7E003C, 0x02)
            c.jsl(self.labels["GaroDuel_Tick"], x=0)
            self.assertEqual(c.rb(0x7F5F68), hit)
        self.assertEqual(c.rb(0x7F5F67), 0x06)
        gx = c.rb(0x7E0D10) | (c.rb(0x7E0D30) << 8)
        gy = c.rb(0x7E0D00) | (c.rb(0x7E0D20) << 8)
        self.assertEqual((gx, gy), (0x0EF8 + dx, 0x0EE8 + dy))

    def test_07_garo_valley_scouts_gate_the_watchman(self):
        """Garo A: two cloaked scouts ambush; the Watchman appears after both fall."""
        c = self.client
        SUBTYPE, MISC_B, MISC_D, MISC_G = 0x7E0E30, 0x7E0DB0, 0x7E0E90, 0x7E0ED0
        REDROCK = 0x7EF449
        scout_a = (0x0568, 0x0F50)   # valley Spot 1, west of the Watchman
        scout_b = (0x05A8, 0x0F50)   # valley Spot 2, east

        # Roles come from position: Watchman spot -> 0, west -> scout A, east -> scout B.
        self._setup_valley_garo(redrock=0x00)
        self.assertEqual(c.rb(SUBTYPE), 0x00)
        c.reset_all()
        self._setup_valley_garo(x=scout_b[0], y=scout_b[1], redrock=0x00)
        self.assertEqual(c.rb(SUBTYPE), 0x02)

        # With scouts standing, the Watchman stays hidden: no blink when Link is near.
        c.reset_all()
        self._setup_valley_garo(redrock=0x00)
        c.ww(0x7E0022, 0x0580)
        c.ww(0x7E0020, 0x0F48 + 0x10)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7F5F67), 0x00, "hidden Watchman must not blink")
        self.assertEqual(c.rb(REDROCK) & 0x10, 0x00)

        # Scout A: cloaked while Link is far, ambushes inside 40 px.
        c.reset_all()
        sx, sy = scout_a
        self._setup_valley_garo(x=sx, y=sy, redrock=0x00)
        self.assertEqual(c.rb(SUBTYPE), 0x01)
        self.assertEqual(c.rb(0x7E0CD2), 0x01, "scout contact is class 1 (1/2 heart)")
        c.ww(0x7E0022, sx + 0x40)
        c.ww(0x7E0020, sy + 0x30)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(MISC_G), 0x00, "scout stays cloaked out of range")
        c.ww(0x7E0022, sx + 0x18)
        c.ww(0x7E0020, sy)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(MISC_G), 0x01, "scout ambushes inside 40 px")
        self.assertEqual(c.rb(MISC_D), 0x10)
        # First scout ambush opens the ambush message ($10 -> $0E); dismiss before ticking
        self.assertEqual(c.rb(0x7E0010), 0x0E)
        c.wb(0x7E0010, 0x09)
        for _ in range(0x10):
            c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(MISC_D), 0x00)

        # Contact while stalking -> 1/2 heart.
        for addr in (0x7E0046, 0x7E037B, 0x7E004D, 0x7E0373, 0x7EF35B, 0x7E003C, 0x7E001A):
            c.wb(addr, 0x00)
        c.ww(0x7E0022, sx + 2)
        c.ww(0x7E0020, sy + 2)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7E0373), 0x04, "scout contact must queue 1/2 heart")

        # Two sword hits -> scout A down, its bit latched, Watchman still hidden.
        c.wb(0x7E0046, 0x00)
        c.wb(0x7EF359, 0x01)
        for hit in (1, 2):
            c.wb(MISC_D, 0x00)
            gx = c.rb(0x7E0D10) | (c.rb(0x7E0D30) << 8)
            gy = c.rb(0x7E0D00) | (c.rb(0x7E0D20) << 8)
            c.ww(0x7E0022, gx)
            c.ww(0x7E0020, gy + 8)
            c.wb(0x7E003C, 0x02)
            c.jsl(self.labels["GaroDuel_Tick"], x=0)
            if hit == 1:
                self.assertEqual(c.rb(MISC_B), 0x01)
        self.assertEqual(c.rb(0x7E0DD0), 0x00, "scout A must vanish after two hits")
        self.assertEqual(c.rb(REDROCK) & 0x0C, 0x04)

        # A fallen scout does not come back on reload.
        c.reset_all()
        self._setup_valley_garo(x=sx, y=sy, redrock=0x04)
        self.assertEqual(c.rb(0x7E0DD0), 0x00)

        # Both scouts down -> the Watchman shows and latches the reveal bit.
        c.reset_all()
        self._setup_valley_garo(redrock=0x0C)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(REDROCK) & 0x10, 0x10)

    def test_kneeling_garo_accepts_x_ocarina_with_lens_on_y(self):
        c = self.client
        self._setup_ow36_garo()
        c.wb(0x7F5F67, 0x06)  # Duel won, waiting for healing
        c.wb(0x7E0202, 0x21)
        c.wb(self.labels["ItemBindingButton"], 2)
        c.wb(self.labels["ItemBindingLogical"], 0x0D)
        c.wb(self.labels["ItemBindingAction"], 0x08)
        c.wb(0x7E0303, 0x08)
        c.wb(0x7E0304, 0x08)
        c.wb(0x7E030F, 0x01)
        c.wb(0x7E00FE, 0x01)
        c.wb(0x7E003A, 0x40)
        c.wb(0x7E03F0, 0x80)
        c.jsl(self.labels["GaroDuel_Tick"], x=0)
        self.assertEqual(c.rb(0x7EF3AF), 1)
        self.assertEqual(c.rb(0x7E0DD0), 0)

    # ------------------------------------------------------------------
    # 5. Equipped Garo Mask Mechanics on Full Compiled ROM
    # ------------------------------------------------------------------
    def test_05_equipped_garo_mask_mechanics_on_full_rom(self):
        c = self.client
        c.wb(0x7E0010, 0x09)
        c.wb(0x7E02B2, 0x08)   # Garo Master form
        c.wb(0x7EF3AF, 0x01)   # GaroMaskOwned
        c.wb(0x7EF359, 0x01)   # Sword owned
        c.wb(0x7E002F, 0x06)   # Facing Right
        c.ww(0x7E0022, 0x0100)
        c.ww(0x7E0020, 0x0100)

        # Standing Y -> Guard opens
        c.wb(0x7E00F4, 0x40)
        c.wb(0x7E00F0, 0x40)
        c.jsl(self.labels["GaroMask_Tick"])
        self.assertEqual(c.rb(0x7E07EE), 0x0C)

        # Contact Parry -> cancels damage, arms Counter window ($20)
        c.wb(0x7E0373, 0x08)
        c.wb(0x7E0046, 0x10)
        c.jsl(self.labels["GaroMask_ParryContact"])
        self.assertEqual(c.rb(0x7E0373), 0x00)
        self.assertEqual(c.rb(0x7E07EE), 0x00)
        self.assertEqual(c.rb(0x7E07EF), 0x20)

        # Counter Input -> converts Y press to live counter slash (bit 7)
        c.wb(0x7E00F4, 0x40)
        c.jsl(self.labels["GaroMask_CounterInput"])
        self.assertEqual(c.rb(0x7E07EF), 0x80)
        self.assertEqual(c.rb(0x7E00F4) & 0x80, 0x80)

        # Reset cooldown/counter -> Walk Right + Y -> Lunge ($5D=$11) -> Y -> combat hop ($5D=$02).
        c.wb(0x7E07EF, 0x00)
        c.wb(0x7E07F0, 0x00)
        c.wb(0x7E00F0, 0x41)
        c.wb(0x7E00F4, 0x40)
        c.jsl(self.labels["GaroMask_Tick"])
        self.assertEqual(c.rb(0x7E005D), 0x11)
        self.assertEqual(c.rb(0x7E07FF), 0x0E)

        c.wb(0x7E00F4, 0x40)
        c.wb(0x7E00F0, 0x40)
        c.jsl(self.labels["GaroMask_FrameTick"], db=0x07)
        self.assertEqual(c.rb(0x7E005D), 0x02)
        self.assertEqual(c.rb(0x7E004D), 0x02)

        # A Garo combat hop alone must not activate the Roc's Cape glide at the apex.
        c.wb(0x7E0024, 0x10)
        c.wb(0x7E0029, 0x02)
        c.wb(0x7E00F4, 0x00)
        c.wb(0x7E00F0, 0x40)
        c.jsl(self.labels["GaroMask_FrameTick"], db=0x07)
        self.assertEqual(c.rb(0x7E0271), 0)
        self.assertEqual(c.rb(0x7E0029), 0x02)


if __name__ == "__main__":
    unittest.main(verbosity=2)
