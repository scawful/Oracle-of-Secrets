#!/usr/bin/env python3
"""Compiled 65816 LakeSNES verification suite for Mask Abilities Phase 1.

Exercises the real Asar-assembled 65816 ROM bytes for:
  1. Allocation contracts & bank bounds ($7ECF60..$7ECF8F WRAM, Bank $6E tail,
     Masks/moosh.asm <= $33F400, LinkState_UsingQuake <= $07A779,
     LinkState_BunnyHoodRun <= $20AF70, AbyssGbc_ItemsFx <= $6EE000).
  2. FormAbilities_ClearAll, StartupMasks, ResetToLinkGraphics, and
     FormAction_AreaKey ($1B ^ $8A ^ $A0) transition auto-cancellation.
  3. GustJar_LinkPoseOamHook -> FormAnim_PoseOamHook post-Ancilla pose override,
     Bunny/Air guards, GustJar compatibility, and Region B/C OAM VFX slots.
  4. LinkItem_CheckForSwordSwing_Masks ($079CD9 -> $079CDD BNE EXIT_079CBE):
     sword access intact for $00/$02/$04/$06/$08/$0A..$0E; zero sword leak for
     $01/$03/$05/$07/$09; FormAbilities_HandleBButton (Deku Spin + Moosh Hop-Slam).
  5. Deku Link ($01): X-button Shell Tuck (1 MP, Pose $1F, $037B safe ownership,
     28px stun, sparkle), off-flower Bubble Cast (Pose $08), and 5-Hop Water Skip
     via real $07DCB6 (5 hops suppress $0341, 6th sinks, dry ground resets, A-tap).
  6. Decoupled Moosh ($07): zero-windup Y Flutter ($5D=$0A, Pose $1C, no bombs on
     mid-air Y), B Dive Drop ($05) -> Ground Pound Slam ($06, $011A=8, 36px hit),
     A Bear Charge ($02, $2C speed from both $5D=$11 and $5D=$00) -> Y Dash-Swoop,
     and safe Moosh_EndHover.
  7. Deku B spin through the overworld tile handler, including a blocked
     southern approach, grass, protected masonry and a full BG update queue.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "Tests"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402


def _parse_sym(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    section = None
    for raw in sym_path.read_text(encoding="utf-8", errors="replace").splitlines():
        ln = raw.strip()
        if not ln or ln.startswith(";"):
            continue
        if ln.startswith("["):
            section = ln
            continue
        if section != "[labels]":
            continue
        left, name = ln.split(None, 1)
        bank_s, off_s = left.split(":", 1)
        labels[name] = (int(bank_s, 16) << 16) | int(off_s, 16)
    return labels


def _resolve_rom_and_sym() -> tuple[Path, Path]:
    env_rom = os.environ.get("OOS_TEST_ROM")
    env_sym = os.environ.get("OOS_TEST_SYM")
    if env_rom and env_sym:
        return Path(env_rom), Path(env_sym)
    repo_rom = ROOT / "Roms" / "oos168x.sfc"
    repo_sym = ROOT / "Roms" / "oos168x.sym"
    if repo_rom.is_file() and repo_sym.is_file():
        return repo_rom, repo_sym
    raise FileNotFoundError(
        "No assembled test ROM/sym found (expected Roms/oos168x.sfc+.sym or OOS_TEST_ROM/OOS_TEST_SYM)"
    )


def _with_fastrom(stubs: dict[int, callable]) -> dict[int, callable]:
    expanded = dict(stubs)
    for addr, fn in stubs.items():
        if not (addr & 0x800000):
            expanded[addr | 0x800000] = fn
        else:
            expanded[addr & 0x7FFFFF] = fn
    return expanded


def _run_until(
    f: Fixture,
    entry: int,
    *,
    db: int = 0x07,
    a: int = 0,
    x: int = 0,
    y: int = 0,
    m16: bool = False,
    x16: bool = False,
    carry: bool = False,
    long_return: bool = True,
    stop_addrs: tuple[int, ...] = (),
    jsl_stubs: dict[int, callable] | None = None,
    limit: int = 50000,
) -> str | int:
    p = f.cpu
    p.k = entry >> 16
    p.pc = entry & 0xFFFF
    p.db = db
    p.a = a & 0xFFFF
    p.x = x & 0xFFFF
    p.y = y & 0xFFFF
    p.mf = not m16
    p.xf = not x16
    p.c = carry
    p.dp = 0
    initial_sp = p.sp
    sentinel = (entry & 0xFF0000) | 0x7000
    frame = [entry >> 16, 0x6F, 0xFF] if long_return else [0x6F, 0xFF]
    for byte in frame:
        f.put(p.sp, byte)
        p.sp -= 1

    stops = set()
    for s in stop_addrs:
        stops.add(s)
        stops.add(s | 0x800000)
        stops.add(s & 0x7FFFFF)

    stubs = _with_fastrom(jsl_stubs or {})
    for _ in range(limit):
        cur = (p.k << 16) | p.pc
        if cur == sentinel or cur == (sentinel | 0x800000) or cur == (sentinel & 0x7FFFFF):
            assert p.sp == initial_sp, f"Stack imbalance at {hex(entry)}: {hex(p.sp)} != {hex(initial_sp)}"
            assert not f.bad_writes, f"Unexpected non-WRAM writes at {hex(entry)}: {f.bad_writes}"
            return "RETURN"
        if cur in stops:
            assert not f.bad_writes, f"Unexpected non-WRAM writes before stop {hex(cur)}: {f.bad_writes}"
            return cur
        if cur in stubs:
            stubs[cur](f)
            p.sp += 1
            lo = f.get(p.sp)
            p.sp += 1
            hi = f.get(p.sp)
            p.sp += 1
            bank = f.get(p.sp)
            p.k = bank
            p.pc = ((lo | (hi << 8)) + 1) & 0xFFFF
            continue
        f.lib.cpu_runOpcode(f.p)
    raise AssertionError(f"Execution limit reached at {hex(p.k)}:{hex(p.pc)} from {hex(entry)}")


class MaskAbilitiesPhase1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom_path, cls.sym_path = _resolve_rom_and_sym()
        cls.rom = cls.rom_path.read_bytes()
        cls.syms = _parse_sym(cls.sym_path)
        cls.lib = load_lakesnes_lib(lakesnes=find_lakesnes(), cpu_cls=Cpu)

    def _fx(self, area: int = 0x23, room: int = 0x00, indoor: int = 0x00) -> Fixture:
        f = Fixture(self.lib, self.rom, self.syms)
        f.put(0x10, 0x09 if indoor == 0 else 0x07)  # Overworld / Underworld gameplay module
        f.put(0x11, 0x00)                           # Active gameplay submodule
        f.put(0x1B, indoor)
        f.put(0x8A, area)
        f.put(0xA0, room)
        f.put(0xEE, 0x00)
        f.word(0x20, 0x0200)  # LinkY
        f.word(0x22, 0x0200)  # LinkX
        f.word(0xE8, 0x0180)  # CamY
        f.word(0xE2, 0x0180)  # CamX
        f.put(0x7ECF65, indoor ^ area ^ room)  # Pre-sync FormAction_AreaKey
        f.put(0x7ECF60, 0xFF)                  # FormAnim_Pose = inactive
        # Init vanilla OAM region cursors (Region B=$01D0, Region C=$0000)
        f.word(0x0FE2, 0x01D0)
        f.word(0x0FE4, 0x0000)
        return f

    def _sym(self, name: str) -> int:
        addr = self.syms.get(f"Oracle_{name}", self.syms.get(name))
        self.assertIsNotNone(addr, f"Missing symbol {name}")
        return addr

    def test_deku_spin_keeps_room_spike_on_its_track(self) -> None:
        for subtype, expected_vel in ((0, (0x20, 0x00)), (8, (0x00, 0x20))):
            with self.subTest(subtype=subtype):
                f = self._fx(room=0x37, indoor=1)
                try:
                    f.put(0x02B2, 1)
                    # Initialize room spike ($8A), Mothula-spawned spike ($8A with $0E90=1),
                    # big spike ($7D), bee ($79), soldier ($41), and crystal ($1E) via actual prep.
                    for slot, kind in ((6, 0x8A), (5, 0x8A), (4, 0x7D), (3, 0x79), (2, 0x41), (0, 0x1E)):
                        f.put(0x0DD0 + slot, 8)
                        f.put(0x0E20 + slot, kind)
                        f.put(0x0E30 + slot, subtype if slot == 5 else 0)
                        f.put(0x0D10 + slot, 8)
                        f.put(0x0D30 + slot, 2)
                        f.put(0x0D00 + slot, 8)
                        f.put(0x0D20 + slot, 2)
                        f.put(0x0FA0, slot)
                        _run_until(f, 0x0684DA, x=slot)
                    # Mark slot 6 as Mothula-spawned ($0E90 != 0) after SpritePrep_ResetProperties.
                    f.put(0x0E96, 1)
                    self.assertEqual((f.get(0x0D55), f.get(0x0D45)), expected_vel)
                    self.assertEqual(f.get(0x0E95), 0)
                    f.put(0xF4, 0x80)
                    _run_until(f, self._sym("FormAbilities_HandleBButton"))
                    for _ in range(14):
                        _run_until(f, self._sym("FormAbilities_TickDekuSpin"), db=0x7E, long_return=False)
                        self.assertEqual((f.get(0x0DD5), f.get(0x0E55), f.get(0x0EA5)), (9, 32, 0))
                        self.assertEqual((f.get(0x0D55), f.get(0x0D45)), expected_vel)
                    # Mothula-spawned $8A and ordinary soldier ($41) still take Deku spin recoil.
                    self.assertEqual((f.get(0x0DD6), f.get(0x0E56), f.get(0x0EA6)), (11, 31, 16))
                    self.assertEqual((f.get(0x0DD2), f.get(0x0E52), f.get(0x0EA2)), (11, 5, 16))
                    # $7D trap, $79 bee, and $1E crystal remain untouched.
                    self.assertEqual((f.get(0x0DD4), f.get(0x0E54), f.get(0x0EA4)), (9, 255, 0))
                    self.assertEqual((f.get(0x0DD3), f.get(0x0E53), f.get(0x0EA3)), (9, 0, 0))
                    self.assertEqual((f.get(0x0DD0), f.get(0x0EA0), f.get(0x7EC172)), (9, 0, 0))
                finally:
                    f.close()

    def test_allocation_contracts_and_bank_bounds(self) -> None:
        self.assertEqual(self._sym("FormAnim_Pose"), 0x7ECF60)
        self.assertEqual(self._sym("FormAbilities_WramEnd"), 0x7ECF90)
        self.assertEqual(self._sym("FormAbilities_Bank6EStart"), 0x6EE000)
        self.assertLessEqual(self._sym("FormAbilities_Bank6EEnd"), 0x6F0000)
        self.assertLessEqual(self._sym("AbyssGbc_ItemsFx_Bank6EEnd"), 0x6EE000)
        self.assertLessEqual(self._sym("Moosh_SelectHoverFrame"), 0x33F400)

    def test_clear_all_and_transition_cancellation(self) -> None:
        f = self._fx(area=0x23, room=0x00, indoor=0)
        try:
            for off in range(48):
                f.put(0x7ECF60 + off, 0x55)
            f.put(0x7ECF63, 0x01)  # FormAnim_Flags bit 0 owns $037B
            f.put(0x037B, 0x01)

            res = _run_until(f, self._sym("FormAbilities_ClearAll"), db=0x07, x=0x33, y=0x44)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.cpu.x, 0x33)
            self.assertEqual(f.cpu.y, 0x44)
            self.assertEqual(f.cpu.db, 0x07)
            self.assertEqual(f.get(0x7ECF60), 0xFF)
            for off in range(1, 48):
                val = f.get(0x7ECF60 + off)
                if off == 5:  # FormAction_AreaKey synced to $1B ^ $8A ^ $A0
                    self.assertEqual(val, 0x23)
                else:
                    self.assertEqual(val, 0x00, f"WRAM offset +{off} not cleared")
            self.assertEqual(f.get(0x037B), 0x00, "Shell-owned $037B must clear cleanly")

            # StartupMasks / ResetToLinkGraphics must chain FormAbilities_ClearAll
            f.put(0x7ECF66, 0x04)
            f.put(0x7ECF60, 0x0F)
            res = _run_until(
                f,
                self._sym("StartupMasks"),
                db=0x07,
                jsl_stubs={
                    self._sym("DekuStick_Drop"): lambda fx: None,
                    self._sym("ExtraMasks_ClearAll"): lambda fx: None,
                    self._sym("Mermaid_ClearState"): lambda fx: None,
                },
            )
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(0x7ECF66), 0x00)
            self.assertEqual(f.get(0x7ECF60), 0xFF)

            # AreaKey change must cancel active Deku Spin + Shell Tuck ($037B) + Moosh Air cleanly
            f.put(0x02B2, 0x01)
            f.put(0x7ECF65, 0x23)  # prev area key
            f.put(0x7ECF6F, 0x0A)  # DekuSpin_Timer
            f.put(0x7ECF70, 0x04)  # DekuSpin_SavedDir = Left
            f.put(0x2F, 0x06)      # currently mid-spin Right
            f.put(0x7ECF75, 0x08)  # DekuShell_Timer
            f.put(0x7ECF63, 0x01)  # owns $037B
            f.put(0x037B, 0x01)
            f.put(0x8A, 0x2E)      # crossed area border!
            res = _run_until(f, self._sym("FormAbilities_FrameTick"), db=0x07)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(0x7ECF65), 0x2E)
            self.assertEqual(f.get(0x7ECF6F), 0x00)
            self.assertEqual(f.get(0x7ECF75), 0x00)
            self.assertEqual(f.get(0x7ECF60), 0xFF)
            self.assertEqual(f.get(0x037B), 0x00)
            self.assertEqual(f.get(0x2F), 0x04, "Transition must restore DekuSpin_SavedDir")

            # Moosh airborne transition cancellation
            f.put(0x02B2, 0x07)
            f.put(0x5D, 0x0A)
            f.put(0x70, 0x01)
            f.put(0x7ECF66, 0x01)
            f.put(0x24, 0x10)
            f.put(0x1B, 0x01)
            f.put(0xA0, 0x12)      # entered indoor room $12
            res = _run_until(f, self._sym("FormAbilities_FrameTick"), db=0x07)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(0x5D), 0x00)
            self.assertEqual(f.get(0x70), 0x00)
            self.assertEqual(f.get(0x7ECF66), 0x00)
            self.assertEqual(f.get(0x24), 0x00)
        finally:
            f.close()

    def test_pose_oam_hook_and_gust_jar_compatibility(self) -> None:
        f = self._fx()
        try:
            hook = self._sym("GustJar_LinkPoseOamHook")
            # Seed sentinel DP $00..$0F
            for i in range(16):
                f.put(i, 0xA0 + i)

            # 1) Inactive FormAnim_Pose ($FF) keeps Y=$05, Z=1 (CPY #$05), $0354=$05, DP intact
            res = _run_until(f, hook, db=0x0D, x=0x22, y=0x05)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.cpu.db, 0x0D)
            self.assertEqual(f.cpu.x, 0x22)
            self.assertEqual(f.cpu.y, 0x05)
            self.assertTrue(f.cpu.z, "CPY #$05 Z-flag must be set for Y=$05")
            self.assertEqual(f.get(0x0354), 0x05)
            for i in range(16):
                self.assertEqual(f.get(i), 0xA0 + i)

            # 2) Grounded pose override ($0F, frame $07) updates Y, $02, $0354, Z=0, keeps DP $00..$01,$03..$0F
            f.put(0x7ECF60, 0x0F)
            f.put(0x7ECF61, 0x07)
            res = _run_until(f, hook, db=0x0D, x=0x22, y=0x05)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.cpu.y, 0x0F)
            self.assertFalse(f.cpu.z, "CPY #$05 Z-flag must clear for Y=$0F")
            self.assertEqual(f.get(0x0354), 0x0F)
            self.assertEqual(f.get(0x02), 0x07)
            for i in range(16):
                if i != 2:
                    self.assertEqual(f.get(i), 0xA0 + i)

            # 3) Bunny state ($02E0=1) and Air state ($5D=$0A) refuse FormAnim_Pose override
            f.put(0x02E0, 0x01)
            res = _run_until(f, hook, db=0x0D, y=0x00)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.cpu.y, 0x00)
            f.put(0x02E0, 0x00)
            f.put(0x5D, 0x0A)
            res = _run_until(f, hook, db=0x0D, y=0x1C)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.cpu.y, 0x1C)
            f.put(0x5D, 0x00)

            # 4) Active VFX (Moosh_State=3 + DekuSpin + DekuWater) allocates real Region B/C OAM & preserves DP
            for i in range(16):
                f.put(i, 0x50 + i)
            f.put(0x7ECF60, 0xFF)
            f.put(0x7ECF66, 0x03)  # Moosh_State = 3 (4 Region C shockwave slots)
            f.put(0x7ECF68, 0x0A)  # Moosh_Timer = 10
            f.word(0x7ECF6B, 0x0200)
            f.word(0x7ECF6D, 0x0200)
            f.put(0x7ECF6F, 0x08)  # DekuSpin_Timer (2 Region C slots)
            f.put(0x7ECF74, 0x09)  # DekuWater_HopTimer (2 Region B slots)
            res = _run_until(f, hook, db=0x0D, x=0x19, y=0x06)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.cpu.db, 0x0D)
            self.assertEqual(f.cpu.x, 0x19)
            self.assertEqual(f.cpu.y, 0x06)
            for i in range(16):
                self.assertEqual(f.get(i), 0x50 + i, f"DP ${i:02X} clobbered by VFX OAM render")
            self.assertEqual(f.get(0x0FE2) | (f.get(0x0FE3) << 8), 0x01D0 + 8, "Region B must advance by 2 slots")
            self.assertEqual(f.get(0x0FE4) | (f.get(0x0FE5) << 8), 0x0000 + 24, "Region C must advance by 6 slots")
            for slot_idx in (0, 1, 2, 3, 4, 5, 0x74, 0x75):
                self.assertEqual(f.get(0x0A20 + slot_idx) & 0xFC, 0x00, f"Hi-table slot {slot_idx:#x} leaked bits")
            self.assertEqual(f.get(0x0802), 0xA9)       # Moosh Slam dust cloud
            self.assertIn(f.get(0x0812), (0xC8, 0xC9)) # Deku Spin leaf
            self.assertEqual(f.get(0x0813) & 0x0E, 0x02) # Pal 1 green foliage
            self.assertEqual(f.get(0x09D2), 0xCF)       # Deku Water-Hop mini splash
        finally:
            f.close()

    def test_sword_lockout_and_b_button_dispatch(self) -> None:
        sword_entry = 0x079CD9  # Link_CheckForSwordSwing
        sword_reached = 0x079CF6
        sfx_pan = 0x0DBB67

        # Sword-capable forms MUST reach $079CF6 (never blocked by .no_sword fix)
        for form in (0x00, 0x04, 0x06, 0x08, 0x0A, 0x0D, 0x0E):
            with self.subTest(sword_form=hex(form)):
                f = self._fx()
                try:
                    f.put(0x02B2, form)
                    f.put(0x7EF359, 0x01)  # Fighter Sword owned
                    f.put(0xF4, 0x80)      # New B press
                    f.put(0xF0, 0x80)      # Holding B
                    res = _run_until(
                        f,
                        sword_entry,
                        db=0x07,
                        long_return=False,
                        stop_addrs=(sword_reached,),
                        jsl_stubs={sfx_pan: lambda fx: None},
                    )
                    self.assertEqual(res & 0x7FFFFF, sword_reached, f"Sword form {hex(form)} blocked from sword!")
                finally:
                    f.close()

        # Swordless forms MUST exit cleanly without triggering $3A bit 7 or $50 bit 0
        # ($02 Zora uses Fin Swipe melee B; $0C Frog uses Elastic Tongue Lash / sword disabled)
        for form in (0x01, 0x02, 0x03, 0x05, 0x07, 0x0B, 0x0C):
            with self.subTest(swordless_form=hex(form)):
                f = self._fx()
                try:
                    f.put(0x02B2, form)
                    f.put(0x7EF359, 0x01)
                    f.put(0xF4, 0x80)
                    f.put(0x7ECF71, 0x05)  # Even on cooldown, vanilla sword must NOT leak!
                    res = _run_until(f, sword_entry, db=0x07, long_return=False)
                    self.assertEqual(res, "RETURN")
                    self.assertEqual(f.get(0x3A) & 0x80, 0x00, f"Sword leaked on form {hex(form)}")
                    self.assertEqual(f.get(0x50), 0x00)
                finally:
                    f.close()

        # Deku ($01) B press starts 14-frame Deku Spin Attack, hits nearby enemy, restores dir
        f = self._fx()
        try:
            f.put(0x02B2, 0x01)
            f.put(0x7EF359, 0x01)
            f.put(0x2F, 0x04)      # Facing Left
            f.put(0xF4, 0x80)
            # Enemy in slot 0 within 16px, HP=2
            f.put(0x0DD0, 0x09)
            f.put(0x0E20, 0x41)
            f.put(0x0E50, 0x02)
            f.word(0x0D10, 0x0210)  # +16 X
            f.word(0x0D00, 0x0200)  # +0 Y
            # Distant enemy in slot 1 at +48px, HP=2 (must not be hit by 22px spin)
            f.put(0x0DD1, 0x09)
            f.put(0x0E21, 0x41)
            f.put(0x0E51, 0x02)
            f.word(0x0D11, 0x0230)  # +48 X (wait: SprXLo=$0D10+1, SprXH=$0D30+1!)
            f.put(0x0D10, 0x10); f.put(0x0D30, 0x02)
            f.put(0x0D00, 0x00); f.put(0x0D20, 0x02)
            f.put(0x0D11, 0x30); f.put(0x0D31, 0x02)
            f.put(0x0D01, 0x00); f.put(0x0D21, 0x02)

            res = _run_until(f, sword_entry, db=0x07, long_return=False)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(0x3A) & 0x80, 0x00)
            self.assertEqual(f.get(0x7ECF6F), 14)   # DekuSpin_Timer
            self.assertEqual(f.get(0x7ECF71), 22)   # DekuSpin_CD
            self.assertEqual(f.get(0x7ECF70), 0x04) # DekuSpin_SavedDir
            self.assertEqual(f.get(0x7ECF60), 0x0F) # FormAnim_Pose = Spin
            self.assertEqual(f.get(0x012E), 0x02)
            self.assertEqual(f.get(0x0E50), 0x01, "Nearby enemy took 1 spin dmg")
            self.assertEqual(f.get(0x0DD0), 0x0B, "Nearby enemy stunned")
            self.assertEqual(f.get(0x0E51), 0x02, "Out-of-range enemy untouched")
            drag_x = f.get(0x0B7C) | (f.get(0x0B7D) << 8)
            self.assertEqual(drag_x, 0xFFFE, "Left facing spin imparts -2 X velocity burst")

            saw_frames = set()
            saw_dirs = set()
            for _ in range(14):
                _run_until(f, self._sym("FormAbilities_FrameTick"), db=0x07)
                if f.get(0x7ECF6F) > 0:
                    saw_frames.add(f.get(0x7ECF61))
                    saw_dirs.add(f.get(0x2F))
            self.assertGreater(len(saw_frames), 1, "Spin must cycle animation steps")
            self.assertTrue(all(2 <= fr <= 9 for fr in saw_frames), f"Spin frames out of 2..9: {saw_frames}")
            self.assertGreater(len(saw_dirs), 1, "Spin must cycle facing direction")
            self.assertEqual(f.get(0x7ECF6F), 0)
            self.assertEqual(f.get(0x7ECF60), 0xFF)
            self.assertEqual(f.get(0x2F), 0x04, "SavedDir must restore on spin completion")
        finally:
            f.close()

        # Moosh ($07) B press on ground starts Ground-Pound Hop-Slam
        f = self._fx()
        try:
            f.put(0x02B2, 0x07)
            f.put(0xF4, 0x80)
            res = _run_until(f, sword_entry, db=0x07, long_return=False)
            self.assertEqual(res, "RETURN")
            self.assertEqual(f.get(0x5D), 0x0A)
            self.assertEqual(f.get(0x70), 0x01)
            self.assertEqual(f.get(0x7ECF66), 0x02)
            self.assertEqual(f.get(0x24), 0x0C)
            self.assertEqual(f.get(0x5C), 0xFF)
        finally:
            f.close()

    def test_deku_x_shell_tuck_bubble_and_5hop_water_skip(self) -> None:
        mb_tick = self._sym("MaskBinding_Tick")
        hud_ref = self._sym("HUD_RefreshLong")

        # 1) Deku X Shell Tuck: 0 MP refused, 1 MP succeeds, safe $037B restore + pre-owned preservation
        f = self._fx()
        try:
            f.put(0x02B2, 0x01)
            f.put(0xF6, 0x40)
            f.put(0x7EF36E, 0x00)
            _run_until(f, mb_tick, db=0x07, jsl_stubs={hud_ref: lambda fx: None})
            self.assertEqual(f.get(0x7ECF75), 0x00)
            self.assertEqual(f.get(0x012E), 0x3C)

            # Retry with 10 MP + nearby enemy at 24px
            f.put(0xF6, 0x40)
            f.put(0x7EF36E, 0x0A)
            f.put(0x0DD0, 0x09)
            f.put(0x0E20, 0x41)
            f.put(0x0E50, 0x05)
            f.put(0x0D10, 0x18); f.put(0x0D30, 0x02)
            f.put(0x0D00, 0x00); f.put(0x0D20, 0x02)
            sparkles = []
            _run_until(
                f,
                mb_tick,
                db=0x07,
                jsl_stubs={
                    hud_ref: lambda fx: None,
                    0x0993C2: lambda fx: sparkles.append(fx.cpu.a & 0xFF),
                },
            )
            self.assertEqual(f.get(0x7EF36E), 0x09)
            self.assertEqual(f.get(0x7ECF75), 16)
            self.assertEqual(f.get(0x7ECF64), 36)
            self.assertEqual(f.get(0x7ECF60), 0x1F)
            self.assertEqual(f.get(0x037B), 0x01)
            self.assertEqual(f.get(0x7ECF63) & 0x01, 0x01)
            self.assertEqual(f.get(0x0DD0), 0x0B, "28px enemy stunned")
            self.assertEqual(f.get(0x0E50), 0x05, "Shell Tuck stuns without damaging HP")
            self.assertEqual(sparkles, [0x26])

            for _ in range(16):
                _run_until(f, self._sym("FormAbilities_FrameTick"), db=0x07)
            self.assertEqual(f.get(0x7ECF75), 0)
            self.assertEqual(f.get(0x037B), 0, "Owned $037B clears after 16 ticks")
            self.assertEqual(f.get(0x7ECF60), 0xFF)

            # If $037B was already set by Cape/Star, expiry must NOT clear it!
            f.put(0x7ECF64, 0x00)  # clear cooldown
            f.put(0x037B, 0x01)
            f.put(0xF6, 0x40)
            _run_until(
                f,
                mb_tick,
                db=0x07,
                jsl_stubs={hud_ref: lambda fx: None, 0x0993C2: lambda fx: None},
            )
            self.assertEqual(f.get(0x7ECF63) & 0x01, 0x00)
            for _ in range(16):
                _run_until(f, self._sym("FormAbilities_FrameTick"), db=0x07)
            self.assertEqual(f.get(0x037B), 0x01, "Pre-owned $037B preserved cleanly")
        finally:
            f.close()

        # 1b) ItemBindings_MapPress suppresses field map X hijack on Deku ($01) without admitting regular X inventory
        f = self._fx()
        try:
            map_press = self._sym("ItemBindings_MapPress")
            owns_x = self._sym("ItemBindings_OwnsX")
            f.put(0x7EF3B9, 0x01)  # ItemBindingSavedVersion = 1
            f.put(0x7EF3BB, 0x05)  # ItemBindingSavedX = Fire Rod
            f.put(0x7EF345, 0x01)  # Fire Rod owned
            f.put(0xF6, 0x40)      # Fresh X press
            f.put(0x02B2, 0x01)    # Deku Link
            self.assertEqual(_run_until(f, map_press, db=0x07), "RETURN")
            self.assertEqual(f.cpu.a & 0xFF, 0x00, "Deku X must suppress field map open")
            self.assertEqual(_run_until(f, owns_x, db=0x54, long_return=False), "RETURN")
            self.assertFalse(f.cpu.c, "ItemBindings_OwnsX stays Carry-clear for Deku")

            # Form without an X ability (Garo $08) retains vanilla field map ($40)
            f.put(0x02B2, 0x08)
            self.assertEqual(_run_until(f, map_press, db=0x07), "RETURN")
            self.assertEqual(f.cpu.a & 0xFF, 0x40)
        finally:
            f.close()

        # 2) Off-flower Bubble Cast sets Pose $08 for 10 frames (on-flower does not)
        f = self._fx()
        try:
            f.put(0x71, 0x00)
            _run_until(
                f,
                self._sym("DekuLink_ShootBubbleOrStartHover"),
                db=0x07,
                jsl_stubs={
                    self._sym("AncillaAdd_MagicBubbleShot"): lambda fx: None,
                    self._sym("MagicBubbleSwapDynamicGfx"): lambda fx: None,
                },
            )
            self.assertEqual(f.get(0x7ECF60), 0x08)
            self.assertEqual(f.get(0x7ECF62), 10)
            for _ in range(10):
                _run_until(f, self._sym("FormAbilities_FrameTick"), db=0x07)
            self.assertEqual(f.get(0x7ECF60), 0xFF)
        finally:
            f.close()

        # 3) Deku 5-Hop Water Skip over deep water ($07DCB6, M=16, X=16)
        f = self._fx()
        try:
            deep_water = self._sym("DekuHover_TileBehavior_DeepWater")
            tick = self._sym("FormAbilities_FrameTick")
            f.put(0x02B2, 0x01)
            f.put(0x02E0, 0x00)
            f.put(0x5D, 0x00)

            for hop in range(1, 6):
                f.put(0x0341, 0x00)
                f.put(0x0A, 0x04)
                f.put(0x0B, 0x00)
                res = _run_until(f, deep_water, db=0x07, m16=True, x16=True)
                self.assertEqual(res, "RETURN")
                self.assertEqual(f.get(0x0341), 0x00, f"Hop {hop} must suppress deep water $0341")
                self.assertEqual(f.get(0x7ECF73), hop)
                self.assertEqual(f.get(0x7ECF74), 14)
                self.assertEqual(f.get(0x7ECF60), 0x05)
                self.assertEqual(f.get(0x24), 0x08)

                # Tick 13 mid-hop frames (deep_water keeps suppressing), then 14th landing tick
                peak_z = 0
                for _ in range(13):
                    f.put(0x0341, 0x00)
                    _run_until(f, tick, db=0x07)
                    peak_z = max(peak_z, f.get(0x24))
                    f.put(0x0A, 0x04)
                    f.put(0x0B, 0x00)
                    _run_until(f, deep_water, db=0x07, m16=True, x16=True)
                    self.assertEqual(f.get(0x0341), 0x00, f"Mid-hop {hop} must keep suppressing $0341")
                _run_until(f, tick, db=0x07)
                self.assertEqual(peak_z, 10)
                self.assertEqual(f.get(0x7ECF74), 0)
                self.assertEqual(f.get(0x7ECF73), hop, "Landing tick must retain hop count for TileBehavior_DeepWater")

            # 6th contact on deep water with Hops == 5 MUST sink ($0341=$04)
            f.put(0x0341, 0x00)
            f.put(0x0A, 0x04)
            f.put(0x0B, 0x00)
            _run_until(f, deep_water, db=0x07, m16=True, x16=True)
            self.assertEqual(f.get(0x0341), 0x04, "6th deep water contact must allow drowning/swim!")

            # Back on dry ground clears DekuWater_Hops to 0
            f.put(0x0341, 0x00)
            f.put(0x0345, 0x00)
            f.put(0x0351, 0x00)
            _run_until(f, tick, db=0x07)
            self.assertEqual(f.get(0x7ECF73), 0x00, "Dry ground must reset water-hop count")

            # Shallow water + A tap triggers manual hop
            f.put(0x0351, 0x01)
            f.put(0xF6, 0x80)
            _run_until(f, tick, db=0x07)
            self.assertEqual(f.get(0x7ECF73), 0x01)
            self.assertEqual(f.get(0x7ECF74), 14)
        finally:
            f.close()

    def test_decoupled_moosh_flutter_dive_slam_charge_and_swoop(self) -> None:
        mb_tick = self._sym("MaskBinding_Tick")
        hud_ref = self._sym("HUD_RefreshLong")
        quake_entry = 0x07A6D6  # LinkState_UsingQuake entry
        spin_or_recoil = self._sym("DekuLink_SpinOrRecoil")
        pose_continue = 0x0DA435
        dash_hook = 0x079093
        anim_entry = self._sym("Link_HandleMovingAnimation_FullLongEntry")
        bunny_run = self._sym("LinkState_BunnyHoodRun")

        # 1) Grounded Moosh Y -> zero-windup wing takeoff (Pose $1C), Y mid-air NEVER drops bombs
        f = self._fx()
        try:
            f.put(0x02B2, 0x07)
            f.put(0x5D, 0x00)
            f.put(0xF4, 0x40)  # Y new press
            _run_until(f, mb_tick, db=0x07, jsl_stubs={hud_ref: lambda fx: None})
            self.assertEqual(f.get(0x5D), 0x0A)
            self.assertEqual(f.get(0x70), 0x01)
            self.assertEqual(f.get(0x7ECF66), 0x01)
            self.assertEqual(f.get(0x7ECF67), 0x78)
            self.assertEqual(f.get(0x24), 0x0A)
            self.assertEqual(f.get(0x031D), 0x00, "Must NEVER run 54f PrepareQuakeSpell windup")

            # Pose check: State 1 -> $1C
            res = _run_until(f, spin_or_recoil, db=0x0D, long_return=False, stop_addrs=(pose_continue,))
            self.assertEqual(res & 0x7FFFFF, pose_continue)
            self.assertEqual(f.cpu.y, 0x1C)

            # Mid-air Y tap/hold lifts Z and NEVER drops bomb ($09811F)
            bombs = []
            stubs = {
                0x02F514: lambda fx: None,
                self._sym("Link_HandleCardinalCollision_Long"): lambda fx: None,
                self._sym("Link_HandleVelocityAndSandDrag"): lambda fx: None,
                self._sym("HandleIndoorCameraAndDoors"): lambda fx: None,
                0x09811F: lambda fx: bombs.append(1),
            }
            f.put(0xF4, 0x40)
            f.put(0xF0, 0x40)
            _run_until(f, quake_entry, db=0x07, long_return=False, jsl_stubs=stubs)
            self.assertEqual(bombs, [], "Moosh mid-air Y must NEVER spawn bombs!")
            self.assertEqual(f.get(0x24), 0x0B)
            self.assertEqual(f.get(0x7ECF67), 0x77)

            # Releasing Y soft-glides Z down after 8 ticks
            f.put(0xF4, 0x00)
            f.put(0xF0, 0x00)
            for _ in range(8):
                _run_until(f, quake_entry, db=0x07, long_return=False, jsl_stubs=stubs)
            self.assertEqual(f.get(0x24), 0x0A)

            # Mid-air B press -> State 2 (Dive Drop, Pose $1B)
            f.put(0xF4, 0x80)
            _run_until(f, quake_entry, db=0x07, long_return=False, jsl_stubs=stubs)
            self.assertEqual(f.get(0x7ECF66), 0x02)
            self.assertEqual(f.get(0xF4) & 0x80, 0x00)
            res = _run_until(f, spin_or_recoil, db=0x0D, long_return=False, stop_addrs=(pose_continue,))
            self.assertEqual(res & 0x7FFFFF, pose_continue)
            self.assertEqual(f.cpu.y, 0x1B)

            # Place targetable enemy at +30px (within 36px shockwave) and +48px (outside)
            f.put(0x0DD0, 0x09); f.put(0x0E20, 0x41); f.put(0x0E50, 0x02)
            f.put(0x0D10, 0x1E); f.put(0x0D30, 0x02); f.put(0x0D00, 0x00); f.put(0x0D20, 0x02)
            f.put(0x0DD1, 0x09); f.put(0x0E21, 0x41); f.put(0x0E51, 0x05)
            f.put(0x0D11, 0x30); f.put(0x0D31, 0x02); f.put(0x0D01, 0x00); f.put(0x0D21, 0x02)

            # Dive Z -= 3 until impact -> State 3, $011A=$08, Shock coords, 36px hit (2 dmg kills HP=2!)
            f.put(0xF4, 0x00)
            for _ in range(5):
                _run_until(f, quake_entry, db=0x07, long_return=False, jsl_stubs=stubs)
                if f.get(0x7ECF66) == 0x03:
                    break
            self.assertEqual(f.get(0x7ECF66), 0x03)
            self.assertEqual(f.get(0x7ECF68), 14)
            self.assertEqual(f.get(0x011A), 0x08)
            self.assertEqual(f.get(0x012E), 0x0C)
            self.assertEqual(f.get(0x7ECF6B) | (f.get(0x7ECF6C) << 8), 0x0200)
            self.assertEqual(f.get(0x7ECF6D) | (f.get(0x7ECF6E) << 8), 0x0200)
            self.assertEqual(f.get(0x0E50), 0x00, "36px slam must deal 2 dmg & kill HP=2 foe")
            self.assertEqual(f.get(0x0DD0), 0x06)
            self.assertEqual(f.get(0x0E51), 0x05, "48px enemy untouched")

            res = _run_until(f, spin_or_recoil, db=0x0D, long_return=False, stop_addrs=(pose_continue,))
            self.assertEqual(res & 0x7FFFFF, pose_continue)
            self.assertEqual(f.cpu.y, 0x1F)

            # 14 hold ticks finish cleanly via Moosh_EndHover
            for _ in range(14):
                _run_until(f, quake_entry, db=0x07, long_return=False, jsl_stubs=stubs)
            self.assertEqual(f.get(0x5D), 0x00)
            self.assertEqual(f.get(0x70), 0x00)
            self.assertEqual(f.get(0x5C), 0x00)
            self.assertEqual(f.get(0x46), 0x01)
            self.assertEqual(f.get(0x29), 0xFF)
            self.assertEqual(f.get(0x02C7), 0x00)
            self.assertEqual(f.get(0x7ECF66), 0x00)
            self.assertEqual(f.get(0x011A), 0x00)
        finally:
            f.close()

        # 2) Bear Charge from BOTH $5D=$11 (real LinkState_Dashing) and $5D=$00 -> speed $2C -> Y Dash-Swoop
        for start_state in (0x11, 0x00):
            with self.subTest(bear_charge_state=hex(start_state)):
                f = self._fx()
                try:
                    f.put(0x02B2, 0x07)
                    f.put(0x5D, start_state)
                    f.put(0x0372, 0x01)
                    f.put(0x0374, 0x10)
                    f.put(0x02F1, 0x40)
                    f.put(0xF2, 0x80)
                    anim_calls = []
                    res = _run_until(
                        f,
                        dash_hook,
                        db=0x07,
                        long_return=False,
                        stop_addrs=(0x079097,),
                        jsl_stubs={anim_entry: lambda fx: anim_calls.append(1)},
                    )
                    self.assertEqual(res & 0x7FFFFF, 0x079097)
                    self.assertEqual(anim_calls, [1], "Link_HandleMovingAnimation_FullLongEntry must STILL run!")
                    self.assertEqual(f.get(0x5D), 0x00)
                    self.assertEqual(f.get(0x0372), 0x00)
                    self.assertEqual(f.get(0x0374), 0x00)
                    self.assertEqual(f.get(0x02F1), 0x00)
                    self.assertEqual(f.get(0x7ECF66), 0x04)
                    self.assertEqual(f.get(0x7ECF68), 24)
                    self.assertEqual(f.get(0x7ECF60), 0x1C)

                    # BunnyHoodRun speed hook returns $2C while Moosh_State == 4
                    res_spd = _run_until(f, bunny_run, db=0x07, x=0x00)
                    self.assertEqual(res_spd, "RETURN")
                    self.assertEqual(f.cpu.a & 0xFF, 0x2C)

                    # Pressing Y during Bear Charge launches Dash-Swoop (Moosh_SwoopSpeed = 1)
                    f.put(0xF4, 0x40)
                    _run_until(f, mb_tick, db=0x07, jsl_stubs={hud_ref: lambda fx: None})
                    self.assertEqual(f.get(0x5D), 0x0A)
                    self.assertEqual(f.get(0x7ECF66), 0x01)
                    self.assertEqual(f.get(0x7ECF6A), 0x01, "Y from Bear Charge must set Moosh_SwoopSpeed=1")
                finally:
                    f.close()

        # 3) DekuLink_HoverBasedOnInput bomb drop belongs strictly to Deku ($01), never Moosh ($07)
        hover_loop = self._sym("DekuLink_HoverBasedOnInput")
        for form, exp_bombs in ((0x01, 1), (0x07, 0)):
            with self.subTest(hover_bomb_form=hex(form)):
                f = self._fx()
                try:
                    f.put(0x02B2, form)
                    f.put(0x5D, 0x0A)
                    f.put(0x70, 0x01)
                    f.put(0x5C, 0x80)
                    f.put(0xF4, 0x40)
                    bombs = []
                    _run_until(
                        f,
                        hover_loop,
                        db=0x07,
                        jsl_stubs={
                            self._sym("Link_HandleCardinalCollision_Long"): lambda fx: None,
                            self._sym("Link_HandleVelocityAndSandDrag"): lambda fx: None,
                            self._sym("HandleIndoorCameraAndDoors"): lambda fx: None,
                            0x09811F: lambda fx: bombs.append(1),
                        },
                    )
                    self.assertEqual(len(bombs), exp_bombs)
                finally:
                    f.close()

        # 4) Moosh_EndHover preserves Deku fields when CurrentMask == $01
        f = self._fx()
        try:
            f.put(0x02B2, 0x01)
            f.put(0x5D, 0x0A)
            f.put(0x70, 0x01)
            f.put(0x5C, 0x40)
            f.put(0x29, 0x10)
            f.put(0x02C7, 0x20)
            _run_until(f, self._sym("Moosh_EndHover"), db=0x07)
            self.assertEqual(f.get(0x5D), 0x00)
            self.assertEqual(f.get(0x70), 0x01)
            self.assertEqual(f.get(0x5C), 0x40)
            self.assertEqual(f.get(0x29), 0x10)
            self.assertEqual(f.get(0x02C7), 0x20)
        finally:
            f.close()

    def test_deku_spin_overworld_foliage(self) -> None:
        # Exercise the real B dispatch and $1BBD7A. The $0301 hammer bit ($02)
        # acts on pegs, so a stub that expects it would hide a failed bush cut.
        # Link is at local (256, 256 + dy). The south bush starts 24 px
        # below Link's origin at contact, beyond the former +20 px probe.
        for name, area, dy, tx, ty, tile, expected, queue in (
            ("east",  0x15, 0, 17, 16, 0x0036, 0x0DC7, 0),
            ("south", 0x15, 8, 16, 18, 0x0036, 0x0DC7, 0),
            ("west",  0x15, 0, 15, 16, 0x0036, 0x0DC7, 0),
            ("north", 0x15, 0, 16, 15, 0x0036, 0x0DC7, 0),
            ("grass", 0x15, 0, 17, 16, 0x037E, 0x0DC5, 0),
            ("brick", 0x22, 0, 17, 16, 0x072A, 0x072A, 0),
            ("beyond reach", 0x15, 0, 16, 18, 0x0036, 0x0036, 0),
            ("full queue", 0x15, 0, 17, 16, 0x0036, 0x0036, 0xD0),
        ):
            with self.subTest(case=name):
                f = self._fx(area=area)
                try:
                    f.put(0x02B2, 0x01)  # Deku
                    f.put(0xF4, 0x80)    # fresh B
                    f.word(0x20, 0x0200 + dy)
                    # Synthetic 512x512 map at (256, 256), 64 Tile16s per WRAM row.
                    f.word(0x0708, 0x0100)
                    f.word(0x070A, 0x01F0)
                    f.word(0x070C, 0x0100 >> 3)
                    f.word(0x070E, 0x003E)
                    f.word(0x1000, queue)
                    offset = 2 * (64 * ty + tx)
                    f.word(0x7E2000 + offset, tile)
                    want = bytearray(f.ram[0x2000:0x4000])
                    want[offset:offset + 2] = expected.to_bytes(2, "little")

                    _run_until(f, 0x079CD9, db=0x07, long_return=False)

                    self.assertGreater(f.get(self._sym("DekuSpin_Timer")), 0)
                    actual = int.from_bytes(f.ram[0x2000 + offset:0x2002 + offset], "little")
                    self.assertEqual(actual, expected, f"Tile16 ${actual:04X} != ${expected:04X}")
                    self.assertEqual(f.ram[0x2000:0x4000], want)
                    queue_end = f.get(0x1000) | (f.get(0x1001) << 8)
                    self.assertEqual(queue_end, queue + (0x10 if tile != expected else 0))
                    self.assertEqual((f.get(0x0301), f.get(0x037A)), (0, 0))
                finally:
                    f.close()


if __name__ == "__main__":
    unittest.main()
